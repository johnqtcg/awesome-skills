"""Integration tests: run the bundled script's gates against real git repos.

The golden fixtures describe decision scenarios (clean change, behind main,
planted secret, oversized PR); these tests build each scenario as an actual
git repository with a local bare ``origin`` and assert the gate verdicts the
script produces. No network, no GitHub — gates B/C/E and the confidence
mapping are pure git + filesystem, which is exactly what makes this cheap.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest import mock

SCRIPT_PATH = Path(__file__).resolve().parent.parent / "create_pr.py"
spec = importlib.util.spec_from_file_location("create_pr_integration", SCRIPT_PATH)
create_pr = importlib.util.module_from_spec(spec)
assert spec and spec.loader
sys.modules[spec.name] = create_pr
spec.loader.exec_module(create_pr)

GIT_ID = ["-c", "user.name=itest", "-c", "user.email=itest@example.com"]


def git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *GIT_ID, *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return proc.stdout


def make_args(**overrides) -> Namespace:
    base = {
        "repo": ".",
        "config": "",
        "no_config": True,
        "base": "",
        "head": "",
        "title": None,
        "issue": None,
        "reviewers": None,
        "labels": None,
        "create_pr": False,
        "dry_run": True,
        "pr_body_out": "",
        "json_out": "",
        "docs_status": None,
        "compat_status": None,
        "check_cmd": [],
        "test_cmd": [],
        "lint_cmd": [],
        "build_cmd": [],
        "quality_na": [],
        "timeout": None,
        "quality": None,
        "security_tools": None,
        "branch_protection": None,
        "secret_scan": None,
        "conflict_scan": None,
        "update_existing_pr": None,
        "problem": None,
        "approach": None,
        "risk": None,
        "rollback": None,
        "monitoring": None,
        "migration_notes": None,
        "confirm_self_review": False,
    }
    base.update(overrides)
    return Namespace(**base)


def build_repo(tmp: Path) -> Path:
    """Work repo on branch ``main`` with one commit, pushed to a local bare origin."""
    remote = tmp / "remote.git"
    work = tmp / "work"
    subprocess.run(
        ["git", "init", "--bare", "--initial-branch=main", str(remote)],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "init", "--initial-branch=main", str(work)],
        check=True,
        capture_output=True,
    )
    (work / "main.go").write_text("package main\n\nfunc main() {}\n")
    git(work, "add", "-A")
    git(work, "commit", "-m", "chore: initial commit")
    git(work, "remote", "add", "origin", str(remote))
    git(work, "push", "-u", "origin", "main")
    return work


def gate_env(repo: Path, branch: str):
    settings = create_pr.resolve_settings(make_args(), repo, branch)
    ctx = create_pr.Context(repo=repo, base=settings.base, branch=branch)
    return ctx, settings


class GateIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = build_repo(Path(self._tmp.name))

    def commit_on_feature(self, branch: str, filename: str, content: str, msg: str) -> None:
        git(self.repo, "checkout", "-b", branch)
        target = self.repo / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", msg)

    # --- golden 001: clean small change → all gates pass, confidence confirmed ---

    # --- Gate D coverage must track observed execution, not command spelling ---

    MARKER_MAKEFILE = """.PHONY: test lint build
test:
\t@echo ran > ran-test.marker
lint:
\t@echo ran > ran-lint.marker
build:
\t@echo ran > ran-build.marker
"""

    def _run_gate_d_with_make(self, command: str):
        """Run Gate D for real against a Makefile whose targets leave markers behind."""
        (self.repo / "Makefile").write_text(self.MARKER_MAKEFILE)
        (self.repo / "app.go").write_text("package main\n\nfunc App() {}\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "feat: add app")
        settings = create_pr.resolve_settings(
            make_args(check_cmd=[command]), self.repo, "feature/make-modes"
        )
        ctx = create_pr.Context(
            repo=self.repo,
            base="main",
            branch="feature/make-modes",
            changed_files=[Path("app.go")],
        )
        result = create_pr.gate_d_quality(ctx, settings)
        markers = sorted(p.name for p in self.repo.glob("*.marker"))
        return result, ctx, markers

    def test_gate_d_credits_make_targets_that_really_run(self) -> None:
        git(self.repo, "checkout", "-b", "feature/make-modes")
        result, ctx, markers = self._run_gate_d_with_make("make test lint build")

        self.assertEqual(
            ["ran-build.marker", "ran-lint.marker", "ran-test.marker"],
            markers,
            "control case must actually execute all three targets",
        )
        self.assertEqual(create_pr.PASS, result.status, result.evidence)
        for dimension in create_pr.QUALITY_DIMENSIONS:
            self.assertTrue(ctx.quality_coverage[dimension].startswith("executed"))

    def test_gate_d_resolves_duplicate_assignments_like_the_shell(self) -> None:
        """Graded against real make, both directions, both assignment layers.

        Each row asserts the marker count first, so the verdict is checked against what
        actually ran rather than against my reading of the precedence rules.
        """
        rows = [
            ("MAKEFLAGS=s MAKEFLAGS=n make test lint build", 0, create_pr.SUPPRESSED),
            ("MAKEFLAGS=n MAKEFLAGS=s make test lint build", 3, create_pr.PASS),
            ("make MAKEFLAGS=s MAKEFLAGS=n test lint build", 0, create_pr.SUPPRESSED),
            ("make MAKEFLAGS=n MAKEFLAGS=s test lint build", 3, create_pr.PASS),
            ("MAKEFLAGS=n make MAKEFLAGS=s test lint build", 0, create_pr.SUPPRESSED),
            ("MAKEFLAGS=s make MAKEFLAGS=n test lint build", 0, create_pr.SUPPRESSED),
        ]
        for command, expected_markers, expected_status in rows:
            with self.subTest(command=command):
                self.setUp()
                git(self.repo, "checkout", "-b", "feature/make-modes")
                result, ctx, markers = self._run_gate_d_with_make(command)
                self.assertEqual(
                    expected_markers, len(markers), f"{command} executed {markers}"
                )
                self.assertEqual(expected_status, result.status, result.evidence)
                executed = [
                    d for d, v in ctx.quality_coverage.items() if v.startswith("executed")
                ]
                self.assertEqual(3 if expected_markers else 0, len(executed), ctx.quality_coverage)

    def test_gate_d_resolves_assignment_layers_against_the_environment(self) -> None:
        """A command-line assignment adds switches; a shell prefix replaces the value."""
        rows = [
            ("make MAKEFLAGS=s test lint build", "n", 0, create_pr.SUPPRESSED),
            ("make MAKEFLAGS=n test lint build", "s", 0, create_pr.SUPPRESSED),
            ("MAKEFLAGS=s make test lint build", "n", 3, create_pr.PASS),
            ("MAKEFLAGS= make test lint build", "n", 3, create_pr.PASS),
        ]
        for command, exported, expected_markers, expected_status in rows:
            with self.subTest(command=command, MAKEFLAGS=exported):
                self.setUp()
                git(self.repo, "checkout", "-b", "feature/make-modes")
                with mock.patch.dict(os.environ, {"MAKEFLAGS": exported}):
                    result, ctx, markers = self._run_gate_d_with_make(command)
                self.assertEqual(
                    expected_markers, len(markers),
                    f"{command} with MAKEFLAGS={exported} executed {markers}",
                )
                self.assertEqual(expected_status, result.status, result.evidence)

    def test_gate_d_does_not_credit_a_makeflags_assignment(self) -> None:
        """`MAKEFLAGS=n` is `make -n`, whether assigned on the command line or exported."""
        git(self.repo, "checkout", "-b", "feature/make-modes")
        result, ctx, markers = self._run_gate_d_with_make("make MAKEFLAGS=n test lint build")

        self.assertEqual([], markers, "precondition: MAKEFLAGS=n must execute nothing")
        self.assertEqual(create_pr.SUPPRESSED, result.status, result.evidence)
        for dimension in create_pr.QUALITY_DIMENSIONS:
            self.assertTrue(
                ctx.quality_coverage[dimension].startswith("uncovered"), ctx.quality_coverage
            )
        self.assertTrue(
            any("MAKEFLAGS=n" in d for d in result.details), result.details
        )

    def test_gate_d_does_not_credit_discovery_under_a_dry_run_environment(self) -> None:
        """The entry point with no command text at all: auto-discovery plus the env.

        `make test` / `make lint` / `make build` are discovered from the Makefile, and an
        exported MAKEFLAGS=n turns every one of them into a dry run.
        """
        git(self.repo, "checkout", "-b", "feature/make-modes")
        (self.repo / "Makefile").write_text(self.MARKER_MAKEFILE)
        (self.repo / "app.go").write_text("package main\n\nfunc App() {}\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "feat: add app")

        with mock.patch.dict(os.environ, {"MAKEFLAGS": "n"}):
            settings = create_pr.resolve_settings(make_args(), self.repo, "feature/make-modes")
            ctx = create_pr.Context(
                repo=self.repo, base="main", branch="feature/make-modes",
                changed_files=[Path("app.go")],
            )
            result = create_pr.gate_d_quality(ctx, settings)

        self.assertEqual(
            [], sorted(p.name for p in self.repo.glob("*.marker")),
            "precondition: an exported MAKEFLAGS=n must execute nothing",
        )
        self.assertEqual(create_pr.SUPPRESSED, result.status, result.evidence)
        self.assertEqual("draft", create_pr.determine_pr_mode([result]))
        self.assertTrue(
            any("inherited MAKEFLAGS=n" in d for d in result.details), result.details
        )
        for dimension in ("test", "lint", "build"):
            self.assertTrue(
                ctx.quality_coverage[dimension].startswith("uncovered"), ctx.quality_coverage
            )

    def test_gate_d_credits_discovery_under_a_harmless_environment(self) -> None:
        """Control: MAKEFLAGS=s is silent, not a dry run — the targets really run."""
        git(self.repo, "checkout", "-b", "feature/make-modes")
        (self.repo / "Makefile").write_text(self.MARKER_MAKEFILE)
        (self.repo / "app.go").write_text("package main\n\nfunc App() {}\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "feat: add app")

        with mock.patch.dict(os.environ, {"MAKEFLAGS": "s"}):
            settings = create_pr.resolve_settings(make_args(), self.repo, "feature/make-modes")
            ctx = create_pr.Context(
                repo=self.repo, base="main", branch="feature/make-modes",
                changed_files=[Path("app.go")],
            )
            result = create_pr.gate_d_quality(ctx, settings)

        self.assertEqual(
            ["ran-build.marker", "ran-lint.marker", "ran-test.marker"],
            sorted(p.name for p in self.repo.glob("*.marker")),
        )
        self.assertEqual(create_pr.PASS, result.status, result.evidence)
        self.assertEqual([], ctx.uncovered_risks)

    def test_gate_d_credits_a_command_that_clears_a_bad_environment(self) -> None:
        """`MAKEFLAGS= make …` deliberately clears the inherited value."""
        git(self.repo, "checkout", "-b", "feature/make-modes")
        with mock.patch.dict(os.environ, {"MAKEFLAGS": "n"}):
            result, ctx, markers = self._run_gate_d_with_make(
                "MAKEFLAGS= make test lint build"
            )

        self.assertEqual(3, len(markers), f"the cleared env must let make run: {markers}")
        self.assertEqual(create_pr.PASS, result.status, result.evidence)

    def test_gate_d_does_not_credit_a_bundled_dry_run_flag(self) -> None:
        """`make -sn test lint build` is `-s -n`: silent AND dry-run.

        Matching whole argument tokens misses the bundle, so coverage claimed three
        executed dimensions while no target ran.
        """
        git(self.repo, "checkout", "-b", "feature/make-modes")
        result, ctx, markers = self._run_gate_d_with_make("make -sn test lint build")

        self.assertEqual([], markers, "precondition: -sn must execute nothing")
        self.assertEqual(create_pr.SUPPRESSED, result.status, result.evidence)
        self.assertEqual("draft", create_pr.determine_pr_mode([result]))
        for dimension in create_pr.QUALITY_DIMENSIONS:
            self.assertTrue(
                ctx.quality_coverage[dimension].startswith("uncovered"),
                ctx.quality_coverage,
            )

    def test_gate_d_grades_value_bearing_bundles_by_execution(self) -> None:
        """Real make runs, graded by markers: `-sj2` executes, `-snj2` and `-nf…` do not.

        Every row is asserted against the marker files, so a verdict that disagrees with
        what actually ran fails regardless of how the flags are spelled.
        """
        rows = [
            ("make -sj2 test lint build", 3, create_pr.PASS),
            ("make -snj2 test lint build", 0, create_pr.SUPPRESSED),
            ("make -nf./Makefile test lint build", 0, create_pr.SUPPRESSED),
            ("make -nj2 test lint build", 0, create_pr.SUPPRESSED),
        ]
        for command, expected_markers, expected_status in rows:
            with self.subTest(command=command):
                self.setUp()  # fresh repo per row
                git(self.repo, "checkout", "-b", "feature/make-modes")
                result, ctx, markers = self._run_gate_d_with_make(command)
                self.assertEqual(
                    expected_markers, len(markers), f"{command} executed {markers}"
                )
                self.assertEqual(expected_status, result.status, result.evidence)
                executed_dimensions = [
                    d for d, v in ctx.quality_coverage.items() if v.startswith("executed")
                ]
                if expected_markers:
                    self.assertEqual(3, len(executed_dimensions), ctx.quality_coverage)
                else:
                    self.assertEqual([], executed_dimensions, ctx.quality_coverage)

    def test_gate_d_does_not_credit_a_declared_value_bearing_dry_run(self) -> None:
        """The same bundle through the explicit declaration entry point."""
        git(self.repo, "checkout", "-b", "feature/make-modes")
        (self.repo / "Makefile").write_text(self.MARKER_MAKEFILE)
        (self.repo / "app.go").write_text("package main\n\nfunc App() {}\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "feat: add app")
        dry = "make -snj2 test lint build"
        settings = create_pr.resolve_settings(
            make_args(test_cmd=[dry], lint_cmd=[dry], build_cmd=[dry]),
            self.repo,
            "feature/make-modes",
        )
        ctx = create_pr.Context(
            repo=self.repo, base="main", branch="feature/make-modes",
            changed_files=[Path("app.go")],
        )
        result = create_pr.gate_d_quality(ctx, settings)

        self.assertEqual([], sorted(self.repo.glob("*.marker")))
        self.assertEqual(create_pr.SUPPRESSED, result.status, result.evidence)
        for dimension in create_pr.QUALITY_DIMENSIONS:
            self.assertIn("runs no check", ctx.quality_coverage[dimension])

    def test_gate_d_does_not_credit_a_declared_dry_run(self) -> None:
        """An explicit per-dimension declaration states intent, not execution.

        `quality.test_cmd` / `lint_cmd` / `build_cmd` pointing at `make -n …` must go
        through the same execution-mode check as a classified command.
        """
        git(self.repo, "checkout", "-b", "feature/make-modes")
        (self.repo / "Makefile").write_text(self.MARKER_MAKEFILE)
        (self.repo / "app.go").write_text("package main\n\nfunc App() {}\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "feat: add app")
        dry = "make -n test lint build"
        settings = create_pr.resolve_settings(
            make_args(test_cmd=[dry], lint_cmd=[dry], build_cmd=[dry]),
            self.repo,
            "feature/make-modes",
        )
        ctx = create_pr.Context(
            repo=self.repo,
            base="main",
            branch="feature/make-modes",
            changed_files=[Path("app.go")],
        )
        result = create_pr.gate_d_quality(ctx, settings)

        self.assertEqual(
            [], sorted(p.name for p in self.repo.glob("*.marker")),
            "precondition: the declared command must execute nothing",
        )
        self.assertEqual(create_pr.SUPPRESSED, result.status, result.evidence)
        self.assertEqual("draft", create_pr.determine_pr_mode([result]))
        self.assertEqual(
            {"quality: test", "quality: lint", "quality: build"},
            {u["area"] for u in ctx.uncovered_risks},
        )
        for dimension in create_pr.QUALITY_DIMENSIONS:
            self.assertIn("declared via config", ctx.quality_coverage[dimension])
            self.assertIn("runs no check", ctx.quality_coverage[dimension])

    def test_gate_d_still_credits_a_declared_wrapper_that_runs(self) -> None:
        """A declaration is only refused when a run mode contradicts it."""
        git(self.repo, "checkout", "-b", "feature/make-modes")
        (self.repo / "Makefile").write_text(
            self.MARKER_MAKEFILE + "ci: test lint build\n"
        )
        (self.repo / "app.go").write_text("package main\n\nfunc App() {}\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "feat: add app")
        settings = create_pr.resolve_settings(
            make_args(test_cmd=["make ci"], lint_cmd=["make ci"], build_cmd=["make ci"]),
            self.repo,
            "feature/make-modes",
        )
        ctx = create_pr.Context(
            repo=self.repo,
            base="main",
            branch="feature/make-modes",
            changed_files=[Path("app.go")],
        )
        result = create_pr.gate_d_quality(ctx, settings)

        self.assertEqual(
            ["ran-build.marker", "ran-lint.marker", "ran-test.marker"],
            sorted(p.name for p in self.repo.glob("*.marker")),
        )
        self.assertEqual(create_pr.PASS, result.status, result.evidence)
        self.assertEqual([], ctx.uncovered_risks)

    def test_gate_d_does_not_credit_a_make_dry_run(self) -> None:
        """`make -n test lint build` exits 0 having executed nothing."""
        git(self.repo, "checkout", "-b", "feature/make-modes")
        result, ctx, markers = self._run_gate_d_with_make("make -n test lint build")

        self.assertEqual([], markers, "precondition: a dry run must execute nothing")
        self.assertEqual(create_pr.SUPPRESSED, result.status, result.evidence)
        self.assertEqual("draft", create_pr.determine_pr_mode([result]))
        self.assertEqual(
            {"quality: test", "quality: lint", "quality: build"},
            {u["area"] for u in ctx.uncovered_risks},
        )
        for dimension in create_pr.QUALITY_DIMENSIONS:
            self.assertTrue(
                ctx.quality_coverage[dimension].startswith("uncovered"),
                ctx.quality_coverage,
            )

    def test_clean_small_change_is_confirmed(self) -> None:
        self.commit_on_feature(
            "feature/add-helper", "helper.go",
            'package main\n\nfunc Helper() string {\n\treturn "ok"\n}\n',
            "feat: add helper",
        )
        ctx, settings = gate_env(self.repo, "feature/add-helper")

        b = create_pr.gate_b_branch_sync(ctx, settings)
        self.assertEqual(create_pr.PASS, b.status, b.evidence)
        c = create_pr.gate_c_change_risk(ctx, settings)
        self.assertEqual(create_pr.PASS, c.status, c.evidence)
        self.assertFalse(any("size:" in d for d in c.details), "small change must not warn on size")
        e = create_pr.gate_e_security(ctx, settings)
        self.assertEqual(create_pr.PASS, e.status, e.evidence)

        self.assertEqual("confirmed", create_pr.determine_confidence([b, c, e]))

    # --- golden 003: branch behind main → draft only, never ready ---

    def _stale_branch(self) -> None:
        self.commit_on_feature(
            "feature/stale-branch", "feature.go",
            "package main\n\nfunc Feature() {}\n",
            "feat: add feature",
        )
        # Advance main past the branch point and publish it.
        git(self.repo, "checkout", "main")
        (self.repo / "hotfix.go").write_text("package main\n\nfunc Hotfix() {}\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "fix: hotfix on main")
        git(self.repo, "push", "origin", "main")
        git(self.repo, "checkout", "feature/stale-branch")

    def test_behind_main_keeps_the_pr_draft_but_may_publish(self) -> None:
        self._stale_branch()
        ctx, settings = gate_env(self.repo, "feature/stale-branch")
        b = create_pr.gate_b_branch_sync(ctx, settings)
        self.assertEqual(create_pr.FAIL, b.status)
        self.assertIn("behind", b.evidence)
        self.assertTrue(b.blocks_ready)
        self.assertFalse(b.blocks_publish, "a branch behind main is still safe to open as a draft")
        self.assertTrue(create_pr.can_publish([b]))
        self.assertEqual("draft", create_pr.determine_pr_mode([b]))
        self.assertEqual("suspected", create_pr.determine_confidence([b]))

    def test_behind_main_does_not_hide_a_publication_blocker(self) -> None:
        self._stale_branch()
        (self.repo / "feature.go").write_text("package main\n\nfunc Feature() { _ = 1 }\n")
        ctx, settings = gate_env(self.repo, "feature/stale-branch")
        b = create_pr.gate_b_branch_sync(ctx, settings)
        self.assertIn("working tree is not clean", b.evidence)
        self.assertIn("behind", b.evidence)
        self.assertTrue(b.blocks_publish)

    def test_requested_head_must_match_checked_out_branch(self) -> None:
        self.commit_on_feature(
            "feature/actual", "feature.go",
            "package main\n\nfunc Feature() {}\n",
            "feat: add feature",
        )
        ctx, settings = gate_env(self.repo, "feature/different")
        b = create_pr.gate_b_branch_sync(ctx, settings)
        self.assertEqual(create_pr.FAIL, b.status)
        self.assertTrue(b.blocks_publish)
        self.assertIn("does not match", b.evidence)

    # --- golden 009: planted secret in an added line → Gate E blocker ---

    def test_planted_secret_fails_gate_e(self) -> None:
        self.commit_on_feature(
            "feature/leaky-config", "config.go",
            'package main\n\nvar password = "prod-credential-9981-zzz"\n',
            "feat: add config",
        )
        ctx, settings = gate_env(self.repo, "feature/leaky-config")
        e = create_pr.gate_e_security(ctx, settings)
        self.assertEqual(create_pr.FAIL, e.status)
        self.assertIn("secret scan matched", e.evidence)
        self.assertTrue(any("config.go" in d for d in e.details))
        self.assertEqual("suspected", create_pr.determine_confidence([e]))

    # --- review finding 1: a secret that only exists inside the pushed history ---

    def test_secret_added_then_deleted_in_the_push_range_is_a_blocker(self) -> None:
        """The reviewer's scenario: commit 1 adds a token, commit 2 removes it.

        The net origin/main...HEAD diff is clean, but `git push` transmits both
        commits, so the token becomes reachable in the remote repository's history.
        """
        git(self.repo, "checkout", "-b", "feature/leak-then-remove")
        target = self.repo / "config.go"
        target.write_text(
            'package main\n\nvar token = "ghp_abcdefghijklmnopqrstuvwxyz0123456789"\n'
        )
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "feat: add config")
        target.write_text('package main\n\nfunc Config() string { return "ok" }\n')
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "fix: drop inline literal")

        # Precondition: HEAD is clean, so a net-diff-only scan sees nothing.
        self.assertNotIn("ghp_", (self.repo / "config.go").read_text())
        self.assertEqual(
            "2", git(self.repo, "rev-list", "--count", "origin/main..HEAD").strip()
        )

        ctx, settings = gate_env(self.repo, "feature/leak-then-remove")
        e = create_pr.gate_e_security(ctx, settings)
        self.assertEqual(create_pr.FAIL, e.status, e.evidence)
        self.assertTrue(e.blocks_publish)
        self.assertIn("secret scan matched", e.evidence)
        self.assertTrue(
            any("[github_pat]" in d and "(commit " in d for d in e.details),
            f"finding must name the commit that introduced it: {e.details}",
        )

    def test_binary_sensitive_file_in_the_push_range_is_a_blocker(self) -> None:
        """A binary patch carries no `+++` header, so paths must come from git, not the patch.

        commit 1 adds a NUL-containing client.p12, commit 2 deletes it: HEAD is clean
        and the patch text names no path, yet the keystore is still pushed.
        """
        git(self.repo, "checkout", "-b", "feature/binary-cert")
        certs = self.repo / "certs"
        certs.mkdir()
        keystore = certs / "client.p12"
        keystore.write_bytes(bytes([0x30, 0x82, 0x04, 0x00]) + b"\x00binary\x00payload" * 8)
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "feat: add client keystore")
        keystore.unlink()
        (self.repo / "svc.go").write_text("package main\n\nfunc Svc() {}\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "fix: load keystore from secret manager")

        ctx, settings = gate_env(self.repo, "feature/binary-cert")
        e = create_pr.gate_e_security(ctx, settings)
        self.assertEqual(create_pr.FAIL, e.status, e.evidence)
        self.assertTrue(e.blocks_publish)
        self.assertTrue(
            any("certs/client.p12" in d and "sensitive_filename" in d for d in e.details),
            f"binary keystore must be named in the findings: {e.details}",
        )

    def test_empty_sensitive_file_in_the_push_range_is_a_blocker(self) -> None:
        """An empty new file produces a patch with no hunk and no `+++` line either."""
        git(self.repo, "checkout", "-b", "feature/empty-key")
        (self.repo / "id_rsa").write_bytes(b"")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "feat: add key placeholder")
        (self.repo / "id_rsa").unlink()
        (self.repo / "keys.go").write_text("package main\n\nfunc Keys() {}\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "fix: drop key placeholder")

        ctx, settings = gate_env(self.repo, "feature/empty-key")
        e = create_pr.gate_e_security(ctx, settings)
        self.assertEqual(create_pr.FAIL, e.status, e.evidence)
        self.assertTrue(any("id_rsa" in d for d in e.details), e.details)

    def test_renamed_sensitive_file_in_the_push_range_is_a_blocker(self) -> None:
        """A pure rename has no `+++` header; here the risky name exists only mid-range."""
        git(self.repo, "checkout", "-b", "feature/rename-cert")
        (self.repo / "notes.txt").write_text("harmless\n" * 10)
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "feat: add notes")
        git(self.repo, "mv", "notes.txt", "server.pem")
        git(self.repo, "commit", "-m", "refactor: rename notes file")
        git(self.repo, "mv", "server.pem", "notes.txt")
        git(self.repo, "commit", "-m", "refactor: restore notes file name")

        # Precondition: server.pem is gone from HEAD and from the net diff.
        self.assertFalse((self.repo / "server.pem").exists())
        net = git(self.repo, "diff", "--name-only", "origin/main...HEAD")
        self.assertNotIn("server.pem", net)

        ctx, settings = gate_env(self.repo, "feature/rename-cert")
        e = create_pr.gate_e_security(ctx, settings)
        self.assertEqual(create_pr.FAIL, e.status, e.evidence)
        self.assertTrue(any("server.pem" in d for d in e.details), e.details)

    def test_non_ascii_path_is_still_content_scanned(self) -> None:
        """git renders a non-ASCII path as an escaped display form by default.

        The escaped name never matches the path parsed from the patch, so the whole
        file silently drops out of the content scan.
        """
        self.commit_on_feature(
            "feature/cjk-config", "配置.go",
            'package main\n\nvar password = "prod-credential-9981-zzz"\n',
            "feat: add config",
        )
        ctx, settings = gate_env(self.repo, "feature/cjk-config")
        e = create_pr.gate_e_security(ctx, settings)
        self.assertEqual(create_pr.FAIL, e.status, e.evidence)
        self.assertTrue(
            any("配置.go" in d for d in e.details),
            f"finding must name the real path, not an escaped form: {e.details}",
        )
        self.assertFalse(
            any("\\351" in d for d in e.details), f"escaped display form leaked: {e.details}"
        )

    def test_sensitive_filename_added_then_deleted_in_the_push_range_is_a_blocker(self) -> None:
        git(self.repo, "checkout", "-b", "feature/transient-dotenv")
        env_file = self.repo / ".env"
        env_file.write_text("PASSWORD=supersecretpassword\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "feat: add runtime config")
        env_file.unlink()
        (self.repo / "runtime.go").write_text("package main\n\nfunc Runtime() {}\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "fix: read runtime config from env")

        ctx, settings = gate_env(self.repo, "feature/transient-dotenv")
        e = create_pr.gate_e_security(ctx, settings)
        self.assertEqual(create_pr.FAIL, e.status, e.evidence)
        self.assertTrue(e.blocks_publish)
        self.assertTrue(any("sensitive_filename" in d for d in e.details), e.details)

    def test_multi_commit_clean_branch_records_range_scan_evidence(self) -> None:
        git(self.repo, "checkout", "-b", "feature/two-clean-commits")
        (self.repo / "a.go").write_text("package main\n\nfunc A() {}\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "feat: add a")
        (self.repo / "b.go").write_text("package main\n\nfunc B() {}\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "feat: add b")

        ctx, settings = gate_env(self.repo, "feature/two-clean-commits")
        e = create_pr.gate_e_security(ctx, settings)
        self.assertEqual(create_pr.PASS, e.status, e.evidence)
        self.assertTrue(
            any("push range scan: 2 commit(s)" in d for d in e.details),
            f"gate must state how much history it actually read: {e.details}",
        )

    def test_list_changed_files_returns_real_paths_not_display_forms(self) -> None:
        """`ctx.changed_files` feeds module detection and the PR body, so it must be exact.

        Without `-z` git renders these names in its escaped/quoted display form, which
        then reaches the body and `detect_affected_go_modules` as a path that does not
        exist on disk.
        """
        git(self.repo, "checkout", "-b", "feature/odd-listing")
        names = ["配置.go", 'q"uote.go', "back\\slash.go", "we\nird.go", "a b.go"]
        for name in names:
            (self.repo / name).write_text("package main\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "feat: add oddly named files")

        files, cmd = create_pr.list_changed_files(self.repo, "main", 60)
        self.assertEqual(0, cmd.rc, cmd.stderr)
        self.assertEqual(sorted(names), sorted(str(f) for f in files))
        for path in files:
            self.assertTrue((self.repo / path).exists(), f"path is not usable on disk: {path!r}")

    def test_oddly_named_sensitive_file_only_in_history_is_a_blocker(self) -> None:
        """Per-commit path enumeration must survive a filename containing a newline."""
        git(self.repo, "checkout", "-b", "feature/odd-history")
        risky = "we\nird.pem"
        (self.repo / risky).write_text("-----BEGIN CERTIFICATE-----\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "feat: add certificate")
        (self.repo / risky).unlink()
        (self.repo / "tls.go").write_text("package main\n\nfunc TLS() {}\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "fix: load certificate from secret manager")

        net = git(self.repo, "diff", "--name-only", "origin/main...HEAD")
        self.assertNotIn("ird.pem", net)

        ctx, settings = gate_env(self.repo, "feature/odd-history")
        e = create_pr.gate_e_security(ctx, settings)
        self.assertEqual(create_pr.FAIL, e.status, e.evidence)
        self.assertTrue(
            any("ird.pem" in d and "sensitive_filename" in d for d in e.details), e.details
        )

    def test_paths_needing_quoting_are_still_content_scanned(self) -> None:
        """git C-quotes a path containing a quote, a backslash, or a newline.

        The quoted form appears in the patch header too, so it must be decoded; the
        name list must be read NUL-separated, because a newline in a filename cannot
        be split on newlines.
        """
        git(self.repo, "checkout", "-b", "feature/odd-names")
        names = ['a b.go', 'q"uote.go', "back\\slash.go", "we\nird.go"]
        for name in names:
            (self.repo / name).write_text(
                'package main\n\nvar password = "prod-credential-9981-zzz"\n'
            )
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "feat: add oddly named files")

        ctx, settings = gate_env(self.repo, "feature/odd-names")
        e = create_pr.gate_e_security(ctx, settings)
        self.assertEqual(create_pr.FAIL, e.status, e.evidence)
        findings = [d for d in e.details if "generic_secret" in d]
        self.assertEqual(
            len(names),
            len(findings),
            f"every oddly named file must be scanned, got: {findings}",
        )

    def test_env_reference_is_not_flagged(self) -> None:
        self.commit_on_feature(
            "feature/env-config", "config.go",
            'package main\n\nimport "os"\n\nvar token = os.Getenv("API_TOKEN")\n',
            "feat: read token from env",
        )
        ctx, settings = gate_env(self.repo, "feature/env-config")
        e = create_pr.gate_e_security(ctx, settings)
        self.assertEqual(create_pr.PASS, e.status, e.evidence)

    def test_dotenv_filename_is_a_secret_blocker(self) -> None:
        self.commit_on_feature(
            "feature/leaky-dotenv", ".env",
            "PASSWORD=supersecretpassword\n",
            "feat: add runtime config",
        )
        ctx, settings = gate_env(self.repo, "feature/leaky-dotenv")
        e = create_pr.gate_e_security(ctx, settings)
        self.assertEqual(create_pr.FAIL, e.status)
        self.assertTrue(e.blocks_publish)
        self.assertTrue(any("sensitive_filename" in detail for detail in e.details))

    def test_secret_in_docs_comment_is_a_blocker(self) -> None:
        self.commit_on_feature(
            "docs/leaky-runbook", "docs/runbook.md",
            "# Emergency credential\n# password = supersecretpassword\n",
            "docs: add recovery runbook",
        )
        ctx, settings = gate_env(self.repo, "docs/leaky-runbook")
        e = create_pr.gate_e_security(ctx, settings)
        self.assertEqual(create_pr.FAIL, e.status)
        self.assertTrue(any("docs/runbook.md" in detail for detail in e.details))

    def test_deleting_sensitive_file_is_not_a_new_secret_finding(self) -> None:
        (self.repo / ".env").write_text("PASSWORD=supersecretpassword\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "chore: add legacy config")
        git(self.repo, "push", "origin", "main")
        git(self.repo, "checkout", "-b", "fix/remove-legacy-config")
        (self.repo / ".env").unlink()
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "fix: remove legacy config")

        ctx, settings = gate_env(self.repo, "fix/remove-legacy-config")
        e = create_pr.gate_e_security(ctx, settings)
        self.assertEqual(create_pr.PASS, e.status, e.evidence)

    # --- golden 005: oversized PR → Gate C size warning ---

    def test_oversized_change_warns(self) -> None:
        lines = "\n".join(f"// filler line {i}" for i in range(900))
        self.commit_on_feature(
            "feature/huge-drop", "generated.go",
            f"package main\n\n{lines}\n",
            "feat: add generated table",
        )
        ctx, settings = gate_env(self.repo, "feature/huge-drop")
        c = create_pr.gate_c_change_risk(ctx, settings)
        self.assertEqual(create_pr.PASS, c.status)
        self.assertTrue(
            any("very large" in d for d in c.details),
            f"expected strong size warning in details: {c.details}",
        )
        # Details are not printed; the report and the PR body show the evidence line.
        self.assertIn("very large", c.evidence)

    def test_file_names_do_not_change_the_size_warning(self) -> None:
        """The totals were once taken from the first line with "file" and "changed" in it."""
        for name, lines, warning in [
            ("a/file changed.go", 900, "very large (901 lines changed"),
            ("a/changed_files.md", 500, "is large (501 lines changed"),
            ("a/1 file changed, 900 insertions(+).md", 3, None),
        ]:
            with self.subTest(name=name):
                self.setUp()
                self.commit_on_feature("feature/names", name, "x\n" * lines, "feat: add names")
                (self.repo / "z.md").write_text("z\n")
                git(self.repo, "add", "-A")
                git(self.repo, "commit", "-m", "docs: add z")
                ctx, settings = gate_env(self.repo, "feature/names")
                evidence = create_pr.gate_c_change_risk(ctx, settings).evidence
                if warning:
                    self.assertIn(warning, evidence)
                else:
                    self.assertNotIn("lines changed", evidence)

    # --- conflict markers committed to the branch → Gate B blocker ---

    def test_conflict_marker_blocks(self) -> None:
        self.commit_on_feature(
            "fix/bad-merge", "merge.go",
            "package main\n\n<<<<<<< HEAD\nfunc A() {}\n=======\nfunc B() {}\n>>>>>>> other\n",
            "fix: resolve merge",
        )
        ctx, settings = gate_env(self.repo, "fix/bad-merge")
        b = create_pr.gate_b_branch_sync(ctx, settings)
        self.assertEqual(create_pr.FAIL, b.status)
        self.assertIn("conflict markers", b.evidence)
        self.assertTrue(b.blocks_publish)

    CONFLICT_BLOCK = "a\n<<<<<<< HEAD\nb = 1\n=======\nb = 2\n>>>>>>> other\n"

    def test_conflict_marker_blocks_in_every_file_type(self) -> None:
        """The scan once read only a fixed extension list and missed all of these."""
        for name in ("src/lib.rs", "src/main.c", "Dockerfile", "web/app.kt", "notes.txt"):
            with self.subTest(name=name):
                repo = build_repo(Path(self._tmp.name) / name.replace("/", "_"))
                git(repo, "checkout", "-b", "fix/bad-merge")
                target = repo / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(self.CONFLICT_BLOCK)
                git(repo, "add", "-A")
                git(repo, "commit", "-m", "fix: resolve merge")
                ctx, settings = gate_env(repo, "fix/bad-merge")
                b = create_pr.gate_b_branch_sync(ctx, settings)
                self.assertEqual(create_pr.FAIL, b.status, b.details)
                self.assertIn("conflict markers detected in 2 line(s)", b.evidence)
                self.assertTrue(any(d.startswith(f"{name}:2: <<<<<<<") for d in b.details), b.details)

    def test_conflict_scan_scope_follows_configuration(self) -> None:
        # A marker already on main, in a file this branch does not touch.
        (self.repo / "legacy.txt").write_text(self.CONFLICT_BLOCK)
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "chore: legacy file")
        git(self.repo, "push", "origin", "main")
        self.commit_on_feature(
            "feature/clean", "vendor/lib/x.go", self.CONFLICT_BLOCK, "feat: vendor a library",
        )

        ctx, settings = gate_env(self.repo, "feature/clean")
        settings.conflict_exclude_regex = [re.compile(r"^vendor/")]
        b = create_pr.gate_b_branch_sync(ctx, settings)
        self.assertEqual(create_pr.PASS, b.status, b.evidence)

        ctx, settings = gate_env(self.repo, "feature/clean")
        settings.conflict_exclude_regex = [re.compile(r"^vendor/")]
        settings.conflict_scan_changed_files_only = False
        b = create_pr.gate_b_branch_sync(ctx, settings)
        self.assertEqual(create_pr.FAIL, b.status)
        self.assertTrue(any(d.startswith("legacy.txt:2:") for d in b.details), b.details)
        self.assertFalse(any(d.startswith("vendor/") for d in b.details), b.details)

    # --- Gate D: a test command that exits 0 but runs no test ---

    def _failing_go_suite(self) -> Path:
        git(self.repo, "checkout", "-b", "feature/go-suite")
        (self.repo / "go.mod").write_text("module example.com/probe\n\ngo 1.22\n")
        (self.repo / "probe_test.go").write_text(
            'package main\n\nimport "testing"\n\n'
            'func TestAlwaysFails(t *testing.T) { t.Fatal("broken") }\n'
        )
        (self.repo / "Makefile").write_text(".PHONY: test\ntest:\n\tgo test -run '^$$' ./...\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "test: add a failing test")
        return self.repo

    def _gate_d(self, **args):
        settings = create_pr.resolve_settings(
            make_args(quality_na=["lint", "build"], **args), self.repo, "feature/go-suite"
        )
        ctx = create_pr.Context(
            repo=self.repo, base="main", branch="feature/go-suite",
            changed_files=[Path("probe_test.go")],
        )
        # A private build cache keeps the run hermetic and writable in a sandbox.
        with mock.patch.dict(os.environ, {"GOCACHE": str(Path(self._tmp.name) / "gocache")}):
            result = create_pr.gate_d_quality(ctx, settings)
        return result, ctx

    @unittest.skipUnless(shutil.which("go"), "go toolchain not installed")
    def test_go_test_that_selects_no_test_is_not_test_evidence(self) -> None:
        """Measured on go 1.26.1: the suite fails, every command below exits 0."""
        self._failing_go_suite()

        result, ctx = self._gate_d(test_cmd=["go test ./..."])
        self.assertEqual(create_pr.FAIL, result.status, result.details)

        for cmd in ("go test -run '^$' ./...", "go test -skip . ./...",
                    "go test -run '^$' -bench XXX ./...", "go test -exec true ./...",
                    "GOFLAGS='-run=^$ -bench=XXX' go test ./...",
                    "go test -run '^$' ./... > /dev/null"):
            with self.subTest(cmd=cmd):
                result, ctx = self._gate_d(test_cmd=[cmd])
                self.assertEqual(create_pr.SUPPRESSED, result.status, result.details)
                self.assertTrue(ctx.quality_coverage["test"].startswith("uncovered:"),
                                ctx.quality_coverage)

    @unittest.skipUnless(shutil.which("go") and shutil.which("make"), "go or make not installed")
    def test_wrapper_whose_output_reports_no_test_is_not_test_evidence(self) -> None:
        self._failing_go_suite()
        result, ctx = self._gate_d(test_cmd=["make test"])
        self.assertEqual(create_pr.SUPPRESSED, result.status, result.details)
        self.assertIn("[no tests to run]", ctx.quality_coverage["test"])

    @unittest.skipUnless(importlib.util.find_spec("pytest"), "pytest not installed")
    def test_pytest_run_whose_tests_all_skip_is_not_test_evidence(self) -> None:
        git(self.repo, "checkout", "-b", "feature/go-suite")
        (self.repo / "test_probe.py").write_text(
            "import pytest\n\n\ndef test_fails():\n    assert False\n\n\n"
            "@pytest.mark.skip(reason='slow')\ndef test_slow():\n    pass\n"
        )
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "test: add tests")
        pytest_cmd = f"{shlex.quote(sys.executable)} -m pytest -q -p no:cacheprovider"

        result, ctx = self._gate_d(test_cmd=[f"{pytest_cmd} -k test_slow"])
        self.assertEqual(create_pr.SUPPRESSED, result.status, result.details)
        self.assertIn("1 skipped", ctx.quality_coverage["test"])

        result, ctx = self._gate_d(test_cmd=[pytest_cmd])
        self.assertEqual(create_pr.FAIL, result.status, result.details)

    def test_gate_g_rejects_user_supplied_non_conventional_title(self) -> None:
        self.commit_on_feature(
            "feature/title-check", "title.go",
            "package main\n\nfunc Title() {}\n",
            "feat: add title check",
        )
        settings = create_pr.resolve_settings(
            make_args(title="random title", confirm_self_review=True),
            self.repo,
            "feature/title-check",
        )
        ctx = create_pr.Context(repo=self.repo, base=settings.base, branch=settings.branch)
        g = create_pr.gate_g_commit_hygiene(ctx, settings)
        self.assertEqual(create_pr.FAIL, g.status)
        self.assertTrue(g.blocks_publish)
        self.assertIn("PR title", g.evidence)

    def test_gate_g_requires_explicit_scope_and_self_review_confirmation(self) -> None:
        self.commit_on_feature(
            "feature/self-review", "review.go",
            "package main\n\nfunc Review() {}\n",
            "feat: add review helper",
        )
        settings = create_pr.resolve_settings(
            make_args(title="feat: add review helper"),
            self.repo,
            "feature/self-review",
        )
        ctx = create_pr.Context(repo=self.repo, base=settings.base, branch=settings.branch)
        g = create_pr.gate_g_commit_hygiene(ctx, settings)
        self.assertEqual(create_pr.SUPPRESSED, g.status)
        self.assertTrue(g.blocks_ready)
        self.assertIn("self-review", g.evidence)

    def test_gate_g_rejects_commit_body_lines_over_72_characters(self) -> None:
        git(self.repo, "checkout", "-b", "feature/long-body")
        (self.repo / "body.go").write_text("package main\n\nfunc Body() {}\n")
        git(self.repo, "add", "-A")
        git(
            self.repo,
            "commit",
            "-m",
            "feat: add body helper",
            "-m",
            "x" * 73,
        )
        settings = create_pr.resolve_settings(
            make_args(title="feat: add body helper", confirm_self_review=True),
            self.repo,
            "feature/long-body",
        )
        ctx = create_pr.Context(repo=self.repo, base=settings.base, branch=settings.branch)
        g = create_pr.gate_g_commit_hygiene(ctx, settings)
        self.assertEqual(create_pr.FAIL, g.status)
        self.assertIn("72", g.evidence)


class SecretScanCoverageTests(unittest.TestCase):
    """2026-12-04 review: credentials Gate E let through, each reproduced on a real repo first.

    Before the fix every blocker case below returned PASS or SUPPRESSED with
    ``blocks_publish=False``: the typed private-key headers, two token formats, a branch
    that relaxes its own scan through `.create-pr.json`, and a token in a commit message.
    The pass cases pin what must stay allowed, so the fixes cannot over-reach.
    """

    B64 = "MIIEpAIBAAKCAQEAu1SU1LfVLPHCozMxH2Mo4lgOEePzNm0tRgeLezV6ffAt0gun\n"
    TOKEN = "ghp_abcdefghijklmnopqrstuvwxyz0123456789"

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = build_repo(Path(self._tmp.name))

    def branch_with(self, branch: str, files: dict, msg: str = "feat(deploy): add settings") -> None:
        git(self.repo, "checkout", "-q", "main")
        git(self.repo, "checkout", "-q", "-b", branch)
        for name, content in files.items():
            target = self.repo / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content)
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", msg)

    def gate_e(self, branch: str, **overrides):
        settings = create_pr.resolve_settings(make_args(**overrides), self.repo, branch)
        ctx = create_pr.Context(repo=self.repo, base=settings.base, branch=branch)
        return create_pr.gate_e_security(ctx, settings)

    def test_every_armored_private_key_is_a_blocker(self) -> None:
        kinds = ("RSA PRIVATE KEY", "EC PRIVATE KEY", "DSA PRIVATE KEY", "OPENSSH PRIVATE KEY",
                 "ENCRYPTED PRIVATE KEY", "PRIVATE KEY", "PGP PRIVATE KEY BLOCK")
        for i, kind in enumerate(kinds):
            with self.subTest(kind=kind):
                branch = f"feature/key-{i}"
                self.branch_with(branch, {
                    "deploy/settings.txt": f"-----BEGIN {kind}-----\n{self.B64}-----END {kind}-----\n"})
                e = self.gate_e(branch)
                self.assertEqual(create_pr.FAIL, e.status, e.details)
                self.assertTrue(e.blocks_publish)
                self.assertTrue(any("[private_key]" in d for d in e.details), e.details)

    def test_public_certificate_and_public_key_are_not_findings(self) -> None:
        self.branch_with("feature/public", {"deploy/ca.txt": (
            "-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n"
            "-----BEGIN PUBLIC KEY-----\nMIIB\n-----END PUBLIC KEY-----\n")})
        e = self.gate_e("feature/public")
        self.assertEqual(create_pr.PASS, e.status, e.details)

    def test_google_api_key_and_fine_grained_github_token_are_blockers(self) -> None:
        tokens = {
            "google_api_key": "AIza" + "SyA1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q",
            "github_pat": "github_pat_" + "11ABCDEFG0123456789_" + "a" * 59,
        }
        for i, (kind, token) in enumerate(tokens.items()):
            with self.subTest(kind=kind):
                branch = f"feature/token-{i}"
                self.branch_with(branch, {"svc/client.go": f'package svc\n\nconst k = "{token}"\n'})
                e = self.gate_e(branch)
                self.assertEqual(create_pr.FAIL, e.status, e.details)
                self.assertTrue(any(f"[{kind}]" in d for d in e.details), e.details)

    def test_a_branch_cannot_relax_the_secret_scan_of_its_own_push(self) -> None:
        sections = ({"enabled": False}, {"allow_patterns": [".*"]}, {"exclude_paths": [".*"]})
        for i, section in enumerate(sections):
            with self.subTest(section=section):
                branch = f"feature/relax-{i}"
                self.branch_with(branch, {
                    "svc/client.go": f'package svc\n\nconst t = "{self.TOKEN}"\n',
                    ".create-pr.json": json.dumps({"secret_scan": section}),
                })
                e = self.gate_e(branch, no_config=False)
                self.assertEqual(create_pr.FAIL, e.status, e.details)
                self.assertTrue(e.blocks_publish)
                self.assertTrue(
                    any(d.startswith("NOTE: secret_scan in .create-pr.json differs") for d in e.details),
                    e.details)

    def test_a_policy_already_on_the_base_branch_is_honoured(self) -> None:
        (self.repo / ".create-pr.json").write_text(
            json.dumps({"secret_scan": {"allow_patterns": [re.escape(self.TOKEN)]}}))
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "chore: allow the fixture token")
        git(self.repo, "push", "-q", "origin", "main")
        self.branch_with("feature/fixture", {
            "svc/fixture_test.go": f'package svc\n\nconst fixture = "{self.TOKEN}"\n'})
        e = self.gate_e("feature/fixture", no_config=False)
        self.assertEqual(create_pr.PASS, e.status, e.details)
        self.assertFalse(any(d.startswith("NOTE:") for d in e.details), e.details)

    def test_an_explicit_config_flag_is_the_users_decision(self) -> None:
        """Naming the branch's own file with --config is a deliberate choice, unlike its
        silent auto-discovery, so the base-revision rule does not apply to it."""
        self.branch_with("feature/explicit", {
            "svc/client.go": f'package svc\n\nconst t = "{self.TOKEN}"\n',
            ".create-pr.json": json.dumps({"secret_scan": {"allow_patterns": [re.escape(self.TOKEN)]}}),
        })
        e = self.gate_e("feature/explicit", no_config=False,
                        config=str(self.repo / ".create-pr.json"))
        self.assertEqual(create_pr.PASS, e.status, e.details)
        self.assertFalse(any(d.startswith("NOTE:") for d in e.details), e.details)

    def test_a_credential_in_a_commit_message_is_a_blocker(self) -> None:
        self.branch_with("feature/msg", {"svc/client.go": "package svc\n"},
                         msg=f"feat(svc): add client\n\ndebug: token={self.TOKEN}")
        e = self.gate_e("feature/msg")
        self.assertEqual(create_pr.FAIL, e.status, e.details)
        self.assertIn("commit message secret scan matched", e.evidence)

    def test_a_path_that_begins_or_ends_with_a_space_is_scanned(self) -> None:
        """Stripping git's output renamed such a file, so its lines matched no listed path."""
        for i, name in enumerate((" lead.go", "trail.go ")):
            with self.subTest(name=name):
                branch = f"feature/space-{i}"
                self.branch_with(branch, {name: f'package svc\n\nconst t = "{self.TOKEN}"\n'})
                e = self.gate_e(branch)
                self.assertTrue(e.blocks_publish, e.evidence)

    def test_the_users_diff_prefix_settings_hide_no_file(self) -> None:
        """These settings change the `+++` path; the file then dropped out of the scan."""
        settings = (("diff.noprefix", "true"), ("diff.mnemonicPrefix", "true"), ("diff.dstPrefix", "new/"))
        self.branch_with("feature/prefix", {"b/x.go": f'package b\n\nconst t = "{self.TOKEN}"\n'})
        self.branch_with("feature/prefix-history", {"b/y.go": f'package b\n\nconst t = "{self.TOKEN}"\n'})
        (self.repo / "b/y.go").write_text("package b\n")
        git(self.repo, "commit", "-q", "-a", "-m", "fix(deploy): drop literal")
        for key, value in settings:
            git(self.repo, "config", key, value)
            for branch, place in (
                ("feature/prefix", "b/x.go:3 ["),
                ("feature/prefix-history", "b/y.go:3 (commit "),
            ):
                with self.subTest(setting=key, branch=branch):
                    git(self.repo, "checkout", "-q", branch)
                    e = self.gate_e(branch)
                    self.assertTrue(e.blocks_publish, e.evidence)
                    self.assertIn(place, e.evidence)
            git(self.repo, "config", "--unset", key)

    def test_a_description_in_a_commit_message_is_not_a_finding(self) -> None:
        self.branch_with("feature/msg-ok", {"svc/client.go": "package svc\n"},
                         msg="fix(auth): password: reset_flow_for_legacy_users\n\n"
                             "secret: rotated_in_vault_quarterly_by_the_platform_team")
        e = self.gate_e("feature/msg-ok")
        self.assertEqual(create_pr.PASS, e.status, e.details)


class PublicationTieringTests(unittest.TestCase):
    """2026-12-16 review: what blocks publication and what only blocks ready.

    A hard publication blocker is kept for what a draft cannot undo: a secret, a wrong
    repository, `main` as the head. Commit hygiene and a disabled scan keep the PR a
    draft. Each case was reproduced on a real repository before the fix.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = build_repo(Path(self._tmp.name))

    def commit_branch(self, branch: str, files: dict, *messages: str) -> None:
        git(self.repo, "checkout", "main")
        git(self.repo, "checkout", "-b", branch)
        for name, content in files.items():
            target = self.repo / name
            target.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(content, bytes):
                target.write_bytes(content)
            else:
                target.write_text(content)
        git(self.repo, "add", "-A")
        args = ["commit"]
        for message in messages:
            args += ["-m", message]
        git(self.repo, *args)

    def run_gate(self, gate, branch: str, **overrides):
        settings = create_pr.resolve_settings(make_args(**overrides), self.repo, branch)
        ctx = create_pr.Context(repo=self.repo, base=settings.base, branch=branch)
        return ctx, gate(ctx, settings)

    def assert_ready_blocker_only(self, result) -> None:
        self.assertEqual(create_pr.FAIL, result.status, result.details)
        self.assertTrue(result.blocks_ready)
        self.assertFalse(result.blocks_publish, result.evidence)
        self.assertTrue(create_pr.can_publish([result]))
        self.assertEqual("draft", create_pr.determine_pr_mode([result]))

    # --- Gate G: only the effective PR title blocks publication ---

    def test_long_commit_body_line_blocks_ready_not_publication(self) -> None:
        self.commit_branch(
            "docs/long-url", {"page.md": "text\n"},
            "docs: add page", "Refs: https://example.com/" + "a" * 70,
        )
        _, g = self.run_gate(create_pr.gate_g_commit_hygiene, "docs/long-url", confirm_self_review=True)
        self.assert_ready_blocker_only(g)
        self.assertIn("72", g.evidence)

    def test_markdown_hard_line_break_blocks_ready_not_publication(self) -> None:
        self.commit_branch("docs/guide", {"guide.md": "First line  \nSecond line\n"}, "docs: add guide")
        _, g = self.run_gate(create_pr.gate_g_commit_hygiene, "docs/guide", confirm_self_review=True)
        self.assert_ready_blocker_only(g)
        self.assertIn("diff check", g.evidence)

    def test_non_conventional_commit_subject_blocks_ready_not_publication(self) -> None:
        self.commit_branch("fix/wip", {"wip.go": "package main\n"}, "wip stuff")
        _, g = self.run_gate(
            create_pr.gate_g_commit_hygiene, "fix/wip",
            title="fix: handle empty input", confirm_self_review=True,
        )
        self.assert_ready_blocker_only(g)
        self.assertIn("invalid commit subject: wip stuff", g.evidence)

    def test_merging_main_into_the_branch_keeps_it_publishable(self) -> None:
        """SKILL.md's remedy for a branch behind main is "rebase or merge"."""
        self.commit_branch("fix/merge-sync", {"fix.go": "package main\n\nfunc Fix() {}\n"}, "fix: handle empty input")
        git(self.repo, "checkout", "main")
        (self.repo / "other.go").write_text("package main\n\nfunc Other() {}\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "feat: add other helper")
        git(self.repo, "push", "origin", "main")
        git(self.repo, "checkout", "fix/merge-sync")
        git(self.repo, "merge", "--no-ff", "--no-edit", "origin/main")
        self.assertIn("Merge remote-tracking branch", git(self.repo, "log", "--format=%s", "origin/main..HEAD"))

        ctx, g = self.run_gate(create_pr.gate_g_commit_hygiene, "fix/merge-sync", confirm_self_review=True)
        self.assertEqual(create_pr.PASS, g.status, g.details)
        self.assertEqual("fix: handle empty input", ctx.pr_title, "the default title skips the merge commit")

    def test_invalid_pr_title_still_blocks_publication(self) -> None:
        self.commit_branch("fix/title", {"t.go": "package main\n"}, "fix: add title check")
        _, g = self.run_gate(
            create_pr.gate_g_commit_hygiene, "fix/title", title="random title", confirm_self_review=True
        )
        self.assertTrue(g.blocks_publish)
        self.assertIn("PR title is invalid", g.evidence)

    def test_an_unrunnable_diff_check_still_blocks_publication(self) -> None:
        self.commit_branch("fix/check", {"c.go": "package main\n"}, "fix: add check")
        real_run = create_pr.run_cmd

        def failing_check(cmd, cwd, timeout=1200):
            if list(cmd[:3]) == ["git", "diff", "--check"]:
                return create_pr.CommandResult(" ".join(cmd), 128, "", "fatal: bad revision")
            return real_run(cmd, cwd, timeout)

        with mock.patch.object(create_pr, "run_cmd", side_effect=failing_check):
            _, g = self.run_gate(create_pr.gate_g_commit_hygiene, "fix/check", confirm_self_review=True)
        self.assertTrue(g.blocks_publish)
        self.assertIn("cannot run git diff --check", g.evidence)

    # --- Gate B ---

    def test_main_is_refused_as_head_whatever_the_base(self) -> None:
        git(self.repo, "push", "origin", "main:develop")
        _, b = self.run_gate(create_pr.gate_b_branch_sync, "main", base="develop")
        self.assertTrue(b.blocks_publish)
        self.assertEqual("head branch is main", b.evidence, b.details)

    def test_disabled_conflict_scan_is_suppressed_not_passed(self) -> None:
        markers = "<<<<<<< HEAD\nours\n=======\ntheirs\n>>>>>>> other\n"
        self.commit_branch("fix/no-scan", {"lock.txt": markers}, "fix: add lock file")
        ctx, b = self.run_gate(create_pr.gate_b_branch_sync, "fix/no-scan", conflict_scan=False)
        self.assertEqual(create_pr.SUPPRESSED, b.status, b.details)
        self.assertTrue(b.blocks_ready)
        self.assertFalse(b.blocks_publish)
        self.assertIn("conflict markers", [risk["area"] for risk in ctx.uncovered_risks])

    # --- Gate E: allow patterns never exempt a path ---

    SENSITIVE_UNDER_EXAMPLE_PATHS = (
        ("examples/deploy/client.p12", bytes(range(256)) * 4),
        ("resampled-data/.env.production", b"DATABASE_URL=postgres://app:Xk9pQ2vR7m@db.internal:5432/app\n"),
        ("dummy-service/id_ed25519", bytes(range(256))),
    )

    def test_sensitive_filenames_under_example_like_paths_are_flagged(self) -> None:
        for index, (path, data) in enumerate(self.SENSITIVE_UNDER_EXAMPLE_PATHS):
            with self.subTest(path=path):
                branch = f"fix/sensitive-{index}"
                self.commit_branch(branch, {path: data}, "fix: add file")
                _, e = self.run_gate(create_pr.gate_e_security, branch)
                self.assertTrue(e.blocks_publish, e.details)
                self.assertIn(f"{path} [sensitive_filename]", e.details)

    def test_exclude_paths_is_the_way_to_exempt_a_path(self) -> None:
        path, data = self.SENSITIVE_UNDER_EXAMPLE_PATHS[0]
        self.commit_branch("fix/excluded", {path: data}, "fix: add fixture keystore")
        config = Path(self._tmp.name) / "explicit.json"
        config.write_text(json.dumps({"secret_scan": {"exclude_paths": ["^examples/"]}}))
        _, e = self.run_gate(
            create_pr.gate_e_security, "fix/excluded", config=str(config), no_config=False
        )
        self.assertEqual(create_pr.PASS, e.status, e.details)


class GoSecurityToolTests(unittest.TestCase):
    """2026-12-29: which Go modules Gate E scans, and what the results block.

    The gate asked for a go.mod at the repository root, so a repository whose modules all
    live in subdirectories passed without gosec or govulncheck, and no gap was recorded. It
    also read gosec's exit status, which is 1 for any finding, so a low-severity note
    stopped publication. The tools here are stand-ins on PATH: they log the directory they
    run in and print what the test gives them, which needs neither Go nor the network.
    """

    GOMOD = "module example.com/m\n\ngo 1.21\n"
    CLEAN_REPORT = {"Golang errors": {}, "Issues": [], "Stats": {}}

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        self.repo = build_repo(self.root)
        tools = self.root / "tools"
        tools.mkdir()
        for name in ("gosec", "govulncheck"):
            (tools / name).write_text(
                "#!/bin/sh\n"
                f"echo \"{name} $(pwd -P)\" >> '{self.root}/runs'\n"
                f"cat '{self.root}/{name}.out'\n"
                f"cat '{self.root}/{name}.err' >&2\n"
                f"exit $(cat '{self.root}/{name}.rc')\n"
            )
            (tools / name).chmod(0o755)
        self.tool_prints("gosec", json.dumps(self.CLEAN_REPORT))
        self.tool_prints("govulncheck", "No vulnerabilities found.")
        path = mock.patch.dict(os.environ, {"PATH": f"{tools}{os.pathsep}{os.environ['PATH']}"})
        path.start()
        self.addCleanup(path.stop)

    def tool_prints(self, name: str, stdout: str, stderr: str = "", rc: int = 0) -> None:
        for suffix, text in (("out", stdout), ("err", stderr), ("rc", str(rc))):
            (self.root / f"{name}.{suffix}").write_text(text)

    def scanned(self) -> list:
        """(tool, module directory) for every run of a stand-in tool."""
        runs = self.root / "runs"
        lines = runs.read_text().splitlines() if runs.exists() else []
        return [(tool, str(Path(where).relative_to(self.repo)))
                for tool, where in (line.split(" ", 1) for line in lines)]

    def commit(self, files: dict) -> None:
        for name, content in files.items():
            target = self.repo / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content)
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "feat: change files")

    def change(self, on_main: dict, on_branch: dict) -> None:
        self.commit(on_main)
        git(self.repo, "push", "-q", "origin", "main")
        git(self.repo, "checkout", "-q", "-b", "feature/change")
        self.commit(on_branch)

    def gate_e(self, **overrides):
        settings = create_pr.resolve_settings(make_args(**overrides), self.repo, "feature/change")
        ctx = create_pr.Context(repo=self.repo, base=settings.base, branch="feature/change")
        create_pr.gate_c_change_risk(ctx, settings)  # lists the changed files
        return ctx, create_pr.gate_e_security(ctx, settings)

    # --- which modules ---

    def test_a_module_in_a_subdirectory_is_scanned(self) -> None:
        self.change({"svc/go.mod": self.GOMOD}, {"svc/internal/a/a.go": "package a\n"})
        ctx, e = self.gate_e()
        self.assertEqual([("gosec", "svc"), ("govulncheck", "svc")], self.scanned())
        self.assertEqual(create_pr.PASS, e.status, e.evidence)
        self.assertEqual([], ctx.uncovered_risks)

    def test_fixtures_are_not_scanned(self) -> None:
        """gosec reads testdata, and code there is often insecure on purpose."""
        self.change({"go.mod": self.GOMOD, "a.go": "package a\n"},
                    {"scan/testdata/bad/go.mod": self.GOMOD, "scan/testdata/bad/b.go": "package b\n"})
        _, e = self.gate_e()
        self.assertEqual([("gosec", "."), ("govulncheck", ".")], self.scanned())
        self.assertIn("-exclude-dir=testdata", " ".join(e.details))

    def test_every_changed_module_is_scanned_once_whatever_its_name(self) -> None:
        changed = (".", "svc", "a b", "服务")
        self.change(
            {f"{module}/go.mod": self.GOMOD for module in (*changed, "untouched")},
            {f"{module}/a.go": "package m\n" for module in changed},
        )
        self.gate_e()
        self.assertEqual(
            sorted((tool, module) for tool in ("gosec", "govulncheck") for module in changed),
            sorted(self.scanned()),
        )

    def test_a_tool_that_cannot_run_is_a_recorded_gap(self) -> None:
        self.change({"svc/go.mod": self.GOMOD}, {"svc/a.go": "package svc\n"})
        real_which = create_pr.shutil.which
        not_installed = mock.patch.object(
            create_pr.shutil, "which",
            side_effect=lambda name: None if name in {"gosec", "govulncheck"} else real_which(name),
        )
        with not_installed:
            missing = self.gate_e()
        switched_off = self.gate_e(security_tools=False)
        for (ctx, e), areas in ((missing, {"gosec", "govulncheck"}), (switched_off, {"security tools"})):
            with self.subTest(areas=areas):
                self.assertEqual(create_pr.SUPPRESSED, e.status, e.evidence)
                self.assertEqual("draft", create_pr.determine_pr_mode([e]))
                self.assertEqual(areas, {risk["area"] for risk in ctx.uncovered_risks})
        self.assertEqual([], self.scanned())

    def test_a_change_outside_every_module_says_so(self) -> None:
        self.change({"svc/go.mod": self.GOMOD}, {"docs/page.md": "text\n"})
        ctx, e = self.gate_e()
        self.assertEqual([], self.scanned())
        self.assertEqual(create_pr.PASS, e.status, e.evidence)
        self.assertIn("the change touches no Go module", e.evidence)

    def test_a_module_that_lost_its_last_go_file_is_not_scanned(self) -> None:
        """gosec exits 1 there and prints no report, which must not stop publication."""
        self.change({"old/go.mod": self.GOMOD, "old/a.go": "package p\n", "new/go.mod": self.GOMOD},
                    {"old/README.md": "moved to new\n"})
        git(self.repo, "mv", "old/a.go", "new/a.go")
        git(self.repo, "commit", "-q", "-m", "refactor: move the package")
        ctx, e = self.gate_e()
        self.assertIn(Path("old/a.go"), ctx.changed_files)
        self.assertEqual([("gosec", "new"), ("govulncheck", "new")], self.scanned())
        self.assertEqual(create_pr.PASS, e.status, e.evidence)

    def test_a_file_moved_between_modules_affects_both(self) -> None:
        """git reports one rename, and only the module that received the file was checked."""
        def source(name: str) -> str:
            return "package p\n\n" + "".join(f"func {name}{i}() int {{ return {i} }}\n" for i in range(9))

        git(self.repo, "config", "diff.renames", "copies")  # a copy is listed with two paths, too
        modules = {f"{m}/go.mod": self.GOMOD for m in ("a", "b", "c", "d", "untouched")}
        self.change({**modules, "a/doc.go": "package p\n", "a/x.go": source("F"), "c/y.go": source("G")},
                    {"c/y.go": source("G") + "var Y = 1\n", "d/y.go": source("G")})
        git(self.repo, "mv", "a/x.go", "b/x.go")
        git(self.repo, "commit", "-q", "-m", "refactor: move file")
        listed = git(self.repo, "diff", "--name-status", "origin/main...HEAD")
        self.assertRegex(listed, r"(?m)^R\d+\ta/x\.go\tb/x\.go$")
        self.assertRegex(listed, r"(?m)^C\d+\tc/y\.go\td/y\.go$")
        self.gate_e()
        self.assertEqual({"a", "b", "c", "d"}, {module for _, module in self.scanned()})

    def test_a_non_ascii_path_belongs_to_its_own_module(self) -> None:
        """git's escaped form (`"svc/\\351\\205\\215.go"`) led to the root module instead."""
        self.change(
            {"go.mod": self.GOMOD, "svc/go.mod": self.GOMOD,
             "svc/旧.go": "package svc\n\nfunc Old() {}\n", "svc/删.go": "package svc\n"},
            {"svc/配置.go": "package svc\n\nfunc New() {}\n"},
        )
        git(self.repo, "mv", "svc/旧.go", "svc/新.go")
        git(self.repo, "rm", "-q", "svc/删.go")
        git(self.repo, "commit", "-q", "-m", "refactor: move files")
        ctx, _ = self.gate_e()
        self.assertEqual(
            {Path("svc/配置.go"), Path("svc/旧.go"), Path("svc/新.go"), Path("svc/删.go")}, set(ctx.changed_files)
        )
        self.assertEqual([("gosec", "svc"), ("govulncheck", "svc")], self.scanned())

    def test_a_run_started_in_a_subdirectory_covers_the_whole_repository(self) -> None:
        self.change({"go.mod": self.GOMOD}, {"pkg/a.go": "package pkg\n"})
        argv = ["create_pr.py", "--repo", str(self.repo / "pkg"), "--no-config", "--no-quality",
                "--pr-body-out", str(self.root / "body.md")]
        gate_a = create_pr.GateResult("Gate A", create_pr.PASS, "stand-in: needs GitHub")
        with mock.patch.object(create_pr, "gate_a_preflight", return_value=gate_a), \
                mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()) as report:
            create_pr.main()
        self.assertEqual([("gosec", "."), ("govulncheck", ".")], self.scanned(), report.getvalue())

    # --- what the results block ---

    def gosec_finds(self, *issues: tuple) -> None:
        """A gosec report in the shape gosec prints, with one finding per (rule, severity, confidence)."""
        self.tool_prints("gosec", rc=1, stdout=json.dumps({**self.CLEAN_REPORT, "Issues": [
            {"severity": severity, "confidence": confidence, "rule_id": rule, "details": "text",
             "file": str(self.repo / "a.go"), "line": "6", "nosec": False, "suppressions": None}
            for rule, severity, confidence in issues
        ]}))

    #: Severity and confidence as gosec reports them for these rules, then what Gate E does.
    GOSEC_GRADES = (
        # rule, severity, confidence, status, blocks ready, blocks publication
        ("G402", "HIGH", "HIGH", "FAIL", True, True),
        ("G401", "MEDIUM", "HIGH", "FAIL", True, False),
        ("G104", "LOW", "HIGH", "FAIL", True, False),
        ("G404", "HIGH", "MEDIUM", "PASS", False, False),
        ("G101", "HIGH", "LOW", "PASS", False, False),
        # gosec's fourth level: an unknown grade must not pass.
        ("G000", "UNDEFINED", "UNDEFINED", "FAIL", True, True),
    )

    def test_gosec_findings_are_graded_by_severity_and_confidence(self) -> None:
        self.change({"go.mod": self.GOMOD}, {"a.go": "package main\n"})
        for rule, severity, confidence, *expected in self.GOSEC_GRADES:
            with self.subTest(rule=rule, severity=severity, confidence=confidence):
                self.gosec_finds((rule, severity, confidence))
                _, e = self.gate_e()
                self.assertEqual(expected, [e.status, e.blocks_ready, e.blocks_publish], e.evidence)
                self.assertIn(f"{rule} a.go:6", e.evidence)

    def test_the_worst_gosec_finding_decides_and_none_is_dropped(self) -> None:
        self.change({"go.mod": self.GOMOD, "svc/go.mod": self.GOMOD},
                    {"a.go": "package main\n", "svc/b.go": "package svc\n"})
        self.gosec_finds(*(grade[:3] for grade in self.GOSEC_GRADES))
        _, e = self.gate_e()
        self.assertTrue(e.blocks_publish)
        for grade in self.GOSEC_GRADES:
            # Both modules report the same file: gosec walks from the root into nested modules.
            self.assertEqual(1, e.evidence.count(f"{grade[0]} a.go:6"), e.evidence)

    def test_an_incomplete_gosec_report_blocks_publication(self) -> None:
        self.change({"go.mod": self.GOMOD}, {"a.go": "package main\n"})
        broken = {**self.CLEAN_REPORT, "Golang errors": {"": [{"line": 0, "column": 0, "error": "undefined: x"}]}}
        cases = (
            # what happened, stdout, stderr, exit status, reason shown
            ("a package does not compile", json.dumps(broken), "", 1, "undefined: x"),
            ("the same under -no-fail", json.dumps(broken), "", 0, "undefined: x"),
            ("no package found", "", "[gosec] No packages found", 1, "No packages found"),
            ("nothing printed", "", "", 0, "no output"),
            ("a report without findings", "{}", "", 0, "no readable report"),
            ("a failure without a finding", json.dumps(self.CLEAN_REPORT), "", 2, "exit status 2"),
        )
        for name, stdout, stderr, rc, reason in cases:
            with self.subTest(name):
                self.tool_prints("gosec", stdout, stderr, rc)
                _, e = self.gate_e()
                self.assertEqual(create_pr.FAIL, e.status, e.evidence)
                self.assertTrue(e.blocks_publish, e.evidence)
                self.assertIn(reason, e.evidence)

    def test_a_govulncheck_failure_blocks_publication_and_says_why(self) -> None:
        self.change({"svc/go.mod": self.GOMOD}, {"svc/a.go": "package svc\n"})
        self.tool_prints("govulncheck", "Vulnerability #1: GO-2024-0001", rc=3)
        _, e = self.gate_e()
        self.assertTrue(e.blocks_publish, e.evidence)
        self.assertIn("govulncheck ./... in svc failed (Vulnerability #1: GO-2024-0001)", e.evidence)


class EvidenceLineTests(unittest.TestCase):
    """2026-12-29: findings and warnings are in the evidence line, which both outputs print.

    A warning, or the place of a finding, that went only to ``details`` reached --json-out
    and never the author. The text of a matched secret must stay out of both outputs.
    """

    setUp = PublicationTieringTests.setUp
    commit_branch = PublicationTieringTests.commit_branch
    run_gate = PublicationTieringTests.run_gate

    def shown(self, ctx, result) -> dict:
        settings = create_pr.resolve_settings(make_args(), self.repo, ctx.branch)
        with contextlib.redirect_stdout(io.StringIO()) as report:
            create_pr.print_report([result], Path("body.md"), "likely", "draft", ctx, settings)
        return {"report": report.getvalue(),
                "PR body": create_pr.build_body(settings, ctx, [result], "likely")}

    def assert_shown(self, ctx, result, *texts: str) -> None:
        for place, output in self.shown(ctx, result).items():
            for text in texts:
                self.assertIn(text, output, place)

    # A warning blocks nothing, and it is shown whatever the verdict of its gate is.

    def test_a_branch_name_warning_is_shown(self) -> None:
        self.commit_branch("my-change", {"a.go": "package main\n"}, "feat: add a")
        self.commit_branch("bad-merge", {"lock.txt": "<<<<<<< HEAD\n"}, "feat: add lock")
        for status, branch, options in (
            (create_pr.PASS, "my-change", {}),
            (create_pr.SUPPRESSED, "my-change", {"conflict_scan": False}),
            (create_pr.FAIL, "bad-merge", {}),
        ):
            with self.subTest(status=status):
                git(self.repo, "checkout", "-q", branch)
                ctx, b = self.run_gate(create_pr.gate_b_branch_sync, branch, **options)
                self.assertEqual(status, b.status, b.evidence)
                self.assert_shown(ctx, b, "warning: branch name", "git branch -m")

    def test_an_ignored_secret_policy_is_shown(self) -> None:
        policy = {".create-pr.json": '{"secret_scan": {"enabled": false}}'}
        for i, (status, files, options) in enumerate((
            (create_pr.PASS, {}, {}),
            (create_pr.SUPPRESSED, {"go.mod": GoSecurityToolTests.GOMOD}, {"security_tools": False}),
            (create_pr.FAIL, {"a.txt": SecretScanCoverageTests.TOKEN}, {}),
        )):
            with self.subTest(status=status):
                self.commit_branch(f"fix/policy-{i}", {**policy, **files}, "fix: relax scan")
                ctx, e = self.run_gate(create_pr.gate_e_security, f"fix/policy-{i}", no_config=False, **options)
                self.assertEqual(status, e.status, e.evidence)
                self.assert_shown(ctx, e, "secret_scan in .create-pr.json differs", "origin/main has no .create-pr.json")

    def test_an_ignored_quality_setting_is_shown(self) -> None:
        self.commit_branch("fix/typo", {"a.txt": "text\n"}, "fix: add text")
        for status, commands in (
            (create_pr.PASS, {"test_cmd": ["true"], "lint_cmd": ["true"], "build_cmd": ["true"]}),
            (create_pr.SUPPRESSED, {"test_cmd": ["true"]}),
            (create_pr.SUPPRESSED, {}),
            (create_pr.FAIL, {"test_cmd": ["false"]}),
        ):
            with self.subTest(status=status, commands=commands):
                ctx, d = self.run_gate(create_pr.gate_d_quality, "fix/typo", quality_na=["tests"], **commands)
                self.assertEqual(status, d.status, d.evidence)
                self.assert_shown(ctx, d, "unknown quality.not_applicable entries: tests")

    def test_a_command_without_credit_is_shown_when_another_covers_its_dimension(self) -> None:
        self.commit_branch("fix/target", {"Makefile": "test:\n\t@echo tested\n"}, "fix: add target")
        covered = {"test_cmd": ["true"], "lint_cmd": ["true"], "build_cmd": ["true"]}
        for command, reason in (
            ("make -n test", "executes no check"),
            ("echo 'No tests were found!!!'", "reports that no test ran"),
        ):
            with self.subTest(command=command):
                commands = {**covered, "test_cmd": ["true", command]}
                ctx, d = self.run_gate(create_pr.gate_d_quality, "fix/target", **commands)
                self.assertEqual(create_pr.PASS, d.status, d.evidence)
                self.assertEqual("executed: true", ctx.quality_coverage["test"])
                self.assert_shown(ctx, d, "warning: no credit for 1 command(s): " + command, reason)
        ctx, d = self.run_gate(create_pr.gate_d_quality, "fix/target", **covered)
        self.assertNotIn("no credit", d.evidence)

    def test_a_secret_is_located_but_never_quoted(self) -> None:
        token = SecretScanCoverageTests.TOKEN
        self.commit_branch("fix/leak", {"svc/client.go": f'package svc\n\nconst t = "{token}"\n', "id_rsa": "x\n"},
                           "fix: add client", f"debug: token={token}")
        ctx, e = self.run_gate(create_pr.gate_e_security, "fix/leak")
        self.assertTrue(e.blocks_publish, e.evidence)
        self.assert_shown(ctx, e, "svc/client.go:3 [github_pat]", "id_rsa [sensitive_filename]", "commit message:3")
        for place, output in self.shown(ctx, e).items():
            self.assertNotIn(token, output, place)

    def test_conflict_markers_and_hygiene_errors_name_their_place(self) -> None:
        markers = "<<<<<<< HEAD\nours\n=======\ntheirs\n>>>>>>> other\n"
        self.commit_branch("fix/merge", {"lock.txt": markers, "guide.md": "One  \nTwo\n"}, "wip", "x" * 80)
        ctx, b = self.run_gate(create_pr.gate_b_branch_sync, "fix/merge")
        self.assert_shown(ctx, b, "2 line(s): lock.txt:1, lock.txt:5")
        ctx, g = self.run_gate(create_pr.gate_g_commit_hygiene, "fix/merge", title="add things")
        self.assert_shown(
            ctx, g, "guide.md:1: trailing whitespace", ":3 is 80 characters",
            "invalid commit subject: wip (must match",
            "PR title is invalid: add things (must match",
        )
        self.assertNotIn("+One", g.evidence, "the place is enough, the line itself is in the diff")


class ExitCodeTests(unittest.TestCase):
    """references/bundled-script-guide.md: 2 when any gate failed, 1 for a gap, 0 otherwise."""

    def test_exit_code_reads_every_gate(self) -> None:
        passed, failed, suppressed = create_pr.PASS, create_pr.FAIL, create_pr.SUPPRESSED
        cases = (
            (passed, passed, 0),
            (suppressed, passed, 1),
            (failed, suppressed, 2),
            (passed, failed, 2),
            (suppressed, failed, 2),  # returned 1: the earlier gap hid Gate H's failure
            (passed, suppressed, 0),  # a dry run leaves Gate H suppressed
        )
        with tempfile.TemporaryDirectory() as tmp:
            repo = build_repo(Path(tmp))
            argv = ["create_pr.py", "--repo", str(repo), "--no-config", "--pr-body-out", str(Path(tmp) / "body.md")]
            for gate_a, gate_h, expected in cases:
                before = [create_pr.GateResult("Gate A", gate_a, "x")]
                with self.subTest(gate_a=gate_a, gate_h=gate_h), \
                        mock.patch.object(create_pr, "run_pre_publish_gates", return_value=before), \
                        mock.patch.object(create_pr, "gate_h_create_or_update_pr",
                                          return_value=create_pr.GateResult("Gate H", gate_h, "x")), \
                        mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(expected, create_pr.main())


class DefaultBodyPathTests(unittest.TestCase):
    """The old fixed `/tmp/pr_body_<branch>.md` crashed under a sandbox that allows
    writes only below `$TMPDIR`, after every gate had run, so no report was printed."""

    def test_report_is_printed_and_body_lands_under_tmpdir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = build_repo(root)
            git(repo, "checkout", "-b", "fix/body-path")
            (repo / "fix.go").write_text("package main\n\nfunc Fix() {}\n")
            git(repo, "add", "-A")
            git(repo, "commit", "-m", "fix: add helper")
            private_tmp = root / "private-tmp"
            private_tmp.mkdir()
            fake_bin = root / "bin"
            fake_bin.mkdir()
            fake_gh = fake_bin / "gh"
            fake_gh.write_text("#!/bin/sh\necho 'gh disabled in this test' >&2\nexit 1\n")
            fake_gh.chmod(0o755)
            env = dict(os.environ, TMPDIR=str(private_tmp), PATH=f"{fake_bin}{os.pathsep}{os.environ['PATH']}")

            proc = subprocess.run(
                [sys.executable, str(SCRIPT_PATH), "--repo", str(repo), "--no-config"],
                capture_output=True,
                text=True,
                env=env,
                timeout=300,
            )

            self.assertIn("Gate Results:", proc.stdout, proc.stderr)
            match = re.search(r"^- pr_body: (.+)$", proc.stdout, re.MULTILINE)
            self.assertIsNotNone(match, proc.stdout)
            body_path = Path(match.group(1).strip())
            self.assertEqual(private_tmp.resolve(), body_path.resolve().parent)
            self.assertIn("Problem", body_path.read_text())


if __name__ == "__main__":
    unittest.main()
