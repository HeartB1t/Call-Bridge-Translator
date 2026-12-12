"""Lingua dell'interfaccia di Call Bridge (barra, Impostazioni, configurazione guidata, messaggi).

È distinta dalle lingue della call: si può avere l'interfaccia in tedesco e tradurre una call dall'italiano al
giapponese. L'italiano è la lingua di partenza: ogni testo si scrive in italiano nel codice, dentro t(...), e il
testo italiano è anche la chiave per trovarne la traduzione. Ogni altra lingua è un file `<codice>.py` in questa
cartella con un dizionario TESTI {testo italiano: traduzione}: per aggiungere una lingua basta aggiungere un file
(e il suo nome in LINGUE_INTERFACCIA).

    from vb.interfaccia import t
    etichetta.setText(t("Carico Whisper {modello}…", modello=nome))

La lingua si decide una volta per processo, al primo testo: quella scelta nelle Impostazioni
(«lingua_interfaccia»), oppure, se è vuota, quella di Windows; se Call Bridge non la conosce, l'inglese. Cambiarla
vale dal prossimo avvio. Un testo che manca nel file della lingua resta in italiano (e un test lo segnala)."""

from __future__ import annotations

import importlib
import json
import logging
import os
import sys
import threading

log = logging.getLogger("voicebridge.interfaccia")

# Codice: nome della lingua scritto nella lingua stessa (come compare nella tendina).
LINGUE_INTERFACCIA = {
    "it": "Italiano", "en": "English", "es": "Español", "fr": "Français", "de": "Deutsch", "pt": "Português",
    "zh": "中文", "hi": "हिन्दी", "ar": "العربية", "bn": "বাংলা", "ru": "Русский", "ur": "اردو",
    "id": "Bahasa Indonesia", "ja": "日本語", "sw": "Kiswahili", "mr": "मराठी", "te": "తెలుగు", "tr": "Türkçe",
    "ta": "தமிழ்", "vi": "Tiếng Việt", "ko": "한국어",
}
# Scritte da destra a sinistra: l'interfaccia si specchia.
DA_DESTRA = frozenset({"ar", "ur"})
RIPIEGO = "en"
VARIABILE = "CALLBRIDGE_LINGUA_INTERFACCIA"   # forza una lingua senza toccare le impostazioni (prove, configurazione)
COME_WINDOWS = "windows"
_lingua: str | None = None
_testi: dict[str, str] = {}
_lock = threading.Lock()


def lingua_di_windows() -> str:
    """Il codice a due lettere della lingua dell'interfaccia di Windows ("" se non si sa)."""
    if sys.platform != "win32":
        return ""
    try:
        import ctypes
        import locale
        lcid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        nome = locale.windows_locale.get(lcid, "")
        return nome.split("_")[0].lower()
    except Exception:  # noqa: BLE001
        return ""


def scegli(preferita: str, sistema: str) -> str:
    """La lingua da usare: quella scelta se c'è, altrimenti quella del sistema se c'è, altrimenti l'inglese."""
    for codice in (preferita, sistema):
        if codice and codice in LINGUE_INTERFACCIA:
            return codice
    return RIPIEGO


def _file_impostazioni():
    """impostazioni.json letto da qui senza passare da vb.impostazioni: i testi si chiedono già mentre quel modulo
    si carica, e la cartella dati non va spostata (migrazione) solo per sapere la lingua."""
    from pathlib import Path
    base = Path(os.environ.get("APPDATA") or os.path.expanduser("~/.config"))
    for nome in ("CallBridge", "VoiceBridge"):
        percorso = base / nome / "impostazioni.json"
        if percorso.is_file():
            return percorso
    return None


def _preferita_salvata() -> str:
    """«lingua_interfaccia» dalle impostazioni salvate."""
    percorso = _file_impostazioni()
    if percorso is None:
        return ""   # prima installazione
    try:
        dati = json.loads(percorso.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - file illeggibile
        return ""
    if not isinstance(dati, dict):
        return ""
    if "lingua_interfaccia" not in dati:
        return "it"   # impostazioni di una versione senza lingue dell'interfaccia: era tutto in italiano
    valore = dati.get("lingua_interfaccia")
    return valore if isinstance(valore, str) else ""


def _decidi() -> str:
    forzata = os.environ.get(VARIABILE, "")
    if forzata == COME_WINDOWS:
        return scegli("", lingua_di_windows())
    if forzata:
        return scegli(forzata, "")
    if sys.platform != "win32":
        return scegli(_preferita_salvata() or "it", "")   # fuori da Windows (sviluppo, prove): italiano
    return scegli(_preferita_salvata(), lingua_di_windows())


def carica_testi(codice: str) -> dict[str, str]:
    if codice == "it":
        return {}
    try:
        modulo = importlib.import_module(f"{__name__}.{codice}")
        return dict(getattr(modulo, "TESTI", {}))
    except ImportError:
        log.warning("lingua dell'interfaccia %s non trovata: uso l'italiano", codice)
        return {}


def imposta(codice: str) -> str:
    """Fissa la lingua e ritraduce i testi fissi dei moduli (vedi `testi_fissi`). Restituisce quella usata davvero.
    Dalla 1.12.4 si chiama anche a programma aperto: la lingua scelta in Impostazioni si vede subito."""
    global _lingua, _testi
    with _lock:
        _lingua = scegli(codice, "")
        _testi = carica_testi(_lingua)
        scelta = _lingua
    for ricalcola in list(_testi_fissi):
        ricalcola()
    return scelta


_testi_fissi: list = []


def testi_fissi(spazio: dict):
    """Per i testi scritti una volta in cima a un modulo (etichette, elenchi a discesa): la funzione decorata
    restituisce {nome: valore} e i valori finiscono nel modulo adesso e di nuovo a ogni cambio di lingua.
    I dizionari si aggiornano sul posto, così vale anche per chi li ha importati con «from … import»."""
    def registra(funzione):
        def ricalcola():
            for nome, valore in funzione().items():
                vecchio = spazio.get(nome)
                if isinstance(vecchio, dict) and isinstance(valore, dict):
                    vecchio.clear()
                    vecchio.update(valore)
                else:
                    spazio[nome] = valore
        ricalcola()
        _testi_fissi.append(ricalcola)
        return funzione
    return registra


def lingua() -> str:
    global _lingua, _testi
    if _lingua is None:
        with _lock:
            if _lingua is None:
                scelta = _decidi()
                _testi = carica_testi(scelta)
                _lingua = scelta
    return _lingua


def lingua_per(preferita: str) -> str:
    """La lingua che userebbe un avvio con `preferita` nelle impostazioni ("" = come Windows)."""
    if sys.platform != "win32":
        return scegli(preferita or "it", "")
    return scegli(preferita, lingua_di_windows())


def t_in(codice: str, testo: str, /, **valori) -> str:
    """Il testo in una lingua precisa, non in quella di questo processo: per dire nella lingua appena scelta che
    serve riavviare (prova 1.12.3: si cambiava lingua e non succedeva niente)."""
    tradotto = carica_testi(codice).get(testo, testo)
    try:
        return tradotto.format(**valori) if valori else tradotto
    except (KeyError, IndexError, ValueError):
        return testo.format(**valori) if valori else testo


def da_destra() -> bool:
    return lingua() in DA_DESTRA


def t(testo: str, /, **valori) -> str:
    """Il testo nella lingua dell'interfaccia. I {nomi} tra graffe si riempiono con `valori`."""
    lingua()
    tradotto = _testi.get(testo, testo)
    if not valori:
        return tradotto
    try:
        return tradotto.format(**valori)
    except (KeyError, IndexError, ValueError):
        log.warning("traduzione con segnaposto sbagliati: uso l'italiano")
        return testo.format(**valori)
