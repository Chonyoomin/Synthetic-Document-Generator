import argparse
import json
import os
from pathlib import Path

from .workflow import Config, run


def main():
    parser = argparse.ArgumentParser(description="Run Intake → Coder → Reviewer → Documenter against a supplied PRD")
    parser.add_argument("--prd", type=Path, required=True)
    parser.add_argument("--model", default=os.environ.get("SYNTHETIC_AGENTS_MODEL"))
    parser.add_argument("--workspace", type=Path, default=Path("app"))
    parser.add_argument("--memory", type=Path, default=Path("memory"))
    parser.add_argument("--max-rounds", type=int, default=3)
    parser.add_argument("--max-context-chars", type=int, default=100000)
    parser.add_argument("--max-output-tokens", type=int, default=4096)
    parser.add_argument("--execution-evidence", type=Path)
    args = parser.parse_args()
    if not args.model or ":" not in args.model:
        parser.error("Set --model provider:model or SYNTHETIC_AGENTS_MODEL")
    try:
        config = Config(args.workspace, args.memory, args.max_rounds, args.max_context_chars, args.max_output_tokens, args.execution_evidence)
        prd = args.prd.read_text(encoding="utf-8")
        from langchain.chat_models import init_chat_model

        model = init_chat_model(args.model, max_tokens=config.max_output_tokens, max_retries=1)
        result = run(prd, model, config)
    except (ValueError, OSError, ImportError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["status"] == "complete" else 1)


if __name__ == "__main__":
    main()
