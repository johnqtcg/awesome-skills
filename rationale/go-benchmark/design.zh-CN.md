---
title: go-benchmark skill 设计解析
owner: awesome-skills maintainers
status: active
last_updated: 2026-12-29
applicable_versions: current repository version
---

# go-benchmark Skill 设计解析

`go-benchmark` 是一个专注于 Go 性能基准测试与 pprof 分析的 skill。它的核心设计思想是：**基准测试的正确性必须在测量开始之前就得到保障，因为基准一旦失真，得到的数字看起来真实，其实毫无意义。** 这就是为什么 skill 以 Hard Rules 和 Mandatory Gates 开头，而不是直接跳到代码生成。在 Go 1.26 及以上版本，这些规则还把 `for b.Loop()` 作为默认的循环写法，因为它能保证被测的调用不被编译器优化掉，并自动管理计时器。

## 1. 定义

`go-benchmark` 是一个结构化的 Go 性能工程 skill。给定源码、现有基准输出或 pprof profile，它会分类用户实际拥有的数据、判断目标是否适合做基准测试、选择合适的基准写法、按照硬性正确性规则写出或审查基准代码、解读统计输出，并且在每一次编写、审查或分析之后，都以格式一致的质量报告收尾。

## 2. 背景与问题

这个 skill 要解决的不是“开发者不知道什么是基准测试”，而是“基准代码看起来正确，却在静默地测量错误的东西”。

没有系统性指导时，基准测试失败集中在两大类：

**失真但不报错** —— 基准能编译、能运行，但测量结果无效：

| 问题 | 机制 | 为何难以发现 |
|------|------|-------------|
| `_ = result` 丢弃返回值 | 如果编译器内联了这次调用，并且确认它没有副作用，就会因为结果没有被使用而删掉整个调用 | 输出中仍然显示 ns/op，只是在测量循环开销 |
| `b.ResetTimer()` 在 loop 内 | 每次迭代都丢弃累积计时，只有最后一次迭代有效 | 输出中仍然显示 ns/op，但数值远小于实际耗时，而且会随迭代次数变化 |
| setup 代码在 loop 内 | 昂贵的一次性操作（建立 DB 连接、加载 fixture）被计入每次迭代 | ns/op 被放大；基准测量的是 setup，而不是热路径 |
| 在 Go 1.24–1.25 上使用 `b.Loop` | 循环体里的调用不会被内联，原本可以留在栈上的值可能会被分配到堆上 | `allocs/op` 里出现了生产代码中根本不存在的分配 |
| 在 `b.RunParallel` 里共用一个保存结果的变量（sink） | 所有 goroutine 都写同一个变量，基准代码自己就有 data race | 普通运行照常输出结果，只有加上 `-race` 才会报告问题 |
| 生成 profile 时没有加 `-run='^$'` | `go test -bench` 会同时运行包里的单元测试，它们的采样数据也会进入同一份 profile | 看到的“热点”可能只是测试 fixture 的 setup |
| 缺少 `-benchmem` | `B/op` 和 `allocs/op` 列不出现 | 分配回归不可见；函数看起来很快，其实悄悄积累 GC 压力 |

**统计无效** —— 基准运行正确，但从中得出的结论是错的：

| 问题 | 后果 |
|------|------|
| 对比场景只用 `-count=1` | 单次运行方差可达 ±30%；观察到的任何 delta 都可能是噪声 |
| benchstat 中 `±` > 5% | 运行噪声较大，幅度不超过这个范围的变化很难分辨出来 |
| p > 0.05 被当作显著 | 声称有改进，但在生产中可能无法复现 |
| 先跑完一个版本的全部样本，再跑另一个版本 | 两段运行之间机器状态的变化（温度、CPU 降频、后台负载）会被算成代码改动的效果 |
| 跨环境比较 | 不同机器、Go 版本或 CPU 配置的结果不可互相比较 |

对于 AI 驱动的 skill，还有第三种失败模式尤为重要：**在不确定时伪造数据。** 没有明确规则，当被要求在无数据情况下“分析性能”时，模型可能会生成听起来合理的 ns/op 估算或虚构的 flame graph 热点。这些输出看起来权威，本质上却是纯粹的推测。skill 的设计明确禁止这种行为。

## 3. 与常见替代方案的对比

| 维度 | `go-benchmark` skill | 临时基准测试 | 单独用 pprof |
|------|---------------------|-------------|-------------|
| 被测调用不被编译器消除 | Hard Rule（强制） | 取决于开发者知识 | N/A |
| timer 放置 | Hard Rule（强制） | 取决于开发者知识 | N/A |
| `-benchmem` 强制执行 | Hard Rule（强制） | 取决于开发者习惯 | N/A |
| 统计有效性指导 | 内置 | 时有时无 | N/A |
| 对比两个版本的步骤 | 预先编译两个二进制，交替运行 | 没有固定步骤 | N/A |
| 数据缺失时诚实降级 | 显式表格 | 没有规则阻止模型猜测 | N/A |
| 基准形状选择 | Scope Gate | 每次临时决定 | N/A |
| 输出一致性 | Output Contract + Auto Scorecard | 无 | 无 |
| 参考深度（模式、反模式、优化） | 5 个按需加载的 reference 文件 | 无 | 有限 |

这个 skill 不是要替代 `go test` 或 `go tool pprof`，而是填补“知道这些工具存在”和“正确使用它们并得出有效结论”之间的那一层。

## 4. 核心设计逻辑

### 4.1 Hard Rules 是第一道防线

在写任何基准代码或进行审查之前，先检查 Hard Rules。它们要防止的，是从基准输出里看不出来的错误。规则从 0 开始编号；表中的“经典循环”指 `for i := 0; i < b.N; i++`，与 `for b.Loop()` 相对：

| 规则 | 防止的问题 |
|------|----------|
| 0. 先检查工具链 —— 由 `go version` 决定循环写法 | 在 Go 1.24–1.25 上，`b.Loop` 报告实际不存在的 `allocs/op` |
| 1. 将结果赋值给 package-level `var sink T`（仅限经典循环） | 编译器把被测的调用优化掉 |
| 2. Timer 纪律 —— setup 在 `b.ResetTimer()` 之前，teardown 用 `b.StopTimer()`/`b.StartTimer()`（仅限经典循环） | setup 时间被计入测量 |
| 3. 测量时始终使用 `-benchmem` | 分配回归不可见 |
| 4. 对比场景用 `-count=10`，探索性场景用 `-count=5`，并且两个版本交替运行 | 单次运行 delta 无统计意义，机器状态的变化被误认为改动的效果 |
| 5. 不跨环境比较 | 与机器相关、不可移植的结论 |

sink 规则值得额外解释，因为它最不直观。考虑以下代码：

```go
// 看起来正确 —— 赋值给空白标识符
func BenchmarkWrong(b *testing.B) {
    for i := 0; i < b.N; i++ {
        _ = smallFunc(input)
    }
}
```

如果一个结果只被赋给 `_`，编译器可以删掉产生它的调用，但前提是已经内联了这次调用，并且确认它没有副作用。删掉之后，基准测量的就只是一个空循环。没有被内联的调用会保留，例如对 `json.Marshal` 的调用。从基准输出里看不出是哪一种情况，所以规则要求在经典循环里一律使用 sink。reference 文件里记录了一次实测，用的是一个会被内联、没有副作用的小函数：`_ =` 写法约 0.23 ns/op，和空循环一样；加上 sink 之后约 0.29 ns/op。输出仍然显示 ns/op——只是显示了错误的数字，而且如果没有空循环的数据作对照，这两个结果看起来差不多。

修复方法取决于 Go 版本，所以第 0 条规则要求先检查工具链：

```go
// Go 1.26 及以上：b.Loop 保证调用不被消除，并自动管理计时器
func BenchmarkRight(b *testing.B) {
    for b.Loop() {
        smallFunc(input)
    }
}

// 经典循环：写入 package-level 变量，调用就不会被消除
var sink Result // package-level，可以是导出或非导出的

func BenchmarkRightClassic(b *testing.B) {
    for i := 0; i < b.N; i++ {
        sink = smallFunc(input)
    }
}
```

使用 `b.Loop` 时，计时从第一次调用开始，到循环结束时停止，循环体也不会被优化掉。这样一来，第 1、2 条规则由循环写法本身保证，不再依赖作者的细心。在经典循环里，写入 package-level 变量属于可观察的行为，编译器不能删掉这次调用。这就是为什么 skill 把 sink 作为 Hard Rule #1，而不是风格偏好。

Go 1.24 之前没有 `b.Loop`。除此之外，skill 还列出了三种需要换用其他循环写法的情况：

- **在 Go 1.24–1.25 上测量分配次数。** 这两个版本的 `b.Loop` 通过禁止内联来保证调用不被消除。在 go1.25.10 上，一个很小的构造函数在 `b.Loop` 下测得 1 allocs/op，在经典循环里是 0，而生产代码根本不会产生这次额外的分配。
- **耗时不到 1 纳秒的操作。** 在做测量的那台机器上，空的 `b.Loop` 每次迭代约 1.7 ns，空的经典循环约 0.23 ns。这种情况下 skill 使用经典循环，并减去空循环的耗时。
- **并行基准。** 在 `b.RunParallel` 里，循环条件是 `pb.Next()`；如果每个 goroutine 都写同一个 package-level sink，就会产生 data race。正确的做法是每个 goroutine 先在本地累加，循环结束后再写一次结果。

**为什么不能只靠审查来发现违规？** 因为这类错误在运行时看不出来。失真的基准照样能通过编译，运行时也没有任何提示，输出看起来和有效的结果完全一样。因此 skill 在编写或审查基准之前就检查这些规则，并且优先使用本身就能避免其中两类错误的循环写法，而不是等数字已经被采信之后再回头排查。

### 4.2 三个 Mandatory Gates 在任何工作开始前运行

三个 Gate 按顺序运行，在 skill 生成任何基准代码、分析或建议之前：

```
Evidence Gate → Applicability Gate → Scope Gate
```

**Evidence Gate —— 分类用户实际拥有的数据：**

| 可用数据 | 工作模式 | Data-basis 标签 |
|---------|---------|----------------|
| 仅源码，基准还没有写 | `write` | `static analysis only` |
| 需要审查的现有基准源码 | `review` | `static analysis only` |
| 基准输出（文本） | `analyze` | `benchmark output` |
| pprof profile | `analyze` | `pprof profile` |
| 既无代码也无数据 | `none` | `none` |

这个 Gate 做两件事。第一，强制对能力进行现实评估：只有源码时，skill 可以写基准并推断可能的逃逸点，但在基准实际运行之前，无法提供真实的 ns/op 或 allocs/op 数字。第二，它提供出现在 Output Contract 中的 `data_basis` 标签，让读者清楚地知道这份回复依据的是什么。审查现有的基准代码和解读基准输出分成两行：前者只需要源码，对照 Hard Rules 检查；后者必须有输出。如果用户两样都提供了，skill 两件事都做，这时 `mode` 写用户要求的任务，`data_basis` 写最有力的那一种证据。如果既没有代码也没有数据，两个值都是 `none`：概念性的问题直接回答；如果是具体任务，就说明工作流，并询问用户手上有什么。

**Applicability Gate —— 确认目标适合做基准测试：**

并非每个函数都值得做基准测试。Gate 在以下情况停止工作流：
- 没有有意义计算的 trivial wrapper（单字段访问、常量返回）。
- 输出非确定性、没有稳定热路径可隔离的函数。

Gate 的停止消息是明确的：“No meaningful benchmark target found. [Reason]. Describe what you want to optimize and I will help identify the right approach.”（未找到有意义的基准目标。[原因]。描述你想优化的内容，我来帮你找到正确的方法。）这比生成一个会产生嘈杂、无法解读结果的基准要有用得多。

**Scope Gate —— 选择正确的基准形状：**

| 场景 | 形状 |
|------|------|
| 单函数单场景 | `BenchmarkFuncName` |
| 对比同一个包里的两种实现 | `b.Run("impl=old", ...)` / `b.Run("impl=new", ...)` + `-count=10` + `benchstat -col /impl` |
| 对比两个提交 | 每个提交编译一个测试二进制，交替运行（见 4.9） |
| O(n) 函数、输入规模影响性能 | 跨 ≥3 个输入尺寸的子基准 |
| goroutine 安全或缓存竞争的代码 | `b.RunParallel` |
| 还没有基线 | 先对运行中的程序做 profile，找出热点，再为这些热点写基准 |

这道门禁针对的是选错写法这种常见错误。例如，函数是 O(n) 的，小输入和大输入的性能特征差别很大，却只写了一个 `BenchmarkFuncName`。按不同的输入规模写子基准，才能看出耗时怎样随规模变化；只写一个基准就看不出来。

表里有两行包含决定成败的细节。如果子基准只叫 `old` 和 `new`，`benchstat` 会输出两行互不相关的结果，也没有 p 值；只有 `key=value` 形式的名称才能成为可以互相比较的列。这种写法还有一个局限：`-count=10` 会先取完一种实现的十个样本，再取另一种的，所以只适合差异明显大于噪声的情况。两种实现相差不大时，要分别编译成两个二进制，交替运行。另外，在还没有任何基准的时候，`go test -bench` 没有东西可以做 profile，所以第一份 profile 只能来自运行中的程序，或者来自先为可疑代码路径写的一个最小基准。

### 4.3 诚实降级（Honest Degradation）写在 Evidence Gate 里

一个没有明确降级规则的模型 skill 可能会用听起来合理的内容填补空白。对于性能基准测试，后果尤为有害：虚构的 ns/op 数字或伪造的 pprof 热点会产生虚假的信心，比承认不确定性更糟糕。

`go-benchmark` 在 Evidence Gate 里处理这个问题。决定工作模式和标签的那张表，同时也写明了每种数据条件下 skill 能做什么，以及用户继续追问时应该怎么回答：

| 可用数据 | 可以做的 | 用户继续追问时的回答 |
|---------|---------|---------------|
| 仅源码 | 写基准 + 通过 `-gcflags="-m"` 做静态 alloc 提示 | “我可以写基准并展示可能的逃逸点，但没有运行它们就无法给出真实的 ns/op 或 allocs/op 数字。” |
| 现有的基准源码 | 对照 Hard Rules 检查源码和运行命令，给出改好的文件 | “我可以指出这个基准违反了哪些规则，但无法告诉你改好之后会测出什么数字。” |
| 基准输出（文本） | 解读 ns/op，标记高 allocs | “我可以解读这些数字，但没有 pprof profile，我只能指出可能的热点，无法确认它们。” |
| pprof profile | 完整 Phase 3 分析 | — |
| 既无代码也无数据 | 概念性问题直接回答；具体任务则解释工作流，并询问用户有什么 | 询问用户有什么，不要猜 |

最后一行最重要。当用户说“我的服务很慢”却什么都没附上时，正确的回应是描述三阶段工作流并询问他们能分享什么——而不是推测可能的瓶颈。

**为什么不依赖模型判断？** 因为手上没有任何可读的数据时，模型说出的任何瓶颈都只是猜测。所以这张表预先规定了每种情况下该怎么回应，skill 还加了一条明确的禁令：不得编造基准数字，也不得假装读过用户没有提供的 flame graph。

### 4.4 三阶段工作流映射到数据可用性

三阶段结构（Write → Run & Profile → Analyze & Optimize）不是线性的强制序列，而是从用户拥有什么到可以做什么的映射：

- **Phase 1（Write）：** 有源码，没有运行时数据。输出：基准文件 + run 命令。不能给出真实数字。
- **Phase 2（Run & Profile）：** 提供运行基准、对比两个版本和生成 pprof profile 的精确命令。这些命令可以由 agent 直接执行，也可以交给用户去运行。
- **Phase 3（Analyze）：** 有基准输出或 pprof profile。输出：带注释的解读、热点识别、每个热点的修复建议（含前后代码片段）、next-step 命令。

这种结构防止了两种常见的错配：
- 在没有数据时跳到分析。
- 当用户已经提供了 pprof 并且想要优化指导时，还停留在 Phase 1。

Evidence Gate 决定回复从哪个阶段开始。各阶段不是在每次请求时都按顺序重新执行——它们是入口点。

frontmatter 里的 `allowed-tools` 是为 Phase 2 准备的。它预先批准了这个阶段要用的大部分命令，例如 `go test`、`go tool pprof` 和 `benchstat`；没有它的时候，每执行一条这样的命令都会弹出一次权限确认。`bash` 是特意不列入的：早期有一条规则 `Bash(bash*gc_claim_check.sh*)`，通配符紧跟在 `bash` 后面，结果连 `bash -c '<anything>'` 也会放行。所以 4.9 介绍的对比脚本在运行时需要用户批准；做这种对比要用的 `git worktree` 命令也不在清单里，同样需要批准。

### 4.5 Reference 文件按关注点拆分、按需加载

`go-benchmark` 有五个 reference 文件：

| 文件 | 内容 | 加载时机 |
|------|------|---------|
| `benchmark-patterns.md` | 循环写法的选择、用于对比的 `key=value` 命名、并行基准、多返回值的 sink、sink 对 `B/op` 的影响，以及 `b.*` API 的细节，例如 per-iteration setup/teardown、`b.SetBytes`、`b.ReportAllocs` | Phase 1：写或审查基准代码 |
| `pprof-analysis.md` | Flame graph 解读、alloc 热点模式、四种 heap 视图、对运行中的程序做 profile、mutex 和 block profile、基于 profile 的优化（PGO） | Phase 2 和 3：生成或读取 pprof profile 和 flame graph |
| `optimization-patterns.md` | 修复配方：`sync.Pool`、预分配、interface 装箱、字符串转换、逃逸分析、锁竞争 | Phase 3：分析后应用修复 |
| `benchmark-antipatterns.md` | 除主文件里的三组示例之外，更多的反例 | 扩展审查场景 |
| `benchstat-guide.md` | benchstat 输出、p 值、噪声降低、交替运行的对比、统计有效性 | 以统计严谨性分析 benchstat |

这种拆分服务于两个目标。第一，将 SKILL.md 保持在测试套件规定的行数上限之内——篇幅足以准确讲清完整的工作流，又不会长到分散重点。第二，Phase 1 请求（写基准）不必加载 pprof 分析内容，Phase 3 请求（读 flame graph）不必加载基准写作模式。每个请求只为需要的内容付费。

加载哪个文件的决定由 SKILL.md 中的明确规则做出，而不是由模型对相关性的判断做出。这与 Evidence Gate 的原则相同：确定性优先于即兴发挥。

共用的配方也只保留一份。`sync.Pool` 的配方放在 `optimization-patterns.md` 里，SKILL.md 只指向它，不再另外保留一份，以免两份内容逐渐变得不一致。

### 4.6 Output Contract 让每次回复可验证

每个 `go-benchmark` 回复必须声明四个字段：

| 字段 | 允许的值 |
|------|---------|
| `mode` | `write` \| `review` \| `analyze` \| `none` |
| `data_basis` | `static analysis only` \| `benchmark output` \| `pprof profile` \| `none` |
| `scorecard_result` | 完整的 Auto Scorecard 块；如果只是提问，没有代码、输出或 profile，则为 `N/A (nothing to score)` |
| `profiling_method` | `none` \| `cpu` \| `memory` \| `mutex` \| `block` |

缺少任何字段都视为合约违规。

Output Contract 的目的不是形式主义——而是可验证性。读者可以立即检查：“只提供了源码时，这个回复有没有声称给出了真实数字？”（由 `data_basis` 回答。）“所有适用的 Critical 项都通过了吗？”（由 `scorecard_result` 回答。）“分析使用了 CPU 分析还是内存分析？”（由 `profiling_method` 回答。）

没有合约，质量检查依赖于仔细阅读完整回复。有了合约，每次回复都会明确写出质量信号。

每个允许的值都对应某个 Gate 结果，这也是 `none` 存在的原因。如果合约没有给“既无代码也无数据”留一个值，回复就只能编一个值来满足合约。因此，单纯的提问只需要用一行写出四个字段，不附 Scorecard 块。

### 4.7 只要有可评分的内容，回复就以 Auto Scorecard 结尾

只要回复里编写了基准、做了审查或分析，就以 Auto Scorecard 结尾。它按三个层级检查这些工作：

**Critical（任何一个适用项不通过都要重做）：**
- 循环体不能被优化掉：要么使用 `for b.Loop()`，要么在经典循环里把结果赋值给 package-level sink。
- 每次测量运行都带 `-benchmem`，或者每个被测的基准都调用 `b.ReportAllocs()`。
- 计时不包含 setup。`b.Loop()` 会自动做到这一点；经典循环需要把 `b.ResetTimer()` 放在正确的位置。
- `b.RunParallel` 的循环体里没有写共享变量。

**Standard（适用项至少通过 80%）：**
- 对比基准使用 `-count=10` 或更高；探索性运行可用 `-count=5`。
- O(n) 函数跨 ≥3 个输入尺寸设有子基准。
- 对比两种实现时使用 `benchstat`。
- 明确声明 alloc 目标（如“目标：≤1 allocs/op”）。
- profile 文件以描述性方式命名，而不是保留默认名。

**Hygiene（适用项至少通过 75%）：**
- 如果函数会被多个 goroutine 调用，添加并行基准。
- 子基准名称人类可读。
- pprof 分析按名称列出 top-3 热点函数。
- 分享结果时注明环境（Go 版本、CPU、操作系统）。

分层设计是刻意的。Critical 规则防止无效测量——任何一项违规都意味着必须重做。Standard 规则防止不够严格，Hygiene 规则反映良好实践。这两层里，如果所有项都适用，允许有一项不通过；只要有一项标为 `N/A`，及格线向上取整之后，其余各项就必须全部通过。

有两项设计保证评分有实际意义：

- **检查的是性质，不是标识符。** 第一条 Critical 项问的是循环体会不会被优化掉，而不是代码里有没有一个叫 `sink` 的变量。如果硬性要求这个名字，正确的 `b.Loop()` 基准反而会不及格。
- **只评证据能够判断的内容。** 循环写法和计时器位置只能从源码看出来，`-benchmem` 和 `-count` 只能从运行命令看出来，热点名称只能从 profile 看出来。现有证据判断不了的项标为 `N/A`。Critical 项标为 `N/A` 不等于通过：如果所有 Critical 项都是 `N/A`，skill 会说明自己无法验证，并请用户提供源码文件。

2026 年 4 月对早期版本做过一次评估，共 3 个测试场景、24 项断言：With-Skill 通过率 100%，Without-Skill 通过率 46%。差距最大的是输出结构，这正是 Output Contract 和 Scorecard 要约束的内容：没有使用 skill 的三份回复里，两者都没有出现。差距最小的是解读 benchstat 输出：没有使用 skill 的模型本来就能正确判断 p 值和噪声。这次评估中哪些结论已经不再适用，见 4.10。

### 4.8 反例内联而非仅供参考

SKILL.md 直接在正文中包含三组 BAD/GOOD 代码对：

1. 经典循环中的 `_ = smallFunc(input)` vs `for b.Loop()` —— 编译器会删掉已经内联、结果又没有被使用的调用。
2. setup 在 loop 内 vs setup 在 loop 之前 —— 测量 setup 而非热路径。
3. 只运行一次 vs 与基线交替运行十次 + benchstat —— 统计上无效的 delta。

这三个是最常见的静默基准错误。它们被内联（而不是放在 reference 文件中），所以每次审查都可以直接拿传入的代码与它们对照，不必再加载其他文件。边界情况放在按需加载的 `benchmark-antipatterns.md` 里。

测试套件的 golden fixtures（BENCH-001 到 BENCH-011）记录了这些错误和相关场景。测试会检查 fixture 与 skill 文本是否一致，并在 `-race` 下运行其中的 good-practice 代码片段，但不能说明模型会怎样回答。

### 4.9 对比和 profile 都按固定步骤进行

即使基准代码写得正确，如果两个版本的运行方式很随意，结论仍然可能是错的。因此 Phase 2 规定了对比两个提交的步骤：在各自的 git worktree 里为每个提交编译一个测试二进制，再用 `scripts/run_interleaved_bench.sh` 交替运行这两个二进制。每一项要求都有原因：

- **交替运行。** 如果先跑完旧版本的所有样本，再跑新版本的所有样本，这期间机器状态的任何变化都会进入两者的差值，并被算成代码改动的效果。交替运行把这种变化分摊到两边，而且不需要增加样本。
- **ABBA 顺序。** 每一轮都换一方先跑，像缓存预热这样的短时影响就不会总是偏向同一方。
- **预先编译的二进制。** 编译时间不会混进测量窗口，worktree 也不会动到用户自己的工作目录。
- **不复用结果文件。** 如果结果文件已经存在，脚本会拒绝运行，因为 `benchstat` 按基准名称对样本分组，会把旧的运行结果混进新的对比里。

skill 还限制了可以从 `benchstat` 输出中得出什么结论。`±` 是中位数的置信区间范围，不是变异系数；`~` 要报告为“没有可测量的变化”。p 值很小只说明两组样本不同，并不说明差异来自代码改动：在一次测量中，同一个包未作任何修改的副本慢了 2.43%，p=0.000。所以要先知道机器本身的噪声有多大，才能相信一个很小的改进。

profile 同样可能在没有任何报错的情况下误导人，所以 profile 命令也有固定的规则：

- 必须加 `-run='^$'`。否则包里的单元测试也会运行，看到的“热点”可能只是测试 fixture 的 setup。
- 每条命令只指定一个包，因为当匹配模式对应多个包时，`go test` 会拒绝 profile 参数。
- profile 文件使用描述性的名称。通用的 `cpu.prof` 会被下一次运行覆盖，这时 `-diff_base` 就是拿文件和它自己比较。
- 根据问题选择 heap 视图：GC 压力看 `-alloc_objects`，仍在使用的内存看 `-inuse_space`。`alloc_space` 是进程启动以来的累计值，不是内存占用；四种视图都不是 RSS。

### 4.10 skill 通过实际运行来检验自己的建议

一个讲可信数字的 skill，首先要保证自己给出的事实是对的。它早期的几个说法在核实之后被证明是错的，例如：关闭 GC 会让 `allocs/op` 更稳定、把值转换成 `any` 一定会产生分配、从 Go 1.24 起可以不加限制地推荐 `b.Loop`。它的 profile 命令当时用的是 `./...` 这样的包匹配模式，只要匹配到多个包，`go test` 就会拒绝 profile 参数，而没有任何测试运行过这些命令。

所以回归测试会真正执行这些建议，而不只是检查文字：

- SKILL.md 和 reference 文件里的 Go 示例，只要没有标为 `BAD`，每一个都会放进单独的包里编译，其中的基准还会在 `-race` 下运行。`sync.Pool` 的写法和分片的示例也会实际运行。
- 推荐的 `go test` 命令在一个包含两个包的小模块里运行，推荐的 `benchstat` 命令在示例结果文件上运行。
- `benchmark-patterns.md` 里列出的分配次数，包括 `b.Loop` 的和 sink 的，都会在本机已有的对应工具链上重新测量。
- 每条 Hard Rule 都有一个测试，规则一旦被改反，测试就会失败。早先的测试只查找关键词，规则被改成相反的意思之后仍然能通过。

需要用到 Go 或 `benchstat` 的测试，在没有安装相应工具的机器上会跳过。

`benchmark-patterns.md`、`benchmark-antipatterns.md` 和 `optimization-patterns.md` 里的实测表格都注明了 Go 版本和平台，因为换一台机器，数值就会变化。`scripts/gc_claim_check.sh` 可以重新执行 GC 相关结论背后的测量，读者可以在自己的机器上核对。

不过，这些测试都不能说明模型真的会遵守这些规则。2026 年 4 月的评估对比了使用和不使用 skill 的回复，但测的是早期版本，当时发现的差距有一部分在现行规则下已经不存在。在编写场景中，没有使用 skill 的模型用了 `for b.Loop()`，没有写 sink；报告把这一点判为不通过，而现行规则认可这种写法。新的 A/B 脚本 `scripts/eval_ab.py` 已经写好，但还没有用它做过实际的模型对比。

## 5. 这个设计解决了哪些具体问题

从 `SKILL.md`、reference 文件、测试套件和评估报告可以看出，skill 重点解决以下几类工程问题：

| 问题 | 对应设计 | 实际效果 |
|------|---------|---------|
| 用 `_ =` 丢弃结果，基准失真却不报错 | 默认使用 `b.Loop`，经典循环遵守 Hard Rule #1（sink）+ 内联反例 | 在写出基准之前就检查；只看基准输出发现不了 |
| 循环里的准备代码让计时失真 | Hard Rule #2（timer 纪律）+ 内联反例 | 指出具体是哪一行有问题，并给出一行的改法 |
| 循环写法与 Go 版本不匹配 | Hard Rule #0（检查工具链）| 在 Go 1.24–1.25 上不会出现 `b.Loop` 带来的虚假 `allocs/op` |
| 并行基准里的 data race | Critical Scorecard 项 + 没有 data race 的模板 | 模板本身避免了 data race，再用 `-race` 跑一次加以确认 |
| 缺少 `-benchmem` | Hard Rule #3 | 分配回归在每次测量运行中保持可见 |
| 统计上无效的对比 | Hard Rule #4（`-count=10`）| 避免只凭一次噪声很大的运行就下结论 |
| 机器状态的变化被算成代码改动的效果 | `scripts/run_interleaved_bench.sh` | 这种影响被分摊到两个版本上 |
| 单元测试或被覆盖的文件使 profile 失真 | profile 命令的固定规则 | profile 里只有基准本身，基线文件也不会被覆盖 |
| 跨环境比较 | Hard Rule #5 | 防止不可移植的结论 |
| 给不适合的函数写基准测试 | Applicability Gate | 在生成无用代码之前停止 |
| 基准的写法不适合当前场景 | Scope Gate | O(n) 函数按多个输入规模分别测量；并发代码使用 `RunParallel` |
| 数据缺失时的伪造分析 | Evidence Gate 里的 Honest Degradation | 每个降级路径都是明确的，而非模型自行决定 |
| 输出质量不一致 | Output Contract + Auto Scorecard | 每次回复都声明数据基础；有可评分的内容时，还会给出质量状态 |
| 模型记不全各种基准写法 | 5 个按需加载的 reference 文件 | 需要时能查到详细的 API 用法，主文件也不会变得臃肿 |
| skill 自身的建议有错 | 用测试实际运行 `go test`、`benchstat` 命令和基准模板 | 命令跑不通，或者 `b.Loop` 的数据不再成立，测试就会失败 |

## 6. 主要亮点

### 6.1 在测量失真之前就加以预防

这个 skill 最重要的贡献是它捕获了一类在运行时不可见的错误。产生错误数字的基准与产生正确数字的基准看起来完全相同。Hard Rules 将这种不可见的风险转化为强制性的前置检查；在 Go 1.26 及以上版本，默认使用的 `b.Loop` 本身就排除了其中两类错误。

### 6.2 让证据变得显式

每次回复都声明其 `data_basis`。这样就必须如实说明依据：如果只有源码，回复不能声称给出了真实的 ns/op 值。Evidence Gate 包含 Honest Degradation 规则，说明依据因此成为固定步骤，而不是靠个人自律。

### 6.3 一致的输出使质量可审计

Output Contract 要求每个 `go-benchmark` 回复都写出同样的四个字段。只要回复里编写了基准、做了审查或分析，Auto Scorecard 就要求以固定格式的质量摘要结尾。这使得审计一批基准审查成为可能，无需完整阅读每次回复。

### 6.4 参考资料有深度，又不占用多余的上下文

五个 reference 文件，涵盖基准模式、pprof 分析、优化修复、反模式和 benchstat 解读，为复杂任务提供了真正的深度——而不会用不必要的内容拖累简单请求。skill 只加载当前请求需要的内容。

### 6.5 自身的建议经过实际运行检验

回归测试会执行文档里的 `go test` 和 `benchstat` 命令，运行所有推荐的基准模板，并重新测量 `b.Loop` 和 sink 的分配次数。这对本 skill 尤其重要，因为它早期的一些建议听起来合理，实际一跑才发现是错的。

## 7. 什么时候适合用，什么时候不该硬用

| 场景 | 是否适合 | 原因 |
|------|---------|------|
| 从头写基准函数 | 适合 | 所有 Hard Rules 在生成时强制执行 |
| 审查现有基准的正确性 | 适合 | 按 Hard Rules 逐条检查，而不是凭印象对照 |
| 解读 benchstat 输出 | 适合 | p 值、`±` 阈值和统计有效性指导；不过在 2026 年 4 月的评估中，模型不用 skill 也已经能做好其中大部分 |
| 读取 pprof flame graph | 适合 | 热点识别、alloc vs. time 分析选择 |
| 查找运行中 Go 服务的热点 | 适合 | `pprof-analysis.md` 说明了怎样对运行中的程序做 profile；找到热点后，再为它们写基准 |
| 对比两种实现或两个提交 | 适合 | Scope Gate 选择合适的写法；Hard Rule #4 要求 `-count=10`；对比两个提交，或者两种实现相差不大时，还要交替运行 |
| 对 trivial wrapper 进行分析 | 不适合 | Applicability Gate 明确阻止 |
| 在不运行代码的情况下获取真实 ns/op | 不适合 | Evidence Gate 声明 `static analysis only`；不伪造 |
| 跨两台机器比较结果 | 不适合 | Hard Rule #5 阻止这一结论 |

## 8. 结论

这个 skill 的真正实力不是它生成了语法正确的基准代码，而是它强制执行了使基准结果可信赖的正确性属性。通过从检查工具链开始的 Hard Rules、内置 Honest Degradation 的三个 Mandatory Gates、对比和 profile 的固定步骤，以及一致的 Output Contract，它将一个错误不可见、结论经常出错的领域，转化为质量可检查、主张建立在已声明证据之上的领域。

从设计上看，这个 skill 体现了一个核心原则：**基准测试的输出不是一个数字——它是对代码性能的一种主张。主张需要证据，证据需要对实际测量内容保持诚实。** `go-benchmark` 中的每一个设计决策都源于这个原则。skill 对自己的建议也是同样的要求：其中的 `go test` 命令、`benchstat` 命令和基准模板，都通过实际运行来检验。

## 9. 文档维护

当以下内容发生变化时，这份文档应该同步更新：

- `skills/go-benchmark/SKILL.md` 中的 Hard Rules、循环写法的例外情况、Mandatory Gates、工作流、Output Contract、Auto Scorecard 或 `allowed-tools` 发生变化。
- `skills/go-benchmark/references/` 中的任何 reference 文件发生重大变化。
- `skills/go-benchmark/scripts/run_interleaved_bench.sh` 中的对比步骤发生变化。
- `evaluate/go-benchmark-skill-eval-report.md` 或 `evaluate/go-benchmark-skill-eval-report.zh-CN.md` 中用于支撑本文结论的关键数据发生变化，或者用 `skills/go-benchmark/scripts/eval_ab.py` 做了实际的模型对比。
- `skills/go-benchmark/scripts/tests/golden/` 中的 golden fixture 集被扩展或修改，或者 `skills/go-benchmark/scripts/tests/COVERAGE.md` 对各测试层能证明什么的说明发生变化。

建议按季度复查一次；如果 `go-benchmark` skill 有较大重构，则应立即复查。

## 10. 相关阅读

- `skills/go-benchmark/SKILL.md`
- `skills/go-benchmark/references/benchmark-patterns.md`
- `skills/go-benchmark/references/pprof-analysis.md`
- `skills/go-benchmark/references/optimization-patterns.md`
- `skills/go-benchmark/references/benchmark-antipatterns.md`
- `skills/go-benchmark/references/benchstat-guide.md`
- `skills/go-benchmark/scripts/run_interleaved_bench.sh`
- `skills/go-benchmark/scripts/gc_claim_check.sh`
- `skills/go-benchmark/scripts/eval_ab.py`
- `skills/go-benchmark/scripts/tests/COVERAGE.md`
- `evaluate/go-benchmark-skill-eval-report.md`
- `evaluate/go-benchmark-skill-eval-report.zh-CN.md`