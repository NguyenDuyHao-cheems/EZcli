"""Measure EZcli command generation against a running local Ollama."""

import argparse
import csv
import math
from pathlib import Path
from statistics import median
from time import perf_counter

from ezcli.context import get_environment_context
from ezcli.llm import OllamaClient

PROMPTS = {
    "list_files": "liệt kê các tệp trong thư mục hiện tại",
    "working_directory": "in thư mục làm việc hiện tại",
    "find_python": "tìm các tệp .py trong thư mục hiện tại",
}
WARM_RUNS = 10
TARGET_MS = 1000


def report(label: str, latencies: list[float], total: int) -> None:
    ordered = sorted(latencies)
    under_target = sum(latency <= TARGET_MS for latency in ordered)
    distribution = "median=n/a p95=n/a max=n/a"
    if ordered:
        p95 = ordered[math.ceil(len(ordered) * 0.95) - 1]
        distribution = (
            f"median={median(ordered):.2f} ms p95={p95:.2f} ms max={ordered[-1]:.2f} ms"
        )
    print(
        f"{label}: {distribution} errors={total - len(ordered)} "
        f"within_target={under_target}/{total}"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    context = get_environment_context().prompt_context()
    client = OllamaClient()
    latencies: dict[str, list[float]] = {key: [] for key in PROMPTS}
    with args.output.open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(["phase", "prompt_id", "run", "latency_ms", "status"])
        for run in range(WARM_RUNS + 1):
            phase = "warmup" if run == 0 else "measured"
            for prompt_id, prompt in PROMPTS.items():
                started = perf_counter()
                result = client.generate(prompt, context)
                elapsed_ms = (perf_counter() - started) * 1000
                valid = result.success and bool(result.content)
                if run > 0 and valid:
                    latencies[prompt_id].append(elapsed_ms)
                writer.writerow(
                    [
                        phase,
                        prompt_id,
                        run,
                        f"{elapsed_ms:.4f}",
                        "ok" if valid else "error",
                    ]
                )
                output.flush()

    for prompt_id, values in latencies.items():
        report(prompt_id, values, WARM_RUNS)
    all_values = [value for values in latencies.values() for value in values]
    total = WARM_RUNS * len(PROMPTS)
    report("all", all_values, total)
    return int(len(all_values) != total)


if __name__ == "__main__":
    raise SystemExit(main())
