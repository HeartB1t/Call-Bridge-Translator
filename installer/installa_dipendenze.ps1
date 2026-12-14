<#
  Passo del setup.exe (gira come utente, senza amministratore): tutto quello che serve a Call Bridge Translator per partire.

    1. Python 3.12 privato in <app>\python (pacchetto ufficiale python.org da NuGet: non tocca altri Python
       del PC, non va nel PATH). Si accetta solo se python.exe è firmato dalla Python Software Foundation.
    2. Librerie da requirements.lock con --require-hashes: ogni pacchetto deve avere l'impronta SHA-256 scritta
       nel lock, altrimenti pip si ferma.
    3. Librerie CUDA (requirements-cuda.lock) solo se c'è una scheda NVIDIA.
    4. Ollama, se manca (firma «Ollama» verificata), installato in modo silenzioso per questo utente.

  Il resto (cavi, microfono, cuffie, modelli, voci) lo fa la configurazione guidata, che il setup apre subito dopo.
  Registro: %LOCALAPPDATA%\CallBridgeTranslator\installazione.log (o la cartella col nome di prima, se c'è)
#>
param(
    [string]$Cartella = (Split-Path -Parent $PSScriptRoot),
    [switch]$SenzaOllama,
    [switch]$SoloOllama,  # dalla configurazione guidata, se Ollama manca: solo il passo 4, senza amministratore
    [switch]$Finestra   # solo per il collaudo: setup lanciato con /FINESTRA, la finestra aspetta Invio sugli errori
)
. (Join-Path $PSScriptRoot "comune.ps1")

$VersioniPython = @("3.12.10", "3.12.9", "3.12.8")
$Python = Join-Path $Cartella "python\python.exe"
$Temporanea = Join-Path $env:TEMP ("callbridge-setup-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Force -Path $Temporanea | Out-Null

try {
    Scrivi "=== Call Bridge Translator: installazione dei componenti ===" "Cyan"
    Controlla-Prerequisiti

    if (-not $SoloOllama) {
    # ---- 0. Regola del firewall di un'installazione precedente: prima di tutto, se no pip è bloccato
    Togli-Regola-Firewall $Cartella | Out-Null

    # ---- 1. Python privato
    if (Test-Path $Python) {
        Scrivi "1/4 Python già presente: $Python" "Green"
    } else {
        Scrivi "1/4 Python 3.12 (pacchetto ufficiale python.org)…" "Cyan"
        $Pacchetto = Join-Path $Temporanea "python.zip"
        Scarica ($VersioniPython | ForEach-Object { "https://www.nuget.org/api/v2/package/python/$_" }) $Pacchetto | Out-Null
        $Estratto = Join-Path $Temporanea "python"
        Estrai-Zip $Pacchetto $Estratto
        Verifica-Firma (Join-Path $Estratto "tools\python.exe") "Python Software Foundation"
        Move-Item (Join-Path $Estratto "tools") (Join-Path $Cartella "python")
        Esegui-Esterno { & $Python -m ensurepip --upgrade 2>&1 | Out-Null }
        if ($LASTEXITCODE -ne 0) { throw "ensurepip non riuscito" }
    }

    # ---- 2. Librerie
    Scrivi "2/4 Librerie (impronte SHA-256 verificate da pip)… qualche minuto." "Cyan"
    Esegui-Esterno {
        & $Python -m pip install --disable-pip-version-check --no-warn-script-location --require-hashes --progress-bar off `
            -r (Join-Path $Cartella "installer\requirements.lock") 2>&1 | ForEach-Object {
                $Riga = "$_"
                Nel-Registro $Riga
                if ($Riga -match "^(Collecting|Successfully|ERROR)") { Write-Host "  $(Senza-Accenti $Riga)" }
            }
    }
    if ($LASTEXITCODE -ne 0) { throw "pip non ha installato le librerie: vedi $Registro" }

    # ---- 3. CUDA solo con NVIDIA
    $NvidiaSmi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
    # Anche Sysnative: se questo PowerShell fosse a 32 bit, System32 sarebbe ridiretto a SysWOW64 (senza nvidia-smi).
    foreach ($Candidato in @("$env:SystemRoot\System32\nvidia-smi.exe", "$env:SystemRoot\Sysnative\nvidia-smi.exe")) {
        if (-not $NvidiaSmi) { $NvidiaSmi = Get-Item $Candidato -ErrorAction SilentlyContinue }
    }
    if ([Environment]::Is64BitOperatingSystem -and -not [Environment]::Is64BitProcess) {
        Scrivi "  Attenzione: PowerShell a 32 bit su Windows a 64 bit." "Yellow"
    }
    if ($NvidiaSmi) {
        # Get-Command dà .Source, Get-Item dà .FullName: prima il ripiego su System32 passava un percorso vuoto.
        $PercorsoSmi = if ($NvidiaSmi.Source) { $NvidiaSmi.Source } else { $NvidiaSmi.FullName }
        $Scheda = Esegui-Esterno { & $PercorsoSmi "--query-gpu=name,memory.total" "--format=csv,noheader" 2>$null | Select-Object -First 1 }
        Scrivi "3/4 Scheda NVIDIA trovata ($Scheda): librerie CUDA (circa 1 GB)…" "Cyan"
        Esegui-Esterno {
            & $Python -m pip install --disable-pip-version-check --no-warn-script-location --require-hashes --progress-bar off `
                -r (Join-Path $Cartella "installer\requirements-cuda.lock") 2>&1 | ForEach-Object { Nel-Registro "$_" }
        }
        if ($LASTEXITCODE -ne 0) { Scrivi "  CUDA non installato: Call Bridge Translator userà il processore (più lento)." "Yellow" }
    } else {
        Scrivi "3/4 Nessuna scheda NVIDIA: niente CUDA, Call Bridge Translator userà il processore." "Yellow"
    }

    }
    # ---- 4. Ollama
    $Ollama = Get-Command ollama -ErrorAction SilentlyContinue
    if (-not $Ollama) { $Ollama = Get-Item "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe" -ErrorAction SilentlyContinue }
    if ($Ollama) {
        Scrivi "4/4 Ollama già installato." "Green"
    } elseif ($SenzaOllama) {
        Scrivi "4/4 Ollama non installato (scelta del setup)." "Yellow"
    } else {
        Scrivi "4/4 Ollama (traduzione locale)…" "Cyan"
        $SetupOllama = Join-Path $Temporanea "OllamaSetup.exe"
        Scarica @("https://ollama.com/download/OllamaSetup.exe") $SetupOllama | Out-Null
        Verifica-Firma $SetupOllama "Ollama"
        $Codice = Avvia-E-Aspetta $SetupOllama @("/VERYSILENT", "/NORESTART", "/SUPPRESSMSGBOXES")
        if ($Codice -ne $null -and $Codice -ne 0) { throw "l'installatore di Ollama ha finito con il codice $Codice" }
        # L'installatore di Ollama alla fine apre la sua app con una finestra: l'utente non deve vederla. La si
        # chiude; la configurazione guidata riaccende il motore di Ollama nascosto (ollama serve) al passo 4.
        Start-Sleep -Seconds 3
        Get-Process -Name "ollama app", "ollama" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
        Scrivi "  Ollama installato. Il modello di traduzione si scarica nella configurazione guidata." "Green"
    }
    # Aggiornando la configurazione guidata non si riapre (prova finale 1.12.1: il registro diceva il contrario).
    Scrivi "=== Componenti pronti. ===" "Green"
    exit 0
} catch {
    Scrivi "ERRORE: $($_.Exception.Message)" "Red"
    Scrivi "Registro completo: $Registro. Puoi rilanciare il setup: riprende da dove si è fermato." "Yellow"
    if ($Finestra) { Read-Host "Premi Invio per chiudere" }
    exit 1
} finally {
    Remove-Item -Recurse -Force $Temporanea -ErrorAction SilentlyContinue
}
