"""Tema scuro minimale condiviso da barra e impostazioni."""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QObject
from PySide6.QtGui import QColor, QFont

ACCENTO = "#E8552B"
SFONDO = "#15171C"
CARTA = "#1E2128"
TESTO = "#F3F4F6"
GRIGIO = "#8A90A0"
AMBRA = "#FFB020"
VERDE = "#3DDC84"
ROSSO = "#FF5C7A"

CAMPO = "#262A33"
BORDO = "#333844"
BORDO_TENUE = "#2A2E37"
DISATTIVO = "#5F6573"

# Caratteri di Windows per le scritture che Segoe UI non copre bene: vanno prima, così testo e misure della barra
# usano quelli giusti invece di un ripiego qualsiasi. Tutti di serie in Windows 10/11 (C:\Windows\Fonts); la copertura
# dei caratteri di ogni lingua è stata controllata su Windows 11 (12 dic 2026). Segoe UI basta per le scritture latine,
# greco, cirillico (anche ҡ ҙ ҷ ң), armeno, georgiano, ebraico (con ײַ) e arabo (anche persiano, pashto, sindhi, urdu).
_INDIANE = ("hi", "mr", "bn", "te", "ta", "gu", "kn", "ml", "pa", "ne", "as", "sa", "si")
_PER_LINGUA = {
    "zh": "Microsoft YaHei UI", "yue": "Microsoft JhengHei UI", "ja": "Yu Gothic UI", "ko": "Malgun Gothic",
    **{codice: "Nirmala UI" for codice in _INDIANE},
    "th": "Leelawadee UI", "lo": "Leelawadee UI", "km": "Leelawadee UI",
    "my": "Myanmar Text", "am": "Ebrima", "bo": "Microsoft Himalaya",
    # lingue «solo menu» (1.13): scelti tra i caratteri di serie di Windows 10/11, NON ancora controllati sul PC
    **{codice: "Nirmala UI" for codice in ("or", "kok", "mai", "bho", "doi", "brx", "sat", "mni")},
    "zh_tw": "Microsoft JhengHei UI", "dz": "Microsoft Himalaya", "ti": "Ebrima", "zgh": "Ebrima",
    "iu": "Gadugi", "chr": "Gadugi", "dv": "MV Boli",
}


def _famiglie() -> list[str]:
    from .interfaccia import lingua
    prima = _PER_LINGUA.get(lingua())
    return ([prima] if prima else []) + ["Segoe UI", "Inter"]


FAMIGLIE = _famiglie()
_CSS_FAMIGLIE = ", ".join(f'"{f}"' for f in FAMIGLIE)


def colore(esadecimale: str, alfa: float = 1.0) -> QColor:
    c = QColor(esadecimale)
    c.setAlphaF(alfa)
    return c


def carattere(pixel: int, peso: QFont.Weight = QFont.Weight.Normal, corsivo: bool = False) -> QFont:
    f = QFont()
    f.setFamilies(FAMIGLIE)
    f.setStyleHint(QFont.StyleHint.SansSerif)
    f.setPixelSize(pixel)
    f.setWeight(peso)
    f.setItalic(corsivo)
    return f


def applica_direzione(app) -> None:
    """Arabo, urdu, persiano, ebraico, pashto, sindhi e yiddish si leggono da destra: tutta l'interfaccia si specchia."""
    from PySide6.QtCore import Qt
    from .interfaccia import da_destra
    app.setLayoutDirection(Qt.LayoutDirection.RightToLeft if da_destra() else Qt.LayoutDirection.LeftToRight)


def prepara_applicazione(app) -> None:
    """Da chiamare una volta sulla QApplication: stessa resa su ogni sistema e finestre native scure.

    I fogli di stile si appoggiano allo stile di base: con quello nativo di Windows tendine, cursori ed
    elenchi cambiano aspetto da una versione all'altra, con Fusion restano come nelle anteprime.
    """
    app.setStyle("Fusion")
    applica_icona(app)
    applica_direzione(app)
    try:
        from PySide6.QtCore import Qt

        app.styleHints().setColorScheme(Qt.ColorScheme.Dark)
    except AttributeError:  # Qt precedente alla 6.8: resta barra_titolo_scura() per le singole finestre
        pass


RIGHE_TENDINA = 12


def tendina_scorrevole(tendina, righe: int = RIGHE_TENDINA):
    """Una tendina lunga (100 lingue, voci, dispositivi) si apre con al massimo `righe` voci e una barra di
    scorrimento. Prova 1.12.1 sul portatile (1536x864): l'elenco delle lingue occupava tutto lo schermo, tagliato
    e senza barra. Serve anche «combobox-popup: 0» nel foglio di stile: Qt tiene la barra spenta in quel caso."""
    from PySide6.QtCore import Qt
    tendina.setMaxVisibleItems(righe)
    tendina.view().setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    # La rotella sopra una tendina non ancora cliccata scorre la pagina, non cambia il valore (prova 1.12.1:
    # scorrendo la scheda Motori è cambiato il modello di Ollama senza volerlo).
    tendina.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    tendina.installEventFilter(_FILTRO_ROTELLA)
    return tendina


class _RotellaSoloColFuoco(QObject):
    def eventFilter(self, oggetto, evento):
        from PySide6.QtCore import QEvent
        from PySide6.QtWidgets import QApplication
        if evento.type() == QEvent.Type.Wheel and not oggetto.hasFocus():
            genitore = oggetto.parentWidget()
            if genitore is not None:
                QApplication.sendEvent(genitore, evento)
            return True
        return False


_FILTRO_ROTELLA = _RotellaSoloColFuoco()


def barra_titolo_scura(finestra) -> None:
    """Su Windows la barra del titolo nativa resta chiara anche con un tema scuro: la allinea."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes

        usa_modo_scuro = 20  # DWMWA_USE_IMMERSIVE_DARK_MODE
        acceso = ctypes.c_int(1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            wintypes.HWND(int(finestra.winId())), usa_modo_scuro, ctypes.byref(acceso), ctypes.sizeof(acceso))
    except Exception:  # noqa: BLE001 - è solo estetica: non deve mai impedire l'apertura della finestra
        pass


# Il riquadro a discesa di una tendina è una finestra a sé: va vestito direttamente, non eredita lo sfondo.
STILE_RIQUADRO_TENDINA = f"QComboBoxPrivateContainer {{ background: {CAMPO}; border: 1px solid {BORDO}; }}"
# L'elenco dei suggerimenti di una tendina scrivibile è una finestra a sé: il foglio di stile della finestra non ci
# arriva. Niente margine interno: Qt calcola l'altezza dalle sole righe e comparirebbe una barra di scorrimento.
STILE_SUGGERIMENTI_TENDINA = f"""
QAbstractItemView {{ background: {CAMPO}; color: {TESTO}; border: 1px solid {BORDO}; padding: 0; outline: none;
    font-family: {_CSS_FAMIGLIE}, sans-serif; font-size: 13px; }}
QAbstractItemView::item {{ padding: 6px 8px; min-height: 22px; border-radius: 5px; color: {TESTO}; }}
QAbstractItemView::item:selected {{ background: #3A3F4B; color: {TESTO}; }}
"""

STILE_SUGGERIMENTO = f"""
QToolTip {{ background: {CAMPO}; color: {TESTO}; border: 1px solid {BORDO}; padding: 4px 8px; font-size: 12px; }}
"""

FOGLIO_STILE = f"""
QWidget {{ color: {TESTO}; font-family: {_CSS_FAMIGLIE}, sans-serif; font-size: 13px; }}
QDialog {{ background: {SFONDO}; }}

QTabWidget::pane {{ border: 1px solid {BORDO_TENUE}; border-radius: 12px; background: {CARTA}; top: -1px; }}
QTabBar {{ qproperty-drawBase: 0; background: transparent; }}
QTabBar::tab {{
    background: transparent; color: {GRIGIO}; padding: 8px 2px 9px 2px; margin: 0 20px 0 2px;
    border: none; border-bottom: 2px solid transparent; font-weight: 500;
}}
QTabBar::tab:hover {{ color: {TESTO}; }}
QTabBar::tab:selected {{ color: {TESTO}; border-bottom: 2px solid {ACCENTO}; }}
QTabBar::tab:focus {{ color: {TESTO}; }}

QLabel#etichetta {{ color: #C4C8D2; }}
QLabel#sezione {{ color: {TESTO}; font-weight: 600; }}
QLabel#aiuto {{ color: {GRIGIO}; font-size: 12px; }}
QLabel#avviso {{ color: {AMBRA}; font-size: 12px; }}
QLabel#errore {{ color: {ROSSO}; font-size: 12px; }}
QLabel#valore {{ color: {GRIGIO}; }}

QComboBox, QLineEdit {{
    background: {CAMPO}; border: 1px solid {BORDO}; border-radius: 7px; padding: 6px 10px; min-height: 20px;
    selection-background-color: {ACCENTO}; selection-color: white;
}}
QLineEdit {{ padding-left: 8px; }}
/* Elenco sotto la tendina con al massimo maxVisibleItems voci e barra di scorrimento. Senza, Fusion apre l'elenco
   intero sopra la voce scelta: con 100 lingue occupava tutto lo schermo, tagliato e senza barra (prova 1.12.1 sul
   portatile, schermo 1536x864). */
QComboBox {{ combobox-popup: 0; }}
QComboBox QLineEdit {{ background: transparent; border: none; padding: 0; min-height: 0; }}
QComboBox:hover, QLineEdit:hover {{ border-color: #454B59; }}
QComboBox:focus, QLineEdit:focus {{ border-color: {ACCENTO}; }}
QComboBox:disabled, QLineEdit:disabled {{ color: {DISATTIVO}; }}
QComboBox::drop-down {{ border: none; width: 30px; }}
QComboBox::down-arrow {{ image: none; }}
QComboBox QAbstractItemView {{ background: {CAMPO}; border: none; padding: 4px; outline: none; }}
QComboBox QAbstractItemView::item {{ padding: 6px 8px; min-height: 22px; border-radius: 5px; color: {TESTO}; }}
QComboBox QAbstractItemView::item:selected {{ background: #3A3F4B; color: {TESTO}; }}
QComboBox QAbstractItemView::item:disabled {{ background: transparent; color: {DISATTIVO}; }}
QKeySequenceEdit {{ border: none; background: transparent; padding: 0; }}

QSlider::groove:horizontal {{ height: 4px; background: {BORDO}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENTO}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 16px; margin: -6px 0; border-radius: 8px; background: {TESTO}; }}
QSlider::handle:horizontal:focus {{ background: white; border: 2px solid {ACCENTO}; }}
/* Spento si vede spento (prova 1.12.1: «Volume del sottofondo» sembrava attivo con il sottofondo spento). */
QSlider::sub-page:horizontal:disabled {{ background: {BORDO}; }}
QSlider::handle:horizontal:disabled {{ background: {DISATTIVO}; }}
QLabel#valore:disabled, QLabel#etichetta:disabled {{ color: {DISATTIVO}; }}

QPushButton {{ background: {CAMPO}; border: 1px solid {BORDO}; border-radius: 7px; padding: 6px 14px; min-height: 20px; }}
QPushButton:hover {{ border-color: {GRIGIO}; }}
QPushButton:focus {{ border-color: {ACCENTO}; }}
QPushButton:pressed {{ background: #2E333D; }}
QPushButton:disabled {{ color: {DISATTIVO}; }}
QPushButton#primario {{ background: {ACCENTO}; border-color: {ACCENTO}; color: white; font-weight: 600; }}
QPushButton#primario:hover {{ background: #F0623A; border-color: #F0623A; }}
QPushButton#primario:focus {{ border-color: white; }}
QPushButton#collegamento {{ background: transparent; border: none; color: {GRIGIO}; padding: 6px 4px; }}
QPushButton#collegamento:hover {{ color: {ACCENTO}; text-decoration: underline; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #5A6170; border-radius: 3px; min-height: 24px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
{STILE_SUGGERIMENTO}
"""


ICONA = Path(__file__).resolve().parent.parent / "data" / "voicebridge.ico"


def applica_icona(app) -> None:
    """Icona di Call Bridge Translator per tutte le finestre e, su Windows, sulla barra delle applicazioni: senza un
    AppUserModelID proprio Windows raggruppa la finestra sotto pythonw.exe e mostra l'icona di Python."""
    from PySide6.QtGui import QIcon

    if ICONA.is_file():
        app.setWindowIcon(QIcon(str(ICONA)))
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("CallBridgeTranslator.App")
        except (AttributeError, OSError):
            pass


def _aggiorna_caratteri() -> None:
    """Cambio della lingua dell'interfaccia a programma aperto: caratteri giusti per la nuova scrittura (cinese,
    giapponese, coreano, lingue indiane) nelle finestre che si costruiscono da qui in poi."""
    global _CSS_FAMIGLIE
    FAMIGLIE[:] = _famiglie()
    nuovo = ", ".join(f'"{f}"' for f in FAMIGLIE)
    for nome in ("STILE_SUGGERIMENTI_TENDINA", "FOGLIO_STILE"):
        globals()[nome] = globals()[nome].replace(_CSS_FAMIGLIE, nuovo)
    _CSS_FAMIGLIE = nuovo


def _registra_caratteri() -> None:
    from .interfaccia import _testi_fissi
    _testi_fissi.append(_aggiorna_caratteri)


_registra_caratteri()
