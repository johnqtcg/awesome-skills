package secexamples

import (
	"net/http"
	"os"
	"path/filepath"
	"strings"
)

// bind-begin: path-traversal
var uploadDir = "/data/uploads" // the base directory every handler below serves from

// BAD: filepath.Join does not prevent ../ traversal
func ServeFileJoined(w http.ResponseWriter, r *http.Request) {
	filename := r.URL.Query().Get("file")
	path := filepath.Join(uploadDir, filename)
	http.ServeFile(w, r, path) // ../../etc/passwd
}

// ALSO BAD: prefix check without a trailing separator — sibling-directory escape.
// file="../uploads-evil/secret" -> "/data/uploads-evil/secret", and
// strings.HasPrefix("/data/uploads-evil/secret", "/data/uploads") is TRUE. Verified.
func ServeFileNoSeparator(w http.ResponseWriter, r *http.Request) {
	path := filepath.Join(uploadDir, r.URL.Query().Get("file"))
	if !strings.HasPrefix(filepath.Clean(path), uploadDir) { // missing trailing "/"
		http.Error(w, "forbidden", http.StatusForbidden)
		return
	}
	http.ServeFile(w, r, path)
}

// STILL BAD for file access: a lexical check cannot see symlinks.
// If /data/uploads/link -> /etc, then "link/passwd" stays lexically inside the base
// and the prefix check passes — verified reading a file planted outside the base.
func ServeFileLexical(w http.ResponseWriter, r *http.Request) {
	path := filepath.Join(uploadDir, r.URL.Query().Get("file"))
	if !strings.HasPrefix(filepath.Clean(path), uploadDir+string(os.PathSeparator)) {
		http.Error(w, "forbidden", http.StatusForbidden)
		return
	}
	http.ServeFile(w, r, path) // symlink inside the base still escapes
}

// GOOD (Go 1.24+): os.Root gives kernel-enforced, symlink-aware containment.
// Every operation is resolved relative to the root and refuses to leave it.
var uploadRoot *os.Root // opened once at startup: os.OpenRoot(uploadDir)

func ServeFile(w http.ResponseWriter, r *http.Request) {
	// Clean first: a trailing separator on a symlink component bypasses os.Root
	// containment (GO-2026-4970). See the note below this example.
	rel := filepath.Clean(r.URL.Query().Get("file"))
	if rel == "." || rel == ".." || filepath.IsAbs(rel) {
		http.Error(w, "forbidden", http.StatusForbidden)
		return
	}
	f, err := uploadRoot.Open(rel)
	if err != nil {
		// "path escapes from parent" on traversal or symlink escape; also covers
		// absolute paths and ".." without any manual string checking.
		http.Error(w, "forbidden", http.StatusForbidden)
		return
	}
	defer f.Close()
	st, err := f.Stat()
	if err != nil || st.IsDir() {
		http.Error(w, "forbidden", http.StatusForbidden)
		return
	}
	http.ServeContent(w, r, st.Name(), st.ModTime(), f)
}

// bind-end: path-traversal
