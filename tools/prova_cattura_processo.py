"""Prova sul PC (Windows) della cattura per programma (vb/cattura_processo.py). Non cambia niente di permanente.

Uso, dalla cartella di Call Bridge Translator installato:
    python\\python.exe tools\\prova_cattura_processo.py

Cosa fa:
1. dice se Windows supporta la cattura per processo;
2. elenca i programmi di call aperti (Zoom, Teams, …) che Call Bridge Translator troverebbe;
3. avvia un processo figlio che suona un tono a 440 Hz per qualche secondo sull'uscita predefinita (volume basso)
   e cattura SOLO quel processo: il livello deve essere > 0, mentre un altro processo che non suona deve dare 0;
4. abbassa il volume del processo del tono al 20 % nel mixer di Windows e cattura di nuovo: se il livello scende
   anche lui al 20 % la cattura è «dopo il volume», se resta uguale è «prima del volume». Poi rimette il volume.
Stampa un riassunto JSON. Niente rete, niente file scritti fuori da %LOCALAPPDATA%\\CallBridgeTranslator.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

TONO = r"""
import time, numpy as np, soundcard as sc
fs = 48000
t = np.arange(int(fs * {secondi})) / fs
tono = (0.1 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
with sc.default_speaker().player(samplerate=fs, channels=1) as p:
    p.play(tono)
"""


def rms(blocchi) -> float:
    import numpy as np
    if not blocchi:
        return 0.0
    x = np.concatenate(blocchi)
    return float(np.sqrt(np.mean(np.square(x)))) if len(x) else 0.0


def cattura(pid: int, secondi: float) -> tuple[float, int]:
    from vb.cattura_processo import _ClientWindows
    c = _ClientWindows(pid, 48000)
    blocchi, fine = [], time.monotonic() + secondi
    try:
        while time.monotonic() < fine:
            blocchi += c.leggi()
            time.sleep(0.01)
    finally:
        c.chiudi()
    return rms(blocchi), sum(len(b) for b in blocchi)


def main() -> int:
    import comtypes
    comtypes.CoInitialize()
    from vb import cattura_processo as cp
    esito: dict = {"windows": sys.getwindowsversion().build if hasattr(sys, "getwindowsversion") else None}
    esito["supportata"] = cp.supportata()
    trovato = cp.trova_programma("")
    esito["programma_call_aperto"] = trovato.nome if trovato else None
    if not esito["supportata"]:
        print(json.dumps(esito, indent=2))
        return 1
    figlio = subprocess.Popen([sys.executable, "-c", TONO.format(secondi=12)],
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        time.sleep(1.5)
        esito["tono_rms"], esito["tono_trame"] = cattura(figlio.pid, 3.0)
        # Controprova su un processo che non suona e non ha figli che suonano (il tono è figlio di questo script,
        # e la cattura include l'albero dei processi: il proprio pid sentirebbe anche il tono).
        muto = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"],
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            esito["processo_muto_rms"], _ = cattura(muto.pid, 1.0)
        finally:
            muto.kill()
        volume = cp.VolumeProgramma()
        esito["sessioni_abbassate"] = volume.imposta(figlio.pid, 0.2)
        time.sleep(0.3)
        try:
            esito["tono_al_20_rms"], _ = cattura(figlio.pid, 3.0)
        finally:
            volume.rimetti()
        if esito["tono_rms"] > 0:
            rapporto = esito["tono_al_20_rms"] / esito["tono_rms"]
            esito["rapporto_col_volume_al_20"] = round(rapporto, 3)
            esito["cattura"] = ("dopo il volume" if rapporto < 0.5 else "prima del volume")
    finally:
        figlio.kill()
    print(json.dumps(esito, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
