import os
import re
import shlex
import shutil
import stat
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "find-polluter.sh"


class FindPolluterTests(unittest.TestCase):
    def _write(self, path: Path, content: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)

    def _make_runner(self, root: Path, body: str) -> Path:
        runner = root / "runner.sh"
        self._write(
            runner,
            "#!/usr/bin/env bash\nset -euo pipefail\n" + body + "\n",
        )
        runner.chmod(runner.stat().st_mode | stat.S_IEXEC)
        return runner

    def _scan_under_each_bash(self, files: list, pattern: str, runner_body: str = "") -> list:
        """Scan a fresh project once with the system bash (3.2 on macOS) and once with the bash
        on PATH. Returns (bash, finished process, paths the runner was called with) for each."""
        found = {os.path.realpath(p) for p in ("/bin/bash", shutil.which("bash")) if p and os.path.exists(p)}
        self.assertTrue(found, "no bash found")
        results = []
        for bash in sorted(found):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                for name in files:
                    self._write(root / name, "")
                runner = self._make_runner(root, 'printf "%s\\n" "$1" >> ran.log\n' + runner_body)
                cp = subprocess.run(
                    [bash, str(SCRIPT), ".polluted", pattern, str(runner)],
                    cwd=root,
                    text=True,
                    capture_output=True,
                    check=False,
                )
                log = root / "ran.log"
                results.append((bash, cp, log.read_text().splitlines() if log.exists() else []))
        return results

    def _documented_pattern(self) -> str:
        """The pattern that the script's own usage text tells people to type."""
        usage = subprocess.run([str(SCRIPT), "--help"], text=True, capture_output=True, check=True).stdout
        return re.search(r"Example: \S+ '[^']+' '([^']+)'", usage).group(1)

    def test_documented_pattern_runs_tests_at_every_depth(self):
        """A test that lies directly under src/, or has a space in its name, must be run too."""
        tests = [
            "./src/a/b/two.test.ts",
            "./src/a/one.test.ts",
            "./src/dir with space/sp ace.test.ts",
            "./src/direct.test.ts",
            "./src/top level.test.ts",
        ]
        others = ["./src/helper.ts", "./other/x.test.ts"]
        for bash, cp, ran in self._scan_under_each_bash(tests + others, self._documented_pattern()):
            with self.subTest(bash=bash):
                self.assertEqual(tests, ran)
                self.assertEqual(0, cp.returncode, cp.stdout + cp.stderr)

    def test_polluter_directly_under_the_first_directory_is_found(self):
        files = ["./src/a/one.test.ts", "./src/top level.test.ts"]
        pollute = 'if [[ "$1" == "./src/top level.test.ts" ]]; then touch .polluted; fi'
        for bash, cp, _ in self._scan_under_each_bash(files, self._documented_pattern(), pollute):
            with self.subTest(bash=bash):
                self.assertEqual(1, cp.returncode, cp.stdout + cp.stderr)
                self.assertIn("Test: ./src/top level.test.ts", cp.stdout)

    def test_double_star_stands_for_zero_or_more_directories(self):
        cases = {
            "./packages/**/src/**/*.test.ts": (
                ["./packages/p/src/a.test.ts", "./packages/p/src/d/a.test.ts",
                 "./packages/src/a.test.ts", "./packages/src/d/a.test.ts"],
                ["./packages/p/a.test.ts"],
            ),
            "./src/**/**/**/*.test.ts": (
                ["./src/a.test.ts", "./src/d/a.test.ts", "./src/d/e/a.test.ts"],
                ["./other/a.test.ts"],
            ),
            # The name after "**/" starts at a slash: latest_c.py is not a test_*.py file.
            "./tests/**/test_*.py": (
                ["./tests/test_a.py", "./tests/unit/test_b.py"],
                ["./tests/latest_c.py", "./tests/unit/latest_c.py"],
            ),
        }
        for pattern, (tests, others) in cases.items():
            for bash, cp, ran in self._scan_under_each_bash(tests + others, pattern):
                with self.subTest(bash=bash, pattern=pattern):
                    self.assertEqual(tests, ran)
                    self.assertEqual(0, cp.returncode, cp.stdout + cp.stderr)

    def test_pattern_without_a_match_is_an_error_not_a_clean_result(self):
        for bash, cp, ran in self._scan_under_each_bash(["./src/helper.ts"], self._documented_pattern()):
            with self.subTest(bash=bash):
                self.assertEqual(3, cp.returncode, cp.stdout + cp.stderr)
                self.assertIn("No test files matched pattern", cp.stdout)
                self.assertNotIn("No polluter found", cp.stdout)
                self.assertEqual([], ran)

    def test_command_in_skill_md_runs_from_the_users_project(self):
        """The command is copied from SKILL.md as it stands; only the test command is a stub."""
        skill_dir = SCRIPT.parents[1]
        commands = re.findall(r"`([^`\n]*find-polluter\.sh '[^`\n]*)`", (skill_dir / "SKILL.md").read_text())
        self.assertEqual(1, len(commands), "SKILL.md must show one complete command")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(root / "src/direct.test.ts", "")
            runner = self._make_runner(root, "mkdir .git")
            command = commands[0].replace("${CLAUDE_SKILL_DIR}", shlex.quote(str(skill_dir)))
            cp = subprocess.run(
                ["bash", "-c", command.replace("npm test", str(runner))],
                cwd=root,
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(1, cp.returncode, cp.stdout + cp.stderr)
            self.assertIn("Test: ./src/direct.test.ts", cp.stdout)

    def test_finds_polluter(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(root / "good.test.ts", "ok")
            self._write(root / "bad.test.ts", "bad")
            runner = self._make_runner(
                root,
                textwrap.dedent(
                    """
                    test_file="$1"
                    if [[ "$test_file" == *"bad.test.ts" ]]; then
                      touch .polluted
                    fi
                    """
                ).strip(),
            )
            env = os.environ.copy()
            env["TEST_RUNNER"] = str(runner)
            cp = subprocess.run(
                [str(SCRIPT), ".polluted", "./*.test.ts"],
                cwd=root,
                env=env,
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(1, cp.returncode)
            self.assertIn("FOUND POLLUTER", cp.stdout)
            self.assertIn("bad.test.ts", cp.stdout)

    def test_clean_suite_returns_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(root / "a.test.ts", "ok")
            self._write(root / "b c.test.ts", "ok")
            runner = self._make_runner(root, "# no pollution")
            env = os.environ.copy()
            env["TEST_RUNNER"] = str(runner)
            cp = subprocess.run(
                [str(SCRIPT), ".polluted", "./*.test.ts"],
                cwd=root,
                env=env,
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(0, cp.returncode)
            self.assertIn("Found 2 test files", cp.stdout)
            self.assertIn("No polluter found", cp.stdout)

    def test_existing_pollution_returns_two(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(root / ".polluted", "already here")
            self._write(root / "a.test.ts", "ok")
            cp = subprocess.run(
                [str(SCRIPT), ".polluted", "./*.test.ts"],
                cwd=root,
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(2, cp.returncode)
            self.assertIn("already exists before running tests", cp.stdout)

    def test_runner_failure_is_surfaced_not_swallowed(self):
        """A runner that can't even execute the test must not read as 'ran clean' —
        neither in the human-readable text nor in the machine-readable exit code."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(root / "a.test.ts", "ok")
            self._write(root / "b.test.ts", "ok")
            runner = self._make_runner(root, "exit 127")
            env = os.environ.copy()
            env["TEST_RUNNER"] = str(runner)
            cp = subprocess.run(
                [str(SCRIPT), ".polluted", "./*.test.ts"],
                cwd=root,
                env=env,
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(4, cp.returncode, "must not exit 0 (success) when every run failed to execute")
            self.assertIn("warning: runner exited non-zero for", cp.stdout)
            self.assertIn("a.test.ts", cp.stdout)
            self.assertIn("b.test.ts", cp.stdout)
            self.assertIn("INCOMPLETE", cp.stdout)

    def test_partial_runner_failure_also_returns_incomplete_code(self):
        """Even one failed-to-execute run out of many taints the whole scan's guarantee."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(root / "a.test.ts", "ok")
            self._write(root / "b.test.ts", "ok")
            self._write(root / "c.test.ts", "ok")
            runner = self._make_runner(
                root,
                textwrap.dedent(
                    """
                    test_file="$1"
                    if [[ "$test_file" == *"b.test.ts" ]]; then
                      exit 127
                    fi
                    """
                ).strip(),
            )
            env = os.environ.copy()
            env["TEST_RUNNER"] = str(runner)
            cp = subprocess.run(
                [str(SCRIPT), ".polluted", "./*.test.ts"],
                cwd=root,
                env=env,
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(4, cp.returncode)
            self.assertIn("1/3", cp.stdout)

    def test_clean_suite_with_no_failures_has_no_caveat(self):
        """The plain 'no polluter found' message stays uncluttered when every run executed."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(root / "a.test.ts", "ok")
            runner = self._make_runner(root, "# no pollution")
            env = os.environ.copy()
            env["TEST_RUNNER"] = str(runner)
            cp = subprocess.run(
                [str(SCRIPT), ".polluted", "./*.test.ts"],
                cwd=root,
                env=env,
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(0, cp.returncode)
            self.assertNotIn("results may be incomplete", cp.stdout)
            self.assertNotIn("warning:", cp.stdout)


if __name__ == "__main__":
    unittest.main()
