"""Modelli di traduzione più capaci, scaricati e verificati dall'app (vb/catalogo_modelli, vb/finestra_modelli)."""
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vb import catalogo_modelli as cat  # noqa: E402
from vb.configurazione_iniziale import MODELLO_4B, VIDEO_OLLAMA, ProfiloPC  # noqa: E402
from vb.impostazioni import Impostazioni  # noqa: E402
from vb.verifica_ollama import MODELLI_FISSATI, nome_intero  # noqa: E402

PC_4GB = ProfiloPC("NVIDIA GeForce GTX 1650 Ti", 4.0, 16)
PC_3090 = ProfiloPC("NVIDIA GeForce RTX 3090", 24.0, 32)
PC_SENZA = ProfiloPC("", 0, 16)


def _modello(nome):
    return next(m for m in cat.CATALOGO if nome_intero(m.nome) == nome_intero(nome))


class TestCatalogo(unittest.TestCase):
    def test_solo_modelli_con_impronta_ufficiale(self):
        self.assertGreaterEqual(len(cat.CATALOGO), 2)
        for m in cat.CATALOGO:
            self.assertIn(nome_intero(m.nome), MODELLI_FISSATI, f"{m.nome}: impronta non fissata")
            self.assertIn(m.nome.lower(), VIDEO_OLLAMA, f"{m.nome}: memoria video sconosciuta")
            self.assertGreater(m.scaricamento_gb, 0)

    def test_dal_piu_leggero_al_piu_capace(self):
        memorie = [cat.memoria_video(m.nome) for m in cat.CATALOGO]
        self.assertEqual(memorie, sorted(memorie))

    def test_giudizi(self):
        imp = Impostazioni()
        self.assertEqual(cat.giudica(_modello("qwen3:8b"), PC_3090, imp).stato, "consigliato")
        self.assertEqual(cat.giudica(_modello(MODELLO_4B), PC_3090, imp).stato, "ci_sta")
        piccolo = Impostazioni(modello_whisper="small")
        self.assertEqual(cat.giudica(_modello(MODELLO_4B), PC_4GB, piccolo).stato, "consigliato")
        stretto = cat.giudica(_modello("qwen3:8b"), PC_4GB, piccolo)
        self.assertEqual(stretto.stato, "stretto")
        self.assertIn("GB", stretto.testo)
        self.assertEqual(cat.giudica(_modello("qwen3:8b"), PC_SENZA, imp).stato, "processore")
        grande = _modello("qwen3:30b-a3b-instruct-2507-q4_K_M")
        self.assertEqual(cat.giudica(grande, PC_3090, imp).stato, "ci_sta", "24 GB: ci sta accanto a Whisper turbo")
        self.assertEqual(cat.giudica(grande, ProfiloPC("RTX 4070", 12.0, 32), imp).stato, "stretto")
        self.assertEqual(cat.giudica(_modello("qwen3:14b"), ProfiloPC("RTX 4070", 12.0, 32), imp).stato, "ci_sta")

    def test_ogni_modello_dice_per_quale_sistema(self):
        for m in cat.CATALOGO:
            self.assertIn("PC", m.sistema, m.nome)
            self.assertEqual(cat.descrivi(m), (m.descrizione, m.sistema), f"{m.nome}: testi da tradurre allineati")

    def test_proposta_automatica(self):
        imp = Impostazioni()
        self.assertEqual(cat.proposto(PC_3090, imp).nome, "qwen3:30b-a3b-instruct-2507-q4_K_M")
        self.assertEqual(cat.proposto(ProfiloPC("RTX 4070", 12.0, 32), imp).nome, "qwen3:14b")
        self.assertEqual(cat.proposto(ProfiloPC("RTX 3080", 10.0, 32), imp).nome, "qwen3:8b")
        self.assertEqual(cat.proposto(PC_4GB, Impostazioni(modello_whisper="small")).nome, MODELLO_4B)
        self.assertEqual(cat.proposto(PC_SENZA, imp).nome, MODELLO_4B)
        self.assertIsNone(cat.proposto(ProfiloPC("", 0, 8), imp))
        self.assertIsNone(cat.proposto(ProfiloPC("GT 1030", 2.0, 8), imp))

    def test_spazio_su_disco(self):
        m = _modello("qwen3:8b")
        self.assertTrue(cat.spazio_sufficiente(m, 100))
        self.assertFalse(cat.spazio_sufficiente(m, m.scaricamento_gb))
        self.assertTrue(cat.spazio_sufficiente(m, None), "spazio sconosciuto: non si blocca")
        with tempfile.TemporaryDirectory() as cartella:
            libero = cat.spazio_libero_gb(os.path.join(cartella, "non", "ancora", "creata"))
            self.assertIsNotNone(libero)
            self.assertGreater(libero, 0)

    def test_scarica_e_prova_solo_dalla_libreria_di_ollama(self):
        # Niente altri siti, spazi utente o modelli che girano sui server di Ollama (il testo della call uscirebbe).
        with mock.patch.object(cat, "scarica_modello_ollama") as scarica:
            for nome in ("hf.co/qualcuno/modello:Q4", "qualcuno/modello:7b", "gpt-oss:120b-cloud", "a b", "",
                         "modello:7b;rm", "../modello"):
                with self.assertRaises(ValueError, msg=nome):
                    cat.scarica_e_prova("http://127.0.0.1:11434", nome)
            scarica.assert_not_called()

    def test_modello_solo_ollama_scaricato_e_provato(self):
        ordine = []
        with mock.patch.object(cat, "scarica_modello_ollama", side_effect=lambda *a, **k: ordine.append("scarica")), \
                mock.patch("vb.traduzione_motori.prova_traduzione",
                           side_effect=lambda *a, **k: ordine.append("prova") or (0.9, "Ciao")):
            self.assertEqual(cat.scarica_e_prova("http://127.0.0.1:11434", "gemma3:12b"), (0.9, "Ciao"))
        self.assertEqual(ordine, ["scarica", "prova"])

    def test_sezioni_distinte(self):
        self.assertTrue(all(cat.verificato_da_call_bridge(m.nome) for m in cat.CATALOGO))
        self.assertFalse(any(cat.verificato_da_call_bridge(m.nome) for m in cat.SOLO_OLLAMA))
        self.assertTrue(all(cat.nome_scaricabile(m.nome) for m in cat.SOLO_OLLAMA))
        self.assertGreater(cat.memoria_video("gemma3:27b"), 17)

    def test_scarica_poi_prova(self):
        ordine = []
        with mock.patch.object(cat, "scarica_modello_ollama", side_effect=lambda *a, **k: ordine.append("scarica")), \
                mock.patch("vb.traduzione_motori.prova_traduzione",
                           side_effect=lambda *a, **k: ordine.append("prova") or (1.2, "Ciao")):
            self.assertEqual(cat.scarica_e_prova("http://127.0.0.1:11434", "qwen3:8b"), (1.2, "Ciao"))
        self.assertEqual(ordine, ["scarica", "prova"])

    def test_scaricamento_che_non_passa_il_controllo_non_prova(self):
        with mock.patch.object(cat, "scarica_modello_ollama", side_effect=RuntimeError("impronta diversa")), \
                mock.patch("vb.traduzione_motori.prova_traduzione") as prova:
            with self.assertRaises(RuntimeError):
                cat.scarica_e_prova("http://127.0.0.1:11434", "qwen3:8b")
            prova.assert_not_called()


class TestFinestra(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from vb import qt_senza_schermo
        qt_senza_schermo.prepara()
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        cartella = tempfile.TemporaryDirectory()
        self.addCleanup(cartella.cleanup)
        ambiente = mock.patch.dict(os.environ, {"APPDATA": cartella.name, "VB_SENZA_DISPOSITIVI": "1"})
        ambiente.start()
        self.addCleanup(ambiente.stop)

    def gira(self, finche, secondi=3.0):
        fine = time.monotonic() + secondi
        while time.monotonic() < fine:
            self.app.processEvents()
            if finche():
                return True
            time.sleep(0.01)
        return False

    def impostazioni(self, lavoro, imp=None):
        from vb.finestra_impostazioni import FinestraImpostazioni
        f = FinestraImpostazioni(imp or Impostazioni(modello_ollama=MODELLO_4B))
        self.addCleanup(f.deleteLater)
        f._modelli_noti = [MODELLO_4B]
        with mock.patch.object(cat, "spazio_libero_gb", return_value=500.0):
            dialogo = f.apri_modelli_verificati(pc=PC_3090, lavoro=lavoro)
        self.addCleanup(dialogo.close)
        return f, dialogo

    def test_in_uso_e_scarica(self):
        f, d = self.impostazioni(lambda *a: (1.0, "x"))
        self.assertFalse(d.pulsanti[MODELLO_4B].isEnabled(), "il modello in uso non si riscarica")
        self.assertTrue(d.pulsanti["qwen3:8b"].isEnabled())
        self.assertIn("Scarica", d.pulsanti["qwen3:8b"].text())
        self.assertEqual(d.giudizi["qwen3:8b"].stato, "consigliato")
        grande = "qwen3:30b-a3b-instruct-2507-q4_K_M"
        self.assertEqual(d.proposto, grande)
        self.assertIn(grande, d.proposta.text())
        self.assertTrue(d.pulsanti[grande].isDefault())
        self.assertFalse(d.pulsanti["qwen3:8b"].isDefault())

    def test_gia_il_piu_capace(self):
        grande = "qwen3:30b-a3b-instruct-2507-q4_K_M"
        f, d = self.impostazioni(lambda *a: (1.0, "x"), Impostazioni(modello_ollama=grande))
        self.assertIn("già", d.proposta.text())

    def test_riuscito_passa_nel_campo_ma_non_salva(self):
        avanzamenti = []

        def lavoro(indirizzo, nome, avanzamento):
            avanzamento("Scarico…", 0.5)
            avanzamenti.append(nome)
            return 0.9, "Il server è giù."
        f, d = self.impostazioni(lavoro)
        d.pulsanti["qwen3:8b"].click()
        self.assertTrue(self.gira(lambda: not d.in_corso))
        self.assertEqual(avanzamenti, ["qwen3:8b"])
        self.assertEqual(f.modello_ollama.text(), "qwen3:8b")
        self.assertIn("Salva", f.stato_modelli.text())
        self.assertIn("✓", d.esito.text())
        self.assertIn("0,9", d.esito.text())
        self.assertEqual(f._imp.modello_ollama, MODELLO_4B, "cambia solo al Salva")

    def test_sezione_solo_ollama_e_nome_a_mano(self):
        scaricati = []

        def lavoro(indirizzo, nome, avanzamento):
            scaricati.append(nome)
            return 1.1, "Ciao a tutti."
        f, d = self.impostazioni(lavoro)
        self.assertIn("gemma3:27b", d.pulsanti)
        self.assertNotEqual(d.proposto, "gemma3:27b", "si propone solo un modello verificato da Call Bridge Translator")
        d.nome_altro.setText("hf.co/qualcuno/modello")
        d.pulsante_altro.click()
        self.assertIn("✗", d.esito.text())
        self.assertEqual(scaricati, [], "fuori dalla libreria di Ollama non si scarica")
        d.nome_altro.setText("gemma3:4b")
        d.pulsante_altro.click()
        self.assertTrue(self.gira(lambda: not d.in_corso and scaricati))
        self.assertEqual(scaricati, ["gemma3:4b"])
        self.assertIn("solo da Ollama", d.esito.text())
        self.assertEqual(f.modello_ollama.text(), "gemma3:4b")
        self.assertTrue(d.pulsante_altro.isEnabled())

    def test_dalla_tendina_si_apre_pronta(self):
        from vb.finestra_impostazioni import FinestraImpostazioni
        from vb.traduzione_motori import ModelloOllama
        f = FinestraImpostazioni(Impostazioni(modello_ollama=MODELLO_4B))
        self.addCleanup(f.deleteLater)
        f._riempi_modelli([ModelloOllama(MODELLO_4B)])
        self.assertEqual(f._modelli_noti, [MODELLO_4B])
        indice = f.modello_ollama.findText("qwen3:14b")
        self.assertTrue(f.modello_ollama.da_scaricare(indice))
        self.assertIn("☁", f.modello_ollama.itemData(indice, f.modello_ollama.RUOLO_DIMENSIONE))
        f._scelto_dalla_tendina(0)                # un modello installato: niente da scaricare
        self.assertTrue(f.riga_scaricamento.isHidden())
        with mock.patch.object(cat, "spazio_libero_gb", return_value=500.0):
            f._scelto_dalla_tendina(indice)
        self.assertFalse(f.riga_scaricamento.isHidden(), "sotto la tendina: cosa manca e il pulsante")
        self.assertIn("qwen3:14b", f.testo_scaricamento.text())
        self.assertIn("9,3 GB", f.testo_scaricamento.text())
        self.assertTrue(f.barra_scaricamento.isHidden(), "non parte da solo: 9 GB si scaricano solo col pulsante")
        via = threading.Event()
        visti = []

        def lavoro(indirizzo, nome, avanzamento):
            avanzamento("Scarico qwen3:14b: 50 %", 0.5)
            via.wait(5)
            visti.append(nome)
            return 2.0, "Ciao."
        f.scarica_dalla_tendina(lavoro=lavoro)
        self.assertTrue(self.gira(lambda: f.barra_scaricamento.value() == 500))
        self.assertFalse(f.barra_scaricamento.isHidden(), "la barra di avanzamento sta accanto alla tendina")
        self.assertIn("50 %", f.testo_scaricamento.text())
        via.set()
        self.assertTrue(self.gira(lambda: not f._scaricamento_in_corso))
        self.assertEqual(visti, ["qwen3:14b"])
        self.assertEqual(f.modello_ollama.text(), "qwen3:14b")
        self.assertIn("qwen3:14b", f._modelli_noti)
        # Banco 1.13.1: la riga resta, con la prova (frase tradotta e tempo) al posto del pulsante.
        self.assertFalse(f.riga_scaricamento.isHidden())
        self.assertIn("«Ciao.»", f.testo_scaricamento.text())
        self.assertTrue(f.pulsante_scarica.isHidden())
        self.assertEqual(f._imp.modello_ollama, MODELLO_4B, "cambia solo al Salva")

    def test_scaricamento_dalla_tendina_fallito(self):
        from vb.finestra_impostazioni import FinestraImpostazioni
        from vb.traduzione_motori import ModelloOllama
        f = FinestraImpostazioni(Impostazioni(modello_ollama=MODELLO_4B))
        self.addCleanup(f.deleteLater)
        f._riempi_modelli([ModelloOllama(MODELLO_4B)])
        f._proponi_scaricamento("gemma4:12b")
        self.assertIn("solo da Ollama", f.testo_scaricamento.text())

        def lavoro(indirizzo, nome, avanzamento):
            raise RuntimeError("Ollama non risponde")
        f.scarica_dalla_tendina(lavoro=lavoro)
        self.assertTrue(self.gira(lambda: not f._scaricamento_in_corso))
        self.assertIn("✗", f.testo_scaricamento.text())
        self.assertFalse(f.pulsante_scarica.isHidden(), "si può riprovare")
        self.assertEqual(f.modello_ollama.text(), MODELLO_4B)

    def test_nome_iniziale(self):
        from vb.finestra_modelli import FinestraModelli
        with mock.patch.object(cat, "spazio_libero_gb", return_value=500.0):
            d = FinestraModelli(Impostazioni(modello_ollama=MODELLO_4B), PC_3090, "http://127.0.0.1:11434",
                                [MODELLO_4B], nome_iniziale="qwen3:14b")
            d2 = FinestraModelli(Impostazioni(modello_ollama=MODELLO_4B), PC_3090, "http://127.0.0.1:11434",
                                 [MODELLO_4B], nome_iniziale="phi4:14b")
        self.addCleanup(d.deleteLater)
        self.addCleanup(d2.deleteLater)
        self.assertTrue(d.pulsanti["qwen3:14b"].isDefault())
        self.assertFalse(d.pulsanti["qwen3:30b-a3b-instruct-2507-q4_K_M"].isDefault())
        self.assertEqual(d2.nome_altro.text(), "phi4:14b")
        self.assertTrue(d2.pulsante_altro.isDefault())

    def test_fallito_lascia_il_modello_di_prima(self):
        def lavoro(indirizzo, nome, avanzamento):
            raise RuntimeError("impronta diversa da quella ufficiale")
        f, d = self.impostazioni(lavoro)
        d.pulsanti["qwen3:8b"].click()
        self.assertTrue(self.gira(lambda: not d.in_corso))
        self.assertEqual(f.modello_ollama.text(), MODELLO_4B)
        self.assertIn("✗", d.esito.text())
        self.assertIn("non cambia", d.esito.text())
        self.assertTrue(d.pulsanti["qwen3:8b"].isEnabled(), "si può riprovare")

    def test_non_si_chiude_mentre_scarica(self):
        via = threading.Event()

        def lavoro(indirizzo, nome, avanzamento):
            via.wait(5)
            return 1.0, "ok"
        f, d = self.impostazioni(lavoro)
        d.show()
        d.pulsanti["qwen3:8b"].click()
        self.assertFalse(d.chiudi.isEnabled())
        d.reject()
        self.assertTrue(d.isVisible())
        via.set()
        self.assertTrue(self.gira(lambda: not d.in_corso))
        self.assertTrue(d.chiudi.isEnabled())

    def test_spazio_insufficiente(self):
        from vb.finestra_modelli import FinestraModelli
        with mock.patch.object(cat, "spazio_libero_gb", return_value=1.0):
            d = FinestraModelli(Impostazioni(modello_ollama=MODELLO_4B), PC_3090, "http://127.0.0.1:11434", [])
        self.addCleanup(d.deleteLater)
        self.assertFalse(d.pulsanti["qwen3:8b"].isEnabled())
        self.assertIn("1", d.disco.text())

    def test_indirizzo_esterno_non_apre(self):
        from vb.finestra_impostazioni import FinestraImpostazioni
        f = FinestraImpostazioni(Impostazioni(indirizzo_ollama="http://8.8.8.8:11434"))
        self.addCleanup(f.deleteLater)
        self.assertIsNone(f.apri_modelli_verificati(pc=PC_3090))


if __name__ == "__main__":
    unittest.main()
