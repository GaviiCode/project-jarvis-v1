import threading
import time

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from providers.provider_manager import ProviderManager
from voice.voice_assistant import VoiceAssistant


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
# SHARED PROVIDER MANAGER
# ============================================================

provider_manager = ProviderManager()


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

    "sequence": 0,
}


voice_lock = threading.Lock()

voice_thread = None

voice_stop_event = threading.Event()


# ============================================================
# LIVE RESPONSE CALLBACK
# ============================================================

def handle_voice_response_chunk(
    chunk,
):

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

        # This tells the GUI that JARVIS is actively
        # producing the response.
        voice_state["state"] = "speaking"

        voice_state["error"] = None

        voice_state["sleeping"] = False


# ============================================================
# SHARED VOICE ASSISTANT
# ============================================================

print()
print("=" * 60)
print("[VOICE] Initializing shared JARVIS voice system...")
print("=" * 60)

try:

    voice_assistant = VoiceAssistant(
        provider_manager=provider_manager,
        response_callback=handle_voice_response_chunk,
    )

    voice_available = True

    print()
    print(
        "[VOICE] Shared voice system ready."
    )

except Exception as e:

    voice_assistant = None

    voice_available = False

    print()
    print(
        "[VOICE] Voice system unavailable:"
    )
    print(str(e))

print()


# ============================================================
# REQUEST MODELS
# ============================================================

class ChatRequest(BaseModel):

    message: str


class VoiceProcessRequest(BaseModel):

    message: str


class ProviderRequest(BaseModel):

    provider: str


# ============================================================
# HEALTH
# ============================================================

@app.get("/health")
def health():

    status = provider_manager.get_status()

    return {
        "status": "online",

        "provider": status["provider"],

        "model": status["model"],

        "mode": status["mode"],

        "primary": status["primary"],

        "fallback": status["fallback"],

        "providers": status["available_providers"],

        "voice": voice_available,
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
def set_provider(
    request: ProviderRequest,
):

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

    except ValueError as e:

        raise HTTPException(
            status_code=400,
            detail=str(e),
        )

    except Exception as e:

        print(
            f"[API] Provider switch error: {e}"
        )

        raise HTTPException(
            status_code=500,
            detail=str(e),
        )


# ============================================================
# AUTO MODE
# ============================================================

@app.post("/provider/auto")
def enable_auto_mode():

    try:

        provider = (
            provider_manager.enable_auto_mode()
        )

        return {
            "success": True,

            "provider": provider.get_name(),

            "model": provider.get_model(),

            "mode": "auto",

            "primary": provider_manager.primary_name,

            "fallback": provider_manager.fallback_name,
        }

    except Exception as e:

        print(
            f"[API] Auto mode error: {e}"
        )

        raise HTTPException(
            status_code=500,
            detail=str(e),
        )


# ============================================================
# TEXT CHAT STREAMING
# ============================================================

@app.post("/chat")
def chat(
    request: ChatRequest,
):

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

                if isinstance(
                    chunk,
                    str,
                ):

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

        except Exception as e:

            print(
                f"[API ERROR] {e}"
            )

            yield (
                f"\n[JARVIS ERROR: {e}]"
            )

    return StreamingResponse(
        generate(),
        media_type="text/plain; charset=utf-8",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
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

            "response_stream": (
                voice_state["response_stream"]
            ),

            "error": voice_state["error"],

            "sleeping": voice_state["sleeping"],

            "sequence": voice_state["sequence"],

            "stt": "faster-whisper",

            "tts": "piper",

            "provider": (
                provider_manager.get_provider_name()
            ),

            "model": (
                provider_manager.get_model()
            ),

            "mode": (
                provider_manager.get_mode()
            ),
        }


# ============================================================
# SLEEP COMMAND
# ============================================================

def is_sleep_command(
    message: str,
) -> bool:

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
        # SLEEP
        # ----------------------------------------------------

        if is_sleep_command(message):

            voice_stop_event.set()

            voice_assistant.stop()

            with voice_lock:

                voice_state["sequence"] += 1

                voice_state["state"] = "idle"

                voice_state["sleeping"] = True

                voice_state["message"] = message

                voice_state["response"] = (
                    "Going to sleep."
                )

                voice_state["response_stream"] = (
                    "Going to sleep."
                )

                voice_state["error"] = None

            return {
                "success": True,
                "message": message,
                "response": "Going to sleep.",
                "provider": (
                    provider_manager.get_provider_name()
                ),
                "model": (
                    provider_manager.get_model()
                ),
                "sleeping": True,
                "sequence": (
                    voice_state["sequence"]
                ),
            }

        # ----------------------------------------------------
        # NORMAL PROCESS
        # ----------------------------------------------------

        with voice_lock:

            voice_state["state"] = "thinking"

            voice_state["message"] = message

            voice_state["response"] = ""

            voice_state["response_stream"] = ""

            voice_state["error"] = None

            voice_state["sleeping"] = False

        print()
        print("=" * 60)
        print(
            "[VOICE API] Processing:"
        )
        print(message)
        print("=" * 60)

        response = voice_assistant.process(
            message
        )

        # `process()` only returns after the complete
        # TTS queue has finished.
        with voice_lock:

            voice_state["state"] = "listening"

            voice_state["response"] = (
                response
            )

            voice_state["response_stream"] = (
                response or ""
            )

            voice_state["error"] = None

            voice_state["sleeping"] = False

            voice_state["sequence"] += 1

        return {
            "success": True,

            "message": message,

            "response": response,

            "provider": (
                provider_manager.get_provider_name()
            ),

            "model": (
                provider_manager.get_model()
            ),

            "sleeping": False,

            "sequence": (
                voice_state["sequence"]
            ),
        }

    except Exception as e:

        print()
        print(
            f"[VOICE API ERROR] {e}"
        )

        with voice_lock:

            voice_state["state"] = "error"

            voice_state["error"] = str(e)

            voice_state["sleeping"] = False

        raise HTTPException(
            status_code=500,
            detail=str(e),
        )


# ============================================================
# CONTINUOUS VOICE WORKER
# ============================================================

def voice_worker():

    global voice_thread

    print()
    print("=" * 60)
    print(
        "[VOICE API] Continuous microphone listening started"
    )
    print("=" * 60)

    try:

        while not voice_stop_event.is_set():

            # ------------------------------------------------
            # LISTENING
            # ------------------------------------------------

            with voice_lock:

                voice_state["state"] = "listening"

                voice_state["sleeping"] = False

                voice_state["error"] = None

            print()
            print(
                "[VOICE API] Waiting for speech..."
            )

            # ------------------------------------------------
            # LISTEN
            # ------------------------------------------------

            message = (
                voice_assistant.listen()
            )

            if voice_stop_event.is_set():

                break

            if not message:

                continue

            message = message.strip()

            if not message:

                continue

            # ------------------------------------------------
            # PUBLISH TRANSCRIPTION IMMEDIATELY
            # ------------------------------------------------

            with voice_lock:

                voice_state["state"] = "thinking"

                voice_state["message"] = message

                voice_state["response"] = ""

                voice_state["response_stream"] = ""

                voice_state["error"] = None

                voice_state["sleeping"] = False

            print()
            print(
                f"[VOICE API] Transcribed: {message}"
            )

            # ------------------------------------------------
            # SLEEP COMMAND
            # ------------------------------------------------

            if is_sleep_command(message):

                print(
                    "[VOICE API] Sleep command detected."
                )

                try:

                    voice_assistant.stop()

                except Exception:

                    pass

                with voice_lock:

                    voice_state["sequence"] += 1

                    voice_state["state"] = "idle"

                    voice_state["sleeping"] = True

                    voice_state["message"] = message

                    voice_state["response"] = (
                        "Going to sleep."
                    )

                    voice_state["response_stream"] = (
                        "Going to sleep."
                    )

                    voice_state["error"] = None

                break

            # ------------------------------------------------
            # PROCESS
            # ------------------------------------------------

            try:

                response = (
                    voice_assistant.process(
                        message
                    )
                )

            except Exception as e:

                print()
                print(
                    f"[VOICE API] Processing error: {e}"
                )

                with voice_lock:

                    voice_state["state"] = "error"

                    voice_state["error"] = str(e)

                    voice_state["sleeping"] = False

                continue

            # ------------------------------------------------
            # FINALIZE
            # ------------------------------------------------

            with voice_lock:

                voice_state["state"] = "listening"

                voice_state["response"] = (
                    response
                )

                voice_state["response_stream"] = (
                    response or ""
                )

                voice_state["error"] = None

                voice_state["sleeping"] = False

                voice_state["sequence"] += 1

            print()
            print(
                "[VOICE API] Response fully spoken."
            )

            # Very small cooldown.
            time.sleep(0.10)

    except Exception as e:

        print()
        print("=" * 60)
        print("[VOICE API ERROR]")
        print(str(e))
        print("=" * 60)

        with voice_lock:

            voice_state["state"] = "error"

            voice_state["error"] = str(e)

            voice_state["sleeping"] = True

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

        voice_thread = None

        print()
        print(
            "[VOICE API] Continuous voice worker stopped."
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

            voice_state["sleeping"] = False

            return {
                "success": True,

                "state": "listening",

                "sleeping": False,

                "message": (
                    "Voice system is already listening."
                ),

                "provider": (
                    provider_manager.get_provider_name()
                ),

                "model": (
                    provider_manager.get_model()
                ),
            }

        voice_stop_event.clear()

        voice_state["state"] = "starting"

        voice_state["message"] = None

        voice_state["response"] = None

        voice_state["response_stream"] = ""

        voice_state["error"] = None

        voice_state["sleeping"] = False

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

        "sleeping": False,

        "provider": (
            provider_manager.get_provider_name()
        ),

        "model": (
            provider_manager.get_model()
        ),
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
    print(
        "=" * 60
    )
    print(
        "[VOICE API] Microphone stop requested"
    )
    print(
        "=" * 60
    )

    voice_stop_event.set()

    try:

        voice_assistant.stop()

    except Exception as e:

        print(
            f"[VOICE API] Stop warning: {e}"
        )

    with voice_lock:

        voice_state["state"] = "idle"

        voice_state["sleeping"] = True

    return {
        "success": True,

        "state": "idle",

        "sleeping": True,

        "message": (
            "Microphone sleeping. "
            "JARVIS remains online."
        ),
    }


# ============================================================
# WAKE VOICE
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
        ],
    }