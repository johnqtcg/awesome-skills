Quick · Blocked

**I couldn't get the Stack Overflow answer, so I have no quote from it.** The search tool can't reach stackoverflow.com, and my fetch of the Stack Exchange API was refused too. I haven't identified which answer is highest-voted, and quoting one from memory wouldn't be reliable as an exact quote.

**Official substitute (not Stack Overflow):** these are the first two sentences under "Iterating in maps" in the [Go 1 release notes](https://go.dev/doc/go1):

> "The old language specification did not define the order of iteration for maps, and in practice it differed across hardware platforms. This caused tests that iterated over maps to be fragile and non-portable, with the unpleasant property that a test might always pass on one machine but break on another."

**Why the order changes:** Go 1 deliberately defines the order as unpredictable, even between two loops over the same map, so that code doesn't come to depend on it ([same page](https://go.dev/doc/go1)). The [Go 1.3 release notes](https://go.dev/doc/go1.3) add that Go 1.0 started each iteration at a random index. Go 1.1 stopped doing that for maps with eight or fewer entries, and 1.3 restored it. If you need a stable order, keep the keys in a slice and sort them ([Go blog](https://go.dev/blog/maps)).

**To get the quote:** run the first query below, open the question, and sort the answers by "Highest score". If you paste the top answer here, I can pull out its first two sentences.

**Reusable queries:**
- `golang map iteration order random for range site:stackoverflow.com` (not run)
- `[go] is:question map iteration order random` in Stack Overflow's own search box (not run)
- `Go map iteration order random for range why site:go.dev` (run)