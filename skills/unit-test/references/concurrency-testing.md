# Concurrency Testing — Deterministic Control Techniques

> Referenced from [SKILL.md](../SKILL.md). Covers reliable synchronization, race detection, panic recovery, `t.Parallel()` safety, and time-dependent code (timeouts, retries, tickers).

## Channel Barrier Synchronization

Replace `time.Sleep` with channel-based barriers for deterministic test control.

### Pattern: Gate all goroutines to start simultaneously

```go
func TestConcurrent_ChannelBarrier(t *testing.T) {
	const workers = 5
	gate := make(chan struct{})
	var mu sync.Mutex
	var results []string
	var wg sync.WaitGroup
	wg.Add(workers)

	for i := 0; i < workers; i++ {
		go func(id int) { // id passed explicitly — safe on all Go versions
			defer wg.Done()
			<-gate // all goroutines block here until gate closes
			mu.Lock()
			results = append(results, fmt.Sprintf("worker-%d", id))
			mu.Unlock()
		}(i)
	}

	close(gate) // release all at once — maximizes contention
	wg.Wait()   // REQUIRED: without this the test returns before the workers
	            // finish — results is read half-filled and the goroutines leak

	mu.Lock()
	defer mu.Unlock()
	if len(results) != workers {
		t.Fatalf("got %d results, want %d", len(results), workers)
	}
}
```

### Pattern: Step-by-step orchestration with buffered channels

```go
func TestSequencedOperations(t *testing.T) {
	step1Done := make(chan struct{}, 1)
	step2Done := make(chan struct{}, 1)

	svc := NewPipeline(fakeDeps)

	go func() {
		svc.Stage1(ctx)
		step1Done <- struct{}{}
	}()

	<-step1Done // wait for stage 1 to complete

	go func() {
		svc.Stage2(ctx)
		step2Done <- struct{}{}
	}()

	<-step2Done
	// Now assert final state
	assert.Equal(t, "complete", svc.Status())
}
```

---

## `-race` Detection in Practice

### How to run

```bash
# Single test
go test -run TestConcurrent -v -race ./pkg/...

# Full package
go test -race ./pkg/...

# With coverage
go test -race -coverprofile=coverage.out -covermode=atomic ./pkg/...
```

### How to trigger a race

Design tests that exercise shared state from multiple goroutines concurrently:

```go
func TestCounter_RaceDetection(t *testing.T) {
	counter := NewCounter() // not goroutine-safe? -race will catch it

	var wg sync.WaitGroup
	for i := 0; i < 100; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			counter.Increment()
		}()
	}
	wg.Wait()

	assert.Equal(t, 100, counter.Value())
}
```

### Reading race detector output

```
WARNING: DATA RACE
Write at 0x00c0000b4010 by goroutine 8:
  pkg.(*Counter).Increment()
      /path/counter.go:15 +0x3a

Previous read at 0x00c0000b4010 by goroutine 7:
  pkg.(*Counter).Value()
      /path/counter.go:19 +0x2e
```

Key fields:
- **Write at / Read at**: the conflicting memory accesses
- **by goroutine N**: which goroutines are involved
- **file:line**: exact source location of each access

Fix: add `sync.Mutex`, use `sync/atomic`, or redesign to avoid shared mutable state.

---

## Panic Recovery Testing

When target code has `defer func() { if r := recover(); r != nil { ... } }()`, test that:
1. The panic is recovered (test does not crash)
2. A proper error is returned
3. No partial state is leaked

```go
func TestSafeExecute_PanicRecovery(t *testing.T) {
	tests := []struct {
		name      string
		action    func() error
		wantErr   string
	}{
		{
			name: "nil pointer panic is recovered",
			action: func() error {
				var p *int
				_ = *p // panic: nil pointer dereference
				return nil
			},
			wantErr: "panic recovered",
		},
		{
			name: "string panic is recovered",
			action: func() error {
				panic("something went wrong")
			},
			wantErr: "something went wrong",
		},
	}

	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			err := SafeExecute(tt.action)
			require.Error(t, err)
			assert.Contains(t, err.Error(), tt.wantErr)
		})
	}
}
```

---

## Error Fan-In Verification

When using `errgroup` or manual goroutine error collection, verify that any single failure fails the whole operation.

```go
func TestProcessAll_ErrorFanIn(t *testing.T) {
	tests := []struct {
		name     string
		errors   map[string]error
		wantErr  bool
		wantMsg  string
	}{
		{
			name:    "all succeed",
			errors:  map[string]error{"a": nil, "b": nil, "c": nil},
			wantErr: false,
		},
		{
			name:    "middle task fails",
			errors:  map[string]error{"a": nil, "b": errors.New("b-failed"), "c": nil},
			wantErr: true,
			wantMsg: "b-failed",
		},
		{
			name:    "first task fails",
			errors:  map[string]error{"a": errors.New("a-failed"), "b": nil, "c": nil},
			wantErr: true,
			wantMsg: "a-failed",
		},
	}

	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			fake := &fakeProcessor{errors: tt.errors}
			svc := NewBatchProcessor(fake)

			err := svc.ProcessAll(ctx, []string{"a", "b", "c"})

			if tt.wantErr {
				require.Error(t, err)
				assert.Contains(t, err.Error(), tt.wantMsg)
			} else {
				require.NoError(t, err)
			}
		})
	}
}
```

---

## `t.Parallel()` Safety Rules

### When to use `t.Parallel()`

- Subtests are fully independent (no shared mutable state)
- Each subtest uses its own fake/stub instances
- No shared temp directories, files, or process-wide resources
- Test does not modify global variables or environment

### When NOT to use `t.Parallel()`

- Subtests share a mutable fake (e.g., same `fakeRepo` instance with recorded calls)
- Tests use `t.Setenv` or `t.Chdir` — they **panic** under `t.Parallel()` on **every** Go version (both mutate process-wide state; there is no release where this became safe). Inject config explicitly instead.
- Tests modify package-level variables
- Tests use shared temp directories without isolation
- Tests depend on execution order (they shouldn't, but if they do, fix the design first)

### Safe pattern

```go
func TestUserService(t *testing.T) {
	tests := []struct {
		name string
		// ... fields
	}{
		// ... cases
	}

	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			t.Parallel() // Go 1.22+ scopes tt per iteration. On Go <1.22 add `tt := tt` before t.Run, else all subtests race on the last case.

			// Create fresh fake per subtest
			fake := &fakeRepo{user: tt.inputUser}
			svc := NewUserService(fake)

			got, err := svc.GetUser(ctx, tt.inputID)
			// ... assertions
		})
	}
}
```

---

## Deterministic Ordering with Channel Sequencing

When you need to verify behavior that depends on completion order, use channel handoffs — never `time.Sleep`:

```go
func TestOrderedCompletion(t *testing.T) {
	var order []string
	var mu sync.Mutex

	var wg sync.WaitGroup
	wg.Add(3)

	step1 := make(chan struct{})
	step2 := make(chan struct{})
	step3 := make(chan struct{})
	done1 := make(chan struct{})
	done2 := make(chan struct{})

	go func() {
		defer wg.Done()
		<-step1
		mu.Lock()
		order = append(order, "first")
		mu.Unlock()
		close(done1)
	}()

	go func() {
		defer wg.Done()
		<-step2
		mu.Lock()
		order = append(order, "second")
		mu.Unlock()
		close(done2)
	}()

	go func() {
		defer wg.Done()
		<-step3
		mu.Lock()
		order = append(order, "third")
		mu.Unlock()
	}()

	// Sequenced release: each stage waits for the previous to complete
	close(step1)
	<-done1
	close(step2)
	<-done2
	close(step3)

	wg.Wait()
	assert.Equal(t, []string{"first", "second", "third"}, order)
}
```

Key principle: use `close(done)` + `<-done` handoffs to enforce ordering deterministically. Never use `time.Sleep` for synchronization — it introduces flakiness and race conditions.

## Time-Dependent Code (timeouts, retries, tickers)

A timeout, a backoff, or a ticker cannot be tested with real waiting: a real 5-second deadline makes the suite slow, and a shortened one (`10*time.Millisecond`) plus a wall-clock bound turns into a flaky test on a loaded CI runner. Control the clock instead.

**Go 1.25+: `testing/synctest`.** Inside `synctest.Test` the `time` package runs on a fake clock that starts at 2000-01-01 UTC and advances only when every goroutine in the bubble is durably blocked — so a one-hour wait returns at once, and `time.Since` is exact. Measured on Go 1.26.1: the cases below run in 0.00s under `-race`.

<!-- example: synctest/fetch.go -->
```go
package fetch

import (
	"context"
	"time"
)

// Fetch gives fetch at most d before giving up with context.DeadlineExceeded.
func Fetch(ctx context.Context, d time.Duration, fetch func(context.Context) (string, error)) (string, error) {
	ctx, cancel := context.WithTimeout(ctx, d)
	defer cancel()
	return fetch(ctx)
}
```

<!-- example: synctest/fetch_test.go -->
```go
package fetch

import (
	"context"
	"errors"
	"testing"
	"testing/synctest"
	"time"
)

func TestFetch(t *testing.T) {
	tests := []struct {
		name    string
		latency time.Duration // how long the fake upstream takes
		wantErr error
	}{
		{name: "answers before the deadline", latency: 4 * time.Second},
		// Defect hypothesis: the deadline is never applied (WithCancel instead of WithTimeout).
		{name: "killer: slow upstream is cut off at the deadline", latency: time.Hour, wantErr: context.DeadlineExceeded},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			synctest.Test(t, func(t *testing.T) { // one bubble per subtest: t.Run is not allowed inside
				start := time.Now()
				_, err := Fetch(t.Context(), 5*time.Second, func(ctx context.Context) (string, error) {
					select {
					case <-time.After(tt.latency):
						return "ok", nil
					case <-ctx.Done():
						return "", ctx.Err()
					}
				})
				if !errors.Is(err, tt.wantErr) {
					t.Fatalf("err = %v, want %v", err, tt.wantErr)
				}
				want := min(tt.latency, 5*time.Second)
				if got := time.Since(start); got != want { // exact: no wall-clock jitter in a bubble
					t.Errorf("returned after %v, want %v", got, want)
				}
			})
		})
	}
}
```

With the killer's defect injected (`context.WithCancel(ctx)` in place of `context.WithTimeout(ctx, d)`) the killer subtest fails in 0.00s with `err = <nil>, want context deadline exceeded`. If the fake upstream waits only on `ctx.Done()`, the same defect leaves nothing that can ever wake it, and `synctest.Test` fails with `deadlock: all goroutines in bubble are blocked` instead of hanging the suite.

Rules for the bubble (from `go doc testing/synctest`):

- **One bubble per subtest.** `T.Run`, `T.Parallel` and `T.Deadline` must not be called inside `synctest.Test`, so put `synctest.Test` inside each `t.Run`, not the loop inside the bubble.
- **Use `t.Context()` there** (Go 1.24+): its `Done` channel belongs to the bubble.
- **Keep I/O and mutex waits out of it.** Time advances only when every goroutine is *durably* blocked — on a bubble channel, a `select` over bubble channels, `time.Sleep`, `sync.Cond.Wait`, or a bubble `WaitGroup`. Blocking on a `sync.Mutex`, on network I/O, or in a system call does not count, so fake the dependency instead of dialling it.
- **Go 1.24 had only an experiment** (`GOEXPERIMENT=synctest`, `synctest.Run` without the `*testing.T` argument). Do not write that form for a 1.24 module unless the build already sets the experiment.

**Before Go 1.25: inject the wait.** Give the code a field or parameter for the timer call (`time.After` in production) and replace it in the test, so the test observes the requested waits instead of sleeping through them.

<!-- example: injected/retry.go -->
```go
package retry

import (
	"context"
	"time"
)

// Retrier retries op with exponential backoff. After is time.After in production;
// a test replaces it to observe the requested waits without sleeping.
type Retrier struct {
	After func(time.Duration) <-chan time.Time
}

func (r Retrier) Do(ctx context.Context, attempts int, base time.Duration, op func() error) error {
	var err error
	for i := 0; i < attempts; i++ {
		if err = op(); err == nil {
			return nil
		}
		if i == attempts-1 {
			break
		}
		select {
		case <-r.After(base << i):
		case <-ctx.Done():
			return ctx.Err()
		}
	}
	return err
}
```

<!-- example: injected/retry_test.go -->
```go
package retry

import (
	"context"
	"errors"
	"slices" // Go 1.21+
	"testing"
	"time"
)

func TestRetrierBackoff(t *testing.T) {
	var waits []time.Duration
	r := Retrier{After: func(d time.Duration) <-chan time.Time {
		waits = append(waits, d) // record the wait instead of sleeping
		ch := make(chan time.Time, 1)
		ch <- time.Time{}
		return ch
	}}
	err := r.Do(context.Background(), 3, time.Second, func() error { return errors.New("down") })
	if err == nil {
		t.Fatal("want the last error after 3 attempts")
	}
	// Defect hypothesis: the backoff does not grow (base instead of base << i).
	if want := []time.Duration{time.Second, 2 * time.Second}; !slices.Equal(waits, want) {
		t.Errorf("waits = %v, want %v", waits, want)
	}
}
```

With `base << i` mutated to `base`, this fails with `waits = [1s 1s], want [1s 2s]`. The same seam works for `time.Now` (a `Now func() time.Time` field) and for tickers (inject the channel).

Never assert on real elapsed time (`elapsed < 50*time.Millisecond`): it measures the machine, not the code.