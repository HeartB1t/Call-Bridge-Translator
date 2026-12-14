"""Strumento di sviluppo (non va nel setup): sceglie una voce Piper per lingua e ne calcola le impronte SHA-256.

Call Bridge Translator scarica una voce solo se la sua impronta è fissata nel codice (vb/scaricamento.py, IMPRONTE_VOCI).
Questo script legge il catalogo ufficiale (huggingface.co/rhasspy/piper-voices, voices.json), sceglie per ogni
lingua di Whisper una voce (quella preferita se esiste, altrimenti la prima di qualità medium, poi high, low,
x_low), e prende le impronte:
  - .onnx: dall'API di Hugging Face (è un file LFS: l'oid è lo SHA-256), senza scaricare i 60 MB;
  - .onnx.json: scaricando il file (pochi KB) e calcolandolo qui.
Scrive voci_piper_impronte.json accanto allo script. Solo libreria standard (+ truststore se c'è).

Uso:  python impronte_voci_piper.py
"""
from __future__ import annotations

import hashlib
import json
import sys
import urllib.request
from pathlib import Path

try:  # su Windows nuovo Python non trova i certificati da solo: usa quelli di Windows
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass

BASE = "https://huggingface.co/rhasspy/piper-voices"
LINGUE_WHISPER = (
    "af am ar as az ba be bg bn bo br bs ca cs cy da de el en es et eu fa fi fo fr gl gu ha haw he hi hr ht hu hy "
    "id is it ja jw ka kk km kn ko la lb ln lo lt lv mg mi mk ml mn mr ms mt my ne nl nn no oc pa pl ps pt ro ru "
    "sa sd si sk sl sn so sq sr su sv sw ta te tg th tk tl tr tt uk ur uz vi yi yo zh yue").split()
PREFERITE = {
    "en": "en_US-lessac-medium", "it": "it_IT-paola-medium", "de": "de_DE-thorsten-medium",
    "fr": "fr_FR-siwis-medium", "es": "es_ES-davefx-medium", "pt": "pt_BR-faber-medium",
    "nl": "nl_NL-mls-medium", "ru": "ru_RU-irina-medium", "pl": "pl_PL-darkman-medium",
    "zh": "zh_CN-huayan-medium", "uk": "uk_UA-ukrainian_tts-medium", "sv": "sv_SE-nst-medium",
}
QUALITA = ("medium", "high", "low", "x_low")


def leggi(url: str, timeout: float = 60) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "CallBridgeTranslator-sviluppo"}),
                                timeout=timeout) as r:
        return r.read()


def main() -> int:
    catalogo = json.loads(leggi(f"{BASE}/resolve/main/voices.json"))
    per_lingua: dict[str, list[dict]] = {}
    for chiave, voce in catalogo.items():
        per_lingua.setdefault(voce["language"]["family"], []).append({"chiave": chiave, **voce})
    risultato: dict[str, dict] = {}
    for lingua in LINGUE_WHISPER:
        voci = per_lingua.get(lingua, [])
        if not voci:
            continue
        scelta = next((v for v in voci if v["chiave"] == PREFERITE.get(lingua)), None)
        if scelta is None:
            voci.sort(key=lambda v: (QUALITA.index(v["quality"]) if v["quality"] in QUALITA else 9, v["chiave"]))
            scelta = voci[0]
        onnx = next(p for p in scelta["files"] if p.endswith(".onnx"))
        cartella = onnx.rsplit("/", 1)[0]
        albero = json.loads(leggi(f"{BASE.replace('.co/', '.co/api/models/')}/tree/main/{cartella}?expand=true"))
        impronte, byte = {}, 0
        for voce in albero:
            nome = voce["path"].rsplit("/", 1)[-1]
            if nome.endswith(".onnx") and voce.get("lfs"):
                impronte[nome] = voce["lfs"]["oid"]
                byte = voce["lfs"]["size"]
            elif nome.endswith(".onnx.json"):
                impronte[nome] = hashlib.sha256(leggi(f"{BASE}/resolve/main/{voce['path']}")).hexdigest()
        if len(impronte) == 2:
            risultato[lingua] = {"voce": scelta["chiave"], "byte": byte, "impronte": impronte}
            print(f"{lingua:4} {scelta['chiave']:40} {byte // 1_000_000:4d} MB", flush=True)
        else:
            print(f"{lingua:4} {scelta['chiave']}: impronte incomplete, saltata", flush=True)
    uscita = Path(__file__).with_name("voci_piper_impronte.json")
    uscita.write_text(json.dumps(risultato, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"\n{len(risultato)} lingue con voce Piper -> {uscita}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
