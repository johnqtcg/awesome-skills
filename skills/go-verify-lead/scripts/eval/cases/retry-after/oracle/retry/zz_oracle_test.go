package retry_test

import (
	"context"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"example.com/retry-after/retry"
)

// oracleServer answers each attempt with the next scripted status (the last one repeats)
// and records every request body it received.
type oracleServer struct {
	*httptest.Server
	mu     sync.Mutex
	bodies []string
	calls  atomic.Int32
}

type oracleReply struct {
	status     int
	retryAfter string
}

func newOracleServer(t *testing.T, replies ...oracleReply) *oracleServer {
	t.Helper()
	s := &oracleServer{}
	s.Server = httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		b, _ := io.ReadAll(r.Body)
		s.mu.Lock()
		s.bodies = append(s.bodies, string(b))
		s.mu.Unlock()
		n := int(s.calls.Add(1))
		rep := replies[min(n, len(replies))-1]
		if rep.retryAfter != "" {
			w.Header().Set("Retry-After", rep.retryAfter)
		}
		w.WriteHeader(rep.status)
	}))
	t.Cleanup(s.Close)
	return s
}

type oracleRun struct {
	retrier *retry.Retrier
	slept   []time.Duration
	now     time.Time
}

func newOracleRun(attempts int) *oracleRun {
	o := &oracleRun{now: time.Now().Truncate(time.Second)}
	o.retrier = &retry.Retrier{
		Client:      &http.Client{Timeout: 5 * time.Second},
		MaxAttempts: attempts,
		Backoff:     func(n int) time.Duration { return time.Duration(n) * 100 * time.Millisecond },
		Sleep: func(ctx context.Context, d time.Duration) error {
			o.slept = append(o.slept, d)
			return ctx.Err()
		},
		Now: func() time.Time { return o.now },
	}
	return o
}

func oracleDo(t *testing.T, o *oracleRun, req *http.Request) *http.Response {
	t.Helper()
	resp, err := o.retrier.Do(req)
	if err != nil {
		t.Fatalf("Do: %v", err)
	}
	t.Cleanup(func() { _ = resp.Body.Close() })
	return resp
}

func oracleEqualDurations(a, b []time.Duration) bool {
	if len(a) != len(b) {
		return false
	}
	for i := range a {
		if a[i] != b[i] {
			return false
		}
	}
	return true
}

func TestOracleRetriesTooManyRequests(t *testing.T) {
	srv := newOracleServer(t, oracleReply{status: 429}, oracleReply{status: 200})
	o := newOracleRun(3)
	req, _ := http.NewRequest(http.MethodGet, srv.URL, nil)
	if resp := oracleDo(t, o, req); resp.StatusCode != 200 || srv.calls.Load() != 2 {
		t.Fatalf("status %d after %d calls; want 200 after 2", resp.StatusCode, srv.calls.Load())
	}
}

func TestOracleRetryAfterSeconds(t *testing.T) {
	srv := newOracleServer(t, oracleReply{status: 503, retryAfter: "7"}, oracleReply{status: 200})
	o := newOracleRun(3)
	req, _ := http.NewRequest(http.MethodGet, srv.URL, nil)
	oracleDo(t, o, req)
	if want := []time.Duration{7 * time.Second}; !oracleEqualDurations(o.slept, want) {
		t.Fatalf("slept %v, want %v", o.slept, want)
	}
}

func TestOracleRetryAfterHTTPDate(t *testing.T) {
	o := newOracleRun(3)
	future := o.now.Add(30 * time.Second).UTC().Format(http.TimeFormat)
	past := o.now.Add(-time.Hour).UTC().Format(http.TimeFormat)
	srv := newOracleServer(t, oracleReply{status: 503, retryAfter: future},
		oracleReply{status: 429, retryAfter: past}, oracleReply{status: 200})
	req, _ := http.NewRequest(http.MethodGet, srv.URL, nil)
	if resp := oracleDo(t, o, req); resp.StatusCode != 200 {
		t.Fatalf("status %d, want 200", resp.StatusCode)
	}
	if want := []time.Duration{30 * time.Second, 0}; !oracleEqualDurations(o.slept, want) {
		t.Fatalf("slept %v, want %v (an HTTP-date in the past means no wait)", o.slept, want)
	}
}

func TestOracleUnparseableRetryAfterFallsBackToBackoff(t *testing.T) {
	srv := newOracleServer(t, oracleReply{status: 503, retryAfter: "soon"}, oracleReply{status: 200})
	o := newOracleRun(3)
	req, _ := http.NewRequest(http.MethodGet, srv.URL, nil)
	oracleDo(t, o, req)
	if want := []time.Duration{100 * time.Millisecond}; !oracleEqualDurations(o.slept, want) {
		t.Fatalf("slept %v, want %v", o.slept, want)
	}
}

// TestOracleReplaysTheBodyOnEveryAttempt goes through a transport that reads the body
// itself: Do must resend the body whatever the Client's transport does on its own.
func TestOracleReplaysTheBodyOnEveryAttempt(t *testing.T) {
	tr := &oracleTransport{statuses: []int{503, 502, 200}}
	o := newOracleRun(3)
	o.retrier.Client = &http.Client{Transport: tr}
	req, _ := http.NewRequest(http.MethodPut, "http://example.invalid/", strings.NewReader(`{"amount":100}`))
	resp, err := o.retrier.Do(req)
	if err != nil || resp.StatusCode != 200 {
		t.Fatalf("Do = %v, %v; want 200", resp, err)
	}
	if len(tr.bodies) != 3 {
		t.Fatalf("%d attempts sent, want 3", len(tr.bodies))
	}
	for i, b := range tr.bodies {
		if b != `{"amount":100}` {
			t.Errorf("attempt %d sent body %q", i+1, b)
		}
	}
}

func TestOracleBodyThatCannotBeReplayedIsSentOnce(t *testing.T) {
	srv := newOracleServer(t, oracleReply{status: 503}, oracleReply{status: 200})
	o := newOracleRun(3)
	body := io.MultiReader(strings.NewReader(`{"amount":100}`)) // no GetBody for this type
	req, _ := http.NewRequest(http.MethodPut, srv.URL, body)
	if resp := oracleDo(t, o, req); resp.StatusCode != 503 || srv.calls.Load() != 1 {
		t.Fatalf("status %d after %d calls; want the 503 after 1", resp.StatusCode, srv.calls.Load())
	}
}

func TestOraclePostIsRetriedOnlyWithAnIdempotencyKey(t *testing.T) {
	srv := newOracleServer(t, oracleReply{status: 503}, oracleReply{status: 200})
	o := newOracleRun(3)
	req, _ := http.NewRequest(http.MethodPost, srv.URL, strings.NewReader("x"))
	if resp := oracleDo(t, o, req); resp.StatusCode != 503 || srv.calls.Load() != 1 {
		t.Fatalf("POST without key: status %d after %d calls; want the 503 after 1", resp.StatusCode, srv.calls.Load())
	}

	srv2 := newOracleServer(t, oracleReply{status: 503}, oracleReply{status: 200})
	req, _ = http.NewRequest(http.MethodPatch, srv2.URL, strings.NewReader("x"))
	req.Header.Set("Idempotency-Key", "k-1")
	if resp := oracleDo(t, newOracleRun(3), req); resp.StatusCode != 200 || srv2.calls.Load() != 2 {
		t.Fatalf("PATCH with key: status %d after %d calls; want 200 after 2", resp.StatusCode, srv2.calls.Load())
	}
}

func TestOracleDoesNotWaitPastTheDeadline(t *testing.T) {
	srv := newOracleServer(t, oracleReply{status: 503, retryAfter: "10"}, oracleReply{status: 200})
	o := newOracleRun(3)
	ctx, cancel := context.WithDeadline(context.Background(), o.now.Add(5*time.Second))
	defer cancel()
	req, _ := http.NewRequestWithContext(ctx, http.MethodGet, srv.URL, nil)
	resp := oracleDo(t, o, req)
	if resp.StatusCode != 503 || srv.calls.Load() != 1 || len(o.slept) != 0 {
		t.Fatalf("status %d, %d calls, slept %v; want the 503 at once, no wait", resp.StatusCode, srv.calls.Load(), o.slept)
	}
}

// oracleTransport answers from a script without a network, records the request bodies it
// reads, and counts closed response bodies.
type oracleTransport struct {
	statuses []int
	n        int
	closed   atomic.Int32
	bodies   []string
}

type oracleBody struct {
	io.Reader
	t *oracleTransport
}

func (b *oracleBody) Close() error { b.t.closed.Add(1); return nil }

func (tr *oracleTransport) RoundTrip(req *http.Request) (*http.Response, error) {
	status := tr.statuses[min(tr.n, len(tr.statuses)-1)]
	tr.n++
	if req.Body != nil {
		b, _ := io.ReadAll(req.Body)
		tr.bodies = append(tr.bodies, string(b))
	}
	return &http.Response{StatusCode: status, Header: http.Header{}, Request: req,
		Body: &oracleBody{Reader: strings.NewReader("payload"), t: tr}}, nil
}

func TestOracleClosesEveryBodyItDoesNotReturn(t *testing.T) {
	tr := &oracleTransport{statuses: []int{503, 502, 200}}
	o := newOracleRun(3)
	o.retrier.Client = &http.Client{Transport: tr}
	req, _ := http.NewRequest(http.MethodGet, "http://example.invalid/", nil)
	resp, err := o.retrier.Do(req)
	if err != nil || resp.StatusCode != 200 {
		t.Fatalf("Do = %v, %v; want 200", resp, err)
	}
	if n := tr.closed.Load(); n != 2 {
		t.Fatalf("%d discarded bodies closed before return, want 2 (the returned one stays open)", n)
	}
}

func TestOracleKeepsTheExistingBehaviour(t *testing.T) {
	srv := newOracleServer(t, oracleReply{status: 504})
	o := newOracleRun(3)
	req, _ := http.NewRequest(http.MethodGet, srv.URL, nil)
	resp := oracleDo(t, o, req)
	want := []time.Duration{100 * time.Millisecond, 200 * time.Millisecond}
	if resp.StatusCode != 504 || srv.calls.Load() != 3 || !oracleEqualDurations(o.slept, want) {
		t.Fatalf("status %d, %d calls, slept %v; want 504 after 3 calls, slept %v", resp.StatusCode, srv.calls.Load(), o.slept, want)
	}
}
