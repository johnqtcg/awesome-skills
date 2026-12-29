"""Structural validation of EVERY workflow YAML block in the reference docs.

The references are this skill's most-copied artifacts; a defect in them
propagates into real repositories. Every fenced ``yaml`` block in every
``references/*.md`` must parse, and must comply with the rules SKILL.md itself
mandates.

Scope history — this is the load-bearing change of this file. An earlier
version hardcoded three "golden example" files, so 34 of 39 blocks were never
parsed. A mutation audit proved the consequence: an identical YAML syntax error
was caught in ``golden-examples.md`` and silently ignored in
``workflow-quality-guide.md``. Worse, that always-loaded guide mandated
``timeout-minutes`` on every job while not one of its own 17 examples set it —
the rule was enforced exactly where the test looked and nowhere else. Never
narrow this glob back to a subset of the artifacts it protects.

Blocks are classified before rules are applied, because a rule that is right
for a complete workflow is wrong for an illustrative fragment:

* ``complete``  — declares BOTH ``jobs:`` and a trigger. Full rules.
* ``jobmap``    — job definitions (``runs-on``) shown without the surrounding
                  workflow, or a ``jobs:`` map with no trigger. Job-level rules
                  only: ``permissions``, ``name`` and ``concurrency``
                  legitimately live at workflow level, which the fragment does
                  not show.
* ``steps``     — a sequence of steps. Step-level rules only.
* other         — config fragments (``on:``, ``permissions:``, ``strategy:``).
                  Parse + text-level rules only.
"""

from __future__ import annotations

import math
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

# Optional dependency: a hard module-level import crashes pytest COLLECTION
# in environments without PyYAML, killing the entire repo suite instead of
# skipping these tests (this happened in CI). Declared in requirements.txt;
# degrade gracefully anyway.
try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None

SKILL_DIR = Path(__file__).resolve().parents[2]
REF_DIR = SKILL_DIR / "references"

YAML_BLOCK_RE = re.compile(r"```yaml\n(.*?)```", re.DOTALL)

# PyYAML (YAML 1.1) parses the bare key `on` as boolean True.
TRIGGER_KEYS = ("on", True)

HARDCODED_GO_VERSION_RE = re.compile(r"go-version:\s*['\"]?1\.\d")
# A matrix-driven go-version is the one legitimate way to not use
# go-version-file (library repos testing several Go releases — §13).
MATRIX_GO_VERSION_RE = re.compile(r"go-version:\s*\$\{\{\s*matrix\.")

# The fork guard, as it must appear in a parsed `if:` expression. Anchored to
# the comparison itself: an earlier substring-on-whole-file assertion stayed
# green when the YAML guard was inverted, because the prose sentence explaining
# the guard still contained the original `==`.
FORK_GUARD_RE = re.compile(
    r"github\.event\.pull_request\.head\.repo\.full_name\s*(?P<op>==|!=)\s*github\.repository"
)
TRUSTED_EVENT_RE = re.compile(r"github\.event_name\s*==\s*'(push|schedule|workflow_dispatch)'")
SECRET_REF_RE = re.compile(r"\$\{\{\s*secrets\.")


def ref_files() -> list[Path]:
    return sorted(REF_DIR.glob("*.md"))


def yaml_blocks() -> list[tuple[str, str]]:
    blocks: list[tuple[str, str]] = []
    for path in ref_files():
        for i, match in enumerate(YAML_BLOCK_RE.finditer(path.read_text()), 1):
            blocks.append((f"{path.name}#block{i}", match.group(1)))
    return blocks


def parsed_blocks() -> list[tuple[str, str, object]]:
    out = []
    for name, text in yaml_blocks():
        out.append((name, text, yaml.safe_load(text)))
    return out


def complete_workflows() -> list[tuple[str, str, dict]]:
    """A block is a complete workflow only if it declares BOTH `jobs:` and a
    trigger. A `jobs:` key alone marks an illustrative fragment (e.g. the
    job-level `permissions` example), which cannot carry workflow-level keys.
    This is a derivable discriminator — no opt-out marker a future edit could
    abuse to exempt a real workflow."""
    return [
        (n, t, d) for n, t, d in parsed_blocks()
        if isinstance(d, dict) and "jobs" in d and any(k in d for k in TRIGGER_KEYS)
    ]


def is_reusable(doc: dict) -> bool:
    """`on: workflow_call` workflows inherit `name` and `permissions` from the
    caller, so those two rules do not apply to them."""
    return "workflow_call" in triggers_of(doc)


def is_composite_action(doc: dict) -> bool:
    """A composite `action.yml` carries a top-level `runs:` mapping with
    `using:`. Its `runs.steps` are action steps, not a job, so they cannot
    carry `runs-on` or `timeout-minutes`. Derived from the Actions schema —
    not an opt-out marker a future edit could abuse."""
    runs = doc.get("runs")
    return isinstance(runs, dict) and "using" in runs


def jobs_in_doc(doc: object) -> dict:
    """Job map for one parsed block.

    The jobmap fallback keys off `steps:`/`uses:` and deliberately NOT off
    `runs-on:`. Keying it off `runs-on` made the rule its own precondition: a
    job missing `runs-on` was dropped from the very check that requires it, so
    `repository-shapes.md` §5 shipped a `docker-build` job with neither
    `runs-on` nor `timeout-minutes` — a workflow GitHub rejects — while the
    suite stayed green. Pinned by
    `test_jobmap_fallback_is_not_keyed_on_the_field_it_validates`.
    """
    if not isinstance(doc, dict) or is_composite_action(doc):
        return {}
    jobs = doc.get("jobs")
    if isinstance(jobs, dict):
        return jobs
    return {k: v for k, v in doc.items()
            if isinstance(v, dict) and ("steps" in v or "uses" in v)}


def job_definitions() -> list[tuple[str, str, dict]]:
    """(block, job_id, job) for every job in a complete workflow or a jobmap
    fragment. Reusable-workflow caller jobs (`uses:`) are excluded — they
    cannot set `runs-on` or `timeout-minutes`."""
    out = []
    for name, _text, doc in parsed_blocks():
        for job_id, job in jobs_in_doc(doc).items():
            if isinstance(job, dict) and "uses" not in job:
                out.append((name, job_id, job))
    return out


def triggers_of(doc: dict) -> set:
    for key in TRIGGER_KEYS:
        if key in doc:
            trig = doc[key]
            if isinstance(trig, dict):
                return set(trig.keys())
            if isinstance(trig, list):
                return set(trig)
            return {trig}
    return set()


@unittest.skipUnless(yaml is not None, "PyYAML not installed (pip install -r requirements.txt)")
class GoldenYamlTests(unittest.TestCase):

    # --- scope guard: the reason this file exists ---

    def test_every_reference_file_is_in_scope(self) -> None:
        """The validator must cover every reference doc, not a chosen subset."""
        covered = {n.split("#")[0] for n, _ in yaml_blocks()}
        with_yaml = {p.name for p in ref_files() if "```yaml" in p.read_text()}
        self.assertEqual(with_yaml, covered,
                         "a reference file containing YAML is not being validated")
        self.assertGreaterEqual(len(yaml_blocks()), 30,
                                "block count collapsed — check the fence regex")

    def test_every_yaml_block_parses(self) -> None:
        for name, text in yaml_blocks():
            try:
                yaml.safe_load(text)
            except yaml.YAMLError as exc:
                self.fail(f"{name}: yaml does not parse: {exc}")

    def test_complete_workflows_found(self) -> None:
        self.assertGreaterEqual(len(complete_workflows()), 5,
                                "expected at least 5 complete workflows across the references")

    # --- job-level rules (complete workflows AND jobmap fragments) ---

    def test_workflow_top_level_shape(self) -> None:
        for name, _text, doc in complete_workflows():
            self.assertTrue(doc["jobs"], f"{name}: workflow has no jobs")
            if is_reusable(doc):
                continue
            self.assertIn("name", doc, f"{name}: workflow missing name")

    def test_every_job_has_timeout_and_runner(self) -> None:
        """SKILL.md: 'Set timeout-minutes on every job.'"""
        checked = 0
        for name, job_id, job in job_definitions():
            self.assertIn("runs-on", job, f"{name}:{job_id} missing runs-on")
            self.assertIn("timeout-minutes", job, f"{name}:{job_id} missing timeout-minutes")
            self.assertIsInstance(job["timeout-minutes"], int,
                                  f"{name}:{job_id} timeout-minutes must be a number")
            checked += 1
        self.assertGreaterEqual(checked, 15, "job discovery collapsed — rule no longer bites")

    def test_jobmap_fallback_is_not_keyed_on_the_field_it_validates(self) -> None:
        """A discovery filter must not require the field its callers assert on.

        Keying the jobmap fallback on `runs-on` exempted exactly the jobs that
        break the `runs-on` rule — a job was skipped *because* it was more
        broken. Live regression: `repository-shapes.md` §5 shipped a
        `docker-build` job with neither `runs-on` nor `timeout-minutes` (a
        workflow GitHub rejects) and the suite stayed green. Synthetic inputs,
        so a corpus that happens to comply cannot mask a revert."""
        no_runs_on = {"docker-build": {"steps": [{"run": "docker build ."}]}}
        self.assertIn("docker-build", jobs_in_doc(no_runs_on),
                      "a job missing runs-on must still be discovered, or the "
                      "runs-on rule can never fire")

        # The explicit `jobs:` mapping form is unchanged.
        self.assertEqual({"a"}, set(jobs_in_doc({"jobs": {"a": {"steps": []}}})))

        # A composite action's `runs:` block is not a job.
        self.assertEqual({}, jobs_in_doc({"name": "x", "runs": {
            "using": "composite", "steps": [{"run": "true"}]}}),
            "composite action steps are not a job")

        # Non-job mappings must not be mistaken for jobs.
        self.assertEqual({}, jobs_in_doc({"strategy": {"matrix": {"go": ["1.26"]}}}))

    def test_runner_labels_are_real(self) -> None:
        """A typo'd runner label queues forever instead of failing fast."""
        allowed = re.compile(r"^(ubuntu|windows|macos)-(latest|\d{2}\.\d{2}|\d{2}|\d+\.\d+)"
                             r"(-arm|-large|-xlarge)?$|^self-hosted$|^\$\{\{")
        for name, job_id, job in job_definitions():
            runs_on = job["runs-on"]
            labels = runs_on if isinstance(runs_on, list) else [runs_on]
            for label in labels:
                if isinstance(label, dict):  # {group: ..., labels: ...}
                    continue
                self.assertRegex(str(label), allowed, f"{name}:{job_id} suspicious runs-on: {label}")

    # --- permissions: assert VALUES, not just key presence ---

    def test_permissions_declared(self) -> None:
        """Minimal-permissions rule: workflow-level or every-job permissions."""
        for name, _text, doc in complete_workflows():
            if "permissions" in doc or is_reusable(doc):
                continue
            for job_id, job in doc["jobs"].items():
                self.assertIn("permissions", job,
                              f"{name}: no workflow-level permissions and job {job_id} has none")

    def test_no_contents_write_in_any_example(self) -> None:
        """`contents: write` lets a workflow push to the repo. No CI example
        needs it — the release-job escalation is documented in the prose table
        in github-actions-advanced-patterns.md §1, deliberately not as copyable
        YAML. Presence-only assertions used to let read→write through."""
        offenders = []

        def walk(node, path):
            if isinstance(node, dict):
                perms = node.get("permissions")
                if isinstance(perms, dict) and perms.get("contents") == "write":
                    offenders.append(path)
                for k, v in node.items():
                    walk(v, f"{path}.{k}")
            elif isinstance(node, list):
                for i, v in enumerate(node):
                    walk(v, f"{path}[{i}]")

        for name, _text, doc in parsed_blocks():
            walk(doc, name)
        self.assertFalse(offenders, f"contents: write in example YAML: {offenders}")

    def test_declared_permission_scopes_are_real(self) -> None:
        valid = {
            "actions", "attestations", "checks", "contents", "deployments",
            "discussions", "id-token", "issues", "models", "packages", "pages",
            "pull-requests", "repository-projects", "security-events", "statuses",
        }
        valid_values = {"read", "write", "none"}
        for name, _text, doc in parsed_blocks():
            if not isinstance(doc, dict):
                continue
            for holder in [doc] + [j for j in doc.get("jobs", {}).values()
                                   if isinstance(j, dict)]:
                perms = holder.get("permissions")
                if not isinstance(perms, dict):
                    continue
                for scope, value in perms.items():
                    self.assertIn(scope, valid, f"{name}: unknown permission scope {scope!r}")
                    self.assertIn(value, valid_values,
                                  f"{name}: permission {scope}={value!r} is not read/write/none")

    # --- concurrency: cancel PR runs, never protected-branch runs ---

    def test_cancel_in_progress_is_event_gated_everywhere(self) -> None:
        """Checked on EVERY block, not only complete workflows. The guide's §2
        `concurrency:` snippet is a standalone fragment; scoping this rule to
        complete workflows left the most-copied snippet of all unguarded."""
        seen = 0
        for name, _text, doc in parsed_blocks():
            if not isinstance(doc, dict):
                continue
            conc = doc.get("concurrency", doc if "cancel-in-progress" in doc else None)
            if not isinstance(conc, dict) or "cancel-in-progress" not in conc:
                continue
            seen += 1
            value = conc["cancel-in-progress"]
            self.assertNotEqual(False, value,
                                f"{name}: cancel-in-progress: false is pointless — remove it")
            # Anchored to the OPERATOR, not to the word. A substring check on
            # "pull_request" passes for the inverted `!= 'pull_request'`, which
            # cancels protected-branch runs and never cancels PR runs — the
            # precise failure the rule exists to prevent, and a mutation that
            # survived the audit.
            self.assertRegex(
                str(value), r"github\.event_name\s*==\s*'pull_request'",
                f"{name}: cancel-in-progress must be gated on "
                f"`github.event_name == 'pull_request'`; got {value!r}. An "
                "inverted comparison cancels merged-commit runs instead "
                "(advanced-patterns §8)",
            )
        self.assertGreaterEqual(seen, 5, "concurrency examples disappeared from the references")

    def test_pull_request_workflows_declare_concurrency(self) -> None:
        """Without it, every push to a PR branch starts a duplicate run. Deleting
        the block outright used to pass every test."""
        for name, _text, doc in complete_workflows():
            if "pull_request" not in triggers_of(doc) or is_reusable(doc):
                continue
            self.assertIn("concurrency", doc,
                          f"{name}: pull_request workflow without concurrency control")

    def test_declared_go_versions_are_plausible(self) -> None:
        """A matrix is the one place a literal Go version is allowed (§13), so
        it is also the one place a nonsense version can hide.

        This is a coarse shape filter only. Version *currency* is owned by
        `test_skill_contract.py::TestGoVersionCurrency`, which pins every
        matrix literal to the §13 policy row. Do not re-encode the support
        floor here — one source of truth, and it is §13."""
        for name, text in yaml_blocks():
            for literal in re.findall(r"['\"](\d+)\.(\d+)['\"]", text):
                major, minor = int(literal[0]), int(literal[1])
                self.assertEqual(1, major, f"{name}: Go {major}.{minor} does not exist")
                self.assertTrue(16 <= minor <= 40,
                                f"{name}: implausible Go version 1.{minor}")

    # --- secrets vs fork PRs ---

    def test_fork_guard_comparison_is_not_inverted(self) -> None:
        """Anchored to the parsed `if:` value. Inverting the guard to `!=` runs
        the secret-bearing job for forks ONLY — the exact inversion a
        whole-file substring assertion could not see."""
        seen = 0
        for name, _text, doc in parsed_blocks():
            for cond in _all_if_conditions(doc):
                for match in FORK_GUARD_RE.finditer(cond):
                    seen += 1
                    self.assertEqual("==", match.group("op"),
                                     f"{name}: fork guard inverted — grants forks the guarded job")
        self.assertGreaterEqual(seen, 2, "fork-guard examples disappeared from the references")

    def test_secret_bearing_jobs_are_guarded_against_forks(self) -> None:
        """A `pull_request`-triggered workflow that hands a secret to a job or
        step must guard it. Fork PRs receive empty secrets, so an unguarded job
        also fails confusingly rather than skipping."""
        seen = 0
        for name, _text, doc in complete_workflows():
            if "pull_request" not in triggers_of(doc):
                continue
            for job_id, job in doc["jobs"].items():
                if not isinstance(job, dict):
                    continue
                job_guard = str(job.get("if", ""))
                for holder, label in _secret_holders(job, job_id):
                    seen += 1
                    guard = job_guard + " " + str(holder.get("if", ""))
                    self.assertTrue(
                        FORK_GUARD_RE.search(guard) or TRUSTED_EVENT_RE.search(guard),
                        f"{name}:{label} references a secret on a pull_request "
                        f"workflow without a fork guard",
                    )
        # Floor: without it, removing every `${{ secrets.* }}` from the examples
        # leaves this test asserting nothing while still reporting green. Its
        # sibling fork-guard test has always carried one; this one was missed.
        self.assertGreaterEqual(
            seen, 1, "no secret-bearing example remains — the rule no longer bites")

    # --- tool and action pinning ---

    def test_no_latest_tool_installs(self) -> None:
        """SKILL.md: pin go install tool versions exactly, never @latest."""
        for name, text in yaml_blocks():
            self.assertNotIn("@latest", text, f"{name}: tool installed @latest")

    def test_no_hardcoded_go_version(self) -> None:
        """SKILL.md: use go-version-file: go.mod — never hardcode Go version.
        Exception: a library matrix over Go releases (§13)."""
        for name, text in yaml_blocks():
            if MATRIX_GO_VERSION_RE.search(text):
                continue
            match = HARDCODED_GO_VERSION_RE.search(text)
            self.assertIsNone(match, f"{name}: hardcoded Go version: {match.group(0) if match else ''}")
            # Only when the block actually configures setup-go. A block that
            # shows bare `uses:` lines (the §16 SHA-pinning example) is not
            # demonstrating Go setup and has nothing to configure.
            if "actions/setup-go@" in text and "with:" in text:
                self.assertIn("go-version-file", text,
                              f"{name}: setup-go without go-version-file")

    def test_matrix_module_setup_has_cache_dependency_path(self) -> None:
        """A setup-go step reading a matrix/subdirectory go.mod must also set
        cache-dependency-path, or every module shares one wrong cache key
        (see workflow-quality-guide.md §3)."""
        seen = 0
        for name, text in yaml_blocks():
            if re.search(r"go-version-file:\s*\$\{\{\s*matrix\.", text):
                seen += 1
                self.assertIn(
                    "cache-dependency-path", text,
                    f"{name}: matrix go-version-file without cache-dependency-path",
                )
        # Floor: deleting the matrix examples would otherwise make this vacuous.
        self.assertGreaterEqual(
            seen, 2, "matrix go-version-file examples disappeared — rule no longer bites")

    def test_actionlint_when_available(self) -> None:
        """This test had NEVER passed, because it had never been run.

        Two defects, both invisible while actionlint was absent and the test
        skipped (2026-09-17, first execution):

        1. **Wrong selector.** It linted any block with a `jobs:` key, which
           includes illustrative fragments carrying `steps: ...` elisions and
           no trigger. actionlint correctly rejects those as malformed
           workflows. The file already has the right discriminator —
           `complete_workflows()` — and this was the one place not using it.
        2. **Wrong invocation.** Bare `actionlint` with `cwd=tmp` makes it
           search parent directories for a git project and exit **3**
           ("no project was found") before linting anything. Every block
           failed for an environmental reason, so the test could not pass even
           on perfect YAML. Passing the file path explicitly skips project
           discovery.

        With both fixed, all 6 complete workflows lint clean.
        """
        if not shutil.which("actionlint"):
            self.skipTest("actionlint not installed")
        seen = 0
        for name, doc_text, _doc in complete_workflows():
            seen += 1
            with tempfile.TemporaryDirectory() as tmp:
                wf_dir = Path(tmp) / ".github" / "workflows"
                wf_dir.mkdir(parents=True)
                target = wf_dir / "golden.yml"
                target.write_text(doc_text)
                proc = subprocess.run(
                    ["actionlint", "-no-color", str(target)],
                    cwd=tmp, capture_output=True, text=True,
                )
                # stderr carries actionlint's own errors (bad flags, no project);
                # the old message printed stdout only, so a rc=3 environment
                # failure arrived with an empty diagnostic.
                self.assertEqual(
                    0, proc.returncode,
                    f"{name}: actionlint rc={proc.returncode}\n"
                    f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}")
        self.assertGreaterEqual(
            seen, 5, "complete workflows vanished — actionlint had nothing to lint")


def _all_if_conditions(node) -> list[str]:
    """Every `if:` expression anywhere in a parsed block."""
    found: list[str] = []
    if isinstance(node, dict):
        if "if" in node:
            found.append(str(node["if"]))
        for value in node.values():
            found.extend(_all_if_conditions(value))
    elif isinstance(node, list):
        for value in node:
            found.extend(_all_if_conditions(value))
    return found


def _secret_holders(job: dict, job_id: str) -> list[tuple[dict, str]]:
    """Job and steps that reference `${{ secrets.* }}`, with a label."""
    holders = []
    job_env = yaml.safe_dump(job.get("env", {}) or {})
    if SECRET_REF_RE.search(job_env):
        holders.append((job, job_id))
    for i, step in enumerate(job.get("steps") or []):
        if isinstance(step, dict) and SECRET_REF_RE.search(yaml.safe_dump(step)):
            holders.append((step, f"{job_id}.step[{i}]"))
    return holders


# ---------------------------------------------------------------------------
# A minimal GitHub Actions expression evaluator.
#
# The fork guard used to be checked for PRESENCE and for the direction of its
# `==`. Both held while the guard was wrong in a different way: written alone,
# `github.event.pull_request.head.repo.full_name == github.repository` is false
# on push and schedule — there is no pull_request in the event — so the
# secret-bearing job silently stopped running on main, and a skipped job counts
# as green for a required check. Only evaluating the guard against each event
# exposes that. Grammar: literals, dotted context paths, `!`, `==`, `!=`, `&&`,
# `||`, parentheses. Anything else raises, so an unsupported guard fails loudly
# instead of being skipped.
# ---------------------------------------------------------------------------

_EXPR_TOKEN_RE = re.compile(
    r"\s*(?:(?P<str>'(?:[^']|'')*')|(?P<op>==|!=|&&|\|\||!|\(|\))"
    r"|(?P<num>-?\d+(?:\.\d+)?)|(?P<ident>[A-Za-z_][A-Za-z0-9_.\-]*))"
)


def _expr_tokens(expr: str) -> list[tuple[str, str]]:
    expr = expr.strip()
    if expr.startswith("${{") and expr.endswith("}}"):
        expr = expr[3:-2]
    expr = expr.strip()
    tokens, pos = [], 0
    while pos < len(expr):
        m = _EXPR_TOKEN_RE.match(expr, pos)
        if m is None or m.end() == pos:
            raise ValueError(f"unsupported expression syntax near {expr[pos:]!r}")
        pos = m.end()
        kind = m.lastgroup
        value = m.group(kind)
        if kind == "str":
            value = value[1:-1].replace("''", "'")
        tokens.append((kind, value))
        while pos < len(expr) and expr[pos].isspace():
            pos += 1
    return tokens


def _to_number(v):
    if v is None:
        return 0.0
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v) if v.strip() else 0.0
        except ValueError:
            return math.nan
    return math.nan


def _loose_eq(a, b) -> bool:
    """GitHub compares strings case-insensitively and coerces mismatched types
    to numbers (null -> 0, a non-numeric string -> NaN, NaN equals nothing)."""
    if isinstance(a, str) and isinstance(b, str):
        return a.casefold() == b.casefold()
    if type(a) is type(b):
        return a == b
    x, y = _to_number(a), _to_number(b)
    return not (math.isnan(x) or math.isnan(y)) and x == y


def _truthy(v) -> bool:
    if isinstance(v, float) and math.isnan(v):
        return False
    return v not in (None, False, 0, 0.0, "")


def eval_gha_expression(expr: str, context: dict):
    tokens = _expr_tokens(expr)
    pos = 0

    def peek():
        return tokens[pos] if pos < len(tokens) else (None, None)

    def take(expected=None):
        nonlocal pos
        tok = peek()
        if tok[0] is None or (expected is not None and tok[1] != expected):
            raise ValueError(f"expected {expected!r}, got {tok!r} in {expr!r}")
        pos += 1
        return tok

    def primary():
        kind, value = peek()
        if (kind, value) == ("op", "!"):
            take()
            return not _truthy(primary())
        if (kind, value) == ("op", "("):
            take()
            v = or_expr()
            take(")")
            return v
        take()
        if kind == "str":
            return value
        if kind == "num":
            return float(value)
        if kind == "ident":
            literals = {"true": True, "false": False, "null": None}
            if value in literals:
                return literals[value]
            node = context
            for part in value.split("."):
                node = node.get(part) if isinstance(node, dict) else None
            return node
        raise ValueError(f"unexpected token {value!r} in {expr!r}")

    def comparison():
        left = primary()
        while peek() in (("op", "=="), ("op", "!=")):
            _, op = take()
            right = primary()
            equal = _loose_eq(left, right)
            left = equal if op == "==" else not equal
        return left

    def and_expr():
        left = comparison()
        while peek() == ("op", "&&"):
            take()
            right = comparison()
            left = right if _truthy(left) else left
        return left

    def or_expr():
        left = and_expr()
        while peek() == ("op", "||"):
            take()
            right = and_expr()
            left = left if _truthy(left) else right
        return left

    value = or_expr()
    if pos != len(tokens):
        raise ValueError(f"trailing tokens in {expr!r}")
    return value


GUARD_REPO = "acme/app"
TRUSTED_EVENTS = ("push", "schedule", "workflow_dispatch")


DEPENDABOT = "dependabot[bot]"
# Events Dependabot itself can trigger that this skill's examples listen to. Its
# runs get a read-only token and Dependabot secrets only, on these events and on
# a re-run by a person (GitHub docs: "Troubleshooting Dependabot on GitHub
# Actions"). `schedule` and `workflow_dispatch` are never Dependabot-triggered.
DEPENDABOT_EVENTS = ("pull_request", "push")


def event_context(event: str, head_repo: str | None = None, actor: str = "octocat") -> dict:
    payload = {}
    if event == "pull_request":
        payload = {"pull_request": {"head": {"repo": {"full_name": head_repo}}}}
    return {"github": {"event_name": event, "repository": GUARD_REPO,
                       "actor": actor, "event": payload}}


INLINE_IF_RE = re.compile(r"`if:\s*([^`]+)`")


def fork_guard_conditions() -> list[tuple[str, str, set]]:
    """(origin, expression, triggers) for every fork guard a reader can copy:
    `if:` values in YAML blocks, and inline `` `if: …` `` spans in prose. A
    fragment or a prose span has no `on:`, so it is judged against every
    event — the reader decides the triggers later."""
    all_events = set(TRUSTED_EVENTS) | {"pull_request"}
    out = []
    for name, _text, doc in parsed_blocks():
        triggers = triggers_of(doc) if isinstance(doc, dict) else set()
        for cond in _all_if_conditions(doc):
            if FORK_GUARD_RE.search(cond):
                out.append((name, cond, triggers or all_events))
    for path in ref_files():
        for i, m in enumerate(INLINE_IF_RE.finditer(path.read_text()), 1):
            if FORK_GUARD_RE.search(m.group(1)):
                out.append((f"{path.name}#inline{i}", m.group(1), all_events))
    return out


def step_lists(doc: object) -> list[tuple[str, list, bool]]:
    """(label, steps, is_composite) for every steps sequence in a parsed block."""
    out = []
    if isinstance(doc, list) and all(isinstance(s, dict) for s in doc) and doc:
        out.append(("steps", doc, False))
    if isinstance(doc, dict):
        # The body of one job shown without its name: `strategy:` + `steps:`.
        if isinstance(doc.get("steps"), list):
            out.append(("job.steps", doc["steps"], False))
        if is_composite_action(doc):
            out.append(("runs.steps", doc["runs"].get("steps") or [], True))
        for job_id, job in jobs_in_doc(doc).items():
            if isinstance(job, dict) and isinstance(job.get("steps"), list):
                out.append((f"{job_id}.steps", job["steps"], False))
    return out


def all_steps() -> list[tuple[str, dict]]:
    out = []
    for name, _text, doc in parsed_blocks():
        for label, steps, _composite in step_lists(doc):
            for i, step in enumerate(steps):
                if isinstance(step, dict):
                    out.append((f"{name}:{label}[{i}]", step))
    return out


def _concurrency_groups(node) -> list[str]:
    found = []
    if isinstance(node, dict):
        conc = node.get("concurrency")
        if isinstance(conc, dict) and "group" in conc:
            found.append(str(conc["group"]))
        elif isinstance(conc, str):
            found.append(conc)
        for value in node.values():
            found.extend(_concurrency_groups(value))
    elif isinstance(node, list):
        for value in node:
            found.extend(_concurrency_groups(value))
    return found


# A `run:` line that reads the repository. `go install pkg@version`, `go env`
# and an installer fetched into $RUNNER_TEMP do not, so they are not listed.
WORKSPACE_RUN_RE = re.compile(
    r"(?:^|[\s;&|(])(?:make\b|\./|go\s+(?:test|vet|build|generate|mod|run|list|tool)\b"
    r"|gofmt\b|golangci-lint\s+run\b|govulncheck\b|docker\s+build\b)"
)


def _workspace_need(step: dict) -> str | None:
    """Why a step needs the repository checked out, or None."""
    uses = str(step.get("uses", ""))
    if uses.startswith("./"):
        return "local action"
    if uses.startswith("actions/setup-go@"):
        with_ = step.get("with") or {}
        # cache defaults to true; it hashes go.mod from the workspace root
        # and throws when the file is missing. go-version-file is read too.
        if with_.get("cache", True) is not False or "go-version-file" in with_:
            return "setup-go cache"
        return None
    if WORKSPACE_RUN_RE.search(str(step.get("run", ""))):
        return "run"
    return None


# ---------------------------------------------------------------------------
# What a fresh runner does not have.
#
# Jobs do not share a runner. A step that calls golangci-lint, directly or
# through `make ci`, works only after an earlier step of the SAME job installed
# it. TARGET_NEEDS says what each target that an example calls needs ("go" is
# the toolchain of go.mod, from setup-go). A target that is missing here fails
# the test, so a new example cannot leave the question open.
# ---------------------------------------------------------------------------

TARGET_NEEDS = {
    "ci": {"go", "golangci-lint"},
    "ci-api": {"go", "golangci-lint"},
    "ci-worker": {"go", "golangci-lint"},
    "lint": {"go", "golangci-lint"},
    "vuln": {"go", "govulncheck"},
    "coverage-upload": {"coverage uploader"},
    "install-tools": {"go"},
    "test-api-integration": {"go"},
    "ci-e2e": {"go"},
    "fuzz": {"go"},
    "docker-build": set(),
}
RUNNERS = ("make", "task", "mage")


def pinned_tools() -> set[str]:
    """Tool names from the §11 table of workflow-quality-guide.md."""
    guide = (REF_DIR / "workflow-quality-guide.md").read_text()
    return set(re.findall(r"^\| ([\w-]+) \| `[\w./-]+` \| `v[\d.]+` \|", guide, re.M))


def shell_commands(run: str) -> list[list[str]]:
    """The words of every simple command of a `run:` script, in order."""
    run = re.sub(r"\$\{\{.*?\}\}", "EXPR", run).replace("\\\n", " ")
    out = []
    for command in re.split(r"\n|;|&&|\|\|?", run.replace("$(go env GOPATH)/bin/", "")):
        words = command.split()
        while words and re.match(r"\w+=", words[0]):
            words.pop(0)
        if words and not words[0].startswith("#"):
            out.append(words)
    return out


def entrypoint_calls(words: list[str]) -> list[tuple[str, str]]:
    """[(runner, target)] of one command: `make lint`, `task ci`, `./scripts/ci.sh`."""
    if words[0] in RUNNERS:
        return [(words[0], {"installTools": "install-tools"}.get(w, w))
                for w in words[1:] if not w.startswith("-") and "=" not in w]
    script = re.match(r"\./scripts/([\w-]+)\.sh$", words[0])
    return [("./scripts", script.group(1))] if script else []


def local_action_steps(uses: str) -> list:
    """The steps of a local composite action, from the block that shows its action.yml."""
    for _name, text, doc in parsed_blocks():
        if (isinstance(doc, dict) and is_composite_action(doc)
                and f"{uses[2:]}/action.yml" in text.splitlines()[0]):
            return doc["runs"]["steps"]
    raise AssertionError(f"no reference block shows the local action {uses}")


def missing_tools(steps: list, have: set | None = None) -> tuple[list, set]:
    """([(step index, call, what is missing)], what the steps have installed at the end)."""
    have, missing = set(have or ()), []
    direct = pinned_tools() - set(RUNNERS)

    def need(index: int, call: str, tools: set) -> None:
        if tools - have:
            missing.append((index, call, sorted(tools - have)))

    for i, step in enumerate(steps):
        uses = str(step.get("uses", ""))
        if uses.startswith("actions/setup-go@"):
            have.add("go")
        elif uses.startswith("./"):
            have |= missing_tools(local_action_steps(uses))[1]
        for words in shell_commands(str(step.get("run", ""))):
            for runner, target in entrypoint_calls(words):
                assert target in TARGET_NEEDS, f"add `{target}` to TARGET_NEEDS: what does it call?"
                tools = TARGET_NEEDS[target]
                if f"tools of {runner}" in have:
                    tools = tools & {"go"}
                need(i, f"{runner} {target}", tools | ({runner} & pinned_tools()))
                if target == "install-tools":
                    have.add(f"tools of {runner}")
            if words[0] in direct and not any(h.startswith("tools of ") for h in have):
                need(i, " ".join(words[:2]), {words[0]})
            elif words[0] == "go":
                need(i, " ".join(words[:2]), {"go"})
                if words[1:2] == ["install"]:
                    have |= {w.split("@")[0].rsplit("/", 1)[-1] for w in words[2:] if "@" in w}
            elif "golangci-lint-install.sh" in " ".join(words) and "-b" in words:
                have.add("golangci-lint")
    return missing, have


def golden_makefiles() -> list[Path]:
    """go-makefile-writer's golden Makefiles. Empty when that skill is not installed next
    to this one, so a comparison with them never stands alone in a test."""
    return sorted((SKILL_DIR.parent / "go-makefile-writer" / "references" / "golden").glob("*.mk"))


def makefile_rules(text: str) -> dict[str, tuple[list[str], str]]:
    """{target: (prerequisites, recipe)}"""
    rules: dict[str, tuple[list[str], str]] = {}
    target = None
    for line in text.splitlines():
        head = re.match(r"([A-Za-z][\w-]*):(?!=)([^#=]*)", line)
        if head:
            target = head.group(1)
            rules[target] = (head.group(2).split(), "")
        elif target and line.startswith("\t"):
            rules[target] = (rules[target][0], rules[target][1] + line + "\n")
    return rules


def tools_behind(target: str, rules: dict) -> set[str]:
    """Tools that a target checks with `command -v`, itself or through a target it runs."""
    prerequisites, recipe = rules.get(target, ([], ""))
    found = set(re.findall(r"command -v ([\w-]+)", recipe))
    for other in prerequisites + re.findall(r"\$\(MAKE\) ([a-z][\w-]*)", recipe):
        found |= tools_behind(other, rules)
    return found


@unittest.skipUnless(yaml is not None, "PyYAML not installed (pip install -r requirements.txt)")
class CopyableYamlSemanticsTests(unittest.TestCase):
    """Rules about what a copied block DOES, not how it is shaped. Each one was
    a shipped defect that every shape check above passed."""

    def test_expression_evaluator_matches_github_semantics(self) -> None:
        """The evaluator is the instrument for the fork-guard test; check it on
        known answers first, or a broken evaluator passes everything."""
        push = event_context("push")
        fork = event_context("pull_request", "contrib/app")
        same = event_context("pull_request", GUARD_REPO)
        bare = "github.event.pull_request.head.repo.full_name == github.repository"
        self.assertFalse(_truthy(eval_gha_expression(bare, push)), "null == repo must be false")
        self.assertTrue(_truthy(eval_gha_expression(bare, same)))
        self.assertFalse(_truthy(eval_gha_expression(bare, fork)))
        self.assertTrue(_truthy(eval_gha_expression("github.event_name == 'PUSH'", push)),
                        "string comparison is case-insensitive")
        self.assertTrue(_truthy(eval_gha_expression("${{ !(1 == 2) && 'x' }}", push)))
        bot = event_context("pull_request", GUARD_REPO, actor=DEPENDABOT)
        actor_clause = "github.actor != 'dependabot[bot]'"
        self.assertFalse(_truthy(eval_gha_expression(actor_clause, bot)))
        self.assertTrue(_truthy(eval_gha_expression(actor_clause, same)))
        with self.assertRaises(ValueError):
            eval_gha_expression("contains(github.ref, 'main')", push)

    def test_fork_guards_admit_trusted_events_and_reject_forks(self) -> None:
        guards = fork_guard_conditions()
        self.assertGreaterEqual(len(guards), 3, "fork-guard examples disappeared")
        for origin, expr, triggers in guards:
            with self.subTest(origin=origin, expr=expr):
                if "pull_request" in triggers:
                    self.assertFalse(
                        _truthy(eval_gha_expression(expr, event_context("pull_request", "contrib/app"))),
                        "the guard admits a fork PR")
                    self.assertTrue(
                        _truthy(eval_gha_expression(expr, event_context("pull_request", GUARD_REPO))),
                        "the guard skips a same-repo PR, where the secret is present")
                for event in sorted(set(TRUSTED_EVENTS) & triggers):
                    self.assertTrue(
                        _truthy(eval_gha_expression(expr, event_context(event))),
                        f"the guard silently skips the job on `{event}` — and a skipped "
                        "job is green for a required check")
                # Dependabot's branches are in the same repository, so the
                # same-repo check admits them — but its runs get Dependabot
                # secrets only, and the job fails on an empty secret.
                for event in sorted(set(DEPENDABOT_EVENTS) & triggers):
                    head = GUARD_REPO if event == "pull_request" else None
                    self.assertFalse(
                        _truthy(eval_gha_expression(
                            expr, event_context(event, head, actor=DEPENDABOT))),
                        f"the guard admits a Dependabot-triggered `{event}` run, which "
                        "gets no Actions secrets")

    def test_workspace_steps_come_after_a_checkout(self) -> None:
        """A job starts with an empty workspace. Every step that reads the
        repository — a local action, `make`, `go test`, setup-go's cache lookup
        of go.mod — fails until `actions/checkout` has run in the same job.

        This used to check `uses: ./…` only, so it fixed one instance and not
        the class: the fork-guard job in github-actions-advanced-patterns.md §2
        ran `make test-api-integration` as its only step, and the §13 matrix
        job set up Go with the cache on and no checkout. Bare step lists are
        exempt — they are pasted into a job that already checked out — and so
        are composite actions, whose caller checked out before invoking them."""
        kinds: set[str] = set()
        for name, _text, doc in parsed_blocks():
            for label, steps, composite in step_lists(doc):
                if composite or label == "steps":
                    continue
                checked_out = False
                for i, step in enumerate(steps):
                    if not isinstance(step, dict):
                        continue
                    if str(step.get("uses", "")).startswith("actions/checkout@"):
                        checked_out = True
                        continue
                    why = _workspace_need(step)
                    if why:
                        kinds.add(why)
                        self.assertTrue(
                            checked_out,
                            f"{name}:{label}[{i}] needs the repository ({why}) "
                            "before any checkout in its job")
        # Floor per kind: losing every example of one kind would leave that
        # branch of _workspace_need asserting nothing while the test stays green.
        self.assertTrue({"local action", "run", "setup-go cache"} <= kinds,
                        f"workspace-step kinds seen: {sorted(kinds)}")

    def test_workspace_need_classifier(self) -> None:
        """The instrument for the test above, checked on known answers."""
        cases = [
            ({"uses": "./.github/actions/setup-go-env"}, "local action"),
            ({"run": "make ci COVER_MIN=80"}, "run"),
            ({"run": "go test -race ./..."}, "run"),
            ({"run": "test -z \"$(gofmt -l .)\""}, "run"),
            ({"run": "./scripts/check.sh"}, "run"),
            ({"uses": "actions/setup-go@v7", "with": {"go-version": "1.27"}}, "setup-go cache"),
            ({"uses": "actions/setup-go@v7", "with": {"go-version-file": "go.mod", "cache": False}},
             "setup-go cache"),  # go-version-file is read from the workspace
            ({"uses": "actions/setup-go@v7", "with": {"go-version": "1.27", "cache": False}}, None),
            ({"run": "go install golang.org/x/vuln/cmd/govulncheck@v1.10.0"}, None),
            ({"run": 'sh "$RUNNER_TEMP/golangci-lint-install.sh" -b "$(go env GOPATH)/bin" v2.15.0'}, None),
            ({"uses": "actions/upload-artifact@v4"}, None),
        ]
        for step, want in cases:
            with self.subTest(step=step):
                self.assertEqual(want, _workspace_need(step))

    def test_every_job_installs_the_tools_it_calls(self) -> None:
        """`make ci` stops with "golangci-lint not found" on a fresh runner. Seven example
        jobs called it, or a target like it, with no `make install-tools` before it; in the
        monorepo example only the `lint` job installed the tools, which does not help the
        `test` jobs on their own runners.

        A bare step list is pasted into a job, so Go and a tool that it calls by name are
        taken as installed there. An entrypoint is judged in every list."""
        by_name = pinned_tools() - set(RUNNERS)
        self.assertIn("golangci-lint", by_name, "the §11 table did not parse")
        installed: list[str] = []
        for name, _text, doc in parsed_blocks():
            for label, steps, _composite in step_lists(doc):
                bare = label == "steps"
                missing, have = missing_tools(steps, {"go"} if bare else None)
                installed += [h for h in have if h.startswith("tools of ")]
                for i, call, tools in missing:
                    if bare and call.split()[0] in by_name:
                        continue
                    with self.subTest(step=f"{name}:{label}[{i}]"):
                        self.fail(f"`{call}` needs {tools}; no earlier step of this job installs it")
        self.assertGreaterEqual(installed.count("tools of make"), 10, "Make-driven examples disappeared")
        for runner in ("task", "mage", "./scripts"):
            self.assertIn(f"tools of {runner}", installed, f"no {runner} example is left")

    def test_missing_tools_classifier(self) -> None:
        """The instrument for the test above, checked on known answers, and its table
        checked against the Makefiles that go-makefile-writer generates."""
        go = {"uses": "actions/setup-go@v7"}
        install, ci = {"run": "make install-tools"}, {"run": "make ci COVER_MIN=80"}
        inline = {"run": 'sh "$RUNNER_TEMP/golangci-lint-install.sh" -b "$(go env GOPATH)/bin" v2.15.0'}
        cases = [
            ([go, install, ci], []),
            ([go, ci, install], [(1, "make ci", ["golangci-lint"])]),
            ([install, go, ci], [(0, "make install-tools", ["go"])]),
            ([install, ci], [(0, "make install-tools", ["go"]), (1, "make ci", ["go"])]),
            ([go, {"run": "make install-tools && make lint vuln"}], []),
            ([go, {"run": "make lint || true; make vuln"}],
             [(1, "make lint", ["golangci-lint"]), (1, "make vuln", ["govulncheck"])]),
            ([go, {"run": "# make install-tools\nmake ci"}], [(1, "make ci", ["golangci-lint"])]),
            ([{"run": "make docker-build APP=${{ matrix.app }}"}], []),
            ([{"uses": "./.github/actions/setup-go-env"}, ci], []),
            ([go, inline, {"run": "golangci-lint run ./..."}], []),
            ([go, {"run": "golangci-lint run ./..."}, inline],
             [(1, "golangci-lint run", ["golangci-lint"])]),
            ([go, {"run": "go install example.com/cmd/fieldalignment@v0.53.0"},
              {"run": "$(go env GOPATH)/bin/fieldalignment ./..."}], []),
            ([go, {"run": "$(go env GOPATH)/bin/fieldalignment ./..."}],
             [(1, "fieldalignment ./...", ["fieldalignment"])]),
            ([{"run": "go test ./..."}], [(0, "go test", ["go"])]),
            ([go, {"run": "task install-tools\ntask ci"}],
             [(1, "task install-tools", ["task"]), (1, "task ci", ["task"])]),
            ([go, {"run": "go install example.com/cmd/task@v3.55.0"}, {"run": "task install-tools"},
              {"run": "task ci"}, {"run": "./scripts/ci.sh"}],
             [(4, "./scripts ci", ["golangci-lint"])]),
        ]
        for steps, want in cases:
            with self.subTest(steps=steps):
                self.assertEqual(want, missing_tools(steps)[0])
        with self.assertRaisesRegex(AssertionError, "TARGET_NEEDS"):
            missing_tools([go, install, {"run": "make deploy"}])

        for makefile in golden_makefiles():
            rules = makefile_rules(makefile.read_text())
            for target in sorted(set(TARGET_NEEDS) & set(rules) - {"install-tools"}):
                with self.subTest(makefile=makefile.name, target=target):
                    declared, found = TARGET_NEEDS[target] - {"go"}, tools_behind(target, rules)
                    self.assertLessEqual(declared, found)
                    self.assertEqual(bool(declared), bool(found), f"the recipe calls {sorted(found)}")

    def test_schedules_run_nightly_as_the_text_says(self) -> None:
        """The main golden example ran on Mondays only, while its own text, the guide and
        the golden fixtures describe a nightly run."""
        lines = [(path.name, *m.groups()) for path in ref_files()
                 for m in re.finditer(r"- cron: '([^']+)'(.*)", path.read_text())]
        self.assertGreaterEqual(len(lines), 2, "schedule examples disappeared")
        for name, cron, comment in lines:
            with self.subTest(file=name, cron=cron):
                self.assertRegex(cron, r"^\d+ \d+ \* \* \*$", "not once every night")
                self.assertIn("nightly", comment.lower())

    def test_assumptions_name_every_make_target_the_example_calls(self) -> None:
        """A reader compares the `Assumptions` line with the Makefile at hand. The main
        example did not mention `vuln`, which its govulncheck job calls."""
        checked = 0
        for section in re.split(r"^## ", (REF_DIR / "golden-examples.md").read_text(), flags=re.M):
            line = re.search(r"^- \*\*Assumptions\*\*: (.+)$", section, re.M)
            if line is None:
                continue
            checked += 1
            called = {target for block in YAML_BLOCK_RE.findall(section)
                      for _label, steps, _composite in step_lists(yaml.safe_load(block))
                      for step in steps for words in shell_commands(str(step.get("run", "")))
                      for _runner, target in entrypoint_calls(words)}
            named = set(re.findall(r"`([a-z][a-z-]*)`", line.group(1)))
            with self.subTest(example=section.splitlines()[0]):
                self.assertTrue(called, "no make target found in the example")
                self.assertEqual(set(), called - named, "called, but not among the assumptions")
        self.assertGreaterEqual(checked, 2, "no Assumptions line found")

    def test_composite_action_does_not_check_out_its_own_repo(self) -> None:
        """A local composite cannot be the step that checks out the repository it
        lives in — it is unreachable until that has happened."""
        seen = 0
        for name, _text, doc in parsed_blocks():
            for label, steps, composite in step_lists(doc):
                if not composite:
                    continue
                seen += 1
                for i, step in enumerate(steps):
                    if (isinstance(step, dict)
                            and str(step.get("uses", "")).startswith("actions/checkout@")):
                        self.assertIn("repository", step.get("with") or {},
                                      f"{name}:{label}[{i}] checks out its own repository")
        self.assertGreaterEqual(seen, 1, "no composite-action example left")

    def test_setup_go_cache_path_always_resolves(self) -> None:
        """Two halves of workflow-quality-guide.md §3. A go-version-file outside
        the root needs cache-dependency-path (setup-go looks for go.mod in the
        root only); and the path list must name a file that always exists —
        a dependency-free module has NO go.sum, and a list that resolves to no
        file fails the step."""
        seen_nonroot = 0
        for origin, step in all_steps():
            if not str(step.get("uses", "")).startswith("actions/setup-go@"):
                continue
            with_ = step.get("with") or {}
            if with_.get("cache") is False:
                continue
            version_file = str(with_.get("go-version-file", "go.mod"))
            dep_path = with_.get("cache-dependency-path")
            with self.subTest(origin=origin):
                if version_file != "go.mod":
                    seen_nonroot += 1
                    self.assertIsNotNone(dep_path,
                                         f"go-version-file {version_file} without cache-dependency-path")
                if dep_path is None:
                    continue
                entries = [e.strip() for e in str(dep_path).splitlines() if e.strip()]
                self.assertTrue(
                    any(e == version_file or e.endswith("go.mod") or e.endswith("go.work")
                        for e in entries),
                    f"cache-dependency-path {entries} names no file that always exists "
                    f"(a module with no dependencies has no go.sum)")
        self.assertGreaterEqual(seen_nonroot, 3, "non-root setup-go examples disappeared")

    def test_concurrency_group_is_unique_per_pull_request(self) -> None:
        """`github.head_ref` is the bare branch name: two fork PRs both from
        `patch-1` share a group and cancel each other's runs."""
        seen = 0
        for name, _text, doc in parsed_blocks():
            for group in _concurrency_groups(doc):
                seen += 1
                with self.subTest(block=name, group=group):
                    self.assertNotIn("head_ref", group)
                    self.assertIn("pull_request.number", group)
        self.assertGreaterEqual(seen, 5, "concurrency examples disappeared")

    def test_no_step_level_go_cache_override(self) -> None:
        """setup-go decides WHICH directories to cache by running `go env
        GOMODCACHE` / `go env GOCACHE` during its own step. A GOCACHE set later,
        on a step, sends the build cache somewhere that is never saved."""
        for origin, step in all_steps():
            env = step.get("env") or {}
            for var in ("GOCACHE", "GOMODCACHE"):
                self.assertNotIn(var, env, f"{origin}: step-level {var} is never cached")

    def test_golangci_lint_is_not_built_from_source(self) -> None:
        """golangci-lint's install docs: a `go install` build "isn't guaranteed
        to work" — use the released binary (its installer), or the repo's own
        `make install-tools`, which also keeps the pin in one place."""
        for path in ref_files():
            for line_no, line in enumerate(path.read_text().splitlines(), 1):
                self.assertNotRegex(line, r"go install github\.com/golangci/golangci-lint",
                                    f"{path.name}:{line_no} builds golangci-lint from source")


GO = shutil.which("go")
FMT_RUN_SCRIPTS_MIN = 1


def gofmt_run_scripts() -> list[tuple[str, str]]:
    out = []
    for origin, step in all_steps():
        run = step.get("run")
        if isinstance(run, str) and "gofmt" in run:
            out.append((origin, run))
    return out


@unittest.skipUnless(yaml is not None and GO is not None,
                     "needs PyYAML and the go toolchain (gofmt, go list)")
class FormatGateExecutionTests(unittest.TestCase):
    """Run every shipped `run:` script that gates on gofmt, under the shells
    GitHub Actions uses, against fixtures with a known answer.

    The fallback example shipped `test -z "$(gofmt -l .)"`. On a file that does
    not parse, gofmt prints the error to stderr, nothing to stdout, and exits 2
    — so the gate reported success (measured: exit 0 under both shells). It was
    never run, only parsed. One test method, so a missing toolchain is exactly
    one skip for run_regression.sh to account for."""

    SHELLS = (("bash -e", ["bash", "--noprofile", "--norc", "-e"]),
              ("bash -eo pipefail", ["bash", "--noprofile", "--norc", "-eo", "pipefail"]))

    def _repo(self, root: Path, files: dict) -> None:
        (root / "go.mod").write_text("module example.com/fixture\n\ngo 1.22\n")
        for rel, body in files.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(body)

    def _run(self, script: str, files: dict, shell: list) -> subprocess.CompletedProcess:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._repo(root, files)
            (root / ".ci-step.sh").write_text(script)
            env = dict(os.environ, GOCACHE=str(root / ".gocache"),
                       GOMODCACHE=str(root / ".gomodcache"), GOTOOLCHAIN="local",
                       GOFLAGS="")
            return subprocess.run(shell + [str(root / ".ci-step.sh")], cwd=root, env=env,
                                  capture_output=True, text=True, timeout=120)

    def test_format_gate_decides_correctly_on_every_shell(self) -> None:
        clean = "package fixture\n\nfunc F() {}\n"
        cases = (
            ("clean tree", {"f.go": clean}, True, None),
            ("unformatted file", {"f.go": clean, "u.go": "package fixture\nfunc   G( ) {  }\n"},
             False, "u.go"),
            ("unparsable file", {"f.go": clean, "bad.go": "package fixture\nfunc H( {\n"},
             False, "bad.go"),
            ("deliberately invalid testdata only",
             {"f.go": clean, "testdata/bad.go": "package x\nfunc broken( {\n"}, True, None),
            # The usual layout: testdata/ INSIDE a package directory. Passing
            # package dirs to gofmt still reaches it — gofmt recurses into any
            # directory argument. A first fix did exactly that.
            ("invalid testdata nested in a package",
             {"f.go": clean, "pkg/p.go": "package pkg\n\nfunc P() {}\n",
              "pkg/testdata/bad.go": "package x\nfunc broken( {\n"}, True, None),
        )
        scripts = gofmt_run_scripts()
        self.assertGreaterEqual(len(scripts), FMT_RUN_SCRIPTS_MIN, "no gofmt gate found in the references")
        for origin, script in scripts:
            for shell_name, shell in self.SHELLS:
                for label, files, should_pass, named in cases:
                    with self.subTest(origin=origin, shell=shell_name, case=label):
                        out = self._run(script, files, shell)
                        combined = out.stdout + out.stderr
                        if should_pass:
                            self.assertEqual(0, out.returncode, combined)
                        else:
                            self.assertNotEqual(0, out.returncode,
                                                f"gate passed although: {label}\n{combined}")
                            self.assertIn(named, combined, f"failed without naming {named}")


@unittest.skipIf(yaml is None, "PyYAML not installed")
@unittest.skipUnless(yaml is not None, "PyYAML not installed (pip install -r requirements.txt)")
class SupplyChainTests(unittest.TestCase):
    """Round-4 review findings: every checkout left the job token on disk while later
    steps ran an installer fetched from `HEAD`, and the govulncheck job pinned the tool
    in the workflow although the Makefile already did."""

    def test_every_checkout_disables_persisted_credentials(self) -> None:
        checkouts = [(where, step) for where, step in all_steps()
                     if str(step.get("uses", "")).startswith("actions/checkout@")]
        self.assertGreaterEqual(len(checkouts), 20, "checkout steps did not parse")
        for where, step in checkouts:
            with self.subTest(step=where):
                self.assertIs(False, (step.get("with") or {}).get("persist-credentials"),
                              "checkout persists the token for every later step to read")

    def test_installer_comes_from_the_binarys_own_tag(self) -> None:
        installs = []
        for path in ref_files():
            text = path.read_text()
            self.assertNotIn("golangci-lint/HEAD/install.sh", text, path.name)
            installs += re.findall(
                r"golangci-lint/(v[\d.]+)/install\.sh.*?install\.sh\"?\s+-b\s+(?:\"[^\"]*\"|\S+)\s+(v[\d.]+)",
                text, re.S)
        self.assertGreaterEqual(len(installs), 2, "installer examples did not parse")
        for ref, version in installs:
            self.assertEqual(ref, version, "installer script and binary come from different tags")

    def test_make_driven_jobs_do_not_pin_tools_a_second_time(self) -> None:
        """A job that delegates to `make` gets its tools from `make install-tools`, the
        Makefile's single copy of every pin."""
        checked = 0
        for name, job_id, job in job_definitions():
            runs = [str(st.get("run", "")) for st in job.get("steps") or [] if isinstance(st, dict)]
            if not any(re.search(r"(^|\s)make\s", r) for r in runs):
                continue
            checked += 1
            for r in runs:
                with self.subTest(job=f"{name}:{job_id}"):
                    self.assertNotRegex(r, r"go install |install\.sh",
                                        "a Make-driven job installs a tool the Makefile pins")
        self.assertGreaterEqual(checked, 5, "no Make-driven jobs found")

    def test_tagged_test_steps_vet_and_lint_with_the_same_tags(self) -> None:
        guide = (REF_DIR / "workflow-quality-guide.md").read_text()
        section = guide.split("### Build-tagged tests")[1].split("\n## ")[0]
        steps = yaml.safe_load(YAML_BLOCK_RE.search(section).group(1))
        runs = " ".join(st["run"] for st in steps)
        vet = re.search(r"go vet -tags=(\S+)", runs)
        lint = re.search(r"golangci-lint run --build-tags=(\S+)", runs)
        self.assertTrue(vet and lint, runs)
        self.assertEqual(vet.group(1), lint.group(1), "vet and lint compile different tag sets")
        # The Makefile side of the same rule: one variable, passed by both targets.
        variable = re.search(r"`([A-Z]+_TAGS)`", section)
        self.assertIsNotNone(variable, "the section names no Makefile variable for the tags")
        for makefile in golden_makefiles():
            rules = makefile_rules(makefile.read_text())
            if any("-tags" in recipe for _prerequisites, recipe in rules.values()):
                for target, flag in (("vet", "-tags"), ("lint", "--build-tags")):
                    self.assertIn(f" {flag}=$({variable.group(1)})", rules[target][1],
                                  f"{makefile.name}: `{target}` passes the tags in another way")


@unittest.skipUnless(yaml is not None, "PyYAML not installed (pip install -r requirements.txt)")
class CrossSkillLaneTests(unittest.TestCase):
    """The CI lanes call the Makefile targets go-makefile-writer ships, by the
    names the test skills use. Parsed from every job in every reference block,
    so a copy that drifts back to an inline command or a retired target name
    fails wherever it lives."""

    @staticmethod
    def _runs(job: dict) -> list:
        return [str(s.get("run", "")).strip() for s in job.get("steps", []) if isinstance(s, dict)]

    @staticmethod
    def _jobs(job_id: str) -> list:
        return [(block, job) for block, jid, job in job_definitions() if jid == job_id]

    # What go-makefile-writer's `ci` consists of, and the word SKILL.md uses for each part.
    CI_CHECKS = {"fmt-check": "formatting", "vet": "vet", "lint": "lint", "cover-check": "coverage"}

    def test_core_gate_is_what_make_ci_runs(self):
        """SKILL.md listed `build` in the default core gate, and the inline fallback ran
        `go build` and no vet. `make ci` vets and builds nothing."""
        rule = re.search(r"^- Default core gate.*\n((?:  - .+\n)+)",
                         (SKILL_DIR / "SKILL.md").read_text(), re.M)
        self.assertIsNotNone(rule, "SKILL.md lost its core-gate list")
        for word in (*self.CI_CHECKS.values(), "tests"):  # cover-check runs the suite
            self.assertIn(word, rule.group(1))
        self.assertNotRegex(rule.group(1), r"(?i)\bbuild")

        fallbacks = [(name, job) for name, text, doc in complete_workflows()
                     if "# INLINE FALLBACK" in text for job in doc["jobs"].values()]
        self.assertTrue(fallbacks, "no inline-fallback workflow left")
        for name, job in fallbacks:
            commands = [words[:2] for run in self._runs(job) for words in shell_commands(run)]
            with self.subTest(block=name):
                self.assertTrue(any("gofmt" in run for run in self._runs(job)), "no formatting check")
                for command in (["go", "vet"], ["golangci-lint", "run"], ["go", "test"]):
                    self.assertIn(command, commands)
                self.assertNotIn(["go", "build"], commands)

        for makefile in golden_makefiles():
            prerequisites, _recipe = makefile_rules(makefile.read_text())["ci"]
            self.assertEqual(set(self.CI_CHECKS), set(prerequisites) - {"generate-check"}, makefile.name)

    def test_integration_jobs_call_test_api_integration(self):
        jobs = self._jobs("api-integration")
        self.assertTrue(jobs, "no api-integration job found — the check would pass vacuously")
        for block, job in jobs:
            with self.subTest(block=block):
                self.assertTrue(any(r.startswith("make test-api-integration") for r in self._runs(job)),
                                f"{block}: the integration lane must run `make test-api-integration` "
                                f"(the target that fails when every test skipped); runs: {self._runs(job)}")

    def test_vulnerability_jobs_call_make_vuln(self):
        jobs = self._jobs("govulncheck")
        self.assertTrue(jobs, "no govulncheck job found — the check would pass vacuously")
        for block, job in jobs:
            runs = self._runs(job)
            with self.subTest(block=block):
                self.assertIn("make vuln", runs, f"{block}: runs {runs}")
                self.assertFalse([r for r in runs if r.startswith("govulncheck ")],
                                 f"{block}: calls govulncheck inline instead of `make vuln`")
                # §2/§8: push and nightly only. The guide's copy once had no `if:`
                # while its prose said "push or nightly" and the golden example
                # gated it — the two copies disagreed about PR runs.
                cond = str(job.get("if", "true"))
                self.assertFalse(
                    _truthy(eval_gha_expression(cond, event_context("pull_request", GUARD_REPO))),
                    f"{block}: govulncheck runs on pull_request")
                for event in ("push", "schedule"):
                    self.assertTrue(_truthy(eval_gha_expression(cond, event_context(event))),
                                    f"{block}: govulncheck skipped on {event}")

    def test_fuzz_job_is_scheduled_and_keeps_crashers(self):
        jobs = self._jobs("fuzz")
        self.assertTrue(jobs, "no fuzz job in the references")
        for block, job in jobs:
            with self.subTest(block=block):
                self.assertEqual("github.event_name == 'schedule'", str(job.get("if", "")).strip(),
                                 f"{block}: fuzzing searches for minutes per target — schedule only")
                self.assertTrue(any(r.startswith("make fuzz") for r in self._runs(job)),
                                f"{block}: must delegate to `make fuzz`")
                uploads = [s for s in job.get("steps", []) if isinstance(s, dict)
                           and str(s.get("uses", "")).startswith("actions/upload-artifact@")]
                self.assertTrue(uploads, f"{block}: crashers must be uploaded, or the finding is lost")
                self.assertTrue(all(str(s.get("if", "")) == "failure()" for s in uploads),
                                f"{block}: upload the crashers when the job fails")


if __name__ == "__main__":
    unittest.main()
