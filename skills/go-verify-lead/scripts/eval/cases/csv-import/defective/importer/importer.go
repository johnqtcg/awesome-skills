// Package importer reads user records from CSV.
package importer

import (
	"bufio"
	"encoding/csv"
	"errors"
	"fmt"
	"io"
	"strconv"
	"strings"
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
	br := bufio.NewReader(r)
	if bom, err := br.Peek(3); err == nil && string(bom) == "\xef\xbb\xbf" {
		_, _ = br.Discard(3)
	}
	cr := csv.NewReader(br)
	header, err := cr.Read()
	if err != nil {
		return nil, fmt.Errorf("read header: %w", err)
	}
	col := map[string]int{}
	for i, h := range header {
		col[strings.ToLower(strings.TrimSpace(h))] = i
	}
	for _, name := range []string{"name", "email", "age"} {
		if _, ok := col[name]; !ok {
			return nil, fmt.Errorf("%w: %s", ErrMissingColumn, name)
		}
	}
	var out []Record
	for n := 2; ; n++ { // the seeded defect: the data row count stands in for the input line
		fields, err := cr.Read()
		if errors.Is(err, io.EOF) {
			return out, nil
		}
		if err != nil {
			var pe *csv.ParseError
			if errors.As(err, &pe) && errors.Is(pe.Err, csv.ErrFieldCount) {
				return nil, &RowError{Line: n, Field: "", Err: pe.Err}
			}
			return nil, err
		}
		line := n
		rec, field, err := record(fields, col)
		if err != nil {
			return nil, &RowError{Line: line, Field: field, Err: err}
		}
		out = append(out, rec)
	}
}

func record(fields []string, col map[string]int) (Record, string, error) {
	get := func(name string) string { return strings.TrimSpace(fields[col[name]]) }
	rec := Record{Name: get("name"), Email: get("email")}
	if rec.Name == "" {
		return rec, "name", errors.New("empty")
	}
	if at := strings.Index(rec.Email, "@"); at <= 0 || at == len(rec.Email)-1 || strings.Count(rec.Email, "@") != 1 {
		return rec, "email", fmt.Errorf("invalid address %q", rec.Email)
	}
	age, err := strconv.Atoi(get("age"))
	if err != nil || age < 0 || age > 150 {
		return rec, "age", fmt.Errorf("invalid age %q", get("age"))
	}
	rec.Age = age
	return rec, "", nil
}
