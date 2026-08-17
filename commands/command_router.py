from commands.memory_commands import MemoryCommands
from commands.provider_commands import ProviderCommands
from commands.model_commands import ModelCommands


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

    The caller should use:

        provider_manager.chat(...)
        provider_manager.stream(...)

    for normal AI generation.
    """

    # ============================================================
    # INITIALIZATION
    # ============================================================

    def __init__(
        self,
        provider_manager,
        mcp_registry=None,
    ):

        self.provider_manager = provider_manager

        # --------------------------------------------------------
        # MCP
        #
        # Optional so the existing JARVIS system keeps working
        # even if MCP has not been initialized yet.
        # --------------------------------------------------------

        self.mcp_registry = mcp_registry

        # --------------------------------------------------------
        # Memory
        # --------------------------------------------------------

        self.memory_commands = MemoryCommands()

        # --------------------------------------------------------
        # Provider
        # --------------------------------------------------------

        self.provider_commands = ProviderCommands(
            provider_manager
        )

        # --------------------------------------------------------
        # Model
        # --------------------------------------------------------

        self.model_commands = ModelCommands(
            provider_manager.model_manager
        )

    # ============================================================
    # MAIN PROCESSOR
    # ============================================================

    def process(self, intent):

        if intent is None:
            return False, None

        # ========================================================
        # MEMORY
        # ========================================================

        result = self.process_memory(
            intent
        )

        if result is not None:
            return result

        # ========================================================
        # PROVIDER
        # ========================================================

        result = self.process_provider(
            intent
        )

        if result is not None:
            return result

        # ========================================================
        # MODEL
        # ========================================================

        result = self.process_model(
            intent
        )

        if result is not None:
            return result

        # ========================================================
        # MCP
        # ========================================================

        result = self.process_mcp(
            intent
        )

        if result is not None:
            return result

        # ========================================================
        # NOT A COMMAND
        # ========================================================

        return False, None

    # ============================================================
    # MEMORY PROCESSING
    # ============================================================

    def process_memory(self, intent):

        # --------------------------------------------------------
        # MEMORY SUMMARY
        # --------------------------------------------------------

        if intent.intent == "memory_summary":

            return self.handle_memory_summary(
                intent
            )

        # --------------------------------------------------------
        # NORMAL MEMORY COMMANDS
        #
        # remember
        # forget
        # recall
        # --------------------------------------------------------

        handled, response = (
            self.memory_commands.process(
                intent
            )
        )

        if handled:
            return True, response

        return None

    # ============================================================
    # MEMORY SUMMARY
    # ============================================================

    def handle_memory_summary(self, intent):

        message = intent.entities.get(
            "message",
            "What do you know about me?"
        )

        # --------------------------------------------------------
        # Build complete/relevant memory context.
        # --------------------------------------------------------

        memory_context = (
            self.memory_commands.get_context(
                message
            )
        )

        # --------------------------------------------------------
        # Ask the AI to interpret the memory.
        # --------------------------------------------------------

        response = (
            self.provider_manager.chat(
                message,
                memory_context=memory_context
            )
        )

        return True, response

    # ============================================================
    # MEMORY CONTEXT FOR NORMAL CHAT
    # ============================================================

    def get_memory_context(
        self,
        message
    ):
        """
        Build memory context for normal AI conversations.
        """

        if not message:
            return None

        try:

            context = (
                self.memory_commands.get_context(
                    message
                )
            )

            return context

        except Exception as error:

            print(
                f"[COMMAND] Memory context failed: "
                f"{error}"
            )

            return None

    # ============================================================
    # PROVIDER PROCESSING
    # ============================================================

    def process_provider(self, intent):

        # --------------------------------------------------------
        # SWITCH PROVIDER
        # --------------------------------------------------------

        if intent.intent == "switch_provider":

            provider = (
                intent.entities.get(
                    "provider"
                )
            )

            if not provider:

                return (
                    True,
                    "Please specify which provider "
                    "you want me to use."
                )

            return (
                True,
                self.provider_commands.switch_provider(
                    provider
                )
            )

        # --------------------------------------------------------
        # CURRENT PROVIDER
        # --------------------------------------------------------

        if intent.intent == "current_provider":

            return (
                True,
                self.provider_commands.current_provider()
            )

        # --------------------------------------------------------
        # LIST PROVIDERS
        # --------------------------------------------------------

        if intent.intent == "list_providers":

            return (
                True,
                self.provider_commands.list_providers()
            )

        # --------------------------------------------------------
        # AUTO PROVIDER MODE
        # --------------------------------------------------------

        if intent.intent == "auto_provider":

            return (
                True,
                self.provider_commands.enable_auto_mode()
            )

        return None

    # ============================================================
    # MODEL PROCESSING
    # ============================================================

    def process_model(self, intent):

        # --------------------------------------------------------
        # CURRENT MODEL
        # --------------------------------------------------------

        if intent.intent == "current_model":

            return (
                True,
                self.model_commands.current_model()
            )

        # --------------------------------------------------------
        # LIST MODELS
        # --------------------------------------------------------

        if intent.intent == "list_models":

            return (
                True,
                self.model_commands.list_all_models()
            )

        # --------------------------------------------------------
        # SWITCH MODEL
        # --------------------------------------------------------

        if intent.intent == "switch_model":

            model = (
                intent.entities.get(
                    "model"
                )
            )

            if not model:

                return (
                    True,
                    "Please specify which model "
                    "you want me to use."
                )

            return (
                True,
                self.model_commands.switch_model(
                    model
                )
            )

        return None

    # ============================================================
    # MCP PROCESSING
    # ============================================================

    def process_mcp(self, intent):
        """
        Route MCP-related intents.

        MCP tool execution is asynchronous, while the existing
        CommandRouter is synchronous.

        Therefore this method does NOT directly execute MCP tools.

        Instead, it detects MCP intents and returns the MCP request
        information to the caller.

        Expected intent structure:

            intent.intent == "mcp_tool"

            intent.entities = {
                "server": "spotify",
                "tool": "getNowPlaying",
                "arguments": {}
            }

        The caller can then execute the tool asynchronously through
        MCPToolRegistry.
        """

        if intent.intent != "mcp_tool":
            return None

        # --------------------------------------------------------
        # MCP registry availability
        # --------------------------------------------------------

        if self.mcp_registry is None:

            return (
                True,
                "[MCP] MCP tool system is not initialized."
            )

        # --------------------------------------------------------
        # Extract MCP information
        # --------------------------------------------------------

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

        # --------------------------------------------------------
        # Validate server
        # --------------------------------------------------------

        if not server_name:

            return (
                True,
                "[MCP] No MCP server was specified."
            )

        # --------------------------------------------------------
        # Validate tool
        # --------------------------------------------------------

        if not tool_name:

            return (
                True,
                "[MCP] No MCP tool was specified."
            )

        # --------------------------------------------------------
        # Validate arguments
        # --------------------------------------------------------

        if arguments is None:
            arguments = {}

        if not isinstance(
            arguments,
            dict
        ):

            return (
                True,
                "[MCP] Tool arguments must be a dictionary."
            )

        # --------------------------------------------------------
        # Verify that the tool exists.
        #
        # IMPORTANT:
        #
        # We only verify here.
        #
        # Actual execution happens asynchronously outside this
        # synchronous router.
        # --------------------------------------------------------

        try:

            registered_tool = (
                self.mcp_registry.get_tool(
                    server_name,
                    tool_name
                )
            )

        except KeyError as error:

            return (
                True,
                f"[MCP] Tool not found: "
                f"{server_name}.{tool_name}"
            )

        # --------------------------------------------------------
        # Return an MCP execution request.
        #
        # The second value is intentionally a dictionary rather
        # than a normal string.
        #
        # This allows the engine/API layer to recognize that an
        # MCP tool needs to be executed.
        # --------------------------------------------------------

        return (
            True,
            {
                "type": "mcp_tool_call",
                "server": registered_tool.server_name,
                "tool": registered_tool.name,
                "arguments": arguments,
            }
        )