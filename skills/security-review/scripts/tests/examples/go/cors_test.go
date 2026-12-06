package secexamples

import (
	"net/http"
	"net/http/httptest"
	"testing"
)

// browserMayRead is the Fetch standard's CORS check (fetch.spec.whatwg.org, "CORS check"),
// the decision a browser makes before letting script read a cross-origin response:
//
//  1. origin := the Access-Control-Allow-Origin value; absent → failure
//  2. credentials not "include" and origin is "*" → success
//  3. origin is not the request's serialized origin → failure
//  4. credentials not "include" → success
//  5. Access-Control-Allow-Credentials is "true" → success, otherwise failure
//
// Chromium reports steps 2–3 for the wildcard case as "The value of the
// 'Access-Control-Allow-Origin' header in the response must not be the wildcard '*' when
// the request's credentials mode is 'include'." It is an oracle for these cases, not a
// browser: it does not model preflight method/header checks.
func browserMayRead(h http.Header, requestOrigin string, includeCredentials bool) bool {
	values := h.Values("Access-Control-Allow-Origin")
	if len(values) != 1 { // absent, or several values that combine into a list
		return false
	}
	origin := values[0]
	if !includeCredentials && origin == "*" {
		return true
	}
	if origin != requestOrigin {
		return false
	}
	if !includeCredentials {
		return true
	}
	return h.Get("Access-Control-Allow-Credentials") == "true"
}

const (
	appOrigin  = "https://app.example.com"
	evilOrigin = "https://evil.example"
)

var secretHandler = http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
	w.Write([]byte("account balance: 1000"))
})

func corsRequest(mw func(http.Handler) http.Handler, method, origin string) (*httptest.ResponseRecorder, bool) {
	called := false
	next := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		called = true
		secretHandler(w, r)
	})
	req := httptest.NewRequest(method, "https://api.example.com/account", nil)
	req.Header.Set("Origin", origin)
	rec := httptest.NewRecorder()
	mw(next).ServeHTTP(rec, req)
	return rec, called
}

// TestWildcardWithCredentialsIsBrokenNotExploitable pins the relabelled block: no origin can
// read a credentialed response — the attacker's cannot, and neither can the app's own.
func TestWildcardWithCredentialsIsBrokenNotExploitable(t *testing.T) {
	for _, origin := range []string{evilOrigin, appOrigin} {
		rec, _ := corsRequest(CORSWildcardCredentials, http.MethodGet, origin)
		if browserMayRead(rec.Header(), origin, true) {
			t.Fatalf("%s could read a credentialed response under ACAO '*'; the block's label is wrong", origin)
		}
	}
	rec, _ := corsRequest(CORSWildcardCredentials, http.MethodGet, evilOrigin)
	if !browserMayRead(rec.Header(), evilOrigin, false) {
		t.Fatal("an uncredentialed read of ACAO '*' should succeed for any origin")
	}
}

func TestReflectedOriginWithCredentialsIsReadableByAnySite(t *testing.T) {
	rec, _ := corsRequest(CORSReflectOrigin, http.MethodGet, evilOrigin)
	if !browserMayRead(rec.Header(), evilOrigin, true) {
		t.Fatalf("BAD: expected %s to read the credentialed response; headers %v", evilOrigin, rec.Header())
	}
}

func TestAllowlistAdmitsOnlyListedOrigins(t *testing.T) {
	for origin, want := range map[string]bool{
		appOrigin:                         true,
		"https://admin.example.com":       true,
		evilOrigin:                        false,
		"https://app.example.com.evil.io": false,
		"http://app.example.com":          false, // scheme is part of the origin
		"null":                            false, // sandboxed iframes and file: pages send this
	} {
		rec, called := corsRequest(CORSMiddleware, http.MethodGet, origin)
		if got := browserMayRead(rec.Header(), origin, true); got != want {
			t.Errorf("GOOD: credentialed read from %q allowed=%v, want %v", origin, got, want)
		}
		if !called {
			t.Errorf("GOOD: a GET from %q did not reach the handler", origin)
		}
		if rec.Header().Get("Vary") != "Origin" {
			t.Errorf("GOOD: response for %q lacks Vary: Origin", origin)
		}
	}
}

func TestAllowlistAnswersPreflightWithoutCallingTheHandler(t *testing.T) {
	rec, called := corsRequest(CORSMiddleware, http.MethodOptions, appOrigin)
	if called || rec.Code != http.StatusNoContent {
		t.Fatalf("GOOD: preflight status %d, handler called=%v; want 204 without the handler", rec.Code, called)
	}
	if rec.Header().Get("Access-Control-Allow-Methods") == "" || !browserMayRead(rec.Header(), appOrigin, true) {
		t.Fatalf("GOOD: preflight from an allowed origin lacks the CORS grant: %v", rec.Header())
	}
	rec, _ = corsRequest(CORSMiddleware, http.MethodOptions, evilOrigin)
	if rec.Header().Get("Access-Control-Allow-Origin") != "" {
		t.Fatalf("GOOD: preflight from %s was granted: %v", evilOrigin, rec.Header())
	}
}
