// Package ratelimit holds the reference's rate-limiting example, tested against
// golang.org/x/time/rate.
package ratelimit

import (
	"net/http"
	"net/netip"
	"sync"
	"time"

	"golang.org/x/time/rate"
)

// bind-begin: rate-limit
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

// bind-end: rate-limit
