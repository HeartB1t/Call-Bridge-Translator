"""Uscita e ingresso predefiniti di Windows: fotografia prima dei driver VB-Audio, ripristino dopo.

Installando VB-Cable o Hi-Fi Cable, Windows spesso rende il cavo appena arrivato il dispositivo PREDEFINITO.
Effetti: il PC non suona più nelle cuffie (va tutto in «CABLE Input») e i suoni di sistema, le notifiche e
qualunque altro programma finiscono nella call, anche col Muto di Call Bridge Translator (revisione di sicurezza M4).

Cosa si fa, e solo questo:
- prima dell'installazione si legge quale uscita e quale ingresso sono predefiniti (il loro id di Windows);
- dopo, se il predefinito è diventato un cavo virtuale e prima non lo era, si rimette quello di prima, per tutti e
  tre i ruoli di Windows (console, multimedia, comunicazioni). Se l'utente aveva già scelto un cavo, non si tocca.

Windows non ha un'API pubblica per cambiare il predefinito: si usa IPolicyConfig, l'interfaccia COM che usa il
pannello Audio di Windows stesso (la usano anche EarTrumpet, SoundSwitch, Cicada). Niente amministratore.
"""
from __future__ import annotations

import logging
import sys
from dataclasses import dataclass
from .interfaccia import t as _t

log = logging.getLogger("voicebridge.dispositivi")

RUOLI = (0, 1, 2)   # eConsole, eMultimedia, eCommunications


@dataclass(frozen=True)
class Predefinito:
    id: str
    nome: str


@dataclass(frozen=True)
class Fotografia:
    uscita: Predefinito | None
    ingresso: Predefinito | None


def _cavo(nome: str) -> bool:
    from .interprete_cuffie import cavo_virtuale
    return bool(cavo_virtuale(nome))


def _com_nel_thread() -> None:
    """soundcard inizializza COM solo nel thread che lo importa. Prova sul portatile della 1.12.0: la fotografia
    si faceva nel thread dell'installazione dei driver, dove COM non c'era, quindi leggi() dava sempre «non so» e
    il ripristino non scattava mai (nessuna riga nel registro). CoInitializeEx su un thread già pronto non fa nulla."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.ole32.CoInitializeEx(None, 0)   # COINIT_MULTITHREADED, come soundcard
        except Exception:  # noqa: BLE001
            pass


def descrivi(f: Fotografia) -> str:
    """Per il registro: «uscita X, ingresso Y»."""
    return (f"uscita {f.uscita.nome if f.uscita else '?'}, ingresso {f.ingresso.nome if f.ingresso else '?'}")


def leggi(sc=None) -> Fotografia:
    """Uscita e ingresso predefiniti adesso (None se non si sa)."""
    _com_nel_thread()
    def uno(funzione):
        try:
            d = funzione()
            return Predefinito(str(d.id), str(d.name)) if d is not None else None
        except Exception:  # noqa: BLE001 - nessun dispositivo o API non disponibile
            return None
    try:
        sc = sc or _soundcard()
    except Exception:  # noqa: BLE001
        return Fotografia(None, None)
    return Fotografia(uno(sc.default_speaker), uno(sc.default_microphone))


def _soundcard():
    from .cattura_audio_windows import _sc
    return _sc()


def da_ripristinare(prima: Fotografia, dopo: Fotografia) -> list[Predefinito]:
    """Quali predefiniti rimettere: solo quelli diventati un cavo virtuale e che prima non lo erano."""
    rimettere = []
    for p, d in ((prima.uscita, dopo.uscita), (prima.ingresso, dopo.ingresso)):
        if p and d and p.id != d.id and _cavo(d.nome) and not _cavo(p.nome):
            rimettere.append(p)
    return rimettere


_POLITICA = None


def _politica():
    """L'interfaccia IPolicyConfig, definita una volta sola (ogni classe COM nuova resta in memoria per sempre)."""
    global _POLITICA
    if _POLITICA is None:
        from comtypes import COMMETHOD, GUID, HRESULT, IUnknown
        from ctypes import c_int, c_void_p
        from ctypes.wintypes import LPCWSTR

        class IPolicyConfig(IUnknown):
            _iid_ = GUID("{f8679f50-850a-41cf-9c72-430f290290c8}")
            # L'ordine conta (tabella virtuale): i metodi prima di SetDefaultEndpoint non si chiamano mai.
            _methods_ = [COMMETHOD([], HRESULT, nome, (["in"], c_void_p, "x")) for nome in (
                "GetMixFormat", "GetDeviceFormat", "ResetDeviceFormat", "SetDeviceFormat", "GetProcessingPeriod",
                "SetProcessingPeriod", "GetShareMode", "SetShareMode", "GetPropertyValue", "SetPropertyValue")] + [
                COMMETHOD([], HRESULT, "SetDefaultEndpoint", (["in"], LPCWSTR, "id"), (["in"], c_int, "ruolo")),
            ]
        _POLITICA = IPolicyConfig
    return _POLITICA


def imposta_predefinito(id_dispositivo: str) -> bool:
    """Rende `id_dispositivo` predefinito per i tre ruoli. False se Windows non lo accetta o non si è su Windows."""
    if sys.platform != "win32":
        return False
    try:
        import comtypes
        from comtypes import GUID

        IPolicyConfig = _politica()
        comtypes.CoInitialize()
        politica = comtypes.CoCreateInstance(GUID("{870af99c-171d-4f9e-af0d-e63df40c2bc9}"), interface=IPolicyConfig)
        for ruolo in RUOLI:
            politica.SetDefaultEndpoint(id_dispositivo, ruolo)
        return True
    except Exception as e:  # noqa: BLE001 - ripristino di cortesia: se non riesce lo si dice, non si blocca niente
        log.warning("non riesco a rimettere il dispositivo predefinito: %s", e)
        return False


def ripristina(prima: Fotografia, dopo: Fotografia | None = None, imposta=imposta_predefinito) -> list[str]:
    """Rimette i predefiniti cambiati dai driver. Restituisce i nomi rimessi (per dirlo all'utente)."""
    dopo = dopo or leggi()
    rimessi = []
    for p in da_ripristinare(prima, dopo):
        if imposta(p.id):
            rimessi.append(p.nome)
            log.info("predefinito rimesso dopo l'installazione del cavo: %s", p.nome)
    return rimessi


def avviso_cavo_predefinito(microfono_virtuale: str, sc=None) -> str:
    """Una frase se l'uscita predefinita di Windows è il microfono virtuale (CABLE Input): tutti i suoni del PC
    andrebbero nella call, anche col Muto di Call Bridge Translator. Vuota se è tutto a posto o non si sa."""
    from .interprete_cuffie import stesso_cavo
    uscita = leggi(sc).uscita
    if uscita and microfono_virtuale and (uscita.nome == microfono_virtuale or stesso_cavo(uscita.nome, microfono_virtuale)):
        return (_t("L'uscita audio predefinita di Windows è «{nome}»: i suoni del PC (notifiche, altri programmi) finiscono nella call, anche col Muto. Scegli le cuffie come uscita predefinita nelle impostazioni audio di Windows.", nome=uscita.nome))
    if uscita and _cavo(uscita.nome):
        # Anche l'altro cavo (Hi-Fi Cable): i suoni del PC non arrivano più alle casse né alle cuffie. Prova sul
        # portatile della 1.12.0: dopo i cavi «si sentiva bassissimo» finché non si sono rimesse le casse a mano.
        return _t("L'uscita audio predefinita di Windows è «{nome}», un cavo virtuale: i suoni del PC non arrivano "
                  "alle casse né alle cuffie. Scegli casse o cuffie come uscita predefinita nelle impostazioni audio "
                  "di Windows.", nome=uscita.nome)
    return ""
