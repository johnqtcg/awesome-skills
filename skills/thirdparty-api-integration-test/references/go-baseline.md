# Go Implementation Baseline

The canonical prod/account/destructive safety helpers for third-party integration tests. Keep
them in the test package. Fail CLOSED: a vendor sandbox must be listed explicitly
(`VENDOR_SANDBOX_HOSTS`), and a test-account allowlist (`VENDOR_TEST_ACCOUNTS`) is mandatory.

These are the safety contract, not a style preference — mirror the host repo's assertion library
and config loader elsewhere, but keep these gates as written. The regression fixture under
`scripts/tests/` carries a token-identical copy; the contract suite compares full normalized
bodies so the doc and the tested code cannot drift.

Put them in **one** `_test.go` file per package (for example `vendor_helpers_integration_test.go`,
same build tag). Two copies in one package do not compile, and the run budget
(`vendorCallsUsed`) is one counter per package test binary.

Every real HTTP call goes through `vendorTransport`: build the vendor client with
`&http.Client{Transport: newVendorTransport(t, base)}`, or call `getHonoringRateLimit`, which
wraps its own. That is where "no writes to production" and the call budget are enforced, so
they hold even in a test that forgot to call the gate helpers. A call that cannot go through
it (a gRPC RPC, an SDK that owns its transport) must call `spendVendorCall(t)` first.

```go
//go:build integration
// +build integration

// thirdparty-api-integration-test go-baseline 2026-12-11 (helpers sha256:ef55ac758511)
// Keep this line in every copy: comparing it with the skill's references/go-baseline.md
// tells which version a repository carries. The suite recomputes the hash over the
// normalized helper bodies, so a helper edit that does not update this line fails.

// isProdVendorTarget refuses production/live vendor targets, FAILING CLOSED.
// url.Parse accepts relative refs ("api.vendor.com" → empty scheme/host, no error),
// so require an absolute http(s) URL with a non-empty host whose host is on the
// explicit sandbox allowlist; anything else (or no allowlist) is treated as prod.
func isProdVendorTarget(env, rawURL string) bool {
    if env == "prod" || env == "production" {
        return true
    }
    u, err := url.Parse(rawURL)
    if err != nil || !u.IsAbs() || (u.Scheme != "http" && u.Scheme != "https") || u.Hostname() == "" {
        return true
    }
    allow := strings.TrimSpace(os.Getenv("VENDOR_SANDBOX_HOSTS"))
    if allow == "" {
        return true
    }
    host := strings.ToLower(u.Hostname())
    for _, h := range strings.Split(allow, ",") {
        if host == strings.ToLower(strings.TrimSpace(h)) {
            return false
        }
    }
    return true
}

// assertTestAccount refuses a non-test vendor account/project/tenant. VENDOR_TEST_ACCOUNTS
// is REQUIRED (fail closed): unset → refuse; an account not on the list → refuse. An empty
// account is refused first: a trailing comma ("acct_test_1,") puts an empty entry on the
// list, and an empty account would otherwise match it.
func assertTestAccount(t *testing.T, account string) {
    t.Helper()
    if strings.TrimSpace(account) == "" {
        t.Fatalf("vendor account is empty — refuse")
    }
    allow := strings.TrimSpace(os.Getenv("VENDOR_TEST_ACCOUNTS"))
    if allow == "" {
        t.Fatalf("VENDOR_TEST_ACCOUNTS is required: list the exact test account/project IDs permitted")
    }
    for _, id := range strings.Split(allow, ",") {
        if account == strings.TrimSpace(id) {
            return
        }
    }
    t.Fatalf("vendor account %s not in VENDOR_TEST_ACCOUNTS — refuse", maskID(account))
}

// requireVendorIntegration: gate off → skip; gate on + broken/dangerous → fatal.
func requireVendorIntegration(t *testing.T, baseURL, account string) {
    t.Helper()
    if os.Getenv("THIRDPARTY_INTEGRATION") != "1" {
        t.Skip("set THIRDPARTY_INTEGRATION=1 to run")
    }
    if strings.TrimSpace(baseURL) == "" || strings.TrimSpace(account) == "" {
        t.Fatalf("integration enabled but config incomplete: need API base URL and vendor account")
    }
    env := strings.ToLower(strings.TrimSpace(os.Getenv("ENV")))
    if isProdVendorTarget(env, baseURL) && os.Getenv("INTEGRATION_ALLOW_PROD") != "1" {
        t.Fatalf("refuse production/live vendor target (env=%q url=%s): set INTEGRATION_ALLOW_PROD=1 to override, or use a sandbox endpoint on VENDOR_SANDBOX_HOSTS", env, redactURL(baseURL))
    }
    assertTestAccount(t, account)
}

// assertVendorDestructiveSafe gates mutations. A destructive/write call is NEVER allowed
// against a production/live vendor target under ANY flag (INTEGRATION_ALLOW_PROD permits
// READ-only prod tests, not writes). Requires the destructive flag, a sandbox host, a
// validated test account, and an idempotency key.
func assertVendorDestructiveSafe(t *testing.T, env, baseURL, account, idempotencyKey string) {
    t.Helper()
    if os.Getenv("INTEGRATION_ALLOW_DESTRUCTIVE") != "1" {
        t.Skip("destructive: set INTEGRATION_ALLOW_DESTRUCTIVE=1 to run")
    }
    if isProdVendorTarget(env, baseURL) {
        t.Fatalf("destructive vendor calls are forbidden against a production/live target, even with INTEGRATION_ALLOW_PROD=1")
    }
    assertTestAccount(t, account)
    if strings.TrimSpace(idempotencyKey) == "" {
        t.Fatalf("destructive vendor calls require an idempotency key")
    }
}

// maskID masks a sensitive identifier for logs (never log a raw account/customer/tenant ID).
// It keeps 2+2 characters only when the ID has 9 or more, so at most 4 of 9 (44%) show;
// "acct_live_12345" → "ac***45", and anything of 8 characters or fewer is fully masked.
func maskID(id string) string {
    if len(id) <= 8 {
        return "***"
    }
    return id[:2] + "***" + id[len(id)-2:]
}

// redactURL keeps only scheme://host, dropping userinfo, path, and query — which can carry
// tokens or sensitive IDs — so a fatal message never leaks them.
func redactURL(rawURL string) string {
    u, err := url.Parse(rawURL)
    if err != nil || u.Hostname() == "" {
        return "***"
    }
    return u.Scheme + "://" + u.Hostname()
}

// unwrapURLErr strips a *url.Error wrapper, whose Error() embeds the full URL (path + query,
// which may carry a token); pair it with redactURL so a fatal shows only the safe host + cause.
func unwrapURLErr(err error) error {
    var uerr *url.Error
    if errors.As(err, &uerr) {
        return uerr.Err
    }
    return err
}

// parseRetryAfter parses a Retry-After header (delay-seconds or HTTP-date) into a wait.
func parseRetryAfter(h string) (time.Duration, bool) {
    h = strings.TrimSpace(h)
    if h == "" {
        return 0, false
    }
    if secs, err := strconv.Atoi(h); err == nil {
        if secs < 0 {
            return 0, false
        }
        if secs > 86400 { // clamp to 24h — a huge vendor value would overflow int64 on *time.Second (→ negative → near-immediate retry)
            secs = 86400
        }
        return time.Duration(secs) * time.Second, true
    }
    if ts, err := http.ParseTime(h); err == nil {
        d := time.Until(ts)
        if d < 0 {
            d = 0
        }
        return d, true
    }
    return 0, false
}

// vendorMaxCalls reads the cost cap (VENDOR_MAX_CALLS, default 20): real calls per package
// run (one test binary), not per test.
func vendorMaxCalls(t *testing.T) int {
    t.Helper()
    max := 20
    if v := strings.TrimSpace(os.Getenv("VENDOR_MAX_CALLS")); v != "" {
        n, err := strconv.Atoi(v)
        if err != nil || n <= 0 {
            t.Fatalf("VENDOR_MAX_CALLS must be a positive integer, got %q", v)
        }
        max = n
    }
    return max
}

// vendorCallsUsed counts real vendor calls across the whole test binary — one package run —
// so VENDOR_MAX_CALLS caps the run, not each test. Package-level on purpose: with a per-test
// counter, 50 tests × 20 calls could spend 1000 paid calls under a cap that read as 20.
var vendorCallsUsed int32

// spendVendorCall charges the run budget for a real call that does NOT go through
// vendorTransport — a gRPC RPC, or an SDK that owns its own transport. Call it before each call.
func spendVendorCall(t *testing.T) {
    t.Helper()
    max := vendorMaxCalls(t)
    if n := int(atomic.AddInt32(&vendorCallsUsed, 1)); n > max {
        t.Fatalf("vendor call budget exceeded: %d > %d (cost guard; VENDOR_MAX_CALLS is per package run)", n, max)
    }
}

// vendorTransport is the RoundTripper every real HTTP call goes through. It judges each
// request on its own — so each redirect hop too:
//   - a host not on VENDOR_SANDBOX_HOSTS (or any host under ENV=prod) is production. It is
//     refused unless INTEGRATION_ALLOW_PROD=1, and even then only GET/HEAD/OPTIONS pass: a
//     write to production is never sent, whether or not the test called
//     assertVendorDestructiveSafe;
//   - every request it sends is charged to the run budget, a client's internal retries included.
// It returns errors instead of calling t.Fatalf: RoundTrip may run off the test goroutine,
// and the client hands the error back to the caller.
type vendorTransport struct {
    base      http.RoundTripper
    env       string
    allowProd bool
    max       int
}

func newVendorTransport(t *testing.T, base http.RoundTripper) *vendorTransport {
    t.Helper()
    if base == nil {
        base = http.DefaultTransport
    }
    return &vendorTransport{
        base:      base,
        env:       strings.ToLower(strings.TrimSpace(os.Getenv("ENV"))),
        allowProd: os.Getenv("INTEGRATION_ALLOW_PROD") == "1",
        max:       vendorMaxCalls(t),
    }
}

func (vt *vendorTransport) RoundTrip(req *http.Request) (*http.Response, error) {
    if isProdVendorTarget(vt.env, req.URL.String()) {
        read := req.Method == "" || req.Method == http.MethodGet || req.Method == http.MethodHead || req.Method == http.MethodOptions
        if !vt.allowProd || !read {
            if req.Body != nil {
                req.Body.Close()
            }
            return nil, fmt.Errorf("refuse %s to production/live host %s: reads need INTEGRATION_ALLOW_PROD=1, writes are never sent", req.Method, redactURL(req.URL.String()))
        }
    }
    if n := int(atomic.AddInt32(&vendorCallsUsed, 1)); n > vt.max {
        if req.Body != nil {
            req.Body.Close()
        }
        return nil, fmt.Errorf("vendor call budget exceeded: %d > %d (cost guard; VENDOR_MAX_CALLS is per package run)", n, vt.max)
    }
    return vt.base.RoundTrip(req)
}

// getHonoringRateLimit does a GET through vendorTransport — so the host guard and the run
// budget apply to every attempt — and, on 429, waits as Retry-After asks and retries up to
// maxRetries. Pass the RAW transport as base (nil = http.DefaultTransport; put your auth
// RoundTripper here), never a vendorTransport, or every attempt is charged twice.
// A persistent 429 is a real failure (classified rate-limit), NEVER a skip — a silent skip
// after the gate is on false-greens CI. A Retry-After longer than cap fails as rate-limit
// too: retrying after cap instead would send the request before the vendor allows it.
// Both error paths unwrap the *url.Error (whose string embeds the full URL) and log only
// the redacted host.
func getHonoringRateLimit(t *testing.T, ctx context.Context, base http.RoundTripper, rawURL string, maxRetries int, cap time.Duration) *http.Response {
    t.Helper()
    client := &http.Client{Transport: newVendorTransport(t, base)}
    for attempt := 0; ; attempt++ {
        req, err := http.NewRequestWithContext(ctx, http.MethodGet, rawURL, nil)
        if err != nil {
            t.Fatalf("build request for %s failed: %v", redactURL(rawURL), unwrapURLErr(err))
        }
        resp, err := client.Do(req)
        if err != nil {
            t.Fatalf("request to %s failed: %v", redactURL(rawURL), unwrapURLErr(err))
        }
        if resp.StatusCode != http.StatusTooManyRequests {
            return resp
        }
        wait, ok := parseRetryAfter(resp.Header.Get("Retry-After"))
        resp.Body.Close()
        if attempt >= maxRetries {
            t.Fatalf("rate-limit: still 429 after %d retries — classified rate-limit, not a skip", maxRetries)
        }
        if !ok {
            wait = cap // no usable Retry-After: back off by the cap
        }
        if wait > cap {
            t.Fatalf("rate-limit: vendor asked to wait %v (Retry-After), longer than the %v cap — classified rate-limit; retrying sooner would ignore it", wait, cap)
        }
        select {
        case <-ctx.Done():
            t.Fatalf("ctx cancelled while honoring Retry-After: %v", ctx.Err())
        case <-time.After(wait):
        }
    }
}

// grpcTargetHost extracts the host from a gRPC target ("host:443", "dns:///host:443",
// "dns://authority/host:443", "passthrough:///host:443"), for sandbox-allowlist checks —
// gRPC targets are host:port, NOT http(s) URLs, so isProdVendorTarget would reject them.
func grpcTargetHost(target string) (string, bool) {
    target = strings.TrimSpace(target)
    scheme, rest := "", target
    if i := strings.Index(target, "://"); i >= 0 {
        scheme = strings.ToLower(target[:i])
        rest = target[i+3:]
        if j := strings.Index(rest, "/"); j >= 0 {
            rest = rest[j+1:]
        }
    }
    switch scheme {
    case "", "dns", "passthrough":
    default:
        return "", false
    }
    if h, _, err := net.SplitHostPort(rest); err == nil {
        return h, true
    }
    if rest == "" {
        return "", false
    }
    return rest, true
}

// isProdGRPCTarget is the gRPC counterpart of isProdVendorTarget (host:port, not a URL).
// An unknown resolver scheme (e.g. xds:///…) fails CLOSED — the literal host may not be
// the real endpoint.
func isProdGRPCTarget(env, target string) bool {
    if env == "prod" || env == "production" {
        return true
    }
    host, ok := grpcTargetHost(target)
    if !ok || host == "" {
        return true
    }
    allow := strings.TrimSpace(os.Getenv("VENDOR_SANDBOX_HOSTS"))
    if allow == "" {
        return true
    }
    host = strings.ToLower(host)
    for _, h := range strings.Split(allow, ",") {
        if host == strings.ToLower(strings.TrimSpace(h)) {
            return false
        }
    }
    return true
}

// redactGRPCTarget returns only the (non-sensitive) host of a gRPC target for logs.
func redactGRPCTarget(target string) string {
    if h, ok := grpcTargetHost(target); ok && h != "" {
        return h
    }
    return "***"
}

// requireVendorGRPCIntegration is requireVendorIntegration for gRPC targets — same gate,
// account allowlist, and skip-vs-fail rules, using the gRPC (host:port) prod check.
func requireVendorGRPCIntegration(t *testing.T, target, account string) {
    t.Helper()
    if os.Getenv("THIRDPARTY_INTEGRATION") != "1" {
        t.Skip("set THIRDPARTY_INTEGRATION=1 to run")
    }
    if strings.TrimSpace(target) == "" || strings.TrimSpace(account) == "" {
        t.Fatalf("integration enabled but config incomplete: need gRPC target and vendor account")
    }
    env := strings.ToLower(strings.TrimSpace(os.Getenv("ENV")))
    if isProdGRPCTarget(env, target) && os.Getenv("INTEGRATION_ALLOW_PROD") != "1" {
        t.Fatalf("refuse production/live gRPC target (env=%q host=%s): set INTEGRATION_ALLOW_PROD=1 to override, or use a sandbox host on VENDOR_SANDBOX_HOSTS", env, redactGRPCTarget(target))
    }
    assertTestAccount(t, account)
}

// assertVendorGRPCDestructiveSafe gates gRPC mutations — the gRPC counterpart of
// assertVendorDestructiveSafe. A destructive/write RPC is NEVER allowed against a
// production/live target under ANY flag; requires the destructive flag, a sandbox
// target, a validated test account, and an idempotency key.
func assertVendorGRPCDestructiveSafe(t *testing.T, env, target, account, idempotencyKey string) {
    t.Helper()
    if os.Getenv("INTEGRATION_ALLOW_DESTRUCTIVE") != "1" {
        t.Skip("destructive: set INTEGRATION_ALLOW_DESTRUCTIVE=1 to run")
    }
    if isProdGRPCTarget(env, target) {
        t.Fatalf("destructive gRPC calls are forbidden against a production/live target, even with INTEGRATION_ALLOW_PROD=1")
    }
    assertTestAccount(t, account)
    if strings.TrimSpace(idempotencyKey) == "" {
        t.Fatalf("destructive gRPC calls require an idempotency key")
    }
}
```

## Imports

The helpers use only the standard library:

```go
import (
    "context"
    "errors"
    "fmt"
    "net"
    "net/http"
    "net/url"
    "os"
    "strconv"
    "strings"
    "sync/atomic"
    "testing"
    "time"
)
```
