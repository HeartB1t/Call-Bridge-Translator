# Call Bridge Translator su Linux

> **Messo da parte (dicembre 2026).** Call Bridge Translator oggi è solo per Windows. Questo lavoro resta qui e si riprende
> se chi usa Linux lo chiede con una [segnalazione](https://github.com/HeartB1t/Call-Bridge-Translator/issues/new).

Stato: **primo passo del port** (dicembre 2026). Il codice gira su Linux e i pezzi principali sono stati
provati nel cloud (vedi sotto cosa vuol dire). **Non è ancora stato provato su un PC Linux vero con una call
vera.**

## Installazione

Serve: PC a 64 bit, Python 3.12 o più recente (Ubuntu 24.04, Fedora 40, Debian 13 e successivi),
PipeWire o PulseAudio (c'è di serie su tutti i desktop), `libxcb-cursor`.

```sh
./installer/linux/installa.sh            # installa o aggiorna, solo per il tuo utente, senza sudo
./installer/linux/installa.sh --rimuovi  # toglie il programma (impostazioni e modelli restano)
```

Poi Call Bridge Translator è nel menu delle applicazioni. Il traduttore locale Ollama si installa a parte col comando
ufficiale (`curl -fsSL https://ollama.com/install.sh | sh`): l'installatore non lancia script di altri.

In Zoom, Teams o Meet:

| Dove                         | Cosa scegliere              |
|------------------------------|-----------------------------|
| Microfono                    | **Call Bridge Microphone**  |
| Altoparlante (solo interprete) | **Call Bridge Speaker**   |

## Cosa cambia rispetto a Windows, e perché

| Pezzo | Windows | Linux |
|---|---|---|
| Cavi audio virtuali | driver VB-Cable e Hi-Fi Cable, da installare come amministratore | li crea Call Bridge Translator con `pactl` (PipeWire/PulseAudio), senza driver né password: `vb/cavi_linux.py` |
| Cattura e riproduzione | WASAPI (libreria soundcard) | PulseAudio/PipeWire (stessa libreria, stesso codice) |
| Tasto per parlare | RegisterHotKey | pynput: funziona sotto **Xorg**; sotto **Wayland** no (vedi limiti) |
| Chiavi API | Credential Manager | portachiavi del desktop (GNOME Portachiavi, KWallet) tramite keyring |
| Librerie CUDA di Whisper | cartelle aggiunte al PATH | caricate a mano dal Python privato (`_precarica_librerie_cuda_linux`) |
| Dipendenze con impronte | `installer/requirements.lock` | `installer/linux/requirements-linux.lock` (stesse versioni, senza i pacchetti di Windows) |
| Impostazioni | `%APPDATA%\CallBridgeTranslator` | `~/.config/CallBridgeTranslator` |
| Programma | `C:\Users\…\Programs\CallBridgeTranslator` | `~/.local/share/CallBridgeTranslator/programma` |

**Perché i cavi su Linux sono più semplici.** Su Windows un dispositivo audio nuovo è un driver del kernel:
serve installarlo, firmarlo, riavviare. Su Linux il server audio (PipeWire) è un normale programma
dell'utente e sa creare dispositivi "finti" a richiesta. Call Bridge Translator chiede due uscite che non vanno alle
casse (*null-sink*) e due microfoni che ascoltano quelle uscite (*remap-source*). Spariscono al riavvio:
Call Bridge Translator li ricrea a ogni avvio (e l'installatore li crea subito, così Zoom li vede già).

**Perché il remap-source.** Ogni uscita ha già un "monitor" che la si può registrare, ma il suo nome lo
decide il sistema nella sua lingua ("Monitor of…", "Monitor di…") e molte app non mostrano i monitor tra i
microfoni. Il remap-source ha un nome fisso e compare come un microfono normale.

**Uscita predefinita.** Quando nasce un'uscita nuova il sistema a volte la rende predefinita e il PC smette
di suonare in cuffia (lo stesso problema dei driver VB-Audio su Windows). Call Bridge Translator fotografa uscita e
ingresso predefiniti prima di creare i cavi e li rimette com'erano.

## Limiti di oggi (prossimi passi)

1. **Wayland e tasto per parlare.** Wayland, per sicurezza, non lascia a un programma leggere la tastiera
   mentre sei in un'altra finestra. La strada giusta è il "portale" GlobalShortcuts (KDE Plasma 5.27+,
   GNOME 48+): da fare. Oggi: entrare con la sessione Xorg, oppure usare la voce diretta. La barra lo dice.
2. **Barra nascosta dalla condivisione dello schermo.** Su Windows la barra non compare negli screenshot e
   nelle condivisioni. Linux non ha un equivalente: se condividi tutto lo schermo la barra si vede.
   Consiglio: condividere solo la finestra della presentazione o del programma.
3. **Barra sempre in primo piano sotto Wayland.** Alcuni desktop (GNOME) non lo concedono ai programmi
   Wayland. Sotto Xorg funziona.
4. **Campione della voce clonata.** Su Windows è cifrato con DPAPI; su Linux la cifratura col portachiavi
   è da fare: oggi la funzione non è disponibile.
5. **Barriera di rete esterna.** Su Windows c'è anche la regola del firewall; su Linux resta solo la guardia
   dentro il processo (che blocca comunque connessioni e DNS non permessi). Una regola nftables per un solo
   programma richiede l'amministratore: da valutare.
6. **Configurazione guidata, aggiornamento automatico, cattura del solo programma della call**: sono ancora
   quelli di Windows; su Linux si usano le impostazioni normali. Alcuni testi parlano ancora di "menu Start".
7. **Pacchetto**: oggi uno script; più avanti AppImage o pacchetti .deb/.rpm, e la firma.

## Come è stato provato (dicembre 2026)

Tutto **nel cloud**, su un Linux senza scheda audio né scheda video, non su un PC vero:

- **test automatici** (`tests/test_linux.py` e tutta la suite): logica dei cavi con un `pactl` finto,
  riconoscimento dei capi per l'antieco, ordine delle librerie CUDA, installatore, lock;
- **PulseAudio vero** (senza casse): cavi creati con i nomi giusti; un tono suonato su "Call Bridge Voice"
  arriva a "Call Bridge Microphone" e uno su "Call Bridge Speaker" arriva a "Call Bridge Listen"; i due cavi
  non si parlano tra loro; uscita predefinita rimessa com'era; la classe audio dell'app riceve la call e
  manda la voce tradotta al microfono di Zoom; 6 chiusure pulite su 6;
- **PipeWire vero**: è servito a trovare che il nome con gli spazi veniva tagliato ("Call"): corretto;
- **installatore** eseguito davvero in una cartella utente finta: dipendenze installate con le impronte;
- **barra aperta** su uno schermo X11 virtuale; tasto Ctrl+Spazio simulato: premuto e rilasciato arrivano.

Non provati: audio con cuffie vere, Zoom/Teams/Meet veri, Whisper su GPU NVIDIA, Ollama, Wayland, voci.
