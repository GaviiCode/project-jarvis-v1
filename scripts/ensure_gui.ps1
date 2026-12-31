# Finds, downloads or updates the JARVIS GUI. Used by setup.ps1 and start_jarvis.bat.
param(
    [string]$ProjectRoot,
    # Also bring the setup-managed copy in .dependencies\gui up to date.
    [switch]$Update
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
$managedGuiRoot = Join-Path $dependencyRoot "gui"
$configuredGuiRoot = $env:JARVIS_GUI_ROOT
$siblingGuiRoot = Join-Path (Split-Path $ProjectRoot -Parent) "holo-listener-aid"
if (-not (Test-Path -LiteralPath (Join-Path $siblingGuiRoot "package.json"))) {
    $siblingGuiRoot = $null
}
$guiRoot = if ($configuredGuiRoot) {
    [System.IO.Path]::GetFullPath($configuredGuiRoot)
} elseif ($siblingGuiRoot) {
    $siblingGuiRoot
} else {
    $managedGuiRoot
}
$stamp = Get-Date -Format "yyyyMMddHHmmssfff"

function Save-GuiPath {
    # start_jarvis.bat already knows the default folder, so record only a custom
    # one. cmd.exe reads the file in the OEM code page.
    $pathFile = Join-Path $ProjectRoot ".runtime\jarvis-paths.env"
    if ($guiRoot -ne $managedGuiRoot) {
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $pathFile) | Out-Null
        "JARVIS_GUI_ROOT=$guiRoot" | Set-Content -LiteralPath $pathFile -Encoding Oem
    } elseif (Test-Path -LiteralPath $pathFile) {
        Remove-Item -LiteralPath $pathFile
    }
}

$repository = if ($env:JARVIS_GUI_REPOSITORY) {
    $env:JARVIS_GUI_REPOSITORY
} else {
    "https://github.com/GaviiCode/holo-listener-aid.git"
}

$git = Get-Command git.exe -ErrorAction SilentlyContinue
if (-not $git) {
    # Fall back to the private copy that setup.ps1 downloads.
    $git = Get-Command (Join-Path $ProjectRoot ".runtime\git\cmd\git.exe") -ErrorAction SilentlyContinue
}
# Give up on a stalled connection instead of waiting forever.
$gitNetwork = @("-c", "http.lowSpeedLimit=1000", "-c", "http.lowSpeedTime=60")

function Get-RepositoryKey([string]$Url) {
    return ($Url.Trim().TrimEnd('/') -replace '\.git$', '').ToLowerInvariant()
}

function Update-ManagedGui {
    # A GUI with local edits, or one from somewhere else, is left as it is.
    if (-not $git -or -not (Test-Path -LiteralPath (Join-Path $guiRoot ".git"))) {
        Write-Host "[GUI] This copy was not downloaded with Git, so it was not updated."
        return
    }

    $origin = [string](& $git.Source -C $guiRoot config --get remote.origin.url)
    if ((Get-RepositoryKey $origin) -ne (Get-RepositoryKey $repository)) {
        Write-Host "[GUI] This copy comes from another repository, so it was not updated."
        return
    }

    # The build rewrites this generated file, so it does not count as an edit.
    & $git.Source -C $guiRoot diff --quiet HEAD -- . ":(exclude)src/routeTree.gen.ts"
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[GUI] This copy has local changes, so it was not updated."
        return
    }
    & $git.Source -C $guiRoot diff --quiet HEAD -- src/routeTree.gen.ts
    if ($LASTEXITCODE -eq 1) {
        & $git.Source -C $guiRoot checkout --quiet HEAD -- src/routeTree.gen.ts
    }

    # Setup generates a lockfile when the GUI has none. Move it out of the way,
    # because Git will not replace an untracked file with a downloaded one.
    $lockFile = Join-Path $guiRoot "package-lock.json"
    $savedLock = Join-Path $guiRoot ".git\package-lock.$stamp.json"
    if ((Test-Path -LiteralPath $lockFile) -and
        -not (& $git.Source -C $guiRoot ls-files -- package-lock.json)) {
        Move-Item -LiteralPath $lockFile -Destination $savedLock
    }

    Write-Host "[GUI] Checking for a newer GUI"
    & $git.Source @gitNetwork -C $guiRoot pull --ff-only --quiet
    $pullResult = $LASTEXITCODE

    if ((Test-Path -LiteralPath $savedLock) -and -not (Test-Path -LiteralPath $lockFile)) {
        Move-Item -LiteralPath $savedLock -Destination $lockFile
    }

    if ($pullResult -eq 0) {
        Write-Host "[GUI] GUI is up to date"
    } else {
        Write-Host "[WARNING] The GUI could not be updated. Keeping the current version." -ForegroundColor Yellow
    }
}

if (Test-Path -LiteralPath (Join-Path $guiRoot "package.json")) {
    Write-Host "[GUI] Existing GUI source found: $guiRoot"
    if ($Update -and $guiRoot -eq $managedGuiRoot) { Update-ManagedGui }
    Save-GuiPath
    exit 0
}

New-Item -ItemType Directory -Force -Path $dependencyRoot | Out-Null

if (Test-Path -LiteralPath $guiRoot) {
    if ($guiRoot -ne $managedGuiRoot) {
        throw "GUI directory exists but is incomplete: $guiRoot. Remove that incomplete directory and retry."
    }
    # Left over from an interrupted download.
    $incomplete = "$guiRoot.incomplete.$stamp"
    Write-Host "[GUI] Incomplete GUI folder preserved as $incomplete"
    Move-Item -LiteralPath $guiRoot -Destination $incomplete
}

$cloned = $false
if ($git) {
    Write-Host "[GUI] Downloading GUI source from $repository"
    Write-Host "[GUI] If a GitHub sign-in window opens, use an account with access to it."
    & $git.Source @gitNetwork clone --depth 1 $repository $guiRoot
    $cloned = ($LASTEXITCODE -eq 0)
}

if (-not $cloned) {
    $downloadRoot = Join-Path $ProjectRoot ".install-temp\downloads"
    $archive = Join-Path $downloadRoot "gui-source-$stamp.zip"
    $staging = Join-Path $downloadRoot "gui-source-$stamp"
    $archiveUrl = ($repository.TrimEnd('/') -replace '\.git$', '') + "/archive/refs/heads/main.zip"
    New-Item -ItemType Directory -Force -Path $downloadRoot | Out-Null

    Write-Host "[GUI] Git could not be used; downloading GUI archive"
    Invoke-WebRequest -Uri $archiveUrl -OutFile $archive -UseBasicParsing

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

Save-GuiPath
exit 0
