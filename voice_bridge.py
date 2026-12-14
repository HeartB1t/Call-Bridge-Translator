"""Call Bridge Translator: traduzione in tempo reale delle chiamate Zoom/Teams/Meet.

Avvio:  python voice_bridge.py
"""
from __future__ import annotations

import copy
import logging
import sys
import threading
from logging.handlers import RotatingFileHandler

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication

from vb import impostazioni as imp_mod
from vb.barra_sottotitoli import BarraSottotitoli
from vb.finestra_impostazioni import FinestraImpostazioni
from vb.guardia_rete import GUARDIA
from vb.ponte_segnali_qt import PonteEventi
from vb.tema import prepara_applicazione
from vb.interfaccia import t as _t

log = logging.getLogger("voicebridge")
# Oltre questo tempo «Avvio…» diventa un errore chiaro (prova della 1.7.8: barra ferma su «Avvio…» senza nulla
# nel registro). Il primo scaricamento di Whisper può essere lungo: il tempo conta solo da quando Whisper è pronto.
TEMPO_MASSIMO_AVVIO_S = 60.0


def configura_log() -> None:
    # Nel log finiscono solo stati ed errori, mai il testo delle frasi.
    from vb import migrazione_nome
    cartella = imp_mod.cartella_dati()   # qui, la prima volta, la cartella «VoiceBridge» diventa «CallBridgeTranslator»
    h = RotatingFileHandler(cartella / "callbridgetranslator.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[h])
    for riga in migrazione_nome.riepilogo():
        (log.warning if riga.startswith("problema") else log.info)("passaggio al nome Call Bridge Translator: %s", riga)


class Controllore(QObject):
    """Accende e spegne motori, audio e tasto; li ricrea quando cambi le impostazioni."""
    pronto = Signal()
    _riavvia = Signal(object)   # da un thread di lavoro: il riavvio della catena parte dal thread dell'interfaccia

    def __init__(self, ponte: PonteEventi):
        super().__init__()
        self.ponte = ponte
        self.pipeline = self.audio = self.tasto = None
        self._motori = None   # quelli della catena in corso: servono al riassunto se accendi il resoconto dalla barra
        self._generazione = 0
        self._lingue: tuple[str, str] | None = None
        self._voce_diretta: bool | None = None
        self._sottofondo: bool | None = None
        self._avvisato_microfono = False
        self._in_uso: imp_mod.Impostazioni | None = None   # copia di quelle con cui gira la catena
        self._pronta = False                # la catena in corso ha già detto «Pronto»
        self._avviso_modello = None         # esito del controllo del modello arrivato prima di «Pronto»
        self._lucchetto_avviso_modello = threading.Lock()
        self._modelli_avvisati: set = set()
        self._da_riprendere: tuple[tuple[str, str], list] | None = None   # frasi in attesa di conferma
        # Un avvio alla volta: salvare le impostazioni mentre il primo avvio è ancora in corso ne lanciava un
        # secondo in parallelo (due Whisper sulla CPU e due aperture WASAPI insieme), e la barra restava su «Avvio…».
        self._un_avvio_alla_volta = threading.Lock()
        ponte.conferma_frase.connect(self._conferma)
        self._riavvia.connect(self.avvia)
        self._riscarico = threading.Lock()
        ponte.parla.connect(self._parla)

    def avvia(self, imp: imp_mod.Impostazioni) -> None:
        if self.pipeline is not None:
            try:
                voci = self.pipeline.trattenute()
                if voci:
                    vecchia = self.pipeline.imp
                    self._da_riprendere = ((vecchia.mia_lingua, vecchia.lingua_interlocutore), voci)
            except Exception:  # noqa: BLE001 - solo una cortesia: il riavvio va fatto comunque
                log.debug("frasi in attesa non recuperabili", exc_info=True)
        self.ferma()
        prima = self._in_uso
        if prima is not None and (prima.modello_ollama, prima.motore_traduzione) != (imp.modello_ollama,
                                                                                     imp.motore_traduzione):
            self.ponte.chiudi_allarme()
        self._in_uso = copy.deepcopy(imp)
        with self._lucchetto_avviso_modello:
            self._pronta, self._avviso_modello = False, None
        self._lingue = None
        self._voce_diretta = None
        self._sottofondo = None
        self._generazione += 1
        threading.Thread(target=self._prepara, args=(imp, self._generazione), daemon=True).start()

    def _avvisa_modello(self, traduttore) -> None:
        """Esito del controllo del modello (vb/verifica_ollama) all'avvio, ben visibile: una finestra che resta finché
        non la chiudi, più la riga rossa se il modello non si usa. Per un modello che si usa con un dubbio la
        finestra compare una volta per modello, poi basta l'avviso lungo sulla barra (ogni Salva riavvia la catena)."""
        from vb.verifica_ollama import testo_avviso
        esito, modello = getattr(traduttore, "esito", None), getattr(traduttore, "modello", "")
        testo = testo_avviso(modello, esito) if esito is not None else ""
        if not testo:
            return
        if not esito.utilizzabile:
            stato = esito.stato
            azioni = [lambda t: self.ponte.blocco(t, stato)]
        elif (modello, esito.stato) not in self._modelli_avvisati:
            self._modelli_avvisati.add((modello, esito.stato))
            azioni = [self.ponte.allarme]
        else:
            azioni = [self.ponte.avviso_importante]
        avviso = (azioni, testo)
        with self._lucchetto_avviso_modello:
            if not self._pronta:   # detto prima di «Pronto» sparirebbe: lo dice la catena appena è pronta
                self._avviso_modello = avviso
                return
        self._di(avviso)

    @staticmethod
    def _di(avviso) -> None:
        azioni, testo = avviso
        for azione in azioni:
            azione(testo)

    def _dopo_pronto(self) -> None:
        with self._lucchetto_avviso_modello:
            self._pronta = True
            avviso, self._avviso_modello = self._avviso_modello, None
        if avviso:
            self._di(avviso)

    def salvate(self, imp: imp_mod.Impostazioni) -> None:
        """Salva dalle Impostazioni: la catena si riavvia solo se cambia qualcosa che la riguarda. Se cambia solo
        l'aspetto (lingua dell'interfaccia, testo, tempi, comandi visibili) la call continua senza buchi."""
        if self._in_uso is not None and self._in_uso.muto != imp.muto:
            self.imposta_muto(imp.muto)   # il Muto vale subito per tutto il processo: non serve riavviare
            self._ricorda(muto=imp.muto)
        if self.pipeline is not None and self._in_uso is not None and not imp_mod.serve_riavvio(self._in_uso, imp):
            self._in_uso = copy.deepcopy(imp)
            log.info("salvate impostazioni dell'aspetto: la catena audio continua")
            return
        self.avvia(imp)

    def riscarica_modello(self) -> None:
        """Dalla finestra del modello bloccato: toglie il modello da Ollama, lo riscarica dal registro ufficiale,
        lo ricontrolla (vb/configurazione_iniziale.scarica_modello_ollama) e riavvia la catena."""
        traduttore = getattr(self._motori, "traduttore", None)
        modello, indirizzo = getattr(traduttore, "modello", ""), getattr(traduttore, "indirizzo", "")
        imp = copy.deepcopy(self._in_uso)
        if not modello or not indirizzo or imp is None or not self._riscarico.acquire(blocking=False):
            return

        def lavoro():
            from vb.configurazione_iniziale import scarica_modello_ollama
            from vb.verifica_ollama import elimina
            ultimo = [0.0]

            def avanzamento(testo, frazione):
                import time
                if time.monotonic() - ultimo[0] > 2:
                    ultimo[0] = time.monotonic()
                    percento = f" {round(frazione * 100)} %" if isinstance(frazione, float) else ""
                    self.ponte.avviso(_t("Riscarico {modello}:{percento}", modello=modello, percento=percento))
            try:
                log.warning("riscarico il modello %s su richiesta dell'utente", modello)
                self.ponte.avviso_importante(_t("Riscarico {modello} dal registro ufficiale di Ollama. Può volerci qualche minuto.", modello=modello))
                elimina(indirizzo, modello)
                scarica_modello_ollama(indirizzo, modello, avanzamento, timeout=60)
                log.info("modello %s riscaricato e verificato: riavvio la catena", modello)
                self.ponte.avviso_importante(_t("{modello} riscaricato e verificato. La traduzione riparte.", modello=modello))
                self._riavvia.emit(imp)
            except Exception as e:  # noqa: BLE001 - il messaggio va all'utente, in parole semplici
                from vb.certificati import spiega_errore
                log.warning("riscaricamento di %s non riuscito", modello, exc_info=True)
                self.ponte.allarme(_t("Riscaricamento di {modello} non riuscito: {errore} Riprova, oppure riapri Configura Call Bridge Translator.", modello=modello, errore=spiega_errore(e)))
            finally:
                self._riscarico.release()
        threading.Thread(target=lavoro, daemon=True, name="riscarica-modello").start()

    def _ricorda(self, **valori) -> None:
        """Un interruttore della barra applicato a caldo vale anche per il confronto del prossimo Salva."""
        if self._in_uso is not None:
            for nome, valore in valori.items():
                setattr(self._in_uso, nome, valore)

    def _prepara(self, imp: imp_mod.Impostazioni, generazione: int) -> None:
        with self._un_avvio_alla_volta:
            if generazione != self._generazione:
                log.info("avvio %d superato da uno più recente: salto", generazione)
                return
            _com_per_questo_thread()   # WASAPI dal thread di avvio, come fanno già i thread di registrazione
            self._prepara_davvero(imp, generazione)

    def _controlla_tempo(self, generazione: int) -> None:
        if generazione == self._generazione and self.pipeline is None:
            log.error("avvio %d non finito in %.0f s dopo Whisper: stato dei thread qui sotto", generazione,
                      TEMPO_MASSIMO_AVVIO_S)
            _scrivi_stato_thread()
            self.ponte.errore(_t("L'avvio si è bloccato mentre apriva microfono e cuffie. Chiudi Call Bridge Translator (X) e "
                              "riaprilo; se succede ancora, scollega e ricollega le cuffie oppure riavvia il PC."))
            self.ponte.stato("errore")

    def _prepara_davvero(self, imp: imp_mod.Impostazioni, generazione: int) -> None:
        from vb.cattura_audio_windows import AudioWindows
        from vb.fabbrica_motori import costruisci, provider_cloud
        from vb.pipeline_traduzione_live import PipelineVoiceBridge
        from vb.tasto_windows_registerhotkey import crea_tasto
        orologio = None
        # Quello che questo tentativo apre, per richiuderlo se non arriva in fondo. Dalla prova della 1.10.1: un
        # avvio fallito sul tasto lasciava aperti microfono, cavo e pipeline; il tentativo dopo ne apriva altri e
        # nello stesso processo giravano due catene (frasi tradotte due volte, e la vecchia mandava la tua voce
        # nella call anche con «Diretta» spento).
        aperti: dict = {"tasto": None, "audio": None, "pipeline": None}
        try:
            self.ponte.stato("spento")
            GUARDIA.configura(True, imp.indirizzo_ollama)  # chiuso finché i motori non sono decisi
            motori = costruisci(imp, avanzamento=self.ponte.avviso, scarica_voci=True)
            self._motori = motori
            GUARDIA.configura(imp.solo_locale, imp.indirizzo_ollama, provider_cloud(motori))
            for a in motori.avvisi:
                self.ponte.avviso(a)
            precarica = getattr(motori.traduttore, "precarica", None)
            correttore = None
            if precarica:  # Ollama carica il modello mentre noi carichiamo Whisper: i due tempi si sovrappongono
                from vb.modello_senza_ragionamento import CorrettoreModello
                correttore = CorrettoreModello(motori.traduttore, self.ponte.avviso_fisso)

                scalda = getattr(motori.traduttore, "scalda", None)
                # Prima la direzione mia, poi la loro: di solito la prima frase della call è la loro.
                direzioni = [(imp.mia_lingua, imp.lingua_interlocutore), (imp.lingua_interlocutore, imp.mia_lingua)]

                def precarica_e_prova():
                    precarica()
                    self._avvisa_modello(motori.traduttore)
                    correttore.controlla_all_avvio()   # con «qwen3:4b» che ragiona: propone il modello giusto, non cambia
                    if scalda and generazione == self._generazione:
                        scalda(direzioni)
                threading.Thread(target=precarica_e_prova, daemon=True, name="precarica-ollama").start()
            connetti_voce = getattr(motori.sintesi, "precarica", None)
            if connetti_voce:  # voce cloud: connessione aperta ora (la guardia è già configurata), non alla 1a frase
                threading.Thread(target=connetti_voce, daemon=True, name="precarica-voce").start()
            if getattr(motori.riconoscitore, "gia_in_memoria", False) is not True:
                # Prova 1.11.97: compariva anche al riavvio della catena, con Whisper già caricato.
                self.ponte.avviso(_t('Carico Whisper {modello_whisper} (la prima volta lo scarica)…', modello_whisper=imp.modello_whisper))
            motori.riconoscitore.carica()
            log.info("Whisper pronto su %s", motori.riconoscitore.dispositivo)
            from vb.diagnostica_memoria import segna_base
            segna_base()
            if generazione != self._generazione:
                log.info("avvio %d superato da uno più recente dopo Whisper: mi fermo", generazione)
                return
            # Il tasto per primo: se è occupato (per esempio da un'altra barra) si esce prima di aprire l'audio.
            log.info("registro il tasto %s", imp.tasto_parla)
            aperti["tasto"] = crea_tasto(imp.tasto_parla, self._parla, imp.modalita_tasto)
            aperti["tasto"].avvia()
            orologio = threading.Timer(TEMPO_MASSIMO_AVVIO_S, self._controlla_tempo, args=(generazione,))
            orologio.daemon = True
            orologio.start()
            log.info("apro microfono e cuffie")
            interprete = {}
            microfono_virtuale, cattura_loro, avvisi_piattaforma = imp.microfono_virtuale, imp.cattura_loro, []
            from vb import cavi_linux
            if cavi_linux.serve():
                # Su Linux i «cavi» li crea Call Bridge Translator stesso con PipeWire/PulseAudio (vb/cavi_linux.py).
                microfono_virtuale, cattura_loro, avvisi_piattaforma = cavi_linux.prepara_per_avvio(
                    imp.microfono_virtuale, imp.cattura_loro, imp.modalita_interprete)
                if cavi_linux.wayland() and imp.modalita_tasto == "tieni":
                    avvisi_piattaforma.append(_t(
                        "Su questo desktop (Wayland) il tasto per parlare non arriva a Call Bridge Translator mentre sei in "
                        "Zoom o Teams. Per ora entra con la sessione «Xorg» dalla schermata di accesso, oppure "
                        "usa la voce diretta."))
            # La tua voce dal vivo sul microfono virtuale: diretta (chi ti capisce ti sente subito) e/o in
            # sottofondo sotto la traduzione mentre tieni premuto il tasto.
            voce_live = {"voce_diretta": imp.voce_diretta,
                         "sottofondo": imp.volume_sottofondo / 100 if imp.voce_sottofondo else 0.0,
                         "cancella_eco": imp.cancella_eco,
                         "cattura_programma": imp.cattura_programma, "programma_call": imp.programma_call}
            if imp.modalita_interprete:
                # La call arriva dal secondo cavo virtuale e in cuffia suona il mixer (voce italiana + originale).
                audio = aperti["audio"] = AudioWindows(
                    imp.microfono, imp.uscita_chiamata, microfono_virtuale,
                    cattura_loro, imp.uscita_cuffie, imp.volume_originale, **voce_live)
                audio.on_errore = self.ponte.errore
                interprete = {"sintesi_loro": getattr(motori, "sintesi_loro", None),
                              "sintesi_loro_riserva": getattr(motori, "sintesi_loro_riserva", None),
                              "riproduci_loro": audio.riproduci_cuffie}
                self._scalda_voce(interprete["sintesi_loro"], imp.mia_lingua)
            else:
                audio = aperti["audio"] = AudioWindows(imp.microfono, imp.uscita_chiamata,
                                                       microfono_virtuale, **voce_live)
            log.info("audio aperto; preparo la pipeline")
            virtuale = getattr(getattr(audio, "virtuale", None), "name", "")
            avvisi_importanti = list(imp_mod.avvisi_caricamento())
            allarmi = list(imp_mod.allarmi_caricamento())
            avvisi_importanti += avvisi_piattaforma
            avvisi_audio = getattr(audio, "avvisi", [])
            avvisi_importanti += avvisi_audio if isinstance(avvisi_audio, list) else []
            avviso_video = _avviso_memoria_video(imp)
            if avviso_video:
                log.warning("memoria video insufficiente per i modelli scelti")
                avvisi_importanti.append(avviso_video)
            if virtuale:
                from vb.dispositivi_predefiniti import avviso_cavo_predefinito
                avviso = avviso_cavo_predefinito(virtuale)
                if avviso:
                    log.warning("uscita predefinita di Windows = microfono virtuale")
                    avvisi_importanti.append(avviso)
            pipeline = aperti["pipeline"] = PipelineVoiceBridge(
                imp, motori.riconoscitore, motori.traduttore, motori.sintesi, audio.riproduci,
                mascheratore=motori.mascheratore, eventi=self.ponte, sintesi_riserva=motori.sintesi_riserva,
                sottotitoli_parziali=_sottotitoli_provvisori(imp, motori.riconoscitore.dispositivo == "cuda"),
                resoconto=self._prepara_resoconto(imp, motori), **interprete)
            pipeline.correttore_modello = correttore
            ritardo = getattr(audio, "ritardo_mio_s", 0.0)
            pipeline.ritardo_mio_s = ritardo if isinstance(ritardo, (int, float)) else 0.0
            if generazione != self._generazione:
                orologio.cancel()
                self._rilascia(aperti)
                return
            log.info("avvio la registrazione")
            audio.avvia(pipeline.audio_loro, pipeline.audio_mio)
            orologio.cancel()
            if self.pipeline is not None or self.audio is not None:  # mai due catene nello stesso processo
                log.warning("c'era ancora una catena aperta: la chiudo")
                self.ferma()
            self.pipeline, self.audio, self.tasto = pipeline, audio, aperti["tasto"]
            aperti = {}
            if self._lingue is not None:
                pipeline.imp.mia_lingua, pipeline.imp.lingua_interlocutore = self._lingue
            if self._voce_diretta is not None:
                self.imposta_voce_diretta(self._voce_diretta)
            if self._sottofondo is not None:
                self.imposta_sottofondo(self._sottofondo)
            log.info("pronto: rete %s, provider cloud %s", "solo locale" if imp.solo_locale else "cloud",
                     ", ".join(provider_cloud(motori)) or "nessuno")
            if self._avvisato_microfono:
                self.ponte.avviso(_t("Microfono trovato: traduzione pronta."))
                self._avvisato_microfono = False
            self.ponte.stato("pronto")
            self._riprendi_trattenute(pipeline)
            # Dopo «pronto»: detti prima, la barra li mostrava mentre stava ancora avviando e sparivano subito.
            for avviso in avvisi_importanti:
                self.ponte.avviso_importante(avviso)
            for allarme in allarmi:   # restano finché non le chiudi, anche se apri le Impostazioni
                self.ponte.allarme(allarme)
            self._dopo_pronto()
            if getattr(audio, "senza_cavo", False):
                from vb.cavi_in_attesa import messaggio_senza_cavo
                self.ponte.avviso(messaggio_senza_cavo())
        except Exception as e:  # noqa: BLE001
            if orologio is not None:
                orologio.cancel()
            self._rilascia(aperti)
            from vb.cattura_audio_windows import MicrofonoAssente
            from vb.certificati import spiega_errore
            if isinstance(e, MicrofonoAssente):
                # Niente microfono (per esempio cuffie non ancora collegate): si riprova da soli ogni 10 s,
                # così appena l'utente lo collega la barra riparte senza fare niente.
                if not self._avvisato_microfono:
                    log.warning("nessun microfono (%s): riprovo ogni 10 s", e)
                    self.ponte.errore(spiega_errore(e))
                    self.ponte.stato("errore")
                    self._avvisato_microfono = True
                timer = threading.Timer(10.0, self._riprova, args=(imp, generazione))
                timer.daemon = True
                timer.start()
                return
            log.exception("avvio fallito")
            motivo = spiega_errore(e).rstrip()
            if motivo and motivo[-1] not in ".!?…»":
                motivo += "."
            self.ponte.errore(_t('Avvio non riuscito. {motivo} Per sistemarlo riapri «Configura Call Bridge Translator» dal menu Start.', motivo=motivo))
            self.ponte.stato("errore")

    @staticmethod
    def _prepara_resoconto(imp: imp_mod.Impostazioni, motori):
        """Il registro dei resoconti del processo, col motore del riassunto di adesso (o None se è spento).
        Spento con una call in corso: quella call si chiude e si riassume. Un problema qui non ferma mai l'avvio."""
        try:
            from vb import resoconto_call
            if not imp.resoconto_call:
                aperto = resoconto_call.registro_se_aperto()
                if aperto is not None:
                    aperto.chiudi_call()
                return None
            registro = resoconto_call.registro()
            registro.configura(resoconto_call.riassuntore_per(imp, motori.traduttore, motori.mascheratore),
                               imp.giorni_resoconti)
            return registro
        except Exception:  # noqa: BLE001
            log.warning("resoconto della call non disponibile", exc_info=True)
            return None

    def _riprova(self, imp: imp_mod.Impostazioni, generazione: int) -> None:
        if generazione == self._generazione and self.pipeline is None:
            self._prepara(imp, generazione)

    @staticmethod
    def _rilascia(aperti: dict) -> None:
        """Chiude ciò che un avvio non riuscito aveva aperto, nell'ordine inverso (prima il tasto, poi l'audio
        che scrive sul cavo, poi la pipeline). Un errore in chiusura non deve nascondere quello dell'avvio."""
        for nome, metodo in (("tasto", "ferma"), ("audio", "ferma"), ("pipeline", "chiudi")):
            parte = aperti.get(nome)
            if parte is None:
                continue
            try:
                getattr(parte, metodo)()
                log.info("avvio non riuscito: chiuso %s", nome)
            except Exception:  # noqa: BLE001
                log.warning("chiusura di %s dopo un avvio non riuscito", nome, exc_info=True)
        aperti.clear()

    @staticmethod
    def _scalda_voce(sintesi, lingua: str) -> None:
        """La prima sintesi di Piper carica il modello (circa un secondo): meglio adesso che sulla prima frase."""
        if not hasattr(sintesi, "disponibile"):  # solo Piper: la voce di Windows non ha niente da caricare
            return

        def scalda():
            try:
                sintesi.sintetizza("Pronto.", lingua)
            except Exception:  # noqa: BLE001 - se non va, lo dirà la prima frase vera (con la riserva)
                log.warning("precarico della voce in cuffia non riuscito", exc_info=True)

        threading.Thread(target=scalda, daemon=True, name="scalda-voce-cuffie").start()

    def _parla(self, premuto: bool) -> None:
        if self.audio is not None and hasattr(self.audio, "tasto"):
            self.audio.tasto(premuto)
        if self.pipeline:
            (self.pipeline.inizia_parlato if premuto else self.pipeline.fine_parlato)()

    def imposta_lingue(self, mia: str, loro: str) -> None:
        """IT | EN sulla barra: cambia le lingue della pipeline in corso senza ricaricare i modelli.
        Whisper riconosce già tutte le lingue: basta cambiare quale lingua si chiede per ciascuna corsia."""
        self._ricorda(mia_lingua=mia, lingua_interlocutore=loro)
        self._lingue = (mia, loro)   # anche se il clic arriva mentre la pipeline si sta ancora preparando
        if self.pipeline is not None:
            self.pipeline.imp.mia_lingua, self.pipeline.imp.lingua_interlocutore = mia, loro
        log.info("lingue: io %s, loro %s", mia, loro)

    def imposta_voce_diretta(self, accesa: bool) -> None:
        """Interruttore sulla barra: effetto immediato, con la rampa del mixer (niente clic nella call)."""
        self._voce_diretta = accesa
        self._ricorda(voce_diretta=accesa)
        if self.pipeline is not None:
            self.pipeline.imp.voce_diretta = accesa
        if self.audio is not None and hasattr(self.audio, "imposta_voce_diretta"):
            self.audio.imposta_voce_diretta(accesa)
        log.info("voce diretta %s", "accesa" if accesa else "spenta")

    def imposta_sottofondo(self, acceso: bool) -> None:
        """Interruttore sulla barra: il volume resta quello scelto in ⚙ › Audio."""
        self._sottofondo = acceso
        self._ricorda(voce_sottofondo=acceso)
        volume = imp_mod.Impostazioni().volume_sottofondo
        if self.pipeline is not None:
            self.pipeline.imp.voce_sottofondo = acceso
            volume = self.pipeline.imp.volume_sottofondo
        if self.audio is not None and hasattr(self.audio, "imposta_sottofondo"):
            self.audio.imposta_sottofondo(volume / 100 if acceso else 0.0)
        log.info("voce in sottofondo %s", "accesa" if acceso else "spenta")

    def imposta_resoconto(self, acceso: bool) -> None:
        """Dalla barra: il resoconto si accende o si spegne sulla catena in corso, senza riavviarla.
        Spento a call in corso: quella call si chiude e si riassume."""
        self._ricorda(resoconto_call=acceso)
        pipeline, motori = self.pipeline, self._motori
        if pipeline is None or motori is None:
            if not acceso:
                self._prepara_resoconto(imp_mod.Impostazioni(resoconto_call=False), None)
            log.info("resoconto %s (vale dal prossimo avvio della catena)", "acceso" if acceso else "spento")
            return
        pipeline.imp.resoconto_call = acceso
        pipeline.resoconto = self._prepara_resoconto(pipeline.imp, motori)
        log.info("resoconto %s", "acceso" if acceso else "spento")

    @staticmethod
    def imposta_muto(attivo: bool) -> None:
        """Muto dalla barra: un solo interruttore per tutto il processo, nell'ultimo punto prima del cavo
        (vb.interprete_cuffie.MUTO), quindi vale anche per un flusso rimasto aperto per errore."""
        from vb.interprete_cuffie import MUTO
        (MUTO.set if attivo else MUTO.clear)()
        log.info("muto %s", "attivo" if attivo else "spento")

    def _riprendi_trattenute(self, pipeline) -> None:
        """Le frasi in attesa di Invia/Scarta della catena di prima tornano sulla barra, se le lingue sono le stesse
        (con una lingua diversa sarebbero nella lingua sbagliata per la call: si scartano e lo si dice)."""
        da_riprendere, self._da_riprendere = self._da_riprendere, None
        if not da_riprendere:
            return
        lingue, voci = da_riprendere
        if lingue == (pipeline.imp.mia_lingua, pipeline.imp.lingua_interlocutore):
            log.info("riprendo %d frasi in attesa di conferma", len(voci))
            pipeline.riprendi_trattenute(voci)
        else:
            log.info("scarto %d frasi in attesa: lingue cambiate", len(voci))
            self.ponte.avviso(_t("Hai cambiato lingua: la frase che aspettava la tua conferma è stata scartata.")
                              if len(voci) == 1 else
                              _t('Hai cambiato lingua: le {n} frasi che aspettavano la tua conferma sono state scartate.', n=len(voci)))

    def _conferma(self, id_frase: int, invia: bool) -> None:
        if self.pipeline:
            self.pipeline.conferma_frase(id_frase, invia)

    def ferma(self) -> None:
        """Chiude la catena in corso (tasto, audio verso il cavo, pipeline). Lo chiama ogni nuovo avvio, anche quello
        dopo il salvataggio delle impostazioni, e l'uscita. Una riga nel log per parte, così si verifica da fuori."""
        if self.tasto is None and self.audio is None and self.pipeline is None:
            return
        log.info("chiudo la catena in corso")
        for nome, parte, metodo in (("tasto", self.tasto, "ferma"), ("audio", self.audio, "ferma"),
                                    ("pipeline", self.pipeline, "chiudi")):
            if parte:
                try:
                    getattr(parte, metodo)()
                    log.info("catena: chiuso %s", nome)
                except Exception:  # noqa: BLE001 - le altre parti vanno chiuse lo stesso
                    log.warning("catena: chiusura di %s non riuscita", nome, exc_info=True)
        self.pipeline = self.audio = self.tasto = None


_PC = None


def _sottotitoli_provvisori(imp, whisper_su_cuda: bool) -> bool:
    try:
        from vb.configurazione_iniziale import questo_pc, sottotitoli_provvisori
        acceso = sottotitoli_provvisori(imp.sottotitoli_provvisori, questo_pc(), whisper_su_cuda)
    except Exception:  # noqa: BLE001 - senza informazioni sulla scheda: come prima della 1.12.4
        acceso = whisper_su_cuda
    log.info("sottotitoli provvisori: %s (%s)", "accesi" if acceso else "spenti", imp.sottotitoli_provvisori)
    return acceso


def _avviso_memoria_video(imp) -> str:
    """Modelli troppo grandi per la scheda video di questo PC? (Una lettura di nvidia-smi per processo.)"""
    global _PC
    try:
        from vb.configurazione_iniziale import avviso_memoria_video, questo_pc
        if _PC is None:
            _PC = questo_pc()
            log.info("scheda video: %s, %.1f GB", _PC.gpu or "nessuna NVIDIA", _PC.vram_gb)
        return avviso_memoria_video(imp, _PC)
    except Exception:  # noqa: BLE001 - è solo un consiglio
        log.debug("controllo della memoria video non riuscito", exc_info=True)
        return ""


def _com_per_questo_thread() -> None:
    try:
        import pythoncom
        pythoncom.CoInitialize()
    except ImportError:
        pass


def _scrivi_stato_thread() -> None:
    """Dove sono fermi i thread, nel registro: senza, un blocco non lascia traccia (prova della 1.7.8)."""
    import traceback
    nomi = {t.ident: t.name for t in threading.enumerate()}
    for ident, frame in sys._current_frames().items():
        log.error("thread %s:\n%s", nomi.get(ident, ident), "".join(traceback.format_stack(frame, limit=12)))


def chiudi_resoconti() -> None:
    """Alla chiusura della barra: la call in corso si chiude e il suo riassunto lo fa subito un processo a parte,
    senza finestre (solo con Ollama: niente chiavi cloud fuori dall'app). Altrimenti lo fa il prossimo avvio."""
    from vb import resoconto_call
    registro = resoconto_call.registro_se_aperto()
    if registro is None:
        return
    registro.ferma()
    riassuntore = registro.riassuntore
    if not isinstance(riassuntore, resoconto_call.RiassuntoreOllama) or not registro.in_attesa():
        return
    import subprocess
    from pathlib import Path
    try:
        subprocess.Popen([sys.executable, "-m", "vb.resoconto_call", "--completa"], cwd=str(Path(__file__).parent),
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                         | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        log.info("resoconto: riassunto affidato a un processo a parte")
    except OSError:
        log.warning("resoconto: processo del riassunto non avviato, si fa al prossimo avvio", exc_info=True)


class AppBarra:
    """La barra e la finestra delle Impostazioni, collegate al controllore. Cambiando la lingua dell'interfaccia
    tutte e due si rifanno subito nella lingua nuova (prova 1.12.3: «scelgo la lingua, la vedo subito, salvo e
    resta»): la catena audio non si ferma, la barra tiene fase, frasi, tempi e posto, la finestra tiene i campi
    non ancora salvati e la scheda aperta. Annulla torna alla lingua di prima."""

    def __init__(self, app, ponte, controllore, imp):
        self.app, self.ponte, self.controllore = app, ponte, controllore
        self.finestra = None
        self.barra = self._nuova_barra(imp)

    def _nuova_barra(self, imp):
        barra = BarraSottotitoli(imp, self.ponte)
        c = self.controllore

        def salva(*_):
            imp_mod.salva(barra.impostazioni)

        barra.apri_impostazioni.connect(self.apri_impostazioni)
        for segnale, azione in ((barra.lingue_scelte, c.imposta_lingue), (barra.voce_diretta_scelta, c.imposta_voce_diretta),
                                (barra.sottofondo_scelto, c.imposta_sottofondo), (barra.muto_scelto, c.imposta_muto),
                                (barra.resoconto_scelto, c.imposta_resoconto)):
            segnale.connect(azione)
            segnale.connect(salva)
        barra.comandi_cambiati.connect(salva)
        barra.riscarica_modello.connect(c.riscarica_modello)
        return barra

    def apri_impostazioni(self, valori=None, lingua_all_apertura=None, scheda: int = 0):
        # Non modale: con le impostazioni aperte la barra resta usabile (Invia/Scarta, microfono).
        if self.finestra is not None and valori is None:
            self.finestra.raise_()
            self.finestra.activateWindow()
            return
        barra = self.barra
        f = FinestraImpostazioni(barra.impostazioni, barra, valori=valori, lingua_all_apertura=lingua_all_apertura)
        f.salvate.connect(lambda nuove: (self.barra.fine_anteprima(), self.barra.applica(nuove)))
        # Opacità, dimensione del testo e comandi della barra si vedono subito; Annulla torna com'era.
        f.anteprima_aspetto.connect(lambda imp: self.barra.anteprima(imp))
        f.salvate.connect(self.controllore.salvate)
        f.lingua_in_prova.connect(lambda codice: QTimer.singleShot(0, lambda: self.cambia_lingua(codice)))
        f.finished.connect(lambda _, f=f: self._chiusa(f))
        f.tab.setCurrentIndex(scheda)
        if valori is not None:   # finestra rifatta nella lingua nuova: la barra nuova riprende l'anteprima
            f._anteprima_aspetto()
        self.finestra = f
        f.setModal(False)
        f.setWindowModality(Qt.WindowModality.NonModal)
        f.show()
        # Banco 1.13.3: un avviso aperto (es. modello scartato) finiva dietro le Impostazioni. Resta in vista,
        # accanto alla finestra se c'è posto, e sopra.
        QTimer.singleShot(0, lambda f=f: f.isVisible() and self.barra.allarme_in_vista(f.frameGeometry()))
        return f

    def _chiusa(self, f) -> None:
        if self.finestra is f:
            self.finestra = None

    def cambia_lingua(self, codice: str) -> None:
        """Tutto il programma nella lingua `codice`, subito. Le finestre si rifanno da capo: ogni testo, il verso
        (arabo e urdu da destra) e i caratteri (cinese, giapponese, coreano, lingue indiane) sono quelli giusti."""
        from vb import interfaccia
        from vb.tema import applica_direzione
        if codice == interfaccia.lingua():
            return
        log.info("lingua dell'interfaccia: %s -> %s", interfaccia.lingua(), codice)
        interfaccia.imposta(codice)
        applica_direzione(self.app)
        vecchia_barra, vecchia_finestra = self.barra, self.finestra
        nuova = self._nuova_barra(vecchia_barra.impostazioni)
        nuova.durata_altezza_ms = vecchia_barra.durata_altezza_ms
        nuova.riprendi_da(vecchia_barra)
        self.barra = nuova
        nuova.show()
        if vecchia_finestra is not None and vecchia_finestra.isVisible():
            valori = vecchia_finestra.impostazioni_correnti()
            geometria = vecchia_finestra.geometry()
            vecchia_finestra.sostituita = True
            self.finestra = None
            f = self.apri_impostazioni(valori=valori, lingua_all_apertura=vecchia_finestra.lingua_all_apertura,
                                       scheda=vecchia_finestra.tab.currentIndex())
            f._imp = vecchia_finestra._imp   # Annulla torna a quelle in vigore, non ai campi copiati
            f.setGeometry(geometria)
            vecchia_finestra.close()
            vecchia_finestra.deleteLater()
        # La vecchia barra sparisce senza chiudere il programma (è la finestra principale).
        vecchia_barra.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        vecchia_barra.hide()
        vecchia_barra.deleteLater()


def main() -> int:
    from vb.certificati import usa_certificati_di_sistema
    usa_certificati_di_sistema()
    configura_log()
    from vb.versione import versione
    log.info("Call Bridge Translator %s", versione())
    GUARDIA.installa()  # prima di qualsiasi altra cosa: da qui in poi ogni connessione passa dalla guardia
    from vb.diagnostica_memoria import Sorveglianza
    Sorveglianza().avvia()   # una riga ogni 5 minuti nel registro: memoria del processo, per le prove lunghe
    app = QApplication(sys.argv)
    app.setApplicationName("Call Bridge Translator")
    prepara_applicazione(app)
    # Una barra sola: se ne è aperta un'altra (anche di una versione appena installata sopra) la chiudo prima di
    # prendere il tasto per parlare, che Windows concede a un solo programma.
    from vb.istanza_unica import IstanzaUnica, chiudi_precedente
    chiudi_precedente()
    istanza = IstanzaUnica(parent=app)
    istanza.ascolta()
    istanza.chiudi_richiesto.connect(app.quit)
    imp = imp_mod.carica()
    from vb import migrazione_nome
    migrazione_nome.migra_tutto()   # chiavi nel Credential Manager sotto «CallBridgeTranslator» (copiate, rilette, poi tolte)
    ponte = PonteEventi()
    controllore = Controllore(ponte)
    GUARDIA.on_blocco = lambda v: ponte.avviso(_t('Connessione bloccata verso {host}:{porta} ({motivo})', host=v.host, porta=v.porta, motivo=v.motivo))
    app_barra = AppBarra(app, ponte, controllore, imp)
    barra = app_barra.barra
    schermo = app.primaryScreen().availableGeometry()
    barra.adjustSize()
    barra.move(schermo.center().x() - barra.width() // 2, schermo.bottom() - barra.height() - 40)
    barra.show()
    app.aboutToQuit.connect(controllore.ferma)
    app.aboutToQuit.connect(chiudi_resoconti)
    controllore.imposta_muto(imp.muto)   # prima di aprire l'audio: col Muto salvato non esce niente, nemmeno all'avvio
    controllore.avvia(imp)
    if migrazione_nome.avviso_per_utente():
        ponte.avviso(migrazione_nome.avviso_per_utente())
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
