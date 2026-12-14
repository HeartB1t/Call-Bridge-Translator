"""Cattura dell'audio del solo programma della call (1.12, a scelta). Su Linux si prova tutto tranne le chiamate COM
di Windows: ricerca del programma, lettore che non si ferma mai, volume del programma, collegamento all'audio."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vb import cattura_processo as cp  # noqa: E402
from vb.cattura_processo import Processo, SorgenteProgramma, VolumeProgramma, trova_programma  # noqa: E402

P = Processo


class TestTrovaProgramma(unittest.TestCase):
    ELENCO = [P(4, 0, "system"), P(100, 50, "explorer.exe"), P(200, 100, "chrome.exe"), P(201, 200, "chrome.exe"),
              P(202, 200, "chrome.exe"), P(300, 100, "zoom.exe"), P(301, 300, "zoom.exe"), P(400, 100, "ms-teams.exe")]

    def test_automatico_prende_il_programma_di_call_prima_del_browser(self):
        self.assertEqual(trova_programma("", self.ELENCO).pid, 300)

    def test_scelta_e_radice_dell_albero(self):
        self.assertEqual(trova_programma("browser", self.ELENCO).pid, 200, "Chrome: il processo padre, non una scheda")
        self.assertEqual(trova_programma("teams", self.ELENCO).pid, 400)
        self.assertIsNone(trova_programma("whatsapp", self.ELENCO))

    def test_niente_aperto(self):
        self.assertIsNone(trova_programma("", [P(4, 0, "system")]))

    def test_scelta_sconosciuta_vale_automatico(self):
        self.assertEqual(trova_programma("boh", self.ELENCO).pid, 300)

    def test_fuori_da_windows_nessun_processo(self):
        if sys.platform != "win32":
            self.assertEqual(cp.processi(), [])
            self.assertFalse(cp.supportata())


class ClientFinto:
    def __init__(self, pid, freq, valore=0.5, pacchetto=480):
        self.pid, self.valore, self.pacchetto = pid, valore, pacchetto
        self.chiuso = False
        self._t = time.monotonic()
        self._dati = 0

    def leggi(self):
        # Pacchetti al ritmo del tempo reale, come Windows.
        dovuti = int((time.monotonic() - self._t) * 48000) - self._dati
        out = []
        while dovuti >= self.pacchetto:
            out.append(np.full((self.pacchetto, 2), self.valore, np.float32))
            self._dati += self.pacchetto
            dovuti -= self.pacchetto
        return out

    def chiudi(self):
        self.chiuso = True


class TestLettore(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(cp, "RICERCA_S", 0.05)
        p.start()
        self.addCleanup(p.stop)

    def test_programma_chiuso_silenzio_al_ritmo_giusto(self):
        s = SorgenteProgramma("zoom", trova=lambda _: None, apri=lambda pid, f: self.fail("non c'è niente da aprire"))
        with s.recorder(48000) as r:
            t0 = time.monotonic()
            blocco = r.record(2400)
            durata = time.monotonic() - t0
        self.assertEqual(blocco.shape, (2400, 2))
        self.assertEqual(float(np.abs(blocco).max()), 0.0)
        self.assertGreater(durata, 0.04, "non deve girare a vuoto")
        self.assertLess(durata, 0.5)

    def test_il_silenzio_scorre_in_tempo_reale(self):
        """Prova 1.11.95: ogni 50 ms di silenzio arrivavano dopo 150 ms; il VAD chiudeva la frase 1,3 s dopo il cavo."""
        class Tace(ClientFinto):
            def leggi(self):
                letti = super().leggi()
                return letti if time.monotonic() - self._t < 0.3 else []   # parla 0,3 s, poi Windows non manda niente

        s = SorgenteProgramma("zoom", trova=lambda _: P(300, 1, "zoom.exe"), apri=lambda pid, f: Tace(pid, f))
        with s.recorder(48000) as r:
            t0 = time.monotonic()
            letti = np.concatenate([r.record(2400) for _ in range(30)])   # 1,5 s di audio
            durata = time.monotonic() - t0
        self.assertGreater(float(letti[:9600].max()), 0.4, "prima il parlato")
        self.assertEqual(float(np.abs(letti[-24000:]).max()), 0.0, "poi silenzio")
        self.assertLess(durata, 1.5 + 0.25, "1,5 s di audio in circa 1,5 s, non tre volte tanto")
        self.assertGreater(durata, 1.3)

    def test_aggancia_quando_si_apre_e_si_stacca_quando_si_chiude(self):
        stato = {"aperto": False}
        aperti = []
        eventi = []

        def apri(pid, freq):
            aperti.append(ClientFinto(pid, freq))
            return aperti[-1]

        s = SorgenteProgramma("zoom", trova=lambda _: P(300, 1, "zoom.exe") if stato["aperto"] else None, apri=apri)
        s.on_agganciato = lambda p: eventi.append(("agganciato", p.pid))
        s.on_staccato = lambda: eventi.append(("staccato",))
        s.on_ancora = lambda p: eventi.append(("ancora", p.pid))
        with s.recorder(48000) as r:
            self.assertEqual(float(np.abs(r.record(2400)).max()), 0.0)
            stato["aperto"] = True
            letti = np.concatenate([r.record(2400) for _ in range(6)])
            self.assertAlmostEqual(float(letti[-2400:].max()), 0.5, "arriva l'audio del programma")
            stato["aperto"] = False
            dopo = np.concatenate([r.record(2400) for _ in range(4)])
            self.assertEqual(float(np.abs(dopo[-2400:]).max()), 0.0, "programma chiuso: di nuovo silenzio")
        self.assertEqual(eventi[0], ("agganciato", 300))
        self.assertIn(("staccato",), eventi)
        self.assertIn(("ancora", 300), eventi)
        self.assertTrue(aperti[0].chiuso)
        self.assertEqual(s.agganciato.pid, 300)

    def test_errore_all_apertura_non_ferma_la_cattura(self):
        def apri(pid, freq):
            raise OSError("HRESULT 0x80070005")

        s = SorgenteProgramma("", trova=lambda _: P(300, 1, "zoom.exe"), apri=apri)
        with s.recorder(48000) as r:
            for _ in range(3):
                self.assertEqual(r.record(2400).shape, (2400, 2))
        self.assertGreater(s.errori, 0)

    def test_lettura_che_si_rompe_a_meta(self):
        class Rotto(ClientFinto):
            def leggi(self):
                raise OSError("dispositivo cambiato")

        s = SorgenteProgramma("", trova=lambda _: P(300, 1, "zoom.exe"), apri=lambda pid, f: Rotto(pid, f))
        with s.recorder(48000) as r:
            self.assertEqual(r.record(2400).shape, (2400, 2))

    def test_nome_come_un_microfono(self):
        self.assertIn("Zoom", SorgenteProgramma("zoom").name)
        self.assertIn("Automatico", SorgenteProgramma("").name)


class VolumeFinto:
    def __init__(self, livello):
        self.livello = livello

    def GetMasterVolume(self):  # noqa: N802
        return self.livello

    def SetMasterVolume(self, livello, contesto):  # noqa: N802
        self.livello = livello


class TestVolumeProgramma(unittest.TestCase):
    ELENCO = [P(300, 100, "zoom.exe"), P(301, 300, "zoom.exe"), P(500, 100, "spotify.exe")]

    def setUp(self):
        self.cartella = tempfile.TemporaryDirectory()
        self.addCleanup(self.cartella.cleanup)
        self.ricordo = Path(self.cartella.name) / "volume.json"
        self.zoom, self.figlio, self.altro = VolumeFinto(1.0), VolumeFinto(0.8), VolumeFinto(0.7)
        self.sessioni = lambda: iter([(300, "zoom", "zoom#1", self.zoom), (301, "zoom-figlio", "zoom#2", self.figlio),
                                      (500, "spotify", "spotify#1", self.altro)])

    def test_abbassa_solo_il_programma_e_lo_rimette(self):
        v = VolumeProgramma(self.ricordo, self.sessioni)
        self.assertEqual(v.imposta(300, 0.2, self.ELENCO), 2)
        self.assertEqual((self.zoom.livello, self.figlio.livello, self.altro.livello), (0.2, 0.2, 0.7))
        self.assertTrue(self.ricordo.exists())
        v.rimetti()
        self.assertEqual((self.zoom.livello, self.figlio.livello), (1.0, 0.8))
        self.assertFalse(self.ricordo.exists(), "rimesso: il ricordo non serve più")

    def test_dopo_una_chiusura_sbagliata_si_rimette_il_volume_vero(self):
        VolumeProgramma(self.ricordo, self.sessioni).imposta(300, 0.2, self.ELENCO)   # e poi Call Bridge Translator si chiude male
        self.assertEqual(json.loads(self.ricordo.read_text())["zoom"], 1.0)
        v = VolumeProgramma(self.ricordo, self.sessioni)
        v.imposta(300, 0.2, self.ELENCO)
        v.rimetti()
        self.assertEqual(self.zoom.livello, 1.0, "non 0,2: il volume di prima della chiusura sbagliata")

    def test_oggetti_nuovi_a_ogni_ricerca(self):
        # Come Windows: ogni enumerazione dà oggetti COM nuovi per la stessa sessione (prova 1.11.95).
        mixer = {"zoom#1": 1.0, "spotify#1": 0.7}

        class Involucro:
            def __init__(self, istanza):
                self.istanza = istanza

            def GetMasterVolume(self):  # noqa: N802
                return mixer[self.istanza]

            def SetMasterVolume(self, livello, contesto):  # noqa: N802
                mixer[self.istanza] = livello

        def sessioni():
            return iter([(300, "zoom", "zoom#1", Involucro("zoom#1")), (500, "spotify", "spotify#1", Involucro("spotify#1"))])

        v = VolumeProgramma(self.ricordo, sessioni)
        for _ in range(5):                       # la ricerca ogni 2 s rimette il volume basso
            v.imposta(300, 0.2, self.ELENCO)
        self.assertEqual(len(v._toccati), 1, "una sessione sola, non una per ricerca")
        v.rimetti()
        self.assertEqual(mixer, {"zoom#1": 1.0, "spotify#1": 0.7})

    def test_ripristino_all_avvio_dal_ricordo(self):
        VolumeProgramma(self.ricordo, self.sessioni).imposta(300, 0.2, self.ELENCO)   # crash con Zoom basso
        self.assertEqual(self.zoom.livello, 0.2)
        self.assertEqual(VolumeProgramma(self.ricordo, self.sessioni).ripristina_dal_ricordo(), 2)
        self.assertEqual((self.zoom.livello, self.figlio.livello, self.altro.livello), (1.0, 0.8, 0.7))
        self.assertFalse(self.ricordo.exists())
        self.assertEqual(VolumeProgramma(self.ricordo, self.sessioni).ripristina_dal_ricordo(), 0)

    def test_errore_di_windows_non_rompe(self):
        def rotte():
            raise OSError("niente sessioni")
            yield  # noqa

        self.assertEqual(VolumeProgramma(self.ricordo, rotte).imposta(300, 0.2, self.ELENCO), 0)


class TestCollegamento(unittest.TestCase):
    def scheda(self):
        from test_modalita_interprete import CAVO, CAVO_A, CAVO_A_REC, CAVO_REC, CUFFIE, SoundcardFinta

        from vb import cattura_audio_windows as ca
        sc = SoundcardFinta(("Microfono (Jabra)", CAVO_REC, CAVO_A_REC), (CUFFIE, CAVO, CAVO_A))
        p = mock.patch.object(ca, "_sc", return_value=sc)
        p.start()
        self.addCleanup(p.stop)
        return ca, sc, CUFFIE, CAVO

    def test_senza_interprete_al_posto_del_loopback(self):
        ca, sc, CUFFIE, CAVO = self.scheda()
        a = ca.AudioWindows("", CUFFIE, CAVO, cattura_programma=True, programma_call="zoom", supporto=lambda: True)
        self.assertIsInstance(a.loopback, SorgenteProgramma)
        self.assertEqual(sc.loopback_chiesti, [], "nessun loopback dell'uscita intera")
        self.assertEqual(a.avvisi, [])

    def test_interprete_senza_secondo_cavo(self):
        ca, sc, CUFFIE, CAVO = self.scheda()
        a = ca.AudioWindows("", CUFFIE, CAVO, "Hi-Fi Cable Output (non c'è)", CUFFIE, volume_originale=25,
                            cattura_programma=True, supporto=lambda: True)
        self.assertIs(a.loopback, a.programma)
        with mock.patch.object(VolumeProgramma, "imposta", return_value=1) as imposta:
            a.programma.on_agganciato(P(300, 1, "zoom.exe"))
        imposta.assert_called_once_with(300, 0.25)
        self.assertAlmostEqual(a.programma.guadagno, 4.0 if cp.CATTURA_DOPO_IL_VOLUME else 1.0)
        a.avvia(lambda _: None, lambda _: None)
        self.addCleanup(a.ferma)
        self.assertEqual([t.name for t in a._thread], ["call-dal-programma", "microfono"])
        self.assertIsNone(a._thread[0].on_grezzo, "l'originale lo suona il programma, non il mixer")

    def test_windows_vecchio_resta_sul_cavo_e_lo_dice(self):
        ca, sc, CUFFIE, CAVO = self.scheda()
        from test_modalita_interprete import CAVO_A_REC
        a = ca.AudioWindows("", CUFFIE, CAVO, CAVO_A_REC, CUFFIE, cattura_programma=True, supporto=lambda: False)
        self.assertIsNone(a.programma)
        self.assertEqual(a.loopback.name, CAVO_A_REC)
        self.assertEqual(len(a.avvisi), 1)
        self.assertIn("secondo cavo", a.avvisi[0])

    def test_le_cuffie_non_possono_essere_il_cavo(self):
        ca, sc, CUFFIE, CAVO = self.scheda()
        with self.assertRaises(RuntimeError):
            ca.AudioWindows("", CUFFIE, CAVO, "", CAVO, cattura_programma=True, supporto=lambda: True)


if __name__ == "__main__":
    unittest.main()


class TestDefinizioniComUnaVolta(unittest.TestCase):
    """Prova 1.11.98: in modalità programma la memoria cresceva perché le classi COM e ctypes si ridefinivano a ogni
    ricerca (ogni 2 s). Devono stare in funzioni con cache, non dentro le funzioni chiamate di continuo."""

    def test_nessuna_classe_nelle_funzioni_ripetute(self):
        import inspect
        from vb import cattura_processo, dispositivi_predefiniti
        for f in (cattura_processo._sessioni_audio, cattura_processo.processi,
                  dispositivi_predefiniti.imposta_predefinito):
            self.assertNotIn("class ", inspect.getsource(f), f.__name__)
