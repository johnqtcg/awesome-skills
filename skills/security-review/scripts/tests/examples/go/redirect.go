package secexamples

import (
	"net/http"
	"net/url"
	"strings"
)

// bind-begin: open-redirect-bad
// BAD: redirect to user-controlled URL without validation
func CallbackHandlerUnvalidated(w http.ResponseWriter, r *http.Request) {
	redirectURL := r.URL.Query().Get("redirect")
	http.Redirect(w, r, redirectURL, http.StatusFound)
	// attacker: ?redirect=https://evil.com/phishing
}

// bind-end: open-redirect-bad

// bind-begin: open-redirect-also-bad
// ALSO BAD: the common "fixed" version. It blocks "https://evil.com" and "//evil.com",
// but browsers treat "\" as "/" in http(s) URLs, so "/\evil.com" passes both checks and
// lands on evil.com.
func prefixOnlyRedirectTarget(raw string) string {
	parsed, err := url.Parse(raw)
	if err != nil || parsed.IsAbs() || strings.HasPrefix(raw, "//") {
		return "/"
	}
	return raw
}

// bind-end: open-redirect-also-bad

// bind-begin: open-redirect-good
// GOOD: accept only a same-origin path; anything else becomes "/".
func safeRedirectTarget(raw string) string {
	// A browser skips ANY run of "/" and "\" after the scheme position, so "//evil.com",
	// "///evil.com" and "/\evil.com" all name another host. Require exactly one leading
	// "/" and no backslash anywhere.
	if !strings.HasPrefix(raw, "/") || strings.HasPrefix(raw, "//") || strings.ContainsRune(raw, '\\') {
		return "/"
	}
	u, err := url.Parse(raw) // also rejects ASCII control characters ("/\t/evil.com")
	if err != nil || u.Scheme != "" || u.Host != "" || u.User != nil {
		return "/"
	}
	return raw
}

func CallbackHandler(w http.ResponseWriter, r *http.Request) {
	http.Redirect(w, r, safeRedirectTarget(r.URL.Query().Get("redirect")), http.StatusFound)
}

// bind-end: open-redirect-good
