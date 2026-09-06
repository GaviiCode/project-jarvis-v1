from dataclasses import dataclass, field
from typing import Any

@dataclass
class Intent:

    intent: str

    entities: dict = field(default_factory=dict)

    confidence: float = 1.0