#!/usr/bin/env bash
# Compila VoiceBridge-Setup-<versione>.exe anche senza Windows (serve NSIS 3: apt install nsis).
#   installatore/compila_setup.sh 1.7 <cartella_di_uscita>
set -euo pipefail
VERSIONE="${1:-1.7}"
USCITA="$(realpath -m "${2:-setup}")"
QUI="$(cd "$(dirname "$0")" && pwd)"
LAVORO="$(mktemp -d)"
trap 'rm -rf "$LAVORO"' EXIT
python3 "$QUI/crea_pacchetto.py" "$LAVORO/pacchetto"
mkdir -p "$USCITA"
makensis -V2 -DVERSIONE="$VERSIONE" -DSORGENTE="$LAVORO/pacchetto" -DUSCITA="$USCITA/VoiceBridge-Setup-$VERSIONE.exe" "$QUI/VoiceBridge.nsi"
cd "$USCITA" && sha256sum "VoiceBridge-Setup-$VERSIONE.exe" | tee "VoiceBridge-Setup-$VERSIONE.exe.sha256"
