"""Banco 1.13.5 sul fisso, gemma4:12b: a volte la traduzione arriva con davanti l'etichetta della richiesta
(«Translate: 明晚十點再傾。»). Era scartata come ragionamento e l'app scaricava da sola un altro modello.
Le risposte qui sotto sono quelle vere lette dal banco con lo script di sola lettura (en -> 8 lingue)."""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vb import traduzione_motori as tm  # noqa: E402

# (lingua d'arrivo, frase, risposta vera di gemma4:12b, traduzione attesa)
VERE = [
    ("yue", "Talk to you tomorrow at ten.", "Translate: 明晚十點再傾。", "明晚十點再傾。"),
    ("ru", "Talk to you tomorrow at ten.", "Translate: Созвонимся завтра в десять.", "Созвонимся завтра в десять."),
    ("uk", "Talk to you tomorrow at ten.", "Translate: Поговоримо завтра о десятій.", "Поговоримо завтра о десятій."),
    ("yue", "Can you check the logs before the meeting?", "Translate: 你可唔可以喺開會之前睇下啲 log？",
     "你可唔可以喺開會之前睇下啲 log？"),
    ("zh", "Can you check the logs before the meeting?", "Translate: 你能在会议前查一下日志吗？", "你能在会议前查一下日志吗？"),
    ("ar", "Can you check the logs before the meeting?", "Translate:\nهل يمكنك التحقق من السجلات قبل الاجتماع؟",
     "هل يمكنك التحقق من السجلات قبل الاجتماع؟"),
    ("ru", "Can you check the logs before the meeting?", "Translate: Можешь проверить логи до начала встречи?",
     "Можешь проверить логи до начала встречи?"),
    ("uk", "Can you check the logs before the meeting?", "Translate: Ви можете перевірити логи перед зустріччю?",
     "Ви можете перевірити логи перед зустріччю?"),
]
# Passate già nella 1.13.5: non devono cambiare.
SENZA_ETICHETTA = [
    ("zh", "Talk to you tomorrow at ten.", "明天十点聊。"),
    ("ja", "Talk to you tomorrow at ten.", "明日10時に話しましょう。"),
    ("ko", "Talk to you tomorrow at ten.", "내일 10시에 얘기하시죠."),
    ("ar", "Talk to you tomorrow at ten.", "أكلمك بكرة الساعة عشرة."),
    ("hi", "Can you check the logs before the meeting?", "क्या आप मीटिंग से पहले लॉग्स चेक कर सकते हैं?"),
    ("it", "Can you check the logs before the meeting?", "Puoi controllare i log prima della riunione?"),
]


class _Risposta:
    def __init__(self, righe):
        self.righe = righe

    def __enter__(self):
        return iter(self.righe)

    def __exit__(self, *a):
        return False


def _traduci(risposta, testo, a, pezzo=3):
    """Ollama finto che manda la risposta vera a pezzetti, come lo streaming."""
    righe = [json.dumps({"message": {"content": risposta[i:i + pezzo]}}).encode()
             for i in range(0, len(risposta), pezzo)]
    with mock.patch.object(tm.urllib.request, "urlopen", lambda req, timeout=None: _Risposta(righe)):
        return "".join(tm.TraduttoreOllama("gemma4:12b").traduci_stream(testo, "en", a))


class TestEtichettaRipetuta(unittest.TestCase):
    def test_risposte_vere_del_banco(self):
        for a, testo, risposta, attesa in VERE:
            for pezzo in (1, 3, 40):
                with self.subTest(a=a, testo=testo, pezzo=pezzo):
                    self.assertEqual(_traduci(risposta, testo, a, pezzo), attesa)

    def test_senza_etichetta_non_cambia(self):
        for a, testo, risposta in SENZA_ETICHETTA:
            for pezzo in (1, 3, 40):
                with self.subTest(a=a, pezzo=pezzo):
                    self.assertEqual(_traduci(risposta, testo, a, pezzo), risposta)

    def test_altre_forme(self):
        for risposta in ("Translation: Ciao a tutti.", "**Translation:** Ciao a tutti.", "Traduzione: Ciao a tutti.",
                         "翻译：Ciao a tutti.", "  translate:\n\nCiao a tutti."):
            with self.subTest(risposta=risposta):
                self.assertEqual("".join(tm.senza_etichetta("Hi everyone.", iter([risposta]))), "Ciao a tutti.")

    def test_frase_che_comincia_cosi_resta(self):
        # Chi parla dice davvero «Translation: …»: la traduzione vera comincia uguale e non si tocca.
        self.assertEqual("".join(tm.senza_etichetta("Traduzione: pronta.", iter(["Translation: ready."]))),
                         "Translation: ready.")

    def test_parole_dentro_la_frase_restano(self):
        for risposta in ("Translate this file, please.", "La traduzione: è pronta?", "Nota: domani alle dieci."):
            with self.subTest(risposta=risposta):
                self.assertEqual("".join(tm.senza_etichetta("x", iter([risposta]))), risposta)

    def test_ragionamento_vero_resta_scartato(self):
        risposta = "We are translating from English to Cantonese. The user wants a natural sentence for the call."
        with self.assertRaises(tm.ModelloCheRagiona):
            _traduci(risposta, "Talk to you tomorrow at ten.", "yue")


if __name__ == "__main__":
    unittest.main()
