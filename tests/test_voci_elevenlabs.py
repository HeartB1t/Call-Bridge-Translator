"""Elenco delle voci ElevenLabs nella scheda Voce.

La lettura vera si prova contro un server HTTP locale (mai contro ElevenLabs); la finestra con una funzione finta.
Si verifica: chiave solo nell'intestazione, niente rinvii, risposta validata, nessuna richiesta in «solo locale»
o senza chiave, guardia di rete che apre l'host solo per la durata della lettura e mai in solo locale.
"""
import json
import sys
import threading
import time
import unittest
import urllib.error
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE))
sys.path.insert(0, str(RADICE / "tests"))

from test_interfaccia_tempo_reale import CHIAVE_ELEVENLABS, ProvaFinestra  # noqa: E402

from vb.chiavi_api_sicure import imposta_chiave  # noqa: E402
from vb.finestra_impostazioni import TendinaVoci, _tipo_errore_voci  # noqa: E402
from vb.guardia_rete import ConnessioneBloccata, GuardiaRete  # noqa: E402
from vb.impostazioni import Impostazioni  # noqa: E402
from vb.sintesi_vocale_motori import ErroreElevenLabs, VoceElevenLabs, voci_elevenlabs  # noqa: E402

RISPOSTA = {"voices": [
    {"voice_id": "21m00Tcm4TlvDq8ikWAM", "name": "Rachel", "category": "premade"},
    {"voice_id": "MarioClone0123456789", "name": "  Mario   lavoro ", "category": "cloned"},
    {"voice_id": "../../v1/user", "name": "Trappola", "category": "cloned"},
    {"voice_id": "abc", "name": "Corto"},
    "non un oggetto",
    {"voice_id": "AAAAbbbbCCCCdddd1234", "category": "generated"},
]}


class _Gestore(BaseHTTPRequestHandler):
    risposta = b""
    codice = 200
    intestazioni_extra: dict = {}
    ricevute: list = []

    def do_GET(self):
        type(self).ricevute.append((self.path, {k.lower(): v for k, v in self.headers.items()}))
        self.send_response(self.codice)
        for k, v in self.intestazioni_extra.items():
            self.send_header(k, v)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(self.risposta)

    def log_message(self, *a):
        pass


class ServerFinto:
    def __init__(self, risposta, codice=200, intestazioni=None):
        gestore = type("G", (_Gestore,), {"risposta": risposta if isinstance(risposta, bytes)
                                          else json.dumps(risposta).encode(), "codice": codice,
                                          "intestazioni_extra": intestazioni or {}, "ricevute": []})
        self.gestore = gestore
        self.server = HTTPServer(("127.0.0.1", 0), gestore)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1/voices"

    def chiudi(self):
        self.server.shutdown()
        self.server.server_close()


class _GestorePagine(BaseHTTPRequestHandler):
    """Tre pagine come /v2/voices: has_more e next_page_token."""
    ricevute: list = []

    def do_GET(self):
        from urllib.parse import parse_qs, urlparse
        domanda = parse_qs(urlparse(self.path).query)
        type(self).ricevute.append(domanda)
        pagina = int((domanda.get("next_page_token") or ["0"])[0])
        voci = [{"voice_id": f"Voce{pagina:02d}{i:02d}abcdefgh", "name": f"Voce {pagina}-{i}", "category": "premade"}
                for i in range(int(domanda["page_size"][0]))]
        corpo = {"voices": voci, "has_more": pagina < 2, "next_page_token": str(pagina + 1) if pagina < 2 else None}
        dati = json.dumps(corpo).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(dati)

    def log_message(self, *a):
        pass


class TestPagine(unittest.TestCase):
    def test_tutte_le_pagine(self):
        """Con /v2/voices ogni pagina ha al massimo 100 voci: prima se ne vedevano poche."""
        gestore = type("G", (_GestorePagine,), {"ricevute": []})
        server = HTTPServer(("127.0.0.1", 0), gestore)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        voci = voci_elevenlabs("chiave", url=f"http://127.0.0.1:{server.server_port}/v2/voices")
        self.assertEqual(len(voci), 300)
        self.assertEqual(len(gestore.ricevute), 3)
        self.assertEqual(gestore.ricevute[0]["page_size"], ["100"])
        self.assertNotIn("next_page_token", gestore.ricevute[0])
        self.assertEqual(gestore.ricevute[2]["next_page_token"], ["2"])

    def test_indirizzo_v2(self):
        from vb.sintesi_vocale_motori import URL_VOCI_ELEVENLABS
        self.assertEqual(URL_VOCI_ELEVENLABS, "https://api.elevenlabs.io/v2/voices")


class TestLetturaVoci(unittest.TestCase):
    def servi(self, *a, **k):
        s = ServerFinto(*a, **k)
        self.addCleanup(s.chiudi)
        return s

    def test_elenco_validato_e_ordinato_con_le_mie_voci_in_cima(self):
        s = self.servi(RISPOSTA)
        voci = voci_elevenlabs("chiave-di-prova", url=s.url)
        self.assertEqual(voci, [
            VoceElevenLabs("AAAAbbbbCCCCdddd1234", "AAAAbbbbCCCCdddd1234", "generated"),
            VoceElevenLabs("MarioClone0123456789", "Mario lavoro", "cloned"),
            VoceElevenLabs("21m00Tcm4TlvDq8ikWAM", "Rachel", "premade"),
        ])
        percorso, intestazioni = s.gestore.ricevute[0]
        self.assertEqual(percorso, "/v1/voices?page_size=100&include_total_count=false")
        self.assertEqual(intestazioni.get("xi-api-key"), "chiave-di-prova")

    def test_chiave_rifiutata_diventa_errore_chiave(self):
        s = self.servi({"detail": "invalid"}, codice=401)
        with self.assertRaises(ErroreElevenLabs) as e:
            voci_elevenlabs("sbagliata", url=s.url)
        self.assertEqual(_tipo_errore_voci(e.exception), "chiave")

    def test_id_della_chiave_al_posto_della_chiave(self):
        # Risposta vera vista il 3/12 sul PC del collaudo.
        s = self.servi({"detail": {"type": "authentication_error", "code": "invalid_api_key",
                                   "status": "api_key_id_used_as_api_key",
                                   "message": "You used an API key ID. Valid keys start with sk_."}}, codice=400)
        with self.assertRaises(ErroreElevenLabs) as e:
            voci_elevenlabs("e4f1c0ffee", url=s.url)
        self.assertEqual(_tipo_errore_voci(e.exception), "id_chiave")

    def test_400_di_autenticazione_e_errore_chiave(self):
        s = self.servi({"detail": {"type": "authentication_error", "code": "invalid_api_key"}}, codice=400)
        with self.assertRaises(ErroreElevenLabs) as e:
            voci_elevenlabs("sk_sbagliata", url=s.url)
        self.assertEqual(e.exception.tipo, "chiave")

    def test_permesso_mancante(self):
        s = self.servi({"detail": {"status": "missing_permissions",
                                   "message": "The API key you used is missing the permission voices_read to "
                                              "execute this operation."}}, codice=401)
        with self.assertRaises(ErroreElevenLabs) as e:
            voci_elevenlabs("sk_limitata", url=s.url)
        self.assertEqual((e.exception.tipo, e.exception.permesso), ("permesso", "voices_read"))

    def test_l_errore_nel_log_senza_la_chiave(self):
        s = self.servi({"detail": {"status": "api_key_id_used_as_api_key"}}, codice=400)
        with self.assertLogs("voicebridge.voce", "WARNING") as registro, self.assertRaises(ErroreElevenLabs):
            voci_elevenlabs("sk_SEGRETA_123", url=s.url)
        self.assertIn("400", registro.output[0])
        self.assertNotIn("SEGRETA", " ".join(registro.output))

    def test_niente_rinvii_verso_altri_host(self):
        s = self.servi(b"", codice=302, intestazioni={"Location": "http://127.0.0.2:9/ruba"})
        with self.assertRaises(ErroreElevenLabs):
            voci_elevenlabs("chiave", url=s.url)
        self.assertEqual(len(s.gestore.ricevute), 1)

    def test_risposte_strane_sono_errore_risposta(self):
        for corpo in (b"<html>", b"[]", json.dumps({"voices": "no"}).encode()):
            s = self.servi(corpo)
            with self.assertRaises(ValueError) as e:
                voci_elevenlabs("chiave", url=s.url)
            self.assertEqual(_tipo_errore_voci(e.exception), "risposta")

    def test_risposta_troppo_grande_rifiutata(self):
        with mock.patch("vb.sintesi_vocale_motori._MAX_RISPOSTA_VOCI", 100):
            s = self.servi(RISPOSTA)
            with self.assertRaises(ValueError):
                voci_elevenlabs("chiave", url=s.url)

    def test_senza_chiave_non_parte_nessuna_richiesta(self):
        with self.assertRaises(ValueError):
            voci_elevenlabs("", url="http://127.0.0.1:9/v1/voices")

    def test_classificazione_errori(self):
        self.assertEqual(_tipo_errore_voci(ConnessioneBloccata("x")), "bloccato")
        self.assertEqual(_tipo_errore_voci(urllib.error.URLError(ConnessioneBloccata("x"))), "bloccato")
        self.assertEqual(_tipo_errore_voci(urllib.error.URLError(OSError("giù"))), "rete")
        self.assertEqual(_tipo_errore_voci(TimeoutError()), "rete")


class TestGuardiaPerElenco(unittest.TestCase):
    def test_host_aperto_solo_dentro_il_blocco(self):
        g = GuardiaRete()
        g.configura(solo_locale=False)
        self.assertFalse(g.permesso_host("api.elevenlabs.io")[0])
        with g.consenti_provider("elevenlabs"):
            self.assertTrue(g.permesso_host("api.elevenlabs.io")[0])
            self.assertFalse(g.permesso_host("api.anthropic.com")[0])
            self.assertFalse(g.permesso_host("elevenlabs.io.attacker.com")[0])
        self.assertFalse(g.permesso_host("api.elevenlabs.io")[0])

    def test_in_solo_locale_la_guardia_installata_rifiuta(self):
        g = GuardiaRete()
        g.configura(solo_locale=True)
        g._originali = ("finto",)  # come se fosse installata, senza toccare il modulo socket
        with self.assertRaises(ConnessioneBloccata):
            with g.consenti_provider("elevenlabs"):
                self.fail("non doveva entrare")
        self.assertFalse(g.permesso_host("api.elevenlabs.io")[0])
        self.assertFalse(g.registro[-1].permessa)


class TestFinestraVoci(ProvaFinestra):
    VOCI = [VoceElevenLabs("MarioClone0123456789", "Mario", "cloned"),
            VoceElevenLabs("21m00Tcm4TlvDq8ikWAM", "Rachel", "premade")]

    def aspetta(self, condizione, limite=3.0):
        fine = time.monotonic() + limite
        while not condizione() and time.monotonic() < fine:
            self.app.processEvents()
            time.sleep(0.01)
        self.assertTrue(condizione())

    def finestra_cloud(self, **k):
        return self.apri(Impostazioni(solo_locale=False, **k))

    def test_tendina_restituisce_sempre_l_id(self):
        t = TendinaVoci("MarioClone0123456789")
        self.addCleanup(t.deleteLater)
        self.assertEqual(t.text(), "MarioClone0123456789")
        t.imposta_elenco(self.VOCI)
        self.assertEqual(t.currentText(), "Mario (clonata)")
        self.assertEqual(t.text(), "MarioClone0123456789")
        t.setCurrentIndex(1)
        self.assertEqual(t.text(), "21m00Tcm4TlvDq8ikWAM")
        t.setText("IdIncollatoAMano123")
        self.assertEqual(t.text(), "IdIncollatoAMano123")

    def test_in_solo_locale_nessuna_richiesta(self):
        self.usa_portachiavi_in_memoria()
        imposta_chiave("elevenlabs", CHIAVE_ELEVENLABS)
        f = self.apri()
        with mock.patch("vb.finestra_impostazioni.voci_elevenlabs") as lettura:
            f.pulsante_aggiorna_voci.click()
        lettura.assert_not_called()
        self.assertIn("Solo locale", f.stato_voci.text())

    def test_in_solo_locale_la_spiegazione_c_e_gia_all_apertura(self):
        self.usa_portachiavi_in_memoria()
        imposta_chiave("elevenlabs", CHIAVE_ELEVENLABS)
        f = self.apri()
        self.assertFalse(f.stato_voci.isHidden())
        self.assertIn("vuoto perché «Solo locale» è attivo", f.stato_voci.text())
        self.assertIn("va a ElevenLabs in chiaro", f.stato_voci.text())
        f.solo_locale.setChecked(False)
        self.assertIn("premi Salva e riapri", f.stato_voci.text())
        f.solo_locale.setChecked(True)
        self.assertIn("vuoto perché", f.stato_voci.text())

    def test_senza_chiave_nessuna_richiesta(self):
        self.usa_portachiavi_in_memoria()
        f = self.finestra_cloud()
        with mock.patch("vb.finestra_impostazioni.voci_elevenlabs") as lettura:
            f.pulsante_aggiorna_voci.click()
        lettura.assert_not_called()
        self.assertIn("Inserisci la chiave", f.stato_voci.text())

    def test_aggiorna_riempie_l_elenco_e_il_salvataggio_tiene_l_id(self):
        self.usa_portachiavi_in_memoria()
        imposta_chiave("elevenlabs", CHIAVE_ELEVENLABS)
        f = self.finestra_cloud(voce_elevenlabs="MarioClone0123456789")
        with mock.patch("vb.finestra_impostazioni.voci_elevenlabs", return_value=self.VOCI) as lettura:
            f.pulsante_aggiorna_voci.click()
            self.aspetta(lambda: f.voce_elevenlabs.count() == 2)
        lettura.assert_called_once_with(CHIAVE_ELEVENLABS)
        self.assertEqual(f.voce_elevenlabs.currentText(), "Mario (clonata)")
        self.assertIn("2 voci", f.stato_voci.text())
        self.assertNotIn(CHIAVE_ELEVENLABS, f.stato_voci.text())
        f.voce_elevenlabs.setCurrentIndex(1)
        self.assertEqual(f.impostazioni_correnti().voce_elevenlabs, "21m00Tcm4TlvDq8ikWAM")

    def test_salvare_la_chiave_rilegge_le_voci(self):
        from vb.finestra_impostazioni import FinestraImpostazioni
        self.usa_portachiavi_in_memoria()
        f = self.finestra_cloud()
        with mock.patch("vb.finestra_impostazioni.voci_elevenlabs", return_value=self.VOCI) as lettura, \
                mock.patch("vb.finestra_impostazioni.QInputDialog") as classe:
            classe.return_value.exec.return_value = FinestraImpostazioni.DialogCode.Accepted
            classe.return_value.textValue.return_value = CHIAVE_ELEVENLABS
            f.pulsante_chiave_elevenlabs.click()
            self.aspetta(lambda: f.voce_elevenlabs.count() == 2)
        lettura.assert_called_once_with(CHIAVE_ELEVENLABS)

    def test_errori_spiegati(self):
        self.usa_portachiavi_in_memoria()
        imposta_chiave("elevenlabs", CHIAVE_ELEVENLABS)
        f = self.finestra_cloud()
        casi = [(urllib.error.HTTPError("u", 401, "no", {}, None), "rifiutato la chiave"),
                (ConnessioneBloccata("x"), "salva, poi riapri"),
                (OSError("giù"), "non risponde"),
                (ValueError("strano"), "non è l'elenco")]
        for errore, atteso in casi:
            with mock.patch("vb.finestra_impostazioni.voci_elevenlabs", side_effect=errore):
                f.pulsante_aggiorna_voci.click()
                self.aspetta(lambda: f.pulsante_aggiorna_voci.isEnabled())
            self.assertIn(atteso, f.stato_voci.text())
            self.assertIn("ID della voce a mano", f.stato_voci.text())

    def test_messaggi_per_gli_errori_della_chiave(self):
        self.usa_portachiavi_in_memoria()
        imposta_chiave("elevenlabs", CHIAVE_ELEVENLABS)
        f = self.finestra_cloud()
        casi = [(ErroreElevenLabs("id_chiave", 400), "l'ID della chiave, non la chiave"),
                (ErroreElevenLabs("permesso", 401, "voices_read"), "manca il permesso «voices_read»"),
                (ErroreElevenLabs("limite", 429), "limite"),
                (ErroreElevenLabs("chiave", 401), "rifiutato la chiave")]
        for errore, atteso in casi:
            with mock.patch("vb.finestra_impostazioni.voci_elevenlabs", side_effect=errore):
                f.pulsante_aggiorna_voci.click()
                self.aspetta(lambda: f.pulsante_aggiorna_voci.isEnabled())
            self.assertIn(atteso, f.stato_voci.text())

    def test_chiave_senza_sk_avvisa_ma_si_salva(self):
        from vb.chiavi_api_sicure import leggi_chiave
        from vb.finestra_impostazioni import FinestraImpostazioni
        self.usa_portachiavi_in_memoria()
        f = self.apri()  # solo locale: nessuna richiesta, ma l'avviso sul formato arriva subito
        with mock.patch("vb.finestra_impostazioni.voci_elevenlabs") as lettura, \
                mock.patch("vb.finestra_impostazioni.QInputDialog") as classe:
            classe.return_value.exec.return_value = FinestraImpostazioni.DialogCode.Accepted
            classe.return_value.textValue.return_value = "e4f1c0ffee12"
            f.pulsante_chiave_elevenlabs.click()
        lettura.assert_not_called()
        self.assertEqual(leggi_chiave("elevenlabs"), "e4f1c0ffee12")
        self.assertIn("iniziano con «sk_»", f.stato_voci.text())

    def test_voce_salvata_non_presente_nell_account(self):
        self.usa_portachiavi_in_memoria()
        imposta_chiave("elevenlabs", CHIAVE_ELEVENLABS)
        f = self.finestra_cloud(voce_elevenlabs="VecchiaVoce12345")
        with mock.patch("vb.finestra_impostazioni.voci_elevenlabs", return_value=self.VOCI):
            f.pulsante_aggiorna_voci.click()
            self.aspetta(lambda: f.voce_elevenlabs.count() == 2)
        self.assertIn("non è tra quelle del tuo account", f.stato_voci.text())
        self.assertEqual(f.impostazioni_correnti().voce_elevenlabs, "VecchiaVoce12345")

    def test_all_apertura_nei_test_nessuna_lettura_automatica(self):
        self.usa_portachiavi_in_memoria()
        imposta_chiave("elevenlabs", CHIAVE_ELEVENLABS)
        with mock.patch("vb.finestra_impostazioni.voci_elevenlabs") as lettura:
            f = self.finestra_cloud(motore_voce="clone_cloud", consenso_clonazione=True, voce_elevenlabs="v")
            for _ in range(5):
                self.app.processEvents()
        lettura.assert_not_called()
        self.assertEqual(f.voce_elevenlabs.text(), "v")


if __name__ == "__main__":
    unittest.main()
