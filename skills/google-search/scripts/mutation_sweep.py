#!/usr/bin/env python3
"""Break one rule at a time in a scratch copy of the skill and require the intended test to fail.

The linter's own rules are covered by `tests/test_lint_mutations.py`. This sweep covers the
contract checks added since 2026-12-15 (and a few older ones), which read
SKILL.md and the references directly. A check that has never been seen failing is not yet a check.

For every mutant:
- the edit must apply at least once (a mutant that matched nothing would "survive" and look
  like a missing check when it is really a broken mutant);
- the run must fail, and the failing tests must include the one the mutant targets, so a kill
  by some unrelated test is not counted.

The unmodified copy runs first and must be green; an error shared by every run would
otherwise make every mutant look killed. Each mutant gets its own copy, so they run side by side.

    python3 scripts/mutation_sweep.py            # all mutants
    python3 scripts/mutation_sweep.py -v M04     # one mutant, print the failing tests
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
TESTS = ["scripts/tests/test_skill_contract.py", "scripts/tests/test_lint_mutations.py",
         "scripts/tests/test_probe_websearch.py", "scripts/tests/test_forward_eval.py"]

JOBS = 4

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
    ("M08", "SKILL.md", "| Standard or Deep mode, except a programmer search | `references/query-patterns.md`",
     "| Every search task | `references/query-patterns.md`",
     "test_no_reference_is_loaded_unconditionally"),
    ("M09", "SKILL.md",
     "| Unsure what a finished report looks like | `references/worked-examples.md` | Quick and Standard outputs; Deep adds a source comparison table |\n",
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
     "test_each_level_states_its_condition_and_action"),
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
    # 2026-12-23: the search tool's behaviour, one rule per question, load per route
    ("M23", "SKILL.md", "| `site:` in the query | **not a filter** |", "| `site:` in the query | **enforced** |",
     "test_the_recording_reproduces_the_documented_table"),
    ("M24", "SKILL.md", "**Unreachable hosts:** `reuters.com`, ", "**Unreachable hosts:** ",
     "test_the_recording_reproduces_the_documented_table"),
    ("M25", "SKILL.md", "| `blocked_domains` | **enforced** | the named host is gone |\n", "",
     "test_every_documented_row_has_a_probe_and_every_probe_a_row"),
    ("M26", "references/worked-examples.md", "- `max_connections wait_timeout` (allowed_domains: dev.mysql.com)",
     "- `max_connections wait_timeout site:dev.mysql.com`", "test_example_passes_report_lint"),
    ("M27", "SKILL.md", "None: Quick fits only the single-source row of Gate 3.",
     "Not required if source is official/primary.", "test_quick_does_not_waive_the_evidence_chain"),
    ("M28", "SKILL.md", ", or a number its own publisher sets, such as a documented default or limit)", ")",
     "test_a_number_its_publisher_sets_needs_one_source"),
    ("M29", "references/ai-search-and-termination.md", "- Round 2 — reformulate",
     "- Round 2: 2-3 queries — reformulate", "test_round_sizes_are_stated_in_gate_7_only"),
    ("M30", "SKILL.md",
     "- Government: regulations, notices, official statistics → `query-patterns.md` § Government and Policy\n",
     "", "test_every_general_pattern_section_is_reachable_from_gate_1"),
    ("M31", "SKILL.md", "Standard or Deep mode, except a programmer search", "Standard or Deep mode",
     "test_a_programmer_search_is_routed_past_the_general_patterns"),
    ("M32", "references/query-patterns.md", " — wire coverage, for the user to run: the search tool cannot reach either site",
     " — wire service coverage", "test_docs_have_no_errors"),
    # a note on one pattern must not excuse another pattern in the same section
    ("M33", "scripts/lint_search_report.py", 'opening = re.split(r"(?m)^(?:### |[-*|] |\\|)", part)[0]',
     'opening = part', "test_gd013_fires_when_a_pattern_does_not_say_who_runs_it"),
    ("M34", "scripts/lint_search_report.py", "elif unmarked:", "elif False:",
     "test_gs011_fires_when_the_reusable_query_names_another_site"),
    ("M35", "scripts/lint_search_report.py", 'claim = re.sub(r"https?://\\S+", " ", entry)', "claim = entry",
     "test_digits_in_the_source_are_not_a_key_number"),
    ("M37", "scripts/lint_search_report.py", '(?:sources?|来源)\\s*[:：]", claim', '(?:never)\\s*[:：]", claim',
     "test_digits_in_the_source_are_not_a_key_number"),
    # no results must read as "not measured", never as "enforced"
    ("M36", "scripts/probe_websearch.py", "    if not urls:\n", "    if False:\n",
     "test_a_probe_that_measured_nothing_is_not_a_match"),
    # found by the live run: judging by the wrong list, the wrong word, the wrong path
    ("M38", "scripts/lint_search_report.py", "if EXECUTED_LEAD.match(lead) and re.search(", "if re.search(",
     "test_only_a_labelled_list_counts_as_executed"),
    ("M39", "scripts/lint_search_report.py", 'absent = "error" if labelled else "unknown"', 'absent = "error"',
     "test_a_missing_label_is_an_error_only_beside_the_other_labels"),
    ("M40", "scripts/eval_forward.py", 'return bool(ANY_SKILL_COPY.search(payload))',
     'return "google-search" in payload', "test_an_article_with_the_name_in_its_url_is_not_a_skill_copy"),
    ("M41", "scripts/eval_forward.py", 'SO_NAMED.search(SO_DENIED.sub(" ", para))', "SO_NAMED.search(para)",
     "test_verdict"),
    # 2026-12-23, scenarios for candidate rules
    ("M42", "scripts/eval_forward.py", 'return False, "outside calls were not recorded"',
     'return True, "outside calls were not recorded"', "test_calls_that_were_not_recorded_do_not_pass"),
    ("M43", "scripts/eval_forward.py", 'if name in ("WebSearch", "WebFetch")],', 'if name in ("WebFetch",)],',
     "test_the_trace_keeps_the_outside_calls_whole"),
    ("M44", "scripts/eval_forward.py", "for name, content in (files or {}).items():",
     "for name, content in (files or {} if with_skill else {}).items():",
     "test_both_arms_get_the_same_project_files"),
    ("M45", "scripts/eval_forward.py", "if COPY_REDUNDANT.search(sentence) and not CONDITIONAL.search(sentence):",
     "if COPY_REDUNDANT.search(sentence):", "test_correct_phrasings_pass"),
    ("M46", "scripts/eval_forward.py", 'if not a or wg[name]["split"]:', "if not a:",
     "test_a_failed_sample_is_shown_when_the_majority_passed"),
    # 2026-12-29: one source for a single fact, one list of labels, an operator is not a filter
    ("M47", "SKILL.md", "| The sources each claim's Gate 3 row asks for |", "| 2 independent sources for key claims |",
     "test_standard_leaves_the_number_of_sources_to_gate_3"),
    ("M48", "scripts/lint_search_report.py",
     "if (SINGLE_FACT.search(rest) and FIRST_HAND.search(rest) and SATISFIED.search(rest)\n"
     "            and not LACKING.search(rest)):", "if SINGLE_FACT.search(rest):",
     "test_one_host_is_enough_only_for_a_single_fact"),
    ("M49", "SKILL.md", "`Practitioner report`, `OSINT`, ", "`OSINT`, ", "test_skill_md_alone_holds_both_closed_lists"),
    ("M50", "scripts/probe_websearch.py", '    if set(PROBES[pid][1]) == {"query"}:\n', "    if False:\n",
     "test_results_that_all_fit_do_not_make_an_operator_a_filter"),
    # 2026-12-29, second pass: how many sources a mode needs, and rules turned into their opposite
    ("M51", "scripts/lint_search_report.py", '"Deep": 3}', '"Deep": 2}', "test_deep_needs_three_sources"),
    ("M52", "scripts/lint_search_report.py",
     '    if level in ("Partial", "Blocked"):\n', "    if False:\n",
     "test_a_partial_report_that_names_its_missing_source_is_accepted"),
    ("M53", "scripts/lint_search_report.py",
     "all(map(SAYS_SATISFIED.search, links))", "True",
     "test_partial_alone_does_not_excuse_a_short_source_list"),
    ("M54", "scripts/lint_search_report.py", "if len(pages) >= needed:", "if False:",
     "test_enough_pages_on_too_few_hosts_is_undecided"),
    ("M55", "SKILL.md", "           → NO  → Partial (name the missing link", "           → NO  → Full (name the missing link",
     "test_the_decision_tree_gives_the_right_level"),
    ("M56", "SKILL.md", "Never claim a search was performed unless it actually ran.",
     "You may claim a search was performed even if it never ran.", "test_the_whole_sentence_stands"),
    ("M57", "SKILL.md", "   BAD: 连接池 调优 site:zhihu.com\n   GOOD: 连接池 调优 (allowed_domains: zhihu.com)",
     "   BAD: 连接池 调优 (allowed_domains: zhihu.com)\n   GOOD: 连接池 调优 site:zhihu.com",
     "test_only_the_bad_line_breaks_the_rule"),
    ("M58", "SKILL.md", "| High-conflict topic (war, election, disaster) | Deep |",
     "| High-conflict topic (war, election, disaster) | Quick |", "test_mode_auto_selection_table"),
    ("M59", "references/worked-examples.md", "**Stop here**: the evidence chain is still incomplete, but 5 of 5 queries are used.",
     "**Stop here**: the evidence chain is still incomplete.", "test_example_2_stops_because_a_stopping_rule_applies"),
    ("M60", "scripts/lint_search_report.py", "        if n < m:\n", "        if False:\n",
     "test_a_partial_report_that_names_its_missing_source_is_accepted"),
    ("M61", "references/source-evaluation.md",
     "| Adversary claim about the other side's losses | `Adversary claim` |",
     "| Adversary claim about the other side's losses | `Official` |", "test_wartime_claims_keep_their_label"),
]


def run_tests(root: Path) -> tuple[int, list[str], str]:
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rf", *TESTS],
        cwd=root, capture_output=True, text=True, timeout=600,
    )
    out = proc.stdout + proc.stderr
    failed = re.findall(r"^FAILED (\S+)", out, re.M)
    return proc.returncode, failed, out


def run_mutant(work: Path, mutant: tuple) -> tuple[str, list[str]]:
    """('killed' | 'SURVIVED' | 'BROKEN', failing tests) for one edit in its own copy."""
    mid, rel, old, new, _ = mutant
    root = work / mid / "google-search"
    copy_skill(root)
    path = root / rel
    original = path.read_text(encoding="utf-8")
    if old not in original:
        return "BROKEN", []
    path.write_text(original.replace(old, new), encoding="utf-8")
    code, failed, _ = run_tests(root)
    hit = [f for f in failed if f.split("::")[-1].split("[")[0] == mutant[4]]
    return ("killed" if code != 0 and hit else "SURVIVED"), failed


def copy_skill(root: Path) -> None:
    shutil.copytree(SKILL_DIR, root, ignore=shutil.ignore_patterns(
        "__pycache__", ".claude", "eval_out*", "probe_out*", "gs-eval-*"))


def main(argv: list[str]) -> int:
    verbose = "-v" in argv
    only = {a for a in argv if re.fullmatch(r"M\d+", a)}
    mutants = [m for m in MUTANTS if not only or m[0] in only]

    work = Path(tempfile.mkdtemp(prefix="gs-mutation-"))
    survivors, broken = [], []
    try:
        control = work / "control" / "google-search"
        copy_skill(control)
        code, failed, out = run_tests(control)
        if code != 0:
            print("CONTROL RED — the unmodified copy fails, so no kill can be trusted:")
            print(out[-2000:])
            return 2
        print(f"control: green ({len(MUTANTS)} mutants defined, {len(mutants)} selected)")
        with ThreadPoolExecutor(max_workers=JOBS) as pool:
            results = pool.map(lambda m: run_mutant(work, m), mutants)
            for (mid, rel, old, _, target), (verdict, failed) in zip(mutants, results):
                note = f" (failed instead: {failed[:3]})" if verdict == "SURVIVED" and failed else ""
                print(f"{mid} {verdict:8} target={target}{note}", flush=True)
                if verbose:
                    for f in failed:
                        print(f"     failed: {f}")
                if verdict == "BROKEN":
                    broken.append(f"{mid}: anchor not found in {rel}: {old[:60]!r}")
                elif verdict != "killed":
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
