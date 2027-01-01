# ============================================================
# APRIL - PORTABLE SETUP SCRIPT
# ============================================================

param(
    # Used by the JARVIS Setup window: never ask, and install only the chosen extras.
    [switch]$Unattended,
    [switch]$WithOfflineAI,
    [switch]$WithNmap,
    [switch]$WithBloodBrowser,
    [switch]$WithHermes,
    # Progress for the window, one JSON object per line.
    [string]$EventFile
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
$ProgressPreference = "SilentlyContinue"

$AprilRoot = (Resolve-Path (Split-Path -Parent $MyInvocation.MyCommand.Path)).Path
$DependencyRoot = Join-Path $AprilRoot ".dependencies"
$configuredGuiRoot = $env:JARVIS_GUI_ROOT
$siblingGuiRoot = Join-Path (Split-Path $AprilRoot -Parent) "holo-listener-aid"
if (-not (Test-Path -LiteralPath (Join-Path $siblingGuiRoot "package.json"))) {
    $siblingGuiRoot = $null
}
$GuiRoot = if ($configuredGuiRoot) {
    [System.IO.Path]::GetFullPath($configuredGuiRoot)
} elseif ($siblingGuiRoot) {
    $siblingGuiRoot
} else {
    Join-Path $DependencyRoot "gui"
}
$GuiRepository = if ($env:JARVIS_GUI_REPOSITORY) {
    $env:JARVIS_GUI_REPOSITORY
} else {
    "https://github.com/GaviiCode/holo-listener-aid.git"
}
# ============================================================
# INSTALLATION STORAGE AND ENVIRONMENT MANAGEMENT
# ============================================================

$script:AprilEnvironmentNames = @(
    "TEMP",
    "TMP",
    "TMPDIR",
    "PIP_CACHE_DIR",
    "npm_config_cache",
    "HF_HOME",
    "HUGGINGFACE_HUB_CACHE",
    "TORCH_HOME",
    "XDG_CACHE_HOME",
    "PATH"
)

$script:AprilOriginalEnvironment = @{}

foreach ($name in $script:AprilEnvironmentNames) {
    $script:AprilOriginalEnvironment[$name] =
        [Environment]::GetEnvironmentVariable($name, "Process")
}

function Restore-AprilEnvironment {
    foreach ($name in $script:AprilEnvironmentNames) {
        $value = $script:AprilOriginalEnvironment[$name]
        $path = "Env:$name"

        if ($null -eq $value) {
            Remove-Item -Path $path -ErrorAction SilentlyContinue
        }
        else {
            Set-Item -Path $path -Value $value -ErrorAction SilentlyContinue
        }
    }
}

function Send-SetupEvent {
    # Tell the JARVIS Setup window what is happening.
    param([string]$Kind, [string]$Text = "", [string]$Path = "")

    if (-not $EventFile) { return }
    $line = ConvertTo-Json -Compress -InputObject @{ kind = $Kind; text = $Text; path = $Path }
    for ($attempt = 1; $attempt -le 5; $attempt++) {
        try {
            [System.IO.File]::AppendAllText($EventFile, $line + "`n")
            return
        }
        catch { Start-Sleep -Milliseconds 50 }
    }
}

function Confirm-Extra {
    # Ask in the console, or use what was chosen in the window.
    param([string]$Question, [bool]$Chosen)

    if ($Unattended) { return $Chosen }
    return (Read-Host "$Question (Y/N)") -match "^(y|yes)$"
}

if ($Unattended) {
    # A hidden question would wait forever. Git's own sign-in window still opens.
    $env:GIT_TERMINAL_PROMPT = "0"
    $env:PIP_NO_INPUT = "1"
}

# Restore the caller's environment if setup terminates unexpectedly.
trap {
    Write-Host ""
    Write-Host "[ERROR] $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "Setup stopped at line $($_.InvocationInfo.ScriptLineNumber). It is safe to run setup.bat again."
    Send-SetupEvent "error" $_.Exception.Message
    Restore-AprilEnvironment
    exit 1
}

Write-Host "`n[STORAGE] Preparing installation storage..." -ForegroundColor Cyan

$InstallRoot = Join-Path $AprilRoot ".install-temp"

$TempRoot = Join-Path $InstallRoot "temp"
$PipCache = Join-Path $InstallRoot "pip-cache"
$NpmCache = Join-Path $InstallRoot "npm-cache"
$HFCache = Join-Path $InstallRoot "huggingface-cache"
$DownloadRoot = Join-Path $InstallRoot "downloads"

$storageFolders = @(
    $TempRoot,
    $PipCache,
    $NpmCache,
    $HFCache,
    $DownloadRoot
)

foreach ($folder in $storageFolders) {
    New-Item -ItemType Directory -Force -Path $folder |
        Out-Null
}

$env:TEMP = $TempRoot
$env:TMP = $TempRoot
$env:TMPDIR = $TempRoot
$env:PIP_CACHE_DIR = $PipCache
$env:npm_config_cache = $NpmCache
$env:HF_HOME = $HFCache
$env:HUGGINGFACE_HUB_CACHE = Join-Path $HFCache "hub"
$env:TORCH_HOME = Join-Path $HFCache "torch"
$env:XDG_CACHE_HOME = $HFCache

$driveRoot = [System.IO.Path]::GetPathRoot($AprilRoot)
$driveInfo = [System.IO.DriveInfo]::new($driveRoot)
$freeGB = [math]::Round($driveInfo.AvailableFreeSpace / 1GB, 2)

Write-Host "[STORAGE] Installation root: $AprilRoot"
Write-Host "[STORAGE] Available space: $freeGB GB"

# Most of the space is already used once the Python environment exists.
$neededGB = if (Test-Path -LiteralPath (Join-Path $AprilRoot ".venv\Scripts\python.exe")) { 2 } else { 12 }
if ($driveInfo.AvailableFreeSpace -lt $neededGB * 1GB) {
    throw "Insufficient installation-drive space. At least $neededGB GB is required; detected $freeGB GB."
}

Write-Host "[OK] Project-local temporary storage and caches prepared" -ForegroundColor Green


function Step($Message) {
    Send-SetupEvent "step" $Message
    Write-Host ""
    Write-Host "============================================================" -ForegroundColor Cyan
    Write-Host " $Message" -ForegroundColor Cyan
    Write-Host "============================================================" -ForegroundColor Cyan
}
function OK($Message)    { Write-Host "[OK] $Message" -ForegroundColor Green }
function Warn($Message) { Write-Host "[WARNING] $Message" -ForegroundColor Yellow }
function Report-Problem($Message) {
    # Something optional failed. Setup goes on, and the window lists it at the end.
    Warn $Message
    Send-SetupEvent "problem" $Message
}

function Receive-File {
    # Download with Windows' built-in curl, resuming after dropped connections.
    param(
        [Parameter(Mandatory=$true)][string]$Url,
        [Parameter(Mandatory=$true)][string]$OutFile
    )

    $curl = Join-Path $env:SystemRoot "System32\curl.exe"
    $attempts = 5
    $progress = if ($Unattended) { @("--silent", "--show-error") } else { @("--progress-bar") }
    Send-SetupEvent "download" (Split-Path -Leaf ($OutFile -replace '\.partial$', '')) $OutFile

    for ($attempt = 1; $attempt -le $attempts; $attempt++) {
        & $curl --fail --location @progress `
            --connect-timeout 30 --speed-limit 1000 --speed-time 60 `
            --continue-at - --output $OutFile $Url
        $code = $LASTEXITCODE
        if ($code -eq 0) { Send-SetupEvent "downloaded"; return }

        # 22, 33 and 36: the server refused the request or the resume, so start over.
        if ($code -in @(22, 33, 36) -and (Test-Path -LiteralPath $OutFile)) {
            Remove-Item -LiteralPath $OutFile
        }
        if ($attempt -lt $attempts) {
            Warn "Download interrupted (curl code $code). Retrying ($attempt of $($attempts - 1))..."
            Start-Sleep -Seconds (3 * $attempt)
        }
    }

    throw "Could not download $Url (curl code $code). Check the internet connection."
}

function Download-VerifiedFile {
    param(
        [Parameter(Mandatory=$true)][string]$Url,
        [Parameter(Mandatory=$true)][string]$Destination,
        [Parameter(Mandatory=$true)][long]$MinimumBytes,
        [string]$ExpectedSha256
    )

    $directory = Split-Path -Parent $Destination
    New-Item -ItemType Directory -Force -Path $directory | Out-Null

    if (Test-Path -LiteralPath $Destination) {
        $existing = Get-Item -LiteralPath $Destination
        $valid = $existing.Length -ge $MinimumBytes

        if ($valid -and $ExpectedSha256) {
            $actualHash = (Get-FileHash -LiteralPath $Destination -Algorithm SHA256).Hash.ToLowerInvariant()
            $valid = ($actualHash -eq $ExpectedSha256.ToLowerInvariant())
        }

        if ($valid) {
            OK "Existing file verified: $(Split-Path -Leaf $Destination)"
            return
        }

        $backupName = "$Destination.corrupt.$(Get-Date -Format 'yyyyMMddHHmmssfff')"
        Warn "Invalid existing file preserved as $backupName"
        Move-Item -LiteralPath $Destination -Destination $backupName
    }

    $partial = "$Destination.partial"

    if (Test-Path -LiteralPath $partial) {
        $interruptedName = "$partial.interrupted.$(Get-Date -Format 'yyyyMMddHHmmssfff')"
        Warn "Previous partial download preserved as $interruptedName"
        Move-Item -LiteralPath $partial -Destination $interruptedName
    }

    Write-Host "[DOWNLOAD] $(Split-Path -Leaf $Destination)"

    try {
        Receive-File -Url $Url -OutFile $partial

        if (-not (Test-Path -LiteralPath $partial)) {
            throw "Download did not create a file."
        }

        $downloaded = Get-Item -LiteralPath $partial

        if ($downloaded.Length -lt $MinimumBytes) {
            throw "Downloaded file is unexpectedly small ($($downloaded.Length) bytes)."
        }

        if ($ExpectedSha256) {
            $actualHash = (Get-FileHash -LiteralPath $partial -Algorithm SHA256).Hash.ToLowerInvariant()

            if ($actualHash -ne $ExpectedSha256.ToLowerInvariant()) {
                throw "SHA-256 verification failed for $(Split-Path -Leaf $Destination)."
            }
        }

        if (Test-Path -LiteralPath $Destination) {
            throw "Destination unexpectedly exists. Existing file has not been overwritten."
        }

        Move-Item -LiteralPath $partial -Destination $Destination
        OK "Downloaded and verified: $(Split-Path -Leaf $Destination)"
    }
    catch {
        if (Test-Path -LiteralPath $partial) {
            $failedName = "$partial.failed.$(Get-Date -Format 'yyyyMMddHHmmssfff')"

            try {
                Move-Item -LiteralPath $partial -Destination $failedName
                Warn "Failed download preserved as $failedName"
            }
            catch {
                Warn "Could not rename failed download. It remains at $partial"
            }
        }

        throw
    }
}

function Install-PortableZip {
    # Download a pinned archive and unpack it into the project-local .runtime
    # folder. The destination only appears once extraction has fully succeeded.
    param(
        [Parameter(Mandatory=$true)][string]$Url,
        [Parameter(Mandatory=$true)][string]$ArchiveName,
        [Parameter(Mandatory=$true)][string]$Sha256,
        [Parameter(Mandatory=$true)][string]$Destination
    )

    $runtimeFolder = Split-Path -Parent $Destination
    New-Item -ItemType Directory -Force -Path $runtimeFolder | Out-Null

    if (Test-Path -LiteralPath $Destination) {
        $brokenName = "$Destination.broken.$(Get-Date -Format 'yyyyMMddHHmmssfff')"
        Warn "Incomplete runtime preserved as $brokenName"
        Move-Item -LiteralPath $Destination -Destination $brokenName
    }

    $archive = Join-Path $DownloadRoot $ArchiveName
    Download-VerifiedFile `
        -Url $Url `
        -Destination $archive `
        -MinimumBytes 1MB `
        -ExpectedSha256 $Sha256

    $staging = "$Destination.staging.$(Get-Date -Format 'yyyyMMddHHmmssfff')"
    Expand-Archive -LiteralPath $archive -DestinationPath $staging -ErrorAction Stop
    Move-Item -LiteralPath $staging -Destination $Destination
}

function Install-SignedExe {
    # Download an installer, confirm who signed it, run it and return its exit code.
    param(
        [Parameter(Mandatory=$true)][string]$Url,
        [Parameter(Mandatory=$true)][string]$FileName,
        [Parameter(Mandatory=$true)][long]$MinimumBytes,
        [Parameter(Mandatory=$true)][string]$Signer,
        [string[]]$Arguments,
        [switch]$Elevate
    )

    $stamp = Get-Date -Format "yyyyMMddHHmmssfff"
    $installer = Join-Path $DownloadRoot "$stamp-$FileName"
    Download-VerifiedFile -Url $Url -Destination $installer -MinimumBytes $MinimumBytes

    $signature = Get-AuthenticodeSignature -LiteralPath $installer
    if ($signature.Status -ne "Valid" -or
        $signature.SignerCertificate.Subject -notmatch [regex]::Escape($Signer)) {
        throw "$FileName is not validly signed by $Signer. It was not run."
    }

    $options = @{
        FilePath = $installer
        Wait = $true
        PassThru = $true
    }
    if ($Arguments) { $options.ArgumentList = $Arguments }
    if ($Elevate) { $options.Verb = "RunAs" }

    $process = Start-Process @options
    return $process.ExitCode
}

if (-not $Unattended) { Clear-Host }
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "                    APRIL SETUP" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "April root: $AprilRoot"
Write-Host "GUI root:   $GuiRoot"
Write-Host ""
Write-Host "This setup downloads the configured local speech models."
Write-Host "An internet connection is required for the first installation."

Step "CHECKING PROJECT FILES"

$required = @(
    "requirements.txt",
    ".env.example",
    "data\config.json",
    "api\server.py",
    "voice\stt.py",
    "voice\tts_engine.py",
    "voice\tts\offline_provider.py",
    "scripts\download_models.py"
)

foreach ($file in $required) {
    if (-not (Test-Path (Join-Path $AprilRoot $file))) {
        throw "Required file missing: $file"
    }
    OK $file
}

Step "CHOOSING OPTIONAL FEATURES"

$RuntimeRoot = Join-Path $AprilRoot ".runtime"
$ollamaModel = [string](Get-Content (Join-Path $AprilRoot "data\config.json") -Raw | ConvertFrom-Json).ollama.model

function Find-Ollama {
    $command = Get-Command ollama.exe -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }

    $default = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
    if (Test-Path -LiteralPath $default) { return $default }
    return $null
}

function Test-OllamaModel {
    # Check the model files directly so Ollama does not have to be running.
    $modelRoot = if ($env:OLLAMA_MODELS) { $env:OLLAMA_MODELS } else { Join-Path $env:USERPROFILE ".ollama\models" }
    $name, $tag = $ollamaModel -split ":", 2
    if (-not $tag) { $tag = "latest" }
    return Test-Path -LiteralPath (Join-Path $modelRoot "manifests\registry.ollama.ai\library\$name\$tag")
}

$installOllama = $false
if ((Find-Ollama) -and (Test-OllamaModel)) {
    OK "Offline AI is already installed"
} else {
    Write-Host "Offline AI (Ollama with $ollamaModel) lets April answer without Groq or Gemini."
    Write-Host "It is optional and downloads about 7 GB."
    $installOllama = Confirm-Extra "Install offline AI?" $WithOfflineAI
}

function Find-Nmap {
    $command = Get-Command nmap.exe -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }

    foreach ($folder in @(${env:ProgramFiles(x86)}, $env:ProgramFiles)) {
        if ($folder -and (Test-Path -LiteralPath (Join-Path $folder "Nmap\nmap.exe"))) {
            return Join-Path $folder "Nmap\nmap.exe"
        }
    }
    return $null
}

Write-Host ""
if (Find-Nmap) {
    OK "Nmap is already installed"
} else {
    Write-Host "Nmap makes April's security checks more thorough. It is optional (about 40 MB)."
    if (Confirm-Extra "Install Nmap?" $WithNmap) {
        # The free edition's network driver cannot be installed silently, so the
        # user clicks through Nmap's own installer.
        Write-Host "Follow the Nmap installer when it opens. The default choices are fine."
        try {
            $null = Install-SignedExe `
                -Url "https://nmap.org/dist/nmap-7.993-setup.exe" `
                -FileName "nmap-setup.exe" `
                -MinimumBytes 20MB `
                -Signer "Nmap Software LLC" `
                -Elevate
            if (-not (Find-Nmap)) { throw "Nmap was not installed." }
            OK "Nmap installed"
        }
        catch {
            Report-Problem "Nmap: $($_.Exception.Message)"
            Warn "Continuing with April's built-in checks. Run setup again to retry."
        }
    }
}

# Keep this version the same as in automation\page_reader.py.
$bloodBrowser = Join-Path $RuntimeRoot "blood-browser\0.1.14\blood-browser.exe"

function Test-Avx2 {
    try {
        $kernel = Add-Type -Name Processor -Namespace Jarvis -PassThru -MemberDefinition `
            '[DllImport("kernel32.dll")] public static extern bool IsProcessorFeaturePresent(uint feature);'
        return $kernel::IsProcessorFeaturePresent(40)
    }
    catch { return $false }
}

Write-Host ""
if (Test-Path -LiteralPath $bloodBrowser) {
    OK "Blood Browser is already installed"
} elseif (-not (Test-Avx2)) {
    Write-Host "Skipping Blood Browser: this PC's processor does not support it."
} else {
    Write-Host "Blood Browser lets April read web pages that stay empty until their scripts run."
    Write-Host "It is optional (about 40 MB)."
    Warn "Its Windows version is experimental and has had no security audit."
    if (Confirm-Extra "Install Blood Browser?" $WithBloodBrowser) {
        try {
            Download-VerifiedFile `
                -Url "https://github.com/context-dot-dev/blood-browser/releases/download/v0.1.14/blood-browser-windows-x64.exe" `
                -Destination $bloodBrowser `
                -MinimumBytes 30MB `
                -ExpectedSha256 "a74897d5076d1636c3333e40a01f2fd25e486b1813a38a1840d026a4bfe3762b"
        }
        catch {
            Report-Problem "Blood Browser: $($_.Exception.Message)"
            Warn "Continuing with April's built-in page reader. Run setup again to retry."
        }
    }
}

Write-Host ""
$installHermes = $true
if (Test-Path -Path (Join-Path ([Management.Automation.WildcardPattern]::Escape($AprilRoot)) ".hermes\bin\hermes.*")) {
    OK "Hermes Agent is already installed. It will be updated."
} else {
    Write-Host "Hermes Agent is a separate assistant you can ask through April. It is optional."
    $installHermes = Confirm-Extra "Install Hermes Agent?" $WithHermes
}

Step "CHECKING MICROSOFT VISUAL C++ RUNTIME"

# The speech packages need this Microsoft runtime, which a new PC may not have.
$vcKey = "HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64"
$vcRuntime = Get-ItemProperty -Path $vcKey -ErrorAction SilentlyContinue

if ($vcRuntime -and $vcRuntime.Installed -eq 1 -and $vcRuntime.Minor -ge 40) {
    OK "Visual C++ runtime found"
} else {
    Write-Host "Windows will ask for permission to install Microsoft's Visual C++ runtime."
    try {
        $vcExit = Install-SignedExe `
            -Url "https://aka.ms/vs/17/release/vc_redist.x64.exe" `
            -FileName "vc_redist.x64.exe" `
            -MinimumBytes 10MB `
            -Signer "Microsoft Corporation" `
            -Arguments @("/install", "/quiet", "/norestart") `
            -Elevate

        # 1638: a newer version is present. 3010: installed, restart pending.
        if ($vcExit -notin @(0, 1638, 3010)) {
            throw "The Visual C++ installer exited with code $vcExit."
        }
        if ($vcExit -eq 3010) { Warn "Restart Windows after setup to finish the Visual C++ install." }
        OK "Visual C++ runtime installed"
    }
    catch {
        Report-Problem "Visual C++ runtime: $($_.Exception.Message)"
        Warn "Continuing, but speech will not load without the Visual C++ runtime."
    }
}

Step "PREPARING PYTHON"

# April's pinned packages are tested on Python 3.12. An installed 3.12 is reused;
# otherwise a private copy is placed in .runtime. Any other Python version on
# this PC is left alone and is never used.
function Test-Python312 {
    param([string]$Path)

    if (-not $Path -or -not (Test-Path -LiteralPath $Path)) { return $false }
    try {
        $version = & $Path -c "import sys, venv, ensurepip; print(sys.version_info[0], sys.version_info[1], sys.maxsize > 2**32)" 2>$null
        return ($LASTEXITCODE -eq 0 -and ([string]$version).Trim() -eq "3 12 True")
    }
    catch {
        return $false
    }
}

$privatePythonHome = Join-Path $RuntimeRoot "python-3.12.10"
$privatePython = Join-Path $privatePythonHome "tools\python.exe"
$pythonExecutable = $null

if (Test-Python312 $privatePython) {
    $pythonExecutable = $privatePython
}

if (-not $pythonExecutable) {
    $pyLauncher = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($pyLauncher) {
        try {
            $candidate = & $pyLauncher.Source -3.12 -c "import sys; print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0 -and $candidate) {
                $candidate = ([string]($candidate | Select-Object -Last 1)).Trim()
                if (Test-Python312 $candidate) { $pythonExecutable = $candidate }
            }
        }
        catch { }
    }
}

if (-not $pythonExecutable) {
    foreach ($command in @(Get-Command python.exe -All -ErrorAction SilentlyContinue)) {
        if (Test-Python312 $command.Source) {
            $pythonExecutable = $command.Source
            break
        }
    }
}

if (-not $pythonExecutable) {
    Write-Host "[PYTHON] No usable Python 3.12 found. Downloading a private copy."
    Install-PortableZip `
        -Url "https://www.nuget.org/api/v2/package/python/3.12.10" `
        -ArchiveName "python-3.12.10.zip" `
        -Sha256 "0eb85c2dfccccf1b17352de4c397f69194035b7d37149eacc16f1147d93de3b8" `
        -Destination $privatePythonHome

    if (-not (Test-Python312 $privatePython)) {
        throw "The private Python 3.12 copy does not run: $privatePython"
    }
    $pythonExecutable = $privatePython
}

OK "Using Python 3.12: $pythonExecutable"

Step "VALIDATING PYTHON VIRTUAL ENVIRONMENT"

$venv = Join-Path $AprilRoot ".venv"
$venvPython = Join-Path $venv "Scripts\python.exe"

if ((Test-Path -LiteralPath $venv) -and -not (Test-Python312 $venvPython)) {
    # Typically copied from another PC or made with another Python version.
    $oldVenv = "$venv.old.$(Get-Date -Format 'yyyyMMddHHmmss')"
    Warn "The existing .venv does not work here. Preserving it as $oldVenv"
    Move-Item -LiteralPath $venv -Destination $oldVenv
}

if (Test-Path -LiteralPath $venvPython) {
    OK "Existing Python 3.12 .venv found - reusing it"
} else {
    & $pythonExecutable -m venv $venv

    if ($LASTEXITCODE -ne 0 -or -not (Test-Python312 $venvPython)) {
        throw "Failed to create the Python 3.12 .venv."
    }
    OK "Python 3.12 .venv created"
}

function Get-AprilPythonMismatches {
    param(
        [string]$PythonPath,
        [string]$RequirementsPath
    )

    $pipJson = (& $PythonPath -m pip list --format=json 2>$null) -join "`n"

    if ($LASTEXITCODE -ne 0) {
        throw "Unable to inspect installed Python packages."
    }

    try {
        $installedPackages = ConvertFrom-Json -InputObject $pipJson
    } catch {
        throw "Could not parse the installed Python package list."
    }

    $installedMap = @{}

    foreach ($package in $installedPackages) {
        $key = $package.name.ToLowerInvariant() -replace '[-_.]', ''
        $installedMap[$key] = $package.version
    }

    $mismatches = @()
    $requirementLines = Get-Content -LiteralPath $RequirementsPath

    foreach ($line in $requirementLines) {
        $requirement = $line.Trim()

        if (-not $requirement -or $requirement.StartsWith("#")) {
            continue
        }

        if ($requirement -notmatch '^([A-Za-z0-9][A-Za-z0-9._-]*)==([^\s;]+)$') {
            throw "Unsupported requirement format: $requirement"
        }

        $name = $Matches[1]
        $expected = $Matches[2]
        $key = $name.ToLowerInvariant() -replace '[-_.]', ''
        $actual = $installedMap[$key]

        if ($actual -ne $expected) {
            $found = if ($null -eq $actual) { "missing" } else { $actual }
            $mismatches += "$name (expected $expected, found $found)"
        }
    }

    return $mismatches
}

Step "CHECKING PYTHON DEPENDENCIES"

$requirementsPath = Join-Path $AprilRoot "requirements.txt"
$pythonMismatches = @(Get-AprilPythonMismatches -PythonPath $venvPython -RequirementsPath $requirementsPath)

if ($pythonMismatches.Count -eq 0) {
    OK "All pinned Python dependencies already match - reusing existing environment"
} else {
    Warn "Python dependency differences detected:"
    $pythonMismatches | ForEach-Object { Write-Host "  - $_" }

    Step "INSTALLING MISSING OR MISMATCHED PYTHON DEPENDENCIES"

    & $venvPython -m pip install -r $requirementsPath
    if ($LASTEXITCODE -ne 0) {
        throw "requirements.txt installation failed"
    }

    $pythonMismatches = @(Get-AprilPythonMismatches -PythonPath $venvPython -RequirementsPath $requirementsPath)

    if ($pythonMismatches.Count -gt 0) {
        throw "Python dependencies still do not match requirements.txt: $($pythonMismatches -join '; ')"
    }

    OK "Python dependencies installed and pinned versions verified"
}

Step "VALIDATING PYTHON ENVIRONMENT"

& $venvPython -m pip check
if ($LASTEXITCODE -ne 0) { throw "pip check reported dependency conflicts" }
OK "pip check passed"

Step "PREPARING .ENV"

$envFile = Join-Path $AprilRoot ".env"
$envExample = Join-Path $AprilRoot ".env.example"

if (Test-Path $envFile) {
    OK ".env already exists - preserving it"
} else {
    Copy-Item $envExample $envFile
    OK ".env created from .env.example"
    Warn "Edit .env and add your own API keys before using cloud services."
}

Step "VALIDATING APRIL CONFIGURATION"

$configPath = Join-Path $AprilRoot "data\config.json"
try {
    $config = Get-Content $configPath -Raw | ConvertFrom-Json
} catch {
    throw "data\config.json contains invalid JSON"
}

Write-Host "[CONFIG] Primary      : $($config.provider.primary)"
Write-Host "[CONFIG] Fallback     : $($config.provider.fallback)"
Write-Host "[CONFIG] Assistant    : $($config.assistant.name)"
Write-Host "[CONFIG] Wake phrase  : $($config.assistant.wake_phrase)"
OK "Configuration validated"

Step "INSTALLING PIPER VOICE - en_US-lessac-high"

$ttsDirectory = Join-Path $AprilRoot "models\tts"
$piperModel = Join-Path $ttsDirectory "en_US-lessac-high.onnx"
$piperConfig = Join-Path $ttsDirectory "en_US-lessac-high.onnx.json"

$piperBaseUrl = "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/high"
$piperModelUrl = "$piperBaseUrl/en_US-lessac-high.onnx"
$piperConfigUrl = "$piperBaseUrl/en_US-lessac-high.onnx.json"

# SHA-256 published by the official Hugging Face model repository.
$piperModelSha256 = "4cabf7c3a638017137f34a1516522032d4fe3f38228a843cc9b764ddcbcd9e09"

Download-VerifiedFile `
    -Url $piperModelUrl `
    -Destination $piperModel `
    -MinimumBytes 100000000 `
    -ExpectedSha256 $piperModelSha256

Download-VerifiedFile `
    -Url $piperConfigUrl `
    -Destination $piperConfig `
    -MinimumBytes 1000

$venvPython = Join-Path $AprilRoot ".venv\Scripts\python.exe"

& $venvPython -c "import json, sys; json.load(open(sys.argv[1], encoding='utf-8'))" $piperConfig

if ($LASTEXITCODE -ne 0) {
    throw "Piper voice configuration is not valid JSON: $piperConfig"
}
OK "Piper voice and configuration are present and valid"

Step "INSTALLING FASTER-WHISPER MODELS"

Push-Location $AprilRoot
try {
    & $venvPython (Join-Path $AprilRoot "scripts\download_models.py")
    if ($LASTEXITCODE -ne 0) {
        throw "Faster-Whisper model download/validation failed."
    }
    OK "Faster-Whisper speech models are ready"
}
finally {
    Pop-Location
}

Step "CHECKING OFFLINE AI (OPTIONAL)"

if ($installOllama) {
    try {
        $ollama = Find-Ollama

        if (-not $ollama) {
            $ollamaExit = Install-SignedExe `
                -Url "https://ollama.com/download/OllamaSetup.exe" `
                -FileName "OllamaSetup.exe" `
                -MinimumBytes 100MB `
                -Signer "Ollama" `
                -Arguments @("/VERYSILENT", "/NORESTART", "/SUPPRESSMSGBOXES")

            if ($ollamaExit -ne 0) { throw "The Ollama installer exited with code $ollamaExit." }

            $ollama = Find-Ollama
            if (-not $ollama) { throw "Ollama was installed, but its command was not found." }
        }

        # Ollama may need a moment to start before it accepts downloads.
        for ($attempt = 1; $attempt -le 5; $attempt++) {
            & $ollama pull $ollamaModel
            if ($LASTEXITCODE -eq 0) { break }
            Start-Sleep -Seconds 5
        }
        if ($LASTEXITCODE -ne 0) { throw "The offline model $ollamaModel could not be downloaded." }

        OK "Offline AI ready: $ollamaModel"
    }
    catch {
        Report-Problem "Offline AI: $($_.Exception.Message)"
        Warn "Continuing without offline AI. Run setup again later to retry."
    }
} elseif ((Find-Ollama) -and (Test-OllamaModel)) {
    OK "Offline AI ready: $ollamaModel"
} else {
    Warn "Offline AI skipped. April needs a Groq or Gemini API key."
}

Step "CHECKING NODE.JS / NPM"

$RuntimeRoot = Join-Path $AprilRoot ".runtime"

$nodeExecutable = $null
$npmExecutable = $null
$nodeHome = $null

$supportedNodeMajors = @(22, 24, 26)

# April works by voice without the GUI, so a Node.js or GUI problem is reported
# and the rest of setup continues.
$NodeReady = $false
$GuiReady = $false
$GuiProblem = $null

try {

$systemNode = Get-Command node.exe -ErrorAction SilentlyContinue
$systemNpm = Get-Command npm.cmd -ErrorAction SilentlyContinue

# Prefer an existing supported system installation.
if ($systemNode -and $systemNpm) {
    $systemNodeVersion = & $systemNode.Source --version 2>&1

    if ($LASTEXITCODE -eq 0 -and $systemNodeVersion -match '^v(\d+)\.') {
        $systemNodeMajor = [int]$Matches[1]

        if ($supportedNodeMajors -contains $systemNodeMajor) {
            $systemNpmVersion = & $systemNpm.Source --version 2>&1

            if ($LASTEXITCODE -eq 0) {
                $nodeExecutable = $systemNode.Source
                $npmExecutable = $systemNpm.Source
                OK "Existing supported Node.js and npm installation found"
            }
        }
    }
}

# Only prepare portable Node.js when a supported system installation
# is unavailable.
if (-not $nodeExecutable -or -not $npmExecutable) {

    Step "PREPARING PORTABLE NODE.JS"

    New-Item -ItemType Directory -Force -Path $RuntimeRoot | Out-Null
    New-Item -ItemType Directory -Force -Path $DownloadRoot | Out-Null

    $oldTlsProtocol = [Net.ServicePointManager]::SecurityProtocol

    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

        # Use uniquely named metadata files so each attempt checks
        # the current official release information.
        $metadataStamp = Get-Date -Format "yyyyMMddHHmmssfff"

        $indexFile = Join-Path $DownloadRoot "node-index-$metadataStamp.json"

        Download-VerifiedFile `
            -Url "https://nodejs.org/dist/index.json" `
            -Destination $indexFile `
            -MinimumBytes 1000

        $releases = Get-Content -LiteralPath $indexFile -Raw | ConvertFrom-Json

        $latestLts = $releases |
            Where-Object {
                $_.lts -and $_.files -contains "win-x64-zip" -and
                $_.version -match '^v(\d+)\.' -and
                $supportedNodeMajors -contains [int]$Matches[1]
            } |
            Select-Object -First 1

        if (-not $latestLts) {
            throw "Could not identify an official Windows x64 Node.js LTS release."
        }

        $nodeVersion = [string]$latestLts.version
        $nodeZipName = "node-$nodeVersion-win-x64.zip"

        $nodeHome = Join-Path $RuntimeRoot "node-$nodeVersion-win-x64"

        # Never overwrite an existing runtime directory.
        if (Test-Path -LiteralPath $nodeHome) {

            $existingNode = Join-Path $nodeHome "node.exe"
            $existingNpm = Join-Path $nodeHome "npm.cmd"

            if (-not (Test-Path -LiteralPath $existingNode) -or
                -not (Test-Path -LiteralPath $existingNpm)) {
                throw "An incomplete Node.js runtime already exists at $nodeHome. It has been preserved."
            }

            $existingNodeVersion = & $existingNode --version 2>&1

            if ($LASTEXITCODE -ne 0 -or
                ([string]$existingNodeVersion).Trim() -ne $nodeVersion) {
                throw "Existing portable Node.js runtime failed version verification. It has been preserved."
            }

            $existingNpmVersion = & $existingNpm --version 2>&1

            if ($LASTEXITCODE -ne 0) {
                throw "Existing portable npm failed verification. Runtime has been preserved."
            }

            OK "Existing portable Node.js runtime verified"

            $nodeExecutable = $existingNode
            $npmExecutable = $existingNpm
        }
        else {

            $nodeUrl = "https://nodejs.org/dist/$nodeVersion/$nodeZipName"

            $checksumFile = Join-Path $DownloadRoot "node-$nodeVersion-SHASUMS256-$metadataStamp.txt"
            $checksumUrl = "https://nodejs.org/dist/$nodeVersion/SHASUMS256.txt"

            Download-VerifiedFile `
                -Url $checksumUrl `
                -Destination $checksumFile `
                -MinimumBytes 1000

            $checksumMatch = Select-String `
                -Path $checksumFile `
                -Pattern ("^([a-fA-F0-9]{64})\s+\*?" + [regex]::Escape($nodeZipName) + "$")

            if (-not $checksumMatch) {
                throw "Official Node.js archive checksum was not found."
            }

            $expectedHash = $checksumMatch.Matches[0].Groups[1].Value.ToLowerInvariant()

            $nodeZip = Join-Path $DownloadRoot $nodeZipName

            Download-VerifiedFile `
                -Url $nodeUrl `
                -Destination $nodeZip `
                -MinimumBytes 10MB `
                -ExpectedSha256 $expectedHash

            OK "Official Node.js archive SHA256 verified"

            # Extract into a unique staging directory. Never extract
            # directly into the final runtime directory.
            $stagingName = ".node-staging-$nodeVersion-$(Get-Date -Format 'yyyyMMddHHmmssfff')"
            $stagingRoot = Join-Path $RuntimeRoot $stagingName

            New-Item -ItemType Directory -Path $stagingRoot | Out-Null

            Expand-Archive `
                -LiteralPath $nodeZip `
                -DestinationPath $stagingRoot `
                -ErrorAction Stop

            $stagedNodeHome = Join-Path $stagingRoot "node-$nodeVersion-win-x64"
            $stagedNode = Join-Path $stagedNodeHome "node.exe"
            $stagedNpm = Join-Path $stagedNodeHome "npm.cmd"

            if (-not (Test-Path -LiteralPath $stagedNode) -or
                -not (Test-Path -LiteralPath $stagedNpm)) {
                throw "Staged Node.js extraction is incomplete. Staging files have been preserved at $stagingRoot."
            }

            $stagedNodeVersion = & $stagedNode --version 2>&1

            if ($LASTEXITCODE -ne 0 -or
                ([string]$stagedNodeVersion).Trim() -ne $nodeVersion) {
                throw "Staged Node.js version verification failed. Staging files have been preserved."
            }

            $stagedNpmVersion = & $stagedNpm --version 2>&1

            if ($LASTEXITCODE -ne 0) {
                throw "Staged npm verification failed. Staging files have been preserved."
            }

            if (Test-Path -LiteralPath $nodeHome) {
                throw "Final Node.js destination appeared unexpectedly. Existing files have not been overwritten."
            }

            # Promote only the fully verified runtime.
            Move-Item -LiteralPath $stagedNodeHome -Destination $nodeHome

            $nodeExecutable = Join-Path $nodeHome "node.exe"
            $npmExecutable = Join-Path $nodeHome "npm.cmd"

            OK "Portable Node.js runtime installed and verified"
        }
    }
    finally {
        [Net.ServicePointManager]::SecurityProtocol = $oldTlsProtocol
    }
}

$nodeVersion = & $nodeExecutable --version 2>&1

if ($LASTEXITCODE -ne 0 -or $nodeVersion -notmatch '^v(\d+)\.') {
    throw "Node.js failed its version check."
}

$nodeMajor = [int]$Matches[1]

if ($supportedNodeMajors -notcontains $nodeMajor) {
    throw "Selected Node.js version $nodeVersion is outside the supported LTS versions."
}

$npmVersion = & $npmExecutable --version 2>&1

if ($LASTEXITCODE -ne 0) {
    throw "npm failed its version check."
}

if ($nodeHome) {
    $env:PATH = "$nodeHome;$env:PATH"
}

Write-Host "[NODE] $nodeVersion"
Write-Host "[NPM]  $npmVersion"

$NodeReady = $true
OK "Node.js and npm verified"

}
catch {
    $GuiProblem = "Node.js is not available. $($_.Exception.Message)"
    Report-Problem "JARVIS window: $GuiProblem"
    Warn "Continuing without the GUI."
}

Step "PREPARING GUI SOURCE"

New-Item -ItemType Directory -Force -Path $DependencyRoot | Out-Null
New-Item -ItemType Directory -Force -Path $RuntimeRoot | Out-Null

if ($NodeReady) {
    try {
        $gitHome = Join-Path $RuntimeRoot "git"

        if (-not (Test-Path -LiteralPath (Join-Path $GuiRoot "package.json")) -and
            -not (Get-Command git.exe -ErrorAction SilentlyContinue) -and
            -not (Test-Path -LiteralPath (Join-Path $gitHome "cmd\git.exe"))) {
            # Git allows a GitHub sign-in and later updates. Without it, the GUI is
            # downloaded as a ZIP file instead.
            Write-Host "[GIT] Git was not found. Downloading a private copy."
            try {
                Install-PortableZip `
                    -Url "https://github.com/git-for-windows/git/releases/download/v2.56.1.windows.2/MinGit-2.56.1.2-64-bit.zip" `
                    -ArchiveName "MinGit-2.56.1.2-64-bit.zip" `
                    -Sha256 "e9a9cad9be796c049d2bf709aadb728d85615011675b8e0c67548bda66f30d28" `
                    -Destination $gitHome
            }
            catch {
                Warn "$($_.Exception.Message)"
            }
        }

        # Downloads or updates the GUI and records its folder for start_jarvis.bat.
        & powershell.exe -NoProfile -ExecutionPolicy Bypass `
            -File (Join-Path $AprilRoot "scripts\ensure_gui.ps1") -ProjectRoot $AprilRoot -Update

        if ($LASTEXITCODE -ne 0) {
            throw "The GUI could not be downloaded from $GuiRepository. Check the internet connection and, if the repository is private, that your GitHub account has access."
        }
        if (-not (Test-Path -LiteralPath (Join-Path $GuiRoot "package.json"))) {
            throw "GUI package.json not found at $GuiRoot"
        }

        if (-not (Test-Path -LiteralPath (Join-Path $GuiRoot "package-lock.json"))) {
            Write-Host "[GUI] package-lock.json is missing; generating it from package.json"
            Push-Location $GuiRoot
            try {
                & $npmExecutable install --package-lock-only --ignore-scripts --no-audit --no-fund
            }
            finally {
                Pop-Location
            }

            if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath (Join-Path $GuiRoot "package-lock.json"))) {
                throw "Could not generate package-lock.json for the GUI at $GuiRoot"
            }
        }

        $GuiReady = $true
        OK "GUI source and lockfile found at $GuiRoot"
    }
    catch {
        $GuiProblem = $_.Exception.Message
        Report-Problem "JARVIS window: $GuiProblem"
        Warn "Continuing without the GUI."
    }
} else {
    Warn "Skipped because Node.js is not available."
}

function Test-AprilGuiDependencies {
    param(
        [string]$ProjectRoot,
        [string]$NpmPath
    )

    $packagePath = Join-Path $ProjectRoot "package.json"
    $lockPath = Join-Path $ProjectRoot "package-lock.json"
    $localLockPath = Join-Path $ProjectRoot "node_modules\.package-lock.json"

    foreach ($requiredFile in @($packagePath, $lockPath, $localLockPath)) {
        if (-not (Test-Path -LiteralPath $requiredFile -PathType Leaf)) {
            Write-Host "[GUI CHECK] Missing: $requiredFile"
            return $false
        }
    }

    try {
        $package = Get-Content -LiteralPath $packagePath -Raw | ConvertFrom-Json
        $localLock = Get-Content -LiteralPath $localLockPath -Raw | ConvertFrom-Json

        Add-Type -AssemblyName System.Web.Extensions

        $serializer = New-Object System.Web.Script.Serialization.JavaScriptSerializer
        $serializer.MaxJsonLength = [int]::MaxValue

        $lockJson = Get-Content -LiteralPath $lockPath -Raw
        $lock = $serializer.DeserializeObject($lockJson)
    } catch {
        Write-Host "[GUI CHECK] Could not parse package metadata: $($_.Exception.Message)"
        return $false
    }

    if ($lock.lockfileVersion -ne 3 -or $localLock.lockfileVersion -ne 3) {
        Write-Host "[GUI CHECK] Unsupported or mismatched npm lockfile version."
        return $false
    }

    if ($package.name -ne $lock.name -or $package.name -ne $localLock.name) {
        Write-Host "[GUI CHECK] Package names do not match."
        return $false
    }

    $declared = @{}

    if (-not $lock.packages.ContainsKey("")) {
        Write-Host "[GUI CHECK] Root package metadata is missing from package-lock.json."
        return $false
    }

    $rootPackage = $lock.packages[""]

    foreach ($section in @("dependencies", "devDependencies", "optionalDependencies")) {
        # Not every section exists in package.json; strict mode rejects missing ones.
        $sectionProperty = $package.PSObject.Properties[$section]
        $packageSection = if ($null -ne $sectionProperty) { $sectionProperty.Value } else { $null }
        $lockSection = if ($rootPackage.ContainsKey($section)) {
            $rootPackage[$section]
        } else {
            $null
        }

        if ($null -eq $packageSection) {
            continue
        }

        foreach ($property in $packageSection.PSObject.Properties) {
            $name = $property.Name
            $specification = [string]$property.Value

            if ($null -eq $lockSection -or
                -not $lockSection.ContainsKey($name) -or
                [string]$lockSection[$name] -ne $specification) {
                Write-Host "[GUI CHECK] package.json and package-lock.json differ for $name."
                return $false
            }

            $declared[$name] = $true
        }
    }

    foreach ($name in $declared.Keys) {
        $key = "node_modules/$name"
        $lockedPackage = if ($lock.packages.ContainsKey($key)) {
            $lock.packages[$key]
        } else {
            $null
        }

        $installedProperty = $localLock.packages.PSObject.Properties[$key]
        $installedPackage = if ($null -ne $installedProperty) {
            $installedProperty.Value
        } else {
            $null
        }

        if ($null -eq $lockedPackage -or $null -eq $installedPackage) {
            Write-Host "[GUI CHECK] Missing lock metadata for $name."
            return $false
        }

        if ([string]$lockedPackage.version -ne [string]$installedPackage.version) {
            Write-Host "[GUI CHECK] Installed lock version differs for $name."
            return $false
        }
    }

    $null = & $NpmPath ls --depth=0 --json 2>$null
    $npmExitCode = $LASTEXITCODE

    if ($npmExitCode -ne 0) {
        Write-Host "[GUI CHECK] npm ls detected missing or invalid dependencies."
        return $false
    }

    return $true
}

function Invoke-NpmDownload {
    # Run npm and restart it if it stalls, because a stuck download can otherwise
    # hang forever. Unpacking on a slow hard disk can take very long, so npm is only
    # stopped when it has read and written almost nothing for a while. Finished
    # downloads stay in npm's cache. Returns $true when npm succeeds.
    param(
        [Parameter(Mandatory=$true)][string[]]$Arguments,
        [double]$StallMinutes = 4,
        [double]$LimitMinutes = 90,
        [int]$Attempts = 3
    )

    # Start node directly: cmd.exe mishandles some folder names when it runs npm.cmd.
    $npmScript = Join-Path (Split-Path -Parent $npmExecutable) "node_modules\npm\bin\npm-cli.js"
    $program = $npmExecutable
    $allArguments = $Arguments
    if (Test-Path -LiteralPath $npmScript) {
        $program = $nodeExecutable
        $allArguments = @(('"{0}"' -f $npmScript)) + $Arguments
    }

    for ($attempt = 1; $attempt -le $Attempts; $attempt++) {
        $process = Start-Process -FilePath $program -ArgumentList $allArguments `
            -WorkingDirectory (Get-Location).ProviderPath -NoNewWindow -PassThru
        $null = $process.Handle  # Keeps the exit code readable after npm ends.

        $reason = $null
        $total = [Diagnostics.Stopwatch]::StartNew()
        $quiet = [Diagnostics.Stopwatch]::StartNew()
        $lastTransfer = 0
        while (-not $process.WaitForExit(5000)) {
            $activity = Get-CimInstance Win32_Process -Filter "ProcessId=$($process.Id)" -ErrorAction SilentlyContinue
            if ($activity) {
                $transfer = $activity.ReadTransferCount + $activity.WriteTransferCount + $activity.OtherTransferCount
                if ($transfer - $lastTransfer -gt 256KB) {
                    $lastTransfer = $transfer
                    $quiet.Restart()
                }
            }
            if ($quiet.Elapsed.TotalMinutes -ge $StallMinutes) {
                $reason = "npm stopped making progress"
            } elseif ($total.Elapsed.TotalMinutes -ge $LimitMinutes) {
                $reason = "npm took longer than $LimitMinutes minutes"
            }
            if ($reason) {
                & (Join-Path $env:SystemRoot "System32\taskkill.exe") /PID $process.Id /T /F | Out-Null
                break
            }
        }

        $process.WaitForExit()
        if (-not $reason) {
            if ($process.ExitCode -eq 0) { return $true }
            $reason = "npm failed (code $($process.ExitCode))"
        }

        if ($attempt -lt $Attempts) {
            Warn "$reason. Retrying ($attempt of $($Attempts - 1))..." | Out-Host
            Start-Sleep -Seconds 3
        } else {
            Warn "$reason." | Out-Host
        }
    }

    return $false
}

Step "CHECKING GUI DEPENDENCIES"

if ($GuiReady) {
    Push-Location $GuiRoot

    try {
        $guiDependenciesHealthy = Test-AprilGuiDependencies -ProjectRoot $GuiRoot -NpmPath $npmExecutable

        if ($guiDependenciesHealthy) {
            OK "GUI dependencies match both lockfiles - reusing existing node_modules"
        } else {
            Warn "GUI dependency validation failed. Repairing from package-lock.json."

            Write-Host "[GUI] Downloading GUI packages. This can take several minutes."

            if (-not (Invoke-NpmDownload -Arguments @("ci", "--no-audit", "--no-fund"))) {
                throw "The GUI packages could not be installed. Check the internet connection and disk space."
            }

            $guiDependenciesHealthy = Test-AprilGuiDependencies -ProjectRoot $GuiRoot -NpmPath $npmExecutable

            if (-not $guiDependenciesHealthy) {
                throw "GUI dependencies remain invalid after npm ci."
            }

            OK "GUI dependencies installed and verified from package-lock.json"
        }

        Step "BUILDING GUI"

        # npm's launchers break in folders with an ampersand, so start Vite directly there.
        $viteScript = Join-Path $GuiRoot "node_modules\vite\bin\vite.js"
        if ($GuiRoot.Contains("&") -and (Test-Path -LiteralPath $viteScript)) {
            & $nodeExecutable $viteScript build
        } else {
            & $npmExecutable run build
        }

        if ($LASTEXITCODE -ne 0) {
            throw "GUI build failed."
        }

        OK "GUI build succeeded"
    }
    catch {
        $GuiReady = $false
        $GuiProblem = $_.Exception.Message
        Report-Problem "JARVIS window: $GuiProblem"
        Warn "Continuing without the GUI."
    }
    finally {
        Pop-Location
    }
} else {
    Warn "Skipped because the GUI is not available."
}

Step "INSTALLING HERMES AGENT (OPTIONAL)"

# Hermes is an optional add-on. April runs without it, so a failure here is
# reported as a warning and never stops the rest of setup.
$HermesHome = Join-Path $AprilRoot ".hermes"
$HermesInstallDir = Join-Path $AprilRoot ".hermes-agent"
$HermesReady = $false
$originalHermesHome = $env:HERMES_HOME

if (-not $installHermes) {
    Write-Host "Hermes Agent was not chosen."
} else {
try {
    # Always fetch the current installer instead of reusing an old download.
    $hermesStamp = Get-Date -Format "yyyyMMddHHmmssfff"
    $HermesInstaller = Join-Path $DownloadRoot "hermes-install-$hermesStamp.ps1"

    Download-VerifiedFile `
        -Url "https://hermes-agent.nousresearch.com/install.ps1" `
        -Destination $HermesInstaller `
        -MinimumBytes 1000

    # Run in a child process so the installer cannot exit or alter this script.
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $HermesInstaller `
        -NonInteractive `
        -Channel stable `
        -HermesHome $HermesHome `
        -InstallDir $HermesInstallDir

    if ($LASTEXITCODE -ne 0) {
        throw "The Hermes installer exited with code $LASTEXITCODE."
    }

    $hermesExecutable = @(
        (Join-Path $HermesHome "bin\hermes.exe"),
        (Join-Path $HermesHome "bin\hermes.cmd")
    ) | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1

    if (-not $hermesExecutable) {
        throw "Hermes was installed, but its command was not found in $HermesHome\bin."
    }

    $HermesReady = $true
    OK "Hermes Agent installed: $hermesExecutable"

    # Keep the plugin in the project-local Hermes home.
    $env:HERMES_HOME = $HermesHome

    & $hermesExecutable plugins install spotify
    if ($LASTEXITCODE -ne 0) {
        throw "The Hermes Spotify plugin could not be installed."
    }

    & $hermesExecutable tools enable spotify
    if ($LASTEXITCODE -ne 0) {
        throw "The Hermes Spotify tools could not be enabled."
    }

    OK "Hermes Spotify plugin installed and enabled"
}
catch {
    Report-Problem "Hermes: $($_.Exception.Message)"
    Warn "Continuing without it. Run setup.ps1 again later to retry."
}
finally {
    if ($null -eq $originalHermesHome) {
        Remove-Item Env:HERMES_HOME -ErrorAction SilentlyContinue
    }
    else {
        $env:HERMES_HOME = $originalHermesHome
    }
}
}

Step "TESTING BACKEND"

# Download the Gmail and Spotify connectors now. The backend only waits 30 seconds
# for them, which is too short for a first download. They must be in the normal npm
# cache, because that is where start_jarvis.bat looks.
if ($null -eq $script:AprilOriginalEnvironment["npm_config_cache"]) {
    Remove-Item Env:npm_config_cache -ErrorAction SilentlyContinue
} else {
    $env:npm_config_cache = $script:AprilOriginalEnvironment["npm_config_cache"]
}
$connectors = @("@jddoesdev/spotify-mcp-server@1.0.6", "@gongrzhe/server-gmail-autoauth-mcp")
if (-not $NodeReady) {
    Warn "Gmail and Spotify connectors skipped because they need Node.js."
    $connectors = @()
}
foreach ($connector in $connectors) {
    Write-Host "[CONNECTOR] $connector"
    if (-not (Invoke-NpmDownload -Arguments @("exec", "--yes", "--package=$connector", "--", "node", "--version") -Attempts 2)) {
        Report-Problem "Could not download $connector. April will try again when it starts."
    }
}

Push-Location $AprilRoot
try {
    & $venvPython -c "import api.server; print('April backend import: OK')"
    if ($LASTEXITCODE -ne 0) { throw "Backend import test failed" }
    OK "Backend import test passed"
}
finally {
    Pop-Location
}

Step "TURNING OFF AUTOMATIC START"

# Older versions could start JARVIS at logon, or from a background listener.
$autoStartRemover = Join-Path $AprilRoot "scripts\remove_auto_start.ps1"
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $autoStartRemover -StopListener
if ($LASTEXITCODE -eq 0) {
    OK "JARVIS starts only when you open it"
} else {
    Warn "An old auto-start entry could not be removed. Run stop_auto_start.bat as administrator."
}

Step "SETUP COMPLETE"

Write-Host ""
Write-Host "[OK] Python environment ready"
Write-Host "[OK] Python dependencies installed"
Write-Host "[OK] Piper en_US-lessac-high installed and verified"
Write-Host "[OK] Faster-Whisper speech models installed"
Write-Host "[OK] .env prepared"
Write-Host "[OK] April configuration validated"
if ($GuiReady) {
    Write-Host "[OK] GUI installed and build passed"
} else {
    Warn "The GUI is not ready"
}
Write-Host "[OK] Backend import passed"
if ($HermesReady) {
    Write-Host "[OK] Hermes Agent installed"
} elseif ($installHermes) {
    Warn "Hermes Agent is not installed (optional)"
}
Write-Host ""
Step "FINISHING UP"

$launcher = Join-Path $AprilRoot "start_jarvis.bat"

function Set-DesktopShortcut {
    # An older shortcut may still open a previous JARVIS folder.
    param([string]$Name, [string]$Target, [string]$Description)

    $shortcutPath = Join-Path ([Environment]::GetFolderPath("Desktop")) "$Name.lnk"
    $shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($shortcutPath)
    $shortcut.TargetPath = $Target
    $shortcut.WorkingDirectory = $AprilRoot
    $shortcut.Description = $Description
    $icon = Join-Path $AprilRoot "installer\jarvis.ico"
    if (Test-Path -LiteralPath $icon) { $shortcut.IconLocation = "$icon,0" }
    if ($Name -eq "JARVIS Setup") { $shortcut.WindowStyle = 7 }
    $shortcut.Save()
}

# JARVIS_NO_SHORTCUTS is for trying an installation without changing the desktop.
if (-not $env:JARVIS_NO_SHORTCUTS) {
try {
    Set-DesktopShortcut "JARVIS" $launcher "Start JARVIS"
    Set-DesktopShortcut "JARVIS Setup" (Join-Path $AprilRoot "setup.bat") "Change API keys, check for problems or repair JARVIS"
    OK "Desktop shortcuts ready: JARVIS and JARVIS Setup"
}
catch {
    Report-Problem "Could not create the desktop shortcuts. Start JARVIS with $launcher"
}
}

$envText = Get-Content -LiteralPath $envFile -Raw
$hasCloudKey = $envText -match '(?m)^(GROQ_(API|SPECIAL)_KEY\w*|GEMINI_API_KEY)=(?!your_)\S+'

if ($hasCloudKey) {
    OK "API key found in .env"
} else {
    if ((Find-Ollama) -and (Test-OllamaModel)) {
        Write-Host "April can answer offline. Add a Groq or Gemini key to .env for faster replies."
    } else {
        Warn "April cannot answer until you add a Groq or Gemini key to .env."
    }
    if (Confirm-Extra "Open .env in Notepad now?" $false) {
        Start-Process notepad.exe -ArgumentList ('"{0}"' -f $envFile)
    }
}

Write-Host ""
Write-Host "To start April, double-click JARVIS on the desktop or run start_jarvis.bat."
Write-Host ""
if ($GuiReady) {
    Write-Host "APRIL IS READY." -ForegroundColor Green
} else {
    Write-Host "APRIL IS READY WITHOUT ITS GUI. You can still talk to April." -ForegroundColor Yellow
    Write-Host "Reason: $GuiProblem"
    Write-Host "Run setup.bat again to retry the GUI."
}
Send-SetupEvent "done"
Restore-AprilEnvironment
