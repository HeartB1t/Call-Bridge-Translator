"""La licenza (GPL-3.0-or-later) c'è, entra nel setup ed è citata in tutti i README."""
from pathlib import Path

RADICE = Path(__file__).resolve().parents[1]


def test_file_licenza_gpl3():
    testo = (RADICE / "LICENSE").read_text(encoding="utf-8")
    assert testo.lstrip().startswith("GNU GENERAL PUBLIC LICENSE")
    assert "Version 3, 29 June 2007" in testo
    assert "END OF TERMS AND CONDITIONS" in testo


def test_licenza_e_avvisi_nel_pacchetto():
    import importlib.util
    spec = importlib.util.spec_from_file_location("crea_pacchetto", RADICE / "installer" / "crea_pacchetto.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    assert "LICENSE" in modulo.ELENCO
    assert "docs/THIRD-PARTY-NOTICES.md" in modulo.ELENCO
    scelti = {p.relative_to(RADICE).as_posix() for p in modulo._file_scelti()}
    assert {"LICENSE", "docs/THIRD-PARTY-NOTICES.md"} <= scelti


def test_readme_citano_la_licenza():
    readme = (RADICE / "README.md").read_text(encoding="utf-8")
    assert "GPL-3.0-or-later" in readme and "](LICENSE)" in readme
    assert "not chosen yet" not in readme
    for p in sorted((RADICE / "docs" / "languages").glob("README.*.md")):
        testo = p.read_text(encoding="utf-8")
        assert "GPL-3.0" in testo and "](../../LICENSE)" in testo, p.name
        assert "](../THIRD-PARTY-NOTICES.md)" in testo, p.name


def test_avvisi_componenti_terzi():
    testo = (RADICE / "docs" / "THIRD-PARTY-NOTICES.md").read_text(encoding="utf-8")
    for nome in ("piper-tts", "faster-whisper", "PySide6", "VB-CABLE", "Ollama"):
        assert nome in testo
