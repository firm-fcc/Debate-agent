from __future__ import annotations

import json
from pathlib import Path

from app.models.debate import OpeningStatementInput, OpeningStatementResult


def load_input_document(path: str) -> OpeningStatementInput:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    return OpeningStatementInput.model_validate(payload)


def write_output_document(path: str, result: OpeningStatementResult) -> None:
    Path(path).write_text(
        json.dumps(result.model_dump(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

