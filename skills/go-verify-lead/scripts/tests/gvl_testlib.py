"""Fixtures for go-verify-lead's tests: throwaway git repos and black-box script runs.

Test files load this module BY PATH (see `load()` at the bottom of each test file):
the repository runs pytest with --import-mode=importlib, which does not put a test's
directory on sys.path, so a bare `import gvl_testlib` would fail there.

The scripts are always run as subprocesses, never imported into the test process:
their internal module names (`route`, `_state`) are generic, and importing them
in-process under `pytest skills/` could collide with another skill's module.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
SKILL_DIR = SCRIPTS.parent
GO = shutil.which("go")
GIT_ID = ["-c", "user.email=gvl@example.invalid", "-c", "user.name=gvl"]


def go_env() -> dict:
    env = dict(os.environ)
    tmp = os.environ.get("TMPDIR", tempfile.gettempdir())
    env.setdefault("GOCACHE", str(Path(tmp) / "go-build"))
    env.update({"GOFLAGS": "-mod=mod", "GOTOOLCHAIN": "local", "GOPROXY": "off"})
    return env


class Repo:
    """A git repository in a temp dir, with `main` as its first branch."""

    def __init__(self, module: str = "fixture") -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.git("init", "-q", "-b", "main")
        self.write("go.mod", f"module {module}\n\ngo 1.22\n")

    def cleanup(self) -> None:
        self._tmp.cleanup()

    def git(self, *args: str) -> str:
        proc = subprocess.run(["git", *GIT_ID, *args], cwd=self.root, capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(f"git {' '.join(args)}: {proc.stderr}")
        return proc.stdout

    def write(self, rel: str, text: str) -> Path:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        return p

    def commit(self, msg: str = "c") -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", msg)

    def script(self, name: str, *args: str, env: dict | None = None, timeout: int = 600) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPTS / name), "--repo", str(self.root), *args],
                              cwd=self.root, capture_output=True, text=True, env=env or go_env(),
                              timeout=timeout)

    def route(self, *args: str) -> dict:
        proc = self.script("route.py", *args)
        if proc.returncode != 0:
            raise AssertionError(f"route.py exit {proc.returncode}: {proc.stderr}")
        return json.loads(proc.stdout)

    def checks(self, *args: str) -> dict:
        return {c["id"]: c for c in self.route(*args)["checks"]}

    def run_check(self, *args: str) -> subprocess.CompletedProcess:
        return self.script("run_check.py", *args)

    def dispatch(self, name: str, tool: str = "Agent", cwd: Path | None = None) -> subprocess.CompletedProcess:
        """Feed record_dispatch.py the PostToolUse event the harness sends for one tool call."""
        inp = {"skill": name} if tool == "Skill" else {"subagent_type": name, "prompt": "review"}
        event = {"hook_event_name": "PostToolUse", "tool_name": tool, "tool_input": inp,
                 "tool_use_id": "toolu_test", "cwd": str(cwd or self.root)}
        return subprocess.run([sys.executable, str(SCRIPTS / "record_dispatch.py")], input=json.dumps(event),
                              cwd=self.root, capture_output=True, text=True, env=go_env(), timeout=120)

    def review(self) -> None:
        """What go-review-lead leaves behind at its smallest depth: the two always-dispatched agents."""
        for name in ("go-quality-reviewer", "go-logic-reviewer"):
            self.dispatch(name)

    def dispatches(self) -> list[dict]:
        p = self.run_dir / "dispatches.jsonl"
        return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] if p.is_file() else []

    def verdict(self) -> tuple[int, dict]:
        proc = self.script("verdict.py")
        try:
            data = json.loads(proc.stdout) if proc.stdout.strip() else {}
        except json.JSONDecodeError:
            data = {}
        return proc.returncode, data

    @property
    def run_dir(self) -> Path:
        return self.root / ".git" / "go-verify"

    def records(self) -> list[dict]:
        p = self.run_dir / "records.jsonl"
        return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] if p.is_file() else []

    def rewrite_records(self, fn) -> None:
        recs = [fn(r) for r in self.records()]
        (self.run_dir / "records.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs if r))


def pyeval(code: str) -> str:
    """Evaluate in a FRESH interpreter with the scripts dir on sys.path."""
    proc = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(SCRIPTS)!r})\n{code}"],
                          capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)
    return proc.stdout


CLAMP = ("package calc\n\n// Clamp limits v to [lo, hi].\nfunc Clamp(v, lo, hi int) int {\n"
         "\tif v < lo {\n\t\treturn lo\n\t}\n{extra}\treturn v\n}\n")
CLAMP_UPPER = "\tif v > hi {\n\t\treturn hi\n\t}\n"
CLAMP_TEST = ("package calc\n\nimport \"testing\"\n\nfunc TestClampUpper(t *testing.T) {\n"
              "\tif got := Clamp(5, 0, 3); got != 3 {\n\t\tt.Fatalf(\"Clamp(5,0,3) = %d, want 3\", got)\n\t}\n}\n")


def clamp(upper: bool) -> str:
    return CLAMP.replace("{extra}", CLAMP_UPPER if upper else "")
