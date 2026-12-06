package secexamples

import (
	"context"
	"fmt"
	"io"
	"net"
	"net/http"
)

// bind-begin: ssrf-bad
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

// bind-end: ssrf-bad
