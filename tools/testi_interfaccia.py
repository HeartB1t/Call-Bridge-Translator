"""Strumento di sviluppo: trova i testi visibili dell'interfaccia e li porta dentro _t(...).

    python tools/testi_interfaccia.py elenca  FILE...   # cosa avvolgerebbe, con il contesto
    python tools/testi_interfaccia.py avvolgi FILE...   # riscrive i file (stringhe e f-string -> _t)
    python tools/testi_interfaccia.py chiavi            # tutte le chiavi _t("...") del codice, in JSON

Un testo è dell'interfaccia se è una frase (due parole o più) oppure se è il testo passato a un comando che lo
mostra (setText, QPushButton, ...). Restano fuori: docstring, righe del log, espressioni regolari, confronti,
chiavi di dizionario, testi già dentro _t, e i file o le funzioni che parlano con i modelli (istruzioni al
traduttore, al riassunto, filtri di Whisper)."""
from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
FUNZIONE = "_t"

# Comandi Qt (o nostri) il cui primo testo si vede sullo schermo.
MOSTRA = {
    "setText", "setToolTip", "setWindowTitle", "setPlaceholderText", "addTab", "insertTab", "setTabText",
    "addItem", "insertItem", "QLabel", "QPushButton", "QCheckBox", "QRadioButton", "QGroupBox", "QAction",
    "addAction", "setStatusTip", "setTitle", "addRow", "setSuffix", "setPrefix", "setSpecialValueText",
    "setAccessibleName", "setOkButtonText", "setCancelButtonText", "setLabelText", "setButtonText",
    "setInformativeText", "setDetailedText", "information", "warning", "critical", "question", "addMenu",
    "PulsanteTesto", "PulsanteIcona", "Casella", "Interruttore", "setWhatsThis", "setHtml", "setMarkdown",
    "setSubTitle", "addButton", "showMessage", "setFormat",
}
LOG = {"log", "logger", "logging", "_log", "registro"}
ESCLUSE_CHIAMATE = {"compile", "search", "match", "fullmatch", "sub", "subn", "findall", "finditer", "split",
                    "getLogger", "setObjectName", "setStyleSheet", "setProperty", "QColor", "QFont", "Path",
                    "environ", "getenv", "get", "startswith", "endswith", "replace", "strip", "encode", "decode",
                    "add_argument", "ArgumentParser", "add_parser", "run", "Popen", "check_output", "call",
                    "horizontalAdvance", "join", "open", "import_module", "getattr", "hasattr", "setattr",
                    "isinstance", "WinDLL", "CDLL", "LoadLibrary", "GUID", "IID", "struct", "pack", "unpack",
                    "format_exc", "strftime", "strptime", "connect", "post", "request", "urlopen", "Request",
                    "header", "add_header", "putheader", "translate", "maketrans", "count", "index", "find"}

# Testi per i modelli, non per le persone.
FILE_ESCLUSI = {"vb/glossario_termini_soc.py", "vb/mascheramento_dati_sensibili.py", "vb/riconoscimento_whisper.py",
                "vb/verifica_cifre_date.py", "vb/segmentatore_vad.py", "vb/interfaccia/__init__.py",
                # righe del log, stili, nomi tecnici, motivi interni
                "vb/diagnostica_memoria.py", "vb/tema.py", "vb/qt_senza_schermo.py", "vb/guardia_rete.py",
                "vb/ed25519_verifica.py", "vb/compat_soundcard_wasapi.py", "vb/istanza_unica.py",
                "vb/protezione_dpapi.py"}
# None = in questo file si prendono solo i testi dentro le funzioni di FUNZIONI_INCLUSE.
# traduzione_motori: istruzioni ed esempi per il modello. resoconto_call: il file .md si rilegge (intestazioni fisse).
FUNZIONI_ESCLUSE = {"vb/traduzione_motori.py": None, "vb/resoconto_call.py": None}
FUNZIONI_INCLUSE = {"vb/traduzione_motori.py": set(),
                    "vb/resoconto_call.py": {"chiudi_call", "descrizione", "completa"}}
# Dizionari i cui valori si vedono (anche se sono una parola sola).
DIZIONARI_UI = {"ETICHETTE_FASE", "ETICHETTE_LATENZA", "MOTORI_TRADUZIONE", "MOTORI_VOCE", "MODALITA_TASTO",
                "ELEMENTI_BARRA", "NOMI_PROGRAMMI", "CATEGORIE_VOCI"}
# Assegnazioni da lasciare stare (nomi per i modelli, glossario, nomi di file e marchi).
ASSEGNAZIONI_ESCLUSE = {"_NOMI", "AGGIUNTE_GLOSSARIO", "VOCI_PIPER", "WHISPER_FISSATI", "NOMI", "SERVIZI",
                        "IMPRONTE_VOCI", "ETICHETTE"}
CHIAMATE_TECNICHE = {"any", "Thread", "_nel_registro", "_annota", "with_suffix", "write_text", "setApplicationName",
                     "CryptProtectData", "which", "_trova_cavo", "AvSetMmThreadCharacteristicsW", "_in_sottofondo",
                     "MixerCuffie", "_Registratore", "new", "print", "PulsanteIcona_nome"}
SALTA_TESTO = re.compile(
    r"\$|Start-Process|foreach|QComboBox|QWidget|QToolTip|QAbstractItemView|\(VB-Audio [^)]*\)$|python -m|^\^|\$$|"
    r"^[\w.]+-(medium|high|low|x_low)$|^(VB-Cable|Hi-Fi Cable|Microsoft Teams|Call Bridge Translator|Segoe UI|Sans Serif|"
    r"Pro Audio|nvidia-smi|Zoom|Webex|WhatsApp|Discord|Slack|Skype|Ctrl\+\w+|it|en|ingranaggio|chiusura|microfono)$|^HeartB1t/|^claude-|requirements|"
    r"data discontinuity|%s|%d|^/|^[a-z]+(-[a-z]+)+$|^\s*\"|^\.")

PAROLA = re.compile(r"[^\W\d_]{2,}", re.UNICODE)
FRASE = re.compile(r"[^\W\d_]{2,}[^\w\n]{1,3}[^\W\d_]{2,}", re.UNICODE)
TECNICO = re.compile(r"^(https?:|[\w.\-]+\.(py|exe|json|txt|log|md|ps1|dll|onnx|bin|csv|wav|ico|png)$|[%{<]|--?\w|"
                     r"[A-Z_]{3,}$|\w+(\.\w+)+$|[\w\\/]*[\\/][\w\\/.]*$|#[0-9a-fA-F]{3,8}$)")


def _docstring_ids(albero):
    ids = set()
    for nodo in ast.walk(albero):
        if isinstance(nodo, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and nodo.body:
            primo = nodo.body[0]
            if isinstance(primo, ast.Expr) and isinstance(primo.value, (ast.Constant, ast.JoinedStr)):
                ids.add(id(primo.value))
    return ids


def _nome_chiamata(nodo):
    f = nodo.func
    if isinstance(f, ast.Name):
        return f.id, None
    if isinstance(f, ast.Attribute):
        base = f.value
        nome_base = base.id if isinstance(base, ast.Name) else (base.attr if isinstance(base, ast.Attribute) else None)
        return f.attr, nome_base
    return None, None


def _testo(nodo):
    """Il testo «visibile» di una costante o f-string (le parti fisse), per giudicarlo."""
    if isinstance(nodo, ast.Constant):
        return nodo.value
    return "".join(v.value if isinstance(v, ast.Constant) else " X " for v in nodo.values)


def _genitori(albero):
    padri = {}
    for p in ast.walk(albero):
        for f in ast.iter_child_nodes(p):
            padri[id(f)] = p
    return padri


def candidati(percorso: Path):
    rel = percorso.resolve().relative_to(RADICE).as_posix()
    if rel in FILE_ESCLUSI:
        return []
    sorgente = percorso.read_text(encoding="utf-8")
    albero = ast.parse(sorgente)
    docs = _docstring_ids(albero)
    padri = _genitori(albero)
    escluse_fun = FUNZIONI_ESCLUSE.get(rel, set())
    incluse_fun = FUNZIONI_INCLUSE.get(rel, set())
    risultati = []
    interni = set()   # costanti dentro una f-string: si giudica la f-string intera
    for nodo in ast.walk(albero):
        if isinstance(nodo, ast.JoinedStr):
            for v in ast.walk(nodo):
                if v is not nodo:
                    interni.add(id(v))
    for nodo in ast.walk(albero):
        if not isinstance(nodo, (ast.Constant, ast.JoinedStr)) or id(nodo) in docs or id(nodo) in interni:
            continue
        if isinstance(nodo, ast.Constant) and not isinstance(nodo.value, str):
            continue
        testo = _testo(nodo)
        if not PAROLA.search(testo) or TECNICO.search(testo.strip()) or SALTA_TESTO.search(testo.strip()):
            continue
        # risali per capire dove sta
        catena = []
        p = padri.get(id(nodo))
        figlio = nodo
        motivo_escl = None
        mostra = False
        funzione = None
        dentro_inclusa = False
        while p is not None:
            if isinstance(p, ast.Call):
                nome, base = _nome_chiamata(p)
                if nome == FUNZIONE:
                    motivo_escl = "già _t"
                elif base in LOG or nome in {"debug", "info", "warning", "error", "exception", "critical"} and base in LOG:
                    motivo_escl = "log"
                elif nome in ESCLUSE_CHIAMATE and not catena:
                    motivo_escl = f"chiamata {nome}"
                elif nome in CHIAMATE_TECNICHE:
                    motivo_escl = f"chiamata {nome}"
                elif nome == "print":
                    motivo_escl = None
                elif nome in MOSTRA and figlio in p.args[:1] + [k.value for k in p.keywords if k.arg in ("text", "testo")]:
                    mostra = True
                catena.append(nome)
            elif isinstance(p, ast.Compare):
                motivo_escl = motivo_escl or "confronto"
            elif isinstance(p, ast.Dict) and figlio in p.keys:
                motivo_escl = motivo_escl or "chiave"
            elif isinstance(p, ast.Dict) and figlio in p.values:
                padre = padri.get(id(p))
                destinazioni = getattr(padre, "targets", None) or [getattr(padre, "target", None)]
                for b in destinazioni:
                    if isinstance(b, ast.Name) and b.id in DIZIONARI_UI:
                        mostra = True
            elif isinstance(p, ast.Subscript) and figlio is p.slice:
                motivo_escl = motivo_escl or "indice"
            elif isinstance(p, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                funzione = funzione or p.name
                if p.name in ("name", "__repr__", "__str__"):
                    motivo_escl = motivo_escl or "nome tecnico"
                if escluse_fun is None and p.name in incluse_fun:
                    dentro_inclusa = True
            elif isinstance(p, (ast.Assign, ast.AnnAssign)):
                for b in getattr(p, "targets", None) or [p.target]:
                    if isinstance(b, ast.Name) and b.id in ASSEGNAZIONI_ESCLUSE:
                        motivo_escl = motivo_escl or "assegnazione esclusa"
            elif isinstance(p, ast.keyword) and p.arg in ("help", "encoding", "errors", "objectName", "description"):
                motivo_escl = motivo_escl or f"argomento {p.arg}"
            figlio = p
            p = padri.get(id(p))
        if escluse_fun is None and not dentro_inclusa:
            motivo_escl = motivo_escl or "istruzioni ai modelli"
        if motivo_escl:
            continue
        if not (mostra or FRASE.search(testo)):
            continue
        risultati.append((nodo, testo, catena[:3], funzione))
    return risultati


def _nome_segnaposto(espr, usati):
    if isinstance(espr, ast.Name):
        base = espr.id
    elif isinstance(espr, ast.Attribute):
        base = espr.attr
    elif isinstance(espr, ast.Call) and isinstance(espr.func, ast.Name) and espr.func.id == "len":
        base = "n"
    elif isinstance(espr, ast.Call) and isinstance(espr.func, (ast.Name, ast.Attribute)):
        base = espr.func.id if isinstance(espr.func, ast.Name) else espr.func.attr
    else:
        base = "valore"
    base = base.lstrip("_") or "valore"
    if not base.isidentifier() or base in ("self",):
        base = "valore"
    nome, i = base, 2
    while nome in usati:
        nome, i = f"{base}{i}", i + 1
    usati.add(nome)
    return nome


def _sostituto(nodo, sorgente):
    segmento = ast.get_source_segment(sorgente, nodo)
    if isinstance(nodo, ast.Constant):
        return f"{FUNZIONE}({segmento})"
    modello, argomenti, usati = [], [], set()
    for v in nodo.values:
        if isinstance(v, ast.Constant):
            modello.append(v.value.replace("{", "{{").replace("}", "}}"))
            continue
        espr = ast.get_source_segment(sorgente, v.value)
        if v.format_spec is not None and any(not isinstance(x, ast.Constant) for x in v.format_spec.values):
            return None   # formato annidato: si lascia stare
        nome = _nome_segnaposto(v.value, usati)
        conv = {-1: "", 115: "!s", 114: "!r", 97: "!a"}[v.conversion]
        spec = (":" + "".join(x.value for x in v.format_spec.values)) if v.format_spec is not None else ""
        modello.append("{" + nome + conv + spec + "}")
        if "\n" in espr:
            espr = " ".join(espr.split())
        argomenti.append(f"{nome}={espr}")
    testo = "".join(modello)
    return f"{FUNZIONE}({testo!r}, " + ", ".join(argomenti) + ")" if argomenti else f"{FUNZIONE}({testo!r})"


def _riga_import(rel):
    return "from .interfaccia import t as _t\n" if rel.startswith("vb/") else "from vb.interfaccia import t as _t\n"


def avvolgi(percorso: Path) -> int:
    rel = percorso.resolve().relative_to(RADICE).as_posix()
    sorgente = percorso.read_text(encoding="utf-8")
    trovati = candidati(percorso)
    if not trovati:
        return 0
    righe = sorgente.splitlines(keepends=True)
    inizi = [0]
    for r in righe:
        inizi.append(inizi[-1] + len(r))

    def pos(riga, col):   # col di ast è in byte utf-8
        testo_riga = righe[riga - 1]
        return inizi[riga - 1] + len(testo_riga.encode("utf-8")[:col].decode("utf-8"))

    modifiche = []
    for nodo, *_ in trovati:
        nuovo = _sostituto(nodo, sorgente)
        if nuovo is None:
            continue
        modifiche.append((pos(nodo.lineno, nodo.col_offset), pos(nodo.end_lineno, nodo.end_col_offset), nuovo))
    modifiche.sort(reverse=True)
    for a, b, nuovo in modifiche:
        sorgente = sorgente[:a] + nuovo + sorgente[b:]
    if "from .interfaccia import t as _t" not in sorgente and "from vb.interfaccia import t as _t" not in sorgente:
        albero = ast.parse(sorgente)
        ultimo = 0
        for n in albero.body:
            if isinstance(n, (ast.Import, ast.ImportFrom)):
                ultimo = n.end_lineno
            elif ultimo:
                break
        righe = sorgente.splitlines(keepends=True)
        righe.insert(ultimo, _riga_import(rel))
        sorgente = "".join(righe)
    ast.parse(sorgente)
    percorso.write_text(sorgente, encoding="utf-8")
    return len(modifiche)


def chiavi(file=None) -> dict[str, list[str]]:
    """{testo italiano: [file:riga, ...]} di ogni _t("...") con testo fisso."""
    file = file or sorted([*RADICE.glob("vb/*.py"), RADICE / "voice_bridge.py", RADICE / "configura_voicebridge.py"])
    trovate: dict[str, list[str]] = {}
    for f in file:
        albero = ast.parse(Path(f).read_text(encoding="utf-8"))
        for n in ast.walk(albero):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == FUNZIONE and n.args \
                    and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str):
                trovate.setdefault(n.args[0].value, []).append(f"{Path(f).resolve().relative_to(RADICE).as_posix()}:{n.lineno}")
    # chiavi scelte a runtime: i nomi delle lingue (vb/lingue.py, nome())
    sys.path.insert(0, str(RADICE))
    from vb.lingue import _NOMI
    for italiano, _inglese in _NOMI.values():
        trovate.setdefault(italiano, []).append("vb/lingue.py:nome della lingua")
    return trovate


def main(argv):
    comando, *file = argv
    if comando == "elenca":
        for f in file:
            for nodo, testo, catena, funzione in candidati(Path(f)):
                print(f"{f}:{nodo.lineno} [{funzione}] {'/'.join(c or '?' for c in catena)} :: {testo[:110]!r}")
    elif comando == "avvolgi":
        for f in file:
            print(f, avvolgi(Path(f)))
    elif comando == "chiavi":
        print(json.dumps(chiavi(), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
