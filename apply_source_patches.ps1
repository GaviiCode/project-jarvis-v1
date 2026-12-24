$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$Root = (Resolve-Path (Split-Path -Parent $MyInvocation.MyCommand.Path)).Path

function Replace-ExactText {
    param(
        [string]$Path,
        [string]$Old,
        [string]$New,
        [string]$Description
    )

    $FullPath = Join-Path $Root $Path
    if (-not (Test-Path $FullPath)) { throw "File not found: $Path" }

    $Content = Get-Content -LiteralPath $FullPath -Raw
    $Content = $Content.Replace("`r`n", "`n")

    if ($Content.Contains($New)) {
        Write-Host "[SKIP] Already applied: $Description" -ForegroundColor Yellow
        return
    }
    if (-not $Content.Contains($Old)) {
        throw "Could not find expected source text in $Path. No change made for: $Description"
    }

    $Backup = "$FullPath.portability-backup"
    if (-not (Test-Path $Backup)) {
        Copy-Item -LiteralPath $FullPath -Destination $Backup
    }

    $Updated = $Content.Replace($Old, $New)
    Set-Content -LiteralPath $FullPath -Value $Updated -Encoding UTF8 -NoNewline
    Write-Host "[OK] Updated $Path - $Description" -ForegroundColor Green
}

$OldTts = @"
    DEFAULT_MODEL = (
        Path("models")
        / "tts"
        / "en_US-lessac-high.onnx"
    )
"@
$NewTts = @"
    PROJECT_ROOT = Path(__file__).resolve().parents[1]
    DEFAULT_MODEL = PROJECT_ROOT / "models" / "tts" / "en_US-lessac-high.onnx"
"@

$OldOffline = @"
    MODEL_PATH = (
        Path("models")
        / "tts"
        / f"{VOICE_NAME}.onnx"
    )
"@
$NewOffline = @"
    PROJECT_ROOT = Path(__file__).resolve().parents[2]
    MODEL_PATH = PROJECT_ROOT / "models" / "tts" / f"{VOICE_NAME}.onnx"
"@

$OldWake = @"
            compute_type=WHISPER_COMPUTE_TYPE,
        )
"@
$NewWake = @"
            compute_type=WHISPER_COMPUTE_TYPE,
            local_files_only=True,
        )
"@

Replace-ExactText -Path "voice\tts_engine.py" -Old $OldTts -New $NewTts -Description "Use project-relative Piper model path"
Replace-ExactText -Path "voice\tts\offline_provider.py" -Old $OldOffline -New $NewOffline -Description "Use project-relative Piper provider path"
Replace-ExactText -Path "wake_launcher.py" -Old $OldWake -New $NewWake -Description "Check local Whisper model without downloading at wake-listener startup"

Write-Host ""
Write-Host "Patch complete. Backups use the .portability-backup suffix." -ForegroundColor Cyan
Write-Host "Review the changed files before running setup.ps1."
