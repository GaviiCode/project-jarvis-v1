from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from providers.provider_manager import ProviderManager


# ==================================================
# JARVIS API
# ==================================================

app = FastAPI(
    title="JARVIS API",
    version="1.0.0",
)


# ==================================================
# CORS
# ==================================================

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:8080",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ==================================================
# PROVIDER MANAGER
# ==================================================

provider_manager = ProviderManager()


# ==================================================
# REQUEST MODELS
# ==================================================

class ChatRequest(BaseModel):
    message: str


class ProviderRequest(BaseModel):
    provider: str


# ==================================================
# HEALTH CHECK
# ==================================================

@app.get("/health")
def health():

    status = provider_manager.get_status()

    return {
        "status": "online",
        "provider": status["provider"],
        "model": status["model"],
        "mode": status["mode"],
        "providers": status["available_providers"],
    }


# ==================================================
# PROVIDER STATUS
# ==================================================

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


# ==================================================
# MANUAL PROVIDER SWITCH
# ==================================================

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


# ==================================================
# ENABLE AUTOMATIC MODE
# ==================================================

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


# ==================================================
# STREAMING CHAT
# ==================================================

@app.post("/chat")
def chat(request: ChatRequest):

    if not request.message.strip():

        return {
            "error": "Message cannot be empty."
        }

    def generate():

        try:

            for chunk in provider_manager.stream(
                request.message
            ):

                if chunk is None:
                    continue

                text = getattr(
                    chunk,
                    "text",
                    None
                )

                if text:
                    yield text

        except Exception as e:

            print(
                f"[API ERROR] {e}"
            )

            yield (
                f"\n[JARVIS ERROR: {e}]"
            )

    return StreamingResponse(
        generate(),
        media_type="text/plain",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )