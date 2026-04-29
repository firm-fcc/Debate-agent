from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from app.agent import OpeningStatementAgent
from app.io.document_io import load_input_document, write_output_document
from app.llm.openai_client import OpenAIResponsesJsonClient
from app.models.debate import OpeningStatementInput


def _load_dotenv_if_exists(dotenv_path: Path) -> None:
    """Load simple KEY=VALUE pairs from .env into process env."""
    if not dotenv_path.exists():
        return
    for raw_line in dotenv_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def main() -> None:
    _load_dotenv_if_exists(Path(".env"))

    parser = argparse.ArgumentParser(description="Opening statement agent (JSON in/out + external LLM).")
    parser.add_argument("--input", required=True, help="Input JSON document path")
    parser.add_argument("--output", required=False, help="Output JSON document path")
    parser.add_argument("--model", required=False, default=os.getenv("OPENAI_MODEL", "gpt-4.1"))
    parser.add_argument("--base-url", required=False, default=os.getenv("OPENAI_BASE_URL"))
    parser.add_argument("--api-key", required=False, default=os.getenv("OPENAI_API_KEY"))
    args = parser.parse_args()

    input_data: OpeningStatementInput = load_input_document(args.input)
    client = OpenAIResponsesJsonClient(
        model=args.model,
        api_key=args.api_key,
        base_url=args.base_url,
    )
    agent = OpeningStatementAgent(client=client)
    result = agent.run(input_data)

    if args.output:
        write_output_document(args.output, result)
    else:
        print(json.dumps(result.model_dump(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
