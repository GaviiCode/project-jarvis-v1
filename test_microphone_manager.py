from voice.microphone import MicrophoneManager


mic = MicrophoneManager()

print("\n=== JARVIS MICROPHONES ===")

print("\nAvailable microphones:")

for device in mic.list_microphones():
    print(
        f"[{device['index']}] "
        f"{device['name']} "
        f"({device['channels']} channel(s))"
    )

print("\nSystem default:")

default = mic.get_system_default()

if default:
    print(f"[{default['index']}] {default['name']}")
else:
    print("No system default microphone detected.")

print("\nJARVIS active microphone:")

active = mic.get_active_microphone()

if active:
    print(f"[{active['index']}] {active['name']}")
else:
    print("No microphone available.")