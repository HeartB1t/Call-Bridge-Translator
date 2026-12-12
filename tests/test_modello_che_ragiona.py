"""Prova sul portatile della 1.12.0: «qwen3:4b» di Ollama ragionava invece di tradurre (0 frasi giuste su 19)."""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vb.traduzione_motori import (  # noqa: E402
    MODELLO_SENZA_RAGIONAMENTO, ModelloCheRagiona, TraduttoreOllama, prova_traduzione)


def _finto_ollama(pezzi, corpi=None):
    class Risposta:
        def __init__(self, req):
            if corpi is not None:
                corpi.append(json.loads(req.data))

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def read(self, *_):
            return b""

        def __iter__(self):
            return iter(json.dumps({"message": {"content": p}}).encode() for p in pezzi)

    return mock.patch("urllib.request.urlopen", lambda req, timeout=None: Risposta(req))


class TestModelloCheRagiona(unittest.TestCase):
    def traduci(self, pezzi, testo="Ci sentiamo domani alle dieci.", da="it", a="en", corpi=None):
        with _finto_ollama(pezzi, corpi):
            return "".join(TraduttoreOllama("qwen3:4b").traduci_stream(testo, da, a))

    def test_ragionamento_del_portatile_scartato(self):
        for inizio in ("Okay, let's tackle this translation request. The user wants me to translate",
                       "We are given a context and a sentence in Italian. We need to translate it into English.",
                       "Hmm.</think>Talk to you tomorrow at ten."):
            with self.subTest(inizio=inizio[:30]), self.assertRaises(ModelloCheRagiona):
                self.traduci([inizio[:20], inizio[20:]])

    def test_traduzioni_vere_passano(self):
        for frase in ("Okay, let's see. The user wants to reinstall the agent on the server tomorrow.",
                      "First, I need to restart the console.", "Talk to you tomorrow at ten."):
            with self.subTest(frase=frase):
                self.assertEqual(self.traduci([frase[:7], frase[7:]], testo="frase qualunque"), frase)

    def test_parole_gia_nella_frase_da_tradurre(self):
        # en -> it: se le parole sono nell'originale non è un ragionamento
        frase = "Siamo partiti da un contesto: we are given a context"
        self.assertEqual(self.traduci([frase], testo="We started from a context: we are given a context",
                                      da="en", a="it"), frase)

    def test_limite_di_lunghezza_della_risposta(self):
        corpi = []
        self.traduci(["Talk to you tomorrow at ten."], corpi=corpi)
        limite = corpi[0]["options"]["num_predict"]
        self.assertGreater(limite, 60)
        self.assertLess(limite, 200, "un ragionamento di decine di righe deve fermarsi in pochi secondi")

    def test_prova_della_configurazione(self):
        with _finto_ollama(["Talk to you tomorrow at ten."]):
            secondi, tradotto = prova_traduzione("http://127.0.0.1:11434", MODELLO_SENZA_RAGIONAMENTO)
        self.assertEqual(tradotto, "Talk to you tomorrow at ten.")
        self.assertGreaterEqual(secondi, 0)
        with _finto_ollama(["We are given a context. We need to translate the sentence into English."]), \
                self.assertRaises(ModelloCheRagiona):
            prova_traduzione("http://127.0.0.1:11434", "qwen3:4b")
        with _finto_ollama([""]), self.assertRaises(ValueError):
            prova_traduzione("http://127.0.0.1:11434", MODELLO_SENZA_RAGIONAMENTO)

    def test_la_scheda_piccola_usa_la_versione_instruct(self):
        from vb.configurazione_iniziale import ProfiloPC, scegli_motori
        for gb in (4, 6, 8):
            self.assertEqual(scegli_motori(ProfiloPC("GPU", gb, 16)).modello_ollama, MODELLO_SENZA_RAGIONAMENTO)
        self.assertIn("instruct", MODELLO_SENZA_RAGIONAMENTO)


class TestBarraDiceCosaFare(unittest.TestCase):
    def test_errore_chiaro_senza_stato_errore(self):
        from vb.pipeline_traduzione_live import PipelineVoiceBridge
        finta = mock.Mock()
        finta._ultimo_avviso_ollama = -1000.0
        PipelineVoiceBridge._errore(finta, "ascolto", ModelloCheRagiona("qwen3:4b"))
        messaggio = finta.eventi.errore.call_args[0][0]
        self.assertIn("qwen3:4b", messaggio)
        self.assertIn(MODELLO_SENZA_RAGIONAMENTO, messaggio)
        finta.eventi.stato.assert_not_called()


if __name__ == "__main__":
    unittest.main()
