package interval_test

import (
	"testing"

	"example.com/merge-intervals/interval"
)

func TestOracleTotalCovered(t *testing.T) {
	type iv = interval.Interval
	tests := []struct {
		name string
		in   []iv
		want int
	}{
		{"nil", nil, 0},
		{"single", []iv{{1, 4}}, 3},
		{"overlapping", []iv{{1, 4}, {3, 6}}, 5},
		{"touching", []iv{{1, 3}, {3, 5}}, 4},
		{"disjoint", []iv{{0, 2}, {10, 13}}, 5},
		{"contained", []iv{{1, 10}, {2, 3}}, 9},
		{"contained, unsorted", []iv{{2, 3}, {1, 10}}, 9},
		{"chain ending inside", []iv{{0, 10}, {2, 5}, {4, 6}, {12, 13}}, 11},
		{"duplicates", []iv{{1, 5}, {1, 5}}, 4},
		{"only empty intervals", []iv{{5, 5}, {7, 3}}, 0},
		{"negative coordinates", []iv{{-5, -1}, {-3, 2}}, 7},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			if got := interval.TotalCovered(tt.in); got != tt.want {
				t.Errorf("TotalCovered(%v) = %d, want %d", tt.in, got, tt.want)
			}
		})
	}
}
