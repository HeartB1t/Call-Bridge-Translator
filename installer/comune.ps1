<#
  Funzioni comuni agli script del setup di Call Bridge Translator: scaricamento e verifica della firma digitale.

  Perché la firma e non (solo) l'impronta SHA-256: VB-Audio, Ollama e python.org aggiornano i file allo stesso
  indirizzo, e un'impronta fissata oggi romperebbe il setup domani. La firma Authenticode invece resta: si accetta
  il file solo se Windows dice che la firma è valida E il firmatario è quello atteso. Un file manomesso o firmato
  da altri viene cancellato e non parte.
#>
$ErrorActionPreference = "Stop"
# I messaggi d'errore di Windows (in italiano: «può», «è») arrivano al riquadro del setup nella codifica della
# console (OEM, 850) ma il setup li legge in quella di Windows (1252): «pu•», «Š» nella prova sul portatile.
try { [Console]::OutputEncoding = [Text.Encoding]::GetEncoding([Globalization.CultureInfo]::CurrentCulture.TextInfo.ANSICodePage) } catch { }
$ProgressPreference = "SilentlyContinue"   # la barra di Invoke-WebRequest rallenta lo scaricamento di 10 volte
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 -bor [Net.SecurityProtocolType]::Tls13

# Dalla 2.0.0 «CallBridgeTranslator» (prima «CallBridge», fino alla 1.10 «VoiceBridge»). Se c'è ancora una
# cartella col nome di prima (la sposta l'app al primo avvio), si scrive lì, così il registro resta uno solo e
# passa intero nella cartella nuova.
$Registro = Join-Path $env:LOCALAPPDATA "CallBridgeTranslator\installazione.log"
if (-not (Test-Path (Join-Path $env:LOCALAPPDATA "CallBridgeTranslator"))) {
    foreach ($NomeDiPrima in @("CallBridge", "VoiceBridge")) {
        if (Test-Path (Join-Path $env:LOCALAPPDATA $NomeDiPrima)) {
            $Registro = Join-Path $env:LOCALAPPDATA "$NomeDiPrima\installazione.log"
            break
        }
    }
}
New-Item -ItemType Directory -Force -Path (Split-Path $Registro) | Out-Null

# Il setup legge l'uscita di questo script e la mostra nel suo riquadro «Dettagli»: lì le lettere accentate
# arriverebbero storpiate, quindi a schermo l'accento diventa un apostrofo ("userà" -> "usera'"), come si scrive
# l'italiano senza accenti; il registro resta in UTF-8 con gli accenti veri.
function Senza-Accenti([string]$Testo) {
    $Testo = $Testo.Replace([string][char]0x2026, "...").Replace([string][char]0xAB, '"').Replace([string][char]0xBB, '"')
    $Scomposto = $Testo.Normalize([Text.NormalizationForm]::FormD)
    $Uscita = New-Object Text.StringBuilder
    foreach ($Carattere in $Scomposto.ToCharArray()) {
        $Categoria = [Globalization.CharUnicodeInfo]::GetUnicodeCategory($Carattere)
        if ($Categoria -eq [Globalization.UnicodeCategory]::NonSpacingMark) {
            if ([int]$Carattere -eq 0x300 -or [int]$Carattere -eq 0x301) { [void]$Uscita.Append("'") }
            continue
        }
        if ([int]$Carattere -lt 128) { [void]$Uscita.Append($Carattere) } else { [void]$Uscita.Append("?") }
    }
    $Uscita.ToString()
}

function Scrivi([string]$Testo, [string]$Colore = "Gray") {
    Write-Host (Senza-Accenti $Testo) -ForegroundColor $Colore
    # Il registro è un aiuto, mai un motivo per fermare l'installazione: sul portatile era aperto da un altro
    # processo e Add-Content, con ErrorActionPreference = Stop, interrompeva tutto. Tre tentativi, poi si lascia.
    Nel-Registro ("{0:yyyy-MM-dd HH:mm:ss}  {1}" -f (Get-Date), $Testo)
}

function Nel-Registro([string]$Riga) {
    for ($Tentativo = 0; $Tentativo -lt 3; $Tentativo++) {
        try { Add-Content -Path $Registro -Value $Riga -Encoding UTF8 -ErrorAction Stop; return } catch { Start-Sleep -Milliseconds 200 }
    }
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
    $Impronta = Impronta-SHA256 $File
    Scrivi "  firma valida: $Soggetto  (SHA-256 $Impronta)" "Green"
}

# Solo classi .NET, niente moduli PowerShell caricati al volo: Expand-Archive e Get-FileHash vivono in moduli
# script (Microsoft.PowerShell.Archive, parte di Utility) che su alcuni Windows non si caricano
# (visto nella prima prova del setup in Windows Sandbox).
Add-Type -AssemblyName System.IO.Compression.FileSystem

function Estrai-Zip([string]$Zip, [string]$Destinazione) {
    if (Test-Path $Destinazione) { Remove-Item -Recurse -Force $Destinazione }
    # ExtractToDirectory (.NET 4.6.2+) rifiuta le voci con ".." che uscirebbero dalla cartella (zip slip).
    [IO.Compression.ZipFile]::ExtractToDirectory($Zip, $Destinazione)
}

function Impronta-SHA256([string]$File) {
    $Algoritmo = [Security.Cryptography.SHA256]::Create()
    $Flusso = [IO.File]::OpenRead($File)
    try { ([BitConverter]::ToString($Algoritmo.ComputeHash($Flusso))).Replace("-", "") }
    finally { $Flusso.Dispose(); $Algoritmo.Dispose() }
}

# Controllo iniziale: la verifica della firma è il cuore della sicurezza del setup. Se il comando non c'è,
# meglio fermarsi subito con un messaggio chiaro che scaricare qualcosa senza poterlo verificare.
function Controlla-Prerequisiti {
    try {
        Import-Module Microsoft.PowerShell.Security -ErrorAction Stop
        $Prova = Get-AuthenticodeSignature -FilePath (Join-Path $PSHOME "powershell.exe")
        if ($Prova.Status -ne "Valid") { throw "stato $($Prova.Status) sulla firma di powershell.exe" }
    } catch {
        throw "Windows non riesce a verificare le firme digitali ($($_.Exception.Message)): installazione fermata."
    }
}

# Programmi esterni (python, pip, nvidia-smi): in Windows PowerShell 5.1, con $ErrorActionPreference = "Stop",
# una qualsiasi riga scritta su stderr (anche un semplice avviso di pip) diventa un errore che ferma tutto.
# Qui dentro si guarda solo il codice di uscita ($LASTEXITCODE).
function Esegui-Esterno([scriptblock]$Blocco) {
    $Prima = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try { & $Blocco } finally { $ErrorActionPreference = $Prima }
}

# Lancia un programma e aspetta SOLO lui, con un tempo massimo. Start-Process -Wait in Windows PowerShell 5.1
# aspetta anche tutti i processi figli: l'installatore di Ollama alla fine avvia l'app Ollama, che resta aperta,
# e il setup restava fermo per sempre (seconda prova in Windows Sandbox).
function Avvia-E-Aspetta([string]$File, [string[]]$Argomenti = @(), [string]$Cartella = "", [int]$Minuti = 10) {
    $Opzioni = @{ FilePath = $File; PassThru = $true }
    if ($Argomenti.Count -gt 0) { $Opzioni.ArgumentList = $Argomenti }
    if ($Cartella) { $Opzioni.WorkingDirectory = $Cartella }
    $Processo = Start-Process @Opzioni
    if (-not $Processo.WaitForExit($Minuti * 60 * 1000)) {
        Scrivi "  $(Split-Path -Leaf $File) non ha finito in $Minuti minuti: proseguo senza aspettarlo." "Yellow"
        return $null
    }
    return $Processo.ExitCode
}

# ---- Regola del firewall «solo locale» di Call Bridge Translator (regole_firewall_voicebridge.ps1)
# Una regola lasciata da un'installazione precedente blocca pip e gli scaricamenti (prova della 1.7.9 e 1.7.10:
# «WinError 10051 rete non raggiungibile» e CUDA non installato). Il controllo che c'era nel .nsi non partiva:
# ora è qui, primo passo, con una riga nel registro per ogni esito.
$NomeRegolaFirewall = "Call Bridge Translator - blocco uscita non locale"
# Nomi di prima: «VoiceBridge» fino alla 1.10, «Call Bridge» dalla 1.11 alla 2.0.0 col nome vecchio.
$NomiRegolaFirewallVecchi = @("Call Bridge - blocco uscita non locale", "VoiceBridge - blocco uscita non locale")

function Regola-Firewall-Presente {
    # $true / $false; $null se non si riesce a saperlo. Conta anche le regole coi nomi di prima.
    $Esiti = @(Regola-Con-Nome $NomeRegolaFirewall; foreach ($Vecchio in $NomiRegolaFirewallVecchi) { Regola-Con-Nome $Vecchio })
    if ($Esiti -contains $true) { return $true }
    if ($Esiti -contains $null) { return $null }
    return $false
}

function Regola-Con-Nome([string]$NomeRegolaFirewall) {
    try {
        $Regole = Get-NetFirewallRule -DisplayName $NomeRegolaFirewall -ErrorAction Stop
        return [bool]$Regole
    } catch {
        if ($_.CategoryInfo.Category -eq "ObjectNotFound") { return $false }
    }
    try {
        $Uscita = (& netsh advfirewall firewall show rule "name=$NomeRegolaFirewall" 2>&1 | Out-String)
        if ($Uscita -match [regex]::Escape($NomeRegolaFirewall)) { return $true }
        if ($LASTEXITCODE -ne 0) { return $false }
    } catch { }
    return $null
}

function Codifica-Comando([string]$Testo) {
    [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($Testo))
}

function Comando-Togli-Regole {
    "foreach (`$N in @('$NomeRegolaFirewall', '" + ($NomiRegolaFirewallVecchi -join "', '") + "')) { " +
    "Get-NetFirewallRule -DisplayName `$N -ErrorAction SilentlyContinue | Remove-NetFirewallRule }"
}

function Togli-Regola-Firewall([string]$CartellaApp) {
    $Presente = Regola-Firewall-Presente
    if ($Presente -eq $false) {
        Scrivi "0/4 Firewall: nessuna regola di Call Bridge Translator da togliere." "Green"
        return "assente"
    }
    if ($Presente) {
        Scrivi "0/4 Firewall: c'e' la regola 'solo locale' di un'installazione precedente. La tolgo per gli scaricamenti: Windows chiede il permesso, rispondi Si'. Se l'opzione resta scelta, il setup la rimette alla fine." "Cyan"
    } else {
        Scrivi "0/4 Firewall: non riesco a sapere se c'e' la regola di Call Bridge Translator, provo a toglierla (Windows chiede il permesso)." "Yellow"
    }
    # Da amministratore gira SOLO questo comando fisso, scritto qui: nessuno script né python.exe presi dalla
    # cartella del programma, che qualunque programma dell'utente può modificare (revisione di sicurezza, M2).
    $Comando = Comando-Togli-Regole
    try {
        $Processo = Start-Process (Join-Path $PSHOME "powershell.exe") -Verb RunAs -WindowStyle Hidden -PassThru `
            -ArgumentList @("-NoProfile", "-NonInteractive", "-EncodedCommand", (Codifica-Comando $Comando))
    } catch {
        Scrivi "  Permesso di amministratore non concesso: la regola resta e gli scaricamenti saranno bloccati." "Yellow"
        return "rifiutato"
    }
    if (-not $Processo.WaitForExit(120000)) {
        Scrivi "  La rimozione della regola non e' finita in 2 minuti." "Yellow"
        return "tempo"
    }
    if (Regola-Firewall-Presente) {
        Scrivi "  La regola e' ancora presente." "Yellow"
        return "ancora"
    }
    Scrivi "  Regola del firewall tolta." "Green"
    return "tolta"
}
