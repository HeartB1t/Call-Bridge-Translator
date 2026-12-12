"""Cattura audio con una sorgente finta (soundcard e WASAPI esistono solo su Windows)."""
import os
import sys
import threading
import time
import unittest
import warnings
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vb import cattura_audio_windows as ca  # noqa: E402


class AvvisoSoundcard(RuntimeWarning):
    pass


class SorgenteFinta:
    """Come un microfono di soundcard: recorder(...) dà un oggetto con record(numframes)."""

    def __init__(self, buchi_ogni=0, lento=0.0):
        self.blocksize = None
        self.letti = 0
        self.buchi_ogni, self.lento = buchi_ogni, lento

    def recorder(self, samplerate, blocksize=None, **_):
        self.blocksize = blocksize
        sorgente = self

        class Rec:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def record(self, numframes):
                time.sleep(0.002)
                sorgente.letti += 1
                if sorgente.buchi_ogni and sorgente.letti % sorgente.buchi_ogni == 0:
                    warnings.warn("data discontinuity in recording", AvvisoSoundcard)
                return np.full((numframes, 2), 0.1, np.float32)

        return Rec()


class TestCattura(unittest.TestCase):
    def avvia(self, sorgente, on_blocco):
        r = ca._Registratore(sorgente, on_blocco, "prova")
        r.start()
        self.addCleanup(r.ferma)
        return r

    def test_buffer_wasapi_con_margine(self):
        s = SorgenteFinta()
        self.avvia(s, lambda b: None)
        time.sleep(0.05)
        self.assertGreaterEqual(s.blocksize, ca.BLOCCO * 5, "il buffer deve essere molto più grande del blocco letto")

    def test_blocchi_arrivano_mono_a_16k(self):
        ricevuti = []
        self.avvia(SorgenteFinta(), ricevuti.append)
        fine = time.monotonic() + 2
        while not ricevuti and time.monotonic() < fine:
            time.sleep(0.01)
        self.assertTrue(ricevuti)
        self.assertEqual(ricevuti[0].ndim, 1)
        self.assertEqual(len(ricevuti[0]), ca.BLOCCO * 16000 // ca.FREQ_DISPOSITIVO)

    def test_elaborazione_lenta_non_ferma_la_lettura(self):
        s = SorgenteFinta()
        sblocca = threading.Event()
        self.avvia(s, lambda b: sblocca.wait(2))
        time.sleep(0.2)
        self.assertGreater(s.letti, 20, "il lettore deve continuare anche se chi elabora è fermo")
        sblocca.set()

    def test_buchi_contati_non_stampati(self):
        ca.BUCHI = ca.ContatoreBuchi()
        stampati = []
        with mock.patch.object(warnings, "showwarning", lambda *a, **k: stampati.append(a)), \
                mock.patch.object(ca, "_avvisi_agganciati", False):
            s = SorgenteFinta(buchi_ogni=3)
            self.avvia(s, lambda b: None)
            time.sleep(0.2)
            warnings.warn("un altro avviso", UserWarning)
        self.assertGreater(ca.BUCHI.totale, 3)
        self.assertEqual([str(a[0]) for a in stampati], ["un altro avviso"], "gli altri avvisi restano visibili")

    def test_buchi_dicono_da_quale_thread_e_di_che_tipo(self):
        c = ca.ContatoreBuchi(ogni=0)
        with self.assertLogs("voicebridge", level="WARNING") as registro:
            t = threading.Thread(target=c.segnala, name="microfono")
            t.start(); t.join()
            c.segnala("coda", origine="call")
        self.assertEqual(c.per_origine, {("microfono", "wasapi"): 1, ("call", "coda"): 1})
        testo = "\n".join(registro.output)
        self.assertIn("microfono/wasapi: 1", testo)
        self.assertNotIn("cuffie", testo)


if __name__ == "__main__":
    unittest.main()
