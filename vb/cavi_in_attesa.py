"""Cavi VB-Audio installati che Windows mostrerà solo dopo il riavvio.

Prima della 1.7.8 lo stato «installato, serve il riavvio» viveva solo nella finestra di configurazione: riaprendola
si perdeva, il cavo tornava «non installato», il pulsante Installa si riattivava e la finestra di VB-Audio offriva
«Remove». Ora lo stato sta in un file con l'ora di avvio di Windows: dopo un riavvio l'attesa non vale più.
Il file ricorda anche quali cavi sono stati installati da qui: serve nelle sessioni remote (Desktop remoto, Windows
Sandbox), dove Windows mostra solo «Audio remoto» e i cavi virtuali non compaiono mai, neanche dopo il riavvio.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from .interfaccia import testi_fissi, t as _t

NOMI = {"vbcable": "VB-Cable", "hificable": "Hi-Fi Cable"}
TOLLERANZA_S = 120.0


def _file() -> Path:
    from .migrazione_nome import cartella
    return cartella("LOCALAPPDATA", Path.home() / ".local" / "share") / "cavi_in_attesa.json"


def ora_avvio_sistema() -> float:
    """Quando è partito Windows (secondi epoch). Cambia a ogni riavvio."""
    try:
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.kernel32.GetTickCount64.restype = ctypes.c_ulonglong
            return time.time() - ctypes.windll.kernel32.GetTickCount64() / 1000.0
        return time.time() - float(Path("/proc/uptime").read_text().split()[0])
    except (OSError, ValueError, AttributeError):
        return 0.0


def sessione_remota() -> bool:
    """Desktop remoto o Windows Sandbox (che è una sessione remota): lì Windows mostra solo i dispositivi
    reindirizzati («Audio remoto», «Microfono remoto»), mai i cavi virtuali installati dentro."""
    if os.environ.get("VB_SESSIONE_REMOTA") in ("0", "1"):
        return os.environ["VB_SESSIONE_REMOTA"] == "1"
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        return bool(ctypes.windll.user32.GetSystemMetrics(0x1000))   # SM_REMOTESESSION
    except (OSError, AttributeError):
        return False


def _leggi(percorso: Path) -> dict:
    try:
        dati = json.loads(percorso.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return dati if isinstance(dati, dict) else {}


def _validi(elenco) -> set[str]:
    return {c for c in (elenco if isinstance(elenco, list) else []) if c in NOMI}


def in_attesa(_file_stato: Path | None = None, _avvio: float | None = None) -> set[str]:
    """Cavi installati in questo avvio di Windows e non ancora visibili. Dopo un riavvio: insieme vuoto."""
    dati = _leggi(_file_stato or _file())
    avvio = ora_avvio_sistema() if _avvio is None else _avvio
    try:
        stesso_avvio = abs(float(dati.get("avvio", 0)) - avvio) <= TOLLERANZA_S
    except (TypeError, ValueError):
        stesso_avvio = False
    return _validi(dati.get("componenti")) if stesso_avvio else set()


def gia_installati(_file_stato: Path | None = None) -> set[str]:
    """Cavi installati da questa configurazione, in qualunque avvio."""
    return _validi(_leggi(_file_stato or _file()).get("installati"))


def _scrivi(attesa: set[str], installati: set[str], percorso: Path, avvio: float) -> None:
    try:
        if attesa or installati:
            percorso.parent.mkdir(parents=True, exist_ok=True)
            percorso.write_text(json.dumps({"avvio": avvio, "componenti": sorted(attesa),
                                            "installati": sorted(installati)}), encoding="utf-8")
        elif percorso.exists():
            percorso.unlink()
    except OSError:
        pass


def segna(componente: str, _file_stato: Path | None = None, _avvio: float | None = None) -> None:
    percorso = _file_stato or _file()
    avvio = ora_avvio_sistema() if _avvio is None else _avvio
    _scrivi(in_attesa(percorso, avvio) | {componente}, gia_installati(percorso) | {componente}, percorso, avvio)


def togli(componente: str, _file_stato: Path | None = None, _avvio: float | None = None) -> None:
    """Il cavo ora si vede: niente più attesa (resta tra gli installati)."""
    percorso = _file_stato or _file()
    avvio = ora_avvio_sistema() if _avvio is None else _avvio
    _scrivi(in_attesa(percorso, avvio) - {componente}, gia_installati(percorso), percorso, avvio)


SESSIONE_REMOTA: str = ""


@testi_fissi(globals())
def _testi_sessione_remota():
    # Testi fissi ritradotti a ogni cambio della lingua dell'interfaccia (vb/interfaccia.testi_fissi).
    SESSIONE_REMOTA = (_t("Sei in una sessione remota (Desktop remoto o Windows Sandbox): qui Windows mostra solo «Audio "
                       "remoto» e i cavi virtuali non si vedono, anche se installati. Si vedranno usando il PC direttamente."))
    return {"SESSIONE_REMOTA": SESSIONE_REMOTA}


def messaggio_senza_cavo(_file_stato: Path | None = None, _avvio: float | None = None,
                         remota: bool | None = None) -> str:
    """Per la barra quando manca il primo cavo: si parte lo stesso con i sottotitoli. Mai rimandare al sito."""
    if sessione_remota() if remota is None else remota:
        return _t("Sottotitoli attivi. La tua voce tradotta non va nella call. ") + SESSIONE_REMOTA
    if "vbcable" in in_attesa(_file_stato, _avvio):
        return (_t("Sottotitoli attivi. La tua voce tradotta arriverà nella call dopo il riavvio del PC: VB-Cable è "
                "già installato, Windows lo mostra solo dopo il riavvio."))
    return (_t("Sottotitoli attivi. Per mandare la tua voce tradotta nella call manca il cavo VB-Cable: riapri "
            "«Configura Call Bridge Translator» dal menu Start, passo 2, e premi «Installa VB-Cable»."))
