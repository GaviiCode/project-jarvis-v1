from dataclasses import dataclass, field


@dataclass
class Intent:

    intent: str

    entities: dict = field(default_factory=dict)

    confidence: float = 1.0