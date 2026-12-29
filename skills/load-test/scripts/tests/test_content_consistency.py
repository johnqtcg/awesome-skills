"""Cross-checks that compare NUMBERS and MEANINGS, not keywords.

Why this file exists. A mutation audit injected 25 semantic defects into this
skill and 16 survived — including a threshold changed to 10x its own adjacent
comment, p95/p99 meanings swapped in the percentile table, an arithmetically
impossible worked average, a scorecard whose tiers no longer summed to its
stated total, a `>= 4 of 5` gate silently relaxed to `>= 2 of 5` while the
verdict line still said 4/5, minute-scale durations rewritten as seconds, and
nine occurrences of a vegeta flag that does not exist. Every one passed,
because `test_skill_contract.py` is 87% substring-presence assertions: it
checks that a word appears, never that a number is right or that two places
describing the same thing still agree.

`test_outputexample.py` already does this properly — it parses the published
script's threshold and compares it against the SLO stated in the prose, and it
checks the scorecard's arithmetic. That discipline was applied only to
`outputexample/`, the one directory that is not part of the skill. This file
applies it to `SKILL.md` and `references/`, which are what actually ship.

Rule of thumb for anything added here: if the assertion would still pass after
someone edits the number, it does not belong in this file.
"""

import re
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[2]
SKILL_MD = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
K6 = (SKILL_DIR / "references" / "k6-patterns.md").read_text(encoding="utf-8")
VEGETA = (SKILL_DIR / "references" / "vegeta-patterns.md").read_text(encoding="utf-8")
ANALYSIS = (SKILL_DIR / "references" / "analysis-guide.md").read_text(encoding="utf-8")


def section(text: str, heading: str, stop: str) -> str:
    """The body between two headings. Assertions scoped to a section cannot be
    satisfied by an unrelated paragraph elsewhere in the document."""
    start = text.index(heading)
    end = text.index(stop, start)
    return text[start:end]


# ----------------------------------------------------------------------
# Thresholds vs. the prose sitting next to them
# ----------------------------------------------------------------------

class ThresholdMatchesItsOwnComment(unittest.TestCase):
    """`http_req_failed: ['rate<0.001'],  // < 0.1% failure` — the number and
    the comment are two copies of one fact. Mutating one to 'rate<0.01' while
    the comment still read '< 0.1%' passed the whole suite."""

    RULE = re.compile(
        r"rate<(?P<rate>0\.\d+)'\]\s*,?\s*//\s*<?\s*(?P<pct>[\d.]+)\s*%")

    def test_error_rate_thresholds_match_their_percentage_comments(self) -> None:
        checked = 0
        for doc_name, doc in (("k6-patterns.md", K6), ("SKILL.md", SKILL_MD)):
            for m in self.RULE.finditer(doc):
                checked += 1
                rate = float(m.group("rate"))
                pct = float(m.group("pct"))
                self.assertAlmostEqual(
                    rate * 100, pct, places=6,
                    msg=(f"{doc_name}: threshold rate<{rate} means "
                         f"{rate * 100:g}%, but the comment says {pct:g}%"))
        self.assertGreaterEqual(
            checked, 1,
            "no commented error-rate threshold found — the regex drifted from "
            "the docs and this guard is now inert")


# ----------------------------------------------------------------------
# Percentile semantics
# ----------------------------------------------------------------------

class PercentileSemantics(unittest.TestCase):
    """Swapping the p95 and p99 rows, or defining p99 as 'the average of the
    slowest 1%', is the single most damaging error this skill could ship — the
    whole analysis methodology rests on it. Keyword tests cannot see it."""

    ROW = re.compile(r"^\|\s*p(?P<p>[\d.]+)\s*\|(?P<meaning>[^|]*)\|", re.MULTILINE)

    def test_percentile_rows_are_monotonic_and_self_describing(self) -> None:
        rows = [(float(m.group("p")), m.group("meaning"))
                for m in self.ROW.finditer(ANALYSIS)]
        self.assertGreaterEqual(len(rows), 4, "percentile table not found")
        self.assertEqual(sorted(r[0] for r in rows), [r[0] for r in rows],
                         "percentile table rows are out of order")
        for p, meaning in rows:
            nums = [float(n) for n in re.findall(r"(\d+(?:\.\d+)?)\s*%", meaning)]
            if nums:
                self.assertIn(
                    p, nums,
                    f"the p{p:g} row explains itself with {nums} — the row and "
                    "its description disagree (a p95/p99 swap looks exactly "
                    "like this)")

    def test_percentile_is_never_defined_as_an_average(self) -> None:
        """A percentile is an order statistic, not a mean of a tail slice."""
        bad = re.search(
            r"p\d[\d.]*\s*(?:=|is)\s*(?:the\s+)?(?:arithmetic\s+)?(?:average|mean)",
            ANALYSIS + SKILL_MD, re.IGNORECASE)
        self.assertIsNone(
            bad, f"a percentile is defined as an average: {bad.group(0) if bad else ''}")


class WorkedArithmeticHolds(unittest.TestCase):
    """The 'why percentiles' argument stands on one worked mean. If that
    number is wrong the argument is wrong, and no keyword test can tell."""

    CLAIM = re.compile(
        r"If (?P<pa>\d+)%\s+of\s+requests\s+take\s+(?P<va>\d+)\s*(?P<ua>ms|s)\b.*?"
        r"(?P<pb>\d+)%\s+take\s+(?P<vb>\d+)\s*(?P<ub>ms|seconds|s)\b.*?"
        r"average\s+is\s+(?P<avg>\d+)\s*(?P<uavg>ms|s)\b",
        re.DOTALL)

    @staticmethod
    def _ms(value: float, unit: str) -> float:
        return value * (1000.0 if unit.startswith("s") else 1.0)

    def test_stated_average_is_actually_the_weighted_mean(self) -> None:
        m = self.CLAIM.search(ANALYSIS)
        self.assertIsNotNone(
            m, "the worked average example was not found — if it was reworded, "
               "update this guard rather than deleting it")
        a = self._ms(float(m.group("va")), m.group("ua"))
        b = self._ms(float(m.group("vb")), m.group("ub"))
        expected = (float(m.group("pa")) * a + float(m.group("pb")) * b) / 100.0
        stated = self._ms(float(m.group("avg")), m.group("uavg"))
        self.assertAlmostEqual(
            expected, stated, delta=max(1.0, expected * 0.02),
            msg=(f"stated average {stated:g}ms but "
                 f"{m.group('pa')}%×{a:g}ms + {m.group('pb')}%×{b:g}ms "
                 f"= {expected:g}ms"))


# ----------------------------------------------------------------------
# Scorecard: tiers, totals, and the verdict line must agree
# ----------------------------------------------------------------------

class ScorecardInternalConsistency(unittest.TestCase):
    """§8 defines three tiers and §9 prints `X/13 — Critical Y/3, Standard Z/5,
    Hygiene W/5`. Four independent numbers describe one structure; the suite
    checked none of them against each other."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.body = section(SKILL_MD, "## 8 Load Test Scorecard", "## 9 Output Contract")
        cls.tiers = {}          # name -> (declared pass-threshold or None, item count)
        heads = list(re.finditer(
            r"^### (?P<name>Critical|Standard|Hygiene)\s*\((?P<rule>[^)]*)\)\s*$",
            cls.body, re.MULTILINE))
        for i, h in enumerate(heads):
            end = heads[i + 1].start() if i + 1 < len(heads) else len(cls.body)
            chunk = cls.body[h.end():end]
            n_items = len(re.findall(r"^\d+\.\s+\*\*", chunk, re.MULTILINE))
            need = re.search(r">=\s*(\d+)\s+of\s+(\d+)", h.group("rule"))
            cls.tiers[h.group("name")] = {
                "items": n_items,
                "need": int(need.group(1)) if need else None,
                "of": int(need.group(2)) if need else None,
            }

    def test_three_tiers_parsed(self) -> None:
        self.assertEqual({"Critical", "Standard", "Hygiene"}, set(self.tiers),
                         f"scorecard tiers did not parse: {self.tiers}")

    def test_tier_headings_match_their_own_item_counts(self) -> None:
        for name, t in self.tiers.items():
            if t["of"] is not None:
                self.assertEqual(
                    t["of"], t["items"],
                    f"{name} heading says 'of {t['of']}' but the tier lists "
                    f"{t['items']} items")

    def test_items_are_numbered_consecutively_across_tiers(self) -> None:
        nums = [int(n) for n in re.findall(r"^(\d+)\.\s+\*\*", self.body, re.MULTILINE)]
        self.assertEqual(list(range(1, len(nums) + 1)), nums,
                         "scorecard item numbering is not 1..N consecutive")

    def test_tier_sizes_sum_to_the_scorecard_total(self) -> None:
        total = sum(t["items"] for t in self.tiers.values())
        printed = re.search(r"`X/(\d+) — Critical Y/(\d+), Standard Z/(\d+), "
                            r"Hygiene W/(\d+)", SKILL_MD)
        self.assertIsNotNone(printed, "§9 scorecard line not found")
        stated_total, crit, std, hyg = (int(g) for g in printed.groups())
        self.assertEqual(total, stated_total,
                         f"tiers hold {total} items but §9 prints X/{stated_total}")
        self.assertEqual(crit + std + hyg, stated_total,
                         f"§9 tier denominators {crit}+{std}+{hyg} != {stated_total}")
        for name, denom in (("Critical", crit), ("Standard", std), ("Hygiene", hyg)):
            self.assertEqual(self.tiers[name]["items"], denom,
                             f"§9 prints {name} /{denom} but §8 lists "
                             f"{self.tiers[name]['items']} items")

    def test_verdict_line_matches_the_tier_headings(self) -> None:
        v = re.search(r"\*\*Verdict\*\*:\s*Critical (\d+)/(\d+) AND Standard "
                      r">=\s*(\d+)/(\d+) AND Hygiene >=\s*(\d+)/(\d+)", SKILL_MD)
        self.assertIsNotNone(v, "§8 verdict line not found")
        c_need, c_of, s_need, s_of, h_need, h_of = (int(g) for g in v.groups())
        self.assertEqual(self.tiers["Critical"]["items"], c_of)
        self.assertEqual(c_need, c_of, "Critical is 'must all pass'")
        self.assertEqual(
            (self.tiers["Standard"]["need"], self.tiers["Standard"]["of"]),
            (s_need, s_of),
            "the Standard heading and the Verdict line disagree on the "
            "pass threshold")
        self.assertEqual(
            (self.tiers["Hygiene"]["need"], self.tiers["Hygiene"]["of"]),
            (h_need, h_of),
            "the Hygiene heading and the Verdict line disagree on the "
            "pass threshold")

    def test_a_declared_exploratory_run_can_pass(self) -> None:
        """Gate 2 lets an exploratory run go without an SLO. While Critical item 1
        demanded one of every run, such a run failed the scorecard however well it
        was done. §8 and §9 must leave out exactly the items marked N/A."""
        critical = section(SKILL_MD, "### Critical", "### Standard")
        exempt = re.findall(r"^\d+\. \*\*([^*]+)\*\*.*N/A.*exploratory", critical, re.MULTILINE)
        self.assertEqual(["SLO defined before test"], exempt)
        left = self.tiers["Critical"]["items"] - len(exempt)
        total = sum(t["items"] for t in self.tiers.values()) - len(exempt)
        self.assertIn(f"Exploratory run: Critical {left}/{left}, and no PASS/FAIL on performance", self.body)
        self.assertIn(f"Exploratory run: `X/{total}`, `Critical Y/{left}`", SKILL_MD)

    def test_only_a_declaration_made_before_the_run_counts(self) -> None:
        """Otherwise a missed SLO is dropped by calling the run exploratory afterwards."""
        guide = (SKILL_DIR / "references" / "analysis-guide.md").read_text(encoding="utf-8")
        for where, text, wanted in (
            ("Gate 2", section(SKILL_MD, "### Gate 2", "### Gate 3"),
             r"Exploratory work, declared as such before the run, does NOT need"),
            ("Critical item 1", section(SKILL_MD, "### Critical", "### Standard"),
             r"N/A if the run was declared exploratory before it started"),
            ("§9.3", section(SKILL_MD, "### 9.3", "### 9.4"), r"declared before the run"),
            ("analysis-guide.md §6", guide, r"\| No SLO, declared exploratory before the run +\| none"),
            ("analysis-guide.md §6", guide, r"\| No SLO, not declared before the run .*Critical item 1"),
        ):
            with self.subTest(where):
                self.assertRegex(text, wanted)
        self.assertNotRegex(SKILL_MD, r"(?i)exploratory[^.\n]*after the results")


# ----------------------------------------------------------------------
# Durations: a load test measured in seconds is the thing this skill forbids
# ----------------------------------------------------------------------

class DurationsAreOnTheRightScale(unittest.TestCase):
    """AE-5 is an entire anti-example about 30 seconds being too short, yet
    rewriting the scorecard's floors to '>= 1 sec smoke, >= 3 sec load' passed
    every test."""

    def test_steady_state_floors_are_minutes_not_seconds(self) -> None:
        body = section(SKILL_MD, "## 8 Load Test Scorecard", "## 9 Output Contract")
        m = re.search(r"Steady state duration sufficient\*\*\s*—\s*(?P<rule>[^\n]*)", body)
        self.assertIsNotNone(m, "scorecard steady-state item not found")
        rule = m.group("rule")
        units = re.findall(r">=\s*\d+\s*(min|minute|minutes|sec|second|seconds|s)\b", rule)
        self.assertTrue(units, f"no duration units in: {rule!r}")
        for unit in units:
            self.assertTrue(
                unit.startswith("min"),
                f"steady-state floor given in {unit!r}: {rule!r} — this skill's "
                "own AE-5 says a 30-SECOND run is a smoke test at best")

    def test_soak_is_tens_of_minutes(self) -> None:
        m = re.search(r"\*\*Soak\*\*[^\n|]*\|[^|]*?(\d+)-(\d+)\+?\s*minutes", SKILL_MD)
        self.assertIsNotNone(m, "soak duration not found in §6.2")
        low, high = int(m.group(1)), int(m.group(2))
        self.assertGreaterEqual(low, 15, "soak floor below 15 min cannot detect leaks")
        self.assertGreater(high, low)


# ----------------------------------------------------------------------
# vegeta: no executable here, so validate against the real CLI surface
# ----------------------------------------------------------------------

class VegetaCliSurface(unittest.TestCase):
    """`vegeta-patterns.md` has 16 fenced blocks and zero validation of any
    kind — vegeta is not installed, and nothing would invoke it if it were.
    Replacing `-rate=` with the non-existent `-ratelimit=` in nine places
    passed the suite. An allowlist is not execution, but it does bind each
    flag to a real CLI surface instead of to nothing at all."""

    SUBCOMMANDS = {"attack", "report", "plot", "encode"}
    # flags accepted by the subcommands this reference actually uses
    FLAGS = {
        "attack": {"-rate", "-duration", "-targets", "-body", "-header", "-output",
                   "-timeout", "-workers", "-max-workers", "-connections", "-keepalive",
                   "-insecure", "-lazy", "-name", "-format", "-http2", "-max-body",
                   "-redirects", "-root-certs", "-cert", "-key", "-laddr", "-unix-socket",
                   "-chunked", "-dns-ttl", "-proxy-header", "-resolvers", "-session-tickets"},
        "report": {"-type", "-output", "-every", "-buckets"},
        "plot":   {"-title", "-threshold", "-output"},
        "encode": {"-to", "-output"},
    }
    INVOCATION = re.compile(r"vegeta\s+(?P<sub>[a-z]+)(?![-\w])(?P<rest>[^\n|]*)")

    def test_only_real_subcommands_are_invoked(self) -> None:
        bad = []
        for m in self.INVOCATION.finditer(VEGETA):
            sub = m.group("sub")
            # prose like "choose vegeta when the load is …" is not an invocation
            if not m.group("rest").lstrip().startswith("-") and sub not in self.SUBCOMMANDS:
                continue
            if sub not in self.SUBCOMMANDS:
                bad.append(f"vegeta {sub}")
        self.assertFalse(bad, f"unknown vegeta subcommands: {sorted(set(bad))}")

    def test_only_real_flags_are_used(self) -> None:
        bad = []
        checked = 0
        for m in self.INVOCATION.finditer(VEGETA):
            sub = m.group("sub")
            if sub not in self.SUBCOMMANDS:
                continue
            for flag in re.findall(r"(?<!\w)(-[a-z][a-z0-9-]*)", m.group("rest")):
                checked += 1
                if flag not in self.FLAGS[sub]:
                    bad.append(f"vegeta {sub} {flag}")
        self.assertFalse(bad, f"flags not accepted by vegeta: {sorted(set(bad))}")
        self.assertGreaterEqual(
            checked, 10,
            "fewer vegeta flags found than expected — the regex drifted and "
            "this guard is now inert")


# ----------------------------------------------------------------------
# §9 output contract: nine sections, each with an actual body
# ----------------------------------------------------------------------

class OutputContractSections(unittest.TestCase):
    """`assert "9.6" in SKILL_MD` plus `assert "Results Analysis" in SKILL_MD`
    both survive deleting §9.6's entire body, because the heading and the
    number remain. A contract section reduced to a heading promises nothing.
    """

    EXPECTED = {
        1: "Context Summary",
        2: "Mode & Depth",
        3: "SLO Definition",
        4: "Scenario Design",
        5: "Test Script or Script Review",
        6: "Results Analysis (Analyze mode)",
        7: "Bottleneck Assessment",
        8: "Recommendations",
        9: "Uncovered Risks",
    }

    @classmethod
    def setUpClass(cls) -> None:
        body = section(SKILL_MD, "## 9 Output Contract", "## 10 Reference Loading")
        heads = list(re.finditer(r"^###\s*9\.(?P<n>\d)\s+(?P<title>[^\n]+)$",
                                 body, re.MULTILINE))
        cls.sections = {}
        for i, h in enumerate(heads):
            end = heads[i + 1].start() if i + 1 < len(heads) else len(body)
            cls.sections[int(h.group("n"))] = (h.group("title").strip(),
                                               body[h.end():end].strip())

    def test_all_nine_sections_present_with_expected_titles(self) -> None:
        self.assertEqual(sorted(self.EXPECTED), sorted(self.sections),
                         f"output-contract sections found: {sorted(self.sections)}")
        for n, title in self.EXPECTED.items():
            self.assertEqual(title, self.sections[n][0],
                             f"§9.{n} is titled {self.sections[n][0]!r}")

    def test_every_section_has_a_substantive_body(self) -> None:
        for n, (title, body) in sorted(self.sections.items()):
            words = len(body.split())
            self.assertGreaterEqual(
                words, 8,
                f"§9.{n} {title} has a {words}-word body — a heading is not a "
                "contract section")

    def test_results_analysis_still_demands_percentiles(self) -> None:
        _, body = self.sections[6]
        for needle in ("Percentile table", "p99", "SLO pass/fail"):
            self.assertIn(needle, body,
                          f"§9.6 no longer requires {needle!r} in its own body")

    def test_uncovered_risks_is_still_mandatory(self) -> None:
        _, body = self.sections[9]
        self.assertIn("Mandatory", body)
        self.assertIn("never empty", body.lower())


# ----------------------------------------------------------------------
# Rules: the whole statement, not the words it is made of
# ----------------------------------------------------------------------

def flat(text: str) -> str:
    """One line, without the `//` of a wrapped code comment."""
    return " ".join(w for w in text.split() if w != "//")


DOCS = {"SKILL.md": SKILL_MD, "k6-patterns.md": K6,
        "vegeta-patterns.md": VEGETA, "analysis-guide.md": ANALYSIS}


class RuleStatements(unittest.TestCase):
    """Turning 106 rules of this skill into their opposite left the suite green 98
    times: "never on the same machine" became "or on the same machine", and every
    word the tests looked for was still there. These are the rules whose opposite
    gives a wrong verdict, invented numbers or a crashed load generator. Each one is
    pinned as a full statement inside its own section.

    The price is that a harmless rewording fails too. If the meaning is unchanged,
    change the statement here as well.
    """

    RULES = [  # (document, section from, section to, statements)
        ("SKILL.md", "## 2 Mandatory Gates", "### Gate 1", [
            "Failure at any gate stops all subsequent work."]),
        ("SKILL.md", "### Gate 1", "### Gate 2", [
            "STOP only when info is genuinely unobtainable — otherwise degrade to §4 Planning."]),
        ("SKILL.md", "### Gate 2", "### Gate 3", [
            "they just cannot carry a PASS/FAIL verdict",
            "STOP only when the user wants a pass/fail decision and has no SLO — define SLOs first."]),
        ("SKILL.md", "### Gate 4", "## 3 Depth Selection", [
            "verify all §9 sections are present before delivering — STOP and fill gaps."]),
        ("SKILL.md", "## 4 Degradation Modes", "## 5 Load Test Checklist", [
            "Mark degraded outputs: `# DEGRADED: [reason] — [what's missing]`",
            "Never fabricate performance numbers. Never claim SLO compliance without data."]),
        ("SKILL.md", "### 5.1", "### 5.2", [
            "**Latency targets are percentile-based** — p50 and p99 minimum",
            "**Error budget is explicit** — \"< 0.1% 5xx\" not \"low error rate\"."]),
        ("SKILL.md", "### 5.2", "### 5.3", [
            "Measurement starts AFTER warmup completes.",
            "minimum 1 minute for smoke, 3-5 minutes for standard, 15+ minutes for soak.",
            "closed models add it, arrival-rate models skip it",
            "**Test data is representative** — not the same ID every request",
            "pre-generate tokens outside the measurement loop. "
            "Token refresh latency must not contaminate results."]),
        ("SKILL.md", "### 5.3", "### 5.4", [
            "An average is meaningless as a latency SLO or verdict",
            "just never as the latency verdict.",
            "the RPS where p99 exceeds SLO. This is the service's true capacity, not peak throughput."]),
        ("SKILL.md", "### 5.4", "## 6 Scenario", [
            "**Load generator runs separately from target** — never on the same machine, "
            "same pod, or same network bottleneck.",
            "+ body + tag overhead` BEFORE running.",
            "If peak > 80% of generator RAM, tighten `maxVUs`"]),
        ("SKILL.md", "### 6.2", "## 7 Anti-Examples", [
            "**A latency verdict needs an open model**: `*-vus`/`--vus` wait for each response",
            "Load/stress/breakpoint drive an arrival rate; a closed-model p(N) is a lower bound"]),
        ("SKILL.md", "### AE-1", "### AE-2", [
            "A filtered threshold whose sub-metric gets **no samples passes**"]),
        ("SKILL.md", "### AE-7", "### AE-8", [
            "needed VUs = rate × iteration_duration (ALL requests + sleep in one iteration, "
            "not one request's time)."]),
        ("SKILL.md", "### AE-8", "## 8 Load Test Scorecard", [
            "has no timestamps — it cannot answer \"did stage 2 differ from stage 1\""]),
        ("SKILL.md", "## 8 Load Test Scorecard", "## 9 Output Contract", [
            "### Critical (must all pass — any failure = redo test)",
            "**SLO defined before test** — thresholds exist, not post-hoc;",
            "**Warmup period excluded** — measurement starts after warmup",
            "**Percentile latency reported** — p50/p95/p99 minimum, not just average",
            "**Load generator not co-located** — separate from target",
            "It rates the test, not the service."]),
        ("SKILL.md", "## 9 Output Contract", "### 9.1", [
            "Every such response MUST include these sections.",
            "FAIL items fully detailed; WARN items up to 10; PASS items summary only.",
            "no fabricated script, results, or verdict."]),
        ("SKILL.md", "### 9.9", "## 10 Reference", [
            "What this test did NOT cover. Mandatory — never empty."]),
        ("k6-patterns.md", "## 2 Scenario Executors", "## 3 Thresholds", [
            "A closed-model percentile is therefore a **lower bound**.",
            "`rate` is **iterations per `timeUnit`, not requests per `timeUnit`**.",
            "needed VUs = rate × iteration_duration_at_healthy_target",
            "**Don't add `sleep()` think-time to an arrival-rate script.**",
            "Only this case means the *service* cannot sustain the target rate.",
            "Never read `dropped_iterations` alone as"]),
        ("k6-patterns.md", "## 3 Thresholds", "## 4 Data", [
            "this is TOTAL RPS, not successful RPS.",
            "**A filtered threshold that matches nothing passes.**",
            "`avg` — average (never for a latency SLO/verdict; fine for capacity math)",
            "There is no `K6_THRESHOLD_ABORT_ON_FAIL`.",
            "k6 already exits non-zero when any threshold fails"]),
        ("k6-patterns.md", "## 6 Lifecycle", "## 7 Custom", [
            "A `p(99)` threshold does not add it"]),
        ("k6-patterns.md", "## 7 Custom", "## 8 Checks", [
            "**Do not feed a custom `Gauge` with `__VU`.**"]),
        ("k6-patterns.md", "## 10 CI/CD", "## 11 Memory", [
            "it is NOT a value-free substitute for time-series"]),
        ("k6-patterns.md", "### 11.3", "### 11.4", [
            "keeps every sample in memory until summary"]),
        ("k6-patterns.md", "### 11.4", "### 11.5", [
            "this is a global setting that affects setup() too."]),
        ("k6-patterns.md", "### 11.6", "### 11.7", [
            "The Trend metric stores all samples regardless."]),
        ("analysis-guide.md", "## 2 Identifying", "## 3 Bottleneck", [
            "the RPS where p99 latency exceeds the SLO threshold AND continues to increase"]),
        ("analysis-guide.md", "### Pattern 5", "## 6 SLO", [
            "This run shows the service at 3,200 RPS; it proves nothing about 5,000 RPS."]),
        ("analysis-guide.md", "### Significance", "### What to report", [
            "Require at least 3 runs to establish statistical confidence. "
            "Single-run comparisons are suggestive, not conclusive."]),
        ("vegeta-patterns.md", "## 1 Core", "## 2 Attack", [
            "slow responses don't reduce throughput"]),
        ("vegeta-patterns.md", "### With warmup separation", "## 3 Target", [
            "vegeta attack -rate=50/s -duration=15s > /dev/null"]),
        ("vegeta-patterns.md", "// Assert SLOs", "fmt.Printf", [
            "p99 > 200*time.Millisecond { t.Errorf(",
            "metrics.Success < 0.999 { t.Errorf("]),
    ]

    def test_every_rule_is_stated_in_full_in_its_section(self) -> None:
        for name, start, stop, statements in self.RULES:
            body = flat(section(DOCS[name], start, stop))
            for statement in statements:
                with self.subTest(f"{name} {start}", statement=statement):
                    self.assertIn(statement, body)


# ----------------------------------------------------------------------
# Tables that decide something, read as data
# ----------------------------------------------------------------------

def table(text: str, first_header: str) -> list:
    """The table whose first column is `first_header`, as one dict per row."""
    lines = [[c.strip() for c in line.strip().strip("|").split("|")]
             if line.startswith("|") else None for line in text.splitlines()]
    starts = [i for i, cells in enumerate(lines) if cells and cells[0] == first_header]
    if len(starts) != 1:
        raise AssertionError(f"{len(starts)} tables start with {first_header!r}, expected 1")
    rows = []
    for cells in lines[starts[0] + 2:]:
        if cells is None:
            break
        rows.append(dict(zip(lines[starts[0]], cells)))
    return rows


class DecisionTables(unittest.TestCase):
    """Expected values are written by hand, not read from the documents."""

    def test_a_degraded_mode_does_not_deliver_what_it_cannot_claim(self) -> None:
        rows = {r["Mode"]: r for r in table(SKILL_MD, "Available Data")}
        expected = {
            "Full": ("analysis plan", "Actual performance numbers"),
            "Script": ("Script review", "SLO pass/fail verdict"),
            "Partial": ("Statistical summary", "Pass/fail"),
            "Analysis": ("Full SLO verdict", "Script improvements"),
            "Planning": ("Generic scenario template", "Anything specific"),
        }
        self.assertEqual(set(expected), set(rows))
        for mode, (can, cannot) in expected.items():
            with self.subTest(mode):
                self.assertIn(can, rows[mode]["Can Deliver"])
                self.assertIn(cannot, rows[mode]["Cannot Claim"])

    def test_each_mode_has_its_deliverable(self) -> None:
        rows = {r["Mode"].strip("*"): r["Deliverable"] for r in table(SKILL_MD, "Mode")}
        expected = {"Write": "Executable test script", "Review": "Findings on script",
                    "Analyze": "SLO verdict", "Advise": "skips §9"}
        self.assertEqual(set(expected), set(rows))
        for mode, deliverable in expected.items():
            self.assertIn(deliverable, rows[mode], mode)

    def test_each_question_has_its_scenario(self) -> None:
        rows = table(SKILL_MD, "Goal")
        self.assertEqual({
            "Does it work under load?": "Smoke",
            "Can it handle target RPS?": "Load",
            "Where does it break?": "Stress",
            "What's the ceiling?": "Breakpoint",
            "Memory leaks? Pool drain?": "Soak",
            "Can it handle a flash sale?": "Spike",
        }, {r["Goal"].strip('"'): r["Scenario"].strip("*") for r in rows})
        for r in rows:
            if r["Scenario"].strip("*") in ("Load", "Stress", "Breakpoint"):
                self.assertIn("arrival rate", r["Pattern"], r["Scenario"])

    def test_only_the_open_model_carries_a_verdict(self) -> None:
        rows = {r["Model"].strip("*"): r for r in table(K6, "Model")}
        self.assertEqual({"Closed", "Open"}, set(rows))
        for model, executors in (("Closed", ["constant-vus", "ramping-vus"]),
                                 ("Open", ["constant-arrival-rate", "ramping-arrival-rate"])):
            self.assertEqual(executors, re.findall(r"`([a-z]+-[a-z-]+)`", rows[model]["Executors"]))
        self.assertIn("every scenario whose p(N) is a verdict", rows["Open"]["Use for"])
        self.assertNotIn("verdict", rows["Closed"]["Use for"])

    def test_each_need_has_its_output(self) -> None:
        rows = [(r["Need"], r["Use"]) for r in table(K6, "Need")]
        self.assertEqual(3, len(rows))
        for (need, use), (need_has, use_has) in zip(rows, [
                ("Final SLO/CI pass-fail", "handleSummary()"),
                ("trend over the run", "Remote real-time output"),
                ("Short local run", "--out csv=")]):
            self.assertIn(need_has, need)
            self.assertIn(use_has, use)
        csv = next(r for r in table(K6, "Output flag") if "--out csv" in r["Output flag"])
        self.assertIn("Sustained tests: avoid", csv["Use case"])

    def test_each_result_has_its_verdict(self) -> None:
        rows = {r["Result"]: r["Verdict"].strip("*") for r in table(ANALYSIS, "Result")}
        for result, verdict in {
            "All SLOs pass, no anomalies": "PASS",
            "All SLOs pass, anomalies found": "WARN",
            "Any SLO fails": "FAIL",
            "Insufficient data": "INCONCLUSIVE",
        }.items():
            self.assertEqual(verdict, rows.get(result), result)

    def test_regression_thresholds(self) -> None:
        self.assertEqual({
            "p50 delta": ("< 10%", "10-20%", "> 20%"),
            "p99 delta": ("< 15%", "15-30%", "> 30%"),
            "Throughput delta": ("< 5%", "5-15%", "> 15%"),
            "Error rate delta": ("< 2x", "2-5x", "> 5x"),
        }, {r["Metric"]: (r["Acceptable"], r["Warning"], r["Regression"])
            for r in table(ANALYSIS, "Metric")})


class WorkedNumbersHold(unittest.TestCase):
    """A number that is calculated in the text is calculated again here."""

    def test_vu_sizing_table_follows_littles_law(self) -> None:
        rows = table(K6, "Rate (TPS)")
        self.assertGreaterEqual(len(rows), 4)
        for r in rows:
            rate, p95_ms, needed, limit = (int(re.sub(r"\D", "", cell)) for cell in r.values())
            with self.subTest(rate=rate):
                self.assertEqual(rate * p95_ms // 1000, needed)
                self.assertEqual(2 * needed, limit)

    def test_memory_budget_examples(self) -> None:
        sums = re.findall(r"VU floor: ([\d,]+) × (\d+) MB = \*\*([\d.]+) GB\*\*", K6)
        self.assertGreaterEqual(len(sums), 2)
        for vus, mb, gb in sums:
            self.assertAlmostEqual(int(vus.replace(",", "")) * int(mb) / 1000, float(gb))

    def test_distribution_ratios(self) -> None:
        lines = re.findall(r"p50=(\d+)ms.* p99=(\d+)ms.*ratio p99/p50 = ([\d.]+)x", ANALYSIS)
        self.assertEqual(2, len(lines))
        for p50, p99, ratio in lines:
            self.assertAlmostEqual(int(p99) / int(p50), float(ratio), delta=0.5)

    def test_verdict_template_judges_its_own_numbers(self) -> None:
        def number(cell):
            value = float(re.search(r"[\d.]+", cell.replace(",", "")).group())
            return value * 1000 if re.search(r"\ds\b", cell) else value   # seconds to ms

        rows = table(ANALYSIS, "SLO")
        self.assertGreaterEqual(len(rows), 5)
        for r in rows:
            target, actual = number(r["Target"]), number(r["Actual"])
            met = actual < target if r["Target"].startswith("<") else actual > target
            with self.subTest(r["SLO"]):
                self.assertEqual(met, r["Status"] in ("PASS", "WARN"))


if __name__ == "__main__":
    unittest.main()
