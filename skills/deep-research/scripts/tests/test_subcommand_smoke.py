"""End-to-end smoke tests: every subcommand executed for real, offline.

The prior 60+ unit tests covered pure functions only; the regression's sole
script-level check was `--help` — which was the one path that survived the
output→outputexample global-replace accident. Every output-writing
subcommand crashed with `AttributeError: 'Namespace' object has no attribute
'output'` at the moment of persisting results (confirmed in a real session
on 2026-05-07, where the script had to be abandoned mid-research). These
tests execute each subcommand through main() so that parser↔handler drift
can never ship green again. All tests are network-free.
"""

import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "deep_research.py"
SKILL_MD = Path(__file__).resolve().parents[2] / "SKILL.md"

spec = importlib.util.spec_from_file_location("deep_research_smoke", SCRIPT)
deep_research = importlib.util.module_from_spec(spec)
assert spec and spec.loader
sys.modules[spec.name] = deep_research
spec.loader.exec_module(deep_research)


RESULTS_FIXTURE = {
    "results": [
        {
            "query": "go connection pool",
            "title": "Managing connections — pkg.go.dev",
            "url": "https://go.dev/doc/database/manage-connections",
            "snippet": "SetMaxOpenConns sets the maximum number of open connections.",
            "date": "2025-01-01",
            "source_type": "official",
            "source_tier": "T1",
            "classification_basis": "explicit",
            "sponsorship": "none",
            "methodology": "primary documentation",
        },
        {
            "query": "go connection pool",
            "title": "database/sql pooling deep dive",
            "url": "https://example.com/blog/sql-pooling",
            "snippet": "How the pool grows and shrinks.",
            "date": "2025-03-02",
        },
    ]
}


def run_cli(*argv: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *argv],
        capture_output=True,
        text=True,
        timeout=60,
    )


class SubcommandSmokeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.session = self.tmp / "session.json"
        plan_proc = run_cli(
            "plan",
            "--request",
            "Research Go connection pooling.",
            "--mode",
            "standard",
            "--output",
            str(self.session),
        )
        self.assertEqual(0, plan_proc.returncode, plan_proc.stderr)
        self.results = self.tmp / "results.json"
        self.results.write_text(json.dumps(RESULTS_FIXTURE), encoding="utf-8")
        self.content = self.tmp / "content.json"
        self.content.write_text(
            json.dumps({
                "items": [{
                    "url": "https://go.dev/doc/database/manage-connections",
                    "title": "Managing connections",
                    "content": (
                        "SetMaxOpenConns sets the maximum number of open "
                        "connections to the database."
                    ),
                    "word_count": 12,
                    "error": "",
                }]
            }),
            encoding="utf-8",
        )
        self.findings = self.tmp / "findings.json"
        self.findings.write_text(
            json.dumps({
                "findings": [{
                    "title": "Open connection limit",
                    "claim_type": "single_fact",
                    "confidence": "high",
                    "analysis": "SetMaxOpenConns caps open database connections.",
                    "evidence": [{
                        "kind": "web",
                        "url": "https://go.dev/doc/database/manage-connections",
                        "excerpt": (
                            "SetMaxOpenConns sets the maximum number of open "
                            "connections"
                        ),
                    }],
                }],
                "analysis_sections": [],
                "consensus": [],
                "debate": [],
                "gaps": [],
            }),
            encoding="utf-8",
        )

    @unittest.skipUnless(shutil.which("rg"),
                         "ripgrep not installed — the subcommand itself "
                         "fails fast with a clear message (verified below)")
    def test_search_codebase_writes_output(self) -> None:
        (self.tmp / "src").mkdir()
        (self.tmp / "src" / "pool.go").write_text(
            "package pool\n\n// SetMaxOpenConns caps the pool.\n", encoding="utf-8")
        out = self.tmp / "code.json"
        proc = run_cli("search-codebase", "--pattern", "SetMaxOpenConns",
                       "--root", str(self.tmp / "src"), "--output", str(out))
        self.assertEqual(0, proc.returncode, proc.stderr)
        payload = json.loads(out.read_text(encoding="utf-8"))
        self.assertGreaterEqual(payload["total_matches"], 1)
        self.assertIn("output=", proc.stdout)

    def test_search_codebase_without_rg_fails_fast_with_message(self) -> None:
        """Without ripgrep the subcommand must exit 2 with a clear message,
        not crash — this is the exact behavior a CI runner without rg sees."""
        empty_path_dir = self.tmp / "empty-path"
        empty_path_dir.mkdir()
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "search-codebase",
             "--pattern", "x", "--root", str(self.tmp),
             "--output", str(self.tmp / "o.json")],
            capture_output=True, text=True, timeout=60,
            env={"PATH": str(empty_path_dir)},
        )
        self.assertEqual(2, proc.returncode)
        self.assertIn("rg", proc.stderr)

    def test_validate_writes_output(self) -> None:
        out = self.tmp / "validate.json"
        proc = run_cli(
            "validate",
            "--results",
            str(self.results),
            "--content",
            str(self.content),
            "--findings",
            str(self.findings),
            "--output",
            str(out),
        )
        self.assertEqual(0, proc.returncode, proc.stderr)
        payload = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(2, payload["checked_count"])

    def test_report_writes_markdown(self) -> None:
        out = self.tmp / "report.md"
        proc = run_cli("report", "--question", "How does Go pool DB connections?",
                       "--results", str(self.results),
                       "--content", str(self.content),
                       "--findings", str(self.findings),
                       "--session", str(self.session),
                       "--output", str(out))
        self.assertEqual(0, proc.returncode, proc.stderr)
        text = out.read_text(encoding="utf-8")
        self.assertIn("How does Go pool DB connections?", text)
        self.assertIn("## 7) Source Quality Notes", text)
        self.assertIn("go.dev", text)

    def test_fetch_content_rejects_loopback_before_budget_reservation(self) -> None:
        out = self.tmp / "rejected-loopback-content.json"
        before = json.loads(self.session.read_text(encoding="utf-8"))
        proc = run_cli("fetch-content", "--url", "http://127.0.0.1:9/x",
                       "--timeout", "1", "--workers", "1",
                       "--session", str(self.session), "--output", str(out))
        self.assertEqual(2, proc.returncode, proc.stderr)
        self.assertFalse(out.exists())
        after = json.loads(self.session.read_text(encoding="utf-8"))
        self.assertEqual(
            before["usage"]["content_extractions"],
            after["usage"]["content_extractions"],
        )
        self.assertIn("non-public", proc.stderr)

    def test_fetch_content_rejects_file_url_before_reading(self) -> None:
        secret = self.tmp / "secret.txt"
        secret.write_text("must-not-be-read", encoding="utf-8")
        out = self.tmp / "rejected-file-content.json"
        proc = run_cli(
            "fetch-content",
            "--url",
            secret.as_uri(),
            "--session",
            str(self.session),
            "--output",
            str(out),
        )
        self.assertEqual(2, proc.returncode)
        self.assertFalse(out.exists())
        self.assertNotIn("must-not-be-read", proc.stdout + proc.stderr)
        self.assertIn("http/https", proc.stderr)

    def test_reserve_budget_writes_receipt(self) -> None:
        out = self.tmp / "budget.json"
        proc = run_cli(
            "reserve-budget",
            "--session",
            str(self.session),
            "--budget",
            "retrieval_calls",
            "--count",
            "1",
            "--output",
            str(out),
        )
        self.assertEqual(0, proc.returncode, proc.stderr)
        payload = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(1, payload["reserved"])


class PlanRoutingNotice(unittest.TestCase):
    """The caller chooses kind and mode; a keyword guess is always announced."""

    def _plan(self, *flags: str) -> str:
        import contextlib
        import io

        with tempfile.TemporaryDirectory() as tmp:
            args = deep_research.build_parser().parse_args(
                ["plan", "--request", "Should we enable TLS 1.0 fallback in production?",
                 "--output", str(Path(tmp) / "plan.json"), *flags]
            )
            err = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                self.assertEqual(0, int(args.func(args)))
            return err.getvalue()

    def test_explicit_choice_prints_no_notice(self) -> None:
        self.assertEqual("", self._plan("--research-kind", "web", "--mode", "deep"))

    def test_each_guessed_decision_is_named(self) -> None:
        both = self._plan()
        self.assertIn("--research-kind and --mode not given", both)
        only_kind = self._plan("--mode", "deep")
        self.assertIn("--research-kind not given", only_kind)
        self.assertNotIn("--mode not given", only_kind)


class QuickCheckOneShotTests(unittest.TestCase):
    """The Quick collection path must stay one command with every gate intact."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.workdir = Path(self._tmp.name) / "qc"

    def _run(
        self,
        url: str = "https://go.dev/doc/database/manage-connections",
        request: str = "What does SetMaxOpenConns do?",
    ) -> int:
        captured = deep_research.ContentResult(
            url=url,
            final_url=url,
            title="Managing connections",
            content="SetMaxOpenConns sets the maximum number of open connections.",
            word_count=9,
            error="",
            http_status=200,
            fetched_at=deep_research.utc_now_iso(),
        )
        parser = deep_research.build_parser()
        args = parser.parse_args([
            "quick-check",
            "--request", request,
            "--claim", "SetMaxOpenConns caps open connections.",
            "--url", url,
            "--workdir", str(self.workdir),
        ])
        with patch.object(deep_research, "resolve_public_target", return_value=None), \
             patch.object(
                 deep_research, "fetch_contents_parallel", return_value=[captured]
             ):
            return int(args.func(args))

    def test_one_command_produces_the_whole_collection_half(self) -> None:
        self.assertEqual(0, self._run())
        for name in ("session.json", "results.json", "content.json",
                     "findings.template.json"):
            self.assertTrue((self.workdir / name).exists(), name)

    def test_skeleton_carries_the_claim_and_a_support_review_slot(self) -> None:
        self._run()
        template = json.loads(
            (self.workdir / "findings.template.json").read_text(encoding="utf-8")
        )
        finding = template["findings"][0]
        self.assertEqual("SetMaxOpenConns caps open connections.", finding["analysis"])
        self.assertIn("support_review", finding)
        self.assertEqual("single_fact", finding["claim_type"])
        self.assertEqual(1, len(finding["evidence"]))

    def test_skeleton_has_exactly_the_fields_of_the_contract(self) -> None:
        """An extra field is worse than none: `report` ignores it, so what the
        author writes there is lost without a word."""
        self._run()
        template = json.loads(
            (self.workdir / "findings.template.json").read_text(encoding="utf-8")
        )
        contract = (SKILL_MD.parent / "references" / "output-contract-template.md").read_text(
            encoding="utf-8")
        document = contract.split("### Findings document", 1)[1].split("```json", 1)[1]
        self.assertEqual(set(json.loads(document.split("```", 1)[0])), set(template))

    def test_extraction_is_charged_to_the_session_ledger(self) -> None:
        self._run()
        ledger = json.loads((self.workdir / "session.json").read_text(encoding="utf-8"))
        self.assertEqual("quick", ledger["mode"])
        self.assertEqual(1, ledger["usage"]["content_extractions"])
        self.assertEqual(0, ledger["usage"]["retrieval_calls"])

    def test_the_printed_next_step_command_actually_parses(self) -> None:
        """A recipe the parser rejects is worse than no recipe.

        quick-check prints the exact `report --live-web` invocation to run
        next, so that string has to survive the real argument parser.
        """
        import contextlib
        import io
        import shlex

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(0, self._run())
        printed = [
            line.strip()
            for line in buf.getvalue().splitlines()
            if line.strip().startswith("python3 ")
        ]
        self.assertEqual(1, len(printed), buf.getvalue())
        argv = shlex.split(printed[0])[2:]
        parsed = deep_research.build_parser().parse_args(argv)
        self.assertEqual("report", parsed.cmd)
        self.assertTrue(parsed.live_web)
        self.assertTrue(parsed.session, "--live-web recipe must carry --session")

    def test_printed_command_survives_a_question_with_shell_characters(self) -> None:
        """The question used to be quoted with Python repr: with both quote
        kinds bash saw an unterminated string, and with only an apostrophe repr
        switched to double quotes, where `$` and backticks expand."""
        import contextlib
        import io
        import shlex

        question = """Is Go's "http.Client" `$GOPATH`-aware?"""
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(0, self._run(request=question))
        printed = [
            line.strip()
            for line in buf.getvalue().splitlines()
            if line.strip().startswith("python3 ")
        ]
        self.assertEqual(1, len(printed), buf.getvalue())
        try:
            argv = shlex.split(printed[0])
        except ValueError as exc:
            self.fail(f"printed command is not valid shell ({exc}): {printed[0]}")
        script = Path(argv[1])
        self.assertTrue(script.is_absolute(), argv[1])
        self.assertTrue(script.is_file(), argv[1])
        parsed = deep_research.build_parser().parse_args(argv[2:])
        self.assertEqual(question, parsed.question)

    def test_untouched_skeleton_is_not_an_attestation(self) -> None:
        """The template used to pre-fill `stance: supports`, so leaving it as
        written was the passing value."""
        self._run()
        template = json.loads(
            (self.workdir / "findings.template.json").read_text(encoding="utf-8")
        )
        finding = template["findings"][0]
        # Checked directly as well: with the placeholder rationale the verdict
        # below is `unreviewed` even if the stance were `supports` again.
        valid = sys.modules[deep_research.review_claim_support.__module__].VALID_STANCES
        self.assertNotIn(finding["support_review"]["stance"], valid)
        review = deep_research.review_claim_support(
            finding,
            [{"kind": "web", "excerpt": "SetMaxOpenConns sets the maximum number of open connections."}],
        )
        self.assertEqual("unreviewed", review["state"])

    def test_unsafe_target_is_rejected_before_any_fetch(self) -> None:
        parser = deep_research.build_parser()
        args = parser.parse_args([
            "quick-check",
            "--request", "local file read",
            "--url", "http://127.0.0.1/secret",
            "--workdir", str(self.workdir),
        ])
        with patch.object(deep_research, "fetch_contents_parallel") as fetch:
            self.assertEqual(2, int(args.func(args)))
        fetch.assert_not_called()


class ParserHandlerDriftGuards(unittest.TestCase):
    """Lock out the output→outputexample class: every output-writing
    subcommand must expose `args.output`, matching what handlers read."""

    CASES = {
        "retrieve": [
            "retrieve", "--query", "q", "--session", "/tmp/session.json",
            "--output", "/tmp/x.json",
        ],
        "validate": [
            "validate", "--results", "r.json", "--content", "c.json",
            "--findings", "f.json", "--output", "/tmp/x.json",
        ],
        "report": [
            "report", "--question", "q", "--results", "r.json",
            "--content", "c.json", "--findings", "f.json",
            "--session", "/tmp/session.json", "--output", "/tmp/x.md",
        ],
        "fetch-content": [
            "fetch-content", "--url", "http://e.com",
            "--session", "/tmp/session.json", "--output", "/tmp/x.json",
        ],
        "search-codebase": ["search-codebase", "--pattern", "p", "--output", "/tmp/x.json"],
        "snapshot-codebase": [
            "snapshot-codebase", "--root", ".", "--output", "/tmp/x.json",
        ],
        "import-test-receipt": [
            "import-test-receipt", "--receipt", "receipt.json",
            "--code-evidence", "code.json", "--output", "/tmp/x.json",
        ],
        "reserve-budget": [
            "reserve-budget", "--session", "/tmp/session.json",
            "--budget", "retrieval_calls", "--count", "1",
            "--output", "/tmp/x.json",
        ],
        "plan": ["plan", "--request", "q", "--output", "/tmp/x.json"],
    }

    def test_every_subcommand_accepts_output_flag(self) -> None:
        parser = deep_research.build_parser()
        for name, argv in self.CASES.items():
            args = parser.parse_args(argv)
            self.assertTrue(hasattr(args, "output"),
                            f"{name}: parser must define --output (dest=output)")

    def test_corruption_word_absent_from_skill_and_script(self) -> None:
        for path in (SCRIPT, SKILL_MD):
            self.assertNotIn("outputexample", path.read_text(encoding="utf-8"),
                             f"{path.name}: global-replace artifact present")

    def test_skill_documented_flags_exist_in_parser(self) -> None:
        """SKILL.md's Subcommands Reference must not document flags the
        parser does not accept (the doc↔script bridge)."""
        parser = deep_research.build_parser()
        sub_actions = next(a for a in parser._actions
                           if isinstance(a, deep_research.argparse._SubParsersAction))
        known_flags = {}
        for name, sp in sub_actions.choices.items():
            known_flags[name] = {opt for a in sp._actions for opt in a.option_strings}
        doc = SKILL_MD.read_text(encoding="utf-8")
        table = doc.split("## Subcommands Reference")[1].split("##")[0]
        for line in table.splitlines():
            if not line.startswith("| `"):
                continue
            cells = [c.strip().strip("`") for c in line.strip("|").split("|")]
            name = cells[0]
            if name not in known_flags:
                continue
            import re
            for flag in re.findall(r"--[a-z][a-z0-9-]*", cells[2]):
                self.assertIn(flag, known_flags[name],
                              f"SKILL.md documents {flag} for {name!r} but the parser rejects it")


if __name__ == "__main__":
    unittest.main()
