from commands.memory_commands import MemoryCommands
from memory import personal
from commands.provider_commands import ProviderCommands
from commands.model_commands import ModelCommands
from automation.web_commands import handle_web_action, is_web_action


class CommandRouter:
    """
    Central command router for JARVIS.

    Responsibilities:

        - Route memory commands
        - Route provider commands
        - Route model commands
        - Route MCP/tool commands
        - Handle AI-powered memory summaries

    Normal chat is NOT handled here.
    """

    def __init__(
        self,
        provider_manager,
        mcp_registry=None,
    ):

        self.provider_manager = (
            provider_manager
        )

        self.mcp_registry = (
            mcp_registry
        )

        self.memory_commands = (
            MemoryCommands()
        )

        self.provider_commands = (
            ProviderCommands(
                provider_manager
            )
        )

        self.model_commands = (
            ModelCommands(
                provider_manager.model_manager
            )
        )

    # ============================================================
    # MAIN PROCESSOR
    # ============================================================

    def process(
        self,
        intent,
    ):

        if intent is None:

            return False, None

        result = self.process_memory(
            intent
        )

        if result is not None:
            return result

        result = self.process_provider(
            intent
        )

        if result is not None:
            return result

        result = self.process_model(
            intent
        )

        if result is not None:
            return result

        result = self.process_mcp(
            intent
        )

        if result is not None:
            return result

        return False, None

    # ============================================================
    # MEMORY
    # ============================================================

    def process_memory(
        self,
        intent,
    ):

        if intent.intent == (
            "memory_summary"
        ):

            return self.handle_memory_summary(
                intent
            )

        handled, response = (
            self.memory_commands.process(
                intent
            )
        )

        if handled:

            return True, response

        return None

    def handle_memory_summary(
        self,
        intent,
    ):

        message = (
            intent.entities.get(
                "message",
                "What do you know about me?",
            )
        )

        memory_context = (
            self.memory_commands.get_context(
                message
            )
        )

        memory_context = "\n\n".join(
            part
            for part in (
                memory_context,
                personal.context(message, everything=True),
            )
            if part
        )

        response = (
            self.provider_manager.chat(
                message,
                memory_context=memory_context,
            )
        )

        return True, response

    def get_memory_context(
        self,
        message,
    ):

        if not message:

            return None

        try:

            return (
                self.memory_commands.get_context(
                    message
                )
            )

        except Exception as error:

            print(
                "[COMMAND] Memory context failed: "
                f"{error}"
            )

            return None

    # ============================================================
    # PROVIDER
    # ============================================================

    def process_provider(
        self,
        intent,
    ):

        if intent.intent == (
            "switch_provider"
        ):

            provider = (
                intent.entities.get(
                    "provider"
                )
            )

            if not provider:

                return (
                    True,
                    "Please specify which provider "
                    "you want me to use.",
                )

            return (
                True,
                self.provider_commands.switch_provider(
                    provider
                ),
            )

        if intent.intent == (
            "current_provider"
        ):

            return (
                True,
                self.provider_commands.current_provider(),
            )

        if intent.intent == (
            "list_providers"
        ):

            return (
                True,
                self.provider_commands.list_providers(),
            )

        if intent.intent == (
            "auto_provider"
        ):

            return (
                True,
                self.provider_commands.enable_auto_mode(),
            )

        return None

    # ============================================================
    # MODEL
    # ============================================================

    def process_model(
        self,
        intent,
    ):

        if intent.intent == (
            "current_model"
        ):

            return (
                True,
                self.model_commands.current_model(),
            )

        if intent.intent == (
            "list_models"
        ):

            return (
                True,
                self.model_commands.list_all_models(),
            )

        if intent.intent == (
            "switch_model"
        ):

            model = (
                intent.entities.get(
                    "model"
                )
            )

            if not model:

                return (
                    True,
                    "Please specify which model "
                    "you want me to use.",
                )

            return (
                True,
                self.model_commands.switch_model(
                    model
                ),
            )

        return None

    # ============================================================
    # MCP
    # ============================================================

    def process_mcp(
        self,
        intent,
    ):
        """
        Convert an MCP intent into an MCP execution request.

        Actual asynchronous execution is performed by JarvisEngine.
        """

        if intent.intent != (
            "mcp_tool"
        ):

            return None

        if self.mcp_registry is None:

            return (
                True,
                "[MCP] MCP tool system is not initialized.",
            )

        server_name = (
            intent.entities.get(
                "server"
            )
        )

        tool_name = (
            intent.entities.get(
                "tool"
            )
        )

        arguments = (
            intent.entities.get(
                "arguments",
                {}
            )
        )

        if not server_name:

            return (
                True,
                "[MCP] No MCP server was specified.",
            )

        if not tool_name:

            return (
                True,
                "[MCP] No MCP tool was specified.",
            )

        if arguments is None:

            arguments = {}

        if not isinstance(
            arguments,
            dict,
        ):

            return (
                True,
                "[MCP] Tool arguments must be a dictionary.",
            )

        # Websites open in the browser window JARVIS controls. This also works
        # for automatic voice wake, where a browser page is not allowed to
        # create a new tab without a user gesture.
        if is_web_action(server_name, tool_name):
            return (
                True,
                handle_web_action(tool_name, arguments),
            )

        try:

            registered_tool = (
                self.mcp_registry.get_tool(
                    server_name,
                    tool_name,
                )
            )

        except KeyError:

            return (
                True,
                f"[MCP] Tool not found: "
                f"{server_name}.{tool_name}",
            )

        return (
            True,
            {
                "type": "mcp_tool_call",
                "server": (
                    registered_tool.server_name
                ),
                "tool": (
                    registered_tool.name
                ),
                "arguments": arguments,
            },
        )
