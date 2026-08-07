from core.engine import JarvisEngine
from ui.app import start_ui


def main():

    print("=" * 40)
    print("        PROJECT JARVIS")
    print("=" * 40)

    engine = JarvisEngine()

    engine.start()

    start_ui(engine)


if __name__ == "__main__":
    main()