"""Contract tests: the prose, the schema and the scripts must say the same thing.

Every second copy in this skill is checked against the code it describes — the routing
table against route.RULES, the status table against verdict.STATUSES, the schema
against real verdict output — because a second copy that nothing checks drifts.
"""
from __future__ import annotations

import importlib.util
import json
import re
import sys
import subprocess
import unittest
from pathlib import Path


def load():
    spec = importlib.util.spec_from_file_location("gvl_testlib", Path(__file__).with_name("gvl_testlib.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


T = load()
SKILL = (T.SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
REF = T.SKILL_DIR / "references"
SCHEMA = json.loads((REF / "verdict-schema.json").read_text())


def frontmatter() -> dict:
    m = re.match(r"^---\n(.*?)\n---\n", SKILL, re.S)
    assert m, "SKILL.md has no frontmatter"
    out = {}
    for line in m.group(1).splitlines():
        k, _, v = line.partition(":")
        out[k.strip()] = v.strip()
    return out


def section(title: str) -> str:
    m = re.search(rf"^## {re.escape(title)}\n(.*?)(?=^## |\Z)", SKILL, re.S | re.M)
    assert m, f"SKILL.md has no '## {title}' section"
    return m.group(1)


def table_rows(text: str) -> list[list[str]]:
    rows = []
    for line in text.splitlines():
        if line.startswith("|") and not re.match(r"^\|[\s|:-]+\|$", line):
            rows.append([c.strip() for c in line.strip().strip("|").split("|")])
    return rows[1:]  # drop the header


def code_value(expr: str):
    return json.loads(T.pyeval(f"import json, route, run_check, verdict\nprint(json.dumps({expr}))"))


def validate(instance, schema, path="$") -> list[str]:
    """A small JSON Schema subset validator (type, const, enum, pattern, required,
    properties, additionalProperties, items, minimum) — enough for this schema, and no
    third-party dependency."""
    errs = []
    types = schema.get("type")
    if types is not None:
        names = types if isinstance(types, list) else [types]
        py = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}
        ok = any((t == "integer" and isinstance(instance, int) and not isinstance(instance, bool))
                 or (t in py and isinstance(instance, py[t])) for t in names)
        if not ok:
            return [f"{path}: {instance!r} is not {names}"]
    if "const" in schema and instance != schema["const"]:
        errs.append(f"{path}: {instance!r} != const {schema['const']!r}")
    if "enum" in schema and instance not in schema["enum"]:
        errs.append(f"{path}: {instance!r} not in {schema['enum']}")
    if "pattern" in schema and isinstance(instance, str) and not re.search(schema["pattern"], instance):
        errs.append(f"{path}: {instance!r} does not match {schema['pattern']}")
    if "minimum" in schema and isinstance(instance, int) and instance < schema["minimum"]:
        errs.append(f"{path}: {instance} < {schema['minimum']}")
    if isinstance(instance, dict):
        for k in schema.get("required", []):
            if k not in instance:
                errs.append(f"{path}: missing {k}")
        props = schema.get("properties", {})
        for k, v in instance.items():
            if k in props:
                errs.extend(validate(v, props[k], f"{path}.{k}"))
            elif schema.get("additionalProperties") is False:
                errs.append(f"{path}: unexpected key {k}")
    if isinstance(instance, list) and "items" in schema:
        for i, item in enumerate(instance):
            errs.extend(validate(item, schema["items"], f"{path}[{i}]"))
    return errs


class FrontmatterTests(unittest.TestCase):
    def test_name_matches_directory(self):
        self.assertEqual("go-verify-lead", frontmatter()["name"])
        self.assertEqual("go-verify-lead", T.SKILL_DIR.name)

    def test_description_says_when_and_when_not(self):
        d = frontmatter()["description"]
        self.assertIn("Use when", d)
        self.assertIn("NOT for", d)

    def test_recorder_is_not_pre_approved(self):
        """run_check.py executes the command it is handed; pre-approving it would
        pre-approve `run_check.py ... -- <anything>`."""
        tools = frontmatter()["allowed-tools"]
        self.assertNotIn("run_check", tools)
        self.assertIn("Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/route.py*)", tools)
        self.assertIn("Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/verdict.py*)", tools)
        for broad in ("Bash,", "Bash(*)", "Bash(python3*)", "Bash(python3 *)", "Bash(go*)", "Bash(make*)"):
            self.assertNotIn(broad, tools + ",", f"{broad} would auto-approve arbitrary commands")


    def test_the_dispatch_hook_is_declared_and_points_at_the_recorder(self):
        block = re.match(r"^---\n(.*?)\n---\n", SKILL, re.S).group(1)
        hooks = block[block.index("\nhooks:"):]
        self.assertRegex(hooks, r'PostToolUse:\n\s+- matcher: "Agent\|Task\|Skill"\n')
        command = re.search(r"command: '(.*)'", hooks).group(1)
        self.assertEqual('python3 "${CLAUDE_PLUGIN_ROOT}/scripts/record_dispatch.py"', command)
        self.assertTrue((T.SCRIPTS / "record_dispatch.py").is_file())
        # A frontmatter that is not valid YAML stops the skill loading at all. PyYAML is not in
        # every interpreter; check with the first one that has it.
        for py in (sys.executable, "/usr/bin/python3"):
            probe = subprocess.run([py, "-c", "import sys, yaml, json; print(json.dumps(yaml.safe_load(sys.stdin.read())))"],
                                   input=block, capture_output=True, text=True)
            if probe.returncode == 0:
                parsed = json.loads(probe.stdout)
                [entry] = parsed["hooks"]["PostToolUse"]
                self.assertEqual("Agent|Task|Skill", entry["matcher"])
                self.assertEqual([{"type": "command", "command": command}], entry["hooks"])
                return
        self.skipTest("no interpreter with PyYAML to parse the frontmatter")

    def test_review_evidence_names_go_review_leads_always_dispatched_agents(self):
        evidence = json.loads(T.pyeval("import json, _state\nprint(json.dumps(_state.REVIEW_EVIDENCE))"))
        kind, agents = evidence["go-review"]
        self.assertEqual("agent", kind)
        lead = (T.SKILL_DIR.parent / "go-review-lead" / "SKILL.md").read_text(encoding="utf-8")
        lite = next(line for line in lead.splitlines() if line.startswith("| **Lite**"))
        self.assertIn("always-dispatch", lite)
        agent_dir = T.SKILL_DIR.parents[1] / "outputexample" / "go-review-lead" / "agents"
        for agent in agents:
            self.assertIn(agent, lite, f"go-review-lead no longer always dispatches {agent}")
            self.assertTrue((agent_dir / f"{agent}.md").is_file(), agent)
        self.assertEqual(["skill", ["security-review"]], evidence["security-review"])


class RoutingTableTests(unittest.TestCase):
    def test_reference_table_is_route_rules_exactly(self):
        rules = code_value("[[r.rid, r.skill, r.policy, r.kind, r.scope, r.trigger] for r in route.RULES]")
        doc = table_rows((REF / "routing-rules.md").read_text(encoding="utf-8"))
        # id and skill are wrapped in backticks; the trigger text keeps its inline code.
        doc = [[row[0].strip("`"), row[1].strip("`"), *row[2:]] for row in doc]
        self.assertEqual(rules, doc, "references/routing-rules.md drifted from route.RULES — regenerate it")

    def test_every_routed_skill_exists_in_this_repository(self):
        skills = {r[0] for r in code_value("[[r.skill] for r in route.RULES]")}
        missing = [s for s in skills if not (T.SKILL_DIR.parent / s / "SKILL.md").is_file()]
        self.assertFalse(missing, f"routes to skills that do not exist: {missing}")


class CheckKindTests(unittest.TestCase):
    def test_check_kinds_reference_covers_every_kind(self):
        kinds = code_value("list(run_check.KINDS)")
        rows = {r[0].strip("`") for r in table_rows((REF / "check-kinds.md").read_text())}
        for k in [*kinds, "advisory", "waiver"]:
            self.assertIn(k, rows)

    def test_waiver_minimum_is_stated_where_it_is_enforced(self):
        n = code_value("run_check.MIN_REASON")
        self.assertIn(f"{n} characters", (REF / "check-kinds.md").read_text())
        self.assertIn(f"≥ {n} characters", section("Hard Rules"))


class StatusTableTests(unittest.TestCase):
    def test_skill_status_table_is_the_verdict_statuses(self):
        statuses = code_value("list(verdict.STATUSES)")
        blocking = set(code_value("sorted(verdict.BLOCKING)"))
        rows = table_rows(section("Workflow").split("statuses:")[1])
        documented = {}
        for status_cell, blocks, _ in rows:
            for s in re.findall(r"`([a-z-]+)`", status_cell):
                documented[s] = blocks
        self.assertEqual(set(statuses), set(documented), "SKILL.md status table drifted from verdict.STATUSES")
        for s, blocks in documented.items():
            self.assertEqual("yes" if s in blocking else "no", blocks, f"status {s}: blocking column is wrong")

    def test_schema_enums_are_the_code_enums(self):
        statuses = code_value("list(verdict.STATUSES)")
        item = SCHEMA["properties"]["checks"]["items"]["properties"]
        self.assertEqual(statuses, item["status"]["enum"])
        kinds = sorted(set(code_value("[r.kind for r in route.RULES]")))
        self.assertEqual(kinds, sorted(item["kind"]["enum"]))
        summary = SCHEMA["properties"]["summary"]["required"]
        self.assertEqual(set(statuses) | {"checks", "required", "expected", "extra_failures"}, set(summary))


class SchemaAgainstRealOutputTests(unittest.TestCase):
    def test_docs_only_verdict_matches_the_schema(self):
        repo = T.Repo()
        self.addCleanup(repo.cleanup)
        repo.write("README.md", "a\n")
        repo.commit("base")
        repo.write("README.md", "b\n")
        repo.route()
        rc, v = repo.verdict()
        self.assertEqual(0, rc)
        self.assertEqual([], validate(v, SCHEMA))

    @unittest.skipUnless(T.GO, "requires the go toolchain")
    def test_full_verdict_with_every_status_family_matches_the_schema(self):
        repo = T.Repo()
        self.addCleanup(repo.cleanup)
        repo.write("calc/calc.go", T.clamp(upper=False))
        repo.commit("base")
        repo.write("calc/calc.go", T.clamp(upper=True))
        repo.write("calc/calc_test.go", T.CLAMP_TEST)
        repo.route()
        repo.run_check("--id", "unit-test:./calc", "--kind", "go-test", "--", "go", "test", "-count=1", "-v", "./calc")
        repo.run_check("--id", "vet", "--kind", "cmd", "--", "false")
        repo.run_check("--id", "kill:./calc", "--waive", "illustrating a waiver in the schema test")
        repo.review()
        repo.run_check("--id", "go-review", "--advisory", "0 High")
        repo.run_check("--id", "extra", "--kind", "cmd", "--", "true")
        rc, v = repo.verdict()
        self.assertEqual(1, rc)
        self.assertEqual([], validate(v, SCHEMA))
        self.assertEqual({"pass", "fail", "missing", "waived", "advisory"},
                         {c["status"] for c in v["checks"]})

    def test_the_validator_rejects_a_broken_verdict(self):
        """The schema check above is only worth something if the validator can fail."""
        bad = {"schema_version": 1, "tool": "go-verify-lead", "verified": "yes"}
        self.assertTrue(validate(bad, SCHEMA))


class ScriptsAndRegressionTests(unittest.TestCase):
    def test_skill_documents_each_script_with_its_exit_codes(self):
        scripts = section("Scripts")
        shipped = [p.name for p in T.SCRIPTS.glob("*.py") if not p.name.startswith("_")] + ["eval/bench.py"]
        self.assertGreaterEqual(len(shipped), 5, "the glob found too few scripts to prove anything")
        for name in shipped:
            self.assertIn(f"`{name}`", scripts, f"{name} ships without a row in SKILL.md § Scripts")
        self.assertRegex(section("Workflow"), r"\| 0 \| verified")
        self.assertRegex(section("Workflow"), r"\| 2 \| cannot be judged")

    def test_run_regression_discovers_tests_and_its_floor_is_the_suite_size(self):
        text = (T.SCRIPTS / "run_regression.sh").read_text()
        self.assertIn("unittest discover", text)
        m = re.search(r"^MIN_TESTS=(\d+)$", text, re.M)
        self.assertIsNotNone(m, "run_regression.sh has no MIN_TESTS floor")
        self.assertIn('-lt "$MIN_TESTS"', text, "the floor is defined but never compared")
        total = re.search(r"\|\s*\*\*Total\*\*\s*\|\s*\*\*(\d+)\*\*", (T.SCRIPTS / "tests" / "COVERAGE.md").read_text())
        self.assertEqual(int(total.group(1)), int(m.group(1)),
                         "raise MIN_TESTS with the suite, or a lost test file goes unnoticed")

    def test_coverage_counts_match_the_suite(self):
        coverage = (T.SCRIPTS / "tests" / "COVERAGE.md").read_text()
        for f in sorted((T.SCRIPTS / "tests").glob("test_*.py")):
            n = int(T.pyeval(
                "import unittest, sys\n"
                f"print(unittest.defaultTestLoader.discover({str(f.parent)!r}, pattern={f.name!r}).countTestCases())"))
            m = re.search(rf"\|\s*`{re.escape(f.name)}`\s*\|\s*(\d+)\s*\|", coverage)
            self.assertIsNotNone(m, f"COVERAGE.md has no row for {f.name}")
            self.assertEqual(n, int(m.group(1)), f"COVERAGE.md count for {f.name} is stale")


if __name__ == "__main__":
    unittest.main()
