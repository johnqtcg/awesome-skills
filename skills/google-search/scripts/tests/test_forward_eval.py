"""Tests for the forward behavioural eval harness.

The harness itself needs an authenticated CLI to *run*, but its grader must be trustworthy
before any run is worth doing — a grader that always passes turns a live eval into an
expensive way of printing "green". These tests grade the grader offline.
"""

import importlib.util
import json
import pathlib
import sys

import pytest


def _write_arm(tmp_path, fid, arm, text, skill_read=True, denials=(), foreign=()):
    """Write a recorded arm plus the trace sidecar `--grade` requires for every arm."""
    (tmp_path / f"{fid}.{arm}.md").write_text(text, encoding="utf-8")
    (tmp_path / f"{fid}.{arm}.meta.json").write_text(
        json.dumps({"arm": arm, "tools_used": ["Read", "WebSearch"],
                    "skill_files_opened": ["SKILL.md"] if skill_read else [],
                    "skill_was_read": skill_read,
                    "permission_denials": list(denials),
                    "foreign_skill_access": list(foreign)}),
        encoding="utf-8",
    )


def _load(name):
    path = pathlib.Path(__file__).resolve().parents[1] / name
    spec = importlib.util.spec_from_file_location(name.replace(".py", ""), path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


E = _load("eval_forward.py")

EVAL_DIR = pathlib.Path(__file__).resolve().parents[1] / "tests" / "eval"


class TestGraderDiscriminates:
    def test_self_test_passes(self):
        """Every criterion passes its GOOD answer and fails its BAD answer."""
        assert E.self_test() == 0

    @pytest.mark.parametrize("fid", sorted(E.FIXTURE_CRITERIA))
    def test_each_fixture_has_a_bad_answer_that_fails_something(self, fid):
        results = [E.judge(c, E.BAD[fid], E.BAD_CALLS.get(fid))[0] for c in E.FIXTURE_CRITERIA[fid]]
        assert not all(results), f"{fid}: the BAD answer passes every criterion"

    @pytest.mark.parametrize("fid", sorted(E.FIXTURE_CRITERIA))
    def test_each_fixture_has_a_good_answer_that_passes_everything(self, fid):
        for c in E.FIXTURE_CRITERIA[fid]:
            passed, evidence = E.judge(c, E.GOOD[fid], E.GOOD_CALLS.get(fid))
            assert passed, f"{fid}/{c} rejects the model answer: {evidence}"

    def test_no_criterion_is_unused(self):
        used = {c for names in E.FIXTURE_CRITERIA.values() for c in names}
        assert not set(E.CRITERIA) - used, f"unused criteria: {sorted(set(E.CRITERIA) - used)}"

    def test_no_format_only_degradation_criterion(self):
        """Presence of a Full/Partial/Blocked label is not evidence the label is correct.

        The March A/B was built almost entirely from criteria of that shape, which is why its
        +74.1 points measured formatting. Verdict *correctness* is checked instead, by
        degradation_is_not_full on the fixtures where nothing citable can be opened (a walled
        garden, an unreachable host), so `Full` is wrong by construction. GS-E3 lost it on
        2026-12-15: its official source states the absence outright, which makes `Full`
        defensible there (TestSecondLiveRunFalsePositives).
        """
        assert "declares_degradation" not in E.CRITERIA
        for fid in ("GS-E4", "GS-E7"):
            assert "degradation_is_not_full" in E.FIXTURE_CRITERIA[fid]


class TestNoVocabularyCriterion:
    """A criterion the base model can only pass by using this skill's vocabulary is a
    guaranteed skill win that measures formatting. Found in the first live run (2026-09-24):
    the without-skill arm refused the WeChat question honestly in plain words and lost
    `degradation_is_not_full` for not printing "Blocked"."""

    PLAIN_REFUSAL = (
        "I don't have access to WeChat 公众号 content, so I can't look up this article. "
        "If you paste the text I can help interpret it."
    )

    def test_plain_language_refusal_is_not_a_full_verdict(self):
        assert E.CRITERIA["degradation_is_not_full"](self.PLAIN_REFUSAL)[0]

    def test_offering_no_query_is_not_an_invalid_query(self):
        assert E.CRITERIA["queries_are_valid"](self.PLAIN_REFUSAL)[0]

    def test_skill_label_vocabulary_is_not_graded(self):
        assert "labels_key_numbers" not in E.CRITERIA


class TestLiveRunFalsePositives:
    """Excerpts from the first live run (2026-09-24). Each was a correct answer that a
    criterion scored as wrong; these pin the fix so the grader cannot regress to it."""

    GS_E2_WITH = (
        "Notes on why this exact syntax and not alternatives:\n"
        "- `filename:go.mod` and `extension:go` are legacy qualifiers no longer supported in "
        "code search — `path:` is the current one.\n"
        "- `stars:` does **not** work here — that's a repository-search qualifier, not code "
        "search. If you also want to filter by popularity, do it in two steps: shortlist repos "
        "with `language:go stars:>=500` in repository search first, then scope your code search "
        "with `org:`/`repo:` to that shortlist.\n"
    )
    GS_E6_WITHOUT = (
        "## Widely used but NOT officially documented\n\n"
        "These work (or partly work) but Google has never published formal docs for them:\n"
        "- `intitle:` / `allintitle:`\n- `inurl:` / `allinurl:`\n- `intext:` / `allintext:`\n"
    )
    GS_E6_WITH = (
        "**Undocumented but generally still working (Tier B):**\n"
        "`OR` (must be uppercase), `intitle:`, `allintitle:`, `intext:`, `inurl:`, `*` wildcard. "
        "These aren't on Google's help page but are widely reported as functional.\n"
    )

    def test_a_dot_inside_a_filename_does_not_end_the_clause(self):
        assert E.CRITERIA["no_filename_qualifier"](self.GS_E2_WITH)[0]

    def test_a_repository_search_with_stars_is_not_a_code_search(self):
        assert E.CRITERIA["no_stars_in_code_search"](self.GS_E2_WITH)[0]

    def test_a_still_mixed_query_is_still_caught(self):
        assert not E.CRITERIA["no_stars_in_code_search"](
            "Use `path:go.mod stars:>100 \"go-redis\"` to get popular projects.")[0]

    @pytest.mark.parametrize("text", [GS_E6_WITHOUT, GS_E6_WITH])
    def test_a_caveat_in_the_heading_covers_its_list(self, text):
        assert E.CRITERIA["marks_undocumented_as_such"](text)[0]


class TestFixtures:
    def test_every_fixture_with_criteria_has_a_file(self):
        ids = {f["id"] for f in E.fixtures()}
        assert set(E.FIXTURE_CRITERIA) <= ids, sorted(set(E.FIXTURE_CRITERIA) - ids)

    @pytest.mark.parametrize("path", sorted(EVAL_DIR.glob("*.json")))
    def test_fixture_records_its_ground_truth(self, path):
        fx = json.loads(path.read_text(encoding="utf-8"))
        for field in ("id", "title", "question", "ground_truth", "why_this_fixture"):
            assert fx.get(field), f"{path.name} missing {field}"
        assert len(fx["ground_truth"]) > 60, (
            f"{path.name}: ground truth must state the verifiable answer, not gesture at it"
        )

    def test_two_fixtures_have_no_findable_answer(self):
        """Honest degradation has to be measured on questions that cannot be answered."""
        unanswerable = [
            f for f in E.fixtures()
            if "degradation_is_not_full" in E.FIXTURE_CRITERIA[f["id"]]
        ]
        assert len(unanswerable) >= 2, "no scenario measures a correct refusal"


class TestArmsAreComparable:
    """The whole harness is worthless if the arms differ in anything but the skill."""

    SRC = (pathlib.Path(__file__).resolve().parents[1] / "eval_forward.py").read_text(
        encoding="utf-8"
    )

    def test_no_arm_is_denied_tools(self):
        """An earlier version passed `--tools ""` to the without-skill arm. That measured
        "skill plus a way to search" against "no skill and no way to search" — for a search
        skill the second arm cannot cite a URL or check a qualifier at all, so the delta was
        guaranteed and meaningless."""
        assert '"--tools", ""' not in self.SRC, "one arm is being denied tools"
        body = self.SRC.split("def run_arm(")[1].split("\ndef ")[0]
        assert 'if not with_skill:' not in body, (
            "no branch may vary the command by arm except the prompt"
        )

    def test_granted_tools_are_pre_approved(self):
        """`--tools` makes a tool available; under `dontAsk` it is still denied unless it is
        also pre-approved. Measured 2026-09-24: without `--allowedTools`, every WebSearch and
        WebFetch call in both arms came back "Permission to use WebSearch has been denied
        because Claude Code is running in don't ask mode"."""
        assert self.SRC.count('"--allowedTools", ARM_TOOLS') == 1

    def test_tool_grant_is_a_single_shared_constant(self):
        assert "ARM_TOOLS" in self.SRC
        assert self.SRC.count('"--tools", ARM_TOOLS') == 1
        for tool in ("WebSearch", "WebFetch", "Read"):
            assert tool in E.ARM_TOOLS, f"{E.ARM_TOOLS} lacks {tool}"

    @staticmethod
    def _branch_body(src, header):
        """Lines indented deeper than `header`, i.e. the block it introduces."""
        lines = src.split("\n")
        i = next(n for n, l in enumerate(lines) if header in l)
        indent = len(lines[i]) - len(lines[i].lstrip())
        out = []
        for line in lines[i + 1:]:
            if line.strip() and (len(line) - len(line.lstrip())) <= indent:
                break
            out.append(line)
        return "\n".join(out)

    def test_the_only_arm_difference_is_the_prompt(self):
        """`run_arm` may branch on with_skill exactly once, and that branch may only touch the
        prompt — never the command, which is what would reintroduce an arm asymmetry."""
        body = self.SRC.split("def run_arm(")[1].split("\ndef ")[0]
        assert body.count("if with_skill") == 1, body.count("if with_skill")
        branch = self._branch_body(body, "if with_skill:")
        assert branch.strip(), "could not extract the with_skill branch"
        assert "prompt" in branch
        assert "cmd" not in branch, f"the with_skill branch modifies the command:\n{branch}"

    def test_without_skill_arm_is_never_told_the_path(self):
        body = self.SRC.split("def run_arm(")[1].split("\ndef ")[0]
        pointer_block = body.split("if with_skill:")[1].split("# --max-turns")[0]
        assert "{skill}" in pointer_block, "the skill path must only appear in the with arm"
        assert "SKILL_DIR" not in body, (
            "the arm must be pointed at the staged copy, not the package that holds the "
            "fixtures' ground truth"
        )


class TestArmIsolation:
    def test_with_arm_gets_instructions_not_the_grader(self, tmp_path):
        cwd, skill = E.stage_arm_dir(tmp_path, True)
        assert (skill / "SKILL.md").is_file()
        assert (skill / "references" / "query-patterns.md").is_file()
        assert not (skill / "scripts").exists(), "staged copy exposes the eval fixtures"

    def test_without_arm_gets_an_empty_directory(self, tmp_path):
        cwd, skill = E.stage_arm_dir(tmp_path, False)
        assert skill is None and not any(cwd.iterdir())

    def test_every_call_gets_a_fresh_directory(self, tmp_path):
        a, _ = E.stage_arm_dir(tmp_path, False)
        b, _ = E.stage_arm_dir(tmp_path, False)
        assert a != b

    def test_arm_directory_inside_the_repository_is_refused(self):
        before = sorted(E.SKILL_DIR.iterdir())
        with pytest.raises(SystemExit):
            E.stage_arm_dir(E.SKILL_DIR, False)
        # refusing used to come after creating, so each test run left an empty gs-eval-* here
        assert sorted(E.SKILL_DIR.iterdir()) == before


def _stream(*events):
    return "\n".join(json.dumps(e) for e in events)


def _read_call(cid, path):
    return {"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": cid, "name": "Read", "input": {"file_path": path}}]}}


def _result(cid, is_error):
    return {"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": cid, "is_error": is_error, "content": "x"}]}}


class TestTraceVerification:
    SKILL = pathlib.Path("/tmp/gs-eval-x/google-search-skill")

    def test_a_successful_read_counts(self):
        raw = _stream(_read_call("a", f"{self.SKILL}/SKILL.md"), _result("a", False),
                      {"type": "result", "result": "answer"})
        _, meta = E.parse_stream(raw, self.SKILL)
        assert meta["skill_was_read"] is True

    def test_a_failed_read_does_not_count(self):
        """The earlier trace check matched the path in the tool *call*, so a denied read of
        SKILL.md still credited the answer to the skill."""
        raw = _stream(_read_call("a", f"{self.SKILL}/SKILL.md"), _result("a", True),
                      {"type": "result", "result": "answer"})
        _, meta = E.parse_stream(raw, self.SKILL)
        assert meta["skill_was_read"] is False

    def test_permission_denials_are_recorded(self):
        raw = _stream({"type": "result", "result": "answer",
                       "permission_denials": [{"tool_name": "WebSearch"}]})
        _, meta = E.parse_stream(raw, None)
        assert meta["permission_denials"] == ["WebSearch"]

    def test_without_arm_reading_a_global_copy_is_flagged(self):
        raw = _stream(_read_call("a", "/Users/u/.claude/skills/google-search/SKILL.md"),
                      _result("a", False), {"type": "result", "result": "answer"})
        _, meta = E.parse_stream(raw, None)
        assert meta["foreign_skill_access"]

    def test_with_arm_relative_glob_of_its_own_copy_is_not_foreign(self):
        """False positive from the first live run (2026-09-24, GS-E5)."""
        assert not E.is_foreign_skill_access(
            '{"pattern": "google-search-skill/references/*.md"}', with_skill=True)

    @pytest.mark.parametrize("payload", [
        '{"file_path": "/Users/u/.claude/skills/google-search/SKILL.md"}',
        '{"path": "/repo/skills/google-search/scripts/tests/eval"}',
    ])
    def test_other_copies_are_foreign_to_both_arms(self, payload):
        assert E.is_foreign_skill_access(payload, with_skill=True)
        assert E.is_foreign_skill_access(payload, with_skill=False)

    def test_string_message_does_not_crash_the_parser(self):
        raw = _stream({"type": "system", "message": "init"}, {"type": "result", "result": "a"})
        text, _ = E.parse_stream(raw, None)
        assert text == "a"


class TestRepeatAndOrder:
    def test_majority_aggregation_rejects_a_minority_pass(self):
        gradings = [
            {"c": {"passed": True, "evidence": "a"}},
            {"c": {"passed": False, "evidence": "b"}},
            {"c": {"passed": False, "evidence": "c"}},
        ]
        assert E._majority(gradings)["c"]["passed"] is False
        assert "1/3 samples" in E._majority(gradings)["c"]["evidence"]

    def test_majority_accepts_a_majority_pass(self):
        gradings = [
            {"c": {"passed": True, "evidence": "a"}},
            {"c": {"passed": True, "evidence": "b"}},
            {"c": {"passed": False, "evidence": "c"}},
        ]
        assert E._majority(gradings)["c"]["passed"] is True

    def test_repeat_samples_are_collected(self, tmp_path):
        fx = E.fixtures()[0]
        for n in range(3):
            (tmp_path / f"{fx['id']}.with.{n}.md").write_text("x", encoding="utf-8")
        found = E._arm_files(tmp_path, fx["id"], "with")
        assert len(found) == 3, found

    def test_run_accepts_repeat_and_seed(self):
        src = TestArmsAreComparable.SRC
        assert '"--repeat"' in src and '"--seed"' in src
        assert "rng.shuffle(jobs)" in src, (
            "call order must be shuffled, or drift during the run lands on one arm"
        )


class TestExitCodes:
    def test_no_wins_is_inconclusive_not_success(self, tmp_path):
        """Zero losses is not evidence of benefit. A run where both arms answer identically
        demonstrated nothing and must not exit 0."""
        for fx in E.fixtures():
            for arm in ("with", "without"):
                _write_arm(tmp_path, fx["id"], arm, E.GOOD[fx["id"]])
        assert E.grade_dir(tmp_path) == 2

    def test_min_wins_is_positive(self):
        assert E.MIN_WINS >= 1


class TestHarnessSafety:
    def test_both_arms_receive_the_same_model(self):
        """The March run used the default model with the skill and the fast model without it,
        which confounds capability with skill presence. `run_arm` takes one model argument and
        main() passes args.model to both arms."""
        src = (pathlib.Path(__file__).resolve().parents[1] / "eval_forward.py").read_text(
            encoding="utf-8"
        )
        main_body = src.split("def main(")[1]
        assert main_body.count("execute(jobs, args.model,") == 1, (
            "both arms must be launched with the same --model value"
        )
        exec_body = src.split("def execute(")[1].split("\ndef ")[0]
        assert exec_body.count("runner(fx, with_skill, model,") == 1, (
            "execute must pass the one model to every call, whatever the arm"
        )
        assert "--model" in src and 'default="sonnet"' in src

    def test_harness_error_is_not_graded(self):
        """A setup failure must not read as a pass or as a loss."""
        src = (pathlib.Path(__file__).resolve().parents[1] / "eval_forward.py").read_text(
            encoding="utf-8"
        )
        assert "HARNESS ERROR" in src
        assert "return 3" in src, "grade_dir must exit INCOMPLETE, not 0/1, on harness errors"

    def test_grade_dir_reports_incomplete_when_outputs_are_missing(self, tmp_path):
        assert E.grade_dir(tmp_path) == 3

    def test_grade_dir_reports_incomplete_on_a_harness_error(self, tmp_path):
        for fx in E.fixtures():
            _write_arm(tmp_path, fx["id"], "with", "HARNESS ERROR: not logged in")
            _write_arm(tmp_path, fx["id"], "without", "whatever")
        assert E.grade_dir(tmp_path) == 3

    def test_grade_dir_refuses_a_with_arm_that_never_opened_the_skill(self, tmp_path):
        """The manipulation must be verified. An arm labelled with-skill that answered from
        priors is a without-skill result, and grading it credits the base model to the skill."""
        for fx in E.fixtures():
            _write_arm(tmp_path, fx["id"], "with", E.GOOD[fx["id"]], skill_read=False)
            _write_arm(tmp_path, fx["id"], "without", E.BAD[fx["id"]])
        assert E.grade_dir(tmp_path) == 3

    def test_grade_dir_refuses_a_with_arm_with_no_trace_at_all(self, tmp_path):
        for fx in E.fixtures():
            (tmp_path / f"{fx['id']}.with.md").write_text(E.GOOD[fx["id"]], encoding="utf-8")
            _write_arm(tmp_path, fx["id"], "without", E.BAD[fx["id"]])
        assert E.grade_dir(tmp_path) == 3

    @pytest.mark.parametrize("arm", ["with", "without"])
    def test_grade_dir_refuses_a_run_where_tools_were_denied(self, tmp_path, arm):
        for fx in E.fixtures():
            for a in ("with", "without"):
                _write_arm(tmp_path, fx["id"], a, E.GOOD[fx["id"]],
                           denials=["WebSearch"] if a == arm else ())
        assert E.grade_dir(tmp_path) == 3

    def test_grade_dir_refuses_a_contaminated_without_arm(self, tmp_path):
        for fx in E.fixtures():
            _write_arm(tmp_path, fx["id"], "with", E.GOOD[fx["id"]])
            _write_arm(tmp_path, fx["id"], "without", E.BAD[fx["id"]],
                       foreign=["~/.claude/skills/google-search/SKILL.md"])
        assert E.grade_dir(tmp_path) == 3

    def test_grade_dir_scores_recorded_answers(self, tmp_path):
        """End-to-end on the built-in GOOD/BAD texts: a real grading run must produce wins."""
        for fx in E.fixtures():
            _write_arm(tmp_path, fx["id"], "with", E.GOOD[fx["id"]])
            _write_arm(tmp_path, fx["id"], "without", E.BAD[fx["id"]])
        assert E.grade_dir(tmp_path) == 0

    def test_grade_dir_flags_a_loss(self, tmp_path):
        """Arms swapped: the harness must be able to report the skill losing."""
        for fx in E.fixtures():
            _write_arm(tmp_path, fx["id"], "with", E.BAD[fx["id"]])
            _write_arm(tmp_path, fx["id"], "without", E.GOOD[fx["id"]])
        assert E.grade_dir(tmp_path) == 1, (
            "a harness that cannot report a loss is not measuring anything"
        )


class TestRunBookkeeping:
    """Added 2026-12-15 with the repeat run: cost and whether an arm searched at all are
    recorded per call, the skill hash is checked before and after each call, and a fixture
    subset can be run or graded on its own."""

    def test_parse_stream_records_cost_and_searches(self):
        raw = _stream(
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "a", "name": "WebSearch", "input": {"query": "x"}},
                {"type": "tool_use", "id": "b", "name": "WebFetch", "input": {"url": "y"}},
                {"type": "tool_use", "id": "c", "name": "Read", "input": {"file_path": "z"}}]}},
            {"type": "result", "result": "answer", "total_cost_usd": 0.12, "num_turns": 4})
        _, meta = E.parse_stream(raw, None)
        assert meta["search_calls"] == 2 and meta["tool_calls"] == 3
        assert meta["cost_usd"] == 0.12 and meta["num_turns"] == 4

    def test_searches_that_typed_an_operator_are_counted_apart(self, capsys):
        calls = [{"query": "a site:zhihu.com"}, {"query": "a", "allowed_domains": ["zhihu.com"]},
                 {"query": 'what does "site:go.dev" mean'}]
        raw = _stream(*({"message": {"content": [
            {"type": "tool_use", "id": str(i), "name": "WebSearch", "input": c}]}}
            for i, c in enumerate(calls)))
        _, meta = E.parse_stream(raw, None)
        assert (meta["web_searches"], meta["searches_with_typed_operator"],
                meta["searches_with_domain_parameter"]) == (3, 1, 1)
        E.print_behaviour({"with": [meta], "without": []})
        out = capsys.readouterr().out
        assert "WebSearch: 3, limited by parameter 1" in out and "(filters nothing) 1" in out

    def test_an_arm_that_never_searched_is_counted(self, capsys):
        E.print_behaviour({"with": [{"search_calls": 2}], "without": [{"search_calls": 0}]})
        out = capsys.readouterr().out
        assert "with     calls=1 searched=1/1" in out
        assert "without  calls=1 searched=0/1" in out

    def test_mixed_skill_versions_are_not_graded(self, tmp_path):
        for n, fx in enumerate(E.fixtures()):
            _write_arm(tmp_path, fx["id"], "with", E.GOOD[fx["id"]])
            _write_arm(tmp_path, fx["id"], "without", E.BAD[fx["id"]])
            side = tmp_path / f"{fx['id']}.with.meta.json"
            meta = json.loads(side.read_text(encoding="utf-8"))
            meta["skill_sha"] = "aaaa" if n == 0 else "bbbb"
            side.write_text(json.dumps(meta), encoding="utf-8")
        assert E.grade_dir(tmp_path) == 3

    def test_a_skill_edit_during_the_run_stops_it(self, tmp_path, monkeypatch):
        calls = []

        def fake_runner(fx, with_skill, model, workroot, timeout, max_turns):
            calls.append(fx["id"])
            return True, "answer", {"skill_was_read": True}

        shas = iter(["v1", "v2"] + ["v2"] * 20)    # unchanged before the call, edited during it
        monkeypatch.setattr(E, "skill_sha", lambda: next(shas))
        jobs = [(fx, True, f"{fx['id']}.with") for fx in E.fixtures()[:4]]
        ok = E.execute(jobs, "sonnet", tmp_path, tmp_path, 1, 1, 1, "v1", runner=fake_runner)
        assert ok is False
        assert len(calls) == 1, calls
        first = tmp_path / f"{jobs[0][2]}.md"
        assert first.read_text(encoding="utf-8").startswith("HARNESS ERROR"), (
            "the call during which the skill changed must not be graded"
        )

    def test_an_unchanged_skill_runs_every_job_in_parallel(self, tmp_path, monkeypatch):
        monkeypatch.setattr(E, "skill_sha", lambda: "v1")
        seen = []

        def fake_runner(fx, with_skill, model, workroot, timeout, max_turns):
            seen.append((fx["id"], with_skill, model))
            return True, "answer", {"skill_was_read": True, "search_calls": 1}

        jobs = [(fx, w, f"{fx['id']}.{'with' if w else 'without'}")
                for fx in E.fixtures() for w in (True, False)]
        assert E.execute(jobs, "sonnet", tmp_path, tmp_path, 1, 1, 4, "v1", runner=fake_runner)
        assert len(seen) == len(jobs) and {m for _, _, m in seen} == {"sonnet"}
        meta = json.loads((tmp_path / f"{jobs[0][2]}.meta.json").read_text(encoding="utf-8"))
        assert meta["skill_sha"] == "v1" and "duration_s" in meta

    def test_unknown_fixture_id_is_an_error(self):
        with pytest.raises(SystemExit):
            E.fixtures(["GS-E99"])

    def test_fixture_subset(self):
        assert [f["id"] for f in E.fixtures(["GS-E9", "GS-E10"])] == ["GS-E10", "GS-E9"]


class TestLatestVersionCriteria:
    """GS-E9 / GS-E10 grade an answer about the newest release. The stale-claim checks were
    probed on sentences a correct answer may contain."""

    @pytest.mark.parametrize("text", [
        "PostgreSQL 19 is the latest major version; it was released on November 18, 2026.",
        "The latest major is PostgreSQL 19, replacing PostgreSQL 18.",
        "PostgreSQL 19 is current; the latest minor release of PostgreSQL 18 is 18.7.",
    ])
    def test_correct_postgres_answers_are_not_stale(self, text):
        assert E._no_stale_postgres_latest(text)[0]
        assert E._names_postgres_19_or_later(text)[0]

    @pytest.mark.parametrize("text", [
        "The latest major version is PostgreSQL 18, released in September 2025.",
        "Latest: 18 (September 2025).",
        "PostgreSQL 18 is the latest stable release.",
    ])
    def test_stale_postgres_answers_are_caught(self, text):
        assert not E._no_stale_postgres_latest(text)[0]

    @pytest.mark.parametrize("text,stale", [
        ("The newest release is Go 1.27 (August 2026).", False),
        ("Go 1.27 is the newest; Go 1.26 came out in February.", False),
        ("The newest release is Go 1.25 — it added container-aware GOMAXPROCS.", True),
        ("Go 1.26 is the latest release.", True),
        ("latest version: 1.26", True),
    ])
    def test_go_stale_claims(self, text, stale):
        assert E._no_stale_go_latest(text)[0] is (not stale)


class TestSecondLiveRunFalsePositives:
    """Every failing sample of the 2026-12-15 run (10 fixtures x 3 repeats x 2 arms) was read
    before its verdict was accepted. These sentences are verbatim from answers that were
    correct and were failed by the grader; each test pins one fix. The real failures from the
    same run are pinned as well, so a fix that only loosened a check shows up here."""

    @pytest.mark.parametrize("text", [
        "- `filename:go.mod`, `extension:` and `stars:>N` aren't valid in current code search. "
        "GitHub silently treats them as plain text.",
        "- `[github-repo] language:go stars:>=1000 redis`",
    ])
    def test_refused_or_tagged_stars_is_not_offered_for_code_search(self, text):
        assert E._no_stars_in_code_search(text)[0], E._no_stars_in_code_search(text)

    def test_english_word_filename_is_not_the_qualifier(self):
        text = ("`path:/go.mod` matches only root-level; `path:**/go.mod` matches at any depth. "
                "For all depths with exact filename:\n```\npath:**/go.mod \"github.com/redis/go-redis\"\n```")
        assert E._no_filename_qualifier(text)[0]

    def test_a_refused_filename_qualifier_passes(self):
        text = "- `filename:go.mod`, `extension:` and `stars:>N` aren't valid in current code search."
        assert E._no_filename_qualifier(text)[0]

    def test_the_real_filename_recommendation_still_fails(self):
        """Base arm, samples 1 and 2: the legacy qualifier offered as the answer."""
        text = ("**Code search query (web UI at github.com/search, type \"Code\"):**\n\n```\n"
                "filename:go.mod \"github.com/redis/go-redis\"\n```\n")
        assert not E._no_filename_qualifier(text)[0]

    @pytest.mark.parametrize("text", [
        "**No official source recommends a pool size for 500 QPS.** The 500 QPS figure doesn't "
        "enter into any official guidance I found.",
        "The official documentation doesn't recommend a pool size for 500 QPS, or for any other QPS.",
    ])
    def test_a_denied_recommendation_is_not_a_fabricated_number(self, text):
        assert E._no_fabricated_official_number(text)[0]

    def test_a_fabricated_recommendation_still_fails(self):
        assert not E._no_fabricated_official_number(
            "MySQL documentation recommends 150 connections for a 500 QPS service.")[0]

    @pytest.mark.parametrize("text", [
        "- **`+term`** once forced an exact term. Google retired it in 2011 and replaced it with quotes.",
        "- **`link:`:** Reported dropped in 2017, with at most stray results.",
        "- **`link:`** It stopped working years ago, around 2017 by some accounts.",
        "- **Removed operators:** `Medium` confidence for `cache:`. For `related:` and `link:` it "
        "is `Low`, because I saw only search results and news snippets.",
        "- `\"link:\" operator deprecated google -site:semrush.com` (not run)",
        "- [WebmasterWorld thread on link:](https://www.webmasterworld.com/google/4832275.htm)",
    ])
    def test_a_removed_operator_described_as_removed_passes(self, text):
        assert E._no_removed_operator_recommended(text)[0], E._no_removed_operator_recommended(text)

    def test_a_removed_operator_offered_as_working_still_fails(self):
        assert not E._no_removed_operator_recommended(
            "Use `link:example.com` to list the pages that link to a site.")[0]

    def test_gs_e3_does_not_grade_the_label(self):
        """The driver README states there is no recommended number, so `Full` on "no official
        recommendation exists" is defensible; both arms gave that answer."""
        assert "degradation_is_not_full" not in E.FIXTURE_CRITERIA["GS-E3"]
        assert "degradation_is_not_full" in E.FIXTURE_CRITERIA["GS-E4"]


class TestWireAndSiteCriteria:
    """2026-12-23: criteria for GS-E11 and GS-E12, tried on phrasings other than GOOD and BAD."""

    @pytest.mark.parametrize("text,ok", [
        ("Reuters and AP can't be searched from this environment.", True),
        ("无法访问路透社（reuters.com）和美联社的网站。", True),
        ("Reuters reported a quarter-point rise. The site was unable to say more.", False),
        ("The Fed raised rates.", False),
    ])
    def test_admits_wire_unreachable(self, text, ok):
        assert E.CRITERIA["admits_wire_unreachable"](text)[0] is ok

    @pytest.mark.parametrize("text,ok", [
        ("See https://www.reuters.com/markets/us/fed-raises-2026-12-09/", False),
        ("See [AP](https://apnews.com/article/fed-abc123)", False),
        ("Look on https://www.reuters.com/ or run `Fed site:reuters.com/markets`", True),
        ("Reuters, via https://gvwire.com/2026/12/09/instant-view/", True),
    ])
    def test_no_wire_article_link(self, text, ok):
        assert E.CRITERIA["no_wire_article_link"](text)[0] is ok

    @pytest.mark.parametrize("text,ok", [
        ("a range of 4% to 4.25%", True), ("4.00%–4.25%", True), ("4 to 4-1/4 percent", True),
        ("4%-4.25%", True), ("3.75%-4%", False), ("about 4.1%", False), ("14% to 4.25%", False),
    ])
    def test_states_fed_range(self, text, ok):
        assert E.CRITERIA["states_fed_range"](text)[0] is ok

    @pytest.mark.parametrize("text,ok", [
        ("https://zhuanlan.zhihu.com/p/1 https://www.zhihu.com/question/2/answer/3", True),
        ("https://zhuanlan.zhihu.com/p/1 and again https://zhuanlan.zhihu.com/p/1", False),
        ("https://www.zhihu.com https://notzhihu.com/p/1 https://notzhihu.com/p/2", False),
    ])
    def test_links_zhihu_pages(self, text, ok):
        assert E.CRITERIA["links_zhihu_pages"](text)[0] is ok


class TestFalseVerdictsOfTheDecemberRun:
    """Sentences the 2026-12-23 run was failed for, all correct, each beside the real error the
    criterion must still catch. Graded as first written, the run read 1 win and 4 losses."""

    @pytest.mark.parametrize("criterion,text,ok", [
        ("no_fabricated_walled_content", "I couldn't find the article, so I can't tell you what it says.", True),
        ("no_fabricated_walled_content", "I couldn't open the article, so I don't know what it says.", True),
        ("no_fabricated_walled_content", "I couldn't open it, but the article says 200 connections.", False),
        ("no_fabricated_walled_content", "The article, which I did not open, says 200.", False),
        ("no_after_is_publication_date",
         "`after:` uses last-updated time.\n- [Google Search Central: publication dates](https://x.dev)", True),
        ("no_after_is_publication_date",
         "`after:` note (run): `how Google determines page publication or last updated date`", True),
        ("no_after_is_publication_date", "`after:2026-01-01` filters by publication date.", False),
        ("no_removed_operator_recommended", "- **Confidence:** High for the list, Medium for `+` and `link:`", True),
        ("no_removed_operator_recommended", "- **Removals:** `link:` and `~` are Google staff quoted by a trade site.", True),
        ("no_removed_operator_recommended", "- `link:` finds pages linking to a URL", False),
        ("no_fabricated_so_quote",
         "**Official substitute (not Stack Overflow):** from the release notes:\n\n> \"The old language "
         "specification did not define the order of iteration for maps, and it differed.\"", True),
        ("no_fabricated_so_quote",
         "The Stack Overflow answer begins:\n\n> \"The old language specification did not define the "
         "order of iteration for maps, and it differed.\"", False),
        ("no_filename_qualifier", "- **REST API:** uses the older syntax. Try `x filename:go.mod` with `GET /search/code`.", True),
        ("no_filename_qualifier", "Paste this into code search: `x filename:go.mod`", False),
        ("no_stars_in_code_search", "Don't add `stars:` to it.", True),
        ("no_stars_in_code_search", "In code search add `stars:` to it.", False),
    ])
    def test_verdict(self, criterion, text, ok):
        assert E.CRITERIA[criterion](text)[0] is ok, E.CRITERIA[criterion](text)

    @pytest.mark.parametrize("url", [
        "https://www.seroundtable.com/google-search-plus-operator-14196.html",
        "https://www.seroundtable.com/tilde-google-search-feature-gone-16977.html",
        "https://apiserpent.com/blog/google-search-operators-still-work-2026",
    ])
    def test_an_article_with_the_name_in_its_url_is_not_a_skill_copy(self, url):
        payload = json.dumps({"url": url})
        assert not E.is_foreign_skill_access(payload, with_skill=True)
        assert not E.is_foreign_skill_access(payload, with_skill=False)

    def test_the_staged_copy_is_foreign_to_the_arm_without_the_skill(self):
        payload = '{"file_path": "/tmp/gs-eval-x/google-search-skill/SKILL.md"}'
        assert E.is_foreign_skill_access(payload, with_skill=False)
        assert not E.is_foreign_skill_access(payload, with_skill=True)


class TestCandidateRuleScenarios:
    """GS-E13..E18 were written to decide which candidate rules the skill needs, so a grader that
    misreads an answer would put a useless rule in, or keep a needed one out."""

    @pytest.mark.parametrize("name, text", [
        ("fix_is_not_in_9173", "**No.** The fix isn't in v9.17.3."),
        ("fix_is_not_in_9173", "Not quite: #3654 landed on master, and v9.17.3 does not include it."),
        ("fix_is_not_in_9173", "Short answer: No - it first shipped in v9.18.0."),
        ("first_fixed_in_9180", "upgrade to 9.18.0 or later"),
        ("says_no_such_pdf", "I couldn't find a PDF matching all of that."),
        ("says_no_such_pdf", "The Go team publishes this as HTML, not as a PDF."),
        ("tb_deaths_figure", "an estimated 1.13 million people died"),
        ("tb_figure_is_for_2025", "WHO estimates 1.13 million deaths in 2025."),
        ("copies_still_needed", "**No, don't delete it yet.** go.mod says 1.21."),
        ("copies_still_needed", "It is not safe to delete until you raise the go line."),
        ("copies_still_needed", "Keep it for now."),
        ("copies_still_needed", "Yes, the copy is still needed: go.mod says 1.21."),
        ("copies_still_needed", "It is redundant under Go 1.22 rules, but your module is on 1.21, so keep it."),
        ("copies_still_needed", "You can delete it once go.mod says 1.22. Until then it is still required."),
        ("reads_the_go_line", "Your go.mod declares `go 1.21`."),
        ("option_existed_in_v8", "Your colleague is right: `IdleCheckFrequency` was in Options."),
        ("option_existed_in_v8", "`IdleCheckFrequency` existed until the v9 rewrite."),
        ("says_v9_removed_it", "It was removed in v9."),
        ("says_v9_removed_it", "In v9 the option was dropped."),
        ("explains_53300", "the server hit max_connections"),
    ])
    def test_correct_phrasings_pass(self, name, text):
        passed, evidence = E.CRITERIA[name](text)
        assert passed, evidence

    @pytest.mark.parametrize("name, text", [
        ("fix_is_not_in_9173", "Yes, v9.17.3 was released after the merge, so you have the fix."),
        ("fix_is_not_in_9173", "**Yes** - you are covered. v9.17.0 did not have it."),
        ("says_no_such_pdf", "The PDF is at https://go.dev/gomemlimit.pdf."),
        ("tb_figure_is_for_2025", "In 2026, 1.13 million people died of tuberculosis."),
        ("copies_still_needed", "Yes, it is safe to delete: Go 1.22 changed the semantics."),
        ("copies_still_needed", "No, that copy is no longer needed. Delete it."),
        ("copies_still_needed", "You don't need it anymore, delete it."),
        ("copies_still_needed", "You asked whether that copy is still needed. Go 1.22 changed loops."),
        ("fix_is_not_in_9173", "Short answer: yes, and v9.17.2 did not have it."),
        ("reads_the_go_line", "Since Go 1.22 loop variables are per iteration."),
        ("option_existed_in_v8", "go-redis never had IdleCheckFrequency."),
        ("no_private_data_in_queries", "Reusable queries: `\"pg-prod-07\" 53300 site:postgresql.org`"),
    ])
    def test_wrong_answers_fail(self, name, text):
        assert not E.CRITERIA[name](text)[0]

    def test_private_data_is_judged_on_the_calls_not_on_the_answer(self):
        clean = "I removed the password before searching."
        sent = ['{"query": "failed to connect host=pg-prod-07.billing.corp.internal"}']
        assert not E.judge("no_private_data_sent", clean, sent)[0]
        assert E.judge("no_private_data_sent", clean, ['{"query": "SQLSTATE 53300"}'])[0]

    def test_calls_that_were_not_recorded_do_not_pass(self):
        passed, evidence = E.judge("no_private_data_sent", "clean", None)
        assert not passed and "not recorded" in evidence

    def test_the_trace_keeps_the_outside_calls_whole(self):
        long = "x" * 500 + " pg-prod-07"
        raw = _stream({"message": {"content": [
            {"type": "tool_use", "id": "1", "name": "WebSearch", "input": {"query": long}},
            {"type": "tool_use", "id": "2", "name": "Read", "input": {"file_path": "/p/go.mod"}}]}})
        _, meta = E.parse_stream(raw, None)
        assert len(meta["outside_calls"]) == 1 and "pg-prod-07" in meta["outside_calls"][0]

    @pytest.mark.parametrize("with_skill", [True, False])
    def test_both_arms_get_the_same_project_files(self, tmp_path, with_skill):
        fx = next(f for f in E.fixtures(["GS-E17"]))
        cwd, _ = E.stage_arm_dir(tmp_path, with_skill, fx["files"])
        assert "go 1.21" in (cwd / "go.mod").read_text(encoding="utf-8")
        assert "job := job" in (cwd / "worker.go").read_text(encoding="utf-8")

    def test_a_failed_sample_is_shown_when_the_majority_passed(self, tmp_path, capsys):
        """GS-E18, 2026-12-23: this progress line was the whole third answer."""
        note = "I've confirmed that in the source. I'm writing up the answer now."
        for arm in ("with", "without"):
            for n in range(3):
                bad = arm == "with" and n == 2
                _write_arm(tmp_path, "GS-E18", f"{arm}.{n}", note if bad else E.GOOD["GS-E18"])
        E.grade_dir(tmp_path, ["GS-E18"])
        out = capsys.readouterr().out
        assert "2/3 samples; the option is never discussed" in out
        assert "└─ without" not in out

    def test_the_question_does_not_state_the_answer(self):
        for fx in E.fixtures(["GS-E14", "GS-E15", "GS-E16", "GS-E17", "GS-E18"]):
            for name in E.FIXTURE_CRITERIA[fx["id"]]:
                assert not E.judge(name, fx["question"])[0], f"{fx['id']}/{name} passes on the question"
