import threading
import time
from datetime import datetime

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from providers.provider_manager import ProviderManager

from voice.voice_assistant import VoiceAssistant
from voice.wake_word import WakeWordDetector

from config.settings import (
    get_wake_phrase,
    set_wake_phrase,
)


# ============================================================
# JARVIS API
# ============================================================

app = FastAPI(
    title="JARVIS API",
    version="1.0.0",
)


# ============================================================
# CORS
# ============================================================

app.add_middleware(
    CORSMiddleware,

    allow_origins=[
        "http://localhost:8080",
        "http://localhost:8081",
        "http://127.0.0.1:8080",
        "http://127.0.0.1:8081",
    ],

    allow_credentials=True,

    allow_methods=["*"],

    allow_headers=["*"],
)


# ============================================================
# PROVIDER MANAGER
# ============================================================

provider_manager = ProviderManager()


# ============================================================
# WAKE WORD
# ============================================================

try:

    configured_wake_phrase = get_wake_phrase()

    wake_detector = WakeWordDetector(
        configured_wake_phrase
    )

except Exception as error:

    print()
    print("=" * 60)
    print("[WAKE ERROR] Could not load wake configuration")
    print(error)
    print("=" * 60)

    raise


# ============================================================
# VOICE STATE
# ============================================================

voice_state = {

    "state": "idle",

    "message": None,

    "response": None,

    "response_stream": "",

    "error": None,

    "sleeping": True,

    "awake": False,

    "wake_phrase": configured_wake_phrase,

    "sequence": 0,
}


voice_lock = threading.Lock()

voice_thread = None

voice_stop_event = threading.Event()


# ============================================================
# VOICE RESPONSE CALLBACK
# ============================================================

def handle_voice_response_chunk(chunk):

    if not chunk:
        return

    text = str(chunk)

    if not text:
        return

    with voice_lock:

        voice_state["response_stream"] += text

        voice_state["response"] = (
            voice_state["response_stream"]
        )

        voice_state["state"] = "speaking"

        voice_state["error"] = None


# ============================================================
# VOICE ASSISTANT
# ============================================================

print()
print("=" * 60)
print("[VOICE] Initializing JARVIS voice system...")
print("=" * 60)

try:

    voice_assistant = VoiceAssistant(
        provider_manager=provider_manager,
        response_callback=handle_voice_response_chunk,
    )

    voice_available = True

    print("[VOICE] Voice system ready.")

except Exception as error:

    voice_assistant = None

    voice_available = False

    print("[VOICE] Voice system unavailable.")
    print(error)


# ============================================================
# REQUEST MODELS
# ============================================================

class ChatRequest(BaseModel):

    message: str


class VoiceProcessRequest(BaseModel):

    message: str


class ProviderRequest(BaseModel):

    provider: str


class WakePhraseRequest(BaseModel):

    wake_phrase: str


# ============================================================
# HEALTH
# ============================================================

@app.get("/health")
def health():

    status = provider_manager.get_status()

    with voice_lock:

        return {

            "status": "online",

            "provider": status["provider"],

            "model": status["model"],

            "mode": status["mode"],

            "primary": status["primary"],

            "fallback": status["fallback"],

            "providers": status["available_providers"],

            "voice": voice_available,

            "wake_phrase": voice_state["wake_phrase"],

            "sleeping": voice_state["sleeping"],

            "awake": voice_state["awake"],
        }


# ============================================================
# PROVIDER STATUS
# ============================================================

@app.get("/provider")
def get_provider():

    status = provider_manager.get_status()

    return {

        "provider": status["provider"],

        "model": status["model"],

        "mode": status["mode"],

        "primary": status["primary"],

        "fallback": status["fallback"],

        "providers": status["available_providers"],
    }


# ============================================================
# MANUAL PROVIDER SWITCH
# ============================================================

@app.post("/provider")
def set_provider(request: ProviderRequest):

    try:

        provider = provider_manager.set_provider(
            request.provider
        )

        return {

            "success": True,

            "provider": provider.get_name(),

            "model": provider.get_model(),

            "mode": "manual",
        }

    except ValueError as error:

        raise HTTPException(
            status_code=400,
            detail=str(error),
        )

    except Exception as error:

        print(
            f"[API] Provider switch error: {error}"
        )

        raise HTTPException(
            status_code=500,
            detail=str(error),
        )


# ============================================================
# AUTO MODE
# ============================================================

@app.post("/provider/auto")
def enable_auto_mode():

    try:

        provider = provider_manager.enable_auto_mode()

        return {

            "success": True,

            "provider": provider.get_name(),

            "model": provider.get_model(),

            "mode": "auto",

            "primary": provider_manager.primary_name,

            "fallback": provider_manager.fallback_name,
        }

    except Exception as error:

        print(
            f"[API] Auto mode error: {error}"
        )

        raise HTTPException(
            status_code=500,
            detail=str(error),
        )


# ============================================================
# TEXT CHAT
# ============================================================

@app.post("/chat")
def chat(request: ChatRequest):

    message = request.message.strip()

    if not message:

        raise HTTPException(
            status_code=400,
            detail="Message cannot be empty.",
        )

    def generate():

        try:

            print()
            print("=" * 60)
            print("[JARVIS] New text request")
            print(
                f"[JARVIS] Message: {message}"
            )
            print("=" * 60)

            for chunk in provider_manager.stream(
                message
            ):

                if chunk is None:
                    continue

                if isinstance(chunk, str):

                    text = chunk

                else:

                    text = getattr(
                        chunk,
                        "text",
                        None,
                    )

                if not text:
                    continue

                print(
                    repr(text),
                    end="",
                    flush=True,
                )

                yield text

            print()

            print(
                "[JARVIS] Text response completed."
            )

        except Exception as error:

            print(
                f"[API ERROR] {error}"
            )

            yield (
                f"\n[JARVIS ERROR: {error}]"
            )

    return StreamingResponse(

        generate(),

        media_type=(
            "text/plain; charset=utf-8"
        ),

        headers={

            "Cache-Control":
                "no-cache, no-transform",

            "X-Accel-Buffering":
                "no",

            "Connection":
                "keep-alive",
        },
    )


# ============================================================
# VOICE STATUS
# ============================================================

@app.get("/voice/status")
def voice_status():

    with voice_lock:

        return {

            "available": voice_available,

            "state": voice_state["state"],

            "message": voice_state["message"],

            "response": voice_state["response"],

            "response_stream":
                voice_state["response_stream"],

            "error": voice_state["error"],

            "sleeping":
                voice_state["sleeping"],

            "awake":
                voice_state["awake"],

            "wake_phrase":
                voice_state["wake_phrase"],

            "sequence":
                voice_state["sequence"],

            "stt": "faster-whisper",

            "tts": "piper",

            "provider":
                provider_manager.get_provider_name(),

            "model":
                provider_manager.get_model(),

            "mode":
                provider_manager.get_mode(),
        }


# ============================================================
# GET WAKE PHRASE
# ============================================================

@app.get("/voice/wake-phrase")
def get_current_wake_phrase():

    with voice_lock:

        return {

            "success": True,

            "wake_phrase":
                voice_state["wake_phrase"],
        }


# ============================================================
# UPDATE WAKE PHRASE
# ============================================================

@app.post("/voice/wake-phrase")
def update_wake_phrase(
    request: WakePhraseRequest,
):

    phrase = request.wake_phrase.strip()

    if not phrase:

        raise HTTPException(
            status_code=400,
            detail="Wake phrase cannot be empty.",
        )

    try:

        saved_phrase = set_wake_phrase(
            phrase
        )

        wake_detector.set_wake_phrase(
            saved_phrase
        )

        with voice_lock:

            voice_state[
                "wake_phrase"
            ] = saved_phrase

        print()
        print("=" * 60)
        print("[WAKE] Wake configuration updated")
        print(
            f"[WAKE] New phrase: '{saved_phrase}'"
        )
        print("=" * 60)

        return {

            "success": True,

            "wake_phrase": saved_phrase,

            "message":
                "Wake configuration updated successfully.",
        }

    except Exception as error:

        print(
            f"[WAKE ERROR] {error}"
        )

        raise HTTPException(
            status_code=500,
            detail=str(error),
        )


# ============================================================
# SLEEP COMMAND
# ============================================================

def is_sleep_command(message):

    if not message:
        return False

    text = message.lower().strip()

    commands = (

        "jarvis sleep",

        "hey jarvis sleep",

        "okay jarvis sleep",

        "ok jarvis sleep",

        "go to sleep jarvis",

        "go sleep jarvis",
    )

    return any(
        command in text
        for command in commands
    )


# ============================================================
# ENTER SLEEP MODE
# ============================================================

def put_jarvis_to_sleep():

    with voice_lock:

        voice_state["state"] = "sleeping"

        voice_state["sleeping"] = True

        voice_state["awake"] = False

        voice_state["response"] = (
            "Going to sleep."
        )

        voice_state["response_stream"] = (
            "Going to sleep."
        )

        voice_state["error"] = None

        voice_state["sequence"] += 1

    print(
        "[JARVIS] Entered sleep mode."
    )


# ============================================================
# TIME-BASED WAKE GREETING
# ============================================================

def get_wake_greeting():

    current_hour = datetime.now().hour

    # --------------------------------------------------------
    # MORNING
    # 05:00 - 11:59
    # --------------------------------------------------------

    if 5 <= current_hour < 12:

        return (
            "Good morning, Sir. "
            "All systems initialized. "
            "What are you planning to do?"
        )

    # --------------------------------------------------------
    # AFTERNOON
    # 12:00 - 16:59
    # --------------------------------------------------------

    if 12 <= current_hour < 17:

        return (
            "Good afternoon, Sir. "
            "All systems initialized. "
            "What are you planning to do?"
        )

    # --------------------------------------------------------
    # EVENING / NIGHT
    # 17:00 - 04:59
    # --------------------------------------------------------

    return (
        "Good evening, Sir. "
        "All systems initialized. "
        "What are you planning to do?"
    )


# ============================================================
# SPEAK WAKE GREETING
# ============================================================

def speak_wake_greeting(greeting):

    if not greeting:
        return

    if not voice_assistant:
        return

    print()
    print(
        f"[WAKE] JARVIS greeting:"
    )
    print(
        f"[WAKE] {greeting}"
    )

    try:

        # ----------------------------------------------------
        # Use the existing VoiceAssistant TTS interface if
        # available.
        # ----------------------------------------------------

        if hasattr(
            voice_assistant,
            "speak"
        ):

            voice_assistant.speak(
                greeting
            )

            return

        # ----------------------------------------------------
        # Compatibility fallback:
        #
        # The VoiceAssistant architecture contains a
        # TextToSpeech object. If speak() is not exposed
        # directly, use its TTS object.
        # ----------------------------------------------------

        if hasattr(
            voice_assistant,
            "tts"
        ):

            tts = voice_assistant.tts

            if hasattr(
                tts,
                "speak"
            ):

                tts.speak(
                    greeting
                )

                return

        # ----------------------------------------------------
        # If neither interface exists, report it instead of
        # silently failing.
        # ----------------------------------------------------

        raise AttributeError(
            "VoiceAssistant does not expose "
            "a compatible TTS speak() method."
        )

    except Exception as error:

        print()
        print(
            "[WAKE TTS ERROR]"
        )
        print(error)

        with voice_lock:

            voice_state["error"] = str(error)


# ============================================================
# WAKE JARVIS
# ============================================================

def wake_jarvis(message):

    # --------------------------------------------------------
    # Wake immediately
    # --------------------------------------------------------

    with voice_lock:

        voice_state["sleeping"] = False

        voice_state["awake"] = True

        voice_state["state"] = "speaking"

        voice_state["message"] = message

        voice_state["response"] = None

        voice_state["response_stream"] = ""

        voice_state["error"] = None

        voice_state["sequence"] += 1

    print()
    print("=" * 60)
    print("[WAKE] JARVIS IS NOW AWAKE")
    print("=" * 60)

    # --------------------------------------------------------
    # Generate time-based greeting
    # --------------------------------------------------------

    greeting = get_wake_greeting()

    # --------------------------------------------------------
    # Update GUI/API state
    # --------------------------------------------------------

    with voice_lock:

        voice_state["response"] = greeting

        voice_state["response_stream"] = greeting

        voice_state["state"] = "speaking"

    # --------------------------------------------------------
    # Speak greeting
    # --------------------------------------------------------

    speak_wake_greeting(
        greeting
    )

    # --------------------------------------------------------
    # Return to listening
    # --------------------------------------------------------

    with voice_lock:

        voice_state["state"] = "listening"

        voice_state["sleeping"] = False

        voice_state["awake"] = True

    print(
        "[WAKE] Greeting completed."
    )

    print(
        "[VOICE] JARVIS is listening for your command."
    )


# ============================================================
# VOICE PROCESS
# ============================================================

@app.post("/voice/process")
def voice_process(
    request: VoiceProcessRequest,
):

    if not voice_available:

        raise HTTPException(
            status_code=503,
            detail="Voice system is unavailable.",
        )

    message = request.message.strip()

    if not message:

        raise HTTPException(
            status_code=400,
            detail="Message cannot be empty.",
        )

    try:

        # ----------------------------------------------------
        # Sleep command
        # ----------------------------------------------------

        if is_sleep_command(message):

            put_jarvis_to_sleep()

            return {

                "success": True,

                "message": message,

                "response": "Going to sleep.",

                "sleeping": True,

                "awake": False,

                "sequence":
                    voice_state["sequence"],
            }

        # ----------------------------------------------------
        # Processing state
        # ----------------------------------------------------

        with voice_lock:

            voice_state["state"] = "thinking"

            voice_state["message"] = message

            voice_state["response"] = ""

            voice_state["response_stream"] = ""

            voice_state["error"] = None

            voice_state["sleeping"] = False

            voice_state["awake"] = True

        print()
        print("=" * 60)
        print("[VOICE API] Processing")
        print(message)
        print("=" * 60)

        # ----------------------------------------------------
        # Process through existing VoiceAssistant
        # ----------------------------------------------------

        response = voice_assistant.process(
            message
        )

        # ----------------------------------------------------
        # Completed
        # ----------------------------------------------------

        with voice_lock:

            voice_state["state"] = "listening"

            voice_state["response"] = response

            voice_state["response_stream"] = (
                response or ""
            )

            voice_state["error"] = None

            voice_state["sleeping"] = False

            voice_state["awake"] = True

            voice_state["sequence"] += 1

        return {

            "success": True,

            "message": message,

            "response": response,

            "provider":
                provider_manager.get_provider_name(),

            "model":
                provider_manager.get_model(),

            "sleeping": False,

            "awake": True,

            "sequence":
                voice_state["sequence"],
        }

    except Exception as error:

        print(
            f"[VOICE API ERROR] {error}"
        )

        with voice_lock:

            voice_state["state"] = "error"

            voice_state["error"] = str(error)

            voice_state["sleeping"] = False

            voice_state["awake"] = True

        raise HTTPException(
            status_code=500,
            detail=str(error),
        )


# ============================================================
# CONTINUOUS VOICE WORKER
# ============================================================

def voice_worker():

    global voice_thread

    print()
    print("=" * 60)
    print("[VOICE] Continuous microphone listener started")
    print("=" * 60)

    try:

        with voice_lock:

            voice_state["state"] = "sleeping"

            voice_state["sleeping"] = True

            voice_state["awake"] = False

            voice_state["error"] = None

        print(
            "[WAKE] Waiting for natural wake intent..."
        )

        # ====================================================
        # MAIN LOOP
        # ====================================================

        while not voice_stop_event.is_set():

            # ------------------------------------------------
            # SLEEPING MODE
            # ------------------------------------------------

            with voice_lock:

                sleeping = voice_state[
                    "sleeping"
                ]

            if sleeping:

                print(
                    "[WAKE] Listening for wake intent..."
                )

                try:

                    heard = (
                        voice_assistant.listen()
                    )

                except Exception as error:

                    print(
                        f"[WAKE ERROR] "
                        f"Listen failed: {error}"
                    )

                    with voice_lock:

                        voice_state["state"] = "error"

                        voice_state["error"] = (
                            str(error)
                        )

                    time.sleep(1)

                    continue

                if voice_stop_event.is_set():
                    break

                if not heard:
                    continue

                heard = heard.strip()

                if not heard:
                    continue

                print(
                    f"[WAKE] Heard: {heard}"
                )

                # ------------------------------------------------
                # DETECT NATURAL WAKE INTENT
                # ------------------------------------------------

                if not wake_detector.detect(
                    heard
                ):

                    print(
                        "[WAKE] No wake intent detected."
                    )

                    continue

                print()
                print("=" * 60)
                print("[WAKE] WAKE INTENT DETECTED")
                print("=" * 60)

                # ------------------------------------------------
                # Remove wake words / intent
                # ------------------------------------------------

                command = (
                    wake_detector.remove_wake_phrase(
                        heard
                    )
                )

                print(
                    f"[WAKE] Remaining command: "
                    f"'{command}'"
                )

                # ------------------------------------------------
                # WAKE JARVIS
                #
                # This now:
                #
                # 1. Changes state to awake
                # 2. Checks current time
                # 3. Gives greeting
                # 4. Speaks through Piper
                # 5. Returns to listening
                # ------------------------------------------------

                wake_jarvis(
                    heard
                )

                print(
                    "[WAKE] JARVIS IS NOW AWAKE."
                )

                # ------------------------------------------------
                # WAKE ONLY
                # ------------------------------------------------

                if not command:

                    print(
                        "[WAKE] Wake intent only."
                    )

                    # The greeting has already been spoken.
                    #
                    # JARVIS remains awake and the next loop
                    # iteration will listen for the command.

                    continue

                # ------------------------------------------------
                # WAKE + COMMAND
                # ------------------------------------------------

                message = command

            # ------------------------------------------------
            # AWAKE MODE
            # ------------------------------------------------

            if voice_stop_event.is_set():
                break

            # ------------------------------------------------
            # Listen for a fresh command if we don't already
            # have one from the wake utterance.
            # ------------------------------------------------

            if not sleeping and not locals().get(
                "message"
            ):

                print(
                    "[VOICE] Waiting for command..."
                )

                try:

                    message = (
                        voice_assistant.listen()
                    )

                except Exception as error:

                    print(
                        "[VOICE ERROR] "
                        f"Command listen failed: {error}"
                    )

                    with voice_lock:

                        voice_state["state"] = "error"

                        voice_state["error"] = (
                            str(error)
                        )

                    continue

                if not message:
                    continue

                message = message.strip()

                if not message:
                    continue

            # ------------------------------------------------
            # SLEEP COMMAND
            # ------------------------------------------------

            if is_sleep_command(
                message
            ):

                print(
                    "[VOICE] Sleep command detected."
                )

                put_jarvis_to_sleep()

                message = None

                continue

            # ------------------------------------------------
            # PROCESS COMMAND
            # ------------------------------------------------

            with voice_lock:

                voice_state["state"] = "thinking"

                voice_state["message"] = message

                voice_state["response"] = ""

                voice_state["response_stream"] = ""

                voice_state["error"] = None

                voice_state["sleeping"] = False

                voice_state["awake"] = True

            print()
            print(
                "[VOICE] Processing command:"
            )
            print(message)

            try:

                response = voice_assistant.process(
                    message
                )

            except Exception as error:

                print(
                    "[VOICE ERROR] "
                    f"Processing failed: {error}"
                )

                with voice_lock:

                    voice_state["state"] = "error"

                    voice_state["error"] = (
                        str(error)
                    )

                message = None

                continue

            # ------------------------------------------------
            # Response complete
            # ------------------------------------------------

            with voice_lock:

                voice_state["state"] = "listening"

                voice_state["response"] = response

                voice_state["response_stream"] = (
                    response or ""
                )

                voice_state["error"] = None

                voice_state["sleeping"] = False

                voice_state["awake"] = True

                voice_state["sequence"] += 1

            print(
                "[VOICE] Response completed."
            )

            # ------------------------------------------------
            # CRITICAL:
            #
            # Reset message so the same command isn't
            # processed again.
            # ------------------------------------------------

            message = None

            time.sleep(0.10)

    except Exception as error:

        print()
        print("=" * 60)
        print("[VOICE FATAL ERROR]")
        print(error)
        print("=" * 60)

        with voice_lock:

            voice_state["state"] = "error"

            voice_state["error"] = str(error)

            voice_state["sleeping"] = True

            voice_state["awake"] = False

    finally:

        try:

            if voice_assistant:

                voice_assistant.stop()

        except Exception:

            pass

        with voice_lock:

            if voice_state["state"] != "error":

                voice_state["state"] = "idle"

            voice_state["sleeping"] = True

            voice_state["awake"] = False

        voice_thread = None

        print(
            "[VOICE] Continuous voice worker stopped."
        )


# ============================================================
# START VOICE
# ============================================================

@app.post("/voice/start")
def start_voice():

    global voice_thread

    if not voice_available:

        raise HTTPException(
            status_code=503,
            detail="Voice system is unavailable.",
        )

    with voice_lock:

        if (
            voice_thread is not None
            and voice_thread.is_alive()
        ):

            return {

                "success": True,

                "state":
                    voice_state["state"],

                "sleeping":
                    voice_state["sleeping"],

                "awake":
                    voice_state["awake"],

                "wake_phrase":
                    voice_state["wake_phrase"],

                "message":
                    "Voice system is already running.",
            }

        voice_stop_event.clear()

        voice_state["state"] = "starting"

        voice_state["message"] = None

        voice_state["response"] = None

        voice_state["response_stream"] = ""

        voice_state["error"] = None

        voice_state["sleeping"] = True

        voice_state["awake"] = False

    voice_thread = threading.Thread(

        target=voice_worker,

        daemon=True,

        name="JARVIS-Voice-Worker",
    )

    voice_thread.start()

    print(
        "[VOICE API] Voice worker launched."
    )

    return {

        "success": True,

        "state": "starting",

        "sleeping": True,

        "awake": False,

        "wake_phrase":
            voice_state["wake_phrase"],

        "message":
            "JARVIS is listening for a wake intent.",

        "provider":
            provider_manager.get_provider_name(),

        "model":
            provider_manager.get_model(),
    }


# ============================================================
# STOP VOICE
# ============================================================

@app.post("/voice/stop")
def stop_voice():

    if not voice_available:

        raise HTTPException(
            status_code=503,
            detail="Voice system is unavailable.",
        )

    print()
    print("=" * 60)
    print("[VOICE API] Stop requested")
    print("=" * 60)

    voice_stop_event.set()

    try:

        voice_assistant.stop()

    except Exception as error:

        print(
            f"[VOICE API] Stop warning: {error}"
        )

    with voice_lock:

        voice_state["state"] = "idle"

        voice_state["sleeping"] = True

        voice_state["awake"] = False

    return {

        "success": True,

        "state": "idle",

        "sleeping": True,

        "awake": False,

        "wake_phrase":
            voice_state["wake_phrase"],

        "message":
            "Microphone stopped. JARVIS remains online.",
    }


# ============================================================
# WAKE ENDPOINT
# ============================================================

@app.post("/voice/wake")
def wake_voice():

    return start_voice()


# ============================================================
# ROOT
# ============================================================

@app.get("/")
def root():

    return {

        "name": "PROJECT JARVIS",

        "status": "online",

        "api": "1.0.0",

        "endpoints": [

            "/health",

            "/provider",

            "/provider/auto",

            "/chat",

            "/voice/status",

            "/voice/process",

            "/voice/start",

            "/voice/stop",

            "/voice/wake",

            "/voice/wake-phrase",
        ],
    }