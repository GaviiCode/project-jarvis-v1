import os

from dotenv import load_dotenv
from google import genai

from providers.base_provider import BaseProvider


class GeminiProvider(BaseProvider):

    def __init__(self, model="gemini-flash-latest"):

        load_dotenv()

        api_key = os.getenv("GEMINI_API_KEY")

        if not api_key:
            raise ValueError(
                "GEMINI_API_KEY not found in .env"
            )

        self.client = genai.Client(
            api_key=api_key
        )

        self.model = model

    # ----------------------------
    # Chat
    # ----------------------------

    def chat(self, message: str) -> str:

        try:

            print(
                f"[GEMINI] Model: {self.model}"
            )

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

    # ----------------------------
    # Provider Information
    # ----------------------------

    def get_name(self) -> str:

        return "Gemini"

    # ----------------------------
    # Current Model
    # ----------------------------

    def get_model(self) -> str:

        return self.model

    # ----------------------------
    # Change Model
    # ----------------------------

    def set_model(self, model: str):

        self.model = model

        print(
            f"[GEMINI] Model changed to: "
            f"{self.model}"
        )

    # ----------------------------
    # Available Models
    # ----------------------------

    def list_models(self) -> list:

        configured_model = self.configured_model()

        if configured_model:
            return [configured_model]

        return []

    # ----------------------------
    # Model Validation
    # ----------------------------

    def model_exists(self, model_name: str) -> bool:

        return model_name in self.list_models()

    # ----------------------------
    # Configured Model
    # ----------------------------

    def configured_model(self):

        return self.model