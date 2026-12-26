# ============================================================
# APRIL - PORTABLE SETUP SCRIPT
# ============================================================

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
$ProgressPreference = "SilentlyContinue"

$AprilRoot = (Resolve-Path (Split-Path -Parent $MyInvocation.MyCommand.Path)).Path
$DependencyRoot = Join-Path $AprilRoot ".dependencies"
$configuredGuiRoot = $env:JARVIS_GUI_ROOT
$siblingGuiRoot = Get-ChildItem `
    -LiteralPath (Split-Path $AprilRoot -Parent) `
    -Directory `
    -ErrorAction SilentlyContinue |
    Where-Object {
        (Test-Path -LiteralPath (Join-Path $_.FullName "package.json")) -and
        (Test-Path -LiteralPath (Join-Path $_.FullName "src")) -and
        (Select-String -LiteralPath (Join-Path $_.FullName "package.json") -Pattern '"dev"\s*:' -Quiet)
    } |
    Select-Object -First 1
$GuiRoot = if ($configuredGuiRoot) {
    [System.IO.Path]::GetFullPath($configuredGuiRoot)
} elseif ($siblingGuiRoot) {
    $siblingGuiRoot.FullName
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

# Restore the caller's environment if setup terminates unexpectedly.
trap {
    Restore-AprilEnvironment
    throw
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

if ($driveInfo.AvailableFreeSpace -lt 12GB) {
    throw "Insufficient installation-drive space. At least 12 GB is required; detected $freeGB GB."
}

Write-Host "[OK] Project-local temporary storage and caches prepared" -ForegroundColor Green


function Step($Message) {
    Write-Host ""
    Write-Host "============================================================" -ForegroundColor Cyan
    Write-Host " $Message" -ForegroundColor Cyan
    Write-Host "============================================================" -ForegroundColor Cyan
}
function OK($Message)    { Write-Host "[OK] $Message" -ForegroundColor Green }
function Warn($Message) { Write-Host "[WARNING] $Message" -ForegroundColor Yellow }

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
        Invoke-WebRequest -Uri $Url -OutFile $partial -UseBasicParsing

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

Clear-Host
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

Step "CHECKING PYTHON"

$pythonExecutable = $null

$pyLauncher = Get-Command py -ErrorAction SilentlyContinue

if ($pyLauncher) {
    try {
        $candidate = & $pyLauncher.Source -3.12 -c "import sys; print(sys.executable)" 2>$null

        if ($LASTEXITCODE -eq 0 -and $candidate) {
            $pythonExecutable = ([string]($candidate | Select-Object -Last 1)).Trim()
        }
    }
    catch {
        $pythonExecutable = $null
    }
}

if (-not $pythonExecutable) {
    $pythonCommand = Get-Command python -ErrorAction SilentlyContinue

    if ($pythonCommand) {
        try {
            $candidate = & $pythonCommand.Source -c "import sys; print(sys.executable); print('%d.%d' % sys.version_info[:2])" 2>$null

            if ($LASTEXITCODE -eq 0 -and $candidate) {
                $candidateLines = @($candidate)

                if ($candidateLines[-1].Trim() -eq "3.12") {
                    $pythonExecutable = $candidateLines[0].Trim()
                }
            }
        }
        catch {
            $pythonExecutable = $null
        }
    }
}

if (-not $pythonExecutable -or -not (Test-Path $pythonExecutable)) {
    throw "Python 3.12 was not found. Existing environments have not been changed."
}

$pythonVersion = & $pythonExecutable --version 2>&1

if ($LASTEXITCODE -ne 0 -or $pythonVersion -notmatch "Python 3\.12") {
    throw "Selected Python is not a working Python 3.12 installation."
}

Write-Host "[PYTHON] $pythonVersion"
Write-Host "[PYTHON] $pythonExecutable"

OK "Compatible Python 3.12 installation found"

Step "VALIDATING PYTHON VIRTUAL ENVIRONMENT"

$venv = Join-Path $AprilRoot ".venv"
$venvPython = Join-Path $venv "Scripts\python.exe"

if (Test-Path $venvPython) {

    $venvVersion = & $venvPython -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null

    if ($LASTEXITCODE -ne 0) {
        throw "Existing .venv cannot run. It has been preserved."
    }

    if ($venvVersion.Trim() -ne "3.12") {
        throw "Existing .venv uses Python $venvVersion instead of 3.12. It has been preserved."
    }

    OK "Existing compatible Python 3.12 .venv found - preserving it"

} else {

    Step "CREATING PYTHON VIRTUAL ENVIRONMENT"

    & $pythonExecutable -m venv $venv

    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $venvPython)) {
        throw "Failed to create Python 3.12 .venv."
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

Step "INSTALLING FASTER-WHISPER BASE MODEL"

Push-Location $AprilRoot
try {
    & $venvPython (Join-Path $AprilRoot "scripts\download_models.py")
    if ($LASTEXITCODE -ne 0) {
        throw "Faster-Whisper model download/validation failed."
    }
    OK "Faster-Whisper base model downloaded and loaded successfully"
}
finally {
    Pop-Location
}

Step "CHECKING OLLAMA"

if (Get-Command ollama -ErrorAction SilentlyContinue) {
    $ollamaVersion = ollama --version 2>&1
    Write-Host "[OLLAMA] $ollamaVersion"
    OK "Ollama found"

    try {
        $models = ollama list 2>&1 | Out-String
        if ($models -match [regex]::Escape([string]$config.ollama.model)) {
            OK "Configured model found: $($config.ollama.model)"
        } else {
            Warn "Configured model not detected: $($config.ollama.model)"
            Warn "Install it with Ollama if you want the local fallback."
        }
    } catch {
        Warn "Ollama was found but its model list could not be queried."
    }
} else {
    Warn "Ollama not found. Cloud providers can still be used."
}

Step "CHECKING NODE.JS / NPM"

$RuntimeRoot = Join-Path $AprilRoot ".runtime"

$nodeExecutable = $null
$npmExecutable = $null
$nodeHome = $null

$supportedNodeMajors = @(22, 24, 26)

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
                $_.lts -and $_.files -contains "win-x64-zip"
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

OK "Node.js and npm verified"

Step "PREPARING GUI SOURCE"

New-Item -ItemType Directory -Force -Path $DependencyRoot | Out-Null
New-Item -ItemType Directory -Force -Path $RuntimeRoot | Out-Null

if (-not (Test-Path -LiteralPath $GuiRoot)) {
    $gitCommand = Get-Command git.exe -ErrorAction SilentlyContinue

    if ($gitCommand) {
        Write-Host "[GUI] Cloning $GuiRepository"
        & $gitCommand.Source clone --depth 1 $GuiRepository $GuiRoot

        if ($LASTEXITCODE -ne 0) {
            throw "GUI source clone failed: $GuiRepository"
        }
    }
    else {
        $guiArchive = Join-Path $DownloadRoot "gui-source.zip"
        $guiArchiveUrl = $GuiRepository.TrimEnd('/')

        if ($guiArchiveUrl.EndsWith('.git')) {
            $guiArchiveUrl = $guiArchiveUrl.Substring(0, $guiArchiveUrl.Length - 4)
        }

        $guiArchiveUrl = "$guiArchiveUrl/archive/refs/heads/main.zip"

        Download-VerifiedFile `
            -Url $guiArchiveUrl `
            -Destination $guiArchive `
            -MinimumBytes 1000

        $guiStaging = Join-Path $DownloadRoot "gui-source-extracted"
        if (Test-Path -LiteralPath $guiStaging) {
            throw "GUI staging directory already exists: $guiStaging"
        }

        Expand-Archive -LiteralPath $guiArchive -DestinationPath $guiStaging
        $guiExtracted = Get-ChildItem -LiteralPath $guiStaging -Directory | Select-Object -First 1

        if (-not $guiExtracted) {
            throw "GUI archive did not contain a source directory."
        }

        Move-Item -LiteralPath $guiExtracted.FullName -Destination $GuiRoot
    }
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
OK "GUI source and lockfile found at $GuiRoot"

$runtimePathFile = Join-Path $RuntimeRoot "jarvis-paths.env"
"JARVIS_GUI_ROOT=$GuiRoot" | Set-Content -LiteralPath $runtimePathFile -Encoding ascii
if ($nodeHome) {
    "JARVIS_NODE_HOME=$nodeHome" | Add-Content -LiteralPath $runtimePathFile -Encoding ascii
} else {
    "JARVIS_NODE_HOME=" | Add-Content -LiteralPath $runtimePathFile -Encoding ascii
}
OK "Portable runtime paths recorded"

Step "INSTALLING HERMES AGENT (OPTIONAL)"

# Hermes is an optional add-on. April runs without it, so a failure here is
# reported as a warning and never stops the rest of setup.
$HermesHome = Join-Path $AprilRoot ".hermes"
$HermesInstallDir = Join-Path $AprilRoot ".hermes-agent"
$HermesReady = $false
$originalHermesHome = $env:HERMES_HOME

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
    Warn "$($_.Exception.Message)"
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

Step "CHECKING GUI DEPENDENCIES"

if (-not (Test-Path -LiteralPath (Join-Path $GuiRoot "package-lock.json") -PathType Leaf)) {
    throw "GUI package-lock.json is missing. Cannot perform reproducible npm installation."
}

Push-Location $GuiRoot

try {
    $guiDependenciesHealthy = Test-AprilGuiDependencies -ProjectRoot $GuiRoot -NpmPath $npmExecutable

    if ($guiDependenciesHealthy) {
        OK "GUI dependencies match both lockfiles - reusing existing node_modules"
    } else {
        Warn "GUI dependency validation failed. Repairing from package-lock.json."

        & $npmExecutable ci --no-audit --no-fund

        if ($LASTEXITCODE -ne 0) {
            throw "npm ci failed. Check network connectivity, disk space and npm output."
        }

        $guiDependenciesHealthy = Test-AprilGuiDependencies -ProjectRoot $GuiRoot -NpmPath $npmExecutable

        if (-not $guiDependenciesHealthy) {
            throw "GUI dependencies remain invalid after npm ci."
        }

        OK "GUI dependencies installed and verified from package-lock.json"
    }

    Step "BUILDING GUI"

    & $npmExecutable run build

    if ($LASTEXITCODE -ne 0) {
        throw "GUI build failed."
    }

    OK "GUI build succeeded"
}
finally {
    Pop-Location
}
Step "TESTING BACKEND"

Push-Location $AprilRoot
try {
    & $venvPython -c "import api.server; print('April backend import: OK')"
    if ($LASTEXITCODE -ne 0) { throw "Backend import test failed" }
    OK "Backend import test passed"
}
finally {
    Pop-Location
}

Step "CONFIGURING BACKGROUND WAKE LISTENER"

$wakeInstaller = Join-Path $AprilRoot "scripts\install_wake_listener.ps1"
if (Test-Path -LiteralPath $wakeInstaller -PathType Leaf) {
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $wakeInstaller -ProjectRoot $AprilRoot
    if ($LASTEXITCODE -ne 0) {
        throw "Background wake listener installation failed."
    }
    OK "Background wake listener configured"
} else {
    throw "Wake listener installer was not found: $wakeInstaller"
}

Step "SETUP COMPLETE"

Write-Host ""
Write-Host "[OK] Python environment ready"
Write-Host "[OK] Python dependencies installed"
Write-Host "[OK] Piper en_US-lessac-high installed and verified"
Write-Host "[OK] Faster-Whisper base model installed and verified"
Write-Host "[OK] .env prepared"
Write-Host "[OK] April configuration validated"
Write-Host "[OK] GUI dependencies installed"
Write-Host "[OK] GUI build passed"
Write-Host "[OK] Backend import passed"
if ($HermesReady) {
    Write-Host "[OK] Hermes Agent installed"
} else {
    Warn "Hermes Agent is not installed (optional)"
}
Write-Host ""
Write-Host "NEXT:"
Write-Host "1. Edit .env and add your own API keys."
Write-Host "2. Ensure Ollama and its configured model are installed if needed."
Write-Host "3. Run start_jarvis.bat."
Write-Host "4. The background wake listener starts automatically at Windows logon."
Write-Host ""
Write-Host "APRIL IS READY." -ForegroundColor Green
Restore-AprilEnvironment
