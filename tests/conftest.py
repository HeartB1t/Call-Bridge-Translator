"""Le prove che simulano Ollama rispondono solo a /api/chat e /api/generate: il controllo del modello
(vb/verifica_ollama) lì resta spento. Le sue prove (tests/test_verifica_ollama.py) lo riaccendono."""
import pytest


@pytest.fixture(autouse=True)
def _senza_controllo_modello(request, monkeypatch):
    if request.node.get_closest_marker("controllo_modello"):
        return
    from vb import traduzione_motori
    monkeypatch.setattr(traduzione_motori.TraduttoreOllama, "controlla_modello", False)


def pytest_configure(config):
    config.addinivalue_line("markers", "controllo_modello: prova col controllo dei modelli di Ollama acceso")
