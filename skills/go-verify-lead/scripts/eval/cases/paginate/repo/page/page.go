// Package page splits a slice into fixed-size pages.
package page

import "errors"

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
	return nil, errors.New("page: not implemented")
}
