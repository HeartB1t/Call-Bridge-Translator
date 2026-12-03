; Setup di Voice Bridge (Inno Setup 6). Si compila con prepara_setup.ps1.
;
; Passi visti dall'utente:
;   1. Benvenuto e cartella (per utente, senza amministratore)
;   2. Opzioni: installare Ollama se manca, icona sul desktop, regola del firewall
;   3. Copia dei file
;   4. Componenti: Python privato, librerie con impronte, CUDA se c'è NVIDIA, Ollama (installa_dipendenze.ps1)
;   5. Configurazione guidata (configura_voicebridge.py): PC, cavi VB-Audio, microfono e cuffie con prova,
;      modello di traduzione, voci, istruzioni Zoom/Teams/Meet
;   6. Fine
; I driver VB-Audio NON sono dentro il setup (licenza): li scarica e verifica la configurazione guidata.

#define Nome "Voice Bridge"
#ifndef Versione
  #define Versione "1.7"
#endif

[Setup]
AppId={{6E1C2B7A-4D3F-4C55-9E0B-5A1F0C2D7B11}
AppName={#Nome}
AppVersion={#Versione}
AppPublisher=Voice Bridge
DefaultDirName={localappdata}\Programs\VoiceBridge
DefaultGroupName={#Nome}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\..\setup
OutputBaseFilename=VoiceBridge-Setup-{#Versione}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
UninstallDisplayName={#Nome}
SetupLogging=yes

[Languages]
Name: "it"; MessagesFile: "compiler:Languages\Italian.isl"

[Tasks]
Name: "ollama"; Description: "Installa Ollama (traduzione sul tuo PC) se non c'è già"; Flags: checkedonce
Name: "desktop"; Description: "Icona sul desktop"; Flags: unchecked
Name: "firewall"; Description: "Regola del firewall: Voice Bridge può parlare solo con questo PC (chiede l'amministratore)"; Flags: unchecked

[Files]
Source: "..\*"; DestDir: "{app}"; Excludes: "\.git\*,\.gitignore,__pycache__,*.pyc,\installatore\Output\*,\.venv\*,\python\*"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\{#Nome}"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\voice_bridge.py"""; WorkingDir: "{app}"
Name: "{group}\Configura {#Nome}"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\configura_voicebridge.py"""; WorkingDir: "{app}"
Name: "{group}\Controllo di {#Nome}"; Filename: "{app}\python\python.exe"; Parameters: """{app}\collaudo\collaudo_voicebridge.py"" controlla"; WorkingDir: "{app}"
Name: "{group}\Disinstalla {#Nome}"; Filename: "{uninstallexe}"
Name: "{userdesktop}\{#Nome}"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\voice_bridge.py"""; WorkingDir: "{app}"; Tasks: desktop

[Run]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\installatore\installa_dipendenze.ps1"" -Cartella ""{app}"" {code:OpzioneOllama}"; StatusMsg: "Installo Python, librerie e Ollama (qualche minuto)…"; Flags: waituntilterminated
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -Command ""Start-Process powershell -Verb RunAs -Wait -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-File','\""{app}\regole_firewall_voicebridge.ps1\""','-Modalita','Locale','-Python','\""{app}\python\python.exe\""'"""; StatusMsg: "Regola del firewall…"; Flags: waituntilterminated runhidden; Tasks: firewall
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\configura_voicebridge.py"""; WorkingDir: "{app}"; StatusMsg: "Configurazione guidata…"; Flags: waituntilterminated

[UninstallDelete]
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}"

[Code]
function OpzioneOllama(Param: String): String;
begin
  if WizardIsTaskSelected('ollama') then Result := '' else Result := '-SenzaOllama';
end;
