"""Le lingue di Call Bridge Translator: tutte quelle che Whisper riconosce, a livelli dichiarati.

Il tetto vero non è la potenza del PC ma ciò che i modelli conoscono:
- Whisper riconosce queste 100 lingue (elenco di faster-whisper), con qualità molto diversa tra l'una e l'altra;
- la traduzione (qwen3 in locale, Claude in cloud) le copre quasi tutte, ma è misurata solo per italiano e inglese;
- la voce locale (Piper) esiste solo per alcune, e si scarica solo se la sua impronta SHA-256 è fissata nel codice;
- il controllo di cifre e date sa leggere i numeri scritti a parole solo in alcune lingue.

Livelli, dal più completo:
- «completo»: voce locale + controllo di cifre e date;
- «voce locale»: voce locale, ma senza controllo delle cifre;
- «sottotitoli»: riconoscimento e traduzione; la voce verso la call è quella di Windows (se ne ha una per la
  lingua) o ElevenLabs se l'hai scelto.
"""
from __future__ import annotations

from dataclasses import dataclass
from .interfaccia import t as _t

# codice Whisper: (nome italiano, nome inglese per le istruzioni al traduttore)
_NOMI: dict[str, tuple[str, str]] = {
    "af": ("Afrikaans", "Afrikaans"), "am": ("Amarico", "Amharic"), "ar": ("Arabo", "Arabic"),
    "as": ("Assamese", "Assamese"), "az": ("Azero", "Azerbaijani"), "ba": ("Baschiro", "Bashkir"),
    "be": ("Bielorusso", "Belarusian"), "bg": ("Bulgaro", "Bulgarian"), "bn": ("Bengalese", "Bengali"),
    "bo": ("Tibetano", "Tibetan"), "br": ("Bretone", "Breton"), "bs": ("Bosniaco", "Bosnian"),
    "ca": ("Catalano", "Catalan"), "cs": ("Ceco", "Czech"), "cy": ("Gallese", "Welsh"),
    "da": ("Danese", "Danish"), "de": ("Tedesco", "German"), "el": ("Greco", "Greek"),
    "en": ("Inglese", "English"), "es": ("Spagnolo", "Spanish"), "et": ("Estone", "Estonian"),
    "eu": ("Basco", "Basque"), "fa": ("Persiano", "Persian"), "fi": ("Finlandese", "Finnish"),
    "fo": ("Faroese", "Faroese"), "fr": ("Francese", "French"), "gl": ("Galiziano", "Galician"),
    "gu": ("Gujarati", "Gujarati"), "ha": ("Hausa", "Hausa"), "haw": ("Hawaiano", "Hawaiian"),
    "he": ("Ebraico", "Hebrew"), "hi": ("Hindi", "Hindi"), "hr": ("Croato", "Croatian"),
    "ht": ("Creolo haitiano", "Haitian Creole"), "hu": ("Ungherese", "Hungarian"), "hy": ("Armeno", "Armenian"),
    "id": ("Indonesiano", "Indonesian"), "is": ("Islandese", "Icelandic"), "it": ("Italiano", "Italian"),
    "ja": ("Giapponese", "Japanese"), "jw": ("Giavanese", "Javanese"), "ka": ("Georgiano", "Georgian"),
    "kk": ("Kazako", "Kazakh"), "km": ("Khmer", "Khmer"), "kn": ("Kannada", "Kannada"),
    "ko": ("Coreano", "Korean"), "la": ("Latino", "Latin"), "lb": ("Lussemburghese", "Luxembourgish"),
    "ln": ("Lingala", "Lingala"), "lo": ("Lao", "Lao"), "lt": ("Lituano", "Lithuanian"),
    "lv": ("Lettone", "Latvian"), "mg": ("Malgascio", "Malagasy"), "mi": ("Maori", "Maori"),
    "mk": ("Macedone", "Macedonian"), "ml": ("Malayalam", "Malayalam"), "mn": ("Mongolo", "Mongolian"),
    "mr": ("Marathi", "Marathi"), "ms": ("Malese", "Malay"), "mt": ("Maltese", "Maltese"),
    "my": ("Birmano", "Burmese"), "ne": ("Nepalese", "Nepali"), "nl": ("Olandese", "Dutch"),
    "nn": ("Norvegese nynorsk", "Norwegian Nynorsk"), "no": ("Norvegese", "Norwegian"),
    "oc": ("Occitano", "Occitan"), "pa": ("Punjabi", "Punjabi"), "pl": ("Polacco", "Polish"),
    "ps": ("Pashto", "Pashto"), "pt": ("Portoghese", "Portuguese"), "ro": ("Rumeno", "Romanian"),
    "ru": ("Russo", "Russian"), "sa": ("Sanscrito", "Sanskrit"), "sd": ("Sindhi", "Sindhi"),
    "si": ("Singalese", "Sinhala"), "sk": ("Slovacco", "Slovak"), "sl": ("Sloveno", "Slovenian"),
    "sn": ("Shona", "Shona"), "so": ("Somalo", "Somali"), "sq": ("Albanese", "Albanian"),
    "sr": ("Serbo", "Serbian"), "su": ("Sundanese", "Sundanese"), "sv": ("Svedese", "Swedish"),
    "sw": ("Swahili", "Swahili"), "ta": ("Tamil", "Tamil"), "te": ("Telugu", "Telugu"),
    "tg": ("Tagico", "Tajik"), "th": ("Thailandese", "Thai"), "tk": ("Turkmeno", "Turkmen"),
    "tl": ("Tagalog", "Tagalog"), "tr": ("Turco", "Turkish"), "tt": ("Tataro", "Tatar"),
    "uk": ("Ucraino", "Ukrainian"), "ur": ("Urdu", "Urdu"), "uz": ("Uzbeco", "Uzbek"),
    "vi": ("Vietnamita", "Vietnamese"), "yi": ("Yiddish", "Yiddish"), "yo": ("Yoruba", "Yoruba"),
    "zh": ("Cinese", "Chinese"), "yue": ("Cantonese", "Cantonese"),
}

# Lingue in cui il controllo di cifre e date sa leggere numeri, giorni e mesi scritti a parole
# (vb/verifica_cifre_date.py). Per una coppia fuori da qui il controllo si spegne da solo: con una lingua che
# non sa leggere, «trois serveurs» -> «three servers» sembrerebbe un 3 aggiunto e la frase verrebbe fermata.
LINGUE_CIFRE = frozenset({"it", "en", "fr", "de", "es", "pt"})

# Lingue in cui la traduzione è stata misurata e regge (almeno 9 frasi su 10 corrette, cifre e date giuste):
# it/en dalla 1.6.1 (72 prove); francese, tedesco e spagnolo nella prova multilingua della 1.11.97. Tutte le altre
# sono «sperimentali»: non misurate, oppure misurate sotto la soglia (portoghese 7/10: «sexta-feira» -> «sabato»;
# cinese circa 7/10).
LINGUE_MISURATE = frozenset({"it", "en", "fr", "de", "es"})

PRIME = ("it", "en", "fr", "de", "es", "pt")   # in cima agli elenchi: le lingue a livello completo


@dataclass(frozen=True)
class Livello:
    chiave: str      # "completo" | "voce" | "sottotitoli"
    nome: str
    mancano: tuple[str, ...]


def nome(codice: str) -> str:
    """Il nome della lingua nella lingua dell'interfaccia (le chiavi sono i nomi italiani di _NOMI)."""
    return _t(_NOMI[codice][0]) if codice in _NOMI else codice


def nome_inglese(codice: str) -> str:
    return _NOMI.get(codice, (codice, codice))[1]


def elenco() -> dict[str, str]:
    """{codice: nome italiano}: prima le lingue complete, poi tutte le altre in ordine alfabetico."""
    resto = sorted((c for c in _NOMI if c not in PRIME), key=lambda c: _NOMI[c][0])
    return {c: _NOMI[c][0] for c in (*PRIME, *resto)}


def ha_voce_locale(codice: str) -> bool:
    from .scaricamento import voce_piper_per
    return voce_piper_per(codice) is not None


def sperimentale(codice: str) -> bool:
    return codice not in LINGUE_MISURATE


def nome_in_elenco(codice: str) -> str:
    """Il nome come compare negli elenchi delle lingue: «Portoghese (sperimentale)»."""
    return nome(codice) + (_t(" (sperimentale)") if sperimentale(codice) else "")


def elenco_con_livello() -> dict[str, str]:
    return {c: nome_in_elenco(c) for c in elenco()}


def livello(codice: str) -> Livello:
    voce, cifre = ha_voce_locale(codice), codice in LINGUE_CIFRE
    mancano = tuple(m for m, c in ((_t("voce locale"), voce), (_t("controllo cifre e date"), cifre)) if not c)
    if voce and cifre:
        return Livello("completo", "completo", mancano)
    if voce:
        return Livello("voce", _t("voce locale"), mancano)
    return Livello("sottotitoli", "sottotitoli e traduzione", mancano)


def cifre_verificabili(da: str, a: str) -> bool:
    return da in LINGUE_CIFRE and a in LINGUE_CIFRE


def descrivi_coppia(mia: str, loro: str) -> str:
    """Cosa funziona davvero con questa coppia, detto senza far passare una lingua per equivalente."""
    righe = []
    if not ha_voce_locale(loro):
        righe.append(_t("Verso la call: nessuna voce locale per {nome}; si usa la voce di Windows (se ne ha una per quella lingua) o ElevenLabs se l'hai scelto. I sottotitoli funzionano.", nome=nome(loro)))
    if not ha_voce_locale(mia):
        righe.append(_t('Interprete in cuffia: nessuna voce locale per {nome}.', nome=nome(mia)))
    if not cifre_verificabili(mia, loro):
        righe.append(_t("Controllo di cifre e date spento per questa coppia: sa leggere i numeri solo in {lingue}.",
                        lingue=", ".join(nome(c) for c in PRIME)))
    non_misurate = [nome(c) for c in (mia, loro) if sperimentale(c)]
    if non_misurate:
        righe.append(_t('Sperimentale: {join}. La traduzione non è stata misurata o non ha raggiunto 9 frasi giuste su 10: controlla le frasi, soprattutto giorni, cifre e date.', join=', '.join(non_misurate)))
    return "\n".join(righe) if righe else _t("Livello completo: voce locale e controllo di cifre e date.")
