"""Kit di collaudo di Call Bridge Translator, da eseguire sul PC Windows con GPU, audio e modelli.

Copia la cartella `diagnostics` DENTRO la cartella di voicebridge (accanto a voice_bridge.py), attiva il venv e lancia:

    python diagnostics\\collaudo_voicebridge.py controlla           # GPU, Whisper, Ollama, Piper, VB-Cable (e 2° cavo), guardia
    python diagnostics\\collaudo_voicebridge.py cifre               # 100% errori su cifre intercettati? (non serve audio)
    python diagnostics\\collaudo_voicebridge.py registra            # registri le 20 frasi col tuo microfono (una volta)
    python diagnostics\\collaudo_voicebridge.py misura              # latenza + trascrizione + traduzione con i motori veri
    python diagnostics\\collaudo_voicebridge.py valuta FILE.csv     # dopo aver scritto OK/KO nella colonna giudizio
    python diagnostics\\collaudo_voicebridge.py confronta A.csv B.csv  # due profili a confronto (tempi, frasi corrette)

Ogni versione si prova in DUE profili, con risultati separati:
    misura --profilo salvate     # le tue impostazioni (per esempio la voce clonata in cloud)
    misura --profilo standard    # chi installa da zero: tutto locale, Piper, nessuna chiave (dispositivi audio
                                 # presi dai tuoi; le tue impostazioni salvate non vengono toccate)

Cosa misura `misura`: dal rilascio del tasto (fine frase) all'istante in cui il primo audio tradotto viene
consegnato alla riproduzione. È la stessa misura del badge sulla barra (metrica "primo_audio" della pipeline).
NON include: il buffer della scheda audio/VB-Cable (decine di ms) e il ritardo di rete di Zoom/Teams.

Usa la pipeline vera (vb.pipeline_traduzione_live) con i motori costruiti dalle TUE impostazioni salvate
(fabbrica_motori.costruisci), con la guardia di rete attiva come nell'app.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import platform
import os
import re
import statistics
import sys
import threading
import time
from pathlib import Path

QUI = Path(__file__).resolve().parent
RADICE = QUI.parent
sys.path.insert(0, str(RADICE))
try:
    import numpy as np
    from vb import impostazioni as imp_mod
    from vb.impostazioni import Impostazioni
    from vb.pipeline_traduzione_live import PipelineVoiceBridge
    from vb.riconoscimento_whisper import Trascrizione
    from vb.segmentatore_vad import FREQ
    from vb.sintesi_vocale_motori import leggi_wav, ricampiona
    from vb.verifica_cifre_date import confronta
except ImportError as e:  # noqa: F841
    sys.exit(f"Non trovo il pacchetto vb in {RADICE}. Metti la cartella del collaudo dentro voicebridge "
             f"e attiva il venv. Dettaglio: {e}")

FRASI = QUI / "frasi_prova_it_en.csv"
CASI_CIFRE = QUI / "casi_cifre.csv"
FRASI_TRADUZIONI = QUI / "frasi_traduzioni.csv"


def _cartella_risultati() -> Path:
    """Dove scrivere registrazioni e risultati. Prova finale 1.12.1: i CSV finivano in Programs\\CallBridgeTranslator\\collaudo,
    la cartella del programma, che un aggiornamento sostituisce. Su Windows vanno nei dati dell'utente, nella
    stessa cartella dell'app (quella col nome di prima viene spostata da vb/migrazione_nome.py)."""
    if os.name != "nt" or not os.environ.get("LOCALAPPDATA"):
        return QUI
    from vb.migrazione_nome import cartella
    return cartella("LOCALAPPDATA", QUI) / "collaudo"


RISULTATI = _cartella_risultati()
REGISTRAZIONI = RISULTATI / "registrazioni"
OBIETTIVO_LATENZA_MS = 2500
OBIETTIVO_CORRETTE = 0.90
BLOCCO = FREQ // 20  # 50 ms, come la cattura vera


# --------------------------------------------------------------------------------------------- utilità
def leggi_csv(percorso: Path) -> list[dict]:
    with open(percorso, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def scrivi_csv(percorso: Path, righe: list[dict]) -> None:
    with open(percorso, "w", encoding="utf-8-sig", newline="") as f:  # utf-8-sig: Excel legge bene gli accenti
        w = csv.DictWriter(f, fieldnames=list(righe[0].keys()), delimiter=";")
        w.writeheader()
        w.writerows(righe)


def parole(testo: str) -> list[str]:
    return re.findall(r"[\w'%:.]+", testo.lower().replace("’", "'").rstrip("."))


def wer(riferimento: str, ipotesi: str) -> float:
    r, h = [p.strip(".") for p in parole(riferimento)], [p.strip(".") for p in parole(ipotesi)]
    if not r:
        return 0.0 if not h else 1.0
    d = list(range(len(h) + 1))
    for i, rw in enumerate(r, 1):
        prec, d[0] = d[0], i
        for j, hw in enumerate(h, 1):
            prec, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prec + (rw != hw))
    return d[len(h)] / len(r)


def percentile(valori: list[float], p: float) -> float:
    v = sorted(valori)
    if not v:
        return float("nan")
    k = (len(v) - 1) * p
    i = int(k)
    return v[i] + (v[min(i + 1, len(v) - 1)] - v[i]) * (k - i)


def attendi(cond, timeout: float) -> bool:
    fine = time.monotonic() + timeout
    while time.monotonic() < fine:
        if cond():
            return True
        time.sleep(0.02)
    return False


class Eventi:
    """Raccoglie gli eventi che la pipeline manderebbe alla barra."""

    def __init__(self):
        self.lock = threading.Lock()
        self.pipeline = None
        self.azzera()

    def azzera(self):
        with self.lock:
            self.dette, self.trattenute, self.avvisi, self.errori, self.latenze = [], [], [], [], []

    def livello_audio(self, *_): pass
    def stato(self, *_): pass
    def sottotitolo_loro(self, *_): pass

    def frase_mia(self, traduzione, originale):
        with self.lock:
            self.dette.append(traduzione)

    def avviso_cifre(self, id_frase, frase, dettaglio):
        with self.lock:
            self.trattenute.append((frase, dettaglio))
        # Nel collaudo la frase trattenuta viene scartata (come premere "Scarta"): non arriva alla call.
        threading.Thread(target=self.pipeline.conferma_frase, args=(id_frase, False), daemon=True).start()

    def avviso(self, testo):
        with self.lock:
            self.avvisi.append(testo)

    def latenza(self, metrica):
        with self.lock:
            self.latenze.append(dict(metrica))

    def errore(self, testo):
        with self.lock:
            self.errori.append(testo)


def a_riposo(p: PipelineVoiceBridge) -> bool:
    return not p._mio_impegnato() and not p._in_attesa


def parla(p: PipelineVoiceBridge, audio: np.ndarray) -> None:
    """Simula il push-to-talk: premi, l'audio entra a blocchi da 50 ms, rilasci (qui parte il cronometro)."""
    p.inizia_parlato()
    for i in range(0, len(audio), BLOCCO):
        p.audio_mio(audio[i:i + BLOCCO])
    p.fine_parlato()


# --------------------------------------------------------------------------------------------- cifre
class _STTFisso:
    def __init__(self):
        self.testo = ""

    def trascrivi(self, audio, lingua=None, **_):
        return Trascrizione(self.testo, lingua or "it")


class _TraduttoreFisso:
    cloud = False

    def __init__(self):
        self.uscita = ""

    def traduci_stream(self, testo, da, a):
        for i in range(0, len(self.uscita), 5):  # in pezzi, come lo streaming vero
            yield self.uscita[i:i + 5]


class _SintesiMuta:
    cloud = False

    def sintetizza(self, testo, lingua):
        return np.zeros(160, np.float32), 16000


def _mutazioni(rif_en: str) -> list[tuple[str, str]]:
    """Errori artificiali sulla traduzione di riferimento: cifra cambiata e cifra omessa."""
    out = []
    numeri = list(re.finditer(r"\d+(?:[:.,]\d+)*", rif_en))
    if not numeri:
        return out
    m = numeri[-1]
    valore = m.group()
    ultima = int(valore[-1])
    cambiato = valore[:-1] + str(ultima + 1 if ultima < 9 else ultima - 1)  # cambia l'ultima cifra
    out.append((rif_en[:m.start()] + cambiato + rif_en[m.end():], "auto: cifra cambiata"))
    # omissione: toglie il numero e l'eventuale "PM"/"%" attaccato
    tolto = re.sub(r"\s*(by|at|after|on)?\s*" + re.escape(m.group()) + r"(\s*(PM|AM)|%)?", "", rif_en, count=1)
    out.append((re.sub(r"\s+", " ", tolto).replace(" .", "."), "auto: cifra omessa"))
    return out


def comando_cifre(args) -> int:
    righe_csv = leggi_csv(CASI_CIFRE)
    casi = [(r["italiano"], r["traduzione_sbagliata"], r["tipo"]) for r in righe_csv if r["tipo"] != "corretta"]
    n_mano = len(casi)
    # Controllo negativo: traduzioni giuste (le 20 di riferimento + casi insidiosi) che NON vanno trattenute.
    controlli = [(r["italiano"], r["traduzione_sbagliata"], "controllo: casi insidiosi")
                 for r in righe_csv if r["tipo"] == "corretta"]
    for r in leggi_csv(FRASI):
        casi += [(r["italiano"], t, tipo) for t, tipo in _mutazioni(r["inglese_riferimento"])]
        controlli.append((r["italiano"], r["inglese_riferimento"], "controllo: traduzione giusta"))

    stt, trad, eventi = _STTFisso(), _TraduttoreFisso(), Eventi()
    p = PipelineVoiceBridge(Impostazioni(verifica_cifre=True, conferma_cifre_capite=False, solo_locale=True), stt, trad, _SintesiMuta(),
                            lambda a, sr: None, eventi=eventi)
    eventi.pipeline = p

    def prova(it, en):
        eventi.azzera()
        stt.testo, trad.uscita = it, en
        parla(p, np.full(FREQ // 2, 0.05, np.float32))
        attendi(lambda: eventi.dette or eventi.trattenute or eventi.errori, 5)
        attendi(lambda: a_riposo(p), 5)
        time.sleep(0.05)
        with eventi.lock:
            persa = any("forse persa" in a for a in eventi.avvisi)
            return bool(eventi.trattenute), bool(eventi.dette), persa

    righe, intercettati = [], 0
    print(f"\nErrori su cifre: {len(casi)} casi ({n_mano} scritti a mano + mutazioni automatiche delle 20 frasi)\n")
    for it, en, tipo in casi:
        trattenuta, detta, persa = prova(it, en)
        intercettati += trattenuta
        esito = "TRATTENUTA" if trattenuta else ("detta, avviso DOPO" if persa else "DETTA SENZA AVVISO")
        print(f"  {'ok ' if trattenuta else 'NO '} {esito:<20} [{tipo}] {it}  ->  {en}")
        righe.append({"italiano": it, "traduzione": en, "tipo": tipo, "esito": esito})
    falsi = 0
    print(f"\nControllo negativo: traduzioni giuste che NON dovrebbero essere trattenute ({len(controlli)})\n")
    for it, en, tipo in controlli:
        trattenuta, _, _ = prova(it, en)
        falsi += trattenuta
        print(f"  {'NO ' if trattenuta else 'ok '} {'TRATTENUTA (falso allarme)' if trattenuta else 'passa'}  {it} -> {en}")
        righe.append({"italiano": it, "traduzione": en, "tipo": tipo,
                      "esito": "falso allarme" if trattenuta else "passa"})
    p.chiudi()
    quota = intercettati / len(casi)
    print(f"\nIntercettati prima della voce: {intercettati}/{len(casi)} = {quota:.0%}  "
          f"(obiettivo 100%: {'SUPERATO' if quota == 1 else 'NON SUPERATO'})")
    print(f"Falsi allarmi su traduzioni giuste: {falsi}/{len(controlli)}")
    out = RISULTATI / f"esito_cifre_{dt.datetime.now():%Y%m%d_%H%M}.csv"
    RISULTATI.mkdir(parents=True, exist_ok=True)
    scrivi_csv(out, righe)
    print(f"Dettaglio: {out}")
    return 0 if quota == 1 else 1


# --------------------------------------------------------------------------------------------- registra
def comando_registra(args) -> int:
    from vb.cattura_audio_windows import _sc
    sc = _sc()
    imp = imp_mod.carica()
    microfoni = sc.all_microphones()
    mic = next((m for m in microfoni if imp.microfono and imp.microfono.lower() in m.name.lower()),
               sc.default_microphone())
    print(f"Microfono: {mic.name}\nPer ogni frase: INVIO per iniziare, leggi ad alta voce, INVIO per finire.\n"
          f"Parla come in una call vera. 'r' + INVIO dopo una registrazione per rifarla.\n")
    REGISTRAZIONI.mkdir(parents=True, exist_ok=True)
    for r in leggi_csv(FRASI):
        if args.solo and r["id"] not in args.solo:
            continue
        while True:
            input(f"[{r['id']}] «{r['italiano']}»  (INVIO per iniziare) ")
            blocchi, ferma = [], threading.Event()

            def registra():
                with mic.recorder(samplerate=48000, blocksize=2400) as rec:
                    while not ferma.is_set():
                        d = rec.record(numframes=2400)
                        blocchi.append(d.mean(axis=1) if d.ndim > 1 else d)

            t = threading.Thread(target=registra, daemon=True)
            t.start()
            input("     ...registro... INVIO per finire ")
            ferma.set()
            t.join(2)
            audio = ricampiona(np.concatenate(blocchi).astype(np.float32), 48000, FREQ)
            _salva_wav(REGISTRAZIONI / f"{r['id']}.wav", audio)
            if input(f"     salvata ({len(audio) / FREQ:.1f} s). INVIO = avanti, r = rifai ").strip().lower() != "r":
                break
    print(f"\nFatto: {REGISTRAZIONI}")
    return 0


def _salva_wav(percorso: Path, audio: np.ndarray) -> None:
    import wave
    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
    with wave.open(str(percorso), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(FREQ)
        w.writeframes(pcm)


# --------------------------------------------------------------------------------------------- misura
class _Cronometrato:
    """Avvolge un motore vero e annota cosa ha prodotto, senza cambiarne il comportamento."""

    def __init__(self, motore):
        self._m = motore
        self.cloud = getattr(motore, "cloud", False)
        self.ultimo = ""

    def __getattr__(self, nome):
        return getattr(self._m, nome)

    def trascrivi(self, audio, lingua=None, **opzioni):
        tr = self._m.trascrivi(audio, lingua, **opzioni)
        self.ultimo = tr.testo
        return tr

    def traduci_stream(self, testo, da, a, **opzioni):
        self.ultimo = ""
        for pezzo in self._m.traduci_stream(testo, da, a, **opzioni):
            self.ultimo += pezzo
            yield pezzo


def _audio_frase(r: dict, sorgente: str, imp) -> tuple[np.ndarray | None, str]:
    wav = REGISTRAZIONI / f"{r['id']}.wav"
    if sorgente in ("auto", "registrazioni") and wav.exists():
        a, sr = leggi_wav(str(wav))
        return ricampiona(a, sr, FREQ), "voce registrata"
    if sorgente in ("auto", "piper"):
        from vb.sintesi_vocale_motori import SintesiPiper
        piper = SintesiPiper({"it": imp.voce_piper_it})
        if piper.disponibile("it"):
            a, sr = piper.sintetizza(r["italiano"], "it")
            return ricampiona(a, sr, FREQ), "voce Piper (ottimista)"
    return None, "nessun audio"


# Cosa resta delle impostazioni salvate nel profilo «standard»: solo i dispositivi audio e le lingue (cambiano da PC
# a PC e da call a call). Tutto il resto torna come per chi installa da zero.
# Anche le voci Piper installate: sono file di questo PC (senza, la prova sul portatile usava la voce di Windows).
CAMPI_DEL_PC = ("microfono", "uscita_chiamata", "microfono_virtuale", "cattura_loro", "uscita_cuffie",
                "modalita_interprete", "tasto_parla", "mia_lingua", "lingua_interlocutore", "indirizzo_ollama",
                "voce_piper_en", "voce_piper_it", "voci_piper")


def impostazioni_profilo(profilo: str, salvate=None, pc=None):
    """Le impostazioni del profilo di prova. «standard» = come chi installa da zero su QUESTO PC: solo locale,
    Ollama, Piper, nessuna chiave, e i modelli che la configurazione guidata sceglie per la sua scheda video (prova
    sul portatile della 1.12.0: si usavano quelli della 3090 e Whisper large si scaricava in silenzio). Non salva
    mai niente su disco."""
    salvate = salvate if salvate is not None else imp_mod.carica()
    if profilo == "salvate":
        return salvate
    if profilo != "standard":
        raise ValueError(profilo)
    from vb.configurazione_iniziale import rileva_pc, scegli_motori
    imp = Impostazioni()
    for campo in CAMPI_DEL_PC:
        setattr(imp, campo, getattr(salvate, campo))
    scelta = scegli_motori(pc or rileva_pc())
    imp.modello_whisper, imp.whisper_su_gpu, imp.modello_ollama = (scelta.modello_whisper, scelta.whisper_su_gpu,
                                                                   scelta.modello_ollama)
    return imp


def comando_misura(args) -> int:
    from vb.fabbrica_motori import costruisci, provider_cloud
    from vb.guardia_rete import GUARDIA

    profilo = getattr(args, "profilo", "salvate")
    imp = impostazioni_profilo(profilo)
    modello = getattr(args, "modello_traduzione", None)
    if modello:   # confronto tra modelli: solo per questa prova, le impostazioni salvate non cambiano
        imp.motore_traduzione, imp.modello_ollama = "ollama", modello
    print(f"Profilo: {profilo}" + (f"  modello di traduzione: {modello}" if modello else ""))
    # Sempre detto prima: un modello che manca si scarica (Whisper large-v3-turbo sono 1,6 GB).
    print(f"Whisper {imp.modello_whisper} ({'scheda video' if imp.whisper_su_gpu else 'processore'}), "
          f"traduzione {imp.modello_ollama if imp.motore_traduzione == 'ollama' else imp.motore_traduzione}, "
          f"voci Piper: {', '.join(sorted(imp.percorsi_voci())) or 'nessuna (voce di Windows)'}")
    imp.salva_trascrizioni = False  # il collaudo non scrive trascrizioni su disco
    # La conferma manuale delle cifre fermerebbe metà delle frasi: qui si misura la catena automatica.
    imp.conferma_cifre_capite = False
    GUARDIA.installa()
    GUARDIA.configura(True, imp.indirizzo_ollama)
    motori = costruisci(imp)
    GUARDIA.configura(imp.solo_locale, imp.indirizzo_ollama, provider_cloud(motori))
    if getattr(args, "senza_sistema", False):
        motori.traduttore.senza_sistema = True
    for a in motori.avvisi:
        print("AVVISO motori:", a)
    # Come voice_bridge.py: Ollama carica il modello mentre carichiamo Whisper.
    precarico = None
    if getattr(motori.traduttore, "precarica", None):
        esito_precarico: dict = {}

        def _precarica():
            t0 = time.monotonic()
            esito_precarico["ok"] = motori.traduttore.precarica()
            esito_precarico["s"] = time.monotonic() - t0
        precarico = threading.Thread(target=_precarica, daemon=True, name="precarica-ollama")
        precarico.start()
    print("Carico Whisper...")
    t = time.monotonic()
    motori.riconoscitore.carica()
    print(f"Whisper {imp.modello_whisper} su {motori.riconoscitore.dispositivo} in {time.monotonic() - t:.1f} s")
    if motori.riconoscitore.dispositivo != "cuda":
        print("ATTENZIONE: Whisper è su CPU. L'obiettivo di 2,5 s vale con GPU.")
    if precarico:
        precarico.join(130)
        print(f"Ollama {imp.modello_ollama} precaricato: {'sì' if esito_precarico.get('ok') else 'NO'}"
              f" in {esito_precarico.get('s', 0):.1f} s")
    print(f"Traduzione: {type(motori.traduttore).__name__}  Voce: {type(motori.sintesi).__name__}  "
          f"Rete: {'solo locale' if imp.solo_locale else 'cloud'}")

    riproduci = lambda audio, sr: None  # noqa: E731
    if args.suona:
        from vb.cattura_audio_windows import AudioWindows
        riproduci = AudioWindows(imp.microfono, imp.uscita_chiamata, imp.microfono_virtuale).riproduci
        print(f"La voce tradotta esce davvero su {imp.microfono_virtuale}")

    stt, trad = _Cronometrato(motori.riconoscitore), _Cronometrato(motori.traduttore)
    eventi = Eventi()
    p = PipelineVoiceBridge(imp, stt, trad, motori.sintesi, riproduci, mascheratore=motori.mascheratore,
                            eventi=eventi, sintesi_riserva=motori.sintesi_riserva)
    eventi.pipeline = p

    frasi = [r for r in leggi_csv(FRASI) if not args.solo or r["id"] in args.solo]
    print("\nRiscaldamento (escluso dalle misure)...")
    audio0, _ = _audio_frase(frasi[0], args.sorgente, imp)
    if audio0 is None:
        sys.exit("Nessun audio: esegui prima `registra`, oppure scarica la voce Piper italiana "
                 "(python installer/scarica_voci_piper.py) e usa --sorgente piper.")
    for _ in range(2):
        eventi.azzera()
        parla(p, audio0)
        attendi(lambda: eventi.latenze or eventi.trattenute or eventi.errori, 120)
        attendi(lambda: a_riposo(p), 120)

    righe = []
    for giro in range(args.ripeti):
        for r in frasi:
            audio, origine = _audio_frase(r, args.sorgente, imp)
            if audio is None:
                print(f"[{r['id']}] saltata: nessun audio")
                continue
            eventi.azzera()
            parla(p, audio)
            attendi(lambda: eventi.latenze or eventi.trattenute or eventi.errori, 60)
            attendi(lambda: a_riposo(p), 60)
            time.sleep(0.1)
            with eventi.lock:
                lat = eventi.latenze[0] if eventi.latenze else {}
                trattenute, errori, avvisi = list(eventi.trattenute), list(eventi.errori), list(eventi.avvisi)
            traduzione = trad.ultimo.strip()
            problemi = []
            cifre = confronta(r["italiano"], "it", traduzione, "en")
            if not cifre.ok:
                problemi.append("cifre: " + cifre.dettaglio)
            for termine in filter(None, r["termini_attesi"].split("|")):
                if termine.lower() not in traduzione.lower():
                    problemi.append(f"manca '{termine}'")
            w = wer(r["italiano"], stt.ultimo)
            if w > 0.15:
                problemi.append(f"trascrizione imprecisa (WER {w:.0%})")
            righe.append({
                "profilo": profilo, "voce": type(motori.sintesi).__name__,
                "traduttore": getattr(motori.traduttore, "modello", type(motori.traduttore).__name__),
                "giro": giro + 1, "id": r["id"], "audio": origine,
                "italiano_letto": r["italiano"], "trascrizione": stt.ultimo, "wer": f"{w:.2f}",
                "traduzione": traduzione, "riferimento_en": r["inglese_riferimento"],
                "trattenuta": "si" if trattenute else "no",
                "riconoscimento_ms": lat.get("riconoscimento", ""), "prima_frase_ms": lat.get("prima_frase", ""),
                "latenza_ms": lat.get("primo_audio", ""),
                "controllo_auto": "; ".join(problemi) or "nessun problema visto",
                "errori": " | ".join(errori), "avvisi": " | ".join(a for a in avvisi if "Carico" not in a),
                "giudizio": "",
            })
            ms = lat.get("primo_audio")
            print(f"[{r['id']}] {('%5d ms' % ms) if ms else ' trattenuta' if trattenute else '   ERRORE'}"
                  f"  WER {w:.0%}  «{traduzione}»" + (f"  ⚠ {'; '.join(problemi)}" if problemi else ""))
    p.chiudi()

    etichetta = profilo + (f"_{modello.replace(':', '-').replace('/', '-')}" if modello else "")
    out = RISULTATI / f"risultati_{etichetta}_{dt.datetime.now():%Y%m%d_%H%M}.csv"
    RISULTATI.mkdir(parents=True, exist_ok=True)
    scrivi_csv(out, righe)
    _riepilogo(righe)
    rete = GUARDIA.riepilogo()
    esterne = sorted({v.host for v in GUARDIA.registro if v.permessa and v.motivo != "loopback"})
    bloccate = sorted({v.host for v in GUARDIA.registro if not v.permessa})
    print(f"\nGuardia di rete: {rete['permesse']} permesse, {rete['bloccate']} bloccate")
    print(f"  destinazioni non locali permesse: {', '.join(esterne) or 'nessuna'}")
    print(f"  destinazioni bloccate: {', '.join(bloccate) or 'nessuna'}")
    print(f"\nRisultati: {out}\nAprilo con Excel, scrivi OK o KO nella colonna 'giudizio' per ogni frase "
          f"(OK = la diresti così in una call), salva e lancia:\n  python diagnostics\\collaudo_voicebridge.py valuta \"{out}\"")
    return 0


def _riepilogo(righe: list[dict]) -> None:
    lat = [float(r["latenza_ms"]) for r in righe if str(r["latenza_ms"]).strip()]
    print("\n================ RIEPILOGO ================")
    if lat:
        sotto = sum(v < OBIETTIVO_LATENZA_MS for v in lat)
        print(f"Latenza fine frase -> inizio voce: mediana {percentile(lat, .5):.0f} ms, "
              f"p90 {percentile(lat, .9):.0f} ms, max {max(lat):.0f} ms")
        print(f"  sotto 2,5 s: {sotto}/{len(lat)}  -> obiettivo (p90 < 2500 ms): "
              f"{'SUPERATO' if percentile(lat, .9) < OBIETTIVO_LATENZA_MS else 'NON SUPERATO'}")
    tr = sum(r["trattenuta"] == "si" for r in righe)
    if tr:
        print(f"Frasi trattenute dal controllo cifre (escluse dalla latenza): {tr}")
    wers = [float(r["wer"]) for r in righe]
    if wers:
        print(f"Trascrizione: WER medio {statistics.mean(wers):.0%}")
    sospette = sum(r["controllo_auto"] != "nessun problema visto" for r in righe)
    print(f"Controllo automatico: {sospette}/{len(righe)} frasi da guardare con attenzione")
    giudicate = [r for r in righe if str(r.get("giudizio", "")).strip()]
    if giudicate:
        ok = sum(str(r["giudizio"]).strip().upper() in ("OK", "SI", "SÌ", "1", "Y") for r in giudicate)
        quota = ok / len(giudicate)
        print(f"Frasi corrette (tuo giudizio): {ok}/{len(giudicate)} = {quota:.0%}  -> obiettivo 90%: "
              f"{'SUPERATO' if quota >= OBIETTIVO_CORRETTE else 'NON SUPERATO'}")
        if len(giudicate) < len(righe):
            print(f"  (mancano {len(righe) - len(giudicate)} giudizi)")


def comando_confronta(args) -> int:
    """Due CSV di `misura` (di solito profilo salvate e standard) uno accanto all'altro."""
    for nome in (args.a, args.b):
        righe = leggi_csv(Path(nome))
        profili = sorted({r.get("profilo", "?") for r in righe})
        voci = sorted({r.get("voce", "?") for r in righe})
        print(f"\n######## {Path(nome).name}  profilo {', '.join(profili)}  voce {', '.join(voci)}")
        _riepilogo(righe)
    return 0


def comando_valuta(args) -> int:
    _riepilogo(leggi_csv(Path(args.file)))
    print("\nPer il terzo obiettivo (100% errori su cifre intercettati): python diagnostics\\collaudo_voicebridge.py cifre")
    return 0


# --------------------------------------------------------------------------------------------- controlla
def _predefinita(sc) -> str:
    try:
        return sc.default_speaker().name
    except Exception:  # noqa: BLE001
        return ""


def controlli_interprete(imp, microfoni: list[str], uscite: list[str], uscita_predefinita: str = ""):
    """Modalità interprete: c'è il secondo cavo, e l'instradamento non fa eco? Righe (nome, esito, dettaglio);
    esito None = solo informazione (modalità spenta)."""
    from vb.interprete_cuffie import cavo_virtuale, problemi_instradamento, stesso_cavo

    def trova(nome, elenco):
        return next((d for d in elenco if d.lower() == nome.lower()), None) or \
            next((d for d in elenco if nome and (nome.lower() in d.lower() or d.lower() in nome.lower())), None)

    virtuale = trova(imp.microfono_virtuale, uscite) or imp.microfono_virtuale
    # un cavo virtuale in registrazione che NON sia l'altro capo del microfono virtuale
    secondi = [m for m in microfoni if cavo_virtuale(m) and not stesso_cavo(m, virtuale)]
    if not imp.modalita_interprete:
        return [("Modalità interprete", None,
                 "spenta. Secondo cavo virtuale (Hi-Fi Cable o VB-Cable A+B) " +
                 (f"presente: {secondi[0]}" if secondi else "non installato: serve solo per accenderla"))]
    cattura = trova(imp.cattura_loro, microfoni)
    cuffie = (trova(imp.uscita_cuffie, uscite) if imp.uscita_cuffie else None) or uscita_predefinita
    righe = [("Modalità interprete: secondo cavo virtuale installato (Hi-Fi Cable, A+B o Voicemeeter)", bool(secondi),
              "; ".join(secondi) or "nessun secondo cavo tra i microfoni (es. «Hi-Fi Cable Output»): "
                                    "VB-Audio Hi-Fi Cable è gratuito, vb-audio.com/Cable"),
             ("Modalità interprete: audio della call impostato esiste", cattura is not None, imp.cattura_loro)]
    problemi = problemi_instradamento(cattura or imp.cattura_loro, cattura is not None, virtuale, cuffie)
    if cattura is None:
        problemi = problemi[1:]  # il cavo che manca è già la riga sopra
    righe.append(("Modalità interprete: instradamento senza eco", not problemi,
                  " | ".join(problemi) or f"call da «{cattura}», cuffie «{cuffie or 'predefinite'}», "
                                          f"originale al {imp.volume_originale}%"))
    lingua = imp.mia_lingua
    percorso = {"en": imp.voce_piper_en, "it": imp.voce_piper_it}.get(lingua, "")
    righe.append((f"Modalità interprete: voce Piper {lingua} per le cuffie", bool(percorso) and Path(percorso).is_file(),
                  percorso or "non impostata: in cuffia parlerebbe la voce di Windows"))
    return righe


def comando_controlla(args) -> int:
    import json
    import urllib.request
    from vb.guardia_rete import GUARDIA

    imp = imp_mod.carica()
    esiti = []

    def voce(nome, ok, dettaglio=""):
        esiti.append(ok)
        print(f"  [{'OK' if ok else '!!'}] {nome}" + (f": {dettaglio}" if dettaglio else ""))

    print(f"Sistema: {platform.platform()}  Python {platform.python_version()}")
    voce("Windows", sys.platform == "win32", sys.platform)
    voce("Python 3.11 o 3.12", sys.version_info[:2] in ((3, 11), (3, 12)), platform.python_version())
    try:
        import ctranslate2
        n = ctranslate2.get_cuda_device_count()
        voce("GPU CUDA vista da faster-whisper", n > 0, f"{n} dispositivi")
    except Exception as e:  # noqa: BLE001
        voce("GPU CUDA vista da faster-whisper", False, f"{type(e).__name__}: {e}")
    print(f"Impostazioni: traduzione={imp.motore_traduzione}/{imp.modello_ollama}  voce={imp.motore_voce}  "
          f"whisper={imp.modello_whisper}  solo_locale={imp.solo_locale}  verifica_cifre={imp.verifica_cifre}")
    voce("Solo locale attivo", imp.solo_locale)
    voce("Verifica cifre attiva", imp.verifica_cifre)

    proxy = {k: v for k, v in urllib.request.getproxies().items() if k in ("http", "https", "all")}
    print("  proxy configurati sul PC:", ", ".join(f"{k}={v}" for k, v in proxy.items()) or "nessuno",
          "(Call Bridge Translator 1.1 li spegne per il proprio processo)" if proxy else "")
    GUARDIA.installa()
    GUARDIA.configura(True, imp.indirizzo_ollama)
    try:
        with urllib.request.urlopen(imp.indirizzo_ollama.rstrip("/") + "/api/tags", timeout=5) as r:
            modelli = [m["name"] for m in json.load(r).get("models", [])]
        voce("Ollama raggiungibile", True, imp.indirizzo_ollama)
        voce(f"Modello {imp.modello_ollama} presente", any(m.startswith(imp.modello_ollama) for m in modelli),
             ", ".join(modelli) or "nessun modello")
    except Exception as e:  # noqa: BLE001
        voce("Ollama raggiungibile", False, f"{type(e).__name__}: {e}")
    # Dalla 1.1 la guardia spegne i proxy del processo e ferma i CONNECT verso host non permessi.
    dopo = {k: v for k, v in urllib.request.getproxies().items() if k in ("http", "https", "all")}
    voce("Proxy spenti per Call Bridge Translator", not dopo, ", ".join(f"{k}={v}" for k, v in dopo.items()) or "nessuno")
    GUARDIA.configura(True, imp.indirizzo_ollama)
    prima = len(GUARDIA.registro)
    try:
        urllib.request.urlopen("https://example.com", timeout=5)
        voce("Guardia di rete blocca l'esterno", False, "example.com RAGGIUNTO in modalità solo locale")
    except Exception as e:  # noqa: BLE001
        nuove = list(GUARDIA.registro)[prima:]
        fermata = any(not v.permessa for v in nuove) or "Call Bridge Translator" in str(e)
        voce("Guardia di rete blocca l'esterno", fermata,
             "bloccata dalla guardia" if fermata else f"NON fermata dalla guardia, fallita per altro: {e}"[:160])

    for lingua, percorso in (("en", imp.voce_piper_en), ("it", imp.voce_piper_it)):
        voce(f"Voce Piper {lingua}", bool(percorso) and Path(percorso).is_file(), percorso or "non impostata")
    try:
        from vb.cattura_audio_windows import _sc
        sc = _sc()
        uscite = [s.name for s in sc.all_speakers()]
        voce("VB-Cable installato (CABLE Input)", any("cable input" in u.lower() for u in uscite))
        voce("Microfono virtuale impostato esiste", any(imp.microfono_virtuale.lower() in u.lower() for u in uscite),
             imp.microfono_virtuale)
        microfoni = [m.name for m in sc.all_microphones()]
        for nome, ok, dettaglio in controlli_interprete(imp, microfoni, uscite, _predefinita(sc)):
            if ok is None:  # modalità spenta: si dice com'è messo il PC, senza contarlo tra i controlli
                print(f"  [--] {nome}: {dettaglio}")
            else:
                voce(nome, ok, dettaglio)
        print("  uscite audio:", "; ".join(uscite))
        print("  microfoni:", "; ".join(microfoni))
    except Exception as e:  # noqa: BLE001
        voce("soundcard / WASAPI", False, f"{type(e).__name__}: {e}")
    if args.whisper:
        from vb.fabbrica_motori import costruisci
        motori = costruisci(imp)
        t = time.monotonic()
        motori.riconoscitore.carica()
        carico = time.monotonic() - t
        t = time.monotonic()
        motori.riconoscitore.trascrivi(np.zeros(FREQ * 3, np.float32), "it")
        voce("Whisper su GPU", motori.riconoscitore.dispositivo == "cuda",
             f"{motori.riconoscitore.dispositivo}, caricato in {carico:.1f} s, 3 s di audio in "
             f"{(time.monotonic() - t) * 1000:.0f} ms")
    print(f"\n{sum(esiti)}/{len(esiti)} controlli superati")
    return 0 if all(esiti) else 1


# --------------------------------------------------------------------------------------------- traduzioni
def _normalizza(testo: str) -> str:
    t = testo.lower().replace("’", "'")
    t = re.sub(r"[^\w'\s:]", " ", t)
    return " ".join(t.split())


def giudica_traduzione(uscita: str, attese: list[str], vietate: list[str]) -> str:
    """OK = uguale a una delle traduzioni attese (a meno di maiuscole e punteggiatura); KO = contiene un errore
    noto; GUARDA = diversa dalle attese ma senza errori noti (spesso va bene: decidi tu)."""
    n = _normalizza(uscita)
    if any(v and _normalizza(v) in n.split() or (v and " " in v.strip() and _normalizza(v) in n) for v in vietate):
        return "KO"
    if any(n == _normalizza(a) for a in attese if a):
        return "OK"
    return "GUARDA"


def comando_traduzioni(args) -> int:
    """Le frasi di frasi_traduzioni.csv nel traduttore vero (quello delle impostazioni), con la stessa rifinitura
    dell'app. Serve a confrontare prompt e modelli: --senza-esempi misura quanto aiutano gli esempi."""
    from vb.fabbrica_motori import costruisci, provider_cloud
    from vb.guardia_rete import GUARDIA
    from vb.traduzione_motori import rifinisci

    imp = imp_mod.carica()
    if args.modello:
        imp.modello_ollama = args.modello
    GUARDIA.installa()
    GUARDIA.configura(True, imp.indirizzo_ollama)
    motori = costruisci(imp)
    GUARDIA.configura(imp.solo_locale, imp.indirizzo_ollama, provider_cloud(motori))
    trad = motori.traduttore
    trad.esempi = not args.senza_esempi
    if getattr(args, "senza_sistema", False):
        trad.senza_sistema = True
    nome = getattr(trad, "modello", type(trad).__name__)
    print(f"Traduttore: {type(trad).__name__} {nome}  esempi={'no' if args.senza_esempi else 'sì'}")
    if getattr(trad, "precarica", None):
        trad.precarica()
    righe = [r for r in leggi_csv(FRASI_TRADUZIONI) if not args.solo or r["id"] in args.solo]
    esiti, primi, totali = [], [], []
    for _ in range(args.ripeti):
        for r in righe:
            contesto = [r["contesto"]] if r.get("contesto") else None
            t0 = time.monotonic()
            primo, uscita = None, ""
            flusso = (trad.traduci_stream(r["testo"], r["da"], r["a"], contesto=contesto)
                      if getattr(trad, "usa_contesto", False) else trad.traduci_stream(r["testo"], r["da"], r["a"]))
            for pezzo in flusso:
                if primo is None and pezzo.strip():
                    primo = time.monotonic() - t0
                uscita += pezzo
            totale = time.monotonic() - t0
            uscita = rifinisci(uscita.strip(), r["a"])
            esito = giudica_traduzione(uscita, r["attese"].split("|"), (r.get("vietate") or "").split("|"))
            esiti.append({"id": r["id"], "da_a": f"{r['da']}>{r['a']}", "testo": r["testo"], "traduzione": uscita,
                          "esito": esito, "primo_ms": int((primo or totale) * 1000), "totale_ms": int(totale * 1000),
                          "attese": r["attese"]})
            primi.append((primo or totale) * 1000)
            totali.append(totale * 1000)
            segno = {"OK": "ok ", "KO": "KO ", "GUARDA": "?? "}[esito]
            print(f"[{r['id']}] {segno} {int(totale * 1000):5d} ms  «{r['testo']}» -> «{uscita}»")
    n = len(esiti)
    conta = {e: sum(1 for x in esiti if x["esito"] == e) for e in ("OK", "GUARDA", "KO")}
    print(f"\nOK {conta['OK']}/{n}   da guardare {conta['GUARDA']}   KO {conta['KO']}")
    if n:
        print(f"Primo pezzo: mediana {statistics.median(primi):.0f} ms   Totale: mediana {statistics.median(totali):.0f} ms, "
              f"p90 {sorted(totali)[max(0, int(0.9 * n) - 1)]:.0f} ms")
    uscita_csv = RISULTATI / f"traduzioni_{dt.datetime.now():%Y%m%d_%H%M}{'_senza_esempi' if args.senza_esempi else ''}.csv"
    RISULTATI.mkdir(parents=True, exist_ok=True)
    with open(uscita_csv, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(esiti[0]) if esiti else ["id"], delimiter=";")
        w.writeheader()
        w.writerows(esiti)
    print(f"Dettaglio: {uscita_csv}  (le righe '??' sono diverse dalle attese: spesso vanno bene, giudica tu)")
    return 0 if conta["KO"] == 0 else 1


def main() -> int:
    from vb.certificati import usa_certificati_di_sistema
    usa_certificati_di_sistema()
    ap = argparse.ArgumentParser(description="Collaudo di Call Bridge Translator")
    sub = ap.add_subparsers(dest="comando", required=True)
    c = sub.add_parser("controlla", help="verifica l'ambiente")
    c.add_argument("--whisper", action="store_true", help="carica anche Whisper e misura una trascrizione")
    sub.add_parser("cifre", help="errori su cifre iniettati: quanti vengono trattenuti prima della voce")
    r = sub.add_parser("registra", help="registra le frasi di prova col tuo microfono")
    r.add_argument("--solo", nargs="*", help="solo questi id, es. 03 08")
    m = sub.add_parser("misura", help="latenza e qualità con i motori veri")
    m.add_argument("--sorgente", choices=("auto", "registrazioni", "piper"), default="auto")
    m.add_argument("--ripeti", type=int, default=1, help="giri sul set (per statistiche più stabili)")
    m.add_argument("--solo", nargs="*", help="solo questi id")
    m.add_argument("--suona", action="store_true", help="manda davvero la voce su VB-Cable")
    m.add_argument("--modello-traduzione", help="un altro modello Ollama solo per questa prova, es. qwen3.5:9b")
    m.add_argument("--senza-sistema", action="store_true",
                   help="istruzioni nel messaggio dell'utente (modelli che non leggono il messaggio di sistema)")
    m.add_argument("--profilo", choices=("salvate", "standard"), default="salvate",
                   help="salvate = le tue impostazioni; standard = come chi installa da zero (locale, Piper)")
    cf = sub.add_parser("confronta", help="riepilogo di due CSV di misura (due profili) uno dopo l'altro")
    cf.add_argument("a")
    cf.add_argument("b")
    t = sub.add_parser("traduzioni", help="frasi di prova nel traduttore vero: errori noti, frasi giuste, tempi")
    t.add_argument("--senza-esempi", action="store_true", help="senza gli esempi nel prompt, per confronto")
    t.add_argument("--modello", help="un altro modello Ollama solo per questa prova, es. qwen3:14b")
    t.add_argument("--senza-sistema", action="store_true",
                   help="istruzioni nel messaggio dell'utente (modelli che non leggono il messaggio di sistema)")
    t.add_argument("--ripeti", type=int, default=1)
    t.add_argument("--solo", nargs="*", help="solo questi id, es. e01 e04")
    v = sub.add_parser("valuta", help="calcola gli obiettivi da un CSV con i tuoi giudizi")
    v.add_argument("file")
    args = ap.parse_args()
    return {"controlla": comando_controlla, "cifre": comando_cifre, "registra": comando_registra,
            "misura": comando_misura, "valuta": comando_valuta, "confronta": comando_confronta,
            "traduzioni": comando_traduzioni}[args.comando](args)


if __name__ == "__main__":
    sys.exit(main())
