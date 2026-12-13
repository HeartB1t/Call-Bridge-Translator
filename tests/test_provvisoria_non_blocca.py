"""Banco 1.12.9 sul fisso: una frase su cinque col sottotitolo dopo 8 s invece di 1.

Il finale della frase era già in coda, ma il lavoratore della corsia «loro» era ancora fermo sulla traduzione
provvisoria del pezzo prima (il modello non mandava ancora niente). Il controllo «è arrivato il finale?» girava solo
a ogni pezzo tradotto: senza pezzi, nessun controllo. La provvisoria ora si abbandona appena arriva audio nuovo."""
import os
import sys
import threading
import time
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from test_pipeline_streaming import Registro, SintesiFinta, attendi  # noqa: E402

from vb.impostazioni import Impostazioni  # noqa: E402
from vb.pipeline_traduzione_live import PipelineVoiceBridge  # noqa: E402
from vb.riconoscimento_whisper import Trascrizione  # noqa: E402
from vb.segmentatore_vad import FREQ  # noqa: E402

PEZZO = np.full(FREQ, 0.05, np.float32)


class STTPerDurata:
    """Il pezzo provvisorio (1 s) è a metà; il finale (2 s) è la frase intera."""

    def trascrivi(self, audio, lingua=None, **opzioni):
        if len(audio) <= FREQ:
            return Trascrizione("See you tomorrow", "en")
        return Trascrizione("See you tomorrow at ten.", "en")


class TraduttoreLentoSulPezzo:
    """La provvisoria non manda niente per `attesa` secondi; la frase intera risponde subito."""

    def __init__(self, attesa=4.0):
        self.attesa, self.ricevuto, self.chiuse = attesa, [], []
        self._lock = threading.Lock()

    def traduci_stream(self, testo, da, a):
        with self._lock:
            self.ricevuto.append(testo)
        try:
            if not testo.endswith("."):
                time.sleep(self.attesa)
                yield "Ci vediamo domani"
                yield " e basta"
                return
            yield "Ci sentiamo domani alle dieci."
        finally:
            with self._lock:
                self.chiuse.append(testo)


class TestProvvisoriaNonBlocca(unittest.TestCase):
    def costruisci(self, trad):
        self.reg = Registro()
        p = PipelineVoiceBridge(Impostazioni(), STTPerDurata(), trad, SintesiFinta(), lambda a, s: None,
                                eventi=self.reg)
        self.addCleanup(p.chiudi)
        return p

    def test_il_finale_non_aspetta_la_provvisoria_ferma(self):
        trad = TraduttoreLentoSulPezzo(attesa=4.0)
        p = self.costruisci(trad)
        p._q_loro.put(("parziale", PEZZO, time.monotonic()))
        self.assertTrue(attendi(lambda: trad.ricevuto))       # la provvisoria è partita e il modello tace
        chiusa = time.monotonic()
        p._q_loro.put(("finale", np.concatenate([PEZZO, PEZZO]), chiusa))
        self.assertTrue(attendi(lambda: self.reg.di("latenza"), timeout=3.0),
                        "il sottotitolo definitivo è rimasto dietro la provvisoria")
        self.assertLess(self.reg.di("latenza")[-1][0]["sottotitolo"], 1500)
        definitivi = [a for a in self.reg.di("sottotitolo_loro") if a[2]]
        self.assertEqual(definitivi[-1][0], "Ci sentiamo domani alle dieci.")

    def test_la_provvisoria_abbandonata_non_si_mostra_dopo_il_definitivo(self):
        trad = TraduttoreLentoSulPezzo(attesa=1.0)
        p = self.costruisci(trad)
        p._q_loro.put(("parziale", PEZZO, time.monotonic()))
        self.assertTrue(attendi(lambda: trad.ricevuto))
        p._q_loro.put(("finale", np.concatenate([PEZZO, PEZZO]), time.monotonic()))
        self.assertTrue(attendi(lambda: self.reg.di("latenza"), timeout=3.0))
        # La provvisoria finisce dopo: il suo testo non deve sovrascrivere il definitivo sulla barra.
        self.assertTrue(attendi(lambda: "See you tomorrow" in trad.chiuse, timeout=3.0),
                        "la richiesta abbandonata va chiusa (Ollama smette di generare)")
        time.sleep(0.2)
        ultimo = self.reg.di("sottotitolo_loro")[-1]
        self.assertEqual((ultimo[0], ultimo[2]), ("Ci sentiamo domani alle dieci.", True))

    def test_provvisoria_normale_si_mostra_ancora(self):
        trad = TraduttoreLentoSulPezzo(attesa=0.0)
        p = self.costruisci(trad)
        p._q_loro.put(("parziale", PEZZO, time.monotonic()))
        self.assertTrue(attendi(lambda: any(a[0] == "Ci vediamo domani e basta" and not a[2]
                                            for a in self.reg.di("sottotitolo_loro"))))


class TestTempiOllama(unittest.TestCase):
    def righe(self, totale_s):
        import json
        return [json.dumps({"message": {"content": "Ciao"}}).encode(),
                json.dumps({"message": {"content": ""}, "done": True, "total_duration": int(totale_s * 1e9),
                            "load_duration": int(6.5e9), "prompt_eval_duration": int(3e8),
                            "eval_duration": int(2e8), "eval_count": 4}).encode()]

    def test_richiesta_lenta_nel_registro(self):
        from vb.traduzione_motori import TraduttoreOllama
        t = TraduttoreOllama("qwen3:8b")
        with self.assertLogs("voicebridge", level="WARNING") as registro:
            self.assertEqual("".join(t._contenuti(self.righe(7.0))), "Ciao")
        self.assertIn("caricamento 6.5 s", registro.output[0])

    def test_richiesta_veloce_niente_registro(self):
        import logging
        from vb.traduzione_motori import TraduttoreOllama
        t = TraduttoreOllama("qwen3:8b")
        with self.assertNoLogs("voicebridge", level=logging.WARNING):
            self.assertEqual("".join(t._contenuti(self.righe(0.4))), "Ciao")


if __name__ == "__main__":
    unittest.main()
