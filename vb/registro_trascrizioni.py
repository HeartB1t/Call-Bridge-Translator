"""Trascrizioni su disco, SOLO se le attivi (Impostazioni › Privacy). Un file di testo al giorno."""
from __future__ import annotations

import threading
from datetime import datetime
from pathlib import Path

from .impostazioni import cartella_dati


class RegistroTrascrizioni:
    def __init__(self, cartella: Path | None = None):
        self.cartella = Path(cartella) if cartella else cartella_dati() / "trascrizioni"
        self.cartella.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def file_di_oggi(self) -> Path:
        return self.cartella / f"{datetime.now():%Y-%m-%d}.txt"

    def scrivi(self, chi: str, originale: str, traduzione: str) -> None:
        riga = f"[{datetime.now():%H:%M:%S}] {chi}: {originale}\n{'':11}→ {traduzione}\n"
        with self._lock, open(self.file_di_oggi(), "a", encoding="utf-8") as f:
            f.write(riga)
