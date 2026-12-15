#!/usr/bin/env python3
"""Break one rule at a time in a scratch copy of the skill and require the intended test to fail.

The linter's own rules are covered by `tests/test_lint_mutations.py`. This sweep covers the
contract checks added on 2026-12-15 (and a few older ones), which read SKILL.md and the
references directly. A check that has never been seen failing is not yet a check.

For every mutant:
- the edit must apply at least once (a mutant that matched nothing would "survive" and look
  like a missing check when it is really a broken mutant);
- the run must fail, and the failing tests must include the one the mutant targets, so a kill
  by some unrelated test is not counted.

The unmodified copy runs first and must be green; an error shared by every run would
otherwise make every mutant look killed.

    python3 scripts/mutation_sweep.py            # all mutants
    python3 scripts/mutation_sweep.py -v M04     # one mutant, print the failing tests
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
TESTS = ["scripts/tests/test_skill_contract.py", "scripts/tests/test_lint_mutations.py"]

GATE_ROW_BEFORE = "| Before the first query | 1 Scope · 2 Ambiguity · 3 Evidence · 4 Language · 5 Source path · 6 Mode |"
GATE_ROW_DURING = "| While searching | 7 Budget |"

# (id, file relative to the skill dir, old, new, test that must fail)
MUTANTS = [
    ("M01", "SKILL.md", "The eight gates apply at three different points",
     "Gates execute in strict serial order; the eight gates apply at three different points",
     "test_no_claim_that_every_gate_precedes_the_search"),
    ("M02", "SKILL.md", GATE_ROW_BEFORE,
     GATE_ROW_BEFORE.replace("6 Mode |", "6 Mode · 7 Budget |"),
     "test_budget_and_integrity_are_not_pre_search_gates"),
    ("M03", "SKILL.md", "| When writing the answer | 8 Execution integrity, then Honest Degradation |",
     "| When writing the answer | Honest Degradation |",
     "test_every_gate_is_placed_at_exactly_one_point"),
    ("M04", "SKILL.md", "`query-patterns.md` § Tools and Software",
     "`query-patterns.md` § Tools", "test_every_scope_category_routes_to_an_existing_pattern_section"),
    ("M05", "SKILL.md",
     "utilities, alternatives → `query-patterns.md` § Tools and Software", "utilities, alternatives",
     "test_every_scope_category_routes_to_an_existing_pattern_section"),
    ("M06", "SKILL.md", "| Output Contract fields 1–8 |\n", "| Full 4-section output |\n",
     "test_mode_table_names_only_existing_contract_fields"),
    ("M07", "SKILL.md", "Use domain constraints early when the right source family is obvious.",
     "Use domain constraints early when the right source family is obvious.\n\n"
     "Read `references/source-evaluation.md` for full ranking and conflict-resolution rules.",
     "test_routing_is_not_restated_outside_the_table"),
    ("M08", "SKILL.md", "| Standard or Deep mode | `references/query-patterns.md`",
     "| Every search task | `references/query-patterns.md`",
     "test_no_reference_is_loaded_unconditionally"),
    ("M09", "SKILL.md",
     "| First use, or checking a report's shape | `references/worked-examples.md` | complete Quick and Standard outputs |\n",
     "", "test_every_reference_file_has_one_row"),
    ("M10", "SKILL.md", "3. When sources conflict, explain the conflict rather than picking a side silently.",
     "3. When sources conflict, explain the conflict rather than picking a side silently.\n"
     "6. Every key numeric claim must carry both a confidence label and a source-tier label.",
     "test_key_number_label_rule_lives_in_the_output_contract_only"),
    ("M11", "SKILL.md",
     "RFC lookup, benchmarks, and Stack Overflow queries, which are handed to the user because the search tool cannot reach Stack Overflow)",
     "Stack Overflow, RFC lookup, benchmarks)",
     "test_description_does_not_promise_stack_overflow_search"),
    ("M12", "SKILL.md", "It sends\n   the URL to an outside service and is not pre-approved by this skill, so the user is asked\n   first; in a non-interactive run it is denied — go straight to step 2.",
     "It handles JS rendering and anti-bot pages.",
     "test_firecrawl_fallback_admits_it_is_not_pre_approved"),
    ("M13", "references/ai-search-and-termination.md",
     "| The user needs to verify an AI-generated claim |",
     "| User needs a structured overview of a broad topic | Perplexity Pro Search | fast synthesis |\n"
     "| The user needs to verify an AI-generated claim |",
     "test_no_external_ai_product_is_a_hand_off_target"),
    ("M14", "SKILL.md", ", or the deep-research skill when a larger, citation-checked search could close the gap |",
     " + platform-specific search or AI synthesis tool |",
     "test_traceable_research_goes_to_the_deep_research_skill"),
    ("M15", "references/programmer-search-patterns.md",
     "and archived the repository, so published rounds stay readable and no new round will\n   come.",
     "and kept publishing rounds.", "test_techempower_is_presented_as_archived"),
    ("M16", "SKILL.md", "## Output Contract\n",
     "## Output Contract\n\n" + ("History of this rule and why it exists. " * 60) + "\n",
     "test_skill_md_byte_ceiling"),
    ("M17", "scripts/run_regression.sh",
     'PYTHON="${PYTHON:-python3}"\nif ! "${PYTHON}" -m pytest --version >/dev/null 2>&1; then',
     'PYTHON="python3"\nif ! "${PYTHON}" -m pytest --version >/dev/null 2>&1; then pipx run pytest --version; fi\nif false; then',
     "test_missing_pytest_is_reported_plainly_and_honours_python"),
    ("M18", "SKILL.md", "## Safety Rules\n",
     "## Worked Examples\n\n### Example 1: Quick mode\n\nGates pass → Evidence chain → Full.\n\n## Safety Rules\n",
     "test_skill_md_carries_no_second_copy"),
    ("M19", "references/worked-examples.md",
     "Evidence chain = Single factual claim", "Chain = Single factual claim",
     "test_each_example_shows_its_gates_and_evidence_chain"),
    ("M20", "references/query-patterns.md", "- Treatment recommendations change —",
     "- Always add `after:` for treatment recommendations. Treatment recommendations change —",
     "test_docs_have_no_errors"),
    ("M21", "references/programmer-search-patterns.md",
     "- `Kafka RocketMQ 性能对比 实测 after:YYYY-MM-DD`", "- `Kafka RocketMQ 性能对比 实测 after:2024-01-01`",
     "test_docs_have_no_errors"),
    ("M22", "SKILL.md", "Partial gets labelled Full. Never guess to fill gaps.",
     "Partial gets labelled Full. " + ("Standard and Deep chains have two or three links, so "
     "checking only the strongest source cannot tell you the chain is complete. " * 4)
     + "Never guess to fill gaps.",
     "test_degradation_tree_reasoning_is_short"),
]


def run_tests(root: Path) -> tuple[int, list[str], str]:
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rf", *TESTS],
        cwd=root, capture_output=True, text=True, timeout=600,
    )
    out = proc.stdout + proc.stderr
    failed = re.findall(r"^FAILED (\S+)", out, re.M)
    return proc.returncode, failed, out


def main(argv: list[str]) -> int:
    verbose = "-v" in argv
    only = {a for a in argv if re.fullmatch(r"M\d+", a)}
    mutants = [m for m in MUTANTS if not only or m[0] in only]

    work = Path(tempfile.mkdtemp(prefix="gs-mutation-"))
    root = work / "google-search"
    try:
        shutil.copytree(SKILL_DIR, root, ignore=shutil.ignore_patterns(
            "__pycache__", ".claude", "eval_out*"))
        code, failed, out = run_tests(root)
        if code != 0:
            print("CONTROL RED — the unmodified copy fails, so no kill can be trusted:")
            print(out[-2000:])
            return 2
        print(f"control: green ({len(MUTANTS)} mutants defined, {len(mutants)} selected)")

        survivors, broken = [], []
        for mid, rel, old, new, target in mutants:
            path = root / rel
            original = path.read_text(encoding="utf-8")
            applied = original.count(old)
            if not applied:
                broken.append(f"{mid}: anchor not found in {rel}: {old[:60]!r}")
                continue
            path.write_text(original.replace(old, new), encoding="utf-8")
            try:
                code, failed, out = run_tests(root)
            finally:
                path.write_text(original, encoding="utf-8")
            hit = [f for f in failed if f.split("::")[-1].split("[")[0] == target]
            verdict = "killed" if code != 0 and hit else "SURVIVED"
            print(f"{mid} {verdict:8} applied={applied} target={target}"
                  + ("" if hit or code == 0 else f" (failed instead: {failed[:3]})"))
            if verbose:
                for f in failed:
                    print(f"     failed: {f}")
            if verdict != "killed":
                survivors.append(mid)
    finally:
        shutil.rmtree(work)

    for b in broken:
        print(f"BROKEN {b}")
    killed = len(mutants) - len(survivors) - len(broken)
    print(f"{killed}/{len(mutants)} mutants killed by their intended test")
    return 1 if survivors or broken else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
