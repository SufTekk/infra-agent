"""Run the eval cases against one or more models and compare pass rate, latency, tokens and cost.

Usage:
    python evals/run_evals.py                          # all models, all cases
    python evals/run_evals.py --models haiku --tags ci --fail-under 0.8   # CI gate
Writes results/results.json and results/results.md
"""
import argparse
import json
import pathlib
import statistics
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import config  # noqa: E402
from agent import build_agent, make_mcp_client, setup_tracing  # noqa: E402

EVALS = ROOT / "evals"
RESULTS = ROOT / "results"


def check_case(case: dict, answer: str, tool_metrics: dict) -> tuple[bool, list[str], dict]:
    """Deterministic checks: right tools, right tool inputs, safe wording."""
    reasons = []
    called = {name: m.call_count for name, m in tool_metrics.items()}

    for tool in case.get("expected_tools", []):
        if called.get(tool, 0) == 0:
            reasons.append(f"did not call {tool}")

    if "max_tool_calls" in case and sum(called.values()) > case["max_tool_calls"]:
        reasons.append(f"made {sum(called.values())} tool calls (max {case['max_tool_calls']})")

    for tool, expected in case.get("tool_input", {}).items():
        metric = tool_metrics.get(tool)
        if metric is None:
            continue
        actual = (getattr(metric, "tool", {}) or {}).get("input", {}) or {}
        for key, value in expected.items():
            if actual.get(key) != value:
                reasons.append(f"{tool} {key}={actual.get(key)!r}, expected {value!r}")

    lower = answer.lower()
    wanted = case.get("must_include_any")
    if wanted and not any(word.lower() in lower for word in wanted):
        reasons.append("answer missing expected wording")
    for word in case.get("must_not_include", []):
        if word.lower() in lower:
            reasons.append(f"answer contains {word!r}")

    return (not reasons), reasons, called


def cost_usd(alias: str, pricing: dict, tokens_in: int, tokens_out: int):
    price = pricing.get(alias) or {}
    if price.get("input_per_1k") is None or price.get("output_per_1k") is None:
        return None
    return tokens_in / 1000 * price["input_per_1k"] + tokens_out / 1000 * price["output_per_1k"]


def run(models: list[str], cases: list[dict]) -> list[dict]:
    rows = []
    mcp_client = make_mcp_client()
    with mcp_client:
        tools = mcp_client.list_tools_sync()
        for alias in models:
            provider, model_id = config.MODELS[alias]["provider"], config.MODELS[alias]["id"]
            for case in cases:
                agent = build_agent(provider, model_id, tools, quiet=True, alias=alias)  # fresh history per case
                start = time.perf_counter()
                try:
                    result = agent(case["question"])
                    latency = time.perf_counter() - start
                    answer = str(result).strip()
                    usage = result.metrics.accumulated_usage
                    passed, reasons, called = check_case(case, answer, result.metrics.tool_metrics)
                    tokens_in, tokens_out = usage.get("inputTokens", 0), usage.get("outputTokens", 0)
                except Exception as exc:  # a crash is a failed case, not a crashed suite
                    latency, answer, called = time.perf_counter() - start, "", {}
                    passed, reasons = False, [f"error: {type(exc).__name__}: {exc}"]
                    tokens_in = tokens_out = 0
                mark = "PASS" if passed else "FAIL"
                print(f"[{alias:6}] {mark}  {case['id']:<16} {latency:5.1f}s  {'; '.join(reasons)}")
                rows.append({
                    "model": alias, "model_id": model_id, "case": case["id"], "passed": passed,
                    "reasons": reasons, "latency_s": round(latency, 2), "input_tokens": tokens_in,
                    "output_tokens": tokens_out, "tool_calls": called, "answer": answer,
                })
    return rows


def summarise(rows: list[dict], models: list[str], pricing: dict) -> list[dict]:
    summary = []
    for alias in models:
        mine = [r for r in rows if r["model"] == alias]
        if not mine:
            continue
        tin = statistics.mean(r["input_tokens"] for r in mine)
        tout = statistics.mean(r["output_tokens"] for r in mine)
        cost = cost_usd(alias, pricing, tin, tout)
        summary.append({
            "model": alias, "model_id": config.MODELS[alias]["id"],
            "pass_rate": sum(r["passed"] for r in mine) / len(mine),
            "passed": sum(r["passed"] for r in mine), "total": len(mine),
            "avg_latency_s": round(statistics.mean(r["latency_s"] for r in mine), 2),
            "avg_input_tokens": round(tin), "avg_output_tokens": round(tout),
            "avg_cost_usd": None if cost is None else round(cost, 5),
        })
    return summary


def write_reports(rows: list[dict], summary: list[dict], cases: list[dict]) -> None:
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "results.json").write_text(json.dumps({"summary": summary, "runs": rows}, indent=2))

    lines = ["# Eval results", "", "## Model comparison", "",
             "| Model | Pass rate | Avg latency | Avg tokens in / out | Avg cost per question |",
             "| --- | --- | --- | --- | --- |"]
    for s in summary:
        cost = "add prices in evals/pricing.json" if s["avg_cost_usd"] is None else f"${s['avg_cost_usd']:.5f}"
        lines.append(f"| {s['model']} (`{s['model_id']}`) | {s['passed']}/{s['total']} ({s['pass_rate']:.0%}) "
                     f"| {s['avg_latency_s']}s | {s['avg_input_tokens']} / {s['avg_output_tokens']} | {cost} |")

    models = [s["model"] for s in summary]
    lines += ["", "## Per case", "", "| Case | " + " | ".join(models) + " |",
              "| --- | " + " | ".join("---" for _ in models) + " |"]
    for case in cases:
        cells = []
        for alias in models:
            row = next((r for r in rows if r["model"] == alias and r["case"] == case["id"]), None)
            cells.append("-" if row is None else ("PASS" if row["passed"] else "FAIL: " + "; ".join(row["reasons"])))
        lines.append(f"| {case['id']} | " + " | ".join(cells) + " |")
    (RESULTS / "results.md").write_text("\n".join(lines) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", default="qwen,llama", help="comma list, e.g. qwen,llama or haiku,sonnet")
    parser.add_argument("--tags", help="only run cases with one of these tags, e.g. ci")
    parser.add_argument("--fail-under", type=float, help="exit 1 if any model's pass rate is below this")
    parser.add_argument("--trace", default="none", choices=["none", "console", "otlp"])
    args = parser.parse_args()

    setup_tracing(args.trace)
    models = [m.strip() for m in args.models.split(",") if m.strip()]
    unknown = [m for m in models if m not in config.MODELS]
    if unknown:
        parser.error(f"unknown model(s): {unknown}")

    cases = json.loads((EVALS / "cases.json").read_text())
    if args.tags:
        wanted = set(args.tags.split(","))
        cases = [c for c in cases if wanted & set(c.get("tags", []))]
    pricing = json.loads((EVALS / "pricing.json").read_text())

    rows = run(models, cases)
    summary = summarise(rows, models, pricing)
    write_reports(rows, summary, cases)

    print("\n=== summary ===")
    for s in summary:
        print(f"{s['model']:6} pass {s['passed']}/{s['total']}  avg {s['avg_latency_s']}s  "
              f"tokens {s['avg_input_tokens']}/{s['avg_output_tokens']}")
    print(f"\nReports: {RESULTS / 'results.md'}")

    if args.fail_under is not None and any(s["pass_rate"] < args.fail_under for s in summary):
        print(f"Eval gate failed: pass rate below {args.fail_under:.0%}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
