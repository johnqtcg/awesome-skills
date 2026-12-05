package importer

import (
	"errors"
	"testing"
)

func TestRowErrorFormatsAndUnwraps(t *testing.T) {
	inner := errors.New("not a number")
	err := error(&RowError{Line: 4, Field: "age", Err: inner})
	if err.Error() != "line 4: age: not a number" {
		t.Errorf("Error() = %q", err.Error())
	}
	if !errors.Is(err, inner) {
		t.Error("RowError does not unwrap to its cause")
	}
}
