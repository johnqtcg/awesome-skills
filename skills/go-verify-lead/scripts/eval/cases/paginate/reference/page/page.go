// Package page splits a slice into fixed-size pages.
package page

import (
	"errors"
	"slices"
)

// ErrInvalidPage is returned for a page number below 1.
var ErrInvalidPage = errors.New("page: page must be >= 1")

// ErrInvalidSize is returned for a page size below 1.
var ErrInvalidSize = errors.New("page: size must be >= 1")

// Paginate returns the items on the given page.
//
// Pages are numbered from 1 and hold size items each; the last page may hold fewer.
// A page past the last one is empty, with no error. The returned slice never shares
// memory with items: appending to it or writing into it leaves items unchanged.
func Paginate[T any](items []T, page, size int) ([]T, error) {
	if size < 1 {
		return nil, ErrInvalidSize
	}
	if page < 1 {
		return nil, ErrInvalidPage
	}
	// Compare page indexes, not item offsets: (page-1)*size overflows for a huge page.
	if len(items) == 0 || page-1 > (len(items)-1)/size {
		return []T{}, nil
	}
	start := (page - 1) * size
	end := start + min(size, len(items)-start)
	return slices.Clone(items[start:end]), nil
}
