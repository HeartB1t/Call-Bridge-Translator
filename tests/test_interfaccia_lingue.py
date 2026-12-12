"""Lingua dell'interfaccia (vb/interfaccia): scelta della lingua, file delle traduzioni completi e coerenti,
testi della barra che ci stanno."""
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

os.environ["APPDATA"] = tempfile.mkdtemp()
RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE))
sys.path.insert(0, str(RADICE / "sviluppo"))
sys.path.insert(0, str(RADICE / "installatore"))

from vb import interfaccia  # noqa: E402
from vb.interfaccia import t  # noqa: E402

SEGNAPOSTO = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)[^{}]*\}")
TOKEN_NSIS = re.compile(r"\$\\r|\$\\n|\$\w+|%\w+%")
TRATTI_LUNGHI = re.compile("[—–]")


def file_lingue() -> dict[str, Path]:
    cartella = RADICE / "vb" / "interfaccia"
    return {p.stem: p for p in sorted(cartella.glob("*.py")) if p.stem != "__init__"}


def tutte_le_chiavi() -> set[str]:
    from lingue_setup import TESTI_SETUP
    from testi_interfaccia import chiavi
    return set(chiavi()) | set(TESTI_SETUP.values())


class TestScelta(unittest.TestCase):
    def test_preferita_poi_windows_poi_inglese(self):
        self.assertEqual(interfaccia.scegli("de", "fr"), "de")
        self.assertEqual(interfaccia.scegli("", "fr"), "fr")
        self.assertEqual(interfaccia.scegli("", "xx"), "en")
        self.assertEqual(interfaccia.scegli("xx", ""), "en")

    def test_chi_aggiorna_resta_in_italiano(self):
        cartella = Path(os.environ["APPDATA"]) / "CallBridge"
        cartella.mkdir(parents=True, exist_ok=True)
        f = cartella / "impostazioni.json"
        try:
            f.write_text(json.dumps({"mia_lingua": "it"}), encoding="utf-8")
            self.assertEqual(interfaccia._preferita_salvata(), "it")
            f.write_text(json.dumps({"lingua_interfaccia": ""}), encoding="utf-8")
            self.assertEqual(interfaccia._preferita_salvata(), "")
            f.write_text(json.dumps({"lingua_interfaccia": "ja"}), encoding="utf-8")
            self.assertEqual(interfaccia._preferita_salvata(), "ja")
        finally:
            f.unlink()
        self.assertEqual(interfaccia._preferita_salvata(), "", "prima installazione: lingua di Windows")

    def test_impostazioni_vecchie_restano_in_italiano(self):
        from vb import impostazioni as imp_mod
        f = imp_mod.percorso_file()
        f.write_text(json.dumps({"mia_lingua": "it"}), encoding="utf-8")
        try:
            self.assertEqual(imp_mod.carica().lingua_interfaccia, "it")
        finally:
            f.unlink()
        self.assertEqual(imp_mod.Impostazioni().lingua_interfaccia, "", "chi installa: lingua di Windows")

    def test_testo_e_segnaposto(self):
        vecchia = interfaccia.lingua()
        try:
            interfaccia.imposta("it")
            self.assertEqual(t("Carico Whisper {modello} (la prima volta lo scarica)…", modello="small"),
                             "Carico Whisper small (la prima volta lo scarica)…")
            self.assertEqual(t("testo che nessuno ha tradotto"), "testo che nessuno ha tradotto")
            interfaccia._testi = {"Ciao {nome}": "Hello {altro}"}   # traduzione con segnaposto sbagliato
            self.assertEqual(t("Ciao {nome}", nome="Ada"), "Ciao Ada")
        finally:
            interfaccia.imposta(vecchia)

    def test_ogni_lingua_ha_il_suo_nome_e_un_file(self):
        mancanti = set(interfaccia.LINGUE_INTERFACCIA) - {"it"} - set(file_lingue())
        self.assertEqual(mancanti, set(), "lingue dell'interfaccia senza file di traduzione")


class TestScrittureEDirezione(unittest.TestCase):
    def test_da_destra_solo_arabo_e_urdu(self):
        vecchia = interfaccia.lingua()
        try:
            for codice in interfaccia.LINGUE_INTERFACCIA:
                interfaccia.imposta(codice)
                self.assertEqual(interfaccia.da_destra(), codice in ("ar", "ur"), codice)
        finally:
            interfaccia.imposta(vecchia)

    def test_caratteri_per_le_scritture(self):
        from vb import tema
        vecchia = interfaccia.lingua()
        try:
            for codice, atteso in (("ja", "Yu Gothic UI"), ("hi", "Nirmala UI"), ("zh", "Microsoft YaHei UI"),
                                   ("de", "Segoe UI")):
                interfaccia.imposta(codice)
                self.assertEqual(tema._famiglie()[0], atteso)
        finally:
            interfaccia.imposta(vecchia)


class TestFileDiTraduzione(unittest.TestCase):
    """Ogni file vb/interfaccia/<codice>.py traduce ogni testo, con gli stessi segnaposto e senza tratti lunghi."""

    @classmethod
    def setUpClass(cls):
        cls.chiavi = tutte_le_chiavi()

    def _testi(self, codice):
        return interfaccia.carica_testi(codice)

    def test_file_completi_e_coerenti(self):
        for codice in file_lingue():
            with self.subTest(lingua=codice):
                testi = self._testi(codice)
                mancano = sorted(self.chiavi - set(testi))
                self.assertEqual(mancano[:5], [], f"{codice}: {len(mancano)} testi senza traduzione")
                for italiano, tradotto in testi.items():
                    if italiano not in self.chiavi:
                        continue   # testo tolto dal codice: innocuo
                    self.assertTrue(tradotto.strip(), f"{codice}: traduzione vuota per {italiano!r}")
                    self.assertEqual(sorted(SEGNAPOSTO.findall(tradotto)), sorted(SEGNAPOSTO.findall(italiano)),
                                     f"{codice}: segnaposto diversi in {tradotto!r}")
                    self.assertEqual(sorted(TOKEN_NSIS.findall(tradotto)), sorted(TOKEN_NSIS.findall(italiano)),
                                     f"{codice}: codici del setup diversi in {tradotto!r}")
                    self.assertIsNone(TRATTI_LUNGHI.search(tradotto), f"{codice}: tratto lungo in {tradotto!r}")
                    for lato in (lambda s: s[:len(s) - len(s.lstrip())], lambda s: s[len(s.rstrip()):]):
                        self.assertEqual(lato(tradotto), lato(italiano), f"{codice}: spazi o a capo ai bordi in "
                                                                         f"{tradotto!r}")
                    self.assertEqual(tradotto.count("\n"), italiano.count("\n"),
                                     f"{codice}: righe diverse in {tradotto!r}")
                    if "Configura Call Bridge" in italiano:
                        self.assertIn("Configura Call Bridge", tradotto,
                                      f"{codice}: «Configura Call Bridge» è il nome nel menu Start: resta così")

    def test_ogni_testo_si_formatta(self):
        for codice in file_lingue():
            testi = self._testi(codice)
            for italiano in self.chiavi:
                nomi = set(SEGNAPOSTO.findall(italiano))
                if not nomi or italiano not in testi:
                    continue
                with self.subTest(lingua=codice, testo=italiano[:40]):
                    testi[italiano].format(**{n: 1 for n in nomi})

    def test_setup_generato(self):
        from lingue_setup import nsh
        testo = nsh()
        self.assertIn('!insertmacro MUI_LANGUAGE "English"', testo.splitlines()[1], "l'inglese è il ripiego")
        for riga in testo.splitlines()[1:]:
            if riga.startswith("LangString"):
                corpo = riga.split('"', 1)[1][:-1]
                self.assertNotRegex(corpo.replace('$\\"', ""), '"', riga)


class TestBarraNelleLingue(unittest.TestCase):
    """Con tutti i comandi visibili la testata della barra (760 px) deve starci anche in tedesco."""

    def test_testata_ci_sta(self):
        from vb import qt_senza_schermo
        qt_senza_schermo.prepara(forza=True)
        from PySide6.QtWidgets import QApplication
        from vb.barra_sottotitoli import BarraSottotitoli
        from vb.impostazioni import Impostazioni
        from vb.ponte_segnali_qt import PonteEventi
        app = QApplication.instance() or QApplication([])
        vecchia = interfaccia.lingua()
        latine = [c for c in ("it", "en", "de", "fr", "es", "pt", "id", "sw", "tr", "vi") if c == "it" or c in file_lingue()]
        try:
            for codice in latine:
                with self.subTest(lingua=codice):
                    interfaccia.imposta(codice)
                    b = BarraSottotitoli(Impostazioni(barra_nascosti=[], resoconto_call=True), PonteEventi())
                    b.show()
                    app.processEvents()
                    margini = b._colonna.contentsMargins()
                    larghezza = b.testata.minimumSize().width() + margini.left() + margini.right()
                    b.close()
                    self.assertLessEqual(larghezza, BarraSottotitoli.LARGHEZZA,
                                         f"{codice}: la testata della barra è larga {larghezza} px")
        finally:
            interfaccia.imposta(vecchia)


if __name__ == "__main__":
    unittest.main()
