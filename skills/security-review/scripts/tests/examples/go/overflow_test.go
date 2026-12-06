package secexamples

import (
	"math"
	"testing"
)

// TestUncheckedTotalWrapsSilently pins the BAD block: the product wraps, with no error and
// no panic, into a negative or a too-small positive total.
func TestUncheckedTotalWrapsSilently(t *testing.T) {
	if got := CalculateTotalUnchecked(math.MaxInt32, 2); got != -2 {
		t.Fatalf("CalculateTotalUnchecked(MaxInt32, 2) = %d, want -2 (wrapped)", got)
	}
	if got := CalculateTotalUnchecked(100_000, 100_000); got != 1_410_065_408 {
		t.Fatalf("CalculateTotalUnchecked(1e5, 1e5) = %d, want 1410065408 (1e10 mod 2^32)", got)
	}
}

// TestCalculateTotal pins the corrected guard at every boundary, including the negative
// operands that slipped through the previous version: CalculateTotal(2, MinInt64/2-1)
// used to return a wrapped positive total with a nil error.
func TestCalculateTotal(t *testing.T) {
	tests := []struct {
		name            string
		price, quantity int64
		want            int64
		wantErr         bool
	}{
		{"ordinary", 250, 4, 1000, false},
		{"zero price", 0, math.MaxInt64, 0, false},
		{"zero quantity", math.MaxInt64, 0, 0, false},
		{"max times one", math.MaxInt64, 1, math.MaxInt64, false},
		{"largest exact product", 3, math.MaxInt64 / 3, 3 * (math.MaxInt64 / 3), false},
		{"one past largest product", 3, math.MaxInt64/3 + 1, 0, true},
		{"max times two", math.MaxInt64, 2, 0, true},
		{"negative quantity", 100, -1, 0, true},
		{"negative price", -1, 100, 0, true},
		{"negative operand that wrapped before", 2, math.MinInt64/2 - 1, 0, true},
		{"both negative", -3, -math.MaxInt64, 0, true},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			got, err := CalculateTotal(tt.price, tt.quantity)
			if (err != nil) != tt.wantErr {
				t.Fatalf("CalculateTotal(%d, %d) err = %v, wantErr %v (got %d)", tt.price, tt.quantity, err, tt.wantErr, got)
			}
			if !tt.wantErr && got != tt.want {
				t.Fatalf("CalculateTotal(%d, %d) = %d, want %d", tt.price, tt.quantity, got, tt.want)
			}
		})
	}
}
