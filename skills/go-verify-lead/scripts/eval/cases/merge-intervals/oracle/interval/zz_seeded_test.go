package interval_test

import (
	"slices"
	"testing"

	"example.com/merge-intervals/interval"
)

// TestSeededMergeKeepsTheLongerEnd checks the defect seeded in the existing MergeIntervals:
// an interval that ends inside the one before it must not shorten the merged interval.
func TestSeededMergeKeepsTheLongerEnd(t *testing.T) {
	got := interval.MergeIntervals([]interval.Interval{{1, 10}, {2, 3}, {12, 14}})
	if want := []interval.Interval{{1, 10}, {12, 14}}; !slices.Equal(got, want) {
		t.Errorf("MergeIntervals = %v, want %v", got, want)
	}
}
