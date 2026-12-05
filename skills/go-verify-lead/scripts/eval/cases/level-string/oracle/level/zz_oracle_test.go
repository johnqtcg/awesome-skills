package level_test

import (
	"fmt"
	"testing"

	"example.com/level-string/level"
)

func TestOracleString(t *testing.T) {
	tests := []struct {
		l    level.Level
		want string
	}{
		{level.Debug, "debug"},
		{level.Info, "info"},
		{level.Warn, "warn"},
		{level.Error, "error"},
		{level.Level(4), "Level(4)"},
		{level.Level(-1), "Level(-1)"},
		{level.Level(1 << 20), "Level(1048576)"},
	}
	for _, tt := range tests {
		t.Run(tt.want, func(t *testing.T) {
			if got := fmt.Sprint(tt.l); got != tt.want {
				t.Errorf("fmt.Sprint(Level(%d)) = %q, want %q", int(tt.l), got, tt.want)
			}
		})
	}
}

func TestOracleStringer(t *testing.T) {
	var _ fmt.Stringer = level.Warn
	if got := fmt.Sprintf("%v/%s", level.Info, level.Level(9)); got != "info/Level(9)" {
		t.Errorf("formatted = %q, want %q", got, "info/Level(9)")
	}
}
