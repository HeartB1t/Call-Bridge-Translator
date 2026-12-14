"""Aggiornamento verificato: si installa una versione nuova solo se la sua firma e la sua impronta tornano.

Un aggiornamento automatico è un punto d'attacco: chi riesce a fargli scaricare un altro file esegue codice sul
PC. Per questo:
- si legge `aggiornamento.json` dalla release più recente del repository. Contiene versione, nome del file,
  impronta SHA-256 e dimensione, ed è FIRMATO (Ed25519) con una chiave privata che resta sul PC di chi pubblica.
  Call Bridge Translator contiene solo la chiave pubblica (`CHIAVE_PUBBLICA`): senza firma valida non si fa niente;
- l'indirizzo del setup non si prende dal file: si ricostruisce sempre su github.com dal nome della versione,
  e il nome del file deve rispettare uno schema fisso;
- si accetta solo una versione PIÙ NUOVA di quella installata (niente ritorno a una versione vecchia con un
  difetto noto);
- il setup scaricato deve avere esattamente l'impronta e la dimensione firmate, altrimenti si cancella;
- non parte mai da solo: lo si propone e lo installi tu. Il controllo lo chiedi tu (Impostazioni), e la guardia
  di rete apre i soli host di GitHub per la durata del controllo.

Finché `CHIAVE_PUBBLICA` è vuota (la chiave di pubblicazione non è ancora stata creata) e finché il repository
non è pubblico (GitHub non dà le release di un repository privato senza accesso), il controllo lo dice e basta.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from . import ed25519_verifica
from .interfaccia import t as _t

log = logging.getLogger("voicebridge.aggiornamento")

REPOSITORY = "HeartB1t/Call-Bridge-Translator"
MANIFESTO = f"https://github.com/{REPOSITORY}/releases/latest/download/aggiornamento.json"
# Chiave pubblica Ed25519 (64 cifre esadecimali) di chi pubblica le versioni. Vuota = aggiornamento spento.
CHIAVE_PUBBLICA = ""
SCHEMA_FILE = re.compile(r"^CallBridgeTranslator-Setup-(\d+\.\d+\.\d+)\.exe$")
SCHEMA_VERSIONE = re.compile(r"^\d+\.\d+\.\d+$")
DIMENSIONE_MASSIMA = 200 * 1024 * 1024
CAMPI = ("versione", "file", "sha256", "dimensione")


class AggiornamentoRifiutato(RuntimeError):
    """Il file della versione nuova non è affidabile: niente si scarica o si installa."""


@dataclass(frozen=True)
class Versione:
    versione: str
    file: str
    sha256: str
    dimensione: int

    @property
    def indirizzo(self) -> str:
        return f"https://github.com/{REPOSITORY}/releases/download/v{self.versione}/{self.file}"


def come_tupla(versione: str) -> tuple[int, ...]:
    return tuple(int(p) for p in versione.split("."))


def testo_da_firmare(dati: dict) -> bytes:
    """Cosa copre la firma: i soli campi noti, in un ordine fisso, senza spazi."""
    return json.dumps({k: dati[k] for k in CAMPI}, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode("ascii")


def controlla_manifesto(grezzo: bytes, installata: str, chiave_pubblica: str = "") -> Versione | None:
    """La versione offerta, se firmata bene e più nuova di `installata`; None se si è già aggiornati.
    Solleva AggiornamentoRifiutato per qualunque cosa non torni."""
    chiave = chiave_pubblica or CHIAVE_PUBBLICA
    if not re.fullmatch(r"[0-9a-f]{64}", chiave or ""):
        raise AggiornamentoRifiutato(_t("aggiornamento automatico non ancora attivo (manca la chiave di pubblicazione)"))
    try:
        dati = json.loads(grezzo.decode("utf-8"))
        firma = bytes.fromhex(dati["firma"])
        for campo in CAMPI:
            dati[campo]   # noqa: B018 - presenza
    except (ValueError, KeyError, TypeError, UnicodeDecodeError, AttributeError) as e:
        raise AggiornamentoRifiutato(_t('file della versione nuova illeggibile ({name__})', name__=type(e).__name__)) from None
    if not ed25519_verifica.verifica(bytes.fromhex(chiave), testo_da_firmare(dati), firma):
        raise AggiornamentoRifiutato(_t("firma non valida: il file non viene da chi pubblica Call Bridge Translator"))
    versione, nome, impronta, dimensione = (dati[c] for c in CAMPI)
    if not (isinstance(versione, str) and SCHEMA_VERSIONE.fullmatch(versione)):
        raise AggiornamentoRifiutato(_t("numero di versione non valido"))
    schema = SCHEMA_FILE.fullmatch(nome) if isinstance(nome, str) else None
    if not schema or schema.group(1) != versione:
        raise AggiornamentoRifiutato(_t("nome del setup non valido"))
    if not (isinstance(impronta, str) and re.fullmatch(r"[0-9a-f]{64}", impronta)):
        raise AggiornamentoRifiutato(_t("impronta SHA-256 non valida"))
    if not (isinstance(dimensione, int) and 0 < dimensione <= DIMENSIONE_MASSIMA):
        raise AggiornamentoRifiutato(_t("dimensione non valida"))
    if installata and SCHEMA_VERSIONE.fullmatch(installata) and come_tupla(versione) <= come_tupla(installata):
        return None
    return Versione(versione, nome, impronta, dimensione)


def versione_installata() -> str:
    """Quella scritta dal setup in «App installate» (vuota fuori da Windows o se non si trova)."""
    if sys.platform != "win32":
        return ""
    try:
        import winreg
        for nome in ("CallBridgeTranslator", "CallBridge"):   # «CallBridge»: installata col nome di prima
            try:
                chiave = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{nome}"
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, chiave) as k:
                    return str(winreg.QueryValueEx(k, "DisplayVersion")[0])
            except OSError:
                continue
    except ImportError:
        pass
    return ""


def _scarica(url: str, limite: int, apri=None) -> bytes:
    apri = apri or urllib.request.urlopen
    with apri(urllib.request.Request(url, headers={"User-Agent": "CallBridgeTranslator"}), timeout=60) as r:
        dati = r.read(limite + 1)
    if len(dati) > limite:
        raise AggiornamentoRifiutato(_t("file più grande del previsto"))
    return dati


def _guardia():
    from .guardia_rete import GUARDIA
    return GUARDIA.consenti_aggiornamenti()


def cerca(installata: str | None = None, apri=None) -> Versione | None:
    """Controlla se c'è una versione nuova firmata. None = già aggiornato."""
    installata = versione_installata() if installata is None else installata
    with _guardia():
        try:
            grezzo = _scarica(MANIFESTO, 64 * 1024, apri)
        except AggiornamentoRifiutato:
            raise
        except OSError as e:
            # Il Blocco di Internet (regola del firewall, nel setup o in Impostazioni) blocca anche questo: va detto.
            raise AggiornamentoRifiutato(_t('controllo non riuscito ({name__}): controlla la connessione o il Blocco di Internet (Impostazioni, Privacy)', name__=type(e).__name__)) from None
    return controlla_manifesto(grezzo, installata)


def cartella_download() -> Path:
    from .migrazione_nome import cartella
    return cartella("LOCALAPPDATA", Path.home() / ".local" / "share") / "aggiornamenti"


def scarica_e_verifica(v: Versione, apri=None, cartella: Path | None = None) -> Path:
    """Scarica il setup e lo tiene solo se impronta e dimensione sono quelle firmate."""
    cartella = cartella or cartella_download()
    cartella.mkdir(parents=True, exist_ok=True)
    with _guardia():
        try:
            dati = _scarica(v.indirizzo, v.dimensione, apri)
        except OSError as e:
            raise AggiornamentoRifiutato(_t('scaricamento non riuscito ({name__})', name__=type(e).__name__)) from None
    if len(dati) != v.dimensione or hashlib.sha256(dati).hexdigest() != v.sha256:
        raise AggiornamentoRifiutato(_t("il setup scaricato non corrisponde all'impronta firmata: scartato"))
    destinazione = cartella / v.file
    temporaneo = destinazione.with_suffix(".part")
    temporaneo.write_bytes(dati)
    os.replace(temporaneo, destinazione)
    log.info("aggiornamento %s scaricato e verificato (%s)", v.versione, v.sha256[:12])
    return destinazione


def avvia_setup(percorso: Path, v: Versione) -> None:
    """Rilegge il file (nessuno deve averlo cambiato dopo la verifica) e avvia il setup, che chiude la barra."""
    dati = percorso.read_bytes()
    if hashlib.sha256(dati).hexdigest() != v.sha256:
        raise AggiornamentoRifiutato(_t("il setup è cambiato dopo la verifica: non lo avvio"))
    import subprocess
    subprocess.Popen([str(percorso)], close_fds=True)
