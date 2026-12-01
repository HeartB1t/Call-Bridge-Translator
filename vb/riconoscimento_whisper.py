"""Riconoscimento vocale con faster-whisper: GPU se c'è, glossario come suggerimento, filtro delle frasi fantasma."""
from __future__ import annotations

import logging
import re
import threading
from dataclasses import dataclass

import numpy as np

from .glossario_termini_soc import Glossario

log = logging.getLogger("voicebridge.whisper")

# Whisper "inventa" queste frasi sul silenzio o sul rumore (allucinazioni tipiche dei sottotitoli nel training).
_FANTASMI = re.compile(
    r"^\W*(grazie (a tutti )?per (la )?(visione|l'attenzione|aver guardato)|sottotitoli (creati )?(a cura|da)\b.*|"
    r"thanks? (you )?for watching|thank you\.?|subtitles by\b.*|.*amara\.org.*|iscriviti al canale|"
    r"please subscribe|you\.?|\.+|…)\W*$",
    re.I,
)


@dataclass
class Trascrizione:
    testo: str
    lingua: str
    probabilita_lingua: float = 1.0
    correzioni_glossario: int = 0
    scartata: str = ""


def cuda_disponibile() -> bool:
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count() > 0
    except Exception:  # noqa: BLE001
        return False


class RiconoscitoreWhisper:
    def __init__(self, modello: str = "large-v3-turbo", usa_gpu: bool = True, glossario: Glossario | None = None,
                 risolvi_modello=None):
        self.nome_modello = modello
        self.risolvi_modello = risolvi_modello or (lambda nome: nome)
        self.usa_gpu = usa_gpu
        self.glossario = glossario or Glossario()
        self._modello = None
        self._lock = threading.Lock()
        self.dispositivo = ""

    def carica(self) -> None:
        if self._modello is not None:
            return
        from faster_whisper import WhisperModel
        if self.usa_gpu and cuda_disponibile():
            percorso = self.risolvi_modello(self.nome_modello)  # fuori dal try: un modello alterato deve fermare tutto
            try:
                self._modello = WhisperModel(percorso, device="cuda", compute_type="float16")
                self.dispositivo = "cuda"
                return
            except Exception as e:  # noqa: BLE001
                log.warning("GPU non utilizzabile (%s), passo alla CPU", type(e).__name__)
        nome = self.nome_modello if self.nome_modello in ("small", "base", "tiny") else "small"
        if nome != self.nome_modello:
            log.warning("Senza GPU uso Whisper %s invece di %s per restare in tempo reale", nome, self.nome_modello)
        self._modello = WhisperModel(self.risolvi_modello(nome), device="cpu", compute_type="int8")
        self.dispositivo = "cpu"

    def trascrivi(self, audio: np.ndarray, lingua: str | None = None) -> Trascrizione:
        """audio: float32 mono 16 kHz. lingua None = rilevamento automatico."""
        self.carica()
        with self._lock:
            segmenti, info = self._modello.transcribe(
                audio.astype(np.float32),
                language=lingua,
                beam_size=1,
                vad_filter=False,
                condition_on_previous_text=False,
                without_timestamps=True,
                initial_prompt=self.glossario.prompt_whisper() or None,
                hotwords=self.glossario.hotwords() or None,
            )
            segmenti = list(segmenti)
        buoni = [s for s in segmenti if not (s.no_speech_prob > 0.6 and s.avg_logprob < -1.0)]
        testo = " ".join(s.text.strip() for s in buoni).strip()
        return self.pulisci(testo, info.language, info.language_probability)

    def pulisci(self, testo: str, lingua: str, prob: float = 1.0) -> Trascrizione:
        if not testo or _FANTASMI.match(testo):
            return Trascrizione("", lingua, prob, scartata=testo)
        if testo.startswith("Glossario:"):
            return Trascrizione("", lingua, prob, scartata=testo)
        corretto, n = self.glossario.correggi(testo)
        return Trascrizione(corretto, lingua, prob, n)
