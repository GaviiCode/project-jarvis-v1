import re

from fastapi import FastAPI, HTTPException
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
            print(
                f"[JARVIS] Message: {message}"
            )
            print("=" * 60)

            provider_name = (
                provider_manager.get_provider_name()
            )

            model_name = (
                provider_manager.get_model()
            )

            mode = (
                provider_manager.get_mode()
            )

            print(
                f"[JARVIS] Provider: "
                f"{provider_name}"
            )

            print(
                f"[JARVIS] Model: "
                f"{model_name}"
            )

            print(
                f"[JARVIS] Mode: "
                f"{mode}"
            )

            # ====================================================
            # DIRECT UNIVERSAL STREAM
            #
            # DO NOT split, trim, strip, or reconstruct chunks.
            #
            # The providers already produce the correct text.
            # ====================================================

            for chunk in provider_manager.stream(
                message
            ):

                if chunk is None:
                    continue

                # StreamChunk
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
                # IMPORTANT:
                #
                # Do NOT use:
                #
                # text.strip()
                # text.split()
                # re.findall()
                # " ".join(...)
                #
                # because whitespace is meaningful in streaming.
                # ------------------------------------------------

                print(
                    repr(text),
                    end="",
                    flush=True,
                )

                yield text

            print()
            print("=" * 60)

            print(
                "[JARVIS] Response completed"
            )

            print(
                f"[JARVIS] Active provider: "
                f"{provider_manager.get_provider_name()}"
            )

            print(
                f"[JARVIS] Active model: "
                f"{provider_manager.get_model()}"
            )

            print("=" * 60)

        except Exception as e:

            print()
            print("=" * 60)
            print("[API ERROR]")
            print(str(e))
            print("=" * 60)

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