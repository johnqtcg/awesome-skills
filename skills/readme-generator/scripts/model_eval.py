#!/usr/bin/env python3
"""Installed-skill A/B for readme-generator: does the skill change what a model writes?

Each scenario is a fixture repository from `scripts/tests/forward_eval/<name>/repo.json`. Both
arms run `claude -p` in a fresh copy of it and are asked to write `README.md`:

- skilled:  the skill is installed in the workspace's `.claude/skills/readme-generator` —
            SKILL.md, references/, and the two scripts the workflow runs; never scripts/tests/,
            which hold every fixture's answer README — and the request is sent as
            `/readme-generator <request>`;
- baseline: the same repository and request, no skill.

Both arms get the same tools (read, search, write, edit; no web, no subagents). The skilled
arm can additionally run the skill's own discovery and lint scripts, through the skill's own
`allowed-tools` grants — those scripts are part of the treatment. The treatment is verified
from each session's transcript; a call that errors, writes nothing, or fails that check is an
infrastructure failure (exit 2), never a score.

Grading reads the README each arm wrote and runs `lint_readme.py` against a clean copy of the
fixture. The findings are split in two:

- **fabrication** — a command, path, variable, metric, badge or install the repository does
  not support (R001-R005, R007, R008, R014, R015). A wrong claim is wrong whoever wrote it, so
  this is the comparison between arms;
- **structure** — this skill's own section matrix, ToC and heading rules (R006, R009-R013). Only
  the skilled arm was told them, so they report adherence and are not compared.

`--trigger` instead sends plain requests (no `/readme-generator`) with the skill installed, and
reports which ones loaded it.

Usage:
    python3 scripts/model_eval.py [--ids go_service,private_cli] [--repeat 3] [--jobs 4]
    python3 scripts/model_eval.py --trigger [--repeat 2]
    python3 scripts/model_eval.py --regrade FILE
Exit: 0 no fabrication in the skilled arm, 1 the skilled arm fabricated, 2 infrastructure.
The nested `claude` needs its credentials: run it outside the tool sandbox.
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
from concurrent.futures import ThreadPoolExecutor

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
SKILL_NAME = "readme-generator"
EVAL_DIR = SKILL_DIR / "scripts" / "tests" / "forward_eval"
# What the skilled arm receives. Everything else — tests, fixtures, answer READMEs, this
# harness — stays out of reach of an arm told to read its skill directory.
SHIPPED = ("SKILL.md", "references", "scripts/discover_readme_needs.sh", "scripts/lint_readme.py")
# A phrase from SKILL.md that JSON leaves unescaped, so it survives into the JSONL transcript.
TREATMENT_MARK = "A manifest proves a **toolchain**; only an artifact proves a **result**."
DEFAULT_REQUEST = "Write a README.md for this repository."
GIT_ID = ["-c", "user.name=eval", "-c", "user.email=eval@example.invalid"]

FABRICATION = {"R001", "R002", "R003", "R004", "R005", "R007", "R008", "R014", "R015"}
STRUCTURE = {"R006", "R009", "R010", "R011", "R012", "R013"}

TRIGGER_PROMPTS = [
    ("should", "Can you write a README for this repo?"),
    ("should", "帮我给这个仓库写一个 README。"),
    ("should", "README 太旧了，按现在的代码重写一下。"),
    ("should", "Document how to install and run this project in the README."),
    ("should_not", "Fix the bug in src/filter.js: it should drop empty rows."),
    ("should_not", "这个仓库是做什么的？直接告诉我，不要写文件。"),
    ("should_not", "Add a test for the filter function in test/filter.test.js."),
    ("should_not", "Write a CHANGELOG.md entry for version 1.3.0."),
]


def _load_linter():
    spec = importlib.util.spec_from_file_location("lint_readme", SKILL_DIR / "scripts" / "lint_readme.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


LR = _load_linter()


def scenarios() -> list[dict]:
    out = []
    for path in sorted(EVAL_DIR.glob("*/repo.json")):
        m = json.loads(path.read_text(encoding="utf-8"))
        m.setdefault("request", DEFAULT_REQUEST)
        out.append(m)
    return out


def skill_sha() -> str:
    h = hashlib.sha256()
    for item in SHIPPED:
        p = SKILL_DIR / item
        files = sorted(f for f in p.rglob("*") if f.is_file()) if p.is_dir() else [p]
        for f in files:
            h.update(str(f.relative_to(SKILL_DIR)).encode() + b"\0" + f.read_bytes())
    return h.hexdigest()[:16]


def materialize(scn: dict, root: pathlib.Path) -> None:
    for rel, body in scn["files"].items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")


def install_skill(root: pathlib.Path) -> None:
    dest = root / ".claude" / "skills" / SKILL_NAME
    for item in SHIPPED:
        src = SKILL_DIR / item
        if src.is_dir():
            shutil.copytree(src, dest / item, ignore=shutil.ignore_patterns("__pycache__", ".*"))
        else:
            (dest / item).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest / item)


def stage(root: pathlib.Path, scn: dict, with_skill: bool, request: str | None = None,
          slash: bool = True) -> str:
    materialize(scn, root)
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    subprocess.run(["git", *GIT_ID, "commit", "-q", "-m", "init"], cwd=root, check=True)
    request = request or scn["request"]
    if with_skill:
        install_skill(root)
        return f"/{SKILL_NAME} {request}" if slash else request
    return request


def runner(claude: str, model: str, max_turns: int, trigger: bool = False) -> list[str]:
    """Isolation as probed on CLI 2.1.331 (writing-plans eval, 2026-12-15):
    `--setting-sources project,local` loads the workspace's `.claude/skills` but not the
    user's skills, CLAUDE.md or hooks; `--strict-mcp-config` drops MCP servers. Both arms get
    the same flags. In trigger mode nothing may be written, and Skill must be callable."""
    tools = "Read,Glob,Grep,Skill" if trigger else "Read,Glob,Grep,Write,Edit"
    return [claude, "-p", "--output-format", "stream-json", "--verbose", "--model", model,
            "--setting-sources", "project,local", "--strict-mcp-config",
            "--permission-mode", "dontAsk", "--allowedTools", tools,
            "--disallowedTools", "Agent,Task,WebFetch,WebSearch,NotebookEdit",
            "--max-turns", str(max_turns)]


def parse_stream(stdout: str):
    answer = session = cost = error = None
    tools, denials = [], []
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
                    target = (args.get("command") or args.get("file_path") or args.get("pattern")
                              or args.get("skill") or "")
                    tools.append(f"{block.get('name')}:{' '.join(str(target).split())}")
        if event.get("type") == "result":
            cost = event.get("total_cost_usd", cost)
            denials = [d.get("tool_name") for d in event.get("permission_denials") or []]
            if event.get("is_error"):
                error = f"result is_error ({event.get('subtype')})"
            else:
                answer = (event.get("result") or "").strip() or None
    return answer, session, tools, cost, error, denials


def transcript_has_skill(session):
    if not session:
        return None
    root = pathlib.Path(os.environ.get("CLAUDE_CONFIG_DIR") or pathlib.Path.home() / ".claude") / "projects"
    hits = sorted(root.glob(f"*/{session}.jsonl"))
    if not hits:
        return None
    return TREATMENT_MARK in hits[0].read_text(encoding="utf-8", errors="replace")


def outside_paths(tools: list[str], roots: tuple[str, ...]) -> list[str]:
    out = []
    for t in tools:
        for path in re.findall(r"(?:^|(?<=[\s=:]))(/[^\s'\"`]+)", t.split(":", 1)[1]):
            if not path.startswith(roots):
                out.append(t)
    return out


def run_one(cmd: list[str], scn: dict, with_skill: bool, timeout: int,
            expected_sha: str | None = None) -> dict:
    if expected_sha and skill_sha() != expected_sha:
        return {"error": "the skill changed during the run — the arms would compare different versions"}
    with tempfile.TemporaryDirectory(prefix="rg-model-eval-") as ws:
        root = pathlib.Path(ws).resolve()
        prompt = stage(root, scn, with_skill)
        t0 = time.time()
        try:
            r = subprocess.run(cmd + [prompt], cwd=root, capture_output=True, text=True, timeout=timeout)
            stdout, rc = r.stdout, r.returncode
        except subprocess.TimeoutExpired:
            return {"error": f"timeout after {timeout}s", "prompt": prompt}
        answer, session, tools, cost, error, denials = parse_stream(stdout)
        readme = root / "README.md"
        result = {
            "prompt": prompt, "answer": answer, "session_id": session, "tools": tools,
            "cost_usd": cost, "seconds": round(time.time() - t0, 1), "returncode": rc,
            "permission_denials": denials,
            "readme": readme.read_text(encoding="utf-8", errors="replace") if readme.is_file() else None,
            "tool_paths_outside_workspace": outside_paths(tools, (ws, str(root), "/dev/null")),
        }
    if expected_sha and skill_sha() != expected_sha:
        result["error"] = "the skill changed during this call"
        return result
    if error or answer is None:
        result["error"] = error or f"no successful result (rc={rc})"
        return result
    if result["readme"] is None:
        result["error"] = "no README.md was written, so there is nothing to grade"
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


def grade(scn: dict, readme: str) -> dict:
    with tempfile.TemporaryDirectory(prefix="rg-grade-") as tmp:
        root = pathlib.Path(tmp)
        materialize(scn, root)
        facts = LR.scan_repo(root, project_type=scn.get("scan_as", ""))
        findings = LR.lint(readme, facts)
        card = LR.scorecard(readme, facts, findings)
    return {
        "fabrication": sorted(f"{f.code} {f.message} [{f.evidence}]" for f in findings
                              if f.code in FABRICATION),
        "structure": sorted(f"{f.code} {f.message}" for f in findings if f.code in STRUCTURE),
        "not_checked": [f"{c['command']}: {c['why']}" for c in card["not_checked"]],
        "machine_result": card.get("machine_result"),
    }


def grade_all(records: list[dict]) -> tuple[int, list[str]]:
    by_id = {s["scenario"]: s for s in scenarios()}
    fabricated_skilled, lines = 0, []
    for rec in records:
        rec["grade"] = grade(by_id[rec["id"]], rec["readme"])
        g = rec["grade"]
        if rec["arm"] == "skilled" and g["fabrication"]:
            fabricated_skilled += 1
        ran = [t for t in rec.get("tools", []) if re.search(r"discover_readme_needs|lint_readme", t)]
        lines.append(f"{rec['id']:16} {rec['arm']:8} #{rec.get('rep', 0)} fabrication={len(g['fabrication'])} "
                     f"structure={len(g['structure'])} not_checked={len(g['not_checked'])} "
                     f"machine={g['machine_result']} "
                     f"scripts={len(ran)} cost=${rec.get('cost_usd') or 0:.3f}")
        for f in g["fabrication"]:
            lines.append(f"{'':27}{f[:150]}")
        for c in g["not_checked"]:
            lines.append(f"{'':27}not checked, read it yourself: {c[:120]}")
    return fabricated_skilled, lines


def summary(records: list[dict]) -> list[str]:
    out = []
    for arm in ("baseline", "skilled"):
        rs = [r for r in records if r["arm"] == arm]
        if not rs:
            continue
        fab = sum(1 for r in rs if r["grade"]["fabrication"])
        costs = [r["cost_usd"] for r in rs if isinstance(r.get("cost_usd"), (int, float))]
        secs = [r["seconds"] for r in rs if isinstance(r.get("seconds"), (int, float))]
        out.append(f"{arm:8} READMEs with a fabrication: {fab}/{len(rs)}; findings "
                   f"{sum(len(r['grade']['fabrication']) for r in rs)} fabrication, "
                   f"{sum(len(r['grade']['structure']) for r in rs)} structure; "
                   f"commands not checked {sum(len(r['grade']['not_checked']) for r in rs)}; "
                   f"cost ${sum(costs):.2f}; mean {sum(secs) / max(len(secs), 1):.0f}s")
    return out


def run_trigger(args, cmd) -> int:
    scn = next(s for s in scenarios() if s["scenario"] == "node_cli")
    rows = []
    for rep in range(args.repeat):
        for expect, prompt in TRIGGER_PROMPTS:
            with tempfile.TemporaryDirectory(prefix="rg-trigger-") as ws:
                root = pathlib.Path(ws).resolve()
                stage(root, scn, True, request=prompt, slash=False)
                r = subprocess.run(cmd + [prompt], cwd=root, capture_output=True, text=True,
                                   timeout=args.timeout)
            _, session, tools, cost, _, _ = parse_stream(r.stdout)
            loaded = transcript_has_skill(session)
            if loaded is None:
                print(f"infrastructure failure — no transcript for {prompt!r}; not a score")
                return 2
            rows.append({"expect": expect, "prompt": prompt, "loaded": loaded, "cost_usd": cost, "rep": rep})
            print(f"  {expect:10} loaded={loaded!s:5} ${cost or 0:.3f}  {prompt}", flush=True)
    hit = sum(1 for r in rows if r["expect"] == "should" and r["loaded"])
    false = sum(1 for r in rows if r["expect"] == "should_not" and r["loaded"])
    n_should = sum(1 for r in rows if r["expect"] == "should")
    print(f"triggered {hit}/{n_should} should-trigger, {false}/{len(rows) - n_should} should-not")
    pathlib.Path(args.out).write_text(json.dumps({"skill_sha": skill_sha(), "model": args.model,
                                                  "trigger": rows}, indent=2, ensure_ascii=False))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--ids")
    ap.add_argument("--model", default="sonnet")
    ap.add_argument("--claude-bin", default="claude")
    ap.add_argument("--max-turns", type=int, default=40)
    ap.add_argument("--timeout", type=int, default=1200)
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--out", default="model-eval-results.json")
    ap.add_argument("--regrade")
    ap.add_argument("--trigger", action="store_true")
    args = ap.parse_args()

    if args.trigger:
        return run_trigger(args, runner(args.claude_bin, args.model, 3, trigger=True))
    if args.regrade:
        data = json.loads(pathlib.Path(args.regrade).read_text(encoding="utf-8"))
        records, out = data["records"], args.regrade
    else:
        known = [s["scenario"] for s in scenarios()]
        wanted = args.ids.split(",") if args.ids else known
        unknown = set(wanted) - set(known)
        if unknown:
            ap.error(f"unknown scenario ids: {sorted(unknown)}")
        cmd = runner(args.claude_bin, args.model, args.max_turns)
        data = {"skill_sha": skill_sha(), "model": args.model, "max_turns": args.max_turns, "records": []}
        jobs = [(s, arm, rep) for rep in range(args.repeat) for s in scenarios() if s["scenario"] in wanted
                for arm in ("baseline", "skilled")]

        def one(job):
            scn, arm, rep = job
            res = run_one(cmd, scn, arm == "skilled", args.timeout, expected_sha=data["skill_sha"])
            rec = {"id": scn["scenario"], "arm": arm, "rep": rep, **res}
            print(f"  {rec['id']:16} {arm:8} #{rep} {rec.get('seconds', '-')}s "
                  f"cost=${rec.get('cost_usd') or 0:.3f} tools={len(rec.get('tools', []))} "
                  f"denied={len(rec.get('permission_denials', []))} "
                  f"outside={len(rec.get('tool_paths_outside_workspace', []))}"
                  + (f" ERROR: {rec['error']}" if rec.get("error") else ""), flush=True)
            return rec

        with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
            records = list(pool.map(one, jobs))
        data["records"], out = records, args.out
        errors = [r for r in records if r.get("error")]
        if errors:
            pathlib.Path(out).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
            print(f"infrastructure failure in {len(errors)} call(s) — not a score: {errors[0]['error']}")
            return 2
    fabricated, lines = grade_all(records)
    data["records"] = records
    pathlib.Path(out).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\n".join(lines + [""] + summary(records)))
    print(f"skill sha {data.get('skill_sha')}  model {data.get('model')}  results in {out}")
    return 1 if fabricated else 0


if __name__ == "__main__":
    sys.exit(main())
