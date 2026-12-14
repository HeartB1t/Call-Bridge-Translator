"""Barra minimale in tempo reale: sempre in primo piano, senza bordi, trascinabile.

Riceve tutto dal PonteEventi (sul thread della GUI) e non ruba mai il fuoco all'app della riunione.
"""
from __future__ import annotations

import logging
import math
import sys
from dataclasses import replace

from PySide6.QtCore import (
    QEasingCurve, QElapsedTimer, QPoint, QPointF, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal, Slot,
)
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPalette, QPen
from PySide6.QtWidgets import (
    QAbstractButton, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QSizePolicy, QToolTip, QVBoxLayout, QWidget,
)

from .impostazioni import LINGUE, Impostazioni
from .ponte_segnali_qt import PonteEventi
from .tema import (ACCENTO, AMBRA, BORDO, CAMPO, GRIGIO, ROSSO, SFONDO, STILE_SUGGERIMENTO, TESTO, VERDE, carattere,
                   colore)
from . import interfaccia
from .interfaccia import testi_fissi, t as _t

log = logging.getLogger("voicebridge.barra")

ETICHETTE_FASE: dict[str, str] = {}


@testi_fissi(globals())
def _testi_etichette_fase():
    # Testi fissi ritradotti a ogni cambio della lingua dell'interfaccia (vb/interfaccia.testi_fissi).
    ETICHETTE_FASE = {
        "pronto": _t("Pronto"),
        "ascolto_loro": _t("Ascolto…"),
        "registrazione": _t("Registro…"),
        "riconoscimento": _t("Riconosco…"),
        "traduzione": _t("Traduco…"),
        "sintesi": _t("Sintetizzo…"),
        "riproduzione": _t("Nella call"),   # 1.12: si vede quando la tua frase tradotta esce nella call
        "errore": _t("Errore"),
        "spento": _t("Avvio…"),
    }
    return {"ETICHETTE_FASE": ETICHETTE_FASE}


_TINTE_FASE = {"pronto": VERDE, "riproduzione": VERDE, "errore": ROSSO, "spento": GRIGIO}

ETICHETTE_LATENZA: dict[str, str] = {}


@testi_fissi(globals())
def _testi_etichette_latenza():
    # Testi fissi ritradotti a ogni cambio della lingua dell'interfaccia (vb/interfaccia.testi_fissi).
    ETICHETTE_LATENZA = {
        "riconoscimento": _t("Riconoscimento"),
        "traduzione": _t("Traduzione (modello)"),
        "prima_frase": _t("Prima frase tradotta"),
        "primo_audio": _t("Tua voce tradotta nella call"),
        "sottotitolo": _t("Sottotitolo tradotto"),
    }
    return {"ETICHETTE_LATENZA": ETICHETTE_LATENZA}


SOGLIA_LATENZA_LENTA_MS = 3000


def _ORDINE_TEMPI(chiave: str) -> int:  # noqa: N802 - nel suggerimento nell'ordine in cui succedono
    ordine = list(ETICHETTE_LATENZA)
    return ordine.index(chiave) if chiave in ordine else len(ordine)

PAVIMENTO_DB = -54.0
TETTO_DB = -6.0


def scala_livello(rms: float) -> float:
    """Da RMS lineare a posizione sul misuratore. In decibel, così il parlato normale riempie metà scala."""
    if rms <= 0.0:
        return 0.0
    db = 20.0 * math.log10(rms)
    return min(1.0, max(0.0, (db - PAVIMENTO_DB) / (TETTO_DB - PAVIMENTO_DB)))


def formatta_latenza(ms: float) -> str:
    decimi = int(max(0.0, ms) / 100 + 0.5)
    return f"{decimi // 10},{decimi % 10} s"


def _tingi(etichetta: QLabel, tinta: QColor) -> None:
    tavolozza = etichetta.palette()
    tavolozza.setColor(QPalette.ColorRole.WindowText, tinta)
    etichetta.setPalette(tavolozza)


def _riga_testo(a_capo: bool = True) -> QLabel:
    riga = QLabel()
    # Il testo arriva da trascrizione e traduzione automatica: mai interpretarlo come HTML.
    riga.setTextFormat(Qt.TextFormat.PlainText)
    riga.setWordWrap(a_capo)
    return riga


class Puntino(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._tinta = QColor(GRIGIO)
        self.setFixedSize(8, 8)

    def imposta_tinta(self, tinta: str) -> None:
        self._tinta = QColor(tinta)
        self.update()

    def tinta(self) -> str:
        return self._tinta.name().upper()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self._tinta)
        p.drawEllipse(QRectF(self.rect()))


class Distintivo(QWidget):
    ALTEZZA = 20
    MARGINE = 8

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._testo = ""
        self._campione = ""
        self._tinta = QColor(GRIGIO)
        self._carattere = carattere(11, QFont.Weight.Medium)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def imposta(self, testo: str, tinta: str, campione: str = "") -> None:
        """campione: testo tipico che fissa la larghezza minima, così il distintivo non balla a ogni cifra."""
        self._testo, self._campione, self._tinta = testo, campione, QColor(tinta)
        self.updateGeometry()
        self.update()

    def testo(self) -> str:
        return self._testo

    def tinta(self) -> str:
        return self._tinta.name().upper()

    def sizeHint(self) -> QSize:
        metrica = QFontMetrics(self._carattere)
        larghezza = max(metrica.horizontalAdvance(self._testo), metrica.horizontalAdvance(self._campione))
        larghezza += 2 * self.MARGINE
        if self._tetto:
            larghezza = min(larghezza, self._tetto)
        return QSize(larghezza, self.ALTEZZA)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    _tetto = 0

    def limita(self, tetto: int) -> None:
        """Larghezza massima (0 = nessuna): oltre, il testo si accorcia con «…» (cento lingue, 1.13)."""
        if tetto != self._tetto:
            self._tetto = tetto
            self.updateGeometry()
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        sfondo = QColor(self._tinta)
        sfondo.setAlphaF(0.14)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(sfondo)
        p.drawRoundedRect(QRectF(self.rect()), self.ALTEZZA / 2, self.ALTEZZA / 2)
        p.setFont(self._carattere)
        p.setPen(self._tinta)
        testo = QFontMetrics(self._carattere).elidedText(self._testo, Qt.TextElideMode.ElideRight,
                                                          max(0, self.width() - 2 * self.MARGINE + 2))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, testo)


class MisuratoreLivello(QWidget):
    """Misuratore di picco a segmenti: sale quasi subito, scende morbido, si ridisegna solo se cambia."""

    SEGMENTI = 9    # 1.10: da 12, per far stare gli interruttori nella testata
    LARGHEZZA_SEGMENTO = 3
    PASSO = 5
    ALTEZZA = 10
    SALITA_S = 0.03
    DISCESA_AL_S = 1.6
    MUTO_DOPO_S = 0.3
    MINIMO_VISIBILE = 0.004

    def __init__(self, tinta: str, parent: QWidget | None = None):
        super().__init__(parent)
        self._acceso = QColor(tinta)
        self._fondo = colore(TESTO, 0.12)
        self._bersaglio = 0.0
        self._mostrato = 0.0
        self._dipinto = 0.0
        self._eta_campione = 0.0
        self.muto = False
        self.setFixedSize((self.SEGMENTI - 1) * self.PASSO + self.LARGHEZZA_SEGMENTO, self.ALTEZZA)

    def imposta_muto(self, muto: bool) -> None:
        """1.10.4 sulla barra: col Muto il livello del microfono si muoveva ancora e sembrava che la voce passasse.
        Ora resta fermo, con una riga rossa sopra: nella call non va niente."""
        self.muto = bool(muto)
        self._bersaglio = self._mostrato = 0.0
        self._dipinto = -1.0
        self.update()

    @property
    def valore(self) -> float:
        return self._mostrato

    def in_movimento(self) -> bool:
        return self._mostrato > 0.0 or self._bersaglio > 0.0

    def imposta_rms(self, rms: float) -> None:
        if self.muto:
            return
        self._bersaglio = scala_livello(rms)
        self._eta_campione = 0.0

    def avanza(self, dt: float) -> bool:
        """Fa passare dt secondi. Restituisce False quando il misuratore è fermo a zero."""
        self._eta_campione += dt
        if self._eta_campione > self.MUTO_DOPO_S:
            # Il motore ha smesso di mandare campioni: senza questo l'ultimo livello resterebbe acceso.
            self._bersaglio = 0.0
        if self._bersaglio > self._mostrato:
            self._mostrato += (self._bersaglio - self._mostrato) * (1.0 - math.exp(-dt / self.SALITA_S))
        else:
            self._mostrato = max(self._bersaglio, self._mostrato - self.DISCESA_AL_S * dt)
        if self._mostrato < self.MINIMO_VISIBILE and self._bersaglio == 0.0:
            self._mostrato = 0.0
        self._ridisegna_se_cambiato()
        return self.in_movimento()

    def assesta(self) -> None:
        self._mostrato = self._bersaglio
        self._ridisegna_se_cambiato()

    def azzera(self) -> None:
        self._bersaglio = self._mostrato = 0.0
        self._ridisegna_se_cambiato()

    def _ridisegna_se_cambiato(self) -> None:
        if abs(self._mostrato - self._dipinto) >= self.MINIMO_VISIBILE or (self._mostrato == 0.0) != (self._dipinto == 0.0):
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        pieni = self._mostrato * self.SEGMENTI
        raggio = self.LARGHEZZA_SEGMENTO / 2
        for i in range(self.SEGMENTI):
            segmento = QRectF(i * self.PASSO, 0, self.LARGHEZZA_SEGMENTO, self.ALTEZZA)
            p.setBrush(self._fondo)
            p.drawRoundedRect(segmento, raggio, raggio)
            quota = min(1.0, max(0.0, pieni - i))
            if quota > 0.0:
                acceso = QColor(self._acceso)
                acceso.setAlphaF(quota)
                p.setBrush(acceso)
                p.drawRoundedRect(segmento, raggio, raggio)
        if self.muto:
            penna = QPen(QColor(ROSSO), 1.6)
            penna.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(penna)
            p.drawLine(QPointF(1, self.ALTEZZA - 1), QPointF(self.width() - 1, 1))
        self._dipinto = self._mostrato


def _disegna_microfono(p: QPainter) -> None:
    p.drawRoundedRect(QRectF(-3.0, -7.5, 6.0, 10.0), 3.0, 3.0)
    staffa = QPainterPath()
    conca = QRectF(-5.5, -6.5, 11.0, 11.0)
    staffa.arcMoveTo(conca, 180)
    staffa.arcTo(conca, 180, 180)
    staffa.moveTo(0.0, 4.5)
    staffa.lineTo(0.0, 7.5)
    staffa.moveTo(-3.0, 7.5)
    staffa.lineTo(3.0, 7.5)
    p.drawPath(staffa)


def _disegna_ingranaggio(p: QPainter) -> None:
    denti, raggio_denti, raggio_corpo = 8, 7.4, 5.5
    passo = 2 * math.pi / denti
    profilo = QPainterPath()
    for i in range(denti):
        for raggio, scarto in ((raggio_corpo, -0.27), (raggio_denti, -0.15), (raggio_denti, 0.15), (raggio_corpo, 0.27)):
            angolo = (i + scarto) * passo
            punto = QPointF(raggio * math.cos(angolo), raggio * math.sin(angolo))
            if profilo.elementCount() == 0:
                profilo.moveTo(punto)
            else:
                profilo.lineTo(punto)
    profilo.closeSubpath()
    p.drawPath(profilo)
    p.drawEllipse(QPointF(0.0, 0.0), 2.3, 2.3)


def _disegna_chiusura(p: QPainter) -> None:
    p.drawLine(QPointF(-4.5, -4.5), QPointF(4.5, 4.5))
    p.drawLine(QPointF(-4.5, 4.5), QPointF(4.5, -4.5))


_DISEGNI = {"microfono": _disegna_microfono, "ingranaggio": _disegna_ingranaggio, "chiusura": _disegna_chiusura}


class PulsanteIcona(QAbstractButton):
    """Pulsante tondo con icona disegnata a mano: stesso aspetto su ogni sistema, niente emoji."""

    LATO = 30

    def __init__(self, disegno: str, suggerimento: str, parent: QWidget | None = None):
        super().__init__(parent)
        self._disegno = _DISEGNI[disegno]
        self._attivo = False
        self.setFixedSize(self.LATO, self.LATO)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setToolTip(suggerimento)
        self.setAccessibleName(suggerimento)

    def attivo(self) -> bool:
        return self._attivo

    def imposta_attivo(self, attivo: bool) -> None:
        if attivo != self._attivo:
            self._attivo = attivo
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        sopra = self.underMouse()
        if not self.isEnabled():
            fondo, tratto = colore(TESTO, 0.04), colore(TESTO, 0.28)
        elif self._attivo:
            fondo, tratto = QColor(ACCENTO), QColor("#FFFFFF")
        else:
            fondo = colore(TESTO, 0.20 if self.isDown() else 0.13 if sopra else 0.06)
            tratto = colore(TESTO, 1.0 if sopra else 0.82)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(fondo)
        p.drawEllipse(QRectF(self.rect()))
        p.translate(self.width() / 2, self.height() / 2)
        p.setPen(QPen(tratto, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        self._disegno(p)


class PulsanteParla(PulsanteIcona):
    """Premi e tieni premuto. Vale la pressione reale del mouse, anche se il cursore esce dal pulsante."""

    tenuto = Signal(bool)

    def __init__(self, parent: QWidget | None = None):
        super().__init__("microfono", _t("Tieni premuto per parlare"), parent)
        self._premuto = False

    def premuto(self) -> bool:
        return self._premuto

    def rilascia(self) -> None:
        if self._premuto:
            self._premuto = False
            self.tenuto.emit(False)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and not self._premuto:
            self._premuto = True
            self.tenuto.emit(True)
        e.accept()

    def mouseMoveEvent(self, e):
        e.accept()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.rilascia()
        e.accept()


class PulsanteTesto(QAbstractButton):
    ALTEZZA = 28

    def __init__(self, testo: str, tinta: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setText(testo)
        self._tinta = QColor(tinta)
        self._carattere = carattere(12, QFont.Weight.DemiBold)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:
        return QSize(QFontMetrics(self._carattere).horizontalAdvance(self.text()) + 30, self.ALTEZZA)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        fondo = QColor(self._tinta)
        fondo.setAlphaF(0.36 if self.isDown() else 0.26 if self.underMouse() else 0.16)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(fondo)
        p.drawRoundedRect(QRectF(self.rect()), self.ALTEZZA / 2, self.ALTEZZA / 2)
        p.setFont(self._carattere)
        p.setPen(self._tinta)
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.text())


class PulsanteLingue(PulsanteTesto):
    """«IT | EN»: la prima è la lingua in cui parli tu. Un clic inverte la coppia."""
    ALTEZZA = 22

    def __init__(self, parent: QWidget | None = None):
        super().__init__("", ACCENTO, parent)
        self._carattere = carattere(11, QFont.Weight.DemiBold)

    def imposta(self, mia: str, loro: str) -> None:
        self.setText(interfaccia.sigla_coppia(mia, loro))
        self.setToolTip(_t("Parli in {get}, l'interlocutore in {get2}.\nClic per invertire (vale dalla prossima frase).", get=LINGUE.get(mia, mia), get2=LINGUE.get(loro, loro)))
        self.updateGeometry()
        self.update()


class PulsanteInterruttore(PulsanteTesto):
    """Interruttore a pillola: verde pieno = acceso, grigio tenue = spento. Lo stato si legge a colpo d'occhio."""
    ALTEZZA = 22

    def __init__(self, etichetta: str, se_acceso: str, se_spento: str, parent: QWidget | None = None):
        super().__init__(etichetta, VERDE, parent)
        self._carattere = carattere(11, QFont.Weight.DemiBold)
        self._suggerimenti = (se_spento, se_acceso)
        self.acceso = False

    def sizeHint(self) -> QSize:
        # 1.10.4: pillole più strette (margine 20 invece di 30) per far stare anche «Muto» nella testata.
        return QSize(QFontMetrics(self._carattere).horizontalAdvance(self.text()) + 20, self.ALTEZZA)

    def imposta(self, acceso: bool) -> None:
        self.acceso = bool(acceso)
        self._tinta = QColor(VERDE if acceso else GRIGIO)
        self.setToolTip(self._suggerimenti[self.acceso] + "\n" + (_t("Clic per spegnere.") if acceso else _t("Clic per accendere.")))
        self.setAccessibleName(f"{self.text()} {_t('acceso') if acceso else _t('spento')}")
        self.update()


class PulsanteMuto(QAbstractButton):
    """Muto come interruttore a scorrimento (richiesta dopo la prova della 1.10.4): «Muto» e accanto
    una pillola col pomello. Spento: fondo scuro, pomello chiaro a sinistra. Attivo: fondo rosso, pomello a destra."""
    ALTEZZA = 22
    BINARIO_L, BINARIO_A = 28, 16

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._carattere = carattere(11, QFont.Weight.DemiBold)
        self._suggerimenti = (_t("Muto spento: la call ti sente come indicano Diretta e il tasto."),
                              _t("MUTO ATTIVO: nella call non va niente di tuo, né voce diretta né traduzione."))
        self.setText(_t("Muto"))
        self.acceso = False
        self._posizione = 0.0   # 0 = pomello a sinistra (spento), 1 = a destra (attivo)
        self._corsa = QVariantAnimation(self)
        self._corsa.setDuration(140)
        self._corsa.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._corsa.valueChanged.connect(self._muovi)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:
        testo = QFontMetrics(self._carattere).horizontalAdvance(self.text())
        return QSize(testo + 4 + self.BINARIO_L, self.ALTEZZA)

    def _muovi(self, valore) -> None:
        self._posizione = float(valore)
        self.update()

    def imposta(self, acceso: bool) -> None:
        self.acceso = bool(acceso)
        self._corsa.stop()
        if self.isVisible():
            self._corsa.setStartValue(self._posizione)
            self._corsa.setEndValue(1.0 if self.acceso else 0.0)
            self._corsa.start()
        else:
            self._posizione = 1.0 if self.acceso else 0.0
        self.setToolTip(self._suggerimenti[self.acceso] + "\n" + (_t("Clic per toglierlo.") if acceso else _t("Clic per attivarlo.")))
        self.setAccessibleName(_t("Muto attivo") if self.acceso else _t("Muto spento"))
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setFont(self._carattere)
        p.setPen(QColor(ROSSO) if self.acceso else colore(TESTO, 0.95 if self.underMouse() else 0.75))
        larghezza_testo = self.width() - self.BINARIO_L - 4
        p.drawText(QRectF(0, 0, larghezza_testo, self.height()),
                   int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), self.text())
        x0 = self.width() - self.BINARIO_L
        y0 = (self.height() - self.BINARIO_A) / 2
        binario = QRectF(x0, y0, self.BINARIO_L, self.BINARIO_A)
        spento, rosso = QColor("#2A2E37"), QColor(ROSSO)
        fondo = QColor(
            round(spento.red() + (rosso.red() - spento.red()) * self._posizione),
            round(spento.green() + (rosso.green() - spento.green()) * self._posizione),
            round(spento.blue() + (rosso.blue() - spento.blue()) * self._posizione))
        p.setBrush(fondo)
        p.setPen(QPen(colore(TESTO, 0.0 if self.acceso else 0.35), 1.0))
        p.drawRoundedRect(binario.adjusted(0.5, 0.5, -0.5, -0.5), self.BINARIO_A / 2, self.BINARIO_A / 2)
        lato = self.BINARIO_A - 4
        cx = x0 + 2 + lato / 2 + (self.BINARIO_L - 4 - lato) * self._posizione
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#F3F4F6"))
        p.drawEllipse(QPointF(cx, y0 + self.BINARIO_A / 2), lato / 2, lato / 2)


TESTO_INFO: str = ""


@testi_fissi(globals())
def _testi_testo_info():
    # Testi fissi ritradotti a ogni cambio della lingua dell'interfaccia (vb/interfaccia.testi_fissi).
    TESTO_INFO = (_t("Muto (rosso = attivo): nella call non va niente di tuo, né la voce diretta né la traduzione; "
                  "sottotitoli e ascolto continuano. Al riavvio riparte spento.\n"
                  "Diretta (verde = accesa): senza tasto la tua voce va nella call così com'è. "
                  "Spenta: ti sentono solo quando premi il tasto, tradotto.\n"
                  "Sottofondo (verde = acceso): mentre suona la traduzione, la tua voce originale resta bassa sotto. "
                  "Il volume si regola in ⚙ › Audio: tienilo basso, se dall'altra parte c'è un traduttore o una trascrizione "
                  "automatica anche la tua voce originale viene capita.\n"
                  "IT | EN: la prima è la lingua in cui parli; clic per invertire."))
    return {"TESTO_INFO": TESTO_INFO}


class PulsanteInfo(QAbstractButton):
    """La (i): al clic spiega gli interruttori della barra."""
    LATO = 22

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(self.LATO, self.LATO)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self._coppia = ("it", "en")
        self.setToolTip(self.testo())
        self.setAccessibleName(_t("Spiegazione degli interruttori"))
        self.clicked.connect(self.mostra)

    def testo(self) -> str:
        # La riga sul pulsante delle lingue nomina la coppia scelta («EN | YUE»), non sempre «IT | EN».
        return interfaccia.con_coppia(TESTO_INFO, *self._coppia)

    def imposta_coppia(self, mia: str, loro: str) -> None:
        self._coppia = (mia, loro)
        self.setToolTip(self.testo())

    def mostra(self) -> None:
        QToolTip.showText(self.mapToGlobal(QPoint(0, self.height())), self.testo(), self, self.rect(), 12000)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        tinta = colore(TESTO, 1.0 if self.underMouse() else 0.7)
        p.setPen(QPen(tinta, 1.3))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QRectF(self.rect()).adjusted(2, 2, -2, -2))
        p.setFont(carattere(11, QFont.Weight.Bold))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "i")


class FumettoSpiegazione(QLabel):
    """La spiegazione dei comandi in un riquadro che resta 15 s (o finché non ci si clicca). Banco 1.13.7: dal menu del
    tasto destro un QToolTip si chiudeva insieme al menu e non si vedeva niente."""
    DURATA_MS = 15000

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setWordWrap(True)
        self.setMaximumWidth(520)
        self.setStyleSheet(f"QLabel {{ background: {CAMPO}; color: {TESTO}; border: 1px solid {BORDO}; "
                           "padding: 6px 10px; font-size: 12px; }")
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def mostra(self, testo: str, dove: QPoint) -> None:
        self.setText(testo)
        self.adjustSize()
        schermo = self.screen().availableGeometry() if self.screen() else None
        if schermo is not None:
            dove = QPoint(min(max(dove.x(), schermo.left()), schermo.right() - self.width()),
                          min(max(dove.y(), schermo.top()), schermo.bottom() - self.height()))
        self.move(dove)
        self.show()
        self.raise_()
        self._timer.start(self.DURATA_MS)

    def mousePressEvent(self, _):
        self.hide()


class PulsanteInfoPiccola(PulsanteInfo):
    """La (i) piccola, nel margine in basso della barra (accanto alla versione)."""
    LATO = 13

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        tinta = colore(GRIGIO, 0.95 if self.underMouse() else 0.55)
        p.setPen(QPen(tinta, 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QRectF(self.rect()).adjusted(1, 1, -1, -1))
        p.setFont(carattere(8, QFont.Weight.Bold))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "i")


class PannelloFrasiTrattenute(QWidget):
    """Frasi ferme perché le cifre non tornano: una alla volta, in ordine di arrivo, finché non si decide."""

    decisa = Signal(int, bool)

    STACCO = 10

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._coda: list[tuple[int, str, str]] = []

        self.riga_frase = _riga_testo()
        _tingi(self.riga_frase, QColor(TESTO))
        self.titolo_motivo = _riga_testo(a_capo=False)
        self.titolo_motivo.setText(_t("Cifre da controllare"))
        self.titolo_motivo.setFont(carattere(12, QFont.Weight.DemiBold))
        _tingi(self.titolo_motivo, QColor(AMBRA))
        self.riga_motivo = _riga_testo()
        self.riga_motivo.setFont(carattere(12))
        _tingi(self.riga_motivo, colore(AMBRA, 0.86))
        self.contatore = _riga_testo(a_capo=False)
        self.contatore.setFont(carattere(11))
        self.contatore.setAlignment(Qt.AlignmentFlag.AlignRight)
        _tingi(self.contatore, QColor(GRIGIO))

        self.pulsante_invia = PulsanteTesto(_t("Invia"), AMBRA)
        self.pulsante_invia.setToolTip(_t("Pronuncia la frase così com'è"))
        self.pulsante_invia.clicked.connect(lambda: self._decidi(True))
        self.pulsante_scarta = PulsanteTesto(_t("Scarta"), TESTO)
        self.pulsante_scarta.setToolTip(_t("Non pronunciare questa frase"))
        self.pulsante_scarta.clicked.connect(lambda: self._decidi(False))

        motivo = QHBoxLayout()
        motivo.setSpacing(8)
        motivo.addWidget(self.titolo_motivo, 0, Qt.AlignmentFlag.AlignTop)
        motivo.addWidget(self.riga_motivo, 1, Qt.AlignmentFlag.AlignTop)
        testi = QVBoxLayout()
        testi.setSpacing(4)
        testi.addStretch(1)
        testi.addWidget(self.riga_frase)
        testi.addLayout(motivo)
        testi.addStretch(1)

        pulsanti = QHBoxLayout()
        pulsanti.setSpacing(8)
        pulsanti.addWidget(self.pulsante_invia)
        pulsanti.addWidget(self.pulsante_scarta)
        azioni = QVBoxLayout()
        azioni.setSpacing(4)
        azioni.addLayout(pulsanti)
        azioni.addWidget(self.contatore)

        riga = QHBoxLayout(self)
        riga.setContentsMargins(14, self.STACCO + 10, 12, 10)
        riga.setSpacing(18)
        riga.addLayout(testi, 1)
        riga.addLayout(azioni, 0)
        riga.setAlignment(azioni, Qt.AlignmentFlag.AlignVCenter)
        self.imposta_dimensione(15)
        self.hide()

    def imposta_dimensione(self, pixel: int) -> None:
        self.riga_frase.setFont(carattere(pixel, QFont.Weight.Medium))

    def in_attesa(self) -> list[int]:
        return [id_frase for id_frase, _, _ in self._coda]

    def aggiungi(self, id_frase: int, frase: str, dettaglio: str) -> None:
        voce = (id_frase, frase.strip(), dettaglio.strip())
        for i, (esistente, _, _) in enumerate(self._coda):
            if esistente == id_frase:
                self._coda[i] = voce
                break
        else:
            self._coda.append(voce)
        self._mostra_prima()

    def svuota(self) -> None:
        self._coda.clear()
        self._mostra_prima()

    def _decidi(self, invia: bool) -> None:
        if not self._coda:
            return
        id_frase = self._coda.pop(0)[0]
        self._mostra_prima()
        self.decisa.emit(id_frase, invia)

    def _mostra_prima(self) -> None:
        if not self._coda:
            self.hide()
            return
        _, frase, dettaglio = self._coda[0]
        self.riga_frase.setText(frase)
        self.riga_motivo.setText(dettaglio or _t("non coincidono con l'originale"))
        altre = len(self._coda) - 1
        self.contatore.setText(_t("un'altra in attesa") if altre == 1 else _t('altre {altre} in attesa', altre=altre))
        self.contatore.setVisible(altre > 0)
        self.show()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(colore(AMBRA, 0.30), 1))
        p.setBrush(colore(AMBRA, 0.09))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, self.STACCO + 0.5, -0.5, -0.5), 10, 10)


class RigaAvviso(QWidget):
    """Una sola riga, ambra per gli avvisi e rossa per gli errori. Dopo `congeda` si dissolve da sola."""

    sparita = Signal()

    LATO_SIMBOLO = 14
    STACCO = 9

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._tinta = QColor(AMBRA)
        self._errore = False
        self._durata_dissolvenza_ms = 450
        self.testo = _riga_testo()
        self.testo.setFont(carattere(12))
        riga = QHBoxLayout(self)
        riga.setContentsMargins(self.LATO_SIMBOLO + 7, self.STACCO, 0, 0)
        riga.addWidget(self.testo)

        self._effetto = QGraphicsOpacityEffect(self)
        self._effetto.setOpacity(1.0)
        self.setGraphicsEffect(self._effetto)
        self._attesa = QTimer(self)
        self._attesa.setSingleShot(True)
        self._attesa.timeout.connect(self._dissolvi)
        self._dissolvenza = QVariantAnimation(self)
        self._dissolvenza.setStartValue(1.0)
        self._dissolvenza.setEndValue(0.0)
        self._dissolvenza.valueChanged.connect(self._effetto.setOpacity)
        self._dissolvenza.finished.connect(self._sparisci)
        self.hide()

    def e_errore(self) -> bool:
        return self._errore

    def errore_in_vista(self) -> bool:
        return self._errore and not self.isHidden()

    def mostra(self, testo: str, errore: bool) -> None:
        self.trattieni()
        self._errore = errore
        self._tinta = QColor(ROSSO if errore else AMBRA)
        _tingi(self.testo, self._tinta)
        self.testo.setText(testo.strip())
        self.show()
        self.update()

    def congeda(self, tra_ms: int, dissolvenza_ms: int) -> None:
        """Fa partire il conto alla rovescia: passato il tempo la riga si dissolve e sparisce."""
        self._durata_dissolvenza_ms = dissolvenza_ms
        self._attesa.start(tra_ms)

    def trattieni(self) -> None:
        """Ferma il conto alla rovescia: la riga resta, a piena opacità, fino al prossimo `congeda`."""
        self._attesa.stop()
        self._dissolvenza.stop()
        self._effetto.setOpacity(1.0)

    def _dissolvi(self) -> None:
        if self._durata_dissolvenza_ms <= 0:
            self._sparisci()
            return
        self._dissolvenza.setDuration(self._durata_dissolvenza_ms)
        self._dissolvenza.start()

    def _sparisci(self) -> None:
        self.hide()
        self._effetto.setOpacity(1.0)
        self.sparita.emit()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        lato = self.LATO_SIMBOLO
        p.translate(lato / 2, self.STACCO + QFontMetrics(self.testo.font()).height() / 2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self._tinta)
        if self._errore:
            p.drawEllipse(QPointF(0.0, 0.0), lato / 2 - 0.5, lato / 2 - 0.5)
        else:
            triangolo = QPainterPath()
            triangolo.moveTo(0.0, -6.2)
            triangolo.lineTo(6.8, 5.6)
            triangolo.lineTo(-6.8, 5.6)
            triangolo.closeSubpath()
            p.setPen(QPen(self._tinta, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawPath(triangolo)
        centro_punto = 3.3 if self._errore else 3.6
        p.setPen(QPen(QColor(SFONDO), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(0.0, centro_punto - 6.4), QPointF(0.0, centro_punto - 2.6))
        p.drawPoint(QPointF(0.0, centro_punto))


class PulsanteResoconto(QAbstractButton):
    """Resoconto della call, nel margine in basso a sinistra (la testata è piena): un clic lo accende o lo spegne.
    Pallino grigio = spento, verde = acceso in attesa di una call, rosso = sta registrando la call in corso."""

    ALTEZZA = 14

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._carattere = carattere(9)
        self.acceso = False
        self.frasi: int | None = None     # None = nessuna call in corso
        self.imposta(False, None)

    def imposta(self, acceso: bool, frasi: int | None) -> None:
        self.acceso, self.frasi = bool(acceso), (frasi if acceso else None)
        if not self.acceso:
            testo, suggerimento = _t("resoconto spento"), (_t("Resoconto della call spento. Clic per accenderlo: un file per "
                                                       "call con chi ha parlato, quando, cosa ha detto e un riassunto."))
        elif self.frasi is None:
            testo, suggerimento = _t("resoconto acceso"), (_t("Resoconto acceso: parte alla prima frase della call. "
                                                       "Clic per spegnerlo."))
        else:
            testo = (_t("registro la call (1 frase)") if self.frasi == 1
                     else _t("registro la call ({frasi} frasi)", frasi=self.frasi))
            suggerimento = (_t("Sto scrivendo il resoconto di questa call; il riassunto si fa a call finita (10 minuti "
                            "senza frasi o barra chiusa). Clic per fermarlo: la call si chiude e si riassume."))
        if testo != self.text():
            self.setText(testo)
            self.setToolTip(suggerimento)
            self.setAccessibleName(testo)
            self.setFixedSize(self.sizeHint())
            self.update()

    def sizeHint(self) -> QSize:
        return QSize(QFontMetrics(self._carattere).horizontalAdvance(self.text()) + 12, self.ALTEZZA)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        tinta = QColor(ROSSO if self.frasi is not None else VERDE if self.acceso else GRIGIO)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(tinta if self.acceso else colore(GRIGIO, 0.55))
        p.drawEllipse(QRectF(1, self.height() / 2 - 3, 6, 6))
        p.setFont(self._carattere)
        p.setPen(colore(TESTO if self.frasi is not None else GRIGIO, 0.9 if self.underMouse() else 0.6))
        p.drawText(QRectF(12, 0, self.width() - 12, self.height()),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.text())


class PulsanteApriResoconto(PulsanteResoconto):
    """«apri», accanto: apre l'ultimo resoconto (o la cartella, se non ce n'è ancora uno)."""

    def __init__(self, parent: QWidget | None = None):
        QAbstractButton.__init__(self, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._carattere = carattere(9)
        self.setText(_t("apri"))
        self.setToolTip(_t("Apri l'ultimo resoconto (o la cartella dei resoconti)"))
        self.setFixedSize(QSize(QFontMetrics(self._carattere).horizontalAdvance(_t("apri")) + 4, self.ALTEZZA))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setFont(self._carattere)
        p.setPen(colore(TESTO if self.underMouse() else GRIGIO, 0.9 if self.underMouse() else 0.6))
        p.drawText(QRectF(self.rect()), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, _t("apri"))


class BarraSottotitoli(QWidget):
    apri_impostazioni = Signal()
    parla_premuto = Signal(bool)
    lingue_scelte = Signal(str, str)   # (mia, loro) dopo un clic su «IT | EN»
    voce_diretta_scelta = Signal(bool)
    sottofondo_scelto = Signal(bool)
    muto_scelto = Signal(bool)
    resoconto_scelto = Signal(bool)
    comandi_cambiati = Signal()   # comandi visibili cambiati dalla barra (menu): le impostazioni vanno salvate
    riscarica_modello = Signal()  # dalla finestra del modello bloccato: toglierlo e riscaricarlo pulito

    LARGHEZZA = 760
    ALTEZZA_MINIMA = 60   # sotto questa la barra non è più leggibile: mai così bassa, qualunque cosa faccia Windows
    RAGGIO = 16
    FRASI_MIE_VISIBILI = 2
    FRASI_MIE_IN_MEMORIA = 20
    INTERVALLO_FOTOGRAMMA_MS = 16

    def __init__(self, imp: Impostazioni, ponte: PonteEventi):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        # La barra non è mai la finestra attiva: senza questo Qt non mostrerebbe i suggerimenti dei pulsanti.
        self.setAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips)
        # Le finestre Tool non chiudono l'app quando spariscono: questa è la finestra principale, quindi sì.
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setWindowTitle("Call Bridge Translator")
        # Versione in uso, scritta in piccolo nell'angolo in basso a destra (per capire subito quale
        # versione gira). Sta nel margine sotto l'ultima riga: la testata è piena (760 px) e non si allarga niente.
        from .versione import versione
        self.versione = versione()
        self._carattere_versione = carattere(9)
        self.setStyleSheet(STILE_SUGGERIMENTO)
        self.setFixedWidth(self.LARGHEZZA)

        self.durata_avviso_ms = 6000
        self.durata_avviso_importante_ms = 30000
        self.durata_dissolvenza_ms = 450
        self.durata_altezza_ms = 150

        self._ponte = ponte
        self._imp = imp
        self._aspetto_salvato: dict | None = None   # durante l'anteprima: l'aspetto salvato, da rimettere con Annulla
        self._opacita = 0.88
        self._fase = "spento"
        self._ultimo_errore = ""
        self._sottotitolo: tuple[str, str, bool, bool] | None = None   # testo, originale, definitivo, tradotto
        self._frasi_mie: list[tuple[str, str]] = []
        self._frasi_mie_superate = False
        self._trascina: QPoint | None = None
        self._ancora_in_basso = False
        self._altezza_in_cambio = False
        self._altezza_bersaglio = 0
        self._riparazioni: list[float] = []   # quando Windows ha cambiato da solo l'altezza (vedi resizeEvent)
        self._schermo_collegato = False
        # Fine di uno spostamento: nessun moveEvent da 200 ms. Allora (e non durante) si rifà l'altezza da capo.
        # Prova 1.12.3 sul fisso (schermi al 200, 150 e 125 %): trascinata lentamente sul confine, Windows cambiava
        # la scala a ogni passo e ridimensionava la barra ogni volta (x0,625 o x1,6): da 758 a 3 px in 0,1 s.
        self._fine_spostamento = QTimer(self)
        self._fine_spostamento.setSingleShot(True)
        self._fine_spostamento.setInterval(200)
        self._fine_spostamento.timeout.connect(self._cambio_schermo)

        self.punto_fase = Puntino()
        self.etichetta_fase = _riga_testo(a_capo=False)
        self.etichetta_lingue = _riga_testo(a_capo=False)
        # Dalla 1.10 la coppia la mostra «IT | EN» (nomi interi nel suggerimento): con i due interruttori e
        # lingue dai nomi lunghi («Hawaiano → Portoghese») la testata non stava più nella barra.
        self.etichetta_lingue.hide()
        self.pulsante_lingue = PulsanteLingue()
        self.pulsante_lingue.clicked.connect(self.inverti_lingue)
        self.pulsante_voce = PulsanteInterruttore(
            _t("Diretta"), _t("Voce diretta ACCESA: senza tasto la tua voce va nella call così com'è."),
            _t("Voce diretta spenta: ti sentono solo quando premi il tasto, tradotto."))
        self.pulsante_voce.clicked.connect(self.alterna_voce_diretta)
        self.pulsante_sottofondo = PulsanteInterruttore(
            _t("Sottofondo"), _t("Voce in sottofondo ACCESA: mentre suona la traduzione la tua voce resta bassa sotto."),
            _t("Voce in sottofondo spenta: mentre suona la traduzione la tua voce non si sente."))
        self.pulsante_sottofondo.clicked.connect(self.alterna_sottofondo)
        self.pulsante_muto = PulsanteMuto()
        self.pulsante_muto.imposta(False)
        self.pulsante_muto.clicked.connect(self.alterna_muto)
        self.pulsante_info = PulsanteInfo()
        self._info_margine = PulsanteInfoPiccola(self)   # la (i) nel margine in basso (POSIZIONE_INFO = "margine")
        self.distintivo_modo = Distintivo()
        self.distintivo_latenza = Distintivo()
        self.distintivo_latenza.hide()
        self._ultimi_tempi: dict[str, dict[str, float]] = {}   # per corsia ("loro"/"tu"): gli ultimi tempi misurati
        self.misuratore_loro = MisuratoreLivello(TESTO)
        self.misuratore_mio = MisuratoreLivello(ACCENTO)
        self.etichetta_tu = self._etichetta_canale(_t("tu"))
        self.pulsante_parla = PulsanteParla()
        self.pulsante_parla.tenuto.connect(self._parla_dal_pulsante)
        self.pulsante_impostazioni = PulsanteIcona("ingranaggio", _t("Impostazioni"))
        self.pulsante_impostazioni.clicked.connect(self.apri_impostazioni)
        self.pulsante_chiudi = PulsanteIcona("chiusura", _t("Chiudi Call Bridge Translator"))
        self.pulsante_chiudi.clicked.connect(self.close)

        self.riga_loro = _riga_testo()
        self.riga_originale = _riga_testo()
        self.riga_originale.setContentsMargins(0, 3, 0, 0)
        self.riga_mia = _riga_testo()
        self.riga_mia.setContentsMargins(0, 7, 0, 0)
        self.pannello_trattenute = PannelloFrasiTrattenute()
        self.pannello_trattenute.decisa.connect(self._frase_decisa)
        self.riga_avviso = RigaAvviso()
        self.riga_avviso.sparita.connect(self._pianifica_altezza)
        self.riga_avviso.sparita.connect(self._rimetti_avviso_fisso)
        # Resoconto della call: nel margine in basso a sinistra, di fronte alla versione (in basso a destra).
        self.pulsante_resoconto = PulsanteResoconto(self)
        self.pulsante_resoconto.clicked.connect(self.alterna_resoconto)
        self.pulsante_apri_resoconto = PulsanteApriResoconto(self)
        self.pulsante_apri_resoconto.clicked.connect(self.apri_ultimo_resoconto)
        self._orologio_resoconto = QTimer(self)
        self._orologio_resoconto.setInterval(2000)
        self._orologio_resoconto.timeout.connect(self.aggiorna_resoconto)
        self._orologio_resoconto.start()

        # La testata: (elemento, spazio dopo, chiave per nasconderlo dalle Impostazioni o None se resta sempre).
        # None al posto dell'elemento = lo spazio elastico. Si ricompone a ogni applica(): un comando nascosto non
        # lascia buchi.
        self._etichetta_loro = self._etichetta_canale(_t("loro"))
        self._elementi_testata = [
            (self.punto_fase, 8, None), (self.etichetta_fase, 12, None),
            (self.pulsante_lingue, 6, "lingue"), (self.pulsante_muto, 4, "muto"), (self.pulsante_voce, 4, "diretta"),
            (self.pulsante_sottofondo, 2, "sottofondo"), (self.pulsante_info, 6, "info"),
            (self.distintivo_modo, 6, "modo"), (self.distintivo_latenza, 0, None), (None, 0, None),
            (self._etichetta_loro, 4, "misuratori"), (self.misuratore_loro, 8, "misuratori"),
            (self.etichetta_tu, 4, None), (self.misuratore_mio, 8, None),
            (self.pulsante_parla, 6, "parla"), (self.pulsante_impostazioni, 6, "impostazioni"),
            (self.pulsante_chiudi, 0, None),
        ]
        self.testata = QHBoxLayout()
        self.testata.setSpacing(0)
        self._componi_testata()

        # Il contenuto ha sempre la sua altezza piena; la finestra gli scorre sopra mentre cambia altezza,
        # così durante l'animazione niente viene schiacciato.
        self._contenuto = QWidget(self)
        self._colonna = QVBoxLayout(self._contenuto)
        self._colonna.setContentsMargins(18, 12, 18, 14)
        self._colonna.setSpacing(0)
        self._colonna.addLayout(self.testata)
        self._colonna.addSpacing(8)
        for riga in (self.riga_loro, self.riga_originale, self.riga_mia, self.pannello_trattenute, self.riga_avviso):
            self._colonna.addWidget(riga)

        self._orologio_misuratori = QTimer(self)
        self._orologio_misuratori.setTimerType(Qt.TimerType.PreciseTimer)
        self._orologio_misuratori.setInterval(self.INTERVALLO_FOTOGRAMMA_MS)
        self._orologio_misuratori.timeout.connect(self._fotogramma)
        self._cronometro = QElapsedTimer()

        self._ricalcolo_altezza = QTimer(self)
        self._ricalcolo_altezza.setSingleShot(True)
        self._ricalcolo_altezza.setInterval(0)
        self._ricalcolo_altezza.timeout.connect(self._aggiorna_altezza)
        self._animazione_altezza = QVariantAnimation(self)
        self._animazione_altezza.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._animazione_altezza.valueChanged.connect(self._imposta_altezza)

        ponte.segnale_livello_audio.connect(self.imposta_livello)
        ponte.segnale_stato.connect(self.imposta_fase)
        ponte.segnale_sottotitolo_loro.connect(self.mostra_sottotitolo_loro)
        ponte.segnale_frase_mia.connect(self.aggiungi_frase_mia)
        ponte.segnale_avviso_cifre.connect(self.trattieni_frase)
        ponte.segnale_avviso.connect(self.mostra_avviso)
        ponte.segnale_avviso_importante.connect(self.mostra_avviso_importante)
        ponte.segnale_latenza.connect(self.mostra_latenza)
        ponte.segnale_errore.connect(self.mostra_errore)
        ponte.segnale_allarme.connect(self.mostra_allarme)
        ponte.segnale_blocco.connect(self.mostra_blocco)
        ponte.segnale_chiudi_allarme.connect(self.chiudi_allarme)
        ponte.segnale_avviso_fisso.connect(self.mostra_avviso_fisso)
        self._avviso_fisso: tuple[str, bool] | None = None
        self._allarme = None
        self._blocco: tuple[str, str] | None = None   # (testo, tipo) finché la traduzione non può partire

        self.applica(imp)
        # Finché il motore non dice altro, la barra non promette niente: parte da "spento".
        self.imposta_fase("spento")
        self._aggiorna_altezza(animata=False)

    @property
    def impostazioni(self) -> Impostazioni:
        """Le impostazioni salvate. Durante l'anteprima dell'aspetto la barra ne mostra altre, non ancora salvate:
        chi salva su disco (Muto, lingue, interruttori della barra) deve scrivere quelle vere."""
        if self._aspetto_salvato is not None:
            return replace(self._imp, **self._aspetto_salvato)
        return self._imp

    @property
    def fase(self) -> str:
        return self._fase

    @staticmethod
    def _etichetta_canale(nome: str) -> QLabel:
        etichetta = _riga_testo(a_capo=False)
        etichetta.setText(nome)
        etichetta.setFont(carattere(11))
        _tingi(etichetta, colore(GRIGIO, 0.9))
        return etichetta

    # ---- comandi visibili (Impostazioni > Aspetto > Mostra sulla barra)

    # Dove sta la (i) con la spiegazione dei comandi: "testata" (in mezzo ai comandi, come fino alla 1.11),
    # "margine" (in basso a destra, accanto alla versione) o "menu" (solo nel menu del tasto destro).
    POSIZIONE_INFO = "margine"

    def mostrato(self, chiave: str | None) -> bool:
        """Il comando `chiave` si vede? Nasconderlo non cambia mai la sua funzione. «locale/cloud» resta visibile
        quando il testo esce dal PC: va sempre detto."""
        if chiave is None:
            return True
        if chiave == "info" and self.POSIZIONE_INFO != "testata":
            return False
        if chiave == "modo" and self._imp.cloud_attivo:
            return True
        if chiave == "resoconto" and self._imp.resoconto_call:
            return True
        return chiave not in (self._imp.barra_nascosti or [])

    def _componi_testata(self) -> None:
        while self.testata.count():
            self.testata.takeAt(0)
        for elemento, spazio, chiave in self._elementi_testata:
            if elemento is None:
                self.testata.addStretch(1)
                continue
            visibile = self.mostrato(chiave)
            if visibile:
                self.testata.addWidget(elemento)
                if spazio:
                    self.testata.addSpacing(spazio)
            # Dopo addWidget: il layout può nascondere un elemento rimesso dentro mentre la barra è aperta.
            if elemento is not self.distintivo_latenza:   # quella la governano i tempi
                elemento.setVisible(visibile)
        self._adatta_fase()
        self._posiziona_info()

    DISTINTIVO_MINIMO = 40
    FASE_MINIMA = 44   # px: anche accorciata, la fase resta leggibile («Trad…»)

    def _adatta_fase(self) -> None:
        """1.13, cento lingue dell'interfaccia: in alcune (maori, malgascio, georgiano, gujarati…) le parole sono
        lunghe e la testata non stava nei 760 px. La scritta della fase è l'unica che può accorciarsi senza perdere
        niente (il puntino colorato dice già la fase, il testo intero resta nel suggerimento): cede lei lo spazio."""
        piena = getattr(self, "_larghezza_fase_piena", 0)
        if not piena:
            return
        # Prima si tolgono i limiti della volta precedente (fase e distintivo), poi si misura.
        self.etichetta_fase.setFixedWidth(piena)
        self.distintivo_modo.limita(0)
        self.testata.invalidate()
        margini = 36   # margini sinistro e destro della colonna (18 + 18)
        eccesso = self.testata.minimumSize().width() + margini - self.LARGHEZZA
        if eccesso > 0:
            ridotta = max(self.FASE_MINIMA, piena - eccesso)
            self.etichetta_fase.setFixedWidth(ridotta)
            eccesso -= piena - ridotta
            if eccesso > 0:
                # Ancora troppo: si accorcia anche il distintivo del modo (il colore dice già verde = solo locale,
                # ambra = cloud; il testo intero resta nel suggerimento).
                larga = self.distintivo_modo.sizeHint().width()
                self.distintivo_modo.limita(max(self.DISTINTIVO_MINIMO, larga - eccesso))
            self.testata.invalidate()
        self._scrivi_fase(getattr(self, "_testo_fase", ""))

    def _scrivi_fase(self, testo: str, suggerimento: str | None = None) -> None:
        """Scrive la fase, accorciata con «…» se non ci sta; il testo intero va nel suggerimento."""
        self._testo_fase = testo
        metrica = QFontMetrics(self.etichetta_fase.font())
        corto = metrica.elidedText(testo, Qt.TextElideMode.ElideRight, max(0, self.etichetta_fase.width() - 2))
        self.etichetta_fase.setText(corto)
        if suggerimento is not None:
            self.etichetta_fase.setToolTip(suggerimento)
        elif corto != testo and not self.etichetta_fase.toolTip():
            self.etichetta_fase.setToolTip(testo)

    def _posiziona_info(self) -> None:
        if self.POSIZIONE_INFO != "margine":
            self._info_margine.hide()
            return
        info = self._info_margine
        info.setVisible("info" not in (self._imp.barra_nascosti or []))
        larghezza_versione = (QFontMetrics(self._carattere_versione).horizontalAdvance(self.testo_versione())
                              if self.mostrato("versione") else 0)
        info.move(self.width() - self.RAGGIO - 4 - larghezza_versione - 6 - info.width(),
                  self.height() - info.height() - 1)
        info.raise_()

    def contextMenuEvent(self, e):
        """Tasto destro sulla barra: si arriva sempre alle Impostazioni, anche col pulsante nascosto."""
        from PySide6.QtWidgets import QMenu
        # Nel registro: il banco 1.13.6 non vedeva il menu; così si capisce se il clic destro arriva alla barra.
        log.info("menu del tasto destro sulla barra")
        menu = QMenu(self)
        # La barra sta sopra a tutto: il menu deve stare sopra di lei, non dietro.
        menu.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        menu.addAction(_t("Impostazioni"), self.apri_impostazioni.emit)
        dove = e.globalPos()
        # Dopo che il menu si è chiuso, in un riquadro che resta (un QToolTip spariva con il menu).
        menu.addAction(_t("Come funzionano i comandi"), lambda: QTimer.singleShot(
            0, lambda: self.mostra_spiegazione(dove)))
        if self._imp.barra_nascosti:
            menu.addAction(_t("Mostra tutti i comandi"), self.mostra_tutti_i_comandi)
        from . import caffe
        if caffe.c_e_il_caffe():
            menu.addAction("☕ " + _t("Offri un caffè allo sviluppatore"), caffe.apri_caffe)
        menu.addSeparator()
        menu.addAction(_t("Chiudi Call Bridge Translator"), self.close)
        menu.exec(e.globalPos())

    def mostra_spiegazione(self, dove: QPoint) -> None:
        if getattr(self, "_fumetto", None) is None:
            self._fumetto = FumettoSpiegazione()
        self._fumetto.mostra(self.pulsante_info.testo(), dove)

    def mostra_tutti_i_comandi(self) -> None:
        if self._aspetto_salvato is not None:
            self._aspetto_salvato["barra_nascosti"] = []
        self.applica(replace(self._imp, barra_nascosti=[]))
        self.comandi_cambiati.emit()

    # ---- impostazioni

    CAMPI_ASPETTO = ("opacita", "dimensione_testo", "mostra_originale", "mostra_tempi", "barra_nascosti")

    @Slot(object)
    def anteprima(self, imp: Impostazioni) -> None:
        """Mostra subito l'aspetto scelto nelle Impostazioni (cursori e caselle), senza salvare. Prende da `imp`
        solo i campi dell'aspetto: muto, lingue e interruttori cambiati sulla barra intanto restano come sono.
        Annulla manda le impostazioni di prima e la barra torna com'era."""
        scelto = {campo: getattr(imp, campo) for campo in self.CAMPI_ASPETTO}
        attuale = {campo: getattr(self._imp, campo) for campo in self.CAMPI_ASPETTO}
        salvato = self._aspetto_salvato if self._aspetto_salvato is not None else attuale
        self._aspetto_salvato = None if scelto == salvato else salvato
        self.applica(replace(self._imp, **scelto))

    def fine_anteprima(self) -> None:
        """Salva nelle Impostazioni: quello che si vede diventa quello salvato."""
        self._aspetto_salvato = None

    @Slot(object)
    def applica(self, imp: Impostazioni) -> None:
        self._imp = imp
        self._opacita = min(100, max(40, imp.opacita)) / 100
        dimensione = imp.dimensione_testo

        carattere_fase = carattere(12, QFont.Weight.Medium)
        self.etichetta_fase.setFont(carattere_fase)
        metrica = QFontMetrics(carattere_fase)
        # Larghezza fissa: quando la fase cambia, il resto della testata non si sposta. Se in una lingua la testata
        # non ci sta, la fase cede spazio e si accorcia con «…» (_adatta_fase, dentro _componi_testata).
        self._larghezza_fase_piena = max(metrica.horizontalAdvance(t) for t in ETICHETTE_FASE.values()) + 2
        self.etichetta_fase.setFixedWidth(self._larghezza_fase_piena)
        _tingi(self.etichetta_fase, QColor(TESTO))

        mia = LINGUE.get(imp.mia_lingua, imp.mia_lingua)
        loro = LINGUE.get(imp.lingua_interlocutore, imp.lingua_interlocutore)
        self.etichetta_lingue.setFont(carattere(12))
        self.etichetta_lingue.setText(f"{loro} → {mia}")
        _tingi(self.etichetta_lingue, QColor(GRIGIO))
        self.pulsante_lingue.imposta(imp.mia_lingua, imp.lingua_interlocutore)
        # Tutte e due le (i): quella in testata e quella piccola nel margine in basso, che è quella di serie.
        # Banco 1.13.6: si aggiornava solo la prima e la (i) in vista diceva ancora «IT | EN».
        for info in (self.pulsante_info, self._info_margine):
            info.imposta_coppia(imp.mia_lingua, imp.lingua_interlocutore)
        self.pulsante_voce.imposta(imp.voce_diretta)
        self.pulsante_sottofondo.imposta(imp.voce_sottofondo)
        self._mostra_muto(imp.muto)
        self._aggiorna_in_call()
        self.aggiorna_resoconto()
        self._componi_testata()

        if imp.solo_locale:
            self.distintivo_modo.imposta(_t("solo locale"), VERDE)
            self.distintivo_modo.setToolTip(_t("Nessun audio o testo esce da questo PC"))
        elif imp.cloud_attivo:
            self.distintivo_modo.imposta(_t("cloud"), AMBRA)
            self.distintivo_modo.setToolTip(_t("Il testo delle frasi viene inviato al provider cloud scelto"))
        else:
            self.distintivo_modo.imposta(_t("locale"), GRIGIO)
            self.distintivo_modo.setToolTip(_t("I motori scelti sono locali, ma il blocco «solo locale» è spento"))
        self._adatta_fase()   # il distintivo ha appena cambiato larghezza

        self.riga_originale.setFont(carattere(max(10, dimensione - 1)))
        _tingi(self.riga_originale, QColor(GRIGIO))
        self.riga_mia.setFont(carattere(dimensione))
        self.pannello_trattenute.imposta_dimensione(dimensione)
        self.pulsante_parla.setToolTip(_t('Tieni premuto per parlare (oppure {tasto_parla})', tasto_parla=imp.tasto_parla))

        self._escludi_da_cattura(imp.nascondi_in_condivisione)
        self.distintivo_latenza.setVisible(imp.mostra_tempi and bool(self._ultimi_tempi))
        self._dipingi_sottotitolo()
        self._dipingi_frase_mia()
        self.update()
        self._pianifica_altezza()

    # ---- eventi dal motore

    @Slot(str, float)
    def imposta_livello(self, canale: str, rms: float) -> None:
        misuratore = {"loro": self.misuratore_loro, "mio": self.misuratore_mio}.get(canale)
        if misuratore is None:
            return
        misuratore.imposta_rms(rms)
        # Nel silenzio arrivano comunque 20-30 campioni al secondo: l'orologio parte solo se c'è qualcosa da muovere.
        if misuratore.in_movimento() and self.isVisible() and not self._orologio_misuratori.isActive():
            self._cronometro.start()
            self._orologio_misuratori.start()

    def _dipingi_fase(self) -> None:
        fase = self._fase
        if fase in ("sintesi", "riproduzione") and self.pulsante_muto.acceso:
            # Prova 1.11.97: col Muto la barra diceva «Nella call» ma nella call non usciva niente.
            self.punto_fase.imposta_tinta(ROSSO)
            self._scrivi_fase(_t("Muto"), _t("La frase tradotta è pronta, ma col Muto nella call non esce niente."))
            return
        self._aggiorna_suggerimento_fase()
        self.punto_fase.imposta_tinta(_TINTE_FASE.get(fase, ACCENTO if fase in ETICHETTE_FASE else GRIGIO))
        self._scrivi_fase(ETICHETTE_FASE.get(fase, fase.replace("_", " ").capitalize()))

    def _aggiorna_in_call(self) -> None:
        """Cosa esce adesso verso la call (1.12). Il «niente» lo dice già il Muto (rosso); gli altri due stati in
        verde, senza allargare la testata: la fase diventa «Nella call» mentre suona la tua frase tradotta, e «tu»
        accanto al tuo microfono è verde quando la tua voce dal vivo passa (Diretta accesa, tasto non premuto)."""
        muto = self.pulsante_muto.acceso
        self._dipingi_fase()
        dal_vivo = (not muto and self._imp.voce_diretta
                    and self._fase not in ("spento", "errore", "registrazione", "riproduzione"))
        if muto:
            tinta, suggerimento = QColor(ROSSO), _t("Muto: il microfono resta acceso per i sottotitoli, ma nella call " \
                                                 "non va niente.")
        elif dal_vivo:
            tinta, suggerimento = QColor(VERDE), _t("Adesso la tua voce dal vivo va nella call (Diretta accesa).")
        else:
            tinta, suggerimento = colore(GRIGIO, 0.9), ""
        _tingi(self.etichetta_tu, tinta)
        f = self.etichetta_tu.font()
        f.setBold(dal_vivo)
        self.etichetta_tu.setFont(f)
        self.etichetta_tu.setToolTip(suggerimento)
        self.misuratore_mio.setToolTip(suggerimento)
        self.etichetta_tu.setAccessibleName(_t("tu: voce dal vivo nella call") if dal_vivo else _t("tu"))

    @Slot(str)
    def imposta_fase(self, fase: str) -> None:
        if fase == "spento":
            self._blocco = None   # la catena riparte e rifà il controllo del modello
        elif self._blocco and fase == "pronto":
            # Banco 1.12.6: col modello bloccato la barra diceva «Pronto» in verde. Non è pronta: non traduce.
            fase = "errore"
        precedente, self._fase = self._fase, fase
        if fase == "errore" and self._blocco:
            self._ultimo_errore = self._blocco[0]
            self.riga_avviso.mostra(self._blocco[0], True)
        self._dipingi_fase()
        if fase == "registrazione" and precedente != "registrazione":
            # Nuovo turno: l'anteprima del turno prima resta, ma attenuata, finché non arriva la prima frase nuova.
            self._frasi_mie_superate = bool(self._frasi_mie)
        spento = fase == "spento"
        if spento:
            # Motore fermo (avvio, o riavvio dopo un cambio di impostazioni): le frasi che teneva in sospeso
            # non esistono più, e il microfono sulla barra non avrebbe nessuno ad ascoltarlo.
            self.misuratore_loro.azzera()
            self.misuratore_mio.azzera()
            self.pannello_trattenute.svuota()
            self.pulsante_parla.rilascia()
        self.pulsante_parla.setEnabled(not spento)
        if self.riga_avviso.errore_in_vista():
            if fase == "errore":
                # Finché il motore resta in errore il motivo deve restare leggibile: sparirebbe in sei secondi
                # lasciando una barra ferma senza spiegazione (per esempio dopo un avvio non riuscito).
                self.riga_avviso.trattieni()
            elif precedente == "errore":
                self.riga_avviso.congeda(self.durata_avviso_ms, self.durata_dissolvenza_ms)
        self._aggiorna_in_call()
        self._aggiorna_suggerimento_fase()
        self._aggiorna_pulsante_parla()
        if self._sottotitolo is None:
            self._dipingi_sottotitolo()
        self._dipingi_frase_mia()
        self._pianifica_altezza()

    def _aggiorna_suggerimento_fase(self) -> None:
        motivo = self._ultimo_errore if self._fase == "errore" else ""
        intero = getattr(self, "_testo_fase", "")
        accorciata = bool(intero) and self.etichetta_fase.text() != intero
        self.etichetta_fase.setToolTip(motivo or (intero if accorciata else ""))
        self.punto_fase.setToolTip(motivo)

    @Slot(str, str, bool)
    def mostra_sottotitolo_loro(self, traduzione: str, originale: str, definitivo: bool) -> None:
        traduzione, originale = traduzione.strip(), originale.strip()
        principale = traduzione or originale
        self._sottotitolo = ((principale, originale if traduzione else "", definitivo, bool(traduzione))
                             if principale else None)
        self._dipingi_sottotitolo()
        self._pianifica_altezza()

    @Slot(str, str)
    def aggiungi_frase_mia(self, traduzione: str, originale: str) -> None:
        if not traduzione.strip():
            return
        if self._frasi_mie_superate:
            self._frasi_mie.clear()
            self._frasi_mie_superate = False
        self._frasi_mie.append((traduzione.strip(), originale.strip()))
        del self._frasi_mie[:-self.FRASI_MIE_IN_MEMORIA]
        self._dipingi_frase_mia()
        self._pianifica_altezza()

    @Slot(int, str, str)
    def trattieni_frase(self, id_frase: int, frase: str, dettaglio: str) -> None:
        self.pannello_trattenute.aggiungi(id_frase, frase, dettaglio)
        self._pianifica_altezza()

    @Slot(str)
    def mostra_avviso(self, testo: str) -> None:
        self._mostra_riga_avviso(testo, errore=False)

    @Slot(str)
    def mostra_avviso_importante(self, testo: str) -> None:
        """Per esempio «l'uscita predefinita di Windows è il microfono virtuale»: sei secondi non bastano per
        leggerlo e capirlo, resta trenta."""
        if not testo.strip():
            return
        self.riga_avviso.mostra(testo, False)
        self.riga_avviso.congeda(self.durata_avviso_importante_ms, self.durata_dissolvenza_ms)
        self._pianifica_altezza()

    @Slot(str, bool)
    def mostra_avviso_fisso(self, testo: str, rosso: bool) -> None:
        """Resta finché non arriva il testo vuoto: niente conto alla rovescia. Un altro avviso può passarci sopra;
        quando quello sparisce, questo torna."""
        if not testo.strip():
            fisso, self._avviso_fisso = self._avviso_fisso, None
            if fisso and self.riga_avviso.isVisible() and self.riga_avviso.testo.text() == fisso[0].strip():
                self.riga_avviso.congeda(0, self.durata_dissolvenza_ms)
            return
        self._avviso_fisso = (testo, bool(rosso))
        self.riga_avviso.mostra(testo, bool(rosso))
        self._pianifica_altezza()

    def _rimetti_avviso_fisso(self) -> None:
        if self._avviso_fisso is not None:
            QTimer.singleShot(0, lambda: self._avviso_fisso is not None and self.mostra_avviso_fisso(*self._avviso_fisso))

    @Slot(str, str)
    def mostra_blocco(self, testo: str, tipo: str) -> None:
        """La traduzione non può partire: stato rosso al posto di «Pronto», motivo sempre in vista, e una finestra
        con il rimedio (riscaricare il modello, o sceglierne uno locale)."""
        if not testo.strip():
            return
        self._blocco = (testo, tipo)
        self.mostra_allarme(testo, tipo)
        self.imposta_fase("pronto" if self._fase in ("pronto", "errore") else self._fase)

    @Slot()
    def chiudi_allarme(self) -> None:
        """Banco 1.13.1: cambiato il modello, restava aperta la finestra che parlava di quello di prima. La catena
        nuova rifà il controllo e, se serve, apre la sua."""
        if self._allarme is not None:
            self._allarme.done(0)
            self._allarme = None

    @Slot(str)
    def mostra_allarme(self, testo: str, tipo: str = "") -> None:
        """Una finestra sopra la barra, che resta finché non la chiudi: banco 1.12.6, un avviso sul modello di
        traduzione detto solo nella riga della barra spariva dopo pochi secondi e nessuno lo vedeva."""
        if not testo.strip():
            return
        from PySide6.QtWidgets import QMessageBox
        finestra = self._allarme
        if finestra is not None and tipo:
            finestra.done(0)   # una finestra di blocco ha i suoi pulsanti: si rifà da capo
            finestra = None
        if finestra is None:
            finestra = QMessageBox(QMessageBox.Icon.Critical if tipo else QMessageBox.Icon.Warning, "Call Bridge Translator",
                                   testo, QMessageBox.StandardButton.NoButton, self)
            if tipo == "manomesso":
                rimedio = finestra.addButton(_t("Riscarica"), QMessageBox.ButtonRole.AcceptRole)
                rimedio.clicked.connect(self.riscarica_modello.emit)
            elif tipo == "cloud":
                rimedio = finestra.addButton(_t("Apri Impostazioni"), QMessageBox.ButtonRole.AcceptRole)
                rimedio.clicked.connect(self.apri_impostazioni.emit)
            finestra.addButton(_t("Chiudi"), QMessageBox.ButtonRole.RejectRole)
            finestra.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
            finestra.setModal(False)
            finestra.setWindowModality(Qt.WindowModality.NonModal)
            finestra.finished.connect(lambda *_, f=finestra: self._allarme is f and setattr(self, "_allarme", None))
            self._allarme = finestra
        elif testo not in finestra.text():
            finestra.setText(f"{finestra.text()}\n\n{testo}")
        finestra.adjustSize()
        self._fuori_dalla_barra(finestra)
        finestra.show()
        finestra.raise_()
        finestra.activateWindow()
        if not tipo:
            self.mostra_avviso_importante(testo)
        # La barra può crescere subito dopo (riga d'avviso): si ricontrolla che non la copra.
        QTimer.singleShot(300, lambda f=finestra: self._allarme is f and (self._fuori_dalla_barra(f), f.raise_()))

    def allarme_in_vista(self, coperta) -> None:
        """L'avviso aperto non resta dietro un'altra finestra (`coperta`, il suo rettangolo): banco 1.13.3, apriva
        le Impostazioni e l'avviso del modello scartato spariva dietro. Si sposta a destra o a sinistra della
        finestra se c'è posto (altrimenti resta dov'è), e torna sopra a tutto."""
        finestra = self._allarme
        if finestra is None or not finestra.isVisible():
            return
        cornice = finestra.frameGeometry()
        schermo = finestra.screen() or self.screen()
        if cornice.intersects(coperta) and schermo is not None:
            libero = schermo.availableGeometry()
            y = max(libero.top(), min(cornice.top(), libero.bottom() + 1 - cornice.height()))
            if coperta.right() + 12 + cornice.width() - 1 <= libero.right():
                finestra.move(coperta.right() + 12, y)
            elif coperta.left() - 12 - cornice.width() >= libero.left():
                finestra.move(coperta.left() - 12 - cornice.width(), y)
        finestra.raise_()

    def _fuori_dalla_barra(self, finestra) -> None:
        """Banco 1.12.8 sul portatile: la finestra del modello bloccato si apriva al centro della barra (che sta
        sempre in primo piano) e Riscarica non si poteva cliccare. Ora si apre sopra la barra, o sotto se sopra
        non c'è posto, sempre dentro lo schermo."""
        schermo = self.screen()
        if schermo is None:
            return
        libero, barra, cornice = schermo.availableGeometry(), self.frameGeometry(), finestra.frameGeometry()
        larghezza, altezza = cornice.width(), cornice.height()
        x = max(libero.left(), min(barra.center().x() - larghezza // 2, libero.right() + 1 - larghezza))
        sopra, sotto = barra.top() - 12 - altezza, barra.bottom() + 13
        if sopra >= libero.top():
            y = sopra
        elif sotto + altezza - 1 <= libero.bottom():
            y = sotto
        else:   # schermo piccolo: dalla parte con più spazio, sempre dentro lo schermo
            y = libero.top() if barra.top() - libero.top() >= libero.bottom() - barra.bottom() else \
                libero.bottom() + 1 - altezza
        finestra.move(x, max(libero.top(), y))

    @Slot(str)
    def mostra_errore(self, testo: str) -> None:
        self._ultimo_errore = testo.strip()
        self._aggiorna_suggerimento_fase()
        self._mostra_riga_avviso(testo, errore=True)

    @Slot(object)
    def mostra_latenza(self, ms: dict) -> None:
        tempi = {k: float(v) for k, v in ms.items()
                 if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)}
        if not tempi:
            return
        principale = next((tempi[k] for k in ("primo_audio", "sottotitolo", "prima_frase", "riconoscimento")
                           if k in tempi), max(tempi.values()))
        self._ultimi_tempi["loro" if "sottotitolo" in tempi else "tu"] = tempi
        lenta = principale > SOGLIA_LATENZA_LENTA_MS
        self.distintivo_latenza.imposta(formatta_latenza(principale), AMBRA if lenta else GRIGIO, campione="0,0 s")
        righe = []
        for corsia, titolo in (("loro", _t("Chi parla nella call")), ("tu", _t("Tu"))):
            if corsia in self._ultimi_tempi:
                righe.append(titolo + ":")
                righe += [f"  {ETICHETTE_LATENZA.get(k, k.replace('_', ' ').capitalize())}: {formatta_latenza(v)}"
                          for k, v in sorted(self._ultimi_tempi[corsia].items(), key=lambda kv: _ORDINE_TEMPI(kv[0]))]
        self.distintivo_latenza.setToolTip("\n".join(righe))
        self.distintivo_latenza.setVisible(self._imp.mostra_tempi)
        self._adatta_fase()

    def riprendi_da(self, vecchia: "BarraSottotitoli") -> None:
        """Questa barra prende il posto di `vecchia`, rifatta nella nuova lingua dell'interfaccia: stessa fase, stesse
        frasi sullo schermo, stesse frasi in attesa di Invia/Scarta, stessi tempi, stesso posto."""
        self._ultimo_errore = vecchia._ultimo_errore
        self._blocco = vecchia._blocco
        self.imposta_fase(vecchia._fase)
        self._sottotitolo = vecchia._sottotitolo
        self._frasi_mie = list(vecchia._frasi_mie)
        self._frasi_mie_superate = vecchia._frasi_mie_superate
        for tempi in vecchia._ultimi_tempi.values():
            self.mostra_latenza(tempi)
        for id_frase, frase, dettaglio in list(vecchia.pannello_trattenute._coda):
            self.pannello_trattenute.aggiungi(id_frase, frase, dettaglio)
        avviso = vecchia.riga_avviso
        if not avviso.isHidden() and avviso.testo.text():
            self._mostra_riga_avviso(avviso.testo.text(), avviso.e_errore())
        self.aggiorna_resoconto()
        self._dipingi_sottotitolo()
        self._dipingi_frase_mia()
        self._ancora_in_basso = vecchia._ancora_in_basso
        self.assesta()
        vecchia_g = vecchia.geometry()
        y = vecchia_g.bottom() + 1 - self.height() if self._ancora_in_basso else vecchia_g.y()
        self._altezza_in_cambio = True
        try:
            self.move(vecchia_g.x(), y)
        finally:
            self._altezza_in_cambio = False

    # ---- disegno dei testi

    def _dipingi_sottotitolo(self) -> None:
        dimensione = self._imp.dimensione_testo + 3
        if self._sottotitolo is None:
            self.riga_loro.setFont(carattere(dimensione))
            _tingi(self.riga_loro, QColor(GRIGIO))
            principale, secondaria = self._testi_a_riposo()
            self.riga_loro.setText(principale)
            self.riga_originale.setText(secondaria)
            self.riga_originale.show()
            return
        testo, originale, definitivo, tradotto = self._sottotitolo
        if not tradotto:
            # Ancora senza traduzione (si sta ascoltando, o il traduttore non risponde): la lingua originale in
            # grigio, così non si scambia per la traduzione. Prova 1.11.96: con Ollama spento sembrava italiano.
            self.riga_loro.setFont(carattere(dimensione, corsivo=True))
            _tingi(self.riga_loro, QColor(GRIGIO))
        else:
            self.riga_loro.setFont(carattere(dimensione, QFont.Weight.DemiBold, corsivo=not definitivo))
            _tingi(self.riga_loro, colore(TESTO, 1.0 if definitivo else 0.62))
        self.riga_loro.setText(testo)
        self.riga_originale.setText(originale)
        self.riga_originale.setVisible(bool(originale) and self._imp.mostra_originale)

    def _testi_a_riposo(self) -> tuple[str, str]:
        if self._fase == "spento":
            # "spento" c'è solo all'avvio e dopo un cambio di impostazioni: si dice cosa sta succedendo, non
            # «non attiva» senza motivo (prova del setup 1.7.2). Se l'avvio fallisce arriva la fase "errore".
            return (_t("Preparo la traduzione…"),
                    _t("Carico riconoscimento vocale e traduzione. La prima volta Whisper si scarica: qualche minuto."))
        if self._fase == "errore":
            return (_t("Traduzione ferma per un errore."),
                    _t("Il motivo è nella riga rossa. Le impostazioni si aprono dall'ingranaggio."))
        tasto = self._imp.tasto_parla
        if self._imp.modalita_tasto == "alterna":
            come = _t('Per parlare premi {tasto} e ripremilo per finire, oppure tieni premuto il microfono.', tasto=tasto)
        else:
            come = _t('Per parlare tieni premuto {tasto}, oppure il microfono qui a destra.', tasto=tasto)
        return _t("I sottotitoli compaiono qui quando qualcuno parla."), come

    def _dipingi_frase_mia(self) -> None:
        if not self._frasi_mie:
            self.riga_mia.hide()
            return
        visibili = self._frasi_mie[-self.FRASI_MIE_VISIBILI:]
        testo = " ".join(traduzione for traduzione, _ in visibili)
        if len(visibili) < len(self._frasi_mie):
            testo = "… " + testo
        self.riga_mia.setText(_t('Tu → {testo}', testo=testo))
        # Il motore ripete l'originale dell'intero turno a ogni frase: nel suggerimento compare una volta sola.
        self.riga_mia.setToolTip(" ".join(dict.fromkeys(originale for _, originale in self._frasi_mie if originale)))
        _tingi(self.riga_mia, colore(ACCENTO, 0.45 if self._frasi_mie_superate else 1.0))
        self.riga_mia.show()

    def _mostra_riga_avviso(self, testo: str, errore: bool) -> None:
        if not testo.strip():
            return
        self.riga_avviso.mostra(testo, errore)
        if not (errore and self._fase == "errore"):
            self.riga_avviso.congeda(self.durata_avviso_ms, self.durata_dissolvenza_ms)
        self._pianifica_altezza()

    # ---- azioni dell'utente

    def inverti_lingue(self) -> None:
        # Un oggetto nuovo: quello vecchio può essere condiviso con la pipeline in corso, che lo aggiorna da sé.
        imp = replace(self._imp, mia_lingua=self._imp.lingua_interlocutore,
                      lingua_interlocutore=self._imp.mia_lingua)
        self.applica(imp)
        self.lingue_scelte.emit(imp.mia_lingua, imp.lingua_interlocutore)

    def alterna_voce_diretta(self) -> None:
        imp = replace(self._imp, voce_diretta=not self._imp.voce_diretta)
        self.applica(imp)
        self.voce_diretta_scelta.emit(imp.voce_diretta)

    def alterna_sottofondo(self) -> None:
        imp = replace(self._imp, voce_sottofondo=not self._imp.voce_sottofondo)
        self.applica(imp)
        self.sottofondo_scelto.emit(imp.voce_sottofondo)

    def alterna_muto(self) -> None:
        # Dalla 1.12 il Muto si salva (revisione di sicurezza M4): una barra riaperta riparte come l'avevi lasciata.
        muto = not self.pulsante_muto.acceso
        self._imp = replace(self._imp, muto=muto)
        self._mostra_muto(muto)
        self.muto_scelto.emit(muto)

    def alterna_resoconto(self) -> None:
        acceso = not self._imp.resoconto_call
        self._imp = replace(self._imp, resoconto_call=acceso)
        self.resoconto_scelto.emit(acceso)
        self.aggiorna_resoconto()

    def aggiorna_resoconto(self) -> None:
        """Stato del resoconto nel margine: chiesto al registro del processo ogni 2 s (e dopo ogni clic)."""
        from .resoconto_call import registro_se_aperto
        registro = registro_se_aperto()
        call = registro.call if registro is not None else None
        self.pulsante_resoconto.imposta(self._imp.resoconto_call,
                                        len(call.righe) if call is not None and self._imp.resoconto_call else None)
        self.pulsante_apri_resoconto.setVisible(self._imp.resoconto_call)
        self._posiziona_resoconto()

    def _posiziona_resoconto(self) -> None:
        y = self.height() - PulsanteResoconto.ALTEZZA - 1
        x = self.RAGGIO + 2
        self.pulsante_resoconto.move(x, y)
        self.pulsante_apri_resoconto.move(x + self.pulsante_resoconto.width() + 4, y)

    def apri_ultimo_resoconto(self) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        from .resoconto_call import ultimo_resoconto
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(ultimo_resoconto())))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._posiziona_resoconto()
        self._posiziona_info()
        if (not self._altezza_in_cambio and self._altezza_bersaglio and self.height() != self._altezza_bersaglio
                and self._animazione_altezza.state() != QVariantAnimation.State.Running
                and not self._fine_spostamento.isActive() and self._trascina is None):
            # L'altezza l'ha cambiata qualcun altro: Windows quando la barra passa su uno schermo con un'altra
            # scala (125 % / 100 %), oppure all'avvio. Prova 1.12.3: trascinata tra due schermi restava una linea
            # sottile, e sul portatile un avviso su due righe stava in una riga sola. Si rimette l'altezza giusta.
            QTimer.singleShot(0, self._ripara_altezza)

    def _ripara_altezza(self) -> None:
        import time as _time
        adesso = _time.monotonic()
        self._riparazioni = [t for t in self._riparazioni if adesso - t < 2.0] + [adesso]
        if len(self._riparazioni) > 6:
            return   # Windows insiste: niente braccio di ferro, ci si riprova al prossimo cambio di contenuto
        self._aggiorna_altezza(animata=False)

    def _cambio_schermo(self, *_):
        # Sul nuovo schermo i caratteri possono occupare un'altra altezza: si ricalcola tutto, da capo (la misura
        # logica del contenuto), senza fidarsi dell'altezza che la finestra ha in quel momento.
        if self._trascina is not None or self._fine_spostamento.isActive():
            return   # ancora in movimento: ci pensa la fine dello spostamento
        self._scegli_ancora()
        self._riparazioni.clear()
        self._altezza_bersaglio = 0
        self._aggiorna_altezza(animata=False)

    def _mostra_muto(self, muto: bool) -> None:
        self.pulsante_muto.imposta(muto)
        self.misuratore_mio.imposta_muto(muto)
        self._aggiorna_in_call()

    def _parla_dal_pulsante(self, premuto: bool) -> None:
        self._aggiorna_pulsante_parla()
        self.parla_premuto.emit(premuto)
        self._ponte.parla.emit(premuto)

    def _aggiorna_pulsante_parla(self) -> None:
        self.pulsante_parla.imposta_attivo(self.pulsante_parla.premuto() or self._fase == "registrazione")

    def _frase_decisa(self, id_frase: int, invia: bool) -> None:
        self._pianifica_altezza()
        self._ponte.conferma_frase.emit(id_frase, invia)

    # ---- misuratori

    def _fotogramma(self) -> None:
        dt = min(0.1, self._cronometro.nsecsElapsed() / 1e9)
        self._cronometro.restart()
        in_movimento = [m.avanza(dt) for m in (self.misuratore_loro, self.misuratore_mio)]
        if not any(in_movimento):
            self._orologio_misuratori.stop()

    # ---- altezza della barra

    def sizeHint(self) -> QSize:
        return QSize(self.LARGHEZZA, self._altezza_contenuto())

    def assesta(self) -> None:
        """Porta subito a termine le transizioni in corso. Serve ad anteprime e test, non al normale uso."""
        self._ricalcolo_altezza.stop()
        self._aggiorna_altezza(animata=False)
        self.misuratore_loro.assesta()
        self.misuratore_mio.assesta()

    def _altezza_contenuto(self) -> int:
        self._colonna.invalidate()
        self._colonna.activate()
        if self._colonna.hasHeightForWidth():
            return self._colonna.totalHeightForWidth(self.LARGHEZZA)
        return self._colonna.totalSizeHint().height()

    def _pianifica_altezza(self) -> None:
        if not self._ricalcolo_altezza.isActive():
            self._ricalcolo_altezza.start()

    def _aggiorna_altezza(self, animata: bool = True) -> None:
        altezza = self._altezza_contenuto()
        self._contenuto.setGeometry(0, 0, self.LARGHEZZA, altezza)
        in_corso = self._animazione_altezza.state() == QVariantAnimation.State.Running
        if altezza == self._altezza_bersaglio and (in_corso and animata or self.height() == altezza):
            return
        self._altezza_bersaglio = altezza
        self._animazione_altezza.stop()
        if not animata or not self.isVisible() or self.durata_altezza_ms <= 0:
            self._imposta_altezza(altezza)
            return
        self._animazione_altezza.setDuration(self.durata_altezza_ms)
        self._animazione_altezza.setStartValue(float(self.height()))
        self._animazione_altezza.setEndValue(float(altezza))
        self._animazione_altezza.start()

    def _scegli_ancora(self) -> None:
        # In basso sullo schermo la barra cresce verso l'alto, come i sottotitoli; in alto cresce verso il basso.
        # Si decide solo quando la barra viene posata, non a ogni cambio di altezza: altrimenti vicino alla
        # metà dello schermo crescere e accorciarsi la farebbero scivolare.
        schermo = self.screen()
        self._ancora_in_basso = (schermo is not None
                                 and self.geometry().center().y() > schermo.availableGeometry().center().y())

    def _imposta_altezza(self, altezza: float) -> None:
        schermo = self.screen()
        massima = schermo.availableGeometry().height() if schermo is not None else 2000
        altezza = max(self.ALTEZZA_MINIMA, min(int(round(altezza)), massima))
        geometria = self.geometry()
        y = geometria.y() + geometria.height() - altezza if self._ancora_in_basso else geometria.y()
        self._altezza_in_cambio = True
        try:
            self.setGeometry(geometria.x(), y, self.LARGHEZZA, altezza)
        finally:
            self._altezza_in_cambio = False

    # ---- finestra

    def showEvent(self, e):
        super().showEvent(e)
        self._non_attivare_mai()
        self._escludi_da_cattura(self._imp.nascondi_in_condivisione)
        self._scegli_ancora()
        self._aggiorna_altezza(animata=False)
        finestra = self.windowHandle()
        if finestra is not None and not self._schermo_collegato:
            finestra.screenChanged.connect(self._cambio_schermo)
            self._schermo_collegato = True

    def moveEvent(self, e):
        super().moveEvent(e)
        if not self._altezza_in_cambio:
            self._scegli_ancora()
            if self.isVisible():
                self._fine_spostamento.start()   # a spostamento finito: altezza giusta per lo schermo d'arrivo

    def hideEvent(self, e):
        # Un microfono rimasto aperto a barra nascosta sarebbe un problema serio: si chiude sempre.
        self.pulsante_parla.rilascia()
        self._orologio_misuratori.stop()
        super().hideEvent(e)

    def closeEvent(self, e):
        self.pulsante_parla.rilascia()
        for figlia in self.findChildren(QWidget):
            # Qt non chiude da solo le finestre figlie: le impostazioni resterebbero aperte senza più la barra.
            if figlia.isWindow():
                figlia.close()
        super().closeEvent(e)

    def _non_attivare_mai(self) -> None:
        """Windows: un clic sulla barra non deve togliere il fuoco a Zoom o Teams."""
        if sys.platform != "win32":
            return
        try:
            import ctypes
            from ctypes import wintypes

            stile_esteso, non_attivare = -20, 0x08000000  # GWL_EXSTYLE, WS_EX_NOACTIVATE
            utente = ctypes.windll.user32
            leggi = getattr(utente, "GetWindowLongPtrW", utente.GetWindowLongW)
            scrivi = getattr(utente, "SetWindowLongPtrW", utente.SetWindowLongW)
            leggi.restype = scrivi.restype = ctypes.c_ssize_t
            leggi.argtypes = [wintypes.HWND, ctypes.c_int]
            scrivi.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
            maniglia = wintypes.HWND(int(self.winId()))
            scrivi(maniglia, stile_esteso, leggi(maniglia, stile_esteso) | non_attivare)
        except Exception:  # noqa: BLE001 - Qt imposta già lo stesso stile: questa è solo una seconda cintura
            pass

    def _escludi_da_cattura(self, nascondi: bool) -> bool:
        """Windows 10 2004+: la barra resta visibile a te ma esce nera/assente da condivisioni, registrazioni e
        screenshot (WDA_EXCLUDEFROMCAPTURE). Sulla barra passano frasi e dati della chiamata: non vanno condivisi."""
        if sys.platform != "win32" or not self.testAttribute(Qt.WidgetAttribute.WA_WState_Created):
            return False
        try:
            import ctypes
            from ctypes import wintypes

            escludi, nessuna = 0x11, 0x0  # WDA_EXCLUDEFROMCAPTURE, WDA_NONE
            utente = ctypes.windll.user32
            utente.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
            return bool(utente.SetWindowDisplayAffinity(wintypes.HWND(int(self.winId())), escludi if nascondi else nessuna))
        except Exception:  # noqa: BLE001
            return False

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(colore("#FFFFFF", 0.07), 1))
        p.setBrush(colore(SFONDO, self._opacita))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), self.RAGGIO, self.RAGGIO)
        if not self.mostrato("versione"):
            return
        p.setFont(self._carattere_versione)
        p.setPen(colore(GRIGIO, 0.55))
        p.drawText(QRectF(self.rect()).adjusted(0, 0, -self.RAGGIO - 4, -1),
                   Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom, self.testo_versione())

    def testo_versione(self) -> str:
        return self.versione if self.versione == "sviluppo" else f"v{self.versione}"

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            finestra = self.windowHandle()
            # Lo spostamento lo fa Windows (come per la barra del titolo): cambia scala una volta sola passando
            # da uno schermo all'altro. Dove non si può (prove senza schermo) la barra si sposta da sé.
            if sys.platform == "win32" and finestra is not None and finestra.startSystemMove():
                self._trascina = None
            else:
                self._trascina = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
            e.accept()

    def mouseMoveEvent(self, e):
        if self._trascina is not None and e.buttons() & Qt.MouseButton.LeftButton:
            self.move(e.globalPosition().toPoint() - self._trascina)
            e.accept()

    def mouseReleaseEvent(self, e):
        trascinava, self._trascina = self._trascina is not None, None
        if trascinava:
            self._cambio_schermo()   # posata la barra, magari su un altro schermo: altezza e verso giusti
        e.accept()
