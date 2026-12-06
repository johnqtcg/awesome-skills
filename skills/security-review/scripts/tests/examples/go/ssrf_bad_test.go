package secexamples

import (
	"context"
	"encoding/binary"
	"errors"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"sync"
	"testing"
)

// ---- BAD: no validation ------------------------------------------------------------------

type recordingTransport struct{ urls []string }

func (rt *recordingTransport) RoundTrip(r *http.Request) (*http.Response, error) {
	rt.urls = append(rt.urls, r.URL.String())
	return &http.Response{
		StatusCode: http.StatusOK, Header: http.Header{}, Request: r,
		Body: io.NopCloser(strings.NewReader("instance-id: i-0abc123")),
	}, nil
}

// TestUnvalidatedProxyFetchesInternalTargets: the BAD handler issues the request to the
// metadata address and hands the internal response to the caller. http.Get uses
// http.DefaultTransport, which the test swaps for a recorder, so nothing leaves the process.
func TestUnvalidatedProxyFetchesInternalTargets(t *testing.T) {
	rt := &recordingTransport{}
	orig := http.DefaultTransport
	http.DefaultTransport = rt
	t.Cleanup(func() { http.DefaultTransport = orig })

	const target = "http://169.254.169.254/latest/meta-data/instance-id"
	rec := httptest.NewRecorder()
	ProxyHandlerUnvalidated(rec, httptest.NewRequest(http.MethodGet, "/proxy?url="+url.QueryEscape(target), nil))

	if len(rt.urls) != 1 || rt.urls[0] != target {
		t.Fatalf("BAD: outbound requests = %v, want exactly [%s]", rt.urls, target)
	}
	if !strings.Contains(rec.Body.String(), "i-0abc123") {
		t.Fatalf("BAD: the internal response was not relayed to the caller: %q", rec.Body.String())
	}
}

// ---- ALSO BAD: check-then-resolve-again --------------------------------------------------

// fakeDNS answers A queries from a script, one answer per query (the last one repeats),
// and AAAA queries with no records. It speaks DNS over a net.Pipe, so the resolver never
// touches the network: net.Resolver.Dial hands it the pipe.
type fakeDNS struct {
	mu      sync.Mutex
	answers [][4]byte
	queries int
}

func (f *fakeDNS) dial(context.Context, string, string) (net.Conn, error) {
	client, server := net.Pipe()
	go f.serve(server)
	return client, nil
}

// serve handles DNS-over-stream framing (a two-byte length before each message): the Go
// resolver uses it for any conn that is not a net.PacketConn.
func (f *fakeDNS) serve(c net.Conn) {
	defer c.Close()
	for {
		var n [2]byte
		if _, err := io.ReadFull(c, n[:]); err != nil {
			return
		}
		msg := make([]byte, binary.BigEndian.Uint16(n[:]))
		if _, err := io.ReadFull(c, msg); err != nil {
			return
		}
		resp, err := f.respond(msg)
		if err != nil {
			return
		}
		if _, err := c.Write(append(binary.BigEndian.AppendUint16(nil, uint16(len(resp))), resp...)); err != nil {
			return
		}
	}
}

func (f *fakeDNS) respond(q []byte) ([]byte, error) {
	if len(q) < 12 {
		return nil, errors.New("short header")
	}
	i := 12
	for i < len(q) && q[i] != 0 { // skip the question name's labels
		i += int(q[i]) + 1
	}
	i++
	if i+4 > len(q) {
		return nil, errors.New("short question")
	}
	question, qtype := q[12:i+4], binary.BigEndian.Uint16(q[i:])
	// ID, flags (response, recursion desired+available, NOERROR), 1 question, 0 answers.
	resp := append([]byte{q[0], q[1], 0x81, 0x80, 0, 1, 0, 0, 0, 0, 0, 0}, question...)
	if qtype != 1 { // only A gets an answer
		return resp, nil
	}
	f.mu.Lock()
	a := f.answers[min(f.queries, len(f.answers)-1)]
	f.queries++
	f.mu.Unlock()
	resp[7] = 1 // one answer: name pointer to the question, A, IN, TTL 1, 4 bytes
	resp = append(resp, 0xc0, 0x0c, 0, 1, 0, 1, 0, 0, 0, 1, 0, 4)
	return append(resp, a[:]...), nil
}

func (f *fakeDNS) aQueries() int {
	f.mu.Lock()
	defer f.mu.Unlock()
	return f.queries
}

// useFakeDNS points net.DefaultResolver — which both LookupIPAddr and a zero net.Dialer
// use — at the script for the duration of the test.
func useFakeDNS(t *testing.T, answers ...[4]byte) *fakeDNS {
	t.Helper()
	f := &fakeDNS{answers: answers}
	orig := net.DefaultResolver
	net.DefaultResolver = &net.Resolver{PreferGo: true, Dial: f.dial}
	t.Cleanup(func() { net.DefaultResolver = orig })
	return f
}

// TestCheckThenDialByNameIsRebindable plays DNS rebinding against the ALSO BAD dialer: the
// first answer (seen by the check) is public, the second (used by the dial) is loopback.
// Port 1 has no listener; the error is expected, and it names the address that was dialed.
func TestCheckThenDialByNameIsRebindable(t *testing.T) {
	f := useFakeDNS(t, [4]byte{93, 184, 216, 34}, [4]byte{127, 0, 0, 1})
	conn, err := unsafeDialContext(context.Background(), "tcp", "rebind.example:1")
	if conn != nil {
		defer conn.Close()
	}
	if f.aQueries() < 2 {
		t.Skipf("the resolver asked the scripted DNS %d time(s); this environment resolves differently", f.aQueries())
	}
	if strings.Contains(errString(err), "blocked") {
		t.Fatalf("ALSO BAD: the check rejected the rebinding (%v); the reference says it cannot", err)
	}
	dialed := errString(err)
	if conn != nil {
		dialed = conn.RemoteAddr().String()
	}
	if !strings.Contains(dialed, "127.0.0.1") {
		t.Fatalf("ALSO BAD: expected the dial to reach the rebound loopback address, got conn=%v err=%v", conn, err)
	}
}

// TestCheckThenDialByNameBlocksAStableAnswer is the control: when DNS answers loopback both
// times, the same check does block. The bypass above is the second resolution, nothing else.
func TestCheckThenDialByNameBlocksAStableAnswer(t *testing.T) {
	f := useFakeDNS(t, [4]byte{127, 0, 0, 1})
	_, err := unsafeDialContext(context.Background(), "tcp", "rebind.example:1")
	if f.aQueries() == 0 {
		t.Skip("the scripted DNS was never asked; this environment resolves differently")
	}
	if !strings.Contains(errString(err), "blocked 127.0.0.1") {
		t.Fatalf("control: expected the check to block a loopback answer, got %v", err)
	}
}

func errString(err error) string {
	if err == nil {
		return ""
	}
	return err.Error()
}
