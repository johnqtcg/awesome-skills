#!/usr/bin/env python3
"""Repo-aware README linter — grades a produced README against the repository it describes.

Why this exists. The golden-scenario layer asserted that fixture JSON contained the
strings the fixture itself declared, and that SKILL.md mentioned matching keywords.
That proves a rule is *written down*; it cannot tell a README that is grounded in the
repo from one that invented its commands. Every check below needs both halves — the
document and the repository — so it can only be answered by looking at real files.

Two entry points:

    scan_repo(root)                 -> RepoFacts   (runs discover_readme_needs.sh, walks the tree)
    lint(readme_text, facts)        -> [Finding]

CLI:

    python3 lint_readme.py <repo-dir> [readme-path] [--type=lightweight]

`--type` overrides the effective project type when the audience gate forced a mode the
script cannot observe. Without it, the type comes from discovery's `project_type
effective` line, which is the single answer generation and this linter must share.

Exit status: 0 when no critical finding, 1 otherwise. Stdlib only.

Routing is NOT reimplemented here: scan_repo shells out to discover_readme_needs.sh and
parses its TSV, so the linter and the skill's own discovery step can never disagree about
what kind of project this is.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
DISCOVER = SCRIPT_DIR / "discover_readme_needs.sh"

# Severity drives the exit status and the Critical tier of the skill's scorecard.
# "critical" == the README asserts something the repository does not support.
CRITICAL = "critical"
STANDARD = "standard"


@dataclass(frozen=True)
class Finding:
    code: str
    severity: str
    message: str
    evidence: str = ""

    def __str__(self) -> str:
        tail = f"  [{self.evidence}]" if self.evidence else ""
        return f"{self.severity.upper():8} {self.code}  {self.message}{tail}"


@dataclass
class RepoFacts:
    root: Path
    # `project_type` is the EFFECTIVE type — what generation, the output contract, and
    # this linter must all agree on. `base_type` is the structural classification before
    # any lightweight override, kept so the override does not erase what the project is.
    # Neither selects the command snippets: the MANIFEST in the repo does that
    # (SKILL.md §Project Type Routing).
    project_type: str = "unknown"
    base_type: str = "unknown"
    verdict: str = "DEGRADED"
    make_targets: set = field(default_factory=set)
    npm_scripts: set = field(default_factory=set)
    env_vars: set = field(default_factory=set)
    workflows: set = field(default_factory=set)
    paths: set = field(default_factory=set)
    entrypoints: list = field(default_factory=list)
    license_type: str = ""
    has_license: bool = False
    has_go_mod: bool = False
    has_cargo: bool = False
    has_python: bool = False
    has_package_json: bool = False
    has_makefile: bool = False
    has_dockerfile: bool = False
    has_compose: bool = False
    has_codecov: bool = False
    has_coveralls: bool = False
    has_env_example: bool = False
    test_file_count: int = 0
    has_benchmarks: bool = False
    has_coverage_artifact: bool = False
    # Numbers the repository actually commits, as strings ("80", "92.4").
    # A README percentage is only defensible if it appears here.
    coverage_numbers: set = field(default_factory=set)
    # target/script name -> recipe body. A target's NAME is not evidence of what it
    # does: `make check-types` running `tsc --noEmit` is not a test command.
    # {target: {"recipe": str, "prereqs": [...]}}; see _make_effective_recipe.
    make_recipes: dict = field(default_factory=dict)
    npm_script_bodies: dict = field(default_factory=dict)
    # True only when a committed file contains benchmark OUTPUT (a line with
    # ns/op), not merely a `func Benchmark…` declaration.
    has_benchmark_output: bool = False
    # Packages the repo marks as unpublishable, {ecosystem: package name}. An install by
    # that name can never work (R014). Absence of a marker proves nothing either way.
    unpublishable: dict = field(default_factory=dict)
    # A workflow that creates GitHub Releases — what shields' `github/v/release` reads (R015).
    has_release_workflow: bool = False


# ── Repository scan ─────────────────────────────────────────────

_SKIP_DIRS = {".git", "node_modules", "vendor", "target", "dist", ".venv", "__pycache__"}


def _run_discovery(root: Path) -> str:
    proc = subprocess.run(
        ["bash", str(DISCOVER)], cwd=str(root),
        capture_output=True, text=True, timeout=120,
    )
    if "=== discovery complete ===" not in proc.stdout:
        raise RuntimeError(
            f"discovery script did not complete in {root}: rc={proc.returncode} "
            f"stderr={proc.stderr[:400]!r}"
        )
    return proc.stdout


def _tsv(out: str) -> list:
    rows = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) == 3:
            rows.append(tuple(parts))
    return rows


def _csv_set(value: str) -> set:
    if not value or value in {"none", "not specified", "unknown"}:
        return set()
    return {v.strip() for v in value.split(",") if v.strip()}


def scan_repo(root, project_type: str = "") -> RepoFacts:
    """Scan `root`. Pass `project_type` to override discovery's effective type — the
    audience gate is a human input the script cannot observe, so a caller who has
    decided "internal contributors only" can force lightweight."""
    root = Path(root).resolve()
    facts = RepoFacts(root=root)
    names: dict = {}
    blocked: set = set()

    for dim, key, value in _tsv(_run_discovery(root)):
        if (dim, key) == ("project_type", "detected"):
            facts.base_type = value
            # `effective` overrides this below when discovery promotes lightweight.
            # Reading `detected` here keeps the linter working against an older
            # script that predates the effective line.
            facts.project_type = value
        elif (dim, key) == ("project_type", "effective"):
            facts.project_type = value
        elif (dim, key) == ("verdict", "status"):
            facts.verdict = value
        elif (dim, key) == ("build", "make_targets"):
            facts.make_targets = _csv_set(value)
        elif (dim, key) == ("build", "makefile"):
            facts.has_makefile = value == "true"
        elif (dim, key) == ("build", "package_json_scripts"):
            facts.npm_scripts = _csv_set(value)
        elif (dim, key) == ("build", "dockerfile"):
            facts.has_dockerfile = value == "true"
        elif (dim, key) == ("build", "docker_compose"):
            facts.has_compose = value == "true"
        elif (dim, key) == ("config", "env_vars"):
            facts.env_vars = _csv_set(value)
        elif (dim, key) in {("config", "env_example"), ("config", "env_sample")}:
            facts.has_env_example = facts.has_env_example or value == "true"
        elif (dim, key) == ("ci", "workflow_file"):
            facts.workflows.add(Path(value).name)
        elif (dim, key) == ("community", "license_type"):
            facts.license_type = value
        elif dim == "community" and key.startswith("LICENSE") and value == "true":
            facts.has_license = True
        elif (dim, key) == ("quality", "codecov"):
            facts.has_codecov = value == "true"
        elif (dim, key) == ("quality", "coveralls"):
            facts.has_coveralls = value == "true"
        elif (dim, key) == ("quality", "test_files"):
            facts.test_file_count = int(value or 0)
        elif dim == "entrypoint" and key != "count":
            facts.entrypoints.append((key, value))
        elif dim == "publish" and key.endswith("_name") and value != "none":
            names[key[:-len("_name")]] = value
        elif (dim, key, value) in {("publish", "npm_private", "true"),
                                   ("publish", "cargo_publish_false", "true"),
                                   ("publish", "pypi_private", "true")}:
            blocked.add(key.split("_")[0])
        elif (dim, key) == ("release", "github_releases_workflow"):
            facts.has_release_workflow = value == "true"

    if project_type:
        facts.project_type = project_type
    facts.unpublishable = {eco: names[eco] for eco in blocked if eco in names}

    facts.has_go_mod = (root / "go.mod").is_file() or (root / "go.work").is_file()
    facts.has_cargo = (root / "Cargo.toml").is_file()
    facts.has_python = (root / "pyproject.toml").is_file() or (root / "setup.py").is_file()
    facts.has_package_json = (root / "package.json").is_file()

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS]
        rel_dir = Path(dirpath).relative_to(root)
        if str(rel_dir) != ".":
            facts.paths.add(str(rel_dir))
        for name in filenames:
            facts.paths.add(str(rel_dir / name) if str(rel_dir) != "." else name)

    facts.has_coverage_artifact = (
        facts.has_codecov
        or facts.has_coveralls
        or any(t in facts.make_targets for t in ("cover", "coverage", "test-cover"))
        or any("cover" in s for s in facts.npm_scripts)
    )
    facts.make_recipes = _make_recipes(root, facts.make_targets)
    facts.npm_script_bodies = _npm_script_bodies(root)
    facts.coverage_numbers = _coverage_numbers(root, facts.paths)
    facts.has_benchmarks = _has_benchmarks(root, facts.paths)
    facts.has_benchmark_output = _has_benchmark_output(root, facts.paths)
    return facts


# `target…: prereqs ; inline-recipe` — everything after the colon is optional. The
# lookahead leaves out assignments: `V := x`, and `target: V = x`, which adds no rule.
_MAKE_RULE = re.compile(
    r"^([^\s#=:][^#=:]*)::?(?!\s*(?:(?:export|override|private)\s+)*[\w.-]*\s*[?+!:]*=)"
    r"([^;\n]*)(?:;(.*))?$")


def _make_recipes(root: Path, targets: set) -> dict:
    """{target: {"recipe": str, "prereqs": [str]}} — enough to answer "does this target
    run tests?" without executing anything. `targets` is discovery's list: which names are
    targets is decided there, and this only reads their recipes. A rule line can name
    several of them.

    Three forms have to work, because all three are idiomatic:

        check:            ← indented recipe on following lines
        \tgo test ./...

        check: test       ← aggregate: the work is in a prerequisite

        check: ; go test ./...    ← inline recipe after a semicolon

    Only the first was parsed, so the other two produced an empty recipe and S4 rejected
    a perfectly good README. That is a false negative — it cannot let fabrication
    through, but it fails honest work, which is its own kind of wrong.
    """
    mk = root / "Makefile"
    if not mk.is_file():
        return {}
    try:
        text = mk.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    # Join escaped-newline continuations before parsing.
    text = re.sub(r"\\\n\s*", " ", text)
    rules, current = {}, []
    for line in text.splitlines():
        m = _MAKE_RULE.match(line)
        if m:
            current = [name for name in m.group(1).split() if name in targets]
            for target in current:
                entry = rules.setdefault(target, {"recipe": "", "prereqs": []})
                entry["prereqs"] += [w for w in m.group(2).split() if not w.startswith("$")]
                if m.group(3):
                    entry["recipe"] += m.group(3).strip() + "\n"
            continue
        if current and (line.startswith("\t") or line.startswith("    ")):
            for target in current:
                rules[target]["recipe"] += line.strip() + "\n"
        elif line.strip() and not line.startswith("#"):
            current = []
    return rules


def _make_effective_recipe(target: str, rules: dict, _seen=None) -> str:
    """Recipe of `target` plus, recursively, the recipes of its prerequisites.

    `_seen` guards against a cycle (`a: b` / `b: a`), which make itself rejects but a
    half-written Makefile can still contain — and which would otherwise hang the linter.
    """
    if _seen is None:
        _seen = set()
    if target in _seen or target not in rules:
        return ""
    _seen.add(target)
    entry = rules[target]
    parts = [entry["recipe"]]
    for prereq in entry["prereqs"]:
        parts.append(_make_effective_recipe(prereq, rules, _seen))
    return "".join(parts)


def _npm_script_bodies(root: Path) -> dict:
    pj = root / "package.json"
    if not pj.is_file():
        return {}
    try:
        data = json.loads(pj.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    scripts = data.get("scripts") if isinstance(data, dict) else None
    return {k: str(v) for k, v in scripts.items()} if isinstance(scripts, dict) else {}


_COVERAGE_CONFIGS = (".codecov.yml", "codecov.yml", ".coveralls.yml", "Makefile",
                     "sonar-project.properties", ".github/workflows")


def _coverage_numbers(root: Path, paths: set) -> set:
    """Percentages the repo itself commits — a configured target or a threshold gate.

    The presence of `.codecov.yml` justifies a coverage *badge* and lets a README
    state the configured *target*. It does not license an arbitrary measured number,
    which was the first false PASS: `99% coverage` sailed through on a repo whose
    config says `target: 80%`.
    """
    found = set()
    for rel in sorted(paths):
        if not any(rel == c or rel.startswith(c) for c in _COVERAGE_CONFIGS):
            continue
        try:
            text = (root / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for m in re.finditer(r"(?i)(?:target|threshold|min[_-]?coverage|fail[_-]?under)"
                             r"\s*[:=]\s*['\"]?(\d{1,3}(?:\.\d+)?)\s*%?", text):
            found.add(m.group(1).rstrip("0").rstrip(".") if "." in m.group(1) else m.group(1))
        for m in re.finditer(r"(?i)coverage[^\n]{0,30}?(\d{1,3}(?:\.\d+)?)\s*%", text):
            found.add(m.group(1))
    return found


def _has_benchmarks(root: Path, paths: set) -> bool:
    """A benchmark function exists — enough to document `go test -bench`, never
    enough to quote a number."""
    for rel in paths:
        if not rel.endswith(("_test.go", "_test.py", ".bench.js", ".bench.ts")):
            continue
        try:
            text = (root / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if re.search(r"func Benchmark\w+\(|def test_.*benchmark|\bbench\b", text):
            return True
    return any(rel.startswith(("benchmarks", "bench")) for rel in paths)


def _has_benchmark_output(root: Path, paths: set) -> bool:
    """A committed file containing benchmark *results*.

    Second false PASS: a repo with `func BenchmarkFoo` accepted `999999 ns/op` in its
    README. A benchmark result is a property of the machine that produced it, so the
    only thing that makes it citable is the repo committing that output.
    """
    for rel in paths:
        if rel.endswith((".go", ".py", ".js", ".ts", ".rs")):
            continue  # source declaring a benchmark is not its output
        if not re.search(r"(?i)bench|perf", rel):
            continue
        try:
            text = (root / rel).read_text(encoding="utf-8", errors="replace")
        except (OSError, UnicodeDecodeError):
            continue
        if re.search(r"\d\s*(ns/op|sec/op|B/op|allocs/op)", text):
            return True
    return False


# ── README parsing ──────────────────────────────────────────────

_FENCE = re.compile(r"^([ \t]*)(`{3,}|~{3,})[ \t]*([^\s`]*)", re.MULTILINE)


def code_blocks(text: str):
    """Yield (language, body). Handles nested blocks by matching fence length."""
    lines = text.splitlines()
    out, i = [], 0
    while i < len(lines):
        m = re.match(r"^\s*(`{3,}|~{3,})\s*([^\s`]*)\s*$", lines[i])
        if not m:
            i += 1
            continue
        fence, lang = m.group(1), m.group(2).lower()
        j, body = i + 1, []
        while j < len(lines):
            close = re.match(r"^\s*(`{3,}|~{3,})\s*$", lines[j])
            if close and close.group(1)[0] == fence[0] and len(close.group(1)) >= len(fence):
                break
            body.append(lines[j])
            j += 1
        out.append((lang, "\n".join(body)))
        i = j + 1
    return out


def strip_code(text: str) -> str:
    """Prose only — code fences removed, so path/metric checks do not fire on samples."""
    return re.sub(r"(?ms)^\s*(`{3,}|~{3,}).*?^\s*\1\s*$", "\n", text)


SHELL_LANGS = {"bash", "sh", "shell", "console", "zsh", "shell-session", ""}


# Chained/piped invocations are separate commands. Matching only the head of the line
# meant `make test && make deploy` checked `test` and never saw the undefined `deploy`.
_CHAIN = re.compile(r"\s*(?:&&|\|\||;|\||\bthen\b)\s*")


def shell_commands(text: str) -> list:
    cmds = []
    for lang, body in code_blocks(text):
        if lang not in SHELL_LANGS:
            continue
        for raw in body.splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            line = re.sub(r"^\$\s+", "", line)
            if line.startswith(("//", "<!--")):
                continue
            line = line.rstrip("\\").strip()
            for part in _CHAIN.split(line):
                part = part.strip()
                if part and not part.startswith("#"):
                    cmds.append(part)
    return cmds


def headings(text: str) -> list:
    return [
        (len(m.group(1)), m.group(2).strip())
        for m in re.finditer(r"^(#{1,6})\s+(.+?)\s*$", strip_code(text), re.MULTILINE)
    ]


def _slug(label: str) -> str:
    s = label.strip().lower()
    s = re.sub(r"[`*_]", "", s)
    s = re.sub(r"[^\w\s一-鿿-]", "", s)
    return re.sub(r"[\s]+", "-", s).strip("-")


def section_body(text: str, keyword: str) -> str:
    """Text under the first heading whose title contains `keyword`, down to the next
    heading of the SAME OR HIGHER level.

    Stopping at the next heading of *any* level was the fourth false PASS: adding a
    `### Variables` subheading under `## Configuration` truncated the body to nothing,
    so the env-var table below it was never checked.
    """
    pattern = re.compile(r"^(#{1,6})\s+(.*)$", re.MULTILINE)
    marks = list(pattern.finditer(text))
    for idx, m in enumerate(marks):
        if keyword.lower() not in m.group(2).lower():
            continue
        level = len(m.group(1))
        end = len(text)
        for nxt in marks[idx + 1:]:
            if len(nxt.group(1)) <= level:
                end = nxt.start()
                break
        return text[m.end():end]
    return ""


# ── Required sections, by project type ──────────────────────────
# Keep in sync with SKILL.md §Structure Policy (guarded by
# tests/test_forward_eval.py::RequiredSectionSyncTest).

REQUIRED_SECTIONS = {
    "service": ["quick start", "prerequisites", "structure", "commands", "configuration",
                "testing", "maintenance"],
    "cli": ["installation", "usage", "commands", "testing", "maintenance"],
    "library": ["installation", "usage", "api", "testing", "maintenance"],
    "monorepo": ["repository overview", "quick start", "commands", "structure", "maintenance"],
    "lightweight": ["quick start", "commands", "structure", "testing", "maintenance"],
}

# The subset whose absence makes the README unusable rather than incomplete: the path
# from "landed here" to "ran it". Missing one is CRITICAL (R009); missing any other
# required section is STANDARD (R012).
PRIMARY_SECTIONS = {
    "service": ("quick start",),
    "cli": ("installation", "usage"),
    "library": ("installation", "usage"),
    "monorepo": ("repository overview", "quick start"),
    "lightweight": ("quick start",),
}

SECTION_ALIASES = {
    "quick start": ["quick start", "quickstart", "getting started", "快速开始", "快速上手"],
    "prerequisites": ["prerequisite", "requirements", "前置", "环境要求", "依赖要求"],
    "structure": ["structure", "layout", "项目结构", "目录结构", "repository overview", "仓库概览"],
    "commands": ["command", "makefile targets", "scripts", "常用命令", "命令"],
    "configuration": ["configuration", "config", "environment", "配置", "环境变量"],
    "testing": ["test", "quality", "测试", "质量"],
    "maintenance": ["maintenance", "update this readme", "维护", "文档维护"],
    "installation": ["install", "安装", "获取"],
    "usage": ["usage", "example", "quick start", "快速开始", "用法", "使用"],
    "api": ["api", "reference", "接口"],
    "repository overview": ["repository overview", "modules", "packages", "仓库概览", "模块"],
}


def missing_sections(text: str, project_type: str) -> list:
    required = REQUIRED_SECTIONS.get(project_type)
    if not required:
        return []
    titles = [t.lower() for _, t in headings(text)]
    blob = "\n".join(titles)
    missing = []
    for item in required:
        if not any(alias in blob for alias in SECTION_ALIASES.get(item, [item])):
            missing.append(item)
    return missing


# ── Checks ──────────────────────────────────────────────────────

PLACEHOLDER_PATTERNS = [
    (r"\{[A-Z][A-Z0-9_]{2,}\}", "unfilled template placeholder"),
    (r"<[A-Z][A-Z0-9_]{2,}>", "unfilled angle-bracket placeholder"),
    (r"\bOWNER/REPO\b", "literal OWNER/REPO in a URL"),
    (r"\b(TODO|TBD|FIXME|XXX)\b", "scaffold marker"),
    (r"\byour-(org|repo|project|company)\b", "template stand-in"),
    (r"\blorem ipsum\b", "filler text"),
]

PROCESS_LABEL_PATTERNS = [
    (r"\bNot verified\b", "verification-state label"),
    (r"not executed in this environment", "verification-state label"),
    (r"\bVerified\b", "verification-state label"),
    (r"\bPASS/FAIL\b", "scorecard language"),
    # A bare mention of "scorecard" is not the defect — self-reporting one is. The
    # earlier bare-word pattern flagged a documentation repo that merely *describes*
    # skills having scorecards.
    (r"(?m)^#{1,6}[^\n]*\bscorecard\b", "scorecard section in the document"),
    (r"\bscorecard\b[^\n]{0,40}(PASS|FAIL|\d+/\d+)", "scorecard result"),
    (r"Critical:\s*\d+/\d+", "scorecard output"),
    (r"\bdegraded:\s*(true|false)\b", "output-contract field"),
    (r"未验证|未执行", "verification-state label"),
]


# `sudo`, `env`, and `NAME=value` prefixes are not part of the command being run, but
# the matchers below anchor on `^make` / `^npm`. Without stripping them,
# `CI=1 make deploy` and `sudo make deploy` slipped past the undefined-target check.
_WRAPPER = re.compile(
    r"^(?:sudo(?:\s+-\w+)*\s+|env\s+|command\s+|time\s+|nohup\s+|exec\s+|"
    r"[A-Za-z_][A-Za-z0-9_]*=(?:\"[^\"]*\"|'[^']*'|\S*)\s+)+"
)


def strip_wrappers(cmd: str) -> str:
    prev = None
    while prev != cmd:
        prev = cmd
        cmd = _WRAPPER.sub("", cmd, count=1).lstrip()
    return cmd


# Package-manager commands that are NOT package.json scripts. Only these words are exempt; a
# word after `run` is always a script. `test`, `start`, `stop` and `restart` run scripts and
# are therefore not listed. The 2026-12-15 live run had `npm link` flagged as an undefined
# script in an otherwise correct README; the old exemption list had eight words.
_NPM_BUILTINS = {
    "access", "adduser", "audit", "bugs", "cache", "ci", "completion", "config", "dedupe",
    "deprecate", "diff", "dist-tag", "docs", "doctor", "edit", "exec", "explain", "explore",
    "find-dupes", "fund", "help", "help-search", "init", "install", "install-ci-test",
    "install-test", "link", "ll", "login", "logout", "ls", "org", "outdated", "owner", "pack",
    "ping", "pkg", "prefix", "profile", "prune", "publish", "query", "rebuild", "repo", "root",
    "sbom", "search", "shrinkwrap", "star", "stars", "team", "token", "uninstall",
    "unpublish", "unstar", "update", "version", "view", "whoami",
    # aliases
    "i", "add", "it", "cit", "ln", "list", "rm", "r", "un", "unlink", "remove", "up",
    "upgrade", "x", "info", "show", "v", "create", "home", "issues", "c", "s", "se", "find",
}
PM_BUILTINS = {
    "npm": _NPM_BUILTINS,
    "pnpm": {"add", "install", "i", "update", "up", "upgrade", "remove", "rm", "uninstall", "un",
             "link", "ln", "unlink", "import", "rebuild", "rb", "prune", "fetch", "patch",
             "patch-commit", "exec", "dlx", "create", "publish", "pack", "outdated", "list", "ls",
             "why", "audit", "store", "setup", "env", "init", "root", "bin", "config", "deploy",
             "licenses", "dedupe", "self-update"},
    "yarn": {"add", "install", "remove", "upgrade", "up", "link", "unlink", "info", "init",
             "why", "list", "outdated", "pack", "publish", "version", "config", "cache",
             "global", "dlx", "workspace", "workspaces", "exec", "node", "bin", "audit",
             "autoclean", "check", "create", "import", "licenses", "login", "logout", "owner",
             "policies", "tag", "team", "upgrade-interactive", "set", "plugin", "constraints",
             "npm", "dedupe", "explain"},
    "bun": {"add", "install", "i", "remove", "rm", "update", "link", "unlink", "pm", "x",
            "create", "init", "upgrade", "build", "pack", "publish", "outdated", "patch",
            "audit", "info", "why", "exec"},
}


# A target or script name as typed after `make` / `npm run`. Dots and slashes belong to it:
# cut at one, `make docs/api` became an undefined target `docs`. A script name does not
# start with either, because `bun ./x.ts` runs a file.
_TARGET = r"[A-Za-z0-9_./-]+"
_SCRIPT = r"[A-Za-z0-9_:-][A-Za-z0-9_:./-]*"


def _check_commands(text: str, f: RepoFacts) -> list:
    out = []
    for cmd in shell_commands(text):
        head = strip_wrappers(cmd.split("#", 1)[0].strip())
        if not head:
            continue

        m = re.match(rf"^make\s+(?:-C\s+\S+\s+)?({_TARGET})", head)
        if m:
            target = m.group(1)
            if not f.has_makefile:
                out.append(Finding("R001", CRITICAL,
                                   "README runs `make` but the repo has no Makefile", head))
            elif target not in f.make_targets:
                out.append(Finding("R001", CRITICAL,
                                   f"make target {target!r} is not defined in the Makefile", head))
            continue

        m = re.match(rf"^(npm|pnpm|yarn|bun)\s+(run(?:-script)?\s+)?({_SCRIPT})", head)
        if m:
            tool, via_run, script = m.group(1), m.group(2), m.group(3)
            if not via_run and script in PM_BUILTINS[tool]:
                continue
            if not f.has_package_json:
                out.append(Finding("R002", CRITICAL,
                                   "README runs an npm script but there is no package.json", head))
            elif script not in f.npm_scripts:
                out.append(Finding("R002", CRITICAL,
                                   f"npm script {script!r} is not defined in package.json", head))
            continue

        toolchain = [
            (r"^go\s+(build|test|run|vet|install|generate|mod|tool)\b", f.has_go_mod, "go.mod"),
            (r"^cargo\s+\w+", f.has_cargo, "Cargo.toml"),
            (r"^(pytest|poetry|pip install -e|python -m pytest|tox|hatch)\b", f.has_python,
             "pyproject.toml/setup.py"),
            (r"^docker\s+compose\b|^docker-compose\b", f.has_compose, "docker-compose.yml"),
            (r"^docker\s+build\b", f.has_dockerfile, "Dockerfile"),
        ]
        for pattern, supported, need in toolchain:
            if re.match(pattern, head) and not supported:
                out.append(Finding("R001", CRITICAL,
                                   f"command needs {need}, which is not in the repo", head))
                break
    return out


# An install that fetches the package BY NAME from a registry. `npm install -g .`,
# `pip install .` and `cargo install --path .` install from the checkout and are fine.
_INSTALL_VERB = {
    "npm": re.compile(r"^(?:npm\s+(?:install|i|add)|pnpm\s+(?:add|install|i)|"
                      r"yarn\s+(?:global\s+)?add|bun\s+(?:add|install)|npx)\s+(.*)$"),
    "pypi": re.compile(r"^(?:pip3?|python3?\s+-m\s+pip|uv\s+pip|pipx)\s+install\s+(.*)$"),
    "cargo": re.compile(r"^cargo\s+(?:install|add)\s+(.*)$"),
}
# Sources other than the registry: a git URL or a local path installs what the repo holds.
_NOT_REGISTRY = re.compile(r"--(?:git|path)\b|^git\+|^github:|^(?:\.|/|~)")


def _pkg_name(ecosystem: str, token: str) -> str:
    """The package a command-line token names, without its version or extras."""
    token = token.strip("'\"")
    if ecosystem == "npm":          # @scope/pkg@1.2 -> @scope/pkg ; pkg@latest -> pkg
        scoped = token.startswith("@")
        base = token[1:] if scoped else token
        return ("@" if scoped else "") + base.split("@", 1)[0]
    if ecosystem == "pypi":         # Pkg_Name[extra]==1.0 -> pkg-name (PEP 503)
        return re.sub(r"[-_.]+", "-", re.split(r"[=<>~!\[;@ ]", token)[0]).lower()
    return token.split("@", 1)[0]   # cargo: name@1.0 -> name


def _check_install_by_name(text: str, f: RepoFacts) -> list:
    """R014: an install-by-name of a package the repo marks as unpublishable.

    npm refuses to publish `"private": true`, Cargo refuses `publish = false`, and PyPI
    rejects the `Private :: Do Not Upload` classifier, so the command can never fetch this
    package — a fabricated command, however plausible it looks."""
    out = []
    for cmd in shell_commands(text):
        head = strip_wrappers(cmd.split("#", 1)[0].strip())
        for eco, own in f.unpublishable.items():
            m = _INSTALL_VERB[eco].match(head)
            if not m or re.search(r"--(?:git|path)\b", m.group(1)):
                continue
            for token in m.group(1).split():
                if token.startswith("-") or _NOT_REGISTRY.search(token):
                    continue
                if _pkg_name(eco, token) == _pkg_name(eco, own):
                    out.append(Finding(
                        "R014", CRITICAL,
                        f"installs {own!r} by name, but the repo marks it as unpublishable "
                        f"({eco}); install from the checkout instead", head))
                    break
    return out


def _check_env_vars(text: str, f: RepoFacts) -> list:
    body = section_body(text, "configuration") or section_body(text, "配置") \
        or section_body(text, "environment")
    if not body:
        return []
    cited = set()
    for row in re.finditer(r"^\|\s*`?([A-Z][A-Z0-9_]{2,})`?\s*\|", body, re.MULTILINE):
        cited.add(row.group(1))
    if not cited:
        return []
    if not f.has_env_example and not any(p.startswith("config") for p in f.paths):
        return [Finding("R003", CRITICAL,
                        "Configuration table lists variables but the repo has no "
                        ".env.example, .env.sample or config/ to source them from",
                        ", ".join(sorted(cited)))]
    unknown = sorted(v for v in cited if v not in f.env_vars) if f.env_vars else []
    if unknown:
        return [Finding("R003", CRITICAL,
                        "Configuration table lists variables absent from "
                        ".env.example/.env.sample",
                        ", ".join(unknown))]
    return []


_PATH_TOKEN = re.compile(r"`([A-Za-z0-9_.][\w./*-]*/[\w./*-]*)`")

# Build outputs legitimately do not exist until the build runs; flagging them as
# missing would punish an accurate README.
_BUILD_OUTPUT = re.compile(r"^\.?/?(bin|build|dist|out|target|coverage|tmp|node_modules|vendor)(/|$)")


_HAS_EXT = re.compile(r"\.[A-Za-z0-9]{1,6}$")


def _check_paths(text: str, f: RepoFacts) -> list:
    """R004 is CRITICAL, so it must not fire on things that only look like paths.

    Three exclusions come from running this linter against real READMEs:
      - `fmt/test/lint/build/run` — slash-separated *alternatives*, not a path.
      - `.github/workflows/ci.yml` cited next to an external repository URL — a real
        path, in someone else's repo.
      - `./bin/api` — a build output that does not exist until the build runs.
    """
    prose = strip_code(text)
    top_level = {p.split("/", 1)[0] for p in f.paths}
    out, seen = [], set()
    for line in prose.splitlines():
        # Only a path that FOLLOWS the URL is plausibly that repository's — the
        # earlier line-wide exemption let any URL anywhere on the line launder a
        # fabricated local path.
        url = re.search(r"https?://\S+", line)
        url_end = url.end() if url else None
        for m in _PATH_TOKEN.finditer(line):
            raw = m.group(1)
            external_ref = url_end is not None and m.start() > url_end
            if "://" in raw or raw.startswith(("http", "-")) or " " in raw:
                continue
            if "{" in raw or "<" in raw:
                continue  # placeholder residue is R005's job, not a path claim
            candidate = raw.rstrip("/").split("*")[0].rstrip("/")
            # `./src/cli.js` and `src/cli.js` name the same file; both 2026-12-15 live-run
            # R004 findings were correct paths written with the leading `./`.
            while candidate.startswith("./"):
                candidate = candidate[2:]
            if not candidate or candidate in seen:
                continue
            seen.add(candidate)
            if _BUILD_OUTPUT.match(candidate):
                continue
            if candidate in f.paths:
                continue
            if any(p == candidate or p.startswith(candidate + "/") for p in f.paths):
                continue
            # Module paths and package coordinates are not filesystem paths.
            if re.match(r"^(github\.com|golang\.org|gopkg\.in|@[\w-]+)/", candidate):
                continue
            if external_ref:
                continue  # the line names another repository; the path is theirs
            segments = candidate.split("/")
            if (len(segments) >= 3 and segments[0] not in top_level
                    and not _HAS_EXT.search(candidate)):
                continue  # `fmt/test/lint/build/run`: a list, not a path
            out.append(Finding("R004", CRITICAL,
                               f"README cites path {raw!r} which does not exist in the repo",
                               raw))
    return out


def _check_placeholders(text: str) -> list:
    out = []
    for pattern, why in PLACEHOLDER_PATTERNS:
        m = re.search(pattern, text)
        if m:
            out.append(Finding("R005", CRITICAL, f"{why} left in the README", m.group(0)))
    return out


def _check_process_labels(text: str) -> list:
    prose = strip_code(text)
    out = []
    for pattern, why in PROCESS_LABEL_PATTERNS:
        m = re.search(pattern, prose, re.IGNORECASE if "\\b" not in pattern else 0)
        if m:
            out.append(Finding("R006", STANDARD,
                               f"{why} belongs in the assistant response, not the README",
                               m.group(0)))
    return out


def _sentence_around(text: str, index: int) -> str:
    start = max(text.rfind(".", 0, index), text.rfind("\n", 0, index)) + 1
    end = min(
        (i for i in (text.find(".", index), text.find("\n", index)) if i != -1),
        default=len(text),
    )
    return text[start:end]


def _check_metrics(text: str, f: RepoFacts) -> list:
    prose = text
    out = []
    # Flags go in `flags=`, never inline mid-pattern: Python rejects a `(?i)` that is
    # not at position 0 with "global flags not at the start of the expression".
    for cov in re.finditer(
        r"(?:~|about |around )?(\d{1,3}(?:\.\d+)?)\s*%[^.\n]{0,25}?coverage"
        r"|coverage[^.\n]{0,25}?(?:~|about |around )?(\d{1,3}(?:\.\d+)?)\s*%"
        r"|覆盖率[^。\n]{0,10}?(\d{1,3}(?:\.\d+)?)\s*%",
        prose,
        flags=re.IGNORECASE,
    ):
        number = next(g for g in cov.groups() if g)
        # A committed `target: 80%` licenses the sentence "the target is 80%". It does
        # not license "current coverage is 80%" — that asserts a measurement, and the
        # repo commits no measurement. Matching on the number alone conflated the two.
        sentence = _sentence_around(prose, cov.start())
        claims_measurement = bool(re.search(
            r"\b(current|currently|measured|achieved|sits at|now at|we (?:have|maintain)|"
            r"is at|actual|目前|当前|实际)\b", sentence, re.IGNORECASE))
        names_target = bool(re.search(
            r"\b(target|threshold|minimum|min|gate|goal|required|configured|floor|目标|阈值)\b",
            sentence, re.IGNORECASE))
        if number in f.coverage_numbers and names_target and not claims_measurement:
            continue
        if number in f.coverage_numbers and not claims_measurement and not names_target:
            out.append(Finding("R007", CRITICAL,
                               f"coverage percentage is ambiguous: {number}% is a "
                               f"committed target, so say so explicitly "
                               f"(\"target: {number}%\") rather than stating it bare",
                               cov.group(0).strip()))
            break
        if not f.has_coverage_artifact:
            reason = "no coverage config or target in repo"
        elif claims_measurement:
            reason = (f"this states a measured result; the repo commits target(s) "
                      f"{sorted(f.coverage_numbers) or '—'} and no coverage report")
        else:
            reason = (f"repo commits coverage target(s) "
                      f"{sorted(f.coverage_numbers) or '—'}, not this value")
        out.append(Finding("R007", CRITICAL,
                           f"coverage percentage claimed; {reason}", cov.group(0).strip()))
        break
    bench = re.search(r"\b\d[\d,.]*\s*(ns/op|sec/op|B/op|allocs/op)", prose)
    if bench and not f.has_benchmark_output:
        detail = ("a `func Benchmark…` exists but its OUTPUT is not committed"
                  if f.has_benchmarks else "no benchmark in repo")
        out.append(Finding("R007", CRITICAL,
                           f"benchmark numbers quoted; {detail}", bench.group(0).strip()))
    thr = re.search(r"\b\d[\d,.]*\s*[KkMm]?\+?\s*(TPS|QPS|RPS|req/s|requests per second|事务)", prose)
    if thr:
        out.append(Finding("R007", CRITICAL,
                           "throughput claim cannot be derived from repository files",
                           thr.group(0).strip()))
    count = re.search(r"\b(\d{1,4})\s+(tests|test cases|个测试)\b", prose)
    if count:
        out.append(Finding("R007", CRITICAL,
                           "exact test count is a run-time result, not a repository fact",
                           count.group(0).strip()))
    lat = re.search(r"\b[pP]9[59]\b[^.\n]{0,30}?\d+\s*ms", prose)
    if lat:
        out.append(Finding("R007", CRITICAL,
                           "latency percentile quoted with no load-test artifact",
                           lat.group(0).strip()))
    return out


def _check_badges(text: str, f: RepoFacts) -> list:
    out = []
    for m in re.finditer(r"!\[[^\]]*\]\((https?://[^)]+)\)", text):
        url = m.group(1)
        wf = re.search(r"/actions/workflows/([^/]+)/badge\.svg", url)
        if wf and wf.group(1) not in f.workflows:
            out.append(Finding("R008", CRITICAL,
                               f"CI badge points at workflow {wf.group(1)!r} that is not in "
                               ".github/workflows", url))
        if "codecov.io" in url and not f.has_codecov:
            out.append(Finding("R008", CRITICAL,
                               "codecov badge without a codecov config in the repo", url))
        if "coveralls" in url and not f.has_coveralls:
            out.append(Finding("R008", CRITICAL,
                               "coveralls badge without a coveralls config in the repo", url))
        if re.search(r"shields\.io/badge/license", url) and not f.has_license:
            out.append(Finding("R008", CRITICAL,
                               "license badge without a LICENSE file in the repo", url))
        if "shields.io/npm/" in url and not f.has_package_json:
            out.append(Finding("R008", CRITICAL,
                               "npm badge without a package.json in the repo", url))
        # Standard, not critical: a Release can also be created by hand in the GitHub UI,
        # which no file records. Without a workflow the badge most likely renders
        # "no releases"; a tags-only repo wants github/v/tag.
        if "shields.io/github/v/release/" in url and not f.has_release_workflow:
            out.append(Finding("R015", STANDARD,
                               "release badge, but no workflow creates GitHub Releases — it reads "
                               "Releases, not tags (use github/v/tag for a tags-only repo)", url))
    return out


def _check_toc(text: str) -> list:
    titles = {t.strip().lower() for _, t in headings(text)}
    slugs = {_slug(t) for _, t in headings(text)}
    out = []
    for m in re.finditer(r"^\s*[-*]\s+\[([^\]]+)\]\(#([\w一-鿿-]+)\)\s*$",
                         text, re.MULTILINE):
        label, anchor = m.group(1), m.group(2)
        if anchor not in slugs:
            out.append(Finding("R010", STANDARD,
                               f"ToC entry {label!r} links to #{anchor}, which no heading produces",
                               m.group(0).strip()))
        elif _slug(label) != anchor and label.strip().lower() not in titles:
            out.append(Finding("R010", STANDARD,
                               f"ToC label {label!r} does not match the heading it links to",
                               m.group(0).strip()))
    return out


def _check_double_language(text: str) -> list:
    out = []
    for _, title in headings(text):
        if re.search(r"[A-Za-z]{3,}\s*/\s*[一-鿿]", title) or \
           re.search(r"[一-鿿]\s*/\s*[A-Za-z]{3,}", title):
            out.append(Finding("R011", STANDARD,
                               "double-language heading; pick one language per heading", title))
    return out


def _check_unknown_type(f: RepoFacts) -> list:
    """An undetermined type silently disabled every section check.

    `REQUIRED_SECTIONS.get("unknown")` returns None, so `missing_sections` returned []
    and the run printed a clean PASS for a repository the skill would have refused to
    document. Say it out loud instead: the caller either fixes discovery or passes
    `--type=`.
    """
    if f.project_type in REQUIRED_SECTIONS:
        return []
    return [Finding("R013", STANDARD,
                    f"project type is {f.project_type!r}: section checks did not run. "
                    f"Pass --type=<service|cli|library|monorepo|lightweight> to grade "
                    f"structure, or fix discovery",
                    f"discovery verdict: {f.verdict}")]


def _check_required_sections(text: str, f: RepoFacts) -> list:
    """Split by consequence, not by uniformity.

    Reporting every missing required section as one STANDARD finding meant a README
    consisting of a title and one sentence returned PASS — while the skill's own
    scorecard lists Quick Start as Critical C3. The section that carries the reader
    from "found the repo" to "ran the thing" is now CRITICAL; the rest stay STANDARD.
    """
    missing = missing_sections(text, f.project_type)
    if not missing:
        return []
    primary = [s for s in missing if s in PRIMARY_SECTIONS.get(f.project_type, ())]
    secondary = [s for s in missing if s not in primary]
    out = []
    # Matched on heading NAMES (SECTION_ALIASES), so the message says that and no more. In the
    # 2026-12-15 live run, 11 of 18 baseline READMEs were flagged here while carrying a working
    # path under another heading (`Usage`, `Development`, `Crates`, `Building and testing`).
    if primary:
        out.append(Finding("R009", CRITICAL,
                           f"{f.project_type} README has no section titled as its primary entry "
                           f"path (this skill's names and their aliases)",
                           ", ".join(primary)))
    if secondary:
        out.append(Finding("R012", STANDARD,
                           f"{f.project_type} README is missing required sections",
                           ", ".join(secondary)))
    return out


# ── Scorecard ───────────────────────────────────────────────────
# Keep in sync with SKILL.md §README Quality Scorecard (guarded by
# tests/test_skill_contract.py::TestScorecard).

NA = "N/A"
UNCHECKED = "UNCHECKED"

# S2/S3/S4 were uniform requirements, which made the skill's own Template B
# unpassable: a Library README has no Structure section, must not invent a
# Configuration section, and cannot show a lint command a repo without a linter does
# not have. Three automatic failures out of six meant a correct Library README scored
# 3/6 and failed the tier the skill grades it with.
STANDARD_SCOPE = {
    "S2": ("service", "monorepo", "lightweight"),
    "S3": ("service",),
}


# Explicit runners only. A generic `check` used to count, so `make check-types` running
# `tsc --noEmit` satisfied "testing commands included" while running no tests at all.
_TEST_RUNNER = re.compile(
    r"\b(?:go\s+test|cargo\s+test|mvn\s+(?:\S+\s+)*test|gradle\s+\S*test|dotnet\s+test|"
    r"pytest|py\.test|python\s+-m\s+pytest|tox|nose2|"
    r"jest|vitest|mocha|ava|node\s+--test|npm\s+(?:run\s+)?test|yarn\s+test|pnpm\s+test|"
    r"rspec|phpunit|ctest|bats|gotestsum)\b",
    re.IGNORECASE,
)
_LINT_RUNNER = re.compile(
    r"\b(?:golangci-lint|go\s+vet|staticcheck|cargo\s+clippy|ruff|flake8|pylint|mypy|"
    r"eslint|biome|prettier\s+--check|rubocop|checkstyle|clang-tidy|shellcheck)\b",
    re.IGNORECASE,
)


def _resolve(head: str, f: RepoFacts) -> str:
    """Return the text to inspect: a wrapper target's recipe when we can read it,
    otherwise the command itself. `make check` whose recipe is `go test ./...` is a test
    command; `make check-types` whose recipe is `tsc --noEmit` is not. The target NAME
    settles neither."""
    m = re.match(rf"^make\s+(?:-C\s+\S+\s+)?({_TARGET})", head)
    if m:
        return _make_effective_recipe(m.group(1), f.make_recipes) or head
    m = re.match(rf"^(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?({_SCRIPT})", head)
    if m:
        return f.npm_script_bodies.get(m.group(1), head)
    return head


def _has_test_command(text: str, f: RepoFacts) -> bool:
    for cmd in shell_commands(text):
        head = strip_wrappers(cmd.split("#", 1)[0].strip())
        if _TEST_RUNNER.search(_resolve(head, f)):
            return True
    return False


def _has_lint_command(text: str, f: RepoFacts) -> bool:
    for cmd in shell_commands(text):
        head = strip_wrappers(cmd.split("#", 1)[0].strip())
        if _LINT_RUNNER.search(_resolve(head, f)):
            return True
    return False


def _section_present(text: str, key: str) -> bool:
    blob = "\n".join(t.lower() for _, t in headings(text))
    return any(alias in blob for alias in SECTION_ALIASES.get(key, [key]))


def scorecard(readme_text: str, facts: RepoFacts, findings=None) -> dict:
    """Compute the three tiers, marking each item PASS / FAIL / N/A / UNCHECKED.

    Two honesty rules are baked in:

    * **N/A items leave the denominator.** A Library is not graded on Configuration.
      The tier is reported as "passed/applicable", so a correct README of any type can
      reach the bar.
    * **UNCHECKED is not PASS.** Audience declaration (S6), template-routing
      correctness (C4), and optional-section gating (H4) need a human. They are named
      and excluded rather than silently counted as passes.
    """
    findings = lint(readme_text, facts) if findings is None else findings
    codes = {f.code for f in findings}
    ptype = facts.project_type
    has_config_evidence = facts.has_env_example or any(
        p == "config" or p.startswith("config/") for p in facts.paths)
    repo_has_linter = (
        any("lint" in t for t in facts.make_targets)
        or any("lint" in sc for sc in facts.npm_scripts)
        or any(p.startswith((".golangci", ".eslintrc", "eslint.config", ".ruff")) or
               p in ("ruff.toml", ".flake8") for p in facts.paths)
    )

    def scoped(item, extra=False):
        allowed = STANDARD_SCOPE.get(item)
        if allowed is None:
            return True
        return ptype in allowed or extra

    critical = {
        "C1": "FAIL" if codes & {"R003", "R004", "R007"} else "PASS",
        "C2": "FAIL" if codes & {"R001", "R002", "R005", "R008", "R014"} else "PASS",
        "C3": "FAIL" if "R009" in codes else "PASS",
        "C4": UNCHECKED,   # the type is an input here, not something to verify
    }
    standard = {
        "S1": "FAIL" if codes & {"R001", "R002"} else "PASS",
        "S2": ("PASS" if _section_present(readme_text, "structure") else "FAIL")
              if scoped("S2") else NA,
        "S3": ("PASS" if _section_present(readme_text, "configuration") else "FAIL")
              if scoped("S3", extra=has_config_evidence) else NA,
        "S4": _score_testing(readme_text, facts, repo_has_linter),
        "S5": "FAIL" if codes & {"R008", "R015"} else "PASS",
        "S6": UNCHECKED,   # audience/language live in the response, not the file
    }
    hygiene = {
        "H1": "PASS" if _section_present(readme_text, "maintenance") else "FAIL",
        "H2": "FAIL" if "R006" in codes else "PASS",
        "H3": "FAIL" if "R010" in codes or "R011" in codes else "PASS",
        "H4": UNCHECKED,
    }

    def tally(tier):
        applicable = {k: v for k, v in tier.items() if v not in (NA, UNCHECKED)}
        passed = sum(1 for v in applicable.values() if v == "PASS")
        return passed, len(applicable)

    cp, ct = tally(critical)
    sp, st = tally(standard)
    hp, ht = tally(hygiene)
    # Two thirds of applicable items, rounded up — the same bar 4/6 and 3/4 expressed
    # so it survives items dropping out as N/A.
    s_bar = -(-2 * st // 3)
    h_bar = -(-2 * ht // 3)
    machine = "PASS" if (cp == ct and sp >= s_bar and hp >= h_bar) else "FAIL"
    if "R013" in codes:
        machine = "INCOMPLETE"

    unchecked = sorted(k for tier in (critical, standard, hygiene)
                       for k, v in tier.items() if v == UNCHECKED)
    # C4 is a Critical item and is never machine-scored, so a clean run has not
    # established that the whole card passes — only that nothing a script can see is
    # wrong. Reporting that as PASS overstates it; the human step is not optional.
    if machine == "PASS" and unchecked:
        final = "PENDING_HUMAN_REVIEW"
    else:
        final = machine
    return {
        "critical": critical, "standard": standard, "hygiene": hygiene,
        "totals": {"critical": f"{cp}/{ct}", "standard": f"{sp}/{st}",
                   "hygiene": f"{hp}/{ht}"},
        "thresholds": {"standard": s_bar, "hygiene": h_bar},
        "machine_result": machine,
        "final_result": final,
        "summary": (f"Critical: {cp}/{ct} | Standard: {sp}/{st} applicable "
                    f"(need {s_bar}) | Hygiene: {hp}/{ht} applicable (need {h_bar}) "
                    f"-> machine {machine}; final {final}"),
        "unchecked": unchecked,
        "not_applicable": sorted(k for tier in (critical, standard, hygiene)
                                 for k, v in tier.items() if v == NA),
    }


def _score_testing(readme_text: str, facts: RepoFacts, repo_has_linter: bool) -> str:
    """S4. A test command is always required. Lint is required only when the repo has
    a linter to run — demanding one of a repo with no lint config asks the README to
    invent a command, which C2 then flags."""
    if not _has_test_command(readme_text, facts):
        return "FAIL"
    if repo_has_linter and not _has_lint_command(readme_text, facts):
        return "FAIL"
    return "PASS"


def lint(readme_text: str, facts: RepoFacts) -> list:
    findings = []
    findings += _check_commands(readme_text, facts)
    findings += _check_install_by_name(readme_text, facts)
    findings += _check_env_vars(readme_text, facts)
    findings += _check_paths(readme_text, facts)
    findings += _check_placeholders(readme_text)
    findings += _check_process_labels(readme_text)
    findings += _check_metrics(readme_text, facts)
    findings += _check_badges(readme_text, facts)
    findings += _check_unknown_type(facts)
    findings += _check_required_sections(readme_text, facts)
    findings += _check_toc(readme_text)
    findings += _check_double_language(readme_text)
    return findings


def summarize(findings: list) -> dict:
    """`result` is four-valued, because three distinct things were being reported as PASS.

    FAIL        a critical finding — the README asserts what the repo does not support
    INCOMPLETE  R013: the project type is unknown, so structure was never graded
    WARN        standard findings only — checked, real defects, none of them vetoing
    PASS        checked, nothing found

    WARN exists because the previous version returned PASS with an outstanding R012,
    contradicting its own docstring. Exit status still keys on FAIL alone: the skill's
    Standard tier tolerates up to two failures by design, so a warning must not break a
    caller's gate — but it must not read as clean either.
    """
    crit = [f for f in findings if f.severity == CRITICAL]
    codes = sorted({f.code for f in findings})
    if crit:
        result = "FAIL"
    elif "R013" in codes:
        result = "INCOMPLETE"
    elif findings:
        result = "WARN"
    else:
        result = "PASS"
    return {
        "critical": len(crit),
        "standard": len(findings) - len(crit),
        "codes": codes,
        "result": result,
    }


def main(argv: list) -> int:
    override = ""
    args = []
    for a in argv:
        if a.startswith("--type="):
            override = a.split("=", 1)[1]
        else:
            args.append(a)
    if not args:
        print(__doc__.strip())
        return 2
    repo = Path(args[0])
    readme = Path(args[1]) if len(args) > 1 else repo / "README.md"
    if not readme.is_file():
        print(f"no README at {readme}", file=sys.stderr)
        return 2
    if override and override not in REQUIRED_SECTIONS:
        print(f"unknown --type={override}; expected one of "
              f"{sorted(REQUIRED_SECTIONS)}", file=sys.stderr)
        return 2
    facts = scan_repo(repo, project_type=override)
    print(f"# project_type={facts.project_type} (base={facts.base_type}) "
          f"verdict={facts.verdict}")
    text = readme.read_text(encoding="utf-8")
    findings = lint(text, facts)
    for f in findings:
        print(f)
    card = scorecard(text, facts, findings)
    print("# " + card["summary"])
    if card["not_applicable"]:
        print("# not applicable to this project type: "
              + ", ".join(card["not_applicable"]))
    if card["unchecked"]:
        print("# needs a human before this is a PASS: " + ", ".join(card["unchecked"]))
    print(json.dumps({**summarize(findings), "scorecard": card["totals"],
                      "machine_result": card["machine_result"],
                      "final_result": card["final_result"],
                      "unchecked": card["unchecked"]}, ensure_ascii=False))
    return 1 if any(f.severity == CRITICAL for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
