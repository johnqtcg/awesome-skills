---
name: typst-pdf
description: "ALWAYS load this skill first when a task mentions Typst, a .typ file or a @preview package, even for a small edit or fix: Typst compiles faulty documents without a message, so a clean compile proves nothing. It holds the script that finds what goes wrong (icons and rare characters printed as boxes, wrong fallback fonts, table rows printed over each other, content cut off or spilling onto extra pages, text lost in conversion, incomplete GB/T 7714 entries) and tested remedies. Covers creating, editing, fixing, checking and upgrading .typ documents, converting Markdown, LaTeX, CSV or JSON to Typst, theses, slides, invoices, labels, 公文 (用 Typst 排版 / 写论文 / 做报告 / 做幻灯片 / 批量生成 PDF / 检查漏字和字体 / 旧模板升级 / 编译报错). NOT for Markdown-to-PDF without Typst, Word or PowerPoint files, LaTeX that stays LaTeX, or editing an existing PDF."
compatibility: "Typst 0.13 or later, Python 3.9 or later; poppler (pdftotext, pdftohtml, pdftoppm) for the checks on the PDF. Fonts measured on macOS only."
allowed-tools: Read, Write, Edit, Bash(typst --version), Bash(typst compile *), Bash(typst fonts), Bash(typst fonts *), Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/check_typst.py *), Bash(python3 -I ${CLAUDE_SKILL_DIR}/scripts/check_typst.py *)
---

# Typst PDF

You already know Typst's syntax. What goes wrong is different: Typst compiles many faulty documents without a message. In test runs of this skill's tasks, files with prices printed over each other, names printed as boxes and lost text were all handed over as "compiled without errors". So a clean compile proves nothing here. Four gates replace it.

## Quick Reference

| If you need to… | Go to |
|---|---|
| Start a new document | §Gates 1–2, then §Start of a document |
| Check a finished .typ or .pdf | §Gate 3 and §Gate 4 |
| Convert Markdown, CSV, JSON or Word | `references/conversion-and-data.md` |
| Fix a compile error or upgrade an old document | `references/version-upgrade.md` |
| Know what to report | §Output Contract |

## Mandatory Gates

Run them in order. A failed gate blocks the next one.

### 1) Version

```bash
typst --version
```

- **Not found → STOP.** Report `Not available in this environment` with the install command for the user's system: macOS `brew install typst`, Windows `winget install --id Typst.Typst`, Linux `snap install typst`, any system with Rust `cargo install --locked typst-cli`. Installing changes the user's machine, so leave it to them. You may still write the `.typ` file, marked as not compiled. If typst is installed but not on PATH, put its path in front of the command of Gate 3: `TYPST_BIN=/path/to/typst python3 …`.
- **Older than 0.13:** the preamble below does not compile. Ask whether an upgrade is possible before you write for the old version.
- Never run `typst info`: it prints proxy addresses including passwords. `typst watch` never returns.

### 2) Requirement list

Before you write markup, turn the request into lines that can each be looked up on a page. This list is what Gate 4 compares with; without it, a wrong position goes unnoticed.

```text
- 126 badges, 10 per page, one per person in attendees.csv, ordered by company
- seat number at the bottom right of every badge
- long company names complete, not cut off
```

If two readings lead to different documents and the choice is hard to undo (paper size of a print run, edition of a citation standard), ask. Otherwise choose, and state it under Assumptions. If the source contradicts itself or the request, report it; never correct data silently.

### 3) Check script

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/check_typst.py report.typ --source data.csv --pages 12
```

It compiles the file, writes `report.pdf` next to it, prints the findings and saves page images. An older `report.pdf` is replaced: if the user still needs it, or you want to compare with it, copy it to another name first. Write the complete document before the first run: one run reports all problems together, so separate test files and a checker of your own are rarely worth it. All you need to run it is on this page; reading its source costs some 10,000 tokens and adds nothing. Type the command as shown, without quotes or `cd … &&`, or it needs a separate permission.

| Option | Use |
|---|---|
| `--source FILE` | repeatable; every text the PDF must contain: `.md .csv .json .txt .bib`, or the earlier `.pdf`. Finds a value that is missing, not one that stands in the wrong row |
| `--ignore REGEX` | repeatable; source text that is not printed as it stands: notes, citation keys, LaTeX formulas |
| `--pages N` | the expected number of pages |
| `--zoom 3,10-12` | these pages as large images too, for small type and exact positions |
| `letter.typ out/*.pdf` | many finished files at once, made from this `.typ`; without it their fonts stay unchecked (exit 3) |
| `-- --root .. --input no=7` | everything after `--` goes to `typst compile` |

- **Exit 0:** nothing found. **1:** findings. **2:** compilation failed. **3:** a check could not run.
- Fix every finding, or name the reason why it is intended. Each one names the section with the remedy.
- After exit 3 the result is at best "partially checked".

### 4) Look at the pages

Open every image the script lists with Read, and go through the requirement list line by line: met on which page? The script cannot see positions, order, alignment, empty areas, a wrong picture, text covered by a shape, values that belong to another record, or wrapped lines that read like new items. With many similar items look at the first, the longest and the last one, and compare each with its row in the data. The overview images are small: when a line depends on small type or an exact position, run Gate 3 with `--zoom` for that page.

**STOP before you answer:** was the file edited after the last run of Gate 3 or 4? Then run them again. Never report a page as checked that you did not open.

## Start of a document

Every line prevents a fault that Typst does not report. Remove what does not apply; for English documents drop `lang`, `region`, the Chinese fonts and the indent.

<!-- check: bare; ok -->
```typ
#set page(paper: "a4", margin: 2.5cm, numbering: "1 / 1")
#set text(font: ((name: "Libertinus Serif", covers: "latin-in-cjk"), "Songti SC", "PingFang SC"), lang: "zh", region: "cn", size: 11pt)
#set par(justify: true, first-line-indent: (amount: 2em, all: true))
#set heading(numbering: "1.1") // leave out when the headings carry their own numbers
#show raw: set text(font: ("Menlo", "PingFang SC"))
#show math.equation: set text(font: ("New Computer Modern Math", "Songti SC"))
#show emph: set text(font: ("Libertinus Serif", "Kaiti SC"))
#show figure: set block(breakable: true)
#show figure.where(kind: table): set figure.caption(position: top)
#show table: set par(justify: false)
#show table.cell.where(y: 0): strong
```

The fonts are those of macOS. Elsewhere choose from `typst fonts`; the table in `references/chinese-typesetting.md` lists usual names.

## Faults seen in real runs

**Position on a card.** Containers without a width shrink to their content, so the element lands somewhere else on every card.

<!-- check: left of 200 "A-12" -->
```typ
// BAD
#rect(width: 85mm, height: 54mm)[#grid(rows: (1fr, auto), [陈一], align(right)[A-12])]
```

<!-- check: ok; right of 250 "A-12" -->
```typ
// GOOD
#rect(width: 85mm, height: 54mm)[陈一 #place(bottom + right)[A-12]]
```

**Long identifiers.** One value of 380 was too long for its column and covered five others, on page 10.

<!-- check: finding "overlapping text" -->
```typ
// BAD
#table(columns: (3cm, 2cm), [6ES7214-1AG40-0XB0+6ES7223-1BL32-0XB0], [¥ 1,280.00])
```

<!-- check: ok -->
```typ
// GOOD: the column follows its longest value
#table(columns: (auto, 1fr), [6ES7214-1AG40-0XB0+6ES7223-1BL32-0XB0], [¥ 1,280.00])
```

**Text pasted as markup.** `<name>` and `// …` vanish, `\t` loses its backslash. Generated text belongs in strings.

<!-- check: no text "<name>"; no text "注意" -->
```typ
// BAD
参数 <name> 必填 // 注意
```

<!-- check: ok; text "参数 <name> 必填 // 注意" -->
```typ
// GOOD
#"参数 <name> 必填 // 注意"
```

**Totals.** Floats round; CSV cells are strings, and `"2" * 3` is `"222"`.

<!-- check: text "0.30000000000000004" -->
```typ
// BAD
#(0.1 + 0.2)
```

<!-- check: ok; text "59.70" -->
```typ
// GOOD: compute in the document, from strings
#(int("3") * decimal("19.90"))
```

**Report.** The bad version was written about the badges with the misplaced seat numbers.

```text
BAD   编译无报错。渲染了第 1、5、13 页做了目视检查，版式正常。
GOOD  检查脚本：0 项发现，attendees.csv 的每个值都能在 PDF 里找到。看过第 1、5、13 页：座位号都在右下角，姓名、公司、座位与各自那一行一致。其余 10 页只由脚本检查，它查不出位置，也查不出座位配错人。
```

## References (load selectively)

| File | Load when | Content |
|---|---|---|
| `references/chinese-typesetting.md` | the document has Chinese text and needs more than the preamble: other fonts, rare characters, 一、（一） headings, 第 X 页 共 Y 页, 公文 | font names by system, emphasis, indents, numbering, GB/T 9704 page |
| `references/tables-and-layout.md` | tables longer than a page, cards or labels, several items in one cell, fixed heights, long code or URLs, columns, slides | how each layout fails without a message, and the remedy |
| `references/academic.md` | papers and theses: numbers per chapter, lists of figures, appendix, GB/T 7714 | tested rules, and what the built-in citation styles leave out |
| `references/conversion-and-data.md` | the content comes from Markdown, Word, CSV or JSON; LaTeX formulas; amounts, 大写金额; one PDF per record | pandoc command that keeps all text, formulas without a converter, decimal totals, amounts in Chinese capitals, encodings |
| `references/version-upgrade.md` | a compile error, a document written for an older version, an old package | message → new form, changes without an error, packages that no longer compile |

## When a tool is missing

| Missing | Still do | Report as not checked |
|---|---|---|
| typst | write the `.typ`; check an existing PDF with the script | compilation, layout, everything seen on a page |
| poppler | Gates 1, 2 and 4: the script still compiles and makes page images | fonts, boxes, overlaps, text outside the page, comparison with the source |
| a font | choose another from `typst fonts`, and say which one was replaced | – |
| network | versions of `@preview` packages already in the cache | packages that could not be loaded |

## Output Contract

Answer in the user's language, conclusion first, in this order. Leave out a field only when it is empty.

1. **Result** — complete (已完成), partially checked (部分核对) or failed (失败); number of pages
2. **Files** — PDF, `.typ`, data used
3. **Requirements** — the list from Gate 2: met on page N / not met / changed, and why
4. **Check** — command, exit status, findings left and why each is intended
5. **Pages viewed** — which ones, of how many
6. **Not run** — what was not checked; `Reason: …`; `Reproduce: <command>`
7. **Assumptions** — choices the user did not make: fonts, paper size, edition of a standard
8. **Open points** — errors noticed in the source and left as they are

## Working with other skills

Hand over instead of stretching this skill: Markdown to PDF when nobody asked for Typst (`macos-md-to-pdf-cjk`), Word files (`docx`), wording and structure of the text itself (`tech-doc-writer`). They may write the content first; this skill then takes the finished text as `--source`.
