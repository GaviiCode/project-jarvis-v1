from __future__ import annotations

from pathlib import Path

from faster_whisper import WhisperModel


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MODEL_DIRECTORY = PROJECT_ROOT / "models" / "stt"
MODEL_SIZE = "base"


def main() -> int:
    MODEL_DIRECTORY.mkdir(parents=True, exist_ok=True)

    print("=" * 64)
    print("APRIL - FASTER-WHISPER MODEL INSTALLER")
    print("=" * 64)
    print(f"Model: {MODEL_SIZE}")
    print(f"Download/cache directory: {MODEL_DIRECTORY}")
    print("The first installation requires an internet connection.")
    print()

    # Use the same public loader and model settings as April's runtime.
    # This downloads the official CTranslate2 model and verifies that it loads.
    model = WhisperModel(
        MODEL_SIZE,
        device="cpu",
        compute_type="int8",
        download_root=str(MODEL_DIRECTORY),
        local_files_only=False,
    )

    del model
    print()
    print("[OK] Faster-Whisper model downloaded and loaded successfully.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
