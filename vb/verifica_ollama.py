"""Controllo dei modelli di Ollama contro le manomissioni (punto M6 della revisione di sicurezza).

Ollama non passa al modello le parole così come sono: le mette in uno stampo (il TEMPLATE), aggiunge un eventuale
testo SYSTEM e usa i parametri del modello (stop, top_p...). Chi rifà un modello con lo stesso nome (con
«ollama create» o «ollama cp») può cambiare lo stampo e aggiungere testo a ogni frase senza toccare i pesi.
Call Bridge Translator prima controllava solo che il nome esistesse.

Ora, prima della prima traduzione con un modello:
- per i modelli che Call Bridge Translator installa (MODELLI_FISSATI) l'impronta del manifest (/api/tags) deve essere quella
  ufficiale del registro di Ollama. Il manifest elenca le impronte di tutti i pezzi del modello (pesi, stampo,
  parametri, licenza), quindi se è quello ufficiale lo sono anche i pezzi che elenca. Si controlla poi che i file
  piccoli sul disco (stampo, parametri, configurazione) corrispondano davvero alle loro impronte e che i pesi abbiano
  la misura giusta. Solo una prova certa (impronta diversa, file cambiato, indirizzo web nello stampo) blocca il
  modello; se qualcosa non si riesce a verificare il modello si usa con un avviso chiaro («non verificabile»).
  Prova 1.12.6 sul portatile: con Ollama 0.40.22 /api/show per qwen3:4b-instruct restituisce lo stampo Jinja scritto
  nei pesi (GGUF) e non quello del manifest, e il controllo sul solo testo di /api/show bloccava il modello vero.
  Il testo di /api/show resta una conferma, non la prova;
- un modello scelto dall'utente non ha un riferimento ufficiale: si usa, con un avviso chiaro «non verificato».
  Si blocca solo se lo stampo o il SYSTEM contengono un indirizzo web (una traduzione non ne ha bisogno);
- i modelli «cloud» di Ollama non si usano: il testo uscirebbe dal PC passando da Ollama, fuori dalla guardia di
  rete di Call Bridge Translator.

Impronte lette il 12/12/2026 da registry.ollama.ai (manifest ricalcolati: coincidono con gli ID di ollama.com).
Quando Ollama ripubblica uno di questi modelli l'impronta cambia: va aggiornata qui, dopo averla verificata.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import urllib.request
from pathlib import Path
from typing import NamedTuple

from .interfaccia import t as _t

log = logging.getLogger("voicebridge.verifica_ollama")


class Riferimento(NamedTuple):
    manifest: str          # SHA-256 del manifest: il «digest» di /api/tags (le prime 12 cifre sono l'ID di ollama list)
    stampo: str            # SHA-256 del TEMPLATE del manifest (il blob «template»)
    parametri: dict        # i parametri del modello, come nel blob «params» ufficiale
    altri_stampi: tuple = ()   # altri testi ufficiali che /api/show può restituire (per esempio il Jinja del GGUF)

    @property
    def stampi(self) -> tuple:
        return (self.stampo, *self.altri_stampi)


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
        {"repeat_penalty": 1, "stop": ["<|im_start|>", "<|im_end|>"], "temperature": 0.7, "top_k": 20, "top_p": 0.8},
        # Ollama 0.40.22 (banco 1.12.6): /api/show dà il chat_template Jinja scritto nei pesi ufficiali 85e4a5b7…,
        # 4040 byte, identico byte per byte a tokenizer.chat_template del GGUF.
        ("40c21f34cf67d8c760ef72f8ad3ae5afad514299d4b06e91dd9a8d705af7b541",)),
    # Modelli più capaci da scaricare dall'app (vb/catalogo_modelli). Impronte lette il 13/12/2026 dal registro
    # con diagnostics/leggi_impronte.py sul portatile; 8b e 4b-instruct, già noti, tornavano uguali. Stampi e parametri
    # sono gli stessi blob delle famiglie già fissate.
    "qwen3:14b": Riferimento("bdbd181c33f2ed1b31c972991882db3cf4d192569092138a7d29e973cd9debe8", _STAMPO_QWEN3,
                             _PARAMETRI_QWEN3),
    "qwen3:30b-a3b-instruct-2507-q4_k_m": Riferimento(
        "19e422b0231392335cfc49cfd172de7034bb1aeabb08aa307cce745c60b272fe",
        "eade0a07cac7712787bbce23d12f9306adb4781d873d1df6e16f7840fa37afec",
        {"repeat_penalty": 1, "stop": ["<|im_start|>", "<|im_end|>"], "temperature": 0.7, "top_k": 20, "top_p": 0.8}),
}

_INDIRIZZO_WEB = re.compile(r"https?://|www\.|\]\(", re.IGNORECASE)
_MAX_RISPOSTA = 4 * 1024 * 1024


_FORMA_DIVERSA_DETTA: set = set()   # (modello, dubbi) già scritti nel registro da questo processo


class Esito(NamedTuple):
    # "verificato"; "solo_ollama" (dell'elenco di Call Bridge Translator «verificati solo da Ollama», senza istruzioni nascoste:
    # nessun avviso, deciso dopo il banco 1.13.1); "non_verificato" (modello dell'utente, senza riferimento);
    # "non_verificabile" (modello ufficiale
    # per impronta, ma un controllo non si è potuto fare o non torna in modo certo); "manomesso"; "cloud"
    stato: str
    motivo: str = ""  # cosa non combacia, in parole semplici (anche nel registro)

    @property
    def utilizzabile(self) -> bool:
        return self.stato in ("verificato", "solo_ollama", "non_verificato", "non_verificabile")


class ModelloManomesso(RuntimeError):
    """Il modello non è quello ufficiale (o è un modello cloud): Call Bridge Translator non lo usa."""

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


_MAX_FILE_PICCOLO = 1024 * 1024


def cartella_modelli() -> Path:
    """Dove Ollama tiene i modelli: OLLAMA_MODELS se c'è, altrimenti .ollama/models nella cartella dell'utente."""
    scelta = os.environ.get("OLLAMA_MODELS", "").strip()
    return Path(scelta) if scelta else Path.home() / ".ollama" / "models"


def _ollama_locale(indirizzo: str) -> bool:
    from urllib.parse import urlsplit
    host = (urlsplit(indirizzo if "//" in indirizzo else f"http://{indirizzo}").hostname or "").lower()
    return host in ("127.0.0.1", "localhost", "::1")


_TIPO_MANIFEST = "application/vnd.docker.distribution.manifest.v2+json"


def _cerca_nella_cartella(cartella_tag: Path, tag: str) -> Path | None:
    for candidato in (cartella_tag / tag, cartella_tag / tag.lower()):
        if candidato.is_file():
            return candidato
    if cartella_tag.is_dir():   # Linux distingue le maiuscole: «4b-instruct-2507-q4_K_M» scritto in minuscolo
        for f in cartella_tag.iterdir():
            if f.name.lower() == tag.lower() and f.is_file():
                return f
    return None


def _file_del_manifest(cartella: Path, modello: str) -> tuple[Path, bool] | None:
    """Il manifest che Ollama usa per `modello` e se sta nel posto che Ollama legge per primo.

    Ollama 0.40 (banco 1.12.7) tiene i manifest in «manifests-v2/ollama.com/…»; «ollama create» e «ollama cp»
    scrivono lì. La cartella vecchia «manifests/registry.ollama.ai/…» resta, con un involucro che rimanda al
    manifest vero. Si cerca prima nel posto nuovo: controllare solo quello vecchio vorrebbe dire controllare un file
    che Ollama non usa più."""
    nome = modello.strip()
    nome, _, tag = nome.rpartition(":") if ":" in nome.rsplit("/", 1)[-1] else (nome, "", "latest")
    parti = nome.split("/")
    if len(parti) <= 2:   # «qwen3:8b» è «library/qwen3» del registro ufficiale
        parti = (["library"] if len(parti) == 1 else []) + parti
        posti = [("manifests-v2", "ollama.com"), ("manifests-v2", "registry.ollama.ai"),
                 ("manifests", "registry.ollama.ai")]
    else:                 # «hf.co/utente/modello:tag»: l'host è già nel nome
        host, parti = parti[0], parti[1:]
        posti = [("manifests-v2", host), ("manifests", host)]
    for i, (sotto, host) in enumerate(posti):
        trovato = _cerca_nella_cartella(cartella.joinpath(sotto, host, *parti), tag)
        if trovato is not None:
            nuovo = sotto == "manifests-v2"
            # Con la cartella nuova presente, un manifest solo nella vecchia non è detto che Ollama lo usi.
            certo = nuovo or not (cartella / "manifests-v2").is_dir()
            return trovato, certo
    return None


def _sha256_file(percorso: Path) -> str:
    h = hashlib.sha256()
    with open(percorso, "rb") as f:
        for pezzo in iter(lambda: f.read(1 << 20), b""):
            h.update(pezzo)
    return h.hexdigest()


def controlla_disco(modello: str, rif: Riferimento, cartella: Path | None = None) -> tuple[str, str]:
    """I file del modello sul disco di questo PC. ("ok", ""), ("diverso", motivo) se un file non è quello ufficiale
    (prova certa), ("ignoto", motivo) se non si riesce a controllare (cartella diversa, file mancanti). Il motivo
    di «ignoto» va solo nel registro e resta in italiano."""
    cartella = cartella or cartella_modelli()
    try:
        trovato = _file_del_manifest(cartella, modello)
        if trovato is None:
            return "ignoto", "file del modello non trovati sul disco"
        percorso, certo = trovato
        grezzo = percorso.read_bytes()[:_MAX_FILE_PICCOLO + 1]
        if hashlib.sha256(grezzo).hexdigest() != rif.manifest:
            dati = json.loads(grezzo)
            rimando = [p for p in (dati.get("layers") or []) if isinstance(p, dict)
                       and p.get("mediaType") == _TIPO_MANIFEST] if isinstance(dati, dict) else []
            if len(rimando) == 1:
                # L'involucro della migrazione di Ollama 0.40: il manifest vero è un blob, indirizzato dal contenuto.
                if rimando[0].get("digest") != f"sha256:{rif.manifest}":
                    return ("diverso", _t("l'elenco dei file del modello è cambiato sul disco")) if certo else \
                        ("ignoto", "involucro nella cartella vecchia che rimanda a un altro manifest")
                vero = cartella / "blobs" / f"sha256-{rif.manifest}"
                if not vero.is_file():
                    return "ignoto", "manifest indicato dall'involucro non trovato"
                grezzo = vero.read_bytes()[:_MAX_FILE_PICCOLO + 1]
                if hashlib.sha256(grezzo).hexdigest() != rif.manifest:
                    return "diverso", _t("l'elenco dei file del modello è cambiato sul disco")
            elif certo:
                return "diverso", _t("l'elenco dei file del modello è cambiato sul disco")
            else:
                return "ignoto", "manifest nella cartella vecchia diverso, Ollama usa quella nuova"
        manifest = json.loads(grezzo)
        pezzi = [manifest.get("config") or {}, *(manifest.get("layers") or [])]
        for pezzo in pezzi:
            impronta = str(pezzo.get("digest") or "")
            if not re.fullmatch(r"sha256:[0-9a-f]{64}", impronta):
                return "diverso", _t("l'elenco dei file del modello è cambiato sul disco")
            blob = cartella / "blobs" / impronta.replace(":", "-")
            if not blob.is_file():
                return "ignoto", "file del modello non trovati sul disco"
            misura = pezzo.get("size")
            if isinstance(misura, int) and blob.stat().st_size != misura:
                return "diverso", _t("un file del modello ha una misura diversa da quella ufficiale")
            if blob.stat().st_size <= _MAX_FILE_PICCOLO and _sha256_file(blob) != impronta[7:]:
                return "diverso", _t("un file del modello (stampo, parametri o configurazione) è stato cambiato")
        return "ok", ""
    except (OSError, ValueError) as e:
        return "ignoto", f"file del modello non leggibili ({type(e).__name__})"


_SISTEMA_TRA_VIRGOLETTE = re.compile(r'^SYSTEM[ \t]+"""(.*?)"""', re.MULTILINE | re.DOTALL)
_SISTEMA_SU_UNA_RIGA = re.compile(r'^SYSTEM[ \t]+(.+)$', re.MULTILINE)


def sistema_dal_modelfile(modelfile: str) -> str:
    """Le istruzioni nascoste (righe SYSTEM) scritte nel modelfile che /api/show restituisce. Il resto del modelfile
    (licenza, percorsi) non conta: la licenza contiene indirizzi web legittimi."""
    pezzi = _SISTEMA_TRA_VIRGOLETTE.findall(modelfile)
    senza = _SISTEMA_TRA_VIRGOLETTE.sub("", modelfile)
    pezzi += [r.strip().strip('"') for r in _SISTEMA_SU_UNA_RIGA.findall(senza)]
    return "\n".join(p for p in pezzi if p.strip())


def controlla(indirizzo: str, modello: str, timeout: float = 5.0, cartella: Path | None = None) -> Esito:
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
    if not sistema.strip():   # Ollama 0.40.22 non ha il campo «system»: la riga SYSTEM sta solo nel modelfile
        sistema = sistema_dal_modelfile(scheda.get("modelfile") if isinstance(scheda.get("modelfile"), str) else "")
    parametri = leggi_parametri(scheda.get("parameters") if isinstance(scheda.get("parameters"), str) else "")
    con_indirizzi = bool(_INDIRIZZO_WEB.search(stampo) or _INDIRIZZO_WEB.search(sistema))

    rif = riferimento(modello)
    if rif is None:
        if con_indirizzi:
            return Esito("manomesso", _t("lo stampo delle frasi o le istruzioni nascoste contengono un indirizzo web"))
        if sistema.strip():
            return Esito("non_verificato", _t("ha istruzioni nascoste (SYSTEM)"))
        from .catalogo_modelli import cerca   # qui: catalogo_modelli importa questo modulo
        if cerca(modello) is not None:
            return Esito("solo_ollama")
        return Esito("non_verificato")

    # 1. Prova certa: il manifest. È quello che Ollama usa per trovare pesi, stampo e parametri.
    digest = str(voce.get("digest") or "").lower().removeprefix("sha256:")
    if digest != rif.manifest:
        return Esito("manomesso", _t("impronta {trovata} invece di {attesa}", trovata=digest[:12] or "?",
                                         attesa=rif.manifest[:12]))
    # 2. Una traduzione non ha mai bisogno di indirizzi web: se ci sono, qualcuno li ha messi.
    if con_indirizzi:
        return Esito("manomesso", _t("lo stampo delle frasi o le istruzioni nascoste contengono un indirizzo web"))
    # 3. I file sul disco: chi riscrive un file al posto suo lascia il manifest com'era.
    disco, motivo_disco = ("ignoto", "Ollama non è su questo PC") if not _ollama_locale(indirizzo) \
        else controlla_disco(modello, rif, cartella)
    if disco == "diverso":
        return Esito("manomesso", motivo_disco)
    # 4. Quello che Ollama dice di usare. Il testo cambia con la versione di Ollama: è una conferma, non la prova.
    dubbi = []
    if hashlib.sha256(stampo.encode("utf-8")).hexdigest() not in rif.stampi:
        dubbi.append(_t("lo stampo delle frasi (template) non è quello originale"))
    if sistema.strip():
        dubbi.append(_t("ha istruzioni nascoste (SYSTEM)"))
    if not _stessi_parametri(parametri, rif.parametri):
        dubbi.append(_t("i parametri non sono quelli originali"))
    if disco == "ok":
        if dubbi and (modello, tuple(dubbi)) not in _FORMA_DIVERSA_DETTA:
            _FORMA_DIVERSA_DETTA.add((modello, tuple(dubbi)))   # banco 1.13.2: la stessa riga due volte di fila
            # Banco 1.13.1 (30B su Ollama 0.40): questa riga, scritta come un dubbio subito prima di «verificato»,
            # sembrava una contraddizione. La prova sono l'impronta e i file sul disco; /api/show è solo una conferma
            # e il suo testo cambia con la versione di Ollama (stampo riscritto, parametri in altro ordine).
            log.info("modello %s: impronta e file sul disco originali. Il riassunto che Ollama ne dà (/api/show) è "
                     "scritto in un'altra forma (%s): normale con questa versione di Ollama, non cambia l'esito",
                     modello, "; ".join(dubbi))
        return Esito("verificato")
    if not dubbi:
        return Esito("verificato")
    log.warning("modello %s: file sul disco non controllati (%s)", modello, motivo_disco)
    return Esito("non_verificabile", "; ".join(dubbi))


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
        return _t("Traduzione bloccata: {modello} è un modello cloud di Ollama e il testo delle frasi uscirebbe dal PC. Scegli un modello locale in Impostazioni, Motori, Traduzione.", modello=modello)
    return _t("Traduzione bloccata per sicurezza: il modello {modello} non è quello originale. Motivo: {motivo}. Qualcuno o un programma lo ha cambiato. Va riscaricato pulito: usa il pulsante «Riscarica».", modello=modello, motivo=esito.motivo)


def testo_non_verificato(modello: str, esito: Esito) -> str:
    testo = _t("Attenzione: il modello di traduzione {modello} non è tra quelli che Call Bridge Translator sa verificare. Funziona, ma nessuno ha controllato che sia quello originale. Se non l'hai scelto tu, torna al modello consigliato in Impostazioni, Motori, Traduzione.", modello=modello)
    return f"{testo} ({esito.motivo})" if esito.motivo else testo


def testo_non_verificabile(modello: str, esito: Esito) -> str:
    return _t("Attenzione: il modello {modello} ha l'impronta ufficiale, ma un controllo non torna. Motivo: {motivo}. Call Bridge Translator lo usa lo stesso. Se l'avviso resta, riscaricalo con il pulsante «Riscarica».", modello=modello, motivo=esito.motivo)


def testo_avviso(modello: str, esito: Esito) -> str:
    """Il testo per l'utente di ogni esito che non è «verificato» ("" per verificato)."""
    if not esito.utilizzabile:
        return testo_modello_bloccato(modello, esito)
    if esito.stato == "non_verificato":
        return testo_non_verificato(modello, esito)
    if esito.stato == "non_verificabile":
        return testo_non_verificabile(modello, esito)
    return ""
