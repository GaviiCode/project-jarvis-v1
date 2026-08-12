import sounddevice as sd


class MicrophoneManager:
    """
    Manages JARVIS microphone selection.

    Default behavior:
        Uses the operating system's default input device.

    Manual behavior:
        Uses a selected microphone by name.
    """

    SYSTEM_DEFAULT = "system_default"

    def __init__(self, selected_device=None):
        self.selected_device = selected_device or self.SYSTEM_DEFAULT

    def list_microphones(self):
        """Return available input devices."""
        devices = sd.query_devices()
        microphones = []

        for index, device in enumerate(devices):
            if device["max_input_channels"] > 0:
                microphones.append({
                    "index": index,
                    "name": device["name"],
                    "hostapi": device["hostapi"],
                    "channels": device["max_input_channels"],
                })

        return microphones

    def get_system_default(self):
        """Return the current Windows/system default input device."""
        default_input = sd.default.device[0]

        if default_input is None or default_input < 0:
            return None

        devices = sd.query_devices()

        return {
            "index": default_input,
            "name": devices[default_input]["name"],
            "hostapi": devices[default_input]["hostapi"],
            "channels": devices[default_input]["max_input_channels"],
        }

    def find_device_by_name(self, name):
        """Find the best current device matching a microphone name."""
        for microphone in self.list_microphones():
            if microphone["name"].lower() == name.lower():
                return microphone

        return None

    def get_active_microphone(self):
        """
        Resolve the microphone JARVIS should currently use.

        If System Default is selected, use the OS default.

        If a manually selected microphone is unavailable,
        fall back to the OS default.
        """

        if self.selected_device == self.SYSTEM_DEFAULT:
            return self.get_system_default()

        microphone = self.find_device_by_name(self.selected_device)

        if microphone is not None:
            return microphone

        print(
            f"[MIC] '{self.selected_device}' is unavailable. "
            "Falling back to system default."
        )

        return self.get_system_default()

    def set_microphone(self, name):
        """Select System Default or a specific microphone."""
        if not name:
            self.selected_device = self.SYSTEM_DEFAULT
        else:
            self.selected_device = name

    def get_selected_microphone(self):
        """Return the configured microphone selection."""
        return self.selected_device