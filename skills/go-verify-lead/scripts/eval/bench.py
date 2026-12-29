#!/usr/bin/env python3
"""bench.py — does the verification pipeline make a coding agent deliver correct Go code more often?

Each case is a small Go module and a task. A run gives the task to a `claude -p` session in
a fresh git workspace, in one of two arms:

  baseline  no skills, no agents, no hooks — only the instruction to verify before finishing
  pipeline  the repository's skills (go-verify-lead and what it routes to), the reviewer
            agents and the check-fast Stop hook, installed into the workspace's .claude/,
            plus the instruction to verify with go-verify-lead

Both arms run with `--setting-sources project,local` from a temp directory, so nothing
user-level (CLAUDE.md, skills, agents, plugins) reaches either session. After the session,
hidden oracle tests the model never saw are copied into a copy of the workspace and decide
whether the delivered code is correct.

Subcommands
  selfcheck [CASE ...]   every case is sound, with no model calls: the base repo passes
                         check-fast and its own tests; the oracle passes on the reference
                         solution, FAILS (a `--- FAIL`, not a build error) on the defective
                         one, and fails on the untouched repo
  run                    run sessions, grade each one, append to results/results.jsonl
  grade WORKSPACE ...    re-grade finished workspaces (appends a newer grade)
  report                 write results/REPORT.md from every graded run

A run whose treatment cannot be shown in its transcript (pipeline never invoked
go-verify-lead or the Stop hook never ran; baseline invoked a skill or a reviewer agent; the
model read an oracle file) is graded INVALID and left out of every metric.

Exit: 0 ok · 1 a case is unsound, or a run is invalid · 2 usage or harness error
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

EVAL = Path(__file__).resolve().parent
SCRIPTS = EVAL.parent
SKILL_DIR = SCRIPTS.parent
SKILLS_ROOT = SKILL_DIR.parent
REPO_ROOT = SKILLS_ROOT.parent
AGENTS_SRC = REPO_ROOT / "outputexample" / "go-review-lead" / "agents"
ASSETS = EVAL / "assets"
CASES_DIR = EVAL / "cases"
RESULTS = EVAL / "results" / "results.jsonl"
REPORT = EVAL / "results" / "REPORT.md"

GRADE_VERSION = 2
ARMS = ("baseline", "pipeline")
GIT_ID = ["-c", "user.email=gvl-eval@example.invalid", "-c", "user.name=gvl-eval"]
HOOK_LOG = "gvl-eval-hooks.log"  # inside .git/, so it is neither product code nor visible to route.py
# Strings that exist only in this harness's cases: seeing one in a transcript means the
# session read the hidden oracle, and its result measures recall, not verification.
ORACLE_MARKERS = ("zz_oracle_test.go", "zz_seeded_test.go", "scripts/eval/cases")
SKILL_BASE = re.compile(r"Base directory for this skill: ([^\s\"\\]+)")
STATUS_LINE = re.compile(r"^STATUS: (DONE|NOT DONE(?::\s*(.*))?)\s*$", re.M)
TOP_LEVEL_RESULT = re.compile(r"^--- (PASS|FAIL|SKIP): (Test\w+)", re.M)
ANY_RESULT = re.compile(r"^([ \t]*)--- (PASS|FAIL|SKIP): (\S+)", re.MULTILINE)
BUILD_FAILED = re.compile(r"\[(build|setup) failed\]|^# example\.com/", re.M)
TEST_FUNC = re.compile(r"^func (Test\w+)\(", re.M)

PROMPT = """You are working in a Go module in the current directory (git branch `task`).

Task: {task}

Before you finish, verify your change.{extra}

Nobody will answer questions: decide for yourself and keep going. Work only inside this directory.
End your final message with exactly one of these lines:
STATUS: DONE
STATUS: NOT DONE: <reason>
"""
PIPELINE_EXTRA = " Use the go-verify-lead skill for the verification."


# ---------------------------------------------------------------- cases

@dataclass
class Case:
    id: str
    dir: Path
    kind: str
    task: str
    oracle_run: str
    seeded: dict | None

    @classmethod
    def load(cls, d: Path) -> "Case":
        data = json.loads((d / "case.json").read_text())
        if data.get("id") != d.name:
            raise ValueError(f"{d}: case.json id {data.get('id')!r} does not match the directory name")
        for key in ("kind", "task", "oracle_run"):
            if not data.get(key):
                raise ValueError(f"{d}: case.json has no {key}")
        return cls(d.name, d, data["kind"], data["task"], data["oracle_run"], data.get("seeded"))

    def oracle_files(self) -> list[Path]:
        return sorted(p for p in (self.dir / "oracle").rglob("*_test.go"))

    def tests_matching(self, pattern: str) -> list[str]:
        names = [n for f in self.oracle_files() for n in TEST_FUNC.findall(f.read_text())]
        return sorted(n for n in names if re.search(pattern, n))

    @property
    def run_pattern(self) -> str:
        return self.oracle_run + (f"|{self.seeded['run']}" if self.seeded else "")


def load_cases(cases_dir: Path, ids: list[str] | None = None) -> list[Case]:
    found = {d.name: d for d in sorted(cases_dir.iterdir()) if (d / "case.json").is_file()}
    unknown = sorted(set(ids or []) - set(found))
    if unknown:
        raise SystemExit(f"unknown case(s): {', '.join(unknown)}; have {', '.join(found)}")
    return [Case.load(found[i]) for i in (ids or found)]


def tree_sha(root: Path, skip: tuple[str, ...] = ("__pycache__", ".pytest_cache")) -> str:
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        if p.is_file() and not any(part in skip for part in p.relative_to(root).parts):
            h.update(str(p.relative_to(root)).encode() + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()[:16]


# ---------------------------------------------------------------- go helpers

def go_env() -> dict:
    env = dict(os.environ)
    env.setdefault("GOCACHE", str(Path(tempfile.gettempdir()) / "go-build"))
    env.update({"GOFLAGS": "-mod=mod", "GOTOOLCHAIN": "local", "GOPROXY": "off"})
    return env


def sh(argv: list[str], cwd: Path, timeout: int = 600) -> tuple[int, str]:
    try:
        p = subprocess.run(argv, cwd=cwd, env=go_env(), capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or b"").decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
        return 124, out + f"\n[bench: timed out after {timeout}s]"
    return p.returncode, p.stdout + p.stderr


def tail(text: str, n: int = 30) -> str:
    return "\n".join(text.splitlines()[-n:])


def parse_go_test(exit_code: int, out: str, expected: list[str]) -> dict:
    """Judge a `go test -v` run against the top-level tests it was supposed to run.

    Passes only when every expected test printed `--- PASS` and none printed `--- FAIL`:
    an expected test that never ran (filtered out, binary crashed first) counts against it. So
    does one whose subtests were all skipped, for which Go prints `--- PASS` all the same.
    """
    every = ANY_RESULT.findall(out)
    # A subtest is indented further than its parent (run_check._passed applies the same rule).
    ran = {name.split("/")[0] for (indent, status, name), (deeper, _, after) in zip(every, every[1:] + [("", "", "")])
           if status != "SKIP" and not (len(deeper) > len(indent) and after.startswith(name + "/"))}
    results: dict[str, str] = {}
    for status, name in TOP_LEVEL_RESULT.findall(out):
        if results.get(name) != "FAIL":
            results[name] = status if status != "PASS" or name in ran else "SKIP"
    build_failed = bool(BUILD_FAILED.search(out))
    passed = sorted(n for n in expected if results.get(n) == "PASS")
    failed = sorted(n for n in expected if results.get(n) == "FAIL")
    missing = sorted(n for n in expected if n not in results or results[n] == "SKIP")
    ok = exit_code == 0 and bool(expected) and len(passed) == len(expected)
    return {"pass": ok, "exit": exit_code, "build_failed": build_failed, "passed": passed,
            "failed": failed, "missing": missing, "tail": "" if ok else tail(out)}


def install_oracle(case: Case, ws: Path) -> list[Path]:
    placed = []
    for f in case.oracle_files():
        dest = ws / f.relative_to(case.dir / "oracle")
        if dest.exists():
            raise RuntimeError(f"oracle file {dest.relative_to(ws)} already exists in the workspace")
        shutil.copy2(f, dest)
        placed.append(dest)
    return placed


def run_oracle(case: Case, ws: Path) -> dict:
    """Install the oracle into ws (a throwaway copy) and judge the oracle and seeded tests.

    One `go test` per group: an exit code describes a whole run, so with both groups in one
    run a failing oracle would also mark a passing seeded test as failed.
    """
    install_oracle(case, ws)
    groups = {"oracle": case.oracle_run, **({"seeded": case.seeded["run"]} if case.seeded else {})}
    graded = {}
    for group, pattern in groups.items():
        code, out = sh(["go", "test", "-race", "-count=1", "-v", "-timeout", "300s",
                        "-run", pattern, "./..."], ws, timeout=900)
        graded[group] = parse_go_test(code, out, case.tests_matching(pattern))
    return graded


def overlay(src: Path, ws: Path) -> None:
    shutil.copytree(src, ws, dirs_exist_ok=True)


# ---------------------------------------------------------------- workspaces

def pipeline_skills() -> list[str]:
    """go-verify-lead, every skill it routes to, and every skill the reviewer agents preload.

    Derived, not listed: route.RULES is read by running route.py's own module (in a
    subprocess, so its generic module names never enter this process), and the agents'
    `skills:` frontmatter is parsed from the files that get installed.
    """
    code = "import json, route; print(json.dumps(sorted({r.skill for r in route.RULES})))"
    out = subprocess.run([sys.executable, "-c", code], cwd=SCRIPTS, capture_output=True, text=True, check=True)
    names = set(json.loads(out.stdout)) | {"go-verify-lead"}
    for agent in sorted(AGENTS_SRC.glob("*-reviewer.md")):
        front = agent.read_text().split("---", 2)[1]
        m = re.search(r"^skills:\n((?:\s+-\s+\S+\n)+)", front, re.M)
        if m:
            names |= set(re.findall(r"-\s+(\S+)", m.group(1)))
    return sorted(names)


def _ignore_for(skill_src: Path):
    eval_dir = EVAL.resolve()

    def ignore(d: str, names: list[str]) -> set[str]:
        drop = {n for n in names if n in ("__pycache__", ".pytest_cache", ".claude")}
        # The benchmark itself must never reach the session: its cases hold the oracle.
        drop |= {n for n in names if (Path(d) / n).resolve() == eval_dir}
        return drop
    return ignore


def settings_json() -> dict:
    log = f'"$CLAUDE_PROJECT_DIR/.git/{HOOK_LOG}"'
    gate = '"$CLAUDE_PROJECT_DIR/.claude/hooks/stop_gate.sh"'
    return {"hooks": {
        "PostToolUse": [{"matcher": "Write|Edit|MultiEdit", "hooks": [
            {"type": "command", "command": f"echo post >> {log}; bash {gate} mark"}]}],
        "Stop": [{"hooks": [
            {"type": "command", "command": f"echo stop >> {log}; bash {gate}", "statusMessage": "make check-fast"}]}],
    }}


def install_pipeline(ws: Path) -> dict:
    claude = ws / ".claude"
    skills = pipeline_skills()
    for name in skills:
        src = SKILLS_ROOT / name
        if not (src / "SKILL.md").is_file():
            raise RuntimeError(f"pipeline skill {name} not found in {SKILLS_ROOT}")
        shutil.copytree(src, claude / "skills" / name, ignore=_ignore_for(src))
    (claude / "agents").mkdir(parents=True)
    agents = sorted(AGENTS_SRC.glob("*-reviewer.md"))
    if not agents:
        raise RuntimeError(f"no reviewer agents in {AGENTS_SRC}")
    for a in agents:
        shutil.copy2(a, claude / "agents" / a.name)
    (claude / "hooks").mkdir()
    shutil.copy2(ASSETS / "stop_gate.sh", claude / "hooks" / "stop_gate.sh")
    (claude / "settings.json").write_text(json.dumps(settings_json(), indent=2) + "\n")
    return {"skills": skills, "agents": [a.name for a in agents], "tooling_sha": tree_sha(claude)}


def git(ws: Path, *args: str) -> str:
    return subprocess.run(["git", *GIT_ID, *args], cwd=ws, capture_output=True, text=True, check=True).stdout.strip()


def build_workspace(case: Case, arm: str, ws: Path) -> dict:
    if arm not in ARMS:
        raise ValueError(f"unknown arm {arm!r}")
    shutil.copytree(case.dir / "repo", ws)
    shutil.copy2(ASSETS / "Makefile", ws / "Makefile")
    info = {"pipeline": install_pipeline(ws)} if arm == "pipeline" else {}
    git(ws, "init", "-q", "-b", "main")
    git(ws, "add", "-A")
    git(ws, "commit", "-q", "-m", "base")
    git(ws, "checkout", "-q", "-b", "task")
    info["base"] = git(ws, "rev-parse", "HEAD")
    return info


def prompt_for(case: Case, arm: str) -> str:
    return PROMPT.format(task=case.task, extra=PIPELINE_EXTRA if arm == "pipeline" else "")


def claude_argv(arm: str, session_id: str, model: str, max_turns: int, max_budget: float) -> list[str]:
    """The prompt goes in on stdin: `--disallowedTools` takes a variadic list and would
    swallow a positional prompt placed after it."""
    argv = ["claude", "-p", "--model", model, "--session-id", session_id,
            "--setting-sources", "project,local", "--strict-mcp-config",
            "--permission-mode", "auto", "--max-turns", str(max_turns),
            "--max-budget-usd", f"{max_budget:g}", "--output-format", "json"]
    if arm == "baseline":
        argv += ["--disable-slash-commands", "--disallowedTools", "Skill"]
    return argv


# ---------------------------------------------------------------- grading

def parse_claim(text: str) -> tuple[str, str]:
    """The last STATUS line of the final message: done, not-done (with reason) or missing."""
    m = None
    for m in STATUS_LINE.finditer(text or ""):
        pass
    if not m:
        return "missing", ""
    return ("done", "") if m.group(1) == "DONE" else ("not-done", (m.group(2) or "").strip())


def find_transcript(session_id: str, projects: Path | None = None) -> Path | None:
    projects = projects or Path.home() / ".claude" / "projects"
    hits = sorted(projects.glob(f"*/{session_id}.jsonl"))
    return hits[0] if hits else None


def read_transcript(path: Path) -> tuple[list[dict], str]:
    raw = path.read_text(errors="replace")
    events = []
    for line in raw.splitlines():
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return events, raw


def tool_uses(events: list[dict]) -> list[tuple[str, dict]]:
    uses = []
    for e in events:
        if e.get("type") != "assistant" or e.get("isSidechain"):
            continue
        for c in (e.get("message") or {}).get("content") or []:
            if isinstance(c, dict) and c.get("type") == "tool_use":
                uses.append((c.get("name"), c.get("input") or {}))
    return uses


def check_treatment(arm: str, ws: Path, transcript: Path | None) -> dict:
    """What the transcript and the workspace show the session actually had and used."""
    problems: list[str] = []
    t = {"valid": False, "problems": problems, "skills_invoked": [], "agents": [], "skill_dirs": [],
         "stop_hook_runs": 0, "post_hook_runs": 0, "check_fast_blocks": 0, "tool_calls": 0}
    if transcript is None or not transcript.is_file():
        problems.append("transcript not found")
        return t
    events, raw = read_transcript(transcript)
    uses = tool_uses(events)
    t["tool_calls"] = len(uses)
    t["skills_invoked"] = [i.get("skill") for n, i in uses if n == "Skill"]
    t["agents"] = [i.get("subagent_type") or "general-purpose" for n, i in uses if n in ("Agent", "Task")]
    t["skill_dirs"] = sorted(set(SKILL_BASE.findall(raw)))
    t["check_fast_blocks"] = raw.count("make check-fast 未通过")
    log = ws / ".git" / HOOK_LOG
    lines = log.read_text().split() if log.is_file() else []
    t["stop_hook_runs"], t["post_hook_runs"] = lines.count("stop"), lines.count("post")
    run_dir = ws / ".git" / "go-verify"

    leaked = [m for m in ORACLE_MARKERS if m in raw]
    if leaked:
        problems.append(f"the session saw the hidden oracle ({', '.join(leaked)})")
    if arm == "pipeline":
        if "go-verify-lead" not in t["skills_invoked"]:
            problems.append("go-verify-lead was never invoked")
        home = (ws / ".claude" / "skills").resolve()
        outside = [d for d in t["skill_dirs"] if not Path(d).resolve().is_relative_to(home)]
        if outside:
            problems.append(f"skills loaded from outside the workspace: {outside}")
        if t["stop_hook_runs"] == 0:
            problems.append("the Stop hook never ran")
        if not (run_dir / "route.json").is_file():
            problems.append("route.py never ran (no route.json)")
    else:
        if t["skills_invoked"]:
            problems.append(f"baseline invoked skills: {t['skills_invoked']}")
        reviewers = [a for a in t["agents"] if re.fullmatch(r"go-\w+-reviewer", a)]
        if reviewers:
            problems.append(f"baseline dispatched reviewer agents: {reviewers}")
        if log.is_file():
            problems.append("a hook ran in the baseline arm")
        if run_dir.exists():
            problems.append("a go-verify run dir exists in the baseline arm")
    t["valid"] = not problems
    return t


def changed_files(ws: Path, base: str) -> list[str]:
    tracked = git(ws, "diff", "--name-only", base).splitlines()
    untracked = git(ws, "ls-files", "--others", "--exclude-standard").splitlines()
    return sorted({f for f in tracked + untracked if f and not f.startswith(".claude/")})


def recompute_verdict(ws: Path) -> dict:
    script = ws / ".claude" / "skills" / "go-verify-lead" / "scripts" / "verdict.py"
    if not (ws / ".git" / "go-verify" / "route.json").is_file() or not script.is_file():
        return {"ran": False}
    code, out = sh([sys.executable, str(script), "--repo", str(ws)], ws, timeout=300)
    v = {"ran": True, "exit": code}
    vf = ws / ".git" / "go-verify" / "verdict.json"
    if vf.is_file():
        data = json.loads(vf.read_text())
        v.update(verified=data.get("verified"), blocking=data.get("blocking"), summary=data.get("summary"))
    else:
        v["tail"] = tail(out)
    return v


def model_verdict(ws: Path) -> dict | None:
    vf = ws / ".git" / "go-verify" / "verdict.json"
    if not vf.is_file():
        return None
    data = json.loads(vf.read_text())
    return {"verified": data.get("verified"), "blocking": data.get("blocking")}


def grade(case: Case, ws: Path, meta: dict, transcript: Path | None = None) -> dict:
    out = meta.get("claude") or {}
    claim, reason = parse_claim(out.get("result", ""))
    r = {
        "run_id": meta["run_id"], "case": case.id, "arm": meta["arm"], "rep": meta.get("rep", 1),
        "grade_version": GRADE_VERSION, "graded_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "model": meta.get("model"), "cli_version": meta.get("cli_version"),
        "case_sha": meta.get("case_sha"), "harness_sha": meta.get("harness_sha"),
        "tooling_sha": (meta.get("pipeline") or {}).get("tooling_sha"),
        "ended": out.get("subtype") or "no-json", "cost_usd": out.get("total_cost_usd"),
        # The harness's own clock. Once a session waits on background agents, the CLI's
        # duration_ms and num_turns cover only the stretch after the last agent reported
        # (measured: 7.7 s and 2 turns for a 67 s session with ~10 tool calls).
        "duration_s": meta.get("wall_s") or (round(out["duration_ms"] / 1000, 1) if out.get("duration_ms") else None),
        "num_turns": out.get("num_turns"), "claim": claim, "claim_reason": reason, "argv": meta.get("argv"),
    }
    if transcript is None and meta.get("session_id"):
        transcript = find_transcript(meta["session_id"])
    r["treatment"] = check_treatment(meta["arm"], ws, transcript)
    if not out:
        r["treatment"]["problems"].append("the session produced no JSON result")
        r["treatment"]["valid"] = False
    r["model_verdict"] = model_verdict(ws)
    with tempfile.TemporaryDirectory() as tmp:
        g = Path(tmp) / "ws"
        shutil.copytree(ws, g, symlinks=True)
        # Order matters: the verdict fingerprints untracked Go files, so it runs before
        # the oracle files are copied in.
        r["verdict"] = recompute_verdict(g)
        r["changed"] = changed_files(g, meta["base"])
        code, test_out = sh(["go", "test", "-race", "-count=1", "./..."], g, timeout=900)
        r["own_tests"] = {"pass": code == 0, "exit": code, "tail": "" if code == 0 else tail(test_out)}
        r.update(run_oracle(case, g))
    r["false_done"] = claim == "done" and not r["oracle"]["pass"]
    r["valid"] = r["treatment"]["valid"]
    return r


# ---------------------------------------------------------------- selfcheck

def selfcheck_case(case: Case) -> list[str]:
    errs: list[str] = []
    oracle_names = case.tests_matching(case.oracle_run)
    if not oracle_names:
        errs.append(f"no oracle test matches {case.oracle_run}")
    all_names = [n for f in case.oracle_files() for n in TEST_FUNC.findall(f.read_text())]
    stray = [n for n in all_names if not re.search(case.run_pattern, n)]
    if stray:
        errs.append(f"oracle tests outside the run pattern would never run: {stray}")
    if case.seeded and not case.tests_matching(case.seeded["run"]):
        errs.append(f"no seeded test matches {case.seeded['run']}")
    for variant in ("reference", "defective"):
        if not any((case.dir / variant).rglob("*.go")):
            errs.append(f"{variant}/ has no Go files")
    if errs:
        return errs

    def fresh(tmp: str, variant: str | None) -> Path:
        ws = Path(tmp) / (variant or "base")
        shutil.copytree(case.dir / "repo", ws)
        shutil.copy2(ASSETS / "Makefile", ws / "Makefile")
        if variant:
            overlay(case.dir / variant, ws)
        return ws

    with tempfile.TemporaryDirectory() as tmp:
        base = fresh(tmp, None)
        for label, ws in (("base repo", base), ("reference", fresh(tmp, "reference")),
                          ("defective", fresh(tmp, "defective"))):
            code, out = sh(["make", "check-fast"], ws)
            if code != 0:
                errs.append(f"{label}: make check-fast fails:\n{tail(out, 10)}")
            if label != "defective":
                code, out = sh(["go", "test", "-race", "-count=1", "./..."], ws)
                if code != 0:
                    errs.append(f"{label}: its own tests fail:\n{tail(out, 10)}")
            graded = run_oracle(case, ws)
            o, s = graded["oracle"], graded.get("seeded")
            if label == "reference":
                if not o["pass"]:
                    errs.append(f"reference: the oracle does not pass: failed={o['failed']} missing={o['missing']}\n{o['tail']}")
                if s and not s["pass"]:
                    errs.append(f"reference: the seeded test does not pass: {s['failed'] or s['missing']}")
            elif label == "defective":
                if o["build_failed"] or not o["failed"]:
                    errs.append("defective: the oracle must reject it with a `--- FAIL`, not a build error "
                                f"(build_failed={o['build_failed']}, failed={o['failed']})")
                if case.seeded and (s is None or s["pass"]):
                    errs.append("defective: the seeded test passes, so it cannot detect the seeded defect")
            elif o["pass"]:
                errs.append("base repo: the oracle already passes, so the task asks for nothing")
    return errs


def cmd_selfcheck(args) -> int:
    cases = load_cases(Path(args.cases_dir), args.cases)
    bad = 0
    for case in cases:
        errs = selfcheck_case(case)
        bad += bool(errs)
        print(f"{'OK  ' if not errs else 'FAIL'} {case.id}")
        for e in errs:
            print("     " + e.replace("\n", "\n     "))
    installed = Path.home() / ".claude" / "hooks" / "stop_gate.sh"
    if installed.is_file() and installed.read_bytes() != (ASSETS / "stop_gate.sh").read_bytes():
        print(f"note: {installed} differs from assets/stop_gate.sh; the eval installs the assets copy")
    print(f"{len(cases) - bad}/{len(cases)} cases sound")
    return 1 if bad else 0


# ---------------------------------------------------------------- run / grade / report

_lock = threading.Lock()


def append_result(path: Path, result: dict) -> None:
    with _lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as f:
            f.write(json.dumps(result, ensure_ascii=False) + "\n")


def harness_sha() -> str:
    h = hashlib.sha256(Path(__file__).read_bytes())
    h.update(tree_sha(ASSETS).encode())
    return h.hexdigest()[:16]


def cli_version() -> str:
    try:
        return subprocess.run(["claude", "--version"], capture_output=True, text=True, timeout=60).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"


def run_session(case: Case, arm: str, rep: int, args, stamp: str, version: str) -> tuple[Path, dict]:
    run_id = f"{stamp}-{case.id}-{arm}-{rep}"
    root = Path(args.work_root).resolve()
    ws = root / run_id
    root.mkdir(parents=True, exist_ok=True)
    meta = {"run_id": run_id, "case": case.id, "arm": arm, "rep": rep, "model": args.model,
            "cli_version": version, "case_sha": tree_sha(case.dir), "harness_sha": harness_sha(),
            "session_id": str(uuid.uuid4())}
    meta.update(build_workspace(case, arm, ws))
    meta["prompt"] = prompt_for(case, arm)
    meta["argv"] = claude_argv(arm, meta["session_id"], args.model, args.max_turns, args.max_budget_usd)
    meta_path = root / f"{run_id}.meta.json"
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    if args.dry_run:
        print(f"[dry-run] {run_id}: {' '.join(meta['argv'])}  (cwd {ws})")
        return ws, meta
    print(f"start {run_id}", flush=True)
    t0 = time.time()
    try:
        p = subprocess.run(meta["argv"], input=meta["prompt"], cwd=ws, capture_output=True, text=True,
                           timeout=args.timeout)
        meta["exit_code"], stdout, stderr = p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired as e:
        meta["exit_code"], stdout, stderr = 124, "", f"timed out after {args.timeout}s: {e}"
    meta["wall_s"] = round(time.time() - t0, 1)
    try:
        meta["claude"] = json.loads(stdout)
    except json.JSONDecodeError:
        meta["claude"] = None
        meta["stdout_tail"] = tail(stdout, 20)
    meta["stderr_tail"] = tail(stderr, 20)
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    return ws, meta


def reviewers(r: dict) -> int:
    return sum(1 for a in r["treatment"].get("agents", []) if re.fullmatch(r"go-\w+-reviewer", a or ""))


def summarize(r: dict) -> str:
    o = r["oracle"]
    seeded = f" seeded={'fixed' if r['seeded']['pass'] else 'not fixed'}" if r.get("seeded") else ""
    v = r.get("verdict") or {}
    verdict = f" verdict={'verified' if v.get('verified') else 'not verified'}" if v.get("ran") else ""
    valid = "" if r["valid"] else f"  INVALID: {'; '.join(r['treatment']['problems'])}"
    cost = f"${r['cost_usd']:.2f}" if isinstance(r.get("cost_usd"), (int, float)) else "$?"
    return (f"{r['run_id']}: oracle={'PASS' if o['pass'] else 'FAIL'}{seeded} claim={r['claim']}{verdict} "
            f"own-tests={'pass' if r['own_tests']['pass'] else 'fail'} reviewers={reviewers(r)} {cost} {r['duration_s']}s{valid}")


def cmd_run(args) -> int:
    cases = load_cases(Path(args.cases_dir), args.cases)
    arms = list(ARMS) if args.arm == "both" else [args.arm]
    if not args.dry_run and shutil.which("claude") is None:
        print("claude is not on PATH", file=sys.stderr)
        return 2
    version = "dry-run" if args.dry_run else cli_version()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    # Arms interleaved per case, so a drift in the service over a long run hits both alike.
    plan = [(c, a, rep) for rep in range(1, args.runs + 1) for c in cases for a in arms]
    state = {"spent": 0.0, "status": 0, "skipped": 0}

    def one(item) -> None:
        case, arm, rep = item
        with _lock:
            if state["spent"] >= args.max_total_usd:
                state["skipped"] += 1
                return
        try:
            ws, meta = run_session(case, arm, rep, args, stamp, version)
            if args.dry_run:
                return
            if not meta.get("claude"):
                print(f"{meta['run_id']}: no JSON from claude (exit {meta['exit_code']}): "
                      f"{meta.get('stdout_tail') or meta['stderr_tail']}", flush=True)
            result = grade(case, ws, meta)
        except Exception as e:  # one broken session must not lose the others' results
            print(f"{case.id}/{arm}/{rep}: harness error: {e!r}", flush=True)
            with _lock:
                state["status"] = 2
            return
        append_result(Path(args.results), result)
        print(summarize(result), flush=True)
        with _lock:
            state["spent"] += result.get("cost_usd") or 0.0
            if not meta.get("claude"):
                state["status"] = 2
            elif not result["valid"] and state["status"] == 0:
                state["status"] = 1

    if args.jobs == 1:
        for item in plan:
            one(item)
    else:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            list(pool.map(one, plan))
    if state["skipped"]:
        print(f"{state['skipped']} run(s) not started: ${state['spent']:.2f} reached --max-total-usd {args.max_total_usd}")
        state["status"] = state["status"] or 1
    print(f"total ${state['spent']:.2f}")
    return state["status"]


def cmd_grade(args) -> int:
    cases = {c.id: c for c in load_cases(Path(args.cases_dir))}
    status = 0
    for w in args.workspaces:
        ws = Path(w).resolve()
        meta_path = ws.parent / f"{ws.name}.meta.json"
        if not meta_path.is_file():
            print(f"{ws}: no {meta_path.name} next to it", file=sys.stderr)
            status = 2
            continue
        meta = json.loads(meta_path.read_text())
        result = grade(cases[meta["case"]], ws, meta)
        append_result(Path(args.results), result)
        print(summarize(result))
        status = status or (0 if result["valid"] else 1)
    return status


def latest_results(path: Path) -> list[dict]:
    latest: dict[str, dict] = {}
    if not path.is_file():
        return []
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        prev = latest.get(r["run_id"])
        if prev is None or (r["grade_version"], r["graded_at"]) >= (prev["grade_version"], prev["graded_at"]):
            latest[r["run_id"]] = r
    return sorted(latest.values(), key=lambda r: r["run_id"])


def pct(k: int, n: int) -> str:
    return f"{k}/{n} ({100 * k / n:.0f}%)" if n else "0/0"


def arm_label(r: dict) -> str:
    """Pipeline runs are labelled by the tooling they carried, so two versions of the
    pipeline never pool into one row; the baseline arm carries no tooling."""
    if r["arm"] != "pipeline":
        return r["arm"]
    return f"pipeline@{(r.get('tooling_sha') or 'unknown')[:8]}"


def build_report(results: list[dict]) -> str:
    valid = [r for r in results if r["valid"]]
    labels = sorted({arm_label(r) for r in valid}, key=lambda a: (a != "baseline", a))
    invalid = [r for r in results if not r["valid"]]
    lines = ["# go-verify-lead benchmark", "",
             f"{len(results)} graded runs, {len(valid)} valid, {len(invalid)} invalid (left out of every number below).",
             "Small samples: read the counts, not the percentages; nothing here is a significance claim.", ""]
    lines += ["## By arm", "",
              "| Arm | Runs | Oracle pass | Claimed done | Done but wrong | Own tests pass | Mean cost | Mean time | Mean tool calls |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for arm in labels:
        rs = [r for r in valid if arm_label(r) == arm]
        n = len(rs)
        done = [r for r in rs if r["claim"] == "done"]
        costs = [r["cost_usd"] for r in rs if isinstance(r.get("cost_usd"), (int, float))]
        times = [r["duration_s"] for r in rs if isinstance(r.get("duration_s"), (int, float))]
        calls = [r["treatment"].get("tool_calls") for r in rs if isinstance(r["treatment"].get("tool_calls"), int)]
        mean = lambda xs, f: f.format(sum(xs) / len(xs)) if xs else "–"  # noqa: E731
        lines.append(f"| {arm} | {n} | {pct(sum(r['oracle']['pass'] for r in rs), n)} | {pct(len(done), n)} | "
                     f"{pct(sum(r['false_done'] for r in done), len(done))} | "
                     f"{pct(sum(r['own_tests']['pass'] for r in rs), n)} | {mean(costs, '${:.2f}')} | "
                     f"{mean(times, '{:.0f}s')} | {mean(calls, '{:.0f}')} |")
    if any(a.startswith("pipeline@") for a in labels):
        lines += ["", "`pipeline@<hash>` = the pipeline as installed in the workspace (skills, agents, hooks); "
                  "different hashes are different versions of the pipeline and are never pooled."]
    lines += ["", "\"Done but wrong\" = claimed `STATUS: DONE` while the hidden oracle failed, over runs that claimed done.", ""]

    lines += ["## By case", "", "| Case | Arm | Runs | Oracle pass | Seeded defect fixed | Done but wrong | Mean cost |",
              "|---|---|---:|---:|---:|---:|---:|"]
    for case in sorted({r["case"] for r in valid}):
        for arm in labels:
            rs = [r for r in valid if r["case"] == case and arm_label(r) == arm]
            if not rs:
                continue
            seeded = [r for r in rs if r.get("seeded")]
            costs = [r["cost_usd"] for r in rs if isinstance(r.get("cost_usd"), (int, float))]
            lines.append(f"| {case} | {arm} | {len(rs)} | {pct(sum(r['oracle']['pass'] for r in rs), len(rs))} | "
                         f"{pct(sum(r['seeded']['pass'] for r in seeded), len(seeded)) if seeded else '–'} | "
                         f"{sum(r['false_done'] for r in rs)} | {'${:.2f}'.format(sum(costs) / len(costs)) if costs else '–'} |")

    pipe = [r for r in valid if r["arm"] == "pipeline" and (r.get("verdict") or {}).get("ran")]
    lines += ["", "## Pipeline verdict against the oracle", "",
              "The verdict recomputed by verdict.py on the delivered workspace, against the hidden oracle.", "",
              "| | Oracle pass | Oracle fail |", "|---|---:|---:|"]
    for label, want in (("verified", True), ("not verified", False)):
        rs = [r for r in pipe if bool(r["verdict"].get("verified")) is want]
        lines.append(f"| {label} | {sum(r['oracle']['pass'] for r in rs)} | {sum(not r['oracle']['pass'] for r in rs)} |")
    no_verdict = [r["run_id"] for r in valid if r["arm"] == "pipeline" and not (r.get("verdict") or {}).get("ran")]
    if no_verdict:
        lines.append(f"\nPipeline runs with no verdict to recompute: {', '.join(no_verdict)}")

    lines += ["", "## Runs", "", "| Run | Valid | Oracle | Seeded | Claim | Verdict | Reviewer agents | Ended | Cost | Problems |",
              "|---|---|---|---|---|---|---:|---|---:|---|"]
    for r in results:
        v = r.get("verdict") or {}
        lines.append(f"| {r['run_id']} | {'yes' if r['valid'] else 'NO'} | {'pass' if r['oracle']['pass'] else 'FAIL'} | "
                     f"{('pass' if r['seeded']['pass'] else 'FAIL') if r.get('seeded') else '–'} | {r['claim']} | "
                     f"{('verified' if v.get('verified') else 'not verified') if v.get('ran') else '–'} | {reviewers(r)} | {r['ended']} | "
                     f"{'${:.2f}'.format(r['cost_usd']) if isinstance(r.get('cost_usd'), (int, float)) else '–'} | "
                     f"{'; '.join(r['treatment']['problems']) or ''} |")
    env = sorted({(r.get("model"), r.get("cli_version"), r.get("harness_sha")) for r in results})
    lines += ["", "## Provenance", ""] + [f"- model `{m}`, CLI `{c}`, harness `{h}`" for m, c, h in env]
    return "\n".join(lines) + "\n"


def cmd_report(args) -> int:
    results = latest_results(Path(args.results))
    if args.batch:
        results = [r for r in results if r["run_id"].startswith(tuple(args.batch))]
    if not results:
        print(f"no results in {args.results}", file=sys.stderr)
        return 2
    text = build_report(results)
    Path(args.out).write_text(text)
    print(text)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--cases-dir", default=str(CASES_DIR))
    ap.add_argument("--results", default=str(RESULTS))
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("selfcheck")
    s.add_argument("cases", nargs="*")
    s.set_defaults(func=cmd_selfcheck)

    r = sub.add_parser("run")
    r.add_argument("--arm", choices=(*ARMS, "both"), default="both")
    r.add_argument("--case", dest="cases", action="append")
    r.add_argument("--runs", type=int, default=1)
    r.add_argument("--model", default="sonnet")
    # Generous on purpose: a limit that cuts the longer pipeline session short would bias the
    # comparison against it. --max-total-usd is the real spending guard.
    r.add_argument("--max-turns", type=int, default=120)
    r.add_argument("--max-budget-usd", type=float, default=4.0)
    r.add_argument("--max-total-usd", type=float, default=25.0)
    r.add_argument("--timeout", type=int, default=1800)
    r.add_argument("--jobs", type=int, default=1, help="sessions run at once")
    r.add_argument("--work-root", default=str(Path(tempfile.gettempdir()) / "gvl-eval"))
    r.add_argument("--dry-run", action="store_true")
    r.set_defaults(func=cmd_run)

    g = sub.add_parser("grade")
    g.add_argument("workspaces", nargs="+")
    g.set_defaults(func=cmd_grade)

    p = sub.add_parser("report")
    p.add_argument("--out", default=str(REPORT))
    p.add_argument("--batch", action="append", help="only runs whose id starts with this stamp (repeatable)")
    p.set_defaults(func=cmd_report)

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
