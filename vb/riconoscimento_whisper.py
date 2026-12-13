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
    r"please subscribe|you\.?|\.+|…|"
    # Diciture legali e di fine video: compaiono su rumore, clic e silenzio (visto dal vivo: "Tutti i diritti riservati.")
    r"(tutti i )?diritti riservati|all rights reserved|copyright\b.*|©.*|"
    r"sottotitoli e revisione a cura di\b.*|trascrizione a cura di\b.*|traduzione a cura di\b.*|"
    r"\W*(musica|music|applausi|applause|risate|laughter)\W*|♪+)\W*$",
    re.I,
)

# Frasi vere ma che Whisper "inventa" anche quando premi il tasto senza parlare (visto nel collaudo sulla voce vera,
# large-v3-turbo su audio a rms ~0,001: "Grazie a tutti." 6 volte su 6). Non si scartano a priori, perché un
# "grazie" detto davvero deve passare: si scartano solo se nell'audio il VAD non trova voce.
_FANTASMI_DUBBI = re.compile(
    r"^\W*(grazie( a tutti| mille| a voi)?|thank you( all| everyone| very much)?|thanks( everyone| all)?|"
    r"ciao( a tutti)?|bye|okay|ok)\W*$",
    re.I,
)

# Sotto questa energia (rms della finestra di 200 ms più forte) nel push-to-talk non c'è voce: Whisper non parte.
# Silenzio misurato con cuffie USB: ~0,001. Voce normale: 0,02-0,3.
SOGLIA_VOCE_RMS = 0.005


def energia_voce(audio: np.ndarray, freq: int = 16000) -> float:
    """Energia della voce nel tratto più forte: rms su trame da 20 ms, mediana su 200 ms, poi il massimo.
    La mediana ignora un clic (una trama sola); la voce invece riempie le trame di fila, quindi anche una parola
    breve dentro una pressione lunga conta per intero (la media su tutto l'audio la nasconderebbe)."""
    trama = int(0.02 * freq)
    n = len(audio) // trama
    if n == 0:
        return float(np.sqrt(np.mean(audio.astype(np.float64) ** 2))) if len(audio) else 0.0
    rms = np.sqrt(np.mean(audio[:n * trama].astype(np.float64).reshape(n, trama) ** 2, axis=1))
    k = min(10, n)
    finestre = np.lib.stride_tricks.sliding_window_view(rms, k)
    return float(np.max(np.median(finestre, axis=1)))


def saturazione(audio: np.ndarray) -> float:
    """Frazione di campioni vicini al fondo scala: oltre ~0,1% il microfono distorce e Whisper sente peggio."""
    return float(np.mean(np.abs(audio) >= 0.97)) if len(audio) else 0.0


def c_e_voce(audio: np.ndarray, minima_s: float = 0.25) -> bool:
    """Silero VAD (incluso in faster-whisper): almeno minima_s secondi di parlato. Se il VAD non c'è, si fida."""
    try:
        from faster_whisper.vad import VadOptions, get_speech_timestamps
    except ImportError:
        return True
    pezzi = get_speech_timestamps(audio.astype(np.float32), VadOptions(min_silence_duration_ms=300, speech_pad_ms=100))
    return sum(p["end"] - p["start"] for p in pezzi) >= minima_s * 16000


@dataclass
class Trascrizione:
    testo: str
    lingua: str
    probabilita_lingua: float = 1.0
    correzioni_glossario: int = 0
    scartata: str = ""


def _prepara_dll_cuda() -> None:
    """Su Windows le librerie CUDA installate con pip (nvidia-cublas-cu12, nvidia-cudnn-cu12) stanno in
    site-packages\\nvidia\\*\\bin. ctranslate2 carica cuBLAS solo alla prima inferenza con la ricerca standard
    di Windows, che guarda il PATH e non le cartelle di os.add_dll_directory: le mettiamo in testa al PATH
    del solo processo. Visto sul PC di collaudo: senza questo il modello si carica su cuda e poi la prima
    trascrizione fallisce con "cublas64_12.dll is not found"."""
    import os
    import sys
    if sys.platform.startswith("linux"):
        _precarica_librerie_cuda_linux()
        return
    if sys.platform != "win32":
        return
    import glob
    import site
    radici = [os.path.join(sys.prefix, "Lib", "site-packages"), *site.getsitepackages()]
    if site.ENABLE_USER_SITE:  # pip install --user le mette qui
        radici.append(site.getusersitepackages())
    # normcase solo per confrontare (su Windows mette tutto in minuscolo): nel PATH vanno i percorsi come sono
    attuale = os.environ.get("PATH", "")
    visti = {os.path.normcase(p) for p in attuale.split(os.pathsep) if p}
    nuove: list[str] = []
    for radice in radici:
        for c in sorted(glob.glob(os.path.join(radice, "nvidia", "*", "bin"))):
            if os.path.normcase(c) not in visti:
                visti.add(os.path.normcase(c))
                nuove.append(c)
    if nuove:
        os.environ["PATH"] = os.pathsep.join(nuove + [attuale])


_PRECARICATE: list = []


def _precarica_librerie_cuda_linux() -> None:
    """Linux: le stesse librerie installate con pip stanno in site-packages/nvidia/*/lib, dove il caricatore di
    Linux non guarda (cerca solo nelle cartelle di sistema e in LD_LIBRARY_PATH, letto una volta all'avvio del
    processo: cambiarlo da qui non serve). Le si carica a mano col percorso completo, come «globali»: quando poi
    ctranslate2 chiede «libcublas.so.12» per nome, Linux vede che è già in memoria e usa quella. Chi ha CUDA
    installato nel sistema non ne ha bisogno: in quel caso non si trova niente da caricare."""
    import ctypes
    import glob
    import os
    import site
    import sys
    if _PRECARICATE:
        return
    radici = [*site.getsitepackages(), os.path.join(sys.prefix, "lib", f"python{sys.version_info[0]}.{sys.version_info[1]}",
                                                   "site-packages")]
    if site.ENABLE_USER_SITE:
        radici.append(site.getusersitepackages())
    # Ordine: cuBLASLt prima di cuBLAS (che lo usa), poi cuDNN (prima la libreria principale, poi le sue parti).
    for schema in ("cublas/lib/libcublasLt.so.*", "cublas/lib/libcublas.so.*", "cudnn/lib/libcudnn.so.*",
                   "cudnn/lib/libcudnn_*.so.*"):
        for radice in dict.fromkeys(radici):
            for percorso in sorted(glob.glob(os.path.join(radice, "nvidia", schema))):
                try:
                    _PRECARICATE.append(ctypes.CDLL(percorso, mode=ctypes.RTLD_GLOBAL))
                except OSError:   # scheda video o driver assenti: Whisper userà la CPU
                    pass


def cuda_disponibile() -> bool:
    _prepara_dll_cuda()
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count() > 0
    except Exception:  # noqa: BLE001
        return False


def scartare_segmento(s) -> bool:
    """Segmenti che Whisper produce senza voce vera: probabile silenzio con poca fiducia, oppure testo
    ripetitivo (rapporto di compressione alto, il classico "grazie grazie grazie…")."""
    if s.no_speech_prob > 0.6 and s.avg_logprob < -1.0:
        return True
    if getattr(s, "compression_ratio", 0.0) > 2.4:
        return True
    return s.avg_logprob < -1.5  # fiducia bassissima: meglio niente sottotitolo che uno inventato


# Il modello caricato resta in memoria tra un riavvio della catena e l'altro (salvataggio delle impostazioni,
# cambio cavo/programma). Prova 1.11.95: a ogni riavvio si caricava un Whisper nuovo mentre il vecchio era ancora
# vivo, +1,3 GB di memoria privata e qualche secondo di avvio. Se ne tiene uno solo: (nome, gpu) -> (modello, disp.).
_CARICATO: dict[tuple[str, bool, str], tuple[object, str, threading.Lock]] = {}
_LOCK_CARICATO = threading.Lock()


class RiconoscitoreWhisper:
    def __init__(self, modello: str = "large-v3-turbo", usa_gpu: bool = True, glossario: Glossario | None = None,
                 risolvi_modello=None, precisione: str = "float16"):
        self.nome_modello = modello
        self.precisione = precisione   # compute_type sulla GPU: «float16» o «int8_float16» (schede piccole)
        self.risolvi_modello = risolvi_modello or (lambda nome: nome)
        self.usa_gpu = usa_gpu
        self.glossario = glossario or Glossario()
        self._modello = None
        self._lock = threading.Lock()
        self.dispositivo = ""

    @property
    def gia_in_memoria(self) -> bool:
        """Il modello è già caricato (da questa catena o da una precedente): niente avviso «Carico Whisper»."""
        return self._modello is not None or self._chiave() in _CARICATO

    def _chiave(self) -> tuple[str, bool, str]:
        return self.nome_modello, bool(self.usa_gpu), self.precisione

    def carica(self) -> None:
        if self._modello is not None:
            return
        chiave = self._chiave()
        with _LOCK_CARICATO:
            if chiave in _CARICATO:
                # Anche il lock: due catene vicine (la nuova parte prima che la vecchia chiuda) non lo usano insieme.
                self._modello, self.dispositivo, self._lock = _CARICATO[chiave]
                return
            _CARICATO.clear()          # un altro modello (impostazioni cambiate): il vecchio si libera
            self._carica_nuovo()
            _CARICATO[chiave] = (self._modello, self.dispositivo, self._lock)

    def _carica_nuovo(self) -> None:
        from faster_whisper import WhisperModel
        if self.usa_gpu and cuda_disponibile():
            percorso = self.risolvi_modello(self.nome_modello)  # fuori dal try: un modello alterato deve fermare tutto
            try:
                modello = WhisperModel(percorso, device="cuda", compute_type=self.precisione)
                log.info("Whisper %s sulla GPU in %s", self.nome_modello, self.precisione)
                # Prova vera sulla GPU: cuBLAS/cuDNN si caricano solo alla prima inferenza, quindi un modello
                # "caricato su cuda" non basta a dire che la GPU funziona. Mezzo secondo di silenzio.
                list(modello.transcribe(np.zeros(8000, dtype=np.float32), language="en", beam_size=1,
                                        without_timestamps=True)[0])
                self._modello = modello
                self.dispositivo = "cuda"
                return
            except Exception as e:  # noqa: BLE001
                log.warning("GPU non utilizzabile (%s), passo alla CPU", type(e).__name__)
        nome = self.nome_modello if self.nome_modello in ("small", "base", "tiny") else "small"
        if nome != self.nome_modello:
            log.warning("Senza GPU uso Whisper %s invece di %s per restare in tempo reale", nome, self.nome_modello)
        self._modello = WhisperModel(self.risolvi_modello(nome), device="cpu", compute_type="int8")
        self.dispositivo = "cpu"

    def trascrivi(self, audio: np.ndarray, lingua: str | None = None, filtra_silenzio: bool = False,
                  contesto: str = "") -> Trascrizione:
        """audio: float32 mono 16 kHz. lingua None = rilevamento automatico.

        filtra_silenzio (audio della chiamata): prima di Whisper passa il VAD neurale Silero incluso in
        faster-whisper, che toglie rumore, clic e silenzio. È il filtro generale contro le frasi inventate:
        Whisper "sente" qualcosa anche dove non c'è voce. Col push-to-talk non serve: lì parli di sicuro.
        Una frase breve (fino a 4 parole) della call vale solo con almeno 0,4 s di parlato vero: sotto è quasi sempre
        un rumore o la coda di una frase che Whisper riempie di parole del glossario ("Requiem, indirizzo IP").

        contesto: le ultime frasi già sentite da quella persona. Entra nel prompt iniziale di Whisper, come fa Whisper
        stesso tra un pezzo e l'altro di un file lungo: aiuta a sentire di nuovo bene una parola già detta
        ("uninstalling" e non "on installing")."""
        self.carica()
        prompt = " ".join(p for p in (self.glossario.prompt_whisper(), contesto.strip()[-200:]) if p)
        with self._lock:
            segmenti, info = self._modello.transcribe(
                audio.astype(np.float32),
                language=lingua,
                beam_size=1,
                vad_filter=filtra_silenzio,
                vad_parameters={"min_silence_duration_ms": 300, "speech_pad_ms": 200} if filtra_silenzio else None,
                condition_on_previous_text=False,
                without_timestamps=True,
                initial_prompt=prompt or None,
                hotwords=self.glossario.hotwords() or None,
            )
            segmenti = list(segmenti)
        buoni = [s for s in segmenti if not scartare_segmento(s)]
        testo = " ".join(s.text.strip() for s in buoni).strip()
        if not filtra_silenzio and _FANTASMI_DUBBI.match(testo) and not c_e_voce(audio):
            # col VAD a monte (filtra_silenzio) il controllo è già fatto
            return Trascrizione("", info.language, info.language_probability, scartata=testo)
        if filtra_silenzio and testo and len(testo.split()) <= 4 and not c_e_voce(audio, 0.4):
            return Trascrizione("", info.language, info.language_probability, scartata=testo)
        return self.pulisci(testo, info.language, info.language_probability)

    def pulisci(self, testo: str, lingua: str, prob: float = 1.0) -> Trascrizione:
        if not testo or _FANTASMI.match(testo):
            return Trascrizione("", lingua, prob, scartata=testo)
        if testo.startswith("Glossario:"):
            return Trascrizione("", lingua, prob, scartata=testo)
        corretto, n = self.glossario.correggi(testo)
        return Trascrizione(corretto, lingua, prob, n)
