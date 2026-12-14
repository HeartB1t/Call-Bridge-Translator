"""Difetti visti dal banco sulla 1.13.1 (PC fisso), ognuno lungo la strada che fa l'utente.

- B: un nome che non è della libreria ufficiale di Ollama (hf.co/…, nome/modello, …-cloud) non si salva dal campo,
  non resta nel file se ci arriva da fuori, e non compare nella tendina.
- C: scaricato dalla tendina, sotto resta la prova (frase tradotta e tempo); «In uso» nella finestra dei modelli è
  il modello salvato, non quello appena scelto.
- D: i nomi lunghi nella tendina si leggono interi.
- E: il resoconto durante la call ha il conteggio delle frasi giusto e una riga vuota tra le frasi.
- F: «Aggiorna» segue la lingua dell'interfaccia e i pulsanti non si stringono sotto il loro testo.
- La voce di Claude nella tendina Traduzione non porta più un modello fisso nel nome."""
import importlib
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vb import qt_senza_schermo  # noqa: E402

qt_senza_schermo.prepara(forza=True)

from PySide6.QtWidgets import QApplication  # noqa: E402

from vb import impostazioni as imp_mod  # noqa: E402
from vb import interfaccia  # noqa: E402
from vb.impostazioni import Impostazioni  # noqa: E402

NON_AMMESSI = ["hf.co/x/y", "HF.CO/bartowski/Qwen3-GGUF:Q4_K_M", "utente/modello:latest", "qwen3:480b-cloud",
               "gpt-oss:cloud"]


class Base(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        cartella = tempfile.TemporaryDirectory()
        self.addCleanup(cartella.cleanup)
        ambiente = mock.patch.dict(os.environ, {"APPDATA": cartella.name, "VB_SENZA_DISPOSITIVI": "1"})
        ambiente.start()
        self.addCleanup(ambiente.stop)
        imp_mod.avvisi_caricamento()   # niente avvisi lasciati da altri test
        imp_mod.allarmi_caricamento()

    def finestra(self, imp=None):
        from vb.finestra_impostazioni import FinestraImpostazioni
        f = FinestraImpostazioni(imp or Impostazioni())

        def chiudi():
            f.close()
            f.deleteLater()
            self.app.processEvents()
        self.addCleanup(chiudi)
        return f


class TestNomeNonAmmesso(Base):
    def test_regola(self):
        for nome in NON_AMMESSI:
            self.assertFalse(imp_mod.modello_ollama_ammesso(nome), nome)
        for nome in ("qwen3:8b", "qwen3:30b-a3b-instruct-2507-q4_K_M", "gemma4:12b", "mistral-small3.2:24b",
                     "qwen3"):
            self.assertTrue(imp_mod.modello_ollama_ammesso(nome), nome)

    def test_dal_campo_salva_non_scrive_niente(self):
        """La strada del banco: scritto nel campo, premuto Salva. Prima finiva in impostazioni.json."""
        f = self.finestra()
        salvate = []
        f.salvate.connect(salvate.append)
        for nome in NON_AMMESSI:
            f.modello_ollama.setText(nome)
            f._verifica_modello()
            self.assertIn("libreria ufficiale", f.stato_modelli.text(), nome)
            f._salva()
            self.assertEqual(salvate, [], nome)
            self.assertFalse(imp_mod.percorso_file().exists(), "il file non deve essere scritto")
            self.assertIn("libreria ufficiale", f.errore_salvataggio.text())
            self.assertEqual(f.tab.tabText(f.tab.currentIndex()), interfaccia.t("Motori"))
        f.modello_ollama.setText("qwen3:8b")
        f._salva()
        self.assertEqual(len(salvate), 1)
        self.assertEqual(json.loads(imp_mod.percorso_file().read_text(encoding="utf-8"))["modello_ollama"],
                         "qwen3:8b")

    def test_dal_file_all_avvio_torna_il_predefinito_con_un_avviso(self):
        imp_mod.percorso_file().parent.mkdir(parents=True, exist_ok=True)
        imp_mod.percorso_file().write_text(json.dumps({"modello_ollama": "hf.co/x/y"}), encoding="utf-8")
        with self.assertLogs("voicebridge", "WARNING") as registro:
            imp = imp_mod.carica()
        self.assertEqual(imp.modello_ollama, Impostazioni().modello_ollama)
        self.assertIn("hf.co/x/y", "\n".join(registro.output), "banco 1.13.2: una riga nel registro")
        allarmi = imp_mod.allarmi_caricamento()
        self.assertTrue(any("hf.co/x/y" in a and "libreria ufficiale" in a for a in allarmi), allarmi)
        self.assertEqual(imp_mod.allarmi_caricamento(), [], "una volta sola")
        # Il file è già corretto (prima restava col nome scartato finché non si salvava); il resto è intatto.
        dati = json.loads(imp_mod.percorso_file().read_text(encoding="utf-8"))
        self.assertEqual(dati["modello_ollama"], Impostazioni().modello_ollama)
        self.assertEqual(dati.get("dimensione_testo", "assente"), "assente")

    def test_la_tendina_non_li_mostra(self):
        f = self.finestra()
        f._riempi_modelli(["qwen3:8b", "hf.co/x/y", "nome/modello:1b", "qwen3:480b-cloud"])
        self.assertEqual(f.modello_ollama.nomi(), ["qwen3:8b"])

    def test_cambiato_il_modello_la_finestra_d_avviso_vecchia_si_chiude(self):
        from vb.ponte_segnali_qt import PonteEventi
        ponte = PonteEventi()
        chiuse = []
        ponte.segnale_chiudi_allarme.connect(lambda: chiuse.append(1))
        ponte.chiudi_allarme()
        self.app.processEvents()
        self.assertEqual(chiuse, [1])


class TestScaricatoDallaTendina(Base):
    def test_resta_la_prova_con_frase_e_tempo(self):
        f = self.finestra()
        f._riempi_modelli(["qwen3:8b"])
        f._da_scaricare = "qwen3:14b"
        f._scaricamento_in_corso = "qwen3:14b"
        from vb.finestra_modelli import testo_provato
        testo = testo_provato("qwen3:14b", "Ciao, mi senti?", 1.25)
        f._fine_scaricamento("qwen3:14b", True, testo, 1.25)
        self.assertEqual(f.testo_scaricamento.text(), testo)
        self.assertIn("«Ciao, mi senti?»", testo)
        self.assertRegex(testo, r"1[,.]2")
        self.assertFalse(f.riga_scaricamento.isHidden())
        self.assertTrue(f.pulsante_scarica.isHidden())
        self.assertEqual(f.modello_ollama.text(), "qwen3:14b")

    def test_in_uso_e_il_modello_salvato(self):
        from vb.configurazione_iniziale import ProfiloPC
        from vb.finestra_modelli import FinestraModelli
        f = self.finestra(Impostazioni(modello_ollama="qwen3:8b"))
        f.modello_ollama.setText("qwen3:30b-a3b-instruct-2507-q4_K_M")   # scelto, non salvato
        with mock.patch.object(FinestraModelli, "open"):
            dialogo = f.apri_modelli_verificati(pc=ProfiloPC("NVIDIA GeForce RTX 3090", 24.0, 32), lavoro=lambda *a: (1, ""))
        self.addCleanup(dialogo.deleteLater)
        in_uso = [n for n, p in dialogo.pulsanti.items() if p.text() == interfaccia.t("In uso")]
        self.assertNotIn("qwen3:30b-a3b-instruct-2507-q4_K_M", in_uso)


class TestFinestraModelliNelloSchermo(Base):
    def test_esito_sempre_in_vista(self):
        """Banco 1.13.2 (4K al 200%): la finestra era più alta dello schermo e l'esito finiva sotto la barra delle
        applicazioni. Ora l'elenco scorre e l'esito sta in fondo, dentro l'area di lavoro."""
        from vb.configurazione_iniziale import ProfiloPC
        from vb.finestra_modelli import FinestraModelli
        d = FinestraModelli(Impostazioni(), ProfiloPC("NVIDIA GeForce RTX 3090", 24.0, 32), "http://127.0.0.1:11434", [])
        self.addCleanup(d.deleteLater)
        d.show()
        self.app.processEvents()
        area = d.screen().availableGeometry()
        self.assertLessEqual(d.frameGeometry().bottom(), area.bottom())
        self.assertGreaterEqual(d.frameGeometry().top(), area.top())
        d.esito.setText("✓ prova")
        self.assertTrue(d.esito.isVisible())
        self.assertFalse(d.scorrevole.isAncestorOf(d.esito), "l'esito non scorre via con l'elenco")
        d.close()


class TestMenuLingue(Base):
    def test_nomi_latini_e_ricerca(self):
        """Banco 1.13.2: il curdo sorani era a 184/200 e con rotella o Fine non si raggiungeva. Ora accanto agli
        alfabeti non latini c'è il nome in lettere latine e scrivendo si trova la voce che lo contiene."""
        import unicodedata
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from vb.finestra_impostazioni import TendinaLingue, scelte_lingua_interfaccia
        voci = scelte_lingua_interfaccia()
        self.assertEqual(voci["ckb"], "کوردیی ناوەندی (Kurdish, Sorani)")
        self.assertEqual(voci["it"], "Italiano")
        for codice, testo in voci.items():
            lettere = [c for c in testo if c.isalpha()]
            if codice and not codice.startswith("#"):
                self.assertTrue(any("LATIN" in unicodedata.name(c, "") for c in lettere), f"{codice}: {testo}")
        t = TendinaLingue(voci, "it")
        self.addCleanup(t.deleteLater)
        t.show()
        QTest.keyClicks(t, "kurd")
        self.app.processEvents()
        self.assertTrue(t.view().isVisible(), "scrivendo si apre l'elenco")
        QTest.keyClick(t.view(), Qt.Key.Key_Return)
        self.app.processEvents()
        self.assertEqual(t.currentData(), "ckb")
        self.assertFalse(t.abilitata("#solo_menu"), "l'intestazione resta non sceglibile")
        t.hidePopup()


class TestNomiLunghi(Base):
    def test_si_leggono_interi(self):
        f = self.finestra()
        lunghi = ["qwen3:4b-instruct-2507-q4_K_M", "qwen3:30b-a3b-instruct-2507-q4_K_M"]
        f.modello_ollama.imposta_elenco(lunghi)
        f.modello_ollama.resize(160, 30)
        metriche = f.modello_ollama.fontMetrics()
        self.assertGreater(f.modello_ollama.larghezza_elenco(), max(metriche.horizontalAdvance(n) for n in lunghi))


class TestResocontoDuranteLaCall(unittest.TestCase):
    def test_conteggio_e_riga_vuota(self):
        from vb import resoconto_call as rc
        with tempfile.TemporaryDirectory() as cartella:
            ora = [datetime(2026, 3, 2, 14, 3, 12)]
            reg = rc.RegistroResoconti(Path(cartella), orologio=lambda: ora[0], sorveglia=False)
            try:
                for i in range(5):
                    reg.scrivi("loro" if i % 2 else "tu", f"Frase {i}.", f"Sentence {i}.")
                    ora[0] += timedelta(seconds=3)
                testo = reg.call.percorso.read_text(encoding="utf-8")
            finally:
                reg.ferma()
                reg.attendi_lavori(5)
        self.assertIn("5 (tu 3, loro 2)", testo)
        trascrizione = testo.split("## Trascrizione", 1)[1]
        self.assertIn("Sentence 0.\n\n**", trascrizione, "riga vuota dopo la prima traduzione")
        self.assertEqual(trascrizione.count("\n\n**"), 5, "una riga vuota prima di ogni frase")


class TestPulsantiTradotti(Base):
    def test_aggiorna_segue_la_lingua_e_non_si_taglia(self):
        vecchia = interfaccia.lingua()
        try:
            interfaccia.imposta("it")
            importlib.import_module("vb.finestra_impostazioni")   # importata con la lingua di prima
            for codice in ("en", "ckb"):
                interfaccia.imposta(codice)
                f = self.finestra(Impostazioni(lingua_interfaccia=codice))
                for pulsante in (f.pulsante_aggiorna_modelli, f.pulsante_aggiorna_cloud, f.pulsante_aggiorna_voci):
                    self.assertEqual(pulsante.text(), interfaccia.t("Aggiorna"), codice)
                    self.assertNotEqual(pulsante.text(), "Aggiorna", codice)
                for pulsante in (f.pulsante_aggiorna_modelli, f.pulsante_altri_modelli):
                    larghezza = pulsante.fontMetrics().horizontalAdvance(pulsante.text())
                    self.assertGreater(pulsante.minimumSizeHint().width(), larghezza, codice)
                cerca = f.pulsante_aggiorna_modelli.fontMetrics().horizontalAdvance(interfaccia.t("Cerco…"))
                self.assertGreater(f.pulsante_aggiorna_modelli.minimumSizeHint().width(), cerca, codice)
        finally:
            interfaccia.imposta(vecchia)


class TestVoceClaude(unittest.TestCase):
    def test_nessun_modello_fisso_nel_nome(self):
        testo = imp_mod.MOTORI_TRADUZIONE["claude"]
        self.assertNotIn("Haiku", testo)
        self.assertEqual(interfaccia.t_in("it", "Claude in cloud (con la tua chiave)"), "Claude in cloud (con la tua chiave)")


class TestTestiNonFissatiAllImport(unittest.TestCase):
    def test_nessun_testo_tradotto_in_cima_a_moduli_o_classi(self):
        """Un _t() scritto in cima a un modulo o a una classe resta nella lingua dell'avvio (banco 1.13.1:
        «Aggiorna» e la spiegazione delle voci in solo locale in italiano con l'interfaccia in un'altra lingua)."""
        import ast
        from pathlib import Path
        radice = Path(__file__).resolve().parent.parent
        trovati = []
        for file in [*radice.joinpath("vb").glob("*.py"), *radice.glob("*.py")]:
            albero = ast.parse(file.read_text(encoding="utf-8"))
            for nodo in ast.walk(albero):
                if not isinstance(nodo, (ast.Module, ast.ClassDef)):
                    continue
                for istruzione in nodo.body:
                    if not isinstance(istruzione, (ast.Assign, ast.AnnAssign)):
                        continue
                    for parte in ast.walk(istruzione):
                        if isinstance(parte, ast.Call) and getattr(parte.func, "id", "") in ("_t", "t"):
                            trovati.append(f"{file.name}:{istruzione.lineno}")
                            break
        self.assertEqual(trovati, [])

    def test_spiegazione_voci_segue_la_lingua(self):
        from vb.finestra_impostazioni import FinestraImpostazioni
        vecchia = interfaccia.lingua()
        try:
            interfaccia.imposta("en")
            self.assertEqual(FinestraImpostazioni.SPIEGAZIONE_SOLO_LOCALE.fget(None),
                             interfaccia.t_in("en", "Elenco vuoto perché «Solo locale» è attivo: Call Bridge Translator non "
                                              "contatta ElevenLabs. Per le tue voci togli la spunta in Privacy, "
                                              "Salva e riapri; con la voce ElevenLabs ciò che dici va a ElevenLabs "
                                              "in chiaro."))
        finally:
            interfaccia.imposta(vecchia)


if __name__ == "__main__":
    unittest.main()
