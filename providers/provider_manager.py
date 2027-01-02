from __future__ import annotations

from core.config import Config
from core.personality import JarvisPersonality
from config.settings import get_humor_level

from providers.gemini_provider import GeminiProvider
from providers.groq_provider import GroqProvider
from providers.ollama_provider import OllamaProvider
from config.server_mode import SERVER_MODE
from providers.model_manager import ModelManager
from brain.task_router import TASKS, route


class ProviderManager:
    """
    Central AI provider manager for JARVIS.

    Providers:
        - Groq
        - Ollama
        - Gemini

    Default configuration:

        Primary:
            Groq

        Fallback:
            Ollama

        Manual:
            Gemini

    Responsibilities:
        - Provider initialization
        - Primary/fallback routing
        - Manual provider switching
        - Automatic provider mode
        - Normal chat
        - Universal streaming
        - Personality
        - Memory context
        - Provider status
        - Model management
    """

    # ============================================================
    # INITIALIZATION
    # ============================================================

    def __init__(self):

        print()
        print("[PROVIDER] Initializing ProviderManager...")

        # --------------------------------------------------------
        # CONFIG
        # --------------------------------------------------------

        self.config = Config()

        # --------------------------------------------------------
        # PERSONALITY
        # --------------------------------------------------------

        self.personality = JarvisPersonality()

        print(
            f"[PERSONALITY] "
            f"{self.personality.get_name()} personality loaded."
        )

        # --------------------------------------------------------
        # PROVIDER CONFIGURATION
        # --------------------------------------------------------

        self.primary_name = self._get_config(
            "provider",
            "primary",
            "groq",
        )

        self.fallback_name = self._get_config(
            "provider",
            "fallback",
            "ollama",
        )

        self.auto_switch = self._get_config(
            "provider",
            "auto_switch",
            True,
        )

        self.primary_name = str(
            self.primary_name
        ).strip().lower()

        self.fallback_name = str(
            self.fallback_name
        ).strip().lower()

        self.auto_switch = bool(
            self.auto_switch
        )

        # --------------------------------------------------------
        # PROVIDERS
        # --------------------------------------------------------

        print("[PROVIDER] Loading providers...")

        self.providers = {

            "groq": GroqProvider(
                model=self._get_config(
                    "groq",
                    "model",
                    "openai/gpt-oss-20b",
                ),
                special_model=self._get_config(
                    "groq",
                    "special_model",
                    # The name older versions used.
                    self._get_config(
                        "groq",
                        "power_model",
                        "openai/gpt-oss-120b",
                    ),
                ),
            ),

            "ollama": OllamaProvider(
                model=(
                    SERVER_MODE
                    and self._get_config("ollama", "server_model")
                ) or self._get_config(
                    "ollama",
                    "model",
                    "llama3:latest",
                )
            ),

            "gemini": GeminiProvider(
                model=self._get_config(
                    "gemini",
                    "model",
                    "gemini-flash-latest",
                )
            ),
        }

        self.special_tasks = self._get_config(
            "groq",
            "special_tasks",
            TASKS,
        )

        # --------------------------------------------------------
        # VALIDATE CONFIGURATION
        # --------------------------------------------------------

        self._validate_provider_configuration()

        # --------------------------------------------------------
        # PROVIDER REFERENCES
        # --------------------------------------------------------

        self.primary_provider = (
            self.providers[
                self.primary_name
            ]
        )

        self.fallback_provider = (
            self.providers[
                self.fallback_name
            ]
        )

        # --------------------------------------------------------
        # ACTIVE PROVIDER
        # --------------------------------------------------------

        self.active_provider = (
            self.primary_provider
        )

        # --------------------------------------------------------
        # MANUAL MODE
        # --------------------------------------------------------

        self.manual_mode = False

        # --------------------------------------------------------
        # MODEL MANAGER
        # --------------------------------------------------------

        self.model_manager = ModelManager(
            self
        )

        # --------------------------------------------------------
        # STARTUP STATUS
        # --------------------------------------------------------

        self._print_startup_status()

        print(
            "[PROVIDER] ProviderManager ready."
        )

        print()

    # ============================================================
    # CONFIGURATION
    # ============================================================

    def _get_config(
        self,
        section,
        key,
        default=None,
    ):

        try:

            value = self.config.get(
                section,
                key,
            )

            if value is not None:
                return value

        except Exception as error:

            print(
                f"[PROVIDER] Config lookup failed "
                f"for {section}.{key}: {error}"
            )

        return default

    # ============================================================
    # VALIDATION
    # ============================================================

    def _validate_provider_configuration(self):

        if self.primary_name not in self.providers:

            raise ValueError(
                f"Unknown primary provider: "
                f"{self.primary_name}"
            )

        if self.fallback_name not in self.providers:

            raise ValueError(
                f"Unknown fallback provider: "
                f"{self.fallback_name}"
            )

        if self.primary_name == self.fallback_name:

            print(
                "[PROVIDER] Warning: "
                "Primary and fallback providers are identical."
            )

    # ============================================================
    # STARTUP STATUS
    # ============================================================

    def _print_startup_status(self):

        print(
            f"[PROVIDER] Primary: "
            f"{self.primary_name}"
        )

        print(
            f"[PROVIDER] Primary model: "
            f"{self.primary_provider.get_model()}"
        )

        print(
            f"[PROVIDER] Fallback: "
            f"{self.fallback_name}"
        )

        print(
            f"[PROVIDER] Fallback model: "
            f"{self.fallback_provider.get_model()}"
        )

        print(
            "[PROVIDER] Manual providers: "
            "groq, ollama, gemini"
        )

        print(
            f"[PROVIDER] Auto switch: "
            f"{self.auto_switch}"
        )

        print(
            "[PROVIDER] Mode: auto"
        )

    # ============================================================
    # PERSONALITY
    # ============================================================

    def get_personality(self):

        return self.personality

    def get_personality_name(self):

        return self.personality.get_name()

    def get_personality_prompt(self):

        return self.personality.get_system_prompt()

    # ============================================================
    # SYSTEM PROMPT
    # ============================================================

    def build_system_prompt(
        self,
        memory_context=None,
    ):

        system_prompt = (
            self.personality.get_system_prompt()
        )

        humor = get_humor_level()
        if humor <= 20:
            humor_instruction = (
                "Humor setting: deadpan. Stay direct and professional; "
                "do not add jokes unless the user asks for humor."
            )
        elif humor <= 50:
            humor_instruction = (
                "Humor setting: light. Add occasional subtle wit when it "
                "fits naturally, but prioritize clarity."
            )
        elif humor <= 80:
            humor_instruction = (
                "Humor setting: playful. Be noticeably witty and warm in "
                "casual conversation, while staying useful and concise."
            )
        else:
            humor_instruction = (
                "Humor setting: high. Use clever, tasteful humor and playful "
                "phrasing when appropriate. Never let jokes obscure the answer."
            )

        system_prompt += "\n\n" + humor_instruction

        if memory_context:

            memory_context = str(
                memory_context
            ).strip()

            if memory_context:

                system_prompt += (
                    "\n\n"
                    "==============================\n"
                    "USER MEMORY CONTEXT\n"
                    "==============================\n\n"

                    "The following information was stored "
                    "from previous interactions with the user.\n\n"

                    f"{memory_context}\n\n"

                    "==============================\n"
                    "MEMORY INSTRUCTIONS\n"
                    "==============================\n\n"

                    "Use the stored information as background "
                    "knowledge when relevant.\n\n"

                    "Do not blindly list stored information.\n\n"

                    "Do not mention the internal memory system "
                    "or memory context to the user.\n\n"

                    "Only use memories relevant to the current "
                    "request.\n\n"

                    "Answer naturally as JARVIS.\n"
                )

        system_prompt += (
            "\n\n" + self.personality.get_response_length()
        )

        return system_prompt

    # ============================================================
    # PROVIDER INFORMATION
    # ============================================================

    def get_provider(self):

        return self.active_provider

    def get_provider_name(self):

        return self.active_provider.get_name()

    def get_model(self):

        return self.active_provider.get_model()

    def list_providers(self):

        return list(
            self.providers.keys()
        )

    def get_mode(self):

        if self.manual_mode:
            return "manual"

        return "auto"

    # ============================================================
    # PROVIDER LOOKUP
    # ============================================================

    def get_provider_by_name(
        self,
        provider_name,
    ):

        if provider_name is None:

            raise ValueError(
                "Provider name cannot be None."
            )

        provider_name = str(
            provider_name
        ).strip().lower()

        if not provider_name:

            raise ValueError(
                "Provider name cannot be empty."
            )

        if provider_name not in self.providers:

            raise ValueError(
                f"Unknown provider: "
                f"{provider_name}"
            )

        return self.providers[
            provider_name
        ]

    # ============================================================
    # MANUAL PROVIDER SWITCH
    # ============================================================

    def set_provider(
        self,
        provider_name,
    ):

        provider = self.get_provider_by_name(
            provider_name
        )

        self.active_provider = provider

        self.manual_mode = True

        print(
            f"[PROVIDER] Manual mode -> "
            f"{provider.get_name()}"
        )

        print(
            f"[PROVIDER] Model -> "
            f"{provider.get_model()}"
        )

        return provider

    # ============================================================
    # AUTOMATIC MODE
    # ============================================================

    def enable_auto_mode(self):

        self.manual_mode = False

        self.active_provider = (
            self.primary_provider
        )

        print(
            "[PROVIDER] Automatic mode enabled."
        )

        print(
            f"[PROVIDER] Primary -> "
            f"{self.primary_name} / "
            f"{self.primary_provider.get_model()}"
        )

        print(
            f"[PROVIDER] Fallback -> "
            f"{self.fallback_name} / "
            f"{self.fallback_provider.get_model()}"
        )

        return self.active_provider

    # ============================================================
    # INTERNAL SWITCHING
    # ============================================================

    def switch_to_primary(self):

        if (
            self.active_provider
            is not self.primary_provider
        ):

            print(
                "[PROVIDER] Switching -> "
                f"{self.primary_name}"
            )

        self.active_provider = (
            self.primary_provider
        )

    def switch_to_fallback(self):

        if (
            self.active_provider
            is not self.fallback_provider
        ):

            print(
                "[PROVIDER] Switching -> "
                f"{self.fallback_name}"
            )

        self.active_provider = (
            self.fallback_provider
        )

    def _options(self, provider, task):
        """Special tasks use Groq's special keys; others have none."""

        if task is None or provider is not self.providers["groq"]:
            return {}

        print(f"[PROVIDER] Special task: {task}")

        return {"special": True}

    # ============================================================
    # NORMAL CHAT
    # ============================================================

    def chat(
        self,
        message,
        memory_context=None,
    ):

        if message is None:

            raise ValueError(
                "Message cannot be None."
            )

        message = str(
            message
        ).strip()

        if not message:
            return ""

        message, task = route(
            message,
            self.special_tasks,
        )

        system_prompt = (
            self.build_system_prompt(
                memory_context=memory_context
            )
        )

        # --------------------------------------------------------
        # MANUAL MODE
        # --------------------------------------------------------

        if self.manual_mode:

            provider = (
                self.active_provider
            )

            print(
                "[PROVIDER] Chat -> "
                f"{provider.get_name()} / "
                f"{provider.get_model()}"
            )

            return provider.chat(
                message,
                system_prompt=system_prompt,
                **self._options(provider, task),
            )

        # --------------------------------------------------------
        # AUTO MODE
        # --------------------------------------------------------

        self.switch_to_primary()

        provider = (
            self.active_provider
        )

        print(
            "[PROVIDER] Chat -> "
            f"{provider.get_name()} / "
            f"{provider.get_model()}"
        )

        try:

            return provider.chat(
                message,
                system_prompt=system_prompt,
                **self._options(provider, task),
            )

        except Exception as primary_error:

            print(
                "[PROVIDER] Primary failed:"
                f" {primary_error}"
            )

        # --------------------------------------------------------
        # FALLBACK
        # --------------------------------------------------------

        if not self.auto_switch:

            raise RuntimeError(
                "Primary provider failed and "
                "automatic switching is disabled."
            )

        self.switch_to_fallback()

        provider = (
            self.active_provider
        )

        print(
            "[PROVIDER] Fallback chat -> "
            f"{provider.get_name()} / "
            f"{provider.get_model()}"
        )

        try:

            return provider.chat(
                message,
                system_prompt=system_prompt,
                **self._options(provider, task),
            )

        except Exception as fallback_error:

            print(
                "[PROVIDER] Fallback failed:"
                f" {fallback_error}"
            )

            raise RuntimeError(
                "No AI providers are available."
            ) from fallback_error

    def ask_quietly(
        self,
        message,
        system_prompt,
    ):
        """
        A background request. Unlike chat(), it has no personality and
        never changes the active provider, so it can't disturb a
        conversation that is going on.
        """

        if self.manual_mode:
            return self.active_provider.chat(
                message,
                system_prompt=system_prompt,
            )

        try:
            return self.primary_provider.chat(
                message,
                system_prompt=system_prompt,
            )

        except Exception:
            if not self.auto_switch:
                raise

        return self.fallback_provider.chat(
            message,
            system_prompt=system_prompt,
        )

    # ============================================================
    # UNIVERSAL STREAMING
    # ============================================================

    def stream(
        self,
        message,
        memory_context=None,
    ):

        if message is None:

            raise ValueError(
                "Message cannot be None."
            )

        message = str(
            message
        ).strip()

        if not message:
            return

        message, task = route(
            message,
            self.special_tasks,
        )

        system_prompt = (
            self.build_system_prompt(
                memory_context=memory_context
            )
        )

        # --------------------------------------------------------
        # MANUAL MODE
        # --------------------------------------------------------

        if self.manual_mode:

            provider = (
                self.active_provider
            )

            print(
                "[PROVIDER] Streaming -> "
                f"{provider.get_name()} / "
                f"{provider.get_model()}"
            )

            try:

                for chunk in provider.stream(
                    message,
                    system_prompt=system_prompt,
                    **self._options(provider, task),
                ):

                    yield chunk

                return

            except Exception as error:

                print(
                    "[PROVIDER] Manual streaming failed:"
                    f" {error}"
                )

                raise

        # --------------------------------------------------------
        # AUTO MODE
        # --------------------------------------------------------

        self.switch_to_primary()

        provider = (
            self.active_provider
        )

        print(
            "[PROVIDER] Streaming -> "
            f"{provider.get_name()} / "
            f"{provider.get_model()}"
        )

        try:

            for chunk in provider.stream(
                message,
                system_prompt=system_prompt,
                **self._options(provider, task),
            ):

                yield chunk

            return

        except Exception as primary_error:

            print(
                "[PROVIDER] Primary streaming failed:"
                f" {primary_error}"
            )

        # --------------------------------------------------------
        # FALLBACK
        # --------------------------------------------------------

        if not self.auto_switch:

            raise RuntimeError(
                "Primary streaming failed and "
                "automatic switching is disabled."
            )

        self.switch_to_fallback()

        provider = (
            self.active_provider
        )

        print(
            "[PROVIDER] Fallback streaming -> "
            f"{provider.get_name()} / "
            f"{provider.get_model()}"
        )

        try:

            for chunk in provider.stream(
                message,
                system_prompt=system_prompt,
                **self._options(provider, task),
            ):

                yield chunk

            return

        except Exception as fallback_error:

            print(
                "[PROVIDER] Fallback streaming failed:"
                f" {fallback_error}"
            )

            raise RuntimeError(
                "No AI providers are available."
            ) from fallback_error

    # ============================================================
    # STATUS
    # ============================================================

    def get_groq_keys(self):
        provider = self.providers.get("groq")
        if provider is None:
            raise ValueError("Groq provider is not available.")
        return provider.list_key_status()

    def add_groq_key(self, key: str, group: str = "normal"):
        provider = self.providers["groq"]
        return provider.add_key(key, group)

    def select_groq_key(self, index: int):
        provider = self.providers["groq"]
        return provider.select_key(index)

    def remove_groq_key(self, index: int):
        provider = self.providers["groq"]
        return provider.remove_key(index)

    def get_status(self):

        return {
            "provider":
                self.get_provider_name(),

            "model":
                self.get_model(),

            "mode":
                self.get_mode(),

            "manual_mode":
                self.manual_mode,

            "auto_switch":
                self.auto_switch,

            "primary":
                self.primary_name,

            "fallback":
                self.fallback_name,

            "primary_model":
                self.primary_provider.get_model(),

            "fallback_model":
                self.fallback_provider.get_model(),

            "providers":
                self.list_providers(),

            "available_providers":
                self.list_providers(),

            "personality":
                self.get_personality_name(),
        }

    # ============================================================
    # MODEL MANAGEMENT
    # ============================================================

    def set_model(
        self,
        provider_name,
        model_name,
    ):

        if not provider_name:

            raise ValueError(
                "Provider name cannot be empty."
            )

        if not model_name:

            raise ValueError(
                "Model name cannot be empty."
            )

        provider_name = str(
            provider_name
        ).strip().lower()

        model_name = str(
            model_name
        ).strip()

        provider = self.get_provider_by_name(
            provider_name
        )

        provider.set_model(
            model_name
        )

        print(
            "[PROVIDER] "
            f"{provider_name} model -> "
            f"{model_name}"
        )

        return provider

    # ============================================================
    # LIST MODELS
    # ============================================================

    def list_models(
        self,
        provider_name=None,
    ):

        if provider_name is not None:

            provider = (
                self.get_provider_by_name(
                    provider_name
                )
            )

            return provider.list_models()

        result = {}

        for name, provider in (
            self.providers.items()
        ):

            try:

                result[name] = (
                    provider.list_models()
                )

            except Exception as error:

                print(
                    f"[PROVIDER] Failed to list "
                    f"{name} models: {error}"
                )

                result[name] = []

        return result

    # ============================================================
    # MODEL VALIDATION
    # ============================================================

    def model_exists(
        self,
        provider_name,
        model_name,
    ):

        if not provider_name:
            return False

        if not model_name:
            return False

        provider_name = str(
            provider_name
        ).strip().lower()

        if provider_name not in self.providers:
            return False

        return self.providers[
            provider_name
        ].model_exists(
            model_name
        )
