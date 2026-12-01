"""Impostazioni di Voice Bridge: un file JSON in %APPDATA%\\VoiceBridge (o ~/.config su Linux).

Le chiavi API NON stanno qui: vivono nel Windows Credential Manager (vedi chiavi_api_sicure.py).
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

LINGUE = {
    "it": "Italiano",
    "en": "Inglese",
    "fr": "Francese",
    "de": "Tedesco",
    "es": "Spagnolo",
}

MODELLI_WHISPER = ["small", "medium", "large-v3-turbo", "large-v3"]

MOTORI_TRADUZIONE = {
    "ollama": "Locale — Ollama (nessun dato esce dal PC)",
    "claude": "Cloud — Claude API (Haiku 5.5)",
}

MOTORI_VOCE = {
    "piper": "Voce neurale locale — Piper (veloce)",
    "sistema": "Voce di Windows (riserva)",
    "clone_locale": "Mia voce — clone locale (GPU, in arrivo)",
    "clone_cloud": "Mia voce — clone cloud (ElevenLabs)",
}

MODALITA_TASTO = {
    "tieni": "Tieni premuto per parlare",
    "alterna": "Premi per iniziare, ripremi per finire (nessun controllo della tastiera)",
}

MODELLO_CLAUDE = "claude-haiku-5-5"


@dataclass
class Impostazioni:
    # Audio
    microfono: str = ""
    uscita_chiamata: str = ""
    microfono_virtuale: str = "CABLE Input (VB-Audio Virtual Cable)"
    tasto_parla: str = "Ctrl+Space"
    modalita_tasto: str = "tieni"  # "tieni" premuto oppure "alterna" (premi per iniziare, ripremi per finire)
    # Lingue
    mia_lingua: str = "it"
    lingua_interlocutore: str = "en"
    rileva_lingua_auto: bool = True
    # Motori
    modello_whisper: str = "large-v3-turbo"
    whisper_su_gpu: bool = True
    motore_traduzione: str = "ollama"
    modello_ollama: str = "qwen3:8b"
    indirizzo_ollama: str = "http://127.0.0.1:11434"
    usa_glossario: bool = True
    # Voce
    motore_voce: str = "piper"
    voce_piper_en: str = ""
    voce_piper_it: str = ""
    voce_elevenlabs: str = ""
    campione_voce: str = ""
    consenso_clonazione: bool = False
    # Privacy e controlli
    solo_locale: bool = True
    maschera_dati_sensibili: bool = True
    verifica_cifre: bool = True
    # Whisper può sentire male un numero (sulla voce di Utente "2.000" -> "200"): il controllo sulla traduzione non
    # lo vede, perché l'errore è già nell'originale. Con questa opzione le frasi con cifre aspettano un tuo Invia.
    conferma_cifre_capite: bool = True
    salva_trascrizioni: bool = False
    nascondi_in_condivisione: bool = True
    # Aspetto
    opacita: int = 88
    dimensione_testo: int = 15
    mostra_originale: bool = True
    extra: dict = field(default_factory=dict)

    @property
    def cloud_attivo(self) -> bool:
        return not self.solo_locale and (self.motore_traduzione == "claude" or self.motore_voce == "clone_cloud")


def cartella_dati() -> Path:
    base = os.environ.get("APPDATA") or os.path.expanduser("~/.config")
    p = Path(base) / "VoiceBridge"
    p.mkdir(parents=True, exist_ok=True)
    return p


def percorso_file() -> Path:
    return cartella_dati() / "impostazioni.json"


# Voci aggiunte al glossario predefinito dopo la prima installazione. Il glossario dell'utente è suo e non si
# riscrive: ogni blocco gli viene aggiunto in coda una volta sola (lo riconosce dall'intestazione), così una
# voce che poi cancella non ritorna.
AGGIUNTE_GLOSSARIO = {
    "1.4": "# aggiunte 1.4: errori di Whisper visti sulla voce di Utente\n"
           "hash = ascita\nIP\nquell'IP = quelli P, quelli pi, quell'i p\n"
           "indirizzo IP = indirizzo i p, indirizzo ipi\n",
}


def aggiorna_glossario(p: Path) -> None:
    try:
        testo = p.read_text(encoding="utf-8")
    except OSError:
        return
    nuovi = [blocco for blocco in AGGIUNTE_GLOSSARIO.values() if blocco.splitlines()[0] not in testo]
    if nuovi:
        p.write_text(testo.rstrip("\n") + "\n\n" + "\n".join(nuovi), encoding="utf-8")


def percorso_glossario() -> Path:
    p = cartella_dati() / "glossario.txt"
    if not p.exists():
        predefinito = Path(__file__).resolve().parent.parent / "dati" / "glossario_soc.txt"
        if predefinito.exists():
            p.write_text(predefinito.read_text(encoding="utf-8"), encoding="utf-8")
    aggiorna_glossario(p)
    return p


def carica() -> Impostazioni:
    try:
        dati = json.loads(percorso_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Impostazioni()
    noti = {f.name for f in fields(Impostazioni)}
    imp = Impostazioni(**{k: v for k, v in dati.items() if k in noti})
    if imp.motore_voce not in MOTORI_VOCE:
        imp.motore_voce = "piper"
    if imp.modalita_tasto not in MODALITA_TASTO:
        imp.modalita_tasto = "tieni"
    return imp


def salva(imp: Impostazioni) -> None:
    tmp = percorso_file().with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(imp), indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(percorso_file())
