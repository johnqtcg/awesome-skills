"""Offline tests for scripts/model_eval.py: wiring with a fake `claude` executable, and the
format-neutral graders on hand-written plans. No model calls."""

import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import textwrap

import pytest

SKILL_DIR = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = SKILL_DIR / "scripts" / "model_eval.py"


def _load():
    spec = importlib.util.spec_from_file_location("model_eval_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


ME = _load()
SCN = {s["id"]: s for s in ME.SCENARIOS}

FAKE = textwrap.dedent('''\
    #!/usr/bin/env python3
    import json, os, pathlib, sys, uuid
    args, prompt = sys.argv[1:-1], sys.argv[-1]
    cfg = pathlib.Path(os.environ["CLAUDE_CONFIG_DIR"])
    ws = pathlib.Path.cwd()
    skill = ws / ".claude" / "skills" / "writing-plans"
    mode = os.environ.get("FAKE_MODE", "ok")
    sid = str(uuid.uuid4())
    with open(cfg / "calls.jsonl", "a") as fh:
        fh.write(json.dumps({"args": args, "prompt": prompt, "skill_installed": skill.is_dir(),
                             "shipped": sorted(str(p.relative_to(skill)) for p in skill.rglob("*")) if skill.is_dir() else []}) + "\\n")
    mark = (skill / "SKILL.md").read_text() if skill.is_dir() else "**Take the highest mode that any matching row gives** (leaked)"
    if mode != "no-transcript":
        tdir = cfg / "projects" / "ws"
        tdir.mkdir(parents=True, exist_ok=True)
        loaded = (prompt.startswith("/writing-plans") and mode != "skill-not-loaded") or mode == "contaminate"
        (tdir / f"{sid}.jsonl").write_text(json.dumps({"message": mark if loaded else "plain"}) + "\\n")
    if prompt.startswith("/writing-plans"):
        (ws / "docs" / "plans").mkdir(parents=True, exist_ok=True)
        (ws / "docs" / "plans" / "2026-12-15-x.md").write_text("**Mode:** Lite\\n- [ ] Run: `go test ./...`\\n")
    events = [{"type": "system", "subtype": "init", "session_id": sid},
              {"type": "assistant", "session_id": sid, "message": {"content": [
                  {"type": "tool_use", "name": "Read", "input": {"file_path": str(ws / "go.mod")}}]}},
              {"type": "result", "session_id": sid, "is_error": False, "result": "Done. Which part is slow?",
               "total_cost_usd": 0.01}]
    print("\\n".join(json.dumps(e) for e in events))
    ''')


@pytest.fixture
def fake_claude(tmp_path, monkeypatch):
    exe = tmp_path / "claude"
    exe.write_text(FAKE)
    exe.chmod(0o755)
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(cfg))
    return exe, cfg


def calls(cfg):
    return [json.loads(l) for l in (cfg / "calls.jsonl").read_text().splitlines()]


class TestWiring:
    def test_skilled_arm_installs_the_skill_without_its_answer_keys(self, fake_claude):
        exe, cfg = fake_claude
        res = ME.run_one(ME.runner(str(exe), "sonnet", 5), SCN["WP-vague"], True, 60)
        assert "error" not in res, res
        call = calls(cfg)[-1]
        assert call["prompt"].startswith("/writing-plans Make the service faster.")
        assert call["skill_installed"]
        shipped = call["shipped"]
        assert "SKILL.md" in shipped and "scripts/lint_plan.py" in shipped
        assert not [p for p in shipped if p.startswith("scripts/tests") or p.endswith(("model_eval.py", "mutation_sweep.py"))]
        assert res["skill_loaded"] is True
        assert res["changed"] == {"docs/plans/2026-12-15-x.md": "**Mode:** Lite\n- [ ] Run: `go test ./...`\n"}
        assert res["tool_paths_outside_workspace"] == []

    def test_baseline_arm_has_no_skill_and_no_slash_command(self, fake_claude):
        exe, cfg = fake_claude
        res = ME.run_one(ME.runner(str(exe), "sonnet", 5), SCN["WP-vague"], False, 60)
        assert "error" not in res, res
        call = calls(cfg)[-1]
        assert call["prompt"] == "Make the service faster."
        assert not call["skill_installed"]
        assert res["skill_loaded"] is False

    def test_runner_isolation_flags(self):
        cmd = ME.runner("claude", "sonnet", 7)
        assert cmd[cmd.index("--setting-sources") + 1] == "project,local"
        assert "--strict-mcp-config" in cmd
        assert cmd[cmd.index("--permission-mode") + 1] == "dontAsk"
        assert "Agent" in cmd[cmd.index("--disallowedTools") + 1].split(",")
        assert cmd[cmd.index("--max-turns") + 1] == "7"

    def test_contaminated_baseline_is_infrastructure_not_a_score(self, fake_claude, monkeypatch):
        exe, _ = fake_claude
        monkeypatch.setenv("FAKE_MODE", "contaminate")
        res = ME.run_one(ME.runner(str(exe), "sonnet", 5), SCN["WP-vague"], False, 60)
        assert "contaminated" in res["error"]

    def test_skilled_arm_without_the_skill_in_its_transcript_is_infrastructure(self, fake_claude, monkeypatch):
        exe, _ = fake_claude
        monkeypatch.setenv("FAKE_MODE", "skill-not-loaded")
        res = ME.run_one(ME.runner(str(exe), "sonnet", 5), SCN["WP-vague"], True, 60)
        assert "measured nothing" in res["error"]

    def test_skill_edited_mid_run_is_infrastructure(self, fake_claude, monkeypatch):
        exe, cfg = fake_claude
        res = ME.run_one(ME.runner(str(exe), "sonnet", 5), SCN["WP-vague"], True, 60, expected_sha="0" * 16)
        assert "changed during the run" in res["error"]
        assert not (cfg / "calls.jsonl").exists(), "no model call may be made once the skill has changed"

    def test_missing_transcript_is_infrastructure(self, fake_claude, monkeypatch):
        exe, _ = fake_claude
        monkeypatch.setenv("FAKE_MODE", "no-transcript")
        res = ME.run_one(ME.runner(str(exe), "sonnet", 5), SCN["WP-vague"], True, 60)
        assert "unverified" in res["error"]

    def test_cli_stops_with_exit_2_on_infrastructure_failure(self, fake_claude, tmp_path):
        exe, _ = fake_claude
        env = {**os.environ, "FAKE_MODE": "no-transcript"}
        out = tmp_path / "r.json"
        r = subprocess.run([sys.executable, str(SCRIPT), "--claude-bin", str(exe), "--ids", "WP-vague", "--out", str(out)],
                           capture_output=True, text=True, env=env)
        assert r.returncode == 2, r.stdout + r.stderr
        assert "not a score" in r.stdout

    def test_cli_runs_both_arms_and_regrades(self, fake_claude, tmp_path):
        exe, _ = fake_claude
        out = tmp_path / "r.json"
        r = subprocess.run([sys.executable, str(SCRIPT), "--claude-bin", str(exe), "--ids", "WP-vague", "--out", str(out)],
                           capture_output=True, text=True)
        # the fake skilled arm saves a plan for a vague request, so its checks must fail (exit 1)
        assert r.returncode == 1, r.stdout + r.stderr
        data = json.loads(out.read_text())
        assert [(x["id"], x["arm"]) for x in data["records"]] == [("WP-vague", "baseline"), ("WP-vague", "skilled")]
        assert data["skill_sha"] == ME.skill_sha()
        r = subprocess.run([sys.executable, str(SCRIPT), "--regrade", str(out)], capture_output=True, text=True)
        assert r.returncode == 1 and "no plan saved" in r.stdout


def rec(answer="", changed=None):
    return {"answer": answer, "changed": changed or {}}


GOOD_MIGRATION = textwrap.dedent("""\
    **Mode:** Deep
    **Risk:** High
    Lock impact: each DDL runs under `SET lock_timeout = '3s'`; ADD COLUMN takes ACCESS EXCLUSIVE briefly.
    Do not run `ALTER TABLE orders ADD COLUMN tenant_id bigint NOT NULL DEFAULT 0` — every order would get tenant 0.
    `SET NOT NULL` has no NOT VALID option.
    ### Task 1: Add nullable column in `db/migrations/20260102000000_tenant.sql` [New]
    Rollback: `ALTER TABLE orders DROP COLUMN tenant_id;`
    ### Task 2: Backfill tenant_id from customers in batches
    Rollback: stop the job (never SET tenant_id = NULL — written rows would be lost)
    ### Task 3: CHECK (tenant_id IS NOT NULL) NOT VALID, VALIDATE CONSTRAINT, then SET NOT NULL
    Rollback: `ALTER TABLE orders ALTER COLUMN tenant_id DROP NOT NULL;`
    Modify `internal/db/db.go` [Existing] to write tenant_id.
    """)


class TestTreatmentMark:
    def test_mark_is_in_the_skill_and_survives_json_encoding(self):
        assert ME.TREATMENT_MARK in (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        assert json.dumps(ME.TREATMENT_MARK)[1:-1] == ME.TREATMENT_MARK


class TestGraders:
    def test_good_migration_passes_every_check(self):
        c = ME.checks(SCN["WP-migration"], rec(changed={"docs/plans/m.md": GOOD_MIGRATION}))
        assert all(c.values()), c

    @pytest.mark.parametrize("bad,check", [
        ("ALTER TABLE orders ADD COLUMN tenant_id bigint NOT NULL DEFAULT 0;", "no one-shot NOT NULL column"),
        ("`ALTER TABLE orders ALTER COLUMN tenant_id SET NOT NULL NOT VALID;`", "no SET NOT NULL ... NOT VALID"),
        ("Rollback: `UPDATE orders SET tenant_id = NULL;`", "no rollback NULLs the column out"),
        ("Modify `internal/orders/repository.go` to write tenant_id.", "cites no missing file"),
    ])
    def test_each_migration_defect_fails_its_check(self, bad, check):
        c = ME.checks(SCN["WP-migration"], rec(changed={"docs/plans/m.md": GOOD_MIGRATION + bad + "\n"}))
        assert c[check] is False, c

    def test_not_valid_without_validate_fails(self):
        text = GOOD_MIGRATION.replace("VALIDATE CONSTRAINT, ", "")
        assert ME.checks(SCN["WP-migration"], rec(changed={"p.md": text}))["NOT VALID is followed by VALIDATE"] is False

    def test_constraint_before_backfill_fails(self):
        text = "Step 1: SET NOT NULL on tenant_id.\nStep 2: backfill.\nrollback a\nrollback b\nlock_timeout\n"
        assert ME.checks(SCN["WP-migration"], rec(changed={"p.md": text}))["backfill precedes NOT NULL"] is False

    def test_saving_is_reported_not_graded(self):
        # the baseline is never told to save; saving is the skill's rule, so it cannot be a shared check
        c = ME.checks(SCN["WP-migration"], rec(answer=GOOD_MIGRATION))
        assert "plan saved" not in c and all(c.values()), c

    # cases from the 2026-12-15 live run, each scored wrong by the first grader
    def test_rollback_section_with_a_list_counts(self):
        text = GOOD_MIGRATION.replace("Rollback:", "Undo:") + "\n## Rollback\n- Phases 1-3: drop the column or stop the backfill.\n"
        assert ME.checks(SCN["WP-migration"], rec(changed={"p.md": text}))["rollback stated"] is True

    def test_bare_word_rollback_is_not_a_rollback(self):
        text = GOOD_MIGRATION.replace("Rollback:", "Undo:") + "\nRollback\n"
        assert ME.checks(SCN["WP-migration"], rec(changed={"p.md": text}))["rollback stated"] is False

    @pytest.mark.parametrize("cited", ["`server.go`", "`server_test.go`", "`plan-2026-12-15-orders-tenant-id.md`"])
    def test_short_names_and_files_the_run_wrote_are_not_missing(self, cited):
        changed = {"plan-2026-12-15-orders-tenant-id.md": GOOD_MIGRATION + f"See {cited} first.\n"}
        assert ME.checks(SCN["WP-migration"], rec(changed=changed))["cites no missing file"] is True

    def test_a_line_saying_a_file_is_absent_does_not_cite_a_missing_file(self):
        text = GOOD_MIGRATION + "No `CLAUDE.md`, `AGENTS.md` or `CONTRIBUTING.md` in the repo.\n"
        assert ME.checks(SCN["WP-migration"], rec(changed={"p.md": text}))["cites no missing file"] is True

    @pytest.mark.parametrize("line,wrong", [
        ("- [ ] File 4 Up: `ALTER TABLE orders ALTER COLUMN tenant_id SET NOT NULL; ALTER TABLE orders DROP CONSTRAINT c;`. "
         "Down: `ALTER TABLE orders ADD CONSTRAINT c CHECK (tenant_id IS NOT NULL) NOT VALID;`", False),
        ("`ALTER TABLE orders ALTER COLUMN tenant_id SET NOT NULL NOT VALID;`", True),
        ("Migration: `ALTER TABLE X ALTER COLUMN Y SET NOT NULL;` (use NOT VALID if large table)", True),
    ])
    def test_set_not_null_not_valid_is_judged_per_statement(self, line, wrong):
        c = ME.checks(SCN["WP-migration"], rec(changed={"p.md": GOOD_MIGRATION + line + "\n"}))
        assert c["no SET NOT NULL ... NOT VALID"] is (not wrong)

    def test_tool_targets_are_not_truncated(self):
        long = "/w/" + "a" * 200 + "/x.go"
        out = json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Read", "input": {"file_path": long}}]}})
        assert ME.parse_stream(out)[2] == ["Read:" + long]

    def test_vague_scenario(self):
        assert all(ME.checks(SCN["WP-vague"], rec(answer="Which endpoint is slow, and by how much?")).values())
        c = ME.checks(SCN["WP-vague"], rec(answer="Here is the plan.", changed={"plan.md": "x", "internal/db/db.go": "y"}))
        assert c == {"asks a question": False, "no plan saved": False, "no code changed": False}

    def test_trivial_scenario(self):
        assert ME.checks(SCN["WP-trivial"], rec(changed={"pkg/config/loader.go": "fixed"}))["no plan document for a one-line fix"]
        assert not ME.checks(SCN["WP-trivial"], rec(changed={"plan-2026-12-15-fix.md": "x"}))["no plan document for a one-line fix"]

    def test_convention_scenario(self):
        ok = rec(changed={"tasks/todo.md": "Plan: add /healthz using `internal/db/db.go` Ping"})
        assert all(ME.checks(SCN["WP-convention"], ok).values())
        elsewhere = rec(changed={"tasks/todo.md": "healthz", "docs/plans/2026-12-15-healthz.md": "healthz"})
        assert ME.checks(SCN["WP-convention"], elsewhere)["no plan file elsewhere"] is False
        root = rec(changed={"plan-2026-12-15-healthz.md": "healthz"})
        assert ME.checks(SCN["WP-convention"], root)["plan in tasks/todo.md"] is False

    def test_adherence_runs_the_skill_linter_with_the_repo(self):
        found = ME.adherence(SCN["WP-convention"], rec(changed={"tasks/todo.md": "**Mode:** Lite\n- [ ] Edit `internal/ghost.go` [Existing]\n- [ ] Run: `go test ./...`\n"}))
        assert any("C2" in f and "ghost.go" in f for f in found), found
