import json
import re
from typing import Any


def to_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2)


def parse_json(text: str) -> Any:
    return json.loads(text)


def parse_json_loose(text: str) -> Any:
    text = text.strip()
    if text.startswith("```"):
        lines = [line for line in text.splitlines() if not line.strip().startswith("```")]
        text = "\n".join(lines)

    text = _extract_first_json_object(text)
    text = _remove_trailing_commas(text)

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        repaired = _insert_common_missing_commas(text)
        if repaired != text:
            return json.loads(repaired)
        raise


def _extract_first_json_object(text: str) -> str:
    start = text.find("{")
    if start < 0:
        return text

    depth = 0
    in_string = False
    escape = False

    for idx in range(start, len(text)):
        ch = text[idx]
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue

        if ch == '"':
            in_string = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start : idx + 1]

    end = text.rfind("}")
    if end > start:
        return text[start : end + 1]
    return text


def _remove_trailing_commas(text: str) -> str:
    out: list[str] = []
    in_string = False
    escape = False
    i = 0
    n = len(text)

    while i < n:
        ch = text[i]
        if in_string:
            out.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            i += 1
            continue

        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
            continue

        if ch == ",":
            j = i + 1
            while j < n and text[j] in " \t\r\n":
                j += 1
            if j < n and text[j] in "}]":
                i += 1
                continue

        out.append(ch)
        i += 1

    return "".join(out)


def _insert_common_missing_commas(text: str) -> str:
    repaired = re.sub(
        r'([}\]"0-9]|true|false|null)(\s*[\r\n]+\s*)("([^"\\]|\\.)*"\s*:)',
        r"\1,\2\3",
        text,
        flags=re.IGNORECASE,
    )
    repaired = re.sub(r'([}\]])(\s*[\r\n]+\s*)([{[])', r"\1,\2\3", repaired)
    return repaired
