"""Una sola barra di Call Bridge Translator alla volta.

Dalla prova della 1.10.1: con la versione vecchia ancora aperta, la nuova partiva ma non riusciva a prendere il
tasto per parlare (RegisterHotKey lo dà a un solo programma). Ora chi parte per ultimo chiede alla barra già
aperta di chiudersi, aspetta che lo faccia e solo dopo prende il suo posto.

Il canale è una QLocalServer (named pipe di Windows) con un nome legato all'utente: resta dentro il PC e non
apre porte di rete. L'unico messaggio accettato è "esci".
"""
from __future__ import annotations

import getpass
import hashlib
import logging
import time

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

log = logging.getLogger(__name__)

MESSAGGIO = b"esci"


def nome_canale() -> str:
    try:
        utente = getpass.getuser()
    except Exception:  # noqa: BLE001
        utente = "utente"
    # Nome rimasto quello della 1.11 apposta: così una barra nuova trova e chiude anche una barra di una versione
    # col nome di prima ancora aperta (l'utente non lo vede mai).
    return "CallBridge-barra-" + hashlib.sha256(utente.encode("utf-8")).hexdigest()[:16]


def chiudi_precedente(nome: str | None = None, attesa: float = 8.0) -> bool:
    """Chiede alla barra già aperta di chiudersi. True se ce n'era una (e ha chiuso entro `attesa` secondi)."""
    nome = nome or nome_canale()
    s = QLocalSocket()
    s.connectToServer(nome)
    if not s.waitForConnected(500):
        return False
    log.info("trovata un'altra barra aperta: le chiedo di chiudersi")
    s.write(MESSAGGIO)
    s.flush()
    s.waitForBytesWritten(1000)
    fine = time.monotonic() + attesa
    # La vecchia chiude la connessione quando esce davvero (fine del processo o server chiuso).
    while s.state() == QLocalSocket.LocalSocketState.ConnectedState and time.monotonic() < fine:
        s.waitForDisconnected(200)
    chiusa = s.state() != QLocalSocket.LocalSocketState.ConnectedState
    s.abort()
    if not chiusa:
        log.warning("la barra precedente non si è chiusa entro %.0f s", attesa)
    return chiusa


class IstanzaUnica(QObject):
    """Server che ascolta le richieste di chiusura delle barre lanciate dopo."""

    chiudi_richiesto = Signal()

    def __init__(self, nome: str | None = None, parent: QObject | None = None):
        super().__init__(parent)
        self.nome = nome or nome_canale()
        self._clienti: list[QLocalSocket] = []
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)  # solo questo utente
        self.server.newConnection.connect(self._nuova)

    def ascolta(self) -> bool:
        if not self.server.listen(self.nome):
            QLocalServer.removeServer(self.nome)  # residuo di una barra chiusa male
            if not self.server.listen(self.nome):
                log.warning("istanza unica non attiva: %s", self.server.errorString())
                return False
        return True

    def _nuova(self) -> None:
        while self.server.hasPendingConnections():
            c = self.server.nextPendingConnection()
            self._clienti.append(c)  # resta aperta: si chiude quando questo processo esce
            c.readyRead.connect(lambda c=c: self._leggi(c))

    def _leggi(self, c: QLocalSocket) -> None:
        if bytes(c.readAll().data()).strip() == MESSAGGIO:
            log.info("un'altra barra sta partendo: chiudo questa")
            self.chiudi_richiesto.emit()
