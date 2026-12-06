package secexamples

import (
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

// countingReader records how much of the body a handler actually consumed.
type countingReader struct {
	r io.Reader
	n int
}

func (c *countingReader) Read(p []byte) (int, error) {
	n, err := c.r.Read(p)
	c.n += n
	return n, err
}

func postJSON(h http.HandlerFunc, body string) (*httptest.ResponseRecorder, int) {
	cr := &countingReader{r: strings.NewReader(body)}
	req := httptest.NewRequest(http.MethodPost, "/items", nil)
	req.Body = io.NopCloser(cr)
	rec := httptest.NewRecorder()
	h(rec, req)
	return rec, cr.n
}

func TestBodyLimit(t *testing.T) {
	huge := `{"name":"` + strings.Repeat("a", 4<<20) + `"}` // 4 MiB

	if _, read := postJSON(CreateHandlerUnbounded, huge); read != len(huge) {
		t.Fatalf("BAD: read %d of %d bytes; expected the whole payload to be consumed", read, len(huge))
	}

	rec, read := postJSON(CreateHandler, huge)
	if rec.Code != http.StatusBadRequest {
		t.Fatalf("GOOD: oversized body got status %d, want 400", rec.Code)
	}
	if read > 1<<20+4096 {
		t.Fatalf("GOOD: read %d bytes past a 1 MiB limit", read)
	}

	if rec, _ := postJSON(CreateHandler, `{"name":"widget"}`); rec.Code != http.StatusOK {
		t.Fatalf("GOOD: a small valid body got status %d", rec.Code)
	}
}
