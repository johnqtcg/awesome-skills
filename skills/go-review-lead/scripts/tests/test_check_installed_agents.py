"""Behavioural tests for scripts/check_installed_agents.sh.

The script compares the reviewer agents Claude Code loads (~/.claude/agents) with
the ones this repository ships. Every case runs the real script against throwaway
directories; the last one runs it against the repository's own agent definitions.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "check_installed_agents.sh"
REPO_AGENTS = Path(__file__).resolve().parents[4] / "outputexample" / "go-review-lead" / "agents"


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(SCRIPT), *args], capture_output=True, text=True, timeout=30)


@pytest.fixture()
def dirs(tmp_path: Path) -> tuple[Path, Path]:
    src, dst = tmp_path / "src", tmp_path / "dst"
    src.mkdir()
    dst.mkdir()
    for name in ("go-a-reviewer.md", "go-b-reviewer.md"):
        (src / name).write_text(f"---\nname: {name}\n---\nbody\n")
        shutil.copy(src / name, dst / name)
    (src / "README.md").write_text("not an agent\n")  # must not be compared
    return src, dst


def test_identical_install_passes(dirs):
    src, dst = dirs
    out = run(str(src), str(dst))
    assert out.returncode == 0, out.stdout + out.stderr
    assert "all 2 agents installed and identical" in out.stdout


def test_a_different_copy_fails_and_is_named(dirs):
    src, dst = dirs
    (dst / "go-b-reviewer.md").write_text("---\nname: old\n---\nolder body\n")
    out = run(str(src), str(dst))
    assert out.returncode == 1, out.stdout
    assert "DIFFERS  go-b-reviewer.md" in out.stdout
    assert "reinstall: cp" in out.stdout


def test_a_missing_copy_fails_and_is_named(dirs):
    src, dst = dirs
    (dst / "go-a-reviewer.md").unlink()
    out = run(str(src), str(dst))
    assert out.returncode == 1, out.stdout
    assert "MISSING  go-a-reviewer.md" in out.stdout


def test_a_difference_in_the_first_agent_is_not_masked_by_a_later_match(dirs):
    """A loop whose verdict is its last iteration's would pass this."""
    src, dst = dirs
    (dst / "go-a-reviewer.md").write_text("stale\n")
    out = run(str(src), str(dst))
    assert out.returncode == 1, out.stdout


def test_missing_source_dir_is_a_usage_error(tmp_path: Path):
    out = run(str(tmp_path / "nope"), str(tmp_path))
    assert out.returncode == 2


def test_empty_source_dir_is_not_a_pass(tmp_path: Path):
    """Nothing to compare must not read as "every agent is current"."""
    (tmp_path / "src").mkdir()
    out = run(str(tmp_path / "src"), str(tmp_path))
    assert out.returncode == 2, out.stdout


def test_empty_argument_is_an_error_not_the_default(dirs):
    """`${1:-default}` would treat "" as unset and silently compare the real
    repository against the real ~/.claude/agents."""
    _, dst = dirs
    out = run("", str(dst))
    assert out.returncode == 2, out.stdout


def test_too_many_arguments_is_a_usage_error(dirs):
    src, dst = dirs
    assert run(str(src), str(dst), "extra").returncode == 2


@pytest.mark.skipif(not REPO_AGENTS.is_dir(), reason="repository agent definitions not present")
def test_defaults_compare_the_repository_agents_with_home_claude_agents(tmp_path: Path):
    """No arguments: SOURCE_DIR resolves to the repository's eight agents and
    INSTALLED_DIR to $HOME/.claude/agents. HOME points at a throwaway dir so the
    test never reads the real installation."""
    installed = tmp_path / ".claude" / "agents"
    installed.mkdir(parents=True)
    for f in REPO_AGENTS.glob("*-reviewer.md"):
        shutil.copy(f, installed / f.name)
    env = {"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"}
    out = subprocess.run(["bash", str(SCRIPT)], capture_output=True, text=True, timeout=30, env=env)
    assert out.returncode == 0, out.stdout + out.stderr
    assert "all 8 agents installed and identical" in out.stdout
    (installed / "go-logic-reviewer.md").write_text("stale\n")
    out = subprocess.run(["bash", str(SCRIPT)], capture_output=True, text=True, timeout=30, env=env)
    assert out.returncode == 1 and "DIFFERS  go-logic-reviewer.md" in out.stdout, out.stdout
