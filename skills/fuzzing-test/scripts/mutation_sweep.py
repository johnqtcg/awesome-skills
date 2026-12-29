#!/usr/bin/env python3
"""Re-run this skill's mutation sweep: every guard must still catch the mutation it names.

Earlier sweeps lived in a scratch directory and could not be repeated (16 document
mutations, 9 of which survived the suite of the day; then 22, all killed). This file is
the repeatable form: each mutation records the file, the exact edit, how many times the
edit must apply, the tests to run, and the test that must fail.

    python3 scripts/mutation_sweep.py            # all mutations
    python3 scripts/mutation_sweep.py --no-go    # only those that need no Go toolchain
    python3 scripts/mutation_sweep.py --only M10,M14
    python3 scripts/mutation_sweep.py --list

All work happens on a copy of the skill in a temp directory; the working tree is never
edited. The unmodified copy is run first and must be green, so a failure every run shares
cannot make every mutant look killed.

Exit status: 0 every mutation killed by its expected test; 1 a mutation survived or was
killed only by some other test; 3 incomplete (baseline red, or a mutation's tests could not
run here — for example no Go toolchain).
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
T = "\t"

CONTRACT = "test_skill_contract"
GOLDEN = "test_golden_scenarios"
TEMPLATES = "test_templates_compile.TemplateCompileTests"
EVAL = "test_llm_fuzz_eval"


@dataclass
class Mutation:
    id: str
    file: str
    old: str
    new: str
    expect: str           # test method that must fail
    tests: tuple          # unittest names to run
    count: int = 1        # times `old` must occur (all are replaced)
    go: bool = False      # needs a Go toolchain
    why: str = ""


TEMPLATE_D_BODY = (f"{T}{T}resp, err := ProcessRequest(Request{{Method: method, Path: path, "
                   f"Body: body}})\n")
DECODE_BODY = (f"{T}{T}var req Request\n{T}{T}if err := json.Unmarshal([]byte(body), &req); "
               f"err != nil {{\n{T}{T}{T}t.Skip()\n{T}{T}}}\n{T}{T}resp, err := ProcessRequest(req)\n")

MUTATIONS = [
    # --- round 2 (2026-09-18): the outcome-deciding numbers and tables ---
    Mutation("M01", "SKILL.md", "### Standard (≥4/5 must pass)", "### Standard (≥1/5 must pass)",
             "test_scorecard_tier_bars_are_pinned_to_their_tier_sizes", (CONTRACT,),
             why="Standard tier bar"),
    Mutation("M02", "SKILL.md", "### Hygiene (≥3/4 must pass)", "### Hygiene (≥0/4 must pass)",
             "test_scorecard_tier_bars_are_pinned_to_their_tier_sizes", (CONTRACT,),
             why="Hygiene tier bar"),
    Mutation("M03", "SKILL.md", "- **PASS**: All Critical pass AND",
             "- **PASS**: ≥2/3 Critical pass AND",
             "test_scorecard_scoring_rule_pins_both_halves", (CONTRACT,),
             why="PASS half of the scoring rule"),
    Mutation("M04", "SKILL.md", "| Seed quality | ≥3 structurally distinct",
             "| Seed quality | ≥1 structurally distinct",
             "test_seed_and_skip_thresholds_are_pinned_in_their_rows", (CONTRACT,),
             why="S1 seed floor"),
    Mutation("M05", "SKILL.md", "measured skip rate <50%", "measured skip rate <95%",
             "test_seed_and_skip_thresholds_are_pinned_in_their_rows", (CONTRACT,),
             why="S3 skip-rate bar"),
    Mutation("M06", "SKILL.md", "**`go version` < 1.18 → hard stop.**",
             "**`go version` < 1.22 → hard stop.**",
             "test_version_gate_states_exactly_one_hard_stop_and_it_is_118", (CONTRACT,),
             why="version gate reinstating the false 1.22 stop"),
    Mutation("M07", "SKILL.md", "- `Low`: local fuzz 30-60s", "- `Low`: local fuzz 1-2s",
             "test_cost_class_budgets_are_pinned", (CONTRACT,), why="cost-class budget"),
    Mutation("M08", "SKILL.md", "references/crash-handling.md", "references/crash-guide.md",
             "test_every_reference_pointer_resolves", (CONTRACT,), count=2,
             why="reference pointer to a missing file"),
    Mutation("M09", "SKILL.md",
             "| Coverage-growing \"interesting\" input | `$GOCACHE/fuzz/<module>/<pkg>/FuzzXxx/` |",
             "| Coverage-growing \"interesting\" input | `<pkg>/testdata/fuzz/FuzzXxx/` |",
             "test_skill_corpus_table_maps_each_input_kind_to_the_right_place", (CONTRACT,),
             why="corpus table back to the pre-fix model"),

    # --- round 3 (2026-12-10) ---
    Mutation("M10", "SKILL.md", TEMPLATE_D_BODY, DECODE_BODY,
             "test_no_shipped_template_decodes_the_fuzz_input", (CONTRACT,),
             why="Template D decodes and skips again (static guard)"),
    Mutation("M11", "SKILL.md", TEMPLATE_D_BODY, DECODE_BODY,
             "test_every_shipped_harness_keeps_its_skip_rate_under_s3",
             (f"{TEMPLATES}.test_every_shipped_harness_keeps_its_skip_rate_under_s3",),
             go=True, why="Template D decodes and skips again (measured)"),
    Mutation("M12", "references/advanced-tuning.md", "if t.Skipped() {", "if false && t.Skipped() {",
             "test_documented_measurement_flags_a_decode_and_skip_harness",
             (f"{TEMPLATES}.test_documented_measurement_flags_a_decode_and_skip_harness",),
             go=True, why="documented instrumentation stops counting skips"),
    Mutation("M13", "SKILL.md", "### Seed Mining Strategy\n", "### Seed Sources\n",
             "test_every_section_reference_resolves", (CONTRACT,),
             why="the heading six § references name is renamed (the 2026-09-14 defect)"),
    Mutation("M14", "references/ci-strategy.md",
             "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1",
             "actions/checkout@v4",
             "test_every_action_is_pinned_to_a_commit_with_its_release", (CONTRACT,), count=2,
             why="movable action tag"),
    Mutation("M15", "SKILL.md", "Bash(go clean -fuzzcache)", "Bash(go clean*)",
             "test_no_wildcard_on_go_commands_that_delete_or_rewrite_config", (CONTRACT,),
             why="go clean* pre-approves -modcache"),
    Mutation("M16", "SKILL.md", "Bash(go version), ", "",
             "test_commands_the_version_gate_runs_are_pre_approved", (CONTRACT,),
             why="version-gate command not pre-approved"),
    Mutation("M17", "SKILL.md", "`mkdir …/fuzz/…: operation not permitted`", "a cache error",
             "test_gate_separates_findings_from_environment_failures", (CONTRACT,),
             why="sandbox failure no longer told apart from a finding"),
    Mutation("M18", "scripts/tests/llm_eval/struct_router/good.md",
             f"{T}{T}req := Request{{Method: method, Path: path, Body: body}}\n",
             f"{T}{T}var req Request\n{T}{T}if err := json.Unmarshal([]byte(body), &req); "
             f"err != nil {{\n{T}{T}{T}t.Skip()\n{T}{T}}}\n",
             "test_no_good_exemplar_decodes_and_skips",
             (f"{EVAL}.GraderUnitTests",), why="good exemplar decodes and skips again"),
    Mutation("M19", "scripts/tests/test_llm_fuzz_eval.py",
             "skipped / inputs >= skiprate.S3_MAX_SKIP_RATE", "skipped / inputs > 1.0",
             "test_grader_fails_a_decode_and_skip_harness_on_s3",
             (f"{EVAL}.GraderSelfTest.test_grader_fails_a_decode_and_skip_harness_on_s3",),
             go=True, why="grader stops grading S3"),
    Mutation("M20", "references/advanced-tuning.md", "0 of 20 000 random inputs",
             "few random inputs",
             "test_012_rejection_of_go_fuzz_headers_is_measured_not_asserted", (GOLDEN,),
             why="go-fuzz-headers rejection loses its measurement"),
    Mutation("M21", "references/anti-examples.md", "Adding valid\n// seeds does not help",
             "Add multiple valid\n// seeds so the mutator explores useful structure first",
             "test_no_document_offers_more_seeds_as_the_skip_rate_fix", (CONTRACT,),
             why="Mistake 3 recommends more seeds again"),
    Mutation("M22", "references/advanced-tuning.md",
             "Measure the skip rate (below); relax guards; build struct inputs from native "
             "arguments (§Structured Input)",
             "Relax guards, add more structurally valid seeds",
             "test_no_document_offers_more_seeds_as_the_skip_rate_fix", (CONTRACT,),
             why="Signs table recommends more seeds again"),
    Mutation("M23", "SKILL.md", "**its fields are the fuzz arguments**",
             "**its fields are decoded from bytes**",
             "test_004_struct_aware_rules_coverage", (GOLDEN,),
             why="Template D loses the rule golden 004 depends on"),

    # --- round 4 (2026-12-29): a pass is not proof that anything was fuzzed ---
    Mutation("M24", "SKILL.md", "shows more execs than inputs it started",
             "shows no fewer execs than inputs it started",
             "test_gate_accepts_only_a_status_line_that_proves_fuzzing", (CONTRACT,),
             why="the gate accepts a run that only replayed its seeds"),
    Mutation("M25", "references/ci-strategy.md", "$5 > $11 - $9 {", "$5 > 0 {",
             "test_the_documented_check_accepts_only_a_run_that_fuzzed", (CONTRACT,), count=3,
             why="the CI check accepts a run that only replayed its seeds"),
    Mutation("M26", "references/ci-strategy.md",
             "          set -o pipefail\n          go test", "          go test",
             "test_every_documented_fuzz_step_checks_that_it_fuzzed", (CONTRACT,),
             why="`tee` hides a crash in the PR lane"),
    Mutation("M27", "scripts/tests/test_llm_fuzz_eval.py",
             "return (None, proc.stdout.strip()[-200:], totals)", 'return (True, "", totals)',
             "test_grader_says_that_a_harness_was_never_fuzzed",
             (f"{EVAL}.GraderSelfTest.test_grader_says_that_a_harness_was_never_fuzzed",),
             go=True, why="grader reads exit 0 as a clean fuzz run"),
    Mutation("M28", "references/applicability-checklist.md", "⚠️ Check 5 WARN", "❌ Check 5 FAIL",
             "test_checklist_examples_reject_only_on_a_blocking_check", (GOLDEN,),
             why="a slow target is rejected instead of rescheduled"),
    Mutation("M29", "SKILL.md", "`target-priority.md` — §Priority Tiers",
             "`target-priority.md` — §Worked Tie-Breaks",
             "test_quick_reference_promises_only_headings_of_the_named_file", (CONTRACT,),
             why="SKILL.md promises content that the reference does not have"),
]

DRIVER = r"""
import json, re, sys, unittest
suite = unittest.defaultTestLoader.loadTestsFromNames(sys.argv[1:])
result = unittest.TestResult()
suite.run(result)
def method(test):
    tid = test.id()
    m = re.search(r"\.(test_\w+)", tid)
    return m.group(1) if m else tid
print("RESULT " + json.dumps({
    "run": result.testsRun,
    "failed": sorted({method(t) for t, _ in result.failures + result.errors}),
    "skipped": sorted({method(t) for t, _ in result.skipped}),
    "why": {method(t): tb.strip().splitlines()[-1][:300]
            for t, tb in result.failures + result.errors},
    "skip_why": {method(t): str(r)[:300] for t, r in result.skipped},
}))
"""


def run_tests(copy: Path, names) -> dict:
    proc = subprocess.run([sys.executable, "-c", DRIVER, *names], cwd=copy / "scripts" / "tests",
                          capture_output=True, text=True, timeout=1800)
    m = re.search(r"^RESULT (.*)$", proc.stdout, re.M)
    if not m:
        return {"run": 0, "failed": ["<driver crashed>"], "skipped": [],
                "detail": (proc.stdout + proc.stderr)[-600:]}
    return json.loads(m.group(1))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--only", help="comma-separated mutation ids")
    ap.add_argument("--no-go", action="store_true", help="skip mutations that need Go")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args(argv)

    chosen = MUTATIONS
    if args.only:
        wanted = set(args.only.split(","))
        chosen = [m for m in MUTATIONS if m.id in wanted]
        if len(chosen) != len(wanted):
            print(f"unknown ids: {sorted(wanted - {m.id for m in MUTATIONS})}")
            return 3
    if args.no_go:
        chosen = [m for m in chosen if not m.go]
    if args.list:
        for m in chosen:
            print(f"{m.id}  {m.file:45s} {'go ' if m.go else '   '} {m.why}")
        return 0
    if any(m.go for m in chosen) and not shutil.which("go"):
        print("INCOMPLETE: mutations need Go and none is on PATH (use --no-go)")
        return 3

    with tempfile.TemporaryDirectory(prefix="fuzzing-test-mutants-") as tmp:
        copy = Path(tmp) / "skill"
        shutil.copytree(SKILL_DIR, copy,
                        ignore=shutil.ignore_patterns("__pycache__", ".claude", ".cc-writes"))

        names = sorted({n for m in chosen for n in m.tests})
        base = run_tests(copy, names)
        if base["failed"] or base["run"] == 0:
            print(f"INCOMPLETE: the unmodified copy is not green ({base['run']} run)")
            for name, why in {**base.get("why", {}), **base.get("skip_why", {})}.items():
                print(f"  {name}: {why}")
            return 3
        if base["skipped"]:
            print("note: skipped on the unmodified copy (their mutations will report UNRUN):")
            for name, why in base.get("skip_why", {}).items():
                print(f"  {name}: {why}")
        print(f"baseline: {base['run']} tests green on the unmodified copy\n")

        outcomes = {}
        for m in chosen:
            path = copy / m.file
            original = path.read_text(encoding="utf-8")
            applied = original.count(m.old)
            if applied != m.count:
                outcomes[m.id] = f"NOT APPLIED (edit matched {applied}x, expected {m.count}x)"
                print(f"{m.id}  {outcomes[m.id]}  — {m.why}")
                continue
            path.write_text(original.replace(m.old, m.new), encoding="utf-8")
            try:
                res = run_tests(copy, m.tests)
            finally:
                path.write_text(original, encoding="utf-8")
            if m.expect in res["failed"]:
                outcome = "KILLED"
            elif m.expect in res["skipped"]:
                outcome = "UNRUN (expected test skipped here)"
            elif res["failed"]:
                outcome = f"KILLED BY OTHER ({', '.join(res['failed'][:3])})"
            else:
                outcome = "SURVIVED"
            outcomes[m.id] = outcome
            others = [f for f in res["failed"] if f != m.expect]
            extra = f"; also failed: {', '.join(others[:3])}" if others and outcome == "KILLED" else ""
            print(f"{m.id}  {outcome:10s} applied {applied}x  {m.file}  — {m.why}{extra}")

    killed = sum(o == "KILLED" for o in outcomes.values())
    print(f"\n{killed}/{len(chosen)} killed by the expected test")
    if any(o.startswith(("UNRUN", "NOT APPLIED")) for o in outcomes.values()):
        return 3
    return 0 if killed == len(chosen) else 1


if __name__ == "__main__":
    sys.exit(main())
