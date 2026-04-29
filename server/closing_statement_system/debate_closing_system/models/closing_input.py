from dataclasses import dataclass
from typing import Any, Dict


@dataclass
class ClosingInput:
    mode: str
    session_id: str
    session_file: str
    closing_task: Dict[str, Any]
    topic_assets: Dict[str, Any]
    opening_assets: Dict[str, Any]
    debate_process_assets: Dict[str, Any]

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ClosingInput":
        return cls(**data)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "mode": self.mode,
            "session_id": self.session_id,
            "session_file": self.session_file,
            "closing_task": self.closing_task,
            "topic_assets": self.topic_assets,
            "opening_assets": self.opening_assets,
            "debate_process_assets": self.debate_process_assets,
        }
