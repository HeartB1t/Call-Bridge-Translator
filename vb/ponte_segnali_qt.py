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
    segnale_avviso_importante = Signal(str)
    segnale_latenza = Signal(object)
    segnale_errore = Signal(str)
    segnale_allarme = Signal(str)
    segnale_blocco = Signal(str, str)
    segnale_chiudi_allarme = Signal()
    segnale_avviso_fisso = Signal(str, bool)

    conferma_frase = Signal(int, bool)
    parla = Signal(bool)

    def _emetti(self, segnale: str, *argomenti) -> None:
        # I thread audio possono chiamare ancora per un attimo mentre l'app si chiude: col ponte già distrutto da Qt
        # l'emit solleva "Signal source has been deleted". In chiusura non c'è più nessuno a cui dirlo: si ignora.
        try:
            getattr(self, segnale).emit(*argomenti)
        except RuntimeError:
            pass

    def livello_audio(self, canale: str, rms: float) -> None:
        """Livello RMS 0..1 di un canale: "loro" (audio della chiamata) o "mio" (il mio microfono)."""
        rms = float(rms)
        # NaN (buffer vuoto, divisione per zero) non deve arrivare al disegno: vale come silenzio.
        self._emetti("segnale_livello_audio", canale, min(1.0, max(0.0, rms)) if rms == rms else 0.0)

    def stato(self, fase: str) -> None:
        """Fase corrente del motore: una di FASI."""
        self._emetti("segnale_stato", fase)

    def sottotitolo_loro(self, traduzione: str, originale: str, definitivo: bool) -> None:
        """Quello che dicono loro, tradotto nella mia lingua. definitivo=False: testo parziale, verrà sostituito."""
        self._emetti("segnale_sottotitolo_loro", traduzione, originale, bool(definitivo))

    def frase_mia(self, traduzione: str, originale: str) -> None:
        """Una frase mia, già tradotta nella loro lingua, che sta per essere pronunciata nella chiamata."""
        self._emetti("segnale_frase_mia", traduzione, originale)

    def avviso_cifre(self, id_frase: int, frase: str, dettaglio: str) -> None:
        """Frase tradotta TRATTENUTA: numeri o date diversi dall'originale. Resta ferma fino a conferma_frase."""
        self._emetti("segnale_avviso_cifre", int(id_frase), frase, dettaglio)

    def avviso(self, testo: str) -> None:
        """Avviso non bloccante, una riga."""
        self._emetti("segnale_avviso", testo)

    def avviso_importante(self, testo: str) -> None:
        """Avviso che riguarda cosa sente la call (sicurezza): resta in vista più a lungo di quelli normali."""
        self._emetti("segnale_avviso_importante", testo)

    def latenza(self, ms: dict) -> None:
        """Tempi in millisecondi, per esempio {"riconoscimento": 420, "prima_frase": 1100, "primo_audio": 1800}."""
        # Copia: il motore può riusare il suo dizionario mentre l'evento è ancora in coda.
        self._emetti("segnale_latenza", dict(ms))

    def errore(self, testo: str) -> None:
        self._emetti("segnale_errore", testo)

    def allarme(self, testo: str) -> None:
        """Avviso di sicurezza che non deve passare inosservato (per esempio un modello di traduzione cambiato):
        una finestra che resta aperta finché l'utente non la chiude."""
        self._emetti("segnale_allarme", testo)

    def avviso_fisso(self, testo: str, rosso: bool = False) -> None:
        """Avviso che resta sulla barra finché serve (giallo, o rosso se `rosso`); testo vuoto lo toglie. Per
        esempio il modello che da qualche frase scrive altro al posto della traduzione."""
        self._emetti("segnale_avviso_fisso", testo, bool(rosso))

    def chiudi_allarme(self) -> None:
        """Il modello di traduzione è cambiato: la finestra d'avviso sul modello di prima non vale più."""
        self._emetti("segnale_chiudi_allarme")

    def blocco(self, testo: str, tipo: str) -> None:
        """La traduzione non può partire (tipo "manomesso" o "cloud", vedi vb/verifica_ollama): la barra lo dice in
        rosso al posto di «Pronto» finché la catena non riparte, e apre una finestra con il rimedio."""
        self._emetti("segnale_blocco", testo, tipo)
