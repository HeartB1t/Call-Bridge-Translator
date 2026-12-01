# Modifiche

## 1.4 — 1 dicembre 2026 (dalla misura sulla voce vera di Utente)

Latenza p90 sulla voce vera: 390 ms.

- **Tasto premuto senza parlare = "Thank you all." nella call** (`vb/pipeline_traduzione_live.py`,
  `vb/riconoscimento_whisper.py`). Su audio quasi muto (rms ~0,001) large-v3-turbo restituiva sempre "Grazie a tutti."
  o "Grazie.". Due difese:
  - **soglia di energia** nel push-to-talk. Si misura l'rms su trame da 20 ms e si prende la mediana su 200 ms nel
    tratto più forte. Un clic del tasto non la supera, una parola breve sì. Sotto 0,005 Whisper non parte e la barra
    dice "Non ho sentito la tua voce";
  - **frasi fantasma "dubbie"** ("grazie", "grazie a tutti/mille", "thank you all", "ciao a tutti", "ok"). Si scartano
    solo se il VAD Silero non trova almeno 0,25 s di voce nell'audio: un "grazie" detto davvero passa. Il VAD è stato
    provato su voce sintetica (espeak) come controllo positivo e su silenzio come negativo.
- **Cifre sentite male da Whisper** ("2.000" → "200"). L'errore è già nell'originale, quindi il controllo sulla
  traduzione non lo può vedere. Nuova opzione **"Fammi confermare le cifre capite prima di dirle"** (⚙ › Privacy, attiva
  di default). Ogni frase detta che contiene numeri, date o orari resta sulla barra con la traduzione intera e con
  «quello che ha capito Whisper», e parte solo con Invia. Se anche la traduzione ha un problema, compare ATTENZIONE.
  Le frasi senza cifre partono come prima. Costo: un clic sulle frasi con cifre.
  - Scartata l'altra strada, cioè suggerire a Whisper il formato con il separatore delle migliaia. "Duemila" e
    "duecento" sono suoni diversi: è più probabile un errore acustico (microfono saturo) che di formato. È un'ipotesi
    da verificare.
- **Glossario**: "l'ascita" → "l'hash", "quelli P" → "quell'IP", "indirizzo i p" → "indirizzo IP". Nel glossario già
  installato in `%APPDATA%` le nuove voci vengono aggiunte in coda una volta sola, senza toccare le tue.
- **Microfono saturo**: se oltre lo 0,2% dei campioni è a fondo scala, la barra avvisa (al massimo ogni 2 minuti).
- **Collaudo**: `cifre` e `misura` provano la catena automatica (conferma manuale spenta), quindi i numeri restano
  confrontabili con quelli precedenti.
- Test: 276 (16 nuovi).

## 1.3.1 — 1 dicembre 2026 (verifiche della 1.3 sulla RTX 3090)

Sul PC con GPU: ritorno alla CPU verificato, primo token della prima frase in 191 ms con il precarico.

- **Test del PATH delle DLL che falliva su Windows** (`vb/riconoscimento_whisper.py`). Il difetto era nel codice, non nel
  test: `os.path.normcase` su Windows mette tutto in minuscolo, e la 1.3 metteva nel PATH i percorsi così trasformati.
  Per Windows funzionava lo stesso, ma era sbagliato. Ora `normcase` serve solo per confrontare e il PATH riceve i
  percorsi come sono. Il test simula `normcase` di Windows.
- **Cuffie con mix format WASAPI "semplice"** (nuovo `vb/compat_soundcard_wasapi.py`, correzione scritta sul PC di
  collaudo). Il Jabra Link 370 dichiara un WAVEFORMATEX float (tag 0x0003, cbSize 0) e soundcard 0.4.6 si ferma su un
  `assert` che vuole 0xFFFE. La struct cffi di soundcard non è packed: 44 byte invece di 40. Per questo soundcard
  confronta valori del GUID "trovati empiricamente". Per questi dispositivi costruiamo in un buffer nostro i 40 byte
  esatti di un WAVEFORMATEXTENSIBLE float32 e lasciamo a Windows la conversione (AUTOCONVERTPCM). Per tutti gli altri
  il codice di soundcard resta invariato. È applicata in `cattura_audio_windows._sc()` e nei due punti del collaudo
  che usano soundcard. Nessuna dipendenza nuova.
- **`collaudo misura` precarica Ollama** come l'app, mentre carica Whisper, e stampa il tempo del precarico.
- Test: 260 (4 nuovi: layout del formato, maschera dei canali, strada originale e strada Jabra dentro un soundcard finto).

## 1.3 — 1 dicembre 2026 (dal collaudo su Windows nativo, RTX 3090)

Risultati della 1.2 sul PC con GPU: 250 test ok (2 saltati), `controlla --whisper` 14/14, cifre 37/37 con 0/30 falsi
allarmi, latenza (voce Piper, 3 ripetizioni) mediana 359 ms e p90 422 ms.

- **Whisper su GPU che falliva alla prima frase** (`vb/riconoscimento_whisper.py`). ctranslate2 carica
  `cublas64_12.dll` solo alla prima trascrizione, cercandola nel PATH (`os.add_dll_directory` non basta). Il modello
  risultava "caricato su cuda", poi la prima frase falliva e il controllo dava un OK falso. Ora:
  - le cartelle `site-packages\nvidia\*\bin` (venv, Python di sistema e installazioni `--user`) vanno in testa al PATH del solo processo;
  - `carica()` fa una trascrizione di prova di 0,5 s sulla GPU e, se fallisce, passa a Whisper `small` su CPU con un avviso.
    Così `controlla` dice il vero.
- **`requirements-cuda.lock`** (nuovo): cuBLAS 12.9.2.10, NVRTC 12.9.86, cuDNN 9.28.1.4 con hash SHA-256, verificati
  contro le ruote `win_amd64` su PyPI. README, passo 5, aggiornato.
- **Falso allarme sulle cifre** (`vb/verifica_cifre_date.py`): "alle 9 e 30" ora vale 9:30 (prima solo "9 e mezza").
  Vale solo dopo una parola d'ora (alle, le, ore, dalle, entro le, verso le, fino alle): "tra 9 e 30 giorni" resta due numeri.
  Nuovo caso nel kit: 38 errori iniettati e 31 controlli corretti.
- **Prima frase a freddo da 19 s** (`vb/traduzione_motori.py`, `voice_bridge.py`): all'avvio VoiceBridge chiede a
  Ollama di caricare il modello (`/api/generate` senza prompt) mentre carica Whisper, e `keep_alive` passa da 30 minuti
  a 2 ore. Se Ollama è spento c'è solo un avviso nel log.
- **README, nota MSIX**: l'app Claude desktop è un pacchetto MSIX, e i processi che lancia vedono un `AppData` virtualizzato
  (`%LOCALAPPDATA%\Packages\Claude_…\LocalCache`). Voci Piper e modelli scaricati da lì non si vedono da un terminale normale.
- Test: 256 (6 nuovi: GPU che fallisce alla prima trascrizione, PATH delle DLL, precarico Ollama acceso e spento, orari "9 e 30").

## 1.2 — 1 dicembre 2026 (dal primo collaudo su Windows 10, VM VirtualBox)

Il collaudo di Utente: 217 test, 4 falliti, 1 errore. Riprodotti tutti su Linux togliendo i caratteri a Qt
e simulando l'ambiente di Windows.

**Difetti veri, corretti**
- **Guardia di rete, ripristino dei proxy su Windows** (`vb/guardia_rete.py`). Su Windows `os.environ` non distingue
  maiuscole e minuscole: `https_proxy` e `HTTPS_PROXY` sono la stessa variabile, e `disinstalla()` la cancellava invece
  di rimetterla. Nell'app non cambiava nulla (la guardia non si disinstalla mai), ma il ripristino era sbagliato.
  Ora si salvano le chiavi come le dà `os.environ` e si rimettono tutte insieme.
- **Impostazioni su schermi piccoli** (`vb/finestra_impostazioni.py`). La finestra è alta circa 600 px e non si poteva
  accorciare: su un portatile 1366x768 o in una VM, con la barra in basso, non c'era posto né sopra né sotto, e la
  finestra restava dove la metteva Windows, sotto la barra che sta sempre in primo piano (Salva/Annulla coperti).
  Ora ogni scheda sta in un'area che scorre solo se serve: la finestra si accorcia dalla parte con più spazio e non copre
  la barra. Su uno schermo grande l'aspetto è identico alla 1.1 (nessuna scheda scorre).
- **Altezza iniziale delle impostazioni**: Qt apre un dialogo al massimo a 2/3 dello schermo; ora prende l'altezza che
  serve davvero, se lo schermo la permette.

**Artefatti dell'ambiente di test, resi robusti**
- Qt "offscreen" su Windows non usa i caratteri di Windows ("QFontDatabase: Cannot find font directory ...PySide6/lib/fonts"):
  senza caratteri le misure del testo sono finte. Causa di "99 != 136" e delle schermate della demo senza finestra scura.
  Nuovo `vb/qt_senza_schermo.py` indica `C:\Windows\Fonts` a test e demo; se comunque non trova caratteri, i 3 test che
  misurano il testo vengono saltati con un motivo chiaro invece di fallire.

**Dal collaudo dal vivo sulla VM (CPU, microfono vero)**
- **Modello Ollama a tendina** (`vb/finestra_impostazioni.py`, `vb/traduzione_motori.py`): la finestra chiede a Ollama
  i modelli installati (`/api/tags`, solo su questo PC o in rete locale, senza bloccare la finestra) e li mostra in un
  menu; pulsante Aggiorna; messaggio chiaro se Ollama è spento, se non ha modelli o se il modello salvato non è
  installato. Il nome si può sempre scrivere a mano. Rivista da Fable: dimensione di ogni modello nell'elenco
  (es. "5,2 GB"), suggerimenti mentre scrivi senza riscrivere il nome, Invio che conferma il nome invece di salvare e
  chiudere, "qwen3" e "qwen3:latest" riconosciuti come lo stesso modello, elenco svuotato se cambi indirizzo e il
  nuovo non risponde, messaggi distinti (Ollama spento / non è Ollama / indirizzo bloccato dalla guardia), risposta
  limitata a 4 MB, niente proxy e niente rinvii.
- **Frasi inventate da Whisper**: aggiunte "Tutti i diritti riservati", "All rights reserved", copyright, [musica],
  (applausi). Filtro generale: l'audio della chiamata passa prima dal VAD neurale Silero incluso in faster-whisper
  (toglie rumore, clic, silenzio); si scartano anche i segmenti ripetitivi (compressione > 2,4) e quelli a
  fiducia bassissima (avg_logprob < -1,5). Il push-to-talk non usa il VAD: lì parli di sicuro.
- **"data discontinuity in recording"** (`vb/cattura_audio_windows.py`): il buffer WASAPI era di 50 ms, uguale al
  blocco letto, quindi zero margine. Ora 0,5 s (nessuna latenza in più: si legge sempre ogni 50 ms); un thread legge
  soltanto e un altro elabora; i buchi vengono contati e riassunti nel log ogni 30 s invece di riempire la console.
- **qwen3 "thinking"**: era già spento (`"think": false`); in più `/no_think` nelle istruzioni per le versioni vecchie
  di Ollama che ignorano quel parametro.

**Test**: 250 (33 nuovi: guardia con ambiente "come Windows", finestra su schermo piccolo e grande, tendina dei
modelli, frasi fantasma, VAD, cattura audio con sorgente finta). Linux: 249 ok, 1 saltato. Atteso su Windows: 248 ok, 2 saltati (campione Cicada, test DPAPI solo-Linux).

## 1.1 — 1 dicembre 2026

- Cifra o data **omessa** nella traduzione: la frase viene trattenuta invece di essere detta (prima solo un avviso dopo).
- Ordinali inglesi ("March 4th", "December second"), "il primo dicembre", 13-19 a parole, "9 e mezza", "le 3 del pomeriggio".
- "un/una/uno" e "one" non contano più come il numero 1.
- Guardia di rete: proxy del processo spenti (`NO_PROXY=*`) e `CONNECT`/`GET http://` verso host non permessi fermati,
  anche via un proxy su 127.0.0.1.
