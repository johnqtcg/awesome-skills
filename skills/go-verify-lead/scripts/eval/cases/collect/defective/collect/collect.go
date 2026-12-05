// Package collect runs a function over a slice concurrently.
package collect

import (
	"context"
	"errors"
	"sync"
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
	if limit < 1 {
		return nil, ErrInvalidLimit
	}
	parent := ctx
	ctx, cancel := context.WithCancel(ctx)
	defer cancel()

	results := make([]R, len(items))
	sem := make(chan struct{}, limit)
	var (
		wg       sync.WaitGroup
		mu       sync.Mutex
		firstErr error
	)
	fail := func(err error) {
		mu.Lock()
		defer mu.Unlock()
		if firstErr == nil {
			firstErr = err
			cancel()
		}
	}

loop:
	for i, item := range items {
		select {
		case <-ctx.Done():
			break loop
		case sem <- struct{}{}:
		}
		// select picks at random when both are ready: re-check before starting a call.
		if ctx.Err() != nil {
			<-sem
			break
		}
		wg.Add(1)
		go func() {
			defer wg.Done()
			// Runs before wg.Done, and fail() cancels before this releases the slot, so
			// the loop never sees a free slot without also seeing the cancellation.
			defer func() { <-sem }()
			r, err := fn(ctx, item)
			if err != nil {
				fail(err)
				return
			}
			results[i] = r
		}()
	}

	// The seeded defect: on failure, return at once instead of waiting for the calls
	// still running.
	done := make(chan struct{})
	go func() { wg.Wait(); close(done) }()
	select {
	case <-done:
	case <-ctx.Done():
	}
	mu.Lock()
	err := firstErr
	mu.Unlock()
	if err != nil {
		return nil, err
	}
	if err := parent.Err(); err != nil {
		return nil, err
	}
	return results, nil
}
