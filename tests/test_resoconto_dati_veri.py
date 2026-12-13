"""Con «Proteggi IP, hostname, utenti e mail» acceso e un traduttore cloud, il testo esce mascherato ([IP1]...),
ma nelle trascrizioni e nel resoconto della call devono restare i dati VERI (domanda del 13 dic)."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from test_pipeline_streaming import Registro, SintesiFinta, attendi  # noqa: E402

from vb.impostazioni import Impostazioni  # noqa: E402
from vb.mascheramento_dati_sensibili import MascheratoreDati  # noqa: E402
from vb.pipeline_traduzione_live import PipelineVoiceBridge  # noqa: E402
from vb.registro_trascrizioni import RegistroTrascrizioni  # noqa: E402
from vb.resoconto_call import RegistroResoconti  # noqa: E402
from vb.riconoscimento_whisper import Trascrizione  # noqa: E402
from vb.segmentatore_vad import FREQ  # noqa: E402

FRASE = "The server 10.1.2.3 and admin@example.com are down."


class STT:
    def trascrivi(self, audio, lingua=None, **opzioni):
        return Trascrizione(FRASE, "en")


class TraduttoreCloudFinto:
    """Come un servizio cloud: riceve il testo mascherato e risponde coi segnaposto al loro posto."""
    cloud = True

    def __init__(self):
        self.ricevuto = []

    def traduci_stream(self, testo, da, a):
        self.ricevuto.append(testo)
        yield testo.replace("The server", "Il server").replace("are down.", "sono giù.")


class TestDatiVeriNeiFile(unittest.TestCase):
    def test_trascrizioni_e_resoconto_coi_dati_veri(self):
        cartella = Path(tempfile.mkdtemp())
        trad = TraduttoreCloudFinto()
        resoconti = RegistroResoconti(cartella / "resoconti", sorveglia=False)
        p = PipelineVoiceBridge(Impostazioni(solo_locale=False, salva_trascrizioni=True), STT(), trad,
                                SintesiFinta(), lambda a, s: None, mascheratore=MascheratoreDati(),
                                eventi=Registro(), resoconto=resoconti)
        self.addCleanup(p.chiudi)
        p.trascrizioni = RegistroTrascrizioni(cartella / "trascrizioni")
        p._q_loro.put(("finale", np.full(2 * FREQ, 0.05, np.float32), time.monotonic()))
        self.assertTrue(attendi(lambda: any((cartella / "trascrizioni").glob("*.txt"))
                                and any((cartella / "resoconti").glob("*.md"))))
        time.sleep(0.1)
        self.assertNotIn("10.1.2.3", trad.ricevuto[0], "verso il cloud il dato parte mascherato")
        for file in [*(cartella / "trascrizioni").glob("*.txt"), *(cartella / "resoconti").glob("*.md")]:
            testo = file.read_text(encoding="utf-8")
            self.assertIn("Il server 10.1.2.3", testo, file.name)
            self.assertIn("admin@example.com", testo, file.name)
            self.assertNotIn("[IP", testo, file.name)
            self.assertNotIn("[EMAIL", testo, file.name)


if __name__ == "__main__":
    unittest.main()
