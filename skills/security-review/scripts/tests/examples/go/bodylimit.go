package secexamples

import (
	"encoding/json"
	"net/http"
)

type CreateRequest struct {
	Name string `json:"name"`
}

// bind-begin: body-limit
// BAD: unbounded request body
func CreateHandlerUnbounded(w http.ResponseWriter, r *http.Request) {
	var req CreateRequest
	json.NewDecoder(r.Body).Decode(&req) // attacker can send GB payload
}

// GOOD: limit body size
func CreateHandler(w http.ResponseWriter, r *http.Request) {
	r.Body = http.MaxBytesReader(w, r.Body, 1<<20) // 1MB limit
	var req CreateRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		http.Error(w, "request too large or invalid", http.StatusBadRequest)
		return
	}
}

// bind-end: body-limit
