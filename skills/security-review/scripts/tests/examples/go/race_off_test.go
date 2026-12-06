//go:build !race

package secexamples

// raceEnabled reports a -race build: its instrumentation changes how long comparisons take.
const raceEnabled = false
