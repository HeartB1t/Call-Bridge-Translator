"""Prova 1.12.1 sul portatile (1536x864): tendina delle lingue senza barra, voce ElevenLabs che non si attivava."""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("VB_SENZA_DISPOSITIVI", "1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget, QVBoxLayout  # noqa: E402

from vb import tema  # noqa: E402
from vb.finestra_impostazioni import Tendina  # noqa: E402
from vb.lingue import elenco_con_livello  # noqa: E402

app = QApplication.instance() or QApplication([])


class TestTendinaLunga(unittest.TestCase):
    def test_elenco_corto_con_barra(self):
        finestra = QWidget()
        finestra.setStyleSheet(tema.FOGLIO_STILE)
        tendina = Tendina(elenco_con_livello(), "it")
        QVBoxLayout(finestra).addWidget(tendina)
        finestra.show()
        tendina.showPopup()
        app.processEvents()
        vista = tendina.view()
        self.assertEqual(tendina.maxVisibleItems(), tema.RIGHE_TENDINA)
        self.assertEqual(vista.verticalScrollBarPolicy(), Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.assertGreater(vista.verticalScrollBar().maximum(), 0, "con 100 lingue l'elenco scorre")
        self.assertLess(vista.parentWidget().height(), 40 * (tema.RIGHE_TENDINA + 1),
                        "l'elenco non occupa tutto lo schermo")
        tendina.hidePopup()
        finestra.close()

    def test_rotella_senza_fuoco_non_cambia_il_valore(self):
        from PySide6.QtCore import QPoint, QPointF
        from PySide6.QtGui import QWheelEvent
        tendina = Tendina(elenco_con_livello(), "it")
        prima = tendina.currentIndex()
        evento = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, -120),
                             Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase,
                             False)
        app.sendEvent(tendina, evento)
        self.assertEqual(tendina.currentIndex(), prima)


class TestVoceElevenLabs(unittest.TestCase):
    def finestra(self, consenso: bool):
        from vb.finestra_impostazioni import FinestraImpostazioni
        from vb.impostazioni import Impostazioni
        f = FinestraImpostazioni(Impostazioni(solo_locale=False, consenso_clonazione=consenso,
                                              motore_voce="sistema"))
        self.addCleanup(f.close)
        return f

    def test_scegliere_la_voce_la_attiva(self):
        f = self.finestra(True)
        f._voce_elevenlabs_scelta()
        self.assertEqual(f.motore_voce.currentData(), "clone_cloud")

    def test_senza_consenso_lo_dice_e_si_attiva_col_consenso(self):
        f = self.finestra(False)
        indice = f.motore_voce.findData("clone_cloud")
        self.assertIn("Il campione è la mia voce", f.motore_voce.itemData(indice, Qt.ItemDataRole.ToolTipRole))
        f._voce_elevenlabs_scelta()
        self.assertNotEqual(f.motore_voce.currentData(), "clone_cloud")
        self.assertIn("spunta", f.stato_voci.text())
        self.assertFalse(f.perche_voce_grigia.isHidden(), "la spiegazione si vede sotto la tendina")
        f.consenso_clonazione.setChecked(True)
        self.assertEqual(f.motore_voce.currentData(), "clone_cloud")
        self.assertTrue(f.perche_voce_grigia.isHidden())
        f.consenso_clonazione.setChecked(False)
        self.assertEqual(f.motore_voce.currentData(), "piper")
        self.assertIn("Senza consenso", f.stato_voci.text())


class TestChiaveSenzaPermesso(unittest.TestCase):
    def test_permesso_mancante_detto_chiaro_e_niente_altri_tentativi(self):
        from unittest import mock
        from vb.pipeline_traduzione_live import PipelineVoiceBridge
        from vb.sintesi_vocale_motori import spiega_errore_elevenlabs
        errore = spiega_errore_elevenlabs(401, b'{"detail": {"status": "missing_permissions", '
                                               b'"message": "The API key you used is missing the permission text_to_speech"}}')
        self.assertEqual(errore.tipo, "permesso")
        finta = mock.Mock()
        finta._voce_principale_ko = False
        PipelineVoiceBridge._avvisa_voce_principale(finta, errore)
        self.assertTrue(finta._voce_principale_ko)
        self.assertIn("Text to Speech", finta.eventi.errore.call_args[0][0])


if __name__ == "__main__":
    unittest.main()
