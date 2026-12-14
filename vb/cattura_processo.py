"""Cattura dell'audio di un solo programma (Zoom, Teams, …) invece di un dispositivo intero. Dalla 1.12, a scelta.

Perché: oggi la call si prende in loopback dall'uscita (senza interprete: anche notifiche, YouTube e ogni altro
suono del PC) oppure, con l'interprete, dal secondo cavo virtuale (Hi-Fi Cable), che va installato a mano e
nella prova della 1.11.90 perdeva pezzi. Windows 10 2004 e Windows 11 sanno catturare l'audio di un solo processo e
dei suoi figli («process loopback», ActivateAudioInterfaceAsync con VAD\\Process_Loopback): è quello che usano OBS
(«Cattura audio applicazione») e Cicada.

Cosa fa questo modulo:
- trova il programma della call in esecuzione (Zoom, Teams, Webex, WhatsApp, Discord, Slack, Skype, poi i browser
  per Meet), o quello scelto nelle impostazioni;
- `SorgenteProgramma` si comporta come un microfono di `soundcard` (`.name`, `.recorder(...).record(n)`), così
  il resto della cattura (`_Registratore`) non cambia. Se il programma non è ancora aperto restituisce silenzio e
  lo cerca ogni due secondi; se si chiude, torna a cercarlo. Non si ferma mai;
- `VolumeProgramma` (modalità interprete) abbassa il volume del solo programma della call nel mixer di Windows:
  l'originale lo suona Zoom stesso, piano, e Call Bridge Translator mette sopra la traduzione. All'uscita lo rimette com'era.

Se Windows non supporta la cattura per processo (`supportata()` falso) Call Bridge Translator resta sul cavo come prima.
Nessun permesso di amministratore, nessun driver.
"""
from __future__ import annotations

import logging
import os
import sys
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
from .interfaccia import testi_fissi, t as _t

log = logging.getLogger("voicebridge.cattura_processo")

# Programmi di call, nell'ordine in cui si cercano con «automatico». I browser per ultimi: Meet gira lì, ma lì
# suonano anche le altre schede.
PROGRAMMI_CALL: dict[str, tuple[str, ...]] = {
    "zoom": ("zoom.exe",),
    "teams": ("ms-teams.exe", "teams.exe"),
    "webex": ("ciscocollabhost.exe", "webexmta.exe", "atmgr.exe"),
    "whatsapp": ("whatsapp.exe", "whatsapp.root.exe"),
    "discord": ("discord.exe",),
    "slack": ("slack.exe",),
    "skype": ("skype.exe", "ms-skype.exe"),
    "browser": ("chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe"),
}
NOMI_PROGRAMMI: dict[str, str] = {}


@testi_fissi(globals())
def _testi_nomi_programmi():
    # Testi fissi ritradotti a ogni cambio della lingua dell'interfaccia (vb/interfaccia.testi_fissi).
    NOMI_PROGRAMMI = {"": _t("Automatico (il primo programma di call aperto)"), "zoom": "Zoom", "teams": "Microsoft Teams",
                      "webex": "Webex", "whatsapp": "WhatsApp", "discord": "Discord", "slack": "Slack",
                      "skype": "Skype", "browser": _t("Browser (Google Meet e call nel browser)")}
    return {"NOMI_PROGRAMMI": NOMI_PROGRAMMI}


RICERCA_S = 2.0      # ogni quanto si cerca il programma quando non c'è
# La cattura per processo sente il programma DOPO il suo volume nel mixer di Windows? (da confermare sul PC con
# tools/prova_cattura_processo.py). Se sì, abbassando Zoom al 20 % anche la cattura scende al 20 %: si compensa
# con un guadagno, e il volume non scende mai sotto il 5 % (a zero Call Bridge Translator non sentirebbe più la call).
CATTURA_DOPO_IL_VOLUME = True
VOLUME_MINIMO = 0.05


@dataclass(frozen=True)
class Processo:
    pid: int
    genitore: int
    nome: str        # in minuscolo


_TOOLHELP = None


def _toolhelp():
    """kernel32 e la struttura di Toolhelp32, create una volta sola. Prima si ricreavano a ogni ricerca (ogni
    RICERCA_S): ctypes tiene per sempre ogni POINTER(classe nuova), quindi la memoria cresceva piano ma sempre."""
    global _TOOLHELP
    if _TOOLHELP is not None:
        return _TOOLHELP
    import ctypes
    from ctypes import wintypes

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", wintypes.LONG), ("dwFlags", wintypes.DWORD),
                    ("szExeFile", wintypes.WCHAR * 260)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    _TOOLHELP = (k32, PROCESSENTRY32W)
    return _TOOLHELP


def processi() -> list[Processo]:
    """Elenco dei processi (Toolhelp32: niente psutil, niente amministratore). Vuoto fuori da Windows."""
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes

    k32, PROCESSENTRY32W = _toolhelp()
    istantanea = k32.CreateToolhelp32Snapshot(0x00000002, 0)   # TH32CS_SNAPPROCESS
    if istantanea in (None, wintypes.HANDLE(-1).value):
        return []
    elenco = []
    try:
        voce = PROCESSENTRY32W()
        voce.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = k32.Process32FirstW(istantanea, ctypes.byref(voce))
        while ok:
            elenco.append(Processo(int(voce.th32ProcessID), int(voce.th32ParentProcessID), voce.szExeFile.lower()))
            ok = k32.Process32NextW(istantanea, ctypes.byref(voce))
    finally:
        k32.CloseHandle(istantanea)
    return elenco


def trova_programma(scelta: str = "", elenco: list[Processo] | None = None) -> Processo | None:
    """Il processo «radice» del programma della call: la cattura prende lui e tutti i suoi figli (Chrome e Teams
    suonano da un processo figlio). Per «automatico» il primo programma di PROGRAMMI_CALL che è aperto."""
    elenco = processi() if elenco is None else elenco
    per_pid = {p.pid: p for p in elenco}
    gruppi = [scelta] if scelta in PROGRAMMI_CALL else list(PROGRAMMI_CALL)
    for gruppo in gruppi:
        nomi = PROGRAMMI_CALL[gruppo]
        candidati = [p for p in elenco if p.nome in nomi]
        # Radice: il genitore non è dello stesso programma (le schede di Chrome hanno chrome.exe come genitore).
        radici = [p for p in candidati if per_pid.get(p.genitore) is None or per_pid[p.genitore].nome not in nomi]
        if radici:
            return min(radici, key=lambda p: p.pid)
    return None


# ---------------------------------------------------------------------------------------------------------------
# COM: process loopback (solo Windows)

_VT_BLOB = 65
_ATTIVAZIONE_PROCESS_LOOPBACK = 1
_INCLUDI_ALBERO = 0                        # PROCESS_LOOPBACK_MODE_INCLUDE_TARGET_PROCESS_TREE
_LOOPBACK = 0x00020000                     # AUDCLNT_STREAMFLAGS_LOOPBACK
_AUTOCONVERTI = 0x80000000 | 0x08000000    # AUTOCONVERTPCM | SRC_DEFAULT_QUALITY
_SILENZIOSO = 0x2                          # AUDCLNT_BUFFERFLAGS_SILENT


def _interfacce():
    """Definizioni COM, create una volta sola e solo su Windows."""
    global _COM
    if _COM is not None:
        return _COM
    import ctypes
    from ctypes import POINTER, c_uint32, c_uint64, c_void_p, wintypes

    import comtypes
    from comtypes import COMMETHOD, GUID, HRESULT, IUnknown

    class WAVEFORMATEX(ctypes.Structure):
        _fields_ = [("wFormatTag", wintypes.WORD), ("nChannels", wintypes.WORD), ("nSamplesPerSec", wintypes.DWORD),
                    ("nAvgBytesPerSec", wintypes.DWORD), ("nBlockAlign", wintypes.WORD),
                    ("wBitsPerSample", wintypes.WORD), ("cbSize", wintypes.WORD)]

    class IAudioCaptureClient(IUnknown):
        _iid_ = GUID("{C8ADBD64-E71E-48a0-A4DE-185C395CD317}")
        _methods_ = [
            COMMETHOD([], HRESULT, "GetBuffer", (["out"], POINTER(c_void_p), "dati"),
                      (["out"], POINTER(c_uint32), "trame"), (["out"], POINTER(wintypes.DWORD), "segnali"),
                      (["out"], POINTER(c_uint64), "posizione"), (["out"], POINTER(c_uint64), "qpc")),
            COMMETHOD([], HRESULT, "ReleaseBuffer", (["in"], c_uint32, "trame")),
            COMMETHOD([], HRESULT, "GetNextPacketSize", (["out"], POINTER(c_uint32), "trame")),
        ]

    class IAudioClient(IUnknown):
        _iid_ = GUID("{1CB9AD4C-DBFA-4c32-B178-C2F568A703B2}")
        _methods_ = [
            COMMETHOD([], HRESULT, "Initialize", (["in"], ctypes.c_int, "modo"), (["in"], wintypes.DWORD, "segnali"),
                      (["in"], ctypes.c_longlong, "durata"), (["in"], ctypes.c_longlong, "periodo"),
                      (["in"], POINTER(WAVEFORMATEX), "formato"), (["in"], c_void_p, "sessione")),
            COMMETHOD([], HRESULT, "GetBufferSize", (["out"], POINTER(c_uint32), "trame")),
            COMMETHOD([], HRESULT, "GetStreamLatency", (["out"], POINTER(ctypes.c_longlong), "latenza")),
            COMMETHOD([], HRESULT, "GetCurrentPadding", (["out"], POINTER(c_uint32), "trame")),
            COMMETHOD([], HRESULT, "IsFormatSupported", (["in"], ctypes.c_int, "modo"), (["in"], c_void_p, "formato"),
                      (["out"], POINTER(c_void_p), "vicino")),
            COMMETHOD([], HRESULT, "GetMixFormat", (["out"], POINTER(c_void_p), "formato")),
            COMMETHOD([], HRESULT, "GetDevicePeriod", (["out"], POINTER(ctypes.c_longlong), "predefinito"),
                      (["out"], POINTER(ctypes.c_longlong), "minimo")),
            COMMETHOD([], HRESULT, "Start"),
            COMMETHOD([], HRESULT, "Stop"),
            COMMETHOD([], HRESULT, "Reset"),
            COMMETHOD([], HRESULT, "SetEventHandle", (["in"], wintypes.HANDLE, "evento")),
            COMMETHOD([], HRESULT, "GetService", (["in"], POINTER(GUID), "iid"), (["out"], POINTER(c_void_p), "servizio")),
        ]

    class IActivateAudioInterfaceAsyncOperation(IUnknown):
        _iid_ = GUID("{72A22D78-CDE4-431D-B8CC-843A71199B6D}")
        _methods_ = [
            COMMETHOD([], HRESULT, "GetActivateResult", (["out"], POINTER(ctypes.c_long), "esito"),
                      (["out"], POINTER(POINTER(IUnknown)), "interfaccia")),
        ]

    class IActivateAudioInterfaceCompletionHandler(IUnknown):
        _iid_ = GUID("{41D949AB-9862-444A-80F6-C261334DA5EB}")
        _methods_ = [
            COMMETHOD([], HRESULT, "ActivateCompleted",
                      (["in"], POINTER(IActivateAudioInterfaceAsyncOperation), "operazione")),
        ]

    class IAgileObject(IUnknown):   # la callback arriva da un altro thread: Windows vuole un oggetto «agile»
        _iid_ = GUID("{94ea2b94-e9cc-49e0-c0ff-ee64ca8f5b90}")
        _methods_ = []

    class Completata(comtypes.COMObject):
        _com_interfaces_ = [IActivateAudioInterfaceCompletionHandler, IAgileObject]

        def __init__(self):
            super().__init__()
            self.fatto = threading.Event()
            self.esito: int | None = None
            self.client = None

        def ActivateCompleted(self, operazione):   # noqa: N802 - nome dell'interfaccia COM
            try:
                esito, interfaccia = operazione.GetActivateResult()
                self.esito = esito
                if esito == 0 and interfaccia:
                    self.client = interfaccia.QueryInterface(IAudioClient)
            except Exception as e:  # noqa: BLE001
                self.esito = getattr(e, "hresult", -1)
            finally:
                self.fatto.set()
            return 0

    class _Parametri(ctypes.Structure):    # AUDIOCLIENT_ACTIVATION_PARAMS
        _fields_ = [("tipo", wintypes.DWORD), ("pid", wintypes.DWORD), ("modo", wintypes.DWORD)]

    class _Blob(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.ULONG), ("dati", c_void_p)]

    class PROPVARIANT(ctypes.Structure):
        _fields_ = [("vt", wintypes.USHORT), ("r1", wintypes.USHORT), ("r2", wintypes.USHORT),
                    ("r3", wintypes.USHORT), ("blob", _Blob)]

    mmdev = ctypes.WinDLL("Mmdevapi")
    attiva = mmdev.ActivateAudioInterfaceAsync
    attiva.restype = HRESULT
    attiva.argtypes = [wintypes.LPCWSTR, POINTER(GUID), POINTER(PROPVARIANT),
                       POINTER(IActivateAudioInterfaceCompletionHandler),
                       POINTER(POINTER(IActivateAudioInterfaceAsyncOperation))]
    _COM = {"WAVEFORMATEX": WAVEFORMATEX, "IAudioClient": IAudioClient, "IAudioCaptureClient": IAudioCaptureClient,
            "Completata": Completata, "Parametri": _Parametri, "PROPVARIANT": PROPVARIANT,
            "Operazione": IActivateAudioInterfaceAsyncOperation,
            "Gestore": IActivateAudioInterfaceCompletionHandler, "attiva": attiva}
    return _COM


_COM = None


class _ClientWindows:
    """Un flusso di cattura del processo `pid` (e figli), float32 stereo a `freq`."""

    def __init__(self, pid: int, freq: int, canali: int = 2, attesa_s: float = 5.0):
        import ctypes
        c = _interfacce()
        parametri = c["Parametri"](_ATTIVAZIONE_PROCESS_LOOPBACK, int(pid), _INCLUDI_ALBERO)
        variante = c["PROPVARIANT"]()
        variante.vt = _VT_BLOB
        variante.blob.cbSize = ctypes.sizeof(parametri)
        variante.blob.dati = ctypes.cast(ctypes.pointer(parametri), ctypes.c_void_p)
        gestore = c["Completata"]()
        operazione = ctypes.POINTER(c["Operazione"])()
        iid = c["IAudioClient"]._iid_
        c["attiva"]("VAD\\Process_Loopback", ctypes.byref(iid), ctypes.byref(variante),
                    gestore.QueryInterface(c["Gestore"]), ctypes.byref(operazione))
        if not gestore.fatto.wait(attesa_s):
            raise OSError(_t("Windows non ha risposto all'attivazione della cattura per processo"))
        if gestore.esito != 0 or gestore.client is None:
            raise OSError(_t('cattura per processo non disponibile (HRESULT {esito:#x})', esito=gestore.esito)
                          if isinstance(gestore.esito, int) else _t("cattura per processo non disponibile"))
        self._client = gestore.client
        formato = c["WAVEFORMATEX"](3, canali, freq, freq * canali * 4, canali * 4, 32, 0)   # IEEE float
        self._client.Initialize(0, _LOOPBACK | _AUTOCONVERTI, 2_000_000, 0, ctypes.byref(formato), None)
        servizio = self._client.GetService(ctypes.byref(c["IAudioCaptureClient"]._iid_))
        self._cattura = ctypes.cast(servizio, ctypes.POINTER(c["IAudioCaptureClient"]))
        self.canali = canali
        self._client.Start()

    def leggi(self) -> list[np.ndarray]:
        import ctypes
        pacchetti = []
        while self._cattura.GetNextPacketSize():
            dati, trame, segnali, _, _ = self._cattura.GetBuffer()
            if segnali & _SILENZIOSO or not dati:
                pacchetti.append(np.zeros((trame, self.canali), np.float32))
            else:
                grezzo = (ctypes.c_float * (trame * self.canali)).from_address(dati)
                pacchetti.append(np.frombuffer(grezzo, np.float32).reshape(trame, self.canali).copy())
            self._cattura.ReleaseBuffer(trame)
        return pacchetti

    def chiudi(self) -> None:
        try:
            self._client.Stop()
        except Exception:  # noqa: BLE001
            pass


def supportata() -> bool:
    """Windows sa catturare l'audio di un solo processo? Si prova sul processo di Call Bridge Translator stesso."""
    if sys.platform != "win32":
        return False
    try:
        import comtypes
        try:
            comtypes.CoInitialize()
        except OSError:
            pass   # COM già inizializzato in questo thread con un altro modello: va bene lo stesso
        _ClientWindows(os.getpid(), 48000).chiudi()
        return True
    except Exception as e:  # noqa: BLE001
        log.info("cattura per processo non disponibile su questo Windows: %s", e)
        return False


# ---------------------------------------------------------------------------------------------------------------

# Quanto si aspetta un pacchetto in ritardo prima di dare silenzio (Windows ne manda uno ogni 10 ms circa).
MARGINE_PACCHETTI_S = 0.03
# Dopo un blocco lungo (programma che si riaggancia, PC lento) non si recupera più di così in silenzio di fila.
MAX_INDIETRO_S = 0.2


class _Lettore:
    """Il `recorder` di SorgenteProgramma. `record(n)` torna sempre n trame, al ritmo del tempo reale: se il
    programma non c'è o tace (Windows non manda pacchetti) dà silenzio, così il resto della catena non si ferma."""

    def __init__(self, sorgente: "SorgenteProgramma", freq: int):
        self.s, self.freq = sorgente, freq
        self._coda: deque[np.ndarray] = deque()
        self._in_coda = 0
        self._client = None
        self._pid: int | None = None
        self._prossima_ricerca = 0.0
        self._orologio: float | None = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self._stacca()

    def _stacca(self) -> None:
        if self._client is not None:
            self._client.chiudi()
            if self.s.on_staccato:
                try:
                    self.s.on_staccato()
                except Exception:  # noqa: BLE001
                    log.exception("cattura per programma: ripristino dopo lo stacco")
        self._client, self._pid = None, None

    def _aggancia(self, adesso: float) -> None:
        if adesso < self._prossima_ricerca:
            return
        self._prossima_ricerca = adesso + RICERCA_S
        processo = self.s.trova(self.s.scelta)
        if processo is None:
            if self._pid is not None:
                log.info("cattura per programma: %s chiuso, lo aspetto", self.s.descrizione)
                self._stacca()
            return
        if processo.pid == self._pid:
            if self.s.on_ancora:       # sessioni audio nuove (per esempio si entra in riunione dopo): di nuovo
                try:
                    self.s.on_ancora(processo)
                except Exception:  # noqa: BLE001
                    log.exception("cattura per programma: aggiornamento")
            return
        self._stacca()
        try:
            self._client = self.s.apri(processo.pid, self.freq)
            self._pid = processo.pid
            self.s.agganciato = processo
            log.info("cattura per programma: agganciato %s (pid %d)", processo.nome, processo.pid)
            if self.s.on_agganciato:
                self.s.on_agganciato(processo)
        except Exception as e:  # noqa: BLE001
            log.warning("cattura per programma: %s non agganciabile: %s", processo.nome, e)
            self.s.errori += 1

    def record(self, numframes: int) -> np.ndarray:
        # Orologio del flusso: l'istante (tempo reale) a cui corrisponde la fine dell'audio già consegnato. Quando
        # il programma tace Windows non manda pacchetti: il silenzio va dato AL RITMO DEL TEMPO REALE. Prova 1.11.95:
        # prima ogni blocco da 50 ms di silenzio arrivava dopo 150 ms, il silenzio scorreva a un terzo della velocità
        # e il VAD riconosceva la fine della frase con circa 1,3 s di ritardo rispetto al cavo.
        dovuto = numframes / self.freq
        adesso = time.monotonic()
        if self._orologio is None or self._orologio < adesso - MAX_INDIETRO_S:
            self._orologio = adesso if self._orologio is None else adesso - MAX_INDIETRO_S
        scadenza = self._orologio + dovuto + MARGINE_PACCHETTI_S
        while self._in_coda < numframes:
            adesso = time.monotonic()
            if self._client is None or adesso >= self._prossima_ricerca:
                self._aggancia(adesso)
            if self._client is not None:
                try:
                    for p in self._client.leggi():
                        self._coda.append(p)
                        self._in_coda += len(p)
                except Exception as e:  # noqa: BLE001 - processo chiuso a metà, dispositivo cambiato…
                    log.warning("cattura per programma interrotta: %s", e)
                    self._stacca()
            if self._in_coda >= numframes:
                break
            if adesso >= scadenza:
                manca = numframes - self._in_coda
                self._coda.append(np.zeros((manca, self.s.canali), np.float32))
                self._in_coda += manca
                break
            time.sleep(0.005)
        self._orologio += dovuto
        blocco = self._prendi(numframes)
        return blocco * self.s.guadagno if self.s.guadagno != 1.0 else blocco

    def _prendi(self, n: int) -> np.ndarray:
        pezzi, presi = [], 0
        while presi < n:
            p = self._coda[0]
            serve = n - presi
            if len(p) <= serve:
                pezzi.append(self._coda.popleft())
                presi += len(p)
            else:
                pezzi.append(p[:serve])
                self._coda[0] = p[serve:]
                presi += serve
        self._in_coda -= n
        return np.concatenate(pezzi)


class SorgenteProgramma:
    """Al posto di un microfono di soundcard: l'audio del programma della call. `scelta` = chiave di
    PROGRAMMI_CALL o "" per automatico."""

    canali = 2

    def __init__(self, scelta: str = "", trova: Callable[[str], Processo | None] = trova_programma,
                 apri: Callable[[int, int], object] | None = None):
        self.scelta = scelta if scelta in PROGRAMMI_CALL else ""
        self.trova = trova
        self.apri = apri or (lambda pid, freq: _ClientWindows(pid, freq, self.canali))
        self.agganciato: Processo | None = None
        self.on_agganciato: Callable[[Processo], None] | None = None
        self.on_staccato: Callable[[], None] | None = None     # gira nel thread di cattura, come on_agganciato
        self.on_ancora: Callable[[Processo], None] | None = None   # ogni RICERCA_S finché resta agganciato
        self.errori = 0
        self.guadagno = 1.0

    @property
    def descrizione(self) -> str:
        return NOMI_PROGRAMMI.get(self.scelta, self.scelta)

    @property
    def name(self) -> str:
        return f"programma della call: {self.descrizione}"

    def recorder(self, samplerate: int, blocksize: int | None = None) -> _Lettore:
        return _Lettore(self, samplerate)


class VolumeProgramma:
    """Volume del solo programma della call nel mixer di Windows (ISimpleAudioVolume delle sue sessioni).
    In modalità interprete con la cattura per programma, l'originale lo suona Zoom stesso: lo si abbassa qui, come
    prima faceva il cursore «voce originale» sul cavo. `rimetti()` lo riporta com'era.

    Windows ricorda il volume per programma: se Call Bridge Translator si chiudesse male, Zoom resterebbe basso. Per questo il
    volume di prima si scrive in un file appena lo si cambia e si cancella quando lo si rimette; alla volta dopo
    si riparte da quel valore (e non da quello già abbassato)."""

    def __init__(self, ricordo=None, sessioni=None):
        # Per sessione audio (identificatore di istanza, stabile finché la sessione vive): l'oggetto COM più recente
        # e il volume di prima. Prova 1.11.95: la chiave era id() dell'oggetto, nuovo a ogni enumerazione (ogni 2 s):
        # l'elenco cresceva e alla fine si rimetteva il volume già abbassato.
        self._toccati: dict[str, tuple[object, float]] = {}
        self._ricordo = ricordo
        self._sessioni = sessioni or _sessioni_audio

    def _file(self):
        if self._ricordo is not None:
            return self._ricordo
        from pathlib import Path

        from .migrazione_nome import cartella
        return cartella("LOCALAPPDATA", Path.home() / ".local" / "share") / "volume_programma_call.json"

    def _leggi_ricordo(self) -> dict[str, float]:
        import json
        try:
            dati = json.loads(self._file().read_text(encoding="utf-8"))
            return {str(k): float(v) for k, v in dati.items() if 0.0 <= float(v) <= 1.0}
        except (OSError, ValueError, TypeError, AttributeError):
            return {}

    def _scrivi_ricordo(self, dati: dict[str, float]) -> None:
        import json
        try:
            f = self._file()
            if dati:
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(json.dumps(dati), encoding="utf-8")
            else:
                f.unlink(missing_ok=True)
        except OSError as e:
            log.warning("volume del programma: ricordo non scritto: %s", e)

    def imposta(self, pid_radice: int, livello: float, elenco: list[Processo] | None = None) -> int:
        """Abbassa le sessioni audio del processo e dei suoi figli. Torna quante ne ha toccate.
        Il volume «di prima» di ogni sessione si legge una volta sola: dal ricordo su file se c'è (Call Bridge Translator si
        era chiuso male lasciandolo basso), se no dal mixer prima di toccarlo."""
        elenco = processi() if elenco is None else elenco
        famiglia = _famiglia(pid_radice, elenco)
        ricordo = self._leggi_ricordo()
        cambiato = False
        toccate = 0
        try:
            for pid, identificatore, istanza, volume in self._sessioni():
                if pid not in famiglia:
                    continue
                if istanza in self._toccati:
                    prima = self._toccati[istanza][1]
                else:
                    prima = ricordo.get(identificatore, float(volume.GetMasterVolume()))
                    if identificatore not in ricordo:
                        ricordo[identificatore] = prima
                        cambiato = True
                self._toccati[istanza] = (volume, prima)     # l'oggetto più recente sostituisce il vecchio
                volume.SetMasterVolume(float(min(max(livello, 0.0), 1.0)), None)
                toccate += 1
        except Exception as e:  # noqa: BLE001 - solo comodità: se non riesce, l'originale resta al suo volume
            log.warning("volume del programma della call non impostato: %s", e)
        if cambiato:
            self._scrivi_ricordo(ricordo)
        return toccate

    def rimetti(self) -> None:
        rimessi = 0
        for volume, prima in self._toccati.values():
            try:
                volume.SetMasterVolume(prima, None)
                rimessi += 1
            except Exception:  # noqa: BLE001 - sessione già chiusa: la ripresa dal ricordo copre il resto
                pass
        if self._toccati:
            log.info("volume del programma della call rimesso com'era (%d sessioni)", rimessi)
            self._scrivi_ricordo({})
        self._toccati.clear()

    def ripristina_dal_ricordo(self) -> int:
        """All'avvio, se un ricordo è rimasto (Call Bridge Translator chiuso male o spento il PC con la call abbassata): rimette
        i volumi di prima alle sessioni che ci sono adesso e cancella il ricordo."""
        ricordo = self._leggi_ricordo()
        if not ricordo:
            return 0
        rimessi = 0
        try:
            for _, identificatore, _, volume in self._sessioni():
                if identificatore in ricordo:
                    volume.SetMasterVolume(ricordo[identificatore], None)
                    rimessi += 1
        except Exception as e:  # noqa: BLE001
            log.warning("volume del programma della call: ripristino dal ricordo non riuscito: %s", e)
            return rimessi
        log.info("volume del programma della call rimesso dal ricordo (%d sessioni)", rimessi)
        self._scrivi_ricordo({})
        return rimessi


def _famiglia(radice: int, elenco: list[Processo]) -> set[int]:
    figli: dict[int, list[int]] = {}
    for p in elenco:
        figli.setdefault(p.genitore, []).append(p.pid)
    visti, da_vedere = set(), [radice]
    while da_vedere:
        pid = da_vedere.pop()
        if pid in visti:
            continue
        visti.add(pid)
        da_vedere.extend(figli.get(pid, []))
    return visti


def _testo_com(puntatore) -> str:
    """Una stringa LPWSTR allocata da COM: la si copia e la si libera."""
    import ctypes
    if not puntatore:
        return ""
    try:
        return ctypes.wstring_at(puntatore)
    finally:
        ctypes.windll.ole32.CoTaskMemFree(ctypes.c_void_p(puntatore))


_SESSIONI = None


def _interfacce_sessioni() -> dict:
    """Le interfacce COM del mixer, definite una volta sola. Prima si definivano a ogni chiamata di
    _sessioni_audio, cioè ogni RICERCA_S in modalità programma: ogni classe COM nuova resta in memoria per sempre
    (comtypes e ctypes la tengono in cache), e la memoria del processo cresceva di continuo."""
    global _SESSIONI
    if _SESSIONI is not None:
        return _SESSIONI

    import ctypes
    from ctypes import POINTER, c_float, c_int, c_void_p, wintypes

    from comtypes import COMMETHOD, GUID, HRESULT, IUnknown

    class ISimpleAudioVolume(IUnknown):
        _iid_ = GUID("{87CE5498-68D6-44E5-9215-6DA47EF883D8}")
        _methods_ = [
            COMMETHOD([], HRESULT, "SetMasterVolume", (["in"], c_float, "livello"), (["in"], c_void_p, "contesto")),
            COMMETHOD([], HRESULT, "GetMasterVolume", (["out"], POINTER(c_float), "livello")),
            COMMETHOD([], HRESULT, "SetMute", (["in"], wintypes.BOOL, "muto"), (["in"], c_void_p, "contesto")),
            COMMETHOD([], HRESULT, "GetMute", (["out"], POINTER(wintypes.BOOL), "muto")),
        ]

    class IAudioSessionControl2(IUnknown):
        _iid_ = GUID("{bfb7ff88-7239-4fc9-8fa2-07c950be9c6d}")
        _methods_ = [COMMETHOD([], HRESULT, f"_m{i}") for i in range(9)] + [   # IAudioSessionControl: 9 metodi
            COMMETHOD([], HRESULT, "GetSessionIdentifier", (["out"], POINTER(c_void_p), "id")),
            COMMETHOD([], HRESULT, "GetSessionInstanceIdentifier", (["out"], POINTER(c_void_p), "id")),
            COMMETHOD([], HRESULT, "GetProcessId", (["out"], POINTER(wintypes.DWORD), "pid")),
        ]

    class IAudioSessionEnumerator(IUnknown):
        _iid_ = GUID("{E2F5BB11-0570-40CA-ACDD-3AA01277DEE8}")
        _methods_ = [
            COMMETHOD([], HRESULT, "GetCount", (["out"], POINTER(c_int), "quante")),
            COMMETHOD([], HRESULT, "GetSession", (["in"], c_int, "i"), (["out"], POINTER(POINTER(IUnknown)), "s")),
        ]

    class IAudioSessionManager2(IUnknown):
        _iid_ = GUID("{77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F}")
        _methods_ = [
            COMMETHOD([], HRESULT, "GetAudioSessionControl", (["in"], c_void_p, "g"), (["in"], wintypes.DWORD, "f"),
                      (["out"], POINTER(c_void_p), "s")),
            COMMETHOD([], HRESULT, "GetSimpleAudioVolume", (["in"], c_void_p, "g"), (["in"], wintypes.DWORD, "f"),
                      (["out"], POINTER(c_void_p), "v")),
            COMMETHOD([], HRESULT, "GetSessionEnumerator", (["out"], POINTER(POINTER(IAudioSessionEnumerator)), "e")),
        ]

    class IMMDevice(IUnknown):
        _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
        _methods_ = [
            COMMETHOD([], HRESULT, "Activate", (["in"], POINTER(GUID), "iid"), (["in"], wintypes.DWORD, "ctx"),
                      (["in"], c_void_p, "par"), (["out"], POINTER(POINTER(IUnknown)), "obj")),
        ]

    class IMMDeviceCollection(IUnknown):
        _iid_ = GUID("{0BD7A1BE-7A1A-44DB-8397-CC5392387B5E}")
        _methods_ = [
            COMMETHOD([], HRESULT, "GetCount", (["out"], POINTER(ctypes.c_uint), "quanti")),
            COMMETHOD([], HRESULT, "Item", (["in"], ctypes.c_uint, "i"), (["out"], POINTER(POINTER(IMMDevice)), "d")),
        ]

    class IMMDeviceEnumerator(IUnknown):
        _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
        _methods_ = [
            COMMETHOD([], HRESULT, "EnumAudioEndpoints", (["in"], c_int, "flusso"), (["in"], wintypes.DWORD, "stato"),
                      (["out"], POINTER(POINTER(IMMDeviceCollection)), "c")),
        ]

    _SESSIONI = {"ISimpleAudioVolume": ISimpleAudioVolume, "IAudioSessionControl2": IAudioSessionControl2,
                 "IAudioSessionManager2": IAudioSessionManager2, "IMMDeviceEnumerator": IMMDeviceEnumerator}
    return _SESSIONI


def _sessioni_audio():
    """(pid, identificatore, istanza, ISimpleAudioVolume) di ogni sessione audio sulle uscite attive.
    L'identificatore resta uguale per lo stesso programma anche dopo un riavvio (serve al ricordo su file);
    l'istanza distingue le sessioni aperte adesso."""
    import ctypes

    import comtypes
    from comtypes import CLSCTX_ALL, GUID

    c = _interfacce_sessioni()
    ISimpleAudioVolume, IAudioSessionControl2 = c["ISimpleAudioVolume"], c["IAudioSessionControl2"]
    IAudioSessionManager2, IMMDeviceEnumerator = c["IAudioSessionManager2"], c["IMMDeviceEnumerator"]
    enumeratore = comtypes.CoCreateInstance(GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}"), IMMDeviceEnumerator,
                                            CLSCTX_ALL)
    uscite = enumeratore.EnumAudioEndpoints(0, 0x1)   # eRender, DEVICE_STATE_ACTIVE
    for i in range(uscite.GetCount()):
        dispositivo = uscite.Item(i)
        gestore = dispositivo.Activate(ctypes.byref(IAudioSessionManager2._iid_), CLSCTX_ALL, None)
        gestore = gestore.QueryInterface(IAudioSessionManager2)
        sessioni = gestore.GetSessionEnumerator()
        for j in range(sessioni.GetCount()):
            s = sessioni.GetSession(j)
            try:
                controllo = s.QueryInterface(IAudioSessionControl2)
                pid = int(controllo.GetProcessId())
                identificatore = _testo_com(controllo.GetSessionIdentifier())
                istanza = _testo_com(controllo.GetSessionInstanceIdentifier())
                yield pid, identificatore, istanza, s.QueryInterface(ISimpleAudioVolume)
            except Exception:  # noqa: BLE001 - sessione di sistema o già chiusa
                continue
