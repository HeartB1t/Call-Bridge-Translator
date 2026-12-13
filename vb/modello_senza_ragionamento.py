"""Passa da solo al modello «instruct» quando quello scelto ragiona invece di tradurre.

Prova finale della 1.12.1 sul portatile: chi aggiorna dalla 1.12.0 resta con «qwen3:4b» nelle impostazioni (la
configurazione guidata non si riapre aggiornando), e quel modello ragiona sempre: nessuna frase tradotta finché
non si riapriva a mano «Configura Call Bridge». Ora all'avvio si fa una traduzione di prova (solo con i modelli che
possono essere quello sbagliato) e, se il modello ragiona, si scarica e si usa MODELLO_SENZA_RAGIONAMENTO. Lo
stesso succede se il ragionamento si scopre durante la call. Si cambia solo con la prova in mano, mai a priori."""
from __future__ import annotations

import logging
import threading
from dataclasses import replace

from .interfaccia import t as _t
from .traduzione_motori import (MODELLO_SENZA_RAGIONAMENTO, ModelloCheRagiona, elenca_modelli_ollama,
                                prova_traduzione, stesso_modello)

log = logging.getLogger("voicebridge.modello")


def da_controllare(modello: str) -> bool:
    """I modelli che possono essere la versione che ragiona sempre: «qwen3:4b» (oggi «thinking-2507») e ogni tag
    con «thinking» nel nome. Gli altri non si provano all'avvio (la prova costa qualche secondo di Ollama)."""
    nome = modello.strip().lower()
    return stesso_modello(nome, "qwen3:4b") or "thinking" in nome


class CorrettoreModello:
    def __init__(self, traduttore, avviso, carica_impostazioni=None, salva_impostazioni=None,
                 scarica=None, elenca=elenca_modelli_ollama):
        self.traduttore, self.avviso = traduttore, avviso
        self._carica, self._salva, self._scarica, self._elenca = (carica_impostazioni, salva_impostazioni,
                                                                  scarica, elenca)
        self._avviato = threading.Lock()
        self.cambiato = False

    def controlla_all_avvio(self) -> None:
        modello = getattr(self.traduttore, "modello", "")
        if not da_controllare(modello):
            return
        try:
            secondi, _ = prova_traduzione(self.traduttore.indirizzo, modello, timeout=120)
            log.info("traduzione di prova con %s riuscita in %.1f s", modello, secondi)
        except ModelloCheRagiona:
            self.ragiona(modello, subito=True)
        except Exception as e:  # noqa: BLE001 - Ollama spento o lento: ci pensa la pipeline alla prima frase
            log.info("traduzione di prova all'avvio non fatta (%s)", type(e).__name__)

    def ragiona(self, modello: str, subito: bool = False) -> bool:
        """Il modello ha ragionato invece di tradurre: passa al modello giusto (una volta sola). False se non c'è
        niente da fare (è già quello giusto, o il passaggio è già in corso o fatto)."""
        if stesso_modello(modello, MODELLO_SENZA_RAGIONAMENTO) or not self._avviato.acquire(blocking=False):
            return False
        if subito:
            self._passa(modello)
        else:
            threading.Thread(target=self._passa, args=(modello,), daemon=True, name="cambio-modello").start()
        return True

    def _passa(self, vecchio: str) -> None:
        nuovo = MODELLO_SENZA_RAGIONAMENTO
        indirizzo = self.traduttore.indirizzo
        try:
            installati = self._elenca(indirizzo, 5.0)
            if not any(stesso_modello(m, nuovo) for m in installati):
                self.avviso(_t("Il modello {vecchio} ragiona invece di tradurre: scarico {nuovo} (circa 2,5 GB) e lo uso appena è pronto.", vecchio=vecchio, nuovo=nuovo))
                log.warning("%s ragiona invece di tradurre: scarico %s", vecchio, nuovo)
                scarica = self._scarica
                if scarica is None:
                    from .configurazione_iniziale import scarica_modello_ollama as scarica
                scarica(indirizzo, nuovo, None, timeout=60)
            self.traduttore.modello = nuovo
            self.cambiato = True
            log.warning("modello di traduzione cambiato: %s -> %s", vecchio, nuovo)
            self._ricorda(vecchio, nuovo)
            precarica = getattr(self.traduttore, "precarica", None)
            if precarica:
                precarica()
            self.avviso(_t("Il modello {vecchio} ragionava invece di tradurre: ora traduco con {nuovo}.", vecchio=vecchio, nuovo=nuovo))
        except Exception as e:  # noqa: BLE001 - si resta col vecchio e si dice cosa fare a mano
            log.warning("passaggio a %s non riuscito: %s", nuovo, e)
            self.avviso(_t("Il modello {modello} scrive il suo ragionamento invece della traduzione. In Impostazioni, Motori, Traduzione scegli {consigliato}, oppure riapri Configura Call Bridge.", modello=vecchio, consigliato=nuovo))

    def _ricorda(self, vecchio: str, nuovo: str) -> None:
        """Nelle impostazioni, rilette adesso: si cambia solo il modello e solo se è ancora quello vecchio."""
        carica, salva = self._carica, self._salva
        if carica is None or salva is None:
            from . import impostazioni as imp_mod
            carica, salva = carica or imp_mod.carica, salva or imp_mod.salva
        try:
            imp = carica()
            if stesso_modello(imp.modello_ollama, vecchio):
                salva(replace(imp, modello_ollama=nuovo))
        except Exception as e:  # noqa: BLE001 - la call continua col modello nuovo anche se il file non si scrive
            log.warning("impostazioni non aggiornate col modello nuovo: %s", e)
