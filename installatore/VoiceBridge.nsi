; Setup di Call Bridge (NSIS 3, Unicode). Si compila anche su Linux: installatore/compila_setup.sh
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
  !define USCITA "CallBridge-Setup-${VERSIONE}.exe"
!endif
!define NOME "Call Bridge"
!define CHIAVE_DISINSTALLA "Software\Microsoft\Windows\CurrentVersion\Uninstall\CallBridge"
; Fino alla 1.10 i nomi interni erano «VoiceBridge»: dalla 1.11 «CallBridge». Il setup sposta la cartella del
; programma, toglie le chiavi vecchie e l'app sposta i dati al primo avvio (vb/migrazione_nome.py).
!define CHIAVE_DISINSTALLA_VECCHIA "Software\Microsoft\Windows\CurrentVersion\Uninstall\VoiceBridge"

Name "${NOME} ${VERSIONE}"
OutFile "${USCITA}"
RequestExecutionLevel user
InstallDir "$LOCALAPPDATA\Programs\CallBridge"
InstallDirRegKey HKCU "Software\CallBridge" "Cartella"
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
!include "Sections.nsh"

!define MUI_ABORTWARNING
!define MUI_ICON "${SORGENTE}/dati/voicebridge.ico"
!define MUI_UNICON "${SORGENTE}/dati/voicebridge.ico"
!define MUI_WELCOMEPAGE_TITLE "Installazione di ${NOME}"
!define MUI_WELCOMEPAGE_TEXT "Call Bridge traduce le tue videochiamate in tempo reale, sul tuo PC.$\r$\n$\r$\nIl setup installa i componenti che servono (scaricandoli dai siti ufficiali e controllandone la firma digitale) e poi apre la configurazione guidata: microfono, cuffie, cavi audio virtuali, modello di traduzione e istruzioni per Zoom, Teams e Meet.$\r$\n$\r$\nServe la connessione a Internet durante l'installazione. Dopo, Call Bridge lavora in «solo locale»: niente esce dal PC."
Var Aggiornamento
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
; Niente pagina finale (1.12): a installazione finita non resta aperta nessuna finestra del setup. Prima la
; pagina «Installazione completata» restava lì sopra la barra già avviata.
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Italian"

Var PowerShell
Var VecchiaCartella   ; cartella di un'installazione prima della 1.11 («VoiceBridge»), se c'è
Var DaSpostare        ; 1 = rinominarla nella cartella nuova (solo se era quella predefinita)

Section "Call Bridge (obbligatorio)" SecBase
  SectionIn RO
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "Call Bridge richiede Windows a 64 bit."
    Abort
  ${EndIf}
  ; Una barra ancora aperta (anche di una versione vecchia) tiene il tasto per parlare e i file di Python:
  ; la chiudo prima di copiare. Solo i processi del Python privato di questa cartella che eseguono voice_bridge.py.
  Call TrovaPowerShell
  System::Call 'Kernel32::SetEnvironmentVariable(t "CB_CARTELLA", t "$INSTDIR")'
  System::Call 'Kernel32::SetEnvironmentVariable(t "CB_VECCHIA", t "$VecchiaCartella")'
  DetailPrint "Chiudo Call Bridge se è aperto…"
  ; Anche la configurazione guidata aperta (configura_voicebridge.py) tiene i file: si chiude prima di spostarli.
  nsExec::ExecToLog `"$PowerShell" -NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -Command "$$c = @($$env:CB_CARTELLA, $$env:CB_VECCHIA) | Where-Object { $$_ } | ForEach-Object { $$_ + '\python\' }; Get-CimInstance Win32_Process | Where-Object { $$p = $$_.ExecutablePath; $$p -and ($$c | Where-Object { $$p.StartsWith($$_, [StringComparison]::OrdinalIgnoreCase) }) -and $$_.CommandLine -match 'voice_bridge\.py|configura_voicebridge\.py' } | ForEach-Object { Write-Output ('Chiudo Call Bridge aperto (processo ' + $$_.ProcessId + ')'); Stop-Process -Id $$_.ProcessId -Force -ErrorAction SilentlyContinue; Start-Sleep -Milliseconds 500 }"`
  Pop $0
  ; Cartella del programma col nome di prima: si rinomina (stesso disco, istantaneo). Se non riesce (un file
  ; ancora aperto), si installa nella cartella di prima, che continua a funzionare, e lo si dice.
  ${If} $DaSpostare == "1"
  ${AndIf} $INSTDIR == "$LOCALAPPDATA\Programs\CallBridge"
    ClearErrors
    Rename "$VecchiaCartella" "$INSTDIR"
    ${If} ${Errors}
      DetailPrint "Non riesco a spostare $VecchiaCartella: installo lì (funziona lo stesso)."
      StrCpy $INSTDIR "$VecchiaCartella"
    ${Else}
      DetailPrint "Cartella del programma spostata in $INSTDIR."
    ${EndIf}
  ${EndIf}
  SetOutPath "$INSTDIR"
  File /r "${SORGENTE}\*.*"
  WriteRegStr HKCU "Software\CallBridge" "Cartella" "$INSTDIR"
  ; Le chiavi col nome di prima non servono più: senza, «App installate» mostrerebbe due Call Bridge.
  DeleteRegKey HKCU "${CHIAVE_DISINSTALLA_VECCHIA}"
  DeleteRegKey HKCU "Software\VoiceBridge"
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

Section /o "Regola del firewall: Call Bridge parla solo con questo PC (chiede l'amministratore)" SecFirewall
SectionEnd

; Chi aggiorna e aveva l'icona sul desktop (col nome vecchio o nuovo) la ritrova: la casella parte già spuntata.
; Nella prova della 1.9.0 il setup toglieva «Voice Bridge» dal desktop e la casella partiva spenta.
Function .onInit
  ; Installazione prima della 1.11 («VoiceBridge»): nella cartella predefinita si sposta nella nuova; in una
  ; cartella scelta a mano si resta lì.
  ReadRegStr $0 HKCU "Software\CallBridge" "Cartella"
  ${If} $0 == ""
    ReadRegStr $VecchiaCartella HKCU "Software\VoiceBridge" "Cartella"
    ${If} $VecchiaCartella != ""
    ${AndIf} ${FileExists} "$VecchiaCartella\voice_bridge.py"
      ${If} $VecchiaCartella == "$LOCALAPPDATA\Programs\VoiceBridge"
      ${AndIfNot} ${FileExists} "$LOCALAPPDATA\Programs\CallBridge\*.*"
        StrCpy $DaSpostare "1"
      ${ElseIf} $VecchiaCartella != "$LOCALAPPDATA\Programs\VoiceBridge"
        StrCpy $INSTDIR "$VecchiaCartella"
      ${EndIf}
    ${EndIf}
  ${EndIf}
  ${If} ${FileExists} "$DESKTOP\Voice Bridge.lnk"
  ${OrIf} ${FileExists} "$DESKTOP\${NOME}.lnk"
    !insertmacro SelectSection ${SecDesktop}
  ${EndIf}
FunctionEnd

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

Function un.TrovaPowerShell
  StrCpy $PowerShell "$WINDIR\System32\WindowsPowerShell\v1.0\powershell.exe"
  ${If} ${RunningX64}
  ${AndIf} ${FileExists} "$WINDIR\Sysnative\WindowsPowerShell\v1.0\powershell.exe"
    StrCpy $PowerShell "$WINDIR\Sysnative\WindowsPowerShell\v1.0\powershell.exe"
  ${EndIf}
FunctionEnd

Section "-Componenti e configurazione"
  Call TrovaPowerShell
  ; 0. La regola del firewall di un'installazione precedente la toglie installa_dipendenze.ps1 come primo passo
  ;    (Togli-Regola-Firewall in comune.ps1, con una riga nel registro): il controllo che stava qui nella 1.7.10
  ;    non partiva.
  ; 1. Python, librerie, CUDA, Ollama. PowerShell gira nascosto e ogni riga che scrive compare qui, nel riquadro
  ;    «Dettagli» del setup. Solo per il collaudo: CallBridge-Setup.exe /FINESTRA lo mostra in una sua finestra.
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
    MessageBox MB_ICONEXCLAMATION "L'installazione dei componenti non è finita (codice $1).$\r$\nRegistro: %LOCALAPPDATA%\CallBridge\installazione.log (o VoiceBridge, se c'era)$\r$\nPuoi rilanciare il setup: riprende da dove si è fermato."
    Abort
  ${EndIf}

  ; 2. Collegamenti
  ; Dalla 1.8.0 il prodotto si chiama Call Bridge: via i collegamenti col nome vecchio. Dalla 1.11 anche i nomi
  ; interni (cartelle, chiavi, regola del firewall), con lo spostamento dei dati: vb/migrazione_nome.py.
  RMDir /r "$SMPROGRAMS\Voice Bridge"
  Delete "$DESKTOP\Voice Bridge.lnk"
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
  ;    Dalla 1.12, aggiornando (impostazioni già presenti) non si riapre: la configurazione c'è già e resta com'era;
  ;    si rifà quando si vuole da «Configura Call Bridge» nel menu Start. Alla fine si riapre la barra.
  SetOutPath "$INSTDIR"
  StrCpy $Aggiornamento "0"
  ${If} ${FileExists} "$APPDATA\CallBridge\impostazioni.json"
  ${OrIf} ${FileExists} "$APPDATA\VoiceBridge\impostazioni.json"
    StrCpy $Aggiornamento "1"
  ${EndIf}
  ${If} $Aggiornamento == "1"
    DetailPrint "Aggiornamento: configurazione già fatta, la tengo com'era"
  ${Else}
    DetailPrint "Configurazione guidata…"
    ExecWait '"$INSTDIR\python\pythonw.exe" "$INSTDIR\configura_voicebridge.py"'
  ${EndIf}

  ; 4. Firewall (facoltativo, amministratore), per ultimo. Prima della 1.7.10 si creava prima della configurazione
  ;    e copriva solo python.exe: bloccava pip (CUDA non installabile) ma non l'app, che gira con pythonw.exe.
  ${If} ${SectionIsSelected} ${SecFirewall}
    DetailPrint "Regola del firewall…"
    ; L'unico passo da amministratore, e solo se scelto: Windows chiede il permesso, nessuna finestra di comandi.
    ; Lo script gira senza privilegi e da amministratore fa girare solo un comando fisso (niente python.exe né
    ; script della cartella del programma: revisione di sicurezza M2).
    nsExec::ExecToLog '"$PowerShell" -NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File "$INSTDIR\installatore\regola_firewall.ps1" -Modalita Locale -Cartella "$INSTDIR"'
    Pop $0
  ${EndIf}

  ; 5. Aggiornamento: si riapre la barra (il setup l'aveva chiusa). Alla prima installazione la apre la
  ;    configurazione guidata, se l'utente lascia «Avvia Call Bridge adesso».
  ${If} $Aggiornamento == "1"
    Exec '"$INSTDIR\python\pythonw.exe" "$INSTDIR\voice_bridge.py"'
  ${EndIf}
  SetAutoClose true
SectionEnd

!insertmacro MUI_FUNCTION_DESCRIPTION_BEGIN
  !insertmacro MUI_DESCRIPTION_TEXT ${SecBase} "Programma, Python privato e librerie (scaricati e verificati durante l'installazione)."
  !insertmacro MUI_DESCRIPTION_TEXT ${SecOllama} "Ollama fa la traduzione sul tuo PC. Si scarica dal sito ufficiale e si installa solo con la firma digitale di Ollama."
  !insertmacro MUI_DESCRIPTION_TEXT ${SecDesktop} "Collegamento a Call Bridge sul desktop."
  !insertmacro MUI_DESCRIPTION_TEXT ${SecFirewall} "Difesa in più: Windows blocca ogni connessione di Call Bridge verso Internet. Da togliere se userai servizi cloud."
!insertmacro MUI_FUNCTION_DESCRIPTION_END

Section "Uninstall"
  Call un.TrovaPowerShell
  System::Call 'Kernel32::SetEnvironmentVariable(t "CB_CARTELLA", t "$INSTDIR")'
  nsExec::ExecToLog `"$PowerShell" -NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -Command "Get-CimInstance Win32_Process | Where-Object { $$_.ExecutablePath -and $$_.ExecutablePath.StartsWith($$env:CB_CARTELLA + '\python\', [StringComparison]::OrdinalIgnoreCase) } | ForEach-Object { Stop-Process -Id $$_.ProcessId -Force -ErrorAction SilentlyContinue }"`
  Pop $0
  ; Le impostazioni, il glossario e le voci scaricate in %APPDATA%\CallBridge restano: sono tuoi.
  Delete "$DESKTOP\${NOME}.lnk"
  RMDir /r "$SMPROGRAMS\${NOME}"
  ; Solo se la cartella è davvero quella di Call Bridge (mai una cartella scelta male, come C:\).
  ${If} ${FileExists} "$INSTDIR\voice_bridge.py"
    RMDir /r "$INSTDIR"
  ${EndIf}
  DeleteRegKey HKCU "${CHIAVE_DISINSTALLA}"
  DeleteRegKey HKCU "${CHIAVE_DISINSTALLA_VECCHIA}"
  DeleteRegKey HKCU "Software\CallBridge"
  DeleteRegKey HKCU "Software\VoiceBridge"
SectionEnd
