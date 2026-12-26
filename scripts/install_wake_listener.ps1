param(
    [Parameter(Mandatory = $true)]
    [string]$ProjectRoot,
    [switch]$NonInteractive
)

$ErrorActionPreference = "Stop"
$resolvedRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
$python = Join-Path $resolvedRoot ".venv\Scripts\pythonw.exe"
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    $python = Join-Path $resolvedRoot ".venv\Scripts\python.exe"
}
$listener = Join-Path $resolvedRoot "wake_launcher.py"
$taskName = "APRIL Wake Listener"

if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw "JARVIS Python runtime was not found: $python"
}
if (-not (Test-Path -LiteralPath $listener -PathType Leaf)) {
    throw "Wake listener was not found: $listener"
}

$existing = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if (-not $existing -and -not $NonInteractive) {
    $answer = Read-Host "Install APRIL's background wake listener at Windows logon? (Y/N)"
    # Quoted because a missing answer would otherwise count as yes.
    if ("$answer" -notmatch "^(y|yes)$") {
        Write-Host "[WAKE] Background listener installation skipped."
        exit 0
    }
}

$argument = '"{0}"' -f $listener
$action = New-ScheduledTaskAction `
    -Execute $python `
    -Argument $argument `
    -WorkingDirectory $resolvedRoot
$trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$principal = New-ScheduledTaskPrincipal `
    -UserId "$env:USERDOMAIN\$env:USERNAME" `
    -LogonType Interactive `
    -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -RestartCount 999 `
    -RestartInterval (New-TimeSpan -Minutes 1)

Register-ScheduledTask `
    -TaskName $taskName `
    -Action $action `
    -Trigger $trigger `
    -Principal $principal `
    -Settings $settings `
    -Description "Keeps APRIL's lightweight wake-word listener active and starts JARVIS when APRIL is heard." `
    -Force | Out-Null

Start-ScheduledTask -TaskName $taskName
Write-Host "[WAKE] Background listener installed and started: $taskName"
