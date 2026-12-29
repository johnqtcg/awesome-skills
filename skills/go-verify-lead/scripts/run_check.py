#!/usr/bin/env python3
"""run_check.py — run one verification command and record what it proved.

The record is written by this script, not by the model: it runs the command, keeps
the full output (with its sha256), and decides the status from the output itself.

  go-test   pass  = exit 0, at least one test that passed itself, no `--- FAIL:`, no `(cached)`.
                    Needs -v: without it a run whose every test skipped looks the same
                    as a run that passed. A parent does not count: Go prints `--- PASS:`
                    for it even when all its subtests were skipped.
  fuzz      pass  = the go-test rules, and more executions than the corpus holds: Go counts
                    the seeds and cached inputs it runs first in `execs: N` as well.
  kill      pass  = the test FAILED on an injected defect: non-zero exit, a `--- FAIL:`
                    line, the package compiled, and the defect came in via -overlay
                    (the file under test is never edited).
  cmd       pass  = exit 0. Evidence is the exit status only, and the record says so.
  advisory  --advisory NOTE: a review summary. Never decides the verdict, but for go-review
            and security-review it is refused unless the review was actually run on this
            tree (dispatch records written by record_dispatch.py, the skill's hook).
  waiver    --waive REASON: an expected check deliberately not run. Refused for a
                    required check.

Usage:
  run_check.py [--repo DIR] [--run-dir DIR] --id ID --kind go-test|fuzz|kill|cmd [--timeout S] -- CMD...
  run_check.py [--repo DIR] [--run-dir DIR] --id ID --advisory NOTE
  run_check.py [--repo DIR] [--run-dir DIR] --id ID --waive REASON
Exit: 0 recorded as pass / advisory / waived; 1 recorded as fail; 2 not recorded
      (usage error, no route.py run yet, waiver of a required check).
"""
from __future__ import annotations

import argparse
import datetime
import json
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _state  # noqa: E402
import route  # noqa: E402

KINDS = ("go-test", "fuzz", "kill", "cmd")
MIN_REASON = 15

RUN_LINE = re.compile(r"^=== RUN\s", re.MULTILINE)
RESULT_LINE = re.compile(r"^([ \t]*)--- (PASS|FAIL|SKIP): (\S+)", re.MULTILINE)
FAIL_LINE = re.compile(r"^\s*--- FAIL: (\S+)", re.MULTILINE)
FUZZ_EXECS = re.compile(r"^fuzz: elapsed: \S+, execs: (\d+)", re.MULTILINE)
FUZZ_CORPUS = re.compile(r"^fuzz: elapsed: \S+, (?:gathering baseline coverage|testing seed corpus): \d+/(\d+) completed",
                         re.MULTILINE)
CACHED = re.compile(r"^ok\s+\S+\s+\(cached\)", re.MULTILINE)
BUILD_FAILED = re.compile(r"\[build failed\]|\[setup failed\]")


def _tail(text: str, n: int) -> list[str]:
    return [l for l in text.splitlines() if l.strip()][-n:]


def judge(kind: str, argv: list[str], exit_code: int, out: str) -> tuple[str, str, dict]:
    """(status, reason, evidence) — decided from the output, never from the caller."""
    results = RESULT_LINE.findall(out)
    names = {s: [n for _, status, n in results if status == s] for s in ("PASS", "FAIL", "SKIP")}
    passes, fails, skips = _passed(results), names["FAIL"], names["SKIP"]
    ev = {"pass_lines": len(names["PASS"]), "fail_lines": len(fails), "skip_lines": len(skips),
          "run_lines": len(RUN_LINE.findall(out))}
    if kind == "cmd":
        ev.update({"strength": "exit-code-only", "tail": _tail(out, 5)})
        return ("pass", "exit 0", ev) if exit_code == 0 else ("fail", f"exit {exit_code}", ev)

    if kind in ("go-test", "fuzz"):
        ev["passed"] = passes[:20]
        if CACHED.search(out):
            return "fail", "a (cached) result is not a run — add -count=1", ev
        if exit_code != 0 or fails:
            ev["first_failure"] = _first_failure(out)
            return "fail", f"exit {exit_code}, {len(fails)} failing test(s)", ev
        execs, corpus = FUZZ_EXECS.findall(out), FUZZ_CORPUS.findall(out)
        if kind == "fuzz" and not (execs and corpus):
            return "fail", ("no `fuzz: … execs:` line after a `… N/N completed` line: nothing was fuzzed (no -fuzz, "
                            "no fuzz test matched it, or -fuzztime ran out on the corpus)"), ev
        if kind == "fuzz" and int(execs[-1]) <= int(corpus[-1]):
            return "fail", (f"{execs[-1]} executions for a corpus of {corpus[-1]}: only the inputs it already "
                            "holds ran, no new one — raise -fuzztime"), ev
        if not ev["run_lines"]:
            return "fail", "no `=== RUN` lines: run with -v, or no test was selected at all", ev
        if not passes and names["PASS"]:
            return "fail", (f"{names['PASS'][0]} passed, but every subtest was skipped ({len(skips)}): make one run (the "
                            "skip message says what it needs), or move what the parent itself checks into a subtest"), ev
        if not passes:
            return "fail", f"no test passed ({len(skips)} skipped) — a run that verified nothing", ev
        if kind == "fuzz":
            return "pass", (f"{int(execs[-1]) - int(corpus[-1])} fuzz executions beyond the {corpus[-1]} corpus inputs, "
                            "no failure"), ev
        return "pass", f"{len(passes)} test(s) passed, {len(skips)} skipped", ev

    # kill: the experiment succeeds when the test FAILS on the injected defect
    if not any(a.startswith("-overlay") for a in argv):
        return "fail", "kill checks inject the defect with `go test -overlay=…`; the file under test is never edited", ev
    if BUILD_FAILED.search(out):
        return "fail", "the mutant does not compile — nothing ran, so nothing was caught", ev
    if exit_code == 0:
        return "fail", ("the tests PASSED on the mutant: the defect was not caught, or the overlay key "
                        "did not match go's path for the file and was ignored silently"), ev
    if not fails:
        return "fail", f"exit {exit_code} with no `--- FAIL:` line — not a test catching the defect", ev
    ev["first_failure"] = _first_failure(out)
    return "pass", f"caught: {fails[0]}", ev


def _passed(results: list[tuple[str, str, str]]) -> list[str]:
    """The passing tests that have no subtests. Go prints a parent's result line directly before
    those of its subtests, which are indented further, and prints PASS for it when every one of
    them was skipped. The name alone does not tell: `a/b` can be a sibling of `a`.
    eval/bench.py's parse_go_test applies the same rule."""
    following = results[1:] + [("", "", "")]
    return [name for (indent, status, name), (deeper, _, after) in zip(results, following)
            if status == "PASS" and not (len(deeper) > len(indent) and after.startswith(name + "/"))]


def _first_failure(out: str) -> list[str]:
    lines = out.splitlines()
    for i, l in enumerate(lines):
        if FAIL_LINE.match(l):
            return [x for x in lines[i:i + 4] if x.strip()]
    return []


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_") or "check"


def append_record(run_dir: Path, record: dict) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    with open(run_dir / _state.RECORDS_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def policy_of(repo: Path, base: str, check_id: str) -> str | None:
    for c in route.compute(repo, base)["checks"]:
        if c["id"] == check_id or (c["rule"] == "kill" and check_id.startswith(c["id"] + ":")):
            return c["policy"]
    return None


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd: list[str] = []
    if "--" in argv:
        i = argv.index("--")
        argv, cmd = argv[:i], argv[i + 1:]
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--run-dir")
    ap.add_argument("--id", required=True)
    ap.add_argument("--kind", choices=KINDS)
    ap.add_argument("--timeout", type=int, default=1800)
    ap.add_argument("--advisory")
    ap.add_argument("--waive")
    args = ap.parse_args(argv)

    modes = [bool(args.kind), args.advisory is not None, args.waive is not None]
    if sum(modes) != 1:
        print("run_check.py: give exactly one of --kind (with -- CMD), --advisory NOTE, --waive REASON",
              file=sys.stderr)
        return 2
    if args.kind and not cmd:
        print("run_check.py: --kind needs a command after --", file=sys.stderr)
        return 2
    if not args.kind and cmd:
        print("run_check.py: a command is only accepted with --kind", file=sys.stderr)
        return 2
    if not args.id.strip():
        print("run_check.py: --id is empty", file=sys.stderr)
        return 2

    try:
        repo = _state.repo_root(Path(args.repo).resolve())
        run_dir = Path(args.run_dir).resolve() if args.run_dir else _state.default_run_dir(repo)
        base = _state.read_base(run_dir)["base"]
    except _state.StateError as e:
        print(f"run_check.py: {e}", file=sys.stderr)
        return 2

    now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    record = {"schema_version": _state.SCHEMA_VERSION, "id": args.id, "recorded_at": now,
              "fingerprint": _state.fingerprint(repo, base)}

    if args.waive is not None:
        reason = args.waive.strip()
        if len(reason) < MIN_REASON:
            print(f"run_check.py: a waiver needs a reason of at least {MIN_REASON} characters", file=sys.stderr)
            return 2
        if policy_of(repo, base, args.id) == "required":
            print(f"run_check.py: {args.id} is required and cannot be waived", file=sys.stderr)
            return 2
        record.update({"kind": "waiver", "status": "waived", "reason": reason})
        append_record(run_dir, record)
        print(f"{args.id}: waived — {reason}")
        return 0

    if args.advisory is not None:
        note = args.advisory.strip()
        if not note:
            print("run_check.py: --advisory needs a summary", file=sys.stderr)
            return 2
        if args.id in _state.REVIEW_EVIDENCE:
            gone = _state.undispatched(run_dir, args.id, record["fingerprint"])
            if gone:
                kind, _ = _state.REVIEW_EVIDENCE[args.id]
                print(f"run_check.py: {args.id}: no {kind} dispatch of {', '.join(gone)} is recorded on this tree. "
                      "Run the review first (go-review-lead dispatches the reviewer agents; go-verify-lead's "
                      "hook records each dispatch). A summary without the review does not count.", file=sys.stderr)
                return 2
        record.update({"kind": "advisory", "status": "advisory", "reason": note})
        append_record(run_dir, record)
        print(f"{args.id}: advisory recorded")
        return 0

    out_dir = run_dir / _state.OUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    n = len(list(out_dir.glob(f"{_safe(args.id)}-*.log"))) + 1
    out_path = out_dir / f"{_safe(args.id)}-{n}.log"
    started = time.monotonic()
    try:
        proc = subprocess.run(cmd, cwd=repo, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              timeout=args.timeout)
        exit_code, raw = proc.returncode, proc.stdout
    except subprocess.TimeoutExpired as e:
        exit_code, raw = 124, (e.stdout or b"") + f"\nrun_check.py: timed out after {args.timeout}s\n".encode()
    except FileNotFoundError:
        exit_code, raw = 127, f"run_check.py: command not found: {cmd[0]}\n".encode()
    out_path.write_bytes(raw)
    text = raw.decode(errors="replace")
    sys.stdout.write(text)

    status, reason, evidence = judge(args.kind, cmd, exit_code, text)
    after = _state.fingerprint(repo, base)
    if after != record["fingerprint"]:
        # The command rewrote Go sources while it ran (go generate, gofmt -w, a test
        # writing .go files): what it tested is not the tree it left behind.
        status, reason = "fail", "the command changed Go sources while running; re-run it on the resulting tree"
    record.update({
        "kind": args.kind, "status": status, "reason": reason, "evidence": evidence,
        "argv": cmd, "exit_code": exit_code, "duration_s": round(time.monotonic() - started, 2),
        "output_file": str(out_path.relative_to(run_dir)), "output_sha256": _state.sha256_file(out_path),
        "fingerprint_after": after,
    })
    append_record(run_dir, record)
    print(f"\n{args.id}: {status.upper()} — {reason}")
    return 0 if status == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
