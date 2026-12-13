"""Traduttori cloud a scelta dell'utente, ognuno con la sua chiave: OpenAI, DeepL, Google Cloud Translation.

Garanzie uguali a quelle di Claude (vb/traduzione_motori.TraduttoreClaude):
- la chiave arriva dal Gestore credenziali di Windows (vb/chiavi_api_sicure) e viaggia solo in un'intestazione,
  mai nell'indirizzo e mai nel registro;
- niente proxy e niente rinvii: la chiave non può finire su un altro host;
- la guardia di rete apre solo l'host del provider scelto (vb/guardia_rete.HOST_PROVIDER) e mai in solo locale;
- il testo arriva già mascherato (IP, host, riservati del glossario diventano [IP1], [HOST2]…): lo fa la pipeline
  per ogni traduttore con `cloud = True`, e col mascheramento acceso il contesto delle frasi prima non parte.

Niente librerie in più: urllib della libreria standard, come per Ollama ed ElevenLabs.
"""
from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from typing import Iterator

from .impostazioni import MODELLO_OPENAI
from .interfaccia import t as _t
from .traduzione_motori import _SenzaRinvii, istruzioni_interprete, messaggi_interprete

log = logging.getLogger("voicebridge.traduzione")

_MAX_RISPOSTA = 1024 * 1024

URL_OPENAI = "https://api.openai.com/v1/chat/completions"
URL_DEEPL = "https://api.deepl.com/v2/translate"
URL_DEEPL_FREE = "https://api-free.deepl.com/v2/translate"   # le chiavi del piano gratuito finiscono con «:fx»
URL_GOOGLE = "https://translation.googleapis.com/language/translate/v2"


class ErroreTraduttoreCloud(Exception):
    """Errore spiegato in parole semplici. tipo: "chiave", "limite", "lingua", "altro"."""

    def __init__(self, provider: str, tipo: str, codice: int = 0):
        self.provider, self.tipo, self.codice = provider, tipo, codice
        super().__init__(messaggio_errore(provider, tipo, codice))


def messaggio_errore(provider: str, tipo: str, codice: int = 0) -> str:
    if tipo == "chiave":
        return _t("{provider}: la chiave non è valida o non ha il permesso. Controllala in Impostazioni, Motori.",
                  provider=provider)
    if tipo == "limite":
        return _t("{provider}: troppe richieste o credito finito. Riprova tra poco o controlla il tuo account.",
                  provider=provider)
    if tipo == "lingua":
        return _t("{provider} non traduce questa coppia di lingue. Scegli un altro traduttore in Impostazioni, Motori.",
                  provider=provider)
    return _t("{provider} non ha risposto come previsto (errore {codice}).", provider=provider, codice=codice)


def _tipo_errore(codice: int) -> str:
    if codice in (401, 403):
        return "chiave"
    if codice in (429, 456):   # 456 = DeepL, caratteri del mese finiti
        return "limite"
    return "altro"


def _apri():
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _SenzaRinvii).open


def _chiedi(provider: str, url: str, intestazioni: dict, corpo: dict, timeout: float):
    """POST JSON. Restituisce la risposta aperta (per lo streaming) o solleva ErroreTraduttoreCloud."""
    richiesta = urllib.request.Request(url, data=json.dumps(corpo).encode(), method="POST",
                                       headers={"Content-Type": "application/json", **intestazioni})
    try:
        return _apri()(richiesta, timeout=timeout)
    except urllib.error.HTTPError as e:
        try:
            dettaglio = e.read(2048).decode("utf-8", "replace")
        except OSError:
            dettaglio = ""
        # Il corpo dell'errore non contiene la chiave; nel registro solo il codice e l'inizio del messaggio.
        log.warning("%s: HTTP %s %s", provider, e.code, " ".join(dettaglio.split())[:200])
        tipo = _tipo_errore(e.code)
        if e.code == 400 and any(p in dettaglio.lower() for p in ("language", "lang", "target")):
            tipo = "lingua"
        raise ErroreTraduttoreCloud(provider, tipo, e.code) from None


def _leggi_json(risposta) -> dict:
    with risposta as r:
        grezzo = r.read(_MAX_RISPOSTA + 1)
    if len(grezzo) > _MAX_RISPOSTA:
        raise ValueError("risposta troppo grande")
    dati = json.loads(grezzo)
    if not isinstance(dati, dict):
        raise ValueError("risposta inattesa")
    return dati


class TraduttoreOpenAI:
    """Chat Completions in streaming, con le stesse istruzioni ed esempi del traduttore locale."""
    cloud = True
    provider = "openai"
    nome = "OpenAI"
    ambito = "generale"
    usa_contesto = True
    esempi = True

    def __init__(self, chiave: str, modello: str = MODELLO_OPENAI, termini: str = "", url: str = URL_OPENAI,
                 timeout: float = 30.0):
        self._chiave, self.modello, self.termini, self.url, self.timeout = chiave, modello, termini, url, timeout
        self._senza_sforzo = False   # il modello non accetta «reasoning_effort»: non lo si manda più

    def __repr__(self) -> str:   # la chiave non deve mai finire in un registro o in un messaggio d'errore
        return f"TraduttoreOpenAI(modello={self.modello!r})"

    def _corpo(self, testo: str, da: str, a: str, contesto: list[str] | None) -> dict:
        messaggi = [{"role": "system", "content": istruzioni_interprete(da, a, self.termini, self.ambito)},
                    *messaggi_interprete(testo, da, a, contesto, self.esempi, self.ambito)]
        corpo = {"model": self.modello, "messages": messaggi, "stream": True}
        if not self._senza_sforzo:
            corpo["reasoning_effort"] = "minimal"   # una traduzione non ha bisogno di ragionare: meno attesa
        return corpo

    def traduci_stream(self, testo: str, da: str, a: str, contesto: list[str] | None = None) -> Iterator[str]:
        intestazioni = {"Authorization": f"Bearer {self._chiave}", "Accept": "text/event-stream"}
        try:
            risposta = _chiedi(self.nome, self.url, intestazioni, self._corpo(testo, da, a, contesto), self.timeout)
        except ErroreTraduttoreCloud as e:
            if e.codice != 400 or self._senza_sforzo:
                raise
            self._senza_sforzo = True   # modelli senza ragionamento: si riprova una volta senza quel campo
            risposta = _chiedi(self.nome, self.url, intestazioni, self._corpo(testo, da, a, contesto), self.timeout)
        letti = 0
        with risposta as r:
            for riga in r:
                letti += len(riga)
                if letti > _MAX_RISPOSTA:
                    raise ValueError("risposta troppo grande")
                riga = riga.strip()
                if not riga.startswith(b"data:"):
                    continue
                dato = riga[5:].strip()
                if dato == b"[DONE]":
                    break
                try:
                    pezzo = json.loads(dato)["choices"][0]["delta"].get("content")
                except (ValueError, KeyError, IndexError, TypeError, AttributeError):
                    continue
                if isinstance(pezzo, str) and pezzo:
                    yield pezzo


# DeepL vuole codici propri per alcune lingue di arrivo.
_DEEPL_ARRIVO = {"en": "EN-US", "pt": "PT-BR", "zh": "ZH-HANS"}


class TraduttoreDeepL:
    """DeepL API v2. Traduttore classico: niente istruzioni né esempi; le frasi prima vanno nel campo «context»,
    che DeepL usa per capire e non traduce (e non fa pagare)."""
    cloud = True
    provider = "deepl"
    nome = "DeepL"
    ambito = "generale"
    usa_contesto = True
    esempi = False

    def __init__(self, chiave: str, termini: str = "", url: str | None = None, timeout: float = 15.0):
        self._chiave, self.termini, self.timeout = chiave, termini, timeout
        self.url = url or (URL_DEEPL_FREE if chiave.strip().endswith(":fx") else URL_DEEPL)

    def __repr__(self) -> str:
        return "TraduttoreDeepL()"

    def traduci_stream(self, testo: str, da: str, a: str, contesto: list[str] | None = None) -> Iterator[str]:
        corpo = {"text": [testo], "source_lang": da.upper(), "target_lang": _DEEPL_ARRIVO.get(a, a.upper()),
                 "preserve_formatting": True}
        if contesto:
            corpo["context"] = "\n".join(contesto)[-2000:]
        dati = _leggi_json(_chiedi(self.nome, self.url, {"Authorization": f"DeepL-Auth-Key {self._chiave}"},
                                   corpo, self.timeout))
        try:
            tradotto = dati["translations"][0]["text"]
        except (KeyError, IndexError, TypeError):
            raise ValueError("risposta di DeepL senza traduzione") from None
        if isinstance(tradotto, str) and tradotto.strip():
            yield tradotto


class TraduttoreGoogle:
    """Google Cloud Translation (v2, chiave API). Traduttore classico: niente istruzioni, esempi né contesto."""
    cloud = True
    provider = "google"
    nome = "Google"
    ambito = "generale"
    usa_contesto = False
    esempi = False

    def __init__(self, chiave: str, termini: str = "", url: str = URL_GOOGLE, timeout: float = 15.0):
        self._chiave, self.termini, self.url, self.timeout = chiave, termini, url, timeout

    def __repr__(self) -> str:
        return "TraduttoreGoogle()"

    def traduci_stream(self, testo: str, da: str, a: str, contesto: list[str] | None = None) -> Iterator[str]:
        import html
        # La chiave nell'intestazione X-goog-api-key, non nell'indirizzo (?key=…): gli indirizzi finiscono nei log.
        dati = _leggi_json(_chiedi(self.nome, self.url, {"X-goog-api-key": self._chiave},
                                   {"q": testo, "source": da, "target": a, "format": "text"}, self.timeout))
        try:
            tradotto = dati["data"]["translations"][0]["translatedText"]
        except (KeyError, IndexError, TypeError):
            raise ValueError("risposta di Google senza traduzione") from None
        if isinstance(tradotto, str) and tradotto.strip():
            yield html.unescape(tradotto)


URL_MODELLI = {"claude": "https://api.anthropic.com/v1/models?limit=100", "openai": "https://api.openai.com/v1/models"}
# Di OpenAI si tengono solo i modelli che scrivono testo in una chat: niente voce, immagini, ricerca, codice.
_SCARTI_OPENAI = ("audio", "realtime", "image", "tts", "transcribe", "search", "instruct", "codex", "embedding",
                  "moderation", "dall-e", "whisper")


def elenco_modelli_cloud(motore: str, chiave: str, timeout: float = 8.0) -> list[str]:
    """I modelli che la tua chiave può usare, per Claude e OpenAI (GET /v1/models). Solleva
    ErroreTraduttoreCloud (chiave rifiutata, limite), OSError se il servizio non risponde, ValueError se la risposta
    non è l'elenco atteso. La chiave viaggia solo in un'intestazione; niente proxy e niente rinvii."""
    if motore not in URL_MODELLI:
        raise ValueError(motore)
    if not chiave:
        raise ErroreTraduttoreCloud(_NOMI.get(motore, motore), "chiave", 401)
    if motore == "claude":
        intestazioni = {"x-api-key": chiave, "anthropic-version": "2023-06-01"}
    else:
        intestazioni = {"Authorization": f"Bearer {chiave}"}
    apri = urllib.request.build_opener(urllib.request.ProxyHandler({}), _SenzaRinvii).open
    richiesta = urllib.request.Request(URL_MODELLI[motore], headers={**intestazioni, "Accept": "application/json"})
    try:
        with apri(richiesta, timeout=timeout) as r:
            grezzo = r.read(_MAX_RISPOSTA + 1)
    except urllib.error.HTTPError as e:
        raise ErroreTraduttoreCloud(_NOMI.get(motore, motore), _tipo_errore(e.code), e.code) from None
    if len(grezzo) > _MAX_RISPOSTA:
        raise ValueError("risposta troppo lunga")
    dati = json.loads(grezzo)
    voci = dati.get("data") if isinstance(dati, dict) else None
    if not isinstance(voci, list):
        raise ValueError("risposta senza elenco di modelli")
    nomi = {str(v.get("id")) for v in voci if isinstance(v, dict) and isinstance(v.get("id"), str)}
    if motore == "claude":
        nomi = {n for n in nomi if n.startswith("claude-")}
    else:
        nomi = {n for n in nomi if n.startswith("gpt-") and not any(x in n for x in _SCARTI_OPENAI)}
    return sorted(n for n in nomi if len(n) <= 100)


_NOMI = {"claude": "Claude", "openai": "OpenAI"}
