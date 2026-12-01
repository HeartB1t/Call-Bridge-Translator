"""Ponte tra il motore (thread di lavoro) e l'interfaccia (thread della GUI).

Il motore chiama i metodi qui sotto da qualunque thread: ognuno si limita a emettere un segnale Qt, e la
consegna in coda di Qt fa girare gli slot dell'interfaccia sul thread della GUI. Il motore non tocca mai un widget.

Nel verso opposto l'interfaccia emette `conferma_frase` e `parla`. Gli slot che il motore collega a questi
due segnali girano sul thread della GUI: devono tornare subito (di norma mettono in coda e basta).

Il ponte va creato sul thread della GUI, prima di avviare i thread del motore.
"""
from __future__ import annotations

from PySide6.QtCore import QObject, Signal

CANALI = ("loro", "mio")
FASI = ("pronto", "ascolto_loro", "registrazione", "riconoscimento", "traduzione", "sintesi", "riproduzione",
        "errore", "spento")


class PonteEventi(QObject):
    segnale_livello_audio = Signal(str, float)
    segnale_stato = Signal(str)
    segnale_sottotitolo_loro = Signal(str, str, bool)
    segnale_frase_mia = Signal(str, str)
    segnale_avviso_cifre = Signal(int, str, str)
    segnale_avviso = Signal(str)
    segnale_latenza = Signal(object)
    segnale_errore = Signal(str)

    conferma_frase = Signal(int, bool)
    parla = Signal(bool)

    def livello_audio(self, canale: str, rms: float) -> None:
        """Livello RMS 0..1 di un canale: "loro" (audio della chiamata) o "mio" (il mio microfono)."""
        rms = float(rms)
        # NaN (buffer vuoto, divisione per zero) non deve arrivare al disegno: vale come silenzio.
        self.segnale_livello_audio.emit(canale, min(1.0, max(0.0, rms)) if rms == rms else 0.0)

    def stato(self, fase: str) -> None:
        """Fase corrente del motore: una di FASI."""
        self.segnale_stato.emit(fase)

    def sottotitolo_loro(self, traduzione: str, originale: str, definitivo: bool) -> None:
        """Quello che dicono loro, tradotto nella mia lingua. definitivo=False: testo parziale, verrà sostituito."""
        self.segnale_sottotitolo_loro.emit(traduzione, originale, bool(definitivo))

    def frase_mia(self, traduzione: str, originale: str) -> None:
        """Una frase mia, già tradotta nella loro lingua, che sta per essere pronunciata nella chiamata."""
        self.segnale_frase_mia.emit(traduzione, originale)

    def avviso_cifre(self, id_frase: int, frase: str, dettaglio: str) -> None:
        """Frase tradotta TRATTENUTA: numeri o date diversi dall'originale. Resta ferma fino a conferma_frase."""
        self.segnale_avviso_cifre.emit(int(id_frase), frase, dettaglio)

    def avviso(self, testo: str) -> None:
        """Avviso non bloccante, una riga."""
        self.segnale_avviso.emit(testo)

    def latenza(self, ms: dict) -> None:
        """Tempi in millisecondi, per esempio {"riconoscimento": 420, "prima_frase": 1100, "primo_audio": 1800}."""
        # Copia: il motore può riusare il suo dizionario mentre l'evento è ancora in coda.
        self.segnale_latenza.emit(dict(ms))

    def errore(self, testo: str) -> None:
        self.segnale_errore.emit(testo)
