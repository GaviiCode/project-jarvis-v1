import json
from pathlib import Path


class Config:
    def __init__(self):
        config_path = Path("data/config.json")

        with open(config_path, "r") as file:
            self.data = json.load(file)

        print("[CONFIG] Configuration loaded.")

    def get(self, key):
        return self.data.get(key)