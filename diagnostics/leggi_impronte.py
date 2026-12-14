"""Legge dal registro ufficiale di Ollama le impronte dei modelli candidati per Call Bridge Translator. Sola lettura:
non scarica pesi, non tocca Ollama ne' file. Uso: python leggi_impronte.py  ->  scrive impronte_modelli.json qui accanto.
"""
import hashlib, json, urllib.request, urllib.error
from pathlib import Path

CANDIDATI = ["qwen3:8b", "qwen3:4b-instruct-2507-q4_K_M", "qwen3:14b", "qwen3:30b-a3b-instruct-2507-q4_K_M",
             "qwen3:32b", "qwen3.5:9b", "qwen3.5:27b", "qwen3.5:35b-a3b", "gemma3:12b", "gemma3:27b"]
ACCETTA = "application/vnd.docker.distribution.manifest.v2+json"
BASE = "https://registry.ollama.ai/v2/library"


def prendi(url, accetta=None, massimo=2_000_000):
    r = urllib.request.Request(url, headers={"Accept": accetta} if accetta else {})
    with urllib.request.urlopen(r, timeout=30) as risposta:
        return risposta.read(massimo + 1)


esiti = {}
for nome in CANDIDATI:
    modello, tag = nome.split(":")
    voce = {"nome": nome}
    try:
        grezzo = prendi(f"{BASE}/{modello}/manifests/{tag}", ACCETTA)
        voce["manifest"] = hashlib.sha256(grezzo).hexdigest()
        man = json.loads(grezzo)
        voce["strati"] = [{"tipo": s["mediaType"], "digest": s["digest"], "misura": s["size"]} for s in man["layers"]]
        voce["gb_pesi"] = round(sum(s["size"] for s in man["layers"] if s["mediaType"].endswith(".model")) / 1e9, 2)
        for s in man["layers"]:
            if s["mediaType"].endswith((".template", ".params", ".system")) and s["size"] < 100_000:
                chiave = s["mediaType"].rsplit(".", 1)[-1]
                try:
                    blob = prendi(f"{BASE}/{modello}/blobs/{s['digest']}")
                    ok = "sha256:" + hashlib.sha256(blob).hexdigest() == s["digest"]
                    voce[chiave] = blob.decode("utf-8") if ok else "IMPRONTA DIVERSA"
                except Exception as e:  # noqa: BLE001
                    voce[chiave] = f"non letto: {e}"
    except urllib.error.HTTPError as e:
        voce["errore"] = f"HTTP {e.code}"
    except Exception as e:  # noqa: BLE001
        voce["errore"] = str(e)
    esiti[nome] = voce
    print(nome, voce.get("manifest", voce.get("errore")), voce.get("gb_pesi", ""))

uscita = Path(__file__).with_name("impronte_modelli.json")
uscita.write_text(json.dumps(esiti, indent=1, ensure_ascii=False), encoding="utf-8")
print("scritto", uscita)
