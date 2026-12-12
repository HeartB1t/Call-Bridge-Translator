"""1.10.1: difetti visti nella prova della 1.10.0 con l'interlocutrice simulata."""
import os
import sys
import tempfile
import unittest
import urllib.error

import numpy as np

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(QUI))
sys.path.insert(0, QUI)
os.environ.setdefault("APPDATA", tempfile.mkdtemp())

from test_traduzioni import _STT, _Sintesi, _TraduttoreConContesto, _attendi  # noqa: E402
from vb.impostazioni import Impostazioni  # noqa: E402
from vb.pipeline_traduzione_live import (  # noqa: E402
    PipelineVoiceBridge, frase_incompleta, lingua_sbagliata, togli_eco_del_contesto,
)
from vb.segmentatore_vad import FREQ  # noqa: E402


class TestNumeriEdEco(unittest.TestCase):
    def test_numero_coi_punti_in_fondo_aspetta_il_resto(self):
        self.assertTrue(frase_incompleta("Which version 3.4.", "en"))
        self.assertTrue(frase_incompleta("Is it version 3.", "en"))
        self.assertFalse(frase_incompleta("It started at 9.", "en"))

    def test_eco_del_contesto(self):
        contesto = "Could you tell me the exact version number?"
        self.assertEqual(togli_eco_del_contesto(
            "I can help you the exact version number? I can help you without remote access.", contesto),
            "I can help you without remote access.")
        self.assertEqual(togli_eco_del_contesto(contesto, contesto), contesto, "una ripetizione vera resta")
        self.assertEqual(togli_eco_del_contesto("Yes, yes, I see.", contesto), "Yes, yes, I see.")

    def test_ripetizione_vera_dell_interlocutore_resta(self):
        # Giro 3 della 1.10.3: l'interlocutrice simulata ripeteva metà della frase prima; in 5 s di audio 20 parole sono plausibili.
        contesto = "The logs aren't showing up in the console. Can you check the agent?"
        frase = ("Got it. The logs aren't showing up in the console. Are you seeing any specific error messages, "
                 "like log not found?")
        self.assertEqual(togli_eco_del_contesto(frase, contesto, durata_s=6.0), frase)
        # Lo stesso testo in 2 s di audio non può essere stato detto tutto: lì l'eco si toglie.
        self.assertNotEqual(togli_eco_del_contesto(frase, contesto, durata_s=2.0), frase)
        # La ripetizione immediata si toglie comunque.
        self.assertEqual(togli_eco_del_contesto("I can help you I can help you now.", "", durata_s=3.0),
                         "I can help you now.")


class TestLinguaSbagliata(unittest.TestCase):
    def test_italiano_al_posto_dell_inglese(self):
        self.assertTrue(lingua_sbagliata("Perfetto. Facciamo da capo con la versione e poi controlliamo i log.", "it", "en"))
        self.assertFalse(lingua_sbagliata("Perfect. Let's start over with the version and then check the logs.", "it", "en"))
        self.assertFalse(lingua_sbagliata("Ok, grazie", "it", "en"), "troppo corta per giudicare")
        self.assertFalse(lingua_sbagliata("Bonjour à tous", "fr", "ja"), "lingue che non conosciamo: mai")


class Eventi:
    def __init__(self):
        self.errori, self.trattenute, self.frasi_mie = [], [], []

    def __getattr__(self, nome):
        return lambda *a: None

    def errore(self, testo):
        self.errori.append(testo)

    def avviso_cifre(self, i, frase, dettaglio):
        self.trattenute.append((frase, dettaglio))

    def frase_mia(self, frase, originale):
        self.frasi_mie.append(frase)


class TestPipeline(unittest.TestCase):
    def pipeline(self, stt, trad):
        self.eventi = Eventi()
        p = PipelineVoiceBridge(Impostazioni(rileva_lingua_auto=False), stt, trad, _Sintesi(), lambda a, sr: None,
                                eventi=self.eventi)
        self.addCleanup(p.chiudi)
        return p

    def test_il_contesto_resta_nella_sua_lingua(self):
        trad = _TraduttoreConContesto(["Hai riavviato l'agent?", "Yes, I did."])
        p = self.pipeline(_STT(["Did you restart the agent?"], "en"), trad)
        p._q_loro.put(("finale", np.zeros(FREQ, np.float32)))
        self.assertTrue(_attendi(lambda: len(trad.chiamate) == 1))
        p.stt = _STT(["Sì, l'ho fatto."], "it")
        p._q_mio.put((0.0, np.full(FREQ, 0.2, np.float32)))
        self.assertTrue(_attendi(lambda: len(trad.chiamate) == 2))
        self.assertIsNone(trad.chiamate[1][1], "la frase inglese dell'interlocutore non fa da contesto alla tua")

    def test_traduzione_nella_lingua_sbagliata_trattenuta(self):
        trad = _TraduttoreConContesto(["Perfetto. Facciamo da capo con la versione e poi controlliamo i log."])
        p = self.pipeline(_STT(["Va bene, ricominciamo."], "it"), trad)
        p._q_mio.put((0.0, np.full(FREQ, 0.2, np.float32)))
        self.assertTrue(_attendi(lambda: self.eventi.trattenute))
        self.assertIn("ancora in Italiano", self.eventi.trattenute[0][1])
        self.assertEqual(self.eventi.frasi_mie, [], "non va detta nella call")

    def test_ollama_spento_messaggio_chiaro(self):
        class Spento:
            cloud = False
            indirizzo = "http://127.0.0.1:11434"

            def traduci_stream(self, testo, da, a):
                raise urllib.error.URLError(ConnectionRefusedError(10061, "rifiutata"))
                yield  # noqa

        p = self.pipeline(_STT(["Hello there.", "Second one."], "en"), Spento())
        for _ in range(2):
            p._q_loro.put(("finale", np.zeros(FREQ, np.float32)))
        self.assertTrue(_attendi(lambda: self.eventi.errori))
        _attendi(lambda: False, 0.3)
        self.assertEqual(len(self.eventi.errori), 1, "un solo messaggio, non uno per frase")
        self.assertIn("Ollama non risponde", self.eventi.errori[0])
        self.assertNotIn("URLError", self.eventi.errori[0])


    def _spento_poi_acceso(self, uscita):
        class Avviato:
            """Ollama spento alla prima richiesta, acceso dopo che la barra l'ha avviato."""
            cloud = False
            indirizzo = "http://127.0.0.1:11434"

            def __init__(self):
                self.chiamate = []

            def traduci_stream(self, testo, da, a, **_):
                self.chiamate.append(testo)
                if len(self.chiamate) == 1:
                    raise urllib.error.URLError(ConnectionRefusedError(10061, "rifiutata"))
                yield uscita

        from unittest import mock

        from vb import pipeline_traduzione_live as pl
        for p in (mock.patch.object(pl, "_avvia_ollama_nascosto", return_value=True),
                  mock.patch("vb.traduzione_motori.modelli_ollama", return_value=[])):
            p.start()
            self.addCleanup(p.stop)
        return Avviato()

    def test_ollama_avviato_la_frase_loro_non_si_perde(self):
        """Prova del 12/12 sulla 1.11.90: la frase che faceva scoprire Ollama spento andava persa."""
        trad = self._spento_poi_acceso("Ciao a tutti.")
        p = self.pipeline(_STT(["Hello everyone."], "en"), trad)
        p._q_loro.put(("finale", np.zeros(FREQ, np.float32)))
        self.assertTrue(_attendi(lambda: len(trad.chiamate) == 2, 5))
        self.assertIn("lo sto avviando", self.eventi.errori[0])

    def test_ollama_avviato_anche_il_pezzo_tradotto_da_solo_si_ritraduce(self):
        """Prova 1.11.95: in un parlato continuo la frase passa dal pezzo in sospeso tradotto da solo."""
        from vb.riconoscimento_whisper import Trascrizione
        trad = self._spento_poi_acceso("Dimmi del problema")
        p = self.pipeline(_STT([], "en"), trad)
        p._elabora_loro_o_riprova(Trascrizione("Tell me about the problem", "en"), True, 0.0)
        self.assertEqual(len(trad.chiamate), 2)

    def test_parziale_fallito_non_aspetta_ollama(self):
        from unittest import mock

        from vb.riconoscimento_whisper import Trascrizione
        trad = self._spento_poi_acceso("x")
        p = self.pipeline(_STT([], "en"), trad)
        with mock.patch.object(p, "_aspetta_ollama") as aspetta:
            p._elabora_loro_o_riprova(Trascrizione("Tell me", "en"), False, 0.0)
        aspetta.assert_not_called()

    def test_ollama_avviato_la_tua_frase_si_rifa_una_volta(self):
        trad = self._spento_poi_acceso("Hi everyone.")
        p = self.pipeline(_STT(["Ciao a tutti."] * 2, "it"), trad)   # la frase si riascolta da capo
        p._q_mio.put((0.0, np.full(FREQ, 0.2, np.float32)))
        self.assertTrue(_attendi(lambda: self.eventi.frasi_mie, 5))
        self.assertEqual(len(trad.chiamate), 2)


if __name__ == "__main__":
    unittest.main()
