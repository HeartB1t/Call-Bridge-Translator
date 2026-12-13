"""I testi che nominano il pulsante delle lingue mostrano la coppia scelta («EN | YUE»), non sempre «IT | EN»:
la casella in Aspetto, la nota in Lingue (subito, mentre si cambia la tendina) e la spiegazione (i) della barra.
La sigla resta «IT | EN» dentro tutte le traduzioni e si sostituisce dopo: vale per ogni lingua dell'interfaccia."""
import glob
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vb import qt_senza_schermo  # noqa: E402

qt_senza_schermo.prepara(forza=True)

from PySide6.QtWidgets import QApplication  # noqa: E402

from vb import interfaccia  # noqa: E402
from vb import impostazioni as imp_mod  # noqa: E402
from vb.impostazioni import Impostazioni  # noqa: E402

CARTELLA_TESTI = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "vb", "interfaccia")


class Base(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        cartella = tempfile.TemporaryDirectory()
        self.addCleanup(cartella.cleanup)
        ambiente = mock.patch.dict(os.environ, {"APPDATA": cartella.name, "VB_SENZA_DISPOSITIVI": "1"})
        ambiente.start()
        self.addCleanup(ambiente.stop)
        imp_mod.avvisi_caricamento()
        imp_mod.allarmi_caricamento()


class TestSigla(unittest.TestCase):
    def test_con_coppia(self):
        self.assertEqual(interfaccia.con_coppia("Lingue della call (IT | EN)", "en", "yue"), "Lingue della call (EN | YUE)")
        self.assertEqual(interfaccia.sigla_coppia("", ""), "IT | EN")

    def test_ogni_traduzione_tiene_la_sigla(self):
        # Se una traduzione perdesse «IT | EN», in quella lingua il testo resterebbe fisso: va corretta la traduzione.
        rotte = []
        for percorso in sorted(glob.glob(os.path.join(CARTELLA_TESTI, "*.py"))):
            codice = os.path.basename(percorso)[:-3]
            if codice.startswith("_"):
                continue
            for chiave, valore in interfaccia._file_testi(codice).items():
                if interfaccia.COPPIA_NEI_TESTI in chiave and interfaccia.COPPIA_NEI_TESTI not in valore:
                    rotte.append(codice)
        self.assertEqual(rotte, [])


class TestImpostazioni(Base):
    def finestra(self, imp):
        from vb.finestra_impostazioni import FinestraImpostazioni
        f = FinestraImpostazioni(imp)
        self.addCleanup(f.deleteLater)
        return f

    def test_segue_la_tendina_prima_del_salva(self):
        f = self.finestra(Impostazioni(mia_lingua="en", lingua_interlocutore="yue"))
        self.assertIn("EN | YUE", f.caselle_barra["lingue"].text())
        self.assertIn("«EN | YUE»", f.nota_coppia.text())
        f.lingua_interlocutore.setCurrentIndex(f.lingua_interlocutore.findData("ja"))
        self.assertIn("EN | JA", f.caselle_barra["lingue"].text())
        self.assertIn("«EN | JA»", f.nota_coppia.text())
        self.assertNotIn("IT | EN", f.nota_coppia.text())


class TestBarra(Base):
    def test_spiegazione_con_la_coppia(self):
        from vb.barra_sottotitoli import BarraSottotitoli
        from vb.ponte_segnali_qt import PonteEventi
        barra = BarraSottotitoli(Impostazioni(mia_lingua="en", lingua_interlocutore="yue"), PonteEventi())
        self.addCleanup(barra.deleteLater)
        self.assertIn("EN | YUE:", barra.pulsante_info.testo())
        self.assertIn("EN | YUE:", barra._info_margine.testo(), "la (i) piccola, quella di serie")
        self.assertEqual(barra.pulsante_lingue.text(), "EN | YUE")
        barra.inverti_lingue()
        self.assertIn("YUE | EN:", barra.pulsante_info.toolTip())
        self.assertIn("YUE | EN:", barra._info_margine.toolTip())


if __name__ == "__main__":
    unittest.main()
