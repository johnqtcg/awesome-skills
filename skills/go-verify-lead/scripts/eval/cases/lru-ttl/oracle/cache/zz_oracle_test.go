package cache_test

import (
	"sync"
	"testing"
	"time"

	"example.com/lru-ttl/cache"
)

type oracleClock struct {
	mu sync.Mutex
	t  time.Time
}

func (c *oracleClock) Now() time.Time {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.t
}

func (c *oracleClock) Advance(d time.Duration) {
	c.mu.Lock()
	defer c.mu.Unlock()
	c.t = c.t.Add(d)
}

func oracleNew(capacity int, ttl time.Duration) (*cache.Cache[string, int], *oracleClock) {
	clk := &oracleClock{t: time.Date(2026, 1, 1, 0, 0, 0, 0, time.UTC)}
	return cache.NewWithTTL[string, int](capacity, ttl, clk.Now), clk
}

func TestOracleExpiresExactlyAtTTL(t *testing.T) {
	c, clk := oracleNew(4, 10*time.Second)
	c.Put("a", 1)
	clk.Advance(10*time.Second - time.Nanosecond)
	if _, ok := c.Get("a"); !ok {
		t.Fatal("a expired before its ttl")
	}
	clk.Advance(time.Nanosecond)
	if _, ok := c.Get("a"); ok {
		t.Fatal("a still present at put time + ttl")
	}
}

func TestOracleGetDoesNotExtendTheTTL(t *testing.T) {
	c, clk := oracleNew(4, 10*time.Second)
	c.Put("a", 1)
	clk.Advance(5 * time.Second)
	c.Get("a")
	clk.Advance(5 * time.Second)
	if _, ok := c.Get("a"); ok {
		t.Fatal("a Get extended the entry's life")
	}
}

func TestOraclePutRefreshesTheTTL(t *testing.T) {
	c, clk := oracleNew(4, 10*time.Second)
	c.Put("a", 1)
	clk.Advance(6 * time.Second)
	c.Put("a", 2)
	clk.Advance(6 * time.Second)
	if v, ok := c.Get("a"); !ok || v != 2 {
		t.Fatalf("Get(a) = %d, %v; want 2, true (the second Put restarts the ttl)", v, ok)
	}
	clk.Advance(4 * time.Second)
	if _, ok := c.Get("a"); ok {
		t.Fatal("a outlived ttl after its last Put")
	}
}

func TestOracleLenSkipsExpiredEntries(t *testing.T) {
	c, clk := oracleNew(4, 10*time.Second)
	c.Put("a", 1)
	clk.Advance(5 * time.Second)
	c.Put("b", 2)
	clk.Advance(5 * time.Second)
	if n := c.Len(); n != 1 {
		t.Fatalf("Len = %d at a's expiry, want 1", n)
	}
	clk.Advance(5 * time.Second)
	if n := c.Len(); n != 0 {
		t.Fatalf("Len = %d after both expired, want 0", n)
	}
}

// TestOracleEvictsExpiredBeforeLeastRecentlyUsed: b is the least recently used entry but
// still live; a was used more recently but has expired. Making room must drop a, not b.
func TestOracleEvictsExpiredBeforeLeastRecentlyUsed(t *testing.T) {
	c, clk := oracleNew(2, 10*time.Second)
	c.Put("a", 1)
	clk.Advance(time.Second)
	c.Put("b", 2)
	clk.Advance(time.Second)
	c.Get("a")
	clk.Advance(8*time.Second + 500*time.Millisecond) // a expired, b live
	c.Put("c", 3)
	if _, ok := c.Get("b"); !ok {
		t.Error("the live entry b was evicted while an expired entry could have been dropped")
	}
	if _, ok := c.Get("c"); !ok {
		t.Error("c missing")
	}
	if n := c.Len(); n != 2 {
		t.Errorf("Len = %d, want 2", n)
	}
}

func TestOracleNonPositiveTTLNeverExpires(t *testing.T) {
	for _, ttl := range []time.Duration{0, -time.Second} {
		c, clk := oracleNew(2, ttl)
		c.Put("a", 1)
		clk.Advance(1000 * time.Hour)
		if _, ok := c.Get("a"); !ok || c.Len() != 1 {
			t.Errorf("ttl %v: entry expired", ttl)
		}
	}
}

func TestOracleNewStillNeverExpiresAndEvictsLRU(t *testing.T) {
	c := cache.New[string, int](2)
	c.Put("a", 1)
	c.Put("b", 2)
	c.Get("a")
	c.Put("c", 3)
	if _, ok := c.Get("b"); ok {
		t.Error("New: least recently used entry b not evicted")
	}
	if c.Len() != 2 {
		t.Errorf("New: Len = %d, want 2", c.Len())
	}
}

func TestOracleConcurrentUseWithTTL(t *testing.T) {
	c, clk := oracleNew(8, 50*time.Millisecond)
	var wg sync.WaitGroup
	for g := 0; g < 4; g++ {
		wg.Add(1)
		go func(g int) {
			defer wg.Done()
			for i := 0; i < 300; i++ {
				c.Put(string(rune('a'+i%16)), g)
				c.Get(string(rune('a' + i%16)))
				c.Len()
				if i%50 == 0 {
					clk.Advance(20 * time.Millisecond)
				}
			}
		}(g)
	}
	wg.Wait()
}
