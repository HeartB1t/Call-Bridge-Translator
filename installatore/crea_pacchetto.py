"""Prepara la cartella da mettere nel setup e controlla che non contenga niente di personale o segreto.

    python installatore/crea_pacchetto.py <cartella_di_uscita>

Solo i file dell'ELENCO entrano (elenco chiuso: un file nuovo non finisce nel setup per sbaglio). Poi ogni file
viene controllato: chiavi API, password, percorsi personali, indirizzi email, nomi dei collaudi, riferimenti a
prodotti o fornitori specifici. Un solo problema e il pacchetto non si crea. Il rapporto elenca file e impronte.
Gli script PowerShell ricevono la BOM UTF-8: senza, PowerShell 5.1 legge le lettere accentate in modo sbagliato.
"""
from __future__ import annotations

import fnmatch
import hashlib
import re
import shutil
import sys
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent

ELENCO = [
    "voice_bridge.py", "configura_voicebridge.py", "scarica_voci_piper.py", "regole_firewall_voicebridge.ps1",
    "requirements.lock", "requirements-cuda.lock", "README.md", "LEGGIMI-PRIVACY.txt",
    "vb/*.py", "dati/glossario_soc.txt", "dati/voicebridge.ico",
    "installatore/comune.ps1", "installatore/installa_dipendenze.ps1", "installatore/installa_driver.ps1",
    "collaudo/collaudo_voicebridge.py", "collaudo/casi_cifre.csv", "collaudo/frasi_prova_it_en.csv",
    "collaudo/frasi_traduzioni.csv",
]

ICONA_AMMESSA = "dati/voicebridge.ico"

# Mai dentro il setup, qualunque cosa dica l'elenco.
ESTENSIONI_VIETATE = {".wav", ".mp3", ".flac", ".onnx", ".bin", ".pt", ".log", ".json", ".db", ".sqlite", ".pfx",
                      ".pem", ".key", ".env", ".pyc", ".zip", ".exe", ".dll"}
NOMI_VIETATI = {"impostazioni.json", "glossario.txt", "campione_voce.bin", "trascrizioni", ".env"}

SEGRETI = [
    (r"sk-ant-[A-Za-z0-9_-]{10,}", "chiave Anthropic"),
    (r"\bsk_[A-Za-z0-9]{20,}", "chiave ElevenLabs"),
    (r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "chiave privata"),
    (r"(?i)\b(password|passwd|pwd|secret|token)\s*[:=]\s*['\"][^'\"\s]{6,}", "password o token scritto nel codice"),
    (r"(?i)xi-api-key['\"]?\s*:\s*['\"][A-Za-z0-9_]{16,}", "chiave ElevenLabs nel codice"),
    (r"(?i)\bAKIA[0-9A-Z]{16}\b", "chiave AWS"),
    (r"(?i)ghp_[A-Za-z0-9]{30,}", "token GitHub"),
]
PERSONALI = [
    (r"(?i)[A-Z]:\\Users\\(?!<|%|\$|Public)[A-Za-z0-9._-]+", "percorso di un utente Windows"),
    (r"/home/(?!<)[a-z0-9._-]+", "percorso di un utente Linux"),
    (r"/tmp/claude", "percorso di lavoro"),
    (r"[A-Za-z0-9._%+-]+@(?!example\.)[A-Za-z0-9.-]+\.[a-z]{2,}", "indirizzo email"),
    (r"(?i)\butente\b", "nome di persona del collaudo"),
    (r"(?i)\binterlocutrice\b", "nome dell'interlocutore simulato del collaudo"),
    (r"(?i)\bazienda\b|\bfornitore\b|\bePO\b|\bENS\b", "riferimento a un fornitore specifico"),
    (r"(?i)\bvboxuser\b|\bAdmin\\", "nome utente"),
    (r"\b402357\b", "numero di ticket della prova"),
]


def _file_scelti() -> list[Path]:
    scelti: list[Path] = []
    for schema in ELENCO:
        trovati = sorted(p for p in RADICE.glob(schema) if p.is_file())
        if not trovati:
            raise SystemExit(f"manca {schema}")
        scelti += [p for p in trovati if p not in scelti]
    return scelti


def controlla_testo(nome: str, testo: str) -> list[str]:
    problemi = []
    for schema, cosa in SEGRETI + PERSONALI:
        for m in re.finditer(schema, testo):
            riga = testo.count("\n", 0, m.start()) + 1
            problemi.append(f"{nome}:{riga}: {cosa} («{m.group(0)[:40]}»)")
    return problemi


def controlla_cartella(cartella: Path) -> list[str]:
    problemi = []
    for p in sorted(cartella.rglob("*")):
        if not p.is_file():
            continue
        nome = p.relative_to(cartella).as_posix()
        registro = p.suffix.lower() != ".py" and fnmatch.fnmatch(p.name.lower(), "*trascrizion*")
        if p.suffix.lower() in ESTENSIONI_VIETATE or p.name.lower() in NOMI_VIETATI or registro:
            problemi.append(f"{nome}: tipo di file che non deve stare nel setup")
            continue
        if nome.endswith(ICONA_AMMESSA):
            # L'unico file non di testo ammesso: deve essere davvero un'icona (intestazione ICO), niente altro.
            if not p.read_bytes()[:4] == b"\x00\x00\x01\x00":
                problemi.append(f"{nome}: non è un'icona valida")
            continue
        try:
            testo = p.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            problemi.append(f"{nome}: file non di testo")
            continue
        problemi += controlla_testo(nome, testo)
    return problemi


def crea(uscita: Path) -> list[tuple[str, str, int]]:
    if uscita.exists():
        shutil.rmtree(uscita)
    righe = []
    for sorgente in _file_scelti():
        nome = sorgente.relative_to(RADICE)
        destinazione = uscita / nome
        destinazione.parent.mkdir(parents=True, exist_ok=True)
        dati = sorgente.read_bytes()
        if sorgente.suffix == ".ps1" and not dati.startswith(b"\xef\xbb\xbf"):
            dati = b"\xef\xbb\xbf" + dati
        destinazione.write_bytes(dati)
    problemi = controlla_cartella(uscita)
    if problemi:
        shutil.rmtree(uscita)
        raise SystemExit("Pacchetto NON creato, trovato:\n  " + "\n  ".join(problemi))
    for p in sorted(uscita.rglob("*")):
        if p.is_file():
            righe.append((p.relative_to(uscita).as_posix(), hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_size))
    return righe


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    uscita = Path(sys.argv[1]).resolve()
    righe = crea(uscita)
    print(f"Pacchetto pulito: {len(righe)} file in {uscita}")
    for nome, impronta, dimensione in righe:
        print(f"  {impronta[:16]}  {dimensione:>8}  {nome}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
