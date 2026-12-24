Writing





APRIL — PORTABLE SETUP & INSTALLATION GUIDE
Version: Portability Implementation
Platform: Windows 10 / Windows 11
Project: April Local Desktop Assistant

1. INTRODUCTION
April is a local-first desktop voice assistant designed to run on Windows.

This guide explains how to prepare the April backend, install its Python dependencies, download the required speech models, and configure its voice components to use project-local resources.

The portability implementation is designed to reduce reliance on globally installed Python packages and externally stored speech models.

The setup process configures:
- Piper text-to-speech (TTS).
- Faster-Whisper speech-to-text (STT).
- Project-local speech model storage.
- A dedicated Python virtual environment.
- A portable wake-listener launcher.
- Model validation and recovery behaviour.
Important: This guide covers the backend and voice-model setup. It does not independently configure every external service, API provider, or the separate graphical interface.

2. PROJECT DIRECTORY STRUCTURE
The expected backend directory is:
D:\Freaky Downloads\project-jarvis-main
The project should retain the following general structure:
project-jarvis-main/
│
├── api/
├── brain/
├── config/
├── core/
├── data/
├── models/
│   ├── tts/
│   └── stt/
│
├── providers/
├── scripts/
│   └── download_models.py
│
├── voice/
│   ├── tts/
│   ├── stt.py
│   ├── tts_engine.py
│   └── vad.py
│
├── .env
├── .env.example
├── .gitignore
├── setup.ps1
├── start_jarvis.bat
├── start_wake_listener.bat
└── wake_launcher.py
Some directories and files may be created automatically during installation.

The separate graphical interface is expected in the sibling directory:
D:\Freaky Downloads\holo-listener-aid
April's existing setup retains this sibling-folder arrangement.

3. REQUIREMENTS
Before installation, ensure that the following are available.
Operating system
- Windows 10 or Windows 11.
- PowerShell.
- Git for Windows (recommended for project updates).
Python
A supported Python installation is required to create and operate the backend virtual environment.

The setup script is responsible for preparing the project's .venv environment and installing the configured dependencies.

Do not delete the virtual environment while April is running.
Internet connection
An internet connection is required during initial installation to download Python packages and speech models.

After the required packages and models are installed, the local speech components can operate without downloading those models again.

Other components may still require internet access, depending on the selected AI provider and enabled integrations.
Storage
Keep at least 300 MB of free space for the speech models and temporary download/cache overhead.

Additional space is required for Python packages, the application, and other AI models.
Microphone
A working microphone is required for voice input.

Make sure Windows recognizes the microphone and that microphone access is enabled for desktop applications.

4. BACK UP THE PROJECT
Before applying portability changes, create a backup of the backend directory.

Alternatively, commit your existing work to Git.

Do not apply the patch directly to your only copy of the project.

The patching process creates backup copies of certain source files with the suffix:
.portability-backup
These files are intended for local recovery and should not be committed to Git.

5. INSTALLATION
Step 1 — Open the project directory
Open PowerShell and execute:
Set-Location "D:\Freaky Downloads\project-jarvis-main"
Verify that you are in the correct directory:
Get-Location
Step 2 — Apply the source patches
Run:
powershell -ExecutionPolicy Bypass -File .\apply_source_patches.ps1
The patch script applies the required portability changes to the existing source files.

Review its output carefully.

If the patch script reports that a source file does not match the expected original content, stop and inspect the affected file instead of forcing the patch.

The patch process may generate local recovery files:
voice/tts_engine.py.portability-backup
voice/tts/offline_provider.py.portability-backup
wake_launcher.py.portability-backup
Keep these until the installation and voice tests are successful.
Step 3 — Run the setup script
Execute:
powershell -ExecutionPolicy Bypass -File .\setup.ps1
The setup script prepares the Python environment, installs the configured dependencies, and downloads or validates the required speech models.

Allow the script to finish.

Do not close the PowerShell window while installation is running.
Step 4 — Check the installation
Verify that the virtual environment exists:
Test-Path ".\.venv\Scripts\python.exe"
Expected result:
True
Verify the speech model directories:
Test-Path ".\models\tts"
Test-Path ".\models\stt"
Both should exist after successful setup.

6. SPEECH MODEL INSTALLATION
April uses two main speech components.
A. Piper — Text-to-Speech
Piper converts April's generated responses into spoken audio.

The configured voice is:
en_US-lessac-high
The following files are required:
models/
└── tts/
    ├── en_US-lessac-high.onnx
    └── en_US-lessac-high.onnx.json
The ONNX file contains the voice model.

The JSON file contains the corresponding voice configuration.
Model validation
The setup process:
- Checks whether the required Piper files already exist.
- Reuses existing files when they pass validation.
- Checks the ONNX model against the SHA-256 hash published by the official rhasspy/piper-voices Hugging Face repository.
- Checks that the JSON configuration meets the minimum-size requirement and contains valid JSON.
- Preserves an invalid existing ONNX file using a .corrupt timestamp suffix before attempting a replacement download.
This prevents an incomplete or invalid download from silently replacing a potentially recoverable model.
B. Faster-Whisper — Speech-to-Text
Faster-Whisper converts microphone audio into text.

April uses the:
base
model.

The model is stored in the project-local directory:
models/stt/
The expected storage format follows the CTranslate2 model layout used by Faster-Whisper.

The download helper is:
scripts/download_models.py
To run it manually, use:
.\.venv\Scripts\python.exe .\scripts\download_models.py
The script downloads and prepares the base model in the project's local STT model directory.

7. RUNTIME BEHAVIOUR
The portability changes make several important changes to April's runtime.
Project-local Python
The wake listener uses:
.venv\Scripts\python.exe
It does not depend on whichever Python executable happens to be globally available on the system.
Project-local STT model
The Faster-Whisper model is loaded from:
models/stt/
The wake-listener model loading is configured for local-only operation.

If the model is missing, April should display a recovery instruction referring to:
setup.ps1
It should not unexpectedly download a large model while the always-on wake listener is starting.
Project-relative Piper paths
Piper model paths are anchored to the project directory rather than the current PowerShell working directory.

This makes model discovery more reliable when April is launched through a batch file or another directory.
Model recovery
Existing Piper files are reused when valid.

An invalid ONNX model is preserved with a timestamped .corrupt suffix before a replacement download is attempted.

8. STARTING APRIL
The portability setup does not replace the existing main launcher.

The project retains its existing startup architecture.
Start the main application
From the backend root, run:
.\start_jarvis.bat
The existing startup configuration expects the graphical interface in:
..\holo-listener-aid
Start the wake listener separately
Run:
.\start_wake_listener.bat
The wake-listener launcher uses the project's virtual environment.

If the listener reports that the Whisper model is missing, run the setup script again or use the manual model-download command described above.

9. ENVIRONMENT VARIABLES AND API KEYS
April may use external AI providers and integrations.

Sensitive credentials must be stored in the local .env file.

The project includes:
.env.example
as a template.

If .env does not exist, create it using the example:
Copy-Item ".env.example" ".env"
Then edit .env and enter the required credentials.

Never upload the following to a public GitHub repository:
- .env
- API keys
- Access tokens
- OAuth credentials
- Private configuration files
- Personal account credentials
Do not paste API keys into source code.

The .gitignore file should keep secrets and large speech-model files out of Git.

10. TROUBLESHOOTING
Problem: Python virtual environment is missing
Check:
Test-Path ".\.venv\Scripts\python.exe"
If the result is False, run:
powershell -ExecutionPolicy Bypass -File .\setup.ps1
Problem: Piper voice is unavailable
Check both files:
Test-Path ".\models\tts\en_US-lessac-high.onnx"
Test-Path ".\models\tts\en_US-lessac-high.onnx.json"
If either is missing or invalid, run the setup script again.
Problem: Faster-Whisper model is missing
Run:
.\.venv\Scripts\python.exe .\scripts\download_models.py
Then restart the wake listener.
Problem: Wake listener does not start
Check:
1. The virtual environment exists.
2. The microphone is connected.
3. Windows microphone permissions are enabled.
4. The STT model is installed.
5. The configured wake phrase is correct.
6. No other application is exclusively occupying the microphone.
Run the listener directly to inspect its error output:
.\.venv\Scripts\python.exe .\wake_launcher.py
Problem: Setup cannot download a model
Check your internet connection and available disk space.

A firewall, proxy, or temporary hosting issue may interrupt downloads.

Retry the setup after resolving the connection issue.

Do not manually rename incomplete model files to make them appear installed.
Problem: April cannot find the graphical interface
Check that the GUI directory exists:
Test-Path "..\holo-listener-aid"
The current launcher expects the GUI to be in the sibling directory.

11. GIT AND PORTABILITY NOTES
The speech models are intentionally excluded from Git because they are large binary files.

The following directories are local runtime resources:
models/stt/
models/tts/
.venv/
They should be recreated or populated through the setup process rather than uploaded to GitHub.

The .portability-backup files are temporary local recovery files and should also remain outside the repository.

The following are useful project files:
setup.ps1
start_wake_listener.bat
scripts/download_models.py
voice/stt.py
voice/tts_engine.py
voice/tts/offline_provider.py
wake_launcher.py
.gitignore
The setup and launcher scripts should be kept under version control.

12. CLEAN INSTALLATION CHECKLIST
Before considering the portability setup complete, verify the following:
- The project is in the expected backend directory.
- The source patches have been applied successfully.
- The setup script finishes without errors.
- .venv\Scripts\python.exe exists.
- Piper ONNX model exists.
- Piper JSON configuration exists.
- Faster-Whisper base model is installed.
- The microphone is detected.
- The wake listener starts successfully.
- April can receive speech input.
- April can generate spoken output.
- The main application launcher works.
- The GUI sibling directory is present.

13. IMPORTANT LIMITATIONS
This portability implementation improves local installation and speech-model management.

It does not mean that the entire application is completely offline.

Internet access may still be necessary for:
- Groq cloud inference.
- Gemini cloud inference.
- Online integrations.
- Initial dependency installation.
- Initial model downloads.
- Any external services configured by the user.
Ollama can provide local inference when its service and model are installed and configured correctly.

The current setup retains the existing application architecture and sibling GUI folder arrangement.

It does not replace start_jarvis.bat.

14. PROJECT MAINTENANCE
Before changing the setup or voice architecture:
1. Back up the project or commit the current working state.
2. Review the relevant source files.
3. Make one logical change at a time.
4. Run the setup and voice tests.
5. Check Git status before committing.
6. Never commit API keys, local model files, or temporary backups.
Useful Git commands:
git status
git diff
git diff --check

15. PROJECT STATUS
Project: April
Component: Backend and voice portability
Platform: Windows
Speech-to-Text: Faster-Whisper base
Text-to-Speech: Piper en_US-lessac-high
Model Storage: Project-local
Python Environment: Project-local .venv
GUI Location: Sibling holo-listener-aid directory

April — Local-first. Modular. Portable.

End of README.