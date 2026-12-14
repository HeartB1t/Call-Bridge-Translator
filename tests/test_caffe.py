"""Pulsante «Offri un caffè allo sviluppatore»: il link sta in un punto solo, finché è vuoto il pulsante non c'è, e si
apre solo un indirizzo https."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vb import qt_senza_schermo  # noqa: E402

qt_senza_schermo.prepara(forza=True)

from PySide6.QtWidgets import QApplication  # noqa: E402

from vb import caffe  # noqa: E402
from vb import impostazioni as imp_mod  # noqa: E402
from vb.impostazioni import Impostazioni  # noqa: E402


class TestLink(unittest.TestCase):
    def test_solo_https(self):
        for link, atteso in (("https://esempio.invalid/caffe", "https://esempio.invalid/caffe"), ("", ""),
                             ("http://esempio.invalid", ""), ("javascript:alert(1)", ""), ("file:///C:/x", ""),
                             ("https://", "")):
            with self.subTest(link=link), mock.patch.object(caffe, "LINK_CAFFE", link):
                self.assertEqual(caffe.link_caffe(), atteso)

    def test_senza_link_non_apre_niente(self):
        with mock.patch.object(caffe, "LINK_CAFFE", ""):
            self.assertFalse(caffe.apri_caffe())


class TestPulsante(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        cartella = tempfile.TemporaryDirectory()
        self.addCleanup(cartella.cleanup)
        ambiente = mock.patch.dict(os.environ, {"APPDATA": cartella.name, "VB_SENZA_DISPOSITIVI": "1"})
        ambiente.start()
        self.addCleanup(ambiente.stop)
        imp_mod.avvisi_caricamento()
        imp_mod.allarmi_caricamento()

    def finestra(self):
        from vb.finestra_impostazioni import FinestraImpostazioni
        f = FinestraImpostazioni(Impostazioni())
        self.addCleanup(f.deleteLater)
        return f

    def test_nascosto_senza_link_visibile_con_link(self):
        with mock.patch.object(caffe, "LINK_CAFFE", ""):
            self.assertTrue(self.finestra().pulsante_caffe.isHidden())
        with mock.patch.object(caffe, "LINK_CAFFE", "https://esempio.invalid/caffe"):
            f = self.finestra()
            self.assertFalse(f.pulsante_caffe.isHidden())
            with mock.patch("PySide6.QtGui.QDesktopServices.openUrl", return_value=True) as apri:
                f.pulsante_caffe.click()
            self.assertEqual(apri.call_args[0][0].toString(), "https://esempio.invalid/caffe")
            self.assertFalse(f.pulsante_caffe.autoDefault(), "Invio resta a Salva")


if __name__ == "__main__":
    unittest.main()


class TestLinkVero(unittest.TestCase):
    def test_link_inserito(self):
        self.assertEqual(caffe.link_caffe(), "https://ko-fi.com/heartb1t")
