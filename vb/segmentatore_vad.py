"""Divide l'audio della chiamata in frasi (VAD a energia con soglia adattiva).

Rispetto a Cicada (pausa 0,6 s, massimo 8 s) taglia prima: pausa 0,45 s e massimo 6 s,
così la traduzione parte prima. Per la tua voce non serve: col push-to-talk la frase finisce quando rilasci il tasto.
"""
from __future__ import annotations

from collections import deque
from collections.abc import Callable

import numpy as np

FREQ = 16000
FINESTRA = 480  # 30 ms


class SegmentatoreVAD:
    def __init__(self, on_frase: Callable[[np.ndarray], None], pausa: float = 0.45, massimo: float = 6.0,
                 minimo_parlato: float = 0.3, pre_roll: float = 0.2, soglia_minima: float = 0.006,
                 margine: float = 3.0, on_parziale: Callable[[np.ndarray], None] | None = None,
                 parziale_ogni: float = 1.5):
        self.on_frase, self.on_parziale = on_frase, on_parziale
        self.pausa_f = int(pausa * FREQ / FINESTRA)
        self.massimo_c = int(massimo * FREQ)
        self.minimo_f = int(minimo_parlato * FREQ / FINESTRA)
        self.soglia_minima, self.margine = soglia_minima, margine
        self.parziale_c = int(parziale_ogni * FREQ)
        self._prima: deque = deque(maxlen=max(1, int(pre_roll * FREQ / FINESTRA)))
        self._resto = np.zeros(0, np.float32)
        self._frase: list[np.ndarray] = []
        self._livelli: list[float] = []
        self._campioni = 0
        self._silenzio = 0
        self._parlato = 0
        self._rumore = 0.003
        self._ultimo_parziale = 0
        self.attivo = False

    def soglia(self) -> float:
        return max(self.soglia_minima, self._rumore * self.margine)

    def alimenta(self, audio: np.ndarray) -> None:
        dati = np.concatenate([self._resto, audio.astype(np.float32)])
        n = len(dati) // FINESTRA * FINESTRA
        for i in range(0, n, FINESTRA):
            self._finestra(dati[i:i + FINESTRA])
        self._resto = dati[n:]

    def _finestra(self, f: np.ndarray) -> None:
        rms = float(np.sqrt(np.mean(f * f)))
        voce = rms >= self.soglia()
        if not voce and not self.attivo:
            self._rumore = 0.95 * self._rumore + 0.05 * rms
        if not self.attivo:
            self._prima.append(f)
            if voce:
                self.attivo = True
                self._frase = list(self._prima)
                self._livelli = [0.0] * (len(self._frase) - 1) + [rms]
                self._campioni = sum(len(x) for x in self._frase)
                self._silenzio, self._parlato, self._ultimo_parziale = 0, 1, self._campioni
            return
        self._frase.append(f)
        self._livelli.append(rms)
        self._campioni += len(f)
        if voce:
            self._parlato += 1
            self._silenzio = 0
        else:
            self._silenzio += 1
        if self._silenzio >= self.pausa_f:
            self._chiudi(taglia_silenzio=True)
        elif self._campioni >= self.massimo_c:
            self._taglia_nel_punto_piu_quieto()
        elif self.on_parziale and self._campioni - self._ultimo_parziale >= self.parziale_c:
            self._ultimo_parziale = self._campioni
            self.on_parziale(np.concatenate(self._frase))

    def _taglia_nel_punto_piu_quieto(self, finestra: float = 1.5) -> None:
        """Al limite di durata non taglia a metà parola: cerca la pausa più profonda dell'ultimo secondo e mezzo."""
        n = min(len(self._livelli) - 1, int(finestra * FREQ / FINESTRA))
        punto = len(self._livelli) - n + int(np.argmin(self._livelli[-n:]))
        resto, livelli_resto = self._frase[punto:], self._livelli[punto:]
        self._frase, self._livelli = self._frase[:punto], self._livelli[:punto]
        self._silenzio = 0
        self._chiudi(taglia_silenzio=False)
        self.attivo = True
        self._frase, self._livelli = resto, livelli_resto
        self._campioni = sum(len(x) for x in resto)
        self._parlato = sum(1 for v in livelli_resto if v >= self.soglia())
        self._ultimo_parziale = self._campioni

    def _chiudi(self, taglia_silenzio: bool) -> None:
        frase = np.concatenate(self._frase) if self._frase else np.zeros(0, np.float32)
        if taglia_silenzio:
            frase = frase[:max(0, len(frase) - (self._silenzio - 3) * FINESTRA)]
        parlato = self._parlato
        self._frase, self._livelli, self._campioni, self._silenzio, self._parlato = [], [], 0, 0, 0
        self.attivo = False
        self._prima.clear()
        if parlato >= self.minimo_f:
            self.on_frase(frase)

    def svuota(self) -> None:
        if self.attivo:
            self._chiudi(taglia_silenzio=False)
