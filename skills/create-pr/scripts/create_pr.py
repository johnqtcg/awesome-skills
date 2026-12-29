#!/usr/bin/env python3
"""Automate gate checks and PR body generation for create-pr skill."""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    import yaml  # type: ignore
except Exception:  # pragma: no cover - optional dependency
    yaml = None


PASS = "PASS"
FAIL = "FAIL"
SUPPRESSED = "SUPPRESSED"
NA = "N/A"

SIZE_THRESHOLD_WARN = 400    # lines: review quality degrades above this
SIZE_THRESHOLD_STRONG = 800  # lines: strong recommendation to split

# git push transmits every commit in the range, so the secret scan must read the
# whole pushed history, not only its net diff. The cap keeps a pathological range
# from stalling the gate; exceeding it is a hard blocker, never a silent pass.
SECRET_SCAN_COMMIT_LIMIT = 500

QUALITY_DIMENSIONS = ("test", "lint", "build")

# The rendered body must not turn an unassessed compatibility status into a verdict.
COMPAT_BODY_LABELS = {
    "compatible": "non-breaking",
    "breaking": "breaking",
    "unknown": "unknown (not assessed)",
}
COMPAT_BREAKING_LABELS = {
    "compatible": "no",
    "breaking": "yes",
    "unknown": "unknown — not assessed",
}

CONVENTIONAL_RE = re.compile(
    r"^(feat|fix|chore|docs|refactor|perf|test|build|ci|style|revert)(\([^)]+\))?!?: ([^\r\n]+)$"
)
BRANCH_NAME_RE = re.compile(
    r"^(feature|fix|refactor|hotfix|release|docs|chore|test|perf|ci)/[a-z0-9][a-z0-9._-]*$"
)
NON_IMPERATIVE_PREFIX_RE = re.compile(
    r"(?i)^(added|adds|adding|fixed|fixes|fixing|updated|updates|updating|"
    r"implemented|implements|implementing|changed|changes|changing|removed|"
    r"removes|removing|supported|supports|supporting|used|uses|using)\b"
)

DEFAULT_SECRET_INCLUDE_EXTENSIONS = [
    ".go",
    ".py",
    ".js",
    ".ts",
    ".tsx",
    ".java",
    ".rb",
    ".php",
    ".yaml",
    ".yml",
    ".json",
    ".toml",
    ".ini",
    ".env",
    ".sh",
    ".sql",
    ".tf",
    ".pem",
    ".key",
    ".p12",
    ".pfx",
]


DEFAULT_SECRET_ALLOW_PATTERNS = [
    r"(?i)(example|dummy|sample|placeholder|changeme|test(_|-)only)",
    r"(?i)redacted",
]

DEFAULT_CONFIG = {
    "base": "main",
    "reviewers": "",
    "docs_status": "na",
    "compat_status": "unknown",
    "timeout": 1200,
    "check_cmd": [],
    "create_pr": False,
    "dry_run": False,
    "update_existing_pr": True,
    "quality": {"enabled": True},
    "security_tools": {"enabled": True},
    "branch_protection": {
        "enabled": True,
        "require_pr_reviews": True,
        "require_status_checks": True,
        "required_checks": [],
    },
    "secret_scan": {
        "enabled": True,
        # Empty means scan added lines in every text diff. Repositories may opt
        # into a narrower list, but the secure default must not skip docs,
        # extensionless files, or key material.
        "include_extensions": [],
        "exclude_paths": [],
        "allow_patterns": DEFAULT_SECRET_ALLOW_PATTERNS,
    },
    "conflict_scan": {
        "enabled": True,
        # Empty means every tracked text file, matching the SKILL.md git grep: an
        # extension list silently skipped markers in .rs, .c, Dockerfile, .kt, ...
        "include_extensions": [],
        "exclude_paths": [r"^vendor/", r"^third_party/"],
        "scan_changed_files_only": True,
    },
}

SECRET_PATTERNS = {
    "aws_access_key": re.compile(r"AKIA[0-9A-Z]{16}"),
    # Any armored private key: PKCS#8 `PRIVATE KEY`, and the typed forms `RSA PRIVATE KEY`,
    # `EC PRIVATE KEY`, `OPENSSH PRIVATE KEY`, `ENCRYPTED PRIVATE KEY`, `PGP PRIVATE KEY BLOCK`.
    # The pattern this replaced, `BEGIN (RSA|EC|OPENSSH|PRIVATE) KEY`, matched only PKCS#8: the
    # typed headers put PRIVATE between the type and KEY, so an RSA key pasted into a .txt passed.
    "private_key": re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----"),
    "github_pat": re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"),
    "slack_token": re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"),
    "google_api_key": re.compile(r"AIza[0-9A-Za-z_-]{35}"),
    "generic_secret": re.compile(
        r"(?i)\b(password|passwd|secret|token|api[-_]?key|access[-_]?key|private[-_]?key)\b\s*[:=]\s*['\"]?[^'\"\s]{8,}"
    ),
}

SECRET_ASSIGNMENT_RE = re.compile(
    r"(?i)\b(password|passwd|secret|token|api[-_]?key|access[-_]?key|private[-_]?key)\b\s*[:=]\s*['\"]?([^'\"\s]+)"
)
SECRET_PLACEHOLDER_RE = re.compile(
    r"(?i)^(example|dummy|sample|placeholder|redacted|changeme|todo|tbd|none|null|nil|xxxx+|test([_-]|$))"
)
SECRET_REFERENCE_RE = re.compile(
    r"(\$\{?[A-Z_][A-Z0-9_]*\}?|os\.getenv\(|getenv\(|process\.env\.|viper\.get|string\(|fmt\.sprint\()",
    re.IGNORECASE,
)
SENSITIVE_FILENAME_RE = re.compile(
    r"(?i)(^|/)(\.env(?:\..+)?|id_(?:rsa|dsa|ecdsa|ed25519)|[^/]+\.(?:pem|key|p12|pfx))$"
)
# Git writes conflict markers at column 0. A lone `=======` is not checked: it is a
# Markdown/reStructuredText heading underline, while a real conflict always carries
# `<<<<<<<` and `>>>>>>>` lines. Either of those alone is enough to block, as in the
# SKILL.md command; a fixture that needs one belongs in conflict_scan.exclude_paths.
CONFLICT_MARKER_ERE = r"^(<<<<<<<|>>>>>>>)( |$)"
# `git grep -z -n` prints `path\0line\0text\n`; the path may hold any byte but NUL.
GIT_GREP_Z_LINE_RE = re.compile(rb"([^\0]*)\0(\d+)\0([^\n]*)\n?")


@dataclass
class CommandResult:
    cmd: str
    rc: int
    stdout: str
    stderr: str


@dataclass
class GateResult:
    gate: str
    status: str
    evidence: str
    details: List[str] = field(default_factory=list)
    blocks_ready: bool = False
    blocks_publish: bool = False


@dataclass
class Settings:
    repo: Path
    base: str
    branch: str
    title: str
    issue: str
    reviewers: str
    create_pr: bool
    dry_run: bool
    timeout: int
    pr_body_out: Optional[Path]
    json_out: Optional[Path]
    docs_status: str
    compat_status: str
    check_cmd: List[str]
    quality_enabled: bool
    quality_dimension_cmds: Dict[str, List[str]]
    quality_not_applicable: List[str]
    security_tools_enabled: bool
    branch_protection_enabled: bool
    branch_protection_require_pr_reviews: bool
    branch_protection_require_status_checks: bool
    branch_protection_required_checks: List[str]
    labels: str
    update_existing_pr: bool
    secret_scan_enabled: bool
    secret_include_extensions: List[str]
    secret_exclude_regex: List[re.Pattern[str]]
    secret_allow_regex: List[re.Pattern[str]]
    conflict_scan_enabled: bool
    conflict_include_extensions: List[str]
    conflict_exclude_regex: List[re.Pattern[str]]
    conflict_scan_changed_files_only: bool
    config_source: str
    problem: str = ""
    approach: str = ""
    risk: str = ""
    rollback: str = ""
    monitoring: str = ""
    migration_notes: str = ""
    confirm_self_review: bool = False
    secret_policy_note: str = ""


@dataclass
class Context:
    repo: Path
    base: str
    branch: str
    changed_files: List[Path] = field(default_factory=list)
    test_results: List[CommandResult] = field(default_factory=list)
    uncovered_risks: List[dict] = field(default_factory=list)
    high_risk_areas: List[str] = field(default_factory=list)
    pr_meta: Dict[str, Any] = field(default_factory=dict)
    pr_title: str = ""
    quality_coverage: Dict[str, str] = field(default_factory=dict)


@dataclass
class AddedLine:
    path: str
    line_no: int
    text: str
    commit: str = ""  # empty when the line comes from the net origin/base...HEAD diff


@dataclass
class QualityCheck:
    cmd: str
    dimensions: List[str]  # which of QUALITY_DIMENSIONS this command produces evidence for
    source: str
    # Set when the command is in a mode that executes no check. The dimensions it
    # would have covered move to rejected_dimensions so the gate can name the gap.
    rejected: str = ""
    rejected_dimensions: List[str] = field(default_factory=list)


def run_cmd(cmd: Sequence[str], cwd: Path, timeout: int = 1200) -> CommandResult:
    try:
        proc = subprocess.run(
            list(cmd),
            cwd=str(cwd),
            capture_output=True,
            text=True,
            errors="replace",  # a changed file may be in GBK or Latin-1, and its diff with it
            timeout=timeout,
            check=False,
        )
        # NUL-separated output is a list of paths, and a path may begin with a space:
        # stripping it renamed that file, which dropped it from the secret scan.
        stdout = proc.stdout if "\0" in proc.stdout else proc.stdout.strip()
        return CommandResult(" ".join(shlex.quote(x) for x in cmd), proc.returncode, stdout, proc.stderr.strip())
    except FileNotFoundError as exc:
        return CommandResult(" ".join(shlex.quote(x) for x in cmd), 127, "", str(exc))
    except subprocess.TimeoutExpired:
        return CommandResult(" ".join(shlex.quote(x) for x in cmd), 124, "", f"timeout after {timeout}s")


# Quality and security commands run under POSIX sh with the environment this script
# inherited, which is what typing the command in the shell that started the script
# gives. A non-interactive sh reads no startup file. zsh reads ~/.zshenv even under
# `-c`, and a login shell re-reads the profile on top of the inherited variables: a
# profile that put an older `go` first on PATH while the inherited GOROOT pointed at a
# newer toolchain failed every build with "compile: version ... does not match go tool
# version". /bin/zsh is also not part of a default Debian, Ubuntu, or Alpine install.
CHECK_SHELL = ("/bin/sh", "-c")


def run_shell(cmd: str, cwd: Path, timeout: int = 1800) -> CommandResult:
    return run_cmd([*CHECK_SHELL, cmd], cwd, timeout=timeout)


def git_paths_cmd(*args: str) -> List[str]:
    """A git command whose output contains paths.

    ``core.quotePath=true`` (the default) renders a non-ASCII path as its escaped
    display form (``"\351\205\215.go"``). Comparing that against a path read from
    another git command silently never matches, which drops the file from the scan.
    """
    return ["git", "-c", "core.quotePath=false", *args]


def split_nul(payload: str) -> List[str]:
    return [chunk for chunk in payload.split("\0") if chunk]


def short_output(result: CommandResult, limit: int = 220) -> str:
    text = result.stdout if result.stdout else result.stderr
    text = text.replace("\n", " | ").replace("\0", " ").strip()
    if len(text) <= limit:
        return text
    return text[:limit] + "..."


def listed(items: Sequence[str], limit: int = 3) -> str:
    """The first *limit* findings for an evidence line, and how many more there are.

    Of a gate's result the report and the PR body print that line; ``details`` go to --json-out.
    """
    more = f", and {len(items) - limit} more" if len(items) > limit else ""
    return ", ".join(items[:limit]).replace("\n", " ") + more


def add_uncovered(ctx: Context, area: str, reason: str, impact: str, action: str, owner: str) -> None:
    ctx.uncovered_risks.append(
        {
            "area": area,
            "why": reason,
            "impact": impact,
            "action": action,
            "owner": owner,
        }
    )


def deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def as_list(value: Any, default: Optional[List[str]] = None) -> List[str]:
    if value is None:
        return default[:] if default else []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [str(x) for x in value]
    return default[:] if default else []


DOCS_STATUS_CHOICES = ("yes", "no", "na")
COMPAT_STATUS_CHOICES = ("compatible", "breaking", "unknown")


def config_bool(section: Dict[str, Any], key: str, default: bool, where: str) -> bool:
    """A config switch must be a real boolean.

    ``bool("false")`` is True: a quoted ``create_pr: "false"`` turned a report-only
    run into one that pushes. A wrong type fails the load instead of being guessed.
    """
    value = section.get(key, default)
    if isinstance(value, bool):
        return value
    raise ValueError(f"{where}{key} must be true or false, got {value!r}")


def config_choice(value: Any, key: str, choices: Sequence[str]) -> str:
    """Validate a config value against the same choices the CLI flag accepts.

    YAML 1.1 reads an unquoted ``yes`` / ``no`` as a boolean; for the yes/no/na field
    that is mapped back. Without this, ``docs_status: no`` became ``"False"`` and the
    docs check never fired, and ``compat_status: non-breaking`` passed Gate F.
    """
    if isinstance(value, bool) and "yes" in choices and "no" in choices:
        value = "yes" if value else "no"
    if isinstance(value, str) and value in choices:
        return value
    raise ValueError(f"{key} must be one of {', '.join(choices)}, got {value!r}")


def compile_regexes(patterns: Sequence[str]) -> List[re.Pattern[str]]:
    result: List[re.Pattern[str]] = []
    for pattern in patterns:
        try:
            result.append(re.compile(pattern))
        except re.error:
            continue
    return result


def match_any(regexes: Sequence[re.Pattern[str]], text: str) -> bool:
    return any(r.search(text) for r in regexes)


def read_config_file(path: Path) -> Dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(str(path))
    return parse_config_text(path.read_text(), path.suffix)


def parse_config_text(text: str, suffix: str) -> Dict[str, Any]:
    if suffix.lower() == ".json":
        data = json.loads(text)
    else:
        if yaml is None:
            raise RuntimeError("PyYAML is required for .yaml/.yml config files")
        data = yaml.safe_load(text)
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValueError("config root must be an object/map")
    return data


def base_revision_secret_scan(
    repo: Path,
    base: str,
    config_path: Path,
    branch_section: Dict[str, Any],
    timeout: int,
) -> Tuple[Dict[str, Any], str]:
    """The ``secret_scan`` section as ``origin/<base>`` has it, and a note when they differ.

    An auto-discovered config is a file in the branch being pushed, so a commit in that branch
    could disable the scan or allow-list everything for its own push. Measured 2026-12-04:
    ``allow_patterns: [".*"]`` or ``exclude_paths: [".*"]`` turned a planted token into PASS, and
    ``enabled: false`` pushed it as a draft. The secret policy is therefore read from the base
    revision: a branch can propose a change, and it applies once merged. An explicit
    ``--config`` or ``--no-secret-scan`` is the user's own decision and is not overridden.
    """
    try:
        rel = config_path.resolve().relative_to(repo.resolve()).as_posix()
    except ValueError:
        return branch_section, ""
    shown = run_cmd(["git", "show", f"origin/{base}:{rel}"], repo, timeout)
    parse_errors = (ValueError, RuntimeError) + ((yaml.YAMLError,) if yaml is not None else ())
    if shown.rc != 0:
        base_section: Dict[str, Any] = {}
        where = f"the base branch (origin/{base} has no {rel})"
    else:
        try:
            base_section = parse_config_text(shown.stdout, config_path.suffix).get("secret_scan", {}) or {}
            where = f"origin/{base}:{rel}"
        except parse_errors as exc:
            base_section, where = {}, f"origin/{base}:{rel}, which could not be parsed ({exc})"
    if base_section == branch_section:
        return base_section, ""
    applied = f"the settings in {where}" if base_section else "built-in defaults"
    return base_section, (
        f"secret_scan in {rel} differs from {where}; this push is scanned with {applied}. "
        "A branch cannot relax the scan of its own push -- the change applies once merged, "
        "or pass --config explicitly"
    )


def find_config_path(repo: Path, explicit: str, no_config: bool) -> Optional[Path]:
    if no_config:
        return None
    if explicit:
        return Path(explicit).expanduser().resolve()
    for name in (".create-pr.yaml", ".create-pr.yml", ".create-pr.json"):
        candidate = repo / name
        if candidate.exists():
            return candidate
    return None


def resolve_settings(args: argparse.Namespace, repo: Path, branch: str) -> Settings:
    config_path = find_config_path(repo, args.config, args.no_config)
    config = DEFAULT_CONFIG
    source = "builtin-default"

    if config_path:
        loaded = read_config_file(config_path)
        config = deep_merge(DEFAULT_CONFIG, loaded)
        source = str(config_path)

    base = args.base or str(config.get("base", "main"))
    reviewers = args.reviewers if args.reviewers is not None else str(config.get("reviewers", ""))
    labels = args.labels if args.labels is not None else str(config.get("labels", ""))
    title = args.title if args.title is not None else ""
    issue = args.issue if args.issue is not None else ""

    docs_status = (
        args.docs_status
        if args.docs_status is not None
        else config_choice(config.get("docs_status", "na"), "docs_status", DOCS_STATUS_CHOICES)
    )
    compat_status = (
        args.compat_status
        if args.compat_status is not None
        else config_choice(config.get("compat_status", "unknown"), "compat_status", COMPAT_STATUS_CHOICES)
    )

    timeout = args.timeout if args.timeout is not None else int(config.get("timeout", 1200))

    check_cmd = args.check_cmd if args.check_cmd else as_list(config.get("check_cmd"), default=[])

    quality_cfg = config.get("quality", {}) or {}
    quality_enabled = config_bool(quality_cfg, "enabled", True, "quality.")
    if args.quality is not None:
        quality_enabled = args.quality

    quality_dimension_cmds: Dict[str, List[str]] = {}
    for dimension in QUALITY_DIMENSIONS:
        cli_value = getattr(args, f"{dimension}_cmd", None) or []  # --test-cmd/--lint-cmd/--build-cmd
        quality_dimension_cmds[dimension] = (
            [str(x) for x in cli_value]
            if cli_value
            else as_list(quality_cfg.get(f"{dimension}_cmd"), [])
        )

    quality_not_applicable = [
        str(x).strip().lower()
        for x in (getattr(args, "quality_na", None) or as_list(quality_cfg.get("not_applicable"), []))
        if str(x).strip()
    ]

    security_enabled = config_bool(config.get("security_tools", {}) or {}, "enabled", True, "security_tools.")
    if args.security_tools is not None:
        security_enabled = args.security_tools

    branch_protection_cfg = config.get("branch_protection", {}) or {}
    branch_protection_enabled = config_bool(branch_protection_cfg, "enabled", True, "branch_protection.")
    if args.branch_protection is not None:
        branch_protection_enabled = args.branch_protection
    branch_protection_require_pr_reviews = config_bool(
        branch_protection_cfg, "require_pr_reviews", True, "branch_protection."
    )
    branch_protection_require_status_checks = config_bool(
        branch_protection_cfg, "require_status_checks", True, "branch_protection."
    )
    branch_protection_required_checks = as_list(branch_protection_cfg.get("required_checks"), default=[])

    create_pr = config_bool(config, "create_pr", False, "")
    if args.create_pr:
        create_pr = True

    dry_run = config_bool(config, "dry_run", False, "") or bool(args.dry_run)

    update_existing_pr = config_bool(config, "update_existing_pr", True, "")
    if args.update_existing_pr is not None:
        update_existing_pr = args.update_existing_pr

    secret_cfg = config.get("secret_scan", {}) or {}
    secret_policy_note = ""
    if config_path and not args.config:
        # Compare the raw sections: `config` already has the defaults merged in, and the base
        # revision's copy does not, so comparing those would call identical files different.
        base_raw, secret_policy_note = base_revision_secret_scan(
            repo, base, config_path, loaded.get("secret_scan", {}) or {}, timeout
        )
        if secret_policy_note:
            secret_cfg = deep_merge(DEFAULT_CONFIG["secret_scan"], base_raw)
    secret_scan_enabled = config_bool(secret_cfg, "enabled", True, "secret_scan.")
    if args.secret_scan is not None:
        secret_scan_enabled = args.secret_scan

    secret_include = as_list(secret_cfg.get("include_extensions"), DEFAULT_SECRET_INCLUDE_EXTENSIONS)
    secret_exclude_regex = compile_regexes(as_list(secret_cfg.get("exclude_paths"), []))
    secret_allow_regex = compile_regexes(as_list(secret_cfg.get("allow_patterns"), DEFAULT_SECRET_ALLOW_PATTERNS))

    conflict_cfg = config.get("conflict_scan", {}) or {}
    conflict_scan_enabled = config_bool(conflict_cfg, "enabled", True, "conflict_scan.")
    if args.conflict_scan is not None:
        conflict_scan_enabled = args.conflict_scan

    conflict_include = as_list(conflict_cfg.get("include_extensions"), [])
    conflict_exclude_regex = compile_regexes(as_list(conflict_cfg.get("exclude_paths"), []))
    conflict_scan_changed_files_only = config_bool(
        conflict_cfg, "scan_changed_files_only", True, "conflict_scan."
    )

    pr_body_out = Path(args.pr_body_out).expanduser().resolve() if args.pr_body_out else None
    json_out = Path(args.json_out).expanduser().resolve() if args.json_out else None

    def narrative(name: str) -> str:
        value = getattr(args, name, None)
        if value is not None:
            return str(value).strip()
        return str(config.get(name, "")).strip()

    return Settings(
        repo=repo,
        base=base,
        branch=branch,
        title=title,
        issue=issue,
        reviewers=reviewers,
        labels=labels,
        create_pr=create_pr,
        dry_run=dry_run,
        timeout=timeout,
        pr_body_out=pr_body_out,
        json_out=json_out,
        docs_status=docs_status,
        compat_status=compat_status,
        check_cmd=check_cmd,
        quality_enabled=bool(quality_enabled),
        quality_dimension_cmds=quality_dimension_cmds,
        quality_not_applicable=quality_not_applicable,
        security_tools_enabled=bool(security_enabled),
        branch_protection_enabled=bool(branch_protection_enabled),
        branch_protection_require_pr_reviews=bool(branch_protection_require_pr_reviews),
        branch_protection_require_status_checks=bool(branch_protection_require_status_checks),
        branch_protection_required_checks=branch_protection_required_checks,
        update_existing_pr=bool(update_existing_pr),
        secret_scan_enabled=bool(secret_scan_enabled),
        secret_include_extensions=[x.lower() for x in secret_include],
        secret_exclude_regex=secret_exclude_regex,
        secret_allow_regex=secret_allow_regex,
        conflict_scan_enabled=bool(conflict_scan_enabled),
        conflict_include_extensions=[x.lower() for x in conflict_include],
        conflict_exclude_regex=conflict_exclude_regex,
        conflict_scan_changed_files_only=bool(conflict_scan_changed_files_only),
        config_source=source,
        problem=narrative("problem"),
        approach=narrative("approach"),
        risk=narrative("risk"),
        rollback=narrative("rollback"),
        monitoring=narrative("monitoring"),
        migration_notes=narrative("migration_notes"),
        confirm_self_review=bool(getattr(args, "confirm_self_review", False)),
        secret_policy_note=secret_policy_note,
    )


def filter_files(
    files: Sequence[Path],
    include_extensions: Sequence[str],
    exclude_regex: Sequence[re.Pattern[str]],
) -> List[Path]:
    include_set = {x.lower() for x in include_extensions}
    results: List[Path] = []
    for path in files:
        s = str(path).replace("\\", "/")
        if match_any(exclude_regex, s):
            continue
        name = path.name.lower()
        suffix = path.suffix.lower()
        matches_dotfile_family = any(
            ext.startswith(".") and (name == ext or name.startswith(ext + "."))
            for ext in include_set
        )
        if include_set and suffix not in include_set and not matches_dotfile_family:
            continue
        results.append(path)
    return results


def scan_sensitive_filenames(
    files: Sequence[Path],
    exclude_regex: Sequence[re.Pattern[str]],
) -> List[str]:
    """Flag key/credential filenames; only ``secret_scan.exclude_paths`` exempts a path.

    Allow patterns describe credential *values*. Matched against a path they exempted
    whole directories: the default ``example|sample|dummy`` let ``examples/client.p12``
    and ``resampled-data/.env.production`` through, and a binary keystore has no added
    line for the content scan to catch.
    """
    findings: List[str] = []
    for path in files:
        normalized = str(path).replace("\\", "/")
        if match_any(exclude_regex, normalized):
            continue
        if SENSITIVE_FILENAME_RE.search(normalized):
            findings.append(f"{normalized} [sensitive_filename]")
    return findings


def parse_github_slug(remote_url: str) -> str:
    value = remote_url.strip()
    patterns = (
        r"^git@github\.com:([^/]+/[^/]+?)(?:\.git)?$",
        r"^https?://github\.com/([^/]+/[^/]+?)(?:\.git)?/?$",
        r"^ssh://git@github\.com/([^/]+/[^/]+?)(?:\.git)?/?$",
    )
    for pattern in patterns:
        match = re.match(pattern, value, re.IGNORECASE)
        if match:
            return match.group(1).lower()
    return ""


def list_changed_files(repo: Path, base: str, timeout: int) -> Tuple[List[Path], CommandResult]:
    result = run_cmd(
        git_paths_cmd(
            "diff", "--name-only", "-z", "--diff-filter=ACMR", f"origin/{base}...HEAD"
        ),
        repo,
        timeout,
    )
    if result.rc != 0:
        return [], result
    return [Path(x) for x in split_nul(result.stdout)], result


def list_commit_paths(repo: Path, sha: str, timeout: int) -> Tuple[List[str], CommandResult]:
    """Paths that a single commit adds, copies, modifies, or renames into place.

    Read from git's own machine-readable name list rather than from the patch text:
    a binary patch ("Binary files ... differ"), an empty new file, and a pure rename
    all carry no ``+++`` header, so parsing the patch would silently skip them.
    """
    result = run_cmd(
        git_paths_cmd("show", "--name-only", "--format=", "-z", "--diff-filter=ACMR", sha),
        repo,
        timeout,
    )
    if result.rc != 0:
        return [], result
    return split_nul(result.stdout), result


def detect_high_risk_areas(paths: Sequence[Path]) -> List[str]:
    mapping = {
        "auth/authz": ["auth", "permission", "rbac", "acl"],
        "payments": ["payment", "billing", "invoice", "refund"],
        "migrations": ["migrate", "migration", ".sql"],
        "concurrency": ["mutex", "atomic", "goroutine", "channel", "race"],
        "public_api": ["api", "handler", "router", "openapi", "swagger"],
        "infra_config": ["docker", "k8s", "helm", "terraform", "workflow"],
        "secrets": ["secret", "credential", "token", "key"],
    }
    text_paths = [str(p).lower() for p in paths]
    hits = []
    for area, keys in mapping.items():
        if any(any(key in path for key in keys) for path in text_paths):
            hits.append(area)
    return hits


def scan_conflict_markers(repo: Path, timeout: int) -> Tuple[List[Tuple[str, int, str]], CommandResult]:
    """Every conflict-marker line in tracked files, as ``(path, line, text)``.

    The same ``git grep`` as the SKILL.md fallback, so both see the same files: every
    tracked file whatever its extension or size. git grep exits 1 when nothing matches;
    any other non-zero exit means the scan failed. Each option closes a measured hole:

    * ``--no-color``: under ``color.ui=always`` git wraps path and line number in
      escapes even into a pipe, nothing parses, and the scan used to report zero hits.
    * ``-a``: ``-I`` skips files marked ``-diff`` in .gitattributes (lockfiles), which
      git treats as binary although merges write markers into them.
    * Bytes, not text: a non-UTF-8 byte in any tracked file crashed the decode, and text
      decoding also turns a lone CR into a line break and loses a leading space.
    """
    cmd = git_paths_cmd("grep", "--no-color", "-z", "-n", "-a", "-E", CONFLICT_MARKER_ERE)
    display = " ".join(shlex.quote(x) for x in cmd)
    try:
        proc = subprocess.run(cmd, cwd=str(repo), capture_output=True, timeout=timeout, check=False)
    except FileNotFoundError as exc:
        return [], CommandResult(display, 127, "", str(exc))
    except subprocess.TimeoutExpired:
        return [], CommandResult(display, 124, "", f"timeout after {timeout}s")
    result = CommandResult(display, proc.returncode, "", proc.stderr.decode("utf-8", "replace").strip())
    if proc.returncode not in (0, 1):
        return [], result
    hits = [
        (m.group(1).decode("utf-8", "replace"), int(m.group(2)), m.group(3).decode("utf-8", "replace"))
        for m in GIT_GREP_Z_LINE_RE.finditer(proc.stdout)
    ]
    if proc.returncode == 0 and not hits:
        # git reported a match this parser could not read: never a clean pass.
        return [], CommandResult(display, 2, "", "git grep output could not be parsed")
    return hits, result


def classify_repo_slug(repo_meta: Dict[str, Any]) -> Tuple[str, str]:
    slug = str(repo_meta.get("nameWithOwner", ""))
    if "/" not in slug:
        return "", ""
    owner, name = slug.split("/", 1)
    return owner, name


def parse_required_status_checks(payload: Dict[str, Any]) -> List[str]:
    section = payload.get("required_status_checks")
    if not isinstance(section, dict):
        return []
    contexts = [str(x) for x in section.get("contexts", []) if str(x).strip()]
    checks = []
    for item in section.get("checks", []):
        if isinstance(item, dict):
            name = str(item.get("context", "")).strip()
            if name:
                checks.append(name)
    return sorted({*contexts, *checks})


def parse_diff_added_lines(diff_text: str) -> List[AddedLine]:
    """Added lines of a patch that was produced with ``--dst-prefix=b/``.

    Without that option ``diff.noprefix`` or ``diff.dstPrefix`` in the user's git config
    changes the ``+++`` path, which then matches no listed file and leaves the secret scan.
    """
    entries: List[AddedLine] = []
    current_file: Optional[str] = None
    current_line: int = 0
    added_left: int = 0  # added lines of the current hunk that are still to come

    # Not splitlines(): it also cuts at a form feed or a lone CR inside a line, and the
    # second part, which has no `+`, left the secret scan.
    for line in diff_text.split("\n"):
        # Before the header check: an added line `++ x` reads `+++ x` in the patch.
        if current_file is not None and line.startswith("+") and (added_left > 0 or not line.startswith("+++")):
            entries.append(AddedLine(path=current_file, line_no=current_line, text=line[1:].rstrip("\r")))
            current_line += 1
            added_left -= 1
            continue

        if line.startswith("diff --git "):
            current_file = None
            current_line = 0
            continue

        if line.startswith("+++ "):
            # git appends a tab when the path contains a space; the path may end in one.
            path_part = line[4:].rstrip("\t")
            if path_part == "/dev/null":
                current_file = None
            else:
                path_part = unquote_git_path(path_part)
                if path_part.startswith("b/"):
                    path_part = path_part[2:]
                current_file = path_part
            continue

        if line.startswith("@@ "):
            m = re.search(r"\+(\d+)(?:,(\d+))?", line)
            if m:
                current_line = int(m.group(1))
                added_left = int(m.group(2) or 1)
            continue

        if current_file is None:
            continue

        if line.startswith("-") and not line.startswith("---"):
            continue

        if line.startswith("\\"):
            continue

        current_line += 1

    return entries


def normalize_path(value: str) -> str:
    return value.replace("\\", "/")


GIT_QUOTE_ESCAPES = {
    "a": 0x07, "b": 0x08, "t": 0x09, "n": 0x0A,
    "v": 0x0B, "f": 0x0C, "r": 0x0D, '"': 0x22, "\\": 0x5C,
}


def unquote_git_path(value: str) -> str:
    """Decode git's C-style quoted path form.

    git quotes a path that contains a double quote, a backslash, or a control
    character — and, unless ``core.quotePath=false``, any non-ASCII byte. A patch
    header carries that quoted form, so leaving it encoded means the path never
    matches the same file read from git's name list, and the file drops out of the
    scan without a trace.
    """
    if len(value) < 2 or not (value.startswith('"') and value.endswith('"')):
        return value
    body = value[1:-1]
    out = bytearray()
    index = 0
    while index < len(body):
        char = body[index]
        if char != "\\":
            out.extend(char.encode("utf-8"))
            index += 1
            continue
        if index + 1 >= len(body):
            break
        escape = body[index + 1]
        if escape in GIT_QUOTE_ESCAPES:
            out.append(GIT_QUOTE_ESCAPES[escape])
            index += 2
            continue
        octal = body[index + 1 : index + 4]
        if len(octal) == 3 and all(c in "01234567" for c in octal):
            out.append(int(octal, 8))
            index += 4
            continue
        out.extend(escape.encode("utf-8"))
        index += 2
    return out.decode("utf-8", errors="replace")


def commits_to_push(repo: Path, base: str, timeout: int) -> Tuple[List[str], CommandResult]:
    """Commits that ``git push`` would transmit: reachable from HEAD, not from origin/base."""
    result = run_cmd(["git", "rev-list", "--reverse", f"origin/{base}..HEAD"], repo, timeout)
    if result.rc != 0:
        return [], result
    return [line.strip() for line in result.stdout.splitlines() if line.strip()], result


def collect_pushed_range_evidence(
    repo: Path,
    base: str,
    timeout: int,
) -> Tuple[List[AddedLine], List[str], List[str], List[str]]:
    """Added lines and content paths for every commit in the push range.

    Scanning only the net ``origin/base...HEAD`` diff is not sufficient: a commit
    that adds a credential and a later commit that deletes it cancel out in the net
    diff, yet ``git push`` still transmits the first commit and the credential
    becomes reachable in the remote repository's history.

    Returns ``(entries, paths, details, errors)``. A non-empty ``errors`` means the
    scan could not be proven complete and the caller must fail closed.
    """
    entries: List[AddedLine] = []
    paths: List[str] = []
    details: List[str] = []
    errors: List[str] = []

    commits, rev = commits_to_push(repo, base, timeout)
    details.append(f"{rev.cmd}: rc={rev.rc} ({short_output(rev, limit=200)})")
    if rev.rc != 0:
        errors.append("unable to enumerate commits in the push range for secret scan")
        return entries, paths, details, errors
    if len(commits) > SECRET_SCAN_COMMIT_LIMIT:
        errors.append(
            f"push range has {len(commits)} commits (limit {SECRET_SCAN_COMMIT_LIMIT}); "
            "cannot prove the pushed history is secret-free"
        )
        return entries, paths, details, errors

    for sha in commits:
        named, name_cmd = list_commit_paths(repo, sha, timeout)
        if name_cmd.rc != 0:
            errors.append(f"unable to list paths for pushed commit {sha[:12]}")
            continue
        for path in named:
            normalized = normalize_path(path)
            if normalized not in paths:
                paths.append(normalized)

        show = run_cmd(
            git_paths_cmd("show", "--format=", "--unified=0", "--no-color", "--dst-prefix=b/", sha),
            repo,
            timeout,
        )
        if show.rc != 0:
            errors.append(f"unable to read patch for pushed commit {sha[:12]}")
            continue
        for item in parse_diff_added_lines(show.stdout):
            entries.append(
                AddedLine(path=item.path, line_no=item.line_no, text=item.text, commit=sha[:12])
            )

    details.append(
        f"push range scan: {len(commits)} commit(s), "
        f"{len(entries)} added line(s), {len(paths)} content path(s)"
    )
    return entries, paths, details, errors


def collect_commit_message_entries(
    repo: Path,
    base: str,
    timeout: int,
) -> Tuple[List[AddedLine], List[str], List[str]]:
    """Every line of every commit message in the push range, as scannable entries.

    ``git push`` transmits commit messages along with the patches, and a token pasted into a
    message ("debug: token=...") is as public as one in a file. Returns
    ``(entries, details, errors)``; a non-empty ``errors`` means the caller must fail closed.
    """
    result = run_cmd(
        ["git", "log", "--format=%H%x1f%B%x1e", f"origin/{base}..HEAD"], repo, timeout
    )
    details = [f"{result.cmd}: rc={result.rc} ({short_output(result, limit=200)})"]
    if result.rc != 0:
        return [], details, ["unable to read commit messages in the push range for secret scan"]
    entries: List[AddedLine] = []
    for sha, body in parse_commit_messages(result.stdout):
        for line_no, text in enumerate(body.splitlines(), start=1):
            entries.append(
                AddedLine(path="commit message", line_no=line_no, text=text, commit=sha[:12])
            )
    return entries, details, []


def dedupe_added_lines(entries: Sequence[AddedLine]) -> List[AddedLine]:
    """Collapse the same added text in the same file; earlier entries win.

    Callers pass net-diff entries first so a secret still present at HEAD is
    reported at its current line number, while one that only ever existed inside
    the pushed history keeps its commit attribution.
    """
    seen: Dict[Tuple[str, str], AddedLine] = {}
    for entry in entries:
        key = (entry.path, entry.text.strip())
        if key not in seen:
            seen[key] = entry
    return list(seen.values())


def scan_secrets_in_added_lines(
    entries: Sequence[AddedLine],
    allow_regex: Sequence[re.Pattern[str]],
    structural_only: bool = False,
) -> List[str]:
    """Findings for added lines. ``structural_only`` skips the generic ``key = value`` rule,
    for prose such as commit messages where "password: reset flow" is a description."""
    def likely_real_secret_value(raw: str) -> bool:
        value = raw.strip().strip("'\"").strip()
        if len(value) < 12:
            return False
        if SECRET_PLACEHOLDER_RE.search(value):
            return False
        if SECRET_REFERENCE_RE.search(value):
            return False
        if value.lower() in {"true", "false"}:
            return False
        if re.fullmatch(r"[0-9]+", value):
            return False
        has_alpha = any(ch.isalpha() for ch in value)
        return has_alpha

    findings: List[str] = []
    for entry in entries:
        line = entry.text.strip()
        if not line:
            continue

        matched = None
        matched_text = ""
        for name, pattern in SECRET_PATTERNS.items():
            if structural_only and name == "generic_secret":
                continue
            hit = pattern.search(line)
            if not hit:
                continue
            if name == "generic_secret":
                m = SECRET_ASSIGNMENT_RE.search(line)
                if not m:
                    continue
                value = m.group(2)
                if not likely_real_secret_value(value):
                    continue
                matched_text = value
            else:
                matched_text = hit.group(0)
            matched = name
            break

        if not matched:
            continue

        # Allow patterns are evaluated against the matched credential itself, never
        # against the surrounding line: an unrelated "example"/"sample" word on the
        # same line must not suppress a real token sitting next to it.
        if match_any(allow_regex, matched_text):
            continue

        origin = f" (commit {entry.commit})" if entry.commit else ""
        findings.append(f"{entry.path}:{entry.line_no}{origin} [{matched}] {line[:180]}")
        if len(findings) >= 30:
            return findings

    return findings


def finding_locations(findings: Sequence[str]) -> List[str]:
    """``path:line [kind]`` of each secret finding, without the matched text.

    Evidence lines are printed and copied into the PR body, so the credential stays out.
    """
    return [finding.split("] ", 1)[0] + "]" for finding in findings]


def gate_a_preflight(ctx: Context, settings: Settings) -> GateResult:
    details: List[str] = []
    blockers: List[str] = []
    suppressed = False
    repo_meta: Dict[str, Any] = {}
    origin_slug = ""
    push_slugs: Dict[str, str] = {}
    gh_slug = ""

    r = run_cmd(["git", "rev-parse", "--is-inside-work-tree"], ctx.repo, settings.timeout)
    details.append(f"{r.cmd}: rc={r.rc} ({short_output(r)})")
    if r.rc != 0 or r.stdout.strip() != "true":
        blockers.append("not a git repository")

    r = run_cmd(["git", "remote", "-v"], ctx.repo, settings.timeout)
    details.append(f"{r.cmd}: rc={r.rc} ({short_output(r)})")
    if r.rc != 0 or "origin" not in r.stdout:
        blockers.append("origin remote missing")

    r = run_cmd(["git", "remote", "get-url", "origin"], ctx.repo, settings.timeout)
    details.append(f"{r.cmd}: rc={r.rc} ({short_output(r)})")
    if r.rc != 0 or not r.stdout.strip():
        blockers.append("cannot read origin repository identity")
    else:
        origin_slug = parse_github_slug(r.stdout)
        if not origin_slug:
            blockers.append("cannot verify origin repository identity as github.com owner/repo")

    # `git push origin` writes to remote.origin.pushurl when set, which git keeps
    # independent of the fetch URL — and a remote may carry SEVERAL push URLs, in
    # which case one push writes to all of them. `--push --all` is the only form that
    # returns the complete write set (without --all git returns just the first URL).
    r = run_cmd(
        ["git", "remote", "get-url", "--push", "--all", "origin"], ctx.repo, settings.timeout
    )
    details.append(f"{r.cmd}: rc={r.rc} ({short_output(r)})")
    if r.rc != 0 or not r.stdout.strip():
        blockers.append("cannot read origin push targets")
    else:
        push_urls = [line.strip() for line in r.stdout.splitlines() if line.strip()]
        for index, url in enumerate(push_urls):
            slug = parse_github_slug(url)
            push_slugs[f"push[{index}]"] = slug
            if not slug:
                blockers.append(
                    f"cannot verify origin push target #{index} as github.com owner/repo: {url}"
                )

    r = run_cmd(["gh", "auth", "status", "-h", "github.com"], ctx.repo, settings.timeout)
    details.append(f"{r.cmd}: rc={r.rc} ({short_output(r)})")
    if r.rc != 0:
        blockers.append("gh auth not ready")

    r = run_cmd(
        ["gh", "repo", "view", "--json", "nameWithOwner,isPrivate,viewerPermission,defaultBranchRef"],
        ctx.repo,
        settings.timeout,
    )
    details.append(f"{r.cmd}: rc={r.rc} ({short_output(r)})")
    if r.rc != 0:
        blockers.append("cannot query repository permissions")
    elif r.stdout:
        try:
            repo_meta = json.loads(r.stdout)
            perm = str(repo_meta.get("viewerPermission", "")).upper()
            if perm in {"READ", "TRIAGE", ""}:
                blockers.append(f"insufficient permission for push/PR ({perm})")
            gh_slug = str(repo_meta.get("nameWithOwner", "")).lower()
        except json.JSONDecodeError:
            blockers.append("unable to parse repository metadata")

    # fetch URL, push URL, and gh must all name the same repository. One comparison
    # over the three keeps every source load-bearing: pairwise checks would mask each
    # other, so removing any single one would still look correct.
    identities = {"fetch": origin_slug, **push_slugs, "gh": gh_slug}
    known = {label: slug for label, slug in identities.items() if slug}
    if len(set(known.values())) > 1:
        blockers.append(
            "repository identity mismatch: "
            + ", ".join(f"{label}={slug}" for label, slug in sorted(known.items()))
        )
    compared = "repository identity: " + ", ".join(
        f"{label}={slug or '(unresolved)'}" for label, slug in identities.items()
    )
    details.append(compared)

    r = run_cmd(["git", "ls-remote", "--heads", "origin", ctx.base], ctx.repo, settings.timeout)
    details.append(f"{r.cmd}: rc={r.rc} ({short_output(r)})")
    if r.rc != 0 or not r.stdout:
        blockers.append(f"remote branch '{ctx.base}' not found")

    if not settings.branch_protection_enabled:
        suppressed = True
        details.append("branch protection check disabled by configuration or --no-branch-protection")
        add_uncovered(
            ctx,
            "branch protection",
            "disabled by configuration/flags",
            "required checks/reviews on base branch are not verified",
            "re-enable branch_protection, or verify the rules on GitHub before merging",
            "repo owner",
        )
    elif not blockers:
        owner, repo_name = classify_repo_slug(repo_meta)
        if not owner or not repo_name:
            suppressed = True
            add_uncovered(
                ctx,
                "branch protection",
                "cannot resolve repository owner/name from gh metadata",
                "required checks/reviews on base branch are not verified",
                "verify branch protection on GitHub before marking ready",
                "repo owner",
            )
        else:
            protection = run_cmd(
                ["gh", "api", f"repos/{owner}/{repo_name}/branches/{ctx.base}/protection"],
                ctx.repo,
                settings.timeout,
            )
            details.append(f"{protection.cmd}: rc={protection.rc} ({short_output(protection, limit=300)})")
            if protection.rc != 0:
                suppressed = True
                why = "base branch is not protected (404)" if "404" in protection.stderr else "cannot read branch protection rules"
                add_uncovered(
                    ctx,
                    "branch protection",
                    why,
                    "PR could merge without required reviews/checks",
                    "configure and enforce GitHub branch protection for base branch",
                    "repo owner",
                )
            else:
                try:
                    payload = json.loads(protection.stdout) if protection.stdout else {}
                except json.JSONDecodeError:
                    payload = {}

                if not isinstance(payload, dict) or not payload:
                    suppressed = True
                    add_uncovered(
                        ctx,
                        "branch protection",
                        "invalid branch protection API response",
                        "cannot verify required reviews/status checks",
                        "inspect branch protection configuration manually",
                        "repo owner",
                    )
                else:
                    required_reviews = isinstance(payload.get("required_pull_request_reviews"), dict)
                    required_checks = parse_required_status_checks(payload)
                    if settings.branch_protection_require_pr_reviews and not required_reviews:
                        suppressed = True
                        add_uncovered(
                            ctx,
                            "branch protection: PR reviews",
                            "required PR reviews not enforced on base branch",
                            "changes may merge without peer review",
                            "enable required pull request reviews in branch protection",
                            "repo owner",
                        )

                    if settings.branch_protection_require_status_checks:
                        if not required_checks:
                            suppressed = True
                            add_uncovered(
                                ctx,
                                "branch protection: status checks",
                                "required status checks are empty/disabled on base branch",
                                "PR may merge without CI gate",
                                "configure required status checks in branch protection",
                                "repo owner",
                            )
                        elif settings.branch_protection_required_checks:
                            missing = sorted(
                                set(settings.branch_protection_required_checks) - set(required_checks)
                            )
                            if missing:
                                suppressed = True
                                add_uncovered(
                                    ctx,
                                    "branch protection: status checks policy",
                                    "repository is missing required checks from create-pr policy",
                                    f"expected checks may be bypassed: {', '.join(missing)}",
                                    "align branch protection required checks with repo policy",
                                    "repo owner",
                                )
                    details.append(
                        "branch protection summary: "
                        + f"reviews_required={required_reviews}, checks={','.join(required_checks) if required_checks else '(none)'}"
                    )

    if blockers:
        return GateResult(
            "Gate A",
            FAIL,
            "; ".join(blockers),
            details,
            blocks_ready=True,
            blocks_publish=True,
        )
    if suppressed:
        evidence = f"preflight passed with uncovered branch protection risks; {compared}"
        return GateResult("Gate A", SUPPRESSED, evidence, details)
    return GateResult("Gate A", PASS, f"repo/auth/base preflight passed; {compared}", details)


def gate_b_branch_sync(ctx: Context, settings: Settings) -> GateResult:
    details: List[str] = []
    blockers: List[str] = []
    notes: List[str] = []  # shown in the evidence line whatever the verdict

    actual_branch = run_cmd(["git", "rev-parse", "--abbrev-ref", "HEAD"], ctx.repo, settings.timeout)
    details.append(f"{actual_branch.cmd}: rc={actual_branch.rc} ({short_output(actual_branch)})")
    if actual_branch.rc != 0:
        blockers.append("cannot resolve current branch")
    elif actual_branch.stdout.strip() != ctx.branch:
        blockers.append(
            f"requested head {ctx.branch!r} does not match checked-out branch {actual_branch.stdout.strip()!r}"
        )

    # "main" is checked by name as well: with --base develop, comparing against the base
    # alone let a run on main reach `git push -u origin HEAD`, a direct push to main.
    if ctx.branch in {ctx.base, "main"}:
        blockers.append(f"head branch is {ctx.branch}")
    elif not BRANCH_NAME_RE.fullmatch(ctx.branch):
        notes.append(
            "warning: branch name does not match <type>/<short-description>, "
            "consider git branch -m <new-name>"
        )

    r = run_cmd(["git", "status", "--porcelain"], ctx.repo, settings.timeout)
    details.append(f"{r.cmd}: rc={r.rc} ({short_output(r)})")
    if r.rc != 0:
        blockers.append("cannot read git status")
    elif r.stdout.strip():
        blockers.append("working tree is not clean")

    r = run_cmd(["git", "fetch", "origin", ctx.base], ctx.repo, settings.timeout)
    details.append(f"{r.cmd}: rc={r.rc} ({short_output(r)})")
    if r.rc != 0:
        blockers.append(f"fetch origin/{ctx.base} failed")

    # Behind the base is a readiness problem, not a publication one: the three-dot diff
    # and the pushed range origin/<base>..HEAD stay exact, and GitHub compares against
    # the merge base. A draft is safe; ready waits for the rebase or merge.
    ready_blockers: List[str] = []
    r = run_cmd(["git", "merge-base", "--is-ancestor", f"origin/{ctx.base}", "HEAD"], ctx.repo, settings.timeout)
    details.append(f"{r.cmd}: rc={r.rc} ({short_output(r)})")
    if r.rc == 1:
        ready_blockers.append(f"branch is behind origin/{ctx.base}; rebase or merge before ready")
    elif r.rc != 0:
        blockers.append(f"cannot compare HEAD with origin/{ctx.base}")

    unmerged = run_cmd(["git", "ls-files", "-u"], ctx.repo, settings.timeout)
    details.append(f"{unmerged.cmd}: rc={unmerged.rc} ({short_output(unmerged)})")
    if unmerged.rc == 0 and unmerged.stdout.strip():
        blockers.append("unresolved merge entries detected")

    if settings.conflict_scan_enabled:
        blockers.extend(scan_branch_conflict_markers(ctx, settings, details))
    else:
        details.append("conflict-marker scan disabled by configuration or --no-conflict-scan")
        add_uncovered(
            ctx,
            "conflict markers",
            "conflict_scan is disabled",
            "leftover merge markers can reach the PR unreported",
            "re-enable conflict_scan, or run the Gate B git grep by hand",
            "change author",
        )

    if blockers or ready_blockers:
        return GateResult(
            "Gate B",
            FAIL,
            "; ".join(blockers + ready_blockers + notes),
            details,
            blocks_ready=True,
            blocks_publish=bool(blockers),
        )
    if not settings.conflict_scan_enabled:
        evidence = "; ".join(["conflict-marker scan disabled", *notes])
        return GateResult("Gate B", SUPPRESSED, evidence, details, blocks_ready=True)
    return GateResult("Gate B", PASS, "; ".join(["branch hygiene and sync passed", *notes]), details)


def scan_branch_conflict_markers(ctx: Context, settings: Settings, details: List[str]) -> List[str]:
    """Gate B's conflict-marker check; returns publication blockers."""
    hits, grep = scan_conflict_markers(ctx.repo, settings.timeout)
    details.append(f"{grep.cmd}: rc={grep.rc} ({len(hits)} marker line(s) in tracked files)")
    if grep.rc not in (0, 1):
        return [f"conflict-marker scan failed: {short_output(grep, limit=120)}"]

    if settings.conflict_scan_changed_files_only:
        if not ctx.changed_files:
            changed, changed_cmd = list_changed_files(ctx.repo, ctx.base, settings.timeout)
            details.append(f"{changed_cmd.cmd}: rc={changed_cmd.rc} ({short_output(changed_cmd)})")
            if changed_cmd.rc != 0:
                return ["unable to list changed files for the conflict-marker scan"]
            ctx.changed_files = changed
        changed_paths = {str(path) for path in ctx.changed_files}
        hits = [hit for hit in hits if hit[0] in changed_paths]

    kept = {
        str(path)
        for path in filter_files(
            [Path(hit[0]) for hit in hits],
            settings.conflict_include_extensions,
            settings.conflict_exclude_regex,
        )
    }
    hits = [hit for hit in hits if hit[0] in kept]
    if not hits:
        return []
    details.extend(f"{path}:{line}: {text}" for path, line, text in hits[:8])
    places = [f"{path}:{line}" for path, line, _ in hits]
    return [f"conflict markers detected in {len(hits)} line(s): {listed(places)}"]


def gate_c_change_risk(ctx: Context, settings: Settings) -> GateResult:
    details: List[str] = []

    r1 = run_cmd(
        git_paths_cmd("diff", "--name-status", "-z", f"origin/{ctx.base}...HEAD"), ctx.repo, settings.timeout
    )
    details.append(f"{r1.cmd}: rc={r1.rc} ({short_output(r1, limit=280)})")
    if r1.rc != 0:
        return GateResult(
            "Gate C",
            FAIL,
            f"cannot compute diff against origin/{ctx.base}",
            details,
            blocks_ready=True,
            blocks_publish=True,
        )

    r2 = run_cmd(["git", "diff", "--stat", f"origin/{ctx.base}...HEAD"], ctx.repo, settings.timeout)
    details.append(f"{r2.cmd}: rc={r2.rc} ({short_output(r2, limit=280)})")

    # -z prints `status, path`, or `status, old path, new path` for a rename or a copy. A
    # rename changes both places, which may belong to different Go modules; a copy does not.
    changed = []
    fields = iter(split_nul(r1.stdout))
    for status in fields:
        if status[0] in "RC":
            old_path = next(fields)
            if status[0] == "R":
                changed.append(Path(old_path))
        changed.append(Path(next(fields)))
    ctx.changed_files = changed
    ctx.high_risk_areas = detect_high_risk_areas(changed)

    # Parse total changed lines from git diff --stat summary line
    # e.g. "3 files changed, 120 insertions(+), 45 deletions(-)"
    size_warning: Optional[str] = None
    if r2.rc == 0:
        for line in r2.stdout.splitlines():
            if "file" in line and "changed" in line:
                total = sum(int(x) for x in re.findall(r"(\d+) (?:insertion|deletion)", line))
                if total > SIZE_THRESHOLD_STRONG:
                    size_warning = (
                        f"PR is very large ({total} lines changed, >{SIZE_THRESHOLD_STRONG}). "
                        "Strongly recommend splitting unless change is inherently atomic."
                    )
                elif total > SIZE_THRESHOLD_WARN:
                    size_warning = (
                        f"PR is large ({total} lines changed, >{SIZE_THRESHOLD_WARN}). "
                        "Review quality may suffer; consider splitting."
                    )
                break
    if ctx.high_risk_areas:
        evidence = "high-risk areas touched: " + ", ".join(ctx.high_risk_areas)
    else:
        evidence = "no high-risk path heuristics triggered"
    # The evidence line is what the report and the PR body print; details are not shown.
    if size_warning:
        details.append(f"size: {size_warning}")
        evidence += f"; {size_warning}"
    return GateResult("Gate C", PASS, evidence, details)


def detect_affected_go_modules(repo: Path, changed_files: Sequence[Path]) -> List[Path]:
    """Find distinct Go module directories that contain changed files.

    Returns a list of directory paths (relative to *repo*) where each path
    contains a ``go.mod``.  For a single-module repo this returns ``[Path(".")]``.
    For a monorepo it returns only the modules that were actually touched.

    Gates D and E rely on this alone to decide whether Go checks apply. Asking for a
    ``go.mod`` at the repository root instead let a repository whose modules all live in
    subdirectories pass Gate E without gosec or govulncheck. With no changed file, the
    root module stands in when there is one.

    A module that holds no Go file, for example after its last one moved away, is left
    out: nothing is there to check, and gosec, ``go test`` and golangci-lint all fail on it.
    A ``go.mod`` below ``testdata`` belongs to a fixture; the go tool ignores that directory.
    """
    module_dirs: set[Path] = set()
    if not changed_files and (repo / "go.mod").exists():
        module_dirs.add(Path("."))
    for cf in changed_files:
        candidate = repo / cf
        # Walk up from the changed file's parent until we find go.mod or reach repo root.
        current = candidate.parent if candidate.is_file() or not candidate.exists() else candidate
        while True:
            if (current / "go.mod").exists() and "testdata" not in current.relative_to(repo).parts:
                module_dirs.add(current.relative_to(repo))
                break
            if current == repo:
                break
            current = current.parent
    return sorted(module for module in module_dirs if any((repo / module).rglob("*.go")))


# Automatic classification is deliberately narrow. It reads the command's argv, not
# its text: a regex search over the whole string credits
# `printf '%s' 'go test ./...; golangci-lint run'` — a command that runs nothing — with
# every dimension. Anything not matched here stays unclassified and must be declared.
# Shell operators that could chain a second, unclassified command. Detected as
# lexer tokens rather than by substring search, so a quoted argument such as
# `-run 'TestBuild;lint'` does not disqualify an otherwise simple command.
QUALITY_SHELL_OPERATORS = {";", "&", "&&", "|", "||", "<", ">", ">>", "(", ")", ";;", "|&"}

# The one compound shape that is recognised, because monorepo discovery emits it.
QUALITY_CD_PREFIX_RE = re.compile(r"^cd\s+(?P<dir>[A-Za-z0-9._/+-]+)\s+&&\s+(?P<rest>.+)$")

# tool -> subcommand -> dimension
QUALITY_SUBCOMMAND_TOOLS: Dict[str, Dict[str, str]] = {
    "go": {"test": "test", "build": "build", "vet": "lint", "fmt": "lint"},
    "cargo": {"test": "test", "build": "build", "clippy": "lint", "fmt": "lint"},
    "mvn": {"test": "test", "package": "build", "compile": "build"},
    "gradle": {"test": "test", "build": "build", "assemble": "build"},
    "dotnet": {"test": "test", "build": "build"},
    # These print help when invoked bare, so the subcommand is what runs the check.
    "golangci-lint": {"run": "lint"},
    "ruff": {"check": "lint", "format": "lint"},
}

# tool -> dimension, regardless of arguments
QUALITY_BARE_TOOLS: Dict[str, str] = {
    "staticcheck": "lint",
    "revive": "lint",
    "gofmt": "lint",
    "goimports": "lint",
    "eslint": "lint",
    "flake8": "lint",
    "pylint": "lint",
    "shellcheck": "lint",
    "mypy": "lint",
    "pytest": "test",
    "ctest": "test",
    "tsc": "build",
}

# A correctly named command still runs nothing in a dry-run, help, version, or
# list-only mode: `make -n test lint build` prints the recipes and executes none of
# them. These sets are deliberately PER TOOL because the same spelling flips meaning:
# `make -n` is dry-run but `pytest -n 4` runs tests in parallel; `make -q` asks a
# question but `mvn -q` is merely quiet; `cargo -V` prints a version but `ctest -V`
# is verbose. A match here makes the command unclassified, never credited.
QUALITY_UNIVERSAL_NON_EXECUTING = frozenset({"--help", "-h", "--version", "--usage"})

QUALITY_NON_EXECUTING_ARGS: Dict[str, frozenset] = {
    "make": frozenset({"-n", "--dry-run", "--just-print", "--recon", "-q", "--question",
                       "-t", "--touch", "-v", "--print-data-base"}),
    "go": frozenset({"-n", "-list", "-c", "-i"}),
    "golangci-lint": frozenset(),
    "staticcheck": frozenset({"-explain", "-list-checks", "-debug.version"}),
    "revive": frozenset({"-version"}),
    "pytest": frozenset({"--collect-only", "--co", "--fixtures", "--markers",
                         "--setup-only", "--setup-plan"}),
    "ruff": frozenset({"--show-settings", "--show-files"}),
    "eslint": frozenset({"--print-config", "--env-info", "-v"}),
    "mypy": frozenset({"-V"}),
    "tsc": frozenset({"--showConfig", "--init", "--listFilesOnly", "-v"}),
    "ctest": frozenset({"-N", "--show-only"}),
    "cargo": frozenset({"--no-run", "--dry-run", "--list", "-V"}),
    "mvn": frozenset({"-v"}),
    "gradle": frozenset({"-m", "--dry-run", "-x", "-v"}),
    "dotnet": frozenset({"--info", "--list-sdks", "--list-runtimes"}),
    "npm": frozenset({"--dry-run", "--if-present", "-v"}),
    "pnpm": frozenset({"--dry-run", "--if-present", "-v"}),
    "yarn": frozenset({"--dry-run", "-v"}),
    "just": frozenset({"-n", "--dry-run", "--list", "-l", "--summary"}),
    "task": frozenset({"--dry", "--list", "-l", "--summary"}),
}

# Prefix forms whose value cannot be split off a fixed flag name.
QUALITY_NON_EXECUTING_PREFIXES: Dict[str, Tuple[str, ...]] = {
    "mvn": ("-DskipTests", "-Dmaven.test.skip", "-Dtest=none"),
}

# Short options bundle: `make -sn test` is `-s -n`, a silent DRY RUN, so matching whole
# tokens misses it. The bundle is parsed left to right and the scan stops at the first
# letter that consumes the remainder of the token as its value — that stop rule is what
# keeps `make -fMakefile.test` from "containing -t" and `mvn -Pdev` from "containing -v".
# The scan must NOT require the token to be all letters: `make -snj2` and
# `make -nf./Makefile` carry a value after the bundled flags and still execute nothing.
# `go` is absent on purpose — Go's flag package has no bundling at all, so `-run` is
# one flag and must never be read as `-r -u -n`.
QUALITY_NON_EXECUTING_SHORTS: Dict[str, frozenset] = {
    "make": frozenset("nqtv"),
    "gradle": frozenset("mvx"),
    "mvn": frozenset("v"),
    "cargo": frozenset("V"),
    "ctest": frozenset("N"),
    "just": frozenset("nl"),
    "task": frozenset("l"),
    "npm": frozenset("v"),
    "pnpm": frozenset("v"),
    "yarn": frozenset("v"),
}
QUALITY_UNIVERSAL_NON_EXECUTING_SHORTS = frozenset("h")

# Short options that take the remainder of the token as their value.
# Only genuinely value-taking letters belong here: listing one that takes no value
# would end the scan early and hide a later dry-run letter. (`mvn -o` is offline and
# takes nothing, so it is absent; `mvn -T` takes a thread count, so it is present.)
QUALITY_VALUE_SHORTS: Dict[str, frozenset] = {
    "make": frozenset("CfIjloWO"),
    "gradle": frozenset("DPIbcgp"),
    "mvn": frozenset("DPfsltbT"),
    "cargo": frozenset("jpFZC"),
    "ctest": frozenset("RELjISCDMTO"),
    "just": frozenset("fdsc"),
    "task": frozenset("dot"),
    "npm": frozenset("wC"),
    "pnpm": frozenset("wC"),
    "yarn": frozenset("wC"),
}

# Task runners whose target/script names carry the meaning.
QUALITY_SCRIPT_RUNNERS = {"make", "npm", "pnpm", "yarn", "just", "task"}

# A run mode can also arrive through the environment instead of the argument list:
# `MAKEFLAGS=n` is exactly `make -n`, whether it is exported in the shell or assigned on
# the command line (`make MAKEFLAGS=n test`). These variables are therefore parsed as
# flag lists and fed through the same argument check.
QUALITY_FLAG_ENV_VARS: Dict[str, Tuple[str, ...]] = {
    "make": ("MAKEFLAGS", "GNUMAKEFLAGS"),
    "go": ("GOFLAGS",),
    "pytest": ("PYTEST_ADDOPTS",),
    "mvn": ("MAVEN_ARGS",),
}
ALL_QUALITY_FLAG_ENV_VARS = tuple(
    sorted({var for group in QUALITY_FLAG_ENV_VARS.values() for var in group})
)
# make treats a leading word without a dash as a bundle of single-letter switches, so
# `MAKEFLAGS=n` means `-n` and `MAKEFLAGS=sn` means `-s -n`.
QUALITY_BARE_LETTER_ENV_VARS = frozenset({"MAKEFLAGS", "GNUMAKEFLAGS"})
# Variables the tool also reads from its own env file when the environment leaves them
# empty: go's `go env -w GOFLAGS=...` file.
ENV_FILE_FALLBACK_VARS = frozenset({"GOFLAGS"})

SHELL_ASSIGNMENT_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", re.DOTALL)

# Tools that accept `VAR=value` as an argument. For anything else such a token is a
# plain operand (a path, a package pattern), not an assignment.
QUALITY_ARG_ASSIGNMENT_TOOLS = frozenset({"make", "just", "task"})

# Tools whose run mode this script can judge at all.
QUALITY_KNOWN_TOOLS = (
    set(QUALITY_SUBCOMMAND_TOOLS)
    | set(QUALITY_BARE_TOOLS)
    | QUALITY_SCRIPT_RUNNERS
    | {"python", "python3"}
)

QUALITY_NAME_HINTS = (
    ("test", ("test", "spec")),
    ("lint", ("lint", "vet", "fmt", "format", "check-style")),
    ("build", ("build", "compile", "package")),
)


def dimensions_from_target_name(name: str) -> List[str]:
    """Dimensions implied by a make target / npm script name."""
    lowered = name.lower()
    return [dim for dim, needles in QUALITY_NAME_HINTS if any(n in lowered for n in needles)]


def non_executing_argument(tool: str, args: Sequence[str]) -> str:
    """The first argument that puts *tool* into a mode executing no check, else "".

    A command naming the right target is not evidence the target ran.
    """
    blocked = QUALITY_UNIVERSAL_NON_EXECUTING | QUALITY_NON_EXECUTING_ARGS.get(tool, frozenset())
    prefixes = QUALITY_NON_EXECUTING_PREFIXES.get(tool, ())
    shorts = QUALITY_NON_EXECUTING_SHORTS.get(tool, frozenset())
    if shorts:
        shorts = shorts | QUALITY_UNIVERSAL_NON_EXECUTING_SHORTS
    value_shorts = QUALITY_VALUE_SHORTS.get(tool, frozenset())

    for arg in args:
        if not arg.startswith("-"):
            continue
        name = arg.split("=", 1)[0]
        if name in blocked:
            return arg
        if prefixes and arg.startswith(prefixes):
            return arg
        if shorts:
            # Parse the bundle left to right over the RAW token: requiring all letters
            # would skip `-snj2` and `-nf./Makefile`, whose `-n` still suppresses
            # execution. The first value-taking letter ends the bundle, and so does any
            # non-letter, because from there on the token is an option's value — that
            # one rule also keeps long options out (`--no-print-directory` stops at its
            # second dash), so no separate shape precondition is needed.
            for letter in arg[1:]:
                if letter in shorts:
                    return arg
                if letter in value_shorts:
                    break
                if not letter.isalpha():
                    break
    return ""


def runs_the_check(tool: str, args: Sequence[str]) -> bool:
    return not non_executing_argument(tool, args)


def env_flag_arguments(var: str, value: str) -> List[str]:
    """Flag tokens a flag-carrying variable contributes to the command line."""
    args: List[str] = []
    for index, word in enumerate(value.split()):
        if word.startswith("-"):
            args.append(word)
        elif index == 0 and var in QUALITY_BARE_LETTER_ENV_VARS:
            args.append("-" + word)
    return args


def flag_variable_sources(
    var: str,
    prefix_assignments: Dict[str, str],
    arg_assignments: Dict[str, str],
    env: Optional[Dict[str, str]],
) -> List[Tuple[str, str]]:
    """Every value of *var* that reaches the tool, with where it came from.

    Two independent layers, measured against GNU make rather than assumed:

    * The **process environment** — the inherited value, *replaced* by a shell-prefix
      assignment (`MAKEFLAGS=s make …` with `MAKEFLAGS=n` exported runs the targets;
      `MAKEFLAGS=` clears it). Among duplicate prefixes the last one wins.
    * A **command-line variable assignment** (`make MAKEFLAGS=n test`) — for switch
      variables these switches are **cumulative** with the first layer, not an override:
      `MAKEFLAGS=n make MAKEFLAGS=s test` and `MAKEFLAGS=s make MAKEFLAGS=n test` both
      execute nothing, because whichever layer carries `n` applies it. Among duplicate
      arguments the last one wins.

    So both layers are returned and the caller must refuse if *either* blocks.

    One exception to "a prefix replaces": go falls back to its env file when GOFLAGS is
    empty, so `GOFLAGS= go build` keeps a `go env -w GOFLAGS=-n` setting (measured, go
    1.26.1). An empty GOFLAGS prefix therefore leaves the inherited value in force.
    """
    sources: List[Tuple[str, str]] = []
    clears_env_file_value = bool(prefix_assignments.get(var)) or var not in ENV_FILE_FALLBACK_VARS
    if var in prefix_assignments and clears_env_file_value:
        sources.append(("in the command", prefix_assignments[var]))
    elif env and var in env:
        sources.append(("inherited", env[var]))
    if var in arg_assignments:
        sources.append(("in the command", arg_assignments[var]))
    return sources


def inherited_flag_environment(
    variables: Sequence[str] = ALL_QUALITY_FLAG_ENV_VARS,
) -> Dict[str, str]:
    """Values of the flag-carrying variables the check commands will inherit.

    The commands run under :data:`CHECK_SHELL`, which reads no startup file, so this
    process's environment is what they see — except GOFLAGS, which go also reads from
    its env file: `go env -w GOFLAGS=-n` makes `go build ./...` print its commands, build
    nothing, and exit 0. When go is installed, `go env GOFLAGS` gives the value go will
    use. It runs from the filesystem root, outside any module, so no go.mod can make it
    switch toolchains; if it fails, the environment value stands.
    """
    values: Dict[str, str] = {}
    for var in variables:
        value = os.environ.get(var, "").strip()
        if var == "GOFLAGS" and shutil.which("go"):
            reported = run_cmd(["go", "env", "GOFLAGS"], Path("/"), 30)
            if reported.rc == 0:
                value = reported.stdout.strip()
        if value:
            values[var] = value
    return values


def shell_segments(cmd: str) -> List[List[str]]:
    """Split a command line into argv segments at shell operators."""
    try:
        lexer = shlex.shlex(cmd, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError:
        return []
    segments: List[List[str]] = []
    current: List[str] = []
    for token in tokens:
        if token in QUALITY_SHELL_OPERATORS:
            if current:
                segments.append(current)
                current = []
            continue
        current.append(token)
    if current:
        segments.append(current)
    return segments


def find_non_executing_segment(cmd: str, env: Optional[Dict[str, str]] = None) -> str:
    """Describe the first recognised tool invocation in *cmd* that executes no check.

    This is the **execution-mode** question, kept separate from the dimension question:
    declaring `quality.test_cmd` states what a command is *meant* to cover, which is
    never a substitute for the command actually running. Every source of commands —
    explicit per-dimension config, `check_cmd`, and repository discovery — goes through
    here, and a declared dry run is refused exactly like a classified one.

    Unknown commands (wrapper scripts, opaque runners) return "": the declaration
    stands, because there is nothing here to contradict it.
    """
    for argv in shell_segments(cmd):
        # A segment may start with shell-level assignments (`MAKEFLAGS=n make test`) and
        # may carry make-style assignments among its arguments (`make MAKEFLAGS=n test`).
        # Duplicates resolve the way the shell and make resolve them: the LAST one wins.
        prefix_assignments: Dict[str, str] = {}
        while argv:
            match = SHELL_ASSIGNMENT_RE.match(argv[0])
            if not match:
                break
            prefix_assignments[match.group(1)] = match.group(2)
            argv = argv[1:]
        if not argv:
            continue

        tool = PurePosixPath(argv[0]).name.lower()
        if tool not in QUALITY_KNOWN_TOOLS:
            continue
        args = list(argv[1:])
        arg_assignments: Dict[str, str] = {}
        if tool in QUALITY_ARG_ASSIGNMENT_TOOLS:
            for arg in args:
                match = SHELL_ASSIGNMENT_RE.match(arg)
                if match:
                    arg_assignments[match.group(1)] = match.group(2)

        operands = [
            arg for arg in args
            if not arg.startswith("-") and not SHELL_ASSIGNMENT_RE.match(arg)
        ]
        mode_tool = tool
        if tool in {"python", "python3"} and operands:
            mode_tool = operands[0].lower()

        blocker = non_executing_argument(mode_tool, args)
        if blocker:
            return f"`{mode_tool} {blocker}` executes no check"

        for var in QUALITY_FLAG_ENV_VARS.get(mode_tool, ()):
            for origin, value in flag_variable_sources(
                var, prefix_assignments, arg_assignments, env
            ):
                blocker = non_executing_argument(mode_tool, env_flag_arguments(var, value))
                if blocker:
                    return (
                        f"{origin} {var}={value} applies `{blocker}` to {mode_tool}, "
                        "which executes no check"
                    )
    return ""


def classify_quality_dimensions(cmd: str) -> List[str]:
    """Dimensions a command demonstrably exercises, judged from its argv.

    Returns ``[]`` — "cannot tell, declare it" — for every shape not explicitly
    supported: shell expressions, wrappers (``make ci``, ``./scripts/verify.sh``),
    anything whose keywords live in a quoted argument rather than in argv[0], and any
    recognised tool put into a non-executing mode (``make -n``, ``pytest --collect-only``,
    ``cargo test --no-run``, ``--help``, ``--version``).
    Under-crediting keeps the dimension uncovered, which is honest; over-crediting
    would report a check that never ran as executed.
    """
    text = cmd.strip()
    prefix = QUALITY_CD_PREFIX_RE.match(text)
    if prefix:
        text = prefix.group("rest").strip()
    if not text or "\n" in text or "\r" in text:
        return []
    try:
        lexer = shlex.shlex(text, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        argv = list(lexer)
    except ValueError:
        return []
    if not argv or any(token in QUALITY_SHELL_OPERATORS for token in argv):
        return []
    # An environment prefix (`CGO_ENABLED=0 go test ./...`, `MAKEFLAGS= make test`) is
    # not the command; the tool is the first token that is not an assignment.
    while argv and SHELL_ASSIGNMENT_RE.match(argv[0]):
        argv = argv[1:]
    if not argv:
        return []

    tool = PurePosixPath(argv[0]).name.lower()
    # `make TESTS=1 build` passes a variable, not a `test` target.
    operands = [
        arg for arg in argv[1:]
        if not arg.startswith("-") and not SHELL_ASSIGNMENT_RE.match(arg)
    ]

    # `python -m pytest` must be judged by pytest's run modes, not python's: otherwise
    # `python3 -m pytest --collect-only` collects nothing and still earns test coverage.
    mode_tool = tool
    if tool in {"python", "python3"} and operands:
        mode_tool = operands[0].lower()
    if not runs_the_check(mode_tool, argv[1:]):
        return []

    found: List[str] = []

    if tool in QUALITY_BARE_TOOLS:
        found.append(QUALITY_BARE_TOOLS[tool])
    elif tool in QUALITY_SUBCOMMAND_TOOLS:
        mapping = QUALITY_SUBCOMMAND_TOOLS[tool]
        if operands and operands[0] in mapping:
            found.append(mapping[operands[0]])
    elif tool in {"python", "python3"}:
        # only the `-m <module>` form is recognisable
        if operands and operands[0] in {"pytest", "unittest", "nose2"}:
            found.append("test")
        elif operands and operands[0] == "build":
            found.append("build")
    elif tool in QUALITY_SCRIPT_RUNNERS:
        targets = [x for x in operands if x != "run"] if tool != "make" else list(operands)
        for target in targets:
            found.extend(dimensions_from_target_name(target))

    return [dim for dim in QUALITY_DIMENSIONS if dim in found]


def makefile_targets(repo: Path) -> set:
    """Target names declared in the repository Makefile.

    Probing by text keeps discovery side-effect free; invoking ``make -n <target>``
    would run recursive make and ``$(shell ...)`` expansions. A Makefile that builds
    its targets dynamically simply falls through to the language defaults.
    """
    makefile = repo / "Makefile"
    if not makefile.exists():
        return set()
    try:
        text = makefile.read_text(errors="ignore")
    except OSError:
        return set()
    return {m.group(1) for m in re.finditer(r"(?m)^([A-Za-z0-9_.\-]+)\s*:(?!=)", text)}


def discover_quality_checks(repo: Path, changed_files: Optional[Sequence[Path]] = None) -> List[QualityCheck]:
    """Per-dimension quality commands discovered from the repository itself."""
    checks: List[QualityCheck] = []
    targets = makefile_targets(repo)
    for dimension in QUALITY_DIMENSIONS:
        if dimension in targets:
            checks.append(QualityCheck(f"make {dimension}", [dimension], "makefile"))
    covered = {d for check in checks for d in check.dimensions}

    for mod_dir in detect_affected_go_modules(repo, changed_files or []):
        prefix = f"cd {shlex.quote(str(mod_dir))} && " if str(mod_dir) != "." else ""
        if "test" not in covered:
            checks.append(QualityCheck(f"{prefix}go test ./...", ["test"], "language-default"))
        if "build" not in covered:
            checks.append(QualityCheck(f"{prefix}go build ./...", ["build"], "language-default"))
        if "lint" not in covered and shutil.which("golangci-lint"):
            checks.append(QualityCheck(f"{prefix}golangci-lint run", ["lint"], "language-default"))
    return merge_quality_checks(checks)


def merge_quality_checks(checks: Sequence[QualityCheck]) -> List[QualityCheck]:
    """One entry per distinct command, with the union of the dimensions it covers."""
    merged: Dict[str, QualityCheck] = {}
    for check in checks:
        existing = merged.get(check.cmd)
        if existing is None:
            merged[check.cmd] = QualityCheck(check.cmd, list(check.dimensions), check.source)
            continue
        for dimension in check.dimensions:
            if dimension not in existing.dimensions:
                existing.dimensions.append(dimension)
        if check.source not in existing.source:
            existing.source = f"{existing.source}+{check.source}"
    return list(merged.values())


def resolve_quality_checks(
    settings: Settings,
    repo: Path,
    changed_files: Sequence[Path],
    env: Dict[str, str],
) -> List[QualityCheck]:
    """Explicit per-dimension declarations first, then --check-cmd, then discovery.

    Dimension attribution and execution-mode validation are two separate steps: the
    first answers "what is this command for", the second "can this command run a check
    at all". Every source passes through the second one. *env* holds the flag-carrying
    variables the commands will inherit (:func:`inherited_flag_environment`).
    """
    checks: List[QualityCheck] = []
    for dimension in QUALITY_DIMENSIONS:
        for cmd in settings.quality_dimension_cmds.get(dimension, []):
            checks.append(QualityCheck(cmd, [dimension], f"config:{dimension}_cmd"))
    for cmd in settings.check_cmd:
        checks.append(QualityCheck(cmd, classify_quality_dimensions(cmd), "check_cmd"))
    if not checks:
        checks = discover_quality_checks(repo, changed_files)
    checks = merge_quality_checks(checks)

    return reject_non_executing_checks(checks, env=env)


def uses_flag_environment(cmd: str) -> bool:
    """True when some segment runs a tool that reads flags from the environment."""
    for argv in shell_segments(cmd):
        while argv and SHELL_ASSIGNMENT_RE.match(argv[0]):
            argv = argv[1:]
        if not argv:
            continue
        tool = PurePosixPath(argv[0]).name.lower()
        operands = [
            arg for arg in argv[1:]
            if not arg.startswith("-") and not SHELL_ASSIGNMENT_RE.match(arg)
        ]
        if tool in {"python", "python3"} and operands:
            tool = operands[0].lower()
        if tool in QUALITY_FLAG_ENV_VARS:
            return True
    return False


def reject_non_executing_checks(
    checks: Sequence[QualityCheck],
    env: Optional[Dict[str, str]] = None,
) -> List[QualityCheck]:
    """Strip the dimensions of any command that cannot be shown to execute a check."""
    for check in checks:
        if not check.dimensions:
            continue
        reason = find_non_executing_segment(check.cmd, env)
        if reason:
            check.rejected = reason
            check.rejected_dimensions = list(check.dimensions)
            check.dimensions = []
    return list(checks)


# A test command that exits 0 may have run no test: in a repository whose only test
# fails, `go test -run '^$' ./...` and `go test -skip . ./...` exit 0 and print
# `ok <pkg> 0.1s [no tests to run]`. No argument list can rule that out (`-run` is an
# ordinary flag), so the test dimension is also judged by the runner's own report.
GO_PACKAGE_OK_RE = re.compile(r"^ok\s+\S+\s+(?:\(cached\)|\d+(?:\.\d+)?s)(?P<rest>.*)$")
GO_NO_TEST_FILES_RE = re.compile(r"^\?\s+\S+\s+\[no test files\]")
GO_VERBOSE_RESULT_RE = re.compile(r"^\s*--- (?P<status>PASS|FAIL|SKIP): ")
# Flags under which go prints a plain `ok` line with no `[no tests to run]` although no
# test ran, so that line stops being evidence and only -v / -json output can show a
# test: -bench / -fuzz (`go test -run '^$' -bench XXX ./...`) and -exec, whose program
# need not start the test binary at all (`go test -exec true ./...`). Measured, go 1.26.1.
GO_UNMARKED_RUN_FLAG_RE = re.compile(r"^--?(?:test\.)?(?:bench|fuzz)(?:=.*)?$|^--?exec(?:=.*)?$")
# Colour escapes split the summary words apart (`pytest --color=yes`, or FORCE_COLOR=1 for
# unittest on Python 3.14 — measured), so they are removed before any summary is read.
ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
PYTEST_SUMMARY_RE = re.compile(
    r"^=*\s*(?P<counts>\d+ (?:passed|failed|skipped|deselected|xfailed|xpassed|errors?|warnings?|rerun)"
    r"(?:, \d+ (?:passed|failed|skipped|deselected|xfailed|xpassed|errors?|warnings?|rerun))*)"
    r" in \d+(?:\.\d+)?s\b"
)
PYTEST_COUNT_RE = re.compile(r"(\d+) (passed|xfailed|xpassed)\b")
UNITTEST_RAN_RE = re.compile(r"^Ran (\d+) tests? in ")
UNITTEST_STATUS_RE = re.compile(r"^(?:OK|FAILED)(?: \((?P<detail>[^)]*)\))?$")
# The cargo and ctest formats below come from their documented output; neither tool
# was available where this was written, so they only ever withhold credit on an
# explicit zero report and never demand a positive one.
CARGO_RESULT_RE = re.compile(r"^test result: ok\. (\d+) passed;")
CTEST_SUMMARY_RE = re.compile(r"tests passed, \d+ tests? failed out of (\d+)")
CTEST_NONE_RE = re.compile(r"^No tests were found")


def flatten_test_output(output: str) -> List[str]:
    """Output lines without colour, `go test -json` events replaced by their text."""
    lines: List[str] = []
    for raw in ANSI_ESCAPE_RE.sub("", output).splitlines():
        if raw.startswith("{") and '"Action"' in raw:
            try:
                event = json.loads(raw)
            except ValueError:
                event = None
            if isinstance(event, dict):
                lines.extend(str(event.get("Output", "")).splitlines())
                continue
        lines.append(raw)
    return lines


def summarize_test_run(output: str, go_args: Optional[Sequence[str]] = None) -> Tuple[str, str]:
    """What a test runner's own output says about whether any test ran.

    Returns ``("ran" | "none" | "unknown", explanation)``. "none" means a recognised
    runner reported, in every summary it printed, that nothing executed — tests
    deselected, filtered out, or all skipped. "unknown" means no recognised summary.

    *go_args* are the arguments of the command's own ``go test`` segments, or None when
    it runs none (a wrapper). For a direct ``go test``, ``[no test files]`` is a zero
    report and a plain ``ok`` line is a test that ran unless a GO_UNMARKED_RUN_FLAG_RE
    flag hid go's marker. Through a wrapper ``[no test files]`` is ignored: one package
    without tests says nothing about the other runners the wrapper may call.
    """
    lines = flatten_test_output(output)
    ran: List[str] = []
    none: List[str] = []
    direct_go = go_args is not None
    plain_ok_is_evidence = not (
        direct_go and any(GO_UNMARKED_RUN_FLAG_RE.match(arg) for arg in go_args or ())
    )

    verbose = [m.group("status") for m in map(GO_VERBOSE_RESULT_RE.match, lines) if m]
    if verbose:
        if "PASS" in verbose:
            ran.append(f"go test: {verbose.count('PASS')} test(s) passed")
        elif "FAIL" not in verbose:
            none.append("go test: every test that started skipped itself")
    else:
        ok_rests = [m.group("rest") for m in map(GO_PACKAGE_OK_RE.match, lines) if m]
        no_files = sum(1 for line in lines if GO_NO_TEST_FILES_RE.match(line)) if direct_go else 0
        selected = [rest for rest in ok_rests if "[no tests to run]" not in rest]
        if selected and plain_ok_is_evidence:
            ran.append(f"go test: {len(selected)} package(s) ran tests")
        elif (ok_rests or no_files) and not selected:
            none.append(
                "go test: every package reported [no tests to run] or [no test files]"
            )

    for line in lines:
        match = PYTEST_SUMMARY_RE.match(line.strip())
        if match:
            executed = sum(int(n) for n, _ in PYTEST_COUNT_RE.findall(match.group("counts")))
            (ran if executed else none).append(f"pytest: {match.group('counts')}")

    for index, line in enumerate(lines):
        match = UNITTEST_RAN_RE.match(line)
        if not match:
            continue
        total = int(match.group(1))
        skipped = 0
        for status_line in lines[index + 1:index + 4]:
            status = UNITTEST_STATUS_RE.match(status_line.strip())
            if status:
                skip = re.search(r"skipped=(\d+)", status.group("detail") or "")
                skipped = int(skip.group(1)) if skip else 0
                break
        executed = total - skipped
        (ran if executed > 0 else none).append(f"unittest: ran {total}, skipped {skipped}")

    cargo = [int(m.group(1)) for m in map(CARGO_RESULT_RE.match, lines) if m]
    if cargo:
        (ran if any(cargo) else none).append(f"cargo test: {sum(cargo)} passed")

    for line in lines:
        match = CTEST_SUMMARY_RE.search(line)
        if match:
            (ran if int(match.group(1)) else none).append(f"ctest: {line.strip()}")
        elif CTEST_NONE_RE.match(line):
            none.append("ctest: No tests were found")

    if ran:
        return "ran", "; ".join(ran)
    if none:
        return "none", "; ".join(none)
    return "unknown", "no recognised test summary in the output"


def go_test_arguments(cmd: str, env: Optional[Dict[str, str]] = None) -> Optional[List[str]]:
    """Arguments of every ``go test`` segment of the command, GOFLAGS words included.

    None when no segment runs ``go test``. Any segment counts, so a redirection
    (`go test ./... > /dev/null`) or a pipe still makes this a direct ``go test``: its
    report must show a test, and a report sent elsewhere shows none. GOFLAGS comes from
    a prefix in the command or, failing that, from the inherited *env*.
    """
    found: Optional[List[str]] = None
    for argv in shell_segments(cmd.strip()):
        prefix_assignments: Dict[str, str] = {}
        while argv and SHELL_ASSIGNMENT_RE.match(argv[0]):
            name, value = SHELL_ASSIGNMENT_RE.match(argv[0]).groups()  # type: ignore[union-attr]
            prefix_assignments[name] = value
            argv = argv[1:]
        if len(argv) < 2 or PurePosixPath(argv[0]).name != "go" or argv[1] != "test":
            continue
        found = (found or []) + argv[2:]
        for _origin, value in flag_variable_sources("GOFLAGS", prefix_assignments, {}, env):
            found += value.split()
    return found


def withheld_test_credit(cmd: str, output: str, env: Optional[Dict[str, str]] = None) -> str:
    """Why a test command that exited 0 still proves no test ran ("" when it does).

    A direct ``go test`` reports every package it tested, so it must show at least one
    test that ran. Other commands — pytest under ``-qq`` prints no summary, and a
    wrapper may print anything — lose the credit only when their output reports zero.
    """
    go_args = go_test_arguments(cmd, env)
    verdict, why = summarize_test_run(output, go_args=go_args)
    if verdict == "none":
        return f"exited 0 but its output reports that no test ran ({why})"
    if verdict == "unknown" and go_args is not None:
        if any(GO_UNMARKED_RUN_FLAG_RE.match(arg) for arg in go_args):
            return (
                "go test under -bench, -fuzz, or -exec prints no [no tests to run] marker, "
                "so only -v or -json output can show that a test ran"
            )
        return f"go test exited 0 without reporting any package it tested ({why})"
    return ""


def default_quality_commands(repo: Path, changed_files: Optional[Sequence[Path]] = None) -> List[str]:
    """Backwards-compatible view of :func:`discover_quality_checks`."""
    return [check.cmd for check in discover_quality_checks(repo, changed_files)]


def gate_d_quality(ctx: Context, settings: Settings) -> GateResult:
    details: List[str] = []

    if not settings.quality_enabled:
        add_uncovered(
            ctx,
            "quality checks",
            "disabled by configuration/flags",
            "test/lint regressions may be missed",
            "enable quality checks before marking ready",
            "repo owner",
        )
        return GateResult("Gate D", SUPPRESSED, "quality checks skipped", details, blocks_ready=True)

    declared_na = [d for d in settings.quality_not_applicable if d in QUALITY_DIMENSIONS]
    unknown_na = [d for d in settings.quality_not_applicable if d not in QUALITY_DIMENSIONS]
    notes: List[str] = []  # shown in the evidence line whatever the verdict
    if unknown_na:
        notes.append(
            "warning: ignored unknown quality.not_applicable entries: " + ", ".join(sorted(set(unknown_na)))
        )

    # Read once: the run-mode check and the test-evidence check must see the same values.
    flag_env = inherited_flag_environment()
    checks = resolve_quality_checks(settings, ctx.repo, ctx.changed_files, flag_env)
    lint_tool_missing = bool(
        detect_affected_go_modules(ctx.repo, ctx.changed_files)
    ) and not shutil.which("golangci-lint")

    failures: List[str] = []
    failed: Dict[str, str] = {}  # dimension -> first command that failed for it
    executed: Dict[str, str] = {}  # dimension -> command that produced passing evidence
    ran_no_test: Dict[str, str] = {}  # test command that exited 0 -> why it proves nothing
    for check in checks:
        r = run_shell(check.cmd, ctx.repo, timeout=settings.timeout)
        ctx.test_results.append(r)
        dimension_label = ",".join(check.dimensions) if check.dimensions else "unclassified"
        details.append(
            f"{check.cmd} [{dimension_label} via {check.source}]: rc={r.rc} ({short_output(r, limit=320)})"
        )
        if r.rc != 0:
            failures.append(check.cmd)
            for dimension in check.dimensions:
                failed.setdefault(dimension, check.cmd)
            continue
        for dimension in check.dimensions:
            if dimension == "test":
                withheld = withheld_test_credit(check.cmd, f"{r.stdout}\n{r.stderr}", flag_env)
                if withheld:
                    ran_no_test[check.cmd] = withheld
                    details.append(f"{check.cmd}: test evidence withheld — {withheld}")
                    continue
            executed.setdefault(dimension, check.cmd)

    unclassified = [check.cmd for check in checks if not check.dimensions and not check.rejected]
    rejected_by_dimension: Dict[str, QualityCheck] = {}
    for check in checks:
        for dimension in check.rejected_dimensions:
            rejected_by_dimension.setdefault(dimension, check)
    rejected_checks = [check for check in checks if check.rejected]
    if rejected_checks:
        details.append(
            "rejected non-executing commands: "
            + " | ".join(f"{c.cmd} [{c.source}] {c.rejected}" for c in rejected_checks)
        )
    # The PR body lists every command that exited 0 as PASS, these included. When another
    # command covers the dimension, no uncovered risk says that they are not evidence.
    no_credit = [f"{cmd} {why}" for cmd, why in ran_no_test.items()]
    no_credit += [f"{c.cmd} [{c.source}] {c.rejected}" for c in rejected_checks]
    if no_credit:
        notes.append(f"warning: no credit for {len(no_credit)} command(s): {listed(no_credit)}")

    # Coverage is reported per dimension: a dimension with no executed command is an
    # uncovered risk, never a silent pass. "All discovered commands succeeded" is not
    # evidence that testing, linting, and building were all verified.
    coverage: Dict[str, str] = {}
    uncovered_dimensions: List[str] = []
    # Discovery runs one `go test` per affected module. A module whose run showed no test
    # stays uncovered: the tests of another module say nothing about it.
    untested_module = any(c.source == "language-default" and c.cmd in ran_no_test for c in checks)
    for dimension in QUALITY_DIMENSIONS:
        if dimension in failed:
            coverage[dimension] = f"FAILED: {failed[dimension]}"
            continue
        if dimension in executed and not (dimension == "test" and untested_module):
            coverage[dimension] = f"executed: {executed[dimension]}"
            continue
        if dimension in declared_na:
            coverage[dimension] = "N/A (declared by quality.not_applicable)"
            continue

        action = (
            f"add a {dimension} command via quality.{dimension}_cmd / --{dimension}-cmd, "
            f"or declare it not applicable via quality.not_applicable"
        )
        if dimension == "test" and ran_no_test:
            reason = "; ".join(f"{cmd} {why}" for cmd, why in ran_no_test.items())
            action = (
                "run a test command that executes the suite (no filter that selects "
                "nothing), or declare test not applicable via quality.not_applicable"
            )
        elif dimension in rejected_by_dimension:
            check = rejected_by_dimension[dimension]
            reason = (
                f"{dimension} was declared via {check.source} but the command runs no "
                f"check: {check.cmd} — {check.rejected}"
            )
        elif dimension == "lint" and lint_tool_missing:
            reason = "no lint command discovered (golangci-lint not installed)"
        elif unclassified:
            reason = (
                f"no {dimension} command recognised; "
                f"unclassified command(s) may or may not cover it: {', '.join(unclassified)}"
            )
        else:
            reason = f"no {dimension} command configured or discovered"
        coverage[dimension] = f"uncovered: {reason}"
        uncovered_dimensions.append(dimension)
        add_uncovered(
            ctx,
            f"quality: {dimension}",
            reason,
            f"{dimension} regressions in this change are not detected by any executed command",
            action,
            "change author",
        )

    ctx.quality_coverage = coverage
    details.append(
        "coverage: " + " | ".join(f"{dim}={coverage[dim]}" for dim in QUALITY_DIMENSIONS)
    )

    if failures:
        return GateResult(
            "Gate D",
            FAIL,
            "; ".join(["quality command failed: " + ", ".join(failures), *notes]),
            details,
            blocks_ready=True,
        )

    if not checks:
        return GateResult(
            "Gate D",
            SUPPRESSED,
            "; ".join(["no quality commands configured", *notes]),
            details,
            blocks_ready=True,
        )

    if uncovered_dimensions:
        return GateResult(
            "Gate D",
            SUPPRESSED,
            "; ".join(["quality coverage incomplete: " + ", ".join(uncovered_dimensions), *notes]),
            details,
            blocks_ready=True,
        )

    return GateResult(
        "Gate D",
        PASS,
        "; ".join(["all quality commands passed; test/lint/build evidence complete", *notes]),
        details,
    )


def grade_gosec_report(repo: Path, result: CommandResult) -> Dict[str, str]:
    """Each finding of a gosec JSON report, mapped to what it blocks.

    The values are "publish", "ready" and "nothing"; the rule is in SKILL.md (Gate E).
    gosec exits 1 for any finding, so its exit status cannot tell a blocker from a note.
    A level gosec does not document counts as HIGH. Raises ValueError, with the reason,
    when the report is not complete evidence.
    """
    try:
        report = json.loads(result.stdout)
        errors = [e["error"] for group in (report["Golang errors"] or {}).values() for e in group]
        graded: Dict[str, str] = {}
        for issue in report["Issues"] or []:
            severity, confidence = issue["severity"], issue["confidence"]
            path = os.path.relpath(os.path.realpath(issue["file"]), os.path.realpath(repo))
            finding = (
                f"{issue['rule_id']} {path}:{issue['line']} {issue['details']} "
                f"(severity {severity}, confidence {confidence})"
            )
            if confidence in {"LOW", "MEDIUM"}:
                graded[finding] = "nothing"
            else:
                graded[finding] = "ready" if severity in {"LOW", "MEDIUM"} else "publish"
    except (ValueError, KeyError, TypeError, AttributeError):
        last_line = (result.stderr.splitlines() or ["no output"])[-1]
        raise ValueError(f"no readable report: {last_line}") from None
    if errors:
        # A package that does not compile is listed here and was not analysed.
        raise ValueError(f"packages not analysed: {listed(errors, limit=1)}")
    if result.rc != 0 and not graded:
        raise ValueError(f"exit status {result.rc} without a finding")
    return graded


def gate_e_security(ctx: Context, settings: Settings) -> GateResult:
    details: List[str] = []
    blockers: List[str] = []
    ready_blockers: List[str] = []
    notes: List[str] = []  # shown in the evidence line whatever the verdict
    suppressed = False

    if settings.secret_policy_note:
        details.append(f"NOTE: {settings.secret_policy_note}")
        notes.append(" ".join(f"NOTE: {settings.secret_policy_note}".split()))

    if settings.secret_scan_enabled:
        scan_files, changed_cmd = list_changed_files(ctx.repo, ctx.base, settings.timeout)
        details.append(f"{changed_cmd.cmd}: rc={changed_cmd.rc} ({short_output(changed_cmd)})")
        if changed_cmd.rc != 0:
            blockers.append("unable to list added/modified paths for secret scan")
            scan_files = []
        elif not ctx.changed_files:
            ctx.changed_files = scan_files

        range_entries, range_paths, range_details, range_errors = collect_pushed_range_evidence(
            ctx.repo, ctx.base, settings.timeout
        )
        details.extend(range_details)
        blockers.extend(range_errors)

        # Union of "present at HEAD" and "introduced anywhere in the pushed range".
        all_paths = list(
            dict.fromkeys([normalize_path(str(p)) for p in scan_files] + range_paths)
        )
        path_objs = [Path(x) for x in all_paths]

        filename_findings = scan_sensitive_filenames(path_objs, settings.secret_exclude_regex)
        if filename_findings:
            blockers.append(
                f"sensitive filename scan matched {len(filename_findings)} file(s): {listed(filename_findings)}"
            )
            details.extend(filename_findings[:10])

        candidate_files = filter_files(
            path_objs, settings.secret_include_extensions, settings.secret_exclude_regex
        )
        allowed_set = {normalize_path(str(p)) for p in candidate_files}

        diff = run_cmd(
            git_paths_cmd("diff", "--unified=0", "--no-color", "--dst-prefix=b/", f"origin/{ctx.base}...HEAD"),
            ctx.repo,
            settings.timeout,
        )
        details.append(f"{diff.cmd}: rc={diff.rc} ({short_output(diff, limit=280)})")
        if diff.rc != 0:
            blockers.append("unable to collect patch for secret scan")
        else:
            net_entries = parse_diff_added_lines(diff.stdout)
            scoped = [
                x
                for x in dedupe_added_lines(list(net_entries) + range_entries)
                if normalize_path(x.path) in allowed_set
            ]
            findings = scan_secrets_in_added_lines(scoped, settings.secret_allow_regex)
            if findings:
                blockers.append(
                    f"content secret scan matched {len(findings)} line(s): {listed(finding_locations(findings))}"
                )
                details.extend(findings[:10])
            else:
                details.append(
                    f"secret scan: no high-signal matches on {len(scoped)} added line(s) "
                    "across the net diff and every commit in the push range"
                )

        msg_entries, msg_details, msg_errors = collect_commit_message_entries(
            ctx.repo, ctx.base, settings.timeout
        )
        details.extend(msg_details)
        blockers.extend(msg_errors)
        msg_findings = scan_secrets_in_added_lines(
            msg_entries, settings.secret_allow_regex, structural_only=True
        )
        if msg_findings:
            blockers.append(
                f"commit message secret scan matched {len(msg_findings)} line(s): "
                f"{listed(finding_locations(msg_findings))}"
            )
            details.extend(msg_findings[:10])
    else:
        suppressed = True
        add_uncovered(
            ctx,
            "secret scan",
            "disabled by configuration/flags",
            "secret leaks in new code may be missed",
            "enable secret_scan in configuration",
            "change author",
        )

    go_modules = detect_affected_go_modules(ctx.repo, ctx.changed_files)
    if go_modules and settings.security_tools_enabled:
        missing = []
        gosec_findings: Dict[str, str] = {}
        for binary, command in (("gosec", "gosec -fmt=json -exclude-dir=testdata ./..."), ("govulncheck", "govulncheck ./...")):
            if not shutil.which(binary):
                missing.append(binary)
                add_uncovered(
                    ctx,
                    binary,
                    "tool not installed",
                    "known vulnerabilities/security anti-patterns may be missed",
                    f"install {binary} and rerun",
                    "change author",
                )
                details.append(f"{binary} ./...: skipped (tool not installed)")
                continue

            for mod_dir in go_modules:
                label = command if str(mod_dir) == "." else f"{command} in {mod_dir}"
                r = run_shell(command, ctx.repo / mod_dir, timeout=settings.timeout)
                details.append(f"{label}: rc={r.rc} ({short_output(r, limit=320)})")
                if binary == "gosec":
                    try:
                        # From a root module gosec walks into nested ones, so a finding can repeat.
                        gosec_findings.update(grade_gosec_report(ctx.repo, r))
                    except ValueError as exc:
                        blockers.append(f"{label} gave no complete evidence ({exc})")
                elif r.rc != 0:
                    blockers.append(f"{label} failed ({short_output(r, limit=160)})")

        for blocks, lines, heading in (
            ("publish", blockers, "gosec finding(s) of high severity and high confidence"),
            ("ready", ready_blockers, "gosec finding(s) of high confidence, below high severity"),
            ("nothing", notes, "gosec finding(s) below high confidence, not blocking"),
        ):
            found = [finding for finding, blocked in gosec_findings.items() if blocked == blocks]
            if found:
                lines.append(f"{len(found)} {heading}: {listed(found)}")
                details.extend(f"gosec: {finding}, blocks {blocks}" for finding in found)

        if missing:
            suppressed = True
    elif go_modules:
        suppressed = True
        add_uncovered(
            ctx,
            "security tools",
            "disabled by configuration/flags",
            "vulnerabilities may remain undetected",
            "enable security_tools or run gosec/govulncheck manually",
            "change author",
        )
    else:
        notes.append("gosec and govulncheck not applicable: the change touches no Go module with Go files")

    if blockers or ready_blockers:
        return GateResult(
            "Gate E",
            FAIL,
            "; ".join(blockers + ready_blockers + notes),
            details,
            blocks_ready=True,
            blocks_publish=bool(blockers),
        )
    if suppressed:
        return GateResult(
            "Gate E",
            SUPPRESSED,
            "; ".join(["partial security coverage; see uncovered risks", *notes]),
            details,
            blocks_ready=True,
        )
    return GateResult("Gate E", PASS, "; ".join(["security checks passed", *notes]), details)


def gate_f_docs_compat(ctx: Context, settings: Settings) -> GateResult:
    details: List[str] = [
        f"docs-status={settings.docs_status}",
        f"compat-status={settings.compat_status}",
    ]

    failures: List[str] = []
    if settings.docs_status == "no":
        failures.append("docs not updated for user-visible change")

    missing_narrative: List[str] = []
    if not settings.problem:
        missing_narrative.append("problem/context")
    if not settings.approach:
        missing_narrative.append("approach rationale")
    if ctx.high_risk_areas and not settings.risk:
        missing_narrative.append("high-risk assessment")
    if ctx.high_risk_areas and not settings.rollback:
        missing_narrative.append("high-risk rollback plan")
    if settings.compat_status == "breaking" and not settings.migration_notes:
        missing_narrative.append("breaking-change migration notes")

    if missing_narrative:
        failures.append("missing required PR narrative: " + ", ".join(missing_narrative))
        add_uncovered(
            ctx,
            "PR narrative",
            "required reviewer context was not supplied",
            "reviewers cannot assess design, risk, rollback, or migration safety",
            "provide the missing create_pr.py narrative flags and rerun",
            "change author",
        )

    if failures:
        return GateResult(
            "Gate F",
            FAIL,
            "; ".join(failures),
            details,
            blocks_ready=True,
        )

    if settings.compat_status == "unknown":
        add_uncovered(
            ctx,
            "compatibility assessment",
            "compat status left unknown",
            "breaking change risk not communicated",
            "set compat_status=compatible|breaking",
            "change author",
        )
        return GateResult(
            "Gate F",
            SUPPRESSED,
            "compatibility not confirmed",
            details,
            blocks_ready=True,
        )

    if settings.compat_status == "breaking":
        details.append("breaking change declared; migration notes supplied")

    return GateResult("Gate F", PASS, "docs/compatibility gate passed", details)


def conventional_title_errors(value: str) -> List[str]:
    match = CONVENTIONAL_RE.fullmatch(value.strip())
    if not match:
        return ["must match <type>(<scope>): <subject>"]

    subject = match.group(3).strip()
    errors: List[str] = []
    if len(subject) > 50:
        errors.append(f"subject exceeds 50 characters ({len(subject)})")
    if subject.endswith("."):
        errors.append("subject has a trailing period")
    if NON_IMPERATIVE_PREFIX_RE.match(subject):
        errors.append("subject appears non-imperative")
    return errors


def parse_commit_messages(payload: str) -> List[Tuple[str, str]]:
    messages: List[Tuple[str, str]] = []
    for record in payload.split("\x1e"):
        record = record.strip("\n\r")
        if not record or "\x1f" not in record:
            continue
        sha, body = record.split("\x1f", 1)
        messages.append((sha.strip(), body.strip("\n\r")))
    return messages


def gate_g_commit_hygiene(ctx: Context, settings: Settings) -> GateResult:
    details: List[str] = []
    blockers: List[str] = []

    r = run_cmd(["git", "status", "--porcelain"], ctx.repo, settings.timeout)
    details.append(f"{r.cmd}: rc={r.rc} ({short_output(r)})")
    if r.rc != 0:
        blockers.append("cannot read working tree state")
    elif r.stdout.strip():
        blockers.append("working tree not clean")

    r = run_cmd(["git", "rev-list", "--count", f"origin/{ctx.base}..HEAD"], ctx.repo, settings.timeout)
    details.append(f"{r.cmd}: rc={r.rc} ({short_output(r)})")
    ahead = 0
    if r.rc != 0:
        blockers.append("cannot count commits ahead of base")
    else:
        try:
            ahead = int(r.stdout.strip())
        except ValueError:
            blockers.append("invalid ahead commit count")
    if ahead <= 0:
        blockers.append(f"no commits ahead of origin/{ctx.base}")

    # Only the effective PR title blocks publication. Commit hygiene keeps the PR in
    # draft: a draft carries no risk the author cannot fix by amending, and blocking
    # the push over a 73-character body line or a Markdown hard line break (trailing
    # spaces, which `git diff --check` reports) left no way to open even a draft.
    ready_blockers: List[str] = []

    # Merge commits are skipped: git writes their subject ("Merge remote-tracking branch
    # ..."), and the documented remedy for a branch behind main is to rebase or merge.
    r = run_cmd(
        ["git", "log", "--no-merges", "--format=%s", f"origin/{ctx.base}..HEAD"], ctx.repo, settings.timeout
    )
    details.append(f"{r.cmd}: rc={r.rc} ({short_output(r, limit=260)})")
    if r.rc == 0:
        subjects = [x.strip() for x in r.stdout.splitlines() if x.strip()]
        for subject in subjects:
            errors = conventional_title_errors(subject)
            if errors:
                ready_blockers.append(f"invalid commit subject: {subject} ({', '.join(errors)})")
    else:
        subjects = []
        blockers.append("cannot read commit subjects")

    effective_title = settings.title.strip() if settings.title else (subjects[0] if subjects else "")
    ctx.pr_title = effective_title
    title_errors = conventional_title_errors(effective_title) if effective_title else ["title is empty"]
    if title_errors:
        blockers.append(f"PR title is invalid: {effective_title or '(empty)'} ({', '.join(title_errors)})")

    messages = run_cmd(
        ["git", "log", "--no-merges", "--format=%H%x1f%B%x1e", f"origin/{ctx.base}..HEAD"],
        ctx.repo,
        settings.timeout,
    )
    details.append(f"{messages.cmd}: rc={messages.rc} ({short_output(messages, limit=260)})")
    if messages.rc != 0:
        blockers.append("cannot read commit bodies")
    else:
        long_lines: List[str] = []
        for sha, body in parse_commit_messages(messages.stdout):
            for line_no, line in enumerate(body.splitlines()[1:], start=2):
                if len(line) > 72:
                    long_lines.append(f"{sha[:12]}:{line_no} is {len(line)} characters")
        if long_lines:
            ready_blockers.append(
                f"{len(long_lines)} commit body line(s) exceed 72 characters: {listed(long_lines)}"
            )
            details.extend(long_lines[:10])

    self_review = run_cmd(
        ["git", "diff", "--check", "--no-color", f"origin/{ctx.base}...HEAD"],
        ctx.repo,
        settings.timeout,
    )
    details.append(f"{self_review.cmd}: rc={self_review.rc} ({short_output(self_review, limit=260)})")
    # Exit 2 means problems found; any other non-zero exit means the check did not run
    # (128 for a bad revision; measured on git 2.51.0).
    if self_review.rc == 2:
        # Each problem is `path:line: reason.` followed by the offending `+` line.
        problems = [x.rstrip(".") for x in self_review.stdout.splitlines() if not x.startswith("+")]
        ready_blockers.append(f"self-review diff check found whitespace/errors: {listed(problems)}")
    elif self_review.rc != 0:
        blockers.append("cannot run git diff --check")

    scope = run_cmd(
        git_paths_cmd("diff", "--name-status", f"origin/{ctx.base}...HEAD"),
        ctx.repo,
        settings.timeout,
    )
    details.append(f"{scope.cmd}: rc={scope.rc} ({short_output(scope, limit=320)})")
    if scope.rc != 0:
        blockers.append("cannot inspect changed paths for scope review")

    if blockers or ready_blockers:
        return GateResult(
            "Gate G",
            FAIL,
            "; ".join(blockers + ready_blockers),
            details,
            blocks_ready=True,
            blocks_publish=bool(blockers),
        )

    if not settings.confirm_self_review:
        add_uncovered(
            ctx,
            "commit scope and self-review",
            "--confirm-self-review was not provided",
            "the script cannot prove that every commit is relevant or that semantic review occurred",
            "review git log and the full diff, then rerun with --confirm-self-review",
            "change author",
        )
        return GateResult(
            "Gate G",
            SUPPRESSED,
            "commit scope/self-review confirmation missing",
            details,
            blocks_ready=True,
        )

    details.append("author/agent confirmed all commits are relevant and the full diff was self-reviewed")
    return GateResult("Gate G", PASS, "commit, title, scope, and self-review checks passed", details)


def determine_confidence(gates: Sequence[GateResult]) -> str:
    statuses = [g.status for g in gates if g.gate != "Gate H"]
    if FAIL in statuses or statuses.count(SUPPRESSED) > 1:
        return "suspected"
    if SUPPRESSED in statuses:
        return "likely"
    return "confirmed"


def determine_pr_mode(gates: Sequence[GateResult]) -> str:
    if determine_confidence(gates) == "suspected":
        return "draft"
    if any(g.blocks_ready for g in gates if g.gate != "Gate H"):
        return "draft"
    return "ready"


def publication_blockers(gates: Sequence[GateResult]) -> List[GateResult]:
    return [g for g in gates if g.gate != "Gate H" and g.blocks_publish]


def can_publish(gates: Sequence[GateResult]) -> bool:
    return not publication_blockers(gates)


def table_cell(text: str) -> str:
    """Text for a Markdown table cell: a bare ``|`` ends the cell, ``<type>`` is read as HTML."""
    return text.replace("\n", " ").replace("|", "\\|").replace("<", "&lt;")


def code_cell(text: str) -> str:
    """A command as code in a table cell: ``|`` ends the cell there too, ``<`` is literal."""
    return "`" + text.replace("\n", " ").replace("|", "\\|") + "`"


def build_body(settings: Settings, ctx: Context, gates: Sequence[GateResult], confidence: str) -> str:
    gate_rows = "\n".join(
        f"| {g.gate} | {g.status} | {table_cell(g.evidence)} |" for g in gates if g.gate != "Gate H"
    )
    test_rows = "\n".join(
        f"| {code_cell(r.cmd)} | {'PASS' if r.rc == 0 else 'FAIL'} | {table_cell(short_output(r, limit=140))} |"
        for r in ctx.test_results
    )
    if not test_rows:
        test_rows = "| `(none)` | N/A | no explicit test command executed |"

    if ctx.quality_coverage:
        coverage_rows = "\n".join(
            f"| {dim} | {table_cell(ctx.quality_coverage.get(dim, 'uncovered: not evaluated'))} |"
            for dim in QUALITY_DIMENSIONS
        )
    else:
        coverage_rows = "\n".join(
            f"| {dim} | uncovered: quality gate did not run |" for dim in QUALITY_DIMENSIONS
        )

    uncovered = "\n".join(
        f"- Area: {u['area']}\n  Why uncovered: {u['why']}\n  Potential impact: {u['impact']}\n  Follow-up action: {u['action']}\n  Suggested owner: {u['owner']}"
        for u in ctx.uncovered_risks
    )
    if not uncovered:
        uncovered = "- None"

    changed_preview = "\n".join(f"- `{p}`" for p in ctx.changed_files[:40]) or "- (none detected)"
    risk_text = ", ".join(ctx.high_risk_areas) if ctx.high_risk_areas else "no high-risk heuristics triggered"
    compat_line = COMPAT_BODY_LABELS.get(settings.compat_status, COMPAT_BODY_LABELS["unknown"])
    breaking_line = COMPAT_BREAKING_LABELS.get(
        settings.compat_status, COMPAT_BREAKING_LABELS["unknown"]
    )
    issue_line = settings.issue if settings.issue else "N/A"
    title = ctx.pr_title or settings.title or "<type(scope): concise summary>"
    problem = settings.problem or "Not provided — add concrete user/system impact before marking ready."
    approach = settings.approach or "Not provided — explain the design choice and rejected alternatives before marking ready."
    risk = settings.risk or "Not provided — describe change-specific failure modes before marking ready."
    rollback = settings.rollback or "Not provided — define a change-specific, operationally valid rollback before marking ready."
    monitoring = settings.monitoring or "Not provided — identify post-merge signals or state why monitoring is unnecessary."
    if settings.compat_status == "breaking":
        migration = settings.migration_notes or "Not provided — breaking changes require executable migration steps."
    elif settings.compat_status == "compatible":
        migration = settings.migration_notes or "No migration required; compatibility assessed as non-breaking."
    else:
        # compat_status=unknown keeps Gate F suppressed, so the body must report the
        # gap instead of asserting a compatibility verdict nobody reached.
        migration = settings.migration_notes or (
            "Unconfirmed — compatibility was not assessed, so migration impact is unknown. "
            "Still to confirm: whether existing callers, persisted data, and wire/config "
            "formats keep working unchanged. Set --compat-status compatible|breaking "
            "(with migration notes when breaking) before this PR can be marked ready."
        )

    return f"""# PR Title

`{title}`

## 1) Problem / Context

- {problem}
- Linked issue/ticket: {issue_line}
- Gate confidence: `{confidence}`
- Config source: `{settings.config_source}`

## 2) What Changed

{changed_preview}

## 3) Why This Approach

- {approach}

## 4) Risk and Rollback Plan

- Risk profile: {risk_text}
- Change-specific risks: {risk}
- Rollback strategy: {rollback}
- Post-merge monitoring: {monitoring}

## 5) Test Evidence

| Command | Result | Notes |
| --- | --- | --- |
{test_rows}

Quality coverage (a dimension without executed evidence is an uncovered risk, not a pass):

| Dimension | Evidence |
| --- | --- |
{coverage_rows}

## 6) Security Notes

| Gate | Status | Evidence |
| --- | --- | --- |
{gate_rows}

Uncovered Risk List:
{uncovered}

## 7) Breaking Changes / Migration Notes

- Breaking change: {breaking_line}
- Compatibility: `{compat_line}`
- Migration notes: {migration}

## 8) Reviewer Checklist

- [ ] Gate results and residual risks are acceptable.
- [ ] Test evidence is sufficient for touched code paths.
- [ ] Security findings are addressed or tracked.
- [ ] Rollback strategy is practical.
- [ ] Every commit is relevant and the full diff has been self-reviewed.
"""


def find_existing_pr(ctx: Context, settings: Settings) -> Tuple[Optional[Dict[str, Any]], CommandResult]:
    result = run_cmd(
        [
            "gh",
            "pr",
            "list",
            "--state",
            "open",
            "--base",
            settings.base,
            "--head",
            ctx.branch,
            "--json",
            "number,url,isDraft,title,isCrossRepository",
            "--limit",
            "100",
        ],
        ctx.repo,
        timeout=settings.timeout,
    )
    if result.rc != 0:
        return None, result

    try:
        payload = json.loads(result.stdout) if result.stdout else []
    except json.JSONDecodeError:
        return None, CommandResult(result.cmd, 3, result.stdout, "invalid JSON from gh pr list")

    if not isinstance(payload, list):
        return None, CommandResult(result.cmd, 3, result.stdout, "unexpected gh payload shape")
    if not all(isinstance(entry, dict) for entry in payload):
        return None, CommandResult(result.cmd, 3, result.stdout, "unexpected gh payload shape")
    # `--head` filters by branch name only and takes no owner ("<owner>:<branch>" syntax
    # not supported, per `gh pr list --help`, gh 2.100.0), so a fork PR whose branch
    # has the same name is listed too; editing it would rewrite someone else's PR.
    # This script pushes to origin, so only a same-repository PR can be ours.
    for entry in payload:
        if entry.get("isCrossRepository") is False:
            return entry, result
    return None, result


def gate_h_create_or_update_pr(
    settings: Settings,
    ctx: Context,
    body_path: Path,
    pr_mode: str,
    pre_publish_gates: Sequence[GateResult],
) -> GateResult:
    details: List[str] = []
    notes: List[str] = []  # shown in the evidence line of a created or updated PR

    hard_blockers = publication_blockers(pre_publish_gates)
    if hard_blockers:
        names = ", ".join(g.gate for g in hard_blockers)
        return GateResult(
            "Gate H",
            NA,
            f"publication blocked before push by {names}",
            [f"{g.gate}: {g.evidence}" for g in hard_blockers],
            blocks_ready=True,
            blocks_publish=True,
        )

    if not settings.create_pr:
        return GateResult("Gate H", NA, "PR creation/update not requested", details)

    if settings.dry_run:
        return GateResult("Gate H", SUPPRESSED, "dry-run mode; PR create/update skipped", details)

    title = ctx.pr_title or settings.title.strip()
    if not title:
        return GateResult("Gate H", FAIL, "resolved PR title is empty; push skipped", details)
    try:
        expected_body = body_path.read_text()
    except OSError as exc:
        return GateResult("Gate H", FAIL, f"cannot read PR body; push skipped: {exc}", details)

    if pr_mode not in {"ready", "draft"}:
        return GateResult("Gate H", FAIL, f"invalid PR mode {pr_mode!r}; push skipped", details)
    desired_ready = pr_mode == "ready"

    existing = None
    query = None
    if settings.update_existing_pr:
        existing, query = find_existing_pr(ctx, settings)
        details.append(f"{query.cmd}: rc={query.rc} ({short_output(query, limit=320)})")
        if query.rc not in (0,):
            return GateResult("Gate H", FAIL, "failed to query existing PR; push skipped", details)

    push = run_cmd(["git", "push", "-u", "origin", "HEAD"], ctx.repo, timeout=settings.timeout)
    details.append(f"{push.cmd}: rc={push.rc} ({short_output(push, limit=320)})")
    if push.rc != 0:
        return GateResult("Gate H", FAIL, "git push failed", details)

    pr_ref = ""
    if existing:
        pr_ref = str(existing.get("number"))
        edit = run_cmd(
            ["gh", "pr", "edit", pr_ref, "--title", title, "--body-file", str(body_path)],
            ctx.repo,
            timeout=settings.timeout,
        )
        details.append(f"{edit.cmd}: rc={edit.rc} ({short_output(edit, limit=320)})")
        if edit.rc != 0:
            return GateResult("Gate H", FAIL, "failed to update existing PR", details)

        is_draft = bool(existing.get("isDraft", False))
        if desired_ready and is_draft:
            ready = run_cmd(["gh", "pr", "ready", pr_ref], ctx.repo, timeout=settings.timeout)
            details.append(f"{ready.cmd}: rc={ready.rc} ({short_output(ready, limit=320)})")
            if ready.rc != 0:
                return GateResult("Gate H", FAIL, "failed to mark PR ready", details)
        if (not desired_ready) and (not is_draft):
            draft = run_cmd(["gh", "pr", "ready", "--undo", pr_ref], ctx.repo, timeout=settings.timeout)
            details.append(f"{draft.cmd}: rc={draft.rc} ({short_output(draft, limit=320)})")
            if draft.rc != 0:
                return GateResult("Gate H", FAIL, "failed to convert PR to draft", details)
    else:
        create_cmd = [
            "gh",
            "pr",
            "create",
            "--base",
            settings.base,
            "--head",
            ctx.branch,
            "--title",
            title,
            "--body-file",
            str(body_path),
        ]
        if not desired_ready:
            create_cmd.append("--draft")

        create = run_cmd(create_cmd, ctx.repo, timeout=settings.timeout)
        details.append(f"{create.cmd}: rc={create.rc} ({short_output(create, limit=320)})")
        if create.rc != 0:
            return GateResult("Gate H", FAIL, "gh pr create failed", details)
        pr_ref = create.stdout.splitlines()[-1].strip() if create.stdout else ""
        if not pr_ref:
            return GateResult("Gate H", FAIL, "gh pr create returned no PR reference", details)

    if settings.reviewers:
        rr = run_cmd(["gh", "pr", "edit", pr_ref, "--add-reviewer", settings.reviewers], ctx.repo, timeout=settings.timeout)
        details.append(f"{rr.cmd}: rc={rr.rc} ({short_output(rr, limit=320)})")
        if rr.rc != 0:
            return GateResult("Gate H", FAIL, "failed to add reviewers", details)

    if settings.labels:
        lr = run_cmd(["gh", "pr", "edit", pr_ref, "--add-label", settings.labels], ctx.repo, timeout=settings.timeout)
        details.append(f"{lr.cmd}: rc={lr.rc} ({short_output(lr, limit=320)})")
        if lr.rc != 0:
            notes.append(f"warning: labels not added ({short_output(lr, limit=120)})")

    view = run_cmd(
        [
            "gh",
            "pr",
            "view",
            pr_ref,
            "--json",
            "number,url,state,isDraft,baseRefName,headRefName,title,body",
        ],
        ctx.repo,
        timeout=settings.timeout,
    )
    details.append(f"{view.cmd}: rc={view.rc} ({short_output(view, limit=320)})")
    if view.rc != 0:
        return GateResult("Gate H", FAIL, "unable to verify PR metadata", details)

    try:
        meta = json.loads(view.stdout)
    except json.JSONDecodeError:
        return GateResult("Gate H", FAIL, "unable to parse verified PR metadata", details)
    if not isinstance(meta, dict):
        return GateResult("Gate H", FAIL, "verified PR metadata has unexpected shape", details)
    ctx.pr_meta = meta

    def normalize_body(value: Any) -> str:
        return str(value).replace("\r\n", "\n").rstrip()

    verification_errors: List[str] = []
    required_fields = {
        "number",
        "url",
        "state",
        "isDraft",
        "baseRefName",
        "headRefName",
        "title",
        "body",
    }
    missing_fields = sorted(required_fields - set(meta))
    if missing_fields:
        verification_errors.append("metadata missing: " + ", ".join(missing_fields))
    if meta.get("baseRefName") != settings.base:
        verification_errors.append(
            f"base mismatch: expected {settings.base!r}, got {meta.get('baseRefName')!r}"
        )
    if meta.get("headRefName") != ctx.branch:
        verification_errors.append(
            f"head mismatch: expected {ctx.branch!r}, got {meta.get('headRefName')!r}"
        )
    if meta.get("title") != title:
        verification_errors.append(
            f"title mismatch: expected {title!r}, got {meta.get('title')!r}"
        )
    expected_draft = not desired_ready
    if bool(meta.get("isDraft")) != expected_draft:
        verification_errors.append(
            f"draft mismatch: expected {expected_draft}, got {meta.get('isDraft')!r}"
        )
    if normalize_body(meta.get("body", "")) != normalize_body(expected_body):
        verification_errors.append("body mismatch: rendered body differs from body file")
    if str(meta.get("state", "")).upper() != "OPEN":
        verification_errors.append(f"state mismatch: expected 'OPEN', got {meta.get('state')!r}")

    if verification_errors:
        details.extend(verification_errors)
        fields = ", ".join(error.split(" ", 1)[0] for error in verification_errors)
        return GateResult("Gate H", FAIL, f"PR verification failed: {fields}", details)

    # Optional: report CI check status (informational, does not change gate verdict).
    pr_number = str(ctx.pr_meta.get("number", pr_ref))
    if pr_number:
        ci = run_cmd(["gh", "pr", "checks", pr_number], ctx.repo, timeout=60)
        details.append(f"{ci.cmd}: rc={ci.rc} ({short_output(ci, limit=320)})")

    evidence = "PR updated" if existing else "PR created"
    return GateResult("Gate H", PASS, "; ".join([evidence + " and verified", *notes]), details)


def print_report(gates: Sequence[GateResult], body_path: Path, confidence: str, pr_mode: str, ctx: Context, settings: Settings) -> None:
    print("Gate Results:")
    for g in gates:
        print(f"- {g.gate}: {g.status} | {g.evidence}")

    print("\nReadiness:")
    print(f"- confidence: {confidence}")
    print(f"- recommended_pr_mode: {pr_mode}")
    print(f"- publication_allowed: {can_publish(gates)}")
    print(f"- pr_body: {body_path}")
    print(f"- config_source: {settings.config_source}")

    if ctx.pr_meta:
        print("\nPR Metadata:")
        print(f"- number: {ctx.pr_meta.get('number')}")
        print(f"- url: {ctx.pr_meta.get('url')}")
        print(f"- is_draft: {ctx.pr_meta.get('isDraft')}")
        print(f"- base/head: {ctx.pr_meta.get('baseRefName')} <- {ctx.pr_meta.get('headRefName')}")

    print("\nUncovered Risk List:")
    if not ctx.uncovered_risks:
        print("- none")
    else:
        for u in ctx.uncovered_risks:
            print(f"- area={u['area']} | why={u['why']} | impact={u['impact']} | action={u['action']} | owner={u['owner']}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run create-pr gates and generate/update PR.")
    parser.add_argument("--repo", default=".", help="repository path; the gates run from the top of its work tree")
    parser.add_argument("--config", default="", help="config file path (.create-pr.yaml/.json)")
    parser.add_argument("--no-config", action="store_true", help="ignore repository config files")

    parser.add_argument("--base", default="", help="base branch")
    parser.add_argument("--head", default="", help="head branch (defaults to current branch)")
    parser.add_argument("--title", default=None, help="PR title")
    parser.add_argument("--issue", default=None, help="issue/ticket reference")
    parser.add_argument("--reviewers", default=None, help="comma-separated reviewers")
    parser.add_argument("--labels", default=None, help="comma-separated GitHub labels")

    parser.add_argument("--create-pr", action="store_true", help="push branch and create/update PR")
    parser.add_argument("--dry-run", action="store_true", help="do not push/create/update PR")
    parser.add_argument("--pr-body-out", default="", help="output path for generated PR body")
    parser.add_argument("--json-out", default="", help="optional JSON summary output path")

    parser.add_argument("--problem", default=None, help="concrete problem/context for the PR body")
    parser.add_argument("--approach", default=None, help="design choice and rationale for the PR body")
    parser.add_argument("--risk", default=None, help="change-specific failure modes")
    parser.add_argument("--rollback", default=None, help="change-specific rollback procedure")
    parser.add_argument("--monitoring", default=None, help="post-merge monitoring or explicit N/A rationale")
    parser.add_argument("--migration-notes", default=None, help="executable migration steps or explicit N/A")
    parser.add_argument(
        "--confirm-self-review",
        action="store_true",
        help="confirm all commits are relevant and the full diff was semantically self-reviewed",
    )

    parser.add_argument("--docs-status", choices=DOCS_STATUS_CHOICES, default=None)
    parser.add_argument("--compat-status", choices=COMPAT_STATUS_CHOICES, default=None)
    parser.add_argument("--check-cmd", action="append", default=[], help="quality command; repeatable")
    parser.add_argument("--test-cmd", action="append", default=[], help="command that provides TEST evidence; repeatable")
    parser.add_argument("--lint-cmd", action="append", default=[], help="command that provides LINT evidence; repeatable")
    parser.add_argument("--build-cmd", action="append", default=[], help="command that provides BUILD evidence; repeatable")
    parser.add_argument(
        "--quality-na",
        action="append",
        default=[],
        choices=list(QUALITY_DIMENSIONS),
        help="declare a quality dimension not applicable to this repository; repeatable",
    )
    parser.add_argument("--timeout", type=int, default=None, help="timeout seconds per command")

    quality_group = parser.add_mutually_exclusive_group()
    quality_group.add_argument("--quality", dest="quality", action="store_true", help="force-enable quality checks")
    quality_group.add_argument("--no-quality", dest="quality", action="store_false", help="force-disable quality checks")
    parser.set_defaults(quality=None)

    sec_group = parser.add_mutually_exclusive_group()
    sec_group.add_argument("--security-tools", dest="security_tools", action="store_true", help="force-enable gosec/govulncheck")
    sec_group.add_argument("--no-security-tools", dest="security_tools", action="store_false", help="force-disable gosec/govulncheck")
    parser.set_defaults(security_tools=None)

    bp_group = parser.add_mutually_exclusive_group()
    bp_group.add_argument("--branch-protection", dest="branch_protection", action="store_true", help="force-enable branch protection validation")
    bp_group.add_argument("--no-branch-protection", dest="branch_protection", action="store_false", help="force-disable branch protection validation")
    parser.set_defaults(branch_protection=None)

    secret_group = parser.add_mutually_exclusive_group()
    secret_group.add_argument("--secret-scan", dest="secret_scan", action="store_true", help="force-enable secret scan")
    secret_group.add_argument("--no-secret-scan", dest="secret_scan", action="store_false", help="force-disable secret scan")
    parser.set_defaults(secret_scan=None)

    conflict_group = parser.add_mutually_exclusive_group()
    conflict_group.add_argument("--conflict-scan", dest="conflict_scan", action="store_true", help="force-enable conflict marker scan")
    conflict_group.add_argument("--no-conflict-scan", dest="conflict_scan", action="store_false", help="force-disable conflict marker scan")
    parser.set_defaults(conflict_scan=None)

    update_group = parser.add_mutually_exclusive_group()
    update_group.add_argument("--update-existing-pr", dest="update_existing_pr", action="store_true", help="update existing open PR for this branch")
    update_group.add_argument("--no-update-existing-pr", dest="update_existing_pr", action="store_false", help="disable existing PR update")
    parser.set_defaults(update_existing_pr=None)

    return parser.parse_args()


def default_body_path(branch: str) -> Path:
    """A fresh file in the user's temp directory for the generated PR body.

    The old default, a fixed ``/tmp/pr_body_<branch>.md``, raised PermissionError
    under Claude Code's sandbox (writes allowed only below ``$TMPDIR``) after every
    gate had already run, so the report was never printed. ``mkstemp`` honours
    ``$TMPDIR`` and does not reuse a predictable name in a shared directory.
    """
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", branch)
    fd, name = tempfile.mkstemp(prefix=f"pr_body_{safe}_", suffix=".md")
    os.close(fd)
    return Path(name)


def run_pre_publish_gates(ctx: Context, settings: Settings) -> List[GateResult]:
    gate_functions = (
        gate_a_preflight,
        gate_b_branch_sync,
        gate_c_change_risk,
        gate_d_quality,
        gate_e_security,
        gate_f_docs_compat,
        gate_g_commit_hygiene,
    )
    results: List[GateResult] = []
    for gate_function in gate_functions:
        result = gate_function(ctx, settings)
        results.append(result)
        if result.blocks_publish:
            break
    return results


def main() -> int:
    args = parse_args()
    repo = Path(args.repo).resolve()
    if not repo.exists():
        print(f"repo path not found: {repo}", file=sys.stderr)
        return 2

    branch_result = run_cmd(["git", "rev-parse", "--abbrev-ref", "HEAD"], repo, timeout=120)
    if branch_result.rc != 0:
        print(f"failed to detect branch: {short_output(branch_result)}", file=sys.stderr)
        return 2

    branch = args.head or branch_result.stdout.strip()

    # git prints paths from the top of the work tree, and go.mod, Makefile and
    # .create-pr.yaml are looked up from there. Started in a subdirectory, the gates
    # found none of them: Gate B missed committed conflict markers, and Gate E passed
    # without gosec or govulncheck.
    top = run_cmd(["git", "rev-parse", "--show-toplevel"], repo, timeout=120)
    if top.rc == 0 and top.stdout:
        repo = Path(top.stdout)

    try:
        settings = resolve_settings(args, repo, branch)
    except Exception as exc:
        print(f"failed to load config: {exc}", file=sys.stderr)
        return 2

    ctx = Context(repo=repo, base=settings.base, branch=settings.branch)

    gates = run_pre_publish_gates(ctx, settings)

    confidence = determine_confidence(gates)
    pr_mode = determine_pr_mode(gates)

    body_path = settings.pr_body_out or default_body_path(settings.branch)
    body = build_body(settings, ctx, gates, confidence)
    body_path.write_text(body)

    gate_h = gate_h_create_or_update_pr(
        settings,
        ctx,
        body_path,
        pr_mode=pr_mode,
        pre_publish_gates=gates,
    )
    gates.append(gate_h)

    print_report(gates, body_path, confidence, pr_mode, ctx, settings)

    if settings.json_out:
        payload = {
            "confidence": confidence,
            "recommended_pr_mode": pr_mode,
            "publication_allowed": can_publish(gates),
            "pr_body": str(body_path),
            "config_source": settings.config_source,
            "gates": [g.__dict__ for g in gates],
            "uncovered_risks": ctx.uncovered_risks,
            "pr_meta": ctx.pr_meta,
        }
        settings.json_out.write_text(json.dumps(payload, indent=2, ensure_ascii=True))

    if any(g.status == FAIL for g in gates):
        return 2
    # A dry run leaves Gate H suppressed; that is no gap in the evidence.
    if any(g.status == SUPPRESSED for g in gates if g.gate != "Gate H"):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
