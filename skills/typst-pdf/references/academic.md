# Papers and theses

Measured with Typst 0.15.1; the bibliography rules also with 0.13.1 and 0.14.2. Examples build on the preamble in SKILL.md.

- [Numbers per chapter](#numbers-per-chapter) · [Lists of figures and tables](#lists-of-figures-and-tables) · [Page numbers](#page-numbers) · [Appendix](#appendix) · [GB/T 7714 bibliography](#gbt-7714-bibliography)

## Numbers per chapter

"图 2-1", "表 2-1", "式（2-1）", also when another chapter refers to them:

<!-- check: ok; text "图 2-1"; text "见图 1-1、式（2-1）。" -->
```typ
#show heading.where(level: 1): it => {
  for kind in (image, table, raw) { counter(figure.where(kind: kind)).update(0) }
  counter(math.equation).update(0)
  it
}
#set figure(numbering: n => numbering("1-1", counter(heading).get().first(), n))
#set math.equation(numbering: n => numbering("（1-1）", counter(heading).get().first(), n), supplement: none)
= 绪论
#figure(rect(), caption: [总体结构]) <fig-all>
= 方法
$ a = b $ <eq-a>
#figure(rect(), caption: [流程]) <fig-flow>
见@fig-all、式#ref(<eq-a>)。
```

`supplement: none` avoids "式 （2-1）" with a space; the word 式 stands in the text.

Do not number inside your own `show ref` rule: `counter(heading).get()` there is the chapter of the place that refers, so the number is wrong and nothing warns. Use `counter(heading).at(it.element.location())`.

## Lists of figures and tables

<!-- check: ok; text "插图目录"; text "表格目录" -->
```typ
#outline(title: [插图目录], target: figure.where(kind: image))
#outline(title: [表格目录], target: figure.where(kind: table))
#figure(rect(), caption: [结构])
#figure(table[1], caption: [参数])
```

A picture of a table, or a table made with `grid`, lands in the wrong list. State it: `figure(kind: table, supplement: [表], …)`.

## Page numbers

Roman numbers for the front matter, then Arabic from 1:

<!-- check: ok; text "目录 ii"; text "正文 1" -->
```typ
#set par(first-line-indent: 0pt)
#set page(numbering: "i")
摘要 #pagebreak() 目录
#set page(numbering: "1")
#counter(page).update(1)
正文
```

## Appendix

<!-- check: ok; text "附录 A 数据" -->
```typ
= 结论
#counter(heading).update(0)
#set heading(numbering: (..n) => if n.pos().len() == 1 { numbering("附录 A", ..n) } else { numbering("A.1", ..n) })
= 数据
```

## GB/T 7714 bibliography

The built-in styles (`gb-7714-2015-numeric`, `gb-7714-2015-author-date`, `gb-7714-2015-note`, `gb-7714-2005-numeric`) print entries that look right and are not:

| What goes wrong | Example |
|---|---|
| `school` and `institution` are not printed (theses, reports) | 林静. …[D]. 上海, 2020 |
| 等 after Latin authors | LI K, CHEN Y, SMITH J, 等 |
| 版 for Latin books | 2 版 |
| `howpublished` and `note` are not printed | – |

<!-- check: finding "school = 华东理工大学"; finding "SMITH J, 等" -->
```typ
@zhang2023 @li2021 @knuth1998 @lin2020
#bibliography("refs.bib", style: "gb-7714-2015-numeric")
```

This corrects the first three:

<!-- check: ok; text "华东理工大学"; text "SMITH J, et al"; text "王强, 等"; text "2nd ed" -->
```typ
#show bibliography: set text(lang: "en")
#show bibliography: it => {
  show grid.cell.where(x: 1): entry => {
    if not repr(entry.body).contains(regex("\p{Han}")) { return entry }
    show ", et al": ", 等"
    show regex(", trans\b"): ", 译"
    show regex("\d+(st|nd|rd|th) ed"): ed => ed.text.replace(regex("\D+"), "") + " 版"
    entry
  }
  it
}
见@zhang2023、@li2021、@knuth1998、@lin2020。
#bibliography(
  bytes(read("refs.bib").replace(regex("(school|institution)\s*="), "publisher =")),
  title: [参考文献], style: "gb-7714-2015-numeric",
)
```

- Pass the `.bib` file to the checker with `--source refs.bib`. It lists identifying fields that were not printed and 等 after Latin authors.
- GB/T 7714—2025 has been in force since 2026-07-01, but has no built-in style. Ask which edition the school or journal wants. The package `@preview/gb7714-bilingual:0.2.3` has it (`version: "2025"`); it drops the `publisher` of a thesis and the `year` of an online source, and changes titles to sentence case.
- Only cited works are printed; `full: true` prints all.
- A key that is not in the file is an error; a work in the file that nobody cites is not. Compare the number of entries with the request.
