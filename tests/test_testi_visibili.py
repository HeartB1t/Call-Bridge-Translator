"""Nei testi che l'utente vede non ci sono tratti lunghi (— e –): regola del 12 dic, vale per tutto il prodotto."""
import os
import subprocess
import unittest

RADICE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestNienteTrattiLunghi(unittest.TestCase):
    def test_nessun_tratto_lungo_nel_repository(self):
        file = subprocess.run(["git", "ls-files"], cwd=RADICE, capture_output=True, text=True).stdout.split()
        if not file:   # fuori da git (pacchetto): si guardano i file di testo della cartella
            file = [os.path.relpath(os.path.join(c, n), RADICE) for c, _, ns in os.walk(RADICE) for n in ns
                    if n.endswith((".py", ".md", ".txt", ".nsi", ".ps1"))]
        trovati = []
        for nome in file:
            # I test possono contenere tratti lunghi apposta (per verificare che vengano tolti): non li vede nessuno.
            if not nome.endswith((".py", ".md", ".txt", ".nsi", ".ps1", ".csv", ".sh")) or nome.startswith("tests/"):
                continue
            try:
                with open(os.path.join(RADICE, nome), encoding="utf-8") as f:
                    for n, riga in enumerate(f, 1):
                        if "—" in riga or "–" in riga:
                            trovati.append(f"{nome}:{n}")
            except (UnicodeDecodeError, FileNotFoundError):
                continue
        self.assertEqual(trovati, [], "tratti lunghi trovati")
