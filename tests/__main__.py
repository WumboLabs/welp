"""Fast/integration development and release test runner over stdlib unittest.

Usage (from repository root):
    python3 -B -m tests fast          # fast development tests (parallel)
    python3 -B -m tests integration   # slower bwrap/browser/HTTP/CLI tests (parallel)
    python3 -B -m tests all           # complete suite (parallel)
    python3 -B -m tests list          # list tier assignments

Standard ``python3 -B -m unittest discover -s tests`` remains unchanged.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import os
from pathlib import Path
import re
import subprocess
import sys
import time

TESTS_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = TESTS_DIR.parent

# Modules that exercise real bwrap sandboxes, Chromium/CDP harnesses, multi-second
# HTTP servers, subprocess interrupts, or real retry sleeps. Everything else in
# tests/test_*.py runs in the fast development tier.
INTEGRATION_MODULES = frozenset({
    "test_advanced_long_context",
    "test_advanced_tool_use",
    "test_agentic",
    "test_agentic_criteria",
    "test_agentic_standards",
    "test_att96_stabilization",
    "test_att97_scoring_integrity",
    "test_att98_simplification",
    "test_baseline_science",
    "test_calibration",
    "test_coding_section",
    "test_core_opt_in",
    "test_core_revision",
    "test_core_v4",
    "test_core_v4_advanced",
    "test_core_v4_live",
    "test_execution_provenance",
    "test_harness_correction",
    "test_helicopterbench",
    "test_helicopterbench_v3",
    "test_hosted_advanced_coding",
    "test_hosted_att111_closeout",
    "test_hosted_att113_1_integrity",
    "test_hosted_att114_reasoning_long_context",
    "test_hosted_att115_preflight_integrity",
    "test_hosted_att116_release_integrity",
    "test_hosted_campaign_e2e",
    "test_hosted_integrity_and_recovery",
    "test_hosted_publication",
    "test_interrupt_resume",
    "test_lean_admission",
    "test_llamacpp_meter_bridge",
    "test_native_admission",
    "test_observation",
    "test_prelive_controls",
    "test_publication_acceptance",
    "test_publication_core_v4",
    "test_release_validation",
    "test_remote_diagnostic",
    "test_retry_gap",
    "test_review_coverage",
    "test_run_outcomes",
    "test_runtime_performance",
    "test_safety_recovery",
    "test_scored_route",
    "test_text_core",
})

# Timing-sensitive deadline tests (tight <2s real-time assertions) run outside
# the parallel worker pool so CPU contention cannot cause spurious 50ms slips.
SERIAL_MODULES = frozenset({"test_harness_correction"})

_RAN_RE = re.compile(r"^Ran (\d+) tests? in ", re.M)


def discover_modules() -> list[str]:
    return sorted(p.stem for p in TESTS_DIR.glob("test_*.py"))


def select_modules(tier: str) -> list[str]:
    all_mods = discover_modules()
    if tier == "all":
        return all_mods
    if tier == "integration":
        return [m for m in all_mods if m in INTEGRATION_MODULES]
    if tier == "fast":
        return [m for m in all_mods if m not in INTEGRATION_MODULES]
    raise ValueError(f"unknown tier: {tier!r}")


def _run_module(module: str, verbose: bool) -> dict:
    env = dict(os.environ)
    existing = env.get("PYTHONPATH", "")
    parts = [str(PROJECT_ROOT), str(TESTS_DIR)]
    if existing:
        parts.append(existing)
    env["PYTHONPATH"] = os.pathsep.join(parts)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    argv = [sys.executable, "-B", "-m", "unittest", module]
    if verbose:
        argv.append("-v")
    start = time.monotonic()
    proc = subprocess.run(
        argv, cwd=str(PROJECT_ROOT), env=env,
        capture_output=True, text=True,
    )
    elapsed = time.monotonic() - start
    combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
    match = _RAN_RE.search(combined)
    ran = int(match.group(1)) if match else 0
    return {
        "module": module,
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "tests": ran,
        "elapsed": elapsed,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
    }


def main(argv=None) -> int:
    cli = argparse.ArgumentParser(
        prog="python3 -B -m tests",
        description="Run WELP unittest tiers (fast, integration, all) in parallel.",
    )
    cli.add_argument("tier", choices=("fast", "integration", "all", "list"))
    cli.add_argument(
        "-j", "--jobs", type=int,
        default=max(1, min(8, os.cpu_count() or 1)),
        help="parallel worker processes (default: min(8, cpu_count))",
    )
    cli.add_argument("--sequential", action="store_true", help="run with 1 worker")
    cli.add_argument("-v", "--verbose", action="store_true")
    cli.add_argument("--timing", action="store_true", help="print per-module timing")
    args = cli.parse_args(argv)

    if args.tier == "list":
        print("fast:", ", ".join(select_modules("fast")))
        print("integration:", ", ".join(select_modules("integration")))
        return 0

    modules = select_modules(args.tier)
    jobs = 1 if args.sequential else max(1, min(args.jobs, len(modules) or 1))
    wall_start = time.monotonic()
    results = []
    if jobs == 1:
        for mod in modules:
            results.append(_run_module(mod, args.verbose))
    else:
        parallel_mods = [m for m in modules if m not in SERIAL_MODULES]
        serial_mods = [m for m in modules if m in SERIAL_MODULES]
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            futures = {pool.submit(_run_module, mod, args.verbose): mod for mod in parallel_mods}
            for fut in as_completed(futures):
                results.append(fut.result())
        for mod in serial_mods:
            results.append(_run_module(mod, args.verbose))
    wall = time.monotonic() - wall_start
    results.sort(key=lambda r: r["module"])
    failed = [r for r in results if not r["ok"]]
    total_tests = sum(r["tests"] for r in results)
    cpu_sum = sum(r["elapsed"] for r in results)

    for r in failed:
        print(f"=== FAIL: {r['module']} (rc={r['returncode']}, {r['elapsed']:.2f}s) ===", file=sys.stderr)
        if r["stdout"]:
            print(r["stdout"], file=sys.stderr)
        if r["stderr"]:
            print(r["stderr"], file=sys.stderr)

    if args.timing:
        for r in sorted(results, key=lambda item: -item["elapsed"]):
            status = "OK" if r["ok"] else "FAIL"
            print(f"  {r['elapsed']:6.2f}s  {r['tests']:3d} tests  {status:4s}  {r['module']}")

    status = "OK" if not failed else f"FAILED ({len(failed)}/{len(results)} modules)"
    print(
        f"[{args.tier}] {total_tests} tests across {len(results)} modules "
        f"in {wall:.2f}s wall ({cpu_sum:.2f}s module-sum, jobs={jobs}): {status}"
    )
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
