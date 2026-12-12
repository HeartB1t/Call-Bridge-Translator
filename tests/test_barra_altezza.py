"""La barra torna alla sua altezza se qualcun altro (Windows, cambio di schermo) la cambia.

Prova 1.12.3: trascinata da uno schermo all'altro diventava una linea sottile e non tornava più grande."""
import tempfile

import pytest

import vb.qt_senza_schermo as _senza_schermo
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from vb.barra_sottotitoli import BarraSottotitoli
from vb.impostazioni import Impostazioni
from vb.ponte_segnali_qt import PonteEventi


@pytest.fixture
def barra(monkeypatch):
    cartella = tempfile.mkdtemp()
    monkeypatch.setenv("APPDATA", cartella)
    monkeypatch.setenv("VB_SENZA_DISPOSITIVI", "1")
    app = QApplication.instance() or QApplication([])
    ponte = PonteEventi()
    b = BarraSottotitoli(Impostazioni(), ponte)
    b.durata_altezza_ms = 0
    b.move(20, 20)
    b.show()
    ponte.stato("pronto")
    app.processEvents()
    b.assesta()
    yield b, ponte, app
    b.close()


def _aspetta(app, volte=5):
    for _ in range(volte):
        app.processEvents()


def test_schiacciata_da_fuori_torna_alla_sua_altezza(barra):
    b, _, app = barra
    giusta = b.height()
    assert giusta == b.sizeHint().height() and giusta > 40
    b.resize(b.width(), 3)          # quello che faceva Windows passando su un altro schermo
    _aspetta(app)
    assert b.height() == giusta


def test_avviso_lungo_non_resta_in_una_riga_se_windows_cambia_l_altezza(barra):
    b, ponte, app = barra
    ponte.avviso_importante("I modelli scelti chiedono più memoria video di quella che ha la scheda di questo PC: "
                            "le frasi arriveranno più lente. Apri Impostazioni per scegliere modelli più piccoli.")
    _aspetta(app)
    b.assesta()
    giusta = b.height()
    b.resize(b.width(), giusta - 20)
    _aspetta(app)
    assert b.height() == giusta
    r = b.riga_avviso
    assert r.testo.height() >= r.testo.heightForWidth(r.testo.width()), "avviso tagliato"


def test_niente_braccio_di_ferro_se_windows_insiste(barra, monkeypatch):
    b, _, app = barra
    chiamate = []
    vera = b._aggiorna_altezza
    monkeypatch.setattr(b, "_aggiorna_altezza", lambda animata=True: (chiamate.append(1), vera(animata=animata)))
    for _ in range(20):
        b.resize(b.width(), 3)
        _aspetta(app, 2)
    assert len(chiamate) <= 7


def test_posata_dopo_il_trascinamento_ricalcola(barra):
    b, _, app = barra
    giusta = b.height()
    centro = QPointF(30, 10)
    premi = QMouseEvent(QMouseEvent.Type.MouseButtonPress, centro, b.mapToGlobal(centro), Qt.MouseButton.LeftButton,
                        Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    b.mousePressEvent(premi)
    b._altezza_in_cambio = True     # come se il cambio arrivasse durante il trascinamento
    b.resize(b.width(), 5)
    b._altezza_in_cambio = False
    lascia = QMouseEvent(QMouseEvent.Type.MouseButtonRelease, centro, b.mapToGlobal(centro), Qt.MouseButton.LeftButton,
                         Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
    b.mouseReleaseEvent(lascia)
    _aspetta(app)
    assert b.height() == giusta
