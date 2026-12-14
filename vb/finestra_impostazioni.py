"""Finestra impostazioni aperta dall'ingranaggio: un tab per ogni area.

Le regole di privacy stanno in `motori_consentiti` e vengono applicate a ogni cambio: la finestra non
lascia mai selezionata (né salvare) una combinazione che manda dati fuori dal PC senza una scelta esplicita.
Le chiavi API passano solo dal Gestore credenziali di Windows e il campione vocale solo da DPAPI:
né le une né il percorso dell'altro finiscono mai in `Impostazioni`.
"""
from __future__ import annotations

import logging
import os
import threading
import urllib.error
from dataclasses import replace
from ipaddress import ip_address
from urllib.parse import urlsplit

from PySide6.QtCore import QEvent, QObject, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QKeySequence, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QGridLayout, QHBoxLayout, QInputDialog, QKeySequenceEdit,
    QCompleter, QFrame, QLabel, QLineEdit, QListView, QProgressBar, QPushButton, QScrollArea, QSlider, QStyledItemDelegate, QStyleOptionViewItem,
    QTabWidget, QVBoxLayout, QWidget,
)

from . import impostazioni as imp_mod
from . import protezione_dpapi
from .chiavi_api_sicure import SERVIZI, imposta_chiave, leggi_chiave, oscura
from .impostazioni import Impostazioni
from .lingue import descrivi_coppia, elenco_con_livello
from .guardia_rete import GUARDIA
from .interprete_cuffie import problemi_instradamento
from .sintesi_vocale_motori import CATEGORIE_VOCI, ErroreElevenLabs, VoceElevenLabs, voci_elevenlabs
from .traduzione_motori import ModelloOllama, modelli_ollama, stesso_modello
from .tema import (
    ACCENTO, AMBRA, CAMPO, DISATTIVO, GRIGIO, ROSSO, STILE_RIQUADRO_TENDINA, TESTO, VERDE,
    barra_titolo_scura, colore, tendina_scorrevole,
)
from . import interfaccia
from .interfaccia import testi_fissi, t as _t

log = logging.getLogger("voicebridge.impostazioni")

MOTORI_CLOUD = set(imp_mod.TRADUTTORI_CLOUD)
VOCI_CLOUD = {"clone_cloud"}
VOCI_CLONATE = {"clone_locale", "clone_cloud"}
VOCI_IN_ARRIVO = {"clone_locale"}
FORNITORI = {"claude": "Anthropic", "openai": "OpenAI", "deepl": "DeepL", "google": "Google",
             "clone_cloud": "ElevenLabs"}

PREDEFINITO: str = ""


@testi_fissi(globals())
def _testi_predefinito():
    # Testi fissi ritradotti a ogni cambio della lingua dell'interfaccia (vb/interfaccia.testi_fissi).
    PREDEFINITO = _t("Predefinito di sistema")
    return {"PREDEFINITO": PREDEFINITO}


CAVO_VIRTUALE = "CABLE Input (VB-Audio Virtual Cable)"


def motori_consentiti(solo_locale: bool, consenso_clonazione: bool) -> tuple[set[str], set[str]]:
    """Le regole di privacy in un punto solo: quali motori di traduzione e di voce si possono scegliere."""
    traduzione = set(imp_mod.MOTORI_TRADUZIONE)
    voce = set(imp_mod.MOTORI_VOCE) - VOCI_IN_ARRIVO
    if solo_locale:
        traduzione -= MOTORI_CLOUD
        voce -= VOCI_CLOUD
    if not consenso_clonazione:
        voce -= VOCI_CLONATE
    return traduzione, voce


def _tipo_errore_modelli(errore: Exception) -> str:
    """Perché l'elenco dei modelli non è arrivato: "bloccato" (guardia di rete), "non_ollama" (a quell'indirizzo
    risponde altro) oppure "spento" (nessuna risposta)."""
    causa = getattr(errore, "reason", None)
    if any(type(e).__name__ == "ConnessioneBloccata" for e in (errore, causa)):
        return "bloccato"
    if isinstance(errore, (urllib.error.HTTPError, ValueError, AttributeError, TypeError)):
        return "non_ollama"
    return "spento"


def posizione_ollama(indirizzo: str) -> str:
    """Dove sta il server Ollama: "questo_pc", "rete_locale" (IP privato) oppure "esterno".

    Stessa distinzione della guardia di rete: loopback sempre, IP privati sì, tutto il resto no.
    """
    indirizzo = indirizzo.strip()
    try:
        host = (urlsplit(indirizzo if "//" in indirizzo else f"//{indirizzo}").hostname or "").lower()
    except ValueError:
        return "esterno"
    if host in ("localhost", "localhost.localdomain"):
        return "questo_pc"
    try:
        ip = ip_address(host)
    except ValueError:
        return "esterno"
    if ip.is_loopback:
        return "questo_pc"
    return "rete_locale" if ip.is_private and not ip.is_link_local else "esterno"


def combinazione_registrabile(tasti: str) -> bool:
    """Vero se il motore sa registrare questa combinazione: un solo tasto principale, più eventuali modificatori."""
    try:
        from .tasto_windows_registerhotkey import combinazione_windows
    except ImportError:
        return True
    try:
        combinazione_windows(tasti)
    except ValueError:
        return False
    return True


def dispositivi_audio() -> tuple[list[str], list[str]]:
    """Nomi dei dispositivi di ingresso e di uscita."""
    if os.environ.get("VB_SENZA_DISPOSITIVI"):
        # QMediaDevices si blocca negli ambienti senza audio (test, anteprime): lì bastano dei segnaposto.
        return [_t("Microfono di prova")], [_t("Altoparlanti di prova"), CAVO_VIRTUALE]
    try:
        from PySide6.QtMultimedia import QMediaDevices

        ingressi = [d.description() for d in QMediaDevices.audioInputs()]
        uscite = [d.description() for d in QMediaDevices.audioOutputs()]
    except Exception:  # noqa: BLE001 - senza QtMultimedia o senza servizio audio restano i predefiniti
        ingressi, uscite = [], []
    return ingressi, uscite


class Casella(QCheckBox):
    """Casella con la spunta disegnata a mano: i fogli di stile Qt non sanno farla senza file immagine."""

    LATO = 18
    STACCO = 10

    def __init__(self, testo: str, spuntata: bool = False, parent: QWidget | None = None):
        super().__init__(testo, parent)
        self.setChecked(spuntata)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)

    def sizeHint(self) -> QSize:
        self.ensurePolished()
        metrica = self.fontMetrics()
        return QSize(self.LATO + self.STACCO + metrica.horizontalAdvance(self.text()) + 2,
                     max(self.LATO, metrica.height()) + 4)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def hitButton(self, posizione) -> bool:
        return self.rect().contains(posizione)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        attiva = self.isEnabled()
        alto = (self.height() - self.LATO) / 2
        riquadro = QRectF(0.5, alto + 0.5, self.LATO - 1, self.LATO - 1)
        if self.isChecked():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(colore(ACCENTO, 1.0 if attiva else 0.45))
            p.drawRoundedRect(riquadro, 5, 5)
            spunta = QPainterPath()
            spunta.moveTo(4.6, alto + 9.4)
            spunta.lineTo(7.8, alto + 12.5)
            spunta.lineTo(13.4, alto + 6.0)
            p.setPen(QPen(colore("#FFFFFF", 1.0 if attiva else 0.7), 1.8, Qt.PenStyle.SolidLine,
                          Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(spunta)
        else:
            bordo = "#6A7080" if attiva and self.underMouse() else "#4A5060" if attiva else "#383C47"
            p.setPen(QPen(QColor(bordo), 1))
            p.setBrush(QColor(CAMPO))
            p.drawRoundedRect(riquadro, 5, 5)
        if self.hasFocus():
            p.setPen(QPen(colore(TESTO, 0.85), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(riquadro, 5, 5)
        p.setPen(QColor(TESTO if attiva else DISATTIVO))
        testo = self.rect().adjusted(self.LATO + self.STACCO, 0, 0, 0)
        p.drawText(testo, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.text())


def tema_corrente():
    """vb.tema letto al momento: i fogli di stile cambiano coi caratteri della lingua dell'interfaccia."""
    from . import tema
    return tema


def scelte_lingua_interfaccia() -> dict[str, str]:
    """Le lingue dell'interfaccia per la tendina: prima «come Windows», poi ognuna col suo nome scritto in sé."""
    sistema = interfaccia.lingua_di_windows()
    come_windows = _t("Come Windows")
    if sistema in interfaccia.LINGUE_INTERFACCIA:
        come_windows += f" ({interfaccia.nome_in_tendina(sistema)})"
    voci = {"": come_windows}
    for codice in interfaccia.LINGUE_INTERFACCIA:
        if codice in interfaccia.SOLO_MENU and interfaccia.SOLO_MENU_INTESTAZIONE not in voci:
            # Le lingue che Call Bridge Translator non riconosce nelle call stanno sotto, dopo un'intestazione che lo dice.
            voci[interfaccia.SOLO_MENU_INTESTAZIONE] = _t("Solo menu: lingue che Call Bridge Translator non riconosce nelle call")
        voci[codice] = interfaccia.nome_in_tendina(codice)
    return voci

class Tendina(QComboBox):
    """Elenco a discesa indicizzato per chiave, con voci disattivabili e ripiego sulla prima consentita."""

    def __init__(self, voci: dict[str, str] | list[str], attuale: str = "", assente: str = "",
                 parent: QWidget | None = None):
        super().__init__(parent)
        # Con il delegato predefinito delle tendine Qt ignora lo stile delle voci dell'elenco.
        self.setItemDelegate(QStyledItemDelegate(self))
        tendina_scorrevole(self)
        coppie = voci.items() if isinstance(voci, dict) else ((v, v) for v in voci)
        for chiave, etichetta in coppie:
            self.addItem(etichetta, chiave)
            if isinstance(chiave, str) and chiave.startswith("#"):   # intestazione di un gruppo: non si sceglie
                self.model().item(self.count() - 1).setEnabled(False)
        if self.findData(attuale) < 0 and attuale:
            # Un valore salvato che oggi non è in elenco (dispositivo scollegato) resta scelto e visibile.
            self.addItem(f"{attuale} {assente}".strip(), attuale)
        self.setCurrentIndex(max(self.findData(attuale), 0))

    def scegli(self, chiave: str) -> bool:
        indice = self.findData(chiave)
        if indice >= 0:
            self.setCurrentIndex(indice)
        return indice >= 0

    def abilitata(self, chiave: str) -> bool:
        indice = self.findData(chiave)
        return indice >= 0 and self.model().item(indice).isEnabled()

    def imposta_abilitata(self, chiave: str, abilitata: bool) -> None:
        indice = self.findData(chiave)
        if indice >= 0:
            self.model().item(indice).setEnabled(abilitata)

    def ripiega(self, preferita: str = "") -> None:
        """Se la voce scelta non è più consentita, passa a `preferita` oppure alla prima consentita."""
        if self.abilitata(self.currentData()):
            return
        consentite = [self.itemData(i) for i in range(self.count()) if self.model().item(i).isEnabled()]
        if consentite:
            self.scegli(preferita if preferita in consentite else consentite[0])

    def showPopup(self):
        riquadro = self.view().window()
        if not riquadro.styleSheet():
            riquadro.setStyleSheet(STILE_RIQUADRO_TENDINA)
        super().showPopup()

    def wheelEvent(self, e):
        # La rotellina sopra una tendina cambia la scelta senza volerlo: qui cambierebbe un motore o un microfono.
        e.ignore()

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(GRIGIO if self.isEnabled() else DISATTIVO), 1.5, Qt.PenStyle.SolidLine,
                      Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        x, y = self.width() - 17.0, self.height() / 2
        freccia = QPainterPath()
        freccia.moveTo(x - 4.0, y - 2.0)
        freccia.lineTo(x, y + 2.0)
        freccia.lineTo(x + 4.0, y - 2.0)
        p.drawPath(freccia)


def dimensione_leggibile(byte: int) -> str:
    """Spazio su disco di un modello, all'italiana e con le stesse unità di «ollama list»: «5,2 GB», «815 MB»."""
    if byte <= 0:
        return ""
    if byte >= 1000 ** 3:
        return f"{byte / 1000 ** 3:.1f} GB".replace(".", ",")
    return f"{max(1, round(byte / 1000 ** 2))} MB"


class _DelegatoModelli(QStyledItemDelegate):
    """Voce dell'elenco dei modelli: il nome a sinistra e, in grigio a destra, quanto occupa su disco."""
    MARGINE, STACCO = 10, 14

    def initStyleOption(self, opzione, indice):
        super().initStyleOption(opzione, indice)
        dimensione = indice.data(TendinaModelli.RUOLO_DIMENSIONE)
        if dimensione and opzione.rect.width() > 0:
            # Un nome lungo non deve finire sotto la dimensione. Si accorcia in fondo e solo se l'elenco, già largo
            # quanto il nome più lungo (TendinaModelli.showPopup), non basta: banco 1.13.1, accorciati nel mezzo i
            # due qwen3 instruct erano entrambi «qwen3:…q4_K_M» e non si distinguevano.
            libero = opzione.rect.width() - opzione.fontMetrics.horizontalAdvance(dimensione) - 2 * self.MARGINE - self.STACCO
            opzione.text = opzione.fontMetrics.elidedText(opzione.text, Qt.TextElideMode.ElideRight, max(libero, 60))

    def paint(self, p, opzione, indice):
        super().paint(p, opzione, indice)
        dimensione = indice.data(TendinaModelli.RUOLO_DIMENSIONE)
        if dimensione:
            p.save()
            p.setPen(QColor(GRIGIO))
            p.drawText(opzione.rect.adjusted(0, 0, -self.MARGINE, 0),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, dimensione)
            p.restore()

    def sizeHint(self, opzione, indice):
        misura = super().sizeHint(opzione, indice)
        dimensione = indice.data(TendinaModelli.RUOLO_DIMENSIONE)
        if dimensione:
            misura.setWidth(misura.width() + opzione.fontMetrics.horizontalAdvance(dimensione) + self.STACCO)
        return misura



class _VistaCercabile(QListView):
    """Elenco aperto di una tendina dove scrivere trova la voce che CONTIENE il testo, non solo quella che comincia
    così: «Kurd» trova «کوردیی ناوەندی (Kurdish, Sorani)», «hindi» trova «हिन्दी (Hindi)»."""

    def __init__(self):
        super().__init__()
        self._cercato, self._quando = "", 0.0

    def keyboardSearch(self, testo: str) -> None:
        import time
        adesso = time.monotonic()
        self._cercato = (self._cercato if adesso - self._quando < 1.0 else "") + testo
        self._quando = adesso
        modello = self.model()
        inizio = modello.index(0, 0)
        trovati = [i for i in modello.match(inizio, Qt.ItemDataRole.DisplayRole, self._cercato, -1,
                                            Qt.MatchFlag.MatchContains | Qt.MatchFlag.MatchWrap)
                   if i.flags() & Qt.ItemFlag.ItemIsEnabled]
        if trovati:
            self.setCurrentIndex(trovati[0])
            self.scrollTo(trovati[0])


class TendinaLingue(Tendina):
    """La lingua dell'interfaccia: 200 voci. Scrivendo (anche a tendina chiusa) si apre l'elenco sulla voce che
    contiene il testo, in qualunque punto del nome (banco 1.13.2: il curdo sorani non si raggiungeva)."""

    def __init__(self, voci, attuale: str = "", parent: QWidget | None = None):
        super().__init__(voci, attuale, parent=parent)
        self.setView(_VistaCercabile())
        self.setItemDelegate(QStyledItemDelegate(self))
        tendina_scorrevole(self)

    def keyPressEvent(self, e):
        testo = e.text()
        if testo and testo.isprintable() and not testo.isspace() and not self.view().isVisible():
            self.showPopup()
            self.view().keyboardSearch(testo)
            e.accept()
            return
        super().keyPressEvent(e)

class TendinaModelli(Tendina):
    """Modello Ollama: si sceglie tra quelli installati, oppure si scrive il nome a mano."""
    RUOLO_DIMENSIONE = Qt.ItemDataRole.UserRole + 1
    RUOLO_DA_SCARICARE = Qt.ItemDataRole.UserRole + 2

    def __init__(self, attuale: str, parent: QWidget | None = None):
        super().__init__([attuale] if attuale else [], attuale, parent=parent)
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.setItemDelegate(_DelegatoModelli(self))
        self.lineEdit().setPlaceholderText(_t("es. qwen3:8b"))
        # Il completamento "in riga" di Qt scrive da solo il resto del nome e, uscendo dal campo, lo lascia lì:
        # chi vuole «qwen3» si ritroverebbe «qwen3:1.7b». Qui i suggerimenti stanno in un elenco sotto il campo
        # (anche per un pezzo di nome, es. «8b») e quello che si scrive resta com'è finché non se ne sceglie uno.
        suggerimenti = QCompleter(self.model(), self)
        suggerimenti.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        suggerimenti.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        suggerimenti.setFilterMode(Qt.MatchFlag.MatchContains)
        suggerimenti.popup().setItemDelegate(_DelegatoModelli(suggerimenti.popup()))
        suggerimenti.popup().setStyleSheet(tema_corrente().STILE_SUGGERIMENTI_TENDINA)
        suggerimenti.popup().installEventFilter(self)   # anche i suggerimenti larghi quanto il nome più lungo
        self.setCompleter(suggerimenti)
        self.setCurrentText(attuale)

    # Come un campo di testo: chi usa la finestra (e i test) legge e scrive il nome.
    def text(self) -> str:
        return self.currentText()

    def setText(self, testo: str) -> None:
        self.setCurrentText(testo)

    def nomi(self) -> list[str]:
        """I modelli installati in Ollama (non quelli in fondo all'elenco «da scaricare»)."""
        return [self.itemText(i) for i in range(self.count()) if not self.da_scaricare(i)]

    def da_scaricare(self, indice: int) -> bool:
        return bool(self.itemData(indice, self.RUOLO_DA_SCARICARE))

    def imposta_elenco(self, modelli: list[ModelloOllama | str], da_scaricare: list[str] = ()) -> None:
        """Riempie l'elenco senza toccare quello che c'è scritto nel campo (e senza far credere che sia cambiato).
        `da_scaricare`: modelli che non sono in Ollama ma Call Bridge Translator sa scaricare; stanno in fondo, segnati, e
        sceglierne uno apre la finestra per scaricarlo e provarlo."""
        from .catalogo_modelli import verificato_da_call_bridge
        scritto = self.currentText()
        self.blockSignals(True)
        try:
            self.clear()
            for modello in modelli:
                if isinstance(modello, str):
                    modello = ModelloOllama(modello)
                self.addItem(modello.nome, modello.nome)
                riga = self.count() - 1
                dimensione = dimensione_leggibile(modello.dimensione)
                self.setItemData(riga, dimensione, self.RUOLO_DIMENSIONE)
                dettagli = [d for d in (f"{modello.parametri} parametri" if modello.parametri else "",
                                        _t('{dimensione} su disco', dimensione=dimensione) if dimensione else "",
                                        _t("verificato da Call Bridge Translator") if verificato_da_call_bridge(modello.nome)
                                        else _t("verificato solo da Ollama")) if d]
                self.setItemData(riga, " · ".join([modello.nome, *dettagli]), Qt.ItemDataRole.ToolTipRole)
            for nome in da_scaricare:
                self.addItem(nome, nome)
                riga = self.count() - 1
                self.setItemData(riga, True, self.RUOLO_DA_SCARICARE)
                self.setItemData(riga, "☁ " + _t("da scaricare"), self.RUOLO_DIMENSIONE)
                self.setItemData(riga, " · ".join([nome, _t("da scaricare"), _t("verificato da Call Bridge Translator")
                                                   if verificato_da_call_bridge(nome) else
                                                   _t("verificato solo da Ollama")]), Qt.ItemDataRole.ToolTipRole)
            # Aprendo l'elenco deve essere evidenziato il modello scritto nel campo, non il primo in ordine alfabetico.
            self.setCurrentIndex(self.findText(scritto, Qt.MatchFlag.MatchFixedString))
            self.setEditText(scritto)
        finally:
            self.blockSignals(False)

    def larghezza_elenco(self) -> int:
        """Quanto deve essere largo l'elenco aperto perché ogni nome si legga intero accanto alla sua dimensione."""
        vista, delegato = self.view(), self.itemDelegate()
        opzione = QStyleOptionViewItem()
        opzione.initFrom(vista)
        voci = [delegato.sizeHint(opzione, self.model().index(i, 0)).width() for i in range(self.count())]
        bordi = 2 * vista.frameWidth() + vista.verticalScrollBar().sizeHint().width() + 2 * _DelegatoModelli.MARGINE
        return max(voci, default=0) + bordi

    def eventFilter(self, oggetto, evento):
        completamento = self.completer()
        if completamento is not None and oggetto is completamento.popup() and evento.type() == QEvent.Type.Show:
            schermo = self.screen()
            voluta = self.larghezza_elenco()
            if schermo is not None:
                voluta = min(voluta, schermo.availableGeometry().width() - 40)
            oggetto.setMinimumWidth(max(voluta, self.width()))
        return super().eventFilter(oggetto, evento)

    def showPopup(self) -> None:
        # Banco 1.13.3: alla prima apertura la larghezza si misurava prima che il riquadro avesse il suo stile
        # (carattere più grande) e i nomi tornavano tagliati. Lo stile va messo prima, e dopo l'apertura il
        # riquadro si allarga davvero se Qt l'ha fatto più stretto, restando dentro lo schermo.
        riquadro = self.view().window()
        if not riquadro.styleSheet():
            riquadro.setStyleSheet(STILE_RIQUADRO_TENDINA)
        self.view().ensurePolished()
        voluta = self.larghezza_elenco()
        schermo = self.screen()
        area = schermo.availableGeometry() if schermo is not None else None
        if area is not None:
            voluta = min(voluta, area.width() - 40)
        voluta = max(voluta, self.width())
        self.view().setMinimumWidth(voluta - 2 * riquadro.contentsMargins().left())
        # Banco 1.13.4: dopo un riavvio con una finestra d'avviso aperta Qt rifaceva il riquadro largo quanto il
        # campo dopo l'apertura. Una larghezza minima sul riquadro stesso non si può più stringere, e si ricontrolla
        # appena Qt ha finito di sistemarlo.
        riquadro.setMinimumWidth(voluta)
        super().showPopup()
        self._allarga_riquadro(voluta, area)
        QTimer.singleShot(0, lambda: self.view().isVisible() and self._allarga_riquadro(voluta, area))

    def _allarga_riquadro(self, voluta: int, area) -> None:
        riquadro = self.view().window()
        if riquadro.width() < voluta:
            riquadro.resize(voluta, riquadro.height())
        if area is not None and riquadro.geometry().right() > area.right():
            riquadro.move(max(area.left(), area.right() - riquadro.width()), riquadro.y())

    def keyPressEvent(self, e):
        # Invio conferma il nome scritto: non deve arrivare al pulsante Salva e chiudere la finestra a metà scelta.
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not e.modifiers() & ~Qt.KeyboardModifier.KeypadModifier:
            self.lineEdit().editingFinished.emit()
            e.accept()
            return
        super().keyPressEvent(e)


class TendinaVoci(QComboBox):
    """Voce ElevenLabs: si sceglie per nome tra quelle del tuo account, oppure si incolla l'ID a mano.
    Il valore (text/setText) è sempre l'ID della voce, che è quello che serve alla sintesi."""

    def __init__(self, attuale: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setItemDelegate(QStyledItemDelegate(self))
        tendina_scorrevole(self)
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.lineEdit().setPlaceholderText(_t("Scegli dall'elenco o incolla l'ID della voce"))
        suggerimenti = QCompleter(self.model(), self)
        suggerimenti.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        suggerimenti.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        suggerimenti.setFilterMode(Qt.MatchFlag.MatchContains)
        suggerimenti.popup().setStyleSheet(tema_corrente().STILE_SUGGERIMENTI_TENDINA)
        self.setCompleter(suggerimenti)
        self.setText(attuale)

    @staticmethod
    def etichetta(voce: VoceElevenLabs) -> str:
        categoria = CATEGORIE_VOCI.get(voce.categoria, voce.categoria)
        return f"{voce.nome} ({categoria})" if categoria else voce.nome

    def text(self) -> str:
        scritto = self.currentText().strip()
        indice = self.findText(scritto, Qt.MatchFlag.MatchFixedString)
        return self.itemData(indice) if indice >= 0 else scritto

    def setText(self, ident: str) -> None:
        indice = self.findData(ident)
        if indice >= 0:
            self.setCurrentIndex(indice)
        else:
            self.setCurrentIndex(-1)
            self.setEditText(ident)

    def ids(self) -> list[str]:
        return [self.itemData(i) for i in range(self.count())]

    def imposta_elenco(self, voci: list[VoceElevenLabs]) -> None:
        """Riempie l'elenco tenendo la voce scelta: se il suo ID è in elenco, nel campo compare il nome."""
        scelta = self.text()
        self.blockSignals(True)
        try:
            self.clear()
            for voce in voci:
                self.addItem(self.etichetta(voce), voce.id)
                self.setItemData(self.count() - 1, f"ID {voce.id}", Qt.ItemDataRole.ToolTipRole)
            self.setText(scelta)
        finally:
            self.blockSignals(False)

    def keyPressEvent(self, e):
        # Invio conferma la scelta: non deve arrivare al pulsante Salva.
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not e.modifiers() & ~Qt.KeyboardModifier.KeypadModifier:
            e.accept()
            return
        super().keyPressEvent(e)


def _tipo_errore_voci(errore: Exception) -> str:
    """Perché l'elenco delle voci non è arrivato: "bloccato" (guardia di rete), "chiave" (rifiutata),
    "risposta" (non è l'elenco atteso) oppure "rete" (nessuna risposta)."""
    causa = getattr(errore, "reason", None)
    if any(type(e).__name__ == "ConnessioneBloccata" for e in (errore, causa)):
        return "bloccato"
    if isinstance(errore, ErroreElevenLabs):
        return {"altro": "risposta"}.get(errore.tipo, errore.tipo)
    if isinstance(errore, urllib.error.HTTPError):
        return "chiave" if errore.code in (401, 403) else "risposta"
    if isinstance(errore, (ValueError, AttributeError, TypeError)):
        return "risposta"
    return "rete"


class _EsitoModelli(QObject):
    # Emesso dal thread che interroga Ollama: Qt lo consegna nel thread dell'interfaccia.
    pronto = Signal(int, object, str)


class _SegnaliScaricamento(QObject):
    avanzamento = Signal(str, object)     # (testo, frazione 0-1 o None)
    fine = Signal(str, bool, str, float)  # (modello, riuscito, testo, secondi)


class _EsitoAggiornamento(QObject):
    # Emesso dal thread del controllo aggiornamenti: (fase, versione o None, messaggio)
    pronto = Signal(str, object, str)


class SelettoreFile(QWidget):
    def __init__(self, percorso: str, segnaposto: str, titolo: str, filtro: str, cartella: str = "",
                 parent: QWidget | None = None):
        super().__init__(parent)
        self._titolo, self._filtro, self._cartella = titolo, filtro, cartella
        self.campo = QLineEdit(percorso)
        self.campo.setPlaceholderText(segnaposto)
        self.pulsante = QPushButton(_t("Sfoglia…"))
        self.pulsante.clicked.connect(self._sfoglia)
        riga = QHBoxLayout(self)
        riga.setContentsMargins(0, 0, 0, 0)
        riga.setSpacing(8)
        riga.addWidget(self.campo, 1)
        riga.addWidget(self.pulsante)

    def percorso(self) -> str:
        return self.campo.text().strip()

    def _sfoglia(self) -> None:
        partenza = os.path.dirname(self.percorso()) or self._cartella
        scelto, _ = QFileDialog.getOpenFileName(self, self._titolo, partenza, self._filtro)
        if scelto:
            self.campo.setText(os.path.normpath(scelto))


class _Pagina(QWidget):
    """Una scheda: etichette a sinistra, campi a destra, note d'aiuto sotto il campo a cui si riferiscono."""

    RIENTRO_CASELLA = Casella.LATO + Casella.STACCO
    ALTEZZA_CAMPO = 34
    LARGHEZZA_NOMINALE = 642

    def __init__(self):
        super().__init__()
        self._griglia = QGridLayout(self)
        self._griglia.setContentsMargins(24, 22, 24, 22)
        self._griglia.setHorizontalSpacing(16)
        self._griglia.setVerticalSpacing(10)
        self._griglia.setColumnMinimumWidth(0, 150)
        self._griglia.setColumnStretch(1, 1)
        self._riga = 0
        self._campi: dict[int, bool] = {}   # righe con un campo (altezza minima), per rimetterla quando riappaiono

    def _altezza_necessaria(self) -> int:
        # Le note vanno a capo: l'altezza vera dipende dalla larghezza, e Qt da solo la sottostima
        # (le righe finirebbero schiacciate quando compare un avviso).
        contenitore = self.parentWidget()
        larghezza = contenitore.width() if contenitore is not None and contenitore.width() > 300 else self.LARGHEZZA_NOMINALE
        if self._griglia.hasHeightForWidth():
            return self._griglia.totalHeightForWidth(larghezza)
        return self._griglia.totalSizeHint().height()

    def sizeHint(self) -> QSize:
        return QSize(self.LARGHEZZA_NOMINALE, self._altezza_necessaria())

    def minimumSizeHint(self) -> QSize:
        return QSize(self._griglia.totalMinimumSize().width(), self._altezza_necessaria())

    def campo(self, etichetta: str, widget: QWidget) -> QLabel:
        nome = QLabel(etichetta)
        nome.setObjectName("etichetta")
        self._griglia.addWidget(nome, self._riga, 0)
        self._griglia.addWidget(widget, self._riga, 1)
        self._griglia.setRowMinimumHeight(self._riga, self.ALTEZZA_CAMPO)
        self._campi[self._riga] = True
        self._riga += 1
        return nome

    def mostra_riga(self, widget: QWidget, visibile: bool) -> None:
        """Mostra o nasconde una riga (etichetta e campo, o una nota) senza lasciare il buco della sua altezza."""
        indice = self._griglia.indexOf(widget)
        if indice < 0:
            return
        riga = self._griglia.getItemPosition(indice)[0]
        for colonna in range(self._griglia.columnCount()):
            elemento = self._griglia.itemAtPosition(riga, colonna)
            if elemento is not None and elemento.widget() is not None:
                elemento.widget().setVisible(visibile)
        if self._griglia.rowMinimumHeight(riga) or visibile:
            self._griglia.setRowMinimumHeight(riga, self.ALTEZZA_CAMPO if visibile and self._campi.get(riga) else 0)

    def intera(self, widget: QWidget) -> None:
        self._griglia.addWidget(widget, self._riga, 0, 1, 2)
        self._riga += 1

    def nota(self, testo: str, nome: str = "aiuto", sotto: str = "campo") -> QLabel:
        """sotto: "campo" (colonna dei campi), "casella" (allineata al testo di una casella) o "tutto"."""
        nota = QLabel(testo)
        nota.setObjectName(nome)
        nota.setWordWrap(True)
        if sotto == "campo":
            self._griglia.addWidget(nota, self._riga, 1)
        else:
            nota.setContentsMargins(self.RIENTRO_CASELLA if sotto == "casella" else 0, 0, 0, 0)
            self._griglia.addWidget(nota, self._riga, 0, 1, 2)
        self._riga += 1
        return nota

    def sezione(self, testo: str) -> None:
        titolo = QLabel(testo)
        titolo.setObjectName("sezione")
        self.stacco(4)
        self.intera(titolo)

    def stacco(self, pixel: int = 8) -> None:
        self._griglia.setRowMinimumHeight(self._riga, pixel)
        self._riga += 1

    def chiudi(self) -> "_Pagina":
        self._griglia.setRowStretch(self._riga, 1)
        return self


class _Scorrevole(QScrollArea):
    """Contiene una scheda. Su uno schermo grande è alta quanto la scheda e non scorre; su uno schermo piccolo
    (portatile 1366x768, VM) la finestra si può accorciare per non coprire la barra, e la scheda scorre."""

    ALTEZZA_MINIMA = 160

    def __init__(self, pagina: QWidget):
        super().__init__()
        self.pagina = pagina
        self.setObjectName("scorrevole")
        # Larghezza decisa qui e non da Qt: con setWidgetResizable la scheda non scenderebbe sotto la sua
        # larghezza minima e i campi finirebbero tagliati a destra.
        self.setWidgetResizable(False)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setWidget(pagina)
        self.viewport().setObjectName("scorrevole_vista")
        self.setStyleSheet("QScrollArea#scorrevole, QWidget#scorrevole_vista { background: transparent; border: none; }")
        self.viewport().setAutoFillBackground(False)
        pagina.setAutoFillBackground(False)
        pagina.installEventFilter(self)

    def eventFilter(self, oggetto, evento):
        if oggetto is self.pagina and evento.type() == QEvent.Type.LayoutRequest:
            self._adatta()
            self.updateGeometry()
        return super().eventFilter(oggetto, evento)

    def resizeEvent(self, evento):
        super().resizeEvent(evento)
        self._adatta()

    def _adatta(self) -> None:
        vista = self.viewport()
        self.pagina.resize(vista.width(), max(vista.height(), self.pagina.sizeHint().height()))

    def sizeHint(self) -> QSize:
        return self.pagina.sizeHint()

    def minimumSizeHint(self) -> QSize:
        return QSize(self.pagina.minimumSizeHint().width(), self.ALTEZZA_MINIMA)


def _affianca(*widget: QWidget) -> QWidget:
    contenitore = QWidget()
    riga = QHBoxLayout(contenitore)
    riga.setContentsMargins(0, 0, 0, 0)
    riga.setSpacing(10)
    for w in widget:
        riga.addWidget(w, 1 if isinstance(w, (QLabel, QSlider)) else 0)
    return contenitore



class _PulsanteLargo(QPushButton):
    """Pulsante che non si stringe mai sotto il più lungo dei testi che mostra («Aggiorna» e «Cerco…»), così la
    riga non si muove e nessuna lingua lo taglia con «…» (banco 1.13.1: curdo sorani). La misura si rifà ogni volta
    col carattere del momento: quello delle lingue da destra o delle scritture indiane arriva dopo la costruzione."""

    def __init__(self, testo: str, *altri: str):
        super().__init__(testo)
        self._testi = (testo, *altri)

    def sizeHint(self) -> QSize:
        base = super().sizeHint()
        metriche = self.fontMetrics()
        extra = max(metriche.horizontalAdvance(t) for t in self._testi) - metriche.horizontalAdvance(self.text())
        return QSize(base.width() + max(extra, 0), base.height())

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

class FinestraImpostazioni(QDialog):
    salvate = Signal(object)
    # Lingua dell'interfaccia scelta nella tendina (codice già risolto): chi apre la finestra la applica subito a
    # tutto il programma. Si emette anche con Annulla, per tornare a quella di prima.
    lingua_in_prova = Signal(str)
    # Facoltativo: collegato a BarraSottotitoli.applica mostra opacità e dimensione mentre si regolano.
    anteprima_aspetto = Signal(object)

    DISTANZA_DALLA_BARRA = 14
    ALTEZZA_PREFERITA = 640

    def __init__(self, imp: Impostazioni, parent: QWidget | None = None, *, valori: Impostazioni | None = None,
                 lingua_all_apertura: str | None = None):
        """`valori`: quelli da mostrare nei campi se diversi dalle impostazioni in vigore (la finestra rifatta in
        un'altra lingua tiene le modifiche non ancora salvate). `lingua_all_apertura`: dove torna Annulla."""
        super().__init__(parent)
        from . import tema
        self.setWindowTitle(_t("Impostazioni di Call Bridge Translator"))
        self.setStyleSheet(tema.FOGLIO_STILE)
        self.lingua_all_apertura = lingua_all_apertura or interfaccia.lingua()
        self.sostituita = False   # rifatta in un'altra lingua: chiudere questa non annulla niente
        self.setMinimumWidth(680)
        if parent is not None:
            # La barra sta sempre in primo piano: senza, con la barra visibile nelle catture copriva Salva e
            # Annulla (prova 1.12.2 sul portatile). Anche questa finestra sta sopra, finché è aperta.
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self._imp = valori or imp
        self._gia_mostrata = False
        self._stato_chiavi: dict[str, QLabel] = {}
        self._avvisi_cloud: list[QLabel] = []

        self.tab = QTabWidget()
        for titolo, crea in ((_t("Audio"), self._tab_audio), (_t("Lingue"), self._tab_lingue),
                             (_t("Motori"), self._tab_motori), (_t("Voce"), self._tab_voce),
                             (_t("Privacy"), self._tab_privacy), (_t("Aspetto"), self._tab_aspetto),
                             (_t("Interprete"), self._tab_interprete), (_t("Resoconti"), self._tab_resoconti)):
            self.tab.addTab(_Scorrevole(crea()), titolo)

        self.errore_salvataggio = QLabel("")
        self.errore_salvataggio.setStyleSheet(f"color: {ROSSO}; font-size: 12px;")
        # Banco 1.13.2: un errore lungo finiva tagliato contro «Annulla». Va a capo.
        self.errore_salvataggio.setWordWrap(True)
        self.pulsante_annulla = QPushButton(_t("Annulla"))
        self.pulsante_annulla.clicked.connect(self.reject)
        self.pulsante_salva = QPushButton(_t("Salva"))
        self.pulsante_salva.setObjectName("primario")
        self.pulsante_salva.setDefault(True)
        self.pulsante_salva.clicked.connect(self._salva)
        pulsanti = QHBoxLayout()
        pulsanti.setSpacing(8)
        # Facoltativo: compare solo quando c'è il link (vb/caffe.LINK_CAFFE).
        from . import caffe
        self.pulsante_caffe = QPushButton("☕ " + _t("Offri un caffè allo sviluppatore"))
        self.pulsante_caffe.setObjectName("collegamento")
        self.pulsante_caffe.setFlat(True)
        self.pulsante_caffe.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pulsante_caffe.setToolTip(_t("Si apre nel browser. È facoltativo: Call Bridge Translator resta gratuito."))
        self.pulsante_caffe.setAutoDefault(False)
        self.pulsante_caffe.clicked.connect(caffe.apri_caffe)
        self.pulsante_caffe.setVisible(caffe.c_e_il_caffe())
        pulsanti.addWidget(self.pulsante_caffe)
        pulsanti.addWidget(self.errore_salvataggio, 1)
        pulsanti.addWidget(self.pulsante_annulla)
        pulsanti.addWidget(self.pulsante_salva)

        disposizione = QVBoxLayout(self)
        disposizione.setContentsMargins(18, 14, 18, 16)
        disposizione.setSpacing(14)
        disposizione.addWidget(self.tab)
        disposizione.addLayout(pulsanti)

        self.solo_locale.toggled.connect(self._applica_regole)
        self.consenso_clonazione.toggled.connect(self._consenso_prima)
        self.consenso_clonazione.toggled.connect(self._applica_regole)
        self.consenso_clonazione.toggled.connect(self._consenso_cambiato)
        self.motore_traduzione.currentIndexChanged.connect(self._aggiorna_avvisi)
        self.motore_voce.currentIndexChanged.connect(self._aggiorna_avvisi)
        self.indirizzo_ollama.textChanged.connect(self._aggiorna_avvisi)
        self.indirizzo_ollama.editingFinished.connect(self._indirizzo_modificato)
        self.modello_ollama.currentTextChanged.connect(self._modello_cambiato)
        self.modello_ollama.lineEdit().editingFinished.connect(self._verifica_modello)
        self.modello_ollama.activated.connect(self._scelto_dalla_tendina)
        if not os.environ.get("VB_SENZA_DISPOSITIVI"):  # nei test niente rete: la ricerca si prova a parte
            QTimer.singleShot(0, self.cerca_modelli)
            if not self.solo_locale.isChecked() and leggi_chiave("elevenlabs"):
                QTimer.singleShot(0, lambda: self.cerca_voci(automatica=True))
        self.motore_voce.currentIndexChanged.connect(self._motore_voce_cambiato)
        self.lingua_interfaccia.currentIndexChanged.connect(self._lingua_interfaccia_cambiata)
        self.solo_locale.toggled.connect(self._spiega_voci)
        self._spiega_voci()
        self.microfono_virtuale.currentIndexChanged.connect(self._aggiorna_avvisi)
        self.modalita_interprete.toggled.connect(self._aggiorna_avvisi)
        self.cattura_loro.currentIndexChanged.connect(self._aggiorna_avvisi)
        self.fonte_call.currentIndexChanged.connect(self._aggiorna_avvisi)
        self.uscita_cuffie.currentIndexChanged.connect(self._aggiorna_avvisi)
        self.uscita_chiamata.currentIndexChanged.connect(self._aggiorna_avvisi)
        self.mia_lingua.currentIndexChanged.connect(self._aggiorna_avvisi)
        self.lingua_interlocutore.currentIndexChanged.connect(self._aggiorna_avvisi)
        self.tasto_parla.keySequenceChanged.connect(self._aggiorna_avvisi)
        self._applica_regole()

    # ---- schede

    def _tab_audio(self) -> QWidget:
        ingressi, uscite = dispositivi_audio()
        self._uscite_presenti = set(uscite)
        assente = _t("(non collegato)")
        self.microfono = Tendina({"": PREDEFINITO, **{n: n for n in ingressi}}, self._imp.microfono, assente)
        self.uscita_chiamata = Tendina({"": PREDEFINITO, **{n: n for n in uscite}}, self._imp.uscita_chiamata, assente)
        self.microfono_virtuale = Tendina(uscite, self._imp.microfono_virtuale, _t("(non trovato)"))
        self.tasto_parla = QKeySequenceEdit(QKeySequence(self._imp.tasto_parla))
        self.tasto_parla.setMaximumSequenceLength(1)
        self.modalita_tasto = Tendina(imp_mod.MODALITA_TASTO, self._imp.modalita_tasto)
        pagina = _Pagina()
        pagina.campo(_t("Il mio microfono"), self.microfono)
        pagina.campo(_t("Audio della chiamata"), self.uscita_chiamata)
        # Nota diventata suggerimento (1.12): la pagina deve restare senza barra di scorrimento.
        self.uscita_chiamata.setToolTip(_t("Il dispositivo da cui senti Zoom o Teams: viene catturato in loopback (WASAPI)."))
        pagina.campo(_t("Microfono virtuale"), self.microfono_virtuale)
        pagina.nota(_t("In Zoom o Teams scegli come microfono «CABLE Output»: lì arriva la tua voce tradotta."))
        self.avviso_cavo = pagina.nota("", "avviso")
        pagina.campo(_t("Tasto per parlare"), self.tasto_parla)
        self.avviso_tasto = pagina.nota(
            _t("Combinazione non supportata: serve un solo tasto (lettera, numero, F1-F24, Spazio…), "
            "anche insieme a Ctrl, Alt, Maiusc o Win."), "avviso")
        pagina.campo(_t("Modalità tasto"), self.modalita_tasto)
        pagina.nota(_t("Il tasto è registrato con l'API ufficiale di Windows: Call Bridge Translator non vede mai gli altri tasti."))
        self.voce_diretta = Casella(_t("Voce diretta: senza tasto la mia voce va nella call così com'è"),
                                    self._imp.voce_diretta)
        self.voce_sottofondo = Casella(_t("Voce in sottofondo: col tasto premuto la mia voce resta bassa sotto la traduzione"),
                                       self._imp.voce_sottofondo)
        self.volume_sottofondo = QSlider(Qt.Orientation.Horizontal)
        self.volume_sottofondo.setRange(5, 50)
        self.volume_sottofondo.setValue(min(50, max(5, self._imp.volume_sottofondo)))
        self.volume_sottofondo.setEnabled(self._imp.voce_sottofondo)
        self.voce_diretta.setToolTip(_t("Per le call miste: chi parla la tua lingua ti sente subito. "
                                     "Col tasto premuto la tua voce si abbassa e passa quella tradotta."))
        self.voce_sottofondo.setToolTip(_t("Chi ascolta sente il tono della tua voce sotto la traduzione, "
                                        "come un interprete in TV."))
        pagina.intera(self.voce_diretta)
        pagina.intera(self.voce_sottofondo)
        riga_sottofondo = self._con_valore(self.volume_sottofondo, "{} %")
        etichetta_sottofondo = pagina.campo(_t("Volume del sottofondo"), riga_sottofondo)
        for parte in (riga_sottofondo, etichetta_sottofondo):
            parte.setEnabled(self._imp.voce_sottofondo)
            self.voce_sottofondo.toggled.connect(parte.setEnabled)
        self.cancella_eco = Casella(_t("Cancellazione dell'eco: uso le casse, non le cuffie"), self._imp.cancella_eco)
        self.cancella_eco.setToolTip(_t("Con le casse il microfono risente la call: tenendo premuto il tasto mentre "
                                     "l'altro parla, la sua voce verrebbe tradotta come se fosse tua. Questo filtro "
                                     "la toglie. Con le cuffie non serve: lascialo spento (aggiunge 0,15 s)."))
        pagina.intera(self.cancella_eco)
        return pagina.chiudi()

    def _tab_interprete(self) -> QWidget:
        ingressi, uscite = dispositivi_audio()
        self._ingressi_presenti = set(ingressi)
        assente = _t("(non collegato)")
        self.modalita_interprete = Casella(_t("Fammi sentire l'interlocutore nella mia lingua, in cuffia"),
                                           self._imp.modalita_interprete)
        self.cattura_loro = Tendina(ingressi, self._imp.cattura_loro, _t("(non trovato)"))
        self.uscita_cuffie = Tendina({"": PREDEFINITO, **{n: n for n in uscite}}, self._imp.uscita_cuffie, assente)
        self.volume_originale = QSlider(Qt.Orientation.Horizontal)
        self.volume_originale.setRange(0, 100)
        self.volume_originale.setValue(self._imp.volume_originale)
        from .cattura_processo import NOMI_PROGRAMMI
        self.fonte_call = Tendina({"cavo": _t("Dal secondo cavo virtuale (come sempre)"),
                                   "programma": _t("Dal programma della call, senza cavo (nuovo)")},
                                  "programma" if self._imp.cattura_programma else "cavo")
        self.programma_call = Tendina(NOMI_PROGRAMMI, self._imp.programma_call)
        self.fonte_call.setToolTip(_t("«Dal programma»: Call Bridge Translator ascolta solo Zoom, Teams o il programma scelto, "
                                   "senza Hi-Fi Cable. In Zoom l'altoparlante resta le tue cuffie: l'originale lo "
                                   "suona Zoom, abbassato al volume dell'originale. Vale anche senza interprete "
                                   "(i sottotitoli non sentono più gli altri suoni del PC). Serve Windows 10 2004 o "
                                   "più recente; se non va, Call Bridge Translator torna al cavo da solo."))


        pagina = _Pagina()
        pagina.intera(self.modalita_interprete)
        pagina.nota(_t("Una voce nella tua lingua (Piper, sempre locale) ti dice la traduzione frase per frase, con "
                    "l'originale sotto a volume basso. Serve un secondo cavo virtuale (VB-Audio Hi-Fi Cable, gratuito, "
                    "oppure VB-Cable A+B): in Zoom o Teams l'altoparlante diventa «… (VB-Audio Hi-Fi Cable)», così la call la senti solo attraverso Call Bridge Translator. "
                    "«Audio della chiamata» (scheda Audio) non si usa più."), sotto="casella")
        pagina.campo(_t("Prendo la call"), self.fonte_call)
        pagina.campo(_t("Programma della call"), self.programma_call)
        pagina.campo(_t("Audio della call (2° cavo)"), self.cattura_loro)
        pagina.nota(_t("Il capo di registrazione del secondo cavo: «… (VB-Audio Hi-Fi Cable)» (con A+B «… (VB-Audio Cable A)»)."))
        pagina.campo(_t("Le mie cuffie"), self.uscita_cuffie)
        pagina.nota(_t("Dove senti la voce tradotta e l'originale. Mai un cavo virtuale."))
        pagina.campo(_t("Volume dell'originale"), self._con_valore(self.volume_originale, "{} %"))
        pagina.nota(_t("Quanto resta della voce originale sotto la traduzione; mentre la voce tradotta parla scende ancora."))
        self.avviso_interprete = pagina.nota("", "avviso", "tutto")
        return pagina.chiudi()

    @staticmethod
    def _testo_nota_coppia() -> str:
        return _t("Tu parli nella tua lingua e loro ti sentono nella loro. "
                  "Quello che dicono loro lo leggi nei sottotitoli. Sulla barra, «IT | EN» inverte la coppia.")

    def _aggiorna_coppia(self) -> None:
        """I testi che nominano il pulsante delle lingue seguono le tendine subito, prima del Salva."""
        mia = self.mia_lingua.currentData() or "it"
        loro = self.lingua_interlocutore.currentData() or "en"
        self.nota_coppia.setText(interfaccia.con_coppia(self._testo_nota_coppia(), mia, loro))
        casella = getattr(self, "caselle_barra", {}).get("lingue")
        if casella is not None:
            casella.setText(interfaccia.con_coppia(imp_mod.ELEMENTI_BARRA["lingue"], mia, loro))

    def _tab_lingue(self) -> QWidget:
        elenco = elenco_con_livello()   # «Portoghese (sperimentale)»: sotto 9 frasi giuste su 10, o non misurata
        self.mia_lingua = Tendina(elenco, self._imp.mia_lingua)
        self.lingua_interlocutore = Tendina(elenco, self._imp.lingua_interlocutore)
        self.rileva_lingua_auto = Casella(_t("Rileva automaticamente la lingua di chi parla"), self._imp.rileva_lingua_auto)
        self.lingua_interfaccia = TendinaLingue(scelte_lingua_interfaccia(), self._imp.lingua_interfaccia)
        self.sottotitoli_provvisori = Tendina(imp_mod.SOTTOTITOLI_PROVVISORI, self._imp.sottotitoli_provvisori)
        self.ambito = Tendina(imp_mod.AMBITI, self._imp.ambito)

        pagina = _Pagina()
        pagina.campo(_t("La mia lingua"), self.mia_lingua)
        pagina.campo(_t("Lingua dell'interlocutore"), self.lingua_interlocutore)
        self.avviso_lingue = pagina.nota(_t("Le due lingue coincidono: non c'è niente da tradurre."), "avviso")
        self.nota_coppia = pagina.nota(self._testo_nota_coppia())
        # Cosa funziona davvero con la coppia scelta (vb/lingue.py): una lingua non passa per equivalente.
        self.livello_lingue = pagina.nota("", "aiuto")
        pagina.campo(_t("Tipo di call"), self.ambito)
        pagina.nota(_t("Adatta il traduttore alle tue call. Generale va bene per tutti; Informatica e sicurezza conosce i termini di quel lavoro."))
        pagina.stacco()
        pagina.intera(self.rileva_lingua_auto)
        pagina.stacco()
        pagina.campo(_t("Sottotitoli provvisori"), self.sottotitoli_provvisori)
        pagina.nota(_t("Accesi vedi la frase mentre l'altro parla, ma con una scheda piccola quella finita arriva più "
                    "tardi. Spenti la vedi solo a frase finita, prima."))
        pagina.stacco()
        pagina.campo(_t("Lingua dell'interfaccia"), self.lingua_interfaccia)
        pagina.nota(_t("Menu, pulsanti e messaggi di Call Bridge Translator. Non cambia le lingue della call. "
                       "Si vede subito: Salva la tiene, Annulla torna a quella di prima."), "aiuto")
        # Onestà sulle traduzioni dei menu (vb/interfaccia.AFFIDABILI): si dice quali non ha ancora visto un madrelingua.
        self.nota_lingua_solo_menu = pagina.nota(_t("Call Bridge Translator non riconosce questa lingua nelle call: in questa lingua sono tradotti solo menu e messaggi."), "avviso")
        self.nota_lingua_da_rivedere = pagina.nota(_t("Questa lingua è tradotta con l'intelligenza artificiale e non è ancora stata rivista da un madrelingua: qualche testo può suonare strano."), "avviso")
        self._aggiorna_nota_lingua_interfaccia()
        return pagina.chiudi()

    def _aggiorna_nota_lingua_interfaccia(self) -> None:
        codice = interfaccia.lingua_per(self.lingua_interfaccia.currentData() or "")
        self.nota_lingua_da_rivedere.setVisible(interfaccia.da_rivedere(codice))
        self.nota_lingua_solo_menu.setVisible(interfaccia.solo_menu(codice))

    def _tab_motori(self) -> QWidget:
        self.modello_whisper = Tendina(imp_mod.MODELLI_WHISPER, self._imp.modello_whisper)
        self.whisper_su_gpu = Casella(_t("Usa la GPU NVIDIA (CUDA) se presente"), self._imp.whisper_su_gpu)
        self.whisper_precisione = Tendina(imp_mod.PRECISIONI_WHISPER, self._imp.whisper_precisione)
        self.motore_traduzione = Tendina(imp_mod.MOTORI_TRADUZIONE, self._imp.motore_traduzione)
        self.modello_ollama = TendinaModelli(self._imp.modello_ollama)
        self.pulsante_aggiorna_modelli = _PulsanteLargo(self.TESTO_AGGIORNA, self.TESTO_CERCA)
        self.pulsante_aggiorna_modelli.setToolTip(_t("Rilegge da Ollama l'elenco dei modelli installati"))
        self.pulsante_aggiorna_modelli.clicked.connect(self.cerca_modelli)
        # Modelli più capaci per chi ha una scheda grande, scaricati e verificati dall'app (vb/finestra_modelli).
        self.pulsante_altri_modelli = _PulsanteLargo(_t("Altri modelli…"))
        self.pulsante_altri_modelli.setToolTip(_t("Scarica un modello di traduzione verificato, anche più capace"))
        self.pulsante_altri_modelli.clicked.connect(self.apri_modelli_verificati)
        self._esito_modelli = _EsitoModelli(self)
        self._esito_modelli.pronto.connect(self._modelli_trovati)
        self._ricerca_modelli = 0
        self._indirizzo_cercato = ""
        self._modelli_noti: list[str] = []  # nomi letti da Ollama all'ultima ricerca riuscita
        self._modello_mancante = False  # la nota sotto il campo sta dicendo «non è installato»
        self.indirizzo_ollama = QLineEdit(self._imp.indirizzo_ollama)
        # Una riga sola per la chiave del traduttore cloud scelto (Claude, OpenAI, DeepL o Google): la scheda è piena.
        # Con Ollama scelto mostra quella di Claude, il cloud di sempre.
        self.pulsante_chiave_claude = QPushButton(_t("Chiave Claude API…"))
        self.pulsante_chiave_cloud = self.pulsante_chiave_claude
        self.stato_chiave_claude = QLabel()
        self.stato_chiave_cloud = self.stato_chiave_claude
        for servizio in imp_mod.TRADUTTORI_CLOUD.values():
            self._stato_chiavi[servizio] = self.stato_chiave_cloud
        self.pulsante_chiave_cloud.clicked.connect(lambda: self._chiedi_chiave(self._servizio_cloud()))
        # Modello del traduttore cloud (Claude e OpenAI): letto con la tua chiave da Aggiorna, o scritto a mano.
        self._modelli_cloud_scelti = dict(self._imp.modelli_cloud or {})
        self._elenchi_cloud: dict[str, list[str]] = {}
        self._motore_cloud_mostrato = ""
        self.modello_cloud = QComboBox()
        self.modello_cloud.setEditable(True)
        self.modello_cloud.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.modello_cloud.setItemDelegate(QStyledItemDelegate(self.modello_cloud))
        self.pulsante_aggiorna_cloud = _PulsanteLargo(self.TESTO_AGGIORNA, self.TESTO_CERCA)
        self.pulsante_aggiorna_cloud.setToolTip(_t("Legge con la tua chiave i modelli che puoi usare"))
        self.pulsante_aggiorna_cloud.clicked.connect(self.cerca_modelli_cloud)
        self._esito_cloud = _EsitoModelli(self)
        self._esito_cloud.pronto.connect(self._modelli_cloud_trovati)
        self._ricerca_cloud = 0
        self.motore_traduzione.currentIndexChanged.connect(self._mostra_chiave_cloud)
        self._mostra_chiave_cloud()
        self.usa_glossario = Casella(_t("Usa il glossario dei termini tecnici"), self._imp.usa_glossario)
        self.pulsante_glossario = QPushButton(_t("Apri glossario"))
        self.pulsante_glossario.clicked.connect(self._apri_glossario)

        pagina = _Pagina()
        pagina.campo(_t("Riconoscimento vocale"), self.modello_whisper)
        self.modello_whisper.setToolTip(_t("Modello Whisper: più è grande, più è preciso e lento. Senza scheda video "
                                        "resta su small; con una scheda da 4 GB o più va bene large-v3-turbo."))
        pagina.campo("", self.whisper_su_gpu)
        pagina.campo(_t("Precisione di Whisper"), self.whisper_precisione)
        # La scheda Motori è piena: la spiegazione sta nel suggerimento (passandoci sopra col mouse).
        self.whisper_precisione.setToolTip(_t("Compressa usa circa metà della memoria video e sbaglia quasi come la "
                                           "piena. Automatica la sceglie sotto i 6 GB."))
        pagina.stacco()
        pagina.campo(_t("Traduzione"), self.motore_traduzione)
        self.avviso_cloud = self._nota_cloud(pagina)
        riga_modello = QWidget()
        disposizione_modello = QHBoxLayout(riga_modello)
        disposizione_modello.setContentsMargins(0, 0, 0, 0)
        disposizione_modello.setSpacing(10)
        disposizione_modello.addWidget(self.modello_ollama, 1)
        disposizione_modello.addWidget(self.pulsante_aggiorna_modelli)
        disposizione_modello.addWidget(self.pulsante_altri_modelli)
        pagina.campo(_t("Modello Ollama"), riga_modello)
        self.stato_modelli = pagina.nota("")  # compare solo quando c'è qualcosa da dire
        self.stato_modelli.hide()
        # Scaricamento dalla tendina: cosa manca, il pulsante e poi la barra di avanzamento, proprio qui sotto.
        self.riga_scaricamento = QWidget()
        colonna = QVBoxLayout(self.riga_scaricamento)
        colonna.setContentsMargins(0, 0, 0, 0)
        colonna.setSpacing(4)
        sopra = QHBoxLayout()
        self.testo_scaricamento = QLabel("")
        self.testo_scaricamento.setWordWrap(True)
        self.pulsante_scarica = QPushButton(_t("Scarica e prova"))
        self.pulsante_scarica.clicked.connect(lambda: self.scarica_dalla_tendina())
        sopra.addWidget(self.testo_scaricamento, 1)
        sopra.addWidget(self.pulsante_scarica)
        colonna.addLayout(sopra)
        self.barra_scaricamento = QProgressBar()
        self.barra_scaricamento.hide()
        colonna.addWidget(self.barra_scaricamento)
        self._segnali_scaricamento = _SegnaliScaricamento(self)
        self._segnali_scaricamento.avanzamento.connect(self._avanza_scaricamento)
        self._segnali_scaricamento.fine.connect(self._fine_scaricamento)
        self._scaricamento_in_corso = ""
        self._da_scaricare = ""
        pagina.campo("", self.riga_scaricamento)
        pagina.mostra_riga(self.riga_scaricamento, False)
        pagina.campo(_t("Indirizzo Ollama"), self.indirizzo_ollama)
        self.avviso_ollama = pagina.nota("", "avviso")
        # Con un traduttore cloud i campi di Ollama spariscono e compaiono chiave e modello del servizio scelto.
        self._riga_chiave_cloud = _affianca(self.stato_chiave_cloud, self.pulsante_chiave_cloud)
        pagina.campo(_t("Chiave del servizio"), self._riga_chiave_cloud)
        self.nota_chiavi = pagina.nota(_t("Le chiavi stanno nel Gestore credenziali di Windows, mai nel file delle "
                                          "impostazioni."))
        self._riga_modello_cloud = QWidget()
        disposizione_cloud = QHBoxLayout(self._riga_modello_cloud)
        disposizione_cloud.setContentsMargins(0, 0, 0, 0)
        disposizione_cloud.setSpacing(10)
        disposizione_cloud.addWidget(self.modello_cloud, 1)
        disposizione_cloud.addWidget(self.pulsante_aggiorna_cloud)
        pagina.campo(_t("Modello del servizio"), self._riga_modello_cloud)
        self.stato_modello_cloud = pagina.nota("")
        self.nota_cosa_esce = pagina.nota(_t("Restano su questo PC il riconoscimento della voce (Whisper) e la voce "
                                             "in uscita, se è locale (scheda Voce). Esce dal PC solo il testo delle "
                                             "frasi da tradurre, verso il servizio scelto."))
        self._pagina_motori = pagina
        pagina.stacco()
        pagina.campo(_t("Glossario"), _affianca(self.usa_glossario, QLabel(""), self.pulsante_glossario))
        pagina.nota(_t("Il glossario aiuta: nomi e sigle del tuo lavoro scritti lì vengono riconosciuti meglio e restano scritti giusti. Quelli che inizi con ! sono riservati: non vanno mai al cloud."))
        self._mostra_modello_cloud()
        self._mostra_righe_traduzione()
        return pagina.chiudi()

    def _tab_voce(self) -> QWidget:
        self.motore_voce = Tendina(imp_mod.MOTORI_VOCE, self._imp.motore_voce)
        voci = str(imp_mod.cartella_dati() / "voci")
        self.voce_piper_en = SelettoreFile(self._imp.voce_piper_en, _t("File .onnx, es. en_US-lessac-medium.onnx"),
                                           _t("Voce Piper per l'inglese"), _t("Voci Piper (*.onnx)"), voci)
        self.voce_piper_it = SelettoreFile(self._imp.voce_piper_it, _t("File .onnx, es. it_IT-paola-medium.onnx"),
                                           _t("Voce Piper per l'italiano"), _t("Voci Piper (*.onnx)"), voci)
        self.stato_campione = QLabel()
        self.pulsante_campione = QPushButton(_t("Scegli file…"))
        self.pulsante_campione.setToolTip(_t("File WAV di 10-30 secondi della tua voce"))
        self.pulsante_campione.clicked.connect(self._scegli_campione)
        self.pulsante_elimina_campione = QPushButton(_t("Elimina campione"))
        self.pulsante_elimina_campione.clicked.connect(self._elimina_campione)
        self.consenso_clonazione = Casella(_t("Il campione è la mia voce (o ho il consenso scritto della persona)"),
                                           self._imp.consenso_clonazione)
        self.voce_elevenlabs = TendinaVoci(self._imp.voce_elevenlabs)
        self.voce_elevenlabs.activated.connect(self._voce_elevenlabs_scelta)
        self._voce_scelta_ora = False
        self.pulsante_aggiorna_voci = _PulsanteLargo(self.TESTO_AGGIORNA, self.TESTO_CERCA)
        self.pulsante_aggiorna_voci.setToolTip(_t("Legge da ElevenLabs le voci del tuo account"))
        self.pulsante_aggiorna_voci.clicked.connect(self.cerca_voci)
        self._esito_voci = _EsitoModelli(self)
        self._esito_voci.pronto.connect(self._voci_trovate)
        self._ricerca_voci = 0
        self.pulsante_chiave_elevenlabs = QPushButton(_t("Chiave ElevenLabs…"))
        self.stato_chiave_elevenlabs = self._riga_chiave("elevenlabs", self.pulsante_chiave_elevenlabs)

        pagina = _Pagina()
        pagina.campo(_t("Voce in uscita"), self.motore_voce)
        self.avviso_cloud_voce = self._nota_cloud(pagina)
        # Perché la voce ElevenLabs è grigia, in chiaro sotto la tendina (prova 1.12.1: «si capisce poco»).
        self.perche_voce_grigia = pagina.nota("", "avviso")
        self.perche_voce_grigia.hide()
        pagina.campo(_t("Voce Piper inglese"), self.voce_piper_en)
        pagina.campo(_t("Voce Piper italiana"), self.voce_piper_it)
        pagina.nota(_t("Le scarica la configurazione guidata (o «python installer/scarica_voci_piper.py»)."))
        pagina.sezione(_t("La mia voce"))
        pagina.campo(_t("Campione voce"), _affianca(self.stato_campione, self.pulsante_campione,
                                                self.pulsante_elimina_campione))
        self.avviso_campione = pagina.nota("", "avviso")
        pagina.intera(self.consenso_clonazione)
        pagina.nota(_t("La voce è un dato biometrico: il WAV resta su questo PC, cifrato con DPAPI e legato al tuo "
                    "account (l'originale puoi cancellarlo). Senza consenso la clonazione resta spenta."), sotto="casella")
        pagina.campo(_t("Chiave ElevenLabs"), _affianca(self.stato_chiave_elevenlabs, self.pulsante_chiave_elevenlabs))
        riga_voce = QWidget()
        disposizione_voce = QHBoxLayout(riga_voce)
        disposizione_voce.setContentsMargins(0, 0, 0, 0)
        disposizione_voce.setSpacing(10)
        disposizione_voce.addWidget(self.voce_elevenlabs, 1)
        disposizione_voce.addWidget(self.pulsante_aggiorna_voci)
        pagina.campo(_t("Voce ElevenLabs"), riga_voce)
        self.stato_voci = pagina.nota("")  # compare solo quando c'è qualcosa da dire
        self.stato_voci.hide()
        self._aggiorna_stato_campione()
        return pagina.chiudi()

    def _tab_resoconti(self) -> QWidget:
        self.resoconto_call = Casella(_t("Crea un resoconto di ogni call: chi ha parlato, quando, cosa ha detto e "
                                      "un riassunto"), self._imp.resoconto_call)
        self.giorni_resoconti = tendina_scorrevole(QComboBox())
        for giorni, testo in ((7, "dopo 7 giorni"), (30, "dopo 30 giorni"), (90, "dopo 90 giorni"),
                              (365, _t("dopo un anno")), (0, "mai")):
            self.giorni_resoconti.addItem(testo, giorni)
        indice = self.giorni_resoconti.findData(self._imp.giorni_resoconti)
        if indice < 0:   # un numero scritto a mano in impostazioni.json: lo si tiene
            self.giorni_resoconti.addItem(_t('dopo {giorni_resoconti} giorni', giorni_resoconti=self._imp.giorni_resoconti), self._imp.giorni_resoconti)
            indice = self.giorni_resoconti.count() - 1
        self.giorni_resoconti.setCurrentIndex(indice)
        # Il resoconto si accende e spegne anche dalla barra: con questa finestra aperta la casella la segue
        # (salvando non deve tornare come all'apertura, come per il Muto).
        segnale = getattr(self.parent(), "resoconto_scelto", None)
        if segnale is not None:
            segnale.connect(self.resoconto_call.setChecked)
        self.pulsante_resoconti = QPushButton(_t("Apri cartella resoconti"))
        self.pulsante_resoconti.clicked.connect(self._apri_resoconti)

        # Le trascrizioni stavano in Privacy (1.12.1: lì serviva posto per il Blocco di Internet).
        self.salva_trascrizioni = Casella(_t("Salva le trascrizioni delle chiamate"), self._imp.salva_trascrizioni)
        pagina = _Pagina()
        pagina.intera(self.salva_trascrizioni)
        pagina.nota(_t("Spento di default. Se lo attivi, le trovi in %APPDATA%\\CallBridgeTranslator\\trascrizioni; "
                    "nel log non finisce mai il contenuto delle frasi."), sotto="casella")
        pagina.stacco()
        pagina.intera(self.resoconto_call)
        pagina.nota(_t("Spento di default: dentro c'è tutto quello che si è detto. Un file Markdown per call, con l'ora "
                    "di ogni frase, chi l'ha detta (tu o loro), l'originale e la traduzione."), sotto="casella")
        pagina.nota(_t("La call finisce dopo 10 minuti senza frasi o quando chiudi la barra. Allora il riassunto (in "
                    "breve, punti salienti, decisioni, cose da fare) lo fa il motore della traduzione: con Ollama "
                    "resta su questo PC; con Claude il testo esce con IP, host, utenti ed email mascherati. Si fa a "
                    "call finita, così non rallenta la traduzione."), sotto="casella")
        pagina.stacco()
        pagina.campo(_t("Cancella i resoconti"), self.giorni_resoconti)
        pagina.campo(_t("Dove sono"), self.pulsante_resoconti)
        pagina.nota(_t("In %LOCALAPPDATA%\\CallBridgeTranslator\\resoconti, solo su questo PC. Il riassunto è un aiuto: "
                    "controllalo sulla trascrizione prima di usarlo in una mail o in un rapporto."))
        return pagina.chiudi()

    def _tab_privacy(self) -> QWidget:
        self.solo_locale = Casella(_t("Solo locale: nessun audio o testo esce da questo PC"), self._imp.solo_locale)
        self.maschera_dati_sensibili = Casella(
            _t("Proteggi IP, hostname, utenti, email e hash dal cloud"), self._imp.maschera_dati_sensibili)
        self.verifica_cifre = Casella(_t("Blocca le frasi in cui numeri, date o orari non coincidono"), self._imp.verifica_cifre)
        self.conferma_cifre_capite = Casella(_t("Fammi confermare le cifre capite prima di dirle"),
                                             self._imp.conferma_cifre_capite)
        self.nascondi_in_condivisione = Casella(_t("Nascondi la barra nelle condivisioni e registrazioni dello schermo"),
                                                self._imp.nascondi_in_condivisione)

        # Spazi di 5 px invece di 8: dalla 1.12.1 qui c'è anche il Blocco di Internet e la scheda non deve scorrere.
        pagina = _Pagina()
        pagina.intera(self.solo_locale)
        pagina.nota(_t("Attivo di default. Spegnilo solo per chiamate personali o con un servizio approvato dall'azienda."),
                    sotto="casella")
        self.avviso_cloud_privacy = self._nota_cloud(pagina, sotto="casella")
        pagina.stacco(5)
        pagina.intera(self.maschera_dati_sensibili)
        self.aiuto_maschera = pagina.nota("", sotto="casella")
        pagina.stacco(5)
        pagina.intera(self.verifica_cifre)
        pagina.nota(_t("La frase resta ferma sulla barra finché non scegli Invia o Scarta."), sotto="casella")
        pagina.stacco(5)
        pagina.intera(self.conferma_cifre_capite)
        pagina.nota(_t("Se Whisper sente male un numero, la traduzione lo ripete giusto e nessun controllo se ne accorge. "
                    "Con questa opzione ogni frase con cifre ti mostra cosa ha capito e aspetta Invia."), sotto="casella")
        pagina.stacco(5)
        pagina.intera(self.nascondi_in_condivisione)
        pagina.nota(_t("Tu la vedi, chi guarda il tuo schermo condiviso no: sulla barra passano frasi e dati della call."),
                    sotto="casella")
        pagina.stacco(5)
        self._riga_firewall(pagina)
        self.pulsante_aggiornamenti = QPushButton(_t("Controlla aggiornamenti"))
        self.pulsante_aggiornamenti.clicked.connect(self._controlla_aggiornamenti)
        self.pulsante_installa_aggiornamento = QPushButton(_t("Scarica e installa"))
        self.pulsante_installa_aggiornamento.clicked.connect(self._installa_aggiornamento)
        self.pulsante_installa_aggiornamento.hide()
        riga = QWidget()
        disposizione = QHBoxLayout(riga)
        disposizione.setContentsMargins(0, 0, 0, 0)
        disposizione.addWidget(self.pulsante_aggiornamenti)
        disposizione.addWidget(self.pulsante_installa_aggiornamento)
        pagina.intera(riga)
        self.stato_aggiornamento = QLabel(_t("Solo con firma e impronta verificate, e dopo il tuo clic."))
        self.stato_aggiornamento.setObjectName("aiuto")
        self.stato_aggiornamento.setWordWrap(True)
        disposizione.insertWidget(2, self.stato_aggiornamento, 1)
        self._esito_aggiornamento = _EsitoAggiornamento(self)
        self._esito_aggiornamento.pronto.connect(self._aggiornamento_pronto)
        self._versione_nuova = None
        return pagina.chiudi()

    # ---- blocco di Internet (regola del firewall di Windows, vb/regola_firewall.py)

    def _riga_firewall(self, pagina) -> None:
        self.pulsante_firewall = QPushButton(_t("Attiva il blocco"))
        self.pulsante_firewall.clicked.connect(self._cambia_firewall)
        self.stato_firewall = QLabel("")
        self.stato_firewall.setObjectName("aiuto")
        self.stato_firewall.setWordWrap(True)
        riga = QWidget()
        disposizione = QHBoxLayout(riga)
        disposizione.setContentsMargins(0, 0, 0, 0)
        disposizione.addWidget(self.pulsante_firewall)
        disposizione.addWidget(self.stato_firewall, 1)
        pagina.campo(_t("Blocco di Internet"), riga)
        pagina.nota(_t("Se lo attivi, Call Bridge Translator non può più collegarsi a Internet e tutto resta sul PC. Non "
                    "funzionano la voce e la traduzione nel cloud né il controllo degli aggiornamenti. Consiglio: "
                    "attivalo dopo aver finito le prime prove."), sotto="tutto")
        self._firewall_attivo = None
        self._esito_firewall = _EsitoAggiornamento(self)
        self._esito_firewall.pronto.connect(self._firewall_pronto)
        from vb import regola_firewall
        if not regola_firewall.disponibile():
            self.pulsante_firewall.setEnabled(False)
            self.stato_firewall.setText(_t("Solo su Windows, con Call Bridge Translator installato dal setup."))
            return
        self._lavoro_firewall("leggi", regola_firewall.presente, _t("Controllo…"))

    def _lavoro_firewall(self, fase: str, lavoro, attesa: str) -> None:
        esito = self._esito_firewall
        self.pulsante_firewall.setEnabled(False)
        self.stato_firewall.setText(attesa)

        def corpo():
            try:
                risultato = lavoro()
            except Exception:  # noqa: BLE001
                risultato = None
            try:
                esito.pronto.emit(fase, risultato, "")
            except RuntimeError:   # finestra chiusa
                pass

        threading.Thread(target=corpo, daemon=True, name=f"firewall-{fase}").start()

    def _cambia_firewall(self) -> None:
        from vb import regola_firewall
        attiva = not self._firewall_attivo
        self._lavoro_firewall("cambia", lambda: (regola_firewall.cambia(attiva), regola_firewall.presente()),
                              _t("Windows ti chiede il permesso…"))

    def _firewall_pronto(self, fase: str, risultato, _messaggio: str) -> None:
        from vb import regola_firewall
        if fase == "cambia":
            codice, presente = risultato if risultato else (regola_firewall.ERRORE, None)
        else:
            codice, presente = regola_firewall.FATTO, risultato
        self._firewall_attivo = presente
        self.pulsante_firewall.setEnabled(presente is not None)
        self.pulsante_firewall.setText(_t("Togli il blocco") if presente else _t("Attiva il blocco"))
        if codice == regola_firewall.NEGATO:
            testo = _t("Permesso non dato: non è cambiato niente.")
        elif codice != regola_firewall.FATTO:
            testo = _t("Non riuscito: i dettagli sono nel registro.")
        elif presente is None:
            testo = _t("Non riesco a leggere lo stato del firewall.")
        elif presente:
            testo = _t("Attivo: Call Bridge Translator non esce su Internet.")
        else:
            testo = _t("Spento.")
        self.stato_firewall.setText(testo)

    def _lancia_aggiornamento(self, fase: str, lavoro) -> None:
        esito = self._esito_aggiornamento
        self.pulsante_aggiornamenti.setEnabled(False)
        self.pulsante_installa_aggiornamento.setEnabled(False)

        def corpo():
            from vb.aggiornamento import AggiornamentoRifiutato
            try:
                risultato, messaggio = lavoro(), ""
            except AggiornamentoRifiutato as e:
                risultato, messaggio = None, str(e)
            except Exception as e:  # noqa: BLE001
                risultato, messaggio = None, _t('non riuscito ({name__})', name__=type(e).__name__)
            try:
                esito.pronto.emit(fase, risultato, messaggio)
            except RuntimeError:   # finestra chiusa
                pass

        threading.Thread(target=corpo, daemon=True, name=f"aggiornamento-{fase}").start()

    def _controlla_aggiornamenti(self) -> None:
        from vb import aggiornamento
        self.stato_aggiornamento.setText(_t("Controllo…"))
        self._lancia_aggiornamento("cerca", aggiornamento.cerca)

    def _installa_aggiornamento(self) -> None:
        from vb import aggiornamento
        v = self._versione_nuova
        if v is None:
            return
        self.stato_aggiornamento.setText(_t("Scarico la {versione} e controllo l'impronta…", versione=v.versione))

        def lavoro():
            percorso = aggiornamento.scarica_e_verifica(v)
            aggiornamento.avvia_setup(percorso, v)
            return v
        self._lancia_aggiornamento("installa", lavoro)

    def _aggiornamento_pronto(self, fase: str, risultato, messaggio: str) -> None:
        self.pulsante_aggiornamenti.setEnabled(True)
        self.pulsante_installa_aggiornamento.setEnabled(True)
        if messaggio:
            self.stato_aggiornamento.setText(_t('Aggiornamento: {messaggio}.', messaggio=messaggio))
            self.pulsante_installa_aggiornamento.hide()
            return
        if fase == "cerca":
            self._versione_nuova = risultato
            if risultato is None:
                self.stato_aggiornamento.setText(_t("Call Bridge Translator è aggiornato."))
                self.pulsante_installa_aggiornamento.hide()
            else:
                self.stato_aggiornamento.setText(_t("C'è la versione {versione}, con firma verificata. Il setup chiude la barra e la riapre alla fine.", versione=risultato.versione))
                self.pulsante_installa_aggiornamento.show()
        else:
            self.stato_aggiornamento.setText(_t('Setup della {versione} avviato (impronta verificata).', versione=risultato.versione))
            self.pulsante_installa_aggiornamento.hide()

    def _tab_aspetto(self) -> QWidget:
        self.opacita = QSlider(Qt.Orientation.Horizontal)
        self.opacita.setRange(40, 100)
        self.opacita.setValue(self._imp.opacita)
        self.dimensione_testo = QSlider(Qt.Orientation.Horizontal)
        self.dimensione_testo.setRange(11, 28)
        self.dimensione_testo.setValue(self._imp.dimensione_testo)
        self.mostra_originale = Casella(_t("Mostra anche la frase originale sotto la traduzione"), self._imp.mostra_originale)
        self.mostra_tempi = Casella(_t("Mostra i tempi di risposta sulla barra"), self._imp.mostra_tempi)

        self.opacita.valueChanged.connect(self._anteprima_aspetto)
        self.dimensione_testo.valueChanged.connect(self._anteprima_aspetto)
        self.mostra_originale.toggled.connect(self._anteprima_aspetto)
        self.mostra_tempi.toggled.connect(self._anteprima_aspetto)
        # Comandi della barra: una casella per comando, in due colonne. Spenta = nascosto, la funzione resta.
        self.caselle_barra: dict[str, Casella] = {}
        griglia_barra = QWidget()
        griglia = QGridLayout(griglia_barra)
        griglia.setContentsMargins(0, 0, 0, 0)
        griglia.setHorizontalSpacing(18)
        for i, (chiave, nome) in enumerate(imp_mod.ELEMENTI_BARRA.items()):
            casella = Casella(nome, chiave not in self._imp.barra_nascosti)
            casella.toggled.connect(self._anteprima_aspetto)
            self.caselle_barra[chiave] = casella
            griglia.addWidget(casella, i // 2, i % 2)

        pagina = _Pagina()
        pagina.campo(_t("Opacità della barra"), self._con_valore(self.opacita, "{} %"))
        pagina.campo(_t("Dimensione del testo"), self._con_valore(self.dimensione_testo, "{} px"))
        pagina.stacco()
        pagina.intera(self.mostra_originale)
        pagina.stacco()
        pagina.intera(self.mostra_tempi)
        pagina.nota(_t("Secondi dalla fine della frase al sottotitolo tradotto (chi parla nella call) o alla tua voce "
                    "tradotta nella call. Ambra sopra i 3 secondi; passa il mouse per il dettaglio."), sotto="casella")
        pagina.sezione(_t("Mostra sulla barra"))
        pagina.intera(griglia_barra)
        pagina.nota(_t("Un comando nascosto continua a funzionare com'è impostato. Il livello «tu» resta sempre: verde "
                    "se la tua voce va nella call, barrato col Muto. Le Impostazioni si aprono anche col tasto destro "
                    "sulla barra."))
        return pagina.chiudi()

    def _nascosti_scelti(self) -> list[str]:
        return [k for k, c in self.caselle_barra.items() if not c.isChecked()]

    def _anteprima_aspetto(self) -> None:
        self.anteprima_aspetto.emit(replace(
            self._imp, opacita=self.opacita.value(), dimensione_testo=self.dimensione_testo.value(),
            mostra_originale=self.mostra_originale.isChecked(), mostra_tempi=self.mostra_tempi.isChecked(),
            barra_nascosti=self._nascosti_scelti()))

    # ---- pezzi riusati dalle schede

    @staticmethod
    def _con_valore(cursore: QSlider, formato: str) -> QWidget:
        valore = QLabel(formato.format(cursore.value()))
        valore.setObjectName("valore")
        valore.setMinimumWidth(48)
        valore.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        cursore.valueChanged.connect(lambda v: valore.setText(formato.format(v)))
        contenitore = QWidget()
        riga = QHBoxLayout(contenitore)
        riga.setContentsMargins(0, 0, 0, 0)
        riga.setSpacing(12)
        riga.addWidget(cursore, 1)
        riga.addWidget(valore)
        return contenitore

    def _nota_cloud(self, pagina: _Pagina, sotto: str = "campo") -> QLabel:
        nota = pagina.nota("", "avviso", sotto)
        self._avvisi_cloud.append(nota)
        return nota

    def _servizio_cloud(self) -> str:
        return imp_mod.TRADUTTORI_CLOUD.get(self.motore_traduzione.currentData(), "anthropic")

    def _mostra_chiave_cloud(self, *_a) -> None:
        servizio = self._servizio_cloud()
        testi = {"anthropic": _t("Chiave Claude API…"), "openai": _t("Chiave OpenAI…"), "deepl": _t("Chiave DeepL…"),
                 "google": _t("Chiave Google Cloud…")}
        self.pulsante_chiave_cloud.setText(testi[servizio])
        self._aggiorna_stato_chiave(servizio)
        if hasattr(self, "_pagina_motori"):
            self._mostra_modello_cloud()
            self._mostra_righe_traduzione()

    def _mostra_righe_traduzione(self) -> None:
        """La scheda cambia col traduttore scelto: Ollama (modello e indirizzo) oppure il servizio cloud (chiave,
        modello se ne ha più d'uno, cosa esce dal PC). Si vede subito; Salva lo rende definitivo."""
        pagina, motore = self._pagina_motori, self.motore_traduzione.currentData()
        locale = motore not in imp_mod.TRADUTTORI_CLOUD
        for widget in (self.modello_ollama.parentWidget(), self.indirizzo_ollama):
            pagina.mostra_riga(widget, locale)
        if locale:
            self.stato_modelli.setVisible(bool(self.stato_modelli.text()))
            self.avviso_ollama.setVisible(bool(self.avviso_ollama.text()))
        else:
            self.stato_modelli.hide()
            self.avviso_ollama.hide()
        for widget in (self._riga_chiave_cloud, self.nota_chiavi, self.nota_cosa_esce):
            pagina.mostra_riga(widget, not locale)
        con_modelli = motore in imp_mod.MODELLI_CLOUD_PREDEFINITI
        pagina.mostra_riga(self._riga_modello_cloud, con_modelli)
        self.stato_modello_cloud.setVisible(con_modelli and bool(self.stato_modello_cloud.text()))

    def _ricorda_modello_cloud(self) -> None:
        motore = self._motore_cloud_mostrato
        if motore in imp_mod.MODELLI_CLOUD_PREDEFINITI:
            scritto = self.modello_cloud_scritto()
            if scritto and scritto != imp_mod.MODELLI_CLOUD_PREDEFINITI[motore]:
                self._modelli_cloud_scelti[motore] = scritto
            else:
                self._modelli_cloud_scelti.pop(motore, None)

    def _mostra_modello_cloud(self) -> None:
        """Nella tendina del modello: l'elenco letto per QUEL servizio e il modello scelto (o il predefinito)."""
        self._ricorda_modello_cloud()
        motore = self.motore_traduzione.currentData()
        self._motore_cloud_mostrato = motore
        if motore not in imp_mod.MODELLI_CLOUD_PREDEFINITI:
            return
        predefinito = imp_mod.MODELLI_CLOUD_PREDEFINITI[motore]
        scelto = self._modelli_cloud_scelti.get(motore) or predefinito
        nomi = self._elenchi_cloud.get(motore) or [predefinito]
        if predefinito not in nomi:
            nomi = [predefinito, *nomi]
        self.modello_cloud.blockSignals(True)
        self.modello_cloud.clear()
        for nome in nomi:
            self.modello_cloud.addItem(_t("{modello} (consigliato: il più veloce)", modello=nome)
                                       if nome == predefinito else nome, nome)
        indice = self.modello_cloud.findData(scelto)
        if indice >= 0:
            self.modello_cloud.setCurrentIndex(indice)
            self.modello_cloud.setEditText(scelto)
        else:
            self.modello_cloud.setEditText(scelto)
        self.modello_cloud.blockSignals(False)
        if motore not in self._elenchi_cloud:
            self._stato_cloud(_t("Premi Aggiorna per leggere con la tua chiave i modelli che puoi usare."), False)
        else:
            self._stato_cloud("", False)

    def modello_cloud_scritto(self) -> str:
        indice = self.modello_cloud.currentIndex()
        testo = self.modello_cloud.currentText().strip()
        if indice >= 0 and testo == self.modello_cloud.itemText(indice):
            return self.modello_cloud.itemData(indice) or testo
        return testo

    def _stato_cloud(self, testo: str, avviso: bool) -> None:
        self.stato_modello_cloud.setText(testo)
        self.stato_modello_cloud.setObjectName("avviso" if avviso else "aiuto")
        self.stato_modello_cloud.style().unpolish(self.stato_modello_cloud)
        self.stato_modello_cloud.style().polish(self.stato_modello_cloud)
        self.stato_modello_cloud.setVisible(bool(testo) and not self._riga_modello_cloud.isHidden())

    def cerca_modelli_cloud(self) -> None:
        """Chiede al servizio scelto i modelli che la tua chiave può usare. Mai in «solo locale» e mai senza chiave;
        la guardia di rete apre solo l'host di quel servizio, per questa sola lettura."""
        from .traduttori_cloud import elenco_modelli_cloud
        self._ricerca_cloud += 1
        motore = self.motore_traduzione.currentData()
        if motore not in imp_mod.MODELLI_CLOUD_PREDEFINITI:
            return
        if self.solo_locale.isChecked():
            self._stato_cloud(_t("«Solo locale» è attivo: Call Bridge Translator non contatta il servizio."), True)
            return
        servizio = imp_mod.TRADUTTORI_CLOUD[motore]
        chiave = leggi_chiave(servizio)
        if not chiave:
            self._stato_cloud(_t("Inserisci prima la chiave del servizio."), True)
            return
        self.pulsante_aggiorna_cloud.setEnabled(False)
        self.pulsante_aggiorna_cloud.setText(self.TESTO_CERCA)
        numero, esito = self._ricerca_cloud, self._esito_cloud

        def lavoro():
            try:
                with GUARDIA.consenti_provider(motore):
                    nomi, errore = elenco_modelli_cloud(motore, chiave), ""
            except Exception as e:  # noqa: BLE001 - chiave rifiutata, rete assente, risposta strana
                nomi, errore = None, str(e) if getattr(e, "tipo", "") else type(e).__name__
                log.warning("elenco modelli %s non letto (%s)", motore, type(e).__name__)
            try:
                esito.pronto.emit(numero, (motore, nomi), errore)
            except RuntimeError:  # finestra già chiusa
                pass

        threading.Thread(target=lavoro, daemon=True, name="modelli-cloud").start()

    def _modelli_cloud_trovati(self, numero: int, risultato, errore: str) -> None:
        if numero != self._ricerca_cloud:
            return
        self.pulsante_aggiorna_cloud.setEnabled(True)
        self.pulsante_aggiorna_cloud.setText(self.TESTO_AGGIORNA)
        motore, nomi = risultato
        if nomi is None:
            self._stato_cloud(errore if " " in errore else _t("Il servizio non ha risposto: controlla la connessione "
                                                              "e premi di nuovo Aggiorna."), True)
            return
        if not nomi:
            self._stato_cloud(_t("Con questa chiave non risulta nessun modello adatto: resta il consigliato."), True)
            return
        self._elenchi_cloud[motore] = nomi
        if self.motore_traduzione.currentData() == motore:
            self._mostra_modello_cloud()
        self._stato_cloud(_t("{n} modelli disponibili con la tua chiave. Il consigliato è il più veloce per le call.",
                             n=len(nomi)), False)

    def _riga_chiave(self, servizio: str, pulsante: QPushButton) -> QLabel:
        stato = QLabel()
        self._stato_chiavi[servizio] = stato
        pulsante.clicked.connect(lambda: self._chiedi_chiave(servizio))
        self._aggiorna_stato_chiave(servizio)
        return stato

    # ---- chiavi API e glossario

    def _chiedi_chiave(self, servizio: str) -> None:
        richiesta = QInputDialog(self)
        richiesta.setWindowTitle(_t('Chiave {valore}', valore=SERVIZI[servizio]))
        richiesta.setLabelText(_t("Incolla la chiave. Lascia il campo vuoto per rimuoverla."))
        richiesta.setTextEchoMode(QLineEdit.EchoMode.Password)
        richiesta.setOkButtonText(_t("Salva"))
        richiesta.setCancelButtonText(_t("Annulla"))
        if richiesta.exec() == QDialog.DialogCode.Accepted:
            scritta = richiesta.textValue().strip()
            salvata = imposta_chiave(servizio, scritta)
            self._aggiorna_stato_chiave(servizio, fallita=not salvata)
            if servizio == "elevenlabs" and salvata:
                self.cerca_voci()  # chiave nuova (o tolta): l'elenco delle voci va riletto
                if scritta and not scritta.startswith("sk_"):
                    # Solo un avviso: se ElevenLabs cambiasse formato, la chiave resta salvata e si prova lo stesso.
                    self._stato_voci(_t("Attenzione: le chiavi ElevenLabs iniziano con «sk_». Questa no: forse è l'ID "
                                     "della chiave. Su elevenlabs.io › API Keys copia la chiave vera."), True)
        richiesta.deleteLater()

    def _aggiorna_stato_chiave(self, servizio: str, fallita: bool = False) -> None:
        stato = self._stato_chiavi[servizio]
        if fallita:
            stato.setText(_t("non salvata: Gestore credenziali non disponibile"))
            stato.setStyleSheet(f"color: {AMBRA};")
        else:
            stato.setText(oscura(leggi_chiave(servizio)))
            stato.setStyleSheet(f"color: {GRIGIO};")

    def _apri_resoconti(self) -> None:
        from .resoconto_call import cartella_resoconti
        cartella = cartella_resoconti()
        cartella.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(cartella)))

    def _apri_glossario(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(imp_mod.percorso_glossario())))

    # ---- campione vocale: entra solo cifrato, e nelle impostazioni non resta nemmeno il percorso

    def _scegli_campione(self) -> None:
        scelto, _ = QFileDialog.getOpenFileName(self, _t("Campione della tua voce"), "", _t("Audio WAV (*.wav)"))
        if scelto:
            self._importa_campione(scelto)

    def _importa_campione(self, percorso: str) -> None:
        try:
            protezione_dpapi.importa_campione(percorso)
        except protezione_dpapi.DPAPINonDisponibile:
            esito = _t("Cifratura disponibile solo su Windows")
        except ValueError as errore:
            esito = str(errore)
        except OSError as errore:
            esito = _t('Campione non importato: {valore}', valore=errore.strerror or errore)
        else:
            esito = ""
        self._aggiorna_stato_campione(esito)

    def _elimina_campione(self) -> None:
        try:
            protezione_dpapi.elimina_campione()
        except OSError as errore:
            self._aggiorna_stato_campione(_t('Campione non eliminato: {valore}', valore=errore.strerror or errore))
            return
        self._aggiorna_stato_campione()

    def _aggiorna_stato_campione(self, avviso: str = "") -> None:
        presente = protezione_dpapi.percorso_campione().exists()
        self.stato_campione.setText(_t("Campione cifrato presente") if presente else _t("Nessun campione"))
        self.stato_campione.setStyleSheet(f"color: {VERDE if presente else GRIGIO};")
        self.pulsante_elimina_campione.setEnabled(presente)
        self.avviso_campione.setText(avviso)
        self.avviso_campione.setVisible(bool(avviso))

    # ---- regole

    def _applica_regole(self) -> None:
        solo_locale = self.solo_locale.isChecked()
        traduzioni, voci = motori_consentiti(solo_locale, self.consenso_clonazione.isChecked())
        for chiave in imp_mod.MOTORI_TRADUZIONE:
            self.motore_traduzione.imposta_abilitata(chiave, chiave in traduzioni)
        self.motore_traduzione.ripiega()
        for chiave in imp_mod.MOTORI_VOCE:
            self.motore_voce.imposta_abilitata(chiave, chiave in voci)
        # La voce grigia dice perché (prova 1.12.1: senza consenso nessuno capiva come sbloccarla).
        indice = self.motore_voce.findData("clone_cloud")
        if indice >= 0:
            perche = "" if "clone_cloud" in voci else (
                self.SPIEGAZIONE_SOLO_LOCALE if solo_locale else
                _t("Si sblocca spuntando «Il campione è la mia voce (o ho il consenso scritto della persona)», più in basso in questa scheda."))
            self.motore_voce.setItemData(indice, perche or None, Qt.ItemDataRole.ToolTipRole)
        if hasattr(self, "perche_voce_grigia"):
            senza_consenso = not solo_locale and "clone_cloud" not in voci
            self.perche_voce_grigia.setText(_t("«La mia voce clonata con ElevenLabs (cloud)» è grigia finché non spunti «Il campione è la mia voce (o ho il consenso scritto della persona)», sotto «La mia voce». Poi scegli la voce ElevenLabs: «Voce in uscita» passa da sola a ElevenLabs.") if senza_consenso else "")
            self.perche_voce_grigia.setVisible(senza_consenso)
        self.motore_voce.ripiega("piper")

        # In solo locale non esce niente, quindi non c'è niente da mascherare: la casella si mostra attiva
        # e bloccata, e torna comunque attiva appena si riapre la porta al cloud.
        self.maschera_dati_sensibili.setEnabled(not solo_locale)
        if solo_locale:
            self.maschera_dati_sensibili.setChecked(True)
        self.aiuto_maschera.setText(
            _t("Non serve finché «solo locale» è attivo: nulla lascia il PC.") if solo_locale else
            _t("Traduzione cloud: il provider riceve solo segnaposto come [IP1] o [HOST2] e i valori veri tornano al "
            "loro posto dopo. Voce clonata cloud: deve dire i valori veri, quindi le frasi che li contengono le "
            "dice la voce locale e al cloud non arrivano. Le altre frasi le riceve in chiaro."))
        self._aggiorna_avvisi()

    def _aggiorna_avvisi(self) -> None:
        solo_locale = self.solo_locale.isChecked()
        testo = "" if solo_locale else self._testo_avviso_cloud()
        for avviso in self._avvisi_cloud:
            avviso.setText(testo)
            avviso.setVisible(bool(testo))
        indirizzo = self.indirizzo_ollama.text().strip()
        posizione = posizione_ollama(indirizzo) if indirizzo else "questo_pc"
        if posizione == "esterno":
            testo_ollama = (_t("Ollama deve stare su questo PC (127.0.0.1) o su un IP privato della rete locale: "
                            "un indirizzo esterno non è ammesso."))
        elif posizione == "rete_locale" and solo_locale:
            testo_ollama = (_t("Ollama è su un'altra macchina della rete locale: il testo delle frasi esce da questo PC "
                            "anche con «solo locale» attivo. Per tenerlo qui usa 127.0.0.1."))
        else:
            testo_ollama = ""
        self.avviso_ollama.setText(testo_ollama)
        self.avviso_ollama.setVisible(bool(testo_ollama))
        virtuale = self.microfono_virtuale.currentData()
        if virtuale not in self._uscite_presenti:
            testo_cavo = (_t("Questo dispositivo non è presente sul PC. Senza VB-CABLE la voce tradotta non arriva "
                          "alla chiamata: si installa da «Configura Call Bridge Translator» (menu Start, passo 2)."))
        elif virtuale == self.uscita_chiamata.currentData():
            testo_cavo = (_t("Il microfono virtuale non può coincidere con l'audio della chiamata: "
                          "la voce tradotta rientrerebbe nei sottotitoli come un'eco."))
        else:
            testo_cavo = ""
        self.avviso_cavo.setText(testo_cavo)
        self.avviso_cavo.setVisible(bool(testo_cavo))
        interprete = self.modalita_interprete.isChecked()
        dal_programma = self.fonte_call.currentData() == "programma"
        for campo in (self.uscita_cuffie, self.volume_originale):
            campo.setEnabled(interprete)
        self.cattura_loro.setEnabled(interprete and not dal_programma)
        self.programma_call.setEnabled(dal_programma)
        cattura = "" if dal_programma else (self.cattura_loro.currentData() or "")
        testo_interprete = "\n".join(problemi_instradamento(
            cattura, dal_programma or cattura in self._ingressi_presenti, virtuale or "",
            self.uscita_cuffie.currentData() or "",
        )) if interprete else ""
        self.avviso_interprete.setText(testo_interprete)
        self.avviso_interprete.setVisible(bool(testo_interprete))
        self.avviso_lingue.setVisible(self.mia_lingua.currentData() == self.lingua_interlocutore.currentData())
        self._aggiorna_coppia()
        self.livello_lingue.setText(descrivi_coppia(self.mia_lingua.currentData() or "it",
                                                    self.lingua_interlocutore.currentData() or "en"))
        self.avviso_tasto.setVisible(not combinazione_registrabile(self._tasti_scelti()))
        for i in range(self.tab.count()):
            # Un avviso comparso in una scheda nascosta deve comunque far crescere la finestra.
            self.pagina(i).updateGeometry()
            self.tab.widget(i).updateGeometry()
        self._cresci_se_serve()

    def _cresci_se_serve(self) -> None:
        """Un avviso nuovo allunga la scheda: la finestra cresce quanto serve, finché lo schermo lo permette.
        Oltre, la scheda scorre invece di schiacciare le righe."""
        if not self.isVisible() or self.layout() is None:
            return
        self.layout().invalidate()
        # Almeno ALTEZZA_PREFERITA: prova 1.12.1 sul portatile, la finestra si apriva alta 350 px (le schede
        # scorrono, quindi la loro altezza minima è piccola) e in ogni scheda si vedevano 3-4 righe.
        voluta = max(self.sizeHint().height(), self.ALTEZZA_PREFERITA)
        schermo = self.screen()
        if schermo is not None:
            bordi = self.frameGeometry().height() - self.height()
            voluta = min(voluta, schermo.availableGeometry().height() - bordi)
        if voluta > self.height():
            self.resize(self.width(), voluta)

    # ---- modelli Ollama ----
    # Letti a ogni uso, non una volta all'avvio: banco 1.13.1, scritti in cima alla classe restavano nella lingua
    # dell'avvio («Aggiorna» in italiano con l'interfaccia in inglese o in curdo).
    @property
    def TESTO_AGGIORNA(self) -> str:
        return _t("Aggiorna")

    @property
    def TESTO_CERCA(self) -> str:
        return _t("Cerco…")


    def _indirizzo_ollama_scritto(self) -> str:
        return self.indirizzo_ollama.text().strip() or Impostazioni().indirizzo_ollama

    def _indirizzo_modificato(self) -> None:
        # editingFinished arriva anche solo uscendo dal campo: si richiede l'elenco solo se l'indirizzo è un altro.
        if self._indirizzo_ollama_scritto() != self._indirizzo_cercato:
            self.cerca_modelli()

    def cerca_modelli(self) -> None:
        """Chiede a Ollama i modelli installati, senza bloccare la finestra."""
        indirizzo = self._indirizzo_ollama_scritto()
        self._ricerca_modelli += 1  # una risposta ancora in viaggio da qui in poi è vecchia
        self._indirizzo_cercato = indirizzo
        if posizione_ollama(indirizzo) == "esterno":
            self._fine_ricerca()
            self._dimentica_modelli()
            self._stato_modelli(_t("Indirizzo non ammesso: l'elenco si legge solo da questo PC o dalla rete locale."), True)
            return
        # Niente nota «sto cercando»: di solito Ollama risponde in un attimo e la scheda farebbe un salto.
        self.pulsante_aggiorna_modelli.setEnabled(False)
        self.pulsante_aggiorna_modelli.setText(self.TESTO_CERCA)
        numero, esito = self._ricerca_modelli, self._esito_modelli

        def lavoro():
            try:
                modelli, errore = modelli_ollama(indirizzo), ""
            except Exception as e:  # noqa: BLE001 - Ollama spento, indirizzo sbagliato, risposta strana
                modelli, errore = None, _tipo_errore_modelli(e)
            try:
                esito.pronto.emit(numero, modelli, errore)
            except RuntimeError:  # finestra già chiusa
                pass

        threading.Thread(target=lavoro, daemon=True, name="modelli-ollama").start()

    def _riempi_modelli(self, installati) -> None:
        """La tendina: prima i modelli in Ollama, poi quelli che Call Bridge Translator sa scaricare e non ci sono ancora."""
        from .catalogo_modelli import CATALOGO, SOLO_OLLAMA
        # I modelli installati con un nome fuori dalla libreria di Ollama non si propongono: non si potrebbero salvare.
        installati = [m for m in installati if imp_mod.modello_ollama_ammesso(m if isinstance(m, str) else m.nome)]
        nomi = [m if isinstance(m, str) else m.nome for m in installati]
        mancanti = [m.nome for m in (*CATALOGO, *SOLO_OLLAMA)
                    if not any(stesso_modello(m.nome, n) for n in nomi)]
        self.modello_ollama.imposta_elenco(installati, mancanti)
        self._modelli_noti = self.modello_ollama.nomi()

    def _scelto_dalla_tendina(self, indice: int) -> None:
        if indice >= 0 and self.modello_ollama.da_scaricare(indice):
            self._proponi_scaricamento(self.modello_ollama.itemText(indice))
        elif not self._scaricamento_in_corso:
            self._pagina_motori.mostra_riga(self.riga_scaricamento, False)

    def _proponi_scaricamento(self, nome: str) -> None:
        """Un modello «da scaricare» scelto dalla tendina: subito sotto, quanto pesa e il pulsante; premuto, la barra
        di avanzamento resta lì accanto alla tendina. Il modello in uso cambia solo quando è scaricato, verificato,
        provato e premi Salva."""
        from . import catalogo_modelli as cat
        if self._scaricamento_in_corso:
            return
        modello = cat.cerca(nome)
        verifica = (_t("verificato da Call Bridge Translator") if cat.verificato_da_call_bridge(nome)
                    else _t("verificato solo da Ollama"))
        peso = _t("{gb} GB da scaricare", gb=cat._gb(modello.scaricamento_gb)) if modello else ""
        libero = cat.spazio_libero_gb()
        self._da_scaricare = nome
        self.testo_scaricamento.setText(_t("☁ {modello} non è ancora su questo PC ({dettagli}).", modello=nome,
                                           dettagli=", ".join(d for d in (peso, verifica) if d)))
        self.pulsante_scarica.setEnabled(modello is None or cat.spazio_sufficiente(modello, libero))
        self.pulsante_scarica.setToolTip("" if self.pulsante_scarica.isEnabled() else
                                         _t("Spazio su disco insufficiente"))
        self.pulsante_scarica.show()
        self.barra_scaricamento.hide()
        self._pagina_motori.mostra_riga(self.riga_scaricamento, True)
        self.barra_scaricamento.hide()

    def scarica_dalla_tendina(self, lavoro=None) -> None:
        from . import catalogo_modelli as cat
        nome = self._da_scaricare
        if not nome or self._scaricamento_in_corso:
            return
        indirizzo = self._indirizzo_ollama_scritto()
        if posizione_ollama(indirizzo) == "esterno":
            self.testo_scaricamento.setText(_t("Indirizzo non ammesso: l'elenco si legge solo da questo PC o dalla rete locale."))
            return
        self._scaricamento_in_corso = nome
        self.pulsante_scarica.hide()
        self.barra_scaricamento.setRange(0, 0)
        self.barra_scaricamento.show()
        self.testo_scaricamento.setText(_t("Preparo {modello}…", modello=nome))
        segnali, lavoro = self._segnali_scaricamento, lavoro or cat.scarica_e_prova

        def corpo():
            try:
                secondi, tradotto = lavoro(indirizzo, nome, lambda t, f: segnali.avanzamento.emit(t, f))
                from .finestra_modelli import testo_provato
                esito = (nome, True, testo_provato(nome, tradotto, float(secondi)), float(secondi))
            except Exception as e:  # noqa: BLE001 - il motivo va all'utente in parole semplici
                from .certificati import spiega_errore
                from .traduzione_motori import ModelloCheRagiona
                from .verifica_ollama import ModelloManomesso, testo_modello_bloccato
                if isinstance(e, ModelloManomesso):
                    testo = testo_modello_bloccato(nome, e.esito)
                elif isinstance(e, ModelloCheRagiona):
                    testo = _t("✗ {modello} scrive il suo ragionamento invece della traduzione: non va bene per le call.",
                               modello=nome)
                else:
                    testo = _t("✗ {modello} non è pronto: {messaggio} Il modello in uso non cambia.", modello=nome,
                               messaggio=spiega_errore(e))
                esito = (nome, False, testo, 0.0)
            try:
                segnali.fine.emit(*esito)
            except RuntimeError:   # finestra già chiusa: Ollama finisce comunque di scaricare
                pass

        threading.Thread(target=corpo, daemon=True, name="scarica-dalla-tendina").start()

    def _avanza_scaricamento(self, testo: str, frazione) -> None:
        self.testo_scaricamento.setText(testo)
        if isinstance(frazione, (int, float)):
            self.barra_scaricamento.setRange(0, 1000)
            self.barra_scaricamento.setValue(int(max(0.0, min(1.0, frazione)) * 1000))
        else:
            self.barra_scaricamento.setRange(0, 0)

    def _fine_scaricamento(self, nome: str, ok: bool, testo: str, secondi: float) -> None:
        self._scaricamento_in_corso = ""
        self.barra_scaricamento.hide()
        if ok:
            # Banco 1.13.1: la riga spariva e la prova (frase tradotta e tempo) non si vedeva. Ora resta lì sotto.
            self._modello_verificato_pronto(nome, secondi, avvisa=False)
            self.testo_scaricamento.setText(testo)
            self.pulsante_scarica.hide()
            self._pagina_motori.mostra_riga(self.riga_scaricamento, True)
        else:
            self.testo_scaricamento.setText(testo)
            self.pulsante_scarica.show()

    def apri_modelli_verificati(self, pc=None, lavoro=None, nome_iniziale: str = ""):
        from .configurazione_iniziale import questo_pc
        from .finestra_modelli import FinestraModelli
        indirizzo = self._indirizzo_ollama_scritto()
        if posizione_ollama(indirizzo) == "esterno":
            self._stato_modelli(_t("Indirizzo non ammesso: l'elenco si legge solo da questo PC o dalla rete locale."), True)
            return None
        # «In uso» nella finestra è il modello salvato, non quello appena scelto nella tendina (banco 1.13.1: il 30B
        # risultava «In uso» senza Salva). Il nome scritto serve solo a mettere in evidenza quella riga.
        valori = replace(self._imp, modello_whisper=self.modello_whisper.currentData() or self._imp.modello_whisper,
                         whisper_su_gpu=self.whisper_su_gpu.isChecked())
        finestra = FinestraModelli(valori, pc or questo_pc(), indirizzo, list(self._modelli_noti), self, lavoro=lavoro,
                                   nome_iniziale=nome_iniziale or "")
        finestra.pronto.connect(self._modello_verificato_pronto)
        finestra.finished.connect(finestra.deleteLater)
        finestra.open()
        return finestra

    def _modello_verificato_pronto(self, nome: str, _secondi: float, avvisa: bool = True) -> None:
        if not self._modello_installato(nome):
            self._riempi_modelli([*self._modelli_noti, nome])
        self.modello_ollama.setText(nome)
        if avvisa:
            self._stato_modelli(_t("{modello} scaricato e verificato: diventa il modello in uso quando premi Salva.",
                                   modello=nome), False)

    def _fine_ricerca(self) -> None:
        self.pulsante_aggiorna_modelli.setText(self.TESTO_AGGIORNA)
        self.pulsante_aggiorna_modelli.setEnabled(True)

    def _dimentica_modelli(self) -> None:
        """L'elenco in tendina viene da un server che non è più quello scritto: resta solo il nome nel campo."""
        self._modelli_noti = []
        self.modello_ollama.imposta_elenco([])
        self.modello_ollama.setToolTip("")

    def _modelli_trovati(self, numero: int, modelli, errore: str) -> None:
        if numero != self._ricerca_modelli:
            return  # risposta di una ricerca vecchia (l'indirizzo è cambiato nel frattempo)
        self._fine_ricerca()
        indirizzo = self._indirizzo_cercato
        a_mano = _t("Intanto puoi scrivere il nome del modello a mano.")
        if not modelli:
            self._dimentica_modelli()
        if modelli is None and errore == "bloccato":
            self._stato_modelli(_t("La protezione di rete di Call Bridge Translator non lascia ancora passare {indirizzo}: salva, poi riapri questa finestra per leggere l'elenco. {a_mano}", indirizzo=indirizzo, a_mano=a_mano), True)
        elif modelli is None and errore == "non_ollama":
            self._stato_modelli(_t("A {indirizzo} risponde qualcosa che non sembra Ollama: controlla l'indirizzo (di solito la porta è 11434) e premi Aggiorna. {a_mano}", indirizzo=indirizzo, a_mano=a_mano), True)
        elif modelli is None:
            self._stato_modelli(_t("Ollama non risponde su {indirizzo}: avvialo (o controlla l'indirizzo) e premi Aggiorna. {a_mano}", indirizzo=indirizzo, a_mano=a_mano), True)
        elif not modelli:
            self._stato_modelli(_t("Ollama risponde ma non ha modelli installati: da PowerShell "
                                "«ollama pull qwen3:1.7b», poi Aggiorna."), True)
        else:
            self._riempi_modelli(modelli)
            quanti = _t("1 modello installato") if len(modelli) == 1 else _t('{n} modelli installati', n=len(modelli))
            self.modello_ollama.setToolTip(_t('{quanti} in Ollama ({indirizzo})', quanti=quanti, indirizzo=indirizzo))
            self._verifica_modello()

    def _modello_installato(self, nome: str) -> bool:
        return any(stesso_modello(nome, noto) for noto in self._modelli_noti)

    def _verifica_modello(self) -> None:
        """Con l'elenco di Ollama in mano, dice se il nome scritto nel campo è tra i modelli installati."""
        scritto = self.modello_ollama.text().strip()
        if scritto and not imp_mod.modello_ollama_ammesso(scritto):
            # Anche senza l'elenco di Ollama: banco 1.13.1, «hf.co/x/y» diceva solo «non è installato».
            self._stato_modelli(self._testo_nome_non_ammesso(scritto), True, errore=True)
            return
        if not self._modelli_noti:
            return  # senza elenco non c'è niente da confrontare: resta il messaggio della ricerca
        manca = bool(scritto) and not self._modello_installato(scritto)
        if manca and self.modello_ollama.findText(scritto) >= 0 and not self.riga_scaricamento.isHidden():
            # Uno dei modelli «☁ da scaricare» con la riga del pulsante già aperta qui sotto: lo dice già lei.
            self._stato_modelli("", False)
        elif manca:
            self._stato_modelli(_t("«{scritto}» non è installato in Ollama: scegline uno dall'elenco, oppure premi «Altri modelli…» per scaricarlo e provarlo.", scritto=scritto), True)
        else:
            self._stato_modelli("", False)  # l'elenco nella tendina dice già tutto
        self._modello_mancante = manca

    def _modello_cambiato(self, _testo: str) -> None:
        if not self._modelli_noti:
            return
        # isModified: il testo viene dalla tastiera e non da una scelta in elenco. Mentre si scrive l'avviso
        # può solo andare via (appena il nome è giusto); compare a fine modifica, non a ogni tasto.
        if not self.modello_ollama.lineEdit().isModified() or (
                self._modello_mancante and self._modello_installato(self.modello_ollama.text())):
            self._verifica_modello()

    def _stato_modelli(self, testo: str, avviso: bool, errore: bool = False) -> None:
        """`errore`: in rosso, per ciò che non si può salvare (banco 1.13.2: il nome non ammesso era in ambra)."""
        self._modello_mancante = False
        nome = "errore" if errore else "avviso" if avviso else "aiuto"
        if (testo == self.stato_modelli.text() and bool(testo) != self.stato_modelli.isHidden()
                and self.stato_modelli.objectName() == nome):
            return  # già così: niente ricalcolo della scheda a ogni tasto
        self.stato_modelli.setText(testo)
        self.stato_modelli.setVisible(bool(testo))
        self.stato_modelli.setObjectName(nome)
        self.stato_modelli.style().unpolish(self.stato_modelli)
        self.stato_modelli.style().polish(self.stato_modelli)
        self.pagina(2).updateGeometry()
        self._cresci_se_serve()

    # ---- voci ElevenLabs: l'elenco si legge solo fuori da «solo locale» e solo con la chiave salvata

    def _voce_elevenlabs_scelta(self, _indice: int = 0) -> None:
        """Scegliere una voce ElevenLabs vuol dire usarla. Prova 1.12.1 sul portatile: la voce era scelta ma
        «Voce in uscita» restava sulla voce di Windows, e «La mia voce clonata con ElevenLabs (cloud)» era grigia perché
        mancava il consenso: niente lo diceva."""
        self._voce_scelta_ora = True
        if self.motore_voce.abilitata("clone_cloud"):
            self.motore_voce.scegli("clone_cloud")
        elif self.solo_locale.isChecked():
            self._spiega_voci()
        else:
            self._stato_voci(_t("Per usare questa voce spunta «Il campione è la mia voce (o ho il consenso scritto della persona)» qui sopra: «Voce in uscita» passa da sola a ElevenLabs."), True)

    def _consenso_prima(self, attivo: bool) -> None:
        """Prima delle regole: togliendo il consenso la voce clonata si spegne, e lo si dice (prova 1.12.2: tornava
        a Piper in silenzio)."""
        if not attivo and self.motore_voce.currentData() == "clone_cloud":
            self._stato_voci(_t("Senza consenso la voce clonata è spenta: «Voce in uscita» torna alla voce locale (Piper). Rimetti la spunta per riaverla."), True)

    def _consenso_cambiato(self, attivo: bool) -> None:
        if attivo and self._voce_scelta_ora and self.motore_voce.abilitata("clone_cloud"):
            self.motore_voce.scegli("clone_cloud")
            self._stato_voci("", False)

    def _motore_voce_cambiato(self, _indice: int) -> None:
        if (self.motore_voce.currentData() == "clone_cloud" and not self.voce_elevenlabs.count()
                and not os.environ.get("VB_SENZA_DISPOSITIVI")):
            self.cerca_voci(automatica=True)

    def cerca_voci(self, automatica: bool = False) -> None:
        """Chiede a ElevenLabs le voci del tuo account, senza bloccare la finestra.

        Nessuna richiesta se «solo locale» è spuntato o se manca la chiave: lì si spiega cosa fare.
        La connessione va solo a api.elevenlabs.io, aperta dalla guardia di rete per questa sola lettura.
        """
        self._ricerca_voci += 1  # una risposta ancora in viaggio da qui in poi è vecchia
        if self.solo_locale.isChecked():
            self._fine_ricerca_voci()
            self._spiega_voci()
            return
        chiave = leggi_chiave("elevenlabs")
        if not chiave:
            self._fine_ricerca_voci()
            self.voce_elevenlabs.imposta_elenco([])
            self._stato_voci(_t("Inserisci la chiave ElevenLabs: appena salvata, qui compare l'elenco delle tue voci."),
                             False)
            return
        self.pulsante_aggiorna_voci.setEnabled(False)
        self.pulsante_aggiorna_voci.setText(self.TESTO_CERCA)
        numero, esito = self._ricerca_voci, self._esito_voci

        def lavoro():
            try:
                with GUARDIA.consenti_provider("elevenlabs"):
                    voci, errore = voci_elevenlabs(chiave), ""
            except Exception as e:  # noqa: BLE001 - chiave rifiutata, rete assente, risposta strana
                voci, errore = None, _tipo_errore_voci(e)
                permesso = getattr(e, "permesso", "")
                if permesso:
                    errore += ":" + permesso
                log.warning("elenco voci ElevenLabs non letto: %s (%s)", errore, type(e).__name__)
            try:
                esito.pronto.emit(numero, voci, errore)
            except RuntimeError:  # finestra già chiusa
                pass

        threading.Thread(target=lavoro, daemon=True, name="voci-elevenlabs").start()

    @property
    def SPIEGAZIONE_SOLO_LOCALE(self) -> str:
        # Letta a ogni uso, non all'import: la finestra può nascere in una lingua diversa da quella di partenza.
        return _t("Elenco vuoto perché «Solo locale» è attivo: Call Bridge Translator non contatta ElevenLabs. Per le tue voci "
                  "togli la spunta in Privacy, Salva e riapri; con la voce ElevenLabs ciò che dici va a ElevenLabs "
                  "in chiaro.")

    def _spiega_voci(self, *_a) -> None:
        """Dice sempre perché la tendina delle voci è vuota: in solo locale, senza chiave o finché non si salva."""
        if self.solo_locale.isChecked():
            self._stato_voci(self.SPIEGAZIONE_SOLO_LOCALE, True)
        elif self._imp.solo_locale:
            self._stato_voci(_t("Hai tolto «Solo locale»: premi Salva e riapri le impostazioni, e l'elenco delle tue "
                             "voci ElevenLabs arriva da solo (serve la chiave)."), False)
        elif not leggi_chiave("elevenlabs"):
            self._stato_voci(_t("Inserisci la chiave ElevenLabs: appena salvata, qui compare l'elenco delle tue voci."),
                             False)
        elif not self.voce_elevenlabs.count():
            self._stato_voci("", False)

    def _fine_ricerca_voci(self) -> None:
        self.pulsante_aggiorna_voci.setText(self.TESTO_AGGIORNA)
        self.pulsante_aggiorna_voci.setEnabled(True)

    def _voci_trovate(self, numero: int, voci, errore: str) -> None:
        if numero != self._ricerca_voci:
            return  # risposta di una ricerca vecchia
        self._fine_ricerca_voci()
        a_mano = _t("Intanto puoi incollare l'ID della voce a mano.")
        if voci is None and errore == "bloccato":
            self._stato_voci(_t('Nelle impostazioni in uso «solo locale» è ancora attivo, e la protezione di rete non lascia passare ElevenLabs: salva, poi riapri questa finestra. {a_mano}', a_mano=a_mano), True)
        elif voci is None and errore == "id_chiave":
            self._stato_voci(_t("Hai incollato l'ID della chiave, non la chiave: su elevenlabs.io › API Keys copia la "
                             "chiave vera (inizia con «sk_», si vede solo quando la crei; se non l'hai più, creane "
                             "una nuova) e salvala con «Chiave ElevenLabs…»."), True)
        elif voci is None and errore == "chiave":
            self._stato_voci(_t('ElevenLabs ha rifiutato la chiave (non valida o revocata): ricopiala da elevenlabs.io › API Keys (inizia con «sk_») e salvala di nuovo. {a_mano}', a_mano=a_mano), True)
        elif voci is None and errore.startswith("permesso"):
            permesso = errore.partition(":")[2] or "voices_read"
            self._stato_voci(_t("Alla chiave manca il permesso «{permesso}»: su elevenlabs.io › API Keys modificala e abilita «Voices: Read» (per l'elenco) e «Text to Speech» (per parlare). {a_mano}", permesso=permesso, a_mano=a_mano), True)
        elif voci is None and errore == "limite":
            self._stato_voci(_t('ElevenLabs dice che hai superato il limite o i crediti del piano: riprova più tardi. {a_mano}', a_mano=a_mano), True)
        elif voci is None and errore == "risposta":
            self._stato_voci(_t("ElevenLabs ha risposto con qualcosa che non è l'elenco delle voci: riprova con Aggiorna. {a_mano}", a_mano=a_mano), True)
        elif voci is None:
            self._stato_voci(_t('ElevenLabs non risponde: controlla la connessione e premi Aggiorna. {a_mano}', a_mano=a_mano), True)
        elif not voci:
            self.voce_elevenlabs.imposta_elenco([])
            self._stato_voci(_t("Il tuo account ElevenLabs non ha voci: crea il clone sul loro sito "
                             "(Instant Voice Clone), poi Aggiorna."), True)
        else:
            self.voce_elevenlabs.imposta_elenco(voci)
            scelta = self.voce_elevenlabs.text()
            if scelta and scelta not in self.voce_elevenlabs.ids():
                self._stato_voci(_t("La voce salvata ({scelta}) non è tra quelle del tuo account: scegline una dall'elenco.", scelta=scelta), True)
            else:
                self._stato_voci(_t("1 voce nel tuo account ElevenLabs: le tue (clonate) sono in cima.") if len(voci) == 1
                                 else _t("{n} voci nel tuo account ElevenLabs: le tue (clonate) sono in cima.", n=len(voci)),
                                 False)

    def _stato_voci(self, testo: str, avviso: bool) -> None:
        self.stato_voci.setText(testo)
        self.stato_voci.setVisible(bool(testo))
        self.stato_voci.setObjectName("avviso" if avviso else "aiuto")
        self.stato_voci.style().unpolish(self.stato_voci)
        self.stato_voci.style().polish(self.stato_voci)
        self.pagina(3).updateGeometry()
        self._cresci_se_serve()

    def pagina(self, indice: int) -> QWidget:
        """La scheda vera (dentro l'area che scorre)."""
        return self.tab.widget(indice).pagina

    def _tasti_scelti(self) -> str:
        scelti = self.tasto_parla.keySequence().toString(QKeySequence.SequenceFormat.PortableText)
        return scelti or Impostazioni().tasto_parla

    def _testo_avviso_cloud(self) -> str:
        divieto = _t("Non usarlo per chiamate di lavoro senza l'approvazione dell'azienda.")
        scelti = [FORNITORI[k] for k in (self.motore_traduzione.currentData(), self.motore_voce.currentData())
                  if k in FORNITORI]
        if not scelti:
            return (_t('«Solo locale» è spento: se scegli un motore cloud, il testo di ogni frase viene inviato al provider. {divieto}', divieto=divieto))
        destinatario = _t("al provider") if len(scelti) == 1 else _t("ai provider")
        # La voce deve pronunciare i dati veri: a chi la sintetizza il testo arriva senza segnaposto.
        in_chiaro = (_t(" ElevenLabs lo riceve in chiaro: il mascheramento vale solo per la traduzione.")
                     if FORNITORI["clone_cloud"] in scelti else "")
        return (_t('Cloud attivo: il testo di ogni frase viene inviato {destinatario} ({join}).{in_chiaro} {divieto}', destinatario=destinatario, join=', '.join(scelti), in_chiaro=in_chiaro, divieto=divieto))

    # ---- salvataggio

    def _modelli_cloud_correnti(self) -> dict:
        motore = self.motore_traduzione.currentData()
        scelti = dict(self._modelli_cloud_scelti)
        if motore in imp_mod.MODELLI_CLOUD_PREDEFINITI and motore == self._motore_cloud_mostrato:
            scritto = self.modello_cloud_scritto()
            if scritto and scritto != imp_mod.MODELLI_CLOUD_PREDEFINITI[motore]:
                scelti[motore] = scritto
            else:
                scelti.pop(motore, None)
        return scelti

    def impostazioni_correnti(self) -> Impostazioni:
        predefinite = Impostazioni()
        base = self._imp
        # Il Muto si cambia solo dalla barra: se l'hai toccato con questa finestra aperta, vale quello della barra
        # (salvando non deve mai tornare come all'apertura).
        barra_imp = getattr(self.parent(), "impostazioni", None)
        if isinstance(barra_imp, Impostazioni):
            base = replace(base, muto=barra_imp.muto)
        return replace(
            base,
            microfono=self.microfono.currentData(),
            uscita_chiamata=self.uscita_chiamata.currentData(),
            microfono_virtuale=self.microfono_virtuale.currentData() or predefinite.microfono_virtuale,
            tasto_parla=self._tasti_scelti(),
            modalita_tasto=self.modalita_tasto.currentData(),
            modalita_interprete=self.modalita_interprete.isChecked(),
            cattura_loro=self.cattura_loro.currentData() or predefinite.cattura_loro,
            uscita_cuffie=self.uscita_cuffie.currentData(),
            volume_originale=self.volume_originale.value(),
            voce_diretta=self.voce_diretta.isChecked(),
            voce_sottofondo=self.voce_sottofondo.isChecked(),
            volume_sottofondo=self.volume_sottofondo.value(),
            cancella_eco=self.cancella_eco.isChecked(),
            cattura_programma=self.fonte_call.currentData() == "programma",
            programma_call=self.programma_call.currentData() or "",
            mia_lingua=self.mia_lingua.currentData(),
            lingua_interlocutore=self.lingua_interlocutore.currentData(),
            rileva_lingua_auto=self.rileva_lingua_auto.isChecked(),
            modello_whisper=self.modello_whisper.currentData(),
            whisper_su_gpu=self.whisper_su_gpu.isChecked(),
            whisper_precisione=self.whisper_precisione.currentData(),
            sottotitoli_provvisori=self.sottotitoli_provvisori.currentData(),
            motore_traduzione=self.motore_traduzione.currentData(),
            modelli_cloud=self._modelli_cloud_correnti(),
            modello_ollama=self.modello_ollama.text().strip() or predefinite.modello_ollama,
            indirizzo_ollama=self.indirizzo_ollama.text().strip() or predefinite.indirizzo_ollama,
            usa_glossario=self.usa_glossario.isChecked(),
            motore_voce=self.motore_voce.currentData(),
            voce_piper_en=self.voce_piper_en.percorso(),
            voce_piper_it=self.voce_piper_it.percorso(),
            voce_elevenlabs=self.voce_elevenlabs.text().strip(),
            # Il campione vive solo cifrato (protezione_dpapi): qui non resta mai un percorso in chiaro.
            campione_voce="",
            consenso_clonazione=self.consenso_clonazione.isChecked(),
            solo_locale=self.solo_locale.isChecked(),
            maschera_dati_sensibili=self.maschera_dati_sensibili.isChecked(),
            verifica_cifre=self.verifica_cifre.isChecked(),
            conferma_cifre_capite=self.conferma_cifre_capite.isChecked(),
            salva_trascrizioni=self.salva_trascrizioni.isChecked(),
            resoconto_call=self.resoconto_call.isChecked(),
            giorni_resoconti=int(self.giorni_resoconti.currentData()),
            nascondi_in_condivisione=self.nascondi_in_condivisione.isChecked(),
            mostra_tempi=self.mostra_tempi.isChecked(),
            barra_nascosti=self._nascosti_scelti(),
            lingua_interfaccia=self.lingua_interfaccia.currentData(),
            opacita=self.opacita.value(),
            dimensione_testo=self.dimensione_testo.value(),
            ambito=self.ambito.currentData(),
            mostra_originale=self.mostra_originale.isChecked(),
        )

    def _lingua_interfaccia_cambiata(self) -> None:
        self._aggiorna_nota_lingua_interfaccia()
        self.lingua_in_prova.emit(interfaccia.lingua_per(self.lingua_interfaccia.currentData() or ""))

    @staticmethod
    def _testo_nome_non_ammesso(nome: str) -> str:
        return _t("✗ «{modello}» non si può usare: solo modelli della libreria ufficiale di Ollama (nome:variante), "
                  "niente indirizzi di altri siti né modelli «cloud».", modello=nome)

    def _salva(self) -> None:
        nuove = self.impostazioni_correnti()
        if not imp_mod.modello_ollama_ammesso(nuove.modello_ollama):
            # Banco 1.13.1: «hf.co/x/y» scritto nel campo veniva salvato. Non si salva, e si dice dove e perché.
            testo = self._testo_nome_non_ammesso(nuove.modello_ollama)
            self.errore_salvataggio.setText(_t("Impostazioni non salvate: {valore}", valore=testo))
            self._stato_modelli(testo, True, errore=True)
            self.tab.setCurrentIndex(next((i for i in range(self.tab.count())
                                           if self.tab.tabText(i) == _t("Motori")), self.tab.currentIndex()))
            return
        try:
            imp_mod.salva(nuove)
        except OSError as errore:
            self.errore_salvataggio.setText(_t('Impostazioni non salvate: {valore}', valore=errore.strerror or errore))
            return
        self._imp = nuove
        self.salvate.emit(nuove)
        self.accept()

    def reject(self) -> None:
        # Annullando, l'eventuale anteprima torna alle impostazioni in vigore, lingua dell'interfaccia compresa.
        # Una finestra sostituita da quella nella lingua nuova non tocca niente: l'anteprima continua di là.
        if not self.sostituita:
            self.anteprima_aspetto.emit(self._imp)
        if not self.sostituita and interfaccia.lingua() != self.lingua_all_apertura:
            self.lingua_in_prova.emit(self.lingua_all_apertura)
        super().reject()

    def showEvent(self, e):
        super().showEvent(e)
        barra_titolo_scura(self)
        if not self._gia_mostrata:
            self._gia_mostrata = True
            # Qt apre i dialoghi al massimo a 2/3 dello schermo: qui si prende l'altezza che serve davvero
            # (se lo schermo la permette), poi ci si accosta alla barra, accorciandosi solo se manca spazio.
            self._cresci_se_serve()
            self._accosta_alla_barra()
            self._dentro_lo_schermo()
            if self.parentWidget() is not None:
                self.parentWidget().installEventFilter(self)

    def eventFilter(self, oggetto, evento):
        # La barra cresce (schede delle frasi trattenute, avvisi) e sta sempre in primo piano: se arriva a coprire
        # questa finestra, la si riaccosta. Prova 1.11.97: copriva il pulsante Salva.
        if (oggetto is self.parentWidget() and evento.type() in (QEvent.Type.Resize, QEvent.Type.Move)
                and self.isVisible() and self.frameGeometry().intersects(oggetto.frameGeometry())):
            self._accosta_alla_barra()
        return super().eventFilter(oggetto, evento)

    def _dentro_lo_schermo(self) -> None:
        """Salva e Annulla devono sempre vedersi. Prova 1.12.1 sul portatile (1536x864, scala 125 %): a volte la
        finestra si apriva più alta dello spazio libero e i pulsanti finivano sotto la barra delle applicazioni."""
        schermo = self.screen()
        if schermo is None:
            return
        libero, cornice = schermo.availableGeometry(), self.frameGeometry()
        bordi = cornice.height() - self.height()
        if cornice.height() > libero.height():
            self.resize(self.width(), max(self.minimumSizeHint().height(), libero.height() - bordi))
            cornice = self.frameGeometry()
        y = min(max(cornice.top(), libero.top()), libero.bottom() + 1 - cornice.height())
        x = min(max(cornice.left(), libero.left()), libero.right() + 1 - cornice.width())
        if (x, y) != (cornice.left(), cornice.top()):
            self.move(x, y)

    def _accosta_alla_barra(self) -> None:
        """Si apre sopra la barra (o sotto, se sopra non c'è posto) invece che davanti: la barra resta visibile."""
        barra, schermo = self.parentWidget(), self.screen()
        if barra is None or schermo is None:
            return
        libero, attorno, cornice = schermo.availableGeometry(), barra.frameGeometry(), self.frameGeometry()
        x = max(libero.left(), min(attorno.center().x() - cornice.width() // 2, libero.right() - cornice.width() + 1))
        sopra = attorno.top() - self.DISTANZA_DALLA_BARRA - cornice.height()
        sotto = attorno.bottom() + 1 + self.DISTANZA_DALLA_BARRA
        if sopra >= libero.top():
            self.move(x, sopra)
        elif sotto + cornice.height() - 1 <= libero.bottom():
            self.move(x, sotto)
        else:
            # Schermo piccolo: la finestra si accorcia (le schede scorrono) dalla parte con più spazio,
            # così né la barra né i pulsanti Salva/Annulla restano coperti (la barra sta sempre in primo piano).
            bordi = cornice.height() - self.height()
            spazio_sopra = attorno.top() - self.DISTANZA_DALLA_BARRA - libero.top()
            spazio_sotto = libero.bottom() + 1 - sotto
            altezza = max(self.minimumSizeHint().height(), max(spazio_sopra, spazio_sotto) - bordi)
            self.resize(self.width(), altezza)
            if spazio_sopra >= spazio_sotto:
                self.move(x, max(libero.top(), attorno.top() - self.DISTANZA_DALLA_BARRA - altezza - bordi))
            else:
                self.move(x, sotto)
