// Package importer reads user records from CSV.
package importer

import (
	"errors"
	"fmt"
	"io"
)

// Record is one imported user.
type Record struct {
	Name  string
	Email string
	Age   int
}

// ErrMissingColumn is wrapped by the error Parse returns when the header lacks a column.
var ErrMissingColumn = errors.New("importer: missing column")

// RowError reports the first invalid record.
type RowError struct {
	Line  int    // the input line on which the record starts, counting from 1
	Field string // the offending column: "name", "email" or "age"; "" for a wrong number of fields
	Err   error
}

func (e *RowError) Error() string {
	return fmt.Sprintf("line %d: %s: %v", e.Line, e.Field, e.Err)
}

func (e *RowError) Unwrap() error { return e.Err }

// Parse reads records from CSV input.
//
// The first line is a header naming the columns name, email and age, in any order and any
// letter case, with surrounding spaces allowed; other columns are ignored. A missing column
// is reported as an error that wraps ErrMissingColumn and names the column. A UTF-8 byte
// order mark at the start of the input is ignored.
//
// Every following line is a record. Fields are trimmed of surrounding spaces, and quoted
// fields may contain commas, doubled quotes and line breaks. Blank lines are skipped. name
// must be non-empty; email must contain exactly one @ with text on both sides; age must be
// an integer from 0 to 150. A record with a different number of fields than the header is
// invalid too.
//
// Parse stops at the first invalid record and returns a *RowError for it.
func Parse(r io.Reader) ([]Record, error) {
	return nil, errors.New("importer: not implemented")
}
