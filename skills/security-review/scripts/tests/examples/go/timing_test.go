package secexamples

import (
	"strings"
	"testing"
	"time"
)

var compareSink bool

// fastest is the minimum over n runs: the least noisy estimate of the work itself.
func fastest(n int, f func()) time.Duration {
	best := time.Duration(1<<63 - 1)
	for range n {
		start := time.Now()
		f()
		best = min(best, time.Since(start))
	}
	return best
}

func TestComparatorsAgreeOnEquality(t *testing.T) {
	for _, c := range []struct {
		a, b string
		want bool
	}{
		{"s3cr3t-key", "s3cr3t-key", true},
		{"s3cr3t-key", "s3cr3t-kex", false},
		{"s3cr3t", "s3cr3t-key", false}, // different lengths: ConstantTimeCompare returns 0, no panic
		{"", "", true},
	} {
		for name, got := range map[string]bool{
			"ValidateAPIKeyEqual":    ValidateAPIKeyEqual(c.a, c.b),
			"ValidateHMACBytesEqual": ValidateHMACBytesEqual([]byte(c.a), []byte(c.b)),
			"ValidateAPIKey":         ValidateAPIKey(c.a, c.b),
			"ValidateHMAC":           ValidateHMAC([]byte(c.a), []byte(c.b)),
		} {
			if got != c.want {
				t.Errorf("%s(%q, %q) = %v, want %v", name, c.a, c.b, got, c.want)
			}
		}
	}
}

// TestEqualityTimeDependsOnWhereTheGuessDiffers pins the BAD comment's mechanism, not an
// attack: on a 1 MiB secret, == and bytes.Equal return far sooner when the guess differs at
// the first byte than at the last; ConstantTimeCompare does the same work either way. The
// thresholds are loose on purpose (measured on Apple M-series: ~0 vs ~27µs for ==, and
// within ~1.3x for ConstantTimeCompare).
func TestEqualityTimeDependsOnWhereTheGuessDiffers(t *testing.T) {
	if testing.Short() {
		t.Skip("timing test")
	}
	if raceEnabled {
		// Measured: under -race both bytes.Equal cases take the same ~100µs on 1 MiB, so the
		// instrumentation, not the comparison, sets the time.
		t.Skip("-race instrumentation hides the early exit")
	}
	const size = 1 << 20
	secret := strings.Repeat("s", size)
	early := "x" + secret[1:] // differs at byte 0
	late := secret[:size-1] + "x"
	sb, eb, lb := []byte(secret), []byte(early), []byte(late)

	for _, c := range []struct {
		name        string
		early, late func() bool
	}{
		{"ValidateAPIKeyEqual (==)",
			func() bool { return ValidateAPIKeyEqual(early, secret) },
			func() bool { return ValidateAPIKeyEqual(late, secret) }},
		{"ValidateHMACBytesEqual",
			func() bool { return ValidateHMACBytesEqual(eb, sb) },
			func() bool { return ValidateHMACBytesEqual(lb, sb) }},
	} {
		fast := fastest(200, func() { compareSink = c.early() })
		slow := fastest(200, func() { compareSink = c.late() })
		if slow < 10*fast+time.Microsecond {
			t.Errorf("%s: differ-at-first %v vs differ-at-last %v; expected an early exit", c.name, fast, slow)
		}
	}

	ctEarly := fastest(30, func() { compareSink = ValidateHMAC(eb, sb) })
	ctLate := fastest(30, func() { compareSink = ValidateHMAC(lb, sb) })
	if ctEarly*5 < ctLate || ctLate*5 < ctEarly {
		t.Errorf("ConstantTimeCompare: differ-at-first %v vs differ-at-last %v; expected the same work", ctEarly, ctLate)
	}
}
