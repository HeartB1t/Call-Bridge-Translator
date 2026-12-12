"""Motori di sintesi vocale intercambiabili. Ognuno restituisce (audio float32 mono, sample rate)."""
from __future__ import annotations

import io
import json
import logging
import os
import re
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
import wave
from typing import NamedTuple

import numpy as np
from .interfaccia import testi_fissi, t as _t


class VoceAssente(RuntimeError):
    """Nessuna voce per questa lingua: la frase resta nei sottotitoli (non è un guasto)."""


class SintesiPiper:
    """Voce neurale locale, veloce anche su CPU. Una voce per lingua (file .onnx + .onnx.json)."""
    cloud = False

    def __init__(self, voci: dict[str, str]):
        self._percorsi = {k: v for k, v in voci.items() if v}
        self._voci: dict = {}

    def disponibile(self, lingua: str) -> bool:
        return bool(self._percorsi.get(lingua)) and os.path.isfile(self._percorsi[lingua])

    def _voce(self, lingua: str):
        if lingua not in self._voci:
            if not self.disponibile(lingua):
                raise VoceAssente(_t("Nessuna voce Piper per la lingua '{lingua}'", lingua=lingua))
            from piper import PiperVoice
            self._voci[lingua] = PiperVoice.load(self._percorsi[lingua])
        return self._voci[lingua]

    def sintetizza(self, testo: str, lingua: str) -> tuple[np.ndarray, int]:
        voce = self._voce(lingua)
        blocchi = list(voce.synthesize(testo))
        if not blocchi:
            return np.zeros(0, np.float32), 22050
        return np.concatenate([b.audio_float_array for b in blocchi]).astype(np.float32), blocchi[0].sample_rate


def voce_windows_per(nome: str, lingue_voce, lingua: str) -> bool:
    """True se la voce di Windows parla `lingua`. I nomi SAPI dicono la lingua in inglese
    («Microsoft Hortense Desktop - French»); alcune voci la dicono solo nel campo languages (es. «fr-FR»)."""
    from .lingue import nome_inglese
    nome = nome.lower()
    if lingua == "it" and ("ital" in nome or "elsa" in nome):
        return True
    if nome_inglese(lingua).lower() in nome:
        return True
    for codice in lingue_voce or []:
        if isinstance(codice, bytes):
            codice = codice.decode("ascii", "ignore")
        if str(codice).lower().replace("_", "-").split("-")[0].strip("\x05\x00") == lingua:
            return True
    return False


class SintesiSistema:
    """Voce di Windows (SAPI) tramite pyttsx3: sempre disponibile, qualità base. Riserva se Piper manca."""
    cloud = False
    # pyttsx3 tiene un solo motore SAPI per processo: se le due corsie (microfono virtuale e cuffie) ripiegano
    # entrambe sulla voce di Windows, si mettono in fila invece di usarlo insieme.
    _lock = threading.Lock()

    def sintetizza(self, testo: str, lingua: str) -> tuple[np.ndarray, int]:
        with self._lock:
            return self._sintetizza(testo, lingua)

    def _sintetizza(self, testo: str, lingua: str) -> tuple[np.ndarray, int]:
        import pyttsx3
        motore = pyttsx3.init()
        for v in motore.getProperty("voices"):
            if voce_windows_per(f"{v.name} {v.id}", getattr(v, "languages", None), lingua):
                motore.setProperty("voice", v.id)
                break
        else:
            if lingua not in ("it", "en"):
                # Leggere il cinese con la voce italiana non serve a nessuno: meglio solo i sottotitoli.
                raise VoceAssente(_t("Windows non ha una voce per la lingua '{lingua}'", lingua=lingua))
        fd, percorso = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        try:
            motore.save_to_file(testo, percorso)
            motore.runAndWait()
            return leggi_wav(percorso)
        finally:
            os.unlink(percorso)


_SIGLA_CON_NUMERO = re.compile(r"\b([A-Z]{2,5})[- ]?(\d{1,4})\b")


def pronuncia_sigle(testo: str) -> str:
    """Sigle con un numero lette lettera per lettera: "SHA256" -> "S H A 256", "MD5" -> "M D 5".
    Il clone ElevenLabs le legge come parole ("shout 56") e dall'altra parte non si capiscono."""
    return _SIGLA_CON_NUMERO.sub(lambda m: " ".join(m.group(1)) + " " + m.group(2), testo)


class SintesiElevenLabs:
    """La tua voce clonata su ElevenLabs. Il clone si crea sul loro sito (Instant Voice Clone) col tuo consenso;
    qui serve solo l'ID della voce. Il testo da pronunciare va al loro cloud.

    Una sola connessione HTTPS tenuta aperta tra una frase e l'altra (prima ogni frase rifaceva DNS, TCP e TLS):
    `precarica()` la apre in anticipo, così anche la prima frase non paga i 3-4 s della connessione a freddo."""
    cloud = True
    HOST = "api.elevenlabs.io"
    PERCORSO = "/v1/text-to-speech/{voce}/stream?output_format=pcm_16000"
    URL = "https://" + HOST + PERCORSO

    def __init__(self, chiave: str, id_voce: str, modello: str = "eleven_flash_v2_5"):
        if not id_voce:
            raise RuntimeError(_t("Imposta l'ID della tua voce ElevenLabs nelle impostazioni (scheda Voce)"))
        self.chiave, self.id_voce, self.modello = chiave, id_voce, modello
        self._connessione = None
        self._lock = threading.Lock()

    def _connetti(self):
        import http.client
        if self._connessione is None:
            self._connessione = http.client.HTTPSConnection(self.HOST, timeout=20)
        return self._connessione

    def _chiudi(self) -> None:
        if self._connessione is not None:
            try:
                self._connessione.close()
            except OSError:
                pass
        self._connessione = None

    def precarica(self) -> None:
        """Apre la connessione (DNS, TCP, TLS) prima della prima frase. Se non riesce, ci si riprova parlando."""
        with self._lock:
            try:
                self._connetti().connect()
            except OSError as e:
                log.info("connessione anticipata a ElevenLabs non riuscita (%s): si riprova alla prima frase",
                         type(e).__name__)
                self._chiudi()

    def sintetizza(self, testo: str, lingua: str) -> tuple[np.ndarray, int]:
        import http.client
        corpo = json.dumps({"text": pronuncia_sigle(testo), "model_id": self.modello, "language_code": lingua}).encode()
        intestazioni = {"xi-api-key": self.chiave, "Content-Type": "application/json"}
        percorso = self.PERCORSO.format(voce=urllib.request.quote(self.id_voce, safe=""))
        with self._lock:
            for tentativo in (1, 2):
                try:
                    c = self._connetti()
                    c.request("POST", percorso, body=corpo, headers=intestazioni)
                    risposta = c.getresponse()
                    dati = risposta.read()
                    break
                except (http.client.RemoteDisconnected, http.client.BadStatusLine, ConnectionError,
                        http.client.CannotSendRequest, http.client.ResponseNotReady, BrokenPipeError):
                    # la connessione tenuta aperta è stata chiusa dal server: se ne apre una nuova, una volta
                    self._chiudi()
                    if tentativo == 2:
                        raise
                except Exception:
                    self._chiudi()
                    raise
        if risposta.status != 200:
            errore = spiega_errore_elevenlabs(risposta.status, dati[:8192])
            log.warning("sintesi ElevenLabs: HTTP %s, %s %s", risposta.status, errore.tipo, errore.dettaglio)
            raise errore
        return np.frombuffer(dati[:len(dati) // 2 * 2], dtype="<i2").astype(np.float32) / 32768.0, 16000


class VoceElevenLabs(NamedTuple):
    id: str
    nome: str
    categoria: str = ""  # "cloned", "premade", "generated", "professional"…


# /v2/voices: tutte le voci del tuo account (tue, aggiunte dalla libreria, predefinite, del workspace) a pagine di
# 100. /v1/voices non va più usato: la documentazione rimanda a /v2. Leggere l'elenco non consuma caratteri.
URL_VOCI_ELEVENLABS = "https://api.elevenlabs.io/v2/voices"
_VOCI_PER_PAGINA = 100
_MAX_PAGINE_VOCI = 20
_MAX_RISPOSTA_VOCI = 4 * 1024 * 1024  # l'elenco porta anche descrizioni e link alle anteprime: qualche centinaio di KB
_ID_VOCE = re.compile(r"[A-Za-z0-9]{8,64}")
CATEGORIE_VOCI: dict[str, str] = {}


@testi_fissi(globals())
def _testi_categorie_voci():
    # Testi fissi ritradotti a ogni cambio della lingua dell'interfaccia (vb/interfaccia.testi_fissi).
    CATEGORIE_VOCI = {"cloned": _t("clonata"), "professional": _t("clone professionale"), "generated": _t("generata"),
                      "premade": _t("predefinita")}
    return {"CATEGORIE_VOCI": CATEGORIE_VOCI}


log = logging.getLogger("voicebridge.voce")
_PERMESSO = re.compile(r"permissions?\s+['\"]?([a-z][a-z_]*[a-z])")


class ErroreElevenLabs(Exception):
    """Errore spiegato da ElevenLabs. tipo: "id_chiave" (incollato l'ID della chiave, non la chiave), "chiave"
    (chiave non valida), "permesso" (alla chiave manca un permesso, es. voices_read), "limite" (troppe richieste
    o crediti finiti), "altro"."""

    def __init__(self, tipo: str, codice: int, permesso: str = "", dettaglio: str = ""):
        super().__init__(f"ElevenLabs {codice}: {tipo} {permesso}".strip())
        self.tipo, self.codice, self.permesso, self.dettaglio = tipo, codice, permesso, dettaglio


def spiega_errore_elevenlabs(codice: int, corpo: bytes) -> ErroreElevenLabs:
    """Legge il corpo dell'errore di ElevenLabs ({"detail": {"type", "code", "status", "message"}})."""
    try:
        dati = json.loads(corpo[:8192] or b"{}")
    except ValueError:
        dati = {}
    dettaglio = dati.get("detail") if isinstance(dati, dict) else None
    if isinstance(dettaglio, str):
        dettaglio = {"message": dettaglio}
    if not isinstance(dettaglio, dict):
        dettaglio = {}
    campi = {k: str(dettaglio.get(k, ""))[:300].lower() for k in ("type", "code", "status", "message")}
    tutto = " ".join(campi.values())
    if "api_key_id_used_as_api_key" in tutto:
        tipo = "id_chiave"
    elif "missing_permission" in tutto or "permission" in campi["message"]:
        tipo = "permesso"
    elif (campi["type"] == "authentication_error" or "invalid_api_key" in tutto or codice == 401
          or (codice == 403 and not tutto.strip())):
        tipo = "chiave"
    elif codice == 429 or "quota" in tutto or "limit" in campi["status"]:
        tipo = "limite"
    else:
        tipo = "altro"
    trovato = _PERMESSO.search(campi["message"]) if tipo == "permesso" else None
    return ErroreElevenLabs(tipo, codice, trovato.group(1) if trovato else "", campi["status"] or campi["code"])


class _SenzaRinvii(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):  # la chiave non deve poter finire su un altro host
        return None


def voci_elevenlabs(chiave: str, timeout: float = 8.0, url: str = URL_VOCI_ELEVENLABS) -> list[VoceElevenLabs]:
    """Le voci del tuo account ElevenLabs (GET /v2/voices, tutte le pagine): prima le tue (clonate), poi le altre,
    per nome. Le voci della libreria condivisa compaiono quando le aggiungi a «My Voices» sul sito.

    Solleva urllib.error.HTTPError (401 = chiave rifiutata o senza il permesso «Voices: read»), OSError se il
    servizio non risponde e ValueError se la risposta non è l'elenco atteso. Niente proxy e niente rinvii.
    La chiave viaggia solo nell'intestazione xi-api-key e non viene mai scritta nel log.
    """
    if not chiave:
        raise ValueError(_t("chiave ElevenLabs mancante"))
    apri = urllib.request.build_opener(urllib.request.ProxyHandler({}), _SenzaRinvii).open
    trovate: dict[str, VoceElevenLabs] = {}
    pagina: str | None = None
    for _ in range(_MAX_PAGINE_VOCI):
        domanda = {"page_size": _VOCI_PER_PAGINA, "include_total_count": "false"}
        if pagina:
            domanda["next_page_token"] = pagina
        indirizzo = f"{url}?{urllib.parse.urlencode(domanda)}"
        richiesta = urllib.request.Request(indirizzo, headers={"xi-api-key": chiave, "Accept": "application/json"})
        try:
            with apri(richiesta, timeout=timeout) as r:
                grezzo = r.read(_MAX_RISPOSTA_VOCI + 1)
        except urllib.error.HTTPError as e:
            try:
                corpo = e.read(8192)
            except OSError:
                corpo = b""
            errore = spiega_errore_elevenlabs(e.code, corpo)
            log.warning("elenco voci ElevenLabs: HTTP %s, %s %s", e.code, errore.tipo, errore.dettaglio)
            raise errore from None
        if len(grezzo) > _MAX_RISPOSTA_VOCI:
            raise ValueError(_t("risposta troppo grande per essere l'elenco delle voci"))
        dati = json.loads(grezzo)  # JSONDecodeError e UnicodeDecodeError sono ValueError
        elenco = dati.get("voices") if isinstance(dati, dict) else None
        if not isinstance(elenco, list):
            raise ValueError(_t("la risposta non è l'elenco delle voci di ElevenLabs"))
        for voce in elenco:
            if not isinstance(voce, dict):
                continue
            ident, nome, categoria = voce.get("voice_id"), voce.get("name"), voce.get("category")
            if not isinstance(ident, str) or not _ID_VOCE.fullmatch(ident):
                continue  # un ID strano finirebbe nell'indirizzo della sintesi: si scarta
            nome = " ".join(nome.split())[:80] if isinstance(nome, str) and nome.strip() else ident
            categoria = categoria.strip().lower()[:30] if isinstance(categoria, str) else ""
            trovate.setdefault(ident, VoceElevenLabs(ident, nome, categoria))
        seguente = dati.get("next_page_token")
        if not dati.get("has_more") or not isinstance(seguente, str) or not seguente or seguente == pagina:
            break
        pagina = seguente[:200]
    else:
        log.warning("elenco voci ElevenLabs: più di %d pagine, mostrate le prime", _MAX_PAGINE_VOCI)
    mie = ("cloned", "professional", "generated")
    return sorted(trovate.values(), key=lambda v: (v.categoria not in mie, v.nome.lower(), v.id))


class SintesiCloneLocale:
    cloud = False

    def __init__(self, *_a, **_k):
        raise RuntimeError(_t("Il clone locale (Chatterbox/XTTS) arriva nella prossima fase: uso Piper"))


def leggi_wav(percorso_o_byte) -> tuple[np.ndarray, int]:
    sorgente = io.BytesIO(percorso_o_byte) if isinstance(percorso_o_byte, bytes) else percorso_o_byte
    with wave.open(sorgente) as w:
        sr, canali, larghezza = w.getframerate(), w.getnchannels(), w.getsampwidth()
        dati = w.readframes(w.getnframes())
    if larghezza != 2:
        raise ValueError(_t("WAV a 16 bit richiesto"))
    audio = np.frombuffer(dati, dtype="<i2").astype(np.float32) / 32768.0
    if canali > 1:
        audio = audio.reshape(-1, canali).mean(axis=1)
    return audio, sr


def ricampiona(audio: np.ndarray, da: int, a: int) -> np.ndarray:
    if da == a or not len(audio):
        return audio.astype(np.float32)
    if a < da:
        k = max(1, int(round(da / a / 2)))
        if k > 1:
            audio = np.convolve(audio, np.ones(k) / k, mode="same")
    n = int(round(len(audio) * a / da))
    return np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio).astype(np.float32)
