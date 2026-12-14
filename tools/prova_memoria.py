"""Quale parte fa crescere la memoria? Fa girare UNA parte di Call Bridge Translator da sola e misura la memoria privata.

Prova 1.11.98: con la catena ferma (Muto, dal cavo) la memoria privata saliva di circa 30 MB al minuto, mentre gli
oggetti Python restavano fermi: la crescita è nativa. Questo script separa i sospetti, uno per volta:

    python tools\\prova_memoria.py registra --dispositivo "Hi-Fi Cable Output" --minuti 10
    python tools\\prova_memoria.py suona --dispositivo "CABLE Input" --minuti 10
    python tools\\prova_memoria.py whisper --minuti 10
    python tools\\prova_memoria.py barra --minuti 10

- registra: un lettore WASAPI come quello di Call Bridge Translator (48 kHz, blocchi da 50 ms, ricampionato a 16 kHz).
- suona: silenzio sul dispositivo, a trame da 20 ms, come il mixer verso il cavo.
- whisper: il modello caricato su CUDA, poi una trascrizione ogni 5 s di audio lungo da 1 a 8 s (lunghezze diverse,
  come le frasi vere: la prova 1.11.99 cresceva di circa 2,4 MB per frase con 90 frasi in 15 minuti).
- barra: la barra con i misuratori che si muovono, senza audio.

Ogni 30 s stampa memoria privata e working set; alla fine la pendenza in MB al minuto. Una parte con pendenza vicina
a zero è innocente. Non registra né salva audio: i blocchi letti si buttano subito.
"""

from __future__ import annotations

import argparse
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vb.diagnostica_memoria import memoria_processo  # noqa: E402


def _trova(elenco, nome: str):
    nome = nome.lower()
    for d in elenco:
        if nome in d.name.lower():
            return d
    raise SystemExit(f"dispositivo non trovato: {nome!r}. Ci sono: " + ", ".join(d.name for d in elenco))


def registra(dispositivo: str, ferma: threading.Event) -> None:
    import soundcard as sc

    from vb.cattura_audio_windows import BLOCCO, BUFFER_WASAPI, FREQ_DISPOSITIVO
    from vb.sintesi_vocale_motori import ricampiona
    microfono = _trova(sc.all_microphones(include_loopback=True), dispositivo)
    with microfono.recorder(samplerate=FREQ_DISPOSITIVO, blocksize=BUFFER_WASAPI) as rec:
        while not ferma.is_set():
            dati = rec.record(numframes=BLOCCO)
            ricampiona(dati.mean(axis=1) if dati.ndim > 1 else dati, FREQ_DISPOSITIVO, 16000)


def suona(dispositivo: str, ferma: threading.Event) -> None:
    import numpy as np
    import soundcard as sc

    from vb.interprete_cuffie import FREQ_MIXER, TRAMA
    uscita = _trova(sc.all_speakers(), dispositivo)
    silenzio = np.zeros(TRAMA, np.float32)
    with uscita.player(samplerate=FREQ_MIXER, blocksize=FREQ_MIXER * 6 // 100) as player:
        while not ferma.is_set():
            player.play(silenzio)


def whisper(_: str, ferma: threading.Event) -> None:
    import numpy as np

    from vb.impostazioni import carica
    from vb.riconoscimento_whisper import RiconoscitoreWhisper
    imp = carica()
    stt = RiconoscitoreWhisper(imp.modello_whisper)
    stt.carica()
    print(f"Whisper caricato su {stt.dispositivo}", flush=True)
    caso = np.random.default_rng(1)
    while not ferma.wait(5.0):
        secondi = float(caso.uniform(1.0, 8.0))
        audio = (caso.standard_normal(int(16000 * secondi)) * 0.02).astype(np.float32)
        stt.trascrivi(audio, lingua="it")


def _barra_principale(minuti: float) -> None:
    import math

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from vb.barra_sottotitoli import BarraSottotitoli
    from vb.impostazioni import carica
    from vb.ponte_segnali_qt import PonteEventi
    app = QApplication(sys.argv)
    ponte = PonteEventi()
    b = BarraSottotitoli(carica(), ponte)
    b.show()
    t0 = time.monotonic()
    livello = QTimer()
    livello.timeout.connect(lambda: (ponte.livello_audio("loro", abs(math.sin(time.monotonic()))),
                                     ponte.livello_audio("mio", abs(math.cos(time.monotonic())))))
    livello.start(50)
    misure = []
    orologio = QTimer()
    orologio.timeout.connect(lambda: _misura(misure, t0))
    orologio.start(30_000)
    QTimer.singleShot(int(minuti * 60_000), app.quit)
    _misura(misure, t0)
    app.exec()
    _riassunto(misure)


def _misura(misure: list, t0: float) -> None:
    ws, privata = memoria_processo()
    minuti = (time.monotonic() - t0) / 60
    misure.append((minuti, privata))
    print(f"{minuti:5.1f} min  privata {privata:7.0f} MB  working set {ws:7.0f} MB", flush=True)


def _riassunto(misure: list) -> None:
    # Si scarta il primo minuto (caricamenti e cache che si riempiono una volta sola).
    utili = [m for m in misure if m[0] >= 1.0] or misure
    if len(utili) < 2:
        print("troppo poche misure")
        return
    (m0, p0), (m1, p1) = utili[0], utili[-1]
    print(f"pendenza: {(p1 - p0) / max(m1 - m0, 1e-6):+.1f} MB/min (da {m0:.1f} a {m1:.1f} min)")


def main() -> int:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("parte", choices=("registra", "suona", "whisper", "barra"))
    a.add_argument("--dispositivo", default="", help="parte del nome del dispositivo (registra, suona)")
    a.add_argument("--minuti", type=float, default=10.0)
    arg = a.parse_args()
    if arg.parte == "barra":
        _barra_principale(arg.minuti)
        return 0
    if arg.parte in ("registra", "suona") and not arg.dispositivo:
        raise SystemExit("serve --dispositivo")
    ferma = threading.Event()
    errori: list[BaseException] = []

    def gira():
        try:
            import pythoncom
            pythoncom.CoInitialize()
        except ImportError:
            pass
        try:
            {"registra": registra, "suona": suona, "whisper": whisper}[arg.parte](arg.dispositivo, ferma)
        except BaseException as e:  # noqa: BLE001
            errori.append(e)
            ferma.set()

    t = threading.Thread(target=gira, daemon=True)
    t.start()
    t0, misure = time.monotonic(), []
    _misura(misure, t0)
    fine = t0 + arg.minuti * 60
    while time.monotonic() < fine and not ferma.wait(min(30.0, max(0.0, fine - time.monotonic()))):
        _misura(misure, t0)
    ferma.set()
    t.join(5)
    if errori:
        print(f"errore: {errori[0]!r}")
        return 1
    _riassunto(misure)
    return 0


if __name__ == "__main__":
    sys.exit(main())
