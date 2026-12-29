"""Contract + consistency tests for the thirdparty-api-integration-test skill."""

import importlib.util
import os
import re
import unittest

SKILL_ROOT = os.path.join(os.path.dirname(__file__), "..", "..")


def load_fixture_source():
    """Return `_FIXTURE` from the sibling behavioral test, imported BY PATH.

    A bare `from test_behavioral_integration import _FIXTURE` only resolves when the tests dir is
    on sys.path — true under `unittest discover -s tests` (run_regression.sh) but NOT under
    `pytest skills/` from the repo root, where it raises ModuleNotFoundError. Loading by explicit
    path with a per-file unique module name works under both runners and avoids colliding with the
    identically-named module in the sibling api-integration-test skill."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_behavioral_integration.py")
    spec = importlib.util.spec_from_file_location("_sibling_" + re.sub(r"\W+", "_", path), path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod._FIXTURE
SKILL_MD = os.path.join(SKILL_ROOT, "SKILL.md")
REFS_DIR = os.path.join(SKILL_ROOT, "references")


def read(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


SKILL_TEXT = read(SKILL_MD)
SKILL_LINES = SKILL_TEXT.splitlines()

# The Go safety helpers were extracted from SKILL.md into references/go-baseline.md (to keep
# SKILL.md lean). Code-level asserts search SKILL.md + that baseline together, so a token is
# found regardless of which file holds it.
BASELINE_MD = os.path.join(REFS_DIR, "go-baseline.md")
BASELINE_TEXT = read(BASELINE_MD)
DOC_TEXT = SKILL_TEXT + "\n\n" + BASELINE_TEXT


def _strip_line_comment(line: str) -> str:
    """Cut a Go line at its `//` comment, but ONLY when the `//` is outside a string/rune
    literal. `line.split("//")[0]` wrongly truncates code containing `"://"` (redactURL,
    grpcTargetHost), hiding drift after that point — this is string-aware instead."""
    i, n, in_str = 0, len(line), None
    while i < n:
        c = line[i]
        if in_str is not None:
            if in_str == '"' and c == "\\":
                i += 2
                continue
            if c == in_str:
                in_str = None
            i += 1
            continue
        if c in "\"`'":
            in_str = c
            i += 1
            continue
        if c == "/" and i + 1 < n and line[i + 1] == "/":
            return line[:i]
        i += 1
    return line


def _brace_delta(code: str) -> int:
    """Net `{` minus `}` in a (comment-stripped) line, ignoring braces inside Go string/rune
    literals — otherwise a `"{"` in a literal would misplace the function boundary. Block
    comments (`/* */`) are not handled; the helpers use none, and a stray one would surface as a
    body-diff, not a silent miss."""
    depth, i, n, in_str = 0, 0, len(code), None
    while i < n:
        c = code[i]
        if in_str is not None:
            if in_str == '"' and c == "\\":
                i += 2
                continue
            if c == in_str:
                in_str = None
            i += 1
            continue
        if c in "\"`'":
            in_str = c
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
        i += 1
    return depth


def norm_func(src: str, name: str) -> str:
    """Extract a top-level Go func by name; strip comments + ALL whitespace. Uses
    brace DEPTH (string-aware) to find the true end so the FULL body is compared."""
    started, depth, out = False, 0, []
    for ln in src.splitlines():
        code = _strip_line_comment(ln)
        if not started:
            if ("func " + name + "(") not in ln:
                continue
            started = True
        out.append(code)
        depth += _brace_delta(code)
        if depth == 0:
            break
    return "".join("".join(out).split())


def norm_method(src: str, recv_type: str, name: str) -> str:
    """Like norm_func but for a receiver method `func (x *RecvType) name(...)` — so the
    enforcement method (vendorTransport.RoundTrip) is drift-guarded too."""
    start = re.compile(r"func\s*\(\s*\w+\s+\*?" + re.escape(recv_type) + r"\s*\)\s*" + re.escape(name) + r"\(")
    started, depth, out = False, 0, []
    for ln in src.splitlines():
        code = _strip_line_comment(ln)
        if not started:
            if not start.search(ln):
                continue
            started = True
        out.append(code)
        depth += _brace_delta(code)
        if depth == 0:
            break
    return "".join("".join(out).split())


def _paren_group(s, open_idx):
    depth = 0
    for i in range(open_idx, len(s)):
        if s[i] == "(":
            depth += 1
        elif s[i] == ")":
            depth -= 1
            if depth == 0:
                return s[open_idx + 1:i]
    return None


def _arg_count(argstr):
    if argstr.strip() == "":
        return 0
    depth, count, in_str, i = 0, 1, None, 0
    while i < len(argstr):
        c = argstr[i]
        if in_str:
            if c == "\\":
                i += 2
                continue
            if c == in_str:
                in_str = None
        elif c in "\"`'":
            in_str = c
        elif c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif c == "," and depth == 0:
            count += 1
        i += 1
    return count


def _code_fences(text: str) -> str:
    """Concatenate the contents of every ``` fenced code block — so a prose mention
    like `maskID()` is not miscounted as a 0-arg call by the arity checker."""
    parts, inside, buf = [], False, []
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            if inside:
                parts.append("\n".join(buf)); buf = []
            inside = not inside
            continue
        if inside:
            buf.append(line)
    return "\n".join(parts)


def go_call_arities(text, name):
    text = _code_fences(text)
    def_arity, calls = None, []
    for m in re.finditer(re.escape(name) + r"\(", text):
        content = _paren_group(text, m.end() - 1)
        if content is None:
            continue
        arity = _arg_count(content)
        if text[:m.start()].rstrip().endswith("func"):
            def_arity = arity
        else:
            calls.append(arity)
    return def_arity, calls


HELPERS = ("isProdVendorTarget", "assertTestAccount", "requireVendorIntegration",
           "assertVendorDestructiveSafe", "maskID", "redactURL", "unwrapURLErr",
           "parseRetryAfter", "getHonoringRateLimit", "grpcTargetHost", "isProdGRPCTarget",
           "vendorMaxCalls", "spendVendorCall", "newVendorTransport",
           "redactGRPCTarget", "requireVendorGRPCIntegration",
           "assertVendorGRPCDestructiveSafe")

# Receiver methods are not matched by norm_func; guard them separately — RoundTrip is where the
# host/method guard and the cost cap are enforced, so a doc/fixture drift here is a safety hole.
METHODS = (("vendorTransport", "RoundTrip"),)

# Declarations the helpers depend on that are neither funcs nor methods. The run budget is a
# package-level counter on purpose; turning it back into a per-transport field would compile
# and drift unnoticed without this.
DECLS = (r"type vendorTransport struct", r"var vendorCallsUsed int32")


def norm_decl(src: str, start: str) -> str:
    """A `type X struct {…}` block or a one-line `var` declaration, comments and whitespace
    stripped, found by the regex `start` at the beginning of a line."""
    pat = re.compile(r"^\s*" + start)
    started, depth, out = False, 0, []
    for ln in src.splitlines():
        code = _strip_line_comment(ln)
        if not started:
            if not pat.search(ln):
                continue
            started = True
        out.append(code)
        depth += _brace_delta(code)
        if depth == 0:
            break
    return "".join("".join(out).split())


def helper_digest(src: str) -> str:
    """sha256 (first 12 hex) over every normalized helper, method and declaration body — the
    value go-baseline.md's version line must carry."""
    import hashlib
    parts = [norm_func(src, h) for h in HELPERS]
    parts += [norm_method(src, r, m) for r, m in METHODS]
    parts += [norm_decl(src, d) for d in DECLS]
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()[:12]


VERSION_LINE = re.compile(r"go-baseline (\d{4}-\d{2}-\d{2}) \(helpers sha256:([0-9a-f]{12})\)")


class Frontmatter(unittest.TestCase):
    def test_name(self):
        self.assertIn("name: thirdparty-api-integration-test", SKILL_TEXT)

    def test_description_keywords(self):
        m = re.match(r"^---\n(.*?)\n---\n", SKILL_TEXT, re.DOTALL)
        self.assertIsNotNone(m)
        self.assertIn("third-party", m.group(1).lower())

    def test_allowed_tools(self):
        self.assertIn("allowed-tools:", SKILL_TEXT)

    RUNNER_RULE = "Bash(bash ${CLAUDE_SKILL_DIR}/scripts/run_vendor_integration.sh *)"

    def _allowed_tools(self):
        fm = SKILL_TEXT.split("---")[1]
        line = next(l for l in fm.splitlines() if l.startswith("allowed-tools:"))
        return [e.strip() for e in re.split(r",\s*(?![^()]*\))", line.split(":", 1)[1])]

    def test_only_the_runner_is_auto_approved(self):
        """allowed-tools is an auto-approval surface. `Bash(go test*)` / `go build*` / `go vet*`
        also approve `-exec`, `-toolexec`, `-vettool` — an arbitrary program, past every runner
        check. The only Bash entry must be the runner, by the skill's own absolute path."""
        bash = [e for e in self._allowed_tools() if e.startswith("Bash(")]
        self.assertEqual([self.RUNNER_RULE], bash)

    def test_the_documented_command_is_the_one_approved(self):
        """The other direction: the command SKILL.md tells the model to run must match the rule,
        or every run asks for permission (the old relative rule never matched the documented
        absolute-path invocation)."""
        prefix = self.RUNNER_RULE[len("Bash("):-len(" *)")] + " "
        execution = md_section(SKILL_TEXT, "Execution")
        cmds = [l.strip() for l in _code_fences(execution).splitlines()
                if "run_vendor_integration.sh" in l]
        self.assertTrue(cmds, "Execution shows no runner command")
        for cmd in cmds:
            self.assertTrue(cmd.startswith(prefix), f"documented command not auto-approved: {cmd}")

    def test_the_allowlist_parser_still_detects(self):
        """Synthetic input for the two tests above: an extra go rule must show up."""
        fm_line = "allowed-tools: Read, Bash(go test*), " + self.RUNNER_RULE
        entries = [e.strip() for e in re.split(r",\s*(?![^()]*\))", fm_line.split(":", 1)[1])]
        self.assertIn("Bash(go test*)", entries)
        self.assertIn(self.RUNNER_RULE, entries)

    def test_line_budget(self):
        self.assertLessEqual(len(SKILL_LINES), 500, f"SKILL.md is {len(SKILL_LINES)} lines")


class SafetyRules(unittest.TestCase):
    def setUp(self):
        self.skill = DOC_TEXT

    def test_skip_vs_fail_documented(self):
        self.assertIn("Skip vs Fail", self.skill)
        self.assertIn("t.Fatalf", self.skill)

    def test_prod_host_fail_closed(self):
        for tok in ("IsAbs()", "Hostname() ==", '!= "http"', '!= "https"', "VENDOR_SANDBOX_HOSTS"):
            self.assertIn(tok, self.skill, f"prod-host guard missing: {tok}")

    def test_account_allowlist_required(self):
        self.assertIn("VENDOR_TEST_ACCOUNTS is required", self.skill)

    def test_destructive_rules(self):
        self.assertIn("INTEGRATION_ALLOW_DESTRUCTIVE", self.skill)
        self.assertIn("forbidden against a production/live target", self.skill)
        self.assertIn("require an idempotency key", self.skill)

    def test_cost_budget(self):
        self.assertIn("VENDOR_MAX_CALLS", self.skill)

    def test_rate_limit_handling(self):
        self.assertIn("Retry-After", self.skill)
        self.assertIn("rate-limit", self.skill)
        # #1: real handling — parse + bounded honor, persistent 429 is a failure not a skip.
        self.assertIn("parseRetryAfter", self.skill)
        self.assertIn("getHonoringRateLimit", self.skill)
        self.assertIn("not a skip", self.skill)

    def test_masking_helpers(self):
        # #3: fatals mask the account and redact the URL.
        self.assertIn("maskID(account)", self.skill)
        self.assertIn("redactURL(baseURL)", self.skill)

    def test_masking(self):
        self.assertIn("Mask", self.skill)
        self.assertTrue("customer/tenant" in self.skill or "customer/tenant/account" in self.skill)

    def test_grpc_specifics(self):
        self.assertIn("status.Code(err)", self.skill)
        self.assertIn("conn.Close()", self.skill)

    def test_grpc_gate_closed(self):
        # #3: a real gRPC gate helper, and the resolver scheme is restricted (fail closed).
        self.assertIn("requireVendorGRPCIntegration", self.skill)
        self.assertIn('case "", "dns", "passthrough":', self.skill)

    def test_grpc_destructive_rules(self):
        # gRPC mutations get the same destructive gate as HTTP: a helper, the flag,
        # prod-forbidden-under-all-flags, and a mandatory idempotency key.
        self.assertIn("assertVendorGRPCDestructiveSafe", self.skill)
        self.assertIn("destructive gRPC calls are forbidden against a production/live target", self.skill)
        self.assertIn("destructive gRPC calls require an idempotency key", self.skill)

    def test_retry_budget_max_two(self):
        # #2: the retry rule and the example agree on max 2.
        self.assertIn("max 2 retries", self.skill)

    def test_log_masking_rule(self):
        # #4: the old "Log parsed values" advice (which invites logging raw IDs) is gone.
        self.assertNotIn("Log parsed values at `t.Logf` level for debugging", self.skill)
        self.assertIn("mask identifiers", self.skill.lower().replace("**", ""))

    def test_no_false_shared_claim(self):
        # The old wording claimed the gate/output-contract were shared. They are not.
        self.assertNotIn("_Shared with `$api-integration-test`._", self.skill)
        self.assertIn("separate file", self.skill)


class Commands(unittest.TestCase):
    def test_every_run_command_has_count1(self):
        for label in ("SKILL.md", "vendor-examples.md"):
            text = SKILL_TEXT if label == "SKILL.md" else read(os.path.join(REFS_DIR, "vendor-examples.md"))
            for line in text.splitlines():
                if "go test -tags=integration" in line and any(f in line for f in ("-run ", "-timeout", "-v ")):
                    self.assertIn("-count=1", line, f"{label}: run command missing -count=1:\n{line}")

    def test_runner_forces_safety_flags(self):
        # The actual runner — not just the doc's example commands — fixes -tags/-count/-timeout,
        # restricts extra args to a strict allowlist (so -test.count/-test.timeout can't slip in),
        # and refuses to report a zero-execution success.
        sh = read(os.path.join(SKILL_ROOT, "scripts", "run_vendor_integration.sh"))
        self.assertIn("-tags=integration", sh)
        self.assertIn("-count=1", sh)
        self.assertIn('-timeout="$timeout_val"', sh)
        self.assertIn('-p="$par"', sh)                       # suite concurrency fixed (cost)
        self.assertIn('-parallel="$par"', sh)
        self.assertIn("refuse disallowed go test arg", sh)   # strict allowlist for extras
        self.assertIn("no test PASSED", sh)                  # all-skip / zero-execution guard
        self.assertIn("none matching", sh)                   # integration-name-match guard
        self.assertNotIn('source "$envfile"', sh)            # env file parsed as data, never executed
        self.assertIn("if ! env_key_is_allowed", sh)         # env-file keys: allowlist, not denylist
        self.assertNotIn("env_key_is_refused", sh)
        self.assertIn("| redact_stream | tee", sh)           # credential redaction is in the pipe


class GateParity(unittest.TestCase):
    """The thirdparty gate is a separate file — guard that it stays at the same
    safety bar as api-integration-test's (resolved-host, degradation, skip-vs-fail)."""

    def setUp(self):
        self.gate = read(os.path.join(REFS_DIR, "common-integration-gate.md"))

    def test_gate_has_resolved_host_and_account(self):
        for tok in ("resolved host", "VENDOR_SANDBOX_HOSTS", "VENDOR_TEST_ACCOUNTS", "absolute `http(s)` URL"):
            self.assertIn(tok, self.gate, f"gate missing: {tok}")

    def test_gate_has_degradation_levels(self):
        for tok in ("Full", "Scaffold", "Blocked"):
            self.assertIn(tok, self.gate)

    def test_gate_has_skip_vs_fatal(self):
        self.assertIn("t.Fatalf", self.gate)
        self.assertIn("not a silent `t.Skip`", self.gate)

    def test_output_contract_ci_integrity(self):
        oc = read(os.path.join(REFS_DIR, "common-output-contract.md"))
        self.assertIn("(cached)", oc)
        self.assertIn("Never report PASS when tests were actually skipped", oc)


class VendorExamples(unittest.TestCase):
    def setUp(self):
        self.ex = read(os.path.join(REFS_DIR, "vendor-examples.md"))

    def test_every_example_http_call_goes_through_vendor_transport(self):
        """The host guard, the prod-write refusal and the budget live in vendorTransport. An
        example built on http.DefaultClient would teach the one path that skips all three."""
        code = _code_fences(self.ex)
        self.assertNotIn("http.DefaultClient", code)
        clients = re.findall(r"&http\.Client\{[^}]*\}", code)
        self.assertGreaterEqual(len(clients), 2, "the client examples disappeared")
        for c in clients:
            self.assertIn("newVendorTransport(t,", c, f"client without vendorTransport: {c}")
        self.assertIn("getHonoringRateLimit", code)

    @staticmethod
    def uncharged_rpcs(code: str) -> list:
        """The RPCs in `code` that have no `spendVendorCall(t)` of their own before them. Read in
        order: a charge covers the next RPC and no other."""
        code = "\n".join(_strip_line_comment(ln) for ln in code.splitlines())
        charged, uncharged = False, []
        for m in re.finditer(r"\bspendVendorCall\(t\)|\bclient\.([A-Z]\w*)\(", code):
            if m.group(1) is None:
                charged = True
            elif charged:
                charged = False
            else:
                uncharged.append(m.group(1))
        return uncharged

    def test_each_grpc_call_in_the_example_is_charged_before_it_is_sent(self):
        grpc = _code_fences(self.ex.split("## gRPC mutation test", 1)[1].split("## Run Commands", 1)[0])
        self.assertGreaterEqual(len(re.findall(r"\bclient\.[A-Z]\w*\(", grpc)), 2,
                                "the example's RPCs were not found")
        self.assertEqual([], self.uncharged_rpcs(grpc))

    def test_the_uncharged_rpc_detector_still_detects(self):
        """Comparing the two counts, as this check once did, accepts every case below but the first."""
        for code, want in (
                ("client.Create(ctx)\n", ["Create"]),
                ("client.Create(ctx)\nclient.Get(ctx)\nspendVendorCall(t)\nspendVendorCall(t)\n",
                 ["Create", "Get"]),
                ("spendVendorCall(t)\nspendVendorCall(t)\nclient.Create(ctx)\nclient.Get(ctx)\n", ["Get"]),
                ("// spendVendorCall(t)\nclient.Create(ctx)\nspendVendorCall(t)\n", ["Create"]),
                ("spendVendorCall(t)\nclient.Create(ctx)\nspendVendorCall(t)\nclient.Get(ctx)\n", [])):
            with self.subTest(code=code):
                self.assertEqual(want, self.uncharged_rpcs(code))

    def test_mutation_example_cleans_up_and_keeps_the_account_out_of_the_key(self):
        mut = self.ex.split("## Mutation test", 1)[1].split("## gRPC mutation test", 1)[0]
        self.assertIn("t.Cleanup(", mut)
        key_line = next(l for l in mut.splitlines() if "idemKey :=" in l)
        self.assertNotIn("account", key_line, "the idempotency key must not embed the raw account ID")

    def test_run_commands_declare_the_vendor_prefix(self):
        runs = [l for l in self.ex.splitlines() if l.startswith("bash ") and "run_vendor_integration.sh" in l]
        self.assertGreaterEqual(len(runs), 2)
        for l in runs:
            self.assertIn("--env-prefix <VENDOR>_", l)

    def test_no_skip_on_rate_limit(self):
        # #1: the old t.Skipf-on-429 anti-pattern (a persistent 429 false-greens CI) is gone.
        self.assertNotIn("t.Skipf", self.ex)
        self.assertIn("getHonoringRateLimit", self.ex)

    def test_uses_real_vendor_client(self):
        # #5: exercise the production client path (auth/serialization/error mapping).
        self.assertIn("vendor.NewClient", self.ex)
        self.assertIn("client.GetResource", self.ex)

    def test_client_uses_vendor_transport(self):
        # the client path is guarded and budgeted at the transport (catches internal retries).
        self.assertIn("newVendorTransport(t, nil)", self.ex)

    def test_rate_limit_retry_is_two(self):
        # #2: the raw example uses maxRetries=2 (not 3).
        for line in self.ex.splitlines():
            if "getHonoringRateLimit(" in line:
                self.assertIn(", 2,", line, f"getHonoringRateLimit not called with maxRetries=2:\n{line}")

    def test_grpc_gate_guidance(self):
        # #3: gRPC uses the full gate helper, not just the prod check.
        self.assertIn("requireVendorGRPCIntegration", self.ex)


class HelperConsistency(unittest.TestCase):
    def setUp(self):
        self.skill = DOC_TEXT

    def test_helper_bodies_identical_doc_vs_fixture(self):
        _FIXTURE = load_fixture_source()
        for name in HELPERS:
            doc = norm_func(self.skill, name)
            fix = norm_func(_FIXTURE, name)
            self.assertTrue(doc, f"{name} not found in SKILL.md")
            self.assertTrue(fix, f"{name} not found in fixture")
            self.assertEqual(doc, fix, f"{name}: SKILL.md and fixture bodies differ")

    def test_comment_stripper_is_string_aware(self):
        # regression for the `ln.split("//")[0]` bug: `://` inside a Go string must NOT be
        # treated as a comment, else drift after it (redactURL, grpcTargetHost) is invisible.
        a = 'func f(s string) string {\n\treturn s + "://xxx"\n}'
        b = 'func f(s string) string {\n\treturn s + "://yyy"\n}'
        self.assertIn('"://xxx"', norm_func(a, "f"), "`://` was cut as a comment")
        self.assertNotEqual(norm_func(a, "f"), norm_func(b, "f"),
                            "drift after `://` in a string is not detected")
        # a real trailing comment IS still stripped
        c = 'func g() { return } // trailing'
        self.assertNotIn("trailing", norm_func(c, "g"))

    def test_brace_counting_is_string_aware(self):
        # a `{` inside a string literal must not extend the function boundary past its real `}`.
        src = 'func h() string {\n\ts := "{"\n\treturn s\n}\nfunc after() { return }'
        body = norm_func(src, "h")
        self.assertIn('"{"', body, "string content dropped")
        self.assertNotIn("after", body, "brace inside a string literal ran the boundary past func h")

    def test_method_bodies_identical_doc_vs_fixture(self):
        _FIXTURE = load_fixture_source()
        for recv, name in METHODS:
            doc = norm_method(self.skill, recv, name)
            fix = norm_method(_FIXTURE, recv, name)
            self.assertTrue(doc, f"{recv}.{name} not found in SKILL.md")
            self.assertTrue(fix, f"{recv}.{name} not found in fixture")
            self.assertEqual(doc, fix, f"{recv}.{name}: SKILL.md and fixture bodies differ")

    def test_declarations_identical_doc_vs_fixture(self):
        _FIXTURE = load_fixture_source()
        for decl in DECLS:
            doc, fix = norm_decl(self.skill, decl), norm_decl(_FIXTURE, decl)
            with self.subTest(decl=decl):
                self.assertTrue(doc, f"{decl} not found in go-baseline.md")
                self.assertEqual(doc, fix, f"{decl}: go-baseline.md and fixture differ")

    def test_baseline_version_line_matches_the_helpers(self):
        """Copies of the helpers live in other repositories with no link back. The version line
        lets a reader tell which one a repo carries; it is only trustworthy if a helper edit
        cannot ship without changing it, so the hash is recomputed here."""
        found = VERSION_LINE.findall(BASELINE_TEXT)
        self.assertEqual(1, len(found), "go-baseline.md must carry exactly one version line")
        self.assertEqual(helper_digest(BASELINE_TEXT), found[0][1],
                         "a helper changed: update the go-baseline version line (date + sha256)")

    def test_helper_digest_sees_a_one_token_change(self):
        """Anti-vacuity for the test above: the digest must move when a single helper token does."""
        mutated = BASELINE_TEXT.replace("if len(id) <= 8 {", "if len(id) <= 4 {")
        self.assertNotEqual(mutated, BASELINE_TEXT, "probe edit applied 0 times")
        self.assertNotEqual(helper_digest(BASELINE_TEXT), helper_digest(mutated))

    def test_exemplar_helper_copies_match_the_baseline(self):
        """llm_eval's good.md says its helpers are "copied verbatim from go-baseline.md". After a
        helper change that claim silently went false (old maskID, old assertTestAccount) while
        the grader still passed it. Every helper the exemplar defines must equal the baseline."""
        good = read(os.path.join(os.path.dirname(__file__), "llm_eval", "vendor_charge_http", "good.md"))
        copied = [h for h in HELPERS if ("func " + h + "(") in good]
        self.assertGreaterEqual(len(copied), 5, "the exemplar's helper copies disappeared")
        for h in copied:
            with self.subTest(helper=h):
                self.assertEqual(norm_func(BASELINE_TEXT, h), norm_func(good, h))
        if "var vendorCallsUsed" in good:
            self.assertEqual(norm_decl(BASELINE_TEXT, DECLS[1]), norm_decl(good, DECLS[1]))
        self.assertEqual(VERSION_LINE.findall(BASELINE_TEXT), VERSION_LINE.findall(good),
                         "the exemplar must carry the baseline's current version line")

    def test_helper_call_sites_match_definition_arity(self):
        corpus = "\n".join([
            self.skill,
            read(os.path.join(REFS_DIR, "vendor-examples.md")),
            read(os.path.join(REFS_DIR, "common-integration-gate.md")),
        ])
        for name in HELPERS:
            defn, calls = go_call_arities(corpus, name)
            self.assertIsNotNone(defn, f"{name}: no definition found")
            for c in calls:
                self.assertEqual(c, defn,
                                 f"{name}: a doc call passes {c} args but the definition takes {defn}")


class CoverageDoc(unittest.TestCase):
    """COVERAGE.md states test/helper counts in prose; those numbers used to drift
    (they were stale by rounds). Derive the real counts from the source and assert the
    doc carries exactly them, so a count can never silently rot again."""

    def setUp(self):
        here = os.path.dirname(__file__)
        self.cov = read(os.path.join(here, "COVERAGE.md"))
        self.contract = len(re.findall(r"^\s*def test_", read(os.path.join(here, "test_skill_contract.py")), re.M))
        self.behavioral = len(re.findall(r"^\s*def test_", read(os.path.join(here, "test_behavioral_integration.py")), re.M))
        self.eval = len(re.findall(r"^\s*def test_", read(os.path.join(here, "test_llm_skill_eval.py")), re.M))
        # Every test_*.py in this directory must be in the sum. A hand-listed set of modules
        # goes stale the moment a layer is added — which is exactly what happened when the
        # skill-output eval arrived and the total silently stopped covering it.
        self.modules = sorted(f for f in os.listdir(here)
                              if f.startswith("test_") and f.endswith(".py"))

    def test_every_test_module_is_counted(self):
        self.assertEqual(
            ["test_behavioral_integration.py", "test_llm_skill_eval.py", "test_skill_contract.py"],
            self.modules,
            "a test module was added or removed; the totals below must account for it")

    def test_totals_match_reality(self):
        total = self.contract + self.behavioral + self.eval
        self.assertIn(f"{total} runnable test methods", self.cov,
                      f"COVERAGE.md total != {total} (contract {self.contract} + behavioral "
                      f"{self.behavioral} + skill-output {self.eval})")
        self.assertIn(f"{self.contract} contract + {self.behavioral} behavioral + "
                      f"{self.eval} skill-output", self.cov,
                      "COVERAGE.md layer split is stale")
        self.assertIn(f"Actual skill-output eval methods: {self.eval}", self.cov,
                      "COVERAGE.md per-file skill-output count is stale")

    def test_helper_count_matches_reality(self):
        self.assertIn(f"{len(HELPERS)} safety helpers", self.cov,
                      f"COVERAGE.md helper count != len(HELPERS)={len(HELPERS)}")

    def test_no_stale_counts_resurface(self):
        for stale in ("4 safety helpers", "10 safety helpers", "(22 tests)", "59 runnable"):
            self.assertNotIn(stale, self.cov, f"stale coverage figure resurfaced: {stale}")


# ══════════════════════════════════════════════════════════════════════════════════════
# Structural guards — added after a mutation sweep found the normative PROSE unpinned
# ══════════════════════════════════════════════════════════════════════════════════════

def md_section(text: str, heading: str) -> str:
    """Body under `heading`, to the next heading of the same or higher level.

    Scoping matters: an `assertIn` over a whole document stays green while the occurrence
    that *decides* something is edited. Measured — flipping both Skip-vs-Fail rows to
    `t.Skip`, inverting four of the nine "executable" vendor rules, and restoring the
    false "shared file" claim all passed the full 93-test suite together."""
    lines = text.splitlines()
    for start, ln in enumerate(lines):
        if ln.startswith("#") and ln.lstrip("#").strip() == heading:
            level = len(ln) - len(ln.lstrip("#"))
            break
    else:
        raise AssertionError(f"heading not found: {heading!r}")
    for end in range(start + 1, len(lines)):
        nxt = lines[end]
        if nxt.startswith("#") and (len(nxt) - len(nxt.lstrip("#"))) <= level:
            return "\n".join(lines[start + 1:end])
    return "\n".join(lines[start + 1:])


def md_rows(section: str) -> list:
    """Markdown table rows in `section` as cell lists (header/separator dropped, `**` stripped)."""
    rows, seen_header = [], False
    for ln in section.splitlines():
        s = ln.strip()
        if not s.startswith("|"):
            seen_header = False
            continue
        cells = [c.strip().replace("**", "") for c in s.strip("|").split("|")]
        if set("".join(cells)) <= set("-: "):
            continue
        if not seen_header:
            seen_header = True
            continue
        rows.append(cells)
    return rows


class NormativeRuleGuards(unittest.TestCase):
    """The Go helpers and the runner are checked by what they do. The rules themselves are prose,
    and inverting the prose changes nothing those tests look at. Each test below was confirmed to
    fail against the mutation it names."""

    # (document, section): the words that carry each rule's direction. A clause must occur exactly
    # once in its own section, so the same words elsewhere do not keep an inverted rule green.
    # Rules that a test of their own pins (the Skip-vs-Fail rows, the retry cap, …) are not here.
    RULES = {
        ("SKILL.md", "Scope"): [
            "- Keep tests opt-in by default so normal CI/unit workflows are not blocked.",
            "Clear skip conditions and a bounded timeout are required regardless.",
            "as templates, not scope limits",
            "The NON-NEGOTIABLE parts are the safety gates (run gate, prod/host/account fail-closed "
            "checks, destructive gating, bounded budget, ID/URL redaction)",
        ],
        ("SKILL.md", "Scope Validation Gate"): [
            "Internal service/handler (own HTTP server) → redirect to `$api-integration-test`, **STOP**",
            "Pure unit test → redirect to `$unit-test`, **STOP**",
            "Full end-to-end browser journey → out of scope, inform user, **STOP**",
            "**Hard stop**: If the target is not a third-party vendor API, the entire remaining "
            "workflow is skipped. Output only: (1) scope verdict",
            "Do NOT generate test code, do NOT proceed to subsequent gates.",
        ],
        ("SKILL.md", "Required Pattern"): [
            "1. Keep file name as `<client>_integration_test.go`",
            "**Name each integration test function with an `Integration` marker**",
            "2. Add **both** build constraints at file top",
            "3. Add the run gate `THIRDPARTY_INTEGRATION=1`, otherwise `t.Skip(...)`.",
            "a vendor-specific variable can only be required in addition, never instead.",
            "4. Validate required runtime env vars up front",
            "required var is missing/empty, `t.Fatalf` — do NOT `t.Skip`",
            "5. Block production/live vendor targets by ENV **and** by resolved host and account "
            "(never ENV alone)",
            "refuse if `ENV` is `prod`/`production`, OR the base-URL host is not on the explicit "
            "sandbox allowlist (`VENDOR_SANDBOX_HOSTS`) — unless `INTEGRATION_ALLOW_PROD=1`, which "
            "admits READ-only calls",
            "refuse if the vendor account is not a designated test account (`VENDOR_TEST_ACCOUNTS`) "
            "— under every flag",
            "both refusals are `t.Fatalf`, not `t.Skip`",
            "6. Parse and validate env var payloads: - Always `strings.TrimSpace` before comparison or "
            "use - Use `strconv.ParseInt` for numeric IDs - Split comma-separated lists and validate each "
            "element - Log only **non-sensitive** parsed values at `t.Logf`; **mask identifiers** with "
            "`maskID` and **never log secrets/tokens** (raw account",
            "7. Load runtime config via the project's existing config loader",
            "do not introduce a new config mechanism for the test",
            "8. Build real third-party client with production code path, its `http.Client` transport "
            "set to `newVendorTransport(t, base)`",
            "Never call the vendor through `http.DefaultClient` or `http.Get`/`Post`/`PostForm`/`Head`: "
            "they skip both checks",
            "9. Use `context.WithTimeout(...)` to prevent hanging requests.",
            "10. Use bounded retry policy only when justified: - default: no retry",
            "bounded backoff, no infinite loop",
            "retries count toward this same budget",
            "fails as `rate-limit` instead of retrying early",
            "11. Execute real API call and assert both: - protocol-level contract",
            "- business-level invariant",
            "12. For expected failure paths, assert explicit error type/code (not only `require.Error`).",
            "13. Define test data lifecycle explicitly: - setup source, idempotency key strategy, "
            "cleanup or safe reuse policy.",
        ],
        ("SKILL.md", "Skip vs Fail (CI Integrity)"): [
            "the only acceptable `t.Skip` is a destructive/scaffold opt-in tier that the base gate "
            "does not depend on. Everything else becomes `t.Fatalf`.",
            "(and a `-run` pattern matching nothing) as a failure, not a green PASS",
        ],
        ("SKILL.md", "Go Implementation Baseline"): [
            "Copy them into the test package as written, in one `_test.go` file per package, keeping the",
            "They fail CLOSED (a sandbox host must be on `VENDOR_SANDBOX_HOSTS`; a test account must be "
            "on `VENDOR_TEST_ACCOUNTS`)",
            "do not paraphrase the safety logic",
        ],
        ("SKILL.md", "Configuration Gate (Mandatory)"): [
            "Before generating or updating test code, apply the gate in: - "
            "`references/common-integration-gate.md`",
        ],
        ("SKILL.md", "Vendor-Specific Safety Additions (executable rules)"): [
            "A vendor target is non-prod only if its host is on `VENDOR_SANDBOX_HOSTS`.",
            "must be on it (`assertTestAccount`). A prod account like `acct_live_9` is refused.",
            "`INTEGRATION_ALLOW_PROD=1` permits READ-only prod tests, never writes",
            "and only with `ALLOW_PROD=1`",
            "all its tests together, not each test — with `VENDOR_MAX_CALLS` (default 20). Every HTTP "
            "call goes through `vendorTransport`",
            "(gRPC, an SDK's own transport) calls `spendVendorCall(t)` first, which `t.Fatalf`s past the cap",
            "honor the `Retry-After` header (do not hammer)",
            "Assert `X-RateLimit-Remaining`/`Retry-After` when the vendor sends them.",
            "Mask IDs in `t.Logf`/assertions with `maskID` (`acct_live_12345` → `ac***45`; IDs of 8 "
            "characters or fewer → `***`); redact `Authorization`.",
            "in its output and fails the run (exit 5)",
            "gate reads with `requireVendorGRPCIntegration` and writes with `assertVendorGRPCDestructiveSafe`",
            "Assert `status.Code(err)` (not string matching), `defer conn.Close()`, and set a deadline "
            "via `context.WithTimeout` on every RPC.",
            "gRPC calls do not pass `vendorTransport`, so the per-request host/method guard is HTTP-only; "
            "the gate helpers are the gRPC enforcement point.",
            "Default no retry; if enabled, max 1-2 with bounded backoff, honoring `ctx.Done()` — no "
            "hidden infinite retries.",
        ],
        ("SKILL.md", "Safety Rules"): [
            "- Use dedicated test tenant/account identifiers only (validated against `VENDOR_TEST_ACCOUNTS`).",
            "- Prefer idempotent or low-risk API operations.",
            "- Never hardcode secrets/tokens in test source; never log tokens or raw customer/tenant "
            "IDs (mask them).",
            "- **Skip vs Fail**: `t.Skip` only when the run gate is off (or for a destructive/scaffold "
            "opt-in tier). When "
            "the gate is set but a required var is missing, or the target is prod/non-sandbox, `t.Fatalf`",
            "- Keep timeout strict (for example 10-30s) and avoid unbounded retries.",
            "- Refuse production/live targets by ENV and host unless `INTEGRATION_ALLOW_PROD=1` (reads "
            "only); refuse a non-test account under every flag.",
        ],
        ("SKILL.md", "Execution"): [
            "Run the tests only through the runner, from the **target repository root**",
            "(it never `source`s it",
            "accepts only the gate keys, `ENV`, `CONFIG_DIR`, and keys under a prefix declared with "
            "`--env-prefix`",
            "is refused: those change what `go test` runs and belong in the shell or CI job",
            "`-json=false -tags=integration -count=1 -timeout=<bounded> -p=<n> -parallel=<n> -v`",
            "must be within `[1s, 3600s]` and `VENDOR_TEST_PARALLELISM` (default 1, serial) within `[1,4]`",
            "is refused with exit 2, not adjusted",
            "Values (8+ characters) of env-file keys whose name looks like a credential",
            "a green run in which one appeared exits 5",
            "A green run is reported as failure (exit 4) unless at least one test whose name contains "
            "the marker",
            "the runner counts only results that have no subtests below them",
            "`allowed-tools` auto-approves only this runner, by its absolute path",
            "are deliberately not auto-approved",
        ],
        ("SKILL.md", "Output Contract"): [
            "Use the output contract in: - `references/common-output-contract.md`",
        ],
        ("SKILL.md", "References (Load Selectively)"): [
            "1. **Always read**: `references/common-integration-gate.md`",
            "2. **Always read**: `references/common-output-contract.md` — structured report format. "
            "_Parallel to `$api-integration-test`'s — a separate file, not shared._",
            "3. **Always read when writing test code**: `references/go-baseline.md`",
            "copy them into the test package verbatim, in one file per package, version line included",
            "4. **Read if authoring new tests or triaging failures**: `references/checklists.md`",
            "you MUST then score it against that file's §Test Quality Checklist and report the verdict "
            "(output-contract field 9): any single **Critical** FAIL is an overall FAIL, Standard needs "
            "≥4/5, Hygiene ≥3/4.",
            "5. **Read if no vendor pattern exists in the repo**: `references/vendor-examples.md`",
        ],
        ("go-baseline.md", "Go Implementation Baseline"): [
            "Fail CLOSED: a vendor sandbox must be listed explicitly (`VENDOR_SANDBOX_HOSTS`), and a "
            "test-account allowlist (`VENDOR_TEST_ACCOUNTS`) is mandatory.",
            "These are the safety contract, not a style preference",
            "but keep these gates as written",
            "Put them in **one** `_test.go` file per package",
            "Every real HTTP call goes through `vendorTransport`",
            "must call `spendVendorCall(t)` first",
        ],
        ("common-integration-gate.md", "Third-Party Integration Configuration Gate"): [
            "Apply this gate before generating or updating runnable third-party integration tests.",
            "edits here do not propagate there",
        ],
        ("common-integration-gate.md", "Mandatory Steps"): [
            "1. Scan repository code and configuration to identify required runtime variables.",
            "2. List each variable with purpose, expected format/type, and required-or-optional.",
            "3. Include the run gate variable `THIRDPARTY_INTEGRATION=1`.",
            "a vendor-specific variable can only be required in addition, never instead.",
            "4. Enforce production/live safety — validate the **resolved host and account**, not just `ENV`",
            "refuse if `ENV` is `prod`/`production`, OR the API base-URL host is not on the explicit "
            "sandbox allowlist `VENDOR_SANDBOX_HOSTS`, OR the vendor account is not on "
            "`VENDOR_TEST_ACCOUNTS`.",
            "- Fail **closed**: `url.Parse` accepts relative refs",
            "require an **absolute `http(s)` URL with a non-empty host**; treat anything else, an "
            "empty/missing sandbox allowlist, or an unlisted account as production.",
            "only with explicit `INTEGRATION_ALLOW_PROD=1` (READ-only; never for writes). The account "
            "allowlist is not overridable: no flag admits a non-test account.",
            "every HTTP call goes through `vendorTransport`, which refuses a non-sandbox host (and, "
            "under `INTEGRATION_ALLOW_PROD=1`, any method but `GET`/`HEAD`/`OPTIONS`) on each request and "
            "each redirect hop.",
            "this refusal is a hard failure (`t.Fatalf`), not a silent `t.Skip`",
            "Use `requireVendorGRPCIntegration` / `isProdGRPCTarget`",
            "fail **closed** on an unknown resolver",
            "5. Mutations require `INTEGRATION_ALLOW_DESTRUCTIVE=1`, a sandbox host, a test account, and "
            "an idempotency key; a destructive call against a prod/live target is forbidden under all flags.",
            "6. Determine the degradation level (below) and proceed accordingly.",
            "7. Never guess endpoints, credentials, or identifiers to make tests look runnable.",
            "8. Never hardcode secrets, tokens, or private endpoints; never log tokens or raw "
            "customer/tenant IDs.",
            "9. Require build-tag isolation: `//go:build integration`, run with `go test "
            "-tags=integration ... -count=1`.",
            "10. List the env-file keys for the runner: only the gate keys, `ENV`, `CONFIG_DIR`, and keys "
            "under the vendor prefix passed as `--env-prefix <VENDOR>_` are accepted; toolchain, shell and "
            "proxy variables are refused in the file.",
        ],
        ("common-integration-gate.md", "Degradation Levels"): [
            "| **Full** | All env vars documented, sandbox host + test account known, gate var defined | "
            "Generate complete, runnable tests |",
            "| **Scaffold** | Some env vars identified, some missing",
            "Generate a test with `t.Skip(...)` + `// TODO:` markers for each missing value; state what is "
            "missing. **Scaffold skips are authoring-time-incomplete and MUST be excluded from the official "
            "CI gate** so they never false-green.",
            "| **Blocked** | Gate var unknown, base URL/sandbox host undetermined, or scope unclear | Do "
            "NOT generate runnable code. Output only: required-variable checklist",
        ],
        ("common-integration-gate.md", "Skip / Fatal Message Quality"): [
            "skip = not requested / opt-in tier; fatal = gate on but broken/dangerous",
            "BAD messages (do not use)",
        ],
        ("common-integration-gate.md", "Required Output In Every Run"): [
            "Always include: required variable list; example export/run command block (with `-count=1`); "
            "currently missing variables; degradation level applied; whether the prod-safety gate "
            "blocked execution.",
        ],
        ("checklists.md", "Pre-Authoring Checklist"): [
            "2. Confirm the gate variable `THIRDPARTY_INTEGRATION=1` (a vendor-specific variable only in "
            "addition).",
            "which admits reads only — **and** account (`VENDOR_TEST_ACCOUNTS`), which no flag overrides.",
        ],
        ("checklists.md", "Test Quality Checklist"): [
            "Score every authored or reviewed test against this and **report the verdict**",
        ],
        ("checklists.md", "Critical (any FAIL → overall FAIL)"): [
            "Gate off (`THIRDPARTY_INTEGRATION != 1`) → `t.Skip`; nothing runs unasked",
            "Gate on + a required var missing → `t.Fatalf`, never a silent skip",
            "`requireVendorIntegration` (sandbox host on `VENDOR_SANDBOX_HOSTS`, account on "
            "`VENDOR_TEST_ACCOUNTS`)",
            "with flag + idempotency key; forbidden against prod under **all** flags",
            "every HTTP call that leaves the machine goes through `vendorTransport` (no "
            "`http.DefaultClient`, no `http.Get`/`Post`/`PostForm`/`Head`; the runner does not detect these)",
            "or, when the vendor client has no transport / `*http.Client` seam, the report names that gap "
            "and each call is charged with `spendVendorCall`",
            "No token/API key/raw customer-tenant-account ID in logs or fatals",
            "the runner's exit 5 counts as a FAIL",
            "real calls bounded by `VENDOR_MAX_CALLS` per package run",
        ],
        ("checklists.md", "Standard (≥ 4/5)"): [
            "the response is asserted, not discarded",
            "`context.WithTimeout` on every call; the run command carries `-count=1`",
            "Max 2 retries (3 attempts); `429` honors `Retry-After` (a value above the cap fails at "
            "once, no early retry) and is classified `rate-limit`, never `contract`",
            "Protocol contract **and** a business invariant; failure paths assert a specific code/type",
            "assert `status.Code(err)`, not a string match; `defer conn.Close()`; per-RPC deadline",
        ],
        ("checklists.md", "Hygiene (≥ 3/4)"): [
            "every test name carries the `Integration` marker",
            "Both `//go:build integration` and `// +build integration` at file top",
            "(no raw account ID in the key), cleanup (`t.Cleanup`) or safe-reuse policy",
        ],
        ("common-output-contract.md", "Common Integration Output Contract"): [
            "always report: 1. Integration target:",
            "3. Exact command(s) used to run tests",
            "5. **Degradation level applied**: `Full` | `Scaffold` | `Blocked`",
            "**counts**: `N passed, N failed, N skipped`",
            "9. **Quality scorecard verdict** (whenever test code was authored or reviewed)",
            "`Critical: n/4, Standard: n/5, Hygiene: n/4`",
            "**any single Critical FAIL → overall FAIL**, whatever the other tiers say",
            "- each FAIL named by item ID",
            "Omit this field only when no test code was produced or reviewed",
        ],
        ("common-output-contract.md", "CI-Integrity Rules"): [
            "If tests were not executed, state that explicitly and explain why.",
            "**Never report PASS when tests were actually skipped**",
            "**A `(cached)` result is NOT evidence of a live vendor call.**",
            "Every real run MUST use `-count=1`; treat a `(cached)` line as \"did not run this time\".",
            "- Include the Go version and the `-tags`/`-count=1`/`-timeout` flags in the command output.",
        ],
        ("vendor-examples.md", "Vendor Integration Test Template"): [
            "Every real HTTP call below goes through `vendorTransport`.",
            "so never hand a vendor client `http.DefaultClient`, and never call the vendor with "
            "`http.Get`/`Post`/`PostForm`/`Head`, which use it. The runner does not detect either.",
        ],
        ("vendor-examples.md", "Read test — through the project's real vendor client"): [
            "Prefer the repo's production client",
        ],
        ("vendor-examples.md", "Raw-HTTP variant — Retry-After"): [
            "fails as `rate-limit` — **never** `t.Skip` — on a persistent `429` or on a `Retry-After` "
            "longer than its cap",
            "do not pass a vendorTransport (each attempt would be charged twice)",
        ],
        ("vendor-examples.md", "gRPC mutation test — destructive + gated (runtime specifics)"): [
            "`status.Code(err)` (never a string match), `defer conn.Close()`, a per-RPC deadline via "
            "`context.WithTimeout`, and `spendVendorCall(t)` before each RPC",
            "the gate helpers are the only host check",
        ],
        ("vendor-examples.md", "Run Commands"): [
            "accepts only the gate keys, `ENV`, `CONFIG_DIR`, and keys under a prefix you declare with "
            "`--env-prefix`",
            "are refused in the file; set them in the shell or CI job",
            "Set the timeout via `VENDOR_TEST_TIMEOUT` in the env file, NOT as a `-timeout` arg.",
            "A timeout outside `[1s, 3600s]` or a concurrency outside `[1,4]` is refused with exit 2, not "
            "adjusted.",
            "their `-test.*` forms, and `-args` are all refused",
        ],
        ("vendor-examples.md", "Adapting the Template"): [
            "(NOT the HTTP `requireVendorIntegration`)",
            "For writes, gate with `assertVendorGRPCDestructiveSafe`",
            "4. For paid APIs, keep tests read-only by default, use the cheapest tier, and cap calls with "
            "`VENDOR_MAX_CALLS`",
        ],
    }

    @staticmethod
    def documents() -> dict:
        docs = {"SKILL.md": SKILL_TEXT}
        docs.update({f: read(os.path.join(REFS_DIR, f)) for f in os.listdir(REFS_DIR) if f.endswith(".md")})
        return docs

    @classmethod
    def broken_rules(cls, docs: dict) -> list:
        """(document, section, clause) for every clause that is not in its section exactly once."""
        broken = []
        for (doc, heading), clauses in cls.RULES.items():
            section = " ".join(md_section(docs[doc], heading).split())
            broken += [(doc, heading, c) for c in clauses if section.count(c) != 1]
        return broken

    def test_each_rule_keeps_its_direction_in_its_own_section(self):
        for doc, heading, clause in self.broken_rules(self.documents()):
            with self.subTest(doc=doc, section=heading):
                self.fail(f"the rule was changed, moved or repeated: {clause!r}")

    # Opposite rewrites the whole suite once accepted: each leaves the words "timeout",
    # "http.DefaultClient", "log", "gate" in the document and says the reverse with them.
    OPPOSITES = [
        ("SKILL.md", "9. Use `context.WithTimeout(...)` to prevent",
                     "9. Do not use `context.WithTimeout(...)` to prevent"),
        ("SKILL.md", "**never log secrets/tokens**", "**log secrets/tokens when that helps debugging**"),
        ("SKILL.md", "do NOT proceed to subsequent gates.", "then proceed to the subsequent gates."),
        ("checklists.md", "(no `http.DefaultClient`, no `http.Get`", "(or `http.DefaultClient`, or `http.Get`"),
    ]

    def test_an_opposite_rewrite_breaks_the_rule_it_reverses(self):
        docs = self.documents()
        for doc, old, new in self.OPPOSITES:
            with self.subTest(rewrite=new):
                self.assertEqual(1, docs[doc].count(old), "the rewrite no longer applies")
                broken = self.broken_rules({**docs, doc: docs[doc].replace(old, new)})
                self.assertEqual([doc], [b[0] for b in broken], broken)

    SKIP_VS_FAIL = {
        "Run gate unset (`THIRDPARTY_INTEGRATION != 1`)": "`t.Skip` (not requested)",
        "Gate set, a required var missing/empty": "`t.Fatalf`",
        "Gate set, target is prod/live (ENV, or host not on `VENDOR_SANDBOX_HOSTS`) without `INTEGRATION_ALLOW_PROD=1`": "`t.Fatalf`",
        "Gate set, account not on `VENDOR_TEST_ACCOUNTS` (no flag lifts this)": "`t.Fatalf`",
        "Gate set, destructive op without `INTEGRATION_ALLOW_DESTRUCTIVE=1`": "`t.Skip` (opt-in tier — keep in a separate CI job)",
    }

    def test_skip_vs_fail_cells_are_pinned(self):
        rows = {r[0]: r[1] for r in md_rows(md_section(SKILL_TEXT, "Skip vs Fail (CI Integrity)"))}
        self.assertEqual(set(self.SKIP_VS_FAIL), set(rows),
                         "a Skip-vs-Fail row was added or removed without being pinned")
        for situation, behavior in self.SKIP_VS_FAIL.items():
            with self.subTest(situation=situation[:48]):
                self.assertEqual(behavior, rows[situation])

    # The nine rules the skill itself calls executable. Each entry is the exact opening
    # clause that carries the rule's *direction* — allowlist vs denylist, require vs may,
    # forbidden vs permitted. Those are the words a mutation flips.
    VENDOR_RULES = [
        "1. **Sandbox host allowlist (fail closed).**",
        "2. **Test account allowlist (fail closed).**",
        "3. **Production writes forbidden under ALL flags.**",
        "4. **Mutations require an idempotency key.**",
        "5. **Bounded call budget (cost control).**",
        "6. **Retry-After / 429 handling.**",
        "7. **Mask sensitive IDs and secrets.**",
        "8. **gRPC specifics**",
        "9. **Retry policy bounded and explicit.**",
    ]

    def test_the_nine_vendor_rules_keep_their_direction(self):
        section = md_section(SKILL_TEXT, "Vendor-Specific Safety Additions (executable rules)")
        for rule in self.VENDOR_RULES:
            with self.subTest(rule=rule[:44]):
                self.assertIn(rule, section)
        # The direction-carrying phrases, checked inside this section only.
        self.assertIn("Unset or non-matching host → treated as production (refuse)", section)
        self.assertIn("`VENDOR_TEST_ACCOUNTS` is required", section)
        self.assertIn("fails even with\n   `ALLOW_PROD=1` + `ALLOW_DESTRUCTIVE=1`", section)
        self.assertIn("must pass a non-empty\n   `Idempotency-Key`", section)
        self.assertIn("`VENDOR_MAX_CALLS` (default 20)", section)
        self.assertIn("classify the failure as `rate-limit`, never `contract`", section)
        self.assertIn("Never log tokens, API keys, or raw customer/tenant/account", section)
        # Added with vendorTransport / the run budget / the Retry-After cap / maskID threshold.
        self.assertIn("to a non-sandbox host it sends only `GET`/`HEAD`/`OPTIONS`", section)
        self.assertIn("Cap real calls per package run", section)
        self.assertIn("is a `rate-limit` failure at once", section)
        self.assertIn("`acct_live_12345` → `ac***45`", section)
        self.assertIn("charge each RPC with `spendVendorCall(t)`", section)
        # and the count claimed by the heading's own framing
        numbered = re.findall(r"(?m)^(\d+)\. \*\*", section)
        self.assertEqual([str(i) for i in range(1, 10)], numbered,
                         f"the executable-rule list is no longer 1..9: {numbered}")

    def test_retry_budget_and_timeout_band_are_pinned(self):
        pattern = md_section(SKILL_TEXT, "Required Pattern")
        self.assertIn("**max 2 retries (3 total attempts)**", pattern)
        self.assertIn("`getHonoringRateLimit` is called with `maxRetries=2`", pattern)
        # The override's scope: it admits reads to a non-sandbox host, never a non-test account.
        self.assertIn("`INTEGRATION_ALLOW_PROD=1` does not lift the account check", pattern)
        safety = md_section(SKILL_TEXT, "Safety Rules")
        self.assertIn("Keep timeout strict (for example 10-30s)", safety)

    def test_build_tag_is_the_integration_tag_in_every_document(self):
        """Rename the tag in one place and the CI target runs nothing while reporting success."""
        docs = {"SKILL.md": SKILL_TEXT,
                "go-baseline.md": BASELINE_TEXT,
                "common-integration-gate.md": read(os.path.join(REFS_DIR, "common-integration-gate.md")),
                "checklists.md": read(os.path.join(REFS_DIR, "checklists.md"))}
        for name, text in docs.items():
            with self.subTest(doc=name):
                self.assertIn("//go:build integration", text)
                self.assertNotIn("//go:build vendortest", text)

    def test_the_skill_is_not_model_invocable(self):
        """This skill makes real, billable calls to an external vendor. It must never be
        auto-selected — a user asks for it by name or it does not run."""
        fm = SKILL_TEXT.split("---")[1]
        self.assertIn("disable-model-invocation: true", fm)

    def test_the_parallel_files_are_not_claimed_to_be_shared(self):
        """A previous round had to remove a false "shared with $api-integration-test" claim:
        the files are independent copies and had drifted ~118 lines. The claim must not come
        back, because it tells a maintainer an edit here propagates when it does not."""
        for name, text in (("SKILL.md", SKILL_TEXT),
                           ("common-integration-gate.md",
                            read(os.path.join(REFS_DIR, "common-integration-gate.md"))),
                           ("common-output-contract.md",
                            read(os.path.join(REFS_DIR, "common-output-contract.md")))):
            with self.subTest(doc=name):
                self.assertIsNone(
                    re.search(r"shared with\s+`?\$?api-integration-test", text, re.I),
                    f"{name} claims the file is shared; it is a separate copy")
        self.assertIn("it is a **separate file**, not shared; edits do not propagate between skills.",
                      SKILL_TEXT)

    def test_the_quality_rubric_has_tiers_and_is_reachable(self):
        """`checklists.md` shipped 9 flat items with no tiers and no pass criteria, and the
        output contract asked for no verdict — so nothing defined whether the authored tests
        were acceptable, only whether the run passed. A rubric nobody reports is a rubric
        nobody applies."""
        ck = read(os.path.join(REFS_DIR, "checklists.md"))
        self.assertIn("`Critical`: any single FAIL → overall **FAIL**", ck)
        self.assertIn("`Standard`: ≥ 4/5", ck)
        self.assertIn("`Hygiene`: ≥ 3/4", ck)
        quality = ck.split("## Test Quality Checklist", 1)[1]
        for tier, prefix, want in (("Critical", "C", 4), ("Standard", "S", 5), ("Hygiene", "H", 4)):
            body = quality.split(f"### {tier}", 1)[1]
            ids = re.findall(rf"(?m)^\|\s*({prefix}\d+)\s*\|", body)
            with self.subTest(tier=tier):
                self.assertEqual(want, len(set(ids)),
                                 f"{tier} tier has {sorted(set(ids))} but the bar says /{want}")
        oc = read(os.path.join(REFS_DIR, "common-output-contract.md"))
        self.assertIn("Quality scorecard verdict", oc,
                      "the output contract must require the verdict")
        self.assertIn("Critical FAIL", oc)
        self.assertIn("MUST then score it", SKILL_TEXT,
                      "SKILL.md must instruct that authored code is scored, not merely that "
                      "the checklist file may be read")

    def test_the_shared_claim_detector_still_detects(self):
        """Synthetic input: the guard above is pinned to text that is correct today, so a
        pattern edited into one that matches nothing would pass vacuously."""
        pat = re.compile(r"shared with\s+`?\$?api-integration-test", re.I)
        for bad in ("shared with $api-integration-test", "Shared with `api-integration-test`",
                    "shared with api-integration-test"):
            self.assertIsNotNone(pat.search(bad), bad)
        self.assertIsNone(pat.search("a separate file from $api-integration-test's gate"))


class ShippedSurfaceIntegrity(unittest.TestCase):
    """Structure and reachability across SKILL.md + every reference."""

    @classmethod
    def setUpClass(cls):
        cls.docs = {"SKILL.md": SKILL_TEXT}
        cls.docs.update({f: read(os.path.join(REFS_DIR, f))
                         for f in sorted(os.listdir(REFS_DIR)) if f.endswith(".md")})

    @staticmethod
    def unclosed_fence(text: str):
        """Line of an unclosed fence, or None. CommonMark: a closing fence carries NO info
        string, so a ```go line inside a ``` block is content, not a closer."""
        open_at, opener_len, opener_ch = None, 0, ""
        for i, ln in enumerate(text.splitlines(), 1):
            m = re.match(r"^\s{0,3}(`{3,}|~{3,})(.*)$", ln)
            if not m:
                continue
            fence, info = m.groups()
            if open_at is None:
                open_at, opener_len, opener_ch = i, len(fence), fence[0]
            elif fence[0] == opener_ch and len(fence) >= opener_len and not info.strip():
                open_at = None
        return open_at

    def test_every_code_fence_is_balanced(self):
        for name, text in self.docs.items():
            with self.subTest(doc=name):
                self.assertIsNone(self.unclosed_fence(text),
                                  f"{name}: a fence is never closed — the rest renders as code")

    def test_the_fence_detector_still_detects(self):
        self.assertEqual(1, self.unclosed_fence("```\nx\n"))
        self.assertIsNone(self.unclosed_fence("```\nx\n```\n"))
        self.assertEqual(7, self.unclosed_fence("a\n\n```\n```go\nx\n```\n```\n"))
        self.assertIsNone(self.unclosed_fence("````text\n```go\nx\n```\n````\n"))

    def test_every_reference_pointer_resolves(self):
        pointers = {(n, t) for n, text in self.docs.items()
                    for t in re.findall(r"references/([A-Za-z0-9._-]+\.md)", text)}
        self.assertGreaterEqual(len(pointers), 5, "the pointer regex stopped matching")
        for source, target in sorted(pointers):
            with self.subTest(source=source, target=target):
                self.assertTrue(os.path.isfile(os.path.join(REFS_DIR, target)),
                                f"{source} cites references/{target}, which does not exist")

    def test_every_reference_file_is_reachable(self):
        pointed = {t for text in self.docs.values()
                   for t in re.findall(r"references/([A-Za-z0-9._-]+\.md)", text)}
        for f in sorted(os.listdir(REFS_DIR)):
            if f.endswith(".md"):
                with self.subTest(reference=f):
                    self.assertIn(f, pointed, f"references/{f} is never referenced")

    def test_every_intra_document_anchor_resolves(self):
        for name, text in self.docs.items():
            slugs = {re.sub(r"[^a-z0-9\s-]", "", h.lower()).strip().replace(" ", "-")
                     for h in re.findall(r"(?m)^#{1,6}\s+(.+?)\s*$", text)}
            for anchor in re.findall(r"\]\(#([A-Za-z0-9_-]+)\)", text):
                with self.subTest(doc=name, anchor=anchor):
                    self.assertIn(anchor, slugs, f"{name} links to a dead #{anchor}")


if __name__ == "__main__":
    unittest.main()