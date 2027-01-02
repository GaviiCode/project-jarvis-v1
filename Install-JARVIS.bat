@echo off
setlocal EnableExtensions DisableDelayedExpansion
title JARVIS INSTALLER

REM ============================================================
REM  JARVIS single-file installer
REM
REM  Put this file where JARVIS should live and double-click it.
REM  A small window downloads the project into a JARVIS folder
REM  next to this file, signing in to GitHub in your browser if
REM  needed. Then the JARVIS Setup window takes over.
REM  Running it again updates and repairs the same folder.
REM
REM  The lines after "POWERSHELL PART" below are that small window.
REM ============================================================

set "JARVIS_INSTALLER=%~f0"
set "JARVIS_HERE=%~dp0"
set "PS=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"

echo Opening JARVIS Setup...
"%PS%" -NoProfile -ExecutionPolicy Bypass -STA -Command "$text = [IO.File]::ReadAllText($env:JARVIS_INSTALLER); $part = $text.Substring($text.LastIndexOf('# POWERSHELL PART')); & ([ScriptBlock]::Create($part))"
if not errorlevel 1 exit /b 0

echo.
echo [ERROR] The JARVIS installer could not run on this PC. The message is above.
echo Install the latest Windows updates, or ask whoever manages this PC.
echo.
pause
exit /b 1

# POWERSHELL PART
$ErrorActionPreference = "Stop"

# First run this same part again without a console, because Windows Terminal ignores
# requests to hide one. The console waits until the window is visible, then closes.
$readyName = $env:JARVIS_READY
Remove-Item Env:JARVIS_READY -ErrorAction SilentlyContinue
if (-not $readyName) {
    $readyName = "Local\JarvisInstaller-$PID"
    $ready = New-Object Threading.EventWaitHandle $false, "ManualReset", $readyName
    $start = New-Object Diagnostics.ProcessStartInfo "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
    $start.Arguments = '-NoProfile -ExecutionPolicy Bypass -STA -Command "$text = [IO.File]::ReadAllText($env:JARVIS_INSTALLER); $part = $text.Substring($text.LastIndexOf(''# POWERSHELL '' + ''PART'')); & ([ScriptBlock]::Create($part))"'
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.EnvironmentVariables["JARVIS_READY"] = $readyName
    $process = [Diagnostics.Process]::Start($start)
    while (-not $ready.WaitOne(200) -and -not $process.HasExited) { }
    if (-not $process.HasExited -or $process.ExitCode -eq 0) { exit 0 }
    # It could not start, so carry on here, where the message can be read.
    $readyName = ""
}
Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase

$shared = [hashtable]::Synchronized(@{
    Here = $env:JARVIS_HERE.TrimEnd("\")
    Text = "Checking this PC..."
    Problem = ""
    Done = $false
    File = ""
    Updated = $false
    Repository = if ($env:JARVIS_REPOSITORY) { $env:JARVIS_REPOSITORY } else { "https://github.com/GaviiCode/project-jarvis-v1.git" }
    # Official portable Git for Windows, pinned to one version and checksum.
    GitUrl = if ($env:JARVIS_GIT_URL) { $env:JARVIS_GIT_URL } else { "https://github.com/git-for-windows/git/releases/download/v2.56.1.windows.2/MinGit-2.56.1.2-64-bit.zip" }
    GitSha = "e9a9cad9be796c049d2bf709aadb728d85615011675b8e0c67548bda66f30d28"
})
$shared.Target = Join-Path $shared.Here "JARVIS"

$download = {
    param($shared)
    $ErrorActionPreference = "Stop"
    $here = $shared.Here
    $target = $shared.Target
    $work = Join-Path $here "JARVIS-download"
    $system = Join-Path $env:SystemRoot "System32"

    function Invoke-Program([string]$File, [string]$Arguments, [string]$Folder = $here) {
        # Run a program without a console window, and return its exit code.
        $start = New-Object Diagnostics.ProcessStartInfo $File, $Arguments
        $start.UseShellExecute = $false
        $start.CreateNoWindow = $true
        $start.WorkingDirectory = $Folder
        $start.EnvironmentVariables["GIT_TERMINAL_PROMPT"] = "0"
        $process = [Diagnostics.Process]::Start($start)
        $shared.ProcessId = $process.Id
        $process.WaitForExit()
        $shared.ProcessId = 0
        return $process.ExitCode
    }

    try {
        # Check this PC and location.
        if ($env:PROCESSOR_ARCHITECTURE -ne "AMD64") { throw "JARVIS needs 64-bit Windows 10 or 11 on an Intel or AMD processor." }
        if (-not (Test-Path -LiteralPath "$system\curl.exe") -or -not (Test-Path -LiteralPath "$system\tar.exe")) { throw "This version of Windows is too old. Install the latest Windows updates and try again." }
        if ($here.StartsWith("\\")) { throw "Copy this file to a folder on this PC. Network folders are not supported." }
        if ($here -match "OneDrive") { throw "This folder syncs with OneDrive. Move this file elsewhere, such as C:\Apps, and try again." }
        if (-not (Test-Path -LiteralPath "$target\.venv\Scripts\python.exe") -and (New-Object IO.DriveInfo $here.Substring(0, 1)).AvailableFreeSpace -lt 13GB) {
            throw "This drive needs at least 13 GB of free space. Free some space, or move this file to another drive, and try again."
        }
        if ((Test-Path -LiteralPath $target) -and -not (Test-Path -LiteralPath "$target\.git")) { throw "A JARVIS folder that this installer did not make is already here. Rename it and try again." }

        # Find Git, or download a private copy.
        $gitIsNew = $false
        $found = Get-Command git.exe -ErrorAction SilentlyContinue | Select-Object -First 1
        $git = if ($found) { $found.Source } else { "$target\.runtime\git\cmd\git.exe" }
        if (-not (Test-Path -LiteralPath $git)) {
            $git = "$work\git\cmd\git.exe"
            $gitIsNew = $true
        }
        if (-not (Test-Path -LiteralPath $git)) {
            $shared.Text = "Downloading Git, which fetches JARVIS..."
            try { New-Item -ItemType Directory -Force -Path $work | Out-Null } catch { throw "This folder cannot be written to. Move this file to another folder and try again." }
            $zip = "$work\git.zip"
            $shared.File = $zip
            for ($try = 1; ; $try++) {
                $code = Invoke-Program "$system\curl.exe" ('--fail --location --silent --connect-timeout 30 --speed-limit 1000 --speed-time 60 --continue-at - --output "{0}" "{1}"' -f $zip, $shared.GitUrl)
                if ($code -eq 0) { break }
                # 22, 33 and 36: the server refused to resume, so start the download over.
                if ($code -in 22, 33, 36 -and (Test-Path -LiteralPath $zip)) { Remove-Item -LiteralPath $zip }
                if ($try -ge 5) { throw "Git could not be downloaded. Check the internet connection and try again." }
                Start-Sleep -Seconds 3
            }
            $shared.File = ""
            if ((Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash -ne $shared.GitSha) {
                Remove-Item -LiteralPath $zip
                throw "The Git download was damaged, so it was not used. Try again."
            }
            # tar cannot open paths with non-English letters, so use relative names.
            New-Item -ItemType Directory -Force -Path "$work\unpack" | Out-Null
            if ((Invoke-Program "$system\tar.exe" "-xf git.zip -C unpack" $work) -ne 0) { throw "Git could not be unpacked. Try again." }
            Move-Item -LiteralPath "$work\unpack" -Destination "$work\git"
            if (-not (Test-Path -LiteralPath $git)) { throw "Git was unpacked, but it is incomplete. Delete the JARVIS-download folder and try again." }
        }

        # Download or update JARVIS.
        if (Test-Path -LiteralPath "$target\.git") {
            $shared.Text = "Updating JARVIS..."
            $shared.Updated = $true
            if ((Invoke-Program $git ('-C "{0}" pull --ff-only' -f $target)) -ne 0) {
                $shared.Text = "The update was skipped. Continuing with the version already here."
                Start-Sleep -Seconds 3
            }
        }
        else {
            $shared.Text = "Downloading JARVIS. If a GitHub window opens, sign in with an account that was invited to JARVIS."
            if ((Invoke-Program $git ('clone "{0}" "{1}"' -f $shared.Repository, $target)) -ne 0) {
                throw "JARVIS could not be downloaded. Check the internet connection, and that your GitHub account was invited to the project."
            }
        }
        if (-not (Test-Path -LiteralPath "$target\setup.bat")) { throw "The JARVIS folder is incomplete. Rename it and try again." }

        # Hand the private Git to setup so it is not downloaded twice.
        if ($gitIsNew -and -not (Test-Path -LiteralPath "$target\.runtime\git")) {
            try {
                New-Item -ItemType Directory -Force -Path "$target\.runtime" | Out-Null
                Move-Item -LiteralPath "$work\git" -Destination "$target\.runtime\git"
                Remove-Item -LiteralPath "$work\git.zip" -ErrorAction SilentlyContinue
                [IO.Directory]::Delete($work)
            } catch { }
        }
        $shared.Text = "Opening JARVIS Setup..."
    }
    catch { $shared.Problem = $_.Exception.Message }
    $shared.Done = $true
}

$window = [Windows.Markup.XamlReader]::Parse(@'
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation" xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="JARVIS Setup" Width="540" SizeToContent="Height" ResizeMode="CanMinimize" WindowStartupLocation="CenterScreen"
        Background="#161616" Foreground="#EDEDED" FontFamily="Segoe UI" FontSize="14">
  <StackPanel Margin="36,30">
    <TextBlock x:Name="Heading" Text="Getting JARVIS" FontSize="26" FontWeight="SemiBold"/>
    <TextBlock x:Name="Message" TextWrapping="Wrap" Foreground="#C4C4C4" Margin="0,10,0,18" MinHeight="40" AutomationProperties.LiveSetting="Polite"/>
    <ProgressBar x:Name="Bar" IsIndeterminate="True" Height="6" Foreground="#4CC79E" Background="#2C2C2C" BorderThickness="0"/>
    <TextBlock x:Name="Place" TextWrapping="Wrap" Foreground="#A9A9A9" FontSize="12" Margin="0,14,0,0"/>
    <StackPanel Orientation="Horizontal" HorizontalAlignment="Right" Margin="0,20,0,0">
      <Button x:Name="Retry" Content="Try again" Padding="20,8" Margin="0,0,10,0" Background="#4CC79E" Foreground="#07120E" BorderThickness="0" Visibility="Collapsed"/>
      <Button x:Name="Cancel" Content="Cancel" Padding="20,8" Background="#2A2A2A" Foreground="#EDEDED" BorderBrush="#3D3D3D"/>
    </StackPanel>
  </StackPanel>
</Window>
'@)
$part = @{}
foreach ($name in "Heading", "Message", "Bar", "Place", "Retry", "Cancel") { $part[$name] = $window.FindName($name) }
$part.Place.Text = "JARVIS will be in $($shared.Target)"
$job = @{ Shell = $null }

function Start-Download {
    $shared.Problem = ""; $shared.Done = $false; $shared.File = ""; $shared.ProcessId = 0
    $part.Heading.Text = "Getting JARVIS"
    $part.Bar.Visibility = "Visible"
    $part.Retry.Visibility = "Collapsed"
    $job.Shell = [PowerShell]::Create()
    [void]$job.Shell.AddScript($download.ToString()).AddArgument($shared)
    [void]$job.Shell.BeginInvoke()
}

$timer = New-Object Windows.Threading.DispatcherTimer
$timer.Interval = [TimeSpan]::FromMilliseconds(300)
$timer.Add_Tick({
    $part.Message.Text = $shared.Text
    if ($shared.File -and (Test-Path -LiteralPath $shared.File)) { $part.Message.Text += " {0:N0} MB" -f ((Get-Item -LiteralPath $shared.File).Length / 1MB) }
    if (-not $shared.Done) { return }
    $shared.Done = $false
    if ($shared.Problem) {
        $part.Heading.Text = "JARVIS wasn't downloaded"
        $part.Message.Text = $shared.Problem
        $shared.Text = $shared.Problem
        $part.Bar.Visibility = "Collapsed"
        $part.Retry.Visibility = "Visible"
        return
    }
    $timer.Stop()
    # The project's own window takes over.
    $option = if ($shared.Updated) { "-Update" } else { "" }
    Start-Process -FilePath $env:ComSpec -ArgumentList ('/c ".\setup.bat {0}"' -f $option) -WorkingDirectory $shared.Target -WindowStyle Hidden
    $window.Close()
})
$part.Retry.Add_Click({ $shared.Text = "Checking this PC..."; Start-Download })
$part.Cancel.Add_Click({ $window.Close() })
$window.Add_Closed({
    $timer.Stop()
    if ($shared.ProcessId) { & (Join-Path $env:SystemRoot "System32\taskkill.exe") /PID $shared.ProcessId /T /F | Out-Null }
})

# Draw the window before the work starts, so it isn't blank on a slow PC.
$window.Add_ContentRendered({
    # The console may have been closed already.
    try { if ($readyName) { [void][Threading.EventWaitHandle]::OpenExisting($readyName).Set() } } catch { }
    Start-Download
    $timer.Start()
})
[void]$window.ShowDialog()
