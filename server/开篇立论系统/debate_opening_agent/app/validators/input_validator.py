from __future__ import annotations

from app.models.debate import OpeningStatementInput


def validate_input(input_data: OpeningStatementInput) -> None:
    """Validate required user input before workflow execution."""
    motion = input_data.motion.strip()
    if not motion:
        raise ValueError("motion 不能为空")
    if input_data.side not in {"pro", "con"}:
        raise ValueError("side 只能是 'pro' 或 'con'")

