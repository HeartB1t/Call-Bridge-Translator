"""Scarica le voci neurali Piper (inglese e italiano) nella cartella dati di Call Bridge Translator e le imposta.

Uso:  python installer/scarica_voci_piper.py            (voci predefinite)
      python installer/scarica_voci_piper.py --elenco   (tutte le voci disponibili)
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from pathlib import Path

# Lo script sta in installer/: il pacchetto vb è nella cartella sopra.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from piper.download_voices import list_voices

from vb.scaricamento import VOCI_PREDEFINITE, scarica_voce_piper

from vb import impostazioni as imp_mod
from vb.integrita_modelli import MANIFEST, verifica_file_singoli



def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--en", default=VOCI_PREDEFINITE["en"])
    ap.add_argument("--it", default=VOCI_PREDEFINITE["it"])
    ap.add_argument("--elenco", action="store_true")
    args = ap.parse_args()
    if args.elenco:
        list_voices()
        return 0
    cartella = imp_mod.cartella_dati() / "voci"
    cartella.mkdir(exist_ok=True)
    percorsi = {}
    for lingua, voce in (("en", args.en), ("it", args.it)):
        print(f"Scarico {voce}…")
        onnx = scarica_voce_piper(voce, cartella, lambda testo, _f: print("  " + testo.replace("…", "..."), end="\r", flush=True))
        print()
        problemi = verifica_file_singoli([onnx, onnx.with_name(onnx.name + ".json")], cartella)
        if problemi:
            print(f"ATTENZIONE: {voce} non corrisponde alle impronte registrate: {problemi}")
            print(f"Se l'hai riscaricata di proposito, cancella {cartella / MANIFEST} e riprova.")
            return 1
        percorsi[lingua] = str(onnx)
    imp = imp_mod.carica()
    imp_mod.salva(replace(imp, voce_piper_en=percorsi["en"], voce_piper_it=percorsi["it"]))
    print("Fatto. Voci impostate in Call Bridge Translator (impronte SHA-256 registrate):", *percorsi.values(), sep="\n  ")
    return 0


if __name__ == "__main__":
    sys.exit(main())
