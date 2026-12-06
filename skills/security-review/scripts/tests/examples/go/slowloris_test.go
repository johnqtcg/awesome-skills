package secexamples

import (
	"errors"
	"net"
	"net/http"
	"os"
	"sync"
	"testing"
	"time"
)

// Pins the Input Validation key check: ReadHeaderTimeout (or ReadTimeout) is what ends a
// slowloris connection; WriteTimeout does not. gosec G112 accepts either of the first two
// (rules/slowloris.go). The server runs on a socket-pair listener — nothing is bound.

type pairListener struct {
	conns chan net.Conn
	done  chan struct{}
	once  sync.Once
}

func (l *pairListener) Accept() (net.Conn, error) {
	select {
	case c := <-l.conns:
		return c, nil
	case <-l.done:
		return nil, net.ErrClosed
	}
}

func (l *pairListener) Close() error {
	l.once.Do(func() { close(l.done) })
	return nil
}

func (*pairListener) Addr() net.Addr { return &net.UnixAddr{Name: "socketpair", Net: "unix"} }

// slowClientIsDropped sends a request whose header never ends and reports whether the
// server closed the connection within wait.
func slowClientIsDropped(t *testing.T, srv *http.Server, wait time.Duration) bool {
	t.Helper()
	l := &pairListener{conns: make(chan net.Conn, 1), done: make(chan struct{})}
	srv.Handler = http.HandlerFunc(func(http.ResponseWriter, *http.Request) {})
	go srv.Serve(l)
	t.Cleanup(func() { srv.Close() })

	client, server := connPair(t)
	l.conns <- server
	if _, err := client.Write([]byte("GET / HTTP/1.1\r\nHost: app.example\r\nX-Slow: a")); err != nil {
		t.Fatal(err)
	}
	client.SetReadDeadline(time.Now().Add(wait))
	_, err := client.Read(make([]byte, 512))
	return !errors.Is(err, os.ErrDeadlineExceeded) // EOF or a reply: the server gave up
}

func TestReadHeaderTimeoutDropsASlowlorisClient(t *testing.T) {
	const limit = 50 * time.Millisecond
	if !slowClientIsDropped(t, &http.Server{ReadHeaderTimeout: limit}, 5*time.Second) {
		t.Fatal("ReadHeaderTimeout did not end a connection whose header never completed")
	}
	if !slowClientIsDropped(t, &http.Server{ReadTimeout: limit}, 5*time.Second) {
		t.Fatal("ReadTimeout did not end a connection whose header never completed")
	}
	if slowClientIsDropped(t, &http.Server{WriteTimeout: limit}, 10*limit) {
		t.Fatal("WriteTimeout alone ended the slow connection; the reference says it does not")
	}
}
