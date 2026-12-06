package secexamples

import (
	"bytes"
	"crypto/subtle"
)

// bind-begin: timing
// BAD: == returns at the first difference. It compares the lengths, then the bytes in
// chunks of up to 64 (runtime memequal), so its running time depends on how much of a
// guess matches — coarser than a byte-at-a-time leak, but still secret-dependent
func ValidateAPIKeyEqual(provided, stored string) bool {
	return provided == stored // timing side-channel
}

// BAD: bytes.Equal is string(a) == string(b) — the same early exit
func ValidateHMACBytesEqual(provided, expected []byte) bool {
	return bytes.Equal(provided, expected) // timing side-channel
}

// GOOD: constant-time comparison with crypto/subtle
func ValidateAPIKey(provided, stored string) bool {
	return subtle.ConstantTimeCompare([]byte(provided), []byte(stored)) == 1
}

func ValidateHMAC(provided, expected []byte) bool {
	return subtle.ConstantTimeCompare(provided, expected) == 1
}

// bind-end: timing
