"""Lingua dell'interfaccia di Call Bridge Translator (barra, Impostazioni, configurazione guidata, messaggi).

È distinta dalle lingue della call: si può avere l'interfaccia in tedesco e tradurre una call dall'italiano al
giapponese. L'italiano è la lingua di partenza: ogni testo si scrive in italiano nel codice, dentro t(...), e il
testo italiano è anche la chiave per trovarne la traduzione. Ogni altra lingua è un file `<codice>.py` in questa
cartella con un dizionario TESTI {testo italiano: traduzione}: per aggiungere una lingua basta aggiungere un file
(e il suo nome in _NOMI_NATIVI, più DA_DESTRA se si legge da destra e il carattere in vb/tema.py).

    from vb.interfaccia import t
    etichetta.setText(t("Carico Whisper {modello}…", modello=nome))

La lingua si decide una volta per processo, al primo testo: quella scelta nelle Impostazioni
(«lingua_interfaccia»), oppure, se è vuota, quella di Windows; se Call Bridge Translator non la conosce, l'inglese. Cambiarla
vale dal prossimo avvio. Un testo che manca nel file della lingua esce in inglese (e un test lo segnala: tools/testi_mancanti.py li elenca)."""

from __future__ import annotations

import importlib
import json
import logging
import os
import sys
import threading

log = logging.getLogger("voicebridge.interfaccia")

# Codice (quello di Whisper, vb/lingue.py): nome della lingua scritto nella lingua stessa (come compare nella tendina).
# Sono le stesse 100 lingue che Call Bridge Translator sa riconoscere nelle call: tradurre i menu in una lingua che l'app non
# capisce in call servirebbe a poco.
_NOMI_NATIVI = {
    "it": "Italiano", "en": "English", "es": "Español", "fr": "Français", "de": "Deutsch", "pt": "Português",
    "zh": "中文 (简体)", "hi": "हिन्दी", "ar": "العربية", "bn": "বাংলা", "ru": "Русский", "ur": "اردو",
    "id": "Bahasa Indonesia", "ja": "日本語", "sw": "Kiswahili", "mr": "मराठी", "te": "తెలుగు", "tr": "Türkçe",
    "ta": "தமிழ்", "vi": "Tiếng Việt", "ko": "한국어",
    # dalla 1.13: tutte le altre lingue di Whisper
    "af": "Afrikaans", "am": "አማርኛ", "as": "অসমীয়া", "az": "Azərbaycanca", "ba": "Башҡортса",
    "be": "Беларуская", "bg": "Български", "bo": "བོད་སྐད་", "br": "Brezhoneg", "bs": "Bosanski",
    "ca": "Català", "cs": "Čeština", "cy": "Cymraeg", "da": "Dansk", "el": "Ελληνικά", "et": "Eesti",
    "eu": "Euskara", "fa": "فارسی", "fi": "Suomi", "fo": "Føroyskt", "gl": "Galego", "gu": "ગુજરાતી",
    "ha": "Hausa", "haw": "ʻŌlelo Hawaiʻi", "he": "עברית", "hr": "Hrvatski", "ht": "Kreyòl ayisyen",
    "hu": "Magyar", "hy": "Հայերեն", "is": "Íslenska", "jw": "Basa Jawa", "ka": "ქართული", "kk": "Қазақ тілі",
    "km": "ខ្មែរ", "kn": "ಕನ್ನಡ", "la": "Latina", "lb": "Lëtzebuergesch", "ln": "Lingála", "lo": "ລາວ",
    "lt": "Lietuvių", "lv": "Latviešu", "mg": "Malagasy", "mi": "Te reo Māori", "mk": "Македонски",
    "ml": "മലയാളം", "mn": "Монгол", "ms": "Bahasa Melayu", "mt": "Malti", "my": "မြန်မာ", "ne": "नेपाली",
    "nl": "Nederlands", "nn": "Norsk nynorsk", "no": "Norsk bokmål", "oc": "Occitan", "pa": "ਪੰਜਾਬੀ",
    "pl": "Polski", "ps": "پښتو", "ro": "Română", "sa": "संस्कृतम्", "sd": "سنڌي", "si": "සිංහල",
    "sk": "Slovenčina", "sl": "Slovenščina", "sn": "chiShona", "so": "Soomaali", "sq": "Shqip",
    "sr": "Српски", "su": "Basa Sunda", "sv": "Svenska", "tg": "Тоҷикӣ", "th": "ไทย", "tk": "Türkmençe",
    "tl": "Tagalog", "tt": "Татарча", "uk": "Українська", "uz": "Oʻzbekcha", "yi": "ייִדיש",
    "yo": "Yorùbá", "yue": "粵語 (繁體)",
}
# Dalla 1.13: altre lingue in cui sono tradotti SOLO menu e messaggi.
# Call Bridge Translator non le riconosce nelle call (Whisper non le conosce): nella tendina stanno in un gruppo a parte,
# con una nota che lo dice. Scelte per numero di parlanti, più le lingue regionali italiane. (Le varianti cinese di Taiwan,
# portoghese europeo e serbo latino stanno invece con le lingue riconosciute: vedi VARIANTI.)
SOLO_MENU = {
    "ga": "Gaeilge",
    "gd": "Gàidhlig",
    "fy": "Frysk",
    "co": "Corsu",
    "eo": "Esperanto",
    "ast": "Asturianu",
    "rm": "Rumantsch",
    "sc": "Sardu",
    "fur": "Furlan",
    "scn": "Sicilianu",
    "nap": "Napulitano",
    "vec": "Vèneto",
    "lmo": "Lombard",
    "pms": "Piemontèis",
    "lij": "Ligure",
    "an": "Aragonés",
    "wa": "Walon",
    "gv": "Gaelg",
    "kw": "Kernewek",
    "hsb": "Hornjoserbšćina",
    "szl": "Ślōnsko gŏdka",
    "csb": "Kaszëbsczi",
    "se": "Davvisámegiella",
    "rom": "Romani čhib",
    "sr_latn": "Srpski (latinica)",
    "pt_pt": "Português (Portugal)",
    "ky": "Кыргызча",
    "ug": "ئۇيغۇرچە",
    "ckb": "کوردیی ناوەندی",
    "ku": "Kurmancî",
    "cv": "Чӑвашла",
    "os": "Ирон",
    "ce": "Нохчийн",
    "sah": "Саха тыла",
    "udm": "Удмурт",
    "kv": "Коми",
    "mhr": "Марий",
    "crh": "Qırımtatarca",
    "kaa": "Qaraqalpaqsha",
    "or": "ଓଡ଼ିଆ",
    "kok": "कोंकणी",
    "mai": "मैथिली",
    "bho": "भोजपुरी",
    "sat": "ᱥᱟᱱᱛᱟᱲᱤ",
    "mni": "ꯃꯩꯇꯩꯂꯣꯟ",
    "ks": "کٲشُر",
    "doi": "डोगरी",
    "brx": "बड़ो",
    "skr": "سرائیکی",
    "dv": "ދިވެހި",
    "zh_tw": "中文 (繁體)",
    "ceb": "Cebuano",
    "ilo": "Ilokano",
    "hil": "Hiligaynon",
    "war": "Winaray",
    "pam": "Kapampangan",
    "min": "Baso Minang",
    "ban": "Basa Bali",
    "hmn": "Hmoob",
    "tpi": "Tok Pisin",
    "sm": "Gagana Samoa",
    "to": "Lea faka-Tonga",
    "fj": "Vosa Vakaviti",
    "ty": "Reo Tahiti",
    "dz": "རྫོང་ཁ",
    "ig": "Igbo",
    "zu": "isiZulu",
    "xh": "isiXhosa",
    "rw": "Ikinyarwanda",
    "rn": "Ikirundi",
    "om": "Afaan Oromoo",
    "ti": "ትግርኛ",
    "ff": "Pulaar",
    "ak": "Akan",
    "wo": "Wolof",
    "ny": "Chichewa",
    "st": "Sesotho",
    "tn": "Setswana",
    "nso": "Sesotho sa Leboa",
    "ts": "Xitsonga",
    "ss": "siSwati",
    "ve": "Tshivenḓa",
    "nd": "isiNdebele",
    "lg": "Luganda",
    "ki": "Gĩkũyũ",
    "bm": "Bamanankan",
    "ee": "Eʋegbe",
    "kab": "Taqbaylit",
    "zgh": "ⵜⴰⵎⴰⵣⵉⵖⵜ",
    "qu": "Runasimi",
    "gn": "Avañe'ẽ",
    "ay": "Aymar aru",
    "nah": "Nāhuatl",
    "yua": "Maaya t'aan",
    "quc": "K'iche'",
    "kl": "Kalaallisut",
    "iu": "ᐃᓄᒃᑎᑐᑦ",
    "chr": "ᏣᎳᎩ",
    "nv": "Diné bizaad",
    "pap": "Papiamentu",
}


def _ordine(voce: tuple[str, str]) -> tuple[int, str]:
    """Ordine della tendina: per nome nativo, senza accenti e segni iniziali (ʻŌlelo sta con le O); prima le
    scritture latine, poi le altre nell'ordine dei loro alfabeti (greco, cirillico, ebraico, arabo, indiane, …)."""
    import unicodedata
    nome = "".join(c for c in unicodedata.normalize("NFKD", voce[1]) if not unicodedata.combining(c))
    nome = nome.lstrip("ʻʼ'‘’ ").casefold()
    return (0 if nome[:1].isascii() else 1, nome)


# Nell'ordine della tendina (cento voci: si apre con la barra di scorrimento, vedi tema.tendina_scorrevole).
# Varianti di lingue che Call Bridge Translator riconosce nelle call (serbo, portoghese, cinese): stanno con quelle, non tra le
# «solo menu», perché la call in quella lingua è riconosciuta.
VARIANTI = {codice: SOLO_MENU.pop(codice) for codice in ("sr_latn", "pt_pt", "zh_tw")}
LINGUE_INTERFACCIA = {**dict(sorted({**_NOMI_NATIVI, **VARIANTI}.items(), key=_ordine)),
                      **dict(sorted(SOLO_MENU.items(), key=_ordine))}
# Nome in lettere latine (inglese) accanto alle lingue scritte con un altro alfabeto: nella tendina si trovano
# anche scrivendo «Kurd» o «Hindi», senza dover scorrere fino in fondo (banco 1.13.2: il curdo sorani era a 184/200).
NOMI_LATINI = {
    "el": "Greek", "ba": "Bashkir", "be": "Belarusian", "bg": "Bulgarian", "mk": "Macedonian", "mn": "Mongolian",
    "ru": "Russian", "sr": "Serbian", "tt": "Tatar", "tg": "Tajik", "uk": "Ukrainian", "kk": "Kazakh",
    "hy": "Armenian", "yi": "Yiddish", "he": "Hebrew", "ur": "Urdu", "ar": "Arabic", "sd": "Sindhi",
    "fa": "Persian", "ps": "Pashto", "ne": "Nepali", "mr": "Marathi", "sa": "Sanskrit", "hi": "Hindi",
    "as": "Assamese", "bn": "Bengali", "pa": "Punjabi", "gu": "Gujarati", "ta": "Tamil", "te": "Telugu",
    "kn": "Kannada", "ml": "Malayalam", "si": "Sinhala", "th": "Thai", "lo": "Lao", "bo": "Tibetan",
    "my": "Burmese", "ka": "Georgian", "ko": "Korean", "am": "Amharic", "km": "Khmer",
    "zh": "Chinese, Simplified", "zh_tw": "Chinese, Traditional", "ja": "Japanese", "yue": "Cantonese",
    "os": "Ossetian", "kv": "Komi", "ky": "Kyrgyz", "mhr": "Mari", "ce": "Chechen", "sah": "Yakut",
    "udm": "Udmurt", "cv": "Chuvash", "skr": "Saraiki", "ug": "Uyghur", "ckb": "Kurdish, Sorani",
    "ks": "Kashmiri", "dv": "Dhivehi", "kok": "Konkani", "doi": "Dogri", "brx": "Bodo", "bho": "Bhojpuri",
    "mai": "Maithili", "or": "Odia", "dz": "Dzongkha", "ti": "Tigrinya", "chr": "Cherokee", "iu": "Inuktitut",
    "sat": "Santali", "zgh": "Tamazight", "mni": "Manipuri",
}


def nome_in_tendina(codice: str) -> str:
    """Il nome nativo, più quello latino tra parentesi per gli alfabeti non latini: «کوردیی ناوەندی (Kurdish, Sorani)»."""
    nome = LINGUE_INTERFACCIA.get(codice, codice)
    latino = NOMI_LATINI.get(codice)
    return f"{nome} ({latino})" if latino else nome


SOLO_MENU_INTESTAZIONE = "#solo_menu"   # voce non sceglibile che separa i due gruppi nella tendina
# Scritte da destra a sinistra: l'interfaccia si specchia.
DA_DESTRA = frozenset({"ar", "ur", "fa", "he", "ps", "sd", "yi", "ug", "ckb", "ks", "skr", "dv"})
# Traduzioni dei menu fatte con l'intelligenza artificiale (tranne l'italiano, che è l'originale) e nessuna ancora
# rivista da un madrelingua. Qui quelle che il traduttore stesso ha giudicato solide (lingue con molto materiale e un
# Windows tradotto da cui prendere i termini); le altre, nell'app, hanno una nota «da rivedere» sotto la tendina, e
# il README lo dice. Quando un madrelingua ne rivede una, si sposta qui.
AFFIDABILI = frozenset({
    "it", "en", "es", "fr", "de", "pt", "zh", "ja", "ko", "ru", "ar", "hi", "tr", "vi",
    "bg", "bs", "ca", "cs", "da", "el", "fa", "gl", "he", "hr", "lt", "lv", "mk", "ms", "nl", "no", "pl", "ro",
    "sk", "sl", "sr", "sv", "th", "uk",
    # Varianti ricavate da file già affidabili: serbo latino (da sr), portoghese europeo (da pt),
    # cinese tradizionale di Taiwan (da zh, con i termini di Windows zh-TW).
    "sr_latn", "pt_pt", "zh_tw",
})
# Codici di Windows diversi da quelli di Whisper.
_DA_WINDOWS = {"nb": "no", "jv": "jw", "fil": "tl", "iw": "he", "zh_hk": "yue", "zh_mo": "yue", "zh_tw": "zh_tw",
               "pt_pt": "pt_pt", "ku": "ku", "quz": "qu", "qut": "quc", "prs": "fa"}
RIPIEGO = "en"
VARIABILE = "CALLBRIDGE_LINGUA_INTERFACCIA"   # forza una lingua senza toccare le impostazioni (prove, configurazione)
COME_WINDOWS = "windows"
_lingua: str | None = None
_testi: dict[str, str] = {}
_lock = threading.Lock()


def lingua_di_windows() -> str:
    """Il codice a due lettere della lingua dell'interfaccia di Windows ("" se non si sa)."""
    if sys.platform != "win32":
        return ""
    try:
        import ctypes
        import locale
        lcid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        nome = locale.windows_locale.get(lcid, "").lower()
        return codice_da_windows(nome)
    except Exception:  # noqa: BLE001
        return ""


def codice_da_windows(nome: str) -> str:
    """«it_IT» -> «it», «nb_NO» -> «no», «zh_HK» -> «yue»: il codice che usa Call Bridge Translator."""
    nome = nome.lower()
    for chiave in (nome, nome.split("_")[0]):
        if chiave in _DA_WINDOWS:
            return _DA_WINDOWS[chiave]
    return nome.split("_")[0]


def scegli(preferita: str, sistema: str) -> str:
    """La lingua da usare: quella scelta se c'è, altrimenti quella del sistema se c'è, altrimenti l'inglese."""
    for codice in (preferita, sistema):
        if codice and codice in LINGUE_INTERFACCIA:
            return codice
    return RIPIEGO


def _file_impostazioni():
    """impostazioni.json letto da qui senza passare da vb.impostazioni: i testi si chiedono già mentre quel modulo
    si carica, e la cartella dati non va spostata (migrazione) solo per sapere la lingua."""
    from pathlib import Path
    base = Path(os.environ.get("APPDATA") or os.path.expanduser("~/.config"))
    for nome in ("CallBridgeTranslator", "CallBridge", "VoiceBridge"):   # nuovo, poi i nomi di prima
        percorso = base / nome / "impostazioni.json"
        if percorso.is_file():
            return percorso
    return None


def _preferita_salvata() -> str:
    """«lingua_interfaccia» dalle impostazioni salvate."""
    percorso = _file_impostazioni()
    if percorso is None:
        return ""   # prima installazione
    try:
        dati = json.loads(percorso.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - file illeggibile
        return ""
    if not isinstance(dati, dict):
        return ""
    if "lingua_interfaccia" not in dati:
        return "it"   # impostazioni di una versione senza lingue dell'interfaccia: era tutto in italiano
    valore = dati.get("lingua_interfaccia")
    return valore if isinstance(valore, str) else ""


def _decidi() -> str:
    forzata = os.environ.get(VARIABILE, "")
    if forzata == COME_WINDOWS:
        return scegli("", lingua_di_windows())
    if forzata:
        return scegli(forzata, "")
    if sys.platform != "win32":
        return scegli(_preferita_salvata() or "it", "")   # fuori da Windows (sviluppo, prove): italiano
    return scegli(_preferita_salvata(), lingua_di_windows())


_NIENTE = object()


def _file_testi(codice: str) -> dict[str, str]:
    # Importare vb.interfaccia.<codice> lega il modulo come attributo del pacchetto: con «os» (osseto)
    # coprirebbe il modulo os usato qui sopra. Rimettiamo il nome di prima.
    precedente = globals().get(codice, _NIENTE)
    try:
        modulo = importlib.import_module(f"{__name__}.{codice}")
        if precedente is not _NIENTE and precedente is not modulo:
            globals()[codice] = precedente
        return dict(getattr(modulo, "TESTI", {}))
    except ImportError:
        log.warning("lingua dell'interfaccia %s non trovata", codice)
        return {}


def carica_testi(codice: str) -> dict[str, str]:
    """I testi di una lingua. Un testo nuovo non ancora tradotto in quella lingua esce in inglese (non in italiano):
    l'inglese lo capiscono più persone, e il file inglese è sempre completo (un test lo controlla)."""
    if codice == "it":
        return {}
    testi = _file_testi(codice)
    if codice != RIPIEGO:
        testi = {**_file_testi(RIPIEGO), **testi}
    return testi


def testi_mancanti(codice: str, chiavi) -> list[str]:
    """I testi (chiavi italiane) che il file di una lingua non traduce ancora: oggi escono in inglese."""
    if codice == "it":
        return []
    propri = _file_testi(codice)
    return sorted(k for k in chiavi if k not in propri)


def imposta(codice: str) -> str:
    """Fissa la lingua e ritraduce i testi fissi dei moduli (vedi `testi_fissi`). Restituisce quella usata davvero.
    Dalla 1.12.4 si chiama anche a programma aperto: la lingua scelta in Impostazioni si vede subito."""
    global _lingua, _testi
    with _lock:
        _lingua = scegli(codice, "")
        _testi = carica_testi(_lingua)
        scelta = _lingua
    for ricalcola in list(_testi_fissi):
        ricalcola()
    return scelta


_testi_fissi: list = []


def testi_fissi(spazio: dict):
    """Per i testi scritti una volta in cima a un modulo (etichette, elenchi a discesa): la funzione decorata
    restituisce {nome: valore} e i valori finiscono nel modulo adesso e di nuovo a ogni cambio di lingua.
    I dizionari si aggiornano sul posto, così vale anche per chi li ha importati con «from … import»."""
    def registra(funzione):
        def ricalcola():
            for nome, valore in funzione().items():
                vecchio = spazio.get(nome)
                if isinstance(vecchio, dict) and isinstance(valore, dict):
                    vecchio.clear()
                    vecchio.update(valore)
                else:
                    spazio[nome] = valore
        ricalcola()
        _testi_fissi.append(ricalcola)
        return funzione
    return registra


def lingua() -> str:
    global _lingua, _testi
    if _lingua is None:
        with _lock:
            if _lingua is None:
                scelta = _decidi()
                _testi = carica_testi(scelta)
                _lingua = scelta
    return _lingua


def lingua_per(preferita: str) -> str:
    """La lingua che userebbe un avvio con `preferita` nelle impostazioni ("" = come Windows)."""
    if sys.platform != "win32":
        return scegli(preferita or "it", "")
    return scegli(preferita, lingua_di_windows())


def t_in(codice: str, testo: str, /, **valori) -> str:
    """Il testo in una lingua precisa, non in quella di questo processo: per dire nella lingua appena scelta che
    serve riavviare (prova 1.12.3: si cambiava lingua e non succedeva niente)."""
    tradotto = carica_testi(codice).get(testo, testo)
    try:
        return tradotto.format(**valori) if valori else tradotto
    except (KeyError, IndexError, ValueError):
        return testo.format(**valori) if valori else testo


def da_destra() -> bool:
    return lingua() in DA_DESTRA


def solo_menu(codice: str) -> bool:
    """Lingua in cui sono tradotti solo i menu: Call Bridge Translator non la riconosce nelle call."""
    return codice in SOLO_MENU


def da_rivedere(codice: str) -> bool:
    """La traduzione dei menu in questa lingua va ancora fatta rivedere a un madrelingua."""
    return codice in LINGUE_INTERFACCIA and codice not in AFFIDABILI


COPPIA_NEI_TESTI = "IT | EN"


def sigla_coppia(mia: str, loro: str) -> str:
    """La coppia come la mostra il pulsante della barra: «EN | YUE»."""
    return f"{(mia or 'it').upper()} | {(loro or 'en').upper()}"


def con_coppia(testo: str, mia: str, loro: str) -> str:
    """I testi che citano il pulsante della barra lo scrivono «IT | EN» in tutte le lingue: qui diventa la coppia
    scelta. La sigla resta fuori dalle traduzioni, così vale per ogni lingua senza ritradurre niente."""
    return testo.replace(COPPIA_NEI_TESTI, sigla_coppia(mia, loro))


def t(testo: str, /, **valori) -> str:
    """Il testo nella lingua dell'interfaccia. I {nomi} tra graffe si riempiono con `valori`."""
    lingua()
    tradotto = _testi.get(testo, testo)
    if not valori:
        return tradotto
    try:
        return tradotto.format(**valori)
    except (KeyError, IndexError, ValueError):
        log.warning("traduzione con segnaposto sbagliati: uso l'italiano")
        return testo.format(**valori)
