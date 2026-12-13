"""Prova di Call Bridge su un PC Linux vero, da riga di comando (anche da Claude Code sul PC).

    ~/.local/share/CallBridge/python/bin/python sviluppo/prova_linux.py            # tutte le prove
    ~/.local/share/CallBridge/python/bin/python sviluppo/prova_linux.py --json r.json

Va lanciato dalla cartella del repository (o dalla copia installata in ~/.local/share/CallBridge/programma)
con il Python privato creato da installatore/linux/installa.sh. Non serve parlare: le prove sono automatiche e
dicono OK / NO / SALTATA per ciascun punto. Quelle che vogliono cuffie e una call vera sono in docs/LINUX.md.

Cosa controlla:
  1. ambiente: distribuzione, Python, sessione grafica (X11 o Wayland), server audio, scheda NVIDIA
  2. cavi virtuali: creati con i nomi giusti, uscita predefinita non rubata
  3. audio nei cavi: un tono suonato in un capo arriva all'altro, e i due cavi non si parlano
  4. la classe audio di Call Bridge con il microfono vero: apre, riceve, chiude pulita (3 volte)
  5. Whisper su GPU: librerie CUDA trovate e scheda vista
  6. Ollama: risponde su 127.0.0.1:11434 e quali modelli ha
  7. tasto per parlare: Ctrl+Spazio simulato con xdotool (solo sotto X11, se xdotool c'è)
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
if not (RADICE / "vb").is_dir():   # lanciato dalla copia installata, dove sviluppo/ non c'è
    RADICE = Path.cwd()
sys.path.insert(0, str(RADICE))
if len(sys.argv) < 2:
    sys.argv.append("--")   # soundcard usa sys.argv[1] come nome del client audio

ESITI: list[dict] = []


def esito(punto: str, stato: str, dettaglio: str = "") -> None:
    ESITI.append({"punto": punto, "esito": stato, "dettaglio": dettaglio})
    print(f"[{stato:8}] {punto}: {dettaglio}", flush=True)


def comando(*argomenti: str) -> str:
    try:
        return subprocess.run(argomenti, capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def ambiente() -> None:
    distro = ""
    if Path("/etc/os-release").exists():
        valori = dict(r.split("=", 1) for r in Path("/etc/os-release").read_text().splitlines() if "=" in r)
        distro = valori.get("PRETTY_NAME", "").strip('"')
    from vb import cavi_linux
    sessione = "wayland" if cavi_linux.wayland() else (os.environ.get("XDG_SESSION_TYPE") or "x11?")
    server = next((r.split(":", 1)[1].strip() for r in comando("pactl", "info").splitlines()
                   if r.startswith("Server Name")), "nessuno")
    gpu = comando("nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader") or "nessuna"
    esito("ambiente", "INFO", f"{distro} | Python {platform.python_version()} | sessione {sessione} | "
          f"desktop {os.environ.get('XDG_CURRENT_DESKTOP', '?')} | audio {server} | NVIDIA {gpu}")
    if sessione == "wayland":
        esito("sessione grafica", "AVVISO", "Wayland: il tasto per parlare non arriva mentre sei in Zoom (serve Xorg)")


def cavi() -> bool:
    from vb import cavi_linux as cl
    if not cl.disponibile():
        esito("cavi virtuali", "NO", "pactl non trovato: installa pipewire-pulse")
        return False
    prima = comando("pactl", "get-default-sink"), comando("pactl", "get-default-source")
    try:
        e = cl.assicura_cavi(interprete=True)
    except Exception as errore:  # noqa: BLE001
        esito("cavi virtuali", "NO", str(errore))
        return False
    dopo = comando("pactl", "get-default-sink"), comando("pactl", "get-default-source")
    tutti = all(cl.stato().values())
    esito("cavi virtuali", "OK" if tutti else "NO",
          f"creati {e.creati or 'nessuno'}, già presenti {len(e.gia_presenti)}")
    esito("uscita predefinita", "OK" if prima == dopo else "NO", f"prima {prima}, dopo {dopo}")
    import soundcard as sc
    uscite = [s.name for s in sc.all_speakers()]
    microfoni = [m.name for m in sc.all_microphones()]
    nomi = all(n in uscite for n in (cl.NOME_VOCE, cl.NOME_ALTOPARLANTE)) and \
        all(n in microfoni for n in (cl.NOME_MICROFONO, cl.NOME_ASCOLTO))
    esito("nomi visti dalle app", "OK" if nomi else "NO", f"uscite {uscite} | microfoni {microfoni}")
    return tutti and nomi


def _tono(uscita: str, ingresso: str, frequenza: float) -> tuple[float, float]:
    import numpy as np
    import soundcard as sc
    sp = next(s for s in sc.all_speakers() if s.name == uscita)
    mic = next(m for m in sc.all_microphones() if m.name == ingresso)
    tono = (0.5 * np.sin(2 * np.pi * frequenza * np.arange(48000) / 48000)).astype(np.float32)
    preso: dict = {}

    def registra():
        with mic.recorder(samplerate=48000) as r:
            preso["dati"] = r.record(numframes=48000)
    t = threading.Thread(target=registra)
    t.start()
    time.sleep(0.2)
    with sp.player(samplerate=48000) as p:
        p.play(tono)
    t.join()
    d = preso["dati"].mean(axis=1)
    picco = float(np.abs(d).max())
    f = float(np.fft.rfftfreq(len(d), 1 / 48000)[np.abs(np.fft.rfft(d)).argmax()])
    return picco, f


def audio_nei_cavi() -> None:
    from vb import cavi_linux as cl
    for uscita, ingresso, freq in ((cl.NOME_VOCE, cl.NOME_MICROFONO, 440.0), (cl.NOME_ALTOPARLANTE, cl.NOME_ASCOLTO, 300.0)):
        try:
            picco, f = _tono(uscita, ingresso, freq)
            ok = picco > 0.2 and abs(f - freq) < 5
            esito(f"tono {uscita} -> {ingresso}", "OK" if ok else "NO", f"picco {picco:.2f}, {f:.0f} Hz")
        except Exception as errore:  # noqa: BLE001
            esito(f"tono {uscita} -> {ingresso}", "NO", repr(errore))
    try:
        picco, _ = _tono(cl.NOME_VOCE, cl.NOME_ASCOLTO, 440.0)
        esito("cavi isolati (niente eco)", "OK" if picco < 0.01 else "NO", f"picco sul cavo sbagliato {picco:.3f}")
    except Exception as errore:  # noqa: BLE001
        esito("cavi isolati (niente eco)", "NO", repr(errore))


def classe_audio() -> None:
    from vb import cavi_linux as cl
    from vb.cattura_audio_windows import AudioWindows
    for giro in range(1, 4):
        try:
            a = AudioWindows("", "", cl.NOME_VOCE, cl.NOME_ASCOLTO, "", 20)
            blocchi: list[int] = []
            a.avvia(lambda b: blocchi.append(len(b)), lambda b: blocchi.append(len(b)))
            time.sleep(1.5)
            a.ferma()
            vivi = [t.name for t in threading.enumerate() if t.name in ("microfono", "call-dal-cavo")]
            esito(f"audio dell'app, giro {giro}", "OK" if blocchi and not vivi else "NO",
                  f"microfono «{a.microfono.name}», cuffie «{a.cuffie.name}», {len(blocchi)} blocchi, thread rimasti {vivi}")
        except Exception as errore:  # noqa: BLE001
            esito(f"audio dell'app, giro {giro}", "NO", repr(errore))


def whisper_gpu() -> None:
    from vb.riconoscimento_whisper import _PRECARICATE, cuda_disponibile
    if not shutil.which("nvidia-smi"):
        esito("Whisper su GPU", "SALTATA", "nessuna scheda NVIDIA: Whisper userà il processore")
        return
    ok = cuda_disponibile()
    esito("Whisper su GPU", "OK" if ok else "NO", f"librerie CUDA di pip precaricate: {len(_PRECARICATE)}")


def ollama() -> None:
    import urllib.request
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=3) as r:
            modelli = [m["name"] for m in json.load(r).get("models", [])]
        esito("Ollama", "OK" if modelli else "AVVISO", f"modelli: {modelli or 'nessuno (ollama pull qwen3:8b)'}")
    except Exception as errore:  # noqa: BLE001
        esito("Ollama", "NO", f"non risponde ({type(errore).__name__}): installalo o avvialo")


def tasto() -> None:
    from vb import cavi_linux
    if cavi_linux.wayland() or not os.environ.get("DISPLAY"):
        esito("tasto per parlare", "SALTATA", "serve una sessione X11")
        return
    if not shutil.which("xdotool"):
        esito("tasto per parlare", "SALTATA", "manca xdotool (sudo apt install xdotool) per simulare il tasto")
        return
    from vb.tasto_windows_registerhotkey import crea_tasto
    eventi: list[bool] = []
    t = crea_tasto("Ctrl+Space", eventi.append)
    t.avvia()
    time.sleep(0.5)
    subprocess.run(["xdotool", "keydown", "ctrl", "keydown", "space"], check=False)
    time.sleep(0.3)
    subprocess.run(["xdotool", "keyup", "space", "keyup", "ctrl"], check=False)
    time.sleep(0.3)
    t.ferma()
    esito("tasto per parlare", "OK" if eventi == [True, False] else "NO", f"eventi {eventi}")


def main() -> int:
    ambiente()
    if cavi():
        audio_nei_cavi()
        classe_audio()
    whisper_gpu()
    ollama()
    tasto()
    falliti = [e for e in ESITI if e["esito"] == "NO"]
    print(f"\n{len(ESITI)} controlli, {len(falliti)} non riusciti")
    if "--json" in sys.argv:
        Path(sys.argv[sys.argv.index("--json") + 1]).write_text(json.dumps(ESITI, ensure_ascii=False, indent=1))
    return 1 if falliti else 0


if __name__ == "__main__":
    raise SystemExit(main())
