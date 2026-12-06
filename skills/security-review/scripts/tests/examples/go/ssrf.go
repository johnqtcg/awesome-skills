// Package secexamples holds the GOOD security patterns from the skill's references as
// real, compilable, testable code. If a documented pattern does not compile or does not
// actually block what it claims to block, these tests fail — which is the only way to keep
// a security reference honest. `go vet` alone cannot do that.
//
// Regions between `bind-begin: NAME` and `bind-end: NAME` are quoted verbatim in the
// references under a `<!-- bind: examples/go/FILE#NAME -->` marker; test_examples_executable.py
// fails if the two ever differ.
package secexamples

import (
	"fmt"
	"io"
	"net"
	"net/http"
	"net/netip"
	"net/url"
	"syscall"
	"time"
)

// bind-begin: ssrf-good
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

// bind-end: ssrf-good
