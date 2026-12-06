package secexamples

import (
	"errors"
	"fmt"
	"math"
)

// bind-begin: overflow-bad
// BAD: integer overflow on multiplication
func CalculateTotalUnchecked(price, quantity int32) int32 {
	return price * quantity // may overflow silently
}

// bind-end: overflow-bad

// bind-begin: overflow-good
// GOOD: reject the values the business rule forbids, then check the multiplication.
// A negative quantity is not an overflow edge case — it is a refund-by-checkout bug —
// and the overflow test below is only correct once both operands are non-negative.
var errNegativeAmount = errors.New("price and quantity must be non-negative")

func CalculateTotal(price, quantity int64) (int64, error) {
	if price < 0 || quantity < 0 {
		return 0, errNegativeAmount
	}
	if price > 0 && quantity > math.MaxInt64/price {
		return 0, fmt.Errorf("integer overflow: %d * %d", price, quantity)
	}
	return price * quantity, nil
}

// bind-end: overflow-good
