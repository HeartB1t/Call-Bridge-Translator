#!/usr/bin/env bash
# Compila CallBridgeTranslator-Setup-<versione>.exe anche senza Windows (serve NSIS 3: apt install nsis).
#   installer/compila_setup.sh 1.7 <cartella_di_uscita>
set -euo pipefail
VERSIONE="${1:-1.7}"
USCITA="$(realpath -m "${2:-setup}")"
QUI="$(cd "$(dirname "$0")" && pwd)"
LAVORO="$(mktemp -d)"
trap 'rm -rf "$LAVORO"' EXIT
python3 "$QUI/crea_pacchetto.py" "$LAVORO/pacchetto" "$VERSIONE"
mkdir -p "$USCITA"
python3 "$QUI/lingue_setup.py" > "$LAVORO/lingue_setup.nsh"
# Windows vuole la versione del file in 4 numeri: 1.7 -> 1.7.0.0, 1.7.1 -> 1.7.1.0
QUATTRO="$(echo "$VERSIONE.0.0.0" | cut -d. -f1-4)"
makensis -V2 -DVERSIONE="$VERSIONE" -DVERSIONE_FILE="$QUATTRO" -DSORGENTE="$LAVORO/pacchetto" -DUSCITA="$USCITA/CallBridgeTranslator-Setup-$VERSIONE.exe" -DLINGUE="$LAVORO/lingue_setup.nsh" "$QUI/VoiceBridge.nsi"
cd "$USCITA" && sha256sum "CallBridgeTranslator-Setup-$VERSIONE.exe" | tee "CallBridgeTranslator-Setup-$VERSIONE.exe.sha256"
