# Version upgrade and compile errors

Messages measured with Typst 0.15.1; replacements compiled with 0.14.2 and 0.15.1. "Documented" means taken from the official changelog, not measured.

- [Order of work](#order-of-work) · [Errors](#errors) · [Changes without an error](#changes-without-an-error) · [Old packages](#old-packages)

## Order of work

1. Copy the old PDF to another name (`cp report.pdf old.pdf`), or compile one with the old version. It is the only record of how the document should look, and the first run of the check script on `report.typ` replaces `report.pdf`.
2. Raise the versions of `@preview` packages first. Errors inside an old package point into `@preview/…` and often mislead.
3. Fix the errors with the table below. An error stops the compiler early, so expect new ones after each round.
4. Compare with the old PDF before you change any content: `--source old.pdf --pages <old number>`, then the page images next to each other. Nothing should be absent now. Once dates and names have changed, a lost chapter number is hidden among the intended changes.
5. Now make the changes that were asked for, and check again.

Released binaries of every version are at `https://github.com/typst/typst/releases`; download one only when the user agrees. 0.14.2 is useful between old documents and 0.15: its warnings name the replacement for most of what 0.15 removed.

## Errors

<!-- check: rows -->
| Old form | Message | Now |
|---|---|---|
| `#locate(loc => [#loc.page()])` | `only element functions can be used as selectors` | `#context [#here().page()]` |
| `#style(s => [#measure([x], s).width])` | `unknown variable: style` | `#context [#measure([x]).width]` |
| `#counter(page).display()` | `can only be used when context is known` | `#context counter(page).display()` |
| `#state("n", 0).display()` | `type state has no method` | `#context state("n", 0).get()` |
| `#json.decode("[1]")` | `does not contain field` | `#json(bytes("[1]"))` |
| `#rect(fill: pattern(size: (5pt, 5pt))[x])` | `unknown variable: pattern` | `#rect(fill: tiling(size: (5pt, 5pt))[x])` |
| `#path((0pt, 0pt), (9pt, 9pt))` | `expected path or string, found array` | `#curve(curve.move((0pt, 0pt)), curve.line((9pt, 9pt)))` |
| `#outline(indent: true)` | `found boolean` | `#outline(indent: auto)` |
| `#outline(fill: repeat[.])` | `unexpected argument: fill` | `#set outline.entry(fill: repeat[.]); #outline()` |
| `#{ show outline.entry: it => it.body; outline(); [= A] }` | `does not have field "body"` | `#{ show outline.entry: it => it.indented(it.prefix(), it.body()); outline(); [= A] }` |
| `#pdf.embed("orders.csv")` | `does not contain` | `#pdf.attach("orders.csv")` |
| `#"abc".slice(0, 2, count: 1)` | `mutually exclusive` | `#"abc".slice(0, count: 1)` |
| `#cite("li2021")` | `expected label, found string` | `#cite(<li2021>) #bibliography("refs.bib")` |
| `#set text(font: ())` | `font fallback list must not be empty` | `#set text(font: "Libertinus Serif")` |
| `#link("")[x]` | `URL must not be empty` | `x` |
| `$A sect B$` | `unknown variable: sect` | `$A inter B$` |
| `$5 ohm$` | `unknown variable: ohm` | `$5 Omega$` |
| `$diff x$` | `unknown variable: diff` | `$partial x$` |
| `$20 degree.c$` | `unknown symbol modifier` | `$20 "°C"$` |
| `$planck.reduce$` | `unknown symbol modifier` | `$planck$` |
| `$angle.l x angle.r$` | `unknown symbol modifier` | `$chevron.l x chevron.r$` |
| `$plus.circle$` | `unknown symbol modifier` | `$plus.o$` |

A `path` with curves (points given as pairs of point and handle) is easy to redraw wrongly. Put this function in front and leave the old calls as they are; it draws the same outline:

<!-- check: bare; ok; text "Pond" -->
```typ
#let path(closed: false, ..args) = {
  let add(a, b) = (a.at(0) + b.at(0), a.at(1) + b.at(1))
  let full(p) = if type(p.first()) != array { (p, (0pt, 0pt), (0pt, 0pt)) } else { (p.at(0), p.at(1), p.at(2, default: p.at(1).map(x => -x))) }
  let v = args.pos().map(full)
  let to(a, b) = curve.cubic(add(a.at(0), a.at(2)), add(b.at(0), b.at(1)), b.at(0))
  curve(..args.named(), curve.move(v.first().at(0)), ..v.windows(2).map(((a, b)) => to(a, b)), ..if closed { (to(v.last(), v.first()), curve.close(mode: "straight")) })
}
#path(closed: true, fill: aqua, ((5pt, 30pt), (0pt, 18pt)), ((45pt, 5pt), (-22pt, 0pt)), ((90pt, 34pt), (0pt, -16pt)))
Pond
```

`curve.close()` without `mode: "straight"` adds a small bulge at the starting point.

`image.decode`, `csv.decode` and the like changed as `json.decode` did; `times.circle` and `dot.circle` as `plus.circle`.

## Changes without an error

| Version | What changed | Basis |
|---|---|---|
| 0.14 | `type(x) == "string"` is always false → `type(x) == str`. The checker finds it. | measured |
| 0.13 | `show par: set block(spacing: …)` has no effect (warning) → `set par(spacing: …)` | measured |
| 0.13 | an outline indents its levels, it was flat before → `outline(indent: 0pt)` | measured |
| 0.13 | in a rule for `outline.entry`, `body` no longer holds the number of the heading: that is `prefix()` now | measured |
| 0.15 | baseline of a `box` with `inset`, alignment of list markers, size of `lr` and `stretch` | documented |
| 0.14 | PDFs carry accessibility tags, which makes them larger; `--no-pdf-tags` turns them off | documented |
| 0.12 | the default font is Libertinus Serif instead of Linux Libertine; line breaks move | documented |

## Old packages

Compiled with 0.12.0 and tried again with 0.15.1 on 2026-12-26: 17 of 27 old package versions no longer compile.

- **Raise the version:** tablex 0.0.8, cetz 0.2.2 and 0.3.1, polylux 0.3.1, touying 0.4.2, codly 0.2.0 and 1.0.0, showybox 2.0.1, ctheorems 1.1.2, physica 0.9.3, fletcher 0.4.5, gentle-clues 0.9.0, indenta 0.0.3, mitex 0.2.4, pinit 0.1.4, chic-hdr 0.4.0, outrageous 0.1.0.
- **Still compile:** tablex 0.0.9, touying 0.5.3, cuti 0.2.1, i-figured 0.2.4, lovelace 0.2.0, tablem 0.1.0, unify 0.5.0, cmarker 0.1.1, numbly 0.1.0, a2c-nums 0.0.1.

Some packages are no longer needed: `table` replaces tablex, `(amount: 2em, all: true)` replaces indenta. The current version of a package is shown at `https://typst.app/universe/package/<name>`. A new major version may have a different interface: read its page before editing the calls.
