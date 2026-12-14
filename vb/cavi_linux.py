"""Cavi audio virtuali su Linux: li crea Call Bridge Translator da solo, senza driver e senza password di amministratore.

Su Windows servono due driver di VB-Audio (VB-Cable e Hi-Fi Cable) da installare con i permessi di
amministratore. Su Linux il server audio (PipeWire, o il vecchio PulseAudio) sa già creare dispositivi
virtuali a richiesta: basta chiederlo con `pactl`, come utente normale. Durano finché il server audio resta
acceso (al riavvio o alla nuova sessione spariscono): Call Bridge Translator li ricrea a ogni avvio.

Ogni «cavo» è fatto da due pezzi:

    Primo cavo (la tua voce tradotta verso la call)
        Call Bridge Translator suona su  «Call Bridge Voice»        (null-sink: un'uscita che non va alle casse)
        Zoom/Teams sceglie    «Call Bridge Microphone»   (remap-source: il «monitor» di quell'uscita, fatto
                                                          sembrare un microfono vero, col suo nome)
    Secondo cavo (la call verso Call Bridge Translator, per l'interprete)
        Zoom/Teams sceglie    «Call Bridge Speaker»      come altoparlante (null-sink)
        Call Bridge Translator ascolta   «Call Bridge Listen»       (remap-source sul monitor dell'altoparlante)

Perché un remap-source e non il monitor diretto: il nome del monitor lo decide il sistema nella sua lingua
(«Monitor of …», «Monitor di …») e molte app (Zoom, il browser con Meet) non mostrano i monitor come
microfoni. Un remap-source ha un nome fisso e compare sempre come microfono.

Il sistema, quando arriva un'uscita nuova, a volte la rende quella PREDEFINITA (stesso problema di Windows con
i driver VB-Audio: il PC smette di suonare in cuffia). Per questo prima di creare si fotografano uscita e
ingresso predefiniti e dopo si rimettono com'erano.

Da riga di comando (utile anche all'avvio della sessione, prima di aprire Zoom):
    python -m vb.cavi_linux crea | togli | stato
"""
from __future__ import annotations

import logging
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass

log = logging.getLogger("voicebridge.cavi_linux")

# Nomi interni (senza spazi, li usa pactl) e nomi mostrati (quelli che l'utente vede in Zoom e in Call Bridge Translator).
VOCE, MICROFONO = "callbridge_voice", "callbridge_microphone"
ALTOPARLANTE, ASCOLTO = "callbridge_speaker", "callbridge_listen"
NOME_VOCE, NOME_MICROFONO = "Call Bridge Voice", "Call Bridge Microphone"
NOME_ALTOPARLANTE, NOME_ASCOLTO = "Call Bridge Speaker", "Call Bridge Listen"
NOMI_INTERNI = (VOCE, MICROFONO, ALTOPARLANTE, ASCOLTO)

Esecutore = Callable[[Sequence[str]], str]


class PactlAssente(RuntimeError):
    """Né PipeWire (con pipewire-pulse) né PulseAudio: niente `pactl`."""


def _esegui(argomenti: Sequence[str]) -> str:
    risultato = subprocess.run(list(argomenti), capture_output=True, text=True, timeout=10, check=False)
    if risultato.returncode != 0:
        raise RuntimeError(f"{' '.join(argomenti[:3])}: {risultato.stderr.strip() or risultato.returncode}")
    return risultato.stdout


def serve() -> bool:
    """True su Linux: l'avvio dell'app passa da qui. Le prove automatiche girano su Linux ma simulano Windows:
    lì è spenta (tests/conftest.py), così non toccano il server audio della macchina che le esegue."""
    return sys.platform.startswith("linux")


def disponibile() -> bool:
    return sys.platform.startswith("linux") and shutil.which("pactl") is not None


def _righe(testo: str) -> list[list[str]]:
    return [r.split("\t") for r in testo.splitlines() if r.strip()]


def _nomi(esegui: Esecutore, tipo: str) -> set[str]:
    """Nomi interni di sink o source (`pactl list short sinks`: id, nome, driver, formato, stato)."""
    return {r[1] for r in _righe(esegui(["pactl", "list", "short", tipo])) if len(r) > 1}


def _moduli_nostri(esegui: Esecutore) -> list[str]:
    """Id dei moduli caricati da Call Bridge Translator (`pactl list short modules`: id, nome, argomenti)."""
    nostri = []
    for r in _righe(esegui(["pactl", "list", "short", "modules"])):
        if len(r) > 2 and any(f"{chiave}={nome}" in r[2] for nome in NOMI_INTERNI
                              for chiave in ("sink_name", "source_name")):
            nostri.append(r[0])
    return nostri


def _predefiniti(esegui: Esecutore) -> tuple[str, str]:
    try:
        uscita = esegui(["pactl", "get-default-sink"]).strip()
        ingresso = esegui(["pactl", "get-default-source"]).strip()
    except RuntimeError:  # PulseAudio prima della 15 non ha get-default-*: niente fotografia
        return "", ""
    # PipeWire senza il suo gestore di sessione risponde «@DEFAULT_SINK@» (visto nel cloud): non è un nome vero.
    return ("" if uscita.startswith("@") else uscita), ("" if ingresso.startswith("@") else ingresso)


def _rimetti_predefiniti(esegui: Esecutore, uscita: str, ingresso: str) -> None:
    ora_uscita, ora_ingresso = _predefiniti(esegui)
    for comando, prima, ora in (("set-default-sink", uscita, ora_uscita), ("set-default-source", ingresso, ora_ingresso)):
        if prima and ora != prima and prima not in NOMI_INTERNI:
            try:
                esegui(["pactl", comando, prima])
                log.info("predefinito rimesso com'era: %s %s (il sistema aveva scelto %s)", comando, prima, ora)
            except RuntimeError:
                log.warning("non riesco a rimettere %s su %s", comando, prima)


def _proprieta(descrizione: str) -> str:
    # Un solo argomento (niente shell). Le virgolette doppie fuori e le singole dentro servono a entrambi i
    # server: con device.description="Call Bridge Voice" PipeWire teneva solo «Call» (provato davvero con
    # pipewire-pulse 1.0: senza questa forma Zoom avrebbe mostrato tre dispositivi chiamati «Call»).
    return f"\"device.description='{descrizione}'\""


def _comandi_cavo(uscita: str, nome_uscita: str, ingresso: str, nome_ingresso: str) -> list[list[str]]:
    return [
        ["pactl", "load-module", "module-null-sink", f"sink_name={uscita}",
         f"sink_properties={_proprieta(nome_uscita)}"],
        ["pactl", "load-module", "module-remap-source", f"master={uscita}.monitor", f"source_name={ingresso}",
         f"source_properties={_proprieta(nome_ingresso)}"],
    ]


@dataclass
class EsitoCavi:
    creati: list[str]
    gia_presenti: list[str]

    @property
    def pronti(self) -> bool:
        return bool(self.creati or self.gia_presenti)


def assicura_cavi(interprete: bool = True, esegui: Esecutore = _esegui) -> EsitoCavi:
    """Crea i cavi che mancano (il primo sempre, il secondo se `interprete`). Non tocca quelli che ci sono già:
    chiamarla due volte non ne crea due copie."""
    sink, source = _nomi(esegui, "sinks"), _nomi(esegui, "sources")
    uscita, ingresso = _predefiniti(esegui)
    esito = EsitoCavi([], [])
    cavi = [(VOCE, NOME_VOCE, MICROFONO, NOME_MICROFONO)]
    if interprete:
        cavi.append((ALTOPARLANTE, NOME_ALTOPARLANTE, ASCOLTO, NOME_ASCOLTO))
    try:
        for nome_sink, desc_sink, nome_source, desc_source in cavi:
            crea_sink, crea_source = _comandi_cavo(nome_sink, desc_sink, nome_source, desc_source)
            for nome, comando, presenti in ((nome_sink, crea_sink, sink), (nome_source, crea_source, source)):
                if nome in presenti:
                    esito.gia_presenti.append(nome)
                    continue
                esegui(comando)
                esito.creati.append(nome)
    finally:
        # Anche se un pezzo fallisce a metà: un'uscita già creata può aver preso il posto delle cuffie come
        # predefinita, e lasciata così zittirebbe il PC (e l'avvio dopo fotograferebbe il valore sbagliato).
        if esito.creati:
            log.info("cavi virtuali creati: %s", ", ".join(esito.creati))
            _rimetti_predefiniti(esegui, uscita, ingresso)
    return esito


def togli_cavi(esegui: Esecutore = _esegui) -> int:
    """Toglie tutti i cavi di Call Bridge Translator (prima le sorgenti, poi le uscite a cui sono appese)."""
    moduli = _moduli_nostri(esegui)
    for id_modulo in reversed(moduli):
        try:
            esegui(["pactl", "unload-module", id_modulo])
        except RuntimeError:
            log.warning("modulo %s già tolto", id_modulo)
    return len(moduli)


def adatta_nomi(microfono_virtuale: str, cattura_loro: str) -> tuple[str, str]:
    """Le impostazioni nascono con i nomi dei cavi di Windows («CABLE Input (VB-Audio Virtual Cable)», «Hi-Fi
    Cable Output …»), anche quando si copiano da un PC Windows. Su Linux quei cavi non esistono: al loro posto
    si usano quelli di Call Bridge Translator. Un dispositivo scelto dall'utente che non è un cavo VB-Audio resta com'è
    (chi si è fatto i suoi cavi con PipeWire li tiene)."""
    from .interprete_cuffie import cavo_virtuale

    def adatta(nome: str, nostro: str) -> str:
        cavo = cavo_virtuale(nome) if nome else ""
        return nostro if not nome or (cavo and not cavo.startswith("call bridge")) else nome
    return adatta(microfono_virtuale, NOME_VOCE), adatta(cattura_loro, NOME_ASCOLTO)


def wayland() -> bool:
    """Sessione grafica Wayland (GNOME e KDE recenti di serie): un programma non può ascoltare la tastiera
    mentre il fuoco è su un altro (è una scelta di sicurezza di Wayland), quindi il tasto per parlare globale
    con pynput non arriva quando sei in Zoom. Sotto Xorg (X11) invece funziona."""
    import os
    return sys.platform.startswith("linux") and (
        os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland" or bool(os.environ.get("WAYLAND_DISPLAY")))


def prepara_per_avvio(microfono_virtuale: str, cattura_loro: str, interprete: bool,
                      esegui: Esecutore | None = None) -> tuple[str, str, list[str]]:
    """All'avvio della catena audio su Linux: crea i cavi che mancano e dà i nomi da usare. Se non si riesce,
    si parte lo stesso (sottotitoli e traduzione funzionano, la voce tradotta non va nella call) con un avviso."""
    from .interfaccia import t as _t
    microfono_virtuale, cattura_loro = adatta_nomi(microfono_virtuale, cattura_loro)
    avvisi: list[str] = []
    if esegui is None and not disponibile():
        log.warning("pactl assente: niente cavi virtuali")
        avvisi.append(_t("Non trovo «pactl»: senza, Call Bridge Translator non può creare i suoi microfoni virtuali e la "
                         "voce tradotta non va nella call. Installa il pacchetto «pipewire-pulse» (o «pulseaudio-utils»)."))
        return microfono_virtuale, cattura_loro, avvisi
    try:
        assicura_cavi(interprete, esegui or _esegui)
    except Exception:  # noqa: BLE001 - senza cavi si parte lo stesso, come su Windows senza VB-Cable
        log.exception("cavi virtuali non creati")
        avvisi.append(_t("Non sono riuscito a creare i microfoni virtuali di Call Bridge Translator: la voce tradotta non "
                         "va nella call. Controlla che l'audio del sistema (PipeWire o PulseAudio) sia acceso."))
    return microfono_virtuale, cattura_loro, avvisi


def stato(esegui: Esecutore = _esegui) -> dict[str, bool]:
    presenti = _nomi(esegui, "sinks") | _nomi(esegui, "sources")
    return {nome: nome in presenti for nome in NOMI_INTERNI}


def main(argomenti: list[str]) -> int:
    if not disponibile():
        print("pactl non trovato: serve PipeWire (pacchetto pipewire-pulse) o PulseAudio.", file=sys.stderr)
        return 2
    comando = argomenti[0] if argomenti else "stato"
    if comando == "crea":
        esito = assicura_cavi(interprete=True)
        print("creati:", ", ".join(esito.creati) or "nessuno (c'erano già)")
    elif comando == "togli":
        print("moduli tolti:", togli_cavi())
    else:
        for nome, c in stato().items():
            print(f"{nome}: {'presente' if c else 'manca'}")
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(main(sys.argv[1:]))
