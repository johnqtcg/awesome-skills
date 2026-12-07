#!/usr/bin/env python3
"""Live A/B: the same model with and without this skill, on the forward-eval scenarios.

    GO_BENCHMARK_EVAL_CMD="$PWD/scripts/eval_live.sh" \\
      python3 scripts/eval_ab.py --out /path/to/run-dir [--workers 4] [--arms skill,control]

Both arms are graded by the same grader per scenario (scripts/tests/test_forward_eval.py), so a
difference between them is a difference in answers, not in grading. Outputs are written before
grading; `--grade-only` re-grades a run directory after a grader fix without new model calls.

Cost: one model call per scenario per arm (6 scenarios x 2 arms = 12 by default).
Exit status: 0 graded, 2 misconfigured, 3 some outputs missing or errored (not graded).
"""
from __future__ import annotations

import argparse
import concurrent.futures
import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path

TESTS = Path(__file__).resolve().parent / "tests"


def _load_harness():
    sys.path.insert(0, str(TESTS))
    spec = importlib.util.spec_from_file_location("gobench_forward_eval",
                                                  TESTS / "test_forward_eval.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def run_one(cmd: str, prompt: str, timeout: int) -> tuple[str, float, str]:
    started = time.monotonic()
    try:
        proc = subprocess.run(cmd, shell=True, input=prompt, capture_output=True, text=True,
                              timeout=timeout, errors="replace")
    except subprocess.TimeoutExpired:
        return "", time.monotonic() - started, "timeout"
    error = "" if proc.returncode == 0 else f"exit {proc.returncode}: {proc.stderr[-300:]}"
    if "Not logged in" in proc.stdout + proc.stderr:
        error = "not logged in (run outside the sandbox)"
    return proc.stdout, time.monotonic() - started, error


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--arms", default="skill,control")
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--grade-only", action="store_true")
    args = ap.parse_args()

    h = _load_harness()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    arms = [a for a in args.arms.split(",") if a]
    builders = {"skill": h.skill_prompt, "control": h.control_prompt}
    fixtures = {f["id"]: f for f in h.load_fixtures()}

    if not args.grade_only:
        cmd = os.environ.get("GO_BENCHMARK_EVAL_CMD")
        if not cmd:
            print("set GO_BENCHMARK_EVAL_CMD (e.g. scripts/eval_live.sh)", file=sys.stderr)
            return 2
        jobs = [(fid, arm) for fid in fixtures for arm in arms]
        print(f"{len(jobs)} calls, arms={arms}, workers={args.workers}", flush=True)

        def job(pair):
            fid, arm = pair
            text, secs, error = run_one(cmd, builders[arm](fixtures[fid]), args.timeout)
            (out / f"{fid}.{arm}.md").write_text(text, encoding="utf-8")
            (out / f"{fid}.{arm}.meta.json").write_text(
                json.dumps({"seconds": round(secs, 1), "error": error, "chars": len(text)}),
                encoding="utf-8")
            return fid, arm, secs, error

        with concurrent.futures.ThreadPoolExecutor(args.workers) as pool:
            for fid, arm, secs, error in pool.map(job, jobs):
                print(f"  {fid:6} {arm:8} {secs:6.0f}s {error}", flush=True)

    rows, incomplete = [], []
    for fid, fixture in fixtures.items():
        row = {"id": fid, "title": fixture["title"]}
        for arm in arms:
            path, meta = out / f"{fid}.{arm}.md", out / f"{fid}.{arm}.meta.json"
            error = json.loads(meta.read_text())["error"] if meta.exists() else "missing"
            if not path.exists() or error or not path.read_text(encoding="utf-8").strip():
                incomplete.append(f"{fid}/{arm}: {error or 'empty output'}")
                continue
            passed, detail = h.GRADERS[fixture["grader"]](path.read_text(encoding="utf-8"))
            row[arm], row[f"{arm}_detail"] = passed, detail
        rows.append(row)
    (out / "results.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")

    print(f"\n{'id':6} " + " ".join(f"{a:>8}" for a in arms) + "  title")
    for r in rows:
        print(f"{r['id']:6} " + " ".join(f"{str(r.get(a, '-')):>8}" for a in arms)
              + f"  {r['title']}")
    for a in arms:
        graded = [r for r in rows if isinstance(r.get(a), bool)]
        print(f"{a}: {sum(r[a] for r in graded)}/{len(graded)} passed")
    if incomplete:
        print("INCOMPLETE — not graded:\n  " + "\n  ".join(incomplete))
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
