"""Modalità interprete: in cuffia senti l'interlocutore nella tua lingua.

Instradamento (vedi README):

    Zoom/Teams ──altoparlante──▶ "Hi-Fi Cable Input" ══cavo virtuale══▶ "Hi-Fi Cable Output" ──▶ Call Bridge Translator (cattura)
                                                                                                  │
    cuffie ◀── MixerCuffie: voce tradotta (Piper) + originale a volume basso, abbassato ancora mentre parla la voce

Il secondo cavo: VB-Audio Hi-Fi Cable (gratuito, consigliato) oppure VB-Cable A+B ("CABLE-A Input/Output") o un
ingresso virtuale di Voicemeeter. L'audio della call si cattura dal secondo cavo come MICROFONO, non in loopback delle cuffie: in loopback
Call Bridge Translator riascolterebbe la propria voce italiana e la ritradurrebbe (eco). Tu non senti più la call
direttamente: la senti solo attraverso il mixer.

Il cuore è `Mixer`, senza dispositivi e testabile ovunque; `MixerCuffie` lo collega a un'uscita WASAPI.

Due orologi diversi. Il cavo virtuale e le cuffie sono due dispositivi, ognuno col suo quarzo: "48000 Hz" dell'uno
non sono i 48000 Hz dell'altro (decine o centinaia di parti per milione). Senza correzione, in qualche minuto
l'originale o si accumula (ritardo che cresce, poi un taglio) o finisce (buchi e clic a ripetizione). Il mixer
tiene quindi un piccolo cuscinetto (~80 ms) e lo mantiene a livello ricampionando l'originale di una frazione
impercettibile (al massimo ±0,5%): se il cuscinetto cresce ne consuma un po' di più, se cala un po' di meno.
Il taglio netto resta solo come rete di sicurezza (uscita ferma per un attimo, portatile che si sveglia).
"""
from __future__ import annotations

import logging
import re
import threading
from collections import deque
from collections.abc import Callable

import numpy as np
from .interfaccia import testi_fissi, t as _t

log = logging.getLogger("voicebridge.interprete")

FREQ_MIXER = 48000
TRAMA = FREQ_MIXER // 50               # 20 ms per giro
# La cattura consegna blocchi da 50 ms e le cuffie ne chiedono 20 alla volta: il livello del cuscinetto fa su e giù
# di ~50 ms anche quando tutto va bene. Con il centro a 80 ms restano ~30 ms di margine per un thread in ritardo.
PARTENZA = FREQ_MIXER // 10            # 100 ms: l'originale parte (e riparte dopo un buco) solo con questo margine
CENTRO = FREQ_MIXER * 8 // 100         # 80 ms: il livello (misurato prima di ogni prelievo) tenuto dalla correzione
MAX_ORIGINALE = FREQ_MIXER * 24 // 100  # 240 ms: oltre, l'originale accumulato si butta (resta in tempo reale)
CORREZIONE_MAX = 0.005                 # ±0,5% di velocità: non si sente, e copre qualsiasi coppia di schede audio
TEMPO_MEDIA = 2.0                      # secondi su cui si media il livello (i blocchi da 50 ms lo fanno oscillare)
MAX_VOCE = FREQ_MIXER * 12             # 12 s di voce in coda al massimo: oltre, la frase si salta (resta il sottotitolo)
DUCKING = 0.35                         # mentre parla la voce, l'originale scende a questa frazione del suo volume
TEMPO_DISCESA = 0.12                   # secondi per abbassare l'originale quando la voce attacca
TEMPO_RISALITA = 0.40                  # secondi per rialzarlo quando la voce ha finito
TENUTA = FREQ_MIXER * 35 // 100        # 350 ms: tra una frase e l'altra l'originale resta basso (niente "pompaggio")


class Mixer:
    """Somma originale (attenuato) e voce tradotta. Gli ingressi arrivano da altri thread, `prossimo` da uno solo."""

    def __init__(self, volume_originale: float = 0.2, ducking: float = DUCKING, riposo: float = 1.0):
        self._volume = 0.0
        self.volume_originale = volume_originale
        # Livelli dell'originale (moltiplicano il volume): `riposo` quando non parla nessuno, `ducking` sotto la
        # voce tradotta o con `abbassa` acceso. Per le cuffie 1,0 e DUCKING; per il microfono virtuale
        # (voce diretta, 1.9.0) li decidono le impostazioni.
        self.ducking = min(max(float(ducking), 0.0), 1.0)
        self._riposo = min(max(float(riposo), 0.0), 1.0)
        self._ampiezza = 0.0   # salto da coprire dopo un cambio di `riposo` (interruttore voce diretta)
        self.abbassa = False
        self._originale: deque[np.ndarray] = deque()
        self._n_originale = 0
        self._voce: deque[np.ndarray] = deque()
        self._n_voce = 0
        self._riempio = True           # all'inizio e dopo un buco: si aspetta PARTENZA prima di suonare l'originale
        self._media = float(CENTRO)    # livello medio del cuscinetto, per la correzione della deriva
        self._resto = 0.0              # frazione di campione avanzata dal giro prima
        self._abbasso = self.riposo  # 1 = originale al suo volume, DUCKING = abbassato sotto la voce
        self._tenuta = 0
        self._guadagno = self._volume * self.riposo  # ultimo guadagno applicato: la trama dopo riparte da qui, senza scalini
        self._lock = threading.Lock()
        # diagnostica
        self.buttati_ms = 0            # originale scartato per restare in tempo reale
        self.buchi = 0                 # volte in cui l'originale è finito (cuscinetto vuoto)

    @property
    def volume_originale(self) -> float:
        return self._volume

    @volume_originale.setter
    def volume_originale(self, valore: float) -> None:
        self._volume = min(max(float(valore), 0.0), 1.0)

    # ---- ingressi (da altri thread) ----
    @property
    def riposo(self) -> float:
        return self._riposo

    @riposo.setter
    def riposo(self, valore: float) -> None:
        """Cambiato al volo (voce diretta dalla barra): la rampa copre tutto il salto nel tempo di sempre."""
        valore = min(max(float(valore), 0.0), 1.0)
        self._ampiezza = max(self._ampiezza, abs(valore - self._abbasso))
        self._riposo = valore

    def aggiungi_originale(self, blocco: np.ndarray) -> None:
        """Audio della call, mono float32 a 48 kHz, appena catturato."""
        blocco = np.asarray(blocco, np.float32)
        if not len(blocco):
            return
        with self._lock:
            self._originale.append(blocco)
            self._n_originale += len(blocco)
            if self._n_originale > MAX_ORIGINALE:
                # Nessuno sta suonando (o l'uscita si è fermata un attimo): si torna al livello normale in un colpo,
                # buttando il più vecchio. Tornare solo sotto il tetto lascerebbe il ritardo lì per mezzo minuto.
                troppi = self._n_originale - CENTRO
                self._scarta(self._originale, troppi)
                self._n_originale -= troppi
                self.buttati_ms += troppi * 1000 // FREQ_MIXER
                self._media = float(CENTRO)

    def aggiungi_voce(self, audio: np.ndarray) -> bool:
        """Voce tradotta, mono float32 a 48 kHz. False se la coda è piena (la traduzione non sta dietro)."""
        audio = np.asarray(audio, np.float32)
        with self._lock:
            # Una frase da sola più lunga del tetto passa lo stesso, se la coda è vuota: altrimenti non si direbbe mai.
            if self._n_voce and self._n_voce + len(audio) > MAX_VOCE:
                return False
            if len(audio):
                self._voce.append(audio)
                self._n_voce += len(audio)
            return True

    @property
    def voce_in_coda_s(self) -> float:
        return self._n_voce / FREQ_MIXER

    @property
    def originale_in_coda_ms(self) -> float:
        return self._n_originale * 1000 / FREQ_MIXER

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

    @staticmethod
    def _scarta(coda: deque, n: int) -> None:
        while n > 0 and coda:
            pezzo = coda[0]
            if len(pezzo) <= n:
                coda.popleft()
                n -= len(pezzo)
            else:
                coda[0] = pezzo[n:]
                n = 0

    def _prendi_originale(self, n: int) -> np.ndarray:
        """n campioni di originale, consumandone un filo di più o di meno per tenere il cuscinetto a CENTRO."""
        if self._riempio:
            if self._n_originale < PARTENZA:
                return np.zeros(n, np.float32)
            self._riempio = False
            self._media, self._resto = float(CENTRO), 0.0
        self._media += (self._n_originale - self._media) * min(1.0, n / (FREQ_MIXER * TEMPO_MEDIA))
        errore = (self._media - CENTRO) / CENTRO
        rapporto = 1.0 + max(-CORREZIONE_MAX, min(CORREZIONE_MAX, errore * CORREZIONE_MAX))
        voluti = n * rapporto + self._resto
        m = int(voluti)
        self._resto = voluti - m
        grezzo, presi = self._preleva(self._originale, m)
        self._n_originale -= presi
        if presi < m:  # finito: il resto della trama è silenzio, e si riparte solo con il margine ricostruito
            self.buchi += 1
            self._riempio = True
        if m == n:
            return grezzo
        return np.interp(np.linspace(0.0, m - 1.0, n), np.arange(m), grezzo).astype(np.float32)

    def prossimo(self, n: int = TRAMA) -> np.ndarray:
        """La prossima trama da mandare alle cuffie (mono float32 a 48 kHz)."""
        with self._lock:
            originale = self._prendi_originale(n)
            voce, k = self._preleva(self._voce, n)
            self._n_voce -= k
            volume = self._volume
        if k:
            self._tenuta = TENUTA
        else:
            self._tenuta = max(0, self._tenuta - n)
        obiettivo = self.ducking if (k or self._tenuta or self.abbassa) else self.riposo
        # rampa a tempo fisso, lineare dentro la trama: niente "clic" quando il volume cambia
        tempo = TEMPO_DISCESA if obiettivo < self._abbasso else TEMPO_RISALITA
        passo = max(abs(self.riposo - self.ducking), self._ampiezza, 0.05) * n / (FREQ_MIXER * tempo)
        self._abbasso += max(-passo, min(passo, obiettivo - self._abbasso))
        if self._abbasso == obiettivo:
            self._ampiezza = 0.0
        inizio, self._guadagno = self._guadagno, volume * self._abbasso
        guadagno = np.linspace(inizio, self._guadagno, n, dtype=np.float32)
        return np.clip(originale * guadagno + voce, -1.0, 1.0)


# Muto (dalla 1.10.4, chiesto dopo la prova della 1.10.1): UNO per tutto il processo, controllato
# nell'ultimo punto prima del cavo verso la call. Vale per ogni flusso verso la call, anche uno rimasto aperto per
# errore (come la seconda catena della 1.10.1): voce diretta, sottofondo e voce tradotta tacciono insieme.
MUTO = threading.Event()


def silenzia_trama(trama: np.ndarray, prima: bool, adesso: bool) -> np.ndarray:
    """Applica il muto a una trama: rampa di una trama al cambio di stato (niente clic), zeri se resta muto."""
    if not prima and not adesso:
        return trama
    if prima and adesso:
        return np.zeros_like(trama)
    n = len(trama)
    rampa = np.linspace(1.0, 0.0, n, dtype=np.float32) if adesso else np.linspace(0.0, 1.0, n, dtype=np.float32)
    if trama.ndim > 1:
        rampa = rampa[:, None]
    return (trama * rampa).astype(trama.dtype, copy=False)


class MixerCuffie(threading.Thread):
    """Suona il mixer sulle cuffie, una trama da 20 ms per volta. Il ritmo lo dà WASAPI (play è bloccante).
    Con `verso_call` (il microfono virtuale) rispetta il muto."""

    def __init__(self, cuffie, mixer: Mixer, on_errore: Callable[[str], None] | None = None,
                 nome: str = "interprete-cuffie", verso_call: bool = False):
        super().__init__(daemon=True, name=nome)
        self.cuffie, self.mixer, self.on_errore = cuffie, mixer, on_errore
        self.verso_call = verso_call
        self._ferma = threading.Event()

    def _trama(self, muto_prima: bool) -> tuple[np.ndarray, bool]:
        trama = self.mixer.prossimo()   # sempre consumata: la voce tradotta col muto si perde, non si accumula
        if not self.verso_call:
            return trama, False
        muto = MUTO.is_set()
        return silenzia_trama(trama, muto_prima, muto), muto

    def run(self) -> None:
        try:
            import pythoncom
            pythoncom.CoInitialize()
        except ImportError:
            pass
        try:
            # buffer da 60 ms: abbastanza per non avere buchi, poco per non ritardare l'originale
            with self.cuffie.player(samplerate=FREQ_MIXER, blocksize=FREQ_MIXER * 6 // 100) as player:
                # Partendo già col Muto (salvato) la prima trama non deve fare la rampa da pieno volume.
                muto = self.verso_call and MUTO.is_set()
                while not self._ferma.is_set():
                    trama, muto = self._trama(muto)
                    player.play(trama)
        except Exception as e:  # noqa: BLE001
            log.exception("uscita cuffie della modalità interprete interrotta")
            if self.on_errore and not self._ferma.is_set():
                self.on_errore(_t("Modalità interprete: l'uscita in cuffia si è interrotta ({name__}). Controlla le cuffie e riapri le impostazioni.", name__=type(e).__name__))

    def ferma(self) -> None:
        self._ferma.set()


# ---- controlli sull'instradamento: gli stessi per la finestra, per l'avvio e per il collaudo ----
_CAPI = {"input", "output", "in", "out", "16ch"}
_DRIVER = re.compile(r"\(([^()]*voicemeeter[^()]*)\)")
_DRIVER_VB = re.compile(r"\(([^()]*vb-audio[^()]*cable[^()]*)\)\s*$")
_BUS = re.compile(r"[ab][1-5]")


# Cavi che Call Bridge Translator crea da sé su Linux (vb/cavi_linux.py): due capi per cavo, nomi fissi in inglese.
# Anche il «Monitor of …» del sistema è un capo dello stesso cavo.
_CAVI_LINUX = {"call bridge voice": "call bridge cable 1", "call bridge microphone": "call bridge cable 1",
               "call bridge speaker": "call bridge cable 2", "call bridge listen": "call bridge cable 2"}


def _cavo_linux(n: str) -> str:
    for capo, cavo in _CAVI_LINUX.items():
        if n == capo or n.endswith(" " + capo):
            return cavo
    return ""


def cavo_virtuale(nome: str) -> str:
    """Il nome del cavo VB-Audio senza il capo ("CABLE-A Input (VB-Audio Cable A)" -> "cable-a vb-audio cable a"),
    oppure "" se il dispositivo non è un cavo virtuale.

    Voicemeeter: i suoi dispositivi non hanno "cable" nel nome e i due capi si chiamano in modo diverso
    ("Voicemeeter Input" in uscita, "Voicemeeter Out B1" o "VoiceMeeter Output" in registrazione). Li lega il nome
    del driver tra parentesi ("VB-Audio Voicemeeter VAIO", "… AUX VAIO", "… VAIO3"): è quello l'identità del cavo.
    Approssimazione voluta: dentro Voicemeeter l'ingresso VAIO può andare a più bus, ma VAIO In -> B1 è il caso
    tipico, e trattarli come un cavo solo è ciò che serve all'antieco."""
    n = nome.lower()
    linux = _cavo_linux(n)
    if linux:
        return linux
    if "voicemeeter" in n:
        driver = _DRIVER.search(n)
        if driver:
            return " ".join(driver.group(1).split())
        parole = n.replace("(", " ").replace(")", " ").split()
        return " ".join(p for p in parole if p not in _CAPI and not _BUS.fullmatch(p))
    if "cable" not in n or not (n.lstrip().startswith("cable") or "vb-audio" in n):
        return ""
    # Il driver tra parentesi è l'identità del cavo, come per Voicemeeter. Il nome prima della parentesi può essere
    # quello di Windows nella sua lingua: col driver Hi-Fi Cable nuovo un Windows italiano mostra
    # «Altoparlanti (VB-Audio Hi-Fi Cable)» e «Microfono (VB-Audio Hi-Fi Cable)», non «Hi-Fi Cable Input/Output»
    # (prova sul portatile, 12 dicembre): i due capi non si riconoscevano più come lo stesso cavo.
    driver = _DRIVER_VB.search(n)
    if driver:
        return " ".join(driver.group(1).split())
    parole = n.replace("(", " ").replace(")", " ").split()
    return " ".join(p for p in parole if p not in _CAPI)


def stesso_cavo(a: str, b: str) -> bool:
    """True se i due dispositivi ("CABLE-A Output …" in cattura e "CABLE-A Input …" in uscita) sono capi dello
    stesso cavo virtuale VB-Audio. Serve a fermare gli errori di configurazione che fanno eco."""
    cavo_a, cavo_b = cavo_virtuale(a), cavo_virtuale(b)
    return bool(cavo_a) and cavo_a == cavo_b


COME_SI_FA: str = ""


@testi_fissi(globals())
def _testi_come_si_fa():
    # Testi fissi ritradotti a ogni cambio della lingua dell'interfaccia (vb/interfaccia.testi_fissi).
    COME_SI_FA = (_t("Installa Hi-Fi Cable (gratuito) da «Configura Call Bridge Translator» (menu Start, passo 2), in Zoom/Teams "
                  "imposta l'altoparlante su «… (VB-Audio Hi-Fi Cable)» e in ⚙ › Interprete scegli «… (VB-Audio Hi-Fi Cable)» "
                  "come audio della call."))
    return {"COME_SI_FA": COME_SI_FA}


def problemi_instradamento(cattura: str, cattura_presente: bool, microfono_virtuale: str, cuffie: str) -> list[str]:
    """Cosa non va nell'instradamento della modalità interprete (lista vuota = a posto).
    `cuffie` vuoto = uscita predefinita di sistema non ancora nota: non si giudica."""
    problemi = []
    if not cattura_presente:
        problemi.append(_t("Il secondo cavo virtuale non c'è (cercavo «{valore}»): senza, la call non arriva a Call Bridge Translator. {COME_SI_FA}", valore=cattura or 'Hi-Fi Cable Output', COME_SI_FA=COME_SI_FA))
    elif stesso_cavo(cattura, microfono_virtuale):
        problemi.append(_t("«{cattura}» è l'altro capo del microfono virtuale: Call Bridge Translator riascolterebbe la tua voce tradotta e te la ritradurrebbe (eco). Serve un secondo cavo. {COME_SI_FA}", cattura=cattura, COME_SI_FA=COME_SI_FA))
    if cuffie:
        if cuffie == microfono_virtuale or stesso_cavo(cuffie, microfono_virtuale):
            problemi.append(_t('Le cuffie non possono essere il microfono virtuale («{cuffie}»): la voce tradotta per te finirebbe nella call. Scegli le cuffie vere.', cuffie=cuffie))
        elif cattura_presente and stesso_cavo(cattura, cuffie):
            problemi.append(_t('Le cuffie non possono essere il cavo da cui si cattura la call («{cuffie}»): la voce tradotta rientrerebbe e verrebbe ritradotta senza fine (eco). Scegli le cuffie vere.', cuffie=cuffie))
        elif cavo_virtuale(cuffie):
            problemi.append(_t('«{cuffie}» è un cavo virtuale, non delle cuffie: non sentiresti niente. Scegli le cuffie vere.', cuffie=cuffie))
    return problemi
