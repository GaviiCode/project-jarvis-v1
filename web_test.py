from web.web_manager import WebManager


def main():

    print()
    print("==============================")
    print("       JARVIS WEB TEST")
    print("==============================")
    print()

    web = WebManager()

    if not web.is_ready():

        print("[WEB TEST] Web system unavailable.")
        return

    results = web.search(
        "latest AI news",
        max_results=5,
    )

    print()
    print(web.format_results(results))
    print()

    if results:

        print("[WEB TEST] Opening first result...")

        page = web.open_url(
            results[0].url
        )

        content = page.get(
            "content",
            "",
        )

        print()
        print(
            content[:3000]
        )

    print()
    print("[WEB TEST] COMPLETE.")


if __name__ == "__main__":
    main()