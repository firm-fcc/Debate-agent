from dataclasses import dataclass
from typing import Any, Dict


@dataclass
class IntermediateStates:
    closing_preparation_layer: Dict[str, Any]
    agent_outputs: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "closing_preparation_layer": self.closing_preparation_layer,
            "agent_outputs": self.agent_outputs,
        }
