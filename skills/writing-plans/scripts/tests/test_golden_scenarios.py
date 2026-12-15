"""Golden fixture tests for writing-plans.

Every plan the skill ships — golden/*.json fixtures, the GOOD/BAD blocks in
references/golden-scenarios.md, and the template skeletons — is graded by the same
scripts/lint_plan.py the skill tells the model to run. A PASS fixture must produce no finding;
a FAIL fixture must produce exactly the rule IDs it declares, and those IDs must exist in the
linter's live rule list. Pure text checks — no network, no model.
"""

import glob
import importlib.util
import json
import os
import re
import sys

import pytest

TESTS_DIR = os.path.dirname(__file__)
SKILL_DIR = os.path.abspath(os.path.join(TESTS_DIR, "..", ".."))
GOLDEN_DIR = os.path.join(TESTS_DIR, "golden")
REFS = os.path.join(SKILL_DIR, "references")
SCRIPT = os.environ.get("LINT_PLAN_SCRIPT", os.path.join(SKILL_DIR, "scripts", "lint_plan.py"))


def _load_linter():
    spec = importlib.util.spec_from_file_location("lint_plan_golden", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


LP = _load_linter()


def load_golden_fixtures():
    fixtures = []
    for path in sorted(glob.glob(os.path.join(GOLDEN_DIR, "*.json"))):
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            data["_fixture_file"] = os.path.basename(path)
            fixtures.append(data)
    return fixtures


FIXTURES = load_golden_fixtures()
FIXTURE_IDS = [f["_fixture_file"] for f in FIXTURES]
PASSING = [f for f in FIXTURES if f["expected_result"] == "PASS"]
FAILING = [f for f in FIXTURES if f["expected_result"] == "FAIL"]


def lint_rules(text, **kw):
    return sorted({f.rule for f in LP.lint_text(text, **kw)})


@pytest.fixture(params=FIXTURES, ids=FIXTURE_IDS)
def golden_fixture(request):
    return request.param


class TestGoldenScenarios:
    def test_fixture_has_required_fields(self, golden_fixture):
        for field in ["scenario", "mode", "expected_result", "plan_text"]:
            assert field in golden_fixture, f"{golden_fixture['_fixture_file']} missing {field}"
        assert golden_fixture["expected_result"] in ("PASS", "FAIL")

    def test_must_contain_patterns_present(self, golden_fixture):
        for pattern in golden_fixture.get("must_contain_patterns", []):
            assert re.search(pattern, golden_fixture["plan_text"]), pattern

    def test_must_not_contain_patterns_absent(self, golden_fixture):
        for pattern in golden_fixture.get("must_not_contain_patterns", []):
            assert not re.search(pattern, golden_fixture["plan_text"]), pattern

    def test_declared_mode_matches_the_text(self, golden_fixture):
        text, mode = golden_fixture["plan_text"], golden_fixture["mode"]
        if golden_fixture["expected_result"] == "FAIL" and "C1" in golden_fixture["expected_failures"]:
            pytest.skip("this fixture's defect is the missing mode line")
        if mode == "SKIP":
            assert "SKIP" in text and not LP.MODE_RE.search(text)
        else:
            m = LP.MODE_RE.search(text)
            assert m and (m.group(1) or m.group(2)) == mode


class TestFixturesGradedByTheLinter:
    @pytest.mark.parametrize("fx", PASSING, ids=[f["_fixture_file"] for f in PASSING])
    def test_passing_fixture_has_no_findings(self, fx):
        found = LP.lint_text(fx["plan_text"])
        assert found == [], [f.as_dict() for f in found]

    @pytest.mark.parametrize("fx", FAILING, ids=[f["_fixture_file"] for f in FAILING])
    def test_failing_fixture_reports_exactly_its_declared_rules(self, fx):
        assert lint_rules(fx["plan_text"]) == sorted(fx["expected_failures"])

    @pytest.mark.parametrize("fx", FAILING, ids=[f["_fixture_file"] for f in FAILING])
    def test_declared_rules_exist_in_the_live_rule_list(self, fx):
        unknown = set(fx["expected_failures"]) - set(LP.RULES)
        assert not unknown, f"{fx['_fixture_file']} cites rules the linter does not have: {unknown}"
        reasons = fx.get("failure_reasons", [])
        assert [r.split(":")[0] for r in reasons] == fx["expected_failures"], "one reason per rule, same order"

    def test_every_rule_is_expected_by_some_failing_fixture(self):
        covered = set().union(*(f["expected_failures"] for f in FAILING))
        assert covered == set(LP.RULES), f"rules without a failing fixture: {set(LP.RULES) - covered}"

    def test_both_outcomes_present(self):
        assert len(PASSING) >= 8 and len(FAILING) >= 5


def golden_blocks(kind):
    text = open(os.path.join(REFS, "golden-scenarios.md"), encoding="utf-8").read()
    return [(text[: m.start()].count("\n") + 1, m.group(1))
            for m in re.finditer(rf"^### {kind}[^\n]*\n```markdown\n(.*?)\n```", text, re.MULTILINE | re.DOTALL)]


class TestGoldenScenarioExamples:
    def test_every_example_block_was_extracted(self):
        text = open(os.path.join(REFS, "golden-scenarios.md"), encoding="utf-8").read()
        assert len(golden_blocks("GOOD")) == len(re.findall(r"^### GOOD", text, re.MULTILINE)) == 6
        assert len(golden_blocks("BAD")) == len(re.findall(r"^### BAD", text, re.MULTILINE)) == 6

    @pytest.mark.parametrize("line,block", golden_blocks("GOOD"), ids=lambda v: f"L{v}" if isinstance(v, int) else "")
    def test_good_example_passes_the_linter(self, line, block):
        found = LP.lint_text(block, excerpt=True)
        assert found == [], f"GOOD example at golden-scenarios.md:{line}: {[f.as_dict() for f in found]}"

    @pytest.mark.parametrize("line,block", golden_blocks("BAD"), ids=lambda v: f"L{v}" if isinstance(v, int) else "")
    def test_bad_example_fails_the_linter(self, line, block):
        assert lint_rules(block, excerpt=True), f"BAD example at golden-scenarios.md:{line} passes every check"


def skeletons():
    out = []
    for path in sorted(glob.glob(os.path.join(REFS, "plan-templates", "*.md"))):
        text = open(path, encoding="utf-8").read()
        found = re.findall(r"^## Skeleton[^\n]*\n\n```markdown\n(.*?)\n```", text, re.MULTILINE | re.DOTALL)
        out.append((os.path.basename(path), found))
    return out


class TestTemplateSkeletons:
    @pytest.mark.parametrize("name,found", skeletons(), ids=[s[0] for s in skeletons()])
    def test_each_template_has_one_skeleton(self, name, found):
        assert len(found) == 1

    @pytest.mark.parametrize("name,found", skeletons(), ids=[s[0] for s in skeletons()])
    def test_skeleton_passes_in_template_mode(self, name, found):
        assert LP.lint_text(found[0], template=True) == []

    @pytest.mark.parametrize("name,found", [s for s in skeletons() if re.search(r"<[a-z]", s[1][0])],
                             ids=[s[0] for s in skeletons() if re.search(r"<[a-z]", s[1][0])])
    def test_copied_unfilled_skeleton_fails(self, name, found):
        assert "C7" in lint_rules(found[0]), "a plan that keeps <slots> must not pass"


class TestDegradedModePlans:
    @pytest.fixture(params=[f for f in FIXTURES if f.get("degraded", False)],
                    ids=[f["_fixture_file"] for f in FIXTURES if f.get("degraded", False)])
    def degraded_fixture(self, request):
        return request.param

    def test_declares_degraded_mode(self, degraded_fixture):
        assert re.search(r"[Dd]egraded", degraded_fixture["plan_text"])

    def test_uses_speculative_labels(self, degraded_fixture):
        assert re.search(r"\[Speculative\]", degraded_fixture["plan_text"])

    def test_still_declares_risk(self, degraded_fixture):
        assert LP.RISK_RE.search(degraded_fixture["plan_text"]), "Degraded mode still runs Gate 4"
