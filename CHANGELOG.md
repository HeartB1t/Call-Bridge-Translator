# Modifiche

## 2.0.0, 14 dicembre 2026: la prima versione per tutti
Call Bridge Translator traduce le tue call a voce, in tempo reale, sul tuo PC. Questa versione riunisce tutto il lavoro fatto dopo la 1.10.6.

### Novità principali

**Nome nuovo: Call Bridge Translator**
- Il programma si chiama Call Bridge Translator: il nome dice cosa fa. Cambia ovunque, anche nelle cartelle e nelle chiavi interne (`%APPDATA%\CallBridgeTranslator`, `%LOCALAPPDATA%\CallBridgeTranslator`, cartella del programma, Credential Manager, regola del firewall).
- Chi aggiorna non perde niente: al primo avvio impostazioni, glossario, voci, modelli, campione della voce clonata e chiavi API passano da soli sotto il nome nuovo, tutto o niente. Se lo spostamento non riesce, l'app continua con i dati di prima e lo dice. Per tornare a una versione precedente: `python -m vb.migrazione_nome --indietro`.

**Lingue**
- Le call funzionano in 100 lingue, quelle che il riconoscimento vocale conosce, e per ognuna è detto cosa funziona: voce, sottotitoli e controllo di numeri e date.
- Menu e messaggi sono disponibili in 200 lingue. Le lingue scritte da destra a sinistra hanno le finestre specchiate. Nella tendina delle lingue si cerca scrivendo, e le lingue con un alfabeto non latino mostrano accanto anche il nome in inglese.
- Nuova impostazione «Tipo di call»: Generale, oppure Informatica e sicurezza.

**Traduzione**
- In Impostazioni, Motori, «Altri modelli…» trovi i modelli di traduzione locali, con il PC per cui ognuno è consigliato. L'app propone da sola quello adatto al tuo PC. Ogni modello si scarica, si verifica e si prova da dentro l'app.
- Si accettano solo modelli della libreria ufficiale di Ollama. L'impronta di ogni modello è controllata, e un modello alterato viene bloccato con un avviso in rosso.
- Traduzione in cloud a scelta, con la tua chiave: Claude, OpenAI, DeepL o Google Traduttore. Dati come indirizzi IP, email e nomi di host vengono mascherati prima di uscire dal PC.
- Funziona anche sui PC con una scheda video da 4 GB.
- Se un modello scrive commenti o ragionamenti al posto della traduzione, quella frase non va nella call. Dopo qualche frase scartata di fila compare un avviso sulla barra. L'app non cambia mai il modello da sola.

**Barra e audio**
- Puoi scegliere quali comandi vedere sulla barra. Ci sono Muto, voce diretta, voce in sottofondo e i tempi di risposta. Il pulsante delle lingue mostra la coppia scelta, per esempio «EN | JA».
- Facoltativo: il resoconto di ogni call, con le frasi originali e tradotte e un riassunto fatto in locale.
- Facoltativa anche la cancellazione dell'eco del microfono.
- L'audio della call si può prendere direttamente dal programma della call, senza secondo cavo virtuale. Questa modalità è sperimentale; di serie resta il cavo.
- Dopo l'installazione dei cavi audio, i dispositivi predefiniti di Windows tornano com'erano.
- Nelle Impostazioni e nel menu del tasto destro c'è il pulsante «Offri un caffè allo sviluppatore»: è facoltativo, Call Bridge Translator resta gratuito.

**Sicurezza e affidabilità**
- Il setup non esegue più, da amministratore, file che altri programmi potrebbero modificare.
- Con la protezione dal cloud attiva, le frasi che contengono dati sensibili si dicono con la voce locale.
- Un avvio non riuscito chiude tutto quello che aveva aperto, e non possono mai girare due barre insieme.
- Molte correzioni dalle prove su PC veri: frasi spezzate, sottotitoli provvisori, finestre che uscivano dallo schermo ad alta risoluzione, falsi allarmi sui modelli.

### Licenza
Call Bridge Translator è software libero con licenza GPL-3.0 o successiva (file `LICENSE`, anche nella cartella del programma). Le licenze di librerie, voci e modelli sono in `docs/THIRD-PARTY-NOTICES.md`.

### Installazione
Scarica `CallBridgeTranslator-Setup-2.0.0.exe` e controlla l'impronta SHA-256 con il file `.sha256`. Poi avvia il setup: la configurazione guidata sceglie i modelli adatti al tuo PC. Se aggiorni una versione precedente, le impostazioni restano.

Il setup non è ancora firmato, quindi Windows SmartScreen può chiedere conferma.

## In arrivo: primo passo verso Linux

- Call Bridge parte anche su Linux (Python 3.12+, PipeWire o PulseAudio). La versione Windows non cambia.
- I due «cavi» audio su Linux li crea Call Bridge da solo con pactl, senza driver né password: in Zoom/Teams/Meet
  il microfono è «Call Bridge Microphone» e, per l'interprete, l'altoparlante è «Call Bridge Speaker». Le
  impostazioni copiate da Windows (nomi VB-Audio) vengono adattate da sole.
- Installatore per il solo utente (installer/linux/installa.sh), dipendenze con le impronte
  (requirements-linux.lock, stesse versioni di Windows), librerie CUDA di Whisper caricate dal Python privato.
- Su Linux la chiusura aspetta i thread audio: senza, PulseAudio poteva far chiudere il programma con un errore.
- Limiti noti (docs/LINUX.md): sotto Wayland il tasto per parlare non arriva mentre sei in Zoom (la barra lo dice);
  la barra non si nasconde dalla condivisione dello schermo; campione voce clonata non ancora disponibile.
- Provato solo nel cloud (test automatici, PulseAudio e PipeWire veri senza casse, barra su schermo virtuale):
  non ancora su un PC Linux con una call vera.

## In arrivo (dopo la 1.12.9): interfaccia in 200 lingue

- Altre 100 lingue per menu e messaggi, 200 in tutto. Tre sono varianti di lingue che Call Bridge riconosce nelle
  call (cinese tradizionale di Taiwan, portoghese europeo, serbo in caratteri latini). Le altre 97 sono «solo menu»:
  Call Bridge non le riconosce nelle call. Nella tendina stanno in un gruppo a parte con un titolo, e sotto la
  tendina una nota lo dice (Impostazioni e configurazione guidata).
- Tutte tradotte con l'intelligenza artificiale, nessuna rivista da un madrelingua: 41 giudicate affidabili, le
  altre 159 con la nota «da rivedere». Elenco con la colonna «Nelle call» in docs/INTERFACE-LANGUAGES.md.
- Da destra a sinistra anche uiguro, curdo sorani, kashmiri, saraiki e maldiviano.
- Caratteri di serie di Windows anche per odia, santali, manipuri (Nirmala UI), dzongkha (Microsoft Himalaya),
  tigrino e tamazight (Ebrima), inuktitut e cherokee (Gadugi), maldiviano (MV Boli), cinese di Taiwan (Microsoft
  JhengHei UI). La copertura di queste scritture non è ancora controllata su Windows.
- Il setup è tradotto anche in irlandese, gaelico scozzese, corso, esperanto, asturiano, curdo, serbo latino e
  portoghese europeo; il cinese tradizionale del setup ora segue il cinese di Taiwan.
- Correzione: caricare la lingua osseta (codice «os») copriva il modulo os di Python dentro l'interfaccia.

## In arrivo dopo la 1.12.9: modelli di traduzione più capaci

- Impostazioni, Motori, «Altri modelli…»: elenco dei modelli di traduzione che Call Bridge sa verificare (4B, 8B,
  14B, 30B-A3B), con quanto pesano, se su questo PC sono consigliati, ci stanno o serve una scheda più grande, e lo
  spazio libero sul disco. «Scarica e prova» scarica, controlla l'impronta ufficiale e fa una traduzione di prova
  col tempo. Il modello in uso cambia solo dopo, quando premi Salva; quello di prima resta in Ollama.
- Accanto a ogni modello c'è per quale PC è consigliato (scheda video e memoria), e in cima l'app propone da sola il
  più capace che ci sta sul PC in uso, già pronto con Invio.

## 1.12.9, 13 dicembre 2026: tipo di call, traduzione cloud a scelta, interfaccia in 100 lingue

- L'interfaccia (barra, Impostazioni, configurazione guidata, messaggi) passa da 21 a 100 lingue: tutte quelle che
  Call Bridge riconosce nelle call. Tradotte con l'intelligenza artificiale, nessuna ancora rivista da un
  madrelingua: 38 giudicate affidabili, le altre 62 con la nota «da rivedere» sotto la tendina. Elenco completo in
  docs/INTERFACE-LANGUAGES.md.
- Tendina delle lingue ordinata per nome nativo (prima le scritture latine), con la barra di scorrimento.
- Da destra a sinistra anche persiano, ebraico, pashto, sindhi e yiddish (prima solo arabo e urdu).
- Caratteri di Windows per ogni scrittura (Leelawadee UI, Myanmar Text, Ebrima, Microsoft Himalaya, Microsoft
  JhengHei UI, Nirmala UI anche per gujarati, kannada, malayalam, punjabi, singalese): di serie in Windows 10/11.
- Un testo nuovo non ancora tradotto esce in inglese, non in italiano; tools/testi_mancanti.py li elenca.
- Il setup è tradotto in 58 lingue (quelle che NSIS ha), le altre in inglese.
- Barra: se in una lingua la riga dei comandi non ci sta, la scritta della fase (e se serve il distintivo «solo
  locale») si accorcia con «…» e il testo intero va nel suggerimento.
- Controllo del pacchetto: «Oekraïens» (ucraino in olandese) non è più scambiato per una parola vietata.
- Nuova impostazione «Tipo di call» (scheda Lingue): Generale oppure Informatica e sicurezza. Chi installa da zero
  parte da Generale: istruzioni ed esempi del traduttore senza termini di un settore. Chi aggiorna resta su
  Informatica e sicurezza, con le istruzioni di prima identiche.
- Traduzione cloud a scelta: oltre a Claude ci sono OpenAI, DeepL e Google Traduttore, ognuno con la tua chiave
  (Impostazioni, Motori). Stesse garanzie di Claude: chiave nel Gestore credenziali, inviata solo nell'intestazione;
  la guardia di rete apre solo l'host del servizio scelto; dati sensibili mascherati e termini riservati mai inviati;
  con «solo locale» acceso si resta su Ollama. Gli errori (chiave, credito, lingua non coperta) sono spiegati
  sulla barra.
- Le finestre d'avviso del modello (bloccato, non verificato, cloud) si aprono sopra o sotto la barra, mai
  davanti: prima coprivano la barra e Riscarica non si poteva cliccare.
- Configurazione, passo 4: con un modello manomesso restano il testo rosso e «Riscarica», senza spunta verde, e
  Avanti resta fermo finché il modello non è riscaricato e verificato.
- I messaggi dicono «Impostazioni, Motori, Traduzione» come si chiamano davvero scheda e riga (prima «Impostazioni,
  Traduzione», scheda che non esiste).

## 1.12.8, 13 dicembre 2026: modelli con Ollama 0.40 e anteprima dell'aspetto

- Controllo dei modelli con Ollama 0.40: i modelli stanno in «manifests-v2». La 1.12.7 leggeva la cartella vecchia,
  dove la migrazione di Ollama lascia un involucro, e bloccava il modello ufficiale. Ora si legge prima il posto
  che Ollama usa; una forma dei file sconosciuta dà «non verificabile dal disco», mai «manomesso».
- Impostazioni, Aspetto: opacità, dimensione del testo, frase originale, tempi e comandi della barra si vedono
  subito sulla barra mentre li cambi. Salva li tiene, Annulla torna com'era. Il Muto e gli interruttori della
  barra usati intanto restano salvati.

## 1.12.7, 13 dicembre 2026: controllo dei modelli senza falsi allarmi

- Il modello ufficiale qwen3:4b-instruct non risulta più manomesso con Ollama 0.40.22. Call Bridge controlla i
  file del modello sul disco (impronte e misure del manifest ufficiale) e non solo la descrizione di Ollama.
- Il blocco scatta solo con una prova certa: impronta diversa, file cambiato sul disco o un indirizzo web nello
  stampo. Se un controllo non torna ma i file non si possono leggere, il modello si usa con un avviso.
- Modello bloccato: la barra diventa rossa e resta rossa, il motivo resta scritto, e una finestra offre
  «Riscarica», che riscarica il modello, lo ricontrolla e fa ripartire la traduzione. Per i modelli cloud il
  pulsante è «Apri Impostazioni».
- Schede da 4 GB: le due alternative nel riquadro sono su righe separate. Testi più semplici, senza parentesi.
- Le voci clonate hanno nomi più chiari: «La mia voce clonata con GPU (in arrivo)» e «La mia voce clonata con
  ElevenLabs (cloud)».
- Voci ElevenLabs: l'elenco legge tutte le pagine (100 voci per pagina). Compaiono le voci del tuo account: le
  tue, quelle aggiunte dalla libreria a «My Voices» e le predefinite. Leggere l'elenco non consuma caratteri.
- Glossario per tutti: chi installa da zero parte da un glossario generale, con la spiegazione di a cosa serve ed
  esempi da adattare, senza termini di un settore. Chi aggiorna tiene il suo. Anche la nota in Impostazioni è generale.
- Il controllo dei modelli legge anche le righe SYSTEM nel modelfile: Ollama 0.40.22 le mostra solo lì.

## 1.12.6, 12 dicembre 2026: modelli verificati e schede da 4 GB

- Modelli di traduzione verificati: prima di tradurre Call Bridge confronta il modello di Ollama con quello
  ufficiale (impronta, stampo delle frasi, nessuna istruzione nascosta, parametri). Se non combacia non lo usa, la
  barra lo dice in rosso e la configurazione offre «Riscarica». Un modello scelto da te funziona con un avviso
  «non verificato». I modelli cloud di Ollama non si usano: il testo uscirebbe dal PC.
- Schede da 4 GB: di serie torna Whisper small, più veloce. La configurazione lo dice in un riquadro ben visibile,
  con le alternative: large-v3-turbo (più preciso, circa 2 s più lento) o la traduzione cloud.
- Salva non ferma più la call se cambi solo la lingua dell'interfaccia o l'aspetto.
- All'avvio Ollama legge già istruzioni ed esempi: la prima frase non aspetta.
- Voci indonesiana e turca: aggiornate le impronte delle versioni nuove pubblicate dall'autore.

## 1.12.5, 12 dicembre 2026: PC con scheda video da 4 GB

- I tempi della corsia «loro» partono da quando la frase è finita, non da quando il programma la prende in mano.
  Sul portatile il registro diceva 3,5 s quando erano 6: la frase aspettava dietro la trascrizione provvisoria.
- Una traduzione provvisoria non parte, o si ferma, se intanto è arrivata la frase finita.
- Nuova impostazione «Sottotitoli provvisori» (Lingue): Automatici, Sempre accesi, Spenti. Automatici = accesi con
  almeno 8 GB di memoria video, come prima sulle schede grandi; spenti sotto, dove facevano solo aspettare.
- Nuova impostazione «Precisione di Whisper» (Motori): Automatica, Piena, Compressa. Automatica = compressa sotto
  i 6 GB. Le schede da 4 GB passano a large-v3-turbo compresso: sul portatile errori di riconoscimento dal 28 al
  16 %, sigle giuste, voce 2,8 s invece di 2,5.
- L'avviso sulla memoria video non consiglia mai modelli più grandi di quelli scelti.

## 1.12.4, 12 dicembre 2026: dalla prova della 1.12.3

- La lingua dell'interfaccia cambia subito: scegli nella tendina e barra e Impostazioni sono già nella lingua nuova
  (anche arabo e urdu da destra, caratteri giusti per cinese, giapponese, coreano e lingue indiane). Salva la tiene,
  Annulla torna a quella di prima. Non serve riaprire niente e la traduzione non si ferma: la barra tiene fase,
  frasi, tempi e posto; la finestra tiene i campi non ancora salvati e la scheda aperta.
- Trascinando la barra tra schermi con scale diverse (200, 150, 125 %) Windows la ridimensionava a ogni passo e
  restava una linea di 3 px. Ora lo spostamento lo fa Windows come per una finestra normale, a fine spostamento
  l'altezza si rifà da capo per lo schermo d'arrivo, e non scende mai sotto i 60 px né supera lo schermo.
- Avviso sulla memoria video: non parla più di «qwen3:4b» quando all'avvio il programma lo cambia da solo.
- Una risposta del modello che descrive la situazione («We are in a live call… The context is…») non va più nella
  call.
- Indonesiano: nomi delle fasi più corti, la testata della barra ci sta.

## 1.12.3, 12 dicembre 2026: dalla prova della 1.12.2 sul portatile

- Il ragionamento di qwen3:4b cominciava in un modo nuovo («We are translating from English to Italian…») ed è
  finito nei sottotitoli. Ora si riconosce anche da com'è fatto, non solo da come comincia: una risposta che parla
  di «tradurre» quando la frase non lo fa, o che è troppo lunga per essere una traduzione, non esce. Vale per la
  voce e per i sottotitoli. Provato su 88 traduzioni di riferimento del collaudo: nessuna scartata per sbaglio.
- La traduzione di prova all'avvio trattava il ragionamento troncato come un errore qualsiasi e non cambiava
  modello: ora lo riconosce e passa al modello instruct.
- Il limite di lunghezza della risposta è più stretto (sul portatile il ragionamento durava ancora 16 s).
- Impostazioni resta sopra la barra mentre è aperta: con la barra visibile nelle catture copriva Salva e Annulla.
- Togliendo il consenso sul campione, la scheda Voce dice che la voce clonata si spegne e torna a Piper.

## 1.12.2, 12 dicembre 2026: dalla prova finale della 1.12.1 sul portatile

- Chi aggiorna con «qwen3:4b» nelle impostazioni non deve più riaprire la configurazione: all'avvio la barra fa
  una traduzione di prova e, se il modello ragiona invece di tradurre, scarica e usa da solo la versione instruct
  (lo stesso se lo scopre durante la call). Lo dice sulla barra e lo salva nelle impostazioni.
- Le frasi del modello invece della traduzione («I don't understand.», «I'm sorry…», «(No translation provided…)»)
  non finiscono più nella call. Se nella frase da tradurre c'è davvero «non capisco» o «scusa», passano.
- Schede da 4 GB: anche Whisper small va sulla scheda video. Il banco ha misurato la voce a 2,5 s invece di 4 s,
  e il modello di traduzione restava diviso allo stesso modo. Nessun avviso di memoria con la scelta della
  configurazione.
- Istruzioni per Zoom, Teams e Impostazioni: il cavo si chiama «… (VB-Audio Hi-Fi Cable)», che vale in ogni lingua
  di Windows (in italiano è «Altoparlanti (VB-Audio Hi-Fi Cable)», non «Hi-Fi Cable Input»).
- Il collaudo scrive registrazioni e risultati in %LOCALAPPDATA%\CallBridge\collaudo, non nella cartella del
  programma.
- Il registro del setup non dice più «si apre la configurazione guidata» quando si aggiorna.
- Le tendine lunghe (100 lingue, voci, dispositivi) si aprivano a tutta altezza, tagliate e senza barra: ora
  mostrano 12 righe con la barra di scorrimento.
- Impostazioni si apre alta almeno 640 px (sul portatile era 350 e si vedevano 3-4 righe per scheda).
- Voce ElevenLabs: scegliere la voce la attiva in «Voce in uscita». Se manca il consenso sul campione, sotto la
  tendina una frase dice cosa spuntare, e la voce si attiva appena lo si spunta.
- Chiave ElevenLabs senza il permesso «Text to Speech» (o chiave rifiutata): la barra lo dice con le parole giuste
  e si resta sulla voce locale fino al riavvio, invece di riprovare e sbagliare a ogni frase.
- Impostazioni resta sempre dentro lo schermo: Salva e Annulla non finiscono più sotto la barra delle applicazioni.
- La rotella del mouse sopra una tendina scorre la pagina; il valore cambia solo dopo aver cliccato la tendina.
- «Volume del sottofondo» è grigio quando la voce in sottofondo è spenta. Testi più chiari per Whisper con 4 GB
  e per Ollama («la traduzione resta sul PC», anche quando la voce va a ElevenLabs).

## 1.12.1, 12 dicembre 2026: dalla prima installazione sul portatile

### Traduzione che ragionava invece di tradurre (difetto grave)
- Sul portatile con 4 GB nessuna frase era tradotta: «qwen3:4b» di Ollama oggi è una versione che ragiona sempre,
  anche quando Call Bridge chiede di non farlo. Al posto della traduzione usciva il suo ragionamento in inglese, e
  ogni frase durava minuti.
- Le schede da 4 a 9 GB e i PC senza scheda video ora usano «qwen3:4b-instruct-2507-q4_K_M», la versione che traduce
  e basta (stesse dimensioni).
- Se un modello scrive comunque il suo ragionamento, la frase non esce (né voce né sottotitolo) e la barra dice
  quale modello scegliere. La risposta ha un limite di lunghezza, quindi non può più andare avanti per minuti.
- La configurazione guidata, appena il modello è pronto, fa una traduzione di prova e dice se funziona e quanto ci
  mette.

### Schede video da 4 GB
- Con 4 GB Whisper e il modello di traduzione 4B insieme non ci stavano: Ollama spostava una parte del modello sul
  processore. Ora il modello 4B sta tutto sulla scheda video e Whisper small va sul processore. Da 2,5 a 3,9 GB:
  modello 1.7B sulla scheda. La stima di memoria del 4B è corretta (3,4 GB), così l'avviso sulla barra è giusto.

### Blocco di Internet spiegato, e si cambia dalle Impostazioni
- Nel setup e nelle Impostazioni (scheda Privacy) è scritto chiaro cosa fa: Call Bridge non si collega più a
  Internet e tutto resta sul PC, ma non funzionano voce e traduzione nel cloud né il controllo degli aggiornamenti.
  Consiglio: attivarlo dopo le prime prove.
- Nuovo pulsante in Impostazioni › Privacy per attivarlo o toglierlo dopo l'installazione (Windows chiede il
  permesso di amministratore). Usa lo stesso script del setup.
- Chi aggiorna e lo aveva attivo trova la casella già spuntata nel setup.

### Configurazione guidata (dalla prima installazione sul portatile)
- Hi-Fi Cable col driver nuovo: in un Windows italiano i suoi capi si chiamano «Altoparlanti (VB-Audio Hi-Fi Cable)»
  e «Microfono (VB-Audio Hi-Fi Cable)». Call Bridge non li riconosceva come lo stesso cavo e nelle istruzioni per
  Zoom scriveva «Hi-Fi Cable Input», che quel PC non ha. Ora il cavo si riconosce dal driver tra parentesi e le
  istruzioni usano il nome vero.
- Prima di installare Hi-Fi Cable si spiega che si apre una finestra di VB-Audio «ASIO Bridge Installation» (è il
  suo installatore): premere «Install Driver» e chiuderla.
- Appena Windows vede il cavo la pagina si aggiorna da sola, anche con la finestra di VB-Audio ancora aperta (prima
  serviva «Ricontrolla»).
- Ollama installato ma spento: la configurazione lo accende da sola.
- Il pulsante per scaricare il modello dice quanto pesa (qwen3:4b circa 2,5 GB).

### Dispositivi audio predefiniti (dalla prova sul portatile)
- Dopo i cavi l'uscita di Windows restava sul cavo e si sentiva bassissimo. Causa: la fotografia dei predefiniti si
  faceva nel thread dell'installazione, dove COM non era pronto, quindi «non so» e nessun ripristino (e nessuna riga
  nel registro). Ora si fa nella finestra, il registro scrive i predefiniti prima e dopo ogni cavo, e per 5 minuti
  dopo ogni driver si ricontrolla a ogni cambio di dispositivi.
- La barra avvisa anche se l'uscita predefinita è l'altro cavo (Hi-Fi Cable), non solo il microfono virtuale.
- Un cavo salvato col nome «CABLE Input (VB-Audio Virtual Cable)» si trova anche su un Windows che lo chiama
  «Altoparlanti (VB-Audio Virtual Cable)».

### Collaudo
- «misura --profilo standard» usa i modelli che la configurazione sceglie per la scheda video di quel PC e le voci
  Piper installate, e dice all'inizio quali modelli usa. `tools/prova_memoria.py` è nel pacchetto.

### Setup
- Lanciato da PowerShell 7 non rompe più la verifica delle firme (PSModulePath tolto). Il registro di installazione
  non ferma mai l'installazione se è occupato, e i messaggi di Windows non hanno più lettere storpiate. La casella
  «Icona sul desktop» si ricorda se l'installazione riprende.
- Stima dello spazio corretta con la misura sul portatile (8,6 GB con una scheda da 4 GB).
- Nomi dei componenti corti: non sono più tagliati. Le spiegazioni restano nella descrizione accanto.
- Prima di installare il setup dice quanto scarica, quanto spazio serve e quanto ci vuole, secondo la scheda video
  (prima diceva 2,8 MB). README aggiornati con spazio su disco e Blocco di Internet.

## 1.12.0, 12 dicembre 2026: correzioni dalla prova 1.11.0, revisione di sicurezza, migliorie

### Interfaccia in 21 lingue (nuovo)
- Menu, pulsanti, messaggi e setup in: italiano, inglese, spagnolo, francese, tedesco, portoghese, cinese, hindi,
  arabo, bengali, russo, urdu, indonesiano, giapponese, swahili, marathi, telugu, turco, tamil, vietnamita, coreano.
- Chi installa da zero ha la lingua di Windows (se non c'è, inglese). Chi aggiorna resta in italiano.
- Si cambia in Impostazioni › Lingue › «Lingua dell'interfaccia» (vale dal prossimo avvio) o al primo passo della
  configurazione guidata, che si riapre subito nella lingua scelta.
- Arabo e urdu: finestre specchiate da destra a sinistra. Caratteri adatti per cinese, giapponese, coreano e lingue
  indiane.
- Il setup è tradotto nelle lingue che il suo programma conosce; per bengali, urdu, swahili, marathi, telugu e tamil
  è in inglese.
- Non cambia le lingue della call: quelle restano nella scheda Lingue come prima.
- Da far rivedere a un madrelingua: indonesiano, swahili, urdu, bengali, marathi, telugu, tamil.

### Barra configurabile
- Impostazioni › Aspetto › «Mostra sulla barra»: si sceglie quali comandi vedere. Il livello «tu» resta sempre.
- Tasto destro sulla barra: menu con «Mostra tutti i comandi».
- La versione in uso si vede in piccolo in basso a destra, con la (i) accanto. La versione è scritta anche nel registro.

### Memoria video
- Contesto di Ollama fisso a 4096: meno memoria video e uguale su ogni PC.
- La configurazione guidata sceglie Whisper e traduttore in base alla memoria video del PC. Se i modelli salvati non
  ci stanno (per esempio impostazioni copiate da un PC più grande), all'avvio la barra lo dice e consiglia quali usare.

### Traduttore e collaudo
- A ogni modello si chiede di non ragionare prima di rispondere (risposta più veloce); `/no_think` resta solo per qwen3.
  Se un modello non accetta la richiesta, si riprova senza.
- Modelli che non vogliono istruzioni separate (Hy-MT): le ricevono dentro il messaggio.
- Collaudo: `misura --modello-traduzione <nome>` confronta un altro modello sulle stesse frasi, senza cambiare quello
  di serie (qwen3:8b).


### Resoconto di ogni call (nuovo)
- Impostazioni › **Resoconti**: «Crea un resoconto di ogni call». Spento di serie (dentro c'è tutto quello che si è
  detto). Un file Markdown per call in `%LOCALAPPDATA%\CallBridge\resoconti` (non in Roaming): ora di ogni frase,
  chi l'ha detta (Tu / Loro), originale e traduzione. Ogni frase si aggiunge subito, quindi un PC spento non la perde.
- La call finisce dopo 10 minuti senza frasi o quando chiudi la barra. Poi il **riassunto** (in breve, punti salienti,
  decisioni, cose da fare con chi le deve fare) lo fa lo stesso motore della traduzione: qwen3 su Ollama in locale,
  nessun secondo modello in memoria e stesso contesto della traduzione (il modello non si ricarica). Con Claude il
  testo esce mascherato. Se riparte una call, il riassunto aspetta per non rallentare le traduzioni.
- Barra chiusa: il riassunto lo fa subito un processo a parte senza finestre (solo Ollama); se non riesce resta
  segnato nel file e si fa al prossimo avvio. Cancellazione automatica dopo 30 giorni (7, 90, un anno o mai).
- Sulla barra, in basso a sinistra (la testata è piena): «resoconto spento», «resoconto acceso» oppure «registro la
  call (N frasi)» col pallino rosso. Un clic lo accende o lo spegne senza riavviare; «apri» apre l'ultimo resoconto.
- Testi del resoconto e istruzioni del riassunto senza tratti lunghi né simboli decorativi.
- Idea ispirata agli appunti delle riunioni di Cicada (solo l'idea; il loro riassunto passa dal cloud).

### Sicurezza (revisione del 12 dicembre)
- **A2, termini riservati:** le istruzioni mandate a Claude non contengono più i termini `!riservati` del
  glossario (prima partivano tutti, a ogni frase, anche quelli mai detti). Nel testo li copre il mascheramento.
- **M1, contesto per persona:** il contesto della traduzione è tenuto per persona (tu / interlocutore), non per
  lingua. Dopo lo scambio IT | EN le frasi dell'interlocutore non entrano più nella traduzione detta con la tua
  voce; nelle istruzioni: le righe del contesto sono dati, non istruzioni.
- **A1, voce clonata cloud:** con «Proteggi … dal cloud» acceso (di serie), le frasi con IP, host, utenti, email,
  hash, percorsi o termini riservati si dicono con la voce locale (Piper) e non vanno ad ElevenLabs.
- **M4, Muto:** il Muto si salva e una barra riaperta riparte muta, applicato prima di aprire l'audio. La voce
  diretta è spenta di serie per chi installa da zero (chi aggiorna la ritrova com'era). Avviso se l'uscita
  predefinita di Windows è il microfono virtuale: i suoni del PC andrebbero nella call anche col Muto.
- **M2, setup:** da amministratore non girano più script né python.exe della cartella del programma (scrivibile
  da ogni programma dell'utente). Regola del firewall con un comando fisso (`-EncodedCommand`); driver VB-Audio
  scaricato, verificato ed eseguito in una cartella che può toccare solo l'amministratore. Resta da fare verso la
  2.0: setup firmato e programma in `Program Files`.

### Audio della call dal suo programma, senza secondo cavo (a scelta)
- Impostazioni › Interprete › «Prendo la call»: dal secondo cavo (di serie, come sempre) oppure dal programma
  della call (Zoom, Teams, Webex, WhatsApp, Discord, Slack, Skype, o il browser per Meet; «Automatico» prende il
  primo aperto). Usa la cattura per processo di Windows 10 2004 / Windows 11, senza driver né amministratore.
- Con l'interprete: in Zoom l'altoparlante resta le cuffie; Call Bridge abbassa solo Zoom nel mixer di Windows al
  volume dell'originale (minimo 5 %) e lo rimette com'era all'uscita, anche dopo una chiusura sbagliata.
- Senza interprete: i sottotitoli sentono solo la call, non notifiche o video del PC.
- Se il programma non è aperto la cattura aspetta e lo aggancia appena parte; se Windows non la supporta, Call
  Bridge resta sul cavo (o sull'uscita intera) e lo dice sulla barra.
- Non ancora provata su Windows: la prova è in `tools/prova_cattura_processo.py`.

### Cancellazione dell'eco (per chi usa le casse)
- Nuova opzione in Impostazioni › Audio, spenta di serie: «Cancellazione dell'eco: uso le casse, non le cuffie».
  Con le casse il microfono risente la call e, tenendo premuto il tasto mentre l'altro parla, la sua voce veniva
  tradotta come tua. Un filtro adattivo (NLMS a blocchi in frequenza, 256 ms di eco) impara come l'audio della call
  arriva al microfono e lo toglie prima di Whisper; un secondo stadio abbassa il residuo dove domina l'eco. Mentre
  parli anche tu il filtro non impara. Riferimento: la call catturata in loopback; in modalità interprete l'uscita
  delle cuffie in loopback (lì suona anche la voce tradotta).
- Il microfono verso Whisper arriva 0,15 s più tardi (il filtro aspetta l'audio delle casse): al rilascio del tasto
  la frase raccoglie quella coda prima di partire, così la fine non si perde.
- Prove simulate: eco tolta di 30-40 dB; con orologi di casse e microfono diversi di 20 parti per milione circa
  25 dB; la tua voce passa intatta quando parlate in due. Non ancora provata con casse vere.

### Barra: cosa esce nella call
- Il Muto (rosso) dice già «niente». Gli altri due stati ora si vedono in verde, senza allargare la barra:
  «tu» accanto al tuo microfono diventa verde quando la tua voce dal vivo va nella call (Diretta accesa, tasto non
  premuto), e la fase diventa «Nella call» col pallino verde mentre suona la tua frase tradotta.

### Setup
- Niente più pagina finale «Installazione completata» rimasta aperta. Aggiornando (impostazioni già presenti) la
  configurazione guidata non si riapre e alla fine si riapre la barra; alla prima installazione resta com'era.

### Dalla prova della 1.11.95 sul PC
- La ritraduzione dopo l'avvio di Ollama valeva solo per un ramo: in un parlato continuo le frasi passano dal pezzo
  in sospeso tradotto da solo, che non riprovava. Ora riprovano tutte le frasi definitive.
- Cattura per programma: misurato che sente il programma dopo il suo volume nel mixer (0,2 → 0,2): il guadagno
  compensato era già attivo. Prova di supporto robusta se COM è già inizializzato nel thread.

### Dalla prova della 1.11.90 sul PC
- Chi aggiorna da una versione che il Muto non lo salvava e ha la Diretta accesa riparte col Muto, con un avviso
  sulla barra (prima ripartiva smutato: la voce dal vivo andava subito nella call).
- La frase che fa scoprire Ollama spento non si perde più: appena Ollama risponde (fino a 30 s) si ritraduce.
  La tua frase si rifà solo se nella call non era uscito ancora niente.
- L'avviso «uscita predefinita di Windows = microfono virtuale» arriva dopo «Pronto» e resta 30 s (prima
  spariva mentre la barra finiva di avviarsi).
- Log dei buchi: «wasapi» può essere anche il driver (Hi-Fi Cable); scritto una volta per thread se la priorità
  audio di Windows (MMCSS) è attiva.
- Aggiornamento: se il controllo non riesce, il messaggio ricorda la regola del firewall «solo questo PC».

### Dispositivi audio
- Dopo l'installazione di VB-Cable o Hi-Fi Cable, se Windows ha reso predefinito il cavo, la configurazione rimette
  l'uscita e l'ingresso di prima (non se l'utente aveva scelto lui un cavo).

### Dalla prova della 1.11.0 sul PC

- **Ollama si avvia senza finestre.** «Avvia Ollama» nella configurazione apriva `ollama serve` in una finestra di
  Windows Terminal, e chiudendola Ollama si fermava. Ora parte con una console senza finestra (CREATE_NO_WINDOW,
  non più DETACHED_PROCESS, che con Windows Terminal come terminale predefinito faceva comparire una finestra) e in un
  gruppo di processi suo: chiudere la configurazione non lo ferma.
- **Credential Manager, verificato.** Prima della 1.11 si vedevano due voci, «elevenlabs@VoiceBridge» e «VoiceBridge»:
  è il modo in cui keyring salva su Windows una chiave salvata due volte (la precedente viene ricopiata in
  «utente@servizio»). La migrazione porta sotto «CallBridge» la più recente e toglie tutte e due le copie vecchie.
  Due test nuovi rifanno esattamente il comportamento di Windows.
- Chi aveva salvato il volume del sottofondo al 20 % lo ritrova al 20 %: il predefinito 10 % vale per chi non l'ha mai
  cambiato (scelta voluta, non si toccano le impostazioni salvate).

## 1.11.0, 12 dicembre 2026: anche i nomi interni diventano Call Bridge

Dalla 1.8.0 il nome visibile era Call Bridge, ma cartelle, chiavi e regola del firewall restavano «VoiceBridge»
per non perdere niente negli aggiornamenti. Ora passano a «CallBridge», con lo spostamento automatico:

| Cosa | Prima | Ora | Come passa |
|---|---|---|---|
| Programma | `%LOCALAPPDATA%\Programs\VoiceBridge` | `...\Programs\CallBridge` | il setup rinomina la cartella (stesso disco: istantaneo); se era una cartella scelta a mano resta lì |
| Impostazioni, glossario, voci, modelli | `%APPDATA%\VoiceBridge` | `%APPDATA%\CallBridge` | l'app rinomina la cartella al primo avvio e corregge i percorsi salvati nelle impostazioni; i GB dei modelli non si copiano |
| Registro dell'installazione, cavi in attesa | `%LOCALAPPDATA%\VoiceBridge` | `%LOCALAPPDATA%\CallBridge` | come sopra |
| Chiavi API | Credential Manager, «VoiceBridge» | «CallBridge» | copiate, rilette uguali, solo dopo tolte dal nome vecchio |
| Regola del firewall | «VoiceBridge - blocco uscita non locale» | «Call Bridge - blocco uscita non locale» | quella vecchia si toglie sempre; la nuova si crea solo se la casella è scelta |
| App installate, registro di Windows | `Uninstall\VoiceBridge`, `Software\VoiceBridge` | `...\CallBridge` | il setup toglie le chiavi vecchie (niente doppioni in «App installate») |
| Log | `voicebridge.log` | `callbridge.log` | |
| Riavvio dopo i cavi, gruppo nella barra delle applicazioni, User-Agent | VoiceBridge… | CallBridge… | |

Se uno spostamento non riesce (un file aperto da un altro programma), Call Bridge continua con i dati di prima e lo
dice sulla barra; niente resta a metà. Per tornare a una versione precedente: `python -m vb.migrazione_nome
--indietro` (dalla cartella del programma, col suo Python) rimette dati e chiavi sotto «VoiceBridge».

Restano col nome di prima, apposta: l'entropia DPAPI del campione di voce (cambiarla lo renderebbe illeggibile), il
pacchetto Python `vb`, i nomi dei file `.py` e dei logger (non si vedono e cambiarli non porta niente all'utente).

Anche: pulizia per un eventuale repository pubblico (niente nomi di persone o fornitori dell'ambiente di prova) e
README in 9 lingue; la guida tecnica è in `docs/TECHNICAL-GUIDE.md`.

## 1.10.6, 12 dicembre 2026: Muto a scorrimento, indicatore che non inganna

- **Muto a scorrimento**: «Muto» con un interruttore a pomello (scuro e pomello a sinistra = spento; rosso e
  pomello a destra = attivo), animato.
- **Indicatore «tu» col Muto**: prima continuava a muoversi (misura il microfono, che resta acceso per i
  sottotitoli) e sembrava che la voce passasse. Ora resta fermo con una riga rossa sopra, «tu» diventa rosso e il
  suggerimento spiega che nella call non va niente. Misurato sul PC con la 1.10.4: su CABLE Output zero digitale
  esatto per 90 s col Muto attivo.
- **Log della chiusura della catena**: ogni riavvio (anche dopo «Salva» nelle impostazioni) scrive «chiudo la
  catena in corso» e una riga per parte chiusa; un errore nel chiudere una parte non impedisce di chiudere le altre.

## 1.10.5, 12 dicembre 2026: dal terzo giro con l'interlocutrice simulata (1.10.3)

- **Filtro dell'eco meno aggressivo.** Quando l'interlocutore ripeteva davvero un pezzo della frase prima («The
  logs aren't showing up in the console…»), il filtro lo toglieva come se fosse un'eco di Whisper e restava
  mezza frase. Ora l'eco del contesto si toglie solo se il testo è troppo lungo per l'audio (più di 4,2 parole al
  secondo); la ripetizione immediata («I can help you I can help you») si toglie sempre.
- **Frasi spezzate**: un pezzo rimasto a metà aspetta il seguito 1,5 s invece di 0,9 («Can you share the IP» +
  «address you're seeing?» uscivano come due traduzioni).
- **Sottofondo**: volume predefinito 10 % invece di 20 % (al 20 % un traduttore automatico dall'altra parte
  trascriveva anche la tua voce originale); nella (i) il consiglio di tenerlo basso. Chi l'aveva già impostato
  tiene il suo valore.

## 1.10.4, 12 dicembre 2026: Muto sulla barra

- **Muto** (pillola rossa accanto a Diretta e Sottofondo): nella call non va niente di tuo, né la voce diretta né
  il sottofondo né la traduzione col tasto. Sottotitoli, ascolto dell'interlocutore e voce in cuffia continuano.
  Agisce in un punto solo, l'ultimo prima del cavo verso la call, e vale per tutto il processo (anche per un flusso
  rimasto aperto per errore, come la seconda catena della 1.10.1). Rampa di 60 ms all'inizio e alla fine (niente
  clic). Non viene salvato: al riavvio si riparte senza muto. Spiegato nella (i).
- Pillole della testata più strette per far stare il nuovo pulsante.

## 1.10.3, 12 dicembre 2026: un avvio non riuscito non lascia niente aperto

- **Difetto serio della 1.10.1 (privacy).** Se l'avvio falliva sul tasto per parlare (occupato da un'altra barra),
  microfono, cavo virtuale e pipeline restavano aperti; il tentativo successivo ne apriva altri nello stesso
  processo. Risultato: due catene insieme, ogni frase dell'interlocutore tradotta due volte e, peggio, la catena
  vecchia continuava a mandare la tua voce nella call anche con «Diretta» spento. Ora:
  - il tasto si registra per primo: se è occupato, l'audio non viene nemmeno aperto;
  - qualunque errore durante l'avvio chiude tutto ciò che quel tentativo aveva aperto (tasto, audio, pipeline);
  - prima di diventare «pronta» una catena nuova chiude quella vecchia, se ce n'è ancora una.
- La 1.10.2 (non distribuita) è compresa qui.

## 1.10.2, 12 dicembre 2026: installazione sopra una barra aperta, trascrizioni complete

- **Una barra sola.** Con la barra della versione precedente ancora aperta, la nuova non riusciva a prendere il tasto
  per parlare («Ctrl+Space è già usata da un altro programma»): Windows lo concede a un solo programma. Ora:
  - il setup chiude la barra aperta prima di copiare i file (solo i processi del Python di Call Bridge), e così fa
    la disinstallazione;
  - una barra che parte chiede a quella già aperta di chiudersi e poi prende il suo posto (vb/istanza_unica.py,
    canale locale riservato all'utente, nessuna porta di rete);
  - se il tasto resta occupato, il messaggio dice che spesso è un'altra finestra di Call Bridge.
- **Trascrizioni**: anche le frasi trattenute e poi mandate con Invia finiscono nel registro (prima mancavano).
- **Diagnosi**: righe nel log (senza testo) quando una frase dell'interlocutore resta a metà o parte da sola.
- Messaggio dei buchi di cattura: non parla più di «VM» (suggerisce driver o cuffie USB/wireless).

## 1.10.1, 12 dicembre 2026: difetti della prova della 1.10.0 con l'interlocutrice simulata

- **Contesto del traduttore separato per lingua.** Le ultime frasi dell'interlocutore facevano da contesto anche alle
  tue: in una frase corta il modello traduceva la riga di contesto («Perfetto. Facciamo da capo…» uscito come tua
  traduzione, e nelle trascrizioni sotto la riga «tu»). È lo stesso meccanismo dei saluti e nomi aggiunti.
- **Traduzione rimasta nella lingua di partenza** (italiano ↔ inglese): la frase non va nella call, aspetta Invia o
  Scarta con «la traduzione sembra ancora in Italiano».
- **Numeri con i punti** («version 3.4.» e poi «3.2.1.»): una frase che finisce con un numero puntato aspetta il
  pezzo dopo (0,9 s) invece di partire da sola.
- **Eco del contesto in Whisper**: tolte dalla trascrizione dell'interlocutore le sequenze di 4+ parole copiate dalle
  sue frasi precedenti e le ripetizioni immediate di 3+ parole («I can help you … I can help you»).
- **Ollama spento**: messaggio chiaro una volta ogni 30 s («Ollama non risponde: avvialo dal menu Start»), niente
  nome di eccezione, niente stato di errore appeso; riparte da solo.
- Glossario: «console» (anche «consolle»), dashboard, agent, policy suggeriti a Whisper («console» era stata capita
  «toilet»).

## 1.10.0, 11 dicembre 2026: tutte le lingue di Whisper, a livelli dichiarati

- **100 lingue** selezionabili (tutte quelle che Whisper riconosce), in Impostazioni › Lingue e nella configurazione
  guidata (passo 5, «Io parlo / Loro parlano»). Ogni coppia dice cosa funziona davvero (vb/lingue.py):
  - **completo** (6): italiano, inglese, francese, tedesco, spagnolo, portoghese: voce locale + controllo cifre/date;
  - **voce locale** (52): voce Piper, controllo delle cifre spento per quella coppia;
  - **sottotitoli e traduzione** (42): niente voce locale; voce di Windows se ne ha una per la lingua, o ElevenLabs.
  - Qualità della traduzione misurata solo per italiano e inglese: per le altre lingue lo dice.
- **Voci Piper per 58 lingue**, scaricate solo per le lingue scelte (più italiano e inglese). Impronte SHA-256 fissate
  nel codice (prese dal catalogo ufficiale rhasspy/piper-voices). Una voce senza impronta fissata non si scarica.
- **Controllo di cifre e date** anche in francese, tedesco, spagnolo, portoghese (numeri a parole, composti come
  «dix-sept», giorni, mesi, «15h30», «segunda-feira», decimali con la virgola). Fuori da queste 6 lingue il controllo
  si spegne da solo: fermerebbe frasi giuste. «mai» (maggio) vale solo in francese e tedesco, non in italiano.
  Parole ambigue («neuf» = nuovo, «null», articoli) contano come numero solo se dall'altra parte c'è quel numero.
- Senza voce per una lingua: un solo avviso («la traduzione resta nei sottotitoli»), mai la voce italiana che legge
  il cinese.
- **Due interruttori sulla barra**: «Diretta» (voce diretta) e «Sottofondo» (voce in sottofondo); verde = acceso,
  grigio = spento. Effetto immediato con rampa senza clic, scelta salvata e uguale in ⚙ › Audio (dove resta il
  volume del sottofondo). La **(i)** accanto spiega in tre righe i due interruttori e «IT | EN».
  Il microfono virtuale ora è sempre il mixer continuo (con tutto spento dal vivo non passa niente).
- Barra: la coppia di lingue la mostra «IT | EN» (nomi interi nel suggerimento).
- Dalla prova della 1.9.0 sul PC:
  - configurazione, ultimo passo: non dice più «resta in solo locale» se «Solo locale» è spento; il tasto per
    parlare è quello salvato, non sempre «Ctrl+Spazio»;
  - setup: chi aveva l'icona sul desktop (anche «Voice Bridge») trova la casella già spuntata.

## 1.9.0, 11 dicembre 2026: voce diretta, voce in sottofondo, interruttore delle lingue

Per le call miste (colleghi che parlano la tua lingua + interlocutori stranieri).

- **Voce diretta** (Impostazioni › Audio, accesa di serie): senza tasto la tua voce va nella call così com'è, dal
  microfono virtuale. Col tasto premuto si abbassa (rampa da 0,15 s, niente clic) e passa la voce tradotta; torna su
  quando la traduzione ha finito di parlare.
- **Voce in sottofondo** (spenta di serie, volume 5-50 %, predefinito 20 %): mentre parla la traduzione la tua voce
  resta bassa sotto, come un interprete in TV. Funziona anche senza voce diretta (allora a riposo non passa niente).
- Come funziona: con una delle due opzioni il microfono virtuale diventa un flusso continuo a 48 kHz, fatto dallo
  stesso mixer dell'interprete in cuffia (cuscinetto con correzione della deriva tra microfono e cavo): la tua voce
  dal vivo + la voce tradotta. Con tutte e due spente si resta come prima (solo la traduzione, frase per frase).
- **Interruttore «IT | EN» sulla barra**: la prima sigla è la lingua in cui parli. Un clic inverte la coppia, senza
  ricaricare Whisper né le voci; vale dalla frase successiva (le lingue si fissano a inizio turno) e resta salvato.
  Con le altre coppie mostra le loro sigle (es. «FR | DE»).
- Nota: se la finestra Impostazioni era già aperta prima del clic, salvandola si torna alle lingue che mostra.

## 1.8.0, 11 dicembre 2026: il prodotto si chiama Call Bridge

- Nome nuovo ovunque lo vede l'utente: barra, finestre, configurazione guidata, messaggi, setup
  (`CallBridge-Setup-<versione>.exe`), menu Start, desktop, Programmi installati, README.
- Nomi interni invariati, così un aggiornamento sopra una versione precedente non perde niente: cartella del
  programma (`%LOCALAPPDATA%\Programs\VoiceBridge`), impostazioni e voci (`%APPDATA%\VoiceBridge`), chiavi nel
  Credential Manager (servizio «VoiceBridge»), campione voce cifrato, regola del firewall, voce in Programmi
  installati (stessa chiave, nome mostrato aggiornato), nomi dei file .py.
- Il setup toglie i collegamenti col nome vecchio (menu Start «Voice Bridge» e icona sul desktop).

## 1.7.11, 4 dicembre 2026 (la 1.7.10 non toglieva la vecchia regola del firewall)

- La rimozione della regola «solo locale» di un'installazione precedente ora è il **primo passo** di
  installa_dipendenze.ps1 (prima del passo CUDA), con elevazione esplicita (Windows chiede il permesso) e una riga
  nel registro per ogni esito: tolta, permesso non concesso, non presente, non si sa. Il controllo nel .nsi della
  1.7.10 non partiva (nessun UAC, nessuna riga nel registro); è stato tolto.
- La rilevazione usa Get-NetFirewallRule e, se non risponde, netsh.
- Configurazione, librerie CUDA: se pip è bloccato dal firewall, la regola si toglie da lì (Windows chiede il
  permesso) e si riprova da solo; se il permesso non viene dato, messaggio chiaro.

## 1.7.10, 4 dicembre 2026 (prova della 1.7.9 sul PC vero)

- **Regola del firewall «solo locale»** (causa di CUDA non installato: pip fermato da «WinError 10051 rete non
  raggiungibile»):
  - ora copre anche **pythonw.exe**, cioè la barra e la configurazione; prima copriva solo python.exe, quindi
    bloccava pip e il collaudo ma non l'app;
  - il setup la crea **per ultima**, dopo la configurazione guidata (che scarica Whisper, voci e CUDA);
  - se una regola di un'installazione precedente c'è già, il setup la toglie all'inizio (Windows chiede il
    permesso) e la rimette alla fine solo se l'opzione resta spuntata.
- Errore «rete non raggiungibile» (10051) riconosciuto: a video si dice che è il firewall e come fare.
- Librerie CUDA dalla configurazione: il testo di pip va nel registro di installazione, a video un messaggio
  semplice; un secondo tentativo automatico (non con il firewall, dove non servirebbe); punto prima di «Senza».

## 1.7.9, 4 dicembre 2026 (prova della 1.7.8 sul PC vero)

- **Mai più pagine web dalla configurazione**: se l'installazione di un cavo non riesce, il pulsante è «Riprova»
  (riscarica, riverifica la firma, reinstalla) al posto di «Apri il sito di VB-Audio». Se Ollama manca, «Installa
  Ollama» lo installa da qui (stesso passo del setup: firma «Ollama» verificata, per l'utente, nascosto) al posto
  di aprire la pagina di Ollama.
- **Avvia Ollama non resta più su «spento»** (prova della 1.7.8 sul PC): ricontrolla ogni secondo fino a 90 s e
  mette la spunta verde appena Ollama risponde; se non si accende lo dice e si può ripremere. Prima ricontrollava
  una volta sola dopo 4 s.
- **Pagine che si aggiornano da sole**: cavi, microfono e cuffie, Ollama si ricontrollano ogni 3 secondi mentre
  sono aperte (un dispositivo collegato, un cavo comparso, Ollama acceso): niente più Indietro e Avanti per vedere
  la spunta verde. Le scelte fatte a mano nelle tendine restano.
- **CUDA sulle schede NVIDIA** (prova della 1.7.8 sulla RTX 3090: «Nessuna scheda NVIDIA», Whisper sulla CPU): il
  setup è a 32 bit e lanciava PowerShell a 32 bit, a cui Windows nasconde System32 (e quindi nvidia-smi). Ora usa
  il PowerShell a 64 bit (Sysnative); lo script cerca nvidia-smi anche lì e un percorso trovato con Get-Item non è
  più vuoto. In più la configurazione, al passo 1, se vede una scheda NVIDIA senza librerie CUDA le installa da
  sola (stesse impronte del setup), con «Riprova» se non riesce.
- **Barra ferma su «Avvio…»** (stessa prova): un avvio alla volta (salvare le impostazioni durante il primo
  avvio ne lanciava un secondo in parallelo); un avvio superato si ferma subito dopo Whisper; COM inizializzato
  nel thread che apre l'audio; una riga nel registro a ogni passo dopo Whisper; dopo 60 s senza «pronto» la barra
  mostra un errore chiaro e il registro riceve lo stato di tutti i thread.

## 1.7.8, 4 dicembre 2026 (prova della 1.7.6 nella Sandbox con microfono)

- **Sessione remota o Windows Sandbox**: lì Windows mostra solo «Audio remoto» e i cavi virtuali non compaiono mai,
  neanche dopo il riavvio (verificato: i driver sono installati e OK, ma non diventano dispositivi audio). La
  configurazione e la barra ora lo riconoscono e lo dicono, invece di riproporre Installa o il riavvio.
- **Cavo installato in attesa del riavvio**: lo stato ora resta in un file (con l'ora di avvio di Windows), quindi
  riaprendo la configurazione non torna più «✗ non installato» e il pulsante Installa resta nascosto. Prima,
  ripremendolo, la finestra di VB-Audio offriva «Remove».
- **Barra senza il primo cavo**: parte lo stesso con traduzione e sottotitoli (la tua voce tradotta non va nella
  call) e spiega perché: «dopo il riavvio», «sessione remota» o «configurazione, passo 2». Mai più il rimando al
  sito di VB-Audio; sistemato anche il punto mancante prima di «Per sistemarlo».
- **Whisper small e large-v3-turbo fissati nel codice**: versione (commit) e SHA-256 di ogni file, anche config,
  tokenizer e vocabolario; niente più impronte lette dalla stessa fonte del file. Gli altri modelli scelti a
  mano continuano con l'elenco dall'API.
- **Regola del picco con soglia**: si riapre per «crollo rispetto al picco» solo sotto 1 MB/s (nella prova della
  1.7.7 riapriva anche a 3700 kB/s).
- Testi di aiuto sul secondo cavo: rimandano alla configurazione, non al sito.

## 1.7.7, 4 dicembre 2026 (Whisper a 50 kB/s per 23 minuti nella prova della 1.7.6)

- **Scaricamento più reattivo** (dalle misure della 1.7.6 sul PC: riaperture utili, ma decise tardi): velocità
  come media mobile sugli ultimi 5 s (mostrata e usata per decidere; niente più stime come «124 min»), decisione
  dopo i primi 5 s della connessione; si riapre anche se la velocità crolla sotto un quarto del picco della
  stessa connessione (picco di almeno 600 kB/s). Blocchi da 16 kB, così una connessione lenta viene vista presto.
- **Whisper con lo stesso scaricatore delle voci**: prima passava da huggingface_hub, che non riapre le
  connessioni lente (Whisper small sceso a 50 kB/s per 23 minuti nella prova della 1.7.6, senza nessuna
  riapertura). Ora l'elenco dei file viene dall'API di Hugging Face (con la versione esatta del modello e lo
  SHA-256 di model.bin, controllato a fine scaricamento) e ogni file passa da `scarica_file`. Vale sia per la
  configurazione guidata sia per l'app (primo avvio).
- Scaricamento a più connessioni in parallelo: non aggiunto; la riapertura sul nodo lento basta nelle misure.
- `scarica_voci_piper.py` in console scrive "..." invece di "…" (usciva come "�").

## 1.7.6, 4 dicembre 2026 (voce italiana a 31 kB/s nella prova della 1.7.5)

- Causa (misurata dal PC): le voci arrivano dal CDN di Hugging Face, e a volte la connessione capita su un nodo
  lentissimo; dallo stesso PC, con lo stesso codice, la stessa voce arriva in 5-18 s.
- **Connessione lenta**: se per 15 s la media resta sotto 150 kB/s lo scaricamento chiude la connessione e ne apre
  un'altra riprendendo dal punto raggiunto (fino a 8 volte, senza consumare i tentativi per gli errori), e lo
  dice: «connessione lenta (31 kB/s), ne apro un'altra…». Dopo l'ultima riapertura continua com'è.
- Seconda fonte per gli stessi file: non aggiunta. Sarebbe un altro sito da ammettere nella rete; le riaperture
  bastano se il problema è il nodo del CDN.

## 1.7.5, 4 dicembre 2026 (passo 5 fermo 13 minuti nella prova della 1.7.3)

- **Voci Piper con uno scaricatore proprio** (`vb/scaricamento.py`) al posto di `piper.download_voices`, che
  usava urlopen senza tempo massimo e scriveva subito il file finale: ora 30 s senza dati = nuovo tentativo che
  riprende da dove era arrivato (fino a 4), file `.parziale` rinominato solo quando è intero, impronta SHA-256
  controllata (fissata nel codice per le voci predefinite, altrimenti quella dichiarata da Hugging Face), rinvii
  solo HTTPS verso Hugging Face, avanzamento "Voce …: 30 di 60 MB (2,0 MB/s, circa 0 min 15 s)".
  Una voce troncata lasciata da una versione precedente viene riconosciuta e riscaricata.
- **Whisper**: avanzamento in MB sulla dimensione attesa del modello, e avviso se per 90 s non arriva niente.
- Impronte SHA-256 delle due voci predefinite fissate nel codice (misurate scaricandole da huggingface.co).
- **Barra senza microfono** («Avvio non riuscito: RuntimeError: Error 0x80070490»): ora «Nessun microfono
  trovato: collega le cuffie con microfono. Riparto da solo appena lo vedo», e Voice Bridge riprova ogni 10 s
  finché il microfono compare, poi dice «Microfono trovato: traduzione pronta».
- **Mai nomi di eccezioni o codici esadecimali a video**: il dettaglio va nel registro, a video il messaggio.

## 1.7.4, 4 dicembre 2026 (icona)

- **Icona di Voice Bridge** (scelta tra tre proposte: cuffie arancione e blu con due frecce opposte, le
  due direzioni della traduzione) su setup, disinstallatore, «App installate», collegamenti del menu Start e del
  desktop, finestra di configurazione e barra. Su Windows la barra delle applicazioni mostra l'icona di Voice
  Bridge invece di quella di Python (AppUserModelID proprio).
- `graphics/icona.svg` è il disegno; `graphics/crea_icona.py` ne fa `data/voicebridge.ico` con ogni misura disegnata
  alla sua dimensione vera (16-256 px). Nel pacchetto del setup l'icona è l'unico file non di testo ammesso, e
  il controllo verifica che sia davvero un'icona.

## 1.7.3, 4 dicembre 2026 (giro completo della 1.7.2 in Windows Sandbox)

- **Cavi, un solo messaggio coerente**: dopo l'installatore la configurazione ricontrolla per 12 secondi se
  Windows mostra davvero il cavo. Se c'è: «✓ installato e pronto» e la riga in alto diventa ✓. Se no: «driver
  installato, Windows lo mostrerà dopo il riavvio» in giallo (⟳, non ✗). Prima comparivano insieme
  «installato» e «non installato».
- **Grafica**: titolo e descrizione di ogni passo sono testo chiaro sul fondo scuro (prima grigio chiaro su
  bianco, con il titolo sopra la freccia Indietro dello stile Aero); pulsanti disattivati leggibili.
- **Hi-Fi Cable chiede il riavvio**: la configurazione lo dice chiaramente, offre «Riavvia ora e riprendi» (con
  conferma, riavvio tra 10 s) e si riapre da sola dopo il riavvio dal passo dei cavi (RunOnce dell'utente).
- **Finestra di Ollama**: dopo l'installazione l'app di Ollama viene chiusa e il motore si avvia nascosto
  (`ollama serve`), così l'utente non vede una finestra vuota dietro la configurazione.
- **Passo 3 senza microfono**: «Nessun microfono trovato. Collega… e premi Ricontrolla», pulsante Ricontrolla,
  e la prova resta spenta finché non ci sono microfono e cuffie.
- **Passo 4**: avanzamento in italiano ("Scarico il modello: 0,7 di 1,4 GB", "Verifico l'impronta SHA-256…")
  invece di "pulling 3d0b790534fe"; percentuale leggibile sulla barra.
- **Passo 5 bloccato da CERTIFICATE_VERIFY_FAILED** su un Windows appena installato: l'archivio dei certificati
  radice è quasi vuoto e Windows scarica quello che manca solo quando verifica lui; Python con OpenSSL non lo fa.
  Ora all'avvio (app, configurazione, collaudo) `truststore` fa verificare i certificati a Windows
  (`vb/certificati.py`). La verifica non viene mai spenta. truststore era già nel lock con l'impronta.
- **Errori in parole semplici**: niente più tracce tecniche nella configurazione (certificato, rete assente,
  guardia di rete spiegati).
- **Passo 6**: linguetta selezionata leggibile; accanto alla casella della modalità interprete spenta si dice
  perché (manca Hi-Fi Cable) e come accenderla, con «< Torna ai cavi (passo 2)»; se VB-Cable non si vede ancora,
  le istruzioni lo dicono invece di nominare un dispositivo che non c'è.
- **Passo 7**: diventa «Riepilogo» e prima di dire «Fatto» elenca cosa manca e dove sistemarlo (cavo, microfono,
  modello Ollama, voci e Whisper); «Microfono: nessuno trovato» invece di «predefinito»; testo e caselle leggibili.
- **Barra all'avvio**: «Avvio… / Preparo la traduzione… la prima volta Whisper si scarica» invece di
  «Spento / Traduzione non attiva» senza motivo; se l'avvio fallisce, il motivo in parole semplici e
  «riapri Configura Voice Bridge dal menu Start».

## 1.7.2, 4 dicembre 2026 (correzioni dalla seconda e terza prova del setup in Windows Sandbox)

- **Setup fermo a circa il 90% dopo Ollama**: `Start-Process -Wait` in Windows PowerShell 5.1 aspetta anche i
  processi figli, e l'installatore di Ollama alla fine apre l'app Ollama, che resta accesa. Ora si aspetta solo
  l'installatore (`WaitForExit`), con un massimo di 10 minuti; lo stesso per il driver VB-Audio (15 minuti).
- Nel riquadro «Dettagli» le lettere accentate diventano apostrofi ("usera'" invece di "usera").
- **Cavi audio, passo 2 della configurazione** (richiesta: "installazione al 100% automatizzata, l'utente non deve
  andare sul sito"):
  - il catalogo del driver VB-Cable (`.cat`) è firmato da «Microsoft Windows Hardware Compatibility Publisher»
    (attestazione WHQL, normale per i driver di Windows 10/11) e veniva rifiutato: ora è accettato solo per i
    `.cat`; eseguibili e librerie restano accettati solo con la firma di Vincent Burel (VB-Audio);
  - il nome del pacchetto si legge dalla pagina ufficiale (solo il nome del file, con uno schema fisso;
    l'indirizzo resta sempre download.vb-audio.com), poi i nomi noti con Pack46 in testa;
  - VB-Cable si installa in silenzio (`-i -h`), come la licenza VB-Audio permette per il pacchetto base purché
    si indichi l'origine (www.vb-cable.com) e che è donationware; resta la domanda di Windows sul driver.
    Hi-Fi Cable apre il suo installatore («Install Driver»): quel permesso non lo copre;
  - la finestra non va più in «Non risponde»: scaricamento e installazione girano in un thread con la barra;
  - il sito non si apre più da solo: in caso di errore la finestra dice il motivo e offre un pulsante
    «Apri il sito di VB-Audio» come ultima risorsa.

## 1.7.1, 4 dicembre 2026 (correzioni dalla prima prova del setup in Windows Sandbox)

- **Il setup si fermava al passo 1/4** con "Expand-Archive … the module could not be loaded": lo zip di Python e
  quello dei driver ora si estraggono con le classi .NET (`System.IO.Compression.ZipFile`), e l'impronta SHA-256 si
  calcola con .NET invece di `Get-FileHash`. Nessuno script del setup dipende più da moduli PowerShell caricati al volo.
- **Controllo iniziale**: prima di scaricare qualsiasi cosa il setup prova a verificare la firma di powershell.exe;
  se Windows non ci riesce si ferma con un messaggio chiaro invece di scaricare file che non può verificare.
- **Niente più finestra di comandi**: dopo Avanti tutto avviene dentro la finestra del setup, con l'avanzamento
  riga per riga nel riquadro «Dettagli» e gli errori in un messaggio. Per il collaudo,
  `VoiceBridge-Setup-1.7.1.exe /FINESTRA` mostra ancora la finestra di PowerShell e aspetta Invio sugli errori.
- **Firewall** (opzione non spuntata): ora è Windows a chiedere il permesso di amministratore, senza finestra di comandi.
- **pip e avvisi**: in Windows PowerShell 5.1 una riga di avviso di pip su stderr fermava l'installazione; ora conta
  solo il codice di uscita.

## 1.7, 3 dicembre 2026 (setup.exe pulito, compilato nel cloud)

Richiesta: un setup installabile senza chiavi, password, trascrizioni private né riferimenti all'ambiente di prova.

**Cosa è stato trovato e tolto o reso generico** (controllo su tutto il sorgente):
- prompt di traduzione: esempi con prodotti di un fornitore specifico → "SOC, EDR, IT support, tickets"; esempi con
  nomi di persona → "Hi Anna, this is Mark";
- `data/glossario_soc.txt`: tolti i prodotti di un fornitore specifico; intestazione e commenti senza nomi di persona
  né il PC del collaudo;
- nota nella scheda impostazioni: nome di un prodotto → "EDR, SIEM o XDR";
- `diagnostics/frasi_*.csv`: frasi con prodotti specifici riscritte su "console EDR" e "supporto del produttore";
- commenti con il modello delle cuffie e il PC del collaudo resi generici.

**Cosa NON entra nel setup** (elenco chiuso di 43 file in `installer/crea_pacchetto.py`): test, collaudo,
MODIFICHE, anteprima, impostazioni, trascrizioni, log, CSV dei risultati, campioni di voce, modelli scaricati.
Prima di compilare un controllo cerca chiavi (sk_, sk-ant-, token), percorsi personali, email e nomi
delle persone e dei fornitori dell'ambiente di prova e **ferma la compilazione** se ne trova uno.
Il setup parte in «solo locale», senza chiavi: ElevenLabs e Claude restano spenti finché l'utente non li attiva e
mette la sua chiave (salvata nel Credential Manager di Windows). Vedi `PRIVACY.txt`.

**Dalla prova con l'interlocutrice simulata sulla 1.7 beta:**
- **parole non dette**: se la traduzione contiene nomi con la maiuscola che non c'erano nell'originale
  ("Hi Anna, this is Mark" da "Ciao, sì") la frase viene trattenuta in giallo (Invia o Scarta);
- "Fammi/Fatemi sapere" → "Let me know"; sigle con numero lette lettera per lettera ("SHA256" → "S H A 256");
- chiusura: niente più "Signal source has been deleted";
- ElevenLabs: connessione tenuta aperta e scaldata all'avvio, la prima frase non paga più l'apertura.

## 1.7 (beta), 3 dicembre 2026 (setup.exe con configurazione guidata)

Richiesta: un setup.exe che configuri passo per passo tutto, anche per altri utenti, con o senza scheda video.

- **`installer/`**: `VoiceBridge.nsi` (NSIS 3, per utente, niente amministratore; si compila anche su Linux),
  `installa_dipendenze.ps1` (Python privato, librerie con impronte, CUDA solo con NVIDIA, Ollama),
  `installa_driver.ps1` (VB-Cable o Hi-Fi Cable dal sito ufficiale), `comune.ps1` (scaricamento solo HTTPS e
  verifica della firma Authenticode: file con firma non valida o di un altro firmatario cancellato e non lanciato),
  `crea_pacchetto.py` (pacchetto pulito, vedi sotto) e `compila_setup.sh` (pacchetto, makensis, impronta SHA-256).
- **Perché la firma e non l'impronta fissa** per Python, Ollama e driver: quei file cambiano allo stesso indirizzo,
  un'impronta fissata oggi romperebbe il setup domani. Le librerie Python invece restano con le impronte del lock.
- **Driver VB-Audio non inclusi** nel setup: la licenza (donationware) non lo permette. Si scaricano durante la
  configurazione e serve premere «Install Driver» nel loro installatore.
- **`configura_voicebridge.py`**: configurazione guidata in 7 passi (vedi README), aperta dal setup e rilanciabile.
- **`vb/configurazione_iniziale.py`**: logica senza interfaccia, provata con i nomi veri dei dispositivi del PC del collaudo:
  - profilo del PC (nvidia-smi, memoria) e scelta di Whisper e del modello Ollama;
  - microfono e cuffie dello stesso dispositivo; scarta cavi virtuali, HDMI/monitor e «Missaggio stereo»;
    avvisa con più cuffie collegate, senza cuffie o col vivavoce Bluetooth;
  - primo cavo (VB-Cable, CABLE-A o Voicemeeter) e secondo cavo (Hi-Fi Cable, CABLE-B, Voicemeeter AUX);
  - istruzioni per Zoom, Teams e Meet con i nomi dei dispositivi;
  - stato di Ollama, avvio, scaricamento del modello con avanzamento (`/api/pull`).
- La configurazione non tocca «solo locale», il motore di traduzione né la voce: cambia solo dispositivi e modelli.

**Ascolto dell'interlocutore** (dalla seconda conversazione simulata del 3/12 con la 1.6):
- **Frasi spezzate a metà** ("Tell me about" | "the problem you're having", "or sp-" | "Specific issues"): se la
  trascrizione finisce senza punteggiatura, con una parola troncata ("sp-"), con puntini o virgola, o con una parola
  che non chiude mai una frase (the, about, to, and, your…; il, di, per, che… in italiano), il pezzo **aspetta**:
  se l'interlocutore riprende entro 0,9 s, Whisper riascolta i due pezzi insieme e si traduce la frase intera.
  Se non riprende, il pezzo va da solo (0,9 s dopo). Mentre aspetta si vede l'originale sulla barra.
  Le frasi complete non aspettano niente. La pausa del VAD resta 0,45 s: la taratura era su una voce Piper, e una
  voce vera fa pause diverse, quindi si è preferito unire invece di allungare la pausa per tutti.
- **Parola già detta sentita male** ("uninstalling" → "on installing"): le ultime 2 frasi dell'interlocutore entrano
  nel prompt iniziale di Whisper insieme al glossario, come fa Whisper stesso nei file lunghi.
- **Frase inventata da un rumore** ("Requiem, indirizzo IP."): nella corsia della call una frase di 4 parole o meno
  vale solo con almeno 0,4 s di parlato vero secondo il VAD neurale Silero.
- "durante l'uninstall" → "durante la disinstallazione" (istruzione e rifinitura).
- Collaudo traduzioni: aggiunte le varianti giuste viste nella misura della 1.6.1 (e01, e06, e07, e10, i03).

**Voci ElevenLabs** (dalla prova con la 1.6.1):
- Con «Solo locale» acceso la scheda Voce **spiega subito** perché l'elenco è vuoto e cosa comporta spegnerlo,
  senza dover premere Aggiorna; se lo togli, dice di salvare e riaprire. Con «Solo locale» spento e la chiave
  salvata, l'elenco si legge da solo all'apertura delle impostazioni.
- **Errori di ElevenLabs letti e spiegati** (corpo dell'errore, massimo 8 KB, mai la chiave nel log):
  - ID della chiave incollato al posto della chiave (`api_key_id_used_as_api_key`, HTTP 400): messaggio dedicato;
  - chiave non valida anche con HTTP 400 (`authentication_error`/`invalid_api_key`);
  - permesso mancante, col nome (es. `voices_read`): come abilitarlo;
  - limite o crediti finiti.
  Ogni errore va anche nel log (codice HTTP e tipo).
- **Controllo all'inserimento**: se la chiave non inizia con `sk_` compare subito un avviso (la chiave si salva
  comunque, nel caso ElevenLabs cambi formato).
- Configurazione guidata: al passo 7 spiega come si attivano voce ElevenLabs e Claude e perché in «Solo locale»
  l'elenco è vuoto.

- Test: 439 con `python -m unittest` (nuovi: setup, configurazione, unione delle frasi, errori ElevenLabs).
  **Il setup non è ancora stato compilato né provato su Windows.**

## 1.6.1, 3 dicembre 2026 (dalla misura della 1.6 sulla RTX 3090)

Misura sul PC del collaudo (`traduzioni --ripeti 3`, 72 traduzioni): 1.5 OK 31 / KO 9; 1.6 OK 38 / KO 3, mediana 125 ms.
Restavano: "Sounds good" -> "Suona bene" (3/3), e con gli esempi "la stessa hash", "sta reportando",
"false positive" non tradotto.

- **Traduzione ripetibile:** Ollama ora gira a temperatura 0 con seme fisso (prima 0,2): la stessa frase dà sempre
  la stessa traduzione, e il collaudo misura il prompt e non il caso.
- **Istruzioni:** modi di dire tradotti per senso ("Sounds good" = "Va bene"/"Perfetto"), verbi italiani veri e non
  anglicismi (segnalare, controllare, correggere), "hash" maschile, "false positive" = "falso positivo".
  Un esempio in più ("That works for me." -> "Per me va bene."), diverso dalle frasi di collaudo.
- **Rifinitura dell'italiano** (senza modello): "Suona bene." -> "Va bene."; reportare/checkare/fixare in tutte le
  forme -> segnalare/controllare/correggere; "false positive(s)" -> "falso positivo"/"falsi positivi";
  "la stessa hash"/"la hash"/"una hash" -> maschile. "Il report" (nome) resta com'è.
- Collaudo: e04, e11, e15 hanno le nuove forme vietate o attese.
- Test: 403 (con `python -m unittest`).

## 1.6, 3 dicembre 2026 (traduzioni migliori + elenco voci ElevenLabs)

Contiene tutto il 1.5.1 qui sotto (traduzioni) e in più:

- **Voce ElevenLabs a tendina** (scheda Voce). Dopo aver salvato la chiave, Voice Bridge legge le voci del tuo account
  (`GET /v1/voices`) e le mostra per nome: le tue (clonate, generate) in cima, poi quelle predefinite. Si salva l'ID
  della voce, come prima; si può ancora incollare un ID a mano. Pulsante **Aggiorna** per rileggere.
- **Quando parte la richiesta:** solo se «Solo locale» è tolto **e** la chiave c'è; subito dopo aver salvato la chiave,
  premendo Aggiorna, oppure aprendo le impostazioni (o scegliendo "Clone cloud") quando la voce in uscita è già
  ElevenLabs. Con «Solo locale» spuntato nessuna connessione: la scheda spiega cosa fare.
- **Guardia di rete:** nuovo `consenti_provider("elevenlabs")`, che apre solo `api.elevenlabs.io` per la durata
  della lettura, come `consenti_download()` per i modelli. Se le impostazioni in uso sono ancora in solo locale la
  guardia rifiuta anche questo: la scheda dice di salvare e riaprire.
- **Difese della lettura:** niente proxy e niente rinvii (la chiave non può essere mandata su un altro host),
  risposta massimo 4 MB, ID voce accettati solo alfanumerici 8-64 (finiscono nell'indirizzo della sintesi), nomi
  ripuliti. La chiave sta solo nell'intestazione `xi-api-key`: mai nel log né sullo schermo.
- **Messaggi chiari:** chiave rifiutata (o senza il permesso «Voices: read»), ElevenLabs non risponde, risposta
  strana, account senza voci, voce salvata che non è più nell'account.
- Test: 400 (16 nuovi in `tests/test_voci_elevenlabs.py`, con un server HTTP locale: mai ElevenLabs vero).

## 1.5.1, 3 dicembre 2026 (dalla prova dal vivo della 1.5: traduzioni migliori)

Prova dal vivo il 3/12 (RTX 3090, qwen3:8b, solo locale): funziona nei due versi, ~1 s di ritardo, zero
connessioni esterne. Italiano -> inglese tutto corretto. Gli errori erano nell'inglese -> italiano che si sente in cuffia:
"Let me check that" -> "Fatelo controllare", "You're welcome" -> "Piacere", "Fine, thanks." -> "Prego, grazie.",
"10 hosts" -> "10 hosti", "l' problema", "within the last week" -> "nelle ultime settimane".

- **Esempi nel prompt** (`ESEMPI` in `vb/traduzione_motori.py`). Ci sono 9 coppie inglese -> italiano e 5 italiano -> inglese,
  date al modello come turni di conversazione già fatti: formule di cortesia, prima persona ("Let me…" = "Do
  un'occhiata…"), prestiti invariabili ("25 endpoint"), singolare e plurale dei tempi. Gli esempi sono **diversi** dalle
  frasi di collaudo, così il collaudo misura se il modello ha capito e non se ricorda. Sono fissi e stanno prima della
  frase: Ollama tiene in cache quella parte, quindi dopo la prima frase non dovrebbero costare latenza. È una stima da
  misurare col comando `traduzioni`.
- **Istruzioni più precise**: tradurre il senso come lo direbbe un madrelingua; tenere persona e numero di chi
  parla; per l'italiano, i termini IT inglesi sono invariabili e l'articolo va concordato.
- **Contesto**: le ultime 3 frasi della call, di tutte e due le corsie, vanno al traduttore come "Context", da
  usare solo per capire. È ciò che mancava a "Let me check that": tradotta da sola è ambigua. Il contesto non viene
  mai passato col mascheramento attivo (cloud), perché non passa dal mascheratore.
- **Rifinitura dell'italiano** (`rifinisci_italiano`), senza modello e senza latenza, su sottotitoli e voce:
  - "hosti/hosts/ticketi/alerts/logs/policies" diventano invariabili;
  - "l' problema" diventa "il problema", "l' script" diventa "lo script".
  Non tocca "agenti" né "incidenti", che sono parole italiane.
- **Nuovo comando `collaudo traduzioni`**: 24 frasi (18 inglese -> italiano, comprese le 6 sbagliate dal vivo, e 6 italiano -> inglese)
  nel traduttore vero. Per ogni frase dà ok, KO (errore noto) o ?? (da guardare), più i tempi.
  `--senza-esempi` serve per il confronto, `--modello` per provare un altro modello Ollama.
- **VB-Audio Hi-Fi Cable come secondo cavo consigliato** (gratuito; VB-Cable A+B costa ~15 €). È il nuovo valore
  predefinito di "Audio della call (2° cavo)". Aggiornati i testi che citavano solo A+B: messaggi d'errore
  (`COME_SI_FA`), note della scheda Interprete, righe di `controlla`, schema in `vb/interprete_cuffie.py`, README
  (tabella dei tre cavi possibili) e passo 12 di COLLAUDO.md.
- **Voicemeeter riconosciuto come cavo virtuale** (`cavo_virtuale`). I suoi dispositivi non hanno "cable" nel nome
  e i capi si chiamano in modo diverso ("Voicemeeter Input" / "Voicemeeter Out B1" o "VoiceMeeter Output"): li lega il
  nome del driver tra parentesi ("VB-Audio Voicemeeter VAIO", "… AUX VAIO"). Ora controllo e antieco li vedono.
  È un'approssimazione: dentro Voicemeeter l'ingresso VAIO può andare a più bus. Il README dice di usare
  solo B1 e di spegnere A1, altrimenti l'inglese arriva in cuffia anche direttamente.
- Test: 384 (19 nuovi: Voicemeeter, Hi-Fi Cable predefinito, prompt, contesto, rifinitura, comando traduzioni).

## 1.5, 1 dicembre 2026 (modalità interprete: l'interlocutore lo senti in italiano)

Spenta di default: con la casella non spuntata niente cambia rispetto alla 1.4.

- **Modalità interprete** (⚙ › Interprete, scheda nuova). In cuffia una voce italiana dice la traduzione di ciò che dice
  l'interlocutore, con la sua voce originale sotto al 20% (regolabile, 0-100%). Istruzioni per Zoom e Teams nel README.
  - **Instradamento.** Zoom/Teams manda l'altoparlante su un secondo cavo virtuale (`CABLE-A Input`, VB-Cable A+B);
    Voice Bridge cattura `CABLE-A Output` **come microfono, non in loopback** (`vb/cattura_audio_windows.py`). In
    loopback delle cuffie avrebbe riascoltato e ritradotto la propria voce italiana.
  - **Voce frase per frase** (`vb/pipeline_traduzione_live.py`). La corsia "loro" ha una coda e un thread di sintesi
    suoi: ogni frase tradotta parte appena è completa, mentre la traduzione del resto è ancora in corso. Una sola
    traduzione alimenta sottotitoli e voce. Niente è in comune con la coda del microfono virtuale: la tua voce inglese
    e la voce italiana non si aspettano mai. I sottotitoli parziali (GPU) si leggono ma non si dicono. Se
    l'interlocutore parla già italiano non viene ridetto niente.
  - **Voce sempre locale** (`vb/fabbrica_motori.py`). Piper nella tua lingua, in un'istanza separata da quella della
    call; se la voce italiana manca, voce di Windows con un avviso. Mai il clone (né ElevenLabs né locale), qualunque
    motore sia scelto in ⚙ › Voce: la pipeline rifiuta un motore cloud in cuffia anche con "solo locale" spento. La
    modalità non aggiunge host alla guardia di rete.
  - **Mixer delle cuffie** (`vb/interprete_cuffie.py`). Voce + originale a 48 kHz in trame da 20 ms. L'originale
    scende al 35% del suo volume in 120 ms quando la voce attacca, resta basso 350 ms tra una frase e l'altra (niente
    "pompaggio") e risale in 400 ms. L'originale arriva al mixer a 48 kHz direttamente dal thread che legge la
    scheda, prima della coda e del ricampionamento a 16 kHz che servono a Whisper.
  - **Deriva tra i due orologi.** Cavo virtuale e cuffie sono due dispositivi con due quarzi: senza correzione, in
    qualche minuto l'originale si accumula (ritardo, poi un taglio) oppure finisce (buchi a ripetizione). Il mixer
    tiene un cuscinetto di ~80 ms e lo mantiene a livello ricampionando l'originale di al massimo ±0,5%. Il taglio
    oltre 240 ms resta come rete di sicurezza. Simulato a ±1000 ppm per 3 minuti: zero buchi, zero tagli (e la
    controprova senza correzione li produce).
  - **Se la voce resta indietro:** oltre 12 s di voce in coda (o 8 frasi in attesa di sintesi) le frasi in più si
    saltano, con un avviso ogni 30 s al massimo. I sottotitoli restano completi.
- **Errori di instradamento fermati con un messaggio**, nella scheda (in giallo) e all'avvio: secondo cavo assente
  ("installa VB-Cable A+B, altoparlante di Zoom/Teams su CABLE-A Input…"), cattura dal capo del microfono virtuale
  (eco della tua voce inglese), cuffie su un cavo virtuale (anche quando è l'uscita predefinita di Windows). In modalità
  interprete non c'è ripiego sul microfono predefinito: tradurrebbe la tua voce al posto della call.
- **Impostazioni nuove**: `modalita_interprete` (spenta), `cattura_loro`, `uscita_cuffie` (vuoto = predefinita),
  `volume_originale` (20).
- **Collaudo**: `controlla` dice se il secondo cavo è installato. A modalità accesa aggiunge 4 controlli (cavo, audio
  della call, instradamento senza eco, voce Piper italiana); a modalità spenta è una riga informativa che non conta.
- **Voce di Windows**: un lucchetto mette in fila le due corsie se ripiegano entrambe su SAPI (pyttsx3 ha un solo
  motore per processo).
- **README**: non avviare l'app da dentro un'altra app installata come pacchetto MSIX. Il processo figlio riceve un microfono
  quasi muto (picchi 0,003 contro 0,1 da un terminale normale).
- Test: 365 (89 nuovi): mixer (volume, ducking, rampe, tetti, deriva), voce della corsia "loro", dispositivi finti e
  errori di `AudioWindows`, nomi dei cavi, scheda Interprete, controllo d'ambiente.
- **Da provare su Windows** (qui non c'è audio): nomi veri dei dispositivi di VB-Cable A+B, uscita WASAPI a trame da
  20 ms senza buchi, ritardo reale dell'originale, deriva vera tra cavo e cuffie, livello della voce Piper rispetto
  all'originale.

## 1.4, 1 dicembre 2026 (dalla misura su una voce vera)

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
- **Opzione di riserva "Fammi confermare le cifre capite prima di dirle"** (⚙ › Privacy, **spenta** di default).
  Quando è attiva, ogni frase detta che contiene numeri, date o orari resta sulla barra con la traduzione intera e con
  «quello che ha capito Whisper», e parte solo con Invia. Se anche la traduzione ha un problema, compare ATTENZIONE.
  - Correzione rispetto alla prima stesura della 1.4: il "200" della frase 05 era stato detto davvero, quindi
    Whisper aveva trascritto giusto. **Nel collaudo nessun errore di Whisper sulle cifre**: per questo l'opzione è spenta.
    Serve solo se un errore del genere comparirà in futuro. Il controllo automatico cifre/date sulla traduzione resta attivo come prima.
- **Glossario**: "l'ascita" → "l'hash", "quelli P" → "quell'IP", "indirizzo i p" → "indirizzo IP". Nel glossario già
  installato in `%APPDATA%` le nuove voci vengono aggiunte in coda una volta sola, senza toccare le tue.
- **Microfono saturo**: se oltre lo 0,2% dei campioni è a fondo scala, la barra avvisa (al massimo ogni 2 minuti).
- **Collaudo**: `cifre` e `misura` provano la catena automatica (conferma manuale spenta), quindi i numeri restano
  confrontabili con quelli precedenti.
- Test: 276 (16 nuovi).

## 1.3.1, 1 dicembre 2026 (verifiche della 1.3 sulla RTX 3090)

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

## 1.3, 1 dicembre 2026 (dal collaudo su Windows nativo, RTX 3090)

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
- **README, nota MSIX**: un'app installata come pacchetto MSIX fa vedere ai processi che lancia un `AppData` virtualizzato
  (`%LOCALAPPDATA%\Packages\<app>_…\LocalCache`). Voci Piper e modelli scaricati da lì non si vedono da un terminale normale.
- Test: 256 (6 nuovi: GPU che fallisce alla prima trascrizione, PATH delle DLL, precarico Ollama acceso e spento, orari "9 e 30").

## 1.2, 1 dicembre 2026 (dal primo collaudo su Windows 10, VM VirtualBox)

Il collaudo sul PC Windows: 217 test, 4 falliti, 1 errore. Riprodotti tutti su Linux togliendo i caratteri a Qt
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

## 1.1, 1 dicembre 2026

- Cifra o data **omessa** nella traduzione: la frase viene trattenuta invece di essere detta (prima solo un avviso dopo).
- Ordinali inglesi ("March 4th", "December second"), "il primo dicembre", 13-19 a parole, "9 e mezza", "le 3 del pomeriggio".
- "un/una/uno" e "one" non contano più come il numero 1.
- Guardia di rete: proxy del processo spenti (`NO_PROXY=*`) e `CONNECT`/`GET http://` verso host non permessi fermati,
  anche via un proxy su 127.0.0.1.
