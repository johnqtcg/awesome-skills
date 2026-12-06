package secexamples

import (
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

// TestGuardBlocksInternalTargets proves the documented guard actually blocks the addresses
// the reference claims it blocks. Only blocked cases are exercised, so the test needs no
// network: the Control hook rejects before any packet leaves.
//
// Every address in the reference's "Verified: this guard rejects …" sentence must appear in
// this table (test_examples_executable.py checks that), so the prose cannot claim more than
// this test proves.
func TestGuardBlocksInternalTargets(t *testing.T) {
	for _, target := range []string{
		"http://127.0.0.1:80/",
		"http://localhost:80/",
		"http://[::1]:80/",
		"http://[::ffff:127.0.0.1]:80/",            // IPv4-mapped IPv6 smuggling
		"http://169.254.169.254/latest/meta-data/", // cloud instance metadata
		"http://10.0.0.1/",
		"http://192.168.1.1/",
		"http://172.16.0.1/",
		"http://0.0.0.0/",
		"http://100.100.100.200/",          // CGNAT: Alibaba Cloud metadata; IsPrivate misses it
		"http://100.64.0.1/",               // CGNAT lower edge
		"http://[64:ff9b::a9fe:a9fe]/",     // NAT64 form of 169.254.169.254
		"http://[::ffff:100.100.100.200]/", // mapped CGNAT: only Unmap makes the prefix check see it
		"http://[fd00::1]/",                // IPv6 ULA
	} {
		t.Run(target, func(t *testing.T) {
			resp, err := safeClient.Get(target)
			if err == nil {
				resp.Body.Close()
				t.Fatalf("guard ALLOWED %s — SSRF protection is broken", target)
			}
			if !strings.Contains(err.Error(), "ssrf guard") {
				t.Fatalf("blocked for the wrong reason (%v); the guard must be what rejects it", err)
			}
		})
	}
}

// TestClassifierAcceptsPublicAddresses covers the allow side without dialing anything,
// including the addresses just outside each blocked range.
func TestClassifierAcceptsPublicAddresses(t *testing.T) {
	for _, addr := range []string{
		"8.8.8.8:443",
		"1.1.1.1:443",
		"93.184.216.34:443",
		"172.32.0.1:443",     // just outside 172.16/12
		"172.15.0.1:443",     // just below 172.16/12
		"100.63.255.255:443", // just below 100.64/10
		"100.128.0.1:443",    // just above 100.64/10
		"[2606:4700::1111]:443",
		"[64:ff9b:1::1]:443", // outside the /96 well-known prefix
	} {
		if err := blockNonPublic("tcp", addr, nil); err != nil {
			t.Errorf("guard rejected public address %s: %v", addr, err)
		}
	}
}

// TestClassifierUnmapsBeforePrefixChecks calls the classifier directly. Through the client the
// dialer already turns ::ffff:a.b.c.d into a.b.c.d before Control runs, so only a direct call
// (a pre-check reusing the function) shows why Unmap is there: Prefix.Contains compares
// families, and a mapped CGNAT address would otherwise pass.
func TestClassifierUnmapsBeforePrefixChecks(t *testing.T) {
	for _, addr := range []string{"[::ffff:100.100.100.200]:80", "[::ffff:100.64.0.1]:443"} {
		if err := blockNonPublic("tcp", addr, nil); err == nil {
			t.Errorf("classifier allowed mapped CGNAT %s", addr)
		}
	}
}

// TestClassifierRejectsUnresolvedHost pins the fail-closed behaviour: if Control is ever
// handed something that is not an IP, it must refuse rather than pass the connection.
func TestClassifierRejectsUnresolvedHost(t *testing.T) {
	if err := blockNonPublic("tcp", "evil.example.com:443", nil); err == nil {
		t.Fatal("guard accepted a non-IP address; it must fail closed")
	}
}

// TestRedirectsAreRefused pins the second control an allowlist cannot provide: an
// allowlisted host that answers 302 must not be followed to an internal address.
func TestRedirectsAreRefused(t *testing.T) {
	if safeClient.CheckRedirect == nil {
		t.Fatal("CheckRedirect must be set; default behaviour follows redirects and re-opens SSRF")
	}
	if err := safeClient.CheckRedirect(nil, nil); err != http.ErrUseLastResponse {
		t.Fatalf("CheckRedirect must return http.ErrUseLastResponse, got %v", err)
	}
}

// TestProxyHandlerRejectsBeforeFetching drives the documented handler: a target outside the
// allowlist and a non-https target are refused without any outbound request.
func TestProxyHandlerRejectsBeforeFetching(t *testing.T) {
	for target, want := range map[string]int{
		"http://169.254.169.254/":     http.StatusForbidden, // not allowlisted
		"https://evil.example/":       http.StatusForbidden, // not allowlisted
		"http://api.example.com/x":    http.StatusForbidden, // allowlisted host, wrong scheme
		"https://api.example.com%zz/": http.StatusForbidden, // unparseable
	} {
		rec := httptest.NewRecorder()
		req := httptest.NewRequest(http.MethodGet, "/proxy?url="+target, nil)
		ProxyHandler(rec, req)
		if rec.Code != want {
			t.Errorf("ProxyHandler(%q) = %d, want %d", target, rec.Code, want)
		}
	}
}
