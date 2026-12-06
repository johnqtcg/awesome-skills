package ratelimit

import (
	"encoding/binary"
	"net/http"
	"net/http/httptest"
	"net/netip"
	"testing"
	"time"

	"golang.org/x/time/rate"
)

var t0 = time.Unix(1_700_000_000, 0)

// slow limiter: 5-request burst, one token per minute, so nothing refills mid-test.
func newLimiter(maxClients int) *IPRateLimiter {
	return NewIPRateLimiter(rate.Every(time.Minute), 5, 10*time.Minute, maxClients)
}

// v6In64 returns the i-th address inside 2001:db8:1:2::/64, with a spread-out interface ID.
func v6In64(i int) string {
	var b [16]byte
	copy(b[:8], []byte{0x20, 0x01, 0x0d, 0xb8, 0, 1, 0, 2})
	binary.BigEndian.PutUint64(b[8:], uint64(i+1)*0x9e3779b97f4a7c15)
	return netip.AddrPortFrom(netip.AddrFrom16(b), 443).String()
}

func v4(i int) string {
	return netip.AddrPortFrom(netip.AddrFrom4([4]byte{198, 18, byte(i >> 8), byte(i)}), 443).String()
}

func allowedCount(rl *IPRateLimiter, remoteAddrs []string, now time.Time) int {
	n := 0
	for _, a := range remoteAddrs {
		if rl.Allow(clientKey(a), now) {
			n++
		}
	}
	return n
}

// TestRotatingInsideA64IsOneClient is the regression for the per-address limiter this
// example replaced: 10000 addresses from one /64 were all allowed and made 10000 entries.
func TestRotatingInsideA64IsOneClient(t *testing.T) {
	rl := newLimiter(1000)
	addrs := make([]string, 10000)
	for i := range addrs {
		addrs[i] = v6In64(i)
	}
	if got := allowedCount(rl, addrs, t0); got != 5 {
		t.Fatalf("allowed %d of %d requests rotating inside one /64, want the burst (5)", got, len(addrs))
	}
	if len(rl.clients) != 1 {
		t.Fatalf("table has %d entries for one /64, want 1", len(rl.clients))
	}
}

func TestSeparateClientsHaveSeparateBuckets(t *testing.T) {
	rl := newLimiter(1000)
	for name, pair := range map[string][2]string{
		"IPv4 neighbours":   {"203.0.113.4:1", "203.0.113.5:1"},
		"adjacent IPv6 /64": {"[2001:db8:1:2::1]:1", "[2001:db8:1:3::1]:1"},
	} {
		first := make([]string, 6)
		for i := range first {
			first[i] = pair[0]
		}
		if got := allowedCount(rl, first, t0); got != 5 {
			t.Errorf("%s: first client allowed %d of 6, want 5", name, got)
		}
		if !rl.Allow(clientKey(pair[1]), t0) {
			t.Errorf("%s: %s was limited by %s's bucket", name, pair[1], pair[0])
		}
	}
}

func TestIPv4MappedAddressIsTheIPv4Client(t *testing.T) {
	if clientKey("[::ffff:192.0.2.1]:1") != clientKey("192.0.2.1:2") {
		t.Fatal("::ffff:192.0.2.1 and 192.0.2.1 got different keys")
	}
	// Without Unmap both would fall into ::/64 and share one bucket.
	if clientKey("[::ffff:192.0.2.1]:1") == clientKey("[::ffff:198.51.100.1]:1") {
		t.Fatal("two different IPv4-mapped clients share a key")
	}
	rl := newLimiter(1000)
	for range 5 {
		rl.Allow(clientKey("[::ffff:192.0.2.1]:1"), t0)
	}
	if rl.Allow(clientKey("192.0.2.1:9"), t0) {
		t.Fatal("the plain IPv4 form escaped the bucket its mapped form exhausted")
	}
	if !rl.Allow(clientKey("[::ffff:198.51.100.1]:1"), t0) {
		t.Fatal("another IPv4-mapped client was limited by the first one's bucket")
	}
}

func TestIdleEntriesAreEvicted(t *testing.T) {
	rl := newLimiter(1000)
	for i := range 100 {
		rl.Allow(clientKey(v4(i)), t0)
	}
	rl.Allow(clientKey(v4(0)), t0.Add(5*time.Minute)) // client 0 stays active
	if len(rl.clients) != 100 {
		t.Fatalf("no sweep is due before ttl, yet the table has %d entries, want 100", len(rl.clients))
	}
	rl.Allow(clientKey("203.0.113.200:1"), t0.Add(10*time.Minute)) // ttl since the last sweep
	if len(rl.clients) != 2 {
		t.Fatalf("after ttl the table has %d entries, want 2 (active client 0 + the new one)", len(rl.clients))
	}
	if _, ok := rl.clients[clientKey(v4(0))]; !ok {
		t.Fatal("the sweep evicted a client seen within ttl")
	}
}

func TestTableCannotGrowPastItsCap(t *testing.T) {
	rl := newLimiter(100)
	addrs := make([]string, 10000)
	for i := range addrs {
		addrs[i] = v4(i)
	}
	got := allowedCount(rl, addrs, t0)
	if len(rl.clients) != 100 {
		t.Fatalf("table grew to %d entries, cap is 100", len(rl.clients))
	}
	// 100 clients with their own bucket get their first request; the other 9900 share
	// the overflow bucket's burst of 5.
	if got != 105 {
		t.Fatalf("allowed %d of 10000 one-shot clients, want 105", got)
	}
}

func TestUnparseableRemoteAddrSharesTheOverflowBucket(t *testing.T) {
	rl := newLimiter(1000)
	if got := allowedCount(rl, []string{"@", "", "@", "", "@", "", "@"}, t0); got != 5 {
		t.Fatalf("allowed %d unattributable requests, want the overflow burst (5)", got)
	}
	if len(rl.clients) != 0 {
		t.Fatalf("unattributable requests created %d entries", len(rl.clients))
	}
}

func TestLoginHandlerAloneIsUnlimited(t *testing.T) {
	for i := range 100 {
		rec := httptest.NewRecorder()
		req := httptest.NewRequest(http.MethodPost, "/login", nil)
		req.RemoteAddr = "203.0.113.9:4000"
		LoginHandler(rec, req)
		if rec.Code != http.StatusOK {
			t.Fatalf("BAD: attempt %d got %d; the bare handler has no limit", i, rec.Code)
		}
	}
}

func TestMiddlewareLimitsPerClient(t *testing.T) {
	h := RateLimitMiddleware(NewIPRateLimiter(rate.Every(time.Hour), 5, 2*time.Hour, 1000))(http.HandlerFunc(LoginHandler))
	post := func(remote string) *httptest.ResponseRecorder {
		rec := httptest.NewRecorder()
		req := httptest.NewRequest(http.MethodPost, "/login", nil)
		req.RemoteAddr = remote
		h.ServeHTTP(rec, req)
		return rec
	}
	for i := range 5 {
		if rec := post("203.0.113.7:4000"); rec.Code != http.StatusOK {
			t.Fatalf("attempt %d within the burst got %d", i, rec.Code)
		}
	}
	rec := post("203.0.113.7:4001")
	if rec.Code != http.StatusTooManyRequests || rec.Header().Get("Retry-After") == "" {
		t.Fatalf("6th attempt: status %d, Retry-After %q; want 429 with Retry-After", rec.Code, rec.Header().Get("Retry-After"))
	}
	if rec := post("203.0.113.8:4000"); rec.Code != http.StatusOK {
		t.Fatalf("a different client got %d", rec.Code)
	}
}
