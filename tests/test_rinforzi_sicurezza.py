import os
import socket
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["APPDATA"] = tempfile.mkdtemp()

from vb import integrita_modelli as im  # noqa: E402
from vb import protezione_dpapi as dp  # noqa: E402
from vb.guardia_rete import ConnessioneBloccata, GuardiaRete  # noqa: E402
from vb.tasto_windows_registerhotkey import (MOD_ALT, MOD_CONTROL, AutomaPushToTalk,  # noqa: E402
                                             combinazione_windows, tasti_da_controllare)


class TestGuardiaRete(unittest.TestCase):
    def setUp(self):
        self.bloccate = []
        self.g = GuardiaRete(on_blocco=self.bloccate.append)
        self.g.configura(solo_locale=True, indirizzo_ollama="http://127.0.0.1:11434")
        self.g.installa()
        self.addCleanup(self.g.disinstalla)

    def test_loopback_permesso(self):
        server = socket.socket()
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        porta = server.getsockname()[1]
        threading.Thread(target=lambda: server.accept()[0].close(), daemon=True).start()
        with socket.create_connection(("127.0.0.1", porta), timeout=2):
            pass
        server.close()
        self.assertTrue(any(v.permessa and v.host == "127.0.0.1" for v in self.g.registro))

    def test_dns_esterno_bloccato_prima_della_risoluzione(self):
        with self.assertRaises(socket.gaierror):
            socket.getaddrinfo("example.com", 443)
        self.assertEqual(self.bloccate[-1].host, "example.com")

    def test_ip_esterno_diretto_bloccato(self):
        s = socket.socket()
        with self.assertRaises(ConnessioneBloccata):
            s.connect(("93.184.216.34", 443))
        s.close()

    def test_richiesta_https_reale_bloccata(self):
        with self.assertRaises(urllib.error.URLError):
            urllib.request.urlopen("https://pypi.org/simple/", timeout=5)
        self.assertGreaterEqual(self.g.riepilogo()["bloccate"], 1)

    def test_cloud_solo_provider_scelti(self):
        self.g.configura(solo_locale=False, provider=("claude",))
        self.assertTrue(self.g.permesso_host("api.anthropic.com")[0])
        self.assertFalse(self.g.permesso_host("api.elevenlabs.io")[0])
        self.assertFalse(self.g.permesso_host("api.anthropic.com.evil.net")[0])
        self.assertFalse(self.g.permesso_host("translate.googleapis.com")[0])

    def test_solo_locale_ignora_provider(self):
        self.g.configura(solo_locale=True, provider=("claude", "elevenlabs"))
        self.assertFalse(self.g.permesso_host("api.anthropic.com")[0])

    def test_download_modelli_solo_dentro_la_finestra(self):
        self.assertFalse(self.g.permesso_host("huggingface.co")[0])
        with self.g.consenti_download():
            self.assertTrue(self.g.permesso_host("huggingface.co")[0])
            self.assertTrue(self.g.permesso_host("cas-bridge.xethub.hf.co")[0])
        self.assertFalse(self.g.permesso_host("huggingface.co")[0])

    def test_ollama_in_lan_si_ollama_pubblico_no(self):
        self.g.configura(solo_locale=True, indirizzo_ollama="http://192.168.1.50:11434")
        self.assertTrue(self.g.permesso_ip("192.168.1.50")[0])
        self.g.configura(solo_locale=True, indirizzo_ollama="http://8.8.8.8:11434")
        self.assertFalse(self.g.permesso_ip("8.8.8.8")[0])

    def test_disinstalla_ripristina(self):
        originale = self.g._originali[0]
        self.g.disinstalla()
        self.assertIs(socket.getaddrinfo, originale)


def _finto_cifra(dati: bytes) -> bytes:
    return bytes(b ^ 0x5A for b in dati)


WAV = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 30


class TestGuardiaProxy(unittest.TestCase):
    """Un proxy su 127.0.0.1 non deve diventare una porta sul retro verso Internet."""

    def setUp(self):
        self.server = socket.socket()
        self.server.bind(("127.0.0.1", 0))
        self.server.listen(5)
        self.porta = self.server.getsockname()[1]
        self.ricevuto = []

        def accetta():
            while True:
                try:
                    c, _ = self.server.accept()
                except OSError:
                    return
                with c:
                    c.settimeout(1)
                    try:
                        self.ricevuto.append(c.recv(1024))
                        c.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
                    except OSError:
                        pass

        threading.Thread(target=accetta, daemon=True).start()
        self.addCleanup(self.server.close)
        self.vecchio = {k: os.environ.get(k) for k in ("HTTPS_PROXY", "https_proxy", "NO_PROXY", "no_proxy")}
        os.environ["HTTPS_PROXY"] = os.environ["https_proxy"] = f"http://127.0.0.1:{self.porta}"
        os.environ.pop("NO_PROXY", None)
        os.environ.pop("no_proxy", None)
        self.g = GuardiaRete()
        self.g.configura(solo_locale=True, indirizzo_ollama="http://127.0.0.1:11434")
        self.g.installa()
        self.addCleanup(self._ripristina)

    def _ripristina(self):
        self.g.disinstalla()
        for k, v in self.vecchio.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_proxy_del_processo_spenti(self):
        self.assertNotIn("https", urllib.request.getproxies())
        self.assertEqual(os.environ["NO_PROXY"], "*")

    def test_disinstalla_ripristina_le_variabili(self):
        self.g.disinstalla()
        self.assertEqual(os.environ["HTTPS_PROXY"], f"http://127.0.0.1:{self.porta}")
        self.assertNotIn("NO_PROXY", os.environ)

    def test_connect_verso_host_esterno_bloccato(self):
        with socket.create_connection(("127.0.0.1", self.porta), timeout=2) as s:
            with self.assertRaises(ConnessioneBloccata):
                s.sendall(b"CONNECT example.com:443 HTTP/1.1\r\nHost: example.com:443\r\n\r\n")
        self.assertTrue(any(not v.permessa and v.host == "example.com" for v in self.g.registro))

    def test_richiesta_assoluta_via_proxy_bloccata(self):
        with socket.create_connection(("127.0.0.1", self.porta), timeout=2) as s:
            with self.assertRaises(ConnessioneBloccata):
                s.send(b"GET http://93.184.216.34/ HTTP/1.1\r\n\r\n")

    def test_connect_verso_host_permesso_passa(self):
        self.g.configura(solo_locale=False, provider=("claude",))
        with socket.create_connection(("127.0.0.1", self.porta), timeout=2) as s:
            s.sendall(b"CONNECT api.anthropic.com:443 HTTP/1.1\r\n\r\n")

    def test_richieste_normali_non_toccate(self):
        with socket.create_connection(("127.0.0.1", self.porta), timeout=2) as s:
            s.sendall(b"POST /api/chat HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")

    def test_urllib_con_proxy_in_ambiente_non_esce(self):
        # Anche se qualcuno rimette la variabile dopo l'avvio, la richiesta al proxy viene fermata.
        os.environ["https_proxy"] = f"http://127.0.0.1:{self.porta}"
        os.environ.pop("no_proxy", None)
        os.environ.pop("NO_PROXY", None)
        with self.assertRaises((urllib.error.URLError, ConnessioneBloccata)):
            urllib.request.urlopen("https://example.com/", timeout=3)
        self.assertFalse(any(r.startswith(b"CONNECT example.com") for r in self.ricevuto),
                         "il proxy non deve ricevere la richiesta")


def ambiente_come_windows(iniziale: dict[str, str]):
    """os.environ di Windows: le chiavi non distinguono maiuscole e minuscole (https_proxy == HTTPS_PROXY)."""
    dati = {k.upper(): v for k, v in iniziale.items()}
    return os._Environ(dati, lambda k: str(k).upper(), str, str, str)


class TestGuardiaProxyWindows(unittest.TestCase):
    """Su Windows il collaudo ha trovato HTTPS_PROXY cancellato dopo disinstalla(): qui si riproduce."""

    def test_disinstalla_rimette_il_proxy_com_era(self):
        finto = ambiente_come_windows({"HTTPS_PROXY": "http://127.0.0.1:8080", "Path": "C:\\Windows"})
        with mock.patch.object(os, "environ", finto):
            g = GuardiaRete()
            g.installa()
            try:
                self.assertNotIn("https_proxy", os.environ)
                self.assertEqual(os.environ["no_proxy"], "*")
            finally:
                g.disinstalla()
            self.assertEqual(os.environ["https_proxy"], "http://127.0.0.1:8080")
            self.assertEqual(os.environ["HTTPS_PROXY"], "http://127.0.0.1:8080")
            self.assertNotIn("NO_PROXY", os.environ)
            self.assertEqual(os.environ["PATH"], "C:\\Windows")


class TestCampioneCifrato(unittest.TestCase):
    def test_su_disco_mai_in_chiaro(self):
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(WAV)
        p = dp.importa_campione(f.name, cifratore=_finto_cifra)
        self.assertNotIn(b"RIFF", p.read_bytes())
        self.assertEqual(dp.leggi_campione(decifratore=_finto_cifra), WAV)
        self.assertTrue(dp.elimina_campione())
        os.unlink(f.name)

    def test_solo_wav(self):
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(b"MZ\x90\x00 non un wav")
        with self.assertRaises(ValueError):
            dp.importa_campione(f.name, cifratore=_finto_cifra)
        os.unlink(f.name)

    @unittest.skipIf(sys.platform == "win32", "su Windows DPAPI esiste")
    def test_fuori_da_windows_rifiuta(self):
        with self.assertRaises(dp.DPAPINonDisponibile):
            dp.cifra(b"x")


class TestIntegritaModelli(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        (self.dir / "model.bin").write_bytes(b"pesi" * 1000)
        (self.dir / "config.json").write_text("{}")

    def test_primo_uso_registra_poi_verifica(self):
        self.assertEqual(im.verifica(self.dir), [])
        self.assertTrue((self.dir / im.MANIFEST).exists())
        self.assertEqual(im.verifica(self.dir), [])

    def test_manomissione_rilevata(self):
        im.registra(self.dir)
        (self.dir / "model.bin").write_bytes(b"pesi" * 999 + b"evil")
        self.assertEqual(im.verifica(self.dir), ["modificato model.bin"])

    def test_file_aggiunto_o_rimosso(self):
        im.registra(self.dir)
        (self.dir / "extra.py").write_text("import os")
        (self.dir / "config.json").unlink()
        problemi = im.verifica(self.dir)
        self.assertIn("file in più extra.py", problemi)
        self.assertIn("manca config.json", problemi)

    def test_pickle_rifiutato(self):
        (self.dir / "pytorch_model.pt").write_bytes(b"\x80\x04")
        with self.assertRaises(im.ModelloNonIntegro):
            im.registra(self.dir)

    def test_metadati_download_ignorati(self):
        im.registra(self.dir)
        cache = self.dir / ".cache" / "huggingface"
        cache.mkdir(parents=True)
        (cache / "x.metadata").write_text("etag")
        self.assertEqual(im.verifica(self.dir), [])

    def test_assicura_whisper_scarica_una_volta_e_poi_verifica(self):
        chiamate = []

        def finto_download(nome, output_dir, avanzamento=None):
            chiamate.append(nome)
            Path(output_dir).mkdir(parents=True, exist_ok=True)
            (Path(output_dir) / "model.bin").write_bytes(b"w")

        guardia = GuardiaRete()
        with mock.patch("vb.scaricamento.scarica_whisper", finto_download):
            p1 = im.assicura_whisper("small", guardia)
            p2 = im.assicura_whisper("small", guardia)
        self.assertEqual(p1, p2)
        self.assertEqual(chiamate, ["small"])
        (Path(p1) / "model.bin").write_bytes(b"x")
        with self.assertRaises(im.ModelloNonIntegro):
            im.assicura_whisper("small", guardia)


class TestTastoRegisterHotKey(unittest.TestCase):
    def test_combinazioni(self):
        self.assertEqual(combinazione_windows("Ctrl+Space"), (MOD_CONTROL, 0x20))
        self.assertEqual(combinazione_windows("F8"), (0, 0x77))
        self.assertEqual(combinazione_windows("Ctrl+Alt+P"), (MOD_CONTROL | MOD_ALT, 0x50))
        for errata in ("Ctrl", "Ctrl+A+B", "", "Ctrl+Pippo"):
            with self.subTest(errata=errata), self.assertRaises(ValueError):
                combinazione_windows(errata)

    def test_tasti_osservati_solo_quelli_della_combinazione(self):
        self.assertEqual(sorted(tasti_da_controllare(MOD_CONTROL, 0x20)), [0x11, 0x20])

    def test_modalita_tieni(self):
        eventi = []
        a = AutomaPushToTalk("tieni", eventi.append)
        self.assertTrue(a.hotkey())
        self.assertFalse(a.hotkey())
        a.rilasciato()
        self.assertEqual(eventi, [True, False])

    def test_modalita_alterna_senza_polling(self):
        eventi = []
        a = AutomaPushToTalk("alterna", eventi.append)
        self.assertFalse(a.hotkey())
        self.assertFalse(a.hotkey())
        a.rilasciato()
        self.assertEqual(eventi, [True, False])


if __name__ == "__main__":
    unittest.main()
