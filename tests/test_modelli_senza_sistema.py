"""Modelli di sola traduzione che non leggono il messaggio di sistema (per esempio Hy-MT): istruzioni nel primo
messaggio dell'utente. Serve al confronto tra modelli nel collaudo, senza toccare il codice."""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vb import traduzione_motori as tm  # noqa: E402


class _Risposta:
    def __init__(self, righe):
        self.righe = righe

    def __enter__(self):
        return iter(self.righe)

    def __exit__(self, *a):
        return False


def _corpo_inviato(trad):
    inviati = []

    def finto_urlopen(req, timeout=None):
        inviati.append(json.loads(req.data))
        return _Risposta([json.dumps({"message": {"content": "Hello"}}).encode()])

    with mock.patch.object(tm.urllib.request, "urlopen", finto_urlopen):
        testo = "".join(trad.traduci_stream("Ciao", "it", "en"))
    return testo, inviati[0]


class TestSenzaSistema(unittest.TestCase):
    def test_riconosciuto_dal_nome(self):
        self.assertTrue(tm.vuole_senza_sistema("hy-mt2:7b"))
        self.assertTrue(tm.vuole_senza_sistema("kaelri/hy-mt2:7b-q8_0"))
        self.assertFalse(tm.vuole_senza_sistema("qwen3:8b"))
        self.assertFalse(tm.vuole_senza_sistema("qwen3.5:9b"))
        self.assertFalse(tm.vuole_senza_sistema("gemma4:e4b"))

    def test_di_serie_resta_il_messaggio_di_sistema(self):
        testo, corpo = _corpo_inviato(tm.TraduttoreOllama("qwen3:8b"))
        self.assertEqual(testo, "Hello")
        self.assertEqual(corpo["messages"][0]["role"], "system")

    def test_senza_sistema_le_istruzioni_aprono_il_primo_messaggio(self):
        trad = tm.TraduttoreOllama("qwen3:8b", senza_sistema=True)
        _, corpo = _corpo_inviato(trad)
        ruoli = [m["role"] for m in corpo["messages"]]
        self.assertNotIn("system", ruoli)
        istruzioni = tm._senza_ragionamento("qwen3:8b", tm.istruzioni_interprete("it", "en", ""))
        self.assertTrue(corpo["messages"][0]["content"].startswith(istruzioni))
        self.assertEqual(corpo["messages"][-1]["role"], "user")
        self.assertIn("Ciao", corpo["messages"][-1]["content"])
        self.assertEqual(corpo["options"]["num_ctx"], tm.CONTESTO_OLLAMA)

    def test_modello_hy_mt_senza_sistema_da_solo(self):
        _, corpo = _corpo_inviato(tm.TraduttoreOllama("hy-mt2:7b"))
        self.assertNotIn("system", [m["role"] for m in corpo["messages"]])

    def test_senza_turni_utente(self):
        self.assertEqual(tm.messaggi_senza_sistema("Istruzioni", []), [{"role": "user", "content": "Istruzioni"}])


if __name__ == "__main__":
    unittest.main()


class TestRagionamentoSpento(unittest.TestCase):
    def test_no_think_solo_per_qwen3(self):
        self.assertTrue(tm._senza_ragionamento("qwen3:8b", "X").endswith("/no_think"))
        for modello in ("qwen3.5:9b", "gemma4:e4b", "hy-mt2:7b", "hf.co/tencent/Hy-MT3-GGUF:Q4_K_M"):
            self.assertEqual(tm._senza_ragionamento(modello, "X"), "X", modello)

    def test_think_false_sempre_mandato(self):
        _, corpo = _corpo_inviato(tm.TraduttoreOllama("qwen3.5:9b"))
        self.assertIs(corpo["think"], False)

    def test_modello_che_rifiuta_think_si_riprova_senza(self):
        import io
        trad = tm.TraduttoreOllama("gemma4:e4b")
        inviati = []

        def finto_urlopen(req, timeout=None):
            corpo = json.loads(req.data)
            inviati.append(corpo)
            if "think" in corpo:
                raise tm.urllib.error.HTTPError(req.full_url, 400, "Bad Request", {},
                                                io.BytesIO(b'{"error":"model does not support thinking"}'))
            return _Risposta([json.dumps({"message": {"content": "Hello"}}).encode()])

        with mock.patch.object(tm.urllib.request, "urlopen", finto_urlopen):
            self.assertEqual("".join(trad.traduci_stream("Ciao", "it", "en")), "Hello")
            self.assertEqual("".join(trad.traduci_stream("Ciao", "it", "en")), "Hello")
        self.assertEqual(len(inviati), 3, "la seconda frase non riprova più con think")
        self.assertTrue(trad.senza_think)
