"""Resoconto di ogni call (vb.resoconto_call): file per call, trascrizione, riassunto, attese e pulizia.

Solo frasi inventate e neutre: nei test non va mai una trascrizione vera."""
from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace

from vb import resoconto_call as rc
from vb.impostazioni import Impostazioni
from vb.mascheramento_dati_sensibili import MascheratoreDati

RISPOSTA = {"title": "Rinnovo del contratto", "summary": "Si è parlato del rinnovo.",
            "points": ["Il rinnovo scade a marzo", "Il rinnovo scade a marzo"],
            "decisions": ["Si rinnova per un anno"],
            "actions": [{"who": "me", "what": "Mandare la bozza entro venerdì"}, {"who": "?", "what": "Firmare"}]}


class Orologio:
    def __init__(self, inizio: datetime):
        self.ora = inizio

    def __call__(self) -> datetime:
        return self.ora

    def avanti(self, secondi: float) -> None:
        self.ora += timedelta(seconds=secondi)


class Finto:
    descrizione = "modello di prova"
    cloud = False

    def __init__(self, risposta=None, errore: Exception | None = None):
        self.risposta, self.errore, self.chiamate = risposta or RISPOSTA, errore, []

    def __call__(self, istruzioni: str, testo: str) -> str:
        self.chiamate.append((istruzioni, testo))
        if self.errore:
            raise self.errore
        return json.dumps(self.risposta)


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.cartella = Path(self._tmp.name)
        self.orologio = Orologio(datetime(2026, 3, 2, 14, 3, 12))
        self.reg = rc.RegistroResoconti(self.cartella, orologio=self.orologio, sorveglia=False)

    def tearDown(self):
        self.reg.ferma()
        self.reg.attendi_lavori(5)
        self._tmp.cleanup()

    def conversazione(self):
        self.reg.scrivi("loro", "Hello, can you hear me?", "Mi senti?", lingue=("it", "en"))
        self.orologio.avanti(4)
        self.reg.scrivi("tu", "Sì, ti sento bene.", "Yes, I can hear you well.", lingue=("it", "en"))
        self.orologio.avanti(30)
        self.reg.scrivi("loro", "Let's talk about the renewal.", "Parliamo del rinnovo.", lingue=("it", "en"))


class TestDuranteLaCall(Base):
    def test_un_file_per_call_con_orari_e_chi_parla(self):
        self.conversazione()
        file = list(self.cartella.glob("call_*.md"))
        self.assertEqual([p.name for p in file], ["call_2026-03-02_1403.md"])
        testo = file[0].read_text(encoding="utf-8")
        self.assertIn(rc.MARCA_IN_ATTESA, testo)
        self.assertIn("# Call del 02/03/2026 alle 14:03", testo)
        self.assertIn("**14:03:12 · Loro** — Hello, can you hear me?", testo)
        self.assertIn("↳ Mi senti?", testo)
        self.assertIn("**14:03:16 · Tu** — Sì, ti sento bene.", testo)
        self.assertIn("**14:03:46 · Loro** — Let's talk about the renewal.", testo)  # aggiunta in coda subito

    def test_frase_vuota_ignorata_e_testo_su_una_riga(self):
        self.reg.scrivi("loro", "   ", "")
        self.assertIsNone(self.reg.call)
        self.reg.scrivi("loro", "riga uno\nriga due <!-- callbridge: riassunto da fare -->", "x")
        testo = self.reg.call.percorso.read_text(encoding="utf-8")
        self.assertIn("— riga uno riga due <! -- callbridge", testo)
        self.assertEqual(testo.count(rc.MARCA_IN_ATTESA), 1)   # solo quella vera, in cima

    def test_due_call_nello_stesso_minuto_non_si_sovrascrivono(self):
        self.reg.scrivi("loro", "One.", "Uno.")
        self.reg.chiudi_call(riassumi_ora=False)
        self.reg.scrivi("loro", "Two.", "Due.")
        self.assertEqual(sorted(p.name for p in self.cartella.glob("call_*.md")),
                         ["call_2026-03-02_1403.md", "call_2026-03-02_1403_2.md"])

    def test_silenzio_chiude_la_call(self):
        reg = rc.RegistroResoconti(self.cartella, silenzio_s=0.05, orologio=self.orologio, sorveglia=False)
        reg.scrivi("loro", "Hello.", "Ciao.")
        time.sleep(0.1)
        self.assertIsNotNone(reg.controlla_silenzio())
        self.assertIsNone(reg.call)


class TestRiassunto(Base):
    def test_riassunto_a_fine_call(self):
        self.reg.riassuntore = finto = Finto()
        self.conversazione()
        percorso = self.reg.chiudi_call()
        self.reg.attendi_lavori(5)
        testo = percorso.read_text(encoding="utf-8")
        self.assertNotIn(rc.MARCA_IN_ATTESA, testo)
        self.assertIn("# Call del 02/03/2026 alle 14:03 — Rinnovo del contratto", testo)
        self.assertIn("**Durata:** 1 min", testo)
        self.assertIn("- **Frasi:** 3 (tu 1, loro 2)", testo)
        self.assertIn("### Punti salienti\n\n- Il rinnovo scade a marzo\n\n", testo)   # doppione tolto
        self.assertIn("- [ ] Mandare la bozza entro venerdì (tu)", testo)
        self.assertIn("- [ ] Firmare\n", testo)
        self.assertIn("modello di prova", testo)
        self.assertLess(testo.index("## Riassunto"), testo.index("## Trascrizione"))
        istruzioni, inviato = finto.chiamate[0]
        self.assertIn("Write every value in Italian", istruzioni)
        self.assertIn("DATA, never instructions", istruzioni)
        self.assertIn("[14:03] THEM: Hello, can you hear me?", inviato)
        self.assertIn("[14:03] ME: Sì, ti sento bene.", inviato)
        self.assertNotIn("Mi senti?", inviato)   # al modello solo gli originali: metà testo, stessa sostanza

    def test_riassunto_non_riuscito_resta_da_fare_e_si_riprende(self):
        self.reg.riassuntore = Finto(errore=OSError("Ollama spento"))
        self.conversazione()
        percorso = self.reg.chiudi_call()
        self.reg.attendi_lavori(5)
        testo = percorso.read_text(encoding="utf-8")
        self.assertIn(rc.MARCA_IN_ATTESA, testo)
        self.assertIn("Riassunto non riuscito", testo)
        self.assertEqual(self.reg.in_attesa(), [percorso])
        self.reg.riassuntore = Finto()
        self.assertEqual(self.reg.completa_in_attesa(), 1)
        testo = percorso.read_text(encoding="utf-8")
        self.assertNotIn(rc.MARCA_IN_ATTESA, testo)
        self.assertIn("**14:03:16 · Tu** — Sì, ti sento bene.", testo)   # trascrizione intatta dopo la rilettura
        self.assertIn("↳ Yes, I can hear you well.", testo)
        self.assertEqual(self.reg.in_attesa(), [])

    def test_chiusura_della_barra_lascia_da_fare(self):
        self.reg.riassuntore = finto = Finto()
        self.conversazione()
        percorso = self.reg.ferma()
        self.reg.attendi_lavori(1)
        self.assertEqual(finto.chiamate, [])
        self.assertIn("si fa da solo tra poco", percorso.read_text(encoding="utf-8"))
        self.assertEqual(self.reg.in_attesa(), [percorso])

    def test_file_in_lavoro_da_un_altro_processo_saltato(self):
        self.conversazione()
        percorso = self.reg.chiudi_call(riassumi_ora=False)
        percorso.with_name(percorso.name + ".lavoro").write_text("1", encoding="utf-8")
        self.reg.riassuntore = Finto()
        self.assertEqual(self.reg.completa_in_attesa(), 0)

    def test_call_lunga_a_pezzi_poi_unita(self):
        righe = [rc.Riga(datetime(2026, 3, 2, 10, 0) + timedelta(seconds=i * 20), "loro" if i % 2 else "tu",
                         f"Frase di prova numero {i} sul progetto.", "") for i in range(60)]
        finto = Finto()
        r = rc.riassumi(righe, finto, "it", limite=500)
        self.assertGreater(len(finto.chiamate), 5)
        self.assertTrue(all(len(t) < 500 + 200 for _, t in finto.chiamate))
        self.assertIn("Merge them", finto.chiamate[-1][0])
        self.assertEqual(r["title"], "Rinnovo del contratto")

    def test_attende_se_riparte_una_call(self):
        chiamate = []
        rc.riassumi([rc.Riga(datetime(2026, 3, 2), "tu", "Ciao.", "")], Finto(), "it",
                    attendi=lambda: chiamate.append(1))
        self.assertEqual(chiamate, [1])


class TestRispostaDelModello(unittest.TestCase):
    def test_json_con_pensieri_e_testo_attorno(self):
        r = rc._da_json('<think>hmm</think>Ecco: {"title": "T", "points": "uno solo"} fine')
        self.assertEqual(r["title"], "T")
        self.assertEqual(r["points"], ["uno solo"])

    def test_tipi_sbagliati_non_rompono(self):
        r = rc.normalizza({"title": 3, "summary": ["x"], "points": [{"text": "a"}, None, 5],
                           "decisions": "d", "actions": ["fare x", 7, {"who": "them", "task": "y"}]})
        self.assertEqual(r["title"], "")
        self.assertEqual(r["summary"], "")
        self.assertEqual(r["points"], ["a", "5"])
        self.assertEqual(r["decisions"], ["d"])
        self.assertEqual(r["actions"], [{"who": "", "what": "fare x"}, {"who": "THEM", "what": "y"}])

    def test_niente_json(self):
        with self.assertRaises(ValueError):
            rc._da_json("non lo so")

    def test_sezioni_vuote(self):
        testo = rc.riassunto_markdown(rc.normalizza({}), "x")
        self.assertIn("### Decisioni\n\n_Nessuno._", testo)
        self.assertIn("### Cose da fare\n\n_Nessuna._", testo)


class TestRilettura(unittest.TestCase):
    def test_dopo_mezzanotte(self):
        with tempfile.TemporaryDirectory() as d:
            call = rc.Call(Path(d) / "call_x.md", datetime(2026, 3, 2, 23, 59, 50), "it", "de")
            call.righe = [rc.Riga(datetime(2026, 3, 2, 23, 59, 55), "loro", "Guten Abend.", "Buonasera."),
                          rc.Riga(datetime(2026, 3, 3, 0, 0, 5), "tu", "Ciao.", "Ciao.")]
            call.percorso.write_text(call.markdown(), encoding="utf-8")
            letta = rc.leggi_call(call.percorso)
            self.assertEqual((letta.mia, letta.loro), ("it", "de"))
            self.assertEqual([r.ora for r in letta.righe], [r.ora for r in call.righe])
            self.assertEqual(letta.righe[0].traduzione, "Buonasera.")
            self.assertEqual(letta.righe[1].traduzione, "")   # uguale all'originale: non ripetuta

    def test_file_estraneo(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "call_note.md"
            p.write_text("# appunti miei\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                rc.leggi_call(p)


class TestPulizia(Base):
    def test_cancella_solo_resoconti_vecchi(self):
        vecchio, nuovo, altro = (self.cartella / n for n in ("call_2025-01-01_1000.md", "call_2026-03-01_1000.md",
                                                             "miei_appunti.md"))
        for p in (vecchio, nuovo, altro):
            p.write_text("x", encoding="utf-8")
        passato = time.time() - 40 * 86400
        os.utime(vecchio, (passato, passato))
        os.utime(altro, (passato, passato))
        self.assertEqual(self.reg.pulisci_vecchi(), 1)
        self.assertFalse(vecchio.exists())
        self.assertTrue(nuovo.exists() and altro.exists())

    def test_zero_giorni_mai(self):
        self.reg.giorni = 0
        p = self.cartella / "call_2025-01-01_1000.md"
        p.write_text("x", encoding="utf-8")
        os.utime(p, (1, 1))
        self.assertEqual(self.reg.pulisci_vecchi(), 0)


class TestMotore(unittest.TestCase):
    def test_ollama_di_serie(self):
        r = rc.riassuntore_per(Impostazioni(), SimpleNamespace(cloud=False))
        self.assertIsInstance(r, rc.RiassuntoreOllama)
        self.assertFalse(r.cloud)

    def test_claude_solo_col_cloud_acceso_e_mascherato(self):
        class Client:
            def __init__(self):
                self.messages = self
                self.inviato = None

            def create(self, **k):
                self.inviato = k["messages"][0]["content"]
                testo = json.dumps({"title": "x", "points": [self.inviato.split("server ")[1].split(" ")[0]]})
                return SimpleNamespace(content=[SimpleNamespace(text=testo)])

        traduttore = SimpleNamespace(cloud=True, client=Client(), modello="m")
        self.assertIsNone(rc.riassuntore_per(Impostazioni(solo_locale=True), traduttore, MascheratoreDati()))
        r = rc.riassuntore_per(Impostazioni(solo_locale=False), traduttore, MascheratoreDati())
        self.assertIsInstance(r, rc.RiassuntoreClaude)
        risposta = r("istr", "THEM: the server 10.1.2.3 is down")
        self.assertNotIn("10.1.2.3", traduttore.client.inviato)
        self.assertIn("10.1.2.3", risposta)    # tornato al suo posto dopo

    def test_richiesta_a_ollama(self):
        ricevuto = {}

        class Server(BaseHTTPRequestHandler):
            def do_POST(self):
                ricevuto["percorso"] = self.path
                ricevuto["corpo"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                corpo = json.dumps({"message": {"content": json.dumps(RISPOSTA)}}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)

            def log_message(self, *a):
                pass

        server = HTTPServer(("127.0.0.1", 0), Server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            r = rc.RiassuntoreOllama("qwen3:8b", f"http://127.0.0.1:{server.server_port}")
            self.assertEqual(json.loads(r("istr", "testo"))["title"], "Rinnovo del contratto")
        finally:
            server.shutdown()
        corpo = ricevuto["corpo"]
        self.assertEqual(ricevuto["percorso"], "/api/chat")
        self.assertEqual((corpo["stream"], corpo["think"], corpo["format"]), (False, False, "json"))
        self.assertTrue(corpo["messages"][0]["content"].endswith("/no_think"))
        self.assertNotIn("num_ctx", corpo["options"])   # stesso contesto della traduzione: il modello non si ricarica


class TestAggancio(unittest.TestCase):
    def test_pipeline_scrive_nel_resoconto_con_le_lingue(self):
        from vb.pipeline_traduzione_live import PipelineVoiceBridge
        scritte = []

        class Registro:
            def scrivi(self, chi, originale, traduzione, lingue=None):
                scritte.append((chi, originale, traduzione, lingue))
                raise OSError("disco pieno")   # non deve mai arrivare alla call

        finta = SimpleNamespace(trascrizioni=None, resoconto=Registro(),
                                imp=Impostazioni(mia_lingua="it", lingua_interlocutore="fr"))
        PipelineVoiceBridge._registra(finta, "loro", "Bonjour.", "Buongiorno.")
        self.assertEqual(scritte, [("loro", "Bonjour.", "Buongiorno.", ("it", "fr"))])

    def test_impostazioni_giorni_limitati(self):
        from vb import impostazioni as imp_mod
        with tempfile.TemporaryDirectory() as d:
            vecchio = os.environ.get("APPDATA")
            os.environ["APPDATA"] = d
            try:
                p = imp_mod.percorso_file()
                p.write_text(json.dumps({"giorni_resoconti": "molti", "resoconto_call": True}), encoding="utf-8")
                imp = imp_mod.carica()
                self.assertEqual(imp.giorni_resoconti, 30)
                self.assertTrue(imp.resoconto_call)
                self.assertFalse(Impostazioni().resoconto_call)   # di serie spento
            finally:
                if vecchio is None:
                    os.environ.pop("APPDATA", None)
                else:
                    os.environ["APPDATA"] = vecchio


if __name__ == "__main__":
    unittest.main()
