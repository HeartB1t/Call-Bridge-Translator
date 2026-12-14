"""Lingua dell'interfaccia (prova 1.12.3: si salvava e restava tutto in italiano fino a riaprire il programma).

Dalla 1.12.4 cambia subito, a programma aperto: qui il percorso dell'utente (tendina, cambio visibile, Salva,
Annulla) e, per sicurezza, che anche un avvio nuovo legga la lingua salvata, pure per chi aggiorna."""
import json

import pytest
from PySide6.QtWidgets import QApplication

import voice_bridge
from vb import interfaccia


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def cartella(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.delenv(interfaccia.VARIABILE, raising=False)
    (tmp_path / "CallBridgeTranslator").mkdir()
    return tmp_path / "CallBridgeTranslator" / "impostazioni.json"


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


_BARRA_NUOVA = """
from vb import qt_senza_schermo
from PySide6.QtWidgets import QApplication
app = QApplication([])
from vb import impostazioni as imp_mod, interfaccia
from vb.barra_sottotitoli import BarraSottotitoli
from vb.ponte_segnali_qt import PonteEventi
ponte = PonteEventi()
barra = BarraSottotitoli(imp_mod.carica(), ponte)
ponte.stato("pronto")
app.processEvents()
print(interfaccia.lingua(), barra.etichetta_fase.text(), sep="|")
"""


def _barra_dopo_il_riavvio(appdata) -> list[str]:
    """Una barra nuova in un processo nuovo, come dopo «Riavvia ora»: legge solo impostazioni.json."""
    import os
    import subprocess
    import sys
    from pathlib import Path
    radice = Path(voice_bridge.__file__).resolve().parent
    ambiente = {k: v for k, v in os.environ.items() if k != interfaccia.VARIABILE}
    ambiente.update(APPDATA=str(appdata), QT_QPA_PLATFORM="offscreen", VB_SENZA_DISPOSITIVI="1")
    uscita = subprocess.run([sys.executable, "-c", _BARRA_NUOVA], cwd=radice, env=ambiente,
                            capture_output=True, text=True, timeout=60)
    assert uscita.returncode == 0, uscita.stderr
    return uscita.stdout.strip().splitlines()[-1].split("|")


@pytest.mark.parametrize("vecchio", [{}, {"tasto_parla": "Ctrl+Space"}], ids=["nuovo", "chi_aggiorna"])
def test_percorso_completo_impostazioni_salva_riavvio_barra_in_inglese(app, tmp_path, monkeypatch, vecchio):
    """Il percorso dell'utente: Impostazioni > Lingue > English > Salva, poi la barra riaperta è in inglese.
    Anche per chi aggiorna da una versione senza la chiave (parte in italiano)."""
    from vb import impostazioni as imp_mod
    from vb.finestra_impostazioni import FinestraImpostazioni
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("VB_SENZA_DISPOSITIVI", "1")
    monkeypatch.delenv(interfaccia.VARIABILE, raising=False)
    if vecchio:
        imp_mod.percorso_file().write_text(json.dumps(vecchio), encoding="utf-8")
        assert _barra_dopo_il_riavvio(tmp_path) == ["it", "Pronto"]

    f = FinestraImpostazioni(imp_mod.carica())
    tendina = f.lingua_interfaccia
    tendina.setCurrentIndex(tendina.findData("en"))
    ricevute = []
    f.salvate.connect(ricevute.append)
    f._salva()
    f.deleteLater()
    assert ricevute and ricevute[0].lingua_interfaccia == "en"
    assert json.loads(imp_mod.percorso_file().read_text(encoding="utf-8"))["lingua_interfaccia"] == "en"

    assert _barra_dopo_il_riavvio(tmp_path) == ["en", "Ready"]


# ---- cambio a caldo, senza riaprire niente

class _Controllore:
    def __init__(self):
        self.chiamate = []

    def __getattr__(self, nome):
        return lambda *a: self.chiamate.append((nome, a))


@pytest.fixture
def programma(app, tmp_path, monkeypatch):
    from vb.ponte_segnali_qt import PonteEventi
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("VB_SENZA_DISPOSITIVI", "1")
    monkeypatch.delenv(interfaccia.VARIABILE, raising=False)
    interfaccia.imposta("it")
    from vb import impostazioni as imp_mod
    ponte = PonteEventi()
    a = voice_bridge.AppBarra(app, ponte, _Controllore(), imp_mod.carica())
    a.barra.durata_altezza_ms = 0
    a.barra.move(40, 500)
    a.barra.show()
    ponte.stato("pronto")
    app.processEvents()
    yield a, ponte
    if a.finestra is not None:
        a.finestra.sostituita = True
        a.finestra.close()
    from PySide6.QtCore import Qt
    a.barra.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
    a.barra.hide()
    interfaccia.imposta("it")
    app.processEvents()


def _scegli(app, finestra, codice):
    tendina = finestra.lingua_interfaccia
    tendina.setCurrentIndex(tendina.findData(codice))
    for _ in range(5):
        app.processEvents()


def test_la_lingua_cambia_subito_e_salva_la_tiene(app, programma):
    from vb import impostazioni as imp_mod
    a, ponte = programma
    assert a.barra.etichetta_fase.text() == "Pronto"
    f = a.apri_impostazioni()
    f.tab.setCurrentIndex(5)
    f.dimensione_testo.setValue(f.dimensione_testo.value() + 3)    # modifica non ancora salvata
    dimensione = f.dimensione_testo.value()
    posto = a.barra.geometry()
    titolo = f.windowTitle()

    _scegli(app, f, "en")

    assert interfaccia.lingua() == "en"
    assert a.barra.etichetta_fase.text() == "Ready", "la barra cambia subito"
    assert a.barra.isVisible() and a.barra.geometry().x() == posto.x()
    nuova = a.finestra
    assert nuova is not f and nuova.isVisible()
    assert nuova.windowTitle() == interfaccia.t_in("en", titolo) != titolo
    assert nuova.pulsante_salva.text() == "Save"
    assert nuova.tab.currentIndex() == 5, "resta sulla stessa scheda"
    assert nuova.dimensione_testo.value() == dimensione, "le modifiche non salvate restano"
    assert nuova.lingua_interfaccia.currentData() == "en"

    nuova._salva()
    app.processEvents()
    assert json.loads(imp_mod.percorso_file().read_text(encoding="utf-8"))["lingua_interfaccia"] == "en"
    assert interfaccia.lingua() == "en" and a.barra.etichetta_fase.text() == "Ready"
    assert a.finestra is None
    assert a.barra.impostazioni.lingua_interfaccia == "en"


def test_annulla_torna_alla_lingua_di_prima(app, programma):
    from vb import impostazioni as imp_mod
    a, _ = programma
    f = a.apri_impostazioni()
    _scegli(app, f, "de")
    assert a.barra.etichetta_fase.text() == interfaccia.t_in("de", "Pronto")
    a.finestra.reject()
    for _ in range(5):
        app.processEvents()
    assert interfaccia.lingua() == "it"
    assert a.barra.etichetta_fase.text() == "Pronto"
    assert not imp_mod.percorso_file().exists() or "de" not in imp_mod.percorso_file().read_text(encoding="utf-8")


def test_piu_cambi_di_fila_e_annulla_torna_alla_prima(app, programma):
    a, _ = programma
    f = a.apri_impostazioni()
    _scegli(app, f, "en")
    _scegli(app, a.finestra, "fr")
    _scegli(app, a.finestra, "ja")
    assert interfaccia.lingua() == "ja"
    a.finestra.reject()
    for _ in range(5):
        app.processEvents()
    assert interfaccia.lingua() == "it"


def test_arabo_da_destra_e_caratteri_giapponesi_subito(app, programma):
    from PySide6.QtCore import Qt
    from vb import tema
    a, _ = programma
    f = a.apri_impostazioni()
    _scegli(app, f, "ar")
    assert app.layoutDirection() == Qt.LayoutDirection.RightToLeft
    _scegli(app, a.finestra, "ja")
    assert app.layoutDirection() == Qt.LayoutDirection.LeftToRight
    assert tema.FAMIGLIE[0] == "Yu Gothic UI"
    assert '"Yu Gothic UI"' in tema.FOGLIO_STILE
    assert '"Yu Gothic UI"' in a.finestra.styleSheet()
    a.finestra.reject()
    for _ in range(5):
        app.processEvents()
    assert tema.FAMIGLIE[0] == "Segoe UI" and app.layoutDirection() == Qt.LayoutDirection.LeftToRight


def test_la_barra_nuova_tiene_frasi_in_attesa_e_sottotitoli(app, programma):
    a, ponte = programma
    ponte.sottotitolo_loro("Ci vediamo domani.", "See you tomorrow.", True)
    a.barra.trattieni_frase(7, "Il ticket 4471", "cifre diverse")
    app.processEvents()
    f = a.apri_impostazioni()
    _scegli(app, f, "en")
    assert a.barra.pannello_trattenute.in_attesa() == [7]
    assert a.barra.riga_loro.text() == "Ci vediamo domani."
    ponte.stato("traduzione")
    app.processEvents()
    assert a.barra.etichetta_fase.text() == interfaccia.t_in("en", "Traduco…"), "la barra nuova riceve gli eventi"


def test_i_comandi_della_barra_nuova_arrivano_al_controllore(app, programma):
    a, _ = programma
    f = a.apri_impostazioni()
    _scegli(app, f, "en")
    a.barra.alterna_muto()
    assert any(nome == "imposta_muto" for nome, _ in a.controllore.chiamate)


def test_testi_fissi_dei_moduli_ritradotti_sul_posto():
    from vb import impostazioni as imp_mod
    from vb.barra_sottotitoli import ETICHETTE_FASE
    voce = imp_mod.MOTORI_VOCE
    interfaccia.imposta("en")
    try:
        assert voce is imp_mod.MOTORI_VOCE and voce["sistema"] == interfaccia.t_in("en", "Voce di Windows (riserva)")
        assert ETICHETTE_FASE["pronto"] == "Ready"
    finally:
        interfaccia.imposta("it")
    assert voce["sistema"] == "Voce di Windows (riserva)" and ETICHETTE_FASE["pronto"] == "Pronto"


# ---- anteprima dell'aspetto: quello che scegli si vede subito sulla barra (richiesta del 12 dic sera)

def _salvato(imp_mod):
    p = imp_mod.percorso_file()
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def test_opacita_e_testo_si_vedono_subito_e_annulla_torna_com_era(app, programma):
    from vb import impostazioni as imp_mod
    a, _ = programma
    prima_opacita, prima_testo = a.barra._opacita, a.barra.riga_mia.font().pixelSize()
    f = a.apri_impostazioni()
    f.opacita.setValue(45)
    f.dimensione_testo.setValue(26)
    app.processEvents()
    assert a.barra._opacita == 0.45, "l'opacità si vede mentre sposti il cursore"
    assert a.barra.riga_mia.font().pixelSize() == 26
    assert "opacita" not in _salvato(imp_mod), "anteprima: niente scritto sul disco"
    assert a.barra.impostazioni.opacita == round(prima_opacita * 100), "le impostazioni salvate non cambiano"
    f.reject()
    app.processEvents()
    assert a.barra._opacita == prima_opacita
    assert a.barra.riga_mia.font().pixelSize() == prima_testo
    assert a.barra.impostazioni.opacita == round(prima_opacita * 100)


def test_salva_tiene_quello_che_vedi(app, programma):
    from vb import impostazioni as imp_mod
    a, _ = programma
    f = a.apri_impostazioni()
    f.opacita.setValue(52)
    f.caselle_barra[next(iter(f.caselle_barra))].setChecked(False)
    f._salva()
    app.processEvents()
    assert a.barra._opacita == 0.52
    assert a.barra.impostazioni.opacita == 52
    assert _salvato(imp_mod)["opacita"] == 52


def test_muto_durante_l_anteprima_non_salva_l_anteprima(app, programma):
    """Col cursore spostato e le Impostazioni aperte, un clic su Muto salva il Muto ma non l'opacità di prova."""
    from vb import impostazioni as imp_mod
    a, _ = programma
    salvata = a.barra.impostazioni.opacita
    f = a.apri_impostazioni()
    f.opacita.setValue(47)
    a.barra.alterna_muto()
    app.processEvents()
    disco = _salvato(imp_mod)
    assert disco["muto"] is True
    assert disco["opacita"] == salvata
    assert a.barra._opacita == 0.47, "l'anteprima resta mentre la finestra è aperta"
    f.reject()
    app.processEvents()
    assert a.barra._opacita == salvata / 100
    assert a.barra.impostazioni.muto is True, "il Muto scelto sulla barra resta"


def test_cambio_di_lingua_tiene_l_anteprima(app, programma):
    a, _ = programma
    salvata = a.barra.impostazioni.opacita
    f = a.apri_impostazioni()
    f.opacita.setValue(58)
    _scegli(app, f, "en")
    assert a.barra._opacita == 0.58, "la barra rifatta nella lingua nuova mostra ancora l'anteprima"
    a.finestra.reject()
    for _ in range(5):
        app.processEvents()
    assert a.barra._opacita == salvata / 100
