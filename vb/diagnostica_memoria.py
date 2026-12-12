"""Una riga nel registro ogni qualche minuto con la memoria del processo, per vedere da fuori se cresce.

Prova 1.11.95: la memoria privata saliva di circa 20 MB al minuto anche col cavo. Per capire se la crescita è
Python (oggetti che si accumulano) o nativa (Whisper/CUDA, Qt), la riga dice anche quanti oggetti Python ci sono e
quali tipi sono cresciuti di più dall'ultima volta. Nel registro non va mai il contenuto delle frasi: solo numeri e
nomi di tipi."""

from __future__ import annotations

import gc
import logging
import os
import sys
import threading
from collections import Counter

log = logging.getLogger("voicebridge.memoria")

INTERVALLO_S = 300.0
# Con questa variabile d'ambiente a 1 la riga dice anche QUALI righe di codice hanno allocato di più dall'ultima
# misura (tracemalloc: vede anche gli array numpy, che gc.get_objects non conta). Rallenta un po': solo per le prove.
VARIABILE_DETTAGLIO = "CALLBRIDGE_MEMORIA_DETTAGLIO"

_CONTATORI = None


def _contatori():
    """Struttura e funzioni di Windows, preparate una volta sola (ogni classe ctypes nuova resta in memoria)."""
    global _CONTATORI
    if _CONTATORI is None:
        import ctypes
        from ctypes import wintypes

        class Contatori(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                        ("PeakPagefileUsage", ctypes.c_size_t), ("PrivateUsage", ctypes.c_size_t)]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        # Prova 1.11.97: senza argtypes lo pseudo-handle -1 (restituito come intero a 64 bit) non passava e la
        # riga diceva sempre 0 MB. K32GetProcessMemoryInfo è in kernel32 da Windows 7.
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.GetCurrentProcess.argtypes = []
        leggi = kernel32.K32GetProcessMemoryInfo
        leggi.argtypes = [wintypes.HANDLE, ctypes.POINTER(Contatori), wintypes.DWORD]
        leggi.restype = wintypes.BOOL
        _CONTATORI = (Contatori, kernel32, leggi)
    return _CONTATORI


def memoria_processo() -> tuple[float, float]:
    """(working set, memoria privata) in MB; (0, 0) se non si sa leggere."""
    if sys.platform == "win32":
        try:
            import ctypes

            Contatori, kernel32, leggi = _contatori()
            c = Contatori()
            c.cb = ctypes.sizeof(c)
            if leggi(kernel32.GetCurrentProcess(), ctypes.byref(c), c.cb):
                return c.WorkingSetSize / 2**20, c.PrivateUsage / 2**20
            log.debug("K32GetProcessMemoryInfo non riuscita: errore %d", ctypes.get_last_error())
        except Exception:  # noqa: BLE001
            log.debug("memoria del processo non leggibile", exc_info=True)
        return 0.0, 0.0
    try:
        import os
        with open("/proc/self/statm") as f:
            _, residente, condivisa, *_ = (int(x) for x in f.read().split())
        pagina = os.sysconf("SC_PAGE_SIZE")
        return residente * pagina / 2**20, (residente - condivisa) * pagina / 2**20
    except (OSError, ValueError):
        return 0.0, 0.0


class Sorveglianza:
    def __init__(self, intervallo: float = INTERVALLO_S):
        self.intervallo = intervallo
        self._ferma = threading.Event()
        self._tipi_prima: Counter | None = None
        self._inizio: tuple[float, float] | None = None
        self._istantanea = None
        self._base_segnata = False
        self.dettaglio = os.environ.get(VARIABILE_DETTAGLIO) == "1"
        if self.dettaglio:
            import tracemalloc
            if not tracemalloc.is_tracing():
                tracemalloc.start(1)

    def segna_base(self) -> None:
        """Da adesso conta il «dall'avvio»: si chiama quando Whisper è caricato, così i GB del modello (che entrano
        una volta sola) non sembrano una crescita. Vale solo la prima volta (i riavvii della catena non la spostano)."""
        if self._base_segnata:
            return
        self._base_segnata = True
        try:
            self._inizio = memoria_processo()
            log.info("memoria: base dopo il caricamento, privata %.0f MB", self._inizio[1])
        except Exception:  # noqa: BLE001
            pass

    def _righe_cresciute(self) -> str:
        """Le tre righe di codice che hanno allocato di più dall'ultima misura (solo con il dettaglio acceso)."""
        import tracemalloc
        adesso = tracemalloc.take_snapshot().filter_traces([tracemalloc.Filter(False, tracemalloc.__file__)])
        prima, self._istantanea = self._istantanea, adesso
        totale = sum(t.size for t in adesso.traces) / 2**20
        testo = f"; python tracciato {totale:.0f} MB"
        if prima is not None:
            diff = [d for d in adesso.compare_to(prima, "lineno") if d.size_diff > 0][:3]
            if diff:
                testo += ", cresciuto in: " + ", ".join(
                    f"{os.path.basename(d.traceback[0].filename)}:{d.traceback[0].lineno} {d.size_diff / 2**20:+.1f} MB"
                    for d in diff)
        return testo

    def misura(self) -> str:
        ws, privata = memoria_processo()
        if self._inizio is None:
            self._inizio = (ws, privata)
        tipi = Counter(type(o).__name__ for o in gc.get_objects())
        cresciuti = ""
        if self._tipi_prima is not None:
            diff = (tipi - self._tipi_prima).most_common(4)
            cresciuti = ", ".join(f"{nome} +{n}" for nome, n in diff) or "nessuno"
        self._tipi_prima = tipi
        if ws or privata:
            riga = (f"memoria: working set {ws:.0f} MB, privata {privata:.0f} MB "
                    f"(dall'avvio {privata - self._inizio[1]:+.0f} MB), oggetti Python {sum(tipi.values())}")
        else:
            riga = f"memoria: non leggibile da Windows, oggetti Python {sum(tipi.values())}"
        if cresciuti:
            riga += f", cresciuti: {cresciuti}"
        if self.dettaglio:
            riga += self._righe_cresciute()
        return riga

    def _gira(self) -> None:
        while not self._ferma.wait(self.intervallo):
            try:
                log.info(self.misura())
            except Exception:  # noqa: BLE001 - è solo diagnostica
                log.debug("misura della memoria non riuscita", exc_info=True)

    def avvia(self) -> "Sorveglianza":
        try:
            log.info(self.misura())
        except Exception:  # noqa: BLE001
            pass
        threading.Thread(target=self._gira, daemon=True, name="diagnostica-memoria").start()
        global _ATTIVA
        _ATTIVA = self
        return self

    def ferma(self) -> None:
        self._ferma.set()


_ATTIVA: Sorveglianza | None = None


def segna_base() -> None:
    """Base del «dall'avvio» dopo il primo caricamento dei modelli (vedi Sorveglianza.segna_base)."""
    if _ATTIVA is not None:
        _ATTIVA.segna_base()
