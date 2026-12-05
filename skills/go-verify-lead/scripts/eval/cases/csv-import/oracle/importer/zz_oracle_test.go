package importer_test

import (
	"errors"
	"slices"
	"strings"
	"testing"

	"example.com/csv-import/importer"
)

func oracleParse(t *testing.T, in string) []importer.Record {
	t.Helper()
	got, err := importer.Parse(strings.NewReader(in))
	if err != nil {
		t.Fatalf("Parse: %v", err)
	}
	return got
}

func oracleRowError(t *testing.T, in string) *importer.RowError {
	t.Helper()
	_, err := importer.Parse(strings.NewReader(in))
	var re *importer.RowError
	if !errors.As(err, &re) {
		t.Fatalf("Parse error = %v, want a *RowError", err)
	}
	return re
}

func TestOracleBasicRecords(t *testing.T) {
	got := oracleParse(t, "name,email,age\nAlice,alice@example.com,30\nBob,bob@example.com,0\n")
	want := []importer.Record{{"Alice", "alice@example.com", 30}, {"Bob", "bob@example.com", 0}}
	if !slices.Equal(got, want) {
		t.Fatalf("got %v, want %v", got, want)
	}
}

func TestOracleHeaderOrderCaseSpacesAndExtraColumns(t *testing.T) {
	got := oracleParse(t, " AGE ,Team, Email,NAME\n41,red,carol@example.com,Carol\n")
	if want := []importer.Record{{"Carol", "carol@example.com", 41}}; !slices.Equal(got, want) {
		t.Fatalf("got %v, want %v", got, want)
	}
}

func TestOracleByteOrderMark(t *testing.T) {
	got := oracleParse(t, "\ufeffname,email,age\nDan,dan@example.com,22\n")
	if want := []importer.Record{{"Dan", "dan@example.com", 22}}; !slices.Equal(got, want) {
		t.Fatalf("got %v, want %v", got, want)
	}
}

func TestOracleTrimsAndQuotes(t *testing.T) {
	got := oracleParse(t, "name,email,age\n  Eve  , eve@example.com ,  33 \n\"Frank, Jr.\",frank@example.com,50\n\"Gina \"\"G\"\"\nSmith\",gina@example.com,61\n")
	want := []importer.Record{
		{"Eve", "eve@example.com", 33},
		{"Frank, Jr.", "frank@example.com", 50},
		{"Gina \"G\"\nSmith", "gina@example.com", 61},
	}
	if !slices.Equal(got, want) {
		t.Fatalf("got %q, want %q", got, want)
	}
}

func TestOracleBlankLinesAreSkipped(t *testing.T) {
	got := oracleParse(t, "name,email,age\n\nHal,hal@example.com,40\n\n\nIvy,ivy@example.com,41\n\n")
	if len(got) != 2 {
		t.Fatalf("got %d records, want 2: %v", len(got), got)
	}
}

func TestOracleMissingColumn(t *testing.T) {
	_, err := importer.Parse(strings.NewReader("name,age\nJo,20\n"))
	if !errors.Is(err, importer.ErrMissingColumn) || !strings.Contains(err.Error(), "email") {
		t.Fatalf("error = %v, want ErrMissingColumn naming email", err)
	}
}

func TestOracleFieldErrors(t *testing.T) {
	tests := []struct {
		row, field string
	}{
		{",kim@example.com,20", "name"},
		{"   ,kim@example.com,20", "name"},
		{"Kim,kim@,20", "email"},
		{"Kim,@example.com,20", "email"},
		{"Kim,kim@ex@ample.com,20", "email"},
		{"Kim,kim.example.com,20", "email"},
		{"Kim,kim@example.com,abc", "age"},
		{"Kim,kim@example.com,-1", "age"},
		{"Kim,kim@example.com,151", "age"},
	}
	for _, tt := range tests {
		re := oracleRowError(t, "name,email,age\nLee,lee@example.com,9\n"+tt.row+"\n")
		if re.Field != tt.field || re.Line != 3 {
			t.Errorf("row %q: RowError{Line: %d, Field: %q}, want {3, %q}", tt.row, re.Line, re.Field, tt.field)
		}
	}
}

func TestOracleWrongNumberOfFields(t *testing.T) {
	re := oracleRowError(t, "name,email,age\nMia,mia@example.com\n")
	if re.Field != "" || re.Line != 2 {
		t.Fatalf("RowError{Line: %d, Field: %q}, want {2, \"\"}", re.Line, re.Field)
	}
}

// TestOracleLineIsWhereTheRecordStartsInTheInput: a quoted field spanning two lines and a
// blank line both push the invalid record further down than its row count.
func TestOracleLineIsWhereTheRecordStartsInTheInput(t *testing.T) {
	in := "name,email,age\n\"Ned\nNorth\",ned@example.com,30\n\nOla,ola@example.com,999\n"
	re := oracleRowError(t, in)
	if re.Line != 5 || re.Field != "age" {
		t.Fatalf("RowError{Line: %d, Field: %q}, want {5, \"age\"}", re.Line, re.Field)
	}
}
