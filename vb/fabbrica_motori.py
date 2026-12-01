"""Costruisce i motori dalle impostazioni, con riserve sensate e avvisi chiari invece di crash."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from . import impostazioni as imp_mod
from .chiavi_api_sicure import leggi_chiave
from .glossario_termini_soc import Glossario
from .guardia_rete import GUARDIA
from .integrita_modelli import assicura_whisper, verifica_file_singoli
from .impostazioni import Impostazioni
from .mascheramento_dati_sensibili import MascheratoreDati
from .riconoscimento_whisper import RiconoscitoreWhisper
from .sintesi_vocale_motori import SintesiCloneLocale, SintesiElevenLabs, SintesiPiper, SintesiSistema
from .traduzione_motori import TraduttoreClaude, TraduttoreOllama


@dataclass
class Motori:
    riconoscitore: RiconoscitoreWhisper
    traduttore: object
    sintesi: object
    sintesi_riserva: object | None
    mascheratore: MascheratoreDati
    avvisi: list[str] = field(default_factory=list)


def costruisci(imp: Impostazioni) -> Motori:
    avvisi: list[str] = []
    glossario = Glossario.da_file(imp_mod.percorso_glossario()) if imp.usa_glossario else Glossario()
    riconoscitore = RiconoscitoreWhisper(imp.modello_whisper, imp.whisper_su_gpu, glossario,
                                         risolvi_modello=lambda nome: assicura_whisper(nome, GUARDIA))
    termini = glossario.per_traduttore()
    mascheratore = MascheratoreDati(glossario.riservati, da_non_mascherare=glossario.termini)

    traduttore = TraduttoreOllama(imp.modello_ollama, imp.indirizzo_ollama, termini)
    if imp.motore_traduzione == "claude":
        chiave = leggi_chiave("anthropic")
        if imp.solo_locale:
            avvisi.append("Solo locale attivo: uso Ollama invece di Claude")
        elif not chiave:
            avvisi.append("Chiave Claude API mancante (Impostazioni › Motori): uso Ollama")
        else:
            traduttore = TraduttoreClaude(chiave, termini=termini)

    voci = {"en": imp.voce_piper_en, "it": imp.voce_piper_it}
    for lingua, percorso in list(voci.items()):
        if percorso:
            onnx = Path(percorso)
            problemi = verifica_file_singoli([onnx, onnx.with_name(onnx.name + ".json")], onnx.parent)
            if problemi:
                avvisi.append(f"Voce Piper {lingua} rifiutata, file alterati: {'; '.join(problemi)}")
                voci[lingua] = ""
    piper = SintesiPiper(voci)
    riserva = SintesiSistema()
    sintesi = piper
    if imp.motore_voce == "sistema":
        sintesi, riserva = SintesiSistema(), None
    elif imp.motore_voce in ("clone_cloud", "clone_locale"):
        if not imp.consenso_clonazione:
            avvisi.append("Clonazione della voce senza consenso: uso Piper")
        elif imp.motore_voce == "clone_locale":
            try:
                sintesi = SintesiCloneLocale()
            except RuntimeError as e:
                avvisi.append(str(e))
        elif imp.solo_locale:
            avvisi.append("Solo locale attivo: il clone cloud è disattivato, uso Piper")
        else:
            chiave = leggi_chiave("elevenlabs")
            if not chiave:
                avvisi.append("Chiave ElevenLabs mancante (Impostazioni › Voce): uso Piper")
            else:
                try:
                    sintesi = SintesiElevenLabs(chiave, imp.voce_elevenlabs)
                except RuntimeError as e:
                    avvisi.append(str(e))
    if sintesi is piper and not piper.disponibile(imp.lingua_interlocutore):
        avvisi.append("Voce Piper non installata: esegui scarica_voci_piper.py. Intanto uso la voce di Windows")
        sintesi, riserva = SintesiSistema(), None
    return Motori(riconoscitore, traduttore, sintesi, riserva, mascheratore, avvisi)


def provider_cloud(motori: Motori) -> tuple[str, ...]:
    """Gli unici host cloud che la guardia di rete deve lasciar passare, dedotti dai motori davvero in uso."""
    attivi = []
    if getattr(motori.traduttore, "cloud", False):
        attivi.append("claude")
    if isinstance(motori.sintesi, SintesiElevenLabs):
        attivi.append("elevenlabs")
    return tuple(attivi)
