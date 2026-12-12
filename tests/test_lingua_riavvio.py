"""Cambio della lingua dell'interfaccia (prova 1.12.3: si salvava e restava tutto in italiano).

La lingua si legge una volta all'avvio. Ora al salvataggio la barra lo dice nella lingua scelta e offre «Riavvia ora»;
qui si controlla anche che il riavvio legga davvero la lingua salvata, pure per chi aggiorna."""
import json

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

import voice_bridge
from vb import interfaccia


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def cartella(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.delenv(interfaccia.VARIABILE, raising=False)
    (tmp_path / "CallBridge").mkdir()
    return tmp_path / "CallBridge" / "impostazioni.json"


def test_al_riavvio_vale_la_lingua_salvata(cartella):
    cartella.write_text(json.dumps({"lingua_interfaccia": "en"}), encoding="utf-8")
    assert interfaccia._decidi() == "en"
    cartella.write_text(json.dumps({"lingua_interfaccia": "fr"}), encoding="utf-8")
    assert interfaccia._decidi() == "fr"


def test_chi_aggiorna_senza_chiave_resta_in_italiano_finche_non_sceglie(cartella):
    cartella.write_text(json.dumps({"tasto": "ctrl+space"}), encoding="utf-8")
    assert interfaccia._decidi() == "it"
    dati = json.loads(cartella.read_text(encoding="utf-8"))
    dati["lingua_interfaccia"] = "de"   # cosa scrive il Salva delle Impostazioni
    cartella.write_text(json.dumps(dati), encoding="utf-8")
    assert interfaccia._decidi() == "de"


def test_testo_nella_lingua_scelta_non_in_quella_del_processo():
    assert interfaccia.t_in("en", "Riavvia ora") == "Restart now"
    assert interfaccia.t_in("de", "Più tardi") == "Später"
    assert interfaccia.t_in("it", "Riavvia ora") == "Riavvia ora"
    assert interfaccia.t_in("xx", "Riavvia ora") == "Riavvia ora"


def _finte(monkeypatch, premi_ora: bool):
    mostrate, riavvii = [], []

    def esegui(self):
        mostrate.append((self.text(), [b.text() for b in self.buttons()]))
        return 0

    monkeypatch.setattr(QMessageBox, "exec", esegui)
    monkeypatch.setattr(QMessageBox, "clickedButton",
                        lambda self: self.defaultButton() if premi_ora else None)
    monkeypatch.setattr(voice_bridge, "riavvia_barra", lambda app: riavvii.append(app) or True)
    return mostrate, riavvii


class _Imp:
    def __init__(self, lingua):
        self.lingua_interfaccia = lingua


def test_stessa_lingua_nessuna_domanda(app, monkeypatch):
    mostrate, riavvii = _finte(monkeypatch, True)
    monkeypatch.setattr(interfaccia, "lingua", lambda: "it")
    voice_bridge.chiedi_riavvio_se_cambia_lingua(_Imp("it"), QWidget(), app)
    assert mostrate == [] and riavvii == []


def test_lingua_nuova_domanda_nella_lingua_scelta_e_riavvio(app, monkeypatch):
    mostrate, riavvii = _finte(monkeypatch, True)
    monkeypatch.setattr(interfaccia, "lingua", lambda: "it")
    voice_bridge.chiedi_riavvio_se_cambia_lingua(_Imp("en"), QWidget(), app)
    assert len(mostrate) == 1
    testo, pulsanti = mostrate[0]
    assert "Reopen it now?" in testo
    assert "Restart now" in pulsanti and "Later" in pulsanti
    assert riavvii == [app]


def test_piu_tardi_non_riavvia(app, monkeypatch):
    mostrate, riavvii = _finte(monkeypatch, False)
    monkeypatch.setattr(interfaccia, "lingua", lambda: "it")
    voice_bridge.chiedi_riavvio_se_cambia_lingua(_Imp("ja"), QWidget(), app)
    assert len(mostrate) == 1 and riavvii == []


def test_riavvio_toglie_la_lingua_forzata(app, monkeypatch):
    lanciati, chiusa = [], []
    monkeypatch.setenv(interfaccia.VARIABILE, "en")
    monkeypatch.setattr("subprocess.Popen", lambda args, **kw: lanciati.append((args, kw)))
    monkeypatch.setattr(app, "quit", lambda: chiusa.append(True))
    assert voice_bridge.riavvia_barra(app) is True
    args, kw = lanciati[0]
    assert args[1].endswith("voice_bridge.py")
    assert interfaccia.VARIABILE not in kw["env"]
    assert chiusa == [True]
