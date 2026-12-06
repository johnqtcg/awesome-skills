package golibs

import (
	"net/http"
	"net/http/httptest"
	"os"
	"strings"
	"testing"
	"time"

	"github.com/go-chi/chi/v5"
	"github.com/golang-jwt/jwt/v5"
	"github.com/gorilla/securecookie"
	"github.com/gorilla/sessions"
)

// ---- session fixation ---------------------------------------------------------------

var sessionKey = []byte("0123456789abcdef0123456789abcdef")

func newFSStore(t *testing.T) *sessions.FilesystemStore {
	t.Helper()
	dir, err := os.MkdirTemp(os.Getenv("TMPDIR"), "sessions")
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { os.RemoveAll(dir) })
	fs := sessions.NewFilesystemStore(dir, sessionKey)
	store = fs
	return fs
}

func cookieID(t *testing.T, c *http.Cookie) string {
	t.Helper()
	var id string
	codec := securecookie.New(sessionKey, nil)
	codec.MaxLength(0)
	if err := securecookie.DecodeMulti("session", c.Value, &id, codec); err != nil {
		return ""
	}
	return id
}

// attackerCookie plays the fixation setup: the attacker obtains a genuine anonymous
// session and plants its cookie in the victim's browser.
func attackerCookie(t *testing.T) *http.Cookie {
	t.Helper()
	rec := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodGet, "/", nil)
	s, _ := store.Get(req, "session")
	s.Values["anon"] = true
	if err := s.Save(req, rec); err != nil {
		t.Fatal(err)
	}
	return rec.Result().Cookies()[0]
}

func lastSessionCookie(rec *httptest.ResponseRecorder) *http.Cookie {
	var last *http.Cookie
	for _, c := range rec.Result().Cookies() {
		if c.Name == "session" && c.MaxAge > 0 {
			last = c
		}
	}
	return last
}

func replayUserID(t *testing.T, c *http.Cookie) any {
	t.Helper()
	req := httptest.NewRequest(http.MethodGet, "/", nil)
	req.AddCookie(c)
	s, _ := store.New(req, "session")
	return s.Values["user_id"]
}

// TestStoreNewReusesCookieID pins the fact the reference's ALSO BAD rests on: with
// FilesystemStore, store.New(r, ...) adopts the session ID carried by the request.
func TestStoreNewReusesCookieID(t *testing.T) {
	newFSStore(t)
	planted := attackerCookie(t)
	req := httptest.NewRequest(http.MethodPost, "/login", nil)
	req.AddCookie(planted)
	s, _ := store.New(req, "session")
	if s.ID != cookieID(t, planted) {
		t.Fatalf("store.New did not reuse the cookie's ID (got %q); the reference's ALSO BAD claim is stale", s.ID)
	}
}

// TestFixationBadLoginsKeepThePlantedID pins both BAD variants: after the victim logs in
// carrying the attacker's planted cookie, the attacker replays that cookie as user 42.
func TestFixationBadLoginsKeepThePlantedID(t *testing.T) {
	for name, login := range map[string]http.HandlerFunc{
		"BAD no regeneration":         LoginKeepsSessionID,
		"ALSO BAD expire + store.New": LoginExpireThenNew,
	} {
		t.Run(name, func(t *testing.T) {
			newFSStore(t)
			planted := attackerCookie(t)
			rec := httptest.NewRecorder()
			req := httptest.NewRequest(http.MethodPost, "/login", nil)
			req.AddCookie(planted)
			login(rec, req)
			if got := replayUserID(t, planted); got != user.ID {
				t.Fatalf("replaying the planted cookie gave user_id %v, want %d; the reference's claim is stale",
					got, user.ID)
			}
		})
	}
}

func TestLoginIssuesFreshSessionID(t *testing.T) {
	newFSStore(t)
	planted := attackerCookie(t)

	rec := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodPost, "/login", nil)
	req.AddCookie(planted)
	LoginHandler(rec, req)

	issued := lastSessionCookie(rec)
	if issued == nil {
		t.Fatalf("login set no live session cookie (status %d)", rec.Code)
	}
	if cookieID(t, issued) == cookieID(t, planted) {
		t.Fatal("login kept the attacker's session ID — session fixation")
	}
	if got := replayUserID(t, planted); got != nil {
		t.Fatalf("attacker replaying the planted cookie is logged in as user %v", got)
	}
	if got := replayUserID(t, issued); got != user.ID {
		t.Fatalf("the victim's new cookie does not carry the login (user_id=%v)", got)
	}
}

func TestLoginWithoutPriorSessionSucceeds(t *testing.T) {
	newFSStore(t)
	rec := httptest.NewRecorder()
	LoginHandler(rec, httptest.NewRequest(http.MethodPost, "/login", nil))
	if rec.Code != http.StatusOK || lastSessionCookie(rec) == nil {
		t.Fatalf("first login failed: status %d", rec.Code)
	}
}

// ---- JWT ------------------------------------------------------------------------------

func sign(t *testing.T, m jwt.SigningMethod, claims jwt.MapClaims) string {
	t.Helper()
	s, err := jwt.NewWithClaims(m, claims).SignedString(mySecret)
	if err != nil {
		t.Fatal(err)
	}
	return s
}

func noneToken(t *testing.T) string {
	t.Helper()
	s, err := jwt.NewWithClaims(jwt.SigningMethodNone, jwt.MapClaims{"sub": "admin", "iss": "myapp", "aud": "myapi",
		"exp": time.Now().Add(time.Hour).Unix()}).SignedString(jwt.UnsafeAllowNoneSignatureType)
	if err != nil {
		t.Fatal(err)
	}
	return s
}

func TestJWT(t *testing.T) {
	future := time.Now().Add(time.Hour).Unix()
	valid := jwt.MapClaims{"sub": "u1", "iss": "myapp", "aud": "myapi", "exp": future}
	noExp := jwt.MapClaims{"sub": "u1", "iss": "myapp", "aud": "myapi"}
	wrongAud := jwt.MapClaims{"sub": "u1", "iss": "myapp", "aud": "other", "exp": future}

	cases := []struct {
		name      string
		token     string
		parse     func(string) (*jwt.Token, error)
		wantValid bool
	}{
		{"GOOD accepts a valid token", sign(t, jwt.SigningMethodHS256, valid), ParseToken, true},
		{"GOOD rejects a token without exp", sign(t, jwt.SigningMethodHS256, noExp), ParseToken, false},
		{"GOOD rejects wrong audience", sign(t, jwt.SigningMethodHS256, wrongAud), ParseToken, false},
		{"GOOD rejects an unpinned algorithm", sign(t, jwt.SigningMethodHS512, valid), ParseToken, false},
		{"GOOD rejects alg=none", noneToken(t), ParseToken, false},
		// The BAD rows pin what the reference says about the BAD example.
		{"BAD accepts a token without exp (the real finding)", sign(t, jwt.SigningMethodHS256, noExp), ParseTokenUnchecked, true},
		{"BAD accepts a token minted for another audience", sign(t, jwt.SigningMethodHS256, wrongAud), ParseTokenUnchecked, true},
		{"BAD already rejects alg=none in v5 (not the finding)", noneToken(t), ParseTokenUnchecked, false},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			tok, err := c.parse(c.token)
			got := err == nil && tok != nil && tok.Valid
			if got != c.wantValid {
				t.Fatalf("valid = %v, want %v (err: %v)", got, c.wantValid, err)
			}
		})
	}
}

// ---- chi route protection ---------------------------------------------------------------

func denyAll(http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		http.Error(w, "unauthorized", http.StatusUnauthorized)
	})
}

func status(h http.Handler, path string) int {
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, path, nil))
	return rec.Code
}

func TestChiRouteOutsideGroupIsUnauthenticated(t *testing.T) {
	bad := routesBad(denyAll)
	if got := status(bad, "/api/admin/users"); got != http.StatusUnauthorized {
		t.Fatalf("BAD: grouped route status %d, want 401", got)
	}
	if got := status(bad, "/api/admin/export"); got != http.StatusOK {
		t.Fatalf("BAD: the route outside the group returned %d; the doc says it is served without auth", got)
	}
	good := routesGood(denyAll)
	for _, p := range []string{"/api/admin/users", "/api/admin/export"} {
		if got := status(good, p); got != http.StatusUnauthorized {
			t.Fatalf("GOOD: %s returned %d, want 401", p, got)
		}
	}
}

// TestChiUseAfterRoutePanics pins why "Use after Get" is not reported as a bypass: chi
// refuses it at router construction, so it cannot reach production silently.
func TestChiUseAfterRoutePanics(t *testing.T) {
	defer func() {
		p := recover()
		if p == nil || !strings.Contains(p.(string), "all middlewares must be defined before routes") {
			t.Fatalf("expected chi's middleware-order panic, got %v", p)
		}
	}()
	r := chi.NewRouter()
	r.Get("/api/admin/users", adminUsers)
	r.Use(denyAll)
}
