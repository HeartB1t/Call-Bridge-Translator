"""Costruisce i motori dalle impostazioni, con riserve sensate e avvisi chiari invece di crash."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from . import impostazioni as imp_mod
from .chiavi_api_sicure import SERVIZI, leggi_chiave
from .glossario_termini_soc import Glossario
from .guardia_rete import GUARDIA
from .integrita_modelli import assicura_whisper, verifica_file_singoli
from .impostazioni import MODELLO_CLAUDE, MODELLO_OPENAI, Impostazioni, modello_cloud
from .mascheramento_dati_sensibili import MascheratoreDati
from .riconoscimento_whisper import RiconoscitoreWhisper
from .sintesi_vocale_motori import SintesiCloneLocale, SintesiElevenLabs, SintesiPiper, SintesiSistema
from .traduzione_motori import TraduttoreClaude, TraduttoreOllama
from .interfaccia import t as _t


@dataclass
class Motori:
    riconoscitore: RiconoscitoreWhisper
    traduttore: object
    sintesi: object
    sintesi_riserva: object | None
    mascheratore: MascheratoreDati
    avvisi: list[str] = field(default_factory=list)
    # Modalità interprete: la voce che senti in cuffia. Sempre locale e mai la tua voce clonata; None se spenta.
    sintesi_loro: object | None = None
    sintesi_loro_riserva: object | None = None


def assicura_voce(lingua: str, avvisi: list[str], avanzamento=None) -> str:
    """Scarica (una volta) la voce Piper della lingua, con impronte fissate, e la salva nelle impostazioni.
    Restituisce il percorso del .onnx, o "" se per quella lingua non c'è una voce o lo scaricamento non riesce."""
    from dataclasses import replace

    from .scaricamento import scarica_voce_piper, voce_piper_per
    voce = voce_piper_per(lingua)
    if not voce:
        return ""
    cartella = imp_mod.cartella_dati() / "voci"
    try:
        cartella.mkdir(parents=True, exist_ok=True)
        if avanzamento:
            avanzamento(_t('Scarico la voce per {lingua} (una volta sola)…', lingua=lingua))
        with GUARDIA.consenti_download():
            onnx = scarica_voce_piper(voce, cartella)
        problemi = verifica_file_singoli([onnx, onnx.with_name(onnx.name + ".json")], cartella)
        if problemi:
            avvisi.append(_t('Voce Piper {lingua} rifiutata, file alterati: {join}', lingua=lingua, join='; '.join(problemi)))
            return ""
    except Exception as e:  # noqa: BLE001 - senza rete si resta coi sottotitoli, con un avviso chiaro
        avvisi.append(_t('Voce per {lingua} non scaricata ({name__}): la traduzione resta nei sottotitoli', lingua=lingua, name__=type(e).__name__))
        return ""
    salvate = imp_mod.carica()
    imp_mod.salva(replace(salvate, voci_piper={**(salvate.voci_piper or {}), lingua: str(onnx)}))
    return str(onnx)


def costruisci(imp: Impostazioni, avanzamento=None, scarica_voci: bool = False) -> Motori:
    avvisi: list[str] = []
    glossario = Glossario.da_file(imp_mod.percorso_glossario()) if imp.usa_glossario else Glossario()
    from .configurazione_iniziale import precisione_whisper, questo_pc
    precisione = precisione_whisper(imp.whisper_precisione, questo_pc()) if imp.whisper_su_gpu else "float16"
    riconoscitore = RiconoscitoreWhisper(imp.modello_whisper, imp.whisper_su_gpu, glossario,
                                         risolvi_modello=lambda nome: assicura_whisper(nome, GUARDIA),
                                         precisione=precisione)
    termini = glossario.per_traduttore()
    mascheratore = MascheratoreDati(glossario.riservati, da_non_mascherare=glossario.termini)

    traduttore = TraduttoreOllama(imp.modello_ollama, imp.indirizzo_ollama, termini)
    if imp.motore_traduzione in imp_mod.TRADUTTORI_CLOUD:
        servizio = imp_mod.TRADUTTORI_CLOUD[imp.motore_traduzione]
        nome = SERVIZI[servizio]
        chiave = leggi_chiave(servizio)
        if imp.solo_locale:
            avvisi.append(_t("Solo locale attivo: uso Ollama invece di {nome}", nome=nome))
        elif not chiave:
            avvisi.append(_t("Chiave {nome} mancante (Impostazioni › Motori): uso Ollama", nome=nome))
        else:
            # Al cloud vanno i termini del glossario ma mai quelli riservati (revisione di sicurezza A2).
            traduttore = _traduttore_cloud(imp.motore_traduzione, chiave, glossario.per_traduttore(cloud=True),
                                           modello_cloud(imp, imp.motore_traduzione))
    traduttore.ambito = imp.ambito   # tipo di call: istruzioni ed esempi del traduttore (Impostazioni, Lingue)

    voci = imp.percorsi_voci()
    # La voce locale della lingua in cui parli nella call (e di quella in cuffia, con l'interprete): se manca e se ne
    # conosce una con le impronte fissate, la si scarica adesso. Prova 1.11.97: it->fr senza voce francese
    # ricadeva sulla voce di Windows, che il francese non l'ha: nella call non usciva niente.
    servono = [imp.lingua_interlocutore] + ([imp.mia_lingua] if imp.modalita_interprete else [])
    for lingua in dict.fromkeys(servono):
        if scarica_voci and not voci.get(lingua) and imp.motore_voce != "sistema":
            percorso = assicura_voce(lingua, avvisi, avanzamento)
            if percorso:
                voci[lingua] = percorso
    for lingua, percorso in list(voci.items()):
        if percorso:
            onnx = Path(percorso)
            problemi = verifica_file_singoli([onnx, onnx.with_name(onnx.name + ".json")], onnx.parent)
            if problemi:
                avvisi.append(_t('Voce Piper {lingua} rifiutata, file alterati: {join}', lingua=lingua, join='; '.join(problemi)))
                voci[lingua] = ""
    piper = SintesiPiper(voci)
    riserva = SintesiSistema()
    sintesi = piper
    if imp.motore_voce == "sistema":
        sintesi, riserva = SintesiSistema(), None
    elif imp.motore_voce in ("clone_cloud", "clone_locale"):
        if not imp.consenso_clonazione:
            avvisi.append(_t("Clonazione della voce senza consenso: uso Piper"))
        elif imp.motore_voce == "clone_locale":
            try:
                sintesi = SintesiCloneLocale()
            except RuntimeError as e:
                avvisi.append(str(e))
        elif imp.solo_locale:
            avvisi.append(_t("Solo locale attivo: il clone cloud è disattivato, uso Piper"))
        else:
            chiave = leggi_chiave("elevenlabs")
            if not chiave:
                avvisi.append(_t("Chiave ElevenLabs mancante (Impostazioni › Voce): uso Piper"))
            else:
                try:
                    sintesi = SintesiElevenLabs(chiave, imp.voce_elevenlabs)
                    # Riserva locale vera (Piper) quando c'è: serve anche per le frasi con dati riservati, che
                    # non vanno ad ElevenLabs (revisione di sicurezza A1), non solo se il cloud non risponde.
                    if piper.disponibile(imp.lingua_interlocutore):
                        riserva = piper
                except RuntimeError as e:
                    avvisi.append(str(e))
    if sintesi is piper and not piper.disponibile(imp.lingua_interlocutore):
        avvisi.append(_t("Nessuna voce Piper per {get}: provo con la voce di Windows; se non ce l'ha, la traduzione resta nei sottotitoli", get=imp_mod.LINGUE.get(imp.lingua_interlocutore, imp.lingua_interlocutore)))
        sintesi, riserva = SintesiSistema(), None
    sintesi_loro = riserva_loro = None
    if imp.modalita_interprete:
        # Un'istanza di Piper tutta sua: il thread della voce in cuffia e quello del microfono virtuale lavorano
        # insieme e non devono contendersi lo stesso oggetto. Il motore scelto in ⚙ › Voce qui non conta: in cuffia
        # non parla mai il clone (né locale né cloud), e niente di ciò che dice l'interlocutore esce dal PC.
        piper_loro = SintesiPiper(voci)
        if piper_loro.disponibile(imp.mia_lingua):
            sintesi_loro, riserva_loro = piper_loro, SintesiSistema()
        else:
            avvisi.append(_t('Modalità interprete: nessuna voce locale per «{mia_lingua}»: in cuffia uso la voce di Windows', mia_lingua=imp.mia_lingua))
            sintesi_loro = SintesiSistema()
    return Motori(riconoscitore, traduttore, sintesi, riserva, mascheratore, avvisi, sintesi_loro, riserva_loro)


def _traduttore_cloud(motore: str, chiave: str, termini: str, modello: str = ""):
    from .traduttori_cloud import TraduttoreDeepL, TraduttoreGoogle, TraduttoreOpenAI
    if motore == "openai":
        return TraduttoreOpenAI(chiave, modello=modello or MODELLO_OPENAI, termini=termini)
    if motore == "deepl":
        return TraduttoreDeepL(chiave, termini=termini)
    if motore == "google":
        return TraduttoreGoogle(chiave, termini=termini)
    return TraduttoreClaude(chiave, modello=modello or MODELLO_CLAUDE, termini=termini)


def provider_cloud(motori: Motori) -> tuple[str, ...]:
    """Gli unici host cloud che la guardia di rete deve lasciar passare, dedotti dai motori davvero in uso."""
    attivi = []
    if getattr(motori.traduttore, "cloud", False):
        attivi.append(getattr(motori.traduttore, "provider", "claude"))
    if isinstance(motori.sintesi, SintesiElevenLabs):
        attivi.append("elevenlabs")
    return tuple(attivi)
