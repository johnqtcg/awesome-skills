# Internal API Integration Patterns

## Table of Contents

1. [Env Gate Helper](#env-gate-helper)
2. [HTTP Pattern](#http-pattern)
3. [gRPC Pattern](#grpc-pattern)
4. [Expected Failure Path Pattern](#expected-failure-path-pattern)
5. [Retry/Timeout Policy Pattern](#retrytimeout-policy-pattern)
6. [Retry — Transient Error Classification](#retry--transient-error-classification)
7. [Env Parsing Pattern](#env-parsing-pattern)
8. [Concurrent Request Safety Pattern](#concurrent-request-safety-pattern)

For httptest adapter tests, test data lifecycle, and CI execution patterns, see `advanced-patterns.md`.

---

## Env Gate Helper

The patterns below open with `requireIntegrationEnv(t)`. It applies the SKILL.md
§Go Implementation Baseline gates in one call, in the same order and with the same verdicts —
gate off → `t.Skip`; gate on with config missing → `t.Fatalf`; a production target without
`INTEGRATION_ALLOW_PROD=1` → `t.Fatalf`; a tenant not on `TEST_TENANT_ALLOWLIST` → `t.Fatalf`.
It calls the baseline's `isProdTarget` and `assertTestTenant`; copy those with it. The skill's
behavioral suite runs this exact body.

```go
// requireIntegrationEnv applies the run gate, the config check, the production-target check
// and the test-tenant check, and returns the validated ENV label and base URL.
func requireIntegrationEnv(t *testing.T) (env, baseURL string) {
    t.Helper()
    if os.Getenv("INTERNAL_API_INTEGRATION") != "1" {
        t.Skip("set INTERNAL_API_INTEGRATION=1 to run")
    }
    env = strings.ToLower(strings.TrimSpace(os.Getenv("ENV")))
    baseURL = strings.TrimSpace(os.Getenv("API_BASE_URL"))
    tenant := strings.TrimSpace(os.Getenv("TEST_TENANT_ID"))
    if env == "" || baseURL == "" || tenant == "" {
        t.Fatalf("integration enabled but config incomplete: need ENV, API_BASE_URL, TEST_TENANT_ID")
    }
    if isProdTarget(env, baseURL) && os.Getenv("INTEGRATION_ALLOW_PROD") != "1" {
        t.Fatalf("refuse production target (env=%q url=%q): set INTEGRATION_ALLOW_PROD=1 to override, or point at a non-prod endpoint", env, baseURL)
    }
    assertTestTenant(t, tenant)
    return env, baseURL
}
```

A test that needs more variables (a user ID, a config dir) checks them right after this call,
with `t.Fatalf` when empty — never `t.Skip` (SKILL.md §Skip vs Fail).

## HTTP Pattern

Use `httptest` only when validating adapter behavior; use real internal endpoint for true integration.

```go
ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
defer cancel()

resp, err := client.GetUser(ctx, userID)
require.NoError(t, err)
require.Equal(t, http.StatusOK, resp.StatusCode)
require.NotEmpty(t, resp.Body.ID)
require.Equal(t, userID, resp.Body.ID, "identity mapping: returned user must match request")
```

Recommended assertions:

1. HTTP status code (protocol-level).
2. Response schema — required fields are present and non-zero.
3. Key business invariant (e.g., returned account matches request account).

## gRPC Pattern

```go
ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
defer cancel()

out, err := grpcClient.GetResource(ctx, &pb.GetResourceRequest{Id: id})
require.NoError(t, err)
require.Equal(t, id, out.Id)
require.NotNil(t, out.Meta)
```

For expected gRPC errors:

```go
_, err := grpcClient.GetResource(ctx, &pb.GetResourceRequest{Id: "nonexistent"})
require.Error(t, err)
st, ok := status.FromError(err)
require.True(t, ok)
require.Equal(t, codes.NotFound, st.Code())
```

## Expected Failure Path Pattern

Always test at least one expected-failure scenario per endpoint.

```go
func TestGetUser_NotFound_Integration(t *testing.T) {
    _, baseURL := requireIntegrationEnv(t)

    client := NewClient(baseURL)
    ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
    defer cancel()

    resp, err := client.GetUser(ctx, "nonexistent-id-000")
    require.NoError(t, err, "HTTP call itself should succeed")
    require.Equal(t, http.StatusNotFound, resp.StatusCode)
}

func TestCreateUser_InvalidPayload_Integration(t *testing.T) {
    _, baseURL := requireIntegrationEnv(t)

    client := NewClient(baseURL)
    ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
    defer cancel()

    resp, err := client.CreateUser(ctx, &CreateUserRequest{Name: ""})
    require.NoError(t, err)
    require.Equal(t, http.StatusBadRequest, resp.StatusCode)
    require.Contains(t, resp.Body.Error, "name")
}
```

## Retry/Timeout Policy Pattern

Default is no retry. Add retry only for proven transient failures.

```go
ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
defer cancel()

const maxRetries = 1
backoff := 200 * time.Millisecond

var (
    resp *Response
    lastErr error
)

for attempt := 0; attempt <= maxRetries; attempt++ {
    resp, lastErr = client.DoSomething(ctx, req)
    if lastErr == nil {
        break
    }

    if !isTransient(ctx, lastErr) {
        break // non-retryable error, stop immediately
    }

    if attempt == maxRetries {
        break
    }

    select {
    case <-ctx.Done():
        t.Fatalf("context done before retry: %v", ctx.Err())
    case <-time.After(backoff):
    }
    backoff *= 2 // exponential backoff
}

require.NoError(t, lastErr)
require.NotNil(t, resp)
require.Equal(t, http.StatusOK, resp.StatusCode)
```

## Retry — Transient Error Classification

Only retry errors in the retryable set. The classifier takes the **caller's** `ctx`, because the
error alone cannot say whose deadline expired: Go's per-call timeouts — `http.Client.Timeout`
(`Client.Timeout exceeded while awaiting headers`) and a `net.Dialer` timeout (`i/o timeout`) —
both satisfy `errors.Is(err, context.DeadlineExceeded)`, exactly like the caller's own deadline
(their `timeoutError` types define `Is` that way in `net` and `net/http`). A classifier that
tests `DeadlineExceeded` first therefore refuses to retry every timeout, including the per-call
ones that are the main reason to retry at all. Measured on Go 1.26.1; the skill's behavioral
suite runs this function against those real errors.

```go
func isTransient(ctx context.Context, err error) bool {
    if ctx.Err() != nil {
        return false // the caller's own budget is spent, or it was cancelled
    }
    if errors.Is(err, context.Canceled) {
        return false // cancelled by something other than the caller: not a transient fault
    }

    var netErr net.Error
    if errors.As(err, &netErr) && netErr.Timeout() {
        return true // a per-call timeout while the caller's budget remains
    }
    if errors.Is(err, context.DeadlineExceeded) {
        return true // a per-call deadline (e.g. a client-internal WithTimeout), caller still alive
    }

    // HTTP 429, 502, 503, 504 are retryable
    var httpErr *HTTPError
    if errors.As(err, &httpErr) {
        switch httpErr.StatusCode {
        case http.StatusTooManyRequests,
            http.StatusBadGateway,
            http.StatusServiceUnavailable,
            http.StatusGatewayTimeout:
            return true
        }
    }

    return false
}
```

Never retry:
- 400 Bad Request (client bug)
- 401 Unauthorized (auth issue, not transient)
- 403 Forbidden (permission, not transient)
- 404 Not Found (resource absent, not transient)
- 409 Conflict (state conflict, needs different resolution)

## Env Parsing Pattern

```go
rawPort := strings.TrimSpace(os.Getenv("TARGET_PORT"))
port, err := strconv.Atoi(rawPort)
require.NoError(t, err, "TARGET_PORT must be a valid integer")
require.Greater(t, port, 0, "TARGET_PORT must be positive")

rawTimeout := strings.TrimSpace(os.Getenv("TEST_TIMEOUT"))
if rawTimeout == "" {
    rawTimeout = "15s"
}
timeout, err := time.ParseDuration(rawTimeout)
require.NoError(t, err, "TEST_TIMEOUT must be a valid duration (e.g., 15s, 1m)")
```

For list-type env vars:

```go
rawEndpoints := strings.TrimSpace(os.Getenv("SERVICE_ENDPOINTS"))
if rawEndpoints == "" {
    t.Fatalf("integration enabled but SERVICE_ENDPOINTS (comma-separated) is empty")
}
endpoints := strings.Split(rawEndpoints, ",")
for i := range endpoints {
    endpoints[i] = strings.TrimSpace(endpoints[i])
}
```

## Concurrent Request Safety Pattern

For Comprehensive mode — verify the service handles concurrent calls correctly:

```go
func TestConcurrentGetUser_Integration(t *testing.T) {
    _, baseURL := requireIntegrationEnv(t)
    testUserID := strings.TrimSpace(os.Getenv("TEST_USER_ID"))
    if testUserID == "" {
        t.Fatalf("integration enabled but TEST_USER_ID is empty")
    }

    client := NewClient(baseURL)
    const concurrency = 10

    ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
    defer cancel()

    errs := make(chan error, concurrency)
    for i := 0; i < concurrency; i++ {
        go func() {
            resp, err := client.GetUser(ctx, testUserID)
            if err != nil {
                errs <- err
                return
            }
            if resp.StatusCode != http.StatusOK {
                errs <- fmt.Errorf("unexpected status: %d", resp.StatusCode)
                return
            }
            errs <- nil
        }()
    }

    for i := 0; i < concurrency; i++ {
        require.NoError(t, <-errs, "concurrent request %d failed", i)
    }
}
```
