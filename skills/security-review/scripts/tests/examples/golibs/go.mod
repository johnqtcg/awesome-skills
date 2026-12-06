module secexamples/golibs

// Third-party behaviour the references make claims about, tested against the real
// libraries. Kept out of ../go so that module stays stdlib-only and runs offline with an
// empty module cache; this one needs the modules below in the cache or a reachable proxy.
go 1.24

require (
	github.com/go-chi/chi/v5 v5.3.2
	github.com/golang-jwt/jwt/v5 v5.3.0
	github.com/gorilla/securecookie v1.1.1
	github.com/gorilla/sessions v1.2.1
	golang.org/x/time v0.10.0
)
