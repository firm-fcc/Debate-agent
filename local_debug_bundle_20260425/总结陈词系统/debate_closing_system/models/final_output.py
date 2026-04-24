from dataclasses import dataclass
from typing import Any, Dict


@dataclass
class ClosingOutput:
    final_output: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return {"final_output": self.final_output}
