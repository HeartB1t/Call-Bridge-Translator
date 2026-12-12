"""Chiavi API nel Windows Credential Manager (via keyring): mai nel JSON, mai nei log."""
from __future__ import annotations

SERVIZIO = "CallBridge"
SERVIZIO_VECCHIO = "VoiceBridge"   # prima della 1.11: vb/migrazione_nome.py le sposta; finché non riesce si leggono qui
SERVIZI = {"anthropic": "Claude API (Anthropic)", "elevenlabs": "ElevenLabs"}


def leggi_chiave(servizio: str) -> str | None:
    try:
        import keyring
        return keyring.get_password(SERVIZIO, servizio) or keyring.get_password(SERVIZIO_VECCHIO, servizio) or None
    except Exception:  # noqa: BLE001 - nessun backend disponibile = nessuna chiave
        return None


def imposta_chiave(servizio: str, valore: str) -> bool:
    if servizio not in SERVIZI:
        raise ValueError(f"servizio sconosciuto: {servizio}")
    try:
        import keyring
        if valore.strip():
            keyring.set_password(SERVIZIO, servizio, valore.strip())
        else:
            for nome in (SERVIZIO, SERVIZIO_VECCHIO):   # cancellata davvero: anche l'eventuale copia vecchia
                try:
                    keyring.delete_password(nome, servizio)
                except keyring.errors.PasswordDeleteError:
                    pass
        return True
    except Exception:  # noqa: BLE001
        return False


def chiave_presente(servizio: str) -> bool:
    return leggi_chiave(servizio) is not None


def oscura(valore: str | None) -> str:
    if not valore:
        return "non impostata"
    return valore[:4] + "…" + valore[-4:] if len(valore) > 12 else "impostata"
