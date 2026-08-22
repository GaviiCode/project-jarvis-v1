from brain.intent_parser import IntentParser


def show(parser, message):
    print("\n" + "=" * 70)
    print(f"INPUT: {message}")

    intent = parser.parse(message)

    print(f"INTENT: {intent.intent}")
    print(f"ENTITIES: {intent.entities}")
    print(f"CONFIDENCE: {intent.confidence}")

    return intent


def main():
    parser = IntentParser()

    print("\n")
    print("=" * 70)
    print(" JARVIS INTENT PARSER TEST SUITE")
    print("=" * 70)

    # ============================================================
    # MEMORY
    # ============================================================

    print("\n\n[ MEMORY ]")

    show(
        parser,
        "remember that my favorite color is black",
    )

    show(
        parser,
        "forget my favorite color",
    )

    show(
        parser,
        "who am i",
    )

    show(
        parser,
        "what do you know about me",
    )

    show(
        parser,
        "what is my name",
    )

    # ============================================================
    # PROVIDER
    # ============================================================

    print("\n\n[ PROVIDER ]")

    show(
        parser,
        "current provider",
    )

    show(
        parser,
        "list providers",
    )

    show(
        parser,
        "switch to gemini",
    )

    show(
        parser,
        "use ollama",
    )

    show(
        parser,
        "enable auto mode",
    )

    # ============================================================
    # MODEL
    # ============================================================

    print("\n\n[ MODEL ]")

    show(
        parser,
        "current model",
    )

    show(
        parser,
        "list models",
    )

    show(
        parser,
        "use model llama3",
    )

    show(
        parser,
        "switch model to gemini-flash-latest",
    )

    # ============================================================
    # SPOTIFY SEARCH
    # ============================================================

    print("\n\n[ SPOTIFY SEARCH ]")

    show(
        parser,
        "search spotify for Brown Munde",
    )

    show(
        parser,
        "search spotify Brown Munde",
    )

    show(
        parser,
        "find Brown Munde on spotify",
    )

    # ============================================================
    # SPOTIFY PLAY
    # ============================================================

    print("\n\n[ SPOTIFY PLAY ]")

    show(
        parser,
        "play Brown Munde",
    )

    show(
        parser,
        "play Brown Munde on spotify",
    )

    show(
        parser,
        "play the song Brown Munde",
    )

    # ============================================================
    # SPOTIFY PLAYBACK
    # ============================================================

    print("\n\n[ SPOTIFY PLAYBACK ]")

    show(
        parser,
        "what's playing",
    )

    show(
        parser,
        "pause",
    )

    show(
        parser,
        "resume",
    )

    show(
        parser,
        "next song",
    )

    show(
        parser,
        "previous song",
    )

    # ============================================================
    # SPOTIFY QUEUE
    # ============================================================

    print("\n\n[ SPOTIFY QUEUE ]")

    show(
        parser,
        "add Brown Munde to queue",
    )

    show(
        parser,
        "queue Brown Munde",
    )

    show(
        parser,
        "show my spotify queue",
    )

    # ============================================================
    # SPOTIFY VOLUME
    # ============================================================

    print("\n\n[ SPOTIFY VOLUME ]")

    show(
        parser,
        "set volume to 50",
    )

    show(
        parser,
        "spotify volume 75",
    )

    show(
        parser,
        "volume up",
    )

    show(
        parser,
        "volume down",
    )

    # ============================================================
    # SPOTIFY LIBRARY
    # ============================================================

    print("\n\n[ SPOTIFY LIBRARY ]")

    show(
        parser,
        "show my spotify playlists",
    )

    show(
        parser,
        "show recently played",
    )

    show(
        parser,
        "show my liked songs",
    )

    show(
        parser,
        "what are my top spotify songs",
    )

    show(
        parser,
        "what are my top spotify artists",
    )

    show(
        parser,
        "show spotify devices",
    )

    # ============================================================
    # GMAIL
    # ============================================================

    print("\n\n[ GMAIL ]")

    show(
        parser,
        "check my email",
    )

    show(
        parser,
        "check my inbox",
    )

    show(
        parser,
        "show unread emails",
    )

    show(
        parser,
        "what's in my inbox",
    )

    show(
        parser,
        "latest email",
    )

    show(
        parser,
        "search gmail for amazon",
    )

    show(
        parser,
        "find emails from discord",
    )

    show(
        parser,
        "find emails about midjourney",
    )

    show(
        parser,
        "search amazon in gmail",
    )

    # ============================================================
    # GMAIL TODAY
    # ============================================================

    print("\n\n[ GMAIL TODAY ]")

    show(
        parser,
        "how many emails did I get today",
    )

    show(
        parser,
        "how many emails have I received today",
    )

    show(
        parser,
        "how many emails came today",
    )

    show(
        parser,
        "show emails from today",
    )

    # ============================================================
    # GMAIL READ
    # ============================================================

    print("\n\n[ GMAIL READ ]")

    show(
        parser,
        "read email 18c123abc",
    )

    show(
        parser,
        "open email 18c123abc",
    )

    # ============================================================
    # GMAIL MODIFY
    # ============================================================

    print("\n\n[ GMAIL MODIFY ]")

    show(
        parser,
        "mark email 18c123abc as read",
    )

    show(
        parser,
        "mark email 18c123abc as unread",
    )

    # ============================================================
    # GMAIL SEND / DRAFT
    # ============================================================

    print("\n\n[ GMAIL COMPOSE ]")

    show(
        parser,
        "send an email",
    )

    show(
        parser,
        "draft an email",
    )

    # ============================================================
    # GMAIL DELETE
    # ============================================================

    print("\n\n[ GMAIL DELETE ]")

    show(
        parser,
        "delete email 18c123abc",
    )

    # ============================================================
    # NORMAL CHAT
    # ============================================================

    print("\n\n[ CHAT ]")

    show(
        parser,
        "hello Jarvis",
    )

    show(
        parser,
        "what is the capital of India",
    )

    show(
        parser,
        "tell me a joke",
    )

    # ============================================================
    # EMPTY
    # ============================================================

    print("\n\n[ EMPTY ]")

    show(
        parser,
        "",
    )

    # ============================================================
    # FINISHED
    # ============================================================

    print("\n")
    print("=" * 70)
    print(" ALL PARSER TESTS COMPLETED")
    print("=" * 70)
    print()


if __name__ == "__main__":
    main()