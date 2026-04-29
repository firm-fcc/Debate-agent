from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

from debate_closing_system.utils.json_utils import parse_json_loose
from debate_closing_system.utils.logging_utils import get_logger


class BaseAgent(ABC):
    def __init__(self, llm_client, model_name: str, temperature: float = 0.3, max_tokens: int = 2000):
        self.llm_client = llm_client
        self.model_name = model_name
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.logger = get_logger(self.__class__.__name__)

    @abstractmethod
    def build_system_prompt(self) -> str:
        raise NotImplementedError

    @abstractmethod
    def build_user_prompt(self, payload: Dict[str, Any]) -> str:
        raise NotImplementedError

    @abstractmethod
    def run(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        raise NotImplementedError

    def _invoke_json(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        system_prompt = self.build_system_prompt()
        user_prompt = self.build_user_prompt(payload)
        max_attempts = 3
        current_max_tokens = max(256, int(self.max_tokens))

        for attempt in range(max_attempts):
            raw = self.llm_client.generate(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                model_name=self.model_name,
                temperature=self.temperature,
                max_tokens=current_max_tokens,
                response_format="json",
            )
            try:
                parsed = parse_json_loose(raw)
                if isinstance(parsed, dict):
                    return parsed
                raise ValueError("Parsed output is not a JSON object")
            except Exception as exc:
                if attempt < max_attempts - 1:
                    self.logger.info(
                        "JSON parsing failed on attempt %s, retrying: %s",
                        attempt + 1,
                        exc,
                    )
                    user_prompt = self._build_json_repair_prompt(raw, likely_truncated=self._looks_truncated(raw))
                    current_max_tokens = min(8000, int(current_max_tokens * 1.7))
                    continue

                debug_path = self._dump_failed_output(raw)
                self.logger.warning("JSON parsing failed on attempt %s: %s", attempt + 1, exc)
                self.logger.warning("Raw model output saved to: %s", debug_path)
                raise RuntimeError(
                    f"Agent output is not valid JSON after retries. Raw saved to: {debug_path}"
                ) from exc
        raise RuntimeError("Unreachable")

    @staticmethod
    def _looks_truncated(raw_output: str) -> bool:
        text = raw_output.strip()
        if not text:
            return False
        return text.count("{") > text.count("}") or text.count("[") > text.count("]")

    @staticmethod
    def _build_json_repair_prompt(raw_output: str, likely_truncated: bool = False) -> str:
        extra = ""
        if likely_truncated:
            extra = (
                "4) 你上次输出疑似被截断，请显著压缩文字，优先保证 JSON 完整闭合。\\n"
                "5) 非必要字段内容可用简短句，不要展开长解释。\\n"
            )
        return (
            "你上一次输出不是合法 JSON。请只做 JSON 纠错，不要改动原意。\\n"
            "要求：\\n"
            "1) 只输出一个合法 JSON 对象；\\n"
            "2) 不要输出 Markdown 代码块；\\n"
            "3) 不要添加任何解释文本。\\n"
            f"{extra}\\n"
            "以下是你上一次的原始输出，请修复：\\n"
            f"{raw_output}"
        )

    def _dump_failed_output(self, raw_output: str) -> str:
        debug_dir = Path("debug_llm_outputs")
        debug_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        file_path = debug_dir / f"{self.__class__.__name__}_{timestamp}.txt"
        file_path.write_text(raw_output, encoding="utf-8")
        return str(file_path)
