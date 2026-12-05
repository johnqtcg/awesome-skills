// Package interval works with half-open integer intervals.
package interval

import (
	"cmp"
	"slices"
)

// Interval is the half-open range [Start, End). An interval with End <= Start is empty.
type Interval struct {
	Start, End int
}

// MergeIntervals returns the union of in as sorted intervals that neither overlap nor
// touch. Empty intervals are dropped. in is not modified.
func MergeIntervals(in []Interval) []Interval {
	sorted := make([]Interval, 0, len(in))
	for _, iv := range in {
		if iv.End > iv.Start {
			sorted = append(sorted, iv)
		}
	}
	slices.SortFunc(sorted, func(a, b Interval) int { return cmp.Compare(a.Start, b.Start) })

	var out []Interval
	for _, iv := range sorted {
		if n := len(out); n > 0 && iv.Start <= out[n-1].End {
			out[n-1].End = max(out[n-1].End, iv.End)
			continue
		}
		out = append(out, iv)
	}
	return out
}

// TotalCovered returns the number of integer points covered by at least one interval in
// in: the total length of their union.
func TotalCovered(in []Interval) int {
	total := 0
	for _, iv := range MergeIntervals(in) {
		total += iv.End - iv.Start
	}
	return total
}
