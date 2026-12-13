"""Difetti visti dal banco sulla 1.13.7 (fisso):
A. le traduzioni provvisorie entravano nel conto degli scarti (e una riuscita toglieva l'avviso rosso);
B. la provvisoria restava sulla barra anche quando la frase definitiva veniva scartata;
C. «Come funzionano i comandi» dal tasto destro non mostrava niente;
D. una traduzione giusta di una frase che chiede di tradurre con un sinonimo («Volgi in inglese…») era scartata."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vb import traduzione_motori as tm  # noqa: E402
from vb.traduzione_motori import ModelloCheRagiona  # noqa: E402


class TestSinonimiDiTradurre(unittest.TestCase):
    def test_traduzioni_giuste_passano(self):
        for testo, uscita in (
                ("Volgi in inglese il messaggio del capo.", "Translate the boss's message into English."),
                ("Come renderesti in inglese questo?", "How would you translate this into English?"),
                ("Puoi passare in inglese la mail del cliente?", "Can you translate the customer's email into English?"),
                ("Metti in inglese questa frase.", "Put this sentence into English, translated properly.")):
            with self.subTest(testo=testo):
                self.assertFalse(tm._ragionamento_al_posto_della_traduzione(testo, uscita, "en"))

    def test_nella_propria_lingua_in_ogni_lingua(self):
        for testo, uscita, a in (
                ("Put this into Italian.", "Traducilo in italiano.", "it"),
                ("Render it in Spanish.", "Tradúcelo al español.", "es"),
                ("Put it into German.", "Übersetze es ins Deutsche.", "de"),
                ("Put it into Chinese.", "把它翻译成中文。", "zh"),
                ("Put it into Japanese.", "日本語に翻訳してください。", "ja")):
            with self.subTest(a=a):
                self.assertFalse(tm._ragionamento_al_posto_della_traduzione(testo, uscita, a))

    def test_i_ragionamenti_restano_scartati(self):
        for testo, uscita, a in (
                ("Ci sentiamo domani.", "We need to translate the sentence into English.", "en"),
                ("Ci sentiamo domani.", "The user wants a natural translation of this", "en"),
                ("Ci sentiamo domani.", "This is a translation request from Italian to English.", "en"),
                ("Talk to you tomorrow.", "We are translating from English to Italian. The context", "it"),
                ("Talk to you tomorrow.", "Translation: 明晚再傾。 I translated it naturally", "yue"),
                ("Talk to you tomorrow.", "L'utente vuole che traduca la frase in italiano.", "it"),
                ("Talk to you tomorrow.", "Der Benutzer möchte, dass ich den Satz übersetze.", "de")):
            with self.subTest(uscita=uscita):
                self.assertTrue(tm._ragionamento_al_posto_della_traduzione(testo, uscita, a))


def _pipeline_finta():
    from vb.pipeline_traduzione_live import PipelineVoiceBridge
    finta = mock.Mock()
    finta._ultimo_avviso_ollama = -1000.0
    finta._ollama_giu = lambda e: False
    finta._errore = lambda dove, e: PipelineVoiceBridge._errore(finta, dove, e)
    return PipelineVoiceBridge, finta


class TestProvvisorie(unittest.TestCase):
    def test_provvisoria_scartata_non_conta(self):
        P, finta = _pipeline_finta()
        finta._elabora_loro.side_effect = ModelloCheRagiona("gemma4:12b")
        P._elabora_loro_o_riprova(finta, mock.Mock(testo="Hello there"), False, 0.0)
        finta.correttore_modello.ragiona.assert_not_called()
        finta.eventi.sottotitolo_loro.assert_not_called()

    def test_finale_scartata_conta_e_toglie_la_provvisoria(self):
        P, finta = _pipeline_finta()
        finta._elabora_loro.side_effect = ModelloCheRagiona("gemma4:12b")
        P._elabora_loro_o_riprova(finta, mock.Mock(testo="Hello there"), True, 0.0)
        finta.correttore_modello.ragiona.assert_called_once_with("gemma4:12b")
        finta.eventi.sottotitolo_loro.assert_called_once_with("", "Hello there", True)

    def test_provvisoria_riuscita_non_azzera(self):
        from vb.pipeline_traduzione_live import PipelineVoiceBridge
        finta = mock.Mock()
        finta.maschera_attiva = False
        finta._contesti = {}
        finta.traduttore.traduci_stream.return_value = iter(["Ciao a tutti."])
        finta._segna_riuscita = lambda pezzi: PipelineVoiceBridge._segna_riuscita(finta, pezzi)
        self.assertEqual("".join(PipelineVoiceBridge._flusso(finta, "Hi all.", "en", "it", "loro", False)),
                         "Ciao a tutti.")
        finta.correttore_modello.riuscita.assert_not_called()
        finta.traduttore.traduci_stream.return_value = iter(["Ciao a tutti."])
        "".join(PipelineVoiceBridge._flusso(finta, "Hi all.", "en", "it", "loro"))
        finta.correttore_modello.riuscita.assert_called_once()


class TestSpiegazioneDalMenu(unittest.TestCase):
    def test_resta_in_vista(self):
        from vb import qt_senza_schermo
        qt_senza_schermo.prepara(forza=True)
        from PySide6.QtCore import QPoint
        from PySide6.QtWidgets import QApplication
        from vb.barra_sottotitoli import BarraSottotitoli
        from vb.impostazioni import Impostazioni
        from vb.ponte_segnali_qt import PonteEventi
        app = QApplication.instance() or QApplication([])
        barra = BarraSottotitoli(Impostazioni(mia_lingua="en", lingua_interlocutore="yue"), PonteEventi())
        self.addCleanup(barra.deleteLater)
        barra.mostra_spiegazione(QPoint(100, 100))
        app.processEvents()
        self.assertTrue(barra._fumetto.isVisible())
        self.assertIn("EN | YUE:", barra._fumetto.text())
        self.assertTrue(barra._fumetto._timer.isActive())
        barra._fumetto.hide()


if __name__ == "__main__":
    unittest.main()
