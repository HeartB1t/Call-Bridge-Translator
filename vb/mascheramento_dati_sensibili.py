"""Maschera i dati sensibili prima che il testo vada a un servizio cloud e li rimette dopo la traduzione.

Esempio:  "riavvia SRV-DC01 su 10.20.1.5"  ->  "riavvia [HOST1] su [IP1]"  ->  (cloud)  ->  ripristino.
Il provider non vede mai hostname, IP, utenti, email, hash, percorsi: solo segnaposto.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

_CVE = re.compile(r"\bCVE-\d{4}-\d{4,}\b", re.I)

# Ordine importante: prima i pattern più specifici, poi i più generici.
_PATTERN: list[tuple[str, re.Pattern]] = [
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")),
    ("URL", re.compile(r"\bhttps?://[^\s<>\"']+", re.I)),
    ("PERCORSO", re.compile(r"(?:\\\\[\w.$-]+(?:\\[\w.$ -]+)+|\b[A-Za-z]:\\(?:[\w.$ -]+\\?)+)")),
    ("UTENTE", re.compile(r"\b[A-Za-z][\w-]{1,15}\\[A-Za-z][\w.-]{1,30}\b")),
    ("HASH", re.compile(r"\b(?:[a-fA-F0-9]{64}|[a-fA-F0-9]{40}|[a-fA-F0-9]{32})\b")),
    ("MAC", re.compile(r"\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b")),
    ("IP", re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?:/\d{1,2})?(?::\d{1,5})?\b")),
    ("IP", re.compile(r"\b(?:[0-9a-fA-F]{1,4}:){2,7}[0-9a-fA-F]{1,4}\b")),
    ("HOST", re.compile(r"\b(?:[a-zA-Z0-9-]{1,63}\.)+(?:local|lan|corp|intra|internal|priv|it|com|net|org|eu)\b")),
    ("HOST", re.compile(r"\b[A-Za-z]{2,}[-_]?[A-Za-z0-9]*[-_]?\d{2,}[A-Za-z0-9-]*\b")),
]
_DOPO_PAROLA_CHIAVE = re.compile(r"\b(?P<chiave>utente|user|account|username|login)\s+(?P<valore>[A-Za-z][\w.-]{2,30})\b", re.I)
_SEGNAPOSTO = re.compile(r"\[\s*(EMAIL|URL|PERCORSO|UTENTE|HASH|MAC|IP|HOST|RISERVATO)\s*(\d+)\s*\]", re.I)


@dataclass
class EsitoMascheramento:
    testo: str
    mappa: dict[str, str] = field(default_factory=dict)

    @property
    def mascherati(self) -> int:
        return len(self.mappa)


class MascheratoreDati:
    def __init__(self, termini_riservati: list[str] | None = None, da_non_mascherare: list[str] | None = None):
        self.riservati = sorted({t for t in (termini_riservati or []) if t.strip()}, key=len, reverse=True)
        self.consentiti = {t.lower() for t in (da_non_mascherare or [])}

    def maschera(self, testo: str) -> EsitoMascheramento:
        mappa: dict[str, str] = {}
        inverso: dict[str, str] = {}
        contatori: dict[str, int] = {}
        protetti: dict[str, str] = {}

        def segnaposto(tipo: str, valore: str) -> str:
            if valore in inverso:
                return inverso[valore]
            contatori[tipo] = contatori.get(tipo, 0) + 1
            s = f"[{tipo}{contatori[tipo]}]"
            mappa[s], inverso[valore] = valore, s
            return s

        def proteggi(m: re.Match) -> str:
            k = f"\x00{len(protetti)}\x00"
            protetti[k] = m.group(0)
            return k

        t = _CVE.sub(proteggi, testo)
        for termine in self.riservati:
            t = re.sub(rf"(?<!\w){re.escape(termine)}(?!\w)", lambda m: segnaposto("RISERVATO", m.group(0)), t, flags=re.I)
        t = _DOPO_PAROLA_CHIAVE.sub(
            lambda m: f"{m.group('chiave')} {segnaposto('UTENTE', m.group('valore'))}"
            if m.group("valore").lower() not in self.consentiti and not m.group("valore").startswith("[") else m.group(0), t)
        for tipo, pattern in _PATTERN:
            t = pattern.sub(lambda m, tipo=tipo: m.group(0) if self._consentito(m.group(0)) else segnaposto(tipo, m.group(0)), t)
        for k, v in protetti.items():
            t = t.replace(k, v)
        return EsitoMascheramento(t, mappa)

    def _consentito(self, valore: str) -> bool:
        return valore.lower() in self.consentiti or valore.startswith("\x00")

    @staticmethod
    def ripristina(testo: str, mappa: dict[str, str]) -> tuple[str, list[str]]:
        """Rimette i valori originali. Restituisce anche i segnaposto che la traduzione ha perso per strada."""
        usati: set[str] = set()

        def sostituisci(m: re.Match) -> str:
            chiave = f"[{m.group(1).upper()}{m.group(2)}]"
            if chiave in mappa:
                usati.add(chiave)
                return mappa[chiave]
            return m.group(0)

        risultato = _SEGNAPOSTO.sub(sostituisci, testo)
        return risultato, [k for k in mappa if k not in usati]

    @staticmethod
    def trova_segnaposto(testo: str) -> set[str]:
        return {f"[{m.group(1).upper()}{m.group(2)}]" for m in _SEGNAPOSTO.finditer(testo)}
