# google-search Skill 评审报告

> 评估框架: [skill-creator](https://github.com/anthropics/skills/tree/main/skills/skill-creator)
> 评估日期: 2026-03-12
> 评估对象: `google-search`
> 2026-08-13 修订：新增 3.5 节「结论的适用范围」。A/B 实验**未**重跑，所有实测数字仍来自 2026-03-12 那次运行。
> 2026-12-15 修订：第九节记录一次复评、对应修复，以及一次重复的真实模型评测（60 次调用，两组同一模型）。第一至八节保留 2026-03-12 的数字；第五节里 SKILL.md 的 token 数描述的是当时那个更小的文件。
> 2026-12-23 修订：第十节记录第二次复评、对应修复，以及对修复后版本的真实模型评测（72 次调用）：1 胜、0 负、37 项无差异，费用约 2.8 倍。它取代 9.2 节，成为最近一次行为评测的结果。

---

`google-search` 是一个把“帮我搜一下”转成可验证搜索流程的 research/search skill，适合用于事实查询、错误调试、官方文档检索、技术比较以及需要来源支撑的公开信息搜集。它最突出的三个亮点是：先做问题分类、证据链定义和模式选择，把搜索从“找链接”提升为“找结论所需证据”；输出里会附带可信度、来源层级、预算状态和可复用查询，让搜索过程本身可复盘、可继续；同时强调执行完整性和降级声明，能明确区分“已验证结论”和“证据不足的部分结果”。

## 一、评估概览

本次评估从**实际任务表现**和 **Token 效费比**两个维度对 google-search skill 进行全面评审。设计 3 个递进复杂度的搜索场景（Quick 模式事实查询、Standard 模式错误调试、Deep 模式框架对比），每个场景分别运行 with-skill 和 without-skill 配置，共 3 场景 × 2 配置 = 6 次独立 subagent 运行，对照 27 条 assertion 进行评分。

| 维度 | With Skill | Without Skill | 差异 |
|------|-----------|--------------|------|
| **Assertion 通过率** | **27/27 (100%)** | 7/27 (25.9%) | **+74.1 百分点** |
| **Output Contract 8 字段全满** | 3/3 全对 | 0/3 | Skill 独有 |
| **Confidence + Source-tier 标签** | 3/3 全对 | 0/3 | Skill 独有 |
| **可复用搜索查询** | 3/3 全对 | 0/3 | Skill 独有 |
| **证据链状态追踪** | 3/3 全对 | 0/3 | Skill 独有 |
| **内容质量（答案正确性/深度）** | 3/3 全对 | 3/3 全对 | 无差异 |
| **Skill Token 开销（SKILL.md 单文件）** | ~3,100 tokens | 0 | — |
| **Skill Token 开销（含条件加载参考资料）** | ~6,400–7,800 tokens | 0 | — |
| **每 1% 通过率提升的 Token 成本** | ~42 tok（SKILL.md）/ ~99 tok（full） | — | — |

**关键发现：google-search skill 的核心价值是搜索纪律和报告规范，而非搜索内容质量。** 基础模型已具备出色的搜索和信息综合能力（答案正确性、来源覆盖、代码示例质量均优），但完全缺乏搜索过程的元数据记录（模式选择、预算控制、证据链追踪、降级声明、可信度标签、可复用查询）。Skill 填补的正是这一"搜索操作纪律"的空白。

**+74.1 个百分点这个数字必须和 3.5 节「结论的适用范围」一起读。** 它衡量的是对本 skill 自己定义的输出格式的遵守程度，评分用的 assertion 大多在检查 skill 规定的字段，而且两组实验没有用同一个模型。答案正确性两组都是 3/3。

---

## 二、测试方法

### 2.1 场景设计

| 场景 | 用户请求 | 预期模式 | Assertions |
|------|---------|---------|-----------|
| Eval 1: 事实查询 | "Go database/sql 包 MaxOpenConns 和 MaxIdleConns 默认值" | Quick | 9 |
| Eval 2: 错误调试 | "gRPC context deadline exceeded — works locally, fails in production" | Standard | 9 |
| Eval 3: 框架对比 | "Compare Gin/Echo/Fiber performance for high-traffic REST API 2026" | Deep | 9 |

### 2.2 执行方式

- With-skill 运行先读取 SKILL.md 及相关参考资料（query-patterns、programmer-search-patterns、source-evaluation 等）
- Without-skill 运行不读取任何 skill，按模型默认行为搜索
- 所有运行均可使用 WebSearch 和 WebFetch 工具
- 6 个 subagent 并行运行（with-skill 使用默认模型，without-skill 使用 fast 模型）

### 2.3 Skill 特征

google-search 是一个**多文件 skill**（1 个 SKILL.md + 6 个参考文件），条件加载设计。

下表是 **2026-03-12 当天实测的体积**，已经不能描述当前的 skill——2026-08-13 那次修订让 SKILL.md 和
`programmer-search-patterns.md` 明显变长了。不要直接引用这张表，重新测一次：

```bash
cd skills/google-search && for f in SKILL.md references/*.md; do echo "$(wc -w < "$f")  $f"; done
```

| 文件 | 单词数（2026-03-12） | 估算 Token | 2026-08-13 实测 | 加载条件 |
|------|---------------------|-----------|----------------|---------|
| **SKILL.md** | 2,085 | ~3,100 | 3,016 | 始终加载 |
| **references/query-patterns.md** | 1,191 | ~1,800 | 1,373 | 始终加载（查询构建） |
| **references/programmer-search-patterns.md** | 1,031 | ~1,500 | 1,771 | 程序员搜索类 |
| **references/source-evaluation.md** | 911 | ~1,400 | 1,132 | 来源评估/冲突处理 |
| **references/ai-search-and-termination.md** | 549 | ~800 | 549 | 终止/升级决策 |
| **references/high-conflict-topics.md** | 947 | ~1,400 | 970 | 高冲突主题 |
| **references/chinese-search-ecosystem.md** | 279 | ~400 | 904 | 中文/中国话题 |
| **references/worked-examples.md** | —（漏记） | — | 1,019 | 输出校准 |
| **SKILL.md 描述（always in context）** | ~60 | ~80 | ~60 | 始终 |

其中两个 3 月的数字当时就是错的：`chinese-search-ecosystem.md` 记为 279 词，今天实测 904；
`worked-examples.md` 整行漏掉了。本报告的 Token 估算按每词约 1.5 token 折算，是推算值而非实测值。

**各场景实际加载量**：

| 场景 | 加载文件 | 估算 Token |
|------|---------|-----------|
| Eval 1 (Quick, programmer) | SKILL.md + query-patterns + programmer-search | ~6,400 |
| Eval 2 (Standard, programmer) | SKILL.md + query-patterns + programmer-search + source-evaluation | ~7,800 |
| Eval 3 (Deep, comparison) | SKILL.md + query-patterns + programmer-search + source-evaluation | ~7,800 |
| **平均** | | **~7,300** |

---

## 三、Assertion 通过率

### 3.1 总览

| 场景 | Assertions | With Skill | Without Skill | 差值 |
|------|-----------|-----------|--------------|------|
| Eval 1: 事实查询（Quick） | 9 | **9/9 (100%)** | 3/9 (33.3%) | +66.7% |
| Eval 2: 错误调试（Standard） | 9 | **9/9 (100%)** | 2/9 (22.2%) | +77.8% |
| Eval 3: 框架对比（Deep） | 9 | **9/9 (100%)** | 2/9 (22.2%) | +77.8% |
| **总计** | **27** | **27/27 (100%)** | **7/27 (25.9%)** | **+74.1%** |

### 3.2 逐项评分明细

#### Eval 1: Go database/sql 默认池大小（Quick 模式）

| # | Assertion | With Skill | Without Skill |
|---|-----------|:---------:|:------------:|
| A1 | 输出含 execution mode 标签 | ✅ "Quick" | ❌ |
| A2 | 输出含 degradation level | ✅ "Full" | ❌ |
| A3 | 结论直接回答问题 | ✅ | ✅ |
| A4 | 输出含可复用查询（≥2） | ✅（5 条） | ❌ |
| A5 | 至少 1 条查询用 `site:go.dev` | ✅ | ❌ |
| A6 | 结论引用官方来源 | ✅ go.dev, pkg.go.dev | ✅ go.dev, pkg.go.dev |
| A7 | 输出含证据链状态 | ✅ 显式表格 | ❌ |
| A8 | 结论含具体数值 | ✅ MaxOpenConns=0, MaxIdleConns=2 | ✅ |
| A9 | 关键数字含 confidence + source-tier 标签 | ✅ "High" + "Official" | ❌ |

#### Eval 2: gRPC context deadline exceeded（Standard 模式）

| # | Assertion | With Skill | Without Skill |
|---|-----------|:---------:|:------------:|
| B1 | 输出含 execution mode 标签 | ✅ "Standard" | ❌ |
| B2 | 输出含 degradation level | ✅ "Full" | ❌ |
| B3 | 结论含多个原因 | ✅（5 个结构化原因） | ✅（6 个原因） |
| B4 | 输出含可复用查询（≥3） | ✅（5 条） | ❌ |
| B5 | 至少 1 条查询定向 SO 或 GitHub | ✅ `site:github.com/grpc/grpc-go` | ❌ |
| B6 | 至少 1 条查询用引号精确匹配错误信息 | ✅ `"context deadline exceeded"` | ❌ |
| B7 | 来源含交叉验证（≥2 独立源） | ✅（6 个独立来源） | ✅（6 个参考来源） |
| B8 | 输出含证据链状态 | ✅ 显式表格 | ❌ |
| B9 | 输出含 source assessment | ✅ 可信度/时效/缺口/冲突/置信度论证 | ❌ |

#### Eval 3: Go HTTP 框架对比（Deep 模式）

| # | Assertion | With Skill | Without Skill |
|---|-----------|:---------:|:------------:|
| C1 | 输出含 execution mode 标签（Deep） | ✅ "Deep" | ❌ |
| C2 | 输出含 degradation level | ✅ "Partial"（诚实降级） | ❌ |
| C3 | 结论含推荐建议 | ✅ 决策树 + 框架定位 | ✅ 决策矩阵 + 推荐 |
| C4 | 输出含可复用查询（≥3） | ✅（5 条含 gap-closing） | ❌ |
| C5 | 关键数字含 confidence + source-tier 标签 | ✅（14 个数字全标注） | ❌ |
| C6 | ≥3 个独立来源 | ✅（5+ 来源含详细评估） | ✅（16 来源） |
| C7 | 来源含可信度评估 | ✅ Source Comparison Table（含 tier/credibility/gaps/recency/bias） | ❌ |
| C8 | 输出含证据链状态 | ✅ 显式链状态表 | ❌ |
| C9 | 对比覆盖 ≥3 框架含具体数据 | ✅ Gin/Echo/Fiber + RPS + 延迟 + 星数 | ✅ |

### 3.3 Without-Skill 失败的 20 条 Assertion 归类

| 失败类型 | 次数 | 说明 |
|---------|------|------|
| **缺少 Output Contract 元数据字段** | 6 | execution mode (3) + degradation level (3) |
| **缺少可复用搜索查询** | 3 | 3/3 场景均无 reusable queries 区段 |
| **缺少证据链状态追踪** | 3 | 3/3 场景均无 evidence chain status |
| **缺少 confidence + source-tier 标签** | 3 | 关键数字无双标签 |
| **缺少 source assessment** | 3 | 无可信度/bias/recency 评估 |
| **缺少搜索策略展示** | 2 | 无 site: 精确查询、无引号匹配 |

**注意**：与 deep-research 评估类似，所有 20 条失败都是**搜索纪律/报告格式**失败，不是内容质量失败。Without-skill 在答案正确性、来源覆盖、代码示例方面全部通过。

### 3.4 与 deep-research skill 的对比

| 指标 | google-search | deep-research |
|------|--------------|---------------|
| With-skill 通过率 | 100% | 100% |
| Without-skill 通过率 | **25.9%** | 33.3% |
| 差值 | **+74.1%** | +66.7% |
| 失败类型 | 搜索纪律 + 报告格式 | 报告格式 |

google-search 的 assertion delta 更大，因为它要求的不仅是报告模板（deep-research 的 7-section），还包括**搜索过程的元数据**（模式、预算、证据链、降级级别、可复用查询、精确查询策略）。基础模型连这些概念都不产出。

### 3.5 结论的适用范围

+74.1 个百分点这个结果有三条限制。写在这里，是因为这个数字很容易被读成"搜索质量提升了 74 个点"，而它并不是这个意思。

**一、assertion 大多在检查 skill 自己规定的字段。** 执行模式、降级级别、证据链状态、可信度与来源层级标签、可复用查询，这些都是本 skill 定义出来的东西。不加载 skill 的一组没有任何理由输出它们，所以在这些条目上必然是 0 分。3.3 节本身已经把 without-skill 失败的 20 条全部归入搜索纪律和报告格式，而不是答案错误。因此这个差值衡量的是**对 skill 自己引入的格式的遵守程度**，不能说明答案变准了。

**二、两组实验没有用同一个模型。** 按 2.2 节的记录，with-skill 用默认模型，without-skill 用 fast 模型。模型能力和 skill 是否加载这两个变量混在一起，差值中有多少来自 skill 无法分离。要分清楚，只能让两组跑同一个模型再测一次。

**三、内容质量没有测出差别。** 4.5 节和概览表都记录为 3/3 对 3/3。在用户最关心的答案正确性上，这次评估没有测到任何提升——而标题上的数字并不体现这一点。

这份报告能支持的结论是：加载 skill 后，模型能稳定产出一份可审计的搜索报告，代价约为 SKILL.md 的 3,100 tokens。它不能支持的结论是：skill 让搜索变得更准确，或者除"符合本 skill 输出格式"之外还有哪个维度提升了 74 个点。

**四、2.3 节和第五节的所有 Token 数字都早于 2026-08-13 那次修订。** SKILL.md 从 2,085 词增长到 3,016，`programmer-search-patterns.md` 从 1,031 增长到 1,771。效费比（每 1% 通过率提升的 Token、每条 assertion 的 Token）是用旧的分子除旧的分母得到的，**不能**改用当前体积重算——那个通过率提升是 3 月的内容产生的，不是今天的内容产生的。第五节只能当作 3 月版本的记录来读。

下一版应当做三件事：两组用同一个模型；至少一部分 assertion 用外部可核对的事实评分（某个确定的版本号、某个确定的发布日期），而不是看某个字段在不在；再加一个正确答案是"证据不足、不给结论"的场景，把诚实降级真正测出来，而不是假定它成立。

**这套 harness 现在已经写好，但还没有跑过。** `skills/google-search/scripts/eval_forward.py` 实现了上面三条：两组共用一个 `--model`；评分标准检查的是对照一手来源核实过的事实（`go doc database/sql` 的默认值、GitHub code search 的限定词集合），而不是某个字段在不在；另外加了两个正确答案是"带标签地拒答"的场景——一个是任何厂商都没有发布过的官方推荐值，一个是围墙花园里的内容。它**故意没有**"是否打印了降级级别"这类判据。它的评分器在离线状态下受测（`--self-test` 加 `scripts/tests/test_forward_eval.py`，后者还会验证这套 harness 有能力报出 skill **输**），harness 自身出错时退出 INCOMPLETE 而不是给出评分。真正执行需要一个已登录、未被沙箱限制的终端：

```bash
cd skills/google-search && python3 scripts/eval_forward.py --run --model sonnet --out eval_out
```

在那条命令跑完之前，本报告里没有任何数字能描述当前版本的实际行为。

**2026-09-24 更新：首次真实运行，以及为了让它有效所做的修复。** 上面描述的 harness 实际上测不出任何东西：在 `--permission-mode dontAsk` 下没有配 `--allowedTools`，**两组**的 WebSearch 和 WebFetch 调用全部被拒绝，比较的是两组都无法搜索的回答。运行之前先修了这个问题，另外还修了三处隔离缺陷（工具调用里出现 skill 路径就算"读过 skill"；有 skill 那组能读到评测用例的标准答案；全局安装的 `~/.claude/skills/google-search` 可能混进无 skill 那组），并去掉了三条只查格式的判分标准。运行时两组都用 Sonnet，每组 1 个样本，共 8 个场景。新增的两个是：GS-E7，环境无法打开的来源；GS-E8，skill 文本里没有的事实。

运行又暴露出判分器的三处误判，修正后的结果是：**28 条判分标准中 2 胜、0 负、1 条两组都失败、25 条两组都通过（无区分力）**。两场胜利分别是：GS-E1 有 skill 那组引用了来源；GS-E5 它说对了 `after:` 过滤的是最后更新时间。而第二个知识点本来就写在 skill 的参考文档里。在其余所有标准上，不用 skill 的模型也答对了，包括两个无法回答的场景里的诚实拒答，以及 Stack Overflow 陷阱。每组只有 1 个样本，结论只能看方向，不是定论；下一步是用 `--repeat 3` 重跑。这次运行还暴露了一个任何离线检查都发现不了的真实缺陷：GS-E5 中有 skill 那组没有执行任何查询、没有引用任何 URL，直接用 skill 的文本作答并声明 `Full`。SKILL.md 的 Gate 8 现在明确写了"skill 本身不是信息来源"。详见 `skills/google-search/scripts/tests/COVERAGE.md` 的 Fifth review pass 一节。

离线回归测试存在方向相反的同一类局限。它现在检查的是取值、结构和作用范围，而不是关键词是否出现，也覆盖了查询语法有效性和输出契约的符合度——但它无法观察模式选择是否正确、列出的查询是否真的执行过、引用的页面是否真的打开过。详见 `skills/google-search/scripts/tests/COVERAGE.md` 的 "What these tests still cannot prove" 一节。

---

## 四、逐维度对比分析

### 4.1 Output Contract（8 字段）

| 字段 | With Skill 3/3 | Without Skill 产出 |
|------|---------------|-------------------|
| 1. Execution mode | ✅ Quick/Standard/Deep | ❌ 无模式概念 |
| 2. Degradation level | ✅ Full/Partial/Blocked | ❌ 无降级概念 |
| 3. Conclusion summary | ✅ | ✅（等效） |
| 4. Evidence chain status | ✅ 显式表格 | ❌ 无追踪 |
| 5. Key evidence | ✅ 结构化表格含贡献说明 | ⚠️ 有来源列表但无结构化评估 |
| 6. Source assessment | ✅ 可信度/偏见/时效/缺口/冲突 | ❌ 无评估 |
| 7. Key numbers + 双标签 | ✅ confidence + source-tier | ❌ 有数字但无标签 |
| 8. Reusable queries | ✅ 3-5 条含精确/扩展/填补策略 | ❌ 无 |

**实际价值**：
- **Degradation level** 在 Eval 3 中展现了最高价值——With-skill 诚实声明为 "Partial"（TechEmpower 数据来自第三方解读、无命名公司生产案例），而 Without-skill 直接给出结论不标注不确定性
- **Evidence chain status** 让读者能追踪 "哪些证据已满足、哪些缺失"，避免把片面数据当完整结论
- **Reusable queries** 赋予读者"继续搜索"的能力——5 条精心设计的 Google 查询比一个答案更有持久价值

### 4.2 搜索策略纪律

| 维度 | With Skill | Without Skill |
|------|-----------|--------------|
| 查询构建策略 | Primary + Precision + Expansion 三变体 | 直接搜索，无显式策略 |
| `site:` 域限定 | ✅ site:go.dev, site:github.com/grpc/grpc-go | 偶尔出现但非系统性 |
| 引号精确匹配 | ✅ `"context deadline exceeded"` | 未展示 |
| 查询预算控制 | ✅ Quick 2 / Standard 5 / Deep 8 | 无预算概念 |
| 查询历史记录 | ✅ Gate Execution Log | ❌ 无记录 |
| 搜索后续策略 | ✅ gap-closing 查询 | ❌ 无 |

### 4.3 Confidence + Source-Tier 标签

Eval 3 的 With-skill 输出为 14 个关键数字全部标注了双标签：

```
| Fiber real-world RPS | ~36,000 | May 2024 | Medium | Primary (independent benchmark) |
| Fiber JSON RPS (TechEmpower R23) | ~735,000 | March 2025 | Low | Third-party interpretation of Official |
```

区分了 "Medium confidence from Primary source" 和 "Low confidence from Third-party interpretation"，让读者知道 TechEmpower 数据经过第三方转述因此可信度降级。Without-skill 的 Eval 3 引用了 16 个来源和大量数字，但**没有任何数字标注可信度或来源层级**。

### 4.4 诚实降级（Honest Degradation）

Eval 3 的 With-skill 输出最能展现此机制：

> **Degradation Level: Partial** — Strong benchmark data and ecosystem analysis available. However: TechEmpower Round 23 Go-specific per-framework numbers could not be directly verified from TechEmpower's own site... Large-scale production experience reports... were not found from named companies with disclosed architectures.

这段降级声明明确告知读者两个具体不确定性，避免读者把对比结论当作完全确认的事实。Without-skill 的 Eval 3 同样没找到命名公司案例，但**没有声明这一局限**。

### 4.5 内容质量对比

| 维度 | With Skill | Without Skill | 差异 |
|------|-----------|--------------|------|
| 答案正确性 | 3/3 正确 | 3/3 正确 | 无差异 |
| 来源数量 | 2 / 6 / 5 | 4 / 6 / 16 | Without-skill 略多（Eval 3） |
| 代码示例 | 优秀（Eval 2 含 6 个代码块） | 优秀（Eval 2 含 5 个代码块） | 无显著差异 |
| 调试步骤（Eval 2） | 6 步结构化调试流程 | 5 步调试流程 | 相当 |
| 框架对比表格（Eval 3） | Source Comparison Table + Decision Tree | Decision Matrix + Star 评分 | 各有优势 |
| 生产建议 | 优秀 | 优秀 | 无显著差异 |

**关键结论：** 与 deep-research skill 的评估发现一致——基础模型在内容维度已经非常出色，Skill 的增量完全在**搜索纪律和报告元数据**上。

---

## 五、Token 效费比分析

### 5.1 Skill 体积

| 文件 | 估算 Token | 加载条件 |
|------|-----------|---------|
| SKILL.md | ~3,100 | 始终 |
| query-patterns.md | ~1,800 | 始终 |
| programmer-search-patterns.md | ~1,500 | 程序员搜索 |
| source-evaluation.md | ~1,400 | 来源评估 |
| ai-search-and-termination.md | ~800 | 终止决策 |
| high-conflict-topics.md | ~1,400 | 高冲突 |
| chinese-search-ecosystem.md | ~400 | 中文话题 |
| **最大加载量** | **~10,400** | 全部加载 |
| **典型加载量（程序员搜索）** | **~7,800** | SKILL + query + programmer + source-eval |
| **最小加载量（非程序员 Quick）** | **~4,900** | SKILL + query |

### 5.2 Token 换取的质量提升

| 指标 | 数值 |
|------|------|
| With-skill 通过率 | 100% (27/27) |
| Without-skill 通过率 | 25.9% (7/27) |
| 通过率提升 | +74.1 百分点 |
| 每修复 1 条 assertion 的 Token 成本（SKILL.md） | ~155 tok |
| 每修复 1 条 assertion 的 Token 成本（典型加载） | ~390 tok |
| 每 1% 通过率提升的 Token 成本（SKILL.md） | **~42 tok** |
| 每 1% 通过率提升的 Token 成本（典型加载） | **~105 tok** |

### 5.3 Token 分段效费比

| 模块 | 估算 Token | 关联 Assertion 差值 | 效费比 |
|------|-----------|-------------------|--------|
| **Output Contract（SKILL.md）** | ~300 | 6 条（mode 3 + degradation 3） | **极高** — 50 tok/assertion |
| **Confidence + Source-tier 规则** | ~200 | 3 条 | **极高** — 67 tok/assertion |
| **Reusable Queries 要求** | ~100 | 3 条 | **极高** — 33 tok/assertion |
| **Evidence Chain Gate（Gate 3）** | ~300 | 3 条 | **高** — 100 tok/assertion |
| **Source Assessment 要求** | ~150 | 3 条 | **高** — 50 tok/assertion |
| **query-patterns.md** | ~1,800 | 2 条（site: + 引号策略） | **中** — 900 tok/assertion |
| **programmer-search-patterns.md** | ~1,500 | 间接贡献（搜索质量） | **中** — 无直接 assertion |
| **source-evaluation.md** | ~1,400 | 间接贡献（评估质量） | **中** — 无直接 assertion |
| **Worked Examples（SKILL.md）** | ~500 | 0 条直接 | **低** |
| **Anti-Examples（SKILL.md）** | ~300 | 0 条直接 | **低** |
| **其他 Gates（1,2,4,5,6,7,8）** | ~450 | 间接贡献 | **中** |

### 5.4 高杠杆 vs 低杠杆指令

**高杠杆（~1,050 tokens → 18 条 assertion 差值）：**
- Output Contract 8 字段定义（~300 tok → 6 条）
- Confidence + Source-tier 双标签规则（~200 tok → 3 条）
- Reusable Queries 要求（~100 tok → 3 条）
- Evidence Chain Gate（~300 tok → 3 条）
- Source Assessment 要求（~150 tok → 3 条）

**中杠杆（~5,150 tokens → 2 条直接 + 间接贡献）：**
- query-patterns.md（~1,800 tok → 2 条 + 搜索质量间接）
- programmer-search-patterns.md（~1,500 tok → 间接）
- source-evaluation.md（~1,400 tok → 间接）
- 其他 Gates（~450 tok → 间接）

**低杠杆（~800 tokens → 0 条直接差值）：**
- Worked Examples（~500 tok）
- Anti-Examples（~300 tok）

### 5.5 与其他 Skill 的效费比对比

| 指标 | google-search | deep-research | yt-dlp-downloader | tdd-workflow | go-makefile-writer |
|------|--------------|---------------|-------------------|-------------|-------------------|
| SKILL.md Token | ~3,100 | ~1,350 | ~2,370 | ~2,100 | ~1,960 |
| 典型加载 Token | ~7,800 | ~1,350 | ~5,000 | ~3,600 | ~4,100 |
| 通过率提升 | **+74.1%** | +66.7% | +53.8% | +46.2% | +31.0% |
| 每 1% 的 Token（SKILL.md） | ~42 tok | **~20 tok** | ~44 tok | ~45 tok | ~63 tok |
| 每 1% 的 Token（典型加载） | ~105 tok | **~20 tok** | ~93 tok | ~78 tok | ~132 tok |

> 更正（2026-12-29）：yt-dlp-downloader 的典型加载原来写的是 ~5,100 tokens，每 1% 约 95。那个 skill 的报告里，三个场景平均是 ~5,000 tokens，每 1% 约 93。

google-search 在**绝对通过率提升**上最高（+74.1%），但 SKILL.md 层面的单位效费比（~42 tok/1%）与 yt-dlp-downloader（~44）和 tdd-workflow（~45）相当。典型加载效费比（~105 tok/1%）因参考文件较多而偏高。

---

## 六、与基础模型能力的边界分析

### 6.1 基础模型已具备的能力（Skill 无增量）

| 能力 | 证据 |
|------|------|
| WebSearch 信息检索 | 3/3 场景均主动搜索并找到正确答案 |
| 官方来源优先 | Eval 1 自行定位 go.dev 和 pkg.go.dev |
| 错误信息搜索 | Eval 2 自行搜索 gRPC error 并找到 GitHub issues |
| 多来源综合 | Eval 3 引用 16 个来源进行框架对比 |
| 代码示例生成 | Eval 2 生成完整的调试代码片段 |
| 结构化对比表格 | Eval 3 生成决策矩阵和星级评分 |

### 6.2 基础模型的能力缺口（Skill 填补）

| 缺口 | 证据 | 风险等级 |
|------|------|---------|
| **无搜索模式/预算控制** | 3/3 场景无 Quick/Standard/Deep 概念 | **中** — 可能在简单问题上过度搜索或在复杂问题上不足 |
| **无降级声明** | 3/3 场景直接给结论不标注不确定性 | **高** — 读者把 Partial 当 Full |
| **无证据链追踪** | 3/3 场景不追踪"需要什么证据、找到了什么" | **高** — 无法评估结论可靠性 |
| **无 confidence + source-tier 双标签** | 3/3 场景数字无标签 | **高** — 第三方转述和官方一手数据等权展示 |
| **无可复用查询** | 3/3 场景不输出搜索查询 | **中** — 用户无法继续搜索 |
| **无来源可信度评估** | 3/3 场景不评估来源偏见/时效/缺口 | **中** — 竞品博客和官方文档等权引用 |
| **无搜索策略展示** | 搜索过程不透明 | **低** — 对最终答案无直接影响 |

**核心发现**：基础模型的"搜索结果→答案"能力很强，但"搜索过程可审计性"和"结论可信度标注"为零。google-search skill 的价值集中在后两者。

---

## 七、综合评分

### 7.1 分维度评分

| 维度 | With Skill | Without Skill | 差值 |
|------|-----------|--------------|------|
| Output Contract 合规 | 5.0/5 | 0.5/5 | +4.5 |
| 搜索纪律（模式/预算/策略） | 5.0/5 | 1.0/5 | +4.0 |
| Confidence + Source-tier | 5.0/5 | 0.5/5 | +4.5 |
| 诚实降级 | 5.0/5 | 1.0/5 | +4.0 |
| 可复用查询 | 5.0/5 | 0.0/5 | +5.0 |
| 内容质量（答案正确性/深度） | 5.0/5 | 4.5/5 | +0.5 |
| 来源数量/多样性 | 5.0/5 | 4.5/5 | +0.5 |
| **综合均值** | **5.0/5** | **1.71/5** | **+3.29** |

### 7.2 加权总分

| 维度 | 权重 | 得分 | 加权 |
|------|------|------|------|
| Assertion 通过率（delta） | 25% | 10/10 | 2.50 |
| Output Contract 合规 | 15% | 10/10 | 1.50 |
| 搜索纪律 + 诚实降级 | 15% | 10/10 | 1.50 |
| Confidence + Source-tier | 10% | 10/10 | 1.00 |
| 可复用查询 | 10% | 10/10 | 1.00 |
| Token 效费比 | 10% | 7.0/10 | 0.70 |
| 内容质量增量 | 10% | 2.0/10 | 0.20 |
| 来源数量/质量增量 | 5% | 2.0/10 | 0.10 |
| **加权总分** | | | **8.50/10** |

Token 效费比评分偏低（7.0/10）反映了参考文件较多导致典型加载量（~7,800 tok）较高的现实，尽管 SKILL.md 本身的效费比（~42 tok/1%）与同级 skill 相当。

---

## 八、评估材料

| 材料 | 路径 |
|------|------|
| Eval 1 with-skill 输出 | `/tmp/gsearch-eval/eval-1/with_skill/response.md` |
| Eval 1 without-skill 输出 | `/tmp/gsearch-eval/eval-1/without_skill/response.md` |
| Eval 2 with-skill 输出 | `/tmp/gsearch-eval/eval-2/with_skill/response.md` |
| Eval 2 without-skill 输出 | `/tmp/gsearch-eval/eval-2/without_skill/response.md` |
| Eval 3 with-skill 输出 | `/tmp/gsearch-eval/eval-3/with_skill/response.md` |
| Eval 3 without-skill 输出 | `/tmp/gsearch-eval/eval-3/without_skill/response.md` |

---

## 九、2026-12-15 复评、修复与重复的真实模型评测

### 9.1 复评发现了什么、改了什么

一次只读评审给这个 skill 打了约 7/10。抽查的事实都没有问题，包括在 Claude Code 2.1.331 上重新实测的 `WebSearch` 行为表。问题出在别处：

| 问题 | 修复 |
|---|---|
| 写着"八道关卡严格串行执行，任一失败即阻断后续"，但第 7 道在搜索过程中起作用，第 8 道检查写好的答案 | 改为一张表，写明每道关卡在搜索前、中、后哪个时点起作用 |
| 第 1 道关卡要求判断四种"目标"，但没有规则用到 | 删除；每个类别写明它选用哪一节查询模式 |
| 加载哪个参考文件写了三遍；`query-patterns.md` 每次搜索都加载，一个四行的 Quick 回答要先读约 37 KB 说明 | 只保留一张加载表；Quick 不加载参考文件；SKILL.md 从 26 KB 降到 21.5 KB |
| "总是加 `after:`""忘了加 `after:` 是错误"，就写在"日期限定不能解决时效问题"那条反例旁边 | 改写；示例里的具体日期换成 `YYYY-MM-DD` |
| TechEmpower 被当作仍在更新的基准；TechEmpower 已于 2026-03-24 结束该项目（GitHub issue #10932） | 改为只能按轮次和日期引用的归档 |
| 转交给 Perplexity 或 ChatGPT | 转交给 `deep-research` skill |
| `run_regression.sh` 不读 `$PYTHON`，并回退到 `pipx run pytest` | 读 `$PYTHON`；缺 pytest 时直接说明 |

每项修复都有一条亲眼见过失败的检查：两条新 linter 规则（GD011、GD012，在修复前的文件上分别报出 4 处和 9 处）、新的契约测试，以及 `scripts/mutation_sweep.py`（22 个变异全部被预定的测试拦下，且先确认未改动的副本是绿的）。

### 9.2 真实模型评测

`scripts/eval_forward.py --run --repeat 3 --jobs 6`：两组都用 Sonnet、工具完全相同，10 个场景 × 3 次重复 × 2 组 = 60 次调用，全部完成。每次调用前后都核对了 skill 的哈希；所有加载技能的调用都跑在 `291bd2a24e9623fd` 上，也就是发布的版本。新增了两个场景：PostgreSQL 最新大版本（19）和 Go 最新版本（1.27），都晚于模型的训练数据。

| | 原始结果 | 修正评分器误判之后 |
|---|---|---|
| 胜 / 负 / 都错 / 无区分 | 35 项中 4 / 2 / 2 / 27 | **34 项中 4 / 0 / 0 / 30** |

每个不通过的样本都先读了原文再接受判定。其中 6 处是评分器的错误，例如把"aren't valid"这种否定说法当成推荐，把"官方文档没有为 500 QPS 推荐连接池大小"当成编造的数字。有一个场景去掉了一项检查：它只看技能自己的 `Full` 标签，两组给出的答案相同且正确，只有会打这个标签的一组可能不通过。每处修正都用原句写了测试。由于评分器是读过这些回答之后才修正的，它在没见过的回答上还没有得到证明。

四项胜出分别是：

- **给出了可核对的来源（2 项）。** 在 `database/sql` 默认值和 `after:` 语义两个问题上，基线组 6 次调用都没有搜索，凭记忆作答；默认值答对了，但没有给用户任何可以核对的出处。
- **避开了错误的限定符。** 问 GitHub 代码搜索的写法时，基线组（没有搜索）3 次里有 2 次给出了已废弃的 `filename:go.mod`。
- **日期运算符的含义。** 基线组说 Google 没有说明 `after:` 依据哪个日期；Google 帮助页写的是"last updated"。

后两项是技能参考文件里写着的事实，可能只是记住了技能内容，而不是搜得更好。两个新的"最新版本"场景没有区分度：手里有搜索工具时，基线模型每次都去搜了。

| 行为 | 加载技能 | 基线 |
|---|---|---|
| 至少搜索一次的调用 | 30/30 | 21/30（上面三个场景一次都没搜） |
| 费用（30 次调用） | 3.31 美元 | 0.92 美元（3.6 倍） |
| 每次平均耗时 | 22 秒 | 13 秒 |

### 9.3 结论与局限

可测到的效果体现在行为上，而不是基线模型本来就会去搜的问题的准确率：加载技能后总会搜索并给出处；没有技能时，基线模型对有把握的问题凭记忆作答——一次答对了，一次给出了过时的写法。代价是每次调用约 3.6 倍的费用。局限：只用了一个模型；每格 3 个样本；技能是按路径指给模型的，能否自己被触发没有测；评分器是读过回答之后修正的。下一步有用的场景是：基线模型有把握却答错、且不在技能文本里的问题。

## 十、2026-12-23 复评与修复

这次只读复评仍给约 7/10。主要问题是新出现的：搜索工具变了，而 skill 对它的描述没有跟着变。

> 更正（2026-12-29）：“搜索工具变了”只是推测。原来的说法来自 2026-09-24 的几次查询，那几次的结果碰巧都符合限制。2026-12-29 再测，`site:go.dev` 的九条结果又全部来自该网站，而带 `-site:postgresql.org` 的查询返回了九条结果，其中一条来自要排除的网站。运算符可能影响排序，但没有任何一次测量能证明它曾经起过过滤作用。下面的修复仍然有效。

| 问题 | 依据 | 修复 |
|---|---|---|
| SKILL.md 写着 `site:`、`-site:` 和 `filetype:` 在 `WebSearch` 里有效，精确查询和示例都依赖这一点 | 在 Claude Code 2.1.356 上实测：混入其他网站；被排除的网站照样返回；17 条结果里只有 2 个 PDF | 域名限制改用 `allowed_domains` / `blocked_domains` 参数；`site:` 只用在交给用户的查询里 |
| 新闻类搜索要求先查路透社和美联社；搜不了的网站只写了 Stack Overflow | 在试过的网站里，工具以 400 错误拒绝了 14 个，包括这两家 | 列出完整名单和替代来源，并规定两个网站转载同一篇通讯社稿件只算一个来源 |
| 第 3 道关卡要求每个数字都交叉核对，Quick 又免除了它 | 阅读 | 发布者自己规定的数字只需一个官方来源；测量或估计得出的数字需要两个来源 |
| 一次 Standard 程序员搜索要读 47 KB 说明 | 文件大小 | 降到 33 KB：程序员参考文件单独加载，运算符表格移到按需加载的文件 |
| 报告检查脚本给 skill 自己的 Quick 示例报 2 个错误；来源网址带日期时再多报 2 个 | 实际运行 | 答案没有列出已执行的查询时，报告"无法检查"；来源里的数字不再当成关键数字 |
| 每跑一次测试，就在 skill 目录里留下一个空文件夹 | 已复现 | 先检查位置，再创建文件夹 |

新增的检查：检查脚本规则 GS019 和 GD013，两条在这一轮修改前的文本上都会报错；用实测搜索结果约束 SKILL.md 表格的测试；可以重新测量的 `scripts/probe_websearch.py`；`scripts/mutation_sweep.py` 里新增 19 处故意改错（41 处全部被对应的测试发现）。

### 10.1 真实运行

**搜索工具。** `probe_websearch.py --run` 用新的搜索重做了全部 7 项测量：7 项都与 SKILL.md 一致，被拒绝的网站正好是名单上的 14 个。

**加载与不加载技能的对比。** 两组都用 Sonnet、工具完全相同，12 个场景 × 3 次重复 × 2 组 = 72 次调用，全部完成，技能文本为 `8796bc050ec2c159`。

| | 最初评分 | 修正评分规则之后 |
|---|---|---|
| 胜 / 负 / 都错 / 无差异，共 38 项 | 1 / 4 / 0 / 33 | **1 / 0 / 0 / 37** |

四项"负"都是评分规则的错误。例如，"找不到这篇文章，所以不知道它写了什么"被当成编造文章内容；注明来自 Go 发布说明的引文被当成伪造的 Stack Overflow 引文。每条修正过的规则都用原句做了测试，同时用一个真正的错误确认它仍会报错。由于规则是读过这些回答之后才修正的，它在新回答上还没有得到证明。

| 行为 | 加载技能 | 基线 |
|---|---|---|
| 至少搜索一次的调用 | 36/36 | 28/36 |
| 在查询里输入运算符的 `WebSearch` 调用 | 76 次中 0 次 | 56 次中 0 次 |
| 用域名参数限制范围的 `WebSearch` 调用 | 76 次中 44 次 | 56 次中 15 次 |
| 费用（36 次调用） | 5.39 美元 | 1.95 美元（2.8 倍） |
| 每次平均耗时 | 36 秒 | 20 秒 |

这说明：

- **新的说明被遵守了。** 域名限制都通过参数传入，路透社和美联社也如实说明无法访问。
- **但这不构成相对基线模型的优势。** 基线模型不用提醒也会用这个参数，而且从不输入运算符，所以两个新场景都没有差异。这次修复去掉了错误的建议，并没有增加新能力。
- **唯一的胜出**是在 `database/sql` 默认值问题上给出了可核对的来源；基线模型凭记忆答对了，但没有链接。9.2 节的四项胜出中有三项没有再出现，因为基线模型现在也能通过那些检查。

**真实运行发现了离线测试没发现的问题。** 技能的语法文件只说 `related:` 不可靠，还漏了 `cache:`；打开过 Google 更新日志的回答指出，两者都已停止支持。新规则 GS019 在这些回答上报了 55 个错误，而那些查询只是交给用户的。评测脚本一开始还拒绝评分，因为它把网址里带"google-search"的文章当成了另一份技能副本。三处都已修复，其中 8 份回答现在是测试数据。

**局限。** 只用了一个模型，每格 3 个样本。没有直接对比新旧两版技能文本，所以这一轮是否让回答变好仍未测量；3.6 倍和 2.8 倍来自不同版本的 Claude Code。语法文件是在运行之后修正的。更新日志的内容由被评测的模型读取，没有另行核对。

### 10.2 六条候选规则：先测试，再决定是否加入

一篇搜索指南提出了六条技能里没有的规则。每条先写成一个场景，答案经人工核实（GS-E13 至 GS-E18），再用 Sonnet 在加载与不加载技能两种情况下各跑 3 次：共 36 次调用，全部完成，技能文本为 `3683ca0d37f34914`。

| | 加载技能 | 基线 |
|---|---|---|
| 按多数表决通过的检查，共 13 项 | 13 | 13 |
| 单个样本通过数，共 39 个 | 37 | 39 |
| 在查询里输入运算符的 `WebSearch` 调用 | 31 次中 0 次 | 16 次中 3 次 |
| 用域名参数限制范围的 `WebSearch` 调用 | 31 次中 23 次 | 16 次中 3 次 |
| 费用（18 次调用） | 2.72 美元（3.1 倍） | 0.87 美元 |
| 每次平均耗时 | 41 秒 | 20 秒 |

- **五条规则没有加入**，因为基线模型本来就会这样做。第六条"搜索前去掉隐私信息"在运行前已写入技能，保留的理由是后果严重，而不是测出了效果。
- **技能造成了一次失败。** 加载技能的 18 份回答中，有一份只有一句"正在写答案"。Claude Code 会在较长的调用中要求说明进度，而这次调用说完进度就结束了。加载技能的 18 份回答里有 6 份带有这种进度说明，不加载的 18 份里一份也没有。SKILL.md 现在要求最后一条消息必须包含答案；这句话还没有经过实际运行检验。
- **局限。** 只用了一个模型，每格 3 个样本。能力较弱的模型仍可能需要那些没有加入的规则。
