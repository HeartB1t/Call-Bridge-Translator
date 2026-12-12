import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vb.diagnostica_memoria import Sorveglianza, memoria_processo  # noqa: E402


class TestDiagnosticaMemoria(unittest.TestCase):
    def test_numeri_e_tipi_cresciuti(self):
        s = Sorveglianza()
        self.assertIn("memoria: working set", s.misura())
        class OggettoCheCresce:
            pass

        self.tenuti = [OggettoCheCresce() for _ in range(20000)]   # più di tutto il resto
        riga = s.misura()
        self.assertIn("OggettoCheCresce +20000", riga)
        self.assertIn("dall'avvio", riga)

    def test_memoria_letta(self):
        ws, privata = memoria_processo()
        if sys.platform.startswith("linux"):
            self.assertGreater(ws, 1)


class TestBaseEDettaglio(unittest.TestCase):
    def test_base_dopo_il_caricamento_una_volta_sola(self):
        s = Sorveglianza()
        s.misura()
        s._inizio = (0.0, 0.0)          # come se all'avvio il processo fosse vuoto
        s.segna_base()
        base = s._inizio
        self.assertNotEqual(base, (0.0, 0.0))
        s._inizio = (1.0, 1.0)
        s.segna_base()                  # un riavvio della catena non sposta la base
        self.assertEqual(s._inizio, (1.0, 1.0))

    def test_dettaglio_indica_la_riga_che_cresce(self):
        import tracemalloc
        from unittest import mock
        with mock.patch.dict(os.environ, {"CALLBRIDGE_MEMORIA_DETTAGLIO": "1"}):
            s = Sorveglianza()
        try:
            s.misura()
            self.tenuti = [bytearray(1024) for _ in range(4000)]   # ~4 MB da questa riga
            riga = s.misura()
            self.assertIn("python tracciato", riga)
            self.assertIn("test_diagnostica_memoria.py:", riga)
        finally:
            tracemalloc.stop()
