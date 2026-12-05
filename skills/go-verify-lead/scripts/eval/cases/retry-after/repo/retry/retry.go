// Package retry sends HTTP requests again when the failure looks temporary.
package retry

import (
	"context"
	"net/http"
	"time"
)

// Retrier sends a request and retries it on temporary failures.
type Retrier struct {
	Client      *http.Client
	MaxAttempts int                                              // total attempts including the first; below 1 means 1
	Backoff     func(attempt int) time.Duration                  // wait after attempt number `attempt` (1-based)
	Sleep       func(ctx context.Context, d time.Duration) error // waits d, or returns ctx.Err() if ctx ends first
	Now         func() time.Time                                 // the clock; nil means time.Now
}

// Do sends req and retries network errors and 502, 503 and 504 responses, waiting
// Backoff(attempt) between attempts, for at most MaxAttempts attempts. It returns the last
// response, or the last error when the last attempt produced no response.
func (r *Retrier) Do(req *http.Request) (*http.Response, error) {
	attempts := max(r.MaxAttempts, 1)
	for attempt := 1; ; attempt++ {
		resp, err := r.Client.Do(req)
		if attempt == attempts || !retryable(resp, err) {
			return resp, err
		}
		if resp != nil {
			_ = resp.Body.Close()
		}
		if err := r.Sleep(req.Context(), r.Backoff(attempt)); err != nil {
			return nil, err
		}
	}
}

func retryable(resp *http.Response, err error) bool {
	if err != nil {
		return true
	}
	switch resp.StatusCode {
	case http.StatusBadGateway, http.StatusServiceUnavailable, http.StatusGatewayTimeout:
		return true
	}
	return false
}
