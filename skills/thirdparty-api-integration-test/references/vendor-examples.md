# Vendor Integration Test Template

Generic template for third-party API integration tests. Replace `<VENDOR>` placeholders
with your vendor (e.g. `STRIPE`, `GITHUB`, `OPENAI`). It uses the safety helpers from
`references/go-baseline.md` (`requireVendorIntegration`, `assertVendorDestructiveSafe`,
`newVendorTransport`, `spendVendorCall`, `getHonoringRateLimit`, `maskID`, `redactURL`,
`unwrapURLErr`; for gRPC vendors `requireVendorGRPCIntegration` and
`assertVendorGRPCDestructiveSafe`) — keep them in one `_test.go` file in the same package.

Every real HTTP call below goes through `vendorTransport`. That transport is what keeps a write
away from production and the run inside `VENDOR_MAX_CALLS`, even in a test that forgot a gate
call — so never hand a vendor client `http.DefaultClient`, and never call the vendor with
`http.Get`/`Post`/`PostForm`/`Head`, which use it. The runner does not detect either.

## Read test — through the project's real vendor client

Prefer the repo's production client so the test exercises auth, serialization, error
mapping, and middleware — not just raw HTTP.

```go
//go:build integration
// +build integration

func Test<VENDOR>_GetResource_Integration(t *testing.T) {
    baseURL := strings.TrimSpace(os.Getenv("<VENDOR>_BASE_URL"))
    account := strings.TrimSpace(os.Getenv("<VENDOR>_TEST_ACCOUNT"))
    requireVendorIntegration(t, baseURL, account) // gate off->skip; missing/prod/non-sandbox/non-test-account->fatal
    t.Logf("<VENDOR> account: %s", maskID(account)) // masked, never raw

    cfg := config.MustLoad()
    // Every real request — the client's internal retries and redirects included — passes
    // vendorTransport: non-sandbox hosts and production writes are refused per request, and
    // each request sent is charged to VENDOR_MAX_CALLS.
    httpClient := &http.Client{Transport: newVendorTransport(t, nil), Timeout: 15 * time.Second}
    client, err := vendor.NewClient(cfg.<VENDOR>Service, vendor.WithHTTPClient(httpClient))
    require.NoError(t, err)

    ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
    defer cancel()

    res, err := client.GetResource(ctx, "123")
    require.NoError(t, err)
    require.Equal(t, "123", res.ID)   // business invariant via the mapped type
    require.NotEmpty(t, res.Status)   // protocol/contract via the client

    // Expected-failure path: assert the client's mapped error, not just require.Error.
    _, err = client.GetResource(ctx, "does-not-exist")
    require.ErrorIs(t, err, vendor.ErrNotFound)
}
```

If the vendor client builds its own transport (it takes an auth RoundTripper rather than an
`*http.Client`), pass that RoundTripper as the `base` of `newVendorTransport` and hand the
result to the client, so the guard sits outermost.

## Raw-HTTP variant — Retry-After

When you must call the endpoint directly (no client yet, or to control rate limiting), use
`getHonoringRateLimit`. It wraps its `base` transport in `vendorTransport` itself, honors
`Retry-After`, and fails as `rate-limit` — **never** `t.Skip` — on a persistent `429` or on a
`Retry-After` longer than its cap. A skip after the gate is on would false-green CI.

```go
func Test<VENDOR>_Raw_Integration(t *testing.T) {
    baseURL := strings.TrimSpace(os.Getenv("<VENDOR>_BASE_URL"))
    account := strings.TrimSpace(os.Getenv("<VENDOR>_TEST_ACCOUNT"))
    requireVendorIntegration(t, baseURL, account)

    ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
    defer cancel()
    // base nil = http.DefaultTransport. To authenticate, pass a RoundTripper that sets the
    // vendor's auth header; do not pass a vendorTransport (each attempt would be charged twice).
    resp := getHonoringRateLimit(t, ctx, nil, baseURL+"/v1/resources/123", 2, 5*time.Second) // max 2 retries (§Required Pattern)
    defer resp.Body.Close()
    require.Equal(t, http.StatusOK, resp.StatusCode)
    body, err := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
    require.NoError(t, err)
    var out struct{ ID string `json:"id"` }
    require.NoError(t, json.Unmarshal(body, &out))
    require.Equal(t, "123", out.ID)
}
```

## Mutation test — destructive, gated, cleaned up

```go
func Test<VENDOR>_CreateResource_Integration(t *testing.T) {
    baseURL := strings.TrimSpace(os.Getenv("<VENDOR>_BASE_URL"))
    account := strings.TrimSpace(os.Getenv("<VENDOR>_TEST_ACCOUNT"))
    requireVendorIntegration(t, baseURL, account)
    env := strings.ToLower(strings.TrimSpace(os.Getenv("ENV")))
    // One key per run: retries inside this run reuse it (no duplicate charge), the next run
    // creates a fresh resource. No raw account ID in it — the key travels in a header and logs.
    idemKey := fmt.Sprintf("it-%s-%d", t.Name(), time.Now().UnixNano())
    // skips unless INTEGRATION_ALLOW_DESTRUCTIVE=1; requires sandbox host + test account +
    // idempotency key; fatals on any prod/live target even with INTEGRATION_ALLOW_PROD=1.
    assertVendorDestructiveSafe(t, env, baseURL, account, idemKey)

    // vendorTransport refuses this POST again at the transport if the host is not a sandbox,
    // so the write cannot reach production even if the gate call above is deleted.
    httpClient := &http.Client{Transport: newVendorTransport(t, nil), Timeout: 15 * time.Second}
    ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
    defer cancel()
    req, err := http.NewRequestWithContext(ctx, http.MethodPost, baseURL+"/v1/resources",
        strings.NewReader(`{"name":"it-fixture"}`))
    require.NoError(t, err)
    req.Header.Set("Content-Type", "application/json")
    req.Header.Set("Authorization", "Bearer "+os.Getenv("<VENDOR>_TOKEN")) // never log req or its headers
    req.Header.Set("Idempotency-Key", idemKey) // dedupes duplicate charges on retry
    resp, err := httpClient.Do(req)
    require.NoError(t, err)
    defer resp.Body.Close()
    require.Equal(t, http.StatusCreated, resp.StatusCode)
    var created struct{ ID string `json:"id"` }
    require.NoError(t, json.NewDecoder(io.LimitReader(resp.Body, 1<<20)).Decode(&created))
    require.NotEmpty(t, created.ID)

    // Lifecycle: delete what this test created, even when a later assertion fails.
    t.Cleanup(func() {
        ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
        defer cancel()
        del, err := http.NewRequestWithContext(ctx, http.MethodDelete,
            baseURL+"/v1/resources/"+url.PathEscape(created.ID), nil)
        if err != nil {
            t.Errorf("cleanup: build delete for %s: %v", maskID(created.ID), unwrapURLErr(err))
            return
        }
        del.Header.Set("Authorization", "Bearer "+os.Getenv("<VENDOR>_TOKEN"))
        dresp, err := httpClient.Do(del)
        if err != nil {
            t.Errorf("cleanup: delete %s failed: %v", maskID(created.ID), unwrapURLErr(err))
            return
        }
        dresp.Body.Close()
    })
}
```

## gRPC mutation test — destructive + gated (runtime specifics)

gRPC targets are `host:443` / `dns:///host:443`, not http(s) URLs, so use the gRPC gate helpers.
This example shows the runtime specifics the checklist calls for: `status.Code(err)` (never a
string match), `defer conn.Close()`, a per-RPC deadline via `context.WithTimeout`, and
`spendVendorCall(t)` before each RPC — gRPC does not pass `vendorTransport`, so the RPCs are
charged to the run budget by hand and the gate helpers are the only host check.

```go
func Test<VENDOR>_gRPC_CreateResource_Integration(t *testing.T) {
    target := strings.TrimSpace(os.Getenv("<VENDOR>_GRPC_TARGET")) // host:443 or dns:///host:443
    account := strings.TrimSpace(os.Getenv("<VENDOR>_TEST_ACCOUNT"))
    requireVendorGRPCIntegration(t, target, account) // gate off->skip; prod/non-sandbox/unknown-resolver->fatal
    env := strings.ToLower(strings.TrimSpace(os.Getenv("ENV")))
    idemKey := fmt.Sprintf("it-%s-%d", t.Name(), time.Now().UnixNano())
    // Same destructive gate as HTTP: skips unless INTEGRATION_ALLOW_DESTRUCTIVE=1; requires sandbox
    // target + test account + idempotency key; fatals on any prod/live target even with ALLOW_PROD=1.
    assertVendorGRPCDestructiveSafe(t, env, target, account, idemKey)

    conn, err := grpc.NewClient(target, grpc.WithTransportCredentials(
        credentials.NewTLS(&tls.Config{MinVersion: tls.VersionTLS12})))
    require.NoError(t, err)
    defer conn.Close() // always release the connection

    client := vendorpb.NewResourceServiceClient(conn)
    ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second) // per-RPC deadline
    defer cancel()
    ctx = metadata.AppendToOutgoingContext(ctx, "idempotency-key", idemKey) // dedupe duplicate writes on retry

    spendVendorCall(t) // gRPC bypasses vendorTransport: charge the run budget per RPC
    res, err := client.CreateResource(ctx, &vendorpb.CreateResourceRequest{Id: "123"})
    require.NoError(t, err)
    require.Equal(t, "123", res.GetId())

    // Expected-failure path: assert the gRPC status CODE, never a string match.
    spendVendorCall(t)
    _, err = client.CreateResource(ctx, &vendorpb.CreateResourceRequest{Id: ""})
    require.Equal(t, codes.InvalidArgument, status.Code(err))
}
```

> This gRPC snippet is documentation, not part of the compiled regression fixture: a real gRPC
> test pulls `google.golang.org/grpc` + a protoc toolchain, which the offline test harness cannot
> fetch. The gRPC *gates* (`requireVendorGRPCIntegration`, `assertVendorGRPCDestructiveSafe`) and
> `spendVendorCall` ARE compiled and behaviorally tested; only these runtime specifics live as
> doc + checklist.

## Run Commands

Run via the controlled wrapper `scripts/run_vendor_integration.sh` — a **single invocation**
(separate Bash calls don't carry env vars forward). It **parses** a gitignored env file as
`KEY=VALUE` data (it never `source`s it — sourcing would execute shell hidden in the file) and
accepts only the gate keys, `ENV`, `CONFIG_DIR`, and keys under a prefix you declare with
`--env-prefix` — so declare your vendor's prefix (`--env-prefix STRIPE_`). Toolchain, shell and
proxy variables (`GOFLAGS`, `GOCACHEPROG`, `GOENV`, `PATH`, `HOME`, `HTTPS_PROXY`, …) are refused
in the file; set them in the shell or CI job if you need them.

The runner validates the gate/sandbox/account vars, refuses a prod target, and fixes
`-json=false -tags=integration -count=1 -timeout=<bounded> -p=<n> -parallel=<n> -v`. Set the timeout
via `VENDOR_TEST_TIMEOUT` in the env file, NOT as a `-timeout` arg. Suite concurrency defaults to
serial; raise it via `VENDOR_TEST_PARALLELISM`. A timeout outside `[1s, 3600s]` or a concurrency
outside `[1,4]` is refused with exit 2, not adjusted. Extra args are
limited to a strict allowlist (`-run`/`-skip`/`-shuffle`, `-v`/`-race`/`-short`/`-failfast`) —
`-count`/`-timeout`/`-tags`/`-p`/`-parallel`, their `-test.*` forms, and `-args` are all refused.
Exit codes: `2` refused input, `3` missing gate var or production target, `4` green but no test
named with `VENDOR_TEST_NAME_MATCH` (default `Integration`) passed (a parent test whose subtests
all skipped does not count), `5` green but a credential value from the env file appeared in the
output (it is shown as `[REDACTED]`).

**Run from the target repository root** (so `./internal/...` resolves against that repo) and call
the wrapper by the absolute path of the installed skill. SKILL.md writes that path as
`${CLAUDE_SKILL_DIR}`, which Claude Code expands there and in `allowed-tools`; this reference file
is not expanded, so it shows `/path/to/skill`.

```bash
# .env.integration (gitignored — never commit tokens): KEY=VALUE lines, no shell. Put a
# comment on a line of its own; behind a value it becomes part of the value.
#   THIRDPARTY_INTEGRATION=1
#   ENV=dev
#   <VENDOR>_BASE_URL=https://sandbox.vendor.example
#   VENDOR_SANDBOX_HOSTS=sandbox.vendor.example
#   <VENDOR>_TEST_ACCOUNT=acct_test_1
#   VENDOR_TEST_ACCOUNTS=acct_test_1
#   # replaced by [REDACTED] if a test ever prints it
#   <VENDOR>_TOKEN=sk_test_xxx
#   # per package run: all tests in the package together
#   VENDOR_MAX_CALLS=50
#   VENDOR_TEST_TIMEOUT=120s
#   # default serial; raise within [1,4] only if calls are cheap
#   VENDOR_TEST_PARALLELISM=1

# From the target repo root. Read tests (sandbox):
bash /path/to/skill/scripts/run_vendor_integration.sh --env-prefix <VENDOR>_ \
  .env.integration ./internal/pkg/thirdparty/<vendor> -run Integration -v

# Destructive tests (separate CI job) — add INTEGRATION_ALLOW_DESTRUCTIVE=1, a tight
# VENDOR_MAX_CALLS, and e.g. VENDOR_TEST_TIMEOUT=300s to the env file, then:
bash /path/to/skill/scripts/run_vendor_integration.sh --env-prefix <VENDOR>_ \
  .env.integration.destructive ./internal/pkg/thirdparty/<vendor> -run Integration -v
```

## Adapting the Template

1. Replace `<VENDOR>` / `<vendor>` (uppercase for env vars, lowercase for package path), and pass
   the same uppercase prefix to the runner (`--env-prefix <VENDOR>_`).
2. Add vendor-specific env vars (API keys, region) under that prefix; keep the required set
   validated up front.
3. **gRPC vendors**: gRPC targets are `host:443` / `dns:///host:443`, not http(s) URLs. Use
   `requireVendorGRPCIntegration(t, target, account)` (NOT the HTTP `requireVendorIntegration`) —
   it applies the same gate/account/skip-vs-fail rules with the gRPC prod check, and fails
   closed on unknown resolvers (`xds:///…`). For writes, gate with `assertVendorGRPCDestructiveSafe`
   (the gRPC counterpart of `assertVendorDestructiveSafe`). Assert `status.Code(err)`,
   `defer conn.Close()`, set a per-RPC deadline via `context.WithTimeout`, and call
   `spendVendorCall(t)` before each RPC — see the gRPC mutation example above.
4. For paid APIs, keep tests read-only by default, use the cheapest tier, and cap calls with
   `VENDOR_MAX_CALLS` — it counts every call in the package run, so size it for the whole suite.
