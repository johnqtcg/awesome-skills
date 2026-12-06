package secexamples

import (
	"encoding/json"
	"net/http"
)

var data = map[string]string{"status": "ok"}

// bind-begin: security-headers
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

// bind-end: security-headers
