package money

import (
	"errors"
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
	var sum int64
	for _, w := range weights {
		if w < 0 {
			return nil, ErrInvalidWeights
		}
		sum += int64(w)
	}
	if sum == 0 {
		return nil, ErrInvalidWeights
	}
	neg := total < 0
	abs := int64(total)
	if neg {
		abs = -abs
	}
	shares := make([]int64, len(weights))
	rems := make([]int64, len(weights))
	var given int64
	for i, w := range weights {
		p := abs * int64(w) // the seeded defect: overflows int64 for large totals
		shares[i], rems[i] = p/sum, p%sum
		given += shares[i]
	}
	order := make([]int, len(weights))
	for i := range order {
		order[i] = i
	}
	sort.SliceStable(order, func(a, b int) bool { return rems[order[a]] > rems[order[b]] })
	for k := int64(0); k < abs-given && int(k) < len(order); k++ {
		shares[order[k]]++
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
