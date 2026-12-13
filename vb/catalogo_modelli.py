"""Modelli di traduzione che Call Bridge sa verificare, da scaricare dall'app su chi ha una scheda video più grande.

Richiesta del 12/12: «chi può, può scaricare un modello più performante e installarlo». Regole:
- in elenco solo modelli con l'impronta ufficiale fissata in vb/verifica_ollama.MODELLI_FISSATI, letta alla fonte
  (manifest di registry.ollama.ai): meglio un elenco corto che un modello non verificabile;
- per ogni modello si dice se su QUESTO PC è consigliato, ci sta accanto a Whisper o serve una scheda più grande;
- «Scarica e prova»: Ollama scarica (e verifica i pezzi), Call Bridge controlla l'impronta del manifest e i file sul
  disco (vb/configurazione_iniziale.scarica_modello_ollama), poi fa una traduzione di prova e ne misura il tempo;
- il modello in uso non cambia finché il nuovo non è verificato e non si preme Salva; quello vecchio resta in Ollama.
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import NamedTuple

from .configurazione_iniziale import (
    FATTORE_WHISPER_COMPRESSO, MARGINE_VIDEO_GB, MODELLO_4B, VIDEO_OLLAMA, VIDEO_WHISPER, ProfiloPC, precisione_whisper,
    scarica_modello_ollama, scegli_motori)
from .interfaccia import t as _t
from .verifica_ollama import cartella_modelli, nome_intero, riferimento


class ModelloVerificato(NamedTuple):
    nome: str
    scaricamento_gb: float   # quanto pesa da scaricare (pesi del manifest ufficiale)
    descrizione: str         # testo italiano, tradotto con _t quando si mostra
    sistema: str             # per quale PC è consigliato, a prescindere da quello in uso (il prodotto va su PC diversi)


# Dal più leggero al più capace. Un modello si aggiunge qui solo dopo averne fissato l'impronta in MODELLI_FISSATI.
CATALOGO: tuple[ModelloVerificato, ...] = (
    ModelloVerificato(MODELLO_4B, 2.5, "Leggero e veloce.",
                      "PC con scheda NVIDIA da 4 a 8 GB, o senza scheda con almeno 16 GB di memoria."),
    ModelloVerificato("qwen3:8b", 5.2, "Traduce meglio del 4B.", "PC con scheda NVIDIA da 10 GB in su."),
    ModelloVerificato("qwen3:14b", 9.3, "Traduce meglio dell'8B.", "PC con scheda NVIDIA da 12 GB in su."),
    ModelloVerificato("qwen3:30b-a3b-instruct-2507-q4_K_M", 18.6,
                      "Il più capace. Veloce per la sua misura: a ogni parola lavora solo una parte del modello.",
                      "PC con scheda NVIDIA da 24 GB (per esempio RTX 3090 o 4090)."),
)

# Modelli della libreria ufficiale di Ollama che Call Bridge NON sa verificare con un'impronta sua: Ollama controlla
# che ogni pezzo scaricato sia integro (sha256), ma un modello cambiato dopo sul disco non si riconoscerebbe.
# A schermo stanno in una sezione a parte, «verificati solo da Ollama». Misure dal registro, arrotondate.
SOLO_OLLAMA: tuple[ModelloVerificato, ...] = (
    ModelloVerificato("gemma4:12b", 8.0, "Di Google, la generazione più recente.",
                      "PC con scheda NVIDIA da 12 GB in su."),
    ModelloVerificato("gemma3:12b", 8.1, "Di Google, buono in molte lingue.", "PC con scheda NVIDIA da 12 GB in su."),
    ModelloVerificato("gemma3:27b", 17.0, "Di Google, più capace del 12B.", "PC con scheda NVIDIA da 24 GB."),
    ModelloVerificato("mistral-small3.2:24b", 15.0, "Di Mistral, forte nelle lingue europee.",
                      "PC con scheda NVIDIA da 24 GB."),
    ModelloVerificato("aya-expanse:32b", 20.0, "Di Cohere, fatto per tradurre fra 23 lingue.",
                      "PC con scheda NVIDIA da 24 GB."),
)

# Solo la libreria ufficiale di Ollama: niente indirizzi di altri siti (hf.co/…), niente spazi utente (nome/modello),
# niente modelli «-cloud» che girano sui server di Ollama e manderebbero fuori il testo della call.
_NOME_OLLAMA = re.compile(r"^[a-z0-9][a-z0-9._-]{0,79}(?::[a-z0-9][a-z0-9._-]{0,79})?$")


def nome_scaricabile(nome: str) -> bool:
    from .verifica_ollama import e_cloud
    nome = nome.strip().lower()
    return bool(_NOME_OLLAMA.match(nome)) and not e_cloud(nome)


def verificato_da_call_bridge(nome: str) -> bool:
    return riferimento(nome) is not None


def cerca(nome: str) -> ModelloVerificato | None:
    """Il modello di uno dei due elenchi (verificati da Call Bridge o solo da Ollama), se c'è."""
    return next((m for m in (*CATALOGO, *SOLO_OLLAMA) if nome_intero(m.nome) == nome_intero(nome)), None)


def descrivi(modello: ModelloVerificato) -> tuple[str, str]:
    """(descrizione, sistema consigliato) nella lingua dell'interfaccia. Le chiamate a _t con il testo scritto qui
    servono a sviluppo/testi_interfaccia.py, che trova i testi da tradurre solo così."""
    testi = {
        nome_intero(MODELLO_4B): (_t("Leggero e veloce."),
                                  _t("PC con scheda NVIDIA da 4 a 8 GB, o senza scheda con almeno 16 GB di memoria.")),
        "qwen3:8b": (_t("Traduce meglio del 4B."), _t("PC con scheda NVIDIA da 10 GB in su.")),
        "qwen3:14b": (_t("Traduce meglio dell'8B."), _t("PC con scheda NVIDIA da 12 GB in su.")),
        "qwen3:30b-a3b-instruct-2507-q4_k_m": (
            _t("Il più capace. Veloce per la sua misura: a ogni parola lavora solo una parte del modello."),
            _t("PC con scheda NVIDIA da 24 GB (per esempio RTX 3090 o 4090).")),
        "gemma4:12b": (_t("Di Google, la generazione più recente."), _t("PC con scheda NVIDIA da 12 GB in su.")),
        "gemma3:12b": (_t("Di Google, buono in molte lingue."), _t("PC con scheda NVIDIA da 12 GB in su.")),
        "gemma3:27b": (_t("Di Google, più capace del 12B."), _t("PC con scheda NVIDIA da 24 GB.")),
        "mistral-small3.2:24b": (_t("Di Mistral, forte nelle lingue europee."), _t("PC con scheda NVIDIA da 24 GB.")),
        "aya-expanse:32b": (_t("Di Cohere, fatto per tradurre fra 23 lingue."), _t("PC con scheda NVIDIA da 24 GB.")),
    }
    return testi.get(nome_intero(modello.nome), (modello.descrizione, modello.sistema))


SPAZIO_IN_PIU_GB = 1.0   # Ollama scarica in file temporanei prima di spostarli: un po' di margine sul disco


def memoria_video(nome: str) -> float:
    if nome.lower() in VIDEO_OLLAMA:
        return VIDEO_OLLAMA[nome.lower()]
    # Modelli senza misura nostra: il peso da scaricare più circa 1 GB per il contesto.
    altro = next((m for m in SOLO_OLLAMA if nome_intero(m.nome) == nome_intero(nome)), None)
    return altro.scaricamento_gb + 1.0 if altro else 0.0


class Giudizio(NamedTuple):
    stato: str    # "consigliato", "ci_sta", "stretto", "processore"
    testo: str


def _gb(valore: float) -> str:
    from .interfaccia import lingua
    testo = f"{valore:.1f}".rstrip("0").rstrip(".")
    return testo.replace(".", ",") if lingua() in ("it", "es", "fr", "de", "pt", "ru", "tr", "id", "vi") else testo


def giudica(modello: ModelloVerificato, pc: ProfiloPC, imp) -> Giudizio:
    """Su questo PC, accanto al Whisper scelto: consigliato, ci sta, o serve una scheda più grande."""
    if not pc.gpu or pc.vram_gb <= 0:
        return Giudizio("processore", _t("Senza scheda NVIDIA gira sul processore: più è grande, più è lento."))
    whisper = VIDEO_WHISPER.get(imp.modello_whisper, 1.8) if imp.whisper_su_gpu else 0.0
    if precisione_whisper(getattr(imp, "whisper_precisione", "auto"), pc) == "int8_float16":
        whisper *= FATTORE_WHISPER_COMPRESSO
    serve = whisper + memoria_video(modello.nome) + MARGINE_VIDEO_GB
    if nome_intero(scegli_motori(pc).modello_ollama) == nome_intero(modello.nome):
        return Giudizio("consigliato", _t("Ci sta. È quello che la configurazione sceglie di serie: il più veloce."))
    if serve <= pc.vram_gb:
        return Giudizio("ci_sta", _t("Ci sta: circa {gb} GB di memoria video su {totale}, insieme a Whisper.",
                                     gb=_gb(serve), totale=_gb(pc.vram_gb)))
    return Giudizio("stretto", _t("Serve una scheda da almeno {gb} GB: su questa ({totale} GB) andrebbe in parte sul "
                                  "processore e le frasi arriverebbero tardi.", gb=_gb(serve), totale=_gb(pc.vram_gb)))


def proposto(pc: ProfiloPC, imp) -> ModelloVerificato | None:
    """Il modello che l'app propone da sola per QUESTO PC: il più capace che ci sta nella scheda video accanto a
    Whisper. Senza scheda NVIDIA il 4B, se la memoria basta (gira sul processore, come sceglie la configurazione)."""
    if not pc.gpu or pc.vram_gb <= 0:
        return CATALOGO[0] if pc.ram_gb >= 16 else None
    adatti = [m for m in CATALOGO if giudica(m, pc, imp).stato in ("consigliato", "ci_sta")]
    return adatti[-1] if adatti else None


def spazio_libero_gb(cartella: Path | None = None) -> float | None:
    """Spazio libero dove Ollama tiene i modelli (la cartella può non esistere ancora: si guarda la più vicina)."""
    percorso = Path(cartella or cartella_modelli())
    for candidato in (percorso, *percorso.parents):
        try:
            if candidato.exists():
                return shutil.disk_usage(candidato).free / 1e9
        except OSError:
            return None
    return None


def spazio_sufficiente(modello: ModelloVerificato, libero_gb: float | None) -> bool:
    return libero_gb is None or libero_gb >= modello.scaricamento_gb + SPAZIO_IN_PIU_GB


def scarica_e_prova(indirizzo: str, nome: str, avanzamento=None) -> tuple[float, str]:
    """Scarica (se manca), verifica e fa una traduzione di prova: (secondi, traduzione). Con un modello che Call
    Bridge conosce si controlla anche l'impronta ufficiale; con gli altri vale solo il controllo di Ollama sui pezzi.
    Qualunque controllo non riuscito solleva un'eccezione e il modello in uso resta quello di prima."""
    nome = nome.strip()
    if riferimento(nome) is None and not nome_scaricabile(nome):
        raise ValueError(_t("«{modello}» non è un modello della libreria di Ollama che Call Bridge può scaricare.",
                            modello=nome))
    from .traduzione_motori import prova_traduzione
    scarica_modello_ollama(indirizzo, nome, avanzamento, timeout=60)   # controlla l'impronta appena scaricato
    if avanzamento:
        avanzamento(_t("Traduzione di prova…"), None)
    return prova_traduzione(indirizzo, nome)   # precarica() rifà il controllo prima di caricare il modello
