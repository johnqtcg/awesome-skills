package secexamples

import (
	"net/http"
	"net/http/httptest"
	"testing"
)

var wantSecurityHeaders = map[string]string{
	"X-Content-Type-Options":    "nosniff",
	"X-Frame-Options":           "DENY",
	"Strict-Transport-Security": "max-age=63072000; includeSubDomains; preload",
	"Content-Security-Policy":   "default-src 'self'",
	"Referrer-Policy":           "strict-origin-when-cross-origin",
	"Permissions-Policy":        "camera=(), microphone=(), geolocation=()",
}

func TestSecurityHeadersMiddleware(t *testing.T) {
	bare := httptest.NewRecorder()
	handler(bare, httptest.NewRequest(http.MethodGet, "/", nil))
	for name := range wantSecurityHeaders {
		if bare.Header().Get(name) != "" {
			t.Errorf("BAD handler unexpectedly sets %s", name)
		}
	}

	rec := httptest.NewRecorder()
	SecurityHeaders(http.HandlerFunc(handler)).ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/", nil))
	for name, want := range wantSecurityHeaders {
		if got := rec.Header().Get(name); got != want {
			t.Errorf("GOOD: %s = %q, want %q", name, got, want)
		}
	}
	if rec.Code != http.StatusOK || rec.Body.String() != bare.Body.String() {
		t.Errorf("GOOD: the wrapped handler's response changed: %d %q", rec.Code, rec.Body.String())
	}
}
