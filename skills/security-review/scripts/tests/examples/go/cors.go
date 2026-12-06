package secexamples

import "net/http"

// bind-begin: cors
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

// bind-end: cors
