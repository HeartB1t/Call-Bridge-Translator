"""Scrive lingue_setup.nsh: le lingue del setup NSIS e i suoi testi, presi dai file di vb/interfaccia.

    python3 installer/lingue_setup.py > lingue_setup.nsh

I testi del setup si scrivono qui in italiano (TESTI_SETUP); le traduzioni stanno negli stessi file delle altre
(vb/interfaccia/<codice>.py), con il testo italiano come chiave. NSIS non ha tutte le lingue dell'app: per quelle
che mancano il setup è in inglese (la prima lingua caricata è quella di ripiego). Il nome «Configura Call Bridge Translator»
resta uguale in ogni lingua: è il nome del collegamento nel menu Start."""
from __future__ import annotations

import sys
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent

# codice dell'app -> nome della lingua in NSIS (Contrib/Language files). L'inglese per primo: è il ripiego.
LINGUE_NSIS = {
    "en": "English", "it": "Italian", "es": "Spanish", "fr": "French", "de": "German", "pt": "PortugueseBR",
    "zh": "SimpChinese", "hi": "Hindi", "ar": "Arabic", "ru": "Russian", "id": "Indonesian", "ja": "Japanese",
    "tr": "Turkish", "vi": "Vietnamese", "ko": "Korean",
    # dalla 1.13: le altre lingue dell'app che NSIS 3.09 ha (Contrib/Language files)
    "af": "Afrikaans", "sq": "Albanian", "hy": "Armenian", "eu": "Basque", "be": "Belarusian", "bs": "Bosnian",
    "br": "Breton", "bg": "Bulgarian", "ca": "Catalan", "hr": "Croatian", "cs": "Czech", "da": "Danish",
    "nl": "Dutch", "et": "Estonian", "fa": "Farsi", "fi": "Finnish", "gl": "Galician", "ka": "Georgian",
    "el": "Greek", "he": "Hebrew", "hu": "Hungarian", "is": "Icelandic", "lv": "Latvian", "lt": "Lithuanian",
    "lb": "Luxembourgish", "mk": "Macedonian", "ms": "Malay", "mn": "Mongolian", "no": "Norwegian",
    "nn": "NorwegianNynorsk", "ps": "Pashto", "pl": "Polish", "ro": "Romanian", "sr": "Serbian", "sk": "Slovak",
    "sl": "Slovenian", "sv": "Swedish", "tt": "Tatar", "th": "Thai", "uk": "Ukrainian", "uz": "Uzbek",
    "cy": "Welsh", "zh_tw": "TradChinese",
    # lingue «solo menu»: «TradChinese» va al cinese di Taiwan (più parlanti); il cantonese resta in inglese
    "ga": "Irish", "gd": "ScotsGaelic", "co": "Corsican", "eo": "Esperanto", "ast": "Asturian", "ku": "Kurdish",
    "sr_latn": "SerbianLatin", "pt_pt": "Portuguese",
}

TESTI_SETUP = {
    "TITOLO_BENVENUTO": "Installazione di Call Bridge Translator",
    "TESTO_BENVENUTO": "Call Bridge Translator traduce le tue videochiamate in tempo reale, sul tuo PC.$\\r$\\n$\\r$\\nIl setup "
                       "installa i componenti che servono (scaricandoli dai siti ufficiali e controllandone la firma "
                       "digitale) e poi apre la configurazione guidata: microfono, cuffie, cavi audio virtuali, "
                       "modello di traduzione e istruzioni per Zoom, Teams e Meet.$\\r$\\n$\\r$\\nServe la "
                       "connessione a Internet durante l'installazione. Dopo, Call Bridge Translator lavora in «solo locale»: "
                       "niente esce dal PC.",
    "SOLO_64_BIT": "Call Bridge Translator richiede Windows a 64 bit.",
    "CHIUDO_BARRA": "Chiudo Call Bridge Translator se è aperto…",
    "CARTELLA_NON_SPOSTATA": "Non riesco a spostare $VecchiaCartella: installo lì (funziona lo stesso).",
    "CARTELLA_SPOSTATA": "Cartella del programma spostata in $INSTDIR.",
    "SEZ_BASE": "Call Bridge Translator",
    "SEZ_OLLAMA": "Ollama",
    "SEZ_DESKTOP": "Icona sul desktop",
    "SEZ_FIREWALL": "Blocco di Internet",
    "INSTALLO_COMPONENTI": "Installo Python, librerie e Ollama (qualche minuto, l'avanzamento è qui sotto)…",
    "COMPONENTI_NON_FINITI": "L'installazione dei componenti non è finita (codice $1).$\\r$\\nRegistro: "
                             "%LOCALAPPDATA%\\CallBridgeTranslator\\installazione.log (o CallBridgeTranslator, se c'era)$\\r$\\nPuoi "
                             "rilanciare il setup: riprende da dove si è fermato.",
    "DESCRIZIONE_COLLEGAMENTO": "Traduttore per videochiamate",
    "CONFIGURAZIONE_GIA_FATTA": "Aggiornamento: configurazione già fatta, la tengo com'era",
    "CONFIGURAZIONE_GUIDATA": "Configurazione guidata…",
    "REGOLA_FIREWALL": "Regola del firewall…",
    "DESC_BASE": "Programma, Python privato e librerie (scaricati e verificati durante l'installazione).",
    "DESC_OLLAMA": "Ollama fa la traduzione sul tuo PC, se non c'è già. Si scarica dal sito ufficiale e si "
                   "installa solo con la firma digitale di Ollama.",
    "DESC_DESKTOP": "Collegamento a Call Bridge Translator sul desktop.",
    "DESC_FIREWALL": "Se lo attivi, Call Bridge Translator non può più collegarsi a Internet e tutto resta sul PC. Non "
                     "funzionano la voce e la traduzione nel cloud né il controllo degli aggiornamenti. Consiglio: "
                     "attivalo dopo le prime prove, anche più tardi da Impostazioni, Privacy. Chiede il permesso "
                     "di amministratore.",
    "TESTO_SPAZIO": "Dopo questo passo il setup scarica circa $ScaricoGB GB (Python, librerie, Ollama, modelli e "
                    "voci) e occupa circa $SpazioGB GB. Con una connessione da 50 Mbit/s ci vogliono circa "
                    "$Minuti minuti.",
    "TESTO_SPAZIO_AGGIORNAMENTO": "Aggiornamento: scarica solo quello che è cambiato, di solito pochi minuti.",
}


def testi(codice: str) -> dict[str, str]:
    if codice == "it":
        return {}
    sys.path.insert(0, str(RADICE))
    from vb.interfaccia import carica_testi
    return carica_testi(codice)   # un testo non ancora tradotto esce in inglese, come nell'app


def _nsis(testo: str) -> str:
    return testo.replace('"', "$\\\"")


def nsh() -> str:
    righe = ["; Generato da installer/lingue_setup.py: non modificare a mano."]
    righe += [f'!insertmacro MUI_LANGUAGE "{nome}"' for nome in LINGUE_NSIS.values()]
    for codice, nome in LINGUE_NSIS.items():
        tradotti = testi(codice)
        for chiave, italiano in TESTI_SETUP.items():
            righe.append(f'LangString {chiave} ${{LANG_{nome.upper()}}} "{_nsis(tradotti.get(italiano, italiano))}"')
    return "\n".join(righe) + "\n"


if __name__ == "__main__":
    sys.stdout.write(nsh())
