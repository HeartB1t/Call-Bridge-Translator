# Call Bridge Translator, guida tecnica (italiano)

Traduzione in tempo reale delle chiamate **Zoom, Teams e Meet**, italiano ↔ inglese, con una barra minimale sempre in primo piano.

- **Loro → te:** l'audio della call viene catturato in loopback, trascritto e tradotto, e compare come sottotitolo sulla barra.
- **Tu → loro:** tieni premuto il tasto, parli in italiano, e nella call esce la tua frase in inglese attraverso il microfono virtuale VB-Cable. Nessun bot entra nella riunione.
- **Modalità interprete (facoltativa):** oltre a leggerlo, l'interlocutore lo **senti** in italiano in cuffia, frase per frase, con la sua voce originale sotto a volume basso. Vedi [Modalità interprete](#modalità-interprete).
- **Call miste (dalla 1.9):** con la **voce diretta** (accesa di serie) senza tasto la tua voce va nella call così com'è, per chi parla la tua lingua; col tasto si abbassa e passa la traduzione. La **voce in sottofondo** lascia la tua voce bassa sotto la traduzione. L'interruttore **IT | EN** sulla barra inverte le lingue con un clic. Dalla 1.10 Diretta e Sottofondo sono interruttori sulla barra, spiegati dalla (i).
- **Muto (dalla 1.10.4):** interruttore rosso sulla barra. Nella call non va niente di tuo (voce diretta, sottofondo e traduzione), mentre sottotitoli e ascolto continuano. Agisce nell'ultimo punto prima del cavo virtuale. Al riavvio riparte spento.
- **Una barra sola (dalla 1.10.2):** il setup chiude la barra aperta prima di aggiornare, e una barra nuova sostituisce quella già aperta.
- **Lingue (dalla 1.10):** tutte le 100 lingue di Whisper. Livello completo (voce locale + controllo cifre) per italiano, inglese, francese, tedesco, spagnolo, portoghese; voce locale per altre 52; per le restanti sottotitoli e traduzione. Le impostazioni dicono cosa manca per la coppia scelta.

## Cosa migliora rispetto a Cicada

| Area | Call Bridge Translator |
|---|---|
| Privacy | **Solo locale di default.** Con il cloud, IP, hostname, utenti, email, hash e percorsi vengono mascherati prima dell'invio e rimessi dopo la traduzione. Se un dato si perde ricevi un avviso. |
| Riconoscimento | Whisper `large-v3-turbo` su GPU. Glossario SOC usato come suggerimento al modello e per correggere i termini sentiti male. Filtro delle frasi fantasma ("Sottotitoli a cura di…"). |
| Latenza | Push-to-talk: la frase finisce quando rilasci il tasto, senza aspettare il silenzio. Traduzione e voce lavorano frase per frase, e la sintesi della frase 2 avviene mentre suona la 1. Per la call, VAD a 0,45 s, massimo 6 s e taglio nel punto più silenzioso. |
| Voce | Piper (neurale, locale) al posto di espeak. Voce di Windows come riserva automatica. Clone cloud ElevenLabs solo con il consenso spuntato. |
| Cifre e date | Numeri, orari, giorni e mesi vengono confrontati tra originale e traduzione. Una frase che non torna viene **trattenuta**: la vedi in giallo e scegli Invia o Scarta. Vale anche per una cifra che la traduzione **perde**: se l'originale ha cifre, la voce parte appena la traduzione le contiene tutte. Legge anche ordinali ("March 3rd", "il primo dicembre") e orari a parole ("9 e mezza", "le 3 del pomeriggio"); "un/una" non contano come 1. |

## Installazione con il setup (consigliata, dalla 1.7)

Lancia `CallBridgeTranslator-Setup-1.12.0.exe` (non serve l'amministratore) e premi Avanti. Il setup:

1. copia Call Bridge Translator in `%LOCALAPPDATA%\Programs\CallBridgeTranslator`;
2. installa un **Python 3.12 privato** (pacchetto ufficiale python.org, accettato solo con la firma della Python
   Software Foundation), le librerie con le impronte SHA-256 di `installer/requirements.lock`, le librerie CUDA **solo se c'è
   una scheda NVIDIA**, e **Ollama** se manca (firma verificata);
3. apre la **configurazione guidata** in 7 passi, ognuno con la scelta già fatta:

| Passo | Cosa fa |
|---|---|
| 1. Il tuo PC | legge scheda video e memoria e sceglie i modelli (tabella sotto) |
| 2. Cavi virtuali | controlla VB-Cable e Hi-Fi Cable; se mancano li scarica dal sito VB-Audio, li accetta solo con la firma VB-Audio e apre il loro installatore (chiede l'amministratore) |
| 3. Microfono e cuffie | sceglie le cuffie vere (scarta cavi, HDMI, «Missaggio stereo», sconsiglia il vivavoce Bluetooth) e fa la prova: parli 3 s e ti riascolti |
| 4. Traduzione | Ollama installato? acceso? col modello? Avvia e scarica quello che manca |
| 5. Voci e riconoscimento | scarica voci Piper e Whisper, con impronte SHA-256 |
| 6. Zoom, Teams, Meet | cosa scegliere nell'app, con i nomi veri dei dispositivi del PC |
| 7. Fatto | salva e avvia; resta in «solo locale» |

Si rilancia quando vuoi dal menu Start: «Configura Call Bridge Translator».

Il setup **non contiene chiavi, password, trascrizioni né dati di nessuno**: parte in «solo locale», e le funzioni
cloud (voce ElevenLabs, traduzione Claude) restano spente finché non le attivi tu con la tua chiave. Cosa contiene,
cosa scarica e dove salva i dati: `PRIVACY.txt`. Per ricompilarlo: `installer/compila_setup.sh 1.12.0 <cartella>`
(serve `makensis`, NSIS 3; funziona anche su Linux).

**Senza scheda video si può usare**, più lento. Scelte automatiche:

| PC | Whisper | Traduzione | Ritardo atteso a frase |
|---|---|---|---|
| NVIDIA con 10 GB o più (es. RTX 3080/3090/4070 Ti) | large-v3-turbo su GPU | qwen3:8b | ~1 s |
| NVIDIA 6-8 GB (es. RTX 3060/4060) | large-v3-turbo su GPU | qwen3:4b-instruct-2507-q4_K_M | ~1-1,5 s |
| NVIDIA 4 GB | small su GPU (il modello in parte sul processore) | qwen3:4b-instruct-2507-q4_K_M | ~2,5 s (misurato) |
| Solo processore, 16 GB o più | small su CPU | qwen3:4b-instruct-2507-q4_K_M | ~2-4 s |
| Solo processore, meno di 16 GB | small su CPU | qwen3:1.7b | 3 s e oltre, traduzioni meno precise |

I tempi senza GPU sono stime da misurare. Se il PC non ce la fa, c'è Claude (cloud) nelle impostazioni, solo
togliendo «solo locale».

## Installazione a mano (Windows 10/11)

1. **Python 3.11 o 3.12** da python.org. Durante l'installazione spunta "Add to PATH".
2. **VB-Cable** da [vb-audio.com/Cable](https://vb-audio.com/Cable/): installa come amministratore e riavvia.
3. **Ollama** da [ollama.com](https://ollama.com), poi scarica il modello di traduzione: `ollama pull qwen3:8b`.
4. Nella cartella del progetto, da PowerShell:

   ```powershell
   py -3.12 -m venv .venv
   .venv\Scripts\activate
   pip install --require-hashes -r installer/requirements.lock
   python installer/scarica_voci_piper.py
   python voice_bridge.py
   ```

   `requirements.lock` blocca ogni pacchetto, comprese le dipendenze indirette, a una versione esatta e alla sua impronta SHA-256. Se un pacchetto su PyPI viene sostituito o manomesso, pip si rifiuta di installarlo. Per aggiornare il lock: `uv pip compile requirements.txt --python-platform x86_64-pc-windows-msvc --python-version 3.12 --generate-hashes -o requirements.lock`.

5. **GPU NVIDIA (consigliata):** servono i driver aggiornati (collaudato con RTX 3090, driver 621.47) e le librerie CUDA 12 di cuBLAS, cuDNN e NVRTC. Installale con gli hash, come il resto:
   ```powershell
   pip install --require-hashes -r installer/requirements-cuda.lock
   ```
   Call Bridge Translator mette da solo le cartelle `site-packages\nvidia\*\bin` nel PATH del proprio processo, perché ctranslate2 cerca `cublas64_12.dll` solo lì e solo alla prima trascrizione. All'avvio fa anche una trascrizione di prova di mezzo secondo: se la GPU non funziona davvero passa a Whisper `small` su CPU e il controllo del collaudo lo segnala. Senza GPU l'app passa da sola alla CPU.

   **Se lanci comandi da dentro un'app installata come pacchetto MSIX** (per esempio alcune app del Microsoft Store), i processi che avvia vedono un `AppData` virtualizzato (`%LOCALAPPDATA%\Packages\<app>_…\LocalCache\…`). Le voci Piper, i modelli Whisper e le impostazioni scaricati da lì non compaiono nell'`AppData` vero e un terminale normale non li vede. Scarica voci e modelli da un PowerShell normale, oppure copiali da quella cartella.

   **Non avviare Call Bridge Translator da dentro un'app MSIX.** Un processo figlio di un pacchetto MSIX riceve un microfono quasi muto: picchi di 0,003 contro 0,1 dallo stesso microfono in un terminale normale. Con un segnale così la barra dice "Non ho sentito la tua voce" e il push-to-talk non parte. `python voice_bridge.py` (e `collaudo ... registra`) vanno lanciati da un PowerShell o da un Prompt dei comandi aperti a mano.

6. **In Zoom o Teams:** come **microfono** scegli `CABLE Output (VB-Audio Virtual Cable)`. Gli altoparlanti restano le tue cuffie.

7. **Nella barra:** apri ⚙ › Audio e controlla tre cose:
   - in "Audio della chiamata" ci sono le cuffie che usi;
   - in "Microfono virtuale" c'è `CABLE Input`;
   - il tasto per parlare è quello che vuoi. Default `Ctrl+Space`; evita Spazio da solo, perché in Zoom riattiva il microfono.

La prima volta Whisper scarica il modello, circa 1,5 GB per `large-v3-turbo`.

## Modalità interprete

Spenta di default: finché non la accendi, Call Bridge Translator si comporta come sopra (sottotitoli e basta).

Accesa, in cuffia senti **una voce italiana** (Piper, locale) che dice la traduzione di ciò che dice l'interlocutore, una frase alla volta appena è pronta, senza aspettare che finisca di parlare. Sotto resta la **sua voce originale al 20%** (regolabile), che scende ancora mentre la voce italiana parla. I sottotitoli continuano come prima. Il tuo lato non cambia: tasto, italiano, inglese nella call.

Perché serve un secondo cavo. Se Call Bridge Translator suonasse l'italiano nelle stesse cuffie da cui cattura la call in loopback, riascolterebbe la propria voce e la ritradurrebbe (eco). Quindi Zoom/Teams manda il suo audio in un **secondo cavo virtuale**, Call Bridge Translator lo cattura da lì e in cuffia ci metti solo ciò che esce da Call Bridge Translator. **La call non la senti più direttamente:** se Call Bridge Translator è chiuso, in cuffia non arriva niente finché non rimetti le cuffie come altoparlante in Zoom/Teams.

```
interlocutore ─▶ Zoom/Teams ─altoparlante─▶ Hi-Fi Cable Input ══▶ Hi-Fi Cable Output ─▶ Call Bridge Translator ─▶ cuffie
                                                                  (Whisper → traduzione → voce italiana + originale al 20%)
tu ─microfono─▶ Call Bridge Translator ─▶ CABLE Input ══▶ CABLE Output ─microfono─▶ Zoom/Teams ─▶ interlocutore
```

**Una volta sola**

1. Installa un **secondo cavo virtuale**, come amministratore, poi riavvia. Il VB-Cable base resta installato: è il microfono virtuale.

   | Cavo | Costo | Dispositivi che compaiono |
   |---|---|---|
   | **VB-Audio Hi-Fi Cable** (consigliato) | gratuito ([vb-audio.com/Cable](https://vb-audio.com/Cable/)) | `Hi-Fi Cable Input` / `Hi-Fi Cable Output` |
   | VB-Cable A+B | ~15 € | `CABLE-A Input` / `CABLE-A Output` (i `CABLE-B` non servono) |
   | Voicemeeter (se lo usi già) | gratuito | `Voicemeeter Input` / `Voicemeeter Out B1` (o `VoiceMeeter Output`) |

   Con **Voicemeeter** sul canale "VAIO" accendi solo il bus **B1** e spegni **A1**: con A1 acceso sentiresti l'inglese a pieno volume in cuffia, direttamente, oltre a quello di Call Bridge Translator. Call Bridge Translator riconosce i dispositivi di Voicemeeter come cavo virtuale (dal nome del driver), quindi i controlli antieco valgono anche per loro.

   Negli esempi sotto c'è Hi-Fi Cable; con un altro cavo usa i suoi nomi.
2. In Windows › Suono controlla che l'**uscita predefinita siano le tue cuffie**: l'installazione dei cavi a volte la sposta su un cavo.
3. `python installer/scarica_voci_piper.py` deve aver scaricato anche la voce **italiana** (⚙ › Voce › "Voce Piper italiano"). Senza, in cuffia parla la voce di Windows e la barra ti avvisa.
4. In Call Bridge Translator apri ⚙ › **Interprete**:
   - spunta "Fammi sentire l'interlocutore nella mia lingua, in cuffia";
   - "Audio della call (2° cavo)": `Hi-Fi Cable Output (VB-Audio Hi-Fi Cable)`;
   - "Le mie cuffie": le tue cuffie vere (o "Predefinito di sistema");
   - "Volume dell'originale": 20% per cominciare. A 0% senti solo la traduzione.
   Se qualcosa è instradato male la scheda lo dice subito in giallo, e all'avvio la barra mostra lo stesso messaggio.

**Zoom** (⚙ Impostazioni › Audio)

| Voce | Valore |
|---|---|
| Altoparlante | `Hi-Fi Cable Input (VB-Audio Hi-Fi Cable)` |
| Microfono | `CABLE Output (VB-Audio Virtual Cable)` |

**Teams** (… › Impostazioni › Dispositivi)

| Voce | Valore |
|---|---|
| Altoparlante | `Hi-Fi Cable Input (VB-Audio Hi-Fi Cable)` |
| Microfono | `CABLE Output (VB-Audio Virtual Cable)` |

In entrambi i dispositivi si possono cambiare anche a riunione iniziata. Il microfono è lo stesso di prima: cambia solo l'altoparlante.

**Tre configurazioni che fanno eco, e che Call Bridge Translator rifiuta con un messaggio:**

| Errore | Cosa succederebbe |
|---|---|
| "Audio della call" = `CABLE Output` (il capo del microfono virtuale) | Call Bridge Translator sentirebbe la tua voce inglese e te la ritradurrebbe in italiano |
| "Le mie cuffie" = `CABLE Input` | la voce italiana finirebbe nella call |
| "Le mie cuffie" = `Hi-Fi Cable Input` (anche come uscita predefinita di Windows) | la voce italiana rientrerebbe nella cattura e verrebbe ritradotta senza fine |

**Da sapere**
- **Ritardo:** la voce italiana parte quando l'interlocutore finisce una frase (pausa di 0,45 s) più circa 0,4-0,6 s su GPU. L'originale sotto arriva con 0,1-0,2 s di ritardo rispetto al video.
- **Se parla più in fretta della traduzione:** oltre 12 s di voce in coda le frasi in più si saltano (restano nei sottotitoli) e la barra avvisa.
- **Se l'interlocutore parla italiano:** niente viene ridetto; lo senti dall'originale, che però resta al volume basso che hai scelto. Alzalo dal cursore se la call è mista.
- **Privacy:** la modalità non aggiunge traffico di rete. La voce in cuffia è sempre Piper o la voce di Windows, anche se per la call hai scelto il clone ElevenLabs: ciò che dice l'interlocutore non va mai a un servizio di sintesi esterno.
- **Per tornare indietro:** togli la spunta e in Zoom/Teams rimetti le cuffie come altoparlante.
- `python diagnostics\collaudo_voicebridge.py controlla` dice se il secondo cavo c'è e, a modalità accesa, se l'instradamento è giusto.

## Rinforzi di sicurezza

| Rinforzo | Cosa fa | Dove |
|---|---|---|
| **Guardia di rete** | Ogni connessione del processo passa da un controllo e viene registrata. In solo locale è permesso solo il loopback, più Ollama se è su un IP privato. In cloud passano solo gli host dei provider davvero in uso. Hugging Face è raggiungibile solo durante il download dei modelli. Anche il DNS degli host non permessi viene bloccato. I proxy (variabili e proxy di sistema) sono spenti per il processo, e un `CONNECT` verso un host non permesso viene fermato anche se passa da un proxy su 127.0.0.1. | `vb/guardia_rete.py` |
| **Firewall di Windows** | Barriera esterna: blocca in uscita tutto tranne il loopback, per il Python di Call Bridge Translator. | `installer/regole_firewall_voicebridge.ps1` |
| **Segreti** | Le chiavi API stanno nel Credential Manager. Il campione vocale viene cifrato con DPAPI (legato al tuo account Windows) e su disco non resta mai in chiaro. | `vb/chiavi_api_sicure.py`, `vb/protezione_dpapi.py` |
| **Integrità dei modelli** | I modelli vengono scaricati in una cartella di Call Bridge Translator e al primo download si registra l'impronta SHA-256 di ogni file. A ogni avvio le impronte vengono riverificate: un file cambiato fa rifiutare il modello. I formati pickle (.pt/.pth/.ckpt), che possono eseguire codice, sono rifiutati a priori. | `vb/integrita_modelli.py` |
| **Catena di fornitura** | Dipendenze con versione esatta e hash (`requirements.lock`). Su Windows `pynput` non c'è proprio. | `installer/requirements.lock` |
| **Barra fuori dalle condivisioni** | Con `SetWindowDisplayAffinity` la barra la vedi solo tu: in condivisione schermo, registrazioni e screenshot non compare, perché ci passano frasi e dati della call. Attivo di default (Impostazioni › Privacy). | `vb/barra_sottotitoli.py` |
| **Tasto senza hook** | `RegisterHotKey`, l'API ufficiale di Windows: il programma riceve solo la tua combinazione e non vede mai gli altri tasti, quindi niente comportamento da keylogger agli occhi dell'EDR. In modalità "tieni premuto" il rilascio si legge interrogando solo quel tasto. In modalità "alterna" non c'è nessun controllo della tastiera. | `vb/tasto_windows_registerhotkey.py` |

**Limiti da conoscere:**
- La guardia di rete copre il codice Python del processo, ed è per questo che c'è anche il firewall.
- Call Bridge Translator non usa proxy: dietro un proxy aziendale obbligatorio la modalità cloud non funziona, si usa solo la modalità locale.
- La guardia legge le richieste HTTP verso i proxy, non i proxy SOCKS: un SOCKS locale resta un limite noto (c'è il firewall, ma non copre un proxy che gira come altro processo).
- La fiducia nei modelli vale dal primo download in poi (trust on first use): verifica che il primo download avvenga su una rete affidabile.

## Uso in sicurezza

- **Call di lavoro:** lascia attivo **Solo locale**. Nessun audio e nessun testo esce dal PC.
- **Cloud (Claude, ElevenLabs):** solo per uso personale o con un servizio approvato dall'azienda. Le chiavi API stanno nel **Windows Credential Manager**, mai nel file di configurazione.
- **Clone vocale cloud:** il testo da pronunciare va a ElevenLabs **in chiaro**, perché la voce deve dire i dati veri. Non usarlo con dati riservati.
- **Voce:** è un dato biometrico. Clona solo la tua, o quella di chi ti ha dato un consenso scritto.
- **Cifre capite male da Whisper:** se succedesse, la traduzione ripeterebbe il numero sbagliato e nessun controllo automatico se ne accorgerebbe. Nel collaudo non è mai successo. Se vuoi una rete in più, attiva in ⚙ › Privacy "Fammi confermare le cifre capite prima di dirle": le frasi con numeri, date o orari aspettano un tuo **Invia** e ti mostrano cosa ha capito Whisper.
- **Microfono:** se satura (picchi a fondo scala) la barra te lo dice; abbassa il livello in Windows › Suono › Input. Un microfono saturo fa sbagliare Whisper di più.
- **Log:** in `%APPDATA%\CallBridgeTranslator\callbridgetranslator.log` finiscono solo stati ed errori, mai il testo delle frasi. Le trascrizioni sono spente di default.

## Struttura

| File | Ruolo |
|---|---|
| `voice_bridge.py` | Avvio, collega interfaccia e motore |
| `vb/pipeline_traduzione_live.py` | Le due corsie (loro / tu) con code e thread separati; voce della corsia "loro" in modalità interprete |
| `vb/segmentatore_vad.py` | Divide in frasi l'audio della call |
| `vb/riconoscimento_whisper.py` | faster-whisper, GPU/CPU, glossario, filtro fantasmi |
| `vb/traduzione_motori.py` | Ollama e Claude in streaming, divisione in frasi |
| `vb/sintesi_vocale_motori.py` | Piper, voce di Windows, ElevenLabs |
| `vb/mascheramento_dati_sensibili.py` | Segnaposto per i dati sensibili prima del cloud |
| `vb/verifica_cifre_date.py` | Controllo di numeri, orari, giorni e mesi |
| `vb/glossario_termini_soc.py` + `data/glossario_soc.txt` | Termini tecnici, varianti, termini riservati (`!`) |
| `vb/cattura_audio_windows.py` | Loopback WASAPI (o secondo cavo in modalità interprete), microfono, uscita su VB-Cable |
| `vb/interprete_cuffie.py` | Modalità interprete: mixer delle cuffie (voce tradotta + originale attenuato, correzione della deriva) e controlli sull'instradamento |
| `vb/tasto_windows_registerhotkey.py` | Tasto push-to-talk con RegisterHotKey (Windows) |
| `vb/tasto_push_to_talk.py` | Riserva pynput, solo per sviluppo su Linux/Mac |
| `vb/guardia_rete.py`, `vb/integrita_modelli.py`, `vb/protezione_dpapi.py` | Rinforzi di sicurezza |
| `vb/registro_trascrizioni.py` | Trascrizioni su disco, solo se le attivi |
| `vb/ponte_segnali_qt.py` | Ponte thread-safe tra motore e interfaccia |
| `preview/demo_grafica_tempo_reale.py` | Demo della barra con una call simulata, senza audio né modelli |
| `vb/fabbrica_motori.py` | Sceglie i motori dalle impostazioni, con riserve e avvisi |
| `vb/barra_sottotitoli.py`, `vb/finestra_impostazioni.py`, `vb/ponte_segnali_qt.py` | Interfaccia in tempo reale |

## Test e demo

```powershell
python -m unittest discover -s tests                 # 439 test
python preview\demo_grafica_tempo_reale.py         # la barra con una call simulata, senza audio né modelli
```

La demo è il modo più rapido per vedere l'interfaccia sul tuo schermo prima di installare VB-Cable, Ollama e i modelli.

## Kit laboratorio per la prova dal vivo

- **PC Windows 11** con GPU NVIDIA da almeno 6 GB di VRAM, cuffie e microfono.
- **Secondo partecipante:** un telefono o una VM con un secondo account Zoom, nella stessa riunione di prova, per sentire cosa arriva dall'altra parte.
- **Set di 20 frasi SOC** lette ad alta voce, con almeno 8 che contengono cifre, orari o date (es. "Isola SRV-WEB02 entro le 15", "Il ticket 4471 riguarda 3 host").

| Misura | Come | Obiettivo |
|---|---|---|
| Latenza tu → loro | Badge sulla barra (rilascio tasto → primo audio) | < 2,5 s con GPU |
| Frasi corrette | Frasi tradotte bene / 20 | ≥ 90% |
| Cifre e date | Errori di cifre trattenuti / errori di cifre presenti | 100% |
| Termini SOC | Termini del glossario scritti giusti / totale | ≥ 95% |
| Privacy | Con Solo locale attivo e modelli già scaricati, nessuna connessione verso l'esterno durante la call (Resource Monitor o Wireshark sul PC; Ollama su 127.0.0.1 è locale) | 0 connessioni a servizi esterni |
