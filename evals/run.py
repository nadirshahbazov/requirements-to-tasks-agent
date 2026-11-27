"""Run the labelled evaluation and write its JSON result."""

import argparse
import json
from pathlib import Path

from requirements_to_tasks_agent.eval_runner import evaluate


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=Path(__file__).with_name("cases.jsonl"))
    parser.add_argument("--output", type=Path, default=Path("artifacts/evaluation.json"))
    parser.add_argument("--provider", choices=("demo", "openai_compatible"), default="demo")
    args = parser.parse_args()
    report = evaluate(args.cases, mode=args.provider, output=args.output)
    print(f"{report['passed']}/{report['total']} {args.provider} evaluation cases passed.")
    print(json.dumps(report["metrics"], indent=2))
    for case in report["cases"]:
        if case["status"] == "failed":
            print(f"{case['id']} {case['title']}: {case['error']}")
    print(f"Results saved to {args.output}")
    return int(report["failed"] != 0)


if __name__ == "__main__":
    raise SystemExit(main())
