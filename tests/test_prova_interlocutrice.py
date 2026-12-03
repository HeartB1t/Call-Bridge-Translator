"""Dalla prova con l'interlocutore simulato sulla 1.7 beta: aggiunte non dette nella traduzione verso la call,
"Fatemi sapere", sigle lette male dal clone, connessione ElevenLabs a freddo, errore alla chiusura."""
import http.client
import json
import os
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from test_pipeline_streaming import Registro, SintesiFinta, STTFinto, TraduttoreFinto, attendi, parla  # noqa: E402

from vb.impostazioni import Impostazioni  # noqa: E402
from vb.pipeline_traduzione_live import PipelineVoiceBridge  # noqa: E402
from vb.sintesi_vocale_motori import ErroreElevenLabs, SintesiElevenLabs, pronuncia_sigle  # noqa: E402
from vb.traduzione_motori import ESEMPI, istruzioni_interprete, nomi_aggiunti, rifinisci_italiano  # noqa: E402


class TestNomiAggiunti(unittest.TestCase):
    def test_caso_della_prova(self):
        self.assertEqual(nomi_aggiunti("Ciao. Sì, ti sento bene.", "Hi Interlocutrice, this is John. I can hear you well."),
                         ["Interlocutrice", "John"])

    def test_nomi_detti_sigle_giorni_e_glossario_vanno_bene(self):
        self.assertEqual(nomi_aggiunti("Ci sentiamo lunedì con Marco", "Talk to you Monday with Marco."), [])
        self.assertEqual(nomi_aggiunti("Ho aggiornato la console", "I updated the EDR console. I'm done."), [])
        self.assertEqual(nomi_aggiunti("aggiorna l'agent", "Update the Agent Handler.", ["Agent Handler", "Handler"]),
                         [])
        self.assertEqual(nomi_aggiunti("Sì.", "Yes. Okay."), [])

    def test_istruzione_contro_le_aggiunte(self):
        self.assertIn("never add greetings, names", istruzioni_interprete("it", "en"))
        self.assertIn("Fammi sapere", istruzioni_interprete("en", "it"))


class TestFraseConNomiTrattenuta(unittest.TestCase):
    def test_non_va_nella_call_senza_il_tuo_invia(self):
        reg = Registro()
        riprodotte = []
        trad = TraduttoreFinto("Hi Interlocutrice, this is John. I can hear you well.")
        p = PipelineVoiceBridge(Impostazioni(), STTFinto("Ciao. Sì, ti sento bene."), trad, SintesiFinta(),
                                lambda a, s: riprodotte.append(1), eventi=reg)
        self.addCleanup(p.chiudi)
        parla(p)
        self.assertTrue(attendi(lambda: reg.di("avviso_cifre") and reg.di("frase_mia")))
        trattenuta = reg.di("avviso_cifre")[0]
        self.assertEqual(trattenuta[1], "Hi Interlocutrice, this is John.")
        self.assertIn("parole che non hai detto: Interlocutrice, John", trattenuta[2])
        self.assertEqual([f[0] for f in reg.di("frase_mia")], ["I can hear you well."])


class TestRifinitura(unittest.TestCase):
    def test_fatemi_sapere(self):
        self.assertEqual(rifinisci_italiano("Fatemi sapere se funziona."), "Fammi sapere se funziona.")
        self.assertEqual(rifinisci_italiano("Poi fatemi dire una cosa."), "Poi fammi dire una cosa.")

    def test_esempio_nuovo_diverso_dalle_frasi_di_collaudo(self):
        self.assertIn(("Can you hear me?", "Sì, ti sento.", "Yes, I can hear you."), ESEMPI[("it", "en")])


class TestSigle(unittest.TestCase):
    def test_sigle_con_numero(self):
        self.assertEqual(pronuncia_sigle("Lo SHA256 coincide"), "Lo S H A 256 coincide")
        self.assertEqual(pronuncia_sigle("SHA-256 e MD5"), "S H A 256 e M D 5")
        self.assertEqual(pronuncia_sigle("ticket 402357, IP e EDR"), "ticket 402357, IP e EDR")


class _TTS(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"  # connessione tenuta aperta, come ElevenLabs
    connessioni: set = set()
    richieste: list = []
    stato = 200

    def do_POST(self):
        corpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).connessioni.add(self.client_address)
        type(self).richieste.append((self.path, self.headers.get("xi-api-key"), corpo))
        dati = (np.zeros(160, "<i2").tobytes() if self.stato == 200
                else json.dumps({"detail": {"status": "missing_permissions",
                                            "message": "missing the permission text_to_speech"}}).encode())
        self.send_response(self.stato)
        self.send_header("Content-Length", str(len(dati)))
        self.end_headers()
        self.wfile.write(dati)

    def log_message(self, *a):
        pass


class TestElevenLabsConnessione(unittest.TestCase):
    def servi(self, stato=200):
        gestore = type("T", (_TTS,), {"connessioni": set(), "richieste": [], "stato": stato})
        from socketserver import ThreadingMixIn
        server = type("S", (ThreadingMixIn, HTTPServer), {"daemon_threads": True})(("127.0.0.1", 0), gestore)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        porta = server.server_port
        # al posto di HTTPS verso api.elevenlabs.io, HTTP verso il server locale
        finta = lambda host, timeout=None: http.client.HTTPConnection("127.0.0.1", porta, timeout=timeout)  # noqa: E731
        patch = mock.patch("http.client.HTTPSConnection", finta)
        patch.start()
        self.addCleanup(patch.stop)
        return gestore

    def test_una_connessione_per_tutte_le_frasi_e_sigle_espanse(self):
        gestore = self.servi()
        s = SintesiElevenLabs("sk_prova", "VoceProva123")
        s.precarica()
        for frase in ("Uno.", "Lo SHA256 coincide.", "Tre."):
            audio, sr = s.sintetizza(frase, "en")
            self.assertEqual((len(audio), sr), (160, 16000))
        self.assertEqual(len(gestore.connessioni), 1, "doveva restare aperta una connessione sola")
        percorso, chiave, corpo = gestore.richieste[1]
        self.assertEqual(percorso, "/v1/text-to-speech/VoceProva123/stream?output_format=pcm_16000")
        self.assertEqual(chiave, "sk_prova")
        self.assertEqual(corpo["text"], "Lo S H A 256 coincide.")

    def test_riapre_se_il_server_ha_chiuso(self):
        self.servi()
        s = SintesiElevenLabs("sk_prova", "VoceProva123")
        s.sintetizza("Uno.", "en")
        s._connessione.sock.close()  # come un server che chiude la connessione inattiva
        s._connessione.sock = None
        s._connessione._HTTPConnection__state = "Idle"
        self.assertEqual(len(s.sintetizza("Due.", "en")[0]), 160)

    def test_errore_spiegato(self):
        self.servi(stato=401)
        s = SintesiElevenLabs("sk_prova", "VoceProva123")
        with self.assertRaises(ErroreElevenLabs) as e:
            s.sintetizza("Uno.", "en")
        self.assertEqual((e.exception.tipo, e.exception.permesso), ("permesso", "text_to_speech"))

    def test_precarica_senza_rete_non_fallisce(self):
        s = SintesiElevenLabs("sk_prova", "VoceProva123")
        with mock.patch("http.client.HTTPSConnection") as classe:
            classe.return_value.connect.side_effect = OSError("rete giù")
            s.precarica()
        self.assertIsNone(s._connessione)


class TestChiusura(unittest.TestCase):
    def test_ponte_distrutto_non_solleva(self):
        from vb import qt_senza_schermo
        qt_senza_schermo.prepara()
        from PySide6.QtWidgets import QApplication
        from shiboken6 import delete
        from vb.ponte_segnali_qt import PonteEventi
        QApplication.instance() or QApplication([])
        ponte = PonteEventi()
        delete(ponte)
        ponte.livello_audio("loro", 0.1)  # prima: RuntimeError "Signal source has been deleted"
        ponte.avviso("chiusura")

    def test_la_cattura_in_chiusura_non_consegna_piu(self):
        from vb.cattura_audio_windows import _Registratore
        ricevuti = []
        r = _Registratore(None, ricevuti.append, "prova")
        r.ferma()
        r._coda.put(np.zeros((480, 1), np.float32))
        r._coda.put(None)
        r._consegna()
        self.assertEqual(ricevuti, [])


if __name__ == "__main__":
    unittest.main()
