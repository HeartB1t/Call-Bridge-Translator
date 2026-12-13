"""Con «Proteggi IP, hostname, utenti e mail» acceso e un traduttore cloud, il testo esce mascherato ([IP1]...),
ma nelle trascrizioni e nel resoconto della call devono restare i dati VERI (domanda del 13 dic)."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from test_pipeline_streaming import Registro, SintesiFinta, attendi  # noqa: E402

from vb.impostazioni import Impostazioni  # noqa: E402
from vb.mascheramento_dati_sensibili import MascheratoreDati  # noqa: E402
from vb.pipeline_traduzione_live import PipelineVoiceBridge  # noqa: E402
from vb.registro_trascrizioni import RegistroTrascrizioni  # noqa: E402
from vb.resoconto_call import RegistroResoconti  # noqa: E402
from vb.riconoscimento_whisper import Trascrizione  # noqa: E402
from vb.segmentatore_vad import FREQ  # noqa: E402

FRASE = "The server 10.1.2.3 and admin@example.com are down."


class STT:
    def trascrivi(self, audio, lingua=None, **opzioni):
        return Trascrizione(FRASE, "en")


class TraduttoreCloudFinto:
    """Come un servizio cloud: riceve il testo mascherato e risponde coi segnaposto al loro posto."""
    cloud = True

    def __init__(self):
        self.ricevuto = []

    def traduci_stream(self, testo, da, a):
        self.ricevuto.append(testo)
        yield testo.replace("The server", "Il server").replace("are down.", "sono giù.")


class TestDatiVeriNeiFile(unittest.TestCase):
    def test_trascrizioni_e_resoconto_coi_dati_veri(self):
        cartella = Path(tempfile.mkdtemp())
        trad = TraduttoreCloudFinto()
        resoconti = RegistroResoconti(cartella / "resoconti", sorveglia=False)
        p = PipelineVoiceBridge(Impostazioni(solo_locale=False, salva_trascrizioni=True), STT(), trad,
                                SintesiFinta(), lambda a, s: None, mascheratore=MascheratoreDati(),
                                eventi=Registro(), resoconto=resoconti)
        self.addCleanup(p.chiudi)
        p.trascrizioni = RegistroTrascrizioni(cartella / "trascrizioni")
        p._q_loro.put(("finale", np.full(2 * FREQ, 0.05, np.float32), time.monotonic()))
        self.assertTrue(attendi(lambda: any((cartella / "trascrizioni").glob("*.txt"))
                                and any((cartella / "resoconti").glob("*.md"))))
        time.sleep(0.1)
        self.assertNotIn("10.1.2.3", trad.ricevuto[0], "verso il cloud il dato parte mascherato")
        for file in [*(cartella / "trascrizioni").glob("*.txt"), *(cartella / "resoconti").glob("*.md")]:
            testo = file.read_text(encoding="utf-8")
            self.assertIn("Il server 10.1.2.3", testo, file.name)
            self.assertIn("admin@example.com", testo, file.name)
            self.assertNotIn("[IP", testo, file.name)
            self.assertNotIn("[EMAIL", testo, file.name)


class _ServerOpenAI:
    """Finto OpenAI su 127.0.0.1: risponde col riassunto e ripete i segnaposto che riceve."""

    def __init__(self, test, codice_prima=None):
        import json
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer
        self.ricevuti = []
        server = self

        class Gestore(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                corpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                server.ricevuti.append(corpo)
                if codice_prima and len(server.ricevuti) == 1:
                    self.send_response(codice_prima)
                    self.end_headers()
                    return
                testo = corpo["messages"][1]["content"]
                segnaposto = [p for p in testo.replace("]", "] ").split() if p.startswith("[")]
                risposta = json.dumps({"title": "Guasto", "summary": "Giù: " + " ".join(segnaposto),
                                       "points": segnaposto})
                dati = json.dumps({"choices": [{"message": {"content": risposta}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(dati)))
                self.end_headers()
                self.wfile.write(dati)

        self.httpd = HTTPServer(("127.0.0.1", 0), Gestore)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        test.addCleanup(self.httpd.shutdown)
        self.url = f"http://127.0.0.1:{self.httpd.server_port}/v1/chat/completions"


class TestRiassuntoConOgniServizio(unittest.TestCase):
    """Richiesta del 13 dic: il resoconto con riassunto anche per chi traduce con OpenAI, DeepL o Google."""

    def setUp(self):
        self.cartella = Path(tempfile.mkdtemp())

    def riassunto_nel_file(self, riassuntore):
        reg = RegistroResoconti(self.cartella, sorveglia=False)
        self.addCleanup(reg.ferma)
        reg.configura(riassuntore)
        reg.scrivi("loro", FRASE, "Il server 10.1.2.3 e admin@example.com sono giù.", lingue=("it", "en"))
        percorso = reg.chiudi_call(riassumi_ora=False)
        self.assertTrue(reg.completa(reg_call_da_file(percorso)))
        return percorso.read_text(encoding="utf-8")

    def test_openai_maschera_e_rimette_i_dati_veri(self):
        from vb.resoconto_call import RiassuntoreOpenAI, riassuntore_per
        from vb.traduttori_cloud import TraduttoreOpenAI
        server = _ServerOpenAI(self, codice_prima=400)     # il primo modello rifiuta reasoning_effort
        trad = TraduttoreOpenAI("chiave-di-prova", modello="gpt-5-mini", url=server.url)
        r = riassuntore_per(Impostazioni(solo_locale=False), trad, MascheratoreDati())
        self.assertIsInstance(r, RiassuntoreOpenAI)
        self.assertNotIn("chiave", repr(r))
        testo = self.riassunto_nel_file(r)
        inviato = repr(server.ricevuti)
        self.assertNotIn("10.1.2.3", inviato)
        self.assertNotIn("admin@example.com", inviato)
        self.assertIn("reasoning_effort", repr(server.ricevuti[0]))
        self.assertNotIn("reasoning_effort", repr(server.ricevuti[-1]))
        self.assertIn("10.1.2.3 admin@example.com", testo.split("## Trascrizione")[0])
        self.assertIn("OpenAI (gpt-5-mini)", testo)
        self.assertNotIn("[IP", testo)
        self.assertNotIn("[EMAIL", testo)

    def test_deepl_e_google_riassumono_con_ollama_in_locale(self):
        from vb.resoconto_call import RiassuntoreOllama, riassuntore_per
        from vb.traduttori_cloud import TraduttoreDeepL, TraduttoreGoogle
        for trad in (TraduttoreDeepL("k"), TraduttoreGoogle("k")):
            r = riassuntore_per(Impostazioni(solo_locale=False, modello_ollama="qwen3:8b"), trad, MascheratoreDati())
            self.assertIsInstance(r, RiassuntoreOllama)
            self.assertFalse(r.cloud)
            self.assertIn(trad.nome, r.nota_se_fallisce)

    def test_ollama_spento_lo_dice_nel_file(self):
        from vb.resoconto_call import riassuntore_per
        from vb.traduttori_cloud import TraduttoreDeepL
        r = riassuntore_per(Impostazioni(solo_locale=False, indirizzo_ollama="http://127.0.0.1:9"),
                            TraduttoreDeepL("k"), MascheratoreDati())
        reg = RegistroResoconti(self.cartella, sorveglia=False)
        self.addCleanup(reg.ferma)
        reg.configura(r)
        reg.scrivi("loro", FRASE, "Il server 10.1.2.3 è giù.", lingue=("it", "en"))
        percorso = reg.chiudi_call(riassumi_ora=False)
        self.assertFalse(reg.completa(reg_call_da_file(percorso)))
        testo = percorso.read_text(encoding="utf-8")
        self.assertIn("DeepL traduce ma non sa riassumere", testo)
        self.assertIn("10.1.2.3", testo)

    def test_solo_locale_niente_esce(self):
        from vb.resoconto_call import riassuntore_per
        from vb.traduttori_cloud import TraduttoreOpenAI
        self.assertIsNone(riassuntore_per(Impostazioni(solo_locale=True), TraduttoreOpenAI("k"), MascheratoreDati()))


def reg_call_da_file(percorso):
    from vb.resoconto_call import leggi_call
    return leggi_call(percorso)


if __name__ == "__main__":
    unittest.main()
