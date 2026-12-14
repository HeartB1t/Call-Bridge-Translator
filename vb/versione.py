"""La versione di Call Bridge Translator che sta girando (mostrata in piccolo sulla barra e scritta nel registro).

Nel repository resta «sviluppo»: il setup la sostituisce con quella vera quando crea il pacchetto
(installer/crea_pacchetto.py), così la barra dice la versione anche se «App installate» non la riporta."""

from __future__ import annotations

VERSIONE = "sviluppo"


def versione() -> str:
    if VERSIONE != "sviluppo":
        return VERSIONE
    try:
        from .aggiornamento import versione_installata
        return versione_installata() or VERSIONE
    except Exception:  # noqa: BLE001
        return VERSIONE
