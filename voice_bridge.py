"""Voice Bridge — traduzione in tempo reale delle chiamate Zoom/Teams/Meet.

Avvio:  python voice_bridge.py
"""
from __future__ import annotations

import logging
import sys
import threading
from logging.handlers import RotatingFileHandler

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QApplication

from vb import impostazioni as imp_mod
from vb.barra_sottotitoli import BarraSottotitoli
from vb.finestra_impostazioni import FinestraImpostazioni
from vb.guardia_rete import GUARDIA
from vb.ponte_segnali_qt import PonteEventi
from vb.tema import prepara_applicazione

log = logging.getLogger("voicebridge")


def configura_log() -> None:
    # Nel log finiscono solo stati ed errori, mai il testo delle frasi.
    h = RotatingFileHandler(imp_mod.cartella_dati() / "voicebridge.log", maxBytes=1_000_000, backupCount=2,
                            encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[h])


class Controllore(QObject):
    """Accende e spegne motori, audio e tasto; li ricrea quando cambi le impostazioni."""
    pronto = Signal()

    def __init__(self, ponte: PonteEventi):
        super().__init__()
        self.ponte = ponte
        self.pipeline = self.audio = self.tasto = None
        self._generazione = 0
        ponte.conferma_frase.connect(self._conferma)
        ponte.parla.connect(self._parla)

    def avvia(self, imp: imp_mod.Impostazioni) -> None:
        self.ferma()
        self._generazione += 1
        threading.Thread(target=self._prepara, args=(imp, self._generazione), daemon=True).start()

    def _prepara(self, imp: imp_mod.Impostazioni, generazione: int) -> None:
        from vb.cattura_audio_windows import AudioWindows
        from vb.fabbrica_motori import costruisci, provider_cloud
        from vb.pipeline_traduzione_live import PipelineVoiceBridge
        from vb.tasto_windows_registerhotkey import crea_tasto
        try:
            self.ponte.stato("spento")
            GUARDIA.configura(True, imp.indirizzo_ollama)  # chiuso finché i motori non sono decisi
            motori = costruisci(imp)
            GUARDIA.configura(imp.solo_locale, imp.indirizzo_ollama, provider_cloud(motori))
            for a in motori.avvisi:
                self.ponte.avviso(a)
            precarica = getattr(motori.traduttore, "precarica", None)
            if precarica:  # Ollama carica il modello mentre noi carichiamo Whisper: i due tempi si sovrappongono
                threading.Thread(target=precarica, daemon=True, name="precarica-ollama").start()
            self.ponte.avviso(f"Carico Whisper {imp.modello_whisper} (la prima volta lo scarica)…")
            motori.riconoscitore.carica()
            log.info("Whisper pronto su %s", motori.riconoscitore.dispositivo)
            audio = AudioWindows(imp.microfono, imp.uscita_chiamata, imp.microfono_virtuale)
            pipeline = PipelineVoiceBridge(
                imp, motori.riconoscitore, motori.traduttore, motori.sintesi, audio.riproduci,
                mascheratore=motori.mascheratore, eventi=self.ponte, sintesi_riserva=motori.sintesi_riserva,
                sottotitoli_parziali=motori.riconoscitore.dispositivo == "cuda")
            if generazione != self._generazione:
                pipeline.chiudi()
                return
            audio.avvia(pipeline.audio_loro, pipeline.audio_mio)
            tasto = crea_tasto(imp.tasto_parla, self._parla, imp.modalita_tasto)
            tasto.avvia()
            self.pipeline, self.audio, self.tasto = pipeline, audio, tasto
            log.info("pronto: rete %s, provider cloud %s", "solo locale" if imp.solo_locale else "cloud",
                     ", ".join(provider_cloud(motori)) or "nessuno")
            self.ponte.stato("pronto")
        except Exception as e:  # noqa: BLE001
            log.exception("avvio fallito")
            self.ponte.errore(f"Avvio non riuscito: {e}")
            self.ponte.stato("errore")

    def _parla(self, premuto: bool) -> None:
        if self.pipeline:
            (self.pipeline.inizia_parlato if premuto else self.pipeline.fine_parlato)()

    def _conferma(self, id_frase: int, invia: bool) -> None:
        if self.pipeline:
            self.pipeline.conferma_frase(id_frase, invia)

    def ferma(self) -> None:
        for parte, metodo in ((self.tasto, "ferma"), (self.audio, "ferma"), (self.pipeline, "chiudi")):
            if parte:
                getattr(parte, metodo)()
        self.pipeline = self.audio = self.tasto = None


def main() -> int:
    configura_log()
    GUARDIA.installa()  # prima di qualsiasi altra cosa: da qui in poi ogni connessione passa dalla guardia
    app = QApplication(sys.argv)
    app.setApplicationName("Voice Bridge")
    prepara_applicazione(app)
    imp = imp_mod.carica()
    ponte = PonteEventi()
    barra = BarraSottotitoli(imp, ponte)
    controllore = Controllore(ponte)
    GUARDIA.on_blocco = lambda v: ponte.avviso(f"Connessione bloccata verso {v.host}:{v.porta} ({v.motivo})")

    finestra = {"aperta": None}

    def apri_impostazioni():
        # Non modale: con le impostazioni aperte la barra resta usabile (Invia/Scarta, microfono).
        if finestra["aperta"] is not None:
            finestra["aperta"].raise_()
            finestra["aperta"].activateWindow()
            return
        f = FinestraImpostazioni(barra.impostazioni, barra)
        f.salvate.connect(barra.applica)
        f.salvate.connect(controllore.avvia)
        f.finished.connect(lambda _: finestra.update(aperta=None))
        finestra["aperta"] = f
        f.setModal(False)
        f.setWindowModality(Qt.WindowModality.NonModal)
        f.show()

    barra.apri_impostazioni.connect(apri_impostazioni)
    schermo = app.primaryScreen().availableGeometry()
    barra.adjustSize()
    barra.move(schermo.center().x() - barra.width() // 2, schermo.bottom() - barra.height() - 40)
    barra.show()
    app.aboutToQuit.connect(controllore.ferma)
    controllore.avvia(imp)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
