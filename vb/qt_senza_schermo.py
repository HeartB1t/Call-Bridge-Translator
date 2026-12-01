"""Qt senza schermo (test e schermate della demo): piattaforma "offscreen" con i caratteri del sistema.

Su Windows il plugin offscreen non usa i caratteri di Windows: li cerca in PySide6/lib/fonts, che è vuota
("QFontDatabase: Cannot find font directory"). Senza caratteri le misure del testo sono finte e i test di
impaginazione falliscono per motivi che con l'app vera non esistono. Qui gli si indica C:\\Windows\\Fonts.
Va chiamato prima di creare QApplication. Non importa Qt.
"""
from __future__ import annotations

import os
import sys
from collections.abc import MutableMapping
from pathlib import Path

GENERICI = {"Monospace", "Sans Serif", "Serif"}  # alias che esistono anche senza nessun file di caratteri


def prepara(ambiente: MutableMapping[str, str] = os.environ, forza: bool = False) -> None:
    if forza:
        ambiente["QT_QPA_PLATFORM"] = "offscreen"
    else:
        ambiente.setdefault("QT_QPA_PLATFORM", "offscreen")
    if sys.platform == "win32" and not ambiente.get("QT_QPA_FONTDIR"):
        cartella = Path(ambiente.get("WINDIR") or ambiente.get("SystemRoot") or r"C:\Windows") / "Fonts"
        if cartella.is_dir():
            ambiente["QT_QPA_FONTDIR"] = str(cartella)


def caratteri_veri(famiglie: list[str]) -> bool:
    """True se Qt ha trovato almeno un carattere vero, non solo gli alias generici."""
    return any(f not in GENERICI for f in famiglie)
