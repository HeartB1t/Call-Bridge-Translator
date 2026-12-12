import os
import sys
import threading
import time
import unittest
from types import SimpleNamespace
import wave

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vb.glossario_termini_soc import Glossario  # noqa: E402
from vb.impostazioni import Impostazioni  # noqa: E402
from vb.pipeline_traduzione_live import PipelineVoiceBridge  # noqa: E402
from vb.riconoscimento_whisper import RiconoscitoreWhisper, Trascrizione  # noqa: E402
from vb.segmentatore_vad import FREQ, SegmentatoreVAD  # noqa: E402
from vb.sintesi_vocale_motori import ricampiona  # noqa: E402
from vb.traduzione_motori import _senza_pensieri, frasi_in_streaming  # noqa: E402

CAMPIONE_CICADA = os.environ.get("VB_CAMPIONE_CICADA", "")  # un wav a 16 kHz, facoltativo


class STTFinto:
    def __init__(self, testo, lingua="it"):
        self.testo, self.lingua = testo, lingua
        self.opzioni = []

    def trascrivi(self, audio, lingua=None, **opzioni):
        self.opzioni.append(opzioni)
        return Trascrizione(self.testo, lingua or self.lingua)


class TraduttoreFinto:
    def __init__(self, uscita, cloud=False, ritardo=0.0, pezzo=6):
        self.uscita, self.cloud, self.ritardo, self.pezzo = uscita, cloud, ritardo, pezzo
        self.ricevuto = []
        self.fine = None

    def traduci_stream(self, testo, da, a):
        self.ricevuto.append(testo)
        out = self.uscita(testo) if callable(self.uscita) else self.uscita
        for i in range(0, len(out), self.pezzo):
            time.sleep(self.ritardo)
            yield out[i:i + self.pezzo]
        self.fine = time.monotonic()


class SintesiFinta:
    cloud = False

    def __init__(self, ritardo=0.02, guasta=False):
        self.ritardo, self.guasta, self.frasi = ritardo, guasta, []

    def sintetizza(self, testo, lingua):
        if self.guasta:
            raise RuntimeError("voce mancante")
        time.sleep(self.ritardo)
        self.frasi.append(testo)
        return np.zeros(1600, np.float32), 16000


class Registro:
    def __init__(self):
        self.eventi = []
        self.lock = threading.Lock()

    def __getattr__(self, nome):
        def registra(*a):
            with self.lock:
                self.eventi.append((nome, a, time.monotonic()))
        return registra

    def di(self, nome):
        with self.lock:
            return [a for n, a, _ in self.eventi if n == nome]


def attendi(cond, timeout=5.0):
    fine = time.monotonic() + timeout
    while time.monotonic() < fine:
        if cond():
            return True
        time.sleep(0.01)
    return False


def parla(p, secondi=1.0):
    p.inizia_parlato()
    for _ in range(int(secondi * 10)):
        p.audio_mio(np.full(FREQ // 10, 0.05, np.float32))
    p.fine_parlato()


class TestPipeline(unittest.TestCase):
    def costruisci(self, stt, trad, sintesi=None, riserva=None, **imp):
        self.riprodotte = []
        self.reg = Registro()
        imp.setdefault("conferma_cifre_capite", False)  # i test di questa classe provano la verifica automatica
        p = PipelineVoiceBridge(
            Impostazioni(**imp), stt, trad, sintesi or SintesiFinta(),
            lambda audio, sr: (self.riprodotte.append(time.monotonic()), time.sleep(0.05)),
            eventi=self.reg, sintesi_riserva=riserva)
        self.addCleanup(p.chiudi)
        return p

    def test_prima_frase_suona_prima_che_la_traduzione_finisca(self):
        trad = TraduttoreFinto("Yes, that works for me. I will send the report today. Talk to you later.",
                               ritardo=0.04, pezzo=4)
        p = self.costruisci(STTFinto("Sì, va bene. Ti mando il report oggi. A dopo."), trad, verifica_cifre=False)
        parla(p)
        self.assertTrue(attendi(lambda: len(self.riprodotte) == 3))
        self.assertLess(self.riprodotte[0], trad.fine, "la voce deve partire mentre la traduzione è ancora in corso")
        lat = self.reg.di("latenza")[0][0]
        self.assertLess(lat["prima_frase"], lat["primo_audio"] + 1)
        self.assertLess(lat["primo_audio"], 800)

    def test_cloud_riceve_solo_segnaposto_e_voce_ha_i_dati_veri(self):
        trad = TraduttoreFinto(lambda t: t.replace("Isola", "Isolate").replace(" su ", " on ") + ".", cloud=True)
        p = self.costruisci(STTFinto("Isola SRV-DC01 su 10.20.1.5"), trad, solo_locale=False)
        parla(p)
        self.assertTrue(attendi(lambda: self.reg.di("frase_mia")))
        inviato = trad.ricevuto[0]
        self.assertNotIn("SRV-DC01", inviato)
        self.assertNotIn("10.20.1.5", inviato)
        self.assertIn("[HOST1]", inviato)
        detto = self.reg.di("frase_mia")[0][0]
        self.assertIn("SRV-DC01", detto)
        self.assertIn("10.20.1.5", detto)

    def test_dato_perso_dalla_traduzione_segnalato(self):
        trad = TraduttoreFinto("Isolate the server now.", cloud=True)
        p = self.costruisci(STTFinto("Isola SRV-DC01 adesso"), trad, solo_locale=False)
        parla(p)
        self.assertTrue(attendi(lambda: any("SRV-DC01" in a[0] for a in self.reg.di("avviso"))))

    def test_locale_non_maschera(self):
        trad = TraduttoreFinto("Isolate SRV-DC01.")
        p = self.costruisci(STTFinto("Isola SRV-DC01"), trad)
        parla(p)
        self.assertTrue(attendi(lambda: trad.ricevuto))
        self.assertIn("SRV-DC01", trad.ricevuto[0])
        self.assertFalse(p.maschera_attiva)

    def test_solo_locale_rifiuta_motore_cloud(self):
        with self.assertRaises(ValueError):
            PipelineVoiceBridge(Impostazioni(solo_locale=True), STTFinto("x"), TraduttoreFinto("x", cloud=True),
                                SintesiFinta(), lambda a, s: None)

    def test_cifra_sbagliata_trattenuta_poi_confermata(self):
        trad = TraduttoreFinto("I'll send it by 5 PM. Thanks a lot.")
        p = self.costruisci(STTFinto("Te lo mando entro le 15. Grazie mille."), trad)
        parla(p)
        self.assertTrue(attendi(lambda: self.reg.di("avviso_cifre")))
        self.assertTrue(attendi(lambda: len(self.riprodotte) == 1))
        time.sleep(0.2)
        self.assertEqual(len(self.riprodotte), 1, "la frase con l'orario sbagliato non deve partire da sola")
        id_frase, frase, dettaglio = self.reg.di("avviso_cifre")[0]
        self.assertIn("5 PM", frase)
        self.assertIn("17:00", dettaglio)
        p.conferma_frase(id_frase, True)
        self.assertTrue(attendi(lambda: len(self.riprodotte) == 2))

    def test_frase_confermata_finisce_nelle_trascrizioni(self):
        class RegFinto:
            def __init__(self): self.righe = []
            def scrivi(self, chi, orig, trad): self.righe.append((chi, orig, trad))
        p = self.costruisci(STTFinto("Il ticket 4471 riguarda 3 host."), TraduttoreFinto("The ticket involves 3 hosts."))
        p.trascrizioni = RegFinto()
        parla(p)
        self.assertTrue(attendi(lambda: self.reg.di("avviso_cifre")))
        id_frase = self.reg.di("avviso_cifre")[0][0]
        p.conferma_frase(id_frase, True)
        self.assertTrue(attendi(lambda: p.trascrizioni.righe))
        self.assertEqual(p.trascrizioni.righe[0],
                         ("tu", "Il ticket 4471 riguarda 3 host.", "The ticket involves 3 hosts."))

    def test_conferma_cifre_capite(self):
        # Whisper ha sentito "200" invece di "2.000": la traduzione è coerente, solo tu puoi accorgertene.
        trad = TraduttoreFinto("I blocked 200 IPs. Now I'm checking the logs.")
        p = self.costruisci(STTFinto("Ho bloccato 200 IP. Ora controllo i log."), trad, conferma_cifre_capite=True)
        parla(p)
        self.assertTrue(attendi(lambda: self.reg.di("avviso_cifre")))
        time.sleep(0.2)
        self.assertEqual(self.riprodotte, [], "niente voce prima della conferma")
        avvisi = self.reg.di("avviso_cifre")
        self.assertEqual(len(avvisi), 1)
        id_frase, frase, dettaglio = avvisi[0]
        self.assertEqual(frase, "I blocked 200 IPs. Now I'm checking the logs.")
        self.assertIn("«Ho bloccato 200 IP. Ora controllo i log.»", dettaglio)
        self.assertNotIn("Attenzione", dettaglio)
        p.conferma_frase(id_frase, True)
        self.assertTrue(attendi(lambda: len(self.riprodotte) == 1))

    def test_conferma_segnala_anche_la_traduzione_sbagliata(self):
        p = self.costruisci(STTFinto("Te lo mando entro le 15."), TraduttoreFinto("I'll send it by 5 PM."),
                            conferma_cifre_capite=True)
        parla(p)
        self.assertTrue(attendi(lambda: self.reg.di("avviso_cifre")))
        self.assertIn("Attenzione", self.reg.di("avviso_cifre")[0][2])

    def test_conferma_non_ferma_le_frasi_senza_cifre(self):
        p = self.costruisci(STTFinto("Va bene, procedi."), TraduttoreFinto("Okay, go ahead."), conferma_cifre_capite=True)
        parla(p)
        self.assertTrue(attendi(lambda: len(self.riprodotte) == 1))
        self.assertEqual(self.reg.di("avviso_cifre"), [])

    def test_tasto_senza_voce_non_chiama_whisper(self):
        stt = STTFinto("Grazie a tutti.")
        p = self.costruisci(stt, TraduttoreFinto("Thank you all."))
        p.inizia_parlato()
        for _ in range(10):
            p.audio_mio(np.full(FREQ // 10, 0.001, np.float32))
        p.fine_parlato()
        self.assertTrue(attendi(lambda: any("Non ho sentito" in a[0] for a in self.reg.di("avviso"))))
        self.assertEqual(stt.opzioni, [])
        self.assertEqual(self.riprodotte, [])

    def test_microfono_saturo_avvisato(self):
        p = self.costruisci(STTFinto("Va bene."), TraduttoreFinto("Okay."))
        p.inizia_parlato()
        for _ in range(10):
            p.audio_mio(np.full(FREQ // 10, 0.99, np.float32))
        p.fine_parlato()
        self.assertTrue(attendi(lambda: any("satura" in a[0] for a in self.reg.di("avviso"))))

    def test_cifra_omessa_trattenuta(self):
        p = self.costruisci(STTFinto("Il ticket 4471 riguarda 3 host."), TraduttoreFinto("The ticket involves 3 hosts."))
        parla(p)
        self.assertTrue(attendi(lambda: self.reg.di("avviso_cifre")))
        time.sleep(0.2)
        self.assertEqual(self.riprodotte, [], "una cifra persa non deve sparire in silenzio")
        id_frase, frase, dettaglio = self.reg.di("avviso_cifre")[0]
        self.assertIn("manca nella traduzione: 4471", dettaglio)
        p.conferma_frase(id_frase, True)
        self.assertTrue(attendi(lambda: len(self.riprodotte) == 1))

    def test_cifra_nella_seconda_frase_aspetta_solo_fin_li(self):
        trad = TraduttoreFinto("Sure, no problem. Ticket 4471 is closed. Bye for now.", ritardo=0.03, pezzo=4)
        p = self.costruisci(STTFinto("Certo, nessun problema. Il ticket 4471 è chiuso. Ciao."), trad)
        parla(p)
        self.assertTrue(attendi(lambda: len(self.riprodotte) == 3))
        self.assertEqual(self.reg.di("avviso_cifre"), [])
        dette = [a[0] for a in self.reg.di("frase_mia")]
        self.assertEqual(dette, ["Sure, no problem.", "Ticket 4471 is closed.", "Bye for now."])

    def test_cifra_nella_prima_frase_nessuna_attesa(self):
        trad = TraduttoreFinto("Isolate it by 3 PM. Then call me. Thanks again for everything.", ritardo=0.04, pezzo=4)
        p = self.costruisci(STTFinto("Isolalo entro le 15. Poi chiamami. Grazie ancora di tutto."), trad)
        parla(p)
        self.assertTrue(attendi(lambda: len(self.riprodotte) == 3))
        self.assertLess(self.riprodotte[0], trad.fine, "con la cifra già detta la voce parte in streaming")

    def test_senza_cifre_un_articolo_non_blocca(self):
        p = self.costruisci(STTFinto("Serve una GPO per le macro."), TraduttoreFinto("We need a GPO for macros."))
        parla(p)
        self.assertTrue(attendi(lambda: len(self.riprodotte) == 1))
        self.assertEqual(self.reg.di("avviso_cifre"), [])
        self.assertFalse(any("forse persa" in a[0] for a in self.reg.di("avviso")))

    def test_frase_scartata_non_suona(self):
        trad = TraduttoreFinto("Deadline is Thursday.")
        p = self.costruisci(STTFinto("La scadenza è mercoledì."), trad)
        parla(p)
        self.assertTrue(attendi(lambda: self.reg.di("avviso_cifre")))
        p.conferma_frase(self.reg.di("avviso_cifre")[0][0], False)
        time.sleep(0.3)
        self.assertEqual(self.riprodotte, [])

    def test_voce_di_riserva(self):
        p = self.costruisci(STTFinto("Va bene."), TraduttoreFinto("All right."), sintesi=SintesiFinta(guasta=True),
                            riserva=SintesiFinta())
        parla(p)
        self.assertTrue(attendi(lambda: self.riprodotte))
        self.assertTrue(any("riserva" in a[0] for a in self.reg.di("avviso")))

    def test_pre_roll_non_perde_la_prima_sillaba(self):
        p = self.costruisci(STTFinto("ok"), TraduttoreFinto("ok."))
        catturato = []
        p.stt.trascrivi = lambda audio, lingua=None: (catturato.append(len(audio)), Trascrizione("", "it"))[1]
        for _ in range(10):
            p.audio_mio(np.full(1600, 0.01, np.float32))
        parla(p, 0.5)
        self.assertTrue(attendi(lambda: catturato))
        self.assertGreaterEqual(catturato[0], int(0.8 * FREQ) - 1)

    def test_pressione_troppo_breve_ignorata(self):
        p = self.costruisci(STTFinto("x"), TraduttoreFinto("x."))
        parla(p, 0.1)
        time.sleep(0.2)
        self.assertEqual(self.reg.di("frase_mia"), [])

    def test_corsia_loro_sottotitoli_parziali_e_finale(self):
        trad = TraduttoreFinto("Possiamo spostare la riunione a mercoledì?", ritardo=0.01)
        p = self.costruisci(STTFinto("Can we move the meeting to Wednesday?", "en"), trad)
        p._q_loro.put(("finale", np.zeros(FREQ, np.float32)))
        self.assertTrue(attendi(lambda: any(a[2] for a in self.reg.di("sottotitolo_loro"))))
        sub = self.reg.di("sottotitolo_loro")
        self.assertGreater(len(sub), 2, "il sottotitolo deve crescere mentre arriva la traduzione")
        self.assertEqual(sub[-1], ("Possiamo spostare la riunione a mercoledì?", "Can we move the meeting to Wednesday?", True))

    def test_vad_neurale_su_loro_non_su_di_me(self):
        stt = STTFinto("Can we start?", "en")
        p = self.costruisci(stt, TraduttoreFinto("Possiamo iniziare?"))
        p._q_loro.put(("finale", np.zeros(FREQ, np.float32)))
        self.assertTrue(attendi(lambda: stt.opzioni))
        self.assertEqual(stt.opzioni[0], {"filtra_silenzio": True, "contesto": ""})
        parla(p)
        self.assertTrue(attendi(lambda: len(stt.opzioni) == 2))
        self.assertEqual(stt.opzioni[1], {}, "col push-to-talk niente VAD: parli di sicuro")

    def test_corsia_loro_stessa_lingua_non_traduce(self):
        trad = TraduttoreFinto("no")
        p = self.costruisci(STTFinto("Ciao a tutti", "it"), trad)
        p._q_loro.put(("finale", np.zeros(FREQ, np.float32)))
        self.assertTrue(attendi(lambda: self.reg.di("sottotitolo_loro")))
        self.assertEqual(trad.ricevuto, [])


class TestStreaming(unittest.TestCase):
    def test_frasi_in_streaming(self):
        pezzi = ["Yes, that wo", "rks. I'll send the ", "report by 12.30 today. ", "Bye"]
        self.assertEqual(list(frasi_in_streaming(pezzi)),
                         ["Yes, that works.", "I'll send the report by 12.30 today.", "Bye"])

    def test_non_spezza_decimali_e_ip(self):
        self.assertEqual(list(frasi_in_streaming(["Block 10.0.0.5 now, value 2.5 is high."])),
                         ["Block 10.0.0.5 now, value 2.5 is high."])

    def test_toglie_think(self):
        pezzi = ["<thi", "nk>ragiono…</th", "ink>Hello ", "there."]
        self.assertEqual("".join(_senza_pensieri(pezzi)), "Hello there.")


class TestSegmentatoreEWhisper(unittest.TestCase):
    def test_sintetico_due_frasi(self):
        frasi = []
        s = SegmentatoreVAD(frasi.append)
        rumore = np.random.default_rng(0).normal(0, 0.002, FREQ).astype(np.float32)
        tono = (0.1 * np.sin(np.linspace(0, 2 * np.pi * 220, FREQ))).astype(np.float32)
        for blocco in (rumore, tono, rumore, tono, tono, rumore):
            for i in range(0, FREQ, 1600):
                s.alimenta(blocco[i:i + 1600])
        s.svuota()
        self.assertEqual(len(frasi), 2)
        self.assertAlmostEqual(len(frasi[1]) / FREQ, 2.2, delta=0.4)

    def test_massimo_6_secondi(self):
        frasi = []
        s = SegmentatoreVAD(frasi.append)
        tono = (0.1 * np.sin(np.linspace(0, 2 * np.pi * 220 * 9, FREQ * 9))).astype(np.float32)
        s.alimenta(tono)
        s.svuota()
        self.assertLessEqual(max(len(f) for f in frasi) / FREQ, 6.05)

    @unittest.skipUnless(os.path.exists(CAMPIONE_CICADA), "campione di Cicada non presente")
    def test_parlato_reale_campione_cicada(self):
        with wave.open(CAMPIONE_CICADA) as w:
            audio = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32) / 32768
        frasi = []
        s = SegmentatoreVAD(frasi.append)
        for i in range(0, len(audio), 1600):
            s.alimenta(audio[i:i + 1600])
        s.svuota()
        self.assertGreaterEqual(len(frasi), 2)
        self.assertLessEqual(max(len(f) for f in frasi) / FREQ, 6.05)
        self.__class__.risultato_reale = [round(len(f) / FREQ, 2) for f in frasi]

    def test_filtro_frasi_fantasma(self):
        r = RiconoscitoreWhisper(glossario=Glossario.da_testo("Intune = intiun"))
        for fantasma in ("Grazie per la visione!", "Sottotitoli a cura di QTSS", "Thank you.", "..."):
            self.assertEqual(r.pulisci(fantasma, "it").testo, "", fantasma)
        t = r.pulisci("apri la console intiun", "it")
        self.assertEqual((t.testo, t.correzioni_glossario), ("apri la console Intune", 1))

    def test_fantasmi_visti_dal_vivo(self):
        r = RiconoscitoreWhisper()
        for fantasma in ("Tutti i diritti riservati.", "All rights reserved.", "Copyright 2024 BBC", "© RAI",
                         "[Musica]", "(applausi)", "♪♪", "Sottotitoli e revisione a cura di QTSS"):
            self.assertEqual(r.pulisci(fantasma, "it").testo, "", fantasma)
        for vera in ("I diritti di accesso a quel server vanno riservati al SOC.", "Mettiamo un po' di musica?",
                     "The copyright notice is in the header."):
            self.assertEqual(r.pulisci(vera, "it").testo, vera, "frase vera scartata")

    def test_segmenti_senza_voce_scartati(self):
        from types import SimpleNamespace as S
        from vb.riconoscimento_whisper import scartare_segmento
        self.assertTrue(scartare_segmento(S(no_speech_prob=0.8, avg_logprob=-1.2, compression_ratio=1.2)))
        self.assertTrue(scartare_segmento(S(no_speech_prob=0.1, avg_logprob=-0.3, compression_ratio=3.1)))
        self.assertTrue(scartare_segmento(S(no_speech_prob=0.2, avg_logprob=-1.8, compression_ratio=1.1)))
        self.assertFalse(scartare_segmento(S(no_speech_prob=0.2, avg_logprob=-0.4, compression_ratio=1.4)))

    def test_vad_neurale_solo_per_l_audio_della_chiamata(self):
        r = RiconoscitoreWhisper()
        chiamate = []

        class Modello:
            def transcribe(self, audio, **k):
                chiamate.append(k)
                return iter([]), type("Info", (), {"language": "en", "language_probability": 0.9})()

        r._modello = Modello()
        r.trascrivi(np.zeros(FREQ, np.float32), "en", filtra_silenzio=True)
        r.trascrivi(np.zeros(FREQ, np.float32), "it")
        self.assertTrue(chiamate[0]["vad_filter"])
        self.assertFalse(chiamate[1]["vad_filter"])

    def test_vad_neurale_toglie_rumore_e_clic(self):
        try:
            from faster_whisper.vad import VadOptions, get_speech_timestamps
        except ImportError:
            self.skipTest("faster-whisper non installato")
        opzioni = VadOptions(min_silence_duration_ms=300, speech_pad_ms=200)
        caso = np.random.default_rng(0)
        rumore = (caso.standard_normal(FREQ * 3) * 0.01).astype(np.float32)
        rumore[FREQ:FREQ + 1600] = 0  # un buco come quelli della cattura
        clic = np.zeros(FREQ * 3, np.float32)
        clic[::4000] = 0.8
        for nome, audio in (("rumore con buchi", rumore), ("clic", clic)):
            self.assertEqual(get_speech_timestamps(audio, opzioni), [], nome)

    def test_ricampiona(self):
        x = np.sin(np.linspace(0, 100, 48000)).astype(np.float32)
        self.assertEqual(len(ricampiona(x, 48000, 16000)), 16000)



class TestTastoAVuoto(unittest.TestCase):
    """Sulla voce vera del collaudo: premere il tasto senza parlare faceva dire "Thank you all." nella call."""

    def test_energia_voce(self):
        from vb.riconoscimento_whisper import SOGLIA_VOCE_RMS, energia_voce
        silenzio = (np.random.default_rng(1).standard_normal(FREQ * 4) * 0.001).astype(np.float32)
        self.assertLess(energia_voce(silenzio), SOGLIA_VOCE_RMS)
        clic = silenzio.copy()
        clic[FREQ] = 0.9  # un clic del tasto non basta
        self.assertLess(energia_voce(clic), SOGLIA_VOCE_RMS)
        parola = silenzio.copy()  # "sì" di 0,3 s dentro 4 s di silenzio: deve passare
        parola[FREQ:FREQ + 4800] += (np.sin(np.arange(4800) * 0.1) * 0.05).astype(np.float32)
        self.assertGreater(energia_voce(parola), SOGLIA_VOCE_RMS)
        self.assertEqual(energia_voce(np.zeros(0, np.float32)), 0.0)

    def test_saturazione(self):
        from vb.riconoscimento_whisper import saturazione
        self.assertEqual(saturazione(np.full(100, 0.5, np.float32)), 0.0)
        self.assertGreater(saturazione(np.array([0.99, -0.98, 0.1, 0.2], np.float32)), 0.4)

    def riconoscitore(self, testo, voce):
        from unittest import mock
        from vb import riconoscimento_whisper as rw
        segmento = SimpleNamespace(text=testo, no_speech_prob=0.1, avg_logprob=-0.2, compression_ratio=1.0)

        class Modello:
            def transcribe(self, audio, **k):
                return iter([segmento]), SimpleNamespace(language="it", language_probability=0.9)

        r = rw.RiconoscitoreWhisper("small", usa_gpu=False)
        r._modello = Modello()
        verifica = mock.patch.object(rw, "c_e_voce", return_value=voce)
        verifica.start()
        self.addCleanup(verifica.stop)
        return r

    def test_grazie_a_tutti_senza_voce_scartato(self):
        for testo in ("Grazie a tutti.", "Grazie.", " Thank you all.", "Grazie mille!"):
            tr = self.riconoscitore(testo, voce=False).trascrivi(np.zeros(FREQ, np.float32), "it")
            self.assertEqual(tr.testo, "", testo)
            self.assertEqual(tr.scartata, testo.strip())

    def test_grazie_detto_davvero_passa(self):
        tr = self.riconoscitore("Grazie a tutti.", voce=True).trascrivi(np.zeros(FREQ, np.float32), "it")
        self.assertEqual(tr.testo, "Grazie a tutti.")

    def test_frase_normale_non_interroga_il_vad(self):
        from vb import riconoscimento_whisper as rw
        r = self.riconoscitore("Grazie a tutti per la pazienza, procedo con l'isolamento.", voce=False)
        self.assertEqual(r.trascrivi(np.zeros(FREQ, np.float32), "it").testo,
                         "Grazie a tutti per la pazienza, procedo con l'isolamento.")
        self.assertFalse(rw.c_e_voce.called)

    def test_vad_silero_vero(self):
        import shutil
        import subprocess
        import tempfile
        import wave
        try:
            import importlib.util
            if importlib.util.find_spec("faster_whisper") is None:
                raise ImportError
        except ImportError:
            self.skipTest("faster-whisper non installato")
        from vb.riconoscimento_whisper import c_e_voce
        silenzio = (np.random.default_rng(2).standard_normal(FREQ * 3) * 0.001).astype(np.float32)
        self.assertFalse(c_e_voce(silenzio))
        if not shutil.which("espeak-ng"):
            self.skipTest("espeak-ng non installato: controllo positivo saltato")
        with tempfile.TemporaryDirectory() as d:
            wav = os.path.join(d, "v.wav")
            subprocess.run(["espeak-ng", "-v", "it", "-w", wav, "Grazie a tutti"], check=True)
            with wave.open(wav) as w:
                sr, dati = w.getframerate(), np.frombuffer(w.readframes(w.getnframes()), np.int16)
        self.assertTrue(c_e_voce(ricampiona(dati.astype(np.float32) / 32768, sr, FREQ)))


class TestWhisperSuGpu(unittest.TestCase):
    """Collaudo su Windows con RTX 3090: il modello si caricava "su cuda", poi la prima trascrizione falliva
    perché cublas64_12.dll non era nel PATH. Il caricamento deve provare davvero la GPU e ricadere sulla CPU."""

    def finto_whisper(self, gpu_rotta: bool):
        import types
        creati = []

        class Modello:
            def __init__(self, percorso, device, compute_type):
                self.device = device
                creati.append((percorso, device))

            def transcribe(self, audio, **kw):
                if self.device == "cuda" and gpu_rotta:
                    raise RuntimeError("Library cublas64_12.dll is not found or cannot be loaded")
                return iter([]), types.SimpleNamespace(language="en", language_probability=1.0)

        modulo = types.ModuleType("faster_whisper")
        modulo.WhisperModel = Modello
        return modulo, creati

    def carica(self, gpu_rotta: bool):
        from unittest import mock
        from vb import riconoscimento_whisper as rw
        modulo, creati = self.finto_whisper(gpu_rotta)
        with mock.patch.dict(sys.modules, {"faster_whisper": modulo}), \
                mock.patch.object(rw, "cuda_disponibile", return_value=True), mock.patch.dict(rw._CARICATO, clear=True):
            r = rw.RiconoscitoreWhisper("large-v3-turbo", usa_gpu=True)
            r.carica()
        return r, creati

    def test_riavvio_della_catena_riusa_il_modello(self):
        """Prova 1.11.95: ogni riavvio caricava un Whisper nuovo (+1,3 GB) mentre il vecchio era ancora vivo."""
        from unittest import mock
        from vb import riconoscimento_whisper as rw
        modulo, creati = self.finto_whisper(False)
        with mock.patch.dict(sys.modules, {"faster_whisper": modulo}), \
                mock.patch.object(rw, "cuda_disponibile", return_value=True), mock.patch.dict(rw._CARICATO, clear=True):
            primo = rw.RiconoscitoreWhisper("large-v3-turbo", usa_gpu=True)
            primo.carica()
            secondo = rw.RiconoscitoreWhisper("large-v3-turbo", usa_gpu=True)
            secondo.carica()
            self.assertIs(secondo._modello, primo._modello)
            self.assertIs(secondo._lock, primo._lock)
            self.assertEqual(len(creati), 1)
            altro = rw.RiconoscitoreWhisper("small", usa_gpu=True)
            altro.carica()
            self.assertEqual(len(creati), 2, "modello cambiato nelle impostazioni: se ne carica uno nuovo")
            self.assertEqual(list(rw._CARICATO), [("small", True, "float16")], "e il vecchio non resta in memoria")

    def test_gpu_che_fallisce_alla_prima_trascrizione(self):
        with self.assertLogs("voicebridge.whisper", "WARNING"):
            r, creati = self.carica(gpu_rotta=True)
        self.assertEqual(r.dispositivo, "cpu")
        self.assertEqual(creati, [("large-v3-turbo", "cuda"), ("small", "cpu")])

    def test_gpu_buona(self):
        r, creati = self.carica(gpu_rotta=False)
        self.assertEqual(r.dispositivo, "cuda")
        self.assertEqual(creati, [("large-v3-turbo", "cuda")])

    def test_dll_nvidia_nel_path_su_windows(self):
        import tempfile
        from unittest import mock
        from vb import riconoscimento_whisper as rw
        with tempfile.TemporaryDirectory() as radice:
            sp = os.path.join(radice, "Lib", "site-packages")
            for pacchetto in ("cublas", "cudnn"):
                os.makedirs(os.path.join(sp, "nvidia", pacchetto, "bin"))
            ambiente = {"PATH": "cartella_sistema"}
            with mock.patch.object(sys, "platform", "win32"), mock.patch.object(sys, "prefix", radice), \
                    mock.patch("site.getsitepackages", return_value=[sp]), \
                    mock.patch("site.ENABLE_USER_SITE", False), mock.patch.dict(os.environ, ambiente, clear=True), \
                    mock.patch("os.path.normcase", str.lower):  # come su Windows: il PATH deve tenere le maiuscole
                rw._prepara_dll_cuda()
                rw._prepara_dll_cuda()  # la seconda volta non aggiunge doppioni
                parti = os.environ["PATH"].split(os.pathsep)
        self.assertEqual(parti, [os.path.join(sp, "nvidia", "cublas", "bin"), os.path.join(sp, "nvidia", "cudnn", "bin"),
                                 "cartella_sistema"])


class TestCorrezioniStato(unittest.TestCase):
    def costruisci(self, stt, trad, sintesi=None, **imp):
        self.reg = Registro()
        self.riprodotte = []
        p = PipelineVoiceBridge(Impostazioni(**imp), stt, trad, sintesi or SintesiFinta(),
                                lambda a, s: (self.riprodotte.append(1), time.sleep(0.05)), eventi=self.reg)
        self.addCleanup(p.chiudi)
        return p

    def test_mentre_parlo_la_corsia_loro_non_cambia_lo_stato(self):
        p = self.costruisci(STTFinto("Hello", "en"), TraduttoreFinto("Ciao", ritardo=0.01))
        p.inizia_parlato()
        n = len(self.reg.di("stato"))
        p._q_loro.put(("finale", np.zeros(FREQ, np.float32)))
        self.assertTrue(attendi(lambda: any(a[2] for a in self.reg.di("sottotitolo_loro"))))
        time.sleep(0.05)
        self.assertEqual(self.reg.di("stato")[n:], [], "la fase 'registrazione' non deve essere sovrascritta")
        p.fine_parlato()

    def test_dopo_scarta_torna_pronto(self):
        p = self.costruisci(STTFinto("Entro le 15."), TraduttoreFinto("By 5 PM."))
        parla(p)
        self.assertTrue(attendi(lambda: self.reg.di("avviso_cifre")))
        p.conferma_frase(self.reg.di("avviso_cifre")[0][0], False)
        self.assertTrue(attendi(lambda: self.reg.di("stato")[-1] == ("pronto",)))

    def test_dettaglio_mostra_originale_e_traduzione(self):
        p = self.costruisci(STTFinto("Entro le 15."), TraduttoreFinto("By 5 PM."))
        parla(p)
        self.assertTrue(attendi(lambda: self.reg.di("avviso_cifre")))
        dettaglio = self.reg.di("avviso_cifre")[0][2]
        self.assertIn("nell'originale: 15:00", dettaglio)
        self.assertIn("nella traduzione: 17:00", dettaglio)

    def test_errore_poi_di_nuovo_pronto(self):
        class TraduttoreRotto:
            cloud = False

            def traduci_stream(self, *a):
                raise ConnectionError("Ollama spento")
                yield

        p = self.costruisci(STTFinto("Ciao"), TraduttoreRotto())
        parla(p)
        self.assertTrue(attendi(lambda: self.reg.di("errore")))
        self.assertIn("Ollama spento", self.reg.di("errore")[0][0])
        self.assertTrue(attendi(lambda: self.reg.di("stato")[-1] == ("pronto",)))

    def test_trascrizioni_solo_se_attive(self):
        import tempfile
        from pathlib import Path
        os.environ["APPDATA"] = tempfile.mkdtemp()
        p = self.costruisci(STTFinto("Va bene."), TraduttoreFinto("All right."))
        parla(p)
        self.assertTrue(attendi(lambda: self.riprodotte))
        self.assertIsNone(p.trascrizioni)
        self.assertFalse((Path(os.environ["APPDATA"]) / "VoiceBridge" / "trascrizioni").exists())
        p2 = self.costruisci(STTFinto("Va bene."), TraduttoreFinto("All right."), salva_trascrizioni=True)
        parla(p2)
        self.assertTrue(attendi(lambda: p2.trascrizioni.file_di_oggi().exists()))
        testo = p2.trascrizioni.file_di_oggi().read_text(encoding="utf-8")
        self.assertIn("tu: Va bene.", testo)
        self.assertIn("→ All right.", testo)


if __name__ == "__main__":
    unittest.main()
