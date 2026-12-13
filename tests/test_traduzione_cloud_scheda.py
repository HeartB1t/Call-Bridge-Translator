"""Impostazioni, Motori: scegliendo un traduttore cloud la scheda cambia davvero (richiesta a voce, 13 dic).

- Con Ollama: modello e indirizzo di Ollama. Con un servizio cloud quei campi spariscono e compaiono la chiave, il
  modello del servizio (Claude e OpenAI) e cosa resta sul PC e cosa esce.
- Il modello si legge con la tua chiave (Aggiorna), mai in «solo locale» e mai senza chiave; il predefinito è il
  più veloce per il tempo reale. Salva lo rende definitivo; la fabbrica lo passa al traduttore."""
import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vb import impostazioni as imp_mod  # noqa: E402
from vb.impostazioni import Impostazioni, modello_cloud  # noqa: E402


class TestModelloNelleImpostazioni(unittest.TestCase):
    def test_predefiniti_e_scelti(self):
        self.assertEqual(modello_cloud(Impostazioni(), "claude"), imp_mod.MODELLO_CLAUDE)
        self.assertEqual(modello_cloud(Impostazioni(), "openai"), "gpt-5-mini")
        self.assertEqual(modello_cloud(Impostazioni(modelli_cloud={"openai": "gpt-5.5"}), "openai"), "gpt-5.5")
        self.assertEqual(modello_cloud(Impostazioni(), "deepl"), "")

    def test_valori_strani_tolti_al_caricamento(self):
        with tempfile.TemporaryDirectory() as cartella, mock.patch.dict(os.environ, {"APPDATA": cartella}):
            imp_mod.percorso_file().write_text(json.dumps({"modelli_cloud": {
                "openai": "gpt-5.5", "claude": "a b/../c", "deepl": "x", "google": 3}}), encoding="utf-8")
            self.assertEqual(imp_mod.carica().modelli_cloud, {"openai": "gpt-5.5"})
            imp_mod.percorso_file().write_text(json.dumps({"modelli_cloud": "gpt"}), encoding="utf-8")
            self.assertEqual(imp_mod.carica().modelli_cloud, {})

    def test_la_fabbrica_passa_il_modello(self):
        from vb.fabbrica_motori import _traduttore_cloud
        self.assertEqual(_traduttore_cloud("openai", "k", "", "gpt-5.5").modello, "gpt-5.5")
        self.assertEqual(_traduttore_cloud("openai", "k", "").modello, "gpt-5-mini")


class _Risposta:
    def __init__(self, dati):
        self.dati = json.dumps(dati).encode()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, n=-1):
        return self.dati


class TestElencoModelli(unittest.TestCase):
    def leggi(self, motore, dati):
        from vb import traduttori_cloud as tc
        chieste = []

        class Apri:
            def open(self, richiesta, timeout=None):
                chieste.append(richiesta)
                return _Risposta(dati)
        with mock.patch.object(tc.urllib.request, "build_opener", return_value=Apri()):
            return tc.elenco_modelli_cloud(motore, "chiave-di-prova"), chieste

    def test_openai_solo_modelli_di_testo(self):
        nomi, chieste = self.leggi("openai", {"data": [{"id": i} for i in (
            "gpt-5-mini", "gpt-5.5", "gpt-4o-audio-preview", "gpt-realtime", "gpt-image-1", "whisper-1",
            "text-embedding-3-large", "o3")]})
        self.assertEqual(nomi, ["gpt-5-mini", "gpt-5.5"])
        self.assertEqual(chieste[0].full_url, "https://api.openai.com/v1/models")
        self.assertEqual(chieste[0].get_header("Authorization"), "Bearer chiave-di-prova")
        self.assertNotIn("chiave", chieste[0].full_url)

    def test_claude(self):
        nomi, chieste = self.leggi("claude", {"data": [{"id": "claude-haiku-5-5"}, {"id": "claude-opus-5-5"},
                                                        {"id": "altro"}]})
        self.assertEqual(nomi, ["claude-haiku-5-5", "claude-opus-5-5"])
        self.assertTrue(chieste[0].full_url.startswith("https://api.anthropic.com/v1/models"))
        self.assertEqual(chieste[0].get_header("X-api-key"), "chiave-di-prova")

    def test_risposta_strana(self):
        with self.assertRaises(ValueError):
            self.leggi("openai", {"errore": 1})


class TestScheda(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from vb import qt_senza_schermo
        qt_senza_schermo.prepara()
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        cartella = tempfile.TemporaryDirectory()
        self.addCleanup(cartella.cleanup)
        ambiente = mock.patch.dict(os.environ, {"APPDATA": cartella.name, "VB_SENZA_DISPOSITIVI": "1"})
        ambiente.start()
        self.addCleanup(ambiente.stop)

    def apri(self, imp):
        from vb.finestra_impostazioni import FinestraImpostazioni
        f = FinestraImpostazioni(imp)
        self.addCleanup(f.deleteLater)
        return f

    def gira(self, finche, secondi=3.0):
        fine = time.monotonic() + secondi
        while time.monotonic() < fine:
            self.app.processEvents()
            if finche():
                return True
            time.sleep(0.01)
        return False

    def test_la_scheda_cambia_col_servizio(self):
        f = self.apri(Impostazioni(solo_locale=False))
        visibile = lambda w: not w.isHidden()   # noqa: E731
        self.assertTrue(visibile(f.indirizzo_ollama) and visibile(f.modello_ollama.parentWidget()))
        self.assertFalse(visibile(f._riga_chiave_cloud) or visibile(f._riga_modello_cloud))
        f.motore_traduzione.scegli("openai")
        self.assertFalse(visibile(f.indirizzo_ollama) or visibile(f.modello_ollama.parentWidget()))
        self.assertTrue(visibile(f._riga_chiave_cloud) and visibile(f._riga_modello_cloud))
        self.assertTrue(visibile(f.nota_cosa_esce))
        self.assertIn("Whisper", f.nota_cosa_esce.text())
        self.assertEqual(f.pulsante_chiave_cloud.text(), "Chiave OpenAI…")
        self.assertEqual(f.modello_cloud_scritto(), "gpt-5-mini")
        f.motore_traduzione.scegli("deepl")
        self.assertTrue(visibile(f._riga_chiave_cloud))
        self.assertFalse(visibile(f._riga_modello_cloud), "DeepL non ha modelli da scegliere")
        f.motore_traduzione.scegli("ollama")
        self.assertTrue(visibile(f.indirizzo_ollama))
        self.assertFalse(visibile(f._riga_chiave_cloud))

    def test_modello_scelto_si_salva_e_si_ritrova(self):
        f = self.apri(Impostazioni(solo_locale=False, motore_traduzione="claude",
                                   modelli_cloud={"claude": "claude-sonnet-5-5"}))
        self.assertEqual(f.modello_cloud_scritto(), "claude-sonnet-5-5")
        f.motore_traduzione.scegli("openai")
        self.assertEqual(f.modello_cloud_scritto(), "gpt-5-mini")
        f.modello_cloud.setEditText("gpt-5.5")
        f.motore_traduzione.scegli("claude")
        self.assertEqual(f.modello_cloud_scritto(), "claude-sonnet-5-5")
        f.modello_cloud.setCurrentIndex(0)   # il consigliato
        self.assertEqual(f.impostazioni_correnti().modelli_cloud, {"openai": "gpt-5.5"})

    def test_elenco_letto_con_la_chiave(self):
        f = self.apri(Impostazioni(solo_locale=False, motore_traduzione="openai"))
        with mock.patch("vb.finestra_impostazioni.leggi_chiave", return_value="k"), \
                mock.patch("vb.traduttori_cloud.elenco_modelli_cloud",
                           return_value=["gpt-5-mini", "gpt-5.5"]) as elenco:
            f.cerca_modelli_cloud()
            self.assertTrue(self.gira(lambda: f.pulsante_aggiorna_cloud.isEnabled()))
        elenco.assert_called_once_with("openai", "k")
        self.assertEqual([f.modello_cloud.itemData(i) for i in range(f.modello_cloud.count())],
                         ["gpt-5-mini", "gpt-5.5"])
        self.assertIn("consigliato", f.modello_cloud.itemText(0))
        self.assertIn("2", f.stato_modello_cloud.text())

    def test_niente_richiesta_in_solo_locale_o_senza_chiave(self):
        f = self.apri(Impostazioni(solo_locale=False, motore_traduzione="openai"))
        with mock.patch("vb.traduttori_cloud.elenco_modelli_cloud") as elenco, \
                mock.patch("vb.finestra_impostazioni.leggi_chiave", return_value=""):
            f.cerca_modelli_cloud()
            self.assertIn("chiave", f.stato_modello_cloud.text())
            f.solo_locale.setChecked(True)
            f.cerca_modelli_cloud()
        elenco.assert_not_called()


if __name__ == "__main__":
    unittest.main()
