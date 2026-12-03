<#
  Compila VoiceBridge-Setup-<versione>.exe (sul PC di sviluppo, una volta per versione).

    .\installatore\prepara_setup.ps1 -Versione 1.7

  Serve Inno Setup 6 (gratuito): se manca, lo installa con winget (pacchetto JRSoftware.InnoSetup).
  Il setup esce nella cartella "setup" accanto a quella di voicebridge, con la sua impronta SHA-256.
#>
param([string]$Versione = "1.7")
$ErrorActionPreference = "Stop"
$Iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
          "$env:ProgramFiles\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $Iscc) {
    Write-Host "Inno Setup 6 non trovato: lo installo con winget…" -ForegroundColor Cyan
    winget install --id JRSoftware.InnoSetup -e --accept-package-agreements --accept-source-agreements
    $Iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe") |
        Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $Iscc) { throw "Inno Setup non trovato neanche dopo winget: installalo da jrsoftware.org" }
}
& $Iscc "/DVersione=$Versione" (Join-Path $PSScriptRoot "VoiceBridge.iss")
if ($LASTEXITCODE -ne 0) { throw "ISCC non riuscito" }
$Setup = Join-Path (Split-Path -Parent (Split-Path -Parent $PSScriptRoot)) "setup\VoiceBridge-Setup-$Versione.exe"
$Impronta = (Get-FileHash -Algorithm SHA256 $Setup).Hash
Write-Host "Pronto: $Setup" -ForegroundColor Green
Write-Host "SHA-256: $Impronta"
Set-Content -Path "$Setup.sha256" -Value "$Impronta  $(Split-Path -Leaf $Setup)" -Encoding ASCII
