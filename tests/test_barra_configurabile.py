"""Comandi della barra a scelta (Impostazioni > Aspetto > Mostra sulla barra), 12 dic."""
import json
import os
import sys
import tempfile
import unittest
from dataclasses import replace

os.environ["APPDATA"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vb import qt_senza_schermo  # noqa: E402

qt_senza_schermo.prepara(forza=True)

from PySide6.QtWidgets import QApplication  # noqa: E402

from vb import impostazioni as imp_mod  # noqa: E402
from vb.barra_sottotitoli import BarraSottotitoli  # noqa: E402
from vb.impostazioni import NASCOSTI_DI_SERIE, Impostazioni  # noqa: E402
from vb.ponte_segnali_qt import PonteEventi  # noqa: E402

APP = QApplication.instance() or QApplication([])


class TestBarraConfigurabile(unittest.TestCase):
    def barra(self, **campi):
        b = BarraSottotitoli(Impostazioni(**campi), PonteEventi())
        b.show()
        APP.processEvents()
        self.addCleanup(b.close)
        return b

    def test_chi_installa_parte_dall_essenziale(self):
        b = self.barra()
        self.assertFalse(b.pulsante_voce.isVisible())
        self.assertFalse(b.pulsante_sottofondo.isVisible())
        self.assertTrue(b.pulsante_muto.isVisible())
        self.assertTrue(b.misuratore_mio.isVisible(), "il livello «tu» resta sempre")
        self.assertEqual(b.width(), BarraSottotitoli.LARGHEZZA)

    def test_chi_aggiorna_vede_tutto(self):
        percorso = imp_mod.percorso_file()
        percorso.parent.mkdir(parents=True, exist_ok=True)
        percorso.write_text(json.dumps({"voce_diretta": True, "muto": False}), encoding="utf-8")
        imp = imp_mod.carica()
        self.assertEqual(imp.barra_nascosti, [])
        self.assertEqual(Impostazioni().barra_nascosti, list(NASCOSTI_DI_SERIE))

    def test_nascosto_non_cambia_la_funzione_e_niente_buchi(self):
        b = self.barra(barra_nascosti=["muto", "diretta", "sottofondo", "parla"], voce_diretta=True, muto=True)
        self.assertFalse(b.pulsante_muto.isVisible())
        self.assertTrue(b.pulsante_muto.isChecked() if b.pulsante_muto.isCheckable() else True)
        self.assertTrue(b.impostazioni.voce_diretta and b.impostazioni.muto)
        nascosti = {b.pulsante_muto, b.pulsante_voce, b.pulsante_sottofondo, b.pulsante_parla}
        for i in range(b.testata.count()):
            self.assertNotIn(b.testata.itemAt(i).widget(), nascosti, "un comando nascosto non occupa spazio")

    def test_cloud_si_vede_sempre(self):
        b = self.barra(solo_locale=False, motore_traduzione="claude")
        self.assertTrue(b.distintivo_modo.isVisible())

    def test_mostra_tutti_dal_menu(self):
        b = self.barra()
        salvate = []
        b.comandi_cambiati.connect(lambda: salvate.append(b.impostazioni.barra_nascosti))
        b.mostra_tutti_i_comandi()
        self.assertEqual(salvate, [[]])
        self.assertTrue(b.pulsante_voce.isVisible())

    def test_applica_ricompone(self):
        b = self.barra()
        b.applica(replace(b.impostazioni, barra_nascosti=[]))
        self.assertTrue(b.pulsante_sottofondo.isVisible())
        b.applica(replace(b.impostazioni, barra_nascosti=["impostazioni"]))
        self.assertFalse(b.pulsante_impostazioni.isVisible())


if __name__ == "__main__":
    unittest.main()
