from typing import Any, Dict

from debate_closing_system.agents.base_agent import BaseAgent
from debate_closing_system.utils.prompt_utils import load_system_prompt, render_user_prompt


class NarrativeConstructionAgent(BaseAgent):
    def build_system_prompt(self) -> str:
        return load_system_prompt("narrative_construction_agent")

    def build_user_prompt(self, payload: Dict[str, Any]) -> str:
        return render_user_prompt("narrative_construction_agent", payload)

    def run(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self._invoke_json(payload)
