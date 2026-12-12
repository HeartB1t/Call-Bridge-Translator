"""Blocco di Internet dalle Impostazioni (vb/regola_firewall.py): lettura dello stato e cambio, senza Windows."""
import subprocess
import unittest
from unittest import mock

from vb import regola_firewall as rf


class _Esito:
    def __init__(self, codice):
        self.returncode, self.stdout, self.stderr = codice, "", ""


class TestRegolaFirewall(unittest.TestCase):
    def setUp(self):
        self.chiamate = []
        p = mock.patch.object(rf, "disponibile", lambda: True)
        p.start()
        self.addCleanup(p.stop)

    def _con(self, codice=None, eccezione=None):
        def finto(argomenti, **kw):
            self.chiamate.append((argomenti, kw))
            if eccezione:
                raise eccezione
            return _Esito(codice)
        return mock.patch("subprocess.run", finto)

    def test_stato(self):
        for codice, atteso in ((10, True), (11, False), (1, None)):
            with self._con(codice):
                self.assertIs(rf.presente(), atteso)
        with self._con(eccezione=OSError()):
            self.assertIsNone(rf.presente())
        comando = self.chiamate[0][0][-1]
        for nome in rf.NOMI_REGOLA:
            self.assertIn(nome, comando)
        self.assertNotIn("RunAs", comando, "leggere non chiede l'amministratore")

    def test_cambia_usa_lo_script_del_setup(self):
        with self._con(0):
            self.assertEqual(rf.cambia(True), rf.FATTO)
        argomenti = self.chiamate[-1][0]
        self.assertIn(str(rf.SCRIPT), argomenti)
        self.assertEqual(argomenti[argomenti.index("-Modalita") + 1], "Locale")
        self.assertEqual(argomenti[argomenti.index("-Cartella") + 1], str(rf.RADICE))
        with self._con(2):
            self.assertEqual(rf.cambia(False), rf.NEGATO)
        argomenti = self.chiamate[-1][0]
        self.assertEqual(argomenti[argomenti.index("-Modalita") + 1], "Rimuovi")
        self.assertNotIn("-Cartella", argomenti)
        with self._con(eccezione=subprocess.TimeoutExpired("x", 1)):
            self.assertEqual(rf.cambia(True), rf.TEMPO)
        with self._con(77):
            self.assertEqual(rf.cambia(True), rf.ERRORE)

    def test_nomi_uguali_al_setup(self):
        comune = (rf.RADICE / "installatore" / "comune.ps1").read_text(encoding="utf-8")
        nsi = (rf.RADICE / "installatore" / "VoiceBridge.nsi").read_text(encoding="utf-8")
        for nome in rf.NOMI_REGOLA:
            self.assertIn(f'"{nome}"', comune)
            self.assertIn(nome, nsi)
        self.assertTrue(rf.SCRIPT.is_file())


if __name__ == "__main__":
    unittest.main()
