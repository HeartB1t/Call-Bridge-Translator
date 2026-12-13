"""Difetti visti dal banco sulla 1.13.3 (PC fisso, 4K al 200%).

- La tendina «Modello Ollama» si apre larga quanto il nome più lungo già alla prima apertura (e così i
  suggerimenti mentre si scrive): nella 1.13.3 la larghezza si misurava prima dello stile del riquadro.
- L'avviso aperto (es. modello scartato all'avvio) non resta dietro le Impostazioni.
- La prova dopo lo scaricamento mostra il tempo di una frase come in call, non quello della prima lettura delle
  istruzioni (25 s con la scheda video piena)."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vb import qt_senza_schermo  # noqa: E402

qt_senza_schermo.prepara(forza=True)

from PySide6.QtCore import QRect  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from vb.impostazioni import Impostazioni  # noqa: E402

NOMI = ["qwen3:4b-instruct-2507-q4_K_M", "qwen3:30b-a3b-instruct-2507-q4_K_M", "mistral-small3.2:24b"]


class Base(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        cartella = tempfile.TemporaryDirectory()
        self.addCleanup(cartella.cleanup)
        ambiente = mock.patch.dict(os.environ, {"APPDATA": cartella.name, "VB_SENZA_DISPOSITIVI": "1"})
        ambiente.start()
        self.addCleanup(ambiente.stop)


class TestTendinaLarga(Base):
    def tendina(self):
        from vb.finestra_impostazioni import TendinaModelli
        from vb.traduzione_motori import ModelloOllama
        t = TendinaModelli("qwen3:8b")
        self.addCleanup(t.deleteLater)
        t.resize(200, 30)
        t.show()
        t.imposta_elenco([ModelloOllama(n, dimensione=19 * 10**9) for n in NOMI], da_scaricare=["gemma3:27b"])
        self.app.processEvents()
        return t

    def test_prima_apertura(self):
        t = self.tendina()
        t.showPopup()
        self.app.processEvents()
        vista = t.view()
        nome = max(vista.fontMetrics().horizontalAdvance(n) for n in NOMI)
        dimensione = vista.fontMetrics().horizontalAdvance("17,7 GB")
        self.assertGreater(vista.width(), nome + dimensione, "nomi interi accanto alla dimensione")
        self.assertGreaterEqual(vista.window().width(), t.larghezza_elenco() - 4)
        t.hidePopup()

    def test_suggerimenti_mentre_scrivi(self):
        t = self.tendina()
        popup = t.completer().popup()
        popup.show()
        self.app.processEvents()
        self.assertGreaterEqual(popup.minimumWidth(), min(t.larghezza_elenco(), popup.screen().availableGeometry().width() - 40))
        popup.hide()


class TestAvvisoInVista(Base):
    def test_non_resta_dietro_le_impostazioni(self):
        from vb.barra_sottotitoli import BarraSottotitoli
        from vb.ponte_segnali_qt import PonteEventi
        barra = BarraSottotitoli(Impostazioni(), PonteEventi())
        self.addCleanup(barra.deleteLater)
        barra.show()
        barra.mostra_allarme("Il modello di traduzione «hf.co/x/y» non è della libreria ufficiale di Ollama.")
        self.app.processEvents()
        finestra = barra._allarme
        self.addCleanup(finestra.done, 0)
        area = finestra.screen().availableGeometry()
        larga = finestra.frameGeometry().width()
        if area.width() < 2 * larga + 40:
            area = QRect(0, 0, 2 * larga + 200, area.height())   # schermo di prova stretto: ne fingo uno largo
            schermo = finestra.screen()
            schermo.availableGeometry = lambda: area
            self.addCleanup(lambda: delattr(schermo, "availableGeometry"))
        # Impostazioni sopra l'avviso, nella metà sinistra: l'avviso va a destra, fuori e dentro lo schermo.
        finestra.move(area.left() + 20, finestra.y())
        coperta = QRect(area.left(), area.top(), larga + 60, area.height())
        barra.allarme_in_vista(coperta)
        self.assertFalse(finestra.frameGeometry().intersects(coperta))
        self.assertTrue(area.contains(finestra.frameGeometry()))
        self.assertTrue(finestra.isVisible())


class TestTempoDellaProva(unittest.TestCase):
    def test_si_mostra_la_seconda_frase(self):
        from vb import traduzione_motori as tm
        tempi = iter([0.0, 25.0, 30.0, 30.8])   # prima frase 25 s (istruzioni), seconda 0,8 s

        class Finto:
            def __init__(self, *a, **k):
                pass

            def precarica(self, timeout=0):
                return True

            def traduci_stream(self, testo, da, a):
                yield "Ci sentiamo domani alle dieci."
        with mock.patch.object(tm, "TraduttoreOllama", Finto), mock.patch("time.monotonic", lambda: next(tempi)):
            secondi, tradotto = tm.prova_traduzione("http://127.0.0.1:11434", "gemma3:1b")
        self.assertAlmostEqual(secondi, 0.8)
        self.assertEqual(tradotto, "Ci sentiamo domani alle dieci.")


if __name__ == "__main__":
    unittest.main()
