"""Execute the commands the references tell an analyst to copy.

The golden tests only check that a phrase is written down, and nothing ran the jq /
awk / grep / rg / sed recipes. The 2026-12-05 review ran them on real output and found
them returning nothing, the wrong lines, or an error:

- `awk '$2=="ERROR"'` labelled "slog text format" printed 0 lines, because slog writes
  `level=ERROR`;
- the Go-panic block extractors stopped at the blank line after `panic:`, which loses
  the stack, and the rg variant used look-ahead, which ripgrep rejects without PCRE2;
- a jq string comparison on timestamps missed every event whose slog timestamp carried
  a `+09:00` offset;
- a "15-minute" bucket was hourly, and `\\b` in `sed -E` is a no-op on macOS;
- the syslog filter matched only the kernel facility, and the logfmt-to-JSON one-liner
  emitted invalid JSON.

Each recipe below is bound to its documentation by a `<!-- recipe: NAME -->` marker on
the line before its fenced block. The test runs the block AS WRITTEN with bash, in a
temporary directory that holds the fixture under the file name the recipe uses, and
judges the output. Editing a recipe without keeping it working fails here.

The fixtures are real output: the Go panic was produced by go1.26.1 with
GOTRACEBACK=all and the Python traceback by CPython. Only their file paths were
replaced.

Two more classes are checked statically, because the tool needs a server
(`kubectl`, `logcli`, Loki, Elasticsearch):

- every `kubectl logs` with a label selector pins `--tail` (the default is 10 lines
  per container when a selector is given -- kubectl 1.33 `logs --help`);
- every `logcli query` pins `--limit` (default 30 lines);
- every LogQL metric query that parses with `| json` filters `__error__` (Loki fails
  the whole metric query on a parse error);
- every Elasticsearch `term` query targets a `.keyword` field (an analysed `text`
  field does not match the exact term).
"""

from __future__ import annotations

import json
import math
import os
import pathlib
import re
import shutil
import subprocess
import tempfile

import pytest

SKILL_DIR = pathlib.Path(__file__).resolve().parents[2]
REFS = SKILL_DIR / "references"
DOCS = [SKILL_DIR / "SKILL.md", *sorted(REFS.glob("*.md"))]

MARKER = re.compile(
    r"^[ \t]*<!-- recipe: ([a-z0-9-]+) -->\n[ \t]*```(?:bash|sh)\n(.*?)\n[ \t]*```",
    re.S | re.M,
)


def _recipes() -> dict[str, list[tuple[str, str]]]:
    found: dict[str, list[tuple[str, str]]] = {}
    for doc in DOCS:
        for m in MARKER.finditer(doc.read_text(encoding="utf-8")):
            found.setdefault(m.group(1), []).append((doc.name, m.group(2)))
    return found


RECIPES = _recipes()

# Every marker must be one of these, and every one of these must be marked. A fixed
# list rather than "names the tests happened to touch" keeps the check independent
# of test order and of `-k` selection.
EXECUTED = {
    "slog-text-errors", "slog-text-top-msgs", "go-panic-awk", "go-panic-rg",
    "python-traceback", "syslog-severity", "logfmt-to-json", "utc-window",
    "bucket-15min", "strip-ids", "logcli-jq", "user-window",
    "session-groups",
}

needs_jq = pytest.mark.skipif(shutil.which("jq") is None, reason="jq is not installed")
needs_rg = pytest.mark.skipif(shutil.which("rg") is None, reason="ripgrep is not installed")


def run_recipe(name: str, files: dict[str, str], *, shims: dict[str, str] | None = None
               ) -> list[tuple[str, str, pathlib.Path]]:
    """Run every block marked NAME; return (doc, stdout, workdir-snapshot) per block."""
    assert name in EXECUTED, f"add {name!r} to EXECUTED"
    blocks = RECIPES.get(name)
    assert blocks, f"no block is marked <!-- recipe: {name} -->"
    results = []
    for doc, code in blocks:
        with tempfile.TemporaryDirectory() as tmp:
            d = pathlib.Path(tmp)
            for fn, content in files.items():
                (d / fn).write_text(content, encoding="utf-8")
            env = {**os.environ, "LC_ALL": "C"}
            if shims:
                bin_dir = d / "_bin"
                bin_dir.mkdir()
                for tool, script in shims.items():
                    p = bin_dir / tool
                    p.write_text(script, encoding="utf-8")
                    p.chmod(0o755)
                env["PATH"] = f"{bin_dir}{os.pathsep}{env['PATH']}"
            proc = subprocess.run(["bash", "-c", "set -o pipefail\n" + code], cwd=d,
                                  env=env, capture_output=True, text=True, timeout=60)
            assert proc.returncode == 0, \
                f"{doc}: recipe {name!r} exited {proc.returncode}\n{proc.stderr}"
            snapshot = {p.name: p.read_text(encoding="utf-8") for p in d.iterdir() if p.is_file()}
            results.append((doc, proc.stdout, snapshot))
    return results


# ── fixtures ──────────────────────────────────────────────────────────

GO_PANIC_BLOCK = """\
panic: assignment to entry in nil map

goroutine 1 [running]:
main.(*cache).put(...)
\t/app/cmd/worker/main.go:11
main.main()
\t/app/cmd/worker/main.go:19 +0x198

goroutine 19 [select (no cases)]:
main.main.func1()
\t/app/cmd/worker/main.go:16 +0x1c
created by main.main in goroutine 1
\t/app/cmd/worker/main.go:16 +0x16c
"""
GO_PANIC_LOG = (
    '{"time":"2026-04-28T08:14:00.120Z","level":"INFO","msg":"worker started"}\n'
    + GO_PANIC_BLOCK
    # Directly after the block: ends with ")" like a function frame, but has a space
    # before its first "(". A rule that keeps every line ending in ")" swallows it.
    + "2026-04-28T08:14:03Z ERROR supervisor restarting worker (attempt 1)\n"
    + '{"time":"2026-04-28T08:14:03.002Z","level":"INFO","msg":"worker started","restart":1}\n'
)

PY_TRACEBACK = """\
Traceback (most recent call last):
  File "<stdin>", line 6, in <module>
  File "<stdin>", line 5, in fetch
requests.exceptions.ConnectionError: HTTPSConnectionPool(host='api.example.com', port=443): Max retries exceeded
"""
PY_LOG = ("2026-04-28T08:14:00Z INFO request start\n" + PY_TRACEBACK
          + "2026-04-28T08:14:01Z INFO next request ok\n2026-04-28T08:14:02Z INFO another\n")

SLOG_TEXT = """\
time=2026-04-28T17:14:00.120+09:00 level=INFO msg="saw level=ERROR upstream"
time=2026-04-28T17:14:01.000+09:00 level=ERROR msg="db timeout" user_id=7
time=2026-04-28T17:14:02.000+09:00 level=ERROR msg="db timeout" user_id=9
time=2026-04-28T17:14:03.000+09:00 level=WARN msg="slow query"
time=2026-04-28T17:14:04.000+09:00 level=ERROR msg=cancelled
"""

# slog's JSONHandler writes local time with its offset unless TZ=UTC.
SLOG_JSON_OFFSETS = "\n".join(json.dumps(o, separators=(",", ":")) for o in [
    {"time": "2026-04-28T16:59:59.900+09:00", "level": "ERROR", "msg": "before"},
    {"time": "2026-04-28T17:14:00.120+09:00", "level": "ERROR", "msg": "in (offset)"},
    {"time": "2026-04-28T08:30:00Z", "level": "ERROR", "msg": "in (Z)"},
    {"time": "2026-04-28T03:59:00-05:00", "level": "ERROR", "msg": "in (negative offset)"},
    {"time": "2026-04-28T09:00:00.5Z", "level": "ERROR", "msg": "after (fractional at bound)"},
    {"time": "2026-04-28T18:00:00+09:00", "level": "ERROR", "msg": "after"},
]) + "\n"

# Around 08:14:00Z. The recipe once had a lower bound only, and that one at 08:14:00.
USER_WINDOW = "\n".join(json.dumps(o) for o in [
    {"time": "2026-04-28T08:13:54.900Z", "user_id": "user_42", "msg": "5.1 s before"},
    {"time": "2026-04-28T08:13:55Z", "user_id": "user_42", "msg": "in (5 s before)"},
    {"time": "2026-04-28T17:14:02+09:00", "user_id": "user_42", "msg": "in (offset)"},
    {"time": "2026-04-28T08:14:03Z", "user_id": "user_7", "msg": "another user"},
    {"time": "2026-04-28T08:14:04.900Z", "user_id": "user_42", "msg": "in (4.9 s after)"},
    {"time": "2026-04-28T08:14:05Z", "user_id": "user_42", "msg": "5 s after"},
    {"time": "2026-04-28T13:14:00Z", "user_id": "user_42", "msg": "5 h after"},
]) + "\n"

SYSLOG = """\
<3>1 2026-04-28T08:14:00Z h kernel - - - kern.err
<11>1 2026-04-28T08:14:01Z h app 1 - - user.err
<12>1 2026-04-28T08:14:02Z h app 1 - - user.warning
<14>1 2026-04-28T08:14:03Z h app 1 - - user.info
<27>1 2026-04-28T08:14:04Z h d 1 - - daemon.err
<30>1 2026-04-28T08:14:05Z h d 1 - - daemon.info
<131>1 2026-04-28T08:14:06Z h a 1 - - local0.err
Apr 28 08:14:07 h app[1]: no priority byte
"""

LOGFMT = """\
time="2026-04-28T08:14:00Z" level=error msg="db timeout after 3s" svc=order attempt=2
time="2026-04-28T08:14:01Z" level=info msg="quoted \\"inner\\" ok" svc=order
"""

BUCKETS = "\n".join(json.dumps(o) for o in [
    {"time": "2026-04-28T08:01:00Z", "level": "ERROR"},
    {"time": "2026-04-28T08:14:59Z", "level": "ERROR"},
    {"time": "2026-04-28T08:15:00Z", "level": "ERROR"},
    {"time": "2026-04-28T08:47:10Z", "level": "ERROR"},
    {"time": "2026-04-28T09:05:00Z", "level": "INFO"},
]) + "\n"

IDS = "\n".join(json.dumps(o) for o in [
    {"level": "ERROR", "msg": "failed to fetch order order-9183754 for user user_42 "
                              "id 123456789 req 4bf92f35-77b3-4da6-a3ce-929d0e0e4736"},
    {"level": "ERROR", "msg": "failed to fetch order order-2987183 for user user_19 "
                              "id 987654321 req 00f067aa-0ba9-4cde-8a1b-1c2d3e4f5a6b"},
    {"level": "ERROR", "msg": "list users failed"},
]) + "\n"

# `logcli query --output=jsonl` emits {"timestamp","line","labels"} per entry; the log
# body is the STRING in `line` (pkg/logcli/output/jsonl.go).
LOGCLI_JSONL = "\n".join(json.dumps(o) for o in [
    {"timestamp": "2026-04-28T08:14:00Z", "labels": {"app": "checkout-svc"},
     "line": json.dumps({"level": "ERROR", "path": "/v1/checkout", "msg": "pay failed"})},
    {"timestamp": "2026-04-28T08:14:01Z", "labels": {"app": "checkout-svc"},
     "line": json.dumps({"level": "ERROR", "path": "/v1/cart", "msg": "cart failed"})},
    {"timestamp": "2026-04-28T08:14:02Z", "labels": {"app": "checkout-svc"},
     "line": "panic: runtime error: index out of range [3] with length 3"},
]) + "\n"


SESSIONS = """\
{"level":"ERROR","request_id":"r1","session_id":"secret-a"}
{"level":"INFO","request_id":"r2","session_id":"secret-b"}
{"level":"ERROR","request_id":"r3","session_id":"secret-a"}
{"level":"ERROR","request_id":"r4","session_id":null}
{"level":"ERROR","request_id":"r5"}
"""


def _counts(stdout: str) -> dict[str, int]:
    out = {}
    for line in stdout.splitlines():
        n, _, rest = line.strip().partition(" ")
        out[rest.strip()] = int(n)
    return out


# ── recipe execution ──────────────────────────────────────────────────

class TestRecipesRun:

    def test_slog_text_errors(self):
        for doc, out, _ in run_recipe("slog-text-errors", {"app.log": SLOG_TEXT}):
            got = out.splitlines()
            assert len(got) == 3, f"{doc}: expected the 3 ERROR lines, got {got}"
            assert all(" level=ERROR " in g for g in got)
            assert not any("saw level=ERROR" in g for g in got), \
                f"{doc}: matched level=ERROR inside a quoted msg"

    def test_slog_text_top_messages(self):
        for doc, out, _ in run_recipe("slog-text-top-msgs", {"app.log": SLOG_TEXT}):
            assert _counts(out) == {'msg="db timeout"': 2, "msg=cancelled": 1}, f"{doc}: {out}"

    def test_go_panic_block_awk(self):
        for doc, out, _ in run_recipe("go-panic-awk", {"app.log": GO_PANIC_LOG}):
            assert out == GO_PANIC_BLOCK, f"{doc}: block not extracted whole:\n{out}"

    @needs_rg
    def test_go_panic_block_rg(self):
        for doc, out, _ in run_recipe("go-panic-rg", {"app.log": GO_PANIC_LOG}):
            assert out == GO_PANIC_BLOCK, f"{doc}: block not extracted whole:\n{out}"

    def test_python_traceback_block(self):
        for doc, out, _ in run_recipe("python-traceback", {"app.log": PY_LOG}):
            assert out == PY_TRACEBACK, f"{doc}: traceback block wrong:\n{out}"

    @needs_jq
    def test_syslog_severity_uses_pri_mod_8(self):
        for doc, out, _ in run_recipe("syslog-severity", {"syslog": SYSLOG}):
            pris = [re.match(r"<(\d+)>", l).group(1) for l in out.splitlines()]
            assert pris == ["3", "11", "27", "131"], \
                f"{doc}: severity emerg..err for every facility, got PRI {pris}"

    @needs_jq
    def test_logfmt_to_json_is_valid_json(self):
        for doc, out, _ in run_recipe("logfmt-to-json", {"app.log": LOGFMT}):
            rows = [json.loads(l) for l in out.splitlines()]
            assert rows[0] == {"time": "2026-04-28T08:14:00Z", "level": "error",
                               "msg": "db timeout after 3s", "svc": "order",
                               "attempt": "2"}, f"{doc}: {rows[0]}"
            assert rows[1]["msg"] == 'quoted "inner" ok'

    @needs_jq
    def test_utc_window_handles_offsets(self):
        for doc, out, _ in run_recipe("utc-window", {"app.log": SLOG_JSON_OFFSETS}):
            msgs = [json.loads(l)["msg"] for l in out.splitlines()]
            assert msgs == ["in (offset)", "in (Z)", "in (negative offset)"], f"{doc}: {msgs}"

    @needs_jq
    def test_user_window_has_both_bounds(self):
        for doc, out, _ in run_recipe("user-window", {"app.log": USER_WINDOW}):
            msgs = [json.loads(l)["msg"] for l in out.splitlines()]
            assert msgs == ["in (5 s before)", "in (offset)", "in (4.9 s after)"], f"{doc}: {msgs}"

    @needs_jq
    def test_session_groups_do_not_print_the_session(self):
        for doc, out, _ in run_recipe("session-groups", {"app.log": SESSIONS}):
            assert "secret" not in out, f"{doc}: a session ID was printed:\n{out}"
            assert [json.loads(l) for l in out.splitlines()] == [
                {"group": 0, "errors": 2, "request_ids": ["r1", "r3"]},
                {"group": 1, "errors": 0, "request_ids": ["r2"]}], f"{doc}: {out}"

    @needs_jq
    def test_15_minute_bucket(self):
        for doc, out, _ in run_recipe("bucket-15min", {"app.log": BUCKETS}):
            assert _counts(out) == {"2026-04-28T08:00": 2, "2026-04-28T08:15": 1,
                                    "2026-04-28T08:45": 1}, f"{doc}: {out}"

    @needs_jq
    def test_strip_identifiers_before_counting(self):
        for doc, out, _ in run_recipe("strip-ids", {"app.log": IDS}):
            assert _counts(out) == {
                "failed to fetch order order_<ID> for user user_<ID> id <NUM> req <UUID>": 2,
                "list users failed": 1}, f"{doc}: {out}"

    @needs_jq
    def test_logcli_pipeline_reads_the_line_field(self):
        shim = '#!/bin/sh\nprintf "%s\\n" "$@" > logcli.args\ncat logcli.jsonl\n'
        for doc, out, snap in run_recipe("logcli-jq", {"logcli.jsonl": LOGCLI_JSONL},
                                         shims={"logcli": shim}):
            rows = [json.loads(l) for l in out.splitlines()]
            assert [r["msg"] for r in rows] == ["pay failed"], f"{doc}: {out}"
            assert any(a.startswith("--limit") for a in snap["logcli.args"].splitlines()), \
                f"{doc}: logcli returns 30 lines unless --limit is set"

    def test_markers_and_tests_agree(self):
        """An unmarked recipe is never run; a marker with no test is never judged."""
        assert set(RECIPES) == EXECUTED, (
            f"marked but not executed: {set(RECIPES) - EXECUTED}; "
            f"executed but not marked: {EXECUTED - set(RECIPES)}")


# ── classes of command that need a server: checked statically ─────────

def _all_lines():
    for doc in DOCS:
        text = doc.read_text(encoding="utf-8").replace("\\\n", " ")  # join continuations
        for n, line in enumerate(text.splitlines(), 1):
            yield doc.name, n, line


class TestServerCommandsPinTheirLimits:

    def test_kubectl_selector_pins_tail(self):
        hits = [(d, n, l) for d, n, l in _all_lines()
                if "kubectl logs" in l and re.search(r"\s(-l|--selector)[\s=]", l)]
        assert len(hits) >= 2, "expected the selector recipes; is the scope too narrow?"
        bad = [(d, n) for d, n, l in hits if "--tail=" not in l]
        assert not bad, f"kubectl logs -l defaults to --tail=10 per container: {bad}"

    def test_logcli_pins_limit(self):
        hits = [(d, n, l) for d, n, l in _all_lines() if re.search(r"\blogcli query\b", l)]
        assert hits, "expected at least one logcli recipe"
        bad = [(d, n) for d, n, l in hits if "--limit" not in l]
        assert not bad, f"logcli query returns 30 lines by default: {bad}"

    def test_logql_metric_query_filters_parse_errors(self):
        hits = [(d, n, l) for d, n, l in _all_lines()
                if "| json" in l and re.search(r"\[\d+[smh]\]", l)]
        assert len(hits) >= 2, "expected the LogQL rate / ratio queries"
        bad = [(d, n, l.strip()) for d, n, l in hits if "__error__" not in l]
        assert not bad, f"one non-JSON line fails the whole metric query: {bad}"

    def test_es_term_targets_keyword_fields(self):
        text = (REFS / "log-aggregator-queries.md").read_text(encoding="utf-8")
        fields = re.findall(r'"term"\s*:\s*\{\s*"([^"]+)"', text)
        assert len(fields) >= 2, "expected the Query DSL term filters"
        bad = [f for f in fields if not f.endswith(".keyword")]
        assert not bad, f"term on an analysed text field matches nothing: {bad}"


# ── worked numbers are recomputed, not trusted ───────────────────────

class TestWorkedNumbers:
    STATS = (REFS / "log-statistical-methods.md").read_text(encoding="utf-8")

    def test_rate_times_volume(self):
        """It said 0.0001% of 50 M/hour is 5000/hour; it is 50."""
        found = re.findall(r"([\d.]+)% error rate in a service handling (\d+) M "
                           r"requests/hour is \*\*([\d,]+) errors/hour\*\*", self.STATS)
        assert found, "the base-rate worked example is gone; update this test"
        for pct, millions, count in found:
            want = float(pct) / 100 * int(millions) * 1_000_000
            assert math.isclose(want, int(count.replace(",", ""))), \
                f"{pct}% of {millions} M is {want:g}, not {count}"

    def test_confidence_interval_examples(self):
        found = re.findall(r"(\d+) errors? in (\d+) requests → `([\d.]+) ± ([\d.]+)`",
                           self.STATS)
        assert len(found) >= 2, "the CI worked examples are gone; update this test"
        for k, n, p_txt, hw_txt in found:
            p = int(k) / int(n)
            hw = 2 * math.sqrt(p * (1 - p) / int(n))
            assert math.isclose(float(p_txt), p, abs_tol=5e-4)
            assert math.isclose(float(hw_txt), hw, abs_tol=5e-4), \
                f"{k}/{n}: half-width {hw:.4f}, doc says {hw_txt}"


# ── the references must not contradict SKILL.md or themselves ────────

class TestDocsAgree:
    SKILL = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    CHEAT = (REFS / "log-format-cheatsheet.md").read_text(encoding="utf-8")

    def test_unknown_format_degrades_as_gate_1_says(self):
        gate1 = "field-level claims withheld"
        assert gate1 in self.SKILL, "Gate 1's DEGRADE wording changed; update this test"
        sec = self.CHEAT.split("## When Format Detection Fails", 1)[1]
        assert gate1 in sec, "cheatsheet must apply Gate 1's DEGRADE, not its own rule"
        assert not re.search(r"\band stop\b|analysis paused", sec), \
            "cheatsheet tells the analyst to stop; Gate 1 is DEGRADE, not BLOCK"

    def test_pointers_to_a_report_field_name_a_real_one(self):
        """Three references sent the reader to `Execution Status: Coverage`; the output
        format has that field under Window & Source."""
        output = self.SKILL.split("## Output Format", 1)[1]
        fields = {section: re.findall(r"^- `([A-Z][^:`]*)", body, re.M)
                  for section, body in re.findall(r"^### (.+?)\n(.*?)(?=^##)", output, re.M | re.S)}
        files = [*DOCS, *sorted((SKILL_DIR / "scripts/tests/golden").glob("*.json"))]
        pointers = [(f.name, section, field) for f in files for section, field in re.findall(
            r"(Execution Status|Window & Source)(?::| →) ([A-Z]\w+)", f.read_text(encoding="utf-8"))]
        assert len(pointers) >= 5, f"the pattern no longer finds the pointers: {pointers}"
        bad = [p for p in pointers if not any(f.startswith(p[2]) for f in fields[p[1]])]
        assert not bad, f"SKILL.md lists no such field in that section: {bad}"

    def test_coverage_has_the_two_values_of_the_output_format(self):
        allowed = set(re.search(r"^- `Coverage: (\w+) \| (\w+) —", self.SKILL, re.M).groups())
        values = [(p.name, v) for p in DOCS
                  for v in re.findall(r"`Coverage: (\w+)", p.read_text(encoding="utf-8"))]
        assert len(values) >= 4, f"the pattern no longer finds the values: {values}"
        assert not [v for v in values if v[1] not in allowed], f"allowed: {allowed}, found: {values}"

    def test_zap_detection_cue_matches_the_zap_schema(self):
        """zap's production encoder writes `ts` as an epoch float (EpochTimeEncoder,
        zap v1.28 config.go); the cue showed an ISO string, contradicting its own
        parsing recipe further down the same file."""
        rows = [l for l in self.CHEAT.splitlines() if l.startswith("|") and "zap" in l]
        assert rows, "zap detection row is gone"
        assert all(re.search(r'"ts":\d', r) for r in rows), rows
