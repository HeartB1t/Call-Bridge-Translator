"""Strumento di sviluppo: riscrive docs/LINGUE-INTERFACCIA.md dalla fonte (vb/interfaccia, vb/tema, vb/lingue).

    python sviluppo/tabella_lingue_interfaccia.py

Un test controlla che il file sia aggiornato: dopo aver aggiunto una lingua o spostato una in AFFIDABILI, rilancialo."""
from __future__ import annotations

import sys
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE))
FILE = RADICE / "docs" / "LINGUE-INTERFACCIA.md"

INTESTAZIONE = """# Lingue dell'interfaccia di Call Bridge

Menu, pulsanti e messaggi di Call Bridge esistono in {n} lingue: tutte quelle che Call Bridge sa anche riconoscere
nelle call (le lingue di Whisper). La lingua dell'interfaccia si sceglie in Impostazioni > Lingue (o al primo passo
della configurazione guidata) e non cambia le lingue della call.

**Come sono fatte le traduzioni.** L'italiano è l'originale. Tutte le altre lingue sono tradotte con
l'intelligenza artificiale e **nessuna è ancora stata rivista da un madrelingua**. La colonna «Affidabilità» dice
quanto ci si può fidare: «buona» per le lingue con molto materiale e un Windows tradotto da cui prendere i termini;
«da rivedere» per le altre, dove qualche parola tecnica è stata scelta o inventata dal traduttore. Nell'app, sotto
la tendina, le lingue «da rivedere» hanno una nota che lo dice. Un testo nuovo non ancora tradotto in una lingua
esce in inglese finché qualcuno non lo traduce.

**Cosa è controllato e come.** Nel cloud, con test automatici: ogni lingua traduce ogni testo; i valori tra
graffe ({{nome}}), i codici del setup e gli a capo sono quelli dell'originale; nessun testo fa uscire dalla barra
(760 px) la riga dei comandi nelle lingue la cui scrittura si può misurare nel cloud. Su Windows 11 (fisso):
i caratteri indicati esistono di serie e coprono la scrittura. Da guardare ancora davvero su Windows: larghezze
con i caratteri veri, lingue da destra a sinistra, scritture complesse (indiane, khmer, birmano, tibetano).

| Codice | Lingua | Nome inglese | Direzione | Carattere su Windows | Setup tradotto | Affidabilità |
|---|---|---|---|---|---|---|
"""


def tabella() -> str:
    from vb import interfaccia, tema
    from vb.lingue import nome_inglese
    sys.path.insert(0, str(RADICE / "installatore"))
    from lingue_setup import LINGUE_NSIS
    righe = [INTESTAZIONE.format(n=len(interfaccia.LINGUE_INTERFACCIA))]
    for codice, nome in interfaccia.LINGUE_INTERFACCIA.items():
        direzione = "da destra" if codice in interfaccia.DA_DESTRA else "da sinistra"
        carattere = tema._PER_LINGUA.get(codice, "Segoe UI")
        setup = "sì" if codice in LINGUE_NSIS else "no (inglese)"
        affidabilita = "originale" if codice == "it" else ("da rivedere" if interfaccia.da_rivedere(codice)
                                                           else "buona")
        righe.append(f"| {codice} | {nome} | {nome_inglese(codice)} | {direzione} | {carattere} | {setup} | "
                     f"{affidabilita} |\n")
    return "".join(righe)


if __name__ == "__main__":
    FILE.write_text(tabella(), encoding="utf-8")
    print(f"scritto {FILE.relative_to(RADICE)}")
