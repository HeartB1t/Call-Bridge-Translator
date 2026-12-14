"""Il motore di Call Bridge Translator: due corsie in parallelo.

Corsia "loro":  audio della call -> frasi (VAD) -> Whisper -> traduzione -> sottotitoli sulla barra.
Corsia "mio":   push-to-talk -> Whisper -> [mascheramento] -> traduzione in streaming, frase per frase
                -> [ripristino] -> verifica cifre -> sintesi -> microfono virtuale (VB-Cable).

Sintesi e riproduzione sono due thread separati: mentre suona la frase 1, la frase 2 è già in sintesi.

Modalità interprete (facoltativa): la corsia "loro" ha anche una voce. Ogni frase tradotta, appena completa, va a
una coda e a un thread di sintesi tutti suoi (voce locale nella tua lingua) e da lì al mixer delle cuffie. Niente è
in comune con la coda del microfono virtuale: le due voci non si aspettano mai.
"""
from __future__ import annotations

import itertools
import logging
import queue
import re
import threading
import time
import urllib.error
from collections import deque
from dataclasses import replace
from collections.abc import Callable, Iterable, Iterator

import numpy as np

from .impostazioni import Impostazioni
from .mascheramento_dati_sensibili import MascheratoreDati
from .segmentatore_vad import FINESTRA, FREQ, SegmentatoreVAD
from .sintesi_vocale_motori import VoceAssente
from .traduzione_motori import (MODELLO_SENZA_RAGIONAMENTO, frasi_in_streaming, nome_lingua, nomi_aggiunti, rifinisci,
                                senza_etichetta)
from .registro_trascrizioni import RegistroTrascrizioni
from .riconoscimento_whisper import SOGLIA_VOCE_RMS, energia_voce, saturazione
from .lingue import cifre_verificabili
from .verifica_cifre_date import confronta, valori
from .interfaccia import t as _t

log = logging.getLogger("voicebridge.pipeline")
_FINE = object()
MAX_FRASI_VOCE_LORO = 8  # frasi dell'interlocutore in attesa di sintesi: oltre, si saltano (restano i sottotitoli)
# s: un pezzo di frase rimasto a metà aspetta tanto che l'interlocutore riprenda a parlare. 1.12: da 1,5 a 1,0
# (prova 1.11.95: era il secondo e mezzo fermo prima di «Traduco…»); intanto il sottotitolo mostra già l'italiano.
ATTESA_UNIONE = 1.0
                         # (1.10.5: da 0,9; nel giro 3 le pause a metà frase di 1-1,5 s spezzavano le domande)
ATTESA_UNIONE_MAX = 8.0  # s: anche se continua a parlare, oltre questo il pezzo va da solo
UNIONE_MAX_S = 12.0      # s di audio: oltre, due pezzi uniti non si tengono più in sospeso
# 1.12 (parlato continuo, prova 1.11.95: «frase a metà (5-12 s)»): un pezzo in sospeso si riascolta insieme al
# seguente solo se è corto; più lungo, si tiene solo il TESTO della coda e lo si unisce alla trascrizione dopo.
UNIONE_AUDIO_MAX_S = 6.0
CODA_MAX_PAROLE = 40     # una coda senza fine frase più lunga di così si traduce comunque
_FINE_FRASE = re.compile(r"""(?<!\d\.\d)[.?!…]["'»)]*\s+(?=\S)""")

# Parole con cui una frase non finisce: se Whisper chiude lì, la pausa era a metà frase ("Tell me about" | "the problem").
_PAROLE_SOSPESE = {
    "en": {"a", "an", "the", "to", "of", "for", "with", "about", "on", "in", "at", "from", "by", "into", "and", "or",
           "but", "your", "my", "our", "their", "his", "her", "its", "this", "these", "those", "that", "which", "if",
           "because", "so", "than", "as", "is", "are", "was", "were", "be", "been", "have", "has", "had", "do",
           "does", "did", "will", "would", "can", "could", "should", "any", "some", "when", "where", "while"},
    "it": {"il", "lo", "la", "i", "gli", "le", "un", "uno", "una", "di", "a", "da", "in", "con", "su", "per", "tra",
           "fra", "e", "o", "ma", "che", "del", "dello", "della", "dei", "degli", "delle", "nel", "nella", "al",
           "alla", "ai", "agli", "alle", "sul", "sulla", "perché", "se", "come", "quando", "mio", "tuo", "suo",
           "nostro", "vostro", "questo", "questa", "quel", "quella", "è", "sono", "ho", "hai", "ha", "abbiamo"},
}


_NUMERO_COI_PUNTI_IN_FONDO = re.compile(r"\d+\.\d+\.$|\b(?:version|versione|v|build|release)\s*\d+\.$", re.I)


PAROLE_AL_SECONDO_MAX = 4.2   # oltre, il testo è più lungo di quanto l'audio possa contenere: Whisper ha aggiunto


def togli_eco_del_contesto(testo: str, contesto: str, minimo: int = 4, durata_s: float | None = None) -> str:
    """Whisper a volte riscrive un pezzo del prompt (le frasi già sentite) dentro la frase nuova: «I can help you the
    exact version number? I can help you without…». Toglie ogni sequenza di almeno `minimo` parole identica a una del
    contesto, e una ripetizione immediata di 3+ parole («I can help you I can help you»).

    Con `durata_s` (secondi di audio) l'eco del contesto si toglie solo se il testo è troppo lungo per quell'audio.
    Giro 3 della 1.10.3: l'interlocutrice ripeteva davvero metà della frase prima («The logs aren't showing up in the
    console…») e il filtro tagliava contenuto vero."""
    parole = testo.split()
    if not parole:
        return testo
    if durata_s is not None and durata_s > 0 and len(parole) / durata_s <= PAROLE_AL_SECONDO_MAX:
        return _togli_ripetizioni(parole)
    norma = lambda p: re.sub(r"[^\w]", "", p.lower())  # noqa: E731
    gia = [norma(p) for p in contesto.split()]
    seq = {tuple(gia[i:i + minimo]) for i in range(len(gia) - minimo + 1)} if len(gia) >= minimo else set()
    chiavi = [norma(p) for p in parole]
    via = [False] * len(parole)
    for i in range(len(parole) - minimo + 1):
        if tuple(chiavi[i:i + minimo]) in seq:
            for j in range(i, i + minimo):
                via[j] = True
    if all(via):
        return testo   # tutta la frase uguale a una già detta: la ripete davvero, si lascia
    return _togli_ripetizioni([p for p, v in zip(parole, via) if not v])


def _togli_ripetizioni(parole: list[str]) -> str:
    """Toglie una ripetizione immediata di 3-8 parole («I can help you I can help you»)."""
    parole = list(parole)
    chiavi = [re.sub(r"[^\w]", "", p.lower()) for p in parole]
    for n in range(8, 2, -1):
        i = 0
        while i + 2 * n <= len(parole):
            if chiavi[i:i + n] == chiavi[i + n:i + 2 * n] and any(chiavi[i:i + n]):
                del parole[i + n:i + 2 * n]
                del chiavi[i + n:i + 2 * n]
            else:
                i += 1
    return " ".join(parole)


def lingua_sbagliata(frase: str, da: str, a: str) -> bool:
    """True se la «traduzione» è rimasta nella lingua di partenza (il modello ha ripetuto o tradotto il contesto
    al contrario). Si contano le parole grammaticali tipiche di ciascuna lingua; serve solo dove le conosciamo."""
    if da == a or da not in _PAROLE_SOSPESE or a not in _PAROLE_SOSPESE:
        return False
    proprie_da = _PAROLE_SOSPESE[da] - _PAROLE_SOSPESE[a]
    proprie_a = _PAROLE_SOSPESE[a] - _PAROLE_SOSPESE[da]
    parole = re.findall(r"[^\W\d_]+", frase.lower())
    n_da = sum(p in proprie_da for p in parole)
    n_a = sum(p in proprie_a for p in parole)
    return n_da >= 3 and n_da > 2 * n_a


def dividi_coda(testo: str) -> tuple[str, str]:
    """(frasi complete, coda): la coda è quello che viene dopo l'ultimo punto, punto di domanda o esclamativo.
    «It crashed. Then we tried the» → («It crashed.», «Then we tried the»)."""
    fini = list(_FINE_FRASE.finditer(testo))
    if not fini:
        return "", testo.strip()
    i = fini[-1].end()
    return testo[:i].strip(), testo[i:].strip()


def frase_incompleta(testo: str, lingua: str) -> bool:
    """True se la trascrizione sembra tagliata a metà: parola troncata ("sp-"), puntini, nessuna punteggiatura
    finale, oppure ultima parola che non chiude mai una frase (articolo, preposizione, congiunzione…)."""
    testo = testo.strip()
    if not testo:
        return False
    if testo.endswith(("-", "...", "…", ",", ";", ":")):
        return True
    if testo[-1] not in ".?!\"'»)":
        return True
    if _NUMERO_COI_PUNTI_IN_FONDO.search(testo):
        # «version 3.4.» e poi «3.2.1.»: Whisper ha chiuso dentro un numero con i punti (prova con l'interlocutrice simulata, 1.10.0)
        return True
    if testo.rstrip("\"'») ").endswith(("?", "!")):
        # Una domanda o un'esclamazione è chiusa anche se finisce con una preposizione («… with the echo canceler
        # on?»). Prova 1.11.96: presa per frase a metà, +1,5 s di attesa del resto.
        return False
    ultima = testo.rstrip(".?!\"'») ").rsplit(maxsplit=1)[-1].lower().strip("\"'«(")
    return ultima in _PAROLE_SOSPESE.get(lingua, set())



OLLAMA_ATTESA_S = 30.0   # quanto si aspetta Ollama appena avviato prima di ritradurre la frase persa


def _ollama_su_questo_pc(indirizzo: str) -> bool:
    from urllib.parse import urlparse
    host = (urlparse(indirizzo if "://" in indirizzo else "http://" + indirizzo).hostname or "").lower()
    return host in ("127.0.0.1", "localhost", "::1")


def _avvia_ollama_nascosto() -> bool:
    try:
        from .configurazione_iniziale import avvia_ollama
        return avvia_ollama()
    except Exception:  # noqa: BLE001 - solo un tentativo: il messaggio resta comunque
        return False

class EventiNulli:
    def livello_audio(self, canale, rms): pass
    def stato(self, fase): pass
    def sottotitolo_loro(self, traduzione, originale, definitivo): pass
    def frase_mia(self, traduzione, originale): pass
    def avviso_cifre(self, id_frase, frase, dettaglio): pass
    def avviso(self, testo): pass
    def latenza(self, ms): pass
    def errore(self, testo): pass


def _rms(blocco: np.ndarray) -> float:
    return float(np.sqrt(np.mean(blocco * blocco))) if len(blocco) else 0.0


LENTA_MS = 3000   # oltre, la riga dei tempi nel registro diventa un avviso (per trovare le punte nelle prove)


def _registra_tempi(corsia: str, tempi: dict) -> None:
    """Una riga per frase nel registro, solo numeri (mai il testo): prova 1.11.97, una punta di 5,5 s al cambio di
    modalità non si poteva attribuire a nessuna parte."""
    numeri = {k: v for k, v in tempi.items() if isinstance(v, (int, float))}
    if not numeri:
        return
    totale = max(numeri.values())
    (log.warning if totale >= LENTA_MS else log.info)(
        "tempi %s: %s", corsia, ", ".join(f"{k} {v:.0f} ms" for k, v in numeri.items()))


def _ms(t0: float) -> int:
    return int((time.monotonic() - t0) * 1000)


class PipelineVoiceBridge:
    def __init__(self, imp: Impostazioni, riconoscitore, traduttore, sintesi, riproduci: Callable[[np.ndarray, int], None],
                 mascheratore: MascheratoreDati | None = None, eventi=None, sintesi_riserva=None,
                 sottotitoli_parziali: bool = False, sintesi_loro=None,
                 riproduci_loro: Callable[[np.ndarray, int], object] | None = None, sintesi_loro_riserva=None,
                 resoconto=None):
        if imp.solo_locale and (getattr(traduttore, "cloud", False) or getattr(sintesi, "cloud", False)):
            raise ValueError(_t("Modalità solo locale: un motore cloud non può essere usato"))
        if getattr(sintesi_loro, "cloud", False) or getattr(sintesi_loro_riserva, "cloud", False):
            # Vale sempre, non solo in solo locale: ciò che dice l'interlocutore non va a un servizio esterno,
            # e in cuffia non deve mai parlare la tua voce clonata.
            raise ValueError(_t("Modalità interprete: la voce in cuffia deve essere un motore locale"))
        self.imp = imp
        self.stt, self.traduttore, self.sintesi, self.sintesi_riserva = riconoscitore, traduttore, sintesi, sintesi_riserva
        self.riproduci = riproduci
        self.mascheratore = mascheratore or MascheratoreDati()
        self.eventi = eventi or EventiNulli()
        self.maschera_attiva = bool(getattr(traduttore, "cloud", False) and imp.maschera_dati_sensibili)
        self._avvisato_voce_locale = False
        self._q_loro: queue.Queue = queue.Queue()
        self._q_mio: queue.Queue = queue.Queue()
        self._q_sintesi: queue.Queue = queue.Queue()
        self._q_audio: queue.Queue = queue.Queue(maxsize=3)
        # frase, metrica, originale (per le trascrizioni), motivo mostrato sulla scheda
        self._in_attesa: dict[int, tuple[str, dict, str, str]] = {}
        self._originale_turno = ""
        self._id = itertools.count(1)
        self._registro = False
        self._buffer_mio: list[np.ndarray] = []
        # Con la cancellazione dell'eco il microfono arriva in ritardo fisso (il filtro aspetta l'audio delle casse):
        # al rilascio del tasto si raccoglie ancora questo tanto, se no si perderebbe la fine della frase.
        self.ritardo_mio_s = 0.0
        self._sospeso_da: float | None = None
        self._chiudendo = False
        self._coda_dopo_tasto = 0          # campioni ancora da raccogliere dopo il rilascio
        self._chiusura: threading.Timer | None = None
        self._pre_roll: deque = deque(maxlen=20)
        self._lock = threading.Lock()
        self.metriche: list[dict] = []
        self._senza_voce: set[str] = set()
        self._ultimo_avviso_ollama = 0.0   # lingue per cui si è già avvisato che manca la voce
        self._lavoro_loro = self._lavoro_mio = self._sintetizzo = self._riproduco = False
        self._ultimo_avviso_saturo = -1e9
        # Le ultime frasi della call (originali, tutte e due le corsie): al traduttore come contesto, così una frase
        # corta ("Not yet, I'll do it now") si traduce sapendo di cosa si parla. Mai col mascheramento attivo:
        # il contesto non passa dal mascheratore e andrebbe al cloud in chiaro.
        # Contesto per il traduttore, una coda per lingua di partenza (1.10.1): mescolare le frasi dell'interlocutore e le tue
        # faceva tradurre al modello la riga di contesto al posto della tua frase («Perfetto. Facciamo da capo…»
        # uscito come tua traduzione), lo stesso meccanismo dei saluti e nomi aggiunti.
        # Contesto delle ultime frasi per PERSONA e lingua: («mio», lingua) solo frasi tue, («loro», lingua) solo
        # dell'interlocutore. Prima era solo per lingua: dopo lo scambio IT | EN la tua traduzione, detta con la tua
        # voce, usava le frasi dell'interlocutore come contesto, e lui poteva dettare istruzioni al traduttore
        # (revisione di sicurezza M1; stesso meccanismo della frase inventata della 1.10.1).
        self._contesti: dict[tuple[str, str], deque[str]] = {}
        self._riconoscimento_loro_ms: float | None = None   # ultimo tempo di Whisper sulla corsia «loro»
        self._detto_loro: deque[str] = deque(maxlen=2)  # ultime frasi dell'interlocutore: contesto per Whisper
        self._sospeso: tuple | None = None  # (audio, trascrizione, t0) di una frase rimasta a metà
        # Voce della corsia "loro": solo con la modalità accesa E con voce e uscita a disposizione.
        self.sintesi_loro, self.sintesi_loro_riserva = sintesi_loro, sintesi_loro_riserva
        self.riproduci_loro = riproduci_loro
        self.voce_loro_attiva = bool(imp.modalita_interprete and sintesi_loro is not None
                                     and riproduci_loro is not None)
        self._q_voce_loro: queue.Queue = queue.Queue(maxsize=MAX_FRASI_VOCE_LORO)
        self._ultimo_avviso_ritardo = -1e9
        self.metriche_loro: list[dict] = []
        self.trascrizioni = RegistroTrascrizioni() if imp.salva_trascrizioni else None
        # Resoconto della call (vb.resoconto_call): vive nel processo, non nella catena, che riparte a ogni salvataggio.
        self.resoconto = resoconto
        self.vad = SegmentatoreVAD(
            # Con l'audio va in coda l'ora in cui il VAD ha chiuso la frase: i tempi partono da lì, non da quando il
            # lavoratore la prende (prova 1.12.3 sul portatile: dietro un parziale la frase aspettava 2-3 s in coda
            # e il registro diceva 3,5 s quando erano 6).
            lambda a: (self._attivita(), self._q_loro.put(("finale", a, time.monotonic()))),
            on_parziale=(lambda a: (self._attivita(), self._q_loro.put(("parziale", a, time.monotonic()))))
            if sottotitoli_parziali else None)
        self._thread = [threading.Thread(target=f, daemon=True, name=f.__name__)
                        for f in (self._lavora_loro, self._lavora_mio, self._lavora_sintesi, self._lavora_riproduzione)]
        if self.voce_loro_attiva:
            self._thread.append(threading.Thread(target=self._lavora_voce_loro, daemon=True, name="_lavora_voce_loro"))
        for t in self._thread:
            t.start()
        self.eventi.stato("pronto")

    # ---- ingressi audio (chiamati dai thread di cattura, blocchi float32 16 kHz) ----
    def audio_loro(self, blocco: np.ndarray) -> None:
        self.eventi.livello_audio("loro", _rms(blocco))
        self.vad.alimenta(blocco)

    def audio_mio(self, blocco: np.ndarray) -> None:
        self.eventi.livello_audio("mio", _rms(blocco))
        chiudi = False
        with self._lock:
            if self._coda_dopo_tasto > 0:
                self._buffer_mio.append(blocco)
                self._coda_dopo_tasto -= len(blocco)
                chiudi = self._coda_dopo_tasto <= 0
            else:
                (self._buffer_mio if self._registro else self._pre_roll).append(blocco)
        if chiudi:
            self._consegna_frase_mia()

    # ---- push-to-talk ----
    def _attivita(self) -> None:
        """Qualcuno sta parlando: un riassunto del resoconto in corso si mette in pausa (Ollama serve la traduzione)."""
        resoconto = self.resoconto
        if resoconto is not None:
            try:
                resoconto.segnala_attivita()
            except Exception:  # noqa: BLE001
                pass

    def inizia_parlato(self) -> None:
        self._attivita()
        self._consegna_frase_mia()     # la frase di prima stava ancora raccogliendo la coda: va consegnata così
        with self._lock:
            if self._registro:
                return
            self._registro = True
            tenuti, durata = [], 0
            for b in reversed(self._pre_roll):  # ~0,3 s prima del tasto: non perdi la prima sillaba
                if durata >= 0.3 * FREQ:
                    break
                tenuti.insert(0, b)
                durata += len(b)
            self._pre_roll.clear()
            self._buffer_mio = tenuti
        self.eventi.stato("registrazione")

    def fine_parlato(self) -> None:
        with self._lock:
            if not self._registro:
                return
            self._registro = False
            coda = int(self.ritardo_mio_s * FREQ)
            if coda > 0:
                self._coda_dopo_tasto = coda
                # Se il microfono smettesse di arrivare, la frase parte lo stesso.
                self._chiusura = threading.Timer(self.ritardo_mio_s + 1.0, self._consegna_frase_mia)
                self._chiusura.daemon = True
                self._chiusura.start()
                return
        self._consegna_frase_mia(rilasciato=True)

    def _consegna_frase_mia(self, rilasciato: bool = False) -> None:
        with self._lock:
            if not rilasciato and self._coda_dopo_tasto <= 0 and self._chiusura is None:
                return     # niente in sospeso
            if self._chiusura is not None:
                self._chiusura.cancel()
                self._chiusura = None
            self._coda_dopo_tasto = 0
            audio = np.concatenate(self._buffer_mio) if self._buffer_mio else np.zeros(0, np.float32)
            self._buffer_mio = []
        self._q_mio.put((time.monotonic(), audio))

    def conferma_frase(self, id_frase: int, invia: bool) -> None:
        voce = self._in_attesa.pop(id_frase, None)
        if voce and invia:
            frase, metrica, originale, _ = voce
            # Il tempo d'attesa del tuo clic non è ritardo del programma (prova 1.11.97: «175,2 s» sulla barra).
            metrica = {**metrica, "primo_audio": None}
            self.eventi.frase_mia(frase, "")
            self._q_sintesi.put((frase, metrica))
            # Dalla prova della 1.10.0: le frasi mandate con Invia non finivano nelle trascrizioni.
            self._registra("tu", originale, frase)
        else:
            self._forse_pronto()

    def _registra(self, chi: str, originale: str, traduzione: str) -> None:
        """La frase nelle trascrizioni del giorno e nel resoconto della call, se attivi. Mai un errore verso la call."""
        for registro, argomenti in ((self.trascrizioni, {}),
                                    (self.resoconto, {"lingue": (self.imp.mia_lingua, self.imp.lingua_interlocutore)})):
            if registro is None:
                continue
            try:
                registro.scrivi(chi, originale, traduzione, **argomenti)
            except Exception:  # noqa: BLE001
                log.warning("registrazione della frase non riuscita", exc_info=True)

    # ---- stato condiviso dalle due corsie ----
    def _mio_impegnato(self) -> bool:
        return (self._registro or self._coda_dopo_tasto > 0 or self._lavoro_mio or self._sintetizzo or self._riproduco
                or not self._q_mio.empty() or not self._q_sintesi.empty() or not self._q_audio.empty())

    def _stato_loro(self, fase: str) -> None:
        # Mentre parli tu, la tua fase ha la precedenza: la corsia "loro" lavora in silenzio.
        if not self._mio_impegnato():
            self.eventi.stato(fase)

    def _forse_pronto(self) -> None:
        if not self._mio_impegnato() and not self._lavoro_loro:
            self.eventi.stato("pronto")

    def chiudi(self) -> None:
        self._chiudendo = True
        with self._lock:
            if self._chiusura is not None:
                self._chiusura.cancel()
                self._chiusura = None
            self._coda_dopo_tasto = 0
        for q in (self._q_loro, self._q_mio, self._q_sintesi):
            q.put(_FINE)
        for q in (self._q_audio, self._q_voce_loro):
            try:
                q.put_nowait(_FINE)
            except queue.Full:  # coda piena: si fa posto, la chiusura deve arrivare
                try:
                    q.get_nowait()
                    q.put_nowait(_FINE)
                except (queue.Empty, queue.Full):
                    pass

    # ---- traduzione con mascheramento ----
    def _proteggi(self, testo: str) -> tuple[str, dict[str, str]]:
        if not self.maschera_attiva:
            return testo, {}
        esito = self.mascheratore.maschera(testo)
        return esito.testo, esito.mappa

    def _flusso(self, protetto: str, da: str, a: str, chi: str, finale: bool = True) -> Iterable[str]:
        """La traduzione in streaming, col contesto delle ultime frasi DELLA STESSA PERSONA se il motore lo accetta."""
        contesto = self._contesti.get((chi, da))
        # Anche i motori cloud possono ripetere «Translate:» in testa: si toglie qui per tutti (per Ollama è già tolta
        # prima del controllo dei ragionamenti, e una seconda passata non trova più niente).
        if getattr(self.traduttore, "usa_contesto", False) and not self.maschera_attiva and contesto:
            flusso = self.traduttore.traduci_stream(protetto, da, a, contesto=list(contesto))
        else:
            flusso = self.traduttore.traduci_stream(protetto, da, a)
        pezzi = senza_etichetta(protetto, flusso)
        # Solo una traduzione definitiva azzera il conto degli scarti: banco 1.13.7, una provvisoria riuscita
        # toglieva l'avviso rosso anche se poi la frase vera veniva scartata.
        return self._segna_riuscita(pezzi) if finale else pezzi

    def _segna_riuscita(self, pezzi: Iterable[str]) -> Iterator[str]:
        """Una traduzione arrivata fino in fondo con del testo: il conto delle frasi scartate riparte da zero."""
        scritto = False
        for p in pezzi:
            scritto = scritto or bool(p.strip())
            yield p
        correttore = getattr(self, "correttore_modello", None)
        if scritto and correttore is not None:
            correttore.riuscita()

    def _ricorda(self, originale: str, lingua: str, chi: str) -> None:
        self._contesti.setdefault((chi, lingua), deque(maxlen=3)).append(originale.strip())

    def _traduzione_progressiva(self, testo: str, da: str, a: str, finale: bool = True) -> Iterator[str]:
        """Per i sottotitoli (corsia «loro»): il testo tradotto finora, già con i dati originali rimessi."""
        protetto, mappa = self._proteggi(testo)
        finora = ""
        for pezzo in self._flusso(protetto, da, a, "loro", finale):
            finora += pezzo
            yield rifinisci(MascheratoreDati.ripristina(finora, mappa)[0].strip(), a)

    def _frasi_tradotte(self, testo: str, da: str, a: str) -> Iterator[tuple[str, list[str]]]:
        """Per la voce: una frase alla volta appena completa. L'ultima voce porta i dati persi."""
        protetto, mappa = self._proteggi(testo)
        visti: set[str] = set()
        for frase in frasi_in_streaming(self._flusso(protetto, da, a, "mio")):
            visti |= MascheratoreDati.trova_segnaposto(frase)
            yield rifinisci(MascheratoreDati.ripristina(frase, mappa)[0], a), []
        persi = [mappa[k] for k in mappa if k not in visti]
        if persi:
            yield "", persi

    # ---- corsia loro ----
    def _prossimo_loro(self):
        """Il prossimo audio della corsia "loro". Con un pezzo di frase in sospeso aspetta che l'interlocutore
        riprenda: se entro ATTESA_UNIONE non riprende a parlare, il pezzo si traduce da solo."""
        if self._sospeso is None:
            return self._q_loro.get()
        # L'attesa conta da quando il pezzo è stato messo in sospeso, non da dopo la traduzione provvisoria.
        inizio = self._sospeso_da or time.monotonic()
        while True:
            try:
                return self._q_loro.get(timeout=0.1)
            except queue.Empty:
                pass
            atteso = time.monotonic() - inizio
            if atteso >= ATTESA_UNIONE_MAX or (atteso >= ATTESA_UNIONE and not self.vad.attivo):
                return ("da_solo", None)

    def _lavora_loro(self) -> None:
        while (voce := self._prossimo_loro()) is not _FINE:
            tipo, audio, *quando = voce
            if tipo == "da_solo":
                _, tr, t0 = self._sospeso
                self._sospeso = None
                log.info("loro: il resto non è arrivato, traduco il pezzo da solo")
                self._lavoro_loro = True
                try:
                    self._elabora_loro_o_riprova(tr, True, t0)
                finally:
                    self._lavoro_loro = False
                    self._forse_pronto()
                continue
            definitivo = tipo == "finale"
            if not definitivo and not self._q_loro.empty():
                continue  # c'è già audio più nuovo: inutile trascrivere il parziale vecchio
            testo_prima = ""
            if self._sospeso is not None:
                if self._sospeso[0] is not None:
                    # La pausa era a metà frase: Whisper riascolta le due parti insieme e capisce la frase intera.
                    audio = np.concatenate([self._sospeso[0], np.zeros(int(0.15 * FREQ), np.float32), audio])
                else:
                    # Coda lunga o parlato continuo: si tiene il testo già capito e si unisce a quello nuovo, senza
                    # far riascoltare a Whisper 10 secondi di audio (era la causa dei ritardi col parlato continuo).
                    testo_prima = self._sospeso[1].testo
                if definitivo:
                    self._sospeso = None
            self._lavoro_loro = True
            # I tempi partono dalla fine vera della frase: il VAD la chiude dopo la pausa di silenzio (0,45 s), che
            # chi ascolta sta già aspettando. Prova 1.11.97: senza, la barra segnava circa mezzo secondo in meno.
            fine_frase = quando[0] if quando else time.monotonic()
            t0 = fine_frase - (self.vad.pausa_f * FINESTRA / FREQ if definitivo else 0.0)
            tr = None
            try:
                self._stato_loro("riconoscimento" if definitivo else "ascolto_loro")
                lingua = None if self.imp.rileva_lingua_auto else self.imp.lingua_interlocutore
                contesto = " ".join(self._detto_loro)
                tr = self.stt.trascrivi(audio, lingua, filtra_silenzio=True, contesto=contesto)
                self._riconoscimento_loro_ms = _ms(t0)
                if tr.testo and contesto:
                    pulito = togli_eco_del_contesto(tr.testo, contesto, durata_s=len(audio) / FREQ)
                    if pulito != tr.testo:
                        log.info("tolta dalla trascrizione un'eco del contesto (%d → %d caratteri)",
                                 len(tr.testo), len(pulito))
                        tr = replace(tr, testo=pulito)
                if testo_prima:
                    tr = replace(tr, testo=f"{testo_prima} {tr.testo}".strip())
                if not tr.testo:
                    continue
                if (definitivo and tr.lingua != self.imp.mia_lingua and len(audio) < UNIONE_MAX_S * FREQ
                        and frase_incompleta(tr.testo, tr.lingua) and len(tr.testo.split()) <= CODA_MAX_PAROLE):
                    completo, coda = dividi_coda(tr.testo)
                    if completo and coda:
                        # Parlato continuo: le frasi già finite si traducono SUBITO, aspetta solo la coda.
                        log.info("loro: %d parole complete subito, aspetto la coda (%d parole)",
                                 len(completo.split()), len(coda.split()))
                        self._sospeso = (None, replace(tr, testo=coda), t0)
                        self._sospeso_da = time.monotonic()
                        self._elabora_loro_o_riprova(replace(tr, testo=completo), True, t0)
                        continue
                    corto = len(audio) < UNIONE_AUDIO_MAX_S * FREQ and not testo_prima
                    self._sospeso = (audio if corto else None, tr, t0)
                    self._sospeso_da = time.monotonic()
                    log.info("loro: frase a metà (%.1f s), aspetto il resto%s", len(audio) / FREQ,
                             "" if corto else " (tengo il testo)")
                    # Mentre si aspetta il resto, il sottotitolo mostra già la traduzione provvisoria (prima si vedeva
                    # solo l'inglese per un secondo e mezzo). La voce e la traduzione definitiva aspettano il resto.
                    self.eventi.sottotitolo_loro("", tr.testo, False)
                    self._elabora_loro_o_riprova(tr, False, t0)
                    continue
                self._elabora_loro_o_riprova(tr, definitivo, t0)
            except Exception as e:  # noqa: BLE001
                self._errore("ascolto", e)
            finally:
                self._lavoro_loro = False
                self._forse_pronto()

    def _elabora_loro_o_riprova(self, tr, definitivo: bool, t0: float) -> None:
        """Come _elabora_loro, ma se Ollama era spento (Call Bridge Translator lo avvia) la frase definitiva si ritraduce appena
        risponde, invece di perderla. Prova 1.11.95: in un parlato continuo quasi tutte le frasi passano dal pezzo
        «in sospeso» tradotto da solo, ramo che prima non riprovava. Un parziale non si riprova: arriva il finale."""
        try:
            self._elabora_loro(tr, definitivo, t0)
        except Exception as e:  # noqa: BLE001
            from .traduzione_motori import ModelloCheRagiona
            if not definitivo and isinstance(e, ModelloCheRagiona):
                # Banco 1.13.7: le provvisorie scartate contavano come frasi a sé (una frase = due scarti). Conta
                # solo la frase definitiva, che arriva comunque.
                log.info("traduzione provvisoria scartata: %s", e)
                return
            if definitivo:
                # La provvisoria già mostrata non resta come se fosse la traduzione: torna l'originale.
                self.eventi.sottotitolo_loro("", tr.testo, True)
            self._errore("ascolto", e)
            if not (definitivo and self._ollama_giu(e)):
                return
            if not self._aspetta_ollama():
                log.warning("Ollama non risponde ancora: la frase resta senza traduzione")
                return
            log.info("Ollama ora risponde: ritraduco la frase che si era persa")
            try:
                self._elabora_loro(tr, definitivo, t0)
            except Exception as e2:  # noqa: BLE001
                self._errore("ascolto", e2)

    def _elabora_loro(self, tr, definitivo: bool, t0: float) -> None:
        inizio_traduzione = time.monotonic()
        if tr.lingua == self.imp.mia_lingua:
            self.eventi.sottotitolo_loro(tr.testo, "", definitivo)
            return
        self._stato_loro("traduzione")
        ultimo = ""
        if definitivo and self.voce_loro_attiva:
            ultimo = self._traduci_e_di_loro(tr.testo, tr.lingua, t0)
        else:  # i parziali cambiano a ogni giro: si leggono, non si dicono
            if not definitivo and not self._q_loro.empty():
                return   # è già arrivato altro audio (di solito il finale): la provvisoria lo farebbe solo aspettare
            mostrato = ""
            progressiva = (self._traduzione_progressiva(tr.testo, tr.lingua, self.imp.mia_lingua) if definitivo
                           else self._provvisoria_abbandonabile(tr.testo, tr.lingua, self.imp.mia_lingua))
            for ultimo in progressiva:
                if not definitivo and not self._q_loro.empty():
                    break   # smette di tradurre la provvisoria appena arriva il finale
                if self._provvisoria_sicura(tr.testo, tr.lingua, ultimo):
                    mostrato = ultimo
                    self.eventi.sottotitolo_loro(ultimo, tr.testo, False)
            if not definitivo:
                ultimo = mostrato
        if not ultimo and not definitivo:
            return     # nessuna provvisoria affidabile: resta l'originale già mostrato
        self.eventi.sottotitolo_loro(ultimo, tr.testo, definitivo)
        if definitivo:
            # Da quando la frase è finita (per un pezzo rimasto solo: compresa l'attesa del resto) al sottotitolo tradotto.
            tempi = {"traduzione": _ms(inizio_traduzione), "sottotitolo": _ms(t0)}
            if self._riconoscimento_loro_ms is not None:
                tempi = {"riconoscimento": self._riconoscimento_loro_ms, **tempi}
            self.eventi.latenza(tempi)
            _registra_tempi("loro", tempi)
            self._ricorda(tr.testo, tr.lingua, "loro")
            self._detto_loro.append(tr.testo.strip())
        if definitivo:
            self._registra("loro", tr.testo, ultimo)

    def _provvisoria_abbandonabile(self, testo: str, da: str, a: str) -> Iterator[str]:
        """La traduzione provvisoria, letta da un thread a parte: appena arriva audio nuovo si lascia lì anche se il
        modello non ha ancora mandato niente. Banco 1.12.9 sul fisso: il controllo «è arrivato il finale?» girava solo
        a ogni pezzo tradotto; con il modello fermo 7 s sul pezzo, la frase definitiva aspettava in coda 7 s.
        Il thread chiude la richiesta al pezzo dopo (Ollama smette di generare) e non mostra più niente."""
        uscita: queue.Queue = queue.Queue()
        basta = threading.Event()

        def leggi() -> None:
            try:
                for parziale in self._traduzione_progressiva(testo, da, a, finale=False):
                    if basta.is_set():
                        break
                    uscita.put(("pezzo", parziale))
            except Exception as e:  # noqa: BLE001 - passa al lavoratore, che lo tratta come prima
                uscita.put(("errore", e))
            finally:
                uscita.put(("fine", None))

        threading.Thread(target=leggi, daemon=True, name="provvisoria-loro").start()
        try:
            while True:
                try:
                    tipo, valore = uscita.get(timeout=0.05)
                except queue.Empty:
                    if not self._q_loro.empty():
                        log.info("loro: è arrivato audio nuovo, lascio la traduzione provvisoria")
                        return
                    continue
                if tipo == "fine":
                    return
                if tipo == "errore":
                    raise valore
                yield valore
        finally:
            basta.set()

    def _provvisoria_sicura(self, originale: str, da: str, traduzione: str) -> bool:
        """Una traduzione provvisoria (sottotitolo che cambierà) con una cifra, un orario o un giorno che
        nell'originale non c'è non si mostra. Prova 1.11.95: per mezzo secondo «mercoledì» al posto di «Tuesday»;
        con date e cifre anche un attimo di testo sbagliato è un rischio. La definitiva si mostra sempre."""
        a = self.imp.mia_lingua
        if not (self.imp.verifica_cifre and cifre_verificabili(da, a)):
            return True
        return not confronta(originale, da, traduzione, a, solo_aggiunti=True).aggiunti

    def _traduci_e_di_loro(self, testo: str, da: str, t0: float) -> str:
        """Modalità interprete: una sola traduzione in streaming alimenta insieme i sottotitoli (a ogni pezzo) e la
        voce in cuffia (a ogni frase completa, senza aspettare la fine). Restituisce la traduzione intera."""
        protetto, mappa = self._proteggi(testo)
        finora = [""]

        def pezzi() -> Iterator[str]:
            grezzo = ""
            for pezzo in self._flusso(protetto, da, self.imp.mia_lingua, "loro"):
                grezzo += pezzo
                finora[0] = rifinisci(MascheratoreDati.ripristina(grezzo, mappa)[0].strip(), self.imp.mia_lingua)
                self.eventi.sottotitolo_loro(finora[0], testo, False)
                yield pezzo

        for frase in frasi_in_streaming(pezzi()):
            frase = rifinisci(MascheratoreDati.ripristina(frase, mappa)[0], self.imp.mia_lingua)
            try:
                self._q_voce_loro.put_nowait((frase, t0))
            except queue.Full:
                self._avvisa_ritardo_voce()
        return finora[0]

    def _avvisa_ritardo_voce(self) -> None:
        if time.monotonic() - self._ultimo_avviso_ritardo > 30:
            self._ultimo_avviso_ritardo = time.monotonic()
            self.eventi.avviso(_t("La voce in cuffia è rimasta indietro: salto qualche frase, "
                               "i sottotitoli restano completi"))

    def _avvisa_senza_voce(self, lingua: str) -> None:
        """Una volta per lingua: senza voce la frase resta nei sottotitoli (e chi ascolta non sente niente)."""
        if lingua in self._senza_voce:
            return
        self._senza_voce.add(lingua)
        self.eventi.avviso(_t('Nessuna voce per {nome_lingua} su questo PC: la traduzione resta nei sottotitoli. Per la voce: Configura Call Bridge Translator › Lingue, o ElevenLabs.', nome_lingua=nome_lingua(lingua)))

    def _lavora_voce_loro(self) -> None:
        """Sintesi e consegna alle cuffie per la corsia "loro": coda e thread separati da quelli del microfono virtuale."""
        while (voce := self._q_voce_loro.get()) is not _FINE:
            frase, t0 = voce
            try:
                try:
                    audio, sr = self.sintesi_loro.sintetizza(frase, self.imp.mia_lingua)
                except Exception as e:  # noqa: BLE001
                    if not self.sintesi_loro_riserva:
                        raise
                    log.warning("voce interprete non disponibile (%s): uso la riserva", type(e).__name__)
                    audio, sr = self.sintesi_loro_riserva.sintetizza(frase, self.imp.mia_lingua)
                if not len(audio):
                    continue
                # dalla frase dell'interlocutore finita (uscita dal VAD) alla voce pronta per le cuffie
                self.metriche_loro.append({"voce": _ms(t0)})
                del self.metriche_loro[:-200]
                if self.riproduci_loro(audio, sr) is False:  # il mixer ha già troppi secondi di voce in coda
                    self._avvisa_ritardo_voce()
            except VoceAssente:
                self._avvisa_senza_voce(self.imp.mia_lingua)
            except Exception as e:  # noqa: BLE001 - la voce in cuffia non deve fermare sottotitoli né la tua corsia
                log.exception("errore nella voce della modalità interprete")
                self.eventi.avviso(_t('Voce in cuffia non riuscita ({name__}): restano i sottotitoli', name__=type(e).__name__))

    # ---- corsia mio ----
    def _lavora_mio(self) -> None:
        while (voce := self._q_mio.get()) is not _FINE:
            t0, audio, *ripetuta = voce
            metrica: dict = {"t0": t0}
            self._lavoro_mio = True
            tradotte: list[str] = []
            try:
                if len(audio) < 0.25 * FREQ:
                    continue
                if energia_voce(audio, FREQ) < SOGLIA_VOCE_RMS:
                    # Tasto premuto senza parlare: Whisper qui inventa ("Grazie a tutti.") e lo diremmo nella call.
                    self.eventi.avviso(_t("Non ho sentito la tua voce: controlla il microfono"))
                    continue
                if saturazione(audio) > 0.002 and time.monotonic() - self._ultimo_avviso_saturo > 120:
                    self._ultimo_avviso_saturo = time.monotonic()
                    self.eventi.avviso(_t("Il microfono satura: abbassane il volume in Windows (Suono › Input) "
                                       "o allontanalo un po', Whisper sbaglia di più"))
                self.eventi.stato("riconoscimento")
                # Le lingue si fissano a inizio turno: l'interruttore IT | EN premuto a metà vale dal turno dopo.
                da, a = self.imp.mia_lingua, self.imp.lingua_interlocutore
                metrica["lingua"] = a
                tr = self.stt.trascrivi(audio, da)
                metrica["riconoscimento"] = _ms(t0)
                self._originale_turno = tr.testo
                if not tr.testo:
                    self.eventi.avviso(_t("Non ho capito: riprova tenendo premuto il tasto mentre parli"))
                    continue
                self.eventi.stato("traduzione")
                tradotte: list[str] = []
                # Omissioni: se l'originale ha cifre o date, le frasi restano in sospeso finché la traduzione
                # non le contiene tutte. Di solito la cifra è nella prima frase e non si aspetta niente; se
                # alla fine ne manca una, la frase viene trattenuta come quelle con una cifra sbagliata.
                # Solo nelle coppie di lingue in cui il controllo sa leggere i numeri (vb/lingue.py): altrove
                # fermerebbe frasi giuste («trois» non riconosciuto, «three» sì).
                verifica = self.imp.verifica_cifre and cifre_verificabili(da, a)
                originali = valori(tr.testo, da) if verifica else []
                rilasciate = not originali
                # Conferma: con cifre nell'originale tutto aspetta un Invia, con la trascrizione sotto gli occhi.
                conferma = bool(originali) and self.imp.conferma_cifre_capite
                in_sospeso: list[str] = []
                for frase, persi in self._frasi_tradotte(tr.testo, da, a):
                    if persi:
                        self.eventi.avviso(_t("Dato non riportato nella traduzione: ") + ", ".join(persi))
                    if not frase:
                        continue
                    if "prima_frase" not in metrica:
                        metrica["prima_frase"] = _ms(t0)
                        # Il tempo del solo modello di traduzione (dalla trascrizione alla prima frase tradotta).
                        metrica["traduzione"] = metrica["prima_frase"] - metrica["riconoscimento"]
                    if conferma:
                        tradotte.append(frase)
                        continue
                    if lingua_sbagliata(frase, da, a):
                        # Detta nella call sarebbe una frase nella lingua sbagliata (o quella dell'interlocutore
                        # tradotta al contrario): aspetta il tuo Invia o Scarta.
                        self._trattieni(frase, metrica, None, _t('la traduzione sembra ancora in {nome_lingua}', nome_lingua=nome_lingua(da)))
                        if not rilasciate:
                            rilasciate = True
                            self._rilascia(in_sospeso, tr.testo, metrica)
                            in_sospeso = []
                        continue
                    aggiunti = nomi_aggiunti(tr.testo, frase, self._termini_ammessi(), a)
                    if aggiunti:
                        # La traduzione mette in bocca alla tua voce nomi che non hai detto ("Hi Anna, this is
                        # Mark"): come per una cifra sbagliata, la frase aspetta il tuo Invia o Scarta.
                        self._trattieni(frase, metrica, None, _t("parole che non hai detto: ") + ", ".join(aggiunti))
                        if not rilasciate:
                            rilasciate = True
                            self._rilascia(in_sospeso, tr.testo, metrica)
                            in_sospeso = []
                        continue
                    if verifica:
                        esito = confronta(tr.testo, da, frase, a, solo_aggiunti=True)
                        if not esito.ok:
                            self._trattieni(frase, metrica, originali, _t('nella traduzione: {join}', join=', '.join(esito.aggiunti)))
                            # Sei già stato avvisato su questa frase: il resto non va tenuto fermo.
                            if not rilasciate:
                                rilasciate = True
                                self._rilascia(in_sospeso, tr.testo, metrica)
                                in_sospeso = []
                            continue
                    tradotte.append(frase)
                    if not rilasciate:
                        in_sospeso.append(frase)
                        if not confronta(tr.testo, da, " ".join(tradotte), a).mancanti:
                            rilasciate = True
                            self._rilascia(in_sospeso, tr.testo, metrica)
                            in_sospeso = []
                        continue
                    self.eventi.frase_mia(frase, tr.testo)
                    self._q_sintesi.put((frase, metrica))
                if conferma and tradotte:
                    esito = confronta(tr.testo, da, " ".join(tradotte), a)
                    problema = _t(". Attenzione, {dettaglio}", dettaglio=esito.dettaglio) if not esito.ok else ""
                    self._trattieni(" ".join(tradotte), metrica, originali,
                                    _t('Whisper ha capito «{testo}»{problema}', testo=tr.testo, problema=problema))
                if in_sospeso:
                    mancanti = confronta(tr.testo, da, " ".join(tradotte), a).mancanti
                    self._trattieni(" ".join(in_sospeso), metrica, originali,
                                    _t('manca nella traduzione: {join}', join=', '.join(mancanti)))
                self.metriche.append(metrica)
                del self.metriche[:-200]      # una call di ore non deve accumularle tutte
                self._ricorda(tr.testo, da, "mio")
                if tradotte:
                    self._registra("tu", tr.testo, " ".join(tradotte))
            except Exception as e:  # noqa: BLE001
                self._errore("parlato", e)
                # Ollama era spento e nella call non è uscito ancora niente: appena risponde la frase si rifà
                # (una volta sola). Se qualche pezzo era già uscito non si ripete: si direbbe due volte.
                if not ripetuta and not tradotte and self._ollama_giu(e) and self._aspetta_ollama():
                    log.info("Ollama ora risponde: ritraduco la tua frase")
                    self._q_mio.put((t0, audio, True))
            finally:
                self._lavoro_mio = False
                self._forse_pronto()

    def _trattieni(self, frase: str, metrica: dict, originali: list[str] | None, dettaglio: str) -> None:
        if originali is not None:
            dettaglio = _t("nell'originale: {valore}; {dettaglio}", valore=', '.join(originali) or _t('nessuna cifra'), dettaglio=dettaglio)
        self._mostra_trattenuta(frase, metrica, self._originale_turno, dettaglio)

    def _mostra_trattenuta(self, frase: str, metrica: dict, originale: str, dettaglio: str) -> None:
        i = next(self._id)
        self._in_attesa[i] = (frase, metrica, originale, dettaglio)
        self.eventi.avviso_cifre(i, frase, dettaglio)

    def trattenute(self) -> list[tuple[str, dict, str, str]]:
        """Le frasi che aspettano Invia/Scarta, per passarle alla catena nuova dopo un riavvio."""
        return list(self._in_attesa.values())

    def riprendi_trattenute(self, voci: list[tuple[str, dict, str, str]]) -> None:
        """Prova 1.11.98: salvando le Impostazioni con una scheda di conferma aperta la scheda spariva e la frase
        non era né mandata né scartata. Ora la catena nuova la rimostra, con un numero suo."""
        for frase, metrica, originale, dettaglio in voci:
            self._mostra_trattenuta(frase, metrica, originale, dettaglio)

    def _termini_ammessi(self) -> list[str]:
        termini = getattr(self.traduttore, "termini", "") or ""
        return [t for t in termini.split(",")] if isinstance(termini, str) else list(termini)

    def _rilascia(self, frasi: list[str], originale: str, metrica: dict) -> None:
        for frase in frasi:
            self.eventi.frase_mia(frase, originale)
            self._q_sintesi.put((frase, metrica))

    # ---- voce ----
    def _lavora_sintesi(self) -> None:
        while (voce := self._q_sintesi.get()) is not _FINE:
            frase, metrica = voce
            self._sintetizzo = True
            try:
                self.eventi.stato("sintesi")
                lingua = metrica.get("lingua", self.imp.lingua_interlocutore)
                if self._riservata_per_la_voce_cloud(frase) or (self._voce_principale_ko and self.sintesi_riserva):
                    audio, sr = self.sintesi_riserva.sintetizza(frase, lingua)
                else:
                    try:
                        audio, sr = self.sintesi.sintetizza(frase, lingua)
                    except Exception as e:  # noqa: BLE001
                        if not self.sintesi_riserva:
                            raise
                        if not isinstance(e, VoceAssente):
                            self._avvisa_voce_principale(e)
                        audio, sr = self.sintesi_riserva.sintetizza(frase, lingua)
                self._q_audio.put((audio, sr, metrica))
            except VoceAssente:
                self._avvisa_senza_voce(lingua)
            except Exception as e:  # noqa: BLE001
                self._errore("voce", e)
            finally:
                self._sintetizzo = False
            self._forse_pronto()

    _voce_principale_ko = False

    def _avvisa_voce_principale(self, e: Exception) -> None:
        """Prova 1.12.1 sul portatile: la chiave ElevenLabs poteva leggere le voci ma non sintetizzarle («401
        missing_permissions») e ogni frase diceva solo «ErroreElevenLabs». Ora si dice cosa fare; con la chiave
        sbagliata o senza permesso non si riprova a ogni frase (tempo perso): si resta sulla voce di riserva."""
        from .sintesi_vocale_motori import ErroreElevenLabs
        if isinstance(e, ErroreElevenLabs) and e.tipo in ("permesso", "chiave", "id_chiave"):
            self._voce_principale_ko = True
            if e.tipo == "permesso":
                testo = _t("La chiave ElevenLabs non ha il permesso «Text to Speech»: su elevenlabs.io, API Keys, modifica la chiave e attivalo, poi riavvia Call Bridge Translator. Intanto parlo con la voce locale.")
            else:
                testo = _t("ElevenLabs rifiuta la chiave: inseriscila di nuovo in Impostazioni, Voce, poi riavvia Call Bridge Translator. Intanto parlo con la voce locale.")
            log.warning("voce ElevenLabs spenta fino al riavvio: %s", e)
            self.eventi.errore(testo)
            return
        if isinstance(e, ErroreElevenLabs) and e.tipo == "limite":
            self.eventi.avviso(_t("ElevenLabs: crediti finiti o troppe richieste. Per questa frase uso la voce locale."))
            return
        self.eventi.avviso(_t('Voce principale non disponibile ({name__}): uso la voce di riserva', name__=type(e).__name__))

    def _riservata_per_la_voce_cloud(self, frase: str) -> bool:
        """True se la frase va detta con la voce LOCALE invece che col clone cloud (revisione di sicurezza A1).

        La voce cloud (ElevenLabs) deve pronunciare i valori veri, quindi non si può mascherare: una frase con IP,
        nomi di host, utenti, email, hash, percorsi o termini !riservati non le si manda proprio. Vale finché
        «Maschera … prima di inviarli al cloud» è acceso (di serie) e c'è una voce locale di riserva."""
        if not (getattr(self.sintesi, "cloud", False) and self.imp.maschera_dati_sensibili and self.sintesi_riserva
                and not getattr(self.sintesi_riserva, "cloud", False)):
            return False
        if not self.mascheratore.maschera(frase).mappa:
            return False
        log.info("frase con dati da proteggere: detta con la voce locale, non con la voce cloud")
        if not self._avvisato_voce_locale:
            self._avvisato_voce_locale = True
            self.eventi.avviso(_t("Frase con dati riservati (IP, host, nomi protetti…): l'ho detta con la voce locale, "
                               "non con la voce clonata cloud, che li riceverebbe in chiaro."))
        return True

    def _lavora_riproduzione(self) -> None:
        while (voce := self._q_audio.get()) is not _FINE:
            audio, sr, metrica = voce
            if "primo_audio" not in metrica:
                metrica["primo_audio"] = _ms(metrica["t0"])
                tempi = {k: v for k, v in metrica.items() if k not in ("t0", "lingua")}
                self.eventi.latenza(tempi)
                _registra_tempi("tu", tempi)
            self.eventi.stato("riproduzione")
            self._riproduco = True
            try:
                self.riproduci(audio, sr)
            except Exception as e:  # noqa: BLE001
                self._errore("riproduzione", e)
            finally:
                self._riproduco = False
            self._forse_pronto()

    def _ollama_giu(self, e: Exception) -> bool:
        return bool(getattr(self.traduttore, "indirizzo", None)) and isinstance(
            e, (urllib.error.URLError, ConnectionError, TimeoutError))

    def _aspetta_ollama(self, limite: float = OLLAMA_ATTESA_S) -> bool:
        """Dopo un avvio di Ollama: aspetta che risponda (al massimo `limite` secondi), per ritradurre la frase
        che l'ha fatto scoprire spento. Prima quella frase andava persa."""
        from .traduzione_motori import modelli_ollama
        fine = time.monotonic() + limite
        while time.monotonic() < fine and not self._chiudendo:
            try:
                modelli_ollama(self.traduttore.indirizzo, timeout=2.0)
                return True
            except Exception:  # noqa: BLE001 - qualunque risposta storta vale «non ancora»: mai fermare la corsia
                time.sleep(1.0)
        return False

    def _errore(self, dove: str, e: Exception) -> None:
        from .traduzione_motori import ModelloCheRagiona, RispostaDiServizio
        from .verifica_ollama import ModelloManomesso, testo_modello_bloccato
        if isinstance(e, ModelloManomesso):
            # Il modello non è quello originale: la frase non esce e la barra lo dice in rosso, ogni 30 s, finché
            # non si rimette a posto (Configura Call Bridge Translator, «Riscarica»).
            log.warning("traduzione bloccata: %s", e)
            if time.monotonic() - self._ultimo_avviso_ollama > 30:
                self._ultimo_avviso_ollama = time.monotonic()
                blocco = getattr(self.eventi, "blocco", None)
                if callable(blocco):   # stato rosso e finestra col rimedio (anche se all'avvio Ollama era spento)
                    blocco(testo_modello_bloccato(e.modello, e.esito), e.esito.stato)
                else:
                    self.eventi.errore(testo_modello_bloccato(e.modello, e.esito))
            return
        if isinstance(e, RispostaDiServizio):
            # «I don't understand.», «(No translation provided…)»: frasi del modello, non della persona. Non escono.
            log.warning("traduzione scartata: %s", e)
            return
        if isinstance(e, ModelloCheRagiona):
            # La frase non esce (meglio niente che un ragionamento in inglese nella call), la barra resta pronta.
            # Durante la call non si cambia e non si scarica MAI un modello da soli: dopo qualche frase scartata di
            # fila un avviso fisso lo dice (vb/modello_senza_ragionamento), e il modello lo sceglie chi usa l'app.
            log.warning("traduzione scartata: %s", e)
            correttore = getattr(self, "correttore_modello", None)
            if correttore is not None:
                correttore.ragiona(e.modello)
                return
            if time.monotonic() - self._ultimo_avviso_ollama > 30:
                self._ultimo_avviso_ollama = time.monotonic()
                self.eventi.errore(_t("Il modello {modello} scrive il suo ragionamento invece della traduzione. In Impostazioni, Motori, Traduzione scegli {consigliato}, oppure riapri Configura Call Bridge Translator.", modello=e.modello, consigliato=MODELLO_SENZA_RAGIONAMENTO))
            return
        indirizzo = getattr(self.traduttore, "indirizzo", None)
        if indirizzo and isinstance(e, (urllib.error.URLError, ConnectionError, TimeoutError)):
            # Ollama spento o bloccato (Traceback dell'11/12 sulla 1.9): un messaggio che dice cosa fare, una volta
            # ogni 30 s, e nessuno stato «errore» che resti appeso: appena Ollama risponde si riparte da soli.
            log.warning("traduzione non riuscita, Ollama non risponde su %s: %s", indirizzo, e)
            if time.monotonic() - self._ultimo_avviso_ollama > 30:
                self._ultimo_avviso_ollama = time.monotonic()
                if _ollama_su_questo_pc(indirizzo) and _avvia_ollama_nascosto():
                    # Non «Ollama» dal menu Start: apre l'app con la finestra di chat. Si avvia il solo motore,
                    # senza finestre, come fa la configurazione.
                    log.info("Ollama spento: lo avvio senza finestre")
                    self.eventi.errore(_t("Traduzione non disponibile: Ollama era spento, lo sto avviando. "
                                       "Riparte da sola appena risponde."))
                else:
                    self.eventi.errore(_t('Traduzione non disponibile: Ollama non risponde ({indirizzo}). Riparte da sola appena risponde.', indirizzo=indirizzo))
            return
        from .traduttori_cloud import ErroreTraduttoreCloud
        if isinstance(e, ErroreTraduttoreCloud):
            # Chiave sbagliata, credito finito, lingua non tradotta: un messaggio che dice cosa fare, ogni 30 s.
            log.warning("traduzione cloud non riuscita: %s", e)
            if time.monotonic() - self._ultimo_avviso_ollama > 30:
                self._ultimo_avviso_ollama = time.monotonic()
                self.eventi.errore(str(e))
            return
        log.exception("errore nella corsia %s", dove)
        self.eventi.errore(f"{dove}: {type(e).__name__}: {e}"[:200])
        self.eventi.stato("errore")
