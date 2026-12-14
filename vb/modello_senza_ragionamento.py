"""Quando il modello scelto ragiona invece di tradurre: lo si DICE, non si cambia niente.

Storia. Dalla 1.12.1 l'app passava da sola a MODELLO_SENZA_RAGIONAMENTO (lo scaricava, circa 2,5 GB, lo usava e lo
salvava nelle impostazioni) appena una frase veniva scartata come ragionamento, anche durante una call. Banco 1.13.5
sul fisso: una traduzione buona verso il cantonese con «Translate:» davanti è stata scartata e l'app ha cominciato
a scaricare un modello che nessuno aveva chiesto. Decisione dopo quella prova: durante una call l'app non cambia e
non scarica MAI un modello da sola e non tocca le impostazioni. Se le frasi scartate si ripetono, un avviso fisso
sulla barra lo dice (giallo, poi rosso se non esce più niente); il modello lo cambia chi usa l'app, a call finita,
dalle Impostazioni. All'avvio, per i modelli che possono essere la versione che ragiona sempre («qwen3:4b»), si fa
una traduzione di prova e, se ragiona, si propone il modello giusto con lo stesso avviso: proporre, non fare."""
from __future__ import annotations

import logging
import threading

from .interfaccia import t as _t
from .traduzione_motori import MODELLO_SENZA_RAGIONAMENTO, ModelloCheRagiona, prova_traduzione, stesso_modello

log = logging.getLogger("voicebridge.modello")

# Frasi scartate DI FILA prima dell'avviso giallo: una sola può essere un caso (un modello che una volta commenta),
# tre di fila no. Dopo ROSSO_DOPO di fila non è uscita nessuna traduzione da parecchie frasi: l'avviso diventa rosso.
GIALLO_DOPO = 3
ROSSO_DOPO = 6


def da_controllare(modello: str) -> bool:
    """I modelli che possono essere la versione che ragiona sempre: «qwen3:4b» (oggi «thinking-2507») e ogni tag
    con «thinking» nel nome. Gli altri non si provano all'avvio (la prova costa qualche secondo di Ollama)."""
    nome = modello.strip().lower()
    return stesso_modello(nome, "qwen3:4b") or "thinking" in nome


def testo_proposta(modello: str) -> str:
    return _t("Il modello {modello} scrive il suo ragionamento invece della traduzione. In Impostazioni, Motori, "
              "Traduzione scegli {consigliato}, oppure riapri Configura Call Bridge Translator.",
              modello=modello, consigliato=MODELLO_SENZA_RAGIONAMENTO)


class CorrettoreModello:
    """Conta le frasi scartate di fila e lo dice sulla barra. `avviso(testo, rosso)` mostra un avviso fisso
    (testo vuoto = toglierlo). Non scarica, non cambia il traduttore, non salva impostazioni."""

    def __init__(self, traduttore, avviso):
        self.traduttore, self.avviso = traduttore, avviso
        self._lock = threading.Lock()
        self.scartate_di_fila = 0
        self._livello = ""   # "", "giallo" o "rosso": quello mostrato ora

    def controlla_all_avvio(self) -> None:
        modello = getattr(self.traduttore, "modello", "")
        if not da_controllare(modello):
            return
        try:
            secondi, _ = prova_traduzione(self.traduttore.indirizzo, modello, timeout=120)
            log.info("traduzione di prova con %s riuscita in %.1f s", modello, secondi)
        except ModelloCheRagiona:
            log.warning("%s ragiona invece di tradurre: propongo %s (niente cambia da solo)", modello,
                        MODELLO_SENZA_RAGIONAMENTO)
            with self._lock:
                self._livello = "giallo"
            self.avviso(testo_proposta(modello), False)
        except Exception as e:  # noqa: BLE001 - Ollama spento o lento: ci pensa la pipeline alla prima frase
            log.info("traduzione di prova all'avvio non fatta (%s)", type(e).__name__)

    def ragiona(self, modello: str) -> None:
        """Una frase scartata perché il modello scrive altro al posto della traduzione."""
        with self._lock:
            self.scartate_di_fila += 1
            n = self.scartate_di_fila
            livello = "rosso" if n >= ROSSO_DOPO else "giallo" if n >= GIALLO_DOPO else ""
            if not livello:
                return
            self._livello = livello
        log.warning("%s frasi di fila scartate con %s: avviso %s sulla barra", n, modello, livello)
        if livello == "rosso":
            self.avviso(_t("Il modello {modello} non traduce più: nessuna delle ultime {n} frasi è uscita. A call "
                           "finita scegline un altro in Impostazioni, Motori, per esempio {consigliato}.",
                           modello=modello, n=n, consigliato=MODELLO_SENZA_RAGIONAMENTO), True)
        else:
            self.avviso(_t("Il modello {modello} non sta traducendo: {n} frasi di fila scartate perché scrive altro "
                           "al posto della traduzione. A call finita scegline un altro in Impostazioni, Motori.",
                           modello=modello, n=n), False)

    def riuscita(self) -> None:
        """Una traduzione è uscita: il conto riparte e l'avviso, se c'era, si toglie."""
        with self._lock:
            self.scartate_di_fila = 0
            togli, self._livello = bool(self._livello), ""
        if togli:
            self.avviso("", False)
