package page_test

import (
	"errors"
	"math"
	"slices"
	"testing"

	"example.com/paginate/page"
)

func TestOraclePages(t *testing.T) {
	items := []int{1, 2, 3, 4, 5, 6, 7}
	tests := []struct {
		name       string
		page, size int
		want       []int
	}{
		{"first page", 1, 3, []int{1, 2, 3}},
		{"middle page", 2, 3, []int{4, 5, 6}},
		{"last page is partial", 3, 3, []int{7}},
		{"one past the last page", 4, 3, []int{}},
		{"far past the last page", 100, 3, []int{}},
		{"size equals len", 1, 7, []int{1, 2, 3, 4, 5, 6, 7}},
		{"page after an exact fit", 2, 7, []int{}},
		{"size larger than len", 1, 50, []int{1, 2, 3, 4, 5, 6, 7}},
		{"size one, last item", 7, 1, []int{7}},
		{"size one, past the end", 8, 1, []int{}},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			got, err := page.Paginate(items, tt.page, tt.size)
			if err != nil {
				t.Fatalf("Paginate(page=%d, size=%d) error = %v", tt.page, tt.size, err)
			}
			if !slices.Equal(got, tt.want) {
				t.Errorf("Paginate(page=%d, size=%d) = %v, want %v", tt.page, tt.size, got, tt.want)
			}
		})
	}
}

func TestOracleEmptyInput(t *testing.T) {
	for _, items := range [][]string{nil, {}} {
		got, err := page.Paginate(items, 1, 10)
		if err != nil || len(got) != 0 {
			t.Errorf("Paginate(%#v, 1, 10) = %v, %v; want empty, nil", items, got, err)
		}
	}
}

func TestOracleInvalidArguments(t *testing.T) {
	items := []int{1, 2, 3}
	for _, size := range []int{0, -1, math.MinInt} {
		if _, err := page.Paginate(items, 1, size); !errors.Is(err, page.ErrInvalidSize) {
			t.Errorf("size %d: error = %v, want ErrInvalidSize", size, err)
		}
	}
	for _, p := range []int{0, -5, math.MinInt} {
		if _, err := page.Paginate(items, p, 2); !errors.Is(err, page.ErrInvalidPage) {
			t.Errorf("page %d: error = %v, want ErrInvalidPage", p, err)
		}
	}
}

func TestOracleExtremeArguments(t *testing.T) {
	items := []int{1, 2, 3}
	tests := []struct {
		name       string
		page, size int
		want       []int
	}{
		{"max page", math.MaxInt, 2, []int{}},
		{"max page and size", math.MaxInt, math.MaxInt, []int{}},
		{"max size, first page", 1, math.MaxInt, []int{1, 2, 3}},
		{"max size, second page", 2, math.MaxInt, []int{}},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			got, err := page.Paginate(items, tt.page, tt.size)
			if err != nil || !slices.Equal(got, tt.want) {
				t.Errorf("Paginate(page=%d, size=%d) = %v, %v; want %v, nil", tt.page, tt.size, got, err, tt.want)
			}
		})
	}
}

func TestOracleResultDoesNotAliasInput(t *testing.T) {
	items := []int{1, 2, 3, 4, 5}
	got, err := page.Paginate(items, 1, 2)
	if err != nil {
		t.Fatal(err)
	}
	got[0] = -1
	_ = append(got, 99) // would overwrite items[2] if the page shared items' array
	if want := []int{1, 2, 3, 4, 5}; !slices.Equal(items, want) {
		t.Errorf("items changed through the returned page: %v, want %v", items, want)
	}
}
