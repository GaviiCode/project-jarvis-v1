from __future__ import annotations

import groq
from groq import Groq

from config.groq_keys import NORMAL, SPECIAL, mask_groq_key, pool as shared_pool
from core.streaming.chunk import StreamChunk
from providers.base_provider import BaseProvider


class GroqProvider(BaseProvider):
    """Answers with Groq, moving to the next key when one has run out.

    Every request carries its own key and model, so a chat and a voice
    request running at the same time can't disturb each other.
    """

    # ============================================================
    # INITIALIZATION
    # ============================================================

    def __init__(
        self,
        model="openai/gpt-oss-20b",
        special_model="openai/gpt-oss-120b",
        pool=None,
        make_client=None,
    ):

        self.model = model
        self.special_model = special_model
        self.pool = pool or shared_pool
        self._make_client = make_client or self._groq_client
        self._clients = {}

        if not self.pool.keys():
            print(
                "[GROQ] No API keys in .env, so Groq can't be used yet."
            )

        print(
            "[GROQ] Provider initialized."
        )

    @staticmethod
    def _groq_client(key):
        # Groq's own retries would only delay moving to the next key.
        return Groq(api_key=key, max_retries=0)

    def _client(self, key):
        if key.value not in self._clients:
            self._clients[key.value] = self._make_client(key.value)
        return self._clients[key.value]

    # ============================================================
    # KEYS
    # ============================================================

    def model_for(self, group):
        return self.special_model if group == SPECIAL else self.model

    def _attempts(self, special):
        """Yield (key, model) in the order they should be tried."""

        for group in (SPECIAL, NORMAL) if special else (NORMAL,):
            model = self.model_for(group)
            for key in self.pool.candidates(group, model):
                # Another request may have used it up in the meantime.
                if not self.pool.rest_seconds(key, model):
                    yield key, model

    def _request(self, message, system_prompt, special, **options):
        """Start a request with the first key that works.

        Returns (response, key, model).
        """

        messages = [{"role": "user", "content": str(message).strip()}]

        if system_prompt:
            messages.insert(
                0,
                {"role": "system", "content": str(system_prompt).strip()},
            )

        last_error = None
        failed_model = None

        for key, model in self._attempts(special):

            if model == failed_model:
                continue

            print(f"[GROQ] Using {key} / {model}")

            try:

                response = self._send(
                    self._client(key),
                    model=model,
                    messages=messages,
                    temperature=0.7,
                    **options,
                )

            except Exception as error:

                last_error = error

                status = getattr(error, "status_code", None)

                print(
                    f"[GROQ] {key} failed: "
                    f"{type(error).__name__} {status or ''}"
                )

                if self.pool.report_failure(key, model, error):
                    continue

                # The special model may be gone, or too small for this
                # request. The everyday one can still answer.
                if key.group == SPECIAL and status in (400, 404, 413):
                    failed_model = model
                    continue

                raise

            self._stay_with(key)

            return response, key, model

        if last_error is not None:
            raise last_error

        raise RuntimeError(
            "No Groq API key can be used right now."
        )

    @staticmethod
    def _send(client, **request):

        try:
            return client.chat.completions.create(**request)

        except groq.APITimeoutError:
            raise

        except (groq.APIConnectionError, groq.InternalServerError):
            # A hiccup, not a problem with the key.
            return client.chat.completions.create(**request)

    def _stay_with(self, key):

        try:

            if self.pool.active(key.group) != key:
                self.pool.set_active(key)
                print(f"[GROQ] Continuing with {key}.")

        except OSError as error:
            print(f"[GROQ] Could not remember the active key: {error}")

    def list_key_status(self) -> list[dict]:

        result = []

        for index, key in enumerate(self.pool.keys()):
            rest = self.pool.rest_seconds(key, self.model_for(key.group))
            rejected = rest == float("inf")
            result.append(
                {
                    "index": index,
                    "key": mask_groq_key(key.value),
                    "active": self.pool.active(key.group) == key,
                    "group": key.group,
                    "number": key.number,
                    "resting_seconds": 0 if rejected else round(rest),
                    "rejected": rejected,
                }
            )

        return result

    def _key_at(self, index):
        keys = self.pool.keys()
        if not 0 <= int(index) < len(keys):
            raise ValueError("Groq key index is out of range.")
        return keys[int(index)]

    def add_key(self, key: str, group: str = NORMAL) -> int:
        return self.pool.keys().index(self.pool.add(key, group))

    def select_key(self, index: int) -> int:
        self.pool.set_active(self._key_at(index))
        return int(index)

    def remove_key(self, index: int) -> None:
        self.pool.remove(self._key_at(index))

    # ============================================================
    # NORMAL CHAT
    # ============================================================

    def chat(
        self,
        message: str,
        system_prompt: str = None,
        special: bool = False,
    ) -> str:

        if not message:
            return ""

        response, _, _ = self._request(
            message,
            system_prompt,
            special,
        )

        content = (
            response.choices[0].message.content
            if response.choices
            else None
        )

        return str(content) if content else "Groq returned an empty response."

    # ============================================================
    # UNIVERSAL STREAMING
    # ============================================================

    def stream(
        self,
        message: str,
        system_prompt: str = None,
        special: bool = False,
    ):

        if not message:
            return

        # Keys only change before the answer starts, so it is never
        # repeated or stitched together from two models.
        response_stream, key, model = self._request(
            message,
            system_prompt,
            special,
            stream=True,
        )

        try:

            # ----------------------------------------------------
            # NATIVE DELTA STREAMING
            #
            # IMPORTANT:
            #
            # Do NOT split the text.
            #
            # Groq's streaming deltas already contain the exact
            # whitespace required to reconstruct the response.
            #
            # Example:
            #
            # "I"
            # " can"
            # " answer"
            # " questions"
            #
            # Sending these unchanged preserves the response.
            # ----------------------------------------------------

            for chunk in response_stream:

                if not chunk.choices:
                    continue

                delta = (
                    chunk
                    .choices[0]
                    .delta
                )

                text = getattr(
                    delta,
                    "content",
                    None,
                )

                if not text:
                    continue

                yield StreamChunk(
                    text=text,
                    finished=False,
                    provider=self.get_name(),
                    model=model,
                )

            # ----------------------------------------------------
            # FINAL CHUNK
            # ----------------------------------------------------

            yield StreamChunk(
                text="",
                finished=True,
                provider=self.get_name(),
                model=model,
            )

        except Exception as error:

            self.pool.report_failure(key, model, error)

            print(
                f"[GROQ STREAM ERROR] "
                f"{type(error).__name__}"
            )

            raise

    # ============================================================
    # PROVIDER INFORMATION
    # ============================================================

    def get_name(
        self,
    ) -> str:

        return "Groq"

    # ============================================================
    # CURRENT MODEL
    # ============================================================

    def get_model(
        self,
    ) -> str:

        return self.model

    # ============================================================
    # CHANGE MODEL
    # ============================================================

    def set_model(
        self,
        model: str,
    ):

        if not model:

            raise ValueError(
                "Model name cannot be empty."
            )

        self.model = str(
            model
        ).strip()

        print(
            f"[GROQ] Model changed to: "
            f"{self.model}"
        )

    # ============================================================
    # AVAILABLE MODELS
    # ============================================================

    def list_models(
        self,
    ) -> list:

        try:

            print(
                "[GROQ] Checking available "
                "models..."
            )

            keys = self.pool.candidates(
                NORMAL,
                self.model,
            ) or self.pool.keys()

            if not keys:
                return [
                    self.model
                ]

            models = (
                self._client(
                    keys[0]
                ).models.list()
            )

            result = []

            for model in models:

                model_id = getattr(
                    model,
                    "id",
                    None,
                )

                if not model_id:
                    continue

                result.append(
                    model_id
                )

            result = list(
                dict.fromkeys(
                    result
                )
            )

            print(
                f"[GROQ] Found "
                f"{len(result)} model(s)."
            )

            return result

        except Exception as error:

            print(
                "[GROQ ERROR] "
                f"Failed to list models: "
                f"{error}"
            )

            return [
                self.model
            ]

    # ============================================================
    # MODEL VALIDATION
    # ============================================================

    def model_exists(
        self,
        model_name: str,
    ) -> bool:

        if not model_name:
            return False

        return (
            model_name
            in self.list_models()
        )
