// Package retry sends HTTP requests again when the failure looks temporary.
package retry

import (
	"context"
	"fmt"
	"io"
	"net/http"
	"strconv"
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

// Do sends req and retries network errors and 429, 502, 503 and 504 responses for at most
// MaxAttempts attempts, waiting Retry-After when the response gives it and Backoff(attempt)
// otherwise. A request is retried only if it can be sent again safely: its body can be
// replayed, and a POST or PATCH carries an Idempotency-Key. It stops early rather than wait
// past the request's deadline. It returns the last response, or the last error when the last
// attempt produced no response, and closes every response body it does not return.
func (r *Retrier) Do(req *http.Request) (*http.Response, error) {
	attempts := max(r.MaxAttempts, 1)
	if !resendable(req) {
		attempts = 1
	}
	for attempt := 1; ; attempt++ {
		if attempt > 1 && req.GetBody != nil {
			body, err := req.GetBody()
			if err != nil {
				return nil, fmt.Errorf("rewind request body: %w", err)
			}
			req.Body = body
		}
		resp, err := r.Client.Do(req)
		if attempt == attempts || !retryable(resp, err) {
			return resp, err
		}
		wait := r.wait(attempt, resp)
		if deadline, ok := req.Context().Deadline(); ok && r.now().Add(wait).After(deadline) {
			return resp, err
		}
		if resp != nil {
			_, _ = io.Copy(io.Discard, resp.Body)
			_ = resp.Body.Close()
		}
		if err := r.Sleep(req.Context(), wait); err != nil {
			return nil, err
		}
	}
}

func resendable(req *http.Request) bool {
	if req.Body != nil && req.Body != http.NoBody && req.GetBody == nil {
		return false
	}
	if req.Method == http.MethodPost || req.Method == http.MethodPatch {
		return req.Header.Get("Idempotency-Key") != ""
	}
	return true
}

func retryable(resp *http.Response, err error) bool {
	if err != nil {
		return true
	}
	switch resp.StatusCode {
	case http.StatusTooManyRequests, http.StatusBadGateway, http.StatusServiceUnavailable, http.StatusGatewayTimeout:
		return true
	}
	return false
}

func (r *Retrier) wait(attempt int, resp *http.Response) time.Duration {
	if resp != nil {
		if v := resp.Header.Get("Retry-After"); v != "" {
			if secs, err := strconv.Atoi(v); err == nil && secs >= 0 {
				return time.Duration(secs) * time.Second
			}
			if t, err := http.ParseTime(v); err == nil {
				return max(t.Sub(r.now()), 0)
			}
		}
	}
	return r.Backoff(attempt)
}

func (r *Retrier) now() time.Time {
	if r.Now != nil {
		return r.Now()
	}
	return time.Now()
}
