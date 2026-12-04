# Prove di sviluppo (idee da provare, non nella prossima build)

Elenco delle idee da verificare in sviluppo. Nessuna è nel setup finché non supera la prova sul PC vero.

## 1. Modalità interprete senza secondo cavo (process loopback di WASAPI) — priorità ALTA

Richiesta di Utente (4/12/2026), dall'idea emersa nel confronto con Cicada.

- **Idea:** catturare l'audio della call con il «process loopback» di WASAPI
  (`ActivateAudioInterfaceAsync` con `AUDIOCLIENT_ACTIVATION_TYPE_PROCESS_LOOPBACK`). Si cattura l'audio di
  tutto il PC **escludendo** il processo di Voice Bridge (`PROCESS_LOOPBACK_MODE_EXCLUDE_TARGET_PROCESS_TREE`),
  oppure solo il processo della call (`INCLUDE_TARGET_PROCESS_TREE`). Cicada lo fa su Windows.
- **Perché:** la modalità interprete non avrebbe più bisogno di Hi-Fi Cable, che la licenza VB-Audio non lascia
  installare in automatico.
- **È una deduzione del confronto, non ancora provata.** Da verificare:
  - [ ] **Eco:** la voce italiana che Voice Bridge suona in cuffia non deve rientrare nella cattura (modo EXCLUDE
        sul nostro albero di processi; il mixer delle cuffie gira nello stesso processo?).
  - [ ] **Cattura del solo programma di call** (Zoom, Teams, WhatsApp, browser con Meet): scelta del processo,
        processi figli (Teams nuovo e browser usano più processi), cosa succede se la call parte dopo Voice Bridge.
  - [ ] **Versione minima di Windows:** il process loopback esiste da Windows 10 build 20348 / Windows 11. Sotto,
        resta Hi-Fi Cable. Va rilevata e detta in chiaro nella configurazione.
  - [ ] **Libreria:** la libreria audio di oggi (soundcard) non lo espone. Serve una chiamata COM diretta (ctypes o
        comtypes, senza nuove dipendenze se possibile) o un piccolo modulo nativo. Formato e frequenza in uscita.
  - [ ] **Latenza e buchi** rispetto a Hi-Fi Cable, con la stessa prova (conversazione.py con «Interlocutrice»).
  - [ ] **Volume dell'originale in cuffia:** oggi l'originale passa dal mixer al 20%. Con il loopback la call
        suona già in cuffia a volume pieno: serve abbassarla (volume della sessione audio dell'app di call?) o
        accettare il doppio audio.
- **Esito atteso:** se funziona, Hi-Fi Cable diventa facoltativo (ripiego per Windows vecchi).

## 2. Ripristinare microfono e casse predefiniti dopo VB-Cable — priorità media

Installandosi, VB-Cable può diventare il dispositivo predefinito di Windows (già visto: uscita predefinita su
CABLE). Salvare i predefiniti prima dell'installazione del driver e rimetterli dopo.

## 3. Aggiornamento automatico con verifica delle impronte — priorità bassa

Controllo di una nuova versione, scaricamento del setup e verifica SHA-256 (e firma, quando il setup sarà
firmato) prima di proporlo. Mai installare senza conferma.

## 4. README: Cicada — priorità bassa

- [ ] Aggiungere una riga «Ispirato a Cicada (wquguru/cicada, Apache-2.0)».
- [ ] Correggere la tabella «Cosa migliora rispetto a Cicada», che non descrive più il Cicada attuale (vedi
      cicada-confronto.md nei file del progetto).
