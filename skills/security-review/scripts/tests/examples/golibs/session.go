// Package golibs holds the third-party GOOD patterns from references/go-secure-coding.md
// (gorilla/sessions, golang-jwt v5, chi) as compiled, tested code. Regions between
// `bind-begin: NAME` / `bind-end: NAME` are quoted verbatim in the reference.
package golibs

import (
	"net/http"

	"github.com/gorilla/sessions"
)

var store sessions.Store

type account struct{ ID int }

var user = account{ID: 42}

// bind-begin: session-fixation-bad
// BAD: session ID not regenerated after login (session fixation)
func LoginKeepsSessionID(w http.ResponseWriter, r *http.Request) {
	// authenticate user...
	session, _ := store.Get(r, "session")
	session.Values["user_id"] = user.ID
	session.Save(r, w)
}

// ALSO BAD (the common "fix"): expire the old session, then store.New. With
// FilesystemStore, New decodes the ID from the request's cookie, so the logged-in
// "new" session keeps the ID the attacker planted. Replaying the planted cookie after
// this login returned user_id 42.
func LoginExpireThenNew(w http.ResponseWriter, r *http.Request) {
	old, _ := store.Get(r, "session")
	old.Options.MaxAge = -1
	old.Save(r, w)
	newSession, _ := store.New(r, "session") // same ID as the cookie on r
	newSession.Values["user_id"] = user.ID
	newSession.Save(r, w)
}

// bind-end: session-fixation-bad

// bind-begin: session-regenerate-good
// GOOD: issue a NEW session ID at login. store.New(r, name) does not do that with
// gorilla/sessions' FilesystemStore: it decodes the ID from the request's cookie, so the
// "new" session keeps the attacker's ID. Build an empty session instead — Save assigns a
// fresh random ID when the ID is "".
func LoginHandler(w http.ResponseWriter, r *http.Request) {
	// authenticate user...
	if old, err := store.Get(r, "session"); err == nil && !old.IsNew {
		old.Options.MaxAge = -1 // deletes the server-side record of the old ID
		if err := old.Save(r, w); err != nil {
			http.Error(w, "session error", http.StatusInternalServerError)
			return
		}
	}
	fresh := sessions.NewSession(store, "session")
	fresh.IsNew = true
	fresh.Values["user_id"] = user.ID
	fresh.Options = &sessions.Options{
		Path:     "/",
		HttpOnly: true,
		Secure:   true,
		SameSite: http.SameSiteStrictMode,
		MaxAge:   3600,
	}
	if err := fresh.Save(r, w); err != nil {
		http.Error(w, "session error", http.StatusInternalServerError)
		return
	}
}

// bind-end: session-regenerate-good
