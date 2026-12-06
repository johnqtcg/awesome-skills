package secexamples

import "net/http"

// This file and xss.go each declare their template import inside the bound region, so the
// reference shows which package the handler uses. Imports are file-scoped, which is what
// lets text/template and html/template both be named "template" in one package. (Written
// this way on purpose: an import-merging formatter would move the import out of the region.)

// bind-begin: xss-text-template-bad
// BAD: text/template does not auto-escape HTML
import "text/template"

func RenderPageTextTemplate(w http.ResponseWriter, r *http.Request) {
	tmpl := template.Must(template.New("page").Parse(`<h1>Hello {{.Name}}</h1>`))
	tmpl.Execute(w, map[string]string{"Name": r.URL.Query().Get("name")})
	// name=<script>alert(1)</script> renders unescaped
}

// bind-end: xss-text-template-bad
