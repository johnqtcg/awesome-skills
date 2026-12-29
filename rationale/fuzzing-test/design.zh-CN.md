---
title: fuzzing-test skill 设计解析
owner: awesome-skills maintainers
status: active
last_updated: 2026-12-29
applicable_versions: current repository version
---

# fuzzing-test skill 解析

`fuzzing-test` 是一套面向 Go fuzz 测试的决策与生成框架。它的核心设计思想是：**fuzz 的关键在于先判断目标是否值得 fuzz、是否能被 fuzz 驱动、有没有明确 oracle、成本是否可控，然后再决定是否进入生成流程。** 因此它把适用性门禁、目标优先级、风险与成本、执行真实性、崩溃处理和结构化输出串成一条明确的工程路径。它还要求检查 harness 本身，因为 harness 可能在正确的代码上误报 bug，也可能把几乎所有输入都丢掉，却没有任何提示。

## 1. 定义

`fuzzing-test` 用于 Go 代码中的以下场景：

- 为 parser、decoder、protocol handler 生成 fuzz 测试
- 为 round-trip codec、validator、state transition 目标设计 property/oracle
- 对比重写后的实现和参考实现，以及 fuzz 接收结构体的函数
- 在多个候选目标之间做优先级判断
- 明确拒绝不适合 fuzz 的目标，并给出替代方案
- 在发现 crash 后保留 corpus、补回归、说明根因
- 为 fuzz 测试设计本地与 CI 的成本策略

它输出的不只是 fuzz 代码，还包括：

- Applicability Verdict
- 适用性判断依据
- Action（继续实现、停止、或转向其他测试策略）

当目标适合 fuzz 并进入实现流程时，skill 还要求在报告里写明：

- 成本等级与建议的 fuzz 时间预算
- 执行状态与命令
- 质量评分与 corpus 策略

从设计上看，它更接近“fuzz 工程决策框架”，而不是一个只负责生成 `testing.F` 样板的提示词。

## 2. 背景与问题

这个 skill 要解决的，不是“大家不会写 `f.Fuzz(...)`”，而是 Go fuzzing 在真实项目里经常出现两个极端：

- 明明目标不适合 fuzz，却仍强行写 harness
- 明明目标适合 fuzz，却只写出一个能跑但 bug-finding yield 很低的基础版本

如果没有清晰框架，常见问题通常集中在 11 类：

| 问题 | 典型后果 |
|------|----------|
| 不先判断目标是否适合 fuzz | 为网络、数据库、全局状态依赖目标写出低价值 fuzz |
| 没有明确 oracle，或者声明了 oracle 却没有检查 | 就算出现了要防的问题，测试也不会失败 |
| 不区分目标优先级 | 花大量时间 fuzz 低价值函数，却漏掉 parser/decoder 这种高收益入口 |
| 不做 size guard | 长时间 fuzz 运行容易 OOM 或陷入极端分配路径 |
| seed 只靠猜 | 初始 corpus 缺乏真实结构，可能始终到不了有 bug 的那段代码 |
| harness 先解码 fuzz 输入，解码失败就跳过 | 几乎所有输入都在到达目标之前被丢弃，而 Go 不会提示 |
| oracle 的要求超出了编解码器的约定 | 代码是正确的，harness 却报告有 bug |
| 不做成本分级 | 本地、PR、nightly 的 fuzz 时间预算失控 |
| crash 处理没有闭环 | 修完 bug 却没保留 crashing corpus，也没补 deterministic regression |
| 不看输出就汇报运行结果 | 把环境错误当成 bug，或者把根本没有 fuzz 的运行当成没有发现问题 |
| 输出不结构化 | 团队不知道为什么判定适合/不适合，也不知道下一步怎么执行 |

`fuzzing-test` 的设计逻辑，就是先把“要不要 fuzz”判断清楚，再把“怎么 fuzz 才有价值”系统化。

## 3. 与常见替代方案的对比

先看它与几种常见做法的区别：

| 维度 | `fuzzing-test` skill | 直接让模型“写个 fuzz test” | 手工零散补 `FuzzXxx` |
|------|----------------------|-----------------------------|------------------------|
| 适用性判断 | 强 | 弱 | 弱 |
| 不适合目标的拒绝能力 | 强 | 弱 | 弱 |
| 目标优先级排序 | 强 | 弱 | 弱 |
| oracle 约束 | 强 | 中 | 中 |
| size guard 纪律 | 强 | 弱 | 弱 |
| 成本分级 | 强 | 弱 | 弱 |
| crash 闭环 | 强 | 中 | 弱 |
| 输出可审计性 | 强 | 弱 | 弱 |

它的价值，不只是“能生成 fuzz code”，而是把 fuzzing 从一次性的代码补丁，提升成可决策、可审计、可治理的测试工作流。

## 4. 核心设计逻辑

### 4.1 适用性门禁必须放在最前面

`fuzzing-test` 的第一原则是：**在写任何 fuzz 代码之前，必须先做适用性门禁。**

它要求逐项判断 5 个条件：

1. 是否有 meaningful input space
2. 是否能被 Go fuzz 支持的参数类型驱动
3. 是否有 clear oracle / invariant
4. 是否足够 deterministic / local
5. 是否足够快，适合高迭代 fuzz

这层设计非常关键，因为 fuzz 的最大浪费，不是“写得不够漂亮”，而是从一开始就选错目标。2026 年 3 月的评估测的是较早版本的 skill，其中 `Eval 2` 的巨大差异，正是由这一层带来的：with-skill 明确拒绝了 network-dependent target，而 without-skill 创造性地构造了 workaround，结果虽然“能跑”，但方向已经偏离最佳 bug-finding 路径。

### 4.2 Check 1、Check 2 和 Check 3 都是 Hard Stop

适用性门禁里有三项各自独立的阻断条件：

- Check 1：目标是否有有意义的输入空间
- Check 2：目标能否被 Go fuzz 原生参数类型有效驱动
- Check 3：目标是否存在明确 oracle

任意一项不通过就直接停止。这是一个非常强的设计决策，因为：

- 没有有意义的输入空间，fuzzer 只会反复走同一条路径，找不到表驱动单测找不到的东西
- 没有 fuzz-compatible type，说明原生的 fuzz harness 无法真正探索输入空间
- 没有 oracle，说明就算跑了很多轮，也无法判断逻辑错误

Check 4 和 Check 5 只是软警告，标为 `Warn`，不会标为 `Fail`：skill 会继续做，同时说明风险，并调整成本等级。回归测试要求 `SKILL.md` 和 `applicability-checklist.md` 写明的阻断条件是同样的三项，并要求每个拒绝目标的示例，拒绝的原因都是这三项之一。

Check 3 要问的是“出了 bug 能不能认出来”，而不是 harness 里有没有断言。因此，“任何输入都不 panic”也是可以接受的 oracle：只要发生 panic，Go 的 fuzzer 本来就会判定失败，harness 里写一行注释，说明没有断言是有意的就可以。skill 不接受的是前后不一致：声明了 round-trip、differential 或领域约束这类 oracle，却把结果丢掉不检查，这样就算出现了要防的问题，测试也不会失败。所以质量评分卡打分时，看的是 harness 有没有检查它自己声明的 oracle，而不是代码里有没有 `t.Fatal`。

### 4.3 强调“先判断是否该拒绝” vs 默认尽量凑一个 workaround

这个 skill 最有辨识度的地方，不是生成能力，而是拒绝能力。

面对不适合 fuzz 的目标，很多模型会倾向于：

- stub 一层 HTTP / DB
- 修改输入边界，勉强造一个 harness
- 把目标拆到只剩一个弱化后的 no-panic path

这些做法不是完全没价值，但它们很容易掩盖一个更重要的工程事实：**当前请求的这个目标，并不一定是最值得 fuzz 的对象。** 2026 年 3 月的评估说明了什么时候会出现这种情况。包里有好几个候选函数时，即使没有 skill，模型也把依赖网络的那个排除掉了。只要求测这样一个函数时，模型却给 HTTP 层打了桩，实际 fuzz 的是后面的 JSON 解析，而不是用户要求的那个方法，也没有告诉用户还有更好的选择。

`fuzzing-test` 的当前契约并不是一概拒绝。Check 1、Check 2 或 Check 3 不通过时，直接 Hard Stop。外部依赖则另行处理，看作“该测哪一部分”的问题：

- 如果 harness 会访问真实的数据库、网络或时钟，skill 就给这个依赖打桩，或者抽出纯逻辑那一层来 fuzz；两样都做不到，才停下来说明原因
- 如果依赖已经打桩，结果仍然不稳定，skill 会继续做，同时说明结果不确定，并提高成本等级
- 如果目标只是以确定的方式读取注入的配置或状态，就不需要警告

所以 skill 也可以打桩，但那是在决定测哪一部分，而不是绕过没有通过的检查。也正因为如此，它会先把适用性事实说清楚，再推荐更合适的替代策略，比如：

- fuzz 纯 parser / mapping 函数
- 用表驱动单元测试覆盖 trivial path
- 用 integration test 覆盖真实 DB / network 依赖
- 用 property-based testing 处理复杂生成器约束

这让它更像一个测试决策助手，而不是一个“永远想办法给你产出代码”的代码生成器。

### 4.4 “目标优先级门禁”要单独保留

当包内有多个候选目标时，`fuzzing-test` 不会默认“全都 fuzz 一遍”，而是要求按 bug-finding yield 排序：

1. Tier 1：parsers / decoders / protocol handlers / compression / encoding
2. Tier 2：round-trip encode / decode、validators / sanitizers、strict invariant state transitions
3. Tier 3：differential comparison、formatters / renderers、普通 configuration loaders

这种排序很有工程价值，因为 fuzz 预算总是有限的。优先级机制解决的不是“哪个函数更好看”，而是“哪个函数最可能在有限预算里找到真正的 bug”。

这也是 `references/target-priority.md` 会被单独拆出来的原因。它不是补充说明，而是成本分配依据。

### 4.5 size guard 被当成硬性质量要求

当前 skill 的质量评分卡把 size guard 列在 Critical 项里，要求所有 `[]byte` / `string` harness 都有边界控制。另外两个 Critical 项是适用性判定，以及一个真正可能失败的 oracle。三项里缺了任何一项，不管 Standard 和 Hygiene 两档的结果多好，整张评分卡都算不通过。

这是一个特别实用的设计。很多 baseline fuzz 代码在 oracle 和 seed 上看起来没问题，但缺少：

- `len(data) > N`
- 对重型 payload 的上界限制

短时间运行可能没问题，但一旦进入长时间 fuzz、CI 定时任务或多 worker 并发，OOM 和 allocation blow-up 风险就会迅速放大。评估也很清楚地表明了这一点：在两个目标适合 fuzz 的场景里，with-skill 写出的 5 个 harness 全都有 size guard，without-skill 写出的 5 个一个都没有。

只有 size guard 造成的跳过不需要测量。如果 harness 因为别的原因调用 `t.Skip()`，例如遇到不可能的参数组合，就必须测量 skip rate，也就是被跳过的输入所占的比例（见 4.13）。

### 4.6 seed mining 被设计成“先挖真实数据，再写 `f.Add(...)`”

`fuzzing-test` 明确要求在写 `f.Add(...)` 前先做 seed mining：

- 从现有单测里提取真实输入
- 从 `testdata/`、fixtures、samples、golden 文件里找代表性数据
- 从真实配置或生产近似数据文件里抽取 payload

这个设计非常重要，因为 seed 并不是“随手写几个例子”那么简单。真实 seed 的价值在于：

- 帮助 mutator 更快进入有意义的结构空间
- 提升初始覆盖深度
- 到达 oracle 要保护的那段代码

最后一点有实测依据。测试时故意改坏编解码器，让它把大整数的正负号弄反：seed `int32(-1<<30)` 立刻就暴露了这个缺陷，而用 `0`、`1`、`-1` 作 seed，跑了 25 秒仍然没有暴露。不过，seed 并不能降低过高的 skip rate，那取决于 harness 怎样构造输入（见 4.13）。

skill 甚至要求每个 target 的 seed 至少覆盖 3 类结构，这说明它关注的不只是“有 seed”，而是“seed 是否真的有探索价值”。其中至少要有一个合法输入，而且所有 seed 在正确的实现上都必须通过。skill 自带模板里的 seed 都标明了只是占位，使用时必须换掉。

新写的包可能没有任何测试或数据可挖。这时如果只说“不要编造 seed”，就没法照做，所以 skill 允许根据已经声明的约定来构造 seed，例如结构体定义或格式规范，并在报告里标明 `constructed (no corpus available)`。它禁止的，是把编出来的数据说成真实数据。

### 4.7 “风险与成本门禁”要把 fuzz 时间预算显式化

`fuzzing-test` 要求先给 target 分成 `Low`、`Medium`、`High` 三档，并对应不同预算策略：

- `Low`: 本地 30-60s
- `Medium`: 本地 15-45s + 更严格 guard
- `High`: PR 只跑 corpus replay，真正 fuzz 留到 nightly / scheduled

这是一个成熟的设计，因为 fuzz 不是越久越好，而是要看：

- target 每次调用的成本
- skip rate
- memory profile
- CI 能否承受持续开销

把成本分级做成显式输出，能帮助团队把 fuzz 从“个人实验”转成“可规划的测试资产”。

### 4.8 把 native fuzzing 和 property-based testing 的边界讲清楚

`fuzzing-test` 明确区分：

- 适合 native fuzz 的：字节、字符串、parser、crash discovery
- 适合 property-based testing 的：复杂生成器、强 domain constraint，以及大部分迭代都会被 `t.Skip()` 跳过的目标

这层边界非常重要，因为很多 Go 测试问题并不是“该不该做生成式测试”，而是“该选 fuzz 还是 property-based”。

skill 的做法不是争论哪种方法更先进，而是按目标结构选择更合适的工具。这也是它比“只会写 fuzz harness”的提示词更成熟的地方。

参数是结构体，并不等于就不能用 native fuzz，因为结构体的字段可以直接作为 fuzz 参数传入（见 4.13）。两种方法也可以用在同一个目标上：用 fuzz 找 crash，用 property-based testing 检查领域约束。

### 4.9 “崩溃处理”要求保留 corpus 并补 deterministic regression

当 fuzz 找到 crash 时，`fuzzing-test` 要求做完整闭环：

1. 记录最小复现命令
2. 保留 crashing corpus
3. 标记 failure type
4. 用最小代码修复
5. 回放 corpus + 短时间 fuzz 重跑
6. 说明 root cause 和 prevention guard

这一层非常有价值，因为 fuzzing 最大的收益通常不是“跑了多久”，而是“找到 bug 以后有没有真的沉淀下来”。如果 crash input 没进 `<pkg>/testdata/fuzz/FuzzXxx/`，那这次发现很容易在以后重新出现。

round-trip 或 differential 检查失败时，动手修复之前要先回答一个问题：错的是 harness，还是实现？skill 要求根据文档里的约定来判断，不能只凭“我相信代码没问题”，因为 fuzz 要做的，就是在作者认为正确的代码里找出 bug。crash 报告必须写明以下三种判定之一，以及作出判定所依据的那条约定：

- `harness_wrong`：约定并不要求保留这个输入，所以要给 harness 加上 domain guard（见 4.12）
- `implementation_wrong`：约定要求这个值原样保留，所以是实现有 bug，输入要留作回归 corpus
- `contract_ambiguous`：约定没有说清楚，两边都不能下结论，所以作为待确认的问题上报，并附上复现输入

如果改了 harness，却说不出依据的是哪条约定，就和掩盖 bug 没有区别。不管是哪种判定，都要保留复现输入，也不能为了让测试重新通过而放宽断言。

### 4.10 references 采用选择性加载 vs 每次全量展开

`fuzzing-test` 的 references 结构很克制：

- `applicability-checklist.md` 在判断适用性需要更多细节时加载，包括边界场景、可接受的 oracle 形式和 Go 版本检查
- `target-priority.md` 只在有 3 个及以上候选目标需要排序时加载
- `crash-handling.md` 只在发现 crash 后加载
- `ci-strategy.md` 只在用户要求接入 CI 时加载
- `advanced-tuning.md` 只在调性能、测量 skip rate、处理嵌套结构体输入，或遇到 OOM、leak、flaky run，以及运行通过却没有真正 fuzz 时加载
- `anti-examples.md` 只在需要避开或排查常见 harness 错误时加载

这种设计非常合理，因为 fuzz 任务差异很大。大多数普通生成任务，只需要适用性门禁和模板；只有在 crash / CI / tuning 这些重场景里，才需要额外上下文。

这是一种很典型的生产级 skill 结构：默认上下文保持紧凑，高成本细则按需加载。

2026 年 3 月的评估把 `SKILL.md` 的篇幅列为主要风险，建议精简其中的覆盖率反馈、故障排查、反例和 Go 版本内容。这些细节现在大多放在 references 里。`SKILL.md` 的行数还受一条回归测试限制，因为每次触发 skill 都会加载整个文件。不过这条测试只数行数，不数词数：和评估时的版本相比，`SKILL.md` 的行数少了，词数却多了，所以每次加载的开销并没有降下来。

### 4.11 Go 版本门禁、race、parallelism 和结构体输入都被纳入同一套框架

当前 skill 不只讨论 `testing.F` 写法，还额外纳入了：

- Go 版本门禁
- race detection + fuzz
- fuzz worker parallelism
- 用原生 fuzz 参数构造的结构体输入（见 4.13）
- fuzz performance baseline

这说明它设计上的目标已经超出“生成基础 harness”，而是试图覆盖 fuzz 生命周期里的真实工程问题：

- 运行测试的工具链是否支持 `testing.F`
- 并发路径要不要加 `-race`
- 考虑到目标占用的内存和 CI runner，可以同时跑多少个 worker
- 怎样 fuzz 一个结构体，而不在 harness 里解码
- 当前 `execs/sec` 是否足以支持更长 fuzz 时间

Go 版本门禁看的是工具链，不是 `go.mod`。`testing.F` 属于标准库，有没有它由 `go version` 决定：低于 1.18 就停止，1.18 及以上就继续。`go.mod` 里声明的 `go` 版本较低，只会限制 harness 能用哪些语言特性。如果按这个声明来拦，就会误拦老模块，而它们恰恰最需要 fuzz。

这让它更像一套 fuzz engineering handbook，而不是单次代码生成模板。

### 4.12 round-trip oracle 在正确的代码上必须成立

代码没有问题，round-trip harness 也可能失败。seed 只是输入的一部分，其余输入都由 fuzzer 生成，其中有些值是编解码器可以改写的。例如 `encoding/json` 会把非法 UTF-8 替换成 U+FFFD，所以只检查 `got != orig` 的 harness，对着一个正确的编解码器，一秒之内就会报告不一致。skill 自己早期的 round-trip 模板就有这个缺陷。

因此模板里带有一个 domain guard：凡是编解码器按约定可以改写的输入，都在断言之前跳过。如果没有 guard 能表达这种约定，skill 就改用一种较弱的检查：编码、解码一遍之后再做一遍，值不能继续变化。这个先后顺序有实测依据：故意让编解码器把大整数的正负号弄反之后，带 guard 的相等比较发现了这个缺陷，较弱的检查没有发现。

这样的 harness 要先通过两条命令，才能采信：

- 带 `-v` 回放 seed，因为被 guard 跳过的 seed 什么也没有测到，而整个包仍然显示 `ok`
- 短时间 fuzz，必须真的生成了输入（见 4.15），而且不能出现失败；如果失败了，就按 4.9 的方法判定是哪一边的错

### 4.13 结构体字段直接作为 fuzz 参数，并且要测量 skip rate

目标接收结构体时，最容易想到的写法是：harness 接收 `[]byte`，按 JSON 解码，解码失败就调用 `t.Skip()`。skill 自己以前也推荐过这种写法。后来实测发现，这样的 harness 会跳过 98–99% 的输入，因为 fuzzer 对字节的改动几乎每次都会破坏 JSON。绝大部分 fuzz 预算都花在了到不了目标的输入上。

所以 skill 改为把结构体的每个字段作为单独的 fuzz 参数，在 harness 里组装出结构体。这样不需要解码，也就不会有输入因为解码失败而浪费。Go 不能直接 fuzz 的字段，就用它支持的参数拼出来：slice 由一个参数切分得到，可选指针由一个 `bool` 加一个值得到，嵌套结构体由它自己的字段得到。

另外两种办法经过实测，都没有采用：

- 增加合法 seed：从 3 个加到 10 个，harness 仍然跳过约 98% 的输入
- `go-fuzz-headers`：在嵌套结构体上同样跳过约 98% 的输入，因为它会先为每个字符串读取一个随机长度，而这个长度几乎总是超出剩余的数据

如果输入本来就是 JSON，那么要测的就是解码器本身，这时解码失败是预期结果，不算跳过。

Go 不报告跳过次数：fuzz 运行时的状态行只统计执行次数。因此 skill 提供了一小段计数代码，可以加到 harness 里，并且设了上限。测得的 skip rate 必须低于 50%，如果没有测量，报告里就要写明 `Not measured`。超过上限时，要先改变输入的构造方式，再继续 fuzz。

### 4.14 fuzz 输入存放在两个位置，CI 的处理方式也不同

Go 会把 fuzz 输入写到两个不同的位置。skill 认为，把两者混为一谈是 fuzz 流程里最常见的错误：

| 输入类型 | 位置 | 如何处理 |
|----------|------|----------|
| 让目标失败的输入 | `<pkg>/testdata/fuzz/FuzzXxx/`，只在失败时写入 | 提交到仓库，成为回归测试 |
| 只是增加了覆盖的输入 | `$GOCACHE/fuzz/` | 不提交，由 CI 缓存 |

手写的 seed 文件也放在 `testdata/fuzz` 里并提交到仓库，因为 Go 会回放这个目录里的每个文件。

CI 策略据此分成 PR 检查和定时任务两部分：

- PR 检查回放已提交的 corpus，不恢复缓存，所以结果只取决于 git 里的内容；回放失败，PR 就不通过。短时间 fuzz 是可选的，只用于 `Low` 成本的目标；它发现的 crash 默认不阻塞合并
- 定时任务负责长时间 fuzz，并把 `$GOCACHE/fuzz` 从一次运行带到下一次，所以每次都从之前找到的输入开始

新的失败输入只存在于 CI 的工作目录里，运行结束后就会被删除。因此两边都会把它作为 artifact 上传。PR 检查还会打印一条警告，否则不阻塞合并的步骤即使真的发现了 crash，检查结果仍然显示为通过。只有等有人把它提交到仓库，这个输入才会成为永久的回归测试。

两边的每个 fuzz 步骤还会检查是否真的做了 fuzz，如果没有，这一步就失败。否则，目标改名以后，这一步会一直显示通过，却什么也没有 fuzz。这是 workflow 写错了，而不是搜索的结果，所以会阻塞合并。

### 4.15 执行真实性门禁把真正的发现和环境故障分开

关于一次运行可以怎样汇报，有三条规则：

- 没有执行过的命令，绝不能说成已经运行。报告里要写 `Not run in this environment`，说明原因，并列出确切的命令
- 运行通过时，只有 Go 打印的最后一行状态里，执行次数多于这次运行开始时已有的输入数，才算真的执行过。报告里要引用这一行
- 运行失败时，只有 Go 打印了 `Failing input written to …` 或断言所在的行，才算发现了问题。只有一个 `FAIL`，说明是环境的问题

之所以有第二条规则，是因为 `go test -fuzz` 什么都没有 fuzz 时也会通过，例如目标名写错了，或者 harness 自己跳过了。只看执行次数大于零也不够，因为 seed 和缓存里的输入会先回放一遍，也计入执行次数。

之所以有第三条规则，是因为 fuzz 运行失败也可能和目标毫无关系。fuzz 会往 `$GOCACHE/fuzz` 写文件，如果 agent 的沙箱把这个目录设成只读，那么即使没有发现任何 bug，运行也会以 `FAIL` 结束。skill 写明了这个错误，也写明了解决办法，即换一个可写的缓存，以免把它当成 crash。

对于可以不经询问就运行的命令，skill 也同样谨慎。`gh issue` 是特意不列进去的：把 crash 的复现输入发到 issue 系统，就等于把没有人审查过能否公开的数据发了出去，所以需要用户同意。`go clean` 只允许 `go clean -fuzzcache` 这一种形式，因为用通配符就等于同时允许删除模块缓存。

### 4.16 模板和评分脚本都要靠实际运行来验证

skill 为四种 fuzz 模式各提供了一个 harness 模板：parser robustness、round-trip、differential 和 multi-parameter。模板是被复制最多的部分，所以回归测试会实际运行它们，而不只是检查文字：从文档里提取每个模板，编译，回放 seed，对着正确的实现跑几秒 fuzz，再测量 skip rate。文档里的 CI 和 Makefile 命令也会原样运行，并要求它们在目标改名之后失败。只检查能否编译是不够的：round-trip 模板曾经能通过编译，却在正确的代码上失败。

回归测试里还有一个评分脚本，用来评一份完整的回答，测试会拿人工编写的好答案和坏答案来检验它。评分脚本从回答里取出 harness，从两个方向检查：在正确的实现上，harness 必须真的做了 fuzz，而且不能报错；在带有已知缺陷的版本上，给它一个能触发缺陷的输入，harness 必须失败。只查一个方向是不够的，因为不管什么都报错的 harness，看起来也像是发现了缺陷。其中有一个用例是非常简单的函数，正确的回答是根本不写 harness。没有这个用例，“什么目标都写 harness”和认真执行门禁的得分就会一样高。

凡是要实际运行 harness 的检查，都需要 Go 工具链，没有安装 Go 时会跳过。本仓库的 CI 没有安装 Go，所以 CI 通过并不能说明这些检查通过了。

另有一个脚本 `scripts/mutation_sweep.py`，用来检查测试本身。它每次只改动一条规则，例如一个评分阈值，并要求对应的测试失败。更早的一次检查发现，当时的测试在 16 处这样的改动里漏掉了 9 处，但那次检查放在临时目录里做，无法重跑；有了这个脚本，同样的检查随时可以重做。

## 5. 这个设计解决了哪些具体问题

结合当前 `SKILL.md`、references 和评估报告，可以把它解决的问题归纳为：

| 问题类型 | skill 中的对应设计 | 实际效果 |
|----------|-------------------|----------|
| 不适合的目标仍被强行 fuzz | 适用性门禁 + Hard Stop | 能明确拒绝并停止后续流程 |
| fuzz 资源投入方向错误 | 目标优先级门禁 | 优先覆盖高 bug-yield 目标 |
| 声明了 oracle 却没有检查 | Oracle/invariant requirement + 质量评分卡 | 要求 harness 对自己声明的性质做断言 |
| round-trip harness 在正确的代码上失败 | domain guard + 采信之前的短时间 fuzz | 把 harness 的错误和真正的 bug 区分开 |
| 长时间 fuzz 易 OOM | Size guard + harness guards | 限制高风险输入规模 |
| seed 始终到不了有 bug 的代码 | Seed mining strategy | 用真实数据提高探索效率 |
| 大部分输入在到达目标之前就被跳过 | 结构体字段作为 fuzz 参数 + 测量 skip rate | 把 fuzz 预算花在目标上 |
| CI / 本地预算不可控 | 风险与成本门禁 | 让 fuzz 时间预算有明确分层 |
| crash 修复不留痕 | 崩溃处理流程 + corpus 策略 | 保留回归输入并补闭环 |
| 没有真正 fuzz 的运行被当成没有发现问题 | 执行真实性门禁 + CI 里每个 fuzz 步骤的检查 | 只有 Go 的状态行显示生成过输入，才把这次通过算数 |
| 环境故障被当成 bug 上报 | 执行真实性门禁 | 只有输出里有失败输入或断言所在的行，才把这次失败算作发现了问题 |
| 报告不可审计 | 输出契约 + 结构化自检实践 | 团队能看到 verdict、原因、动作；在进入实现流程时也更容易补齐执行信息和质量自检 |
| 不清楚何时改用其他测试方法 | Fuzz vs property-based 边界 + alternative strategies | 帮用户选更合适的测试方式 |

## 6. 主要亮点

### 6.1 “先判断该不该 fuzz” 是整个 skill 的核心

这也是 `fuzzing-test` 最大的差异化来源。评估里最明显的收益，不是 fuzz 代码写得更复杂，而是它知道什么时候应该停。

### 6.2 对不适合目标的拒绝非常坚决

如果用户只要求测一个不适合的目标，没有 skill 的模型仍可能尽量拼出代码，`Eval 2` 就是这样。`fuzzing-test` 把工程决策的质量放在第一位，其次才是产出多少代码。

### 6.3 把 size guard、cost class、quick commands 都制度化了

这些内容单看都不复杂，但组合起来，能显著提升 fuzz 的长期可运行性和团队可用性。

### 6.4 很重视真实 seed 和真实结构

它没有把 `f.Add(...)` 当成装饰，而是把 seed 质量视为探索效果的关键因素。它也保留输入的结构：结构体由它自己的字段组装而成，而不是从随机字节里解码出来。

### 6.5 crash 处理有完整闭环

从保留 corpus 到回归验证再到说明 prevention guard，这让 fuzz 结果不会停留在“一次偶然发现”。对于 round-trip 和 differential 的失败，它还要求根据约定判定是哪一边的错。

### 6.6 当前版本已经超出评估快照的范围

2026 年 3 月的评估在较早版本的 skill 上测了三个场景，每个场景使用和不使用 skill 各跑一次。使用 skill 时，35 项断言全部通过；不使用时，只通过了 16 项。评估最能证明的，是它在适用性门禁、拒绝能力、size guard 和结构化输出上的价值。在两个目标适合 fuzz 的场景里，模型自己就写出了不错的 seed 和 oracle，所以增益主要来自流程上的约束。

有两组规则没有这样的对比结果：

- 崩溃处理、CI 接入、Go 版本门禁、`-race` 和 worker 并行度，因为没有场景用到它们
- domain guard、根据约定作出的判定、用结构体字段作为 fuzz 参数、测量 skip rate，以及确认运行时真的做了 fuzz，因为它们是后来加入的。它们依据的是 skill 自己的实测和回归测试

4.16 里的评分脚本目前只评过人工编写的好答案和坏答案，还没有评过真实模型的回答。

## 7. 什么时候适合用，什么时候不该硬用

| 场景 | 是否适合 | 原因 |
|------|----------|------|
| parser / decoder / protocol handler | 适合 | 这是最高收益 fuzz 场景 |
| round-trip codec | 适合 | 有强 invariant，适合持续 fuzz |
| 重写已有的实现 | 适合，但优先级较低 | 旧实现就可以当作 oracle |
| validator / sanitizer | 适合 | no-panic + domain constraint 很清晰 |
| 接收结构体的函数 | 适合 | 字段可以作为 fuzz 参数，不需要解码 |
| 多候选目标包级筛选 | 适合 | 目标优先级和拒绝机制很有价值 |
| 网络 / DB / 强外部依赖路径 | 通常不适合 | 应优先改测纯逻辑层或用 integration test |
| trivial wrapper | 不适合 | fuzz 价值低于普通单元测试 |
| 没有明确 oracle 的函数 | 不适合 | 即使跑了很多轮也难发现逻辑 bug |
| 需要复杂生成器并带有领域约束的输入 | 不一定适合 native fuzz | 可能应转 property-based testing |
| 工具链低于 Go 1.18 | 不适合 | 没有 `testing.F`，首选的替代方法是 property-based testing |

## 8. 结论

`fuzzing-test` 的真正亮点，不是它能写出一个 `FuzzXxx` 模板，而是它把 fuzz 测试里最容易被忽略的工程判断系统化了：先通过适用性门禁判断值不值得做，再用优先级和成本分级决定先做什么、做多深，随后用 size guard、真实 seed、强 oracle、对 harness 本身的检查和 crash 闭环来保证生成物既有 bug-finding yield，也有长期维护价值。

从设计上看，这个 skill 非常清楚地体现了一条原则：**高质量 fuzzing 的关键，不是多跑，而是先选对目标、设对 oracle、让输入真正到达目标、控好成本，并把发现沉淀成可回放的资产。** 这也是它特别适合 parser、codec、validator 和多候选目标筛选场景的原因。

## 9. 文档维护

当以下内容发生变化时，这份文档应该同步更新：

- `skills/fuzzing-test/SKILL.md` 中的各道门禁（适用性、目标优先级、风险与成本、执行真实性、Go 版本）、模板、输出契约、质量评分卡或防护约束发生变化。
- `skills/fuzzing-test/references/applicability-checklist.md`、`target-priority.md`、`crash-handling.md`、`ci-strategy.md`、`advanced-tuning.md` 或 `anti-examples.md` 中的关键规则发生变化。
- skill 对 Go 版本、`-race`、parallelism、结构体输入、skip rate 或 corpus policy 的建议发生明显调整。
- `evaluate/fuzzing-test-skill-eval-report.zh-CN.md` 中支撑本文判断的核心结果发生变化。
- skill 再次演进，导致评估快照与当前实现差异继续扩大。

建议按季度复查一次；如果 `fuzzing-test` 的 gate、guardrail 或 crash/CI 策略有明显重构，则应立即复查。

## 10. 相关阅读

- `skills/fuzzing-test/SKILL.md`
- `skills/fuzzing-test/references/applicability-checklist.md`
- `skills/fuzzing-test/references/target-priority.md`
- `skills/fuzzing-test/references/crash-handling.md`
- `skills/fuzzing-test/references/ci-strategy.md`
- `skills/fuzzing-test/references/advanced-tuning.md`
- `skills/fuzzing-test/references/anti-examples.md`
- `skills/fuzzing-test/scripts/tests/COVERAGE.md`
- `evaluate/fuzzing-test-skill-eval-report.zh-CN.md`
