"""Run comparable provider calls when API keys and a corpus are available.

This intentionally reports unavailable providers as ``not benchmarked`` rather
than manufacturing latency or quality numbers.
"""
import argparse
import json
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sites", nargs="*", default=[])
    parser.add_argument("--output", default="docs/benchmark_results.json")
    args = parser.parse_args()
    result = {"status": "not_run", "sites": args.sites, "models": [], "notes": ["No provider benchmark was run in this checkout; latency and accuracy are not measured."]}
    Path(args.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
