"""Optional provider connectivity check. Importing this module makes no request."""
import os


def main():
    """Make one explicit test request, without reading keys from source code."""
    key = os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY")
    if not key:
        raise SystemExit("Set GOOGLE_API_KEY or GEMINI_API_KEY before this manual connectivity check.")
    from google import genai

    with genai.Client(api_key=key) as client:
        response = client.models.generate_content(
            model=os.environ.get("GEMINI_MODEL", "gemini-3.1-flash-lite"),
            contents="Hello! Give me a one-sentence fun fact.",
        )
    print(response.text)


if __name__ == "__main__":
    main()
