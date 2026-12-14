"""L'app vera (voice_bridge.py) che parte «su Linux»: i cavi si creano con pactl (finto) e l'audio riceve i nomi
dei cavi di Call Bridge Translator al posto di quelli di VB-Audio scritti nelle impostazioni."""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_integrazione_app as tia  # noqa: E402  (motori, audio e tasto finti; prepara Qt senza schermo)
from test_linux import PactlFinto  # noqa: E402

import voice_bridge  # noqa: E402
from vb import cavi_linux  # noqa: E402
from vb.barra_sottotitoli import BarraSottotitoli  # noqa: E402
from vb.impostazioni import Impostazioni  # noqa: E402
from vb.ponte_segnali_qt import PonteEventi  # noqa: E402


class Audio(tia.Audio):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.argomenti = a

    def riproduci_cuffie(self, audio, sr):
        pass


@pytest.mark.linux
class TestAvvioLinux(unittest.TestCase):
    def _avvia(self, imp, pactl, ambiente):
        motori = SimpleNamespace(riconoscitore=tia.STT(), traduttore=tia.Traduttore(), sintesi=tia.Sintesi(),
                                 sintesi_riserva=None, mascheratore=None, avvisi=[])
        Audio.istanze.clear()
        for p in (mock.patch("vb.fabbrica_motori.costruisci", return_value=motori),
                  mock.patch("vb.cattura_audio_windows.AudioWindows", Audio),
                  mock.patch("vb.tasto_windows_registerhotkey.crea_tasto", tia.Tasto),
                  mock.patch.object(cavi_linux, "serve", lambda: True),
                  mock.patch.object(cavi_linux, "disponibile", lambda: True),
                  mock.patch.object(cavi_linux, "_esegui", pactl),
                  mock.patch.dict(os.environ, ambiente)):
            p.start()
            self.addCleanup(p.stop)
        self.ponte = PonteEventi()
        self.barra = BarraSottotitoli(Impostazioni(), self.ponte)
        self.barra.show()
        self.ctrl = voice_bridge.Controllore(self.ponte)
        self.addCleanup(self.ctrl.ferma)
        self.addCleanup(self.barra.close)
        self.ctrl.avvia(imp)
        self.assertTrue(tia.attendi(lambda: self.ctrl.pipeline is not None and self.barra.fase == "pronto"))
        return Audio.istanze[-1]

    def test_interprete_con_i_nomi_di_windows_parte_coi_cavi_di_call_bridge(self):
        pactl = PactlFinto()
        imp = Impostazioni(modalita_interprete=True)   # nomi di serie: «CABLE Input …», «Hi-Fi Cable Output …»
        audio = self._avvia(imp, pactl, {"XDG_SESSION_TYPE": "x11", "WAYLAND_DISPLAY": ""})
        self.assertEqual(audio.argomenti[2:4], (cavi_linux.NOME_VOCE, cavi_linux.NOME_ASCOLTO))
        self.assertTrue(all(cavi_linux.stato(pactl).values()))
        self.assertEqual(imp.microfono_virtuale, "CABLE Input (VB-Audio Virtual Cable)")   # impostazioni non toccate

    def test_wayland_lo_dice_sulla_barra(self):
        self._avvia(Impostazioni(), PactlFinto(), {"XDG_SESSION_TYPE": "wayland"})
        self.assertTrue(tia.attendi(lambda: "Wayland" in self.barra.riga_avviso.testo.text()))


if __name__ == "__main__":
    unittest.main()
