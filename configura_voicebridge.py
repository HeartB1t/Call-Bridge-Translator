"""Configurazione guidata di Call Bridge Translator: l'ultimo passo del setup.exe, e si può rilanciare quando si vuole.

    python configura_voicebridge.py

Sette passi, ognuno con un consiglio già scelto (basta premere Avanti):
 1. Il tuo PC          scheda video e memoria -> Whisper e modello di traduzione adatti
 2. Cavi virtuali      VB-Cable (la tua voce verso la call) e Hi-Fi Cable (la call verso di te, per l'interprete)
 3. Microfono e cuffie scelti da soli, con la prova: parli 3 secondi e ti riascolti in cuffia
 4. Traduzione         Ollama acceso e modello scaricato
 5. Lingue e voci    le tue due lingue, voci Piper per quelle lingue e modello Whisper (verificati, SHA-256)
 6. Zoom, Teams, Meet  cosa scegliere nell'app, con i nomi dei dispositivi di questo PC
 7. Fatto              salva e avvia

La rete serve solo qui (scaricamenti). Call Bridge Translator resta in «solo locale»: la configurazione non lo cambia.
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication, QComboBox, QHBoxLayout, QLabel, QProgressBar, QPushButton, QTabWidget, QVBoxLayout,
    QWidget, QWizard, QWizardPage,
)

from vb.lingue import elenco_con_livello
from vb import cavi_in_attesa
from vb import impostazioni as imp_mod
from vb.configurazione_iniziale import (
    avvia_ollama, impostazioni_proposte, istruzioni_videochiamata, librerie_cuda_presenti, proponi_dispositivi, rileva_pc,
    scarica_modello_ollama, scegli_motori, stato_ollama,
)
from vb.certificati import spiega_errore, usa_certificati_di_sistema
from vb.traduzione_motori import MODELLO_SENZA_RAGIONAMENTO
from vb.verifica_ollama import testo_modello_bloccato
from vb.finestra_impostazioni import (Casella, TendinaLingue, dispositivi_audio,
                                      scelte_lingua_interfaccia)
from vb.tema import AMBRA, CARTA, DISATTIVO, FOGLIO_STILE, GRIGIO, ROSSO, SFONDO, TESTO, VERDE, tendina_scorrevole
from vb import interfaccia
from vb.interfaccia import t as _t

CARTELLA = Path(__file__).resolve().parent
INSTALLA_DRIVER = CARTELLA / "installer" / "installa_driver.ps1"
AGGIORNA_OGNI_MS = 3000   # le pagine con cavi, dispositivi e Ollama si ricontrollano da sole
ATTESA_OLLAMA_S = 90   # il primo avvio dopo l'installazione o al boot può metterci decine di secondi
INSTALLA_DIPENDENZE = CARTELLA / "installer" / "installa_dipendenze.ps1"


def _nota(testo: str = "", colore: str = GRIGIO) -> QLabel:
    etichetta = QLabel(testo)
    etichetta.setWordWrap(True)
    etichetta.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    etichetta.setStyleSheet(f"color: {colore};")
    return etichetta


class _Segnali(QObject):
    avanzamento = Signal(str, float)  # testo, frazione (-1 = indeterminato)
    fine = Signal(bool, str)


class Lavoro:
    """Esegue `funzione(avanzamento)` in un thread e riporta testo, barra ed esito nella pagina."""

    def __init__(self, etichetta: QLabel, barra: QProgressBar, al_termine=None):
        self.segnali = _Segnali()
        self.etichetta, self.barra, self.al_termine = etichetta, barra, al_termine
        self.segnali.avanzamento.connect(self._avanza)
        self.segnali.fine.connect(self._fine)
        self.in_corso = False

    def avvia(self, funzione) -> None:
        if self.in_corso:
            return
        self.in_corso = True
        self.barra.show()
        self.barra.setRange(0, 0)

        def corpo():
            try:
                esito = funzione(lambda t, f=None: self.segnali.avanzamento.emit(t, -1.0 if f is None else f))
                self.segnali.fine.emit(True, esito or "")
            except Exception as e:  # noqa: BLE001 - il messaggio va all'utente, in parole semplici
                self.segnali.fine.emit(False, spiega_errore(e))

        threading.Thread(target=corpo, daemon=True).start()

    def _avanza(self, testo: str, frazione: float) -> None:
        self.etichetta.setText(testo)
        if frazione < 0:
            self.barra.setRange(0, 0)
        else:
            self.barra.setRange(0, 1000)
            self.barra.setValue(int(frazione * 1000))

    def _fine(self, ok: bool, messaggio: str) -> None:
        self.in_corso = False
        self.barra.hide()
        if self.al_termine:
            self.al_termine(ok, messaggio)


class Pagina(QWizardPage):
    """Titolo e descrizione sono etichette nostre, non l'intestazione di QWizard: su Windows quella usa lo stile
    Aero (fondo bianco, il nostro testo chiaro diventava illeggibile e il titolo finiva sopra la freccia Indietro)."""

    def __init__(self, titolo: str, sottotitolo: str):
        super().__init__()
        self.testo_titolo = titolo
        self.corpo = QVBoxLayout(self)
        self.corpo.setSpacing(10)
        intestazione = QLabel(titolo)
        self.titolo_passo = intestazione
        intestazione.setObjectName("titoloPasso")
        intestazione.setStyleSheet(f"color: {TESTO}; font-size: 20px; font-weight: 600;")
        self.corpo.addWidget(intestazione)
        descrizione = _nota(sottotitolo, TESTO)
        descrizione.setStyleSheet(f"color: {TESTO}; font-size: 13px;")
        self.descrizione = descrizione
        self.corpo.addWidget(descrizione)
        self.corpo.addSpacing(6)

    @property
    def guida(self) -> "ConfigurazioneGuidata":
        return self.wizard()


# ---------------------------------------------------------------------------------------------- 1. PC

class PaginaPC(Pagina):
    def __init__(self):
        super().__init__(_t("1. Il tuo PC"), _t("Guardo scheda video e memoria per scegliere i modelli giusti."))
        # Lingua dell'interfaccia: si sceglie qui per prima; cambiandola la configurazione si riapre in quella lingua.
        riga_lingua = QHBoxLayout()
        riga_lingua.addWidget(QLabel(_t("Lingua dell'interfaccia")))
        self.lingua = TendinaLingue(scelte_lingua_interfaccia(), lingua_interfaccia_scelta())
        self.lingua.currentIndexChanged.connect(self._lingua_cambiata)
        riga_lingua.addWidget(self.lingua, 1)
        self.corpo.addLayout(riga_lingua)
        self.corpo.addWidget(_nota(_t("Vale per menu e messaggi di Call Bridge Translator, non per le lingue della call.")))
        # La configurazione è già nella lingua scelta: se quella traduzione non l'ha ancora rivista un madrelingua, lo dice.
        self.lingua_da_rivedere = _nota(_t("Questa lingua è tradotta con l'intelligenza artificiale e non è ancora stata rivista da un madrelingua: qualche testo può suonare strano."), AMBRA)
        self.lingua_da_rivedere.setVisible(interfaccia.da_rivedere(interfaccia.lingua()))
        self.corpo.addWidget(self.lingua_da_rivedere)
        self.lingua_solo_menu = _nota(_t("Call Bridge Translator non riconosce questa lingua nelle call: in questa lingua sono tradotti solo menu e messaggi."), AMBRA)
        self.lingua_solo_menu.setVisible(interfaccia.solo_menu(interfaccia.lingua()))
        self.corpo.addWidget(self.lingua_solo_menu)
        self.corpo.addSpacing(6)
        self.descrizione = _nota()
        self.scelta = _nota()
        # Riquadro ben visibile, non una riga piccola: su 4 GB dice che il riconoscimento è quello leggero e quali
        # sono le alternative (richiesta del 12/12 dopo il banco della 1.12.5).
        self.avviso = _nota("", AMBRA)
        self.avviso.setStyleSheet(f"color: {AMBRA}; border: 2px solid {AMBRA}; border-radius: 6px; padding: 10px;"
                                  " font-weight: 600;")
        self.cuda = _nota()
        self.barra = QProgressBar()
        self.barra.hide()
        self.riprova_cuda = QPushButton(_t("Riprova a installare le librerie CUDA"))
        self.riprova_cuda.clicked.connect(self._installa_cuda)
        self.riprova_cuda.hide()
        self.lavoro = Lavoro(self.cuda, self.barra, self._cuda_finito)
        for w in (self.descrizione, self.scelta, self.avviso, self.cuda, self.barra):
            self.corpo.addWidget(w)
        self.corpo.addWidget(self.riprova_cuda, 0, Qt.AlignmentFlag.AlignLeft)
        self.corpo.addStretch(1)
        self._cuda_tentata = False
        self._cuda_ok = False

    def _lingua_cambiata(self) -> None:
        riapri_in_lingua(self.lingua.currentData())

    def initializePage(self):
        g = self.guida
        pc = g.pc
        self.descrizione.setText(
            (_t('Scheda video: {gpu} ({vram_gb:g} GB)', gpu=pc.gpu, vram_gb=pc.vram_gb) if pc.gpu else _t("Scheda video NVIDIA: non trovata"))
            + _t('\nMemoria del PC: {ram_gb:g} GB', ram_gb=pc.ram_gb))
        m = g.motori
        self.scelta.setText(_t('{spiegazione}\n\nRiconoscimento vocale: Whisper {modello_whisper} ({valore})\nTraduzione: Ollama con {modello_ollama}', spiegazione=m.spiegazione, modello_whisper=m.modello_whisper, valore=_t('scheda video') if m.whisper_su_gpu else _t('processore'), modello_ollama=m.modello_ollama))
        self.avviso.setText(m.avviso)
        self.avviso.setVisible(bool(m.avviso))
        # Scheda NVIDIA ma librerie CUDA assenti (setup vecchio o interrotto): si installano da qui, da sole.
        if m.whisper_su_gpu and not librerie_cuda_presenti() and not self._cuda_tentata:
            self._cuda_tentata = True
            QTimer.singleShot(300, self._installa_cuda)

    def _installa_cuda(self):
        if self._cuda_ok:   # già installate (un timer rimasto in coda non deve ripartire)
            return
        self.riprova_cuda.hide()
        self.cuda.setStyleSheet(f"color: {GRIGIO};")
        self.lavoro.avvia(installa_librerie_cuda)
        self.completeChanged.emit()

    def _cuda_finito(self, ok: bool, messaggio: str):
        if ok:
            self._cuda_ok = True
            self.cuda.setText(_t("✓ Librerie CUDA installate: Whisper userà la scheda video."))
            self.cuda.setStyleSheet(f"color: {VERDE};")
        else:
            motivo = messaggio.strip().rstrip(".")
            self.cuda.setText(_t('Librerie CUDA non installate: {motivo}. Senza, Whisper usa il processore (più lento). Puoi riprovare o andare avanti.', motivo=motivo))
            self.cuda.setStyleSheet(f"color: {AMBRA};")
            self.riprova_cuda.show()
        self.completeChanged.emit()

    def isComplete(self):
        return not self.lavoro.in_corso


# ---------------------------------------------------------------------------------------------- 2. cavi

class PaginaCavi(Pagina):
    def __init__(self):
        super().__init__(_t("2. Cavi audio virtuali"),
                         _t("Servono due «cavi» gratuiti di VB-Audio: uno porta la tua voce tradotta nella call, "
                         "l'altro porta la call a Call Bridge Translator (per sentirla nella tua lingua)."))
        self.primo = _nota()
        self.pulsante_primo = QPushButton(_t("Installa VB-Cable"))
        self.pulsante_primo.clicked.connect(lambda: self._installa("vbcable"))
        self.secondo = _nota()
        self.pulsante_secondo = QPushButton(_t("Installa Hi-Fi Cable"))
        self.pulsante_secondo.clicked.connect(lambda: self._installa("hificable"))
        self.ricontrolla = QPushButton(_t("Ricontrolla"))
        self.ricontrolla.clicked.connect(self.aggiorna)
        self.esito = _nota()
        for etichetta, pulsante in ((self.primo, self.pulsante_primo), (self.secondo, self.pulsante_secondo)):
            riga = QHBoxLayout()
            riga.addWidget(etichetta, 1)
            riga.addWidget(pulsante)
            self.corpo.addLayout(riga)
        self.corpo.addWidget(_nota(
            _t("I driver si scaricano dal sito ufficiale di VB-Audio e si installano solo se la firma digitale è di "
            "VB-Audio, senza aprire pagine web: premi Installa e conferma le domande di Windows. VB-Cable si "
            "installa da solo; per Hi-Fi Cable si apre la finestra di VB-Audio: premi «Install Driver» e chiudila. "
            "Se il cavo non compare, riavvia il PC e rilancia questa configurazione.\n"
            "VB-Cable e Hi-Fi Cable sono software di VB-Audio (www.vb-cable.com), donationware: tutte le "
            "partecipazioni sono benvenute. Per l'uso in azienda VB-Audio chiede di acquistare la licenza.")))
        self.pulsante_riavvia = QPushButton(_t("Riavvia ora e riprendi"))
        self.pulsante_riavvia.setObjectName("primario")
        self.pulsante_riavvia.clicked.connect(self._riavvia)
        self.pulsante_riavvia.hide()
        # Mai rimandare al sito: dopo un errore si riprova da qui, da capo.
        self.pulsante_sito = QPushButton(_t("Riprova"))
        self.pulsante_sito.clicked.connect(self._riprova)
        self.pulsante_sito.hide()
        self.avviso_remota = _nota(cavi_in_attesa.SESSIONE_REMOTA)
        self.avviso_remota.setStyleSheet(f"color: {AMBRA};")
        self.avviso_remota.hide()
        self.corpo.addWidget(self.avviso_remota)
        self.barra = QProgressBar()
        self.barra.hide()
        self.lavoro = Lavoro(self.esito, self.barra, self._driver_finito)
        # driver installati che Windows non mostra ancora: dal file, così riaprendo la configurazione non si perde
        self._da_riavviare: set[str] = cavi_in_attesa.in_attesa()
        self._in_verifica = ""                 # componente appena installato, in attesa di comparire
        self._predefiniti_prima = None         # uscita e ingresso predefiniti prima dell'ultimo driver
        self._sorveglia_fino = 0.0
        self._tentativi = 0
        riga = QHBoxLayout()
        riga.addWidget(self.ricontrolla)
        riga.addWidget(self.pulsante_riavvia)
        riga.addWidget(self.pulsante_sito)
        riga.addStretch(1)
        self.corpo.addLayout(riga)
        self.corpo.addWidget(self.barra)
        self.corpo.addWidget(self.esito)
        self.avviso_predefiniti = _nota()
        self.avviso_predefiniti.setStyleSheet(f"color: {VERDE};")
        self.avviso_predefiniti.hide()
        self.corpo.addWidget(self.avviso_predefiniti)
        self.corpo.addStretch(1)

    def initializePage(self):
        self.aggiorna()

    def aggiorna(self):
        g = self.guida
        g.rileva_dispositivi()
        p = g.proposta
        remota = cavi_in_attesa.sessione_remota()
        installati = cavi_in_attesa.gia_installati()
        self._da_riavviare = cavi_in_attesa.in_attesa() | self._da_riavviare
        righe = (("vbcable", p.manca_primo_cavo, self.primo, self.pulsante_primo, _t("Primo cavo (VB-Cable)"),
                  _t("Senza, la call non sente la tua voce tradotta."), p.microfono_virtuale, _t("Primo cavo")),
                 ("hificable", p.manca_secondo_cavo, self.secondo, self.pulsante_secondo,
                  _t("Secondo cavo (Hi-Fi Cable)"), _t("Serve solo per la modalità interprete."), p.cattura_loro,
                  _t("Secondo cavo")))
        for componente, manca, riga, pulsante, nome, perche, visto, breve in righe:
            if not manca:
                if componente in self._da_riavviare:
                    self._da_riavviare.discard(componente)
                    cavi_in_attesa.togli(componente)
                riga.setText(f"✓ {breve}: «{visto}»")
                riga.setStyleSheet(f"color: {VERDE};")
                pulsante.setVisible(False)
                continue
            installato = componente in self._da_riavviare or (remota and componente in installati)
            if remota and installato:
                # Desktop remoto o Sandbox: i cavi qui non si vedranno mai, neanche riavviando (verificato 4/12).
                riga.setText(_t('ℹ {nome}: installato, ma in questa sessione remota Windows non lo mostra.', nome=nome))
            elif installato:
                riga.setText(_t('⟳ {nome}: installato, Windows lo mostrerà dopo il riavvio del PC.', nome=nome))
            else:
                riga.setText(_t('✗ {nome}: non installato. {perche}', nome=nome, perche=perche))
            riga.setStyleSheet(f"color: {AMBRA};")
            pulsante.setVisible(not installato)
        self.avviso_remota.setVisible(remota)
        self.pulsante_riavvia.setVisible(bool(self._da_riavviare) and not remota)

    def aggiorna_da_solo(self):
        if not self.guida.dispositivi_cambiati():
            return
        self.aggiorna()
        self._rimetti_predefiniti_se_cambiati()
        # Mentre l'installatore di VB-Audio è ancora aperto (Hi-Fi Cable: si chiude a mano) il cavo può già esserci.
        # Prova sul portatile della 1.12.0: la pagina restava sulla barra di avanzamento finché non si premeva
        # «Ricontrolla», perché durante il lavoro non si guardavano i dispositivi.
        componente = self._in_verifica
        if self.lavoro.in_corso and componente and not self._manca(componente):
            nome = "VB-Cable" if componente == "vbcable" else "Hi-Fi Cable"
            self.esito.setText(_t("✓ {nome} installato. Se la finestra di VB-Audio è ancora aperta, chiudila.", nome=nome))
            self.esito.setStyleSheet(f"color: {VERDE};")

    def _installa(self, componente: str):
        if componente in cavi_in_attesa.in_attesa() or (
                cavi_in_attesa.sessione_remota() and componente in cavi_in_attesa.gia_installati()):
            # Già installato, manca solo il riavvio: rilanciare l'installatore di VB-Audio offrirebbe «Remove».
            self.aggiorna()
            return
        if sys.platform != "win32" or not INSTALLA_DRIVER.is_file():
            self.esito.setText(_t("Qui l'installazione automatica non è disponibile: rilancia il setup di Call Bridge Translator."))
            return
        self.pulsante_primo.setEnabled(False)
        self.pulsante_secondo.setEnabled(False)
        self.pulsante_sito.hide()
        self.esito.setStyleSheet(f"color: {GRIGIO};")
        # Lo scaricamento e l'installazione girano in un thread: la finestra resta viva (prima della 1.7.2 si
        # bloccava su «Non risponde» fino alla fine).
        self._in_verifica = componente
        # Fotografia dei predefiniti di Windows PRIMA del driver: si usa a fine installazione e poi, per qualche
        # minuto, ogni volta che i dispositivi cambiano (vedi aggiorna_da_solo).
        from vb import dispositivi_predefiniti
        self._predefiniti_prima = dispositivi_predefiniti.leggi()
        _nel_registro(f"predefiniti prima di {componente}: " + dispositivi_predefiniti.descrivi(self._predefiniti_prima))
        self._sorveglia_fino = time.monotonic() + SORVEGLIA_PREDEFINITI_S
        self.lavoro.avvia(lambda avanza: installa_driver_vb(componente, avanza))

    def _controlla_predefiniti_dopo_il_driver(self, ultimo: bool = False) -> None:
        self._rimetti_predefiniti_se_cambiati()
        if ultimo and self._predefiniti_prima is not None:
            from vb import dispositivi_predefiniti
            _nel_registro("predefiniti dopo il driver: " + dispositivi_predefiniti.descrivi(dispositivi_predefiniti.leggi()))

    def _rimetti_predefiniti_se_cambiati(self) -> None:
        """Prova sul portatile della 1.12.0: dopo i cavi l'uscita di Windows non era più le casse e si sentiva
        bassissimo. Il controllo a fine installazione guarda solo 1 e 3 secondi dopo: Windows può spostare il
        predefinito più tardi (Hi-Fi Cable si installa dalla sua finestra e il cavo compare quando vuole Windows).
        Per qualche minuto dopo ogni driver, a ogni cambio di dispositivi si ricontrolla."""
        prima = self._predefiniti_prima
        if prima is None or time.monotonic() > self._sorveglia_fino:
            return
        from vb import dispositivi_predefiniti
        rimessi = dispositivi_predefiniti.ripristina(prima)
        if rimessi:
            _nel_registro("dispositivi predefiniti rimessi dopo il driver: " + ", ".join(rimessi))
            self.avviso_predefiniti.setText(_t("Windows aveva messo il cavo come dispositivo predefinito: ho rimesso {nomi}.",
                                               nomi=" e ".join("«" + n + "»" for n in rimessi)))
            self.avviso_predefiniti.show()

    def _manca(self, componente: str) -> bool:
        p = self.guida.proposta
        return p.manca_primo_cavo if componente == "vbcable" else p.manca_secondo_cavo

    def _driver_finito(self, ok: bool, messaggio: str) -> None:
        # Predefiniti di Windows: subito, poi dopo 3 e 8 secondi (l'elenco dei dispositivi si aggiorna in ritardo).
        for attesa, ultimo in ((0, False), (3000, False), (8000, True)):
            QTimer.singleShot(attesa, lambda u=ultimo: self._controlla_predefiniti_dopo_il_driver(u))
        if not ok:
            self.pulsante_primo.setEnabled(True)
            self.pulsante_secondo.setEnabled(True)
            self.esito.setText(_t('{messaggio}\nPremi «Riprova»: riscarico il driver, verifico di nuovo la firma e lo reinstallo. Se continua a non riuscire, controlla la connessione a internet.', messaggio=messaggio))
            self.esito.setStyleSheet(f"color: {AMBRA};")
            self.pulsante_sito.show()
            self.aggiorna()
            return
        # L'installatore ha finito bene, ma conta solo se Windows mostra davvero il cavo: si ricontrolla per
        # qualche secondo e si dice UNA cosa sola (prima comparivano insieme «installato» e «non installato»).
        self.esito.setText(_t("Driver installato: controllo che Windows veda il cavo…"))
        self.esito.setStyleSheet(f"color: {GRIGIO};")
        self._tentativi = 0
        self._verifica_cavo()

    def _verifica_cavo(self) -> None:
        componente = self._in_verifica
        nome = "VB-Cable" if componente == "vbcable" else "Hi-Fi Cable"
        self.aggiorna()
        if not self._manca(componente):
            self.esito.setText(_t('✓ {nome} installato e pronto.', nome=nome))
            self.esito.setStyleSheet(f"color: {VERDE};")
        elif self._tentativi < 12 and not (componente == "hificable" and self._tentativi >= 4):
            self._tentativi += 1
            QTimer.singleShot(1000, self._verifica_cavo)
            return
        else:
            self._da_riavviare.add(componente)
            cavi_in_attesa.segna(componente)
            self.aggiorna()
            if cavi_in_attesa.sessione_remota():
                self.esito.setText(_t('{nome}: driver installato. ', nome=nome) + cavi_in_attesa.SESSIONE_REMOTA)
                self.esito.setStyleSheet(f"color: {AMBRA};")
                self.pulsante_primo.setEnabled(True)
                self.pulsante_secondo.setEnabled(True)
                return
            riprendi_dopo_riavvio()
            self.esito.setText(_t('{nome}: driver installato. Per usarlo serve riavviare il PC: premi «Riavvia ora e riprendi» (salva prima il lavoro aperto). Dopo il riavvio questa configurazione si riapre da sola e riprende da qui.', nome=nome))
            self.esito.setStyleSheet(f"color: {AMBRA};")
            self.pulsante_riavvia.show()
        self.pulsante_primo.setEnabled(True)
        self.pulsante_secondo.setEnabled(True)

    def _riavvia(self):
        from PySide6.QtWidgets import QMessageBox
        risposta = QMessageBox.question(self, _t("Riavvia il PC"), _t("Riavvio il PC tra 10 secondi? Salva prima il lavoro "
                                        "aperto. Dopo il riavvio la configurazione riparte da sola."))
        if risposta != QMessageBox.StandardButton.Yes:
            return
        riprendi_dopo_riavvio()
        subprocess.Popen(["shutdown", "/r", "/t", "10", "/c", "Call Bridge Translator: riavvio per i cavi audio"],
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.guida.reject()

    def _riprova(self):
        if self._in_verifica:
            self._installa(self._in_verifica)


def _ultimo_errore_del_registro() -> str:
    from vb.migrazione_nome import cartella
    registro = cartella("LOCALAPPDATA", Path.home() / ".local" / "share") / "installazione.log"
    try:
        righe = registro.read_text(encoding="utf-8-sig", errors="replace").splitlines()[-40:]
    except OSError:
        return ""
    errori = [r.split("ERRORE:", 1)[1].strip() for r in righe if "ERRORE:" in r]
    return errori[-1] if errori else ""


SORVEGLIA_PREDEFINITI_S = 300   # dopo un driver, per 5 minuti si ricontrollano i predefiniti a ogni cambio


def installa_driver_vb(componente: str, avanza) -> str:
    """Lancia installa_driver.ps1 come amministratore (Windows chiede il permesso) e aspetta solo lui."""
    nome = "VB-Cable" if componente == "vbcable" else "Hi-Fi Cable"
    if componente == "vbcable":
        avanza(_t("Windows chiede il permesso di amministratore, poi scarico VB-Cable, verifico la firma e lo installo "
               "(se Windows chiede di installare il driver, rispondi Installa)…"))
    else:
        # La finestra di VB-Audio si chiama «ASIO Bridge Installation»: sembra un altro programma (prova sul portatile).
        avanza(_t("Windows chiede il permesso di amministratore, poi scarico {nome} e verifico la firma. Si apre una "
                  "finestra di VB-Audio intitolata «ASIO Bridge Installation»: è l'installatore di {nome}. Premi "
                  "«Install Driver» e, quando ha finito, chiudi la finestra.", nome=nome))
    comando = ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command",
               # -PassThru e WaitForExit: aspetta solo lo script, non i processi che lascia aperti
               # (Start-Process -Wait in PowerShell 5.1 aspetterebbe anche quelli). Lo script gira nascosto.
               f"try {{ $p = Start-Process powershell -Verb RunAs -WindowStyle Hidden -PassThru -ArgumentList "
               f"'-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File','\"{INSTALLA_DRIVER}\"','-Componente','{componente}' }} "
               f"catch {{ exit 2 }}; if (-not $p.WaitForExit(900000)) {{ exit 3 }}; exit $p.ExitCode"]
    # I predefiniti di Windows (Windows spesso rende predefinito il cavo appena installato) si fotografano e si
    # rimettono nel thread della finestra, non qui: vedi PaginaCavi._rimetti_predefiniti_se_cambiati.
    esito = subprocess.run(comando, timeout=960, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if esito.returncode == 0:
        return _t('{nome}: installatore finito.', nome=nome)
    if esito.returncode == 2:
        raise RuntimeError(_t("Permesso di amministratore non concesso: senza, il driver non si può installare."))
    if esito.returncode == 3:
        raise RuntimeError(_t("L'installazione di {nome} non è finita in 15 minuti.", nome=nome))
    motivo = _ultimo_errore_del_registro()
    raise RuntimeError(_t('{nome} non installato', nome=nome) + (f": {motivo}" if motivo else "."))


def _nel_registro(titolo: str, *testi: str) -> None:
    """Accoda al registro di installazione (%LOCALAPPDATA%\\CallBridgeTranslator\\installazione.log)."""
    if not os.environ.get("LOCALAPPDATA"):
        return   # fuori da Windows (test): mai un registro nella cartella corrente
    from vb.migrazione_nome import cartella
    registro = cartella("LOCALAPPDATA", Path.home() / ".local" / "share") / "installazione.log"
    try:
        registro.parent.mkdir(parents=True, exist_ok=True)
        with registro.open("a", encoding="utf-8") as f:
            f.write(f"=== configurazione: {titolo}\n")
            for testo in testi:
                if testo:
                    f.write(testo.rstrip() + "\n")
    except OSError:
        pass


COMANDO_TOGLI_REGOLE = ("foreach ($N in @('Call Bridge Translator - blocco uscita non locale', 'Call Bridge - blocco uscita non locale', 'VoiceBridge - blocco uscita non locale')) "
                        "{ Get-NetFirewallRule -DisplayName $N -ErrorAction SilentlyContinue | Remove-NetFirewallRule }")


def comando_codificato(testo: str) -> str:
    """Per powershell -EncodedCommand: UTF-16LE in base64 (niente apici o virgolette da sistemare)."""
    import base64
    return base64.b64encode(testo.encode("utf-16-le")).decode("ascii")


def togli_regola_firewall(avanza) -> bool:
    """Toglie la regola «solo locale» di Call Bridge Translator (serve l'amministratore: Windows chiede il permesso).
    True se tolta."""
    if sys.platform != "win32":
        return False
    avanza(_t("Il firewall di Windows blocca lo scaricamento (regola «solo locale» di Call Bridge Translator): la tolgo. "
           "Windows ti chiede il permesso: rispondi Sì."))
    # Da amministratore gira solo un comando fisso scritto qui, mai script o python.exe della cartella del
    # programma (scrivibile da ogni programma dell'utente: revisione di sicurezza M2).
    comando = ["powershell", "-NoProfile", "-NonInteractive", "-Command",
               f"try {{ $p = Start-Process powershell -Verb RunAs -WindowStyle Hidden -PassThru -ArgumentList "
               f"'-NoProfile','-NonInteractive','-EncodedCommand','{comando_codificato(COMANDO_TOGLI_REGOLE)}' }} "
               f"catch {{ exit 2 }}; if (-not $p.WaitForExit(120000)) {{ exit 3 }}; exit $p.ExitCode"]
    try:
        esito = subprocess.run(comando, timeout=180, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        esito = subprocess.CompletedProcess(comando, 3)
    _nel_registro(f"configurazione: rimozione della regola del firewall, codice {esito.returncode}"
                  + (" (permesso negato)" if esito.returncode == 2 else ""))
    return esito.returncode == 0


def installa_librerie_cuda(avanza) -> str:
    """pip install delle librerie CUDA fissate con le impronte (requirements-cuda.lock), come il passo 3 del setup."""
    elenco = CARTELLA / "installer" / "requirements-cuda.lock"
    python = Path(sys.executable)
    if python.name.lower() == "pythonw.exe":
        python = python.with_name("python.exe")
    if not elenco.is_file():
        raise RuntimeError("manca requirements-cuda.lock: rilancia il setup di Call Bridge Translator.")
    avanza(_t("La scheda video NVIDIA c'è ma mancano le sue librerie CUDA: le scarico e le installo (circa 1 GB, "
           "qualche minuto)…"))
    comando = [str(python), "-m", "pip", "install", "--disable-pip-version-check", "--no-warn-script-location",
               "--require-hashes", "--progress-bar", "off", "--retries", "5", "--timeout", "60", "-r", str(elenco)]
    for tentativo in (1, 2):
        try:
            esito = subprocess.run(comando, capture_output=True, text=True, timeout=1800,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.TimeoutExpired:
            raise RuntimeError(_t("lo scaricamento non è finito in 30 minuti.")) from None
        _nel_registro(f"pip CUDA, tentativo {tentativo}, codice {esito.returncode}", esito.stdout, esito.stderr)
        if esito.returncode == 0:
            break
        if "10051" in (esito.stdout or "") + (esito.stderr or ""):
            # La regola «solo locale» del firewall blocca pip: la si toglie da qui (Windows chiede il permesso),
            # poi si riprova. Prima della 1.7.11 si diceva solo «rilancia il setup».
            if tentativo == 2 or not togli_regola_firewall(avanza):
                from vb.certificati import FIREWALL
                raise RuntimeError(FIREWALL)
            continue
        avanza(_t("Non è riuscito al primo colpo: riprovo…"))
    else:
        # Il testo di pip (per esempio «No matching distribution found…») va nel registro, non a video.
        raise RuntimeError(_t("lo scaricamento o l'installazione non sono riusciti (i dettagli sono nel registro "
                           "di installazione)."))
    return _t("Librerie CUDA installate.")


def installa_ollama(avanza) -> str:
    """Solo il passo 4 di installa_dipendenze.ps1 (scarica, verifica la firma «Ollama», installa per l'utente),
    nascosto e senza amministratore."""
    if sys.platform != "win32" or not INSTALLA_DIPENDENZE.is_file():
        raise RuntimeError(_t("qui l'installazione automatica non è disponibile: rilancia il setup di Call Bridge Translator."))
    avanza(_t("Scarico Ollama, verifico la firma e lo installo (qualche minuto)…"))
    comando = ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
               "-File", str(INSTALLA_DIPENDENZE), "-Cartella", str(CARTELLA), "-SoloOllama"]
    try:
        esito = subprocess.run(comando, timeout=1200, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise RuntimeError(_t("l'installazione non è finita in 20 minuti.")) from None
    if esito.returncode != 0:
        motivo = _ultimo_errore_del_registro()
        raise RuntimeError((motivo.rstrip(".") + ".") if motivo else _t("errore durante l'installazione."))
    return _t("Ollama installato.")


# ---------------------------------------------------------------------------------------------- 3. microfono e cuffie

class PaginaAudio(Pagina):
    def __init__(self):
        super().__init__("3. Microfono e cuffie", _t("Scegli il microfono e le cuffie che usi in call, poi fai la prova: "
                                                   "parli 3 secondi e ti riascolti in cuffia."))
        self.microfono = tendina_scorrevole(QComboBox())
        self.cuffie = tendina_scorrevole(QComboBox())
        for etichetta, tendina in (("Microfono", self.microfono), ("Cuffie", self.cuffie)):
            riga = QHBoxLayout()
            nome = QLabel(etichetta)
            nome.setMinimumWidth(90)
            riga.addWidget(nome)
            riga.addWidget(tendina, 1)
            self.corpo.addLayout(riga)
        self.avvisi = _nota("", AMBRA)
        self.prova = QPushButton(_t("Prova: parla 3 secondi"))
        self.prova.clicked.connect(self._prova)
        self.ricontrolla = QPushButton(_t("Ricontrolla"))
        self.ricontrolla.clicked.connect(self._ricontrolla)
        self.stato = _nota()
        self.barra = QProgressBar()
        self.barra.hide()
        self.lavoro = Lavoro(self.stato, self.barra, self._fine_prova)
        self.corpo.addWidget(self.avvisi)
        riga = QHBoxLayout()
        riga.addWidget(self.prova)
        riga.addWidget(self.ricontrolla)
        riga.addStretch(1)
        self.corpo.addLayout(riga)
        self.corpo.addWidget(self.barra)
        self.corpo.addWidget(self.stato)
        self.corpo.addStretch(1)

    def _ricontrolla(self):
        self.guida.rileva_dispositivi()
        self.initializePage()

    def aggiorna_da_solo(self):
        g = self.guida
        if self.lavoro.in_corso or not g.dispositivi_cambiati():
            return
        # le scelte fatte a mano nelle tendine restano, se il dispositivo c'è ancora
        if self.microfono.currentText():
            g.proposta.microfono = self.microfono.currentText()
        if self.cuffie.currentText():
            g.proposta.cuffie = self.cuffie.currentText()
        self._ricontrolla()

    def initializePage(self):
        g = self.guida
        ingressi, uscite = g.ingressi, g.uscite
        from vb.interprete_cuffie import cavo_virtuale
        for tendina, nomi, scelto in ((self.microfono, ingressi, g.proposta.microfono),
                                      (self.cuffie, uscite, g.proposta.cuffie)):
            tendina.clear()
            for n in nomi:
                if not cavo_virtuale(n):
                    tendina.addItem(n)
            tendina.setCurrentText(scelto)
        avvisi = list(g.proposta.avvisi)
        manca_mic, mancano_cuffie = self.microfono.count() == 0, self.cuffie.count() == 0
        if manca_mic:
            avvisi.insert(0, _t("Nessun microfono trovato. Collega le cuffie con microfono (o un microfono): la pagina "
                             "si aggiorna da sola. Puoi anche andare avanti e sceglierlo dopo nelle impostazioni."))
        if mancano_cuffie:
            avvisi.insert(0, _t("Nessuna cuffia o altoparlante trovato. Collegali: la pagina si aggiorna da sola."))
        self.avvisi.setText("\n".join(avvisi))
        self.avvisi.setVisible(bool(avvisi))
        self.prova.setEnabled(not (manca_mic or mancano_cuffie))
        self.prova.setToolTip(_t("Serve un microfono e delle cuffie") if not self.prova.isEnabled() else "")
        if not (manca_mic or mancano_cuffie):
            self.stato.setText(_t("Ho scelto quelli che sembrano le tue cuffie: se non sono giusti cambiali qui sopra."))
            self.stato.setStyleSheet(f"color: {GRIGIO};")
        else:
            self.stato.setText("")

    def validatePage(self):
        g = self.guida
        g.proposta.microfono = self.microfono.currentText()
        g.proposta.cuffie = self.cuffie.currentText()
        return True

    def _prova(self):
        microfono, cuffie = self.microfono.currentText(), self.cuffie.currentText()

        def prova(avanzamento):
            import numpy as np
            from vb.cattura_audio_windows import _sc, _trova
            sc = _sc()
            mic = _trova(sc.all_microphones(), microfono)
            out = _trova(sc.all_speakers(), cuffie)
            if mic is None or out is None:
                raise RuntimeError(_t("dispositivo non trovato: ricollega le cuffie e riapri la configurazione"))
            avanzamento(_t("Parla adesso…"), None)
            audio = mic.record(samplerate=48000, numframes=48000 * 3, channels=1)[:, 0]
            livello = float(np.sqrt(np.mean(audio ** 2)))
            picco = float(np.max(np.abs(audio))) if len(audio) else 0.0
            avanzamento(_t("Ti faccio riascoltare…"), None)
            out.play(np.clip(audio * (0.25 / max(picco, 1e-3)), -1, 1), samplerate=48000)
            if livello < 0.003:
                return "basso"
            if picco > 0.98:
                return "saturo"
            return "ok"

        self.prova.setEnabled(False)
        self.lavoro.avvia(prova)

    def _fine_prova(self, ok: bool, esito: str):
        self.prova.setEnabled(self.microfono.count() > 0 and self.cuffie.count() > 0)
        if not ok:
            self.stato.setText(_t('Prova non riuscita: {esito}', esito=esito))
            self.stato.setStyleSheet(f"color: {AMBRA};")
        elif esito == "basso":
            self.stato.setText(_t("Ti sento appena: controlla che sia il microfono giusto e non sia in muto "
                               "(tasto sul cavo o sulla cuffia)."))
            self.stato.setStyleSheet(f"color: {AMBRA};")
        elif esito == "saturo":
            self.stato.setText(_t("Il microfono satura: abbassane il volume in Impostazioni audio di Windows "
                               "(proprietà del microfono, livelli ~70%)."))
            self.stato.setStyleSheet(f"color: {AMBRA};")
        else:
            self.stato.setText(_t("Microfono a posto. Ti sei sentito in cuffia? Se no, scegli altre cuffie e riprova."))
            self.stato.setStyleSheet(f"color: {VERDE};")


# ---------------------------------------------------------------------------------------------- 4. Ollama

# Quanto pesa lo scaricamento di ogni modello (GB, libreria di Ollama, quantizzazione di serie).
PESO_MODELLI_GB = {"qwen3:0.6b": 0.5, "qwen3:1.7b": 1.4, "qwen3:4b": 2.5, "qwen3:4b-instruct-2507-q4_k_m": 2.5, "qwen3:8b": 5.2, "qwen3:14b": 9.3}


def _numero(valore: float) -> str:
    """2.5 -> «2,5» nelle lingue che usano la virgola, «2.5» nelle altre."""
    from vb.interfaccia import lingua
    testo = f"{valore:g}"
    return testo.replace(".", ",") if lingua() in ("it", "es", "fr", "de", "pt", "ru", "tr", "id", "vi") else testo


class PaginaOllama(Pagina):
    def __init__(self):
        super().__init__("4. Traduzione", _t("La traduzione la fa Ollama, sul tuo PC: deve essere acceso e avere il modello."))
        self.stato = _nota()
        self.azione = QPushButton()
        self.azione.clicked.connect(self._azione)
        self.barra = QProgressBar()
        self.barra.hide()
        self.dettaglio = _nota()
        self.lavoro = Lavoro(self.dettaglio, self.barra, self._fine)
        self.corpo.addWidget(self.stato)
        self.corpo.addWidget(self.azione, 0, Qt.AlignmentFlag.AlignLeft)
        self.corpo.addWidget(self.barra)
        self.corpo.addWidget(self.dettaglio)
        # Traduzione di prova appena il modello c'è: prova sul portatile della 1.12.0, qwen3:4b ragionava invece di
        # tradurre e lo si è scoperto solo in call. Non blocca «Avanti»: dice cosa non va.
        self.prova = _nota()
        self._segnali_prova = _Segnali()
        self._segnali_prova.fine.connect(self._fine_prova)
        self._provato = ""
        self.corpo.addWidget(self.prova)
        self.corpo.addWidget(_nota(_t("Ollama parte da solo all'accensione del PC (icona vicino all'orologio). "
                                   "Se lo chiudi, Call Bridge Translator non può tradurre.")))
        self.corpo.addStretch(1)
        self._stato = ""
        self._avvio_automatico = False
        # Modello trovato manomesso dalla traduzione di prova. Banco 1.12.8: il timer rileggeva lo stato di Ollama
        # («pronto»), rimetteva la spunta verde e nascondeva «Riscarica». Resta bloccato finché non è riscaricato.
        self._bloccato = ""

    def isComplete(self):
        return not self.lavoro.in_corso and self._stato != "manomesso"

    def _stato_vero(self, stato: str) -> str:
        return "manomesso" if stato == "pronto" and self._bloccato == self.guida.motori.modello_ollama else stato

    def _mostra_bloccato(self) -> None:
        modello = self.guida.motori.modello_ollama
        self._stato = "manomesso"
        self.stato.setText(_t("✗ Il modello {modello} non è quello ufficiale: riscaricalo pulito prima di andare avanti.",
                              modello=modello))
        self.stato.setStyleSheet(f"color: {ROSSO};")
        self.azione.setText(_t("Riscarica {modello} pulito", modello=modello))
        self.azione.setVisible(True)
        self.azione.setEnabled(not self.lavoro.in_corso)
        self.completeChanged.emit()

    def initializePage(self):
        self.aggiorna()
        # Il setup installa Ollama ma non lo accende (prova sul portatile della 1.12.0): lo si accende da soli, una
        # volta. Se non parte, resta il pulsante «Avvia Ollama».
        if self._stato == "spento" and not self._avvio_automatico:
            self._avvio_automatico = True
            self._azione()

    def aggiorna(self):
        g = self.guida
        stato, _ = stato_ollama(g.imp.indirizzo_ollama, g.motori.modello_ollama)
        self._stato = self._stato_vero(stato)
        modello = g.motori.modello_ollama
        if self._stato == "manomesso":
            self._mostra_bloccato()
            return
        peso = PESO_MODELLI_GB.get(modello.lower())
        scarica = (_t("Scarica {modello} (circa {gb} GB)", modello=modello, gb=_numero(peso)) if peso
                   else _t("Scarica {modello}", modello=modello))
        testi = {
            "assente": (_t("✗ Ollama non è installato."), _t("Installa Ollama")),
            "spento": (_t("✗ Ollama è installato ma spento."), _t("Avvia Ollama")),
            "senza_modello": (_t('✗ Ollama è acceso ma manca il modello {modello_ollama}.', modello_ollama=g.motori.modello_ollama),
                              scarica),
            "pronto": (_t("✓ Ollama è acceso e ha {modello}.", modello=modello), ""),
        }
        testo, azione = testi[self._stato]
        self.stato.setText(testo)
        self.stato.setStyleSheet(f"color: {VERDE if self._stato == 'pronto' else AMBRA};")
        self.azione.setText(azione)
        self.azione.setVisible(bool(azione))
        self.completeChanged.emit()
        if self._stato == "pronto" and self._provato != modello:
            self._prova_traduzione(modello)

    def _prova_traduzione(self, modello: str) -> None:
        from vb.traduzione_motori import ModelloCheRagiona, prova_traduzione
        from vb.verifica_ollama import ModelloManomesso
        self._manomesso = False
        self._provato = modello
        self.prova.setText(_t("Provo una traduzione…"))
        self.prova.setStyleSheet(f"color: {GRIGIO};")
        indirizzo = self.guida.imp.indirizzo_ollama

        def corpo():
            try:
                secondi, tradotto = prova_traduzione(indirizzo, modello)
                testo = (_t("✓ Traduzione di prova riuscita in {secondi} s: «{tradotto}»", secondi=_numero(round(secondi, 1)), tradotto=tradotto) if secondi <= 8
                         else _t("Traduzione di prova riuscita ma lenta ({secondi} s): in call le frasi arriveranno in ritardo.", secondi=_numero(round(secondi, 1))))
                self._segnali_prova.fine.emit(secondi <= 8, testo)
            except ModelloManomesso as e:
                # Stesso nome, contenuto diverso da quello ufficiale: si toglie e si riscarica pulito.
                self._manomesso = e.esito.stato == "manomesso"
                self._segnali_prova.fine.emit(False, testo_modello_bloccato(modello, e.esito))
            except ModelloCheRagiona:
                self._segnali_prova.fine.emit(False, _t("✗ Il modello {modello} scrive il suo ragionamento invece della traduzione: in call non va. Da PowerShell «ollama pull {consigliato}», poi sceglilo in Impostazioni, Motori, Traduzione.", modello=modello, consigliato=MODELLO_SENZA_RAGIONAMENTO))
            except Exception as e:  # noqa: BLE001 - il messaggio va all'utente, in parole semplici
                self._segnali_prova.fine.emit(False, _t("✗ La traduzione di prova non è riuscita: {messaggio}", messaggio=spiega_errore(e)))

        threading.Thread(target=corpo, daemon=True).start()

    def _fine_prova(self, ok: bool, testo: str) -> None:
        self.prova.setText(testo)
        self.prova.setStyleSheet(f"color: {VERDE if ok else ROSSO if getattr(self, '_manomesso', False) else AMBRA};")
        if getattr(self, "_manomesso", False):
            self._bloccato = self.guida.motori.modello_ollama
            self._mostra_bloccato()

    def _azione(self):
        g = self.guida
        if self._stato == "assente":
            # Prima apriva la pagina di Ollama: ora lo installa da qui, con la firma verificata, come il setup.
            self.azione.setEnabled(False)
            self.lavoro.avvia(installa_ollama)
        elif self._stato == "spento":
            avvia_ollama()
            self.azione.setEnabled(False)
            self._aspetta_ollama()
        elif self._stato == "senza_modello":
            self.azione.setEnabled(False)
            modello = g.motori.modello_ollama
            self.lavoro.avvia(lambda av: scarica_modello_ollama(g.imp.indirizzo_ollama, modello, av, timeout=60))
        elif self._stato == "manomesso":
            from vb.verifica_ollama import elimina
            self.azione.setEnabled(False)
            modello = g.motori.modello_ollama
            self._provato = ""   # a scaricamento finito si rifà la traduzione di prova, col controllo

            def riscarica(av):
                elimina(g.imp.indirizzo_ollama, modello)
                scarica_modello_ollama(g.imp.indirizzo_ollama, modello, av, timeout=60)
            self.lavoro.avvia(riscarica)

    def aggiorna_da_solo(self):
        if self.lavoro.in_corso or not self.azione.isEnabled():
            return   # scaricamento o attesa dell'avvio già in corso: ci pensano loro
        g = self.guida
        stato, _ = stato_ollama(g.imp.indirizzo_ollama, g.motori.modello_ollama, timeout=1.0)
        if self._stato_vero(stato) != self._stato:
            self.aggiorna()

    def _aspetta_ollama(self, fino_a: float | None = None) -> None:
        """Ricontrolla ogni secondo fino a ATTESA_OLLAMA_S. Prova della 1.7.8 sul PC: si ricontrollava una volta
        sola dopo 4 s, Ollama si è acceso dopo e la pagina è rimasta su «spento» per sempre."""
        import time
        adesso = time.monotonic()
        if fino_a is None:
            fino_a = adesso + ATTESA_OLLAMA_S
        g = self.guida
        stato, _ = stato_ollama(g.imp.indirizzo_ollama, g.motori.modello_ollama, timeout=1.0)
        if stato not in ("assente", "spento"):
            self.dettaglio.setText(_t("Ollama acceso."))
            self.azione.setEnabled(True)
            self.aggiorna()
            return
        if adesso >= fino_a:
            self.dettaglio.setText(_t('Ollama non si è acceso entro {ATTESA_OLLAMA_S} secondi. Premi di nuovo «Avvia Ollama»; se non basta, riavvia il PC e riapri questa configurazione.', ATTESA_OLLAMA_S=ATTESA_OLLAMA_S))
            self.azione.setEnabled(True)
            self.aggiorna()
            return
        self.dettaglio.setText(_t('Avvio Ollama… (aspetto al massimo altri {valore} s)', valore=int(fino_a - adesso) + 1))
        QTimer.singleShot(1000, lambda: self._aspetta_ollama(fino_a))

    def _fine(self, ok: bool, messaggio: str):
        self.azione.setEnabled(True)
        if self._stato == "assente":
            if ok:
                avvia_ollama()
                self.azione.setEnabled(False)
                self._aspetta_ollama()
            else:
                self.dettaglio.setText(_t('Installazione di Ollama non riuscita: {messaggio} Premi di nuovo «Installa Ollama» per riprovare.', messaggio=messaggio))
                self.aggiorna()
            return
        self.dettaglio.setText(_t("Modello scaricato.") if ok else _t('Scaricamento non riuscito: {messaggio}', messaggio=messaggio))
        if ok and self._stato == "manomesso":
            self._bloccato = ""   # riscaricato pulito: la traduzione di prova (col controllo) lo verifica di nuovo
            self._provato = ""
        self.aggiorna()


# ---------------------------------------------------------------------------------------------- 5. voci e Whisper

class PaginaModelli(Pagina):
    def __init__(self):
        super().__init__(_t("5. Lingue, voci e riconoscimento"),
                         _t("Scegli le due lingue della call. Scarico le voci Piper per quelle lingue (più italiano e "
                         "inglese) e il modello Whisper. Ogni file viene registrato con la sua impronta SHA-256."))
        self.mia_lingua, self.lingua_loro = QComboBox(), QComboBox()
        for tendina in (self.mia_lingua, self.lingua_loro):
            for codice, nome in elenco_con_livello().items():   # «… (sperimentale)» sotto soglia o non misurate
                tendina.addItem(nome, codice)
            tendina_scorrevole(tendina)
        riga = QHBoxLayout()
        for etichetta, tendina in ((_t("Io parlo"), self.mia_lingua), (_t("Loro parlano"), self.lingua_loro)):
            riga.addWidget(QLabel(etichetta))
            riga.addWidget(tendina, 1)
            riga.addSpacing(12)
        self.corpo.addLayout(riga)
        self.livello = _nota()
        self.corpo.addWidget(self.livello)
        self.stato = _nota()
        self.barra = QProgressBar()
        self.barra.hide()
        self.esito = _nota()
        self.scarica = QPushButton(_t("Scarica"))
        self.scarica.clicked.connect(self._scarica)
        self.lavoro = Lavoro(self.stato, self.barra, self._fine)
        self.corpo.addWidget(self.scarica, 0, Qt.AlignmentFlag.AlignLeft)
        self.corpo.addWidget(self.barra)
        self.corpo.addWidget(self.stato)
        self.corpo.addWidget(self.esito)
        self.corpo.addStretch(1)
        self.fatto = False

    def lingue_con_voce(self) -> dict[str, str]:
        """{lingua: voce Piper} da avere: italiano, inglese e le due lingue scelte, se hanno una voce."""
        from vb.scaricamento import voce_piper_per
        g = self.guida
        lingue = dict.fromkeys(("it", "en", g.imp.mia_lingua, g.imp.lingua_interlocutore))
        return {lingua: voce for lingua in lingue if (voce := voce_piper_per(lingua))}

    def _scegli(self, tendina: QComboBox, codice: str) -> None:
        indice = tendina.findData(codice)
        tendina.blockSignals(True)
        tendina.setCurrentIndex(max(0, indice))
        tendina.blockSignals(False)

    def _lingue_cambiate(self, *_):
        g = self.guida
        g.imp = replace(g.imp, mia_lingua=self.mia_lingua.currentData(), lingua_interlocutore=self.lingua_loro.currentData())
        self._aggiorna_lingue()
        if not self.lavoro.in_corso:
            self.initializePage(scarica_da_solo=False)

    def _aggiorna_lingue(self):
        from vb.lingue import descrivi_coppia
        g = self.guida
        uguali = g.imp.mia_lingua == g.imp.lingua_interlocutore
        self.livello.setText(_t("Le due lingue coincidono: non c'è niente da tradurre.") if uguali else
                             descrivi_coppia(g.imp.mia_lingua, g.imp.lingua_interlocutore))
        self.livello.setStyleSheet(f"color: {AMBRA if uguali else TESTO};")

    def initializePage(self, scarica_da_solo: bool = True):
        g = self.guida
        if not getattr(self, "_collegata", False):
            self.mia_lingua.currentIndexChanged.connect(self._lingue_cambiate)
            self.lingua_loro.currentIndexChanged.connect(self._lingue_cambiate)
            self._collegata = True
        self._scegli(self.mia_lingua, g.imp.mia_lingua)
        self._scegli(self.lingua_loro, g.imp.lingua_interlocutore)
        self._aggiorna_lingue()
        installate = g.imp.percorsi_voci()
        voci_ok = all(installate.get(lingua) and Path(installate[lingua]).is_file()
                      and Path(installate[lingua]).stem == voce for lingua, voce in self.lingue_con_voce().items())
        from vb.integrita_modelli import cartella_modelli
        whisper_ok = (cartella_modelli() / f"whisper-{g.motori.modello_whisper}" / "model.bin").exists()
        self.fatto = voci_ok and whisper_ok
        self.esito.setText(_t("✓ Voci e Whisper già presenti.") if self.fatto else
                           _t('Da scaricare: {valore}{valore2}', valore=_t('voci Piper') + ', ' if not voci_ok else '', valore2='Whisper ' + g.motori.modello_whisper if not whisper_ok else '').rstrip(", "))
        self.scarica.setVisible(not self.fatto)
        self.completeChanged.emit()
        if not self.fatto and scarica_da_solo:
            QTimer.singleShot(300, self._scarica)  # parte da solo: è il passo più lungo

    def isComplete(self):
        return self.fatto or not self.lavoro.in_corso

    def _scarica(self):
        g = self.guida
        nome_whisper = g.motori.modello_whisper

        da_avere = self.lingue_con_voce()

        def lavoro(avanzamento):
            from vb.integrita_modelli import MANIFEST, assicura_whisper, verifica_file_singoli
            from vb.scaricamento import scarica_voce_piper
            cartella = imp_mod.cartella_dati() / "voci"
            cartella.mkdir(parents=True, exist_ok=True)
            percorsi = {}
            for lingua, voce in da_avere.items():
                avanzamento(_t('Voce {voce}: mi collego…', voce=voce))
                # Con avanzamento in MB, tempo massimo sulla connessione ferma e ripresa (prima: urlopen senza
                # tempo massimo, fermo 15 minuti nella prova della 1.7.3).
                onnx = scarica_voce_piper(voce, cartella, avanzamento)
                problemi = verifica_file_singoli([onnx, onnx.with_name(onnx.name + ".json")], cartella)
                if problemi:
                    raise RuntimeError(_t('{voce} non corrisponde alle impronte registrate ({valore})', voce=voce, valore=cartella / MANIFEST))
                percorsi[lingua] = str(onnx)
            altre = {**g.imp.voci_piper, **{k: v for k, v in percorsi.items() if k not in ("en", "it")}}
            g.imp = replace(g.imp, voce_piper_en=percorsi.get("en", g.imp.voce_piper_en),
                            voce_piper_it=percorsi.get("it", g.imp.voce_piper_it), voci_piper=altre)
            avanzamento(_t('Whisper {nome_whisper}: mi collego…', nome_whisper=nome_whisper))
            # Stesso scaricatore delle voci: velocità sugli ultimi 5 s, riapertura delle connessioni lente.
            assicura_whisper(nome_whisper, avanzamento=avanzamento)
            return ""

        self.scarica.setEnabled(False)
        self.lavoro.avvia(lavoro)
        self.completeChanged.emit()

    def _fine(self, ok: bool, messaggio: str):
        self.scarica.setEnabled(True)
        self.fatto = ok
        self.stato.setText("")
        self.esito.setText(_t("✓ Voci e Whisper pronti.") if ok else
                           _t('Scaricamento non riuscito. {messaggio} Poi premi Scarica.', messaggio=messaggio))
        self.esito.setStyleSheet(f"color: {VERDE if ok else AMBRA};")
        self.scarica.setVisible(not ok)
        self.completeChanged.emit()


# ---------------------------------------------------------------------------------------------- 6. videochiamata

class PaginaVideochiamata(Pagina):
    def __init__(self):
        super().__init__(_t("6. Zoom, Teams, Meet"), _t("Nell'app della videochiamata scegli questi dispositivi. "
                                                  "Si fa una volta sola."))
        self.interprete = Casella(_t("Voglio sentire l'interlocutore nella mia lingua in cuffia (modalità interprete)"))
        self.interprete.toggled.connect(self._mostra)
        self.perche_spenta = _nota("", AMBRA)
        self.vai_ai_cavi = QPushButton("< Torna ai cavi (passo 2)")
        self.vai_ai_cavi.clicked.connect(self._torna_ai_cavi)
        self.schede = QTabWidget()
        self.corpo.addWidget(self.interprete)
        riga = QHBoxLayout()
        riga.addWidget(self.perche_spenta, 1)
        riga.addWidget(self.vai_ai_cavi)
        self.corpo.addLayout(riga)
        self.corpo.addWidget(self.schede, 1)
        self.avviso = _nota("", AMBRA)
        self.corpo.addWidget(self.avviso)

    def initializePage(self):
        g = self.guida
        self.interprete.setEnabled(not g.proposta.manca_secondo_cavo)
        self.interprete.setChecked(g.imp.modalita_interprete or not g.proposta.manca_secondo_cavo)
        self._mostra()

    def _mostra(self):
        g = self.guida
        self.schede.clear()
        for app, righe in istruzioni_videochiamata(g.proposta, self.interprete.isChecked()).items():
            pagina = QWidget()
            disposizione = QVBoxLayout(pagina)
            for riga in righe:
                disposizione.addWidget(_nota("• " + riga, "#e6e6e6"))
            disposizione.addStretch(1)
            self.schede.addTab(pagina, app)
        # Una casella spenta senza spiegazione sembra rotta: si dice perché e come accenderla.
        manca = g.proposta.manca_secondo_cavo
        self.perche_spenta.setText(_t("La casella è spenta perché manca il secondo cavo (Hi-Fi Cable). Per accenderla: "
                                   "torna al passo 2, premi «Installa Hi-Fi Cable» (e riavvia se lo chiede), poi "
                                   "torna qui. Senza, Call Bridge Translator funziona lo stesso: traduce solo la tua voce.")
                                   if manca else "")
        self.perche_spenta.setVisible(manca)
        self.vai_ai_cavi.setVisible(manca)
        self.avviso.setText(_t("Il primo cavo (VB-Cable) non si vede ancora: i nomi qui sotto compariranno nell'app "
                            "dopo averlo installato al passo 2 (e dopo il riavvio, se richiesto).")
                            if g.proposta.manca_primo_cavo else "")
        self.avviso.setVisible(g.proposta.manca_primo_cavo)

    def _torna_ai_cavi(self):
        w = self.guida
        while w.currentId() > 1:
            w.back()

    def validatePage(self):
        self.guida.interprete = self.interprete.isChecked() and not self.guida.proposta.manca_secondo_cavo
        return True


# ---------------------------------------------------------------------------------------------- 7. fine

def tasto_leggibile(tasti: str) -> str:
    """«Ctrl+Space» -> «Ctrl+Spazio», come lo si legge sulla tastiera italiana."""
    nomi = {"space": "Spazio", "shift": "Maiusc", "return": "Invio", "enter": "Invio", "meta": "Win"}
    return "+".join(nomi.get(p.lower(), p) for p in (tasti or "").split("+") if p) or "nessuno"


class PaginaFine(Pagina):
    def __init__(self):
        super().__init__("7. Riepilogo", _t("Salvo le impostazioni. Call Bridge Translator resta in «solo locale»: niente esce dal PC."))
        self.mancanze = _nota("", AMBRA)
        self.corpo.addWidget(self.mancanze)
        self.riepilogo = _nota("", TESTO)
        self.avvia = Casella(_t("Avvia Call Bridge Translator adesso"), True)
        self.corpo.addWidget(self.riepilogo)
        self.corpo.addWidget(self.avvia)
        self.corpo.addWidget(_nota(
            _t("Voce clonata ElevenLabs o traduzione con Claude: si attivano dopo, in ⚙ Impostazioni, togliendo "
            "«Solo locale» nella scheda Privacy (poi Salva e riapri). Con «Solo locale» acceso l'elenco delle voci "
            "ElevenLabs resta vuoto apposta: Call Bridge Translator non contatta nessun servizio esterno.")))
        self.rilancia = _nota("")
        self.corpo.addWidget(self.rilancia)
        self.corpo.addStretch(1)

    def initializePage(self):
        g = self.guida
        nuove = g.impostazioni_finali()
        # Dalla prova della 1.9.0: il testo diceva sempre «resta in solo locale» anche con «Solo locale: no»
        # sotto, e «Ctrl+Spazio» anche con un altro tasto salvato.
        self.descrizione.setText(
            _t("Salvo le impostazioni. Call Bridge Translator resta in «solo locale»: niente esce dal PC.") if nuove.solo_locale else
            _t("Salvo le impostazioni. «Solo locale» è spento (scelta tua, in ⚙ › Privacy): i servizi cloud che hai "
            "scelto ricevono il testo delle frasi. La configurazione non lo cambia."))
        self.rilancia.setText(_t('Puoi rilanciare questa configurazione quando vuoi dal menu Start: «Configura Call Bridge Translator». Tasto per parlare: {tasto_leggibile}.', tasto_leggibile=tasto_leggibile(nuove.tasto_parla)))
        audio = g.pagine[2]
        nessun_microfono = audio.microfono.count() == 0
        righe = [_t("Microfono: nessuno trovato") if nessun_microfono else
                 _t("Microfono: {nome}", nome=nuove.microfono or _t("predefinito")),
                 _t("Cuffie: {nome}", nome=nuove.uscita_cuffie or _t("predefinite")),
                 _t('Microfono virtuale (verso la call): {microfono_virtuale}', microfono_virtuale=nuove.microfono_virtuale),
                 _t('Modalità interprete: {valore}', valore=_t('sì, la call arriva da {cavo}', cavo=nuove.cattura_loro) if nuove.modalita_interprete else _t('no')),
                 _t("Whisper: {modello} su scheda video", modello=nuove.modello_whisper) if nuove.whisper_su_gpu else
                 _t("Whisper: {modello} su processore", modello=nuove.modello_whisper),
                 _t('Traduzione: Ollama {modello_ollama}', modello_ollama=nuove.modello_ollama),
                 _t('Solo locale: {valore}', valore=_t('sì') if nuove.solo_locale else _t('no'))]
        self.riepilogo.setText("\n".join(righe))
        # Prima di dire «Fatto» si dice cosa manca, e dove sistemarlo.
        manca = []
        if g.proposta.manca_primo_cavo:
            manca.append(_t("il primo cavo (VB-Cable): passo 2, o riavvia il PC se l'hai appena installato"))
        if nessun_microfono:
            manca.append(_t("un microfono: collega le cuffie con microfono, poi passo 3"))
        if g.pagine[3].lavoro.in_corso or g.pagine[3]._stato not in ("pronto", ""):
            manca.append(_t("il modello di traduzione di Ollama: passo 4"))
        if not g.pagine[4].fatto:
            manca.append(_t("le voci e Whisper (riconoscimento vocale): passo 5, premi Scarica"))
        if manca:
            self.titolo_passo.setText(_t("7. Quasi fatto: manca qualcosa"))
            self.mancanze.setText(_t("Prima di usare Call Bridge Translator manca:\n• ") + "\n• ".join(manca) +
                                  _t("\nPuoi salvare adesso e finire dopo: rilancia «Configura Call Bridge Translator» dal menu Start."))
        else:
            self.titolo_passo.setText(_t("7. Fatto: tutto pronto"))
            self.mancanze.setText("")
        self.mancanze.setVisible(bool(manca))


class ConfigurazioneGuidata(QWizard):
    salvate = Signal(object)

    def __init__(self, pc=None, dispositivi=None):
        super().__init__()
        self.setWindowTitle(_t("Configura Call Bridge Translator"))
        # ClassicStyle: niente intestazione bianca né freccia Aero; colori espliciti per tutta la finestra e per i
        # pulsanti disattivati (prima testo scuro su fondo scuro).
        self.setWizardStyle(QWizard.WizardStyle.ClassicStyle)
        self.setStyleSheet(FOGLIO_STILE + f"""
            QWizard, QWizardPage {{ background: {SFONDO}; color: {TESTO}; }}
            QPushButton:disabled {{ color: {GRIGIO}; background: {CARTA}; border-color: {DISATTIVO}; }}
            QProgressBar {{ color: {TESTO}; background: {CARTA}; border: 1px solid {DISATTIVO}; border-radius: 5px;
                            text-align: center; min-height: 18px; font-weight: 600; }}
            QProgressBar::chunk {{ background: #2F6FED; border-radius: 4px; }}
            QTabBar::tab {{ background: {SFONDO}; color: {GRIGIO}; }}
            QTabBar::tab:selected {{ background: {SFONDO}; color: {TESTO}; font-weight: 600; }}
            QCheckBox {{ color: {TESTO}; }}
            QCheckBox:disabled {{ color: {GRIGIO}; }}
        """)
        self.setMinimumSize(720, 520)
        self.setButtonText(QWizard.WizardButton.NextButton, _t("Avanti") + " >")
        self.setButtonText(QWizard.WizardButton.BackButton, "< " + _t("Indietro"))
        self.setButtonText(QWizard.WizardButton.FinishButton, _t("Salva"))
        self.setButtonText(QWizard.WizardButton.CancelButton, _t("Annulla"))
        self.imp = imp_mod.carica()
        self.pc = pc or rileva_pc()
        self.motori = scegli_motori(self.pc)
        self._dispositivi = dispositivi or dispositivi_audio
        self.ingressi: list[str] = []
        self.uscite: list[str] = []
        self.proposta = None
        self.interprete = self.imp.modalita_interprete
        self.rileva_dispositivi()
        self._orologio = QTimer(self)
        self._orologio.setInterval(AGGIORNA_OGNI_MS)
        self._orologio.timeout.connect(self._aggiorna_da_solo)
        self._orologio.start()
        self.pagine = [PaginaPC(), PaginaCavi(), PaginaAudio(), PaginaOllama(), PaginaModelli(),
                       PaginaVideochiamata(), PaginaFine()]
        for p in self.pagine:
            self.addPage(p)

    def dispositivi_cambiati(self) -> bool:
        """True se Windows ora vede dispositivi diversi da quelli dell'ultimo controllo."""
        try:
            ingressi, uscite = self._dispositivi()
        except Exception:  # noqa: BLE001 - un errore di enumerazione non deve rompere l'aggiornamento automatico
            return False
        return (list(ingressi), list(uscite)) != (list(self.ingressi), list(self.uscite))

    def _aggiorna_da_solo(self) -> None:
        """Ogni pagina si aggiorna da sola mentre è aperta (richiesto dopo la prova della 1.7.8: la spunta verde
        di Ollama compariva solo tornando indietro e avanti)."""
        funzione = getattr(self.currentPage(), "aggiorna_da_solo", None)
        if funzione is None or not self.isVisible():
            return
        try:
            funzione()
        except Exception:  # noqa: BLE001
            pass

    def rileva_dispositivi(self) -> None:
        self.ingressi, self.uscite = self._dispositivi()
        precedente = self.proposta
        self.proposta = proponi_dispositivi(self.ingressi, self.uscite, self.imp if self.imp.microfono else None)
        if precedente is not None:  # le scelte fatte a mano al passo 3 restano
            for campo in ("microfono", "cuffie"):
                valore = getattr(precedente, campo)
                if valore and valore in (self.ingressi if campo == "microfono" else self.uscite):
                    setattr(self.proposta, campo, valore)

    def impostazioni_finali(self):
        nuove = impostazioni_proposte(self.imp, self.proposta, self.motori)
        return replace(nuove, modalita_interprete=self.interprete, lingua_interfaccia=lingua_interfaccia_scelta())

    def accept(self):
        nuove = self.impostazioni_finali()
        imp_mod.salva(nuove)
        self.salvate.emit(nuove)
        if self.pagine[-1].avvia.isChecked() and not os.environ.get("VB_SENZA_DISPOSITIVI"):
            principale = CARTELLA / "voice_bridge.py"
            pythonw = Path(sys.executable).with_name("pythonw.exe")
            eseguibile = str(pythonw if pythonw.is_file() else sys.executable)
            ambiente = {k: v for k, v in os.environ.items() if k != interfaccia.VARIABILE}
            subprocess.Popen([eseguibile, str(principale)], cwd=str(CARTELLA), env=ambiente,
                             creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
        super().accept()


def lingua_interfaccia_scelta() -> str:
    """La lingua dell'interfaccia scelta in questa configurazione ("" = quella di Windows)."""
    forzata = os.environ.get(interfaccia.VARIABILE)
    if forzata is not None:
        return "" if forzata == interfaccia.COME_WINDOWS else forzata
    return imp_mod.carica().lingua_interfaccia


def riapri_in_lingua(codice: str) -> None:
    """Riapre la configurazione nella lingua scelta: i testi sono già scritti, si rifanno solo ripartendo."""
    if codice == lingua_interfaccia_scelta():
        return
    ambiente = dict(os.environ, **{interfaccia.VARIABILE: codice or interfaccia.COME_WINDOWS})
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), *sys.argv[1:]], env=ambiente,
                     creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
    app = QApplication.instance()
    if app is not None:
        app.quit()


CHIAVE_RUNONCE = r"Software\Microsoft\Windows\CurrentVersion\RunOnce"
NOME_RUNONCE = "CallBridgeTranslatorConfigura"   # prima «CallBridgeConfigura» e «VoiceBridgeConfigura» (li toglie vb/migrazione_nome.py)


def riprendi_dopo_riavvio() -> bool:
    """Chiede a Windows di riaprire la configurazione al prossimo accesso (RunOnce dell'utente, niente
    amministratore; Windows cancella la voce da solo dopo averla usata)."""
    if sys.platform != "win32":
        return False
    import winreg
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    comando = f'"{pythonw if pythonw.is_file() else sys.executable}" "{Path(__file__).resolve()}" --dopo-riavvio'
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, CHIAVE_RUNONCE) as chiave:
            winreg.SetValueEx(chiave, NOME_RUNONCE, 0, winreg.REG_SZ, comando)
        return True
    except OSError:
        return False


def main() -> int:
    usa_certificati_di_sistema()
    from vb import migrazione_nome
    imp_mod.cartella_dati()          # dati di prima (cartella «VoiceBridge») sotto il nome nuovo
    migrazione_nome.migra_tutto()    # e le chiavi nel Credential Manager
    app = QApplication.instance() or QApplication(sys.argv)
    from vb.tema import applica_direzione, applica_icona
    applica_icona(app)
    applica_direzione(app)
    guida = ConfigurazioneGuidata()
    if "--dopo-riavvio" in sys.argv:
        guida.setStartId(1)   # si riparte dai cavi: si vede il ✓ e si prosegue
    guida.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
