"""Finestra «Modelli di traduzione» (Impostazioni, Motori): scaricare con Ollama un modello di traduzione.

Due sezioni ben distinte: «Verificati da Call Bridge Translator» (impronta ufficiale nostra, controllata dopo lo scaricamento e a
ogni avvio) e «Verificati solo da Ollama» (libreria ufficiale di Ollama, che controlla i pezzi scaricati; un file
cambiato dopo non si riconoscerebbe). In fondo un campo per qualunque altro modello della libreria di Ollama.
Si apre anche scegliendo dalla tendina di Motori un modello segnato «da scaricare».

Si apre dal pulsante accanto al Modello Ollama. Per ogni modello di vb/catalogo_modelli dice se su questo PC è
consigliato, ci sta o serve una scheda più grande, quanto pesa e quanto spazio c'è sul disco. «Scarica e prova»
scarica, verifica l'impronta ufficiale e fa una traduzione di prova; solo se tutto riesce il nome passa nel campo
Modello Ollama, e diventa il modello in uso quando si preme Salva. Il modello di prima resta in Ollama.
"""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (QDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QProgressBar, QPushButton,
                               QFrame, QScrollArea, QVBoxLayout, QWidget)

from . import catalogo_modelli as cat
from .interfaccia import t as _t
from .tema import AMBRA, GRIGIO, ROSSO, VERDE

COLORI = {"consigliato": VERDE, "ci_sta": VERDE, "stretto": AMBRA, "processore": AMBRA}


class _Segnali(QObject):
    avanzamento = Signal(str, object)     # (testo, frazione 0-1 o None)
    fine = Signal(str, bool, str, float)  # (modello, riuscito, testo, secondi)


def testo_provato(nome: str, tradotto: str, secondi: float) -> str:
    """L'esito della prova dopo lo scaricamento, con la frase tradotta e il tempo (anche dalla tendina di Motori)."""
    if cat.verificato_da_call_bridge(nome):
        return _t("✓ {modello} scaricato, verificato e provato: «{tradotto}» in {secondi} s. Premi Salva "
                  "in Impostazioni per usarlo.", modello=nome, tradotto=tradotto, secondi=_secondi(secondi))
    return _t("✓ {modello} scaricato (verificato solo da Ollama) e provato: «{tradotto}» in {secondi} "
              "s. Premi Salva in Impostazioni per usarlo.", modello=nome, tradotto=tradotto, secondi=_secondi(secondi))


def _secondi(valore: float) -> str:
    from .interfaccia import lingua
    testo = f"{valore:.1f}"
    return testo.replace(".", ",") if lingua() in ("it", "es", "fr", "de", "pt", "ru", "tr", "id", "vi") else testo


class FinestraModelli(QDialog):
    """`installati`: nomi già in Ollama. `pronto(nome, secondi)` quando un modello è scaricato, verificato e provato."""
    pronto = Signal(str, float)

    def __init__(self, imp, pc, indirizzo: str, installati: list[str], parent=None, lavoro=None,
                 nome_iniziale: str = ""):
        super().__init__(parent)
        from .tema import FOGLIO_STILE
        from .traduzione_motori import stesso_modello
        self.setWindowTitle(_t("Modelli di traduzione"))
        self.setStyleSheet(FOGLIO_STILE)
        if parent is not None:
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self._indirizzo = indirizzo
        self._lavoro = lavoro or cat.scarica_e_prova   # i test lo sostituiscono
        self.in_corso = ""
        self._segnali = _Segnali()
        self._segnali.avanzamento.connect(self._avanza)
        self._segnali.fine.connect(self._finito)

        # Banco 1.13.2 (4K al 200%): la finestra era più alta dello schermo e l'esito finiva sotto la barra delle
        # applicazioni. Ora l'elenco scorre e in fondo, sempre in vista, restano avanzamento, esito e Chiudi.
        esterno = QVBoxLayout(self)
        esterno.setSpacing(10)
        contenuto = QWidget(self)   # col genitore subito: «Invio = pulsante proposto» vale solo dentro un QDialog
        corpo = QVBoxLayout(contenuto)
        corpo.setContentsMargins(0, 0, 0, 0)
        corpo.setSpacing(10)
        intro = QLabel(_t("Modelli di traduzione da scaricare con Ollama. Uno più grande traduce meglio ma chiede "
                          "più memoria video. Il modello che usi adesso resta finché il nuovo non è scaricato, "
                          "verificato e provato, e cambia solo quando premi Salva."))
        intro.setWordWrap(True)
        corpo.addWidget(intro)
        # Proposta automatica: il più capace che ci sta su questo PC (vb/catalogo_modelli.proposto).
        scelta = cat.proposto(pc, imp)
        self.proposto = scelta.nome if scelta else ""
        if scelta is None:
            testo = _t("Su questo PC conviene il modello che usi già, o una traduzione cloud.")
        elif stesso_modello(scelta.nome, imp.modello_ollama):
            testo = _t("Usi già il modello più capace che ci sta su questo PC: {modello}.", modello=scelta.nome)
        else:
            testo = _t("Per questo PC ti propongo {modello}: il più capace che ci sta nella scheda video.",
                       modello=scelta.nome)
        self.proposta = QLabel(f"<b>{testo}</b>")
        self.proposta.setWordWrap(True)
        corpo.addWidget(self.proposta)

        libero = cat.spazio_libero_gb()
        self._installati, self._imp, self._pc, self._libero = installati, imp, pc, libero
        self.pulsanti: dict[str, QPushButton] = {}
        self.giudizi: dict[str, cat.Giudizio] = {}
        corpo.addWidget(self._titolo(_t("Verificati da Call Bridge Translator"),
                                     _t("Impronta ufficiale controllata da Call Bridge Translator dopo lo scaricamento e a ogni "
                                        "avvio: un modello cambiato sul disco viene bloccato.")))
        corpo.addLayout(self._griglia(cat.CATALOGO))
        corpo.addWidget(self._titolo(_t("Verificati solo da Ollama"),
                                     _t("Dalla libreria ufficiale di Ollama, che controlla l'integrità di ogni pezzo "
                                        "scaricato. Call Bridge Translator non ha la loro impronta: se il file venisse cambiato "
                                        "dopo, non se ne accorgerebbe.")))
        corpo.addLayout(self._griglia(cat.SOLO_OLLAMA))
        # Qualunque altro modello della libreria di Ollama, scritto a mano (o scelto dalla tendina in Motori).
        altro = QHBoxLayout()
        self.nome_altro = QLineEdit()
        self.nome_altro.setPlaceholderText(_t("Altro modello di Ollama, es. gemma3:4b"))
        self.pulsante_altro = QPushButton(_t("Scarica e prova"))
        self.pulsante_altro.clicked.connect(self._avvia_altro)
        self.nome_altro.returnPressed.connect(self._avvia_altro)
        altro.addWidget(self.nome_altro, 1)
        altro.addWidget(self.pulsante_altro)
        corpo.addLayout(altro)
        if nome_iniziale:
            noto = next((n for n in self.pulsanti if stesso_modello(n, nome_iniziale)), "")
            if noto and self.pulsanti[noto].isEnabled():
                for pulsante in self.pulsanti.values():
                    pulsante.setDefault(False)
                self.pulsanti[noto].setDefault(True)
                self.pulsanti[noto].setFocus()
            elif not noto:
                self.nome_altro.setText(nome_iniziale)
                self.pulsante_altro.setDefault(True)

        self.disco = QLabel(_t("Spazio libero sul disco dei modelli: {gb} GB.", gb=cat._gb(libero))
                            if libero is not None else "")
        self.disco.setStyleSheet(f"color: {GRIGIO};")
        corpo.addWidget(self.disco)
        corpo.addStretch(1)
        self.scorrevole = QScrollArea()
        self.scorrevole.setWidgetResizable(True)
        self.scorrevole.setFrameShape(QFrame.Shape.NoFrame)
        self.scorrevole.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scorrevole.setWidget(contenuto)
        esterno.addWidget(self.scorrevole, 1)
        self.barra = QProgressBar()
        self.barra.hide()
        esterno.addWidget(self.barra)
        self.esito = QLabel("")
        self.esito.setWordWrap(True)
        esterno.addWidget(self.esito)
        sotto = QHBoxLayout()
        sotto.addStretch(1)
        self.chiudi = QPushButton(_t("Chiudi"))
        self.chiudi.clicked.connect(self.reject)
        sotto.addWidget(self.chiudi)
        esterno.addLayout(sotto)
        self.setMinimumWidth(640)
        self._contenuto = contenuto

    def altezza_voluta(self) -> int:
        """Alta quanto serve per vedere tutto, ma mai più dell'area di lavoro dello schermo (meno i bordi)."""
        voluta = self.sizeHint().height() - self.scorrevole.sizeHint().height() + \
            self._contenuto.sizeHint().height() + 2 * self.scorrevole.frameWidth()
        schermo = self.screen()
        if schermo is not None:
            bordi = max(self.frameGeometry().height() - self.height(), 40)
            voluta = min(voluta, schermo.availableGeometry().height() - bordi)
        return voluta

    def showEvent(self, evento):
        super().showEvent(evento)
        self.resize(max(self.width(), self._contenuto.sizeHint().width() + 40), self.altezza_voluta())
        schermo = self.screen()
        if schermo is not None:   # spostata in su se il fondo uscirebbe dall'area di lavoro
            area, cornice = schermo.availableGeometry(), self.frameGeometry()
            if cornice.bottom() > area.bottom() or cornice.top() < area.top():
                self.move(self.x(), max(area.top(), area.bottom() - cornice.height()))

    def _titolo(self, titolo: str, spiegazione: str) -> QLabel:
        etichetta = QLabel(f"<b>{titolo}</b><br><span style='color:{GRIGIO}'>{spiegazione}</span>")
        etichetta.setWordWrap(True)
        return etichetta

    def _griglia(self, modelli) -> QGridLayout:
        from .traduzione_motori import stesso_modello
        imp, pc, libero = self._imp, self._pc, self._libero
        griglia = QGridLayout()
        griglia.setHorizontalSpacing(14)
        griglia.setVerticalSpacing(4)
        for riga, modello in enumerate(modelli):
            installato = any(stesso_modello(modello.nome, n) for n in self._installati)
            giudizio = cat.giudica(modello, pc, imp)
            self.giudizi[modello.nome] = giudizio
            descrizione, sistema = cat.descrivi(modello)
            nome = QLabel(f"<b>{modello.nome}</b><br>{descrizione}<br>"
                          f"<span style='color:{GRIGIO}'>{_t('Consigliato per: {sistema}', sistema=sistema)}</span>")
            nome.setWordWrap(True)
            segno = ("★ " + _t("Proposto per questo PC.") + "<br>") if modello.nome == self.proposto else ""
            stato = QLabel(segno + giudizio.testo + "<br>" + (
                _t("Già in Ollama.") if installato else
                _t("Da scaricare: {gb} GB.", gb=cat._gb(modello.scaricamento_gb))))
            stato.setWordWrap(True)
            stato.setStyleSheet(f"color: {COLORI[giudizio.stato]};")
            pulsante = QPushButton(_t("Prova") if installato else _t("Scarica e prova"))
            if not installato and not cat.spazio_sufficiente(modello, libero):
                pulsante.setEnabled(False)
                pulsante.setToolTip(_t("Spazio su disco insufficiente"))
            if stesso_modello(modello.nome, imp.modello_ollama):
                pulsante.setText(_t("In uso"))
                pulsante.setEnabled(False)
            if modello.nome == self.proposto and pulsante.isEnabled():
                pulsante.setDefault(True)   # Invio scarica e prova il modello proposto
            pulsante.clicked.connect(lambda _=False, n=modello.nome: self.avvia(n))
            self.pulsanti[modello.nome] = pulsante
            griglia.addWidget(nome, riga * 2, 0)
            griglia.addWidget(stato, riga * 2, 1)
            griglia.addWidget(pulsante, riga * 2, 2, Qt.AlignmentFlag.AlignTop)
        griglia.setColumnStretch(0, 3)
        griglia.setColumnStretch(1, 4)
        return griglia

    def _avvia_altro(self) -> None:
        nome = self.nome_altro.text().strip()
        if not nome:
            return
        if not cat.verificato_da_call_bridge(nome) and not cat.nome_scaricabile(nome):
            self.esito.setText(_t("✗ «{modello}» non si scarica da qui: solo modelli della libreria ufficiale di "
                                  "Ollama (nome:variante), niente indirizzi di altri siti né modelli «cloud».",
                                  modello=nome))
            self.esito.setStyleSheet(f"color: {ROSSO};")
            return
        self.avvia(nome)

    # ---- lavoro

    def avvia(self, nome: str) -> None:
        if self.in_corso:
            return
        self.in_corso = nome
        self._abilitati = {n: p.isEnabled() for n, p in self.pulsanti.items()}
        for pulsante in self.pulsanti.values():
            pulsante.setEnabled(False)
        self.pulsante_altro.setEnabled(False)
        self.chiudi.setEnabled(False)
        self.barra.setRange(0, 0)
        self.barra.show()
        self.esito.setText(_t("Preparo {modello}…", modello=nome))
        self.esito.setStyleSheet(f"color: {GRIGIO};")
        segnali, lavoro, indirizzo = self._segnali, self._lavoro, self._indirizzo

        def corpo():
            try:
                secondi, tradotto = lavoro(indirizzo, nome, lambda t, f: segnali.avanzamento.emit(t, f))
                testo = testo_provato(nome, tradotto, secondi)
                segnali.fine.emit(nome, True, testo, float(secondi))
            except Exception as e:  # noqa: BLE001 - il motivo va all'utente in parole semplici
                from .verifica_ollama import ModelloManomesso, testo_modello_bloccato
                from .traduzione_motori import ModelloCheRagiona
                from .certificati import spiega_errore
                if isinstance(e, ModelloManomesso):
                    testo = testo_modello_bloccato(nome, e.esito)
                elif isinstance(e, ModelloCheRagiona):
                    testo = _t("✗ {modello} scrive il suo ragionamento invece della traduzione: non va bene per le call.",
                               modello=nome)
                else:
                    testo = _t("✗ {modello} non è pronto: {messaggio} Il modello in uso non cambia.", modello=nome,
                               messaggio=spiega_errore(e))
                try:
                    segnali.fine.emit(nome, False, testo, 0.0)
                except RuntimeError:   # finestra già chiusa
                    pass

        threading.Thread(target=corpo, daemon=True, name="scarica-modello").start()

    def _avanza(self, testo: str, frazione) -> None:
        self.esito.setText(testo)
        if isinstance(frazione, (int, float)):
            self.barra.setRange(0, 1000)
            self.barra.setValue(int(max(0.0, min(1.0, frazione)) * 1000))
        else:
            self.barra.setRange(0, 0)

    def _finito(self, nome: str, ok: bool, testo: str, secondi: float) -> None:
        self.in_corso = ""
        self.barra.hide()
        self.chiudi.setEnabled(True)
        self.esito.setText(testo)
        self.esito.setStyleSheet(f"color: {VERDE if ok else ROSSO};")
        for n, pulsante in self.pulsanti.items():
            pulsante.setEnabled(self._abilitati.get(n, True) and not (ok and n == nome))
        self.pulsante_altro.setEnabled(True)
        if ok:
            if nome in self.pulsanti:
                self.pulsanti[nome].setText(_t("Scelto"))
            self.pronto.emit(nome, secondi)

    def reject(self) -> None:
        if self.in_corso:
            return   # Ollama sta scaricando: si chiude a lavoro finito, così l'esito non va perso
        super().reject()
