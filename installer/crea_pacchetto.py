"""Prepara la cartella da mettere nel setup e controlla che non contenga niente di personale o segreto.

    python installer/crea_pacchetto.py <cartella_di_uscita> [versione]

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
    "voice_bridge.py", "configura_voicebridge.py",
    "installer/scarica_voci_piper.py", "installer/regole_firewall_voicebridge.ps1",
    "installer/requirements.lock", "installer/requirements-cuda.lock", "README.md", "docs/languages/README.it.md", "PRIVACY.txt",
    # Licenza (GPL-3.0-or-later) e licenze dei componenti terzi: chi installa deve poterle leggere.
    "LICENSE", "docs/THIRD-PARTY-NOTICES.md",
    "vb/*.py", "vb/interfaccia/*.py", "data/glossario_iniziale.txt", "data/voicebridge.ico",
    "installer/comune.ps1", "installer/installa_dipendenze.ps1", "installer/installa_driver.ps1",
    "installer/regola_firewall.ps1",
    "diagnostics/collaudo_voicebridge.py", "diagnostics/casi_cifre.csv", "diagnostics/frasi_prova_it_en.csv",
    "diagnostics/frasi_traduzioni.csv",
    # Misura della memoria nel tempo, per le prove sul PC di chi collauda (prima andava copiato a mano).
    "tools/prova_memoria.py",
]

ICONA_AMMESSA = "data/voicebridge.ico"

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
    (r"(?i)\bvboxuser\b|\bAdmin\\", "nome utente"),
]

# Parole che non devono mai finire nel setup (nomi delle persone dei collaudi, fornitori dell'ambiente di prova,
# numeri di ticket veri), scritte come impronta SHA-256 della parola in minuscolo: così l'elenco si può pubblicare
# senza ripetere le parole che vuole tenere fuori. Non è un segreto (una parola corta si ritrova provando un
# dizionario): serve solo a non scriverle in chiaro. Per aggiungerne una:
#   python -c "import hashlib; print(hashlib.sha256('parola'.encode()).hexdigest())"
PAROLE_BLOCCATE = {
    "26ef33af3f99c756154f03b275c8ee4244ddd82cf0fb046dd84b7b9f0242e9fa": "nome di persona del collaudo",
    "d233633d9524e84c71d6fe45eb3836f8919148e4a5fc2234cc9e6494ec0f11c2": "nome dell'interlocutore simulato del collaudo",
    "734cf70f6fe855ca748286241912038fd1ccb815b4ca81fcd30a72fe10a69fdc": "riferimento a un fornitore specifico",
    "b2b5f6edf0c817415174eabe1ac2e17dc72a3d09db202d91f9a1d8d85e73f2c9": "riferimento a un fornitore specifico",
    "83e1afedfca86f152655ddcdf9d367ea9f5be220e10142ff7119b434179cce8b": "riferimento a un fornitore specifico",
    "d694d81e0716ed3837f317c1defe1747e30ef895531a772f621a908ca1a5d6b1": "riferimento a un fornitore specifico",
    "6f7fc0f835dcba56c52b527e4c1bd0a474fe9bbaad9c83a01bb29c1b4b80eb27": "numero di ticket della prova",
}
_PAROLA = re.compile(r"[^\W_]+")   # parole intere anche con lettere accentate: «Oekraïens» non contiene «ens»


def parole_bloccate(testo: str, bloccate: dict[str, str] | None = None) -> list[tuple[int, str, str]]:
    """(posizione, parola, motivo) per ogni parola del testo la cui impronta è nell'elenco."""
    bloccate = PAROLE_BLOCCATE if bloccate is None else bloccate
    trovate = []
    for m in _PAROLA.finditer(testo):
        motivo = bloccate.get(hashlib.sha256(m.group(0).lower().encode()).hexdigest())
        if motivo:
            trovate.append((m.start(), m.group(0), motivo))
    return trovate


def _file_scelti() -> list[Path]:
    scelti: list[Path] = []
    for schema in ELENCO:
        trovati = sorted(p for p in RADICE.glob(schema) if p.is_file())
        if not trovati:
            raise SystemExit(f"manca {schema}")
        scelti += [p for p in trovati if p not in scelti]
    return scelti


def controlla_testo(nome: str, testo: str, bloccate: dict[str, str] | None = None) -> list[str]:
    problemi = []
    for schema, cosa in SEGRETI + PERSONALI:
        for m in re.finditer(schema, testo):
            riga = testo.count("\n", 0, m.start()) + 1
            problemi.append(f"{nome}:{riga}: {cosa} («{m.group(0)[:40]}»)")
    for pos, parola, cosa in parole_bloccate(testo, bloccate):
        problemi.append(f"{nome}:{testo.count(chr(10), 0, pos) + 1}: {cosa} («{parola}»)")
    return problemi


def controlla_cartella(cartella: Path, bloccate: dict[str, str] | None = None) -> list[str]:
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
        problemi += controlla_testo(nome, testo, bloccate)
    return problemi


_SCHEMA_VERSIONE = re.compile(r"^\d+\.\d+(?:\.\d+){0,2}$")


def scrivi_versione(uscita: Path, versione: str) -> None:
    """La versione del setup dentro vb/versione.py del pacchetto (la barra la mostra)."""
    if not _SCHEMA_VERSIONE.fullmatch(versione):
        raise SystemExit(f"versione non valida: {versione!r}")
    file = uscita / "vb" / "versione.py"
    testo = file.read_text(encoding="utf-8")
    nuovo = testo.replace('VERSIONE = "sviluppo"', f'VERSIONE = "{versione}"', 1)
    if nuovo == testo:
        raise SystemExit("vb/versione.py: riga VERSIONE non trovata")
    file.write_text(nuovo, encoding="utf-8")


def crea(uscita: Path, versione: str = "") -> list[tuple[str, str, int]]:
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
    if versione:
        scrivi_versione(uscita, versione)
    problemi = controlla_cartella(uscita)
    if problemi:
        shutil.rmtree(uscita)
        raise SystemExit("Pacchetto NON creato, trovato:\n  " + "\n  ".join(problemi))
    for p in sorted(uscita.rglob("*")):
        if p.is_file():
            righe.append((p.relative_to(uscita).as_posix(), hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_size))
    return righe


def main() -> int:
    if len(sys.argv) not in (2, 3):
        print(__doc__)
        return 2
    uscita = Path(sys.argv[1]).resolve()
    righe = crea(uscita, sys.argv[2] if len(sys.argv) == 3 else "")
    print(f"Pacchetto pulito: {len(righe)} file in {uscita}")
    for nome, impronta, dimensione in righe:
        print(f"  {impronta[:16]}  {dimensione:>8}  {nome}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
