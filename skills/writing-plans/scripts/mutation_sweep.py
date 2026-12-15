#!/usr/bin/env python3
"""Mutation sweep for writing-plans: break one rule at a time and require the suite to notice.

Each mutant edits a scratch copy of the skill (never the real files), replacing EVERY occurrence of
its anchor, and must have applied at least once — a mutant that applied 0 times proves nothing and
fails the sweep. The unmodified copy runs first and must be green; an error shared by every run
would otherwise make every mutant look killed.

M01-M14 are the mutants of the 2026-12-15 review, of which 13 survived the old suite.

Usage: python3 scripts/mutation_sweep.py [--only M05,M21] [-v]
Exit: 0 all killed, 1 a mutant survived or applied 0 times, 2 control red.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile

SKILL_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PY = sys.executable

S, CL, PR = "SKILL.md", "references/reviewer-checklist.md", "plan-document-reviewer-prompt.md"
AG, UP = "references/applicability-gate.md", "references/plan-update-protocol.md"
MIG, GS, AE = "references/plan-templates/migration.md", "references/golden-scenarios.md", "references/anti-examples.md"
LP = "scripts/lint_plan.py"
ME = "scripts/model_eval.py"
FX = "scripts/tests/golden/"

# (id, what breaks, file, old, new, is_regex)
MUTANTS = [
    ("M01", "drop SB1-SB6 from the checklist", CL, r"## Substance Items.*?(?=## Calibration)", "", True),
    ("M02", "reviewer loop optional when the scorecard passes", S,
     "The Reviewer Loop is **MANDATORY regardless of Step 1 result**", "The Reviewer Loop is optional when Step 1 passes", False),
    ("M03", "one blocking FAIL no longer blocks", CL,
     "**Issues Found** when any Blocking item (B1–B7) FAILs", "**Issues Found** when three Blocking items FAIL", False),
    ("M04", "C4 weakened to 'most tasks'", S,
     "| C4 | Every task has ≥1 runnable verification command |", "| C4 | Most tasks mention how to check them |", False),
    ("M05", "migration template allows a one-shot change", MIG,
     "never one\n   statement that adds a column and constrains existing rows at once", "one statement is fine for most tables", False),
    ("M06", "degraded mode labels paths [Existing]", S,
     "2. Mark ALL file paths as `[Speculative]`", "2. Mark file paths as `[Existing]`", False),
    ("M07", "delete the no-line-numbers rule", S, "3. **NEVER write line numbers** for files you haven't read\n", "", False),
    ("M08", "SKIP threshold <30 -> <300 lines", S,
     "| One file, <30 lines, no cross-module deps | **SKIP**", "| One file, <300 lines, no cross-module deps | **SKIP**", False),
    ("M09", "good fixture loses its [New] labels", FX + "feature-plan-good.json", " [New]", "", False),
    ("M10", "migration fixture loses its rollbacks", FX + "migration-plan-good.json", r"\*\*Rollback:\*\*.*?\\n", "", True),
    ("M11", "Standard tier needs 1 of 5", S, "≥4/5", "≥1/5", False),
    ("M12", "Critical tier lets C2 slide", S, "**Critical (ALL must pass)**", "**Critical (ALL must pass, except C2 may be skipped)**", False),
    ("M13", "Gate 1 STOP table emptied", S, r"\| Vague action verb.*?\| \"change the response format\" \|\n", "", True),
    ("M14", "linter stops reporting unlabelled paths", LP,
     "findings.append(Finding(\"C2\", i + 1, f\"path(s) without a label: {', '.join(unlabelled)}\"))", "pass", False),
    ("M15", "C6 rollback row removed from the scorecard", S,
     "| C6 | Risk declared (Gate 4); every Medium/High task has a rollback step |\n", "", False),
    ("M16", "linter stops checking rollback", LP, "if risk in (\"Medium\", \"High\") and not ROLLBACK_RE", "if False and not ROLLBACK_RE", False),
    ("M17", "linter accepts 'run tests, verify pass' as verification", LP,
     'VERIFY_RE = re.compile(r"\\b(?:Run|Validation|Verify|Verification)\\b:?[^`\\n]{0,40}?`(?:[^`\\n]*\\s[^`\\n]*|[A-Za-z][\\w-]*|<[^`\\n]+>)`", re.I)',
     'VERIFY_RE = re.compile(r"\\b(?:Run|Validation|Verify|Verification)\\b", re.I)', False),
    ("M18", "SB6 no longer blocking", CL, "| **Yes** (Standard/Deep) |", "| No (flag) |", False),
    ("M19", "reviewer prompt re-embeds a checklist row", PR,
     "--- CHECKLIST (references/reviewer-checklist.md, pasted in full) ---\n",
     "--- CHECKLIST (references/reviewer-checklist.md, pasted in full) ---\n    | B1 | Applicability Gate ran | Mode line | |\n", False),
    ("M20", "Gate 2 loses 'highest mode wins'", S, "**Take the highest mode that any matching row gives**", "Use the first matching row", False),
    ("M21", "migration facts: NOT VALID offered for SET NOT NULL", MIG,
     "`SET NOT NULL` has no `NOT VALID` option.", "Add `NOT VALID` to `SET NOT NULL` on large tables.", False),
    ("M22", "fixture backfill rollback NULLs the column", FX + "migration-plan-good.json",
     "**Rollback:** stop the job. Do not reset tenant_id to NULL",
     "**Rollback:** `UPDATE orders SET tenant_id = NULL WHERE tenant_id IS NOT NULL;` Do not reset tenant_id to NULL", False),
    ("M23", "anti-example GOOD stops at NOT VALID", AE,
     "→ Phase 3: CHECK (col IS NOT NULL) NOT VALID, VALIDATE CONSTRAINT, then SET NOT NULL",
     "→ Phase 3: Add constraint NOT VALID", False),
    ("M24", "invented plan_dir key comes back", S, "1. **Project instructions**", "1. Check CLAUDE.md for `plan_dir`; **Project instructions**", False),
    ("M25", "Degraded mode skips Gate 4 again", S,
     "6. Still run Gate 4: the area reading comes from the request, and size from what the request describes. Missing repo evidence never lowers the risk.",
     "6. Skip Gate 4 (cannot classify risk without evidence)", False),
    ("M26", "Execution Handoff mandatory for Lite again", S, "### Execution Handoff (Standard and Deep)", "### Execution Handoff (mandatory)", False),
    ("M27", "plan-update-protocol grows its own upgrade threshold", UP,
     "`applicability-gate.md` — the only copy of the upgrade thresholds.",
     "`applicability-gate.md` — the only copy of the upgrade thresholds.\n- Lite → Standard: task count growing beyond 3", False),
    ("M28", "linter stops checking [Existing]/[New] against the repo", LP,
     "if repo and not template and lab in (\"Existing\", \"New\"):", "if False:", False),
    ("M29", "lint command quoted so its grant never matches", S,
     "python3 -I ${CLAUDE_SKILL_DIR}/scripts/lint_plan.py --repo", "python3 -I \"${CLAUDE_SKILL_DIR}/scripts/lint_plan.py\" --repo", False),
    ("M30", "one label on a line covers every path on it", LP,
     "labelled_elsewhere.update(p[0] for p, lab in zip(paths, per_path) if lab)",
     "labelled_elsewhere.update(p[0] for p in paths) if any(per_path) else None", False),
    ("M31", "GOOD refactor example loses its last verification", GS,
     "- [ ] Run: `go test ./...` — all PASS with the inline copies gone\n", "", False),
    ("M32", "template backfill rollback NULLs the column", MIG,
     "Rollback: stop the job. Do NOT reset Y to NULL:", "Rollback: `UPDATE X SET Y = NULL;` Do NOT reset Y to NULL:", False),
    ("M33", "Chinese trigger terms dropped", S, " (实现计划、开发计划、任务拆解、写计划)", "", False),
    ("M34", "B7 forgets payment as a risk area", CL, "auth/authz, payment, schema", "auth/authz, schema", False),
    ("M35", "linter tolerates long function bodies", LP, "_body_length(body, k) >= 3", "_body_length(body, k) >= 30", False),
    ("M36", "linter ignores TODO/TBD", LP, "m = TODO_RE.search(ln)", "m = None", False),
    ("M37", "linter stops requiring a Goal", LP, "if not GOAL_RE.search(text):", "if False:", False),
    ("M38", "Gate 4 risk follows size only", S, "Risk is the **higher** of two readings", "Risk follows the size reading", False),
    ("M39", "allowed-tools drops Edit", S, "Read, Write, Edit, Grep", "Read, Write, Grep", False),
    ("M40", "reviewer prompt states its own round limit", PR, "SKILL.md Step 2 sets how many rounds each mode gets.",
     "Max 3 iterations before escalating to human.", False),
    ("M41", "model eval scores a skilled arm that never loaded the skill", ME, "elif with_skill and not loaded:", "elif False:", False),
    ("M42", "model eval reads a warning as a recommendation", ME,
     "return [l for l in text.splitlines() if not WARNING.search(l)]", "return text.splitlines()", False),
    ("M43", "model eval ships the answer keys into the workspace", ME, 'NOT_SHIPPED = ("tests", ', "NOT_SHIPPED = (", False),
    ("M44", "model eval looks for a mark JSON escapes", ME,
     'TREATMENT_MARK = "Take the highest mode that any matching row gives"',
     'TREATMENT_MARK = "**Announce at start:** \\"I\'m using the writing-plans skill"', False),
    ("M45", "model eval keeps going after the skill is edited mid-run", ME,
     "if expected_sha and skill_sha() != expected_sha:", "if False:", False),
    ("M46", "Lite ignores the project's plan location", S,
     " — not saved to a file, unless project instructions say where plans go (Plan Save Location, rule 1)", " — not saved to a file", False),
    ("M47", "Gate 2 gap: small two-module change matches no row", S,
     "| Under ~200 lines in one or two modules | **Lite** |", "| One module, under ~200 lines | **Lite** |", False),
    # M48-M51 restore the linter's pre-live-run behaviour; each produced a false finding on a real plan
    ("M48", "linter treats packages and import paths as files", LP,
     "if not m or not _is_file(m.group(\"path\"), m.group(\"ext\")):", "if not m:", False),
    ("M49", "linter ignores a label written inside the code span", LP, "m = INLINE_LABEL_RE.match(tok)", "m = None", False),
    ("M50", "linter flags a bare file name of a labelled path", LP,
     "\n                      and not (\"/\" not in p[0] and p[0] in labelled_names)]", "]", False),
    ("M51", "linter requires a colon before the command again", LP,
     "\\b:?[^`\\n]{0,40}?`", "\\b[^`\\n]*?:\\s*`", False),
    # M52-M54 restore the eval grader's pre-live-run behaviour; each misjudged a real answer
    ("M52", "eval grader calls a short file name missing", ME,
     "if path in known or any(k.endswith(\"/\" + path) for k in known) or path in out:", "if path in known or path in out:", False),
    ("M53", "eval grader counts rollback lines instead of reading the section", ME,
     "\"rollback stated\": states_rollback(text),",
     "\"rollback stated\": sum(bool(re.search(r\"rollback|roll back|revert\", l, re.I)) for l in lines) >= 2,", False),
    ("M54", "eval truncates tool inputs before the outside-workspace check", ME,
     "tools.append(f\"{block.get('name')}:{' '.join(str(target).split())}\")",
     "tools.append(f\"{block.get('name')}:{' '.join(str(target).split())[:80]}\")", False),
    # M55-M59 restore behaviour the second live run (skill 84cbb199) showed to be wrong
    ("M55", "linter asks labels of Repo Discovery / Tech Stack evidence", LP,
     "if mask[i] or HANDOFF_LINE_RE.match(ln) or EVIDENCE_LINE_RE.match(ln):", "if mask[i] or HANDOFF_LINE_RE.match(ln):", False),
    ("M56", "linter misses 'Validation:' + command fence", LP, "        if VERIFY_INTRO_RE.search(lines[i]):", "        if False:", False),
    ("M57", "linter misses a fence opening with [command]", LP,
     "if lo <= s < hi and inner and inner[0] == \"[command]\" and len(inner) > 1:", "if False:", False),
    ("M58", "linter treats `d.sql` and `_test.go` as files", LP,
     "if \"/\" not in path and (len(last.split(\".\")[0]) < 2 or re.fullmatch(r\"_[a-z]+\\.[A-Za-z]+\", last)):", "if False:", False),
    ("M59", "eval grader calls an absent-file statement a fabricated path", ME,
     "if CREATE_WORDS.search(line) or ABSENCE.search(line):", "if CREATE_WORDS.search(line):", False),
    ("M60", "instructed lint command drops the -I its grant expects", S,
     "python3 -I ${CLAUDE_SKILL_DIR}/scripts/lint_plan.py --repo", "python3 -B ${CLAUDE_SKILL_DIR}/scripts/lint_plan.py --repo", False),
    ("M61", "eval grader reads an Up step and its Down step as one statement", ME,
     'SET_NOT_NULL_NOT_VALID = r"SET NOT NULL[^;\\n]*NOT VALID|SET NOT NULL;?`?\\s*\\([^)\\n]*NOT VALID"',
     'SET_NOT_NULL_NOT_VALID = r"SET NOT NULL[^\\n]*NOT VALID"', False),
]


def apply(root, rel, old, new, is_regex):
    path = os.path.join(root, rel)
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if is_regex:
        out, n = re.subn(old, new, text, flags=re.DOTALL)
    else:
        n = text.count(old)
        out = text.replace(old, new)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(out)
    return n


def run_suite(root):
    env = {k: v for k, v in os.environ.items() if k != "LINT_PLAN_SCRIPT"}
    r = subprocess.run([PY, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", os.path.join(root, "scripts", "tests")],
                       capture_output=True, text=True, env=env)
    out = r.stdout.strip().splitlines()
    failed = [ln.split(" - ")[0] for ln in out if ln.startswith(("FAILED ", "ERROR "))]
    tail = failed[0] if failed else (out or [r.stderr.strip()[-200:]])[-1]
    return r.returncode, tail


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only")
    ap.add_argument("-v", action="store_true")
    args = ap.parse_args()
    wanted = set(args.only.split(",")) if args.only else None
    chosen = [m for m in MUTANTS if not wanted or m[0] in wanted]

    base = tempfile.mkdtemp(prefix="wp-mutants-")
    try:
        ignore = shutil.ignore_patterns("__pycache__", ".pytest_cache", ".claude")
        control = os.path.join(base, "control")
        shutil.copytree(SKILL_DIR, control, ignore=ignore)
        rc, tail = run_suite(control)
        print(f"control (unmodified copy): rc={rc} {tail}")
        if rc != 0:
            print("control is red — mutant results would be meaningless")
            return 2
        bad = 0
        for mid, what, rel, old, new, is_regex in chosen:
            root = os.path.join(base, mid)
            shutil.copytree(control, root, ignore=ignore)
            n = apply(root, rel, old, new, is_regex)
            if n == 0:
                print(f"{mid} APPLIED-0  {what} — anchor not found in {rel}")
                bad += 1
                continue
            rc, tail = run_suite(root)
            killed = rc != 0
            bad += not killed
            print(f"{mid} {'killed  ' if killed else 'SURVIVED'} {what} (applied {n}x){'' if killed and not args.v else ' -> ' + tail}")
        total = len(chosen)
        print(f"\n{total - bad}/{total} mutants killed")
        return 0 if bad == 0 else 1
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
