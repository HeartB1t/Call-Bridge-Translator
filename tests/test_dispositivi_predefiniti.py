"""Dispositivi predefiniti di Windows: rimessi dopo i driver VB-Audio, avviso se il PC suona nella call."""
import types
import unittest

from vb import dispositivi_predefiniti as dp


def disp(id_, nome):
    return types.SimpleNamespace(id=id_, name=nome)


def sc_finto(uscita, ingresso):
    return types.SimpleNamespace(default_speaker=lambda: uscita, default_microphone=lambda: ingresso)


CUFFIE = disp("{0.0.0}.cuffie", "Altoparlanti (Jabra Link 370)")
MIC = disp("{0.0.1}.mic", "Microfono (Jabra Link 370)")
CABLE_IN = disp("{0.0.0}.cable", "CABLE Input (VB-Audio Virtual Cable)")
CABLE_OUT = disp("{0.0.1}.cable", "CABLE Output (VB-Audio Virtual Cable)")


class TestRipristino(unittest.TestCase):
    def test_il_cavo_diventato_predefinito_torna_quello_di_prima(self):
        prima = dp.leggi(sc_finto(CUFFIE, MIC))
        dopo = dp.leggi(sc_finto(CABLE_IN, CABLE_OUT))
        rimessi_id = []
        nomi = dp.ripristina(prima, dopo, imposta=lambda i: rimessi_id.append(i) or True)
        self.assertEqual(rimessi_id, [CUFFIE.id, MIC.id])
        self.assertEqual(nomi, [CUFFIE.name, MIC.name])

    def test_niente_da_fare_se_non_e_cambiato_o_se_l_utente_aveva_scelto_un_cavo(self):
        prima = dp.leggi(sc_finto(CUFFIE, MIC))
        self.assertEqual(dp.da_ripristinare(prima, prima), [])
        scelto_cavo = dp.leggi(sc_finto(CABLE_IN, MIC))
        self.assertEqual(dp.da_ripristinare(scelto_cavo, dp.leggi(sc_finto(CABLE_IN, MIC))), [])
        # cambiato verso un dispositivo vero (non un cavo): scelta di Windows o dell'utente, non si tocca
        altre = disp("{0.0.0}.altre", "Altoparlanti (Realtek)")
        self.assertEqual(dp.da_ripristinare(prima, dp.leggi(sc_finto(altre, MIC))), [])

    def test_se_windows_rifiuta_non_si_dice_rimesso(self):
        prima, dopo = dp.leggi(sc_finto(CUFFIE, MIC)), dp.leggi(sc_finto(CABLE_IN, MIC))
        self.assertEqual(dp.ripristina(prima, dopo, imposta=lambda i: False), [])

    def test_lettura_senza_dispositivi_non_si_rompe(self):
        def nessuno():
            raise RuntimeError("0x80070490")
        f = dp.leggi(types.SimpleNamespace(default_speaker=nessuno, default_microphone=nessuno))
        self.assertEqual((f.uscita, f.ingresso), (None, None))

    def test_fuori_da_windows_non_imposta_niente(self):
        self.assertFalse(dp.imposta_predefinito("{0.0.0}.x"))


class TestAvviso(unittest.TestCase):
    def test_avviso_se_l_uscita_predefinita_e_il_microfono_virtuale(self):
        testo = dp.avviso_cavo_predefinito(CABLE_IN.name, sc_finto(CABLE_IN, MIC))
        self.assertIn("anche col Muto", testo)
        self.assertEqual(dp.avviso_cavo_predefinito(CABLE_IN.name, sc_finto(CUFFIE, MIC)), "")


if __name__ == "__main__":
    unittest.main()


class TestTrovaCavoConAltroNome(unittest.TestCase):
    def test_nome_predefinito_su_windows_che_lo_chiama_altoparlanti(self):
        from types import SimpleNamespace as D

        from vb.cattura_audio_windows import _trova
        uscite = [D(name="Altoparlanti (Realtek(R) Audio)"), D(name="Altoparlanti (VB-Audio Virtual Cable)"),
                  D(name="Altoparlanti (VB-Audio Hi-Fi Cable)")]
        self.assertEqual(_trova(uscite, "CABLE Input (VB-Audio Virtual Cable)").name,
                         "Altoparlanti (VB-Audio Virtual Cable)")
        self.assertEqual(_trova(uscite, "Hi-Fi Cable Input (VB-Audio Hi-Fi Cable)").name,
                         "Altoparlanti (VB-Audio Hi-Fi Cable)")
        self.assertIsNone(_trova(uscite, "Cuffie (Jabra)"))
