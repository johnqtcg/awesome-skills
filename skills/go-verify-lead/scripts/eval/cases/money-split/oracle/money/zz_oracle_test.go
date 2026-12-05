package money_test

import (
	"errors"
	"slices"
	"testing"

	"example.com/money-split/money"
)

func TestOracleSplit(t *testing.T) {
	tests := []struct {
		name    string
		total   money.Cents
		weights []int
		want    []money.Cents
	}{
		{"equal thirds: the extra cent goes to the lowest index", 100, []int{1, 1, 1}, []money.Cents{34, 33, 33}},
		{"largest remainder, tie to lower index", 11, []int{1, 2, 2}, []money.Cents{2, 5, 4}},
		{"largest remainder, not largest weight", 2, []int{1, 2, 1}, []money.Cents{1, 1, 0}},
		{"negative total", -11, []int{1, 2, 2}, []money.Cents{-2, -5, -4}},
		{"fewer cents than shares", 5, []int{1, 1, 1, 1, 1, 1}, []money.Cents{1, 1, 1, 1, 1, 0}},
		{"zero weight gets nothing", 10, []int{0, 1, 1}, []money.Cents{0, 5, 5}},
		{"zero total", 0, []int{2, 3}, []money.Cents{0, 0}},
		{"single share", 999, []int{7}, []money.Cents{999}},
		{"one cent, tie", 1, []int{3, 3}, []money.Cents{1, 0}},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			got, err := money.Split(tt.total, tt.weights)
			if err != nil || !slices.Equal(got, tt.want) {
				t.Fatalf("Split(%d, %v) = %v, %v; want %v", int64(tt.total), tt.weights, got, err, tt.want)
			}
		})
	}
}

// Expected values computed independently with arbitrary-precision integers.
func TestOracleLargeAmounts(t *testing.T) {
	tests := []struct {
		total   money.Cents
		weights []int
		want    []money.Cents
	}{
		{1_000_000_000_000_000, []int{1_000_000, 999_999, 3}, []money.Cents{499999500000500, 499999000001000, 1499998500}},
		{-999_999_999_999_993, []int{999_999, 1, 777_777}, []money.Cents{-562499683593608, -562500246, -437499753906139}},
	}
	for _, tt := range tests {
		got, err := money.Split(tt.total, tt.weights)
		if err != nil || !slices.Equal(got, tt.want) {
			t.Errorf("Split(%d, %v) = %v, %v; want %v", int64(tt.total), tt.weights, got, err, tt.want)
		}
	}
}

func TestOracleSharesAlwaysSumToTotal(t *testing.T) {
	for total := money.Cents(-50); total <= 50; total += 7 {
		for _, w := range [][]int{{1}, {1, 1}, {1, 2, 3}, {5, 0, 5, 1}, {9, 9, 9, 9, 9, 9, 9}} {
			got, err := money.Split(total, w)
			if err != nil {
				t.Fatalf("Split(%d, %v): %v", int64(total), w, err)
			}
			var sum money.Cents
			for _, s := range got {
				sum += s
			}
			if sum != total || len(got) != len(w) {
				t.Errorf("Split(%d, %v) = %v: sums to %d", int64(total), w, got, int64(sum))
			}
		}
	}
}

func TestOracleInvalidWeights(t *testing.T) {
	for _, w := range [][]int{nil, {}, {0, 0}, {3, -1}} {
		if _, err := money.Split(100, w); !errors.Is(err, money.ErrInvalidWeights) {
			t.Errorf("Split(100, %v) error = %v, want ErrInvalidWeights", w, err)
		}
	}
}
