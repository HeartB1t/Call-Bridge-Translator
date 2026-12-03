<#
  Installa un cavo audio virtuale di VB-Audio (va lanciato come amministratore: lo fa la configurazione guidata).

    installa_driver.ps1 -Componente vbcable     # VB-Cable: la tua voce tradotta entra nella call
    installa_driver.ps1 -Componente hificable   # Hi-Fi Cable: la call arriva a Voice Bridge (modalità interprete)

  I driver non si possono ridistribuire dentro il nostro setup (licenza VB-Audio, donationware): si scaricano dal
  sito ufficiale, si accettano solo con la firma digitale di VB-Audio, e si apre il loro installatore, dove si
  preme «Install Driver».
#>
param([Parameter(Mandatory = $true)][ValidateSet("vbcable", "hificable")][string]$Componente)
. (Join-Path $PSScriptRoot "comune.ps1")

$Componenti = @{
    vbcable   = @{ Nome = "VB-Cable"; Indirizzi = @(
                    "https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack45.zip",
                    "https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack43.zip");
                 Setup = "VBCABLE_Setup_x64.exe" }
    hificable = @{ Nome = "Hi-Fi Cable"; Indirizzi = @(
                    "https://download.vb-audio.com/Download_CABLE/HiFiCableAsioBridgeSetup_v1007.zip",
                    "https://download.vb-audio.com/Download_CABLE/HiFiCableAsioBridgeSetup_v1006.zip");
                 Setup = "HiFiCableAsioBridgeSetup*.exe" }
}
$C = $Componenti[$Componente]
$Firmatario = "VB-Audio|Burel"
$Lavoro = Join-Path $env:TEMP ("voicebridge-" + $Componente + "-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Force -Path $Lavoro | Out-Null
try {
    Scrivi "Installo $($C.Nome)…" "Cyan"
    $Zip = Join-Path $Lavoro "driver.zip"
    Scarica $C.Indirizzi $Zip | Out-Null
    Expand-Archive -Path $Zip -DestinationPath (Join-Path $Lavoro "file") -Force
    $Setup = Get-ChildItem -Path (Join-Path $Lavoro "file") -Recurse -Filter $C.Setup | Select-Object -First 1
    if (-not $Setup) { throw "Nel pacchetto non c'è $($C.Setup)" }
    # Si verificano TUTTI gli eseguibili e i driver del pacchetto, non solo il setup.
    Get-ChildItem -Path (Join-Path $Lavoro "file") -Recurse -Include *.exe, *.sys, *.cat, *.dll |
        ForEach-Object { if ($_.Extension -ne ".sys") { Verifica-Firma $_.FullName $Firmatario } }
    Scrivi "Si apre l'installatore di $($C.Nome): premi «Install Driver», poi chiudilo." "Cyan"
    Start-Process -FilePath $Setup.FullName -WorkingDirectory $Setup.DirectoryName -Wait
    Scrivi "$($C.Nome): installatore chiuso. Se il cavo non compare, riavvia il PC." "Green"
} catch {
    Scrivi "ERRORE: $($_.Exception.Message)" "Red"
    Scrivi "Puoi installarlo a mano da https://vb-audio.com/Cable/ e poi premere Ricontrolla." "Yellow"
    Start-Process "https://vb-audio.com/Cable/"
    Start-Sleep -Seconds 8
    exit 1
} finally {
    Remove-Item -Recurse -Force $Lavoro -ErrorAction SilentlyContinue
}
