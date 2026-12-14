"""Cancellazione dell'eco sul microfono (per chi usa le casse invece delle cuffie).

Il problema: con le casse, il microfono sente anche la call. Tenendo premuto il tasto mentre l'altro parla, Whisper
trascriverebbe la sua voce come se fosse tua e Call Bridge Translator la tradurrebbe e la direbbe nella call.

Come si toglie: sappiamo esattamente cosa suonano le casse, perché lo catturiamo già (il loopback della call, la
corsia «loro»). Un filtro adattivo impara come quel suono arriva al microfono (ritardo, eco della stanza, volume)
e lo sottrae. È un filtro NLMS a blocchi nel dominio della frequenza, partizionato (PBFDAF): copre fino a
LUNGHEZZA_S di eco con poco calcolo. Mentre parli anche tu (doppio parlato) il filtro smette di imparare, così
non impara a cancellare la tua voce.

Lavora a 16 kHz sulla strada verso Whisper. La voce dal vivo che va nella call (Diretta) non passa da qui:
Zoom, Teams e Meet hanno già la loro cancellazione dell'eco su quello che ricevono.
"""
from __future__ import annotations

import threading
import time
from collections import deque

import numpy as np

FREQ = 16000
BLOCCO = 256                 # campioni per passo (16 ms)
LUNGHEZZA_S = 0.256          # eco coperta: 256 ms (ritardo del dispositivo + stanza)
GUADAGNO_MIN = 0.1           # il residuo d'eco si abbassa al massimo di 20 dB
SOVRASOTTRAZIONE = 2.0
PASSO = 0.8                  # velocità di apprendimento (NLMS normalizzato)
FERMO_MAX = 94                # passi (1,5 s) di fermo al massimo
RIFERIMENTO_MAX_S = 2.0      # quanto riferimento si tiene
MARGINE_S = 0.032            # il riferimento si legge 32 ms «avanti»: copre l'eco che arriva prima del previsto
# Il microfono si tiene indietro di 120 ms: la cattura arriva a pacchetti da 50 ms, e il pezzo di riferimento
# che serve deve essere già arrivato (50 ms di pacchetto + 32 di margine + 24 di tolleranza + tremolio).
ATTESA_S = 0.120
SALTO_MAX_S = 0.1            # oltre questo scarto la stima dei tempi riparte da capo (loopback ripartito)
TOLLERANZA = 384             # campioni (24 ms) di scarto lasciati stare: tremolio dei pacchetti e orologi diversi


class CancellatoreEco:
    def __init__(self, freq: int = FREQ, blocco: int = BLOCCO, lunghezza_s: float = LUNGHEZZA_S):
        self.n = blocco
        self.parti = max(1, int(round(lunghezza_s * freq / blocco)))
        self._pesi = np.zeros((self.parti, self.n + 1), np.complex128)
        self._storia = np.zeros((self.parti, self.n + 1), np.complex128)   # spettri del riferimento, il più recente in [0]
        self._rif_prec = np.zeros(self.n, np.float64)
        self._potenza = np.full(self.n + 1, 1e-6)
        self._freq = freq
        self._anello = np.zeros(int(RIFERIMENTO_MAX_S * freq))
        self._rif_tot = 0                 # campioni di riferimento arrivati da sempre
        self._rif_ora: float | None = None
        self._mic_tot = 0                 # campioni di microfono elaborati da sempre
        self._mic_arrivati = 0            # campioni di microfono arrivati da sempre
        self._scarto: float | None = None
        self._rif_pos: int | None = None
        self.riallineamenti = 0
        self._margine = int(MARGINE_S * freq)
        self._attesa = int(ATTESA_S * freq)
        self._mic_resto = np.zeros(0, np.float64)
        # Ritardo fisso: l'attesa più un passo. Fisso vuol dire niente zeri in mezzo alla voce.
        self._uscita: deque[np.ndarray] = deque([np.zeros(int(ATTESA_S * freq) + self.n)])
        self._lock = threading.Lock()
        self._erle = 1.0
        z = np.zeros(self.n)
        self._e_prec, self._y_prec, self._d_prec, self._ola = z, z.copy(), z.copy(), z.copy()
        self._finestra = np.sqrt(np.hanning(2 * self.n + 1)[:-1])    # radice di Hann: somma perfetta a metà
        self._pe = np.zeros(self.n + 1)
        self._py = np.zeros(self.n + 1)
        self._erle_f = np.ones(self.n + 1)
        self._g = np.ones(self.n + 1)
        self._fermo = 0

    @property
    def ritardo_s(self) -> float:
        return (self._attesa + 2 * self.n) / self._freq

    # ---- riferimento: quello che suonano le casse (thread della corsia «loro»)
    #
    # Microfono e loopback arrivano da due thread diversi, a pacchetti, con ritardi che cambiano. Se si prendesse
    # il riferimento «in coda», un pacchetto in ritardo sposterebbe per sempre l'allineamento. Qui invece ogni
    # campione ha una posizione assoluta e si legge per orologio: il pezzo di riferimento che suonava quando il
    # microfono registrava (meno un margine, perché l'eco arriva sempre dopo il suono).
    def riferimento(self, blocco: np.ndarray, adesso: float | None = None) -> None:
        dati = np.asarray(blocco, np.float64).ravel()
        if not len(dati):
            return
        with self._lock:
            pos = self._rif_tot % len(self._anello)
            fine = min(len(dati), len(self._anello) - pos)
            self._anello[pos:pos + fine] = dati[:fine]
            if fine < len(dati):
                self._anello[:len(dati) - fine] = dati[fine:]
            self._rif_tot += len(dati)
            self._rif_ora = time.monotonic() if adesso is None else adesso

    def _leggi_riferimento(self, da: int, n: int) -> np.ndarray:
        """Campioni assoluti [da, da+n) del riferimento: zero dove non sono ancora arrivati o sono troppo vecchi."""
        out = np.zeros(n)
        with self._lock:
            inizio, fine = max(da, self._rif_tot - len(self._anello)), min(da + n, self._rif_tot)
            if fine > inizio:
                L = len(self._anello)
                a, b = inizio % L, (fine - 1) % L + 1
                pezzo = self._anello[a:b] if a < b else np.concatenate([self._anello[a:], self._anello[:b]])
                out[inizio - da:fine - da] = pezzo
        return out

    def _posizione_riferimento(self, adesso: float) -> int:
        """Dove leggere il riferimento per il prossimo passo del microfono."""
        with self._lock:
            if self._rif_ora is None:
                return self._mic_tot
            # Campione di riferimento che sta suonando «adesso» (si va avanti col tempo anche quando il loopback
            # tace, cioè non manda pacchetti) meno i campioni di microfono già arrivati.
            grezzo = self._rif_tot + (adesso - self._rif_ora) * self._freq - self._mic_arrivati
        if self._scarto is None or abs(grezzo - self._scarto) > SALTO_MAX_S * self._freq:
            if self._scarto is not None:
                self._reimpara()
            self._scarto = grezzo          # primo giro, o il loopback è ripartito: ci si riallinea subito
            self._rif_pos = None
        else:
            self._scarto += 0.01 * (grezzo - self._scarto)   # tremolio dei pacchetti: media lenta
        obiettivo = int(round(self._mic_tot + self._scarto)) + self._margine
        # Il riferimento si legge di seguito, senza salti: anche un solo campione saltato o ripetuto sposta l'eco
        # e il filtro deve reimparare. Gli orologi di casse e microfono non vanno mai alla stessa velocità (qualche
        # decina di parti per milione): il filtro segue da solo il lento scivolare, e solo quando lo scarto supera
        # TOLLERANZA (minuti, di solito) ci si riallinea di colpo e il filtro reimpara in un paio di secondi.
        if self._rif_pos is None or abs(obiettivo - self._rif_pos) > TOLLERANZA:
            if self._rif_pos is not None:
                self._reimpara()
            self._rif_pos = obiettivo
        pos = self._rif_pos
        self._rif_pos += self.n
        return pos

    # ---- microfono (thread della corsia «mio»)
    def elabora(self, blocco: np.ndarray, adesso: float | None = None) -> np.ndarray:
        """Il blocco del microfono senza l'eco delle casse (stessa lunghezza, float32).

        Si lavora a passi fissi di BLOCCO campioni; l'uscita è in ritardo costante di ATTESA_S più due passi (152 ms):
        chi usa il risultato col tasto per parlare deve aspettare `ritardo_s` dopo il rilascio."""
        entra = np.asarray(blocco, np.float64).ravel()
        adesso = time.monotonic() if adesso is None else adesso
        self._mic_arrivati += len(entra)
        mic = np.concatenate([self._mic_resto, entra])
        i = 0
        while i + self.n + self._attesa <= len(mic):
            self._uscita.append(self._passo(mic[i:i + self.n], adesso))
            i += self.n
        self._mic_resto = mic[i:]
        return self._prendi_uscita(len(entra)).astype(np.float32)

    def _prendi_uscita(self, n: int) -> np.ndarray:
        pezzi, presi = [], 0
        while presi < n and self._uscita:
            p = self._uscita[0]
            serve = n - presi
            if len(p) <= serve:
                pezzi.append(self._uscita.popleft())
                presi += len(p)
            else:
                pezzi.append(p[:serve])
                self._uscita[0] = p[serve:]
                presi += serve
        return np.concatenate(pezzi)

    def _passo(self, mic: np.ndarray, adesso: float) -> np.ndarray:
        n = self.n
        rif = self._leggi_riferimento(self._posizione_riferimento(adesso), n)
        self._mic_tot += n
        x = np.fft.rfft(np.concatenate([self._rif_prec, rif]))
        self._rif_prec = rif
        self._storia = np.roll(self._storia, 1, axis=0)
        self._storia[0] = x
        stima = np.fft.irfft((self._pesi * self._storia).sum(axis=0))[n:]
        errore = mic - stima
        # Potenza del riferimento per frequenza, media lenta. Sale subito se il suono cresce (niente passi enormi
        # all'inizio di una frase), scende piano.
        self._potenza = np.maximum(0.9 * self._potenza + 0.1 * np.abs(x) ** 2, np.abs(x) ** 2 * 0.5)
        energia_rif = float(rif @ rif)
        doppio = False
        if energia_rif > 1e-8:
            passo = PASSO
            # Doppio parlato (tu e le casse insieme): non si impara, altrimenti il filtro imparerebbe a togliere
            # la tua voce.
            doppio = self._doppio_parlato(mic, errore)
            if doppio:
                self._fermo += 1
                # Fermo troppo a lungo: più probabile che sia cambiata la stanza (ti sei spostato) che tu stia
                # parlando ininterrottamente. Si riprende a imparare, piano.
                passo = 0.0 if self._fermo < FERMO_MAX else PASSO / 4
            else:
                self._fermo = 0
            if passo:
                e = np.fft.rfft(np.concatenate([np.zeros(n), errore]))
                aggiorna = (passo / self.parti) * e / (self._potenza + self._potenza.mean() * 1e-3 + 1e-9)
                for k in range(self.parti):
                    g = np.fft.irfft(np.conj(self._storia[k]) * aggiorna)
                    g[n:] = 0.0                      # vincolo: il filtro resta causale (lunghezza di un blocco)
                    self._pesi[k] += np.fft.rfft(g)
        return self._togli_residuo(mic, stima, errore, attivo=energia_rif > 1e-8, doppio=doppio)

    def _togli_residuo(self, mic: np.ndarray, stima: np.ndarray, errore: np.ndarray, attivo: bool,
                       doppio: bool) -> np.ndarray:
        """Secondo stadio: il filtro toglie quasi tutto ma non tutto (stanza che cambia, orologi di casse e
        microfono non identici). Quello che resta si abbassa frequenza per frequenza dove l'eco stimato domina e la
        tua voce no: nelle pause tue resta un filo d'eco a -20 dB, quando parli la tua voce passa intera.
        Finestre sovrapposte a metà (si aggiunge un passo di ritardo, già contato in `ritardo_s`)."""
        n = self.n
        trama_e = np.concatenate([self._e_prec, errore])
        trama_y = np.concatenate([self._y_prec, stima])
        trama_d = np.concatenate([self._d_prec, mic])
        self._e_prec, self._y_prec, self._d_prec = errore, stima, mic
        E = np.fft.rfft(self._finestra * trama_e)
        pe = np.abs(E) ** 2
        py = np.abs(np.fft.rfft(self._finestra * trama_y)) ** 2
        pd = np.abs(np.fft.rfft(self._finestra * trama_d)) ** 2
        self._pe = 0.7 * self._pe + 0.3 * pe
        self._py = 0.7 * self._py + 0.3 * py
        if attivo and not doppio:   # quanto eco toglie il filtro, frequenza per frequenza (solo mentre parla la call)
            self._erle_f = np.clip(0.95 * self._erle_f + 0.05 * pd / (pe + 1e-12), 1.0, 1e3)
        residuo = SOVRASOTTRAZIONE * self._py / self._erle_f
        guadagno = np.clip(1.0 - residuo / (self._pe + 1e-12), GUADAGNO_MIN, 1.0)
        # Il guadagno sale subito (la tua voce non perde l'attacco) e scende piano (niente gorgoglii).
        self._g = np.where(guadagno > self._g, guadagno, 0.6 * self._g + 0.4 * guadagno)
        trama = np.fft.irfft(E * self._g) * self._finestra
        uscita = self._ola + trama[:n]
        self._ola = trama[n:]
        return uscita

    def _reimpara(self) -> None:
        """Riallineamento: l'eco ora arriva con un altro ritardo e il filtro deve reimparare. Non va scambiato per
        doppio parlato, altrimenti resterebbe fermo proprio quando deve imparare."""
        self.riallineamenti += 1
        self._erle, self._fermo = 1.0, 0
        self._erle_f[:] = 1.0

    def _doppio_parlato(self, mic: np.ndarray, errore: np.ndarray) -> bool:
        """Parli anche tu? Si guarda quanto eco il filtro riesce a togliere (ERLE, media lenta). Quando ha imparato
        bene (oltre 6 dB) e all'improvviso in un passo resta molto più del solito, è la tua voce: non si impara.
        Finché non ha imparato, si impara sempre."""
        em, ee = float(mic @ mic) + 1e-12, float(errore @ errore) + 1e-12
        rapporto = em / ee
        if self._erle < 4.0:
            self._erle = 0.98 * self._erle + 0.02 * min(rapporto, 1e4)
            return False
        if rapporto * 4.0 < self._erle:     # tolto molto meno del solito: c'è un'altra voce
            return True
        self._erle = 0.98 * self._erle + 0.02 * min(rapporto, 1e4)
        return False
