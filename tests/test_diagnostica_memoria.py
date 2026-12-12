import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vb.diagnostica_memoria import Sorveglianza, memoria_processo  # noqa: E402


class TestDiagnosticaMemoria(unittest.TestCase):
    def test_numeri_e_tipi_cresciuti(self):
        s = Sorveglianza()
        self.assertIn("memoria: working set", s.misura())
        self.tenuti = [Sorveglianza() for _ in range(500)]   # oggetti che "crescono"
        riga = s.misura()
        self.assertIn("Sorveglianza +500", riga)
        self.assertIn("dall'avvio", riga)

    def test_memoria_letta(self):
        ws, privata = memoria_processo()
        if sys.platform.startswith("linux"):
            self.assertGreater(ws, 1)
