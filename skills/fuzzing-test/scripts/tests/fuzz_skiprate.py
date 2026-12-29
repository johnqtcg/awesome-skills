"""What a fuzz run really did, for the template tests and the behavioural eval: how many
generated inputs it ran, and how many inputs the harness skipped.

Go's fuzzer never reports how many inputs a harness skipped: the status line counts
executions, and `-v` lists only skipped seeds. Scorecard S3 ("skip rate <50%") was therefore
graded by estimate, and Template D shipped a decode-and-skip harness that skipped ~99% of its
inputs for months.

The instrumentation is NOT written here. It is extracted from `references/advanced-tuning.md`
§Skip Rate Monitoring, so the recipe a reader copies is the recipe these tests run, and an
edit that breaks it breaks the tests.

Loaded by file path (not `import`), because pytest's importlib mode does not put this
directory on sys.path.
"""
from __future__ import annotations

import re
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[2]
TUNING_REF = SKILL_DIR / "references" / "advanced-tuning.md"

# S3's bar, as SKILL.md states it.
S3_MAX_SKIP_RATE = 0.5

# go's status line. The "new interesting" half is missing on platforms where go fuzzes
# without coverage instrumentation.
_STATUS_LINE = re.compile(r"^fuzz: elapsed: \S+, execs: (\d+) \([^)]*\)"
                          r"(?:, new interesting: (\d+) \(total: (\d+)\))?", re.M)

_FUZZ_BODY = re.compile(r"(f\.Fuzz\(func\(\s*(\w+)\s+\*testing\.T\b[^)]*\)\s*\{[ \t]*\n)")


def fuzzed_inputs(output: str) -> int:
    """How many inputs the fuzzer itself generated and ran, read from go's last status line.

    `go test -fuzz` exits 0 and prints PASS when it fuzzed nothing, so the exit status cannot
    answer this. Seeds and cached inputs are replayed first and count as execs; there are
    `total - new interesting` of them. No status line means nothing was fuzzed."""
    lines = _STATUS_LINE.findall(output)
    if not lines:
        return 0
    execs, interesting, total = (int(n or 0) for n in lines[-1])
    return max(0, execs - (total - interesting))


def _section() -> str:
    text = TUNING_REF.read_text(encoding="utf-8")
    if "### Skip Rate Monitoring" not in text:
        raise AssertionError("advanced-tuning.md lost §Skip Rate Monitoring")
    return text.split("### Skip Rate Monitoring", 1)[1].split("\n## ", 1)[0]


def helper_source(package: str) -> str:
    """The documented `skiprate_test.go`, with its package clause set to `package`."""
    blocks = [b for b in re.findall(r"```go\n(.*?)```", _section(), re.S)
              if "func countSkip" in b]
    if len(blocks) != 1:
        raise AssertionError(f"expected one countSkip block in §Skip Rate Monitoring, "
                             f"found {len(blocks)}")
    src, n = re.subn(r"(?m)^package \w+$", f"package {package}", blocks[0], count=1)
    if n != 1:
        raise AssertionError("the documented helper has no package clause")
    return src


def measure_command(target: str, fuzztime: str) -> str:
    """The documented bash block, aimed at `target` for `fuzztime`."""
    blocks = [b for b in re.findall(r"```bash\n(.*?)```", _section(), re.S)
              if "SKIPRATE_DIR" in b]
    if len(blocks) != 1:
        raise AssertionError(f"expected one SKIPRATE_DIR command block, found {len(blocks)}")
    cmd = blocks[0]
    for old, new in (("^FuzzXxx$", f"^{target}$"), ("-fuzztime=20s", f"-fuzztime={fuzztime}")):
        if cmd.count(old) != 1:
            raise AssertionError(f"documented command no longer contains {old!r} exactly once")
        cmd = cmd.replace(old, new)
    return cmd


def instrument(harness: str) -> str:
    """Make `defer countSkip(t)` the first statement of every f.Fuzz body, as the doc says."""
    out, n = _FUZZ_BODY.subn(lambda m: f"{m.group(1)}\tdefer countSkip({m.group(2)})\n", harness)
    if n == 0:
        raise ValueError("no f.Fuzz body to instrument")
    return out


def read_totals(directory: Path) -> tuple[int, int]:
    """(inputs, skipped), summed over the per-worker files the helper writes."""
    runs = skips = 0
    for f in Path(directory).iterdir():
        r, s = f.read_text(encoding="utf-8").split()
        runs += int(r)
        skips += int(s)
    return runs, skips


def parse_reported_rate(stdout: str):
    """(rate, inputs) from the documented awk line, or None if it printed nothing usable."""
    m = re.search(r"skip rate ([\d.]+)% of (\d+) inputs", stdout)
    return (float(m.group(1)) / 100, int(m.group(2))) if m else None
