"""Configurazione automatica: dal PC e dai dispositivi audio presenti alle impostazioni giuste.

Logica pura e senza Qt, così si prova ovunque: la usano la configurazione guidata del setup
(`configura_voicebridge.py`) e il comando `controlla` del collaudo.

- `rileva_pc`: scheda NVIDIA e memoria video (da nvidia-smi), memoria del PC.
- `scegli_motori`: Whisper e modello Ollama adatti a quel PC.
- `proponi_dispositivi`: microfono e cuffie vere, primo cavo (microfono virtuale per la call), secondo cavo
  (audio della call per l'interprete), e cosa manca.
- `istruzioni_videochiamata`: cosa impostare in Zoom, Teams e Meet, con i nomi veri dei dispositivi.
"""
from __future__ import annotations

import ctypes
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field

from .interprete_cuffie import cavo_virtuale
from .interfaccia import t as _t
from .traduzione_motori import MODELLO_SENZA_RAGIONAMENTO

# ---------------------------------------------------------------------------------------------- PC


@dataclass(frozen=True)
class ProfiloPC:
    gpu: str = ""          # nome della scheda NVIDIA, "" se non c'è
    vram_gb: float = 0.0   # memoria video
    ram_gb: float = 0.0    # memoria del PC


def _nvidia_smi() -> str:
    eseguibile = shutil.which("nvidia-smi")
    if not eseguibile and sys.platform == "win32":
        candidato = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "nvidia-smi.exe")
        eseguibile = candidato if os.path.isfile(candidato) else None
    if not eseguibile:
        return ""
    try:
        uscita = subprocess.run([eseguibile, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
                                capture_output=True, text=True, timeout=10,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return ""
    return uscita.stdout if uscita.returncode == 0 else ""


def leggi_nvidia_smi(testo: str) -> tuple[str, float]:
    """"NVIDIA GeForce RTX 3090, 24576" -> ("NVIDIA GeForce RTX 3090", 24.0). Con più schede, quella con più memoria."""
    migliore = ("", 0.0)
    for riga in testo.splitlines():
        nome, _, memoria = riga.rpartition(",")
        try:
            gb = float(memoria.strip()) / 1024
        except ValueError:
            continue
        if nome.strip() and gb > migliore[1]:
            migliore = (nome.strip(), round(gb, 1))
    return migliore


def _ram_gb() -> float:
    if sys.platform == "win32":
        class _Stato(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        stato = _Stato()
        stato.dwLength = ctypes.sizeof(_Stato)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stato)):
            return round(stato.ullTotalPhys / 1024 ** 3, 1)
        return 0.0
    try:
        return round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024 ** 3, 1)
    except (ValueError, OSError, AttributeError):
        return 0.0


def librerie_cuda_presenti() -> bool:
    """cuBLAS e cuDNN (installati con pip da requirements-cuda.lock) ci sono? Senza, Whisper sulla scheda video
    fallisce alla prima frase e ripiega sulla CPU (prova della 1.7.8 sulla RTX 3090: il setup non le aveva messe)."""
    import importlib.util
    try:
        return all(importlib.util.find_spec(m) is not None for m in ("nvidia.cublas", "nvidia.cudnn"))
    except (ImportError, ValueError):
        return False


def rileva_pc() -> ProfiloPC:
    gpu, vram = leggi_nvidia_smi(_nvidia_smi())
    return ProfiloPC(gpu, vram, _ram_gb())


_QUESTO_PC: ProfiloPC | None = None


def questo_pc() -> ProfiloPC:
    """rileva_pc() una volta per processo (nvidia-smi costa qualche decimo di secondo a ogni riavvio della catena)."""
    global _QUESTO_PC
    if _QUESTO_PC is None:
        try:
            _QUESTO_PC = rileva_pc()
        except Exception:  # noqa: BLE001 - senza informazioni si resta sulle scelte di sempre
            _QUESTO_PC = ProfiloPC("", 0.0, 0.0)
    return _QUESTO_PC


VRAM_PER_WHISPER_PIENO = 6.0
VRAM_PER_PROVVISORI = 8.0


def precisione_whisper(scelta: str, pc: ProfiloPC) -> str:
    """compute_type di faster-whisper sulla GPU. «auto»: compresso sotto 6 GB di memoria video."""
    if scelta in ("float16", "int8_float16"):
        return scelta
    return "int8_float16" if pc.gpu and 0 < pc.vram_gb < VRAM_PER_WHISPER_PIENO else "float16"


def sottotitoli_provvisori(scelta: str, pc: ProfiloPC, whisper_su_cuda: bool) -> bool:
    """«auto»: accesi solo con Whisper sulla scheda video e almeno 8 GB (sulla 3090 come prima). Sotto, la
    trascrizione provvisoria occupava la scheda e la frase finita aspettava dietro (prova 1.12.3, 4 GB)."""
    if scelta == "si":
        return True
    if scelta == "no":
        return False
    return whisper_su_cuda and pc.vram_gb >= VRAM_PER_PROVVISORI


@dataclass(frozen=True)
class SceltaMotori:
    modello_whisper: str
    whisper_su_gpu: bool
    modello_ollama: str
    spiegazione: str
    avviso: str = ""
    # Un Whisper più grande che su questa scheda ci sta lo stesso, se l'utente lo sceglie in Impostazioni: per lui
    # nessun avviso sulla memoria (4 GB: large-v3-turbo compresso, 3,6 GB misurati col modello 4B).
    whisper_alternativo: str = ""


# Memoria video occupata (GB, misure indicative con il contesto di Ollama fisso a 4096: vedi traduzione_motori).
# Prima della 1.12 Ollama sceglieva da solo un contesto enorme sulle schede grandi: 14,5-15,8 GB su una 3090.
# Whisper in float16 (pesi + memoria di lavoro), qwen3 Q4_K_M di Ollama (pesi + contesto da 4096).
VIDEO_WHISPER = {"tiny": 0.2, "base": 0.3, "small": 0.5, "medium": 1.8, "large-v3-turbo": 1.8, "turbo": 1.8,
                 "large-v3": 3.2, "large-v2": 3.2}
# qwen3:4b: 2,5 GB di pesi + 0,6 GB di contesto (36 strati x 8 teste x 128 x 2 x 2 byte x 4096) + lavoro.
# La 4B è la versione «instruct-2507» (stessa misura): «qwen3:4b» da solo ragiona sempre (prova 1.12.0 sul portatile).
MODELLO_4B = MODELLO_SENZA_RAGIONAMENTO
# qwen3:30b-a3b: 18,6 GB di pesi + 0,4 GB di contesto (48 strati x 4 teste) + lavoro. Stima, da misurare sul fisso.
VIDEO_OLLAMA = {"qwen3:0.6b": 0.8, "qwen3:1.7b": 1.6, "qwen3:4b": 3.4, MODELLO_4B.lower(): 3.4, "qwen3:8b": 5.6,
                "qwen3:14b": 9.5, "qwen3:30b-a3b-instruct-2507-q4_k_m": 19.6}
MARGINE_VIDEO_GB = 0.5   # schermo, browser e la call stessa usano un po' di memoria video


# Whisper compresso (int8_float16): misurato sul portatile da 4 GB, large-v3-turbo + qwen3:4b-instruct = 3,6 GB in tutto.
FATTORE_WHISPER_COMPRESSO = 0.55


def memoria_video_necessaria(modello_whisper: str, whisper_su_gpu: bool, modello_ollama: str,
                             ollama_locale: bool = True, compresso: bool = False) -> float:
    """GB di memoria video che servono a Whisper (se è sulla scheda) e al modello Ollama (sempre sulla scheda, se
    c'è: Ollama la usa da solo)."""
    totale = VIDEO_WHISPER.get(modello_whisper, 1.8) if whisper_su_gpu else 0.0
    if compresso:
        totale *= FATTORE_WHISPER_COMPRESSO
    if ollama_locale:
        totale += VIDEO_OLLAMA.get(modello_ollama.lower(), 5.6)
    return totale


def modello_dopo_il_controllo(modello: str) -> str:
    """«qwen3:4b» all'avvio diventa da solo la versione instruct (vb/modello_senza_ragionamento): l'avviso sulla
    memoria si calcola su quella. Prova 1.12.3: l'avviso parlava del modello vecchio e 10 s dopo il programma lo
    cambiava da solo, mandando l'utente in Impostazioni per niente."""
    nome = modello.strip().lower()
    if nome in ("qwen3:4b", "qwen3:4b-q4_k_m") or nome.startswith("qwen3:4b-thinking"):
        return MODELLO_4B
    return modello


def avviso_memoria_video(imp, pc: ProfiloPC) -> str:
    """Una frase se i modelli scelti non stanno nella scheda video di QUESTO PC (per esempio impostazioni copiate da
    un PC con una scheda più grande): la traduzione finirebbe in parte sul processore e diventerebbe lenta."""
    if not pc.gpu or pc.vram_gb <= 0:
        return ""
    locale = getattr(imp, "motore_traduzione", "ollama") == "ollama"
    modello_ollama = modello_dopo_il_controllo(imp.modello_ollama)
    compresso = precisione_whisper(getattr(imp, "whisper_precisione", "auto"), pc) == "int8_float16"
    serve = memoria_video_necessaria(imp.modello_whisper, imp.whisper_su_gpu, modello_ollama, locale, compresso)
    consiglio = scegli_motori(pc)
    serve_consiglio = memoria_video_necessaria(consiglio.modello_whisper, consiglio.whisper_su_gpu,
                                               consiglio.modello_ollama, locale, compresso)
    if (consiglio.whisper_alternativo and imp.whisper_su_gpu and imp.modello_whisper == consiglio.whisper_alternativo
            and (not locale or modello_ollama.lower() == consiglio.modello_ollama.lower())):
        return ""   # scelta ammessa per questa scheda (Impostazioni, Motori): misurata, ci sta
    if serve <= serve_consiglio:
        # Quello che si consiglierebbe non occupa meno: l'avviso direbbe «troppo grande, prendi più grande».
        return ""
    if serve + MARGINE_VIDEO_GB <= pc.vram_gb or (
            (imp.modello_whisper, imp.whisper_su_gpu) == (consiglio.modello_whisper, consiglio.whisper_su_gpu)
            and (not locale or modello_ollama.lower() == consiglio.modello_ollama.lower())):
        # Quello che la configurazione sceglie per questa scheda è già il meglio che ci sta: nessun avviso.
        return ""
    gb = lambda v: f"{v:.1f}".rstrip("0").rstrip(".").replace(".", ",")  # noqa: E731 - 7,4 / 6
    modelli = f"Whisper {imp.modello_whisper}" + (f", {modello_ollama}" if locale else "")
    return (_t('I modelli scelti ({modelli}) chiedono circa {gb} GB di memoria video, ma la {gpu} ne ha {gb2}: le frasi arriveranno più lente. Per questo PC conviene Whisper {modello_whisper} e {modello_ollama} (Impostazioni).', modelli=modelli, gb=gb(serve), gpu=pc.gpu, gb2=gb(pc.vram_gb), modello_whisper=consiglio.modello_whisper, modello_ollama=consiglio.modello_ollama))


def scegli_motori(pc: ProfiloPC) -> SceltaMotori:
    """Whisper e Ollama condividono la scheda video: large-v3-turbo occupa ~2 GB, qwen3:8b ~6 GB, qwen3:4b ~3,5 GB.
    Sotto 4 GB di memoria video la GPU non basta per tutti e due e si resta su CPU."""
    if pc.gpu and pc.vram_gb >= 10:
        return SceltaMotori("large-v3-turbo", True, "qwen3:8b",
                            _t('{gpu} con {vram_gb:g} GB: riconoscimento preciso e traduzione col modello 8B, tutto sulla scheda video (circa 7,5 GB occupati).', gpu=pc.gpu, vram_gb=pc.vram_gb))
    if pc.gpu and pc.vram_gb >= 6:
        return SceltaMotori("large-v3-turbo", True, MODELLO_4B,
                            _t("{gpu} con {vram_gb:g} GB: riconoscimento preciso sulla scheda video e modello di traduzione 4B, che ci sta accanto (circa 5 GB occupati). Il modello 8B traduce un po' meglio ma qui non ci starebbe insieme a Whisper.", gpu=pc.gpu, vram_gb=pc.vram_gb))
    if pc.gpu and pc.vram_gb >= 3.9:
        # 4 GB (portatili con GTX 1650, RTX 3050 4 GB). Prova finale 1.12.1 sul portatile (GTX 1650 Ti): il modello
        # 4B resta comunque per un terzo sul processore (ollama ps: 34 % CPU, 66 % GPU) anche con Whisper sul
        # processore. Whisper small sulla scheda non cambia quella divisione e porta la voce da 4,0 a 2,5 s
        # (mediana su 20 frasi). Quindi tutti e due sulla scheda.
        # 1.12.4 e 1.12.5: large-v3-turbo compresso. Banco 1.12.5 sul portatile: riconoscimento sbagliato 15 % contro
        # 28 % di small, ma sottotitoli dell'altra parte 4,3-5,1 s invece di 2,7-3,0. Scelta del 12/12: di serie
        # small, turbo resta una scelta in Impostazioni, e l'utente lo sa con un avviso chiaro.
        return SceltaMotori("small", True, MODELLO_4B,
                            _t('{gpu} con {vram_gb:g} GB: Whisper small e il modello di traduzione 4B sulla scheda video.', gpu=pc.gpu, vram_gb=pc.vram_gb),
                            _t("Attenzione: con 4 GB di memoria video il riconoscimento della voce è quello leggero (Whisper small) e sbaglia più parole: circa 28 su 100, contro 15 su 100 del modello più grande. Se ti serve più precisione hai due strade.\n1) In Impostazioni, Motori, scegli Whisper large-v3-turbo: sbaglia meno, ma i sottotitoli arrivano circa 2 secondi più tardi.\n2) In Impostazioni, Motori, Traduzione, scegli la traduzione cloud (Claude, OpenAI, DeepL o Google): traduce meglio e lascia tutta la scheda video al riconoscimento, ma il testo delle frasi esce dal PC e va al servizio cloud. La tua voce resta sul PC."),
                            whisper_alternativo="large-v3-turbo")
    if pc.gpu and pc.vram_gb >= 2.5:
        return SceltaMotori("small", False, "qwen3:1.7b",
                            _t('{gpu} con {vram_gb:g} GB: modello piccolo 1.7B sulla scheda video, Whisper small sul processore.', gpu=pc.gpu, vram_gb=pc.vram_gb),
                            _t("Con questo PC la traduzione locale è lenta e meno precisa: per chiamate personali puoi "
                            "valutare una traduzione cloud (Claude, OpenAI, DeepL o Google) nelle impostazioni."))
    if pc.ram_gb >= 16:
        return SceltaMotori("small", False, MODELLO_4B,
                            _t("Nessuna scheda NVIDIA: Whisper small e modello 4B sul processore."),
                            _t("Senza scheda NVIDIA la traduzione arriva più lenta (2-4 s a frase)."))
    return SceltaMotori("small", False, "qwen3:1.7b",
                        _t('Nessuna scheda NVIDIA e {ram_gb:g} GB di memoria: modello piccolo 1.7B sul processore.', ram_gb=pc.ram_gb),
                        _t("Con questo PC la traduzione locale è lenta e meno precisa: per chiamate personali puoi "
                        "valutare una traduzione cloud (Claude, OpenAI, DeepL o Google) nelle impostazioni."))


# ---------------------------------------------------------------------------------------------- dispositivi

_CUFFIE = re.compile(r"jabra|headset|headphone|cuffi|auricolar|earbud|airpods|buds|plantronics|poly\b|sennheiser|epos|"
                     r"logitech|corsair|hyperx|steelseries|razer|evolve|link \d|bose|sony wh|wh-1000|bluetooth",
                     re.IGNORECASE)
_SCARTA = re.compile(r"stereo mix|missaggio stereo|what u hear|wave out|loopback", re.IGNORECASE)
_SCHERMO = re.compile(r"hdmi|displayport|nvidia high definition|amd high definition|intel\(r\) display|"
                      r"\bmonitor\b|\btv\b|lg |samsung|dell [a-z]?\d", re.IGNORECASE)
_HANDS_FREE = re.compile(r"hands-free|vivavoce|ag audio", re.IGNORECASE)
_ALTOPARLANTI_PC = re.compile(r"speaker|altoparlant|realtek|high definition audio", re.IGNORECASE)


_PROFILO = re.compile(r"\b(hands-free|stereo|ag audio|vivavoce)\b", re.IGNORECASE)


def _dispositivo(nome: str) -> str:
    """Il dispositivo fisico, cioè il nome tra parentesi: "Microfono (Jabra Link 370)" -> "jabra link 370",
    "Altoparlanti (Realtek(R) Audio)" -> "realtek(r) audio". Il profilo Bluetooth (Hands-Free, Stereo) non conta."""
    nome = nome.strip()
    inizio = nome.find("(")
    interno = nome[inizio + 1:-1] if inizio >= 0 and nome.endswith(")") else nome
    return " ".join(_PROFILO.sub(" ", interno).lower().split())


def _punteggio(nome: str) -> int:
    punti = 0
    if _CUFFIE.search(nome):
        punti += 10
    if _HANDS_FREE.search(nome):
        punti -= 6  # profilo Bluetooth "vivavoce": audio da telefono a 8-16 kHz, Whisper capisce peggio
    if _SCHERMO.search(nome):
        punti -= 8
    return punti


def _reali(nomi: list[str]) -> list[str]:
    return [n for n in nomi if n and not cavo_virtuale(n) and not _SCARTA.search(n)]


@dataclass
class PropostaDispositivi:
    microfono: str = ""           # microfono vero
    cuffie: str = ""              # cuffie vere (dove senti la traduzione nell'interprete)
    microfono_virtuale: str = ""  # primo cavo, capo di uscita: Call Bridge ci parla dentro, la call lo usa come microfono
    microfono_call: str = ""      # primo cavo, capo di registrazione: da scegliere in Zoom/Teams come microfono
    cattura_loro: str = ""        # secondo cavo, capo di registrazione: da qui arriva la call (interprete)
    altoparlante_call: str = ""   # secondo cavo, capo di uscita: da scegliere in Zoom/Teams come altoparlante
    manca_primo_cavo: bool = True
    manca_secondo_cavo: bool = True
    avvisi: list[str] = field(default_factory=list)


def _capo(nomi: list[str], cavo: str) -> str:
    return next((n for n in nomi if cavo_virtuale(n) == cavo), "")


def _trova_cavo(ingressi: list[str], uscite: list[str], preferenze: tuple[str, ...], escluso: str = "") -> tuple[str, str]:
    """(capo di uscita, capo di registrazione) del primo cavo che corrisponde a una preferenza e ha entrambi i capi."""
    cavi = []
    for u in uscite:
        cavo = cavo_virtuale(u)
        if cavo and cavo != escluso and cavo not in cavi:
            cavi.append(cavo)
    for preferenza in preferenze:
        for cavo in cavi:
            if re.search(preferenza, cavo):
                registrazione = _capo(ingressi, cavo)
                if registrazione:
                    return _capo(uscite, cavo), registrazione
    return "", ""


def proponi_dispositivi(ingressi: list[str], uscite: list[str], attuali=None) -> PropostaDispositivi:
    """Sceglie i dispositivi da proporre. `attuali` (Impostazioni) vince se il dispositivo salvato esiste ancora."""
    p = PropostaDispositivi()
    microfoni, altoparlanti = _reali(ingressi), _reali(uscite)

    # Primo cavo: VB-Cable classico ("CABLE Input" / "CABLE Output"), altrimenti CABLE-A, poi Voicemeeter.
    p.microfono_virtuale, p.microfono_call = _trova_cavo(
        ingressi, uscite, (r"^vb-audio virtual cable$", r"^vb-audio virtual", r"^cable vb-audio", r"vb-audio cable a$",
                           r"^cable-a ", r"voicemeeter vaio$", r"voicemeeter"))
    p.manca_primo_cavo = not p.microfono_virtuale
    primo = cavo_virtuale(p.microfono_virtuale)
    # Secondo cavo (interprete): Hi-Fi Cable gratuito, poi CABLE-B/CABLE-A, poi l'AUX di Voicemeeter.
    p.altoparlante_call, p.cattura_loro = _trova_cavo(
        ingressi, uscite, (r"hi-fi cable", r"vb-audio cable b$", r"^cable-b ", r"vb-audio cable a$", r"^cable-a ",
                           r"voicemeeter aux", r"voicemeeter"), escluso=primo)
    p.manca_secondo_cavo = not p.cattura_loro

    # Microfono e cuffie: meglio due capi dello stesso dispositivo (le cuffie col loro microfono).
    def migliore(nomi: list[str], compagno: list[str]) -> str:
        if not nomi:
            return ""
        fisici_compagni = {_dispositivo(n) for n in compagno}
        return max(nomi, key=lambda n: (_punteggio(n) + (3 if _dispositivo(n) in fisici_compagni else 0),
                                        -nomi.index(n)))

    p.microfono = migliore(microfoni, altoparlanti)
    stesso = [u for u in altoparlanti if _dispositivo(u) == _dispositivo(p.microfono)] if p.microfono else []
    p.cuffie = migliore(stesso, []) if stesso and _punteggio(stesso[0]) > 0 else migliore(altoparlanti, microfoni)

    if attuali is not None:
        if attuali.microfono in ingressi:
            p.microfono = attuali.microfono
        if attuali.uscita_cuffie in uscite:
            p.cuffie = attuali.uscita_cuffie

    cuffie_trovate = sorted({_dispositivo(n) for n in microfoni + altoparlanti if _CUFFIE.search(n)})
    if len(cuffie_trovate) > 1:
        p.avvisi.append(_t("Windows vede più cuffie ({cuffie}): tienine collegata una sola, o controlla che microfono e "
                           "cuffie scelti qui siano dello stesso dispositivo.", cuffie=", ".join(cuffie_trovate)))
    if p.microfono and not _CUFFIE.search(p.microfono):
        p.avvisi.append(_t("Non ho trovato un microfono da cuffia: con il microfono del PC e gli altoparlanti la call "
                        "rientra nel microfono. Con delle cuffie va molto meglio."))
    if p.cuffie and _ALTOPARLANTI_PC.search(p.cuffie) and not _CUFFIE.search(p.cuffie):
        p.avvisi.append(_t('«{cuffie}» sembrano altoparlanti: nella modalità interprete usa delle cuffie, altrimenti il microfono riprende la voce italiana.', cuffie=p.cuffie))
    if p.microfono and _HANDS_FREE.search(p.microfono):
        p.avvisi.append(_t("Il microfono è il profilo «vivavoce» Bluetooth: l'audio è da telefono e il riconoscimento "
                        "sbaglia di più. Meglio cuffie USB o col loro dongle."))
    return p


def impostazioni_proposte(imp, proposta: PropostaDispositivi, motori: SceltaMotori | None = None):
    """Le impostazioni con i valori proposti; i campi senza proposta restano come sono."""
    from dataclasses import replace

    nuovi = {}
    if proposta.microfono:
        nuovi["microfono"] = proposta.microfono
    if proposta.microfono_virtuale:
        nuovi["microfono_virtuale"] = proposta.microfono_virtuale
    if proposta.cuffie:
        nuovi["uscita_cuffie"] = proposta.cuffie
        nuovi["uscita_chiamata"] = proposta.cuffie
    if proposta.cattura_loro:
        nuovi["cattura_loro"] = proposta.cattura_loro
    if motori:
        nuovi.update(modello_whisper=motori.modello_whisper, whisper_su_gpu=motori.whisper_su_gpu,
                     modello_ollama=motori.modello_ollama)
    return replace(imp, **nuovi)


def istruzioni_videochiamata(p: PropostaDispositivi, interprete: bool) -> dict[str, list[str]]:
    """Cosa impostare nelle app di videochiamata, con i nomi dei dispositivi di questo PC."""
    microfono = p.microfono_call or "CABLE Output (VB-Audio Virtual Cable)"
    # Prima di installare Hi-Fi Cable il nome non si sa: dipende dal driver e dalla lingua di Windows
    # («Hi-Fi Cable Input» o «Altoparlanti»), la parte fissa è il driver tra parentesi.
    altoparlante = (p.altoparlante_call or "… (VB-Audio Hi-Fi Cable)") if interprete else (
        p.cuffie or _t("le tue cuffie"))
    nota_microfono = (_t(" Compare nell'app solo dopo aver installato VB-Cable al passo 2.") if not p.microfono_call
                      else "")
    comune = [_t('Microfono: «{microfono}» (è la tua voce tradotta da Call Bridge).{nota_microfono}', microfono=microfono, nota_microfono=nota_microfono),
              _t("Altoparlante: «{altoparlante}» (così la call arriva a Call Bridge, che te la fa sentire nella tua "
                 "lingua in cuffia).", altoparlante=altoparlante) if interprete else
              _t("Altoparlante: «{altoparlante}».", altoparlante=altoparlante)]
    filtri = _t("Disattiva la soppressione del rumore dell'app (o mettila su Bassa): taglia la voce sintetica.")
    return {
        "Zoom": [_t("Impostazioni › Audio."), *comune, filtri,
                 _t("Togli «Regola automaticamente il volume del microfono».")],
        "Teams": [_t("Impostazioni › Dispositivi."), *comune, _t("Soppressione del rumore: Disattivata o Bassa.")],
        "Google Meet": [_t("Durante la call: ⋮ › Impostazioni › Audio."), *comune],
    }


# ---------------------------------------------------------------------------------------------- Ollama

def trova_ollama() -> str:
    """Percorso di ollama.exe ("" se non è installato)."""
    trovato = shutil.which("ollama")
    if trovato:
        return trovato
    locale = os.environ.get("LOCALAPPDATA", "")
    candidato = os.path.join(locale, "Programs", "Ollama", "ollama.exe") if locale else ""
    return candidato if candidato and os.path.isfile(candidato) else ""


def stato_ollama(indirizzo: str, modello: str, timeout: float = 3.0) -> tuple[str, list[str]]:
    """("assente" | "spento" | "senza_modello" | "pronto", modelli installati)."""
    from .traduzione_motori import elenca_modelli_ollama, stesso_modello

    try:
        modelli = elenca_modelli_ollama(indirizzo, timeout)
    except (OSError, ValueError):
        return ("spento" if trova_ollama() else "assente"), []
    if any(stesso_modello(modello, m) for m in modelli):
        return "pronto", modelli
    return "senza_modello", modelli


def avvia_ollama() -> bool:
    """Avvia il motore di Ollama nascosto («ollama serve»). Non l'app «ollama app.exe»: le versioni recenti
    aprono una finestra di chat che l'utente non deve vedere durante la configurazione (prova in Sandbox)."""
    eseguibile = trova_ollama()
    if not eseguibile:
        return False
    comando = [eseguibile, "serve"]
    # CREATE_NO_WINDOW da solo: Ollama riceve una console SENZA finestra. Con DETACHED_PROCESS (prima) non aveva
    # console, Windows ne apriva una nuova al primo bisogno e con Windows Terminal come terminale predefinito
    # compariva una finestra visibile; chiudendola si fermava Ollama (prova sul PC, 1.11.0).
    # CREATE_NEW_PROCESS_GROUP: chiudere la configurazione non ferma Ollama.
    flag = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    avvio = None
    if hasattr(subprocess, "STARTUPINFO"):
        avvio = subprocess.STARTUPINFO()
        avvio.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        avvio.wShowWindow = 0   # SW_HIDE
    try:
        subprocess.Popen(comando, creationflags=flag, startupinfo=avvio, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    except OSError:
        return False
    return True


def _gb(byte: int) -> str:
    return f"{byte / 1e9:.1f}".replace(".", ",")


def testo_scaricamento(stato: str, fatto=None, totale=None) -> str:
    """Lo stato di /api/pull in italiano semplice ("pulling 3d0b790534fe" non dice niente a nessuno)."""
    if stato.startswith("pulling manifest"):
        return _t("Preparo lo scaricamento del modello…")
    if stato.startswith("pulling"):
        if isinstance(fatto, int) and isinstance(totale, int) and totale > 0:
            if totale < 50_000_000:
                return _t("Scarico i file del modello…")
            return _t('Scarico il modello: {gb} di {gb2} GB', gb=_gb(fatto), gb2=_gb(totale))
        return _t("Scarico il modello…")
    if stato.startswith("verifying"):
        return _t("Verifico l'impronta SHA-256 di quello che ho scaricato…")
    if stato.startswith("writing") or stato.startswith("removing"):
        return _t("Salvo il modello…")
    if stato == "success":
        return _t("Modello scaricato.")
    return stato[:120]


def scarica_modello_ollama(indirizzo: str, modello: str, avanzamento=None, timeout: float = 30.0) -> None:
    """Scarica il modello con POST /api/pull (Ollama lo prende dal suo registro e ne verifica i digest).
    `avanzamento(testo, frazione 0-1 o None)` riceve lo stato. Solleva RuntimeError se Ollama segnala un errore."""
    import json
    import urllib.request

    from .traduzione_motori import _SenzaRinvii

    indirizzo = indirizzo.strip().rstrip("/")
    if "//" not in indirizzo:
        indirizzo = "http://" + indirizzo
    apri = urllib.request.build_opener(urllib.request.ProxyHandler({}), _SenzaRinvii).open
    richiesta = urllib.request.Request(f"{indirizzo}/api/pull", data=json.dumps({"model": modello}).encode(),
                                       headers={"Content-Type": "application/json"})
    ultimo = {}
    with apri(richiesta, timeout=timeout) as r:
        for riga in r:
            if not riga.strip():
                continue
            ultimo = json.loads(riga)
            if not isinstance(ultimo, dict):
                continue
            if ultimo.get("error"):
                raise RuntimeError(str(ultimo["error"])[:300])
            totale, fatto = ultimo.get("total"), ultimo.get("completed")
            frazione = fatto / totale if isinstance(totale, int) and isinstance(fatto, int) and totale > 0 else None
            if avanzamento:
                avanzamento(testo_scaricamento(str(ultimo.get("status", "")), fatto, totale), frazione)
    if ultimo.get("status") != "success":
        raise RuntimeError(_t("Ollama ha chiuso lo scaricamento senza confermarlo"))
    # Appena scaricato, un modello che Call Bridge conosce deve essere identico a quello ufficiale
    # (vb/verifica_ollama): impronta del manifest, stampo, niente SYSTEM, parametri.
    from .verifica_ollama import controlla, riferimento, testo_modello_bloccato
    if riferimento(modello) is not None:
        esito = controlla(indirizzo, modello)
        if not esito.utilizzabile:
            raise RuntimeError(testo_modello_bloccato(modello, esito))
