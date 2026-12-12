"""1.10: tutte le lingue di Whisper, a livelli dichiarati."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("APPDATA", tempfile.mkdtemp())

from vb import lingue, scaricamento  # noqa: E402
from vb.impostazioni import LINGUE, Impostazioni  # noqa: E402
from vb.sintesi_vocale_motori import SintesiPiper, VoceAssente, voce_windows_per  # noqa: E402
from vb.traduzione_motori import istruzioni_interprete  # noqa: E402
from vb.verifica_cifre_date import confronta  # noqa: E402


class TestCatalogo(unittest.TestCase):
    def test_tutte_le_lingue_di_whisper(self):
        try:
            from faster_whisper.tokenizer import _LANGUAGE_CODES
        except ImportError:
            self.skipTest("faster-whisper non installato")
        self.assertEqual(set(LINGUE), set(_LANGUAGE_CODES))

    def test_prime_le_lingue_complete(self):
        self.assertEqual(list(LINGUE)[:6], list(lingue.PRIME))
        for codice in lingue.PRIME:
            self.assertEqual(lingue.livello(codice).chiave, "completo", codice)

    def test_livelli_onesti(self):
        self.assertEqual(lingue.livello("ko").chiave, "voce")
        self.assertIn("controllo cifre e date", lingue.livello("ko").mancano)
        self.assertEqual(lingue.livello("ja").chiave, "sottotitoli", "senza pyopenjtalk niente voce giapponese")

    def test_sperimentali_sotto_soglia_o_non_misurate(self):
        for c in ("it", "en", "fr", "de", "es"):
            self.assertFalse(lingue.sperimentale(c), c)
        for c in ("pt", "zh", "ja", "ko"):
            self.assertTrue(lingue.sperimentale(c), c)
        self.assertEqual(lingue.nome_in_elenco("pt"), "Portoghese (sperimentale)")
        self.assertIn("Sperimentale: Portoghese", lingue.descrivi_coppia("it", "pt"))
        self.assertEqual(lingue.livello("haw").chiave, "sottotitoli")
        self.assertEqual(set(lingue.livello("haw").mancano), {"voce locale", "controllo cifre e date"})

    def test_ogni_voce_offerta_ha_le_impronte(self):
        for codice, voce in scaricamento.VOCI_PIPER.items():
            self.assertIn(codice, LINGUE)
            self.assertEqual(scaricamento.voce_piper_per(codice), voce)
            for estensione in (".onnx", ".onnx.json"):
                self.assertRegex(scaricamento.IMPRONTE_VOCI[voce + estensione], r"^[0-9a-f]{64}$")

    def test_descrizione_della_coppia(self):
        self.assertIn("completo", lingue.descrivi_coppia("it", "en"))
        testo = lingue.descrivi_coppia("it", "haw")
        self.assertIn("nessuna voce locale per Hawaiano", testo)
        self.assertIn("Controllo di cifre e date spento", testo)
        self.assertIn("Sperimentale: Hawaiano", testo)
        self.assertNotIn("Controllo", lingue.descrivi_coppia("fr", "de"))

    def test_istruzioni_al_traduttore_col_nome_inglese(self):
        self.assertIn("from Japanese to Italian", istruzioni_interprete("ja", "it"))

    def test_lingua_sconosciuta_nel_file_torna_quella_predefinita(self):
        from vb import impostazioni as imp_mod
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"APPDATA": d}):
            imp_mod.percorso_file().write_text('{"mia_lingua": "klingon", "lingua_interlocutore": "ja",'
                                               ' "voci_piper": "rotto"}', encoding="utf-8")
            imp = imp_mod.carica()
        self.assertEqual((imp.mia_lingua, imp.lingua_interlocutore, imp.voci_piper), ("it", "ja", {}))

    def test_percorsi_voci(self):
        imp = Impostazioni(voce_piper_en="en.onnx", voci_piper={"fr": "fr.onnx", "de": "", 3: "x"})
        self.assertEqual(imp.percorsi_voci(), {"fr": "fr.onnx", "en": "en.onnx"})


class TestCifreAltreLingue(unittest.TestCase):
    def ok(self, o, lo, t, lt):
        return confronta(o, lo, t, lt).ok

    def test_giusti(self):
        for caso in (("Redémarrez trois serveurs avant 15h30", "fr", "Restart three servers before 3:30 PM", "en"),
                     ("Le 1er décembre, dix-sept postes", "fr", "On December 1st, seventeen workstations", "en"),
                     ("Ich brauche zwei Server bis Montag um 15 Uhr", "de", "I need two servers by Monday at 3 PM", "en"),
                     ("Necesito dos servidores el lunes a las 15", "es", "Ho bisogno di due server lunedì alle 15", "it"),
                     ("Reinicie três servidores na segunda-feira às 15h", "pt", "Restart three servers on Monday at 3 PM", "en"),
                     ("Es kostet 1.000 Euro", "de", "It costs 1,000 euros", "en"),
                     ("un ordinateur neuf", "fr", "a new computer", "en")):
            self.assertTrue(self.ok(*caso), caso[0])

    def test_sbagliati(self):
        self.assertFalse(self.ok("Redémarrez trois serveurs", "fr", "Restart four servers", "en"))
        self.assertFalse(self.ok("Mardi 3 mai", "fr", "Tuesday June 3", "en"))
        self.assertFalse(self.ok("bis Freitag", "de", "by Thursday", "en"))

    def test_mai_italiano_non_e_maggio(self):
        self.assertTrue(self.ok("Non succede mai", "it", "It never happens", "en"))

    def test_coppie_non_verificabili(self):
        self.assertTrue(lingue.cifre_verificabili("fr", "en"))
        self.assertFalse(lingue.cifre_verificabili("ja", "en"))


class TestVoci(unittest.TestCase):
    def test_piper_senza_voce_e_voce_assente(self):
        with self.assertRaises(VoceAssente):
            SintesiPiper({"it": ""}).sintetizza("ciao", "ja")

    def test_voce_di_windows_per_lingua(self):
        self.assertTrue(voce_windows_per("Microsoft Hortense Desktop - French", None, "fr"))
        self.assertTrue(voce_windows_per("Microsoft Elsa Desktop", None, "it"))
        self.assertTrue(voce_windows_per("Voce X", [b"\x05de-DE"], "de"))
        self.assertFalse(voce_windows_per("Microsoft Zira Desktop - English (United States)", None, "fr"))


if __name__ == "__main__":
    unittest.main()
