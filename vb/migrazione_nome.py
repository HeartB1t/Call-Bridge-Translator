"""Passaggio dei nomi interni a «CallBridgeTranslator» (2.0.0), senza perdere niente.

I nomi interni sono stati «VoiceBridge» fino alla 1.10 e «CallBridge» dalla 1.11 alla 2.0.0 col nome vecchio.
Cosa sposta, la prima volta che parte una versione col nome nuovo, partendo dal nome più recente:
- %APPDATA%\\CallBridge (o VoiceBridge) -> %APPDATA%\\CallBridgeTranslator (impostazioni, glossario, voci, modelli:
  anche vari GB)
- %LOCALAPPDATA%\\CallBridge (o VoiceBridge) -> %LOCALAPPDATA%\\CallBridgeTranslator (registro dell'installazione,
  cavi in attesa, resoconti, aggiornamenti)
- le chiavi API nel Credential Manager di Windows, dal servizio «CallBridge» (o «VoiceBridge») a
  «CallBridgeTranslator».

Come lo fa, perché sia sicuro:
- le cartelle si RINOMINANO (stesso disco: istantaneo, i GB non si copiano). Se la cartella nuova esiste già (per
  esempio il setup ci ha appena scritto il suo registro), si spostano dentro solo le voci che lì non ci sono;
- i percorsi assoluti salvati in impostazioni.json (voci Piper, campione) vengono riscritti sul nome nuovo;
- una chiave si cancella dal vecchio nome solo dopo averla scritta col nome nuovo e RILETTA uguale;
- se qualcosa non riesce (file aperto da un altro programma, permessi), il programma continua con la cartella
  vecchia e lo dice: niente resta a metà senza che si sappia;
- c'è la strada di ritorno: `python -m vb.migrazione_nome --indietro` rimette tutto sotto «CallBridge» (per
  tornare a una versione prima della 2.0.0 col nome nuovo, per esempio la 1.13.8).
Il campione della voce clonata resta cifrato con l'entropia di prima (vb/protezione_dpapi.py): si sposta il file,
non lo si ricifra, quindi resta leggibile.
"""
from __future__ import annotations

import json
import logging
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from .interfaccia import t as _t

log = logging.getLogger("voicebridge.migrazione")

NUOVO = "CallBridgeTranslator"
# Nomi di prima, dal più recente: i dati del più recente vincono su quelli più vecchi.
VECCHI = ("CallBridge", "VoiceBridge")
VECCHIO = VECCHI[0]   # quello a cui riporta --indietro
NOTA = "migrazione_nome.txt"
SERVIZI_CHIAVI = ("anthropic", "elevenlabs", "openai", "deepl", "google")
RUNONCE = r"Software\Microsoft\Windows\CurrentVersion\RunOnce"
RUNONCE_VECCHI = ("CallBridgeConfigura", "VoiceBridgeConfigura")


@dataclass
class Esito:
    cartella: Path                 # quella da usare davvero
    spostata: bool = False
    problemi: list[str] = field(default_factory=list)


def _sotto(valore: str, cartella: str) -> bool:
    """True se `valore` è la cartella stessa o qualcosa DENTRO di essa (non una cartella vicina come «X-backup»)."""
    v, c = valore.lower(), cartella.lower()
    return v == c or (v.startswith(c) and v[len(c)] in "\\/")


def _sostituisci_percorsi(valore, vecchia: str, nuova: str):
    if isinstance(valore, str):
        vecchia = vecchia.rstrip("\\/")
        if _sotto(valore, vecchia):
            return nuova.rstrip("\\/") + valore[len(vecchia):]
        return valore
    if isinstance(valore, dict):
        return {k: _sostituisci_percorsi(v, vecchia, nuova) for k, v in valore.items()}
    if isinstance(valore, list):
        return [_sostituisci_percorsi(v, vecchia, nuova) for v in valore]
    return valore


def riscrivi_percorsi_impostazioni(cartella: Path, vecchia: Path, nuova: Path) -> bool:
    """Nelle impostazioni (se ci sono) i percorsi sotto la cartella vecchia passano sotto la nuova."""
    p = cartella / "impostazioni.json"
    if not p.is_file():
        return False
    try:
        dati = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    nuovi = _sostituisci_percorsi(dati, str(vecchia), str(nuova))
    if nuovi == dati:
        return False
    temporaneo = p.with_suffix(".json.tmp")
    try:
        temporaneo.write_text(json.dumps(nuovi, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporaneo, p)
    except OSError:
        try:
            temporaneo.unlink()
        except OSError:
            pass
        raise
    return True


def _riporta_indietro(spostate: list[tuple[Path, Path]], esito: Esito) -> None:
    """Annulla gli spostamenti già fatti (dal più recente), così impostazioni e file restano insieme."""
    for origine, destinazione in reversed(spostate):
        try:
            os.rename(destinazione, origine)
        except OSError as e:
            log.warning("non riesco a riportare %s in %s: %s", destinazione, origine, e)
            esito.problemi.append(_t('{name} rimasto in {parent}, non riportato indietro', name=destinazione.name, parent=destinazione.parent))


def migra_cartella(base: Path, da: str = VECCHIO, a: str = NUOVO) -> Esito:
    """Porta base/da in base/a. Restituisce la cartella da usare: la nuova se tutto è andato, altrimenti la vecchia.

    Tutto o niente: se uno spostamento o la correzione dei percorsi non riesce, quello già spostato torna indietro
    e si continua sulla vecchia, così le impostazioni non puntano mai a file rimasti nell'altra cartella.
    """
    vecchia, nuova = base / da, base / a
    if not vecchia.is_dir():
        # Niente da spostare. Se una volta la correzione dei percorsi non era riuscita, la si ritenta qui:
        # non scrive niente se non c'è niente da cambiare.
        esito = Esito(nuova)
        try:
            if riscrivi_percorsi_impostazioni(nuova, vecchia, nuova):
                log.info("percorsi nelle impostazioni portati sotto %s", nuova)
        except OSError as e:
            esito.problemi.append(_t('percorsi nelle impostazioni non aggiornati ({name__})', name__=e.__class__.__name__))
        return esito
    esito = Esito(nuova)
    spostate: list[tuple[Path, Path]] = []
    if not nuova.exists():
        try:
            os.rename(vecchia, nuova)
            spostate.append((vecchia, nuova))
        except OSError as e:
            log.warning("non riesco a rinominare %s in %s: %s", vecchia, nuova, e)
            esito.problemi.append(_t('{vecchia} non spostata ({name__})', vecchia=vecchia, name__=e.__class__.__name__))
            esito.cartella = vecchia
            return esito
    else:
        # Tutte e due: sposto dentro la nuova solo ciò che lì manca; quello che c'è già nella nuova vince.
        for voce in sorted(vecchia.iterdir()):
            destinazione = nuova / voce.name
            if destinazione.exists():
                continue
            try:
                os.rename(voce, destinazione)
                spostate.append((voce, destinazione))
            except OSError as e:
                log.warning("non riesco a spostare %s: %s", voce, e)
                esito.problemi.append(_t('{name} non spostato da {vecchia} ({name__})', name=voce.name, vecchia=vecchia, name__=e.__class__.__name__))
                _riporta_indietro(spostate, esito)
                esito.cartella = vecchia
                return esito
    if not spostate:
        return esito   # solo doppioni già presenti nella nuova: la vecchia resta com'è, non si usa più
    try:
        riscrivi_percorsi_impostazioni(nuova, vecchia, nuova)
    except OSError as e:
        log.warning("percorsi nelle impostazioni non aggiornati: %s", e)
        esito.problemi.append(_t('percorsi nelle impostazioni non aggiornati ({name__})', name__=e.__class__.__name__))
        _riporta_indietro(spostate, esito)
        esito.cartella = vecchia
        return esito
    esito.spostata = True
    try:
        if vecchia.is_dir() and not any(vecchia.iterdir()):
            vecchia.rmdir()
    except OSError:
        pass
    try:
        (nuova / NOTA).write_text(
            f"Cartella spostata da {vecchia} a {nuova} da Call Bridge Translator 2.0.0.\n"
            f"Per tornare indietro: python -m vb.migrazione_nome --indietro\n", encoding="utf-8")
    except OSError:
        pass
    log.info("cartella %s spostata in %s", vecchia, nuova)
    return esito


def migra_chiavi(da: str = VECCHIO, a: str = NUOVO, keyring_mod=None) -> list[str]:
    """Copia ogni chiave dal servizio vecchio al nuovo, la rilegge e solo allora la toglie dal vecchio."""
    problemi: list[str] = []
    try:
        kr = keyring_mod or __import__("keyring")
    except Exception:  # noqa: BLE001 - nessun keyring: niente chiavi da spostare
        return problemi
    for servizio in SERVIZI_CHIAVI:
        try:
            vecchia = kr.get_password(da, servizio)
            if not vecchia:
                continue
            if kr.get_password(a, servizio):
                kr.delete_password(da, servizio)   # già presente col nome nuovo: il doppione vecchio va via
                continue
            kr.set_password(a, servizio, vecchia)
            if kr.get_password(a, servizio) != vecchia:
                problemi.append(_t('chiave {servizio}: copia non verificata, resta col nome vecchio', servizio=servizio))
                continue
            kr.delete_password(da, servizio)
            log.info("chiave %s spostata nel Credential Manager sotto il nome nuovo", servizio)
        except Exception as e:  # noqa: BLE001
            problemi.append(_t('chiave {servizio}: {name__}, resta col nome vecchio', servizio=servizio, name__=e.__class__.__name__))
    return problemi


def migra_tutte_le_chiavi(keyring_mod=None) -> list[str]:
    """Le chiavi di tutti i nomi di prima, dal più recente: una chiave del nome più recente vince su una più vecchia."""
    problemi_: list[str] = []
    for vecchio in VECCHI:
        problemi_ += migra_chiavi(da=vecchio, a=NUOVO, keyring_mod=keyring_mod)
    return problemi_


def togli_runonce_vecchio() -> None:
    if sys.platform != "win32":
        return
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUNONCE, 0, winreg.KEY_SET_VALUE) as k:
            for nome in RUNONCE_VECCHI:
                try:
                    winreg.DeleteValue(k, nome)
                except OSError:
                    pass
    except OSError:
        pass


def migra_base(base: Path) -> Esito:
    """Porta sotto base/NUOVO le cartelle coi nomi di prima, dalla più recente.

    La prima cartella di prima che c'è davvero è quella dei dati in uso: se il suo spostamento non riesce, si
    continua su di lei (tutto o niente, come migra_cartella). Una cartella più vecchia ancora presente (per esempio
    «VoiceBridge» rimasta con i soli doppioni dopo la 1.11) aggiunge solo ciò che manca; se non riesce lo si dice
    e si resta sulla nuova, dove ci sono già i dati più recenti.
    """
    nuova = base / NUOVO
    esito = Esito(nuova)
    principale = True   # la prima cartella di prima che esiste: quella dei dati in uso
    for vecchio in VECCHI:
        if not (base / vecchio).is_dir():
            continue
        parziale = migra_cartella(base, da=vecchio, a=NUOVO)
        esito.problemi += parziale.problemi
        esito.spostata = esito.spostata or parziale.spostata
        if parziale.cartella != nuova and principale:
            esito.cartella = parziale.cartella   # i dati in uso non si sono spostati: si resta lì, interi
            return esito
        principale = False
    # Percorsi nelle impostazioni ancora sotto un nome di prima (una correzione non riuscita una volta): si ritenta.
    for vecchio in VECCHI:
        try:
            if riscrivi_percorsi_impostazioni(nuova, base / vecchio, nuova):
                log.info("percorsi nelle impostazioni portati da %s a %s", base / vecchio, nuova)
        except OSError as e:
            esito.problemi.append(_t('percorsi nelle impostazioni non aggiornati ({name__})', name__=e.__class__.__name__))
    return esito


_FATTA: dict[str, Esito] = {}


def cartella(variabile: str, ripiego: Path) -> Path:
    """La cartella dati da usare sotto %variabile% (APPDATA o LOCALAPPDATA), migrata una volta per processo."""
    base = Path(os.environ.get(variabile) or ripiego)
    chiave = str(base)
    if chiave not in _FATTA:
        try:
            _FATTA[chiave] = migra_base(base)
        except Exception as e:  # noqa: BLE001 - mai bloccare l'avvio per la migrazione
            log.warning("migrazione di %s non riuscita: %s", base, e)
            usata = base / NUOVO
            if not usata.is_dir():
                usata = next((base / v for v in VECCHI if (base / v).is_dir()), usata)
            _FATTA[chiave] = Esito(usata, problemi=[str(e)])
    return _FATTA[chiave].cartella


def riepilogo() -> list[str]:
    """Righe per il log, da scrivere quando il log è pronto (la migrazione avviene prima: decide dove sta il log)."""
    righe = []
    for base, e in _FATTA.items():
        if e.spostata:
            righe.append(_t('dati spostati sotto {cartella}', cartella=e.cartella))
        righe += [f"problema: {p}" for p in e.problemi]
    return righe


def problemi() -> list[str]:
    return [p for e in _FATTA.values() for p in e.problemi]


def avviso_per_utente() -> str:
    """Una frase da mostrare se la migrazione non è andata tutta; vuota se è andata o non serviva."""
    p = problemi()
    if not p:
        return ""
    return (_t("Passaggio al nome Call Bridge Translator non completo: continuo con i dati di prima, niente è perso. "
            "Dettagli nel registro (callbridgetranslator.log)."))


def migra_tutto() -> list[str]:
    """Chiavi e RunOnce (le cartelle si migrano da sole al primo uso). Restituisce i problemi."""
    p = migra_tutte_le_chiavi()
    togli_runonce_vecchio()
    for riga in p:
        log.warning("migrazione: %s", riga)
    return p


def indietro() -> list[str]:
    """Strada di ritorno: tutto di nuovo sotto «CallBridge» (per reinstallare una versione prima della 2.0.0 col nome
    nuovo, come la 1.13.8)."""
    problemi_: list[str] = []
    for variabile, ripiego in (("APPDATA", Path.home() / ".config"), ("LOCALAPPDATA", Path.home() / ".local" / "share")):
        base = Path(os.environ.get(variabile) or ripiego)
        e = migra_cartella(base, da=NUOVO, a=VECCHIO)
        if e.spostata:
            riscrivi_percorsi_impostazioni(base / VECCHIO, base / NUOVO, base / VECCHIO)
        problemi_ += e.problemi
    problemi_ += migra_chiavi(da=NUOVO, a=VECCHIO)
    return problemi_


if __name__ == "__main__":
    if "--indietro" in sys.argv:
        esiti = indietro()
        print("Fatto." if not esiti else "Fatto con problemi:\n- " + "\n- ".join(esiti))
    else:
        print("Uso: python -m vb.migrazione_nome --indietro   (rimette i dati sotto il nome CallBridge)")
