from core.engine import JarvisEngine


def main():
    print("=" * 40)
    print("        PROJECT JARVIS")
    print("=" * 40)

    engine = JarvisEngine()
    engine.start()

    print("\nType 'exit' to quit.\n")

    while True:
        message = input("You > ")

        if message.lower() == "exit":
            print("\n[JARVIS] Shutting down...")
            break

        response = engine.chat(message)
        print(f"Jarvis > {response}")


if __name__ == "__main__":
    main()