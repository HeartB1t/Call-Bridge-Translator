"""Audio di Windows con la libreria soundcard (WASAPI).

- Loopback: registra ciò che esce dalle tue cuffie/casse (la voce degli altri in Zoom/Teams), senza driver.
- Modalità interprete: la call si cattura invece dal secondo cavo virtuale ("Hi-Fi Cable Output") come microfono, e in
  cuffia va il mixer di interprete_cuffie.py (voce italiana + originale a volume basso).
- Microfono: sempre aperto mentre l'app è attiva, così il push-to-talk ha subito il pre-roll.
- Microfono virtuale: suona la voce tradotta su "CABLE Input"; in Zoom/Teams scegli "CABLE Output" come microfono.
"""
from __future__ import annotations

import logging
import queue
import sys
import threading
import time
import warnings
from collections.abc import Callable

import numpy as np

from .cancellazione_eco import CancellatoreEco
from .cattura_processo import CATTURA_DOPO_IL_VOLUME, VOLUME_MINIMO, SorgenteProgramma, VolumeProgramma
from .cattura_processo import supportata as cattura_supportata
from .interprete_cuffie import FREQ_MIXER, MUTO, Mixer, MixerCuffie, problemi_instradamento
from .segmentatore_vad import FREQ
from .sintesi_vocale_motori import ricampiona
from .interfaccia import t as _t

log = logging.getLogger("voicebridge.audio")
FREQ_DISPOSITIVO = 48000
BLOCCO = FREQ_DISPOSITIVO // 20  # 50 ms: quanto si legge alla volta
# Buffer di WASAPI (in soundcard "blocksize" = durata del buffer). Prima era uguale al blocco letto, 50 ms:
# zero margine, e ogni ritardo del thread (GIL occupato da Whisper/Ollama, VM lenta) faceva perdere audio
# ("data discontinuity in recording"). Mezzo secondo di buffer non aggiunge latenza: si legge comunque ogni 50 ms.
BUFFER_WASAPI = FREQ_DISPOSITIVO // 2
MESSAGGIO_BUCO = "data discontinuity in recording"


class ContatoreBuchi:
    """Conta i buchi nella cattura invece di inondare la console: un riepilogo nel log ogni 30 s al massimo.

    Ogni buco dice DA DOVE viene (il thread che legge: «microfono», «call»…) e DI CHE TIPO è:
    - «wasapi»: Windows ha segnalato una discontinuità, cioè il nostro thread non ha letto in tempo;
    - «coda»: la coda verso il resto dell'app era piena (elaborazione ferma da 10 s).
    Prova sul PC (1.11.0): un lettore esterno con gli stessi parametri non ne ha nessuno, l'app circa uno al minuto
    anche col Muto: serve sapere quale thread e perché, non incolpare le cuffie."""

    def __init__(self, ogni: float = 30.0):
        self.totale = 0
        self.per_origine: dict[tuple[str, str], int] = {}
        self._dall_ultimo: dict[tuple[str, str], int] = {}
        self._ultimo = 0.0
        self._ogni = ogni
        self._lock = threading.Lock()

    def segnala(self, tipo: str = "wasapi", origine: str | None = None) -> None:
        chiave = (origine or threading.current_thread().name, tipo)
        with self._lock:
            self.totale += 1
            self.per_origine[chiave] = self.per_origine.get(chiave, 0) + 1
            self._dall_ultimo[chiave] = self._dall_ultimo.get(chiave, 0) + 1
            adesso = time.monotonic()
            if adesso - self._ultimo < self._ogni:
                return
            recenti, self._dall_ultimo, self._ultimo = self._dall_ultimo, {}, adesso
        dettaglio = ", ".join(f"{o}/{t}: {n}" for (o, t), n in sorted(recenti.items()))
        log.warning("cattura audio: buchi dall'ultimo avviso (%s), %d in tutto. «wasapi» = il lettore non ha letto "
                    "in tempo o il dispositivo ha saltato dati (anche un driver virtuale, per esempio Hi-Fi Cable: prova 1.11.90, "
                    "buchi solo su call-dal-cavo e visti anche da un lettore esterno); «coda» = elaborazione ferma.",
                    dettaglio, self.totale)


BUCHI = ContatoreBuchi()
_avvisi_agganciati = False


def aggancia_avvisi_soundcard() -> None:
    """Gli avvisi "data discontinuity" di soundcard finiscono nel contatore; tutti gli altri restano come sono."""
    global _avvisi_agganciati
    if _avvisi_agganciati:
        return
    _avvisi_agganciati = True
    originale = warnings.showwarning
    warnings.filterwarnings("always", message=MESSAGGIO_BUCO)  # ogni buco va contato, non solo il primo

    def mostra(messaggio, categoria, file, riga, flusso=None, testo=None):
        if MESSAGGIO_BUCO in str(messaggio):
            BUCHI.segnala()
            return
        originale(messaggio, categoria, file, riga, flusso, testo)

    warnings.showwarning = mostra


def priorita_audio() -> bool:
    """Il thread che legge l'audio passa nella classe «Pro Audio» di Windows (MMCSS), come fanno i programmi audio:
    il sistema lo fa girare prima degli altri quando il PC è carico. Non cambia niente sugli altri sistemi."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes
        avrt = ctypes.WinDLL("avrt", use_last_error=True)
        avrt.AvSetMmThreadCharacteristicsW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
        avrt.AvSetMmThreadCharacteristicsW.restype = wintypes.HANDLE
        indice = wintypes.DWORD(0)
        ok = bool(avrt.AvSetMmThreadCharacteristicsW("Pro Audio", ctypes.byref(indice)))
        if ok:
            log.info("cattura %s: priorità audio di Windows (MMCSS «Pro Audio») attiva", threading.current_thread().name)
        else:
            log.warning("cattura %s: priorità audio di Windows non ottenuta (errore %d)",
                        threading.current_thread().name, ctypes.get_last_error())
        return ok
    except Exception:  # noqa: BLE001 - solo un aiuto: senza, si cattura come prima
        log.warning("cattura %s: priorità audio di Windows non disponibile", threading.current_thread().name)
        return False


def _sc():
    import soundcard
    from .compat_soundcard_wasapi import installa
    installa()  # dispositivi con mix format non esteso (es. Jabra Link 370): vedi il modulo
    return soundcard


class MicrofonoAssente(RuntimeError):
    """Windows non ha nessun microfono (prova del setup in Windows Sandbox: «Error 0x80070490»)."""


def _trova(elenco, nome: str):
    if not nome:
        return None
    nome = nome.lower()
    for d in elenco:
        if d.name.lower() == nome:
            return d
    for d in elenco:
        if nome in d.name.lower() or d.name.lower() in nome:
            return d
    # Cavo VB-Audio salvato con un altro nome dello stesso capo: «CABLE Input (VB-Audio Virtual Cable)» (predefinito)
    # su un Windows che lo chiama «Altoparlanti (VB-Audio Virtual Cable)» (portatile, 12 dicembre). L'elenco è già
    # di una sola direzione (uscite o ingressi), quindi il driver tra parentesi basta.
    from .interprete_cuffie import cavo_virtuale
    cavo = cavo_virtuale(nome)
    if cavo:
        for d in elenco:
            if cavo_virtuale(d.name) == cavo:
                return d
    return None


def elenca_dispositivi() -> dict[str, list[str]]:
    sc = _sc()
    return {"microfoni": [m.name for m in sc.all_microphones()], "uscite": [s.name for s in sc.all_speakers()]}


def _mono(dati: np.ndarray) -> np.ndarray:
    return (dati.mean(axis=1) if dati.ndim > 1 else dati).astype(np.float32)


class _Registratore(threading.Thread):
    """Un thread legge e basta (così WASAPI non resta mai senza lettore); un secondo thread converte e passa
    l'audio al resto dell'app. Se l'elaborazione rallenta, si accumula nella coda invece di perdere audio.

    `on_grezzo` (modalità interprete) riceve ogni blocco appena letto, mono a 48 kHz, direttamente dal thread che
    legge: l'originale in cuffia non deve aspettare la coda né il ricampionamento a 16 kHz fatto per Whisper, e a
    16 kHz si sentirebbe "telefonico". Deve essere una funzione che non blocca (il mixer copia e basta)."""

    def __init__(self, sorgente, on_blocco: Callable[[np.ndarray], None], nome: str,
                 on_grezzo: Callable[[np.ndarray], None] | None = None):
        super().__init__(daemon=True, name=nome)
        self.sorgente, self.on_blocco, self.on_grezzo = sorgente, on_blocco, on_grezzo
        self._ferma = threading.Event()
        self._coda: queue.Queue = queue.Queue(maxsize=200)  # 10 s di audio
        self._elabora = threading.Thread(target=self._consegna, daemon=True, name=f"{nome}-elabora")

    def run(self) -> None:
        aggancia_avvisi_soundcard()
        try:
            import pythoncom  # COM per thread su Windows (WASAPI)
            pythoncom.CoInitialize()
        except ImportError:
            pass
        self._elabora.start()
        priorita_audio()
        try:
            with self.sorgente.recorder(samplerate=FREQ_DISPOSITIVO, blocksize=BUFFER_WASAPI) as rec:
                while not self._ferma.is_set():
                    dati = rec.record(numframes=BLOCCO)
                    if self.on_grezzo is not None:
                        self._passa_grezzo(dati)
                    try:
                        self._coda.put_nowait(dati)
                    except queue.Full:  # elaborazione bloccata da 10 s: si butta il blocco invece di fermarsi
                        BUCHI.segnala("coda")
        except Exception:  # noqa: BLE001
            log.exception("cattura %s interrotta", self.name)
        finally:
            self._coda.put(None)

    def _passa_grezzo(self, dati: np.ndarray) -> None:
        try:
            self.on_grezzo(_mono(dati))
        except Exception:  # noqa: BLE001 - la cattura per Whisper deve continuare comunque
            log.exception("passaggio dell'originale alle cuffie (%s): lo spengo", self.name)
            self.on_grezzo = None

    def _consegna(self) -> None:
        while (dati := self._coda.get()) is not None:
            if self._ferma.is_set():
                continue  # in chiusura: il resto dell'app (ponte Qt compreso) può essere già distrutto
            try:
                self.on_blocco(ricampiona(_mono(dati), FREQ_DISPOSITIVO, FREQ))
            except Exception:  # noqa: BLE001
                log.exception("elaborazione audio %s", self.name)

    def ferma(self) -> None:
        self._ferma.set()


class AudioWindows:
    """Dispositivi e thread audio. Con `nome_cattura_loro` (anche vuoto) al posto di None si è in modalità
    interprete: la call arriva dal secondo cavo e in cuffia suona il mixer."""

    def __init__(self, nome_microfono: str, nome_uscita_chiamata: str, nome_microfono_virtuale: str,
                 nome_cattura_loro: str | None = None, nome_cuffie: str = "", volume_originale: int = 20,
                 voce_diretta: bool = False, sottofondo: float = 0.0, cancella_eco: bool = False,
                 cattura_programma: bool = False, programma_call: str = "",
                 supporto: Callable[[], bool] | None = None):
        sc = _sc()
        self.interprete = nome_cattura_loro is not None
        # Cattura dal programma della call (1.12, a scelta): al posto del secondo cavo (interprete) o del loopback
        # dell'intera uscita. Se Windows non la supporta si resta come prima, e lo si dice.
        self.avvisi: list[str] = []
        self.programma: SorgenteProgramma | None = None
        self._volume_programma: VolumeProgramma | None = None
        if cattura_programma:
            if (supporto or cattura_supportata)():
                self.programma = SorgenteProgramma(programma_call)
            else:
                log.warning("cattura per programma non supportata da questo Windows: resto sul %s",
                            "secondo cavo" if self.interprete else "loopback dell'uscita")
                self.avvisi.append(
                    _t("Questo Windows non sa catturare l'audio di un solo programma (serve Windows 10 2004 o più "
                       "recente): uso il secondo cavo, come prima.") if self.interprete else
                    _t("Questo Windows non sa catturare l'audio di un solo programma (serve Windows 10 2004 o più "
                       "recente): uso tutto l'audio dell'uscita, come prima."))
        self.on_errore: Callable[[str], None] | None = None
        self.mixer: Mixer | None = None
        self._cuffie_thread: MixerCuffie | None = None
        self.microfono = _trova(sc.all_microphones(), nome_microfono)
        if self.microfono is None:
            try:
                self.microfono = sc.default_microphone()
            except Exception as e:  # noqa: BLE001 - WASAPI senza microfono: "Error 0x80070490" (elemento non trovato)
                raise MicrofonoAssente(str(e)) from e
            if self.microfono is None:
                raise MicrofonoAssente(_t("nessun microfono predefinito"))
        self.virtuale = _trova(sc.all_speakers(), nome_microfono_virtuale)
        # Senza il primo cavo (per esempio installato ma in attesa del riavvio) si parte lo stesso: sottotitoli
        # e traduzione funzionano, solo la tua voce tradotta non va nella call. Prima la barra si fermava.
        self.senza_cavo = self.virtuale is None
        if self.senza_cavo:
            log.warning("microfono virtuale %r non trovato: parto senza voce nella call", nome_microfono_virtuale)
        if self.interprete:
            self.cuffie = _trova(sc.all_speakers(), nome_cuffie)
            if self.cuffie is None:
                if nome_cuffie:
                    log.warning("cuffie impostate non trovate: uso l'uscita predefinita di sistema")
                self.cuffie = sc.default_speaker()
            if self.programma is not None:
                # La call la suona il suo programma direttamente in cuffia (in Zoom: altoparlante = le cuffie);
                # Call Bridge Translator abbassa solo quel programma al volume dell'originale e mette sopra la traduzione.
                self.loopback = self.programma
                self._volume_programma = VolumeProgramma()
                livello = volume_originale / 100
                if CATTURA_DOPO_IL_VOLUME:
                    # La cattura sente Zoom già abbassato: si compensa, e a zero non si scende mai.
                    livello = max(livello, VOLUME_MINIMO)
                    self.programma.guadagno = 1.0 / livello

                def abbassa(processo, volume=self._volume_programma):
                    n = volume.imposta(processo.pid, livello)
                    log.info("volume di %s nel mixer di Windows al %d %% (%d sessioni)", processo.nome,
                             round(livello * 100), n)

                self.programma.on_agganciato = abbassa
                self.programma.on_staccato = self._volume_programma.rimetti
                self.programma.on_ancora = lambda processo, volume=self._volume_programma: volume.imposta(
                    processo.pid, livello)
                problemi = [p for p in problemi_instradamento(
                    "", True, self.virtuale.name if self.virtuale is not None else "", self.cuffie.name)]
            else:
                # Niente ripiego sul microfono predefinito: tradurrebbe la tua voce al posto della call.
                self.loopback = _trova(sc.all_microphones(), nome_cattura_loro)
                problemi = problemi_instradamento(
                    self.loopback.name if self.loopback is not None else nome_cattura_loro, self.loopback is not None,
                    self.virtuale.name if self.virtuale is not None else "", self.cuffie.name)
            if problemi:
                raise RuntimeError(_t("Modalità interprete: ") + problemi[0])
            self.mixer = Mixer(volume_originale / 100)
        else:
            uscita = _trova(sc.all_speakers(), nome_uscita_chiamata) or sc.default_speaker()
            self.loopback = (self.programma if self.programma is not None
                             else sc.get_microphone(id=str(uscita.name), include_loopback=True))
            if self.virtuale is not None and self.virtuale.name == uscita.name:
                raise RuntimeError(_t("Il microfono virtuale non può coincidere con l'uscita della chiamata (eco)"))
        if self._volume_programma is None and sys.platform == "win32":
            # Una volta precedente si era chiusa male con la call abbassata nel mixer: la si rimette com'era.
            VolumeProgramma().ripristina_dal_ricordo()
        # Cancellazione dell'eco (per chi usa le casse): il riferimento è quello che suonano davvero le casse.
        # Senza interprete è la call stessa (il loopback che già catturiamo); con l'interprete in cuffia suona il
        # mixer (originale + voce tradotta), quindi si cattura in loopback l'uscita delle cuffie.
        self.eco: CancellatoreEco | None = None
        self._riferimento_eco = None
        if cancella_eco:
            self.eco = CancellatoreEco()
            if self.interprete:
                try:
                    self._riferimento_eco = sc.get_microphone(id=str(self.cuffie.name), include_loopback=True)
                except Exception:  # noqa: BLE001 - senza riferimento il filtro non può lavorare: si parte senza
                    log.exception("cancellazione dell'eco: loopback delle cuffie non disponibile, la spengo")
                    self.eco = None
        self._thread: list[_Registratore] = []
        self._lock_riproduzione = threading.Lock()
        # Microfono virtuale come mixer (dalla 1.9.0; dalla 1.10 sempre, così la voce diretta si accende e spegne
        # dalla barra senza riaprire l'audio): la tua voce dal vivo (diretta, o in sottofondo) + la voce tradotta,
        # su un flusso continuo verso «CABLE Input». Con voce diretta e sottofondo spenti dal vivo non passa niente.
        self.mixer_cavo: Mixer | None = None
        self._cavo_thread: MixerCuffie | None = None
        if self.virtuale is not None:
            self.mixer_cavo = Mixer(1.0, ducking=sottofondo, riposo=1.0 if voce_diretta else 0.0)

    @property
    def ritardo_mio_s(self) -> float:
        """Di quanto arriva in ritardo il microfono (la cancellazione dell'eco aspetta l'audio delle casse)."""
        return self.eco.ritardo_s if self.eco is not None else 0.0

    def avvia(self, on_loro: Callable[[np.ndarray], None], on_mio: Callable[[np.ndarray], None]) -> None:
        dal_microfono = None
        eco = self.eco
        if eco is not None:
            per_whisper = on_mio

            def on_mio(blocco: np.ndarray) -> None:
                per_whisper(eco.elabora(blocco))

            if not self.interprete:
                alla_pipeline = on_loro

                def on_loro(blocco: np.ndarray) -> None:
                    eco.riferimento(blocco)
                    alla_pipeline(blocco)
        if self.mixer_cavo is not None:
            self._cavo_thread = MixerCuffie(self.virtuale, self.mixer_cavo, self._errore_cuffie, nome="microfono-virtuale",
                                           verso_call=True)
            self._cavo_thread.start()
            dal_microfono = self.mixer_cavo.aggiungi_originale
        if self.interprete:
            self._cuffie_thread = MixerCuffie(self.cuffie, self.mixer, self._errore_cuffie)
            self._cuffie_thread.start()
            if self.programma is not None:
                # L'originale in cuffia lo suona già il programma della call: nel mixer solo la traduzione.
                loro = _Registratore(self.loopback, on_loro, "call-dal-programma")
            else:
                loro = _Registratore(self.loopback, on_loro, "call-dal-cavo", on_grezzo=self.mixer.aggiungi_originale)
        else:
            loro = _Registratore(self.loopback, on_loro,
                                 "call-dal-programma" if self.programma is not None else "loopback")
        self._thread = [loro, _Registratore(self.microfono, on_mio, "microfono", on_grezzo=dal_microfono)]
        if eco is not None and self._riferimento_eco is not None:
            self._thread.append(_Registratore(self._riferimento_eco, eco.riferimento, "eco-casse"))
        if eco is not None:
            log.info("cancellazione dell'eco accesa (riferimento: %s)", "cuffie in loopback" if self.interprete
                     else "la call")
        for t in self._thread:
            t.start()

    def _errore_cuffie(self, testo: str) -> None:
        if self.on_errore:
            self.on_errore(testo)

    def imposta_voce_diretta(self, accesa: bool) -> None:
        """Dall'interruttore sulla barra: la voce dal vivo sale o scende con la rampa del mixer, senza clic."""
        if self.mixer_cavo is not None:
            self.mixer_cavo.riposo = 1.0 if accesa else 0.0

    def imposta_sottofondo(self, livello: float) -> None:
        """0 = col tasto (e mentre parla la traduzione) la tua voce dal vivo tace; 0,2 = resta al 20 %."""
        if self.mixer_cavo is not None:
            self.mixer_cavo.ducking = min(max(float(livello), 0.0), 1.0)

    def tasto(self, premuto: bool) -> None:
        """Col tasto premuto la tua voce dal vivo scende al livello del sottofondo (o tace): passa la traduzione."""
        if self.mixer_cavo is not None:
            self.mixer_cavo.abbassa = premuto

    def riproduci(self, audio: np.ndarray, sr: int) -> None:
        if self.virtuale is None:
            return   # nessun cavo: la frase resta nei sottotitoli
        if self.mixer_cavo is not None:
            # Nel mixer, e si aspetta che sia suonata: la pipeline sa così quando la voce ha finito.
            voce = np.clip(ricampiona(audio, sr, FREQ_MIXER), -1, 1)
            limite = time.monotonic() + len(voce) / FREQ_MIXER + 5.0
            while not self.mixer_cavo.aggiungi_voce(voce):
                if time.monotonic() > limite:
                    return
                time.sleep(0.05)
            while self.mixer_cavo.parla and time.monotonic() < limite:
                time.sleep(0.02)
            return
        if MUTO.is_set():
            return
        dati = ricampiona(audio, sr, FREQ_DISPOSITIVO)
        dati = np.clip(dati, -1, 1)
        with self._lock_riproduzione:
            self.virtuale.play(dati, samplerate=FREQ_DISPOSITIVO)

    def riproduci_cuffie(self, audio: np.ndarray, sr: int) -> bool:
        """Modalità interprete: accoda la voce tradotta al mixer delle cuffie. Non blocca; False se la coda è piena."""
        if self.mixer is None:
            return False
        return self.mixer.aggiungi_voce(np.clip(ricampiona(audio, sr, FREQ_MIXER), -1, 1))

    def ferma(self) -> None:
        for t in self._thread:
            t.ferma()
        if self._cuffie_thread is not None:
            self._cuffie_thread.ferma()
        if self._cavo_thread is not None:
            self._cavo_thread.ferma()
        if sys.platform != "win32":
            # Linux (PulseAudio/PipeWire): i flussi vanno chiusi prima che il programma esca. Se un thread sta
            # ancora leggendo quando soundcard spegne la sua connessione al server audio, la libreria di
            # PulseAudio si ferma con «pthread_mutex_destroy … Aborting» (provato nel cloud con PulseAudio vero:
            # 2 uscite su 3). Su Windows non serve e resta com'era. I thread leggono a pezzi da 50 ms: si aspetta poco.
            fine = time.monotonic() + 2.0
            for t in [*self._thread, self._cuffie_thread, self._cavo_thread]:
                if t is not None and t.is_alive() and t is not threading.current_thread():
                    t.join(max(0.0, fine - time.monotonic()))
