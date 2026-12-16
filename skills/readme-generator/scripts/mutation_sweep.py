#!/usr/bin/env python3
"""Break one rule at a time in a scratch copy of the skill; require the intended test to fail.

Covers the checks added on 2026-12-15 (grants, install-by-name, badge evidence, the live A/B
harness, the runner). A check that has never been seen failing is not yet a check.

For every mutant: the edit must apply at least once (a mutant that matched nothing would
"survive" and look like a missing check); the target test — named by node id, so the kill is
attributed to the check it exists for — must fail on the mutant. The unmodified copy runs every
target first and must be green; an error shared by every run would make every mutant look killed.

    python3 scripts/mutation_sweep.py            # all mutants
    python3 scripts/mutation_sweep.py M07 M08    # a subset
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
C = "scripts/tests/test_skill_contract.py"
F = "scripts/tests/test_forward_eval.py"
M = "scripts/tests/test_model_eval.py"
L = "scripts/lint_readme.py"
D = "scripts/discover_readme_needs.sh"
H = "scripts/model_eval.py"

# (id, file, old, new, test node id relative to the skill dir)
MUTANTS = [
    ("M01", "SKILL.md", "Bash(bash ${CLAUDE_SKILL_DIR}/scripts/discover_readme_needs.sh),",
     "Bash(bash ${CLAUDE_SKILL_DIR}/scripts/discover_readme_needs.sh), Bash(make*),",
     f"{C}::TestToolGrants::test_no_repo_command_is_pre_approved"),
    ("M02", "SKILL.md", "Bash(bash ${CLAUDE_SKILL_DIR}/scripts/discover_readme_needs.sh),",
     "Bash(bash*discover_readme_needs.sh*),",
     f"{C}::TestToolGrants::test_no_repo_command_is_pre_approved"),
    ("M03", "SKILL.md", "```bash\nbash ${CLAUDE_SKILL_DIR}/scripts/discover_readme_needs.sh\n```",
     "```bash\nbash \"${CLAUDE_SKILL_DIR}/scripts/discover_readme_needs.sh\"\n```",
     f"{C}::TestToolGrants::test_instructed_commands_match_their_grant_literally"),
    ("M04", "references/checklist.md", "`python3 -I ${CLAUDE_SKILL_DIR}/scripts/lint_readme.py <repo> <readme>`",
     "`python3 scripts/lint_readme.py <repo> <readme>`",
     f"{C}::TestToolGrants::test_no_placeholder_or_relative_script_invocation"),
    ("M05", "SKILL.md", "allowed-tools: Read, Write, Edit,", "allowed-tools: Read, Write,",
     f"{C}::TestToolGrants::test_refactor_mode_can_edit"),
    ("M06", "SKILL.md", "so this skill pre-approves none of them", "so this skill pre-approves the safe ones",
     f"{C}::TestToolGrants::test_running_repo_commands_is_opt_in"),
    ("M07", L, "    findings += _check_install_by_name(readme_text, facts)\n", "",
     f"{F}::PrivateCliGrading::test_bad_readme_fails_for_the_stated_reasons"),
    ("M08", L, 'if not m or re.search(r"--(?:git|path)\\b", m.group(1)):', "if not m:",
     f"{F}::InstallByNameOtherEcosystems::test_cargo"),
    ("M09", L, 're.split(r"[=<>~!\\[;@ ]", token)[0]).lower()', 're.split(r"[=<>~!\\[;@ ]", token)[0])',
     f"{F}::InstallByNameOtherEcosystems::test_pypi_name_is_normalized"),
    ("M10", D, "'true' if d.get('private') is True else 'false'", "'false'",
     f"{F}::PrivateCliGrading::test_scan_records_the_unpublishable_package"),
    ("M11", D, 'off = re.search(r"(?m)^\\s*publish\\s*=\\s*(false|\\[\\s*\\])", pkg)', "off = None",
     f"{F}::InstallByNameOtherEcosystems::test_cargo"),
    ("M12", L, 'if "shields.io/github/v/release/" in url and not f.has_release_workflow:',
     "if False:", f"{F}::ReleaseBadgeEvidence::test_without_a_releases_workflow"),
    ("M13", D, 'r"goreleaser|softprops/action-gh-release|actions/create-release|"',
     'r"softprops/action-gh-release|actions/create-release|"',
     f"{F}::ReleaseBadgeEvidence::test_with_a_releases_workflow"),
    ("M14", L, '{"R001", "R002", "R005", "R008", "R014"}', '{"R001", "R002", "R005", "R008"}',
     f"{F}::PrivateCliGrading::test_unpublishable_install_fails_the_critical_tier"),
    ("M15", "references/language-snippets.md",
     'no `"private": true`, and a publish signal; otherwise from source: `npm install -g .`',
     "otherwise from source: `npm install -g .`",
     f"{C}::TestInstallAndBadgeEvidence::test_install_rows_require_a_registry_entry"),
    ("M16", "references/badges-and-governance.md", "| 5 | Release | a workflow that creates **GitHub Releases**",
     "| 5 | Release | a git tag or a release workflow | x | | 5b | Release | a workflow that creates **GitHub Releases**",
     f"{C}::TestInstallAndBadgeEvidence::test_release_badge_reads_releases_not_tags"),
    ("M17", "references/badges-and-governance.md", " A Makefile `cover` target is local coverage: nothing is uploaded, so it earns no badge",
     ", or a Makefile `cover` target",
     f"{C}::TestInstallAndBadgeEvidence::test_coverage_badge_needs_a_coverage_service"),
    ("M18", "references/golden-examples.md", "- If the target repo lacks evidence for a section shown in an example, apply SKILL.md",
     "- If the target repo lacks evidence, omit that section or mark it `Not found in repo`. Apply SKILL.md",
     f"{C}::TestEvidencePrecedenceHasOneAnswer::test_no_reference_reopens_the_choice"),
    ("M19", "SKILL.md", " (写 README、生成 README、重写/完善 README、项目说明文档)", "",
     f"{C}::TestDescriptionTriggers::test_description_names_the_task_in_chinese"),
    ("M20", H, 'SHIPPED = ("SKILL.md", "references", "scripts/discover_readme_needs.sh", "scripts/lint_readme.py")',
     'SHIPPED = ("SKILL.md", "references", "scripts")',
     f"{M}::TestStaging::test_skilled_arm_gets_the_skill_but_not_the_answers"),
    ("M21", H, 'else "Read,Glob,Grep,Write,Edit"', 'else "Read,Glob,Grep,Write,Edit,Bash"',
     f"{M}::TestStaging::test_both_arms_share_one_isolated_command"),
    ("M22", H, '    elif not with_skill and loaded:\n        result["error"] = "the baseline transcript contains the skill — contaminated"\n', "",
     f"{M}::TestRunOne::test_contaminated_baseline_is_not_a_score"),
    ("M23", H, '"R008", "R014", "R015"}', '"R008", "R014"}',
     f"{M}::TestGradingSplit::test_every_linter_code_is_classified_once"),
    ("M24", H, '    if result["readme"] is None:\n', '    if False:\n',
     f"{M}::TestRunOne::test_no_readme_is_not_a_score"),
    ("M25", H, 'TREATMENT_MARK = "A manifest proves a **toolchain**; only an artifact proves a **result**."',
     'TREATMENT_MARK = "§Evidence Precedence (resolves \\"omit or mark?\\")"',
     f"{M}::TestStaging::test_treatment_mark_is_in_skill_md_and_json_safe"),
    ("M26", "scripts/run_regression.sh", 'PYTHON="${PYTHON:-python3}"', 'PYTHON="python3"',
     f"{C}::TestRegressionRunner::test_every_step_uses_the_interpreter_it_is_given"),
    ("M27", "SKILL.md", "---\nname: readme-generator\n", "---\nname: readme-generator\nversion: 1.0.0\n",
     f"{C}::TestFrontmatterSchema::test_keys_are_documented_fields"),
    ("M28", D, "print(f\"release\\tgithub_releases_workflow\\t{'true' if releases else 'false'}\")\n", "",
     f"{F}::ReleaseBadgeEvidence::test_with_a_releases_workflow"),
]


def _has_pytest() -> bool:
    return subprocess.run([sys.executable, "-c", "import pytest"], capture_output=True).returncode == 0


def run(root: Path, nodes: list[str]) -> tuple[int, str]:
    """Run test node ids with pytest, or with unittest when pytest is not installed — the
    suites are unittest classes, and the runner falls back the same way."""
    if _has_pytest():
        cmd, cwd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-x", *nodes], root
    else:
        names = [n.replace("scripts/tests/", "").replace(".py::", ".").replace("::", ".") for n in nodes]
        cmd, cwd = [sys.executable, "-m", "unittest", "-q", *names], root / "scripts" / "tests"
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=900)
    return proc.returncode, proc.stdout + proc.stderr


def main(argv: list[str]) -> int:
    only = {a for a in argv if re.fullmatch(r"M\d+", a)}
    mutants = [m for m in MUTANTS if not only or m[0] in only]
    work = Path(tempfile.mkdtemp(prefix="rg-mutation-"))
    root = work / "readme-generator"
    try:
        shutil.copytree(SKILL_DIR, root, ignore=shutil.ignore_patterns("__pycache__", ".claude", ".pytest_cache"))
        code, out = run(root, sorted({m[4] for m in mutants}))
        if code != 0:
            print("CONTROL RED — the unmodified copy fails a target test, so no kill can be trusted:")
            print(out[-2500:])
            return 2
        print(f"control: green ({len(mutants)} mutants)")
        survivors, broken = [], []
        for mid, rel, old, new, node in mutants:
            path = root / rel
            original = path.read_text(encoding="utf-8")
            applied = original.count(old)
            if not applied:
                broken.append(f"{mid}: anchor not found in {rel}: {old[:70]!r}")
                continue
            path.write_text(original.replace(old, new), encoding="utf-8")
            try:
                code, _ = run(root, [node])
            finally:
                path.write_text(original, encoding="utf-8")
            verdict = "killed" if code != 0 else "SURVIVED"
            print(f"{mid} {verdict:8} applied={applied} {node.split('::', 1)[1]}")
            if code == 0:
                survivors.append(mid)
    finally:
        shutil.rmtree(work)
    for b in broken:
        print(f"BROKEN {b}")
    print(f"{len(mutants) - len(survivors) - len(broken)}/{len(mutants)} mutants killed by their intended test")
    return 1 if survivors or broken else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
