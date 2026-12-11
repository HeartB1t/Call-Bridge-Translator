"""Modalità interprete: mixer delle cuffie, voce della corsia "loro", dispositivi (finti), controlli d'instradamento."""
import os
import sys
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "collaudo"))
os.environ.setdefault("APPDATA", tempfile.mkdtemp())

from vb import cattura_audio_windows as ca  # noqa: E402
from vb import fabbrica_motori  # noqa: E402
from vb import interprete_cuffie as ic  # noqa: E402
from vb.impostazioni import Impostazioni  # noqa: E402
from vb.interprete_cuffie import (  # noqa: E402
    CENTRO, DUCKING, FREQ_MIXER, MAX_ORIGINALE, MAX_VOCE, PARTENZA, TEMPO_DISCESA, TEMPO_RISALITA, TENUTA, TRAMA,
    Mixer, MixerCuffie, cavo_virtuale, problemi_instradamento, stesso_cavo,
)
from vb.pipeline_traduzione_live import MAX_FRASI_VOCE_LORO, PipelineVoiceBridge  # noqa: E402
from vb.riconoscimento_whisper import Trascrizione  # noqa: E402
from vb.segmentatore_vad import FREQ  # noqa: E402
from vb.sintesi_vocale_motori import SintesiElevenLabs, SintesiPiper, SintesiSistema  # noqa: E402

CAVO = "CABLE Input (VB-Audio Virtual Cable)"
CAVO_REC = "CABLE Output (VB-Audio Virtual Cable)"
CAVO_A = "CABLE-A Input (VB-Audio Cable A)"
CAVO_A_REC = "CABLE-A Output (VB-Audio Cable A)"
CUFFIE = "Cuffie (Jabra Evolve2 65)"
MS = FREQ_MIXER // 1000


def attendi(cond, timeout=5.0):
    fine = time.monotonic() + timeout
    while time.monotonic() < fine:
        if cond():
            return True
        time.sleep(0.01)
    return False


def avviato(volume=0.2, valore=1.0) -> Mixer:
    """Un mixer con l'originale già partito (cuscinetto riempito) e un segnale costante in ingresso."""
    m = Mixer(volume)
    m.aggiungi_originale(np.full(PARTENZA, valore, np.float32))
    return m


def gira(m: Mixer, trame: int, valore=1.0) -> np.ndarray:
    """Fa girare il mixer rifornendo l'originale allo stesso ritmo (nessuna deriva)."""
    uscite = []
    for _ in range(trame):
        uscite.append(m.prossimo())
        m.aggiungi_originale(np.full(TRAMA, valore, np.float32))
    return np.concatenate(uscite)


# ------------------------------------------------------------------------------------------------ mixer
class TestMixerVolumeEDucking(unittest.TestCase):
    def test_originale_al_volume_impostato(self):
        m = avviato(0.2)
        out = gira(m, 10)
        np.testing.assert_allclose(out, 0.2, atol=1e-6)

    def test_volume_fuori_scala_viene_limitato(self):
        self.assertEqual(Mixer(3).volume_originale, 1.0)
        self.assertEqual(Mixer(-1).volume_originale, 0.0)
        m = avviato(0.0)
        np.testing.assert_array_equal(gira(m, 5), 0.0)

    def test_senza_originale_e_senza_voce_silenzio(self):
        np.testing.assert_array_equal(Mixer().prossimo(), np.zeros(TRAMA, np.float32))

    def test_originale_parte_solo_con_il_margine(self):
        m = Mixer(1.0)
        m.aggiungi_originale(np.ones(PARTENZA - TRAMA, np.float32))
        np.testing.assert_array_equal(m.prossimo(), 0.0, "sotto il margine si aspetta: partire subito darebbe buchi")
        self.assertEqual(m.buchi, 0, "l'attesa iniziale non è un buco")
        m.aggiungi_originale(np.ones(TRAMA, np.float32))
        np.testing.assert_allclose(m.prossimo(), 1.0)

    def test_la_voce_passa_intera_e_in_ordine(self):
        m = Mixer(0.2)
        voce = np.linspace(-0.5, 0.5, TRAMA * 3 + 100).astype(np.float32)
        self.assertTrue(m.aggiungi_voce(voce[:500]))
        self.assertTrue(m.aggiungi_voce(voce[500:]))
        self.assertTrue(m.parla)
        out = np.concatenate([m.prossimo() for _ in range(4)])
        np.testing.assert_allclose(out[:len(voce)], voce, atol=1e-7)
        np.testing.assert_array_equal(out[len(voce):], 0.0)
        self.assertFalse(m.parla)
        self.assertEqual(m.voce_in_coda_s, 0.0)

    def test_ducking_scende_con_una_rampa(self):
        m = avviato(0.2)
        gira(m, 5)
        m.aggiungi_voce(np.zeros(FREQ_MIXER, np.float32))  # 1 s di "voce" muta: in uscita resta solo l'originale
        out = gira(m, 25)
        self.assertAlmostEqual(float(out[0]), 0.2, places=3, msg="la rampa parte dal volume pieno, senza scalino")
        self.assertTrue(np.all(np.diff(out) <= 1e-7), "mentre la voce parla l'originale può solo scendere")
        np.testing.assert_allclose(out[-TRAMA:], 0.2 * DUCKING, atol=1e-6)
        sotto = int(np.argmax(out <= 0.2 * DUCKING + 1e-6))
        self.assertAlmostEqual(sotto / FREQ_MIXER, TEMPO_DISCESA, delta=0.021, msg="durata della discesa")
        # niente clic: il salto tra due campioni è quello di una rampa, non uno scalino
        self.assertLess(float(np.abs(np.diff(out)).max()), 0.2 * (1 - DUCKING) / (FREQ_MIXER * TEMPO_DISCESA) * 1.5)

    def test_ducking_tiene_tra_le_frasi_e_poi_risale(self):
        m = avviato(0.2)
        m.aggiungi_voce(np.zeros(FREQ_MIXER // 2, np.float32))
        gira(m, 25)                                    # 0,5 s: voce finita, originale abbassato
        tenuta = gira(m, TENUTA // TRAMA - 1)
        np.testing.assert_allclose(tenuta, 0.2 * DUCKING, atol=1e-6,
                                   err_msg="tra una frase e l'altra l'originale non deve risalire (pompaggio)")
        risalita = gira(m, int(TEMPO_RISALITA * 50) + 5)
        self.assertTrue(np.all(np.diff(risalita) >= -1e-7))
        np.testing.assert_allclose(risalita[-TRAMA:], 0.2, atol=1e-6)
        pieno = int(np.argmax(risalita >= 0.2 - 1e-6))
        self.assertAlmostEqual(pieno / FREQ_MIXER, TEMPO_RISALITA, delta=0.05)
        self.assertLess(float(np.abs(np.diff(risalita)).max()), 0.2 * (1 - DUCKING) / (FREQ_MIXER * TEMPO_RISALITA) * 1.5)

    def test_una_frase_subito_dopo_tiene_basso(self):
        m = avviato(0.2)
        m.aggiungi_voce(np.zeros(FREQ_MIXER // 2, np.float32))
        gira(m, 25 + 10)                               # voce finita da 200 ms
        m.aggiungi_voce(np.zeros(FREQ_MIXER // 2, np.float32))
        out = gira(m, 25)
        np.testing.assert_allclose(out, 0.2 * DUCKING, atol=1e-6)

    def test_cambio_di_volume_senza_scalino(self):
        m = avviato(0.2)
        gira(m, 5)
        m.volume_originale = 0.8
        out = gira(m, 3)
        self.assertAlmostEqual(float(out[0]), 0.2, places=3)
        self.assertLess(float(np.abs(np.diff(out)).max()), 0.01)
        np.testing.assert_allclose(out[-TRAMA:], 0.8, atol=1e-6)

    def test_somma_limitata_a_fondo_scala(self):
        m = avviato(1.0)
        m.aggiungi_voce(np.full(TRAMA, 0.9, np.float32))
        out = m.prossimo()
        self.assertLessEqual(float(out.max()), 1.0)
        m.aggiungi_voce(np.full(TRAMA, -3.0, np.float32))
        self.assertGreaterEqual(float(m.prossimo().min()), -1.0)

    def test_trama_di_lunghezza_diversa(self):
        m = avviato(0.5)
        self.assertEqual(len(m.prossimo(480)), 480)
        self.assertEqual(m.prossimo(1000).dtype, np.float32)


class TestMixerCode(unittest.TestCase):
    def test_tetto_dell_originale(self):
        m = Mixer()
        for _ in range(20):                            # 1 s catturato mentre nessuno suona
            m.aggiungi_originale(np.ones(ca.BLOCCO, np.float32))
            self.assertLessEqual(m.originale_in_coda_ms, MAX_ORIGINALE / MS)
        self.assertGreater(m.buttati_ms, 700)
        self.assertLessEqual(m.originale_in_coda_ms, MAX_ORIGINALE / MS)

    def test_oltre_il_tetto_si_torna_al_livello_normale_e_resta_il_piu_recente(self):
        m = Mixer(1.0)
        rampa = np.arange(MAX_ORIGINALE + 480, dtype=np.float32) / 1e5
        for i in range(0, len(rampa), 480):
            m.aggiungi_originale(rampa[i:i + 480])
        self.assertEqual(m.originale_in_coda_ms, CENTRO / MS, "il ritardo accumulato non deve restare lì")
        self.assertEqual(m.buttati_ms, (MAX_ORIGINALE + 480 - CENTRO) // MS)
        m._riempio = False
        out = m.prossimo()
        self.assertAlmostEqual(float(out[0]), float(rampa[-CENTRO]), places=5, msg="si butta il più vecchio")

    def test_tetto_della_voce(self):
        m = Mixer()
        secondo = np.zeros(FREQ_MIXER, np.float32)
        for _ in range(MAX_VOCE // FREQ_MIXER):
            self.assertTrue(m.aggiungi_voce(secondo))
        self.assertAlmostEqual(m.voce_in_coda_s, MAX_VOCE / FREQ_MIXER)
        self.assertFalse(m.aggiungi_voce(secondo), "oltre il tetto la frase si rifiuta: chi chiama la salta")
        self.assertAlmostEqual(m.voce_in_coda_s, MAX_VOCE / FREQ_MIXER, msg="la frase rifiutata non entra a metà")
        m.prossimo(FREQ_MIXER)
        self.assertTrue(m.aggiungi_voce(secondo), "appena c'è posto si riprende")

    def test_una_frase_lunghissima_da_sola_passa(self):
        m = Mixer()
        self.assertTrue(m.aggiungi_voce(np.zeros(MAX_VOCE + FREQ_MIXER, np.float32)))
        self.assertFalse(m.aggiungi_voce(np.zeros(10, np.float32)))

    def test_buco_poi_ripartenza_con_margine(self):
        m = avviato(1.0)
        for _ in range(PARTENZA // TRAMA - 1):
            np.testing.assert_allclose(m.prossimo(), 1.0)
        self.assertEqual(m.buchi, 0)
        m.prossimo()                                   # l'ultima trama piena
        m.prossimo()                                   # qui l'originale finisce
        self.assertEqual(m.buchi, 1)
        np.testing.assert_array_equal(m.prossimo(), 0.0)
        m.aggiungi_originale(np.ones(TRAMA, np.float32))
        np.testing.assert_array_equal(m.prossimo(), 0.0, "dopo un buco si aspetta di nuovo il margine")
        m.aggiungi_originale(np.ones(PARTENZA, np.float32))
        np.testing.assert_allclose(m.prossimo(), 1.0)
        self.assertEqual(m.buchi, 1, "un buco solo, non uno per trama")

    def test_ingressi_da_piu_thread(self):
        m = Mixer(0.5)
        ferma = threading.Event()

        def cattura():
            while not ferma.is_set():
                m.aggiungi_originale(np.ones(TRAMA, np.float32))

        def voce():
            while not ferma.is_set():
                m.aggiungi_voce(np.zeros(TRAMA, np.float32))

        thread = [threading.Thread(target=f, daemon=True) for f in (cattura, voce)]
        for t in thread:
            t.start()
        for _ in range(300):
            out = m.prossimo()
            self.assertEqual(len(out), TRAMA)
        ferma.set()
        for t in thread:
            t.join(2)
        self.assertEqual(m._n_originale, sum(len(b) for b in m._originale))
        self.assertEqual(m._n_voce, sum(len(b) for b in m._voce))


class TestMixerDeriva(unittest.TestCase):
    """Il cavo virtuale e le cuffie hanno due orologi: si simula la cattura che corre più o meno delle cuffie."""

    @staticmethod
    def simula(ppm: float, secondi: float, blocco: int = ca.BLOCCO) -> tuple[Mixer, list[float]]:
        m = Mixer(1.0)
        livelli = []
        t_cattura, passo_cattura = 0.0, blocco / (FREQ_MIXER * (1 + ppm * 1e-6))
        fase = 0
        for giro in range(int(secondi * 50)):
            t = giro * 0.02
            while t_cattura <= t:                      # tutti i blocchi catturati fin qui (50 ms l'uno, come dal vero)
                m.aggiungi_originale(np.sin(2 * np.pi * 440 * (fase + np.arange(blocco)) / FREQ_MIXER).astype(np.float32))
                fase += blocco
                t_cattura += passo_cattura
            m.prossimo()
            if t > 5:
                livelli.append(m.originale_in_coda_ms)
        return m, livelli

    def test_cattura_piu_veloce_delle_cuffie(self):
        m, livelli = self.simula(+1000, 180)           # 0,1%: molto più di due schede vere; 180 ms di deriva in 3 min
        self.assertEqual((m.buchi, m.buttati_ms), (0, 0), "la deriva va assorbita senza buchi né tagli")
        self.assertLess(max(livelli), MAX_ORIGINALE / MS * 0.75)
        self.assertLess(float(np.mean(livelli[-1500:])), 120, "il ritardo dell'originale non cresce nel tempo")

    def test_cattura_piu_lenta_delle_cuffie(self):
        m, livelli = self.simula(-1000, 180)
        self.assertEqual((m.buchi, m.buttati_ms), (0, 0))
        self.assertGreater(float(np.mean(livelli[-1500:])), 15, "il cuscinetto non si svuota")

    def test_orologi_uguali_resta_fermo(self):
        m, livelli = self.simula(0, 60)
        self.assertEqual((m.buchi, m.buttati_ms), (0, 0))
        self.assertLess(max(livelli) - min(livelli), 75, "oscilla solo dei blocchi da 50 ms meno una trama")
        self.assertGreater(min(livelli), 15, "margine per un thread in ritardo")

    def test_senza_correzione_la_stessa_deriva_fa_danni(self):
        # Controprova: è la correzione a tenere, non la simulazione a essere innocua.
        for ppm in (+1000, -1000):
            with mock.patch.object(ic, "CORREZIONE_MAX", 0.0):
                m, _ = self.simula(ppm, 180)
            self.assertGreater(m.buchi + m.buttati_ms, 0, f"{ppm} ppm")

    def test_la_correzione_non_supera_il_mezzo_per_cento_e_non_fa_clic(self):
        m = Mixer(1.0)
        fase = 0
        uscite = []
        for giro in range(500):                        # 10 s con la cattura dell'1 per mille più veloce
            n = TRAMA + 1
            m.aggiungi_originale(np.sin(2 * np.pi * 200 * (fase + np.arange(n)) / FREQ_MIXER).astype(np.float32))
            fase += n
            uscite.append(m.prossimo())
        out = np.concatenate(uscite[100:])
        # una sinusoide a 200 Hz ha salti tra campioni di al più 2π·200/48000; uno scalino sarebbe ben più alto
        self.assertLess(float(np.abs(np.diff(out)).max()), 2 * np.pi * 200 / FREQ_MIXER * 1.2)
        zeri = np.count_nonzero((out[:-1] < 0) & (out[1:] >= 0))
        self.assertAlmostEqual(zeri / (len(out) / FREQ_MIXER), 200, delta=200 * 0.006, msg="intonazione entro lo 0,5%")


class AltoparlanteFinto:
    """Come uno speaker di soundcard: player(...) dà un oggetto con play(blocco) bloccante."""

    def __init__(self, nome=CUFFIE, guasto_dopo=0):
        self.name = nome
        self.trame: list[np.ndarray] = []
        self.suonati: list[tuple[int, int]] = []   # play() diretto (microfono virtuale): (campioni, frequenza)
        self.aperto = None
        self.chiuso = threading.Event()
        self.guasto_dopo = guasto_dopo

    def player(self, samplerate, blocksize=None, **_):
        self.aperto = (samplerate, blocksize)
        fuori = self

        class Player:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                fuori.chiuso.set()
                return False

            def play(self, dati):
                if fuori.guasto_dopo and len(fuori.trame) >= fuori.guasto_dopo:
                    raise OSError("cuffie scollegate")
                fuori.trame.append(np.array(dati))
                time.sleep(0.002)

        return Player()

    def play(self, dati, samplerate):
        self.suonati.append((len(dati), samplerate))

    def tutto(self) -> np.ndarray:
        return np.concatenate(list(self.trame)) if self.trame else np.zeros(0, np.float32)


class TestMixerCuffie(unittest.TestCase):
    def test_suona_trame_da_20_ms_a_48k_e_si_ferma(self):
        cuffie, m = AltoparlanteFinto(), Mixer(0.2)
        t = MixerCuffie(cuffie, m)
        t.start()
        m.aggiungi_voce(np.full(TRAMA * 3, 0.25, np.float32))
        self.assertTrue(attendi(lambda: np.count_nonzero(cuffie.tutto()) == TRAMA * 3))
        self.assertEqual(cuffie.aperto[0], FREQ_MIXER)
        self.assertLessEqual(cuffie.aperto[1], FREQ_MIXER // 10, "buffer corto: l'originale non va ritardato")
        self.assertEqual({len(b) for b in cuffie.trame}, {TRAMA})
        t.ferma()
        self.assertTrue(cuffie.chiuso.wait(2), "l'uscita va chiusa")
        t.join(2)
        self.assertFalse(t.is_alive())

    def test_uscita_guasta_avvisa_una_volta_e_non_esplode(self):
        avvisi = []
        t = MixerCuffie(AltoparlanteFinto(guasto_dopo=3), Mixer(), avvisi.append)
        with self.assertLogs("voicebridge.interprete", "ERROR"):
            t.start()
            t.join(2)
        self.assertFalse(t.is_alive())
        self.assertEqual(len(avvisi), 1)
        self.assertIn("cuffia", avvisi[0])


# ------------------------------------------------------------------------------------------------ nomi dei cavi
class TestStessoCavo(unittest.TestCase):
    def test_voicemeeter(self):
        # Nessun "cable" nel nome e capi con nomi diversi: li lega il driver tra parentesi.
        vaio_in, aux_in = "Voicemeeter Input (VB-Audio Voicemeeter VAIO)", "Voicemeeter AUX Input (VB-Audio Voicemeeter AUX VAIO)"
        for uscita_vaio in ("VoiceMeeter Output (VB-Audio VoiceMeeter VAIO)", "Voicemeeter Out B1 (VB-Audio Voicemeeter VAIO)"):
            self.assertTrue(cavo_virtuale(uscita_vaio))
            self.assertTrue(stesso_cavo(uscita_vaio, vaio_in), uscita_vaio)
            self.assertFalse(stesso_cavo(uscita_vaio, aux_in), "VAIO e AUX sono due cavi")
            self.assertFalse(stesso_cavo(uscita_vaio, CAVO))
        self.assertTrue(stesso_cavo("Voicemeeter Out B2 (VB-Audio Voicemeeter AUX VAIO)", aux_in))
        self.assertTrue(stesso_cavo("Voicemeeter Out B1", "Voicemeeter Input"), "nomi accorciati")
        # cuffie su un ingresso di Voicemeeter: è un cavo virtuale, non delle cuffie
        p = problemi_instradamento(CAVO_A_REC, True, CAVO, vaio_in)
        self.assertEqual(len(p), 1)
        self.assertIn("cavo virtuale", p[0])
        # Voicemeeter come secondo cavo, con le cuffie vere: tutto a posto
        self.assertEqual(problemi_instradamento("Voicemeeter Out B1 (VB-Audio Voicemeeter VAIO)", True, CAVO, CUFFIE), [])
        # e le cuffie sullo stesso VAIO da cui si cattura: eco
        p = problemi_instradamento("Voicemeeter Out B1 (VB-Audio Voicemeeter VAIO)", True, CAVO, vaio_in)
        self.assertIn("eco", p[0])

    def test_hi_fi_cable_predefinito(self):
        from vb.impostazioni import CATTURA_LORO_PREDEFINITA
        self.assertEqual(Impostazioni().cattura_loro, "Hi-Fi Cable Output (VB-Audio Hi-Fi Cable)")
        self.assertEqual(CATTURA_LORO_PREDEFINITA, Impostazioni().cattura_loro)
        self.assertEqual(problemi_instradamento(CATTURA_LORO_PREDEFINITA, True, CAVO, CUFFIE), [])
        self.assertTrue(problemi_instradamento(CATTURA_LORO_PREDEFINITA, True, CAVO,
                                               "Hi-Fi Cable Input (VB-Audio Hi-Fi Cable)"))

    def test_due_capi_dello_stesso_cavo(self):
        self.assertTrue(stesso_cavo(CAVO_REC, CAVO))
        self.assertTrue(stesso_cavo(CAVO_A_REC, CAVO_A))
        self.assertTrue(stesso_cavo("CABLE-B Output (VB-Audio Cable B)", "CABLE-B Input (VB-Audio Cable B)"))
        self.assertTrue(stesso_cavo("cable-a output (vb-audio cable a)", CAVO_A), "maiuscole a caso")
        self.assertTrue(stesso_cavo("CABLE Output", "CABLE Input"), "nomi accorciati")
        self.assertTrue(stesso_cavo(CAVO_REC, "CABLE In 16ch (VB-Audio Virtual Cable)"), "il capo a 16 canali")
        self.assertTrue(stesso_cavo("Hi-Fi Cable Output (VB-Audio Hi-Fi Cable)", "Hi-Fi Cable Input (VB-Audio Hi-Fi Cable)"))

    def test_cavi_diversi(self):
        self.assertFalse(stesso_cavo(CAVO_A_REC, CAVO), "A e il cavo base sono due cavi: è la configurazione giusta")
        self.assertFalse(stesso_cavo(CAVO_REC, CAVO_A))
        self.assertFalse(stesso_cavo(CAVO_A_REC, "CABLE-B Input (VB-Audio Cable B)"))
        self.assertFalse(stesso_cavo(CAVO_REC, "Hi-Fi Cable Input (VB-Audio Hi-Fi Cable)"))

    def test_dispositivi_veri_non_sono_cavi(self):
        self.assertFalse(stesso_cavo(CUFFIE, CUFFIE), "due volte le stesse cuffie non è un cavo virtuale")
        self.assertFalse(stesso_cavo("Microfono (Realtek Audio)", "Altoparlanti (Realtek Audio)"))
        self.assertFalse(stesso_cavo("", ""))
        self.assertFalse(stesso_cavo(CAVO_REC, ""))
        self.assertEqual(cavo_virtuale(CUFFIE), "")
        self.assertEqual(cavo_virtuale("Cuffie (USB-C Cable Audio)"), "", "'cable' nel nome di una scheda vera")
        self.assertEqual(cavo_virtuale(CAVO_A), "cable-a vb-audio cable a")


class TestProblemiInstradamento(unittest.TestCase):
    def test_configurazione_giusta(self):
        self.assertEqual(problemi_instradamento(CAVO_A_REC, True, CAVO, CUFFIE), [])
        self.assertEqual(problemi_instradamento(CAVO_A_REC, True, CAVO, ""), [], "cuffie predefinite: non si giudica")

    def test_secondo_cavo_assente(self):
        p = problemi_instradamento(CAVO_A_REC, False, CAVO, CUFFIE)
        self.assertEqual(len(p), 1)
        for pezzo in ("Hi-Fi Cable", "gratuito", "passo 2", "Hi-Fi Cable Input", "Hi-Fi Cable Output", "altoparlante"):
            self.assertIn(pezzo, p[0])

    def test_cattura_dal_capo_del_microfono_virtuale(self):
        p = problemi_instradamento(CAVO_REC, True, CAVO, CUFFIE)
        self.assertEqual(len(p), 1)
        self.assertIn("eco", p[0])
        self.assertIn("Hi-Fi Cable Input", p[0])

    def test_cuffie_su_un_cavo(self):
        nella_call = problemi_instradamento(CAVO_A_REC, True, CAVO, CAVO)
        self.assertIn("finirebbe nella call", nella_call[0])
        anello = problemi_instradamento(CAVO_A_REC, True, CAVO, CAVO_A)
        self.assertIn("eco", anello[0])
        altro = problemi_instradamento(CAVO_A_REC, True, CAVO, "CABLE-B Input (VB-Audio Cable B)")
        self.assertIn("non sentiresti niente", altro[0])

    def test_due_problemi_insieme(self):
        self.assertEqual(len(problemi_instradamento(CAVO_REC, True, CAVO, CAVO_A)), 2)


# ------------------------------------------------------------------------------------------------ cattura
class MicrofonoFinto:
    """Come un microfono di soundcard: dà blocchi stereo costanti, a tempo."""

    def __init__(self, nome, valore=0.5):
        self.name, self.valore = nome, valore
        self.letti = 0

    def recorder(self, samplerate, blocksize=None, **_):
        fuori = self

        class Rec:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def record(self, numframes):
                time.sleep(0.002)
                fuori.letti += 1
                return np.full((numframes, 2), fuori.valore, np.float32)

        return Rec()


class TestRegistratoreGrezzo(unittest.TestCase):
    def avvia(self, on_blocco, on_grezzo):
        r = ca._Registratore(MicrofonoFinto(CAVO_A_REC), on_blocco, "prova", on_grezzo=on_grezzo)
        r.start()
        self.addCleanup(r.ferma)
        return r

    def test_il_grezzo_e_mono_a_48k_e_il_resto_a_16k(self):
        grezzi, a16 = [], []
        self.avvia(a16.append, grezzi.append)
        self.assertTrue(attendi(lambda: grezzi and a16))
        self.assertEqual((grezzi[0].ndim, len(grezzi[0]), grezzi[0].dtype), (1, ca.BLOCCO, np.float32))
        self.assertEqual(len(a16[0]), ca.BLOCCO * FREQ // ca.FREQ_DISPOSITIVO)

    def test_il_grezzo_non_aspetta_l_elaborazione(self):
        grezzi = []
        sblocca = threading.Event()
        self.addCleanup(sblocca.set)
        self.avvia(lambda b: sblocca.wait(3), grezzi.append)
        self.assertTrue(attendi(lambda: len(grezzi) > 20),
                        "l'originale va alle cuffie dal thread che legge, anche se Whisper/VAD sono fermi")

    def test_un_errore_nel_grezzo_non_ferma_la_cattura(self):
        a16 = []

        def guasto(_):
            raise ValueError("mixer rotto")

        with self.assertLogs("voicebridge.audio", "ERROR") as registro:
            r = self.avvia(a16.append, guasto)
            self.assertTrue(attendi(lambda: len(a16) > 5))
        self.assertEqual(len(registro.records), 1, "un solo errore nel log, non uno ogni 50 ms")
        self.assertIsNone(r.on_grezzo)

    def test_senza_grezzo_tutto_come_prima(self):
        a16 = []
        r = ca._Registratore(MicrofonoFinto("Microfono"), a16.append, "prova")
        r.start()
        self.addCleanup(r.ferma)
        self.assertTrue(attendi(lambda: a16))
        self.assertIsNone(r.on_grezzo)


class SoundcardFinta:
    def __init__(self, microfoni, uscite, predefinita=CUFFIE):
        self.microfoni = [MicrofonoFinto(n) for n in microfoni]
        self.uscite = [AltoparlanteFinto(n) for n in uscite]
        self.predefinita = predefinita
        self.loopback_chiesti = []

    def all_microphones(self, **_):
        return self.microfoni

    def all_speakers(self):
        return self.uscite

    def default_microphone(self):
        return self.microfoni[0]

    def default_speaker(self):
        return next(u for u in self.uscite if u.name == self.predefinita)

    def get_microphone(self, id, include_loopback=False):  # noqa: A002 - è la firma di soundcard
        self.loopback_chiesti.append((id, include_loopback))
        return MicrofonoFinto(f"loopback di {id}", valore=0.25)


class TestAudioWindows(unittest.TestCase):
    def scheda(self, microfoni=("Microfono (Jabra)", CAVO_REC, CAVO_A_REC), uscite=(CUFFIE, CAVO, CAVO_A), **k):
        sc = SoundcardFinta(microfoni, uscite, **k)
        p = mock.patch.object(ca, "_sc", return_value=sc)
        p.start()
        self.addCleanup(p.stop)
        return sc

    def uscita(self, sc, nome):
        return next(u for u in sc.uscite if u.name == nome)

    # ---- modalità spenta: come prima ----
    def test_senza_interprete_si_cattura_in_loopback(self):
        sc = self.scheda()
        a = ca.AudioWindows("", CUFFIE, CAVO)
        self.assertFalse(a.interprete)
        self.assertEqual(sc.loopback_chiesti, [(CUFFIE, True)])
        self.assertEqual(a.loopback.name, f"loopback di {CUFFIE}")
        self.assertIsNone(a.mixer)
        self.assertFalse(a.riproduci_cuffie(np.zeros(100, np.float32), 16000), "senza mixer niente voce in cuffia")
        loro, mio = [], []
        a.avvia(loro.append, mio.append)
        self.addCleanup(a.ferma)
        self.assertTrue(attendi(lambda: loro and mio))
        self.assertEqual([t.name for t in a._thread], ["loopback", "microfono"])
        self.assertIsNone(a._thread[0].on_grezzo)
        self.assertEqual(self.uscita(sc, CUFFIE).trame, [], "Call Bridge non suona niente in cuffia")

    def test_senza_interprete_gli_errori_di_prima(self):
        self.scheda(uscite=(CUFFIE,))
        self.assertTrue(ca.AudioWindows("", "", CAVO).senza_cavo)   # 1.7.8: si parte con i soli sottotitoli
        self.scheda()
        with self.assertRaisesRegex(RuntimeError, "eco"):
            ca.AudioWindows("", CAVO, CAVO)

    def test_senza_interprete_il_secondo_cavo_non_serve(self):
        self.scheda(microfoni=("Microfono (Jabra)", CAVO_REC), uscite=(CUFFIE, CAVO))
        ca.AudioWindows("", "", CAVO)  # non deve sollevare

    # ---- modalità accesa ----
    def test_interprete_cattura_dal_cavo_come_microfono(self):
        sc = self.scheda()
        a = ca.AudioWindows("", CUFFIE, CAVO, CAVO_A_REC, CUFFIE, 30)
        self.assertTrue(a.interprete)
        self.assertEqual(sc.loopback_chiesti, [], "mai in loopback: riascolterebbe la propria voce italiana")
        self.assertEqual(a.loopback.name, CAVO_A_REC)
        self.assertEqual(a.cuffie.name, CUFFIE)
        self.assertAlmostEqual(a.mixer.volume_originale, 0.30)

    def test_interprete_cuffie_vuote_uscita_predefinita(self):
        self.scheda()
        self.assertEqual(ca.AudioWindows("", "", CAVO, CAVO_A_REC).cuffie.name, CUFFIE)

    def test_secondo_cavo_assente_messaggio_chiaro(self):
        self.scheda(microfoni=("Microfono (Jabra)", CAVO_REC), uscite=(CUFFIE, CAVO))
        with self.assertRaises(RuntimeError) as e:
            ca.AudioWindows("", "", CAVO, CAVO_A_REC, CUFFIE)
        testo = str(e.exception)
        for pezzo in ("Modalità interprete", "Hi-Fi Cable", "altoparlante", "Hi-Fi Cable Input", "Hi-Fi Cable Output"):
            self.assertIn(pezzo, testo)

    def test_cattura_non_impostata_non_ripiega_sul_microfono(self):
        self.scheda()
        with self.assertRaisesRegex(RuntimeError, "Configura Call Bridge"):
            ca.AudioWindows("", "", CAVO, "")

    def test_cattura_dal_cavo_del_microfono_virtuale_e_eco(self):
        self.scheda()
        with self.assertRaisesRegex(RuntimeError, "eco") as e:
            ca.AudioWindows("", "", CAVO, CAVO_REC, CUFFIE)
        self.assertIn("ritradurrebbe", str(e.exception))

    def test_cuffie_su_un_cavo_virtuale(self):
        self.scheda()
        with self.assertRaisesRegex(RuntimeError, "finirebbe nella call"):
            ca.AudioWindows("", "", CAVO, CAVO_A_REC, CAVO)
        with self.assertRaisesRegex(RuntimeError, "eco"):
            ca.AudioWindows("", "", CAVO, CAVO_A_REC, CAVO_A)

    def test_uscita_predefinita_di_windows_su_un_cavo(self):
        # VB-Cable installandosi si mette spesso come uscita predefinita: con "cuffie = predefinito" sarebbe un anello.
        self.scheda(predefinita=CAVO_A)
        with self.assertRaisesRegex(RuntimeError, "Modalità interprete.*eco"):
            ca.AudioWindows("", "", CAVO, CAVO_A_REC, "")

    def test_microfono_virtuale_assente_si_parte_senza_voce_nella_call(self):
        # 1.7.8: senza il primo cavo (per esempio in attesa del riavvio) la barra parte lo stesso con i
        # sottotitoli; prima si fermava con «installa VB-Cable (vb-audio.com/Cable)».
        self.scheda(uscite=(CUFFIE, CAVO_A))
        a = ca.AudioWindows("", "", CAVO, CAVO_A_REC, CUFFIE)
        self.assertTrue(a.senza_cavo)
        a.riproduci(np.zeros(1600, dtype=np.float32), 16000)   # niente cavo: non fa niente e non si rompe

    def test_interprete_originale_in_cuffia_e_16k_alla_pipeline(self):
        sc = self.scheda()
        a = ca.AudioWindows("", "", CAVO, CAVO_A_REC, CUFFIE, 20)
        loro, mio = [], []
        a.avvia(loro.append, mio.append)
        self.addCleanup(a.ferma)
        cuffie = self.uscita(sc, CUFFIE)
        self.assertTrue(attendi(lambda: loro and mio and np.count_nonzero(cuffie.tutto()) > TRAMA * 5))
        self.assertEqual(len(loro[0]), ca.BLOCCO * FREQ // ca.FREQ_DISPOSITIVO, "Whisper riceve sempre 16 kHz")
        suonato = cuffie.tutto()
        np.testing.assert_allclose(suonato[np.nonzero(suonato)[0][0]:][:TRAMA * 3], 0.5 * 0.2, atol=1e-5,
                                   err_msg="l'originale (0,5) arriva in cuffia al 20%")
        # dalla 1.10 il microfono virtuale è un flusso continuo: con la voce diretta spenta solo silenzio
        self.assertFalse(any(np.count_nonzero(t) for t in self.uscita(sc, CAVO).trame),
                         "l'originale non va mai nel microfono virtuale")

    def test_interprete_voce_in_cuffia_mai_nel_microfono_virtuale(self):
        sc = self.scheda()
        a = ca.AudioWindows("", "", CAVO, CAVO_A_REC, CUFFIE, 0)
        a.avvia(lambda b: None, lambda b: None)
        self.addCleanup(a.ferma)
        t = time.monotonic()
        self.assertIs(a.riproduci_cuffie(np.full(22050, 0.3, np.float32), 22050), True)
        self.assertLess(time.monotonic() - t, 0.2, "accodare non blocca: la voce dura 1 s")
        cuffie, virtuale = self.uscita(sc, CUFFIE), self.uscita(sc, CAVO)
        self.assertTrue(attendi(lambda: np.count_nonzero(cuffie.tutto()) >= FREQ_MIXER - 10, 8))
        self.assertFalse(any(np.count_nonzero(t) for t in virtuale.trame), "la voce in cuffia mai nella call")
        a.riproduci(np.full(1600, 0.4, np.float32), 16000)   # la tua voce inglese: solo nel microfono virtuale
        self.assertTrue(any(np.max(t) > 0.3 for t in virtuale.trame))

    def test_coda_voce_piena_restituisce_false(self):
        self.scheda()
        a = ca.AudioWindows("", "", CAVO, CAVO_A_REC, CUFFIE)
        lungo = np.zeros(FREQ * 7, np.float32)
        self.assertTrue(a.riproduci_cuffie(lungo, FREQ))
        self.assertFalse(a.riproduci_cuffie(lungo, FREQ))

    def test_errore_delle_cuffie_arriva_a_chi_ascolta(self):
        sc = self.scheda()
        self.uscita(sc, CUFFIE).guasto_dopo = 2
        a = ca.AudioWindows("", "", CAVO, CAVO_A_REC, CUFFIE)
        errori = []
        a.on_errore = errori.append
        with self.assertLogs("voicebridge.interprete", "ERROR"):
            a.avvia(lambda b: None, lambda b: None)
            self.addCleanup(a.ferma)
            self.assertTrue(attendi(lambda: errori))
        self.assertIn("cuffia", errori[0])

    def test_ferma_spegne_anche_le_cuffie(self):
        sc = self.scheda()
        a = ca.AudioWindows("", "", CAVO, CAVO_A_REC, CUFFIE)
        a.avvia(lambda b: None, lambda b: None)
        a.ferma()
        self.assertTrue(self.uscita(sc, CUFFIE).chiuso.wait(2))


# ------------------------------------------------------------------------------------------------ pipeline
class STT:
    def __init__(self, testo, lingua="en"):
        self.testo, self.lingua = testo, lingua

    def trascrivi(self, audio, lingua=None, **_):
        return Trascrizione(self.testo, lingua or self.lingua)


class Traduttore:
    def __init__(self, uscita, cloud=False, ritardo=0.0, pezzo=5):
        self.uscita, self.cloud, self.ritardo, self.pezzo = uscita, cloud, ritardo, pezzo
        self.ricevuto, self.fine = [], None

    def traduci_stream(self, testo, da, a):
        self.ricevuto.append((testo, da, a))
        out = self.uscita(testo) if callable(self.uscita) else self.uscita
        for i in range(0, len(out), self.pezzo):
            time.sleep(self.ritardo)
            yield out[i:i + self.pezzo]
        self.fine = time.monotonic()


class Voce:
    cloud = False

    def __init__(self, guasta=False, sr=22050, ritardo=0.0):
        self.guasta, self.sr, self.ritardo = guasta, sr, ritardo
        self.dette: list[tuple[str, str]] = []
        self.thread: set[str] = set()

    def sintetizza(self, testo, lingua):
        self.thread.add(threading.current_thread().name)
        if self.guasta:
            raise RuntimeError("voce mancante")
        time.sleep(self.ritardo)
        self.dette.append((testo, lingua))
        return np.full(2205, 0.1, np.float32), self.sr


class Registro:
    def __init__(self):
        self.eventi, self.lock = [], threading.Lock()

    def __getattr__(self, nome):
        def registra(*a):
            with self.lock:
                self.eventi.append((nome, a, time.monotonic()))
        return registra

    def di(self, nome):
        with self.lock:
            return [a for n, a, _ in self.eventi if n == nome]


TRE_FRASI = "Abbiamo isolato il server. Il ticket resta aperto fino a domani. Vi aggiorno appena possibile."
ORIGINALE = "We isolated the server. The ticket stays open until tomorrow. I will update you as soon as possible."


def finale(p):
    p._q_loro.put(("finale", np.zeros(FREQ, np.float32)))


class TestVoceLoro(unittest.TestCase):
    def costruisci(self, stt, trad, voce_loro="si", riserva_loro=None, riproduci_loro="si", riproduci_mio=None, **imp):
        self.in_cuffia: list[tuple[int, int, float]] = []
        self.nella_call: list[float] = []
        self.reg = Registro()
        self.voce_mia = Voce(sr=16000)
        self.voce_loro = Voce() if voce_loro == "si" else voce_loro
        imp.setdefault("modalita_interprete", True)
        p = PipelineVoiceBridge(
            Impostazioni(**imp), stt, trad, self.voce_mia,
            riproduci_mio or (lambda audio, sr: self.nella_call.append(time.monotonic())),
            eventi=self.reg, sintesi_loro=self.voce_loro, sintesi_loro_riserva=riserva_loro,
            riproduci_loro=(lambda audio, sr: self.in_cuffia.append((len(audio), sr, time.monotonic())))
            if riproduci_loro == "si" else riproduci_loro)
        self.addCleanup(p.chiudi)
        return p

    def definitivi(self):
        return [a for a in self.reg.di("sottotitolo_loro") if a[2]]

    def test_ogni_frase_parte_appena_e_completa(self):
        trad = Traduttore(TRE_FRASI, ritardo=0.03, pezzo=4)
        p = self.costruisci(STT(ORIGINALE), trad)
        finale(p)
        self.assertTrue(attendi(lambda: len(self.in_cuffia) == 3))
        self.assertEqual(self.voce_loro.dette, [("Abbiamo isolato il server.", "it"),
                                                ("Il ticket resta aperto fino a domani.", "it"),
                                                ("Vi aggiorno appena possibile.", "it")])
        self.assertLess(self.in_cuffia[0][2], trad.fine - 0.3,
                        "la prima frase va in cuffia mentre la traduzione delle altre è ancora in corso")
        self.assertLess(self.in_cuffia[1][2], trad.fine)
        self.assertEqual(self.in_cuffia[0][:2], (2205, 22050), "audio e frequenza della voce passano così come sono")
        self.assertEqual(trad.ricevuto, [(ORIGINALE, "en", "it")], "una sola traduzione per sottotitoli e voce")
        self.assertEqual(self.voce_mia.dette, [], "la voce per la call non c'entra")
        self.assertEqual(self.nella_call, [], "niente di ciò che dice l'interlocutore torna nella call")
        self.assertTrue(attendi(lambda: len(p.metriche_loro) == 3))
        self.assertLess(p.metriche_loro[0]["voce"], 1000)

    def test_i_sottotitoli_restano_come_prima(self):
        trad = Traduttore(TRE_FRASI, ritardo=0.005)
        p = self.costruisci(STT(ORIGINALE), trad)
        finale(p)
        self.assertTrue(attendi(self.definitivi))
        sub = self.reg.di("sottotitolo_loro")
        self.assertGreater(len(sub), 5, "il sottotitolo cresce mentre arriva la traduzione")
        self.assertEqual(sub[-1], (TRE_FRASI, ORIGINALE, True))
        self.assertEqual([a[2] for a in sub].count(True), 1)
        testi = [a[0] for a in sub]
        self.assertTrue(all(b.startswith(a[:10]) for a, b in zip(testi, testi[1:])))
        # gli stessi identici eventi della modalità spenta
        spenta = self.costruisci(STT(ORIGINALE), Traduttore(TRE_FRASI), modalita_interprete=False)
        finale(spenta)
        self.assertTrue(attendi(self.definitivi))
        self.assertEqual(self.reg.di("sottotitolo_loro"), sub)

    def test_se_parla_nella_mia_lingua_niente_voce(self):
        trad = Traduttore("no")
        p = self.costruisci(STT("Buongiorno a tutti, cominciamo.", "it"), trad)
        finale(p)
        self.assertTrue(attendi(lambda: self.reg.di("sottotitolo_loro")))
        time.sleep(0.2)
        self.assertEqual(self.reg.di("sottotitolo_loro"), [("Buongiorno a tutti, cominciamo.", "", True)])
        self.assertEqual((self.voce_loro.dette, self.in_cuffia, trad.ricevuto), ([], [], []),
                         "l'italiano lo senti già dall'originale: ridirlo sarebbe un'eco")

    def test_modalita_spenta_nessuna_voce(self):
        p = self.costruisci(STT(ORIGINALE), Traduttore(TRE_FRASI), modalita_interprete=False)
        self.assertFalse(p.voce_loro_attiva)
        self.assertNotIn("_lavora_voce_loro", [t.name for t in p._thread], "nemmeno il thread parte")
        finale(p)
        self.assertTrue(attendi(self.definitivi))
        time.sleep(0.2)
        self.assertEqual((self.voce_loro.dette, self.in_cuffia), ([], []))

    def test_modalita_accesa_ma_senza_voce_o_senza_cuffie_solo_sottotitoli(self):
        for mancante in ({"voce_loro": None}, {"riproduci_loro": None}):
            p = self.costruisci(STT(ORIGINALE), Traduttore(TRE_FRASI), **mancante)
            self.assertFalse(p.voce_loro_attiva)
            finale(p)
            self.assertTrue(attendi(self.definitivi))
            self.assertEqual(self.in_cuffia, [])

    def test_i_parziali_non_si_dicono(self):
        p = self.costruisci(STT("We isolated the"), Traduttore("Abbiamo isolato il"))
        p._q_loro.put(("parziale", np.zeros(FREQ, np.float32)))
        self.assertTrue(attendi(lambda: self.reg.di("sottotitolo_loro")))
        time.sleep(0.2)
        self.assertEqual(self.definitivi(), [])
        self.assertEqual(self.voce_loro.dette, [], "un parziale cambia al giro dopo: dirlo vorrebbe dire ripetersi")

    def test_voce_su_un_thread_suo_non_quello_della_call(self):
        p = self.costruisci(STT(ORIGINALE), Traduttore(TRE_FRASI))
        finale(p)
        self.assertTrue(attendi(lambda: len(self.in_cuffia) == 3))
        self.assertEqual(self.voce_loro.thread, {"_lavora_voce_loro"})
        self.assertIsNot(p._q_voce_loro, p._q_sintesi)

    def test_la_call_bloccata_non_ferma_la_voce_in_cuffia(self):
        blocco = threading.Event()
        self.addCleanup(blocco.set)
        stt = SimpleNamespace(trascrivi=lambda audio, lingua=None, **_: Trascrizione(
            "Va bene, procedi pure." if lingua == "it" else ORIGINALE, lingua or "en"))
        trad = Traduttore(lambda t: "Okay, go ahead." if t.startswith("Va bene") else TRE_FRASI)
        p = self.costruisci(stt, trad, riproduci_mio=lambda a, s: (self.nella_call.append(1), blocco.wait(5)))
        p.inizia_parlato()
        for _ in range(10):
            p.audio_mio(np.full(FREQ // 10, 0.05, np.float32))
        p.fine_parlato()
        self.assertTrue(attendi(lambda: self.nella_call), "la tua frase sta suonando nel microfono virtuale (bloccato)")
        finale(p)
        self.assertTrue(attendi(lambda: len(self.in_cuffia) == 3),
                        "mentre la tua voce inglese suona nella call, la voce italiana arriva lo stesso in cuffia")

    def test_le_cuffie_bloccate_non_fermano_la_tua_voce(self):
        blocco = threading.Event()
        self.addCleanup(blocco.set)
        stt = SimpleNamespace(trascrivi=lambda audio, lingua=None, **_: Trascrizione(
            "Va bene, procedi pure." if lingua == "it" else ORIGINALE, lingua or "en"))
        trad = Traduttore(lambda t: "Okay, go ahead." if t.startswith("Va bene") else TRE_FRASI)
        p = self.costruisci(stt, trad, riproduci_loro=lambda a, s: blocco.wait(5))
        finale(p)
        self.assertTrue(attendi(lambda: self.voce_loro.dette))
        p.inizia_parlato()
        for _ in range(10):
            p.audio_mio(np.full(FREQ // 10, 0.05, np.float32))
        p.fine_parlato()
        self.assertTrue(attendi(lambda: self.nella_call))
        self.assertEqual(self.voce_mia.dette, [("Okay, go ahead.", "en")])

    def test_voce_guasta_si_usa_la_riserva(self):
        riserva = Voce()
        p = self.costruisci(STT(ORIGINALE), Traduttore(TRE_FRASI), voce_loro=Voce(guasta=True), riserva_loro=riserva)
        with self.assertLogs("voicebridge.pipeline", "WARNING"):
            finale(p)
            self.assertTrue(attendi(lambda: len(self.in_cuffia) == 3))
        self.assertEqual(len(riserva.dette), 3)
        self.assertEqual(self.reg.di("errore"), [])

    def test_voce_guasta_senza_riserva_restano_i_sottotitoli(self):
        p = self.costruisci(STT(ORIGINALE), Traduttore(TRE_FRASI), voce_loro=Voce(guasta=True))
        with self.assertLogs("voicebridge.pipeline", "ERROR"):
            finale(p)
            self.assertTrue(attendi(lambda: len(self.reg.di("avviso")) == 3))
        self.assertIn("restano i sottotitoli", self.reg.di("avviso")[0][0])
        self.assertEqual(self.definitivi(), [(TRE_FRASI, ORIGINALE, True)])
        self.assertEqual(self.reg.di("errore"), [], "la corsia non va in errore per la voce")
        self.assertNotIn(("errore",), self.reg.di("stato"))

    def test_mixer_pieno_un_avviso_solo(self):
        p = self.costruisci(STT(ORIGINALE), Traduttore(TRE_FRASI), riproduci_loro=lambda a, s: False)
        finale(p)
        self.assertTrue(attendi(lambda: len(self.voce_loro.dette) == 3))
        self.assertTrue(attendi(lambda: self.reg.di("avviso")))
        time.sleep(0.1)
        avvisi = self.reg.di("avviso")
        self.assertEqual(len(avvisi), 1, "non un avviso per ogni frase saltata")
        self.assertIn("sottotitoli", avvisi[0][0])

    def test_sintesi_troppo_lenta_si_saltano_frasi_non_si_accumula_ritardo(self):
        molte = " ".join(f"Questa è la frase numero {i}." for i in range(MAX_FRASI_VOCE_LORO + 6))
        sblocca = threading.Event()
        self.addCleanup(sblocca.set)
        lenta = Voce()
        originale = lenta.sintetizza
        lenta.sintetizza = lambda t, lingua: (sblocca.wait(5), originale(t, lingua))[1]
        p = self.costruisci(STT(ORIGINALE), Traduttore(molte, pezzo=40), voce_loro=lenta)
        finale(p)
        self.assertTrue(attendi(self.definitivi), "i sottotitoli non aspettano la voce")
        self.assertEqual(self.definitivi()[0][0], molte)
        self.assertEqual(len(self.reg.di("avviso")), 1)
        sblocca.set()
        self.assertTrue(attendi(lambda: len(self.in_cuffia) >= MAX_FRASI_VOCE_LORO))
        time.sleep(0.2)
        self.assertLessEqual(len(self.in_cuffia), MAX_FRASI_VOCE_LORO + 1)

    def test_voce_cloud_rifiutata_sempre(self):
        cloud = Voce()
        cloud.cloud = True
        for solo_locale in (True, False):
            for argomenti in ({"sintesi_loro": cloud}, {"sintesi_loro": Voce(), "sintesi_loro_riserva": cloud}):
                with self.assertRaisesRegex(ValueError, "interprete"):
                    PipelineVoiceBridge(Impostazioni(solo_locale=solo_locale, modalita_interprete=True),
                                        STT("x"), Traduttore("x"), Voce(), lambda a, s: None,
                                        riproduci_loro=lambda a, s: None, **argomenti)

    def test_con_traduttore_cloud_la_voce_dice_i_dati_veri(self):
        trad = Traduttore(lambda t: t.replace("Isolate", "Isolate subito").replace(" on ", " su ") + ".", cloud=True)
        p = self.costruisci(STT("Isolate SRV-DC01 on 10.20.1.5"), trad, solo_locale=False)
        finale(p)
        self.assertTrue(attendi(lambda: self.voce_loro.dette))
        inviato = trad.ricevuto[0][0]
        self.assertNotIn("SRV-DC01", inviato)
        self.assertNotIn("10.20.1.5", inviato)
        detto = " ".join(t for t, _ in self.voce_loro.dette)
        self.assertIn("SRV-DC01", detto)
        self.assertIn("10.20.1.5", detto)
        self.assertNotIn("[HOST", detto)
        self.assertIn("SRV-DC01", self.definitivi()[0][0])

    def test_chiudi_ferma_il_thread_della_voce(self):
        p = self.costruisci(STT(ORIGINALE), Traduttore(TRE_FRASI))
        voce = next(t for t in p._thread if t.name == "_lavora_voce_loro")
        p.chiudi()
        voce.join(2)
        self.assertFalse(voce.is_alive())

    def test_chiudi_con_la_coda_della_voce_piena(self):
        sblocca = threading.Event()
        lenta = Voce()
        lenta.sintetizza = lambda t, lingua: (sblocca.wait(5), (np.zeros(10, np.float32), 16000))[1]
        p = self.costruisci(STT(ORIGINALE), Traduttore(TRE_FRASI), voce_loro=lenta)
        for i in range(MAX_FRASI_VOCE_LORO + 1):
            try:
                p._q_voce_loro.put_nowait((f"frase {i}", time.monotonic()))
            except Exception:  # noqa: BLE001
                break
        voce = next(t for t in p._thread if t.name == "_lavora_voce_loro")
        p.chiudi()
        sblocca.set()
        voce.join(3)
        self.assertFalse(voce.is_alive(), "la chiusura deve arrivare anche a coda piena")


# ------------------------------------------------------------------------------------------------ fabbrica
def chiavi(**valori):
    return mock.patch.object(fabbrica_motori, "leggi_chiave", side_effect=lambda s: valori.get(s))


class TestFabbricaInterprete(unittest.TestCase):
    def voci(self, *lingue):
        d = tempfile.mkdtemp()
        percorsi = {}
        for lingua in lingue:
            onnx = os.path.join(d, f"{lingua}-prova-medium.onnx")
            for nome, dati in ((onnx, b"pesi"), (onnx + ".json", b"{}")):
                with open(nome, "wb") as f:
                    f.write(dati)
            percorsi[f"voce_piper_{lingua}"] = onnx
        return percorsi

    def test_spenta_nessuna_voce_in_piu(self):
        m = fabbrica_motori.costruisci(Impostazioni(**self.voci("en", "it")))
        self.assertIsNone(m.sintesi_loro)
        self.assertIsNone(m.sintesi_loro_riserva)

    def test_accesa_piper_nella_mia_lingua_istanza_separata(self):
        m = fabbrica_motori.costruisci(Impostazioni(modalita_interprete=True, **self.voci("en", "it")))
        self.assertIsInstance(m.sintesi, SintesiPiper)
        self.assertIsInstance(m.sintesi_loro, SintesiPiper)
        self.assertIsNot(m.sintesi_loro, m.sintesi, "due thread, due istanze")
        self.assertTrue(m.sintesi_loro.disponibile("it"))
        self.assertIsInstance(m.sintesi_loro_riserva, SintesiSistema)
        self.assertFalse(any("interprete" in a for a in m.avvisi))

    def test_senza_voce_italiana_voce_di_windows_con_avviso(self):
        m = fabbrica_motori.costruisci(Impostazioni(modalita_interprete=True, **self.voci("en")))
        self.assertIsInstance(m.sintesi_loro, SintesiSistema)
        self.assertIsNone(m.sintesi_loro_riserva)
        self.assertTrue(any("Modalità interprete" in a and "voce di Windows" in a for a in m.avvisi))

    def test_voce_italiana_manomessa_rifiutata_anche_in_cuffia(self):
        voci = self.voci("en", "it")
        m = fabbrica_motori.costruisci(Impostazioni(modalita_interprete=True, **voci))  # registra le impronte
        self.assertIsInstance(m.sintesi_loro, SintesiPiper)
        with open(voci["voce_piper_it"], "ab") as f:
            f.write(b"manomesso")
        m = fabbrica_motori.costruisci(Impostazioni(modalita_interprete=True, **voci))
        self.assertTrue(any("alterati" in a for a in m.avvisi))
        self.assertIsInstance(m.sintesi_loro, SintesiSistema, "l'integrità dei modelli vale anche per la voce in cuffia")

    def test_mai_la_voce_clonata_in_cuffia(self):
        with chiavi(elevenlabs="k"):
            m = fabbrica_motori.costruisci(Impostazioni(
                modalita_interprete=True, motore_voce="clone_cloud", solo_locale=False, voce_elevenlabs="v1",
                consenso_clonazione=True, **self.voci("en", "it")))
        self.assertIsInstance(m.sintesi, SintesiElevenLabs, "nella call resta la voce scelta")
        self.assertIsInstance(m.sintesi_loro, SintesiPiper)
        self.assertFalse(m.sintesi_loro.cloud)
        self.assertEqual(fabbrica_motori.provider_cloud(m), ("elevenlabs",))

    def test_la_modalita_non_apre_la_rete(self):
        spenta = fabbrica_motori.costruisci(Impostazioni())
        accesa = fabbrica_motori.costruisci(Impostazioni(modalita_interprete=True, **self.voci("it")))
        self.assertEqual(fabbrica_motori.provider_cloud(accesa), fabbrica_motori.provider_cloud(spenta))
        self.assertEqual(fabbrica_motori.provider_cloud(accesa), ())

    def test_con_motore_voce_di_sistema_in_cuffia_resta_piper(self):
        m = fabbrica_motori.costruisci(Impostazioni(modalita_interprete=True, motore_voce="sistema", **self.voci("it")))
        self.assertIsInstance(m.sintesi, SintesiSistema)
        self.assertIsInstance(m.sintesi_loro, SintesiPiper)


# ------------------------------------------------------------------------------------------------ collaudo
class TestControlloAmbiente(unittest.TestCase):
    MIC = ["Microfono (Jabra)", CAVO_REC]
    USCITE = [CUFFIE, CAVO]

    def controlli(self, imp, microfoni, uscite, predefinita=CUFFIE):
        import collaudo_voicebridge
        return collaudo_voicebridge.controlli_interprete(imp, microfoni, uscite, predefinita)

    def test_spenta_solo_informazione(self):
        righe = self.controlli(Impostazioni(), self.MIC, self.USCITE)
        self.assertEqual([ok for _, ok, _ in righe], [None], "non entra nel conteggio dei controlli")
        self.assertIn("non installato", righe[0][2])
        righe = self.controlli(Impostazioni(), self.MIC + [CAVO_A_REC], self.USCITE + [CAVO_A])
        self.assertIn(f"presente: {CAVO_A_REC}", righe[0][2])

    def test_accesa_senza_secondo_cavo(self):
        righe = self.controlli(Impostazioni(modalita_interprete=True), self.MIC, self.USCITE)
        esiti = {nome: ok for nome, ok, _ in righe}
        self.assertFalse(esiti["Modalità interprete: secondo cavo virtuale installato (Hi-Fi Cable, A+B o Voicemeeter)"])
        self.assertFalse(esiti["Modalità interprete: audio della call impostato esiste"])

    def test_accesa_e_a_posto(self):
        voce = tempfile.NamedTemporaryFile(suffix=".onnx", delete=False)
        voce.close()
        self.addCleanup(os.unlink, voce.name)
        imp = Impostazioni(modalita_interprete=True, cattura_loro=CAVO_A_REC, uscita_cuffie=CUFFIE,
                           voce_piper_it=voce.name)
        righe = self.controlli(imp, self.MIC + [CAVO_A_REC], self.USCITE + [CAVO_A])
        self.assertEqual([ok for _, ok, _ in righe], [True, True, True, True], righe)

    def test_accesa_con_eco(self):
        imp = Impostazioni(modalita_interprete=True, cattura_loro=CAVO_REC)
        righe = self.controlli(imp, self.MIC + [CAVO_A_REC], self.USCITE + [CAVO_A])
        eco = next(r for r in righe if "senza eco" in r[0])
        self.assertFalse(eco[1])
        self.assertIn("eco", eco[2])
        imp = Impostazioni(modalita_interprete=True)
        righe = self.controlli(imp, self.MIC + [CAVO_A_REC], self.USCITE + [CAVO_A], predefinita=CAVO_A)
        self.assertFalse(next(r for r in righe if "senza eco" in r[0])[1], "uscita predefinita di Windows sul cavo")


if __name__ == "__main__":
    unittest.main()
