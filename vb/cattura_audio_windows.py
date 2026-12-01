"""Audio di Windows con la libreria soundcard (WASAPI).

- Loopback: registra ciò che esce dalle tue cuffie/casse (la voce degli altri in Zoom/Teams), senza driver.
- Microfono: sempre aperto mentre l'app è attiva, così il push-to-talk ha subito il pre-roll.
- Microfono virtuale: suona la voce tradotta su "CABLE Input"; in Zoom/Teams scegli "CABLE Output" come microfono.
"""
from __future__ import annotations

import logging
import threading
from collections.abc import Callable

import numpy as np

from .segmentatore_vad import FREQ
from .sintesi_vocale_motori import ricampiona

log = logging.getLogger("voicebridge.audio")
FREQ_DISPOSITIVO = 48000
BLOCCO = FREQ_DISPOSITIVO // 20  # 50 ms


def _sc():
    import soundcard
    return soundcard


def _trova(elenco, nome: str):
    if not nome:
        return None
    nome = nome.lower()
    for d in elenco:
        if d.name.lower() == nome:
            return d
    for d in elenco:
        if nome in d.name.lower() or d.name.lower() in nome:
            return d
    return None


def elenca_dispositivi() -> dict[str, list[str]]:
    sc = _sc()
    return {"microfoni": [m.name for m in sc.all_microphones()], "uscite": [s.name for s in sc.all_speakers()]}


class _Registratore(threading.Thread):
    def __init__(self, sorgente, on_blocco: Callable[[np.ndarray], None], nome: str):
        super().__init__(daemon=True, name=nome)
        self.sorgente, self.on_blocco = sorgente, on_blocco
        self._ferma = threading.Event()

    def run(self) -> None:
        try:
            import pythoncom  # COM per thread su Windows (WASAPI)
            pythoncom.CoInitialize()
        except ImportError:
            pass
        try:
            with self.sorgente.recorder(samplerate=FREQ_DISPOSITIVO, blocksize=BLOCCO) as rec:
                while not self._ferma.is_set():
                    dati = rec.record(numframes=BLOCCO)
                    mono = dati.mean(axis=1) if dati.ndim > 1 else dati
                    self.on_blocco(ricampiona(mono.astype(np.float32), FREQ_DISPOSITIVO, FREQ))
        except Exception:  # noqa: BLE001
            log.exception("cattura %s interrotta", self.name)

    def ferma(self) -> None:
        self._ferma.set()


class AudioWindows:
    def __init__(self, nome_microfono: str, nome_uscita_chiamata: str, nome_microfono_virtuale: str):
        sc = _sc()
        self.microfono = _trova(sc.all_microphones(), nome_microfono) or sc.default_microphone()
        uscita = _trova(sc.all_speakers(), nome_uscita_chiamata) or sc.default_speaker()
        self.loopback = sc.get_microphone(id=str(uscita.name), include_loopback=True)
        self.virtuale = _trova(sc.all_speakers(), nome_microfono_virtuale)
        if self.virtuale is None:
            raise RuntimeError("Microfono virtuale non trovato: installa VB-Cable (vb-audio.com/Cable) e riavvia")
        if self.virtuale.name == uscita.name:
            raise RuntimeError("Il microfono virtuale non può coincidere con l'uscita della chiamata (eco)")
        self._thread: list[_Registratore] = []
        self._lock_riproduzione = threading.Lock()

    def avvia(self, on_loro: Callable[[np.ndarray], None], on_mio: Callable[[np.ndarray], None]) -> None:
        self._thread = [_Registratore(self.loopback, on_loro, "loopback"),
                        _Registratore(self.microfono, on_mio, "microfono")]
        for t in self._thread:
            t.start()

    def riproduci(self, audio: np.ndarray, sr: int) -> None:
        dati = ricampiona(audio, sr, FREQ_DISPOSITIVO)
        dati = np.clip(dati, -1, 1)
        with self._lock_riproduzione:
            self.virtuale.play(dati, samplerate=FREQ_DISPOSITIVO)

    def ferma(self) -> None:
        for t in self._thread:
            t.ferma()
