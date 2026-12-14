"""Passaggio dei nomi interni da VoiceBridge a CallBridge (1.11.0): niente deve andare perso."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from vb import migrazione_nome as mn

RADICE = Path(__file__).resolve().parents[1]


class PortachiaviFinto:
    def __init__(self, voci=None, rompi_scrittura=False, scrittura_sbagliata=False):
        self.voci = dict(voci or {})
        self.rompi_scrittura, self.scrittura_sbagliata = rompi_scrittura, scrittura_sbagliata

    def get_password(self, servizio, nome):
        return self.voci.get((servizio, nome))

    def set_password(self, servizio, nome, valore):
        if self.rompi_scrittura:
            raise RuntimeError("Credential Manager non raggiungibile")
        self.voci[(servizio, nome)] = valore[:-1] if self.scrittura_sbagliata else valore

    def delete_password(self, servizio, nome):
        self.voci.pop((servizio, nome), None)


class CassafortiWindowsFinta:
    """Come keyring su Windows (WinVaultKeyring): una voce «Servizio» con l'ultimo utente salvato; salvando un altro
    utente (o lo stesso di nuovo) il precedente viene RICOPIATO in «utente@Servizio». Così una chiave salvata due
    volte compare due volte nel Credential Manager («elevenlabs@VoiceBridge» e «VoiceBridge»)."""

    def __init__(self):
        self.voci = {}   # destinazione -> (utente, valore)

    def get_password(self, servizio, utente):
        v = self.voci.get(servizio)
        if not v or v[0] != utente:
            v = self.voci.get(f"{utente}@{servizio}")
        return v and v[1]

    def set_password(self, servizio, utente, valore):
        if servizio in self.voci:
            vecchio = self.voci[servizio]
            self.voci[f"{vecchio[0]}@{servizio}"] = vecchio
        self.voci[servizio] = (utente, valore)

    def delete_password(self, servizio, utente):
        for d in (servizio, f"{utente}@{servizio}"):
            if d in self.voci and self.voci[d][0] == utente:
                del self.voci[d]


class TestChiaviComeSuWindows(unittest.TestCase):
    """Prova 1.11.0 sul PC: prima «elevenlabs@VoiceBridge» e «VoiceBridge», dopo solo «CallBridge»."""

    def test_chiave_salvata_due_volte_resta_una_e_la_piu_recente(self):
        kr = CassafortiWindowsFinta()
        kr.set_password("VoiceBridge", "elevenlabs", "chiave-vecchia")
        kr.set_password("VoiceBridge", "elevenlabs", "chiave-nuova")
        self.assertEqual(sorted(kr.voci), ["VoiceBridge", "elevenlabs@VoiceBridge"])
        self.assertEqual(mn.migra_chiavi(keyring_mod=kr), [])
        self.assertEqual(kr.voci, {"CallBridge": ("elevenlabs", "chiave-nuova")})

    def test_due_chiavi_diverse_restano_tutte_e_due(self):
        kr = CassafortiWindowsFinta()
        kr.set_password("VoiceBridge", "elevenlabs", "chiave-el")
        kr.set_password("VoiceBridge", "anthropic", "chiave-an")
        self.assertEqual(mn.migra_chiavi(keyring_mod=kr), [])
        self.assertEqual(kr.get_password("CallBridge", "elevenlabs"), "chiave-el")
        self.assertEqual(kr.get_password("CallBridge", "anthropic"), "chiave-an")
        self.assertFalse([d for d in kr.voci if "VoiceBridge" in d])


class TestSalvataggioChiave(unittest.TestCase):
    def test_chiave_sostituita_non_lascia_la_vecchia_nel_credential_manager(self):
        import sys
        import types

        from vb import chiavi_api_sicure as cas
        kr = CassafortiWindowsFinta()

        class NonTrovata(Exception):
            pass

        def cancella(servizio, utente):
            prima = dict(kr.voci)
            kr.delete_password(servizio, utente)
            if kr.voci == prima:
                raise NonTrovata(servizio)
        finto = types.SimpleNamespace(get_password=kr.get_password, set_password=kr.set_password,
                                      delete_password=cancella, errors=types.SimpleNamespace(PasswordDeleteError=NonTrovata))
        with mock.patch.dict(sys.modules, {"keyring": finto}):
            self.assertTrue(cas.imposta_chiave("elevenlabs", "chiave-revocata"))
            self.assertTrue(cas.imposta_chiave("elevenlabs", "chiave-nuova"))
            self.assertEqual(kr.voci, {"CallBridge": ("elevenlabs", "chiave-nuova")})
            self.assertTrue(cas.imposta_chiave("elevenlabs", ""))
            self.assertEqual(kr.voci, {})


class TestCartelle(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.addCleanup(self._t.cleanup)
        self.base = Path(self._t.name)
        mn._FATTA.clear()
        self.addCleanup(mn._FATTA.clear)

    def vecchia_con_dati(self):
        v = self.base / "VoiceBridge"
        (v / "voci").mkdir(parents=True)
        (v / "modelli").mkdir()
        (v / "voci" / "it.onnx").write_bytes(b"voce")
        (v / "modelli" / "grande.bin").write_bytes(b"x" * 1000)
        (v / "glossario.txt").write_text("Splunk\n", encoding="utf-8")
        imp = {"voce_piper_it": str(v / "voci" / "it.onnx"), "voci_piper": {"fr": str(v / "voci" / "fr.onnx")},
               "microfono": "Microfono (USB)"}
        (v / "impostazioni.json").write_text(json.dumps(imp), encoding="utf-8")
        return v

    def test_sposta_tutto_e_corregge_i_percorsi(self):
        v = self.vecchia_con_dati()
        inode = (v / "modelli" / "grande.bin").stat().st_ino
        e = mn.migra_cartella(self.base)
        n = self.base / "CallBridge"
        self.assertEqual(e.cartella, n)
        self.assertTrue(e.spostata)
        self.assertEqual(e.problemi, [])
        self.assertFalse(v.exists())
        self.assertEqual((n / "modelli" / "grande.bin").stat().st_ino, inode, "rinominata, non copiata")
        imp = json.loads((n / "impostazioni.json").read_text(encoding="utf-8"))
        self.assertEqual(imp["voce_piper_it"], str(n / "voci" / "it.onnx"))
        self.assertEqual(imp["voci_piper"]["fr"], str(n / "voci" / "fr.onnx"))
        self.assertEqual(imp["microfono"], "Microfono (USB)")
        self.assertTrue((n / mn.NOTA).exists())

    def test_niente_da_spostare(self):
        e = mn.migra_cartella(self.base)
        self.assertEqual(e.cartella, self.base / "CallBridge")
        self.assertFalse(e.spostata)

    def test_cartella_nuova_gia_presente_si_uniscono_e_la_nuova_vince(self):
        self.vecchia_con_dati()
        n = self.base / "CallBridge"
        n.mkdir()
        (n / "glossario.txt").write_text("nuovo\n", encoding="utf-8")
        e = mn.migra_cartella(self.base)
        self.assertEqual(e.cartella, n)
        self.assertEqual((n / "glossario.txt").read_text(encoding="utf-8"), "nuovo\n")
        self.assertTrue((n / "modelli" / "grande.bin").exists())
        self.assertTrue((n / "impostazioni.json").exists())
        self.assertEqual(e.problemi, [])

    def test_se_non_riesce_resta_sulla_vecchia_e_lo_dice(self):
        v = self.vecchia_con_dati()
        with mock.patch("vb.migrazione_nome.os.rename", side_effect=PermissionError("in uso")):
            with mock.patch.dict(os.environ, {"APPDATA": str(self.base)}):
                c = mn.cartella("APPDATA", self.base)
        self.assertEqual(c, v)
        self.assertTrue((v / "impostazioni.json").exists(), "i dati restano dove funzionano")
        self.assertIn("niente è perso", mn.avviso_per_utente())
        self.assertTrue(any("problema" in r for r in mn.riepilogo()))

    def test_cartella_vicina_col_nome_simile_non_si_tocca(self):
        v = self.vecchia_con_dati()
        vicina = str(self.base / "VoiceBridge-backup" / "it.onnx")
        imp = json.loads((v / "impostazioni.json").read_text(encoding="utf-8"))
        imp["voce_piper_it"] = vicina
        (v / "impostazioni.json").write_text(json.dumps(imp), encoding="utf-8")
        mn.migra_cartella(self.base)
        imp = json.loads((self.base / "CallBridge" / "impostazioni.json").read_text(encoding="utf-8"))
        self.assertEqual(imp["voce_piper_it"], vicina)
        self.assertEqual(imp["voci_piper"]["fr"], str(self.base / "CallBridge" / "voci" / "fr.onnx"))

    def test_unione_fallita_a_meta_riporta_indietro_tutto(self):
        v = self.vecchia_con_dati()
        n = self.base / "CallBridge"
        n.mkdir()
        (n / "installazione.log").write_text("setup\n", encoding="utf-8")
        vero = os.rename

        def rename(a, b):
            if Path(a).name == "voci":
                raise PermissionError("in uso")
            return vero(a, b)
        with mock.patch("vb.migrazione_nome.os.rename", side_effect=rename):
            e = mn.migra_cartella(self.base)
        self.assertEqual(e.cartella, v)
        self.assertFalse(e.spostata)
        for nome in ("impostazioni.json", "glossario.txt", "modelli", "voci"):
            self.assertTrue((v / nome).exists(), nome)
            self.assertFalse((n / nome).exists(), nome)
        imp = json.loads((v / "impostazioni.json").read_text(encoding="utf-8"))
        self.assertEqual(imp["voce_piper_it"], str(v / "voci" / "it.onnx"))
        # al giro dopo, senza blocchi, va tutto
        e = mn.migra_cartella(self.base)
        self.assertEqual((e.cartella, e.problemi), (n, []))
        self.assertTrue((n / "voci" / "it.onnx").exists())

    def test_correzione_percorsi_fallita_riporta_indietro_la_cartella(self):
        v = self.vecchia_con_dati()
        with mock.patch("vb.migrazione_nome.riscrivi_percorsi_impostazioni", side_effect=OSError("disco")):
            e = mn.migra_cartella(self.base)
        self.assertEqual(e.cartella, v)
        self.assertTrue((v / "voci" / "it.onnx").exists())
        self.assertFalse((self.base / "CallBridge").exists())
        self.assertTrue(e.problemi)

    def test_correzione_percorsi_rimasta_indietro_si_ritenta(self):
        v = self.vecchia_con_dati()
        n = self.base / "CallBridge"
        os.rename(v, n)   # come se la cartella fosse passata ma i percorsi no
        e = mn.migra_cartella(self.base)
        self.assertEqual((e.cartella, e.problemi), (n, []))
        imp = json.loads((n / "impostazioni.json").read_text(encoding="utf-8"))
        self.assertEqual(imp["voce_piper_it"], str(n / "voci" / "it.onnx"))

    def test_impostazioni_le_trova_dopo_lo_spostamento(self):
        self.vecchia_con_dati()
        from vb import impostazioni as imp_mod
        with mock.patch.dict(os.environ, {"APPDATA": str(self.base)}):
            imp = imp_mod.carica()
            self.assertEqual(imp_mod.cartella_dati(), self.base / "CallBridge")
        self.assertEqual(imp.voce_piper_it, str(self.base / "CallBridge" / "voci" / "it.onnx"))

    def test_strada_di_ritorno(self):
        self.vecchia_con_dati()
        mn.migra_cartella(self.base)
        e = mn.migra_cartella(self.base, da=mn.NUOVO, a=mn.VECCHIO)
        v = self.base / "VoiceBridge"
        self.assertEqual(e.cartella, v)
        imp = json.loads((v / "impostazioni.json").read_text(encoding="utf-8"))
        self.assertEqual(imp["voce_piper_it"], str(v / "voci" / "it.onnx"))
        self.assertFalse((self.base / "CallBridge").exists())


class TestChiavi(unittest.TestCase):
    def test_copiata_riletta_e_poi_tolta(self):
        kr = PortachiaviFinto({("VoiceBridge", "elevenlabs"): "sk_abc", ("VoiceBridge", "anthropic"): "sk-ant-x"})
        self.assertEqual(mn.migra_chiavi(keyring_mod=kr), [])
        self.assertEqual(kr.voci, {("CallBridge", "elevenlabs"): "sk_abc", ("CallBridge", "anthropic"): "sk-ant-x"})

    def test_gia_presente_col_nome_nuovo_vince_la_nuova(self):
        kr = PortachiaviFinto({("VoiceBridge", "elevenlabs"): "vecchia", ("CallBridge", "elevenlabs"): "nuova"})
        mn.migra_chiavi(keyring_mod=kr)
        self.assertEqual(kr.voci, {("CallBridge", "elevenlabs"): "nuova"})

    def test_se_la_copia_non_torna_la_vecchia_resta(self):
        for kr in (PortachiaviFinto({("VoiceBridge", "elevenlabs"): "sk_abc"}, rompi_scrittura=True),
                   PortachiaviFinto({("VoiceBridge", "elevenlabs"): "sk_abc"}, scrittura_sbagliata=True)):
            problemi = mn.migra_chiavi(keyring_mod=kr)
            self.assertEqual(kr.voci[("VoiceBridge", "elevenlabs")], "sk_abc")
            self.assertTrue(problemi)
            self.assertFalse(any("sk_abc" in p for p in problemi), "mai la chiave nei messaggi")

    def test_lettura_trova_anche_la_chiave_col_nome_vecchio(self):
        import sys
        from vb import chiavi_api_sicure as ch
        kr = PortachiaviFinto({("VoiceBridge", "elevenlabs"): "sk_abc"})
        with mock.patch.dict(sys.modules, {"keyring": kr}):
            self.assertEqual(ch.leggi_chiave("elevenlabs"), "sk_abc")

    def test_indietro_riporta_le_chiavi(self):
        kr = PortachiaviFinto({("CallBridge", "elevenlabs"): "sk_abc"})
        mn.migra_chiavi(da=mn.NUOVO, a=mn.VECCHIO, keyring_mod=kr)
        self.assertEqual(kr.voci, {("VoiceBridge", "elevenlabs"): "sk_abc"})


class TestSetupEFirewall(unittest.TestCase):
    def test_setup_sposta_il_programma_e_toglie_le_chiavi_vecchie(self):
        nsi = (RADICE / "installatore" / "VoiceBridge.nsi").read_text(encoding="utf-8")
        self.assertIn('InstallDir "$LOCALAPPDATA\\Programs\\CallBridge"', nsi)
        self.assertIn('Rename "$VecchiaCartella" "$INSTDIR"', nsi)
        self.assertIn('DeleteRegKey HKCU "${CHIAVE_DISINSTALLA_VECCHIA}"', nsi)
        self.assertIn('DeleteRegKey HKCU "Software\\VoiceBridge"', nsi)
        # Se lo spostamento non riesce si resta nella cartella di prima.
        self.assertIn('StrCpy $INSTDIR "$VecchiaCartella"', nsi)

    def test_regola_firewall_col_nome_nuovo_e_vecchia_tolta(self):
        ps = (RADICE / "installatore" / "regole_firewall_voicebridge.ps1").read_text(encoding="utf-8-sig")
        self.assertIn('$Nome = "Call Bridge - blocco uscita non locale"', ps)
        self.assertIn('$NomeVecchio = "VoiceBridge - blocco uscita non locale"', ps)
        self.assertEqual(ps.count("foreach ($N in $Nomi)"), 3)
        comune = (RADICE / "installatore" / "comune.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("Regola-Con-Nome $NomeRegolaFirewallVecchio", comune)


if __name__ == "__main__":
    unittest.main()
