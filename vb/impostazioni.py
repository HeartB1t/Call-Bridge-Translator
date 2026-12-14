"""Impostazioni di Call Bridge Translator: un file JSON in %APPDATA%\\CallBridgeTranslator (o ~/.config su Linux).

Le chiavi API NON stanno qui: vivono nel Windows Credential Manager (vedi chiavi_api_sicure.py).
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from .lingue import elenco as _elenco_lingue
from .interfaccia import testi_fissi, LINGUE_INTERFACCIA, t as _t

LINGUE = _elenco_lingue()   # le 100 lingue di Whisper; livelli e limiti in vb/lingue.py

MODELLI_WHISPER = ["small", "medium", "large-v3-turbo", "large-v3"]

MOTORI_TRADUZIONE: dict[str, str] = {}
# Traduttori cloud: motore -> nome della chiave nel Gestore credenziali (vb/chiavi_api_sicure.SERVIZI).
TRADUTTORI_CLOUD = {"claude": "anthropic", "openai": "openai", "deepl": "deepl", "google": "google"}


@testi_fissi(globals())
def _testi_motori_traduzione():
    # Testi fissi ritradotti a ogni cambio della lingua dell'interfaccia (vb/interfaccia.testi_fissi).
    MOTORI_TRADUZIONE = {
        "ollama": _t("Ollama in locale (la traduzione resta sul PC)"),
        "claude": _t("Claude in cloud (con la tua chiave)"),
        "openai": _t("OpenAI in cloud (con la tua chiave)"),
        "deepl": _t("DeepL in cloud (con la tua chiave)"),
        "google": _t("Google Traduttore in cloud (con la tua chiave)"),
    }
    return {"MOTORI_TRADUZIONE": MOTORI_TRADUZIONE}


MOTORI_VOCE: dict[str, str] = {}


@testi_fissi(globals())
def _testi_motori_voce():
    # Testi fissi ritradotti a ogni cambio della lingua dell'interfaccia (vb/interfaccia.testi_fissi).
    MOTORI_VOCE = {
        "piper": _t("Piper, voce neurale locale (veloce)"),
        "sistema": _t("Voce di Windows (riserva)"),
        "clone_locale": _t("La mia voce clonata con GPU (in arrivo)"),
        "clone_cloud": _t("La mia voce clonata con ElevenLabs (cloud)"),
    }
    return {"MOTORI_VOCE": MOTORI_VOCE}


AMBITI: dict[str, str] = {}


@testi_fissi(globals())
def _testi_ambiti():
    AMBITI = {
        "generale": _t("Generale"),
        "it_sicurezza": _t("Informatica e sicurezza"),
    }
    return {"AMBITI": AMBITI}


MODALITA_TASTO: dict[str, str] = {}


@testi_fissi(globals())
def _testi_modalita_tasto():
    # Testi fissi ritradotti a ogni cambio della lingua dell'interfaccia (vb/interfaccia.testi_fissi).
    MODALITA_TASTO = {
        "tieni": _t("Tieni premuto per parlare"),
        "alterna": _t("Premi per iniziare, ripremi per finire (nessun controllo della tastiera)"),
    }
    return {"MODALITA_TASTO": MODALITA_TASTO}


MODELLO_CLAUDE = "claude-haiku-5-5"
MODELLO_OPENAI = "gpt-5-mini"
# Solo Claude e OpenAI hanno modelli da scegliere; DeepL e Google no.
MODELLI_CLOUD_PREDEFINITI = {"claude": MODELLO_CLAUDE, "openai": MODELLO_OPENAI}
_NOME_MODELLO_CLOUD = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,99}$")


# Il modello di Ollama si sceglie solo dalla libreria ufficiale di Ollama (o tra quelli verificati da Call Bridge Translator):
# niente indirizzi di altri siti (hf.co/…), niente spazi utente (nome/modello), niente modelli «-cloud» che girano
# sui server di Ollama e manderebbero fuori il testo della call. Vale nel campo, al Salva e alla lettura del file.
_NOME_MODELLO_OLLAMA = re.compile(r"^[a-z0-9][a-z0-9._-]{0,79}(?::[a-z0-9][a-z0-9._-]{0,79})?$")


def modello_ollama_ammesso(nome: str) -> bool:
    nome = (nome or "").strip().lower()
    if not _NOME_MODELLO_OLLAMA.match(nome):
        return False
    etichetta = nome.rsplit(":", 1)[1] if ":" in nome else ""
    return not (etichetta == "cloud" or etichetta.endswith("-cloud"))


def modello_cloud(imp, motore: str) -> str:
    """Il modello da usare per quel traduttore cloud: quello scelto, o il predefinito."""
    scelto = (imp.modelli_cloud or {}).get(motore, "") if isinstance(imp.modelli_cloud, dict) else ""
    return scelto if scelto and _NOME_MODELLO_CLOUD.match(scelto) else MODELLI_CLOUD_PREDEFINITI.get(motore, "")
# VB-Audio Hi-Fi Cable è gratuito; VB-Cable A+B ("CABLE-A Output (VB-Audio Cable A)") e Voicemeeter vanno bene uguale.
CATTURA_LORO_PREDEFINITA = "Hi-Fi Cable Output (VB-Audio Hi-Fi Cable)"


# Comandi della barra che si possono nascondere (Impostazioni > Aspetto). La fase, il livello «tu» (dice se la tua
# voce va nella call o se c'è il Muto) e la chiusura restano sempre.
ELEMENTI_BARRA: dict[str, str] = {}


@testi_fissi(globals())
def _testi_elementi_barra():
    # Testi fissi ritradotti a ogni cambio della lingua dell'interfaccia (vb/interfaccia.testi_fissi).
    ELEMENTI_BARRA = {
        "lingue": _t("Lingue della call (IT | EN)"),
        "muto": _t("Muto"),
        "diretta": _t("Diretta"),
        "sottofondo": _t("Sottofondo"),
        "info": _t("Spiegazione dei comandi (i)"),
        "modo": _t("Locale o cloud"),
        "misuratori": _t("Livello di chi parla nella call"),
        "parla": _t("Pulsante per parlare"),
        "impostazioni": _t("Pulsante delle Impostazioni"),
        "resoconto": _t("Resoconto della call"),
        "versione": _t("Versione"),
    }
    return {"ELEMENTI_BARRA": ELEMENTI_BARRA}


NASCOSTI_DI_SERIE = ("diretta", "sottofondo", "modo", "resoconto")

PRECISIONI_WHISPER: dict[str, str] = {}
SOTTOTITOLI_PROVVISORI: dict[str, str] = {}


@testi_fissi(globals())
def _testi_precisioni_whisper():
    # Testi fissi ritradotti a ogni cambio della lingua dell'interfaccia (vb/interfaccia.testi_fissi).
    PRECISIONI_WHISPER = {
        "auto": _t("Automatica (secondo la scheda video)"),
        "float16": _t("Piena (più memoria video)"),
        "int8_float16": _t("Compressa (meno memoria video)"),
    }
    SOTTOTITOLI_PROVVISORI = {
        "auto": _t("Automatici (accesi con almeno 8 GB di memoria video)"),
        "si": _t("Sempre accesi"),
        "no": _t("Spenti"),
    }
    return {"PRECISIONI_WHISPER": PRECISIONI_WHISPER, "SOTTOTITOLI_PROVVISORI": SOTTOTITOLI_PROVVISORI}


@dataclass
class Impostazioni:
    # Audio
    microfono: str = ""
    uscita_chiamata: str = ""
    microfono_virtuale: str = "CABLE Input (VB-Audio Virtual Cable)"
    tasto_parla: str = "Ctrl+Space"
    modalita_tasto: str = "tieni"  # "tieni" premuto oppure "alterna" (premi per iniziare, ripremi per finire)
    # Modalità interprete: in cuffia senti l'interlocutore nella tua lingua (vedi interprete_cuffie.py).
    # Spenta, tutto resta com'era: sottotitoli e basta, call catturata in loopback.
    modalita_interprete: bool = False
    cattura_loro: str = CATTURA_LORO_PREDEFINITA  # capo di registrazione del SECONDO cavo virtuale
    uscita_cuffie: str = ""                        # vuoto = uscita predefinita di sistema
    volume_originale: int = 20                     # percento: la voce originale sotto la traduzione
    # Call miste (colleghi italiani + supporto inglese), dalla 1.9.0. Voce diretta: senza tasto la tua voce passa
    # nella call così com'è (dal microfono virtuale); col tasto premuto passa solo la traduzione.
    # 1.12: spenta di serie per chi installa da zero (revisione di sicurezza M4: senza tasto la voce dal vivo va nella
    # call, e una barra riaperta la rimandava subito). Chi aggiorna la ritrova com'era: è salvata nelle impostazioni.
    voce_diretta: bool = False
    # Muto ricordato: una barra riaperta (menu Start, aggiornamento, riavvio dopo le impostazioni) riparte col Muto
    # com'era. Prima della 1.12 ripartiva sempre senza, con la Diretta accesa: la voce andava subito nella call.
    muto: bool = False
    # Cancellazione dell'eco sul microfono, per chi usa le casse invece delle cuffie: toglie la voce della call
    # che il microfono risente, prima di Whisper. Spenta di serie (con le cuffie non serve e aggiunge 0,15 s).
    cancella_eco: bool = False
    # Audio della call dal suo programma (Zoom, Teams…) invece che dal secondo cavo o dall'intera uscita (1.12, a
    # scelta; di serie il cavo, già provato). programma_call: chiave di vb.cattura_processo.PROGRAMMI_CALL, "" = auto.
    cattura_programma: bool = False
    programma_call: str = ""
    # Voce in sottofondo: col tasto premuto e mentre suona la traduzione, la tua voce resta a volume basso.
    voce_sottofondo: bool = False
    volume_sottofondo: int = 10                    # percento (1.10.5: da 20, al 20 % l'altra parte la trascriveva)
    # Lingue
    mia_lingua: str = "it"
    lingua_interlocutore: str = "en"
    rileva_lingua_auto: bool = True
    # Motori
    modello_whisper: str = "large-v3-turbo"
    whisper_su_gpu: bool = True
    # 1.12.4: «auto» = compresso (int8_float16) sotto 6 GB di memoria video, pieno (float16) sopra. Prova sul
    # portatile da 4 GB: large-v3-turbo compresso sta accanto al modello 4B, riconoscimento sbagliato dal 28 al 16 %.
    whisper_precisione: str = "auto"
    # Sottotitoli provvisori mentre l'altro parla. «auto» = accesi con almeno 8 GB di memoria video: sotto, la
    # trascrizione provvisoria occupa la scheda e la frase finita aspetta (prova 1.12.3: 6 s invece di 4).
    sottotitoli_provvisori: str = "auto"
    motore_traduzione: str = "ollama"
    modello_ollama: str = "qwen3:8b"
    indirizzo_ollama: str = "http://127.0.0.1:11434"
    # Modello scelto per i traduttori cloud che ne hanno più d'uno: {"claude": "...", "openai": "..."}. Vuoto = il
    # predefinito (MODELLI_CLOUD_PREDEFINITI), il più veloce per il tempo reale.
    modelli_cloud: dict = field(default_factory=dict)
    usa_glossario: bool = True
    # Voce
    motore_voce: str = "piper"
    voce_piper_en: str = ""
    voce_piper_it: str = ""
    voci_piper: dict = field(default_factory=dict)   # 1.10: {lingua: percorso .onnx} per le lingue oltre en/it
    voce_elevenlabs: str = ""
    campione_voce: str = ""
    consenso_clonazione: bool = False
    # Privacy e controlli
    solo_locale: bool = True
    maschera_dati_sensibili: bool = True
    verifica_cifre: bool = True
    # Se Whisper sentisse male un numero, il controllo sulla traduzione non lo vedrebbe (l'errore sarebbe già
    # nell'originale). Opzione di riserva, spenta: nel collaudo non si è visto un errore così.
    conferma_cifre_capite: bool = False
    salva_trascrizioni: bool = False
    # Resoconto di ogni call (trascrizione con orari e chi parla, più riassunto): spento di serie, dati sensibili.
    resoconto_call: bool = False
    giorni_resoconti: int = 30   # dopo quanti giorni si cancellano da soli (0 = mai)
    nascondi_in_condivisione: bool = True
    # Aspetto
    # Tempi di risposta sulla barra (fine della frase → sottotitolo tradotto o voce nella call). Spenti di serie per
    # chi installa; chi aggiorna da una versione che li mostrava sempre li ritrova accesi.
    mostra_tempi: bool = False
    # Comandi della barra che l'utente ha scelto di non vedere (chiavi di ELEMENTI_BARRA). Nascondere un comando non
    # cambia la sua funzione. Chi aggiorna li vede tutti, come prima; chi installa parte dall'insieme essenziale.
    barra_nascosti: list = field(default_factory=lambda: list(NASCOSTI_DI_SERIE))
    # Lingua dei menu e dei messaggi (vb/interfaccia), separata dalle lingue della call. "" = quella di Windows.
    lingua_interfaccia: str = ""
    # Tipo di call (AMBITI): istruzioni ed esempi del traduttore. Chi installa da zero parte da «generale»; chi
    # aggiorna resta su «it_sicurezza», le istruzioni con cui ha usato Call Bridge Translator finora.
    ambito: str = "generale"
    opacita: int = 88
    dimensione_testo: int = 15
    mostra_originale: bool = True
    extra: dict = field(default_factory=dict)

    def percorsi_voci(self) -> dict[str, str]:
        """{lingua: percorso .onnx} di tutte le voci Piper installate."""
        voci = {k: v for k, v in (self.voci_piper or {}).items() if isinstance(k, str) and isinstance(v, str) and v}
        voci.update({k: v for k, v in (("en", self.voce_piper_en), ("it", self.voce_piper_it)) if v})
        return voci

    @property
    def cloud_attivo(self) -> bool:
        return not self.solo_locale and (self.motore_traduzione in TRADUTTORI_CLOUD or self.motore_voce == "clone_cloud")


def cartella_dati() -> Path:
    # Dalla 1.11 «CallBridgeTranslator»; la cartella «VoiceBridge» delle versioni prima viene spostata qui la prima volta
    # (vb/migrazione_nome.py). Se lo spostamento non riesce si continua a usare quella vecchia.
    from .migrazione_nome import cartella
    p = cartella("APPDATA", Path(os.path.expanduser("~/.config")))
    p.mkdir(parents=True, exist_ok=True)
    return p


def percorso_file() -> Path:
    return cartella_dati() / "impostazioni.json"


# Voci aggiunte al glossario predefinito dopo la prima installazione. Il glossario dell'utente è suo e non si
# riscrive: ogni blocco gli viene aggiunto in coda una volta sola (lo riconosce dall'intestazione), così una
# voce che poi cancella non ritorna.
AGGIUNTE_GLOSSARIO = {
    "1.4": "# aggiunte 1.4: errori di Whisper visti nel collaudo\n"
           "hash = ascita\nIP\nquell'IP = quelli P, quelli pi, quell'i p\n"
           "indirizzo IP = indirizzo i p, indirizzo ipi\n",
}


# Il glossario generale si riconosce dalla prima riga, anche in quelli copiati prima del nome «Call Bridge Translator».
_INIZI_GLOSSARIO_GENERALE = ("# Glossario di Call Bridge Translator, versione generale.",
                             "# Glossario di Call Bridge, versione generale.")


def aggiorna_glossario(p: Path) -> None:
    try:
        testo = p.read_text(encoding="utf-8")
    except OSError:
        return
    # Si riconosce dall'inizio dell'intestazione ("# aggiunte 1.4"): il resto della riga può cambiare tra versioni.
    if any(inizio in testo for inizio in _INIZI_GLOSSARIO_GENERALE):   # dalla 1.12.7 chi installa da zero ha il glossario generale: niente aggiunte
        return
    nuovi = [blocco for blocco in AGGIUNTE_GLOSSARIO.values() if blocco.split(":")[0] not in testo]
    if nuovi:
        p.write_text(testo.rstrip("\n") + "\n\n" + "\n".join(nuovi), encoding="utf-8")


def percorso_glossario() -> Path:
    p = cartella_dati() / "glossario.txt"
    if not p.exists():
        # Dalla 1.12.7 il glossario di partenza è generale, senza termini di un settore. Chi aggiorna tiene il suo.
        predefinito = Path(__file__).resolve().parent.parent / "data" / "glossario_iniziale.txt"
        if predefinito.exists():
            p.write_text(predefinito.read_text(encoding="utf-8"), encoding="utf-8")
    aggiorna_glossario(p)
    return p


_AVVISI: list[str] = []
_ALLARMI: list[str] = []   # come gli avvisi, ma in una finestra che resta finché non la chiudi


def avvisi_caricamento() -> list[str]:
    """Avvisi nati leggendo le impostazioni (una volta sola: poi la lista si svuota)."""
    avvisi = list(_AVVISI)
    _AVVISI.clear()
    return avvisi


def allarmi_caricamento() -> list[str]:
    """Avvisi da non perdere nati leggendo le impostazioni: vanno nella finestra sopra la barra (una volta sola)."""
    allarmi = list(_ALLARMI)
    _ALLARMI.clear()
    return allarmi


def carica() -> Impostazioni:
    try:
        dati = json.loads(percorso_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Impostazioni()
    noti = {f.name for f in fields(Impostazioni)}
    imp = Impostazioni(**{k: v for k, v in dati.items() if k in noti})
    if not isinstance(imp.modello_ollama, str) or not modello_ollama_ammesso(imp.modello_ollama):
        # Banco 1.13.1: «hf.co/x/y» era stato salvato. Un nome fuori dalla libreria di Ollama non si usa.
        scartato = imp.modello_ollama
        imp.modello_ollama = Impostazioni().modello_ollama
        # Banco 1.13.2: niente nel registro, il file restava col nome scartato e l'avviso sulla barra spariva
        # aprendo le Impostazioni. Ora: riga nel registro, file corretto subito, finestra che resta.
        import logging
        logging.getLogger("voicebridge").warning("impostazioni: modello di traduzione %r scartato (non della "
                                                 "libreria ufficiale di Ollama), ora %s", str(scartato)[:80],
                                                 imp.modello_ollama)
        _ALLARMI.append(_t("Il modello di traduzione «{scartato}» non è della libreria ufficiale di Ollama e non si "
                           "usa: ora è {modello}. Puoi sceglierne un altro in Impostazioni, Motori.",
                           scartato=str(scartato)[:80], modello=imp.modello_ollama))
        if isinstance(dati, dict):
            try:
                dati["modello_ollama"] = imp.modello_ollama
                _scrivi_dati(dati)
            except OSError:
                logging.getLogger("voicebridge").warning("impostazioni: file non corretto, riprovo al prossimo avvio")
    if isinstance(dati, dict) and "muto" not in dati and imp.voce_diretta:
        # Impostazioni di una versione fino alla 1.11.0, che il Muto non lo salvava: non sappiamo se era acceso.
        # Con la Diretta accesa, ripartire smutati manderebbe subito la voce nella call: si parte col Muto e lo si
        # dice sulla barra. Senza Diretta dal vivo non passa niente, quindi si lascia com'è.
        imp.muto = True
        _AVVISI.append(_t("Dopo l'aggiornamento Call Bridge Translator è ripartito col Muto acceso: nella call non esce niente "
                       "finché non lo spegni."))
    if isinstance(dati, dict) and "mostra_tempi" not in dati:
        imp.mostra_tempi = True
    if isinstance(dati, dict) and "barra_nascosti" not in dati:
        imp.barra_nascosti = []    # chi aggiorna ritrova la barra com'era, con tutti i comandi
    if not isinstance(imp.barra_nascosti, list):
        imp.barra_nascosti = list(NASCOSTI_DI_SERIE)
    imp.barra_nascosti = [k for k in imp.barra_nascosti if k in ELEMENTI_BARRA]
    if isinstance(dati, dict) and "lingua_interfaccia" not in dati:
        imp.lingua_interfaccia = "it"   # chi aggiorna aveva tutto in italiano e lo ritrova così
    if isinstance(dati, dict) and "ambito" not in dati:
        imp.ambito = "it_sicurezza"
    if imp.ambito not in AMBITI:
        imp.ambito = "generale"
    if imp.lingua_interfaccia not in ("", *LINGUE_INTERFACCIA):
        imp.lingua_interfaccia = ""
    if imp.whisper_precisione not in PRECISIONI_WHISPER:
        imp.whisper_precisione = "auto"
    if imp.sottotitoli_provvisori not in SOTTOTITOLI_PROVVISORI:
        imp.sottotitoli_provvisori = "auto"
    if imp.motore_voce not in MOTORI_VOCE:
        imp.motore_voce = "piper"
    if not isinstance(imp.voci_piper, dict):
        imp.voci_piper = {}
    if not isinstance(imp.modelli_cloud, dict):
        imp.modelli_cloud = {}
    imp.modelli_cloud = {k: v for k, v in imp.modelli_cloud.items()
                         if k in MODELLI_CLOUD_PREDEFINITI and isinstance(v, str) and _NOME_MODELLO_CLOUD.match(v)}
    for campo in ("mia_lingua", "lingua_interlocutore"):
        if getattr(imp, campo) not in LINGUE:
            setattr(imp, campo, getattr(Impostazioni(), campo))
    from .cattura_processo import PROGRAMMI_CALL
    if imp.programma_call not in PROGRAMMI_CALL:
        imp.programma_call = ""
    if imp.modalita_tasto not in MODALITA_TASTO:
        imp.modalita_tasto = "tieni"
    try:
        imp.volume_originale = min(100, max(0, int(imp.volume_originale)))
    except (TypeError, ValueError):
        imp.volume_originale = Impostazioni().volume_originale
    try:
        imp.volume_sottofondo = min(50, max(5, int(imp.volume_sottofondo)))
    except (TypeError, ValueError):
        imp.volume_sottofondo = Impostazioni().volume_sottofondo
    try:
        imp.giorni_resoconti = min(3650, max(0, int(imp.giorni_resoconti)))
    except (TypeError, ValueError):
        imp.giorni_resoconti = Impostazioni().giorni_resoconti
    return imp


# Campi che cambiano solo l'aspetto della barra e delle finestre: si applicano subito alle finestre e non toccano la
# catena audio. Prova 1.12.5: cambiare solo la lingua dell'interfaccia e premere Salva riavviava tutta la catena
# (mezzo secondo di buco nella call) senza motivo.
SOLO_ASPETTO = frozenset({"lingua_interfaccia", "opacita", "dimensione_testo", "mostra_originale", "mostra_tempi",
                          "barra_nascosti", "nascondi_in_condivisione"})


def serve_riavvio(prima: Impostazioni, dopo: Impostazioni) -> bool:
    """True se tra `prima` e `dopo` cambia qualcosa che la catena audio usa (motori, audio, lingue, privacy...)."""
    a, b = asdict(prima), asdict(dopo)
    return any(a[nome] != b[nome] for nome in a if nome not in SOLO_ASPETTO)


def salva(imp: Impostazioni) -> None:
    _scrivi_dati(asdict(imp))


def _scrivi_dati(dati: dict) -> None:
    tmp = percorso_file().with_suffix(".tmp")
    tmp.write_text(json.dumps(dati, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(percorso_file())
