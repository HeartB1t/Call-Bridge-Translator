<#
  Call Bridge — regole del firewall di Windows (barriera esterna, oltre alla guardia di rete interna).

  Uso (PowerShell come amministratore, dalla cartella del progetto):
    .\regole_firewall_voicebridge.ps1 -Modalita Locale     # Python di Call Bridge può parlare solo con 127.0.0.1 / ::1
    .\regole_firewall_voicebridge.ps1 -Modalita Rimuovi    # toglie la regola (serve per scaricare i modelli o usare il cloud)
    .\regole_firewall_voicebridge.ps1 -Modalita Stato

  Funziona bloccando in uscita tutti gli indirizzi TRANNE il loopback, solo per il python.exe del venv.
  Le regole di blocco vincono sulle regole di permesso: nessun'altra regola può riaprire il traffico.
#>
param(
    [Parameter(Mandatory = $true)][ValidateSet("Locale", "Rimuovi", "Stato")][string]$Modalita,
    [string]$Python = (Join-Path $PSScriptRoot ".venv\Scripts\python.exe")
)

$Nome = "Call Bridge - blocco uscita non locale"
# Fino alla 1.10 la regola si chiamava così: si toglie sempre anche questa, e Stato la mostra.
$NomeVecchio = "VoiceBridge - blocco uscita non locale"
$Nomi = @($Nome, $NomeVecchio)
$NonLoopback = @(
    "0.0.0.0-126.255.255.255", "128.0.0.0-255.255.255.255",
    "::", "::2-ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff"
)

switch ($Modalita) {
    "Locale" {
        if (-not (Test-Path $Python)) { throw "python.exe non trovato: $Python (crea prima il venv)" }
        $Reale = (Get-Item $Python).FullName
        foreach ($N in $Nomi) { Get-NetFirewallRule -DisplayName $N -ErrorAction SilentlyContinue | Remove-NetFirewallRule }
        # Il python.exe del venv è un launcher: blocchiamo anche l'interprete base che esegue davvero il codice.
        $Base = & $Reale -c "import sys; print(sys._base_executable)"
        # E pythonw.exe accanto a ciascuno: è quello con cui girano la barra e la configurazione. Prima della
        # 1.7.10 la regola copriva solo python.exe, cioè pip e il collaudo, e non l'app.
        $Programmi = @($Reale, $Base)
        foreach ($Exe in @($Reale, $Base)) {
            $Senza = Join-Path (Split-Path -Parent $Exe) "pythonw.exe"
            if (Test-Path $Senza) { $Programmi += (Get-Item $Senza).FullName }
        }
        foreach ($Exe in $Programmi | Where-Object { $_ } | Select-Object -Unique) {
            New-NetFirewallRule -DisplayName $Nome -Direction Outbound -Action Block -Program $Exe `
                -RemoteAddress $NonLoopback -Profile Any -Description "Call Bridge in modalità solo locale" | Out-Null
            Write-Host "Bloccato il traffico non locale di: $Exe"
        }
        Write-Host "Ricorda: anche l'interprete base è bloccato per tutti i progetti Python che lo usano."
    }
    "Rimuovi" {
        foreach ($N in $Nomi) { Get-NetFirewallRule -DisplayName $N -ErrorAction SilentlyContinue | Remove-NetFirewallRule }
        Write-Host "Regola rimossa."
    }
    "Stato" {
        $Regole = foreach ($N in $Nomi) { Get-NetFirewallRule -DisplayName $N -ErrorAction SilentlyContinue }
        if ($Regole) {
            $Regole | ForEach-Object { ($_ | Get-NetFirewallApplicationFilter).Program }
        } else { Write-Host "Nessuna regola attiva." }
    }
}
