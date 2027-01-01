# API keys: which services JARVIS can use, saving keys in .env, and checking them.
# Used by JarvisSetup.ps1. Keep this file in plain ASCII for Windows PowerShell 5.1.

# Tests point these at a server on this PC.
$KeyEndpoints = @{
    groq       = "https://api.groq.com/openai/v1"
    gemini     = "https://generativelanguage.googleapis.com/v1beta"
    cloudflare = "https://api.cloudflare.com/client/v4"
    spotify    = "https://accounts.spotify.com"
}

function Get-KeyServices {
    @(
        [pscustomobject]@{
            Id = "groq"; Title = "Groq"; Tag = "Recommended"
            Purpose = "April's everyday answers, and understanding what you say. Free to start."
            Help = "Sign in, choose Create API Key, and copy it here. More keys let April carry on when one runs out."
            Link = "https://console.groq.com/keys"
            Fields = @([pscustomobject]@{ Name = "GROQ_API_KEY"; Label = "API key"; Secret = $true; Default = "" })
        }
        [pscustomobject]@{
            Id = "gemini"; Title = "Google Gemini"; Tag = "Recommended"
            Purpose = "Seeing your screen, controlling the PC, and looking at files you attach. Free to start."
            Help = "Sign in with Google, choose Create API key, and copy it here."
            Link = "https://aistudio.google.com/apikey"
            Fields = @([pscustomobject]@{ Name = "GEMINI_API_KEY"; Label = "API key"; Secret = $true; Default = "" })
        }
        [pscustomobject]@{
            Id = "cloudflare"; Title = "Cloudflare"; Tag = "Optional"
            Purpose = "Photo-like pictures, and changing photos. About 95 pictures a day are free."
            Help = "Choose Use REST API, create a token, then copy the account ID and the token."
            Link = "https://dash.cloudflare.com/?to=/:account/ai/workers-ai"
            Fields = @(
                [pscustomobject]@{ Name = "CLOUDFLARE_ACCOUNT_ID"; Label = "Account ID"; Secret = $false; Default = "" }
                [pscustomobject]@{ Name = "CLOUDFLARE_API_TOKEN"; Label = "API token"; Secret = $true; Default = "" }
            )
        }
        [pscustomobject]@{
            Id = "spotify"; Title = "Spotify"; Tag = "Optional"
            Purpose = "Playing and controlling your music."
            Help = "Create an app with the redirect address http://127.0.0.1:8888/callback, then copy its client ID and secret."
            Link = "https://developer.spotify.com/dashboard"
            Fields = @(
                [pscustomobject]@{ Name = "SPOTIFY_CLIENT_ID"; Label = "Client ID"; Secret = $false; Default = "" }
                [pscustomobject]@{ Name = "SPOTIFY_CLIENT_SECRET"; Label = "Client secret"; Secret = $true; Default = "" }
            )
        }
        [pscustomobject]@{
            Id = "chrome"; Title = "Chrome control"; Tag = "Optional"
            Purpose = "Lets April click, type and scroll in your own Chrome."
            Help = "Install the Playwright Extension, open it, and copy its token. The profile folder is the last part of Profile Path on chrome://version."
            Link = "https://chromewebstore.google.com/detail/playwright-extension/mmlmfjhmonkocbjadbfplnigmagldckm"
            Fields = @(
                [pscustomobject]@{ Name = "JARVIS_BROWSER_TOKEN"; Label = "Extension token"; Secret = $true; Default = "" }
                [pscustomobject]@{ Name = "JARVIS_CHROME_PROFILE"; Label = "Profile folder"; Secret = $false; Default = "Default" }
            )
        }
    )
}

# ------------------------------------------------------------
# .env
# ------------------------------------------------------------

function Read-EnvText([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) { return "" }
    return [IO.File]::ReadAllText($Path, [Text.Encoding]::UTF8).TrimStart([char]0xFEFF)
}

function ConvertFrom-EnvValue([string]$Text) {
    $value = $Text.Trim()
    if ($value -match '^"([^"]*)"' -or $value -match "^'([^']*)'") { $value = $Matches[1] }
    else { $value = ($value -replace '(^|\s+)#.*$', '').Trim() }
    if ($value -match '^your_') { return "" }   # Sample text from older templates.
    return $value
}

function Read-EnvValues([string]$Path) {
    # Name -> value. As in Python's dotenv, the last line with a name wins.
    $values = [ordered]@{}
    foreach ($line in ((Read-EnvText $Path) -split "\r\n|\n|\r")) {
        if ($line -match '^\s*(?:export\s+)?([A-Za-z_]\w*)\s*=(.*)$') {
            $name = $Matches[1]
            $values[$name] = ConvertFrom-EnvValue $Matches[2]
        }
    }
    return $values
}

function Get-KeyProblem([string]$Name, [string]$Value) {
    # Why a value can't be a key, or "" when it could be one.
    if ($Name -eq "JARVIS_CHROME_PROFILE") {
        if ($Value -notmatch '^[\w .()-]+$') { return "That is not a Chrome profile folder. It looks like Default or Profile 1." }
        return ""
    }
    if ($Value -match '\s') { return "There is a space in it. Copy only the key itself." }
    if ($Value -match '^your_') { return "That is sample text, not a key." }
    if ($Value -notmatch '^[A-Za-z0-9._~+/=:|-]+$') { return "It has characters that keys don't have. Copy it again." }
    if ($Name -eq "CLOUDFLARE_ACCOUNT_ID" -and $Value -notmatch '^[0-9a-fA-F]{32}$') {
        return "The account ID has 32 letters and numbers."
    }
    if ($Value.Length -lt 8) { return "It is too short. Copy the whole key." }
    return ""
}

function Set-EnvValues {
    # Change only the given names. Comments, order and other settings stay as they are.
    param([string]$Path, [string]$Example, [Collections.IDictionary]$Values)

    $source = if (Test-Path -LiteralPath $Path) { $Path } else { $Example }
    $text = Read-EnvText $source
    $newline = if ($text -match "\r\n" -or -not $text) { "`r`n" } else { "`n" }
    $lines = New-Object Collections.Generic.List[string]
    foreach ($line in ($text -split "\r\n|\n|\r")) { $lines.Add($line) }
    while ($lines.Count -and -not $lines[$lines.Count - 1].Trim()) { $lines.RemoveAt($lines.Count - 1) }

    foreach ($name in @($Values.Keys)) {
        $value = [string]$Values[$name]
        if ($value -match '[\r\n]') { throw "A setting can't contain a line break." }
        $new = "$name=$value"
        $found = @(for ($i = 0; $i -lt $lines.Count; $i++) {
            if ($lines[$i] -match "^\s*(?:export\s+)?$([regex]::Escape($name))\s*=") { $i }
        })
        if ($found.Count) {
            foreach ($i in $found) { $lines[$i] = $new }
            continue
        }
        # Put a further Groq key under the others.
        $at = -1
        if ($name -match '^(GROQ_API_KEY)') {
            for ($i = 0; $i -lt $lines.Count; $i++) { if ($lines[$i] -match '^\s*GROQ_API_KEY(_?\d+)?\s*=') { $at = $i } }
        }
        if ($at -ge 0) { $lines.Insert($at + 1, $new) } else { $lines.Add($new) }
    }

    $temporary = "$Path.new"
    [IO.File]::WriteAllText($temporary, (($lines -join $newline) + $newline), (New-Object Text.UTF8Encoding $false))
    try {
        if (Test-Path -LiteralPath $Path) { [IO.File]::Replace($temporary, $Path, [NullString]::Value) }
        else { [IO.File]::Move($temporary, $Path) }
    }
    finally {
        if (Test-Path -LiteralPath $temporary) { Remove-Item -LiteralPath $temporary -Force }
    }
}

function Initialize-EnvFile([string]$Path, [string]$Example) {
    if (-not (Test-Path -LiteralPath $Path)) { Set-EnvValues -Path $Path -Example $Example -Values @{} }
}

function Get-GroqNames($Values) {
    # Everyday key names with a value, in number order.
    $named = foreach ($name in $Values.Keys) {
        if ($name -match '^GROQ_API_KEY(?:_?(\d+))?$' -and $Values[$name]) {
            [pscustomobject]@{ Name = $name; Number = if ($Matches[1]) { [int]$Matches[1] } else { 1 } }
        }
    }
    return @($named | Sort-Object Number | ForEach-Object { $_.Name })
}

function Get-FreeGroqName($Values) {
    # A blank Groq line if there is one, otherwise the next number.
    $taken = @{}
    for ($number = 1; ; $number++) {
        $forms = if ($number -eq 1) { @("GROQ_API_KEY", "GROQ_API_KEY1", "GROQ_API_KEY_1") } else { @("GROQ_API_KEY$number", "GROQ_API_KEY_$number") }
        $present = @($forms | Where-Object { $Values.Contains($_) })
        if (-not $present.Count) { return $forms[0] }
        if (-not @($present | Where-Object { $Values[$_] }).Count) { return $present[0] }
    }
}

function Get-SavedKeyState([string]$Id, $Values) {
    # What is saved for a service: "" or a short text that never shows a whole key.
    if ($Id -eq "groq") {
        $names = @(Get-GroqNames $Values)
        if (-not $names.Count) { return "" }
        $shown = @($names | ForEach-Object { Hide-Key $Values[$_] }) -join ", "
        return $shown
    }
    $main = @{ gemini = "GEMINI_API_KEY"; cloudflare = "CLOUDFLARE_API_TOKEN"; spotify = "SPOTIFY_CLIENT_SECRET"; chrome = "JARVIS_BROWSER_TOKEN" }[$Id]
    if ($Values[$main]) { return Hide-Key $Values[$main] }
    return ""
}

function Test-CanAnswer($Values, [string]$Root) {
    # Whether a saved key lets April answer.
    foreach ($name in $Values.Keys) { if ($name -match '^GROQ_(API|SPECIAL)_KEY(_?\d+)?$' -and $Values[$name]) { return $true } }
    try {
        $stored = [IO.File]::ReadAllText((Join-Path $Root "data\groq_keys.json")) | ConvertFrom-Json
        return [bool](@($stored.keys) + @($stored.special_keys) | Where-Object { $_ })
    }
    catch { return $false }
}

# ------------------------------------------------------------
# Hiding keys
# ------------------------------------------------------------

function Hide-Key([string]$Value) {
    if ($Value.Length -le 12) { return "****" }
    return $Value.Substring(0, 4) + "..." + $Value.Substring($Value.Length - 4)
}

function Hide-Private([string]$Text, $Values) {
    # Text that is safe to share: no keys, and no Windows user name.
    foreach ($name in @($Values.Keys)) {
        $value = [string]$Values[$name]
        if ($name -match 'KEY|TOKEN|SECRET|CLIENT_ID|ACCOUNT_ID|PASSWORD|EMAIL' -and $value.Length -ge 6) {
            $Text = $Text.Replace($value, "<hidden>")
        }
    }
    $Text = $Text -replace 'gsk_\w+', '<hidden>' -replace 'AIza[\w-]{20,}', '<hidden>' -replace '(?i)(bearer|basic)\s+[\w.~+/=-]{8,}', '$1 <hidden>'
    $Text = $Text -replace '(https?://)[^/\s@]+@', '$1<hidden>@'
    $Text = $Text -replace '(?i)([a-z]:[\\/]+users[\\/]+)[^\\/\r\n"]+', '$1<user>'
    if ($env:USERNAME -and $env:USERNAME.Length -ge 3) {
        $Text = $Text -replace "(?i)(?<!\w)$([regex]::Escape($env:USERNAME))(?!\w)", '<user>'
    }
    return $Text
}

# ------------------------------------------------------------
# Checking keys with the service they belong to
# ------------------------------------------------------------

function Invoke-KeyRequest([string]$Url, [hashtable]$Headers, $Body) {
    # Status is 0 when the service could not be reached.
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    $request = @{ Uri = $Url; Headers = $Headers; UseBasicParsing = $true; TimeoutSec = 15; UserAgent = "JARVIS-Setup"; ErrorAction = "Stop" }
    if ($Body) { $request.Method = "Post"; $request.Body = $Body }
    try {
        $reply = Invoke-WebRequest @request
        return [pscustomobject]@{ Status = [int]$reply.StatusCode; Text = [string]$reply.Content }
    }
    catch {
        $status = 0
        $text = ""
        $property = $_.Exception.PSObject.Properties["Response"]
        if ($property -and $property.Value) {
            $status = [int]$property.Value.StatusCode
            if ($_.ErrorDetails) { $text = [string]$_.ErrorDetails.Message }
            if (-not $text) {
                try {
                    $stream = $property.Value.GetResponseStream()
                    if ($stream.CanSeek) { $stream.Position = 0 }
                    $text = (New-Object IO.StreamReader $stream).ReadToEnd()
                } catch { }
            }
        }
        return [pscustomobject]@{ Status = $status; Text = $text }
    }
}

function New-KeyResult([string]$State, [string]$Message) { [pscustomobject]@{ State = $State; Message = $Message } }

function Test-ServiceKey([string]$Id, [Collections.IDictionary]$Values) {
    # State: works, rejected (the service said no) or unchecked (no clear answer).
    $account = $null
    switch ($Id) {
        "groq" {
            $reply = Invoke-KeyRequest "$($KeyEndpoints.groq)/models" @{ Authorization = "Bearer $($Values.GROQ_API_KEY)" }
        }
        "gemini" {
            $reply = Invoke-KeyRequest "$($KeyEndpoints.gemini)/models?pageSize=1" @{ "x-goog-api-key" = $Values.GEMINI_API_KEY }
        }
        "cloudflare" {
            $account = $Values.CLOUDFLARE_ACCOUNT_ID
            $reply = Invoke-KeyRequest "$($KeyEndpoints.cloudflare)/accounts/$account/ai/models/search?per_page=1" @{ Authorization = "Bearer $($Values.CLOUDFLARE_API_TOKEN)" }
        }
        "spotify" {
            $pair = [Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes("$($Values.SPOTIFY_CLIENT_ID):$($Values.SPOTIFY_CLIENT_SECRET)"))
            $reply = Invoke-KeyRequest "$($KeyEndpoints.spotify)/api/token" @{ Authorization = "Basic $pair" } @{ grant_type = "client_credentials" }
        }
        default { return New-KeyResult "unchecked" "Saved. It is tested when April first uses Chrome." }
    }

    $status = $reply.Status
    if ($status -ge 200 -and $status -lt 300) { return New-KeyResult "works" "It works." }
    if ($status -eq 429) { return New-KeyResult "works" "It is accepted, but its free amount is used up for now." }
    if ($status -eq 0) { return New-KeyResult "unchecked" "The service could not be reached, so it was not tested." }
    if ($reply.Text -match 'location is not supported') { return New-KeyResult "unchecked" "Google doesn't offer Gemini where you are." }
    if ($status -eq 403 -and $Id -eq "groq" -and $reply.Text -notmatch 'api.?key|organization|permission') {
        return New-KeyResult "unchecked" "Groq blocked this network, so it was not tested. A VPN can cause this."
    }
    if ($status -in @(400, 401, 403, 404)) {
        $why = switch ($Id) {
            "cloudflare" { "Cloudflare did not accept this. Check both values, and that the token has the Workers AI permissions." }
            "spotify" { "Spotify did not accept this. Check both values." }
            "gemini" { "Google did not accept this key. Copy it again, or make a new one." }
            default { "Groq did not accept this key. Copy it again, or make a new one." }
        }
        return New-KeyResult "rejected" $why
    }
    return New-KeyResult "unchecked" "The service has a problem right now (code $status), so it was not tested."
}
