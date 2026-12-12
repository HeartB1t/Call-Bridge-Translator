"""Controllo dei modelli di Ollama contro le manomissioni (punto M6 della revisione di sicurezza).

Ollama non passa al modello le parole così come sono: le mette in uno stampo (il TEMPLATE), aggiunge un eventuale
testo SYSTEM e usa i parametri del modello (stop, top_p...). Chi rifà un modello con lo stesso nome (con
«ollama create» o «ollama cp») può cambiare lo stampo e aggiungere testo a ogni frase senza toccare i pesi.
Call Bridge prima controllava solo che il nome esistesse.

Ora, prima della prima traduzione con un modello:
- per i modelli che Call Bridge installa (MODELLI_FISSATI) l'impronta del manifest deve essere quella ufficiale
  del registro di Ollama, l'impronta dello stampo quella ufficiale, nessun SYSTEM e gli stessi parametri. Se una
  cosa non combacia il modello non si usa e la barra dice cosa fare;
- un modello scelto dall'utente non ha un riferimento ufficiale: si usa, con un avviso chiaro «non verificato».
  Si blocca solo se lo stampo o il SYSTEM contengono un indirizzo web (una traduzione non ne ha bisogno);
- i modelli «cloud» di Ollama non si usano: il testo uscirebbe dal PC passando da Ollama, fuori dalla guardia di
  rete di Call Bridge.

Impronte lette il 12/12/2026 da registry.ollama.ai (manifest ricalcolati: coincidono con gli ID di ollama.com).
Quando Ollama ripubblica uno di questi modelli l'impronta cambia: va aggiornata qui, dopo averla verificata.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import urllib.request
from typing import NamedTuple

from .interfaccia import t as _t

log = logging.getLogger("voicebridge.verifica_ollama")


class Riferimento(NamedTuple):
    manifest: str          # SHA-256 del manifest: il «digest» di /api/tags (le prime 12 cifre sono l'ID di ollama list)
    stampo: str            # SHA-256 del TEMPLATE (il testo che /api/show restituisce)
    parametri: dict        # i parametri del modello, come nel blob «params» ufficiale


_PARAMETRI_QWEN3 = {"repeat_penalty": 1, "stop": ["<|im_start|>", "<|im_end|>"], "temperature": 0.6, "top_k": 20,
                    "top_p": 0.95}
_STAMPO_QWEN3 = "ae370d884f108d16e7cc8fd5259ebc5773a0afa6e078b11f4ed7e39a27e0dfc4"

MODELLI_FISSATI: dict[str, Riferimento] = {
    "qwen3:8b": Riferimento("500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41", _STAMPO_QWEN3,
                            _PARAMETRI_QWEN3),
    "qwen3:1.7b": Riferimento("8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7", _STAMPO_QWEN3,
                              _PARAMETRI_QWEN3),
    # La versione che ragiona sempre: chi aggiorna dalla 1.12.0 la ha ancora, e all'avvio passa da solo alla
    # instruct (vb/modello_senza_ragionamento). Stampo suo, stessi parametri della 8b.
    "qwen3:4b": Riferimento("359d7dd4bcdab3d86b87d73ac27966f4dbb9f5efdfcc75d34a8764a09474fae7",
                            "2d54db2b9bb29ce7db54fea63a891f5859603813c555b1f88b5e0994652897f9", _PARAMETRI_QWEN3),
    "qwen3:4b-instruct-2507-q4_k_m": Riferimento(
        "0edcdef34593eac1aa2be9c7d06c432dcf81945adca5eca2f27662c18f168ba0",
        "eade0a07cac7712787bbce23d12f9306adb4781d873d1df6e16f7840fa37afec",
        {"repeat_penalty": 1, "stop": ["<|im_start|>", "<|im_end|>"], "temperature": 0.7, "top_k": 20, "top_p": 0.8}),
}

_INDIRIZZO_WEB = re.compile(r"https?://|www\.|\]\(", re.IGNORECASE)
_MAX_RISPOSTA = 4 * 1024 * 1024


class Esito(NamedTuple):
    stato: str        # "verificato", "non_verificato" (modello dell'utente), "manomesso", "cloud"
    motivo: str = ""  # per «manomesso»: cosa non combacia, in parole semplici (anche nel registro)

    @property
    def utilizzabile(self) -> bool:
        return self.stato in ("verificato", "non_verificato")


class ModelloManomesso(RuntimeError):
    """Il modello non è quello ufficiale (o è un modello cloud): Call Bridge non lo usa."""

    def __init__(self, modello: str, esito: Esito):
        super().__init__(f"{modello}: {esito.motivo or esito.stato}")
        self.modello, self.esito = modello, esito


def nome_intero(nome: str) -> str:
    """«qwen3» e «qwen3:latest» sono lo stesso modello per Ollama; le maiuscole non contano."""
    nome = nome.strip().lower()
    return nome if ":" in nome.rsplit("/", 1)[-1] else f"{nome}:latest"


def riferimento(modello: str) -> Riferimento | None:
    return MODELLI_FISSATI.get(nome_intero(modello))


def e_cloud(modello: str) -> bool:
    """I modelli di Ollama che girano sui suoi server: «gpt-oss:120b-cloud», «qwen3-coder:480b-cloud»..."""
    tag = nome_intero(modello).rsplit(":", 1)[-1]
    return tag == "cloud" or tag.endswith("-cloud")


def _apri(indirizzo: str):
    from .traduzione_motori import _SenzaRinvii
    indirizzo = indirizzo.strip().rstrip("/")
    if "//" not in indirizzo:
        indirizzo = "http://" + indirizzo
    return indirizzo, urllib.request.build_opener(urllib.request.ProxyHandler({}), _SenzaRinvii).open


def _json(apri, richiesta, timeout: float):
    with apri(richiesta, timeout=timeout) as r:
        grezzo = r.read(_MAX_RISPOSTA + 1)
    if len(grezzo) > _MAX_RISPOSTA:
        raise ValueError("risposta di Ollama troppo grande")
    dati = json.loads(grezzo)
    if not isinstance(dati, dict):
        raise ValueError("risposta di Ollama non valida")
    return dati


def leggi_parametri(testo: str) -> dict:
    """I parametri come li scrive /api/show («stop  "<|im_end|>"» una riga per valore) in un dizionario. «stop»
    può ripetersi e diventa un elenco; i numeri tornano numeri."""
    valori: dict = {}
    for riga in (testo or "").splitlines():
        parti = riga.strip().split(None, 1)
        if len(parti) != 2:
            continue
        chiave, grezzo = parti[0], parti[1].strip()
        if len(grezzo) >= 2 and grezzo[0] == grezzo[-1] == '"':
            valore: object = grezzo[1:-1]
        else:
            try:
                valore = json.loads(grezzo)
            except ValueError:
                valore = grezzo
        if chiave == "stop":
            valori.setdefault("stop", []).append(valore)
        else:
            valori[chiave] = valore
    return valori


def _stessi_parametri(trovati: dict, attesi: dict) -> bool:
    if set(trovati) != set(attesi):
        return False
    for chiave, atteso in attesi.items():
        valore = trovati[chiave]
        if isinstance(atteso, list):
            if sorted(map(str, valore if isinstance(valore, list) else [valore])) != sorted(map(str, atteso)):
                return False
        elif not isinstance(valore, (int, float)) or isinstance(valore, bool) or abs(valore - atteso) > 1e-9:
            return False
    return True


def controlla(indirizzo: str, modello: str, timeout: float = 5.0) -> Esito:
    """Controlla il modello installato in Ollama. Solleva OSError se Ollama non risponde e LookupError se il
    modello non c'è: chi chiama li tratta come oggi (Ollama spento, modello da scaricare)."""
    if e_cloud(modello):
        return Esito("cloud")
    base, apri = _apri(indirizzo)
    elenco = _json(apri, f"{base}/api/tags", timeout).get("models")
    voce = next((v for v in elenco or [] if isinstance(v, dict)
                 and nome_intero(str(v.get("name") or v.get("model") or "")) == nome_intero(modello)), None)
    if voce is None:
        raise LookupError(modello)
    richiesta = urllib.request.Request(f"{base}/api/show", data=json.dumps({"model": modello}).encode(),
                                       headers={"Content-Type": "application/json"})
    scheda = _json(apri, richiesta, timeout)
    stampo = scheda.get("template") if isinstance(scheda.get("template"), str) else ""
    sistema = scheda.get("system") if isinstance(scheda.get("system"), str) else ""
    parametri = leggi_parametri(scheda.get("parameters") if isinstance(scheda.get("parameters"), str) else "")

    rif = riferimento(modello)
    if rif is None:
        if _INDIRIZZO_WEB.search(stampo) or _INDIRIZZO_WEB.search(sistema):
            return Esito("manomesso", _t("lo stampo delle frasi o le istruzioni nascoste contengono un indirizzo web"))
        return Esito("non_verificato", _t("ha istruzioni nascoste (SYSTEM)") if sistema.strip() else "")
    digest = str(voce.get("digest") or "").lower().removeprefix("sha256:")
    if digest != rif.manifest:
        return Esito("manomesso", _t("impronta {trovata} invece di {attesa}", trovata=digest[:12] or "?",
                                         attesa=rif.manifest[:12]))
    if hashlib.sha256(stampo.encode("utf-8")).hexdigest() != rif.stampo:
        return Esito("manomesso", _t("lo stampo delle frasi (template) non è quello originale"))
    if sistema.strip():
        return Esito("manomesso", _t("ha istruzioni nascoste (SYSTEM)"))
    if not _stessi_parametri(parametri, rif.parametri):
        return Esito("manomesso", _t("i parametri non sono quelli originali"))
    return Esito("verificato")


def elimina(indirizzo: str, modello: str, timeout: float = 30.0) -> None:
    """Toglie il modello da Ollama (DELETE /api/delete), prima di riscaricarlo pulito."""
    base, apri = _apri(indirizzo)
    richiesta = urllib.request.Request(f"{base}/api/delete", data=json.dumps({"model": modello}).encode(),
                                       headers={"Content-Type": "application/json"}, method="DELETE")
    with apri(richiesta, timeout=timeout) as r:
        r.read(65536)


def testo_modello_bloccato(modello: str, esito: Esito) -> str:
    """Il messaggio per l'utente quando il modello non si usa: cosa succede, perché, cosa fare."""
    if esito.stato == "cloud":
        return _t("Traduzione bloccata: {modello} è un modello cloud di Ollama e il testo delle frasi uscirebbe dal PC. Scegli un modello locale in Impostazioni, Traduzione.", modello=modello)
    return _t("Traduzione bloccata per sicurezza: il modello {modello} non è quello originale ({motivo}). Qualcuno o un programma lo ha cambiato. Riapri Configura Call Bridge e premi «Riscarica»: lo toglie e lo scarica pulito.", modello=modello, motivo=esito.motivo)


def testo_non_verificato(modello: str, esito: Esito) -> str:
    testo = _t("Attenzione: il modello di traduzione {modello} non è tra quelli che Call Bridge sa verificare. Funziona, ma nessuno ha controllato che sia quello originale. Se non l'hai scelto tu, torna al modello consigliato in Impostazioni, Traduzione.", modello=modello)
    return f"{testo} ({esito.motivo})" if esito.motivo else testo
