"""Run from backend with python ../eval/repairs.py. Sends synthetic fixtures only."""
import asyncio
import ast
import json
import re
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.core.llm import CHAT_MODELS, ProviderError, credential
from app.core.repair import repair_graph
from types import SimpleNamespace

# Independent structural oracles. Never execute model output.
CASES = [
    ("double.js", "function double(x) { return x / 2; }", "Return x multiplied by 2. Keep the exact function signature.",
     "function double(x) { return x * 2; }"),
    ("last.js", "function last(xs) { return xs[xs.length]; }", "Return the last element using the length property.",
     "function last(xs) { return xs[xs.length - 1]; }"),
    ("sum.py", "def add(a, b):\n    return a - b\n", "add must return the sum of a and b.",
     "def add(a, b):\n    return a + b\n"),
    ("first.py", "def first(items):\n    return items[1]\n", "Return the item at index zero.",
     "def first(items):\n    return items[0]\n"),
    ("ready.py", "def ready():\n    return false\n", "Return Python's boolean false.",
     "def ready():\n    return False\n"),
]


async def evaluate(project):
    results = {"model": project.chat_model, "cases": len(CASES), "static_passed": 0, "reference_match": 0, "errors": []}
    for path, code, issue, expected in CASES:
        args = dict(original_code=code, file_path=path, error_title=issue, line_num=2,
                    stack_or_snippet=code, sliced={}, related_docs=[])
        state = await repair_graph(project, args, None, 3)
        if state["status"] != "static_passed":
            results["errors"].append(state.get("error", state["status"]))
            continue
        results["static_passed"] += 1
        if path.endswith(".py"):
            matched = ast.dump(ast.parse(state["code"])) == ast.dump(ast.parse(expected))
        else:
            matched = re.sub(r"[\s;]", "", state["code"]) == re.sub(r"[\s;]", "", expected)
        results["reference_match"] += matched
    return results


async def main():
    for provider, models in CHAT_MODELS.items():
        if len(sys.argv) > 1 and provider not in sys.argv[1:]:
            continue
        for model in models:
            project = SimpleNamespace(chat_model=model, gemini_key=None, openai_key=None)
            try:
                credential(project, provider)
            except ProviderError:
                print(json.dumps({"model": model, "skipped": "missing credential"}))
                continue
            print(json.dumps(await evaluate(project)))


if __name__ == "__main__":
    asyncio.run(main())
