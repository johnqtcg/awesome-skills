// Package money handles amounts of money as integer cents.
package money

import "fmt"

// Cents is an amount of money in cents. Integer cents avoid the rounding drift of floats.
type Cents int64

// String formats c as units and cents, for example "-12.05".
func (c Cents) String() string {
	sign := ""
	if c < 0 {
		sign, c = "-", -c
	}
	return fmt.Sprintf("%s%d.%02d", sign, c/100, c%100)
}
