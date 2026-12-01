"""Modalità interprete: in cuffia senti l'interlocutore nella tua lingua.

Instradamento (vedi README):

    Zoom/Teams ──altoparlante──▶ "CABLE-A Input" ══cavo virtuale══▶ "CABLE-A Output" ──▶ VoiceBridge (cattura)
                                                                                          │
    cuffie ◀── MixerCuffie: voce tradotta (Piper) + originale a volume basso, abbassato ancora mentre parla la voce

L'audio della call si cattura dal secondo cavo come MICROFONO, non in loopback delle cuffie: in loopback
VoiceBridge riascolterebbe la propria voce italiana e la ritradurrebbe (eco). Tu non senti più la call
direttamente: la senti solo attraverso il mixer.

Il cuore è `Mixer`, senza dispositivi e testabile ovunque; `MixerCuffie` lo collega a un'uscita WASAPI.
"""
from __future__ import annotations

import logging
import threading
from collections import deque

import numpy as np

log = logging.getLogger("voicebridge.interprete")

FREQ_MIXER = 48000
TRAMA = FREQ_MIXER // 50          # 20 ms per giro
MAX_ORIGINALE = FREQ_MIXER // 5   # 200 ms: oltre, l'originale accumulato si butta (resta in tempo reale)
MAX_VOCE = FREQ_MIXER * 20        # 20 s di voce in coda al massimo
DUCKING = 0.35                    # mentre parla la voce, l'originale scende a questa frazione del suo volume
RAMPA = 0.08                      # quanto si muove il guadagno per giro (20 ms): ~250 ms per una discesa intera


class Mixer:
    def __init__(self, volume_originale: float = 0.2):
        self.volume_originale = min(max(volume_originale, 0.0), 1.0)
        self._originale: deque[np.ndarray] = deque()
        self._n_originale = 0
        self._voce: deque[np.ndarray] = deque()
        self._n_voce = 0
        self._guadagno = self.volume_originale
        self._lock = threading.Lock()
        self.buttati_ms = 0  # originale scartato per restare in tempo reale (diagnostica)

    # ---- ingressi (da altri thread) ----
    def aggiungi_originale(self, blocco: np.ndarray) -> None:
        """Audio della call, mono float32 a 48 kHz, appena catturato."""
        with self._lock:
            self._originale.append(np.asarray(blocco, np.float32))
            self._n_originale += len(blocco)
            while self._n_originale > MAX_ORIGINALE and self._originale:
                vecchio = self._originale.popleft()
                self._n_originale -= len(vecchio)
                self.buttati_ms += len(vecchio) * 1000 // FREQ_MIXER

    def aggiungi_voce(self, audio: np.ndarray) -> bool:
        """Voce tradotta, mono float32 a 48 kHz. False se la coda è piena (la traduzione non sta dietro)."""
        with self._lock:
            if self._n_voce + len(audio) > MAX_VOCE:
                return False
            self._voce.append(np.asarray(audio, np.float32))
            self._n_voce += len(audio)
            return True

    @property
    def voce_in_coda_s(self) -> float:
        return self._n_voce / FREQ_MIXER

    @property
    def parla(self) -> bool:
        return self._n_voce > 0

    # ---- uscita ----
    @staticmethod
    def _preleva(coda: deque, n: int) -> tuple[np.ndarray, int]:
        out = np.zeros(n, np.float32)
        presi = 0
        while presi < n and coda:
            pezzo = coda[0]
            k = min(n - presi, len(pezzo))
            out[presi:presi + k] = pezzo[:k]
            presi += k
            if k == len(pezzo):
                coda.popleft()
            else:
                coda[0] = pezzo[k:]
        return out, presi

    def prossimo(self, n: int = TRAMA) -> np.ndarray:
        with self._lock:
            originale, k = self._preleva(self._originale, n)
            self._n_originale -= k
            voce, k = self._preleva(self._voce, n)
            self._n_voce -= k
            obiettivo = self.volume_originale * (DUCKING if k else 1.0)
        # rampa lineare dentro la trama: niente "clic" quando il volume cambia
        inizio = self._guadagno
        passo = max(-RAMPA, min(RAMPA, obiettivo - inizio))
        self._guadagno = inizio + passo
        guadagno = np.linspace(inizio, self._guadagno, n, dtype=np.float32)
        return np.clip(originale * guadagno + voce, -1.0, 1.0)


class MixerCuffie(threading.Thread):
    """Suona il mixer sulle cuffie, una trama da 20 ms per volta. Il ritmo lo dà WASAPI (play è bloccante)."""

    def __init__(self, cuffie, mixer: Mixer):
        super().__init__(daemon=True, name="interprete-cuffie")
        self.cuffie, self.mixer = cuffie, mixer
        self._ferma = threading.Event()

    def run(self) -> None:
        try:
            import pythoncom
            pythoncom.CoInitialize()
        except ImportError:
            pass
        try:
            # buffer da 60 ms: abbastanza per non avere buchi, poco per non ritardare l'originale
            with self.cuffie.player(samplerate=FREQ_MIXER, blocksize=FREQ_MIXER * 6 // 100) as player:
                while not self._ferma.is_set():
                    player.play(self.mixer.prossimo())
        except Exception:  # noqa: BLE001
            log.exception("uscita cuffie della modalità interprete interrotta")

    def ferma(self) -> None:
        self._ferma.set()


def stesso_cavo(cattura: str, uscita: str) -> bool:
    """True se un dispositivo di cattura ("CABLE-A Output …") e un'uscita ("CABLE-A Input …") sono i due capi
    dello stesso cavo virtuale VB-Audio. Serve a fermare due errori di configurazione che fanno eco."""
    def cavo(nome: str) -> str:
        n = nome.lower()
        if "cable" not in n:
            return ""
        for capo in ("output", "input"):
            n = n.replace(capo, "")
        return " ".join(n.replace("(", " ").replace(")", " ").split())
    a, b = cavo(cattura), cavo(uscita)
    return bool(a) and a == b
