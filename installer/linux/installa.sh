#!/usr/bin/env bash
# Call Bridge Translator per Linux: installazione per il solo utente, senza password di amministratore.
#
#   ./installer/linux/installa.sh             installa o aggiorna
#   ./installer/linux/installa.sh --rimuovi   toglie il programma (impostazioni, chiavi e modelli restano)
#
# Cosa fa:
#   1. controlla Python 3.12+, il modulo venv e pactl (PipeWire o PulseAudio);
#   2. copia il programma in ~/.local/share/CallBridgeTranslator/programma;
#   3. crea un Python privato in ~/.local/share/CallBridgeTranslator/python e ci installa le dipendenze con le loro
#      impronte (requirements-linux.lock: se un pacchetto scaricato non è identico a quello atteso, pip si ferma);
#   4. con una scheda NVIDIA, anche le librerie CUDA per Whisper (requirements-cuda-linux.lock, circa 1 GB);
#   5. mette Call Bridge Translator nel menu delle applicazioni (niente terminale aperto quando parte).
# Ollama (il traduttore locale) non lo installa: lo dice alla fine, con il comando ufficiale.
set -euo pipefail

NOME="Call Bridge Translator"
DATI="${XDG_DATA_HOME:-$HOME/.local/share}"
BASE="$DATI/CallBridgeTranslator"
PROGRAMMA="$BASE/programma"
PYTHON_PRIVATO="$BASE/python"
MENU="$DATI/applications/callbridge.desktop"
ICONA="$DATI/icons/hicolor/scalable/apps/callbridge.svg"
COMANDO="$HOME/.local/bin/callbridge"
SORGENTE="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

scrivi() { printf '\033[1m%s\033[0m\n' "$*"; }
errore() { printf '\033[31m%s\033[0m\n' "$*" >&2; exit 1; }

if [[ "${1:-}" == "--rimuovi" ]]; then
  pkill -f "$PROGRAMMA/voice_bridge.py" 2>/dev/null || true
  rm -rf "$PROGRAMMA" "$PYTHON_PRIVATO" "$MENU" "$ICONA" "$COMANDO"
  scrivi "$NOME tolto. Impostazioni (~/.config/CallBridgeTranslator), modelli e chiavi nel portachiavi restano:"
  scrivi "cancellali a mano solo se non lo usi più."
  exit 0
fi

[[ "$(uname -s)" == "Linux" ]] || errore "Questo installatore è per Linux."
[[ "$(uname -m)" == "x86_64" ]] || errore "Per ora solo PC a 64 bit (x86_64)."

# 1. Requisiti --------------------------------------------------------------------------------------------
PY=""
for candidato in python3.14 python3.13 python3.12 python3; do
  if command -v "$candidato" >/dev/null && "$candidato" -c 'import sys; sys.exit(sys.version_info < (3, 12))' 2>/dev/null; then
    PY="$(command -v "$candidato")"; break
  fi
done
[[ -n "$PY" ]] || errore "Serve Python 3.12 o più recente (Ubuntu 24.04, Fedora 40, Debian 13 e successivi lo hanno)."
"$PY" -c 'import venv, ensurepip' 2>/dev/null || errore "Manca il modulo venv di Python. Su Ubuntu/Debian: sudo apt install python3-venv"
command -v pactl >/dev/null || errore "Manca pactl (serve per i microfoni virtuali). Su Ubuntu/Debian: sudo apt install pipewire-pulse   (o pulseaudio-utils)"
# Qt (la grafica della barra) sotto Xorg vuole libxcb-cursor: molte distribuzioni non la installano di serie.
if ! ldconfig -p 2>/dev/null | grep -q 'libxcb-cursor\.so\.0'; then
  errore "Manca libxcb-cursor (serve alla barra). Ubuntu/Debian: sudo apt install libxcb-cursor0   Fedora: sudo dnf install xcb-util-cursor"
fi
scrivi "Python: $("$PY" --version)   audio: $(pactl info 2>/dev/null | sed -n 's/^Server Name: //p')"

# 2. Programma --------------------------------------------------------------------------------------------
pkill -f "$PROGRAMMA/voice_bridge.py" 2>/dev/null || true   # una barra aperta della versione vecchia
mkdir -p "$BASE"
rm -rf "$PROGRAMMA.nuovo"
mkdir -p "$PROGRAMMA.nuovo"
# Solo quello che serve all'app: niente prove, documenti di sviluppo, installatore di Windows.
for voce in voice_bridge.py configura_voicebridge.py vb data PRIVACY.txt; do
  cp -r "$SORGENTE/$voce" "$PROGRAMMA.nuovo/"
done
cp "$SORGENTE/installer/linux/requirements-linux.lock" "$SORGENTE/installer/linux/requirements-cuda-linux.lock" \
   "$PROGRAMMA.nuovo/"
find "$PROGRAMMA.nuovo" -name __pycache__ -type d -prune -exec rm -rf {} +
rm -rf "$PROGRAMMA"
mv "$PROGRAMMA.nuovo" "$PROGRAMMA"

# 3. Python privato e dipendenze ---------------------------------------------------------------------------
if [[ ! -x "$PYTHON_PRIVATO/bin/python" ]]; then
  scrivi "Creo il Python privato di $NOME…"
  "$PY" -m venv "$PYTHON_PRIVATO"
fi
scrivi "Installo le dipendenze (la prima volta qualche minuto)…"
"$PYTHON_PRIVATO/bin/python" -m pip install --quiet --disable-pip-version-check --require-hashes --no-deps \
  -r "$PROGRAMMA/requirements-linux.lock"

# 4. Scheda NVIDIA: librerie CUDA per Whisper --------------------------------------------------------------
if command -v nvidia-smi >/dev/null && nvidia-smi -L >/dev/null 2>&1; then
  scrivi "Scheda NVIDIA trovata: $(nvidia-smi -L | head -1). Installo le librerie CUDA (circa 1 GB)…"
  "$PYTHON_PRIVATO/bin/python" -m pip install --quiet --disable-pip-version-check --require-hashes --no-deps \
    -r "$PROGRAMMA/requirements-cuda-linux.lock"
else
  scrivi "Nessuna scheda NVIDIA con driver attivo: Whisper userà il processore (più lento)."
fi

# 5. Menu delle applicazioni -------------------------------------------------------------------------------
mkdir -p "$(dirname "$MENU")" "$(dirname "$ICONA")" "$(dirname "$COMANDO")"
cp "$SORGENTE/graphics/icona.svg" "$ICONA"
cat > "$COMANDO" <<FINE
#!/bin/sh
# Avvia $NOME (creato da installa.sh). Il registro è in ~/.config/CallBridgeTranslator.
exec "$PYTHON_PRIVATO/bin/python" "$PROGRAMMA/voice_bridge.py" "\$@"
FINE
chmod +x "$COMANDO"
cat > "$MENU" <<FINE
[Desktop Entry]
Type=Application
Name=$NOME
Comment=Real-time voice translation for calls
Comment[it]=Traduzione vocale in tempo reale per le call
Exec=$COMANDO
Icon=callbridge
Terminal=false
Categories=AudioVideo;Audio;Network;
StartupWMClass=Call Bridge Translator
FINE
command -v update-desktop-database >/dev/null && update-desktop-database "$(dirname "$MENU")" 2>/dev/null || true

# Cavi virtuali subito, così compaiono in Zoom anche prima di aprire Call Bridge Translator la prima volta.
(cd "$PROGRAMMA" && "$PYTHON_PRIVATO/bin/python" -m vb.cavi_linux crea >/dev/null 2>&1) || true

scrivi ""
scrivi "$NOME è installato: lo trovi nel menu delle applicazioni."
scrivi "In Zoom/Teams/Meet scegli come microfono «Call Bridge Microphone»."
scrivi "Per l'interprete (la call tradotta in cuffia) scegli come altoparlante «Call Bridge Speaker»."
if ! command -v ollama >/dev/null; then
  scrivi ""
  scrivi "Manca Ollama, il traduttore locale. Il comando ufficiale (https://ollama.com/download/linux) è:"
  scrivi "  curl -fsSL https://ollama.com/install.sh | sh"
fi
if [[ "${XDG_SESSION_TYPE:-}" == "wayland" ]]; then
  scrivi ""
  scrivi "Nota: sei in una sessione Wayland. Il tasto per parlare non arriva a Call Bridge Translator mentre usi Zoom:"
  scrivi "per ora entra con la sessione «Xorg» (alla schermata di accesso) oppure usa la voce diretta."
fi
