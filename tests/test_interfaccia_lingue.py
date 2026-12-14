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
sys.path.insert(0, str(RADICE / "tools"))
sys.path.insert(0, str(RADICE / "installer"))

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
        cartella = Path(os.environ["APPDATA"]) / "CallBridgeTranslator"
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

    def test_le_lingue_sono_quelle_di_whisper(self):
        """Tutte le lingue che Call Bridge Translator riconosce nelle call hanno anche l'interfaccia (1.13)."""
        from vb.lingue import _NOMI
        self.assertEqual(set(_NOMI) - set(interfaccia.LINGUE_INTERFACCIA), set())

    def test_tendina_ordinata_per_nome_nativo(self):
        from vb.finestra_impostazioni import scelte_lingua_interfaccia
        voci = list(scelte_lingua_interfaccia())
        self.assertEqual(voci[0], "", "prima «Come Windows»")
        tutte = list(interfaccia.LINGUE_INTERFACCIA.values())
        self.assertEqual(len(tutte), len(set(tutte)), "due lingue con lo stesso nome")
        n_call = len(interfaccia.LINGUE_INTERFACCIA) - len(interfaccia.SOLO_MENU)
        codici = list(interfaccia.LINGUE_INTERFACCIA)
        self.assertFalse(any(interfaccia.solo_menu(c) for c in codici[:n_call]), "prima le lingue delle call")
        self.assertTrue(all(interfaccia.solo_menu(c) for c in codici[n_call:]), "poi quelle solo menu")
        for nomi in (tutte[:n_call], tutte[n_call:]):   # ogni gruppo ordinato per nome nativo, prima le latine
            latine = [n for n in nomi if interfaccia._ordine(("", n))[0] == 0]
            self.assertEqual(nomi[:len(latine)], latine, "prima le scritture latine")
            self.assertEqual(latine, sorted(latine, key=lambda n: interfaccia._ordine(("", n))))
        # Nella tendina il secondo gruppo ha un titolo, prima della prima lingua solo menu.
        posizione = voci.index(interfaccia.SOLO_MENU_INTESTAZIONE)
        self.assertEqual(voci[posizione + 1], codici[n_call])
        nomi = tutte
        self.assertLess(nomi.index("Deutsch"), nomi.index("English"))
        self.assertLess(nomi.index("English"), nomi.index("Italiano"))
        self.assertEqual(len(nomi), len(set(nomi)), "due lingue con lo stesso nome")

    def test_ripiego_inglese_per_i_testi_nuovi(self):
        from unittest import mock
        vero = interfaccia._file_testi

        def tedesco_senza(codice):   # come un testo nuovo che il tedesco non ha ancora
            testi = vero(codice)
            if codice == "de":
                testi.pop("Impostazioni", None)
            return testi
        vecchia = interfaccia.lingua()
        try:
            with mock.patch.object(interfaccia, "_file_testi", tedesco_senza):
                interfaccia.imposta("de")
                self.assertEqual(t("Impostazioni"), "Settings", "esce in inglese, non in italiano")
                self.assertEqual(t("Salva"), vero("de")["Salva"])
            interfaccia.imposta("it")
            self.assertEqual(t("Impostazioni"), "Impostazioni")
        finally:
            interfaccia.imposta(vecchia)
        self.assertEqual(interfaccia.testi_mancanti("it", {"qualsiasi"}), [])
        self.assertEqual(interfaccia.testi_mancanti("de", {"testo che non esiste"}), ["testo che non esiste"])

    def test_solo_menu_dichiarate(self):
        """Le lingue che Whisper non conosce sono «solo menu»; le varianti di lingue riconosciute no."""
        from vb.lingue import _NOMI
        for codice in interfaccia.LINGUE_INTERFACCIA:
            if codice in _NOMI or codice in interfaccia.VARIANTI:
                self.assertFalse(interfaccia.solo_menu(codice), codice)
            else:
                self.assertTrue(interfaccia.solo_menu(codice), codice)
        self.assertFalse(interfaccia.solo_menu("zh_tw"))
        self.assertTrue(interfaccia.solo_menu("ga"))
        self.assertTrue(interfaccia.da_rivedere("ga"))

    def test_codice_os_non_copre_il_modulo_os(self):
        """Il file dell'osseto si chiama os.py: caricarlo non deve rompere vb.interfaccia.os (os.environ)."""
        import os
        interfaccia._file_testi("os")
        self.assertIs(interfaccia.os, os)
        self.assertTrue(interfaccia._file_testi("os"))

    def test_codici_di_windows(self):
        for nome, atteso in (("it_it", "it"), ("nb_no", "no"), ("nn_no", "nn"), ("zh_hk", "yue"), ("zh_cn", "zh"),
                             ("he_il", "he"), ("jv_id", "jw"), ("fil_ph", "tl"), ("pt_br", "pt"),
                             ("zh_tw", "zh_tw"), ("pt_pt", "pt_pt")):
            self.assertEqual(interfaccia.codice_da_windows(nome), atteso, nome)

    def test_affidabilita_dichiarata(self):
        self.assertFalse(interfaccia.da_rivedere("it"))
        self.assertFalse(interfaccia.da_rivedere("de"))
        self.assertTrue(interfaccia.da_rivedere("haw"))
        self.assertTrue(interfaccia.AFFIDABILI <= set(interfaccia.LINGUE_INTERFACCIA))

    def test_ogni_lingua_ha_il_suo_nome_e_un_file(self):
        mancanti = set(interfaccia.LINGUE_INTERFACCIA) - {"it"} - set(file_lingue())
        self.assertEqual(mancanti, set(), "lingue dell'interfaccia senza file di traduzione")


class TestScrittureEDirezione(unittest.TestCase):
    def test_da_destra_le_scritture_arabe_ed_ebraiche(self):
        vecchia = interfaccia.lingua()
        da_destra = {"ar", "ur", "fa", "ps", "sd", "he", "yi", "ug", "ckb", "ks", "skr", "dv"}
        try:
            for codice in interfaccia.LINGUE_INTERFACCIA:
                interfaccia.imposta(codice)
                self.assertEqual(interfaccia.da_destra(), codice in da_destra, codice)
        finally:
            interfaccia.imposta(vecchia)

    def test_caratteri_per_le_scritture(self):
        from vb import tema
        vecchia = interfaccia.lingua()
        try:
            # Caratteri di serie in Windows 10/11; copertura di ogni scrittura controllata su Windows 11 (12 dic 2026).
            for codice, atteso in (("ja", "Yu Gothic UI"), ("hi", "Nirmala UI"), ("zh", "Microsoft YaHei UI"),
                                   ("de", "Segoe UI"), ("yue", "Microsoft JhengHei UI"), ("gu", "Nirmala UI"),
                                   ("si", "Nirmala UI"), ("th", "Leelawadee UI"), ("lo", "Leelawadee UI"),
                                   ("km", "Leelawadee UI"), ("my", "Myanmar Text"), ("am", "Ebrima"),
                                   ("bo", "Microsoft Himalaya"), ("he", "Segoe UI"), ("ka", "Segoe UI"),
                                   ("hy", "Segoe UI"), ("fa", "Segoe UI"),
                                   # Lingue solo menu: caratteri di serie, copertura NON ancora controllata su Windows.
                                   ("or", "Nirmala UI"), ("sat", "Nirmala UI"), ("mni", "Nirmala UI"),
                                   ("dz", "Microsoft Himalaya"), ("ti", "Ebrima"), ("zgh", "Ebrima"),
                                   ("iu", "Gadugi"), ("chr", "Gadugi"), ("dv", "MV Boli"),
                                   ("zh_tw", "Microsoft JhengHei UI")):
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

    def test_inglese_completo(self):
        """L'inglese è il ripiego di tutte le altre lingue: deve tradurre ogni testo."""
        mancano = interfaccia.testi_mancanti("en", self.chiavi)
        self.assertEqual(mancano[:5], [], f"en: {len(mancano)} testi senza traduzione")

    def test_testi_mancanti_per_lingua(self):
        """Un testo nuovo non ancora tradotto esce in inglese: si tollera (si traduce dopo, vedi
        tools/testi_mancanti.py) finché è poco. Oltre il 5% il file è da rifare o non è stato aggiornato."""
        troppi = {}
        for codice in file_lingue():
            mancano = interfaccia.testi_mancanti(codice, self.chiavi)
            if len(mancano) > 0.05 * len(self.chiavi):
                troppi[codice] = len(mancano)
            elif mancano:
                print(f"\n[{codice}] {len(mancano)} testi ancora in inglese: {mancano[:3]}")
        self.assertEqual(troppi, {}, "lingue con troppi testi non tradotti (python tools/testi_mancanti.py)")

    def test_file_coerenti(self):
        for codice in file_lingue():
            with self.subTest(lingua=codice):
                testi = interfaccia._file_testi(codice)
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
                    if "Configura Call Bridge Translator" in italiano:
                        self.assertIn("Configura Call Bridge Translator", tradotto,
                                      f"{codice}: «Configura Call Bridge Translator» è il nome nel menu Start: resta così")

    def test_ogni_testo_si_formatta(self):
        for codice in file_lingue():
            testi = interfaccia._file_testi(codice)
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


def misurabili() -> list[str]:
    """Le lingue la cui scrittura qui si può misurare con un carattere vero. Su Linux (il cloud) chiede a fontconfig:
    una scrittura che ha solo Unifont, FreeSerif o FreeMono darebbe larghezze che su Windows non esistono (gujarati,
    telugu, khmer, birmano, tibetano…): quelle vanno guardate su Windows. Su Windows si misurano tutte."""
    import shutil
    import subprocess
    if not shutil.which("fc-list"):
        return list(interfaccia.LINGUE_INTERFACCIA)
    codici_fc = {"jw": "jv", "yue": "zh-hk"}
    buone = []
    for codice in interfaccia.LINGUE_INTERFACCIA:
        uscita = subprocess.run(["fc-list", f":lang={codici_fc.get(codice, codice)}", "family"],
                                capture_output=True, text=True).stdout
        famiglie = {riga.split(",")[0] for riga in uscita.splitlines() if riga.strip()}
        if famiglie - {"Unifont", "Unifont CSUR", "Unifont Upper", "Unifont Sample", "Unifont\\-JP", "FreeSerif",
                       "FreeMono"}:
            buone.append(codice)
    return buone


class TestBarraNelleLingue(unittest.TestCase):
    """Con tutti i comandi visibili la testata della barra (760 px) deve starci in ogni lingua che qui si può
    misurare. Dalla 1.13 la scritta della fase (e se serve il distintivo del modo) si accorcia con «…»."""

    def test_testata_ci_sta(self):
        from vb import qt_senza_schermo
        qt_senza_schermo.prepara(forza=True)
        from PySide6.QtWidgets import QApplication
        from vb.barra_sottotitoli import BarraSottotitoli
        from vb.impostazioni import Impostazioni
        from vb.ponte_segnali_qt import PonteEventi
        app = QApplication.instance() or QApplication([])
        vecchia = interfaccia.lingua()
        try:
            for codice in misurabili():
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


class TestCentoLingue(unittest.TestCase):
    """1.13: interfaccia in tutte le lingue di Whisper. Percorso dell'utente: sceglie la lingua nella tendina."""

    @classmethod
    def setUpClass(cls):
        from vb import qt_senza_schermo
        qt_senza_schermo.prepara(forza=True)
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_nota_da_rivedere_sotto_la_tendina(self):
        from vb.finestra_impostazioni import FinestraImpostazioni
        from vb.impostazioni import Impostazioni
        vecchia = interfaccia.lingua()
        try:
            interfaccia.imposta("de")
            f = FinestraImpostazioni(Impostazioni(lingua_interfaccia="de"))
            self.assertTrue(f.nota_lingua_da_rivedere.isHidden(), "tedesco: niente nota")
            f.lingua_interfaccia.scegli("haw")   # cambio a caldo: la finestra si ricostruisce altrove, qui la nota
            f._aggiorna_nota_lingua_interfaccia()
            self.assertFalse(f.nota_lingua_da_rivedere.isHidden(), "hawaiano: nota «da rivedere»")
            f.close()
        finally:
            interfaccia.imposta(vecchia)

    def test_lingue_solo_menu_nella_tendina(self):
        """Il titolo del gruppo «solo menu» non si sceglie; scegliendo una di quelle lingue compare la nota."""
        from vb.finestra_impostazioni import FinestraImpostazioni
        from vb.impostazioni import Impostazioni
        vecchia = interfaccia.lingua()
        try:
            interfaccia.imposta("de")
            f = FinestraImpostazioni(Impostazioni(lingua_interfaccia="de"))
            tendina = f.lingua_interfaccia
            self.assertFalse(tendina.abilitata(interfaccia.SOLO_MENU_INTESTAZIONE), "il titolo non si sceglie")
            self.assertTrue(tendina.abilitata("ga"))
            self.assertTrue(f.nota_lingua_solo_menu.isHidden(), "tedesco: riconosciuto nelle call")
            tendina.scegli("ga")
            f._aggiorna_nota_lingua_interfaccia()
            self.assertFalse(f.nota_lingua_solo_menu.isHidden(), "irlandese: solo menu")
            tendina.scegli("zh_tw")
            f._aggiorna_nota_lingua_interfaccia()
            self.assertTrue(f.nota_lingua_solo_menu.isHidden(), "cinese di Taiwan: il cinese si riconosce")
            f.close()
        finally:
            interfaccia.imposta(vecchia)

    def test_fase_accorciata_quando_non_ci_sta(self):
        from vb.barra_sottotitoli import BarraSottotitoli
        from vb.impostazioni import Impostazioni
        from vb.ponte_segnali_qt import PonteEventi
        vecchia = interfaccia.lingua()
        try:
            interfaccia.imposta("it")
            b = BarraSottotitoli(Impostazioni(barra_nascosti=[], resoconto_call=True), PonteEventi())
            b.show()
            self.app.processEvents()
            b.imposta_fase("traduzione")
            self.assertEqual(b.etichetta_fase.text(), "Traduco…", "in italiano c'è posto: testo intero")
            b.close()
            interfaccia.imposta("mg")   # malgascio: parole lunghe, la testata non ci stava (prova nel cloud)
            b = BarraSottotitoli(Impostazioni(barra_nascosti=[], resoconto_call=True), PonteEventi())
            b.show()
            self.app.processEvents()
            b.imposta_fase("traduzione")
            intero = t("Traduco…")
            if b.etichetta_fase.text() != intero:
                self.assertTrue(b.etichetta_fase.text().endswith("…"))
                self.assertEqual(b.etichetta_fase.toolTip(), intero, "il testo intero resta nel suggerimento")
            margini = b._colonna.contentsMargins()
            larghezza = b.testata.minimumSize().width() + margini.left() + margini.right()
            self.assertLessEqual(larghezza, BarraSottotitoli.LARGHEZZA)
            b.close()
        finally:
            interfaccia.imposta(vecchia)


    def test_fase_e_distintivo_misurati_senza_limiti_vecchi(self):
        """Malese: si accorciano fase e distintivo. Rifare il calcolo (ogni nuovo tempo sulla barra) deve dare
        sempre la stessa larghezza: prima si misurava col distintivo ancora limitato e la testata usciva di 6 px
        a un giro sì e uno no (revisione della PR 14)."""
        from vb.barra_sottotitoli import BarraSottotitoli
        from vb.impostazioni import Impostazioni
        from vb.ponte_segnali_qt import PonteEventi
        vecchia = interfaccia.lingua()
        try:
            interfaccia.imposta("ms")
            b = BarraSottotitoli(Impostazioni(barra_nascosti=[], resoconto_call=True), PonteEventi())
            b.show()
            self.app.processEvents()
            b.imposta_fase("traduzione")
            margini = b._colonna.contentsMargins()
            for _ in range(3):
                b._adatta_fase()
                self.app.processEvents()
                larghezza = b.testata.minimumSize().width() + margini.left() + margini.right()
                self.assertLessEqual(larghezza, BarraSottotitoli.LARGHEZZA)
            b.close()
        finally:
            interfaccia.imposta(vecchia)


class TestDocumentazioneLingue(unittest.TestCase):
    def test_tabella_aggiornata(self):
        from tabella_lingue_interfaccia import FILE, tabella
        self.assertEqual(FILE.read_text(encoding="utf-8"), tabella(),
                         "docs/INTERFACE-LANGUAGES.md non aggiornato: python tools/tabella_lingue_interfaccia.py")

    def test_readme_dice_i_numeri_giusti(self):
        affidabili = len(interfaccia.AFFIDABILI)
        da_rivedere = len(interfaccia.LINGUE_INTERFACCIA) - affidabili
        testo = (RADICE / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"Interface in {len(interfaccia.LINGUE_INTERFACCIA)} languages", testo)
        self.assertIn(f"{affidabili} of them are rated reliable; the other {da_rivedere}", testo)
        solo_menu = len(interfaccia.SOLO_MENU)
        self.assertIn(f"{len(interfaccia.LINGUE_INTERFACCIA) - solo_menu} of them are languages Call Bridge Translator can also "
                      f"recognise in calls", testo)
        self.assertIn(f"The other {solo_menu} are **menus only**", testo)
