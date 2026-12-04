; Setup di Voice Bridge (NSIS 3, Unicode). Si compila anche su Linux: installatore/compila_setup.sh
;
; Passi visti dall'utente:
;   1. Benvenuto
;   2. Componenti: Ollama se manca, icona sul desktop, regola del firewall
;   3. Cartella (per utente, senza amministratore)
;   4. Installazione: copia dei file, poi installa_dipendenze.ps1 (Python privato con firma verificata,
;      librerie con impronte SHA-256, CUDA solo con NVIDIA, Ollama con firma verificata)
;   5. Configurazione guidata (configura_voicebridge.py): PC, cavi VB-Audio, microfono e cuffie con prova,
;      modello di traduzione, voci, Zoom/Teams/Meet
;   6. Fine
; Dentro il setup non ci sono chiavi, impostazioni, trascrizioni, campioni voce, modelli né driver VB-Audio
; (la loro licenza non lo permette: li scarica e verifica la configurazione guidata).

Unicode true
!ifndef VERSIONE
  !define VERSIONE "1.7"
!endif
!ifndef VERSIONE_FILE
  !define VERSIONE_FILE "1.7.0.0"
!endif
!ifndef SORGENTE
  !define SORGENTE "pacchetto"
!endif
!ifndef USCITA
  !define USCITA "VoiceBridge-Setup-${VERSIONE}.exe"
!endif
!define NOME "Voice Bridge"
!define CHIAVE_DISINSTALLA "Software\Microsoft\Windows\CurrentVersion\Uninstall\VoiceBridge"

Name "${NOME} ${VERSIONE}"
OutFile "${USCITA}"
RequestExecutionLevel user
InstallDir "$LOCALAPPDATA\Programs\VoiceBridge"
InstallDirRegKey HKCU "Software\VoiceBridge" "Cartella"
SetCompressor /SOLID lzma
ShowInstDetails show
ManifestDPIAware true
VIProductVersion "${VERSIONE_FILE}"
VIAddVersionKey /LANG=1040 "ProductName" "${NOME}"
VIAddVersionKey /LANG=1040 "FileDescription" "Installazione di ${NOME}"
VIAddVersionKey /LANG=1040 "FileVersion" "${VERSIONE}"
VIAddVersionKey /LANG=1040 "ProductVersion" "${VERSIONE}"
VIAddVersionKey /LANG=1040 "LegalCopyright" "${NOME}"

!include "MUI2.nsh"
!include "LogicLib.nsh"
!include "x64.nsh"
!include "FileFunc.nsh"

!define MUI_ABORTWARNING
!define MUI_ICON "${SORGENTE}/dati/voicebridge.ico"
!define MUI_UNICON "${SORGENTE}/dati/voicebridge.ico"
!define MUI_WELCOMEPAGE_TITLE "Installazione di ${NOME}"
!define MUI_WELCOMEPAGE_TEXT "Voice Bridge traduce le tue videochiamate in tempo reale, sul tuo PC.$\r$\n$\r$\nIl setup installa i componenti che servono (scaricandoli dai siti ufficiali e controllandone la firma digitale) e poi apre la configurazione guidata: microfono, cuffie, cavi audio virtuali, modello di traduzione e istruzioni per Zoom, Teams e Meet.$\r$\n$\r$\nServe la connessione a Internet durante l'installazione. Dopo, Voice Bridge lavora in «solo locale»: niente esce dal PC."
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
; Niente "Avvia" qui: lo offre già l'ultimo passo della configurazione guidata.
!define MUI_FINISHPAGE_TEXT "Voice Bridge è installato e configurato.$\r$\n$\r$\nLo trovi nel menu Start. Per rifare la configurazione: «Configura Voice Bridge». Per un controllo completo: «Controllo di Voice Bridge»."
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Italian"

Section "Voice Bridge (obbligatorio)" SecBase
  SectionIn RO
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "Voice Bridge richiede Windows a 64 bit."
    Abort
  ${EndIf}
  SetOutPath "$INSTDIR"
  File /r "${SORGENTE}\*.*"
  WriteRegStr HKCU "Software\VoiceBridge" "Cartella" "$INSTDIR"
  WriteUninstaller "$INSTDIR\Disinstalla.exe"
  WriteRegStr HKCU "${CHIAVE_DISINSTALLA}" "DisplayName" "${NOME}"
  WriteRegStr HKCU "${CHIAVE_DISINSTALLA}" "DisplayVersion" "${VERSIONE}"
  WriteRegStr HKCU "${CHIAVE_DISINSTALLA}" "Publisher" "${NOME}"
  WriteRegStr HKCU "${CHIAVE_DISINSTALLA}" "UninstallString" '"$INSTDIR\Disinstalla.exe"'
  WriteRegStr HKCU "${CHIAVE_DISINSTALLA}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${CHIAVE_DISINSTALLA}" "DisplayIcon" "$INSTDIR\dati\voicebridge.ico"
  WriteRegDWORD HKCU "${CHIAVE_DISINSTALLA}" "NoModify" 1
  WriteRegDWORD HKCU "${CHIAVE_DISINSTALLA}" "NoRepair" 1
SectionEnd

Section "Ollama (traduzione sul tuo PC), se non c'è già" SecOllama
SectionEnd

Section /o "Icona sul desktop" SecDesktop
SectionEnd

Section /o "Regola del firewall: Voice Bridge parla solo con questo PC (chiede l'amministratore)" SecFirewall
SectionEnd

Var PowerShell

; Il setup (NSIS) è a 32 bit: «powershell.exe» sarebbe quello a 32 bit e Windows gli nasconde System32 (lo
; ridirige a SysWOW64), dove nvidia-smi non c'è. Nella prova della 1.7.8 sulla RTX 3090: «Nessuna scheda NVIDIA»,
; CUDA non installato. Sysnative è la via che un programma a 32 bit usa per il PowerShell vero a 64 bit.
Function TrovaPowerShell
  StrCpy $PowerShell "$WINDIR\System32\WindowsPowerShell\v1.0\powershell.exe"
  ${If} ${RunningX64}
  ${AndIf} ${FileExists} "$WINDIR\Sysnative\WindowsPowerShell\v1.0\powershell.exe"
    StrCpy $PowerShell "$WINDIR\Sysnative\WindowsPowerShell\v1.0\powershell.exe"
  ${EndIf}
FunctionEnd

Section "-Componenti e configurazione"
  Call TrovaPowerShell
  ; 0. Una regola «solo locale» lasciata da un'installazione precedente bloccherebbe pip e gli scaricamenti dei
  ;    modelli (prova della 1.7.9: «WinError 10051 rete non raggiungibile»). Se c'è la tolgo ora (Windows chiede
  ;    il permesso) e, se la scelta resta, la rimetto alla fine.
  nsExec::ExecToStack `"$PowerShell" -NoProfile -NonInteractive -Command "if (Get-NetFirewallRule -DisplayName 'VoiceBridge - blocco uscita non locale' -ErrorAction SilentlyContinue) { exit 1 }; exit 0"`
  Pop $4
  Pop $5
  ${If} $4 == 1
    DetailPrint "Tolgo per ora la regola del firewall di Voice Bridge (la rimetto alla fine, se scelta)…"
    ExecShellWait "runas" "$PowerShell" '-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File "$INSTDIR\regole_firewall_voicebridge.ps1" -Modalita Rimuovi' SW_HIDE
  ${EndIf}
  ; 1. Python, librerie, CUDA, Ollama. PowerShell gira nascosto e ogni riga che scrive compare qui, nel riquadro
  ;    «Dettagli» del setup. Solo per il collaudo: VoiceBridge-Setup.exe /FINESTRA lo mostra in una sua finestra.
  StrCpy $0 ""
  ${IfNot} ${SectionIsSelected} ${SecOllama}
    StrCpy $0 "-SenzaOllama"
  ${EndIf}
  ${GetParameters} $2
  ClearErrors
  ${GetOptions} $2 "/FINESTRA" $3
  DetailPrint "Installo Python, librerie e Ollama (qualche minuto, l'avanzamento è qui sotto)…"
  ${If} ${Errors}
    nsExec::ExecToLog '"$PowerShell" -NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File "$INSTDIR\installatore\installa_dipendenze.ps1" -Cartella "$INSTDIR" $0'
    Pop $1
  ${Else}
    ExecWait '"$PowerShell" -NoProfile -ExecutionPolicy Bypass -File "$INSTDIR\installatore\installa_dipendenze.ps1" -Cartella "$INSTDIR" $0 -Finestra' $1
  ${EndIf}
  ${If} $1 != 0
    MessageBox MB_ICONEXCLAMATION "L'installazione dei componenti non è finita (codice $1).$\r$\nRegistro: %LOCALAPPDATA%\VoiceBridge\installazione.log$\r$\nPuoi rilanciare il setup: riprende da dove si è fermato."
    Abort
  ${EndIf}

  ; 2. Collegamenti
  CreateDirectory "$SMPROGRAMS\${NOME}"
  CreateShortcut "$SMPROGRAMS\${NOME}\${NOME}.lnk" "$INSTDIR\python\pythonw.exe" '"$INSTDIR\voice_bridge.py"' "$INSTDIR\dati\voicebridge.ico" 0 SW_SHOWNORMAL "" "Traduttore per videochiamate"
  CreateShortcut "$SMPROGRAMS\${NOME}\Configura ${NOME}.lnk" "$INSTDIR\python\pythonw.exe" '"$INSTDIR\configura_voicebridge.py"' "$INSTDIR\dati\voicebridge.ico" 0
  CreateShortcut "$SMPROGRAMS\${NOME}\Controllo di ${NOME}.lnk" "$INSTDIR\python\python.exe" '"$INSTDIR\collaudo\collaudo_voicebridge.py" controlla'
  CreateShortcut "$SMPROGRAMS\${NOME}\Disinstalla ${NOME}.lnk" "$INSTDIR\Disinstalla.exe"
  ${If} ${SectionIsSelected} ${SecDesktop}
    CreateShortcut "$DESKTOP\${NOME}.lnk" "$INSTDIR\python\pythonw.exe" '"$INSTDIR\voice_bridge.py"' "$INSTDIR\dati\voicebridge.ico" 0
  ${EndIf}

  ; 3. Configurazione guidata: fa parte del setup, si apre qui e il setup aspetta che finisca. Scarica Whisper,
  ;    voci ed eventualmente CUDA: per questo la regola del firewall arriva DOPO.
  DetailPrint "Configurazione guidata…"
  SetOutPath "$INSTDIR"
  ExecWait '"$INSTDIR\python\pythonw.exe" "$INSTDIR\configura_voicebridge.py"'

  ; 4. Firewall (facoltativo, amministratore), per ultimo. Prima della 1.7.10 si creava prima della configurazione
  ;    e copriva solo python.exe: bloccava pip (CUDA non installabile) ma non l'app, che gira con pythonw.exe.
  ${If} ${SectionIsSelected} ${SecFirewall}
    DetailPrint "Regola del firewall…"
    ; L'unico passo da amministratore, e solo se scelto: Windows chiede il permesso, nessuna finestra di comandi.
    ExecShellWait "runas" "$PowerShell" '-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File "$INSTDIR\regole_firewall_voicebridge.ps1" -Modalita Locale -Python "$INSTDIR\python\python.exe"' SW_HIDE
  ${EndIf}
SectionEnd

!insertmacro MUI_FUNCTION_DESCRIPTION_BEGIN
  !insertmacro MUI_DESCRIPTION_TEXT ${SecBase} "Programma, Python privato e librerie (scaricati e verificati durante l'installazione)."
  !insertmacro MUI_DESCRIPTION_TEXT ${SecOllama} "Ollama fa la traduzione sul tuo PC. Si scarica dal sito ufficiale e si installa solo con la firma digitale di Ollama."
  !insertmacro MUI_DESCRIPTION_TEXT ${SecDesktop} "Collegamento a Voice Bridge sul desktop."
  !insertmacro MUI_DESCRIPTION_TEXT ${SecFirewall} "Difesa in più: Windows blocca ogni connessione di Voice Bridge verso Internet. Da togliere se userai servizi cloud."
!insertmacro MUI_FUNCTION_DESCRIPTION_END

Section "Uninstall"
  ; Le impostazioni, il glossario e le voci scaricate in %APPDATA%\VoiceBridge restano: sono tuoi.
  Delete "$DESKTOP\${NOME}.lnk"
  RMDir /r "$SMPROGRAMS\${NOME}"
  ; Solo se la cartella è davvero quella di Voice Bridge (mai una cartella scelta male, come C:\).
  ${If} ${FileExists} "$INSTDIR\voice_bridge.py"
    RMDir /r "$INSTDIR"
  ${EndIf}
  DeleteRegKey HKCU "${CHIAVE_DISINSTALLA}"
  DeleteRegKey HKCU "Software\VoiceBridge"
SectionEnd
