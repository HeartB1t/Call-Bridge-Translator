"""Glossario dei termini tecnici: guida Whisper, corregge le parole sentite male, protegge i termini riservati."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Glossario:
    termini: list[str] = field(default_factory=list)
    varianti: dict[str, str] = field(default_factory=dict)
    riservati: list[str] = field(default_factory=list)

    @classmethod
    def da_testo(cls, testo: str) -> "Glossario":
        g = cls()
        for riga in testo.splitlines():
            riga = riga.strip()
            if not riga or riga.startswith("#"):
                continue
            riservato = riga.startswith("!")
            riga = riga.lstrip("!").strip()
            termine, _, alt = riga.partition("=")
            termine = termine.strip()
            if not termine:
                continue
            (g.riservati if riservato else g.termini).append(termine)
            for v in alt.split(","):
                v = v.strip()
                if v and v != termine:
                    g.varianti[v.lower()] = termine
        return g

    @classmethod
    def da_file(cls, percorso: str | Path) -> "Glossario":
        try:
            return cls.da_testo(Path(percorso).read_text(encoding="utf-8"))
        except OSError:
            return cls()

    def prompt_whisper(self, limite: int = 60) -> str:
        """Frase iniziale per Whisper: abitua il modello a scrivere questi termini esattamente così."""
        if not self.termini:
            return ""
        return "Glossario: " + ", ".join(self.termini[:limite]) + "."

    def hotwords(self, limite: int = 40) -> str:
        return " ".join(self.termini[:limite])

    def correggi(self, testo: str) -> tuple[str, int]:
        """Sostituisce le varianti sentite male con il termine corretto. Restituisce testo e numero di correzioni."""
        n = 0
        for variante in sorted(self.varianti, key=len, reverse=True):
            corretto = self.varianti[variante]
            testo, k = re.subn(rf"(?<!\w){re.escape(variante)}(?!\w)", corretto, testo, flags=re.I)
            n += k
        return testo, n

    def per_traduttore(self, limite: int = 80) -> str:
        return ", ".join((self.termini + self.riservati)[:limite])
