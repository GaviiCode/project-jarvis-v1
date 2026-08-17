from brain.intent_parser import IntentParser


def main():

    parser = IntentParser()

    tests = [
        "what's playing",
        "what's playing on Spotify",
        "pause Spotify",
        "resume the music",
        "skip this song",
        "previous song",
        "show my Spotify queue",
        "show my Spotify devices",
        "what did I recently listen to",
        "show my liked songs",
        "show my Spotify playlists",
        "what are my top Spotify songs",
        "what are my top Spotify artists",

        "who am I",
        "what is my name",
        "current model",
        "current provider",

        "hello Jarvis",
    ]

    for message in tests:

        intent = parser.parse(message)

        print()
        print("=" * 60)
        print(f"INPUT:    {message}")
        print(f"INTENT:   {intent.intent}")
        print(f"ENTITIES: {intent.entities}")
        print(f"CONFIDENCE:{intent.confidence}")


if __name__ == "__main__":
    main()