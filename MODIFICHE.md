# Modifiche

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
