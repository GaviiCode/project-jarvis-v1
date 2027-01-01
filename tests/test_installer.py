"""The parts of JARVIS Setup that save keys, check them and explain problems."""

import json
import re
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
INSTALLER = ROOT / "installer"
POWERSHELL = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"


def run(script: str, folder: Path):
    """Run PowerShell with the installer's functions loaded. The script's output comes back from JSON."""

    path = folder / "run.ps1"
    path.write_text(
        "$ErrorActionPreference='Stop'; Set-StrictMode -Version Latest\n"
        "[Console]::OutputEncoding=[Text.Encoding]::UTF8\n"
        f". '{INSTALLER / 'keys.ps1'}'\n. '{INSTALLER / 'checks.ps1'}'\n"
        f"$folder='{folder}'; $envFile=\"$folder\\.env\"; $example='{ROOT / '.env.example'}'\n"
        f"$result = & {{\n{script}\n}}\nConvertTo-Json -InputObject $result -Depth 5 -Compress\n",
        encoding="utf-8-sig",
    )
    done = subprocess.run(
        [POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(path)],
        capture_output=True, encoding="utf-8", timeout=90,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    return json.loads(done.stdout) if done.stdout.strip() else None


def save(folder, **values):
    table = "; ".join(f"{name}='{value}'" for name, value in values.items())
    run(f"Set-EnvValues $envFile $example @{{ {table} }}", folder)
    return dotenv_values(folder / ".env")


# -- .env ----------------------------------------------------------------

def test_new_env_has_no_keys_that_look_real(tmp_path):
    run("Initialize-EnvFile $envFile $example", tmp_path)
    raw = (tmp_path / ".env").read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    values = dotenv_values(tmp_path / ".env")
    assert all(not value for name, value in values.items() if re.search("KEY|TOKEN|SECRET|_ID", name))
    assert values["HERMES_HOME"] == ".hermes"
    assert list(tmp_path.glob(".env*")) == [tmp_path / ".env"]


def test_saving_a_key_keeps_everything_else(tmp_path):
    before = "# mine \u00e9\nOTHER=\"a b\"\nGEMINI_API_KEY=old\n\n# end\nGROQ_API_KEY=gsk_one\n"
    (tmp_path / ".env").write_text(before, encoding="utf-8", newline="")
    save(tmp_path, GEMINI_API_KEY="AIzaNew-1_2", SPOTIFY_CLIENT_ID="abc12345")
    after = (tmp_path / ".env").read_bytes().decode("utf-8")
    assert after == before.replace("=old", "=AIzaNew-1_2") + "SPOTIFY_CLIENT_ID=abc12345\n"


def test_repeated_names_all_change_because_the_last_one_wins(tmp_path):
    (tmp_path / ".env").write_text("GEMINI_API_KEY=a\nGEMINI_API_KEY=b\n", encoding="utf-8")
    assert save(tmp_path, GEMINI_API_KEY="AIzaNew")["GEMINI_API_KEY"] == "AIzaNew"
    assert save(tmp_path, GEMINI_API_KEY="")["GEMINI_API_KEY"] == ""


def test_reading_matches_dotenv(tmp_path):
    text = "A=plain\nB = spaced \nC='single'\nD=\"double\" # note\nE=value # note\nexport F=x=y==\n#G=off\nH=\n"
    (tmp_path / ".env").write_text("\ufeff" + text, encoding="utf-8")
    ours = run("Read-EnvValues $envFile", tmp_path)
    (tmp_path / ".env").write_text(text, encoding="utf-8")
    assert ours == dict(dotenv_values(tmp_path / ".env"))


@pytest.mark.parametrize("text,names,free", [
    ("GROQ_API_KEY=\nGROQ_API_KEY2=\n", [], "GROQ_API_KEY"),
    ("GROQ_API_KEY=your_groq_api_key\n", [], "GROQ_API_KEY"),
    ("GROQ_API_KEY=a\nGROQ_API_KEY2=\n", ["GROQ_API_KEY"], "GROQ_API_KEY2"),
    ("GROQ_API_KEY_2=b\nGROQ_API_KEY=a\n", ["GROQ_API_KEY", "GROQ_API_KEY_2"], "GROQ_API_KEY3"),
    ("GROQ_SPECIAL_KEY=s\n", [], "GROQ_API_KEY"),
])
def test_groq_key_names(tmp_path, text, names, free):
    (tmp_path / ".env").write_text(text, encoding="utf-8")
    found = run("$v = Read-EnvValues $envFile; @{ names = @(Get-GroqNames $v); free = Get-FreeGroqName $v }", tmp_path)
    assert found == {"names": names, "free": free}


def test_values_that_cannot_be_keys_are_refused(tmp_path):
    found = run("""@(
        (Get-KeyProblem GROQ_API_KEY 'gsk_abcDEF123-_.'), (Get-KeyProblem GROQ_API_KEY 'gsk_abc def'),
        (Get-KeyProblem GROQ_API_KEY 'your_groq_api_key'), (Get-KeyProblem GROQ_API_KEY '${HOME}aaaa'),
        (Get-KeyProblem CLOUDFLARE_ACCOUNT_ID 'abc'), (Get-KeyProblem JARVIS_CHROME_PROFILE 'Profile 1'))""", tmp_path)
    assert [bool(text) for text in found] == [False, True, True, True, True, False]


# -- checking keys -------------------------------------------------------

@pytest.fixture
def service():
    class Handler(BaseHTTPRequestHandler):
        seen, status, body = [], 200, "{}"

        def _answer(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            Handler.seen.append((self.path, dict(self.headers)))
            data = Handler.body.encode()
            self.send_response(Handler.status)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = _answer

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    Handler.url = f"http://127.0.0.1:{server.server_port}"
    yield Handler
    server.shutdown()


KEYS = ("@{ GROQ_API_KEY='gsk_SECRET99'; GEMINI_API_KEY='AIzaSECRET99'; CLOUDFLARE_ACCOUNT_ID='" + "a" * 32 +
        "'; CLOUDFLARE_API_TOKEN='cfSECRET99'; SPOTIFY_CLIENT_ID='idSECRET99'; SPOTIFY_CLIENT_SECRET='spSECRET99' }")


@pytest.mark.parametrize("status,state", [(200, "works"), (429, "works"), (401, "rejected"), (503, "unchecked")])
def test_key_results(tmp_path, service, status, state):
    service.status = status
    found = run(f"""foreach ($id in @($KeyEndpoints.Keys)) {{ $KeyEndpoints[$id] = '{service.url}' }}
        @('groq','gemini','cloudflare','spotify' | ForEach-Object {{ (Test-ServiceKey $_ {KEYS}).State }})""", tmp_path)
    assert found == [state] * 4
    assert len(service.seen) == 4
    assert not any("SECRET99" in path for path, _ in service.seen), "a key was put in a web address"


def test_gemini_says_bad_key_with_400(tmp_path, service):
    service.status, service.body = 400, '{"error":{"message":"API key not valid."}}'
    script = f"$KeyEndpoints.gemini = '{service.url}'; (Test-ServiceKey gemini {KEYS}).State"
    assert run(script, tmp_path) == "rejected"


def test_unreachable_service_is_not_called_a_bad_key(tmp_path):
    script = f"$KeyEndpoints.groq = 'http://127.0.0.1:9'; (Test-ServiceKey groq {KEYS}).State"
    assert run(script, tmp_path) == "unchecked"


# -- explaining problems -------------------------------------------------

def test_reports_hide_keys_and_user_name(tmp_path):
    (tmp_path / ".env").write_text("SPOTIFY_CLIENT_SECRET=plainsecret1\nHERMES_HOME=.hermes\n", encoding="utf-8")
    text = run(r"""$env:USERNAME='samuser'
        Hide-Private 'x plainsecret1 gsk_abc123 Bearer abcdefghijk C:\Users\samuser\a https://me:tok@github.com/x samuser .hermes' (Read-EnvValues $envFile)""", tmp_path)
    for secret in ("plainsecret1", "gsk_abc123", "abcdefghijk", "samuser", "tok@"):
        assert secret not in text
    assert ".hermes" in text


def test_every_setup_step_is_shown_in_the_window(tmp_path):
    source = (ROOT / "setup.ps1").read_text(encoding="utf-8")
    steps = re.findall(r'^\s*Step "([^"$]+)"', source, re.M)
    assert len(steps) > 15
    quoted = ",".join("'" + step.replace("'", "''") + "'" for step in steps)
    stages = run(f"@({quoted} | ForEach-Object {{ Get-SetupStageId $_ }})", tmp_path)
    assert all(stages), [step for step, stage in zip(steps, stages) if not stage]
    order = run("@($SetupStages | ForEach-Object { $_.Id })", tmp_path)
    assert [order.index(stage) for stage in stages] == sorted(order.index(stage) for stage in stages)


@pytest.mark.parametrize("message,title", [
    ("Insufficient installation-drive space. At least 12 GB", "free space"),
    ("Could not download https://x (curl code 6). Check the internet connection.", "didn't finish"),
    ("SHA-256 verification failed for a.zip", "damaged"),
    ("Access to the path 'x' is denied.", "wouldn't let"),
    ("Backend import test failed", "doesn't load"),
    ("something new", "unexpectedly"),
])
def test_problems_are_explained(tmp_path, message, title):
    quoted = message.replace("'", "''")
    assert title in run(f"(Get-FriendlyProblem '{quoted}' '').Title", tmp_path)


def test_installer_scripts_are_ascii_and_parse(tmp_path):
    for path in [*INSTALLER.glob("*.ps1"), ROOT / "setup.ps1"]:
        assert path.read_bytes().isascii(), path.name
        errors = run(f"$e=$null;$t=$null;$null=[Management.Automation.Language.Parser]::ParseFile('{path}',[ref]$t,[ref]$e); @($e).Count", tmp_path)
        assert errors == 0, path.name


def test_setup_options_are_not_overwritten(tmp_path):
    """PowerShell ignores case, so $bloodBrowser = ... would replace an option named BloodBrowser."""

    source = (ROOT / "setup.ps1").read_text(encoding="utf-8")
    options = re.findall(r"\[(?:switch|string)\]\$(\w+)", source[source.index("param("):source.index("$ErrorActionPreference")])
    assert {"Unattended", "EventFile"} < set(options)
    for option in options:
        assert not re.search(rf"^\s*\${option}\s*=", source, re.M | re.I), option
    window = (INSTALLER / "JarvisSetup.ps1").read_text(encoding="utf-8")
    assert {"With" + name for name in re.findall(r'\+= "-With(\w+)"', window)} == {o for o in options if o.startswith("With")}


# -- the window ----------------------------------------------------------

def window(tmp_path, script):
    """Run a script inside the setup window, without showing it, in a folder of its own."""

    folder = tmp_path / "My PC & more"
    for part in ("installer", "data", ".install-temp"):
        (folder / part).mkdir(parents=True)
    (folder / ".env.example").write_bytes((ROOT / ".env.example").read_bytes())
    path = tmp_path / "window.ps1"
    path.write_text(
        f". '{INSTALLER / 'JarvisSetup.ps1'}' -NoShow -Root '{folder}'\n"
        "function Test-Extra($Name) { $false }\nfunction Start-Install { $state.Page = 'started' }\n"
        "function Press($Name) { $ui[$Name].RaiseEvent((New-Object Windows.RoutedEventArgs ([Windows.Controls.Primitives.ButtonBase]::ClickEvent))) }\n"
        "function Wait-Work { for ($i = 0; $state.Work.Count -and $i -lt 300; $i++) { Start-Sleep -Milliseconds 100; Update-Work } }\n"
        f"{script}\n",
        encoding="utf-8-sig",
    )
    done = subprocess.run(
        [POWERSHELL, "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-File", str(path)],
        capture_output=True, encoding="utf-8", timeout=90,
    )
    assert done.returncode == 0 and not done.stderr, done.stdout + done.stderr
    return done.stdout.split(), dotenv_values(folder / ".env")


def test_every_key_can_be_skipped(tmp_path):
    shown, values = window(tmp_path, """Start-Wizard
        1..5 | ForEach-Object { $state.Services[$state.Index].Id; Press OtherButton }
        $state.Page; Press OtherButton; Wait-Work; $state.Page""")
    assert shown == ["groq", "gemini", "cloudflare", "spotify", "chrome", "Note", "started"]
    assert not any(values[name] for name in ("GROQ_API_KEY", "GEMINI_API_KEY", "CLOUDFLARE_API_TOKEN"))


def test_keys_are_checked_then_saved_or_refused(tmp_path, service):
    script = f"""Start-Wizard
        function Start-Work {{ param($Script, $Values, $OnItem, $OnDone) & $OnItem (Test-ServiceKey $Values.Id $Values.Typed); & $OnDone }}
        $KeyEndpoints.groq = '{service.url}'
        $ui.Hidden1.Password = 'gsk_goodkey123'; Press NextButton
        @($ui.SavedKeys.ItemsSource).Count; $ui.Hidden1.Password.Length; $ui.NextButton.Content"""
    shown, values = window(tmp_path, script)
    assert shown == ["1", "0", "Next"] and values["GROQ_API_KEY"] == "gsk_goodkey123"


def test_a_refused_key_is_not_saved(tmp_path, service):
    service.status = 401
    script = f"""Start-Wizard
        function Start-Work {{ param($Script, $Values, $OnItem, $OnDone) & $OnItem (Test-ServiceKey $Values.Id $Values.Typed); & $OnDone }}
        $KeyEndpoints.groq = '{service.url}'
        $ui.Hidden1.Password = 'gsk_badkey1234'; Press NextButton
        @($ui.SavedKeys.ItemsSource).Count; $ui.SaveAnyway.Visibility"""
    shown, values = window(tmp_path, script)
    assert shown == ["0", "Visible"] and not values["GROQ_API_KEY"]


@pytest.mark.parametrize("name", ["Install-JARVIS.bat", "setup.bat", "start_jarvis.bat"])
def test_batch_files_have_windows_line_endings(name):
    data = (ROOT / name).read_bytes()
    assert data.isascii() and data.count(b"\n") == data.count(b"\r\n")


def test_single_file_installer_parses(tmp_path):
    text = (ROOT / "Install-JARVIS.bat").read_text(encoding="ascii")
    part = tmp_path / "part.ps1"
    part.write_text(text[text.rindex("# POWERSHELL PART"):], encoding="ascii")
    assert run(f"$e=$null;$t=$null;$null=[Management.Automation.Language.Parser]::ParseFile('{part}',[ref]$t,[ref]$e); @($e).Count", tmp_path) == 0
