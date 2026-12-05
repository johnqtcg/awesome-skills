package interval

import (
	"slices"
	"testing"
)

func TestMergeIntervals(t *testing.T) {
	tests := []struct {
		name string
		in   []Interval
		want []Interval
	}{
		{"nil", nil, nil},
		{"single", []Interval{{1, 3}}, []Interval{{1, 3}}},
		{"overlapping", []Interval{{1, 4}, {3, 6}}, []Interval{{1, 6}}},
		{"touching", []Interval{{1, 3}, {3, 5}}, []Interval{{1, 5}}},
		{"disjoint, unsorted", []Interval{{5, 7}, {1, 2}}, []Interval{{1, 2}, {5, 7}}},
		{"empty intervals dropped", []Interval{{3, 3}, {5, 4}, {1, 2}}, []Interval{{1, 2}}},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			if got := MergeIntervals(tt.in); !slices.Equal(got, tt.want) {
				t.Errorf("MergeIntervals(%v) = %v, want %v", tt.in, got, tt.want)
			}
		})
	}
}

func TestMergeIntervalsLeavesInputAlone(t *testing.T) {
	in := []Interval{{5, 7}, {1, 2}}
	MergeIntervals(in)
	if want := []Interval{{5, 7}, {1, 2}}; !slices.Equal(in, want) {
		t.Errorf("input changed to %v, want %v", in, want)
	}
}
