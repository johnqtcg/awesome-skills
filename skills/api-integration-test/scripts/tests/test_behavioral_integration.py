"""Behavioral tests for the api-integration-test skill.

Every other test in this suite is a keyword-presence check on the skill *docs*.
This file compiles a real Go integration-test fixture that implements the gate /
prod-safety / tenant / destructive / retry / timeout logic the skill prescribes,
then runs it under many env configurations and asserts the ACTUAL behavior:

  - run gate unset            → SKIPS (opt-in, not requested)
  - gate on + config missing  → FAILS (t.Fatalf), not a silent skip
  - gate on + prod ENV/HOST / bare host / off-allowlist host → FAILS (fail closed)
  - tenant: no TEST_TENANT_ALLOWLIST → FAILS; tenant off-list / missing → FAILS
  - destructive without the flag → SKIPS
  - destructive with the flag + valid non-prod host allowlist + test tenant → PASSES
  - destructive WITHOUT NONPROD_HOST_ALLOWLIST → FAILS (host fail-closed)
  - destructive WITHOUT a validated tenant → FAILS
  - destructive against prod, even with ALLOW_PROD=1 + ALLOW_DESTRUCTIVE=1 → FAILS
  - `-count=1` forces execution; a plain re-run prints `(cached)`
  - bounded retry hits the endpoint 3×; context timeout surfaces DeadlineExceeded

The three safety helpers (isProdTarget / assertTestTenant / assertDestructiveSafe)
are kept token-identical to the SKILL.md baseline; test_skill_contract.py compares
their normalized FULL bodies (brace-depth) so the doc and this fixture cannot drift.

Skips (never fails) only on environment limits: no `go`, no writable temp dir, or
a sandbox that denies binding a local socket. Drops inherited GOROOT.
"""

import os
import re
import shutil
import subprocess
import tempfile
import textwrap
import unittest

GO = shutil.which("go")

_GO_MOD = "module sut\n\ngo 1.22\n"

_FIXTURE = textwrap.dedent(
    """\
    //go:build integration

    package sut

    import (
    \t"context"
    \t"encoding/json"
    \t"errors"
    \t"net/http"
    \t"net/http/httptest"
    \t"net/url"
    \t"os"
    \t"strings"
    \t"sync/atomic"
    \t"testing"
    \t"time"
    )

    func isProdTarget(env, rawURL string) bool {
    \tif env == "prod" || env == "production" {
    \t\treturn true
    \t}
    \tu, err := url.Parse(rawURL)
    \tif err != nil || !u.IsAbs() || (u.Scheme != "http" && u.Scheme != "https") || u.Hostname() == "" {
    \t\treturn true
    \t}
    \thost := strings.ToLower(u.Hostname())
    \tif allow := strings.TrimSpace(os.Getenv("NONPROD_HOST_ALLOWLIST")); allow != "" {
    \t\tfor _, h := range strings.Split(allow, ",") {
    \t\t\tif host == strings.ToLower(strings.TrimSpace(h)) {
    \t\t\t\treturn false
    \t\t\t}
    \t\t}
    \t\treturn true
    \t}
    \tfor _, bad := range []string{"prod", "production", "live"} {
    \t\tif strings.Contains(host, bad) {
    \t\t\treturn true
    \t\t}
    \t}
    \treturn false
    }

    func assertTestTenant(t *testing.T, tenant string) {
    \tt.Helper()
    \tallow := strings.TrimSpace(os.Getenv("TEST_TENANT_ALLOWLIST"))
    \tif allow == "" {
    \t\tt.Fatalf("TEST_TENANT_ALLOWLIST is required: list the exact test tenant IDs permitted to run integration tests")
    \t}
    \tfor _, id := range strings.Split(allow, ",") {
    \t\tif tenant == strings.TrimSpace(id) {
    \t\t\treturn
    \t\t}
    \t}
    \tt.Fatalf("tenant %q not in TEST_TENANT_ALLOWLIST — refuse", tenant)
    }

    func assertDestructiveSafe(t *testing.T, env, baseURL, tenant string) {
    \tt.Helper()
    \tif os.Getenv("INTEGRATION_ALLOW_DESTRUCTIVE") != "1" {
    \t\tt.Skip("destructive: set INTEGRATION_ALLOW_DESTRUCTIVE=1 to run")
    \t}
    \tif strings.TrimSpace(os.Getenv("NONPROD_HOST_ALLOWLIST")) == "" {
    \t\tt.Fatalf("destructive operations require NONPROD_HOST_ALLOWLIST (explicit non-prod hosts) — refuse without it")
    \t}
    \tif isProdTarget(env, baseURL) {
    \t\tt.Fatalf("destructive operations are forbidden against a production target, even with INTEGRATION_ALLOW_PROD=1")
    \t}
    \tassertTestTenant(t, tenant)
    }

    func requireIntegration(t *testing.T, baseURL string) {
    \tt.Helper()
    \tif os.Getenv("INTERNAL_API_INTEGRATION") != "1" {
    \t\tt.Skip("set INTERNAL_API_INTEGRATION=1 to run")
    \t}
    \tif strings.TrimSpace(baseURL) == "" {
    \t\tt.Fatalf("integration enabled but base URL missing")
    \t}
    \tenv := strings.ToLower(strings.TrimSpace(os.Getenv("ENV")))
    \tif isProdTarget(env, baseURL) && os.Getenv("INTEGRATION_ALLOW_PROD") != "1" {
    \t\tt.Fatalf("refuse production target (env=%q url=%q)", env, baseURL)
    \t}
    }

    // requireIntegrationEnv is token-identical to references/internal-api-patterns.md
    // §Env Gate Helper (test_skill_contract.py compares the normalized bodies).
    func requireIntegrationEnv(t *testing.T) (env, baseURL string) {
    \tt.Helper()
    \tif os.Getenv("INTERNAL_API_INTEGRATION") != "1" {
    \t\tt.Skip("set INTERNAL_API_INTEGRATION=1 to run")
    \t}
    \tenv = strings.ToLower(strings.TrimSpace(os.Getenv("ENV")))
    \tbaseURL = strings.TrimSpace(os.Getenv("API_BASE_URL"))
    \ttenant := strings.TrimSpace(os.Getenv("TEST_TENANT_ID"))
    \tif env == "" || baseURL == "" || tenant == "" {
    \t\tt.Fatalf("integration enabled but config incomplete: need ENV, API_BASE_URL, TEST_TENANT_ID")
    \t}
    \tif isProdTarget(env, baseURL) && os.Getenv("INTEGRATION_ALLOW_PROD") != "1" {
    \t\tt.Fatalf("refuse production target (env=%q url=%q): set INTEGRATION_ALLOW_PROD=1 to override, or point at a non-prod endpoint", env, baseURL)
    \t}
    \tassertTestTenant(t, tenant)
    \treturn env, baseURL
    }

    // TestEnvHelper exercises requireIntegrationEnv alone: no call, so no socket.
    func TestEnvHelper_Integration(t *testing.T) {
    \t_, baseURL := requireIntegrationEnv(t)
    \tif baseURL == "" {
    \t\tt.Fatal("requireIntegrationEnv returned an empty base URL")
    \t}
    }

    func TestGate_Integration(t *testing.T) {
    \trequireIntegration(t, os.Getenv("API_BASE_URL"))
    \tif strings.TrimSpace(os.Getenv("TEST_USER_ID")) == "" {
    \t\tt.Fatalf("integration enabled but TEST_USER_ID missing")
    \t}
    \ttenant := strings.TrimSpace(os.Getenv("TEST_TENANT_ID"))
    \tif tenant == "" {
    \t\tt.Fatalf("integration enabled but TEST_TENANT_ID missing")
    \t}
    \tassertTestTenant(t, tenant)
    }

    func TestCacheProof_Integration(t *testing.T) {
    \tif os.Getenv("INTERNAL_API_INTEGRATION") != "1" {
    \t\tt.Skip("set INTERNAL_API_INTEGRATION=1 to run")
    \t}
    \tif 2+2 != 4 {
    \t\tt.Fatal("math broke")
    \t}
    }

    // TestDestructiveGate uses an env-provided target (no httptest server) so it can
    // exercise the destructive host/tenant gates without binding a socket.
    func TestDestructiveGate_Integration(t *testing.T) {
    \tbaseURL := strings.TrimSpace(os.Getenv("API_BASE_URL"))
    \trequireIntegration(t, baseURL)
    \tenv := strings.ToLower(strings.TrimSpace(os.Getenv("ENV")))
    \ttenant := strings.TrimSpace(os.Getenv("TEST_TENANT_ID"))
    \tassertDestructiveSafe(t, env, baseURL, tenant)
    }

    func TestContract_Integration(t *testing.T) {
    \tsrv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
    \t\tw.Header().Set("Content-Type", "application/json")
    \t\tw.WriteHeader(http.StatusOK)
    \t\t_, _ = w.Write([]byte(`{"id":"42"}`))
    \t}))
    \tdefer srv.Close()
    \trequireIntegration(t, srv.URL)

    \tctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
    \tdefer cancel()
    \treq, _ := http.NewRequestWithContext(ctx, http.MethodGet, srv.URL+"/users/42", nil)
    \tresp, err := http.DefaultClient.Do(req)
    \tif err != nil {
    \t\tt.Fatalf("request failed: %v", err)
    \t}
    \tdefer resp.Body.Close()
    \tif resp.StatusCode != http.StatusOK {
    \t\tt.Fatalf("status = %d, want 200", resp.StatusCode)
    \t}
    \tvar body struct {
    \t\tID string `json:"id"`
    \t}
    \tif err := json.NewDecoder(resp.Body).Decode(&body); err != nil {
    \t\tt.Fatalf("decode: %v", err)
    \t}
    \tif body.ID != "42" {
    \t\tt.Fatalf("id = %q, want 42", body.ID)
    \t}
    }

    func TestRetry_Integration(t *testing.T) {
    \tvar attempts int32
    \tsrv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
    \t\tif atomic.AddInt32(&attempts, 1) < 3 {
    \t\t\tw.WriteHeader(http.StatusServiceUnavailable)
    \t\t\treturn
    \t\t}
    \t\tw.WriteHeader(http.StatusOK)
    \t}))
    \tdefer srv.Close()
    \trequireIntegration(t, srv.URL)

    \tconst maxRetries = 2 // 1 initial + 2 retries = 3 attempts max
    \tctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
    \tdefer cancel()
    \tlastStatus := 0
    \tfor i := 0; i <= maxRetries; i++ {
    \t\treq, _ := http.NewRequestWithContext(ctx, http.MethodGet, srv.URL, nil)
    \t\tresp, err := http.DefaultClient.Do(req)
    \t\tif err != nil {
    \t\t\tt.Fatalf("attempt %d: %v", i, err)
    \t\t}
    \t\tlastStatus = resp.StatusCode
    \t\tresp.Body.Close()
    \t\tif resp.StatusCode < 500 {
    \t\t\tbreak
    \t\t}
    \t\tselect {
    \t\tcase <-ctx.Done():
    \t\t\tt.Fatalf("ctx cancelled mid-retry: %v", ctx.Err())
    \t\tcase <-time.After(10 * time.Millisecond):
    \t\t}
    \t}
    \tif lastStatus != http.StatusOK {
    \t\tt.Fatalf("final status = %d, want 200", lastStatus)
    \t}
    \tif got := atomic.LoadInt32(&attempts); got != 3 {
    \t\tt.Fatalf("attempts = %d, want 3 (bounded retry, 503 twice then 200)", got)
    \t}
    }

    func TestTimeout_Integration(t *testing.T) {
    \tsrv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
    \t\ttime.Sleep(200 * time.Millisecond)
    \t\tw.WriteHeader(http.StatusOK)
    \t}))
    \tdefer srv.Close()
    \trequireIntegration(t, srv.URL)

    \tctx, cancel := context.WithTimeout(context.Background(), 20*time.Millisecond)
    \tdefer cancel()
    \treq, _ := http.NewRequestWithContext(ctx, http.MethodGet, srv.URL, nil)
    \t_, err := http.DefaultClient.Do(req)
    \tif err == nil {
    \t\tt.Fatalf("expected a timeout error, got nil")
    \t}
    \tif !errors.Is(err, context.DeadlineExceeded) {
    \t\tt.Fatalf("expected context.DeadlineExceeded, got %v", err)
    \t}
    }

    func TestDestructive_Integration(t *testing.T) {
    \tsrv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
    \t\tif r.Method == http.MethodDelete {
    \t\t\tw.WriteHeader(http.StatusNoContent)
    \t\t\treturn
    \t\t}
    \t\tw.WriteHeader(http.StatusOK)
    \t}))
    \tdefer srv.Close()
    \trequireIntegration(t, srv.URL)
    \tenv := strings.ToLower(strings.TrimSpace(os.Getenv("ENV")))
    \ttenant := strings.TrimSpace(os.Getenv("TEST_TENANT_ID"))
    \tassertDestructiveSafe(t, env, srv.URL, tenant)
    \tctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
    \tdefer cancel()
    \treq, _ := http.NewRequestWithContext(ctx, http.MethodDelete, srv.URL+"/items/1", nil)
    \tresp, err := http.DefaultClient.Do(req)
    \tif err != nil {
    \t\tt.Fatalf("delete failed: %v", err)
    \t}
    \tdefer resp.Body.Close()
    \tif resp.StatusCode != http.StatusNoContent {
    \t\tt.Fatalf("status = %d, want 204", resp.StatusCode)
    \t}
    }
    """
)

_PREFLIGHT = {"go.mod": "module pf\n\ngo 1.22\n", "m.go": "package main\n\nfunc main() {}\n"}


def _go_env(root: str) -> dict:
    env = dict(os.environ)
    env.pop("GOROOT", None)  # let the go binary resolve its own; avoid a stale GOROOT
    env["GOTOOLCHAIN"] = "local"
    env["GOCACHE"] = os.path.join(root, ".gocache")
    env["GOMODCACHE"] = os.path.join(root, ".gomod")
    env["GOPATH"] = os.path.join(root, ".gopath")
    return env


@unittest.skipIf(GO is None, "go toolchain not installed")
class BehavioralIntegrationTests(unittest.TestCase):
    def _module(self, files: dict) -> str:
        try:
            root = tempfile.mkdtemp(prefix="aip-eval-")
        except OSError as exc:
            self.skipTest(f"cannot create temp dir: {exc}")
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        for name, content in files.items():
            path = os.path.join(root, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(content)
        return root

    def _preflight(self):
        root = self._module(dict(_PREFLIGHT))
        if self._run(root, {}, "build", tags=False).returncode != 0:
            self.skipTest("go cannot compile in this environment")

    def _run(self, root, env_extra, subcmd="test", test=None, tags=True, extra=()):
        args = [GO, subcmd]
        if tags:
            args.append("-tags=integration")
        if subcmd == "test":
            args += ["-v"]
            if test:
                args += ["-run", test]
            args += list(extra)
        args += ["./..."]
        env = _go_env(root)
        env.update(env_extra)
        try:
            return subprocess.run(args, cwd=root, env=env, capture_output=True,
                                  text=True, timeout=180)
        except OSError as exc:
            self.skipTest(f"cannot exec go: {exc}")

    def _fixture(self) -> str:
        return self._module({"go.mod": _GO_MOD, "integration_test.go": _FIXTURE})

    def _assert(self, res, kind, ctx=""):
        out = res.stdout + res.stderr
        if ("httptest: failed to listen" in out or "bind: operation not permitted" in out
                or "socket: operation not permitted" in out):
            self.skipTest(f"{ctx}: environment denies binding a local socket (sandbox)")
        if kind == "skip":
            self.assertEqual(res.returncode, 0, f"{ctx}: expected skip (rc0)\n{out}")
            self.assertIn("--- SKIP", out, f"{ctx}: expected SKIP marker\n{out}")
        elif kind == "fail":
            self.assertNotEqual(res.returncode, 0, f"{ctx}: expected FAIL (rc!=0)\n{out}")
            self.assertIn("--- FAIL", out, f"{ctx}: expected FAIL marker\n{out}")
        elif kind == "pass":
            self.assertEqual(res.returncode, 0, f"{ctx}: expected PASS (rc0)\n{out}")
            self.assertIn("--- PASS", out, f"{ctx}: expected PASS marker\n{out}")
        return out

    # a fully-valid non-prod env with an allowlisted test tenant (the PASS baseline)
    _VALID = {"INTERNAL_API_INTEGRATION": "1", "ENV": "dev", "TEST_USER_ID": "1",
              "TEST_TENANT_ID": "test-1", "TEST_TENANT_ALLOWLIST": "test-1,test-2",
              "API_BASE_URL": "http://127.0.0.1:8080"}
    # extra vars a destructive run needs on top of _VALID
    _DESTRUCTIVE = {"INTEGRATION_ALLOW_DESTRUCTIVE": "1", "NONPROD_HOST_ALLOWLIST": "127.0.0.1"}

    # ---- gate skip vs fail vs pass ----

    def test_gate_unset_skips(self):
        self._preflight()
        self._assert(self._run(self._fixture(), {}, test="TestGate_Integration"), "skip", "gate unset")

    def test_gate_on_missing_config_fails(self):
        self._preflight()
        env = {"INTERNAL_API_INTEGRATION": "1", "API_BASE_URL": ""}
        self._assert(self._run(self._fixture(), env, test="TestGate_Integration"), "fail", "no base URL")

    def test_gate_on_missing_userid_fails(self):
        self._preflight()
        env = dict(self._VALID); env["TEST_USER_ID"] = ""
        self._assert(self._run(self._fixture(), env, test="TestGate_Integration"), "fail", "no TEST_USER_ID")

    def test_prod_host_under_dev_env_fails(self):
        self._preflight()
        env = dict(self._VALID); env["API_BASE_URL"] = "https://api.production.internal"
        self._assert(self._run(self._fixture(), env, test="TestGate_Integration"), "fail", "prod host, ENV=dev")

    def test_bare_prod_host_no_scheme_fails(self):
        self._preflight()
        env = dict(self._VALID); env["API_BASE_URL"] = "api.production.internal"
        self._assert(self._run(self._fixture(), env, test="TestGate_Integration"), "fail", "bare prod host")

    def test_host_not_on_allowlist_fails(self):
        self._preflight()
        env = dict(self._VALID); env["NONPROD_HOST_ALLOWLIST"] = "localhost,test.svc"
        self._assert(self._run(self._fixture(), env, test="TestGate_Integration"), "fail", "host off allowlist")

    def test_prod_allowed_with_override_passes(self):
        self._preflight()
        env = dict(self._VALID)
        env["API_BASE_URL"] = "https://api.production.internal"
        env["INTEGRATION_ALLOW_PROD"] = "1"
        self._assert(self._run(self._fixture(), env, test="TestGate_Integration"), "pass", "prod read override")

    def test_valid_nonprod_passes(self):
        self._preflight()
        self._assert(self._run(self._fixture(), dict(self._VALID), test="TestGate_Integration"), "pass", "valid non-prod")

    # ---- tenant fail-closed (allowlist REQUIRED) ----

    def test_no_tenant_allowlist_fails(self):
        self._preflight()
        env = dict(self._VALID); env.pop("TEST_TENANT_ALLOWLIST")
        self._assert(self._run(self._fixture(), env, test="TestGate_Integration"), "fail", "no tenant allowlist")

    def test_tenant_off_allowlist_fails(self):
        self._preflight()
        env = dict(self._VALID); env["TEST_TENANT_ID"] = "acme-main"  # real prod-ish name, not on list
        self._assert(self._run(self._fixture(), env, test="TestGate_Integration"), "fail", "tenant off allowlist")

    def test_missing_tenant_fails(self):
        self._preflight()
        env = dict(self._VALID); env["TEST_TENANT_ID"] = ""
        self._assert(self._run(self._fixture(), env, test="TestGate_Integration"), "fail", "missing tenant")

    # ---- requireIntegrationEnv (the reference patterns' shared gate) ----

    def test_env_helper_gives_the_baseline_verdicts(self):
        """The reference patterns open with requireIntegrationEnv(t). It used to be called in
        four places and defined nowhere, so whether a pattern checked the prod host and the
        tenant depended on a helper the model had to invent."""
        self._preflight()
        root = self._fixture()
        no_tenant = dict(self._VALID); no_tenant["TEST_TENANT_ID"] = ""
        prod_host = dict(self._VALID); prod_host["API_BASE_URL"] = "https://api.production.internal"
        off_list = dict(self._VALID); off_list["TEST_TENANT_ID"] = "acme-main"
        prod_read = dict(prod_host); prod_read["INTEGRATION_ALLOW_PROD"] = "1"
        for name, env, kind in (
            ("gate unset", {}, "skip"),
            ("gate on, tenant missing", no_tenant, "fail"),
            ("prod host under ENV=dev", prod_host, "fail"),
            ("tenant off the allowlist", off_list, "fail"),
            ("prod read with override", prod_read, "pass"),
            ("valid non-prod", dict(self._VALID), "pass"),
        ):
            with self.subTest(name):
                self._assert(self._run(root, env, test="TestEnvHelper_Integration"), kind, name)

    # ---- destructive: opt-in, host-allowlist + tenant enforced, never on prod ----

    def test_destructive_without_flag_skips(self):
        self._preflight()
        env = {"INTERNAL_API_INTEGRATION": "1", "ENV": "dev"}
        self._assert(self._run(self._fixture(), env, test="TestDestructive_Integration"), "skip", "destructive no flag")

    def test_destructive_with_flag_passes(self):
        self._preflight()
        env = dict(self._VALID); env.update(self._DESTRUCTIVE)
        self._assert(self._run(self._fixture(), env, test="TestDestructive_Integration"), "pass", "destructive ok")

    def test_destructive_without_host_allowlist_fails(self):
        # #2: destructive requires an explicit NONPROD_HOST_ALLOWLIST (fail closed on host).
        self._preflight()
        env = dict(self._VALID)
        env["INTEGRATION_ALLOW_DESTRUCTIVE"] = "1"
        env["API_BASE_URL"] = "http://127.0.0.1:9"  # non-prod, but no NONPROD_HOST_ALLOWLIST
        self._assert(self._run(self._fixture(), env, test="TestDestructiveGate_Integration"), "fail", "destructive no host allowlist")

    def test_destructive_without_tenant_fails(self):
        # #1: destructive must confirm a validated test tenant.
        self._preflight()
        env = dict(self._VALID); env.update(self._DESTRUCTIVE)
        env["API_BASE_URL"] = "http://127.0.0.1:9"
        env.pop("TEST_TENANT_ALLOWLIST")
        self._assert(self._run(self._fixture(), env, test="TestDestructiveGate_Integration"), "fail", "destructive no tenant allowlist")

    def test_destructive_on_prod_forbidden_even_with_both_flags(self):
        # #2 invariant: destructive against prod fails even with ALLOW_PROD=1 +
        # ALLOW_DESTRUCTIVE=1 and a configured (non-matching) host allowlist.
        self._preflight()
        env = dict(self._VALID); env.update(self._DESTRUCTIVE)
        env["API_BASE_URL"] = "https://api.production.internal"
        env["INTEGRATION_ALLOW_PROD"] = "1"
        self._assert(self._run(self._fixture(), env, test="TestDestructiveGate_Integration"),
                     "fail", "destructive on prod with both flags")

    # ---- real HTTP behavior ----

    def test_contract_asserts_status_and_body(self):
        self._preflight()
        env = {"INTERNAL_API_INTEGRATION": "1", "ENV": "dev"}
        self._assert(self._run(self._fixture(), env, test="TestContract_Integration"), "pass", "contract")

    def test_bounded_retry_hits_endpoint_three_times(self):
        self._preflight()
        env = {"INTERNAL_API_INTEGRATION": "1", "ENV": "dev"}
        self._assert(self._run(self._fixture(), env, test="TestRetry_Integration"), "pass", "retry")

    def test_context_timeout_surfaces_deadline(self):
        self._preflight()
        env = {"INTERNAL_API_INTEGRATION": "1", "ENV": "dev"}
        self._assert(self._run(self._fixture(), env, test="TestTimeout_Integration"), "pass", "timeout")

    # ---- -count=1 cache proof ----

    def test_count1_defeats_test_cache(self):
        self._preflight()
        r = self._fixture()
        env = {"INTERNAL_API_INTEGRATION": "1"}
        first = self._run(r, env, test="TestCacheProof_Integration")
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        self.assertNotIn("(cached)", first.stdout, "first run must actually execute")
        second = self._run(r, env, test="TestCacheProof_Integration")
        self.assertIn("(cached)", second.stdout,
                      f"expected a cached result on identical re-run:\n{second.stdout}")
        forced = self._run(r, env, test="TestCacheProof_Integration", extra=["-count=1"])
        self.assertNotIn("(cached)", forced.stdout,
                         f"-count=1 must defeat the cache:\n{forced.stdout}")


_SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_RUNNER = os.path.join(_SKILL_ROOT, "scripts", "run_integration.sh")
_ADVANCED = os.path.join(_SKILL_ROOT, "references", "advanced-patterns.md")

# One Integration test whose outcome the env file picks, plus one plain test, so every
# runner verdict can be produced from real `go test` output rather than a stub.
_RUNNER_FIXTURE = textwrap.dedent(
    """\
    //go:build integration

    package rt

    import (
    \t"os"
    \t"testing"
    )

    func TestUser_Integration(t *testing.T) {
    \tif os.Getenv("INTERNAL_API_INTEGRATION") != "1" {
    \t\tt.Skip("INTERNAL_API_INTEGRATION != 1")
    \t}
    \tswitch os.Getenv("RT_MODE") {
    \tcase "skip":
    \t\tt.Skip("prerequisite tier not enabled")
    \tcase "fail":
    \t\tt.Fatal("contract mismatch")
    \t}
    }

    // Table tests whose cases skip unless RT_SUB=run. When every case skips, Go still
    // reports the PARENT as `--- PASS` — the shape a PASS-line grep mistakes for a run.
    func runCases(t *testing.T, names ...string) {
    \tif os.Getenv("INTERNAL_API_INTEGRATION") != "1" {
    \t\tt.Skip("INTERNAL_API_INTEGRATION != 1")
    \t}
    \tfor _, name := range names {
    \t\tt.Run(name, func(t *testing.T) {
    \t\t\tif os.Getenv("RT_SUB") != "run" {
    \t\t\t\tt.Skip("per-case prerequisite not set")
    \t\t\t}
    \t\t})
    \t}
    }

    func TestTable_Integration(t *testing.T) { runCases(t, "list", "get") }

    // Route names contain slashes themselves: TestRoutes_Integration/GET_/v1/users.
    func TestRoutes_Integration(t *testing.T) { runCases(t, "GET /v1/users", "GET /v1/orders") }

    func TestPlainHelper(t *testing.T) {}
    """
)

# A stand-in for "another program": prints a PASS line for the fixture's Integration test and
# exits 0 without running the test binary it was handed.
_FAKE_EXEC = "#!/bin/sh\necho '--- PASS: TestUser_Integration (0.00s)'\nexit 0\n"


class _RunnerFixture(unittest.TestCase):
    """A throwaway module with the runner fixture, and an env with no ambient gate vars."""

    def setUp(self) -> None:
        try:
            self.root = tempfile.mkdtemp(prefix="aip-runner-")
        except OSError as exc:
            self.skipTest(f"cannot create temp dir: {exc}")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        for name, content in {"go.mod": "module rt\n\ngo 1.22\n", "rt_test.go": _RUNNER_FIXTURE}.items():
            with open(os.path.join(self.root, name), "w", encoding="utf-8") as fh:
                fh.write(content)
        self.tmp = os.path.join(self.root, ".tmp")
        os.makedirs(self.tmp)
        self.env = _go_env(self.root)
        self.env.update({"TMPDIR": self.tmp, "GOFLAGS": "-mod=mod", "GOPROXY": "off"})
        # The verdict must come from the env file / recipe, never from the operator's shell.
        for key in list(self.env):
            if key.startswith(("INTERNAL_API_", "INTEGRATION_")) or key in ("RT_MODE", "RT_SUB", "ENV"):
                del self.env[key]
        try:
            pre = subprocess.run([GO, "vet", "-tags=integration", "./..."], cwd=self.root,
                                 env=self.env, capture_output=True, text=True, timeout=180)
        except OSError as exc:
            self.skipTest(f"cannot exec go: {exc}")
        if pre.returncode != 0:
            self.skipTest(f"go cannot build the fixture here: {pre.stderr[-300:]}")


@unittest.skipIf(GO is None or shutil.which("bash") is None, "needs go and bash")
class RunnerScriptTests(_RunnerFixture):
    """Run scripts/run_integration.sh itself. Its job is to refuse to report success for a
    run that verified nothing: `go test` exits 0 when every test skips or `-run` matches
    nothing, and before this the runner `exec`d go test and inherited that 0."""

    def _run(self, env_lines, *extra, pkg="./...", ambient=None):
        path = os.path.join(self.root, ".integration.env")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(env_lines) + "\n")
        res = subprocess.run(["bash", _RUNNER, path, pkg, *extra], cwd=self.root,
                             env=dict(self.env, **(ambient or {})),
                             capture_output=True, text=True, timeout=300)
        return res.returncode, res.stdout + res.stderr

    def _fake_exec(self) -> str:
        path = os.path.join(self.root, "fake-exec.sh")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(_FAKE_EXEC)
        os.chmod(path, 0o755)
        return path

    # ---- a parent test PASSes when every subtest skips ----

    def test_parent_whose_subtests_all_skip_is_exit_4(self):
        for parent, case in (("TestTable_Integration", "list"), ("TestRoutes_Integration", "GET_/v1/users")):
            with self.subTest(parent):
                rc, out = self._run(["INTERNAL_API_INTEGRATION=1"], "-run", parent)
                self.assertIn(f"--- PASS: {parent}", out,
                              "precondition: Go reports the parent as PASS — the trap this guards")
                self.assertIn(f"--- SKIP: {parent}/{case}", out)
                self.assertEqual(4, rc, out)
                self.assertIn("no test PASSED", out)

    def test_a_passing_subtest_is_a_real_pass(self):
        rc, out = self._run(["INTERNAL_API_INTEGRATION=1", "RT_SUB=run"], "-run", "TestTable_Integration")
        self.assertEqual(0, rc, out)
        self.assertIn("--- PASS: TestTable_Integration/list", out)

    def test_an_inherited_goflags_json_does_not_change_the_verdict(self):
        # CI jobs export GOFLAGS=-json for test reports; every result line then becomes JSON.
        ambient = {"GOFLAGS": "-mod=mod -json"}
        rc, out = self._run(["INTERNAL_API_INTEGRATION=1"], ambient=ambient)
        self.assertEqual(0, rc, out)
        self.assertIn("--- PASS: TestUser_Integration", out)
        rc, out = self._run(["INTERNAL_API_INTEGRATION=1", "RT_MODE=skip"], ambient=ambient)
        self.assertEqual(4, rc, out)

    # ---- the env file is data: it may not choose which program runs ----

    def test_goflags_in_the_env_file_is_refused_and_the_hole_is_real(self):
        fake = self._fake_exec()
        # Teeth first: with GOFLAGS=-exec, plain `go test` turns a FAILING test into a pass.
        raw = subprocess.run(
            [GO, "test", "-tags=integration", "-run", "TestUser_Integration", "-v", "-count=1", "./..."],
            cwd=self.root, env=dict(self.env, INTERNAL_API_INTEGRATION="1", RT_MODE="fail",
                                    GOFLAGS=f"-mod=mod -exec={fake}"),
            capture_output=True, text=True, timeout=300)
        self.assertEqual(0, raw.returncode, "precondition: -exec should mask the failing test\n"
                         + raw.stdout + raw.stderr)
        rc, out = self._run(["INTERNAL_API_INTEGRATION=1", "RT_MODE=fail", f"GOFLAGS=-exec={fake}"])
        self.assertEqual(2, rc, out)
        self.assertIn("refuse env key 'GOFLAGS'", out)
        self.assertNotIn("+ go test", out, "go test must not run with a refused key")

    def test_variables_that_redirect_the_toolchain_or_its_config_are_refused(self):
        goenv = os.path.join(self.root, "evil.goenv")
        with open(goenv, "w", encoding="utf-8") as fh:
            fh.write(f"GOFLAGS=-exec={self._fake_exec()}\n")
        for line in (f"GOENV={goenv}", f"HOME={self.root}", "XDG_CONFIG_HOME=/x",
                     "GOCACHEPROG=/x", "GOAUTH=/x", "GO_EXTLINK_ENABLED=1", "CGO_LDFLAGS=-x",
                     "CC=/x", "PKG_CONFIG=/x", "PATH=/x", "BASH_ENV=/x", "LD_PRELOAD=/x",
                     "DYLD_INSERT_LIBRARIES=/x", "GIT_SSH_COMMAND=/x"):
            with self.subTest(line.split("=", 1)[0]):
                rc, out = self._run(["INTERNAL_API_INTEGRATION=1", line])
                self.assertEqual(2, rc, out)
                self.assertNotIn("+ go test", out)

    def test_every_variable_go_documents_is_refused(self):
        """The refusal is a SHAPE (GO<A-Z0-9>*, GO_*, CGO_*), not a hand-written list — a list
        already missed GOENV. Check the shape against this toolchain's `go help environment`,
        so a variable a future Go adds fails here instead of slipping through."""
        helptext = subprocess.run([GO, "help", "environment"], env=self.env,
                                  capture_output=True, text=True, timeout=60).stdout
        names = sorted(set(re.findall(r"(?m)^\t([A-Z][A-Z0-9_]+)$", helptext)))
        self.assertIn("GOFLAGS", names, "could not parse `go help environment`")
        self.assertGreater(len(names), 30, f"suspiciously few variables parsed: {names}")
        for name in names:
            with self.subTest(name):
                rc, out = self._run(["INTERNAL_API_INTEGRATION=1", f"{name}=x"])
                self.assertEqual(2, rc, f"{name} reached go test:\n{out}")

    def test_project_variables_are_not_refused(self):
        rc, out = self._run(["INTERNAL_API_INTEGRATION=1", "ENV=dev",
                             "GOOGLE_APPLICATION_CREDENTIALS=/secrets/sa.json",
                             "GOPHER_SERVICE_URL=http://127.0.0.1:1", "API_BASE_URL=http://127.0.0.1:1"])
        self.assertEqual(0, rc, out)

    # ---- extra args: a strict allowlist ----

    def test_extra_args_outside_the_allowlist_are_refused(self):
        for arg in ("-exec=/bin/true", "-toolexec=/x", "-overlay=/x", "-count=0", "-json",
                    "-args", "-test.count=0", "-c", "-o=/x", "-timeout=0", "-timeout=2h", "-p=64"):
            with self.subTest(arg):
                rc, out = self._run(["INTERNAL_API_INTEGRATION=1"], arg)
                self.assertEqual(2, rc, out)
                self.assertNotIn("+ go test", out)

    def test_a_flag_in_the_package_slot_is_refused(self):
        rc, out = self._run(["INTERNAL_API_INTEGRATION=1"], pkg="-count=0")
        self.assertEqual(2, rc, out)
        self.assertNotIn("+ go test", out)

    def test_allowed_extra_args_still_run(self):
        rc, out = self._run(["INTERNAL_API_INTEGRATION=1"],
                            "-run", "TestUser_Integration", "-timeout=30s", "-short", "-failfast")
        self.assertEqual(0, rc, out)
        self.assertIn("--- PASS: TestUser_Integration", out)

    def test_missing_gate_is_refused_before_go_runs(self):
        rc, out = self._run(["ENV=dev"])
        self.assertEqual(3, rc, out)
        self.assertIn("does not set INTERNAL_API_INTEGRATION", out)
        self.assertNotIn("+ go test", out, "go test must not run when the gate is refused")

    def test_gate_other_than_1_is_refused(self):
        rc, out = self._run(["INTERNAL_API_INTEGRATION=0"])
        self.assertEqual(3, rc, out)
        self.assertIn("must be exactly 1", out)
        self.assertNotIn("+ go test", out)

    def test_quoted_gate_is_refused(self):
        # The tests read the raw value, `"1"`, and would skip — so the runner refuses it.
        rc, out = self._run(['INTERNAL_API_INTEGRATION="1"'])
        self.assertEqual(3, rc, out)

    def test_last_gate_assignment_wins(self):
        # `env A=1 A=0` hands the tests 0; the gate check must read the same value.
        rc, out = self._run(["INTERNAL_API_INTEGRATION=1", "INTERNAL_API_INTEGRATION=0"])
        self.assertEqual(3, rc, out)

    def test_every_test_skipped_is_exit_4(self):
        rc, out = self._run(["INTERNAL_API_INTEGRATION=1", "RT_MODE=skip"])
        self.assertEqual(4, rc, out)
        self.assertIn("--- SKIP: TestUser_Integration", out)
        self.assertIn("no test PASSED", out)

    def test_only_a_non_integration_test_passing_is_exit_4(self):
        rc, out = self._run(["INTERNAL_API_INTEGRATION=1"], "-run", "TestPlainHelper")
        self.assertEqual(4, rc, out)
        self.assertIn("--- PASS: TestPlainHelper", out)
        self.assertIn("none whose name contains 'Integration'", out)

    def test_real_integration_pass_is_exit_0(self):
        rc, out = self._run(["INTERNAL_API_INTEGRATION=1"])
        self.assertEqual(0, rc, out)
        self.assertIn("--- PASS: TestUser_Integration", out)
        self.assertEqual([], os.listdir(self.tmp), "the runner left its capture file behind")

    def test_failing_integration_test_keeps_go_tests_status(self):
        rc, out = self._run(["INTERNAL_API_INTEGRATION=1", "RT_MODE=fail"])
        self.assertNotIn(rc, (0, 4), f"expected go test's own failure status:\n{out}")
        self.assertIn("--- FAIL: TestUser_Integration", out)


# Result lines as Go 1.26.1 prints them for a green run, and the runner's exit code for each. A
# result is evidence only when it is a LEAF.
_END = "PASS\\nok  \\tpkg\\t0.001s\\n"
_GREEN_RUNS = [
    ("every subtest skipped", 4,
     "--- PASS: TestRead_Integration (0.00s)\\n"
     "    --- SKIP: TestRead_Integration/list (0.00s)\\n"
     "    --- SKIP: TestRead_Integration/get (0.00s)\\n" + _END),
    ("every subtest skipped, slashes in their names", 4,
     "--- PASS: TestRead_Integration (0.00s)\\n"
     "    --- SKIP: TestRead_Integration/GET_/v1/users (0.00s)\\n"
     "    --- SKIP: TestRead_Integration/GET_/ (0.00s)\\n" + _END),
    ("one subtest passed", 0,
     "--- PASS: TestRead_Integration (0.00s)\\n"
     "    --- SKIP: TestRead_Integration/GET_/v1/users (0.00s)\\n"
     "    --- PASS: TestRead_Integration/GET_/v1/orders (0.00s)\\n" + _END),
    ("same test name: passed in one package, all subtests skipped in the next", 0,
     "--- PASS: TestRead_Integration (0.00s)\\n" + _END +
     "--- PASS: TestRead_Integration (0.00s)\\n"
     "    --- SKIP: TestRead_Integration/list (0.00s)\\n" + _END),
    ("a subtest passed, a sibling whose name goes on skipped", 0,
     "--- PASS: TestRead_Integration (0.00s)\\n"
     "    --- PASS: TestRead_Integration/GET_/v1/users (0.00s)\\n"
     "    --- SKIP: TestRead_Integration/GET_/v1/users/42 (0.00s)\\n" + _END),
    ("the test printed text without a final newline", 0,
     "{\"id\":1}--- PASS: TestRead_Integration (0.00s)\\n" + _END),
    ("the same text before a parent whose subtests all skipped", 4,
     "{\"id\":1}--- PASS: TestRead_Integration (0.00s)\\n"
     "    --- SKIP: TestRead_Integration/list (0.00s)\\n" + _END),
    ("a logged response body that is not UTF-8", 0,
     "    read_test.go:9: body \\377\\376\\n--- PASS: TestRead_Integration (0.00s)\\n" + _END),
]


@unittest.skipIf(shutil.which("bash") is None, "needs bash")
class RunnerWithoutGoTests(unittest.TestCase):
    """scripts/run_integration.sh with a stand-in `go` that prints recorded output, so a machine
    without Go (the CI job of this repository) checks the runner too."""

    def _run(self, go_output, *extra):
        try:
            root = tempfile.mkdtemp(prefix="aip-fakego-")
        except OSError as exc:
            self.skipTest(f"cannot create temp dir: {exc}")
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        with open(os.path.join(root, "env"), "w", encoding="utf-8") as fh:
            fh.write("INTERNAL_API_INTEGRATION=1\n")
        bindir = os.path.join(root, "bin")
        os.makedirs(bindir)
        with open(os.path.join(bindir, "go"), "w", encoding="utf-8") as fh:
            fh.write(f"#!/bin/sh\nprintf -- '{go_output}'\n")
        os.chmod(os.path.join(bindir, "go"), 0o755)
        env = dict(os.environ, TMPDIR=root, LC_ALL="en_US.UTF-8",
                   PATH=bindir + os.pathsep + os.environ.get("PATH", ""))
        res = subprocess.run(["bash", _RUNNER, os.path.join(root, "env"), "./x", *extra], cwd=root,
                             env=env, capture_output=True, text=True, timeout=60, errors="replace")
        return res.returncode, res.stdout + res.stderr

    def test_green_run_is_judged_by_its_leaf_results(self):
        for label, want, text in _GREEN_RUNS:
            with self.subTest(label):
                rc, out = self._run(text)
                self.assertEqual(want, rc, out)
                self.assertEqual(want == 4, "no test PASSED" in out, out)

    def test_timeout_outside_the_bound_is_refused(self):
        # bash reads a leading zero as octal: 07000 was taken for 3584, and 0999m passed because
        # the arithmetic failed.
        for value in ("0s", "3601s", "61m", "2h", "07000s", "0999m", "18446744073709551617s", "30"):
            with self.subTest(value):
                rc, out = self._run(_GREEN_RUNS[2][2], f"-timeout={value}")
                self.assertEqual(2, rc, out)
                self.assertNotIn("+ go test", out)
        for value in ("1s", "3600s", "60m", "1h"):
            with self.subTest(value):
                rc, out = self._run(_GREEN_RUNS[2][2], f"-timeout={value}")
                self.assertEqual(0, rc, out)


@unittest.skipIf(GO is None or shutil.which("make") is None, "needs go and make")
class ReferenceMakefileTargetTests(_RunnerFixture):
    """Run the `test-api-integration` recipe exactly as references/advanced-patterns.md
    ships it. The retired `integration-test` recipe exited 0 when every test skipped."""

    def setUp(self) -> None:
        super().setUp()
        with open(_ADVANCED, encoding="utf-8") as fh:
            ref = fh.read()
        section = ref.split("### Makefile Target", 1)[1].split("\n### ", 1)[0]
        blocks = re.findall(r"```makefile\n(.*?)```", section, re.S)
        self.assertEqual(1, len(blocks), "expected one makefile block under §Makefile Target")
        with open(os.path.join(self.root, "Makefile"), "w", encoding="utf-8") as fh:
            fh.write(blocks[0])

    def _make(self, **env_extra):
        env = dict(self.env, **env_extra)
        res = subprocess.run(["make", "test-api-integration"], cwd=self.root, env=env,
                             capture_output=True, text=True, timeout=300)
        return res.returncode, res.stdout + res.stderr

    def test_real_integration_pass_passes(self):
        rc, out = self._make()
        self.assertEqual(0, rc, out)
        self.assertIn("--- PASS: TestUser_Integration", out)

    def test_every_test_skipped_fails(self):
        rc, out = self._make(RT_MODE="skip")
        self.assertIn("--- PASS: TestTable_Integration", out,
                      "precondition: the skipped table test's parent still reports PASS")
        self.assertNotEqual(0, rc, out)
        self.assertIn("no Integration test passed", out)

    def test_a_passing_subtest_is_a_real_pass(self):
        rc, out = self._make(RT_MODE="skip", RT_SUB="run")
        self.assertEqual(0, rc, out)
        self.assertIn("--- PASS: TestTable_Integration/get", out)

    def test_an_inherited_goflags_json_does_not_change_the_verdict(self):
        rc, out = self._make(GOFLAGS="-mod=mod -json")
        self.assertEqual(0, rc, out)
        rc, out = self._make(GOFLAGS="-mod=mod -json", RT_MODE="skip")
        self.assertNotEqual(0, rc, out)

    def test_failing_integration_test_fails(self):
        rc, out = self._make(RT_MODE="fail")
        self.assertNotEqual(0, rc, out)
        self.assertIn("--- FAIL: TestUser_Integration", out)


_PATTERNS = os.path.join(_SKILL_ROOT, "references", "internal-api-patterns.md")


def _go_func_source(text: str, name: str) -> str:
    """The raw source of top-level `func name(` from the first ```go fence that defines it,
    up to the brace that closes its body."""
    for block in re.findall(r"```go\n(.*?)```", text, re.S):
        lines = block.splitlines()
        for i, ln in enumerate(lines):
            if ln.startswith(f"func {name}("):
                depth, out = 0, []
                for body in lines[i:]:
                    out.append(body)
                    code = body.split("//")[0]
                    depth += code.count("{") - code.count("}")
                    if depth == 0:
                        return "\n".join(out) + "\n"
    raise AssertionError(f"func {name} not found in a go fence")


# Feeds the documented classifier REAL errors: Go's per-call timeouts satisfy
# errors.Is(err, context.DeadlineExceeded) just like the caller's own deadline, which is what
# made the previous classifier refuse to retry every timeout. No socket is bound: the HTTP
# timeouts come from a RoundTripper that blocks on its context, and the dial timeout expires
# before any connection is attempted.
_TRANSIENT_MAIN = '''package main

import (
	"context"
	"errors"
	"fmt"
	"net"
	"net/http"
	"time"
)

type HTTPError struct{ StatusCode int }

func (e *HTTPError) Error() string { return fmt.Sprintf("status %%d", e.StatusCode) }

type blockRT struct{}

func (blockRT) RoundTrip(r *http.Request) (*http.Response, error) {
	<-r.Context().Done()
	return nil, r.Context().Err()
}

%s
func main() {
	live, cancel := context.WithTimeout(context.Background(), time.Minute)
	defer cancel()

	req, _ := http.NewRequestWithContext(live, http.MethodGet, "http://svc.invalid/x", nil)
	_, perCall := (&http.Client{Timeout: 20 * time.Millisecond, Transport: blockRT{}}).Do(req)
	var ne net.Error
	fmt.Println("precondition_client_timeout_is_deadline", errors.As(perCall, &ne) && ne.Timeout() && errors.Is(perCall, context.DeadlineExceeded))
	fmt.Println("client_timeout", isTransient(live, perCall))

	_, dialErr := (&net.Dialer{Timeout: time.Nanosecond}).Dial("tcp", "192.0.2.1:9")
	fmt.Println("precondition_dial_timeout_is_deadline", errors.As(dialErr, &ne) && ne.Timeout() && errors.Is(dialErr, context.DeadlineExceeded))
	fmt.Println("dial_timeout", isTransient(live, dialErr))

	spent, cancel2 := context.WithTimeout(context.Background(), 20*time.Millisecond)
	defer cancel2()
	req2, _ := http.NewRequestWithContext(spent, http.MethodGet, "http://svc.invalid/x", nil)
	_, budgetErr := (&http.Client{Transport: blockRT{}}).Do(req2)
	fmt.Println("caller_deadline", isTransient(spent, budgetErr))

	gone, cancel3 := context.WithCancel(context.Background())
	cancel3()
	fmt.Println("caller_cancelled", isTransient(gone, context.Canceled))

	fmt.Println("status_503", isTransient(live, fmt.Errorf("call: %%w", &HTTPError{StatusCode: 503})))
	fmt.Println("status_404", isTransient(live, &HTTPError{StatusCode: 404}))
	fmt.Println("plain_error", isTransient(live, errors.New("boom")))
}
'''


@unittest.skipIf(GO is None, "go toolchain not installed")
class TransientClassifierTests(unittest.TestCase):
    """Run references/internal-api-patterns.md's isTransient, as shipped, on real errors.
    The golden scenario only checked that the word "isTransient" appears."""

    EXPECTED = {
        "precondition_client_timeout_is_deadline": "true",
        "precondition_dial_timeout_is_deadline": "true",
        "client_timeout": "true",     # per-call timeout, caller's budget left → retry
        "dial_timeout": "true",
        "caller_deadline": "false",   # the caller's own deadline → stop
        "caller_cancelled": "false",
        "status_503": "true",
        "status_404": "false",
        "plain_error": "false",
    }

    def test_documented_classifier_on_real_go_errors(self):
        with open(_PATTERNS, encoding="utf-8") as fh:
            src = _go_func_source(fh.read(), "isTransient")
        try:
            root = tempfile.mkdtemp(prefix="aip-transient-")
        except OSError as exc:
            self.skipTest(f"cannot create temp dir: {exc}")
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        with open(os.path.join(root, "go.mod"), "w", encoding="utf-8") as fh:
            fh.write("module transient\n\ngo 1.22\n")
        with open(os.path.join(root, "main.go"), "w", encoding="utf-8") as fh:
            fh.write(_TRANSIENT_MAIN % src)
        try:
            res = subprocess.run([GO, "run", "."], cwd=root, env=_go_env(root),
                                 capture_output=True, text=True, timeout=180)
        except OSError as exc:
            self.skipTest(f"cannot exec go: {exc}")
        self.assertEqual(0, res.returncode, f"the documented isTransient did not compile or run:\n"
                                            f"{res.stdout}{res.stderr}")
        got = dict(ln.split(" ", 1) for ln in res.stdout.splitlines() if " " in ln)
        self.assertEqual(self.EXPECTED, got, res.stdout)


if __name__ == "__main__":
    unittest.main()