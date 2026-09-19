# ============================================================
# PROJECT JARVIS - SETUP SCRIPT
# ============================================================

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$JarvisRoot = (Resolve-Path (Split-Path -Parent $MyInvocation.MyCommand.Path)).Path
$GuiRoot = [System.IO.Path]::GetFullPath((Join-Path $JarvisRoot "..\holo-listener-aid"))

function Step($Message) {
    Write-Host ""
    Write-Host "============================================================" -ForegroundColor Cyan
    Write-Host " $Message" -ForegroundColor Cyan
    Write-Host "============================================================" -ForegroundColor Cyan
}
function OK($Message)   { Write-Host "[OK] $Message" -ForegroundColor Green }
function Warn($Message){ Write-Host "[WARNING] $Message" -ForegroundColor Yellow }

Clear-Host
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "                 PROJECT JARVIS SETUP" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "JARVIS root: $JarvisRoot"
Write-Host "GUI root:    $GuiRoot"

Step "CHECKING PROJECT FILES"

$required = @(
    "requirements.txt",
    ".env.example",
    "data\config.json",
    "api\server.py"
)

foreach ($file in $required) {
    if (-not (Test-Path (Join-Path $JarvisRoot $file))) {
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

$venv = Join-Path $JarvisRoot ".venv"
$venvPython = Join-Path $venv "Scripts\python.exe"

if (Test-Path $venvPython) {
    OK "Existing .venv found - reusing it"
} else {
    & $pythonCmd -m venv $venv
    if (-not (Test-Path $venvPython)) {
        throw "Failed to create .venv"
    }
    OK ".venv created"
}

Step "INSTALLING PYTHON DEPENDENCIES"

& $venvPython -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "pip upgrade failed" }

& $venvPython -m pip install -r (Join-Path $JarvisRoot "requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "requirements.txt installation failed" }

OK "Python dependencies installed"

Step "VALIDATING PYTHON ENVIRONMENT"

& $venvPython -m pip check
if ($LASTEXITCODE -ne 0) {
    throw "pip check reported dependency conflicts"
}
OK "pip check passed"

Step "PREPARING .ENV"

$envFile = Join-Path $JarvisRoot ".env"
$envExample = Join-Path $JarvisRoot ".env.example"

if (Test-Path $envFile) {
    OK ".env already exists - preserving it"
} else {
    Copy-Item $envExample $envFile
    OK ".env created from .env.example"
    Warn "Edit .env and add your own API keys before using cloud services."
}

Step "VALIDATING JARVIS CONFIGURATION"

$configPath = Join-Path $JarvisRoot "data\config.json"

try {
    $config = Get-Content $configPath -Raw | ConvertFrom-Json
} catch {
    throw "data\config.json contains invalid JSON"
}

Write-Host "[CONFIG] Primary : $($config.provider.primary)"
Write-Host "[CONFIG] Fallback: $($config.provider.fallback)"
Write-Host "[CONFIG] Assistant: $($config.assistant.name)"
Write-Host "[CONFIG] Wake phrase: $($config.assistant.wake_phrase)"
OK "Configuration validated"

Step "CHECKING TTS MODELS"

$tts = Join-Path $JarvisRoot "models\tts"

$alanModel = Join-Path $tts "en_GB-alan-medium.onnx"
$alanJson  = Join-Path $tts "en_GB-alan-medium.onnx.json"

if (Test-Path $alanModel) {
    OK "Alan Piper model found"
} else {
    Warn "Alan Piper model missing: models\tts\en_GB-alan-medium.onnx"
}

if (Test-Path $alanJson) {
    OK "Alan Piper model configuration found"
} else {
    Warn "Alan Piper model configuration missing"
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
    if ($LASTEXITCODE -ne 0) {
        throw "npm install failed"
    }
    OK "GUI dependencies installed"

    Step "BUILDING GUI"

    npm run build
    if ($LASTEXITCODE -ne 0) {
        throw "GUI build failed"
    }
    OK "GUI build succeeded"
}
finally {
    Pop-Location
}

Step "TESTING BACKEND"

Push-Location $JarvisRoot
try {
    & $venvPython -c "import api.server; print('JARVIS backend import: OK')"
    if ($LASTEXITCODE -ne 0) {
        throw "Backend import test failed"
    }
    OK "Backend import test passed"
}
finally {
    Pop-Location
}

Step "SETUP COMPLETE"

Write-Host ""
Write-Host "[OK] Python environment ready"
Write-Host "[OK] Python dependencies installed"
Write-Host "[OK] pip check passed"
Write-Host "[OK] .env prepared"
Write-Host "[OK] JARVIS configuration validated"
Write-Host "[OK] GUI dependencies installed"
Write-Host "[OK] GUI build passed"
Write-Host "[OK] Backend import passed"
Write-Host ""
Write-Host "NEXT:"
Write-Host "1. Edit .env and add your own API keys."
Write-Host "2. Ensure Ollama/model is installed if you want local fallback."
Write-Host "3. Run start_jarvis.bat."
Write-Host "4. Run start_wake_listener.bat if required."
Write-Host ""
Write-Host "PROJECT JARVIS IS READY." -ForegroundColor Green
