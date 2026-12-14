"""Strumento di chi PUBBLICA Call Bridge Translator (non va nel setup): chiave di firma e file `aggiornamento.json`.

    python installer/firma_aggiornamento.py genera  <file_chiave_privata>
    python installer/firma_aggiornamento.py firma   <CallBridgeTranslator-Setup-X.Y.Z.exe> <file_chiave_privata> <uscita.json>

- `genera` crea la coppia di chiavi Ed25519: la privata nel file indicato (tienilo FUORI dal repository, su un
  supporto tuo: chi la ha può pubblicare aggiornamenti che Call Bridge Translator accetta), la pubblica a schermo, da copiare
  in `vb/aggiornamento.py` (CHIAVE_PUBBLICA). Su Windows il file è cifrato con DPAPI: si legge solo col tuo utente.
- `firma` scrive aggiornamento.json (versione, file, sha256, dimensione, firma) da allegare alla release vX.Y.Z
  insieme al setup.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vb import aggiornamento, ed25519_verifica  # noqa: E402


def _salva_privata(percorso: Path, privata: bytes) -> None:
    dati = privata.hex().encode()
    if sys.platform == "win32":
        from vb.protezione_dpapi import cifra
        dati = b"DPAPI:" + cifra(dati)
    if percorso.exists():
        raise SystemExit(f"{percorso} esiste già: non la sovrascrivo")
    percorso.write_bytes(dati)


def _leggi_privata(percorso: Path) -> bytes:
    dati = percorso.read_bytes()
    if dati.startswith(b"DPAPI:"):
        from vb.protezione_dpapi import decifra
        dati = decifra(dati[6:])
    return bytes.fromhex(dati.decode().strip())


def genera(percorso: str) -> None:
    privata = os.urandom(32)
    _salva_privata(Path(percorso), privata)
    print("Chiave privata salvata in", percorso)
    print("Chiave pubblica (da mettere in vb/aggiornamento.py, CHIAVE_PUBBLICA):")
    print(ed25519_verifica.pubblica(privata).hex())


def firma(setup: str, percorso_chiave: str, uscita: str) -> None:
    file = Path(setup)
    schema = aggiornamento.SCHEMA_FILE.fullmatch(file.name)
    if not schema:
        raise SystemExit("il nome deve essere CallBridgeTranslator-Setup-X.Y.Z.exe")
    dati_file = file.read_bytes()
    dati = {"versione": schema.group(1), "file": file.name, "sha256": hashlib.sha256(dati_file).hexdigest(),
            "dimensione": len(dati_file)}
    privata = _leggi_privata(Path(percorso_chiave))
    dati["firma"] = ed25519_verifica.firma(privata, aggiornamento.testo_da_firmare(dati)).hex()
    Path(uscita).write_text(json.dumps(dati, indent=2) + "\n", encoding="utf-8")
    print(f"{uscita}: versione {dati['versione']}, sha256 {dati['sha256']}")
    pubblica = ed25519_verifica.pubblica(privata).hex()
    if aggiornamento.CHIAVE_PUBBLICA and aggiornamento.CHIAVE_PUBBLICA != pubblica:
        print("ATTENZIONE: questa chiave non è quella in vb/aggiornamento.py: l'app rifiuterà l'aggiornamento")
    assert re.fullmatch(r"[0-9a-f]{128}", dati["firma"])


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "genera":
        genera(sys.argv[2])
    elif len(sys.argv) == 5 and sys.argv[1] == "firma":
        firma(*sys.argv[2:])
    else:
        print(__doc__)
        sys.exit(2)
