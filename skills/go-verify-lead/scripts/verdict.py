#!/usr/bin/env python3
"""verdict.py — the one place that decides whether a Go change is verified.

It trusts nothing it is handed:
  * it re-runs the routing on the CURRENT tree, so a check cannot be dodged by
    editing route.json, and a later edit brings its own checks back;
  * a record made on an older tree (its Go-source fingerprint differs) is stale;
  * every record's saved output must still hash to what was recorded, and
    re-judging that output must give the recorded status.

Usage: verdict.py [--repo DIR] [--run-dir DIR]
Exit:  0 verified; 1 not verified; 2 cannot judge (no run, broken or tampered records)
The verdict JSON goes to stdout and to <run-dir>/verdict.json; its shape is
references/verdict-schema.json.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _state  # noqa: E402
import route  # noqa: E402
import run_check  # noqa: E402

STATUSES = ("pass", "fail", "missing", "stale", "waived", "waiver-not-allowed",
            "advisory", "advisory-stale", "kind-mismatch", "review-not-dispatched")
BLOCKING = {"fail", "missing", "stale", "waiver-not-allowed", "kind-mismatch", "review-not-dispatched"}
# A check routed as `cmd` may be satisfied by a go-test record (stronger evidence),
# never the other way round.
ACCEPTS = {"cmd": {"cmd", "go-test"}, "go-test": {"go-test"}, "fuzz": {"fuzz"}, "kill": {"kill"},
           "advisory": {"advisory"}}
REQUIRED_FIELDS = ("id", "kind", "status", "fingerprint")


def load_records(run_dir: Path) -> tuple[list[dict], list[str]]:
    path = run_dir / _state.RECORDS_FILE
    if not path.is_file():
        return [], []
    records, problems = [], []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            problems.append(f"{_state.RECORDS_FILE}:{n}: not JSON")
            continue
        missing = [k for k in REQUIRED_FIELDS if not isinstance(rec, dict) or k not in rec]
        if missing:
            problems.append(f"{_state.RECORDS_FILE}:{n}: missing {', '.join(missing)}")
            continue
        problems.extend(_integrity(run_dir, rec, n))
        records.append(rec)
    return records, problems


def _integrity(run_dir: Path, rec: dict, n: int) -> list[str]:
    where = f"{_state.RECORDS_FILE}:{n} ({rec['id']})"
    if rec["kind"] in ("waiver", "advisory"):
        expected = {"waiver": "waived", "advisory": "advisory"}[rec["kind"]]
        return [] if rec["status"] == expected else [f"{where}: a {rec['kind']} record cannot have status {rec['status']!r}"]
    if rec["kind"] not in run_check.KINDS:
        return [f"{where}: unknown kind {rec['kind']!r}"]
    out = rec.get("output_file")
    if not out or not (run_dir / out).is_file():
        return [f"{where}: its output file is missing"]
    if _state.sha256_file(run_dir / out) != rec.get("output_sha256"):
        return [f"{where}: its output file no longer matches the recorded sha256"]
    text = (run_dir / out).read_text(errors="replace")
    status, _, _ = run_check.judge(rec["kind"], rec.get("argv", []), rec.get("exit_code", -1), text)
    if rec.get("fingerprint_after", rec["fingerprint"]) != rec["fingerprint"]:
        status = "fail"
    if status != rec["status"]:
        return [f"{where}: recorded as {rec['status']!r} but its own output judges {status!r}"]
    return []


def decide(check: dict, cands: list[dict], fp: str, run_dir: Path) -> tuple[str, str, dict | None]:
    if not cands:
        return "missing", "no record", None
    if check["rule"] == "kill":
        current = [r for r in cands if r["kind"] == "kill" and r["fingerprint"] == fp]
        failed = [r for r in current if r["status"] == "fail"]
        if failed:
            return "fail", f"{failed[0]['id']}: {failed[0].get('reason', '')}", failed[0]
        passed = [r for r in current if r["status"] == "pass"]
        if passed:
            return "pass", "; ".join(f"{r['id']}: {r.get('reason', '')}" for r in passed), passed[0]
        cands = [r for r in cands if r["kind"] != "kill"] or cands  # fall through: waiver / stale
    rec = cands[-1]
    if rec["status"] == "waived":
        if check["policy"] == "required":
            return "waiver-not-allowed", "a required check cannot be waived", rec
        return "waived", rec.get("reason", ""), rec
    if rec["kind"] not in ACCEPTS[check["kind"]]:
        return "kind-mismatch", f"a {rec['kind']} record cannot satisfy a {check['kind']} check", rec
    if rec["kind"] == "advisory":
        # Checked against the tree the note was written on, before staleness: otherwise an
        # undispatched note followed by any edit would slip through as advisory-stale.
        if check["id"] in _state.REVIEW_EVIDENCE:
            gone = _state.undispatched(run_dir, check["id"], rec["fingerprint"])
            if gone:
                return ("review-not-dispatched",
                        f"no dispatch of {', '.join(gone)} recorded on the reviewed tree; a summary alone does not count",
                        rec)
        if rec["fingerprint"] != fp:
            return "advisory-stale", "review recorded on an older tree", rec
        return "advisory", rec.get("reason", ""), rec
    if rec["fingerprint"] != fp:
        return "stale", "recorded before the Go sources last changed — re-run it", rec
    if rec["status"] != "pass":
        return "fail", rec.get("reason", ""), rec
    argv = rec.get("argv", [])
    for token in check.get("must_contain", []):
        if not any(token == a or a.startswith(token + "=") for a in argv):
            return "fail", f"must run with {token}", rec
    return "pass", rec.get("reason", ""), rec


def evaluate(repo: Path, run_dir: Path) -> dict:
    info = _state.read_base(run_dir)
    routed = route.compute(repo, info["base"])
    fp = routed["fingerprint"]
    records, problems = load_records(run_dir)
    latest: dict[str, dict] = {}
    for rec in records:
        latest[rec["id"]] = rec

    checks, used = [], set()
    for c in routed["checks"]:
        if c["rule"] == "kill":
            ids = [i for i in latest if i == c["id"] or i.startswith(c["id"] + ":")]
        else:
            ids = [c["id"]] if c["id"] in latest else []
        used.update(ids)
        status, reason, rec = decide(c, [latest[i] for i in ids], fp, run_dir)
        checks.append({
            "id": c["id"], "skill": c["skill"], "policy": c["policy"], "kind": c["kind"],
            "status": status, "reason": reason, "why_routed": c["reason"], "signals": c["signals"],
            "suggested_command": c["suggested_command"],
            "evidence": (rec or {}).get("evidence", {}).get("first_failure")
            or (rec or {}).get("evidence", {}).get("passed", [])[:5] or None,
            "command": (rec or {}).get("argv"),
            "output_file": (rec or {}).get("output_file"),
        })

    extra = []
    for i, rec in latest.items():
        if i in used:
            continue
        current = rec["fingerprint"] == fp
        extra.append({"id": i, "kind": rec["kind"], "status": rec["status"], "current": current,
                      "reason": rec.get("reason", "")})
    extra_failures = [e for e in extra if e["status"] == "fail" and e["current"]]

    blocking = [c for c in checks if c["status"] in BLOCKING]
    verified = not problems and not blocking and not extra_failures
    count = lambda s: sum(1 for c in checks if c["status"] == s)  # noqa: E731
    return {
        "schema_version": _state.SCHEMA_VERSION,
        "tool": "go-verify-lead",
        "verified": verified,
        "base": info["base"], "base_label": info.get("label", ""), "head": routed["head"],
        "fingerprint": fp,
        "summary": {
            "checks": len(checks),
            "required": sum(1 for c in checks if c["policy"] == "required"),
            "expected": sum(1 for c in checks if c["policy"] == "expected"),
            **{s: count(s) for s in STATUSES},
            "extra_failures": len(extra_failures),
        },
        "blocking": [f"{c['id']}: {c['status']} — {c['reason']}" for c in blocking]
                    + [f"{e['id']}: fail — {e['reason']}" for e in extra_failures],
        "checks": checks,
        "extra_records": extra,
        "advisory": [{"id": c["id"], "note": c["reason"], "stale": c["status"] == "advisory-stale"}
                     for c in checks if c["status"] in ("advisory", "advisory-stale")],
        "integrity": {"ok": not problems, "problems": problems},
        "no_go_changes": not routed["checks"],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--run-dir")
    args = ap.parse_args(argv)
    try:
        repo = _state.repo_root(Path(args.repo).resolve())
        run_dir = Path(args.run_dir).resolve() if args.run_dir else _state.default_run_dir(repo)
        result = evaluate(repo, run_dir)
    except _state.StateError as e:
        print(f"verdict.py: {e}", file=sys.stderr)
        return 2
    _state.write_json(run_dir / _state.VERDICT_FILE, result)
    json.dump(result, sys.stdout, indent=2, ensure_ascii=False)
    sys.stdout.write("\n")
    if not result["integrity"]["ok"]:
        return 2
    return 0 if result["verified"] else 1


if __name__ == "__main__":
    sys.exit(main())
