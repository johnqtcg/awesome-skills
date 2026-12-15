"""Rule-by-rule tests for scripts/lint_plan.py — each rule must fire on its defect and stay quiet
on the look-alike that is correct. Pure stdlib + pytest; no model calls.

LINT_PLAN_SCRIPT points the tests at another copy of the linter (used by mutation_sweep.py).
"""

import importlib.util
import os
import subprocess
import sys
import textwrap

import pytest

SKILL_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SCRIPT = os.environ.get("LINT_PLAN_SCRIPT", os.path.join(SKILL_DIR, "scripts", "lint_plan.py"))


def _load():
    spec = importlib.util.spec_from_file_location("lint_plan_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


LP = _load()

HEADER = textwrap.dedent("""\
    # X Implementation Plan

    **Goal:** Add X so that Y.
    **Mode:** Standard
    **Risk:** Low
    """)


def rules(text, **kw):
    return sorted({f.rule for f in LP.lint_text(text, **kw)})


def plan(body, header=HEADER):
    return header + "\n" + textwrap.dedent(body)


CLEAN_TASK = """\
    ### Task 1: Add X
    **Files:**
    - Modify: `internal/x/x.go` [Existing]

    - [ ] Step 1: Run: `go test ./internal/x/... -run TestX -v`
    """


def test_clean_standard_plan_has_no_findings():
    assert rules(plan(CLEAN_TASK)) == []


def test_rule_ids_are_the_scorecard_critical_ids():
    assert sorted(LP.RULES) == ["C1", "C2", "C3", "C4", "C5", "C6", "C7"]


# ─── C1 mode ───

def test_c1_fires_without_mode():
    assert "C1" in rules(plan(CLEAN_TASK, header="**Goal:** g\n**Risk:** Low\n"))


def test_c1_quiet_for_a_documented_skip_decision():
    assert rules("Applicability Gate: docs-only change, no logic → SKIP formal plan.\n"
                 "Proceeding directly: update docs/api/endpoints.md, verify links, commit.") == []


def test_skip_word_does_not_excuse_a_plan_with_tasks():
    text = "We could SKIP this.\n\n### Task 1: Do it\n- [ ] Run: `make test`\n"
    assert "C1" in rules(text)


# ─── C2 labels ───

@pytest.mark.parametrize("line", [
    "- Modify: `internal/x/y.go` — no label",
    "- Modify: `internal/x/y.go` [Existing], `internal/x/z.go`",     # two paths, one label
    "Edit src/models/token.go next",                                  # bare path in prose
])
def test_c2_fires_on_unlabelled_paths(line):
    assert "C2" in rules(plan(CLEAN_TASK + "    " + line + "\n"))


@pytest.mark.parametrize("line", [
    "- Note: `internal/x/x.go` was labelled above",       # repeat of a labelled path
    "Uses `cache.Get` and `chi.Router` from v1.22",       # Go selectors and versions are not files
    "Detected `internal/cache/` directory with Redis",    # directories cited as evidence
    "See https://example.com/docs/guide.md for details",  # URLs are not repo paths
    "Run `go test ./... -v` across `./...`",              # package patterns
])
def test_c2_quiet_on_non_paths_and_repeats(line):
    assert "C2" not in rules(plan(CLEAN_TASK + "    " + line + "\n"))


def test_c2_fires_on_line_number_for_a_new_file():
    assert "C2" in rules(plan(CLEAN_TASK + "    - Create: `internal/x/new.go:10-20` [New]\n"))


def test_c2_allows_line_number_on_a_read_existing_file():
    assert "C2" not in rules(plan(CLEAN_TASK + "    - Modify: `internal/x/x.go:10-20` [Existing]\n"))


def test_c2_fires_on_existing_label_in_degraded_mode():
    text = plan(CLEAN_TASK).replace("**Risk:** Low", "**Risk:** Low\n**Degraded mode** — repo structure not verified")
    assert "C2" in rules(text)


def test_c2_ignores_paths_inside_code_fences():
    body = CLEAN_TASK + "    ```\n    cat internal/other/file.go\n    ```\n"
    assert rules(plan(body)) == []


def test_c2_repo_check_finds_missing_existing_and_present_new(tmp_path):
    (tmp_path / "internal" / "x").mkdir(parents=True)
    (tmp_path / "internal" / "x" / "x.go").write_text("package x\n")
    ok = plan(CLEAN_TASK + "    - Create: `internal/x/fresh.go` [New]\n")
    assert rules(ok, repo=str(tmp_path)) == []
    ghost = plan(CLEAN_TASK + "    - Modify: `internal/x/ghost.go` [Existing]\n")
    assert rules(ghost, repo=str(tmp_path)) == ["C2"]
    clobber = plan(CLEAN_TASK + "    - Create: `internal/x/x.go` [New]\n")
    assert rules(clobber.replace("`internal/x/x.go` [Existing]", "`internal/x/y.go` [Inferred]"),
                 repo=str(tmp_path)) == ["C2"]


# ─── C3 implementation code ───

IMPL = """\
    ```go
    func NewToken(userID int64) *Token {
        b := make([]byte, 32)
        rand.Read(b)
        return &Token{UserID: userID, Value: hex.EncodeToString(b)}
    }
    ```
    """


def test_c3_fires_on_a_function_body():
    assert "C3" in rules(plan(CLEAN_TASK + IMPL))


def test_c3_fires_on_a_python_body():
    body = CLEAN_TASK + "    ```python\n    def load(path):\n        with open(path) as f:\n            data = f.read()\n        return parse(data)\n    ```\n"
    assert "C3" in rules(plan(body))


def test_c3_quiet_on_interface_signatures():
    body = CLEAN_TASK + "    [interface]\n    ```go\n    func ValidateToken(ctx context.Context, token string) (*Claims, error)\n    type Store interface {\n        Get(id string) (Item, error)\n    }\n    ```\n"
    assert "C3" not in rules(plan(body))


def test_c3_fires_on_any_fence_in_lite():
    text = "**Mode:** Lite\n\n- [ ] Run: `go test ./...`\n```\nx\n```\n"
    assert rules(text) == ["C3"]


# ─── C4 verification ───

@pytest.mark.parametrize("step", [
    "- [ ] Step 1: Run test, verify pass",            # vague: no command
    "- [ ] Step 1: Run tests — all pass",
    "- [ ] Step 1: Check that it works",
    "- [ ] Step 1: Run: go test ./...",               # command not in backticks
])
def test_c4_fires_on_vague_verification(step):
    body = "### Task 1: Add X\n- Modify: `internal/x/x.go` [Existing]\n" + step + "\n"
    assert "C4" in rules(HEADER + "\n" + body)


@pytest.mark.parametrize("step", [
    "- [ ] Step 2: Run: `go test ./internal/x/... -v`",
    "- [ ] Run baseline: `npx vitest run packages/auth`",
    "  Validation: `SELECT count(*) FROM t WHERE c IS NULL;` → 0",
    "- [ ] Verify links: `npx markdown-link-check README.md`",
    "- [ ] [command] `make test`",
])
def test_c4_quiet_on_runnable_verification(step):
    body = "### Task 1: Add X\n- Modify: `internal/x/x.go` [Existing]\n" + step + "\n"
    assert "C4" not in rules(HEADER + "\n" + body)


def test_c4_checks_every_task_not_just_one():
    body = CLEAN_TASK + "\n    ### Task 2: Wire it\n    - [ ] Step 1: Wire it up\n"
    found = LP.lint_text(plan(body))
    assert [f.rule for f in found] == ["C4"]
    assert "Task 2" in found[0].message


def test_c4_command_label_before_a_fence_counts():
    body = "### Task 1: Add X\n- Modify: `internal/x/x.go` [Existing]\n[command]\n```bash\nmake test\n```\n"
    assert "C4" not in rules(HEADER + "\n" + body)


# ─── C5 goal / C6 risk and rollback ───

def test_c5_fires_without_goal_and_excerpt_skips_it():
    text = plan(CLEAN_TASK).replace("**Goal:** Add X so that Y.\n", "")
    assert "C5" in rules(text)
    assert "C5" not in rules(text, excerpt=True)


def test_c6_fires_without_risk_header_and_excerpt_skips_it():
    text = plan(CLEAN_TASK).replace("**Risk:** Low\n", "")
    assert "C6" in rules(text)
    assert "C6" not in rules(text, excerpt=True)


@pytest.mark.parametrize("risk", ["Medium", "High"])
def test_c6_fires_on_risky_task_without_rollback(risk):
    assert "C6" in rules(plan(CLEAN_TASK).replace("**Risk:** Low", f"**Risk:** {risk}"))


@pytest.mark.parametrize("rollback", [
    "**Rollback:** revert the commit",
    "Rollback: `ALTER TABLE t DROP COLUMN c;`",
    "  - **Rollback:** remove the route",
])
def test_c6_quiet_when_rollback_present(rollback):
    text = plan(CLEAN_TASK + "    " + rollback + "\n").replace("**Risk:** Low", "**Risk:** High")
    assert "C6" not in rules(text)


def test_c6_task_level_low_risk_is_exempt_and_task_level_high_is_not():
    low = plan(CLEAN_TASK.replace("### Task 1: Add X\n", "### Task 1: Add X\n    **Risk:** Low\n")).replace("**Risk:** Low\n", "**Risk:** High\n", 1)
    assert "C6" not in rules(low)
    high = plan(CLEAN_TASK.replace("### Task 1: Add X\n", "### Task 1: Add X\n    **Risk:** High\n"))
    assert "C6" in rules(high)


def test_c6_word_rollback_in_prose_is_not_a_rollback_step():
    text = plan(CLEAN_TASK + "    We will think about rollback later.\n").replace("**Risk:** Low", "**Risk:** High")
    assert "C6" in rules(text)


# ─── C7 placeholders ───

@pytest.mark.parametrize("line", [
    "TODO: decide the cache key",
    "- [ ] Step 2: Run: `<test command>` — expected: PASS",
    "**Architecture:** [2-3 sentences]",
    "# [Feature Name] Implementation Plan",
])
def test_c7_fires_on_unfilled_slots(line):
    assert "C7" in rules(plan(CLEAN_TASK + "    " + line + "\n"))


@pytest.mark.parametrize("line", [
    "[Assumption] Only the users table is in scope",
    "Task 2 [depends: 1] [blocks: 4]",
    "See [the docs](https://example.com) and `func F() Promise<void>`",
])
def test_c7_quiet_on_labels_links_and_generics(line):
    assert "C7" not in rules(plan(CLEAN_TASK + "    " + line + "\n"))


def test_template_mode_allows_slots_but_not_todo():
    body = CLEAN_TASK + "    - [ ] Step 2: Run: `<test command>`\n"
    assert "C7" not in rules(plan(body), template=True)
    assert "C7" in rules(plan(body + "    TODO later\n"), template=True)


# ─── CLI ───

def _run(*args):
    return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True)


def test_cli_exit_codes(tmp_path):
    good = tmp_path / "good.md"
    good.write_text(plan(CLEAN_TASK))
    bad = tmp_path / "bad.md"
    bad.write_text("### Task 1: X\n- [ ] do it\n")
    r = _run(str(good))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "0 finding(s)" in r.stdout
    r = _run(str(bad))
    assert r.returncode == 1
    assert "C1" in r.stdout and "C4" in r.stdout
    r = _run(str(tmp_path / "missing.md"))
    assert r.returncode == 2
    r = _run("--repo", str(tmp_path / "nope"), str(good))
    assert r.returncode == 2


def test_cli_json_output(tmp_path):
    bad = tmp_path / "bad.md"
    bad.write_text("### Task 1: X\n- [ ] do it\n")
    r = _run("--json", str(bad))
    assert r.returncode == 1
    import json
    report = json.loads(r.stdout)
    assert {f["rule"] for f in report[str(bad)]} == {"C1", "C4"}


# ─── Lines from real model-written plans (2026-12-15 live run) ───
# The first linter flagged each of these. In the migration run the model then rewrote
# "`database/sql`, no driver in `go.mod` yet" as "standard SQL package" to silence it — a false
# finding made the plan less precise. Each case pins the fix.

REAL_LINES_QUIET_ON_C2 = [
    "Scope: `internal/server` only; `internal/db`, migrations and the `/orders` behavior do not change.",
    "Use `github.com/jackc/pgx/v5` as the driver; the module is `example.com/shop`.",
    "- [ ] 2. Add a `writeJSON(w, v)` helper to `[Existing] internal/server/server.go`, encode with `encoding/json`.",
    "`*db.DB` already has `Ping` (`db.go` line 16).",
]


@pytest.mark.parametrize("line", REAL_LINES_QUIET_ON_C2)
def test_packages_import_paths_and_spelled_labels_are_not_unlabelled_files(line):
    text = plan(CLEAN_TASK + "    - Modify: `internal/db/db.go` [Existing]\n    " + line + "\n")
    assert "C2" not in rules(text), [f.message for f in LP.lint_text(text)]


def test_label_inside_the_code_span_is_checked_against_the_repo(tmp_path):
    (tmp_path / "internal" / "x").mkdir(parents=True)
    (tmp_path / "internal" / "x" / "x.go").write_text("package x\n")
    text = plan(CLEAN_TASK + "    - [ ] Edit `[Existing] internal/x/ghost.go` and `encoding/json`\n")
    found = [f.message for f in LP.lint_text(text, repo=str(tmp_path))]
    assert any("ghost.go" in m for m in found) and not any("encoding/json" in m for m in found), found


def test_a_real_file_next_to_a_package_still_needs_its_label():
    found = LP.lint_text(plan(CLEAN_TASK + "    Go 1.23 (`database/sql`, no driver in `go.mod` yet)\n"))
    assert [f.message for f in found] == ["path(s) without a label: go.mod"]


@pytest.mark.parametrize("step", [
    "- [ ] 1. Baseline: Run `go vet ./internal/server/` — record the result.",
    "- [ ] 8. Verify: Run `go test ./internal/server/ -run 'Health|TestNew' -v`, then `make test`.",
    "- [ ] Run `pytest`",
])
def test_c4_accepts_run_without_a_colon(step):
    body = "### Task 1: Add X\n- Modify: `internal/x/x.go` [Existing]\n" + step + "\n"
    assert "C4" not in rules(HEADER + "\n" + body)


def test_c4_a_span_holding_only_a_path_is_not_a_command():
    body = "### Task 1: Add X\n- Modify: `internal/x/x.go` [Existing]\n- [ ] Run the checks on `internal/x/x.go`\n"
    assert "C4" in rules(HEADER + "\n" + body)


# ─── Lines from the second live run (2026-12-15, skill 84cbb199) ───

FENCED_VALIDATION = """\
### Task 1: Add the nullable column
**Files:**
- `db/migrations/20261215000000_orders_add_tenant_id.sql` [New]

Validation:
```
[command]
psql "$DATABASE_URL" -c "SHOW lock_timeout"
make migrate
```
"""


def test_c4_accepts_a_validation_line_followed_by_a_command_fence():
    assert "C4" not in rules(HEADER + "\n" + FENCED_VALIDATION)


def test_c4_accepts_a_fence_that_opens_with_its_command_label():
    body = FENCED_VALIDATION.replace("Validation:\n", "")
    assert "C4" not in rules(HEADER + "\n" + body)


def test_c4_still_rejects_a_bare_fence_with_no_verification_intro():
    body = FENCED_VALIDATION.replace("Validation:\n", "").replace("[command]\n", "")
    assert "C4" in rules(HEADER + "\n" + body)


@pytest.mark.parametrize("line", [
    "**Repo Discovery:** Verified by reading `go.mod`, `internal/server/server_test.go`. No `CLAUDE.md`, `AGENTS.md` or `CONTRIBUTING.md`.",
    "**Tech Stack:** Go 1.23, stdlib `net/http` only (no third-party deps in `go.mod`).",
    "- [ ] Step 3: `(*db.DB).Ping` dereferences `d.sql`, which would panic on nil.",
    "Tests are co-located `_test.go` files in package `server`.",
])
def test_evidence_lines_fields_and_name_patterns_need_no_label(line):
    text = plan(CLEAN_TASK + "    " + line + "\n")
    assert "C2" not in rules(text), [f.message for f in LP.lint_text(text)]


def test_dunder_files_and_short_real_names_are_still_files():
    found = LP.lint_text(plan(CLEAN_TASK + "    Touch `pkg/__init__.py` and `db.go`\n"))
    assert [f.message for f in found] == ["path(s) without a label: pkg/__init__.py, db.go"]
