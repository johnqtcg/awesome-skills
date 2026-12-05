package money

import (
	"errors"
	"math/bits"
	"sort"
)

// ErrInvalidWeights is returned by Split for weights it cannot divide by.
var ErrInvalidWeights = errors.New("money: weights must be non-negative and not all zero")

// Split divides total into shares proportional to weights whose sum is exactly total.
//
// It uses the largest-remainder method: each share starts at floor(|total|*w/sum(weights)),
// then the cents left over go one each to the shares with the largest remainders, ties to the
// lower index. A negative total is split like its absolute value with every share negated.
// It works for |total| up to 1e15 cents and weights up to 1e6 each.
func Split(total Cents, weights []int) ([]Cents, error) {
	var sum uint64
	for _, w := range weights {
		if w < 0 {
			return nil, ErrInvalidWeights
		}
		sum += uint64(w)
	}
	if sum == 0 {
		return nil, ErrInvalidWeights
	}
	neg := total < 0
	abs := uint64(total)
	if neg {
		abs = uint64(-total)
	}
	shares := make([]uint64, len(weights))
	rems := make([]uint64, len(weights))
	var given uint64
	for i, w := range weights {
		// |total|*w can exceed 64 bits (1e15 * 1e6); the quotient cannot, since w <= sum.
		hi, lo := bits.Mul64(abs, uint64(w))
		shares[i], rems[i] = bits.Div64(hi, lo, sum)
		given += shares[i]
	}
	order := make([]int, len(weights))
	for i := range order {
		order[i] = i
	}
	sort.SliceStable(order, func(a, b int) bool { return rems[order[a]] > rems[order[b]] })
	for _, i := range order[:abs-given] {
		shares[i]++
	}
	out := make([]Cents, len(shares))
	for i, s := range shares {
		out[i] = Cents(s)
		if neg {
			out[i] = -out[i]
		}
	}
	return out, nil
}
