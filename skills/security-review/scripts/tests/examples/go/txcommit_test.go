package secexamples

import (
	"context"
	"database/sql"
	"database/sql/driver"
	"errors"
	"io"
	"testing"
)

// The Gate B table used to list "Rollback missing when commit fails" as a leak. It is not:
// Tx.Commit releases the connection whether it succeeds or fails. The real leak is an early
// return between BeginTx and Commit. A minimal driver makes both observable through
// db.Stats().InUse without a database.

var errCommit = errors.New("commit failed: serialization failure")

type fakeDriver struct{}

type fakeConn struct{}

type fakeTx struct{}

func (fakeDriver) Open(string) (driver.Conn, error) { return fakeConn{}, nil }

func (fakeConn) Prepare(string) (driver.Stmt, error) { return nil, io.EOF }

func (fakeConn) Close() error { return nil }

func (fakeConn) Begin() (driver.Tx, error) { return fakeTx{}, nil }

func (fakeTx) Commit() error { return errCommit }

func (fakeTx) Rollback() error { return nil }

func init() { sql.Register("secexamples-fake", fakeDriver{}) }

func openFake(t *testing.T) *sql.DB {
	t.Helper()
	db, err := sql.Open("secexamples-fake", "")
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { db.Close() })
	return db
}

func TestFailedCommitReleasesConnection(t *testing.T) {
	db := openFake(t)
	tx, err := db.BeginTx(context.Background(), nil)
	if err != nil {
		t.Fatal(err)
	}
	if got := db.Stats().InUse; got != 1 {
		t.Fatalf("InUse after Begin = %d, want 1", got)
	}
	if err := tx.Commit(); !errors.Is(err, errCommit) {
		t.Fatalf("Commit err = %v, want %v", err, errCommit)
	}
	if got := db.Stats().InUse; got != 0 {
		t.Fatalf("InUse after a FAILED Commit = %d, want 0 — the connection was not released", got)
	}
	if err := tx.Rollback(); !errors.Is(err, sql.ErrTxDone) {
		t.Fatalf("Rollback after Commit = %v, want sql.ErrTxDone", err)
	}
}

func TestEarlyReturnWithoutRollbackHoldsConnection(t *testing.T) {
	db := openFake(t)
	if _, err := db.BeginTx(context.Background(), nil); err != nil { // and then return early
		t.Fatal(err)
	}
	if got := db.Stats().InUse; got != 1 {
		t.Fatalf("InUse after an abandoned tx = %d, want 1 (held until its context is cancelled)", got)
	}
}
