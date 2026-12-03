<#
  Funzioni comuni agli script del setup di Voice Bridge: scaricamento e verifica della firma digitale.

  Perché la firma e non (solo) l'impronta SHA-256: VB-Audio, Ollama e python.org aggiornano i file allo stesso
  indirizzo, e un'impronta fissata oggi romperebbe il setup domani. La firma Authenticode invece resta: si accetta
  il file solo se Windows dice che la firma è valida E il firmatario è quello atteso. Un file manomesso o firmato
  da altri viene cancellato e non parte.
#>
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"   # la barra di Invoke-WebRequest rallenta lo scaricamento di 10 volte
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 -bor [Net.SecurityProtocolType]::Tls13

$Registro = Join-Path $env:LOCALAPPDATA "VoiceBridge\installazione.log"
New-Item -ItemType Directory -Force -Path (Split-Path $Registro) | Out-Null

function Scrivi([string]$Testo, [string]$Colore = "Gray") {
    Write-Host $Testo -ForegroundColor $Colore
    Add-Content -Path $Registro -Value ("{0:yyyy-MM-dd HH:mm:ss}  {1}" -f (Get-Date), $Testo) -Encoding UTF8
}

function Scarica([string[]]$Indirizzi, [string]$Destinazione) {
    foreach ($Url in $Indirizzi) {
        if (-not $Url.StartsWith("https://")) { throw "Solo HTTPS: $Url" }
        try {
            Scrivi "  scarico $Url"
            Invoke-WebRequest -Uri $Url -OutFile $Destinazione -UseBasicParsing -MaximumRedirection 3
            return $Url
        } catch {
            Scrivi "  non riuscito: $($_.Exception.Message)" "DarkYellow"
        }
    }
    throw "Nessun indirizzo ha funzionato per $(Split-Path -Leaf $Destinazione)"
}

function Verifica-Firma([string]$File, [string]$Firmatario) {
    $Firma = Get-AuthenticodeSignature -FilePath $File
    $Soggetto = if ($Firma.SignerCertificate) { $Firma.SignerCertificate.Subject } else { "(nessuna firma)" }
    if ($Firma.Status -ne "Valid" -or $Soggetto -notmatch $Firmatario) {
        Remove-Item -Force $File -ErrorAction SilentlyContinue
        throw "Firma NON valida per $(Split-Path -Leaf $File): stato $($Firma.Status), firmatario $Soggetto. File cancellato."
    }
    $Impronta = (Get-FileHash -Algorithm SHA256 $File).Hash
    Scrivi "  firma valida: $Soggetto  (SHA-256 $Impronta)" "Green"
}
