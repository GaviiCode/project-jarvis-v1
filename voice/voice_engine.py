import threading


class VoiceEngine:
    """
    JARVIS Voice Engine

    Coordinates:

        Microphone
            ↓
        AudioNormalizer
            ↓
        VoiceActivityDetector
            ↓
        SpeechCapture
            ↓
        SpeechToText

    The engine returns normal text that can be
    passed to the existing JARVIS brain/API.
    """

    def __init__(
        self,
        microphone,
        audio,
        vad,
        capture,
        stt,
    ):
        self.microphone = microphone
        self.audio = audio
        self.vad = vad
        self.capture = capture
        self.stt = stt

        self.running = False

        print("[VOICE] Voice engine initialized.")

    def listen(self):
        """
        Wait for one complete speech utterance
        and convert it to text.

        Returns:
            str | None
        """

        print("[VOICE] Waiting for speech...")

        speech = self.capture.listen()

        if speech is None:
            return None

        if len(speech) == 0:
            return None

        print(
            f"[VOICE] Captured "
            f"{len(speech)} samples "
            f"({len(speech) / 16000:.2f} seconds)"
        )

        print("[VOICE] Transcribing...")

        text = self.stt.transcribe(speech)

        if text is None:
            return None

        text = text.strip()

        if not text:
            return None

        print(f"[VOICE] Heard: {text}")

        return text

    def start(self, callback=None):
        """
        Continuously listen for speech.

        If callback is supplied, it receives
        each recognized text string.

        Example:

            engine.start(
                callback=handle_command
            )
        """

        if self.running:
            print("[VOICE] Engine already running.")
            return

        self.running = True

        print("[VOICE] Voice engine started.")

        try:

            while self.running:

                text = self.listen()

                if not text:
                    continue

                if callback:
                    callback(text)

        except KeyboardInterrupt:

            print("[VOICE] Voice engine interrupted.")

        finally:

            self.running = False

            print("[VOICE] Voice engine stopped.")

    def start_background(self, callback=None):
        """
        Start the voice engine in a background thread.

        Useful later when the GUI is running.
        """

        if self.running:
            print("[VOICE] Engine already running.")
            return None

        thread = threading.Thread(
            target=self.start,
            args=(callback,),
            daemon=True,
        )

        thread.start()

        return thread

    def stop(self):
        """
        Request the voice engine to stop.
        """

        if not self.running:
            return

        print("[VOICE] Stopping voice engine...")

        self.running = False

    def reset(self):
        """
        Reset the speech/VAD state.
        """

        try:
            self.capture.reset()
        except AttributeError:
            pass

        print("[VOICE] Voice engine reset.")