from __future__ import annotations

import gc
from pathlib import Path

from faster_whisper import WhisperModel


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MODEL_DIRECTORY = PROJECT_ROOT / "models" / "stt"

# base runs while April sleeps and speaks. small.en understands commands when
# Groq is unavailable; without it April uses base for that too.
MODEL_SIZE = "base"
BACKUP_MODEL_SIZE = "small.en"


def load_model(model_size: str, local_files_only: bool) -> WhisperModel:
    return WhisperModel(
        model_size,
        device="cpu",
        compute_type="int8",
        download_root=str(MODEL_DIRECTORY),
        local_files_only=local_files_only,
    )


def install(model_size: str) -> bool:
    print()
    print(f"Model: {model_size}")

    # First, try to reuse the existing model without internet access.
    print("[CHECK] Looking for a usable cached model offline...")

    try:
        model = load_model(model_size, local_files_only=True)
        del model
        gc.collect()

        print("[OK] Existing Faster-Whisper model is valid.")
        print("[OK] Reusing cached model. No download required.")
        return True

    except Exception as offline_error:
        print("[INFO] Offline model validation failed.")
        print(f"[INFO] Reason: {type(offline_error).__name__}: {offline_error}")
        print("[DOWNLOAD] Attempting to obtain the official model...")
        print()

    # Download only when offline loading fails.
    try:
        model = load_model(model_size, local_files_only=False)
        del model
        gc.collect()

        print()
        print("[CHECK] Verifying the downloaded model offline...")

        model = load_model(model_size, local_files_only=True)
        del model
        gc.collect()

        print("[OK] Faster-Whisper model downloaded and verified.")
        return True

    except Exception as error:
        print()
        print(f"[FAIL] Faster-Whisper setup failed: {type(error).__name__}: {error}")
        return False


def main() -> int:
    MODEL_DIRECTORY.mkdir(parents=True, exist_ok=True)

    print("=" * 64)
    print("APRIL - FASTER-WHISPER MODEL INSTALLER")
    print("=" * 64)
    print(f"Cache directory: {MODEL_DIRECTORY}")

    if not install(MODEL_SIZE):
        return 1

    if not install(BACKUP_MODEL_SIZE):
        print("[WARN] April will use the base model when Groq is unavailable.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
