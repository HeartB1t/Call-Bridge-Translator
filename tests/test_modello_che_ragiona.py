"""Prova sul portatile della 1.12.0: «qwen3:4b» di Ollama ragionava invece di tradurre (0 frasi giuste su 19)."""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vb.traduzione_motori import (  # noqa: E402
    MODELLO_SENZA_RAGIONAMENTO, ModelloCheRagiona, TraduttoreOllama, prova_traduzione)


def _finto_ollama(pezzi, corpi=None):
    class Risposta:
        def __init__(self, req):
            if corpi is not None:
                corpi.append(json.loads(req.data))

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def read(self, *_):
            return b""

        def __iter__(self):
            return iter(json.dumps({"message": {"content": p}}).encode() for p in pezzi)

    return mock.patch("urllib.request.urlopen", lambda req, timeout=None: Risposta(req))


class TestModelloCheRagiona(unittest.TestCase):
    def traduci(self, pezzi, testo="Ci sentiamo domani alle dieci.", da="it", a="en", corpi=None):
        with _finto_ollama(pezzi, corpi):
            return "".join(TraduttoreOllama("qwen3:4b").traduci_stream(testo, da, a))

    def test_ragionamento_del_portatile_scartato(self):
        for inizio in ("Okay, let's tackle this translation request. The user wants me to translate",
                       "We are given a context and a sentence in Italian. We need to translate it into English.",
                       "Hmm.</think>Talk to you tomorrow at ten."):
            with self.subTest(inizio=inizio[:30]), self.assertRaises(ModelloCheRagiona):
                self.traduci([inizio[:20], inizio[20:]])

    def test_traduzioni_vere_passano(self):
        for frase in ("Okay, let's see. The user wants to reinstall the agent on the server tomorrow.",
                      "First, I need to restart the console.", "Talk to you tomorrow at ten."):
            with self.subTest(frase=frase):
                self.assertEqual(self.traduci([frase[:7], frase[7:]], testo="frase qualunque"), frase)

    def test_parole_gia_nella_frase_da_tradurre(self):
        # en -> it: se le parole sono nell'originale non è un ragionamento
        frase = "Siamo partiti da un contesto: we are given a context"
        self.assertEqual(self.traduci([frase], testo="We started from a context: we are given a context",
                                      da="en", a="it"), frase)

    def test_limite_di_lunghezza_della_risposta(self):
        corpi = []
        self.traduci(["Talk to you tomorrow at ten."], corpi=corpi)
        limite = corpi[0]["options"]["num_predict"]
        self.assertGreater(limite, 60)
        self.assertLess(limite, 200, "un ragionamento di decine di righe deve fermarsi in pochi secondi")

    def test_prova_della_configurazione(self):
        with _finto_ollama(["Talk to you tomorrow at ten."]):
            secondi, tradotto = prova_traduzione("http://127.0.0.1:11434", MODELLO_SENZA_RAGIONAMENTO)
        self.assertEqual(tradotto, "Talk to you tomorrow at ten.")
        self.assertGreaterEqual(secondi, 0)
        with _finto_ollama(["We are given a context. We need to translate the sentence into English."]), \
                self.assertRaises(ModelloCheRagiona):
            prova_traduzione("http://127.0.0.1:11434", "qwen3:4b")
        with _finto_ollama([""]), self.assertRaises(ValueError):
            prova_traduzione("http://127.0.0.1:11434", MODELLO_SENZA_RAGIONAMENTO)

    def test_la_scheda_piccola_usa_la_versione_instruct(self):
        from vb.configurazione_iniziale import ProfiloPC, scegli_motori
        for gb in (4, 6, 8):
            self.assertEqual(scegli_motori(ProfiloPC("GPU", gb, 16)).modello_ollama, MODELLO_SENZA_RAGIONAMENTO)
        self.assertIn("instruct", MODELLO_SENZA_RAGIONAMENTO)


class TestBarraDiceCosaFare(unittest.TestCase):
    def test_errore_chiaro_senza_stato_errore(self):
        from vb.pipeline_traduzione_live import PipelineVoiceBridge
        finta = mock.Mock()
        finta._ultimo_avviso_ollama = -1000.0
        finta.correttore_modello = None
        PipelineVoiceBridge._errore(finta, "ascolto", ModelloCheRagiona("qwen3:4b"))
        messaggio = finta.eventi.errore.call_args[0][0]
        self.assertIn("qwen3:4b", messaggio)
        self.assertIn(MODELLO_SENZA_RAGIONAMENTO, messaggio)
        finta.eventi.stato.assert_not_called()



class TestCorrettoreModello(unittest.TestCase):
    """Banco 1.13.5: l'app scaricava e metteva da sola un altro modello alla prima frase scartata. Ora lo dice e basta:
    avviso giallo fisso dopo GIALLO_DOPO frasi scartate di fila, rosso dopo ROSSO_DOPO; niente download, niente
    cambio del traduttore, niente impostazioni salvate."""

    def crea(self, modello="gemma4:12b"):
        from vb.modello_senza_ragionamento import CorrettoreModello
        self.avvisi = []
        self.traduttore = TraduttoreOllama(modello)
        return CorrettoreModello(self.traduttore, lambda testo, rosso: self.avvisi.append((testo, rosso)))

    def test_una_frase_scartata_non_allarma(self):
        c = self.crea()
        c.ragiona("gemma4:12b")
        c.ragiona("gemma4:12b")
        self.assertEqual(self.avvisi, [])
        self.assertEqual(self.traduttore.modello, "gemma4:12b")

    def test_giallo_poi_rosso_mai_cambio(self):
        from vb.modello_senza_ragionamento import GIALLO_DOPO, ROSSO_DOPO
        c = self.crea()
        for _ in range(GIALLO_DOPO):
            c.ragiona("gemma4:12b")
        self.assertEqual(len(self.avvisi), 1)
        self.assertIn("gemma4:12b", self.avvisi[0][0])
        self.assertFalse(self.avvisi[0][1], "giallo")
        for _ in range(ROSSO_DOPO - GIALLO_DOPO):
            c.ragiona("gemma4:12b")
        self.assertTrue(self.avvisi[-1][1], "rosso")
        self.assertEqual(self.traduttore.modello, "gemma4:12b", "il modello non cambia mai da solo")
        self.assertFalse(hasattr(c, "_passa") or hasattr(c, "_ricorda"))

    def test_una_traduzione_riuscita_toglie_l_avviso(self):
        from vb.modello_senza_ragionamento import GIALLO_DOPO
        c = self.crea()
        for _ in range(GIALLO_DOPO):
            c.ragiona("gemma4:12b")
        c.riuscita()
        self.assertEqual(self.avvisi[-1], ("", False))
        self.assertEqual(c.scartate_di_fila, 0)
        n = len(self.avvisi)
        c.riuscita()
        self.assertEqual(len(self.avvisi), n, "senza avviso in vista non si manda niente")
        c.ragiona("gemma4:12b")
        self.assertEqual(len(self.avvisi), n, "il conto riparte da zero")

    def test_controllo_all_avvio_propone_e_non_cambia(self):
        from vb.modello_senza_ragionamento import da_controllare
        self.assertTrue(da_controllare("qwen3:4b"))
        self.assertTrue(da_controllare("qwen3:4b-thinking-2507-q4_K_M"))
        self.assertFalse(da_controllare("qwen3:8b"))
        self.assertFalse(da_controllare(MODELLO_SENZA_RAGIONAMENTO))
        c = self.crea("qwen3:4b")
        with _finto_ollama(["Okay, let's tackle this translation request. The user wants me to translate it."]):
            c.controlla_all_avvio()
        self.assertEqual(self.traduttore.modello, "qwen3:4b")
        self.assertEqual(len(self.avvisi), 1)
        self.assertIn(MODELLO_SENZA_RAGIONAMENTO, self.avvisi[0][0])


class TestRispostaDiServizio(unittest.TestCase):
    def traduci(self, risposta, testo):
        with _finto_ollama([risposta]):
            return "".join(TraduttoreOllama(MODELLO_SENZA_RAGIONAMENTO).traduci_stream(testo, "it", "en"))

    def test_frasi_del_modello_scartate(self):
        from vb.traduzione_motori import RispostaDiServizio
        for risposta in ("I don't understand.", "I'm sorry, I don't understand that.",
                         "(No translation provided as the input appears to be a garbled sentence.)"):
            with self.subTest(risposta=risposta), self.assertRaises(RispostaDiServizio):
                self.traduci(risposta, "Manda il mio IOC sulla VM")

    def test_non_capisco_vero_passa(self):
        self.assertEqual(self.traduci("I don't understand.", "Non capisco."), "I don't understand.")
        self.assertEqual(self.traduci("Sorry, I'm late.", "Scusa, sono in ritardo."), "Sorry, I'm late.")



class TestRagionamentoDellaProva122(unittest.TestCase):
    """Prova 1.12.2 sul portatile: il ragionamento cominciava in un modo nuovo ed è finito nei sottotitoli; la prova
    all'avvio dava ValueError e il modello non cambiava."""
    RAGIONAMENTO = ("We are translating from English to Italian. The context is a work call for a cybersecurity "
                    "team. We note: - The phrase \"send me the report\" is a request. - \"by Friday\" is a deadline.")

    def pipeline(self):
        from vb.mascheramento_dati_sensibili import MascheratoreDati
        from vb.pipeline_traduzione_live import PipelineVoiceBridge
        p = PipelineVoiceBridge.__new__(PipelineVoiceBridge)
        p.maschera_attiva, p.mascheratore, p._contesti = False, MascheratoreDati(), {}
        p.traduttore = TraduttoreOllama("qwen3:4b")
        return p

    def test_sottotitoli_della_corsia_loro(self):
        p = self.pipeline()
        visti = []
        with _finto_ollama([self.RAGIONAMENTO[i:i + 7] for i in range(0, len(self.RAGIONAMENTO), 7)]), \
                self.assertRaises(ModelloCheRagiona):
            for sottotitolo in p._traduzione_progressiva("Can you send me the report by Friday?", "en", "it"):
                visti.append(sottotitolo)
        self.assertEqual(visti, [], "nessun pezzo di ragionamento nei sottotitoli")

    def test_voce_della_corsia_tu(self):
        p = self.pipeline()
        visti = []
        with _finto_ollama([self.RAGIONAMENTO]), self.assertRaises(ModelloCheRagiona):
            for frase, _ in p._frasi_tradotte("Mi mandi il report entro venerdì?", "it", "en"):
                visti.append(frase)
        self.assertEqual(visti, [])

    def test_risposta_lunga_senza_parole_note(self):
        lunga = "Ciao. " + "Questa è una frase che continua e continua senza fine. " * 6
        with _finto_ollama([lunga[i:i + 10] for i in range(0, len(lunga), 10)]), self.assertRaises(ModelloCheRagiona):
            list(TraduttoreOllama("qwen3:4b").traduci_stream("Hello.", "en", "it"))

    def test_prova_all_avvio_troncata_propone_soltanto(self):
        from vb.modello_senza_ragionamento import CorrettoreModello
        traduttore = TraduttoreOllama("qwen3:4b")
        avvisi = []
        c = CorrettoreModello(traduttore, lambda testo, rosso: avvisi.append(testo))
        # troncato dal limite di lunghezza: nessuna parola nota, solo troppo lungo
        troncato = "Ci sentiamo domani alle dieci, ma prima vediamo bene ogni parola della frase e il suo tono, " * 2
        with _finto_ollama([troncato]):
            c.controlla_all_avvio()
        self.assertEqual(traduttore.modello, "qwen3:4b")
        self.assertEqual(len(avvisi), 1)

    def test_traduzioni_che_parlano_di_tradurre(self):
        with _finto_ollama(["Can you translate this document for me?"]):
            self.assertEqual("".join(TraduttoreOllama("qwen3:4b").traduci_stream(
                "Puoi tradurmi questo documento?", "it", "en")), "Can you translate this document for me?")

    def test_limite_piu_stretto(self):
        from vb.traduzione_motori import _limite_uscita
        self.assertLess(_limite_uscita("Can you send me the report by Friday?", "it"), 80)
        self.assertGreater(_limite_uscita("x" * 100, "ja"), 140)


if __name__ == "__main__":
    unittest.main()


class TestRagionamentoCheDescriveLaSituazione(unittest.TestCase):
    """Prova 1.12.3 sul portatile: con qwen3:4b forzato questa frase è passata nella call (corsia tu)."""
    FUGA = ("We are in a live call for a cybersecurity team (SOC, EDR, IT support, tickets). The context is the "
            "ongoing conversation. The user has provided a")

    def test_la_fuga_del_portatile_non_esce(self):
        with _finto_ollama([self.FUGA[i:i + 9] for i in range(0, len(self.FUGA), 9)]), \
                self.assertRaises(ModelloCheRagiona):
            list(TraduttoreOllama("qwen3:4b").traduci_stream("Riavvia l'agente sul server entro stasera.", "it", "en"))

    def test_una_o_due_parole_simili_in_una_traduzione_vera_passano(self):
        for frase, testo in (("The user has provided the logs from the live call.",
                              "L'utente ha fornito i log della chiamata dal vivo."),
                             ("Check the instructions in the ticket.", "Controlla le istruzioni nel ticket.")):
            with self.subTest(frase=frase), _finto_ollama([frase]):
                self.assertEqual("".join(TraduttoreOllama("qwen3:4b").traduci_stream(testo, "it", "en")), frase)

    def test_nessuna_traduzione_di_riferimento_scartata(self):
        import csv
        from vb.traduzione_motori import _ragionamento_al_posto_della_traduzione
        radice = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        coppie = []
        with open(os.path.join(radice, "diagnostics", "frasi_prova_it_en.csv"), encoding="utf-8") as f:
            coppie += [(r["italiano"], r["inglese_riferimento"]) for r in csv.DictReader(f, delimiter=";")]
        with open(os.path.join(radice, "diagnostics", "frasi_traduzioni.csv"), encoding="utf-8") as f:
            coppie += [(r["testo"], a) for r in csv.DictReader(f, delimiter=";") for a in r["attese"].split("|") if a]
        self.assertGreater(len(coppie), 50)
        scartate = [b for a, b in coppie if _ragionamento_al_posto_della_traduzione(a, b)]
        self.assertEqual(scartate, [])


class TestPipelineSenzaCambio(unittest.TestCase):
    def test_scarto_in_call_passa_al_correttore_e_basta(self):
        from vb.pipeline_traduzione_live import PipelineVoiceBridge
        finta = mock.Mock()
        finta._ultimo_avviso_ollama = -1000.0
        PipelineVoiceBridge._errore(finta, "ascolto", ModelloCheRagiona("gemma4:12b"))
        finta.correttore_modello.ragiona.assert_called_once_with("gemma4:12b")
        finta.eventi.errore.assert_not_called()

    def test_traduzione_riuscita_azzera(self):
        from vb.pipeline_traduzione_live import PipelineVoiceBridge
        finta = mock.Mock()
        self.assertEqual("".join(PipelineVoiceBridge._segna_riuscita(finta, iter(["Ci ", "sentiamo."]))), "Ci sentiamo.")
        finta.correttore_modello.riuscita.assert_called_once()
        finta = mock.Mock()
        list(PipelineVoiceBridge._segna_riuscita(finta, iter(["", " "])))
        finta.correttore_modello.riuscita.assert_not_called()


class TestAvvisoFissoSullaBarra(unittest.TestCase):
    def test_resta_finche_serve(self):
        from vb import qt_senza_schermo
        qt_senza_schermo.prepara(forza=True)
        from PySide6.QtWidgets import QApplication
        from vb.barra_sottotitoli import BarraSottotitoli
        from vb.impostazioni import Impostazioni
        from vb.ponte_segnali_qt import PonteEventi
        app = QApplication.instance() or QApplication([])
        ponte = PonteEventi()
        barra = BarraSottotitoli(Impostazioni(), ponte)
        self.addCleanup(barra.deleteLater)
        barra.show()
        barra.mostra_avviso_fisso("Il modello x non sta traducendo", False)
        self.assertTrue(barra.riga_avviso.isVisible())
        self.assertFalse(barra.riga_avviso._attesa.isActive(), "nessun conto alla rovescia")
        barra.mostra_avviso("altro avviso")
        barra.riga_avviso._sparisci()
        app.processEvents()
        self.assertEqual(barra.riga_avviso.testo.text(), "Il modello x non sta traducendo", "torna dopo l'altro")
        barra.mostra_avviso_fisso("", False)
        self.assertIsNone(barra._avviso_fisso)
