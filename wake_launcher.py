from __future__ import annotations

import os
import subprocess
import time

from voice.microphone import MicrophoneManager
from voice.audio import AudioNormalizer
from voice.vad import VoiceActivityDetector
from voice.clap_detector import ClapWatcher
from voice.speech_capture import SpeechCapture
from voice.stt import SpeechToText

# IMPORTANT:
# Use the detector that actually exists in your project.
from jarvis_wake_listener import WakeWordDetector


# ============================================================
# PROJECT CONFIGURATION
# ============================================================

PROJECT_DIR = os.path.dirname(
    os.path.abspath(__file__)
)

START_JARVIS = os.path.join(
    PROJECT_DIR,
    "start_jarvis.bat",
)


# ============================================================
# WHISPER CONFIGURATION
# ============================================================

WHISPER_MODEL = "base"
WHISPER_DEVICE = "cpu"
WHISPER_COMPUTE_TYPE = "int8"


# ============================================================
# LAUNCH CONFIGURATION
# ============================================================

LAUNCH_COOLDOWN = 5

STATUS_CHECK_TIMEOUT = 5


# ============================================================
# WAKE LAUNCHER
# ============================================================

class WakeLauncher:

    def __init__(self):

        print()
        print("=" * 70)
        print("             JARVIS ALWAYS-ON WAKE LAUNCHER")
        print("=" * 70)
        print()

        # --------------------------------------------------------
        # Runtime state
        # --------------------------------------------------------

        self.running = True
        self.launching = False
        self.last_launch_time = 0.0

        # --------------------------------------------------------
        # Microphone
        # --------------------------------------------------------

        print("[WAKE] Initializing microphone...")

        self.microphone = MicrophoneManager()

        # --------------------------------------------------------
        # Audio
        # --------------------------------------------------------

        print("[WAKE] Initializing audio...")

        self.audio = AudioNormalizer(
            self.microphone
        )

        # --------------------------------------------------------
        # Voice Activity Detection
        # --------------------------------------------------------

        print("[WAKE] Initializing VAD...")

        self.vad = VoiceActivityDetector()

        # --------------------------------------------------------
        # Speech capture
        # --------------------------------------------------------

        print("[WAKE] Initializing speech capture...")

        self.capture = SpeechCapture(
            audio=self.audio,
            detector=self.vad,
            pre_speech_chunks=5,
            max_speech_seconds=8,
        )

        # --------------------------------------------------------
        # Speech-to-text
        # --------------------------------------------------------

        print("[WAKE] Loading Whisper...")

        self.stt = SpeechToText(
            model_size=WHISPER_MODEL,
            device=WHISPER_DEVICE,
            compute_type=WHISPER_COMPUTE_TYPE,
            local_files_only=True,
        )

        # --------------------------------------------------------
        # Wake detector
        # --------------------------------------------------------
        #
        # DO NOT pass wake_phrase here.
        #
        # jarvis_wake_listener.WakeWordDetector loads the
        # configured wake phrase itself from:
        #
        #     config.settings.get_wake_phrase()
        #
        # --------------------------------------------------------

        print("[WAKE] Initializing wake detector...")

        self.wake_detector = WakeWordDetector()

        # Only a double clap may start the whole app; this listener runs all
        # day, and one bang must not open it.
        self.claps = ClapWatcher(
            lambda: AudioNormalizer(self.microphone),
            lambda kind: self.launch_jarvis(),
            allow_single=False,
        )

        print()

        print(
            "[WAKE] Configured wake phrase:"
        )

        print(
            f"       {self.wake_detector.get_wake_phrase()}"
        )

        print()

        print("[WAKE] Initialization complete.")
        print()

        print("[WAKE] Listening continuously...")
        print()

    # ============================================================
    # CHECK JARVIS STATUS
    # ============================================================

    def is_jarvis_running(self) -> bool:

        """
        Determine whether the JARVIS FastAPI/Uvicorn backend
        is already running.

        Expected backend command:

            uvicorn api.server:app

        """

        try:

            powershell_command = (
                "Get-CimInstance Win32_Process | "
                "Where-Object { "
                "$_.CommandLine -and "
                "("
                "$_.CommandLine -match "
                "'uvicorn.*api\\.server:app' "
                "-or "
                "$_.CommandLine -match "
                "'python.*api\\.server:app'"
                ")"
                "} | "
                "Select-Object -ExpandProperty ProcessId"
            )

            result = subprocess.run(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-Command",
                    powershell_command,
                ],
                capture_output=True,
                text=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
                timeout=STATUS_CHECK_TIMEOUT,
            )

            output = result.stdout.strip()

            if output:

                print(
                    "[WAKE] JARVIS backend detected."
                )

                print(
                    f"[WAKE] PID(s): {output}"
                )

                return True

            print(
                "[WAKE] JARVIS backend is not running."
            )

            return False

        except subprocess.TimeoutExpired:

            print(
                "[WAKE] Backend status check timed out."
            )

            print(
                "[WAKE] Assuming JARVIS is running "
                "to prevent duplicate launch."
            )

            return True

        except Exception as error:

            print(
                "[WAKE] Backend status check failed:"
            )

            print(
                f"[WAKE] {error}"
            )

            print(
                "[WAKE] Assuming JARVIS is running "
                "to prevent duplicate launch."
            )

            return True

    # ============================================================
    # LAUNCH JARVIS
    # ============================================================

    def launch_jarvis(self):

        # --------------------------------------------------------
        # Prevent duplicate launch attempts
        # --------------------------------------------------------

        if self.launching:

            print(
                "[WAKE] Launch already in progress."
            )

            return

        # --------------------------------------------------------
        # Cooldown
        # --------------------------------------------------------

        now = time.time()

        if (
            now - self.last_launch_time
            < LAUNCH_COOLDOWN
        ):

            print(
                "[WAKE] Launch cooldown active."
            )

            return

        # --------------------------------------------------------
        # Check backend
        # --------------------------------------------------------

        print()
        print(
            "[WAKE] Checking whether JARVIS is already running..."
        )

        if self.is_jarvis_running():

            print(
                "[WAKE] JARVIS is already running."
            )

            print(
                "[WAKE] No new instance will be started."
            )

            return

        # --------------------------------------------------------
        # Verify launcher
        # --------------------------------------------------------

        if not os.path.isfile(START_JARVIS):

            print()
            print(
                "[WAKE] ERROR: start_jarvis.bat was not found."
            )

            print(
                f"[WAKE] Expected:"
            )

            print(
                f"[WAKE] {START_JARVIS}"
            )

            print()

            return

        # --------------------------------------------------------
        # Start launch
        # --------------------------------------------------------

        self.launching = True
        self.last_launch_time = now

        print()
        print("=" * 70)
        print("                 JARVIS WAKE DETECTED")
        print("=" * 70)
        print()

        print(
            "[WAKE] Starting JARVIS..."
        )

        try:

            subprocess.Popen(
                [
                    "cmd.exe",
                    "/c",
                    START_JARVIS,
                ],
                cwd=PROJECT_DIR,
                creationflags=subprocess.CREATE_NEW_CONSOLE,
            )

            print(
                "[WAKE] start_jarvis.bat launched."
            )

            print(
                "[WAKE] Wake listener remains active."
            )

        except Exception as error:

            print(
                "[WAKE] Failed to start JARVIS:"
            )

            print(
                f"[WAKE] {error}"
            )

        finally:

            self.launching = False

        print()

    # ============================================================
    # PROCESS ONE SPEECH SAMPLE
    # ============================================================

    def process_speech(self, speech):

        if speech is None:
            return

        try:

            # ----------------------------------------------------
            # Transcribe
            # ----------------------------------------------------

            print(
                "[WAKE] Transcribing..."
            )

            text = self.stt.transcribe(
                speech
            )

            if not text:
                return

            text = str(text).strip()

            if not text:
                return

            print(
                f"[WAKE] Heard: {text}"
            )

            # ----------------------------------------------------
            # Wake phrase detection
            # ----------------------------------------------------
            #
            # The detector's actual API is:
            #
            #     detector.matches(text)
            #
            # NOT:
            #
            #     detector.detect(text)
            #
            # ----------------------------------------------------

            if self.wake_detector.matches(text):

                print()
                print(
                    "[WAKE] Wake phrase matched."
                )

                print(
                    f"[WAKE] Phrase: "
                    f"{self.wake_detector.get_wake_phrase()}"
                )

                self.launch_jarvis()

            else:

                print(
                    "[WAKE] No wake phrase detected."
                )

        except Exception as error:

            print(
                "[WAKE] Speech processing error:"
            )

            print(
                f"[WAKE] {error}"
            )

    # ============================================================
    # MAIN LISTENING LOOP
    # ============================================================

    def listen(self):

        print(
            "[WAKE] Entering continuous listening loop."
        )

        print(
            "[WAKE] Press CTRL+C to stop."
        )

        print()

        self.claps.start()

        while self.running:

            try:

                # ------------------------------------------------
                # Capture speech
                # ------------------------------------------------

                speech = self.capture.listen()

                if speech is None:
                    continue

                # ------------------------------------------------
                # Process speech
                # ------------------------------------------------

                self.process_speech(
                    speech
                )

                # ------------------------------------------------
                # IMPORTANT
                # ------------------------------------------------
                #
                # Never exit after a successful wake.
                #
                # The launcher stays alive permanently.
                #
                # ------------------------------------------------

                print()
                print(
                    "[WAKE] Listening again..."
                )
                print()

            except KeyboardInterrupt:

                print()
                print(
                    "[WAKE] CTRL+C detected."
                )

                self.running = False

                break

            except Exception as error:

                print()
                print(
                    "[WAKE] Listener error:"
                )

                print(
                    f"[WAKE] {error}"
                )

                print(
                    "[WAKE] Recovering in 1 second..."
                )

                time.sleep(1)

    # ============================================================
    # RUN
    # ============================================================

    def run(self):

        try:

            self.listen()

        finally:

            self.running = False

            print()
            print(
                "[WAKE] Wake launcher stopped."
            )
            print()


# ============================================================
# MAIN
# ============================================================

def main():

    launcher = None

    try:

        launcher = WakeLauncher()

        launcher.run()

    except KeyboardInterrupt:

        print()
        print(
            "[WAKE] Shutdown requested."
        )

    except Exception as error:

        print()
        print(
            "[WAKE] FATAL ERROR:"
        )

        print(
            f"[WAKE] {error}"
        )

        print()

        time.sleep(3)


# ============================================================
# ENTRY POINT
# ============================================================

if __name__ == "__main__":

    main()