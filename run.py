import time

from core.engine import JarvisEngine
from ui.app import start_ui


def main():
    total_start = time.perf_counter()

    print("=" * 40)
    print("        PROJECT JARVIS")
    print("=" * 40)

    print("[STARTUP] Creating JARVIS Engine...")
    start = time.perf_counter()

    engine = JarvisEngine()

    print(f"[STARTUP] Engine object created in {time.perf_counter() - start:.2f}s")

    print("[STARTUP] Starting JARVIS Engine...")
    start = time.perf_counter()

    engine.start()

    print(f"[STARTUP] Engine started in {time.perf_counter() - start:.2f}s")

    print("[STARTUP] Starting GUI...")
    start = time.perf_counter()

    start_ui(engine)

    print(f"[STARTUP] GUI started in {time.perf_counter() - start:.2f}s")

    print(f"[STARTUP] Total startup time: {time.perf_counter() - total_start:.2f}s")


if __name__ == "__main__":
    main()