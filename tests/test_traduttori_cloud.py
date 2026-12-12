"""Traduttori cloud a scelta (OpenAI, DeepL, Google) provati con server finti su 127.0.0.1.

Nessuna chiave vera: i server rispondono come le API documentate. Cosa resta da provare con chiavi vere
(nomi dei modelli, lingue coperte, segnaposto [IP1] lasciati intatti) è scritto nella PR.
"""
import http.server
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vb import fabbrica_motori  # noqa: E402
from vb import impostazioni as imp_mod  # noqa: E402
from vb.guardia_rete import GuardiaRete  # noqa: E402
from vb.impostazioni import Impostazioni  # noqa: E402
from vb.mascheramento_dati_sensibili import MascheratoreDati  # noqa: E402
from vb.pipeline_traduzione_live import PipelineVoiceBridge  # noqa: E402
from vb.riconoscimento_whisper import Trascrizione  # noqa: E402
from vb.segmentatore_vad import FREQ  # noqa: E402
from vb.traduttori_cloud import (  # noqa: E402
    URL_DEEPL, URL_DEEPL_FREE, ErroreTraduttoreCloud, TraduttoreDeepL, TraduttoreGoogle, TraduttoreOpenAI)
from vb.traduzione_motori import TraduttoreClaude, TraduttoreOllama  # noqa: E402

CHIAVE = "chiave-di-prova-123"


class ServerFinto:
    """Annota ogni richiesta (percorso, intestazioni, corpo) e risponde con la funzione data."""

    def __init__(self, risposta):
        self.richieste = []
        finto = self

        class Gestore(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                corpo = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                finto.richieste.append({"percorso": self.path, "intestazioni": dict(self.headers), "corpo": corpo})
                codice, tipo, dati = risposta(corpo, len(finto.richieste))
                self.send_response(codice)
                self.send_header("Content-Type", tipo)
                self.send_header("Content-Length", str(len(dati)))
                self.end_headers()
                self.wfile.write(dati)

            def log_message(self, *a):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Gestore)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/v2/translate"

    def chiudi(self):
        self.server.shutdown()
        self.server.server_close()


def _json(dati, codice=200):
    return codice, "application/json", json.dumps(dati).encode()


def _sse(pezzi):
    righe = [": commento\n\n"]
    righe += [f"data: {json.dumps({'choices': [{'delta': {'content': p}}]})}\n\n" for p in pezzi]
    righe += ["data: [DONE]\n\n"]
    return 200, "text/event-stream", "".join(righe).encode()


class ConServer(unittest.TestCase):
    def server(self, risposta) -> ServerFinto:
        s = ServerFinto(risposta)
        self.addCleanup(s.chiudi)
        return s

    def chiave_mai_fuori_posto(self, server, traduttore):
        for r in server.richieste:
            self.assertNotIn(CHIAVE, r["percorso"], "la chiave non va mai nell'indirizzo")
            self.assertNotIn(CHIAVE, json.dumps(r["corpo"]), "la chiave non va mai nel corpo")
        self.assertNotIn(CHIAVE, repr(traduttore))


class TestOpenAI(ConServer):
    def test_streaming_e_corpo(self):
        s = self.server(lambda corpo, n: _sse(["Ciao, ", "come ", "stai?"]))
        t = TraduttoreOpenAI(CHIAVE, url=s.url)
        t.ambito = "generale"
        self.assertEqual("".join(t.traduci_stream("Hi, how are you?", "en", "it", ["Good morning."])),
                         "Ciao, come stai?")
        r = s.richieste[0]
        self.assertEqual(r["intestazioni"]["Authorization"], f"Bearer {CHIAVE}")
        corpo = r["corpo"]
        self.assertEqual(corpo["model"], "gpt-5-mini")
        self.assertTrue(corpo["stream"])
        self.assertEqual(corpo["reasoning_effort"], "minimal")
        self.assertEqual(corpo["messages"][0]["role"], "system")
        self.assertIn("Hi, how are you?", json.dumps(corpo["messages"]))
        self.chiave_mai_fuori_posto(s, t)

    def test_400_riprova_una_volta_senza_reasoning_effort(self):
        def risposta(corpo, n):
            if "reasoning_effort" in corpo:
                return _json({"error": {"message": "Unsupported parameter: 'reasoning_effort'"}}, 400)
            return _sse(["Va bene."])
        s = self.server(risposta)
        t = TraduttoreOpenAI(CHIAVE, url=s.url)
        self.assertEqual("".join(t.traduci_stream("Okay.", "en", "it")), "Va bene.")
        self.assertEqual(len(s.richieste), 2)
        # la volta dopo non ci riprova
        self.assertEqual("".join(t.traduci_stream("Okay.", "en", "it")), "Va bene.")
        self.assertEqual(len(s.richieste), 3)

    def test_401_spiega_la_chiave(self):
        s = self.server(lambda corpo, n: _json({"error": {"message": "Incorrect API key"}}, 401))
        t = TraduttoreOpenAI(CHIAVE, url=s.url)
        with self.assertRaises(ErroreTraduttoreCloud) as e:
            list(t.traduci_stream("Hello.", "en", "it"))
        self.assertEqual(e.exception.tipo, "chiave")
        self.assertIn("OpenAI", str(e.exception))
        self.assertNotIn(CHIAVE, str(e.exception))
        self.assertEqual(len(s.richieste), 1, "un 401 non si riprova")

    def test_429_limite(self):
        s = self.server(lambda corpo, n: _json({"error": {"message": "Rate limit"}}, 429))
        with self.assertRaises(ErroreTraduttoreCloud) as e:
            list(TraduttoreOpenAI(CHIAVE, url=s.url).traduci_stream("Hello.", "en", "it"))
        self.assertEqual(e.exception.tipo, "limite")


class TestDeepL(ConServer):
    def test_corpo_e_intestazione(self):
        s = self.server(lambda corpo, n: _json({"translations": [{"text": "Isola [IP1] adesso."}]}))
        t = TraduttoreDeepL(CHIAVE, url=s.url)
        self.assertEqual(list(t.traduci_stream("Isolate [IP1] now.", "it", "en", ["Ciao.", "Pronto?"])),
                         ["Isola [IP1] adesso."])
        r = s.richieste[0]
        self.assertEqual(r["intestazioni"]["Authorization"], f"DeepL-Auth-Key {CHIAVE}")
        self.assertEqual(r["corpo"]["text"], ["Isolate [IP1] now."])
        self.assertEqual(r["corpo"]["source_lang"], "IT")
        self.assertEqual(r["corpo"]["target_lang"], "EN-US")
        self.assertEqual(r["corpo"]["context"], "Ciao.\nPronto?")
        self.chiave_mai_fuori_posto(s, t)

    def test_lingue_di_arrivo_coi_codici_di_deepl(self):
        s = self.server(lambda corpo, n: _json({"translations": [{"text": "ok"}]}))
        t = TraduttoreDeepL(CHIAVE, url=s.url)
        for arrivo, atteso in (("pt", "PT-BR"), ("zh", "ZH-HANS"), ("it", "IT"), ("de", "DE")):
            list(t.traduci_stream("ciao", "it", arrivo))
            self.assertEqual(s.richieste[-1]["corpo"]["target_lang"], atteso)
        self.assertNotIn("context", s.richieste[-1]["corpo"], "senza frasi prima niente context")

    def test_piano_gratuito_ha_un_altro_host(self):
        self.assertEqual(TraduttoreDeepL("abc:fx").url, URL_DEEPL_FREE)
        self.assertEqual(TraduttoreDeepL("abc").url, URL_DEEPL)

    def test_456_credito_finito_e_403_chiave(self):
        for codice, tipo in ((456, "limite"), (403, "chiave")):
            s = self.server(lambda corpo, n, c=codice: _json({"message": "no"}, c))
            with self.assertRaises(ErroreTraduttoreCloud) as e:
                list(TraduttoreDeepL(CHIAVE, url=s.url).traduci_stream("ciao", "it", "en"))
            self.assertEqual(e.exception.tipo, tipo)

    def test_lingua_non_coperta(self):
        s = self.server(lambda corpo, n: _json({"message": "Value for 'target_lang' not supported."}, 400))
        with self.assertRaises(ErroreTraduttoreCloud) as e:
            list(TraduttoreDeepL(CHIAVE, url=s.url).traduci_stream("ciao", "it", "sw"))
        self.assertEqual(e.exception.tipo, "lingua")


class TestGoogle(ConServer):
    def test_corpo_intestazione_e_entita(self):
        s = self.server(lambda corpo, n: _json({"data": {"translations": [{"translatedText": "L&#39;host è giù"}]}}))
        t = TraduttoreGoogle(CHIAVE, url=s.url)
        self.assertEqual(list(t.traduci_stream("The host is down", "en", "it", ["prima"])), ["L'host è giù"])
        r = s.richieste[0]
        self.assertEqual(r["intestazioni"]["X-Goog-Api-Key"], CHIAVE)
        self.assertEqual(r["corpo"], {"q": "The host is down", "source": "en", "target": "it", "format": "text"})
        self.chiave_mai_fuori_posto(s, t)

    def test_risposta_strana(self):
        s = self.server(lambda corpo, n: _json({"data": {}}))
        with self.assertRaises(ValueError):
            list(TraduttoreGoogle(CHIAVE, url=s.url).traduci_stream("x", "en", "it"))


class TestNienteRinvii(ConServer):
    def test_un_rinvio_non_porta_la_chiave_altrove(self):
        s = self.server(lambda corpo, n: (307, "text/plain", b""))
        with self.assertRaises(Exception):
            list(TraduttoreGoogle(CHIAVE, url=s.url).traduci_stream("x", "en", "it"))
        self.assertEqual(len(s.richieste), 1)


def _chiavi(**valori):
    return mock.patch.object(fabbrica_motori, "leggi_chiave", side_effect=lambda s: valori.get(s))


class TestFabbrica(unittest.TestCase):
    def setUp(self):
        cartella = tempfile.TemporaryDirectory()
        self.addCleanup(cartella.cleanup)
        ambiente = mock.patch.dict(os.environ, {"APPDATA": cartella.name, "VB_SENZA_DISPOSITIVI": "1"})
        ambiente.start()
        self.addCleanup(ambiente.stop)

    def costruisci(self, motore, solo_locale=False, ambito="it_sicurezza", **chiavi):
        imp = Impostazioni(motore_traduzione=motore, solo_locale=solo_locale, ambito=ambito)
        with _chiavi(**chiavi):
            return fabbrica_motori.costruisci(imp)

    def test_ogni_motore_la_sua_classe_e_il_suo_host(self):
        casi = (("claude", "anthropic", TraduttoreClaude, "claude", {"api.anthropic.com"}),
                ("openai", "openai", TraduttoreOpenAI, "openai", {"api.openai.com"}),
                ("deepl", "deepl", TraduttoreDeepL, "deepl", {"api.deepl.com", "api-free.deepl.com"}),
                ("google", "google", TraduttoreGoogle, "google", {"translation.googleapis.com"}))
        for motore, servizio, classe, provider, host in casi:
            with self.subTest(motore=motore):
                m = self.costruisci(motore, **{servizio: CHIAVE})
                self.assertIsInstance(m.traduttore, classe)
                self.assertEqual(m.traduttore.ambito, "it_sicurezza")
                self.assertEqual(fabbrica_motori.provider_cloud(m), (provider,))
                g = GuardiaRete()
                g.configura(False, "", fabbrica_motori.provider_cloud(m))
                for h in host:
                    self.assertTrue(g.permesso_host(h)[0], h)
                altri = {"api.openai.com", "api.deepl.com", "translation.googleapis.com", "api.anthropic.com"} - host
                for h in altri:
                    self.assertFalse(g.permesso_host(h)[0], f"{motore} non apre {h}")

    def test_solo_locale_resta_su_ollama(self):
        for motore, servizio in (("openai", "openai"), ("deepl", "deepl"), ("google", "google")):
            with self.subTest(motore=motore):
                m = self.costruisci(motore, solo_locale=True, **{servizio: CHIAVE})
                self.assertIsInstance(m.traduttore, TraduttoreOllama)
                self.assertTrue(any("Solo locale" in a for a in m.avvisi))
                self.assertEqual(fabbrica_motori.provider_cloud(m), ())

    def test_senza_chiave_resta_su_ollama_e_lo_dice(self):
        m = self.costruisci("deepl")
        self.assertIsInstance(m.traduttore, TraduttoreOllama)
        self.assertTrue(any("DeepL" in a and "Ollama" in a for a in m.avvisi))

    def test_la_chiave_di_un_altro_servizio_non_basta(self):
        m = self.costruisci("openai", anthropic=CHIAVE)
        self.assertIsInstance(m.traduttore, TraduttoreOllama)

    def test_ai_cloud_niente_termini_riservati(self):
        cartella = Path(os.environ["APPDATA"])
        with mock.patch.object(imp_mod, "percorso_glossario",
                               return_value=cartella / "glossario.txt"):
            (cartella / "glossario.txt").write_text("Kubernetes\n!ProgettoSegreto\n", encoding="utf-8")
            for motore in ("openai", "deepl", "google"):
                m = self.costruisci(motore, **{imp_mod.TRADUTTORI_CLOUD[motore]: CHIAVE})
                self.assertIn("Kubernetes", m.traduttore.termini, motore)
                self.assertNotIn("ProgettoSegreto", m.traduttore.termini, motore)

    def test_tutti_i_motori_cloud_sono_cloud(self):
        self.assertEqual(set(imp_mod.TRADUTTORI_CLOUD), {"claude", "openai", "deepl", "google"})
        for motore in imp_mod.TRADUTTORI_CLOUD:
            self.assertIn(motore, imp_mod.MOTORI_TRADUZIONE)
            self.assertTrue(imp_mod.Impostazioni(motore_traduzione=motore, solo_locale=False).cloud_attivo, motore)


class _STT:
    def __init__(self, testi):
        self.testi = list(testi)

    def trascrivi(self, audio, lingua=None, **k):
        return Trascrizione(self.testi.pop(0), "en")


class _Sintesi:
    cloud = False

    def sintetizza(self, testo, lingua):
        return np.zeros(160, np.float32), 16000


def _attendi(cond, timeout=5.0):
    fine = time.monotonic() + timeout
    while time.monotonic() < fine:
        if cond():
            return True
        time.sleep(0.01)
    return False


class TestMascheramentoNellaPipeline(ConServer):
    """Dalla pipeline al server: al cloud arrivano [IP1] e [RIS…], mai i valori veri; il sottotitolo li rimette."""

    def test_deepl_e_google_ricevono_solo_testo_mascherato(self):
        for classe in (TraduttoreDeepL, TraduttoreGoogle):
            with self.subTest(classe=classe.__name__):
                def risposta(corpo, n):
                    testo = corpo.get("text", [corpo.get("q")])[0]
                    tradotto = testo.replace("Isolate", "Isola").replace("now", "adesso")
                    if "q" in corpo:
                        return _json({"data": {"translations": [{"translatedText": tradotto}]}})
                    return _json({"translations": [{"text": tradotto}]})
                s = self.server(risposta)
                trad = classe(CHIAVE, url=s.url)
                visti = []

                class Eventi:
                    def __getattr__(se, nome):
                        return lambda *a: None

                    def sottotitolo_loro(se, traduzione, originale, definitivo):
                        if definitivo:
                            visti.append(traduzione)

                imp = Impostazioni(rileva_lingua_auto=False, solo_locale=False, maschera_dati_sensibili=True)
                p = PipelineVoiceBridge(imp, _STT(["Isolate 10.0.0.5 and ClienteSegreto now.", "Thanks."]), trad,
                                        _Sintesi(), lambda a, sr: None, eventi=Eventi(),
                                        mascheratore=MascheratoreDati(["ClienteSegreto"]))
                self.addCleanup(p.chiudi)
                self.assertTrue(p.maschera_attiva)
                for _ in range(2):
                    p._q_loro.put(("finale", np.zeros(FREQ, np.float32)))
                self.assertTrue(_attendi(lambda: len(visti) == 2))
                inviato = json.dumps([r["corpo"] for r in s.richieste])
                self.assertNotIn("10.0.0.5", inviato)
                self.assertNotIn("ClienteSegreto", inviato)
                self.assertIn("[IP1]", inviato)
                self.assertNotIn("context", s.richieste[1]["corpo"], "col mascheramento il contesto non parte")
                self.assertIn("10.0.0.5", visti[0])
                self.assertIn("ClienteSegreto", visti[0])

    def test_errore_cloud_spiegato_sulla_barra(self):
        s = self.server(lambda corpo, n: _json({"message": "Forbidden"}, 403))
        errori = []

        class Eventi:
            def __getattr__(se, nome):
                return lambda *a: None

            def errore(se, testo):
                errori.append(testo)

        p = PipelineVoiceBridge(Impostazioni(rileva_lingua_auto=False, solo_locale=False),
                                _STT(["Hello."]), TraduttoreDeepL(CHIAVE, url=s.url), _Sintesi(),
                                lambda a, sr: None, eventi=Eventi())
        self.addCleanup(p.chiudi)
        p._q_loro.put(("finale", np.zeros(FREQ, np.float32)))
        self.assertTrue(_attendi(lambda: errori))
        self.assertIn("DeepL", errori[0])
        self.assertIn("Impostazioni", errori[0])
        self.assertNotIn(CHIAVE, errori[0])


class TestPulsanteChiave(unittest.TestCase):
    def test_il_pulsante_segue_il_motore_e_salva_nel_servizio_giusto(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication, QInputDialog
        from vb import finestra_impostazioni as fi
        app = QApplication.instance() or QApplication([])
        cartella = tempfile.TemporaryDirectory()
        self.addCleanup(cartella.cleanup)
        with mock.patch.dict(os.environ, {"APPDATA": cartella.name, "VB_SENZA_DISPOSITIVI": "1"}):
            f = fi.FinestraImpostazioni(Impostazioni())
            self.addCleanup(f.deleteLater)
            salvate = []
            with mock.patch.object(fi, "imposta_chiave", side_effect=lambda s, v: salvate.append((s, v)) or True), \
                    mock.patch.object(QInputDialog, "exec", return_value=1), \
                    mock.patch.object(QInputDialog, "textValue", return_value=" k "):
                for motore, testo, servizio in (("openai", "OpenAI", "openai"), ("deepl", "DeepL", "deepl"),
                                                ("google", "Google", "google"), ("claude", "Claude", "anthropic")):
                    f.motore_traduzione.setCurrentIndex(f.motore_traduzione.findData(motore))
                    app.processEvents()
                    self.assertIn(testo, f.pulsante_chiave_cloud.text())
                    f.pulsante_chiave_cloud.click()
                    self.assertEqual(salvate[-1], (servizio, "k"))
            f.close()


if __name__ == "__main__":
    unittest.main()
