package secexamples

import (
	"encoding/json"
	"strings"
	"testing"
)

// The reference used to show "nested 10000 deep → stack overflow" as a BAD example. Against
// stdlib that is a false positive: encoding/json refuses nesting beyond 10000 levels, and a
// recursive walk over what it does accept returns normally. These tests pin both halves.

func nestedArrays(depth int) string {
	return strings.Repeat("[", depth) + strings.Repeat("]", depth)
}

func TestJSONDepthCapIs10000(t *testing.T) {
	var v any
	if err := json.Unmarshal([]byte(nestedArrays(10000)), &v); err != nil {
		t.Fatalf("depth 10000 should decode, got %v", err)
	}
	err := json.NewDecoder(strings.NewReader(nestedArrays(10001))).Decode(&v)
	if err == nil || !strings.Contains(err.Error(), "exceeded max depth") {
		t.Fatalf("depth 10001 should fail with \"exceeded max depth\", got %v", err)
	}
}

type treeNode struct {
	Children []treeNode `json:"children"`
}

func treeDepth(n treeNode) int {
	max := 0
	for _, c := range n.Children {
		if d := treeDepth(c); d > max {
			max = d
		}
	}
	return max + 1
}

// TestRecursiveWalkAtDepthDoesNotOverflow: each tree level costs two nesting levels
// (object + array), so ~5000 is the deepest tree the decoder accepts. A recursive walk at
// 4000 returns normally because goroutine stacks grow on demand.
func TestRecursiveWalkAtDepthDoesNotOverflow(t *testing.T) {
	const depth = 4000
	doc := strings.Repeat(`{"children":[`, depth-1) + `{}` + strings.Repeat(`]}`, depth-1)
	var root treeNode
	if err := json.Unmarshal([]byte(doc), &root); err != nil {
		t.Fatalf("decode depth %d: %v", depth, err)
	}
	if got := treeDepth(root); got != depth {
		t.Fatalf("treeDepth = %d, want %d", got, depth)
	}
}
