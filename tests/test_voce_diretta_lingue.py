"""1.9.0: voce diretta, voce in sottofondo e interruttore delle lingue sulla barra."""
import json
import os
import sys
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest import mock

import numpy as np

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(QUI))
sys.path.insert(0, QUI)
os.environ.setdefault("APPDATA", tempfile.mkdtemp())

from vb import qt_senza_schermo  # noqa: E402

qt_senza_schermo.prepara()

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import voice_bridge  # noqa: E402
from test_modalita_interprete import (  # noqa: E402
    CAVO, CUFFIE, SoundcardFinta, attendi, gira,
)
from vb import cattura_audio_windows as ca  # noqa: E402
from vb import impostazioni as imp_mod  # noqa: E402
from vb.barra_sottotitoli import BarraSottotitoli  # noqa: E402
from vb.impostazioni import Impostazioni  # noqa: E402
from vb.interprete_cuffie import FREQ_MIXER, PARTENZA, TEMPO_DISCESA, TRAMA, Mixer  # noqa: E402
from vb.ponte_segnali_qt import PonteEventi  # noqa: E402

APP = QApplication.instance() or QApplication([])


def partito(m: Mixer) -> Mixer:
    m.aggiungi_originale(np.full(PARTENZA, 1.0, np.float32))
    return m


class TestMixerMicrofonoVirtuale(unittest.TestCase):
    def test_voce_diretta_passa_intera_e_col_tasto_tace(self):
        m = partito(Mixer(1.0, ducking=0.0, riposo=1.0))
        np.testing.assert_allclose(gira(m, 5), 1.0, atol=1e-6, err_msg="senza tasto la tua voce va com'è")
        m.abbassa = True
        out = gira(m, int(TEMPO_DISCESA * 50) + 5)
        self.assertTrue(np.all(np.diff(out) <= 1e-7), "scende con una rampa, senza clic")
        np.testing.assert_allclose(out[-TRAMA:], 0.0, atol=1e-6)
        m.abbassa = False
        risalita = gira(m, 50)
        np.testing.assert_allclose(risalita[-TRAMA:], 1.0, atol=1e-6, err_msg="lasciato il tasto torna su")

    def test_sottofondo_col_tasto_e_silenzio_a_riposo(self):
        m = partito(Mixer(1.0, ducking=0.2, riposo=0.0))
        np.testing.assert_array_equal(gira(m, 5), 0.0, "senza voce diretta, senza tasto non passa niente")
        m.abbassa = True
        out = gira(m, 50)
        np.testing.assert_allclose(out[-TRAMA:], 0.2, atol=1e-6)

    def test_voce_diretta_si_abbassa_al_sottofondo_mentre_parla_la_traduzione(self):
        m = partito(Mixer(1.0, ducking=0.2, riposo=1.0))
        gira(m, 5)
        m.aggiungi_voce(np.zeros(FREQ_MIXER, np.float32))   # 1 s di voce tradotta (muta, per misurare)
        out = gira(m, 25)
        np.testing.assert_allclose(out[-TRAMA:], 0.2, atol=1e-6)

    def test_il_mixer_classico_resta_quello_di_prima(self):
        m = Mixer(0.2)
        self.assertEqual((m.riposo, m.abbassa), (1.0, False))


class TestAudioConVoceDiretta(unittest.TestCase):
    def scheda(self, **k):
        sc = SoundcardFinta(("Microfono (Jabra)", "CABLE Output (VB-Audio Virtual Cable)"), (CUFFIE, CAVO), **k)
        p = mock.patch.object(ca, "_sc", return_value=sc)
        p.start()
        self.addCleanup(p.stop)
        return sc

    def cavo(self, sc):
        return next(u for u in sc.uscite if u.name == CAVO)

    def test_senza_le_opzioni_il_mixer_tace(self):
        self.scheda()
        m = ca.AudioWindows("", CUFFIE, CAVO).mixer_cavo
        self.assertEqual((m.riposo, m.ducking), (0.0, 0.0), "dal vivo non passa niente, solo la traduzione")

    def test_voce_diretta_la_tua_voce_nel_cavo_e_il_tasto_la_toglie(self):
        sc = self.scheda()
        a = ca.AudioWindows("", CUFFIE, CAVO, voce_diretta=True)
        self.assertIsNotNone(a.mixer_cavo)
        a.avvia(lambda _: None, lambda _: None)
        self.addCleanup(a.ferma)
        cavo = self.cavo(sc)
        self.assertTrue(attendi(lambda: any(np.max(t) > 0.4 for t in cavo.trame)),
                        "il microfono (0,5 nel finto) deve arrivare al microfono virtuale")
        a.tasto(True)
        self.assertTrue(attendi(lambda: a.mixer_cavo._abbasso == 0.0))
        quante = len(cavo.trame)
        self.assertTrue(attendi(lambda: len(cavo.trame) > quante + 3))
        self.assertEqual(float(np.max(np.abs(cavo.trame[-1]))), 0.0, "col tasto premuto la voce dal vivo tace")

    def test_la_traduzione_passa_dal_mixer_e_riproduci_aspetta_la_fine(self):
        sc = self.scheda()
        a = ca.AudioWindows("", CUFFIE, CAVO, sottofondo=0.2)
        a.avvia(lambda _: None, lambda _: None)
        self.addCleanup(a.ferma)
        finita = threading.Event()
        voce = np.full(FREQ_MIXER // 10, 0.7, np.float32)
        threading.Thread(target=lambda: (a.riproduci(voce, FREQ_MIXER), finita.set()), daemon=True).start()
        self.assertTrue(finita.wait(5))
        self.assertFalse(a.mixer_cavo.parla, "riproduci torna solo quando la voce è stata suonata")
        self.assertTrue(any(np.max(t) > 0.6 for t in self.cavo(sc).trame))
        self.assertEqual(self.cavo(sc).suonati, [], "niente più play diretto sul cavo")

    def test_senza_cavo_niente_mixer(self):
        self.scheda(predefinita=CUFFIE)
        sc = SoundcardFinta(("Microfono (Jabra)",), (CUFFIE,))
        with mock.patch.object(ca, "_sc", return_value=sc):
            a = ca.AudioWindows("", "", CAVO, voce_diretta=True)
        self.assertTrue(a.senza_cavo)
        self.assertIsNone(a.mixer_cavo)
        a.tasto(True)   # non deve sollevare


class TestInterruttoreLingue(unittest.TestCase):
    def test_il_clic_inverte_e_avvisa(self):
        barra = BarraSottotitoli(Impostazioni(mia_lingua="it", lingua_interlocutore="en"), PonteEventi())
        self.addCleanup(barra.close)
        barra.show()
        scelte = []
        barra.lingue_scelte.connect(lambda m, l: scelte.append((m, l)))
        self.assertEqual(barra.pulsante_lingue.text(), "IT | EN")
        vecchie = barra.impostazioni
        QTest.mouseClick(barra.pulsante_lingue, Qt.MouseButton.LeftButton)
        self.assertEqual(scelte, [("en", "it")])
        self.assertEqual(barra.pulsante_lingue.text(), "EN | IT")
        self.assertEqual((barra.impostazioni.mia_lingua, barra.impostazioni.lingua_interlocutore), ("en", "it"))
        self.assertEqual(vecchie.mia_lingua, "it", "l'oggetto condiviso con la pipeline non si tocca dalla barra")
        self.assertIn("Italiano", barra.etichetta_lingue.text())
        QTest.mouseClick(barra.pulsante_lingue, Qt.MouseButton.LeftButton)
        self.assertEqual(scelte[-1], ("it", "en"))

    def test_il_controllore_cambia_le_lingue_senza_riavviare(self):
        ctrl = voice_bridge.Controllore(PonteEventi())
        imp = Impostazioni()
        ctrl.pipeline = SimpleNamespace(imp=imp)
        ctrl.imposta_lingue("en", "it")
        self.assertEqual((imp.mia_lingua, imp.lingua_interlocutore), ("en", "it"))
        ctrl.pipeline = None
        ctrl.imposta_lingue("it", "en")   # durante l'avvio: lo ricorda per quando la pipeline è pronta
        self.assertEqual(ctrl._lingue, ("it", "en"))

    def test_tasto_passa_al_mixer(self):
        ctrl = voice_bridge.Controllore(PonteEventi())
        premuti = []
        ctrl.audio = SimpleNamespace(tasto=premuti.append)
        ctrl._parla(True)
        ctrl._parla(False)
        self.assertEqual(premuti, [True, False])


class TestInterruttoreVoceDiretta(unittest.TestCase):
    def test_il_clic_spegne_e_riaccende(self):
        barra = BarraSottotitoli(Impostazioni(voce_diretta=True), PonteEventi())
        self.addCleanup(barra.close)
        barra.show()
        scelte = []
        barra.voce_diretta_scelta.connect(scelte.append)
        self.assertTrue(barra.pulsante_voce.acceso)
        self.assertIn("ACCESA", barra.pulsante_voce.toolTip())
        QTest.mouseClick(barra.pulsante_voce, Qt.MouseButton.LeftButton)
        self.assertEqual(scelte, [False])
        self.assertFalse(barra.pulsante_voce.acceso)
        self.assertIn("spenta", barra.pulsante_voce.toolTip())
        self.assertFalse(barra.impostazioni.voce_diretta)
        QTest.mouseClick(barra.pulsante_voce, Qt.MouseButton.LeftButton)
        self.assertEqual(scelte, [False, True])

    def test_sottofondo_e_info(self):
        barra = BarraSottotitoli(Impostazioni(voce_sottofondo=False), PonteEventi())
        self.addCleanup(barra.close)
        barra.show()
        scelte = []
        barra.sottofondo_scelto.connect(scelte.append)
        QTest.mouseClick(barra.pulsante_sottofondo, Qt.MouseButton.LeftButton)
        self.assertEqual(scelte, [True])
        self.assertTrue(barra.impostazioni.voce_sottofondo)
        for parola in ("Diretta", "Sottofondo", "IT | EN"):
            self.assertIn(parola, barra.pulsante_info.toolTip())
        self.assertLessEqual(barra._colonna.minimumSize().width(), barra.LARGHEZZA, "la testata sta nella barra")

    def test_il_controllore_regola_il_sottofondo(self):
        ctrl = voice_bridge.Controllore(PonteEventi())
        livelli = []
        ctrl.audio = SimpleNamespace(imposta_sottofondo=livelli.append)
        ctrl.pipeline = SimpleNamespace(imp=Impostazioni(volume_sottofondo=30))
        ctrl.imposta_sottofondo(True)
        ctrl.imposta_sottofondo(False)
        self.assertEqual(livelli, [0.3, 0.0])

    def test_la_voce_scende_con_la_rampa_quando_la_spegni(self):
        m = partito(Mixer(1.0, ducking=0.0, riposo=1.0))
        gira(m, 5)
        m.riposo = 0.0
        out = gira(m, int(TEMPO_DISCESA * 50) + 3)
        self.assertTrue(np.all(np.diff(out) <= 1e-7))
        np.testing.assert_allclose(out[-TRAMA:], 0.0, atol=1e-6, err_msg="spenta in TEMPO_DISCESA, non in 3 s")
        m.riposo = 1.0
        np.testing.assert_allclose(gira(m, 60)[-TRAMA:], 1.0, atol=1e-6)

    def test_mixer_sul_cavo_anche_con_la_voce_diretta_spenta(self):
        sc = SoundcardFinta(("Microfono (Jabra)",), (CUFFIE, CAVO))
        with mock.patch.object(ca, "_sc", return_value=sc):
            a = ca.AudioWindows("", CUFFIE, CAVO)
        self.assertEqual(a.mixer_cavo.riposo, 0.0)
        a.imposta_voce_diretta(True)
        self.assertEqual(a.mixer_cavo.riposo, 1.0)

    def test_il_controllore_passa_la_scelta_all_audio(self):
        ctrl = voice_bridge.Controllore(PonteEventi())
        scelte = []
        ctrl.audio = SimpleNamespace(imposta_voce_diretta=scelte.append)
        ctrl.pipeline = SimpleNamespace(imp=Impostazioni())
        ctrl.imposta_voce_diretta(False)
        self.assertEqual(scelte, [False])
        self.assertFalse(ctrl.pipeline.imp.voce_diretta)


class TestImpostazioniNuove(unittest.TestCase):
    def test_predefinite(self):
        imp = Impostazioni()
        # 1.12 (revisione di sicurezza M4): Diretta spenta e Muto spento per chi installa da zero
        self.assertEqual((imp.voce_diretta, imp.voce_sottofondo, imp.volume_sottofondo, imp.muto), (False, False, 10, False))

    def test_volume_sottofondo_limitato(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"APPDATA": d}):
            imp_mod.percorso_file().parent.mkdir(parents=True, exist_ok=True)
            for scritto, letto in ((90, 50), (0, 5), ("x", 10)):
                imp_mod.percorso_file().write_text(json.dumps({"volume_sottofondo": scritto}), encoding="utf-8")
                self.assertEqual(imp_mod.carica().volume_sottofondo, letto)


if __name__ == "__main__":
    unittest.main()
