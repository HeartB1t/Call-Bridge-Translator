"""Strumento di sviluppo: per ogni lingua dell'interfaccia, i testi che il suo file non traduce ancora.

    python sviluppo/testi_mancanti.py            # riepilogo: lingua e numero di testi mancanti
    python sviluppo/testi_mancanti.py de fr      # anche l'elenco dei testi mancanti di queste lingue
    python sviluppo/testi_mancanti.py --json     # {lingua: [testi]} per chi li fa tradurre

Un testo nuovo scritto nel codice dentro _t("...") esce in inglese nelle lingue che non l'hanno ancora: l'app
funziona, ma va tradotto. Il file inglese invece deve essere sempre completo (tests/test_interfaccia_lingue.py)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE))
sys.path.insert(0, str(RADICE / "sviluppo"))
sys.path.insert(0, str(RADICE / "installatore"))


def mancanti() -> dict[str, list[str]]:
    from lingue_setup import TESTI_SETUP
    from testi_interfaccia import chiavi
    from vb import interfaccia
    tutte = set(chiavi()) | set(TESTI_SETUP.values())
    return {c: interfaccia.testi_mancanti(c, tutte) for c in interfaccia.LINGUE_INTERFACCIA if c != "it"}


def main(argomenti: list[str]) -> None:
    dati = mancanti()
    if "--json" in argomenti:
        print(json.dumps({c: v for c, v in dati.items() if v}, ensure_ascii=False, indent=1))
        return
    con = {c: v for c, v in dati.items() if v}
    print(f"{len(dati)} lingue, {len(con)} con testi da tradurre")
    for codice, testi in con.items():
        print(f"  {codice}: {len(testi)}")
    for codice in argomenti:
        for testo in dati.get(codice, []):
            print(f"[{codice}] {testo}")


if __name__ == "__main__":
    main(sys.argv[1:])
