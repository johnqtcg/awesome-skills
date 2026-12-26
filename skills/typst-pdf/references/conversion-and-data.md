# Conversion and data

Measured with Typst 0.15.1 and pandoc 3.9. Examples build on the preamble in SKILL.md.

- [Text that markup changes](#text-that-markup-changes) · [Markdown](#markdown) · [CSV and JSON](#csv-and-json) · [LaTeX formulas](#latex-formulas) · [Money and totals](#money-and-totals) · [One file per record](#one-file-per-record) · [Other sources](#other-sources)

## Text that markup changes

Text pasted into markup is read as code. These lose or change characters without a message:

<!-- check: prints -->
| Pasted | Printed | Write |
|---|---|---|
| `结果 a // b` | `结果 a` | `#"结果 a // b"` |
| `参数 <name> 必填` | `参数 必填` | `#"参数 <name> 必填"` |
| `路径 C:\tools\bin` | `路径 C:toolsbin` | `#"路径 C:\\tools\\bin"` |
| `放在 ~/data` | `放在 /data` | `#"放在 ~/data"` |
| `字段 _id_ 必填` | `字段 id 必填` | `#"字段 _id_ 必填"` |
| `费用 $10 到 $20` | `费用 10到20` | `#"费用 $10 到 $20"` |
| `选项 --level` | `选项 –level` | `#"选项 --level"` |
| `稍等...` | `稍等…` | `#"稍等..."` |
| `= 不是标题` | `不是标题` | `#"= 不是标题"` |
| `+ 加号开头` | `1. 加号开头` | `#"+ 加号开头"` |

A lone `#`, `@` or `$` stops the compiler; the forms above do not.

**Text that should not be printed**, such as notes to the typesetter or citation keys, is reported as absent too. Name it with `--ignore` and the rest of the line is still compared: `--source thesis.md --ignore '【[^】]*】' --ignore '\[[a-z][^]]*\d{4}[^]]*\]'`. The script prints what it ignored; look at that list. LaTeX formulas in the source print as other characters: `--ignore '\$[^$]*\$'` compares the words between them, but not in a source where `$` also stands before amounts. Values that name a file next to the data, such as pictures, are left out without an option.

**Generated Typst should hold strings, not markup.** Only `\` and `"` need escaping there, and `json.dumps(text, ensure_ascii=False)` writes a valid Typst string. Code goes into `raw("…")`; two backticks from Markdown are an empty code span in Typst and drop what follows.

<!-- check: ok; text "deploy --env <name>"; text "C:\tools\bin" -->
```typ
#"执行 "#raw("deploy --env <name>")#"，路径 C:\\tools\\bin，费用 $10 到 $20。"
```

## Markdown

With pandoc installed, do not write a converter. An 832-line document came through complete this way:

```bash
pandoc notes.md -f gfm -t typst --wrap=none -o body.typ
```

`-f gfm` matters: the default input format turns `@name` into a citation, which does not compile, and drops `\tools`. Then write `main.typ` with the preamble and `#include "body.typ"`, and correct what pandoc leaves:

- `#horizontalrule` is undefined inside the included file → replace it with `#line(length: 100%)`.
- Headings that carry their own numbers ("6.1 …") → leave `#set heading(numbering: …)` out.
- Links inside the document fail with "label … does not exist" when the source used other anchors → use the label printed under the heading, or keep only the text.
- Two amounts in one line, `$10 to $20`, become a formula → `-f gfm-tex_math_dollars`, unless the source also holds formulas; then put `\` before the `$` of the amounts.
- A curly apostrophe after a digit, `Phase 3’s`, prints as a prime, `3′s` → `Phase #"3’s"`.
- `<name>` outside code is dropped, as HTML. The checker lists the line; put the text back.
- Table cells are centred → `#show table.cell: set align(left)`.

Finish with `--source notes.md`: it looks for every line, table cell and code line in the PDF.

Without pandoc: a short script that emits strings as above, or the package `@preview/cmarker:0.1.10` (drops `<name>`, changes `--`).

## CSV and JSON

Read the file from Typst. Pasting rows into the source brings back the problem above, and the numbers can no longer be checked.

<!-- check: ok; text "扳手 <8mm>" -->
```typ
#let rows = csv("orders.csv", row-type: dictionary)
#table(
  columns: 4, align: (left, left, right, right),
  table.header[编号][品名][数量][单价],
  ..rows.map(r => (r.编号, r.品名, r.数量, r.单价)).flatten(),
)
```

- CSV cells are strings: `"2" * 3` is `"222"`. Convert with `int(…)` or `decimal(…)`.
- A file saved by an older Excel is not UTF-8: "failed to parse CSV (file is not valid UTF-8 …)". Convert it with `iconv -f GB18030 -t UTF-8 in.csv > utf8.csv`, for Western Europe with `-f CP1252`. The check script reads the original as well.
- Where the comma is the decimal sign, Excel separates the columns with semicolons: `csv("utf8.csv", delimiter: ";")`. An amount such as `1.284,40` needs `decimal(s.replace(".", "").replace(",", "."))`.
- Data outside the folder of the `.typ` file: "path … would escape the project root". Pass `--root <common folder>`.
- An empty cell is `""`, not `none`; `decimal("")` stops the compiler.

## LaTeX formulas

Strings such as `"$\\angle AOB=100^\\circ$"` in the data need no converter of your own. The package mitex prints LaTeX as it stands. Version 0.2.7 set all 173 formulas of a mathematics paper correctly with Typst 0.14.2 and 0.15.1; with 0.13.1 it does not compile, use mitex 0.2.4 there:

<!-- check: package; ok; text "∠𝐴𝑂𝐵 = 100"; text "𝑎𝑥2" -->
```typ
#import "@preview/mitex:0.2.7": mi
#let rich(s) = for (i, part) in s.split("$").enumerate() { if calc.odd(i) { mi(part) } else { part } }
#rich("如图，$\\angle AOB=100^\\circ$，$y=ax^2$．")
```

When you rewrite formulas by hand, these compile and look wrong:

<!-- check: text "AB = 5"; no text "= 0," -->
```typ
// BAD: quotes print upright letters, and the comma after the first row is gone
$"AB" = 5$，$cases(a - b = 0, 9a + b = 3)$
```

<!-- check: ok; text "𝐴𝐵 = 5"; text "= 0," -->
```typ
// GOOD
$A B = 5$，$display(cases(a - b = 0\,, 9a + b = 3))$
```

`$AB$` stops with `unknown variable: AB`, and the message offers quotes as a way out; they fit words and units only, such as `"Rt"` and `"cm"`. Within a line `cases` prints its rows small unless `display` encloses it, with mitex too: `$display(#mi(part))$`. ∽ (similar) is `tilde.rev`.

## Money and totals

Floats print 0.30000000000000004. Use `decimal` with **strings**, compute every total in the document, and print both decimals (`str` drops trailing zeros):

<!-- check: text "238.80"; text "合计 367.10"; text "-1,234,567.89" -->
```typ
#let money(x) = {
  let x = calc.round(decimal(x), digits: 2)
  let (whole, ..rest) = str(calc.abs(x)).split(".")
  let cents = rest.at(0, default: "")
  if x < 0 { "-" }
  whole.rev().clusters().chunks(3).map(c => c.join()).join(",").rev()
  "." + cents + "0" * (2 - cents.len())
}
#let amounts = csv("orders.csv", row-type: dictionary).map(r => int(r.数量) * decimal(r.单价))
#for a in amounts [#money(a) \ ]
合计 #money(amounts.sum()) \
#money("-1234567.891")
```

Amounts in Chinese capitals (大写金额), for amounts that are not negative. The package a2c-nums 0.0.1 is not suitable: it prints 拾万元 for 100000, 零角伍分 for 0.05, and no 整.

<!-- check: text "壹万零伍元整"; text "壹拾壹万零陆拾元伍角"; text "壹万陆仟肆佰零玖元零贰分"; text "壹拾万元整"; text "零元整" -->
```typ
#let capital(x) = {
  let cents = int(calc.round(decimal(x) * 100))
  let digit = "零壹贰叁肆伍陆柒捌玖".clusters()
  let yuan = str(calc.quo(cents, 100)).clusters().rev().map(int)
  let (jiao, fen) = (calc.rem(calc.quo(cents, 10), 10), calc.rem(cents, 10))
  let zero = false
  if yuan != (0,) or cents == 0 {
    for (place, d) in yuan.enumerate().rev() {
      if d > 0 or yuan == (0,) {
        if zero { "零" }
        digit.at(d) + ("", "拾", "佰", "仟").at(calc.rem(place, 4))
      }
      zero = d == 0
      if calc.rem(place, 4) == 0 and yuan.slice(place).slice(0, calc.min(4, yuan.len() - place)).any(d => d > 0) { ("", "万", "亿", "万亿").at(calc.quo(place, 4)) }
    }
    "元"
    if jiao == 0 and fen > 0 { "零" }
  }
  if jiao > 0 { digit.at(jiao) + "角" }
  if fen > 0 { digit.at(fen) + "分" } else if jiao == 0 { "整" }
}
#for x in ("10005", "110060.5", "16409.02", "100000", "0") [#capital(x) \ ]
```

## One file per record

```bash
typst compile --input no=A-1001 letter.typ out/A-1001.pdf
```

`sys.inputs.no` is a string, also when it looks like a number. Look at the first, the longest and the last record. Check all files at once, with the `.typ` they come from and the input of one record; page images are made only of files with findings:

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/check_typst.py letter.typ out/*.pdf --source orders.csv -- --input no=A-1001
```

## Other sources

- Word: `pandoc in.docx -t typst`, then as for Markdown. Check against the text exported from Word, not against pandoc's own output.
- LaTeX with pandoc: labels of tables land on a block, `\eqref` stays as text, `\todo` disappears.
- Images: PNG, JPEG, GIF, WebP, SVG, PDF. TIFF fails with "unknown image format".
