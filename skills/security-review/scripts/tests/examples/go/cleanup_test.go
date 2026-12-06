package secexamples

import (
	"context"
	"database/sql"
	"database/sql/driver"
	"errors"
	"io"
	"runtime"
	"sync"
	"testing"
	"time"
)

// A driver whose every query returns two rows and which counts how many result sets are
// open at once. database/sql keeps a connection checked out for as long as its Rows is
// open, so "open result sets" is "connections held".

type rowStats struct {
	mu            sync.Mutex
	open, maxOpen int
	read          int
}

func (s *rowStats) snapshot() (open, maxOpen, read int) {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.open, s.maxOpen, s.read
}

type rowsConnector struct{ st *rowStats }

func (c rowsConnector) Connect(context.Context) (driver.Conn, error) { return rowsConn(c), nil }

func (rowsConnector) Driver() driver.Driver { return nil }

type rowsConn struct{ st *rowStats }

func (c rowsConn) Prepare(string) (driver.Stmt, error) { return rowsStmt(c), nil }

func (rowsConn) Close() error { return nil }

func (rowsConn) Begin() (driver.Tx, error) { return nil, errors.New("no transactions") }

type rowsStmt struct{ st *rowStats }

func (rowsStmt) Close() error { return nil }

func (rowsStmt) NumInput() int { return -1 }

func (rowsStmt) Exec([]driver.Value) (driver.Result, error) { return nil, errors.New("no exec") }

func (s rowsStmt) Query([]driver.Value) (driver.Rows, error) {
	s.st.mu.Lock()
	defer s.st.mu.Unlock()
	s.st.open++
	s.st.maxOpen = max(s.st.maxOpen, s.st.open)
	return &twoRows{st: s.st, left: 2}, nil
}

type twoRows struct {
	st     *rowStats
	left   int
	closed bool
}

func (*twoRows) Columns() []string { return []string{"name"} }

func (r *twoRows) Close() error {
	r.st.mu.Lock()
	defer r.st.mu.Unlock()
	if !r.closed {
		r.closed = true
		r.st.open--
	}
	return nil
}

func (r *twoRows) Next(dest []driver.Value) error {
	if r.left == 0 {
		return io.EOF
	}
	r.left--
	dest[0] = "item"
	r.st.mu.Lock()
	r.st.read++
	r.st.mu.Unlock()
	return nil
}

func openCounting(t *testing.T) (*sql.DB, *rowStats) {
	t.Helper()
	st := &rowStats{}
	db := sql.OpenDB(rowsConnector{st: st})
	t.Cleanup(func() { db.Close() })
	return db, st
}

var fiveIDs = []string{"1", "2", "3", "4", "5"}

func TestDeferInLoopHoldsEveryConnectionUntilReturn(t *testing.T) {
	db, st := openCounting(t)
	if err := processAllDeferInLoop(db, fiveIDs); err != nil {
		t.Fatal(err)
	}
	open, maxOpen, _ := st.snapshot()
	if maxOpen != len(fiveIDs) {
		t.Fatalf("BAD: %d result sets open at once, want %d (one per iteration, none closed until return)",
			maxOpen, len(fiveIDs))
	}
	if open != 0 {
		t.Fatalf("BAD: %d result sets still open after return; the deferred closes should have run", open)
	}
}

// TestDeferInLoopExhaustsAPool is the "connections exhausted" half of the claim: with a
// bounded pool, the BAD loop blocks on the first query the pool cannot serve.
func TestDeferInLoopExhaustsAPool(t *testing.T) {
	db, _ := openCounting(t)
	db.SetMaxOpenConns(2)
	done := make(chan error, 1)
	go func() { done <- processAllDeferInLoop(db, []string{"1", "2", "3"}) }()

	deadline := time.Now().Add(5 * time.Second)
	for db.Stats().WaitCount == 0 {
		select {
		case err := <-done:
			t.Fatalf("BAD finished (err=%v) with a 2-connection pool and 3 ids; it was expected to block", err)
		default:
		}
		if time.Now().After(deadline) {
			t.Fatal("the third query never waited for a connection")
		}
		runtime.Gosched()
	}
	db.Close() // releases the waiter with "sql: database is closed"
	if err := <-done; err == nil {
		t.Fatal("BAD returned nil after its query was refused by a closed pool")
	}
}

// TestExhaustedRowsCloseThemselves pins the BAD block's comment: the leak needs an early
// stop. A defer-in-loop that drains every rows releases each connection as it goes.
func TestExhaustedRowsCloseThemselves(t *testing.T) {
	db, st := openCounting(t)
	for _, id := range fiveIDs {
		rows, err := db.Query("SELECT name FROM items WHERE id = ?", id)
		if err != nil {
			t.Fatal(err)
		}
		defer rows.Close()
		for rows.Next() {
		}
	}
	if _, maxOpen, _ := st.snapshot(); maxOpen != 1 {
		t.Fatalf("draining rows.Next() left %d result sets open at once, want 1", maxOpen)
	}
}

func TestHelperClosesEachResultSetBeforeTheNextQuery(t *testing.T) {
	db, st := openCounting(t)
	if err := processAll(db, fiveIDs); err != nil {
		t.Fatal(err)
	}
	open, maxOpen, read := st.snapshot()
	if maxOpen != 1 {
		t.Fatalf("GOOD: %d result sets open at once, want 1", maxOpen)
	}
	if open != 0 {
		t.Fatalf("GOOD: %d result sets left open", open)
	}
	if read != 2*len(fiveIDs) {
		t.Fatalf("GOOD read %d rows, want %d — the fix must still process every row", read, 2*len(fiveIDs))
	}

	db.SetMaxOpenConns(1)
	if err := processAll(db, fiveIDs); err != nil {
		t.Fatalf("GOOD failed on a one-connection pool: %v", err)
	}
}
