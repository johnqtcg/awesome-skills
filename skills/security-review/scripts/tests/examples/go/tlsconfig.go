package secexamples

import "crypto/tls"

// clientTLSConfigs returns the two configurations from the reference's Domain 5 block.
func clientTLSConfigs() (bad, good *tls.Config) {
	// bind-begin: tls-client-config
	// BAD
	badConfig := &tls.Config{InsecureSkipVerify: true}

	// GOOD (explicit; TLS 1.2 is already the default minimum on current Go)
	goodConfig := &tls.Config{MinVersion: tls.VersionTLS12}
	// bind-end: tls-client-config
	return badConfig, goodConfig
}
