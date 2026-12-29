import json
import re
from pathlib import Path

from config.gmail_accounts import _config_root

# Memories from before they moved to the user's folder. Personal, so git ignores
# this file, and it is missing in a fresh copy of the project.
STARTING_FILE = Path(__file__).parent / "memory.json"


def user_file() -> Path:
    return _config_root() / "memory.json"


class LongTermMemory:
    """
    Persistent long-term memory system for JARVIS.

    Memory is divided into three categories:

        memory:
            Structured user information.

        facts:
            Free-form facts about the user.

        project:
            Information about Project JARVIS and its configuration.

    This class is responsible only for storing, retrieving,
    searching, and deleting memory.

    It does NOT generate AI responses.
    """

    # ============================================================
    # INITIALIZATION
    # ============================================================

    def __init__(self):

        self.memory_file = user_file()

        self.memory = self.load()

    # ============================================================
    # LOAD / SAVE
    # ============================================================

    def load(self):
        """
        Load memory.json from the user's folder, or the project's
        own copy as long as nothing was saved yet.

        If the file does not exist or contains invalid JSON,
        a clean memory structure is created.
        """

        try:

            with open(
                self.memory_file
                if self.memory_file.exists()
                else STARTING_FILE,
                "r",
                encoding="utf-8"
            ) as file:

                data = json.load(file)

                if not isinstance(data, dict):

                    data = {}

        except (
            FileNotFoundError,
            json.JSONDecodeError,
            OSError
        ):

            data = {}

        # --------------------------------------------------------
        # Guarantee required sections
        # --------------------------------------------------------

        if not isinstance(
            data.get("memory"),
            dict
        ):

            data["memory"] = {}

        if not isinstance(
            data.get("facts"),
            list
        ):

            data["facts"] = []

        if not isinstance(
            data.get("project"),
            dict
        ):

            data["project"] = {}

        return data

    # ------------------------------------------------------------

    def save(self):
        """
        Persist the current memory to memory.json.
        """

        self.memory_file.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        with open(
            self.memory_file,
            "w",
            encoding="utf-8"
        ) as file:

            json.dump(
                self.memory,
                file,
                indent=4,
                ensure_ascii=False
            )

    # ============================================================
    # TEXT NORMALIZATION
    # ============================================================

    @staticmethod
    def normalize(text):
        """
        Normalize text for searching/comparison.

        Example:

            "Favourite Colour?"
                ↓
            "favourite colour"
        """

        text = str(
            text
        ).strip().lower()

        text = re.sub(
            r"[^\w\s]",
            " ",
            text
        )

        text = re.sub(
            r"\s+",
            " ",
            text
        )

        return text.strip()

    # ============================================================
    # STRUCTURED USER MEMORY
    # ============================================================

    def remember(
        self,
        key,
        value
    ):
        """
        Store structured user information.

        Example:

            remember(
                "favourite colour",
                "blue"
            )
        """

        key = str(
            key
        ).strip()

        value = str(
            value
        ).strip()

        if not key or not value:

            return False

        self.memory["memory"][key] = value

        self.save()

        return True

    # ------------------------------------------------------------

    def recall(
        self,
        key
    ):
        """
        Retrieve a structured memory by exact key.
        """

        key = str(
            key
        ).strip()

        if not key:

            return None

        # --------------------------------------------------------
        # Exact lookup first
        # --------------------------------------------------------

        if key in self.memory["memory"]:

            return self.memory["memory"][key]

        # --------------------------------------------------------
        # Normalized lookup
        # --------------------------------------------------------

        normalized_key = self.normalize(
            key
        )

        for stored_key, value in (
            self.memory["memory"].items()
        ):

            if (
                self.normalize(stored_key)
                == normalized_key
            ):

                return value

        return None

    # ------------------------------------------------------------

    def get_memories(self):

        return self.memory["memory"]

    # ============================================================
    # STRUCTURED MEMORY DELETION
    # ============================================================

    def forget(
        self,
        key
    ):
        """
        Delete a structured memory.

        Supports normalized key matching.
        """

        key = str(
            key
        ).strip()

        if not key:

            return False

        # --------------------------------------------------------
        # Exact match
        # --------------------------------------------------------

        if key in self.memory["memory"]:

            del self.memory["memory"][key]

            self.save()

            return True

        # --------------------------------------------------------
        # Normalized match
        # --------------------------------------------------------

        normalized_key = self.normalize(
            key
        )

        for stored_key in list(
            self.memory["memory"].keys()
        ):

            if (
                self.normalize(stored_key)
                == normalized_key
            ):

                del self.memory["memory"][
                    stored_key
                ]

                self.save()

                return True

        return False

    # ============================================================
    # FACT MEMORY
    # ============================================================

    def remember_fact(
        self,
        fact
    ):
        """
        Store a free-form fact.

        Duplicate facts are prevented using normalized
        comparison.
        """

        fact = str(
            fact
        ).strip()

        if not fact:

            return False

        normalized_fact = self.normalize(
            fact
        )

        for existing in self.memory["facts"]:

            if (
                self.normalize(existing)
                == normalized_fact
            ):

                return False

        self.memory["facts"].append(
            fact
        )

        self.save()

        return True

    # ------------------------------------------------------------

    def get_facts(self):

        return self.memory["facts"]

    # ============================================================
    # FACT DELETION
    # ============================================================

    def erase_user(self):
        """
        Delete everything about the user, but not about the project.
        """

        self.memory["memory"] = {}

        self.memory["facts"] = []

        self.save()

    # ------------------------------------------------------------

    def forget_fact(
        self,
        fact
    ):
        """
        Remove a fact using normalized matching.
        """

        fact = str(
            fact
        ).strip()

        if not fact:

            return False

        normalized_fact = self.normalize(
            fact
        )

        for existing in list(
            self.memory["facts"]
        ):

            if (
                self.normalize(existing)
                == normalized_fact
            ):

                self.memory["facts"].remove(
                    existing
                )

                self.save()

                return True

        return False

    # ============================================================
    # PROJECT MEMORY
    # ============================================================

    def remember_project(
        self,
        key,
        value
    ):
        """
        Store Project JARVIS information.

        Example:

            remember_project(
                "name",
                "Project JARVIS"
            )
        """

        key = str(
            key
        ).strip()

        value = str(
            value
        ).strip()

        if not key or not value:

            return False

        self.memory["project"][key] = value

        self.save()

        return True

    # ------------------------------------------------------------

    def recall_project(
        self,
        key
    ):
        """
        Retrieve project information.
        """

        key = str(
            key
        ).strip()

        if not key:

            return None

        if key in self.memory["project"]:

            return self.memory["project"][key]

        normalized_key = self.normalize(
            key
        )

        for stored_key, value in (
            self.memory["project"].items()
        ):

            if (
                self.normalize(stored_key)
                == normalized_key
            ):

                return value

        return None

    # ------------------------------------------------------------

    def get_project(self):

        return self.memory["project"]

    # ------------------------------------------------------------

    def get_project_info(self):

        return self.get_project()

    # ------------------------------------------------------------

    def forget_project(
        self,
        key
    ):
        """
        Delete project information.
        """

        key = str(
            key
        ).strip()

        if not key:

            return False

        if key in self.memory["project"]:

            del self.memory["project"][key]

            self.save()

            return True

        normalized_key = self.normalize(
            key
        )

        for stored_key in list(
            self.memory["project"].keys()
        ):

            if (
                self.normalize(stored_key)
                == normalized_key
            ):

                del self.memory["project"][
                    stored_key
                ]

                self.save()

                return True

        return False

    # ============================================================
    # RELEVANT MEMORY SEARCH
    # ============================================================

    def find_memories(
        self,
        query
    ):
        """
        Search all memory categories for information relevant
        to the supplied query.

        Returns:

            {
                "memory": {...},
                "facts": [...],
                "project": {...}
            }

        This is intentionally lightweight.

        The AI provider remains responsible for understanding
        the meaning of retrieved memories.
        """

        query = str(
            query
        ).strip()

        if not query:

            return {
                "memory": {},
                "facts": [],
                "project": {}
            }

        normalized_query = self.normalize(
            query
        )

        # --------------------------------------------------------
        # Search words
        # --------------------------------------------------------

        query_words = set(
            normalized_query.split()
        )

        # Remove very common conversational words.
        #
        # This makes:
        #
        # "what is my favourite colour"
        #
        # more useful for matching:
        #
        # "favourite colour"
        # --------------------------------------------------------

        stop_words = {
            "what",
            "is",
            "my",
            "me",
            "do",
            "you",
            "know",
            "about",
            "the",
            "a",
            "an",
            "am",
            "i",
            "are",
            "was",
            "were",
            "did",
            "tell",
            "can",
            "could",
            "would",
            "should",
            "please",
            "remember",
            "again",
            "your",
            "youre",
            "you're"
        }

        query_words -= stop_words

        # --------------------------------------------------------
        # Empty after stop-word removal
        # --------------------------------------------------------

        if not query_words:

            return {
                "memory": {},
                "facts": [],
                "project": {}
            }

        matching_memory = {}

        matching_facts = []

        matching_project = {}

        # ========================================================
        # STRUCTURED MEMORY
        # ========================================================

        for key, value in (
            self.memory["memory"].items()
        ):

            key_text = self.normalize(
                key
            )

            value_text = self.normalize(
                value
            )

            key_words = set(
                key_text.split()
            )

            value_words = set(
                value_text.split()
            )

            # Direct phrase match
            if normalized_query in key_text:

                matching_memory[key] = value

                continue

            if normalized_query in value_text:

                matching_memory[key] = value

                continue

            # Word overlap
            if query_words & key_words:

                matching_memory[key] = value

                continue

            if query_words & value_words:

                matching_memory[key] = value

        # ========================================================
        # FACTS
        # ========================================================

        for fact in self.memory["facts"]:

            fact_text = self.normalize(
                fact
            )

            fact_words = set(
                fact_text.split()
            )

            if normalized_query in fact_text:

                matching_facts.append(
                    fact
                )

                continue

            if query_words & fact_words:

                matching_facts.append(
                    fact
                )

        # ========================================================
        # PROJECT
        # ========================================================

        for key, value in (
            self.memory["project"].items()
        ):

            key_text = self.normalize(
                key
            )

            value_text = self.normalize(
                value
            )

            key_words = set(
                key_text.split()
            )

            value_words = set(
                value_text.split()
            )

            if normalized_query in key_text:

                matching_project[key] = value

                continue

            if normalized_query in value_text:

                matching_project[key] = value

                continue

            if query_words & key_words:

                matching_project[key] = value

                continue

            if query_words & value_words:

                matching_project[key] = value

        return {
            "memory": matching_memory,
            "facts": matching_facts,
            "project": matching_project
        }

    # ============================================================
    # MEMORY AVAILABILITY
    # ============================================================

    def has_memory(self):
        """
        Return True if any memory exists.
        """

        return bool(
            self.memory["memory"]
            or self.memory["facts"]
            or self.memory["project"]
        )

    # ============================================================
    # MEMORY SUMMARY
    # ============================================================

    def summary(self):
        """
        Return the complete memory structure.
        """

        return {
            "project":
                self.get_project(),

            "memory":
                self.get_memories(),

            "facts":
                self.get_facts()
        }

    # ============================================================
    # COMPLETE MEMORY
    # ============================================================

    def get_all(self):
        """
        Return the complete internal memory dictionary.
        """

        return self.memory