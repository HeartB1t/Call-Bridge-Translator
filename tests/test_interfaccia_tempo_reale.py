"""Interfaccia in tempo reale: ponte tra thread, barra dei sottotitoli, regole della finestra impostazioni.

Tutto senza schermo e senza dispositivi: QT_QPA_PLATFORM=offscreen, VB_SENZA_DISPOSITIVI=1 e una cartella
APPDATA temporanea per ogni test. Le chiavi API passano da un portachiavi in memoria, mai da quello vero,
e il campione vocale da un cifratore finto, mai dalla vera DPAPI.
"""
import inspect
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import wave
from dataclasses import asdict, replace
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE))
from vb import qt_senza_schermo  # noqa: E402

qt_senza_schermo.prepara()

import keyring  # noqa: E402
import keyring.errors  # noqa: E402
from keyring.backend import KeyringBackend  # noqa: E402
from PySide6.QtCore import QObject, QPoint, QPointF, Qt, QThread, QUrl  # noqa: E402
from PySide6.QtGui import QFontDatabase, QImage, QKeySequence, QMouseEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QComboBox, QLabel, QLineEdit  # noqa: E402

from vb import impostazioni as imp_mod  # noqa: E402
from vb import protezione_dpapi  # noqa: E402
from vb.barra_sottotitoli import (  # noqa: E402
    ETICHETTE_FASE, BarraSottotitoli, MisuratoreLivello, formatta_latenza, scala_livello,
)
from vb.chiavi_api_sicure import leggi_chiave  # noqa: E402
from vb.finestra_impostazioni import (  # noqa: E402
    CAVO_VIRTUALE, FinestraImpostazioni, combinazione_registrabile, dispositivi_audio, motori_consentiti,
    posizione_ollama,
)
from vb.impostazioni import Impostazioni  # noqa: E402
from vb.ponte_segnali_qt import CANALI, FASI, PonteEventi  # noqa: E402
from vb.tema import ACCENTO, AMBRA, GRIGIO, ROSSO, TESTO, VERDE  # noqa: E402

CHIAVE_CLAUDE = "sk-ant-api03-SEGRETISSIMA-0123456789-abcdef"
CHIAVE_ELEVENLABS = "el-SEGRETISSIMA-9876543210-zyxwvu"


class PortachiaviInMemoria(KeyringBackend):
    priority = 1

    def __init__(self):
        super().__init__()
        self.voci: dict[tuple[str, str], str] = {}

    def get_password(self, servizio, utente):
        return self.voci.get((servizio, utente))

    def set_password(self, servizio, utente, valore):
        self.voci[(servizio, utente)] = valore

    def delete_password(self, servizio, utente):
        if (servizio, utente) not in self.voci:
            raise keyring.errors.PasswordDeleteError(utente)
        del self.voci[(servizio, utente)]


class Registratore(QObject):
    """Annota ogni evento ricevuto e se è stato consegnato sul thread della GUI."""

    def __init__(self):
        super().__init__()
        self.eventi: list[tuple] = []
        self.thread_gui: list[bool] = []

    def annota(self, nome):
        def ricevi(*argomenti):
            self.eventi.append((nome, *argomenti))
            self.thread_gui.append(QThread.currentThread() is QApplication.instance().thread()
                                   and threading.current_thread() is threading.main_thread())
        return ricevi


class ProvaInterfaccia(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        cartella = tempfile.TemporaryDirectory()
        self.addCleanup(cartella.cleanup)
        self.cartella = Path(cartella.name)
        ambiente = mock.patch.dict(os.environ, {"APPDATA": cartella.name, "VB_SENZA_DISPOSITIVI": "1"})
        ambiente.start()
        self.addCleanup(ambiente.stop)

    def chiudi_alla_fine(self, widget):
        def chiudi():
            widget.close()
            widget.deleteLater()
            self.app.processEvents()
        self.addCleanup(chiudi)
        return widget

    def usa_portachiavi_in_memoria(self) -> PortachiaviInMemoria:
        portachiavi = PortachiaviInMemoria()
        self.addCleanup(keyring.set_keyring, keyring.get_keyring())
        keyring.set_keyring(portachiavi)
        return portachiavi


# ---------------------------------------------------------------------------------------------- ponte


class TestPonteEventi(ProvaInterfaccia):
    def setUp(self):
        super().setUp()
        self.ponte = PonteEventi()
        self.registro = Registratore()
        for nome in ("livello_audio", "stato", "sottotitolo_loro", "frase_mia", "avviso_cifre", "avviso",
                     "latenza", "errore"):
            getattr(self.ponte, f"segnale_{nome}").connect(self.registro.annota(nome))

    def _chiama_tutto(self):
        p = self.ponte
        p.stato("ascolto_loro")
        p.livello_audio("loro", 0.25)
        p.sottotitolo_loro("Ciao", "Hello", False)
        p.sottotitolo_loro("Ciao a tutti", "Hello everyone", True)
        p.frase_mia("Yes", "Sì")
        p.avviso_cifre(7, "by 5 PM", "nella traduzione: 17:00")
        p.avviso("Dato non riportato nella traduzione: 10.20.1.5")
        p.latenza({"riconoscimento": 420, "primo_audio": 1800})
        p.errore("parlato: TimeoutError")

    ATTESI = [
        ("stato", "ascolto_loro"),
        ("livello_audio", "loro", 0.25),
        ("sottotitolo_loro", "Ciao", "Hello", False),
        ("sottotitolo_loro", "Ciao a tutti", "Hello everyone", True),
        ("frase_mia", "Yes", "Sì"),
        ("avviso_cifre", 7, "by 5 PM", "nella traduzione: 17:00"),
        ("avviso", "Dato non riportato nella traduzione: 10.20.1.5"),
        ("latenza", {"riconoscimento": 420, "primo_audio": 1800}),
        ("errore", "parlato: TimeoutError"),
    ]

    def test_dal_thread_di_lavoro_gli_eventi_arrivano_in_coda_sul_thread_della_gui(self):
        motore = threading.Thread(target=self._chiama_tutto, name="motore")
        motore.start()
        motore.join()
        self.assertEqual(self.registro.eventi, [],
                         "consegna diretta dal thread di lavoro: i widget verrebbero toccati fuori dalla GUI")
        self.app.processEvents()
        self.assertEqual(self.registro.eventi, self.ATTESI)
        self.assertTrue(all(self.registro.thread_gui))

    def test_dal_thread_della_gui_la_consegna_e_immediata_e_in_ordine(self):
        self._chiama_tutto()
        self.assertEqual(self.registro.eventi, self.ATTESI)

    def test_piu_thread_insieme_non_perdono_eventi(self):
        def canale(nome):
            for i in range(200):
                self.ponte.livello_audio(nome, i / 200)
        gruppo = [threading.Thread(target=canale, args=(nome,)) for nome in CANALI for _ in range(2)]
        for t in gruppo:
            t.start()
        for t in gruppo:
            t.join()
        self.app.processEvents()
        self.assertEqual(len(self.registro.eventi), 800)
        for nome in CANALI:
            valori = [e[2] for e in self.registro.eventi if e[1] == nome]
            self.assertEqual(sorted(valori), sorted([i / 200 for i in range(200)] * 2))

    def test_livello_audio_resta_tra_zero_e_uno(self):
        for dato, atteso in ((1.7, 1.0), (-3.0, 0.0), (float("nan"), 0.0), (float("inf"), 1.0), (0.5, 0.5)):
            self.ponte.livello_audio("mio", dato)
            self.assertEqual(self.registro.eventi[-1], ("livello_audio", "mio", atteso))

    def test_latenza_consegna_una_copia_del_dizionario(self):
        tempi = {"riconoscimento": 400}
        motore = threading.Thread(target=lambda: (self.ponte.latenza(tempi), tempi.update(riconoscimento=-1)))
        motore.start()
        motore.join()
        self.app.processEvents()
        self.assertEqual(self.registro.eventi, [("latenza", {"riconoscimento": 400})])

    def test_i_metodi_hanno_la_firma_del_contratto_con_il_motore(self):
        contratto = {
            "livello_audio": ["canale", "rms"],
            "stato": ["fase"],
            "sottotitolo_loro": ["traduzione", "originale", "definitivo"],
            "frase_mia": ["traduzione", "originale"],
            "avviso_cifre": ["id_frase", "frase", "dettaglio"],
            "avviso": ["testo"],
            "latenza": ["ms"],
            "errore": ["testo"],
        }
        for nome, parametri in contratto.items():
            firma = inspect.signature(getattr(PonteEventi, nome))
            self.assertEqual(list(firma.parameters)[1:], parametri, nome)
        self.assertEqual(FASI, ("pronto", "ascolto_loro", "registrazione", "riconoscimento", "traduzione", "sintesi",
                                "riproduzione", "errore", "spento"))
        self.assertEqual(CANALI, ("loro", "mio"))

    def test_segnali_dall_interfaccia_verso_il_motore(self):
        ricevuti = []
        self.ponte.conferma_frase.connect(lambda id_frase, invia: ricevuti.append((id_frase, invia)))
        self.ponte.parla.connect(lambda premuto: ricevuti.append(premuto))
        self.ponte.conferma_frase.emit(12, True)
        self.ponte.conferma_frase.emit(13, False)
        self.ponte.parla.emit(True)
        self.assertEqual(ricevuti, [(12, True), (13, False), True])


# ---------------------------------------------------------------------------------------------- barra


def _evento_mouse(widget, tipo, globale: QPoint, bottone, premuti):
    locale = widget.mapFromGlobal(globale)
    QApplication.sendEvent(widget, QMouseEvent(tipo, QPointF(locale), QPointF(globale), bottone, premuti,
                                               Qt.KeyboardModifier.NoModifier))


class ProvaBarra(ProvaInterfaccia):
    IMPOSTAZIONI = Impostazioni()

    def setUp(self):
        super().setUp()
        self.ponte = PonteEventi()
        self.barra = self.chiudi_alla_fine(BarraSottotitoli(self.IMPOSTAZIONI, self.ponte))
        self.durata_altezza_predefinita = self.barra.durata_altezza_ms
        self.barra.durata_altezza_ms = 0
        self.barra.move(20, 20)
        self.barra.show()
        self.ponte.stato("pronto")
        self.app.processEvents()

    def assesta(self):
        self.app.processEvents()
        self.barra.assesta()
        self.app.processEvents()


class TestBarraFinestra(ProvaBarra):
    def test_resta_sopra_senza_bordi_e_senza_prendere_il_fuoco(self):
        bandiere = self.barra.windowFlags()
        self.assertEqual(self.barra.windowType(), Qt.WindowType.Tool)
        for bandiera in (Qt.WindowType.FramelessWindowHint, Qt.WindowType.WindowStaysOnTopHint,
                         Qt.WindowType.WindowDoesNotAcceptFocus):
            self.assertTrue(bandiere & bandiera, bandiera)
        self.assertTrue(self.barra.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating))
        self.assertTrue(self.barra.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground))
        self.assertEqual(self.barra.focusPolicy(), Qt.FocusPolicy.NoFocus)
        for pulsante in (self.barra.pulsante_parla, self.barra.pulsante_impostazioni, self.barra.pulsante_chiudi,
                         self.barra.pannello_trattenute.pulsante_invia, self.barra.pannello_trattenute.pulsante_scarta):
            self.assertEqual(pulsante.focusPolicy(), Qt.FocusPolicy.NoFocus)

    def test_su_windows_la_finestra_viene_marcata_come_non_attivabile(self):
        import ctypes

        non_attivare, stile_esteso = 0x08000000, -20
        finto = mock.MagicMock()
        finto.user32.GetWindowLongPtrW.return_value = 0x80
        with mock.patch.object(sys, "platform", "win32"), mock.patch.object(ctypes, "windll", finto, create=True):
            self.barra._non_attivare_mai()
        letto, scritto = finto.user32.GetWindowLongPtrW.call_args.args, finto.user32.SetWindowLongPtrW.call_args.args
        self.assertEqual(letto[0].value, int(self.barra.winId()))
        self.assertEqual(letto[1], stile_esteso)
        self.assertEqual(scritto[1:], (stile_esteso, 0x80 | non_attivare))

        rotto = mock.MagicMock()
        rotto.user32.GetWindowLongPtrW.side_effect = OSError("accesso negato")
        with mock.patch.object(sys, "platform", "win32"), mock.patch.object(ctypes, "windll", rotto, create=True):
            self.barra._non_attivare_mai()
        with mock.patch.object(sys, "platform", "win32"):
            self.barra._non_attivare_mai()

    def test_su_windows_la_barra_del_titolo_delle_impostazioni_diventa_scura(self):
        import ctypes

        from vb.tema import barra_titolo_scura

        finestra = self.chiudi_alla_fine(FinestraImpostazioni(Impostazioni()))
        finto = mock.MagicMock()
        with mock.patch.object(sys, "platform", "win32"), mock.patch.object(ctypes, "windll", finto, create=True):
            barra_titolo_scura(finestra)
        maniglia, attributo, _, dimensione = finto.dwmapi.DwmSetWindowAttribute.call_args.args
        self.assertEqual((maniglia.value, attributo, dimensione), (int(finestra.winId()), 20, 4))
        with mock.patch.object(sys, "platform", "win32"):
            barra_titolo_scura(finestra)
        finto.reset_mock()
        barra_titolo_scura(finestra)
        finto.dwmapi.DwmSetWindowAttribute.assert_not_called()

    def test_chiudere_la_barra_chiude_l_applicazione(self):
        # Le finestre Tool di Qt non lo fanno da sole: senza l'attributo l'app resterebbe viva e invisibile.
        self.assertTrue(self.barra.testAttribute(Qt.WidgetAttribute.WA_QuitOnClose))
        QTest.mouseClick(self.barra.pulsante_chiudi, Qt.MouseButton.LeftButton)
        self.assertFalse(self.barra.isVisible())

    def test_prima_che_il_motore_parli_la_barra_non_si_dichiara_pronta(self):
        barra = self.chiudi_alla_fine(BarraSottotitoli(self.IMPOSTAZIONI, PonteEventi()))
        self.assertEqual(barra.fase, "spento")
        self.assertEqual(barra.etichetta_fase.text(), "Avvio…")
        self.assertEqual(barra.punto_fase.tinta(), GRIGIO)
        self.assertEqual(barra.riga_loro.text(), "Preparo la traduzione…")
        self.assertNotIn("Ctrl+Space", barra.riga_originale.text())
        self.assertEqual(barra.height(), barra.sizeHint().height())

    def test_il_testo_a_riposo_segue_la_fase(self):
        self.assertIn("quando qualcuno parla", self.barra.riga_loro.text())
        self.ponte.stato("spento")
        self.assertEqual(self.barra.riga_loro.text(), "Preparo la traduzione…")
        self.ponte.stato("errore")
        self.assertEqual(self.barra.riga_loro.text(), "Traduzione ferma per un errore.")
        self.ponte.stato("pronto")
        self.assertIn("quando qualcuno parla", self.barra.riga_loro.text())
        self.ponte.sottotitolo_loro("Ciao", "Hello", True)
        self.ponte.stato("errore")
        self.assertEqual(self.barra.riga_loro.text(), "Ciao", "un sottotitolo già arrivato non va coperto")

    def test_stato_a_riposo(self):
        self.assertEqual(self.barra.width(), 760)
        self.assertEqual(self.barra.fase, "pronto")
        self.assertEqual(self.barra.etichetta_fase.text(), "Pronto")
        self.assertEqual(self.barra.punto_fase.tinta(), VERDE)
        self.assertEqual(self.barra.etichetta_lingue.text(), "Inglese → Italiano")
        self.assertIn("sottotitoli", self.barra.riga_loro.text().lower())
        self.assertIn("Ctrl+Space", self.barra.riga_originale.text())
        self.assertTrue(self.barra.riga_mia.isHidden())
        self.assertTrue(self.barra.pannello_trattenute.isHidden())
        self.assertTrue(self.barra.riga_avviso.isHidden())
        self.assertTrue(self.barra.distintivo_latenza.isHidden())

    def test_ogni_fase_ha_un_etichetta_italiana_e_un_colore(self):
        self.assertEqual(set(ETICHETTE_FASE), set(FASI))
        attivi = set(FASI) - {"pronto", "errore", "spento", "riproduzione"}
        for fase in FASI:
            self.ponte.stato(fase)
            self.assertEqual(self.barra.fase, fase)
            self.assertEqual(self.barra.etichetta_fase.text(), ETICHETTE_FASE[fase])
            atteso = ACCENTO if fase in attivi else {"pronto": VERDE, "riproduzione": VERDE, "errore": ROSSO, "spento": GRIGIO}[fase]
            self.assertEqual(self.barra.punto_fase.tinta(), atteso.upper(), fase)
        self.assertEqual([ETICHETTE_FASE[f] for f in ("pronto", "ascolto_loro", "registrazione", "riconoscimento",
                                                      "traduzione", "riproduzione")],
                         ["Pronto", "Ascolto…", "Registro…", "Riconosco…", "Traduco…", "Nella call"])

    def test_una_fase_sconosciuta_non_rompe_la_barra(self):
        self.ponte.stato("caricamento_modello")
        # Più lunga delle fasi note: dalla 1.13 si accorcia con «…» invece di essere tagliata a metà lettera,
        # e il testo intero resta nel suggerimento.
        testo = self.barra.etichetta_fase.text()
        self.assertTrue(testo == "Caricamento modello" or ("Caricamento modello".startswith(testo[:-1])
                                                         and testo.endswith("…")), testo)
        if testo != "Caricamento modello":
            self.assertEqual(self.barra.etichetta_fase.toolTip(), "Caricamento modello")
        self.assertEqual(self.barra.punto_fase.tinta(), GRIGIO)

    def test_l_etichetta_della_fase_ha_larghezza_fissa(self):
        larghezze = set()
        for fase in FASI:
            self.ponte.stato(fase)
            self.assesta()
            larghezze.add((self.barra.etichetta_fase.width(), self.barra.etichetta_lingue.x()))
        self.assertEqual(len(larghezze), 1, "la testata si sposta quando cambia la fase")

    def test_il_motore_aggiorna_la_barra_da_un_altro_thread(self):
        def motore():
            self.ponte.stato("ascolto_loro")
            self.ponte.sottotitolo_loro("Buongiorno", "Good morning", True)
            self.ponte.livello_audio("loro", 0.3)
            self.ponte.avviso_cifre(4, "by 5 PM", "nella traduzione: 17:00")
        filo = threading.Thread(target=motore)
        filo.start()
        filo.join()
        self.assertEqual(self.barra.fase, "pronto")
        self.assertNotEqual(self.barra.riga_loro.text(), "Buongiorno")
        self.app.processEvents()
        self.assertEqual(self.barra.fase, "ascolto_loro")
        self.assertEqual(self.barra.riga_loro.text(), "Buongiorno")
        self.assertEqual(self.barra.pannello_trattenute.in_attesa(), [4])
        self.barra.assesta()
        self.assertGreater(self.barra.misuratore_loro.valore, 0.5)

    def test_trascinamento_con_il_mouse(self):
        partenza = self.barra.pos()
        presa = self.barra.mapToGlobal(QPoint(300, 6))
        sinistro, nessuno = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
        _evento_mouse(self.barra, QMouseEvent.Type.MouseButtonPress, presa, sinistro, sinistro)
        _evento_mouse(self.barra, QMouseEvent.Type.MouseMove, presa + QPoint(35, 48), nessuno, sinistro)
        _evento_mouse(self.barra, QMouseEvent.Type.MouseButtonRelease, presa + QPoint(35, 48), sinistro, nessuno)
        self.assertEqual(self.barra.pos() - partenza, QPoint(35, 48))
        _evento_mouse(self.barra, QMouseEvent.Type.MouseMove, presa + QPoint(90, 90), nessuno, nessuno)
        self.assertEqual(self.barra.pos() - partenza, QPoint(35, 48), "si muove anche senza tasto premuto")

    def test_ingranaggio_chiede_le_impostazioni(self):
        richieste = []
        self.barra.apri_impostazioni.connect(lambda: richieste.append(True))
        QTest.mouseClick(self.barra.pulsante_impostazioni, Qt.MouseButton.LeftButton)
        self.assertEqual(richieste, [True])


class TestBarraSottotitoliDalVivo(ProvaBarra):
    def test_il_parziale_viene_sostituito_dal_definitivo(self):
        self.ponte.sottotitolo_loro("Possiamo spostare", "Can we move", False)
        riga = self.barra.riga_loro
        self.assertEqual(riga.text(), "Possiamo spostare")
        self.assertEqual(self.barra.riga_originale.text(), "Can we move")
        self.assertTrue(riga.font().italic())
        self.assertLess(riga.palette().color(riga.foregroundRole()).alphaF(), 0.8)

        self.ponte.sottotitolo_loro("Possiamo spostare la revisione dei log", "Can we move the log review", False)
        self.assertEqual(riga.text(), "Possiamo spostare la revisione dei log")

        self.ponte.sottotitolo_loro("Possiamo spostare la revisione dei log a mercoledì?",
                                    "Can we move the log review to Wednesday?", True)
        self.assertEqual(riga.text(), "Possiamo spostare la revisione dei log a mercoledì?")
        self.assertEqual(self.barra.riga_originale.text(), "Can we move the log review to Wednesday?")
        self.assertFalse(riga.font().italic())
        self.assertEqual(riga.palette().color(riga.foregroundRole()).alphaF(), 1.0)
        self.assertEqual(riga.palette().color(riga.foregroundRole()).name().upper(), TESTO)
        self.assertGreaterEqual(riga.font().weight(), 600)

    def test_un_nuovo_parziale_sostituisce_il_definitivo_precedente(self):
        self.ponte.sottotitolo_loro("Prima frase.", "First sentence.", True)
        self.ponte.sottotitolo_loro("Seconda", "Second", False)
        self.assertEqual(self.barra.riga_loro.text(), "Seconda")
        self.assertTrue(self.barra.riga_loro.font().italic())

    def test_dimensione_del_sottotitolo_dalle_impostazioni(self):
        self.ponte.sottotitolo_loro("Testo", "Text", True)
        self.assertEqual(self.barra.riga_loro.font().pixelSize(), self.IMPOSTAZIONI.dimensione_testo + 3)
        self.barra.applica(replace(self.IMPOSTAZIONI, dimensione_testo=22))
        self.assertEqual(self.barra.riga_loro.font().pixelSize(), 25)
        self.assertEqual(self.barra.riga_loro.text(), "Testo")
        self.assertEqual(self.barra.riga_mia.font().pixelSize(), 22)

    def test_originale_nascosto_se_non_richiesto_o_assente(self):
        self.ponte.sottotitolo_loro("Ciao", "Hello", True)
        self.assertFalse(self.barra.riga_originale.isHidden())
        self.barra.applica(replace(self.IMPOSTAZIONI, mostra_originale=False))
        self.assertTrue(self.barra.riga_originale.isHidden())
        self.assertEqual(self.barra.riga_loro.text(), "Ciao")
        self.barra.applica(self.IMPOSTAZIONI)
        self.assertFalse(self.barra.riga_originale.isHidden())
        # Chi parla già la mia lingua: il motore manda il testo senza originale.
        self.ponte.sottotitolo_loro("Buongiorno a tutti", "", True)
        self.assertTrue(self.barra.riga_originale.isHidden())

    def test_solo_originale_finche_la_traduzione_non_arriva(self):
        self.ponte.sottotitolo_loro("", "We are seeing", False)
        self.assertEqual(self.barra.riga_loro.text(), "We are seeing")
        self.assertTrue(self.barra.riga_originale.isHidden())

    def test_sottotitolo_vuoto_riporta_il_segnaposto(self):
        self.ponte.sottotitolo_loro("Ciao", "Hello", True)
        self.ponte.sottotitolo_loro("  ", "", True)
        self.assertIn("sottotitoli", self.barra.riga_loro.text().lower())

    def test_il_testo_del_motore_non_viene_mai_interpretato_come_html(self):
        pannello = self.barra.pannello_trattenute
        righe = [self.barra.riga_loro, self.barra.riga_originale, self.barra.riga_mia, self.barra.riga_avviso.testo,
                 pannello.riga_frase, pannello.riga_motivo, self.barra.etichetta_fase]
        for riga in righe:
            self.assertEqual(riga.textFormat(), Qt.TextFormat.PlainText)
        iniezione = "<img src='file:///c:/windows/win.ini'><b>grassetto</b>"
        self.ponte.sottotitolo_loro(iniezione, iniezione, True)
        self.ponte.frase_mia(iniezione, iniezione)
        self.ponte.avviso(iniezione)
        self.ponte.avviso_cifre(1, iniezione, iniezione)
        self.assertEqual(self.barra.riga_loro.text(), iniezione)
        self.assertEqual(pannello.riga_frase.text(), iniezione)
        self.assertEqual(self.barra.riga_avviso.testo.text(), iniezione)

    def test_le_mie_frasi_si_accodano_una_per_una(self):
        riga = self.barra.riga_mia
        self.ponte.stato("registrazione")
        self.assertTrue(riga.isHidden())
        originale = "Sì, lo sto guardando adesso. Vedo 240 tentativi."
        self.ponte.frase_mia("Yes, I'm looking at it right now.", originale)
        self.assertFalse(riga.isHidden())
        self.assertEqual(riga.text(), "Tu → Yes, I'm looking at it right now.")
        self.assertEqual(riga.palette().color(riga.foregroundRole()).name().upper(), ACCENTO)
        self.ponte.frase_mia("I see 240 attempts.", originale)
        self.assertEqual(riga.text(), "Tu → Yes, I'm looking at it right now. I see 240 attempts.")
        self.assertEqual(riga.toolTip(), originale, "l'originale del turno va mostrato una volta sola")

    def test_delle_mie_frasi_restano_visibili_solo_le_ultime(self):
        for numero in range(1, 5):
            self.ponte.frase_mia(f"Sentence {numero}.", "")
        self.assertEqual(self.barra.riga_mia.text(), "Tu → … Sentence 3. Sentence 4.")

    def test_un_nuovo_turno_attenua_e_poi_sostituisce_l_anteprima(self):
        riga = self.barra.riga_mia
        self.ponte.stato("registrazione")
        self.ponte.frase_mia("First turn.", "Primo turno.")
        self.ponte.stato("riproduzione")
        self.ponte.stato("pronto")
        self.assertEqual(riga.palette().color(riga.foregroundRole()).alphaF(), 1.0)

        self.ponte.stato("registrazione")
        self.assertEqual(riga.text(), "Tu → First turn.")
        self.assertLess(riga.palette().color(riga.foregroundRole()).alphaF(), 0.6)
        # Le fasi dell'altra corsia arrivano in mezzo al mio turno: l'anteprima non deve dipenderne.
        self.ponte.stato("ascolto_loro")
        self.ponte.stato("pronto")
        self.assertEqual(riga.text(), "Tu → First turn.")

        self.ponte.frase_mia("Second turn.", "Secondo turno.")
        self.assertEqual(riga.text(), "Tu → Second turn.")
        self.assertEqual(riga.palette().color(riga.foregroundRole()).alphaF(), 1.0)

    def test_l_anteprima_non_cresce_all_infinito(self):
        for numero in range(200):
            self.ponte.frase_mia(f"Sentence {numero}.", "")
        self.assertLessEqual(len(self.barra._frasi_mie), 20)
        self.assertEqual(self.barra.riga_mia.text(), "Tu → … Sentence 198. Sentence 199.")

    def test_frase_mia_vuota_ignorata(self):
        self.ponte.frase_mia("   ", "qualcosa")
        self.assertTrue(self.barra.riga_mia.isHidden())


class TestBarraFrasiTrattenute(ProvaBarra):
    def setUp(self):
        super().setUp()
        self.decisioni = []
        self.ponte.conferma_frase.connect(lambda id_frase, invia: self.decisioni.append((id_frase, invia)))
        self.pannello = self.barra.pannello_trattenute

    def _clic(self, pulsante):
        self.assesta()
        QTest.mouseClick(pulsante, Qt.MouseButton.LeftButton)

    def test_la_frase_trattenuta_compare_in_ambra_con_i_due_pulsanti(self):
        self.ponte.avviso_cifre(7, "I'll send you the report by 5 PM.", "nell'originale: 15:00; nella traduzione: 17:00")
        self.assesta()
        self.assertTrue(self.pannello.isVisible())
        self.assertEqual(self.pannello.riga_frase.text(), "I'll send you the report by 5 PM.")
        self.assertEqual(self.pannello.riga_motivo.text(), "nell'originale: 15:00; nella traduzione: 17:00")
        self.assertEqual(self.pannello.pulsante_invia.text(), "Invia")
        self.assertEqual(self.pannello.pulsante_scarta.text(), "Scarta")
        self.assertTrue(self.pannello.pulsante_invia.isVisible() and self.pannello.pulsante_scarta.isVisible())
        for riga in (self.pannello.titolo_motivo, self.pannello.riga_motivo):
            self.assertEqual(riga.palette().color(riga.foregroundRole()).name().upper(), AMBRA)
        self.assertFalse(self.pannello.contatore.isVisible())
        self.assertEqual(self.decisioni, [])

    def test_coda_di_frasi_invia_e_scarta_con_gli_id_giusti(self):
        for id_frase in (11, 12, 13):
            self.ponte.avviso_cifre(id_frase, f"Sentence {id_frase}", f"dettaglio {id_frase}")
        self.assertEqual(self.pannello.in_attesa(), [11, 12, 13])
        self.assesta()
        self.assertEqual(self.pannello.riga_frase.text(), "Sentence 11")
        self.assertEqual(self.pannello.contatore.text(), "altre 2 in attesa")
        self.assertTrue(self.pannello.contatore.isVisible())

        self._clic(self.pannello.pulsante_invia)
        self.assertEqual(self.decisioni, [(11, True)])
        self.assertEqual(self.pannello.riga_frase.text(), "Sentence 12")
        self.assertEqual(self.pannello.riga_motivo.text(), "dettaglio 12")
        self.assertEqual(self.pannello.contatore.text(), "un'altra in attesa")

        self._clic(self.pannello.pulsante_scarta)
        self.assertEqual(self.decisioni, [(11, True), (12, False)])
        self.assertEqual(self.pannello.riga_frase.text(), "Sentence 13")
        self.assertFalse(self.pannello.contatore.isVisible())

        self._clic(self.pannello.pulsante_invia)
        self.assertEqual(self.decisioni, [(11, True), (12, False), (13, True)])
        self.assertEqual(self.pannello.in_attesa(), [])
        self.assertTrue(self.pannello.isHidden())

    def test_il_pannello_sparisce_e_la_barra_si_riaccorcia(self):
        self.assesta()
        altezza_a_riposo = self.barra.height()
        self.ponte.avviso_cifre(1, "Held sentence", "nella traduzione: 17:00")
        self.assesta()
        self.assertGreater(self.barra.height(), altezza_a_riposo + 40)
        self._clic(self.pannello.pulsante_scarta)
        self.assesta()
        self.assertEqual(self.barra.height(), altezza_a_riposo)
        self.assertEqual(self.decisioni, [(1, False)])

    def test_spegnendo_il_motore_le_frasi_in_sospeso_spariscono(self):
        self.ponte.avviso_cifre(3, "frase del motore di prima", "nella traduzione: 17:00")
        self.ponte.avviso_cifre(4, "altra frase", "")
        self.ponte.stato("spento")
        self.assertEqual(self.pannello.in_attesa(), [])
        self.assertTrue(self.pannello.isHidden())
        self.assertEqual(self.decisioni, [], "svuotare la coda non è una decisione dell'utente")
        # Il motore riavviato riparte a contare da 1: la frase nuova non deve ereditare niente dalla vecchia.
        self.ponte.stato("pronto")
        self.ponte.avviso_cifre(3, "frase del motore nuovo", "")
        self._clic(self.pannello.pulsante_invia)
        self.assertEqual(self.decisioni, [(3, True)])

    def test_lo_stesso_id_aggiorna_la_frase_senza_duplicarla(self):
        self.ponte.avviso_cifre(5, "prima versione", "a")
        self.ponte.avviso_cifre(6, "altra frase", "b")
        self.ponte.avviso_cifre(5, "versione corretta", "c")
        self.assertEqual(self.pannello.in_attesa(), [5, 6])
        self.assertEqual(self.pannello.riga_frase.text(), "versione corretta")

    def test_una_frase_arrivata_dopo_la_decisione_non_si_perde(self):
        self.ponte.avviso_cifre(1, "uno", "")
        self._clic(self.pannello.pulsante_invia)
        self.assertTrue(self.pannello.isHidden())
        self.ponte.avviso_cifre(2, "due", "")
        self.assesta()
        self.assertTrue(self.pannello.isVisible())
        self.assertEqual(self.pannello.riga_frase.text(), "due")
        self.assertTrue(self.pannello.riga_motivo.text(), "senza dettaglio dal motore resta comunque una spiegazione")


class TestBarraAvvisiELatenza(ProvaBarra):
    def test_avviso_in_ambra_ed_errore_in_rosso(self):
        riga = self.barra.riga_avviso
        self.ponte.avviso("Dato non riportato nella traduzione: 10.20.1.5")
        self.assertFalse(riga.isHidden())
        self.assertEqual(riga.testo.text(), "Dato non riportato nella traduzione: 10.20.1.5")
        self.assertFalse(riga.e_errore())
        self.assertEqual(riga.testo.palette().color(riga.testo.foregroundRole()).name().upper(), AMBRA)

        self.ponte.errore("parlato: TimeoutError: timed out")
        self.assertEqual(riga.testo.text(), "parlato: TimeoutError: timed out")
        self.assertTrue(riga.e_errore())
        self.assertEqual(riga.testo.palette().color(riga.testo.foregroundRole()).name().upper(), ROSSO)
        self.assertEqual(self.barra.fase, "pronto", "la riga d'errore non cambia la fase: quella la decide il motore")
        self.assertEqual(self.barra.etichetta_fase.toolTip(), "")

    def test_l_avviso_dura_circa_sei_secondi(self):
        self.assertEqual(self.barra.durata_avviso_ms, 6000)

    def test_l_avviso_si_dissolve_da_solo_e_la_barra_si_riaccorcia(self):
        self.assesta()
        altezza_a_riposo = self.barra.height()
        self.barra.durata_avviso_ms, self.barra.durata_dissolvenza_ms = 40, 40
        self.ponte.avviso("Cifra o data forse persa: 240")
        self.assesta()
        self.assertTrue(self.barra.riga_avviso.isVisible())
        self.assertGreater(self.barra.height(), altezza_a_riposo)
        QTest.qWait(400)
        self.assesta()
        self.assertTrue(self.barra.riga_avviso.isHidden())
        self.assertEqual(self.barra.height(), altezza_a_riposo)

    def test_l_errore_resta_finche_il_motore_resta_in_errore(self):
        self.barra.durata_avviso_ms, self.barra.durata_dissolvenza_ms = 80, 0
        riga = self.barra.riga_avviso
        # Avvio non riuscito: il motore manda l'errore, poi la fase, e lì si ferma.
        self.ponte.errore("Avvio non riuscito: Microfono virtuale non trovato: installa VB-Cable")
        self.ponte.stato("errore")
        QTest.qWait(400)
        self.assertFalse(riga.isHidden(), "il motivo dell'errore è sparito mentre la barra è ancora in errore")
        self.assertEqual(self.barra.etichetta_fase.toolTip(),
                         "Avvio non riuscito: Microfono virtuale non trovato: installa VB-Cable")
        self.assertEqual(self.barra.riga_loro.text(), "Traduzione ferma per un errore.")

        self.ponte.stato("spento")
        self.assertFalse(riga.isHidden())
        self.assertEqual(self.barra.etichetta_fase.toolTip(), "")
        QTest.qWait(400)
        self.assertTrue(riga.isHidden(), "uscito dall'errore, il messaggio deve dissolversi come gli altri")

    def test_un_errore_passeggero_si_dissolve_come_un_avviso(self):
        self.barra.durata_avviso_ms, self.barra.durata_dissolvenza_ms = 80, 0
        # La corsia dell'ascolto fa così: errore, fase errore e subito di nuovo pronto.
        self.ponte.errore("ascolto: TimeoutError: timed out")
        self.ponte.stato("errore")
        self.ponte.stato("pronto")
        self.assertFalse(self.barra.riga_avviso.isHidden())
        QTest.qWait(400)
        self.assertTrue(self.barra.riga_avviso.isHidden())

    def test_errore_persistente_anche_se_la_fase_arriva_prima_del_testo(self):
        self.barra.durata_avviso_ms, self.barra.durata_dissolvenza_ms = 80, 0
        self.ponte.stato("errore")
        self.ponte.errore("parlato: URLError: connessione rifiutata")
        self.assertEqual(self.barra.punto_fase.toolTip(), "parlato: URLError: connessione rifiutata")
        QTest.qWait(300)
        self.assertFalse(self.barra.riga_avviso.isHidden())
        # Un semplice avviso, invece, se ne va anche durante l'errore.
        self.ponte.avviso("Connessione bloccata verso example.com:443")
        QTest.qWait(300)
        self.assertTrue(self.barra.riga_avviso.isHidden())

    def test_un_nuovo_avviso_riparte_da_capo(self):
        self.barra.durata_avviso_ms, self.barra.durata_dissolvenza_ms = 400, 0
        self.ponte.avviso("primo")
        QTest.qWait(250)
        self.ponte.avviso("secondo")
        QTest.qWait(250)
        self.assertFalse(self.barra.riga_avviso.isHidden(), "il secondo avviso è sparito con il tempo del primo")
        self.assertEqual(self.barra.riga_avviso.testo.text(), "secondo")
        QTest.qWait(500)
        self.assertTrue(self.barra.riga_avviso.isHidden())

    def test_avviso_vuoto_ignorato(self):
        self.ponte.avviso("  ")
        self.ponte.errore("")
        self.assertTrue(self.barra.riga_avviso.isHidden())

    def test_formato_della_latenza_con_la_virgola(self):
        self.assertEqual(formatta_latenza(1800), "1,8 s")
        self.assertEqual(formatta_latenza(420), "0,4 s")
        self.assertEqual(formatta_latenza(12349), "12,3 s")
        self.assertEqual(formatta_latenza(0), "0,0 s")

    def test_tempi_spenti_non_si_vedono_ma_si_ricordano(self):
        distintivo = self.barra.distintivo_latenza
        self.barra.applica(replace(self.IMPOSTAZIONI, mostra_tempi=False))
        self.ponte.latenza({"sottotitolo": 1700})
        self.assertTrue(distintivo.isHidden())
        self.barra.applica(replace(self.IMPOSTAZIONI, mostra_tempi=True))
        self.assertFalse(distintivo.isHidden(), "accesi dalle Impostazioni: compare subito l'ultimo tempo")
        self.assertEqual(distintivo.testo(), "1,7 s")

    def test_tempi_delle_due_corsie_nel_suggerimento(self):
        distintivo = self.barra.distintivo_latenza
        self.barra.applica(replace(self.IMPOSTAZIONI, mostra_tempi=True))
        self.ponte.latenza({"sottotitolo": 1900})
        self.ponte.latenza({"riconoscimento": 400, "primo_audio": 1500})
        self.assertEqual(distintivo.testo(), "1,5 s")
        self.assertEqual(distintivo.toolTip(), "Chi parla nella call:\n  Sottotitolo tradotto: 1,9 s\n"
                                               "Tu:\n  Riconoscimento: 0,4 s\n  Tua voce tradotta nella call: 1,5 s")

    def test_senza_traduzione_l_originale_e_grigio(self):
        """Prova 1.11.96: con Ollama spento l'inglese nella riga principale sembrava la traduzione."""
        riga = self.barra.riga_loro
        tinta = lambda: riga.palette().color(riga.foregroundRole()).name().upper()  # noqa: E731
        self.ponte.sottotitolo_loro("", "The backup job failed again", False)
        self.assertEqual(riga.text(), "The backup job failed again")
        self.assertEqual(tinta(), GRIGIO)
        self.ponte.sottotitolo_loro("Il backup è fallito di nuovo", "The backup job failed again", True)
        self.assertNotEqual(tinta(), GRIGIO)

    def test_distintivo_della_latenza(self):
        distintivo = self.barra.distintivo_latenza
        self.barra.applica(replace(self.IMPOSTAZIONI, mostra_tempi=True))
        self.ponte.latenza({"riconoscimento": 420, "prima_frase": 1150, "primo_audio": 1800})
        self.assertFalse(distintivo.isHidden())
        self.assertEqual(distintivo.testo(), "1,8 s")
        self.assertEqual(distintivo.tinta(), GRIGIO)
        self.assertEqual(distintivo.toolTip(), "Tu:\n  Riconoscimento: 0,4 s\n  Prima frase tradotta: 1,2 s\n"
                                               "  Tua voce tradotta nella call: 1,8 s")

        self.ponte.latenza({"riconoscimento": 380, "prima_frase": 1100})
        self.assertEqual(distintivo.testo(), "1,1 s")
        self.ponte.latenza({"riconoscimento": 380})
        self.assertEqual(distintivo.testo(), "0,4 s")
        self.ponte.latenza({"primo_audio": 4200})
        self.assertEqual(distintivo.testo(), "4,2 s")
        self.assertEqual(distintivo.tinta(), AMBRA, "oltre la soglia la latenza va segnalata")
        self.ponte.latenza({"altro_tempo": 900.0, "nota": "testo", "attivo": True})
        self.assertEqual(distintivo.testo(), "0,9 s")
        self.ponte.latenza({})
        self.assertEqual(distintivo.testo(), "0,9 s")

    def test_distintivo_della_modalita(self):
        distintivo = self.barra.distintivo_modo
        self.assertEqual((distintivo.testo(), distintivo.tinta()), ("solo locale", VERDE))
        self.barra.applica(replace(self.IMPOSTAZIONI, solo_locale=False, motore_traduzione="claude"))
        self.assertEqual((distintivo.testo(), distintivo.tinta()), ("cloud", AMBRA))
        self.barra.applica(replace(self.IMPOSTAZIONI, solo_locale=False, motore_voce="clone_cloud"))
        self.assertEqual((distintivo.testo(), distintivo.tinta()), ("cloud", AMBRA))
        self.barra.applica(replace(self.IMPOSTAZIONI, solo_locale=False))
        self.assertEqual((distintivo.testo(), distintivo.tinta()), ("locale", GRIGIO))
        self.barra.applica(replace(self.IMPOSTAZIONI, solo_locale=True, motore_traduzione="claude"))
        self.assertEqual(distintivo.testo(), "solo locale")

    def test_applica_aggiorna_lingue_opacita_e_suggerimento_del_tasto(self):
        self.barra.applica(replace(self.IMPOSTAZIONI, mia_lingua="fr", lingua_interlocutore="de", opacita=70,
                                   tasto_parla="F8", modalita_tasto="alterna"))
        self.assertEqual(self.barra.etichetta_lingue.text(), "Tedesco → Francese")
        self.assertAlmostEqual(self.barra._opacita, 0.70)
        self.assertIn("F8", self.barra.riga_originale.text())
        self.assertIn("ripremi", self.barra.riga_originale.text())
        self.assertIn("F8", self.barra.pulsante_parla.toolTip())
        self.assertIn("Tieni premuto", self.barra.pulsante_parla.toolTip())
        self.assertEqual(self.barra.impostazioni.opacita, 70)
        for fuori_scala, attesa in ((5, 0.40), (250, 1.0)):
            self.barra.applica(replace(self.IMPOSTAZIONI, opacita=fuori_scala))
            self.assertAlmostEqual(self.barra._opacita, attesa)

    def test_applica_non_cambia_la_fase_ne_cancella_i_testi(self):
        self.ponte.stato("riproduzione")
        self.ponte.sottotitolo_loro("Ciao", "Hello", True)
        self.ponte.frase_mia("Yes.", "Sì.")
        self.barra.applica(replace(self.IMPOSTAZIONI, opacita=60))
        self.assertEqual(self.barra.fase, "riproduzione")
        self.assertEqual(self.barra.etichetta_fase.text(), "Nella call")
        self.assertEqual(self.barra.riga_loro.text(), "Ciao")
        self.assertEqual(self.barra.riga_mia.text(), "Tu → Yes.")


class TestBarraMisuratori(ProvaBarra):
    def test_scala_in_decibel(self):
        self.assertEqual(scala_livello(0.0), 0.0)
        self.assertEqual(scala_livello(-0.2), 0.0)
        self.assertEqual(scala_livello(0.0005), 0.0)
        self.assertEqual(scala_livello(1.0), 1.0)
        self.assertAlmostEqual(scala_livello(10 ** (-30 / 20)), 0.5, places=6)
        valori = [scala_livello(r) for r in (0.003, 0.01, 0.03, 0.1, 0.3)]
        self.assertEqual(valori, sorted(valori))
        self.assertTrue(all(0.0 < v < 1.0 for v in valori))

    def test_sale_in_fretta_e_scende_morbido(self):
        misuratore = MisuratoreLivello(TESTO)
        self.addCleanup(misuratore.deleteLater)
        misuratore.imposta_rms(0.5)
        self.assertEqual(misuratore.valore, 0.0)
        misuratore.avanza(0.016)
        dopo_un_fotogramma = misuratore.valore
        self.assertGreater(dopo_un_fotogramma, 0.3)
        misuratore.avanza(0.2)
        picco = misuratore.valore
        self.assertAlmostEqual(picco, scala_livello(0.5), places=2)

        misuratore.imposta_rms(0.0)
        misuratore.avanza(0.1)
        dopo_un_decimo = misuratore.valore
        self.assertLess(dopo_un_decimo, picco)
        self.assertGreater(dopo_un_decimo, picco - 0.25, "la discesa deve essere graduale, non un salto")
        precedente = dopo_un_decimo
        for _ in range(10):
            misuratore.avanza(0.016)
            self.assertLessEqual(misuratore.valore, precedente)
            precedente = misuratore.valore
        self.assertTrue(misuratore.in_movimento())
        ancora_attivo = misuratore.avanza(2.0)
        self.assertEqual(misuratore.valore, 0.0)
        self.assertFalse(ancora_attivo)

    def test_senza_nuovi_campioni_il_livello_non_resta_acceso(self):
        misuratore = MisuratoreLivello(TESTO)
        self.addCleanup(misuratore.deleteLater)
        misuratore.imposta_rms(0.3)
        misuratore.avanza(0.1)
        self.assertGreater(misuratore.valore, 0.5)
        for _ in range(100):
            misuratore.avanza(0.02)
        self.assertEqual(misuratore.valore, 0.0)

    def test_i_canali_del_ponte_muovono_il_misuratore_giusto(self):
        self.ponte.livello_audio("loro", 0.2)
        self.barra.assesta()
        self.assertGreater(self.barra.misuratore_loro.valore, 0.5)
        self.assertEqual(self.barra.misuratore_mio.valore, 0.0)
        self.ponte.livello_audio("mio", 0.05)
        self.barra.assesta()
        self.assertAlmostEqual(self.barra.misuratore_mio.valore, scala_livello(0.05))
        self.ponte.livello_audio("canale_inesistente", 0.9)

    def test_l_orologio_gira_solo_finche_serve(self):
        orologio = self.barra._orologio_misuratori
        self.assertFalse(orologio.isActive(), "a riposo la barra non deve consumare CPU")
        self.assertLessEqual(1000 / orologio.interval(), 63, "al massimo 60 fotogrammi al secondo")
        self.ponte.livello_audio("loro", 0.3)
        self.assertTrue(orologio.isActive())
        QTest.qWait(120)
        self.assertGreater(self.barra.misuratore_loro.valore, 0.5)
        self.ponte.livello_audio("loro", 0.0)
        QTest.qWait(1200)
        self.assertEqual(self.barra.misuratore_loro.valore, 0.0)
        self.assertFalse(orologio.isActive())

    def test_spento_azzera_i_misuratori(self):
        self.ponte.livello_audio("loro", 0.3)
        self.ponte.livello_audio("mio", 0.3)
        self.barra.assesta()
        self.ponte.stato("spento")
        self.assertEqual(self.barra.misuratore_loro.valore, 0.0)
        self.assertEqual(self.barra.misuratore_mio.valore, 0.0)


class TestBarraPulsanteParla(ProvaBarra):
    def setUp(self):
        super().setUp()
        self.verso_il_motore, self.dalla_barra = [], []
        self.ponte.parla.connect(self.verso_il_motore.append)
        self.barra.parla_premuto.connect(self.dalla_barra.append)
        self.pulsante = self.barra.pulsante_parla

    def test_premi_e_tieni_premuto(self):
        self.assertFalse(self.pulsante.attivo())
        QTest.mousePress(self.pulsante, Qt.MouseButton.LeftButton)
        self.assertEqual(self.verso_il_motore, [True])
        self.assertEqual(self.dalla_barra, [True])
        self.assertTrue(self.pulsante.attivo())
        QTest.qWait(30)
        self.assertEqual(self.verso_il_motore, [True])
        QTest.mouseRelease(self.pulsante, Qt.MouseButton.LeftButton)
        self.assertEqual(self.verso_il_motore, [True, False])
        self.assertEqual(self.dalla_barra, [True, False])
        self.assertFalse(self.pulsante.attivo())

    def test_uscire_col_cursore_non_chiude_il_microfono(self):
        sinistro, nessuno = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
        centro = self.pulsante.mapToGlobal(self.pulsante.rect().center())
        _evento_mouse(self.pulsante, QMouseEvent.Type.MouseButtonPress, centro, sinistro, sinistro)
        _evento_mouse(self.pulsante, QMouseEvent.Type.MouseMove, centro + QPoint(200, 90), nessuno, sinistro)
        self.assertEqual(self.verso_il_motore, [True])
        self.assertEqual(self.barra.pos(), QPoint(20, 20), "tenere premuto il microfono non deve trascinare la barra")
        _evento_mouse(self.pulsante, QMouseEvent.Type.MouseButtonRelease, centro + QPoint(200, 90), sinistro, nessuno)
        self.assertEqual(self.verso_il_motore, [True, False])

    def test_a_motore_spento_il_microfono_sulla_barra_e_disattivato(self):
        QTest.mousePress(self.pulsante, Qt.MouseButton.LeftButton)
        self.ponte.stato("spento")
        self.assertEqual(self.verso_il_motore, [True, False], "spegnendo il motore il microfono va rilasciato")
        self.assertFalse(self.pulsante.isEnabled())
        self.assertFalse(self.pulsante.attivo())
        QTest.mouseRelease(self.pulsante, Qt.MouseButton.LeftButton)
        QTest.mousePress(self.pulsante, Qt.MouseButton.LeftButton)
        QTest.mouseRelease(self.pulsante, Qt.MouseButton.LeftButton)
        self.assertEqual(self.verso_il_motore, [True, False])
        self.ponte.stato("pronto")
        self.assertTrue(self.pulsante.isEnabled())
        self.ponte.stato("errore")
        self.assertTrue(self.pulsante.isEnabled(), "dopo un errore passeggero si deve poter riprovare")

    def test_il_tasto_destro_non_apre_il_microfono(self):
        QTest.mousePress(self.pulsante, Qt.MouseButton.RightButton)
        QTest.mouseRelease(self.pulsante, Qt.MouseButton.RightButton)
        self.assertEqual(self.verso_il_motore, [])

    def test_acceso_anche_quando_la_registrazione_parte_dal_tasto(self):
        self.ponte.stato("registrazione")
        self.assertTrue(self.pulsante.attivo())
        self.assertEqual(self.verso_il_motore, [], "la fase arriva dal motore: la barra non deve rimandargliela")
        self.ponte.stato("riconoscimento")
        self.assertFalse(self.pulsante.attivo())

    def test_nascondere_o_chiudere_la_barra_chiude_sempre_il_microfono(self):
        QTest.mousePress(self.pulsante, Qt.MouseButton.LeftButton)
        self.barra.hide()
        self.assertEqual(self.verso_il_motore, [True, False])
        self.barra.show()
        QTest.mousePress(self.pulsante, Qt.MouseButton.LeftButton)
        self.barra.close()
        self.assertEqual(self.verso_il_motore, [True, False, True, False])


def richiedi_caratteri(test: unittest.TestCase) -> None:
    """Le misure del testo hanno senso solo con caratteri veri (vedi vb/qt_senza_schermo.py)."""
    QApplication.instance() or QApplication([])
    if not qt_senza_schermo.caratteri_veri(QFontDatabase.families()):
        test.skipTest("Qt non trova caratteri: le misure del testo non sono affidabili in questo ambiente")


class TestBarraAltezza(ProvaBarra):
    LUNGO = ("Abbiamo isolato l'host compromesso, raccolto la memoria e avviato la scansione completa con l'EDR: "
             "i risultati arrivano entro stasera e domani mattina li rivediamo insieme al resto del team.")

    def test_l_altezza_segue_il_contenuto(self):
        richiedi_caratteri(self)
        self.assesta()
        a_riposo = self.barra.height()
        self.assertEqual(a_riposo, self.barra.sizeHint().height())
        self.ponte.sottotitolo_loro(self.LUNGO, self.LUNGO, True)
        self.assesta()
        con_testo_lungo = self.barra.height()
        self.assertGreater(con_testo_lungo, a_riposo + 30)
        self.assertEqual(con_testo_lungo, self.barra.sizeHint().height())
        self.assertEqual(self.barra.width(), 760)
        for riga in (self.barra.riga_loro, self.barra.riga_originale):
            self.assertGreaterEqual(riga.height(), riga.heightForWidth(riga.width()), "testo tagliato")
            self.assertLessEqual(riga.geometry().bottom(), self.barra.height())
        self.ponte.sottotitolo_loro("Breve.", "Short.", True)
        self.assesta()
        self.assertEqual(self.barra.height(), a_riposo)

    def test_caratteri_grandi_non_vengono_tagliati(self):
        self.barra.applica(replace(self.IMPOSTAZIONI, dimensione_testo=28))
        self.ponte.sottotitolo_loro(self.LUNGO, self.LUNGO, True)
        self.ponte.frase_mia(self.LUNGO, "")
        self.ponte.avviso_cifre(1, self.LUNGO, self.LUNGO)
        self.ponte.avviso(self.LUNGO)
        self.assesta()
        pannello = self.barra.pannello_trattenute
        for riga in (self.barra.riga_loro, self.barra.riga_originale, self.barra.riga_mia, pannello.riga_frase,
                     pannello.riga_motivo, self.barra.riga_avviso.testo):
            self.assertTrue(riga.isVisible())
            self.assertGreaterEqual(riga.height(), riga.heightForWidth(riga.width()), "testo tagliato")
        self.assertEqual(self.barra.height(), self.barra.sizeHint().height())
        ultimo = self.barra.riga_avviso
        self.assertLessEqual(ultimo.mapTo(self.barra, QPoint(0, ultimo.height())).y(), self.barra.height())

    def test_il_cambio_di_altezza_e_animato(self):
        self.assesta()
        a_riposo = self.barra.height()
        self.barra.durata_altezza_ms = 600
        self.ponte.sottotitolo_loro(self.LUNGO, self.LUNGO, True)
        self.app.processEvents()
        QTest.qWait(60)
        a_meta = self.barra.height()
        bersaglio = self.barra.sizeHint().height()
        self.assertGreater(a_meta, a_riposo)
        self.assertLess(a_meta, bersaglio)
        QTest.qWait(900)
        self.assertEqual(self.barra.height(), bersaglio)
        self.assertTrue(100 <= self.durata_altezza_predefinita <= 250, "nell'uso normale il cambio deve restare rapido")

    def test_in_alto_cresce_verso_il_basso_e_in_basso_verso_l_alto(self):
        schermo = self.barra.screen().availableGeometry()
        self.barra.move(20, 30)
        self.assesta()
        alto = self.barra.y()
        self.ponte.sottotitolo_loro(self.LUNGO, self.LUNGO, True)
        self.assesta()
        self.assertEqual(self.barra.y(), alto)

        self.ponte.sottotitolo_loro("Breve.", "Short.", True)
        self.assesta()
        self.barra.move(20, schermo.bottom() - self.barra.height() - 40)
        self.app.processEvents()
        fondo = self.barra.geometry().bottom()
        self.ponte.sottotitolo_loro(self.LUNGO, self.LUNGO, True)
        self.assesta()
        self.assertEqual(self.barra.geometry().bottom(), fondo)
        self.assertLessEqual(self.barra.geometry().bottom(), schermo.bottom())

    def test_vicino_alla_meta_dello_schermo_la_barra_non_scivola(self):
        schermo = self.barra.screen().availableGeometry()
        self.assesta()
        self.barra.move(20, schermo.center().y() - self.barra.height() // 2 - 3)
        self.app.processEvents()
        posata = self.barra.pos()
        for _ in range(4):
            self.ponte.sottotitolo_loro(self.LUNGO, self.LUNGO, True)
            self.assesta()
            self.ponte.sottotitolo_loro("Breve.", "Short.", True)
            self.assesta()
        self.assertEqual(self.barra.pos(), posata)

    def test_durante_l_animazione_il_contenuto_ha_gia_l_altezza_piena(self):
        self.assesta()
        self.barra.durata_altezza_ms = 600
        self.ponte.sottotitolo_loro(self.LUNGO, self.LUNGO, True)
        self.app.processEvents()
        QTest.qWait(40)
        riga = self.barra.riga_loro
        self.assertLess(self.barra.height(), self.barra.sizeHint().height())
        self.assertGreaterEqual(riga.height(), riga.heightForWidth(riga.width()),
                                "il testo viene schiacciato mentre la barra cresce")


# ---------------------------------------------------------------------------------------------- impostazioni


class ProvaFinestra(ProvaInterfaccia):
    def apri(self, imp: Impostazioni | None = None) -> FinestraImpostazioni:
        return self.chiudi_alla_fine(FinestraImpostazioni(imp or Impostazioni()))

    @staticmethod
    def json_salvato() -> str:
        return imp_mod.percorso_file().read_text(encoding="utf-8")


class TestRegoleImpostazioni(ProvaFinestra):
    def test_tabella_dei_motori_consentiti(self):
        self.assertEqual(motori_consentiti(True, False), ({"ollama"}, {"piper", "sistema"}))
        self.assertEqual(motori_consentiti(True, True), ({"ollama"}, {"piper", "sistema"}))
        cloud = {"ollama", "claude", "openai", "deepl", "google"}
        self.assertEqual(motori_consentiti(False, False), (cloud, {"piper", "sistema"}))
        self.assertEqual(motori_consentiti(False, True), (cloud, {"piper", "sistema", "clone_cloud"}))

    def test_di_default_solo_locale_e_niente_cloud(self):
        f = self.apri()
        self.assertTrue(f.solo_locale.isChecked())
        self.assertFalse(f.salva_trascrizioni.isChecked())
        self.assertTrue(f.motore_traduzione.abilitata("ollama"))
        self.assertFalse(f.motore_traduzione.abilitata("claude"))
        self.assertTrue(f.motore_voce.abilitata("piper") and f.motore_voce.abilitata("sistema"))
        self.assertFalse(f.motore_voce.abilitata("clone_cloud"))
        self.assertFalse(f.motore_voce.abilitata("clone_locale"))
        self.assertEqual(f.motore_traduzione.currentData(), "ollama")
        self.assertEqual(f.motore_voce.currentData(), "piper")
        for avviso in (f.avviso_cloud, f.avviso_cloud_voce, f.avviso_cloud_privacy):
            self.assertTrue(avviso.isHidden())

    def test_solo_locale_disattiva_il_cloud_e_ripiega_sulla_prima_voce_consentita(self):
        f = self.apri(Impostazioni(solo_locale=False, consenso_clonazione=True, motore_traduzione="claude",
                                   motore_voce="clone_cloud"))
        self.assertEqual(f.motore_traduzione.currentData(), "claude")
        self.assertEqual(f.motore_voce.currentData(), "clone_cloud")
        f.solo_locale.setChecked(True)
        self.assertFalse(f.motore_traduzione.abilitata("claude"))
        self.assertFalse(f.motore_voce.abilitata("clone_cloud"))
        self.assertEqual(f.motore_traduzione.currentData(), "ollama")
        self.assertEqual(f.motore_traduzione.currentIndex(), 0)
        self.assertEqual(f.motore_voce.currentData(), "piper")
        salvate = f.impostazioni_correnti()
        self.assertEqual((salvate.motore_traduzione, salvate.motore_voce, salvate.cloud_attivo), ("ollama", "piper", False))

    def test_spegnere_solo_locale_riabilita_claude_ma_non_cambia_la_scelta(self):
        f = self.apri()
        f.solo_locale.setChecked(False)
        self.assertTrue(f.motore_traduzione.abilitata("claude"))
        self.assertEqual(f.motore_traduzione.currentData(), "ollama")
        self.assertFalse(f.motore_voce.abilitata("clone_cloud"), "senza consenso il clone resta spento anche in cloud")
        self.assertTrue(f.motore_traduzione.scegli("claude"))
        self.assertEqual(f.impostazioni_correnti().motore_traduzione, "claude")

    def test_senza_consenso_i_cloni_sono_spenti_e_si_torna_a_piper(self):
        f = self.apri(Impostazioni(solo_locale=False, consenso_clonazione=True, motore_voce="clone_cloud"))
        self.assertTrue(f.motore_voce.abilitata("clone_cloud"))
        f.consenso_clonazione.setChecked(False)
        self.assertFalse(f.motore_voce.abilitata("clone_cloud"))
        self.assertFalse(f.motore_voce.abilitata("clone_locale"))
        self.assertEqual(f.motore_voce.currentData(), "piper")
        f.motore_voce.scegli("sistema")
        f.consenso_clonazione.setChecked(True)
        f.consenso_clonazione.setChecked(False)
        self.assertEqual(f.motore_voce.currentData(), "sistema", "una voce non clonata non va toccata")

    def test_il_clone_locale_e_sempre_spento_e_dichiarato_in_arrivo(self):
        for solo_locale in (True, False):
            for consenso in (True, False):
                f = self.apri(Impostazioni(solo_locale=solo_locale, consenso_clonazione=consenso,
                                           motore_voce="clone_locale"))
                self.assertFalse(f.motore_voce.abilitata("clone_locale"), (solo_locale, consenso))
                self.assertEqual(f.motore_voce.currentData(), "piper")
                self.assertIn("in arrivo", f.motore_voce.itemText(f.motore_voce.findData("clone_locale")))
                f.solo_locale.setChecked(not solo_locale)
                f.consenso_clonazione.setChecked(not consenso)
                self.assertFalse(f.motore_voce.abilitata("clone_locale"))

    def test_impostazioni_incoerenti_sul_disco_vengono_corrette_all_apertura(self):
        f = self.apri(Impostazioni(solo_locale=True, consenso_clonazione=False, motore_traduzione="claude",
                                   motore_voce="clone_cloud", maschera_dati_sensibili=False))
        salvate = f.impostazioni_correnti()
        self.assertEqual((salvate.motore_traduzione, salvate.motore_voce), ("ollama", "piper"))
        self.assertTrue(salvate.maschera_dati_sensibili)
        self.assertFalse(salvate.cloud_attivo)

    def test_avviso_ambra_quando_il_cloud_e_possibile(self):
        f = self.apri()
        f.solo_locale.setChecked(False)
        for avviso in (f.avviso_cloud, f.avviso_cloud_voce, f.avviso_cloud_privacy):
            self.assertFalse(avviso.isHidden())
            self.assertEqual(avviso.objectName(), "avviso")
            self.assertIn("il testo di ogni frase viene inviato al provider", avviso.text())
            self.assertIn("chiamate di lavoro", avviso.text())
            self.assertIn("approvazione dell'azienda", avviso.text())
        self.assertIn(f"QLabel#avviso {{ color: {AMBRA};", f.styleSheet())

        f.motore_traduzione.scegli("claude")
        self.assertIn("Anthropic", f.avviso_cloud.text())
        self.assertNotIn("ElevenLabs", f.avviso_cloud.text())
        self.assertNotIn("in chiaro", f.avviso_cloud.text())
        f.consenso_clonazione.setChecked(True)
        f.motore_voce.scegli("clone_cloud")
        self.assertIn("ai provider (Anthropic, ElevenLabs)", f.avviso_cloud_privacy.text())
        self.assertIn("approvazione dell'azienda", f.avviso_cloud_voce.text())
        # Il mascheramento protegge solo la traduzione: alla voce clonata il testo arriva com'è, e va detto.
        self.assertIn("ElevenLabs lo riceve in chiaro", f.avviso_cloud_voce.text())
        self.assertIn("in chiaro", f.aiuto_maschera.text())

        f.solo_locale.setChecked(True)
        for avviso in (f.avviso_cloud, f.avviso_cloud_voce, f.avviso_cloud_privacy):
            self.assertTrue(avviso.isHidden())

    def test_il_mascheramento_e_bloccato_e_attivo_in_solo_locale(self):
        f = self.apri(Impostazioni(solo_locale=False, maschera_dati_sensibili=False))
        self.assertTrue(f.maschera_dati_sensibili.isEnabled())
        self.assertFalse(f.maschera_dati_sensibili.isChecked(), "in cloud la scelta salvata va rispettata")
        f.solo_locale.setChecked(True)
        self.assertFalse(f.maschera_dati_sensibili.isEnabled())
        self.assertTrue(f.maschera_dati_sensibili.isChecked())
        self.assertTrue(f.impostazioni_correnti().maschera_dati_sensibili)
        f.solo_locale.setChecked(False)
        self.assertTrue(f.maschera_dati_sensibili.isEnabled())
        self.assertTrue(f.maschera_dati_sensibili.isChecked(), "riaprendo al cloud il mascheramento riparte acceso")
        f.maschera_dati_sensibili.setChecked(False)
        self.assertFalse(f.impostazioni_correnti().maschera_dati_sensibili)

    def test_testi_delle_caselle_della_privacy(self):
        f = self.apri()
        self.assertEqual(f.maschera_dati_sensibili.text(),
                         "Proteggi IP, hostname, utenti, email e hash dal cloud")
        self.assertEqual(f.verifica_cifre.text(), "Blocca le frasi in cui numeri, date o orari non coincidono")
        self.assertEqual(f.consenso_clonazione.text(), "Il campione è la mia voce (o ho il consenso scritto della persona)")
        self.assertTrue(f.verifica_cifre.isChecked())
        self.assertEqual([f.tab.tabText(i) for i in range(f.tab.count())],
                         ["Audio", "Lingue", "Motori", "Voce", "Privacy", "Aspetto", "Interprete", "Resoconti"])

    def test_la_casella_si_spunta_anche_cliccando_sul_testo(self):
        f = self.apri()
        f.tab.setCurrentIndex(7)
        f.show()
        self.app.processEvents()
        casella = f.salva_trascrizioni
        QTest.mouseClick(casella, Qt.MouseButton.LeftButton, pos=QPoint(casella.width() - 6, casella.height() // 2))
        self.assertTrue(casella.isChecked())
        QTest.mouseClick(casella, Qt.MouseButton.LeftButton, pos=QPoint(8, casella.height() // 2))
        self.assertFalse(casella.isChecked())

    def test_le_voci_dell_elenco_a_discesa_non_si_sovrappongono(self):
        f = self.apri(Impostazioni(solo_locale=False))
        f.tab.setCurrentIndex(3)
        f.show()
        self.app.processEvents()
        tendina = f.motore_voce
        tendina.showPopup()
        self.addCleanup(tendina.hidePopup)
        self.app.processEvents()
        righe = [tendina.view().visualRect(tendina.model().index(i, 0)) for i in range(tendina.count())]
        self.assertEqual(len(righe), 4)
        for sopra, sotto in zip(righe, righe[1:]):
            self.assertGreater(sotto.top(), sopra.bottom(), "le voci dell'elenco si sovrappongono")
        self.assertGreaterEqual(righe[0].height(), 28)
        self.assertIn("QComboBoxPrivateContainer", tendina.view().window().styleSheet())

    def test_la_rotellina_non_cambia_la_scelta_di_una_tendina(self):
        from PySide6.QtGui import QWheelEvent

        f = self.apri(Impostazioni(solo_locale=False))
        f.tab.setCurrentIndex(2)
        f.show()
        self.app.processEvents()
        tendina = f.motore_traduzione
        centro = QPointF(tendina.rect().center())
        giro = QWheelEvent(centro, QPointF(tendina.mapToGlobal(tendina.rect().center())), QPoint(0, -120),
                           QPoint(0, -120), Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                           Qt.ScrollPhase.NoScrollPhase, False)
        QApplication.sendEvent(tendina, giro)
        self.assertEqual(tendina.currentData(), "ollama", "un giro di rotellina ha attivato il motore cloud")

    def test_posizione_del_server_ollama(self):
        for indirizzo in ("http://127.0.0.1:11434", "http://localhost:11434", "127.0.0.1:11434", "http://[::1]:11434",
                          "HTTP://LOCALHOST", "http://127.8.9.10"):
            self.assertEqual(posizione_ollama(indirizzo), "questo_pc", indirizzo)
        for indirizzo in ("http://192.168.1.20:11434", "http://10.0.0.5:11434", "172.16.4.4:11434"):
            self.assertEqual(posizione_ollama(indirizzo), "rete_locale", indirizzo)
        for indirizzo in ("http://8.8.8.8:11434", "https://ollama.example.com", "http://127.0.0.1.evil.example:11434",
                          "http://localhost.evil.example", "http://169.254.10.10:11434", "", "http://[zz", "ollama"):
            self.assertEqual(posizione_ollama(indirizzo), "esterno", indirizzo)

    def test_avviso_se_ollama_non_e_su_questo_pc(self):
        f = self.apri()
        self.assertTrue(f.avviso_ollama.isHidden())
        f.indirizzo_ollama.setText("http://192.168.1.20:11434")
        self.assertFalse(f.avviso_ollama.isHidden())
        self.assertIn("esce da questo PC", f.avviso_ollama.text())
        f.solo_locale.setChecked(False)
        self.assertTrue(f.avviso_ollama.isHidden(), "fuori da solo locale un Ollama in rete locale è una scelta lecita")
        f.indirizzo_ollama.setText("https://ollama.example.com")
        self.assertFalse(f.avviso_ollama.isHidden())
        self.assertIn("non è ammesso", f.avviso_ollama.text())
        f.indirizzo_ollama.setText("http://localhost:11434")
        self.assertTrue(f.avviso_ollama.isHidden())
        f.indirizzo_ollama.setText("  ")
        self.assertTrue(f.avviso_ollama.isHidden(), "il campo vuoto torna al predefinito: niente avviso")

    def test_avviso_se_le_due_lingue_coincidono(self):
        f = self.apri()
        self.assertTrue(f.avviso_lingue.isHidden())
        f.lingua_interlocutore.scegli("it")
        self.assertFalse(f.avviso_lingue.isHidden())
        f.mia_lingua.scegli("en")
        self.assertTrue(f.avviso_lingue.isHidden())

    def test_nessuna_riga_resta_schiacciata_quando_compaiono_gli_avvisi(self):
        f = self.apri()
        f.show()
        self.app.processEvents()
        altezza_iniziale = f.height()
        f.solo_locale.setChecked(False)
        f.consenso_clonazione.setChecked(True)
        f.motore_traduzione.scegli("claude")
        f.motore_voce.scegli("clone_cloud")
        f.indirizzo_ollama.setText("https://ollama.example.com")
        f.microfono_virtuale.addItem("Altro dispositivo", "Altro dispositivo")
        f.microfono_virtuale.scegli("Altro dispositivo")
        with mock.patch("vb.finestra_impostazioni.combinazione_registrabile", return_value=False):
            f.tasto_parla.setKeySequence(QKeySequence("F7"))
        avvisi = (f.avviso_cloud, f.avviso_cloud_voce, f.avviso_cloud_privacy, f.avviso_ollama, f.avviso_cavo,
                  f.avviso_tasto)
        self.assertFalse([avviso.text()[:30] for avviso in avvisi if avviso.isHidden()], "avvisi che dovevano comparire")
        for indice in range(f.tab.count()):
            f.tab.setCurrentIndex(indice)
            self.app.processEvents()
            self.app.processEvents()
            pagina = f.pagina(indice)
            for etichetta in pagina.findChildren(QLabel):
                if etichetta.isVisible() and etichetta.wordWrap():
                    self.assertGreaterEqual(etichetta.height(), etichetta.heightForWidth(etichetta.width()),
                                            f"{f.tab.tabText(indice)}: «{etichetta.text()[:40]}» è tagliata")
            for figlio in pagina.findChildren(QLineEdit):
                if figlio.isVisible() and not isinstance(figlio.parentWidget(), QComboBox):  # quello di una tendina scrivibile la riempie già
                    self.assertGreaterEqual(figlio.height(), 30, f"{f.tab.tabText(indice)}: campo schiacciato")
        self.assertGreater(f.height(), altezza_iniziale)


class TestModelliOllama(ProvaFinestra):
    def attendi_esito(self, f):
        fine = time.monotonic() + 3
        while not f.pulsante_aggiorna_modelli.isEnabled() and time.monotonic() < fine:
            self.app.processEvents()

    def test_tendina_con_i_modelli_installati(self):
        f = self.apri(Impostazioni(modello_ollama="qwen3:1.7b"))
        with mock.patch("vb.finestra_impostazioni.modelli_ollama", return_value=["gemma3:4b", "qwen3:1.7b", "qwen3:8b"]) as chiedi:
            f.cerca_modelli()
            self.attendi_esito(f)
        chiedi.assert_called_once_with("http://127.0.0.1:11434")
        self.assertEqual(f.modello_ollama.nomi(), ["gemma3:4b", "qwen3:1.7b", "qwen3:8b"])
        # In fondo, segnati «da scaricare», i modelli che Call Bridge Translator sa scaricare e mancano (qwen3:8b c'è già).
        tutti = [f.modello_ollama.itemText(i) for i in range(f.modello_ollama.count())]
        self.assertEqual(tutti[:3], ["gemma3:4b", "qwen3:1.7b", "qwen3:8b"])
        self.assertIn("qwen3:14b", tutti[3:])
        self.assertNotIn("qwen3:8b", tutti[3:])
        self.assertTrue(all(f.modello_ollama.da_scaricare(i) for i in range(3, len(tutti))))
        self.assertEqual(f.modello_ollama.text(), "qwen3:1.7b", "la scelta salvata resta")
        self.assertTrue(f.stato_modelli.isHidden())
        f.modello_ollama.setCurrentIndex(0)
        self.assertEqual(f.impostazioni_correnti().modello_ollama, "gemma3:4b")

    def test_ollama_spento_si_scrive_a_mano(self):
        f = self.apri()
        with mock.patch("vb.finestra_impostazioni.modelli_ollama", side_effect=ConnectionRefusedError()):
            f.cerca_modelli()
            self.attendi_esito(f)
        self.assertFalse(f.stato_modelli.isHidden())
        self.assertIn("non risponde", f.stato_modelli.text())
        self.assertEqual(f.stato_modelli.objectName(), "avviso")
        self.assertTrue(f.pulsante_aggiorna_modelli.isEnabled(), "si deve poter riprovare")
        f.modello_ollama.setText("mistral:7b")
        self.assertEqual(f.impostazioni_correnti().modello_ollama, "mistral:7b")

    def test_modello_salvato_non_installato(self):
        f = self.apri(Impostazioni(modello_ollama="qwen3:8b"))
        with mock.patch("vb.finestra_impostazioni.modelli_ollama", return_value=["qwen3:1.7b"]):
            f.cerca_modelli()
            self.attendi_esito(f)
        self.assertIn("«qwen3:8b» non è installato", f.stato_modelli.text())

    def test_nessun_modello_installato(self):
        f = self.apri()
        with mock.patch("vb.finestra_impostazioni.modelli_ollama", return_value=[]):
            f.cerca_modelli()
            self.attendi_esito(f)
        self.assertIn("ollama pull", f.stato_modelli.text())

    def test_indirizzo_esterno_non_viene_interrogato(self):
        f = self.apri()
        f.indirizzo_ollama.setText("https://ollama.example.com")
        with mock.patch("vb.finestra_impostazioni.modelli_ollama") as chiedi:
            f.cerca_modelli()
            self.app.processEvents()
        chiedi.assert_not_called()
        self.assertIn("non ammesso", f.stato_modelli.text())

    def test_risposta_vecchia_ignorata(self):
        f = self.apri()
        f._ricerca_modelli = 5
        f._modelli_trovati(4, ["vecchio:1b"], "")
        self.assertEqual(f.modello_ollama.findText("vecchio:1b"), -1)

    def cerca(self, f, **finta):
        with mock.patch("vb.finestra_impostazioni.modelli_ollama", **finta) as chiedi:
            f.cerca_modelli()
            self.attendi_esito(f)
        return chiedi

    def test_dimensione_accanto_al_nome_ma_non_nel_valore(self):
        from vb.finestra_impostazioni import TendinaModelli, dimensione_leggibile
        from vb.traduzione_motori import ModelloOllama
        f = self.apri(Impostazioni(modello_ollama="qwen3:8b"))
        self.cerca(f, return_value=[ModelloOllama("gemma3:4b", 3_338_801_804, "4.3B"), ModelloOllama("qwen3:8b", 5_225_388_164, "8.2B")])
        self.assertEqual(f.modello_ollama.currentIndex(), 1, "aprendo l'elenco è evidenziato il modello in uso")
        self.assertEqual(f.modello_ollama.itemData(1, TendinaModelli.RUOLO_DIMENSIONE), "5,2 GB")
        self.assertIn("8.2B", f.modello_ollama.itemData(1, Qt.ItemDataRole.ToolTipRole))
        self.assertEqual(f.modello_ollama.itemText(1), "qwen3:8b")
        self.assertEqual(f.impostazioni_correnti().modello_ollama, "qwen3:8b")
        self.assertEqual((dimensione_leggibile(0), dimensione_leggibile(815_000_000)), ("", "815 MB"))

    def test_avviso_sparisce_scegliendo_un_modello_installato(self):
        f = self.apri(Impostazioni(modello_ollama="qwen3:8b"))
        self.cerca(f, return_value=["gemma3:4b", "qwen3:1.7b"])
        self.assertIn("non è installato", f.stato_modelli.text())
        self.assertEqual(f.modello_ollama.text(), "qwen3:8b", "il nome salvato non viene cambiato di nascosto")
        f.modello_ollama.setCurrentIndex(1)
        self.assertTrue(f.stato_modelli.isHidden())
        f.modello_ollama.setText("mistral:7b")
        self.assertIn("«mistral:7b» non è installato", f.stato_modelli.text())
        self.assertIn("Altri modelli", f.stato_modelli.text())

    def test_senza_etichetta_vale_latest(self):
        f = self.apri(Impostazioni(modello_ollama="Qwen3"))
        self.cerca(f, return_value=["gemma3:4b", "qwen3:latest"])
        self.assertTrue(f.stato_modelli.isHidden(), f.stato_modelli.text())
        self.assertEqual(f.modello_ollama.text(), "Qwen3")

    def test_elenco_vecchio_tolto_se_il_server_non_risponde(self):
        f = self.apri(Impostazioni(modello_ollama="qwen3:8b"))
        self.cerca(f, return_value=["gemma3:4b", "qwen3:8b"])
        f.indirizzo_ollama.setText("http://192.168.1.20:11434")
        self.cerca(f, side_effect=TimeoutError())
        self.assertEqual(f.modello_ollama.count(), 0, "quei modelli erano di un altro server")
        self.assertEqual(f.modello_ollama.text(), "qwen3:8b")
        self.assertIn("192.168.1.20", f.stato_modelli.text())

    def test_indirizzo_esterno_durante_una_ricerca_non_blocca_aggiorna(self):
        import threading
        f = self.apri()
        via = threading.Event()
        self.addCleanup(via.set)
        with mock.patch("vb.finestra_impostazioni.modelli_ollama", side_effect=lambda *a: via.wait(3) and ["lento:1b"]):
            f.cerca_modelli()
            self.assertFalse(f.pulsante_aggiorna_modelli.isEnabled())
            self.assertEqual(f.pulsante_aggiorna_modelli.text(), "Cerco…")
            f.indirizzo_ollama.setText("https://ollama.example.com")
            f.indirizzo_ollama.editingFinished.emit()
            self.assertTrue(f.pulsante_aggiorna_modelli.isEnabled())
            self.assertEqual(f.pulsante_aggiorna_modelli.text(), "Aggiorna")
            via.set()
            fine = time.monotonic() + 0.3
            while time.monotonic() < fine:
                self.app.processEvents()
        self.assertEqual(f.modello_ollama.findText("lento:1b"), -1, "la risposta arrivata dopo è vecchia")
        self.assertIn("non ammesso", f.stato_modelli.text())

    def test_uscire_dal_campo_indirizzo_non_ripete_la_ricerca(self):
        f = self.apri()
        self.cerca(f, return_value=["qwen3:8b"])
        with mock.patch("vb.finestra_impostazioni.modelli_ollama", return_value=["qwen3:8b"]) as chiedi:
            f.indirizzo_ollama.editingFinished.emit()
            self.app.processEvents()
            chiedi.assert_not_called()
            f.indirizzo_ollama.setText("http://localhost:11434")
            f.indirizzo_ollama.editingFinished.emit()
            self.attendi_esito(f)
            chiedi.assert_called_once_with("http://localhost:11434")

    def test_messaggi_distinti_per_guardia_e_per_server_sbagliato(self):
        import urllib.error
        from vb.guardia_rete import ConnessioneBloccata
        f = self.apri()
        f.indirizzo_ollama.setText("http://192.168.1.20:11434")
        self.cerca(f, side_effect=urllib.error.URLError(ConnessioneBloccata("bloccata")))
        self.assertIn("protezione di rete", f.stato_modelli.text())
        self.cerca(f, side_effect=ValueError("non è JSON"))
        self.assertIn("non sembra Ollama", f.stato_modelli.text())
        self.cerca(f, side_effect=urllib.error.HTTPError("http://x", 404, "Not Found", None, None))
        self.assertIn("non sembra Ollama", f.stato_modelli.text())
        self.cerca(f, side_effect=urllib.error.URLError(ConnectionRefusedError()))
        self.assertIn("non risponde", f.stato_modelli.text())

    def test_scrivere_a_mano_non_completa_da_solo_e_invio_non_salva(self):
        from PySide6.QtTest import QTest
        f = self.apri(Impostazioni(modello_ollama=""))
        salvataggi = []
        f.salvate.connect(salvataggi.append)
        self.cerca(f, return_value=["qwen3:1.7b", "qwen3:8b"])
        f.show()
        f.tab.setCurrentIndex(2)
        f.modello_ollama.setFocus()
        QTest.keyClicks(f.modello_ollama.lineEdit(), "qwen3")
        self.assertEqual(f.modello_ollama.text(), "qwen3", "niente completamento in riga")
        self.assertTrue(f.stato_modelli.isHidden(), "l'avviso non lampeggia a ogni tasto")
        f.modello_ollama.completer().popup().hide()
        QTest.keyClick(f.modello_ollama, Qt.Key.Key_Return)
        self.assertEqual(salvataggi, [], "Invio nel campo conferma il nome, non preme Salva")
        self.assertTrue(f.isVisible())
        self.assertIn("«qwen3» non è installato", f.stato_modelli.text())
        QTest.keyClicks(f.modello_ollama.lineEdit(), ":8b")
        self.assertTrue(f.stato_modelli.isHidden(), "appena il nome è giusto l'avviso va via")


class TestAudioETasto(ProvaFinestra):
    def test_senza_dispositivi_si_usano_i_segnaposto(self):
        with mock.patch.dict(sys.modules, {"PySide6.QtMultimedia": None}):
            ingressi, uscite = dispositivi_audio()
        self.assertEqual(ingressi, ["Microfono di prova"])
        self.assertEqual(uscite, ["Altoparlanti di prova", CAVO_VIRTUALE])

    def test_con_i_dispositivi_veri_si_leggono_da_qmediadevices(self):
        finto = mock.MagicMock()
        finto.QMediaDevices.audioInputs.return_value = [mock.Mock(description=lambda: "Microfono USB")]
        finto.QMediaDevices.audioOutputs.return_value = [mock.Mock(description=lambda: "Cuffie"),
                                                         mock.Mock(description=lambda: CAVO_VIRTUALE)]
        with mock.patch.dict(os.environ), mock.patch.dict(sys.modules, {"PySide6.QtMultimedia": finto}):
            del os.environ["VB_SENZA_DISPOSITIVI"]
            self.assertEqual(dispositivi_audio(), (["Microfono USB"], ["Cuffie", CAVO_VIRTUALE]))
        with mock.patch.dict(os.environ), mock.patch.dict(sys.modules, {"PySide6.QtMultimedia": None}):
            del os.environ["VB_SENZA_DISPOSITIVI"]
            self.assertEqual(dispositivi_audio(), ([], []), "senza QtMultimedia restano i predefiniti, non un crash")

    def test_scheda_audio_di_default(self):
        f = self.apri()
        self.assertEqual(f.microfono.currentData(), "")
        self.assertEqual(f.microfono.currentText(), "Predefinito di sistema")
        self.assertEqual(f.uscita_chiamata.currentData(), "")
        self.assertEqual(f.microfono_virtuale.currentData(), CAVO_VIRTUALE)
        self.assertTrue(f.avviso_cavo.isHidden())
        self.assertEqual(f.tasto_parla.keySequence().toString(), "Ctrl+Space")
        self.assertTrue(f.avviso_tasto.isHidden())

    def test_un_dispositivo_scollegato_resta_scelto_e_segnalato(self):
        f = self.apri(Impostazioni(microfono="Jabra Evolve", microfono_virtuale="Cavo sparito"))
        self.assertEqual(f.microfono.currentData(), "Jabra Evolve")
        self.assertEqual(f.microfono.currentText(), "Jabra Evolve (non collegato)")
        self.assertEqual(f.microfono_virtuale.currentData(), "Cavo sparito")
        self.assertFalse(f.avviso_cavo.isHidden())
        self.assertIn("VB-CABLE", f.avviso_cavo.text())
        self.assertEqual(f.impostazioni_correnti().microfono, "Jabra Evolve")
        f.microfono_virtuale.scegli(CAVO_VIRTUALE)
        self.assertTrue(f.avviso_cavo.isHidden())

    def test_il_microfono_virtuale_non_puo_essere_l_uscita_della_chiamata(self):
        f = self.apri()
        f.uscita_chiamata.scegli(CAVO_VIRTUALE)
        self.assertFalse(f.avviso_cavo.isHidden())
        self.assertIn("eco", f.avviso_cavo.text())
        f.uscita_chiamata.scegli("Altoparlanti di prova")
        self.assertTrue(f.avviso_cavo.isHidden())

    def test_modalita_tasto_sotto_il_tasto_per_parlare(self):
        f = self.apri()
        tendina = f.modalita_tasto
        self.assertEqual([tendina.itemData(i) for i in range(tendina.count())], list(imp_mod.MODALITA_TASTO))
        self.assertEqual([tendina.itemText(i) for i in range(tendina.count())], list(imp_mod.MODALITA_TASTO.values()))
        self.assertEqual(tendina.currentData(), "tieni")
        pagina = f.pagina(0)
        griglia = pagina.layout()
        etichette = {e.text(): e for e in pagina.findChildren(QLabel)}
        riga_tasto = griglia.getItemPosition(griglia.indexOf(f.tasto_parla))[0]
        riga_modalita = griglia.getItemPosition(griglia.indexOf(tendina))[0]
        self.assertGreater(riga_modalita, riga_tasto)
        self.assertEqual(griglia.getItemPosition(griglia.indexOf(etichette["Modalità tasto"]))[0], riga_modalita)
        nota = etichette["Il tasto è registrato con l'API ufficiale di Windows: Call Bridge Translator non vede mai gli altri tasti."]
        self.assertEqual(nota.objectName(), "aiuto")
        self.assertGreater(griglia.getItemPosition(griglia.indexOf(nota))[0], riga_modalita)
        tra_i_due = [griglia.itemAtPosition(r, 1).widget() for r in range(riga_tasto + 1, riga_modalita)
                     if griglia.itemAtPosition(r, 1)]
        self.assertEqual(tra_i_due, [f.avviso_tasto],
                         "tra tasto e modalità c'è solo l'avviso sul tasto, di norma nascosto")

    def test_modalita_tasto_viene_salvata(self):
        f = self.apri(Impostazioni(modalita_tasto="alterna"))
        self.assertEqual(f.modalita_tasto.currentData(), "alterna")
        f.modalita_tasto.scegli("tieni")
        self.assertEqual(f.impostazioni_correnti().modalita_tasto, "tieni")
        f.modalita_tasto.scegli("alterna")
        f._salva()
        self.assertEqual(imp_mod.carica().modalita_tasto, "alterna")
        self.assertEqual(json.loads(self.json_salvato())["modalita_tasto"], "alterna")

    def test_la_combinazione_la_giudica_il_modulo_del_tasto(self):
        self.assertTrue(combinazione_registrabile(Impostazioni().tasto_parla), "il tasto predefinito deve essere valido")
        self.assertTrue(combinazione_registrabile("F8"))
        modulo = "vb.tasto_windows_registerhotkey"
        with mock.patch(f"{modulo}.combinazione_windows", side_effect=ValueError("tasto non supportato")) as giudice:
            self.assertFalse(combinazione_registrabile("Ctrl+Qualcosa"))
        giudice.assert_called_once_with("Ctrl+Qualcosa")
        with mock.patch(f"{modulo}.combinazione_windows", return_value=(2, 0x20)):
            self.assertTrue(combinazione_registrabile("Ctrl+Space"))
        with mock.patch.dict(sys.modules, {modulo: None}):
            self.assertTrue(combinazione_registrabile("Ctrl+Qualcosa"), "senza quel modulo la finestra non deve bloccarsi")

    def test_avviso_per_un_tasto_non_supportato(self):
        f = self.apri()
        self.assertTrue(f.avviso_tasto.isHidden())
        with mock.patch("vb.finestra_impostazioni.combinazione_registrabile", side_effect=lambda tasti: tasti != "F7"):
            f.tasto_parla.setKeySequence(QKeySequence("F7"))
            self.assertFalse(f.avviso_tasto.isHidden())
            self.assertEqual(f.avviso_tasto.objectName(), "avviso")
            f.tasto_parla.setKeySequence(QKeySequence("F9"))
            self.assertTrue(f.avviso_tasto.isHidden())
        self.assertEqual(f.impostazioni_correnti().tasto_parla, "F9")
        f.tasto_parla.clear()
        self.assertEqual(f.impostazioni_correnti().tasto_parla, "Ctrl+Space", "senza tasto si torna al predefinito")
        self.assertTrue(f.avviso_tasto.isHidden())


class TestFinestraAccantoAllaBarra(ProvaInterfaccia):
    def _apri_dalla_barra(self, y_barra: int) -> tuple[BarraSottotitoli, FinestraImpostazioni]:
        barra = self.chiudi_alla_fine(BarraSottotitoli(Impostazioni(), PonteEventi()))
        barra.move(20, y_barra)
        barra.show()
        self.app.processEvents()
        finestra = self.chiudi_alla_fine(FinestraImpostazioni(barra.impostazioni, barra))
        finestra.resize(finestra.width(), 420)
        finestra.show()
        self.app.processEvents()
        return barra, finestra

    def test_si_apre_sopra_la_barra_quando_la_barra_e_in_basso(self):
        schermo = QApplication.primaryScreen().availableGeometry()
        barra, finestra = self._apri_dalla_barra(schermo.bottom() - 160)
        self.assertFalse(finestra.frameGeometry().intersects(barra.frameGeometry()), "la finestra copre la barra")
        self.assertLess(finestra.frameGeometry().bottom(), barra.frameGeometry().top())
        self.assertTrue(schermo.contains(finestra.frameGeometry()))

    def test_la_barra_che_cresce_non_copre_il_salva(self):
        """Prova 1.11.97: le schede delle frasi trattenute allungavano la barra sopra il pulsante Salva."""
        schermo = QApplication.primaryScreen().availableGeometry()
        barra, finestra = self._apri_dalla_barra(schermo.bottom() - 160)
        geo = barra.geometry()
        barra.setGeometry(geo.x(), geo.y() - 120, geo.width(), geo.height() + 120)   # cresce verso l'alto
        QApplication.processEvents()
        self.assertFalse(finestra.frameGeometry().intersects(barra.frameGeometry()), "la barra copre la finestra")

    def test_si_apre_sotto_la_barra_quando_sopra_non_c_e_posto(self):
        schermo = QApplication.primaryScreen().availableGeometry()
        barra, finestra = self._apri_dalla_barra(schermo.top() + 30)
        self.assertFalse(finestra.frameGeometry().intersects(barra.frameGeometry()), "la finestra copre la barra")
        self.assertGreater(finestra.frameGeometry().top(), barra.frameGeometry().bottom())
        self.assertTrue(schermo.contains(finestra.frameGeometry()))

    def test_schermo_piccolo_la_finestra_si_accorcia_e_non_copre_la_barra(self):
        # Barra a metà schermo: né sopra né sotto c'è posto per la finestra intera (come su un 1366x768).
        schermo = QApplication.primaryScreen().availableGeometry()
        barra, finestra = self._apri_dalla_barra(schermo.top() + schermo.height() // 2 - 60)
        self.assertFalse(finestra.frameGeometry().intersects(barra.frameGeometry()), "la finestra copre la barra")
        self.assertTrue(schermo.contains(finestra.frameGeometry()), "Salva/Annulla fuori dallo schermo")
        self.assertLess(finestra.height(), finestra.sizeHint().height(), "doveva accorciarsi")
        indice = max(range(finestra.tab.count()), key=lambda i: finestra.pagina(i).sizeHint().height())
        finestra.tab.setCurrentIndex(indice)
        self.app.processEvents()
        self.assertGreater(finestra.tab.widget(indice).verticalScrollBar().maximum(), 0, "la scheda deve scorrere")

    def test_schermo_grande_nessuna_scheda_scorre(self):
        richiedi_caratteri(self)  # senza caratteri veri le schede sono più alte di quanto saranno davvero
        barra, finestra = self._apri_dalla_barra(QApplication.primaryScreen().availableGeometry().bottom() - 160)
        for i in range(finestra.tab.count()):
            finestra.tab.setCurrentIndex(i)
            self.app.processEvents()
            self.assertEqual(finestra.tab.widget(i).verticalScrollBar().maximum(), 0, finestra.tab.tabText(i))
            self.assertEqual(finestra.pagina(i).width(), finestra.tab.widget(i).viewport().width(),
                             "campi tagliati a destra")

    def test_chiudere_la_barra_chiude_anche_le_impostazioni_aperte(self):
        barra, finestra = self._apri_dalla_barra(40)
        barra.close()
        self.app.processEvents()
        self.assertFalse(finestra.isVisible(), "chiusa la barra, le impostazioni non devono restare orfane")


class TestSchedaInterprete(ProvaFinestra):
    CAVO_A, CAVO_A_REC = "Hi-Fi Cable Input (VB-Audio Hi-Fi Cable)", "Hi-Fi Cable Output (VB-Audio Hi-Fi Cable)"
    CAVO_REC = "CABLE Output (VB-Audio Virtual Cable)"

    def apri_con(self, imp: Impostazioni, secondo_cavo: bool = True) -> FinestraImpostazioni:
        ingressi = ["Microfono (Jabra)", self.CAVO_REC] + ([self.CAVO_A_REC] if secondo_cavo else [])
        uscite = ["Cuffie (Jabra)", CAVO_VIRTUALE] + ([self.CAVO_A] if secondo_cavo else [])
        with mock.patch("vb.finestra_impostazioni.dispositivi_audio", return_value=(ingressi, uscite)):
            return self.apri(imp)

    def test_di_default_spenta_e_senza_avvisi(self):
        f = self.apri()
        self.assertFalse(f.modalita_interprete.isChecked())
        self.assertEqual(f.cattura_loro.currentData(), self.CAVO_A_REC)
        self.assertEqual(f.uscita_cuffie.currentData(), "")
        self.assertEqual(f.uscita_cuffie.currentText(), "Predefinito di sistema")
        self.assertEqual(f.volume_originale.value(), 20)
        self.assertTrue(f.avviso_interprete.isHidden(), "senza il secondo cavo, a modalità spenta, nessun allarme")
        for campo in (f.cattura_loro, f.uscita_cuffie, f.volume_originale):
            self.assertFalse(campo.isEnabled(), "a modalità spenta i campi non servono")
        imp = f.impostazioni_correnti()
        self.assertEqual((imp.modalita_interprete, imp.cattura_loro, imp.uscita_cuffie, imp.volume_originale),
                         (False, self.CAVO_A_REC, "", 20))

    def test_accendendola_i_campi_si_attivano(self):
        f = self.apri_con(Impostazioni())
        f.modalita_interprete.setChecked(True)
        for campo in (f.cattura_loro, f.uscita_cuffie, f.volume_originale):
            self.assertTrue(campo.isEnabled())
        self.assertTrue(f.avviso_interprete.isHidden(), "col secondo cavo e le cuffie predefinite è tutto a posto")
        f.uscita_cuffie.scegli("Cuffie (Jabra)")
        f.volume_originale.setValue(0)
        self.assertTrue(f.avviso_interprete.isHidden())
        imp = f.impostazioni_correnti()
        self.assertEqual((imp.modalita_interprete, imp.cattura_loro, imp.uscita_cuffie, imp.volume_originale),
                         (True, self.CAVO_A_REC, "Cuffie (Jabra)", 0))

    def test_secondo_cavo_assente(self):
        f = self.apri_con(Impostazioni(modalita_interprete=True), secondo_cavo=False)
        self.assertEqual(f.cattura_loro.currentText(), f"{self.CAVO_A_REC} (non trovato)")
        self.assertFalse(f.avviso_interprete.isHidden())
        for pezzo in ("Hi-Fi Cable", "gratuito", "VB-Audio Hi-Fi Cable", "altoparlante"):
            self.assertIn(pezzo, f.avviso_interprete.text())
        f.modalita_interprete.setChecked(False)
        self.assertTrue(f.avviso_interprete.isHidden(), "spenta la modalità l'avviso non serve più")
        self.assertEqual(f.impostazioni_correnti().cattura_loro, self.CAVO_A_REC,
                         "il dispositivo assente resta salvato")

    def test_cattura_dallo_stesso_cavo_del_microfono_virtuale(self):
        f = self.apri_con(Impostazioni(modalita_interprete=True))
        self.assertTrue(f.avviso_interprete.isHidden())
        f.cattura_loro.scegli(self.CAVO_REC)
        self.assertFalse(f.avviso_interprete.isHidden())
        self.assertIn("eco", f.avviso_interprete.text())
        f.microfono_virtuale.scegli(self.CAVO_A)   # ora il microfono virtuale è l'altro cavo: non è più lo stesso
        self.assertTrue(f.avviso_interprete.isHidden())
        f.cattura_loro.scegli(self.CAVO_A_REC)
        self.assertIn("eco", f.avviso_interprete.text())

    def test_cuffie_su_un_cavo_virtuale(self):
        f = self.apri_con(Impostazioni(modalita_interprete=True))
        f.uscita_cuffie.scegli(CAVO_VIRTUALE)
        self.assertFalse(f.avviso_interprete.isHidden())
        self.assertIn("finirebbe nella call", f.avviso_interprete.text())
        f.uscita_cuffie.scegli(self.CAVO_A)
        self.assertIn("eco", f.avviso_interprete.text())
        f.uscita_cuffie.scegli("Cuffie (Jabra)")
        self.assertTrue(f.avviso_interprete.isHidden())

    def test_l_avviso_non_resta_tagliato(self):
        f = self.apri_con(Impostazioni(modalita_interprete=True, cattura_loro=self.CAVO_REC,
                                       uscita_cuffie=self.CAVO_A))
        f.show()
        f.tab.setCurrentIndex(next(i for i in range(f.tab.count()) if f.tab.tabText(i) == "Interprete"))
        self.app.processEvents()
        self.app.processEvents()
        self.assertEqual(f.tab.tabText(f.tab.currentIndex()), "Interprete")
        avviso = f.avviso_interprete
        self.assertEqual(avviso.text().count("\n"), 1, "due problemi, due righe")
        self.assertGreaterEqual(avviso.height(), avviso.heightForWidth(avviso.width()))

    def test_volume_fuori_scala_sul_disco_viene_corretto(self):
        imp_mod.salva(Impostazioni(volume_originale=250))
        self.assertEqual(imp_mod.carica().volume_originale, 100)
        imp_mod.percorso_file().write_text('{"volume_originale": "tanto", "modalita_interprete": true}', encoding="utf-8")
        caricate = imp_mod.carica()
        self.assertEqual((caricate.volume_originale, caricate.modalita_interprete), (20, True))


class TestSalvataggio(ProvaFinestra):
    def _modifica_tutto(self, f: FinestraImpostazioni) -> Impostazioni:
        f.solo_locale.setChecked(False)
        f.consenso_clonazione.setChecked(True)
        f.microfono.scegli("Microfono di prova")
        f.uscita_chiamata.scegli("Altoparlanti di prova")
        f.microfono_virtuale.scegli("Altoparlanti di prova")
        f.tasto_parla.setKeySequence(QKeySequence("Ctrl+Alt+P"))
        f.modalita_tasto.scegli("alterna")
        f.modalita_interprete.setChecked(True)
        f.cattura_loro.scegli("Microfono di prova")
        f.uscita_cuffie.scegli("Altoparlanti di prova")
        f.volume_originale.setValue(35)
        f.voce_diretta.setChecked(True)
        f.voce_sottofondo.setChecked(True)
        f.cancella_eco.setChecked(True)
        f.fonte_call.setCurrentIndex(f.fonte_call.findData("programma"))
        f.programma_call.setCurrentIndex(f.programma_call.findData("zoom"))
        f.volume_sottofondo.setValue(30)
        f.mia_lingua.scegli("fr")
        f.lingua_interlocutore.scegli("de")
        f.rileva_lingua_auto.setChecked(False)
        f.lingua_interfaccia.scegli("de")
        f.modello_whisper.scegli("small")
        f.whisper_su_gpu.setChecked(False)
        f.whisper_precisione.scegli("int8_float16")
        f.sottotitoli_provvisori.scegli("no")
        f.motore_traduzione.scegli("openai")
        f.modello_cloud.setEditText("gpt-5.5")       # scelto per OpenAI...
        f.motore_traduzione.scegli("claude")         # ...resta ricordato passando a Claude
        f.modello_ollama.setText("  gemma3:12b ")
        f.indirizzo_ollama.setText("http://192.168.1.20:11434")
        f.usa_glossario.setChecked(False)
        f.motore_voce.scegli("clone_cloud")
        f.voce_piper_en.campo.setText(r"C:\voci\en_US-ryan-high.onnx")
        f.voce_piper_it.campo.setText(r"C:\voci\it_IT-paola-medium.onnx")
        f.voce_elevenlabs.setText(" VoceMario123 ")
        f.maschera_dati_sensibili.setChecked(False)
        f.verifica_cifre.setChecked(False)
        f.conferma_cifre_capite.setChecked(True)
        f.salva_trascrizioni.setChecked(True)
        f.resoconto_call.setChecked(True)
        f.giorni_resoconti.setCurrentIndex(f.giorni_resoconti.findData(90))
        f.nascondi_in_condivisione.setChecked(False)
        f.opacita.setValue(64)
        f.dimensione_testo.setValue(21)
        f.mostra_originale.setChecked(False)
        f.mostra_tempi.setChecked(True)
        f.ambito.scegli("it_sicurezza")
        for chiave, casella in f.caselle_barra.items():   # tutti visibili tranne il Muto
            casella.setChecked(chiave != "muto")
        return Impostazioni(
            microfono="Microfono di prova", uscita_chiamata="Altoparlanti di prova",
            microfono_virtuale="Altoparlanti di prova", tasto_parla="Ctrl+Alt+P", modalita_tasto="alterna",
            modalita_interprete=True, cattura_loro="Microfono di prova", uscita_cuffie="Altoparlanti di prova",
            volume_originale=35, voce_diretta=True, voce_sottofondo=True, volume_sottofondo=30, cancella_eco=True, cattura_programma=True, programma_call="zoom",
            mia_lingua="fr", lingua_interlocutore="de", rileva_lingua_auto=False,
            modello_whisper="small", whisper_su_gpu=False, whisper_precisione="int8_float16", sottotitoli_provvisori="no",
            motore_traduzione="claude", modello_ollama="gemma3:12b",
            indirizzo_ollama="http://192.168.1.20:11434", modelli_cloud={"openai": "gpt-5.5"}, usa_glossario=False,
            motore_voce="clone_cloud", voce_piper_en=r"C:\voci\en_US-ryan-high.onnx",
            voce_piper_it=r"C:\voci\it_IT-paola-medium.onnx", voce_elevenlabs="VoceMario123", campione_voce="",
            consenso_clonazione=True, solo_locale=False, maschera_dati_sensibili=False, verifica_cifre=False,
            conferma_cifre_capite=True,
            salva_trascrizioni=True, resoconto_call=True, giorni_resoconti=90,
            nascondi_in_condivisione=False, opacita=64, dimensione_testo=21,
            mostra_originale=False, mostra_tempi=True, barra_nascosti=["muto"], lingua_interfaccia="de",
            ambito="it_sicurezza")

    def test_senza_modifiche_si_salvano_le_impostazioni_di_partenza(self):
        f = self.apri()
        self.assertEqual(f.impostazioni_correnti(), Impostazioni())

    def test_salvataggio_e_ricarica(self):
        f = self.apri(Impostazioni(extra={"posizione_barra": [120, 800]}))
        attese = replace(self._modifica_tutto(f), extra={"posizione_barra": [120, 800]})
        ricevute = []
        f.salvate.connect(ricevute.append)
        self.assertFalse(imp_mod.percorso_file().exists())
        f._salva()

        self.assertEqual(len(ricevute), 1)
        self.assertIsInstance(ricevute[0], Impostazioni)
        self.assertEqual(ricevute[0], attese)
        self.assertEqual(imp_mod.carica(), attese)
        self.assertEqual(f.result(), FinestraImpostazioni.DialogCode.Accepted)
        self.assertEqual(json.loads(self.json_salvato()), asdict(attese))
        self.assertEqual(set(asdict(attese)), set(asdict(Impostazioni())),
                         "un campo delle impostazioni non passa dalla finestra")

        riaperta = self.apri(imp_mod.carica())
        self.assertEqual(riaperta.impostazioni_correnti(), attese)

    def test_ogni_campo_delle_impostazioni_passa_dalla_finestra(self):
        f = self.apri()
        attese = asdict(self._modifica_tutto(f))
        partenza = asdict(Impostazioni())
        immutati = [campo for campo in partenza if attese[campo] == partenza[campo]]
        # voci_piper la scrive la configurazione guidata (voci scaricate per le lingue scelte), non la finestra
        # muto: si cambia solo dalla barra (test_muto_ricordato)
        self.assertEqual(sorted(immutati), ["campione_voce", "extra", "muto", "voci_piper"],
                         "ogni altro campo deve cambiare nel test, altrimenti il salvataggio non lo copre")

    def test_il_pulsante_salva_e_il_pulsante_annulla(self):
        f = self.apri()
        f.show()
        ricevute, anteprime = [], []
        f.salvate.connect(ricevute.append)
        f.anteprima_aspetto.connect(anteprime.append)
        f.opacita.setValue(55)
        QTest.mouseClick(f.pulsante_annulla, Qt.MouseButton.LeftButton)
        self.assertEqual(ricevute, [])
        self.assertFalse(imp_mod.percorso_file().exists(), "Annulla non deve scrivere niente")
        self.assertEqual(anteprime[-1], Impostazioni(), "annullando, l'anteprima torna alle impostazioni in vigore")

        f = self.apri()
        f.show()
        f.salvate.connect(ricevute.append)
        f.opacita.setValue(55)
        QTest.mouseClick(f.pulsante_salva, Qt.MouseButton.LeftButton)
        self.assertEqual([imp.opacita for imp in ricevute], [55])
        self.assertEqual(imp_mod.carica().opacita, 55)

    def test_anteprima_dell_aspetto_senza_le_altre_modifiche(self):
        f = self.apri()
        anteprime = []
        f.anteprima_aspetto.connect(anteprime.append)
        f.solo_locale.setChecked(False)
        f.motore_traduzione.scegli("claude")
        self.assertEqual(anteprime, [])
        f.opacita.setValue(61)
        f.dimensione_testo.setValue(19)
        f.mostra_originale.setChecked(False)
        self.assertEqual(anteprime[-1], replace(Impostazioni(), opacita=61, dimensione_testo=19, mostra_originale=False))
        self.assertFalse(anteprime[-1].cloud_attivo, "l'anteprima non deve anticipare scelte non ancora salvate")

    def test_valori_vuoti_tornano_ai_predefiniti(self):
        f = self.apri()
        f.modello_ollama.setText("   ")
        f.indirizzo_ollama.setText("")
        salvate = f.impostazioni_correnti()
        self.assertEqual(salvate.modello_ollama, "qwen3:8b")
        self.assertEqual(salvate.indirizzo_ollama, "http://127.0.0.1:11434")

    def test_un_errore_di_scrittura_non_chiude_la_finestra(self):
        f = self.apri()
        f.show()
        ricevute = []
        f.salvate.connect(ricevute.append)
        with mock.patch.object(imp_mod, "salva", side_effect=PermissionError(13, "Accesso negato")):
            f._salva()
        self.assertEqual(ricevute, [])
        self.assertTrue(f.isVisible())
        self.assertIn("Accesso negato", f.errore_salvataggio.text())

    def test_sfoglia_una_voce_piper(self):
        f = self.apri()
        with mock.patch("vb.finestra_impostazioni.QFileDialog") as dialogo:
            dialogo.getOpenFileName.return_value = ("C:/voci/en_US-lessac-medium.onnx", "Voci Piper (*.onnx)")
            f.voce_piper_en.pulsante.click()
        partenza, filtro = dialogo.getOpenFileName.call_args.args[2:4]
        self.assertEqual(Path(partenza), self.cartella / "CallBridgeTranslator" / "voci")
        self.assertIn("*.onnx", filtro)
        self.assertEqual(Path(f.impostazioni_correnti().voce_piper_en), Path("C:/voci/en_US-lessac-medium.onnx"))
        with mock.patch("vb.finestra_impostazioni.QFileDialog") as dialogo:
            dialogo.getOpenFileName.return_value = ("", "")
            f.voce_piper_en.pulsante.click()
        self.assertTrue(f.voce_piper_en.percorso(), "annullare la scelta non deve svuotare il campo")

    def test_apri_glossario(self):
        f = self.apri()
        with mock.patch("vb.finestra_impostazioni.QDesktopServices") as servizi:
            f.pulsante_glossario.click()
        servizi.openUrl.assert_called_once_with(QUrl.fromLocalFile(str(imp_mod.percorso_glossario())))
        self.assertTrue(imp_mod.percorso_glossario().exists())
        self.assertEqual(imp_mod.percorso_glossario().parent, self.cartella / "CallBridgeTranslator")


class TestChiaviApi(ProvaFinestra):
    def _inserisci(self, pulsante, testo, confermato=True):
        """Preme il pulsante con una finta richiesta al posto del QInputDialog; restituisce la richiesta usata."""
        with mock.patch("vb.finestra_impostazioni.QInputDialog") as classe:
            richiesta = classe.return_value
            richiesta.exec.return_value = (FinestraImpostazioni.DialogCode.Accepted if confermato
                                           else FinestraImpostazioni.DialogCode.Rejected)
            richiesta.textValue.return_value = testo
            pulsante.click()
        classe.assert_called_once()
        return richiesta

    def test_la_chiave_si_chiede_con_un_campo_password(self):
        self.usa_portachiavi_in_memoria()
        f = self.apri()
        self.assertEqual(f.pulsante_chiave_claude.text(), "Chiave Claude API…")
        self.assertEqual(f.pulsante_chiave_elevenlabs.text(), "Chiave ElevenLabs…")
        richiesta = self._inserisci(f.pulsante_chiave_claude, CHIAVE_CLAUDE)
        richiesta.setTextEchoMode.assert_called_once_with(QLineEdit.EchoMode.Password)
        richiesta.setOkButtonText.assert_called_once_with("Salva")
        richiesta.setCancelButtonText.assert_called_once_with("Annulla")
        self.assertIn("Claude API", richiesta.setWindowTitle.call_args.args[0])
        richiesta.setTextValue.assert_not_called()

    def test_la_richiesta_vera_e_un_qinputdialog_con_il_testo_nascosto(self):
        from PySide6.QtWidgets import QDialogButtonBox, QInputDialog

        self.usa_portachiavi_in_memoria()
        f = self.apri()
        viste = {}

        def osserva(richiesta):
            campo = richiesta.findChild(QLineEdit)
            pulsanti = richiesta.findChild(QDialogButtonBox)
            viste.update(eco=campo.echoMode(), testo=campo.text(), titolo=richiesta.windowTitle(),
                         pulsanti=sorted(b.text() for b in pulsanti.buttons()), genitore=richiesta.parent())
            campo.setText(CHIAVE_CLAUDE)
            return FinestraImpostazioni.DialogCode.Accepted

        with mock.patch.object(QInputDialog, "exec", osserva):
            f.pulsante_chiave_claude.click()
        self.assertEqual(viste["eco"], QLineEdit.EchoMode.Password)
        self.assertEqual(viste["testo"], "", "la chiave già salvata non va mai rimessa nel campo")
        self.assertEqual(viste["pulsanti"], ["Annulla", "Salva"])
        self.assertIn("Claude API", viste["titolo"])
        self.assertIs(viste["genitore"], f)
        self.assertEqual(leggi_chiave("anthropic"), CHIAVE_CLAUDE)

    def test_la_chiave_va_nel_portachiavi_e_la_finestra_mostra_solo_la_versione_oscurata(self):
        portachiavi = self.usa_portachiavi_in_memoria()
        f = self.apri()
        self.assertEqual(f.stato_chiave_claude.text(), "non impostata")
        self.assertEqual(f.stato_chiave_elevenlabs.text(), "non impostata")

        self._inserisci(f.pulsante_chiave_claude, f"  {CHIAVE_CLAUDE}  ")
        self._inserisci(f.pulsante_chiave_elevenlabs, CHIAVE_ELEVENLABS)
        self.assertEqual(portachiavi.voci, {("CallBridgeTranslator", "anthropic"): CHIAVE_CLAUDE,
                                            ("CallBridgeTranslator", "elevenlabs"): CHIAVE_ELEVENLABS})
        self.assertEqual(leggi_chiave("anthropic"), CHIAVE_CLAUDE)
        self.assertEqual(f.stato_chiave_claude.text(), "sk-a…cdef")
        self.assertEqual(f.stato_chiave_elevenlabs.text(), "el-S…wvu"[:4] + "…" + CHIAVE_ELEVENLABS[-4:])
        for etichetta in f.findChildren(QLabel):
            self.assertNotIn(CHIAVE_CLAUDE, etichetta.text())
            self.assertNotIn(CHIAVE_ELEVENLABS, etichetta.text())
        for campo in f.findChildren(QLineEdit):
            self.assertNotIn(CHIAVE_CLAUDE, campo.text())

        riaperta = self.apri()
        self.assertEqual(riaperta.stato_chiave_claude.text(), "sk-a…cdef")

    def test_nessuna_chiave_finisce_mai_in_impostazioni_json(self):
        self.usa_portachiavi_in_memoria()
        f = self.apri()
        self._inserisci(f.pulsante_chiave_claude, CHIAVE_CLAUDE)
        self._inserisci(f.pulsante_chiave_elevenlabs, CHIAVE_ELEVENLABS)
        f.solo_locale.setChecked(False)
        f.consenso_clonazione.setChecked(True)
        f.motore_traduzione.scegli("claude")
        f.motore_voce.scegli("clone_cloud")
        f.voce_elevenlabs.setText("VoceMario123")
        ricevute = []
        f.salvate.connect(ricevute.append)
        f._salva()

        self.assertTrue(ricevute[0].cloud_attivo)
        for contenitore in (self.json_salvato(), repr(ricevute[0]), repr(asdict(imp_mod.carica()))):
            self.assertNotIn(CHIAVE_CLAUDE, contenitore)
            self.assertNotIn(CHIAVE_ELEVENLABS, contenitore)
            self.assertNotIn("SEGRETISSIMA", contenitore)
        for file in self.cartella.rglob("*"):
            if file.is_file():
                self.assertNotIn(b"SEGRETISSIMA", file.read_bytes(), file)
        campi = set(json.loads(self.json_salvato()))
        self.assertEqual(campi, set(asdict(Impostazioni())))
        self.assertFalse([campo for campo in campi if "chiave" in campo or "key" in campo or "token" in campo])

    def test_annullare_la_richiesta_non_tocca_la_chiave(self):
        portachiavi = self.usa_portachiavi_in_memoria()
        f = self.apri()
        self._inserisci(f.pulsante_chiave_claude, CHIAVE_CLAUDE)
        self._inserisci(f.pulsante_chiave_claude, "altra-chiave-da-non-salvare", confermato=False)
        self.assertEqual(portachiavi.voci[("CallBridgeTranslator", "anthropic")], CHIAVE_CLAUDE)
        self._inserisci(f.pulsante_chiave_claude, "", confermato=False)
        self.assertEqual(portachiavi.voci[("CallBridgeTranslator", "anthropic")], CHIAVE_CLAUDE)

    def test_il_campo_vuoto_rimuove_la_chiave(self):
        portachiavi = self.usa_portachiavi_in_memoria()
        f = self.apri()
        self._inserisci(f.pulsante_chiave_claude, CHIAVE_CLAUDE)
        self._inserisci(f.pulsante_chiave_claude, "   ")
        self.assertEqual(portachiavi.voci, {})
        self.assertEqual(f.stato_chiave_claude.text(), "non impostata")

    def test_senza_gestore_credenziali_la_chiave_non_viene_salvata_altrove(self):
        f = self.apri()
        with mock.patch("vb.finestra_impostazioni.imposta_chiave", return_value=False) as imposta:
            self._inserisci(f.pulsante_chiave_claude, CHIAVE_CLAUDE)
        imposta.assert_called_once_with("anthropic", CHIAVE_CLAUDE)
        self.assertIn("non salvata", f.stato_chiave_claude.text())
        self.assertNotIn(CHIAVE_CLAUDE[:8], f.stato_chiave_claude.text())
        f._salva()
        self.assertNotIn("SEGRETISSIMA", self.json_salvato())


class TestCampioneVocale(ProvaFinestra):
    def _wav(self, nome="la-mia-voce-registrata.wav") -> Path:
        percorso = self.cartella / nome
        with wave.open(str(percorso), "wb") as file:
            file.setnchannels(1)
            file.setsampwidth(2)
            file.setframerate(16000)
            file.writeframes(b"\x01\x02" * 800)
        return percorso

    @staticmethod
    def _importa_con_cifratore_finto(origine):
        return TestCampioneVocale.vera_importazione(origine, cifratore=lambda dati: b"CIFRATO" + bytes(reversed(dati)))

    vera_importazione = staticmethod(protezione_dpapi.importa_campione)

    def test_senza_campione(self):
        f = self.apri()
        self.assertEqual(f.stato_campione.text(), "Nessun campione")
        self.assertFalse(f.pulsante_elimina_campione.isEnabled())
        self.assertEqual(f.pulsante_elimina_campione.text(), "Elimina campione")
        self.assertTrue(f.avviso_campione.isHidden())

    def test_la_scelta_del_file_importa_il_campione_cifrato(self):
        f = self.apri()
        wav = self._wav()
        with mock.patch("vb.finestra_impostazioni.QFileDialog") as dialogo, \
                mock.patch.object(protezione_dpapi, "importa_campione",
                                  side_effect=self._importa_con_cifratore_finto) as importa:
            dialogo.getOpenFileName.return_value = (str(wav), "Audio WAV (*.wav)")
            f.pulsante_campione.click()
        importa.assert_called_once_with(str(wav))
        self.assertIn("*.wav", dialogo.getOpenFileName.call_args.args[3])
        self.assertEqual(f.stato_campione.text(), "Campione cifrato presente")
        self.assertTrue(f.pulsante_elimina_campione.isEnabled())
        self.assertTrue(f.avviso_campione.isHidden())
        cifrato = protezione_dpapi.percorso_campione()
        self.assertEqual(cifrato, self.cartella / "CallBridgeTranslator" / "campione_voce.dpapi")
        self.assertTrue(cifrato.read_bytes().startswith(b"CIFRATO"))
        self.assertNotIn(b"RIFF", cifrato.read_bytes()[:16])

    def test_scelta_annullata_non_importa_niente(self):
        f = self.apri()
        with mock.patch("vb.finestra_impostazioni.QFileDialog") as dialogo, \
                mock.patch.object(protezione_dpapi, "importa_campione") as importa:
            dialogo.getOpenFileName.return_value = ("", "")
            f.pulsante_campione.click()
        importa.assert_not_called()
        self.assertEqual(f.stato_campione.text(), "Nessun campione")

    def test_il_percorso_del_campione_non_viene_mai_salvato(self):
        wav = self._wav()
        f = self.apri(Impostazioni(campione_voce=r"C:\Users\utente\Desktop\vecchio-campione-in-chiaro.wav"))
        with mock.patch.object(protezione_dpapi, "importa_campione", side_effect=self._importa_con_cifratore_finto):
            f._importa_campione(str(wav))
        self.assertEqual(f.impostazioni_correnti().campione_voce, "")
        ricevute = []
        f.salvate.connect(ricevute.append)
        f._salva()
        self.assertEqual(ricevute[0].campione_voce, "")
        self.assertEqual(json.loads(self.json_salvato())["campione_voce"], "")
        self.assertNotIn(wav.name, self.json_salvato())
        self.assertNotIn("vecchio-campione-in-chiaro", self.json_salvato())
        for campo in f.findChildren(QLineEdit):
            self.assertNotIn(wav.name, campo.text())

    def test_fuori_da_windows_la_cifratura_non_e_disponibile(self):
        f = self.apri()
        with mock.patch.object(protezione_dpapi, "importa_campione",
                               side_effect=protezione_dpapi.DPAPINonDisponibile("DPAPI esiste solo su Windows")):
            f._importa_campione(str(self._wav()))
        self.assertFalse(f.avviso_campione.isHidden())
        self.assertEqual(f.avviso_campione.text(), "Cifratura disponibile solo su Windows")
        self.assertEqual(f.avviso_campione.objectName(), "avviso")
        self.assertEqual(f.stato_campione.text(), "Nessun campione")
        self.assertFalse(protezione_dpapi.percorso_campione().exists(), "niente campione in chiaro come ripiego")
        self.assertEqual(f.impostazioni_correnti().campione_voce, "")

    def test_un_file_che_non_e_un_wav_viene_rifiutato_con_un_messaggio(self):
        f = self.apri()
        falso = self.cartella / "appunti.wav"
        falso.write_bytes(b"questo non e' audio")
        with mock.patch.object(protezione_dpapi, "importa_campione", side_effect=self._importa_con_cifratore_finto):
            f._importa_campione(str(falso))
        self.assertEqual(f.avviso_campione.text(), "Il campione deve essere un file WAV")
        self.assertEqual(f.stato_campione.text(), "Nessun campione")

        with mock.patch.object(protezione_dpapi, "importa_campione", side_effect=self._importa_con_cifratore_finto):
            f._importa_campione(str(self.cartella / "non-esiste.wav"))
        self.assertIn("Campione non importato", f.avviso_campione.text())

    def test_elimina_campione(self):
        with mock.patch.object(protezione_dpapi, "importa_campione", side_effect=self._importa_con_cifratore_finto):
            f = self.apri()
            f._importa_campione(str(self._wav()))
        self.assertTrue(protezione_dpapi.percorso_campione().exists())
        with mock.patch.object(protezione_dpapi, "elimina_campione", wraps=protezione_dpapi.elimina_campione) as elimina:
            f.pulsante_elimina_campione.click()
        elimina.assert_called_once_with()
        self.assertFalse(protezione_dpapi.percorso_campione().exists())
        self.assertEqual(f.stato_campione.text(), "Nessun campione")
        self.assertFalse(f.pulsante_elimina_campione.isEnabled())

    def test_un_campione_gia_presente_si_vede_all_apertura(self):
        protezione_dpapi.percorso_campione().write_bytes(b"CIFRATO-da-una-sessione-precedente")
        f = self.apri()
        self.assertEqual(f.stato_campione.text(), "Campione cifrato presente")
        self.assertTrue(f.pulsante_elimina_campione.isEnabled())


# ---------------------------------------------------------------------------------------------- demo


class TestDemoSchermate(unittest.TestCase):
    ATTESE = ["01_avvio", "02_pronto", "03_sottotitolo_parziale", "04_sottotitolo_definitivo", "05_registrazione",
              "06_anteprima_mia_frase", "07_frase_trattenuta", "08_cloud_dato_non_riportato", "09_errore",
              "10_impostazioni_audio", "11_impostazioni_lingue", "12_impostazioni_motori", "13_impostazioni_voce",
              "14_impostazioni_privacy", "15_impostazioni_aspetto", "16_impostazioni_motori_cloud",
              "17_impostazioni_privacy_cloud"]

    def test_la_demo_salva_le_schermate_ed_esce_con_zero(self):
        richiedi_caratteri(self)
        with tempfile.TemporaryDirectory() as cartella:
            ambiente = {k: v for k, v in os.environ.items() if k not in ("QT_QPA_PLATFORM", "VB_SENZA_DISPOSITIVI")}
            esito = subprocess.run(
                [sys.executable, str(RADICE / "preview" / "demo_grafica_tempo_reale.py"), "--screenshot", cartella],
                cwd=cartella, env=ambiente, capture_output=True, text=True, timeout=180)
            self.assertEqual(esito.returncode, 0, esito.stderr[-2000:])
            self.assertEqual(sorted(p.stem for p in Path(cartella).glob("*.png")), self.ATTESE)
            for nome in self.ATTESE:
                immagine = QImage(str(Path(cartella) / f"{nome}.png"))
                self.assertFalse(immagine.isNull(), nome)
                self.assertGreaterEqual(immagine.width(), 700, nome)
                self.assertGreaterEqual(immagine.height(), 150, nome)
                # punto dentro la finestra ma fuori da testi e pulsanti: il margine sinistro, a metà altezza
                # (al centro della testata, dalla 1.10, ci sono gli interruttori colorati)
                angolo, centro = immagine.pixelColor(4, 4), immagine.pixelColor(38, immagine.height() // 2)
                canali = (angolo.red(), angolo.green(), angolo.blue())
                self.assertLess(max(canali) - min(canali), 16, f"{nome}: lo sfondo non è grigio neutro")
                self.assertLess(centro.lightness(), angolo.lightness(), f"{nome}: manca la finestra scura al centro")
            self.assertIn("17 schermate", esito.stdout)


class TestMutoRicordato(ProvaFinestra):
    """Revisione di sicurezza M4: una barra riaperta ripartiva senza Muto (e con la Diretta accesa di serie)."""

    def test_il_muto_si_salva_e_una_barra_nuova_riparte_muta(self):
        barra = self.chiudi_alla_fine(BarraSottotitoli(Impostazioni(), PonteEventi()))
        scelti = []
        barra.muto_scelto.connect(scelti.append)
        barra.alterna_muto()
        self.assertEqual(scelti, [True])
        self.assertTrue(barra.impostazioni.muto)
        imp_mod.salva(barra.impostazioni)
        nuova = self.chiudi_alla_fine(BarraSottotitoli(imp_mod.carica(), PonteEventi()))
        self.assertTrue(nuova.pulsante_muto.acceso)
        self.assertTrue(nuova.misuratore_mio.muto)

    def test_salvare_le_impostazioni_non_toglie_il_muto_messo_dopo_averle_aperte(self):
        barra = self.chiudi_alla_fine(BarraSottotitoli(Impostazioni(), PonteEventi()))
        f = self.chiudi_alla_fine(FinestraImpostazioni(barra.impostazioni, barra))
        barra.alterna_muto()
        self.assertTrue(f.impostazioni_correnti().muto)

    def test_all_avvio_il_muto_salvato_vale_prima_dell_audio(self):
        sorgente = (Path(__file__).resolve().parents[1] / "voice_bridge.py").read_text(encoding="utf-8")
        self.assertLess(sorgente.index("controllore.imposta_muto(imp.muto)"), sorgente.index("controllore.avvia(imp)"))
        self.assertIn("(barra.muto_scelto, c.imposta_muto)", sorgente)   # e salvato: tests/test_lingua_riavvio.py

    def test_aggiornamento_da_versione_senza_muto_con_diretta_riparte_muta(self):
        """Prova della 1.11.90: la 1.11.0 chiusa col Muto non lo salvava e la 1.12 ripartiva smutata."""
        imp_mod.avvisi_caricamento()
        imp_mod.percorso_file().write_text('{"voce_diretta": true}', encoding="utf-8")
        self.assertTrue(imp_mod.carica().muto)
        avvisi = imp_mod.avvisi_caricamento()
        self.assertEqual(len(avvisi), 1)
        self.assertIn("Muto acceso", avvisi[0])
        self.assertEqual(imp_mod.avvisi_caricamento(), [], "l'avviso si dà una volta sola")

    def test_tempi_sulla_barra_accesi_per_chi_aggiorna_spenti_per_chi_installa(self):
        self.assertFalse(imp_mod.Impostazioni().mostra_tempi)
        imp_mod.percorso_file().write_text('{"voce_diretta": false}', encoding="utf-8")
        self.assertTrue(imp_mod.carica().mostra_tempi, "prima della 1.12 la barra li mostrava sempre")
        imp_mod.percorso_file().write_text('{"mostra_tempi": false}', encoding="utf-8")
        self.assertFalse(imp_mod.carica().mostra_tempi)

    def test_senza_diretta_o_col_muto_salvato_non_cambia_niente(self):
        imp_mod.avvisi_caricamento()
        for testo, muto in (('{"voce_diretta": false}', False), ('{"voce_diretta": true, "muto": false}', False),
                            ('{"voce_diretta": true, "muto": true}', True)):
            imp_mod.percorso_file().write_text(testo, encoding="utf-8")
            self.assertEqual(imp_mod.carica().muto, muto, testo)
        self.assertEqual(imp_mod.avvisi_caricamento(), [])

    def test_avviso_importante_resta_trenta_secondi(self):
        ponte = PonteEventi()
        barra = self.chiudi_alla_fine(BarraSottotitoli(Impostazioni(), ponte))
        with mock.patch.object(barra.riga_avviso, "congeda") as congeda:
            ponte.avviso_importante("L'uscita predefinita è il cavo")
            self.app.processEvents()
        congeda.assert_called_once_with(30000, barra.durata_dissolvenza_ms)

    def test_cosa_esce_nella_call(self):
        """1.12: «tu» verde quando la voce dal vivo va nella call, fase «Nella call» mentre suona la traduzione."""
        from vb.tema import ROSSO, VERDE
        barra = self.chiudi_alla_fine(BarraSottotitoli(Impostazioni(voce_diretta=True), PonteEventi()))

        def tinta_tu():
            return barra.etichetta_tu.palette().color(barra.etichetta_tu.foregroundRole()).name().upper()

        barra.imposta_fase("pronto")
        self.assertEqual(tinta_tu(), VERDE.upper())
        self.assertIn("dal vivo", barra.etichetta_tu.toolTip())
        barra.imposta_fase("registrazione")          # tasto premuto: la voce dal vivo si abbassa
        self.assertNotEqual(tinta_tu(), VERDE.upper())
        barra.imposta_fase("riproduzione")
        self.assertEqual(barra.etichetta_fase.text(), "Nella call")
        self.assertEqual(barra.punto_fase._tinta.name().upper(), VERDE.upper())
        self.assertNotEqual(tinta_tu(), VERDE.upper())
        barra.imposta_fase("pronto")
        barra.alterna_muto()
        self.assertEqual(tinta_tu(), ROSSO.upper())
        barra.alterna_muto()
        barra.alterna_voce_diretta()                 # Diretta spenta: dal vivo non passa niente
        self.assertNotEqual(tinta_tu(), VERDE.upper())

    def test_avvisi_importanti_dopo_pronto(self):
        sorgente = (Path(__file__).resolve().parents[1] / "voice_bridge.py").read_text(encoding="utf-8")
        self.assertLess(sorgente.index('self.ponte.stato("pronto")'),
                        sorgente.index("self.ponte.avviso_importante(avviso)"))


if __name__ == "__main__":
    unittest.main()
