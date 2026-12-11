"""Scaricamento dei modelli: avanzamento, connessione ferma ripresa, file a metà mai scambiato per buono."""
import io
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from unittest import mock

from vb import scaricamento as s

URL = "https://huggingface.co/rhasspy/piper-voices/resolve/main/x.onnx"


class _Risposta(io.BytesIO):
    def __init__(self, dati, stato=200, si_ferma_dopo=None, lunghezza=None):
        super().__init__(dati)
        self.status = stato
        self.headers = Message()
        self.headers["Content-Length"] = str(len(dati) if lunghezza is None else lunghezza)
        self._ferma = si_ferma_dopo

    def read(self, n=-1):
        if self._ferma is not None and self.tell() >= self._ferma:
            raise TimeoutError("timed out")
        return super().read(min(n, 1000) if n and n > 0 else n)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class TestScaricaFile(unittest.TestCase):
    def setUp(self):
        self.cartella = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.cartella, ignore_errors=True))
        dormi = mock.patch.object(s.time, "sleep")
        dormi.start()
        self.addCleanup(dormi.stop)

    def test_completo_con_avanzamento(self):
        dati = b"x" * 5000
        testi = []
        with mock.patch.object(s.time, "monotonic", side_effect=[float(i) for i in range(100)]):
            s.scarica_file(URL, self.cartella / "v.onnx", "Voce", lambda t, f: testi.append((t, f)),
                           _apri=lambda req, timeout: _Risposta(dati))
        self.assertEqual((self.cartella / "v.onnx").read_bytes(), dati)
        self.assertFalse((self.cartella / "v.onnx.parziale").exists())
        self.assertTrue(any("di" in t and "MB" in t for t, _ in testi))

    def test_connessione_ferma_si_riprende_da_dove_era(self):
        """1.7.3 in Sandbox: passo 5 fermo 15 minuti, senza tempo massimo né ripresa."""
        dati = bytes(range(256)) * 40
        richieste = []

        def apri(req, timeout):
            richieste.append((req.get_header("Range"), timeout))
            if len(richieste) == 1:
                return _Risposta(dati, si_ferma_dopo=3000)
            inizio = int(req.get_header("Range").split("=")[1].rstrip("-"))
            return _Risposta(dati[inizio:], stato=206)

        s.scarica_file(URL, self.cartella / "v.onnx", "Voce", None, ferma_dopo=30, _apri=apri)
        self.assertEqual((self.cartella / "v.onnx").read_bytes(), dati)
        self.assertEqual(richieste[0], (None, 30))
        self.assertEqual(richieste[1][0], "bytes=3000-")

    def test_connessione_lentissima_si_riapre(self):
        """1.7.5 in Sandbox: 31 kB/s per la voce italiana, il timeout sui dati fermi non scattava."""
        dati = bytes(range(256)) * 1000  # 256 kB
        richieste = []
        orologio = iter(float(i) for i in range(0, 100000, 1))

        class Lenta(_Risposta):
            def read(self, n=-1):  # 1 kB a «secondo»: lentissima
                return io.BytesIO.read(self, 1000)

        class Veloce(_Risposta):
            def read(self, n=-1):  # 64 kB a «secondo»
                return io.BytesIO.read(self, n)

        def apri(req, timeout):
            richieste.append(req.get_header("Range"))
            inizio = int(req.get_header("Range").split("=")[1].rstrip("-")) if req.get_header("Range") else 0
            if len(richieste) == 1:
                return Lenta(dati[inizio:], stato=206 if inizio else 200)
            return Veloce(dati[inizio:], stato=206 if inizio else 200)

        testi = []
        with mock.patch.object(s.time, "monotonic", side_effect=lambda: next(orologio)):
            s.scarica_file(URL, self.cartella / "v.onnx", "Voce", lambda t, f: testi.append(t), finestra=10,
                           lenta_sotto=10_000, _apri=apri)
        self.assertEqual((self.cartella / "v.onnx").read_bytes(), dati)
        self.assertEqual(len(richieste), 2)
        self.assertTrue(richieste[1].startswith("bytes="))
        self.assertTrue(any("connessione lenta" in t for t in testi))

    def test_crollo_rispetto_al_picco_si_riapre(self):
        """Da 1 MB/s a 100 kB/s sulla stessa connessione: si riapre anche se sopra la soglia assoluta."""
        dati = b"q" * 10_000_000
        richieste = []
        t = [0.0]

        class Crollo(_Risposta):
            def read(self, n=-1):
                pezzo = io.BytesIO.read(self, n)
                t[0] += len(pezzo) / (1_000_000 if self.tell() < 8_000_000 else 100_000)
                return pezzo

        def apri(req, timeout):
            richieste.append(req.get_header("Range"))
            inizio = int(req.get_header("Range").split("=")[1].rstrip("-")) if req.get_header("Range") else 0
            risposta = (Crollo if len(richieste) == 1 else _Risposta)(dati[inizio:], stato=206 if inizio else 200)
            if len(richieste) > 1:
                risposta.read = lambda n=-1, r=risposta: io.BytesIO.read(r, n)
            return risposta

        with mock.patch.object(s.time, "monotonic", side_effect=lambda: t[0]):
            s.scarica_file(URL, self.cartella / "v.onnx", "Voce", None, lenta_sotto=50_000, _apri=apri)
        self.assertEqual((self.cartella / "v.onnx").stat().st_size, len(dati))
        self.assertGreaterEqual(len(richieste), 2)

    def test_mai_un_file_a_meta_al_posto_di_quello_buono(self):
        dati = b"y" * 4000
        with self.assertRaises(s.ErroreScaricamento) as e:
            s.scarica_file(URL, self.cartella / "v.onnx", "Voce", None, tentativi=2,
                           _apri=lambda req, timeout: _Risposta(dati, si_ferma_dopo=1000))
        self.assertFalse((self.cartella / "v.onnx").exists())
        self.assertIn("riprenderà", str(e.exception))

    def test_impronta_fissata_scarta_il_file_diverso(self):
        import hashlib
        giusto = b"z" * 3000
        with self.assertRaises(s.ErroreScaricamento):
            s.scarica_file(URL, self.cartella / "v.onnx", "Voce", None, attesa=hashlib.sha256(giusto).hexdigest(),
                           _apri=lambda req, timeout: _Risposta(b"w" * 3000))
        self.assertFalse((self.cartella / "v.onnx").exists())
        s.scarica_file(URL, self.cartella / "v.onnx", "Voce", None, attesa=hashlib.sha256(giusto).hexdigest(),
                       _apri=lambda req, timeout: _Risposta(giusto))
        self.assertEqual((self.cartella / "v.onnx").read_bytes(), giusto)

    def test_voce_troncata_lasciata_da_prima_si_riscarica(self):
        import hashlib
        buona = b"voce intera"
        (self.cartella / "it_IT-paola-medium.onnx").write_bytes(b"voce tr")
        (self.cartella / "it_IT-paola-medium.onnx.json").write_bytes(b"{}")
        impronte = {"it_IT-paola-medium.onnx": hashlib.sha256(buona).hexdigest(),
                    "it_IT-paola-medium.onnx.json": hashlib.sha256(b"{}").hexdigest()}
        with mock.patch.dict(s.IMPRONTE_VOCI, impronte, clear=True), \
                mock.patch.object(s, "scarica_file", side_effect=lambda u, d, *a, **k: Path(d).write_bytes(buona)) as sf:
            s.scarica_voce_piper("it_IT-paola-medium", self.cartella)
        self.assertEqual(sf.call_count, 1)
        self.assertEqual((self.cartella / "it_IT-paola-medium.onnx").read_bytes(), buona)

    def test_solo_hugging_face_in_https(self):
        with self.assertRaises(s.ErroreScaricamento):
            s.scarica_file("http://huggingface.co/x", self.cartella / "a", "A")
        with self.assertRaises(s.ErroreScaricamento):
            s.scarica_file("https://huggingface.co.esempio.it/x", self.cartella / "a", "A")
        rinvii = s._Rinvii()
        with self.assertRaises(s.ErroreScaricamento):
            rinvii.redirect_request(mock.Mock(), None, 302, "Found", Message(), "https://altro.example/x")
        self.assertTrue(s._host_ammesso("https://cas-bridge.xethub.hf.co/x"))

    def test_voce_piper_nomi_e_indirizzi(self):
        indirizzi = []

        def finto(url, destinazione, etichetta, avanzamento=None, **k):
            indirizzi.append(url)
            Path(destinazione).write_bytes(b"1")

        with mock.patch.object(s, "scarica_file", side_effect=finto):
            onnx = s.scarica_voce_piper("it_IT-paola-medium", self.cartella)
        self.assertEqual(onnx.name, "it_IT-paola-medium.onnx")
        self.assertIn("/it/it_IT/paola/medium/it_IT-paola-medium.onnx?", indirizzi[0])
        self.assertTrue(indirizzi[1].split("?")[0].endswith(".onnx.json"))

    def test_voce_senza_impronta_non_si_scarica(self):
        with mock.patch.dict(s.VOCI_PIPER, {"xx": "fr_FR-prova-medium"}), \
                mock.patch.object(s, "scarica_file") as sf:
            self.assertIsNone(s.voce_piper_per("xx"))
            with self.assertRaisesRegex(s.ErroreScaricamento, "senza impronta"):
                s.scarica_voce_piper("fr_FR-prova-medium", self.cartella)
        sf.assert_not_called()
        self.assertEqual(s.voce_piper_per("it"), "it_IT-paola-medium")
        self.assertIsNone(s.voce_piper_per("tlh"))

    def test_voci_predefinite_hanno_l_impronta(self):
        for voce in s.VOCI_PREDEFINITE.values():
            for nome in (f"{voce}.onnx", f"{voce}.onnx.json"):
                self.assertRegex(s.IMPRONTE_VOCI.get(nome, ""), r"^[0-9a-f]{64}$", nome)

    def test_elenco_whisper_dall_api(self):
        import json
        risposta = {"sha": "a" * 40, "siblings": [
            {"rfilename": "model.bin", "lfs": {"sha256": "b" * 64, "size": 484_000_000}},
            {"rfilename": "config.json", "size": 2000},
            {"rfilename": "vocabulary.txt", "size": 400_000},
            {"rfilename": "README.md"}, {"rfilename": "../evil.bin"}, {"rfilename": "sub/model.bin"}]}
        commit, file = s.elenco_file_whisper("Systran/faster-whisper-small",
                                             _apri=lambda req, timeout: _Risposta(json.dumps(risposta).encode()))
        self.assertEqual(commit, "a" * 40)
        self.assertEqual(sorted(n for n, _, _ in file), ["config.json", "model.bin", "vocabulary.txt"])
        self.assertEqual(dict((n, h) for n, _, h in file)["model.bin"], "b" * 64)

    def test_whisper_passa_dallo_stesso_scaricatore(self):
        """1.7.6 in Sandbox: Whisper a 50 kB/s per 23 minuti, senza riaperture (passava da huggingface_hub)."""
        chiamate = []
        file = [("model.bin", 484_000_000, "b" * 64), ("config.json", 2000, None)]
        with mock.patch.object(s, "elenco_file_whisper", return_value=("c" * 40, file)), \
                mock.patch.object(s, "scarica_file", side_effect=lambda u, d, e, a=None, **k: chiamate.append((u, k))):
            s.scarica_whisper("medium", self.cartella / "whisper-medium")
        self.assertEqual(chiamate[0][0], "https://huggingface.co/Systran/faster-whisper-medium/resolve/" + "c" * 40
                         + "/config.json")
        self.assertTrue(chiamate[1][0].endswith("/model.bin"))
        self.assertEqual(chiamate[1][1]["attesa"], "b" * 64)
        from vb import integrita_modelli
        sorgente = Path(integrita_modelli.__file__).read_text(encoding="utf-8")
        self.assertNotIn("download_model(", sorgente)

    def test_whisper_predefiniti_fissati_nel_codice(self):
        """Nota di sicurezza sulla 1.7.7: l'impronta letta dall'API viene dalla stessa fonte del file."""
        for nome in ("small", "large-v3-turbo"):
            chiamate = []
            with mock.patch.object(s, "elenco_file_whisper", side_effect=AssertionError("niente API")), \
                    mock.patch.object(s, "scarica_file", side_effect=lambda u, d, e, a=None, **k: chiamate.append((u, k))):
                s.scarica_whisper(nome, self.cartella / f"whisper-{nome}")
            repo, commit, file = s.WHISPER_FISSATI[nome]
            self.assertEqual(len(chiamate), len(file))
            for url, opzioni in chiamate:
                self.assertTrue(url.startswith(f"https://huggingface.co/{repo}/resolve/{commit}/"), url)
                self.assertRegex(opzioni["attesa"], r"^[0-9a-f]{64}$")   # anche config e vocabolario
            self.assertTrue(chiamate[-1][0].endswith("/model.bin"))

    def test_veloce_non_si_riapre_anche_se_sotto_il_quarto_del_picco(self):
        """Prova della 1.7.7: riapertura a 3700 kB/s dopo un picco alto. Sopra 1 MB/s non si riapre."""
        dati = b"q" * 40_000_000
        richieste = []
        t = [0.0]

        class Calo(_Risposta):
            def read(self, n=-1):
                pezzo = io.BytesIO.read(self, n)
                t[0] += len(pezzo) / (16_000_000 if self.tell() < 20_000_000 else 3_700_000)
                return pezzo

        def apri(req, timeout):
            richieste.append(req.get_header("Range"))
            return Calo(dati)

        with mock.patch.object(s.time, "monotonic", side_effect=lambda: t[0]):
            s.scarica_file(URL, self.cartella / "m.bin", "Whisper", None, _apri=apri)
        self.assertEqual(len(richieste), 1)

    def test_testo_leggibile(self):
        self.assertEqual(s.testo_avanzamento("Voce", 30_000_000, 60_000_000, 2_000_000),
                         "Voce: 30 di 60 MB (2,0 MB/s, circa 0 min 15 s)")


if __name__ == "__main__":
    unittest.main()
