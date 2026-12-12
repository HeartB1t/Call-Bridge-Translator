"""Cancellazione dell'eco (1.12): prove con una stanza simulata. Il microfono sente la call dalle casse (ritardo,
eco della stanza), i pacchetti arrivano da due thread a 50 ms con orari sfalsati, e a volte parli anche tu."""
import os
import queue
import sys
import time
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from test_pipeline_streaming import Registro, SintesiFinta, STTFinto, TraduttoreFinto  # noqa: E402

from vb.cancellazione_eco import CancellatoreEco  # noqa: E402
from vb.impostazioni import Impostazioni  # noqa: E402
from vb.pipeline_traduzione_live import PipelineVoiceBridge  # noqa: E402

FS = 16000
B = 800   # 50 ms, come la cattura


def voce(n, seme):
    r = np.random.default_rng(seme)
    x = np.convolve(r.standard_normal(n), [1, 0.8, 0.5], "same")
    return 0.1 * x * (0.5 + 0.5 * np.sin(2 * np.pi * 4 * np.arange(n) / FS))   # «sillabe» a 4 Hz


def db(a):
    return 10 * np.log10(np.mean(np.square(a)) + 1e-20)


def stanza(secondi=8, ritardo_eco=480, tu_da=None, ppm=0.0):
    rng = np.random.default_rng(1)
    n = FS * secondi
    call = voce(n, 2)
    h = np.zeros(ritardo_eco + 1200)
    h[ritardo_eco] = 0.6
    h[ritardo_eco + 100:] = 0.05 * rng.standard_normal(1100) * np.exp(-np.arange(1100) / 200)
    sentita = np.interp(np.arange(n) * (1 + ppm * 1e-6), np.arange(n), call) if ppm else call
    eco = np.convolve(sentita, h)[:n]
    tu = np.zeros(n)
    if tu_da is not None:
        tu[FS * tu_da:] = voce(n - FS * tu_da, 3)
    return call, eco, tu, eco + tu + 1e-4 * rng.standard_normal(n)


def passa(c, call, mic, tremolio=0.01, fase=0.02, buco=None):
    """Consegna a pacchetti da 50 ms come i due thread di cattura, in ordine di orario d'arrivo."""
    jr = np.random.default_rng(5)
    eventi = []
    for i in range(0, len(call), B):
        t = (i + B) / FS
        if buco is None or not (buco[0] * FS <= i < buco[1] * FS):    # loopback che tace: nessun pacchetto
            eventi.append((t + 0.005 + jr.uniform(0, tremolio), 0, i))
        eventi.append((t + fase + jr.uniform(0, tremolio), 1, i))
    eventi.sort()
    uscita = []
    for t, chi, i in eventi:
        if chi == 0:
            c.riferimento(call[i:i + B], t)
        else:
            blocco = mic[i:i + B]
            out = c.elabora(blocco, t)
            assert len(out) == len(blocco) and out.dtype == np.float32
            uscita.append(out)
    return np.concatenate(uscita)


class TestCancellazioneEco(unittest.TestCase):
    def test_toglie_l_eco_della_call(self):
        call, eco, _, mic = stanza()
        c = CancellatoreEco()
        out = passa(c, call, mic)
        d = int(round(c.ritardo_s * FS))
        attenuazione = db(mic[FS * 4:FS * 7]) - db(out[FS * 4 + d:FS * 7 + d])
        self.assertGreater(attenuazione, 30, "eco tolto in dB")

    def test_la_tua_voce_passa_quando_parlate_in_due(self):
        call, eco, tu, mic = stanza(tu_da=5)
        c = CancellatoreEco()
        out = passa(c, call, mic)
        d = int(round(c.ritardo_s * FS))
        s = FS * 5 + FS // 2
        o = out[s + d:]
        self.assertLess(db(o - tu[s:s + len(o)]) - db(tu[s:s + len(o)]), -20,
                        "differenza tra uscita e la tua voce (eco rimasta + voce rovinata)")

    def test_senza_call_il_microfono_resta_uguale(self):
        mic = voce(FS * 3, 7)
        c = CancellatoreEco()
        out = passa(c, np.zeros_like(mic), mic)
        d = int(round(c.ritardo_s * FS))
        np.testing.assert_allclose(out[d:], mic[:len(mic) - d], atol=1e-5)

    def test_ritardo_fisso_niente_zeri_in_mezzo(self):
        call, _, _, mic = stanza(secondi=3)
        c = CancellatoreEco()
        out = passa(c, np.zeros_like(call), mic, tremolio=0.03)
        d = int(round(c.ritardo_s * FS))
        np.testing.assert_allclose(out[d:], mic[:len(mic) - d], atol=1e-5)
        self.assertAlmostEqual(c.ritardo_s, 0.152, places=3)

    def test_eco_lunga_e_microfono_in_anticipo(self):
        for kw in ({"ritardo_eco": 1600}, {"fase": -0.03}):
            call, _, _, mic = stanza()
            if "ritardo_eco" in kw:
                call, _, _, mic = stanza(ritardo_eco=kw["ritardo_eco"])
            c = CancellatoreEco()
            out = passa(c, call, mic, fase=kw.get("fase", 0.02))
            d = int(round(c.ritardo_s * FS))
            self.assertGreater(db(mic[FS * 4:FS * 7]) - db(out[FS * 4 + d:FS * 7 + d]), 25, kw)

    def test_orologi_di_casse_e_microfono_diversi(self):
        """Casse e microfono su dispositivi diversi: gli orologi differiscono di qualche decina di parti per
        milione. Il filtro segue; l'eco resta comunque molto più bassa."""
        call, _, _, mic = stanza(secondi=20, ppm=20)
        c = CancellatoreEco()
        out = passa(c, call, mic)
        d = int(round(c.ritardo_s * FS))
        self.assertGreater(db(mic[FS * 10:FS * 19]) - db(out[FS * 10 + d:FS * 19 + d]), 15)

    def test_loopback_che_tace_e_riparte(self):
        """Quando nessuno suona Windows non manda pacchetti di loopback: alla ripresa ci si riallinea."""
        call, _, _, mic = stanza(secondi=10)
        call[FS * 4:FS * 6] = 0
        mic = np.convolve(call, np.r_[np.zeros(480), 0.6])[:len(call)]
        c = CancellatoreEco()
        out = passa(c, call, mic, buco=(4, 6))
        d = int(round(c.ritardo_s * FS))
        self.assertGreater(db(mic[FS * 8:FS * 9]) - db(out[FS * 8 + d:FS * 9 + d]), 15)
        self.assertGreaterEqual(c.riallineamenti, 1)

    def test_veloce_abbastanza(self):
        call, _, _, mic = stanza(secondi=4)
        c = CancellatoreEco()
        t0 = time.perf_counter()
        passa(c, call, mic)
        self.assertLess((time.perf_counter() - t0) / 4, 0.25, "secondi di calcolo per secondo di audio")


class TestCodaDopoIlTasto(unittest.TestCase):
    """Con l'eco acceso il microfono arriva 0,15 s in ritardo: al rilascio del tasto si aspetta la coda."""

    def pipeline(self, ritardo):
        p = PipelineVoiceBridge(Impostazioni(), STTFinto("ciao"), TraduttoreFinto("ciao"), SintesiFinta(),
                                lambda a, s: None, eventi=Registro())
        self.addCleanup(p.chiudi)
        p._q_mio = queue.Queue()     # la frase consegnata si legge qui, senza passare da Whisper
        p.ritardo_mio_s = ritardo
        return p

    def test_senza_eco_consegna_subito(self):
        p = self.pipeline(0.0)
        p.inizia_parlato()
        p.audio_mio(np.ones(800, np.float32))
        p.fine_parlato()
        self.assertEqual(len(p._q_mio.get_nowait()[1]), 800)

    def test_con_eco_aspetta_la_coda(self):
        p = self.pipeline(0.15)
        p.inizia_parlato()
        p.audio_mio(np.ones(800, np.float32))
        p.fine_parlato()
        self.assertTrue(p._q_mio.empty())
        self.assertTrue(p._mio_impegnato())
        p.audio_mio(np.full(800, 2, np.float32))
        p.audio_mio(np.full(800, 3, np.float32))     # 1600 campioni dopo il rilascio: la coda (2400) non c'è ancora
        self.assertTrue(p._q_mio.empty())
        p.audio_mio(np.full(800, 4, np.float32))
        audio = p._q_mio.get_nowait()[1]
        self.assertEqual(len(audio), 3200)
        self.assertEqual(audio[-1], 4)
        p.audio_mio(np.full(800, 5, np.float32))     # dopo: torna nel pre-roll, non nella frase
        self.assertTrue(p._q_mio.empty())

    def test_se_il_microfono_si_ferma_la_frase_parte_lo_stesso(self):
        p = self.pipeline(0.05)
        p.inizia_parlato()
        p.audio_mio(np.ones(800, np.float32))
        p.fine_parlato()
        self.assertEqual(len(p._q_mio.get(timeout=3)[1]), 800)
        self.assertTrue(p._q_mio.empty())

    def test_tasto_ripremuto_durante_la_coda(self):
        p = self.pipeline(0.15)
        p.inizia_parlato()
        p.audio_mio(np.ones(800, np.float32))
        p.fine_parlato()
        p.inizia_parlato()             # la prima frase parte com'è, la seconda comincia
        self.assertEqual(len(p._q_mio.get_nowait()[1]), 800)
        p.audio_mio(np.full(800, 2, np.float32))
        p.fine_parlato()
        for _ in range(3):
            p.audio_mio(np.full(800, 3, np.float32))
        self.assertEqual(len(p._q_mio.get_nowait()[1]), 800 + 2400)


class TestCollegamentoAudio(unittest.TestCase):
    """Con l'opzione accesa il microfono passa dal filtro e il filtro riceve quello che suonano le casse."""

    def scheda(self):
        from unittest import mock

        from test_modalita_interprete import CAVO, CAVO_A, CAVO_A_REC, CAVO_REC, CUFFIE, SoundcardFinta

        from vb import cattura_audio_windows as ca
        sc = SoundcardFinta(("Microfono (Jabra)", CAVO_REC, CAVO_A_REC), (CUFFIE, CAVO, CAVO_A))
        p = mock.patch.object(ca, "_sc", return_value=sc)
        p.start()
        self.addCleanup(p.stop)
        return ca, sc, CUFFIE, CAVO, CAVO_A_REC

    def test_spenta_come_prima(self):
        ca, sc, CUFFIE, CAVO, _ = self.scheda()
        a = ca.AudioWindows("", CUFFIE, CAVO)
        self.assertIsNone(a.eco)
        self.assertEqual(a.ritardo_mio_s, 0.0)

    def test_accesa_senza_interprete_riferimento_dalla_call(self):
        ca, sc, CUFFIE, CAVO, _ = self.scheda()
        a = ca.AudioWindows("", CUFFIE, CAVO, cancella_eco=True)
        self.assertAlmostEqual(a.ritardo_mio_s, 0.152, places=3)
        loro, mio = [], []
        a.avvia(loro.append, mio.append)
        self.addCleanup(a.ferma)
        self.assertEqual([t.name for t in a._thread], ["loopback", "microfono"])
        self.assertTrue(_attendi(lambda: len(loro) > 3 and len(mio) > 3))
        self.assertGreater(a.eco._rif_tot, 0, "il loopback della call alimenta il filtro")
        self.assertEqual(float(np.abs(mio[0][:2000]).max()), 0.0, "il microfono esce col ritardo fisso")

    def test_accesa_con_interprete_riferimento_dalle_cuffie(self):
        ca, sc, CUFFIE, CAVO, CAVO_A_REC = self.scheda()
        a = ca.AudioWindows("", CUFFIE, CAVO, CAVO_A_REC, CUFFIE, cancella_eco=True)
        self.assertIn((CUFFIE, True), sc.loopback_chiesti)
        a.avvia(lambda _: None, lambda _: None)
        self.addCleanup(a.ferma)
        self.assertEqual([t.name for t in a._thread], ["call-dal-cavo", "microfono", "eco-casse"])
        self.assertTrue(_attendi(lambda: a.eco._rif_tot > 0))


def _attendi(condizione, secondi=3.0):
    fine = time.monotonic() + secondi
    while time.monotonic() < fine:
        if condizione():
            return True
        time.sleep(0.02)
    return False


if __name__ == "__main__":
    unittest.main()
