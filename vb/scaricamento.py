"""Scaricamento dei modelli con avanzamento, tempo massimo, ripresa e verifica.

Perché non `piper.download_voices`: usa urlopen senza tempo massimo, quindi una connessione che si ferma
resta appesa per sempre (prova del setup 1.7.3 in Windows Sandbox: passo 5 fermo 15 minuti senza un numero),
e scrive direttamente il file finale, così un file a metà sembrerebbe una voce già scaricata.

Qui:
  - ogni lettura ha un tempo massimo (`ferma_dopo`): se per tanti secondi non arriva niente si riprova;
  - si riprende da dove si era arrivati (intestazione Range), fino a `tentativi` volte;
  - si scrive in «<nome>.parziale» e si rinomina solo quando la lunghezza torna;
  - se Hugging Face dichiara l'impronta SHA-256 del file (X-Linked-Etag, per i file grandi), la si controlla;
  - si seguono solo rinvii HTTPS verso Hugging Face e il suo CDN;
  - l'avanzamento dice MB fatti, totali e velocità.
"""
from __future__ import annotations

import collections
import hashlib
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HOST_AMMESSI = ("huggingface.co", "hf.co")
URL_VOCE_PIPER = ("https://huggingface.co/rhasspy/piper-voices/resolve/main/{famiglia}/{codice}/{nome}/{qualita}/"
                  "{codice}-{nome}-{qualita}{estensione}?download=true")
_VOCE = re.compile(r"^(?P<famiglia>[a-z]{2,3})_(?P<regione>[A-Z]{2})-(?P<nome>[a-z0-9_]+)-(?P<qualita>[a-z_]+)$")
_SHA256 = re.compile(r'^"?([0-9a-f]{64})"?$')


VOCI_PREDEFINITE = {"en": "en_US-lessac-medium", "it": "it_IT-paola-medium"}

# Impronte SHA-256 fissate nel codice per le voci predefinite: un file diverso (troncato, alterato, o cambiato
# sul sito) viene scartato, invece di registrarne l'impronta al primo scaricamento.
# (Scaricate da huggingface.co/rhasspy/piper-voices il 4/12/2026; per i .onnx coincidono con X-Linked-Etag.)
IMPRONTE_VOCI: dict[str, str] = {
    "en_US-lessac-medium.onnx": "5efe09e69902187827af646e1a6e9d269dee769f9877d17b16b1b46eeaaf019f",       # 63201294 B
    "en_US-lessac-medium.onnx.json": "efe19c417bed055f2d69908248c6ba650fa135bc868b0e6abb3da181dab690a0",  # 4885 B
    "it_IT-paola-medium.onnx": "f9b8658aa8c01f8280aa88488f6e7643a639b6225a81514c40440a01f6364a20",        # 63221984 B
    "it_IT-paola-medium.onnx.json": "10e46e8534dd2d4051f1534ba6542f189f854454acea44a6d45ff464a83260fa",   # 6114 B
}


class ErroreScaricamento(RuntimeError):
    pass


def _host_ammesso(url: str) -> bool:
    parti = urllib.parse.urlsplit(url)
    host = (parti.hostname or "").lower()
    return parti.scheme == "https" and any(host == h or host.endswith("." + h) for h in HOST_AMMESSI)


class _Rinvii(urllib.request.HTTPRedirectHandler):
    """Segue i rinvii solo verso Hugging Face in HTTPS e ricorda le intestazioni della prima risposta
    (lì c'è l'impronta SHA-256 dichiarata del file)."""

    def __init__(self):
        super().__init__()
        self.prime_intestazioni = None

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if self.prime_intestazioni is None:
            self.prime_intestazioni = headers
        if not _host_ammesso(newurl):
            raise ErroreScaricamento(f"rinvio verso un indirizzo non ammesso: {urllib.parse.urlsplit(newurl).hostname}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _mb(byte: float) -> str:
    return f"{byte / 1e6:.0f}" if byte >= 10e6 else f"{byte / 1e6:.1f}".replace(".", ",")


def testo_avanzamento(etichetta: str, fatto: int, totale: int | None, velocita: float) -> str:
    v = f"{velocita / 1e6:.1f} MB/s".replace(".", ",") if velocita >= 1e5 else f"{velocita / 1e3:.0f} kB/s"
    if totale:
        resto = (totale - fatto) / velocita if velocita > 0 else 0
        stima = f", circa {int(resto // 60)} min {int(resto % 60)} s" if velocita > 0 and resto >= 5 else ""
        return f"{etichetta}: {_mb(fatto)} di {_mb(totale)} MB ({v}{stima})"
    return f"{etichetta}: {_mb(fatto)} MB ({v})"


def impronta(percorso: Path) -> str:
    h = hashlib.sha256()
    with open(percorso, "rb") as f:
        for blocco in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blocco)
    return h.hexdigest()


class _Lenta(Exception):
    """La connessione è viva ma lentissima: conviene chiuderla e aprirne un'altra."""


def scarica_file(url: str, destinazione: Path, etichetta: str, avanzamento=None, ferma_dopo: float = 30.0,
                 tentativi: int = 4, attesa: str | None = None, lenta_sotto: float = 150_000, crollo_sotto: float = 1_000_000,
                 finestra: float = 5.0, riaperture: int = 8, _apri=None) -> Path:
    """Scarica `url` in `destinazione`. avanzamento(testo, frazione 0-1 o None). Solleva ErroreScaricamento.

    Connessione viva ma lentissima (prova della 1.7.5: 31 kB/s per la seconda voce, mentre lo stesso file dallo
    stesso PC arriva in 55 s): la velocità è una media mobile sugli ultimi `finestra` secondi (non dall'inizio,
    che reagiva tardi e mostrava stime come «124 min»). Dopo i primi `finestra` secondi della connessione, se
    quella media scende sotto `lenta_sotto` byte/s, oppure sotto un quarto del picco della stessa connessione
    (picco di almeno 600 kB/s e media sotto `crollo_sotto`, 1 MB/s: nella prova della 1.7.7 la regola del picco
    da sola riapriva anche a 3700 kB/s), si chiude e si riapre riprendendo dal punto raggiunto, fino a `riaperture`
    volte: spesso la nuova connessione finisce su un altro server del CDN e chiude il file in pochi secondi
    (misure sul PC: 3,5 s dopo la riapertura). Dopo l'ultima riapertura si continua com'è, senza fermarsi."""
    if not _host_ammesso(url):
        raise ErroreScaricamento(f"indirizzo non ammesso: {url}")
    destinazione = Path(destinazione)
    parziale = destinazione.with_name(destinazione.name + ".parziale")
    totale = None
    dichiarata = None
    ultimo_errore = None
    riuscito = False
    tentativo, lente = 0, 0
    while tentativo < tentativi:
        tentativo += 1
        gia = parziale.stat().st_size if parziale.exists() else 0
        rinvii = _Rinvii()
        apri = _apri or urllib.request.build_opener(urllib.request.ProxyHandler(), rinvii).open
        richiesta = urllib.request.Request(url, headers={"User-Agent": "VoiceBridge", "Accept-Encoding": "identity"})
        if gia:
            richiesta.add_header("Range", f"bytes={gia}-")
        try:
            with apri(richiesta, timeout=ferma_dopo) as r:
                if rinvii.prime_intestazioni is not None and dichiarata is None:
                    m = _SHA256.match(rinvii.prime_intestazioni.get("X-Linked-Etag", "") or "")
                    dichiarata = m.group(1) if m else None
                stato = getattr(r, "status", 200)
                if gia and stato != 206:  # il server ricomincia da capo: si butta il pezzo vecchio
                    gia = 0
                lunghezza = r.headers.get("Content-Length")
                if lunghezza and lunghezza.isdigit():
                    totale = gia + int(lunghezza)
                fatto, inizio, ultimo_avviso = gia, time.monotonic(), 0.0
                campioni = collections.deque([(inizio, fatto)])  # (istante, byte) degli ultimi `finestra` s
                picco = 0.0
                with open(parziale, "ab" if gia else "wb") as f:
                    while True:
                        blocco = r.read(16 * 1024)  # blocchi piccoli: la decisione arriva presto anche se lenta
                        if not blocco:
                            break
                        f.write(blocco)
                        fatto += len(blocco)
                        adesso = time.monotonic()
                        campioni.append((adesso, fatto))
                        while len(campioni) > 2 and adesso - campioni[1][0] >= finestra:
                            campioni.popleft()
                        durata = adesso - campioni[0][0]
                        velocita = (fatto - campioni[0][1]) / max(durata, 1e-3)
                        if durata >= finestra * 0.9:
                            picco = max(picco, velocita)
                            if adesso - inizio >= finestra and lente < riaperture and not (totale and fatto >= totale):
                                if velocita < lenta_sotto or (picco >= 600_000 and velocita < min(picco / 4, crollo_sotto)):
                                    raise _Lenta(velocita)
                        if avanzamento and adesso - ultimo_avviso >= 0.5:
                            ultimo_avviso = adesso
                            avanzamento(testo_avanzamento(etichetta, fatto, totale, velocita),
                                        fatto / totale if totale else None)
            if totale and parziale.stat().st_size != totale:
                raise ErroreScaricamento(f"file incompleto ({parziale.stat().st_size} di {totale} byte)")
            riuscito = True
            break
        except _Lenta as e:
            lente += 1
            tentativo -= 1  # una riapertura per lentezza non consuma i tentativi per gli errori
            if avanzamento:
                avanzamento(f"{etichetta}: connessione lenta ({float(e.args[0]) / 1e3:.0f} kB/s), ne apro un'altra e "
                            "riprendo da dove ero arrivato…", None)
            continue
        except (OSError, urllib.error.URLError, ErroreScaricamento) as e:  # TimeoutError è un OSError
            if isinstance(e, ErroreScaricamento) and "non ammesso" in str(e):
                raise
            ultimo_errore = e
            if isinstance(e, urllib.error.HTTPError) and e.code == 416:  # Range oltre la fine: si ricomincia
                parziale.unlink(missing_ok=True)
            if tentativo == tentativi:
                break
            if avanzamento:
                avanzamento(f"{etichetta}: la connessione si è fermata, riprendo da dove ero arrivato "
                            f"(tentativo {tentativo + 1} di {tentativi})…", None)
            time.sleep(min(2 * tentativo, 6))
    if not riuscito:
        raise ErroreScaricamento(
            f"{etichetta}: scaricamento non riuscito dopo {tentativi} tentativi. La rete sembra molto lenta o "
            f"interrotta: riprova più tardi, riprenderà da dove si era fermato. ({type(ultimo_errore).__name__})")
    if attesa or dichiarata:
        trovata = impronta(parziale)
        if trovata != (attesa or dichiarata):
            parziale.unlink(missing_ok=True)
            chi = "registrata in Voice Bridge" if attesa else "dichiarata dal sito"
            raise ErroreScaricamento(f"{etichetta}: l'impronta SHA-256 non è quella {chi}: file scartato.")
    parziale.replace(destinazione)
    return destinazione


def scarica_voce_piper(voce: str, cartella: Path, avanzamento=None, **opzioni) -> Path:
    """Scarica <voce>.onnx e <voce>.onnx.json se mancano. Restituisce il percorso del .onnx."""
    m = _VOCE.match(voce.strip())
    if not m:
        raise ValueError(f"nome di voce Piper non valido: {voce}")
    codice = f"{m['famiglia']}_{m['regione']}"
    campi = {"famiglia": m["famiglia"], "codice": codice, "nome": m["nome"], "qualita": m["qualita"]}
    cartella = Path(cartella)
    onnx = cartella / f"{voce}.onnx"
    for estensione, file in ((".onnx", onnx), (".onnx.json", onnx.with_name(onnx.name + ".json"))):
        attesa = IMPRONTE_VOCI.get(file.name)
        if file.exists() and file.stat().st_size > 0:
            if attesa is None or impronta(file) == attesa:
                continue
            file.unlink()  # per esempio un file a metà lasciato da una versione precedente: si riscarica
        scarica_file(URL_VOCE_PIPER.format(estensione=estensione, **campi), file,
                     f"Voce {voce}" if estensione == ".onnx" else f"Impostazioni della voce {voce}",
                     avanzamento, attesa=attesa, **opzioni)
    return onnx


# Dimensioni indicative dei modelli Whisper (CTranslate2), per dare un avanzamento mentre li scarica
# huggingface_hub, che non lo comunica.
MB_WHISPER = {"tiny": 75, "base": 145, "small": 484, "medium": 1530, "large-v3": 3090, "large-v3-turbo": 1620,
              "distil-large-v3": 1510}


def dimensione_cartella(cartella: Path) -> int:
    try:
        return sum(p.stat().st_size for p in Path(cartella).rglob("*") if p.is_file())
    except OSError:
        return 0


def osserva_cartella(cartella: Path, etichetta: str, mb_attesi: int | None, avanzamento, fermo, ferma_dopo=90.0):
    """Finché `fermo` (threading.Event) non è impostato, riporta quanto è cresciuta la cartella.
    Se non cresce per `ferma_dopo` secondi lo dice: almeno l'utente sa che non è il programma a essere fermo."""
    inizio = ultimo_cambio = time.monotonic()
    ultimo = dimensione_cartella(cartella)
    while not fermo.wait(1.0):
        fatto = dimensione_cartella(cartella)
        adesso = time.monotonic()
        if fatto != ultimo:
            ultimo, ultimo_cambio = fatto, adesso
        velocita = fatto / max(adesso - inizio, 1e-3)
        totale = mb_attesi * 1_000_000 if mb_attesi else None
        testo = testo_avanzamento(etichetta, fatto, totale, velocita)
        if adesso - ultimo_cambio > ferma_dopo:
            testo += f" — nessun dato da {int(adesso - ultimo_cambio)} s: la rete sembra ferma, sto riprovando"
        avanzamento(testo, min(fatto / totale, 0.99) if totale else None)


# ---------------------------------------------------------------------------------------------- Whisper

_FILE_WHISPER = re.compile(r"^(config\.json|preprocessor_config\.json|model\.bin|tokenizer\.json|vocabulary\.[a-z]+)$")
_REPO = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


# Modelli Whisper predefiniti fissati nel codice, come le voci: commit e SHA-256 di OGNI file (anche config,
# tokenizer e vocabolario, per cui l'API di Hugging Face non dà l'impronta). Così una fonte compromessa non
# basta: l'impronta non viene dalla stessa fonte del file. Misurati sul PC di prova il 4/12/2026.
WHISPER_FISSATI: dict[str, tuple[str, str, tuple[tuple[str, int, str], ...]]] = {
    "small": ("Systran/faster-whisper-small", "536b0662742c02347bc0e980a01041f333bce120", (
        ("config.json", 2370, "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828"),
        ("model.bin", 483546902, "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671"),
        ("tokenizer.json", 2203239, "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab"),
        ("vocabulary.txt", 459861, "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913"),
    )),
    "large-v3-turbo": ("mobiuslabsgmbh/faster-whisper-large-v3-turbo", "0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf", (
        ("config.json", 2263, "b0253ea6c0d3bea6b1e19e91a02acfd3b53f4467362efcb5a3e6b16c9b3a9b7e"),
        ("model.bin", 1617884929, "e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da"),
        ("preprocessor_config.json", 340, "7ccc62c6f2765af1f3b46c00c9b5894426835a05021c8b9c01eecb6dfb542711"),
        ("tokenizer.json", 2710337, "297b13372ac43916285644fb9687add3cc62ee2a1adb60da3dc25cc94c1871fd"),
        ("vocabulary.json", 1068114, "c69260f2ab26d659b7c398f9a2b2b48ed0df16c3b47d7326782fd9cba71690c1"),
    )),
}


def repo_whisper(nome: str) -> str:
    try:
        from faster_whisper.utils import _MODELS
    except ImportError:  # pragma: no cover - faster_whisper c'è sempre dove gira Whisper
        _MODELS = {}
    if nome in WHISPER_FISSATI:
        return WHISPER_FISSATI[nome][0]
    repo = nome if "/" in nome else _MODELS.get(nome, f"Systran/faster-whisper-{nome}")
    if not _REPO.match(repo):
        raise ValueError(f"modello Whisper non valido: {nome}")
    return repo


def elenco_file_whisper(repo: str, timeout: float = 20.0, _apri=None) -> tuple[str, list[tuple[str, int, str | None]]]:
    """(commit, [(nome, byte, sha256 o None)]) dall'API di Hugging Face, solo i file che servono a faster-whisper.
    Per i file grandi (LFS) l'API dà lo SHA-256: lo scaricamento lo controlla."""
    import json

    url = f"https://huggingface.co/api/models/{repo}/revision/main?blobs=true"
    apri = _apri or urllib.request.build_opener(urllib.request.ProxyHandler(), _Rinvii()).open
    with apri(urllib.request.Request(url, headers={"User-Agent": "VoiceBridge"}), timeout=timeout) as r:
        dati = json.loads(r.read(4_000_000))
    commit = str(dati.get("sha", ""))
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ErroreScaricamento("risposta di Hugging Face senza versione del modello")
    file = []
    for s in dati.get("siblings", []):
        nome = str(s.get("rfilename", ""))
        if not _FILE_WHISPER.match(nome):
            continue
        lfs = s.get("lfs") or {}
        sha = lfs.get("sha256") if isinstance(lfs.get("sha256"), str) and re.fullmatch(r"[0-9a-f]{64}", lfs["sha256"]) else None
        file.append((nome, int(lfs.get("size") or s.get("size") or 0), sha))
    if not any(n == "model.bin" for n, _, _ in file):
        raise ErroreScaricamento(f"nel modello {repo} manca model.bin")
    return commit, file


def scarica_whisper(nome: str, destinazione: Path, avanzamento=None, **opzioni) -> Path:
    """Scarica il modello Whisper con lo stesso scaricatore delle voci (tempo massimo, ripresa, riapertura
    delle connessioni lente, impronta). Prima della 1.7.7 passava da huggingface_hub, che non riapre le
    connessioni lente: nella prova della 1.7.6 Whisper small è sceso a 50 kB/s per 23 minuti."""
    repo = repo_whisper(nome)
    destinazione = Path(destinazione)
    destinazione.mkdir(parents=True, exist_ok=True)
    if nome in WHISPER_FISSATI:
        _, commit, file = WHISPER_FISSATI[nome]   # tutto fissato: niente API, ogni file ha la sua impronta
    else:
        # Modelli scelti a mano (medium, large-v3…): elenco dall'API, impronta solo per i file grandi.
        if avanzamento:
            avanzamento(f"Whisper {nome}: chiedo a Hugging Face l'elenco dei file…", None)
        commit, file = elenco_file_whisper(repo)
    for nome_file, byte, sha in sorted(file, key=lambda f: f[1]):  # i piccoli prima, model.bin per ultimo
        percorso = destinazione / nome_file
        if percorso.exists() and (sha is None or impronta(percorso) == sha):
            continue
        etichetta = f"Riconoscimento vocale (Whisper {nome})" if nome_file == "model.bin" else f"Whisper {nome}: {nome_file}"
        scarica_file(f"https://huggingface.co/{repo}/resolve/{commit}/{nome_file}", percorso, etichetta,
                     avanzamento, attesa=sha, **opzioni)
    return destinazione
