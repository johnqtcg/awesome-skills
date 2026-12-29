"""Run the docs-CI workflow that references/docs-as-code.md offers for copying.

The text recommended `lint_doc.py` on every pull request and over the whole tree on a schedule,
while the workflow below it did neither. A recipe nobody runs is as wrong as its last untested
edit, so the shell steps are taken out of the Markdown and executed in a throw-away repository
laid out as the text says: the linter copied to tools/lint_doc.py, the documents under docs/, and
none of this skill's own paths. The checkout honours the workflow's `fetch-depth`, because a
comparison with a base branch that was never fetched is the usual way such a step breaks.

Not covered: the third-party actions, and GitHub's own handling of `on:`.
"""

import datetime
import os
import re
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[2]
DOCS_AS_CODE = SKILL_DIR / "references" / "docs-as-code.md"
LINTER = SKILL_DIR / "scripts" / "lint_doc.py"

LIST_STEP = "List the documents to check"
LINT_STEP = "Check them with lint_doc.py"


def workflow() -> str:
    text = DOCS_AS_CODE.read_text(encoding="utf-8")
    return next(b for b in re.findall(r"(?s)```yaml\n(.*?)```", text) if "name: docs-ci" in b)


def run_block(name: str) -> str:
    """The shell script of the step called `name`, without its YAML indentation."""
    step = workflow().split(f"- name: {name}\n")[1]
    indent, body = re.search(r"(?m)^( *)run: \|\n((?:\1  .*\n|\n)+)", step).groups()
    return textwrap.dedent(body)


def document(title: str, age_days: int = 0, status: str = "active") -> str:
    day = datetime.date.today() - datetime.timedelta(days=age_days)
    return (f"---\ntitle: {title}\nowner: ops\nstatus: {status}\nlast_updated: {day}\n"
            f"review_cadence: monthly\n---\n\n# {title}\n\nBody.\n")


@unittest.skipUnless(shutil.which("git") and shutil.which("bash"), "needs git and bash")
class DocsCiWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="tdw-docs-ci-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
                    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
        for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
            self.env.pop(name, None)
        self.origin = self.root / "origin"
        self.origin.mkdir()
        self.git(self.origin, "init", "-q")
        self.git(self.origin, "symbolic-ref", "HEAD", "refs/heads/main")
        self.commit({"tools/lint_doc.py": LINTER.read_text(encoding="utf-8"),
                     "README.md": "# Demo\n\nNo metadata block.\n",
                     "docs/ops/restart.md": document("Restart Worker"),
                     "docs/old.md": document("Rotate Keys", age_days=400)})

    def git(self, cwd, *args):
        return subprocess.run(["git", *args], cwd=cwd, env=self.env, check=True,
                              capture_output=True, text=True).stdout

    def commit(self, files):
        for name, text in files.items():
            path = self.origin / name
            if text is None:
                path.unlink()
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        self.git(self.origin, "add", "-A")
        self.git(self.origin, "commit", "-q", "-m", "change")

    def pull_request(self, files):
        """A branch, one more commit on main, the merge commit that GitHub checks out, and a main
        that has moved on again by the time the job runs."""
        self.git(self.origin, "checkout", "-q", "-b", "topic")
        self.commit(files)
        self.git(self.origin, "checkout", "-q", "main")
        self.commit({"docs/landed-meanwhile.md": "# No Metadata Here\n"})
        self.git(self.origin, "checkout", "-q", "--detach")
        self.git(self.origin, "merge", "-q", "--no-ff", "-m", "merge", "topic")
        self.git(self.origin, "update-ref", "refs/pull/1/merge", "HEAD")
        self.git(self.origin, "checkout", "-q", "main")
        self.commit({"docs/landed-meanwhile.md": "# Still No Metadata Here\n"})
        return "refs/pull/1/merge"

    def checkout(self, ref, depth):
        work = Path(tempfile.mkdtemp(prefix="work-", dir=self.root))
        self.git(work, "init", "-q")
        url = self.origin.as_uri()
        if depth == 0:
            self.git(work, "fetch", "-q", url, "+refs/heads/*:refs/remotes/origin/*")
            self.git(work, "fetch", "-q", url, ref)
        else:
            self.git(work, "fetch", "-q", f"--depth={depth}", url, ref)
        self.git(work, "checkout", "-q", "--detach", "FETCH_HEAD")
        return work

    def run_steps(self, event, ref, depth=None):
        """(exit code, output, checked files); a failing step ends the job, as on GitHub."""
        found = re.search(r"(?m)^ *fetch-depth: (\d+)", workflow())
        depth = depth if depth is not None else int(found.group(1)) if found else 1
        work = self.checkout(ref, depth)
        env = {**self.env, "GITHUB_EVENT_NAME": event, "RUNNER_TEMP": str(self.root),
               "BASE_REF": "main" if event == "pull_request" else ""}
        out = ""
        for name in (LIST_STEP, LINT_STEP):
            script = self.root / "step.sh"
            script.write_text(run_block(name), encoding="utf-8")
            proc = subprocess.run(["bash", "-e", str(script)], cwd=work, env=env,
                                  capture_output=True, text=True)
            out += proc.stdout + proc.stderr
            if proc.returncode:
                break
        return proc.returncode, out, set(re.findall(r"(?m)^== (.+)$", out))

    def test_a_pull_request_checks_exactly_the_documents_it_changes(self):
        ref = self.pull_request({"docs/ops/部署 手册.md": document("部署手册"),
                                 "docs/ops/restart.md": document("Restart Worker") + "\nMore.\n",
                                 "README.md": "# Demo\n\nChanged.\n"})
        code, out, checked = self.run_steps("pull_request", ref)
        self.assertEqual({"docs/ops/部署 手册.md", "docs/ops/restart.md"}, checked, out)
        self.assertEqual(0, code, out)

    def test_a_broken_document_fails_the_pull_request(self):
        ref = self.pull_request({"docs/a.md": "# No Metadata\n", "docs/b.md": document("Fine")})
        code, out, checked = self.run_steps("pull_request", ref)
        self.assertEqual(({"docs/a.md", "docs/b.md"}, 1), (checked, code), out)
        self.assertIn("metadata missing `owner`", out)

    def test_a_pull_request_that_leaves_no_document_to_check_passes(self):
        """No similar document is added here: git would report the pair as a rename."""
        ref = self.pull_request({"main.py": "print(1)\n", "docs/old.md": None})
        code, out, checked = self.run_steps("pull_request", ref)
        self.assertEqual((0, set()), (code, checked), out)

    def test_the_schedule_checks_every_document_and_fails_on_a_stale_one(self):
        """Age is only a warning: the linter alone exits 0 for docs/old.md."""
        code, out, checked = self.run_steps("schedule", "refs/heads/main")
        self.assertEqual({"docs/ops/restart.md", "docs/old.md"}, checked, out)
        self.assertEqual(1, code, out)
        self.assertIn("0 critical, 1 warning", out)
        self.assertIn("days old", out)

    def test_following_the_linters_advice_makes_the_job_pass(self):
        """The linter tells the author of an overdue `active` document to set `needs-update`, but
        the job went on failing afterwards, on the schedule and in that very pull request."""
        advised = {"docs/old.md": document("Rotate Keys", age_days=400, status="needs-update")}
        self.assertIn("set `needs-update`", self.run_steps("schedule", "refs/heads/main")[1])
        code, out, checked = self.run_steps("pull_request", self.pull_request(advised))
        self.assertEqual((0, {"docs/old.md"}), (code, checked), out)
        self.assertIn("days old", out, "the job passes, but the warning must stay visible")
        self.commit({**advised, "docs/landed-meanwhile.md": None})
        code, out, checked = self.run_steps("schedule", "refs/heads/main")
        self.assertEqual((0, 2), (code, len(checked)), out)

    def test_only_a_status_that_warns_the_reader_excuses_the_age(self):
        for status, age, expected in (("deprecated", 400, 0), ("active", 400, 1),
                                      ("draft", 400, 1), ("needs-update", -30, 1)):
            self.commit({"docs/old.md": document("Rotate Keys", age_days=age, status=status)})
            with self.subTest(status=status, age=age):
                code, out, _checked = self.run_steps("schedule", "refs/heads/main")
                self.assertEqual(expected, code, out)

    def test_another_defect_in_such_a_document_still_fails(self):
        broken = document("Rotate Keys", age_days=400, status="needs-update")
        self.commit({"docs/old.md": broken.replace("owner: ops\n", "")})
        code, out, _checked = self.run_steps("schedule", "refs/heads/main")
        self.assertEqual(1, code, out)
        self.assertIn("metadata missing `owner`", out)

    def test_the_schedule_passes_when_every_document_is_fresh(self):
        self.commit({"docs/old.md": document("Rotate Keys")})
        code, out, checked = self.run_steps("schedule", "refs/heads/main")
        self.assertEqual((0, 2), (code, len(checked)), out)

    def test_the_schedule_fails_where_the_path_matches_nothing(self):
        """Documents kept in another folder would otherwise give a green run that read none."""
        self.commit({"docs/old.md": None, "docs/ops/restart.md": None,
                     "handbook/restart.md": document("Restart Worker")})
        code, out, checked = self.run_steps("schedule", "refs/heads/main")
        self.assertNotEqual(0, code)
        self.assertEqual(set(), checked, out)
        self.assertIn("docs/*.md", out)

    def test_a_missing_base_branch_fails_instead_of_checking_nothing(self):
        """What the job would do with the default depth of one commit."""
        ref = self.pull_request({"docs/a.md": "# No Metadata\n"})
        code, out, checked = self.run_steps("pull_request", ref, depth=1)
        self.assertNotEqual(0, code)
        self.assertEqual(set(), checked, out)

    def test_the_triggers_and_the_copied_path_are_stated(self):
        text = workflow()
        self.assertRegex(text, r"(?m)^  pull_request:")
        self.assertRegex(text, r"(?m)^  schedule:\n    - cron: ")
        self.assertIn("BASE_REF: ${{ github.base_ref }}", text)
        self.assertIn("to `tools/lint_doc.py`", DOCS_AS_CODE.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
