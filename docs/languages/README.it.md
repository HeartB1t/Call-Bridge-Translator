# Call Bridge Translator

[English](../../README.md) · **Italiano** · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md) · [Português](README.pt.md) · [简体中文](README.zh-CN.md) · [日本語](README.ja.md) · [한국어](README.ko.md)

**Traduzione vocale in tempo reale per le tue call, per Windows 10 e 11.** Tu parli nella tua lingua, dall'altra parte
sentono la loro, e quello che dicono lo leggi in sottotitoli. Funziona con Zoom, Microsoft Teams, Google Meet,
WhatsApp per Windows e qualsiasi app che ti lascia scegliere il microfono. Di serie tutto gira sul tuo PC: nessun
account, nessun bot nella riunione, niente da installare dall'altra parte.

<p align="center">
  <img src="../images/barra-in-call-it.png" width="760" alt="La barra di Call Bridge Translator durante una call: la frase dell'interlocutore, la sua traduzione e la tua risposta tradotta">
</p>

<p align="center">
  <a href="https://github.com/HeartB1t/Call-Bridge-Translator/releases/latest"><b>⬇ Scarica</b></a> ·
  <a href="#installazione">Installazione</a> ·
  <a href="#impostare-zoom-teams-e-meet">Zoom / Teams / Meet</a> ·
  <a href="#privacy-e-sicurezza">Privacy</a> ·
  <a href="https://ko-fi.com/heartb1t">☕ Offri un caffè allo sviluppatore</a>
</p>

---

> ### ⬇ Scarica e installa (Windows 10/11)
> 1. Apri l'[**ultima versione**](https://github.com/HeartB1t/Call-Bridge-Translator/releases/latest) e scarica
>    **`CallBridgeTranslator-Setup-<versione>.exe`** (sotto *Assets*).
> 2. **Fai doppio clic** e segui il setup guidato: installa e configura tutto (dettagli in
>    [Installazione](#installazione)).
>
> Non serve scaricare il codice sorgente: i file di questo repository sono quelli da cui si crea il setup.

## A cosa serve

Call Bridge Translator è per chi deve lavorare in una lingua che non è la sua: chiamate di supporto, riunioni con colleghi
stranieri, colloqui, call miste in cui qualcuno parla la tua lingua e qualcuno no.

- **Tu leggi loro.** Quello che dicono compare, tradotto, su una piccola barra che resta sopra le altre finestre.
- **Loro sentono te.** Tieni premuto un tasto, parli nella tua lingua, lo rilasci: nella call si sente la
  traduzione con una voce naturale, attraverso un microfono virtuale.
- **Per gli altri non cambia niente.** Per l'app della call Call Bridge Translator è solo un microfono. Nessuno deve
  installare qualcosa o accettare un bot.

## Come funziona

<p align="center">
  <img src="../images/come-funziona-it.svg" width="900" alt="Schema: l'audio della call va a Whisper, poi al traduttore, poi alla barra dei sottotitoli; il tuo microfono va a Whisper, al traduttore, alla voce Piper e al microfono virtuale">
</p>

Le corsie sono due e indipendenti, e lavorano una frase alla volta: le prime parole arrivano senza aspettare la
fine di un intervento lungo.

| Passo | Cosa succede | Dove |
|---|---|---|
| **Ascolto** | Call Bridge Translator cattura l'audio della call (quello che senti in cuffia). | sul tuo PC |
| **Riconoscimento** | [Whisper](https://github.com/SYSTRAN/faster-whisper) trasforma la voce in testo, in 100 lingue. | sul tuo PC (scheda NVIDIA se c'è) |
| **Traduzione** | Un modello linguistico in [Ollama](https://ollama.com) traduce la frase. | sul tuo PC |
| **Controlli** | Numeri, date e orari vengono confrontati tra originale e traduzione. Se non tornano, la frase aspetta il tuo OK. | sul tuo PC |
| **Voce** | [Piper](https://github.com/rhasspy/piper) dice la tua frase tradotta nel microfono virtuale [VB-CABLE](https://vb-audio.com/Cable/), che scegli nell'app della call. | sul tuo PC |

**Interruttori sulla barra** (ognuno spiegato dal pulsante (i)):

| Interruttore | Cosa fa |
|---|---|
| **IT \| EN** | Inverte le due lingue con un clic (mostra la coppia che hai scelto). |
| **Muto** | Nella call non va niente di tuo; i sottotitoli continuano. |
| **Diretta** | Senza tasto la tua voce vera va nella call, per chi parla la tua lingua. |
| **Sottofondo** | La tua voce vera resta bassa sotto la traduzione. |
| **Interprete** (Impostazioni) | La traduzione la *senti* anche in cuffia, con la voce originale bassa sotto. |

<p align="center">
  <img src="../images/barra-cifre-da-controllare-it.png" width="760" alt="Una frase trattenuta perché l'orario nella traduzione non torna con l'originale, con i pulsanti Invia e Scarta">
  <br><sub>Una frase con i numeri che non tornano resta sulla barra finché non scegli <b>Invia</b> o <b>Scarta</b>.</sub>
</p>

## Requisiti

| | Minimo | Consigliato |
|---|---|---|
| Sistema | Windows 10 o 11 a 64 bit | Windows 11 |
| Scheda video | nessuna (gira sul processore, 2-4 s a frase) | NVIDIA da 8 GB o più (circa 1 s a frase) |
| Memoria | sotto 16 GB funziona, con un modello più piccolo | 16 GB o più |
| Disco | circa 7 GB | 12-13 GB con una scheda da 10 GB o più |
| Audio | **cuffie** (un altoparlante rimanderebbe la traduzione nella call) | cuffie con un buon microfono |
| Internet | solo durante l'installazione (6-11 GB, 20-35 minuti a 50 Mbit/s) | |

Il setup legge scheda video e memoria e sceglie i modelli adatti. Prima di scaricare ti dice quanto spazio serve.

## Installazione

1. **Scarica** `CallBridgeTranslator-Setup-<versione>.exe` dalla pagina [Releases](https://github.com/HeartB1t/Call-Bridge-Translator/releases).
   Accanto c'è la sua impronta SHA-256, se vuoi controllare il file.
2. **Lancialo.** Non servono i permessi di amministratore (li chiede solo il driver audio). Il setup non è ancora
   firmato digitalmente, quindi Windows SmartScreen può mostrare una finestra blu: scegli *Ulteriori informazioni*
   › *Esegui comunque*.
3. Il setup installa, ognuno verificato con un'impronta fissata o una firma digitale: un Python privato, le
   librerie, le librerie NVIDIA (solo se hai una scheda NVIDIA), Ollama e il driver VB-CABLE.
4. Si apre la **configurazione guidata**, con la scelta già fatta a ogni passo:

   | Passo | Cosa fa |
   |---|---|
   | 1. Il tuo PC | legge scheda video e memoria, sceglie i modelli |
   | 2. Cavi virtuali | controlla VB-CABLE e lo installa se manca |
   | 3. Microfono e cuffie | sceglie le tue cuffie vere e ti fa riascoltare per 3 secondi |
   | 4. Traduzione | avvia Ollama e scarica il modello di traduzione |
   | 5. Voci e riconoscimento | scarica le voci Piper e Whisper |
   | 6. Zoom, Teams, Meet | ti dice cosa scegliere nell'app della call, coi nomi veri dei dispositivi del tuo PC |
   | 7. Fatto | salva e avvia la barra, in modalità «solo locale» |

La rilanci quando vuoi dal menu Start: **Configura Call Bridge Translator**.

## Impostare Zoom, Teams e Meet

Nell'app della call cambi **solo il microfono**: scegli quello il cui nome finisce con **(VB-Audio Virtual Cable)**,
per esempio `CABLE Output (VB-Audio Virtual Cable)` (la prima parola cambia con la lingua di Windows).
L'altoparlante restano le tue cuffie. Il passo 6 della configurazione guidata mostra i nomi esatti sul tuo PC.

| App | Dove |
|---|---|
| Zoom | Impostazioni › Audio › Microfono |
| Microsoft Teams | Impostazioni › Dispositivi › Microfono |
| Google Meet | Impostazioni (⋮) › Audio › Microfono, nel browser |
| WhatsApp per Windows e altre app | impostazioni audio o dei dispositivi › Microfono |

Il tasto per parlare di serie è **Ctrl+Spazio** (Impostazioni › Audio). Evita la barra spaziatrice da sola: in Zoom
riattiva il microfono. Per la **modalità interprete** l'*altoparlante* dell'app diventa il secondo cavo, quello che
finisce con **(VB-Audio Hi-Fi Cable)**, e Call Bridge Translator ti suona tutto in cuffia: lo spiegano la configurazione
guidata e la [guida tecnica](../TECHNICAL-GUIDE.md#modalità-interprete).

## La prima call

1. Avvia Call Bridge Translator dall'icona sul desktop. La barra dice **Pronto** quando i modelli sono caricati (la prima
   volta scarica Whisper: qualche minuto).
2. Scegli la tua lingua e la loro in Impostazioni › Lingue, oppure inverti con il pulsante **IT | EN** sulla barra.
3. Quando parlano, leggi il sottotitolo. Quando vuoi rispondere, tieni premuto **Ctrl+Spazio**, parla, rilascia.
4. Occhio alle frasi gialle: aspettano il tuo **Invia** perché un numero o una data non tornavano.

<table>
  <tr>
    <td><img src="../images/impostazioni-lingue-it.png" width="420" alt="Impostazioni, scheda Lingue"></td>
    <td><img src="../images/impostazioni-motori-it.png" width="420" alt="Impostazioni, scheda Motori"></td>
  </tr>
  <tr>
    <td align="center"><sub>Lingue: la tua, la loro, tipo di call, lingua dell'interfaccia.</sub></td>
    <td align="center"><sub>Motori: riconoscimento, modello di traduzione, glossario dei tuoi termini.</sub></td>
  </tr>
</table>

## Lingue

- **Nelle call:** tutte le 100 lingue riconosciute da Whisper. Livello completo (voce locale e controllo di
  numeri e date) per italiano, inglese, francese, tedesco, spagnolo e portoghese; voce locale per altre 51;
  sottotitoli e traduzione per le altre. La qualità della traduzione è stata misurata per italiano, inglese,
  francese, tedesco e spagnolo (almeno 9 frasi corrette su 10, numeri e date compresi). Le altre lingue sono
  segnate **sperimentali**: controlla le frasi, soprattutto numeri e date.
- **Interfaccia:** menu e messaggi in 200 lingue (Impostazioni › Lingue). L'italiano è l'originale; le altre sono
  tradotte con l'intelligenza artificiale e nessuna è ancora stata rivista da un madrelingua. Elenco completo:
  [docs/INTERFACE-LANGUAGES.md](../INTERFACE-LANGUAGES.md).

## Modelli

Call Bridge Translator propone il modello di traduzione adatto al tuo PC. In Impostazioni › Motori › **Altri modelli…** vedi
gli altri che sa verificare (da 4B a 30B), quanto spazio occupano e se la tua scheda video li regge. **Scarica e
prova** scarica un modello, controlla la sua impronta ufficiale e traduce una frase di prova col tempo impiegato.
Il modello in uso cambia solo quando premi Salva.

## Privacy e sicurezza

<p align="center">
  <img src="../images/impostazioni-privacy-it.png" width="520" alt="Impostazioni, scheda Privacy">
</p>

- **Solo locale, di serie.** Voce, testo e traduzione restano sul tuo PC. Non esce niente finché non togli tu
  *Solo locale* e scegli un servizio cloud con la tua chiave: Claude, OpenAI, DeepL o Google per la traduzione,
  ElevenLabs per la voce.
- **Mascheramento.** Con un traduttore cloud, indirizzi IP, nomi di host, utenti, email, hash e percorsi vengono
  sostituiti prima dell'invio e rimessi dopo. Se un dato si perde nella traduzione, la barra te lo dice.
  I termini che nel glossario segni come riservati (iniziano con `!`) non vanno mai al cloud.
- **La voce ElevenLabs riceve il testo in chiaro**, perché deve pronunciare i valori veri. Non usarla in call con
  dati riservati.
- **Le chiavi** stanno nel Gestore credenziali di Windows, mai in un file.
- **Di serie non si registra niente.** Trascrizioni e resoconti delle call sono spenti; se accendi i resoconti,
  restano sul tuo PC e si cancellano dopo i giorni che scegli. Il log contiene stati ed errori, mai quello che è
  stato detto.
- **Nascosta nelle condivisioni.** La barra non compare nella condivisione dello schermo né nelle registrazioni
  (si può cambiare).
- **Scaricamenti verificati.** Modelli, voci, installatori e aggiornamenti vengono accettati solo con la loro
  impronta SHA-256 fissata o una firma digitale valida. Gli aggiornamenti si cercano solo quando premi il pulsante.
- **Blocco di Internet** (facoltativo). Windows non lascia più collegare Call Bridge Translator a Internet: tutto resta sul
  PC. Attivalo dopo l'installazione e le prime prove.

Cosa contiene il setup, cosa scarica e dove salva i dati: [PRIVACY.txt](../../PRIVACY.txt).

## Limiti

- Solo Windows (Windows 10 e 11). Ti serve su Linux o macOS? [Apri una segnalazione](https://github.com/HeartB1t/Call-Bridge-Translator/issues/new) e diccelo: se lo chiedono in tanti, se ne riparla.
- Riconoscimento vocale e traduzione automatica sbagliano: controlla sempre quello che conta.
- Circa un secondo di ritardo a frase con una buona scheda NVIDIA; di più senza.
- La modalità interprete richiede un secondo cavo virtuale (Hi-Fi Cable), da installare a mano.
- L'uso aziendale di VB-CABLE richiede una licenza di VB-Audio.

## Sostieni il progetto

Call Bridge Translator è gratuito. Se ti è utile, puoi
**[offrire un caffè allo sviluppatore su Ko-fi](https://ko-fi.com/heartb1t)** ☕. Lo stesso link è nelle
Impostazioni e nel menu del tasto destro della barra.

## Riconoscimenti

- Riconoscimento vocale: [faster-whisper](https://github.com/SYSTRAN/faster-whisper) con i modelli Whisper di OpenAI.
- Traduzione: [Ollama](https://ollama.com) con modelli aperti (Qwen, Gemma e altri); facoltativi Claude, OpenAI,
  DeepL o Google con la tua chiave.
- Voci: [Piper](https://github.com/rhasspy/piper) e le sue voci; facoltativa ElevenLabs.
- Interfaccia: [Qt for Python (PySide6)](https://doc.qt.io/qtforpython/).
- Microfono virtuale: VB-CABLE di VB-Audio Software ([vb-cable.com](https://vb-cable.com)). VB-CABLE is a
  donationware, all participations are welcome.

## Altro

- Guida tecnica, installazione a mano e modalità interprete: [docs/TECHNICAL-GUIDE.md](../TECHNICAL-GUIDE.md)
- Note di versione: [CHANGELOG.md](../../CHANGELOG.md)
- Licenza: [GPL-3.0 o successiva](../../LICENSE), software libero. Voci, modelli e altri componenti hanno le loro licenze: [docs/THIRD-PARTY-NOTICES.md](../THIRD-PARTY-NOTICES.md) (in inglese).
