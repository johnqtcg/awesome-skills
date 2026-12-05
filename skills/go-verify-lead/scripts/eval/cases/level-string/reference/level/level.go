// Package level defines log severity levels.
package level

import "strconv"

// Level is a log severity. The zero value is Debug.
type Level int

// The defined levels, from least to most severe.
const (
	Debug Level = iota
	Info
	Warn
	Error
)

// String returns the lower-case name of a defined level, and Level(N) for any other value.
func (l Level) String() string {
	switch l {
	case Debug:
		return "debug"
	case Info:
		return "info"
	case Warn:
		return "warn"
	case Error:
		return "error"
	}
	return "Level(" + strconv.Itoa(int(l)) + ")"
}
