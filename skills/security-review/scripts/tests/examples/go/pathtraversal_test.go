package secexamples

import (
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

const secretContent = "TOP SECRET"

// traversalFixture lays out, under one temp dir:
//
//	uploads/ok.txt             the legitimate file
//	uploads/realdir/           a directory inside the base
//	uploads/link -> outside/   a symlink planted inside the base
//	uploads-evil/secret        a sibling sharing the base's name prefix
//	outside/secret.txt         a file outside the base
//
// and points uploadDir / uploadRoot at uploads for the test.
func traversalFixture(t *testing.T) (base, outside string) {
	t.Helper()
	top := t.TempDir()
	base = filepath.Join(top, "uploads")
	outside = filepath.Join(top, "outside")
	for _, dir := range []string{base, outside, filepath.Join(top, "uploads-evil"), filepath.Join(base, "realdir")} {
		if err := os.MkdirAll(dir, 0o755); err != nil {
			t.Fatal(err)
		}
	}
	for path, content := range map[string]string{
		filepath.Join(base, "ok.txt"):                "fine",
		filepath.Join(top, "uploads-evil", "secret"): secretContent,
		filepath.Join(outside, "secret.txt"):         secretContent,
	} {
		if err := os.WriteFile(path, []byte(content), 0o600); err != nil {
			t.Fatal(err)
		}
	}
	if err := os.Symlink(outside, filepath.Join(base, "link")); err != nil {
		t.Skipf("symlinks unavailable here: %v", err)
	}

	root, err := os.OpenRoot(base)
	if err != nil {
		t.Fatal(err)
	}
	prevDir, prevRoot := uploadDir, uploadRoot
	uploadDir, uploadRoot = base, root
	t.Cleanup(func() {
		uploadDir, uploadRoot = prevDir, prevRoot
		root.Close()
	})
	return base, outside
}

func serve(h http.HandlerFunc, file string) *httptest.ResponseRecorder {
	rec := httptest.NewRecorder()
	h(rec, httptest.NewRequest(http.MethodGet, "/files?file="+url.QueryEscape(file), nil))
	return rec
}

func TestJoinedPathReadsOutsideTheBase(t *testing.T) {
	traversalFixture(t)
	rec := serve(ServeFileJoined, "../outside/secret.txt")
	if rec.Code != http.StatusOK || rec.Body.String() != secretContent {
		t.Fatalf("BAD: expected ../ to read the outside file, got %d %q", rec.Code, rec.Body.String())
	}
}

func TestPrefixWithoutSeparatorReadsTheSibling(t *testing.T) {
	traversalFixture(t)
	rec := serve(ServeFileNoSeparator, "../uploads-evil/secret")
	if rec.Code != http.StatusOK || rec.Body.String() != secretContent {
		t.Fatalf("ALSO BAD: expected the sibling-prefix escape to succeed, got %d %q", rec.Code, rec.Body.String())
	}
	if rec := serve(ServeFileNoSeparator, "../outside/secret.txt"); rec.Code != http.StatusForbidden {
		t.Fatalf("ALSO BAD: a non-sibling escape should still be refused, got %d", rec.Code)
	}
}

func TestLexicalCheckFollowsAPlantedSymlink(t *testing.T) {
	traversalFixture(t)
	if rec := serve(ServeFileLexical, "../uploads-evil/secret"); rec.Code != http.StatusForbidden {
		t.Fatalf("STILL BAD: the trailing separator should close the sibling escape, got %d", rec.Code)
	}
	rec := serve(ServeFileLexical, "link/secret.txt")
	if rec.Code != http.StatusOK || rec.Body.String() != secretContent {
		t.Fatalf("STILL BAD: expected the symlink escape to succeed, got %d %q", rec.Code, rec.Body.String())
	}
}

func TestOsRootHandlerRefusesEveryEscape(t *testing.T) {
	traversalFixture(t)
	for _, attack := range []string{
		"../outside/secret.txt",
		"../uploads-evil/secret",
		"link/secret.txt",
		"link/", // GO-2026-4970 shape: Clean turns it into "link", which os.Root refuses
		"link",
		"/etc/passwd",
		"..",
		"",        // Clean("") is "."
		"realdir", // a directory, not a file
	} {
		rec := serve(ServeFile, attack)
		if rec.Code != http.StatusForbidden || strings.Contains(rec.Body.String(), secretContent) {
			t.Errorf("GOOD: file=%q -> %d %q, want 403", attack, rec.Code, rec.Body.String())
		}
	}
	for _, ok := range []string{"ok.txt", "./ok.txt", "realdir/../ok.txt"} {
		if rec := serve(ServeFile, ok); rec.Code != http.StatusOK || rec.Body.String() != "fine" {
			t.Errorf("GOOD: legitimate file=%q -> %d %q", ok, rec.Code, rec.Body.String())
		}
	}
}
