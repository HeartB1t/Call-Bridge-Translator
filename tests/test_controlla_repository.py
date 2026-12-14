"""Controllo dell'intero repository (tools/controlla_repository.py): segreti, dati personali, coautori."""
import os
import shutil
import subprocess
import sys
import unittest

RADICE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RADICE, "tools"))

import controlla_repository as cr  # noqa: E402

def email(nome, dominio):
    """Un indirizzo finto composto qui, così questo file non contiene indirizzi scritti per intero."""
    return nome + "@" + dominio


NOREPLY = email("1+a", "users.noreply.github.com")
HA_GIT = shutil.which("git") is not None and os.path.isdir(os.path.join(RADICE, ".git"))


class TestControllaRepository(unittest.TestCase):
    @unittest.skipUnless(HA_GIT, "serve il repository git")
    def test_il_repository_e_pulito(self):
        self.assertEqual(cr.controlla(), [])

    def test_chiave_vera_trovata_anche_nei_test(self):
        problemi = cr.problemi_nel_testo("tests/x.py", 'K = "sk-ant-api03-' + "Q" * 30 + '"')
        self.assertTrue(any("chiave Anthropic" in p for p in problemi))

    def test_valori_finti_ammessi_solo_nei_test(self):
        testo = "scrivi a " + email("mario.rossi", "azienda.it")
        self.assertEqual(cr.problemi_nel_testo("tests/x.py", testo), [])
        self.assertTrue(cr.problemi_nel_testo("vb/x.py", testo))

    def test_percorso_personale(self):
        self.assertTrue(cr.problemi_nel_testo("README.md", "apri C:" + r"\Users\qualcuno\Desktop"))
        self.assertEqual(cr.problemi_nel_testo("README.md", r"in %LOCALAPPDATA%\CallBridgeTranslator"), [])

    def test_tipi_di_file_vietati_e_immagini(self):
        self.assertTrue(cr.problemi_nel_file("registrazione.wav", b"RIFF"))
        self.assertTrue(cr.problemi_nel_file("data/trascrizioni_oggi.txt", b"ciao"))
        self.assertTrue(cr.problemi_nel_file("strano.dat", b"\xff\xfe\x00\x81"))
        self.assertEqual(cr.problemi_nel_file("docs/images/barra.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 8), [])

    @unittest.skipUnless(HA_GIT, "serve git")
    def test_commit_con_coautore_ed_email_personale(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            def git(*a, **env):
                subprocess.run(["git", *a], cwd=d, check=True, capture_output=True,
                               env={**os.environ, **env})
            git("init", "-q")
            noreply = {"GIT_AUTHOR_NAME": "a", "GIT_AUTHOR_EMAIL": NOREPLY,
                       "GIT_COMMITTER_NAME": "a", "GIT_COMMITTER_EMAIL": NOREPLY}
            git("commit", "-q", "--allow-empty", "-m", "primo", **noreply)
            git("commit", "-q", "--allow-empty", "-m", "secondo\n\nCo-Authored-By: Qualcuno <" + email("x", "y.org") + ">", **noreply)
            git("commit", "-q", "--allow-empty", "-m", "terzo",
                **{**noreply, "GIT_AUTHOR_EMAIL": email("persona", "posta.org")})
            vecchia = cr.RADICE
            try:
                from pathlib import Path
                cr.RADICE = Path(d)
                problemi = cr.problemi_nei_commit("HEAD~2..HEAD")
            finally:
                cr.RADICE = vecchia
        self.assertTrue(any("coautore" in p for p in problemi))
        self.assertTrue(any("email dell'autore" in p for p in problemi))
        self.assertFalse(any("primo" in p for p in problemi))


if __name__ == "__main__":
    unittest.main()
