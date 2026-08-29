import os
import time
import subprocess

from voice.microphone import MicrophoneManager
from voice.audio import AudioNormalizer
from voice.vad import VoiceActivityDetector
from voice.speech_capture import SpeechCapture
from voice.stt import SpeechToText
from voice.wake_word import WakeWordDetector


# ============================================================
# CONFIGURATION
# ============================================================

PROJECT_DIR = os.path.dirname(
    os.path.abspath(__file__)
)

START_JARVIS = os.path.join(
    PROJECT_DIR,
    "start_jarvis.bat",
)

WAKE_PHRASE = [
    "jarvis",
    "hey jarvis",
    "hi jarvis",
    "hello jarvis",
    "okay jarvis",
    "ok jarvis",
    "yo jarvis",
    "wake up jarvis",
    "jarvis wake up",
    "jarvis listen",
    "jarvis start listening",
    "jarvis activate",
    "activate jarvis",
    "jarvis are you there",
    "jarvis are you awake",
    "jarvis are you listening",
    "jarvis i need you",
]

# ============================================================
# WHISPER CONFIGURATION
# ============================================================

WHISPER_MODEL = "base"
WHISPER_DEVICE = "cpu"
WHISPER_COMPUTE_TYPE = "int8"


# ============================================================
# LAUNCH CONFIGURATION
# ============================================================

# Minimum time between launch attempts.
LAUNCH_COOLDOWN = 5


# ============================================================
# WAKE LAUNCHER
# ============================================================

class WakeLauncher:

    def __init__(self):

        print()
        print("=" * 60)
        print("        JARVIS ALWAYS-ON WAKE LAUNCHER")
        print("=" * 60)
        print()

        # ----------------------------------------------------
        # Runtime state
        # ----------------------------------------------------

        self.running = True
        self.launching = False
        self.last_launch_time = 0

        # ----------------------------------------------------
        # Microphone
        # ----------------------------------------------------

        print("[WAKE] Initializing microphone...")

        self.microphone = MicrophoneManager()

        # ----------------------------------------------------
        # Audio
        # ----------------------------------------------------

        print("[WAKE] Initializing audio...")

        self.audio = AudioNormalizer(
            self.microphone
        )

        # ----------------------------------------------------
        # VAD
        # ----------------------------------------------------

        print("[WAKE] Initializing VAD...")

        self.vad = VoiceActivityDetector()

        # ----------------------------------------------------
        # Speech capture
        # ----------------------------------------------------

        print("[WAKE] Initializing speech capture...")

        self.capture = SpeechCapture(
            audio=self.audio,
            detector=self.vad,
            pre_speech_chunks=5,
            max_speech_seconds=8,
        )

        # ----------------------------------------------------
        # STT
        # ----------------------------------------------------

        print("[WAKE] Loading wake-word STT...")

        self.stt = SpeechToText(
            model_size=WHISPER_MODEL,
            device=WHISPER_DEVICE,
            compute_type=WHISPER_COMPUTE_TYPE,
        )

        # ----------------------------------------------------
        # Wake detector
        # ----------------------------------------------------

        print("[WAKE] Initializing wake detector...")

        self.wake_detector = [
            WakeWordDetector(
                wake_phrase=phrase
            )
            for phrase in WAKE_PHRASE
        ]

        # ----------------------------------------------------
        # Initialization complete
        # ----------------------------------------------------

        print()
        print("[WAKE] Initialization complete.")
        print()

        print("[WAKE] Trigger phrases:")

        for phrase in WAKE_PHRASE:
            print(f"       . {phrase}")

        print()

        print("[WAKE] Listening 24/7...")
        print()

    # ========================================================
    # CHECK WHETHER JARVIS IS RUNNING
    # ========================================================

    def is_jarvis_running(self):

        """
        Check whether the JARVIS backend is currently running.

        JARVIS uses:

            python -m uvicorn api.server:app

        Therefore we specifically search for the Uvicorn
        process running api.server:app.

        This is more reliable than simply searching for
        python.exe because other Python programs may be
        running on the computer.
        """

        try:

            result = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-Command",
                    (
                        "Get-CimInstance Win32_Process | "
                        "Where-Object { "
                        "$_.CommandLine -and "
                        "$_.CommandLine -match "
                        "'uvicorn\\s+api\\.server:app' "
                        "} | "
                        "Select-Object -ExpandProperty ProcessId"
                    ),
                ],
                capture_output=True,
                text=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
                timeout=5,
            )

            output = result.stdout.strip()

            # ------------------------------------------------
            # JARVIS found
            # ------------------------------------------------

            if output:

                print(
                    "[WAKE] JARVIS backend detected."
                )

                return True

            # ------------------------------------------------
            # JARVIS not found
            # ------------------------------------------------

            print(
                "[WAKE] JARVIS backend is not running."
            )

            return False

        except Exception as error:

            print(
                f"[WAKE] Failed to check JARVIS status: "
                f"{error}"
            )

            # ------------------------------------------------
            # Safety behavior
            # ------------------------------------------------
            #
            # If the status check fails, assume JARVIS is
            # already running.
            #
            # This prevents accidentally starting a second
            # JARVIS instance.

            print(
                "[WAKE] Assuming JARVIS is running "
                "to prevent duplicate launch."
            )

            return True

    # ========================================================
    # LAUNCH JARVIS
    # ========================================================

    def launch_jarvis(self):

        # ----------------------------------------------------
        # Prevent simultaneous launch attempts
        # ----------------------------------------------------

        if self.launching:

            print(
                "[WAKE] JARVIS launch already in progress."
            )

            return

        # ----------------------------------------------------
        # Cooldown protection
        # ----------------------------------------------------

        current_time = time.time()

        if (
            current_time - self.last_launch_time
            < LAUNCH_COOLDOWN
        ):

            print(
                "[WAKE] Launch cooldown active."
            )

            return

        # ----------------------------------------------------
        # Check whether JARVIS is already running
        # ----------------------------------------------------

        print()
        print("[WAKE] Checking JARVIS status...")

        if self.is_jarvis_running():

            print(
                "[WAKE] JARVIS is already running."
            )

            print(
                "[WAKE] Launch skipped."
            )

            print()
            print(
                "[WAKE] Continuing 24/7 listening..."
            )
            print()

            return

        # ----------------------------------------------------
        # Begin launch
        # ----------------------------------------------------

        self.launching = True
        self.last_launch_time = current_time

        print()
        print("=" * 60)
        print("[WAKE] JARVIS TRIGGER DETECTED")
        print("=" * 60)
        print()

        # ----------------------------------------------------
        # Verify start_jarvis.bat
        # ----------------------------------------------------

        if not os.path.exists(START_JARVIS):

            print(
                "[WAKE] ERROR: start_jarvis.bat not found."
            )

            print(
                f"[WAKE] Expected location:"
            )

            print(
                f"[WAKE] {START_JARVIS}"
            )

            self.launching = False

            return

        # ----------------------------------------------------
        # Launch JARVIS
        # ----------------------------------------------------

        print(
            "[WAKE] Launching start_jarvis.bat..."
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
                "[WAKE] JARVIS launch command sent."
            )

            print(
                "[WAKE] Wake launcher remains active."
            )

            print(
                "[WAKE] Continuing to listen 24/7..."
            )

        except Exception as error:

            print(
                "[WAKE] Failed to launch JARVIS:"
            )

            print(
                f"[WAKE] {error}"
            )

        finally:

            self.launching = False

    # ========================================================
    # LISTEN
    # ========================================================

    def listen(self):

        """
        Main 24/7 listening loop.

        IMPORTANT:
        This loop never stops after detecting a wake phrase.

        The wake launcher remains alive even when JARVIS is
        already running.
        """

        while self.running:

            try:

                # ------------------------------------------------
                # Capture speech
                # ------------------------------------------------

                speech = self.capture.listen()

                if speech is None:

                    continue

                if len(speech) == 0:

                    continue

                # ------------------------------------------------
                # Transcribe speech
                # ------------------------------------------------

                print(
                    "[WAKE] Transcribing speech..."
                )

                text = self.stt.transcribe(
                    speech
                )

                if not text:

                    continue

                text = text.strip()

                if not text:

                    continue

                print(
                    f"[WAKE] Heard: {text}"
                )

                # ------------------------------------------------
                # Detect wake phrase
                # ------------------------------------------------

                wake_detected = any(
                    detector.detect(text)
                    for detector in self.wake_detector
                )

                if not wake_detected:

                    continue

                # ------------------------------------------------
                # Wake phrase detected
                # ------------------------------------------------

                self.launch_jarvis()

                # ------------------------------------------------
                # IMPORTANT
                # ------------------------------------------------
                #
                # NEVER return here.
                #
                # The wake launcher must continue listening.
                # ------------------------------------------------

                print()
                print(
                    "[WAKE] Back to 24/7 listening."
                )
                print()

            except KeyboardInterrupt:

                print()
                print(
                    "[WAKE] Interrupted."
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
                    "[WAKE] Recovering..."
                )

                # ------------------------------------------------
                # Keep the listener alive after an error.
                # ------------------------------------------------

                time.sleep(1)

        self.running = False

    # ========================================================
    # RUN
    # ========================================================

    def run(self):

        try:

            self.listen()

        finally:

            print()
            print(
                "[WAKE] Wake launcher stopped."
            )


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

        time.sleep(3)


# ============================================================
# ENTRY POINT
# ============================================================

if __name__ == "__main__":

    main()