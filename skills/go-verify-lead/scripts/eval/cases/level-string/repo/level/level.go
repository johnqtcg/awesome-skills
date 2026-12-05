// Package level defines log severity levels.
package level

// Level is a log severity. The zero value is Debug.
type Level int

// The defined levels, from least to most severe.
const (
	Debug Level = iota
	Info
	Warn
	Error
)
