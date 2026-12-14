"""Controlla l'intero repository prima di un push: niente segreti, dati personali o file che non devono esserci.

    python sviluppo/controlla_repository.py                  i file del repository (git ls-files)
    python sviluppo/controlla_repository.py --commit A..B    anche autori e messaggi dei commit da A a B
                                                             (per esempio origin/main..HEAD prima del push)

Usa gli stessi controlli del setup (installatore/crea_pacchetto.py): chiavi API, password, percorsi personali,
indirizzi email, parole bloccate. In più guarda i commit: autore con l'email «noreply» di GitHub, nessun coautore
(«Co-authored-by») e nessun collegamento a sessioni di lavoro. Esce con 1 se trova qualcosa.

Nei test ci sono valori finti fatti apposta per provare i controlli (una chiave inventata, un'email di esempio):
sono elencati in ESEMPI_FINTI e solo lì sono ammessi.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE / "installatore"))
import crea_pacchetto as pacchetto  # noqa: E402

# Valori finti usati dai test per provare il mascheramento e il controllo del pacchetto: non sono dati di nessuno.
ESEMPI_FINTI = {
    "sk-ant-api03-abcdefghijklmnop", "sk-ant-api03-SEGRETISSIMA-0123456789-abcdef", "sk_0123456789abcdef0123456789",
    r"C:\Users\Mario", r"C:\Users\utente", r"C:\Users\fb", "mario.rossi@azienda.it", "soc@banca.example",
}
# I due file che contengono gli schemi dei controlli stessi. Le parole bloccate sono scritte come impronta, come in
# crea_pacchetto.py (il suo commento ne cita una per spiegare come si confrontano le parole intere).
AMMESSI_PER_FILE = {
    "installatore/crea_pacchetto.py": {"/tmp/claude",
                                       "d694d81e0716ed3837f317c1defe1747e30ef895531a772f621a908ca1a5d6b1"},
}
AMMESSI_PER_FILE["sviluppo/controlla_repository.py"] = AMMESSI_PER_FILE["installatore/crea_pacchetto.py"] | ESEMPI_FINTI
# Tipi di file che non devono mai stare nel repository (registrazioni, modelli, programmi, chiavi, registri).
ESTENSIONI_VIETATE = pacchetto.ESTENSIONI_VIETATE - {".json"}
# File non di testo ammessi, riconosciuti dall'intestazione: immagini della documentazione e icona.
INTESTAZIONI_IMMAGINI = (b"\x89PNG\r\n\x1a\n", b"\x00\x00\x01\x00", b"\xff\xd8\xff", b"GIF8")

COAUTORE = re.compile(r"(?im)^\s*co-authored-by\s*:")
SESSIONE = re.compile(r"(?i)claude\.ai/code|session_[0-9A-Za-z]{10,}")
EMAIL_NOREPLY = re.compile(r"^\d+\+[A-Za-z0-9-]+@users\.noreply\.github\.com$|^noreply@github\.com$")


def file_del_repository() -> list[str]:
    uscita = subprocess.run(["git", "ls-files", "-z"], cwd=RADICE, capture_output=True, check=True).stdout
    return sorted(n for n in uscita.decode("utf-8").split("\0") if n)


def problemi_nel_testo(nome: str, testo: str) -> list[str]:
    ammessi = AMMESSI_PER_FILE.get(nome, set())
    if nome.startswith("tests/"):
        ammessi = ammessi | ESEMPI_FINTI
    problemi = []
    for schema, cosa in pacchetto.SEGRETI + pacchetto.PERSONALI:
        for m in re.finditer(schema, testo):
            if m.group(0) not in ammessi:
                riga = testo.count("\n", 0, m.start()) + 1
                problemi.append(f"{nome}:{riga}: {cosa} («{m.group(0)[:40]}»)")
    for pos, parola, cosa in pacchetto.parole_bloccate(testo):
        if hashlib.sha256(parola.lower().encode()).hexdigest() not in ammessi:
            problemi.append(f"{nome}:{testo.count(chr(10), 0, pos) + 1}: {cosa} («{parola}»)")
    return problemi


def problemi_nel_file(nome: str, dati: bytes) -> list[str]:
    p = Path(nome)
    registro = p.suffix.lower() != ".py" and "trascrizion" in p.name.lower()
    if p.suffix.lower() in ESTENSIONI_VIETATE or p.name.lower() in pacchetto.NOMI_VIETATI or registro:
        return [f"{nome}: tipo di file che non deve stare nel repository"]
    if dati.startswith(INTESTAZIONI_IMMAGINI):
        return []
    try:
        testo = dati.decode("utf-8-sig")
    except UnicodeDecodeError:
        return [f"{nome}: file non di testo e non immagine"]
    return problemi_nel_testo(nome, testo)


def problemi_nei_commit(intervallo: str) -> list[str]:
    formato = "%H%x1f%an%x1f%ae%x1f%cn%x1f%ce%x1f%B%x1e"
    uscita = subprocess.run(["git", "log", f"--format={formato}", intervallo], cwd=RADICE, capture_output=True,
                            check=True, text=True, encoding="utf-8").stdout
    problemi = []
    for voce in filter(None, (v.strip("\n") for v in uscita.split("\x1e"))):
        impronta, _autore, email, _committer, email_c, messaggio = voce.split("\x1f", 5)
        breve = impronta[:7]
        for chi, indirizzo in (("dell'autore", email), ("del committer", email_c)):
            if not EMAIL_NOREPLY.match(indirizzo):
                problemi.append(f"commit {breve}: email {chi} non è quella «noreply» di GitHub")
        if COAUTORE.search(messaggio):
            problemi.append(f"commit {breve}: coautore nel messaggio (Co-authored-by)")
        if SESSIONE.search(messaggio):
            problemi.append(f"commit {breve}: collegamento a una sessione di lavoro nel messaggio")
        problemi += [f"commit {breve} (messaggio): {p.split(': ', 1)[1]}"
                     for p in problemi_nel_testo("messaggio", messaggio)]
    return problemi


def controlla(intervallo: str | None = None) -> list[str]:
    problemi = []
    for nome in file_del_repository():
        percorso = RADICE / nome
        if percorso.is_file():
            problemi += problemi_nel_file(nome, percorso.read_bytes())
    if intervallo:
        problemi += problemi_nei_commit(intervallo)
    return problemi


def main() -> int:
    analizzatore = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    analizzatore.add_argument("--commit", metavar="A..B", help="controlla anche autori e messaggi di questi commit")
    argomenti = analizzatore.parse_args()
    problemi = controlla(argomenti.commit)
    if problemi:
        print("Trovato:\n  " + "\n  ".join(problemi))
        return 1
    print("Repository pulito.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
