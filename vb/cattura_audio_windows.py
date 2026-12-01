"""Audio di Windows con la libreria soundcard (WASAPI).

- Loopback: registra ciò che esce dalle tue cuffie/casse (la voce degli altri in Zoom/Teams), senza driver.
- Microfono: sempre aperto mentre l'app è attiva, così il push-to-talk ha subito il pre-roll.
- Microfono virtuale: suona la voce tradotta su "CABLE Input"; in Zoom/Teams scegli "CABLE Output" come microfono.
"""
from __future__ import annotations

import logging
import queue
import threading
import time
import warnings
from collections.abc import Callable

import numpy as np

from .segmentatore_vad import FREQ
from .sintesi_vocale_motori import ricampiona

log = logging.getLogger("voicebridge.audio")
FREQ_DISPOSITIVO = 48000
BLOCCO = FREQ_DISPOSITIVO // 20  # 50 ms: quanto si legge alla volta
# Buffer di WASAPI (in soundcard "blocksize" = durata del buffer). Prima era uguale al blocco letto, 50 ms:
# zero margine, e ogni ritardo del thread (GIL occupato da Whisper/Ollama, VM lenta) faceva perdere audio
# ("data discontinuity in recording"). Mezzo secondo di buffer non aggiunge latenza: si legge comunque ogni 50 ms.
BUFFER_WASAPI = FREQ_DISPOSITIVO // 2
MESSAGGIO_BUCO = "data discontinuity in recording"


class ContatoreBuchi:
    """Conta i buchi nella cattura invece di inondare la console: un riepilogo nel log ogni 30 s al massimo."""

    def __init__(self, ogni: float = 30.0):
        self.totale = 0
        self._dall_ultimo = 0
        self._ultimo = 0.0
        self._ogni = ogni
        self._lock = threading.Lock()

    def segnala(self) -> None:
        with self._lock:
            self.totale += 1
            self._dall_ultimo += 1
            adesso = time.monotonic()
            if adesso - self._ultimo < self._ogni:
                return
            n, self._dall_ultimo, self._ultimo = self._dall_ultimo, 0, adesso
        log.warning("cattura audio: %d buchi (discontinuità) dall'ultimo avviso, %d in tutto. "
                    "Se sono tanti: CPU sovraccarica o driver audio della VM.", n, self.totale)


BUCHI = ContatoreBuchi()
_avvisi_agganciati = False


def aggancia_avvisi_soundcard() -> None:
    """Gli avvisi "data discontinuity" di soundcard finiscono nel contatore; tutti gli altri restano come sono."""
    global _avvisi_agganciati
    if _avvisi_agganciati:
        return
    _avvisi_agganciati = True
    originale = warnings.showwarning
    warnings.filterwarnings("always", message=MESSAGGIO_BUCO)  # ogni buco va contato, non solo il primo

    def mostra(messaggio, categoria, file, riga, flusso=None, testo=None):
        if MESSAGGIO_BUCO in str(messaggio):
            BUCHI.segnala()
            return
        originale(messaggio, categoria, file, riga, flusso, testo)

    warnings.showwarning = mostra


def _sc():
    import soundcard
    from .compat_soundcard_wasapi import installa
    installa()  # dispositivi con mix format non esteso (es. Jabra Link 370): vedi il modulo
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
    """Un thread legge e basta (così WASAPI non resta mai senza lettore); un secondo thread converte e passa
    l'audio al resto dell'app. Se l'elaborazione rallenta, si accumula nella coda invece di perdere audio."""

    def __init__(self, sorgente, on_blocco: Callable[[np.ndarray], None], nome: str):
        super().__init__(daemon=True, name=nome)
        self.sorgente, self.on_blocco = sorgente, on_blocco
        self._ferma = threading.Event()
        self._coda: queue.Queue = queue.Queue(maxsize=200)  # 10 s di audio
        self._elabora = threading.Thread(target=self._consegna, daemon=True, name=f"{nome}-elabora")

    def run(self) -> None:
        aggancia_avvisi_soundcard()
        try:
            import pythoncom  # COM per thread su Windows (WASAPI)
            pythoncom.CoInitialize()
        except ImportError:
            pass
        self._elabora.start()
        try:
            with self.sorgente.recorder(samplerate=FREQ_DISPOSITIVO, blocksize=BUFFER_WASAPI) as rec:
                while not self._ferma.is_set():
                    dati = rec.record(numframes=BLOCCO)
                    try:
                        self._coda.put_nowait(dati)
                    except queue.Full:  # elaborazione bloccata da 10 s: meglio buttare il vecchio che fermarsi
                        BUCHI.segnala()
        except Exception:  # noqa: BLE001
            log.exception("cattura %s interrotta", self.name)
        finally:
            self._coda.put(None)

    def _consegna(self) -> None:
        while (dati := self._coda.get()) is not None:
            try:
                mono = dati.mean(axis=1) if dati.ndim > 1 else dati
                self.on_blocco(ricampiona(mono.astype(np.float32), FREQ_DISPOSITIVO, FREQ))
            except Exception:  # noqa: BLE001
                log.exception("elaborazione audio %s", self.name)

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
