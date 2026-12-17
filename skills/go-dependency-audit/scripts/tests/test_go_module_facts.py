"""Go toolchain facts the references state, measured offline.

Each test builds a throwaway module (and, where needed, a file:// module proxy),
runs the real `go` command with no network, and asserts the behaviour a doc
claim rests on. A claim whose behaviour changes in a future Go release then
fails here instead of staying in the docs. Skipped, by name, when `go` is not on
PATH; nothing here needs network access.
"""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import zipfile

import pytest

SKILL_DIR = pathlib.Path(__file__).resolve().parents[2]
REFS = SKILL_DIR / "references"

pytestmark = pytest.mark.skipif(shutil.which("go") is None,
                                reason="go not installed; these pin go-command behaviour")

LEGACY = "example.com/legacy"


def _env(tmp: pathlib.Path, **extra: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GO")}
    env.update({
        "GOTOOLCHAIN": "local", "GOENV": "off", "GOFLAGS": "", "GOWORK": "off",
        "GOCACHE": str(tmp / "gocache"), "GOMODCACHE": str(tmp / "modcache"),
        "GOPROXY": "off", "GOSUMDB": "off",
    })
    env.update(extra)
    return env


def _go(cwd: pathlib.Path, env: dict[str, str], *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["go", *args], cwd=cwd, env=env, capture_output=True,
                          text=True, timeout=300)


def _module(d: pathlib.Path, gomod: str, files: dict[str, str]) -> pathlib.Path:
    d.mkdir(parents=True)
    (d / "go.mod").write_text(gomod, encoding="utf-8")
    for rel, body in files.items():
        (d / rel).parent.mkdir(parents=True, exist_ok=True)
        (d / rel).write_text(body, encoding="utf-8")
    return d


def _proxy(root: pathlib.Path, v160_has_gomod: bool) -> pathlib.Path:
    """A file:// proxy serving example.com/legacy at four versions."""
    d = root / LEGACY / "@v"
    d.mkdir(parents=True)
    versions = ["v1.5.2", "v1.6.0", "v2.0.0+incompatible", "v4.1.2+incompatible"]
    (d / "list").write_text("\n".join(versions) + "\n")
    for v in versions:
        has_gomod = v == "v1.5.2" or (v == "v1.6.0" and v160_has_gomod)
        gomod = f"module {LEGACY}\n\ngo 1.16\n" if has_gomod else f"module {LEGACY}\n"
        (d / f"{v}.info").write_text(json.dumps({"Version": v,
                                                 "Time": "2020-01-01T00:00:00Z"}))
        (d / f"{v}.mod").write_text(gomod)
        with zipfile.ZipFile(d / f"{v}.zip", "w") as z:
            z.writestr(f"{LEGACY}@{v}/legacy.go", "package legacy\n\nfunc F() {}\n")
            if has_gomod:
                z.writestr(f"{LEGACY}@{v}/go.mod", gomod)
    return root


def _requirement(mod: pathlib.Path, path: str) -> str:
    for line in (mod / "go.mod").read_text(encoding="utf-8").splitlines():
        parts = line.replace("require", "").split()
        if parts[:1] == [path]:
            return parts[1]
    raise AssertionError(f"{path} not required in go.mod")


@pytest.fixture
def tmp(tmp_path):
    yield tmp_path
    # The module cache is written read-only; make it removable.
    subprocess.run(["chmod", "-R", "u+w", str(tmp_path)], check=False)


# ── upgrade-planning.md: when `-u` crosses into +incompatible ─────────────

@pytest.mark.parametrize("current,v160_has_gomod,want", [
    ("v1.5.2", True, "v1.6.0"),
    ("v1.5.2", False, "v4.1.2+incompatible"),
    ("v2.0.0+incompatible", True, "v4.1.2+incompatible"),
], ids=["v1-latest-v1-has-go.mod", "v1-latest-v1-lacks-go.mod", "already-incompatible"])
def test_upgrade_reaches_incompatible_only_under_the_documented_conditions(
        tmp, current, v160_has_gomod, want):
    proxy = _proxy(tmp / "proxy", v160_has_gomod)
    mod = _module(tmp / "m", f"module m\n\ngo 1.23\n\nrequire {LEGACY} {current}\n",
                  {"main.go": f'package main\n\nimport "{LEGACY}"\n\n'
                              f'func main() {{ legacy.F() }}\n'})
    env = _env(tmp, GOPROXY=proxy.as_uri(), GOFLAGS="-mod=mod")
    proc = _go(mod, env, "get", "-u", LEGACY)
    assert proc.returncode == 0, proc.stderr
    assert _requirement(mod, LEGACY) == want, proc.stderr


def test_upgrade_planning_states_both_conditions():
    text = (REFS / "upgrade-planning.md").read_text(encoding="utf-8")
    assert "already\n   `+incompatible`" in text or "already `+incompatible`" in text
    assert "no `go.mod`" in text and "golang/go#34165" in text


# ── supply-chain-security.md: `GONOSUMDB=*` matches every module ──────────

@pytest.mark.parametrize("pattern,sumdb_consulted", [
    ("", True),
    ("corp.example", True),
    ("*", False),
], ids=["unset", "other-prefix", "star"])
def test_gonosumdb_star_skips_the_checksum_database_for_every_module(
        tmp, pattern, sumdb_consulted):
    """An unusable GOSUMDB fails every lookup; only skipped modules download."""
    proxy = _proxy(tmp / "proxy", True)
    mod = _module(tmp / "m", f"module m\n\ngo 1.23\n\nrequire {LEGACY} v1.5.2\n", {})
    env = _env(tmp, GOPROXY=proxy.as_uri(), GOFLAGS="-mod=mod",
               GOSUMDB="malformed key", GONOSUMDB=pattern)
    proc = _go(mod, env, "mod", "download", LEGACY)
    if sumdb_consulted:
        assert proc.returncode != 0, "the checksum database was not consulted"
        assert "GOSUMDB" in proc.stderr, proc.stderr
    else:
        assert proc.returncode == 0, proc.stderr
        assert LEGACY in (mod / "go.sum").read_text(encoding="utf-8")


def test_obsolete_table_no_longer_dismisses_gonosumdb_star():
    text = (REFS / "supply-chain-security.md").read_text(encoding="utf-8")
    obsolete = text[text.index("### 3.4 Obsolete names"):text.index("## 4 ")]
    rows = [ln for ln in obsolete.splitlines() if ln.startswith("|")]
    assert rows and not [r for r in rows if "GONOSUMDB" in r], rows
    assert "A bare `*` in `GONOSUMDB` or `GOPRIVATE`" in text


# ── scorecard.md H1: `-diff` depends on the toolchain, not the go line ────

def test_tidy_diff_runs_on_a_module_declaring_an_older_go_version(tmp):
    version = _go(tmp, _env(tmp), "env", "GOVERSION").stdout.strip()
    minor = int(version.removeprefix("go").split(".")[1])
    if minor < 23:
        pytest.skip(f"{version} predates `go mod tidy -diff`")
    mod = _module(tmp / "m", "module m\n\ngo 1.21\n\nrequire example.com/unused v1.0.0\n",
                  {"m.go": "package m\n"})
    before = (mod / "go.mod").read_bytes()
    proc = _go(mod, _env(tmp), "mod", "tidy", "-diff")
    assert proc.returncode == 1, proc.stderr
    assert "-require example.com/unused v1.0.0" in proc.stdout, proc.stdout
    assert (mod / "go.mod").read_bytes() == before


# ── lint MODULE_WRITES_BY_A_LATER_FLAG: each entry really writes ──────────

@pytest.mark.parametrize("read,argv", [
    (["list", "-mod=readonly", "-e", "./..."],
     ["list", "-mod=readonly", "-e", "-mod=mod", "./..."]),
    (["mod", "edit", "-json", "-require=example.com/x@v1.0.0"],
     ["mod", "edit", "-json", "-json=false", "-require=example.com/x@v1.0.0"]),
    (["mod", "tidy", "-diff"],
     ["mod", "tidy", "-diff=false"]),
], ids=["list-mod-twice", "edit-json-false", "tidy-diff-false"])
def test_a_later_flag_turns_the_read_into_a_go_mod_write(tmp, read, argv):
    _module(tmp / "dep", "module example.com/dep\n\ngo 1.21\n",
            {"d.go": "package dep\n\nfunc F() {}\n"})
    mod = _module(tmp / "m", "module m\n\ngo 1.21\n\nreplace example.com/dep => ../dep\n",
                  {"main.go": 'package main\n\nimport "example.com/dep"\n\n'
                              'func main() { dep.F() }\n'})
    before = (mod / "go.mod").read_text(encoding="utf-8")
    _go(mod, _env(tmp), *read)
    assert (mod / "go.mod").read_text(encoding="utf-8") == before, (
        f"control `go {' '.join(read)}` already wrote go.mod; the later flag "
        f"would not be what causes the write")
    proc = _go(mod, _env(tmp), *argv)
    after = (mod / "go.mod").read_text(encoding="utf-8")
    assert after != before, (
        f"`go {' '.join(argv)}` left go.mod unchanged (rc={proc.returncode}): "
        f"{proc.stderr[:300]} — if Go stopped honouring the later flag, revisit "
        f"MODULE_WRITES_BY_A_LATER_FLAG and SKILL.md S1.3"
    )
