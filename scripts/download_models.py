from __future__ import annotations

import gc
from pathlib import Path

from faster_whisper import WhisperModel


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MODEL_DIRECTORY = PROJECT_ROOT / "models" / "stt"
MODEL_SIZE = "base"


def load_model(local_files_only: bool) -> WhisperModel:
    return WhisperModel(
        MODEL_SIZE,
        device="cpu",
        compute_type="int8",
        download_root=str(MODEL_DIRECTORY),
        local_files_only=local_files_only,
    )


def main() -> int:
    MODEL_DIRECTORY.mkdir(parents=True, exist_ok=True)

    print("=" * 64)
    print("APRIL - FASTER-WHISPER MODEL INSTALLER")
    print("=" * 64)
    print(f"Model: {MODEL_SIZE}")
    print(f"Cache directory: {MODEL_DIRECTORY}")
    print()

    # First, try to reuse the existing model without internet access.
    print("[CHECK] Looking for a usable cached model offline...")

    try:
        model = load_model(local_files_only=True)
        del model
        gc.collect()

        print("[OK] Existing Faster-Whisper model is valid.")
        print("[OK] Reusing cached model. No download required.")
        return 0

    except Exception as offline_error:
        print("[INFO] Offline model validation failed.")
        print(f"[INFO] Reason: {type(offline_error).__name__}: {offline_error}")
        print("[DOWNLOAD] Attempting to obtain the official model...")
        print()

    # Download only when offline loading fails.
    try:
        model = load_model(local_files_only=False)
        del model
        gc.collect()

        print()
        print("[CHECK] Verifying the downloaded model offline...")

        model = load_model(local_files_only=True)
        del model
        gc.collect()

        print("[OK] Faster-Whisper model downloaded and verified.")
        return 0

    except Exception as error:
        print()
        print(f"[FAIL] Faster-Whisper setup failed: {type(error).__name__}: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
