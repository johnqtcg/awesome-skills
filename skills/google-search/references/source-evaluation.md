# Source Evaluation

Use this reference to decide whether search results are strong enough to support an answer.

## Source Ranking

SKILL.md Gate 5 ranks the kinds of source. Prefer the highest-ranked source that directly answers
the user's question.

## Check Each Source

For every important source, ask:

- Is this original or derivative?
- Is the publication date visible and recent enough?
- Does it answer the exact question or only mention the topic?
- Does it include names, dates, figures, documents, or citations?
- Is it independent from the other sources I plan to use?

Reject or down-rank sources that:

- Hide dates for time-sensitive claims
- Copy language from another source without adding evidence
- Use sensational summaries instead of primary facts
- Conflict with a stronger source and cannot explain why
- Sit on an authoritative host but are not that institution's publication. Compromised `.gov`
  and `.edu` subdomains host keyword-stuffed spam PDFs (see `query-patterns.md` § Reports,
  PDFs, and Research); the tier belongs to the publisher, not to the domain suffix

## Cross-Checking Rules

How many independent sources a claim needs is set by its row in SKILL.md Gate 3. Examples of two
sources for one claim:

- A company's own announcement plus a media report that adds its own facts, not a rewrite of it
- A government notice plus figures or reporting from another institution
- A person's own profile page plus a publication or record that someone else issued

Two pages from one publisher are one source: a government notice and its PDF attachment say the same
thing twice, so cite the attachment. Nor do reposts of one statement confirm it: two outlets carrying
the same wire story are one source.

## Wartime and Active-Conflict Source Tiers

For wartime credibility tiers, exceptions, and the war reporting checklist, see [high-conflict-topics.md](high-conflict-topics.md). That file consolidates all conflict-specific source evaluation in one place.

## Handling Conflicts

When sources disagree, explain the most likely reason:

- Different dates
- Different statistical definitions or scope
- Translation mismatch
- Old page still indexed
- Secondary source misread the original

Resolve conflicts by the Gate 5 ranking; between two sources of the same rank, prefer the newer one.
If the conflict remains unresolved, say so directly.

### Conflict pattern for war casualties and losses

See [high-conflict-topics.md](high-conflict-topics.md#conflict-resolution-for-war-casualties) for the full wartime conflict resolution protocol.

## Facts, Inferences, and Unknowns

Separate these explicitly in the answer:

- Fact: directly supported by the source
- Inference: reasoned from multiple public facts but not stated directly
- Unknown: could not be confirmed from the available sources

Never present an inference as a confirmed fact.

## Numeric Claim Labels

This section says which label fits a number. The values themselves are listed in SKILL.md:
confidence in Gate 3, source tiers in Output Contract field 7. Both lists are **closed** — using a
value that is not on them is a defect.

Use the source-tier label to show where the number comes from, and the confidence label to show how much trust it deserves after cross-checking.

**Do not coin intermediate or composite labels.** `Medium-High` is not a confidence level; take
the lower of the two. `Mixed official + practitioner` is not a source tier — a number has exactly
one origin, so label the tier of the source the number is actually taken from. When two tiers
jointly support it, label the **weaker** one and name the stronger source separately under Key
evidence. A formula quoted from a blog post and merely "consistent with" vendor documentation is
`Practitioner report`, not `Official`.

### Wartime claim tiers map onto the same labels

`high-conflict-topics.md` orders wartime claims by a domain-specific vocabulary. Those are
positions in a credibility ordering, not extra label values — a report still labels every
number with one of the source tiers in field 7:

| Wartime claim tier | Label to emit |
|---|---|
| Own-side official statement | `Official` |
| Local humanitarian or hospital data | `Primary document/data` |
| Third-party reporting | `Reputable third-party` |
| OSINT (imagery, flight data, geolocation) | `OSINT` |
| Adversary claim about the other side's losses | `Adversary claim` |

### Confidence definitions

- `High`: directly supported by an official or primary source, with clear date and scope, and no material conflict
- `Medium`: supported by a decent source or multiple indirect sources, but with some scope, date, or attribution uncertainty
- `Low`: weakly sourced, disputed, heavily attributed, or dependent on unresolved conflicts

Do not present a key number without these labels. If you cannot label it, present it as an attributed claim or omit it.

## Recency Rules

Apply stricter freshness checks when the topic is unstable:

- News and current events
- Product launches and feature availability
- Prices, roles, company leadership, regulations, and schedules
- Fast-moving technical documentation

When the user asks for "latest", "current", or "today", name the exact date used by the strongest sources.

## Sufficient Evidence Threshold

You can usually provide a direct conclusion when:

- The top source is official or primary
- The page directly answers the question
- The date is visible and appropriate
- Every other link of the claim's Gate 3 row is satisfied too

You should usually return a qualified or uncertain answer when:

- Only derivative summaries are available
- The result depends on missing or stale dates
- The evidence chain cannot be traced back to an original source
- Identity matching depends on speculation
- The claim comes mainly from one side describing the enemy's losses without corroboration
- Wartime totals mix admitted losses, humanitarian counts, and adversary claims into one number

## Three-Tier Quality Scorecard

### Critical (must pass — skip means answer is unreliable)

- [ ] At least one source is official or primary
- [ ] Key numeric claims carry confidence + source-tier labels
- [ ] Publication date verified for time-sensitive topics
- [ ] Fact vs. inference vs. unknown clearly separated
- [ ] Sources are independent (not reposts of same origin)

### Standard (should pass — skip weakens quality)

- [ ] Each key claim has the independent sources its Gate 3 row asks for
- [ ] Source conflicts explained, not hidden
- [ ] Reusable queries provided for follow-up
- [ ] Chinese + English paired queries used when topic is mixed
- [ ] Domain limits used to target authoritative sources, and the result hosts checked against them

### Hygiene (nice to have — skip is acceptable under budget pressure)

- [ ] Alternative viewpoints acknowledged
- [ ] Next search strategy provided when gaps remain
- [ ] Source credibility explicitly stated (not just implied)
- [ ] Query refinement history documented for complex searches

## Minimum Answer Discipline

Even when evidence is incomplete, still provide:

- The best current conclusion
- What supports it
- What remains uncertain
- The next search query to resolve the gap
