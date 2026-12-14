"""Demo dell'interfaccia in tempo reale: una finta chiamata SOC guida la barra attraverso il PonteEventi.

    python preview/demo_grafica_tempo_reale.py                    apre la barra e fa girare la chiamata
    python preview/demo_grafica_tempo_reale.py --screenshot DIR   senza schermo: salva i PNG dei momenti chiave

Non c'è nessun motore audio: i livelli sono inviluppi sintetici e le frasi sono scritte qui sotto. Gli eventi
partono da un thread di lavoro, come farà il motore vero. Nella demo dal vivo puoi tenere premuto il microfono,
scegliere Invia o Scarta sulla frase trattenuta e aprire le impostazioni dall'ingranaggio.

La demo usa una cartella dati temporanea: le tue impostazioni vere non vengono toccate.
"""
from __future__ import annotations

import argparse
import math
import os
import queue
import random
import signal
import sys
import tempfile
import threading
import time
import traceback
from dataclasses import replace
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent


def _leggi_argomenti() -> argparse.Namespace:
    analizzatore = argparse.ArgumentParser(description="Demo dell'interfaccia in tempo reale di Call Bridge Translator")
    analizzatore.add_argument("--screenshot", metavar="DIR", help="salva le schermate in DIR ed esce, senza aprire finestre")
    analizzatore.add_argument("--durata", metavar="SECONDI", type=float, default=0.0,
                              help="chiude da sola la demo dal vivo dopo tanti secondi")
    return analizzatore.parse_args()


ARGOMENTI = _leggi_argomenti()
# Va deciso prima di importare Qt: la piattaforma e la cartella dati si leggono all'avvio.
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="voicebridge-demo-")
sys.path.insert(0, str(RADICE))
if ARGOMENTI.screenshot:
    from vb import qt_senza_schermo  # noqa: E402
    qt_senza_schermo.prepara(forza=True)
    os.environ["VB_SENZA_DISPOSITIVI"] = "1"

from PySide6.QtCore import QObject, QTimer, Signal  # noqa: E402
from PySide6.QtGui import QColor, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from vb.barra_sottotitoli import BarraSottotitoli  # noqa: E402
from vb.finestra_impostazioni import FinestraImpostazioni  # noqa: E402
from vb.impostazioni import Impostazioni  # noqa: E402
from vb.ponte_segnali_qt import PonteEventi  # noqa: E402
from vb.tema import prepara_applicazione  # noqa: E402

GRIGIO_NEUTRO = "#6E7178"
MARGINE_SCHERMATA = 30
PASSO_AUDIO_S = 0.04

LORO_APERTURA = (
    "Hi Luca, we're seeing a spike of failed logins on the domain controller since 9 this morning.",
    "Ciao Luca, vediamo un picco di accessi falliti sul domain controller da stamattina alle 9.",
)
LORO_RICHIESTA = (
    "Can you check the EDR alerts and tell me if it looks like a brute force?",
    "Puoi controllare gli alert dell'EDR e dirmi se sembra un brute force?",
)
MIA_RISPOSTA = (
    "Sì, lo sto guardando adesso. Vedo 240 tentativi dallo stesso host in dieci minuti.",
    ["Yes, I'm looking at it right now.", "I see 240 attempts from the same host in ten minutes."],
)
LORO_REPORT = (
    "Good. Can you isolate the host and send me a short report today?",
    "Bene. Puoi isolare l'host e mandarmi un breve report oggi?",
)
MIA_PROMESSA = "Lo isolo subito dalla console EDR. Ti mando il report entro le 15."
MIA_PROMESSA_TRADOTTA = "I'll isolate it from the EDR console right away."
MIA_PROMESSA_SBAGLIATA = "I'll send you the report by 5 PM."
LORO_INDIRIZZO = (
    "One more thing: the source is 10.20.1.5, can you block it on the firewall?",
    "Un'altra cosa: la sorgente è 10.20.1.5, puoi bloccarla sul firewall?",
)
MIO_BLOCCO = ("Sì, blocco 10.20.1.5 sul firewall adesso.", ["Yes, I'm blocking it on the firewall now."])


def dettaglio_cifre() -> str:
    """Il dettaglio come lo scrive il controllo vero del motore, se il modulo è già nel progetto."""
    try:
        from vb.verifica_cifre_date import confronta

        return confronta("Ti mando il report entro le 15.", "it", MIA_PROMESSA_SBAGLIATA, "en").dettaglio
    except Exception:  # noqa: BLE001 - la demo deve girare anche senza il resto del motore
        return "nell'originale: 15:00; nella traduzione: 17:00"


def inviluppo_parlato(t: float, fase: float, caso: random.Random) -> float:
    """RMS finto di una voce: sillabe a ~4 Hz, respiro della frase, brevi pause tra le parole."""
    sillabe = abs(math.sin(2 * math.pi * 4.3 * t + fase)) ** 1.6
    respiro = 0.6 + 0.4 * math.sin(2 * math.pi * 0.45 * t + 2 * fase)
    pausa = 0.12 if math.sin(2 * math.pi * 0.9 * t + fase) < -0.9 else 1.0
    return 0.01 + 0.2 * sillabe * respiro * pausa * caso.uniform(0.7, 1.0)


class Fermata(Exception):
    pass


class Regia(QObject):
    """Vive sul thread della GUI: fa per conto della chiamata finta le cose che toccano i widget."""

    scatta = Signal(str)
    applica = Signal(object)
    finita = Signal()
    fallita = Signal(str)


class ChiamataFinta(threading.Thread):
    """Il copione. Parla con l'interfaccia solo attraverso il ponte, come il motore vero."""

    def __init__(self, ponte: PonteEventi, regia: Regia, a_scatti: bool):
        super().__init__(name="chiamata-finta", daemon=True)
        self.ponte, self.regia, self.a_scatti = ponte, regia, a_scatti
        self.scatto_fatto = threading.Event()
        self._ferma = threading.Event()
        self._microfono_utente = threading.Event()
        self._decisioni: queue.Queue[tuple[int, bool]] = queue.Queue()
        self._trattenute: dict[int, str] = {}
        self._numero_frase = 0
        self._caso = random.Random(7)
        self._primo_giro = True
        self._inizio = time.monotonic()
        self._locale = Impostazioni()
        self._cloud = replace(self._locale, solo_locale=False, motore_traduzione="claude")

    # ---- chiamati dal thread della GUI: annotano e tornano subito

    def ferma(self) -> None:
        self._ferma.set()

    def utente_parla(self, premuto: bool) -> None:
        (self._microfono_utente.set if premuto else self._microfono_utente.clear)()

    def utente_decide(self, id_frase: int, invia: bool) -> None:
        self._decisioni.put((id_frase, invia))

    # ---- copione

    def run(self) -> None:
        try:
            while True:
                self._scena_solo_locale()
                self._scena_cloud()
                if self.a_scatti:
                    break
                self._attendi(2.5)
        except Fermata:
            return
        except Exception:  # noqa: BLE001
            self.regia.fallita.emit(traceback.format_exc())
            return
        self.regia.finita.emit()

    def _scena_solo_locale(self) -> None:
        p = self.ponte
        self.regia.applica.emit(self._locale)
        if self._primo_giro:
            # Come all'avvio vero: il motore si dichiara spento finché non ha caricato i modelli.
            self._primo_giro = False
            p.stato("spento")
            self._scatto("01_avvio")
            self._attendi(1.8)
        p.stato("pronto")
        self._scatto("02_pronto")
        self._attendi(1.6)

        self._loro_dicono(*LORO_APERTURA, scatto_parziale="03_sottotitolo_parziale")
        p.latenza({"riconoscimento": 380, "prima_frase": 1100})
        p.stato("ascolto_loro")
        self._scatto("04_sottotitolo_definitivo", loro=0.16)
        self._loro_dicono(*LORO_RICHIESTA)
        self._attendi(0.8)

        self._io_dico(*MIA_RISPOSTA, tempi={"riconoscimento": 420, "prima_frase": 1150, "primo_audio": 1800},
                      scatto_registrazione="05_registrazione", scatto_anteprima="06_anteprima_mia_frase")
        self._attendi(0.8)

        self._loro_dicono(*LORO_REPORT)
        self._attendi(0.6)
        p.stato("registrazione")
        self._attendi(2.6, parla="mio")
        p.stato("riconoscimento")
        self._attendi(0.4)
        p.stato("traduzione")
        self._attendi(0.5)
        p.frase_mia(MIA_PROMESSA_TRADOTTA, MIA_PROMESSA)
        if not self._trattenute:
            self._numero_frase += 1
            self._trattenute[self._numero_frase] = MIA_PROMESSA_SBAGLIATA
            p.avviso_cifre(self._numero_frase, MIA_PROMESSA_SBAGLIATA, dettaglio_cifre())
        p.stato("sintesi")
        self._attendi(0.3)
        p.stato("riproduzione")
        self._scatto("07_frase_trattenuta")
        self._attendi(2.2)
        p.stato("pronto")
        self._attendi(5.0)

    def _scena_cloud(self) -> None:
        p = self.ponte
        self.regia.applica.emit(self._cloud)
        self._attendi(1.0)
        self._loro_dicono(*LORO_INDIRIZZO)
        self._attendi(0.6)
        self._io_dico(*MIO_BLOCCO, tempi={"riconoscimento": 410, "prima_frase": 1350, "primo_audio": 2100})
        p.avviso("Dato non riportato nella traduzione: 10.20.1.5")
        self._scatto("08_cloud_dato_non_riportato", loro=0.006)
        self._attendi(6.5)

        p.stato("registrazione")
        self._attendi(1.4, parla="mio")
        p.stato("riconoscimento")
        self._attendi(0.4)
        p.stato("traduzione")
        self._attendi(0.7)
        p.errore("parlato: APIConnectionError: Connection error.")
        p.stato("errore")
        self._scatto("09_errore")
        self._attendi(4.0)
        p.stato("pronto")
        self._attendi(3.0)

    def _loro_dicono(self, inglese: str, italiano: str, scatto_parziale: str = "") -> None:
        p = self.ponte
        originali, tradotte = inglese.split(), italiano.split()
        p.stato("ascolto_loro")
        for sentite in range(2, len(originali), 2):
            viste = max(1, round(sentite * len(tradotte) / len(originali)))
            p.sottotitolo_loro(" ".join(tradotte[:viste]), " ".join(originali[:sentite]), False)
            if scatto_parziale and sentite >= len(originali) // 2:
                self._scatto(scatto_parziale, loro=0.09)
                scatto_parziale = ""
            self._attendi(0.42, parla="loro")
        p.stato("riconoscimento")
        self._attendi(0.3)
        p.stato("traduzione")
        self._attendi(0.3)
        p.sottotitolo_loro(italiano, inglese, True)
        p.stato("pronto")

    def _io_dico(self, italiano: str, frasi_inglesi: list[str], tempi: dict,
                 scatto_registrazione: str = "", scatto_anteprima: str = "") -> None:
        p = self.ponte
        p.stato("registrazione")
        self._scatto(scatto_registrazione, mio=0.14)
        self._attendi(3.0, parla="mio")
        p.stato("riconoscimento")
        self._attendi(0.4)
        p.stato("traduzione")
        for frase in frasi_inglesi:
            self._attendi(0.5)
            p.frase_mia(frase, italiano)
        p.stato("sintesi")
        self._attendi(0.4)
        p.latenza(tempi)
        p.stato("riproduzione")
        self._scatto(scatto_anteprima)
        self._attendi(3.0)
        p.stato("pronto")

    # ---- tempo, livelli e interazioni dell'utente

    def _attendi(self, secondi: float, parla: str = "") -> None:
        if self.a_scatti:
            return
        fine = time.monotonic() + secondi
        while time.monotonic() < fine:
            self._ascolta_utente()
            self._manda_livelli(parla)
            time.sleep(PASSO_AUDIO_S)

    def _manda_livelli(self, parla: str) -> None:
        t = time.monotonic() - self._inizio
        for canale, fase in (("loro", 0.0), ("mio", 1.7)):
            voce = inviluppo_parlato(t, fase, self._caso) if canale == parla else self._caso.uniform(0.0006, 0.0018)
            self.ponte.livello_audio(canale, voce)

    def _ascolta_utente(self) -> None:
        if self._ferma.is_set():
            raise Fermata
        try:
            id_frase, invia = self._decisioni.get_nowait()
        except queue.Empty:
            pass
        else:
            self._esegui_decisione(id_frase, invia)
        if self._microfono_utente.is_set():
            self._turno_utente()

    def _esegui_decisione(self, id_frase: int, invia: bool) -> None:
        p = self.ponte
        frase = self._trattenute.pop(id_frase, "")
        if not frase:
            return
        if not invia:
            p.avviso("Frase scartata: non è stata pronunciata.")
            return
        p.frase_mia(frase, "")
        p.stato("sintesi")
        self._riposa(0.4)
        p.stato("riproduzione")
        self._riposa(1.8)
        p.stato("pronto")

    def _turno_utente(self) -> None:
        p = self.ponte
        p.stato("registrazione")
        while self._microfono_utente.is_set() and not self._ferma.is_set():
            self._manda_livelli("mio")
            time.sleep(PASSO_AUDIO_S)
        p.stato("riconoscimento")
        self._riposa(0.4)
        p.stato("traduzione")
        self._riposa(0.5)
        p.frase_mia("This is where your translated sentence would be spoken.",
                    "Qui verrebbe pronunciata la tua frase tradotta.")
        p.stato("sintesi")
        self._riposa(0.4)
        p.latenza({"riconoscimento": 400, "prima_frase": 1100, "primo_audio": 1700})
        p.stato("riproduzione")
        self._riposa(2.0)
        p.stato("pronto")

    def _riposa(self, secondi: float) -> None:
        fine = time.monotonic() + secondi
        while time.monotonic() < fine and not self._ferma.is_set():
            self._manda_livelli("")
            time.sleep(PASSO_AUDIO_S)

    def _scatto(self, nome: str, loro: float = 0.0, mio: float = 0.0) -> None:
        if not (self.a_scatti and nome):
            return
        self.ponte.livello_audio("loro", loro)
        self.ponte.livello_audio("mio", mio)
        self.scatto_fatto.clear()
        self.regia.scatta.emit(nome)
        # Gli eventi in coda arrivano in ordine: quando la GUI scatta, ha già ricevuto tutto quello che precede.
        if not self.scatto_fatto.wait(20):
            raise RuntimeError(f"la GUI non ha scattato «{nome}»")


def su_sfondo_neutro(immagine: QPixmap) -> QPixmap:
    scala = immagine.devicePixelRatio()
    lato = immagine.deviceIndependentSize()
    tela = QPixmap(round((lato.width() + 2 * MARGINE_SCHERMATA) * scala),
                   round((lato.height() + 2 * MARGINE_SCHERMATA) * scala))
    tela.setDevicePixelRatio(scala)
    tela.fill(QColor(GRIGIO_NEUTRO))
    pittore = QPainter(tela)
    pittore.drawPixmap(MARGINE_SCHERMATA, MARGINE_SCHERMATA, immagine)
    pittore.end()
    return tela


class Demo(QObject):
    def __init__(self, app: QApplication, cartella_schermate: Path | None):
        super().__init__()
        self.app = app
        self.cartella = cartella_schermate
        self.salvate: list[Path] = []
        self.errore = ""
        self.finestra: FinestraImpostazioni | None = None

        self.ponte = PonteEventi()
        self.barra = BarraSottotitoli(Impostazioni(), self.ponte)
        self.regia = Regia()
        self.chiamata = ChiamataFinta(self.ponte, self.regia, a_scatti=cartella_schermate is not None)

        self.regia.applica.connect(self.barra.applica)
        self.regia.scatta.connect(self._scatta_barra)
        self.regia.finita.connect(self._scatta_impostazioni)
        self.regia.fallita.connect(self._fallita)
        self.ponte.parla.connect(self.chiamata.utente_parla)
        self.ponte.conferma_frase.connect(self.chiamata.utente_decide)
        self.barra.apri_impostazioni.connect(self._apri_impostazioni)
        app.aboutToQuit.connect(self.chiamata.ferma)

    def avvia(self) -> None:
        if self.cartella is None:
            schermo = self.app.primaryScreen().availableGeometry()
            self.barra.move(schermo.center().x() - self.barra.width() // 2, schermo.bottom() - self.barra.height() - 90)
        else:
            self.cartella.mkdir(parents=True, exist_ok=True)
            self.barra.move(20, 40)
        self.barra.show()
        self.chiamata.start()

    def _apri_impostazioni(self) -> None:
        if self.finestra is not None and self.finestra.isVisible():
            self.finestra.raise_()
            self.finestra.activateWindow()
            return
        self.finestra = FinestraImpostazioni(self.barra.impostazioni, self.barra)
        self.finestra.salvate.connect(self.barra.applica)
        self.finestra.anteprima_aspetto.connect(self.barra.applica)
        self.finestra.show()

    # ---- schermate

    def _salva(self, immagine: QPixmap, nome: str) -> None:
        percorso = self.cartella / f"{nome}.png"
        if not su_sfondo_neutro(immagine).save(str(percorso)):
            raise OSError(f"impossibile scrivere {percorso}")
        self.salvate.append(percorso)
        print(percorso)

    def _scatta_barra(self, nome: str) -> None:
        try:
            self.barra.assesta()
            self._salva(self.barra.grab(), nome)
        except Exception:  # noqa: BLE001
            self._fallita(traceback.format_exc())
        finally:
            self.chiamata.scatto_fatto.set()

    def _scatta_impostazioni(self) -> None:
        try:
            schede = ["audio", "lingue", "motori", "voce", "privacy", "aspetto"]
            numero = len(self.salvate)
            finestra = FinestraImpostazioni(Impostazioni())
            finestra.show()
            for indice, scheda in enumerate(schede):
                finestra.tab.setCurrentIndex(indice)
                self.app.processEvents()
                numero += 1
                self._salva(finestra.grab(), f"{numero:02d}_impostazioni_{scheda}")
            finestra.solo_locale.setChecked(False)
            finestra.motore_traduzione.scegli("claude")
            for scheda in ("motori", "privacy"):
                finestra.tab.setCurrentIndex(schede.index(scheda))
                self.app.processEvents()
                numero += 1
                self._salva(finestra.grab(), f"{numero:02d}_impostazioni_{scheda}_cloud")
            finestra.close()
        except Exception:  # noqa: BLE001
            self._fallita(traceback.format_exc())
            return
        self.app.quit()

    def _fallita(self, dettaglio: str) -> None:
        self.errore = dettaglio
        print(dettaglio, file=sys.stderr)
        self.app.exit(1)


def main() -> int:
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Call Bridge Translator, demo")
    prepara_applicazione(app)
    cartella = Path(ARGOMENTI.screenshot).resolve() if ARGOMENTI.screenshot else None
    demo = Demo(app, cartella)
    if cartella is not None:
        QTimer.singleShot(60_000, lambda: demo._fallita("tempo scaduto: le schermate non sono state completate"))
    elif ARGOMENTI.durata > 0:
        QTimer.singleShot(int(ARGOMENTI.durata * 1000), app.quit)
    demo.avvia()
    codice = app.exec()
    demo.chiamata.ferma()
    if cartella is not None and not codice:
        print(f"{len(demo.salvate)} schermate in {cartella}")
    return codice


if __name__ == "__main__":
    sys.exit(main())
