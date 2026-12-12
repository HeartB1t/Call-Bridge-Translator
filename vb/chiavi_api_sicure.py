"""Chiavi API nel Windows Credential Manager (via keyring): mai nel JSON, mai nei log."""
from __future__ import annotations
from .interfaccia import t as _t

SERVIZIO = "CallBridge"
SERVIZIO_VECCHIO = "VoiceBridge"   # prima della 1.11: vb/migrazione_nome.py le sposta; finché non riesce si leggono qui
SERVIZI = {"anthropic": "Claude API (Anthropic)", "elevenlabs": "ElevenLabs", "openai": "OpenAI", "deepl": "DeepL",
           "google": "Google Cloud Translation"}


def leggi_chiave(servizio: str) -> str | None:
    try:
        import keyring
        return keyring.get_password(SERVIZIO, servizio) or keyring.get_password(SERVIZIO_VECCHIO, servizio) or None
    except Exception:  # noqa: BLE001 - nessun backend disponibile = nessuna chiave
        return None


def imposta_chiave(servizio: str, valore: str) -> bool:
    if servizio not in SERVIZI:
        raise ValueError(_t('servizio sconosciuto: {servizio}', servizio=servizio))
    try:
        import keyring
        # Prima si cancella sempre: su Windows keyring, salvando sopra una voce esistente, ricopia il valore
        # precedente in «servizio@CallBridge». Una chiave sostituita (magari revocata) resterebbe nel Credential
        # Manager (prova 1.11.0 sul PC: «elevenlabs@VoiceBridge»).
        for nome in (SERVIZIO, SERVIZIO_VECCHIO):
            for _ in range(3):   # la voce semplice e l'eventuale copia «servizio@nome»
                try:
                    keyring.delete_password(nome, servizio)
                except keyring.errors.PasswordDeleteError:
                    break
        if valore.strip():
            keyring.set_password(SERVIZIO, servizio, valore.strip())
        return True
    except Exception:  # noqa: BLE001
        return False


def chiave_presente(servizio: str) -> bool:
    return leggi_chiave(servizio) is not None


def oscura(valore: str | None) -> str:
    if not valore:
        return _t("non impostata")
    return valore[:4] + "…" + valore[-4:] if len(valore) > 12 else "impostata"
