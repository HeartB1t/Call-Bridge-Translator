<#
  Installa un cavo audio virtuale di VB-Audio (va lanciato come amministratore: lo fa la configurazione guidata).

    installa_driver.ps1 -Componente vbcable     # VB-Cable: la tua voce tradotta entra nella call
    installa_driver.ps1 -Componente hificable   # Hi-Fi Cable: la call arriva a Call Bridge Translator (modalità interprete)

  I driver non si possono ridistribuire dentro il nostro setup (licenza VB-Audio, donationware): si scaricano dal
  sito ufficiale e si accettano solo con la firma digitale di VB-Audio.
    - VB-Cable: installazione silenziosa (-i -h). La pagina licenze di VB-Audio lo permette esplicitamente per il
      pacchetto VB-CABLE base («deployed through a silent installation process»), purché l'utente sappia che è un
      software VB-Audio donationware (www.vb-cable.com): lo dice la configurazione guidata. Resta solo la
      domanda di Windows per installare un driver, che non si può togliere. Se il silenzioso non va, si apre
      il loro installatore.
    - Hi-Fi Cable: quel permesso non lo copre, quindi si apre il loro installatore e si preme «Install Driver».
    - VB-Cable A+B e C+D non si usano: la licenza ne vieta l'inclusione in altri prodotti.

  Firme accettate: eseguibili e librerie firmati da Vincent Burel (l'autore di VB-Audio); il catalogo del driver
  (.cat) firmato da Burel oppure da «Microsoft Windows Hardware Compatibility Publisher», che è l'attestazione
  WHQL di Microsoft normale per i driver di Windows 10/11 (prima della 1.7.2 veniva rifiutato per errore).

  Quale pacchetto: VB-Audio cambia il nome del file a ogni versione (Pack45 -> Pack46...). Si legge la pagina
  ufficiale e se ne prende SOLO il nome del file, che deve corrispondere a uno schema fisso; l'indirizzo si
  ricostruisce sempre su download.vb-audio.com. Così una pagina alterata non può mandarci altrove, e il file
  deve comunque avere la firma VB-Audio. Se la pagina non si legge, si provano i nomi noti.

  Codici di uscita: 0 installato, 1 errore (il motivo è nel registro, riga "ERRORE:").
#>
param([Parameter(Mandatory = $true)][ValidateSet("vbcable", "hificable")][string]$Componente)
. (Join-Path $PSScriptRoot "comune.ps1")

$Base = "https://download.vb-audio.com/Download_CABLE/"
$Componenti = @{
    vbcable   = @{ Nome = "VB-Cable"; Pagina = "https://vb-audio.com/Cable/"
                   Schema = "VBCABLE_Driver_Pack(\d{2,3})\.zip"
                   Noti = @("VBCABLE_Driver_Pack46.zip", "VBCABLE_Driver_Pack45.zip", "VBCABLE_Driver_Pack43.zip")
                   Setup = "VBCABLE_Setup_x64.exe"; Silenzioso = $true }
    hificable = @{ Nome = "Hi-Fi Cable"; Pagina = "https://vb-audio.com/Cable/"
                   Schema = "HiFiCableAsioBridgeSetup_v(\d{3,5})\.zip"
                   Noti = @("HiFiCableAsioBridgeSetup_v1007.zip", "HiFiCableAsioBridgeSetup_v1006.zip")
                   Setup = "HiFiCableAsioBridgeSetup*.exe"; Silenzioso = $false }
}
$C = $Componenti[$Componente]

function Trova-Pacchetti($C) {
    $Nomi = @()
    try {
        $Html = (Invoke-WebRequest -Uri $C.Pagina -UseBasicParsing -MaximumRedirection 2 -TimeoutSec 20).Content
        $Nomi = [regex]::Matches($Html, $C.Schema) |
            Sort-Object { [int]$_.Groups[1].Value } -Descending |
            ForEach-Object { $_.Value } | Select-Object -Unique
        if ($Nomi) { Scrivi "  sul sito: $($Nomi -join ', ')" }
    } catch {
        Scrivi "  pagina di VB-Audio non letta ($($_.Exception.Message)): provo i pacchetti noti" "DarkYellow"
    }
    @($Nomi) + @($C.Noti) | Select-Object -Unique | ForEach-Object { $Base + $_ }
}
$Firmatario = "^CN=(`"?)(VB-Audio|BUREL VINCENT|Vincent Burel)"
$FirmatarioCatalogo = "^CN=Microsoft Windows Hardware Compatibility Publisher,|$Firmatario"
# Scaricamento, verifica ed esecuzione in una cartella che può toccare SOLO l'amministratore (revisione di
# sicurezza, M2): in %TEMP% dell'utente un altro suo programma poteva cambiare il file o metterci una DLL tra la
# verifica della firma e l'avvio da amministratore. Nome a caso sotto C:\Windows\Temp, eredità tolta, accesso solo
# ad Amministratori e SYSTEM; si controlla che sia una cartella nuova e vera (non un collegamento).
$Lavoro = Join-Path $env:SystemRoot ("Temp\callbridge-" + $Componente + "-" + [guid]::NewGuid().ToString("N"))
$Cartella = New-Item -ItemType Directory -Path $Lavoro -ErrorAction Stop
if ($Cartella.Attributes -band [IO.FileAttributes]::ReparsePoint) { Scrivi "ERRORE: cartella di lavoro non sicura" "Red"; exit 1 }
& icacls.exe $Lavoro /inheritance:r /grant:r "*S-1-5-32-544:(OI)(CI)F" "*S-1-5-18:(OI)(CI)F" | Out-Null
if ($LASTEXITCODE -ne 0) { Scrivi "ERRORE: non riesco a proteggere la cartella di lavoro" "Red"; Remove-Item -Recurse -Force $Lavoro -ErrorAction SilentlyContinue; exit 1 }
try {
    Scrivi "Installo $($C.Nome)…" "Cyan"
    Controlla-Prerequisiti
    $Zip = Join-Path $Lavoro "driver.zip"
    Scarica (Trova-Pacchetti $C) $Zip | Out-Null
    Estrai-Zip $Zip (Join-Path $Lavoro "file")
    $Setup = Get-ChildItem -Path (Join-Path $Lavoro "file") -Recurse -Filter $C.Setup | Select-Object -First 1
    if (-not $Setup) { throw "Nel pacchetto non c'è $($C.Setup)" }
    # Si verificano TUTTI gli eseguibili e i driver del pacchetto, non solo il setup.
    Get-ChildItem -Path (Join-Path $Lavoro "file") -Recurse -Include *.exe, *.sys, *.cat, *.dll |
        ForEach-Object {
            if ($_.Extension -eq ".cat") { Verifica-Firma $_.FullName $FirmatarioCatalogo }
            elseif ($_.Extension -ne ".sys") { Verifica-Firma $_.FullName $Firmatario }
        }
    $Codice = $null
    if ($C.Silenzioso) {
        Scrivi "Installo $($C.Nome) (Windows può chiedere conferma per il driver: rispondi Installa)…" "Cyan"
        $Codice = Avvia-E-Aspetta $Setup.FullName @("-i", "-h") $Setup.DirectoryName 5
        if ($Codice -ne 0) { Scrivi "  installazione silenziosa non riuscita (codice $Codice)." "Yellow" }
    }
    if ($Codice -ne 0) {
        Scrivi "Si apre l'installatore di $($C.Nome): premi «Install Driver», poi chiudilo." "Cyan"
        Avvia-E-Aspetta $Setup.FullName @() $Setup.DirectoryName 15 | Out-Null
    }
    Scrivi "$($C.Nome): installazione finita." "Green"
    exit 0
} catch {
    Scrivi "ERRORE: $($_.Exception.Message)" "Red"
    exit 1
} finally {
    Remove-Item -Recurse -Force $Lavoro -ErrorAction SilentlyContinue
}
