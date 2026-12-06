package golibs

import (
	"net/http"

	"github.com/go-chi/chi/v5"
)

func adminUsers(w http.ResponseWriter, _ *http.Request) { w.Write([]byte("users")) }

func adminExport(w http.ResponseWriter, _ *http.Request) { w.Write([]byte("export")) }

// bind-begin: chi-routes-bad
// BAD (silent): a route registered on the parent router, outside the protected group.
// It compiles, starts, and serves /api/admin/export to anyone.
func routesBad(auth func(http.Handler) http.Handler) http.Handler {
	r := chi.NewRouter()
	r.Group(func(r chi.Router) {
		r.Use(auth)
		r.Get("/api/admin/users", adminUsers)
	})
	r.Get("/api/admin/export", adminExport) // no auth
	return r
}

// bind-end: chi-routes-bad

// bind-begin: chi-routes-good
// GOOD: mount the middleware on the path prefix, so every route under it — including
// ones added later — passes through auth.
func routesGood(auth func(http.Handler) http.Handler) http.Handler {
	r := chi.NewRouter()
	r.Route("/api/admin", func(r chi.Router) {
		r.Use(auth)
		r.Get("/users", adminUsers)
		r.Get("/export", adminExport)
	})
	return r
}

// bind-end: chi-routes-good
