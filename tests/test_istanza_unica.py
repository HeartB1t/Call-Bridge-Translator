"""Una sola barra alla volta (dalla prova della 1.10.1: la vecchia teneva il tasto per parlare)."""
import os
import subprocess
import sys
import textwrap
import time
import unittest
import uuid
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QCoreApplication  # noqa: E402

from vb.istanza_unica import IstanzaUnica, chiudi_precedente, nome_canale  # noqa: E402

RADICE = Path(__file__).resolve().parents[1]

VECCHIA = textwrap.dedent("""
    import sys
    from PySide6.QtCore import QCoreApplication
    from vb.istanza_unica import IstanzaUnica
    app = QCoreApplication([])
    i = IstanzaUnica(sys.argv[1])
    assert i.ascolta()
    i.chiudi_richiesto.connect(app.quit)
    print("pronto", flush=True)
    sys.exit(app.exec())
""")


class TestIstanzaUnica(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def test_nome_senza_nome_utente_in_chiaro(self):
        n = nome_canale()
        self.assertTrue(n.startswith("CallBridgeTranslator-barra-"))
        self.assertNotIn(os.environ.get("USER", "@@") or "@@", n)

    def test_nessuna_barra_aperta(self):
        t0 = time.monotonic()
        self.assertFalse(chiudi_precedente("cb-prova-" + uuid.uuid4().hex))
        self.assertLess(time.monotonic() - t0, 2)

    def test_la_nuova_chiude_la_vecchia_e_prende_il_posto(self):
        nome = "cb-prova-" + uuid.uuid4().hex
        vecchia = subprocess.Popen([sys.executable, "-c", VECCHIA, nome], cwd=RADICE,
                                   stdout=subprocess.PIPE, text=True,
                                   env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
        self.addCleanup(lambda: vecchia.poll() is None and vecchia.kill())
        self.assertEqual(vecchia.stdout.readline().strip(), "pronto")
        self.assertTrue(chiudi_precedente(nome))
        self.assertEqual(vecchia.wait(5), 0)
        nuova = IstanzaUnica(nome)
        self.assertTrue(nuova.ascolta())
        nuova.server.close()


if __name__ == "__main__":
    unittest.main()
