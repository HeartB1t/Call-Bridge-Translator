"""Motori di traduzione in streaming: Ollama (locale) e Claude API (cloud), con divisione in frasi."""
from __future__ import annotations

import json
import logging
import re
import urllib.request
from collections.abc import Iterable, Iterator
from typing import NamedTuple

from .impostazioni import LINGUE, MODELLO_CLAUDE

log = logging.getLogger("voicebridge.traduzione")

_MAX_RISPOSTA_MODELLI = 4 * 1024 * 1024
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


class ModelloOllama(NamedTuple):
    nome: str
    dimensione: int = 0  # byte su disco, 0 se Ollama non lo dice
    parametri: str = ""  # es. "8.2B"


class _SenzaRinvii(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):  # un server locale non deve poterci mandare altrove
        return None


def modelli_ollama(indirizzo: str, timeout: float = 3.0) -> list[ModelloOllama]:
    """I modelli installati nel server Ollama (GET /api/tags), in ordine alfabetico, con dimensione e parametri.

    Solleva OSError se Ollama non risponde e ValueError se la risposta non è quella di Ollama: chi chiama
    decide cosa dire all'utente. Niente proxy e niente rinvii: la richiesta va solo all'indirizzo dato.
    """
    indirizzo = indirizzo.strip().rstrip("/")
    if "//" not in indirizzo:
        indirizzo = "http://" + indirizzo
    apri = urllib.request.build_opener(urllib.request.ProxyHandler({}), _SenzaRinvii).open
    with apri(f"{indirizzo}/api/tags", timeout=timeout) as r:
        grezzo = r.read(_MAX_RISPOSTA_MODELLI + 1)
    if len(grezzo) > _MAX_RISPOSTA_MODELLI:
        raise ValueError("risposta troppo grande per essere l'elenco dei modelli")
    dati = json.loads(grezzo)  # JSONDecodeError e UnicodeDecodeError sono ValueError
    voci = dati.get("models") if isinstance(dati, dict) else None
    if not isinstance(voci, list):
        raise ValueError("la risposta non è l'elenco dei modelli di Ollama")
    trovati: dict[str, ModelloOllama] = {}
    for voce in voci:
        if not isinstance(voce, dict):
            continue
        nome = voce.get("name") or voce.get("model")
        if not isinstance(nome, str) or not nome.strip():
            continue
        dimensione, dettagli = voce.get("size"), voce.get("details")
        parametri = dettagli.get("parameter_size") if isinstance(dettagli, dict) else ""
        trovati.setdefault(nome.strip(), ModelloOllama(
            nome.strip(),
            dimensione if isinstance(dimensione, int) and not isinstance(dimensione, bool) and dimensione > 0 else 0,
            parametri.strip() if isinstance(parametri, str) else ""))
    return sorted(trovati.values(), key=lambda m: m.nome.lower())


def elenca_modelli_ollama(indirizzo: str, timeout: float = 3.0) -> list[str]:
    """Solo i nomi dei modelli installati (vedi `modelli_ollama`)."""
    return [m.nome for m in modelli_ollama(indirizzo, timeout)]


def stesso_modello(a: str, b: str) -> bool:
    """Per Ollama «qwen3» e «qwen3:latest» sono lo stesso modello, e le maiuscole non contano."""
    def intero(nome: str) -> str:
        nome = nome.strip().lower()
        return nome if ":" in nome.rsplit("/", 1)[-1] else f"{nome}:latest"
    return intero(a) == intero(b)


def _senza_ragionamento(modello: str, istruzioni: str) -> str:
    # "think": false basta con Ollama recente. Con versioni vecchie qwen3 "pensa" lo stesso (token buttati,
    # poi tolti da _senza_pensieri): l'interruttore /no_think nelle istruzioni lo spegne alla fonte.
    return f"{istruzioni} /no_think" if modello.lower().startswith("qwen3") else istruzioni


# Quanto Ollama tiene il modello in memoria dopo l'ultima richiesta. Il primo caricamento di qwen3:8b costa
# ~15-20 s: senza precarico e con un keep_alive corto, lo paga la prima frase della call.
KEEP_ALIVE_OLLAMA = "2h"


class TraduttoreOllama:
    cloud = False

    def __init__(self, modello: str = "qwen3:8b", indirizzo: str = "http://127.0.0.1:11434", termini: str = "",
                 timeout: float = 30.0):
        self.modello, self.indirizzo, self.termini, self.timeout = modello, indirizzo.rstrip("/"), termini, timeout

    def precarica(self, timeout: float = 120.0) -> bool:
        """Fa caricare il modello a Ollama adesso, all'avvio, invece che alla prima frase.
        Una richiesta /api/generate senza prompt carica il modello e risponde subito dopo, senza generare."""
        corpo = {"model": self.modello, "keep_alive": KEEP_ALIVE_OLLAMA}
        req = urllib.request.Request(f"{self.indirizzo}/api/generate", data=json.dumps(corpo).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                r.read(65536)
            return True
        except Exception as e:  # noqa: BLE001
            log.warning("Precarico di %s non riuscito (%s): la prima frase sarà più lenta", self.modello,
                        type(e).__name__)
            return False

    def traduci_stream(self, testo: str, da: str, a: str) -> Iterator[str]:
        corpo = {
            "model": self.modello,
            "messages": [
                {"role": "system", "content": _senza_ragionamento(self.modello, istruzioni_interprete(da, a, self.termini))},
                {"role": "user", "content": testo},
            ],
            "stream": True,
            "think": False,
            "keep_alive": KEEP_ALIVE_OLLAMA,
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
