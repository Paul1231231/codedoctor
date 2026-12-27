from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from dotenv import load_dotenv

from codedoctor.agent.graph import build_repair_graph
from codedoctor.agent.patcher import LiteLLMPatcher
from codedoctor.memory.playbook import SQLiteFixPlaybook
from codedoctor.sandbox.docker_runner import DockerSandboxRunner


def main() -> None:
    load_dotenv()  # Load environment variables from .env file if present
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", default="evals/dataset.json")
    parser.add_argument("--mode", choices=["baseline", "playbook"], default="baseline")
    parser.add_argument("--min-pass-rate", type=float, default=0.80)
    parser.add_argument("--max-retries", type=int, default=3)
    args = parser.parse_args()

    cases = json.loads(Path(args.dataset).read_text(encoding="utf-8"))
    runner = DockerSandboxRunner()
    patcher = LiteLLMPatcher()
    playbook = SQLiteFixPlaybook() if args.mode == "playbook" else None
    graph = build_repair_graph(runner, patcher, playbook=playbook)

    results = []
    for case in cases:
        t0 = time.perf_counter()
        out = graph.invoke(
            {
                "source_files": case["source_files"],
                "test_files": case["test_files"],
                "max_retries": args.max_retries,
            }
        )
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        results.append(
            {
                "id": case["id"],
                "category": case["category"],
                "status": out["status"],
                "attempts": out.get("attempt", 0),
                "duration_ms": elapsed_ms,
            }
        )
        print(f"[{case['id']}] {out['status']} (attempts={out.get('attempt', 0)}, {elapsed_ms}ms)")

    total = len(results)
    pass_at_1 = sum(1 for r in results if r["status"] == "FIXED" and r["attempts"] == 1) / total
    pass_at_3 = sum(1 for r in results if r["status"] == "FIXED") / total
    avg_attempts = sum(r["attempts"] for r in results) / total
    latencies = sorted(r["duration_ms"] for r in results)
    p95_ms = latencies[int(0.95 * (total - 1))]

    summary = {
        "mode": args.mode,
        "total_cases": total,
        "pass_at_1": round(pass_at_1, 3),
        "pass_at_3": round(pass_at_3, 3),
        "avg_attempts": round(avg_attempts, 2),
        "p95_ms": p95_ms,
        "results": results,
    }
    out_path = Path(f"evals/report_{args.mode}.json")
    out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print("\n=== EVAL SUMMARY ===")
    print(json.dumps({k: v for k, v in summary.items() if k != "results"}, indent=2))

    if pass_at_3 < args.min_pass_rate:
        print(f"FAIL: Pass@3 ({pass_at_3:.1%}) < threshold ({args.min_pass_rate:.1%})")
        sys.exit(1)


if __name__ == "__main__":
    main()
