"""Confronta numeri, orari, giorni e mesi tra la frase originale e la traduzione.

È il punto in cui le traduzioni automatiche sbagliano di più ("entro le 15" -> "by 5 PM").
Se non coincidono, la frase non viene pronunciata finché non la confermi.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

_PAROLE_NUMERO = {
    "it": {"zero": 0, "due": 2, "tre": 3, "quattro": 4, "cinque": 5, "sei": 6, "sette": 7,
           "otto": 8, "nove": 9, "dieci": 10, "undici": 11, "dodici": 12, "tredici": 13, "quattordici": 14,
           "quindici": 15, "sedici": 16, "diciassette": 17, "diciotto": 18, "diciannove": 19, "venti": 20,
           "trenta": 30, "quaranta": 40, "cinquanta": 50, "cento": 100, "mille": 1000},
    "en": {"zero": 0, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
           "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
           "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30,
           "forty": 40, "fifty": 50, "hundred": 100, "thousand": 1000},
}
# "un/uno/una" e "one" sono spesso articoli ("una GPO" -> "a GPO"): valgono 1 solo se dall'altra parte c'è un 1.
_UNO_DEBOLE = {"it": {"un", "uno", "una"}, "en": {"one"}}
_DEBOLE = "~1"
_ORDINALI_EN = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8,
    "ninth": 9, "tenth": 10, "eleventh": 11, "twelfth": 12, "thirteenth": 13, "fourteenth": 14, "fifteenth": 15,
    "sixteenth": 16, "seventeenth": 17, "eighteenth": 18, "nineteenth": 19, "twentieth": 20, "thirtieth": 30,
    **{f"twenty{sep}{k}": 20 + v for sep in ("-", " ") for k, v in
       (("first", 1), ("second", 2), ("third", 3), ("fourth", 4), ("fifth", 5), ("sixth", 6), ("seventh", 7),
        ("eighth", 8), ("ninth", 9))},
    "thirty-first": 31, "thirty first": 31,
}
_ORE_PAROLA = {"mezzogiorno": 12, "mezzanotte": 0, "noon": 12, "midday": 12, "midnight": 0}
_GIORNI = {
    "lunedì": 1, "lunedi": 1, "martedì": 2, "martedi": 2, "mercoledì": 3, "mercoledi": 3, "giovedì": 4,
    "giovedi": 4, "venerdì": 5, "venerdi": 5, "sabato": 6, "domenica": 7,
    "monday": 1, "tuesday": 2, "wednesday": 3, "thursday": 4, "friday": 5, "saturday": 6, "sunday": 7,
}
_MESI = {
    "gennaio": 1, "febbraio": 2, "marzo": 3, "aprile": 4, "maggio": 5, "giugno": 6, "luglio": 7, "agosto": 8,
    "settembre": 9, "ottobre": 10, "novembre": 11, "dicembre": 12,
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
}
_NUMERO = re.compile(r"(?<![\w\[])(\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?)(?:\s?(%|percento|per cent|percent))?(?![\w\]])")
_ORARIO = re.compile(r"\b(\d{1,2})[:.](\d{2})(?:\s*(a\.?m\.?|p\.?m\.?))?(?!\d|\.\d)", re.I)
_ORA_AMPM = re.compile(r"\b(\d{1,2})\s*(a\.?m\.?|p\.?m\.?)(?!\w)", re.I)
_ORA_IT = re.compile(r"\b(?:alle|le|ore|dalle|entro le|verso le)\s+(\d{1,2})(?!\d|[:.,]\d)", re.I)
_SEGNAPOSTO = re.compile(r"\[[A-Z]+\d+\]")
_MESI_RX = "|".join(sorted(_MESI, key=len, reverse=True))
_ORD_RX = "|".join(sorted(_ORDINALI_EN, key=len, reverse=True))
_ORD_CIFRA_EN = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)\b", re.I)
_ORD_CIFRA_IT = re.compile(r"\b(\d{1,2})[°º]")
_ORD_PRIMA_DEL_MESE = re.compile(rf"\b(?:the\s+)?({_ORD_RX})\s+(?:of\s+)?({_MESI_RX})\b", re.I)
_ORD_DOPO_IL_MESE = re.compile(rf"\b({_MESI_RX})\s+(?:the\s+)?({_ORD_RX})\b", re.I)
_PRIMO_IT = re.compile(rf"\bprimo\s+({_MESI_RX})\b", re.I)
_MEZZA_IT = re.compile(r"\b(\d{1,2})\s+e\s+(mezz[ao]|un quarto|tre quarti)\b", re.I)
_POMERIGGIO_IT = re.compile(r"\b((?:alle|le|ore|dalle|verso le)\s+)(\d{1,2})((?::\d{2})?\s+(?:del pomeriggio|di sera|della sera))", re.I)
# "alle 9 e 30", "le 14 e 05": solo dopo una parola d'ora, così "tra 9 e 30 giorni" resta due numeri.
_ORA_E_MINUTI_IT = re.compile(
    r"\b((?:alle|le|ore|dalle|entro le|verso le|fino alle)\s+)([01]?\d|2[0-3])\s+e\s+([0-5]\d)\b(?!\s*(?:%|per|euro|minut))",
    re.I)
_MINUTI_IT = {"mezza": 30, "mezzo": 30, "un quarto": 15, "tre quarti": 45}


def _ordinali_in_cifre(testo: str, lingua: str) -> str:
    """'March 4th', 'the fourth of March', 'December second', 'il 1° dicembre', 'il primo dicembre' -> cifre."""
    if lingua == "en":
        testo = _ORD_CIFRA_EN.sub(r"\1", testo)
        testo = _ORD_PRIMA_DEL_MESE.sub(lambda m: f"{_ORDINALI_EN[m.group(1).lower()]} {m.group(2)}", testo)
        testo = _ORD_DOPO_IL_MESE.sub(lambda m: f"{m.group(1)} {_ORDINALI_EN[m.group(2).lower()]}", testo)
    elif lingua == "it":
        testo = _ORD_CIFRA_IT.sub(r"\1", testo)
        testo = _PRIMO_IT.sub(r"1 \1", testo)
        testo = _ORA_E_MINUTI_IT.sub(lambda m: f"{m.group(1)}{m.group(2)}:{m.group(3)}", testo)
        testo = _MEZZA_IT.sub(lambda m: f"{m.group(1)}:{_MINUTI_IT[m.group(2).lower()]:02d}", testo)
        testo = _POMERIGGIO_IT.sub(
            lambda m: f"{m.group(1)}{int(m.group(2)) + 12 if int(m.group(2)) < 12 else m.group(2)}{m.group(3)}", testo)
    return testo


@dataclass
class EsitoVerifica:
    ok: bool
    mancanti: list[str] = field(default_factory=list)
    aggiunti: list[str] = field(default_factory=list)

    @property
    def dettaglio(self) -> str:
        parti = []
        if self.mancanti:
            parti.append("nell'originale: " + ", ".join(self.mancanti))
        if self.aggiunti:
            parti.append("nella traduzione: " + ", ".join(self.aggiunti))
        return " — ".join(parti)


def _numero(testo: str, lingua: str) -> float | None:
    t = testo.replace(" ", "")
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", t):
        sep = t[len(t) - 4]
        migliaia = "." if lingua == "it" else ","
        if sep == migliaia or t.count(sep) > 1:
            return float(t.replace(sep, ""))
    try:
        return float(t.replace(",", ".")) if lingua == "it" else float(t.replace(",", ""))
    except ValueError:
        return None


def _formatta(v: float) -> str:
    return str(int(v)) if v == int(v) else f"{v:g}"


def estrai(testo: str, lingua: str) -> tuple[Counter, Counter, Counter]:
    """Restituisce (orari 'HH:MM', numeri, giorni/mesi) trovati nel testo."""
    lingua = lingua[:2].lower()
    testo = _ordinali_in_cifre(_SEGNAPOSTO.sub(" ", testo), lingua)
    orari: Counter = Counter()
    numeri: Counter = Counter()
    calendario: Counter = Counter()

    def ora(h: int, m: int = 0, ampm: str | None = None) -> str:
        if ampm:
            pm = ampm.lower().startswith("p")
            h = (h % 12) + (12 if pm else 0)
        return f"{h:02d}:{m:02d}"

    consumato = testo
    for rx in (_ORARIO,):
        for m in rx.finditer(testo):
            orari[ora(int(m.group(1)), int(m.group(2)), m.group(3))] += 1
        consumato = rx.sub(" ", consumato)
    for m in _ORA_AMPM.finditer(consumato):
        orari[ora(int(m.group(1)), 0, m.group(2))] += 1
    consumato = _ORA_AMPM.sub(" ", consumato)
    if lingua == "it":
        for m in _ORA_IT.finditer(consumato):
            orari[ora(int(m.group(1)))] += 1
        consumato = _ORA_IT.sub(" ", consumato)

    for parola in re.findall(r"[^\W\d_]+", consumato.lower()):
        if parola in _ORE_PAROLA:
            orari[ora(_ORE_PAROLA[parola])] += 1
        elif parola in _GIORNI:
            calendario[f"giorno{_GIORNI[parola]}"] += 1
        elif parola in _MESI and not (parola == "may" and lingua != "en"):
            calendario[f"mese{_MESI[parola]}"] += 1
        elif parola in _UNO_DEBOLE.get(lingua, ()):
            numeri[_DEBOLE] += 1
        elif parola in _PAROLE_NUMERO.get(lingua, {}):
            numeri[_formatta(_PAROLE_NUMERO[lingua][parola])] += 1

    for m in _NUMERO.finditer(consumato):
        v = _numero(m.group(1), lingua)
        if v is not None:
            numeri[_formatta(v) + ("%" if m.group(2) else "")] += 1
    return orari, numeri, calendario


_NOMI_CAL = {**{f"giorno{v}": k for k, v in _GIORNI.items() if k.endswith("ì") or k in ("sabato", "domenica")},
             **{f"mese{v}": k for k, v in _MESI.items() if v and k in
                ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre",
                 "ottobre", "novembre", "dicembre")}}


def confronta(originale: str, lingua_orig: str, traduzione: str, lingua_trad: str,
              solo_aggiunti: bool = False) -> EsitoVerifica:
    """solo_aggiunti=True serve per controllare una singola frase tradotta contro tutto l'originale."""
    o_or, o_num, o_cal = estrai(originale, lingua_orig)
    t_or, t_num, t_cal = estrai(traduzione, lingua_trad)

    # "le 12" (orario) e "by 12" (numero semplice) sono la stessa cosa: il numero dall'altra parte diventa orario.
    for orari_a, orari_b, num_b in ((o_or, t_or, t_num), (t_or, o_or, o_num)):
        for hhmm, n in list(orari_a.items()):
            if not hhmm.endswith(":00"):
                continue
            h = int(hhmm[:2])
            manca = n - orari_b[hhmm]
            for candidato in dict.fromkeys((str(h), str(h % 12 or 12))):
                while manca > 0 and num_b[candidato] > 0:
                    num_b[candidato] -= 1
                    orari_b[hhmm] += 1
                    manca -= 1
    # Un "1" vero può essere reso con "one"/"una" dall'altra parte; i "deboli" rimasti sono articoli.
    for num_a, num_b in ((o_num, t_num), (t_num, o_num)):
        while num_a["1"] > num_b["1"] and num_b[_DEBOLE] > 0:
            num_b[_DEBOLE] -= 1
            num_b["1"] += 1
    o_num.pop(_DEBOLE, None)
    t_num.pop(_DEBOLE, None)
    mancanti, aggiunti = [], []
    for a, b in ((o_or, t_or), (o_num, t_num), (o_cal, t_cal)):
        a, b = +a, +b
        mancanti += [_NOMI_CAL.get(k, k) for k in (a - b).elements()]
        aggiunti += [_NOMI_CAL.get(k, k) for k in (b - a).elements()]
    if solo_aggiunti:
        mancanti = []
    return EsitoVerifica(not mancanti and not aggiunti, mancanti, aggiunti)


def valori(testo: str, lingua: str) -> list[str]:
    """Le cifre, gli orari e le date di una frase, leggibili (per spiegare un avviso)."""
    orari, numeri, calendario = estrai(testo, lingua)
    numeri.pop(_DEBOLE, None)
    return [*orari.elements(), *numeri.elements(), *(_NOMI_CAL.get(k, k) for k in calendario.elements())]
