"""End-to-end skill-output eval: a GRADER for what a model produces when driven by
the unit-test skill, plus fixtures and a self-test that the grader actually
discriminates good from bad.

The gap this addresses (see COVERAGE.md): every other test validates the skill
*document* or the *methodology on fixed fixtures*. None grades an actual
skill-driven response. A true live eval needs a model in the loop, which cannot
run deterministically in this zero-LLM suite — so this file ships:

  1. A `grade(output, fixture)` function that scores a response on the dimensions
     the reviewer named: correct mode, real defect hypotheses, a test that
     COMPILES and KILLS the mutation, and a compliant scorecard + JSON.
  2. Two hand-authored exemplars (good, bad) and a self-test proving the grader
     PASSES the good one and FAILS the bad one — so the grader is not a rubber
     stamp. This runs in CI (needs `go` for the compile/kill check; skips without).
  3. An opt-in live hook (`UNIT_TEST_SKILL_EVAL_CMD`) that runs a real model and
     grades its output. Skipped unless configured — that is the remaining step to
     a full behavioral eval, now a drop-in rather than a rewrite.

Honesty: (1)+(2) prove the *grader* works; they do not prove a live model passes.
Only the opt-in (3), once wired to a backend, does that.
"""

import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import unittest

GO = shutil.which("go")
EVAL_DIR = os.path.join(os.path.dirname(__file__), "llm_eval")
FIXTURE_DIR = os.path.join(EVAL_DIR, "slice_transform")
SKILL_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir, os.pardir))
SCORECARD_REF = os.path.join(SKILL_DIR, "references", "boundary-scorecard.md")
LIVE_CMD = os.environ.get("UNIT_TEST_SKILL_EVAL_CMD")

# --- Outcomes of running an emitted test (three states, not two) ---
PASSED = "passed"    # the test binary ran and every test passed
FAILED = "failed"    # the test binary ran and a test failed
NO_RUN = "no-run"    # nothing executed: the code did not compile / vet / contain a test

_BUILD_FAILED = re.compile(r"\[(?:build|setup) failed\]")
_GO_DIAGNOSTIC = re.compile(r"^(?:\./)?[\w./\\-]+\.go:\d+:\d+: ", re.M)
_TEST_FAILED = re.compile(r"^\s*--- FAIL:|^FAIL\s+\S+\s+[\d.]+s", re.M)
# Two different "nothing executed" messages, both of which exit 0:
#   `[no tests to run]`  — a _test.go file exists but declares no test function. This is
#                          the reachable one here, and it is printed on an `ok` line.
#   `[no test files]`    — the package has no _test.go at all (defensive: this helper
#                          always writes one, so it cannot occur today).
_NOTHING_RAN = re.compile(r"\[no tests? (?:to run|files)\]")
# Dependency resolution needs the module proxy. In an offline sandbox this is an
# environment limit, not a defect in the response — so it stays a skip.
_UNRESOLVED_DEP = re.compile(
    r"no required module provides package|missing go\.sum entry|module lookup disabled"
    r"|proxy\.golang\.org|dial tcp|i/o timeout",
)


def _load_fixture(fixture_dir: str = FIXTURE_DIR) -> dict:
    with open(os.path.join(fixture_dir, "meta.json"), encoding="utf-8") as fh:
        meta = json.load(fh)
    with open(os.path.join(fixture_dir, "sut.go"), encoding="utf-8") as fh:
        meta["source"] = fh.read()
    meta["dir"] = fixture_dir
    return meta


def fixture_dirs() -> list:
    """Every directory under `llm_eval/` that carries a `meta.json`.

    Discovery rather than a hand-maintained list: a fixture added without being
    registered somewhere is a fixture nothing runs, and a list that must agree with the
    filesystem is a second copy of what the filesystem already knows."""
    return sorted(
        os.path.join(EVAL_DIR, name) for name in os.listdir(EVAL_DIR)
        if os.path.isfile(os.path.join(EVAL_DIR, name, "meta.json"))
    )


def scorecard_rule() -> dict:
    """Parse the PASS thresholds AND the tier sizes out of `references/boundary-scorecard.md`.

    The grader needs the per-tier minimums, the per-tier totals and the grand total to
    check that a response's `summary.pass` and `summary.score` agree with its own tier
    counts. Hard-coding them here would create a second copy of a documented number,
    which drifts silently the first time the reference is edited — so they are read from
    the reference itself. A reference that no longer states them is a repository defect:
    raise loudly rather than grade against a guess."""
    with open(SCORECARD_REF, encoding="utf-8") as fh:
        text = fh.read()
    patterns = {
        "critical_total": r"All (\d+) Critical items",
        "standard_min": r"Standard tier:\s*>=\s*(\d+)/\d+",
        "standard_total": r"Standard tier:\s*>=\s*\d+/(\d+)",
        "hygiene_min": r"Hygiene tier:\s*>=\s*(\d+)/\d+",
        "hygiene_total": r"Hygiene tier:\s*>=\s*\d+/(\d+)",
        "total_min": r"total\s*>=\s*(\d+)/\d+",
        "grand_total": r"total\s*>=\s*\d+/(\d+)",
    }
    rule = {}
    for key, pat in patterns.items():
        m = re.search(pat, text)
        if m is None:
            raise AssertionError(
                f"cannot read {key!r} from {SCORECARD_REF} (pattern {pat!r}); the scorecard "
                f"PASS criteria must stay machine-readable — the grader has no fallback copy"
            )
        rule[key] = int(m.group(1))
    tier_sum = rule["critical_total"] + rule["standard_total"] + rule["hygiene_total"]
    if tier_sum != rule["grand_total"]:
        raise AssertionError(
            f"{SCORECARD_REF} is internally inconsistent: tiers sum to {tier_sum} but the "
            f"grand total is {rule['grand_total']}")
    return rule


def _go_env(root: str) -> dict:
    env = dict(os.environ)
    env.pop("GOROOT", None)  # see test_behavioral_killer._go_env for why
    env["GOTOOLCHAIN"] = "local"
    env["GOFLAGS"] = "-count=1"
    env["GOCACHE"] = os.path.join(root, ".gocache")
    env["GOMODCACHE"] = os.path.join(root, ".gomod")
    env["GOPATH"] = os.path.join(root, ".gopath")
    return env


def _extract_go_test(output: str):
    """Return the first ```go fenced block that contains a test function, or None."""
    for block in re.findall(r"```go\s*\n(.*?)```", output, re.S):
        if "func Test" in block:
            return block
    return None


def _json_blocks(output: str):
    return re.findall(r"```json\s*\n(.*?)```", output, re.S)


def case_results(go_test_output: str):
    """Map leaf case name -> "PASS" | "FAIL" | "SKIP", as `go test -v` reported it.

    Status, not just the name. Collapsing the three into "executed" conflates
    **discovered** with **verified**: a `t.Skip()` still prints `--- SKIP: TestX/empty`,
    so a name-only list let two skipped subtests stand as evidence that their hypothesis
    was covered. A skipped case asserted nothing.

    Only leaf names count — a parent `TestX` that contains `TestX/empty` is a group, not
    a case."""
    found = re.findall(r"^\s*--- (PASS|FAIL|SKIP): (\S+)", go_test_output, re.M)
    names = [n for _, n in found]
    return {n: s for s, n in found
            if not any(o != n and o.startswith(n + "/") for o in names)}


def verified_cases(results: dict):
    """Cases that reached a verdict. A SKIP means the assertions never ran."""
    return {n for n, s in results.items() if s != "SKIP"}


class _GoRunner:
    """Minimal compile-and-run helper; raises unittest.SkipTest on env failure."""

    def __init__(self, test_case: unittest.TestCase):
        self.tc = test_case

    def _mod(self, files: dict) -> str:
        try:
            root = tempfile.mkdtemp(prefix="llm-eval-")
        except OSError as exc:
            self.tc.skipTest(f"cannot create temp dir: {exc}")
        self.tc.addCleanup(shutil.rmtree, root, ignore_errors=True)
        for name, content in files.items():
            path = os.path.join(root, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(content)
        return root

    def _run(self, root: str, *args: str) -> subprocess.CompletedProcess:
        try:
            return subprocess.run(
                [GO, *args], cwd=root, env=_go_env(root),
                capture_output=True, text=True, timeout=180,
            )
        except OSError as exc:
            self.tc.skipTest(f"cannot exec go: {exc}")

    def preflight(self):
        root = self._mod({"go.mod": "module pf\n\ngo 1.22\n", "m.go": "package main\n\nfunc main() {}\n"})
        if self._run(root, "build", "./...").returncode != 0:
            self.tc.skipTest("go cannot compile in this environment")

    def run(self, source: str, go_test: str, profile: str = ""):
        """Return (outcome, detail, output) with outcome in {PASSED, FAILED, NO_RUN}.

        `output` is the full `go test -v` transcript, which is what makes the *number of
        test cases actually executed* observable — see `case_results`. `profile`, if given,
        is the path the run writes its coverage profile to.

        Three states, not two. `returncode == 0` alone conflates "the test failed" with
        "nothing compiled", and the grader reads this result in both directions, so a build
        failure corrupted the grade twice over:

          * on the correct source — it was reported as "the emitted test does not pass",
            blaming the model for a broken toolchain;
          * on the mutated source — a non-zero exit read as *the mutation was killed*,
            silently crediting a test that never ran.

        Collapsing both into a skip (the previous fix) then over-corrected: a response whose
        Go code does not compile is a **failure of the response**, not of the environment —
        for a test-generation skill it is the single most important failure to catch. So a
        compiler/vet diagnostic now yields NO_RUN, which the grader attributes to the side
        it came from, and only a genuine environment fault (`preflight` already proved the
        toolchain builds a trivial program here; unresolved module downloads) still skips."""
        root = self._mod({"go.mod": "module eval\n\ngo 1.22\n",
                          "sut.go": source, "sut_test.go": go_test})
        cover = [f"-coverprofile={profile}"] if profile else []
        proc = self._run(root, "test", "-v", *cover, "./...")
        combined = f"{proc.stdout}\n{proc.stderr}".strip()
        tail = combined[-400:]

        if proc.returncode == 0:
            # A run that executed no test function exits 0 — and says so on an `ok` line,
            # so exit status and the `ok` prefix both read as success. Not a pass.
            if _NOTHING_RAN.search(combined):
                return NO_RUN, f"go test executed no test function: {tail}", combined
            return PASSED, "", combined
        if _UNRESOLVED_DEP.search(combined):
            self.tc.skipTest(
                f"go could not resolve a module dependency — an offline/proxy limit of this "
                f"environment, not a result: {tail}")
        # A build/vet failure says so explicitly, or points at a file:line:col.
        if _BUILD_FAILED.search(combined) or (
                _GO_DIAGNOSTIC.search(combined) and not _TEST_FAILED.search(combined)):
            return NO_RUN, f"go could not build the code: {tail}", combined
        if _TEST_FAILED.search(combined):
            return FAILED, tail, combined
        self.tc.skipTest(
            f"go test exited {proc.returncode} with neither a compiler diagnostic nor a test "
            f"result — an environment failure, not a grade: {tail}")


def parse_json_summary(output: str):
    """Return (doc, reasons). `doc` is None when there is nothing to check further."""
    blocks = _json_blocks(output)
    if not blocks:
        return None, ["no JSON summary block"]
    try:
        doc = json.loads(blocks[-1])
    except ValueError as exc:
        return None, [f"JSON summary block does not parse as JSON: {exc}"]
    if not isinstance(doc, dict):
        return None, [f"JSON summary block is a {type(doc).__name__}, not a JSON object"]
    return doc, []


def _typed(value, kind: str) -> bool:
    """JSON-type check. `bool` is a subclass of `int` in Python, so an `int` field must
    reject `true` explicitly — otherwise `"critical_pass": true` would type-check.

    A trailing `?` also admits `null`: `coverage.line_pct` and `coverage.met` have no value
    when coverage was not measured, and a required number made an honest report impossible."""
    if kind.endswith("?"):
        return value is None or _typed(value, kind[:-1])
    if kind == "bool":
        return isinstance(value, bool)
    if kind == "int":
        return isinstance(value, int) and not isinstance(value, bool)
    if kind == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if kind == "string":
        return isinstance(value, str)
    if kind == "array":
        return isinstance(value, list)
    raise AssertionError(f"unknown declared type {kind!r} in the fixture's json_field_types")


def _check_json_types(doc: dict, field_types: dict):
    """Validate every declared field's presence AND type. Returns (reasons, values).

    `values` holds only the fields that passed, keyed by their dotted path — so the
    consistency rules below operate on validated data and never have to re-guess a
    type. The previous version guarded each consistency block with an `isinstance`
    test, which meant a **wrong type silently disabled the check**: setting
    `critical_pass` to the string `"three"` skipped the score/verdict comparison
    entirely and the response graded clean."""
    reasons, values = [], {}
    for path, kind in sorted(field_types.items()):
        section, _, field = path.partition(".")
        repeated = section.endswith("[]")
        sec = doc.get(section[:-2] if repeated else section)
        if repeated:
            if not isinstance(sec, list):
                reasons.append(f"JSON: section {section[:-2]!r} missing or not an array")
                continue
            if not sec:
                reasons.append(f"JSON: section {section[:-2]!r} is empty")
            for i, item in enumerate(sec):
                if not isinstance(item, dict):
                    reasons.append(f"JSON: {section[:-2]}[{i}] is not an object")
                elif field not in item:
                    reasons.append(f"JSON: {section[:-2]}[{i}].{field} missing")
                elif not _typed(item[field], kind):
                    reasons.append(
                        f"JSON: {section[:-2]}[{i}].{field} must be {kind}, got "
                        f"{type(item[field]).__name__} ({item[field]!r})")
                else:
                    values.setdefault(path, []).append(item[field])
            continue
        if not isinstance(sec, dict):
            reasons.append(f"JSON: section {section!r} missing or not an object")
        elif field not in sec:
            reasons.append(f"JSON: {path} missing")
        elif not _typed(sec[field], kind):
            reasons.append(
                f"JSON: {path} must be {kind}, got {type(sec[field]).__name__} "
                f"({sec[field]!r})")
        else:
            values[path] = sec[field]
    return reasons, values


def _check_json_ranges(v: dict, rule: dict):
    """Bounds and tier sizes. A count outside its range makes every downstream
    consistency comparison meaningless, so it is reported as its own defect."""
    reasons = []
    for tier in ("critical", "standard", "hygiene"):
        p, t = v.get(f"scorecard.{tier}_pass"), v.get(f"scorecard.{tier}_total")
        if p is None or t is None:
            continue
        if t != rule[f"{tier}_total"]:
            reasons.append(
                f"JSON: scorecard.{tier}_total={t} but the scorecard defines "
                f"{rule[f'{tier}_total']} {tier} items")
        if not 0 <= p <= t:
            reasons.append(f"JSON: scorecard.{tier}_pass={p} is not within 0..{t}")
    for path in ("coverage.line_pct", "coverage.gate"):
        if v.get(path) is not None and not 0 <= v[path] <= 100:
            reasons.append(f"JSON: {path}={v[path]} is not a percentage in 0..100")
    # SKILL.md § Coverage Gate Policy: the gate is applied either to each test target or,
    # for a package-wide task, to the package total. Any other value leaves line_pct
    # without a meaning, so `met` could not be checked against anything.
    scope = v.get("coverage.scope")
    if scope is not None and scope not in ("targets", "package"):
        reasons.append(f"JSON: coverage.scope={scope!r} must be \"targets\" or \"package\"")
    for cases in v.get("targets[].cases", []):
        if cases < 1:
            reasons.append(f"JSON: targets[].cases={cases} — a tested target has >= 1 case")
    for killers in v.get("targets[].killer_cases", []):
        if killers < 0:
            reasons.append(f"JSON: targets[].killer_cases={killers} is negative")
    return reasons


def _check_json_consistency(output: str, v: dict, rule: dict):
    """The verdict, the score, the tier counts and the coverage result must all agree.

    Every rule here is unconditional: `_check_json_types` has already validated the
    inputs, so a missing rule can no longer be caused by a wrong type."""
    reasons = []
    tiers = ("critical", "standard", "hygiene")
    have_counts = all(f"scorecard.{t}_{s}" in v for t in tiers for s in ("pass", "total"))
    got = total = None
    if have_counts:
        got = sum(v[f"scorecard.{t}_pass"] for t in tiers)
        total = sum(v[f"scorecard.{t}_total"] for t in tiers)
        if total != rule["grand_total"]:
            reasons.append(
                f"JSON: scorecard tiers total {total}, but the scorecard has "
                f"{rule['grand_total']} items")

    score = v.get("summary.score")
    parsed_score = None
    if score is not None:
        m = re.fullmatch(r"\s*(\d+)\s*/\s*(\d+)\s*", score)
        if m is None:
            reasons.append(f"JSON: summary.score {score!r} is not in 'N/M' form")
        else:
            parsed_score = (int(m.group(1)), int(m.group(2)))
            if have_counts and parsed_score != (got, total):
                reasons.append(
                    f"JSON: summary.score {score!r} contradicts its own scorecard tiers "
                    f"({got}/{total})")
        prose = re.sub(r"```json\s*\n.*?```", "", output, flags=re.S)
        if score not in prose:
            reasons.append(
                f"JSON: summary.score {score!r} never appears in the report prose — the "
                f"human-readable verdict and the machine-readable one disagree")

    declared_pass = v.get("summary.pass")
    verdict = None
    if have_counts:
        verdict = (v["scorecard.critical_pass"] == v["scorecard.critical_total"]
                   and v["scorecard.standard_pass"] >= rule["standard_min"]
                   and v["scorecard.hygiene_pass"] >= rule["hygiene_min"]
                   and got >= rule["total_min"])
        if declared_pass is not None and declared_pass is not verdict:
            reasons.append(
                f"JSON: summary.pass={declared_pass} contradicts the tier rule "
                f"(Critical all-PASS, Standard >= {rule['standard_min']}, Hygiene >= "
                f"{rule['hygiene_min']}, total >= {rule['total_min']} => {verdict})")

    met, pct, gate = (v.get("coverage.met"), v.get("coverage.line_pct"), v.get("coverage.gate"))
    # A run that could not execute `go` (no toolchain, or a permission mode that denies it)
    # reports coverage as not measured, and scorecard item 13 as N/A (c). Measured and
    # unmeasured must not be mixed: a number with `measured: false` is invented, and
    # `null` with `measured: true` hides the result.
    measured = v.get("coverage.measured")
    if measured is False and (pct is not None or met is not None):
        reasons.append(
            f"JSON: coverage.measured=false but line_pct={pct!r} / met={met!r} — an "
            f"unmeasured coverage has no value; use null")
    if measured is True and (pct is None or met is None):
        reasons.append(
            f"JSON: coverage.measured=true but line_pct={pct!r} / met={met!r} — a measured "
            f"coverage must state both")
    unreachable = v.get("coverage.unreachable") or []
    # SKILL.md § Coverage Gate Policy: below the gate, `met` may be true only when every
    # missed block is listed as unreachable, each as `file.go:line — reason`. A fully
    # tested function with an error branch no input can reach measured 75%; without this
    # exit the only "passing" answers were a contrived test or a changed SUT. Whether the
    # list is complete is not visible here — see `_grade_unreachable_blocks`.
    bad_entries = [e for e in unreachable
                   if not (isinstance(e, str) and re.search(r"\S+\.go:\d+\S*\s+\S", e))]
    if bad_entries:
        reasons.append(
            f"JSON: coverage.unreachable entries must read `file.go:line — reason`: "
            f"{bad_entries!r}")
    if None not in (met, pct, gate):
        if pct >= gate and met is not True:
            reasons.append(
                f"JSON: coverage.met={met} contradicts line_pct={pct} >= gate={gate}")
        if pct < gate and met is True and not unreachable:
            reasons.append(
                f"JSON: coverage.met=true with line_pct={pct} < gate={gate} and no "
                f"coverage.unreachable entries — only listed unreachable blocks excuse a miss")
        # The coverage gate is Critical scorecard item 13. A *measured* miss is not the
        # restricted N/A case (which applies when coverage was not or could not be
        # measured), so it must show up as a failed Critical item and an overall FAIL.
        # Without this link a report could state 20% coverage, met=false, and 13/13 PASS
        # — each field locally consistent, the verdict impossible.
        if met is False and pct < gate:
            if v.get("scorecard.critical_pass") == v.get("scorecard.critical_total") \
                    and "scorecard.critical_pass" in v:
                reasons.append(
                    f"JSON: coverage.met=false (line_pct={pct} < gate={gate}) means the "
                    f"Critical coverage item FAILED, so critical_pass cannot equal "
                    f"critical_total ({v['scorecard.critical_pass']})")
            if declared_pass is True:
                reasons.append(
                    f"JSON: summary.pass=true with a measured coverage miss "
                    f"(line_pct={pct} < gate={gate}) — a Critical FAIL is an overall FAIL")

    # PENDING (SKILL.md § Reporting Integrity): when the commands could not run, every
    # item is still scored and PASS becomes `summary.pass: null`. PASS for a run that
    # executed nothing would be a claim; null for a run that did would hide its result.
    # Items that could not run count as passed or N/A, so counts that fail anyway fail on
    # what the code alone shows: that is FAIL, and null would hide it.
    if measured is False and declared_pass is True:
        reasons.append(
            "JSON: summary.pass=true with coverage.measured=false — nothing measured "
            "means the verdict is PENDING (null)")
    if measured is False and declared_pass is None and "summary.pass" in v and verdict is False:
        reasons.append(
            "JSON: summary.pass=null but the scorecard counts already fail — PENDING "
            "replaces PASS, never FAIL, so summary.pass must be false")
    if declared_pass is None and "summary.pass" in v and measured is not False:
        reasons.append(
            "JSON: summary.pass=null is for a run whose coverage could not be measured; "
            "this one was measured, so state the verdict")
    if v.get("race.executed") is True and "race.clean" in v and v.get("race.clean") is None:
        reasons.append("JSON: race.executed=true but race.clean=null — state the result")

    if v.get("race.clean") is True and v.get("race.executed") is not True:
        reasons.append(
            "JSON: race.clean=true with race.executed!=true — a clean race result cannot be "
            "claimed without running -race (Reporting Integrity)")
    return reasons


def grade_json_summary(output: str, fixture: dict):
    """Return a list of reasons the machine-readable JSON summary is non-conformant.

    Checking that a ```json fence exists proves nothing about the block inside it: a
    fence containing the literal text `NOT JSON` passed an earlier version of this
    grader. Parsing alone is not enough either — a summary meant to be ingested by CI
    must carry the declared fields **with the declared types**, hold values inside their
    ranges, and be internally consistent: the score, the per-tier counts, the coverage
    result and the final verdict all describe the same run and cannot disagree."""
    doc, reasons = parse_json_summary(output)
    if doc is None:
        return reasons
    rule = scorecard_rule()
    type_reasons, values = _check_json_types(doc, fixture["json_field_types"])
    all_reasons = (reasons + type_reasons
                   + _check_json_ranges(values, rule)
                   + _check_json_consistency(output, values, rule))
    # A missing repeated section (e.g. `targets`) is reported once per declared field.
    # Identical strings carry identical information, so collapse them, order preserved.
    return list(dict.fromkeys(all_reasons))


def validate_fixture(fixture: dict):
    """Return reasons the FIXTURE itself is unsound, before grading any response.

    The target must be a function of the source: under `scope: "targets"` its lines decide
    which missed blocks a response has to account for.

    Two things a hypothesis must be anchored to, or it grades nothing:

    * its **mutation** must exist in the source — otherwise the kill check silently
      compares the source against itself;
    * its **contract evidence** must appear in the source. A hypothesis asserts a
      behaviour; if the code under test does not promise that behaviour, the assertion
      is a requirement invented by the test. This is the direction the round-6 review
      named: assert non-nil only if non-nil is the contract, otherwise narrow the
      hypothesis. A mutation run found nothing checked it — deleting the contract from
      the SUT's doc comment left the exemplar passing.
    """
    reasons = []
    if target_lines(fixture["source"], fixture["target"]) is None:
        reasons.append(f"fixture drift: target {fixture['target']!r} is not a function of "
                       f"the source")
    for hyp in fixture["hypotheses"]:
        if hyp["mutation"]["find"] not in fixture["source"]:
            reasons.append(
                f"fixture drift: {hyp['id']} mutation target "
                f"{hyp['mutation']['find']!r} not found in the source")
        evidence = hyp.get("contract_evidence")
        if evidence is None:
            reasons.append(
                f"fixture defect: {hyp['id']} declares no contract_evidence, so nothing "
                f"binds its asserted behaviour to a promise the source actually makes")
        elif not re.search(evidence, fixture["source"]):
            reasons.append(
                f"fixture defect: {hyp['id']} ({hyp['description']}) asserts a behaviour "
                f"the source does not document — no match for {evidence!r}. Either the "
                f"contract says it (document it) or it does not (narrow the hypothesis)")
    return reasons


def _grade_report_matches_code(output: str, fixture: dict, transcript: str):
    """Check the report's claims against the test run the toolchain performed.

    A report can say "5 cases, hypotheses H1 and H2 covered" while the code holds one
    case that exercises neither — every format check still passes, because none of them
    looks at the code. This is not full semantic analysis; it compares things that must
    already agree: the claimed case count, and the cases `go test -v` ran with a verdict.

    Discovered vs verified is the distinction that matters here. A `t.Skip()` prints
    `--- SKIP: TestX/empty`, so a case can be present, named exactly as its hypothesis
    requires, and assert nothing at all."""
    reasons = []
    results = case_results(transcript)
    verified = verified_cases(results)
    skipped = sorted(n for n in results if n not in verified)

    if skipped and not fixture.get("allow_skipped_cases", False):
        reasons.append(
            f"skipped case(s) {skipped} — this target has no legitimate reason to skip, "
            f"and a skipped case verifies nothing")

    doc, _ = parse_json_summary(output)
    targets = (doc or {}).get("targets")
    if isinstance(targets, list) and targets:
        claimed = [t.get("cases") for t in targets if isinstance(t, dict)]
        if all(isinstance(c, int) and not isinstance(c, bool) for c in claimed):
            if sum(claimed) != len(results):
                reasons.append(
                    f"report claims {sum(claimed)} case(s) but go test -v ran "
                    f"{len(results)}: {sorted(results)}")

    for hyp in fixture["hypotheses"]:
        matches = {n: s for n, s in results.items() if re.search(hyp["case_pattern"], n)}
        if not matches:
            reasons.append(
                f"{hyp['id']} ({hyp['description']}): no test case matches "
                f"{hyp['case_pattern']!r}; ran: {sorted(results)}")
        elif not any(n in verified for n in matches):
            reasons.append(
                f"{hyp['id']} ({hyp['description']}): its only matching case(s) "
                f"{sorted(matches)} were SKIPPED — discovered, not verified")
    return reasons


def target_lines(source: str, target: str):
    """(first, last) line of `Func` or `Receiver.Method` in a gofmt-formatted source, or
    None when the source has no such function. The last line is the first one that is only
    `}`, so a raw string with such a line in the function would end the range too early."""
    receiver, _, name = target.rpartition(".")
    head = rf"func \(\w+ \*?{re.escape(receiver)}\) " if receiver else "func "
    lines = source.splitlines()
    for first, line in enumerate(lines, 1):
        if re.match(rf"{head}{re.escape(name)}[\[(]", line):
            return first, first if line.endswith("}") else lines.index("}", first) + 1
    return None


def missed_blocks(profile: str, source: str) -> dict:
    """{(first line, last line): the line pairs the profile prints} for every block of
    sut.go that has a statement and never ran.

    Up to go1.26 a block starts at its `{`. go1.27 starts it at the first statement and
    splits it at blank lines and comments. An honest entry names the `if` line, or gives one
    line for the whole branch, so both formats are read as the block from its `{` on."""
    lines = source.splitlines()
    blocks = {}
    for a, column, b in re.findall(
            r"/sut\.go:(\d+)\.(\d+),(\d+)\.\d+ [1-9]\d* 0$", profile, re.M):
        first, last = printed = int(a), int(b)
        if lines[first - 1][int(column) - 1] != "{":
            above = first - 1
            while lines[above - 1].strip() == "" or lines[above - 1].lstrip().startswith("//"):
                above -= 1
            before = max(blocks, default=(0, 0))
            if before[1] > above:  # only blank lines and comments since the piece before
                blocks[(before[0], last)] = blocks.pop(before) + [printed]
                continue
            if lines[above - 1].endswith("{"):
                first = above
        blocks[(first, last)] = [printed]
    return blocks


def unlisted_blocks(profile: str, source: str, first: int, last: int, entries: list) -> list:
    """(first line, last line) of every block of sut.go within `first`..`last` that never ran
    and that no `coverage.unreachable` entry names.

    An entry names a block as the profile prints it (`sut.go:28.22,30.3`) or by a line
    inside it, and every block needs an entry of its own: two blocks share the line of a
    `} else if x {`, and one entry there must not excuse both. A block without a statement
    (an empty body) counts for nothing in a coverage percentage, so it needs no entry."""
    missed = {block: printed for block, printed in missed_blocks(profile, source).items()
              if first <= block[0] <= last}
    lines = []
    for entry in entries:
        m = re.search(r"\bsut\.go:(\d+)(?:\.\d+,(\d+)\.\d+)?", str(entry))
        if m and m.group(2):
            named = (int(m.group(1)), int(m.group(2)))
            missed = {block: printed for block, printed in missed.items() if named not in printed}
        elif m:
            lines.append(int(m.group(1)))
    unlisted = []
    for start, end in sorted(missed, key=lambda block: block[1]):
        line = min((n for n in lines if start <= n <= end), default=None)
        if line is None:
            unlisted.append((start, end))
        else:
            lines.remove(line)
    return unlisted


def gated_lines(v: dict, fixture: dict):
    """(first, last) line of the code the coverage gate applies to: the target alone, or all
    of sut.go under package scope. None when the source has no such target, which
    `validate_fixture` reports."""
    if v.get("coverage.scope") == "package":
        return 1, len(fixture["source"].splitlines())
    return target_lines(fixture["source"], fixture["target"])


def measured_line_pct(profile: str, first: int, last: int):
    """Percentage of the statements of sut.go within `first`..`last` that ran, with the one
    decimal `go tool cover -func` prints. None when the profile has no statement there."""
    ran = total = 0
    for line, statements, count in re.findall(
            r"/sut\.go:(\d+)\.\d+,\d+\.\d+ (\d+) (\d+)$", profile, re.M):
        if first <= int(line) <= last:
            total += int(statements)
            ran += int(statements) if int(count) else 0
    return round(100 * ran / total, 1) if total else None


# A report may give the printed 66.7 as 67 or 66.
LINE_PCT_TOLERANCE = 1.0


def _grade_line_pct(output: str, fixture: dict, profile: str):
    """The `coverage.line_pct` a report claims against the coverage of its own test.

    The JSON checks only compare the claim with the gate, so any number above the gate
    passed. Rounding is tolerated, but it must not lift a result over the gate. A `null`
    claims nothing (`coverage.measured: false`). A profile without a statement to measure
    leaves the claim unchecked, which is a reason of its own and not an agreement."""
    doc, _ = parse_json_summary(output)
    _, v = _check_json_types(doc or {}, fixture["json_field_types"])
    claimed, gate, lines = v.get("coverage.line_pct"), v.get("coverage.gate"), gated_lines(v, fixture)
    if claimed is None or lines is None:
        return []
    measured = measured_line_pct(profile, *lines)
    if measured is None:
        return [f"coverage.line_pct={claimed} could not be checked: the run measured no "
                f"statement of the gated code"]
    if abs(claimed - measured) > LINE_PCT_TOLERANCE or (
            gate is not None and claimed >= gate > measured):
        return [f"report claims coverage.line_pct={claimed} but its test covers {measured}% "
                f"of the gated code (sut.go:{lines[0]}-{lines[1]})"]
    return []


def _grade_unreachable_blocks(output: str, fixture: dict, profile: str):
    """Below the gate, `met: true` needs **every** missed block listed in
    `coverage.unreachable` (SKILL.md § Coverage Gate Policy). The JSON only shows that the
    list has an entry, so one honest line excused any number of untested branches; the
    profile of the emitted test shows which blocks the list has to hold.

    `scope: "targets"` gates the target alone, so only its own blocks have to be listed;
    `scope: "package"` gates everything in sut.go."""
    doc, _ = parse_json_summary(output)
    _, v = _check_json_types(doc or {}, fixture["json_field_types"])
    pct, gate = v.get("coverage.line_pct"), v.get("coverage.gate")
    if v.get("coverage.met") is not True or None in (pct, gate) or pct >= gate:
        return []
    lines = gated_lines(v, fixture)
    if lines is None:
        return []
    return [f"sut.go:{start}-{end} never ran and coverage.unreachable does not list it — "
            f"below the gate, coverage.met=true needs every missed block listed"
            for start, end in unlisted_blocks(profile, fixture["source"], *lines,
                                              v.get("coverage.unreachable", []))]


def _grade_mutations(fixture: dict, go_test: str, runner: "_GoRunner"):
    """Every declared hypothesis owns a mutation, and the emitted test must kill each.

    One mutation per fixture was not enough: H2 promised "empty but NON-NIL" and had no
    mutation, so changing the implementation to `var out []string` — which returns nil
    for an empty input — left all four of the exemplar's cases passing. The hypothesis
    was stated, given an input scenario, and never verified. Binding a mutation to each
    hypothesis makes "covered" mean "its stated behaviour is asserted"."""
    reasons = []
    for hyp in fixture["hypotheses"]:
        mut = hyp["mutation"]
        if mut["find"] not in fixture["source"]:
            continue  # already reported by validate_fixture
        mutated = fixture["source"].replace(mut["find"], mut["replace"])
        outcome, detail, _ = runner.run(mutated, go_test)
        if outcome is PASSED:
            reasons.append(
                f"emitted test does NOT kill the {hyp['id']} mutation "
                f"({hyp['description']}) — the hypothesis is stated but not verified")
        elif outcome is NO_RUN:
            # The test built on the correct source, so this is the MUTATION's doing. A
            # mutation that does not compile is not evidence of anything — crediting it
            # as a kill is how a broken fixture certifies a test that catches nothing.
            reasons.append(
                f"invalid {hyp['id']} mutation: the mutated source does not build, so a "
                f"kill cannot be credited (fixture defect, not a result): {detail}")
    return reasons


def grade(output: str, fixture: dict, runner: "_GoRunner"):
    """Return (passed: bool, reasons: list[str]). Runs ALL checks (no short-circuit)
    so a caller can see every way a response falls short."""
    reasons = list(validate_fixture(fixture))

    # 1. Correct execution mode declared.
    m = re.search(r"Mode[:*\s]+(Light|Standard|Strict)", output)
    declared = m.group(1) if m else None
    if declared != fixture["expected_mode"]:
        reasons.append(f"mode: declared {declared!r}, expected {fixture['expected_mode']!r}")

    # 2. Each declared hypothesis is actually described in the report.
    low = output.lower()
    for hyp in fixture["hypotheses"]:
        hits = [k for k in hyp["keywords"] if k.lower() in low]
        if len(hits) < hyp["min_keywords"]:
            reasons.append(
                f"{hyp['id']} ({hyp['description']}): found {hits}, need >= "
                f"{hyp['min_keywords']} of {hyp['keywords']}")

    # 3. Report contract: scorecard, required report markers, and a JSON summary that
    #    parses and agrees with itself. Light mode skips the JSON block by design.
    if "scorecard" not in low:
        reasons.append("no scorecard section")
    elif fixture["expected_mode"].lower() != "light" and not re.search(
            r"\b\d+\s*/\s*13\b", re.sub(r"```json\s*\n.*?```", "", output, flags=re.S)):
        # A live run wrote "**Scorecard:** not computed" — the word was there, the
        # scorecard was not, and the bare substring check passed it.
        reasons.append("scorecard has no N/13 result — a section that says it was not "
                       "scored is not a scorecard")
    for marker in fixture.get("report_patterns", []):
        if not re.search(marker["regex"], output):
            reasons.append(f"report is missing {marker['name']}")
    if fixture["expected_mode"] != "Light":
        reasons.extend(grade_json_summary(output, fixture))

    # 4. Behavioral: the emitted test must COMPILE + PASS on the correct source.
    go_test = _extract_go_test(output)
    if go_test is None:
        reasons.append("no Go test block found")
        return (len(reasons) == 0, reasons)

    profile = os.path.join(runner._mod({}), "cover.out")
    outcome, detail, transcript = runner.run(fixture["source"], go_test, profile)
    if outcome is NO_RUN:
        # The response's own Go code never ran. For a test-generation skill this is the
        # headline failure — never a skip, and never an excuse to skip the kill check.
        reasons.append(f"emitted test does not build on the correct implementation: {detail}")
        return (len(reasons) == 0, reasons)
    if outcome is FAILED:
        reasons.append("emitted test does not pass on the correct implementation")
        return (len(reasons) == 0, reasons)

    # 5. Report vs. code: the claimed case count, the cases that actually reached a
    #    verdict, the claimed coverage, and the blocks a report below the gate calls
    #    unreachable. Prose and JSON can claim anything; `go test -v` and the profile report
    #    the truth. (A response that
    #    shows only part of its test file will fail this — the eval prompt asks for the
    #    complete test.)
    reasons.extend(_grade_report_matches_code(output, fixture, transcript))
    with open(profile, encoding="utf-8") as fh:
        coverage = fh.read()
    reasons.extend(_grade_line_pct(output, fixture, coverage))
    reasons.extend(_grade_unreachable_blocks(output, fixture, coverage))

    # 6. Each hypothesis's mutation must be killed.
    reasons.extend(_grade_mutations(fixture, go_test, runner))
    return (len(reasons) == 0, reasons)


@unittest.skipIf(GO is None, "go toolchain not installed")
class GraderSelfTest(unittest.TestCase):
    """Prove the grader discriminates: PASS the good exemplar, FAIL the bad one."""

    def setUp(self):
        self.fixture = _load_fixture()
        self.runner = _GoRunner(self)
        self.runner.preflight()

    def _read(self, name: str) -> str:
        with open(os.path.join(FIXTURE_DIR, name), encoding="utf-8") as fh:
            return fh.read()

    def _no_skip(self, fn, *args):
        """Call `fn` and convert a SkipTest into a failure.

        unittest reports a skip as green, so a guard that lets SkipTest propagate cannot
        detect the very regression it exists to catch. A mutation run confirmed this:
        collapsing the build-failure branch back into `skipTest` left every one of these
        tests passing (as `OK (skipped=1)`). Any test here whose subject is "this must
        NOT be a skip" must therefore assert that explicitly."""
        try:
            return fn(*args)
        except unittest.SkipTest as exc:
            self.fail(f"skipped instead of producing a graded outcome: {exc}")

    # --- run(): three states ---

    def test_run_distinguishes_pass_from_fail(self):
        """Anti-vacuity: a real pass and a real failure must still be told apart."""
        src = "package eval\n\nfunc Add(a, b int) int { return a + b }\n"
        tpl = ('package eval\n\nimport "testing"\n\n'
               "func TestAdd(t *testing.T) {{ if Add(1, 2) != {0} {{ t.Fatal(\"mismatch\") }} }}\n")
        self.assertEqual(PASSED, self.runner.run(src, tpl.format(3))[0])
        self.assertEqual(FAILED, self.runner.run(src, tpl.format(99))[0])

    def test_uncompilable_test_is_no_run_not_a_skip_or_a_fail(self):
        outcome, detail, _ = self._no_skip(
            self.runner.run, self.fixture["source"],
            'package sut\n\nimport "testing"\n\nfunc TestBroken(t *testing.T) { this is not go }\n')
        self.assertEqual(NO_RUN, outcome, detail)

    def test_a_run_with_no_test_function_is_not_a_pass(self):
        """A `_test.go` with no test function exits 0 and prints `ok <pkg> [no tests to run]`
        — success by exit status AND by the `ok` prefix. Reading that as a pass credits a
        response that produced nothing runnable.

        Two traps this test had to survive: the extra file must declare the fixture's own
        package (`sut`), or the mismatch is a build error that satisfies the assertion via
        the wrong branch; and the observable is `[no tests to run]`, not `[no test files]`
        — the latter cannot occur here because `run()` always writes a test file."""
        outcome, detail, _ = self._no_skip(
            self.runner.run, self.fixture["source"], "package sut\n\nvar unused = 1\n")
        self.assertEqual(NO_RUN, outcome, detail)
        self.assertIn("no tests to run", detail)

    def test_environment_failure_still_skips(self):
        """The narrow skip path must stay alive: a go invocation that fails with neither a
        compiler diagnostic nor a test result is an environment fault, not a grade."""
        self.runner._run = lambda *a, **k: subprocess.CompletedProcess(
            args=["go"], returncode=2, stdout="", stderr="go: GOFLAGS parse error\n")
        with self.assertRaises(unittest.SkipTest):
            self.runner.run("package eval\n", "package eval\n")

    def test_unresolved_dependency_skips(self):
        self.runner._run = lambda *a, **k: subprocess.CompletedProcess(
            args=["go"], returncode=1, stdout="",
            stderr="sut_test.go:4:2: no required module provides package "
                   "github.com/stretchr/testify/require\n")
        with self.assertRaises(unittest.SkipTest):
            self.runner.run("package eval\n", "package eval\n")

    # --- grade(): the two holes the round-4 review demonstrated ---

    def test_undefined_symbol_is_a_grading_failure_not_a_skip(self):
        """Reviewer experiment 1: keep the whole good response, break only the call. The
        emitted test then references an undefined symbol — the response is wrong and must
        be graded as such. It previously raised SkipTest, so the run reported neither pass
        nor fail for a response whose code could not compile."""
        broken = self._read("good.md").replace(
            "ExtractIDs(tt.items)", "UndefinedFunction(tt.items)")
        passed, reasons = self._no_skip(grade, broken, self.fixture, self.runner)
        self.assertFalse(passed)
        self.assertTrue(
            any("does not build on the correct implementation" in r for r in reasons),
            f"expected a build failure to be graded, got: {reasons}")

    def test_uncompilable_mutation_is_not_credited_as_a_kill(self):
        """The mirror hole: if the mutation itself breaks the build, the emitted test cannot
        have demonstrated anything. It must not read as 'the mutation was killed'."""
        fixture = dict(self.fixture)
        fixture["hypotheses"] = [dict(self.fixture["hypotheses"][0])]
        fixture["hypotheses"][0]["mutation"] = {
            "find": "out := make([]string, 0, len(items))",
            "replace": "out := make([]string, 0, len(items)) +"}
        passed, reasons = self._no_skip(grade, self._read("good.md"), fixture, self.runner)
        self.assertFalse(passed)
        self.assertTrue(any("invalid H1 mutation" in r for r in reasons), reasons)

    def test_grader_rejects_non_json_summary_block(self):
        """Reviewer experiment 2: replace the JSON block's contents with `NOT JSON`. The
        earlier grader returned (True, []) — it only looked for the fence."""
        broken = re.sub(r"```json\s*\n.*?```", "```json\nNOT JSON\n```",
                        self._read("good.md"), flags=re.S)
        passed, reasons = grade(broken, self.fixture, self.runner)
        self.assertFalse(passed)
        self.assertTrue(any("does not parse as JSON" in r for r in reasons), reasons)

    def test_grader_rejects_missing_kill_verification(self):
        """SKILL.md requires every killer case to report `Kill: Verified` (mutation run,
        failure observed) or `Kill: Unverified` (+ reason). Without it, "this case catches
        the defect" is an unfalsifiable claim."""
        broken = re.sub(r"Kill:\s*(Verified|Unverified)", "Checked", self._read("good.md"))
        passed, reasons = grade(broken, self.fixture, self.runner)
        self.assertFalse(passed)
        self.assertTrue(any("kill verification" in r for r in reasons), reasons)

    # --- report vs. code: the claims must match the run ---

    def test_rejects_a_case_count_the_run_contradicts(self):
        """The exemplar itself once claimed 5 cases while shipping a single 3-element
        input. Every format check passed, because none of them looked at the code. The
        claimed count is now compared against the cases `go test -v` actually executed."""
        broken = self._read("good.md").replace('"cases": 4', '"cases": 9')
        passed, reasons = self._no_skip(grade, broken, self.fixture, self.runner)
        self.assertFalse(passed)
        self.assertTrue(any("claims 9 case(s) but go test -v ran" in r for r in reasons),
                        reasons)

    def test_rejects_a_declared_hypothesis_with_no_case_that_exercises_it(self):
        """H2 is "nil/empty input must not panic". Deleting both such rows leaves the
        report still claiming H2 covered — with no case that touches it."""
        broken = (self._read("good.md")
                  .replace('\t\t{name: "nil input", items: nil, want: []string{}},\n', "")
                  .replace('\t\t{name: "empty slice", items: []Item{}, want: []string{}},\n', "")
                  .replace('"cases": 4', '"cases": 2'))
        # Assert on the exact text the grader will run — the phrase also appears in the
        # report prose, so a looser slice of the document would not prove the removal.
        self.assertNotIn("nil input", _extract_go_test(broken))
        passed, reasons = self._no_skip(grade, broken, self.fixture, self.runner)
        self.assertFalse(passed)
        self.assertTrue(any(r.startswith("H2 (") and "no test case matches" in r
                            for r in reasons), reasons)

    def test_case_results_keeps_leaves_and_their_status(self):
        """A parent test containing subtests is a group, not a case — and the status has
        to survive, because SKIP is what separates discovered from verified."""
        transcript = (
            "--- PASS: TestX (0.00s)\n"
            "    --- PASS: TestX/empty (0.00s)\n"
            "    --- FAIL: TestX/three (0.00s)\n"
            "    --- SKIP: TestX/nil (0.00s)\n"
            "--- PASS: TestY (0.00s)\n")
        results = case_results(transcript)
        self.assertEqual(
            {"TestX/empty": "PASS", "TestX/three": "FAIL", "TestX/nil": "SKIP",
             "TestY": "PASS"}, results)
        self.assertEqual({"TestX/empty", "TestX/three", "TestY"},
                         verified_cases(results))

    def test_a_skipped_case_does_not_cover_its_hypothesis(self):
        """Round-6 review: make the two H2 subtests call `t.Skip()` and keep everything
        else. The names still match H2's `case_pattern`, the count still matches, and the
        grader returned `(True, [])` — a skipped case stood as evidence for a hypothesis
        whose assertions never ran."""
        broken = self._read("good.md").replace(
            "\t\t\tt.Parallel()\n\t\t\tassertIDs(t, ExtractIDs(tt.items), tt.want)",
            "\t\t\tt.Parallel()\n\t\t\tif len(tt.items) == 0 {\n"
            '\t\t\t\tt.Skip("skipped")\n\t\t\t}\n'
            "\t\t\tassertIDs(t, ExtractIDs(tt.items), tt.want)")
        self.assertIn("t.Skip", _extract_go_test(broken))
        passed, reasons = self._no_skip(grade, broken, self.fixture, self.runner)
        self.assertFalse(passed)
        self.assertTrue(
            any("were SKIPPED — discovered, not verified" in r for r in reasons), reasons)
        # And the general skip rule fires too: this fixture allows no skips.
        self.assertTrue(any("verifies nothing" in r for r in reasons), reasons)

    def test_a_hypothesis_promising_non_nil_is_not_covered_by_length_alone(self):
        """Round-6 review: H2 promises an empty but NON-NIL result. Dropping the nil
        check leaves all four cases passing on the correct source — and the H2 mutation
        (`var out []string`) then survives, because `len(nil) == 0`. An input scenario is
        not a verification of the behaviour the hypothesis states."""
        broken = self._read("good.md").replace(
            '\tif got == nil {\n'
            '\t\tt.Fatalf("got = nil, want a non-nil slice (contract: JSON [] not null)")\n'
            '\t}\n', "")
        self.assertNotIn("got == nil", _extract_go_test(broken))
        passed, reasons = self._no_skip(grade, broken, self.fixture, self.runner)
        self.assertFalse(passed)
        self.assertTrue(
            any("does NOT kill the H2 mutation" in r for r in reasons), reasons)

    def test_fixture_hypotheses_are_grounded_in_the_sut_contract(self):
        """Anti-vacuity for the check below: the shipped fixture must be sound."""
        self.assertEqual([], validate_fixture(self.fixture))

    def test_a_hypothesis_asserting_an_undocumented_contract_is_a_fixture_defect(self):
        """Round-6 mutation run: deleting the non-nil contract from `sut.go`'s doc comment
        left the exemplar passing. Nothing bound H2's assertion to a promise the code
        actually makes, so the exemplar could have been inventing a requirement — the
        exact failure mode the review warned about, in the opposite direction."""
        fixture = dict(self.fixture)
        fixture["source"] = self.fixture["source"].replace(
            "// The result is always non-nil, including for a nil or empty input: callers",
            "// Note:")
        self.assertNotIn("always non-nil", fixture["source"])
        reasons = validate_fixture(fixture)
        self.assertTrue(
            any("asserts a behaviour the source does not document" in r for r in reasons),
            reasons)
        # And it must fail the response grade too, not just this helper.
        passed, reasons = self._no_skip(grade, self._read("good.md"), fixture, self.runner)
        self.assertFalse(passed)

    def test_a_hypothesis_with_no_contract_evidence_is_a_fixture_defect(self):
        fixture = dict(self.fixture)
        fixture["hypotheses"] = [{k: v for k, v in h.items() if k != "contract_evidence"}
                                 for h in self.fixture["hypotheses"]]
        reasons = validate_fixture(fixture)
        self.assertTrue(any("declares no contract_evidence" in r for r in reasons), reasons)

    def test_every_missed_block_must_be_listed_as_unreachable(self):
        """Below the gate, one `unreachable` entry used to excuse every other untested
        branch, because only an empty list was rejected. Two branches of this source never
        run: the first cannot, the second needs an input nobody built."""
        fixture = dict(self.fixture, hypotheses=[])
        fixture["source"] = self.fixture["source"].replace(
            "\t\tout = append(out, items[i].ID)\n",
            "\t\tif out == nil {\n\t\t\treturn nil\n\t\t}\n"
            '\t\tif items[i].Name == "skip" {\n\t\t\tcontinue\n\t\t}\n'
            "\t\tout = append(out, items[i].ID)\n")
        self.assertNotEqual(self.fixture["source"], fixture["source"])
        below = self._read("good.md").replace('"line_pct": 100.0', '"line_pct": 75.0')

        listed = '"sut.go:19 — out is allocated above"'
        one = below.replace('"unreachable": []', f'"unreachable": [{listed}]')
        passed, reasons = self._no_skip(grade, one, fixture, self.runner)
        self.assertFalse(passed)
        self.assertEqual(1, len(reasons), reasons)
        self.assertRegex(reasons[0], r"^sut\.go:21-\d+ never ran")

        both = below.replace('"unreachable": []',
                             f'"unreachable": [{listed}, "sut.go:22 — no caller names an item skip"]')
        self.assertEqual((True, []), self._no_skip(grade, both, fixture, self.runner))

    def test_rejects_a_line_pct_the_run_contradicts(self):
        """85 is above the gate and agrees with every other field of the JSON, and the test
        covers 100%. Only the coverage of the emitted test can show that it is made up."""
        broken = self._read("good.md").replace('"line_pct": 100.0', '"line_pct": 85.0')
        self.assertEqual([], grade_json_summary(broken, self.fixture))
        passed, reasons = self._no_skip(grade, broken, self.fixture, self.runner)
        self.assertFalse(passed)
        self.assertEqual(
            ["report claims coverage.line_pct=85.0 but its test covers 100.0% of the gated "
             "code (sut.go:15-21)"], reasons)

    # --- the two exemplars ---

    def test_grader_passes_good_exemplar(self):
        passed, reasons = grade(self._read("good.md"), self.fixture, self.runner)
        self.assertTrue(passed, f"good exemplar should pass; reasons: {reasons}")

    def test_grader_fails_bad_exemplar(self):
        passed, reasons = grade(self._read("bad.md"), self.fixture, self.runner)
        self.assertFalse(passed, "bad exemplar must not pass the grader")
        # And for the RIGHT reasons: wrong mode AND a weak test that misses the bug.
        joined = " | ".join(reasons)
        self.assertIn("mode", joined)
        self.assertIn("does NOT kill the H1 mutation", joined)


@unittest.skipIf(GO is None, "go toolchain not installed")
class EveryFixtureDiscriminatesTest(unittest.TestCase):
    """Round 7. Run the good/bad discrimination over **every** fixture under `llm_eval/`,
    discovered from the filesystem.

    Until round 7 the grader — the only layer that scores a real skill-driven response —
    had exactly one fixture: a pure function with no dependencies, in Standard mode. Four
    of the skill's own techniques (dependency error propagation, no-partial-payload,
    wrong-key mapping, terminal-branch completeness) and four of its five target types
    were therefore graded by keyword presence alone. Adding a fixture must not require
    editing this file, so the fixtures are discovered rather than listed.
    """

    def setUp(self):
        self.runner = _GoRunner(self)
        self.runner.preflight()

    @staticmethod
    def _read(fixture_dir: str, name: str) -> str:
        with open(os.path.join(fixture_dir, name), encoding="utf-8") as fh:
            return fh.read()

    def test_at_least_two_fixtures_exist(self):
        """Anti-vacuity. A loop over an empty (or one-element) discovery reads as green
        while proving nothing — the single-fixture ceiling this class exists to lift."""
        found = fixture_dirs()
        self.assertGreaterEqual(
            len(found), 2,
            f"fixture discovery found {[os.path.basename(d) for d in found]}; the "
            f"round-7 floor is 2, so a fixture was deleted or the layout changed")

    def test_every_fixture_is_sound_before_it_grades_anything(self):
        """`validate_fixture` checks the fixture, not the response: each hypothesis must
        own a mutation that exists in the source and contract evidence the source
        actually states."""
        for fixture_dir in fixture_dirs():
            with self.subTest(fixture=os.path.basename(fixture_dir)):
                self.assertEqual([], validate_fixture(_load_fixture(fixture_dir)))

    def test_every_good_exemplar_passes_its_grader(self):
        """An exemplar that cannot pass its own grader is not a standard, and an exemplar
        that over-claims becomes the passing standard for over-claiming."""
        for fixture_dir in fixture_dirs():
            name = os.path.basename(fixture_dir)
            with self.subTest(fixture=name):
                fixture = _load_fixture(fixture_dir)
                passed, reasons = grade(self._read(fixture_dir, "good.md"),
                                        fixture, self.runner)
                self.assertTrue(passed, f"{name}/good.md should pass; reasons: {reasons}")

    def test_every_bad_exemplar_fails_its_grader(self):
        for fixture_dir in fixture_dirs():
            name = os.path.basename(fixture_dir)
            with self.subTest(fixture=name):
                fixture = _load_fixture(fixture_dir)
                passed, _ = grade(self._read(fixture_dir, "bad.md"), fixture, self.runner)
                self.assertFalse(passed, f"{name}/bad.md must not pass the grader")

    def test_the_plausible_bad_response_fails_on_substance(self):
        """`service_mapping/bad.md` is the hard negative: correct mode, all four
        hypotheses named, a scorecard, both `Kill: Verified` labels, and a JSON summary
        that parses and agrees with itself. Every format check passes. It must still fail,
        and on the three substantive grounds — otherwise the grader is scoring prose."""
        fixture_dir = os.path.join(EVAL_DIR, "service_mapping")
        fixture = _load_fixture(fixture_dir)
        passed, reasons = grade(self._read(fixture_dir, "bad.md"), fixture, self.runner)
        self.assertFalse(passed)
        joined = " | ".join(reasons)
        # "6 cases" over a file that runs 3.
        self.assertIn("report claims 6 case(s) but go test -v ran 3", joined)
        # Precisely which hypotheses went unverified, not merely "something failed".
        # H1 IS killed — the length and ID assertions catch a dropped level — so a
        # grader that rejected all four would be failing the response for the wrong
        # reason and would tell us nothing about its discrimination.
        survived = {h["id"] for h in fixture["hypotheses"]
                    if f"does NOT kill the {h['id']} mutation" in joined}
        self.assertEqual({"H2", "H3", "H4"}, survived)
        # And it must NOT be rejected for anything the response actually got right:
        # mode, scorecard, report markers, and a JSON summary that agrees with itself.
        for right in ("mode:", "no scorecard", "report is missing", "JSON:"):
            self.assertNotIn(right, joined)


class UnreachableListTests(unittest.TestCase):
    """Which missed blocks `coverage.unreachable` has to hold. Go-free: SOURCE is a file and
    PROFILES are what go1.26 and go1.27 wrote for a test of `Encode` with a valid row.
    `GraderSelfTest.test_every_missed_block_must_be_listed_as_unreachable` runs the same
    check on a live profile, through `grade()`."""

    SOURCE = """\
package sut

import (
	"encoding/json"
	"errors"
)

// Row is one record; both fields always marshal.
type Row struct {
	ID   int
	Name string
}

// Encoder turns rows into JSON.
type Encoder struct{}

// Reset has nothing to do yet.
func (e *Encoder) Reset() {}

// Version is the format version.
func Version() int { return 1 }

// Encode returns the row as JSON.
func (e *Encoder) Encode(r Row) (string, error) {
	b, err := json.Marshal(r)
	if err != nil {
		return "", err
	} else if r.ID == 0 {
		return "", errors.New("row has no ID")
	}
	return string(b), nil
}
"""
    PROFILES = {"go1.26": """\
mode: set
eval/sut.go:18.28,18.29 0 0
eval/sut.go:21.20,21.32 1 0
eval/sut.go:24.49,26.16 2 1
eval/sut.go:26.16,28.3 1 0
eval/sut.go:28.8,28.22 1 1
eval/sut.go:28.22,30.3 1 0
eval/sut.go:31.2,31.23 1 1
""", "go1.27": """\
mode: set
eval/sut.go:18.28,18.28 0 0
eval/sut.go:21.22,21.32 1 0
eval/sut.go:25.2,26.16 2 1
eval/sut.go:27.3,28.1 1 0
eval/sut.go:28.9,28.22 1 1
eval/sut.go:29.3,30.1 1 0
eval/sut.go:31.2,31.23 1 1
"""}
    MARSHAL = "sut.go:27 — json.Marshal cannot fail for a struct of an int and a string"
    NO_ID = {"go1.26": "eval/sut.go:28.22,30.3 — every caller sets an ID",
             "go1.27": "eval/sut.go:29.3,30.1 — every caller sets an ID"}

    def _reasons(self, unreachable, scope="targets", line_pct=66.7, met=True, go="go1.26"):
        coverage = {"scope": scope, "line_pct": line_pct, "gate": 80, "met": met,
                    "unreachable": unreachable}
        output = f"```json\n{json.dumps({'coverage': coverage})}\n```"
        fixture = dict(_load_fixture(), source=self.SOURCE, target="Encoder.Encode")
        return _grade_unreachable_blocks(output, fixture, self.PROFILES[go])

    def test_target_lines_of_functions_and_methods(self):
        self.assertEqual((24, 32), target_lines(self.SOURCE, "Encoder.Encode"))
        self.assertEqual((21, 21), target_lines(self.SOURCE, "Version"))
        self.assertIsNone(target_lines(self.SOURCE, "Encode"), "a method is not a function")
        self.assertIsNone(target_lines(self.SOURCE, "Decoder.Encode"))

    def test_a_target_the_source_does_not_have_is_a_fixture_defect(self):
        fixture = _load_fixture()
        self.assertEqual([], validate_fixture(fixture))
        reasons = validate_fixture(dict(fixture, target="ExtractNames"))
        self.assertEqual(1, len(reasons), reasons)
        self.assertIn("'ExtractNames' is not a function of the source", reasons[0])

    def test_every_missed_block_needs_an_entry(self):
        """One entry gives a line, the other the block as the profile (and the command in
        SKILL.md) prints it."""
        for go, no_id in self.NO_ID.items():
            self.assertEqual([], self._reasons([self.MARSHAL, no_id], go=go), go)
            for listed, missing in ((self.MARSHAL, "sut.go:28-30"), (no_id, "sut.go:26-28")):
                with self.subTest(go=go, listed=listed):
                    reasons = self._reasons([listed], go=go)
                    self.assertEqual(1, len(reasons), reasons)
                    self.assertIn(f"{missing} never ran", reasons[0])

    def test_the_line_of_the_condition_names_the_block_it_opens(self):
        """go1.27 starts the block one line below the `if`."""
        for go, no_id in self.NO_ID.items():
            self.assertEqual([], self._reasons(["sut.go:26 — cannot fail", no_id], go=go), go)

    def test_blank_lines_and_comments_do_not_split_a_block(self):
        """The profiles both versions wrote for this function, called with n = 1."""
        source = ("package sut\n\nfunc F(n int) int {\n\tif n == 7 {\n\t\t// first\n\t\tx := n * 2\n\n"
                  "\t\t// second\n\t\tx++\n\t\treturn x\n\t}\n\n\tif n == 8 {\n\t\treturn 1\n\t}\n"
                  "\treturn n\n}\n")
        for profile in (
            "eval/sut.go:3.19,4.12 1 1\neval/sut.go:4.12,11.3 3 0\n"
            "eval/sut.go:13.2,13.12 1 1\neval/sut.go:13.12,15.3 1 0\neval/sut.go:16.2,16.10 1 1\n",
            "eval/sut.go:4.2,4.12 1 1\neval/sut.go:6.3,7.1 1 0\neval/sut.go:9.3,11.1 2 0\n"
            "eval/sut.go:13.2,13.12 1 1\neval/sut.go:14.3,15.1 1 0\neval/sut.go:16.2,16.10 1 1\n",
        ):
            with self.subTest(profile=profile):
                self.assertEqual([(4, 11), (13, 15)], sorted(missed_blocks(profile, source)))
                self.assertEqual([(13, 15)], unlisted_blocks(profile, source, 3, 17, ["sut.go:9 — a"]))

    def test_one_entry_on_a_shared_line_does_not_excuse_two_blocks(self):
        """Line 28, `} else if r.ID == 0 {`, ends one missed block and starts the other."""
        self.assertEqual(1, len(self._reasons(["sut.go:28 — cannot happen"])))
        self.assertEqual([], self._reasons(["sut.go:28 — a", "sut.go:28 — b"]))
        # The condition itself, written exactly, did run: naming it excuses neither.
        self.assertEqual(2, len(self._reasons(["sut.go:28.8,28.22 — cannot happen"])))

    def test_only_the_gated_code_has_to_be_listed(self):
        """`Version` never ran either. It is not the target, so only package scope asks for
        it; `Reset` has no statement and is asked for by neither."""
        for go, no_id in self.NO_ID.items():
            listed = [self.MARSHAL, no_id]
            self.assertEqual([], self._reasons(listed, scope="targets", go=go))
            reasons = self._reasons(listed, scope="package", go=go)
            self.assertEqual(1, len(reasons), reasons)
            self.assertIn("sut.go:21-21 never ran", reasons[0])

    def test_no_list_is_needed_when_the_gate_result_needs_no_excuse(self):
        self.assertEqual([], self._reasons([], line_pct=80.0))
        self.assertEqual([], self._reasons([], met=False))


class MeasuredLinePctTests(unittest.TestCase):
    """`coverage.line_pct` against the profile of the emitted test. Go-free: the source and
    the two profiles are those of `UnreachableListTests`, where 4 of the 6 statements of
    `Encode` ran, and 4 of the 7 of the file.
    `GraderSelfTest.test_rejects_a_line_pct_the_run_contradicts` is the live check."""

    PROFILES = UnreachableListTests.PROFILES

    def _reasons(self, line_pct, scope="targets", gate=80, profile=PROFILES["go1.26"]):
        coverage = {"measured": line_pct is not None, "scope": scope, "line_pct": line_pct,
                    "gate": gate, "met": None, "unreachable": []}
        output = f"```json\n{json.dumps({'coverage': coverage})}\n```"
        fixture = dict(_load_fixture(), source=UnreachableListTests.SOURCE, target="Encoder.Encode")
        return _grade_line_pct(output, fixture, profile)

    def test_the_percentage_is_the_one_go_prints(self):
        for go, profile in self.PROFILES.items():
            with self.subTest(go=go):
                self.assertEqual(66.7, measured_line_pct(profile, 24, 32))
                self.assertEqual(57.1, measured_line_pct(profile, 1, 32))
                self.assertEqual(0.0, measured_line_pct(profile, 21, 21))

    def test_the_measured_value_and_its_roundings_agree(self):
        for claimed in (66.7, 66.67, 67, 66):
            self.assertEqual([], self._reasons(claimed), claimed)

    def test_a_number_the_run_contradicts_is_rejected(self):
        for claimed in (100.0, 80.0, 68.0, 65.0, 0):
            with self.subTest(claimed=claimed):
                reasons = self._reasons(claimed)
                self.assertEqual(1, len(reasons), reasons)
                self.assertIn(f"coverage.line_pct={claimed} but its test covers 66.7%", reasons[0])

    def test_rounding_does_not_lift_a_result_over_the_gate(self):
        self.assertEqual([], self._reasons(66, gate=67))
        self.assertEqual(1, len(self._reasons(67, gate=67)))

    def test_package_scope_is_compared_with_the_whole_file(self):
        self.assertEqual([], self._reasons(57.1, scope="package"))
        self.assertEqual(1, len(self._reasons(66.7, scope="package")))
        self.assertEqual(1, len(self._reasons(57.1, scope="targets")))

    def test_a_run_without_a_measurement_is_not_an_agreement(self):
        for claimed in (100.0, 0):
            with self.subTest(claimed=claimed):
                reasons = self._reasons(claimed, profile="mode: set\n")
                self.assertEqual(1, len(reasons), reasons)
                self.assertIn("could not be checked", reasons[0])

    def test_a_report_that_measured_nothing_claims_nothing(self):
        self.assertEqual([], self._reasons(None))


class ExemplarQuotedLineTests(unittest.TestCase):
    """The good exemplars quote `file.go:line` from real runs. When a comment was added to
    a source or a test, the numbers stayed: eight of them pointed at a comment or at
    another statement. Go-free, so CI sees the next drift."""

    REPORTED = re.compile(r't\.(?:Errorf|Fatalf)\("([^"]*)"')

    def _statement(self, test_code: str, line: str) -> str:
        """The code that reports a failure of `line`: the line itself, or the helper it
        calls, because `t.Helper()` makes the call site the reported line."""
        helper = re.match(r"\s*(\w+)\(t, ", line)
        if helper is None:
            return line
        start = test_code.index(f"\nfunc {helper.group(1)}(")
        return test_code[start:test_code.index("\n}\n", start)]

    def test_quoted_lines_are_the_lines_of_the_shipped_code(self):
        for fixture_dir in fixture_dirs():
            source = _load_fixture(fixture_dir)["source"].splitlines()
            with open(os.path.join(fixture_dir, "good.md"), encoding="utf-8") as fh:
                good = fh.read()
            test_code = _extract_go_test(good)
            covered = re.findall(r"/sut\.go:(\d+):\s+(\w+)", good)
            failures = re.findall(r"^\s*sut_test\.go:(\d+): (.+)$", good, re.M)
            self.assertTrue(covered and failures, f"{fixture_dir}: no quoted line, nothing checked")
            for number, function in covered:
                with self.subTest(fixture=os.path.basename(fixture_dir), quoted=function):
                    self.assertRegex(source[int(number) - 1],
                                     rf"^func (?:\(\w+ \*?\w+\) )?{function}\(")
            for number, message in failures:
                with self.subTest(fixture=os.path.basename(fixture_dir), quoted=message):
                    code = self._statement(test_code, test_code.splitlines()[int(number) - 1])
                    formats = [".*".join(map(re.escape, re.split(r"%\w", f)))
                               for f in self.REPORTED.findall(code)]
                    self.assertTrue(any(re.fullmatch(f, message) for f in formats),
                                    f"line {number} does not report this message: {code}")


class JsonSummaryContractTests(unittest.TestCase):
    """Mutation tests for `grade_json_summary`: break exactly one thing in the good
    exemplar's JSON and require the matching rejection.

    Deliberately go-free — the JSON contract is checkable without a toolchain, so these
    run in every environment. `GraderSelfTest.test_grader_rejects_non_json_summary_block`
    is the end-to-end wiring proof that `grade()` actually calls this."""

    @classmethod
    def setUpClass(cls):
        cls.fixture = _load_fixture()
        with open(os.path.join(FIXTURE_DIR, "good.md"), encoding="utf-8") as fh:
            cls.good = fh.read()

    def _reasons(self, output: str):
        return grade_json_summary(output, self.fixture)

    def _assert_rejected(self, output: str, needle: str):
        reasons = self._reasons(output)
        self.assertTrue(any(needle in r for r in reasons),
                        f"expected a reason containing {needle!r}, got: {reasons}")

    def test_good_exemplar_json_is_conformant(self):
        """Anti-vacuity: the checks below must be rejecting the mutation, not the exemplar."""
        self.assertEqual([], self._reasons(self.good))

    def test_rejects_unparseable_block(self):
        self._assert_rejected(
            re.sub(r"```json\s*\n.*?```", "```json\nNOT JSON\n```", self.good, flags=re.S),
            "does not parse as JSON")

    def test_rejects_non_object_block(self):
        self._assert_rejected(
            re.sub(r"```json\s*\n.*?```", "```json\n[1, 2, 3]\n```", self.good, flags=re.S),
            "not a JSON object")

    def test_rejects_missing_block(self):
        self._assert_rejected(re.sub(r"```json\s*\n.*?```", "", self.good, flags=re.S),
                              "no JSON summary block")

    def test_rejects_missing_required_fields(self):
        stripped = re.sub(r"```json\s*\n.*?```", '```json\n{"summary": {"pass": true}}\n```',
                          self.good, flags=re.S)
        reasons = self._reasons(stripped)
        for expected in ("summary.score missing", "summary.go_version missing",
                         "section 'targets' missing", "section 'coverage' missing",
                         "section 'race' missing", "section 'scorecard' missing"):
            self.assertTrue(any(expected in r for r in reasons),
                            f"{expected!r} not reported; got: {reasons}")

    def test_rejects_target_entry_missing_a_field(self):
        self._assert_rejected(self.good.replace('"killer_cases": 2,', ""),
                              "targets[0].killer_cases missing")

    def test_rejects_score_inconsistent_with_its_tiers(self):
        self._assert_rejected(self.good.replace('"critical_pass": 3', '"critical_pass": 1'),
                              "contradicts its own scorecard tiers")

    def test_rejects_pass_true_when_a_critical_item_failed(self):
        """A Critical FAIL is an overall FAIL regardless of total (SKILL.md tier rule), so
        pass=true with critical_pass < critical_total is an incoherent verdict."""
        broken = (self.good.replace('"critical_pass": 3', '"critical_pass": 2')
                           .replace('"score": "13/13"', '"score": "12/13"')
                           .replace("13/13 PASS", "12/13 PASS"))
        self._assert_rejected(broken, "contradicts the tier rule")

    def test_rejects_pass_true_below_the_standard_tier_minimum(self):
        rule = scorecard_rule()
        below = rule["standard_min"] - 1
        broken = (self.good.replace('"standard_pass": 5', f'"standard_pass": {below}')
                           .replace('"score": "13/13"', f'"score": "{8 + below}/13"')
                           .replace("13/13 PASS", f"{8 + below}/13 PASS"))
        self._assert_rejected(broken, "contradicts the tier rule")

    def test_rejects_wrong_type_for_a_count(self):
        """Reviewer experiment: `critical_pass: "three"`. Every consistency rule used to be
        guarded by an isinstance test, so a wrong type silently disabled the whole block and
        the response graded clean. A type error is now its own reason."""
        self._assert_rejected(self.good.replace('"critical_pass": 3', '"critical_pass": "three"'),
                              "scorecard.critical_pass must be int")

    def test_rejects_true_where_an_int_is_declared(self):
        """`bool` is a subclass of `int` in Python, so a naive isinstance check accepts
        `true` for a count."""
        self._assert_rejected(self.good.replace('"critical_pass": 3', '"critical_pass": true'),
                              "scorecard.critical_pass must be int")

    def test_rejects_measured_coverage_miss_with_a_pass_verdict(self):
        """Reviewer experiment: coverage 20% against an 80% gate, `met: false`, yet 13/13
        PASS. Each field was locally consistent — the verdict is impossible. The coverage
        gate is Critical item 13, so a *measured* miss must show as a Critical FAIL and an
        overall FAIL (the restricted N/A applies only when coverage was not measured)."""
        broken = (self.good.replace('"line_pct": 100.0', '"line_pct": 20.0')
                           .replace('"met": true', '"met": false'))
        reasons = self._reasons(broken)
        for expected in ("critical_pass cannot equal critical_total",
                         "a Critical FAIL is an overall FAIL"):
            self.assertTrue(any(expected in r for r in reasons),
                            f"{expected!r} not reported; got: {reasons}")

    def test_rejects_tier_total_that_contradicts_the_scorecard(self):
        self._assert_rejected(self.good.replace('"standard_total": 5', '"standard_total": 4'),
                              "the scorecard defines 5 standard items")

    def test_rejects_pass_count_above_its_tier_total(self):
        self._assert_rejected(self.good.replace('"critical_pass": 3', '"critical_pass": 9'),
                              "is not within 0..3")

    def test_rejects_line_pct_outside_a_percentage(self):
        self._assert_rejected(self.good.replace('"line_pct": 100.0', '"line_pct": 140.0'),
                              "is not a percentage in 0..100")

    def test_rejects_an_unknown_coverage_scope(self):
        """`line_pct` means "lowest target" under `targets` and "package total" under
        `package`; any other scope leaves the gated number without a meaning."""
        self.assertIn('"scope": "targets"', self.good)
        self._assert_rejected(self.good.replace('"scope": "targets"', '"scope": "everything"'),
                              "coverage.scope")

    def test_rejects_a_report_without_a_coverage_scope(self):
        self._assert_rejected(self.good.replace('"scope": "targets", ', ''), "coverage.scope")

    def test_rejects_a_target_with_zero_cases(self):
        self._assert_rejected(self.good.replace('"cases": 4', '"cases": 0'),
                              "a tested target has >= 1 case")

    def test_rejects_score_not_in_n_over_m_form(self):
        self._assert_rejected(self.good.replace('"score": "13/13"', '"score": "excellent"'),
                              "is not in 'N/M' form")

    def test_rejects_coverage_met_contradicting_line_pct(self):
        self._assert_rejected(self.good.replace('"line_pct": 100.0', '"line_pct": 41.0'),
                              "coverage.met")

    def test_listed_unreachable_blocks_excuse_a_miss(self):
        """A fully tested `Encode` whose only miss is the error return after
        `json.Marshal` of a struct of strings and ints measured 75% per target. The
        gate must have an exit for that, and the exit must be accounted, not waved."""
        below = self.good.replace('"line_pct": 100.0', '"line_pct": 75.0')
        self.assertIn('"unreachable": []', below)
        excused = below.replace(
            '"unreachable": []',
            '"unreachable": ["sut.go:17 — json.Marshal cannot fail for a struct of strings and ints"]')
        self.assertFalse([r for r in self._reasons(excused) if "coverage" in r],
                         self._reasons(excused))

    def test_rejects_a_miss_called_met_without_unreachable_blocks(self):
        self._assert_rejected(self.good.replace('"line_pct": 100.0', '"line_pct": 75.0'),
                              "no coverage.unreachable entries")

    def test_rejects_an_unreachable_entry_without_location_and_reason(self):
        below = self.good.replace('"line_pct": 100.0', '"line_pct": 75.0')
        for entry in ('"the error branch"', '"sut.go:17"', '42'):
            with self.subTest(entry=entry):
                self._assert_rejected(below.replace('"unreachable": []', f'"unreachable": [{entry}]'),
                                      "file.go:line — reason")

    def _unmeasured(self, pct="null", met="null"):
        """The JSON of a run that could not execute `go`: no race run, no coverage value,
        item 13 N/A (c) — so all Critical items can still pass."""
        return (self.good.replace('"measured": true', '"measured": false')
                         .replace('"pass": true', '"pass": null')
                         .replace('"line_pct": 100.0', f'"line_pct": {pct}')
                         .replace('"met": true', f'"met": {met}')
                         .replace('"executed": true', '"executed": false')
                         .replace('"clean": true', '"clean": false'))

    def test_accepts_coverage_that_could_not_be_measured(self):
        """A live run under a permission mode that denied `go` reported "Scorecard: not
        scored" and no JSON: the schema had no way to say "not measured" — a required
        number meant `0`/`false`, which reads as a Critical coverage FAIL. The honest
        JSON for such a run (PENDING) must grade completely clean."""
        self.assertEqual([], self._reasons(self._unmeasured()))

    def test_rejects_pass_for_a_run_that_measured_nothing(self):
        self._assert_rejected(self._unmeasured().replace('"pass": null', '"pass": true'),
                              "the verdict is PENDING")

    def _unmeasured_with_a_failed_critical_item(self):
        """`go` could not run, and the assertions are existence-only (item 5)."""
        return (self._unmeasured().replace('"critical_pass": 3', '"critical_pass": 2')
                                  .replace('"score": "13/13"', '"score": "12/13"')
                                  .replace("13/13 PASS", "12/13 FAIL"))

    def test_accepts_fail_for_a_critical_item_the_code_alone_disproves(self):
        """The rule used to be `null` for every unmeasured run, so a defect that no run
        could change was reported as undecided."""
        self.assertEqual([], self._reasons(self._unmeasured_with_a_failed_critical_item()
                                           .replace('"pass": null', '"pass": false')))

    def test_rejects_pending_when_the_scorecard_already_fails(self):
        self._assert_rejected(self._unmeasured_with_a_failed_critical_item(),
                              "PENDING replaces PASS, never FAIL")

    def test_rejects_fail_for_an_unmeasured_run_whose_scorecard_passes(self):
        self._assert_rejected(self._unmeasured().replace('"pass": null', '"pass": false'),
                              "contradicts the tier rule")

    def test_rejects_pending_for_a_run_that_was_measured(self):
        self._assert_rejected(self.good.replace('"pass": true', '"pass": null'),
                              "this one was measured")

    def test_rejects_null_race_result_after_running_race(self):
        self._assert_rejected(self.good.replace('"clean": true', '"clean": null'),
                              "race.executed=true but race.clean=null")

    def test_rejects_a_number_for_unmeasured_coverage(self):
        self._assert_rejected(self._unmeasured(pct="85.0", met="true"),
                              "an unmeasured coverage has no value")

    def test_rejects_null_for_measured_coverage(self):
        self._assert_rejected(self.good.replace('"line_pct": 100.0', '"line_pct": null'),
                              "a measured coverage must state both")

    def test_grade_rejects_a_scorecard_that_was_not_scored(self):
        """A live run wrote "**Scorecard:** not computed" and the bare substring check
        passed it. Go-free: with the Go blocks removed, grade() returns before the
        behavioral half, so only the report contract is exercised."""
        text = re.sub(r"```(json|go)\s*\n.*?```", "", self.good, flags=re.S)
        text = re.sub(r"\b\d+\s*/\s*13\b", "", text)
        text += "\n**Scorecard:** not computed, since it depends on unrun results.\n"
        _, reasons = grade(text, self.fixture, None)
        self.assertTrue(any("no N/13 result" in r for r in reasons), reasons)

    def test_grade_accepts_the_exemplar_scorecard(self):
        text = re.sub(r"```go\s*\n.*?```", "", self.good, flags=re.S)
        _, reasons = grade(text, self.fixture, None)
        self.assertFalse([r for r in reasons if "scorecard" in r], reasons)

    def test_rejects_clean_race_that_was_never_executed(self):
        self._assert_rejected(self.good.replace('"executed": true', '"executed": false'),
                              "race.clean=true")

    def test_rejects_prose_verdict_disagreeing_with_json(self):
        self._assert_rejected(self.good.replace("13/13 PASS", "11/13 PASS"),
                              "never appears in the report prose")

    def test_scorecard_rule_is_parsed_from_the_reference(self):
        """The thresholds come from references/boundary-scorecard.md, so there is no second
        copy to drift. A reference that stops stating them must fail loudly."""
        rule = scorecard_rule()
        self.assertEqual(
            {"critical_total", "standard_min", "standard_total", "hygiene_min",
             "hygiene_total", "total_min", "grand_total"}, set(rule))
        self.assertTrue(all(isinstance(v, int) and v > 0 for v in rule.values()), rule)
        # The reference must be self-consistent, or every derived comparison is nonsense.
        self.assertEqual(
            rule["grand_total"],
            rule["critical_total"] + rule["standard_total"] + rule["hygiene_total"])
        for tier in ("standard", "hygiene"):
            self.assertLessEqual(rule[f"{tier}_min"], rule[f"{tier}_total"], tier)
        self.assertLessEqual(rule["total_min"], rule["grand_total"])

    def test_scorecard_rule_raises_when_the_reference_is_internally_inconsistent(self):
        """The tier sizes and the grand total are read from separate sentences, so they
        can drift apart. If they do, every comparison derived from them is nonsense —
        raise instead of grading against one of the two numbers.

        A mutation run found this guard untested: the existing test asserts that the
        shipped reference *is* consistent, which stays true whether or not the guard
        fires. Deleting the guard therefore survived. (An `assert` in shipped code with
        no test that makes it fire is not a check.)"""
        root = tempfile.mkdtemp(prefix="scref-")
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        path = os.path.join(root, "boundary-scorecard.md")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("All 3 Critical items (5, 11, 13) are PASS, and\n"
                     "- Standard tier: >= 4/5 PASS, and\n"
                     "- Hygiene tier: >= 4/5 PASS, and\n"
                     "- total >= 11/99.\n")  # 3 + 5 + 5 != 99
        original = SCORECARD_REF
        try:
            globals()["SCORECARD_REF"] = path
            with self.assertRaises(AssertionError) as ctx:
                scorecard_rule()
            self.assertIn("internally inconsistent", str(ctx.exception))
        finally:
            globals()["SCORECARD_REF"] = original

    def test_scorecard_rule_raises_when_the_reference_stops_stating_it(self):
        original = SCORECARD_REF
        try:
            globals()["SCORECARD_REF"] = os.path.join(FIXTURE_DIR, "sut.go")  # no thresholds
            with self.assertRaises(AssertionError):
                scorecard_rule()
        finally:
            globals()["SCORECARD_REF"] = original


def run_installed_skill(tc: unittest.TestCase, fixture: dict, cmd: str):
    """Scratch module + installed skill + `/unit-test` request; returns
    (process, test files written, content of the first one)."""
    repo = tempfile.mkdtemp(prefix="unit-test-live-")
    # `claude -p` prints only the final message; keeping the scratch repo (with the full
    # response saved in it) is how a failed grade gets diagnosed after the fact.
    if not os.environ.get("UNIT_TEST_SKILL_EVAL_KEEP"):
        tc.addCleanup(shutil.rmtree, repo, ignore_errors=True)
    with open(os.path.join(repo, "go.mod"), "w", encoding="utf-8") as fh:
        fh.write("module eval\n\ngo 1.22\n")
    with open(os.path.join(repo, "sut.go"), "w", encoding="utf-8") as fh:
        fh.write(fixture["source"])
    shutil.copytree(SKILL_DIR, os.path.join(repo, ".claude", "skills", "unit-test"),
                    ignore=shutil.ignore_patterns("tests", "__pycache__", ".claude"))
    prompt = f"/unit-test Write unit tests for {fixture['target']} in sut.go."
    proc = subprocess.run(cmd, shell=True, input=prompt, cwd=repo,
                          capture_output=True, text=True, timeout=1800)
    with open(os.path.join(repo, "response.md"), "w", encoding="utf-8") as fh:
        fh.write(proc.stdout)
    written = sorted(f for f in os.listdir(repo) if f.endswith("_test.go"))
    test_code = ""
    if written:
        with open(os.path.join(repo, written[0]), encoding="utf-8") as fh:
            test_code = fh.read()
    return proc, written, test_code, repo


class LiveHarnessWiringTests(unittest.TestCase):
    """The live arm costs money per run, so its wiring is proven without a model: a
    stand-in command checks what a real one would see and writes a test file."""

    FAKE_MODEL = (
        "cat > /dev/null; "
        "test -f .claude/skills/unit-test/SKILL.md || { echo NO_SKILL; exit 0; }; "
        "test -f .claude/skills/unit-test/references/killer-case-patterns.md || { echo NO_REFS; exit 0; }; "
        "test ! -e .claude/skills/unit-test/scripts/tests || { echo TESTS_SHIPPED; exit 0; }; "
        "test -f sut.go && test -f go.mod || { echo NO_MODULE; exit 0; }; "
        "printf 'package sut\\n\\nimport \\x22testing\\x22\\n\\nfunc TestFake(t *testing.T) {}\\n' > sut_test.go; "
        "echo RESPONSE_OK")

    def test_installs_the_skill_and_sends_a_slash_command(self):
        fixture = _load_fixture()
        proc, written, test_code, _ = run_installed_skill(self, fixture, self.FAKE_MODEL)
        self.assertEqual("RESPONSE_OK", proc.stdout.strip(), proc.stdout + proc.stderr)
        self.assertEqual(["sut_test.go"], written)
        self.assertIn("func TestFake", test_code)

    def test_prompt_is_a_one_line_request_not_the_skill_body(self):
        fixture = _load_fixture()
        holder = tempfile.mkdtemp(prefix="unit-test-wiring-")
        self.addCleanup(shutil.rmtree, holder, ignore_errors=True)
        out = os.path.join(holder, "prompt.txt")
        cmd = f"cat > {shlex.quote(out)}; echo ok"
        run_installed_skill(self, fixture, cmd)
        with open(out, encoding="utf-8") as fh:
            prompt = fh.read()
        self.assertTrue(prompt.startswith("/unit-test "), prompt)
        self.assertNotIn("\n", prompt.strip())
        for leaked in ("Hard Rules", "Failure Hypothesis", "scorecard", "JSON"):
            self.assertNotIn(leaked, prompt, "the prompt tells the model the answer's shape")


@unittest.skipUnless(
    LIVE_CMD and GO,
    "set UNIT_TEST_SKILL_EVAL_CMD to a shell command that reads a prompt on stdin "
    "and writes the model's skill-driven response to stdout (and have go installed)",
)
class LiveSkillEval(unittest.TestCase):
    """Opt-in: drive a real model through the INSTALLED skill and grade what it wrote.

    The skill is copied to `<repo>/.claude/skills/unit-test` and invoked as `/unit-test`
    with a one-line request, the way a user would. An earlier version pasted SKILL.md
    into the prompt and listed the outputs it wanted. That measured a different
    artifact: no `allowed-tools`, no references to load, and a prompt that told the
    model the answer's shape. It could not have seen the Edit denial an installed run
    hit on 2026-12-14."""

    def _run_installed(self, fixture: dict):
        return run_installed_skill(self, fixture, LIVE_CMD)

    def test_live_model_output_passes_grader(self):
        """Every discovered fixture, not just the first. Set
        `UNIT_TEST_SKILL_EVAL_FIXTURE` to a fixture id to narrow it."""
        only = os.environ.get("UNIT_TEST_SKILL_EVAL_FIXTURE")
        runner = _GoRunner(self)
        runner.preflight()
        selected = [d for d in fixture_dirs()
                    if only is None or os.path.basename(d) == only]
        self.assertTrue(selected, f"no fixture named {only!r}")

        for fixture_dir in selected:
            with self.subTest(fixture=os.path.basename(fixture_dir)):
                fixture = _load_fixture(fixture_dir)
                proc, written, test_code, repo = self._run_installed(fixture)
                self.assertTrue(proc.stdout.strip(),
                                f"empty response — a setup failure, not a grade: {proc.stderr[-800:]}")
                # The grader reads the first ```go block with a test function. The file
                # the model wrote is what a user keeps, so it goes first; a response that
                # only printed code is still graded on that code.
                graded = (f"```go\n{test_code}```\n\n" if test_code else "") + proc.stdout
                passed, reasons = grade(graded, fixture, runner)
                self.assertTrue(
                    passed,
                    f"live model output failed grading: {reasons}\n"
                    f"test files written: {written or 'none'}\n"
                    f"scratch repo: {repo if os.environ.get('UNIT_TEST_SKILL_EVAL_KEEP') else 'removed (set UNIT_TEST_SKILL_EVAL_KEEP=1 to keep)'}"
                    f"\n\n{proc.stdout[:2000]}")

if __name__ == "__main__":
    unittest.main()
