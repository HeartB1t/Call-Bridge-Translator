"""Integrità dei modelli: si scaricano in una cartella nostra, si registra l'impronta SHA-256 di ogni file
al primo download e la si verifica a ogni avvio. Un file cambiato = modello rifiutato.

Formati: Whisper (CTranslate2 .bin) e Piper (.onnx) non eseguono codice al caricamento, a differenza dei
vecchi checkpoint pickle (.pt/.pth/.ckpt): quelli vengono rifiutati a priori.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .impostazioni import cartella_dati
from .interfaccia import t as _t

MANIFEST = ".impronte-sha256.json"
ESTENSIONI_VIETATE = {".pt", ".pth", ".ckpt", ".pkl", ".pickle", ".bin.pickle"}


class ModelloNonIntegro(RuntimeError):
    pass


def cartella_modelli() -> Path:
    p = cartella_dati() / "modelli"
    p.mkdir(parents=True, exist_ok=True)
    return p


def impronta(file: Path) -> str:
    h = hashlib.sha256()
    with open(file, "rb") as f:
        for blocco in iter(lambda: f.read(1 << 20), b""):
            h.update(blocco)
    return h.hexdigest()


def _file_modello(cartella: Path) -> list[Path]:
    # .cache/ contiene solo i metadati del download di huggingface_hub, non pesi eseguibili.
    return sorted(p for p in cartella.rglob("*")
                  if p.is_file() and p.name != MANIFEST and ".cache" not in p.relative_to(cartella).parts)


def registra(cartella: Path) -> dict[str, str]:
    cartella = Path(cartella)
    vietati = [p.name for p in _file_modello(cartella) if p.suffix.lower() in ESTENSIONI_VIETATE]
    if vietati:
        raise ModelloNonIntegro(_t('Formato non sicuro (pickle) rifiutato: {join}', join=', '.join(vietati)))
    impronte = {p.relative_to(cartella).as_posix(): impronta(p) for p in _file_modello(cartella)}
    (cartella / MANIFEST).write_text(json.dumps(impronte, indent=1, sort_keys=True), encoding="utf-8")
    return impronte


def verifica(cartella: Path) -> list[str]:
    """Restituisce i problemi trovati (lista vuota = tutto integro). Senza manifest: primo uso, lo crea."""
    cartella = Path(cartella)
    manifest = cartella / MANIFEST
    if not manifest.exists():
        registra(cartella)
        return []
    attese = json.loads(manifest.read_text(encoding="utf-8"))
    presenti = {p.relative_to(cartella).as_posix(): p for p in _file_modello(cartella)}
    problemi = [f"manca {n}" for n in attese if n not in presenti]
    problemi += [_t('file in più {n}', n=n) for n in presenti if n not in attese]
    problemi += [f"modificato {n}" for n, h in attese.items() if n in presenti and impronta(presenti[n]) != h]
    return problemi


def verifica_file_singoli(file: list[Path], cartella_manifest: Path) -> list[str]:
    """Per le voci Piper (coppia .onnx + .onnx.json): impronte registrate accanto ai file."""
    manifest = Path(cartella_manifest) / MANIFEST
    attese = json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else {}
    nuove, problemi = dict(attese), []
    for f in file:
        f = Path(f)
        if not f.exists():
            problemi.append(f"manca {f.name}")
            continue
        h = impronta(f)
        if f.name not in attese:
            nuove[f.name] = h
        elif attese[f.name] != h:
            problemi.append(f"modificato {f.name}")
    if nuove != attese and not problemi:
        manifest.write_text(json.dumps(nuove, indent=1, sort_keys=True), encoding="utf-8")
    return problemi


def assicura_whisper(nome: str, guardia=None, avanzamento=None) -> str:
    """Scarica (una volta) il modello Whisper nella cartella di Call Bridge Translator e ne verifica l'integrità."""
    destinazione = cartella_modelli() / f"whisper-{nome}"
    if not (destinazione / "model.bin").exists():
        from .scaricamento import scarica_whisper
        contesto = guardia.consenti_download() if guardia else _nullo()
        with contesto:
            scarica_whisper(nome, destinazione, avanzamento)
        registra(destinazione)
    problemi = verifica(destinazione)
    if problemi:
        raise ModelloNonIntegro(_t('Modello Whisper {nome} alterato: {join}. Cancella {destinazione} per riscaricarlo.', nome=nome, join='; '.join(problemi[:3]), destinazione=destinazione))
    return str(destinazione)


class _nullo:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False
