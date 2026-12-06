package secexamples

import (
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

const xssPayload = "<script>alert(1)</script>"

func renderPage(h http.HandlerFunc, name string) *httptest.ResponseRecorder {
	rec := httptest.NewRecorder()
	h(rec, httptest.NewRequest(http.MethodGet, "/?name="+url.QueryEscape(name), nil))
	return rec
}

func TestTextTemplateRendersScriptUnescaped(t *testing.T) {
	body := renderPage(RenderPageTextTemplate, xssPayload).Body.String()
	if !strings.Contains(body, xssPayload) {
		t.Fatalf("BAD: expected the payload verbatim in the page, got %q", body)
	}
}

func TestHTMLTemplateEscapesScript(t *testing.T) {
	rec := renderPage(RenderPage, xssPayload)
	body := rec.Body.String()
	if strings.Contains(body, "<script>") || !strings.Contains(body, "&lt;script&gt;alert(1)&lt;/script&gt;") {
		t.Fatalf("GOOD: payload not escaped as documented: %q", body)
	}
	if got := rec.Header().Get("Content-Type"); got != "text/html; charset=utf-8" {
		t.Fatalf("GOOD: Content-Type = %q", got)
	}
	if body := renderPage(RenderPage, "Ana").Body.String(); body != "<h1>Hello Ana</h1>" {
		t.Fatalf("GOOD: ordinary input rendered as %q", body)
	}
}

func TestTemplateHTMLOnUserInputIsStoredXSS(t *testing.T) {
	const stored = `<img src=x onerror=alert(1)>`
	rec := httptest.NewRecorder()
	RenderComment(rec, Comment{Body: stored})
	if !strings.Contains(rec.Body.String(), stored) {
		t.Fatalf("BAD: expected template.HTML to bypass escaping, got %q", rec.Body.String())
	}

	rec = httptest.NewRecorder()
	RenderCommentText(rec, Comment{Body: stored})
	if got := rec.Body.String(); strings.Contains(got, "<img") || !strings.Contains(got, "&lt;img") {
		t.Fatalf("GOOD: user text not escaped: %q", got)
	}
	rec = httptest.NewRecorder()
	RenderCommentText(rec, Comment{Body: "Tom & Jerry"})
	if got := rec.Body.String(); got != "<p>Tom &amp; Jerry</p>" {
		t.Fatalf("GOOD: ordinary text rendered as %q", got)
	}
}
