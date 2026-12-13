"""Prova 1.12.5: il Salva riavvia la catena audio solo se cambia qualcosa che la riguarda, e all'avvio Ollama legge
già istruzioni ed esempi (la prima frase non aspetta)."""
import os
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication  # noqa: E402

import voice_bridge  # noqa: E402
from vb import impostazioni as imp_mod  # noqa: E402
from vb.interprete_cuffie import MUTO  # noqa: E402
from vb.ponte_segnali_qt import PonteEventi  # noqa: E402
from vb.traduzione_motori import TraduttoreOllama  # noqa: E402

APP = QApplication.instance() or QApplication([])


class PipelineFinta:
    def __init__(self, imp):
        self.imp = imp

    def trattenute(self):
        return []


class TestServeRiavvio(unittest.TestCase):
    def test_solo_aspetto(self):
        prima = imp_mod.Impostazioni()
        for nome, valore in (("lingua_interfaccia", "ja"), ("opacita", 60), ("dimensione_testo", 20),
                             ("mostra_originale", False), ("mostra_tempi", True), ("barra_nascosti", []),
                             ("nascondi_in_condivisione", False)):
            dopo = imp_mod.Impostazioni(**{nome: valore})
            self.assertFalse(imp_mod.serve_riavvio(prima, dopo), nome)

    def test_catena(self):
        prima = imp_mod.Impostazioni()
        for nome, valore in (("modello_whisper", "small"), ("lingua_interlocutore", "fr"), ("solo_locale", False),
                             ("microfono", "altro"), ("sottotitoli_provvisori", "no"), ("motore_voce", "elevenlabs")):
            self.assertTrue(imp_mod.serve_riavvio(prima, imp_mod.Impostazioni(**{nome: valore})), nome)


class TestSalvate(unittest.TestCase):
    def setUp(self):
        self.c = voice_bridge.Controllore(PonteEventi())
        self.avvii = []
        self.c.avvia = lambda imp: (self.avvii.append(imp), setattr(self.c, "_in_uso", imp_mod.Impostazioni(**imp_mod.asdict(imp))))
        partenza = imp_mod.Impostazioni()
        self.c.avvia(partenza)
        self.avvii.clear()
        self.c.pipeline = PipelineFinta(partenza)

    def tearDown(self):
        MUTO.clear()

    def test_lingua_interfaccia_non_riavvia(self):
        self.c.salvate(imp_mod.Impostazioni(lingua_interfaccia="en", dimensione_testo=18))
        self.assertEqual(self.avvii, [])

    def test_motore_riavvia(self):
        self.c.salvate(imp_mod.Impostazioni(modello_whisper="small"))
        self.assertEqual(len(self.avvii), 1)

    def test_senza_catena_riavvia(self):
        self.c.pipeline = None   # avvio fallito: Salva è anche il modo di riprovare
        self.c.salvate(imp_mod.Impostazioni(lingua_interfaccia="en"))
        self.assertEqual(len(self.avvii), 1)

    def test_interruttori_della_barra_valgono_nel_confronto(self):
        self.c.imposta_lingue("en", "it")
        self.c.imposta_voce_diretta(True)
        self.c.salvate(imp_mod.Impostazioni(mia_lingua="en", lingua_interlocutore="it", voce_diretta=True,
                                            lingua_interfaccia="de"))
        self.assertEqual(self.avvii, [])

    def test_muto_subito_senza_riavvio(self):
        self.c.salvate(imp_mod.Impostazioni(muto=True))
        self.assertTrue(MUTO.is_set())
        self.assertEqual(self.avvii, [])

    def test_impostazioni_collegate_a_salvate(self):
        sorgente = Path(voice_bridge.__file__).read_text(encoding="utf-8")
        self.assertIn("f.salvate.connect(self.controllore.salvate)", sorgente)
        self.assertNotIn("f.salvate.connect(self.controllore.avvia)", sorgente)


class TestScalda(unittest.TestCase):
    def test_una_traduzione_per_direzione_ed_errori_assorbiti(self):
        t = TraduttoreOllama("modello", "http://127.0.0.1:1")
        chiamate = []

        def traduci_stream(testo, da, a, contesto=None, solo_lettura=False):
            self.assertTrue(solo_lettura, "al riscaldamento basta leggere istruzioni ed esempi")
            chiamate.append((da, a))
            if da == "en":
                raise OSError("Ollama spento")
            yield "ok"
        t.traduci_stream = traduci_stream
        with self.assertLogs("voicebridge.traduzione", level="INFO") as registro:
            t.scalda([("it", "en"), ("en", "it")])
        self.assertEqual(chiamate, [("it", "en"), ("en", "it")])
        testo = "\n".join(registro.output)
        self.assertIn("Ollama pronto per it -> en", testo)
        self.assertIn("riscaldamento en -> it non fatto (OSError)", testo)
        self.assertNotIn("OK.", testo)   # il testo non finisce nel registro

    def test_avvio_scalda_dopo_il_precarico(self):
        sorgente = Path(voice_bridge.__file__).read_text(encoding="utf-8")
        blocco = sorgente[sorgente.index("def precarica_e_prova"):]
        self.assertLess(blocco.index("precarica()"), blocco.index("scalda(direzioni)"))


if __name__ == "__main__":
    unittest.main()
