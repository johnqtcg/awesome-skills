"""Executable verification of the skill's GOOD security examples.

Why this file exists: a review found that `references/go-secure-coding.md` told reviewers to
set `xml.Decoder.MaxDepth`, a field that has never existed in any Go version. The advice was
unbuildable, and nothing caught it — the contract tests only assert that strings appear in
the documents, and the golden tests explicitly do not execute anything.

For a *security* skill, an unsafe or non-compiling GOOD example is the worst defect class:
readers copy it. So the documented patterns are mirrored as real code under
`examples/{go,node}/`, executed here, and pinned to the prose by drift checks:

  1. `examples/go`     — `go test ./...` proves the SSRF guard compiles and actually blocks
                         loopback/private/IMDS/IPv4-mapped targets, and pins every factual
                         claim in §Go XML (no MaxDepth field, no entity expansion, built-in
                         depth cap).
  2. `examples/node`   — proves `safeTokenEqual` never throws on attacker-chosen lengths and
                         that the raw-buffer misuse genuinely raises RangeError.
  3. `examples/python` — proves every row of §Python XML: no stdlib XXE, bounded substitution
                         does occur, a real amplification bomb is refused on Expat >= 2.4.0,
                         lxml's ordinary parsers are safe since 5.0.0, and `iterparse` /
                         `ETCompatXMLParser` are a live XXE below lxml 6.1.0 (CVE-2026-41066).
  4. `examples/golibs` — gorilla/sessions, golang-jwt v5 and chi, against the real modules:
                         session regeneration, required `exp`, routes outside an auth group.
  5. `examples/java`   — the SSRF guard, the JDK's XML defaults, and what an SSLContext
                         name does and does not set.
  6. Bound snippets    — a reference block tagged `<!-- bind: examples/... -->` must equal the
                         tagged region of tested source, so prose and code cannot drift apart.
  7. The secret sweep  — the one documented command, run as written against fixtures.
  8. Drift checks      — the docs must still teach what the probes prove, and must not
                         reintroduce the retired advice (`RETIRED_CLAIMS`).

Toolchain-dependent tests skip with their cause when go / node / a JDK / rg / lxml are absent.
"""

import importlib.util
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[2]
SKILL_MD = SKILL_DIR / "SKILL.md"
REFERENCES = SKILL_DIR / "references"
EXAMPLES = Path(__file__).resolve().parent / "examples"

GO = shutil.which("go")
NODE = shutil.which("node")


def _doc_text() -> str:
    parts = [SKILL_MD.read_text(encoding="utf-8")]
    parts += [p.read_text(encoding="utf-8") for p in sorted(REFERENCES.glob("*.md"))]
    return "\n".join(parts)


def _all_docs():
    return [SKILL_MD, *sorted(REFERENCES.glob("*.md"))]


def _go_text() -> str:
    """The Go reference as a review sees it: Gate B/D core plus the BAD/GOOD pattern file that was
    split out of it (go-patterns.md holds SSRF, path traversal, session, timing ...)."""
    return "\n".join((REFERENCES / n).read_text(encoding="utf-8")
                     for n in ("go-secure-coding.md", "go-patterns.md"))


# A line that names retired advice in order to warn against it is required documentation,
# not a violation. Only unqualified occurrences read as instructions.
_CAUTIONARY = re.compile(
    r"(?i)(never existed|does not exist|no field|no such field|There is no|"
    r"is not a file|not a package pattern|Never recommend|not look for|"
    r"ALSO BAD|^\s*//\s*BAD|fails to compile|errors with|undefined \(type)"
)


def _is_cautionary(line: str) -> bool:
    return bool(_CAUTIONARY.search(line))


def _go_env(cache: Path) -> dict:
    """Inherit the environment (TMPDIR matters — without it `go` tries /tmp, which is not
    writable under sandboxed runs) and drop only GOROOT, which breaks cross-toolchain builds."""
    import os

    env = dict(os.environ)
    env.pop("GOROOT", None)
    env["GOTOOLCHAIN"] = "local"
    env["GOFLAGS"] = "-count=1"
    env["GOCACHE"] = str(cache / "build")
    env["GOMODCACHE"] = str(cache / "mod")
    env["GOPATH"] = str(cache / "path")
    return env


@unittest.skipIf(GO is None, "go toolchain not installed")
class GoExampleTests(unittest.TestCase):
    """Compile and run the Go security examples."""

    def test_go_examples_pass(self) -> None:
        mod = EXAMPLES / "go"
        self.assertTrue((mod / "go.mod").is_file(), "examples/go must be a Go module")
        with tempfile.TemporaryDirectory() as cache:
            env = _go_env(Path(cache))
            try:
                proc = subprocess.run(
                    [GO, "test", "./..."], cwd=mod, env=env,
                    capture_output=True, text=True, timeout=300, errors="replace",
                )
            except subprocess.TimeoutExpired:
                self.skipTest("go test exceeded 300s in this environment")
            except OSError as exc:
                self.skipTest(f"cannot exec go: {exc}")
            stderr = proc.stderr or ""
            if proc.returncode != 0 and "cannot find" in stderr:
                self.skipTest(f"go cannot build here: {stderr[:200]}")
            # The path-containment example needs os.Root (Go 1.24+); on an older toolchain
            # that is an environment limitation, not a skill defect.
            if proc.returncode != 0 and ("requires go >= 1.24" in stderr
                                         or "OpenRoot" in stderr):
                self.skipTest("toolchain predates Go 1.24 (os.Root); skipping example run")
            self.assertEqual(
                0, proc.returncode,
                "documented Go security examples failed:\n"
                f"{proc.stdout[-4000:]}\n{proc.stderr[-2000:]}",
            )


@unittest.skipIf(NODE is None, "node not installed")
class NodeExampleTests(unittest.TestCase):
    """Run the Node security examples."""

    def test_node_examples_pass(self) -> None:
        script = EXAMPLES / "node" / "security_examples.test.js"
        self.assertTrue(script.is_file(), f"missing {script}")
        try:
            proc = subprocess.run(
                [NODE, str(script)], cwd=script.parent,
                capture_output=True, text=True, timeout=120, errors="replace",
            )
        except subprocess.TimeoutExpired:
            self.skipTest("node examples exceeded 120s")
        except OSError as exc:
            self.skipTest(f"cannot exec node: {exc}")
        self.assertEqual(
            0, proc.returncode,
            f"documented Node security examples failed:\n{proc.stdout[-4000:]}\n{proc.stderr[-2000:]}",
        )
        # A check the script could not run (no local listen, no openssl) must not read as a pass.
        skipped = re.findall(r"^  SKIP (.+)$", proc.stdout, re.M)
        if skipped:
            self.skipTest("every other Node check passed; did not run: " + "; ".join(skipped))


class PythonExampleTests(unittest.TestCase):
    """Execute the Python XML fact matrix.

    Added after a review found two version-gated claims in `lang-python.md § Python XML` written
    down as timeless facts: that stdlib entity expansion made amplification DoS "real" (Expat
    >= 2.4.0 refuses the bomb), and that lxml resolved external entities and fetched network DTDs
    by default (neither holds for the ordinary parsers since lxml 5.0.0). The matrix asserts each
    row against the running interpreter, branching on library version."""

    MATRIX = EXAMPLES / "python" / "xml_facts_test.py"

    def test_python_xml_facts_pass(self) -> None:
        self.assertTrue(self.MATRIX.is_file(), f"missing {self.MATRIX}")
        try:
            proc = subprocess.run(
                [sys.executable, str(self.MATRIX)], cwd=self.MATRIX.parent,
                capture_output=True, text=True, timeout=120, errors="replace",
            )
        except subprocess.TimeoutExpired:
            self.fail("XML fact matrix exceeded 120s — an entity bomb is expanding unbounded, "
                      "which is itself the finding lang-python.md claims cannot happen")
        self.assertEqual(
            0, proc.returncode,
            "the documented Python XML behaviour no longer matches this interpreter; "
            "re-measure before editing lang-python.md:\n"
            f"{proc.stdout[-3000:]}\n{proc.stderr[-3000:]}",
        )

    MATRIX_SSTI = EXAMPLES / "python" / "jinja_ssti_facts_test.py"

    def test_jinja_ssti_facts_pass_or_skip_loudly(self) -> None:
        """Execute `lang-python.md § SSTI`'s claims, or report that they did not run.

        Added after a review found the section's "GOOD" example labelled "sandboxed
        environment" while building a plain `Environment(autoescape=...)` with no loader.
        `autoescape` escapes output; it does not restrict attribute traversal, so that
        snippet was not an SSTI control and `get_template()` could not have worked at all.
        The matrix asserts both facts plus the `SandboxedEnvironment` behaviour against the
        installed Jinja.

        Jinja is optional here, so the matrix skips rather than fails without it — but a
        skip is surfaced, never folded into a pass."""
        self.assertTrue(self.MATRIX_SSTI.is_file(), f"missing {self.MATRIX_SSTI}")
        proc = subprocess.run(
            [sys.executable, str(self.MATRIX_SSTI)], cwd=self.MATRIX_SSTI.parent,
            capture_output=True, text=True, timeout=120, errors="replace")
        combined = proc.stdout + proc.stderr
        self.assertEqual(
            0, proc.returncode,
            "the documented Jinja SSTI behaviour no longer matches the installed Jinja; "
            f"re-measure before editing lang-python.md:\n{combined[-3000:]}")
        if importlib.util.find_spec("jinja2") is None:
            self.assertIn("skipped", combined.lower(),
                          "without jinja2 the SSTI rows must report as skipped, not as a "
                          f"silent pass:\n{combined[-2000:]}")
            self.skipTest("jinja2 not installed: § SSTI rows are documentation-verified "
                          "only in this environment (no package index reachable)")

    SECURITY_EXAMPLES = EXAMPLES / "python" / "security_examples_test.py"

    def test_python_security_examples_pass_or_skip_loudly(self) -> None:
        """Execute every block of `lang-python.md` bound to `security_examples.py`.

        Added after an evaluation found every factual error in lang-python.md in a block
        nothing executed — among them a password-hashing GOOD example that was an
        IndentationError, and an Expat check that printed `patched` for builds the same file
        says carry live CVEs. Stdlib halves always run; jinja2 / itsdangerous / passlib halves
        run where installed and otherwise skip — surfaced here, never folded into a pass."""
        self.assertTrue(self.SECURITY_EXAMPLES.is_file(), f"missing {self.SECURITY_EXAMPLES}")
        proc = subprocess.run(
            [sys.executable, str(self.SECURITY_EXAMPLES)], cwd=self.SECURITY_EXAMPLES.parent,
            capture_output=True, text=True, timeout=180, errors="replace")
        report = proc.stderr or ""
        self.assertEqual(
            0, proc.returncode,
            "a documented Python security example no longer behaves as lang-python.md says:\n"
            f"{proc.stdout[-2000:]}\n{report[-3000:]}")
        ran = re.search(r"(?m)^Ran (\d+) test", report)
        self.assertIsNotNone(ran, f"could not read the run summary:\n{report[-1500:]}")
        self.assertGreaterEqual(int(ran.group(1)), 18, "expected the full example set to run")
        skipped = [m.group(2) for m in re.finditer(r"(?m)\.\.\. skipped (['\"])(.*)\1$", report)]
        if skipped:
            self.skipTest("every executed Python example passed; did not run: "
                          + "; ".join(dict.fromkeys(skipped)))

    @unittest.skipIf(importlib.util.find_spec("lxml") is None,
                     "lxml not installed (optional): the lxml half of the XML matrix did not run")
    def test_lxml_layer_actually_ran(self) -> None:
        """Without lxml the CVE-2026-41066 rows are unverified. Surfaced as a skip so
        run_regression.sh reports the gap instead of counting a partial run as full coverage."""
        proc = subprocess.run(
            [sys.executable, "-m", "unittest", "-v", "xml_facts_test.LxmlFacts"],
            cwd=self.MATRIX.parent, capture_output=True, text=True, timeout=120, errors="replace",
        )
        self.assertEqual(0, proc.returncode, proc.stderr[-3000:])
        # Read unittest's structured summary rather than grepping the body: the test names and
        # docstrings themselves contain the word "skip".
        ran = re.search(r"(?m)^Ran (\d+) test", proc.stderr or "")
        self.assertIsNotNone(ran, f"could not read the lxml run summary:\n{proc.stderr[-1500:]}")
        self.assertGreaterEqual(int(ran.group(1)), 5, "expected the full lxml row set to run")
        self.assertNotRegex(
            proc.stderr or "", r"(?m)^OK \(skipped=[1-9]",
            "lxml rows skipped internally — the CVE-2026-41066 version gates are unverified",
        )


class RetiredAdviceTests(unittest.TestCase):
    """Guard against the specific wrong guidance that was removed. These run without any
    toolchain, so the regression is caught even in a bare environment."""

    def test_no_maxdepth_recommendation(self) -> None:
        """`xml.Decoder.MaxDepth` does not exist. It may only appear where the docs say so."""
        offenders = [
            f"{path.name}:{i}: {line.strip()}"
            for path in _all_docs()
            for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
            if "MaxDepth" in line and not _is_cautionary(line)
        ]
        self.assertFalse(
            offenders,
            "xml.Decoder.MaxDepth has never existed in any Go version; these lines read as "
            "advice to set it:\n" + "\n".join(offenders),
        )

    def test_no_binary_mode_with_package_pattern(self) -> None:
        """`govulncheck -mode=binary ./...` errors with `"./..." is not a file`."""
        offenders = [
            f"{path.name}:{i}: {line.strip()}"
            for path in _all_docs()
            for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
            if re.search(r"-mode=binary\s+(\./)?\.\.\.", line) and not _is_cautionary(line)
        ]
        self.assertFalse(
            offenders,
            "govulncheck binary mode takes a built artifact, not a package pattern:\n"
            + "\n".join(offenders),
        )

    def test_retired_advice_guards_are_not_vacuous(self) -> None:
        """Anti-vacuity: the cautionary allowance must not swallow a real instruction."""
        self.assertTrue(_is_cautionary("`-mode=binary ./...` errors with `not a file`"))
        self.assertTrue(_is_cautionary("no field or method MaxDepth"))
        # Bare instructions must still be caught.
        self.assertFalse(_is_cautionary("Set `d.MaxDepth = 100` on the decoder"))
        self.assertFalse(_is_cautionary("govulncheck -mode=binary ./..."))

    def test_no_lexical_only_path_guard_recommended(self) -> None:
        """`strings.HasPrefix(filepath.Clean(x), base)` without a trailing separator allows a
        sibling-directory escape (verified: /var/app + ../app-evil/secret passes). It may only
        appear where the docs mark it as broken."""
        offenders = []
        for path in _all_docs():
            lines = path.read_text(encoding="utf-8").splitlines()
            for i, line in enumerate(lines, 1):
                if not re.search(r"HasPrefix\(filepath\.Clean", line):
                    continue
                if _is_cautionary(line):
                    continue
                # The marker that makes it a counter-example sits on an earlier line of the
                # same code block, so look back to the nearest BAD/GOOD label.
                context = "\n".join(lines[max(0, i - 14):i])
                labels = re.findall(r"//\s*(ALSO BAD|STILL BAD|BAD|GOOD)", context)
                if labels and labels[-1] != "GOOD":
                    continue
                offenders.append(f"{path.name}:{i}: {line.strip()}")
        self.assertFalse(
            offenders,
            "a lexical prefix guard without a trailing separator is presented as the fix; "
            "recommend os.Root (Go 1.24+) instead:\n" + "\n".join(offenders),
        )

    def test_no_prose_prefix_check_recommended(self) -> None:
        """The earlier guard only matched the CODE form `HasPrefix(filepath.Clean(...))`, so the
        natural-language version of the same retired advice survived in
        scenario-checklists.md ("must verify result starts with `base` after filepath.Clean")."""
        prose = re.compile(
            r"(?i)(verify|check|ensure)[^.\n]{0,60}"
            r"(starts with|begins with|has(?:the)? ?prefix)[^.\n]{0,60}base"
            r"|(starts with|begins with)[^.\n]{0,30}`?base`?[^.\n]{0,40}filepath\.Clean"
        )
        offenders = []
        for path in _all_docs():
            for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if not prose.search(line):
                    continue
                if _is_cautionary(line) or re.search(r"(?i)is \*\*not\*\* the fix|not the fix|"
                                                     r"lexical|os\.Root", line):
                    continue
                offenders.append(f"{path.name}:{i}: {line.strip()}")
        self.assertFalse(
            offenders,
            "prose still recommends the retired prefix check as the path-traversal fix:\n"
            + "\n".join(offenders),
        )

    def test_prose_guard_is_not_vacuous(self) -> None:
        """Pin the exact sentence that was removed."""
        retired = ("- `filepath.Join(base, userInput)` does NOT prevent `../` traversal → must "
                   "verify result starts with `base` after `filepath.Clean`.")
        prose = re.compile(
            r"(?i)(verify|check|ensure)[^.\n]{0,60}"
            r"(starts with|begins with|has(?:the)? ?prefix)[^.\n]{0,60}base"
        )
        self.assertRegex(retired, prose,
                         "prose guard no longer detects the retired natural-language advice")

    def test_os_root_trailing_separator_caveat_documented(self) -> None:
        """os.Root alone is not sufficient: Open("<symlink>/") escapes (verified on go1.26.1).
        Recommending os.Root without the Clean pre-pass would ship a known bypass."""
        go_ref = _go_text()
        self.assertIn("GO-2026-4970", go_ref,
                      "the os.Root containment advisory must be named")
        self.assertRegex(go_ref, r"(?i)trailing[- ]separator",
                         "the escaping shape must be described")
        self.assertRegex(
            go_ref, r"filepath\.Clean[\s\S]{0,400}?(before|pre-pass)[\s\S]{0,200}?os\.Root"
                    r"|Clean the relative input before handing it to `os\.Root`",
            "the verified mitigation (Clean the relative input first) must be stated",
        )

    def test_os_root_advisory_lists_fixed_versions(self) -> None:
        """Reproducing on 1.26.1 is *within* the advisory's range — it confirms the advisory
        rather than showing the ranges are untrustworthy. Earlier wording implied the latter and
        omitted the fixed releases, which reads as "upgrading will not help"."""
        go_ref = _go_text()
        for fixed in ("1.25.12", "1.26.5", "1.27.0-rc.2"):
            self.assertIn(fixed, go_ref,
                          f"the fixed release {fixed} must be listed; upgrading is the fix")
        self.assertRegex(
            go_ref, r"(?i)Upgrad\w+ the toolchain is the primary fix|Upgrade the toolchain",
            "upgrading must be named as the primary fix, with Clean as defense in depth",
        )
        self.assertRegex(
            go_ref, r"(?i)defense in depth, not\s*\n?\s*a substitute|not\s+a substitute for upgrading",
            "the Clean pre-pass must be framed as defense in depth, not a replacement",
        )
        self.assertNotRegex(
            go_ref, r"(?i)do not assume a given release is\s*\n?\s*unaffected",
            "retired framing: it implied the advisory's ranges cannot be trusted",
        )

    def test_path_example_applies_the_mitigation(self) -> None:
        """The GOOD example itself must Clean before calling root.Open — otherwise the skill
        recommends the vulnerable shape in the code readers copy."""
        go_ref = _go_text()
        m = re.search(r"var uploadRoot \*os\.Root[\s\S]{0,900}?uploadRoot\.Open\(([^)]*)\)", go_ref)
        self.assertIsNotNone(m, "the os.Root ServeFile example is missing")
        self.assertNotIn("Query().Get", m.group(1),
                         "the example passes raw user input to root.Open; it must Clean first")
        self.assertIn("filepath.Clean", m.group(0),
                      "the example must Clean the relative input before root.Open")

    def test_path_containment_recommends_os_root(self) -> None:
        text = _doc_text()
        self.assertIn("os.OpenRoot", text,
                      "path-traversal guidance must recommend os.Root for file access")
        self.assertRegex(text, r"(?i)symlink",
                         "guidance must state that a lexical check cannot see symlinks")
        self.assertRegex(
            text, r"(?i)IsLocal[\s\S]{0,300}?lexical",
            "must note filepath.IsLocal is lexical-only and not sufficient for file access",
        )

    def test_xml_suppression_guidance_present(self) -> None:
        text = _doc_text()
        self.assertIn("XXE", text)
        self.assertRegex(
            text, r"(?is)encoding/xml.*(no|not).*(entit|DTD)",
            "docs must state that stdlib encoding/xml resolves no DTD entities, so XXE and "
            "billion-laughs are false positives against it",
        )


class DocProbeDriftTests(unittest.TestCase):
    """The probes prove specific controls. If the docs stop teaching them, the probes are
    guarding code nobody is told to write."""

    def test_docs_teach_connect_time_ip_check(self) -> None:
        text = _doc_text()
        self.assertIn("Dialer.Control", text,
                      "Go SSRF guidance must name Dialer.Control — a pre-dial LookupIP "
                      "leaves a DNS-rebinding window")
        self.assertRegex(text, r"(?i)rebinding")

    def test_docs_teach_redirect_refusal(self) -> None:
        text = _doc_text()
        self.assertIn("CheckRedirect", text)
        self.assertRegex(
            text, r"(?i)redirect.*(refus|disab|manual|never)",
            "SSRF guidance must require refusing or re-validating redirects; an allowlisted "
            "host can 302 to an internal address",
        )

    def test_docs_teach_ipv4_mapped_unmap(self) -> None:
        text = _doc_text()
        self.assertIn("::ffff:127.0.0.1", text,
                      "guidance must cover IPv4-mapped IPv6 smuggling")

    def test_docs_warn_timingsafeequal_throws(self) -> None:
        text = _doc_text()
        self.assertIn("timingSafeEqual", text)
        self.assertRegex(
            text, r"(?i)timingSafeEqual[\s\S]{0,400}?(throw|RangeError)",
            "Node guidance must state that timingSafeEqual throws on unequal byte length",
        )

    def test_probe_and_doc_share_the_guard_name(self) -> None:
        """Cheap rename-drift check between examples/go and the reference."""
        probe = (EXAMPLES / "go" / "ssrf.go").read_text(encoding="utf-8")
        self.assertIn("blockNonPublic", probe)
        self.assertIn(
            "blockNonPublic", _go_text(),
            "the reference and the executable probe must show the same guard",
        )


class CrossFileSemanticDriftTests(unittest.TestCase):
    """A Deep review loads SKILL.md *and* the deep references. If a reference still carries a
    rule the main file retired, the agent can silently revert to the old behaviour. Nothing
    caught that class before: SKILL.md was corrected while go-secure-coding.md kept
    "Any race: at least P2" and "missing nolint rationale is at least P3"."""

    # Absolute floors, stated without any attacker-reachability qualifier.
    # A severity floor is acceptable only when the same sentence names an attacker-reachability
    # condition. Vague escape hatches ("unless proven harmless") do not count — that phrasing is
    # what let the old rules read as absolute in practice.
    FLOOR_CLAIM = re.compile(r"(?i)\bat least `?P[0-3]`?")
    REACHABILITY = re.compile(
        r"(?i)\b(attacker|reachab|exploitab|observable|remotely|untrusted|"
        r"authenticated|rate-limit|drive[sn]?|trust boundary)\b"
    )

    @classmethod
    def FLOOR_search(cls, line: str):
        """True when the line asserts a floor without any reachability qualifier."""
        if not cls.FLOOR_CLAIM.search(line):
            return None
        if cls.REACHABILITY.search(line):
            return None
        return cls.FLOOR_CLAIM.search(line)

    # Keep the attribute name used by assertRegex-style checks below.
    FLOOR = property(lambda self: self.FLOOR_CLAIM)

    def test_no_unqualified_severity_floor_in_references(self) -> None:
        offenders = []
        for path in sorted(REFERENCES.glob("*.md")):
            # severity-calibration.md is the file that *explains* floors; exempt its prose.
            if path.name == "severity-calibration.md":
                continue
            for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if self.FLOOR_search(line):
                    offenders.append(f"{path.name}:{i}: {line.strip()}")
        self.assertFalse(
            offenders,
            "references assert an absolute severity floor with no reachability qualifier, "
            "contradicting SKILL.md's exploitability-first rule:\n" + "\n".join(offenders),
        )

    def test_references_defer_to_the_calibration_rule(self) -> None:
        """Where a reference does assign severity, it must point at the governing rule so a
        reader cannot treat the local number as final."""
        go_ref = _go_text()
        self.assertIn("severity-calibration.md", go_ref,
                      "the deep Go reference must defer to the severity governing rule")

    def test_calibration_governing_rule_exists(self) -> None:
        cal = (REFERENCES / "severity-calibration.md").read_text(encoding="utf-8")
        self.assertIn("Exploitability Outranks Any Severity Floor", cal)

    def test_drift_guard_is_not_vacuous(self) -> None:
        """Prove the regex still matches the exact lines that were removed, and does not fire
        on the qualified replacements that took their place."""
        for retired in (
            "Any race: at least `P2`. Race on auth/balance/permission state: `P1` (CWE-367).",
            "- Suppressed `//nolint:gosec` must have inline rationale; missing rationale is at least `P3`.",
            "- `==` or `bytes.Equal` on secrets is at least `P2`",
            "- Any missing or ambiguous pairing is at least `P2` unless proven harmless.",
        ):
            self.assertIsNotNone(
                self.FLOOR_search(retired),
                f"drift guard no longer detects a retired floor: {retired}",
            )

        for qualified in (
            "- `==` on secrets is at least `P2` when the comparison is remotely observable",
            "A leak is at least `P2` where an attacker can drive it repeatedly",
            "at least `P2` on an untrusted path, `P3` behind an authenticated one",
        ):
            self.assertIsNone(
                self.FLOOR_search(qualified),
                f"drift guard false-positives on a properly qualified rule: {qualified}",
            )


class UnifiedDomainNumberingTests(unittest.TestCase):
    """SKILL.md claims the 10 domains are stack-independent. That claim is only true if every
    language reference actually uses the same numbers and names — otherwise an agent reviewing
    Node has no idea what Domain 7 is. The language refs previously said "replace Go-specific
    Gate D domains" and listed 9/8/8 ad-hoc categories."""

    CANONICAL = {
        1: "Randomness Safety",
        2: "Injection & Data-Access Safety",
        3: "Sensitive Data Handling",
        4: "Secret / Config Management",
        5: "Transport Security",
        6: "Crypto Primitive Correctness",
        7: "Concurrency & Shared-State Safety",
        8: "Language-Specific Injection Sinks",
        9: "Static Scanner Posture",
        10: "Dependency Vulnerability Posture",
    }
    LANG_REFS = ("lang-nodejs.md", "lang-java.md", "lang-python.md")
    ALL_STACK_REFS = LANG_REFS + ("go-secure-coding.md",)

    def test_all_stack_refs_agree_on_domain_names(self) -> None:
        """Go is one instantiation of the canonical set, not the definition. If it drifts, the
        numbering is ambiguous again."""
        for ref in self.ALL_STACK_REFS:
            text = (REFERENCES / ref).read_text(encoding="utf-8")
            for num, name in self.CANONICAL.items():
                self.assertRegex(
                    text, rf"{num}\s*\|?\s*—?\s*{re.escape(name)}",
                    f"{ref}: Domain {num} is not named {name!r}",
                )

    def test_canonical_list_is_declared_once(self) -> None:
        policy = (REFERENCES / "authorization-and-policy.md").read_text(encoding="utf-8")
        for num, name in self.CANONICAL.items():
            self.assertRegex(
                policy, rf"\|\s*{num}\s*\|\s*\*\*{re.escape(name)}\*\*",
                f"canonical domain {num} ({name}) missing from authorization-and-policy.md §2",
            )

    def test_every_language_ref_covers_all_ten_domains(self) -> None:
        for ref in self.LANG_REFS:
            text = (REFERENCES / ref).read_text(encoding="utf-8")
            for num, name in self.CANONICAL.items():
                self.assertRegex(
                    text, rf"\|\s*{num}\s*\|\s*{re.escape(name)}\s*\|",
                    f"{ref}: Domain {num} ({name}) missing — an agent cannot map it",
                )

    def test_nothing_claims_to_replace_gate_d(self) -> None:
        """Checks EVERY doc, not just the language refs — reference-index.md carried this line
        long after the language files were fixed."""
        offenders = []
        for path in _all_docs():
            for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if re.search(r"(?i)replace Go-specific Gate D|replace .{0,20}Gate D domains", line):
                    offenders.append(f"{path.name}:{i}")
        self.assertFalse(
            offenders,
            "these say a stack reference *replaces* Gate D, contradicting the "
            f"unified-domain rule: {offenders}",
        )

    def test_language_refs_point_at_the_canonical_definition(self) -> None:
        for ref in self.LANG_REFS:
            text = (REFERENCES / ref).read_text(encoding="utf-8")
            self.assertIn("authorization-and-policy.md` §2", text,
                          f"{ref} must point at the canonical domain definition")

    def test_main_flow_prose_is_not_go_only(self) -> None:
        """The domain TABLE was made stack-independent while the 15-step prose still said
        "Go resource inventory scan", "Go secure-coding 10-domain coverage" and "each Go
        domain" — so an agent reading the process narrative would still treat Gate B/D as
        Go-only. Tables and prose must agree."""
        skill = SKILL_MD.read_text(encoding="utf-8")
        for stale in (
            "Go resource inventory scan",
            "Go secure-coding 10-domain coverage",
            "each Go domain",
            "Gate B: Go Resource Inventory",
            "Mandatory for Go)",
        ):
            self.assertNotIn(stale, skill,
                             f"main flow still Go-only: {stale!r}")

    def test_gate_b_covers_every_stack(self) -> None:
        skill = SKILL_MD.read_text(encoding="utf-8")
        self.assertRegex(skill, r"(?m)^#{2,4}\s*Gate B: Resource Inventory\s*\([^)]*every stack")
        for idiom in ("try-with-resources", "Python `with`", "finally"):
            self.assertIn(idiom, skill,
                          f"Gate B must name the non-Go release idiom: {idiom}")

    def test_go_domain_8_is_language_neutral(self) -> None:
        go_ref = (REFERENCES / "go-secure-coding.md").read_text(encoding="utf-8")
        self.assertIn("Domain 8 — Language-Specific Injection Sinks", go_ref)
        self.assertNotIn("Domain 8 — Go-Specific Injection Sinks", go_ref)

    def test_java_xml_states_xxe_applies(self) -> None:
        """Java's parsers resolve external entities unless explicitly hardened, so the Go
        exemption must not leak across."""
        text = (REFERENCES / "lang-java.md").read_text(encoding="utf-8")
        self.assertRegex(
            text, r"(?i)XXE (do(es)? )?appl(y|ies) to Java|(XXE|entity expansion)[\s\S]{0,120}?do apply",
            "lang-java.md must state that XXE applies here, unlike Go",
        )
        self.assertIn("disallow-doctype-decl", text,
                      "Java guidance must name the concrete hardening flag")

    def test_automation_commands_are_not_deprecated_spellings(self) -> None:
        """Automation commands rot with their ecosystems. Each entry here was verified against
        the tool, not recalled: npm 10.9.3 answers `npm audit --production` with
        `npm warn config production Use --omit=dev instead.`, and Safety 3.8.1's own quickstart
        documents `safety scan`. A skill that prints a deprecated command teaches it."""
        retired = {
            r"npm audit\s+--production(?!\s*\`?\s*is)": "npm audit --omit=dev",
            r"(?<!`)\bsafety check\b(?! is the legacy)": "safety scan",
        }
        for doc in _all_docs():
            text = doc.read_text(encoding="utf-8")
            for i, line in enumerate(text.splitlines(), 1):
                if _is_cautionary(line) or "deprecated" in line.lower():
                    continue  # a line warning against the old spelling is documentation
                for pattern, replacement in retired.items():
                    if re.search(pattern, line):
                        self.fail(f"{doc.name}:{i} prints a deprecated command; use "
                                  f"{replacement!r}:\n  {line.strip()}")

    def test_python_xml_is_split_by_attack_and_library(self) -> None:
        """A blanket "Python XXE applies" is a false-positive generator. Measured on CPython
        3.14 / Expat 2.7.1: an external SYSTEM entity yields `undefined entity` (no file read),
        while bounded internal substitution DOES occur. The guidance must distinguish them, and
        must separate stdlib from lxml."""
        text = (REFERENCES / "lang-python.md").read_text(encoding="utf-8")
        # Ban the CLAIM, not one phrasing of it. The first version of this guard forbade only
        # the exact retired sentence, so the same error survived in the Domain 8 summary row
        # as "XXE — use defusedxml, since stdlib parsers honour DTDs".
        claims = [
            r"(?i)XXE and entity expansion do apply to Python",
            r"(?i)stdlib[^.\n]{0,40}pars\w+[^.\n]{0,30}(honour|honor|process|resolve)[^.\n]{0,20}DTD",
            r"(?i)XXE[^.\n]{0,60}(because|since)[^.\n]{0,60}DTD",
        ]
        for pattern in claims:
            for i, line in enumerate(text.splitlines(), 1):
                if re.search(pattern, line) and not re.search(
                        r"(?i)not XXE|does NOT|is a false positive|no file read", line):
                    self.fail(
                        f"lang-python.md:{i} asserts stdlib parsers resolve DTD entities, which "
                        f"generates XXE false positives (verified: external entities yield "
                        f"`undefined entity`):\n  {line.strip()}"
                    )

    def test_python_xml_does_not_claim_amplification_dos_from_substitution(self) -> None:
        """Second error of the same class as the XXE over-claim, found by a later review.

        The section justified "amplification DoS is real" with a 3-level entity that expanded to
        1 000 characters. That sits INSIDE Expat's tolerated window (factor <= 100.0, enforced
        after 8 MiB of output), so it evidences substitution and nothing about DoS. Verified: a
        real billion-laughs and a quadratic blowup are both refused on Expat >= 2.4.0. Ban the
        inference, in any phrasing."""
        text = (REFERENCES / "lang-python.md").read_text(encoding="utf-8")
        for i, line in enumerate(text.splitlines(), 1):
            # "expansion is performed, so amplification DoS is real" and paraphrases: an
            # expansion-occurs premise used to conclude a live DoS, within one sentence.
            if re.search(r"(?i)expan\w+[^.\n]{0,60}(so|therefore|hence|means)[^.\n]{0,40}"
                         r"(DoS|amplification)[^.\n]{0,20}(is|are)[^.\n]{0,12}(real|live)", line):
                self.fail(f"lang-python.md:{i} infers a live amplification DoS from the fact "
                          f"that substitution occurs:\n  {line.strip()}")
            # A bare instruction to report expansion DoS, without the version gate.
            if re.search(r"(?i)\*\*Do\*\* report unbounded entity expansion", line):
                self.fail(f"lang-python.md:{i} instructs reporting expansion DoS unconditionally; "
                          f"Expat >= 2.4.0 refuses the bomb:\n  {line.strip()}")
        # And the corrected facts must be present, keyed to the version that decides them.
        self.assertRegex(text, r"(?i)amplification[\s\S]{0,400}?2\.4\.0",
                         "must state the Expat version gate for amplification limiting")
        self.assertIn("CVE-2026-41066", text,
                      "must carry the one exploitable Python XML default: lxml iterparse / "
                      "ETCompatXMLParser XXE below lxml 6.1.0")

    def test_python_xml_lxml_defaults_are_version_gated(self) -> None:
        """The section claimed lxml "resolves external entities and fetches network DTDs unless
        configured otherwise". Verified false on lxml 6.0.2: the default parser raises
        `Entity 'x' not defined`, and a network DTD is refused with `Attempt to load network
        entity`. The safe default landed in lxml 5.0.0."""
        text = (REFERENCES / "lang-python.md").read_text(encoding="utf-8")
        for i, line in enumerate(text.splitlines(), 1):
            if re.search(r"(?i)lxml[^.\n]{0,80}(resolves|fetch\w*)[^.\n]{0,60}"
                         r"(external entit|network DTD)", line) and not re.search(
                    r"(?i)not|\bno\b|false positive|until|unless given|below|resolve_entities=True",
                    line):
                self.fail(f"lang-python.md:{i} states lxml's retired default as current; the "
                          f"ordinary parsers have been safe since 5.0.0:\n  {line.strip()}")
        self.assertRegex(text, r"(?i)lxml[\s\S]{0,200}?5\.0\.0",
                         "must name the lxml version where the safe default landed")
        self.assertIn("no_network=True", text,
                      "must state that network DTD fetching is off by default")

    def test_python_xml_guard_catches_paraphrases(self) -> None:
        """Anti-vacuity: the semantic guard must catch the summary-row wording, not just the
        original sentence."""
        paraphrase = ("| 8 | Language-Specific Injection Sinks | ... XXE — use `defusedxml`, "
                      "since stdlib parsers honour DTDs; ...")
        self.assertRegex(
            paraphrase,
            r"(?i)stdlib[^.\n]{0,40}pars\w+[^.\n]{0,30}(honour|honor|process|resolve)[^.\n]{0,20}DTD",
            "semantic guard no longer detects the Domain 8 summary-row paraphrase",
        )
        # And it must not fire on the corrected wording. Kept in sync with the live Domain 8 row:
        # the earlier version of this literal still said "the live stdlib risk is
        # *entity-expansion DoS*", which the amplification-limit measurement retired.
        corrected = ("**XML** — use `defusedxml` for untrusted input, but on a current build "
                     "**neither** XXE file read **nor** expansion DoS reaches the stdlib "
                     "parsers, and lxml's exposure is version-gated per call site")
        self.assertNotRegex(
            corrected,
            r"(?i)stdlib[^.\n]{0,40}pars\w+[^.\n]{0,30}(honour|honor|process|resolve)[^.\n]{0,20}DTD",
            "semantic guard false-positives on the corrected wording",
        )

    def test_python_xml_version_boundaries_are_sourced_not_remembered(self) -> None:
        """The reference once claimed `< 2.4.x` as the risky Expat boundary with nothing behind
        it. The fix is not "state no boundary" — a version gate is exactly what makes the rule
        actionable — but "state it with its source and an executable check". So a boundary is
        required here, and so is the citation and the probe that back it."""
        text = (REFERENCES / "lang-python.md").read_text(encoding="utf-8")
        self.assertIn("docs.python.org/3/library/xml.html#xml-security", text)
        self.assertIn("libexpat/libexpat", text,
                      "the amplification-limit gate must cite libexpat's own changelog, not "
                      "a remembered version number")
        self.assertIn("expat.version_info", text,
                      "must give the command that reports the version under review")
        self.assertIn("e.LXML_VERSION", text,
                      "must give the command that reports the lxml version under review")
        self.assertIn("xml_facts_test.py", text,
                      "the table must point at the executable matrix that verifies it")
        # External-entity XXE must be marked as NOT applying to the stdlib default.
        self.assertRegex(
            text, r"(?i)external entity[\s\S]{0,200}?\*\*No\*\*|undefined entity",
            "must state that stdlib Expat does not resolve external entities",
        )
        # Bounded substitution must still be reported as happening — it is the true half of the
        # retired claim, and dropping it would swing the guidance to the opposite error.
        self.assertRegex(
            text, r"(?i)internal entity (substitution|expansion)[\s\S]{0,240}?\*\*Yes\*\*",
            "must state that bounded internal entity substitution DOES occur",
        )
        # ...and it must be separated from the DoS verdicts. There are TWO of those, with
        # different gates: entity amplification (capped since Expat 2.4.0) and allocation
        # amplification (CVE-2025-59375, only since 2.7.2). A single merged "amplification DoS"
        # row is what let the file mark a 2.7.1 build safe while it was still exposed.
        self.assertRegex(
            text, r"(?i)Entity amplification[^|]*\|[^|]*\*\*No\*\*",
            "the entity-amplification row must be stated separately and marked not-applying "
            "past the 2.4.0 gate",
        )
        self.assertRegex(
            text, r"(?i)Allocation amplification[^|]*\|[^|]*\*\*Yes\*\*",
            "the allocation-amplification row (CVE-2025-59375) must be stated separately and "
            "marked as applying below the 2.7.2 gate",
        )
        self.assertRegex(
            text, r"(?i)review rule is Expat\s*(>=|≥)\s*2\.7\.2",
            "the conservative rule a reviewer applies must be 2.7.2, matching the Python docs",
        )
        for cve in ("CVE-2025-59375", "CVE-2023-52426", "CVE-2024-28757"):
            self.assertIn(cve, text, f"the gate for {cve} must be named, not implied")
        self.assertRegex(text, r"(?i)expat", "must name Expat, since behaviour is version-dependent")
        self.assertIn("lxml", text, "must carve out lxml, whose gates differ from the stdlib's")
        self.assertIn("defusedxml", text)


class RunnerFailsClosedTests(unittest.TestCase):
    """The runner previously swallowed a quick_validate failure with `|| echo ... (non-blocking)`
    and still printed "passed" — false assurance from a security skill's own gate."""

    RUNNER = SKILL_DIR / "scripts" / "run_regression.sh"

    def test_validator_failure_is_not_swallowed(self) -> None:
        text = self.RUNNER.read_text(encoding="utf-8")
        self.assertNotRegex(
            text, r"quick_validate\.py.*\|\|",
            "validator failure must abort the run, not fall through to 'passed'",
        )
        self.assertNotIn("non-blocking", text)

    def test_runner_uses_strict_mode(self) -> None:
        self.assertIn("set -euo pipefail", self.RUNNER.read_text(encoding="utf-8"))

    def test_runner_invokes_example_tests(self) -> None:
        text = self.RUNNER.read_text(encoding="utf-8")
        self.assertIn("test_examples_executable.py", text)
        self.assertIn("test_forward_eval.py", text,
                      "the runner must execute the forward-eval layer")

    def test_runner_distinguishes_pass_from_pass_with_skips(self) -> None:
        """A bare "passed" after skipped checks is quieter false assurance. Verified behaviour:
        skips -> "PASS WITH SKIPS" (exit 0); STRICT=1 -> FAIL (exit 1); a validator *failure*
        aborts before any verdict is printed."""
        text = self.RUNNER.read_text(encoding="utf-8")
        self.assertIn("PASS WITH SKIPS", text)
        self.assertIn("PASS — all checks executed", text)
        self.assertIn("STRICT", text, "a strict mode must be available for CI")
        self.assertIn("gaps in verification, not evidence of correctness", text)

    def test_runner_accounts_for_the_skippable_layers(self) -> None:
        """Each layer that can silently vanish must be named in the skip accounting."""
        text = self.RUNNER.read_text(encoding="utf-8")
        for probe in ("skipped '", "import jsonschema", "SECURITY_REVIEW_EVAL_CMD",
                      "SKILL_CREATOR_VALIDATOR", "import yaml"):
            self.assertIn(probe, text,
                          f"runner must account for a possible skip of: {probe}")

    def test_runner_names_each_skip_cause_once(self) -> None:
        """The lxml and jinja2 gaps were reported twice: once as "executable examples: 2
        test(s) skipped" and again by a toolchain probe. Causes now come from the skip reasons
        themselves, de-duplicated, and no probe repeats them."""
        text = self.RUNNER.read_text(encoding="utf-8")
        self.assertIn("sort -u", text)
        for repeated in ('note_skip "lxml', 'note_skip "Jinja', 'note_skip "Go example',
                         'note_skip "Node example'):
            self.assertNotIn(repeated, text, f"a toolchain probe re-announces a skip: {repeated}")

    def test_runner_attributes_the_schema_skip_once(self) -> None:
        """Same defect as the live-eval double-report: the jsonschema gap was announced both by
        the per-suite skip count and by a separate toolchain probe."""
        text = self.RUNNER.read_text(encoding="utf-8")
        self.assertEqual(
            1, len(re.findall(r"note_skip \"jsonschema cross-check", text)),
            "the jsonschema gap must be reported exactly once",
        )

    def test_runner_counts_skips_structurally_not_by_grepping(self) -> None:
        """Grepping the whole log for "skipped|SKIP" matched this suite's own docstrings and
        invented a phantom skip on a fully green run. Parse unittest's summary line instead."""
        text = self.RUNNER.read_text(encoding="utf-8")
        self.assertNotRegex(
            text, r'grep -qE "skipped\|SKIP"',
            "skip detection must not grep the log body — test prose mentions 'skipped'",
        )
        self.assertRegex(
            text, r"skipped=\(\[0-9\]\+\)|skipped=",
            "runner must read unittest's structured `OK (skipped=N)` summary",
        )

    def test_runner_attributes_each_skip_once(self) -> None:
        """The live-eval gap was reported twice (per-suite count + env-var note)."""
        text = self.RUNNER.read_text(encoding="utf-8")
        self.assertIn("SECURITY_REVIEW_EVAL_CMD", text)
        self.assertEqual(
            1, len(re.findall(r"note_skip \"live model forward-eval", text)),
            "the live-eval skip must be reported exactly once",
        )

    def test_runner_uses_a_sandbox_safe_tempfile(self) -> None:
        """A bare `mktemp` resolves outside TMPDIR on macOS and fails under sandboxed runs."""
        text = self.RUNNER.read_text(encoding="utf-8")
        self.assertNotRegex(text, r"mktemp\s*\)", "use an explicit TMPDIR template with mktemp")
        self.assertIn("TMPDIR", text)


# Network failures that mean "third-party modules are not reachable here", which is an
# environment gap. A missing go.sum entry or a compile error is a defect and must fail.
_GO_NETWORK_GAP = re.compile(
    r"dial tcp|no such host|lookup disabled|i/o timeout|connection refused|proxyconnect|"
    r"403 Forbidden"
)


@unittest.skipIf(GO is None, "go toolchain not installed")
class GoLibraryExampleTests(unittest.TestCase):
    """Run examples/golibs (gorilla/sessions, golang-jwt v5, chi) against the real modules.

    The module cache is the user's own: an offline run needs the modules it already holds,
    and a fresh cache (as examples/go uses) would turn every offline run into a skip."""

    def test_golibs_examples_pass(self) -> None:
        import os

        mod = EXAMPLES / "golibs"
        self.assertTrue((mod / "go.sum").is_file(), "examples/golibs must commit its go.sum")
        env = dict(os.environ)
        env.pop("GOROOT", None)
        env.update(GOTOOLCHAIN="local", GOFLAGS="-count=1 -mod=readonly")
        with tempfile.TemporaryDirectory() as cache:
            env["GOCACHE"] = str(Path(cache) / "build")
            try:
                proc = subprocess.run(
                    [GO, "test", "./..."], cwd=mod, env=env,
                    capture_output=True, text=True, timeout=300, errors="replace",
                )
            except subprocess.TimeoutExpired:
                self.skipTest("go test (golibs) exceeded 300s in this environment")
        out = (proc.stdout or "") + (proc.stderr or "")
        if proc.returncode != 0 and _GO_NETWORK_GAP.search(out):
            self.skipTest("third-party Go modules not in the cache and not downloadable here: "
                          + out.strip().splitlines()[-1][:200])
        if proc.returncode != 0 and "requires go >=" in out:
            self.skipTest("toolchain older than examples/golibs/go.mod requires")
        self.assertEqual(0, proc.returncode,
                         f"third-party Go examples failed:\n{out[-4000:]}")


JAVAC = shutil.which("javac")
JAVA = shutil.which("java")


@unittest.skipIf(JAVAC is None or JAVA is None, "JDK not installed")
class JavaExampleTests(unittest.TestCase):
    """Compile and run examples/java: the SSRF guard, the JDK's XML parser defaults, and what
    `SSLContext.getInstance(name)` does and does not set. Java 8 source, so any JDK runs it."""

    def test_java_examples_pass(self) -> None:
        sources = [str(p) for p in sorted((EXAMPLES / "java").glob("*.java"))]
        self.assertTrue(sources, "examples/java has no sources")
        with tempfile.TemporaryDirectory() as out:
            comp = subprocess.run([JAVAC, "-d", out, *sources], capture_output=True, text=True,
                                  timeout=180, errors="replace")
            if comp.returncode != 0 and "Unable to locate a Java Runtime" in comp.stderr:
                self.skipTest("macOS java stub without a JDK")
            self.assertEqual(0, comp.returncode, f"javac failed:\n{comp.stderr[-3000:]}")
            # java.io.tmpdir: the default /var/folders location is not writable when sandboxed.
            run = subprocess.run([JAVA, f"-Djava.io.tmpdir={out}", "-cp", out, "JavaExamplesTest"],
                                 capture_output=True, text=True, timeout=180, errors="replace")
        self.assertEqual(0, run.returncode,
                         f"documented Java examples failed:\n{run.stdout[-4000:]}\n{run.stderr[-2000:]}")


# ---------------------------------------------------------------------------------------
# Bound snippets. A reference code block preceded by `<!-- bind: examples/<dir>/<file>#<name> -->`
# must be a verbatim copy of the region between `bind-begin: <name>` and `bind-end: <name>` in
# that file (tabs expanded to four spaces, trailing blanks ignored). Every wrong GOOD example
# found on 2026-12-06 sat in a block nobody executed; binding is what keeps the prose and the
# tested code from drifting apart again.
# ---------------------------------------------------------------------------------------

_BIND = re.compile(
    r"^<!-- bind: (?P<path>[^#\s]+)#(?P<name>[\w-]+) -->\n```[\w-]*\n(?P<body>.*?)\n```[ \t]*$",
    re.M | re.S,
)
_ANY_BIND_LINE = re.compile(r"^<!-- bind:.*$", re.M)
_REGION = re.compile(
    r"^[ \t]*(?://|#)\s*bind-begin:\s*(?P<name>[\w-]+)\s*\n(?P<body>.*?)"
    r"^[ \t]*(?://|#)\s*bind-end:\s*(?P=name)\s*$",
    re.M | re.S,
)
_TESTS_DIR = Path(__file__).resolve().parent


def _normalise(code: str) -> str:
    """Tabs → four spaces, trailing blanks dropped, common indentation removed: gofmt tabs and a
    class-nested Java method are quoted at top level with spaces. Nothing else is forgiven."""
    import textwrap

    expanded = "\n".join(line.expandtabs(4).rstrip() for line in code.strip("\n").split("\n"))
    return textwrap.dedent(expanded)


def _bindings() -> list:
    out = []
    for doc in _all_docs():
        text = doc.read_text(encoding="utf-8")
        for m in _BIND.finditer(text):
            line = text.count("\n", 0, m.start()) + 1
            out.append((doc.name, line, m.group("path"), m.group("name"), m.group("body")))
    return out


def _source_regions() -> dict:
    regions = {}
    for src in EXAMPLES.rglob("*"):
        if src.suffix not in {".go", ".js", ".java", ".py"} or not src.is_file():
            continue
        rel = src.relative_to(_TESTS_DIR).as_posix()
        for m in _REGION.finditer(src.read_text(encoding="utf-8")):
            regions[f"{rel}#{m.group('name')}"] = m.group("body")
    return regions


# The GOOD/BAD blocks that must stay bound. Deleting a marker would otherwise silently return
# a block to "illustrative" status, which is how the drift started.
REQUIRED_BINDINGS = {
    "go-secure-coding.md": {
        "examples/go/cleanup.go#deferred-cleanup",
        "examples/go/tlsconfig.go#tls-client-config",
    },
    "go-patterns.md": {
        "examples/go/ssrf.go#ssrf-good",
        "examples/go/redirect.go#open-redirect-good",
        "examples/go/redirect.go#open-redirect-also-bad",
        "examples/go/overflow.go#overflow-good",
        "examples/golibs/session.go#session-regenerate-good",
        "examples/golibs/jwt.go#jwt-good",
        "examples/golibs/routes.go#chi-routes-bad",
        "examples/golibs/routes.go#chi-routes-good",
        "examples/go/ssrf_bad.go#ssrf-bad",
        "examples/go/xss_text.go#xss-text-template-bad",
        "examples/go/xss.go#xss-html-template-good",
        "examples/go/xss.go#xss-trusted-html",
        "examples/go/cors.go#cors",
        "examples/go/headers.go#security-headers",
        "examples/go/timing.go#timing",
        "examples/go/bodylimit.go#body-limit",
        "examples/go/overflow.go#overflow-bad",
        "examples/go/pathtraversal.go#path-traversal",
        "examples/go/pathguard.go#os-root-clean",
        "examples/go/redirect.go#open-redirect-bad",
        "examples/golibs/jwt.go#jwt-bad",
        "examples/golibs/idor.go#idor",
        "examples/golibs/session.go#session-fixation-bad",
        "examples/golibs/ratelimit/ratelimit.go#rate-limit",
    },
    "lang-nodejs.md": {
        "examples/node/security_examples.js#ssrf-deny-list",
        "examples/node/security_examples.js#ssrf-strong",
        "examples/node/security_examples.js#prototype-pollution-bad",
        "examples/node/security_examples.js#prototype-pollution-good",
        "examples/node/security_examples.js#command-injection-bad",
        "examples/node/security_examples.js#command-injection-good",
        "examples/node/security_examples.js#ssrf-bad",
        "examples/node/security_examples.js#ssrf-allowlist-only",
        "examples/node/security_examples.js#ssrf-minimum",
        "examples/node/security_examples.js#tls-agent-bad",
        "examples/node/security_examples.js#tls-agent-good",
        "examples/node/security_examples.js#timing-safe-equal-also-bad",
        "examples/node/security_examples.js#token-compare-good",
    },
    "lang-python.md": {
        "examples/python/security_examples.py#sql-injection",
        "examples/python/security_examples.py#deserialization",
        "examples/python/security_examples.py#ssti-template-source",
        "examples/python/security_examples.py#ssti-sandbox",
        "examples/python/security_examples.py#tls-context",
        "examples/python/security_examples.py#password-hashing",
        "examples/python/security_examples.py#expat-fixes-check",
    },
    "lang-java.md": {
        "examples/java/SsrfGuard.java#java-ssrf-guard",
        "examples/java/TlsControl.java#java-tls-control",
        "examples/java/SsrfController.java#java-ssrf-handler",
        "examples/java/Deserialization.java#java-deserialization-bad",
        "examples/java/SqlInjection.java#java-sql-bad",
        "examples/java/SqlInjection.java#java-sql-good",
        "examples/java/PasswordHashing.java#java-password-bad",
    },
}


class BoundSnippetTests(unittest.TestCase):
    def test_every_bind_marker_is_followed_by_a_code_block(self) -> None:
        broken = []
        for doc in _all_docs():
            text = doc.read_text(encoding="utf-8")
            good = {m.start() for m in _BIND.finditer(text)}
            for m in _ANY_BIND_LINE.finditer(text):
                if m.start() not in good:
                    broken.append(f"{doc.name}:{text.count(chr(10), 0, m.start()) + 1}: {m.group(0)}")
        self.assertFalse(broken, "bind markers not directly followed by a fenced block:\n"
                         + "\n".join(broken))

    def test_bound_blocks_match_the_tested_code(self) -> None:
        import difflib

        regions = _source_regions()
        problems = []
        for doc, line, path, name, body in _bindings():
            key = f"{path}#{name}"
            if key not in regions:
                problems.append(f"{doc}:{line}: {key} — no such tagged region")
                continue
            want, got = _normalise(regions[key]), _normalise(body)
            if want != got:
                diff = "\n".join(difflib.unified_diff(
                    want.splitlines(), got.splitlines(), "tested code", "reference", lineterm=""))
                problems.append(f"{doc}:{line}: {key} differs from the tested code\n{diff}")
        self.assertFalse(problems, "\n\n".join(problems))

    def test_every_tagged_region_is_bound_exactly_once(self) -> None:
        counts = {key: 0 for key in _source_regions()}
        for _doc, _line, path, name, _body in _bindings():
            counts[f"{path}#{name}"] = counts.get(f"{path}#{name}", 0) + 1
        wrong = {k: n for k, n in counts.items() if n != 1}
        self.assertFalse(wrong, f"each tagged region must be quoted exactly once: {wrong}")

    def test_required_blocks_stay_bound(self) -> None:
        have: dict = {}
        for doc, _line, path, name, _body in _bindings():
            have.setdefault(doc, set()).add(f"{path}#{name}")
        missing = {doc: sorted(keys - have.get(doc, set()))
                   for doc, keys in REQUIRED_BINDINGS.items() if keys - have.get(doc, set())}
        self.assertFalse(missing, f"required bound blocks are missing: {missing}")

    def test_checker_detects_a_one_character_drift(self) -> None:
        """Anti-vacuity: the comparison must see a change as small as one character."""
        doc, _line, path, name, body = _bindings()[0]
        region = _source_regions()[f"{path}#{name}"]
        self.assertEqual(_normalise(region), _normalise(body))
        self.assertNotEqual(_normalise(region), _normalise(body.replace("return", "retrun", 1)))
        # Indentation style is the one thing deliberately ignored: gofmt tabs vs doc spaces,
        # and a uniform extra indent — but not a change of RELATIVE indentation.
        self.assertEqual(_normalise("\tx := 1"), _normalise("    x := 1"))
        self.assertEqual(_normalise("    a\n        b"), _normalise("a\n    b"))
        self.assertNotEqual(_normalise("a\n    b"), _normalise("a\nb"))

    def test_ssrf_verified_addresses_are_all_in_the_go_test(self) -> None:
        """The prose lists the addresses the guard was verified against; each must appear in
        ssrf_test.go, so the sentence cannot claim more than the test proves."""
        doc = _go_text()
        m = re.search(r"Verified \(`examples/go/ssrf_test\.go`\): this guard rejects(.*?)at connect time",
                      doc, re.S)
        self.assertIsNotNone(m, "the SSRF 'Verified (...)' sentence is missing")
        addrs = [a.strip("[]") for a in re.findall(r"`([^`]+)`", m.group(1))]
        self.assertGreaterEqual(len(addrs), 8)
        test_src = (EXAMPLES / "go" / "ssrf_test.go").read_text(encoding="utf-8")
        missing = [a for a in addrs if a not in test_src]
        self.assertFalse(missing, f"claimed as verified but not tested: {missing}")


# ---------------------------------------------------------------------------------------
# The secret sweep. One command, defined once in authorization-and-policy.md §7 and run here as
# written. The four per-stack copies it replaced disagreed, and the Go one matched only
# `-----BEGIN PRIVATE KEY-----`.
# ---------------------------------------------------------------------------------------


def _secret_sweep_command() -> str:
    text = (REFERENCES / "authorization-and-policy.md").read_text(encoding="utf-8")
    m = re.search(r"### Secret sweep — the only copy.*?```bash\n(?P<cmd>rg .*?\n  \.)\n```", text, re.S)
    if m is None:
        raise AssertionError("authorization-and-policy.md §7 has no canonical secret sweep block")
    return m.group("cmd")


def _sweep_patterns(cmd: str) -> list:
    import shlex

    args = shlex.split(cmd.replace("\\\n", " "))
    return [args[i + 1] for i, a in enumerate(args) if a == "-e"]


def _sweep_fixtures():
    """Assembled at run time: GitHub push protection rejects a push that contains a contiguous
    key-shaped literal, fake or not (GH013)."""
    pem = "-----BEGIN "
    positives = {
        "aws.txt": "id = " + "AK" + "IA" + "IOSFODNN7EXAMPLE",
        "rsa.pem": pem + "RSA PRIVATE KEY-----",
        "ec.pem": pem + "EC PRIVATE KEY-----",
        "dsa.pem": pem + "DSA PRIVATE KEY-----",
        "openssh.pem": pem + "OPENSSH PRIVATE KEY-----",
        "encrypted.pem": pem + "ENCRYPTED PRIVATE KEY-----",
        "pkcs8.pem": pem + "PRIVATE KEY-----",
        "github.txt": "t=" + "gh" + "p_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8",
        "github_pat.txt": "t=" + "github" + "_pat_" + "11ABCDEFG0123456789abcd_xyz",
        "slack.txt": "t=" + "xo" + "xb-" + "1234567890-abcdefghij",
        "google.txt": "k=" + "AI" + "za" + "SyA1234567890abcdefghijklmnopqrstuv",
        "stripe.txt": "k=" + "sk" + "_live_" + "51H8abcdefghijklmnopqrstuvwx",
        "assign.go": 'dbPassword := "hunter2pass"',
        "config.json": '{"api_key": "abcd1234efgh"}',
        "config.yml": 'secret: "s3cr3tvalue"',
        "app.env": "DB_PASSWORD=hunter2",
        "profile.sh": "export API_KEY=abcd1234",
    }
    negatives = {
        "getenv.go": 'password := os.Getenv("DB_PASSWORD")',
        "compose.yml": "password: ${DB_PASSWORD}",
        "public.pem": "-----BEGIN PUBLIC KEY-----",
        "cert.pem": "-----BEGIN CERTIFICATE-----",
        "header.go": 'token := r.Header.Get("Authorization")',
        "empty.json": '{"password": ""}',
        "placeholder.py": 'api_key = "<your-key>"',
        "ref.env": "PASSWORD=${PASSWORD}",
        "template.py": 'secret = "${SECRET}"',
        "short.go": 'pwd := "ab"',
    }
    return positives, negatives


class SecretSweepTests(unittest.TestCase):
    def test_patterns_find_every_positive_and_no_negative(self) -> None:
        """Python `re` evaluates the same `-e` patterns, so this runs where ripgrep does not."""
        patterns = [re.compile(p, re.M) for p in _sweep_patterns(_secret_sweep_command())]
        self.assertGreaterEqual(len(patterns), 8)
        positives, negatives = _sweep_fixtures()
        missed = [n for n, body in positives.items() if not any(p.search(body) for p in patterns)]
        noisy = [n for n, body in negatives.items() if any(p.search(body) for p in patterns)]
        self.assertFalse(missed, f"secret sweep misses: {missed}")
        self.assertFalse(noisy, f"secret sweep flags non-secrets: {noisy}")

    @unittest.skipIf(shutil.which("rg") is None, "ripgrep not installed")
    def test_documented_command_runs_as_written(self) -> None:
        positives, negatives = _sweep_fixtures()
        with tempfile.TemporaryDirectory() as tmp:
            for name, body in {**positives, **negatives}.items():
                Path(tmp, name).write_text(body + "\n", encoding="utf-8")
            proc = subprocess.run(["bash", "-c", _secret_sweep_command()], cwd=tmp,
                                  capture_output=True, text=True, timeout=60)
        self.assertIn(proc.returncode, (0, 1), f"rg failed: {proc.stderr}")
        hit = {re.match(r"(?:\./)?([^:]+):\d+:", line).group(1) for line in proc.stdout.splitlines()}
        self.assertEqual(set(positives), hit,
                         f"missed {sorted(set(positives) - hit)}, flagged {sorted(hit - set(positives))}")

    def test_fixtures_would_have_caught_the_old_pattern(self) -> None:
        """Anti-vacuity: the retired private-key pattern must fail these fixtures."""
        old = re.compile(r"-----BEGIN (RSA|EC|OPENSSH|PRIVATE) KEY-----")
        positives, _ = _sweep_fixtures()
        caught = {n for n in ("rsa.pem", "ec.pem", "openssh.pem") if old.search(positives[n])}
        self.assertEqual(set(), caught, "fixtures no longer distinguish the old pattern")

    def test_there_is_exactly_one_sweep(self) -> None:
        copies = [f"{d.name}:{i}" for d in _all_docs()
                  for i, line in enumerate(d.read_text(encoding="utf-8").splitlines(), 1)
                  if re.search(r"AKIA(\|ASIA\))?\[0-9A-Z\]\{16\}", line)]
        self.assertEqual(1, len(copies), f"secret sweep copies: {copies}")
        for name in ("lang-nodejs.md", "lang-java.md", "lang-python.md"):
            text = (REFERENCES / name).read_text(encoding="utf-8")
            self.assertRegex(text, r"Secret sweep: the canonical command in authorization-and-policy\.md §7",
                             f"{name} must point at the canonical sweep")


# Wrong statements removed on 2026-12-06. Each entry pairs the pattern with the exact text it
# replaced, so the guard is proven able to match what it is guarding against.
RETIRED_CLAIMS = [
    (r"Rollback missing when commit fails",
     "| `tx` | `*sql.Tx` | `Commit()` or `Rollback()` | Rollback missing when commit fails |",
     "a failed Commit releases the connection (examples/go/txcommit_test.go)"),
    (r"attacker can use alg=none",
     "// BAD: no algorithm restriction — attacker can use alg=none",
     "golang-jwt v5 rejects alg=none by default (examples/golibs)"),
    (r"Expiry enforced \(library default",
     "- Expiry enforced (library default or explicit)",
     "golang-jwt v5 treats exp as optional"),
    (r"nested 10000 deep",
     "    json.NewDecoder(r.Body).Decode(&root) // nested 10000 deep",
     "encoding/json caps nesting at 10000 levels (examples/go/jsondepth_test.go)"),
    (r"BAD: route registered before auth middleware",
     "// BAD: route registered before auth middleware",
     "chi panics on Use after a route; the silent shape is a route outside the group"),
    (r"Go 1\.23\+ strips",
     "| HTTP redirect following leaks auth header | P2 Medium | likely | Go 1.23+ strips cross-host auth header by default; verify Go version |",
     "stripping exists since Go 1.8; the gate is CVE-2024-45336 (1.22.11 / 1.23.5)"),
    (r"spotbugs:check -Dspotbugs\.plugins",
     "mvn spotbugs:check -Dspotbugs.plugins=com.h3xstream.findsecbugs:findsecbugs-plugin",
     "no such property: find-sec-bugs silently never runs"),
    (r"no\s*(?://\s*)?per-connect hook equivalent",
     "// lookups, so an attacker controlling DNS can still change the answer in between. Node has no\n"
     "// per-connect hook equivalent to Go's Dialer.Control.",
     "Node's net.connect / http.request accept a connect-time blockList"),
    (r"pollutes all objects",
     '  // body: {"__proto__": {"isAdmin": true}} → pollutes all objects',
     "lodash.merge stopped polluting in 4.17.5 / 4.17.11; version-gate the claim"),
    (r"share nothing but may race",
     "`worker_threads`/cluster share nothing but may race on external state",
     "worker_threads can share a SharedArrayBuffer"),
    (r"server\.ssl\.protocol` = TLSv1\.2 minimum",
     "| 5 | Transport Security | `server.ssl.protocol` = TLSv1.2 minimum; no",
     "server.ssl.protocol names the SSLContext algorithm, it is not a minimum"),
    (r"must disable DTDs \(`FEATURE_SECURE_PROCESSING`",
     "`DocumentBuilderFactory`/`SAXParserFactory` must disable DTDs (`FEATURE_SECURE_PROCESSING`, `disallow-doctype-decl`)",
     "FEATURE_SECURE_PROCESSING does not disable DTDs"),
    (r"\| Weak randomness \| CWE-330 \| V7 \|",
     "| Weak randomness | CWE-330 | V7 |",
     "ASVS 4.0.3 V7 is Error Handling and Logging; random values are under V6"),
    (r"(?m)^pip-audit\s*$",
     "pip-audit",
     "a bare pip-audit audits the environment it runs in, not the project"),
    (r"BEGIN \(RSA\|EC\|OPENSSH\|PRIVATE\) KEY",
     "-----BEGIN (RSA|EC|OPENSSH|PRIVATE) KEY-----",
     "matches only `BEGIN PRIVATE KEY`, not the RSA/EC/OpenSSH headers real tools write"),
]


class RetiredClaimTests(unittest.TestCase):
    def test_retired_claims_are_gone(self) -> None:
        text = _doc_text()
        found = [f"{why}: /{pat}/" for pat, _orig, why in RETIRED_CLAIMS if re.search(pat, text)]
        self.assertFalse(found, "wrong guidance is back:\n" + "\n".join(found))

    def test_each_retired_pattern_matches_the_text_it_replaced(self) -> None:
        dead = [pat for pat, orig, _why in RETIRED_CLAIMS if not re.search(pat, orig)]
        self.assertFalse(dead, f"these guards cannot match the text they guard against: {dead}")


if __name__ == "__main__":
    unittest.main()
