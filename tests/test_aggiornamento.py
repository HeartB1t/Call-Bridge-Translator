"""Aggiornamento verificato: accettato solo con firma valida, versione più nuova e impronta giusta."""
import hashlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

from vb import aggiornamento as ag
from vb import ed25519_verifica as ed
from vb.guardia_rete import GuardiaRete

PRIVATA = bytes(range(32))
PUBBLICA = ed.pubblica(PRIVATA).hex()
SETUP = b"MZ" + b"setup finto " * 100


def manifesto(versione="1.13.0", dati=SETUP, privata=PRIVATA, **altro):
    m = {"versione": versione, "file": f"CallBridgeTranslator-Setup-{versione}.exe",
         "sha256": hashlib.sha256(dati).hexdigest(), "dimensione": len(dati)}
    m.update(altro)
    m["firma"] = ed.firma(privata, ag.testo_da_firmare(m)).hex()
    return json.dumps(m).encode()


class Risposta(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class TestManifesto(unittest.TestCase):
    def test_firmato_e_piu_nuovo_si_accetta(self):
        v = ag.controlla_manifesto(manifesto(), "1.12.0", PUBBLICA)
        self.assertEqual(v.versione, "1.13.0")
        self.assertEqual(v.indirizzo, "https://github.com/HeartB1t/Call-Bridge-Translator/releases/download/v1.13.0/"
                                      "CallBridgeTranslator-Setup-1.13.0.exe")

    def test_stessa_versione_o_piu_vecchia_niente(self):
        self.assertIsNone(ag.controlla_manifesto(manifesto("1.12.0"), "1.12.0", PUBBLICA))
        self.assertIsNone(ag.controlla_manifesto(manifesto("1.11.0"), "1.12.0", PUBBLICA), "niente ritorno indietro")

    def test_rifiutati(self):
        altra = bytes(32)
        casi = {
            "firmato da un'altra chiave": manifesto(privata=altra),
            "manomesso dopo la firma": manifesto().replace(b'"1.13.0"', b'"1.14.0"', 1),
            "illeggibile": b"<html>",
        }
        for nome, grezzo in casi.items():
            with self.subTest(nome), self.assertRaises(ag.AggiornamentoRifiutato):
                ag.controlla_manifesto(grezzo, "1.12.0", PUBBLICA)
        # firma valida ma contenuto non ammesso
        for nome, m in {"nome file strano": dict(file="..\\\\evil.exe"),
                        "file di un'altra versione": dict(file="CallBridgeTranslator-Setup-9.9.9.exe"),
                        "dimensione enorme": dict(dimensione=10 ** 10)}.items():
            dati = {"versione": "1.13.0", "file": "CallBridgeTranslator-Setup-1.13.0.exe", "sha256": "0" * 64,
                    "dimensione": 10}
            dati.update(m)
            dati["firma"] = ed.firma(PRIVATA, ag.testo_da_firmare(dati)).hex()
            with self.subTest(nome), self.assertRaises(ag.AggiornamentoRifiutato):
                ag.controlla_manifesto(json.dumps(dati).encode(), "1.12.0", PUBBLICA)

    def test_senza_chiave_pubblica_spento(self):
        self.assertEqual(ag.CHIAVE_PUBBLICA, "", "la chiave si mette quando chi pubblica la crea")
        with self.assertRaises(ag.AggiornamentoRifiutato) as e:
            ag.controlla_manifesto(manifesto(), "1.12.0")
        self.assertIn("non ancora attivo", str(e.exception))


class TestScaricamento(unittest.TestCase):
    def setUp(self):
        self.cartella = Path(tempfile.mkdtemp())
        self.v = ag.controlla_manifesto(manifesto(), "1.12.0", PUBBLICA)

    def tearDown(self):
        for f in self.cartella.iterdir():
            os.remove(f)
        self.cartella.rmdir()

    def test_impronta_giusta_si_tiene(self):
        visti = []

        def apri(richiesta, timeout):
            visti.append(richiesta.full_url)
            return Risposta(SETUP)
        p = ag.scarica_e_verifica(self.v, apri=apri, cartella=self.cartella)
        self.assertEqual(p.read_bytes(), SETUP)
        self.assertEqual(visti, [self.v.indirizzo])

    def test_file_diverso_scartato(self):
        with self.assertRaises(ag.AggiornamentoRifiutato):
            ag.scarica_e_verifica(self.v, apri=lambda r, timeout: Risposta(SETUP[:-1] + b"X"), cartella=self.cartella)
        self.assertEqual(list(self.cartella.iterdir()), [])

    def test_file_cambiato_dopo_la_verifica_non_parte(self):
        p = ag.scarica_e_verifica(self.v, apri=lambda r, timeout: Risposta(SETUP), cartella=self.cartella)
        p.write_bytes(b"MZ altro")
        with self.assertRaises(ag.AggiornamentoRifiutato):
            ag.avvia_setup(p, self.v)


class TestGuardia(unittest.TestCase):
    def test_github_solo_durante_il_controllo(self):
        g = GuardiaRete()
        g.configura(True)
        self.assertFalse(g.permesso_host("github.com")[0])
        with g.consenti_aggiornamenti():
            self.assertTrue(g.permesso_host("github.com")[0])
            self.assertTrue(g.permesso_host("release-assets.githubusercontent.com")[0])
            self.assertFalse(g.permesso_host("gist.github.com")[0])
        self.assertFalse(g.permesso_host("github.com")[0])


if __name__ == "__main__":
    unittest.main()


class TestNomeDelRepository(unittest.TestCase):
    """Il repository si chiama Call-Bridge-Translator: nessun link al nome di prima nell'app o nei documenti."""

    def test_nessun_link_al_nome_vecchio(self):
        import re
        radice = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        vecchio = re.compile("HeartB1t" + r"/Call-Bridge(?!-Translator)")
        trovati = []
        for cartella, sotto, file in os.walk(radice):
            sotto[:] = [s for s in sotto if s not in (".git", "__pycache__", "graphics", "preview")]
            for nome in file:
                if nome.endswith((".py", ".md", ".nsi", ".nsh", ".ps1", ".sh", ".txt", ".yml", ".json")):
                    percorso = os.path.join(cartella, nome)
                    with open(percorso, encoding="utf-8", errors="ignore") as f:
                        if vecchio.search(f.read()):
                            trovati.append(os.path.relpath(percorso, radice))
        self.assertEqual(trovati, [])
