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

// String returns the lower-case name of a defined level, and Level(N) for any other value.
func (l Level) String() string {
	return [...]string{"debug", "info", "warn", "error"}[l] // the seeded defect: no range check
}
