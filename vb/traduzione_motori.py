"""Motori di traduzione in streaming: Ollama (locale) e Claude API (cloud), con divisione in frasi."""
from __future__ import annotations

import json
import re
import urllib.request
from collections.abc import Iterable, Iterator

from .impostazioni import LINGUE, MODELLO_CLAUDE

_NOMI_EN = {"it": "Italian", "en": "English", "fr": "French", "de": "German", "es": "Spanish"}


def istruzioni_interprete(da: str, a: str, termini: str = "") -> str:
    parti = [
        f"You are a professional simultaneous interpreter. Translate the speaker's words from "
        f"{_NOMI_EN.get(da, da)} to {_NOMI_EN.get(a, a)}.",
        "This is live speech in a work call of a cybersecurity team: keep it natural and spoken, same register.",
        "Output ONLY the translation, no quotes, no notes, no explanations.",
        "Keep every placeholder in square brackets such as [IP1] or [HOST2] exactly as written.",
        "Keep numbers, dates, times and amounts exactly equivalent; do not convert time formats.",
    ]
    if termini:
        parti.append(f"Never translate these technical terms, keep them as written: {termini}.")
    return " ".join(parti)


def elenca_modelli_ollama(indirizzo: str, timeout: float = 3.0) -> list[str]:
    """I modelli installati nel server Ollama (GET /api/tags), in ordine alfabetico. Solleva un'eccezione
    se Ollama non risponde: chi chiama decide cosa dire all'utente."""
    indirizzo = indirizzo.strip().rstrip("/")
    if "//" not in indirizzo:
        indirizzo = "http://" + indirizzo
    with urllib.request.urlopen(f"{indirizzo}/api/tags", timeout=timeout) as r:
        dati = json.load(r)
    nomi = {(m.get("name") or m.get("model") or "").strip() for m in dati.get("models", []) if isinstance(m, dict)}
    return sorted(n for n in nomi if n)


def _senza_ragionamento(modello: str, istruzioni: str) -> str:
    # "think": false basta con Ollama recente. Con versioni vecchie qwen3 "pensa" lo stesso (token buttati,
    # poi tolti da _senza_pensieri): l'interruttore /no_think nelle istruzioni lo spegne alla fonte.
    return f"{istruzioni} /no_think" if modello.lower().startswith("qwen3") else istruzioni


class TraduttoreOllama:
    cloud = False

    def __init__(self, modello: str = "qwen3:8b", indirizzo: str = "http://127.0.0.1:11434", termini: str = "",
                 timeout: float = 30.0):
        self.modello, self.indirizzo, self.termini, self.timeout = modello, indirizzo.rstrip("/"), termini, timeout

    def traduci_stream(self, testo: str, da: str, a: str) -> Iterator[str]:
        corpo = {
            "model": self.modello,
            "messages": [
                {"role": "system", "content": _senza_ragionamento(self.modello, istruzioni_interprete(da, a, self.termini))},
                {"role": "user", "content": testo},
            ],
            "stream": True,
            "think": False,
            "keep_alive": "30m",
            "options": {"temperature": 0.2},
        }
        req = urllib.request.Request(f"{self.indirizzo}/api/chat", data=json.dumps(corpo).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            yield from _senza_pensieri(
                json.loads(riga).get("message", {}).get("content", "") for riga in r if riga.strip())


class TraduttoreClaude:
    cloud = True

    def __init__(self, chiave: str, modello: str = MODELLO_CLAUDE, termini: str = ""):
        import anthropic
        self.client = anthropic.Anthropic(api_key=chiave, timeout=30.0, max_retries=1)
        self.modello, self.termini = modello, termini

    def traduci_stream(self, testo: str, da: str, a: str) -> Iterator[str]:
        with self.client.messages.stream(
            model=self.modello,
            max_tokens=600,
            system=istruzioni_interprete(da, a, self.termini),
            messages=[{"role": "user", "content": testo}],
        ) as stream:
            yield from stream.text_stream


def _senza_pensieri(pezzi: Iterable[str]) -> Iterator[str]:
    """Toglie eventuali blocchi <think>…</think> dei modelli di ragionamento (es. qwen3 su Ollama vecchi)."""
    dentro, buffer = False, ""
    for p in pezzi:
        buffer += p
        while True:
            if dentro:
                i = buffer.find("</think>")
                if i < 0:
                    buffer = buffer[-8:]
                    break
                buffer, dentro = buffer[i + 8:], False
            else:
                i = buffer.find("<think>")
                if i < 0:
                    sicuro = len(buffer) - 7 if "<" in buffer[-7:] else len(buffer)
                    if sicuro > 0:
                        yield buffer[:sicuro]
                        buffer = buffer[sicuro:]
                    break
                if i:
                    yield buffer[:i]
                buffer, dentro = buffer[i + 7:], True
    if buffer and not dentro:
        yield buffer


_FINE_FRASE = re.compile(r"(?<=[.!?…;])[\"'”»)]*\s+(?=[\[\"'“«(]?[A-Z0-9À-Ý¿¡])")


def frasi_in_streaming(pezzi: Iterable[str], minimo: int = 12) -> Iterator[str]:
    """Riunisce i pezzi in streaming e restituisce ogni frase appena è completa: la voce parte prima."""
    buffer = ""
    for p in pezzi:
        buffer += p
        while True:
            m = None
            for cand in _FINE_FRASE.finditer(buffer):
                if cand.start() >= minimo:
                    m = cand
                    break
            if not m:
                break
            frase, buffer = buffer[:m.start()].strip(), buffer[m.end():]
            if frase:
                yield frase
    if buffer.strip():
        yield buffer.strip()


def nome_lingua(codice: str) -> str:
    return LINGUE.get(codice, codice)
