"""Cifratura del campione vocale con DPAPI di Windows: legata al tuo account, nessuna chiave da gestire.

Il file WAV originale viene importato e cifrato in %APPDATA%\\CallBridgeTranslator\\campione_voce.dpapi;
da quel momento Call Bridge Translator non usa più il file in chiaro (cancellalo tu, se vuoi).
Copiato su un altro PC o letto da un altro utente, il file cifrato è inutilizzabile.
"""
from __future__ import annotations

import ctypes
import sys
from pathlib import Path

from .impostazioni import cartella_dati

# Resta «VoiceBridge» anche dopo il cambio di nome (1.11): cambiarla renderebbe illeggibile il campione già cifrato.
ENTROPIA = b"VoiceBridge/campione-voce/v1"
_UI_VIETATA = 0x1


class DPAPINonDisponibile(RuntimeError):
    pass


def _api():
    if sys.platform != "win32":
        raise DPAPINonDisponibile("DPAPI esiste solo su Windows")
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    return BLOB, crypt32, kernel32


def _chiama(funzione: str, dati: bytes) -> bytes:
    BLOB, crypt32, kernel32 = _api()
    buf_in = ctypes.create_string_buffer(dati, len(dati))
    buf_ent = ctypes.create_string_buffer(ENTROPIA, len(ENTROPIA))
    ingresso = BLOB(len(dati), ctypes.cast(buf_in, ctypes.POINTER(ctypes.c_char)))
    entropia = BLOB(len(ENTROPIA), ctypes.cast(buf_ent, ctypes.POINTER(ctypes.c_char)))
    uscita = BLOB()
    if funzione == "cifra":
        ok = crypt32.CryptProtectData(ctypes.byref(ingresso), "Call Bridge Translator", ctypes.byref(entropia),
                                      None, None, _UI_VIETATA, ctypes.byref(uscita))
    else:
        ok = crypt32.CryptUnprotectData(ctypes.byref(ingresso), None, ctypes.byref(entropia),
                                        None, None, _UI_VIETATA, ctypes.byref(uscita))
    if not ok:
        raise ctypes.WinError()
    try:
        return ctypes.string_at(uscita.pbData, uscita.cbData)
    finally:
        kernel32.LocalFree(uscita.pbData)


def cifra(dati: bytes) -> bytes:
    return _chiama("cifra", dati)


def decifra(dati: bytes) -> bytes:
    return _chiama("decifra", dati)


def percorso_campione() -> Path:
    return cartella_dati() / "campione_voce.dpapi"


def importa_campione(origine: str | Path, cifratore=cifra) -> Path:
    dati = Path(origine).read_bytes()
    if dati[:4] != b"RIFF" or dati[8:12] != b"WAVE":
        raise ValueError("Il campione deve essere un file WAV")
    destinazione = percorso_campione()
    tmp = destinazione.with_suffix(".tmp")
    tmp.write_bytes(cifratore(dati))
    tmp.replace(destinazione)
    return destinazione


def leggi_campione(decifratore=decifra) -> bytes | None:
    p = percorso_campione()
    return decifratore(p.read_bytes()) if p.exists() else None


def elimina_campione() -> bool:
    p = percorso_campione()
    if p.exists():
        p.unlink()
        return True
    return False
