"""Blocco di Internet con il firewall di Windows: la regola «solo locale» che si può scegliere nel setup.

Con la regola attiva Windows blocca ogni connessione di Call Bridge Translator verso Internet (restano quelle dentro il PC,
cioè Ollama): niente voce o traduzione nel cloud, niente controllo degli aggiornamenti, niente scaricamenti di
modelli e voci. Per questo si consiglia di attivarla dopo le prime prove.

Dalla 1.12 si accende e si spegne anche dalle Impostazioni (scheda Privacy). Il lavoro lo fa lo stesso script del
setup, installer/regola_firewall.ps1: gira senza privilegi e chiede l'amministratore solo per un comando fisso
scritto dentro lo script (revisione di sicurezza M2). Qui non si costruisce nessun comando da amministratore.
"""
from __future__ import annotations

import logging
import os
import subprocess
import sys
from pathlib import Path

log = logging.getLogger("voicebridge.firewall")

RADICE = Path(__file__).resolve().parent.parent
SCRIPT = RADICE / "installer" / "regola_firewall.ps1"
# Gli stessi nomi di installer/comune.ps1 (anche quello di prima della 1.11).
NOMI_REGOLA = ("Call Bridge Translator - blocco uscita non locale", "Call Bridge - blocco uscita non locale",
               "VoiceBridge - blocco uscita non locale")

# Codici di uscita di regola_firewall.ps1
FATTO, ERRORE, NEGATO, TEMPO = 0, 1, 2, 3


def disponibile() -> bool:
    return sys.platform == "win32" and SCRIPT.is_file()


def _powershell() -> str:
    return os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0",
                        "powershell.exe")


def _esegui(argomenti: list[str], attesa: float) -> subprocess.CompletedProcess:
    return subprocess.run([_powershell(), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                           "-WindowStyle", "Hidden", *argomenti],
                          capture_output=True, text=True, timeout=attesa,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def presente() -> bool | None:
    """True se la regola c'è, False se non c'è, None se non si riesce a saperlo. Leggere non chiede permessi."""
    if not disponibile():
        return None
    nomi = ", ".join("'" + n.replace("'", "''") + "'" for n in NOMI_REGOLA)
    comando = (f"$t = $false; foreach ($n in @({nomi})) {{ if (Get-NetFirewallRule -DisplayName $n "
               "-ErrorAction SilentlyContinue) { $t = $true } }; if ($t) { exit 10 } else { exit 11 }")
    try:
        esito = _esegui(["-Command", comando], 30)
    except (OSError, subprocess.SubprocessError) as e:
        log.warning("stato della regola del firewall non letto (%s)", type(e).__name__)
        return None
    return {10: True, 11: False}.get(esito.returncode)


def cambia(attiva: bool) -> int:
    """Mette (attiva=True) o toglie la regola. Windows chiede il permesso di amministratore. Torna il codice di
    regola_firewall.ps1: FATTO, ERRORE, NEGATO o TEMPO."""
    if not disponibile():
        return ERRORE
    argomenti = ["-File", str(SCRIPT), "-Modalita", "Locale" if attiva else "Rimuovi"]
    if attiva:
        argomenti += ["-Cartella", str(RADICE)]
    try:
        esito = _esegui(argomenti, 150)
    except subprocess.TimeoutExpired:
        return TEMPO
    except (OSError, subprocess.SubprocessError) as e:
        log.warning("regola del firewall non cambiata (%s)", type(e).__name__)
        return ERRORE
    log.info("regola del firewall %s: codice %s", "messa" if attiva else "tolta", esito.returncode)
    return esito.returncode if esito.returncode in (FATTO, ERRORE, NEGATO, TEMPO) else ERRORE
