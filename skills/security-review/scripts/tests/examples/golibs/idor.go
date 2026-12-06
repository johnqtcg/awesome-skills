package golibs

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"

	"github.com/go-chi/chi/v5"
)

// Order and the two package-level values below stand in for the application's repository
// and auth helper, so the reference's handlers compile unchanged.
type Order struct {
	ID     string `json:"id"`
	UserID string `json:"user_id"`
	Total  int    `json:"total"`
}

type orderRepo map[string]Order

var errNoOrder = errors.New("order not found")

func (o orderRepo) GetOrder(_ context.Context, id string) (Order, error) {
	order, ok := o[id]
	if !ok {
		return Order{}, errNoOrder
	}
	return order, nil
}

type userIDKey struct{}

type authHelper struct{}

func (authHelper) UserIDFrom(ctx context.Context) string {
	id, _ := ctx.Value(userIDKey{}).(string)
	return id
}

var (
	repo = orderRepo{}
	auth authHelper
)

// bind-begin: idor
// BAD: user can access any order by ID
func GetOrderUnscoped(w http.ResponseWriter, r *http.Request) {
	orderID := chi.URLParam(r, "id")
	order, err := repo.GetOrder(r.Context(), orderID)
	if err != nil {
		http.Error(w, "not found", http.StatusNotFound)
		return
	}
	json.NewEncoder(w).Encode(order)
}

// GOOD: verify ownership before returning
func GetOrder(w http.ResponseWriter, r *http.Request) {
	orderID := chi.URLParam(r, "id")
	userID := auth.UserIDFrom(r.Context())
	order, err := repo.GetOrder(r.Context(), orderID)
	if err != nil {
		http.Error(w, "not found", http.StatusNotFound)
		return
	}
	if order.UserID != userID {
		http.Error(w, "not found", http.StatusNotFound) // 404, not 403
		return
	}
	json.NewEncoder(w).Encode(order)
}

// bind-end: idor
