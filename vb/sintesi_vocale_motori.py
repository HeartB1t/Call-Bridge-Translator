"""Motori di sintesi vocale intercambiabili. Ognuno restituisce (audio float32 mono, sample rate)."""
from __future__ import annotations

import io
import json
import os
import tempfile
import threading
import urllib.request
import wave

import numpy as np


class SintesiPiper:
    """Voce neurale locale, veloce anche su CPU. Una voce per lingua (file .onnx + .onnx.json)."""
    cloud = False

    def __init__(self, voci: dict[str, str]):
        self._percorsi = {k: v for k, v in voci.items() if v}
        self._voci: dict = {}

    def disponibile(self, lingua: str) -> bool:
        return bool(self._percorsi.get(lingua)) and os.path.isfile(self._percorsi[lingua])

    def _voce(self, lingua: str):
        if lingua not in self._voci:
            from piper import PiperVoice
            if not self.disponibile(lingua):
                raise RuntimeError(f"Nessuna voce Piper per la lingua '{lingua}': scaricala con scarica_voci_piper.py")
            self._voci[lingua] = PiperVoice.load(self._percorsi[lingua])
        return self._voci[lingua]

    def sintetizza(self, testo: str, lingua: str) -> tuple[np.ndarray, int]:
        voce = self._voce(lingua)
        blocchi = list(voce.synthesize(testo))
        if not blocchi:
            return np.zeros(0, np.float32), 22050
        return np.concatenate([b.audio_float_array for b in blocchi]).astype(np.float32), blocchi[0].sample_rate


class SintesiSistema:
    """Voce di Windows (SAPI) tramite pyttsx3: sempre disponibile, qualità base. Riserva se Piper manca."""
    cloud = False
    # pyttsx3 tiene un solo motore SAPI per processo: se le due corsie (microfono virtuale e cuffie) ripiegano
    # entrambe sulla voce di Windows, si mettono in fila invece di usarlo insieme.
    _lock = threading.Lock()

    def sintetizza(self, testo: str, lingua: str) -> tuple[np.ndarray, int]:
        with self._lock:
            return self._sintetizza(testo, lingua)

    def _sintetizza(self, testo: str, lingua: str) -> tuple[np.ndarray, int]:
        import pyttsx3
        motore = pyttsx3.init()
        for v in motore.getProperty("voices"):
            nome = f"{v.name} {v.id}".lower()
            if (lingua == "en" and "english" in nome) or (lingua == "it" and ("ital" in nome or "elsa" in nome)):
                motore.setProperty("voice", v.id)
                break
        fd, percorso = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        try:
            motore.save_to_file(testo, percorso)
            motore.runAndWait()
            return leggi_wav(percorso)
        finally:
            os.unlink(percorso)


class SintesiElevenLabs:
    """La tua voce clonata su ElevenLabs. Il clone si crea sul loro sito (Instant Voice Clone) col tuo consenso;
    qui serve solo l'ID della voce. Il testo da pronunciare va al loro cloud."""
    cloud = True
    URL = "https://api.elevenlabs.io/v1/text-to-speech/{voce}/stream?output_format=pcm_16000"

    def __init__(self, chiave: str, id_voce: str, modello: str = "eleven_flash_v2_5"):
        if not id_voce:
            raise RuntimeError("Imposta l'ID della tua voce ElevenLabs nelle impostazioni (scheda Voce)")
        self.chiave, self.id_voce, self.modello = chiave, id_voce, modello

    def sintetizza(self, testo: str, lingua: str) -> tuple[np.ndarray, int]:
        req = urllib.request.Request(
            self.URL.format(voce=self.id_voce),
            data=json.dumps({"text": testo, "model_id": self.modello, "language_code": lingua}).encode(),
            headers={"xi-api-key": self.chiave, "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=20) as r:
            pcm = r.read()
        return np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0, 16000


class SintesiCloneLocale:
    cloud = False

    def __init__(self, *_a, **_k):
        raise RuntimeError("Il clone locale (Chatterbox/XTTS) arriva nella prossima fase: uso Piper")


def leggi_wav(percorso_o_byte) -> tuple[np.ndarray, int]:
    sorgente = io.BytesIO(percorso_o_byte) if isinstance(percorso_o_byte, bytes) else percorso_o_byte
    with wave.open(sorgente) as w:
        sr, canali, larghezza = w.getframerate(), w.getnchannels(), w.getsampwidth()
        dati = w.readframes(w.getnframes())
    if larghezza != 2:
        raise ValueError("WAV a 16 bit richiesto")
    audio = np.frombuffer(dati, dtype="<i2").astype(np.float32) / 32768.0
    if canali > 1:
        audio = audio.reshape(-1, canali).mean(axis=1)
    return audio, sr


def ricampiona(audio: np.ndarray, da: int, a: int) -> np.ndarray:
    if da == a or not len(audio):
        return audio.astype(np.float32)
    if a < da:
        k = max(1, int(round(da / a / 2)))
        if k > 1:
            audio = np.convolve(audio, np.ones(k) / k, mode="same")
    n = int(round(len(audio) * a / da))
    return np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio).astype(np.float32)
