# Golden Example: Characterization Testing with Overlay-Injected Red Evidence

This example demonstrates TDD for **pre-existing, untested code** — adding tests to `IsPrivateIPLiteral`, a security-sensitive SSRF guard function.

## Context

```go
// urlutil.go — already implemented, no tests exist
func IsPrivateIPLiteral(host string) bool {
	addr, err := netip.ParseAddr(host)
	if err != nil {
		return false
	}
	return addr.IsPrivate() ||
		addr.IsLoopback() ||
		addr.IsLinkLocalUnicast() ||
		addr.IsLinkLocalMulticast() ||
		addr.IsMulticast() ||
		addr.IsUnspecified()
}
```

## Output Contract

### Changed files

| File | Action |
|------|--------|
| `internal/urlutil/urlutil_test.go` | NEW — characterization + killer case tests |

### Change size: S (security budget override → doubled to 6-12 cases)

Single function, ≤10 LOC, but security-sensitive (SSRF guard) — budget doubled per security override rule.

### Defect hypotheses → test mapping

| # | Hypothesis | Test Case |
|---|-----------|-----------|
| H1 | IPv4-mapped IPv6 (`::ffff:127.0.0.1`) bypasses loopback check | `TestIsPrivateIPLiteral/killer_ipv4_mapped_ipv6_loopback` |
| H2 | Hostname input (not IP) incorrectly returns true | `TestIsPrivateIPLiteral/hostname_not_ip` |
| H3 | Empty string panics or returns true | `TestIsPrivateIPLiteral/empty_string` |
| H4 | Bracketed IPv6 `[::1]` parse failure returns false (safe) | `TestIsPrivateIPLiteral/bracketed_ipv6` |
| H5 | Public IP wrongly classified as private | `TestIsPrivateIPLiteral/public_ipv4` |

### Killer cases

1. **`killer_ipv4_mapped_ipv6_loopback`** — If `netip.ParseAddr` normalizes `::ffff:127.0.0.1` and `IsLoopback()` returns true, this must return true. A naive implementation that only checks IPv4 format would miss this. **`Kill: Verified`** — `IsLoopback` removed via overlay, quoted failure below.
2. **`killer_unspecified_ipv6`** — `::` (all zeros) must return true; a function that only checks `IsPrivate()` would miss this. **`Kill: Unverified`** — its own defect (`IsUnspecified` removed) was not injected in this example; it stays a hypothesis until that overlay run FAILs.

### Red → Green evidence (Characterization via an overlay-injected defect)

Since the implementation already exists, Red evidence comes from injecting the defect the tests
target — through `go test -overlay`, so `urlutil.go` itself is never edited and there is nothing
to revert (recipe: unit-test `references/killer-case-patterns.md` § Verifying the Kill):

```
Step 1: Write tests → go test -count=1 ./internal/urlutil → PASS (characterizes existing behavior)
Step 2: Write a mutated copy of urlutil.go to $MUT/urlutil.go with ONLY the IsLoopback check removed:
            return addr.IsPrivate() ||
                addr.IsLinkLocalUnicast() ||   // addr.IsLoopback() removed
                ...
        Map "$PWD/internal/urlutil/urlutil.go" to it in $MUT/overlay.json, then:
        go test -count=1 -overlay="$MUT/overlay.json" ./internal/urlutil -v → FAIL:
          --- FAIL: TestIsPrivateIPLiteral/killer_ipv4_mapped_ipv6_loopback
              IsPrivateIPLiteral("::ffff:127.0.0.1") = false, want true
          --- FAIL: TestIsPrivateIPLiteral/loopback_127_0_0_1
              IsPrivateIPLiteral("127.0.0.1") = false, want true
Step 3: go test -count=1 ./internal/urlutil → PASS (the source on disk was never changed)
```

This proves the tests actually guard the loopback behavior and are not trivially passing. The
overlay run in Step 2 must FAIL: a mutant that "passes" usually means the overlay key did not match
the path `go` uses, and nothing was injected.

### Test code

```go
func TestIsPrivateIPLiteral(t *testing.T) {
	t.Parallel()
	tests := []struct {
		name string
		host string
		want bool
	}{
		// Private ranges
		{"private_10_x", "10.0.0.1", true},
		{"private_172_16_x", "172.16.0.1", true},
		{"private_192_168_x", "192.168.1.1", true},

		// Loopback
		{"loopback_127_0_0_1", "127.0.0.1", true},
		{"loopback_ipv6", "::1", true},

		// Killer: IPv4-mapped IPv6 loopback (SSRF bypass vector)
		{"killer_ipv4_mapped_ipv6_loopback", "::ffff:127.0.0.1", true},

		// Killer: unspecified address
		{"killer_unspecified_ipv6", "::", true},

		// Link-local
		{"link_local_unicast", "169.254.1.1", true},
		{"link_local_multicast", "ff02::1", true},

		// Public (must return false)
		{"public_ipv4", "8.8.8.8", false},
		{"public_ipv6", "2607:f8b0:4004:800::200e", false},

		// Invalid input (must return false, not panic)
		{"empty_string", "", false},
		{"hostname_not_ip", "localhost", false},
		{"bracketed_ipv6", "[::1]", false},
		{"host_with_port", "127.0.0.1:8080", false},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			t.Parallel()
			got := IsPrivateIPLiteral(tt.host)
			if got != tt.want {
				t.Errorf("IsPrivateIPLiteral(%q) = %v, want %v", tt.host, got, tt.want)
			}
		})
	}
}
```

### Coverage

```
$ go test -count=1 -coverprofile=coverage.out ./internal/urlutil
ok   internal/urlutil   0.003s  coverage: 100.0% of statements
$ go tool cover -func=coverage.out
internal/urlutil/urlutil.go:9:   IsPrivateIPLiteral   100.0%
total:                           (statements)         100.0%
```

Gate scope: the test target `IsPrivateIPLiteral` (its own line); the package total is reported beside it.

Risk-path coverage: all 6 branches of the `return` expression + parse error path verified.

### Scorecard

| # | Check | Result |
|---|-------|--------|
| C1 | Red evidence exists | PASS (overlay-injected: IsLoopback removed → 2 tests fail, quoted) |
| C2 | Killer case present | PASS (ipv4_mapped_ipv6_loopback, unspecified_ipv6) |
| C3 | Risk-path coverage | PASS (all 6 branches + error path) |
| S1 | Defect hypothesis list | PASS (5 hypotheses mapped) |
| S2 | Success + error + boundary | PASS |
| S3 | High-signal assertions | PASS (exact bool values, not just nil) |
| S4 | Coverage ≥80% | PASS (target `IsPrivateIPLiteral` 100%) |
| S5 | Execution integrity | PASS (commands shown) |
| H1 | File naming | PASS (`urlutil_test.go`) |
| H2 | Subtest hierarchy | PASS (`t.Run`) |
| H3 | Table-driven style | PASS |
| H4 | Regression scope | PASS (S-size with security override) |

**Overall: PASS**

### Residual risks / follow-ups

- CGNAT range `100.64.0.0/10` is not classified as private by `netip.Addr.IsPrivate()` — if SSRF protection needs CGNAT blocking, additional logic is required
- DNS rebinding attacks bypass IP-literal checks entirely — a hostname resolver + re-check after resolution is needed for full SSRF protection
- Octal IP notation (e.g., `0177.0.0.1` for `127.0.0.1`) is rejected by `netip.ParseAddr` (returns false = safe), but other parsers may interpret it differently
