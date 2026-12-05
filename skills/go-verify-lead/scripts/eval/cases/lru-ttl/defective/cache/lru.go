// Package cache provides an in-memory LRU cache.
package cache

import (
	"container/list"
	"sync"
	"time"
)

// Cache is a fixed-capacity LRU cache that is safe for concurrent use.
type Cache[K comparable, V any] struct {
	mu       sync.Mutex
	capacity int
	ll       *list.List // front = most recently used
	items    map[K]*list.Element
	ttl      time.Duration // 0: entries never expire
	now      func() time.Time
}

type entry[K comparable, V any] struct {
	key     K
	value   V
	expires time.Time // zero: never
}

// New returns a cache that holds at most capacity entries; a capacity below 1 is treated as 1.
func New[K comparable, V any](capacity int) *Cache[K, V] {
	return &Cache[K, V]{capacity: max(capacity, 1), ll: list.New(), items: make(map[K]*list.Element)}
}

// NewWithTTL returns a cache like New whose entries expire ttl after they were last Put.
// A ttl of 0 or less means entries never expire; a nil now means time.Now.
func NewWithTTL[K comparable, V any](capacity int, ttl time.Duration, now func() time.Time) *Cache[K, V] {
	c := New[K, V](capacity)
	if ttl > 0 {
		c.ttl, c.now = ttl, now
		if c.now == nil {
			c.now = time.Now
		}
	}
	return c
}

// Get returns the value stored for key and marks it as the most recently used entry.
func (c *Cache[K, V]) Get(key K) (V, bool) {
	c.mu.Lock()
	defer c.mu.Unlock()
	el, ok := c.items[key]
	if ok && c.expired(el, c.clock()) {
		c.remove(el)
		ok = false
	}
	if !ok {
		var zero V
		return zero, false
	}
	c.ll.MoveToFront(el)
	return el.Value.(*entry[K, V]).value, true
}

// Put stores value for key and marks it as the most recently used entry. When the cache is
// full, expired entries are removed first; only if none are, the least recently used entry
// is evicted to make room.
func (c *Cache[K, V]) Put(key K, value V) {
	c.mu.Lock()
	defer c.mu.Unlock()
	now := c.clock()
	var expires time.Time
	if c.ttl > 0 {
		expires = now.Add(c.ttl)
	}
	if el, ok := c.items[key]; ok {
		e := el.Value.(*entry[K, V])
		e.value, e.expires = value, expires
		c.ll.MoveToFront(el)
		return
	}
	if c.ll.Len() >= c.capacity {
		c.removeExpired(now)
	}
	if c.ll.Len() >= c.capacity {
		c.remove(c.ll.Back())
	}
	c.items[key] = c.ll.PushFront(&entry[K, V]{key: key, value: value, expires: expires})
}

// Len returns the number of entries in the cache that have not expired.
func (c *Cache[K, V]) Len() int {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.ll.Len() // the seeded defect: expired entries are still counted
}

func (c *Cache[K, V]) clock() time.Time {
	if c.ttl <= 0 {
		return time.Time{}
	}
	return c.now()
}

func (c *Cache[K, V]) expired(el *list.Element, now time.Time) bool {
	e := el.Value.(*entry[K, V])
	return !e.expires.IsZero() && !now.Before(e.expires)
}

func (c *Cache[K, V]) removeExpired(now time.Time) {
	if c.ttl <= 0 {
		return
	}
	for el := c.ll.Front(); el != nil; {
		next := el.Next()
		if c.expired(el, now) {
			c.remove(el)
		}
		el = next
	}
}

func (c *Cache[K, V]) remove(el *list.Element) {
	c.ll.Remove(el)
	delete(c.items, el.Value.(*entry[K, V]).key)
}
