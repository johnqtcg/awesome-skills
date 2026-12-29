# Golden Example: Characterization Testing with Overlay-Injected Red Evidence

This example demonstrates TDD for **pre-existing, untested code** — adding tests to `IsPrivateIPLiteral`, a security-sensitive SSRF guard function.

## Context

```go
// urlutil.go — already implemented, no tests exist
package urlutil

import "net/netip"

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

Single function, ≤10 LOC, but security-sensitive (SSRF guard) — budget doubled per security override rule. Inputs left out to stay inside it are listed under Residual risks.

### Defect hypotheses → test mapping

| # | Hypothesis | Test Case |
|---|-----------|-----------|
| H1 | IPv4-mapped IPv6 (`::ffff:127.0.0.1`) bypasses loopback check | `TestIsPrivateIPLiteral/killer_ipv4_mapped_ipv6_loopback` |
| H2 | Hostname input (not IP) incorrectly returns true | `TestIsPrivateIPLiteral/hostname_not_ip` |
| H3 | Empty string panics or returns true | `TestIsPrivateIPLiteral/empty_string` |
| H4 | Bracketed IPv6 `[::1]` (does not parse) panics or returns true | `TestIsPrivateIPLiteral/bracketed_ipv6` |
| H5 | Public IP wrongly classified as private | `TestIsPrivateIPLiteral/public_ipv4` |
| H6 | Unspecified address `::` is let through as public | `TestIsPrivateIPLiteral/killer_unspecified_ipv6` |
| H7 | Multicast outside the link-local range (`239.255.0.1`) is let through as public | `TestIsPrivateIPLiteral/multicast_not_link_local` |

### Killer cases

1. **`killer_ipv4_mapped_ipv6_loopback`** — `::ffff:127.0.0.1` is 127.0.0.1 written as IPv6. `netip.ParseAddr` keeps that form (`Is4In6()` is true, `Is4()` is false), so an implementation that checks only plain IPv4 and `::1` misses it. **`Kill: Verified`** — loopback check limited to unmapped addresses; only this case failed, quoted below.
2. **`killer_unspecified_ipv6`** — `::` (all zeros) must return true; a function that only checks `IsPrivate()` would miss this. **`Kill: Verified`** — `IsUnspecified()` removed; only this case failed, quoted below.

### Red → Green evidence (Characterization via overlay-injected defects)

Since the implementation already exists, Red evidence comes from injecting the defects the tests
target — through `go test -overlay`, so `urlutil.go` itself is never edited and there is nothing
to revert (recipe: unit-test `references/killer-case-patterns.md` § Verifying the Kill):

```
Step 1: Write tests → go test -count=1 ./internal/urlutil → PASS (characterizes existing behavior)
Step 2: For each row of the table below, write a mutated copy of urlutil.go to $MUT/urlutil.go
        with ONLY that change, map "$PWD/internal/urlutil/urlutil.go" to it in $MUT/overlay.json, then:
        go test -count=1 -overlay="$MUT/overlay.json" ./internal/urlutil → FAIL. Output for H1:
          --- FAIL: TestIsPrivateIPLiteral (0.00s)
              --- FAIL: TestIsPrivateIPLiteral/killer_ipv4_mapped_ipv6_loopback (0.00s)
                  urlutil_test.go:41: IsPrivateIPLiteral("::ffff:127.0.0.1") = false, want true
        Output for H6:
          --- FAIL: TestIsPrivateIPLiteral (0.00s)
              --- FAIL: TestIsPrivateIPLiteral/killer_unspecified_ipv6 (0.00s)
                  urlutil_test.go:41: IsPrivateIPLiteral("::") = false, want true
Step 3: go test -count=1 ./internal/urlutil → PASS (the source on disk was never changed)
```

| Hypothesis | Change in the mutated copy | Cases that failed |
|------------|----------------------------|-------------------|
| H1 | `addr.IsLoopback()` → `addr.IsLoopback() && !addr.Is4In6()` | `killer_ipv4_mapped_ipv6_loopback` |
| H2, H3, H4 | `return false` → `return true` | `hostname_not_ip`, `empty_string`, `bracketed_ipv6` |
| H5 | `addr.IsPrivate()` → `addr.IsGlobalUnicast()` | `public_ipv4` |
| H6 | `addr.IsUnspecified()` → `false` | `killer_unspecified_ipv6` |
| H7 | `addr.IsMulticast()` → `false` | `multicast_not_link_local` |
| — | `addr.IsPrivate()` → `false` | `private_10_x` |
| — | `addr.IsLoopback()` → `false` | `loopback_127_0_0_1`, `loopback_ipv6`, `killer_ipv4_mapped_ipv6_loopback` |
| — | `addr.IsLinkLocalUnicast()` → `false` | `link_local_unicast` |
| — | `addr.IsLinkLocalMulticast()` → `false` | none |

This proves that each case guards the behavior it is named after and is not trivially passing. An
overlay run that "passes" usually means the overlay key did not match the path `go` uses, and
nothing was injected. The last row is a real pass, made with the same key as the rows that failed:
`IsMulticast()` accepts every address `IsLinkLocalMulticast()` accepts, so no input can tell the two
versions apart and no case can protect that check.

### Test code

```go
package urlutil

import "testing"

// Parallel subtests need `go 1.22` or later in go.mod. Below that, add `tt := tt`
// before t.Run: without it every subtest checks only the last row.
func TestIsPrivateIPLiteral(t *testing.T) {
	t.Parallel()
	tests := []struct {
		name string
		host string
		want bool
	}{
		// One address per check in the implementation
		{"private_10_x", "10.0.0.1", true},
		{"loopback_127_0_0_1", "127.0.0.1", true},
		{"loopback_ipv6", "::1", true},
		{"link_local_unicast", "169.254.1.1", true},
		{"link_local_multicast", "ff02::1", true},
		{"multicast_not_link_local", "239.255.0.1", true},

		// Killer: IPv4-mapped IPv6 loopback (SSRF bypass vector)
		{"killer_ipv4_mapped_ipv6_loopback", "::ffff:127.0.0.1", true},

		// Killer: unspecified address
		{"killer_unspecified_ipv6", "::", true},

		// Public (must return false)
		{"public_ipv4", "8.8.8.8", false},

		// Not an IP literal (must return false, not panic)
		{"empty_string", "", false},
		{"hostname_not_ip", "localhost", false},
		{"bracketed_ipv6", "[::1]", false},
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
ok  	example.com/app/internal/urlutil	0.364s	coverage: 100.0% of statements
$ go tool cover -func=coverage.out
example.com/app/internal/urlutil/urlutil.go:6:	IsPrivateIPLiteral	100.0%
total:						(statements)		100.0%
```

Gate scope: the test target `IsPrivateIPLiteral` (its own line); the package total is reported beside it.

Risk-path coverage: the parse error path, the public path and every check except `IsLinkLocalMulticast()` fail a case when they are broken (table above). The percentage cannot show that: the `return` expression is one statement, so one public address and one invalid string already reach 100.0%.

### Scorecard

| # | Check | Result |
|---|-------|--------|
| C1 | Red evidence exists | PASS (overlay-injected: each hypothesis's defect failed the cases it names, H1 and H6 quoted) |
| C2 | Killer case present | PASS (ipv4_mapped_ipv6_loopback, unspecified_ipv6 — both `Kill: Verified`) |
| C3 | Risk-path coverage | PASS (every hypothesis has a case that its defect fails) |
| S1 | Defect hypothesis list | PASS (H1–H7 mapped) |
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

- Left out for the budget, because each takes the same path as a case above: the other RFC 1918 ranges, a public IPv6 address, `host:port`
- `addr.IsLinkLocalMulticast()` is redundant next to `addr.IsMulticast()`; removing it is a separate change
- CGNAT range `100.64.0.0/10` is not classified as private by `netip.Addr.IsPrivate()` — if SSRF protection needs CGNAT blocking, additional logic is required
- DNS rebinding attacks bypass IP-literal checks entirely — a hostname resolver + re-check after resolution is needed for full SSRF protection
- Every string `netip.ParseAddr` rejects returns false, and a caller reads that as "not private". Other spellings of 127.0.0.1 are among them: `127.1` and `2130706433` do not parse here, but a C-library resolver turns both into 127.0.0.1. The caller must strip brackets and port first and must not take false as proof that a string is safe to connect to
