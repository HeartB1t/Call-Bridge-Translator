import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vb.glossario_termini_soc import Glossario  # noqa: E402
from vb.mascheramento_dati_sensibili import MascheratoreDati  # noqa: E402
from vb.verifica_cifre_date import confronta  # noqa: E402


class TestMascheramento(unittest.TestCase):
    def setUp(self):
        self.m = MascheratoreDati(termini_riservati=["ProgettoAquila"], da_non_mascherare=["Splunk"])

    def _maschera(self, testo):
        esito = self.m.maschera(testo)
        return esito.testo, esito.mappa

    def test_ip_host_utente_email(self):
        t, mappa = self._maschera("Riavvia SRV-DC01 su 10.20.1.5 per l'utente mrossi, scrivi a soc@banca.example")
        for segreto in ("SRV-DC01", "10.20.1.5", "mrossi", "soc@banca.example"):
            self.assertNotIn(segreto, t)
        self.assertEqual(set(mappa.values()), {"SRV-DC01", "10.20.1.5", "mrossi", "soc@banca.example"})

    def test_dominio_utente_percorso_hash_mac(self):
        h = "d41d8cd98f00b204e9800998ecf8427e"
        t, _ = self._maschera(rf"Login di CORP\fbianchi da C:\Users\fb\temp, hash {h}, MAC 00:1A:2B:3C:4D:5E")
        for segreto in (r"CORP\fbianchi", r"C:\Users\fb\temp", h, "00:1A:2B:3C:4D:5E"):
            self.assertNotIn(segreto, t)

    def test_fqdn_e_cidr(self):
        t, _ = self._maschera("Blocca 192.168.10.0/24 verso web01.intra.local")
        self.assertNotIn("192.168.10.0/24", t)
        self.assertNotIn("web01.intra.local", t)

    def test_cve_e_consentiti_restano(self):
        t, mappa = self._maschera("CVE-2024-3400 rilevata da Splunk")
        self.assertIn("CVE-2024-3400", t)
        self.assertIn("Splunk", t)
        self.assertEqual(mappa, {})

    def test_riservati(self):
        t, _ = self._maschera("Il progettoaquila è in ritardo")
        self.assertNotIn("progettoaquila", t.lower())

    def test_stesso_valore_stesso_segnaposto(self):
        t, mappa = self._maschera("10.0.0.1 e poi ancora 10.0.0.1")
        self.assertEqual(len(mappa), 1)
        self.assertEqual(t.count("[IP1]"), 2)

    def test_ripristino_tollerante(self):
        _, mappa = self._maschera("Isola SRV-DC01 e 10.0.0.9")
        tradotto = "Isolate [host 1] and [ip1] now"
        rimesso, persi = MascheratoreDati.ripristina(tradotto, mappa)
        self.assertEqual(rimesso, "Isolate SRV-DC01 and 10.0.0.9 now")
        self.assertEqual(persi, [])

    def test_segnaposto_perso_segnalato(self):
        _, mappa = self._maschera("Isola SRV-DC01 e 10.0.0.9")
        _, persi = MascheratoreDati.ripristina("Isolate the server now", mappa)
        self.assertEqual(sorted(persi), ["[HOST1]", "[IP1]"])

    def test_testo_normale_intatto(self):
        frase = "Possiamo spostare la riunione a mercoledì mattina?"
        t, mappa = self._maschera(frase)
        self.assertEqual(t, frase)
        self.assertEqual(mappa, {})


class TestGlossario(unittest.TestCase):
    TESTO = "# commento\nSplunk\nIntune = intiun, in tune\nQRadar = cu radar\n!ProgettoAquila\n"

    def test_parsing(self):
        g = Glossario.da_testo(self.TESTO)
        self.assertEqual(g.termini, ["Splunk", "Intune", "QRadar"])
        self.assertEqual(g.riservati, ["ProgettoAquila"])

    def test_correzione(self):
        g = Glossario.da_testo(self.TESTO)
        testo, n = g.correggi("apri la console intiun e controlla cu radar")
        self.assertEqual(testo, "apri la console Intune e controlla QRadar")
        self.assertEqual(n, 2)

    def test_non_tocca_parole_simili(self):
        g = Glossario.da_testo(self.TESTO)
        testo, n = g.correggi("l'epoca dei log")
        self.assertEqual((testo, n), ("l'epoca dei log", 0))

    def test_prompt_whisper(self):
        g = Glossario.da_testo(self.TESTO)
        self.assertIn("Intune", g.prompt_whisper())
        self.assertNotIn("ProgettoAquila", g.prompt_whisper())

    def test_file_predefinito(self):
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        g = Glossario.da_file(os.path.join(base, "data", "glossario_soc.txt"))
        self.assertIn("EDR", g.termini)
        self.assertGreater(len(g.varianti), 5)


class TestCifreDate(unittest.TestCase):
    def ok(self, it, en):
        return confronta(it, "it", en, "en")

    def test_coincidono(self):
        casi = [
            ("Ti mando il report entro le 12.", "I'll send you the report by 12."),
            ("Il budget è di 1.500 euro.", "The budget is 1,500 euros."),
            ("Ci vediamo mercoledì alle 15:30.", "See you on Wednesday at 3:30 PM."),
            ("Sono tre server, il 20% del totale.", "That's three servers, 20% of the total."),
            ("Scadenza il 5 marzo.", "Deadline on March 5."),
            ("Il valore è 2,5.", "The value is 2.5."),
            ("Riunione alle 15.", "Meeting at 3 PM."),
            ("A mezzogiorno.", "At noon."),
        ]
        for it, en in casi:
            with self.subTest(it=it):
                esito = self.ok(it, en)
                self.assertTrue(esito.ok, esito.dettaglio)

    def test_errori_rilevati(self):
        casi = [
            ("Entro le 15.", "By 5 PM."),
            ("Il budget è di 1.500 euro.", "The budget is 15,000 euros."),
            ("Ci vediamo mercoledì.", "See you on Thursday."),
            ("Sono tre server.", "That's four servers."),
            ("Scadenza il 5 marzo.", "Deadline on May 5."),
        ]
        for it, en in casi:
            with self.subTest(it=it):
                self.assertFalse(self.ok(it, en).ok)

    def test_dettaglio_leggibile(self):
        esito = self.ok("Entro le 15.", "By 5 PM.")
        self.assertIn("15:00", esito.dettaglio)
        self.assertIn("17:00", esito.dettaglio)

    def test_frase_singola_contro_originale(self):
        orig = "Controlla 3 host e chiudi il ticket entro le 18."
        self.assertTrue(confronta(orig, "it", "Check 3 hosts.", "en", solo_aggiunti=True).ok)
        self.assertFalse(confronta(orig, "it", "Check 30 hosts.", "en", solo_aggiunti=True).ok)

    def test_ordinali_inglesi(self):
        self.assertTrue(self.ok("La patch esce il 3 marzo.", "The patch ships on March 3rd.").ok)
        self.assertFalse(self.ok("La patch esce il 3 marzo.", "The patch ships on March 4th.").ok)
        self.assertTrue(self.ok("Il 1° dicembre migriamo.", "On December 1st we migrate.").ok)
        self.assertFalse(self.ok("Il 1° dicembre migriamo.", "On December 2nd we migrate.").ok)
        self.assertTrue(self.ok("Il primo dicembre.", "On the first of December.").ok)
        self.assertFalse(self.ok("Il primo dicembre.", "On December second.").ok)
        self.assertTrue(self.ok("Entro il 21 maggio.", "By May twenty-first.").ok)

    def test_articoli_non_sono_numeri(self):
        self.assertTrue(self.ok("Serve una GPO per le macro.", "We need a GPO for macros.").ok)
        self.assertTrue(self.ok("Un'altra cosa.", "One more thing.").ok)
        self.assertTrue(self.ok("Ho 1 alert aperto.", "I have one open alert.").ok)
        self.assertFalse(self.ok("Ho una VM.", "I have two VMs.").ok)
        self.assertFalse(self.ok("Ci sono 2 host.", "There is one host.").ok)

    def test_orari_detti_a_parole(self):
        self.assertTrue(self.ok("Alle 9 e mezza.", "At 9:30.").ok)
        self.assertTrue(self.ok("Riunione alle 3 del pomeriggio.", "Meeting at 3 PM.").ok)
        self.assertFalse(self.ok("Riunione alle 3 del pomeriggio.", "Meeting at 3 AM.").ok)
        self.assertTrue(self.ok("Abbiamo tredici alert.", "We have thirteen alerts.").ok)
        self.assertFalse(self.ok("Abbiamo tredici alert.", "We have thirty alerts.").ok)

    def test_ora_e_minuti_a_parole(self):
        # Visto nel collaudo su Windows: "alle 9 e 30" contro "9:30" era un falso allarme.
        self.assertTrue(self.ok("Martedì alle 9 e 30.", "Tuesday at 9:30.").ok)
        self.assertFalse(self.ok("Martedì alle 9 e 30.", "Tuesday at 9:40.").ok)
        self.assertTrue(self.ok("Entro le 14 e 05.", "By 2:05 PM.").ok)
        self.assertTrue(self.ok("Alle 3 e 45 del pomeriggio.", "At 3:45 PM.").ok)
        self.assertFalse(self.ok("Alle 3 e 45 del pomeriggio.", "At 3:45 AM.").ok)
        # senza parola d'ora restano due numeri
        self.assertTrue(self.ok("Tra 9 e 30 giorni.", "In 9 to 30 days.").ok)
        self.assertFalse(self.ok("Tra 9 e 30 giorni.", "In 9:30 days.").ok)

    def test_segnaposto_ignorati(self):
        self.assertTrue(self.ok("Isola [HOST1] adesso.", "Isolate [HOST1] now.").ok)


class TestGlossarioAggiornato(unittest.TestCase):
    def test_errori_di_whisper_sulla_voce_vera(self):
        g = Glossario.da_file(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                           "data", "glossario_soc.txt"))
        self.assertEqual(g.correggi("Calcola l'ascita del file.")[0], "Calcola l'hash del file.")
        self.assertEqual(g.correggi("Blocca quelli P adesso.")[0], "Blocca quell'IP adesso.")

    def test_aggiunte_al_glossario_gia_installato(self):
        import tempfile
        from pathlib import Path
        from vb.impostazioni import AGGIUNTE_GLOSSARIO, aggiorna_glossario
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "glossario.txt"
            p.write_text("# mio\nSplunk\nhash\n", encoding="utf-8")
            aggiorna_glossario(p)
            aggiorna_glossario(p)  # una volta sola
            testo = p.read_text(encoding="utf-8")
        self.assertTrue(testo.startswith("# mio\nSplunk\nhash\n"), "le voci dell'utente restano")
        self.assertEqual(testo.count(AGGIUNTE_GLOSSARIO["1.4"].splitlines()[0]), 1)
        self.assertEqual(Glossario.da_testo(testo).correggi("quelli P")[0], "quell'IP")

    def test_glossario_predefinito_ha_gia_le_aggiunte(self):
        from pathlib import Path
        from vb.impostazioni import AGGIUNTE_GLOSSARIO
        testo = (Path(__file__).resolve().parent.parent / "data" / "glossario_soc.txt").read_text(encoding="utf-8")
        for blocco in AGGIUNTE_GLOSSARIO.values():
            self.assertIn(blocco.splitlines()[0], testo)


class TestGlossarioGenerale(unittest.TestCase):
    """Chi installa da zero ha un glossario senza termini di un settore (Call Bridge Translator è per tutti)."""
    BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def test_nessun_termine_attivo_di_un_settore(self):
        g = Glossario.da_file(os.path.join(self.BASE, "data", "glossario_iniziale.txt"))
        self.assertEqual((g.termini, g.varianti, g.riservati), ([], {}, []), "solo esempi commentati")
        testo = open(os.path.join(self.BASE, "data", "glossario_iniziale.txt"), encoding="utf-8").read()
        for sigla in ("EDR", "SIEM", "XDR", "SOC", "CVE", "malware", "ransomware"):
            self.assertNotIn(sigla, testo)
        self.assertNotIn("—", testo)

    def test_installazione_nuova_senza_aggiunte_vecchie(self):
        import tempfile
        from pathlib import Path
        from unittest import mock
        from vb import impostazioni as imp
        with tempfile.TemporaryDirectory() as d, mock.patch.object(imp, "cartella_dati", lambda: Path(d)):
            testo = imp.percorso_glossario().read_text(encoding="utf-8")
            testo2 = imp.percorso_glossario().read_text(encoding="utf-8")
        self.assertTrue(testo.startswith("# Glossario di Call Bridge Translator, versione generale."))
        self.assertNotIn("ascita", testo)
        self.assertEqual(testo, testo2)

    def test_chi_aggiorna_tiene_il_suo(self):
        import tempfile
        from pathlib import Path
        from unittest import mock
        from vb import impostazioni as imp
        with tempfile.TemporaryDirectory() as d, mock.patch.object(imp, "cartella_dati", lambda: Path(d)):
            (Path(d) / "glossario.txt").write_text("EDR\nSplunk = splank\n", encoding="utf-8")
            testo = imp.percorso_glossario().read_text(encoding="utf-8")
        self.assertTrue(testo.startswith("EDR\nSplunk = splank\n"))

    def test_il_pacchetto_non_porta_il_glossario_di_settore(self):
        testo = open(os.path.join(self.BASE, "installer", "crea_pacchetto.py"), encoding="utf-8").read()
        self.assertIn("data/glossario_iniziale.txt", testo)
        self.assertNotIn("glossario_soc", testo)

    def test_testi_visibili_senza_sigle_di_settore(self):
        from vb.interfaccia import en
        for chiave in en.TESTI:
            for sigla in ("EDR", "SIEM", "XDR"):
                self.assertNotRegex(chiave, rf"\b{sigla}\b", chiave[:80])


class TestModelliOllama(unittest.TestCase):
    def test_elenco_da_api_tags(self):
        import http.server
        import json
        import threading
        from vb.traduzione_motori import elenca_modelli_ollama

        class Gestore(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                corpo = json.dumps({"models": [{"name": "qwen3:8b"}, {"name": "gemma3:4b"}, {"model": "qwen3:1.7b"}]})
                self.send_response(200 if self.path == "/api/tags" else 404)
                self.end_headers()
                self.wfile.write(corpo.encode())

            def log_message(self, *a):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Gestore)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        porta = server.server_address[1]
        self.assertEqual(elenca_modelli_ollama(f"http://127.0.0.1:{porta}/"), ["gemma3:4b", "qwen3:1.7b", "qwen3:8b"])
        self.assertEqual(elenca_modelli_ollama(f"127.0.0.1:{porta}"), ["gemma3:4b", "qwen3:1.7b", "qwen3:8b"])

    def servi(self, stato: int, corpo: bytes, intestazioni: dict | None = None) -> str:
        import http.server
        import threading

        class Gestore(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(stato)
                for nome, valore in (intestazioni or {}).items():
                    self.send_header(nome, valore)
                self.end_headers()
                self.wfile.write(corpo)

            def log_message(self, *a):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Gestore)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return f"http://127.0.0.1:{server.server_address[1]}"

    def test_precarico_ollama(self):
        import http.server
        import json
        import threading
        from vb.traduzione_motori import KEEP_ALIVE_OLLAMA, TraduttoreOllama
        ricevute = []

        class Gestore(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                ricevute.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"model":"qwen3:8b","done":true,"done_reason":"load"}')

            def log_message(self, *a):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Gestore)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        t = TraduttoreOllama("qwen3:8b", f"http://127.0.0.1:{server.server_address[1]}")
        self.assertTrue(t.precarica())
        self.assertEqual(ricevute, [("/api/generate", {"model": "qwen3:8b", "keep_alive": KEEP_ALIVE_OLLAMA,
                                                       "options": {"num_ctx": 4096}})])

    def test_precarico_con_ollama_spento(self):
        import socket
        from vb.traduzione_motori import TraduttoreOllama
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            porta = s.getsockname()[1]
        with self.assertLogs("voicebridge.traduzione", "WARNING"):
            self.assertFalse(TraduttoreOllama("qwen3:8b", f"http://127.0.0.1:{porta}").precarica(timeout=2))

    def test_dimensione_e_parametri(self):
        import json
        from vb.traduzione_motori import ModelloOllama, modelli_ollama
        corpo = json.dumps({"models": [
            {"name": "qwen3:8b", "size": 5225388164, "details": {"parameter_size": "8.2B"}},
            {"name": "qwen3:8b", "size": 1},  # doppione: vale il primo
            {"name": "Gemma3:4b", "size": "tanto", "details": None},
            {"name": ""}, {"name": 7}, "rotto", None,
        ]}).encode()
        self.assertEqual(modelli_ollama(self.servi(200, corpo)),
                         [ModelloOllama("Gemma3:4b", 0, ""), ModelloOllama("qwen3:8b", 5225388164, "8.2B")])

    def test_risposta_che_non_e_di_ollama(self):
        from vb.traduzione_motori import modelli_ollama
        for corpo in (b"<html>router</html>", b"[1, 2]", b'{"models": "no"}', b'{"altro": []}', b"\xff\xfe"):
            with self.assertRaises(ValueError, msg=corpo):
                modelli_ollama(self.servi(200, corpo))

    def test_rinvio_non_seguito(self):
        import json
        import urllib.error
        from vb.traduzione_motori import modelli_ollama
        altrove = self.servi(200, json.dumps({"models": [{"name": "esca:1b"}]}).encode())
        with self.assertRaises(urllib.error.HTTPError):
            modelli_ollama(self.servi(302, b"", {"Location": altrove + "/api/tags"}))

    def test_stesso_modello(self):
        from vb.traduzione_motori import stesso_modello
        self.assertTrue(stesso_modello("qwen3", "qwen3:latest"))
        self.assertTrue(stesso_modello(" Qwen3:8B ", "qwen3:8b"))
        self.assertTrue(stesso_modello("hf.co:443/utente/modello", "hf.co:443/utente/modello:latest"))
        self.assertFalse(stesso_modello("qwen3:8b", "qwen3:1.7b"))
        self.assertFalse(stesso_modello("qwen3", "qwen3:8b"))

    def test_ollama_spento_solleva(self):
        import socket
        from vb.traduzione_motori import elenca_modelli_ollama
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        porta = s.getsockname()[1]
        s.close()
        with self.assertRaises(OSError):
            elenca_modelli_ollama(f"http://127.0.0.1:{porta}", timeout=1)

    def test_qwen3_senza_ragionamento(self):
        from vb.traduzione_motori import _senza_ragionamento
        self.assertTrue(_senza_ragionamento("qwen3:1.7b", "Translate.").endswith("/no_think"))
        self.assertEqual(_senza_ragionamento("gemma3:4b", "Translate."), "Translate.")


if __name__ == "__main__":
    unittest.main()


class TestGiorniAvverbiali(unittest.TestCase):
    """Prova 1.11.98: «montags» (= di lunedì) non era un giorno e la frase restava trattenuta con «manca lunedì»."""

    def test_tedesco_montags_e_composti(self):
        for de in ("Wir treffen uns montags um 10 Uhr.", "Wir treffen uns Montagmorgen um 10 Uhr.",
                   "Wir treffen uns am Montag um 10 Uhr."):
            esito = confronta(de, "de", "Ci vediamo il lunedì alle 10.", "it")
            self.assertTrue(esito.ok, (de, esito.dettaglio))

    def test_tedesco_giorno_diverso_resta_un_errore(self):
        self.assertFalse(confronta("Wir treffen uns dienstags.", "de", "Ci vediamo il lunedì.", "it").ok)

    def test_inglese_plurale(self):
        self.assertTrue(confronta("Ci vediamo il lunedì.", "it", "We meet on Mondays.", "en").ok)

    def test_parole_simili_non_sono_giorni(self):
        # «montage» non è «montag» + coda tedesca
        self.assertTrue(confronta("Das Montage-Team kommt.", "de", "Arriva la squadra di montaggio.", "it").ok)
