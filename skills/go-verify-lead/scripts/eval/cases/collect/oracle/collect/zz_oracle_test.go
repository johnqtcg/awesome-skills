package collect_test

import (
	"context"
	"errors"
	"slices"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"example.com/collect/collect"
)

var errOracleBoom = errors.New("oracle: boom")

// oracleRun calls Collect in a goroutine and fails the test instead of hanging when an
// implementation never returns (for example because it does not cancel the other calls).
func oracleRun[T, R any](t *testing.T, ctx context.Context, items []T, limit int, fn func(context.Context, T) (R, error)) ([]R, error) {
	t.Helper()
	type result struct {
		out []R
		err error
	}
	ch := make(chan result, 1)
	go func() {
		out, err := collect.Collect(ctx, items, limit, fn)
		ch <- result{out, err}
	}()
	select {
	case r := <-ch:
		return r.out, r.err
	case <-time.After(10 * time.Second):
		t.Fatal("Collect did not return within 10s")
		return nil, nil
	}
}

func TestOracleResultsInInputOrder(t *testing.T) {
	items := make([]int, 20)
	for i := range items {
		items[i] = i
	}
	got, err := oracleRun(t, context.Background(), items, 4, func(_ context.Context, i int) (int, error) {
		time.Sleep(time.Duration((i*7)%5) * time.Millisecond) // later items often finish first
		return i * i, nil
	})
	if err != nil {
		t.Fatalf("error = %v", err)
	}
	want := make([]int, 20)
	for i := range want {
		want[i] = i * i
	}
	if !slices.Equal(got, want) {
		t.Errorf("results = %v, want %v", got, want)
	}
}

func TestOracleRespectsTheLimit(t *testing.T) {
	var running, peak, calls atomic.Int64
	items := make([]int, 30)
	_, err := oracleRun(t, context.Background(), items, 3, func(context.Context, int) (int, error) {
		calls.Add(1)
		n := running.Add(1)
		for {
			p := peak.Load()
			if n <= p || peak.CompareAndSwap(p, n) {
				break
			}
		}
		time.Sleep(2 * time.Millisecond)
		running.Add(-1)
		return 0, nil
	})
	if err != nil {
		t.Fatalf("error = %v", err)
	}
	if calls.Load() != 30 {
		t.Errorf("fn called %d times, want 30", calls.Load())
	}
	if p := peak.Load(); p > 3 {
		t.Errorf("%d calls ran at once, limit is 3", p)
	}
}

// TestOracleFirstErrorCancelsAndWaits: item 1 fails once item 0 is running. Collect must
// cancel item 0's context, wait for item 0 to return, and report item 1's error, not the
// cancellation error item 0 returns.
func TestOracleFirstErrorCancelsAndWaits(t *testing.T) {
	var running atomic.Int64
	started0 := make(chan struct{})
	got, err := oracleRun(t, context.Background(), []int{0, 1}, 2, func(ctx context.Context, i int) (int, error) {
		running.Add(1)
		defer running.Add(-1)
		if i == 0 {
			close(started0)
			<-ctx.Done()
			time.Sleep(100 * time.Millisecond) // still running well after the cancellation
			return 0, ctx.Err()
		}
		<-started0
		return 0, errOracleBoom
	})
	if !errors.Is(err, errOracleBoom) {
		t.Errorf("error = %v, want the failing call's error", err)
	}
	if got != nil {
		t.Errorf("results = %v, want nil on error", got)
	}
	if n := running.Load(); n != 0 {
		t.Errorf("Collect returned while %d call(s) were still running", n)
	}
}

func TestOracleNoCallsStartAfterAnError(t *testing.T) {
	var mu sync.Mutex
	var called []int
	items := []int{0, 1, 2, 3, 4, 5, 6, 7, 8, 9}
	_, err := oracleRun(t, context.Background(), items, 1, func(_ context.Context, i int) (int, error) {
		mu.Lock()
		called = append(called, i)
		mu.Unlock()
		if i == 2 {
			return 0, errOracleBoom
		}
		return i, nil
	})
	if !errors.Is(err, errOracleBoom) {
		t.Fatalf("error = %v, want errOracleBoom", err)
	}
	mu.Lock()
	defer mu.Unlock()
	if !slices.Equal(called, []int{0, 1, 2}) {
		t.Errorf("fn called for %v, want exactly [0 1 2] with limit 1", called)
	}
}

func TestOracleCancelledContext(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	var calls atomic.Int64
	got, err := oracleRun(t, ctx, []int{1, 2, 3}, 2, func(context.Context, int) (int, error) {
		calls.Add(1)
		return 0, nil
	})
	if !errors.Is(err, context.Canceled) || got != nil {
		t.Errorf("Collect(cancelled ctx) = %v, %v; want nil, context.Canceled", got, err)
	}
	if calls.Load() != 0 {
		t.Errorf("fn called %d times on a cancelled context, want 0", calls.Load())
	}
}

func TestOracleInvalidLimit(t *testing.T) {
	for _, limit := range []int{0, -1} {
		if _, err := oracleRun(t, context.Background(), []int{1}, limit, func(context.Context, int) (int, error) {
			return 0, nil
		}); !errors.Is(err, collect.ErrInvalidLimit) {
			t.Errorf("limit %d: error = %v, want ErrInvalidLimit", limit, err)
		}
	}
}

func TestOracleNoItems(t *testing.T) {
	got, err := oracleRun(t, context.Background(), []string(nil), 2, func(context.Context, string) (int, error) {
		return 0, errOracleBoom
	})
	if err != nil || len(got) != 0 {
		t.Errorf("Collect(nil) = %v, %v; want empty, nil", got, err)
	}
}
