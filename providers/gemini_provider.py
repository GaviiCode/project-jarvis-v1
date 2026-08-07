import os

from dotenv import load_dotenv
from google import genai

from providers.base_provider import BaseProvider


class GeminiProvider(BaseProvider):

    def __init__(self):
        load_dotenv()

        api_key = os.getenv("GEMINI_API_KEY")

        if not api_key:
            raise ValueError("GEMINI_API_KEY not found in .env")

        self.client = genai.Client(api_key=api_key)

        # Latest Flash alias
        self.model = "gemini-flash-latest"

    def chat(self, message: str) -> str:
        try:
            print(f"[GEMINI] Model: {self.model}")

            response = self.client.models.generate_content(
                model=self.model,
                contents=message,
            )

            if response.text:
                return response.text

            return "Gemini returned an empty response."

        except Exception as e:
            print(f"[GEMINI ERROR] {e}")
            raise

    def get_name(self) -> str:
        return "Gemini"