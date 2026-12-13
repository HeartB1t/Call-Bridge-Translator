"""Port su Linux: i cavi virtuali che Call Bridge crea da sé con pactl (vb/cavi_linux.py).

Qui pactl è finto (un piccolo server audio in memoria): si prova la logica, non l'audio vero. L'audio vero si
prova solo su una macchina Linux con PipeWire o PulseAudio."""
import unittest

from vb import cavi_linux as cl
from vb.interprete_cuffie import cavo_virtuale, problemi_instradamento, stesso_cavo


class PactlFinto:
    """Risponde come pactl: list short sinks/sources/modules, load/unload-module, get/set-default-*."""

    def __init__(self, guasto: str = ""):
        self.sink = {"alsa_output.usb-Jabra": "1"}
        self.source = {"alsa_input.usb-Jabra": "2", "alsa_output.usb-Jabra.monitor": "3"}
        self.moduli: dict[str, tuple[str, str]] = {}
        self.predefiniti = {"sink": "alsa_output.usb-Jabra", "source": "alsa_input.usb-Jabra"}
        self.comandi: list[list[str]] = []
        self.guasto = guasto
        self._id = 100

    def __call__(self, a):
        a = list(a)
        self.comandi.append(a)
        if self.guasto and self.guasto in " ".join(a):
            raise RuntimeError("guasto provocato")
        if a[1:3] == ["list", "short"]:
            if a[3] == "modules":
                return "".join(f"{i}\t{n}\t{arg}\n" for i, (n, arg) in self.moduli.items())
            elenco = self.sink if a[3] == "sinks" else self.source
            return "".join(f"{i}\t{n}\tPipeWire\ts16le 2ch 48000Hz\tSUSPENDED\n" for n, i in elenco.items())
        if a[1] == "load-module":
            self._id += 1
            argomenti = dict(x.split("=", 1) for x in a[3:])
            assert all(" " not in v or v.startswith('"') for v in argomenti.values()), "nome con spazi senza virgolette"
            if a[2] == "module-null-sink":
                self.sink[argomenti["sink_name"]] = str(self._id)
                self.source[argomenti["sink_name"] + ".monitor"] = str(self._id)
                self.predefiniti["sink"] = argomenti["sink_name"]   # il sistema «ruba» il predefinito
            else:
                assert argomenti["master"] in self.source, "remap su un monitor che non c'è"
                self.source[argomenti["source_name"]] = str(self._id)
            self.moduli[str(self._id)] = (a[2], " ".join(a[3:]))
            return f"{self._id}\n"
        if a[1] == "unload-module":
            nome, argomenti = self.moduli.pop(a[2])
            for elenco in (self.sink, self.source):
                for k in [k for k in elenco if f"={k.removesuffix('.monitor')}" in argomenti]:
                    del elenco[k]
            return ""
        if a[1] == "get-default-sink":
            return self.predefiniti["sink"] + "\n"
        if a[1] == "get-default-source":
            return self.predefiniti["source"] + "\n"
        if a[1] == "set-default-sink":
            self.predefiniti["sink"] = a[2]
            return ""
        if a[1] == "set-default-source":
            self.predefiniti["source"] = a[2]
            return ""
        raise AssertionError(f"comando inatteso: {a}")


class TestCaviLinux(unittest.TestCase):
    def test_crea_i_due_cavi_con_i_nomi_giusti(self):
        p = PactlFinto()
        esito = cl.assicura_cavi(interprete=True, esegui=p)
        self.assertEqual(sorted(esito.creati), sorted(cl.NOMI_INTERNI))
        self.assertTrue(all(cl.stato(p).values()))
        caricati = [c for c in p.comandi if c[1] == "load-module"]
        self.assertEqual(len(caricati), 4)
        # Il nome mostrato a Zoom è un solo argomento con le virgolette: niente shell, niente pezzi persi.
        self.assertIn("source_properties=\"device.description='Call Bridge Microphone'\"", caricati[1])
        self.assertIn("master=callbridge_voice.monitor", caricati[1])

    def test_seconda_volta_non_crea_doppioni(self):
        p = PactlFinto()
        cl.assicura_cavi(True, esegui=p)
        esito = cl.assicura_cavi(True, esegui=p)
        self.assertEqual(esito.creati, [])
        self.assertEqual(len(esito.gia_presenti), 4)
        self.assertEqual(len(p.moduli), 4)

    def test_senza_interprete_solo_il_primo_cavo(self):
        p = PactlFinto()
        esito = cl.assicura_cavi(False, esegui=p)
        self.assertEqual(sorted(esito.creati), sorted([cl.VOCE, cl.MICROFONO]))

    def test_rimette_le_cuffie_come_uscita_predefinita(self):
        p = PactlFinto()
        cl.assicura_cavi(True, esegui=p)
        self.assertEqual(p.predefiniti["sink"], "alsa_output.usb-Jabra")
        self.assertEqual(p.predefiniti["source"], "alsa_input.usb-Jabra")

    def test_guasto_a_meta_rimette_comunque_le_cuffie(self):
        p = PactlFinto(guasto="module-remap-source")
        with self.assertRaises(RuntimeError):
            cl.assicura_cavi(True, esegui=p)
        self.assertEqual(p.predefiniti["sink"], "alsa_output.usb-Jabra")

    def test_togli_toglie_solo_i_nostri(self):
        p = PactlFinto()
        cl.assicura_cavi(True, esegui=p)
        p.moduli["7"] = ("module-null-sink", "sink_name=di_qualcun_altro")
        self.assertEqual(cl.togli_cavi(esegui=p), 4)
        self.assertEqual(list(p.moduli), ["7"])
        self.assertFalse(any(cl.stato(p).values()))

    def test_guasto_di_pactl_non_ferma_l_avvio(self):
        p = PactlFinto(guasto="load-module")
        mv, cattura, avvisi = cl.prepara_per_avvio("", "", True, esegui=p)
        self.assertEqual((mv, cattura), (cl.NOME_VOCE, cl.NOME_ASCOLTO))
        self.assertEqual(len(avvisi), 1)


class TestNomi(unittest.TestCase):
    def test_nomi_di_windows_diventano_quelli_di_linux(self):
        self.assertEqual(cl.adatta_nomi("CABLE Input (VB-Audio Virtual Cable)", "Hi-Fi Cable Output (VB-Audio Hi-Fi Cable)"),
                         (cl.NOME_VOCE, cl.NOME_ASCOLTO))
        self.assertEqual(cl.adatta_nomi("", ""), (cl.NOME_VOCE, cl.NOME_ASCOLTO))

    def test_scelta_dell_utente_resta(self):
        self.assertEqual(cl.adatta_nomi("Mio cavo PipeWire", "Mio ascolto"), ("Mio cavo PipeWire", "Mio ascolto"))
        self.assertEqual(cl.adatta_nomi(cl.NOME_VOCE, cl.NOME_ASCOLTO), (cl.NOME_VOCE, cl.NOME_ASCOLTO))

    def test_i_capi_dello_stesso_cavo_si_riconoscono(self):
        self.assertTrue(stesso_cavo("Call Bridge Voice", "Call Bridge Microphone"))
        self.assertTrue(stesso_cavo("Call Bridge Speaker", "Monitor of Call Bridge Speaker"))
        self.assertFalse(stesso_cavo("Call Bridge Voice", "Call Bridge Listen"))
        self.assertEqual(cavo_virtuale("Jabra Link 370 Analog Stereo"), "")

    def test_antieco_vale_anche_su_linux(self):
        # Catturare la call dall'altro capo del microfono virtuale = la voce tradotta ritradotta all'infinito.
        problemi = problemi_instradamento("Call Bridge Microphone", True, "Call Bridge Voice", "Jabra Link 370")
        self.assertEqual(len(problemi), 1)
        self.assertEqual(problemi_instradamento("Call Bridge Listen", True, "Call Bridge Voice", "Jabra Link 370"), [])
        # Le cuffie non possono essere un nostro cavo.
        self.assertTrue(problemi_instradamento("Call Bridge Listen", True, "Call Bridge Voice", "Call Bridge Speaker"))


if __name__ == "__main__":
    unittest.main()


class TestCudaLinux(unittest.TestCase):
    def test_precarica_le_librerie_di_pip_nell_ordine_giusto(self):
        import ctypes
        import os
        import site
        import tempfile
        from unittest import mock
        from vb import riconoscimento_whisper as rw
        with tempfile.TemporaryDirectory() as radice:
            for parte in ("cublas/lib/libcublas.so.12", "cublas/lib/libcublasLt.so.12", "cudnn/lib/libcudnn.so.9",
                          "cudnn/lib/libcudnn_ops.so.9"):
                os.makedirs(os.path.dirname(os.path.join(radice, "nvidia", parte)), exist_ok=True)
                open(os.path.join(radice, "nvidia", parte), "w").close()
            caricate = []
            with mock.patch.object(site, "getsitepackages", return_value=[radice]), \
                    mock.patch.object(site, "ENABLE_USER_SITE", False), \
                    mock.patch.object(ctypes, "CDLL", side_effect=lambda p, mode=0: caricate.append(os.path.basename(p))), \
                    mock.patch.object(rw, "_PRECARICATE", []):
                rw._precarica_librerie_cuda_linux()
        self.assertEqual(caricate, ["libcublasLt.so.12", "libcublas.so.12", "libcudnn.so.9", "libcudnn_ops.so.9"])

    def test_senza_librerie_non_succede_niente(self):
        import site
        import tempfile
        from unittest import mock
        from vb import riconoscimento_whisper as rw
        with tempfile.TemporaryDirectory() as vuota, \
                mock.patch.object(site, "getsitepackages", return_value=[vuota]), \
                mock.patch.object(site, "ENABLE_USER_SITE", False), mock.patch.object(rw, "_PRECARICATE", []):
            rw._precarica_librerie_cuda_linux()
            self.assertEqual(rw._PRECARICATE, [])


class TestInstallatoreLinux(unittest.TestCase):
    def test_file_che_copia_esistono(self):
        import re
        from pathlib import Path
        radice = Path(__file__).resolve().parent.parent
        script = (radice / "installatore" / "linux" / "installa.sh").read_text(encoding="utf-8")
        voci = re.search(r"for voce in (.*?); do", script, re.S).group(1).replace("\\\n", " ").split()
        for voce in voci:
            self.assertTrue((radice / voce).exists(), voce)
        self.assertIn("--require-hashes", script)
        self.assertIn("Terminal=false", script)   # niente console visibile

    def test_lock_linux_senza_pacchetti_di_windows(self):
        from pathlib import Path
        radice = Path(__file__).resolve().parent.parent
        testo = (radice / "requirements-linux.lock").read_text(encoding="utf-8")
        for nome in ("pywin32==", "comtypes==", "\nevdev=="):
            self.assertNotIn(nome, testo)
        # Stesse versioni di Windows per i pacchetti in comune.
        def versioni(t):
            return dict(r.split(" ")[0].split("==") for r in t.splitlines() if "==" in r and not r.startswith((" ", "#")))
        windows = versioni((radice / "requirements.lock").read_text(encoding="utf-8"))
        for nome, versione in versioni(testo).items():
            if nome in windows:
                self.assertEqual(versione, windows[nome], nome)


class TestProvaSulPC(unittest.TestCase):
    def test_lo_script_di_prova_si_carica(self):
        import importlib.util
        from pathlib import Path
        percorso = Path(__file__).resolve().parent.parent / "sviluppo" / "prova_linux.py"
        spec = importlib.util.spec_from_file_location("prova_linux", percorso)
        modulo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modulo)   # niente audio all'import: le prove partono solo da main()
        modulo.esito("prova", "OK", "x")
        self.assertEqual(modulo.ESITI[-1]["esito"], "OK")
