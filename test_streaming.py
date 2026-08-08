from providers.provider_manager import ProviderManager


def main():

    print("=" * 50)
    print("       JARVIS UNIVERSAL STREAM TEST")
    print("=" * 50)

    manager = ProviderManager()

    print()
    print(
        f"Provider: "
        f"{manager.get_provider_name()}"
    )

    print(
        f"Model: "
        f"{manager.get_provider().get_model()}"
    )

    print()
    print("JARVIS: ", end="", flush=True)

    full_response = ""

    for chunk in manager.stream(
        "Say hello and briefly introduce yourself."
    ):

        if chunk.finished:
            break

        print(
            chunk.text,
            end="",
            flush=True
        )

        full_response += chunk.text

    print()
    print()
    print("=" * 50)
    print("STREAM COMPLETE")
    print("=" * 50)

    print()
    print(
        f"Characters received: "
        f"{len(full_response)}"
    )


if __name__ == "__main__":
    main()