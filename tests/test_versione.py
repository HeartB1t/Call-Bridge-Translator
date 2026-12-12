"""Versione in uso: scritta dal setup nel pacchetto, mostrata in piccolo sulla barra (richiesta del 12 dic)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "installatore"))

from vb import qt_senza_schermo  # noqa: E402

qt_senza_schermo.prepara(forza=True)

from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])


class TestVersione(unittest.TestCase):
    def test_nel_repository_e_sviluppo(self):
        from vb import versione
        self.assertEqual(versione.VERSIONE, "sviluppo")

    def test_il_pacchetto_riceve_la_versione_del_setup(self):
        import crea_pacchetto
        with tempfile.TemporaryDirectory() as d:
            uscita = Path(d) / "pacchetto"
            (uscita / "vb").mkdir(parents=True)
            sorgente = Path(__file__).resolve().parent.parent / "vb" / "versione.py"
            (uscita / "vb" / "versione.py").write_text(sorgente.read_text(encoding="utf-8"), encoding="utf-8")
            crea_pacchetto.scrivi_versione(uscita, "1.12.0")
            self.assertIn('VERSIONE = "1.12.0"', (uscita / "vb" / "versione.py").read_text(encoding="utf-8"))
            with self.assertRaises(SystemExit):
                crea_pacchetto.scrivi_versione(uscita, '1.0"; import os')

    def test_barra_mostra_la_versione_senza_allargarsi(self):
        from vb.barra_sottotitoli import BarraSottotitoli
        from vb.impostazioni import Impostazioni
        from vb.ponte_segnali_qt import PonteEventi
        b = BarraSottotitoli(Impostazioni(), PonteEventi())
        b.versione = "1.12.0"
        self.assertEqual(b.testo_versione(), "v1.12.0")
        self.assertEqual(b.width(), BarraSottotitoli.LARGHEZZA)
        b.grab()   # il disegno con la versione non deve dare errori
        b.close()
