param(
    [string]$ProjectRoot
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

if (-not $ProjectRoot) {
    $ProjectRoot = [System.IO.Path]::GetFullPath(
        (Join-Path $PSScriptRoot "..")
    )
}

$ProjectRoot = [System.IO.Path]::GetFullPath($ProjectRoot)
$dependencyRoot = Join-Path $ProjectRoot ".dependencies"
$guiRoot = Join-Path $dependencyRoot "gui"
$repository = if ($env:JARVIS_GUI_REPOSITORY) {
    $env:JARVIS_GUI_REPOSITORY
} else {
    "https://github.com/GaviiCode/holo-listener-aid.git"
}

if (Test-Path -LiteralPath (Join-Path $guiRoot "package.json")) {
    Write-Host "[GUI] Existing GUI source found: $guiRoot"
    exit 0
}

New-Item -ItemType Directory -Force -Path $dependencyRoot | Out-Null

if (Test-Path -LiteralPath $guiRoot) {
    throw "GUI directory exists but is incomplete: $guiRoot. Remove that incomplete directory and retry."
}

$git = Get-Command git.exe -ErrorAction SilentlyContinue

if ($git) {
    Write-Host "[GUI] Downloading GUI source from $repository"
    & $git.Source clone --depth 1 $repository $guiRoot

    if ($LASTEXITCODE -ne 0) {
        throw "GUI Git clone failed."
    }
}
else {
    $downloadRoot = Join-Path $ProjectRoot ".install-temp\downloads"
    $archive = Join-Path $downloadRoot "gui-source.zip"
    $archiveUrl = $repository.TrimEnd('/')

    if ($archiveUrl.EndsWith('.git')) {
        $archiveUrl = $archiveUrl.Substring(0, $archiveUrl.Length - 4)
    }

    $archiveUrl = "$archiveUrl/archive/refs/heads/main.zip"
    New-Item -ItemType Directory -Force -Path $downloadRoot | Out-Null

    Write-Host "[GUI] Git is unavailable; downloading GUI archive"
    Invoke-WebRequest -Uri $archiveUrl -OutFile $archive -UseBasicParsing

    $staging = Join-Path $downloadRoot "gui-source-extracted"
    if (Test-Path -LiteralPath $staging) {
        throw "GUI extraction directory already exists: $staging"
    }

    Expand-Archive -LiteralPath $archive -DestinationPath $staging
    $source = Get-ChildItem -LiteralPath $staging -Directory | Select-Object -First 1

    if (-not $source) {
        throw "GUI archive did not contain a source directory."
    }

    Move-Item -LiteralPath $source.FullName -Destination $guiRoot
}

if (-not (Test-Path -LiteralPath (Join-Path $guiRoot "package.json"))) {
    throw "GUI source was downloaded but package.json is missing: $guiRoot"
}

Write-Host "[GUI] GUI source is ready: $guiRoot"
