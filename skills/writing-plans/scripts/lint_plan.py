#!/usr/bin/env python3
"""Mechanical checks for a writing-plans plan document (SKILL.md, Post-Writing Step 1).

Usage:
    python3 lint_plan.py [--repo DIR] [--excerpt] [--template] [--json] PLAN_FILE [PLAN_FILE ...]

Each finding carries the scorecard ID it enforces (C1-C7 in SKILL.md). The linter covers the
mechanical half of the Critical tier; requirement clarity, scope and logic stay with the author
and the reviewer.

    --repo DIR   also check every [Existing] path exists under DIR and every [New] path does not
    --excerpt    a partial plan (examples in references/): skip the header-only checks (Goal, Risk)
    --template   an unfilled skeleton: allow <slot> and [Slot Name] placeholders

Exit status: 0 no findings, 1 findings, 2 usage error or unreadable file.
Standard library only (Python 3.9+).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

RULES = {
    "C1": "mode not declared",
    "C2": "file path without a valid label",
    "C3": "implementation code where the mode forbids it",
    "C4": "task without a runnable verification command",
    "C5": "Standard/Deep plan without a one-sentence Goal",
    "C6": "risk not declared, or a Medium/High-risk task without a rollback step",
    "C7": "unfilled placeholder",
}

MODES = ("Lite", "Standard", "Deep")
LABEL_RE = re.compile(r"\[(Existing|New|Inferred|Speculative)\]")
MODE_RE = re.compile(r"\*\*Mode:\*\*\s*(Lite|Standard|Deep)\b|^Mode:\s*(Lite|Standard|Deep)\b", re.M)
RISK_RE = re.compile(r"\*\*Risk:\*\*\s*(Low|Medium|High)\b|^\s*Risk:\s*(Low|Medium|High)\b", re.M)
GOAL_RE = re.compile(r"\*\*Goal:\*\*[ \t]*\S")
TASK_HEAD_RE = re.compile(r"^#{2,4}\s+Task\s+\d+\b")
ROLLBACK_RE = re.compile(r"^\s*(?:[-*]\s*)?(?:\*\*)?Rollback(?:\*\*)?\s*:(?:\*\*)?\s*\S", re.M | re.I)
# A verification is a keyword, then a colon, then a backtick command on the same line.
# The command is a backtick span with arguments, or a bare word such as `pytest` (a span holding a
# path is not a command), or a template slot such as `<command>` (C7 flags slots left in a real plan).
# "Run test, verify pass" and "Run: go test" (no backticks) do not count.
VERIFY_RE = re.compile(r"\b(?:Run|Validation|Verify|Verification)\b:?[^`\n]{0,40}?`(?:[^`\n]*\s[^`\n]*|[A-Za-z][\w-]*|<[^`\n]+>)`", re.I)
COMMAND_LABEL_RE = re.compile(r"\[command\]")
FENCE_RE = re.compile(r"^\s*(```|~~~)")
BACKTICK_RE = re.compile(r"`([^`\n]+)`")
TODO_RE = re.compile(r"\b(TODO|TBD|FIXME)\b")
ANGLE_SLOT_RE = re.compile(r"(?<!\w)<[a-z][^<>\n]{0,60}>")  # `<test command>`, not Promise<void>
BRACKET_SLOT_RE = re.compile(r"\[(?=[^\]\n]*\s)[A-Z0-9][^\]\n:#]*\](?!\()")
DEGRADED_RE = re.compile(r"\bdegraded mode\b", re.I)
SKIP_RE = re.compile(r"\bSKIP\b")
HANDOFF_LINE_RE = re.compile(r"^\s*Plan saved to\b")
# Header lines that cite files as discovery evidence ("Verified by reading `go.mod`…", "no
# `CLAUDE.md`") rather than as plan targets; labels are not asked of them.
EVIDENCE_LINE_RE = re.compile(r"^\s*\*\*(?:Repo Discovery|Tech Stack):\*\*")
VERIFY_INTRO_RE = re.compile(r"\b(?:Run|Validation|Verify|Verification)\b[^`\n]{0,40}:\s*$|\[command\]\s*$", re.I)

FILE_EXTS = {
    "go", "mod", "sum", "py", "pyi", "ts", "tsx", "js", "jsx", "mjs", "cjs", "md", "sql", "yml",
    "yaml", "json", "toml", "sh", "bash", "rs", "java", "kt", "rb", "php", "cs", "cpp", "cc", "c",
    "h", "hpp", "swift", "proto", "txt", "ini", "cfg", "conf", "env", "lock", "gradle", "xml",
    "html", "css", "scss", "vue", "svelte", "tf", "graphql", "csv", "mk",
}
KNOWN_FILES = {"Makefile", "Dockerfile", "Jenkinsfile", "Procfile", "Gemfile", "Rakefile", "Vagrantfile", "Containerfile"}
LINE_SUFFIX = r"(?::\d+(?:-\d+)?)?"
INLINE_LABEL_RE = re.compile(r"^\[(Existing|New|Inferred|Speculative)\]\s+(\S+)$")
TOKEN_PATH_RE = re.compile(r"(?P<path>[\w.@~+-]+(?:/[\w.@~+-]*)+|[\w@~+-][\w.@~+-]*\.(?P<ext>[A-Za-z][A-Za-z0-9]{0,5}))(?P<line>:\d+(?:-\d+)?)?")
BARE_PATH_RE = re.compile(r"(?<![\w/.`<-])(?P<path>(?:[\w.-]+/)+[\w.-]+\.(?P<ext>[A-Za-z][A-Za-z0-9]{0,5}))(?P<line>:\d+(?:-\d+)?)?(?![\w/])")
URL_RE = re.compile(r"\S+://\S+")

FUNC_HEAD_RE = re.compile(
    r"^\s*(?:func\b|function\b|fn\b|(?:public|private|protected|static|async)\s[^=;]*\(|def\s+\w+\s*\(|async\s+def\b)"
)


class Finding:
    def __init__(self, rule: str, line: int, message: str):
        self.rule, self.line, self.message = rule, line, message

    def as_dict(self) -> dict:
        return {"rule": self.rule, "line": self.line, "message": self.message}


def _fenced_mask(lines):
    """True for lines inside (or delimiting) a fenced code block. Fences pair by line."""
    mask, inside = [], False
    for ln in lines:
        if FENCE_RE.match(ln):
            mask.append(True)
            inside = not inside
            continue
        mask.append(inside)
    return mask


def _fenced_blocks(lines, mask):
    blocks, start = [], None
    for i, ln in enumerate(lines):
        if FENCE_RE.match(ln):
            if start is None:
                start = i
            else:
                blocks.append((start, i))
                start = None
    return blocks


def _blank(m):
    return " " * len(m.group(0))


def _is_file(path: str, ext) -> bool:
    """A file, not a package, import path or directory: the last segment has a known extension.
    Without a slash, `d.sql` (a Go field) and `_test.go` (a naming pattern) are not files."""
    last = path.rsplit("/", 1)[-1]
    if last in KNOWN_FILES:
        return True
    if "/" not in path and (len(last.split(".")[0]) < 2 or re.fullmatch(r"_[a-z]+\.[A-Za-z]+", last)):
        return False
    m = re.search(r"\.([A-Za-z][A-Za-z0-9]{0,5})$", last)
    return bool(m) and m.group(1).lower() in FILE_EXTS


def _path_tokens(line: str):
    """(path, has_line_number, start, end, inline_label) for every file path cited on a prose line,
    in order. Packages, import paths and directories (`internal/server`, `database/sql`,
    `github.com/jackc/pgx/v5`) are not files and are not returned."""
    found = []
    for bt in BACKTICK_RE.finditer(line):
        tok, inline = bt.group(1).strip(), None
        m = INLINE_LABEL_RE.match(tok)  # `[Existing] internal/x.go` — label written inside the span
        if m:
            inline, tok = m.group(1), m.group(2)
        if not tok or re.search(r"\s", tok) or "://" in tok or tok.startswith(("/", "-", "<", "...")):
            continue
        if "..." in tok or "*" in tok or tok.endswith("/"):
            continue  # globs, Go package patterns, and directories cited as discovery evidence
        m = TOKEN_PATH_RE.fullmatch(tok)
        if not m or not _is_file(m.group("path"), m.group("ext")):
            continue
        found.append((m.group("path"), bool(m.group("line")), bt.start(), bt.end(), inline))
    prose = URL_RE.sub(_blank, BACKTICK_RE.sub(_blank, line))
    for m in BARE_PATH_RE.finditer(prose):
        if _is_file(m.group("path"), m.group("ext")):
            found.append((m.group("path"), bool(m.group("line")), m.start(), m.end(), None))
    return sorted(found, key=lambda t: t[2])


def _labels_per_path(line, paths):
    """Label for each path: one written inside its own code span, else the next label after it
    and before the next path starts (None when there is none)."""
    spans = [(p[2], p[3]) for p in paths if p[4]]
    labels = [(m.start(), m.group(1)) for m in LABEL_RE.finditer(line)
              if not any(a <= m.start() < b for a, b in spans)]
    out = []
    for k, (_, _, _, end, inline) in enumerate(paths):
        if inline:
            out.append(inline)
            continue
        stop = paths[k + 1][2] if k + 1 < len(paths) else len(line)
        out.append(next((name for pos, name in labels if end <= pos < stop), None))
    if paths and all(lab is None for lab in out) and len(labels) >= len(paths):
        out = [name for _, name in labels[: len(paths)]]  # every label written before its path
    return out


def _units(lines):
    """Split into (start_line_index, end_exclusive) task sections; the preamble is unit 0."""
    heads = [i for i, ln in enumerate(lines) if TASK_HEAD_RE.match(ln)]
    if not heads:
        return [], (0, len(lines))
    units = [(h, heads[k + 1] if k + 1 < len(heads) else len(lines)) for k, h in enumerate(heads)]
    return units, (0, heads[0])


def _has_verification(lines, lo, hi, blocks):
    for i in range(lo, hi):
        if VERIFY_RE.search(lines[i]):
            return True
        if COMMAND_LABEL_RE.search(lines[i]) and BACKTICK_RE.search(lines[i]):
            return True
        # "Validation:" or "[command]" on its own line, then a fenced command block
        if VERIFY_INTRO_RE.search(lines[i]):
            if any(s > i and s < hi and not "".join(lines[i + 1:s]).strip() for s, _ in blocks):
                return True
    for s, e in blocks:  # a fence that opens with its own [command] label
        inner = [ln.strip() for ln in lines[s + 1:e] if ln.strip()]
        if lo <= s < hi and inner and inner[0] == "[command]" and len(inner) > 1:
            return True
    return False


def _body_length(body, k):
    """Non-blank lines in the body of the function whose header is body[k]; 0 for a signature."""
    head = body[k].rstrip()
    indent = len(head) - len(head.lstrip())
    count = 0
    for nxt in body[k + 1:]:
        if not nxt.strip():
            continue
        nind = len(nxt) - len(nxt.lstrip())
        if head.endswith("{"):
            if nind <= indent and nxt.strip().startswith("}"):
                break
        elif head.endswith(":"):
            if nind <= indent:
                break
        else:
            return 0  # a bare signature: [interface] material
        count += 1
    return count


def _implementation_blocks(lines, blocks):
    """Line numbers of function definitions with a body of 3+ non-blank lines inside fences."""
    hits = []
    for start, end in blocks:
        body = lines[start + 1:end]
        for k, ln in enumerate(body):
            if FUNC_HEAD_RE.match(ln) and _body_length(body, k) >= 3:
                hits.append(start + 2 + k)
    return hits


def lint_text(text: str, *, excerpt=False, template=False, repo=None):
    lines = text.splitlines()
    mask = _fenced_mask(lines)
    blocks = _fenced_blocks(lines, mask)
    findings = []

    mode_m = MODE_RE.search(text)
    mode = (mode_m.group(1) or mode_m.group(2)) if mode_m else None
    if mode is None and SKIP_RE.search(text) and not any(TASK_HEAD_RE.match(ln) for ln in lines):
        return findings  # a documented SKIP decision is not a plan
    if mode is None:
        findings.append(Finding("C1", 1, "no '**Mode:** Lite|Standard|Deep' line"))

    # C7 placeholders
    for i, ln in enumerate(lines):
        m = TODO_RE.search(ln)
        if m:
            findings.append(Finding("C7", i + 1, f"unfilled placeholder {m.group(1)}"))
        if template or mask[i]:
            continue
        for span in BACKTICK_RE.findall(ln):
            if ANGLE_SLOT_RE.search(span):
                findings.append(Finding("C7", i + 1, f"template slot left in `{span}`"))
        m = BRACKET_SLOT_RE.search(BACKTICK_RE.sub(" ", ln))
        if m and not LABEL_RE.fullmatch(m.group(0)):
            findings.append(Finding("C7", i + 1, f"template slot left: {m.group(0)}"))

    # C2 path labels
    degraded = bool(DEGRADED_RE.search(text))
    labelled_elsewhere = set()
    cited = []
    for i, ln in enumerate(lines):
        if mask[i] or HANDOFF_LINE_RE.match(ln) or EVIDENCE_LINE_RE.match(ln):
            continue
        paths = _path_tokens(ln)
        per_path = _labels_per_path(ln, paths)
        cited.append((i, ln, paths, per_path))
        labelled_elsewhere.update(p[0] for p, lab in zip(paths, per_path) if lab)
    labelled_names = {p.rsplit("/", 1)[-1] for p in labelled_elsewhere}
    for i, ln, paths, per_path in cited:
        # a repeat of a labelled path, or its bare file name (`db.go` after `internal/db/db.go`), is fine
        unlabelled = [p[0] for p, lab in zip(paths, per_path)
                      if not lab and p[0] not in labelled_elsewhere
                      and not ("/" not in p[0] and p[0] in labelled_names)]
        if unlabelled:
            findings.append(Finding("C2", i + 1, f"path(s) without a label: {', '.join(unlabelled)}"))
        for (p, has_line, _, _, _), lab in zip(paths, per_path):
            if has_line and lab != "Existing":
                findings.append(Finding("C2", i + 1, f"line number on {p}, which is not a read [Existing] file"))
            if degraded and lab == "Existing":
                findings.append(Finding("C2", i + 1, f"Degraded mode plan claims [Existing] for {p}"))
            if repo and not template and lab in ("Existing", "New"):
                exists = os.path.exists(os.path.join(repo, p))
                if lab == "Existing" and not exists:
                    findings.append(Finding("C2", i + 1, f"[Existing] path {p} not found under {repo}"))
                if lab == "New" and exists:
                    findings.append(Finding("C2", i + 1, f"[New] path {p} already exists under {repo}"))
        if degraded and not paths and "[Existing]" in ln:
            findings.append(Finding("C2", i + 1, "Degraded mode plan claims an [Existing] path"))

    # C3 implementation code
    if mode == "Lite" and blocks:
        findings.append(Finding("C3", blocks[0][0] + 1, "Lite checklist contains a fenced code block"))
    if mode in (None, "Standard", "Deep"):
        for ln_no in _implementation_blocks(lines, blocks):
            findings.append(Finding("C3", ln_no, "complete function body in the plan"))

    # C5 goal, C6 risk header
    if mode in ("Standard", "Deep") and not excerpt:
        if not GOAL_RE.search(text):
            findings.append(Finding("C5", 1, "no '**Goal:**' line"))
        if not RISK_RE.search("\n".join(lines[: (_units(lines)[1][1] or len(lines))])):
            findings.append(Finding("C6", 1, "no '**Risk:** Low|Medium|High' line in the header"))

    # C4 verification, C6 rollback, per task
    units, preamble = _units(lines)
    pre_risk = RISK_RE.search("\n".join(lines[preamble[0]:preamble[1]]))
    plan_risk = (pre_risk.group(1) or pre_risk.group(2)) if pre_risk else None
    if not units and mode is not None:
        if not _has_verification(lines, 0, len(lines), blocks):
            findings.append(Finding("C4", 1, "no runnable verification command (Run:/Validation: `cmd`)"))
        if plan_risk in ("Medium", "High") and not ROLLBACK_RE.search(text):
            findings.append(Finding("C6", 1, f"{plan_risk} risk but no 'Rollback:' line"))
    for lo, hi in units:
        title = lines[lo].strip("# ").strip()
        if not _has_verification(lines, lo + 1, hi, blocks):
            findings.append(Finding("C4", lo + 1, f"{title}: no runnable verification command"))
        task_risk_m = RISK_RE.search("\n".join(lines[lo + 1:hi]))
        risk = (task_risk_m.group(1) or task_risk_m.group(2)) if task_risk_m else plan_risk
        if risk in ("Medium", "High") and not ROLLBACK_RE.search("\n".join(lines[lo + 1:hi])):
            findings.append(Finding("C6", lo + 1, f"{title}: {risk} risk but no 'Rollback:' line"))

    findings.sort(key=lambda f: (f.line, f.rule))
    return findings


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("plans", nargs="+")
    ap.add_argument("--repo")
    ap.add_argument("--excerpt", action="store_true")
    ap.add_argument("--template", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    if args.repo and not os.path.isdir(args.repo):
        print(f"lint_plan: --repo {args.repo} is not a directory", file=sys.stderr)
        return 2
    report, total = {}, 0
    for path in args.plans:
        try:
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
        except OSError as exc:
            print(f"lint_plan: cannot read {path}: {exc}", file=sys.stderr)
            return 2
        found = lint_text(text, excerpt=args.excerpt, template=args.template, repo=args.repo)
        report[path] = [f.as_dict() for f in found]
        total += len(found)
        if not args.json:
            for f in found:
                print(f"{path}:{f.line}: {f.rule} {f.message}")
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        checked = len(args.plans)
        print(f"lint_plan: {checked} file(s) checked, {total} finding(s)" + ("" if total else " — Critical checks C1-C4, C6, C7 pass"))
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
