"""Muto sulla barra (1.10.4): un solo interruttore, nell'ultimo punto prima del cavo verso la call."""
import os
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from vb.interprete_cuffie import MUTO, Mixer, MixerCuffie, silenzia_trama  # noqa: E402

APP = QApplication.instance() or QApplication([])


class Player:
    def __init__(self, uscita):
        self.uscita = uscita

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def play(self, trama):
        self.uscita.append(np.array(trama, copy=True))
        time.sleep(0.002)


class Cavo:
    def __init__(self):
        self.uscita = []

    def player(self, **kw):
        return Player(self.uscita)


class TestMuto(unittest.TestCase):
    def tearDown(self):
        MUTO.clear()

    def test_rampa_senza_clic(self):
        trama = np.ones(100, np.float32)
        self.assertIs(silenzia_trama(trama, False, False), trama)
        giu = silenzia_trama(trama, False, True)
        self.assertAlmostEqual(float(giu[0]), 1.0)
        self.assertAlmostEqual(float(giu[-1]), 0.0)
        self.assertEqual(float(np.abs(silenzia_trama(trama, True, True)).max()), 0.0)
        su = silenzia_trama(trama, True, False)
        self.assertAlmostEqual(float(su[0]), 0.0)

    def _flusso(self, verso_call):
        mixer = Mixer(1.0, ducking=0.0, riposo=1.0)   # voce diretta accesa
        cavo = Cavo()
        t = MixerCuffie(cavo, mixer, nome="prova", verso_call=verso_call)
        t.start()
        self.addCleanup(t.ferma)
        return mixer, cavo, t

    def test_col_muto_nel_cavo_non_va_niente(self):
        MUTO.set()   # prima di far partire il flusso: altrimenti la rampa può cadere dopo la prima trama (test instabile)
        mixer, cavo, t = self._flusso(verso_call=True)
        voce = np.full(48000 // 2, 0.5, np.float32)
        self.assertTrue(mixer.aggiungi_voce(voce))
        mixer.aggiungi_originale(np.full(4800, 0.5, np.float32))
        fine = time.monotonic() + 3
        while mixer.parla and time.monotonic() < fine:
            time.sleep(0.01)
        self.assertFalse(mixer.parla, "la voce tradotta si consuma anche col muto: la pipeline non resta appesa")
        time.sleep(0.05)
        t.ferma()
        t.join(1)
        dopo_la_rampa = cavo.uscita
        self.assertTrue(dopo_la_rampa)
        self.assertEqual(max(float(np.abs(x).max()) for x in dopo_la_rampa), 0.0)

    def test_le_cuffie_non_sono_toccate_dal_muto(self):
        mixer, cavo, t = self._flusso(verso_call=False)
        MUTO.set()
        mixer.aggiungi_voce(np.full(4800, 0.5, np.float32))
        fine = time.monotonic() + 2
        while mixer.parla and time.monotonic() < fine:
            time.sleep(0.01)
        t.ferma()
        t.join(1)
        self.assertGreater(max(float(np.abs(x).max()) for x in cavo.uscita), 0.0)

    def test_pulsante_sulla_barra(self):
        from vb.barra_sottotitoli import BarraSottotitoli
        from vb.impostazioni import Impostazioni
        from vb.ponte_segnali_qt import PonteEventi
        barra = BarraSottotitoli(Impostazioni(), PonteEventi())
        self.addCleanup(barra.close)
        scelte = []
        barra.muto_scelto.connect(scelte.append)
        self.assertFalse(barra.pulsante_muto.acceso, "si parte sempre senza muto")
        barra.pulsante_muto.click()
        barra.pulsante_muto.click()
        self.assertEqual(scelte, [True, False])
        self.assertIn("Muto", barra.pulsante_info.toolTip())

    def test_col_muto_il_livello_tu_resta_fermo(self):
        # 1.10.4 sul PC: col Muto la barretta «tu» si muoveva ancora e sembrava che la voce passasse.
        from vb.barra_sottotitoli import BarraSottotitoli
        from vb.impostazioni import Impostazioni
        from vb.ponte_segnali_qt import PonteEventi
        barra = BarraSottotitoli(Impostazioni(), PonteEventi())
        self.addCleanup(barra.close)
        barra.alterna_muto()
        barra.imposta_livello("mio", 0.3)
        barra.misuratore_mio.avanza(0.1)
        self.assertEqual(barra.misuratore_mio.valore, 0.0)
        self.assertTrue(barra.misuratore_mio.muto)
        self.assertIn("non va niente", barra.misuratore_mio.toolTip())
        barra.alterna_muto()
        barra.imposta_livello("mio", 0.3)
        barra.misuratore_mio.avanza(0.1)
        self.assertGreater(barra.misuratore_mio.valore, 0.0)

    def test_controllore_accende_e_spegne(self):
        import voice_bridge
        voice_bridge.Controllore.imposta_muto(True)
        self.assertTrue(MUTO.is_set())
        voice_bridge.Controllore.imposta_muto(False)
        self.assertFalse(MUTO.is_set())


if __name__ == "__main__":
    unittest.main()
