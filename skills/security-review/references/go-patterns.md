# Security Review — Go BAD/GOOD Pattern Reference

Concrete Go code for the scenario checklists: authentication and authorization, SSRF, XSS,
CORS, rate limiting, security headers, timing, input validation, path traversal and open
redirect. Split out of `go-secure-coding.md` so a Go review loads it only when a matching
scenario is `Applicable` — and then only the section it needs. Gate B and the ten Gate D
domains stay in `go-secure-coding.md`.

> A code block preceded by `<!-- bind: examples/<dir>/<file>#<name> -->` is a verbatim copy of
> the tagged region of tested code under `scripts/tests/examples/`.
> `scripts/tests/test_examples_executable.py` fails if the two differ, and runs the tests that
> prove the block does what its label says. Unbound blocks are illustrative — do not copy one as
> a verified fix.

## Contents

- [Authentication & Authorization (AuthN/AuthZ)](#authentication--authorization-authnauthz)
- [SSRF (Server-Side Request Forgery)](#ssrf-server-side-request-forgery)
- [XSS (Cross-Site Scripting)](#xss-cross-site-scripting)
- [CORS Misconfiguration](#cors-misconfiguration)
- [Rate Limiting & Abuse Prevention](#rate-limiting--abuse-prevention)
- [HTTP Security Headers](#http-security-headers)
- [Timing Attacks & Constant-Time Comparison](#timing-attacks--constant-time-comparison)
- [Input Validation & Deserialization Safety](#input-validation--deserialization-safety)
- [Path Traversal](#path-traversal)
- [Open Redirect](#open-redirect)

## Extended Security Patterns — BAD/GOOD Code Reference

The following sections provide concrete Go code examples for security domains frequently encountered in reviews but not fully covered by Gate D's 10 domains.

### Authentication & Authorization (AuthN/AuthZ)

#### JWT Validation

<!-- bind: examples/golibs/jwt.go#jwt-bad -->
```go
// BAD: no algorithm pin and no claim requirements. golang-jwt v5 already rejects
// alg=none ("'none' signature type is not allowed"), so that is NOT the finding here.
// The findings: a token without `exp` is accepted forever, and issuer/audience are
// never checked, so a token minted for another service is accepted too.
func ParseTokenUnchecked(tokenString string) (*jwt.Token, error) {
    return jwt.Parse(tokenString, func(t *jwt.Token) (interface{}, error) {
        return mySecret, nil
    })
}
```

<!-- bind: examples/golibs/jwt.go#jwt-good -->
```go
// GOOD: pin the algorithm, check issuer and audience, and REQUIRE an expiry.
func ParseToken(tokenString string) (*jwt.Token, error) {
    return jwt.Parse(tokenString, func(t *jwt.Token) (interface{}, error) {
        return mySecret, nil
    },
        jwt.WithValidMethods([]string{"HS256"}), // checked before the key func runs
        jwt.WithIssuer("myapp"),
        jwt.WithAudience("myapi"),
        jwt.WithExpirationRequired(), // v5 accepts a token with no exp unless this is set
    )
}
```

Key checks (measured on golang-jwt v5.3.0, `examples/golibs`):
- Algorithm pinned with `WithValidMethods`. It matters most where the key func can return keys
  for more than one algorithm family — a JWKS lookup by `kid`, or raw bytes usable as an HMAC
  secret — which is where algorithm confusion lives. Do not report `alg=none` against
  golang-jwt v5 unless the code passes `jwt.UnsafeAllowNoneSignatureType`.
- Issuer/audience validated
- **Expiry required explicitly** (`WithExpirationRequired`): v5 treats `exp` as optional, so "the
  library enforces expiry" holds only for tokens that carry one
- Token stored securely (not in localStorage for web apps)

#### IDOR (Insecure Direct Object Reference)

<!-- bind: examples/golibs/idor.go#idor -->
```go
// BAD: user can access any order by ID
func GetOrderUnscoped(w http.ResponseWriter, r *http.Request) {
    orderID := chi.URLParam(r, "id")
    order, err := repo.GetOrder(r.Context(), orderID)
    if err != nil {
        http.Error(w, "not found", http.StatusNotFound)
        return
    }
    json.NewEncoder(w).Encode(order)
}

// GOOD: verify ownership before returning
func GetOrder(w http.ResponseWriter, r *http.Request) {
    orderID := chi.URLParam(r, "id")
    userID := auth.UserIDFrom(r.Context())
    order, err := repo.GetOrder(r.Context(), orderID)
    if err != nil {
        http.Error(w, "not found", http.StatusNotFound)
        return
    }
    if order.UserID != userID {
        http.Error(w, "not found", http.StatusNotFound) // 404, not 403
        return
    }
    json.NewEncoder(w).Encode(order)
}
```

Verified (`examples/golibs/idor_test.go`, chi v5.3.2): the BAD handler serves alice's order to
mallory; the GOOD one serves it to alice and answers mallory with the same 404 body as an ID that
does not exist.

Key checks:
- Every resource access verifies ownership or tenant scope
- Return 404 (not 403) to avoid confirming resource existence
- Multi-tenant queries include `WHERE tenant_id = ?`

#### Middleware Ordering

On a chi mux, `r.Use` after a route **panics** while the router is built (`chi: all
middlewares must be defined before routes on a mux`, chi v5.3.2) — it fails at startup, so do
not report it as an auth bypass. The silent shape is a route that never joins the protected
group:

<!-- bind: examples/golibs/routes.go#chi-routes-bad -->
```go
// BAD (silent): a route registered on the parent router, outside the protected group.
// It compiles, starts, and serves /api/admin/export to anyone.
func routesBad(auth func(http.Handler) http.Handler) http.Handler {
    r := chi.NewRouter()
    r.Group(func(r chi.Router) {
        r.Use(auth)
        r.Get("/api/admin/users", adminUsers)
    })
    r.Get("/api/admin/export", adminExport) // no auth
    return r
}
```

<!-- bind: examples/golibs/routes.go#chi-routes-good -->
```go
// GOOD: mount the middleware on the path prefix, so every route under it — including
// ones added later — passes through auth.
func routesGood(auth func(http.Handler) http.Handler) http.Handler {
    r := chi.NewRouter()
    r.Route("/api/admin", func(r chi.Router) {
        r.Use(auth)
        r.Get("/users", adminUsers)
        r.Get("/export", adminExport)
    })
    return r
}
```

Key checks:
- Every route under a protected prefix is registered inside the group / `Route` that carries the
  auth middleware — including routes added at the end of the file, or in another file that is
  handed the parent router
- No accidental public routes inside protected groups (a health check outside the group on
  purpose is fine; say so)
- net/http `ServeMux`: auth wraps the whole mux or every handler; one handler registered without
  the wrapper is public

#### Session Management

<!-- bind: examples/golibs/session.go#session-fixation-bad -->
```go
// BAD: session ID not regenerated after login (session fixation)
func LoginKeepsSessionID(w http.ResponseWriter, r *http.Request) {
    // authenticate user...
    session, _ := store.Get(r, "session")
    session.Values["user_id"] = user.ID
    session.Save(r, w)
}

// ALSO BAD (the common "fix"): expire the old session, then store.New. With
// FilesystemStore, New decodes the ID from the request's cookie, so the logged-in
// "new" session keeps the ID the attacker planted. Replaying the planted cookie after
// this login returned user_id 42.
func LoginExpireThenNew(w http.ResponseWriter, r *http.Request) {
    old, _ := store.Get(r, "session")
    old.Options.MaxAge = -1
    old.Save(r, w)
    newSession, _ := store.New(r, "session") // same ID as the cookie on r
    newSession.Values["user_id"] = user.ID
    newSession.Save(r, w)
}
```

<!-- bind: examples/golibs/session.go#session-regenerate-good -->
```go
// GOOD: issue a NEW session ID at login. store.New(r, name) does not do that with
// gorilla/sessions' FilesystemStore: it decodes the ID from the request's cookie, so the
// "new" session keeps the attacker's ID. Build an empty session instead — Save assigns a
// fresh random ID when the ID is "".
func LoginHandler(w http.ResponseWriter, r *http.Request) {
    // authenticate user...
    if old, err := store.Get(r, "session"); err == nil && !old.IsNew {
        old.Options.MaxAge = -1 // deletes the server-side record of the old ID
        if err := old.Save(r, w); err != nil {
            http.Error(w, "session error", http.StatusInternalServerError)
            return
        }
    }
    fresh := sessions.NewSession(store, "session")
    fresh.IsNew = true
    fresh.Values["user_id"] = user.ID
    fresh.Options = &sessions.Options{
        Path:     "/",
        HttpOnly: true,
        Secure:   true,
        SameSite: http.SameSiteStrictMode,
        MaxAge:   3600,
    }
    if err := fresh.Save(r, w); err != nil {
        http.Error(w, "session error", http.StatusInternalServerError)
        return
    }
}
```

Measured with gorilla/sessions v1.2.1 `FilesystemStore` (`examples/golibs`). `CookieStore`
keeps no server-side ID, so fixation of an ID does not apply to it. For any other store, read
its `New` before trusting it to regenerate — that is a Gate C lifecycle contract.

### SSRF (Server-Side Request Forgery)

<!-- bind: examples/go/ssrf_bad.go#ssrf-bad -->
```go
// BAD: user-controlled URL fetched without validation
func ProxyHandlerUnvalidated(w http.ResponseWriter, r *http.Request) {
    targetURL := r.URL.Query().Get("url")
    resp, err := http.Get(targetURL) // SSRF: can reach internal services
    if err != nil {
        http.Error(w, "fetch failed", http.StatusBadGateway)
        return
    }
    defer resp.Body.Close()
    io.Copy(w, resp.Body)
}

// ALSO BAD (the common "fixed" version): resolve-then-dial-by-name.
// LookupIPAddr validates the IPs, then DialContext is handed the HOSTNAME again, so the
// resolver runs a SECOND time. An attacker whose DNS answer changes between the two
// lookups (DNS rebinding) passes the check and connects somewhere else entirely.
func unsafeDialContext(ctx context.Context, network, addr string) (net.Conn, error) {
    host, _, _ := net.SplitHostPort(addr)
    ips, err := net.DefaultResolver.LookupIPAddr(ctx, host) // check
    if err != nil {
        return nil, err
    }
    for _, ip := range ips {
        if ip.IP.IsLoopback() || ip.IP.IsPrivate() {
            return nil, fmt.Errorf("blocked %s", ip.IP)
        }
    }
    return (&net.Dialer{}).DialContext(ctx, network, addr) // use — resolves AGAIN
}
```

Verified (`examples/go/ssrf_bad_test.go`): the BAD handler fetches
`http://169.254.169.254/latest/meta-data/…` and relays the response; against a scripted
resolver that answers a public address and then `127.0.0.1`, the ALSO BAD dialer passes its
check and dials `127.0.0.1` (and blocks when both answers are loopback).

<!-- bind: examples/go/ssrf.go#ssrf-good -->
```go
// GOOD: allowlist + scheme pin + redirects refused + IP validated at CONNECT time.
var allowedHosts = map[string]bool{
    "api.example.com": true,
    "cdn.example.com": true,
}

// Ranges the netip predicates below do not cover but that still reach infrastructure:
// CGNAT shared address space (cloud-internal; Alibaba Cloud's metadata service is
// 100.100.100.200) and the NAT64 well-known prefix, which embeds any IPv4 address —
// 64:ff9b::a9fe:a9fe is 169.254.169.254 behind a NAT64 gateway.
var (
    cgnat = netip.MustParsePrefix("100.64.0.0/10")
    nat64 = netip.MustParsePrefix("64:ff9b::/96")
)

// blockNonPublic runs after DNS resolution on the concrete IP about to be dialed, so
// there is no check-then-resolve window. Dialer.Control is the hook that closes
// DNS rebinding; a pre-dial lookup cannot.
func blockNonPublic(network, address string, _ syscall.RawConn) error {
    host, _, err := net.SplitHostPort(address)
    if err != nil {
        return err
    }
    ip, err := netip.ParseAddr(host)
    if err != nil {
        return fmt.Errorf("ssrf guard: %q is not a resolved IP", host)
    }
    ip = ip.Unmap() // predicates unmap on their own; Prefix.Contains does not (::ffff:100.64.0.1)
    if !ip.IsGlobalUnicast() || ip.IsPrivate() || ip.IsLoopback() ||
        ip.IsLinkLocalUnicast() || ip.IsLinkLocalMulticast() ||
        ip.IsInterfaceLocalMulticast() || cgnat.Contains(ip) || nat64.Contains(ip) {
        return fmt.Errorf("ssrf guard: blocked non-public address %s", ip)
    }
    return nil
}

// Reuse one client; it carries the guard, the timeout, and the redirect policy.
var safeClient = &http.Client{
    Timeout: 10 * time.Second,
    // Refuse redirects outright. Following them re-opens SSRF: an allowlisted host
    // can 302 to 169.254.169.254 and the allowlist is never consulted again.
    CheckRedirect: func(*http.Request, []*http.Request) error {
        return http.ErrUseLastResponse
    },
    Transport: &http.Transport{
        DialContext: (&net.Dialer{Timeout: 5 * time.Second, Control: blockNonPublic}).DialContext,
    },
}

func ProxyHandler(w http.ResponseWriter, r *http.Request) {
    parsed, err := url.Parse(r.URL.Query().Get("url"))
    if err != nil || !allowedHosts[parsed.Hostname()] {
        http.Error(w, "forbidden target", http.StatusForbidden)
        return
    }
    if parsed.Scheme != "https" {
        http.Error(w, "https only", http.StatusForbidden)
        return
    }
    req, err := http.NewRequestWithContext(r.Context(), http.MethodGet, parsed.String(), nil)
    if err != nil {
        http.Error(w, "bad target", http.StatusBadRequest)
        return
    }
    resp, err := safeClient.Do(req)
    if err != nil {
        http.Error(w, "fetch failed", http.StatusBadGateway)
        return
    }
    defer resp.Body.Close()
    if resp.StatusCode >= 300 && resp.StatusCode < 400 {
        http.Error(w, "redirect refused", http.StatusBadGateway)
        return
    }
    io.Copy(w, io.LimitReader(resp.Body, 10<<20)) // 10MB limit
}
```

Verified (`examples/go/ssrf_test.go`): this guard rejects `localhost`, `127.0.0.1`,
`[::ffff:127.0.0.1]`, `169.254.169.254` (cloud IMDS), `10.0.0.1`, `0.0.0.0`, `100.100.100.200`
(CGNAT — `IsPrivate` does not cover 100.64.0.0/10) and `[64:ff9b::a9fe:a9fe]` (the NAT64 form of
the IMDS address) at connect time, and accepts the public addresses just outside each range.

Key checks — an allowlist alone fails **all three** of the first items:
- IP validated at connect time via `Dialer.Control`, **not** by a pre-dial `LookupIP`
  (a separate lookup leaves a DNS-rebinding window)
- Redirects refused or re-validated per hop (`CheckRedirect`); an allowlisted host that
  returns 302 otherwise bypasses the allowlist entirely
- IPv4-mapped IPv6 unmapped before the prefix checks: `netip`'s predicates unmap internally, but
  `Prefix.Contains` compares address families, so `::ffff:100.100.100.200` passes a CGNAT prefix
  check that was never unmapped
- CGNAT `100.64.0.0/10` and NAT64 `64:ff9b::/96` blocked explicitly — `netip.Addr.IsPrivate`
  covers neither
- User-controlled URLs validated against a host allowlist
- Scheme restricted (https only or explicit allowlist)
- Response body size limited; client timeout set; one shared client reused

When reviewing, treat "validates the hostname against an allowlist" as **necessary but not
sufficient**. Ask specifically: what happens on a 302, and what IP is actually connected to?

### XSS (Cross-Site Scripting)

<!-- bind: examples/go/xss_text.go#xss-text-template-bad -->
```go
// BAD: text/template does not auto-escape HTML
import "text/template"

func RenderPageTextTemplate(w http.ResponseWriter, r *http.Request) {
    tmpl := template.Must(template.New("page").Parse(`<h1>Hello {{.Name}}</h1>`))
    tmpl.Execute(w, map[string]string{"Name": r.URL.Query().Get("name")})
    // name=<script>alert(1)</script> renders unescaped
}
```

<!-- bind: examples/go/xss.go#xss-html-template-good -->
```go
// GOOD: html/template auto-escapes contextually
import "html/template"

func RenderPage(w http.ResponseWriter, r *http.Request) {
    tmpl := template.Must(template.New("page").Parse(`<h1>Hello {{.Name}}</h1>`))
    w.Header().Set("Content-Type", "text/html; charset=utf-8")
    tmpl.Execute(w, map[string]string{"Name": r.URL.Query().Get("name")})
    // name=<script>alert(1)</script> is escaped to &lt;script&gt;...
}
```

<!-- bind: examples/go/xss.go#xss-trusted-html -->
```go
// BAD: template.HTML marks raw user input as trusted, so html/template skips escaping
type CommentView struct{ Body template.HTML }

func RenderComment(w http.ResponseWriter, c Comment) {
    tmpl.Execute(w, CommentView{Body: template.HTML(c.Body)}) // stored XSS
}

// GOOD: keep user text a plain string and let html/template escape it...
type CommentText struct{ Body string }

func RenderCommentText(w http.ResponseWriter, c Comment) {
    tmpl.Execute(w, CommentText{Body: c.Body}) // escaped on output
}
```

Verified (`examples/go/xss_test.go`): `text/template` emits `<script>alert(1)</script>`
verbatim and `html/template` emits `&lt;script&gt;alert(1)&lt;/script&gt;`; `template.HTML` on user
input emits an `<img … onerror>` payload raw, the plain-string field escapes it.

Not executed here — bluemonday is not a dependency of the example modules:

```go
// ...or, when rich text is required, sanitize with an allowlist policy first and mark
// only the RESULT trusted (bluemonday's UGCPolicy or equivalent).
func RenderCommentRich(w http.ResponseWriter, c Comment) {
    tmpl.Execute(w, CommentView{Body: template.HTML(ugcPolicy.Sanitize(c.Body))})
}
```

Key checks:
- `html/template` for all user-facing HTML (never `text/template`)
- `template.HTML()` / `template.JS()` / `template.CSS()` used only on trusted content
- `Content-Type: text/html; charset=utf-8` explicitly set
- JSON API responses set `Content-Type: application/json` (prevents browser HTML interpretation)

### CORS Misconfiguration

<!-- bind: examples/go/cors.go#cors -->
```go
// BROKEN, NOT EXPLOITABLE: wildcard origin with credentials. For a credentialed request a
// browser's CORS check requires Access-Control-Allow-Origin to equal the page's origin, so
// "*" fails it: no page can read the response — an attacker's, or your own front end's.
// A functional bug, not a finding. (Without credentials "*" lets any origin read the
// response, but no cookies are sent: a problem only for a response that is not meant to be
// public, such as an intranet-only service.)
func CORSWildcardCredentials(next http.Handler) http.Handler {
    return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
        w.Header().Set("Access-Control-Allow-Origin", "*")
        w.Header().Set("Access-Control-Allow-Credentials", "true") // browsers refuse this pair
        next.ServeHTTP(w, r)
    })
}

// BAD: reflecting Origin header without validation — the exploitable one: any site the
// victim visits can send a credentialed request and read the response
func CORSReflectOrigin(next http.Handler) http.Handler {
    return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
        origin := r.Header.Get("Origin")
        w.Header().Set("Access-Control-Allow-Origin", origin) // reflects anything
        w.Header().Set("Access-Control-Allow-Credentials", "true")
        next.ServeHTTP(w, r)
    })
}

// GOOD: explicit origin allowlist
var allowedOrigins = map[string]bool{
    "https://app.example.com":   true,
    "https://admin.example.com": true,
}

func CORSMiddleware(next http.Handler) http.Handler {
    return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
        origin := r.Header.Get("Origin")
        w.Header().Add("Vary", "Origin") // the response differs per Origin; caches must key on it
        if allowedOrigins[origin] {
            w.Header().Set("Access-Control-Allow-Origin", origin)
            w.Header().Set("Access-Control-Allow-Credentials", "true")
            w.Header().Set("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE")
            w.Header().Set("Access-Control-Allow-Headers", "Content-Type, Authorization")
            w.Header().Set("Access-Control-Max-Age", "86400")
        }
        if r.Method == http.MethodOptions {
            w.WriteHeader(http.StatusNoContent)
            return
        }
        next.ServeHTTP(w, r)
    })
}
```

Verified (`examples/go/cors_test.go`, against a transcription of the Fetch standard's CORS check —
no browser runs in the test): under the wildcard pair neither an attacker origin nor the app's own
origin may read a credentialed response; under the reflected one the attacker origin may; the
allowlist admits only its two origins (not `https://app.example.com.evil.io`, `http://…` or `null`)
and answers preflight without calling the handler.

Key checks:
- Reflected `Origin` plus `Access-Control-Allow-Credentials: true` without an allowlist is the
  exploitable form — report it. `Access-Control-Allow-Origin: *` plus `Credentials: true` is not:
  browsers refuse credentialed reads of a `*` response, so it is a functional bug, not a finding
- Origin validated against explicit allowlist (not regex that can be bypassed)
- `Access-Control-Allow-Methods` restricted to needed methods
- `Access-Control-Allow-Headers` restricted to needed headers
- Preflight responses cached with `Max-Age`
- `Vary: Origin` whenever the response depends on `Origin` — otherwise a shared cache can serve
  one origin's CORS headers to another

### Rate Limiting & Abuse Prevention

<!-- bind: examples/golibs/ratelimit/ratelimit.go#rate-limit -->
```go
// BAD: no rate limiting on login endpoint
func LoginHandler(w http.ResponseWriter, r *http.Request) {
    // ... authenticate
}

// GOOD: per-client limiting with golang.org/x/time/rate that is itself safe to expose:
// IPv6 clients are keyed by /64 (one subscriber is routinely given a whole /64, so a
// per-address key hands them 2^64 fresh buckets), idle entries expire, and the table
// has a hard cap.
type client struct {
    limiter  *rate.Limiter
    lastSeen time.Time
}

type IPRateLimiter struct {
    mu         sync.Mutex
    clients    map[netip.Prefix]*client
    overflow   *rate.Limiter // shared by every client that gets no entry of its own
    rate       rate.Limit
    burst      int
    ttl        time.Duration // keep >= burst/rate: an evicted bucket must have refilled anyway
    maxClients int
    lastSweep  time.Time
}

func NewIPRateLimiter(r rate.Limit, burst int, ttl time.Duration, maxClients int) *IPRateLimiter {
    return &IPRateLimiter{
        clients:    make(map[netip.Prefix]*client),
        overflow:   rate.NewLimiter(r, burst),
        rate:       r,
        burst:      burst,
        ttl:        ttl,
        maxClients: maxClients,
    }
}

// clientKey keys IPv4 by address and IPv6 by /64. It unmaps first: ::ffff:a.b.c.d is an
// IPv4 client, and as IPv6 it would share ::/64 with every other IPv4 client. A RemoteAddr
// that does not parse (a unix socket) yields the zero Prefix, which Allow sends to the
// shared overflow bucket.
func clientKey(remoteAddr string) netip.Prefix {
    ap, err := netip.ParseAddrPort(remoteAddr)
    if err != nil {
        return netip.Prefix{}
    }
    ip := ap.Addr().Unmap()
    if ip.Is4() {
        return netip.PrefixFrom(ip, 32)
    }
    return netip.PrefixFrom(ip, 64).Masked()
}

// Allow takes now as a parameter (time.Now() in the middleware) so the token buckets and
// the expiry run on one clock.
func (rl *IPRateLimiter) Allow(key netip.Prefix, now time.Time) bool {
    rl.mu.Lock()
    defer rl.mu.Unlock()
    if now.Sub(rl.lastSweep) >= rl.ttl { // at most one O(n) sweep per ttl
        for k, c := range rl.clients {
            if now.Sub(c.lastSeen) >= rl.ttl {
                delete(rl.clients, k)
            }
        }
        rl.lastSweep = now
    }
    c, ok := rl.clients[key]
    if !ok {
        if !key.IsValid() || len(rl.clients) >= rl.maxClients {
            // Table full, or no usable key: share one bucket rather than grow or refuse.
            return rl.overflow.AllowN(now, 1)
        }
        c = &client{limiter: rate.NewLimiter(rl.rate, rl.burst)}
        rl.clients[key] = c
    }
    c.lastSeen = now
    return c.limiter.AllowN(now, 1)
}

func RateLimitMiddleware(rl *IPRateLimiter) func(http.Handler) http.Handler {
    return func(next http.Handler) http.Handler {
        return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
            // Behind a reverse proxy RemoteAddr is the proxy: key on a validated
            // X-Forwarded-For instead (see the key checks below).
            if !rl.Allow(clientKey(r.RemoteAddr), time.Now()) {
                w.Header().Set("Retry-After", "60")
                http.Error(w, "Too Many Requests", http.StatusTooManyRequests)
                return
            }
            next.ServeHTTP(w, r)
        })
    }
}
```

Verified (`examples/golibs/ratelimit/ratelimit_test.go`, golang.org/x/time v0.10.0): 10 000
addresses rotated inside one IPv6 /64 get 5 requests (the burst) and one table entry — the
per-address version this replaced allowed 10 000/10 000 and grew to 10 000 entries; neighbouring
IPv4 addresses and adjacent /64s are independent; `::ffff:a.b.c.d` shares the IPv4 client's
bucket; idle entries are swept after the TTL; 10 000 one-shot clients against a cap of 100 leave
100 entries and 105 allowed requests.

Key checks:
- Authentication endpoints (login, register, password reset) rate-limited
- Per-IP and/or per-user limits
- Returns `429 Too Many Requests` with `Retry-After` header
- IP limiter map has cleanup mechanism (TTL or periodic sweep) **and** a size cap — a TTL alone
  does not bound the map while an attacker keeps minting new keys. The cap has a price: an
  attacker holding more `/64`s than the cap (a `/48` has 65 536) pushes newcomers into the
  shared overflow bucket, which is why login also needs a per-account limit
- IPv6 keyed by a prefix of `/64` or shorter, IPv4-mapped addresses unmapped first: a
  per-address key hands one IPv6 subscriber 2^64 fresh buckets
- Rate limits applied before expensive operations (DB lookup, hash computation)
- Consider `X-Forwarded-For` / `X-Real-IP` behind reverse proxy (but validate trust chain)

### HTTP Security Headers

<!-- bind: examples/go/headers.go#security-headers -->
```go
// BAD: no security headers
func handler(w http.ResponseWriter, r *http.Request) {
    json.NewEncoder(w).Encode(data)
}

// GOOD: security headers middleware
func SecurityHeaders(next http.Handler) http.Handler {
    return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
        w.Header().Set("X-Content-Type-Options", "nosniff")
        w.Header().Set("X-Frame-Options", "DENY")
        w.Header().Set("Strict-Transport-Security", "max-age=63072000; includeSubDomains; preload")
        w.Header().Set("Content-Security-Policy", "default-src 'self'")
        w.Header().Set("Referrer-Policy", "strict-origin-when-cross-origin")
        w.Header().Set("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        next.ServeHTTP(w, r)
    })
}
```

Verified (`examples/go/headers_test.go`): the middleware sets all six values and leaves the
wrapped handler's response unchanged.

| Header | Purpose | Minimum |
|--------|---------|---------|
| `X-Content-Type-Options` | Prevents MIME-sniffing | `nosniff` |
| `X-Frame-Options` | Prevents clickjacking | `DENY` or `SAMEORIGIN` |
| `Strict-Transport-Security` | Forces HTTPS | `max-age=31536000` (1 year); the preload list also needs `includeSubDomains; preload`, and 2 years (`63072000`) is the usual recommendation |
| `Content-Security-Policy` | Controls resource loading | `default-src 'self'` (tune per app) |
| `Referrer-Policy` | Controls referer header leakage | `strict-origin-when-cross-origin` |
| `Permissions-Policy` | Restricts browser features | Deny unused features |

Key checks:
- HSTS set with `max-age ≥ 1 year` for production
- CSP configured (even basic `default-src 'self'` is better than none)
- API endpoints set `Content-Type: application/json` explicitly

### Timing Attacks & Constant-Time Comparison

<!-- bind: examples/go/timing.go#timing -->
```go
// BAD: == returns at the first difference. It compares the lengths, then the bytes in
// chunks of up to 64 (runtime memequal), so its running time depends on how much of a
// guess matches — coarser than a byte-at-a-time leak, but still secret-dependent
func ValidateAPIKeyEqual(provided, stored string) bool {
    return provided == stored // timing side-channel
}

// BAD: bytes.Equal is string(a) == string(b) — the same early exit
func ValidateHMACBytesEqual(provided, expected []byte) bool {
    return bytes.Equal(provided, expected) // timing side-channel
}

// GOOD: constant-time comparison with crypto/subtle
func ValidateAPIKey(provided, stored string) bool {
    return subtle.ConstantTimeCompare([]byte(provided), []byte(stored)) == 1
}

func ValidateHMAC(provided, expected []byte) bool {
    return subtle.ConstantTimeCompare(provided, expected) == 1
}
```

Verified: the chunked early exit is in `internal/bytealg/equal_arm64.s` / `equal_amd64.s`, and
`bytes.Equal` is `string(a) == string(b)`. `examples/go/timing_test.go` measures the
consequence on a 1 MiB secret — `==` and `bytes.Equal` return far sooner when a guess differs at
the first byte than at the last; `ConstantTimeCompare` does the same work either way. Whether
that signal survives the network is the severity question below.

Key checks:
- All secret/token/HMAC comparisons use `subtle.ConstantTimeCompare`. It hides content, not
  length: it returns 0 immediately when the lengths differ. Where the length itself is secret,
  compare fixed-size digests (HMAC or SHA-256 of both sides)
- `==` or `bytes.Equal` on secrets: `P2` **when the comparison is remotely observable and the attacker can retry** (API key check on a hot endpoint). Drop to `P3` where timing is not measurable through the surrounding noise — a single comparison behind an expensive DB round-trip, or a CLI tool — and say which case applies
- Applies to: API key validation, webhook signature verification, CSRF token comparison, password reset tokens

### Input Validation & Deserialization Safety

#### Request Body Size Limits

<!-- bind: examples/go/bodylimit.go#body-limit -->
```go
// BAD: unbounded request body
func CreateHandlerUnbounded(w http.ResponseWriter, r *http.Request) {
    var req CreateRequest
    json.NewDecoder(r.Body).Decode(&req) // attacker can send GB payload
}

// GOOD: limit body size
func CreateHandler(w http.ResponseWriter, r *http.Request) {
    r.Body = http.MaxBytesReader(w, r.Body, 1<<20) // 1MB limit
    var req CreateRequest
    if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
        http.Error(w, "request too large or invalid", http.StatusBadRequest)
        return
    }
}
```

Verified (`examples/go/bodylimit_test.go`): the BAD handler reads a 4 MiB body to the end; the
GOOD one stops after about 1 MiB with `400` and still accepts a small valid body.

#### Recursive Structure Depth — stdlib `encoding/json` is already bounded

`encoding/json` refuses input nested more than 10 000 levels (`exceeded max depth`;
`maxNestingDepth` in `encoding/json/scanner.go`), and goroutine stacks grow on demand (1 GB cap
by default), so neither decoding a deeply nested body nor a recursive walk over the result
overflows at that depth. Verified in `examples/go/jsondepth_test.go`: depth 10 000 decodes,
10 001 is refused, and a recursive walk over a 4 000-level tree returns normally.

So **do not report "deeply nested JSON → stack overflow" against stdlib**. Report depth only when
(1) a decoder without a cap parses untrusted input — check third-party JSON/YAML/msgpack
libraries one by one — or (2) the per-level work is superlinear (rebuilding a path string at
every level is O(depth²)).

#### Integer Overflow in Quantity/Amount

<!-- bind: examples/go/overflow.go#overflow-bad -->
```go
// BAD: integer overflow on multiplication
func CalculateTotalUnchecked(price, quantity int32) int32 {
    return price * quantity // may overflow silently
}
```

<!-- bind: examples/go/overflow.go#overflow-good -->
```go
// GOOD: reject the values the business rule forbids, then check the multiplication.
// A negative quantity is not an overflow edge case — it is a refund-by-checkout bug —
// and the overflow test below is only correct once both operands are non-negative.
var errNegativeAmount = errors.New("price and quantity must be non-negative")

func CalculateTotal(price, quantity int64) (int64, error) {
    if price < 0 || quantity < 0 {
        return 0, errNegativeAmount
    }
    if price > 0 && quantity > math.MaxInt64/price {
        return 0, fmt.Errorf("integer overflow: %d * %d", price, quantity)
    }
    return price * quantity, nil
}
```

Key checks:
- `http.MaxBytesReader` on all endpoints accepting body input
- Deep nesting is not a finding against stdlib `encoding/json` / `encoding/xml` (both cap
  depth); check third-party decoders
- Integer overflow in financial/quantity calculations: negative amounts rejected first, then the
  multiplication checked (the overflow test is only valid for non-negative operands)
- `http.Server.ReadHeaderTimeout` (or `ReadTimeout`) set — that is the slowloris control, and
  the pair gosec G112 accepts (`rules/slowloris.go`). `WriteTimeout` bounds the response, not a
  client trickling its headers: verified in `examples/go/slowloris_test.go`, where either read
  timeout drops a never-finished header and `WriteTimeout` alone leaves it open

### Path Traversal

<!-- bind: examples/go/pathtraversal.go#path-traversal -->
```go
var uploadDir = "/data/uploads" // the base directory every handler below serves from

// BAD: filepath.Join does not prevent ../ traversal
func ServeFileJoined(w http.ResponseWriter, r *http.Request) {
    filename := r.URL.Query().Get("file")
    path := filepath.Join(uploadDir, filename)
    http.ServeFile(w, r, path) // ../../etc/passwd
}

// ALSO BAD: prefix check without a trailing separator — sibling-directory escape.
// file="../uploads-evil/secret" -> "/data/uploads-evil/secret", and
// strings.HasPrefix("/data/uploads-evil/secret", "/data/uploads") is TRUE. Verified.
func ServeFileNoSeparator(w http.ResponseWriter, r *http.Request) {
    path := filepath.Join(uploadDir, r.URL.Query().Get("file"))
    if !strings.HasPrefix(filepath.Clean(path), uploadDir) { // missing trailing "/"
        http.Error(w, "forbidden", http.StatusForbidden)
        return
    }
    http.ServeFile(w, r, path)
}

// STILL BAD for file access: a lexical check cannot see symlinks.
// If /data/uploads/link -> /etc, then "link/passwd" stays lexically inside the base
// and the prefix check passes — verified reading a file planted outside the base.
func ServeFileLexical(w http.ResponseWriter, r *http.Request) {
    path := filepath.Join(uploadDir, r.URL.Query().Get("file"))
    if !strings.HasPrefix(filepath.Clean(path), uploadDir+string(os.PathSeparator)) {
        http.Error(w, "forbidden", http.StatusForbidden)
        return
    }
    http.ServeFile(w, r, path) // symlink inside the base still escapes
}

// GOOD (Go 1.24+): os.Root gives kernel-enforced, symlink-aware containment.
// Every operation is resolved relative to the root and refuses to leave it.
var uploadRoot *os.Root // opened once at startup: os.OpenRoot(uploadDir)

func ServeFile(w http.ResponseWriter, r *http.Request) {
    // Clean first: a trailing separator on a symlink component bypasses os.Root
    // containment (GO-2026-4970). See the note below this example.
    rel := filepath.Clean(r.URL.Query().Get("file"))
    if rel == "." || rel == ".." || filepath.IsAbs(rel) {
        http.Error(w, "forbidden", http.StatusForbidden)
        return
    }
    f, err := uploadRoot.Open(rel)
    if err != nil {
        // "path escapes from parent" on traversal or symlink escape; also covers
        // absolute paths and ".." without any manual string checking.
        http.Error(w, "forbidden", http.StatusForbidden)
        return
    }
    defer f.Close()
    st, err := f.Stat()
    if err != nil || st.IsDir() {
        http.Error(w, "forbidden", http.StatusForbidden)
        return
    }
    http.ServeContent(w, r, st.Name(), st.ModTime(), f)
}
```

Verified (`examples/go/pathtraversal_test.go`, each handler run against a temp tree):
`ServeFileJoined` serves `../outside/secret.txt`; `ServeFileNoSeparator` serves the sibling
`../uploads-evil/secret`; `ServeFileLexical` refuses the sibling but serves `link/secret.txt`
through a symlink planted inside the base; `ServeFile` answers 403 to all three, to `link/` and
to a directory, and still serves `ok.txt`. Underneath, `os.Root.Open` returns
`openat link/secret.txt: path escapes from parent`.

#### `os.Root` is necessary but not self-sufficient: the trailing-separator escape

`os.Root` has a containment bug in the **trailing-separator** form, advisory
[`GO-2026-4970`](https://pkg.go.dev/vuln/GO-2026-4970). Reproduced here on **go1.26.1**, which is
**within** the advisory's affected range — the reproduction confirms the advisory, it does not
contradict it.

**Fixed in Go 1.25.12+, 1.26.5+, and 1.27.0-rc.2+.** Upgrading the toolchain is the primary fix;
confirm the current ranges against the advisory rather than trusting this line, and let
`govulncheck` decide for your build. The observed behaviour on an affected toolchain:

```
BLOCKED         Open("link")            openat link: path escapes from parent
*** ALLOWED *** Open("link/")           isdir=true          <-- escapes
BLOCKED         Open("link/.")          path escapes from parent
BLOCKED         Open("link/secret.txt") path escapes from parent
BLOCKED         Open("link/sub/")       path escapes from parent
*** ALLOWED *** Stat("link/")
```

And the escaped handle is fully usable: `Readdirnames` on it listed the outside directory
(`[secret.txt]`) and reading through it returned `TOP SECRET`. Only the bare
`<symlink>/` shape escapes — every deeper path is blocked.

Two things are therefore required, in this order:

1. **Upgrade the toolchain** to a fixed release (1.25.12+ / 1.26.5+ / 1.27.0-rc.2+) and keep
   `govulncheck` in CI so a regression or a newly disclosed range is caught. This is the fix.
2. **`filepath.Clean` the relative input before handing it to `os.Root`** — defense in depth, not
   a substitute for upgrading. It matters because you rarely control every toolchain that builds
   the code, and a future containment bug may take a different shape. Verified as a complete
   mitigation for this shape — `Clean("link/")` → `"link"`, which `os.Root` correctly blocks,
   while legitimate paths are unaffected (`"realdir/"` → `"realdir"`, `"./ok.txt"` → `"ok.txt"`,
   both still allowed):

<!-- bind: examples/go/pathguard.go#os-root-clean -->
```go
func (s *Server) open(userInput string) (*os.File, error) {
    // Clean strips the trailing separator that bypasses os.Root containment,
    // and normalises "./" and duplicate separators. Do this BEFORE root.Open.
    rel := filepath.Clean(userInput)
    if rel == "." || rel == ".." || filepath.IsAbs(rel) {
        return nil, fs.ErrPermission
    }
    return s.root.Open(rel)
}
```

Defense in depth, since a lexical pre-pass is exactly the kind of thing that gets removed
later: when you expect a file, `Stat` the result and reject directories — the escape yields a
directory handle, so a `!IsDir()` check independently blocks it.

Key checks:
- **Prefer `os.Root` (`os.OpenRoot`) for any user-influenced file access on Go ≥ 1.24.** It is
  the only option here that is symlink-aware — but pair it with the two requirements above.
- If you must do it lexically (older Go), the prefix **must** include a trailing separator, or
  compare `filepath.Rel(base, target)` and reject results starting with `..`.
  `filepath.IsLocal` is also lexical-only — it rejects `..` and absolute paths but knows nothing
  about symlinks, so it is not sufficient on its own for filesystem access.
- A lexical check is adequate only when the path is never opened (e.g. building a key for an
  object store with no symlink semantics). Say which case applies.
- Reject null bytes; `http.Dir` / `http.FileServer` scoped to the intended directory
  (`http.Dir` already refuses `..`, but not symlinks out of the tree).

### Open Redirect

<!-- bind: examples/go/redirect.go#open-redirect-bad -->
```go
// BAD: redirect to user-controlled URL without validation
func CallbackHandlerUnvalidated(w http.ResponseWriter, r *http.Request) {
    redirectURL := r.URL.Query().Get("redirect")
    http.Redirect(w, r, redirectURL, http.StatusFound)
    // attacker: ?redirect=https://evil.com/phishing
}
```

<!-- bind: examples/go/redirect.go#open-redirect-also-bad -->
```go
// ALSO BAD: the common "fixed" version. It blocks "https://evil.com" and "//evil.com",
// but browsers treat "\" as "/" in http(s) URLs, so "/\evil.com" passes both checks and
// lands on evil.com.
func prefixOnlyRedirectTarget(raw string) string {
    parsed, err := url.Parse(raw)
    if err != nil || parsed.IsAbs() || strings.HasPrefix(raw, "//") {
        return "/"
    }
    return raw
}
```

<!-- bind: examples/go/redirect.go#open-redirect-good -->
```go
// GOOD: accept only a same-origin path; anything else becomes "/".
func safeRedirectTarget(raw string) string {
    // A browser skips ANY run of "/" and "\" after the scheme position, so "//evil.com",
    // "///evil.com" and "/\evil.com" all name another host. Require exactly one leading
    // "/" and no backslash anywhere.
    if !strings.HasPrefix(raw, "/") || strings.HasPrefix(raw, "//") || strings.ContainsRune(raw, '\\') {
        return "/"
    }
    u, err := url.Parse(raw) // also rejects ASCII control characters ("/\t/evil.com")
    if err != nil || u.Scheme != "" || u.Host != "" || u.User != nil {
        return "/"
    }
    return raw
}

func CallbackHandler(w http.ResponseWriter, r *http.Request) {
    http.Redirect(w, r, safeRedirectTarget(r.URL.Query().Get("redirect")), http.StatusFound)
}
```

Key checks:
- User-controlled redirect targets validated
- Restrict to a same-origin path (one leading `/`, no second `/`, no backslash anywhere) or an
  explicit host allowlist checked on the parsed URL
- `//evil.com`, `///evil.com`, `/\evil.com` and `javascript:` all rejected — a guard that checks
  only `IsAbs()` and a `//` prefix misses the backslash form (browsers read `\` as `/`)
- Return safe default on validation failure
