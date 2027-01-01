# Removes everything that starts JARVIS without being asked: logon tasks and
# Startup folder entries made by setup, or by hand for older versions.
# JARVIS itself is left alone and still starts with start_jarvis.bat.
param(
    # Also stop a wake listener that is already running.
    [switch]$StopListener
)

$ErrorActionPreference = "Stop"
$launchers = 'wake_launcher\.py|start_wake_listener\.bat|start_jarvis\.bat'
$failed = $false
$removed = 0

# Matched by what they run, so a renamed task is found too.
$tasks = @(Get-ScheduledTask -TaskPath "\" -ErrorAction SilentlyContinue | Where-Object {
    (@($_.Actions | ForEach-Object { "$($_.Execute) $($_.Arguments)" }) -join " ") -match $launchers
})
foreach ($task in $tasks) {
    try {
        Unregister-ScheduledTask -TaskName $task.TaskName -TaskPath $task.TaskPath -Confirm:$false
        Write-Host "[AUTO-START] Removed logon task: $($task.TaskName)"
        $removed++
    }
    catch {
        Write-Host "[AUTO-START] Could not remove task '$($task.TaskName)': $($_.Exception.Message)"
        $failed = $true
    }
}

$shell = New-Object -ComObject WScript.Shell
foreach ($name in "Startup", "CommonStartup") {
    $folder = [Environment]::GetFolderPath($name)
    if (-not $folder -or -not (Test-Path -LiteralPath $folder)) { continue }

    foreach ($file in @(Get-ChildItem -LiteralPath $folder -File)) {
        try {
            if ($file.Extension -eq ".lnk") {
                $link = $shell.CreateShortcut($file.FullName)
                $runs = "$($link.TargetPath) $($link.Arguments)"
            }
            elseif ($file.Extension -in ".bat", ".cmd", ".vbs", ".ps1") {
                $runs = Get-Content -LiteralPath $file.FullName -Raw
            }
            else { continue }

            if ($runs -notmatch $launchers) { continue }
            Remove-Item -LiteralPath $file.FullName -Force
            Write-Host "[AUTO-START] Removed Startup entry: $($file.Name)"
            $removed++
        }
        catch {
            Write-Host "[AUTO-START] Could not remove '$($file.Name)': $($_.Exception.Message)"
            $failed = $true
        }
    }
}

if ($StopListener) {
    $listeners = @(Get-CimInstance Win32_Process -Filter "Name LIKE 'python%'" |
        Where-Object { $_.CommandLine -match 'wake_launcher\.py' })
    foreach ($process in $listeners) {
        # A venv's python.exe runs a child, which may already have ended.
        Stop-Process -Id $process.ProcessId -Force -ErrorAction SilentlyContinue
        Write-Host "[AUTO-START] Stopped wake listener (PID $($process.ProcessId))"
    }
}

if ($failed) { exit 1 }
if ($removed -eq 0) { Write-Host "[AUTO-START] No JARVIS auto-start entries found." }
exit 0
