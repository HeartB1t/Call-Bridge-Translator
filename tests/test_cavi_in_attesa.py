import tempfile
import unittest
from pathlib import Path

from vb import cavi_in_attesa as c


class TestCaviInAttesa(unittest.TestCase):
    def setUp(self):
        self.cartella = tempfile.TemporaryDirectory()
        self.addCleanup(self.cartella.cleanup)
        self.file = Path(self.cartella.name) / "CallBridgeTranslator" / "cavi_in_attesa.json"

    def test_resta_riaprendo_la_configurazione(self):
        c.segna("hificable", self.file, 1000.0)
        c.segna("vbcable", self.file, 1000.0)
        self.assertEqual(c.in_attesa(self.file, 1030.0), {"vbcable", "hificable"})

    def test_dopo_il_riavvio_non_vale_piu_ma_resta_installato(self):
        c.segna("vbcable", self.file, 1000.0)
        self.assertEqual(c.in_attesa(self.file, 5000.0), set())
        self.assertEqual(c.gia_installati(self.file), {"vbcable"})

    def test_togli_quando_il_cavo_compare(self):
        c.segna("vbcable", self.file, 1000.0)
        c.segna("hificable", self.file, 1000.0)
        c.togli("vbcable", self.file, 1000.0)
        self.assertEqual(c.in_attesa(self.file, 1000.0), {"hificable"})
        c.togli("hificable", self.file, 1000.0)
        self.assertEqual(c.in_attesa(self.file, 1000.0), set())
        self.assertEqual(c.gia_installati(self.file), {"vbcable", "hificable"})

    def test_file_rovinato_o_componente_sconosciuto(self):
        self.file.parent.mkdir(parents=True)
        self.file.write_text("non json", encoding="utf-8")
        self.assertEqual(c.in_attesa(self.file, 1000.0), set())
        self.file.write_text('{"avvio": 1000, "componenti": ["vbcable", "rm -rf"]}', encoding="utf-8")
        self.assertEqual(c.in_attesa(self.file, 1000.0), {"vbcable"})

    def test_messaggio_barra_mai_il_sito(self):
        self.assertIn("passo 2", c.messaggio_senza_cavo(self.file, 1000.0, remota=False))
        c.segna("vbcable", self.file, 1000.0)
        testo = c.messaggio_senza_cavo(self.file, 1000.0, remota=False)
        self.assertIn("dopo il riavvio", testo)
        self.assertNotIn("installa VB-Cable", testo)
        remota = c.messaggio_senza_cavo(self.file, 1000.0, remota=True)
        self.assertIn("sessione remota", remota)
        self.assertNotIn("riavvio", remota)
        for t in (testo, remota, c.messaggio_senza_cavo(self.file, 9999.0, remota=False)):
            self.assertNotIn("vb-audio.com", t)
            self.assertTrue(t.startswith("Sottotitoli attivi."))

    def test_sessione_remota_da_ambiente_per_i_test(self):
        import os
        from unittest import mock
        with mock.patch.dict(os.environ, {"VB_SESSIONE_REMOTA": "1"}):
            self.assertTrue(c.sessione_remota())
        with mock.patch.dict(os.environ, {"VB_SESSIONE_REMOTA": "0"}):
            self.assertFalse(c.sessione_remota())
