; Setup di Call Bridge Translator (NSIS 3, Unicode). Si compila anche su Linux: installer/compila_setup.sh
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
  !define USCITA "CallBridgeTranslator-Setup-${VERSIONE}.exe"
!endif
!define NOME "Call Bridge Translator"
!define CHIAVE_DISINSTALLA "Software\Microsoft\Windows\CurrentVersion\Uninstall\CallBridgeTranslator"
; Nomi interni: «VoiceBridge» fino alla 1.10, «CallBridge» dalla 1.11, «CallBridgeTranslator» dalla 2.0.0 col nome
; Call Bridge Translator. Il setup sposta la cartella del programma, toglie le chiavi di registro vecchie e l'app
; sposta i dati e le chiavi API al primo avvio (vb/migrazione_nome.py).
!define CHIAVE_DISINSTALLA_CALLBRIDGE "Software\Microsoft\Windows\CurrentVersion\Uninstall\CallBridge"
!define CHIAVE_DISINSTALLA_VECCHIA "Software\Microsoft\Windows\CurrentVersion\Uninstall\VoiceBridge"

Name "${NOME} ${VERSIONE}"
OutFile "${USCITA}"
RequestExecutionLevel user
InstallDir "$LOCALAPPDATA\Programs\CallBridgeTranslator"
InstallDirRegKey HKCU "Software\CallBridgeTranslator" "Cartella"
SetCompressor /SOLID lzma
ShowInstDetails show
ManifestDPIAware true
VIProductVersion "${VERSIONE_FILE}"
VIAddVersionKey /LANG=1040 "ProductName" "${NOME}"
VIAddVersionKey /LANG=1040 "FileDescription" "Installazione di ${NOME}"
VIAddVersionKey /LANG=1040 "FileVersion" "${VERSIONE}"
VIAddVersionKey /LANG=1040 "ProductVersion" "${VERSIONE}"
VIAddVersionKey /LANG=1040 "LegalCopyright" "Copyright (C) 2026 HeartB1t. GPL-3.0-or-later"

!include "MUI2.nsh"
!include "LogicLib.nsh"
!include "x64.nsh"
!include "FileFunc.nsh"
!include "Sections.nsh"

!define MUI_ABORTWARNING
!define MUI_ICON "${SORGENTE}/data/voicebridge.ico"
!define MUI_UNICON "${SORGENTE}/data/voicebridge.ico"
!define MUI_WELCOMEPAGE_TITLE "$(TITOLO_BENVENUTO)"
!define MUI_WELCOMEPAGE_TEXT "$(TESTO_BENVENUTO)"
Var Aggiornamento
Var Vram           ; MiB della scheda NVIDIA (0 = nessuna)
Var SpazioGB       ; spazio su disco previsto, GB
Var ScaricoGB      ; da scaricare, GB
Var Minuti         ; minuti di scaricamento a 50 Mbit/s
Var TestoSpazio
!insertmacro MUI_PAGE_WELCOME
; Pagina dei componenti: in alto quanto scarica e quanto spazio serve. Prima diceva «Spazio richiesto: 2,8 MB»
; (solo i file del setup) e poi scaricava diversi GB: prova sul portatile del 12 dicembre.
!define MUI_PAGE_CUSTOMFUNCTION_PRE PrimaDeiComponenti
!define MUI_COMPONENTSPAGE_TEXT_TOP "$TestoSpazio"
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
; Niente pagina finale (1.12): a installazione finita non resta aperta nessuna finestra del setup. Prima la
; pagina «Installazione completata» restava lì sopra la barra già avviata.
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
; Lingue e testi del setup: lingue_setup.nsh, generato da installer/lingue_setup.py (compila_setup.sh).
!ifndef LINGUE
  !define LINGUE "lingue_setup.nsh"
!endif
!include "${LINGUE}"

Var PowerShell
Var VecchiaCartella   ; cartella di un'installazione col nome di prima («CallBridge» o «VoiceBridge»), se c'è
Var DaSpostare        ; 1 = rinominarla nella cartella nuova (solo se era quella predefinita)

Section "$(SEZ_BASE)" SecBase
  SectionIn RO
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "$(SOLO_64_BIT)"
    Abort
  ${EndIf}
  ; Una barra ancora aperta (anche di una versione vecchia) tiene il tasto per parlare e i file di Python:
  ; la chiudo prima di copiare. Solo i processi del Python privato di questa cartella che eseguono voice_bridge.py.
  Call TrovaPowerShell
  System::Call 'Kernel32::SetEnvironmentVariable(t "CB_CARTELLA", t "$INSTDIR")'
  System::Call 'Kernel32::SetEnvironmentVariable(t "CB_VECCHIA", t "$VecchiaCartella")'
  DetailPrint "$(CHIUDO_BARRA)"
  ; Anche la configurazione guidata aperta (configura_voicebridge.py) tiene i file: si chiude prima di spostarli.
  nsExec::ExecToLog `"$PowerShell" -NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -Command "$$c = @($$env:CB_CARTELLA, $$env:CB_VECCHIA) | Where-Object { $$_ } | ForEach-Object { $$_ + '\python\' }; Get-CimInstance Win32_Process | Where-Object { $$p = $$_.ExecutablePath; $$p -and ($$c | Where-Object { $$p.StartsWith($$_, [StringComparison]::OrdinalIgnoreCase) }) -and $$_.CommandLine -match 'voice_bridge\.py|configura_voicebridge\.py' } | ForEach-Object { Write-Output ('Chiudo Call Bridge Translator aperto (processo ' + $$_.ProcessId + ')'); Stop-Process -Id $$_.ProcessId -Force -ErrorAction SilentlyContinue; Start-Sleep -Milliseconds 500 }"`
  Pop $0
  ; Cartella del programma col nome di prima: si rinomina (stesso disco, istantaneo). Se non riesce (un file
  ; ancora aperto), si installa nella cartella di prima, che continua a funzionare, e lo si dice.
  ${If} $DaSpostare == "1"
  ${AndIf} $INSTDIR == "$LOCALAPPDATA\Programs\CallBridgeTranslator"
    ClearErrors
    Rename "$VecchiaCartella" "$INSTDIR"
    ${If} ${Errors}
      DetailPrint "$(CARTELLA_NON_SPOSTATA)"
      StrCpy $INSTDIR "$VecchiaCartella"
    ${Else}
      DetailPrint "$(CARTELLA_SPOSTATA)"
    ${EndIf}
  ${EndIf}
  ; Dalla 2.0.0 le cartelle del programma hanno nomi inglesi (installer, data, diagnostics, tools). Chi aggiorna da una
  ; versione con i nomi di prima ha ancora quelle cartelle: si tolgono solo i file che il setup ci aveva messo, poi la
  ; cartella se è rimasta vuota (RMDir senza /r). Un file messo lì da altri, per esempio una registrazione del
  ; collaudo delle versioni vecchie, resta dov'è. I dati dell'utente stanno in AppData e non si toccano.
  Delete "$INSTDIR\installatore\*.ps1"
  Delete "$INSTDIR\installatore\*.py"
  Delete "$INSTDIR\installatore\*.lock"
  RMDir /r "$INSTDIR\installatore\__pycache__"
  RMDir "$INSTDIR\installatore"
  Delete "$INSTDIR\dati\glossario_iniziale.txt"
  Delete "$INSTDIR\dati\voicebridge.ico"
  Delete "$INSTDIR\dati\glossario_soc.txt"
  RMDir "$INSTDIR\dati"
  Delete "$INSTDIR\collaudo\collaudo_voicebridge.py"
  Delete "$INSTDIR\collaudo\casi_cifre.csv"
  Delete "$INSTDIR\collaudo\frasi_prova_it_en.csv"
  Delete "$INSTDIR\collaudo\frasi_traduzioni.csv"
  RMDir /r "$INSTDIR\collaudo\__pycache__"
  RMDir "$INSTDIR\collaudo"
  Delete "$INSTDIR\sviluppo\prova_memoria.py"
  RMDir /r "$INSTDIR\sviluppo\__pycache__"
  RMDir "$INSTDIR\sviluppo"
  Delete "$INSTDIR\docs\lingue\README.it.md"
  RMDir "$INSTDIR\docs\lingue"
  Delete "$INSTDIR\LEGGIMI-PRIVACY.txt"
  Delete "$INSTDIR\README.it.md"
  Delete "$INSTDIR\requirements.lock"
  Delete "$INSTDIR\requirements-cuda.lock"
  Delete "$INSTDIR\scarica_voci_piper.py"
  Delete "$INSTDIR\regole_firewall_voicebridge.ps1"
  SetOutPath "$INSTDIR"
  File /r "${SORGENTE}\*.*"
  WriteRegStr HKCU "Software\CallBridgeTranslator" "Cartella" "$INSTDIR"
  ; Le chiavi coi nomi di prima non servono più: senza, «App installate» mostrerebbe due programmi.
  DeleteRegKey HKCU "${CHIAVE_DISINSTALLA_CALLBRIDGE}"
  DeleteRegKey HKCU "${CHIAVE_DISINSTALLA_VECCHIA}"
  DeleteRegKey HKCU "Software\CallBridge"
  DeleteRegKey HKCU "Software\VoiceBridge"
  WriteUninstaller "$INSTDIR\Disinstalla.exe"
  WriteRegStr HKCU "${CHIAVE_DISINSTALLA}" "DisplayName" "${NOME}"
  WriteRegStr HKCU "${CHIAVE_DISINSTALLA}" "DisplayVersion" "${VERSIONE}"
  WriteRegStr HKCU "${CHIAVE_DISINSTALLA}" "Publisher" "${NOME}"
  WriteRegStr HKCU "${CHIAVE_DISINSTALLA}" "UninstallString" '"$INSTDIR\Disinstalla.exe"'
  WriteRegStr HKCU "${CHIAVE_DISINSTALLA}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${CHIAVE_DISINSTALLA}" "DisplayIcon" "$INSTDIR\data\voicebridge.ico"
  WriteRegDWORD HKCU "${CHIAVE_DISINSTALLA}" "NoModify" 1
  WriteRegDWORD HKCU "${CHIAVE_DISINSTALLA}" "NoRepair" 1
SectionEnd

Section "$(SEZ_OLLAMA)" SecOllama
SectionEnd

Section /o "$(SEZ_DESKTOP)" SecDesktop
SectionEnd

Section /o "$(SEZ_FIREWALL)" SecFirewall
SectionEnd

; Chi aggiorna e aveva l'icona sul desktop (col nome vecchio o nuovo) la ritrova: la casella parte già spuntata.
; Nella prova della 1.9.0 il setup toglieva «Voice Bridge» dal desktop e la casella partiva spenta.
Function .onInit
  ; Installazione col nome di prima («CallBridge» dalla 1.11, «VoiceBridge» fino alla 1.10): nella cartella
  ; predefinita si sposta nella nuova; in una cartella scelta a mano si resta lì.
  ReadRegStr $0 HKCU "Software\CallBridgeTranslator" "Cartella"
  ${If} $0 == ""
    ReadRegStr $VecchiaCartella HKCU "Software\CallBridge" "Cartella"
    ${If} $VecchiaCartella == ""
    ${OrIfNot} ${FileExists} "$VecchiaCartella\voice_bridge.py"
      ReadRegStr $VecchiaCartella HKCU "Software\VoiceBridge" "Cartella"
    ${EndIf}
    ${If} $VecchiaCartella != ""
    ${AndIf} ${FileExists} "$VecchiaCartella\voice_bridge.py"
      ${If} $VecchiaCartella == "$LOCALAPPDATA\Programs\CallBridge"
      ${OrIf} $VecchiaCartella == "$LOCALAPPDATA\Programs\VoiceBridge"
        ${IfNot} ${FileExists} "$LOCALAPPDATA\Programs\CallBridgeTranslator\*.*"
          StrCpy $DaSpostare "1"
        ${EndIf}
      ${Else}
        StrCpy $INSTDIR "$VecchiaCartella"
      ${EndIf}
    ${EndIf}
  ${EndIf}
  ; Lanciato da PowerShell 7, il setup passa a powershell.exe 5.1 il PSModulePath di pwsh 7: i moduli sbagliati
  ; rompono la verifica delle firme digitali («Windows non riesce a verificare le firme», prova sul portatile).
  ; Senza la variabile, PowerShell 5.1 usa i suoi percorsi. Vale per questo processo e per quelli che lancia.
  System::Call 'Kernel32::SetEnvironmentVariable(t "PSModulePath", p 0)'
  ${If} ${FileExists} "$DESKTOP\Voice Bridge.lnk"
  ${OrIf} ${FileExists} "$DESKTOP\Call Bridge.lnk"
  ${OrIf} ${FileExists} "$DESKTOP\${NOME}.lnk"
    !insertmacro SelectSection ${SecDesktop}
  ${EndIf}
  ; Scelta fatta in un'installazione interrotta prima dei collegamenti (il setup «riprende da dove si è fermato»).
  ReadRegStr $0 HKCU "Software\CallBridgeTranslator" "IconaDesktop"
  ${If} $0 == ""
    ReadRegStr $0 HKCU "Software\CallBridge" "IconaDesktop"
  ${EndIf}
  ${If} $0 == "1"
    !insertmacro SelectSection ${SecDesktop}
  ${ElseIf} $0 == "0"
    !insertmacro UnselectSection ${SecDesktop}
  ${EndIf}
  StrCpy $Aggiornamento "0"
  ${If} ${FileExists} "$APPDATA\CallBridgeTranslator\impostazioni.json"
  ${OrIf} ${FileExists} "$APPDATA\CallBridge\impostazioni.json"
  ${OrIf} ${FileExists} "$APPDATA\VoiceBridge\impostazioni.json"
    StrCpy $Aggiornamento "1"
  ${EndIf}
  ; Chi aggiorna e aveva il blocco di Internet lo ritrova scelto: installa_dipendenze.ps1 lo toglie per gli
  ; scaricamenti e il setup lo rimette alla fine solo se la casella è spuntata. Leggere non chiede permessi.
  ${If} $Aggiornamento == "1"
    Call TrovaPowerShell
    nsExec::ExecToStack '"$PowerShell" -NoProfile -NonInteractive -WindowStyle Hidden -Command "foreach ($$n in @($\'Call Bridge Translator - blocco uscita non locale$\', $\'Call Bridge - blocco uscita non locale$\', $\'VoiceBridge - blocco uscita non locale$\')) { if (Get-NetFirewallRule -DisplayName $$n -ErrorAction SilentlyContinue) { exit 10 } }; exit 11"'
    Pop $0
    Pop $1
    ${If} $0 == "10"
      !insertmacro SelectSection ${SecFirewall}
    ${EndIf}
  ${EndIf}
  Call LeggiSchedaVideo
FunctionEnd

; Memoria della scheda NVIDIA, per stimare cosa scaricherà la configurazione guidata (gli stessi gradini di
; scegli_motori in vb/configurazione_iniziale.py). Setup a 32 bit: nvidia-smi sta in Sysnative.
Function LeggiSchedaVideo
  StrCpy $Vram 0
  StrCpy $0 "$WINDIR\Sysnative\nvidia-smi.exe"
  ${IfNot} ${FileExists} "$0"
    StrCpy $0 "$WINDIR\System32\nvidia-smi.exe"
  ${EndIf}
  ${If} ${FileExists} "$0"
    nsExec::ExecToStack '"$0" --query-gpu=memory.total --format=csv,noheader,nounits'
    Pop $1
    Pop $2
    ${If} $1 == "0"
      IntOp $Vram $2 + 0
    ${EndIf}
  ${EndIf}
FunctionEnd

; MB su disco: Python e librerie 1000, CUDA 1500 (solo NVIDIA), Ollama 3000 (misurato sul portatile: 8,6 GB in tutto), voci 150, Whisper (turbo 1600,
; small 500), traduzione (8B 5200, 4B 2500, 1.7B 1400). Si scarica circa l'80 % (le librerie sono compresse).
Function PrimaDeiComponenti
  ${If} $Aggiornamento == "1"
    SectionSetSize ${SecBase} 307200
    SectionSetSize ${SecOllama} 0
    StrCpy $TestoSpazio "$(TESTO_SPAZIO_AGGIORNAMENTO)"
    Return
  ${EndIf}
  ${If} $Vram >= 10240
    StrCpy $0 9450
  ${ElseIf} $Vram >= 6144
    StrCpy $0 6750
  ${ElseIf} $Vram >= 3994
    StrCpy $0 5650
  ${ElseIf} $Vram >= 2560
    StrCpy $0 4550
  ${Else}
    StrCpy $0 4150
  ${EndIf}
  IntOp $1 $0 * 1024
  SectionSetSize ${SecBase} $1
  SectionSetSize ${SecOllama} 3072000
  IntOp $0 $0 + 3000
  IntOp $SpazioGB $0 + 512
  IntOp $SpazioGB $SpazioGB / 1024
  IntOp $1 $0 * 8
  IntOp $1 $1 / 10
  IntOp $ScaricoGB $1 + 512
  IntOp $ScaricoGB $ScaricoGB / 1024
  IntOp $Minuti $1 / 360
  IntOp $Minuti $Minuti + 1
  StrCpy $TestoSpazio "$(TESTO_SPAZIO)"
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
  ${If} ${SectionIsSelected} ${SecDesktop}
    WriteRegStr HKCU "Software\CallBridgeTranslator" "IconaDesktop" "1"
  ${Else}
    WriteRegStr HKCU "Software\CallBridgeTranslator" "IconaDesktop" "0"
  ${EndIf}
  ; 0. La regola del firewall di un'installazione precedente la toglie installa_dipendenze.ps1 come primo passo
  ;    (Togli-Regola-Firewall in comune.ps1, con una riga nel registro): il controllo che stava qui nella 1.7.10
  ;    non partiva.
  ; 1. Python, librerie, CUDA, Ollama. PowerShell gira nascosto e ogni riga che scrive compare qui, nel riquadro
  ;    «Dettagli» del setup. Solo per il collaudo: CallBridgeTranslator-Setup.exe /FINESTRA lo mostra in una sua finestra.
  StrCpy $0 ""
  ${IfNot} ${SectionIsSelected} ${SecOllama}
    StrCpy $0 "-SenzaOllama"
  ${EndIf}
  ${GetParameters} $2
  ClearErrors
  ${GetOptions} $2 "/FINESTRA" $3
  DetailPrint "$(INSTALLO_COMPONENTI)"
  ${If} ${Errors}
    nsExec::ExecToLog '"$PowerShell" -NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File "$INSTDIR\installer\installa_dipendenze.ps1" -Cartella "$INSTDIR" $0'
    Pop $1
  ${Else}
    ExecWait '"$PowerShell" -NoProfile -ExecutionPolicy Bypass -File "$INSTDIR\installer\installa_dipendenze.ps1" -Cartella "$INSTDIR" $0 -Finestra' $1
  ${EndIf}
  ${If} $1 != 0
    MessageBox MB_ICONEXCLAMATION "$(COMPONENTI_NON_FINITI)"
    Abort
  ${EndIf}

  ; 2. Collegamenti
  ; Via i collegamenti coi nomi di prima: «Voice Bridge» fino alla 1.7, «Call Bridge» dalla 1.8 alla 2.0.0 col
  ; nome vecchio. I nomi interni (cartelle, chiavi, regola del firewall) li sposta vb/migrazione_nome.py.
  RMDir /r "$SMPROGRAMS\Voice Bridge"
  Delete "$DESKTOP\Voice Bridge.lnk"
  RMDir /r "$SMPROGRAMS\Call Bridge"
  Delete "$DESKTOP\Call Bridge.lnk"
  CreateDirectory "$SMPROGRAMS\${NOME}"
  CreateShortcut "$SMPROGRAMS\${NOME}\${NOME}.lnk" "$INSTDIR\python\pythonw.exe" '"$INSTDIR\voice_bridge.py"' "$INSTDIR\data\voicebridge.ico" 0 SW_SHOWNORMAL "" "$(DESCRIZIONE_COLLEGAMENTO)"
  CreateShortcut "$SMPROGRAMS\${NOME}\Configura ${NOME}.lnk" "$INSTDIR\python\pythonw.exe" '"$INSTDIR\configura_voicebridge.py"' "$INSTDIR\data\voicebridge.ico" 0
  CreateShortcut "$SMPROGRAMS\${NOME}\Controllo di ${NOME}.lnk" "$INSTDIR\python\python.exe" '"$INSTDIR\diagnostics\collaudo_voicebridge.py" controlla'
  CreateShortcut "$SMPROGRAMS\${NOME}\Disinstalla ${NOME}.lnk" "$INSTDIR\Disinstalla.exe"
  ${If} ${SectionIsSelected} ${SecDesktop}
    CreateShortcut "$DESKTOP\${NOME}.lnk" "$INSTDIR\python\pythonw.exe" '"$INSTDIR\voice_bridge.py"' "$INSTDIR\data\voicebridge.ico" 0
  ${EndIf}

  ; 3. Configurazione guidata: fa parte del setup, si apre qui e il setup aspetta che finisca. Scarica Whisper,
  ;    voci ed eventualmente CUDA: per questo la regola del firewall arriva DOPO.
  ;    Dalla 1.12, aggiornando (impostazioni già presenti) non si riapre: la configurazione c'è già e resta com'era;
  ;    si rifà quando si vuole da «Configura Call Bridge Translator» nel menu Start. Alla fine si riapre la barra.
  SetOutPath "$INSTDIR"
  StrCpy $Aggiornamento "0"
  ${If} ${FileExists} "$APPDATA\CallBridgeTranslator\impostazioni.json"
  ${OrIf} ${FileExists} "$APPDATA\CallBridge\impostazioni.json"
  ${OrIf} ${FileExists} "$APPDATA\VoiceBridge\impostazioni.json"
    StrCpy $Aggiornamento "1"
  ${EndIf}
  ${If} $Aggiornamento == "1"
    DetailPrint "$(CONFIGURAZIONE_GIA_FATTA)"
  ${Else}
    DetailPrint "$(CONFIGURAZIONE_GUIDATA)"
    ExecWait '"$INSTDIR\python\pythonw.exe" "$INSTDIR\configura_voicebridge.py"'
  ${EndIf}

  ; 4. Firewall (facoltativo, amministratore), per ultimo. Prima della 1.7.10 si creava prima della configurazione
  ;    e copriva solo python.exe: bloccava pip (CUDA non installabile) ma non l'app, che gira con pythonw.exe.
  ${If} ${SectionIsSelected} ${SecFirewall}
    DetailPrint "$(REGOLA_FIREWALL)"
    ; L'unico passo da amministratore, e solo se scelto: Windows chiede il permesso, nessuna finestra di comandi.
    ; Lo script gira senza privilegi e da amministratore fa girare solo un comando fisso (niente python.exe né
    ; script della cartella del programma: revisione di sicurezza M2).
    nsExec::ExecToLog '"$PowerShell" -NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File "$INSTDIR\installer\regola_firewall.ps1" -Modalita Locale -Cartella "$INSTDIR"'
    Pop $0
  ${EndIf}

  ; 5. Aggiornamento: si riapre la barra (il setup l'aveva chiusa). Alla prima installazione la apre la
  ;    configurazione guidata, se l'utente lascia «Avvia Call Bridge Translator adesso».
  ${If} $Aggiornamento == "1"
    Exec '"$INSTDIR\python\pythonw.exe" "$INSTDIR\voice_bridge.py"'
  ${EndIf}
  SetAutoClose true
SectionEnd

!insertmacro MUI_FUNCTION_DESCRIPTION_BEGIN
  !insertmacro MUI_DESCRIPTION_TEXT ${SecBase} "$(DESC_BASE)"
  !insertmacro MUI_DESCRIPTION_TEXT ${SecOllama} "$(DESC_OLLAMA)"
  !insertmacro MUI_DESCRIPTION_TEXT ${SecDesktop} "$(DESC_DESKTOP)"
  !insertmacro MUI_DESCRIPTION_TEXT ${SecFirewall} "$(DESC_FIREWALL)"
!insertmacro MUI_FUNCTION_DESCRIPTION_END

Section "Uninstall"
  Call un.TrovaPowerShell
  System::Call 'Kernel32::SetEnvironmentVariable(t "CB_CARTELLA", t "$INSTDIR")'
  nsExec::ExecToLog `"$PowerShell" -NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -Command "Get-CimInstance Win32_Process | Where-Object { $$_.ExecutablePath -and $$_.ExecutablePath.StartsWith($$env:CB_CARTELLA + '\python\', [StringComparison]::OrdinalIgnoreCase) } | ForEach-Object { Stop-Process -Id $$_.ProcessId -Force -ErrorAction SilentlyContinue }"`
  Pop $0
  ; Le impostazioni, il glossario e le voci scaricate in %APPDATA%\CallBridgeTranslator restano: sono tuoi.
  Delete "$DESKTOP\${NOME}.lnk"
  RMDir /r "$SMPROGRAMS\${NOME}"
  ; Solo se la cartella è davvero quella di Call Bridge Translator (mai una cartella scelta male, come C:\).
  ${If} ${FileExists} "$INSTDIR\voice_bridge.py"
    RMDir /r "$INSTDIR"
  ${EndIf}
  DeleteRegKey HKCU "${CHIAVE_DISINSTALLA}"
  DeleteRegKey HKCU "${CHIAVE_DISINSTALLA_CALLBRIDGE}"
  DeleteRegKey HKCU "${CHIAVE_DISINSTALLA_VECCHIA}"
  DeleteRegKey HKCU "Software\CallBridgeTranslator"
  DeleteRegKey HKCU "Software\CallBridge"
  DeleteRegKey HKCU "Software\VoiceBridge"
SectionEnd
