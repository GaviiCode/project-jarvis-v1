from memory.conversation import ConversationMemory


def test_conversation_memory_formats_recent_turns():
    memory = ConversationMemory(max_messages=4)
    memory.add_user_message("My favorite color is blue")
    memory.add_assistant_message("I will remember that for this conversation.")
    memory.add_user_message("What color did I just mention?")
    context = memory.get_context()
    assert "My favorite color is blue" in context
    assert "What color did I just mention?" in context
