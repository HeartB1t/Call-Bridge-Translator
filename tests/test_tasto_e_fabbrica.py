import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["APPDATA"] = tempfile.mkdtemp()

from vb import fabbrica_motori  # noqa: E402
from vb.impostazioni import Impostazioni  # noqa: E402
from vb.sintesi_vocale_motori import SintesiElevenLabs, SintesiPiper, SintesiSistema  # noqa: E402
from vb.tasto_push_to_talk import StatoCombinazione, interpreta_combinazione, nome_tasto  # noqa: E402
from vb.traduzione_motori import TraduttoreClaude, TraduttoreOllama  # noqa: E402


class TestTasto(unittest.TestCase):
    def test_interpreta(self):
        self.assertEqual(interpreta_combinazione("Ctrl+Space"), {"ctrl", "space"})
        self.assertEqual(interpreta_combinazione("F8"), {"f8"})
        self.assertEqual(interpreta_combinazione("Ctrl+Alt+P"), {"ctrl", "alt", "p"})

    def test_nomi_pynput(self):
        self.assertEqual(nome_tasto(SimpleNamespace(name="ctrl_r")), "ctrl")
        self.assertEqual(nome_tasto(SimpleNamespace(name="f8")), "f8")
        self.assertEqual(nome_tasto(SimpleNamespace(char="\x10")), "p")
        self.assertEqual(nome_tasto(SimpleNamespace(char="P")), "p")

    def test_combinazione_premi_rilascia(self):
        eventi = []
        s = StatoCombinazione(interpreta_combinazione("Ctrl+Space"), eventi.append)
        s.premi("ctrl")
        self.assertEqual(eventi, [])
        s.premi("space")
        s.premi("space")  # autorepeat della tastiera: nessun doppio avvio
        self.assertEqual(eventi, [True])
        s.rilascia("ctrl")
        self.assertEqual(eventi, [True, False])
        s.rilascia("space")
        self.assertEqual(eventi, [True, False])

    def test_tasto_estraneo_non_interrompe(self):
        eventi = []
        s = StatoCombinazione(interpreta_combinazione("F8"), eventi.append)
        s.premi("f8")
        s.premi("a")
        s.rilascia("a")
        self.assertEqual(eventi, [True])


def chiavi(**valori):
    return mock.patch.object(fabbrica_motori, "leggi_chiave", side_effect=lambda s: valori.get(s))


class TestFabbrica(unittest.TestCase):
    def test_predefinito_tutto_locale(self):
        m = fabbrica_motori.costruisci(Impostazioni())
        self.assertIsInstance(m.traduttore, TraduttoreOllama)
        self.assertFalse(getattr(m.sintesi, "cloud", False))
        self.assertTrue(any("Piper" in a for a in m.avvisi))

    def test_solo_locale_blocca_claude_anche_con_chiave(self):
        with chiavi(anthropic="sk-ant-xxx"):
            m = fabbrica_motori.costruisci(Impostazioni(motore_traduzione="claude", solo_locale=True))
        self.assertIsInstance(m.traduttore, TraduttoreOllama)

    def test_claude_con_chiave_e_cloud_permesso(self):
        with chiavi(anthropic="sk-ant-xxx"):
            m = fabbrica_motori.costruisci(Impostazioni(motore_traduzione="claude", solo_locale=False))
        self.assertIsInstance(m.traduttore, TraduttoreClaude)
        self.assertTrue(m.traduttore.cloud)

    def test_claude_senza_chiave_ripiega(self):
        with chiavi():
            m = fabbrica_motori.costruisci(Impostazioni(motore_traduzione="claude", solo_locale=False))
        self.assertIsInstance(m.traduttore, TraduttoreOllama)
        self.assertTrue(any("Chiave Claude" in a for a in m.avvisi))

    def test_clone_cloud_richiede_consenso(self):
        with chiavi(elevenlabs="k"):
            m = fabbrica_motori.costruisci(Impostazioni(motore_voce="clone_cloud", solo_locale=False,
                                                        voce_elevenlabs="v1", consenso_clonazione=False))
        self.assertNotIsInstance(m.sintesi, SintesiElevenLabs)
        with chiavi(elevenlabs="k"):
            m = fabbrica_motori.costruisci(Impostazioni(motore_voce="clone_cloud", solo_locale=False,
                                                        voce_elevenlabs="v1", consenso_clonazione=True))
        self.assertIsInstance(m.sintesi, SintesiElevenLabs)

    def test_clone_cloud_bloccato_in_solo_locale(self):
        with chiavi(elevenlabs="k"):
            m = fabbrica_motori.costruisci(Impostazioni(motore_voce="clone_cloud", voce_elevenlabs="v1",
                                                        consenso_clonazione=True, solo_locale=True))
        self.assertNotIsInstance(m.sintesi, SintesiElevenLabs)

    def test_piper_con_voce_presente_e_integra(self):
        with tempfile.TemporaryDirectory() as d:
            onnx = os.path.join(d, "en_US-test-medium.onnx")
            for nome, dati in ((onnx, b"pesi"), (onnx + ".json", b"{}")):
                with open(nome, "wb") as f:
                    f.write(dati)
            m = fabbrica_motori.costruisci(Impostazioni(voce_piper_en=onnx))
            self.assertIsInstance(m.sintesi, SintesiPiper)
            self.assertIsInstance(m.sintesi_riserva, SintesiSistema)
            with open(onnx, "ab") as f:
                f.write(b"manomesso")
            m = fabbrica_motori.costruisci(Impostazioni(voce_piper_en=onnx))
            self.assertNotIsInstance(m.sintesi, SintesiPiper)
            self.assertTrue(any("alterati" in a for a in m.avvisi))

    def test_glossario_nel_mascheratore(self):
        from vb.impostazioni import percorso_glossario
        # un glossario scritto dall'utente (quello di partenza è generale e vuoto)
        percorso_glossario().write_text("EDR\nCrowdStrike = crowd strike\n!ProgettoRiservato\n", encoding="utf-8")
        m = fabbrica_motori.costruisci(Impostazioni())
        esito = m.mascheratore.maschera("CrowdStrike su 10.0.0.1 e ProgettoRiservato")
        self.assertIn("CrowdStrike", esito.testo)
        self.assertNotIn("10.0.0.1", esito.testo)
        self.assertNotIn("ProgettoRiservato", esito.testo)
        self.assertIn("EDR", m.riconoscitore.glossario.prompt_whisper())


if __name__ == "__main__":
    unittest.main()


class TestVoceScaricataPerLaLingua(unittest.TestCase):
    """Prova 1.11.97: it->fr senza voce francese, nella call non usciva niente."""

    def test_scarica_la_voce_della_lingua_della_call(self):
        import tempfile
        from pathlib import Path
        from unittest import mock
        from vb import impostazioni as imp_mod
        with tempfile.TemporaryDirectory() as d:
            cartella = Path(d)
            onnx = cartella / "voci" / "fr_FR-siwis-medium.onnx"

            def scarica(voce, dove):
                onnx.parent.mkdir(parents=True, exist_ok=True)
                onnx.write_bytes(b"x")
                onnx.with_name(onnx.name + ".json").write_text("{}")
                return onnx

            with mock.patch.object(imp_mod, "cartella_dati", return_value=cartella), \
                    mock.patch.object(imp_mod, "percorso_file", return_value=cartella / "impostazioni.json"), \
                    mock.patch("vb.scaricamento.scarica_voce_piper", side_effect=scarica) as finto, \
                    mock.patch("vb.scaricamento.voce_piper_per", return_value="fr_FR-siwis-medium"):
                avvisi: list[str] = []
                percorso = fabbrica_motori.assicura_voce("fr", avvisi)
                self.assertEqual(percorso, str(onnx))
                self.assertEqual(avvisi, [])
                finto.assert_called_once()
                self.assertEqual(imp_mod.carica().voci_piper["fr"], str(onnx), "salvata per le volte dopo")

    def test_lingua_senza_voce_niente_scaricamento(self):
        from unittest import mock
        with mock.patch("vb.scaricamento.voce_piper_per", return_value=None):
            self.assertEqual(fabbrica_motori.assicura_voce("ja", []), "")

    def test_giapponese_senza_voce_locale(self):
        from vb.scaricamento import voce_piper_per
        self.assertIsNone(voce_piper_per("ja"), "serve pyopenjtalk, che non c'è")
