"""Chiavi API nel Windows Credential Manager (via keyring): mai nel JSON, mai nei log."""
from __future__ import annotations

SERVIZIO = "VoiceBridge"
SERVIZI = {"anthropic": "Claude API (Anthropic)", "elevenlabs": "ElevenLabs"}


def leggi_chiave(servizio: str) -> str | None:
    try:
        import keyring
        return keyring.get_password(SERVIZIO, servizio) or None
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
            try:
                keyring.delete_password(SERVIZIO, servizio)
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
