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
    }
    return testi.get(nome_intero(modello.nome), (modello.descrizione, modello.sistema))


SPAZIO_IN_PIU_GB = 1.0   # Ollama scarica in file temporanei prima di spostarli: un po' di margine sul disco


def memoria_video(nome: str) -> float:
    return VIDEO_OLLAMA.get(nome.lower(), 0.0)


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
    """Scarica (se manca), verifica l'impronta ufficiale e fa una traduzione di prova: (secondi, traduzione).
    Qualunque controllo non riuscito solleva un'eccezione e il modello in uso resta quello di prima."""
    if riferimento(nome) is None:
        raise ValueError(_t("{modello} non è tra i modelli che Call Bridge sa verificare.", modello=nome))
    from .traduzione_motori import prova_traduzione
    scarica_modello_ollama(indirizzo, nome, avanzamento, timeout=60)   # controlla l'impronta appena scaricato
    if avanzamento:
        avanzamento(_t("Traduzione di prova…"), None)
    return prova_traduzione(indirizzo, nome)   # precarica() rifà il controllo prima di caricare il modello
