<#
  Mette o toglie la regola del firewall «solo locale» di Call Bridge Translator. Questo script gira SENZA privilegi:
  prepara un comando fisso e chiede l'amministratore solo per quello.

    regola_firewall.ps1 -Modalita Locale  -Cartella <cartella del programma>
    regola_firewall.ps1 -Modalita Rimuovi

  Perché così (revisione di sicurezza del 12 dicembre, M2): la cartella del programma è in %LOCALAPPDATA% e
  qualunque programma dell'utente può modificarla. Prima, da amministratore, giravano uno script preso da lì e il
  python.exe privato (che all'avvio esegue i file .pth di site-packages): un malware senza privilegi poteva
  metterci del codice e aspettare il prossimo «Sì» di Windows. Ora da amministratore gira solo il testo qui
  sotto, passato con -EncodedCommand; i percorsi dei due programmi da bloccare sono dati, tra apici.

  Codici di uscita: 0 fatto, 1 errore, 2 permesso negato, 3 tempo scaduto.
#>
param(
    [Parameter(Mandatory = $true)][ValidateSet("Locale", "Rimuovi")][string]$Modalita,
    [string]$Cartella = ""
)
. (Join-Path $PSScriptRoot "comune.ps1")

function Tra-Apici([string]$Testo) { "'" + $Testo.Replace("'", "''") + "'" }

$Comando = Comando-Togli-Regole
if ($Modalita -eq "Locale") {
    # python.exe (pip, collaudo) e pythonw.exe (barra e configurazione) del Python privato: è l'interprete vero,
    # non un venv, quindi non serve chiedere a Python quale sia (era il passo che lo eseguiva da amministratore).
    $Programmi = @("python.exe", "pythonw.exe") | ForEach-Object { Join-Path (Join-Path $Cartella "python") $_ } |
        Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | ForEach-Object { Tra-Apici (Get-Item -LiteralPath $_).FullName }
    if (-not $Programmi) { Scrivi "ERRORE: regola del firewall: python.exe non trovato in $Cartella" "Red"; exit 1 }
    $NonLoopback = "@('0.0.0.0-126.255.255.255', '128.0.0.0-255.255.255.255', '::', '::2-ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff')"
    $Comando += "; foreach (`$E in @(" + ($Programmi -join ", ") + ")) { New-NetFirewallRule -DisplayName " +
        (Tra-Apici $NomeRegolaFirewall) + " -Direction Outbound -Action Block -Program `$E -RemoteAddress $NonLoopback " +
        "-Profile Any -Description 'Call Bridge Translator in modalita solo locale' | Out-Null }"
}
try {
    $Processo = Start-Process (Join-Path $PSHOME "powershell.exe") -Verb RunAs -WindowStyle Hidden -PassThru `
        -ArgumentList @("-NoProfile", "-NonInteractive", "-EncodedCommand", (Codifica-Comando $Comando))
} catch {
    Scrivi "Regola del firewall: permesso di amministratore non concesso." "Yellow"
    exit 2
}
if (-not $Processo.WaitForExit(120000)) { Scrivi "Regola del firewall: tempo scaduto." "Yellow"; exit 3 }
$Presente = Regola-Firewall-Presente
if (($Modalita -eq "Locale" -and $Presente -eq $false) -or ($Modalita -eq "Rimuovi" -and $Presente)) {
    Scrivi "ERRORE: regola del firewall ($Modalita) non applicata." "Red"
    exit 1
}
Scrivi ("Regola del firewall: " + $(if ($Modalita -eq "Locale") { "messa (solo locale)." } else { "tolta." })) "Green"
exit 0
