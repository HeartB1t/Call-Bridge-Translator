# Collaudo di Call Bridge Translator su Windows

Kit preparato il 1 dicembre 2026, partendo da `voicebridge-v1.zip`.
Il kit gira sul PC Windows: serve audio vero, GPU, VB-Cable e Ollama.

## Versione da collaudare: voicebridge-v1.5

La 1.1 corregge i punti deboli trovati sulla v1; la 1.2 corregge quanto emerso dal primo collaudo su Windows (VM); la 1.3 quanto emerso sul PC con GPU; la 1.4 viene dalla misura sulla voce vera; la 1.5 aggiunge la modalità interprete, spenta di default; la 1.6 migliora le traduzioni e mostra le voci ElevenLabs a tendina (vedi `CHANGELOG.md` nella cartella di voicebridge). Usa `voicebridge-v1.6.zip`: il kit è già dentro, nella cartella `collaudo`.

**Già misurato sulla v1.2, Windows nativo con RTX 3090:** 250 test ok (2 saltati), `controlla --whisper` 14/14, cifre 37/37 con 0/30 falsi allarmi, latenza con voce Piper (3 ripetizioni) mediana 359 ms, p90 422 ms. Obiettivo di latenza < 2,5 s superato con ampio margine.

## Cosa ho già verificato (da Linux)

| Cosa | v1 | v1.1 |
|---|---|---|
| Suite di test | 203 eseguiti: 202 ok, 1 saltato | **217 eseguiti: 216 ok, 1 saltato** (14 test nuovi; il saltato vuole un WAV di Cicada) |
| Errori su cifre iniettati (`cifre`) | 24/37 trattenuti (65%), 3/30 falsi allarmi | **37/37 trattenuti (100%), 0/30 falsi allarmi** (v1.3: 38/38, 0/31 con il caso "alle 9 e 30") |
| Proxy su 127.0.0.1 | guardia aggirata (riprodotto) | **fermato** (riprodotto con un proxy vero) |
| Impianto dello script `misura` | | Provato con motori finti; i numeri veri li dà solo il tuo PC |

Nei test audio, GPU, Whisper, Ollama e le API di Windows sono finti. Il 100% sulle cifre vale per il controllo
sulla traduzione: se è **Whisper** a sentire male un numero (4417 invece di 4471), l'originale stesso è sbagliato e
nessun confronto lo può vedere. Per questo nel passo 6 guarda la colonna `trascrizione` delle frasi con cifre.

## Mappa dell'architettura

```
 Zoom/Teams ──audio cuffie──▶ [1 CATTURA] loopback WASAPI ─▶ VAD (frasi) ─▶ [2 STT] Whisper ─▶ [3 TRADUZIONE] ─▶ sottotitolo sulla barra
                                                                                     ▲
 Tu ──microfono──▶ [1 CATTURA] push-to-talk (RegisterHotKey) ─▶ [2 STT] Whisper ─▶ [maschera] ─▶ [3 TRADUZIONE streaming]
                                                                      ─▶ [ripristina] ─▶ verifica cifre ─▶ Piper ─▶ [4 USCITA] CABLE Input ─▶ Zoom/Teams
```

| Blocco | File | Note |
|---|---|---|
| 1 Cattura audio | `vb/cattura_audio_windows.py` (soundcard/WASAPI, 48 kHz → 16 kHz), `vb/segmentatore_vad.py` | Loopback delle cuffie per "loro", microfono sempre aperto per il pre-roll di 0,3 s |
| 2 STT | `vb/riconoscimento_whisper.py` | faster-whisper `large-v3-turbo` float16 su GPU, `small` int8 su CPU; glossario come prompt/hotwords; filtro frasi fantasma |
| 3 Traduzione | `vb/traduzione_motori.py` | Ollama `qwen3:8b` (locale, default) o un servizio in cloud con la chiave dell'utente (Claude, OpenAI, DeepL, Google); streaming diviso in frasi, così la voce parte alla prima frase |
| 4 Microfono virtuale | `AudioWindows.riproduci` in `vb/cattura_audio_windows.py`, voce in `vb/sintesi_vocale_motori.py` | Piper → ricampionato a 48 kHz → `CABLE Input`; in Zoom il microfono è `CABLE Output` |
| Orchestrazione | `vb/pipeline_traduzione_live.py` | Due corsie, 4 thread (loro, mio, sintesi, riproduzione); la latenza "primo_audio" nasce qui |

| Rinforzo | Dove vive | Verificabile solo su Windows? |
|---|---|---|
| Guardia di rete | `vb/guardia_rete.py` (sostituisce `socket.getaddrinfo` / `connect`), installata in `voice_bridge.py:main` | No, testata anche qui |
| Firewall esterno | `regole_firewall_voicebridge.ps1` | Sì |
| Segreti | `vb/chiavi_api_sicure.py` (keyring → Credential Manager), `vb/protezione_dpapi.py` (CryptProtectData) | Sì |
| Integrità modelli | `vb/integrita_modelli.py` (manifest SHA-256 al primo download, rifiuto pickle), usata da `fabbrica_motori.py` | No |
| Catena di fornitura | `requirements.lock` (748 hash, risolto per win-amd64, Python 3.12) | Sì, l'installazione con `--require-hashes` |
| Tasto senza hook | `vb/tasto_windows_registerhotkey.py` (RegisterHotKey + GetAsyncKeyState sul solo tasto scelto) | Sì |
| Barra fuori dalle condivisioni | `vb/barra_sottotitoli.py` riga ~1030 (`SetWindowDisplayAffinity`, `WDA_EXCLUDEFROMCAPTURE`) | Sì |
| Mascheramento prima del cloud | `vb/mascheramento_dati_sensibili.py`, applicato in `pipeline_traduzione_live.py:_proteggi` | No |
| Trattenuta cifre/date | `vb/verifica_cifre_date.py`, applicata in `pipeline_traduzione_live.py:_lavora_mio` | No |

## Punti deboli della v1, corretti nella v1.1

1. **Cifra omessa detta lo stesso** (`vb/pipeline_traduzione_live.py`). Ora, se l'originale ha cifre o date, le frasi
   tradotte restano in sospeso finché non le contengono tutte; di solito la cifra è nella prima frase e la voce parte
   subito come prima. Se alla fine ne manca una, la frase è trattenuta (giallo, Invia/Scarta) con "manca nella traduzione: …".
   Costo: quando la cifra è nell'ultima frase, la voce aspetta la traduzione intera. Il passo 6 lo misura.
2. **Ordinali** (`vb/verifica_cifre_date.py`): "March 4th", "December second", "the first of March", "il 1° / primo dicembre".
   In più: 13-19 a parole, "9 e mezza", "le 3 del pomeriggio".
3. **"un/una/uno" e "one"** non contano più come 1, a meno che dall'altra parte ci sia un 1 vero.
4. **Proxy locale** (`vb/guardia_rete.py`): la guardia spegne i proxy del processo (variabili e proxy di sistema, con
   `NO_PROXY=*`) e legge la prima riga di ogni richiesta in chiaro: un `CONNECT host` o `GET http://host/` verso un
   host non permesso viene fermato. Limite rimasto: un proxy **SOCKS** locale non viene letto.
5. Ipotesi, non toccata: i flag di stato della pipeline (`_lavoro_mio`, `_sintetizzo`) non usano lock. Al massimo
   l'icona di stato sbagliata per un attimo.

## Passi del collaudo (sul tuo PC)

**Prima:** in `voicebridge-v1.6.zip` il kit è già al suo posto. (Se usi `voicebridge-collaudo.zip` da solo, estrailo dentro la cartella di voicebridge.) La struttura è:
`voicebridge\voice_bridge.py`, `voicebridge\diagnostics\collaudo_voicebridge.py`.
Tutti i comandi si lanciano da `voicebridge\` con il venv attivo (`.venv\Scripts\activate`).

1. **Installa la v1.6** seguendo il suo README (Python 3.12, VB-Cable, Ollama + `ollama pull qwen3:8b`, `pip install --require-hashes -r installer/requirements.lock`, con GPU anche `pip install --require-hashes -r installer/requirements-cuda.lock`, `python installer/scarica_voci_piper.py` da un PowerShell normale, non da dentro un'app MSIX: vedi la nota MSIX nel README). Annota se `--require-hashes` fallisce: vorrebbe dire che il lock non torna per la tua macchina.
2. **Test unitari sul tuo PC:** `python -m unittest discover -s tests`. Atteso su Windows: 439 eseguiti, 2 saltati (campione Cicada e un test DPAPI che vale solo fuori da Windows). Se vedi 3 test in più saltati con "Qt non trova caratteri", i caratteri di `C:\Windows\Fonts` non sono stati trovati: mandami l'output.
3. **Controllo ambiente:** `python diagnostics\collaudo_voicebridge.py controlla --whisper`.
   Devono essere tutti `[OK]`. In particolare: GPU CUDA vista, Whisper su `cuda`, Ollama con il modello, VB-Cable, proxy spenti e guardia che blocca `example.com`. La prima volta Whisper scarica circa 1,5 GB.
   La riga `[--] Modalità interprete` è solo un'informazione finché la modalità è spenta (dice se il secondo cavo c'è) e non entra nel conteggio. A modalità accesa diventano 4 controlli in più.
4. **Cifre:** `python diagnostics\collaudo_voicebridge.py cifre`. Atteso dalla v1.3: 38/38 e 0 falsi allarmi su 31.
5. **Registra le 20 frasi:** `python diagnostics\collaudo_voicebridge.py registra`. Leggi ogni frase come in una call vera, con le cuffie e il microfono che userai. Le registrazioni restano in `diagnostics\registrazioni\`.
6. **Chiudi Zoom/Teams e altre app pesanti sulla GPU**, poi misura: `python diagnostics\collaudo_voicebridge.py misura --ripeti 3`.
   Lo script fa 2 frasi di riscaldamento (escluse), poi 60 misure. Esempio di uscita: `[01]  1430 ms  WER 0%  «Isolate SRV-WEB02 by 3 PM.»`.
   Senza registrazioni puoi usare `--sorgente piper` (voce sintetica italiana), ma il risultato è ottimista sul riconoscimento.
   Per confrontare un altro modello di traduzione sulle stesse frasi: `misura --modello-traduzione qwen3.5:9b` (il modello di serie non cambia; il nome del modello finisce nel nome del CSV). `--senza-sistema` manda le istruzioni dentro il messaggio, per i modelli che non le vogliono separate.
7. **Giudica le traduzioni:** apri il `risultati_....csv` con Excel e scrivi `OK` o `KO` nella colonna `giudizio` (OK = la diresti così in una call; i termini tecnici devono restare in inglese). La colonna `controllo_auto` ti indica le frasi da guardare meglio. Salva come CSV, poi:
   `python diagnostics\collaudo_voicebridge.py valuta diagnostics\risultati_....csv`
8. **Prova dal vivo (qualitativa):** apri una riunione Zoom di prova con un secondo account sul telefono, microfono = `CABLE Output`. Avvia `python voice_bridge.py`, parla 5 frasi col tasto e confronta il badge di latenza sulla barra con quello misurato al passo 6. Poi condividi lo schermo e verifica dal telefono che **la barra non si vede**.
9. **Privacy di rete durante la call** (PowerShell, mentre Call Bridge Translator è acceso in Solo locale):
   ```powershell
   $p = (Get-Process python | Sort-Object StartTime -Descending | Select-Object -First 1).Id
   Get-NetTCPConnection -OwningProcess $p | Where-Object { $_.RemoteAddress -notin '127.0.0.1','::1','0.0.0.0','::' }
   ```
   Atteso: nessuna riga. Ripeti dopo 5 minuti di call.
10. **Firewall:** `.\regole_firewall_voicebridge.ps1 -Modalita Locale` (PowerShell amministratore), riavvia Call Bridge Translator, ripeti il passo 3: Ollama deve restare raggiungibile.
11. **Mandami** l'uscita dei passi 2, 3, 4, 6 e il CSV giudicato.
12. **Modalità interprete (nuova nella 1.5, da fare per ultima).** Da qui non ho potuto provarla con l'audio vero: il mixer, la voce e i controlli sono provati con dispositivi finti.
    1. Installa VB-Audio Hi-Fi Cable (gratuito; vanno bene anche VB-Cable A+B o Voicemeeter), riavvia, e segui "Modalità interprete" nel README (⚙ › Interprete; in Zoom altoparlante = `Hi-Fi Cable Input`, microfono = `CABLE Output`). Lancia da un PowerShell normale, **non da dentro un'app MSIX**.
    2. `python diagnostics\collaudo_voicebridge.py controlla`: le 4 righe "Modalità interprete" devono essere `[OK]`. Mandami l'elenco "microfoni" e "uscite audio" che stampa in fondo: mi servono i nomi veri dei cavi.
    3. Riunione di prova col telefono come secondo partecipante. Dal telefono di' 5 frasi in inglese (o fai leggere un testo). Annota:
       - senti la voce italiana in cuffia? Dopo quanto dalla fine della frase (a orecchio: meno di 1 s, 1-2 s, di più)?
       - l'originale sotto si sente, è pulito (niente clic, buchi, voce metallica) e scende quando parla l'italiano?
       - dal telefono **non** si sente né la voce italiana né un'eco di sé stessi;
       - i sottotitoli compaiono come prima.
    4. Parla tu col tasto mentre dal telefono continuano a parlare: la tua frase inglese deve arrivare al telefono e la voce italiana in cuffia non deve fermarsi.
    5. Lascia la call aperta 15 minuti con qualcuno che parla (anche un video dal telefono) e poi guarda `%APPDATA%\CallBridgeTranslator\callbridgetranslator.log`: cerca "buchi" e "interrotta". L'originale dopo 15 minuti deve suonare come all'inizio (è la prova della deriva tra cavo e cuffie).
    6. Prova i tre errori del README (cattura = `CABLE Output`; cuffie = `CABLE Input`; cuffie = `Hi-Fi Cable Input`): la scheda deve avvisare in giallo e, salvando, la barra deve mostrare il messaggio invece di partire.
    7. Togli la spunta, rimetti le cuffie come altoparlante in Zoom: tutto deve tornare come al passo 8.
13. **Traduzioni (nuovo nella 1.5.1).** Con Ollama acceso:
    ```
    python diagnostics\collaudo_voicebridge.py traduzioni
    python diagnostics\collaudo_voicebridge.py traduzioni --senza-esempi
    ```
    Il primo usa il prompt nuovo, il secondo lo stesso senza esempi: la differenza tra i due "OK" dice quanto aiutano.
    Ogni riga è `ok`, `KO` (errore noto, come "Fatelo controllare" o "10 hosti") oppure `??` (diversa dalle attese ma
    senza errori noti: guardala, spesso va bene). In fondo c'è anche il tempo: confronta la mediana dei due giri.
    Se la 3090 ha spazio, prova anche un modello più grande, senza cambiare le impostazioni:
    `traduzioni --modello qwen3:14b` (prima `ollama pull qwen3:14b`). Mandami le tre uscite.
14. **Voci ElevenLabs (nuovo nella 1.6, solo se hai un account).** Con «Solo locale» spuntato premi Aggiorna accanto a
    "Voce ElevenLabs": nessuna richiesta, solo la spiegazione. Togli la spunta, salva e riapri; salva la chiave: la
    tendina si riempie con le tue voci in cima. Scegline una, salva, riapri: deve comparire il nome. Nel log deve
    esserci solo `api.elevenlabs.io` e mai la chiave. Prova anche una chiave sbagliata: messaggio "rifiutato la chiave".

15. **Setup (nuovo nella 1.7, beta).** Meglio in **Windows Sandbox** (Windows Pro: «Attiva/disattiva funzionalità
    Windows» › Sandbox), che è un Windows pulito come quello di un utente nuovo; la Sandbox non ha GPU né
    microfono, quindi lì si prova il percorso «solo processore» fino al passo 5.
    1. Il setup è già compilato (`CallBridgeTranslator-Setup-1.12.0.exe`, con NSIS: `installer/compila_setup.sh 1.12.0 <cartella>`).
       Controlla l'impronta: `Get-FileHash .\CallBridgeTranslator-Setup-1.12.0.exe` deve dare quella del file `.sha256`.
       Non è firmato: SmartScreen avvisa, «Ulteriori informazioni» › «Esegui comunque».
       Per vedere PowerShell in una sua finestra (solo collaudo): `.\CallBridgeTranslator-Setup-1.12.0.exe /FINESTRA`.
    2. Copia il setup nella Sandbox e lancialo: annota ogni passo che non è chiaro, quanto dura il passo 4,
       e il contenuto di `%LOCALAPPDATA%\CallBridgeTranslator\installazione.log`.
    3. Al passo 2 della configurazione premi «Installa VB-Cable»: deve scaricare, dire «firma valida» e aprire
       l'installatore VB-Audio. Se l'indirizzo del pacchetto è cambiato deve aprire il sito invece di fermarsi.
    4. Poi sul PC vero (sopra l'installazione esistente): deve riconoscere Jabra Link 370, VB-Cable, Hi-Fi Cable,
       RTX 3090 → large-v3-turbo + qwen3:8b, e il passo 3 deve farti riascoltare in cuffia.

## Obiettivi

| Misura | Come si calcola | Obiettivo |
|---|---|---|
| Latenza | rilascio del tasto → primo audio tradotto consegnato alla scheda, p90 sulle misure di `misura` | < 2,5 s con GPU |
| Frasi corrette | OK / frasi giudicate (`valuta`) | ≥ 90% |
| Errori su cifre | trattenuti prima della voce / errori iniettati (`cifre`) | 100% |

La latenza misurata **non include** il buffer audio di Windows/VB-Cable (stima: 20-100 ms) e il ritardo di Zoom verso l'altro partecipante. Le frasi trattenute dal controllo cifre sono escluse dalla latenza, perché non vengono dette.
