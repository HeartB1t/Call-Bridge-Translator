"""Una riga nel registro ogni qualche minuto con la memoria del processo, per vedere da fuori se cresce.

Prova 1.11.95: la memoria privata saliva di circa 20 MB al minuto anche col cavo. Per capire se la crescita è
Python (oggetti che si accumulano) o nativa (Whisper/CUDA, Qt), la riga dice anche quanti oggetti Python ci sono e
quali tipi sono cresciuti di più dall'ultima volta. Nel registro non va mai il contenuto delle frasi: solo numeri e
nomi di tipi."""

from __future__ import annotations

import gc
import logging
import sys
import threading
from collections import Counter

log = logging.getLogger("voicebridge.memoria")

INTERVALLO_S = 300.0


def memoria_processo() -> tuple[float, float]:
    """(working set, memoria privata) in MB; (0, 0) se non si sa leggere."""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            class Contatori(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                            ("PeakPagefileUsage", ctypes.c_size_t), ("PrivateUsage", ctypes.c_size_t)]

            c = Contatori()
            c.cb = ctypes.sizeof(c)
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            # Prova 1.11.97: senza argtypes lo pseudo-handle -1 (restituito come intero a 64 bit) non passava e la
            # riga diceva sempre 0 MB. K32GetProcessMemoryInfo è in kernel32 da Windows 7.
            kernel32.GetCurrentProcess.restype = wintypes.HANDLE
            kernel32.GetCurrentProcess.argtypes = []
            leggi = kernel32.K32GetProcessMemoryInfo
            leggi.argtypes = [wintypes.HANDLE, ctypes.POINTER(Contatori), wintypes.DWORD]
            leggi.restype = wintypes.BOOL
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
        return self

    def ferma(self) -> None:
        self._ferma.set()
