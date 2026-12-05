"""record_dispatch.py, fed the PostToolUse events the harness sends."""
from __future__ import annotations

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


def load():
    spec = importlib.util.spec_from_file_location("gvl_testlib", Path(__file__).with_name("gvl_testlib.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


T = load()
SCRIPT = T.SCRIPTS / "record_dispatch.py"


class RecordDispatchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = T.Repo()
        self.addCleanup(self.repo.cleanup)
        self.repo.write("calc/calc.go", T.clamp(upper=False))
        self.repo.commit("base")
        self.repo.write("calc/calc.go", T.clamp(upper=True))

    def fingerprint(self) -> str:
        return T.pyeval(f"import _state\nfrom pathlib import Path\nr = Path({str(self.repo.root)!r})\n"
                        f"print(_state.fingerprint(r, _state.read_base(_state.default_run_dir(r))['base']))").strip()

    def test_agent_dispatch_is_recorded_with_the_current_tree(self):
        self.repo.route()
        proc = self.repo.dispatch("go-logic-reviewer")
        self.assertEqual((0, ""), (proc.returncode, proc.stdout + proc.stderr))
        [d] = self.repo.dispatches()
        self.assertEqual(("agent", "go-logic-reviewer", "toolu_test"), (d["kind"], d["name"], d["tool_use_id"]))
        self.assertEqual(self.fingerprint(), d["fingerprint"])

    def test_skill_call_and_the_older_task_tool_are_recorded(self):
        self.repo.route()
        self.repo.dispatch("security-review", tool="Skill")
        self.repo.dispatch("go-error-reviewer", tool="Task")
        self.assertEqual([("skill", "security-review"), ("agent", "go-error-reviewer")],
                         [(d["kind"], d["name"]) for d in self.repo.dispatches()])

    def test_the_fingerprint_follows_later_edits(self):
        self.repo.route()
        self.repo.dispatch("go-logic-reviewer")
        self.repo.write("calc/calc.go", T.clamp(upper=True) + "\n// later\n")
        self.repo.dispatch("go-logic-reviewer")
        first, second = self.repo.dispatches()
        self.assertNotEqual(first["fingerprint"], second["fingerprint"])

    def test_other_tools_are_ignored(self):
        self.repo.route()
        event = '{"tool_name": "Bash", "tool_input": {"command": "ls"}, "cwd": "%s"}' % self.repo.root
        proc = subprocess.run([sys.executable, str(SCRIPT)], input=event, capture_output=True, text=True)
        self.assertEqual(0, proc.returncode)
        self.assertEqual([], self.repo.dispatches())

    def test_nothing_is_recorded_before_route_ran(self):
        self.assertEqual(0, self.repo.dispatch("go-logic-reviewer").returncode)
        self.assertFalse(self.repo.run_dir.exists())

    def test_outside_a_repo_and_malformed_input_exit_0_silently(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = self.repo.dispatch("go-logic-reviewer", cwd=Path(tmp))
        self.assertEqual((0, "", ""), (proc.returncode, proc.stdout, proc.stderr))
        for bad in ("not json", "[]", '{"tool_name": "Agent", "tool_input": "x"}'):
            proc = subprocess.run([sys.executable, str(SCRIPT)], input=bad, capture_output=True, text=True)
            self.assertEqual((0, "", ""), (proc.returncode, proc.stdout, proc.stderr), bad)

    def test_an_agent_with_no_type_is_recorded_as_general_purpose(self):
        self.repo.route()
        event = '{"tool_name": "Agent", "tool_input": {"prompt": "x"}, "cwd": "%s"}' % self.repo.root
        subprocess.run([sys.executable, str(SCRIPT)], input=event, capture_output=True, text=True)
        self.assertEqual(["general-purpose"], [d["name"] for d in self.repo.dispatches()])


if __name__ == "__main__":
    unittest.main()
