"""Configurazione automatica (setup.exe): profilo del PC, scelta dei dispositivi, Ollama, procedura guidata."""
import json
import re
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE))

from vb.configurazione_iniziale import (  # noqa: E402
    MODELLO_4B,
    ProfiloPC, impostazioni_proposte, istruzioni_videochiamata, leggi_nvidia_smi, proponi_dispositivi,
    scarica_modello_ollama, scegli_motori, stato_ollama,
)
from vb.impostazioni import Impostazioni  # noqa: E402

INGRESSI_PC_PROVA = ["Microfono (Jabra Link 370)", "Microfono (Realtek(R) Audio)", "CABLE Output (VB-Audio Virtual Cable)",
                  "Hi-Fi Cable Output (VB-Audio Hi-Fi Cable)", "Cuffie con microfono (Jabra Evolve 75e Hands-Free)",
                  "Missaggio stereo (Realtek(R) Audio)"]
USCITE_PC_PROVA = ["Altoparlanti (Realtek(R) Audio)", "Altoparlanti (Jabra Link 370)", "CABLE Input (VB-Audio Virtual Cable)",
                "Hi-Fi Cable Input (VB-Audio Hi-Fi Cable)", "LG ULTRAGEAR (NVIDIA High Definition Audio)",
                "Cuffie (Jabra Evolve 75e Stereo)"]



def attendi_qt(condizione, secondi=5.0):
    import time
    from PySide6.QtWidgets import QApplication
    fine = time.monotonic() + secondi
    while time.monotonic() < fine:
        QApplication.processEvents()
        if condizione():
            return True
        time.sleep(0.01)
    return False


class TestProfiloPC(unittest.TestCase):
    def test_nvidia_smi(self):
        self.assertEqual(leggi_nvidia_smi("NVIDIA GeForce RTX 3090, 24576\n"), ("NVIDIA GeForce RTX 3090", 24.0))
        self.assertEqual(leggi_nvidia_smi("A, 4096\nB, 8192\n"), ("B", 8.0))
        self.assertEqual(leggi_nvidia_smi(""), ("", 0.0))
        self.assertEqual(leggi_nvidia_smi("errore strano"), ("", 0.0))

    def test_profili(self):
        casi = [(ProfiloPC("RTX 3090", 24, 32), ("large-v3-turbo", True, "qwen3:8b")),
                (ProfiloPC("RTX 3060", 8, 16), ("large-v3-turbo", True, MODELLO_4B)),
                (ProfiloPC("GTX 1650 Ti", 4, 16), ("small", True, MODELLO_4B)),
                (ProfiloPC("GTX 1650", 3.9, 16), ("small", True, MODELLO_4B)),
                (ProfiloPC("MX450", 2.9, 16), ("small", False, "qwen3:1.7b")),
                (ProfiloPC("", 0, 16), ("small", False, MODELLO_4B)),
                (ProfiloPC("", 0, 8), ("small", False, "qwen3:1.7b")),
                (ProfiloPC("GT 710", 2, 8), ("small", False, "qwen3:1.7b"))]
        for pc, atteso in casi:
            m = scegli_motori(pc)
            self.assertEqual((m.modello_whisper, m.whisper_su_gpu, m.modello_ollama), atteso, pc)
        self.assertIn("più lenta", scegli_motori(ProfiloPC("", 0, 16)).avviso)
        self.assertEqual(scegli_motori(ProfiloPC("RTX 3090", 24, 32)).avviso, "")


class TestDispositivi(unittest.TestCase):
    def test_hi_fi_cable_coi_nomi_di_windows_in_italiano(self):
        # Prova sul portatile della 1.12.0: il driver Hi-Fi Cable nuovo si chiama come Windows nella sua lingua.
        # Nomi letti sul portatile (Windows 11 in italiano, driver VB-Audio scaricati il 12 dicembre).
        ingressi = ["Microphone Array (Realtek(R) Audio)", "CABLE Output (VB-Audio Virtual Cable)",
                    "Hi-Fi Cable Output (VB-Audio Hi-Fi Cable)"]
        uscite = ["Altoparlanti (Realtek(R) Audio)", "Altoparlanti (VB-Audio Virtual Cable)",
                  "Altoparlanti (VB-Audio Hi-Fi Cable)"]
        p = proponi_dispositivi(ingressi, uscite)
        self.assertFalse(p.manca_primo_cavo)
        self.assertFalse(p.manca_secondo_cavo)
        self.assertEqual(p.altoparlante_call, "Altoparlanti (VB-Audio Hi-Fi Cable)")
        self.assertEqual(p.cattura_loro, "Hi-Fi Cable Output (VB-Audio Hi-Fi Cable)")
        self.assertEqual(p.microfono_virtuale, "Altoparlanti (VB-Audio Virtual Cable)")
        self.assertEqual(p.microfono_call, "CABLE Output (VB-Audio Virtual Cable)")
        self.assertEqual(p.microfono, "Microphone Array (Realtek(R) Audio)")
        self.assertEqual(p.cuffie, "Altoparlanti (Realtek(R) Audio)")
        istruzioni = " ".join(istruzioni_videochiamata(p, interprete=True)["Zoom"])
        self.assertIn("«Altoparlanti (VB-Audio Hi-Fi Cable)»", istruzioni)
        self.assertNotIn("Hi-Fi Cable Input", istruzioni)

    def test_pc_di_prova(self):
        p = proponi_dispositivi(INGRESSI_PC_PROVA, USCITE_PC_PROVA)
        self.assertEqual(p.microfono, "Microfono (Jabra Link 370)")
        self.assertEqual(p.cuffie, "Altoparlanti (Jabra Link 370)")
        self.assertEqual(p.microfono_virtuale, "CABLE Input (VB-Audio Virtual Cable)")
        self.assertEqual(p.microfono_call, "CABLE Output (VB-Audio Virtual Cable)")
        self.assertEqual(p.cattura_loro, "Hi-Fi Cable Output (VB-Audio Hi-Fi Cable)")
        self.assertEqual(p.altoparlante_call, "Hi-Fi Cable Input (VB-Audio Hi-Fi Cable)")
        self.assertFalse(p.manca_primo_cavo or p.manca_secondo_cavo)
        self.assertTrue(any("più cuffie" in a for a in p.avvisi))

    def test_portatile_senza_cavi_ne_cuffie(self):
        p = proponi_dispositivi(["Microfono (Realtek(R) Audio)"], ["Altoparlanti (Realtek(R) Audio)"])
        self.assertEqual(p.microfono, "Microfono (Realtek(R) Audio)")
        self.assertTrue(p.manca_primo_cavo and p.manca_secondo_cavo)
        self.assertEqual(p.cattura_loro, "")
        self.assertTrue(any("microfono da cuffia" in a for a in p.avvisi))

    def test_schermo_hdmi_non_e_una_cuffia(self):
        p = proponi_dispositivi(["Microfono (USB Headset)"],
                                ["DELL U2720Q (NVIDIA High Definition Audio)", "Cuffie (USB Headset)"])
        self.assertEqual(p.cuffie, "Cuffie (USB Headset)")

    def test_cable_a_b_e_voicemeeter(self):
        p = proponi_dispositivi(["CABLE-A Output (VB-Audio Cable A)", "CABLE-B Output (VB-Audio Cable B)", "Mic (Headset)"],
                                ["CABLE-A Input (VB-Audio Cable A)", "CABLE-B Input (VB-Audio Cable B)", "Cuffie (Headset)"])
        self.assertEqual(p.microfono_virtuale, "CABLE-A Input (VB-Audio Cable A)")
        self.assertEqual(p.cattura_loro, "CABLE-B Output (VB-Audio Cable B)")
        v = proponi_dispositivi(["Voicemeeter Out B1 (VB-Audio Voicemeeter VAIO)",
                                 "Voicemeeter Out B2 (VB-Audio Voicemeeter AUX VAIO)"],
                                ["Voicemeeter Input (VB-Audio Voicemeeter VAIO)",
                                 "Voicemeeter AUX Input (VB-Audio Voicemeeter AUX VAIO)"])
        self.assertEqual(v.microfono_virtuale, "Voicemeeter Input (VB-Audio Voicemeeter VAIO)")
        self.assertEqual(v.cattura_loro, "Voicemeeter Out B2 (VB-Audio Voicemeeter AUX VAIO)")

    def test_mai_un_cavo_come_cuffie_o_microfono(self):
        p = proponi_dispositivi(INGRESSI_PC_PROVA, USCITE_PC_PROVA)
        for nome in (p.microfono, p.cuffie):
            self.assertNotIn("cable", nome.lower())

    def test_vivavoce_bluetooth_sconsigliato(self):
        p = proponi_dispositivi(["Auricolare (WH-1000XM4 Hands-Free AG Audio)"], ["Cuffie (WH-1000XM4 Stereo)"])
        self.assertTrue(any("vivavoce" in a for a in p.avvisi))

    def test_scelte_salvate_vincono_se_esistono(self):
        imp = Impostazioni(microfono="Microfono (Realtek(R) Audio)", uscita_cuffie="Sparito (USB)")
        p = proponi_dispositivi(INGRESSI_PC_PROVA, USCITE_PC_PROVA, imp)
        self.assertEqual(p.microfono, "Microfono (Realtek(R) Audio)")
        self.assertEqual(p.cuffie, "Altoparlanti (Jabra Link 370)")

    def test_impostazioni_proposte_non_toccano_la_privacy(self):
        p = proponi_dispositivi(INGRESSI_PC_PROVA, USCITE_PC_PROVA)
        nuove = impostazioni_proposte(Impostazioni(), p, scegli_motori(ProfiloPC("", 0, 16)))
        self.assertEqual(nuove.microfono, "Microfono (Jabra Link 370)")
        self.assertEqual(nuove.uscita_cuffie, "Altoparlanti (Jabra Link 370)")
        self.assertEqual(nuove.cattura_loro, "Hi-Fi Cable Output (VB-Audio Hi-Fi Cable)")
        self.assertEqual((nuove.modello_whisper, nuove.whisper_su_gpu, nuove.modello_ollama), ("small", False, MODELLO_4B))
        self.assertTrue(nuove.solo_locale)
        self.assertEqual(nuove.motore_traduzione, "ollama")

    def test_istruzioni_zoom_teams(self):
        p = proponi_dispositivi(INGRESSI_PC_PROVA, USCITE_PC_PROVA)
        con = istruzioni_videochiamata(p, interprete=True)
        self.assertEqual(set(con), {"Zoom", "Teams", "Google Meet"})
        testo = " ".join(con["Zoom"])
        self.assertIn("CABLE Output (VB-Audio Virtual Cable)", testo)
        self.assertIn("Hi-Fi Cable Input (VB-Audio Hi-Fi Cable)", testo)
        senza = " ".join(istruzioni_videochiamata(p, interprete=False)["Teams"])
        self.assertIn("Altoparlanti (Jabra Link 370)", senza)
        self.assertNotIn("Hi-Fi", senza)


class _Ollama(BaseHTTPRequestHandler):
    modelli = ["qwen3:8b"]
    righe_pull = [{"status": "pulling manifest"}, {"status": "downloading", "total": 100, "completed": 50},
                  {"status": "success"}]

    def do_GET(self):
        self._json({"models": [{"name": m} for m in self.modelli]})

    def do_POST(self):
        corpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).richiesto = corpo
        self.send_response(200)
        self.end_headers()
        for r in self.righe_pull:
            self.wfile.write(json.dumps(r).encode() + b"\n")

    def _json(self, dati):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(dati).encode())

    def log_message(self, *a):
        pass


class TestOllama(unittest.TestCase):
    def servi(self, **attributi):
        gestore = type("G", (_Ollama,), attributi)
        s = HTTPServer(("127.0.0.1", 0), gestore)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        return f"http://127.0.0.1:{s.server_port}", gestore

    def test_stati(self):
        indirizzo, _ = self.servi()
        self.assertEqual(stato_ollama(indirizzo, "qwen3:8b")[0], "pronto")
        self.assertEqual(stato_ollama(indirizzo, "qwen3:4b")[0], "senza_modello")
        with mock.patch("vb.configurazione_iniziale.trova_ollama", return_value=""):
            self.assertEqual(stato_ollama("http://127.0.0.1:9", "qwen3:8b", timeout=0.5)[0], "assente")
        with mock.patch("vb.configurazione_iniziale.trova_ollama", return_value="C:/ollama.exe"):
            self.assertEqual(stato_ollama("http://127.0.0.1:9", "qwen3:8b", timeout=0.5)[0], "spento")

    def test_scaricamento_con_avanzamento(self):
        indirizzo, gestore = self.servi()
        visti = []
        scarica_modello_ollama(indirizzo, "prova:1b", lambda t, f: visti.append((t, f)))
        self.assertEqual(gestore.richiesto, {"model": "prova:1b"})
        self.assertIn(("downloading", 0.5), visti)

    def test_errore_o_fine_mancata(self):
        indirizzo, _ = self.servi(righe_pull=[{"error": "pull model manifest: file does not exist"}])
        with self.assertRaises(RuntimeError):
            scarica_modello_ollama(indirizzo, "inesistente")
        indirizzo, _ = self.servi(righe_pull=[{"status": "downloading"}])
        with self.assertRaises(RuntimeError):
            scarica_modello_ollama(indirizzo, "qwen3:4b")


class TestProceduraGuidata(unittest.TestCase):
    def setUp(self):
        from vb import qt_senza_schermo
        qt_senza_schermo.prepara()
        from PySide6.QtWidgets import QApplication
        self.app = QApplication.instance() or QApplication([])
        cartella = tempfile.TemporaryDirectory()
        self.addCleanup(cartella.cleanup)
        ambiente = mock.patch.dict(os.environ, {"APPDATA": cartella.name, "LOCALAPPDATA": cartella.name, "VB_SENZA_DISPOSITIVI": "1", "VB_SESSIONE_REMOTA": "0"})
        ambiente.start()
        self.addCleanup(ambiente.stop)

    def test_percorso_completo_salva_le_scelte(self):
        import configura_voicebridge as cv
        from vb import impostazioni as imp_mod

        with mock.patch.object(cv, "stato_ollama", return_value=("pronto", ["qwen3:8b"])), \
                mock.patch.object(cv.PaginaModelli, "_scarica"):
            g = cv.ConfigurazioneGuidata(pc=ProfiloPC("RTX 3090", 24, 32),
                                         dispositivi=lambda: (INGRESSI_PC_PROVA, USCITE_PC_PROVA))
            self.addCleanup(g.deleteLater)
            g.show()
            for _ in range(len(g.pagine) - 1):
                pagina = g.currentPage()
                if isinstance(pagina, cv.PaginaModelli):
                    pagina.fatto = True
                g.next()
                self.app.processEvents()
            self.assertIsInstance(g.currentPage(), cv.PaginaFine)
            self.assertIn("Jabra Link 370", g.currentPage().riepilogo.text())
            g.pagine[-1].avvia.setChecked(False)
            g.accept()
        salvate = imp_mod.carica()
        self.assertEqual(salvate.microfono, "Microfono (Jabra Link 370)")
        self.assertEqual(salvate.uscita_cuffie, "Altoparlanti (Jabra Link 370)")
        self.assertEqual(salvate.cattura_loro, "Hi-Fi Cable Output (VB-Audio Hi-Fi Cable)")
        self.assertTrue(salvate.modalita_interprete)
        self.assertTrue(salvate.solo_locale)
        self.assertEqual(salvate.modello_ollama, "qwen3:8b")

    def test_dopo_il_driver_un_solo_messaggio_coerente(self):
        """1.7.2 in Sandbox: «✓ installato» in basso e «✗ non installato» in alto insieme."""
        import configura_voicebridge as cv

        dispositivi = {"in": ["Microfono (Realtek(R) Audio)"], "out": ["Altoparlanti (Realtek(R) Audio)"]}
        g = cv.ConfigurazioneGuidata(pc=ProfiloPC("", 0, 16), dispositivi=lambda: (dispositivi["in"], dispositivi["out"]))
        self.addCleanup(g.deleteLater)
        cavi = g.pagine[1]
        cavi.initializePage()
        self.assertIn("✗", cavi.primo.text())
        with mock.patch.object(cv.QTimer, "singleShot"):
            # il cavo compare: ✓ in alto e «pronto» in basso
            cavi._in_verifica = "vbcable"
            dispositivi["in"] = dispositivi["in"] + ["CABLE Output (VB-Audio Virtual Cable)"]
            dispositivi["out"] = dispositivi["out"] + ["CABLE Input (VB-Audio Virtual Cable)"]
            cavi._driver_finito(True, "")
            self.assertIn("✓", cavi.primo.text())
            self.assertIn("pronto", cavi.esito.text())
            # il secondo cavo non compare mai: niente ✗, si chiede il riavvio
            cavi._in_verifica = "hificable"
            cavi._driver_finito(True, "")
            self.assertNotIn("pronto", cavi.esito.text())
            cavi._tentativi = 12
            cavi._verifica_cavo()
            self.assertIn("riavvio", cavi.esito.text())
            self.assertIn("⟳", cavi.secondo.text())
            self.assertNotIn("✗", cavi.secondo.text())

    def test_senza_microfono_lo_dice_e_niente_prova(self):
        import configura_voicebridge as cv

        g = cv.ConfigurazioneGuidata(pc=ProfiloPC("", 0, 16), dispositivi=lambda: ([], ["Audio remoto"]))
        self.addCleanup(g.deleteLater)
        audio = g.pagine[2]
        audio.initializePage()
        self.assertIn("Nessun microfono trovato", audio.avvisi.text())
        self.assertFalse(audio.prova.isEnabled())
        self.assertNotIn("Ho scelto", audio.stato.text())

    def test_hificable_chiede_il_riavvio_e_riprende(self):
        import configura_voicebridge as cv

        g = cv.ConfigurazioneGuidata(pc=ProfiloPC("", 0, 16), dispositivi=lambda: ([], []))
        self.addCleanup(g.deleteLater)
        cavi = g.pagine[1]
        cavi.initializePage()
        with mock.patch.object(cv.QTimer, "singleShot"), mock.patch.object(cv, "riprendi_dopo_riavvio") as riprendi:
            cavi._in_verifica = "hificable"
            cavi._driver_finito(True, "")
            cavi._tentativi = 4
            cavi._verifica_cavo()
        riprendi.assert_called_once()
        self.assertIn("riavviare", cavi.esito.text())
        self.assertFalse(cavi.pulsante_riavvia.isHidden())

    def test_riaprendo_la_configurazione_il_cavo_resta_in_attesa_del_riavvio(self):
        """1.7.6 in Sandbox: riaperta la configurazione, Hi-Fi Cable tornava «✗ non installato» con Installa
        attivo, e l'installatore di VB-Audio offriva «Remove»."""
        import configura_voicebridge as cv

        def nuova():
            g = cv.ConfigurazioneGuidata(pc=ProfiloPC("", 0, 16), dispositivi=lambda: ([], []))
            self.addCleanup(g.deleteLater)
            cavi = g.pagine[1]
            cavi.initializePage()
            return cavi

        cavi = nuova()
        with mock.patch.object(cv.QTimer, "singleShot"), mock.patch.object(cv, "riprendi_dopo_riavvio"):
            for componente in ("vbcable", "hificable"):
                cavi._in_verifica = componente
                cavi._driver_finito(True, "")
                cavi._tentativi = 12
                cavi._verifica_cavo()
        cavi = nuova()
        for riga, pulsante in ((cavi.primo, cavi.pulsante_primo), (cavi.secondo, cavi.pulsante_secondo)):
            self.assertIn("⟳", riga.text())
            self.assertTrue(pulsante.isHidden())
        self.assertFalse(cavi.pulsante_riavvia.isHidden())
        with mock.patch.object(cv, "installa_driver_vb") as installa:
            cavi._installa("hificable")
            installa.assert_not_called()

    def test_sessione_remota_o_sandbox_lo_dice_e_non_chiede_il_riavvio(self):
        """1.7.6 in Sandbox: i cavi installati non comparivano neanche dopo il riavvio (sessione remota)."""
        import configura_voicebridge as cv

        with mock.patch.dict(os.environ, {"VB_SESSIONE_REMOTA": "1"}):
            g = cv.ConfigurazioneGuidata(pc=ProfiloPC("", 0, 16), dispositivi=lambda: ([], ["Audio remoto"]))
            self.addCleanup(g.deleteLater)
            cavi = g.pagine[1]
            cavi.initializePage()
            self.assertFalse(cavi.avviso_remota.isHidden())
            self.assertIn("sessione remota", cavi.avviso_remota.text())
            self.assertFalse(cavi.pulsante_primo.isHidden())   # la prima installazione si può fare anche da qui
            with mock.patch.object(cv.QTimer, "singleShot"), mock.patch.object(cv, "riprendi_dopo_riavvio") as riprendi:
                cavi._in_verifica = "vbcable"
                cavi._driver_finito(True, "")
                cavi._tentativi = 12
                cavi._verifica_cavo()
            riprendi.assert_not_called()
            self.assertTrue(cavi.pulsante_riavvia.isHidden())
            self.assertIn("ℹ", cavi.primo.text())
            self.assertTrue(cavi.pulsante_primo.isHidden())
            self.assertIn("sessione remota", cavi.esito.text())

    def test_avvia_ollama_ricontrolla_finche_si_accende(self):
        """1.7.8 sul PC: un solo ricontrollo dopo 4 s, Ollama acceso più tardi, pagina ferma su «spento»."""
        import configura_voicebridge as cv

        g = cv.ConfigurazioneGuidata(pc=ProfiloPC("", 0, 16), dispositivi=lambda: ([], []))
        self.addCleanup(g.deleteLater)
        ollama = next(p for p in g.pagine if isinstance(p, cv.PaginaOllama))
        risposte = iter(["spento"] * 2 + ["spento"] * 6 + ["pronto"] * 5)
        attese = []
        with mock.patch.object(cv, "stato_ollama", side_effect=lambda *a, **k: (next(risposte), [])), \
                mock.patch.object(cv, "avvia_ollama"), \
                mock.patch.object(cv.QTimer, "singleShot", side_effect=lambda ms, f: attese.append(f)):
            ollama.initializePage()
            ollama._azione()
            self.assertFalse(ollama.azione.isEnabled())
            while attese:
                attese.pop(0)()
        self.assertIn("✓", ollama.stato.text())
        self.assertTrue(ollama.azione.isEnabled())

    def test_modello_manomesso_riscarica_resta_col_timer(self):
        """Banco 1.12.8: il timer rileggeva «pronto» da Ollama, rimetteva la spunta verde e nascondeva Riscarica."""
        import configura_voicebridge as cv

        g = cv.ConfigurazioneGuidata(pc=ProfiloPC("", 0, 16), dispositivi=lambda: ([], []))
        self.addCleanup(g.deleteLater)
        ollama = next(p for p in g.pagine if isinstance(p, cv.PaginaOllama))
        esiti = iter([False, True])   # prima manomesso, dopo il riscaricamento verificato

        def prova(modello):
            ollama._provato = modello
            ollama._manomesso = not next(esiti)
            ollama._fine_prova(not ollama._manomesso, "✗ manomesso" if ollama._manomesso else "✓ riuscita")

        with mock.patch.object(cv, "stato_ollama", return_value=("pronto", [])), \
                mock.patch.object(ollama, "_prova_traduzione", side_effect=prova), \
                mock.patch("vb.verifica_ollama.elimina"):
            ollama.initializePage()
            for _ in range(3):
                ollama.aggiorna_da_solo()   # il timer della pagina
                self.assertEqual(ollama._stato, "manomesso")
                self.assertFalse(ollama.azione.isHidden())
                self.assertIn("Riscarica", ollama.azione.text())
                self.assertNotIn("✓", ollama.stato.text())
                self.assertFalse(ollama.isComplete(), "Avanti fermo col modello manomesso")
            ollama.aggiorna()   # anche un aggiornamento completo non lo sblocca
            self.assertFalse(ollama.isComplete())
            with mock.patch.object(ollama.lavoro, "avvia", side_effect=lambda f: ollama._fine(True, "")):
                ollama._azione()
            self.assertEqual(ollama._stato, "pronto")
            self.assertIn("✓", ollama.stato.text())
            self.assertTrue(ollama.azione.isHidden())
            self.assertTrue(ollama.isComplete())

    def test_avvia_ollama_se_non_si_accende_lo_dice(self):
        import configura_voicebridge as cv

        g = cv.ConfigurazioneGuidata(pc=ProfiloPC("", 0, 16), dispositivi=lambda: ([], []))
        self.addCleanup(g.deleteLater)
        ollama = next(p for p in g.pagine if isinstance(p, cv.PaginaOllama))
        orologio = [0.0]
        attese = []

        def aspetta(ms, f):
            orologio[0] += ms / 1000
            attese.append(f)

        with mock.patch.object(cv, "stato_ollama", return_value=("spento", [])), \
                mock.patch.object(cv, "avvia_ollama"), mock.patch("time.monotonic", side_effect=lambda: orologio[0]), \
                mock.patch.object(cv.QTimer, "singleShot", side_effect=aspetta):
            ollama.initializePage()
            ollama._azione()
            while attese:
                attese.pop(0)()
        self.assertLessEqual(orologio[0], cv.ATTESA_OLLAMA_S + 2)
        self.assertIn("non si è acceso", ollama.dettaglio.text())
        self.assertTrue(ollama.azione.isEnabled())

    def test_le_pagine_si_aggiornano_da_sole(self):
        """Prova della 1.7.8: «dovrebbe essere un refresh in real time, non fare avanti e indietro»."""
        import configura_voicebridge as cv

        dispositivi = {"in": [], "out": ["Altoparlanti (Realtek(R) Audio)"]}
        g = cv.ConfigurazioneGuidata(pc=ProfiloPC("", 0, 16), dispositivi=lambda: (dispositivi["in"], dispositivi["out"]))
        self.addCleanup(g.deleteLater)
        self.assertTrue(g._orologio.isActive())
        audio = g.pagine[2]
        audio.initializePage()
        self.assertIn("Nessun microfono", audio.avvisi.text())
        dispositivi["in"] = ["Microfono (Jabra Link 370)"]
        audio.aggiorna_da_solo()
        self.assertEqual(audio.microfono.currentText(), "Microfono (Jabra Link 370)")
        self.assertNotIn("Nessun microfono", audio.avvisi.text())
        cavi = g.pagine[1]
        cavi.initializePage()
        self.assertIn("✗", cavi.primo.text())
        dispositivi["in"] = dispositivi["in"] + ["CABLE Output (VB-Audio Virtual Cable)"]
        dispositivi["out"] = dispositivi["out"] + ["CABLE Input (VB-Audio Virtual Cable)"]
        cavi.aggiorna_da_solo()
        self.assertIn("✓", cavi.primo.text())
        ollama = g.pagine[3]
        # Ollama spento: la pagina lo accende da sola, una volta (prova sul portatile della 1.12.0)
        with mock.patch.object(cv, "stato_ollama", return_value=("spento", [])), \
                mock.patch.object(cv, "avvia_ollama") as avvia, mock.patch.object(cv.QTimer, "singleShot"):
            ollama.initializePage()
            ollama.initializePage()
        avvia.assert_called_once()
        self.assertIn("spento", ollama.stato.text())
        with mock.patch.object(cv, "stato_ollama", return_value=("pronto", [])):
            ollama._aspetta_ollama()
        self.assertIn("✓", ollama.stato.text())
        self.assertIn("qwen3", ollama.stato.text())

    def test_scheda_nvidia_senza_cuda_le_installa_da_sola(self):
        """1.7.8 sulla RTX 3090: il setup (PowerShell a 32 bit) non vedeva la scheda e non installava CUDA."""
        import configura_voicebridge as cv

        g = cv.ConfigurazioneGuidata(pc=ProfiloPC("NVIDIA GeForce RTX 3090", 24, 32), dispositivi=lambda: ([], []))
        self.addCleanup(g.deleteLater)
        pc = g.pagine[0]
        # Si contano gli avvii di QUESTA pagina: il patch di installa_librerie_cuda è globale e il timer di una
        # procedura guidata di un test precedente (non ancora distrutta) poteva contare anche lui.
        avvii = mock.Mock(wraps=pc.lavoro.avvia)
        with mock.patch.object(cv, "librerie_cuda_presenti", return_value=False), \
                mock.patch.object(cv, "installa_librerie_cuda", return_value="ok"), \
                mock.patch.object(pc.lavoro, "avvia", avvii), \
                mock.patch.object(cv.QTimer, "singleShot", side_effect=lambda ms, f: f()):
            pc.initializePage()
            self.assertTrue(attendi_qt(lambda: "✓ Librerie CUDA" in pc.cuda.text()))
            pc.initializePage()   # tornando sulla pagina non si reinstalla
            pc._installa_cuda()   # nemmeno se un timer rimasto in coda scatta dopo
        avvii.assert_called_once()
        self.assertTrue(pc.isComplete())
        self.assertIn("large-v3-turbo", pc.scelta.text())

    def test_cuda_errore_di_pip_mai_a_video_e_firewall_riconosciuto(self):
        """1.7.9 sul PC: a video «ERROR: No matching distribution found…»; la causa era la regola del firewall."""
        import subprocess as sp

        import configura_voicebridge as cv
        from vb.certificati import FIREWALL, spiega_errore

        pip_bloccato = sp.CompletedProcess([], 1, "", "WARNING: Retrying ... [WinError 10051] Tentativo di eseguire "
                                           "un'operazione su una rete non raggiungibile\nERROR: No matching distribution "
                                           "found for nvidia-cublas-cu12==12.9.2.10")
        pip_rotto = sp.CompletedProcess([], 1, "", "ERROR: No matching distribution found for nvidia-cublas-cu12")
        # firewall: si prova a togliere la regola (UAC); se l'utente dice no, messaggio chiaro, niente altri giri
        with mock.patch.object(cv.subprocess, "run", return_value=pip_bloccato) as run, \
                mock.patch.object(cv, "togli_regola_firewall", return_value=False) as togli:
            with self.assertRaises(RuntimeError) as e:
                cv.installa_librerie_cuda(lambda *a: None)
        self.assertEqual(str(e.exception), FIREWALL)
        self.assertEqual(run.call_count, 1)
        togli.assert_called_once()
        # regola tolta: si riprova e va
        risposte = iter([pip_bloccato, sp.CompletedProcess([], 0, "Successfully installed", "")])
        with mock.patch.object(cv.subprocess, "run", side_effect=lambda *a, **k: next(risposte)), \
                mock.patch.object(cv, "togli_regola_firewall", return_value=True):
            self.assertIn("installate", cv.installa_librerie_cuda(lambda *a: None))
        with mock.patch.object(cv.subprocess, "run", return_value=pip_rotto) as run:
            with self.assertRaises(RuntimeError) as e:
                cv.installa_librerie_cuda(lambda *a: None)
        self.assertNotIn("No matching", str(e.exception))
        self.assertEqual(run.call_count, 2)
        self.assertEqual(spiega_errore(OSError("[WinError 10051] rete non raggiungibile")), FIREWALL)
        registro = Path(os.environ["LOCALAPPDATA"]) / "CallBridge" / "installazione.log"
        self.assertIn("No matching distribution", registro.read_text(encoding="utf-8"))

    def test_messaggio_cuda_con_il_punto(self):
        import configura_voicebridge as cv

        g = cv.ConfigurazioneGuidata(pc=ProfiloPC("", 0, 16), dispositivi=lambda: ([], []))
        self.addCleanup(g.deleteLater)
        g.pagine[0]._cuda_finito(False, "non riuscito")
        self.assertIn("non riuscito. Senza", g.pagine[0].cuda.text())

    def test_interprete_spento_spiegato(self):
        """1.7.2 in Sandbox: «una checkbox che non si clicca» senza sapere cosa fare."""
        import configura_voicebridge as cv

        g = cv.ConfigurazioneGuidata(pc=ProfiloPC("", 0, 16), dispositivi=lambda: (["Microfono (Realtek(R) Audio)"],
                                                                                 ["Altoparlanti (Realtek(R) Audio)"]))
        self.addCleanup(g.deleteLater)
        video = g.pagine[5]
        video.initializePage()
        self.assertFalse(video.interprete.isEnabled())
        self.assertIn("Hi-Fi Cable", video.perche_spenta.text())
        self.assertFalse(video.vai_ai_cavi.isHidden())
        self.assertIn("non si vede ancora", video.avviso.text())
        zoom = cv.istruzioni_videochiamata(g.proposta, False)["Zoom"]
        self.assertTrue(any("solo dopo aver installato VB-Cable" in r for r in zoom))

    def test_riepilogo_dice_cosa_manca(self):
        """1.7.2 in Sandbox: «Fatto» e «Microfono: predefinito» senza microfono e senza Whisper scaricato."""
        import configura_voicebridge as cv

        g = cv.ConfigurazioneGuidata(pc=ProfiloPC("", 0, 16), dispositivi=lambda: ([], ["Audio remoto"]))
        self.addCleanup(g.deleteLater)
        g.pagine[2].initializePage()
        fine = g.pagine[-1]
        fine.initializePage()
        self.assertIn("nessuno trovato", fine.riepilogo.text())
        self.assertIn("manca", fine.titolo_passo.text())
        for atteso in ("VB-Cable", "microfono", "Whisper"):
            self.assertIn(atteso, fine.mancanze.text())

    def test_titoli_leggibili(self):
        import configura_voicebridge as cv

        g = cv.ConfigurazioneGuidata(pc=ProfiloPC("", 0, 16), dispositivi=lambda: ([], []))
        self.addCleanup(g.deleteLater)
        self.assertEqual(g.wizardStyle(), cv.QWizard.WizardStyle.ClassicStyle)
        for pagina in g.pagine:
            self.assertEqual(pagina.title(), "", "niente intestazione Aero bianca")
            self.assertTrue(pagina.findChild(cv.QLabel, "titoloPasso").text())

    def test_senza_secondo_cavo_niente_interprete(self):
        import configura_voicebridge as cv

        g = cv.ConfigurazioneGuidata(pc=ProfiloPC("", 0, 16),
                                     dispositivi=lambda: (["Microfono (Realtek(R) Audio)"],
                                                          ["Altoparlanti (Realtek(R) Audio)"]))
        self.addCleanup(g.deleteLater)
        video = g.pagine[5]
        video.initializePage()
        self.assertFalse(video.interprete.isEnabled())
        video.validatePage()
        self.assertFalse(g.impostazioni_finali().modalita_interprete)


if __name__ == "__main__":
    unittest.main()


class TestMessaggiChiari(unittest.TestCase):
    def test_scaricamento_ollama_in_italiano(self):
        from vb.configurazione_iniziale import testo_scaricamento
        self.assertEqual(testo_scaricamento("pulling 3d0b790534fe", 700_000_000, 1_400_000_000),
                         "Scarico il modello: 0,7 di 1,4 GB")
        self.assertNotIn("3d0b", testo_scaricamento("pulling 3d0b790534fe"))
        self.assertIn("SHA-256", testo_scaricamento("verifying sha256 digest"))
        self.assertEqual(testo_scaricamento("success"), "Modello scaricato.")

    def test_errore_certificato_spiegato(self):
        import urllib.error
        from vb.certificati import spiega_errore
        e = urllib.error.URLError("[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: unable to get "
                                  "local issuer certificate (_ssl.c:1010)")
        testo = spiega_errore(e)
        self.assertNotIn("_ssl.c", testo)
        self.assertNotIn("connessione", testo)
        self.assertIn("certificato", testo)
        self.assertIn("internet", spiega_errore(OSError("[Errno 11001] getaddrinfo failed")))

    def test_niente_microfono_e_mai_nomi_di_eccezioni(self):
        """1.7.3 in Sandbox: «Avvio non riuscito: RuntimeError: Error 0x80070490»."""
        from vb.cattura_audio_windows import MicrofonoAssente
        from vb.certificati import spiega_errore
        for e in (MicrofonoAssente("Error 0x80070490"), RuntimeError("Error 0x80070490")):
            testo = spiega_errore(e)
            self.assertIn("Nessun microfono", testo)
            self.assertNotIn("0x", testo)
            self.assertNotIn("Error", testo)
        self.assertEqual(spiega_errore(RuntimeError("Microfono virtuale non trovato: installa VB-Cable")),
                         "Microfono virtuale non trovato: installa VB-Cable")
        self.assertNotIn("0x", spiega_errore(OSError("[WinError -2147023728] 0x80070491 boh")))
        self.assertNotIn("ValueError", spiega_errore(ValueError("qualcosa")))

    def test_certificati_di_windows_all_avvio(self):
        """1.7.2 in Sandbox: CERTIFICATE_VERIFY_FAILED al passo 5 su un Windows appena installato."""
        for file in ("voice_bridge.py", "configura_voicebridge.py", "collaudo/collaudo_voicebridge.py"):
            testo = (RADICE / file).read_text(encoding="utf-8")
            main = testo[testo.index("def main() -> int:"):]
            self.assertIn("usa_certificati_di_sistema()", main[:400], file)
        self.assertIn("truststore==", (RADICE / "installatore" / "requirements.lock").read_text(encoding="utf-8"))
        from vb import certificati
        with mock.patch.dict(sys.modules, {"truststore": mock.MagicMock()}) as moduli:
            certificati._FATTO = False
            self.assertTrue(certificati.usa_certificati_di_sistema())
            moduli["truststore"].inject_into_ssl.assert_called_once()
        certificati._FATTO = False
        testo = (RADICE / "vb" / "certificati.py").read_text(encoding="utf-8")
        self.assertNotIn("CERT_NONE", testo)
        self.assertNotIn("check_hostname = False", testo)

    def test_ollama_avviato_senza_finestra(self):
        from vb import configurazione_iniziale as ci
        with mock.patch.object(ci, "trova_ollama", return_value=r"C:\\x\\ollama.exe"), \
                mock.patch.object(ci.subprocess, "Popen") as popen:
            ci.avvia_ollama()
        self.assertEqual(popen.call_args[0][0][1:], ["serve"])
        self.assertIn("startupinfo", popen.call_args[1])
        sorgente = (RADICE / "vb" / "configurazione_iniziale.py").read_text(encoding="utf-8")
        # 1.11.0 sul PC: con DETACHED_PROCESS il runner di Ollama apriva una finestra di Windows Terminal
        self.assertNotIn('getattr(subprocess, "DETACHED_PROCESS"', sorgente)
        self.assertIn('getattr(subprocess, "CREATE_NO_WINDOW"', sorgente)
        testo = (RADICE / "installatore" / "installa_dipendenze.ps1").read_text(encoding="utf-8")
        self.assertIn('Get-Process -Name "ollama app"', testo)


class TestFileDelSetup(unittest.TestCase):
    """Lo script NSIS e il pacchetto: file citati presenti, verifiche non saltate, niente di personale dentro."""
    CARTELLA = RADICE / "installatore"

    def test_firewall_dopo_la_configurazione_e_anche_su_pythonw(self):
        """1.7.9 sul PC: la regola (creata prima della configurazione, solo su python.exe) bloccava pip e non l'app."""
        nsi = (self.CARTELLA / "VoiceBridge.nsi").read_text(encoding="utf-8")
        self.assertLess(nsi.index("configura_voicebridge.py\"'"), nsi.index("-Modalita Locale"))
        # 1.7.10 sul PC: il controllo nel .nsi non partiva. Ora è il primo passo di installa_dipendenze.ps1.
        dipendenze = (self.CARTELLA / "installa_dipendenze.ps1").read_text(encoding="utf-8-sig")
        self.assertLess(dipendenze.index("Togli-Regola-Firewall $Cartella"), dipendenze.index("# ---- 1. Python"))
        comune = (self.CARTELLA / "comune.ps1").read_text(encoding="utf-8-sig")
        for pezzo in ("function Togli-Regola-Firewall", "-Verb RunAs", "-EncodedCommand",
                      "non concesso", "Regola del firewall tolta", "nessuna regola"):
            self.assertIn(pezzo, comune)
        regola = (self.CARTELLA / "regola_firewall.ps1").read_text(encoding="utf-8-sig")
        self.assertIn('"pythonw.exe"', regola)
        self.assertIn('"$PowerShell"', nsi)
        self.assertNotIn("'powershell.exe", nsi)

    def test_da_amministratore_niente_file_della_cartella_utente(self):
        """Revisione di sicurezza M2: da amministratore giravano script e python.exe di una cartella che ogni
        programma dell'utente può modificare. Ora solo comandi fissi (-EncodedCommand) e una cartella protetta."""
        nsi = (self.CARTELLA / "VoiceBridge.nsi").read_text(encoding="utf-8")
        self.assertNotIn('"runas"', nsi)
        regola = (self.CARTELLA / "regola_firewall.ps1").read_text(encoding="utf-8-sig")
        comune = (self.CARTELLA / "comune.ps1").read_text(encoding="utf-8-sig")
        for testo in (regola, comune):
            for riga in testo.splitlines():
                if "-Verb RunAs" in riga or "-ArgumentList" in riga:
                    self.assertNotIn("-File", riga)
        self.assertNotIn("sys._base_executable", regola)
        import configura_voicebridge as cv
        sorgente = (RADICE / "configura_voicebridge.py").read_text(encoding="utf-8")
        blocco = sorgente[sorgente.index("def togli_regola_firewall"):sorgente.index("def installa_librerie_cuda")]
        self.assertNotIn("'-File'", blocco)
        import base64
        self.assertIn("Remove-NetFirewallRule",
                      base64.b64decode(cv.comando_codificato(cv.COMANDO_TOGLI_REGOLE)).decode("utf-16-le"))
        driver = (self.CARTELLA / "installa_driver.ps1").read_text(encoding="utf-8-sig")
        self.assertNotIn("$env:TEMP", driver)
        self.assertIn("/inheritance:r", driver)
        self.assertIn("S-1-5-32-544", driver)

    def test_i_file_citati_esistono(self):
        nsi = (self.CARTELLA / "VoiceBridge.nsi").read_text(encoding="utf-8")
        for citato in ("installatore\\installa_dipendenze.ps1", "configura_voicebridge.py", "voice_bridge.py",
                       "installatore\\regola_firewall.ps1", "collaudo\\collaudo_voicebridge.py"):
            self.assertIn(citato, nsi)
            self.assertTrue((RADICE / citato.replace("\\", "/")).is_file(), citato)
        self.assertIn("RequestExecutionLevel user", nsi)
        self.assertIn('${FileExists} "$INSTDIR\\voice_bridge.py"', nsi, "la disinstallazione cancella solo la sua cartella")

    def test_pacchetto_pulito_e_completo(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("crea_pacchetto", self.CARTELLA / "crea_pacchetto.py")
        cp = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cp)
        with tempfile.TemporaryDirectory() as t:
            righe = cp.crea(Path(t) / "p")
            nomi = {r[0] for r in righe}
            for necessario in ("voice_bridge.py", "configura_voicebridge.py", "vb/pipeline_traduzione_live.py",
                               "installatore/installa_dipendenze.ps1", "installatore/requirements.lock", "LEGGIMI-PRIVACY.txt"):
                self.assertIn(necessario, nomi)
            self.assertIn("dati/voicebridge.ico", nomi)
            for mai in ("MODIFICHE.md", "collaudo/COLLAUDO.md"):
                self.assertNotIn(mai, nomi)
            self.assertFalse(any(n.startswith(("tests/", "anteprima/", "installatore/VoiceBridge")) for n in nomi))
            self.assertTrue((Path(t) / "p" / "installatore" / "comune.ps1").read_bytes().startswith(b"\xef\xbb\xbf"))

    def test_il_controllo_trova_cio_che_non_deve_esserci(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("crea_pacchetto", self.CARTELLA / "crea_pacchetto.py")
        cp = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cp)
        piantati = {"chiave.py": 'K = "sk-ant-api03-abcdefghijklmnop"',
                    "eleven.py": 'K = "sk_0123456789abcdef0123456789"',
                    "percorso.txt": r"C:\Users\Mario\Desktop\log.txt",
                    "mail.txt": "scrivi a mario.rossi@azienda.it",
                    "fornitore.csv": "Aggiorna la policy di Fornitorezeta",
                    "impostazioni.json": "{}", "campione.wav": "RIFF", "trascrizioni_2026.txt": "ciao"}
        with tempfile.TemporaryDirectory() as t:
            for nome, testo in piantati.items():
                (Path(t) / nome).write_text(testo, encoding="utf-8")
            # Le parole vere sono nell'elenco come impronte; qui se ne aggiunge una di prova allo stesso modo.
            import hashlib
            bloccate = {**cp.PAROLE_BLOCCATE,
                        hashlib.sha256(b"fornitorezeta").hexdigest(): "riferimento a un fornitore specifico"}
            problemi = " ".join(cp.controlla_cartella(Path(t), bloccate))
        for nome in piantati:
            self.assertIn(nome, problemi)
        self.assertIn("Fornitorezeta", problemi)
        self.assertGreaterEqual(len(cp.PAROLE_BLOCCATE), 7)

    def test_ogni_eseguibile_scaricato_e_verificato_prima_di_partire(self):
        for nome in ("installa_dipendenze.ps1", "installa_driver.ps1"):
            testo = (self.CARTELLA / nome).read_text(encoding="utf-8")
            self.assertIn('. (Join-Path $PSScriptRoot "comune.ps1")', testo)
            for avvio in re.finditer(r"Avvia-E-Aspetta \$", testo):
                self.assertIn("Verifica-Firma", testo[:avvio.start()], nome)
        comune = (self.CARTELLA / "comune.ps1").read_text(encoding="utf-8")
        self.assertIn('Status -ne "Valid"', comune)
        self.assertIn('StartsWith("https://")', comune)

    def test_niente_moduli_che_su_alcuni_windows_non_si_caricano(self):
        """Prima prova in Windows Sandbox: Expand-Archive (modulo Microsoft.PowerShell.Archive) non si caricava."""
        for nome in ("comune.ps1", "installa_dipendenze.ps1", "installa_driver.ps1"):
            codice = "\n".join(r for r in (self.CARTELLA / nome).read_text(encoding="utf-8").splitlines()
                               if not r.lstrip().startswith("#"))
            for comando in ("Expand-Archive", "Get-FileHash", "Compress-Archive"):
                self.assertNotIn(comando, codice, nome)
        for nome in ("installa_dipendenze.ps1", "installa_driver.ps1"):
            self.assertIn("Controlla-Prerequisiti", (self.CARTELLA / nome).read_text(encoding="utf-8"))

    def test_driver_senza_browser_e_firme_whql(self):
        """Terza prova in Sandbox: il .cat WHQL (Microsoft) veniva rifiutato e si apriva il sito di VB-Audio."""
        testo = (self.CARTELLA / "installa_driver.ps1").read_text(encoding="utf-8")
        self.assertNotIn('Start-Process "https://', testo)
        self.assertIn("Microsoft Windows Hardware Compatibility Publisher", testo)
        self.assertIn("VBCABLE_Driver_Pack46.zip", testo)
        self.assertNotIn("A_B", testo)
        self.assertIn('$Base = "https://download.vb-audio.com/Download_CABLE/"', testo)
        guida = (RADICE / "configura_voicebridge.py").read_text(encoding="utf-8")
        self.assertIn("www.vb-cable.com", guida)
        self.assertIn("self.lavoro.avvia(lambda avanza: installa_driver_vb", guida)
        self.assertNotIn("QDesktopServices.openUrl(QUrl(PAGINA_DRIVER_VB))\n        return", guida)

    def test_icona_ovunque(self):
        ico = RADICE / "dati" / "voicebridge.ico"
        self.assertEqual(ico.read_bytes()[:4], b"\x00\x00\x01\x00")
        nsi = (self.CARTELLA / "VoiceBridge.nsi").read_text(encoding="utf-8")
        for atteso in ("MUI_ICON", "MUI_UNICON", "DisplayIcon"):
            self.assertIn(atteso, nsi)
        collegamenti = [r for r in nsi.splitlines() if "CreateShortcut" in r and "voice_bridge.py" in r]
        self.assertTrue(collegamenti and all("voicebridge.ico" in r for r in collegamenti))
        self.assertFalse([r for r in nsi.splitlines() if "ExecWait" in r and "voicebridge.ico" in r])
        self.assertIn("applica_icona(app)", (RADICE / "configura_voicebridge.py").read_text(encoding="utf-8"))

    def test_mai_start_process_wait(self):
        """Seconda prova in Sandbox: -Wait aspettava anche l'app Ollama rimasta aperta, setup fermo al 90%."""
        for file in list(self.CARTELLA.glob("*.ps1")) + [RADICE / "configura_voicebridge.py"]:
            codice = "\n".join(r for r in file.read_text(encoding="utf-8").splitlines() if not r.lstrip().startswith("#"))
            self.assertNotRegex(codice, r"Start-Process[^\n]*-Wait\b", file.name)
        comune = (self.CARTELLA / "comune.ps1").read_text(encoding="utf-8")
        self.assertIn("WaitForExit($Minuti", comune)

    def test_nessuna_finestra_di_comandi_durante_il_setup(self):
        nsi = (self.CARTELLA / "VoiceBridge.nsi").read_text(encoding="utf-8")
        self.assertIn("nsExec::ExecToLog", nsi)
        self.assertIn("ShowInstDetails show", nsi)
        visibili = [r for r in nsi.splitlines() if "ExecWait" in r and "powershell" in r.lower()]
        self.assertTrue(all("-Finestra" in r for r in visibili), "PowerShell visibile solo con /FINESTRA")
        testo = (self.CARTELLA / "installa_dipendenze.ps1").read_text(encoding="utf-8")
        self.assertIn('if ($Finestra) { Read-Host', testo, "nascosto non deve mai aspettare Invio")
        self.assertNotIn("Start-Process powershell -Verb RunAs", nsi)

    def test_librerie_solo_con_impronte(self):
        testo = (self.CARTELLA / "installa_dipendenze.ps1").read_text(encoding="utf-8")
        installazioni = [r for r in testo.splitlines() if "-m pip install" in r]
        self.assertEqual(len(installazioni), 2)
        for riga in installazioni:
            self.assertIn("--require-hashes", riga)
        self.assertIn("Python Software Foundation", testo)
