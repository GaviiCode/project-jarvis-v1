import re
import time

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from providers.provider_manager import ProviderManager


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
# REQUEST MODELS
# ============================================================

class ChatRequest(BaseModel):
    message: str


class ProviderRequest(BaseModel):
    provider: str


# ============================================================
# HEALTH CHECK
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

    provider = provider_manager.set_provider(
        request.provider
    )

    return {
        "success": True,
        "provider": provider.get_name(),
        "model": provider.get_model(),
        "mode": "manual",
    }


# ============================================================
# ENABLE AUTOMATIC MODE
# ============================================================

@app.post("/provider/auto")
def enable_auto_mode():

    provider = provider_manager.enable_auto_mode()

    return {
        "success": True,
        "provider": provider.get_name(),
        "model": provider.get_model(),
        "mode": "auto",
        "primary": provider_manager.primary_name,
        "fallback": provider_manager.fallback_name,
    }


# ============================================================
# MICRO STREAMING
# ============================================================

def micro_stream(text: str):
    """
    Break large provider chunks into smaller pieces.

    Gemini may return several words or an entire sentence
    in one streaming chunk.

    Ollama may already return smaller chunks.

    This function makes both providers behave more
    consistently in the JARVIS GUI.
    """

    if not text:
        return

    # --------------------------------------------------------
    # Split text into words while preserving whitespace.
    # --------------------------------------------------------

    pieces = re.findall(
        r"\S+\s*",
        text,
    )

    for piece in pieces:

        if not piece:
            continue

        yield piece

        # ----------------------------------------------------
        # Small visual pacing delay.
        #
        # 0.015 = fast
        # 0.025 = medium
        # 0.040 = slower
        #
        # Start with 0.015.
        # ----------------------------------------------------

        time.sleep(0.22)


# ============================================================
# STREAMING CHAT
# ============================================================

@app.post("/chat")
def chat(request: ChatRequest):

    message = request.message.strip()

    if not message:

        return {
            "success": False,
            "error": "Message cannot be empty.",
        }

    def generate():

        try:

            print()
            print("=" * 60)
            print("[JARVIS] New request")
            print(f"[JARVIS] Message: {message}")
            print("=" * 60)

            # ------------------------------------------------
            # GET UNIVERSAL STREAM FROM PROVIDER MANAGER
            # ------------------------------------------------

            for chunk in provider_manager.stream(message):

                if chunk is None:
                    continue

                # ------------------------------------------------
                # UNIVERSAL STREAMCHUNK
                # ------------------------------------------------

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

                # ------------------------------------------------
                # MICRO STREAM
                #
                # Convert large Gemini/Ollama chunks into
                # smaller word-sized pieces.
                # ------------------------------------------------

                for piece in micro_stream(text):

                    print(
                        piece,
                        end="",
                        flush=True,
                    )

                    yield piece

            print()
            print("=" * 60)
            print("[JARVIS] Response completed")
            print("=" * 60)

        except Exception as e:

            print()
            print("=" * 60)
            print("[API ERROR]")
            print(str(e))
            print("=" * 60)

            yield f"\n[JARVIS ERROR: {e}]"

    # ========================================================
    # STREAMING RESPONSE
    # ========================================================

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
        ],
    }