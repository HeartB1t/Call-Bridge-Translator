"""L'app vera (voice_bridge.py) con motori, audio e tasto finti: eventi motore -> barra e clic barra -> motore."""
import os
import sys
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ["VB_SENZA_DISPOSITIVI"] = "1"
os.environ["APPDATA"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vb import qt_senza_schermo  # noqa: E402

qt_senza_schermo.prepara(forza=True)

import numpy as np  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import voice_bridge  # noqa: E402
from vb.barra_sottotitoli import BarraSottotitoli  # noqa: E402
from vb.impostazioni import Impostazioni  # noqa: E402
from vb.ponte_segnali_qt import PonteEventi  # noqa: E402
from vb.riconoscimento_whisper import Trascrizione  # noqa: E402

APP = QApplication.instance() or QApplication([])


class STT:
    dispositivo = "cpu"

    def carica(self):
        pass

    def trascrivi(self, audio, lingua=None, **_):
        return Trascrizione("Te lo mando entro le 15. Grazie.", "it") if lingua == "it" else \
            Trascrizione("Can you isolate the host?", "en")


class Traduttore:
    cloud = False

    def traduci_stream(self, testo, da, a):
        yield from (["Puoi isolare ", "l'host?"] if a == "it" else ["I'll send it by 5 PM. ", "Thanks."])


class Sintesi:
    cloud = False

    def sintetizza(self, testo, lingua):
        return np.zeros(1600, np.float32), 16000


class Audio:
    istanze = []

    def __init__(self, *a, **kw):
        self.suonate = []
        self.kw = kw
        Audio.istanze.append(self)

    def avvia(self, on_loro, on_mio):
        self.on_loro, self.on_mio = on_loro, on_mio

    def riproduci(self, audio, sr):
        self.suonate.append(len(audio))

    def ferma(self):
        pass


class Tasto:
    def __init__(self, combinazione, on_cambio, modalita):
        self.on_cambio = on_cambio

    def avvia(self):
        pass

    def ferma(self):
        pass


def attendi(cond, timeout=5.0):
    fine = time.monotonic() + timeout
    while time.monotonic() < fine:
        APP.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


class TestIntegrazione(unittest.TestCase):
    def setUp(self):
        motori = SimpleNamespace(riconoscitore=STT(), traduttore=Traduttore(), sintesi=Sintesi(), sintesi_riserva=None,
                                 mascheratore=None, avvisi=["Voce Piper non installata (prova)"])
        patch = [mock.patch("vb.fabbrica_motori.costruisci", return_value=motori),
                 mock.patch("vb.cattura_audio_windows.AudioWindows", Audio),
                 mock.patch("vb.tasto_windows_registerhotkey.crea_tasto", Tasto)]
        for p in patch:
            p.start()
            self.addCleanup(p.stop)
        self.ponte = PonteEventi()
        self.barra = BarraSottotitoli(Impostazioni(), self.ponte)
        self.barra.show()
        self.ctrl = voice_bridge.Controllore(self.ponte)
        self.addCleanup(self.ctrl.ferma)
        self.addCleanup(self.barra.close)
        self.ctrl.avvia(Impostazioni())
        self.assertTrue(attendi(lambda: self.ctrl.pipeline is not None and self.barra.fase == "pronto"))

    def test_sottotitolo_loro_arriva_sulla_barra(self):
        from PySide6.QtWidgets import QLabel
        testi = lambda: [w.text() for w in self.barra.findChildren(QLabel)]  # noqa: E731
        self.assertNotIn("Puoi isolare l'host?", testi())
        self.ctrl.pipeline._q_loro.put(("finale", np.zeros(16000, np.float32)))
        self.assertTrue(attendi(lambda: "Puoi isolare l'host?" in testi()))
        self.assertIn("Can you isolate the host?", testi())

    def test_push_to_talk_frase_trattenuta_e_invia_dalla_barra(self):
        self.ctrl.pipeline.imp.conferma_cifre_capite = False
        self.ctrl.tasto.on_cambio(True)
        for _ in range(10):
            Audio.istanze[-1].on_mio(np.full(1600, 0.05, np.float32))
        self.ctrl.tasto.on_cambio(False)
        pannello = self.barra.pannello_trattenute
        self.assertTrue(attendi(lambda: pannello.in_attesa()))
        audio = Audio.istanze[-1]
        self.assertTrue(attendi(lambda: len(audio.suonate) == 1), "'Thanks.' parte, la frase con le 15 no")
        id_frase = pannello.in_attesa()[0]
        self.ponte.conferma_frase.emit(id_frase, True)
        self.assertTrue(attendi(lambda: len(audio.suonate) == 2))
        self.assertTrue(attendi(lambda: self.barra.fase == "pronto"))

    def _frase_trattenuta(self):
        self.ctrl.pipeline.imp.conferma_cifre_capite = False
        self.ctrl.tasto.on_cambio(True)
        for _ in range(10):
            Audio.istanze[-1].on_mio(np.full(1600, 0.05, np.float32))
        self.ctrl.tasto.on_cambio(False)
        pannello = self.barra.pannello_trattenute
        self.assertTrue(attendi(lambda: pannello.in_attesa()))
        return pannello

    def test_salvare_le_impostazioni_non_perde_la_frase_in_attesa(self):
        """Prova 1.11.98: con una scheda di conferma aperta, salvare le Impostazioni la faceva sparire e la frase
        non era né mandata né scartata."""
        pannello = self._frase_trattenuta()
        vecchia = self.ctrl.pipeline
        self.ctrl.avvia(Impostazioni())
        self.assertTrue(attendi(lambda: self.ctrl.pipeline not in (None, vecchia) and pannello.in_attesa()))
        audio = Audio.istanze[-1]
        self.ponte.conferma_frase.emit(pannello.in_attesa()[0], True)
        self.assertTrue(attendi(lambda: len(audio.suonate) == 1), "Invia sulla catena nuova la manda nella call")

    def test_lingue_cambiate_la_frase_in_attesa_si_scarta_e_lo_dice(self):
        pannello = self._frase_trattenuta()
        vecchia = self.ctrl.pipeline
        self.ctrl.avvia(Impostazioni(lingua_interlocutore="fr"))
        self.assertTrue(attendi(lambda: self.ctrl.pipeline not in (None, vecchia) and self.barra.fase == "pronto"))
        self.assertTrue(attendi(lambda: "Hai cambiato lingua" in self.barra.riga_avviso.testo.text()))
        self.assertEqual(pannello.in_attesa(), [])

    def test_conferma_cifre_capite_tutto_aspetta_invia(self):
        self.assertFalse(Impostazioni().conferma_cifre_capite, "spenta di default")
        self.ctrl.pipeline.imp.conferma_cifre_capite = True
        self.ctrl.tasto.on_cambio(True)
        for _ in range(10):
            Audio.istanze[-1].on_mio(np.full(1600, 0.05, np.float32))
        self.ctrl.tasto.on_cambio(False)
        pannello = self.barra.pannello_trattenute
        self.assertTrue(attendi(lambda: pannello.in_attesa()))
        audio = Audio.istanze[-1]
        time.sleep(0.2)
        APP.processEvents()
        self.assertEqual(audio.suonate, [], "con cifre nell'originale niente parte prima di Invia")
        self.assertEqual(len(pannello.in_attesa()), 1, "una sola conferma per tutta la frase detta")
        self.ponte.conferma_frase.emit(pannello.in_attesa()[0], True)
        self.assertTrue(attendi(lambda: len(audio.suonate) == 1))

    def test_tasto_premuto_senza_parlare(self):
        stt = self.ctrl.pipeline.stt
        chiamate = []
        originale = stt.trascrivi
        stt.trascrivi = lambda *a, **k: (chiamate.append(1), originale(*a, **k))[1]
        self.ctrl.tasto.on_cambio(True)
        for _ in range(10):
            Audio.istanze[-1].on_mio(np.full(1600, 0.001, np.float32))
        self.ctrl.tasto.on_cambio(False)
        self.assertTrue(attendi(lambda: "Non ho sentito la tua voce" in self.barra.riga_avviso.testo.text()))
        self.assertEqual(chiamate, [], "senza voce Whisper non parte")
        self.assertEqual(Audio.istanze[-1].suonate, [])


class AudioInterprete(Audio):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.argomenti = a
        self.in_cuffia = []

    def riproduci_cuffie(self, audio, sr):
        self.in_cuffia.append((len(audio), sr))
        return True


class TestIntegrazioneInterprete(unittest.TestCase):
    def avvia(self, imp, motori_extra):
        motori = SimpleNamespace(riconoscitore=STT(), traduttore=Traduttore(), sintesi=Sintesi(), sintesi_riserva=None,
                                 mascheratore=None, avvisi=[], **motori_extra)
        for p in (mock.patch("vb.fabbrica_motori.costruisci", return_value=motori),
                  mock.patch("vb.cattura_audio_windows.AudioWindows", AudioInterprete),
                  mock.patch("vb.tasto_windows_registerhotkey.crea_tasto", Tasto)):
            p.start()
            self.addCleanup(p.stop)
        self.ponte = PonteEventi()
        self.ctrl = voice_bridge.Controllore(self.ponte)
        self.addCleanup(self.ctrl.ferma)
        self.ctrl.avvia(imp)
        self.assertTrue(attendi(lambda: self.ctrl.pipeline is not None))
        return Audio.istanze[-1]

    def test_accesa_la_frase_dell_interlocutore_arriva_in_cuffia(self):
        voce = Sintesi()
        dette = []
        voce.sintetizza = lambda testo, lingua: (dette.append((testo, lingua)), (np.zeros(2205, np.float32), 22050))[1]
        imp = Impostazioni(modalita_interprete=True, cattura_loro="CABLE-A Output (VB-Audio Cable A)",
                           uscita_cuffie="Cuffie", volume_originale=35)
        audio = self.avvia(imp, {"sintesi_loro": voce, "sintesi_loro_riserva": None})
        self.assertEqual(audio.argomenti, ("", "", imp.microfono_virtuale, "CABLE-A Output (VB-Audio Cable A)",
                                           "Cuffie", 35))
        self.assertEqual(audio.on_errore, self.ponte.errore)
        self.assertTrue(self.ctrl.pipeline.voce_loro_attiva)
        self.ctrl.pipeline._q_loro.put(("finale", np.zeros(16000, np.float32)))
        self.assertTrue(attendi(lambda: audio.in_cuffia))
        self.assertEqual(dette, [("Puoi isolare l'host?", "it")])
        self.assertEqual(audio.in_cuffia, [(2205, 22050)])
        self.assertEqual(audio.suonate, [], "nel microfono virtuale non va niente")

    def test_spenta_audio_e_pipeline_come_prima(self):
        audio = self.avvia(Impostazioni(), {})
        self.assertEqual(audio.argomenti, ("", "", Impostazioni().microfono_virtuale))
        self.assertFalse(self.ctrl.pipeline.voce_loro_attiva)
        self.ctrl.pipeline._q_loro.put(("finale", np.zeros(16000, np.float32)))
        time.sleep(0.3)
        APP.processEvents()
        self.assertEqual(audio.in_cuffia, [])


if __name__ == "__main__":
    unittest.main()


class TestAvvioSenzaBlocchi(unittest.TestCase):
    """Prova della 1.7.8 sul PC: barra ferma su «Avvio…» dopo due avvii sovrapposti, senza errori nel registro."""

    def motori(self, stt):
        return SimpleNamespace(riconoscitore=stt, traduttore=Traduttore(), sintesi=Sintesi(), sintesi_riserva=None,
                               mascheratore=None, avvisi=[])

    def test_due_avvii_di_fila_uno_solo_apre_l_audio(self):
        lento = threading.Event()

        class STTLento(STT):
            def carica(self):
                lento.wait(2)

        costruiti = iter([self.motori(STTLento()), self.motori(STT())])
        aperti = []

        class AudioContato(Audio):
            def __init__(self, *a, **kw):
                super().__init__(*a, **kw)
                aperti.append(threading.current_thread().name)

        for p in (mock.patch("vb.fabbrica_motori.costruisci", side_effect=lambda imp, **_: next(costruiti)),
                  mock.patch("vb.cattura_audio_windows.AudioWindows", AudioContato),
                  mock.patch("vb.tasto_windows_registerhotkey.crea_tasto", Tasto)):
            p.start()
            self.addCleanup(p.stop)
        ponte = PonteEventi()
        ctrl = voice_bridge.Controllore(ponte)
        self.addCleanup(ctrl.ferma)
        ctrl.avvia(Impostazioni())
        time.sleep(0.1)
        ctrl.avvia(Impostazioni())   # impostazioni salvate mentre il primo avvio carica Whisper
        lento.set()
        self.assertTrue(attendi(lambda: ctrl.pipeline is not None))
        time.sleep(0.2)
        self.assertEqual(len(aperti), 1, "il primo avvio, superato, non deve aprire l'audio")

    def test_blocco_nell_audio_diventa_un_errore_chiaro(self):
        sblocca = threading.Event()
        self.addCleanup(sblocca.set)

        class AudioBloccato(Audio):
            def __init__(self, *a, **kw):
                sblocca.wait(5)
                super().__init__(*a, **kw)

        for p in (mock.patch("vb.fabbrica_motori.costruisci", return_value=self.motori(STT())),
                  mock.patch("vb.cattura_audio_windows.AudioWindows", AudioBloccato),
                  mock.patch("vb.tasto_windows_registerhotkey.crea_tasto", Tasto),
                  mock.patch.object(voice_bridge, "TEMPO_MASSIMO_AVVIO_S", 0.3)):
            p.start()
            self.addCleanup(p.stop)
        ponte = PonteEventi()
        errori = []
        ponte.segnale_errore.connect(errori.append)
        ctrl = voice_bridge.Controllore(ponte)
        self.addCleanup(ctrl.ferma)
        with self.assertLogs("voicebridge", level="ERROR") as registro:
            ctrl.avvia(Impostazioni())
            self.assertTrue(attendi(lambda: errori))
        self.assertIn("bloccato", errori[0])
        self.assertTrue(any("thread" in r for r in registro.output))


class TestAvvioFallitoRilasciaTutto(unittest.TestCase):
    """Dalla prova della 1.10.1: tasto occupato -> avvio fallito, ma audio e pipeline restavano aperti; il
    tentativo successivo apriva una seconda catena nello stesso processo (frasi doppie, «Diretta» spento solo
    su una delle due)."""

    def motori(self):
        return SimpleNamespace(riconoscitore=STT(), traduttore=Traduttore(), sintesi=Sintesi(),
                               sintesi_riserva=None, mascheratore=None, avvisi=[])

    def avvia(self, audio_cls, tasto_cls):
        for p in (mock.patch("vb.fabbrica_motori.costruisci", side_effect=lambda imp, **_: self.motori()),
                  mock.patch("vb.cattura_audio_windows.AudioWindows", audio_cls),
                  mock.patch("vb.tasto_windows_registerhotkey.crea_tasto", tasto_cls)):
            p.start()
            self.addCleanup(p.stop)
        ponte = PonteEventi()
        errori = []
        ponte.segnale_errore.connect(errori.append)
        ctrl = voice_bridge.Controllore(ponte)
        self.addCleanup(ctrl.ferma)
        return ctrl, errori

    def test_tasto_occupato_non_apre_l_audio(self):
        aperti = []

        class AudioContato(Audio):
            def __init__(self, *a, **kw):
                super().__init__(*a, **kw)
                aperti.append(self)

        class TastoOccupato(Tasto):
            def avvia(self):
                raise RuntimeError("La combinazione Ctrl+Space è già usata da un altro programma")

        ctrl, errori = self.avvia(AudioContato, TastoOccupato)
        with self.assertLogs("voicebridge", level="ERROR"):
            ctrl.avvia(Impostazioni())
            self.assertTrue(attendi(lambda: errori))
        self.assertEqual(aperti, [], "con il tasto occupato non si apre né microfono né cavo")
        self.assertIsNone(ctrl.pipeline)

    def test_errore_dopo_l_audio_chiude_audio_pipeline_e_tasto(self):
        fermati = []

        class AudioCheSiRompe(Audio):
            def avvia(self, on_loro, on_mio):
                raise OSError("dispositivo sparito")

            def ferma(self):
                fermati.append("audio")

        class TastoContato(Tasto):
            def ferma(self):
                fermati.append("tasto")

        ctrl, errori = self.avvia(AudioCheSiRompe, TastoContato)
        with mock.patch("vb.pipeline_traduzione_live.PipelineVoiceBridge.chiudi", autospec=True,
                        side_effect=lambda self: fermati.append("pipeline")):
            with self.assertLogs("voicebridge", level="ERROR"):
                ctrl.avvia(Impostazioni())
                self.assertTrue(attendi(lambda: errori))
        self.assertEqual(fermati, ["tasto", "audio", "pipeline"])
        self.assertIsNone(ctrl.audio)


class TestRiavvioDopoImpostazioni(unittest.TestCase):
    """Giro della 1.10.4: due avvii nello stesso processo (impostazioni salvate) senza una riga di chiusura nel log.
    La catena vecchia si chiudeva, ma da fuori non si poteva verificare."""

    def test_il_riavvio_chiude_la_catena_vecchia_e_lo_scrive(self):
        fermati = []

        class AudioContato(Audio):
            def ferma(self):
                fermati.append(self)

        motori = lambda imp, **_: SimpleNamespace(riconoscitore=STT(), traduttore=Traduttore(),  # noqa: E731
                                             sintesi=Sintesi(), sintesi_riserva=None, mascheratore=None, avvisi=[])
        for p in (mock.patch("vb.fabbrica_motori.costruisci", side_effect=motori),
                  mock.patch("vb.cattura_audio_windows.AudioWindows", AudioContato),
                  mock.patch("vb.tasto_windows_registerhotkey.crea_tasto", Tasto)):
            p.start()
            self.addCleanup(p.stop)
        ctrl = voice_bridge.Controllore(PonteEventi())
        self.addCleanup(ctrl.ferma)
        ctrl.avvia(Impostazioni())
        self.assertTrue(attendi(lambda: ctrl.audio is not None))
        primo = ctrl.audio
        with self.assertLogs("voicebridge", level="INFO") as registro:
            ctrl.avvia(Impostazioni())   # come dopo «Salva» nelle impostazioni
            self.assertTrue(attendi(lambda: ctrl.audio is not None and ctrl.audio is not primo))
        self.assertEqual(fermati, [primo])
        self.assertTrue(any("chiudo la catena in corso" in r for r in registro.output))
        self.assertTrue(any("catena: chiuso audio" in r for r in registro.output))
