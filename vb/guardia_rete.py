"""Guardia di rete dentro il processo: ogni connessione in uscita passa da qui, viene decisa e registrata.

- Solo locale: solo loopback (e il server Ollama, se è su un IP privato).
- Cloud: in più solo gli host dei provider che hai scelto (api.anthropic.com, api.elevenlabs.io).
- Download dei modelli: Hugging Face è permesso solo dentro `consenti_download()`, poi si richiude.

Blocca anche la risoluzione DNS degli host non permessi (niente esfiltrazione via DNS).
È difesa in profondità: il firewall di Windows (regole_firewall_voicebridge.ps1) resta la barriera esterna.
"""
from __future__ import annotations

import ipaddress
import logging
import socket
import threading
import time
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
from urllib.parse import urlparse

log = logging.getLogger("voicebridge.rete")

HOST_DOWNLOAD = ("huggingface.co", "hf.co")
HOST_PROVIDER = {"claude": "api.anthropic.com", "elevenlabs": "api.elevenlabs.io"}


class ConnessioneBloccata(ConnectionRefusedError):
    pass


@dataclass(frozen=True)
class VoceRegistro:
    quando: float
    host: str
    porta: int | None
    permessa: bool
    motivo: str


def _e_loopback(host: str) -> bool:
    if host in ("localhost", "localhost.localdomain"):
        return True
    try:
        return ipaddress.ip_address(host.split("%")[0]).is_loopback
    except ValueError:
        return False


def _e_privato(host: str) -> bool:
    try:
        ip = ipaddress.ip_address(host.split("%")[0])
        return ip.is_private and not ip.is_link_local
    except ValueError:
        return False


def _corrisponde(host: str, dominio: str) -> bool:
    host = host.lower().rstrip(".")
    return host == dominio or host.endswith("." + dominio)


class GuardiaRete:
    def __init__(self, on_blocco=None):
        self.registro: deque[VoceRegistro] = deque(maxlen=500)
        self.on_blocco = on_blocco
        self._host: set[str] = set()
        self._ip_risolti: set[str] = set()
        self._download = 0
        self._lock = threading.Lock()
        self._originali = None
        self.modalita = "solo_locale"

    # ---- politica ----
    def configura(self, solo_locale: bool, indirizzo_ollama: str = "", provider: tuple[str, ...] = ()) -> None:
        host: set[str] = set()
        ollama = urlparse(indirizzo_ollama).hostname or ""
        if ollama and (_e_loopback(ollama) or _e_privato(ollama)):
            host.add(ollama.lower())
        if not solo_locale:
            host |= {HOST_PROVIDER[p] for p in provider if p in HOST_PROVIDER}
        with self._lock:
            self._host = host
            self._ip_risolti = {h for h in host if _e_privato(h)}
        self.modalita = "solo_locale" if solo_locale else "cloud"
        log.info("guardia di rete: %s, host permessi %s", self.modalita, sorted(host) or "nessuno")

    def permesso_host(self, host: str) -> tuple[bool, str]:
        host = (host or "").lower().rstrip(".")
        if _e_loopback(host):
            return True, "loopback"
        if host in self._host or any(_corrisponde(host, h) for h in self._host):
            return True, "host permesso"
        if self._download and any(_corrisponde(host, d) for d in HOST_DOWNLOAD):
            return True, "download modelli"
        return False, f"non permesso in modalità {self.modalita}"

    def permesso_ip(self, ip: str) -> tuple[bool, str]:
        if _e_loopback(ip):
            return True, "loopback"
        with self._lock:
            if ip in self._ip_risolti:
                return True, "risolto da host permesso"
        return False, f"IP non risolto da un host permesso ({self.modalita})"

    @contextmanager
    def consenti_download(self):
        with self._lock:
            self._download += 1
        try:
            yield
        finally:
            with self._lock:
                self._download -= 1

    def _annota(self, host: str, porta, permessa: bool, motivo: str) -> None:
        voce = VoceRegistro(time.time(), host, porta, permessa, motivo)
        self.registro.append(voce)
        if not permessa:
            log.warning("BLOCCATA connessione verso %s:%s (%s)", host, porta, motivo)
            if self.on_blocco:
                try:
                    self.on_blocco(voce)
                except Exception:  # noqa: BLE001
                    pass

    # ---- aggancio al modulo socket ----
    def installa(self) -> None:
        if self._originali:
            return
        guardia = self
        orig_getaddrinfo, orig_connect, orig_connect_ex = socket.getaddrinfo, socket.socket.connect, socket.socket.connect_ex
        self._originali = (orig_getaddrinfo, orig_connect, orig_connect_ex)

        def getaddrinfo(host, port, *a, **k):
            nome = host.decode() if isinstance(host, bytes) else (host or "")
            ok, motivo = guardia.permesso_host(nome)
            if not ok:
                guardia._annota(nome, port, False, "DNS: " + motivo)
                raise socket.gaierror(socket.EAI_NONAME, f"Voice Bridge: {nome} bloccato ({motivo})")
            risultati = orig_getaddrinfo(host, port, *a, **k)
            with guardia._lock:
                guardia._ip_risolti.update(r[4][0] for r in risultati)
            return risultati

        def _verifica(sock, indirizzo):
            if sock.family not in (socket.AF_INET, socket.AF_INET6):
                return
            ip, porta = indirizzo[0], indirizzo[1]
            ok, motivo = guardia.permesso_ip(ip)
            guardia._annota(ip, porta, ok, motivo)
            if not ok:
                raise ConnessioneBloccata(f"Voice Bridge: connessione verso {ip}:{porta} bloccata ({motivo})")

        def connect(sock, indirizzo):
            _verifica(sock, indirizzo)
            return orig_connect(sock, indirizzo)

        def connect_ex(sock, indirizzo):
            _verifica(sock, indirizzo)
            return orig_connect_ex(sock, indirizzo)

        socket.getaddrinfo = getaddrinfo
        socket.socket.connect = connect
        socket.socket.connect_ex = connect_ex

    def disinstalla(self) -> None:
        if self._originali:
            socket.getaddrinfo, socket.socket.connect, socket.socket.connect_ex = self._originali
            self._originali = None

    def riepilogo(self) -> dict[str, int]:
        voci = list(self.registro)
        return {"permesse": sum(v.permessa for v in voci), "bloccate": sum(not v.permessa for v in voci)}


GUARDIA = GuardiaRete()
