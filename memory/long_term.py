import json
from pathlib import Path


class LongTermMemory:

    def __init__(self):
        self.memory_file = Path(__file__).parent / "memory.json"
        self.memory = self.load()

    # ------------------------
    # Load / Save
    # ------------------------

    def load(self):

        try:
            with open(self.memory_file, "r") as file:
                data = json.load(file)

        except:
            data = {}

        # Required sections

        data.setdefault("memory", {})
        data.setdefault("facts", [])
        data.setdefault("project", {})

        return data

    def save(self):

        with open(self.memory_file, "w") as file:
            json.dump(self.memory, file, indent=4)

    # ------------------------
    # Structured Memory
    # ------------------------

    def remember(self, key, value):

        self.memory["memory"][key] = value
        self.save()

    def recall(self, key):

        return self.memory["memory"].get(key)

    def get_memories(self):

        return self.memory["memory"]

    # ------------------------
    # Fact Memory
    # ------------------------

    def remember_fact(self, fact):

        if fact not in self.memory["facts"]:
            self.memory["facts"].append(fact)
            self.save()

    def get_facts(self):

        return self.memory["facts"]

    # ------------------------
    # Memory Summary
    # ------------------------

    def summary(self):

        return {
            "project": self.get_project(),
            "memory": self.get_memories(),
            "facts": self.get_facts()
        }
    def get_project(self):

      return self.memory["project"]


    def get_project_info(self):

      return self.get_project()
    # ------------------------

    def get_all(self):

        return self.memory