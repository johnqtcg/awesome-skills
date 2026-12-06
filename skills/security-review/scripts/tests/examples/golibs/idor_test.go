package golibs

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/go-chi/chi/v5"
)

func getOrderAs(h http.HandlerFunc, userID, orderID string) *httptest.ResponseRecorder {
	r := chi.NewRouter()
	r.Get("/orders/{id}", h)
	req := httptest.NewRequest(http.MethodGet, "/orders/"+orderID, nil)
	req = req.WithContext(context.WithValue(req.Context(), userIDKey{}, userID))
	rec := httptest.NewRecorder()
	r.ServeHTTP(rec, req)
	return rec
}

func TestOrderLookupIsScopedToTheOwner(t *testing.T) {
	repo = orderRepo{"o-1": {ID: "o-1", UserID: "alice", Total: 4200}}
	t.Cleanup(func() { repo = orderRepo{} })

	if rec := getOrderAs(GetOrderUnscoped, "mallory", "o-1"); rec.Code != http.StatusOK ||
		!strings.Contains(rec.Body.String(), `"user_id":"alice"`) {
		t.Fatalf("BAD: expected mallory to read alice's order, got %d %q", rec.Code, rec.Body.String())
	}

	if rec := getOrderAs(GetOrder, "alice", "o-1"); rec.Code != http.StatusOK ||
		!strings.Contains(rec.Body.String(), `"total":4200`) {
		t.Fatalf("GOOD: the owner could not read her order: %d %q", rec.Code, rec.Body.String())
	}

	// A non-owner and a nonexistent ID must be indistinguishable: same status, same body.
	denied := getOrderAs(GetOrder, "mallory", "o-1")
	missing := getOrderAs(GetOrder, "mallory", "o-404")
	if denied.Code != http.StatusNotFound || denied.Code != missing.Code || denied.Body.String() != missing.Body.String() {
		t.Fatalf("GOOD: non-owner got %d %q, nonexistent got %d %q; want identical 404s",
			denied.Code, denied.Body.String(), missing.Code, missing.Body.String())
	}
	if unauth := getOrderAs(GetOrder, "", "o-1"); unauth.Code != http.StatusNotFound {
		t.Fatalf("GOOD: a request with no user got %d", unauth.Code)
	}
}
