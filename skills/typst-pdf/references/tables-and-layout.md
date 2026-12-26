# Tables and layout

Measured with Typst 0.15.1. None of the failures below produces a compiler message. Examples build on the preamble in SKILL.md.

- [Long tables](#long-tables) · [Long identifiers](#long-identifiers) · [Positions inside cards and labels](#positions-inside-cards-and-labels) · [Several items in one cell](#several-items-in-one-cell) · [Fixed sizes](#fixed-sizes) · [Wide content](#wide-content) · [Columns and floats](#columns-and-floats) · [Slides](#slides)

## Long tables

A table inside `figure`, `box`, `rect` or `block(breakable: false)` cannot break. Rows past the end of the page are printed on top of each other.

<!-- check: bare; finding "overlapping text" -->
```typ
#figure(table(columns: 2, ..range(160).map(str)))
```

<!-- check: bare; pages 3; ok -->
```typ
#show figure: set block(breakable: true)
#figure(table(columns: 2, table.header[A][B], ..range(160).map(str)))
```

- `table.header` repeats on every page. `#show table.header: …` has no effect; style the header with `#show table.cell.where(y: 0): strong`.
- `table.footer` repeats the same content, so it cannot hold a running total.
- `#set table.cell(breakable: false)` keeps a row on one page. A row taller than a page then loses the rest of its text:

<!-- check: finding "text outside the page" -->
```typ
#set table.cell(breakable: false)
#table(columns: (3cm, 1fr), [说明], lorem(900))
```

- Cells in a figure are centred. For prose: `#show table.cell: set align(left)`; an alignment given in `table(align: …)` still wins.

## Long identifiers

A word without a break point runs over the next cells. Letters after a hyphen wrap, digits do not: `6ES7214-1AG40-0XB0+6ES7223` never wraps, neither do URLs with underscores or dotted configuration keys.

<!-- check: finding "overlapping text" -->
```typ
#table(columns: (3cm, 2cm), [6ES7214-1AG40-0XB0+6ES7223-1BL32-0XB0], [12 只])
```

Over an empty cell or past the last column nothing overlaps; there the checker finds the border line that the text crosses. In a table without border lines only the page image shows it.

<!-- check: finding "text across the border" -->
```typ
#table(columns: (3cm, 2cm, 2cm), [6ES72141AG400XB06ES72231BL], [], [12 只])
```

First choice, because readers copy these values: a wider column (`auto` for the identifier, `1fr` for prose) or smaller type in that column. If it still does not fit, allow breaks. That puts invisible characters (U+200B) into text copied from the PDF.

<!-- check: ok -->
```typ
#[
  #show regex("[-/_+.=&?]"): it => it + sym.zws
  #table(columns: (3cm, 2cm), [6ES7214-1AG40-0XB0+6ES7223-1BL32-0XB0], [12 只])
]
```

Look at the longest value of every column, not at the first page: `rows.map(r => r.at(3)).sorted(key: s => s.len()).last()`.

## Positions inside cards and labels

`box`, `block`, `stack` and `grid` without a width shrink to their content. `align(right)` or `align(bottom)` inside them then has nothing to align to, and the element lands wherever the content ends, in a different place on every card. Anchor it to the cell of fixed size instead:

<!-- check: ok -->
```typ
#set par(first-line-indent: 0pt)
#grid(
  columns: (85mm, 85mm), rows: 54mm, stroke: 0.5pt, inset: 5mm,
  ..("陈一", "欧阳靖雯").map(name => {
    text(20pt, name)
    place(bottom + right)[座位 A-12]
  })
)
```

`place` ignores the text around it, so a long name can run under it. Test the card with the longest name and the longest company. For content that must share the space: `grid(columns: 100%, rows: (1fr, auto), …)`.

The checker cannot know where an element belongs. Compare the first, the longest and the last card with the request.

## Several items in one cell

`spacing` of a stack and `row-gutter` of a grid are measured like `leading`, the gap between the lines of one item (0.65em by default). When they are smaller, a wrapped line stands further from its own item than the next item does, and reads like a new one: events in a calendar, lines of a song.

<!-- check: ok; left of 75 "hall" -->
```typ
// BAD
#block(width: 4cm, stack(spacing: 1.2mm, [Rehearsal in the great hall], [Concert]))
```

<!-- check: ok; right of 80 "hall"; left of 75 "Concert" -->
```typ
// GOOD: a larger gap, and wrapped lines are indented
#let items = ([Rehearsal in the great hall], [Concert])
#block(width: 4cm, stack(spacing: 1em, ..items.map(item => par(first-line-indent: 0pt, hanging-indent: 1em, item))))
```

## Fixed sizes

Text in a block with a fixed `height` runs out at the bottom and over what follows.

<!-- check: finding "overlapping text" -->
```typ
#block(height: 1cm, stroke: 0.5pt, lorem(60))
#lorem(20)
```

Use a minimum height through content, or shrink the text until it fits:

<!-- check: ok -->
```typ
#let fit(height, body, size: 11pt) = layout(area => {
  let size = size
  while size > 6pt and measure(width: area.width, text(size, body)).height > height { size -= 0.5pt }
  block(height: height, text(size, body))
})
#fit(2cm, lorem(60))
#lorem(20)
```

`clip: true` hides the rest instead, and copied or compared text still contains it. Keep it for pictures:

<!-- check: finding "text cut off" -->
```typ
#block(height: 1cm, clip: true, lorem(60))
```

- A watermark behind the text is reported as overlapping text, and real overlaps hide among those findings. Add it last, after a run without findings.
- A header taller than the top margin leaves the page. The margin must hold the header plus `header-ascent` (30 % of the margin by default).
- An image taller than the rest of the page moves to the next page and leaves a gap: `image("tall.svg", width: 100%, height: 12cm, fit: "contain")`.

## Wide content

Code lines do not wrap inside a word and leave the page on the right. Order of remedies: smaller type, a landscape page, a break in the source.

<!-- check: finding "text outside the page" -->
```typ
`SELECT_a_very_long_column_name_number_one,a_very_long_column_name_number_two,a_very_long_column_name_three`
```

<!-- check: ok -->
```typ
#page(flipped: true)[
  #table(columns: 12, ..range(24).map(i => [第 #i 列]))
]
```

## Columns and floats

An element across both columns must float; without `placement` the compiler stops.

<!-- check: ok -->
```typ
#set page(columns: 2)
#figure(table(columns: 4, ..range(8).map(str)), caption: [跨栏的表], placement: top, scope: "parent")
#lorem(80)
```

## Slides

Content that does not fit moves to a new page without a message. Give the expected number to the checker: `--pages 12`.

<!-- check: bare; pages 2 -->
```typ
#set page(paper: "presentation-16-9")
#set text(size: 28pt)
#lorem(90)
```
