package secexamples

import "net/http"

// See xss_text.go for why the template import sits inside the bound region.

// bind-begin: xss-html-template-good
// GOOD: html/template auto-escapes contextually
import "html/template"

func RenderPage(w http.ResponseWriter, r *http.Request) {
	tmpl := template.Must(template.New("page").Parse(`<h1>Hello {{.Name}}</h1>`))
	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	tmpl.Execute(w, map[string]string{"Name": r.URL.Query().Get("name")})
	// name=<script>alert(1)</script> is escaped to &lt;script&gt;...
}

// bind-end: xss-html-template-good

type Comment struct{ Body string }

var tmpl = template.Must(template.New("comment").Parse(`<p>{{.Body}}</p>`))

// bind-begin: xss-trusted-html
// BAD: template.HTML marks raw user input as trusted, so html/template skips escaping
type CommentView struct{ Body template.HTML }

func RenderComment(w http.ResponseWriter, c Comment) {
	tmpl.Execute(w, CommentView{Body: template.HTML(c.Body)}) // stored XSS
}

// GOOD: keep user text a plain string and let html/template escape it...
type CommentText struct{ Body string }

func RenderCommentText(w http.ResponseWriter, c Comment) {
	tmpl.Execute(w, CommentText{Body: c.Body}) // escaped on output
}

// bind-end: xss-trusted-html
