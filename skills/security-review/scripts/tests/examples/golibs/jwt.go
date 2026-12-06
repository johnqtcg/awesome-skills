package golibs

import "github.com/golang-jwt/jwt/v5"

var mySecret = []byte("0123456789abcdef0123456789abcdef")

// bind-begin: jwt-good
// GOOD: pin the algorithm, check issuer and audience, and REQUIRE an expiry.
func ParseToken(tokenString string) (*jwt.Token, error) {
	return jwt.Parse(tokenString, func(t *jwt.Token) (interface{}, error) {
		return mySecret, nil
	},
		jwt.WithValidMethods([]string{"HS256"}), // checked before the key func runs
		jwt.WithIssuer("myapp"),
		jwt.WithAudience("myapi"),
		jwt.WithExpirationRequired(), // v5 accepts a token with no exp unless this is set
	)
}

// bind-end: jwt-good
