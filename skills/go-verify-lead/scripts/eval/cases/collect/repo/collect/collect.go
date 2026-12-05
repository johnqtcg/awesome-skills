// Package collect runs a function over a slice concurrently.
package collect

import (
	"context"
	"errors"
)

// ErrInvalidLimit is returned for a concurrency limit below 1.
var ErrInvalidLimit = errors.New("collect: limit must be >= 1")

// Collect calls fn once for each item, with at most limit calls running at a time, and
// returns the results in the order of items.
//
// If a call returns an error, Collect cancels the context passed to the other calls,
// starts no further calls, waits for the calls already running to return, and returns
// that first error with a nil slice. If ctx is cancelled, Collect stops the same way and
// returns ctx.Err(). Collect never returns while a call it started is still running.
func Collect[T, R any](ctx context.Context, items []T, limit int, fn func(context.Context, T) (R, error)) ([]R, error) {
	return nil, errors.New("collect: not implemented")
}
