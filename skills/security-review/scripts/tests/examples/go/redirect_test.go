package secexamples

import (
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

const appHost = "app.example.com"

// browserHost approximates how a browser resolves a Location header against
// https://app.example.com/ for the inputs under test, following the three WHATWG URL
// Standard rules that matter here: ASCII tab/newline are removed and surrounding spaces
// stripped; "\" is treated as "/" in special-scheme (http/https) URLs; and a leading run of
// two or more slashes starts an authority no matter how many slashes follow. It is an
// oracle for these cases, not a URL parser.
func browserHost(loc string) string {
	s := strings.Map(func(r rune) rune {
		if r == '\t' || r == '\n' || r == '\r' {
			return -1
		}
		return r
	}, loc)
	s = strings.TrimSpace(s)
	s = strings.ReplaceAll(s, `\`, "/")
	if strings.HasPrefix(s, "//") {
		rest := strings.TrimLeft(s, "/")
		if i := strings.IndexAny(rest, "/?#"); i >= 0 {
			rest = rest[:i]
		}
		return rest
	}
	if u, err := url.Parse(s); err == nil && u.Scheme != "" {
		if u.Host == "" {
			return u.Scheme + ":" // javascript:, data: — never same-origin navigation
		}
		return u.Host
	}
	return appHost
}

var redirectAttacks = []string{
	"https://evil.com/phishing",
	"//evil.com",
	"///evil.com",
	`/\evil.com`,
	`\\evil.com`,
	"/\t/evil.com",
	" //evil.com",
	"javascript:alert(1)",
	"evil.com",
}

// TestSafeRedirectStaysOnOrigin runs every attack through the documented handler, so
// http.Redirect's own rewriting is part of what is proven.
func TestSafeRedirectStaysOnOrigin(t *testing.T) {
	for _, in := range redirectAttacks {
		rec := httptest.NewRecorder()
		req := httptest.NewRequest(http.MethodGet, "https://"+appHost+"/cb?redirect="+url.QueryEscape(in), nil)
		CallbackHandler(rec, req)
		loc := rec.Header().Get("Location")
		if got := browserHost(loc); got != appHost {
			t.Errorf("redirect=%q -> Location %q -> browser goes to %q", in, loc, got)
		}
	}
}

// TestSafeRedirectTargetAloneIsSafe: the helper is documented as sufficient on its own (code
// may set Location without http.Redirect, which happens to clean "///evil.com"), so its own
// output must already stay on the origin.
func TestSafeRedirectTargetAloneIsSafe(t *testing.T) {
	for _, in := range redirectAttacks {
		out := safeRedirectTarget(in)
		if got := browserHost(out); got != appHost {
			t.Errorf("safeRedirectTarget(%q) = %q -> browser goes to %q", in, out, got)
		}
	}
}

// TestSafeRedirectKeepsLegitimatePaths: a guard that redirects everything to "/" would pass
// the test above; this one fails it.
func TestSafeRedirectKeepsLegitimatePaths(t *testing.T) {
	for _, in := range []string{"/", "/ok/path", "/ok/path?x=1&y=2", "/%5Cnot-a-backslash"} {
		if got := safeRedirectTarget(in); got != in {
			t.Errorf("safeRedirectTarget(%q) = %q, want it kept", in, got)
		}
	}
}

// TestUnvalidatedRedirectGoesOffSite pins the BAD block: the attacker's URL becomes the
// Location header verbatim.
func TestUnvalidatedRedirectGoesOffSite(t *testing.T) {
	rec := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodGet,
		"https://"+appHost+"/cb?redirect="+url.QueryEscape("https://evil.com/phishing"), nil)
	CallbackHandlerUnvalidated(rec, req)
	loc := rec.Header().Get("Location")
	if rec.Code != http.StatusFound || browserHost(loc) != "evil.com" {
		t.Fatalf("BAD: status %d, Location %q; expected a 302 to evil.com", rec.Code, loc)
	}
}

// TestPrefixOnlyGuardIsBypassed pins the ALSO BAD label: if this ever stops failing open,
// the reference's claim about it is wrong and must change.
func TestPrefixOnlyGuardIsBypassed(t *testing.T) {
	loc := prefixOnlyRedirectTarget(`/\evil.com`)
	if got := browserHost(loc); got != "evil.com" {
		t.Fatalf(`prefix-only guard: "/\evil.com" -> %q -> %q; the documented bypass no longer holds`, loc, got)
	}
	for _, blocked := range []string{"https://evil.com/", "//evil.com"} {
		if prefixOnlyRedirectTarget(blocked) != "/" {
			t.Errorf("prefix-only guard should still block %q (the doc says it does)", blocked)
		}
	}
}
