"""Profilo per le schede da 4 GB (banco sul portatile GTX 1650 Ti, 1.12.3).

- I tempi della corsia «loro» partono da quando il VAD chiude la frase, non da quando il lavoratore la prende:
  dietro una trascrizione provvisoria la frase aspettava 2-3 s in coda e il registro non lo contava.
- Una provvisoria non si traduce se intanto è arrivato il finale.
- Sottotitoli provvisori «auto»: accesi solo con almeno 8 GB (sulla 3090 come prima).
- Whisper compresso (int8_float16) sotto i 6 GB: large-v3-turbo sta accanto al modello 4B."""
import os
import sys
import time
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from test_pipeline_streaming import Registro, SintesiFinta, TraduttoreFinto, attendi  # noqa: E402

from vb.configurazione_iniziale import (  # noqa: E402
    MODELLO_4B, ProfiloPC, avviso_memoria_video, memoria_video_necessaria, precisione_whisper, scegli_motori,
    sottotitoli_provvisori)
from vb.impostazioni import Impostazioni  # noqa: E402
from vb.pipeline_traduzione_live import PipelineVoiceBridge  # noqa: E402
from vb.riconoscimento_whisper import RiconoscitoreWhisper, Trascrizione  # noqa: E402
from vb.segmentatore_vad import FREQ  # noqa: E402

PORTATILE = ProfiloPC("GTX 1650 Ti", 4.0, 16)
FISSO = ProfiloPC("RTX 3090", 24.0, 32)


class TestScelte(unittest.TestCase):
    def test_precisione(self):
        self.assertEqual(precisione_whisper("auto", PORTATILE), "int8_float16")
        self.assertEqual(precisione_whisper("auto", ProfiloPC("RTX 3060", 6.0, 16)), "float16")
        self.assertEqual(precisione_whisper("auto", FISSO), "float16")
        self.assertEqual(precisione_whisper("auto", ProfiloPC("", 0, 16)), "float16")
        self.assertEqual(precisione_whisper("float16", PORTATILE), "float16")
        self.assertEqual(precisione_whisper("int8_float16", FISSO), "int8_float16")

    def test_provvisori(self):
        self.assertTrue(sottotitoli_provvisori("auto", FISSO, True), "sulla 3090 come prima")
        self.assertFalse(sottotitoli_provvisori("auto", PORTATILE, True))
        self.assertFalse(sottotitoli_provvisori("auto", FISSO, False), "Whisper sul processore: mai")
        self.assertTrue(sottotitoli_provvisori("si", PORTATILE, True))
        self.assertFalse(sottotitoli_provvisori("no", FISSO, True))

    def test_quattro_giga_small_di_serie_turbo_ammesso_senza_avviso(self):
        # Scelta dopo il banco 1.12.5: small di serie, con un avviso chiaro; turbo resta una scelta.
        scelta = scegli_motori(PORTATILE)
        self.assertEqual((scelta.modello_whisper, scelta.whisper_su_gpu, scelta.modello_ollama),
                         ("small", True, MODELLO_4B))
        self.assertIn("28", scelta.avviso)
        self.assertIn("large-v3-turbo", scelta.avviso)
        self.assertIn("cloud", scelta.avviso)
        self.assertEqual(avviso_memoria_video(Impostazioni(modello_whisper="small", whisper_su_gpu=True,
                                                           modello_ollama=MODELLO_4B), PORTATILE), "")
        imp = Impostazioni(modello_whisper="large-v3-turbo", whisper_su_gpu=True, modello_ollama=MODELLO_4B)
        self.assertEqual(avviso_memoria_video(imp, PORTATILE), "")
        self.assertLess(memoria_video_necessaria("large-v3-turbo", True, MODELLO_4B, compresso=True), 4.5)

    def test_valori_sconosciuti_tornano_auto(self):
        import json
        import tempfile
        from unittest import mock
        from vb import impostazioni as imp_mod
        with tempfile.TemporaryDirectory() as cartella, mock.patch.dict(os.environ, {"APPDATA": cartella}):
            imp_mod.percorso_file().write_text(json.dumps({"whisper_precisione": "int4", "sottotitoli_provvisori": 3}),
                                               encoding="utf-8")
            imp = imp_mod.carica()
        self.assertEqual((imp.whisper_precisione, imp.sottotitoli_provvisori), ("auto", "auto"))

    def test_whisper_in_memoria_distingue_la_precisione(self):
        from vb import riconoscimento_whisper as rw
        rw._CARICATO.clear()
        rw._CARICATO[("large-v3-turbo", True, "float16")] = (object(), "cuda", None)
        try:
            self.assertTrue(RiconoscitoreWhisper("large-v3-turbo", True, precisione="float16").gia_in_memoria)
            self.assertFalse(RiconoscitoreWhisper("large-v3-turbo", True, precisione="int8_float16").gia_in_memoria)
        finally:
            rw._CARICATO.clear()


class STTLento:
    def __init__(self, testo="See you tomorrow at ten.", attesa=0.0):
        self.testo, self.attesa, self.chiamate = testo, attesa, []

    def trascrivi(self, audio, lingua=None, **opzioni):
        self.chiamate.append(len(audio) / FREQ)
        time.sleep(self.attesa)
        return Trascrizione(self.testo, "en")


class TestTempiLoro(unittest.TestCase):
    def costruisci(self, stt, trad):
        self.reg = Registro()
        p = PipelineVoiceBridge(Impostazioni(), stt, trad, SintesiFinta(), lambda a, s: None, eventi=self.reg)
        self.addCleanup(p.chiudi)
        return p

    def test_il_tempo_parte_dalla_fine_della_frase_non_dalla_coda(self):
        trad = TraduttoreFinto(lambda t: "Ci sentiamo domani alle dieci.")
        p = self.costruisci(STTLento(), trad)
        chiusa = time.monotonic() - 2.0      # frase chiusa dal VAD 2 s fa, rimasta in coda dietro altro lavoro
        p._q_loro.put(("finale", np.full(FREQ, 0.05, np.float32), chiusa))
        self.assertTrue(attendi(lambda: self.reg.di("latenza")))
        tempi = self.reg.di("latenza")[-1][0]
        self.assertGreaterEqual(tempi["sottotitolo"], 2000)

    def test_provvisoria_non_tradotta_se_e_arrivato_il_finale(self):
        trad = TraduttoreFinto(lambda t: "Ci sentiamo domani alle dieci.")
        p = self.costruisci(STTLento(), trad)
        import queue
        p._q_loro = queue.Queue()   # una coda che il lavoratore (fermo su quella vecchia) non svuota
        p._q_loro.put(("finale", np.full(FREQ, 0.05, np.float32), time.monotonic()))   # il finale aspetta già
        p._elabora_loro(Trascrizione("See you tomorrow", "en"), False, time.monotonic())
        self.assertNotIn("See you tomorrow", trad.ricevuto)


if __name__ == "__main__":
    unittest.main()
