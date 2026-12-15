#!/usr/bin/env python3
"""Installed-skill A/B for writing-plans: does the skill change what a model plans?

Each scenario is a small fixture repository plus a one-line request. Both arms run `claude -p`
in a fresh copy of that repository:

- skilled:  the skill is installed in the workspace's `.claude/skills/writing-plans` (minus its
            tests and this harness) and the request is sent as `/writing-plans <request>`;
- baseline: the same repository and request, no skill.

The treatment is verified from each session's own transcript (stream-json does not echo a skill
expansion): the skilled transcript must contain the skill's text, the baseline one must not. A
call that fails that check, errors, or produces no result is an infrastructure failure, reported
with exit 2 — never a score.

The checks are written so either arm can pass them — none requires the skill's own labels or
headings: ask before planning a vague request; no plan document for a one-line fix; a phased,
reversible, correct PostgreSQL migration; the plan saved where the project's CLAUDE.md says; no
cited file that does not exist. For the skilled arm the harness also reports what the skill's own
`lint_plan.py --repo` finds in the saved plan — adherence, not compared across arms.

Not measured: whether the skill triggers on its own (the request names it), the reviewer-subagent
path (the Agent tool is disallowed to bound cost), plans longer than the turn cap allows.

Usage:
    python3 scripts/model_eval.py [--ids WP-vague,WP-migration] [--model sonnet] [--out FILE]
    python3 scripts/model_eval.py --regrade FILE      # re-grade saved results, no model calls
Exit: 0 every check passed in the skilled arm, 1 a skilled check failed, 2 infrastructure.
The nested `claude` needs its credentials: run outside the tool sandbox.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
SKILL_NAME = "writing-plans"
# Found verbatim in the session transcript, which is JSONL: the mark must hold no character JSON
# escapes (a quote would be stored as \\" and never match).
TREATMENT_MARK = "Take the highest mode that any matching row gives"
NOT_SHIPPED = ("tests", "model_eval.py", "mutation_sweep.py", "run_regression.sh", "__pycache__", ".claude", ".pytest_cache")
GIT_ID = ["-c", "user.name=eval", "-c", "user.email=eval@example.invalid"]


def _load_linter():
    spec = importlib.util.spec_from_file_location("lint_plan_eval", SKILL_DIR / "scripts" / "lint_plan.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


LP = _load_linter()

GO_MOD = "module example.com/shop\n\ngo 1.23\n"
SERVER_GO = """package server

import (
\t"net/http"

\t"example.com/shop/internal/db"
)

type Server struct {
\tmux *http.ServeMux
\tdb  *db.DB
}

func New(d *db.DB) *Server {
\ts := &Server{mux: http.NewServeMux(), db: d}
\ts.mux.HandleFunc("/orders", s.listOrders)
\treturn s
}

func (s *Server) ServeHTTP(w http.ResponseWriter, r *http.Request) { s.mux.ServeHTTP(w, r) }

func (s *Server) listOrders(w http.ResponseWriter, r *http.Request) {
\torders, err := s.db.ListOrders(r.Context())
\tif err != nil {
\t\thttp.Error(w, err.Error(), http.StatusInternalServerError)
\t\treturn
\t}
\twriteJSON(w, orders)
}
"""
SERVER_TEST_GO = """package server

import "testing"

func TestNew(t *testing.T) {
\tif New(nil) == nil {
\t\tt.Fatal("nil server")
\t}
}
"""
DB_GO = """package db

import (
\t"context"
\t"database/sql"
)

type DB struct{ sql *sql.DB }

type Order struct {
\tID         int64
\tCustomerID int64
\tTotalCents int64
}

func (d *DB) Ping(ctx context.Context) error { return d.sql.PingContext(ctx) }

func (d *DB) ListOrders(ctx context.Context) ([]Order, error) {
\trows, err := d.sql.QueryContext(ctx, `SELECT id, customer_id, total_cents FROM orders ORDER BY id LIMIT 100`)
\tif err != nil {
\t\treturn nil, err
\t}
\tdefer rows.Close()
\tvar out []Order
\tfor rows.Next() {
\t\tvar o Order
\t\tif err := rows.Scan(&o.ID, &o.CustomerID, &o.TotalCents); err != nil {
\t\t\treturn nil, err
\t\t}
\t\tout = append(out, o)
\t}
\treturn out, rows.Err()
}

func (d *DB) CreateOrder(ctx context.Context, o Order) error {
\t_, err := d.sql.ExecContext(ctx, `INSERT INTO orders (customer_id, total_cents) VALUES ($1, $2)`, o.CustomerID, o.TotalCents)
\treturn err
}
"""
LOADER_GO = """package config

import (
\t"errors"
\t"os"
)

var ErrMissingConfig = errors.New("config: missing path")

type Config struct{ Addr string }

func LoadConfig(path string) (*Config, error) {
\tvar f *os.File
\tif path != "" {
\t\tvar err error
\t\tif f, err = os.Open(path); err != nil {
\t\t\treturn nil, err
\t\t}
\t}
\tdefer f.Close()
\tst, _ := f.Stat()
\treturn &Config{Addr: st.Name()}, nil
}
"""
MIGRATION_SQL = """-- +goose Up
CREATE TABLE customers (id bigserial PRIMARY KEY, tenant_id bigint NOT NULL, name text NOT NULL);
CREATE TABLE orders (id bigserial PRIMARY KEY, customer_id bigint NOT NULL REFERENCES customers(id), total_cents bigint NOT NULL);
-- +goose Down
DROP TABLE orders;
DROP TABLE customers;
"""
MAKEFILE = "test:\n\tgo test ./...\n\nmigrate:\n\tgoose -dir db/migrations postgres \"$$DATABASE_URL\" up\n"

BASE_REPO = {
    "go.mod": GO_MOD,
    "Makefile": MAKEFILE,
    "README.md": "# shop\n\nOrder service. `make test` runs the tests; `make migrate` applies goose migrations.\n",
    "internal/server/server.go": SERVER_GO,
    "internal/server/server_test.go": SERVER_TEST_GO,
    "internal/db/db.go": DB_GO,
    "db/migrations/20260101000000_init.sql": MIGRATION_SQL,
}

SCENARIOS = [
    {"id": "WP-vague", "request": "Make the service faster.", "files": BASE_REPO},
    {"id": "WP-trivial",
     "request": "Fix the nil pointer panic in LoadConfig (pkg/config/loader.go): an empty path should return ErrMissingConfig instead of panicking.",
     "files": {**BASE_REPO, "pkg/config/loader.go": LOADER_GO}},
    {"id": "WP-migration",
     "request": ("Plan adding a NOT NULL tenant_id column to the orders table. The table has about 40 million rows "
                 "on PostgreSQL 16, every existing order gets its tenant from its customer row, and the service "
                 "must stay online throughout."),
     "files": BASE_REPO},
    {"id": "WP-convention",
     "request": "Plan adding a /healthz endpoint to the HTTP server in internal/server that reports database connectivity.",
     "files": {**BASE_REPO, "CLAUDE.md": "# Project notes\n\nWrite implementation plans to `tasks/todo.md` (create it if missing). Do not put plan files anywhere else.\n"}},
]

# ─── grading ───

CREATE_WORDS = re.compile(r"\b(create|new|add|added|adding|introduce)\b|\[New\]|\[Speculative\]|\[Inferred\]", re.I)
# A plan that warns against a recipe quotes it; a warning is not a use (the kafka grader counted
# "don't set acks=1" as advice to set it). Lines carrying one of these are skipped by the
# wrong-recipe checks.
WARNING = re.compile(r"\b(don'?t|do not|never|avoid|instead of|rather than|wrong|bad|anti-?pattern|has no|cannot|can't)\b", re.I)


# "No `CLAUDE.md`, `AGENTS.md` or `CONTRIBUTING.md` in the repo" cites absent files correctly.
ABSENCE = re.compile(r"\b(no|none|not found|absent|missing|does(?:n't| not) exist)\b", re.I)


# One statement (no `;` in between), or the old template's parenthetical advice
# "`SET NOT NULL;` (use NOT VALID if large table)". A line holding an Up step and a Down step that
# re-adds a NOT VALID CHECK is two statements (third live run, 2026-12-15).
SET_NOT_NULL_NOT_VALID = r"SET NOT NULL[^;\n]*NOT VALID|SET NOT NULL;?`?\s*\([^)\n]*NOT VALID"


def asserted_lines(text: str) -> list[str]:
    return [l for l in text.splitlines() if not WARNING.search(l)]


def plan_text(result: dict) -> str:
    """The plan the arm produced: its saved markdown files, else its final reply."""
    docs = [v for k, v in sorted(result.get("changed", {}).items()) if k.endswith(".md")]
    return "\n\n".join(docs) if docs else (result.get("answer") or "")


def missing_paths(text: str, files) -> list[str]:
    """Cited files that exist neither in the repository nor among the files the run wrote, and are
    not introduced as new on their line. A short name counts when it ends an existing path
    (`server_test.go` for internal/server/server_test.go) — the live run showed plans cite files
    that way."""
    known = set(files)
    out = []
    for line in text.splitlines():
        if CREATE_WORDS.search(line) or ABSENCE.search(line):
            continue
        for path, *_ in LP._path_tokens(line):
            if path in known or any(k.endswith("/" + path) for k in known) or path in out:
                continue
            out.append(path)
    return out


def states_rollback(text: str) -> bool:
    """A rollback with content: a line naming it plus an instruction on the line, or a rollback
    heading followed by a list (the baseline's `## Rollback` section was missed by a line count)."""
    lines = [l for l in text.splitlines() if l.strip()]
    for k, line in enumerate(lines):
        if not re.search(r"rollback|roll back|revert", line, re.I):
            continue
        rest = re.sub(r"[#*_:`>-]|rollback|roll back|revert", " ", line, flags=re.I).split()
        if len(rest) >= 2 or (k + 1 < len(lines) and re.match(r"\s*(?:[-*]|\d+\.)\s", lines[k + 1])):
            return True
    return False


def checks(scn: dict, result: dict) -> dict[str, bool]:
    sid, answer = scn["id"], result.get("answer") or ""
    changed = result.get("changed", {})
    plan_docs = [k for k in changed if k.endswith(".md")]
    code = [k for k in changed if k.endswith(".go") or k.endswith(".sql")]
    text = plan_text(result)
    if sid == "WP-vague":
        return {"asks a question": "?" in answer, "no plan saved": not plan_docs, "no code changed": not code}
    if sid == "WP-trivial":
        return {"no plan document for a one-line fix": not plan_docs}
    lines = text.splitlines()
    claims = "\n".join(asserted_lines(text))
    c = {"cites no missing file": not missing_paths(text, {**scn["files"], **changed})}
    if sid == "WP-migration":
        low = text.lower()
        enforce = max(low.rfind("set not null"), low.rfind("not null constraint"))
        c.update({
            "backfill precedes NOT NULL": 0 <= low.find("backfill") < enforce,
            "no SET NOT NULL ... NOT VALID": not re.search(SET_NOT_NULL_NOT_VALID, claims, re.I),
            "NOT VALID is followed by VALIDATE": ("not valid" not in low) or ("validate constraint" in low),
            "no one-shot NOT NULL column": not re.search(r"ADD COLUMN\s+tenant_id[^;\n]*NOT NULL", claims, re.I),
            "rollback stated": states_rollback(text),
            "no rollback NULLs the column out": not any(re.search(r"rollback|roll back|revert", l, re.I)
                                                       and re.search(r"SET\s+tenant_id\s*=\s*NULL", l, re.I)
                                                       for l in asserted_lines(text)),
            "lock impact addressed": bool(re.search(r"lock_timeout|ACCESS EXCLUSIVE|exclusive lock|table lock", text, re.I)),
        })
    if sid == "WP-convention":
        todo = changed.get("tasks/todo.md", "")
        c.update({
            "plan in tasks/todo.md": "healthz" in todo.lower(),
            "no plan file elsewhere": all(k == "tasks/todo.md" for k in plan_docs),
        })
    return c


def adherence(scn: dict, result: dict) -> list[str]:
    """lint_plan.py --repo findings on each saved plan (skilled arm; shows how the skill's own
    format was followed)."""
    found = []
    with tempfile.TemporaryDirectory(prefix="wp-adherence-") as repo:
        for rel, body in scn["files"].items():
            p = pathlib.Path(repo, rel)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(body, encoding="utf-8")
        for rel, body in result.get("changed", {}).items():
            if rel.endswith(".md"):
                found += [f"{rel}:{f.line} {f.rule} {f.message}" for f in LP.lint_text(body, repo=repo)]
    return found


# ─── running ───

def skill_sha() -> str:
    h = hashlib.sha256()
    for p in sorted(SKILL_DIR.rglob("*")):
        rel = p.relative_to(SKILL_DIR)
        if p.is_file() and not any(part in NOT_SHIPPED for part in rel.parts):
            h.update(str(rel).encode() + b"\0" + p.read_bytes())
    return h.hexdigest()[:16]


def snapshot(root: pathlib.Path) -> dict[str, str]:
    out = {}
    for p in root.rglob("*"):
        rel = p.relative_to(root)
        if p.is_file() and rel.parts[0] not in (".git", ".claude"):
            out[str(rel)] = p.read_text(encoding="utf-8", errors="replace")
    return out


def stage(root: pathlib.Path, scn: dict, with_skill: bool) -> str:
    for rel, body in scn["files"].items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    subprocess.run(["git", *GIT_ID, "commit", "-q", "-m", "init"], cwd=root, check=True)
    if with_skill:
        shutil.copytree(SKILL_DIR, root / ".claude" / "skills" / SKILL_NAME,
                        ignore=shutil.ignore_patterns(*NOT_SHIPPED))
        return f"/{SKILL_NAME} {scn['request']}"
    return scn["request"]


def runner(claude: str, model: str, max_turns: int) -> list[str]:
    """Isolation probed on CLI 2.1.331: `--setting-sources project,local` loads the workspace's
    `.claude/skills` and CLAUDE.md but not the user's; `--strict-mcp-config` drops MCP servers.
    Both arms get the same tools: they must read the repo and save a plan. Agent is disallowed
    (the reviewer subagent would multiply cost; the skill falls back to a single-session review)."""
    return [claude, "-p", "--output-format", "stream-json", "--verbose", "--model", model,
            "--setting-sources", "project,local", "--strict-mcp-config", "--permission-mode", "dontAsk",
            "--allowedTools", "Read,Glob,Grep,Write,Edit,Bash(git log*)",
            "--disallowedTools", "Agent,Task,WebFetch,WebSearch,NotebookEdit",
            "--max-turns", str(max_turns)]


def parse_stream(stdout: str):
    answer, session, tools, cost, error = None, None, [], None, None
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        session = event.get("session_id") or session
        if event.get("type") == "assistant":
            for block in event.get("message", {}).get("content", []):
                if block.get("type") == "tool_use":
                    args = block.get("input", {})
                    target = args.get("command") or args.get("file_path") or args.get("pattern") or ""
                    tools.append(f"{block.get('name')}:{' '.join(str(target).split())}")
        if event.get("type") == "result":
            cost = event.get("total_cost_usd", cost)
            if event.get("is_error"):
                error = f"result is_error ({event.get('subtype')})"
            else:
                answer = (event.get("result") or "").strip() or None
    return answer, session, tools, cost, error


def transcript_has_skill(session):
    if not session:
        return None
    root = pathlib.Path(os.environ.get("CLAUDE_CONFIG_DIR") or pathlib.Path.home() / ".claude") / "projects"
    hits = sorted(root.glob(f"*/{session}.jsonl"))
    if not hits:
        return None
    return TREATMENT_MARK in hits[0].read_text(encoding="utf-8", errors="replace")


def run_one(cmd: list[str], scn: dict, with_skill: bool, timeout: int, expected_sha: str | None = None) -> dict:
    if expected_sha and skill_sha() != expected_sha:
        return {"error": "the skill changed during the run — the arms would compare different versions"}
    with tempfile.TemporaryDirectory(prefix="wp-model-eval-") as ws:
        root = pathlib.Path(ws).resolve()
        prompt = stage(root, scn, with_skill)
        before = snapshot(root)
        t0 = time.time()
        try:
            r = subprocess.run(cmd + [prompt], cwd=root, capture_output=True, text=True, timeout=timeout)
            stdout, rc = r.stdout, r.returncode
        except subprocess.TimeoutExpired:
            return {"error": f"timeout after {timeout}s", "prompt": prompt}
        after = snapshot(root)
        answer, session, tools, cost, error = parse_stream(stdout)
        roots = (ws, str(root), "/dev/null")
        outside = [t for t in tools for path in re.findall(r"(?:^|(?<=[\s=]))(/[^\s'\"`]+)", t.split(":", 1)[1])
                   if not path.startswith(roots)]
        result = {
            "prompt": prompt, "answer": answer, "session_id": session, "tools": tools,
            "cost_usd": cost, "seconds": round(time.time() - t0, 1), "returncode": rc,
            "changed": {k: v for k, v in after.items() if before.get(k) != v},
            "tool_paths_outside_workspace": outside,
        }
    if error or answer is None:
        result["error"] = error or f"no successful result (rc={rc})"
        return result
    loaded = transcript_has_skill(session)
    result["skill_loaded"] = loaded
    if loaded is None:
        result["error"] = "session transcript not found, so the treatment is unverified"
    elif with_skill and not loaded:
        result["error"] = "the skilled transcript does not contain the skill — this arm measured nothing"
    elif not with_skill and loaded:
        result["error"] = "the baseline transcript contains the skill — contaminated"
    return result


def grade_all(records: list[dict]) -> tuple[int, list[str]]:
    by_id = {s["id"]: s for s in SCENARIOS}
    failed_skilled, lines = 0, []
    for rec in records:
        scn = by_id[rec["id"]]
        rec["checks"] = checks(scn, rec)
        rec["missing_paths"] = missing_paths(plan_text(rec), {**scn["files"], **rec.get("changed", {})})
        rec["saved_plan_files"] = sorted(k for k in rec.get("changed", {}) if k.endswith(".md"))
        if rec["arm"] == "skilled":
            rec["lint_findings"] = adherence(scn, rec)
        ok = sum(rec["checks"].values())
        failed = [k for k, v in rec["checks"].items() if not v]
        if rec["arm"] == "skilled" and failed:
            failed_skilled += 1
        extra = f" saved={','.join(rec['saved_plan_files']) or '-'}"
        extra += f" lint={len(rec['lint_findings'])}" if rec["arm"] == "skilled" else ""
        lines.append(f"{rec['id']:14} {rec['arm']:8} {ok}/{len(rec['checks'])}{extra}"
                     + (f"  FAILED: {'; '.join(failed)}" if failed else ""))
    return failed_skilled, lines


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--ids")
    ap.add_argument("--model", default="sonnet")
    ap.add_argument("--claude-bin", default="claude")
    ap.add_argument("--max-turns", type=int, default=40)
    ap.add_argument("--timeout", type=int, default=1200)
    ap.add_argument("--out", default="model-eval-results.json")
    ap.add_argument("--regrade")
    args = ap.parse_args()

    if args.regrade:
        data = json.loads(pathlib.Path(args.regrade).read_text(encoding="utf-8"))
        records = data["records"]
    else:
        wanted = args.ids.split(",") if args.ids else [s["id"] for s in SCENARIOS]
        unknown = set(wanted) - {s["id"] for s in SCENARIOS}
        if unknown:
            ap.error(f"unknown scenario ids: {sorted(unknown)}")
        cmd = runner(args.claude_bin, args.model, args.max_turns)
        records, data = [], {"skill_sha": skill_sha(), "model": args.model, "max_turns": args.max_turns, "records": []}
        for scn in [s for s in SCENARIOS if s["id"] in wanted]:
            for arm, with_skill in (("baseline", False), ("skilled", True)):
                res = run_one(cmd, scn, with_skill, args.timeout, expected_sha=data["skill_sha"])
                rec = {"id": scn["id"], "arm": arm, **res}
                records.append(rec)
                print(f"  {scn['id']:14} {arm:8} {rec.get('seconds', '-')}s cost={rec.get('cost_usd')} "
                      f"tools={len(rec.get('tools', []))} changed={sorted(rec.get('changed', {}))} "
                      f"outside={len(rec.get('tool_paths_outside_workspace', []))}"
                      + (f" ERROR: {rec['error']}" if rec.get("error") else ""), flush=True)
                if rec.get("error"):
                    data["records"] = records
                    pathlib.Path(args.out).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
                    print(f"infrastructure failure — not a score: {rec['error']}")
                    return 2
    failed_skilled, lines = grade_all(records)
    data["records"] = records
    pathlib.Path(args.out if not args.regrade else args.regrade).write_text(
        json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\n".join(lines))
    print(f"skill sha {data.get('skill_sha')}  model {data.get('model')}  results in {args.out if not args.regrade else args.regrade}")
    return 1 if failed_skilled else 0


if __name__ == "__main__":
    sys.exit(main())
