"""What the copyable examples DO, checked against the skill's own rules and against k6.

Every layer that existed before this file checks whether an example is valid:
imports present, `k6 inspect` accepts it, a filtered threshold has a guard. All
of them passed while three examples contradicted the skill itself:

* SKILL.md AE-4's "RIGHT" fix put the user id into the URL with no `tags.name`,
  which is §11.5's OOM cause #4 — measured: 365 distinct `name` series in 400
  requests on k6 v1.3.0.
* The canonical §1 skeleton, AE-1 and §9 gave p99 verdicts from closed-model
  executors (`ramping-vus`), whose latency is biased low when the service stalls
  (coordinated omission) — the reason `outputexample/` had already been moved
  off `ramping-vus`.
* §11.1 said the VU floor "cannot be optimized in script". Measured on k6 v1.3.0,
  300 VUs: 0.29 MB/VU with a SharedArray, 15.45 MB/VU when each VU parsed its
  own copy of the same 1.3 MB JSON in init context.

The k6 fact tests pin the behaviour each rule rests on, so a k6 release that
changes it shows up here instead of in a user's OOM.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[2]
SKILL_MD = SKILL_DIR / "SKILL.md"
K6_PATTERNS = SKILL_DIR / "references" / "k6-patterns.md"
VEGETA = SKILL_DIR / "references" / "vegeta-patterns.md"
ANALYSIS = SKILL_DIR / "references" / "analysis-guide.md"
K6 = shutil.which("k6")

JS_DOCS = (SKILL_MD, K6_PATTERNS)
ARRIVAL_RATE = {"constant-arrival-rate", "ramping-arrival-rate"}


def fenced_blocks(text: str, langs: set) -> list[str]:
    """Bodies of fenced blocks whose info string is in `langs` ('' = unlabelled).

    Parsed line by line, pairing each opening fence with its own closer. The
    regex ```(?:javascript|js)?\\n(.*?)``` that this replaces treats the CLOSING
    fence of a ```bash/```yaml block as an opener: in k6-patterns.md every block
    after §10 was misaligned, so §11's prose was checked as code and §11's code
    was checked by nothing."""
    blocks, body, lang = [], None, None
    for line in text.splitlines():
        if line.startswith("```"):
            if body is None:
                lang, body = line[3:].strip(), []
            else:
                if lang in langs:
                    blocks.append("\n".join(body) + "\n")
                body = None
        elif body is not None:
            body.append(line)
    return blocks


def js_blocks() -> list[tuple[str, str]]:
    out = []
    for path in JS_DOCS:
        for i, block in enumerate(fenced_blocks(path.read_text(encoding="utf-8"),
                                                {"", "javascript", "js"})):
            out.append((f"{path.name} block {i}", block))
    return out


def _balanced(text: str, start: int, open_ch: str, close_ch: str) -> str:
    """text[start] is `open_ch`; return through its matching `close_ch`, skipping
    string literals and // comments (a `'` in a comment must not open a string)."""
    depth, i, quote = 0, start, None
    while i < len(text):
        c = text[i]
        if quote:
            if c == "\\":
                i += 2
                continue
            if c == quote:
                quote = None
        elif text.startswith("//", i):
            nl = text.find("\n", i)
            i = len(text) if nl < 0 else nl
            continue
        elif c in "'\"`":
            quote = c
        elif c == open_ch:
            depth += 1
        elif c == close_ch:
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
        i += 1
    return text[start:]


def _k6_env() -> dict:
    return dict(os.environ, K6_NO_USAGE_REPORT="true")  # k6 otherwise phones stats.grafana.org


# ---------------------------------------------------------------------------
# Dynamic URLs must collapse into one series via tags.name
# ---------------------------------------------------------------------------

HTTP_CALL_RE = re.compile(r"\bhttp\.(?:get|post|put|patch|del|head|options)\(\s*`([^`]*)`")
NAME_TAG_RE = re.compile(r"\btags\s*:\s*\{[^}]*\bname\s*:")


def has_dynamic_path(url: str) -> bool:
    """`${BASE_URL}/orders` is a fixed endpoint; `/users/${id}` is one series per id."""
    path = re.sub(r"^\$\{[^}]*\}", "", url)
    path = re.sub(r"^https?://[^/]*", "", path)
    return "${" in path


class DynamicUrlNameTagTests(unittest.TestCase):
    def test_every_dynamic_path_call_sets_a_name_tag(self) -> None:
        """k6 tags every sample with `name`, which defaults to the full URL, so
        `/users/${id}` makes one series per id — k6-patterns.md §11.5."""
        seen, problems = 0, []
        for where, block in js_blocks():
            for m in HTTP_CALL_RE.finditer(block):
                if not has_dynamic_path(m.group(1)):
                    continue
                seen += 1
                call = _balanced(block, block.index("(", m.start()), "(", ")")
                if not NAME_TAG_RE.search(call):
                    problems.append(f"{where}: `{m.group(1)}` has no tags.name — "
                                    f"one metric series per distinct URL")
        self.assertGreaterEqual(seen, 3, "dynamic-URL examples disappeared — rule inert")
        self.assertEqual([], problems)

    def test_the_predicate_tells_base_urls_from_dynamic_paths(self) -> None:
        self.assertFalse(has_dynamic_path("${BASE_URL}/transactions/credit"))
        self.assertFalse(has_dynamic_path("http://api/orders"))
        self.assertTrue(has_dynamic_path("http://api/users/${user.id}"))
        self.assertTrue(has_dynamic_path("${BASE_URL}/accounts/customer/${cid}"))

    @unittest.skipUnless(K6, "k6 not installed")
    def test_k6_creates_one_series_per_url_without_a_name_tag(self) -> None:
        """Pins the k6 behaviour the rule exists for. A request to an unresolvable
        host still emits a tagged sample, so no server (and no bind) is needed."""
        def distinct_names(params: str) -> int:
            source = (
                "import http from 'k6/http';\n"
                "export const options = { scenarios: { t: { executor: 'shared-iterations',"
                " vus: 4, iterations: 150, maxDuration: '30s' } } };\n"
                "export default function () {\n"
                "  const id = Math.floor(Math.random() * 100000) + 1;\n"
                f"  http.get(`http://loadtest-fixture.invalid/users/${{id}}`, {{ timeout: '1s'{params} }});\n"
                "}\n")
            with tempfile.TemporaryDirectory() as tmp:
                script, out = Path(tmp) / "s.js", Path(tmp) / "out.json"
                script.write_text(source)
                subprocess.run(["k6", "run", "--quiet", f"--out=json={out}", str(script)],
                               capture_output=True, text=True, env=_k6_env(), timeout=120)
                names = set()
                for line in out.read_text().splitlines():
                    d = json.loads(line)
                    if d.get("type") == "Point" and d.get("metric") == "http_req_duration":
                        names.add(d["data"]["tags"].get("name"))
                return len(names)

        self.assertGreater(distinct_names(""), 100, "k6 no longer tags each URL separately")
        self.assertEqual(1, distinct_names(", tags: { name: 'GET /users/:id' }"))


# ---------------------------------------------------------------------------
# VU memory is set by the script, not a constant
# ---------------------------------------------------------------------------

_MEASURE = (
    "import os, resource, subprocess, sys\n"
    "r = subprocess.run(sys.argv[1:], capture_output=True, text=True,\n"
    "                   env=dict(os.environ, K6_NO_USAGE_REPORT='true'))\n"
    "rss = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss\n"
    "rss = rss if sys.platform == 'darwin' else rss * 1024   # bytes on macOS, KiB on Linux\n"
    "print(r.returncode, rss)\n")


@unittest.skipUnless(K6, "k6 not installed")
class VuMemoryIsScriptControlledTests(unittest.TestCase):
    """k6-patterns.md §11.1 once said the VU floor "cannot be optimized in script"
    and SKILL.md used `maxVUs × 3 MB` as a constant. Each VU runs the init
    context, so data loaded there is multiplied by the VU count unless it lives
    in a SharedArray. Peak RSS is read with getrusage in a fresh interpreter per
    run: `/usr/bin/time -l` needs sysctl, which Claude Code's sandbox denies."""

    VUS = 60

    def _peak_rss(self, tmp: Path, init: str) -> int:
        script = tmp / "s.js"
        script.write_text(
            "import { sleep } from 'k6';\n"
            "import { SharedArray } from 'k6/data';\n"
            f"{init}\n"
            f"export const options = {{ vus: {self.VUS}, duration: '2s' }};\n"
            "export default function () { const u = users[__VU % users.length]; sleep(1); }\n")
        proc = subprocess.run([sys.executable, "-c", _MEASURE, "k6", "run", "--quiet", str(script)],
                              cwd=tmp, capture_output=True, text=True, timeout=180)
        code, rss = proc.stdout.split()
        self.assertEqual("0", code, proc.stdout + proc.stderr)
        return int(rss)

    def test_per_vu_init_data_multiplies_vu_memory(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            (tmp / "users.json").write_text(json.dumps(
                [{"id": i, "name": f"user{i:06d}", "email": f"u{i:06d}@example.com"}
                 for i in range(6000)]))
            shared = self._peak_rss(tmp, "const users = new SharedArray('u', () => "
                                         "JSON.parse(open('./users.json')));")
            per_vu = self._peak_rss(tmp, "const users = JSON.parse(open('./users.json'));")
        mb = 1 << 20
        self.assertGreater(
            per_vu - shared, self.VUS * mb,
            f"per-VU data no longer multiplies memory: shared={shared / mb:.0f} MB, "
            f"per-VU={per_vu / mb:.0f} MB for {self.VUS} VUs — revisit k6-patterns.md §11.1")


class MemoryModelProseTests(unittest.TestCase):
    """Prose-level guards for the corrected memory claims. They pin wording, so
    they catch a revert, not every possible rewrite — the fact test above is
    what keeps the claim true."""

    def test_no_claim_that_the_vu_floor_is_fixed(self) -> None:
        # Whitespace-normalised: the claim was wrapped across a line break
        # ("Cannot be\n  optimized in script"), which a raw substring check misses.
        for path in JS_DOCS:
            flat = re.sub(r"\s+", " ", path.read_text().lower())
            self.assertNotIn("cannot be optimized in script", flat, path.name)

    def test_skill_md_memory_budget_names_per_vu_data(self) -> None:
        text = SKILL_MD.read_text()
        item = text[text.index("18. **Load-generator memory"):text.index("19. **")]
        self.assertIn("SharedArray", item, "item 18 omits per-VU init data as an OOM cause")
        self.assertRegex(item, r"(?i)measure", "item 18 presents the per-VU figure as a constant")

    def test_ae7_presents_the_per_vu_figure_as_measured(self) -> None:
        text = SKILL_MD.read_text()
        ae7 = text[text.index("### AE-7"):text.index("### AE-8")]
        self.assertRegex(ae7, r"(?i)measure")

    def test_skill_md_states_the_open_model_rule(self) -> None:
        self.assertRegex(re.sub(r"\s+", " ", SKILL_MD.read_text()), r"(?i)coordinated omission")


# ---------------------------------------------------------------------------
# A latency verdict needs an open model
# ---------------------------------------------------------------------------

OPTIONS_RE = re.compile(r"export const options\s*=\s*\{")
METRIC_DEF_RE = re.compile(r"^\s*const \w+\s*=\s*new (?:Rate|Trend|Counter|Gauge)\(.*$", re.M)
FILTER_RE = re.compile(r"\{(\w+):([^}]+)\}")


def verdict_options() -> list[tuple[str, str]]:
    """(where, wrapped script) for every `export const options = {...}` that
    declares scenarios — the only place an executor is visible."""
    out = []
    for where, block in js_blocks():
        for m in OPTIONS_RE.finditer(block):
            obj = _balanced(block, m.end() - 1, "{", "}")
            if "scenarios" not in obj:
                continue
            defs = "\n".join(METRIC_DEF_RE.findall(block))
            out.append((where, "import { Counter, Gauge, Rate, Trend } from 'k6/metrics';\n"
                               f"{defs}\nexport const options = {obj};\n"
                               "export default function () {}\n"))
    return out


@unittest.skipUnless(K6, "k6 not installed")
class LatencyVerdictUsesOpenModelTests(unittest.TestCase):
    """In a closed model (`constant-vus`/`ramping-vus`) a VU waits for each
    response before sending the next request, so when the service stalls it
    sends fewer requests — the slow period is under-sampled and p99 reads low
    (coordinated omission). An arrival-rate executor keeps starting iterations
    on schedule, so the stall is measured. Parsed with `k6 inspect`, which
    reports each scenario's executor and tags exactly as k6 will run them."""

    def test_every_percentile_threshold_judges_arrival_rate_scenarios(self) -> None:
        judged, problems = 0, []
        for where, source in verdict_options():
            with tempfile.TemporaryDirectory() as tmp:
                script = Path(tmp) / "o.js"
                script.write_text(source)
                proc = subprocess.run(["k6", "inspect", str(script)], capture_output=True,
                                      text=True, env=_k6_env(), timeout=60)
            self.assertEqual(0, proc.returncode, f"{where}: k6 inspect failed:\n{proc.stderr}")
            opts = json.loads(proc.stdout)
            scenarios = opts.get("scenarios") or {}
            for key, exprs in (opts.get("thresholds") or {}).items():
                if not key.startswith("http_req_duration") or "p(" not in json.dumps(exprs):
                    continue
                f = FILTER_RE.search(key)
                matched = {
                    name: sc for name, sc in scenarios.items()
                    if f is None
                    or (f.group(1) == "scenario" and name == f.group(2))
                    or (sc.get("tags") or {}).get(f.group(1)) == f.group(2)
                }
                for name, sc in matched.items():
                    judged += 1
                    if sc.get("executor") not in ARRIVAL_RATE:
                        problems.append(f"{where}: `{key}` judges scenario `{name}`, which runs "
                                        f"`{sc.get('executor')}` — a closed model under-samples "
                                        f"a stall, so its p99 reads low")
        self.assertGreaterEqual(judged, 4, "latency verdicts on scenarios disappeared — rule inert")
        self.assertEqual([], problems)


# ---------------------------------------------------------------------------
# dropped_iterations does not say who is to blame
# ---------------------------------------------------------------------------

class DroppedIterationsTests(unittest.TestCase):
    """k6 drops an iteration when no VU is free to start it. AE-7 read that as
    "the service can't sustain the rate", the analysis guide as "service is fine,
    test is broken". k6-patterns.md §2 has the causes and the order to check them."""

    def test_every_diagnosis_refers_to_the_list_of_causes(self) -> None:
        skill, guide = (p.read_text(encoding="utf-8") for p in (SKILL_MD, ANALYSIS))
        ae7 = skill[skill.index("### AE-7"):skill.index("### AE-8")]
        for where, text in (
            ("SKILL.md AE-7", "\n".join(fenced_blocks(ae7, {""}))),
            ("analysis-guide.md §3", guide[guide.index("### Tier 3"):guide.index("## 4 ")]),
            ("analysis-guide.md §5", guide[guide.index("### Pattern 5"):guide.index("## 6 ")]),
        ):
            with self.subTest(where):
                self.assertIn("dropped_iterations", text)
                self.assertIn("k6-patterns.md §2", text, "names a culprit without the checks")

    @unittest.skipUnless(K6, "k6 not installed")
    def test_k6_drops_for_a_low_vu_limit_and_for_a_slow_service(self) -> None:
        """Pins the k6 behaviour the list rests on: at 50/s, iterations of 0.1 s need
        5 VUs and iterations of 1 s need 50. They only sleep, so no server is needed."""
        source = (
            "import { sleep } from 'k6';\n"
            "const at50 = (maxVUs, seconds) => ({ executor: 'constant-arrival-rate', rate: 50,\n"
            "  timeUnit: '1s', duration: '2s', gracefulStop: '2s', preAllocatedVUs: maxVUs, maxVUs,\n"
            "  env: { SECONDS: `${seconds}` } });\n"
            "export const options = {\n"
            "  scenarios: { enough: at50(20, 0.1), low_limit: at50(2, 0.1), slow: at50(20, 1) },\n"
            "  thresholds: {\n"
            "    'iterations{scenario:enough}': ['count>0'],\n"
            "    'dropped_iterations{scenario:enough}': ['count==0'],\n"
            "    'dropped_iterations{scenario:low_limit}': ['count>0'],\n"
            "    'iteration_duration{scenario:low_limit}': ['med<200'],\n"
            "    'dropped_iterations{scenario:slow}': ['count>0'],\n"
            "  },\n"
            "};\n"
            "export default function () { sleep(Number(__ENV.SECONDS)); }\n")
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "s.js"
            script.write_text(source)
            proc = subprocess.run(["k6", "run", "--quiet", str(script)], capture_output=True,
                                  text=True, env=_k6_env(), timeout=60)
        self.assertEqual(0, proc.returncode, "k6 drops iterations for other reasons now — "
                         "revisit k6-patterns.md §2:\n" + proc.stdout + proc.stderr)


# ---------------------------------------------------------------------------
# vegeta: a stepped ramp is reported per step
# ---------------------------------------------------------------------------

class VegetaRampTests(unittest.TestCase):
    def test_ramp_loops_report_each_step(self) -> None:
        """Merging every step into one `vegeta report` blends the low-rate and
        high-rate latencies into one distribution — it hides the knee the ramp
        exists to find (SKILL.md §5.3 item 13)."""
        # A stepped run is a loop whose BODY attacks. A loop that only writes a
        # targets file (`for i in …; do echo …; done > targets.txt`) is not one.
        loop_re = re.compile(r"\bfor \w+ in\b[^\n]*;\s*do\n(?P<body>.*?)\ndone(?P<after>[^\n]*)",
                             re.DOTALL)
        ramps = [m for b in fenced_blocks(VEGETA.read_text(), {"bash"})
                 for m in loop_re.finditer(b) if "vegeta attack" in m.group("body")]
        self.assertGreaterEqual(len(ramps), 2, "stepped vegeta loops disappeared — rule inert")
        for m in ramps:
            with self.subTest(loop=m.group(0).splitlines()[0]):
                self.assertNotRegex(m.group("after"), r"\|\s*vegeta report",
                                    "the whole ramp is piped into one report")
                self.assertIn("vegeta report", m.group("body"), "no per-step report inside the loop")

    def test_the_breakpoint_script_stops_at_the_first_missed_slo(self) -> None:
        """Runs the shipped script with a stand-in for vegeta whose results change at
        1000 RPS. Requests that fail fast keep p99 low, so the script that looked at
        p99 alone went on to 5000 RPS and reported no breakpoint."""
        [script] = [b for b in fenced_blocks(VEGETA.read_text(encoding="utf-8"), {"bash"})
                    if "BREAKPOINT" in b]
        if not shutil.which("jq"):
            self.skipTest("jq not installed")
        stand_in = (
            "#!/bin/bash\n"
            'if [ "$1" = attack ]; then cat > /dev/null; echo "$*"; exit; fi\n'
            "read -r args; rate=${args#*-rate=}; rate=${rate%%/*}\n"
            'if [ "$rate" -lt 1000 ]; then P99_MS=20 SUCCESS=1; fi\n'
            'echo "{\\"latencies\\": {\\"99th\\": ${P99_MS}000000}, \\"success\\": $SUCCESS}"\n')
        with tempfile.TemporaryDirectory() as tmp:
            vegeta = Path(tmp) / "vegeta"
            vegeta.write_text(stand_in)
            vegeta.chmod(0o755)
            for service, p99_ms, success, stops_at in (
                ("healthy", "20", "1", []),
                ("too slow", "900", "1", ["1000"]),
                ("fails fast", "1", "0.2", ["1000"]),
            ):
                with self.subTest(service=service):
                    env = {**os.environ, "PATH": f"{tmp}{os.pathsep}{os.environ['PATH']}",
                           "P99_MS": p99_ms, "SUCCESS": success}
                    proc = subprocess.run(["bash", "-c", script], capture_output=True, text=True,
                                          env=env, timeout=30)
                    self.assertEqual(
                        stops_at, re.findall(r"^BREAKPOINT: .* at (\d+) RPS$", proc.stdout, re.M),
                        proc.stdout + proc.stderr)


# ---------------------------------------------------------------------------
# A summary file holds the percentiles that the report needs
# ---------------------------------------------------------------------------

SUMMARY_FLAG_RE = re.compile(r"--summary-trend-stats=(\S+)")
SUMMARY_OPTION_RE = re.compile(r"\bsummaryTrendStats\s*:\s*\[([^\]]*)\]")


def reported_statistics() -> set:
    """What §9.6 asks for, in the names k6 uses: p50 is `med`, p99.9 is `p(99.9)`."""
    row = re.search(r"Percentile table \(([^)]*)\)", SKILL_MD.read_text(encoding="utf-8")).group(1)
    return {"med" if n == "p50" else re.sub(r"^p([\d.]+)$", r"p(\1)", n) for n in row.split("/")}


def summary_examples() -> list[tuple[str, str, set]]:
    """(where, source, statistics it asks k6 for) for each example that writes a summary."""
    text = K6_PATTERNS.read_text(encoding="utf-8")
    out = []
    for i, block in enumerate(fenced_blocks(text, {"javascript", "js"})):
        if "handleSummary(data)" in block:
            m = SUMMARY_OPTION_RE.search(block)
            out.append((f"js block {i}", block, set(re.findall(r"'([^']+)'", m.group(1))) if m else set()))
    for block in fenced_blocks(text, {"bash"}):
        for line in block.splitlines():
            if line.startswith("k6 run") and "--summary-export" in line:
                m = SUMMARY_FLAG_RE.search(line)
                out.append((line, line, set(m.group(1).strip("'").split(",")) if m else set()))
    return out


class SummaryStatisticsTests(unittest.TestCase):
    """k6 leaves p(99) out of a summary unless `summaryTrendStats` names it, so the
    recommended results.json could not fill the percentile table of SKILL.md §9.6."""

    def test_the_report_needs_these_statistics(self) -> None:
        self.assertEqual({"med", "p(95)", "p(99)", "p(99.9)", "max"}, reported_statistics())

    def test_every_example_that_writes_a_summary_asks_for_them(self) -> None:
        examples = summary_examples()
        self.assertGreaterEqual(len(examples), 3, "summary examples disappeared — rule inert")
        for where, _, statistics in examples:
            with self.subTest(where):
                self.assertEqual(set(), reported_statistics() - statistics)

    @unittest.skipUnless(K6, "k6 not installed")
    def test_the_written_file_holds_them(self) -> None:
        """Runs both documented ways without a server: a request to an unresolvable
        host is a sample too. The last case pins the k6 behaviour behind the rule."""
        script_source = next(src for _, src, _ in summary_examples()
                             if "handleSummary" in src and "https://" not in src)
        plain = ("import http from 'k6/http';\n"
                 "export default function () { http.get('http://api.example.com/endpoint'); }\n")
        flag = next(SUMMARY_FLAG_RE.search(src).group(0).replace("'", "")
                    for _, src, _ in summary_examples() if src.startswith("k6 run"))
        for where, source, options, complete in (
            ("handleSummary()", script_source, [], True),
            ("--summary-export", plain, ["--summary-export=results.json", flag], True),
            ("k6 default", plain, ["--summary-export=results.json"], False),
        ):
            with self.subTest(where), tempfile.TemporaryDirectory() as tmp:
                (Path(tmp) / "s.js").write_text(
                    source.replace("api.example.com", "loadtest-fixture.invalid"), encoding="utf-8")
                proc = subprocess.run(["k6", "run", "--quiet", "--iterations=2", *options, "s.js"],
                                      cwd=tmp, capture_output=True, text=True, env=_k6_env(), timeout=60)
                self.assertEqual(0, proc.returncode, proc.stderr)
                metric = json.loads((Path(tmp) / "results.json").read_text())["metrics"]["http_req_duration"]
                missing = reported_statistics() - set(metric.get("values", metric))
                self.assertEqual(set() if complete else {"p(99)", "p(99.9)"}, missing)


class UsageReportTests(unittest.TestCase):
    def test_ci_example_disables_the_usage_report(self) -> None:
        """k6 sends a usage report to stats.grafana.org on every run unless
        K6_NO_USAGE_REPORT=true — worth switching off in CI."""
        yaml_blocks = fenced_blocks(K6_PATTERNS.read_text(), {"yaml"})
        ci = [b for b in yaml_blocks if "k6 run" in b]
        self.assertTrue(ci, "no k6 CI example found")
        for block in ci:
            self.assertIn("K6_NO_USAGE_REPORT", block)


if __name__ == "__main__":
    unittest.main()
