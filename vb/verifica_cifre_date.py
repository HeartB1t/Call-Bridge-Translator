"""Confronta numeri, orari, giorni e mesi tra la frase originale e la traduzione.

È il punto in cui le traduzioni automatiche sbagliano di più ("entro le 15" -> "by 5 PM").
Se non coincidono, la frase non viene pronunciata finché non la confermi.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from .interfaccia import t as _t

_PAROLE_NUMERO = {
    "it": {"zero": 0, "due": 2, "tre": 3, "quattro": 4, "cinque": 5, "sei": 6, "sette": 7,
           "otto": 8, "nove": 9, "dieci": 10, "undici": 11, "dodici": 12, "tredici": 13, "quattordici": 14,
           "quindici": 15, "sedici": 16, "diciassette": 17, "diciotto": 18, "diciannove": 19, "venti": 20,
           "trenta": 30, "quaranta": 40, "cinquanta": 50, "cento": 100, "mille": 1000},
    "en": {"zero": 0, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
           "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
           "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30,
           "forty": 40, "fifty": 50, "hundred": 100, "thousand": 1000,
           "twice": 2, "thrice": 3},   # «due volte» -> «twice» (prova 1.11.97: trattenuta per «manca 2»)
    # 1.10: francese, tedesco, spagnolo, portoghese (numeri composti col trattino: vedi _COMPOSTI)
    "fr": {"zéro": 0, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8,
           "dix": 10, "onze": 11, "douze": 12, "treize": 13, "quatorze": 14, "quinze": 15, "seize": 16,
           "vingt": 20, "trente": 30, "quarante": 40, "cinquante": 50, "soixante": 60, "cent": 100, "mille": 1000},
    "de": {"zwei": 2, "zwo": 2, "drei": 3, "vier": 4, "fünf": 5, "sechs": 6, "sieben": 7, "acht": 8,
           "neun": 9, "zehn": 10, "elf": 11, "zwölf": 12, "dreizehn": 13, "vierzehn": 14, "fünfzehn": 15,
           "sechzehn": 16, "siebzehn": 17, "achtzehn": 18, "neunzehn": 19, "zwanzig": 20, "dreißig": 30,
           "vierzig": 40, "fünfzig": 50, "hundert": 100, "tausend": 1000, "zweimal": 2, "dreimal": 3},
    "es": {"cero": 0, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8,
           "nueve": 9, "diez": 10, "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15,
           "dieciséis": 16, "dieciseis": 16, "diecisiete": 17, "dieciocho": 18, "diecinueve": 19, "veinte": 20,
           "treinta": 30, "cuarenta": 40, "cincuenta": 50, "cien": 100, "ciento": 100, "mil": 1000},
    "pt": {"zero": 0, "dois": 2, "duas": 2, "três": 3, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6,
           "sete": 7, "oito": 8, "nove": 9, "dez": 10, "onze": 11, "doze": 12, "treze": 13, "catorze": 14,
           "quatorze": 14, "quinze": 15, "dezasseis": 16, "dezesseis": 16, "dezassete": 17, "dezessete": 17,
           "dezoito": 18, "dezanove": 19, "dezenove": 19, "vinte": 20, "trinta": 30, "quarenta": 40,
           "cinquenta": 50, "cem": 100, "cento": 100, "mil": 1000},
}
# Parole che spesso NON sono numeri: articoli ("una GPO" -> "a GPO"), "neuf" (= nuovo), "null" in informatica.
# Valgono quel numero solo se dall'altra parte c'è proprio quel numero.
_DEBOLI = {
    "it": {"un": 1, "uno": 1, "una": 1}, "en": {"one": 1},
    "fr": {"un": 1, "une": 1, "neuf": 9}, "es": {"un": 1, "uno": 1, "una": 1}, "pt": {"um": 1, "uma": 1},
    "de": {"ein": 1, "eine": 1, "einen": 1, "einem": 1, "einer": 1, "eines": 1, "eins": 1, "null": 0},
}
# Numeri composti col trattino, da leggere prima di spezzare in parole ("dix-sept" non è 10 + 7).
_COMPOSTI = {
    "fr": {"quatre-vingt-dix": 90, "soixante-dix": 70, "quatre-vingts": 80, "quatre-vingt": 80, "dix-sept": 17,
           "dix-huit": 18, "dix-neuf": 19},
}
_COMPOSTI_RX = {lingua: re.compile(r"\b(" + "|".join(sorted(v, key=len, reverse=True)) + r")\b", re.I)
                for lingua, v in _COMPOSTI.items()}
# Lingue che scrivono i decimali con la virgola (1,5) e le migliaia col punto (1.000).
_VIRGOLA_DECIMALE = frozenset({"it", "fr", "de", "es", "pt"})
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
# Giorni e mesi delle altre lingue: valgono solo nella loro lingua ("mai" è maggio in francese e tedesco, ma in
# italiano vuol dire «mai»). Italiano e inglese valgono in tutte: chi parla mescola spesso («entro monday»).
_CALENDARIO_LINGUA = {
    "fr": ({"lundi": 1, "mardi": 2, "mercredi": 3, "jeudi": 4, "vendredi": 5, "samedi": 6, "dimanche": 7},
           {"janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
            "août": 8, "aout": 8, "septembre": 9, "octobre": 10, "décembre": 12, "decembre": 12}),
    "de": ({"montag": 1, "dienstag": 2, "mittwoch": 3, "donnerstag": 4, "freitag": 5, "samstag": 6,
            "sonnabend": 6, "sonntag": 7},
           {"januar": 1, "jänner": 1, "februar": 2, "märz": 3, "maerz": 3, "mai": 5, "juni": 6, "juli": 7,
            "oktober": 10, "dezember": 12}),
    "es": ({"lunes": 1, "martes": 2, "miércoles": 3, "miercoles": 3, "jueves": 4, "viernes": 5, "sábado": 6,
            "sabado": 6, "domingo": 7},
           {"enero": 1, "febrero": 2, "abril": 4, "mayo": 5, "junio": 6, "julio": 7, "septiembre": 9,
            "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12}),
    "pt": ({"sábado": 6, "sabado": 6, "domingo": 7},   # gli altri giorni solo con «-feira»: vedi _FEIRA
           {"janeiro": 1, "fevereiro": 2, "março": 3, "marco": 3, "abril": 4, "maio": 5, "junho": 6, "julho": 7,
            "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12}),
}
# Tedesco: il giorno si attacca ad altre parole («montags» = di lunedì, «Montagmorgen», «dienstagabends»). Prova
# 1.11.98: «montags» non era riconosciuto e la frase restava trattenuta con «manca lunedì».
_CODE_GIORNO_DE = ("", "s", "morgen", "morgens", "vormittag", "vormittags", "mittag", "mittags", "nachmittag",
                   "nachmittags", "abend", "abends", "nacht", "nachts")


def _giorno(parola: str, giorni_lingua: dict[str, int], lingua: str) -> int | None:
    """Il giorno della settimana (1-7) che `parola` nomina, anche in forma avverbiale o al plurale; None se no."""
    if parola in giorni_lingua or parola in _GIORNI:
        return giorni_lingua.get(parola) or _GIORNI[parola]
    if lingua == "de":
        for nome, n in giorni_lingua.items():
            if parola.startswith(nome) and parola[len(nome):] in _CODE_GIORNO_DE:
                return n
    if parola.endswith("s") and parola[:-1] in _GIORNI and parola[:-1].endswith("day"):   # «on Mondays»
        return _GIORNI[parola[:-1]]
    return None


_FEIRA = re.compile(r"\b(segunda|terça|terca|quarta|quinta|sexta)(?:-|\s)feira\b", re.I)
_FEIRA_GIORNO = {"segunda": 1, "terça": 2, "terca": 2, "quarta": 3, "quinta": 4, "sexta": 5}
_ORA_H = re.compile(r"\b([01]?\d|2[0-3])\s?h(?:\s?([0-5]\d))?(?:\s?min)?(?![\w])", re.I)   # 15h, 15h30, 15 h 30
_ORD_CIFRA_FR = re.compile(r"\b(\d{1,2})(?:er|re|e|ème|eme)\b", re.I)
_NUMERO = re.compile(r"(?<![\w\[])(\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?)(?:\s?(%|percento|per cent|percent))?(?![\w\]])")
_ORARIO = re.compile(r"\b(\d{1,2})[:.](\d{2})(?:\s*(a\.?m\.?|p\.?m\.?))?(?!\d|\.\d)", re.I)
_ORA_AMPM = re.compile(r"\b(\d{1,2})\s*(a\.?m\.?|p\.?m\.?)(?!\w)", re.I)
_ORA_IT = re.compile(r"\b(?:alle|le|ore|dalle|entro le|verso le)\s+(\d{1,2})(?!\d|[:.,]\d)", re.I)
_MIGLIAIA_SPAZIO = re.compile(r"(?<![\d.,])(\d{1,3})[ \u00a0\u202f](\d{3})(?![\d])")
_MIGLIAIA_SPAZIO_STRETTO = re.compile(r"(?<![\d.,])(\d{1,3})[\u00a0\u202f](\d{3})(?![\d])")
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
    elif lingua == "fr":
        testo = _ORD_CIFRA_FR.sub(r"\1", testo)
    elif lingua in ("es", "pt"):
        testo = _ORD_CIFRA_IT.sub(r"\1", testo)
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
            parti.append(_t("nell'originale: {cifre}", cifre=", ".join(self.mancanti)))
        if self.aggiunti:
            parti.append(_t("nella traduzione: {cifre}", cifre=", ".join(self.aggiunti)))
        return "; ".join(parti)


def _numero(testo: str, lingua: str) -> float | None:
    t = testo.replace(" ", "")
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", t):
        sep = t[len(t) - 4]
        migliaia = "." if lingua in _VIRGOLA_DECIMALE else ","
        if sep == migliaia or t.count(sep) > 1:
            return float(t.replace(sep, ""))
    try:
        return float(t.replace(",", ".")) if lingua in _VIRGOLA_DECIMALE else float(t.replace(",", ""))
    except ValueError:
        return None


def _formatta(v: float) -> str:
    return str(int(v)) if v == int(v) else f"{v:g}"


def estrai(testo: str, lingua: str) -> tuple[Counter, Counter, Counter]:
    """Restituisce (orari 'HH:MM', numeri, giorni/mesi) trovati nel testo."""
    lingua = lingua[:2].lower()
    testo = _ordinali_in_cifre(_SEGNAPOSTO.sub(" ", testo), lingua)
    # Migliaia separate da uno spazio: «45 000» (francese; spazio sottile ovunque). Prova 1.11.97: letto «45, 0».
    testo = (_MIGLIAIA_SPAZIO if lingua == "fr" else _MIGLIAIA_SPAZIO_STRETTO).sub(r"\1\2", testo)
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
    if lingua in ("fr", "pt"):
        for m in _ORA_H.finditer(consumato):
            orari[ora(int(m.group(1)), int(m.group(2) or 0))] += 1
        consumato = _ORA_H.sub(" ", consumato)
    if lingua == "pt":
        for m in _FEIRA.finditer(consumato):
            calendario[f"giorno{_FEIRA_GIORNO[m.group(1).lower()]}"] += 1
        consumato = _FEIRA.sub(" ", consumato)
    if lingua in _COMPOSTI_RX:
        for m in _COMPOSTI_RX[lingua].finditer(consumato):
            numeri[_formatta(_COMPOSTI[lingua][m.group(1).lower()])] += 1
        consumato = _COMPOSTI_RX[lingua].sub(" ", consumato)

    giorni_lingua, mesi_lingua = _CALENDARIO_LINGUA.get(lingua, ({}, {}))
    deboli = _DEBOLI.get(lingua, {})
    for parola in re.findall(r"[^\W\d_]+", consumato.lower()):
        if parola in _ORE_PAROLA:
            orari[ora(_ORE_PAROLA[parola])] += 1
        elif (giorno := _giorno(parola, giorni_lingua, lingua)) is not None:
            calendario[f"giorno{giorno}"] += 1
        elif parola in mesi_lingua:
            calendario[f"mese{mesi_lingua[parola]}"] += 1
        elif parola in _MESI and not (parola == "may" and lingua != "en"):
            calendario[f"mese{_MESI[parola]}"] += 1
        elif parola in deboli:
            numeri[f"~{deboli[parola]}"] += 1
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
        for debole in [k for k in num_b if k.startswith("~")]:
            v = debole[1:]
            while num_a[v] > num_b[v] and num_b[debole] > 0:
                num_b[debole] -= 1
                num_b[v] += 1
    for num in (o_num, t_num):
        for debole in [k for k in num if k.startswith("~")]:
            del num[debole]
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
    for debole in [k for k in numeri if k.startswith("~")]:
        del numeri[debole]
    return [*orari.elements(), *numeri.elements(), *(_NOMI_CAL.get(k, k) for k in calendario.elements())]
