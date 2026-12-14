"""Tasto push-to-talk con l'API ufficiale di Windows (RegisterHotKey), senza hook globale della tastiera.

Perché: un hook globale (SetWindowsHookEx / pynput) vede OGNI tasto premuto, ed è esattamente ciò che fa
un keylogger; un EDR lo segnala e in un ambiente aziendale è giustamente sospetto.
RegisterHotKey chiede a Windows di avvisarci solo per la NOSTRA combinazione; gli altri tasti non li vediamo mai.

Due modalità:
- "alterna": premi una volta per iniziare a parlare, di nuovo per finire. Solo RegisterHotKey, zero polling.
- "tieni":   tieni premuto. RegisterHotKey segnala la pressione; il rilascio si legge interrogando
             SOLO quel tasto (GetAsyncKeyState su un singolo codice) finché non torna su, poi ci si ferma.
"""
from __future__ import annotations

import ctypes
import logging
import sys
import threading
import time
from collections.abc import Callable
from .interfaccia import t as _t

log = logging.getLogger("voicebridge.tasto")

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
WM_HOTKEY, WM_QUIT = 0x0312, 0x0012
_MODIFICATORI = {"ctrl": MOD_CONTROL, "alt": MOD_ALT, "shift": MOD_SHIFT, "cmd": MOD_WIN, "meta": MOD_WIN,
                 "win": MOD_WIN, "control": MOD_CONTROL, "maiusc": MOD_SHIFT}
_VK_MOD = {MOD_CONTROL: 0x11, MOD_ALT: 0x12, MOD_SHIFT: 0x10, MOD_WIN: 0x5B}
_VK_NOMI = {"space": 0x20, "spazio": 0x20, "enter": 0x0D, "return": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B,
            "backspace": 0x08, "insert": 0x2D, "ins": 0x2D, "delete": 0x2E, "del": 0x2E, "home": 0x24, "end": 0x23,
            "pgup": 0x21, "pgdown": 0x22, "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
            "pause": 0x13, "scrolllock": 0x91, "`": 0xC0, "-": 0xBD, "=": 0xBB, "[": 0xDB, "]": 0xDD,
            ";": 0xBA, "'": 0xDE, ",": 0xBC, ".": 0xBE, "/": 0xBF, "\\": 0xDC}


def combinazione_windows(testo: str) -> tuple[int, int]:
    """'Ctrl+Alt+Space' -> (MOD_CONTROL|MOD_ALT, VK_SPACE). Formato di QKeySequence.toString()."""
    parti = [p.strip().lower() for p in testo.replace(" + ", "+").split("+") if p.strip()]
    if not parti:
        raise ValueError(_t("combinazione vuota"))
    mod, tasto = 0, None
    for p in parti:
        if p in _MODIFICATORI:
            mod |= _MODIFICATORI[p]
        elif tasto is None:
            tasto = p
        else:
            raise ValueError(_t('un solo tasto principale ammesso: {testo}', testo=testo))
    if tasto is None:
        raise ValueError(_t("serve un tasto oltre ai modificatori (es. Ctrl+Space o F8)"))
    if len(tasto) == 1 and tasto.isalnum():
        vk = ord(tasto.upper())
    elif tasto.startswith("f") and tasto[1:].isdigit() and 1 <= int(tasto[1:]) <= 24:
        vk = 0x6F + int(tasto[1:])
    elif tasto in _VK_NOMI:
        vk = _VK_NOMI[tasto]
    else:
        raise ValueError(_t('tasto non supportato: {tasto}', tasto=tasto))
    return mod, vk


def tasti_da_controllare(mod: int, vk: int) -> list[int]:
    """Per la modalità 'tieni': il rilascio di uno qualunque di questi tasti chiude la frase."""
    return [vk] + [v for m, v in _VK_MOD.items() if mod & m]


class AutomaPushToTalk:
    """Logica pura, testabile: trasforma gli eventi 'hotkey premuto' / 'tasto su' in inizio/fine parlato."""

    def __init__(self, modalita: str, on_cambio: Callable[[bool], None]):
        if modalita not in ("tieni", "alterna"):
            raise ValueError(modalita)
        self.modalita, self.on_cambio = modalita, on_cambio
        self.attivo = False

    def hotkey(self) -> bool:
        """Restituisce True se bisogna iniziare a osservare il rilascio."""
        if self.modalita == "alterna":
            self.attivo = not self.attivo
            self.on_cambio(self.attivo)
            return False
        if not self.attivo:
            self.attivo = True
            self.on_cambio(True)
            return True
        return False

    def rilasciato(self) -> None:
        if self.modalita == "tieni" and self.attivo:
            self.attivo = False
            self.on_cambio(False)


class TastoRegisterHotKey:
    ID = 0xB1D6

    def __init__(self, combinazione: str, on_cambio: Callable[[bool], None], modalita: str = "tieni"):
        if sys.platform != "win32":
            raise RuntimeError(_t("RegisterHotKey esiste solo su Windows"))
        self.mod, self.vk = combinazione_windows(combinazione)
        self.combinazione = combinazione
        self.automa = AutomaPushToTalk(modalita, on_cambio)
        self._thread: threading.Thread | None = None
        self._id_thread = 0
        self._pronto = threading.Event()
        self._errore: str | None = None

    def avvia(self) -> None:
        self._thread = threading.Thread(target=self._ciclo, daemon=True, name="hotkey")
        self._thread.start()
        self._pronto.wait(2)
        if self._errore:
            raise RuntimeError(self._errore)

    def _ciclo(self) -> None:
        from ctypes import wintypes
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        self._id_thread = kernel32.GetCurrentThreadId()
        if not user32.RegisterHotKey(None, self.ID, self.mod | MOD_NOREPEAT, self.vk):
            self._errore = (_t("La combinazione {combinazione} è già usata da un altro programma, spesso un'altra finestra di Call Bridge Translator ancora aperta (chiudila e riapri Call Bridge Translator). Altrimenti scegline un'altra in Impostazioni › Audio", combinazione=self.combinazione))
            self._pronto.set()
            return
        self._pronto.set()
        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY and msg.wParam == self.ID and self.automa.hotkey():
                    self._attendi_rilascio(user32)
        finally:
            user32.UnregisterHotKey(None, self.ID)

    def _attendi_rilascio(self, user32) -> None:
        tasti = tasti_da_controllare(self.mod, self.vk)
        while all(user32.GetAsyncKeyState(vk) & 0x8000 for vk in tasti):
            time.sleep(0.015)
        self.automa.rilasciato()

    def ferma(self) -> None:
        if self._id_thread:
            ctypes.windll.user32.PostThreadMessageW(self._id_thread, WM_QUIT, 0, 0)


def crea_tasto(combinazione: str, on_cambio: Callable[[bool], None], modalita: str = "tieni"):
    """Su Windows RegisterHotKey; su Linux (e Mac) l'ascoltatore pynput."""
    if sys.platform == "win32":
        return TastoRegisterHotKey(combinazione, on_cambio, modalita)
    from .tasto_push_to_talk import TastoPushToTalk
    log.info("RegisterHotKey non disponibile su %s: uso pynput (su Linux funziona sotto Xorg)", sys.platform)
    return TastoPushToTalk(combinazione, on_cambio)
