# The JARVIS Setup window: installs JARVIS, asks for API keys, and finds and repairs faults.
# It uses only what Windows already has. setup.ps1 does the installing.
# Keep this file in plain ASCII for Windows PowerShell 5.1.

param(
    # Start repairing at once. Install-JARVIS.bat uses this after an update.
    [switch]$Update,
    # Load the window without showing it, for tests.
    [switch]$NoShow,
    [string]$Root
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$InstallerFolder = Split-Path -Parent $MyInvocation.MyCommand.Path
$AppRoot = if ($Root) { [IO.Path]::GetFullPath($Root) } else { Split-Path -Parent $InstallerFolder }
$EnvPath = Join-Path $AppRoot ".env"
$EnvExample = Join-Path $AppRoot ".env.example"
$LogFolder = Join-Path $AppRoot ".install-temp\logs"
# Exists from the start of an installation until it succeeds.
$UnfinishedMark = Join-Path $AppRoot ".install-temp\setup-unfinished"

function Open-TextSetup {
    # The console version works even where windows like this one are blocked.
    Start-Process -FilePath $env:ComSpec -ArgumentList '/c ".\setup.bat --text"' -WorkingDirectory $AppRoot
}

try {
    . (Join-Path $InstallerFolder "keys.ps1")
    . (Join-Path $InstallerFolder "checks.ps1")
    Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase

    $script:Lock = New-Object Threading.Mutex $false, "Local\JarvisSetupWindow"
    $first = $false
    try { $first = $NoShow -or $script:Lock.WaitOne(0) } catch [Threading.AbandonedMutexException] { $first = $true }
    if (-not $first) {
        try { [void](New-Object -ComObject WScript.Shell).AppActivate("JARVIS Setup") } catch { }
        exit 0
    }

    $reader = [Xml.XmlReader]::Create((Join-Path $InstallerFolder "window.xaml"))
    $Window = [Windows.Markup.XamlReader]::Load($reader)
    $reader.Close()
    $ui = @{}
    ([xml][IO.File]::ReadAllText((Join-Path $InstallerFolder "window.xaml"))).SelectNodes("//*") | ForEach-Object {
        foreach ($attribute in $_.Attributes) {
            if ($attribute.Name -ne "x:Name") { continue }
            $control = $Window.FindName($attribute.Value)   # Parts of templates are not found.
            if ($control) { $ui[$attribute.Value] = $control }
        }
    }
}
catch {
    if ($NoShow) { throw }
    Open-TextSetup
    exit 1
}

# Cosmetic only: a dark title bar, and an own taskbar button.
try {
    $icon = Join-Path $InstallerFolder "jarvis.ico"
    if (Test-Path -LiteralPath $icon) { $Window.Icon = [Windows.Media.Imaging.BitmapFrame]::Create([Uri]$icon) }
    if (-not $NoShow) {
        $native = Add-Type -Name Shell -Namespace JarvisSetup -PassThru -MemberDefinition @'
[DllImport("dwmapi.dll")] public static extern int DwmSetWindowAttribute(IntPtr window, int attribute, ref int value, int size);
[DllImport("shell32.dll", CharSet = CharSet.Unicode)] public static extern int SetCurrentProcessExplicitAppUserModelID(string id);
'@
        [void]$native::SetCurrentProcessExplicitAppUserModelID("JARVIS.Setup")
        $Window.Add_SourceInitialized({
            $dark = 1
            [void][JarvisSetup.Shell]::DwmSetWindowAttribute((New-Object Windows.Interop.WindowInteropHelper $Window).Handle, 20, [ref]$dark, 4)
        })
    }
}
catch { }

$state = @{
    Page = ""; Next = $null; Other = $null; Third = $null; Back = $null
    Services = @(Get-KeyServices); Index = 0; Wizard = $false; Checking = $false
    Installing = $false; Process = $null; Log = ""; EventFile = ""; EventOffset = 0; LogOffset = 0; LogText = ""
    Stage = ""; StageStarted = (Get-Date); Problems = @(); Message = ""; Download = ""; Stages = @(); Finished = $false
    ErrorLog = ""; Failed = $false; DownloadName = ""; Running = $false; Typed = $null; Result = $null; Checks = @(); LastError = ""
    Work = New-Object Collections.ArrayList
}
$Green, $Red, $Amber, $Quiet, $Ink = "#4CC79E", "#F08F84", "#E8B860", "#A9A9A9", "#EDEDED"
$MarkOk, $MarkBad, $MarkWarn, $MarkNow, $MarkWait = [string][char]0x2713, [string][char]0x2715, "!", [string][char]0x25CF, [string][char]0x25CB

# ------------------------------------------------------------
# Small helpers
# ------------------------------------------------------------

function Show-Control([string]$Name, [bool]$Shown) { $ui[$Name].Visibility = if ($Shown) { "Visible" } else { "Collapsed" } }

function Show-Page([string]$Name) {
    foreach ($page in $ui.Pages.Children) { $page.Visibility = if ($page.Name -eq "Page$Name") { "Visible" } else { "Collapsed" } }
    $state.Page = $Name
    $ui.Scroller.ScrollToTop()
    if (-not $NoShow -and [Windows.SystemParameters]::ClientAreaAnimation) {
        $fade = New-Object Windows.Media.Animation.DoubleAnimation 0, 1, ([Windows.Duration][TimeSpan]::FromMilliseconds(160))
        $ui["Page$Name"].BeginAnimation([Windows.UIElement]::OpacityProperty, $fade)
    }
}

function Set-Buttons {
    # Each button is @("Text", {action}) or nothing.
    param($Next, $Other, $Third, $Back)
    foreach ($pair in @(@("Next", $Next), @("Other", $Other), @("Third", $Third), @("Back", $Back))) {
        $button = $ui["$($pair[0])Button"]
        $state[$pair[0]] = $null
        if ($pair[1]) {
            $button.Content = $pair[1][0]
            $state[$pair[0]] = $pair[1][1]
            $button.Visibility = "Visible"
            $button.IsEnabled = $true
        }
        else { $button.Visibility = "Collapsed" }
    }
}

function Start-Work {
    # Run a script without freezing the window. OnItem gets each result, OnDone runs at the end.
    param([string]$Script, [hashtable]$Values, [scriptblock]$OnItem, [scriptblock]$OnDone)
    $shell = [PowerShell]::Create()
    $load = ". '{0}'; . '{1}'`n" -f ((Join-Path $InstallerFolder "keys.ps1") -replace "'", "''"), ((Join-Path $InstallerFolder "checks.ps1") -replace "'", "''")
    [void]$shell.AddScript("param(`$Values)`n" + $load + $Script).AddArgument($Values)
    $nothing = New-Object 'Management.Automation.PSDataCollection[psobject]'
    $nothing.Complete()
    $results = New-Object 'Management.Automation.PSDataCollection[psobject]'
    $handle = $shell.BeginInvoke($nothing, $results)
    [void]$state.Work.Add(@{ Shell = $shell; Results = $results; Handle = $handle; OnItem = $OnItem; OnDone = $OnDone })
}

function Update-Work {
    foreach ($work in @($state.Work)) {
        $ended = $work.Handle.IsCompleted
        foreach ($item in @($work.Results.ReadAll())) { if ($work.OnItem) { & $work.OnItem $item } }
        if (-not $ended) { continue }
        $state.Work.Remove($work)
        $work.Shell.Dispose()
        if ($work.OnDone) { & $work.OnDone }
    }
}

function Show-Note([string]$Title, [string]$Text, $Next, $Other) {
    $ui.NoteTitle.Text = $Title
    $ui.NoteText.Text = $Text
    Set-Buttons -Next $Next -Other $Other
    Show-Page "Note"
}

function Open-Link([string]$Address) {
    try { Start-Process $Address } catch { [void][Windows.MessageBox]::Show("Open this address in your browser:`n$Address", "JARVIS Setup") }
}

function Test-Extra([string]$Name) {
    switch ($Name) {
        "Offline" {
            # The program alone can't answer. Its model must be there too, as setup.ps1 also checks.
            if (-not ((Get-Command ollama.exe -ErrorAction SilentlyContinue) -or (Test-Path -LiteralPath (Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe")))) { return $false }
            try { $model = [string]([IO.File]::ReadAllText((Join-Path $AppRoot "data\config.json")) | ConvertFrom-Json).ollama.model } catch { return $false }
            $folder = if ($env:OLLAMA_MODELS) { $env:OLLAMA_MODELS } else { Join-Path $env:USERPROFILE ".ollama\models" }
            $parts = @($model -split ":", 2) + "latest"
            return Test-Path -LiteralPath (Join-Path $folder "manifests\registry.ollama.ai\library\$($parts[0])\$($parts[1])")
        }
        "Nmap" { return [bool]((Get-Command nmap.exe -ErrorAction SilentlyContinue) -or (Test-Path "${env:ProgramFiles(x86)}\Nmap\nmap.exe") -or (Test-Path "$env:ProgramFiles\Nmap\nmap.exe")) }
        "Blood" { return [bool](Get-ChildItem -Path (Join-Path ([Management.Automation.WildcardPattern]::Escape($AppRoot)) ".runtime\blood-browser\*\blood-browser.exe") -ErrorAction SilentlyContinue) }
        "Hermes" { return Test-Path -Path (Join-Path ([Management.Automation.WildcardPattern]::Escape($AppRoot)) ".hermes\bin\hermes.*") }
    }
}

function Test-Installed {
    return (Test-Path -LiteralPath (Join-Path $AppRoot ".venv\Scripts\python.exe")) -and
        (Test-Path -LiteralPath (Join-Path $AppRoot "models\tts\en_US-lessac-high.onnx")) -and
        -not (Test-Path -LiteralPath $UnfinishedMark)
}

# ------------------------------------------------------------
# Welcome and home
# ------------------------------------------------------------

function Show-Welcome([switch]$ExtrasOnly) {
    $ui.WelcomeTitle.Text = if ($ExtrasOnly) { "Add extras" } else { "Set up JARVIS" }
    $ui.WelcomeText.Text = if ($ExtrasOnly) { "Tick what you want. Extras you already have are kept." } else { "First a few optional keys, then the installation runs by itself. It can take 20 minutes or more, depending on your internet." }
    Show-Control "QuickChoice" (-not $ExtrasOnly)
    Show-Control "CustomChoice" (-not $ExtrasOnly)
    $ui.Extras.Margin = if ($ExtrasOnly) { "0" } else { "20,20,0,0" }
    if ($ExtrasOnly) { $ui.CustomChoice.IsChecked = $true }
    foreach ($name in "Offline", "Nmap", "Blood", "Hermes") {
        if (Test-Extra $name) {
            $ui["Extra$name"].IsChecked = $true
            $ui["Extra$name"].IsEnabled = $false
            if ($ui["Extra${name}Title"].Text -notmatch "installed") { $ui["Extra${name}Title"].Text += " - already installed" }
        }
    }
    $problem = Get-FolderProblem $AppRoot
    Show-Control "WelcomeProblem" ([bool]$problem)
    $ui.WelcomeProblemText.Text = $problem
    if ($ExtrasOnly) { Set-Buttons -Next @("Install", { Confirm-Install }) -Back @("Back", { Show-Home }) }
    else { Set-Buttons -Next @("Continue", { Start-Wizard }) }
    $ui.NextButton.IsEnabled = -not $problem
    Show-Page "Welcome"
}

function Show-Home {
    Set-Buttons -Next @("Close", { $Window.Close() })
    Show-Page "Home"
}

function Start-Jarvis {
    try { Start-Process -FilePath (Join-Path $AppRoot "start_jarvis.bat") -WorkingDirectory $AppRoot; $Window.Close() }
    catch { Show-Note "JARVIS didn't start" $_.Exception.Message @("Back", { Show-Home }) }
}

# ------------------------------------------------------------
# Keys
# ------------------------------------------------------------

function Start-Wizard {
    try { Initialize-EnvFile $EnvPath $EnvExample }
    catch {
        $ui.WelcomeProblemText.Text = "JARVIS can't write in this folder. Move it to another folder, such as C:\Apps. ($($_.Exception.Message))"
        Show-Control "WelcomeProblem" $true
        return
    }
    $state.Wizard = $true
    $state.Index = 0
    Show-Key
}

function Show-KeyList {
    $values = Read-EnvValues $EnvPath
    $ui.KeyList.ItemsSource = @(foreach ($service in $state.Services) {
        $saved = Get-SavedKeyState $service.Id $values
        $text = if ($saved) { "Saved: $saved" } else { "Not set" }
        [pscustomobject]@{ Id = $service.Id; Title = $service.Title; State = $text; Spoken = "$($service.Title), $text, change" }
    })
    Set-Buttons -Next @("Done", { Show-Home })
    Show-Page "KeyList"
}

function Get-FieldText([int]$Slot) {
    if ($ui["Plain$Slot"].Visibility -eq "Visible") { return $ui["Plain$Slot"].Text.Trim() }
    return $ui["Hidden$Slot"].Password.Trim()
}

function Set-FieldText([int]$Slot, [string]$Text, [bool]$Secret) {
    $ui["Hidden$Slot"].Password = if ($Secret) { $Text } else { "" }
    $ui["Plain$Slot"].Text = if ($Secret) { "" } else { $Text }
    Show-Control "Hidden$Slot" $Secret
    Show-Control "Plain$Slot" (-not $Secret)
    Show-Control "Show$Slot" $Secret
    $ui["Show$Slot"].Content = "Show"
}

function Set-KeyMessage([string]$Text, [string]$Color = $Quiet) {
    $ui.KeyMessage.Text = $Text
    $ui.KeyMessage.Foreground = $Color
}

function Show-Key {
    $service = $state.Services[$state.Index]
    $values = Read-EnvValues $EnvPath
    $ui.KeyCount.Text = if ($state.Wizard) { "API keys - $($state.Index + 1) of $($state.Services.Count)" } else { "API keys" }
    $ui.KeyTitle.Text = $service.Title
    $ui.KeyTag.Text = $service.Tag
    $ui.KeyPurpose.Text = $service.Purpose
    $ui.KeyHelp.Text = $service.Help
    $ui.KeyLink.Content = if ($service.Id -eq "chrome") { "Get the extension (opens your browser)" } else { "Get a key (opens your browser)" }
    Update-SavedKeys
    $slot = 0
    foreach ($field in $service.Fields) {
        $slot++
        $ui["Label$slot"].Text = $field.Label
        # Values that are not secret are shown, so one of a pair can be corrected.
        $text = if ($field.Secret) { "" } elseif ($values[$field.Name]) { $values[$field.Name] } else { $field.Default }
        Set-FieldText $slot $text $field.Secret
        foreach ($box in "Hidden$slot", "Plain$slot") { [Windows.Automation.AutomationProperties]::SetName($ui[$box], "$($service.Title) $($field.Label)") }
    }
    Show-Control "Field2" ($service.Fields.Count -gt 1)
    Show-Control "SaveAnyway" $false
    Set-KeyMessage ""
    Update-KeyButtons
    Show-Page "Key"
    if (-not $NoShow) { [void]$ui[$(if ($service.Fields[0].Secret) { "Hidden1" } else { "Plain1" })].Focus() }
}

function Update-SavedKeys {
    $service = $state.Services[$state.Index]
    $values = Read-EnvValues $EnvPath
    $names = @(if ($service.Id -eq "groq") { Get-GroqNames $values } elseif (Get-SavedKeyState $service.Id $values) { $service.Id })
    $ui.SavedKeys.ItemsSource = @(foreach ($name in $names) {
        $text = if ($service.Id -eq "groq") { Hide-Key $values[$name] } else { Get-SavedKeyState $service.Id $values }
        [pscustomobject]@{ Name = $name; Text = $text; Spoken = "Remove $($service.Title) key $text" }
    })
    if ($service.Id -eq "groq") { $ui.Label1.Text = if ($names.Count) { "Add another key (optional)" } else { "API key" } }
}

function Test-KeyTyped {
    # Whether there is something new to check.
    $service = $state.Services[$state.Index]
    $values = Read-EnvValues $EnvPath
    $slot = 0
    foreach ($field in $service.Fields) {
        $slot++
        $text = Get-FieldText $slot
        if ($field.Secret -and $text) { return $true }
        if (-not $field.Secret -and $text -ne $(if ($values[$field.Name]) { $values[$field.Name] } else { $field.Default })) { return $true }
    }
    return $false
}

function Update-KeyButtons {
    if ($state.Checking) { return }
    $saved = @($ui.SavedKeys.ItemsSource).Count -gt 0
    $typed = Test-KeyTyped
    $next = if ($typed) { @("Check and save", { Save-Key }) } elseif ($saved -or -not $state.Wizard) { @($(if ($state.Wizard) { "Next" } else { "Done" }), { Step-Key 1 }) } else { @("Check and save", { Save-Key }) }
    $other = if ($state.Wizard -and ($typed -or -not $saved)) { @("Skip", { Step-Key 1 }) } elseif ($typed) { @("Cancel", { Step-Key 1 }) } else { $null }
    $third = if ($state.Wizard -and $state.Index -lt $state.Services.Count - 1) { @("Skip all", { Complete-Keys }) } else { $null }
    Set-Buttons -Next $next -Other $other -Third $third -Back @("Back", { Step-Key -1 })
    if ($state.Wizard -and -not $typed -and -not $saved) { $ui.NextButton.IsEnabled = $false }
}

function Step-Key([int]$By) {
    if (-not $state.Wizard) { Show-KeyList; return }
    $state.Index += $By
    if ($state.Index -lt 0) { Show-Welcome }
    elseif ($state.Index -ge $state.Services.Count) { $state.Index = $state.Services.Count - 1; Complete-Keys }
    else { Show-Key }
}

function Complete-Keys {
    if ((Test-CanAnswer (Read-EnvValues $EnvPath) $AppRoot) -or (Test-Extra "Offline") -or ($ui.CustomChoice.IsChecked -and $ui.ExtraOffline.IsChecked)) { Confirm-Install; return }
    Show-Note "April can't answer yet" "Without a Groq key or offline AI, April has nothing to think with. You can still install now and add a key later with JARVIS Setup on your desktop." `
        @("Add a Groq key", { $state.Index = 0; Show-Key }) @("Install anyway", { Confirm-Install })
}

function Save-Key([switch]$Unchecked) {
    if ($state.Checking) { return }
    $service = $state.Services[$state.Index]
    $saved = Read-EnvValues $EnvPath
    $typed = [ordered]@{}
    $slot = 0
    Show-Control "SaveAnyway" $false
    foreach ($field in $service.Fields) {
        $slot++
        $text = Get-FieldText $slot
        # An empty secret keeps the saved one, so the other value can be changed alone.
        if (-not $text -and $field.Secret -and $service.Id -ne "groq") { $text = [string]$saved[$field.Name] }
        if (-not $text) { Set-KeyMessage "Fill in the $($field.Label.ToLower()), or choose $(if ($state.Wizard) { 'Skip' } else { 'Cancel' })." $Red; return }
        $problem = Get-KeyProblem $field.Name $text
        if ($problem) { Set-KeyMessage "$($field.Label): $problem" $Red; return }
        $typed[$field.Name] = $text
    }
    if ($service.Id -eq "groq" -and @(Get-GroqNames $saved | Where-Object { $saved[$_] -eq $typed.GROQ_API_KEY }).Count) { Set-KeyMessage "That key is already saved." $Red; return }
    if ($Unchecked) { Complete-KeySave $typed "Saved without a successful check." $Amber; return }

    $state.Checking = $true
    $state.Typed = $typed
    $state.Result = $null
    foreach ($name in "NextButton", "OtherButton", "ThirdButton", "BackButton", "Field1", "Field2", "SavedKeys") { $ui[$name].IsEnabled = $false }
    Set-KeyMessage "Checking with $($service.Title)..."
    Start-Work -Script 'Test-ServiceKey $Values.Id $Values.Typed' -Values @{ Id = $service.Id; Typed = $typed } -OnItem { param($item) $state.Result = $item } -OnDone {
        $state.Checking = $false
        foreach ($name in "Field1", "Field2", "SavedKeys") { $ui[$name].IsEnabled = $true }
        $result = $state.Result
        if (-not $result) { $result = New-KeyResult "unchecked" "It could not be tested." }
        if ($result.State -eq "rejected") {
            Set-KeyMessage $result.Message $Red
            Show-Control "SaveAnyway" $true
            Update-KeyButtons
        }
        elseif ($result.State -eq "works") { Complete-KeySave $state.Typed "$($result.Message) Saved." $Green }
        elseif ($state.Services[$state.Index].Id -eq "chrome") { Complete-KeySave $state.Typed $result.Message $Green }
        else { Complete-KeySave $state.Typed "$($result.Message) It is saved anyway." $Amber }
    }
}

function Complete-KeySave($Typed, [string]$Message, [string]$Color) {
    $service = $state.Services[$state.Index]
    $values = [ordered]@{}
    foreach ($name in $Typed.Keys) { $values[$name] = $Typed[$name] }
    if ($service.Id -eq "groq") { $values = [ordered]@{ (Get-FreeGroqName (Read-EnvValues $EnvPath)) = $Typed.GROQ_API_KEY } }
    if ($service.Id -eq "spotify" -and -not (Read-EnvValues $EnvPath)["SPOTIFY_REDIRECT_URI"]) { $values["SPOTIFY_REDIRECT_URI"] = "http://127.0.0.1:8888/callback" }
    try { Set-EnvValues -Path $EnvPath -Example $EnvExample -Values $values }
    catch { Set-KeyMessage "The key could not be saved. Close .env if it is open elsewhere, then try again. ($($_.Exception.Message))" $Red; Update-KeyButtons; return }
    $slot = 0
    foreach ($field in $service.Fields) { $slot++; if ($field.Secret) { Set-FieldText $slot "" $true } }
    $state.Typed = $null
    Update-SavedKeys
    Set-KeyMessage $Message $Color
    Update-KeyButtons
}

function Remove-Key([string]$Name) {
    $service = $state.Services[$state.Index]
    $values = [ordered]@{}
    if ($service.Id -eq "groq") { $values[$Name] = "" } else { foreach ($field in $service.Fields) { $values[$field.Name] = $field.Default } }
    try { Set-EnvValues -Path $EnvPath -Example $EnvExample -Values $values } catch { Set-KeyMessage "The key could not be removed. ($($_.Exception.Message))" $Red; return }
    Show-Key
    Set-KeyMessage "Removed."
}

# ------------------------------------------------------------
# Installing
# ------------------------------------------------------------

function Confirm-Install {
    # Files that are in use can't be replaced.
    $state.Running = $false
    Set-Buttons
    Start-Work -Script 'Test-JarvisRunning' -Values @{} -OnItem { param($item) $state.Running = [bool]$item } -OnDone {
        if ($state.Running) { Show-Note "Close JARVIS first" "JARVIS is running, so its files can't be changed. Close the JARVIS BACKEND and JARVIS GUI windows, then continue." @("Continue", { Confirm-Install }) $(if (Test-Installed) { @("Cancel", { Show-Home }) }) }
        else { Start-Install }
    }
}

function Get-InstallArguments {
    $custom = $ui.CustomChoice.IsChecked
    $arguments = @("-Unattended")
    if ($custom -and $ui.ExtraOffline.IsChecked) { $arguments += "-WithOfflineAI" }
    if ($custom -and $ui.ExtraNmap.IsChecked) { $arguments += "-WithNmap" }
    if ($custom -and $ui.ExtraBlood.IsChecked) { $arguments += "-WithBloodBrowser" }
    if ($custom -and $ui.ExtraHermes.IsChecked) { $arguments += "-WithHermes" }
    return $arguments
}

function Start-Install {
    $chosen = @(Get-InstallArguments)
    New-Item -ItemType Directory -Force -Path $LogFolder | Out-Null
    Get-ChildItem -LiteralPath $LogFolder -Filter "setup-*.log" | Sort-Object LastWriteTime -Descending | Select-Object -Skip 9 | ForEach-Object {
        Remove-Item -LiteralPath $_.FullName, ($_.FullName -replace '\.log$', '.errors.txt'), ($_.FullName -replace '\.log$', '.events') -ErrorAction SilentlyContinue
    }
    $state.Log = Join-Path $LogFolder "setup-$(Get-Date -Format 'yyyyMMdd-HHmmss').log"
    $state.ErrorLog = $state.Log -replace '\.log$', '.errors.txt'
    $state.EventFile = $state.Log -replace '\.log$', '.events'
    [IO.File]::WriteAllText($UnfinishedMark, "")
    $state.EventOffset = 0; $state.LogOffset = 0; $state.LogText = ""; $state.Message = ""; $state.Download = ""; $state.Finished = $false
    $state.Problems = @(); $state.Stage = "pc"; $state.StageStarted = Get-Date; $state.Failed = $false
    $state.Stages = @($SetupStages | Where-Object {
        ($_.Id -ne "offline" -or $chosen -contains "-WithOfflineAI") -and ($_.Id -ne "hermes" -or $chosen -contains "-WithHermes" -or (Test-Extra "Hermes"))
    })

    $ui.InstallTitle.Text = if (Test-Path -LiteralPath (Join-Path $AppRoot ".venv\Scripts\python.exe")) { "Updating JARVIS" } else { "Installing JARVIS" }
    Show-Control "InstallText" $true
    Show-Control "FailBox" $false
    $ui.Progress.Foreground = $Green
    $ui.Progress.Value = 0
    $ui.Details.Text = ""
    Set-Buttons -Other @("Cancel", { $Window.Close() })
    Update-Stages
    Show-Page "Install"

    $powershell = Join-Path $env:SystemRoot "System32\WindowsPowerShell\v1.0\powershell.exe"
    $line = '-NoProfile -ExecutionPolicy Bypass -File "{0}" {1} -EventFile "{2}"' -f (Join-Path $AppRoot "setup.ps1"), ($chosen -join " "), $state.EventFile
    try {
        $state.Process = Start-Process -FilePath $powershell -ArgumentList $line -WorkingDirectory $AppRoot -NoNewWindow -PassThru `
            -RedirectStandardOutput $state.Log -RedirectStandardError $state.ErrorLog
        $null = $state.Process.Handle   # Keeps the exit code readable.
        $state.Installing = $true
    }
    catch { $state.Message = $_.Exception.Message; Show-Failure }
}

function Read-NewText([string]$Path, [string]$Offset, [Text.Encoding]$Encoding) {
    # What was added to a file that another program is still writing.
    if (-not (Test-Path -LiteralPath $Path)) { return "" }
    try { $stream = New-Object IO.FileStream $Path, "Open", "Read", "ReadWrite, Delete" } catch { return "" }
    try {
        $length = [math]::Min($stream.Length - $state[$Offset], 1MB)
        if ($length -le 0) { return "" }
        $stream.Position = $state[$Offset]
        $bytes = New-Object byte[] $length
        $count = $stream.Read($bytes, 0, $length)
        # Keep an unfinished line for next time.
        $end = [Array]::LastIndexOf($bytes, [byte]10, $count - 1)
        if ($end -lt 0) { return "" }
        $state[$Offset] += $end + 1
        return $Encoding.GetString($bytes, 0, $end + 1)
    }
    finally { $stream.Close() }
}

function Update-Stages {
    $passed = $true
    $ui.StageList.ItemsSource = @(foreach ($stage in $state.Stages) {
        if ($stage.Id -eq $state.Stage) {
            $passed = $false
            if ($state.Failed) { [pscustomobject]@{ Title = $stage.Title; Mark = $MarkBad; Color = $Red; Ink = $Ink } }
            else { [pscustomobject]@{ Title = $stage.Title; Mark = $MarkNow; Color = $Green; Ink = $Ink } }
        }
        elseif ($passed) { [pscustomobject]@{ Title = $stage.Title; Mark = $MarkOk; Color = $Green; Ink = $Quiet } }
        else { [pscustomobject]@{ Title = $stage.Title; Mark = $MarkWait; Color = "#6A6A6A"; Ink = "#8C8C8C" } }
    })
}

function Update-Progress {
    # Finished parts count fully. The current one fills more and more slowly.
    $total = 0.0; $done = 0.0; $passed = $true
    foreach ($stage in $state.Stages) {
        $total += $stage.Weight
        if ($stage.Id -eq $state.Stage) {
            $passed = $false
            $done += $stage.Weight * 0.95 * (1 - [math]::Exp(-((Get-Date) - $state.StageStarted).TotalSeconds / (8 * $stage.Weight + 5)))
        }
        elseif ($passed) { $done += $stage.Weight }
    }
    $ui.Progress.Value = [math]::Max($ui.Progress.Value, 100 * $done / $total)
    $ui.Taskbar.ProgressState = if ($state.Failed) { "Error" } else { "Normal" }
    $ui.Taskbar.ProgressValue = $ui.Progress.Value / 100
}

function Read-SetupEvents {
    foreach ($line in ((Read-NewText $state.EventFile "EventOffset" ([Text.Encoding]::UTF8)) -split "`n")) {
        if (-not $line.Trim()) { continue }
        try { $item = $line | ConvertFrom-Json } catch { continue }
        switch ($item.kind) {
            "step" {
                $stage = Get-SetupStageId $item.text
                if ($stage -and $stage -ne $state.Stage -and @($state.Stages | Where-Object { $_.Id -eq $stage }).Count) {
                    $state.Stage = $stage
                    $state.StageStarted = Get-Date
                    Update-Stages
                }
                $state.Download = ""
            }
            "download" { $state.Download = $item.path; $state.DownloadName = $item.text }
            "downloaded" { $state.Download = "" }
            "problem" { $state.Problems += $item.text }
            "error" { $state.Message = $item.text }
            "done" { $state.Finished = $true }
        }
    }
}

function Update-Install {
    $ended = $state.Process.HasExited
    Read-SetupEvents
    $encoding = [Text.Encoding]::GetEncoding([Globalization.CultureInfo]::CurrentCulture.TextInfo.OEMCodePage)
    $new = (Read-NewText $state.Log "LogOffset" $encoding) -replace "\x1b\[[0-9;?]*[A-Za-z]", "" -replace "[^\r\n]*\r(?!\n)", ""
    if ($new) {
        $state.LogText += $new
        if ($state.LogText.Length -gt 30000) { $state.LogText = $state.LogText.Substring($state.LogText.Length - 20000) }
        $last = @($new -split "\r?\n" | Where-Object { $_ -match '\w' -and $_ -notmatch '^=+$' }) | Select-Object -Last 1
        if ($last) { $ui.Activity.Text = ($last -replace '^\s*\[\w+\]\s*', '').Trim() }
        if ($ui.Details.Visibility -eq "Visible") { $ui.Details.Text = $state.LogText; $ui.Details.ScrollToEnd() }
    }
    if ($state.Download -and (Test-Path -LiteralPath $state.Download)) {
        $size = (Get-Item -LiteralPath $state.Download).Length / 1MB
        $ui.Activity.Text = "Downloading $($state.DownloadName): {0:N0} MB so far" -f $size
    }
    Update-Progress
    if (-not $ended) { return }

    $state.Installing = $false
    if ($state.Finished) { Remove-Item -LiteralPath $UnfinishedMark -ErrorAction SilentlyContinue; Show-Done }
    else {
        if (-not $state.Message) { $state.Message = "Setup ended early (code $($state.Process.ExitCode))." }
        Show-Failure
    }
}

function Get-LogTail([int]$Lines) {
    $errors = ""
    if ($state.ErrorLog -and (Test-Path -LiteralPath $state.ErrorLog)) { $errors = (@(Get-Content -LiteralPath $state.ErrorLog -Tail 30) -join "`r`n") }
    return ((@($state.LogText -split "\r?\n") | Select-Object -Last $Lines) -join "`r`n") + "`r`n" + $errors
}

function Show-Failure {
    $state.Failed = $true
    $problem = Get-FriendlyProblem $state.Message (Get-LogTail 40)
    $ui.InstallTitle.Text = $problem.Title
    $ui.FailFix.Text = $problem.Fix
    $ui.FailDetail.Text = "Message from setup: $(Hide-Private $state.Message (Read-EnvValues $EnvPath))"
    $ui.CopyReport.Content = "Copy report"
    $ui.Activity.Text = ""
    $ui.Progress.Foreground = $Red
    Show-Control "InstallText" $false
    Show-Control "FailBox" $true
    Update-Stages
    Update-Progress
    Set-Buttons -Next @("Try again", { Confirm-Install }) -Other @("Close", { $Window.Close() })
    $ui.Scroller.ScrollToTop()
}

function Get-Report {
    $values = Read-EnvValues $EnvPath
    $windows = Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion"
    $lines = @(
        "JARVIS Setup report, $(Get-Date -Format 'yyyy-MM-dd HH:mm')"
        "Windows build $($windows.CurrentBuild).$($windows.UBR), PowerShell $($PSVersionTable.PSVersion)"
        "Free space: $(Get-FreeGB $AppRoot) GB here, $(Get-FreeGB ($env:SystemDrive + '\')) GB on $env:SystemDrive"
        "Folder: $AppRoot"
        "Part: $($state.Stage)"
        "Message: $($state.Message)"
    ) + @($state.Problems | ForEach-Object { "Problem: $_" }) + @("", "End of the log:", (Get-LogTail 80))
    return Hide-Private ($lines -join "`r`n") $values
}

function Copy-Report($Button) {
    try { [Windows.Clipboard]::SetText((Get-Report)); $Button.Content = "Copied, without keys or your name" }
    catch { $Button.Content = "Could not copy. Use Open log instead." }
}

function Show-Done {
    $ui.Progress.Value = 100
    $ui.Taskbar.ProgressState = "None"
    $values = Read-EnvValues $EnvPath
    $skipped = @($state.Services | Where-Object { -not (Get-SavedKeyState $_.Id $values) } | ForEach-Object { $_.Title })
    $lines = @($state.Problems | ForEach-Object { Hide-Private $_ $values } | Select-Object -Unique)
    $ui.DoneTitle.Text = if ($lines.Count) { "JARVIS is ready, with something to look at" } else { "JARVIS is ready" }
    $ui.DoneText.Text = "Start it here, or with JARVIS on your desktop. JARVIS Setup, next to it, changes keys and finds problems."
    if (-not (Test-CanAnswer $values $AppRoot) -and -not (Test-Extra "Offline")) { $ui.DoneText.Text += " April can't answer until you add a Groq key." }
    $ui.DoneBoxTitle.Text = if ($lines.Count) { "These optional parts didn't work" } else { "Skipped keys" }
    $ui.DoneList.Text = if ($lines.Count) { ($lines -join "`n") + "`nChoose Repair in JARVIS Setup to try again." } else { ($skipped -join ", ") + ". You can add them at any time." }
    Show-Control "DoneBox" ($lines.Count -or $skipped.Count)
    Show-Control "DoneReport" ([bool]$lines.Count)
    $ui.DoneReport.Content = "Copy report"
    Set-Buttons -Next @("Start JARVIS", { Start-Jarvis }) -Other @("Close", { $Window.Close() })
    Show-Page "Done"
}

# ------------------------------------------------------------
# Checking for problems
# ------------------------------------------------------------

function Add-CheckResult($Item) {
    $look = @{ ok = @($MarkOk, $Green, "Fine"); warn = @($MarkWarn, $Amber, "Worth a look"); bad = @($MarkBad, $Red, "Problem") }[$Item.State]
    $state.Checks += [pscustomobject]@{
        Title = $Item.Title; Detail = $Item.Detail; State = $Item.State; Fix = $Item.Fix; Mark = $look[0]; Color = $look[1]; Spoken = $look[2]
        FixShown = if ($Item.Fix) { "Visible" } else { "Collapsed" }; FixSpoken = "Fix $($Item.Title)"
    }
    # Problems first, otherwise in the order they were checked.
    $ui.CheckList.ItemsSource = @(foreach ($kind in "bad", "warn", "ok") { $state.Checks | Where-Object { $_.State -eq $kind } })
}

function Start-Checks {
    $state.Checks = @()
    $ui.CheckList.ItemsSource = @()
    $ui.ChecksTitle.Text = "Checking..."
    $ui.ChecksText.Text = "This takes about half a minute. Your keys are tested with their own services."
    Set-Buttons
    Show-Page "Checks"
    Start-Work -Script 'Get-JarvisChecks $Values.Root' -Values @{ Root = $AppRoot } -OnItem { param($item) Add-CheckResult $item } -OnDone {
        $bad = @($state.Checks | Where-Object { $_.State -eq "bad" }).Count
        $warn = @($state.Checks | Where-Object { $_.State -eq "warn" }).Count
        $ui.ChecksTitle.Text = if ($bad) { "$bad problem$(if ($bad -gt 1) { 's' }) found" } elseif ($warn) { "Working, with $warn thing$(if ($warn -gt 1) { 's' }) to look at" } else { "Everything looks fine" }
        $ui.ChecksText.Text = if ($bad) { "Start with the first one. Fix opens the right place, or repairs JARVIS." } else { "$(@($state.Checks).Count) things checked." }
        Set-Buttons -Next @("Done", { Show-Home }) -Other @("Check again", { Start-Checks })
    }
}

# ------------------------------------------------------------
# Connecting the controls
# ------------------------------------------------------------

foreach ($name in "Next", "Other", "Third", "Back") {
    $ui["${name}Button"].Tag = $name
    $ui["${name}Button"].Add_Click({ $action = $state[[string]$this.Tag]; if ($action) { & $action } })
}
$ui.CustomChoice.Add_Checked({ Show-Control "Extras" $true })
$ui.QuickChoice.Add_Checked({ Show-Control "Extras" $false })
$ui.HomeStart.Add_Click({ Start-Jarvis })
$ui.HomeKeys.Add_Click({ $state.Wizard = $false; Initialize-EnvFile $EnvPath $EnvExample; Show-KeyList })
$ui.HomeChecks.Add_Click({ Start-Checks })
$ui.HomeRepair.Add_Click({ $ui.QuickChoice.IsChecked = $true; Confirm-Install })
$ui.HomeExtras.Add_Click({ Show-Welcome -ExtrasOnly })
$ui.KeyLink.Add_Click({ Open-Link $state.Services[$state.Index].Link })
$ui.SaveAnyway.Add_Click({ Save-Key -Unchecked })
$ui.CopyReport.Add_Click({ Copy-Report $ui.CopyReport })
$ui.DoneReport.Add_Click({ Copy-Report $ui.DoneReport })
$ui.OpenLog.Add_Click({ Start-Process notepad.exe -ArgumentList ('"{0}"' -f $state.Log) })
$ui.DetailsToggle.Add_Click({
    $shown = $ui.Details.Visibility -ne "Visible"
    Show-Control "Details" $shown
    $ui.DetailsToggle.Content = if ($shown) { "Hide details" } else { "Show details" }
    if ($shown) { $ui.Details.Text = $state.LogText; $ui.Details.ScrollToEnd() }
})
foreach ($slot in 1, 2) {
    $ui["Show$slot"].Tag = $slot
    $ui["Show$slot"].Add_Click({
        $slot = [int]$this.Tag
        $text = Get-FieldText $slot
        $showing = $ui["Plain$slot"].Visibility -eq "Visible"
        if ($showing) { $ui["Hidden$slot"].Password = $text } else { $ui["Plain$slot"].Text = $text }
        Show-Control "Hidden$slot" $showing
        Show-Control "Plain$slot" (-not $showing)
        $this.Content = if ($showing) { "Show" } else { "Hide" }
    })
    $ui["Hidden$slot"].Add_PasswordChanged({ if ($state.Page -eq "Key") { Update-KeyButtons } })
    $ui["Plain$slot"].Add_TextChanged({ if ($state.Page -eq "Key") { Update-KeyButtons } })
}
# Buttons inside lists carry what they are for in Tag.
$clicked = [Windows.Controls.Primitives.ButtonBase]::ClickEvent
$ui.KeyList.AddHandler($clicked, [Windows.RoutedEventHandler] {
    $id = [string]$args[1].OriginalSource.Tag
    for ($i = 0; $i -lt $state.Services.Count; $i++) { if ($state.Services[$i].Id -eq $id) { $state.Index = $i } }
    Show-Key
})
$ui.SavedKeys.AddHandler($clicked, [Windows.RoutedEventHandler] { Remove-Key ([string]$args[1].OriginalSource.Tag) })
$ui.CheckList.AddHandler($clicked, [Windows.RoutedEventHandler] {
    if ($args[1].OriginalSource.Tag -eq "keys") { $state.Wizard = $false; Show-KeyList } else { $ui.QuickChoice.IsChecked = $true; Confirm-Install }
})

$Window.Add_Closing({
    if (-not $state.Installing) { return }
    $answer = [Windows.MessageBox]::Show($Window, "Stop installing JARVIS? Finished parts are kept, and you can continue later.", "JARVIS Setup", "YesNo", "Question", "No")
    if ($answer -ne "Yes") { $args[1].Cancel = $true; return }
    if ($state.Installing -and -not $state.Process.HasExited) {
        & (Join-Path $env:SystemRoot "System32\taskkill.exe") /PID $state.Process.Id /T /F | Out-Null
    }
    $state.Installing = $false
})

$Timer = New-Object Windows.Threading.DispatcherTimer
$Timer.Interval = [TimeSpan]::FromMilliseconds(250)
$Timer.Add_Tick({
    try {
        Update-Work
        if ($state.Installing) { Update-Install }
    }
    catch {
        # One bad moment, such as a locked log file, must not close the window.
        $state.LastError = $_.Exception.Message
    }
})

if ($NoShow) { return }

try {
    if (Test-Installed) { if ($Update) { Confirm-Install } else { Show-Home } } else { Show-Welcome }
    if (-not $state.Page) { Show-Note "One moment" "Checking whether JARVIS is running..." }
    $Timer.Start()
    [void]$Window.ShowDialog()
}
catch {
    if (-not $Window.IsLoaded -and -not $state.Installing) { Open-TextSetup; exit 1 }
    throw
}
finally {
    $Timer.Stop()
    try { $script:Lock.ReleaseMutex() } catch { }
}
