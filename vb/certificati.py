"""Certificati HTTPS: Python usa l'archivio di Windows, come il browser.

Su un Windows appena installato (Windows Sandbox, PC nuovo) l'archivio dei certificati radice è quasi vuoto:
Windows scarica la radice che manca solo quando a verificare è lui (CryptoAPI). Il modulo ssl di Python, con
OpenSSL, legge l'archivio così com'è e fallisce con CERTIFICATE_VERIFY_FAILED (visto al passo 5 della
configurazione nella prova della 1.7.2). truststore fa verificare i certificati a Windows: la verifica resta
piena (catena, nome, revoca secondo le regole di Windows), non viene mai disattivata.
"""
from __future__ import annotations

import logging
import re

log = logging.getLogger("voicebridge.certificati")
_FATTO = False


def usa_certificati_di_sistema() -> bool:
    """Da chiamare una volta all'avvio, prima di qualsiasi connessione HTTPS. True se attivo."""
    global _FATTO
    if _FATTO:
        return True
    try:
        import truststore
    except ImportError:  # senza truststore resta la verifica normale di Python (mai spenta)
        log.warning("truststore non disponibile: certificati verificati con l'archivio di Python")
        return False
    truststore.inject_into_ssl()
    _FATTO = True
    return True


FIREWALL = ("Il firewall di Windows blocca Voice Bridge verso Internet (la regola «solo locale» scelta nel setup). "
            "Per scaricare qualcosa o usare i servizi cloud rilancia il setup: toglie la regola, scarica e la rimette "
            "alla fine solo se la lasci spuntata.")


def spiega_errore(errore: BaseException) -> str:
    """Un messaggio per l'utente al posto della traccia tecnica."""
    testo = f"{type(errore).__name__}: {errore}"
    if type(errore).__name__ == "MicrofonoAssente" or "0x80070490" in testo:
        return "Nessun microfono trovato: collega le cuffie con microfono (o un microfono). Riparto da solo appena lo vedo."
    if "CERTIFICATE_VERIFY_FAILED" in testo or "certificate verify failed" in testo:
        return ("Windows non è riuscito a verificare il certificato del sito da cui scarico. Di solito succede "
                "su un PC appena installato o con l'ora sbagliata: controlla che data e ora di Windows siano "
                "giuste, poi riprova.")
    if "10051" in testo or "10065" in testo or "rete non raggiungibile" in testo.lower():
        return FIREWALL
    if any(s in testo for s in ("getaddrinfo failed", "Name or service not known", "No address associated",
                                "timed out", "Connection refused", "Network is unreachable", "10060", "10061")):
        return "Non riesco a raggiungere il sito: controlla che il PC sia collegato a internet e riprova."
    if "bloccat" in testo.lower() and "guardia" in testo.lower():
        return "La guardia di rete di Voice Bridge ha bloccato la connessione (solo locale)."
    # Mai «RuntimeError: …» all'utente: il dettaglio tecnico va nel registro, a video solo il messaggio.
    messaggio = str(errore).strip() or "errore imprevisto"
    if re.search(r"0x[0-9A-Fa-f]{8}|Traceback|File \"", messaggio):
        return "Errore imprevisto: i dettagli sono nel registro di Voice Bridge."
    return messaggio[:300]
