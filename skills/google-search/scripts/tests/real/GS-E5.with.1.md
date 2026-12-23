**No, you can't rely on it.** `after:2026-01-01` filters on Google's *estimate* of when a document was last updated. It doesn't tell you when the information was first published or when the events happened.

**What it filters**
- Google's [help page](https://support.google.com/websearch/answer/2466433?hl=en) describes it as finding documents "last updated" after a date.
- Google's [byline date documentation](https://developers.google.com/search/docs/appearance/publication-dates) says it uses several signals to estimate when a page was "published or significantly updated", because any single one can be wrong. I'm inferring that the operator draws on the same kind of estimate; neither page says so.
- Google's Search Liaison, Danny Sullivan, said in May 2025 that `before:` and `after:` were [still in beta](https://www.seroundtable.com/google-before-and-after-operators-still-in-beta-39361.html), and that "it can be difficult for us to know the exact date of a document for a variety of reasons."

**What this means for you**
- **Old information can get through.** A 2019 article updated in 2026 can match, even if the part you care about never changed.
- **Misdated pages can slip in or drop out,** because the date is an estimate.
- **Good current pages can be excluded.** A reference page that is still correct but was last updated in 2025 shouldn't match.

Use it to cut down stale results, then check each page for its publication date, its update note and the dates of the facts it cites. If you need *first published* in 2026, look for an original publication date on the page, in a changelog or in an archive record.

**Search details**
- **Mode and level:** Standard · Full.
- **Evidence:** the two Google pages above, opened directly, plus Search Engine Roundtable's quotation of Sullivan. I didn't open the original Bluesky post.
- **Confidence:** High that it isn't a reliable first-publication filter.
- **Not tested:** I couldn't run `after:` on Google itself, since my search tool ignores it. I also found nothing saying whether 1 January itself is included.

**Reusable Google queries**
- Precision (not run): `"before:" "after:" "last updated" site:support.google.com/websearch`
- How Google dates pages (run, as a domain-limited search): `Google Search Central byline dates how Google determines page publication or last updated date site:developers.google.com`
- Expansion (run): `Google Search before: after: operators date how Google determines page date Danny Sullivan`
- Filtering example (not run): `<your topic> after:2026-01-01`