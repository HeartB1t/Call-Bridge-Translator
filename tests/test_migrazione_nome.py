"""Passaggio dei nomi interni a CallBridgeTranslator (2.0.0), da «CallBridge» (1.11-1.13) e da «VoiceBridge»
(fino alla 1.10): niente deve andare perso, né impostazioni, né glossario, né voci, né campione della voce clonata,
né chiavi API."""
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from vb import migrazione_nome as mn

RADICE = Path(__file__).resolve().parents[1]
NUOVO = "CallBridgeTranslator"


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
    volte compare due volte nel Credential Manager («elevenlabs@CallBridge» e «CallBridge»)."""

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


class TestNomi(unittest.TestCase):
    def test_nome_nuovo_e_nomi_di_prima_dal_piu_recente(self):
        self.assertEqual(mn.NUOVO, NUOVO)
        self.assertEqual(mn.VECCHI, ("CallBridge", "VoiceBridge"))
        self.assertEqual(mn.VECCHIO, "CallBridge", "--indietro riporta alla 1.13.8")
        self.assertEqual(set(mn.SERVIZI_CHIAVI), {"anthropic", "elevenlabs", "openai", "deepl", "google"})

    def test_entropia_del_campione_voce_non_cambia(self):
        from vb import protezione_dpapi
        self.assertEqual(protezione_dpapi.ENTROPIA, b"VoiceBridge/campione-voce/v1",
                         "cambiarla renderebbe illeggibile il campione della voce clonata già cifrato")


class TestChiaviComeSuWindows(unittest.TestCase):
    def test_chiave_salvata_due_volte_resta_una_e_la_piu_recente(self):
        kr = CassafortiWindowsFinta()
        kr.set_password("CallBridge", "elevenlabs", "chiave-vecchia")
        kr.set_password("CallBridge", "elevenlabs", "chiave-nuova")
        self.assertEqual(sorted(kr.voci), ["CallBridge", "elevenlabs@CallBridge"])
        self.assertEqual(mn.migra_tutte_le_chiavi(keyring_mod=kr), [])
        self.assertEqual(kr.voci, {NUOVO: ("elevenlabs", "chiave-nuova")})

    def test_due_chiavi_diverse_restano_tutte_e_due(self):
        kr = CassafortiWindowsFinta()
        kr.set_password("CallBridge", "elevenlabs", "chiave-el")
        kr.set_password("CallBridge", "anthropic", "chiave-an")
        self.assertEqual(mn.migra_tutte_le_chiavi(keyring_mod=kr), [])
        self.assertEqual(kr.get_password(NUOVO, "elevenlabs"), "chiave-el")
        self.assertEqual(kr.get_password(NUOVO, "anthropic"), "chiave-an")
        self.assertFalse([d for d in kr.voci if d.endswith("CallBridge")])


class TestSalvataggioChiave(unittest.TestCase):
    def _finto(self, kr):
        class NonTrovata(Exception):
            pass

        def cancella(servizio, utente):
            prima = dict(kr.voci)
            kr.delete_password(servizio, utente)
            if kr.voci == prima:
                raise NonTrovata(servizio)
        return types.SimpleNamespace(get_password=kr.get_password, set_password=kr.set_password,
                                     delete_password=cancella, errors=types.SimpleNamespace(PasswordDeleteError=NonTrovata))

    def test_chiave_sostituita_non_lascia_la_vecchia_nel_credential_manager(self):
        from vb import chiavi_api_sicure as cas
        kr = CassafortiWindowsFinta()
        with mock.patch.dict(sys.modules, {"keyring": self._finto(kr)}):
            self.assertTrue(cas.imposta_chiave("elevenlabs", "chiave-revocata"))
            self.assertTrue(cas.imposta_chiave("elevenlabs", "chiave-nuova"))
            self.assertEqual(kr.voci, {NUOVO: ("elevenlabs", "chiave-nuova")})
            self.assertTrue(cas.imposta_chiave("elevenlabs", ""))
            self.assertEqual(kr.voci, {})

    def test_salvando_si_tolgono_anche_le_copie_coi_nomi_di_prima(self):
        from vb import chiavi_api_sicure as cas
        kr = CassafortiWindowsFinta()
        kr.set_password("CallBridge", "elevenlabs", "vecchia-1")
        kr.set_password("VoiceBridge", "elevenlabs", "vecchia-2")
        with mock.patch.dict(sys.modules, {"keyring": self._finto(kr)}):
            self.assertTrue(cas.imposta_chiave("elevenlabs", "nuova"))
        self.assertEqual(kr.voci, {NUOVO: ("elevenlabs", "nuova")})


class TestCartelle(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.addCleanup(self._t.cleanup)
        self.base = Path(self._t.name)
        self.nuova = self.base / NUOVO
        mn._FATTA.clear()
        self.addCleanup(mn._FATTA.clear)

    def con_dati(self, nome="CallBridge", glossario="Splunk\nSIEM\n"):
        """Come sul PC di chi aggiorna: impostazioni, glossario, voci, un modello grande, il campione cifrato."""
        v = self.base / nome
        (v / "voci").mkdir(parents=True)
        (v / "modelli").mkdir()
        (v / "voci" / "it.onnx").write_bytes(b"voce")
        (v / "modelli" / "grande.bin").write_bytes(b"x" * 1000)
        (v / "glossario.txt").write_text(glossario, encoding="utf-8")
        (v / "campione_voce.dpapi").write_bytes(b"\x01\x02cifrato\xff")
        imp = {"voce_piper_it": str(v / "voci" / "it.onnx"), "voci_piper": {"fr": str(v / "voci" / "fr.onnx")},
               "microfono": "Microfono (USB)", "motore_voce": "clone_cloud",
               "campione_voce": str(v / "campione_voce.dpapi")}
        (v / "impostazioni.json").write_text(json.dumps(imp), encoding="utf-8")
        return v

    def impostazioni(self, cartella):
        return json.loads((cartella / "impostazioni.json").read_text(encoding="utf-8"))

    def test_da_callbridge_sposta_tutto_e_corregge_i_percorsi(self):
        v = self.con_dati("CallBridge")
        inode = (v / "modelli" / "grande.bin").stat().st_ino
        e = mn.migra_base(self.base)
        n = self.nuova
        self.assertEqual((e.cartella, e.spostata, e.problemi), (n, True, []))
        self.assertFalse(v.exists())
        self.assertEqual((n / "modelli" / "grande.bin").stat().st_ino, inode, "rinominata, non copiata")
        imp = self.impostazioni(n)
        self.assertEqual(imp["voce_piper_it"], str(n / "voci" / "it.onnx"))
        self.assertEqual(imp["voci_piper"]["fr"], str(n / "voci" / "fr.onnx"))
        self.assertEqual(imp["campione_voce"], str(n / "campione_voce.dpapi"))
        self.assertEqual((imp["microfono"], imp["motore_voce"]), ("Microfono (USB)", "clone_cloud"))
        self.assertEqual((n / "campione_voce.dpapi").read_bytes(), b"\x01\x02cifrato\xff", "campione intatto")
        self.assertEqual((n / "glossario.txt").read_text(encoding="utf-8"), "Splunk\nSIEM\n")
        self.assertTrue((n / mn.NOTA).exists())

    def test_da_voicebridge_sposta_tutto(self):
        v = self.con_dati("VoiceBridge")
        e = mn.migra_base(self.base)
        self.assertEqual((e.cartella, e.spostata, e.problemi), (self.nuova, True, []))
        self.assertFalse(v.exists())
        self.assertEqual(self.impostazioni(self.nuova)["voce_piper_it"], str(self.nuova / "voci" / "it.onnx"))

    def test_callbridge_e_voicebridge_insieme_vince_il_piu_recente(self):
        # Dopo la 1.11 «VoiceBridge» poteva restare con i soli doppioni: non deve prendere il posto dei dati veri.
        self.con_dati("VoiceBridge", glossario="vecchio\n")
        (self.base / "VoiceBridge" / "solo_li.txt").write_text("x", encoding="utf-8")
        self.con_dati("CallBridge", glossario="recente\n")
        e = mn.migra_base(self.base)
        self.assertEqual((e.cartella, e.problemi), (self.nuova, []))
        self.assertEqual((self.nuova / "glossario.txt").read_text(encoding="utf-8"), "recente\n")
        self.assertEqual(self.impostazioni(self.nuova)["voce_piper_it"], str(self.nuova / "voci" / "it.onnx"))
        self.assertTrue((self.nuova / "solo_li.txt").exists(), "ciò che c'era solo nella più vecchia arriva")
        self.assertFalse((self.base / "CallBridge").exists())

    def test_niente_da_spostare(self):
        e = mn.migra_base(self.base)
        self.assertEqual((e.cartella, e.spostata, e.problemi), (self.nuova, False, []))

    def test_gia_spostata_non_tocca_niente(self):
        self.con_dati("CallBridge")
        mn.migra_base(self.base)
        prima = self.impostazioni(self.nuova)
        e = mn.migra_base(self.base)
        self.assertEqual((e.cartella, e.spostata, e.problemi), (self.nuova, False, []))
        self.assertEqual(self.impostazioni(self.nuova), prima)

    def test_cartella_nuova_gia_presente_si_uniscono_e_la_nuova_vince(self):
        # %LOCALAPPDATA%: il setup può aver già scritto il suo registro nella cartella nuova.
        self.con_dati("CallBridge")
        self.nuova.mkdir()
        (self.nuova / "installazione.log").write_text("setup nuovo\n", encoding="utf-8")
        (self.base / "CallBridge" / "installazione.log").write_text("setup vecchio\n", encoding="utf-8")
        e = mn.migra_base(self.base)
        self.assertEqual((e.cartella, e.problemi), (self.nuova, []))
        self.assertEqual((self.nuova / "installazione.log").read_text(encoding="utf-8"), "setup nuovo\n")
        self.assertTrue((self.nuova / "modelli" / "grande.bin").exists())
        self.assertTrue((self.nuova / "impostazioni.json").exists())

    def test_se_non_riesce_resta_sulla_cartella_di_prima_e_lo_dice(self):
        v = self.con_dati("CallBridge")
        with mock.patch("vb.migrazione_nome.os.rename", side_effect=PermissionError("in uso")):
            with mock.patch.dict(os.environ, {"APPDATA": str(self.base)}):
                c = mn.cartella("APPDATA", self.base)
        self.assertEqual(c, v)
        self.assertTrue((v / "impostazioni.json").exists(), "i dati restano dove funzionano")
        self.assertEqual(self.impostazioni(v)["voce_piper_it"], str(v / "voci" / "it.onnx"))
        self.assertIn("niente è perso", mn.avviso_per_utente())
        self.assertTrue(any("problema" in r for r in mn.riepilogo()))

    def test_unione_fallita_a_meta_riporta_indietro_tutto(self):
        v = self.con_dati("CallBridge")
        self.nuova.mkdir()
        (self.nuova / "installazione.log").write_text("setup\n", encoding="utf-8")
        vero = os.rename

        def rename(a, b):
            if Path(a).name == "voci":
                raise PermissionError("in uso")
            return vero(a, b)
        with mock.patch("vb.migrazione_nome.os.rename", side_effect=rename):
            e = mn.migra_base(self.base)
        self.assertEqual((e.cartella, e.spostata), (v, False))
        for nome in ("impostazioni.json", "glossario.txt", "modelli", "voci", "campione_voce.dpapi"):
            self.assertTrue((v / nome).exists(), nome)
            self.assertFalse((self.nuova / nome).exists(), nome)
        self.assertEqual(self.impostazioni(v)["voce_piper_it"], str(v / "voci" / "it.onnx"))
        # al giro dopo, senza blocchi, va tutto
        mn._FATTA.clear()
        e = mn.migra_base(self.base)
        self.assertEqual((e.cartella, e.problemi), (self.nuova, []))
        self.assertTrue((self.nuova / "voci" / "it.onnx").exists())

    def test_correzione_percorsi_fallita_riporta_indietro_la_cartella(self):
        v = self.con_dati("CallBridge")
        with mock.patch("vb.migrazione_nome.riscrivi_percorsi_impostazioni", side_effect=OSError("disco")):
            e = mn.migra_base(self.base)
        self.assertEqual(e.cartella, v)
        self.assertTrue((v / "voci" / "it.onnx").exists())
        self.assertFalse(self.nuova.exists())
        self.assertTrue(e.problemi)

    def test_cartella_piu_vecchia_che_non_si_sposta_non_ferma_i_dati_recenti(self):
        self.con_dati("CallBridge")
        vecchia = self.base / "VoiceBridge"
        vecchia.mkdir()
        (vecchia / "solo_li.txt").write_text("x", encoding="utf-8")
        vero = os.rename

        def rename(a, b):
            if Path(a).name == "solo_li.txt":
                raise PermissionError("in uso")
            return vero(a, b)
        with mock.patch("vb.migrazione_nome.os.rename", side_effect=rename):
            e = mn.migra_base(self.base)
        self.assertEqual(e.cartella, self.nuova)
        self.assertTrue(e.problemi)
        self.assertTrue((self.nuova / "impostazioni.json").exists())
        self.assertTrue((vecchia / "solo_li.txt").exists())

    def test_percorsi_rimasti_col_nome_di_prima_si_correggono(self):
        v = self.con_dati("VoiceBridge")
        os.rename(v, self.nuova)   # come se la cartella fosse passata ma i percorsi no
        e = mn.migra_base(self.base)
        self.assertEqual((e.cartella, e.problemi), (self.nuova, []))
        self.assertEqual(self.impostazioni(self.nuova)["voce_piper_it"], str(self.nuova / "voci" / "it.onnx"))

    def test_cartella_vicina_col_nome_simile_non_si_tocca(self):
        v = self.con_dati("CallBridge")
        vicina = str(self.base / "CallBridge-backup" / "it.onnx")
        imp = self.impostazioni(v)
        imp["voce_piper_it"] = vicina
        (v / "impostazioni.json").write_text(json.dumps(imp), encoding="utf-8")
        mn.migra_base(self.base)
        imp = self.impostazioni(self.nuova)
        self.assertEqual(imp["voce_piper_it"], vicina)
        self.assertEqual(imp["voci_piper"]["fr"], str(self.nuova / "voci" / "fr.onnx"))

    def test_impostazioni_e_glossario_li_trova_dopo_lo_spostamento(self):
        self.con_dati("CallBridge", glossario="# Glossario di Call Bridge, versione generale.\nSplunk\n")
        from vb import impostazioni as imp_mod
        with mock.patch.dict(os.environ, {"APPDATA": str(self.base)}):
            imp = imp_mod.carica()
            self.assertEqual(imp_mod.cartella_dati(), self.nuova)
            glossario = imp_mod.percorso_glossario()
        self.assertEqual(imp.voce_piper_it, str(self.nuova / "voci" / "it.onnx"))
        self.assertEqual(imp.microfono, "Microfono (USB)")
        self.assertEqual(glossario, self.nuova / "glossario.txt")
        imp_mod.aggiorna_glossario(glossario)
        self.assertEqual(glossario.read_text(encoding="utf-8"), "# Glossario di Call Bridge, versione generale.\nSplunk\n",
                         "il glossario generale col nome di prima non riceve le aggiunte del settore")

    def test_strada_di_ritorno_verso_la_1_13(self):
        self.con_dati("CallBridge")
        locale = self.base / "locale"
        locale.mkdir()
        mn.migra_base(self.base)
        kr = PortachiaviFinto({(NUOVO, "elevenlabs"): "sk_abc"})
        with mock.patch.dict(os.environ, {"APPDATA": str(self.base), "LOCALAPPDATA": str(locale)}), \
                mock.patch.dict(sys.modules, {"keyring": kr}):
            self.assertEqual(mn.indietro(), [])
        v = self.base / "CallBridge"
        self.assertFalse(self.nuova.exists())
        self.assertEqual(self.impostazioni(v)["voce_piper_it"], str(v / "voci" / "it.onnx"))
        self.assertEqual(kr.voci, {("CallBridge", "elevenlabs"): "sk_abc"})


class TestChiavi(unittest.TestCase):
    def test_da_callbridge_tutte_le_chiavi_copiate_rilette_e_poi_tolte(self):
        vecchie = {("CallBridge", s): f"chiave-{s}" for s in ("anthropic", "elevenlabs", "openai", "deepl", "google")}
        kr = PortachiaviFinto(vecchie)
        self.assertEqual(mn.migra_tutte_le_chiavi(keyring_mod=kr), [])
        self.assertEqual(kr.voci, {(NUOVO, s): v for (_, s), v in vecchie.items()})

    def test_da_voicebridge(self):
        kr = PortachiaviFinto({("VoiceBridge", "elevenlabs"): "sk_abc", ("VoiceBridge", "anthropic"): "sk-ant-x"})
        self.assertEqual(mn.migra_tutte_le_chiavi(keyring_mod=kr), [])
        self.assertEqual(kr.voci, {(NUOVO, "elevenlabs"): "sk_abc", (NUOVO, "anthropic"): "sk-ant-x"})

    def test_la_chiave_piu_recente_vince(self):
        kr = PortachiaviFinto({("VoiceBridge", "elevenlabs"): "vecchissima", ("CallBridge", "elevenlabs"): "recente"})
        mn.migra_tutte_le_chiavi(keyring_mod=kr)
        self.assertEqual(kr.voci, {(NUOVO, "elevenlabs"): "recente"})

    def test_gia_presente_col_nome_nuovo_vince_la_nuova(self):
        kr = PortachiaviFinto({("CallBridge", "elevenlabs"): "vecchia", (NUOVO, "elevenlabs"): "nuova"})
        mn.migra_tutte_le_chiavi(keyring_mod=kr)
        self.assertEqual(kr.voci, {(NUOVO, "elevenlabs"): "nuova"})

    def test_se_la_copia_non_torna_la_vecchia_resta(self):
        for kr in (PortachiaviFinto({("CallBridge", "elevenlabs"): "sk_abc"}, rompi_scrittura=True),
                   PortachiaviFinto({("CallBridge", "elevenlabs"): "sk_abc"}, scrittura_sbagliata=True)):
            problemi = mn.migra_tutte_le_chiavi(keyring_mod=kr)
            self.assertEqual(kr.voci[("CallBridge", "elevenlabs")], "sk_abc")
            self.assertTrue(problemi)
            self.assertFalse(any("sk_abc" in p for p in problemi), "mai la chiave nei messaggi")

    def test_lettura_trova_anche_le_chiavi_coi_nomi_di_prima(self):
        from vb import chiavi_api_sicure as ch
        for nome in ("CallBridge", "VoiceBridge"):
            kr = PortachiaviFinto({(nome, "elevenlabs"): "sk_abc"})
            with mock.patch.dict(sys.modules, {"keyring": kr}):
                self.assertEqual(ch.leggi_chiave("elevenlabs"), "sk_abc", nome)
        kr = PortachiaviFinto({("CallBridge", "elevenlabs"): "recente", ("VoiceBridge", "elevenlabs"): "vecchia"})
        with mock.patch.dict(sys.modules, {"keyring": kr}):
            self.assertEqual(ch.leggi_chiave("elevenlabs"), "recente")


class TestSetupEFirewall(unittest.TestCase):
    def setUp(self):
        self.nsi = (RADICE / "installer" / "VoiceBridge.nsi").read_text(encoding="utf-8")

    def test_setup_col_nome_nuovo(self):
        self.assertIn('!define NOME "Call Bridge Translator"', self.nsi)
        self.assertIn('InstallDir "$LOCALAPPDATA\\Programs\\CallBridgeTranslator"', self.nsi)
        self.assertIn('Uninstall\\CallBridgeTranslator"', self.nsi)
        self.assertIn('!define USCITA "CallBridgeTranslator-Setup-${VERSIONE}.exe"', self.nsi)

    def test_setup_sposta_il_programma_da_callbridge_e_da_voicebridge(self):
        self.assertIn('ReadRegStr $VecchiaCartella HKCU "Software\\CallBridge" "Cartella"', self.nsi)
        self.assertIn('ReadRegStr $VecchiaCartella HKCU "Software\\VoiceBridge" "Cartella"', self.nsi)
        self.assertIn('$VecchiaCartella == "$LOCALAPPDATA\\Programs\\CallBridge"', self.nsi)
        self.assertIn('$VecchiaCartella == "$LOCALAPPDATA\\Programs\\VoiceBridge"', self.nsi)
        self.assertIn('Rename "$VecchiaCartella" "$INSTDIR"', self.nsi)
        # Se lo spostamento non riesce si resta nella cartella di prima.
        self.assertIn('StrCpy $INSTDIR "$VecchiaCartella"', self.nsi)

    def test_setup_toglie_chiavi_e_collegamenti_coi_nomi_di_prima(self):
        for riga in ('DeleteRegKey HKCU "${CHIAVE_DISINSTALLA_CALLBRIDGE}"', 'DeleteRegKey HKCU "${CHIAVE_DISINSTALLA_VECCHIA}"',
                     'DeleteRegKey HKCU "Software\\CallBridge"', 'DeleteRegKey HKCU "Software\\VoiceBridge"',
                     'RMDir /r "$SMPROGRAMS\\Call Bridge"', 'Delete "$DESKTOP\\Call Bridge.lnk"'):
            self.assertIn(riga, self.nsi)

    def test_setup_riconosce_chi_aggiorna_da_tutti_i_nomi(self):
        for nome in ("CallBridgeTranslator", "CallBridge", "VoiceBridge"):
            self.assertEqual(self.nsi.count(f'${{FileExists}} "$APPDATA\\{nome}\\impostazioni.json"'), 2, nome)
        self.assertIn('Delete "$DESKTOP\\Call Bridge.lnk"', self.nsi)

    def test_regola_firewall_col_nome_nuovo_e_vecchie_tolte(self):
        ps = (RADICE / "installer" / "regole_firewall_voicebridge.ps1").read_text(encoding="utf-8-sig")
        self.assertIn('$Nome = "Call Bridge Translator - blocco uscita non locale"', ps)
        self.assertIn('"Call Bridge - blocco uscita non locale"', ps)
        self.assertIn('$NomeVecchio = "VoiceBridge - blocco uscita non locale"', ps)
        self.assertEqual(ps.count("foreach ($N in $Nomi)"), 3)
        comune = (RADICE / "installer" / "comune.ps1").read_text(encoding="utf-8-sig")
        self.assertIn('$NomiRegolaFirewallVecchi = @("Call Bridge - blocco uscita non locale", '
                      '"VoiceBridge - blocco uscita non locale")', comune)
        self.assertIn("foreach ($Vecchio in $NomiRegolaFirewallVecchi) { Regola-Con-Nome $Vecchio }", comune)
        self.assertIn("Call Bridge - blocco uscita non locale", self.nsi)
        from vb import regola_firewall
        self.assertIn("Call Bridge - blocco uscita non locale", regola_firewall.NOMI_REGOLA)

    def test_configurazione_toglie_anche_le_regole_coi_nomi_di_prima(self):
        sys.path.insert(0, str(RADICE))
        import configura_voicebridge as cfg
        for nome in ("Call Bridge Translator", "Call Bridge", "VoiceBridge"):
            self.assertIn(f"'{nome} - blocco uscita non locale'", cfg.COMANDO_TOGLI_REGOLE)

    def test_lingua_dell_interfaccia_letta_anche_dalle_impostazioni_di_prima(self):
        # La lingua si sceglie prima che la cartella dati venga spostata: al primo avvio dopo l'aggiornamento deve
        # valere quella salvata nella 1.13.8, non quella di Windows.
        from vb import interfaccia
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "CallBridge").mkdir()
            (Path(t) / "CallBridge" / "impostazioni.json").write_text('{"lingua_interfaccia": "fr"}', encoding="utf-8")
            with mock.patch.dict(os.environ, {"APPDATA": t}):
                self.assertEqual(interfaccia._file_impostazioni(), Path(t) / "CallBridge" / "impostazioni.json")
                self.assertEqual(interfaccia._preferita_salvata(), "fr")

    def test_barra_nuova_trova_la_barra_di_prima(self):
        from vb import istanza_unica
        self.assertTrue(istanza_unica.nome_canale().startswith("CallBridge-barra-"),
                        "stesso canale della 1.11-1.13: la barra nuova chiude quella vecchia ancora aperta")

    def test_aggiornamento_col_nome_nuovo_del_setup(self):
        from vb import aggiornamento
        self.assertTrue(aggiornamento.SCHEMA_FILE.fullmatch("CallBridgeTranslator-Setup-2.0.1.exe"))
        self.assertFalse(aggiornamento.SCHEMA_FILE.fullmatch("CallBridge-Setup-2.0.1.exe"))


if __name__ == "__main__":
    unittest.main()
