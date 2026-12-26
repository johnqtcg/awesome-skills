# Chinese typesetting

Measured with Typst 0.15.1 on macOS unless a line says otherwise. Examples build on the preamble in SKILL.md.

- [Fonts](#fonts) · [Emphasis](#emphasis) · [Paragraphs](#paragraphs) · [Headings](#headings) · [Page numbers](#page-numbers) · [References in a sentence](#references-in-a-sentence) · [Official documents (公文)](#official-documents-公文)

## Fonts

`typst fonts` lists the names that work. Without a Chinese font in the list Typst picks any installed one, and with none installed it prints boxes; neither gives a message.

| Role | macOS (measured) | Windows (names not tested) | Linux, package fonts-noto-cjk (not tested) |
|---|---|---|---|
| Body 宋体 | Songti SC | SimSun | Noto Serif CJK SC |
| Headings 黑体 | Heiti SC | SimHei | Noto Sans CJK SC |
| Emphasis 楷体 | Kaiti SC | KaiTi | – |
| 仿宋 | STFangsong | FangSong | – |
| Last in every list, for rare characters | PingFang SC | Microsoft YaHei | Noto Sans CJK SC |

**Rare characters in names** (𬱖 𣲗 𫖯) print as a box unless the list ends with a font that has them. Of 12 Chinese fonts on macOS only PingFang SC does.

<!-- check: bare; finding "characters without a glyph" -->
```typ
#set text(font: "Songti SC", lang: "zh")
陈𬱖
```

<!-- check: bare; ok -->
```typ
#set text(font: ("Songti SC", "PingFang SC"), lang: "zh")
陈𬱖
```

**Code and formulas have their own font** and ignore the one of the text, so Chinese inside them needs a list of its own:

<!-- check: bare; finding "fonts the source never named" -->
```typ
#set text(font: "Songti SC", lang: "zh")
`启动 start`，$ v_"平均" $
```

<!-- check: bare; ok -->
```typ
#set text(font: "Songti SC", lang: "zh")
#show raw: set text(font: ("Menlo", "PingFang SC"))
#show math.equation: set text(font: ("New Computer Modern Math", "Songti SC"))
`启动 start`，$ v_"平均" $
```

**Quotation marks, dashes, ellipses.** With a Latin font first, “ ” —— …… come from that font and look half-width. `(name: "Libertinus Serif", covers: "latin-in-cjk")` leaves them to the Chinese font. The price is a wide apostrophe in English text; set longer English passages in `#text(lang: "en", font: "Libertinus Serif")[…]`.

## Emphasis

- `_强调_` changes nothing, because Chinese fonts have no italic: `#show emph: set text(font: "Kaiti SC")`.
- `*粗体*` changes nothing in STFangsong and Heiti SC, which have one weight. Songti SC, Kaiti SC and PingFang SC have a real bold. For the others: `#show strong: set text(font: "Heiti SC")`.

## Paragraphs

- `first-line-indent: 2em` leaves out the first paragraph after every heading, list, figure and table. Write `(amount: 2em, all: true)`.
- `all: true` also indents text that goes on after a display equation. Undo it there:

<!-- check: ok -->
```typ
$ v = s / t $
#par(first-line-indent: 0pt)[其中 $s$ 为路程。]
```

- A line break between two Chinese lines of source prints a space. Keep each paragraph on one source line, or remove the spaces:

<!-- check: text "第一行 第二行" -->
```typ
第一行
第二行
```

<!-- check: package; text "第一行第二行" -->
```typ
#import "@preview/cjk-unbreak:0.2.3": remove-cjk-break-space
#show: remove-cjk-break-space
第一行
第二行
```

## Headings

`numbering: "一、"` prints 一、一、 on level 2. Levels in different styles need a function:

<!-- check: text "（一） 目标"; no text "一、一、" -->
```typ
#set heading(numbering: (..n) => {
  let n = n.pos()
  numbering(("一、", "（一）", "1.", "（1）").at(n.len() - 1), n.last())
})
= 总则
== 目标
```

## Page numbers

<!-- check: text "第 2 页 共 2 页" -->
```typ
#set page(numbering: "第 1 页 共 1 页")
甲 #pagebreak() 乙
```

A cover without a number, then the count from 1 (the total no longer includes the cover):

<!-- check: text "第 1 页 共 2 页"; no text "共 3 页" -->
```typ
#page(numbering: none)[封面]
#set page(numbering: "第 1 页 共 1 页")
#counter(page).update(1)
甲 #pagebreak() 乙
```

## References in a sentence

A label ends at the first character that cannot be part of a name, and Chinese characters can:

<!-- check: error "label `<fig-a所示>` does not exist" -->
```typ
#figure(rect(), caption: [示意]) <fig-a>
见@fig-a所示。
```

<!-- check: text "见图 1 所示，另见图 1。" -->
```typ
#figure(rect(), caption: [示意]) <fig-a>
见#ref(<fig-a>)所示，另见@fig-a。
```

## Official documents (公文)

GB/T 9704: A4, text area 156 mm × 225 mm, 22 lines of 28 characters in 16pt 仿宋. `leading` is the gap between lines, not the pitch, so fix the height of a line first; then every page holds exactly 22 lines.

<!-- check: bare; ok; pages 1 -->
```typ
#let pitch = 225mm / 22
#let step = 156mm / 28
#set page(paper: "a4", margin: (top: 37mm, left: 28mm, right: 26mm, bottom: 35mm))
#set text(font: "STFangsong", size: 16pt, lang: "zh", region: "cn", tracking: step - 16pt, top-edge: 0.8em, bottom-edge: -0.2em)
#set par(leading: pitch - 1em, spacing: pitch - 1em, first-line-indent: (amount: 2 * step, all: true), justify: true)
#("国" * 600) // 22 lines
```

Order of heading fonts: title 22pt 小标宋 (any 宋体 if it is not installed, and say so), 一、黑体, （一）楷体, 1. and （1）仿宋. Page number 14pt 宋体 `— 1 —`, right on odd pages, left on even ones.
