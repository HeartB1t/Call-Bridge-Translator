# Call Bridge

[English](README.md) · **Italiano** · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md) · [Português](README.pt.md) · [简体中文](README.zh-CN.md) · [日本語](README.ja.md) · [한국어](README.ko.md)

Traduzione in tempo reale delle videochiamate (Zoom, Teams, Meet, WhatsApp per Windows). Tu parli nella tua
lingua, dall'altra parte sentono la loro. Di serie tutto gira sul tuo PC.

## A cosa serve

Call Bridge è per chi deve lavorare in una lingua che non è la sua: chiamate di supporto, riunioni con colleghi
stranieri, call miste in cui qualcuno parla la tua lingua e qualcuno no. Non entra nella riunione come un bot e
non chiede niente all'altra parte: per l'app della call è solo un microfono.

## Come funziona

1. **Ascolto.** Call Bridge cattura l'audio della call e lo trascrive con Whisper. La traduzione compare come
   sottotitolo su una piccola barra che resta sopra le altre finestre.
2. **Traduzione.** Ogni frase viene tradotta da un modello linguistico che gira sul tuo PC (Ollama), una frase
   alla volta, così le prime parole arrivano senza aspettare la fine di un intervento lungo.
3. **Voce.** Tieni premuto un tasto, parli nella tua lingua, lo rilasci: la traduzione viene detta da una voce
   sintetica (Piper) dentro un microfono virtuale (VB-CABLE) che scegli nell'app della call.

Facoltativi: **modalità interprete** (la traduzione la *senti* anche in cuffia, con la voce originale bassa
sotto), **voce diretta** (senza tasto la tua voce vera va nella call, per chi parla la tua lingua), **voce in
sottofondo** (la tua voce vera resta bassa sotto la traduzione) e **Muto**. Sono tutti interruttori sulla barra,
spiegati dal pulsante (i).

## Privacy

- **Locale di serie.** Riconoscimento, traduzione e voce girano sul tuo PC. Non esce niente finché non accendi tu
  un servizio cloud (Claude per la traduzione, ElevenLabs per la voce) con la tua chiave.
- Con la traduzione Claude accesa, indirizzi IP, nomi di host, utenti, email, hash e percorsi vengono mascherati
  prima dell'invio e rimessi dopo la traduzione.
- **La voce ElevenLabs riceve il testo in chiaro**, perché deve pronunciare i valori veri. Non usarla in call con
  dati riservati.
- Le chiavi stanno nel Credential Manager di Windows. Le trascrizioni sono spente di serie. Il log contiene stati
  ed errori, mai quello che è stato detto.
- Modelli, voci e installatori scaricati vengono verificati con impronte SHA-256 fissate o firme digitali.
- **Blocco di Internet** (facoltativo, nel setup o in Impostazioni › Privacy). Se lo attivi, Windows non lascia
  più collegare Call Bridge a Internet e tutto resta sul PC. Non funzionano la voce e la traduzione nel cloud né il
  controllo degli aggiornamenti. Conviene attivarlo dopo aver finito l'installazione e le prime prove. Si toglie
  dallo stesso punto; Windows chiede il permesso di amministratore.

## Lingue

Tutte le 100 lingue che Whisper riconosce, a livelli dichiarati: **completo** (voce locale e controllo di numeri
e date) per italiano, inglese, francese, tedesco, spagnolo e portoghese; **voce locale** per altre 51;
**sottotitoli e traduzione** per le restanti. Le impostazioni dicono cosa manca per la coppia scelta. La qualità
della traduzione è misurata per italiano, inglese, francese, tedesco e spagnolo (almeno 9 frasi giuste su 10,
cifre e date comprese). Tutte le altre lingue, portoghese e cinese compresi, sono segnate **sperimentali**
negli elenchi: controlla le frasi, soprattutto giorni, cifre e date.

**Interfaccia in 200 lingue.** Menu, pulsanti e messaggi esistono in 200 lingue (Impostazioni > Lingue). 103 sono lingue che Call Bridge sa anche riconoscere nelle call (le 100 di Whisper, più cinese tradizionale di Taiwan, portoghese europeo e serbo in caratteri latini). Le altre 97 sono **solo menu**: si possono usare per l'interfaccia, ma una call in quella lingua non viene riconosciuta; nella tendina stanno in un gruppo a parte, con una nota che lo dice. L'italiano è l'originale; tutte le altre lingue sono tradotte con l'intelligenza artificiale e nessuna è ancora stata rivista da un madrelingua. 41 sono considerate affidabili; le altre 159 hanno sotto la tendina la nota *da rivedere*, e un testo non ancora tradotto esce in inglese. Elenco completo, con call sì o solo menu, direzione di scrittura, carattere di Windows e affidabilità: [docs/LINGUE-INTERFACCIA.md](docs/LINGUE-INTERFACCIA.md).

## Requisiti

- Windows 10 o 11 a 64 bit.
- Consigliata una scheda video NVIDIA (circa 1 s a frase). Senza funziona sul processore, più lento (circa 2-4 s
  a frase).
- Cuffie (con le casse la traduzione rientrerebbe nella call).
- Spazio su disco: circa 7 GB senza scheda NVIDIA, 9-10 GB con una scheda da 4-8 GB, 12-13 GB con una scheda da 10 GB
  o più. Il setup lo dice prima di scaricare.
- Connessione a Internet solo durante l'installazione: si scaricano 6-11 GB, circa 20-35 minuti a 50 Mbit/s.

## Installazione

Scarica `CallBridge-Setup-<versione>.exe` dalla pagina Releases e avvialo (non servono i diritti di
amministratore, tranne che per il driver audio). Installa un Python privato, le librerie, Ollama e il driver
VB-CABLE, poi apre una configurazione guidata passo per passo: microfono e cuffie, modello di traduzione, voci e
cosa scegliere in Zoom, Teams o Meet. Il setup non ha ancora una firma digitale, quindi Windows SmartScreen chiede
una conferma.

## Limiti

- Solo Windows.
- Traduzione automatica e riconoscimento vocale sbagliano: numeri e date vengono controllati (per le lingue di
  livello completo) e una frase dubbia aspetta il tuo OK, ma controlla sempre ciò che conta.
- La modalità interprete richiede un secondo cavo virtuale (Hi-Fi Cable), da installare a mano.
- L'uso aziendale di VB-CABLE richiede una licenza di VB-Audio (vedi sotto).

## Crediti

- Ispirato a [Cicada](https://github.com/wquguru/cicada).
- Riconoscimento vocale: [faster-whisper](https://github.com/SYSTRAN/faster-whisper) con i modelli Whisper di OpenAI.
- Traduzione: [Ollama](https://ollama.com) con i modelli Qwen; facoltativamente Claude (Anthropic).
- Voci: [Piper](https://github.com/rhasspy/piper) e le sue voci; facoltativamente ElevenLabs.
- Microfono virtuale: VB-CABLE di VB-Audio Software ([www.vb-cable.com](https://www.vb-cable.com)), donationware;
  l'uso professionale richiede una licenza di VB-Audio.

## Altro

- Guida tecnica: [docs/GUIDA-TECNICA.md](docs/GUIDA-TECNICA.md)
- Note di versione: [MODIFICHE.md](MODIFICHE.md)
- Cosa contiene il setup e dove salva i dati: [LEGGIMI-PRIVACY.txt](LEGGIMI-PRIVACY.txt)
- Licenza: non ancora scelta.
