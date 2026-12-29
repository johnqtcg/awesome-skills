"""Shared readers for the skill's Markdown: which command and Go blocks are recommendations, and
the commands and examples inside them.

One copy, imported by every test module that needs it. The segmenter used to live inside
test_templates_compile.py; the command-execution tests need the same notion of "recommended"
and a second copy would drift (this repo has paid for that before).

Named with a skill prefix because under `pytest skills/` every skill's test directory shares one
`sys.modules`, and a generic name such as `docs` would collide with another skill's helper.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import NamedTuple

SKILL_DIR = Path(__file__).resolve().parents[2]
SKILL_MD = SKILL_DIR / "SKILL.md"
REF_DIR = SKILL_DIR / "references"

# The documents a reader is told to copy commands from.
COMMAND_DOCS = (SKILL_MD, *sorted(REF_DIR.glob("*.md")))

_LABEL = re.compile(
    r"(?i)^\s*#\s*(BAD|ALSO BAD|GOOD|BETTER|WRONG|AVOID|CORRECT|<<END>>)\b")


def is_counter_example(label: str, body_lines: list | None = None) -> bool:
    """A segment is a counter-example when its *label* says so — never its body.

    Letting the body vote exempts the wrong things: the GOOD interleave recipe explains that
    an interrupted run "cannot strand you on the wrong branch", and the word `wrong` in that
    sentence marked the whole recommended recipe as a counter-example. Prose routinely
    contains BAD/WRONG/do-not while recommending something; the label is the only part that
    states which kind of example this is.
    """
    del body_lines  # deliberately unused; see docstring
    return bool(re.search(r"(?i)\b(BAD|AVOID|WRONG|do not|don't)\b", label))


def bash_segments(text: str) -> list[tuple[bool, str]]:
    """Return (is_counter_example, body) for each labelled segment of each ```bash fence.

    A block counts as a counter-example when it carries a BAD / AVOID / WRONG comment, or when
    the paragraph immediately before it introduces one. Fences are split on `# BAD:` /
    `# GOOD:` labels: one fence showing the wrong way and the right way together would
    otherwise be exempt as a whole.
    """
    lines = text.splitlines()
    # A shell script has no fences: the whole file is executable, so treat it as one
    # non-counter-example block. Without this a guard covers nothing in a .sh file.
    if not any(re.match(r"^```bash\s*$", l) for l in lines):
        return [(False, text)]
    out, i = [], 0
    while i < len(lines):
        if not re.match(r"^```bash\s*$", lines[i]):
            i += 1
            continue
        start = i + 1
        i += 1
        body = []
        while i < len(lines) and not re.match(r"^```\s*$", lines[i]):
            body.append(lines[i])
            i += 1
        i += 1
        lead = "\n".join(lines[max(0, start - 4):start - 1])
        seg_label, seg = lead, []
        for line in body + ["# <<END>>"]:
            if _LABEL.match(line):
                if seg:
                    out.append((is_counter_example(seg_label, seg), "\n".join(seg)))
                seg_label, seg = line, []
                continue
            seg.append(line)
        if seg:
            out.append((is_counter_example(seg_label, seg), "\n".join(seg)))
    return out


class GoSegment(NamedTuple):
    """One labelled example of a ```go fence, or the whole fence when it has no labels."""

    doc: Path
    line: int       # of its first line, counted from 1
    label: str      # "GOOD", "BAD", "AMBIGUOUS", ... or "" without a label
    code: str

    @property
    def counter_example(self) -> bool:
        return is_counter_example(self.label)


def go_segments(doc: Path) -> list[GoSegment]:
    """Every ```go fence of `doc`, split at its column-0 labels (`// BAD: ...`, `// GOOD: ...`).

    A fence that shows the wrong version next to the right one cannot be compiled as a whole, and
    skipping it as a whole leaves the right version unchecked while it looks checked.
    """
    out: list[GoSegment] = []
    fenced = go = False
    start, label, body = 0, "", []

    def close() -> None:
        if any(line.strip() for line in body):
            out.append(GoSegment(doc, start, label, "\n".join(body) + "\n"))

    for number, raw in enumerate(doc.read_text(encoding="utf-8").splitlines(), 1):
        line = re.sub(r"^> ?", "", raw)       # fences inside blockquotes
        if line.startswith("```"):
            if go:
                close()
            go = not fenced and line.rstrip() == "```go"
            fenced = not fenced
            start, label, body = number + 1, "", []
        elif go:
            m = re.match(r"// ([A-Z]{3,})\b", line)
            if m:
                close()
                start, label, body = number, m.group(1), []
            body.append(line)
    return out


def _strip_comment(line: str) -> str:
    """Drop a trailing `# comment` that is outside quotes."""
    quote = None
    for i, ch in enumerate(line):
        if quote:
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1].isspace()):
            return line[:i].rstrip()
    return line.rstrip()


def _from_program(line: str, program: str) -> str | None:
    """The part of `line` that starts with `program`, or None.

    `(cd /tmp/wt && go test -c ...)` yields `go test -c ...`: the subshell's directory is a
    placeholder for the reader's checkout, the command is what the test can execute.
    """
    m = re.search(rf"(?:^|[(;&|]\s*){re.escape(program)}\b", line)
    if not m:
        return None
    cmd = line[m.start():].lstrip("(;&| ")
    if line.lstrip().startswith("(") and cmd.endswith(")"):
        cmd = cmd[:-1].rstrip()
    return cmd


def fenced_commands(text: str, program: str) -> list[str]:
    """Commands starting with `program` in recommended (non-counter-example) bash segments."""
    out = []
    for is_bad, body in bash_segments(text):
        if is_bad:
            continue
        joined = re.sub(r"\\\n\s*", " ", body)
        for raw in joined.splitlines():
            line = _strip_comment(raw)
            if not line or line.lstrip().startswith("#"):
                continue
            cmd = _from_program(line, program)
            if cmd:
                out.append(cmd)
    return out


def inline_commands(text: str, program: str) -> list[str]:
    """Commands starting with `program` written as inline code outside fences.

    Table cells escape a pipe as `\\|`; that is undone so `... \\| tee old.txt` runs as the
    pipeline the reader would type.
    """
    prose, fenced = [], False
    for line in text.splitlines():
        if re.match(r"^\s*(> ?)?```", line):
            fenced = not fenced
            continue
        if not fenced:
            prose.append(line)
    spans = re.findall(r"`([^`\n]+)`", "\n".join(prose))
    return [s.replace("\\|", "|") for s in spans if re.match(rf"{re.escape(program)}\s", s)]


def go_fence_after_marker(text: str, marker: str) -> str:
    """The ```go block that immediately follows `<!-- probe: marker -->`."""
    m = re.search(rf"<!-- probe: {re.escape(marker)} -->\s*```go\n(.*?)```", text, re.DOTALL)
    assert m, f"probe block {marker!r} not found"
    return m.group(1)


def go_env(root: Path, **overrides: str) -> dict:
    """Hermetic go env. GOCACHE must be redirected: the default (~/Library/Caches/go-build)
    is not writable under sandboxed runs and the suite failed with
    `failed to trim cache: ... operation not permitted`. GOROOT is dropped because an
    inherited one from another toolchain breaks every build."""
    import os

    env = dict(os.environ)
    env.pop("GOROOT", None)
    env["GOTOOLCHAIN"] = "local"
    env["GOFLAGS"] = "-count=1"
    env["GOCACHE"] = str(root / ".gocache")
    env["GOMODCACHE"] = str(root / ".gomod")
    env["GOPATH"] = str(root / ".gopath")
    env["GOPROXY"] = "off"
    env.update(overrides)
    return env
