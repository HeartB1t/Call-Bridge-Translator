"""Corsia "loro" dopo la conversazione simulata del 3/12 (v1.6): frasi spezzate a metà da una pausa, parola già detta
sentita male, frase inventata da un rumore."""
import os
import sys
import time
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from test_pipeline_streaming import Registro, SintesiFinta, TraduttoreFinto, attendi  # noqa: E402

from vb import pipeline_traduzione_live as pl  # noqa: E402
from vb.impostazioni import Impostazioni  # noqa: E402
from vb.pipeline_traduzione_live import PipelineVoiceBridge, frase_incompleta  # noqa: E402
from vb.riconoscimento_whisper import RiconoscitoreWhisper, Trascrizione  # noqa: E402
from vb.segmentatore_vad import FREQ  # noqa: E402
from vb.traduzione_motori import rifinisci_italiano  # noqa: E402


class TestFraseIncompleta(unittest.TestCase):
    def test_tagliate(self):
        for t in ("Tell me about", "Tell me about.", "error messages or sp-", "Did you try...", "So the issue is,",
                  "I was checking the", "We need to"):
            self.assertTrue(frase_incompleta(t, "en"), t)
        self.assertTrue(frase_incompleta("Abbiamo parlato con il", "it"))

    def test_complete(self):
        for t in ("Tell me about the problem you're having.", "Sounds good.", "Is it a false positive?",
                  "Specific issues with the software.", "Okay!",
                  "Can you hear me well with the echo canceler on?", "Who should I send it to?"):
            self.assertFalse(frase_incompleta(t, "en"), t)
        self.assertFalse(frase_incompleta("", "en"))


class STTAPezzi:
    """Restituisce la trascrizione in base alla durata: un pezzo (1 s) o i due pezzi uniti (> 1,5 s)."""

    def __init__(self, pezzo, intera, lingua="en"):
        self.pezzo, self.intera, self.lingua = pezzo, intera, lingua
        self.chiamate = []

    def trascrivi(self, audio, lingua=None, **opzioni):
        self.chiamate.append((len(audio) / FREQ, opzioni))
        return Trascrizione(self.intera if len(audio) > 1.5 * FREQ else self.pezzo, self.lingua)


class TestUnione(unittest.TestCase):
    def costruisci(self, stt, trad):
        self.reg = Registro()
        p = PipelineVoiceBridge(Impostazioni(), stt, trad, SintesiFinta(), lambda a, s: None, eventi=self.reg)
        self.addCleanup(p.chiudi)
        return p

    def definitivi(self):
        return [a for a in self.reg.di("sottotitolo_loro") if a[2]]

    def test_due_pezzi_diventano_una_frase(self):
        stt = STTAPezzi("Tell me about", "Tell me about the problem you're having.")
        trad = TraduttoreFinto(lambda t: "Parlami del problema che hai." if "problem" in t else "Dimmi qualcosa.")
        p = self.costruisci(stt, trad)
        p._q_loro.put(("finale", np.full(FREQ, 0.05, np.float32)))
        time.sleep(0.3)
        p._q_loro.put(("finale", np.full(FREQ, 0.05, np.float32)))
        self.assertTrue(attendi(lambda: self.definitivi()))
        # 1.12: il pezzo in sospeso ha già la sua traduzione provvisoria nel sottotitolo; la definitiva è unita.
        self.assertEqual(trad.ricevuto, ["Tell me about", "Tell me about the problem you're having."])
        self.assertEqual(self.definitivi()[0][0], "Parlami del problema che hai.")
        self.assertAlmostEqual(stt.chiamate[-1][0], 2.15, places=2)  # i due pezzi + 0,15 s di stacco
        tempi = self.reg.di("latenza")
        self.assertEqual(len(tempi), 1, "un tempo per frase definitiva, non per la provvisoria")
        self.assertEqual(list(tempi[0][0]), ["riconoscimento", "traduzione", "sottotitolo"])

    def test_pezzo_solo_se_non_riprende(self):
        stt = STTAPezzi("Tell me about", "")
        trad = TraduttoreFinto("Dimmi.")
        with mock.patch.object(pl, "ATTESA_UNIONE", 0.2):
            p = self.costruisci(stt, trad)
            inizio = time.monotonic()
            p._q_loro.put(("finale", np.full(FREQ, 0.05, np.float32)))
            self.assertTrue(attendi(lambda: self.definitivi()))
        self.assertGreaterEqual(time.monotonic() - inizio, 0.2)
        self.assertEqual(trad.ricevuto, ["Tell me about", "Tell me about"], "provvisoria, poi definitiva")
        self.assertEqual(len(stt.chiamate), 1, "il pezzo da solo non si ritrascrive")

    def test_parlato_continuo_le_frasi_finite_partono_subito(self):
        """Prova 1.11.95 (TED senza pause): le frasi complete non aspettano la coda tagliata dal VAD."""
        class STTTesti:
            def __init__(self, testi):
                self.testi, self.chiamate = list(testi), []

            def trascrivi(self, audio, lingua=None, **opzioni):
                self.chiamate.append(len(audio) / FREQ)
                return Trascrizione(self.testi.pop(0), "en")

        stt = STTTesti(["The agent crashed twice. Then we tried to reinstall the", "package and it worked."])
        trad = TraduttoreFinto(lambda t: f"<{t}>")
        p = self.costruisci(stt, trad)
        p._q_loro.put(("finale", np.full(6 * FREQ, 0.05, np.float32)))
        self.assertTrue(attendi(lambda: self.definitivi()))
        self.assertEqual(trad.ricevuto[0], "The agent crashed twice.", "la frase finita parte subito")
        p._q_loro.put(("finale", np.full(3 * FREQ, 0.05, np.float32)))
        self.assertTrue(attendi(lambda: len(self.definitivi()) == 2))
        self.assertEqual(trad.ricevuto[-1], "Then we tried to reinstall the package and it worked.")
        self.assertEqual(stt.chiamate, [6.0, 3.0], "la coda non si fa riascoltare a Whisper")

    def test_pezzo_lungo_si_tiene_come_testo(self):
        stt = STTAPezzi("So what we need to check is whether the", "")
        stt.intera = "x"
        trad = TraduttoreFinto(lambda t: f"<{t}>")
        p = self.costruisci(stt, trad)
        p._q_loro.put(("finale", np.full(7 * FREQ, 0.05, np.float32)))
        self.assertTrue(attendi(lambda: p._sospeso is not None))
        self.assertIsNone(p._sospeso[0], "oltre 6 s di audio si tiene solo il testo")

    def test_frase_completa_non_aspetta(self):
        stt = STTAPezzi("Sounds good.", "")
        trad = TraduttoreFinto("Va bene.")
        p = self.costruisci(stt, trad)
        inizio = time.monotonic()
        p._q_loro.put(("finale", np.full(FREQ, 0.05, np.float32)))
        self.assertTrue(attendi(lambda: self.definitivi()))
        self.assertLess(time.monotonic() - inizio, 0.5)

    def test_contesto_per_whisper(self):
        stt = STTAPezzi("Did you try uninstalling it?", "")
        p = self.costruisci(stt, TraduttoreFinto("Hai provato a disinstallarlo?"))
        for _ in range(3):
            p._q_loro.put(("finale", np.full(FREQ, 0.05, np.float32)))
        self.assertTrue(attendi(lambda: len(stt.chiamate) == 3 and len(self.definitivi()) == 3))
        self.assertEqual(stt.chiamate[0][1]["contesto"], "")
        self.assertEqual(stt.chiamate[2][1]["contesto"],
                         "Did you try uninstalling it? Did you try uninstalling it?")


class _Segmento:
    def __init__(self, testo):
        self.text, self.no_speech_prob, self.avg_logprob, self.compression_ratio = testo, 0.1, -0.2, 1.2


class TestRiconoscitore(unittest.TestCase):
    def riconoscitore(self, testo):
        from vb.glossario_termini_soc import Glossario
        r = RiconoscitoreWhisper(glossario=Glossario(["IP", "XDR"], {}))
        r.carica = lambda: None
        r._modello = mock.Mock()
        r._modello.transcribe.return_value = ([_Segmento(testo)], mock.Mock(language="it", language_probability=0.6))
        return r

    def test_frase_breve_da_rumore_scartata(self):
        r = self.riconoscitore("Requiem, indirizzo IP.")
        with mock.patch("vb.riconoscimento_whisper.c_e_voce", return_value=False) as vad:
            tr = r.trascrivi(np.zeros(FREQ, np.float32), filtra_silenzio=True)
        self.assertEqual(tr.testo, "")
        self.assertEqual(vad.call_args.args[1], 0.4)

    def test_frase_breve_con_voce_vera_resta(self):
        r = self.riconoscitore("Sounds good.")
        with mock.patch("vb.riconoscimento_whisper.c_e_voce", return_value=True):
            self.assertEqual(r.trascrivi(np.zeros(FREQ, np.float32), filtra_silenzio=True).testo, "Sounds good.")

    def test_contesto_nel_prompt(self):
        r = self.riconoscitore("Did you try uninstalling it?")
        r.trascrivi(np.zeros(FREQ, np.float32), "en", contesto="You need to uninstall the agent.")
        prompt = r._modello.transcribe.call_args.kwargs["initial_prompt"]
        self.assertTrue(prompt.startswith("Glossario: IP, XDR."))
        self.assertTrue(prompt.endswith("You need to uninstall the agent."))


class TestRifinitura(unittest.TestCase):
    def test_uninstall(self):
        self.assertEqual(rifinisci_italiano("Hai visto errori durante l'uninstall?"),
                         "Hai visto errori durante la disinstallazione?")
        self.assertEqual(rifinisci_italiano("Dopo l'install funziona."), "Dopo l'installazione funziona.")


if __name__ == "__main__":
    unittest.main()


class TestProvvisorieSicure(unittest.TestCase):
    """Prova 1.11.95: una provvisoria ha mostrato «mercoledì» per «Tuesday» per mezzo secondo."""

    def costruisci(self, traduzione):
        self.reg = Registro()
        p = PipelineVoiceBridge(Impostazioni(), STTAPezzi("", ""), TraduttoreFinto(traduzione), SintesiFinta(),
                                lambda a, s: None, eventi=self.reg)
        self.addCleanup(p.chiudi)
        return p

    def test_giorno_inventato_nella_provvisoria_non_si_mostra(self):
        p = self.costruisci("Ci vediamo mercoledì alle 10.")
        p._elabora_loro(Trascrizione("See you on Tuesday at 10", "en"), False, time.monotonic())
        mostrati = [a[0] for a in self.reg.di("sottotitolo_loro")]
        self.assertFalse(any("mercoledì" in m for m in mostrati), mostrati)

    def test_provvisoria_giusta_si_mostra(self):
        p = self.costruisci("Ci vediamo martedì alle 10.")
        p._elabora_loro(Trascrizione("See you on Tuesday at 10", "en"), False, time.monotonic())
        self.assertEqual(self.reg.di("sottotitolo_loro")[-1][0], "Ci vediamo martedì alle 10.")

    def test_la_definitiva_si_mostra_sempre(self):
        p = self.costruisci("Ci vediamo mercoledì.")
        p._elabora_loro(Trascrizione("See you on Tuesday", "en"), True, time.monotonic())
        self.assertEqual(self.reg.di("sottotitolo_loro")[-1][:3:2], ("Ci vediamo mercoledì.", True))
