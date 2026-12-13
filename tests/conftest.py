"""Le prove che simulano Ollama rispondono solo a /api/chat e /api/generate: il controllo del modello
(vb/verifica_ollama) lì resta spento. Le sue prove (tests/test_verifica_ollama.py) lo riaccendono."""
import pytest


@pytest.fixture(autouse=True)
def _senza_controllo_modello(request, monkeypatch):
    if request.node.get_closest_marker("controllo_modello"):
        return
    from vb import traduzione_motori
    monkeypatch.setattr(traduzione_motori.TraduttoreOllama, "controlla_modello", False)


@pytest.fixture(autouse=True)
def _avvio_come_su_windows(request, monkeypatch):
    """Le prove dell'app simulano Windows anche quando girano su Linux: niente cavi creati con pactl sulla
    macchina che le esegue. Le prove del port su Linux (marcate «linux») la riaccendono."""
    if request.node.get_closest_marker("linux"):
        return
    from vb import cavi_linux
    monkeypatch.setattr(cavi_linux, "serve", lambda: False)


def pytest_configure(config):
    config.addinivalue_line("markers", "controllo_modello: prova col controllo dei modelli di Ollama acceso")
    config.addinivalue_line("markers", "linux: prova dell'avvio su Linux (cavi creati con pactl)")
