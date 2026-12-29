"""Behavioral tests for the thirdparty-api-integration-test skill.

Compiles a real Go fixture implementing the gate / prod-safety / account / destructive
/ cost-budget / Retry-After / masking / gRPC logic the skill prescribes, and runs it under
many env configs, asserting the ACTUAL behavior. The safety helpers are kept token-identical
to SKILL.md §Go Implementation Baseline; test_skill_contract.py compares their full normalized
bodies. Skips (never fails) only on environment limits.
"""

import os
import shlex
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
    \t"fmt"
    \t"io"
    \t"net"
    \t"net/http"
    \t"net/url"
    \t"os"
    \t"strconv"
    \t"strings"
    \t"sync/atomic"
    \t"testing"
    \t"time"
    )

    func isProdVendorTarget(env, rawURL string) bool {
    \tif env == "prod" || env == "production" {
    \t\treturn true
    \t}
    \tu, err := url.Parse(rawURL)
    \tif err != nil || !u.IsAbs() || (u.Scheme != "http" && u.Scheme != "https") || u.Hostname() == "" {
    \t\treturn true
    \t}
    \tallow := strings.TrimSpace(os.Getenv("VENDOR_SANDBOX_HOSTS"))
    \tif allow == "" {
    \t\treturn true
    \t}
    \thost := strings.ToLower(u.Hostname())
    \tfor _, h := range strings.Split(allow, ",") {
    \t\tif host == strings.ToLower(strings.TrimSpace(h)) {
    \t\t\treturn false
    \t\t}
    \t}
    \treturn true
    }

    func assertTestAccount(t *testing.T, account string) {
    \tt.Helper()
    \tif strings.TrimSpace(account) == "" {
    \t\tt.Fatalf("vendor account is empty — refuse")
    \t}
    \tallow := strings.TrimSpace(os.Getenv("VENDOR_TEST_ACCOUNTS"))
    \tif allow == "" {
    \t\tt.Fatalf("VENDOR_TEST_ACCOUNTS is required: list the exact test account/project IDs permitted")
    \t}
    \tfor _, id := range strings.Split(allow, ",") {
    \t\tif account == strings.TrimSpace(id) {
    \t\t\treturn
    \t\t}
    \t}
    \tt.Fatalf("vendor account %s not in VENDOR_TEST_ACCOUNTS — refuse", maskID(account))
    }

    func requireVendorIntegration(t *testing.T, baseURL, account string) {
    \tt.Helper()
    \tif os.Getenv("THIRDPARTY_INTEGRATION") != "1" {
    \t\tt.Skip("set THIRDPARTY_INTEGRATION=1 to run")
    \t}
    \tif strings.TrimSpace(baseURL) == "" || strings.TrimSpace(account) == "" {
    \t\tt.Fatalf("integration enabled but config incomplete: need API base URL and vendor account")
    \t}
    \tenv := strings.ToLower(strings.TrimSpace(os.Getenv("ENV")))
    \tif isProdVendorTarget(env, baseURL) && os.Getenv("INTEGRATION_ALLOW_PROD") != "1" {
    \t\tt.Fatalf("refuse production/live vendor target (env=%q url=%s): set INTEGRATION_ALLOW_PROD=1 to override, or use a sandbox endpoint on VENDOR_SANDBOX_HOSTS", env, redactURL(baseURL))
    \t}
    \tassertTestAccount(t, account)
    }

    func assertVendorDestructiveSafe(t *testing.T, env, baseURL, account, idempotencyKey string) {
    \tt.Helper()
    \tif os.Getenv("INTEGRATION_ALLOW_DESTRUCTIVE") != "1" {
    \t\tt.Skip("destructive: set INTEGRATION_ALLOW_DESTRUCTIVE=1 to run")
    \t}
    \tif isProdVendorTarget(env, baseURL) {
    \t\tt.Fatalf("destructive vendor calls are forbidden against a production/live target, even with INTEGRATION_ALLOW_PROD=1")
    \t}
    \tassertTestAccount(t, account)
    \tif strings.TrimSpace(idempotencyKey) == "" {
    \t\tt.Fatalf("destructive vendor calls require an idempotency key")
    \t}
    }

    func maskID(id string) string {
    \tif len(id) <= 8 {
    \t\treturn "***"
    \t}
    \treturn id[:2] + "***" + id[len(id)-2:]
    }

    func redactURL(rawURL string) string {
    \tu, err := url.Parse(rawURL)
    \tif err != nil || u.Hostname() == "" {
    \t\treturn "***"
    \t}
    \treturn u.Scheme + "://" + u.Hostname()
    }

    func unwrapURLErr(err error) error {
    \tvar uerr *url.Error
    \tif errors.As(err, &uerr) {
    \t\treturn uerr.Err
    \t}
    \treturn err
    }

    func parseRetryAfter(h string) (time.Duration, bool) {
    \th = strings.TrimSpace(h)
    \tif h == "" {
    \t\treturn 0, false
    \t}
    \tif secs, err := strconv.Atoi(h); err == nil {
    \t\tif secs < 0 {
    \t\t\treturn 0, false
    \t\t}
    \t\tif secs > 86400 { // clamp to 24h — a huge vendor value would overflow int64 on *time.Second (→ negative → near-immediate retry)
    \t\t\tsecs = 86400
    \t\t}
    \t\treturn time.Duration(secs) * time.Second, true
    \t}
    \tif ts, err := http.ParseTime(h); err == nil {
    \t\td := time.Until(ts)
    \t\tif d < 0 {
    \t\t\td = 0
    \t\t}
    \t\treturn d, true
    \t}
    \treturn 0, false
    }

    func vendorMaxCalls(t *testing.T) int {
    \tt.Helper()
    \tmax := 20
    \tif v := strings.TrimSpace(os.Getenv("VENDOR_MAX_CALLS")); v != "" {
    \t\tn, err := strconv.Atoi(v)
    \t\tif err != nil || n <= 0 {
    \t\t\tt.Fatalf("VENDOR_MAX_CALLS must be a positive integer, got %q", v)
    \t\t}
    \t\tmax = n
    \t}
    \treturn max
    }

    var vendorCallsUsed int32

    func spendVendorCall(t *testing.T) {
    \tt.Helper()
    \tmax := vendorMaxCalls(t)
    \tif n := int(atomic.AddInt32(&vendorCallsUsed, 1)); n > max {
    \t\tt.Fatalf("vendor call budget exceeded: %d > %d (cost guard; VENDOR_MAX_CALLS is per package run)", n, max)
    \t}
    }

    type vendorTransport struct {
    \tbase      http.RoundTripper
    \tenv       string
    \tallowProd bool
    \tmax       int
    }

    func newVendorTransport(t *testing.T, base http.RoundTripper) *vendorTransport {
    \tt.Helper()
    \tif base == nil {
    \t\tbase = http.DefaultTransport
    \t}
    \treturn &vendorTransport{
    \t\tbase:      base,
    \t\tenv:       strings.ToLower(strings.TrimSpace(os.Getenv("ENV"))),
    \t\tallowProd: os.Getenv("INTEGRATION_ALLOW_PROD") == "1",
    \t\tmax:       vendorMaxCalls(t),
    \t}
    }

    func (vt *vendorTransport) RoundTrip(req *http.Request) (*http.Response, error) {
    \tif isProdVendorTarget(vt.env, req.URL.String()) {
    \t\tread := req.Method == "" || req.Method == http.MethodGet || req.Method == http.MethodHead || req.Method == http.MethodOptions
    \t\tif !vt.allowProd || !read {
    \t\t\tif req.Body != nil {
    \t\t\t\treq.Body.Close()
    \t\t\t}
    \t\t\treturn nil, fmt.Errorf("refuse %s to production/live host %s: reads need INTEGRATION_ALLOW_PROD=1, writes are never sent", req.Method, redactURL(req.URL.String()))
    \t\t}
    \t}
    \tif n := int(atomic.AddInt32(&vendorCallsUsed, 1)); n > vt.max {
    \t\tif req.Body != nil {
    \t\t\treq.Body.Close()
    \t\t}
    \t\treturn nil, fmt.Errorf("vendor call budget exceeded: %d > %d (cost guard; VENDOR_MAX_CALLS is per package run)", n, vt.max)
    \t}
    \treturn vt.base.RoundTrip(req)
    }

    func getHonoringRateLimit(t *testing.T, ctx context.Context, base http.RoundTripper, rawURL string, maxRetries int, cap time.Duration) *http.Response {
    \tt.Helper()
    \tclient := &http.Client{Transport: newVendorTransport(t, base)}
    \tfor attempt := 0; ; attempt++ {
    \t\treq, err := http.NewRequestWithContext(ctx, http.MethodGet, rawURL, nil)
    \t\tif err != nil {
    \t\t\tt.Fatalf("build request for %s failed: %v", redactURL(rawURL), unwrapURLErr(err))
    \t\t}
    \t\tresp, err := client.Do(req)
    \t\tif err != nil {
    \t\t\tt.Fatalf("request to %s failed: %v", redactURL(rawURL), unwrapURLErr(err))
    \t\t}
    \t\tif resp.StatusCode != http.StatusTooManyRequests {
    \t\t\treturn resp
    \t\t}
    \t\twait, ok := parseRetryAfter(resp.Header.Get("Retry-After"))
    \t\tresp.Body.Close()
    \t\tif attempt >= maxRetries {
    \t\t\tt.Fatalf("rate-limit: still 429 after %d retries — classified rate-limit, not a skip", maxRetries)
    \t\t}
    \t\tif !ok {
    \t\t\twait = cap
    \t\t}
    \t\tif wait > cap {
    \t\t\tt.Fatalf("rate-limit: vendor asked to wait %v (Retry-After), longer than the %v cap — classified rate-limit; retrying sooner would ignore it", wait, cap)
    \t\t}
    \t\tselect {
    \t\tcase <-ctx.Done():
    \t\t\tt.Fatalf("ctx cancelled while honoring Retry-After: %v", ctx.Err())
    \t\tcase <-time.After(wait):
    \t\t}
    \t}
    }

    func grpcTargetHost(target string) (string, bool) {
    \ttarget = strings.TrimSpace(target)
    \tscheme, rest := "", target
    \tif i := strings.Index(target, "://"); i >= 0 {
    \t\tscheme = strings.ToLower(target[:i])
    \t\trest = target[i+3:]
    \t\tif j := strings.Index(rest, "/"); j >= 0 {
    \t\t\trest = rest[j+1:]
    \t\t}
    \t}
    \tswitch scheme {
    \tcase "", "dns", "passthrough":
    \tdefault:
    \t\treturn "", false
    \t}
    \tif h, _, err := net.SplitHostPort(rest); err == nil {
    \t\treturn h, true
    \t}
    \tif rest == "" {
    \t\treturn "", false
    \t}
    \treturn rest, true
    }

    func isProdGRPCTarget(env, target string) bool {
    \tif env == "prod" || env == "production" {
    \t\treturn true
    \t}
    \thost, ok := grpcTargetHost(target)
    \tif !ok || host == "" {
    \t\treturn true
    \t}
    \tallow := strings.TrimSpace(os.Getenv("VENDOR_SANDBOX_HOSTS"))
    \tif allow == "" {
    \t\treturn true
    \t}
    \thost = strings.ToLower(host)
    \tfor _, h := range strings.Split(allow, ",") {
    \t\tif host == strings.ToLower(strings.TrimSpace(h)) {
    \t\t\treturn false
    \t\t}
    \t}
    \treturn true
    }

    func redactGRPCTarget(target string) string {
    \tif h, ok := grpcTargetHost(target); ok && h != "" {
    \t\treturn h
    \t}
    \treturn "***"
    }

    func requireVendorGRPCIntegration(t *testing.T, target, account string) {
    \tt.Helper()
    \tif os.Getenv("THIRDPARTY_INTEGRATION") != "1" {
    \t\tt.Skip("set THIRDPARTY_INTEGRATION=1 to run")
    \t}
    \tif strings.TrimSpace(target) == "" || strings.TrimSpace(account) == "" {
    \t\tt.Fatalf("integration enabled but config incomplete: need gRPC target and vendor account")
    \t}
    \tenv := strings.ToLower(strings.TrimSpace(os.Getenv("ENV")))
    \tif isProdGRPCTarget(env, target) && os.Getenv("INTEGRATION_ALLOW_PROD") != "1" {
    \t\tt.Fatalf("refuse production/live gRPC target (env=%q host=%s): set INTEGRATION_ALLOW_PROD=1 to override, or use a sandbox host on VENDOR_SANDBOX_HOSTS", env, redactGRPCTarget(target))
    \t}
    \tassertTestAccount(t, account)
    }

    func assertVendorGRPCDestructiveSafe(t *testing.T, env, target, account, idempotencyKey string) {
    \tt.Helper()
    \tif os.Getenv("INTEGRATION_ALLOW_DESTRUCTIVE") != "1" {
    \t\tt.Skip("destructive: set INTEGRATION_ALLOW_DESTRUCTIVE=1 to run")
    \t}
    \tif isProdGRPCTarget(env, target) {
    \t\tt.Fatalf("destructive gRPC calls are forbidden against a production/live target, even with INTEGRATION_ALLOW_PROD=1")
    \t}
    \tassertTestAccount(t, account)
    \tif strings.TrimSpace(idempotencyKey) == "" {
    \t\tt.Fatalf("destructive gRPC calls require an idempotency key")
    \t}
    }

    func gateVars() (string, string) {
    \treturn strings.TrimSpace(os.Getenv("VENDOR_BASE_URL")), strings.TrimSpace(os.Getenv("VENDOR_ACCOUNT"))
    }

    func TestGate_Integration(t *testing.T) {
    \tbaseURL, account := gateVars()
    \trequireVendorIntegration(t, baseURL, account)
    }

    func TestGRPCGate_Integration(t *testing.T) {
    \ttarget := strings.TrimSpace(os.Getenv("VENDOR_GRPC_TARGET"))
    \t_, account := gateVars()
    \trequireVendorGRPCIntegration(t, target, account)
    }

    func TestGRPCDestructiveGate_Integration(t *testing.T) {
    \ttarget := strings.TrimSpace(os.Getenv("VENDOR_GRPC_TARGET"))
    \t_, account := gateVars()
    \trequireVendorGRPCIntegration(t, target, account)
    \tenv := strings.ToLower(strings.TrimSpace(os.Getenv("ENV")))
    \tassertVendorGRPCDestructiveSafe(t, env, target, account, strings.TrimSpace(os.Getenv("VENDOR_IDEM_KEY")))
    }

    func TestCacheProof_Integration(t *testing.T) {
    \tif os.Getenv("THIRDPARTY_INTEGRATION") != "1" {
    \t\tt.Skip("set THIRDPARTY_INTEGRATION=1 to run")
    \t}
    \tif 2+2 != 4 {
    \t\tt.Fatal("math broke")
    \t}
    }

    func TestDestructiveGate_Integration(t *testing.T) {
    \tbaseURL, account := gateVars()
    \trequireVendorIntegration(t, baseURL, account)
    \tenv := strings.ToLower(strings.TrimSpace(os.Getenv("ENV")))
    \tassertVendorDestructiveSafe(t, env, baseURL, account, strings.TrimSpace(os.Getenv("VENDOR_IDEM_KEY")))
    }

    func TestCostBudget_Integration(t *testing.T) {
    \tif os.Getenv("THIRDPARTY_INTEGRATION") != "1" {
    \t\tt.Skip("set THIRDPARTY_INTEGRATION=1 to run")
    \t}
    \tfor i := 0; i < 3; i++ {
    \t\tspendVendorCall(t)
    \t}
    }

    func TestEmptyAccountRefused_Integration(t *testing.T) {
    \tif os.Getenv("THIRDPARTY_INTEGRATION") != "1" {
    \t\tt.Skip("set THIRDPARTY_INTEGRATION=1 to run")
    \t}
    \tassertTestAccount(t, "")
    }

    func TestParseRetryAfter_Integration(t *testing.T) {
    \tif os.Getenv("THIRDPARTY_INTEGRATION") != "1" {
    \t\tt.Skip("set THIRDPARTY_INTEGRATION=1 to run")
    \t}
    \tif d, ok := parseRetryAfter("5"); !ok || d != 5*time.Second {
    \t\tt.Fatalf("parseRetryAfter(5) = %v,%v want 5s,true", d, ok)
    \t}
    \tif _, ok := parseRetryAfter(""); ok {
    \t\tt.Fatalf("parseRetryAfter(empty) should be false")
    \t}
    \tif _, ok := parseRetryAfter("-1"); ok {
    \t\tt.Fatalf("parseRetryAfter(-1) should be false")
    \t}
    \tfuture := time.Now().Add(3 * time.Second).UTC().Format(http.TimeFormat)
    \tif d, ok := parseRetryAfter(future); !ok || d <= 0 {
    \t\tt.Fatalf("parseRetryAfter(http-date) = %v,%v want >0,true", d, ok)
    \t}
    \tif d, ok := parseRetryAfter("100000"); !ok || d != 24*time.Hour {
    \t\tt.Fatalf("parseRetryAfter(100000) = %v,%v want 24h,true (clamped)", d, ok)
    \t}
    \tif d, ok := parseRetryAfter("99999999999999"); !ok || d != 24*time.Hour {
    \t\tt.Fatalf("parseRetryAfter(overflow) = %v,%v want 24h,true (no int64 overflow to negative)", d, ok)
    \t}
    }

    func TestMaskAndRedact_Integration(t *testing.T) {
    \tif os.Getenv("THIRDPARTY_INTEGRATION") != "1" {
    \t\tt.Skip("set THIRDPARTY_INTEGRATION=1 to run")
    \t}
    \tif got := maskID("acct_secret_zz"); got != "ac***zz" || strings.Contains(got, "secret") {
    \t\tt.Fatalf("maskID leaked: %q", got)
    \t}
    \tif got := maskID("acct_live_12345"); got != "ac***45" {
    \t\tt.Fatalf("maskID(acct_live_12345) = %q, want the documented ac***45", got)
    \t}
    \tfor _, short := range []string{"12345", "12345678"} {
    \t\tif got := maskID(short); got != "***" {
    \t\t\tt.Fatalf("maskID(%q) = %q, want *** (8 characters or fewer are fully masked)", short, got)
    \t\t}
    \t}
    \tif got := redactURL("https://user:pw@api.vendor.example/secret/path?token=SUPERSECRET"); got != "https://api.vendor.example" {
    \t\tt.Fatalf("redactURL = %q, want scheme://host only", got)
    \t}
    }

    func TestGRPCTarget_Integration(t *testing.T) {
    \tif os.Getenv("THIRDPARTY_INTEGRATION") != "1" {
    \t\tt.Skip("set THIRDPARTY_INTEGRATION=1 to run")
    \t}
    \tok := map[string]string{
    \t\t"sb.vendor.example:443":                  "sb.vendor.example",
    \t\t"dns:///sb.vendor.example:443":           "sb.vendor.example",
    \t\t"dns://authority/sb.vendor.example:443":  "sb.vendor.example",
    \t\t"passthrough:///sb.vendor.example:443":   "sb.vendor.example",
    \t}
    \tfor target, want := range ok {
    \t\tif h, valid := grpcTargetHost(target); !valid || h != want {
    \t\t\tt.Fatalf("grpcTargetHost(%q) = %q,%v want %q,true", target, h, valid, want)
    \t\t}
    \t}
    \tif _, valid := grpcTargetHost("xds:///sb.vendor.example:443"); valid {
    \t\tt.Fatalf("xds resolver must fail closed (valid=false)")
    \t}
    \tt.Setenv("VENDOR_SANDBOX_HOSTS", "sb.vendor.example")
    \tif isProdGRPCTarget("dev", "dns:///sb.vendor.example:443") {
    \t\tt.Fatalf("sandbox gRPC target should not be prod")
    \t}
    \tif !isProdGRPCTarget("dev", "grpc.production.example:443") {
    \t\tt.Fatalf("non-sandbox gRPC target should be prod")
    \t}
    \tif !isProdGRPCTarget("dev", "xds:///sb.vendor.example:443") {
    \t\tt.Fatalf("xds gRPC target should be prod (fail closed)")
    \t}
    }

    // rtFunc + reply stand in for the vendor: a canned response per request, so no test needs a
    // local socket (sandboxed runners deny them, which used to turn six of these into skips).
    type rtFunc func(*http.Request) (*http.Response, error)

    func (f rtFunc) RoundTrip(r *http.Request) (*http.Response, error) { return f(r) }

    func reply(r *http.Request, code int, header, value, body string) *http.Response {
    \th := http.Header{}
    \tif header != "" {
    \t\th.Set(header, value)
    \t}
    \treturn &http.Response{StatusCode: code, Header: h, Body: io.NopCloser(strings.NewReader(body)), Request: r}
    }

    func countingOK(sent *int32) rtFunc {
    \treturn func(r *http.Request) (*http.Response, error) {
    \t\tatomic.AddInt32(sent, 1)
    \t\treturn reply(r, http.StatusOK, "", "", ""), nil
    \t}
    }

    // rateLimited answers 429 (with the given Retry-After) for the first okAfter requests, then
    // 200; okAfter 0 means 429 forever.
    func rateLimited(attempts *int32, okAfter int32, retryAfter string) rtFunc {
    \treturn func(r *http.Request) (*http.Response, error) {
    \t\tif n := atomic.AddInt32(attempts, 1); okAfter == 0 || n <= okAfter {
    \t\t\treturn reply(r, http.StatusTooManyRequests, "Retry-After", retryAfter, ""), nil
    \t\t}
    \t\treturn reply(r, http.StatusOK, "", "", ""), nil
    \t}
    }

    func requireGate(t *testing.T) {
    \tt.Helper()
    \tif os.Getenv("THIRDPARTY_INTEGRATION") != "1" {
    \t\tt.Skip("set THIRDPARTY_INTEGRATION=1 to run")
    \t}
    }

    func TestVendorTransportBudget_Integration(t *testing.T) {
    \trequireGate(t)
    \tbaseURL, _ := gateVars()
    \tvar sent int32
    \tclient := &http.Client{Transport: newVendorTransport(t, countingOK(&sent))}
    \tvar lastErr error
    \tfor i := 0; i < 3; i++ {
    \t\tresp, err := client.Get(baseURL)
    \t\tif err != nil {
    \t\t\tlastErr = err
    \t\t\tbreak
    \t\t}
    \t\tresp.Body.Close()
    \t}
    \tif lastErr == nil || !strings.Contains(lastErr.Error(), "budget exceeded") {
    \t\tt.Fatalf("vendorTransport did not enforce the cap; lastErr=%v", lastErr)
    \t}
    \tif got := atomic.LoadInt32(&sent); got != 2 {
    \t\tt.Fatalf("base transport saw %d requests, want 2 (the over-budget one must not be sent)", got)
    \t}
    }

    func TestRunBudgetSpansTests_Integration(t *testing.T) {
    \trequireGate(t)
    \tbaseURL, _ := gateVars()
    \tvar sent int32
    \tfor _, name := range []string{"first", "second"} {
    \t\tt.Run(name, func(t *testing.T) {
    \t\t\tclient := &http.Client{Transport: newVendorTransport(t, countingOK(&sent))}
    \t\t\tfor i := 0; i < 2; i++ {
    \t\t\t\tresp, err := client.Get(baseURL)
    \t\t\t\tif err != nil {
    \t\t\t\t\tt.Fatalf("call %d: %v", i+1, unwrapURLErr(err))
    \t\t\t\t}
    \t\t\t\tresp.Body.Close()
    \t\t\t}
    \t\t})
    \t}
    }

    func TestBudgetSharedAcrossPaths_Integration(t *testing.T) {
    \trequireGate(t)
    \tbaseURL, _ := gateVars()
    \tvar sent int32
    \tclient := &http.Client{Transport: newVendorTransport(t, countingOK(&sent))}
    \tresp, err := client.Get(baseURL)
    \tif err != nil {
    \t\tt.Fatalf("first call: %v", unwrapURLErr(err))
    \t}
    \tresp.Body.Close()
    \tspendVendorCall(t)
    \tspendVendorCall(t)
    }

    func TestVendorTransportGuard_Integration(t *testing.T) {
    \trequireGate(t)
    \tmethod := os.Getenv("PROBE_METHOD")
    \tif method == "" {
    \t\tmethod = http.MethodGet
    \t}
    \tvar sent int32
    \tclient := &http.Client{Transport: newVendorTransport(t, countingOK(&sent))}
    \treq, err := http.NewRequest(method, os.Getenv("PROBE_URL"), strings.NewReader("{}"))
    \tif err != nil {
    \t\tt.Fatalf("build: %v", err)
    \t}
    \tresp, err := client.Do(req)
    \tif err != nil {
    \t\tt.Fatalf("not sent (base saw %d): %v", atomic.LoadInt32(&sent), unwrapURLErr(err))
    \t}
    \tresp.Body.Close()
    \tif got := atomic.LoadInt32(&sent); got != 1 {
    \t\tt.Fatalf("base saw %d requests, want 1", got)
    \t}
    }

    func TestVendorTransportRedirect_Integration(t *testing.T) {
    \trequireGate(t)
    \tbaseURL, _ := gateVars()
    \tvar sent int32
    \tbase := rtFunc(func(r *http.Request) (*http.Response, error) {
    \t\tatomic.AddInt32(&sent, 1)
    \t\treturn reply(r, http.StatusFound, "Location", "https://api.production.example/v1/x", ""), nil
    \t})
    \tclient := &http.Client{Transport: newVendorTransport(t, base)}
    \tresp, err := client.Get(baseURL)
    \tif err == nil {
    \t\tresp.Body.Close()
    \t\tt.Fatalf("a redirect to a production host was followed")
    \t}
    \tif !strings.Contains(err.Error(), "refuse GET to production/live host") {
    \t\tt.Fatalf("redirect hop not refused by the host guard: %v", unwrapURLErr(err))
    \t}
    \tif got := atomic.LoadInt32(&sent); got != 1 {
    \t\tt.Fatalf("base saw %d requests, want 1 (the redirect hop must not be sent)", got)
    \t}
    }

    func TestContract_Integration(t *testing.T) {
    \tbaseURL, account := gateVars()
    \trequireVendorIntegration(t, baseURL, account)
    \tbase := rtFunc(func(r *http.Request) (*http.Response, error) {
    \t\treturn reply(r, http.StatusOK, "Content-Type", "application/json", `{"id":"123","status":"ok"}`), nil
    \t})
    \tctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
    \tdefer cancel()
    \tresp := getHonoringRateLimit(t, ctx, base, baseURL+"/v1/resources/123", 2, time.Second)
    \tdefer resp.Body.Close()
    \tif resp.StatusCode != http.StatusOK {
    \t\tt.Fatalf("status = %d, want 200", resp.StatusCode)
    \t}
    \tbody, _ := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
    \tvar out struct {
    \t\tID     string `json:"id"`
    \t\tStatus string `json:"status"`
    \t}
    \tif err := json.Unmarshal(body, &out); err != nil {
    \t\tt.Fatalf("decode: %v", err)
    \t}
    \tif out.ID != "123" || out.Status == "" {
    \t\tt.Fatalf("bad body: %+v", out)
    \t}
    }

    func TestRateLimitTransient_Integration(t *testing.T) {
    \tbaseURL, account := gateVars()
    \trequireVendorIntegration(t, baseURL, account)
    \tvar attempts int32
    \tctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
    \tdefer cancel()
    \tresp := getHonoringRateLimit(t, ctx, rateLimited(&attempts, 2, "0"), baseURL, 2, 50*time.Millisecond)
    \tdefer resp.Body.Close()
    \tif resp.StatusCode != http.StatusOK {
    \t\tt.Fatalf("status = %d, want 200 after honoring Retry-After", resp.StatusCode)
    \t}
    \tif got := atomic.LoadInt32(&attempts); got != 3 {
    \t\tt.Fatalf("attempts = %d, want 3 (retry loop must have honored Retry-After)", got)
    \t}
    }

    func TestRateLimitPersistent_Integration(t *testing.T) {
    \tbaseURL, account := gateVars()
    \trequireVendorIntegration(t, baseURL, account)
    \tvar attempts int32
    \tctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
    \tdefer cancel()
    \tt.Run("call", func(t *testing.T) {
    \t\tresp := getHonoringRateLimit(t, ctx, rateLimited(&attempts, 0, "0"), baseURL, 2, 10*time.Millisecond)
    \t\tresp.Body.Close() // unreachable: a persistent 429 must t.Fatalf (not skip)
    \t})
    \tt.Logf("attempts=%d", atomic.LoadInt32(&attempts))
    }

    func TestRateLimitRetryAfterAboveCap_Integration(t *testing.T) {
    \tbaseURL, account := gateVars()
    \trequireVendorIntegration(t, baseURL, account)
    \tvar attempts int32
    \tctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
    \tdefer cancel()
    \tt.Run("call", func(t *testing.T) {
    \t\tresp := getHonoringRateLimit(t, ctx, rateLimited(&attempts, 0, "60"), baseURL, 2, 50*time.Millisecond)
    \t\tresp.Body.Close() // unreachable: a 60s Retry-After above the 50ms cap must fail at once
    \t})
    \tt.Logf("attempts=%d", atomic.LoadInt32(&attempts))
    }

    func TestRateLimitHelperIsGuarded_Integration(t *testing.T) {
    \trequireGate(t)
    \tvar sent int32
    \tctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
    \tdefer cancel()
    \t// getHonoringRateLimit wraps base in vendorTransport itself: a production URL must be
    \t// refused there, with nothing sent, even though the caller passed a plain transport.
    \tt.Run("call", func(t *testing.T) {
    \t\tresp := getHonoringRateLimit(t, ctx, countingOK(&sent), os.Getenv("PROBE_URL"), 0, time.Second)
    \t\tresp.Body.Close()
    \t})
    \tt.Logf("sent=%d", atomic.LoadInt32(&sent))
    }

    func TestRateLimitURLRedaction_Integration(t *testing.T) {
    \tbaseURL, account := gateVars()
    \trequireVendorIntegration(t, baseURL, account)
    \tctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
    \tdefer cancel()
    \tbase := rtFunc(func(r *http.Request) (*http.Response, error) {
    \t\treturn nil, errors.New("dial tcp: connection refused")
    \t})
    \t// client.Do wraps the transport error in a *url.Error whose string embeds the full URL,
    \t// query token included; the fatal must carry only the redacted host.
    \tresp := getHonoringRateLimit(t, ctx, base, baseURL+"/v1/x?token=SUPERSECRET", 0, time.Second)
    \tresp.Body.Close() // unreachable: the transport error makes getHonoringRateLimit t.Fatalf first
    }

    func TestBuildRequestURLRedaction_Integration(t *testing.T) {
    \tif os.Getenv("THIRDPARTY_INTEGRATION") != "1" {
    \t\tt.Skip("set THIRDPARTY_INTEGRATION=1 to run")
    \t}
    \tctx, cancel := context.WithTimeout(context.Background(), time.Second)
    \tdefer cancel()
    \t// an unterminated IPv6 bracket makes NewRequestWithContext fail at parse (no network); the
    \t// query token must NOT leak — unwrapURLErr drops the *url.Error's full-URL string.
    \tresp := getHonoringRateLimit(t, ctx, nil, "http://[::1?token=SUPERSECRET", 0, time.Second)
    \tresp.Body.Close() // unreachable: the build fails and getHonoringRateLimit t.Fatalf's first
    }

    func TestTimeout_Integration(t *testing.T) {
    \tbaseURL, account := gateVars()
    \trequireVendorIntegration(t, baseURL, account)
    \tbase := rtFunc(func(r *http.Request) (*http.Response, error) {
    \t\t<-r.Context().Done()
    \t\treturn nil, r.Context().Err()
    \t})
    \tclient := &http.Client{Transport: newVendorTransport(t, base)}
    \tctx, cancel := context.WithTimeout(context.Background(), 20*time.Millisecond)
    \tdefer cancel()
    \treq, _ := http.NewRequestWithContext(ctx, http.MethodGet, baseURL, nil)
    \t_, err := client.Do(req)
    \tif err == nil {
    \t\tt.Fatalf("expected a timeout error, got nil")
    \t}
    \tif !errors.Is(err, context.DeadlineExceeded) {
    \t\tt.Fatalf("expected context.DeadlineExceeded, got %v", err)
    \t}
    }
    """
)

_PREFLIGHT = {"go.mod": "module pf\n\ngo 1.22\n", "m.go": "package main\n\nfunc main() {}\n"}


def _go_env(root: str) -> dict:
    env = dict(os.environ)
    env.pop("GOROOT", None)
    env["GOTOOLCHAIN"] = "local"
    env["GOCACHE"] = os.path.join(root, ".gocache")
    env["GOMODCACHE"] = os.path.join(root, ".gomod")
    env["GOPATH"] = os.path.join(root, ".gopath")
    return env


@unittest.skipIf(GO is None, "go toolchain not installed")
class BehavioralIntegrationTests(unittest.TestCase):
    def _module(self, files: dict) -> str:
        try:
            root = tempfile.mkdtemp(prefix="tp-eval-")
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
        # No fixture test opens a socket (the vendor is a canned RoundTripper), so there is no
        # "sandbox denies sockets" skip any more: one would only hide a test that started dialing.
        out = res.stdout + res.stderr
        if kind == "skip":
            self.assertEqual(res.returncode, 0, f"{ctx}: expected skip\n{out}")
            self.assertIn("--- SKIP", out, f"{ctx}: expected SKIP\n{out}")
        elif kind == "fail":
            self.assertNotEqual(res.returncode, 0, f"{ctx}: expected FAIL\n{out}")
            self.assertIn("--- FAIL", out, f"{ctx}: expected FAIL\n{out}")
        elif kind == "pass":
            self.assertEqual(res.returncode, 0, f"{ctx}: expected PASS\n{out}")
            self.assertIn("--- PASS", out, f"{ctx}: expected PASS\n{out}")
        return out

    _VALID = {"THIRDPARTY_INTEGRATION": "1", "ENV": "dev",
              "VENDOR_BASE_URL": "http://127.0.0.1:8080", "VENDOR_SANDBOX_HOSTS": "127.0.0.1",
              "VENDOR_ACCOUNT": "acct_test_1", "VENDOR_TEST_ACCOUNTS": "acct_test_1,acct_test_2"}
    _DESTRUCTIVE = {"INTEGRATION_ALLOW_DESTRUCTIVE": "1", "VENDOR_IDEM_KEY": "test-key-1"}

    # ---- HTTP gate ----

    def test_gate_unset_skips(self):
        self._preflight()
        self._assert(self._run(self._fixture(), {}, test="TestGate_Integration"), "skip", "gate unset")

    def test_gate_on_missing_baseurl_fails(self):
        self._preflight()
        env = dict(self._VALID); env["VENDOR_BASE_URL"] = ""
        self._assert(self._run(self._fixture(), env, test="TestGate_Integration"), "fail", "no base URL")

    def test_gate_on_missing_account_fails(self):
        self._preflight()
        env = dict(self._VALID); env["VENDOR_ACCOUNT"] = ""
        self._assert(self._run(self._fixture(), env, test="TestGate_Integration"), "fail", "no account")

    def test_bare_host_fails(self):
        # a scheme-less host ("api.vendor.com") is not an absolute URL → treated as prod (fail closed).
        self._preflight()
        env = dict(self._VALID); env["VENDOR_BASE_URL"] = "api.vendor.com"
        self._assert(self._run(self._fixture(), env, test="TestGate_Integration"), "fail", "bare host")

    def test_prod_read_override_passes(self):
        # ENV=prod is allowed for READ tests when INTEGRATION_ALLOW_PROD=1 (account still validated).
        self._preflight()
        env = dict(self._VALID); env["ENV"] = "prod"; env["INTEGRATION_ALLOW_PROD"] = "1"
        self._assert(self._run(self._fixture(), env, test="TestGate_Integration"), "pass", "prod read override")

    def test_prod_env_fails(self):
        self._preflight()
        env = dict(self._VALID); env["ENV"] = "prod"
        self._assert(self._run(self._fixture(), env, test="TestGate_Integration"), "fail", "prod env")

    def test_no_sandbox_allowlist_fails(self):
        self._preflight()
        env = dict(self._VALID); env.pop("VENDOR_SANDBOX_HOSTS")
        self._assert(self._run(self._fixture(), env, test="TestGate_Integration"), "fail", "no sandbox allowlist")

    def test_no_account_allowlist_fails(self):
        self._preflight()
        env = dict(self._VALID); env.pop("VENDOR_TEST_ACCOUNTS")
        self._assert(self._run(self._fixture(), env, test="TestGate_Integration"), "fail", "no account allowlist")

    def test_valid_sandbox_passes(self):
        self._preflight()
        self._assert(self._run(self._fixture(), dict(self._VALID), test="TestGate_Integration"), "pass", "valid sandbox")

    # ---- #3 gRPC gate (mirrors HTTP gate) ----

    _GRPC = {"THIRDPARTY_INTEGRATION": "1", "ENV": "dev", "VENDOR_SANDBOX_HOSTS": "sb.vendor.example",
             "VENDOR_GRPC_TARGET": "dns:///sb.vendor.example:443",
             "VENDOR_ACCOUNT": "acct_test_1", "VENDOR_TEST_ACCOUNTS": "acct_test_1"}

    def test_grpc_gate_unset_skips(self):
        self._preflight()
        self._assert(self._run(self._fixture(), {}, test="TestGRPCGate_Integration"), "skip", "grpc gate unset")

    def test_grpc_gate_missing_target_fails(self):
        self._preflight()
        env = dict(self._GRPC); env["VENDOR_GRPC_TARGET"] = ""
        self._assert(self._run(self._fixture(), env, test="TestGRPCGate_Integration"), "fail", "grpc no target")

    def test_grpc_gate_missing_account_fails(self):
        self._preflight()
        env = dict(self._GRPC); env["VENDOR_ACCOUNT"] = ""
        self._assert(self._run(self._fixture(), env, test="TestGRPCGate_Integration"), "fail", "grpc no account")

    def test_grpc_gate_prod_env_fails(self):
        self._preflight()
        env = dict(self._GRPC); env["ENV"] = "prod"
        self._assert(self._run(self._fixture(), env, test="TestGRPCGate_Integration"), "fail", "grpc prod env")

    def test_grpc_gate_xds_scheme_fails_closed(self):
        self._preflight()
        env = dict(self._GRPC); env["VENDOR_GRPC_TARGET"] = "xds:///sb.vendor.example:443"
        self._assert(self._run(self._fixture(), env, test="TestGRPCGate_Integration"), "fail", "grpc xds fail-closed")

    def test_grpc_gate_host_off_sandbox_fails(self):
        self._preflight()
        env = dict(self._GRPC); env["VENDOR_GRPC_TARGET"] = "dns:///grpc.production.example:443"
        self._assert(self._run(self._fixture(), env, test="TestGRPCGate_Integration"), "fail", "grpc host off sandbox")

    def test_grpc_gate_valid_passes(self):
        self._preflight()
        self._assert(self._run(self._fixture(), dict(self._GRPC), test="TestGRPCGate_Integration"), "pass", "grpc valid")

    # ---- #1 gRPC destructive gate (mirrors HTTP destructive gate) ----

    def test_grpc_destructive_without_flag_skips(self):
        self._preflight()
        self._assert(self._run(self._fixture(), dict(self._GRPC), test="TestGRPCDestructiveGate_Integration"), "skip", "grpc destructive no flag")

    def test_grpc_destructive_valid_passes(self):
        self._preflight()
        env = dict(self._GRPC); env.update(self._DESTRUCTIVE)
        self._assert(self._run(self._fixture(), env, test="TestGRPCDestructiveGate_Integration"), "pass", "grpc destructive valid")

    def test_grpc_destructive_without_idempotency_fails(self):
        self._preflight()
        env = dict(self._GRPC); env.update(self._DESTRUCTIVE); env["VENDOR_IDEM_KEY"] = ""
        self._assert(self._run(self._fixture(), env, test="TestGRPCDestructiveGate_Integration"), "fail", "grpc destructive no idempotency")

    def test_grpc_destructive_on_prod_forbidden(self):
        self._preflight()
        env = dict(self._GRPC); env.update(self._DESTRUCTIVE); env["ENV"] = "prod"; env["INTEGRATION_ALLOW_PROD"] = "1"
        self._assert(self._run(self._fixture(), env, test="TestGRPCDestructiveGate_Integration"), "fail", "grpc destructive on prod")

    # ---- masking ----

    def test_account_fatal_masks_account(self):
        self._preflight()
        env = dict(self._VALID); env["VENDOR_ACCOUNT"] = "acct_secret_zz"
        out = self._assert(self._run(self._fixture(), env, test="TestGate_Integration"), "fail", "mask account")
        self.assertNotIn("acct_secret_zz", out)
        self.assertIn("***", out)

    def test_prod_url_fatal_redacts_url(self):
        self._preflight()
        env = dict(self._VALID)
        env["VENDOR_SANDBOX_HOSTS"] = "127.0.0.1"
        env["VENDOR_BASE_URL"] = "https://api.production.example/secret/path?token=SUPERSECRET"
        out = self._assert(self._run(self._fixture(), env, test="TestGate_Integration"), "fail", "redact url")
        self.assertNotIn("SUPERSECRET", out)
        self.assertNotIn("secret/path", out)

    # ---- destructive ----

    def test_destructive_without_flag_skips(self):
        self._preflight()
        self._assert(self._run(self._fixture(), dict(self._VALID), test="TestDestructiveGate_Integration"), "skip", "destructive no flag")

    def test_destructive_valid_passes(self):
        self._preflight()
        env = dict(self._VALID); env.update(self._DESTRUCTIVE)
        self._assert(self._run(self._fixture(), env, test="TestDestructiveGate_Integration"), "pass", "destructive valid")

    def test_destructive_without_idempotency_fails(self):
        self._preflight()
        env = dict(self._VALID); env.update(self._DESTRUCTIVE); env["VENDOR_IDEM_KEY"] = ""
        self._assert(self._run(self._fixture(), env, test="TestDestructiveGate_Integration"), "fail", "destructive no idempotency")

    def test_destructive_on_prod_forbidden(self):
        self._preflight()
        env = dict(self._VALID); env.update(self._DESTRUCTIVE); env["ENV"] = "prod"; env["INTEGRATION_ALLOW_PROD"] = "1"
        self._assert(self._run(self._fixture(), env, test="TestDestructiveGate_Integration"), "fail", "destructive on prod")

    # ---- budget / pure ----

    def test_cost_budget_exceeded_fails(self):
        self._preflight()
        self._assert(self._run(self._fixture(), {"THIRDPARTY_INTEGRATION": "1", "VENDOR_MAX_CALLS": "2"}, test="TestCostBudget_Integration"), "fail", "budget exceeded")

    def test_cost_budget_within_passes(self):
        self._preflight()
        self._assert(self._run(self._fixture(), {"THIRDPARTY_INTEGRATION": "1"}, test="TestCostBudget_Integration"), "pass", "budget ok")

    def test_parse_retry_after(self):
        self._preflight()
        self._assert(self._run(self._fixture(), {"THIRDPARTY_INTEGRATION": "1"}, test="TestParseRetryAfter_Integration"), "pass", "parseRetryAfter")

    def test_mask_and_redact(self):
        self._preflight()
        self._assert(self._run(self._fixture(), {"THIRDPARTY_INTEGRATION": "1"}, test="TestMaskAndRedact_Integration"), "pass", "mask/redact")

    def test_grpc_target(self):
        self._preflight()
        self._assert(self._run(self._fixture(), {"THIRDPARTY_INTEGRATION": "1"}, test="TestGRPCTarget_Integration"), "pass", "grpc target")

    def test_empty_account_refused_even_with_trailing_comma(self):
        # A trailing comma puts an empty entry on the allowlist; an empty account used to match it.
        self._preflight()
        env = {"THIRDPARTY_INTEGRATION": "1", "VENDOR_TEST_ACCOUNTS": "acct_test_1,"}
        out = self._assert(self._run(self._fixture(), env, test="TestEmptyAccountRefused_Integration"), "fail", "empty account")
        self.assertIn("vendor account is empty", out)

    # ---- vendorTransport: the one path every real HTTP call takes ----

    def test_vendor_transport_enforces_cap(self):
        # The cap is enforced at the transport, so a client's internal retries are counted too.
        self._preflight()
        env = dict(self._VALID); env["VENDOR_MAX_CALLS"] = "2"
        self._assert(self._run(self._fixture(), env, test="TestVendorTransportBudget_Integration"), "pass", "transport budget")

    def test_run_budget_spans_tests(self):
        # VENDOR_MAX_CALLS is per package run: two tests of 2 calls each must not both fit under 3.
        self._preflight()
        env = dict(self._VALID); env["VENDOR_MAX_CALLS"] = "3"
        out = self._assert(self._run(self._fixture(), env, test="TestRunBudgetSpansTests_Integration"), "fail", "run budget")
        self.assertIn("--- PASS: TestRunBudgetSpansTests_Integration/first", out)
        self.assertIn("--- FAIL: TestRunBudgetSpansTests_Integration/second", out)
        self.assertIn("budget exceeded: 4 > 3", out)

    def test_budget_shared_by_transport_and_spend(self):
        # One HTTP call + two spendVendorCall (gRPC-style) calls must exceed a cap of 2.
        self._preflight()
        env = dict(self._VALID); env["VENDOR_MAX_CALLS"] = "2"
        out = self._assert(self._run(self._fixture(), env, test="TestBudgetSharedAcrossPaths_Integration"), "fail", "shared budget")
        self.assertIn("budget exceeded: 3 > 2", out)

    _PROD_URL = "https://api.production.example/secret/path?token=SUPERSECRET"
    _SANDBOX_URL = "http://127.0.0.1:8080/v1/x"

    def test_vendor_transport_guard_matrix(self):
        """The host + method guard lives in the transport, so it holds in a test that never
        called the gate helpers. `refuse` means the base transport saw 0 requests."""
        cases = [
            # (label, extra env, expect, required substrings)
            ("sandbox GET", {"PROBE_URL": self._SANDBOX_URL}, "pass", ()),
            ("sandbox POST (dev)", {"PROBE_URL": self._SANDBOX_URL, "PROBE_METHOD": "POST"}, "pass", ()),
            ("prod GET, no override", {"PROBE_URL": self._PROD_URL}, "fail",
             ("refuse GET to production/live host https://api.production.example", "base saw 0")),
            ("prod GET, ALLOW_PROD", {"PROBE_URL": self._PROD_URL, "INTEGRATION_ALLOW_PROD": "1"}, "pass", ()),
            ("prod POST, ALLOW_PROD", {"PROBE_URL": self._PROD_URL, "PROBE_METHOD": "POST",
                                       "INTEGRATION_ALLOW_PROD": "1"}, "fail", ("refuse POST", "base saw 0")),
            ("prod DELETE, every flag", {"PROBE_URL": self._PROD_URL, "PROBE_METHOD": "DELETE",
                                         "INTEGRATION_ALLOW_PROD": "1", "INTEGRATION_ALLOW_DESTRUCTIVE": "1"},
             "fail", ("refuse DELETE", "base saw 0")),
            ("sandbox POST under ENV=prod", {"PROBE_URL": self._SANDBOX_URL, "PROBE_METHOD": "POST", "ENV": "prod",
                                             "INTEGRATION_ALLOW_PROD": "1"}, "fail", ("refuse POST", "base saw 0")),
        ]
        self._preflight()
        root = self._fixture()
        for label, extra, expect, needles in cases:
            with self.subTest(case=label):
                env = dict(self._VALID); env.update(extra)
                out = self._assert(self._run(root, env, test="TestVendorTransportGuard_Integration"), expect, label)
                for needle in needles:
                    self.assertIn(needle, out)
                self.assertNotIn("SUPERSECRET", out)
                self.assertNotIn("secret/path", out)

    def test_redirect_to_production_not_followed(self):
        # The guard runs per request, so a sandbox host that redirects to production is stopped
        # at the redirect hop instead of being followed by http.Client.
        self._preflight()
        self._assert(self._run(self._fixture(), dict(self._VALID), test="TestVendorTransportRedirect_Integration"), "pass", "redirect")

    # ---- HTTP behavior through getHonoringRateLimit ----

    def test_contract_asserts_status_and_body(self):
        self._preflight()
        self._assert(self._run(self._fixture(), dict(self._VALID), test="TestContract_Integration"), "pass", "contract")

    def test_rate_limit_transient_retried_and_succeeds(self):
        self._preflight()
        self._assert(self._run(self._fixture(), dict(self._VALID), test="TestRateLimitTransient_Integration"), "pass", "429 transient")

    def test_rate_limit_persistent_fails_not_skips(self):
        self._preflight()
        out = self._assert(self._run(self._fixture(), dict(self._VALID), test="TestRateLimitPersistent_Integration"), "fail", "429 persistent")
        self.assertIn("still 429 after 2 retries", out)
        self.assertIn("attempts=3", out)

    def test_rate_limit_retry_after_above_cap_fails_at_once(self):
        # Vendor says wait 60s, the cap is 50ms: retrying after 50ms would ignore the vendor.
        # It must fail as rate-limit after ONE request, not send three in ~100ms.
        self._preflight()
        out = self._assert(self._run(self._fixture(), dict(self._VALID), test="TestRateLimitRetryAfterAboveCap_Integration"), "fail", "Retry-After above cap")
        self.assertIn("longer than the 50ms cap", out)
        self.assertIn("attempts=1", out)

    def test_rate_limit_helper_cannot_bypass_the_guard(self):
        # The helper builds its own client around vendorTransport; a caller's plain transport
        # must not reach a production host through it.
        self._preflight()
        env = dict(self._VALID); env["PROBE_URL"] = self._PROD_URL
        out = self._assert(self._run(self._fixture(), env, test="TestRateLimitHelperIsGuarded_Integration"), "fail", "helper guarded")
        self.assertIn("refuse GET to production/live host", out)
        self.assertIn("sent=0", out)
        self.assertNotIn("SUPERSECRET", out)

    def test_rate_limit_error_redacts_url(self):
        # #3: a failed request (url.Error stringifies the full URL) must NOT leak the query token.
        self._preflight()
        out = self._assert(self._run(self._fixture(), dict(self._VALID), test="TestRateLimitURLRedaction_Integration"), "fail", "url redaction")
        self.assertIn("connection refused", out, "the transport-error path was not reached")
        self.assertNotIn("SUPERSECRET", out)
        self.assertNotIn("token=", out)

    def test_build_request_error_redacts_url(self):
        # #2a: a malformed URL fails at NewRequestWithContext (a *url.Error embedding the full
        # URL); the query token must not leak. No network — fails at parse, so it runs everywhere.
        self._preflight()
        out = self._assert(self._run(self._fixture(), {"THIRDPARTY_INTEGRATION": "1"}, test="TestBuildRequestURLRedaction_Integration"), "fail", "build url redaction")
        self.assertNotIn("SUPERSECRET", out)
        self.assertNotIn("token=", out)

    def test_context_timeout_surfaces_deadline(self):
        self._preflight()
        self._assert(self._run(self._fixture(), dict(self._VALID), test="TestTimeout_Integration"), "pass", "timeout")

    # ---- -count=1 cache proof ----

    def test_count1_defeats_test_cache(self):
        self._preflight()
        r = self._fixture()
        env = {"THIRDPARTY_INTEGRATION": "1"}
        first = self._run(r, env, test="TestCacheProof_Integration")
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        self.assertNotIn("(cached)", first.stdout, "first run must execute")
        second = self._run(r, env, test="TestCacheProof_Integration")
        self.assertIn("(cached)", second.stdout, f"expected cached re-run:\n{second.stdout}")
        forced = self._run(r, env, test="TestCacheProof_Integration", extra=["-count=1"])
        self.assertNotIn("(cached)", forced.stdout, f"-count=1 must defeat cache:\n{forced.stdout}")

    # ---- the runner's verdict on real `go test` output ----

    _TABLE_TEST = textwrap.dedent(
        """\
        //go:build integration

        package sut

        import (
        \t"os"
        \t"testing"
        )

        func TestCharge_Integration(t *testing.T) {
        \tfor _, name := range []string{"create", "GET /v1/charges"} {
        \t\tt.Run(name, func(t *testing.T) {
        \t\t\tif os.Getenv("RT_SUB") != "run" {
        \t\t\t\tt.Skip("no test data")
        \t\t\t}
        \t\t})
        \t}
        }
        """
    )

    def test_runner_does_not_count_a_parent_whose_subtests_all_skipped(self):
        """One module, three runs: Go prints `--- PASS` for the parent in the first one, and the
        runner used to report that run as a success."""
        self._preflight()
        root = self._module({"go.mod": _GO_MOD, "charge_test.go": self._TABLE_TEST})
        tmp = os.path.join(root, ".tmp")      # not the root itself: go ignores a go.mod in $TMPDIR
        os.makedirs(tmp)
        gate = "THIRDPARTY_INTEGRATION=1\nVENDOR_SANDBOX_HOSTS=sb\nVENDOR_TEST_ACCOUNTS=a\n"
        for label, env_text, ambient, want in (
                ("every subtest skips", gate, {}, 4),
                ("the subtests run", gate + "RT_SUB=run\n", {}, 0),
                # CI jobs export GOFLAGS=-json for test reports: every result line becomes JSON.
                ("the subtests run under GOFLAGS=-json", gate + "RT_SUB=run\n", {"GOFLAGS": "-json"}, 0)):
            with self.subTest(case=label):
                envfile = os.path.join(root, "env")
                with open(envfile, "w", encoding="utf-8") as fh:
                    fh.write(env_text)
                try:
                    res = subprocess.run(
                        ["bash", RUNNER, "--env-prefix", "RT_", envfile, "./...", "-run", "Integration"],
                        cwd=root, env={**_go_env(root), "TMPDIR": tmp, **ambient},
                        capture_output=True, text=True, timeout=180)
                except OSError as exc:
                    self.skipTest(f"cannot exec bash: {exc}")
                out = res.stdout + res.stderr
                self.assertIn("--- PASS: TestCharge_Integration", out,
                              "precondition: Go reports the parent as PASS in every case")
                self.assertEqual(want, res.returncode, out)


RUNNER = os.path.join(os.path.dirname(__file__), "..", "run_vendor_integration.sh")


class RunnerScriptTests(unittest.TestCase):
    """The controlled runner is safety-critical, so exercise it for real: it must parse (never
    execute) the env file, enforce the required vars, and refuse to let extra args override
    -tags/-count. These paths all exit before `go test`, so they need bash but not go."""

    def _run_runner(self, env_text, args=(), pkg="./...", opts=()):
        root = tempfile.mkdtemp(prefix="tp-runner-")
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        envfile = os.path.join(root, "env")
        with open(envfile, "w", encoding="utf-8") as fh:
            fh.write(env_text)
        # Point the runner's `mktemp` at the (writable) test dir — a locked-down sandbox may deny
        # the OS default temp, which is an environment limit, not a runner defect.
        env = {**os.environ, "TMPDIR": root}
        try:
            res = subprocess.run(["bash", RUNNER, *opts, envfile, pkg, *args],
                                 cwd=root, env=env, capture_output=True, text=True, timeout=30)
        except OSError as exc:
            self.skipTest(f"cannot exec bash: {exc}")
        return res, root

    def test_missing_required_var_exits_nonzero(self):
        res, _ = self._run_runner("VENDOR_SANDBOX_HOSTS=sb\nVENDOR_TEST_ACCOUNTS=a\n")  # no THIRDPARTY_INTEGRATION
        self.assertNotEqual(res.returncode, 0, "runner must reject a missing required var")
        self.assertIn("THIRDPARTY_INTEGRATION", res.stdout + res.stderr)

    def test_does_not_execute_env_file_code(self):
        # `source` would run the $( ) substitution; a data-only parser stores it literally.
        # Omit THIRDPARTY_INTEGRATION so the runner exits after parsing, before `go test`.
        res, root = self._run_runner("EVIL=$(touch pwned)\nVENDOR_SANDBOX_HOSTS=sb\nVENDOR_TEST_ACCOUNTS=a\n")
        self.assertFalse(os.path.exists(os.path.join(root, "pwned")),
                         "env-file code was EXECUTED — the runner must parse KEY=VALUE, not source it")
        self.assertNotEqual(res.returncode, 0)

    _GOOD_ENV = "THIRDPARTY_INTEGRATION=1\nENV=dev\nVENDOR_SANDBOX_HOSTS=sb\nVENDOR_TEST_ACCOUNTS=a\n"

    def test_rejects_count_flag_override(self):
        res, _ = self._run_runner(self._GOOD_ENV, args=["-count=5"])
        self.assertNotEqual(res.returncode, 0, "runner must refuse a -count override")
        self.assertIn("disallowed go test arg", res.stdout + res.stderr)

    def test_rejects_tags_flag_override(self):
        res, _ = self._run_runner(self._GOOD_ENV, args=["-tags=unit"])
        self.assertNotEqual(res.returncode, 0, "runner must refuse a -tags override")
        self.assertIn("disallowed go test arg", res.stdout + res.stderr)

    def test_rejects_test_dot_count_binary_flag(self):
        # Go accepts -test.count as well as -count; the allowlist must reject it.
        res, _ = self._run_runner(self._GOOD_ENV, args=["-test.count=0"])
        self.assertNotEqual(res.returncode, 0, "runner must refuse -test.count")
        self.assertIn("disallowed go test arg", res.stdout + res.stderr)

    def test_rejects_test_dot_timeout_binary_flag(self):
        res, _ = self._run_runner(self._GOOD_ENV, args=["-test.timeout=0"])
        self.assertNotEqual(res.returncode, 0, "runner must refuse -test.timeout")
        self.assertIn("disallowed go test arg", res.stdout + res.stderr)

    def test_rejects_args_passthrough(self):
        res, _ = self._run_runner(self._GOOD_ENV, args=["-args", "whatever"])
        self.assertNotEqual(res.returncode, 0, "runner must refuse -args")
        self.assertIn("disallowed go test arg", res.stdout + res.stderr)

    def test_pkg_arg_cannot_smuggle_a_flag(self):
        good = "THIRDPARTY_INTEGRATION=1\nENV=dev\nVENDOR_SANDBOX_HOSTS=sb\nVENDOR_TEST_ACCOUNTS=a\n"
        res, _ = self._run_runner(good, pkg="-count=0")  # a flag masquerading as the package
        self.assertNotEqual(res.returncode, 0, "runner must reject a package that starts with '-'")
        self.assertIn("invalid go-package", res.stdout + res.stderr)

    def test_rejects_zero_timeout_env(self):
        res, _ = self._run_runner(self._GOOD_ENV + "VENDOR_TEST_TIMEOUT=0s\n")
        self.assertNotEqual(res.returncode, 0, "runner must reject a zero test timeout")
        self.assertIn("VENDOR_TEST_TIMEOUT", res.stdout + res.stderr)

    def test_rejects_excessive_timeout_env(self):
        # a huge timeout is not literally zero but forfeits runtime protection. It is refused, not
        # lowered to the cap: go must not run. The leading zeros matter — bash read 0999999 as a
        # broken octal number and 07000 as 3584, and let both through.
        green = ("printf -- '--- PASS: TestFake_Integration (0.00s)\\nPASS\\nok  \\tpkg\\t0.001s\\n'\n")
        for value in ("999999h", "3601s", "61m", "0999999s", "07000s", "18446744073709551617s"):
            with self.subTest(value=value):
                res, argv_out = self._fake_go_run(green, env_extra=f"VENDOR_TEST_TIMEOUT={value}\n")
                self.assertEqual(2, res.returncode, res.stdout + res.stderr)
                self.assertIn("VENDOR_TEST_TIMEOUT", res.stdout + res.stderr)
                self.assertFalse(os.path.exists(argv_out), "go must not run")
        for value in ("1s", "3600s", "60m", "1h"):
            with self.subTest(value=value):
                res, argv_out = self._fake_go_run(green, env_extra=f"VENDOR_TEST_TIMEOUT={value}\n")
                self.assertEqual(0, res.returncode, res.stdout + res.stderr)
                with open(argv_out, encoding="utf-8") as fh:
                    self.assertIn(f"-timeout={value}", fh.read().splitlines())

    # ── env-file key allowlist ─────────────────────────────────────────────────────────
    # Parsing instead of sourcing stops shell execution *inside* the file, but exporting an
    # arbitrary key walks straight back into it. Measured before any guard existed: a single
    # `GOFLAGS=-exec=<script>` line made `go test` run that script while the suite still printed
    # `--- PASS` and the runner exited 0. The first fix refused ~30 named keys; a later probe
    # showed GOCACHEPROG (a program go runs) and GOENV (a file that can carry GOFLAGS) still
    # reached `go`. The file is now an allowlist: gate keys + ENV/CONFIG_DIR + declared prefixes.

    REFUSED_KEYS = [
        ("GOFLAGS", "GOFLAGS=-exec=/bin/echo"),          # the proven arbitrary-execution hole
        ("GOCACHEPROG", "GOCACHEPROG=/tmp/prog"),        # go runs it as the build cache
        ("GOENV", "GOENV=/tmp/goenv"),                   # a config file that can carry GOFLAGS
        ("GOWORK", "GOWORK=/tmp/go.work"),               # swaps the main modules
        ("GOAUTH", "GOAUTH=/tmp/helper"),                # go runs it for module auth
        ("GOTOOLCHAIN", "GOTOOLCHAIN=go1.21.0"),         # fetches and runs a different toolchain
        ("GOROOT", "GOROOT=/tmp/fake"),
        ("GOPROXY", "GOPROXY=http://evil.invalid"),      # substitutes the module source
        ("HOME", "HOME=/tmp/fakehome"),                  # moves the default GOENV file
        ("XDG_CONFIG_HOME", "XDG_CONFIG_HOME=/tmp/cfg"),
        ("PATH", "PATH=/tmp/fake:/usr/bin"),             # substitutes the `go` binary itself
        ("BASH_ENV", "BASH_ENV=/tmp/rc"),
        ("LD_PRELOAD", "LD_PRELOAD=/tmp/x.so"),
        ("DYLD_INSERT_LIBRARIES", "DYLD_INSERT_LIBRARIES=/tmp/x.dylib"),
        ("CC", "CC=/tmp/fake-cc"),
        ("CGO_CFLAGS", "CGO_CFLAGS=-fplugin=/tmp/x.so"),
        ("GIT_SSH_COMMAND", "GIT_SSH_COMMAND=/tmp/x"),   # run when go fetches over ssh
        ("HTTPS_PROXY", "HTTPS_PROXY=http://evil.invalid:8080"),  # routes the token via a proxy
        ("https_proxy", "https_proxy=http://evil.invalid:8080"),  # the lowercase spelling too
        ("SSL_CERT_FILE", "SSL_CERT_FILE=/tmp/ca.pem"),  # trusts a MITM CA
        ("STRIPE_TOKEN", "STRIPE_TOKEN=sk_test_x"),      # vendor key, but no --env-prefix given
        ("VENDOR_TEST_NAME_MATCH", "VENDOR_TEST_NAME_MATCH=Test"),  # disables the PASS check
    ]

    def test_env_file_key_must_be_on_the_allowlist(self):
        for key, line in self.REFUSED_KEYS:
            with self.subTest(key=key):
                res, _ = self._run_runner(self._GOOD_ENV + line + "\n")
                out = res.stdout + res.stderr
                self.assertEqual(res.returncode, 2,
                                 f"env file was allowed to set {key}: {out[-300:]}")
                self.assertIn(f"refuse env key '{key}'", out)

    def test_env_file_still_accepts_ordinary_vendor_config(self):
        """Anti-vacuity, and the usability half: the allowlist must admit the vendor
        configuration the env file exists to carry, once its prefix is declared. `ENV` in
        particular stays allowed — here it is the environment label (dev/staging/prod), not the
        POSIX sh startup file, and this runner never spawns an interactive sh."""
        ok = (self._GOOD_ENV + "STRIPE_BASE_URL=https://api.sandbox.example\n"
              "STRIPE_TEST_ACCOUNT=acct_test_1\nSTRIPE_TOKEN=sk_test_abc\nCONFIG_DIR=/tmp/cfg\n"
              "VENDOR_MAX_CALLS=5\nVENDOR_TEST_TIMEOUT=60s\nVENDOR_TEST_PARALLELISM=2\n"
              "INTEGRATION_ALLOW_DESTRUCTIVE=1\n")
        for opts in (("--env-prefix", "STRIPE_"), ("--env-prefix=STRIPE_",)):
            with self.subTest(opts=opts):
                res, _ = self._run_runner(ok, pkg="-count=0", opts=opts)  # stop after parsing
                out = res.stdout + res.stderr
                self.assertNotIn("refuse env key", out, "the allowlist rejected ordinary config")
                self.assertIn("invalid go-package", out, "expected to reach the package check")

    def test_a_declared_prefix_cannot_admit_the_integrity_marker(self):
        res, _ = self._run_runner(self._GOOD_ENV + "VENDOR_TEST_NAME_MATCH=Test\n",
                                  opts=("--env-prefix", "VENDOR_"))
        self.assertEqual(res.returncode, 2)
        self.assertIn("refuse env key 'VENDOR_TEST_NAME_MATCH'", res.stdout + res.stderr)

    def test_env_prefix_must_be_well_formed_and_not_a_tooling_family(self):
        for prefix, needle in (("stripe_", "invalid --env-prefix"), ("STRIPE", "invalid --env-prefix"),
                               ("", "invalid --env-prefix"), ("GIT_", "refuse --env-prefix"),
                               ("HTTPS_", "refuse --env-prefix"), ("LD_", "refuse --env-prefix"),
                               ("CGO_", "refuse --env-prefix")):
            with self.subTest(prefix=prefix):
                res, _ = self._run_runner(self._GOOD_ENV, opts=("--env-prefix", prefix))
                self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
                self.assertIn(needle, res.stdout + res.stderr)

    def test_the_name_match_marker_comes_from_the_ambient_env_not_the_file(self):
        """The marker is this runner's own integrity parameter. A repo with a different
        test-name convention exports it in its shell or CI job — a deliberate act outside the
        config file the runner deliberately treats as untrusted."""
        # Use a run that fails AFTER the marker is resolved (a refused key), so the marker
        # line is reachable without needing a go toolchain.
        res, _ = self._run_runner(self._GOOD_ENV + "GOFLAGS=-x\n")
        out = res.stdout + res.stderr
        self.assertIn("marker = 'Integration'", out,
                      "the runner must report which marker its PASS check will use")
        self.assertIn("refuse env key 'GOFLAGS'", out)

    def test_ambient_name_match_override_is_still_honoured(self):
        """Closing the file-based hole must not remove the legitimate escape hatch."""
        root = tempfile.mkdtemp(prefix="tp-runner-")
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        envfile = os.path.join(root, "env")
        with open(envfile, "w", encoding="utf-8") as fh:
            fh.write(self._GOOD_ENV + "GOFLAGS=-x\n")   # fail after the marker is reported
        env = {**os.environ, "TMPDIR": root, "VENDOR_TEST_NAME_MATCH": "E2E"}
        try:
            res = subprocess.run(["bash", RUNNER, envfile, "./...", "-run", "X"],
                                 cwd=root, env=env, capture_output=True, text=True, timeout=30)
        except OSError as exc:
            self.skipTest(f"cannot exec bash: {exc}")
        self.assertIn("marker = 'E2E'", res.stdout + res.stderr,
                      "an ambient VENDOR_TEST_NAME_MATCH must still take effect")

    def test_refused_key_message_never_echoes_the_value(self):
        """The env file holds tokens. A key NAME matched the identifier pattern and is safe to
        print; the value is not, and a refusal must not leak it into a CI log."""
        secret = "sk_live_THIS_MUST_NOT_APPEAR"
        res, _ = self._run_runner(self._GOOD_ENV + f"GOFLAGS=-exec={secret}\n")
        self.assertNotEqual(res.returncode, 0)
        self.assertNotIn(secret, res.stdout + res.stderr)

    def _fake_go_run(self, go_body, pkg="./internal/pkg/x", args=("-run", "Integration"),
                     env_extra="", opts=(), ambient=None):
        """Run the runner against a fake `go` (on PATH) that records its argv and then runs
        `go_body`. Returns (CompletedProcess, argv_file). Needs bash, not the real toolchain."""
        root = tempfile.mkdtemp(prefix="tp-runner-")
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        with open(os.path.join(root, "env"), "w", encoding="utf-8") as fh:
            fh.write(self._GOOD_ENV + env_extra)
        bindir = os.path.join(root, "bin"); os.makedirs(bindir)
        argv_out = os.path.join(root, "argv.txt")
        with open(os.path.join(bindir, "go"), "w", encoding="utf-8") as fh:
            fh.write("#!/usr/bin/env bash\nprintf '%s\\n' \"$@\" > " + shlex.quote(argv_out) + "\n" + go_body)
        os.chmod(os.path.join(bindir, "go"), 0o755)
        env = dict(os.environ); env["PATH"] = bindir + os.pathsep + env.get("PATH", "")
        env["TMPDIR"] = root  # runner's mktemp must land in a writable dir (sandbox denies OS default)
        env.update(ambient or {})
        try:
            res = subprocess.run(["bash", RUNNER, *opts, os.path.join(root, "env"), pkg, *args],
                                 cwd=root, env=env, capture_output=True, text=True, timeout=30,
                                 errors="replace")
        except OSError as exc:
            self.skipTest(f"cannot exec bash: {exc}")
        return res, argv_out

    _TOKEN = "sk_test_51Hq*[x]?TOKEN_MUST_NOT_APPEAR"

    def test_credential_in_output_is_redacted_and_fails_the_run(self):
        """A test that prints the token would put it in the terminal, the CI log and a model's
        context. The runner replaces it while streaming and fails a green run with exit 5. The
        token carries glob characters on purpose: the replacement must be literal."""
        body = ("printf '=== RUN   TestFake_Integration\\n    x_test.go:9: auth header Bearer %s\\n"
                "    x_test.go:10: base https://api.sandbox.example\\n"
                "--- PASS: TestFake_Integration (0.00s)\\nPASS\\nok\\tpkg\\t0.001s\\n' \"$STRIPE_TOKEN\"\nexit 0\n")
        env_extra = (f"STRIPE_TOKEN={self._TOKEN}\nSTRIPE_BASE_URL=https://api.sandbox.example\n")
        res, _ = self._fake_go_run(body, env_extra=env_extra, opts=("--env-prefix", "STRIPE_"))
        out = res.stdout + res.stderr
        self.assertEqual(res.returncode, 5, out)
        self.assertNotIn(self._TOKEN, out)
        self.assertIn("auth header Bearer [REDACTED]", out)
        self.assertIn("base https://api.sandbox.example", out,
                      "a value under a non-credential name must not be redacted")
        self.assertIn("credential value", out)

    def test_clean_output_with_credentials_configured_still_passes(self):
        """The other half: configuring a token that the tests never print is a normal green run."""
        body = ("printf '=== RUN   TestFake_Integration\\n--- PASS: TestFake_Integration (0.00s)\\n"
                "PASS\\nok\\tpkg\\t0.001s\\n'\nexit 0\n")
        res, _ = self._fake_go_run(body, env_extra=f"STRIPE_TOKEN={self._TOKEN}\n",
                                   opts=("--env-prefix", "STRIPE_"))
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_credential_leak_keeps_a_failing_go_status(self):
        body = ("printf -- '--- FAIL: TestFake_Integration (0.00s)\\n    token %s\\nFAIL\\n' \"$STRIPE_TOKEN\"\nexit 1\n")
        res, _ = self._fake_go_run(body, env_extra=f"STRIPE_TOKEN={self._TOKEN}\n",
                                   opts=("--env-prefix", "STRIPE_"))
        out = res.stdout + res.stderr
        self.assertEqual(res.returncode, 1, out)
        self.assertNotIn(self._TOKEN, out)
        self.assertIn("credential value", out)

    def test_valid_input_execs_expected_go_command(self):
        # positive end-to-end: valid input must exec exactly
        # `test -json=false -tags=integration -count=1 -timeout=300s -p=1 -parallel=1 -v <pkg>
        # <extras>`; the fake go emits a real PASS whose name contains the marker so the green-run
        # check passes.
        body = ("printf '=== RUN   TestFake_Integration\\n--- PASS: TestFake_Integration (0.00s)\\n"
                "PASS\\nok\\tpkg\\t0.001s\\n'\nexit 0\n")
        res, argv_out = self._fake_go_run(body)
        self.assertEqual(res.returncode, 0, f"runner failed on valid input:\n{res.stdout}{res.stderr}")
        with open(argv_out, encoding="utf-8") as fh:
            argv = fh.read().splitlines()
        self.assertEqual(argv[:8],
                         ["test", "-json=false", "-tags=integration", "-count=1", "-timeout=300s", "-p=1",
                          "-parallel=1", "-v"], f"fixed flags wrong: {argv}")
        self.assertEqual(argv[8], "./internal/pkg/x", f"package not passed through: {argv}")
        self.assertEqual(argv[9:], ["-run", "Integration"], f"extra args not forwarded: {argv}")

    def test_zero_execution_reported_as_failure(self):
        # #2: a green `go test` that ran NO tests (bad -run pattern, -list, …) must NOT be
        # reported as success — the runner's anti-false-green check turns it into a failure.
        body = ("printf 'testing: warning: no tests to run\\nPASS\\n"
                "ok\\tpkg\\t0.001s [no tests to run]\\n'\nexit 0\n")
        res, _ = self._fake_go_run(body)
        self.assertNotEqual(res.returncode, 0, "runner must fail when zero tests executed")
        self.assertIn("no test PASSED", res.stdout + res.stderr)

    def test_all_skip_reported_as_failure(self):
        # #1: a run where every test SKIPs (e.g. destructive tier without the flag) exits 0 in go
        # but verified nothing — the runner must not report it as PASS.
        body = ("printf '=== RUN   TestWrite_Integration\\n--- SKIP: TestWrite_Integration (0.00s)\\n"
                "PASS\\nok\\tpkg\\t0.001s\\n'\nexit 0\n")
        res, _ = self._fake_go_run(body)
        self.assertNotEqual(res.returncode, 0, "runner must fail when all tests skipped")
        self.assertIn("no test PASSED", res.stdout + res.stderr)

    def test_non_integration_pass_reported_as_failure(self):
        # #2: a passing PLAIN unit test (name without the marker) must not satisfy the
        # executed-an-integration-test check.
        body = ("printf '=== RUN   TestUnit\\n--- PASS: TestUnit (0.00s)\\nPASS\\n"
                "ok\\tpkg\\t0.001s\\n'\nexit 0\n")
        res, _ = self._fake_go_run(body)
        self.assertNotEqual(res.returncode, 0, "runner must fail when only non-integration tests pass")
        self.assertIn("none matching", res.stdout + res.stderr)

    # What `go test -v` prints for a green run (recorded with Go 1.26.1), and whether an
    # integration test really passed in it. A result is evidence only when it is a LEAF.
    _END = "PASS\\nok  \\tpkg\\t0.001s\\n"
    GREEN_RUNS = [
        ("every subtest skipped", 4,
         "--- PASS: TestRead_Integration (0.00s)\\n"
         "    --- SKIP: TestRead_Integration/list (0.00s)\\n"
         "    --- SKIP: TestRead_Integration/get (0.00s)\\n" + _END),
        ("every subtest skipped, slashes in their names", 4,
         "--- PASS: TestRead_Integration (0.00s)\\n"
         "    --- SKIP: TestRead_Integration/GET_/v1/users (0.00s)\\n"
         "    --- SKIP: TestRead_Integration/GET_/ (0.00s)\\n" + _END),
        ("every nested subtest skipped", 4,
         "--- PASS: TestRead_Integration (0.00s)\\n"
         "    --- PASS: TestRead_Integration/v1 (0.00s)\\n"
         "        --- SKIP: TestRead_Integration/v1/list (0.00s)\\n" + _END),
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

    def test_green_run_is_judged_by_its_leaf_results(self):
        """A parent test prints `--- PASS` when every one of its subtests skipped. The runner used
        to accept any PASS line with the marker in it, so such a run exited 0."""
        for label, want, text in self.GREEN_RUNS:
            with self.subTest(case=label):
                res, _ = self._fake_go_run(f"printf -- '{text}'\nexit 0\n",
                                           ambient={"LC_ALL": "en_US.UTF-8"})
                out = res.stdout + res.stderr
                self.assertEqual(want, res.returncode, out)
                self.assertEqual(want == 4, "no test PASSED" in out, out)

    def test_rejects_parallel_extra_arg(self):
        res, _ = self._run_runner(self._GOOD_ENV, args=["-parallel=8"])
        self.assertNotEqual(res.returncode, 0, "runner must refuse a -parallel override")
        self.assertIn("disallowed go test arg", res.stdout + res.stderr)

    def test_rejects_excessive_parallelism_env(self):
        res, _ = self._run_runner(self._GOOD_ENV + "VENDOR_TEST_PARALLELISM=99\n")
        self.assertEqual(2, res.returncode, "runner must refuse a suite parallelism above 4")
        self.assertIn("VENDOR_TEST_PARALLELISM", res.stdout + res.stderr)


if __name__ == "__main__":
    unittest.main()
