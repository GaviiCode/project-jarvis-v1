Project JARVIS - Installation Guide

Requirements

Install before setup:

Windows 10/11

Python 3.12.x

Node.js LTS

Ollama (only if the local provider is required)

Do not distribute .venv or your real .env.

Folder layout

The GUI must be beside the JARVIS folder:

Parent Folder/
├── project-jarvis-main/
└── holo-listener-aid/

Installation

Open PowerShell in project-jarvis-main:

Set-ExecutionPolicy -Scope Process Bypass
.\setup.ps1

The setup script creates .venv, installs requirements.txt, validates the config, prepares .env, checks TTS/Ollama, installs GUI dependencies, builds the GUI, and tests the backend import.

API keys

After setup, edit:

.env

Add your own:

GROQ_API_KEY

GEMINI_API_KEY

TAVILY_API_KEY

Spotify credentials

Never distribute the populated .env.

Start

Run:

start_jarvis.bat

Backend:

127.0.0.1:8000

GUI:

127.0.0.1:8080

Wake listener:

start_wake_listener.bat

Distribution

Do not include:

.venv\
.env
node_modules\
credentials.json
token.json
OAuth tokens
API keys
machine-specific caches

The setup script recreates the Python environment and GUI dependencies.