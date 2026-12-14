# Cartella installer

**Vuoi installare Call Bridge Translator?** Non serve niente di questa cartella: scarica `CallBridgeTranslator-Setup-<versione>.exe`
dall'[ultima versione](https://github.com/HeartB1t/Call-Bridge-Translator/releases/latest) e fai doppio clic.

*Want to install Call Bridge Translator? Download `CallBridgeTranslator-Setup-<version>.exe` from the
[latest release](https://github.com/HeartB1t/Call-Bridge-Translator/releases/latest) and double-click it.*

Qui ci sono i file da cui si crea il setup e gli script che il setup usa:

| File | A cosa serve |
|---|---|
| `VoiceBridge.nsi`, `compila_setup.sh`, `crea_pacchetto.py`, `lingue_setup.py` | creano il setup (NSIS) con un elenco chiuso di file, controllato contro dati personali e segreti |
| `comune.ps1`, `installa_dipendenze.ps1`, `installa_driver.ps1`, `regola_firewall.ps1` | quello che il setup fa sul PC: Python privato, librerie con impronta, driver audio, regola del firewall |
| `firma_aggiornamento.py` | firma gli aggiornamenti, che l'app accetta solo con firma e impronta giuste |
| `scarica_voci_piper.py` | scarica le voci Piper a mano (installazione senza setup) |
| `regole_firewall_voicebridge.ps1` | regola del firewall a mano (installazione senza setup) |
| `linux/installa.sh` | prova di installazione su Linux, messa da parte: Call Bridge Translator oggi è solo per Windows |

Per ricompilare il setup: `installer/compila_setup.sh <versione> <cartella>` (serve NSIS 3, va anche su Linux).
