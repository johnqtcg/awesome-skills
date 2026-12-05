"""State shared by go-verify-lead's three scripts.

The run directory, the base the change is measured against, and the fingerprint of
the Go sources under test are defined HERE and nowhere else: route.py, run_check.py
and verdict.py all import this module, so the three can never disagree about which
tree a record belongs to.

Python 3.9+, standard library only.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

SCHEMA_VERSION = 1

# Files whose content decides what the Go tests test. A record made before any of
# these changed no longer describes the code being shipped. Test runs do not write
# them (fuzz crashers, coverage profiles and build caches are not on this list), so
# running a check never makes an earlier check look stale.
FINGERPRINT_PATHSPEC = ("*.go", "go.mod", "go.sum", "go.work", "go.work.sum")
_FINGERPRINT_NAMES = {"go.mod", "go.sum", "go.work", "go.work.sum"}

BASE_FILE = "base.json"
ROUTE_FILE = "route.json"
RECORDS_FILE = "records.jsonl"
VERDICT_FILE = "verdict.json"
OUT_DIR = "out"
DISPATCH_FILE = "dispatches.jsonl"

# What a review summary must be backed by: dispatch records that record_dispatch.py — a hook
# the harness runs, not the model — wrote on the reviewed tree. The two agents are the
# reviewers go-review-lead dispatches at every depth (its Lite row: "Only always-dispatch").
REVIEW_EVIDENCE = {
    "go-review": ("agent", ("go-logic-reviewer", "go-quality-reviewer")),
    "security-review": ("skill", ("security-review",)),
}


class StateError(Exception):
    """A precondition the scripts cannot work around (exit code 2)."""


def git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(["git", "-C", str(repo), *args], capture_output=True)
    if check and proc.returncode != 0:
        raise StateError(f"git {' '.join(args)} failed: {proc.stderr.decode(errors='replace').strip()}")
    return proc


def repo_root(start: Path) -> Path:
    proc = git(start, "rev-parse", "--show-toplevel", check=False)
    if proc.returncode != 0:
        raise StateError(f"{start} is not inside a git work tree")
    return Path(proc.stdout.decode().strip())


def default_run_dir(repo: Path) -> Path:
    """Inside the git dir: never shows up in `git status`, never gets committed."""
    git_dir = Path(git(repo, "rev-parse", "--git-dir").stdout.decode().strip())
    if not git_dir.is_absolute():
        git_dir = repo / git_dir
    return git_dir / "go-verify"


def resolve_base(repo: Path, explicit: str | None) -> tuple[str, str]:
    """Return (commit sha, human label) of the base the diff is measured against.

    No silent HEAD~1 guess: without a main branch the base is HEAD, so only
    uncommitted changes are verified — and the label says so.
    """
    if explicit is not None:
        if not explicit:
            raise StateError("--base is empty")
        proc = git(repo, "rev-parse", "--verify", "--quiet", f"{explicit}^{{commit}}", check=False)
        if proc.returncode != 0:
            raise StateError(f"base {explicit!r} is not a commit")
        return proc.stdout.decode().strip(), explicit
    for ref in ("origin/main", "origin/master", "main", "master"):
        if git(repo, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", check=False).returncode != 0:
            continue
        mb = git(repo, "merge-base", "HEAD", ref, check=False)
        if mb.returncode == 0:
            return mb.stdout.decode().strip(), f"merge-base(HEAD, {ref})"
    head = git(repo, "rev-parse", "--verify", "--quiet", "HEAD^{commit}", check=False)
    if head.returncode != 0:
        raise StateError("repository has no commits; nothing to measure a change against")
    return head.stdout.decode().strip(), "HEAD (no main branch found: only uncommitted changes are verified)"


def head_sha(repo: Path) -> str:
    return git(repo, "rev-parse", "HEAD").stdout.decode().strip()


def _untracked(repo: Path) -> list[str]:
    out = git(repo, "ls-files", "-z", "--others", "--exclude-standard").stdout
    return sorted(p for p in out.decode(errors="surrogateescape").split("\0") if p)


def changed_files(repo: Path, base: str) -> list[str]:
    """Every path that differs from base in the working tree, plus untracked files."""
    out = git(repo, "diff", "--name-only", "-z", base).stdout
    tracked = [p for p in out.decode(errors="surrogateescape").split("\0") if p]
    return sorted(set(tracked) | set(_untracked(repo)))


def _is_fingerprinted(path: str) -> bool:
    return path.endswith(".go") or Path(path).name in _FINGERPRINT_NAMES


def fingerprint(repo: Path, base: str) -> str:
    """sha256 over the Go-source difference from base, untracked Go files included."""
    h = hashlib.sha256()
    h.update(git(repo, "diff", "--binary", base, "--", *FINGERPRINT_PATHSPEC).stdout)
    for rel in _untracked(repo):
        if not _is_fingerprinted(rel):
            continue
        p = repo / rel
        h.update(b"\0untracked\0" + rel.encode(errors="surrogateescape") + b"\0")
        if p.is_file():
            h.update(hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def read_base(run_dir: Path) -> dict:
    p = run_dir / BASE_FILE
    if not p.is_file():
        raise StateError(f"no {BASE_FILE} in {run_dir}: run route.py first")
    try:
        data = json.loads(p.read_text())
    except json.JSONDecodeError as e:
        raise StateError(f"{p} is not valid JSON: {e}") from e
    if not isinstance(data, dict) or not isinstance(data.get("base"), str) or not data["base"]:
        raise StateError(f"{p} has no base commit")
    return data


def read_dispatches(run_dir: Path) -> list[dict]:
    p = run_dir / DISPATCH_FILE
    if not p.is_file():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue  # a torn line proves nothing either way; the next dispatch writes a whole one
        if isinstance(rec, dict):
            out.append(rec)
    return out


def undispatched(run_dir: Path, check_id: str, fingerprint: str) -> list[str]:
    """The names REVIEW_EVIDENCE requires for check_id that have no dispatch on that tree."""
    kind, names = REVIEW_EVIDENCE[check_id]
    seen = {d.get("name") for d in read_dispatches(run_dir)
            if d.get("kind") == kind and d.get("fingerprint") == fingerprint}
    return [n for n in names if n not in seen]


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(path)
