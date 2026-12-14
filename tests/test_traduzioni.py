"""Qualità delle traduzioni: esempi e contesto nel prompt, rifinitura dell'italiano, comando di collaudo."""
import http.server
import json
from pathlib import Path
import os
import sys
import threading
import time
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "diagnostics"))

from vb.configurazione_iniziale import MODELLO_4B  # noqa: E402
from vb.impostazioni import Impostazioni  # noqa: E402
from vb.pipeline_traduzione_live import PipelineVoiceBridge  # noqa: E402
from vb.riconoscimento_whisper import Trascrizione  # noqa: E402
from vb.segmentatore_vad import FREQ  # noqa: E402
from vb.traduzione_motori import (  # noqa: E402
    ESEMPI, TraduttoreOllama, istruzioni_interprete, messaggi_interprete, rifinisci, rifinisci_italiano)


class TestRifinitura(unittest.TestCase):
    def test_lo_davanti_ai_prestiti_con_s_impura(self):
        """Prova 1.11.96: «controlla la storage», «il storage»."""
        self.assertEqual(rifinisci_italiano("Controlla la storage."), "Controlla lo storage.")
        self.assertEqual(rifinisci_italiano("Il storage è pieno, nel switch no."), "Lo storage è pieno, nello switch no.")
        self.assertEqual(rifinisci_italiano("Lancia un script"), "Lancia uno script")
        self.assertEqual(rifinisci_italiano("La strada del server"), "La strada del server", "parole italiane intatte")

    def test_errori_visti_il_3_dicembre(self):
        self.assertEqual(rifinisci_italiano("Abbiamo isolato 10 hosti."), "Abbiamo isolato 10 host.")
        self.assertEqual(rifinisci_italiano("l' problema è risolto"), "il problema è risolto")
        self.assertEqual(rifinisci_italiano("L' problema è risolto"), "Il problema è risolto")

    def test_articolo_lo(self):
        self.assertEqual(rifinisci_italiano("l' script è pronto"), "lo script è pronto")
        self.assertEqual(rifinisci_italiano("l’ zero-day"), "lo zero-day")

    def test_plurali_dei_prestiti(self):
        self.assertEqual(rifinisci_italiano("Gli alerts e i ticketi aperti, i logs"), "Gli alert e i ticket aperti, i log")
        self.assertEqual(rifinisci_italiano("le policies e i proxies"), "le policy e i proxy")
        self.assertEqual(rifinisci_italiano("Patches e switches"), "Patch e switch")

    def test_italiano_giusto_resta_com_e(self):
        for giusto in ("l'host è giù", "gli agenti sono 3", "gli incidenti di ieri", "nell'ultima settimana",
                       "D'accordo, lo faccio io.", "L'agente risponde", "Il file è grande", "Microsoft Teams è aperto",
                       "un'ora", "quell'IP", "dell'endpoint", "l'8 dicembre"):
            self.assertEqual(rifinisci_italiano(giusto), giusto)

    def test_errori_della_misura_v1_6(self):
        self.assertEqual(rifinisci_italiano("Suona bene."), "Va bene.")
        self.assertEqual(rifinisci_italiano("L'agent non sta reportando alla console."), "L'agent non sta segnalando alla console.")
        self.assertEqual(rifinisci_italiano("È un false positive?"), "È un falso positivo?")
        self.assertEqual(rifinisci_italiano("Sono false positives."), "Sono falsi positivi.")
        self.assertEqual(rifinisci_italiano("10 host con la stessa hash."), "10 host con lo stesso hash.")
        self.assertEqual(rifinisci_italiano("Ho fixato la regola, checkato tutto."),
                         "Ho corretto la regola, controllato tutto.")
        for giusto in ("Il report è pronto.", "Ci suona bene domani?", "Un falso positivo.", "Mandami il report."):
            self.assertEqual(rifinisci_italiano(giusto), giusto)

    def test_ollama_deterministico(self):
        from vb.traduzione_motori import TraduttoreOllama
        import inspect
        self.assertIn('"temperature": 0, "seed": 42', inspect.getsource(TraduttoreOllama.traduci_stream))

    def test_solo_verso_l_italiano(self):
        self.assertEqual(rifinisci("We found 10 hosts.", "en"), "We found 10 hosts.")
        self.assertEqual(rifinisci("Abbiamo 10 hosts.", "it"), "Abbiamo 10 host.")


class TestPrompt(unittest.TestCase):
    def test_esempi_e_contesto(self):
        m = messaggi_interprete("Not yet.", "en", "it", ["Did you restart it?"], ambito="it_sicurezza")
        coppie = ESEMPI[("en", "it")]
        self.assertEqual(len(m), 2 * len(coppie) + 1)
        self.assertEqual([x["role"] for x in m[:2]], ["user", "assistant"])
        self.assertIn("Let me take a look at the console.", m[0]["content"])
        self.assertEqual(m[1]["content"], "Do un'occhiata alla console.")
        self.assertEqual(m[-1], {"role": "user", "content": "Context:\n- Did you restart it?\nTranslate:\nNot yet."})

    def test_esempi_fissi_prima_della_frase(self):
        # La parte che precede la frase vera deve essere identica a ogni richiesta: è quella che Ollama tiene in cache.
        a = messaggi_interprete("Uno.", "en", "it", ["x"])
        b = messaggi_interprete("Due, diversa.", "en", "it", None)
        self.assertEqual(a[:-1], b[:-1])

    def test_senza_esempi(self):
        self.assertEqual(messaggi_interprete("Ciao.", "it", "en", esempi=False),
                         [{"role": "user", "content": "Translate:\nCiao."}])

    def test_regola_dei_prestiti_solo_verso_l_italiano(self):
        self.assertIn("invariable", istruzioni_interprete("en", "it", ambito="it_sicurezza"))
        self.assertIn("stay the same in the plural", istruzioni_interprete("en", "it"))
        self.assertNotIn("invariable", istruzioni_interprete("it", "en"))
        self.assertNotIn("stay the same in the plural", istruzioni_interprete("it", "en"))
        self.assertIn("never translate them", istruzioni_interprete("en", "it"))


class TestAmbito(unittest.TestCase):
    """Generale per chi installa da zero, Informatica e sicurezza per chi aggiorna (com'era)."""

    PRIMA = ("You are a professional simultaneous interpreter. Translate the speaker's words from English to "
             "Italian. This is live speech in a work call of a cybersecurity team (SOC, EDR, IT support, tickets): ")

    def test_informatica_e_sicurezza_come_prima(self):
        """Le istruzioni di chi aggiorna non cambiano di una lettera: stesse traduzioni, stessa cache di Ollama."""
        testo = istruzioni_interprete("en", "it", "EDR", "it_sicurezza")
        self.assertTrue(testo.startswith(self.PRIMA))
        self.assertIn("Hash is masculine (lo stesso hash, un hash). Translate English idioms", testo)
        self.assertIn("(not fixare). False positive = falso positivo; the uninstall = la disinstallazione. Speak to",
                      testo)
        m = messaggi_interprete("x", "en", "it", ambito="it_sicurezza")
        self.assertEqual(m[1]["content"], "Do un'occhiata alla console.")

    def test_generale_senza_termini_di_settore(self):
        for da, a in (("en", "it"), ("it", "en"), ("fr", "de")):
            testo = istruzioni_interprete(da, a)
            for parola in ("cybersecurity", "SOC", "EDR", "endpoint", "firewall", "False positive"):
                self.assertNotIn(parola, testo, (da, a))
            esempi = " ".join(m["content"] for m in messaggi_interprete("x", da, a)[:-1])
            for parola in ("endpoint", "host", "log", "ticket", "policy", "console", "server"):
                self.assertNotRegex(esempi.lower(), rf"\b{parola}s?\b", (da, a))

    def test_stesse_lezioni_negli_esempi(self):
        from vb.traduzione_motori import ESEMPI_GENERALI
        for coppia in (("en", "it"), ("it", "en")):
            self.assertEqual(len(ESEMPI_GENERALI[coppia]), len(ESEMPI[coppia]))
        self.assertIn(("Can you hear me?", "Sì, ti sento.", "Yes, I can hear you."), ESEMPI_GENERALI[("it", "en")])

    def test_chi_installa_e_chi_aggiorna(self):
        import tempfile
        from unittest import mock
        from vb import impostazioni as imp
        self.assertEqual(imp.Impostazioni().ambito, "generale")
        with tempfile.TemporaryDirectory() as d, mock.patch.object(imp, "cartella_dati", lambda: Path(d)):
            imp.percorso_file().write_text(json.dumps({"opacita": 80}), encoding="utf-8")
            self.assertEqual(imp.carica().ambito, "it_sicurezza", "chi aggiorna resta com'era")
            imp.percorso_file().write_text(json.dumps({"ambito": "boh"}), encoding="utf-8")
            self.assertEqual(imp.carica().ambito, "generale")

    def test_la_fabbrica_passa_l_ambito(self):
        from vb import fabbrica_motori
        from vb.impostazioni import Impostazioni
        for ambito in ("generale", "it_sicurezza"):
            self.assertEqual(fabbrica_motori.costruisci(Impostazioni(ambito=ambito)).traduttore.ambito, ambito)

    def test_il_traduttore_usa_l_ambito(self):
        ricevuti = []

        class Gestore(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                ricevuti.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"message": {"content": "Ciao."}}).encode() + b"\n")

            def log_message(self, *a):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Gestore)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        for ambito, atteso in (("generale", "in a work call:"), ("it_sicurezza", "cybersecurity team")):
            t = TraduttoreOllama("qwen3:8b", f"http://127.0.0.1:{server.server_address[1]}")
            t.ambito = ambito
            "".join(t.traduci_stream("Hello.", "en", "it"))
            self.assertIn(atteso, ricevuti[-1]["messages"][0]["content"], ambito)

    def test_corpo_della_richiesta_a_ollama(self):
        ricevuti = []

        class Gestore(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                ricevuti.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(200)
                self.end_headers()
                for pezzo in ("Non ancora, ", "lo faccio subito."):
                    self.wfile.write(json.dumps({"message": {"content": pezzo}}).encode() + b"\n")

            def log_message(self, *a):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Gestore)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        t = TraduttoreOllama("qwen3:8b", f"http://127.0.0.1:{server.server_address[1]}")
        uscita = "".join(t.traduci_stream("Not yet, I'll do it now.", "en", "it", contesto=["Did you restart it?"]))
        self.assertEqual(uscita, "Non ancora, lo faccio subito.")
        messaggi = ricevuti[0]["messages"]
        self.assertEqual(messaggi[0]["role"], "system")
        self.assertTrue(messaggi[0]["content"].endswith("/no_think"))
        self.assertEqual(messaggi[-1]["content"], "Context:\n- Did you restart it?\nTranslate:\nNot yet, I'll do it now.")
        self.assertGreater(len(messaggi), 10, "gli esempi ci sono")
        t.esempi = False
        "".join(t.traduci_stream("Hi.", "en", "it"))
        self.assertEqual(len(ricevuti[1]["messages"]), 2)


class _TraduttoreConContesto:
    cloud = False
    usa_contesto = True

    def __init__(self, uscite):
        self.uscite, self.chiamate = list(uscite), []

    def traduci_stream(self, testo, da, a, contesto=None):
        self.chiamate.append((testo, contesto))
        yield self.uscite.pop(0) if self.uscite else "Ok."


class _STT:
    def __init__(self, testi, lingua):
        self.testi, self.lingua = list(testi), lingua

    def trascrivi(self, audio, lingua=None, **k):
        return Trascrizione(self.testi.pop(0), self.lingua)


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


class TestContestoNellaPipeline(unittest.TestCase):
    def pipeline(self, testi, uscite, **imp):
        self.sottotitoli = []

        class Eventi:
            def __getattr__(s, nome):
                return lambda *a: None

            def sottotitolo_loro(s, traduzione, originale, definitivo):
                if definitivo:
                    self.sottotitoli.append(traduzione)

        trad = _TraduttoreConContesto(uscite)
        imp.setdefault("rileva_lingua_auto", False)
        p = PipelineVoiceBridge(Impostazioni(**imp), _STT(testi, "en"), trad, _Sintesi(), lambda a, sr: None,
                                eventi=Eventi())
        self.addCleanup(p.chiudi)
        return p, trad

    def test_la_seconda_frase_arriva_col_contesto(self):
        p, trad = self.pipeline(["Did you restart the agent?", "Not yet, I'll do it now."],
                                ["Hai riavviato l'agent?", "Non ancora, lo faccio subito."])
        for _ in range(2):
            p._q_loro.put(("finale", np.zeros(FREQ, np.float32)))
        self.assertTrue(_attendi(lambda: len(self.sottotitoli) == 2))
        self.assertEqual(trad.chiamate[0], ("Did you restart the agent?", None))
        self.assertEqual(trad.chiamate[1], ("Not yet, I'll do it now.", ["Did you restart the agent?"]))

    def test_rifinitura_sui_sottotitoli(self):
        p, _ = self.pipeline(["We found 10 hosts."], ["Abbiamo trovato 10 hosti."])
        p._q_loro.put(("finale", np.zeros(FREQ, np.float32)))
        self.assertTrue(_attendi(lambda: self.sottotitoli))
        self.assertEqual(self.sottotitoli[0], "Abbiamo trovato 10 host.")

    def test_niente_contesto_col_mascheramento(self):
        # Col cloud e il mascheramento attivo il contesto non passa dal mascheratore: non deve partire.
        p, trad = self.pipeline(["Isolate 10.0.0.5 now.", "Then call me."], ["Isola [IP1] adesso.", "Poi chiamami."],
                                solo_locale=False)
        trad.cloud = True
        p.maschera_attiva = True
        for _ in range(2):
            p._q_loro.put(("finale", np.zeros(FREQ, np.float32)))
        self.assertTrue(_attendi(lambda: len(self.sottotitoli) == 2))
        self.assertEqual([c for _, c in trad.chiamate], [None, None])
        self.assertNotIn("10.0.0.5", str(trad.chiamate))

    def test_motore_senza_contesto_funziona_come_prima(self):
        class Vecchio:
            cloud = False

            def traduci_stream(self, testo, da, a):
                yield "Va bene."

        p = PipelineVoiceBridge(Impostazioni(rileva_lingua_auto=False), _STT(["Ok.", "Fine."], "en"), Vecchio(),
                                _Sintesi(), lambda a, sr: None)
        self.addCleanup(p.chiudi)
        visti = []
        p.eventi.sottotitolo_loro = lambda t, o, d: d and visti.append(t)
        for _ in range(2):
            p._q_loro.put(("finale", np.zeros(FREQ, np.float32)))
        self.assertTrue(_attendi(lambda: len(visti) == 2))


class TestComandoTraduzioni(unittest.TestCase):
    def test_giudizio(self):
        from collaudo_voicebridge import giudica_traduzione as g
        self.assertEqual(g("Fatelo controllare.", ["Lo controllo."], ["Fatelo"]), "KO")
        self.assertEqual(g("Lo controllo!", ["Lo controllo."], ["Fatelo"]), "OK")
        self.assertEqual(g("Lo verifico io.", ["Lo controllo."], [""]), "GUARDA")
        self.assertEqual(g("È successo nelle ultime settimane.", ["È successo nell'ultima settimana."], ["settimane"]), "KO")
        self.assertEqual(g("L' problema è qui.", ["Il problema è qui."], ["l' problema"]), "KO")

    def test_frasi_di_prova_ben_formate(self):
        from collaudo_voicebridge import FRASI_TRADUZIONI, leggi_csv
        righe = leggi_csv(FRASI_TRADUZIONI)
        self.assertGreaterEqual(len(righe), 20)
        self.assertEqual(len({r["id"] for r in righe}), len(righe))
        for r in righe:
            self.assertIn((r["da"], r["a"]), {("en", "it"), ("it", "en")}, r["id"])
            self.assertTrue(r["attese"].strip(), r["id"])
        # i sei errori della prova dal vivo ci sono tutti
        testi = {r["testo"] for r in righe}
        for t in ("Let me check that.", "You're welcome.", "Fine, thanks.", "It happened within the last week."):
            self.assertIn(t, testi)

    def test_gli_esempi_del_prompt_non_sono_le_frasi_di_prova(self):
        # Altrimenti il collaudo misurerebbe la memoria degli esempi, non la qualità.
        from collaudo_voicebridge import FRASI_TRADUZIONI, leggi_csv
        prova = {r["testo"] for r in leggi_csv(FRASI_TRADUZIONI)}
        esempi = {o for coppie in ESEMPI.values() for _, o, _ in coppie}
        self.assertEqual(prova & esempi, set())


if __name__ == "__main__":
    unittest.main()


class TestRifinituraFrancese(unittest.TestCase):
    """Prova multilingua 1.11.98: «Le sauvegardes», «Le dépenses» (articolo singolare davanti a un plurale)."""

    def test_articolo_plurale(self):
        from vb.traduzione_motori import rifinisci
        self.assertEqual(rifinisci("Le sauvegardes sont prêtes.", "fr"), "Les sauvegardes sont prêtes.")
        self.assertEqual(rifinisci("Vérifiez le dépenses.", "fr"), "Vérifiez les dépenses.")

    def test_resta_com_e(self):
        from vb.traduzione_motori import rifinisci
        for t in ("Tu le manges.", "Le temps presse.", "Le serveur est prêt.", "La machine.", "Je ne le donnes pas.",
                  "Les dépenses."):
            self.assertEqual(rifinisci(t, "fr"), t)
        self.assertEqual(rifinisci("Le sauvegardes", "es"), "Le sauvegardes", "solo in francese")


class TestProfiliDiProva(unittest.TestCase):
    """Ogni versione si prova in due profili: le impostazioni salvate e quelle di chi installa da zero."""

    def test_standard_tiene_solo_i_dispositivi(self):
        import importlib
        from vb.impostazioni import Impostazioni
        collaudo = importlib.import_module("collaudo_voicebridge")
        salvate = Impostazioni(microfono="Jabra", microfono_virtuale="CABLE Input", motore_voce="clone_cloud",
                               solo_locale=False, voce_elevenlabs="id-voce", mia_lingua="it",
                               lingua_interlocutore="de", voce_piper_it="C:/voci/it.onnx",
                               modello_whisper="large-v3-turbo", modello_ollama="qwen3:8b")
        from vb.configurazione_iniziale import ProfiloPC
        standard = collaudo.impostazioni_profilo("standard", salvate, pc=ProfiloPC("GTX 1650 Ti", 4.0, 16))
        # i modelli che la configurazione sceglie per questa scheda, le voci installate su questo PC
        self.assertEqual((standard.modello_whisper, standard.whisper_su_gpu, standard.modello_ollama),
                         ("small", True, MODELLO_4B))
        self.assertEqual(standard.voce_piper_it, "C:/voci/it.onnx")
        self.assertEqual((standard.microfono, standard.microfono_virtuale, standard.lingua_interlocutore),
                         ("Jabra", "CABLE Input", "de"))
        self.assertEqual((standard.motore_voce, standard.solo_locale, standard.voce_elevenlabs),
                         (Impostazioni().motore_voce, True, ""))
        self.assertIs(collaudo.impostazioni_profilo("salvate", salvate), salvate)
        self.assertEqual(salvate.motore_voce, "clone_cloud", "le impostazioni salvate non cambiano")


class TestMemoriaVideo(unittest.TestCase):
    """Prova finale su un portatile con meno memoria video della 3090 (12 dic)."""

    def test_contesto_ollama_fisso_in_precarico_e_traduzione(self):
        import json
        from unittest import mock
        corpi = []

        class Risposta:
            def __init__(self, req):
                corpi.append(json.loads(req.data))

            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def read(self, *_):
                return b""

            def __iter__(self):
                return iter([b'{"message": {"content": "ciao"}}'])

        t = TraduttoreOllama("qwen3:8b", termini="EDR, SIEM")
        with mock.patch("urllib.request.urlopen", lambda req, timeout=None: Risposta(req)):
            t.precarica()
            list(t.traduci_stream("hello", "en", "it"))
        self.assertEqual([c["options"]["num_ctx"] for c in corpi], [4096, 4096])
        self.assertEqual(TraduttoreOllama("qwen3:8b", termini="x" * 5000).contesto, 8192)

    def test_avviso_se_i_modelli_non_stanno_nella_scheda(self):
        from vb.configurazione_iniziale import ProfiloPC, avviso_memoria_video, scegli_motori
        from vb.impostazioni import Impostazioni
        imp = Impostazioni(modello_whisper="large-v3-turbo", whisper_su_gpu=True, modello_ollama="qwen3:8b")
        self.assertEqual(avviso_memoria_video(imp, ProfiloPC("RTX 3090", 24.0, 32)), "")
        avviso = avviso_memoria_video(imp, ProfiloPC("RTX 3050 Laptop", 6.0, 16))
        self.assertIn("ne ha 6", avviso)
        self.assertIn("qwen3:4b", avviso)
        self.assertEqual(avviso_memoria_video(imp, ProfiloPC("", 0, 16)), "", "senza NVIDIA niente avviso")
        # la scelta della configurazione iniziale sta sempre nella scheda che l'ha scelta
        # 4 GB con un modello diverso da quello scelto per la scheda: avviso
        tutto_su_gpu = Impostazioni(modello_whisper="small", whisper_su_gpu=True, modello_ollama="qwen3:8b")
        self.assertIn("ne ha 4", avviso_memoria_video(tutto_su_gpu, ProfiloPC("GTX 1650 Ti", 4.0, 16)))
        # «qwen3:4b» all'avvio diventa da solo la versione instruct: nessun avviso sul modello che sta per sparire
        # (prova 1.12.3 sul portatile: l'avviso mandava in Impostazioni e 10 s dopo il cambio era già fatto)
        vecchio = Impostazioni(modello_whisper="small", whisper_su_gpu=True, modello_ollama="qwen3:4b")
        self.assertEqual(avviso_memoria_video(vecchio, ProfiloPC("GTX 1650 Ti", 4.0, 16)), "")
        for gb in (2.5, 3, 3.9, 4, 6, 8, 10, 12, 16, 24):
            scelta = scegli_motori(ProfiloPC("GPU", float(gb), 16))
            s = Impostazioni(modello_whisper=scelta.modello_whisper, whisper_su_gpu=scelta.whisper_su_gpu,
                             modello_ollama=scelta.modello_ollama)
            self.assertEqual(avviso_memoria_video(s, ProfiloPC("GPU", float(gb), 16)), "", gb)
