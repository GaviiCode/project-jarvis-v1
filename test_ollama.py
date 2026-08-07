from providers.ollama_provider import OllamaProvider

provider = OllamaProvider()

print(provider.get_name())
print(provider.chat("Say hello in one sentence."))