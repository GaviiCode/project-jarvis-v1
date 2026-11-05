# ============================================================
# APRIL - PORTABLE SETUP SCRIPT
# ============================================================

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
$ProgressPreference = "SilentlyContinue"

$AprilRoot = (Resolve-Path (Split-Path -Parent $MyInvocation.MyCommand.Path)).Path
$GuiRoot = [System.IO.Path]::GetFullPath((Join-Path $AprilRoot "..\holo-listener-aid"))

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

    if (Test-Path $Destination) {
        $existing = Get-Item $Destination
        $valid = $existing.Length -ge $MinimumBytes

        if ($valid -and $ExpectedSha256) {
            $actualHash = (Get-FileHash -Path $Destination -Algorithm SHA256).Hash.ToLowerInvariant()
            $valid = ($actualHash -eq $ExpectedSha256.ToLowerInvariant())
        }

        if ($valid) {
            OK "Existing model file verified: $(Split-Path -Leaf $Destination)"
            return
        }

        $backupName = "$Destination.corrupt.$(Get-Date -Format 'yyyyMMddHHmmss')"
        Warn "Existing model file failed validation; preserving it as $backupName"
        Move-Item -LiteralPath $Destination -Destination $backupName
    }

    $partial = "$Destination.partial"
    if (Test-Path $partial) {
        Remove-Item -LiteralPath $partial -Force
    }

    Write-Host "[DOWNLOAD] $(Split-Path -Leaf $Destination)"
    try {
        Invoke-WebRequest -Uri $Url -OutFile $partial -UseBasicParsing
        if (-not (Test-Path $partial)) {
            throw "Download did not create a file."
        }

        $downloaded = Get-Item $partial
        if ($downloaded.Length -lt $MinimumBytes) {
            throw "Downloaded file is unexpectedly small ($($downloaded.Length) bytes)."
        }

        if ($ExpectedSha256) {
            $actualHash = (Get-FileHash -Path $partial -Algorithm SHA256).Hash.ToLowerInvariant()
            if ($actualHash -ne $ExpectedSha256.ToLowerInvariant()) {
                throw "SHA-256 verification failed for $(Split-Path -Leaf $Destination)."
            }
        }

        Move-Item -LiteralPath $partial -Destination $Destination -Force
        OK "Downloaded and verified: $(Split-Path -Leaf $Destination)"
    }
    catch {
        if (Test-Path $partial) {
            Remove-Item -LiteralPath $partial -Force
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

if (-not (Test-Path $GuiRoot)) {
    throw "GUI directory not found: $GuiRoot"
}
if (-not (Test-Path (Join-Path $GuiRoot "package.json"))) {
    throw "GUI package.json not found: $GuiRoot\package.json"
}
OK "GUI directory and package.json found"

Step "CHECKING PYTHON"

$pythonCmd = $null
if (Get-Command py -ErrorAction SilentlyContinue) {
    $pythonCmd = "py"
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    $pythonCmd = "python"
} else {
    throw "Python was not found. Install Python 3.12.x and run setup again."
}

$pythonVersion = & $pythonCmd --version 2>&1
Write-Host "[PYTHON] $pythonVersion"
if ($pythonVersion -notmatch "Python 3\.12") {
    Warn "This project was developed/tested with Python 3.12.x. Detected: $pythonVersion"
}

Step "CREATING PYTHON VIRTUAL ENVIRONMENT"

$venv = Join-Path $AprilRoot ".venv"
$venvPython = Join-Path $venv "Scripts\python.exe"

if (Test-Path $venvPython) {
    OK "Existing .venv found - reusing it"
} else {
    & $pythonCmd -m venv $venv
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $venvPython)) {
        throw "Failed to create .venv"
    }
    OK ".venv created"
}

Step "INSTALLING PYTHON DEPENDENCIES"

& $venvPython -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "pip upgrade failed" }

& $venvPython -m pip install -r (Join-Path $AprilRoot "requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "requirements.txt installation failed" }
OK "Python dependencies installed"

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
$piperModelSha256 = "4cabf7c3a638017137dc21928c5870002d4fe3f38228a843cc9b764ddcbcd9e09"

Download-VerifiedFile `
    -Url $piperModelUrl `
    -Destination $piperModel `
    -MinimumBytes 100000000 `
    -ExpectedSha256 $piperModelSha256

Download-VerifiedFile `
    -Url $piperConfigUrl `
    -Destination $piperConfig `
    -MinimumBytes 1000

try {
    $null = Get-Content $piperConfig -Raw | ConvertFrom-Json
} catch {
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

if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    throw "Node.js was not found. Install Node.js LTS and rerun setup."
}
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
    throw "npm was not found. Install Node.js LTS and rerun setup."
}

Write-Host "[NODE] $(node --version)"
Write-Host "[NPM]  $(npm --version)"
OK "Node.js and npm found"

Step "INSTALLING GUI DEPENDENCIES"

Push-Location $GuiRoot
try {
    npm install
    if ($LASTEXITCODE -ne 0) { throw "npm install failed" }
    OK "GUI dependencies installed"

    Step "BUILDING GUI"
    npm run build
    if ($LASTEXITCODE -ne 0) { throw "GUI build failed" }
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
Write-Host ""
Write-Host "NEXT:"
Write-Host "1. Edit .env and add your own API keys."
Write-Host "2. Ensure Ollama and its configured model are installed if needed."
Write-Host "3. Run start_jarvis.bat."
Write-Host "4. Run start_wake_listener.bat to enable the wake listener."
Write-Host ""
Write-Host "APRIL IS READY." -ForegroundColor Green
