"""Strumento di sviluppo: riscrive docs/INTERFACE-LANGUAGES.md dalla fonte (vb/interfaccia, vb/tema, vb/lingue).

    python tools/tabella_lingue_interfaccia.py

Un test controlla che il file sia aggiornato: dopo aver aggiunto una lingua o spostato una in AFFIDABILI, rilancialo."""
from __future__ import annotations

import sys
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE))
FILE = RADICE / "docs" / "INTERFACE-LANGUAGES.md"

INTESTAZIONE = """# Lingue dell'interfaccia di Call Bridge Translator

Menu, pulsanti e messaggi di Call Bridge Translator esistono in {n} lingue. {w} sono quelle che Call Bridge Translator sa anche
riconoscere nelle call (le 100 di Whisper, più tre varianti: cinese tradizionale di Taiwan, portoghese europeo,
serbo in caratteri latini); le altre {m} hanno **solo menu e messaggi**: si possono usare per
l'interfaccia, ma una call in quella lingua non viene riconosciuta. Nella tendina stanno in un gruppo a parte, dopo
le altre, e sotto la tendina una nota lo dice. Le {m} sono scelte per numero di parlanti e per quanto
materiale scritto esiste per tradurle. La lingua dell'interfaccia si sceglie in Impostazioni > Lingue (o al primo passo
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
con i caratteri veri, lingue da destra a sinistra, scritture complesse (indiane, khmer, birmano, tibetano), e i
caratteri delle lingue solo menu con scritture rare (odia, ol chiki, meetei mayek, thaana, tifinagh, sillabici).

| Codice | Lingua | Nome inglese | Nelle call | Direzione | Carattere su Windows | Setup tradotto | Affidabilità |
|---|---|---|---|---|---|---|---|
"""


# Nomi inglesi delle lingue fuori da Whisper (vb.lingue conosce solo quelle): solo menu e varianti.
NOMI_INGLESI_SOLO_MENU = {
    "ga": "Irish",
    "gd": "Scottish Gaelic",
    "fy": "Western Frisian",
    "co": "Corsican",
    "eo": "Esperanto",
    "ast": "Asturian",
    "rm": "Romansh",
    "sc": "Sardinian",
    "fur": "Friulian",
    "scn": "Sicilian",
    "nap": "Neapolitan",
    "vec": "Venetian",
    "lmo": "Lombard",
    "pms": "Piedmontese",
    "lij": "Ligurian",
    "an": "Aragonese",
    "wa": "Walloon",
    "gv": "Manx",
    "kw": "Cornish",
    "hsb": "Upper Sorbian",
    "szl": "Silesian",
    "csb": "Kashubian",
    "se": "Northern Sami",
    "rom": "Romani",
    "sr_latn": "Serbian (Latin)",
    "pt_pt": "Portuguese (Portugal)",
    "ky": "Kyrgyz",
    "ug": "Uyghur",
    "ckb": "Central Kurdish",
    "ku": "Kurmanji Kurdish",
    "cv": "Chuvash",
    "os": "Ossetian",
    "ce": "Chechen",
    "sah": "Sakha",
    "udm": "Udmurt",
    "kv": "Komi",
    "mhr": "Meadow Mari",
    "crh": "Crimean Tatar",
    "kaa": "Karakalpak",
    "or": "Odia",
    "kok": "Konkani",
    "mai": "Maithili",
    "bho": "Bhojpuri",
    "sat": "Santali",
    "mni": "Manipuri",
    "ks": "Kashmiri",
    "doi": "Dogri",
    "brx": "Bodo",
    "skr": "Saraiki",
    "dv": "Dhivehi",
    "zh_tw": "Chinese (Traditional, Taiwan)",
    "ceb": "Cebuano",
    "ilo": "Ilocano",
    "hil": "Hiligaynon",
    "war": "Waray",
    "pam": "Kapampangan",
    "min": "Minangkabau",
    "ban": "Balinese",
    "hmn": "Hmong",
    "tpi": "Tok Pisin",
    "sm": "Samoan",
    "to": "Tongan",
    "fj": "Fijian",
    "ty": "Tahitian",
    "dz": "Dzongkha",
    "ig": "Igbo",
    "zu": "Zulu",
    "xh": "Xhosa",
    "rw": "Kinyarwanda",
    "rn": "Kirundi",
    "om": "Oromo",
    "ti": "Tigrinya",
    "ff": "Fula",
    "ak": "Akan",
    "wo": "Wolof",
    "ny": "Chichewa",
    "st": "Sesotho",
    "tn": "Setswana",
    "nso": "Northern Sotho",
    "ts": "Tsonga",
    "ss": "Swati",
    "ve": "Venda",
    "nd": "Northern Ndebele",
    "lg": "Luganda",
    "ki": "Kikuyu",
    "bm": "Bambara",
    "ee": "Ewe",
    "kab": "Kabyle",
    "zgh": "Standard Moroccan Tamazight",
    "qu": "Quechua",
    "gn": "Guarani",
    "ay": "Aymara",
    "nah": "Nahuatl",
    "yua": "Yucatec Maya",
    "quc": "K'iche'",
    "kl": "Greenlandic",
    "iu": "Inuktitut",
    "chr": "Cherokee",
    "nv": "Navajo",
    "pap": "Papiamento",
}


def tabella() -> str:
    from vb import interfaccia, tema
    from vb.lingue import nome_inglese
    sys.path.insert(0, str(RADICE / "installer"))
    from lingue_setup import LINGUE_NSIS
    m = len(interfaccia.SOLO_MENU)
    righe = [INTESTAZIONE.format(n=len(interfaccia.LINGUE_INTERFACCIA), w=len(interfaccia.LINGUE_INTERFACCIA) - m, m=m)]
    for codice, nome in interfaccia.LINGUE_INTERFACCIA.items():
        direzione = "da destra" if codice in interfaccia.DA_DESTRA else "da sinistra"
        carattere = tema._PER_LINGUA.get(codice, "Segoe UI")
        setup = "sì" if codice in LINGUE_NSIS else "no (inglese)"
        affidabilita = "originale" if codice == "it" else ("da rivedere" if interfaccia.da_rivedere(codice)
                                                           else "buona")
        if interfaccia.solo_menu(codice):
            inglese, chiamate = NOMI_INGLESI_SOLO_MENU[codice], "solo menu"
        else:
            inglese, chiamate = NOMI_INGLESI_SOLO_MENU.get(codice) or nome_inglese(codice), "sì"
        righe.append(f"| {codice} | {nome} | {inglese} | {chiamate} | {direzione} | {carattere} | {setup} | "
                     f"{affidabilita} |\n")
    return "".join(righe)


if __name__ == "__main__":
    FILE.write_text(tabella(), encoding="utf-8")
    print(f"scritto {FILE.relative_to(RADICE)}")
