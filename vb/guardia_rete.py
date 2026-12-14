"""Guardia di rete dentro il processo: ogni connessione in uscita passa da qui, viene decisa e registrata.

- Solo locale: solo loopback (e il server Ollama, se è su un IP privato).
- Cloud: in più solo gli host dei provider che hai scelto (api.anthropic.com, api.openai.com, api.deepl.com,
  translation.googleapis.com, api.elevenlabs.io).
- Download dei modelli: Hugging Face è permesso solo dentro `consenti_download()`, poi si richiude.
- Elenchi letti dalle impostazioni (voci ElevenLabs): l'host del provider solo dentro `consenti_provider()`,
  e mai in solo locale.

Blocca anche la risoluzione DNS degli host non permessi (niente esfiltrazione via DNS).

Proxy: un proxy su 127.0.0.1 sembrerebbe "loopback" e risolverebbe lui il nome dell'host, aggirando sia la
guardia sia il firewall (il proxy è un altro processo). Per questo la guardia (1) spegne i proxy del processo
(variabili *_PROXY e proxy di sistema di Windows, con NO_PROXY=*) e (2) legge l'inizio di ogni richiesta in
uscita: un "CONNECT host:porta" o una richiesta "GET http://host/..." verso un host non permesso viene fermata.
È difesa in profondità: il firewall di Windows (regole_firewall_voicebridge.ps1) resta la barriera esterna.
"""
from __future__ import annotations

import ipaddress
import logging
import os
import re
import socket
import threading
import time
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
from urllib.parse import urlparse

log = logging.getLogger("voicebridge.rete")

HOST_DOWNLOAD = ("huggingface.co", "hf.co")
# Controllo degli aggiornamenti (vb/aggiornamento.py): GitHub e i suoi host dei file delle release, solo dentro
# `consenti_aggiornamenti()`, cioè quando lo chiedi tu dalle impostazioni.
HOST_AGGIORNAMENTI = ("github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com")
HOST_PROVIDER = {"claude": "api.anthropic.com", "elevenlabs": "api.elevenlabs.io", "openai": "api.openai.com",
                 "deepl": ("api.deepl.com", "api-free.deepl.com"), "google": "translation.googleapis.com"}


def host_del_provider(provider: str) -> tuple[str, ...]:
    host = HOST_PROVIDER[provider]
    return (host,) if isinstance(host, str) else tuple(host)
VARIABILI_PROXY = ("http_proxy", "https_proxy", "all_proxy", "ftp_proxy", "ws_proxy", "wss_proxy")
# Prima riga di una richiesta verso un proxy: "CONNECT host:443 HTTP/1.1" o "GET http://host/percorso HTTP/1.1".
_RICHIESTA_PROXY = re.compile(
    rb"^(?:CONNECT\s+(\[[^\]]+\]|[^\s:/]+)|[A-Z]+\s+[a-zA-Z][a-zA-Z0-9+.-]*://(?:[^\s/@]*@)?(\[[^\]]+\]|[^\s:/?#@]+))"
    rb"(?=[\s:/?#])")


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
        self._aggiornamenti = 0
        self._provisori: dict[str, int] = {}
        self._lock = threading.Lock()
        self._originali = None
        self._ambiente_proxy: dict[str, str] = {}
        self.modalita = "solo_locale"

    # ---- politica ----
    def configura(self, solo_locale: bool, indirizzo_ollama: str = "", provider: tuple[str, ...] = ()) -> None:
        host: set[str] = set()
        ollama = urlparse(indirizzo_ollama).hostname or ""
        if ollama and (_e_loopback(ollama) or _e_privato(ollama)):
            host.add(ollama.lower())
        if not solo_locale:
            host |= {h for p in provider if p in HOST_PROVIDER for h in host_del_provider(p)}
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
        if self._aggiornamenti and any(host == d for d in HOST_AGGIORNAMENTI):
            return True, "controllo aggiornamenti"
        if any(_corrisponde(host, h) for h in self._provisori):
            return True, "richiesta dalle impostazioni"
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

    @contextmanager
    def consenti_aggiornamenti(self):
        with self._lock:
            self._aggiornamenti += 1
        try:
            yield
        finally:
            with self._lock:
                self._aggiornamenti -= 1

    @contextmanager
    def consenti_provider(self, provider: str):
        """Apre per la durata del blocco il solo host di quel provider: serve alle impostazioni per leggere
        un elenco (es. le voci ElevenLabs) prima che quel servizio sia in uso. Mai in modalità solo locale."""
        tutti = host_del_provider(provider)
        if self._originali and self.modalita == "solo_locale":
            self._annota(tutti[0], None, False, "elenco dalle impostazioni: modalità solo_locale")
            raise ConnessioneBloccata(f"Call Bridge Translator: {tutti[0]} bloccato (modalità solo_locale)")
        with self._lock:
            for host in tutti:
                self._provisori[host] = self._provisori.get(host, 0) + 1
        try:
            yield
        finally:
            with self._lock:
                for host in tutti:
                    self._provisori[host] -= 1
                    if not self._provisori[host]:
                        del self._provisori[host]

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

        def getaddrinfo(host, port, *a, **k):
            nome = host.decode() if isinstance(host, bytes) else (host or "")
            ok, motivo = guardia.permesso_host(nome)
            if not ok:
                guardia._annota(nome, port, False, "DNS: " + motivo)
                raise socket.gaierror(socket.EAI_NONAME, f"Call Bridge Translator: {nome} bloccato ({motivo})")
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
                raise ConnessioneBloccata(f"Call Bridge Translator: connessione verso {ip}:{porta} bloccata ({motivo})")

        def connect(sock, indirizzo):
            _verifica(sock, indirizzo)
            return orig_connect(sock, indirizzo)

        def connect_ex(sock, indirizzo):
            _verifica(sock, indirizzo)
            return orig_connect_ex(sock, indirizzo)

        orig_send, orig_sendall = socket.socket.send, socket.socket.sendall

        def _verifica_richiesta(sock, dati):
            # Costa un confronto di pochi byte: le richieste normali ("GET /api ...") non corrispondono.
            if sock.family not in (socket.AF_INET, socket.AF_INET6):
                return
            m = _RICHIESTA_PROXY.match(bytes(dati[:512]))
            if not m:
                return
            host = (m.group(1) or m.group(2)).decode("latin-1").strip("[]")
            ok, motivo = guardia.permesso_host(host)
            if not ok and not _e_loopback(host):
                ok, _ = guardia.permesso_ip(host)
            guardia._annota(host, None, ok, "via proxy: " + motivo)
            if not ok:
                raise ConnessioneBloccata(f"Call Bridge Translator: richiesta via proxy verso {host} bloccata ({motivo})")

        def send(sock, dati, *a):
            _verifica_richiesta(sock, dati)
            return orig_send(sock, dati, *a)

        def sendall(sock, dati, *a):
            _verifica_richiesta(sock, dati)
            return orig_sendall(sock, dati, *a)

        socket.getaddrinfo = getaddrinfo
        socket.socket.connect = connect
        socket.socket.connect_ex = connect_ex
        socket.socket.send = send
        socket.socket.sendall = sendall
        self._originali = (orig_getaddrinfo, orig_connect, orig_connect_ex, orig_send, orig_sendall)
        self._spegni_proxy()

    def _spegni_proxy(self) -> None:
        """Nessun proxy per questo processo: né variabili d'ambiente né proxy di sistema di Windows.
        Con NO_PROXY=* urllib, requests e httpx non leggono neppure il registro."""
        nomi = {*VARIABILI_PROXY, "no_proxy"}
        # Si salvano le chiavi come le restituisce os.environ: su Windows "https_proxy" e "HTTPS_PROXY"
        # sono la stessa variabile e vanno salvate (e rimesse) una volta sola.
        self._ambiente_proxy = {k: v for k, v in os.environ.items() if k.lower() in nomi}
        for nome in self._ambiente_proxy:
            os.environ.pop(nome, None)
        os.environ["NO_PROXY"] = "*"
        os.environ["no_proxy"] = "*"  # su Windows è la stessa variabile, su Linux/Mac serve anche minuscola
        trovati = [k for k in self._ambiente_proxy if k.lower() != "no_proxy"]
        if trovati:
            log.warning("proxy disattivati per Call Bridge Translator: %s", ", ".join(sorted(trovati)))

    def disinstalla(self) -> None:
        if self._originali:
            (socket.getaddrinfo, socket.socket.connect, socket.socket.connect_ex,
             socket.socket.send, socket.socket.sendall) = self._originali
            self._originali = None
            os.environ.pop("NO_PROXY", None)
            os.environ.pop("no_proxy", None)
            os.environ.update(self._ambiente_proxy)
            self._ambiente_proxy = {}

    def riepilogo(self) -> dict[str, int]:
        voci = list(self.registro)
        return {"permesse": sum(v.permessa for v in voci), "bloccate": sum(not v.permessa for v in voci)}


GUARDIA = GuardiaRete()
