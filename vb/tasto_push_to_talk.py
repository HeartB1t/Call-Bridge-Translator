"""Tasto globale push-to-talk: funziona anche quando Zoom o Teams hanno il focus.

Tieni premuto -> registra. Rilasci -> la frase è finita e parte subito la traduzione (niente attesa del silenzio).
Consiglio: evita Spazio da solo, in Zoom tenere Spazio riattiva temporaneamente il microfono.
"""
from __future__ import annotations

from collections.abc import Callable

_ALIAS = {"control": "ctrl", "ctl": "ctrl", "maiusc": "shift", "alt gr": "alt_gr", "altgr": "alt_gr",
          "win": "cmd", "meta": "cmd", "spazio": "space", "esc": "esc", "invio": "enter", "return": "enter"}


def interpreta_combinazione(testo: str) -> frozenset[str]:
    """'Ctrl+Space' -> {'ctrl','space'}; 'F8' -> {'f8'}. Formato di QKeySequence.toString()."""
    parti = [p.strip().lower() for p in testo.replace(" + ", "+").split("+") if p.strip()]
    return frozenset(_ALIAS.get(p, p) for p in parti)


def nome_tasto(tasto) -> str:
    """Normalizza un tasto pynput in un nome confrontabile con interpreta_combinazione."""
    nome = getattr(tasto, "name", None)
    if nome:
        for prefisso in ("ctrl", "shift", "alt_gr", "alt", "cmd"):
            if nome.startswith(prefisso):
                return prefisso
        return nome.lower()
    char = getattr(tasto, "char", None)
    if char:
        if len(char) == 1 and ord(char) < 32:  # Ctrl+lettera arriva come carattere di controllo
            return chr(ord(char) + 96)
        return char.lower()
    vk = getattr(tasto, "vk", None)
    if vk and 0x70 <= vk <= 0x87:
        return f"f{vk - 0x6F}"
    return str(tasto).lower()


class StatoCombinazione:
    """Logica pura (testabile): decide quando la combinazione è premuta o rilasciata."""

    def __init__(self, combinazione: frozenset[str], on_cambio: Callable[[bool], None]):
        self.combinazione, self.on_cambio = combinazione, on_cambio
        self.premuti: set[str] = set()
        self.attivo = False

    def premi(self, nome: str) -> None:
        self.premuti.add(nome)
        if not self.attivo and self.combinazione and self.combinazione <= self.premuti:
            self.attivo = True
            self.on_cambio(True)

    def rilascia(self, nome: str) -> None:
        self.premuti.discard(nome)
        if self.attivo and nome in self.combinazione:
            self.attivo = False
            self.on_cambio(False)


class TastoPushToTalk:
    def __init__(self, combinazione: str, on_cambio: Callable[[bool], None]):
        self.stato = StatoCombinazione(interpreta_combinazione(combinazione), on_cambio)
        self._ascoltatore = None

    def avvia(self) -> None:
        from pynput import keyboard
        self._ascoltatore = keyboard.Listener(on_press=lambda k: self.stato.premi(nome_tasto(k)),
                                              on_release=lambda k: self.stato.rilascia(nome_tasto(k)))
        self._ascoltatore.daemon = True
        self._ascoltatore.start()

    def ferma(self) -> None:
        if self._ascoltatore:
            self._ascoltatore.stop()
