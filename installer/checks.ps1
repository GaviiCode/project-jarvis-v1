# Explains setup problems in plain words, and checks an installed JARVIS for faults.
# Used by JarvisSetup.ps1 after keys.ps1. Keep this file in plain ASCII.

# ------------------------------------------------------------
# Setup steps
# ------------------------------------------------------------

# What the window shows, in order, and the headings setup.ps1 prints for each part.
$SetupStages = @(
    @{ Id = "pc"; Title = "Checking this PC"; Weight = 4; Steps = @("CHECKING PROJECT FILES", "CHOOSING OPTIONAL FEATURES", "CHECKING MICROSOFT VISUAL C++ RUNTIME") }
    @{ Id = "python"; Title = "Installing the brain (the largest download)"; Weight = 40; Steps = @("PREPARING PYTHON", "VALIDATING PYTHON VIRTUAL ENVIRONMENT", "CHECKING PYTHON DEPENDENCIES", "INSTALLING MISSING OR MISMATCHED PYTHON DEPENDENCIES", "VALIDATING PYTHON ENVIRONMENT") }
    @{ Id = "settings"; Title = "Preparing settings"; Weight = 1; Steps = @("PREPARING .ENV", "VALIDATING APRIL CONFIGURATION") }
    @{ Id = "voice"; Title = "Downloading April's voice"; Weight = 7; Steps = @("INSTALLING PIPER VOICE - en_US-lessac-high") }
    @{ Id = "hearing"; Title = "Downloading speech recognition"; Weight = 10; Steps = @("INSTALLING FASTER-WHISPER MODELS") }
    @{ Id = "offline"; Title = "Offline AI"; Weight = 10; Steps = @("CHECKING OFFLINE AI (OPTIONAL)") }
    @{ Id = "gui"; Title = "Building the JARVIS window"; Weight = 20; Steps = @("CHECKING NODE.JS / NPM", "PREPARING PORTABLE NODE.JS", "PREPARING GUI SOURCE", "CHECKING GUI DEPENDENCIES", "BUILDING GUI") }
    @{ Id = "hermes"; Title = "Hermes Agent"; Weight = 3; Steps = @("INSTALLING HERMES AGENT (OPTIONAL)") }
    @{ Id = "finish"; Title = "Final checks"; Weight = 5; Steps = @("TESTING BACKEND", "TURNING OFF AUTOMATIC START", "SETUP COMPLETE", "FINISHING UP") }
)

function Get-SetupStageId([string]$Heading) {
    foreach ($stage in $SetupStages) { if ($stage.Steps -contains $Heading) { return $stage.Id } }
    return ""
}

# ------------------------------------------------------------
# Problems during setup
# ------------------------------------------------------------

$ProblemTable = @(
    @{ Match = 'Insufficient installation-drive space|not enough space|No space left|ENOSPC|disk is full'
       Title = "There isn't enough free space"
       Fix = "Free some space on the drive that holds JARVIS, and on drive C. Then choose Try again." }
    @{ Match = 'SHA-256 verification failed|unexpectedly small'
       Title = "A download arrived damaged"
       Fix = "It was not used. Choose Try again to download it once more. If this repeats, turn off any VPN or download filter." }
    @{ Match = 'not validly signed'
       Title = "A download could not be trusted"
       Fix = "It was not run. Try again later or on another network." }
    @{ Match = 'Could not resolve|getaddrinfo|NameResolution|ENOTFOUND|ETIMEDOUT|ECONNRESET|Could not download|Check the internet|could not be downloaded|model download/validation failed|Max retries exceeded'
       Title = "A download didn't finish"
       Fix = "Check the internet connection. A VPN, firewall or work network can also block it. Then choose Try again. Finished parts are kept." }
    @{ Match = 'Access to the path|Access is denied|Permission denied|WinError 5|WinError 32|EPERM|EBUSY|being used by another process'
       Title = "Windows wouldn't let setup change a file"
       Fix = "Close JARVIS and its windows, pause your antivirus for a moment if it scans this folder, then choose Try again." }
    @{ Match = 'requirements\.txt installation failed|Python dependencies still do not match|pip check reported'
       Title = "Some of the brain's parts didn't install"
       Fix = "This is usually a dropped connection or a full drive. Check both, then choose Try again." }
    @{ Match = 'Python 3\.12|\.venv'
       Title = "Python could not be prepared"
       Fix = "An antivirus program may have blocked it. Allow this folder in your antivirus, then choose Try again." }
    @{ Match = 'Backend import test failed'
       Title = "JARVIS installed, but doesn't load yet"
       Fix = "The Microsoft Visual C++ runtime is often missing. Choose Try again, and accept the Windows permission question. If it repeats, use Copy report." }
    @{ Match = 'Required file missing|config\.json contains invalid JSON'
       Title = "Some JARVIS files are missing or damaged"
       Fix = "Run Install-JARVIS.bat again to download them." }
)

function Get-FriendlyProblem([string]$Message, [string]$LogTail) {
    # The message itself says most. The log is only used when it fits nothing.
    foreach ($text in @($Message, $LogTail)) {
        if (-not $text) { continue }
        foreach ($row in $ProblemTable) {
            if ($text -match $row.Match) { return [pscustomobject]@{ Title = $row.Title; Fix = $row.Fix } }
        }
    }
    return [pscustomobject]@{
        Title = "Setup stopped unexpectedly"
        Fix = "Choose Try again. Finished parts are kept. If it stops in the same place, use Copy report and send it to whoever gave you JARVIS."
    }
}

function Get-FolderProblem([string]$Root) {
    # Reasons JARVIS can't be installed here, before anything starts.
    if (-not [Environment]::Is64BitOperatingSystem -or $env:PROCESSOR_ARCHITECTURE -eq "ARM64") { return "JARVIS needs 64-bit Windows 10 or 11 on an Intel or AMD processor." }
    if ($Root.StartsWith("\\")) { return "JARVIS is in a network folder. Move it to a folder on this PC." }
    if ($Root -match '\\OneDrive') { return "This folder syncs with OneDrive, which breaks JARVIS. Move it elsewhere, such as C:\Apps." }
    $free = Get-FreeGB $Root
    if (-not (Test-Path -LiteralPath (Join-Path $Root ".venv\Scripts\python.exe")) -and $free -lt 12) {
        return "JARVIS needs 12 GB of free space here, and there is $free GB. Free some space first."
    }
    return ""
}

function Get-FreeGB([string]$Path) {
    return [math]::Round(([IO.DriveInfo]::new([IO.Path]::GetPathRoot($Path))).AvailableFreeSpace / 1GB, 1)
}

# ------------------------------------------------------------
# Checking an installed JARVIS
# ------------------------------------------------------------

function New-Check([string]$Title, [string]$State, [string]$Detail, [string]$Fix = "") {
    # State: ok, warn or bad. Fix: keys, repair, or "" when only the user can act.
    [pscustomobject]@{ Title = $Title; State = $State; Detail = $Detail; Fix = $Fix }
}

function Get-PortOwner([int]$Port) {
    $line = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $line) { return $null }
    $process = Get-Process -Id $line.OwningProcess -ErrorAction SilentlyContinue
    return [pscustomobject]@{ Id = $line.OwningProcess; Name = if ($process) { $process.ProcessName } else { "another program" } }
}

function Test-JarvisRunning {
    # Only JARVIS answers /health with its own provider status.
    try {
        $request = [Net.WebRequest]::Create("http://127.0.0.1:8000/health")
        $request.Timeout = 3000
        $request.Proxy = $null
        $reply = $request.GetResponse()
        try { return (New-Object IO.StreamReader $reply.GetResponseStream()).ReadToEnd() -match '"provider"' } finally { $reply.Close() }
    }
    catch { return $false }
}

function Get-GuiFolder([string]$Root) {
    $pathFile = Join-Path $Root ".runtime\jarvis-paths.env"
    if (Test-Path -LiteralPath $pathFile) {
        # ensure_gui.ps1 writes this file in the OEM code page.
        $encoding = [Text.Encoding]::GetEncoding([Globalization.CultureInfo]::CurrentCulture.TextInfo.OEMCodePage)
        foreach ($line in [IO.File]::ReadAllLines($pathFile, $encoding)) {
            if ($line -match '^JARVIS_GUI_ROOT=(.+)$' -and (Test-Path -LiteralPath (Join-Path $Matches[1] "package.json"))) { return $Matches[1] }
        }
    }
    return Join-Path $Root ".dependencies\gui"
}

function Get-PythonReport([string]$Root) {
    $python = Join-Path $Root ".venv\Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $python)) { return $null }
    $start = New-Object Diagnostics.ProcessStartInfo
    $start.FileName = $python
    $start.Arguments = '"{0}" "{1}"' -f (Join-Path $Root "installer\check_python.py"), (Join-Path $Root "requirements.txt")
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardOutput = $true
    try {
        $process = [Diagnostics.Process]::Start($start)
        $reading = $process.StandardOutput.ReadToEndAsync()
        if (-not $process.WaitForExit(40000)) { $process.Kill(); return $null }
        return $reading.Result | ConvertFrom-Json
    }
    catch { return $null }
}

function Get-JarvisChecks([string]$Root) {
    # One result at a time, so that the window can show them as they arrive.
    $envPath = Join-Path $Root ".env"
    $values = Read-EnvValues $envPath

    $free = Get-FreeGB $Root
    $systemFree = Get-FreeGB ($env:SystemDrive + "\")
    if ($free -lt 2) { New-Check "Free space" "bad" "Only $free GB is free where JARVIS is installed. Free at least 2 GB." }
    elseif ($systemFree -lt 2) { New-Check "Free space" "warn" "Only $systemFree GB is free on drive $env:SystemDrive. Windows and JARVIS can fail or slow down. Free at least 2 GB." }
    else { New-Check "Free space" "ok" "$free GB free." }

    $online = (Invoke-KeyRequest "http://www.msftconnecttest.com/connecttest.txt" @{}).Status -eq 200
    if ($online) { New-Check "Internet" "ok" "Connected." }
    else { New-Check "Internet" "bad" "Not connected. Check the network, VPN or firewall." }

    $vc = Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64" -ErrorAction SilentlyContinue
    if ($vc -and $vc.Installed -eq 1 -and $vc.Minor -ge 40) { New-Check "Visual C++ runtime" "ok" "Installed." }
    else { New-Check "Visual C++ runtime" "bad" "Missing. Speech can't load without it." "repair" }

    $report = Get-PythonReport $Root
    if (-not $report) { New-Check "Python and packages" "bad" "JARVIS's Python is missing or doesn't run." "repair" }
    elseif (@($report.missing).Count) { New-Check "Python and packages" "bad" "Missing or wrong: $((@($report.missing) | Select-Object -First 5) -join ', ')." "repair" }
    else { New-Check "Python and packages" "ok" "Everything is in place." }

    $voice = Join-Path $Root "models\tts\en_US-lessac-high.onnx"
    if ((Test-Path -LiteralPath $voice) -and (Get-Item -LiteralPath $voice).Length -ge 100MB -and (Test-Path -LiteralPath "$voice.json")) { New-Check "April's voice" "ok" "Installed." }
    else { New-Check "April's voice" "bad" "The voice is missing or incomplete." "repair" }

    $missing = @("base", "small.en" | Where-Object {
        -not (Get-ChildItem -Path (Join-Path ([Management.Automation.WildcardPattern]::Escape($Root)) "models\stt\models--Systran--faster-whisper-$_\snapshots\*\model.bin") -ErrorAction SilentlyContinue)
    })
    if ($missing -contains "base") { New-Check "Speech recognition" "bad" "The speech model is missing." "repair" }
    elseif ($missing.Count) { New-Check "Speech recognition" "warn" "The more accurate backup model is missing." "repair" }
    else { New-Check "Speech recognition" "ok" "Installed." }

    $gui = Get-GuiFolder $Root
    $node = (Get-Command node.exe -ErrorAction SilentlyContinue) -or (Get-ChildItem -Path (Join-Path ([Management.Automation.WildcardPattern]::Escape($Root)) ".runtime\node-*\node.exe") -ErrorAction SilentlyContinue)
    if (-not (Test-Path -LiteralPath (Join-Path $gui "package.json"))) { New-Check "JARVIS window" "bad" "It isn't installed. Voice still works." "repair" }
    elseif (-not $node) { New-Check "JARVIS window" "bad" "Node.js is missing, and the window needs it." "repair" }
    elseif (-not (Test-Path -LiteralPath (Join-Path $gui "node_modules\.package-lock.json"))) { New-Check "JARVIS window" "bad" "Some of its parts are missing." "repair" }
    else { New-Check "JARVIS window" "ok" "Installed." }

    if (-not $report) { New-Check "Microphone" "warn" "Not checked, because Python isn't ready." }
    elseif ($report.microphone.name) { New-Check "Microphone" "ok" "$($report.microphone.name)." }
    else { New-Check "Microphone" "bad" "Windows has no microphone for April. Connect one, and allow desktop apps under Settings > Privacy > Microphone." }

    $running = Test-JarvisRunning
    foreach ($port in 8000, 8080) {
        $owner = Get-PortOwner $port
        $part = if ($port -eq 8000) { "JARVIS's engine" } else { "The JARVIS window" }
        if (-not $owner) { New-Check "Port $port" "ok" "Free." }
        elseif ($running -or ($port -eq 8080 -and $owner.Name -eq "node")) { New-Check "Port $port" "ok" "In use by JARVIS." }
        elseif ($port -eq 8000 -and $owner.Name -match '^python') { New-Check "Port $port" "warn" "JARVIS seems to be running but doesn't answer. Close the JARVIS BACKEND window and start it again." }
        else { New-Check "Port $port" "bad" "$part needs this port, but $($owner.Name) is using it. Close that program." }
    }

    $crashLog = Join-Path $Root ".runtime\backend_restarts.log"
    if ((Test-Path -LiteralPath $crashLog) -and (Get-Item -LiteralPath $crashLog).LastWriteTime -gt (Get-Date).AddDays(-7)) {
        $last = [string](Get-Content -LiteralPath $crashLog -Tail 1 -Encoding UTF8)
        New-Check "Recent crashes" "warn" "JARVIS restarted itself this week. Last entry: $last" "repair"
    }
    else { New-Check "Recent crashes" "ok" "None this week." }

    if (-not (Test-CanAnswer $values $Root)) {
        New-Check "Answering" "warn" "There is no Groq key, so April can only answer if offline AI is installed." "keys"
    }
    foreach ($service in Get-KeyServices) {
        $names = @(if ($service.Id -eq "groq") { Get-GroqNames $values } else { $service.Fields[0].Name })
        if (-not (Get-SavedKeyState $service.Id $values)) { continue }
        $number = 0
        foreach ($name in $names) {
            $number++
            $title = if ($names.Count -gt 1) { "$($service.Title) key $number" } else { $service.Title }
            $used = @{}
            foreach ($field in $service.Fields) { $used[$field.Name] = $values[$field.Name] }
            if ($service.Id -eq "groq") { $used = @{ GROQ_API_KEY = $values[$name] } }
            if (-not $online) { New-Check $title "warn" "Not tested, because there is no internet."; continue }
            $result = Test-ServiceKey $service.Id $used
            $state = @{ works = "ok"; rejected = "bad"; unchecked = "warn" }[$result.State]
            if ($service.Id -eq "chrome") { $state = "ok" }
            New-Check $title $state $result.Message $(if ($state -eq "bad") { "keys" } else { "" })
        }
    }
}
