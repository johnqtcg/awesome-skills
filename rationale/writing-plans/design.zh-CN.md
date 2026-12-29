---
title: writing-plans skill 设计解析
owner: awesome-skills maintainers
status: active
last_updated: 2026-12-29
applicable_versions: current repository version
---

# writing-plans skill 解析

`writing-plans` 是一套面向多步骤任务实施前置规划的结构化规划框架。它的核心设计思想是：**高质量实施计划的目标是先判断需求是否已经清晰到值得规划、任务是否真的需要正式计划、计划中的路径是否经过验证、风险是否已分级，以及这份计划能否被一个对仓库零上下文的开发者直接执行。** 因此它把需求清晰度门禁、适用性门禁、仓库发现门禁、范围与风险门禁、执行模式、输出契约、评分卡、审阅回路和计划更新协议串成了一条固定流程。能机械判断的部分由脚本检查；需求是否清晰、范围和逻辑是否合理，仍由作者和审阅者判断。

## 1. 定义

`writing-plans` 用于：

- 为 feature、bugfix、refactor、migration、API change、docs-only 任务编写实施计划
- 在真正编码前先完成需求澄清、路径验证和风险分级
- 让计划只停留在接口级、验证级，而不是提前写完整实现
- 根据任务的规模和风险选择 `SKIP / Lite / Standard / Deep`
- Standard 和 Deep 计划写完后，要先经过自检和审阅回路，才能交付执行

它输出的不只是任务分解，还包括：

- 明确的执行模式
- 具体的目标，以及清晰的范围边界或显式前提假设（Standard 和 Deep）
- 文件路径标签（`[Existing] / [New] / [Inferred] / [Speculative]`）
- 验证命令
- 风险等级，以及每个 Medium / High 风险任务的回滚说明（Standard 和 Deep）
- 执行交接信息（Standard 和 Deep）

从设计上看，它更像一个“实施计划治理框架”，而不是一个把需求翻译成 checklist 的提示词。

## 2. 背景与问题

这个 skill 要解决的，不是“模型不会写计划”，而是默认的计划写作可能出现几种高风险失真：

- 需求还不清楚，就先写出一份看起来完整的计划
- 任务其实很小，却被过度工程化成正式计划文档
- 计划里写了很多路径和代码，但这些路径和接口根本没验证过

这几种失真并不是每次都会出现。在 2026 年 12 月的模型评测里，没有 skill 的模型遇到模糊需求时已经会先提问，只改一行代码的修复也不会写计划；但规划数据库迁移时，三轮里它都没有打开过仓库里的任何文件（见 4.12）。

如果没有明确流程，常见问题通常集中在 10 类：

| 问题 | 典型后果 |
|------|----------|
| 不先检查需求清晰度 | 基于误解写出“幽灵计划”，执行时大面积返工 |
| 不先做适用性判断 | 单文件小改动也写成大计划，计划成本高于执行成本 |
| 路径未验证 | 计划里出现不存在的文件、行号或模块 |
| 计划里混入完整实现代码 | 给人“已经想清楚了”的错觉，实际执行时大概率重写 |
| 不区分风险等级 | migration、auth、public API 变更和普通功能被同样对待 |
| 没有回滚步骤，或者回滚撤销不了改动 | 步骤失败后退不回去，或者一回滚就毁掉之后写入的数据 |
| 缺少精确验证命令 | 步骤结束只能写“检查是否可用” |
| 没有审阅者视角 | 计划结构看似正确，但任务依赖、并行关系、验证命令逻辑有漏洞 |
| 执行偏差无协议 | 实际情况和计划不一致时，没人知道该继续、修订还是重写计划 |
| 计划没有存到项目约定的位置 | 没人会去看，也就没人照着做 |

`writing-plans` 的设计逻辑，就是先回答“现在是否已经清晰到足以规划、值不值得写正式计划、仓库里哪些路径是真的、哪些只是推断、任务风险有多大、计划写到什么粒度才合适”，再允许进入真正的计划写作。

## 3. 与常见替代方案的对比

先看它与几种常见做法的区别：

| 维度 | `writing-plans` skill | 直接让模型“写个实施计划” | 把需求顺手拆成 TODO 列表 |
|------|-----------------------|----------------------------|---------------------------|
| 需求清晰度门禁 | 强 | 中 | 弱 |
| 适用性判断 | 强 | 中 | 弱 |
| 路径验证纪律 | 强 | 弱 | 弱 |
| 模式分级 (`SKIP/Lite/Standard/Deep`) | 强 | 弱 | 弱 |
| 风险 / rollback 设计 | 强 | 中 | 弱 |
| 对写完的计划做机械检查 | 强 | 弱 | 弱 |
| 审阅回路 | 强 | 弱 | 弱 |
| 执行偏差处理 | 强 | 弱 | 弱 |
| 计划可执行性 | 强 | 中 | 弱 |

它的价值不只是让计划“更完整”，更在于把路径、范围和执行逻辑都写明确，成为一份可信的工程文档。

## 4. 核心设计逻辑

### 4.1 把需求清晰度门禁放在第一位

`writing-plans` 的第一道门禁不是复杂度判断，而是需求清晰度门禁。它先判断需求是否已经“清晰到足以规划”，并在必要时 STOP and ASK。如果需求已经点名了具体文件，说清了行为要怎么变，范围也明确，就不再提问，直接进入 2 号门禁。

这层设计非常关键，因为计划工作的最大浪费，往往不是步骤拆得不好，而是计划写错了问题。它明确要求检查：

- 目标是否具体
- 范围边界
- 成功标准
- 约束与兼容性
- 边界情况与错误处理（只针对 Standard / Deep）

需要满足其中几项，取决于任务大概会用哪种模式。看起来会走 `SKIP` 的任务一项都不要求；`Lite` 只要求目标具体；`Standard` 还要求说清范围边界和边界情况，如果要改公共接口，还得说明约束；`Deep` 则五项都要满足。

同时它要求澄清问题只问 WHAT，不问 HOW，并且最多问两轮，防止过度追问。两轮之后如果还有不清楚的地方，就在计划头部把每个假设标为 `[Assumption]`，再继续规划。这种设计很成熟，因为它同时防止两种失真：

- 需求太模糊还硬写计划
- 一个本来清楚的小任务被连续盘问

评估也说明，这道门禁的作用是有限的。在 2026 年 3 月评估的模糊需求场景里，baseline 模型也能自然提问，所以差距没有清晰功能场景那么大；在 2026 年 12 月的模型评测里，没有 skill 的模型同样会先提问再规划。这道门禁带来的是固定的形式：明确声明 STOP，并对照列出的触发条件，说明还缺什么信息。

### 4.2 适用性门禁比“计划写得好不好”更重要

`writing-plans` 在 2 号门禁先判断任务是不是值得写正式计划，并分成：

- `SKIP`
- `Lite`
- `Standard`
- `Deep`

这层设计非常有辨识度，因为很多计划失败并不是计划内容本身差，而是任务压根不该写正式计划。这道门禁按下面的信号分类：

- 单文件、<30 行、没有跨模块依赖的改动：直接执行
- docs-only、config-only：`SKIP`；几个文件必须保持一致时用 `Lite`
- 其他在一两个模块内、约 200 行以下的改动：`Lite`
- 涉及三个及以上模块，或 200-800 行的改动：`Standard`
- 涉及高风险区域（见 4.4）的改动，不论大小：至少 `Standard`
- 需要回填、约束或转换已有数据的工作，跨模块的架构变更，或超过 800 行的改动：`Deep`

同时符合几条时，取其中最高的模式；也就是说，改动再小，只要涉及高风险区域，就至少是 `Standard`。这里的行数都是估算，因为这时还没有写代码：skill 根据预计要改的文件和模块来估，估算值落在两档交界处时，取较高的一档。

它解决的是“计划的形式重量和任务复杂度不匹配”的问题。2026 年 3 月评估里的 docs-only 场景就是最直观的例子：with-skill 正确走 `SKIP`，而 without-skill 虽然也意识到不需要大计划，但仍直接输出了大段 README 内容，跳过了显式决策和适用性说明。

这条规则有时也会把模式定得过高。在 2026 年 12 月的模型评测里，skill 三次规划新增 `/healthz` 接口，其中两次把它算作公共 API 变更，为几十行的改动写了 100 多行的 `Standard` 计划。纯新增的接口算不算 API 契约变更，报告里还没有定论。

### 4.3 仓库发现门禁要求每个路径都带四种标签之一

在真正写进任何路径之前，`writing-plans` 要求每个路径都标上：

- `[Existing]`：已经用 Glob 或 Read 确认存在
- `[New]`：将要新建，并且确认过上级目录存在
- `[Inferred]`：按项目惯例推断，没有直接确认过
- `[Speculative]`：猜测，只在 Degraded 模式下使用

这层设计非常关键，因为“计划文档里的路径是真是假”决定了计划能否执行。它还进一步规定：

- 没读过文件就不要写行号
- 没验证过接口就不要写完整实现代码
- repo 不可访问时进入 Degraded 模式，所有路径统一降级为 `[Speculative]`

这使计划文档里的路径状态从隐式猜测变成显式声明。其中一部分还会由脚本核对：检查脚本（见 4.8）加上 `--repo` 运行时，会确认每个 `[Existing]` 路径确实存在，每个 `[New]` 路径确实还不存在。脚本不核对 `[Inferred]` 路径。

两次评估都提供了支持这道门禁的证据。2026 年 3 月，with-skill 的文件地图全部标注了路径状态，without-skill 则把根据 handler 文件名推断出来的端点写进了输出。2026 年 12 月，差别在于计划以什么为依据：在迁移场景里，没有 skill 的模型从没打开过仓库，写出的计划也没有提到仓库实际使用的迁移工具（见 4.12）。

### 4.4 范围与风险门禁不是附属项

`writing-plans` 在 4 号门禁从两方面判断风险：估算的改动规模，以及改动涉及的区域，取其中较高的一个。结果以 Low、Medium 或 High 写进计划头部，并据此决定：

- 是否需要 rollback（Medium 和 High 需要）
- 是否需要 phased validation checkpoints（因规模大而判为 High 时需要）
- 是否必须给出 dependency graph（因规模大而判为 High 时必须）

以下区域不论改动大小都算 High 风险，所以这类计划里的每个任务都要写明回滚，除非任务自己标明是 Low 风险：

- auth/authz
- payment
- database schema 或已存储的数据
- public API 契约
- concurrency
- infrastructure

这层设计很成熟，因为计划文档如果只会写“怎么做”，不会写“怎么退”，那在真实工程里很难被信任。migration 模板就是这层设计的极端体现：它要求分阶段、每阶段 rollback、每阶段 validation，而不是一把梭。

只写下要求还不够。早期版本的评分卡和审阅清单里都列了回滚，但两处都不阻塞，漏写回滚的计划照样能通过。现在，回滚是评分卡里的 Critical 项（`C6`），也是审阅清单里的阻塞项（`B7`）。回滚能不能真正撤销这个任务，失败能不能在还可以回滚的时候就被发现，则由 `SB6` 判断，它同样会阻塞。例如，把其他代码已经开始写入的列重新清空，这样的回滚通不过审阅，因为它会毁掉之后写入的数据。

### 4.5 把模式深度控制得这么细

`writing-plans` 的 `Lite / Standard / Deep` 不只是篇幅不同，每种模式要求写的内容也不同：

- `Lite`：只有 5-15 行 checklist，直接写在回复里并马上执行；不写 fenced code block，不走审阅回路，也没有执行交接
- `Standard`：完整计划文档，只允许接口级代码块，强制 1 轮审阅
- `Deep`：完整计划 + dependency graph + phased validation + 每阶段 rollback + 最多 3 轮审阅

这层设计的意义，在于防止“所有计划都往最重格式靠拢”。如果没有 mode-specific contract，模型很容易把每个任务都写成 Deep 计划，导致：

- 文档负担过重
- 执行者注意力被低价值细节分散
- 实际工作迟迟不能开始

而 mode-specific 深度控制，正是在保证计划“够用”的同时，避免过度工程化。

开始执行之后，模式仍然可以调整。判断的依据仍然是 4.2 里的信号：如果发现改动其实符合模式更高的信号，例如必须转换已有数据，就改用那个信号对应的模式。`Lite` 清单超出规定的长度时，也改成 `Standard` 计划。skill 会先说明升级的原因，再补上新模式要求的内容。如果规模完全估不出来，又不涉及高风险区域，就先用 `Lite`，之后靠这条规则升级。规则只保留一份，放在 `references/applicability-gate.md` 里，而且不另外规定阈值，因为早期的几份写了不同的阈值。

### 4.6 明确禁止在计划里写完整实现代码

这个 skill 对代码粒度有非常严格的限制：

- `Lite` 不写 fenced code block
- `Standard / Deep` 强制使用 `[interface]`、`[test-assertion]`、`[command]`、`[speculative]` 这些代码块标签；其中 `Deep` 还可以包含 data flow sketches、migration SQL、sequence outlines
- 明确禁止完整实现代码进入计划

这层设计非常关键，因为完整实现代码在计划阶段最容易制造一种错觉：看起来计划很具体，实际上这些代码既没编译，也没跑测试，而且很可能在真正实现时被整体推翻。

在 2026 年 3 月评估的 clear feature 场景里，without-skill 的最大问题之一正是直接在计划里写了完整 Config struct、handler 逻辑和 token service 代码；with-skill 则只保留接口级轮廓和测试级断言。这说明 `writing-plans` 的目标不是提前编码，而是划清计划应该写到哪里为止。

### 4.7 每个任务都必须带精确 verification command

`writing-plans` 明确要求每个 task 至少有 1 个 runnable verification command，而且不能用“check that it works”这类模糊表达。

这层设计非常重要，因为计划是否可执行，不取决于步骤写得多漂亮，而取决于执行者能不能在每一步后客观判断：

- 成功了没有
- 通过的只是编译，还是行为本身也正确
- 是局部验证，还是更大范围的回归检查

这也是 reviewer checklist 中 `SB3` 被列为 Standard / Deep 阻塞项的原因之一：如果 verification command 跑得通，但根本不验证声称的行为，那这份计划在逻辑上仍然不成立。

检查脚本（见 4.8）只能判断有没有写出命令。如果一个任务唯一的验证是“run tests, verify pass”，没有给出具体命令，就通不过检查；但任务改了行为，却只用 `go build ./...` 验证，脚本照样会放行。命令能不能证明声称的行为，要由 `SB3` 来判断。

### 4.8 审阅回路必须执行，而且独立于自检

`writing-plans` 在写完计划后要求两步：

1. 自检 / 格式门禁
2. 审阅回路 / 内容门禁

并明确规定：

- `Lite` 跳过审阅回路
- `Standard` 必须 1 轮，`Deep` 最多 3 轮
- 修好阻塞问题之后，只要还有剩余的轮次，就再审阅一遍
- 最后一轮仍然发现阻塞问题时，在执行交接之前停下来，由用户决定怎么办
- 审阅回路不因为自检全过而省略

这层设计很有深度，因为它承认了一件事：格式正确不等于逻辑正确。评分卡能发现：

- path label 缺失
- 计划里混入了完整实现代码
- verification command 缺失
- 有风险的任务缺少 rollback 步骤
- 模板里的占位符没有填

但审阅回路才能发现：

- 任务依赖顺序其实不成立
- 并行任务共享写同一个文件
- 命令跑得通但验证不了目标行为
- 计划悄悄超出了原定范围
- rollback 发现不了失败，或者撤销不了改动

这也是为什么 `references/reviewer-checklist.md` 特别把 `SB1`、`SB3`、`SB4` 和 `SB6` 标成 Standard / Deep 的 blocking items。

评分卡分三档：7 个 Critical 项必须全部通过，5 个 Standard 项至少通过 4 个，4 个 Hygiene 项至少通过 3 个。只有 Critical 项能单独拦下一份计划。

对于已保存的计划，自检里能机械判断的部分由脚本完成：`scripts/lint_plan.py` 负责 `C1`-`C4`、`C6`、`C7`，以及 `C5` 里的 Goal 一行，评分卡的其余内容由作者判断。`Lite` 清单则靠通读来检查。如果脚本的调用被拒绝，skill 会通读计划来检查这几项，并在执行交接里说明脚本没有运行。有些文字只是看起来像文件路径，例如 Go 的导入路径和包目录，脚本不会对它们报问题。在 2026 年 12 月模型评测的第一轮里，就有一条这样的误报，让模型把一句准确的说明改得含糊了。

脚本没有报出问题，只能说明格式合格。skill 自己早期的迁移示例里，回填那一步的回滚会清掉上线之后写入的值，而脚本对它一个问题也报不出来。

有 subagent 可用时，由 subagent 来审阅，它没有作者的上下文；否则就在同一个会话里换成质疑者的视角，重读一遍计划。两种方式用的是同一份清单。给 subagent 的提示词会粘贴 `references/reviewer-checklist.md` 的全文，不再自己另存一份，因为早期写在提示词里的那份副本漏掉了整个 Substance 部分。

### 4.9 `SKIP` 和 Degraded 模式都是正式的分支

这个 skill 有两个非常成熟的边界设计：

- `SKIP`：任务不需要正式计划
- `Degraded 模式`：repo 不可访问，路径无法验证

它们的重要性在于，它们都在阻止模型“继续假装一切正常”。如果没有 `SKIP`，docs-only 变更会被过度工程化；如果没有 `Degraded 模式`，路径验证失败时模型会开始胡乱补文件路径。

Degraded 模式不会放松风险门禁。所有路径都标为 `[Speculative]`，代码块只保留 `[speculative]` 接口草图，计划里还要列出应该先运行的仓库调查命令，但 4 号门禁照常执行。改动涉及哪些区域，从需求本身就能看出来，所以缺少仓库证据不会降低风险等级。

golden fixtures 覆盖了这两个分支，说明它们不是边角补丁，而是 skill 正常 contract 的组成部分。评估覆盖的范围要小一些：其中有应该走 `SKIP` 的任务，但没有哪个场景让仓库不可访问，所以 Degraded 模式还没有在模型上测过。

### 4.10 计划更新协议很关键

`writing-plans` 不把计划当成一次性静态文档，而是明确规定执行偏差时要记录：

- `[Deviation]`
- planned X -> actual Y
- reason
- impact
- downstream adjustment

并分成：

- Trivial
- Significant
- Breaking

这层设计非常有工程价值，因为计划执行过程中偏差是常态。真正重要的是偏差出现时，团队有没有共同语言来判断：

- 记一下继续走
- 改后续任务
- 暂停并重规划

特别是 `>30%` 任务出现显著偏差时要求重新评估计划，这让计划文档不再是“写完就失效”的静态产物，而是可维护执行文档。

### 4.11 模板体系是核心支撑 vs 装饰

`writing-plans` 不是一份泛化 planning prompt，而是为不同类型任务提供了 plan template：

- feature
- bugfix
- refactor
- migration
- API change
- docs-only

每种模板都把该类任务最重要的 section 固化下来。例如：

- feature 强调向后兼容性
- bugfix 强调 bug reproduction 与 regression scope
- migration 强调 phased execution、rollback、validation、lock analysis
- docs-only 模板主要服务 `SKIP` / `Lite`

这种设计很好地解决了“不同任务的计划长得都一样”的问题，让计划结构与任务类型真正对齐。

migration 模板的早期版本给过错误的 PostgreSQL 建议。现在的版本对照 PostgreSQL 官方文档的源码重写过，并列出了各步骤依据的事实，例如哪些语句会拿什么锁、`SET NOT NULL` 在什么条件下可以跳过全表扫描。这些事实没有在真实数据库上验证过。如果用的是其他数据库，模板要求先查那个数据库的文档，再套用这些语句。

### 4.12 实测到的增量，在于计划以仓库的真实情况为依据

评估说明，规划里有几件事 baseline 模型本来就能做好。在 2026 年 12 月的模型评测里（一个模型，四个场景），凡是不依赖 skill 自身格式的检查，有没有 skill 都能通过。没有 skill 时，模型已经会：

- 遇到模糊需求先提问，再规划
- 修复一行代码时不写计划文档
- 按安全的步骤给 PostgreSQL 大表加上 `NOT NULL`
- 按 `CLAUDE.md` 的规定存放计划

差别出现在迁移场景，而且三轮结果一致。有 skill 时，模型会：

- 在仓库里调用 10 到 30 次工具，而没有 skill 的模型一次也没有调用
- 写明仓库实际使用的迁移工具 goose
- 写上 `-- +goose NO TRANSACTION`，让 `ADD CONSTRAINT … NOT VALID` 和 `VALIDATE` 不在同一个事务里，这样全表扫描期间不会一直持有 ACCESS EXCLUSIVE 锁
- 把计划存成文件，尽管需求里没有这样要求

2026 年 3 月的评估给出的差距要大得多：有 skill 时通过率为 98.5%，没有 skill 时为 44%。但其中大部分断言检查的是 skill 自己的标签和标题，例如门禁、路径标签、代码块标签、模式判定、审阅回路和输出契约。它们说明格式得到了遵守，不能说明计划更好。

这说明 `writing-plans` 的核心价值不只是“更会拆步骤”，而在于计划是根据真实的仓库写出来的，并且路径、命令、风险和回滚都写成了执行之前就能检查的形式。这样做是有代价的：在 12 月评测的 16 次计分调用里，有 skill 的调用费用是没有 skill 的 3.9 倍，而上面列出的改进只出现在四个场景中的一个。

### 4.13 计划保存到项目约定的位置

需要存成文件的计划，按下面的顺序选位置，用第一个符合的：

1. `CLAUDE.md`、`AGENTS.md`、`CONTRIBUTING.md` 等项目说明里写明的位置
2. Claude Code 的 `plansDirectory` 配置
3. 已经存在的 `docs/plans/`
4. 项目根目录，文件名加上 `plan-` 前缀，便于和其他文件区分

项目说明排在最前面，是因为项目通常用文字写明自己的约定，而不是写在某个固定的配置键里；计划如果存到没人看的地方，也就没人会照着做。项目说明还优先于 `Lite` 的默认做法：清单平时只写在回复里，但如果项目规定了计划放在哪里，就要保存下来。

### 4.14 skill 自己的规则和示例也要互相核对

2026 年 12 月的一次评审发现，原有的检查只看计划的格式，而 skill 自己的几条规则却互相矛盾。例如，两个文件写了不同的升级阈值，有些标为正确的示例没有写验证命令。现在用三种办法防止这类问题：

- 审阅清单和升级规则各自只存在于一个文件里；必须写在几个文件里的规则由测试核对是否一致，例如高风险区域清单；模式表和决策树则用多种大小和风险的组合逐一比较
- 每个测试样例、`references/golden-scenarios.md` 里的每个正确或错误的示例，以及每个模板骨架，都由 `scripts/lint_plan.py` 评判，和检查真实计划时用的是同一个脚本
- `scripts/mutation_sweep.py` 在 skill 的副本上每次破坏一条规则，并要求测试能够发现

这些测试都不调用模型，只能说明各个文件在测试覆盖到的规则上是一致的，不能说明模型会照着做。要看模型的表现，得用 `scripts/model_eval.py` 对比有 skill 和没有 skill 的运行结果（见 4.12）。

## 5. 这个设计解决了哪些具体问题

结合当前 `SKILL.md`、关键 references 和评估报告，可以把它解决的问题归纳为：

| 问题类型 | skill 中的对应设计 | 实际效果 |
|----------|-------------------|----------|
| 需求模糊时硬写计划 | 需求清晰度门禁 | 计划更少返工 |
| 小任务也被过度工程化 | 适用性门禁 + `SKIP/Lite` | 计划成本更合理 |
| 计划里出现幽灵路径 | 仓库发现门禁 + 四标签体系 + `lint_plan.py --repo` | 文件地图更可信 |
| 计划提前写成实现代码 | Code Level by Mode + anti-examples | 计划边界更清楚 |
| 风险任务没有 rollback | 范围与风险门禁 + `C6` / `B7` / `SB6` + templates | 执行更安全 |
| 步骤不可验证 | Mandatory verification commands | 计划更可执行 |
| 结构对了但逻辑仍错 | 审阅回路 | 计划更稳健 |
| 执行偏差无人处理 | 计划更新协议 | 计划更可维护 |
| 计划存到没人看的地方 | Plan Save Location 规则 | 计划就在项目约定的位置 |
| skill 自己的规则或示例互相矛盾 | 规则只保留一份 + 示例由检查脚本评判 + mutation sweep | 测试覆盖到的规则一旦互相矛盾，测试就会报错 |

## 6. 主要亮点

### 6.1 4 个门禁的前置流程是整个 skill 的核心骨架

它先判断能不能计划，再判断值不值得计划，再判断路径是否可信，最后判断风险有多大，这些都在动笔写计划之前完成。

### 6.2 `SKIP / Lite / Standard / Deep` 模式选择非常实用

它把 docs-only、小 bugfix、普通 feature 和迁移明确区分开来，避免一刀切。改动再小，只要涉及高风险区域，也会用更高的模式。

### 6.3 路径四标签体系很有辨识度

这让计划中的文件路径从“看起来合理”变成“状态明确、可追溯”，检查脚本还会拿 `[Existing]` 和 `[New]` 与仓库对照。

### 6.4 代码块语义标签有效阻止了计划变成伪实现

`[interface]`、`[test-assertion]`、`[command]` 让计划保持在正确粒度。

### 6.5 审阅回路让计划从“格式正确”升级成“逻辑可信”

这是它区别于普通 checklist 生成器的重要设计。审阅看的是脚本看不出来的内容：任务顺序、并行任务会不会写同一个文件、命令能不能验证声称的行为、范围有没有超出，以及回滚是否真的有效。

### 6.6 实测到的增量，在于计划贴合仓库，而不在普通任务拆解

评估已经说明：baseline 模型也能做部分自然提问和简单任务拆解；skill 实际带来的，是以仓库为依据的计划（见 4.12）。这些证据也有局限：

- 2026 年 12 月的评测只用了一个模型，每轮里每个场景只调用一次
- skill 是按名字调用的，所以没有测它能不能自己触发
- 评测禁用了 Agent 工具，所以没有测到审阅 subagent
- 判分程序是看过它对这批答案的判定之后才修正的，在新答案上是否可靠还没有检验过
- 没有哪个场景测过 Degraded 模式或计划更新协议

## 7. 什么时候适合用，什么时候不该硬用

| 场景 | 是否适合 | 原因 |
|------|----------|------|
| 多文件 feature / bugfix / refactor / migration | 非常适合 | 这是核心场景 |
| 跨模块或高风险的任务 | 非常适合 | 涉及三个及以上模块或高风险区域时，至少用 `Standard`；要转换已有数据，或者跨模块改架构时，用 `Deep` |
| docs-only、config-only、小修补 | 不一定需要正式计划 | 往往应走 `SKIP` 或 `Lite` |
| 单文件、<30 行、5 分钟内可完成的小改动 | 不适合正式计划 | 适用性门禁会直接跳过，除非涉及高风险区域 |
| repo 不可访问但仍要先给执行框架 | 适合 | 可进入 Degraded 模式 |

## 8. 结论

`writing-plans` 的真正亮点，不是它能把需求拆成更多步骤，而是它把实施前规划中最容易失真的部分系统化了：先澄清需求，再判断是否值得规划、该用哪种模式，再验证路径和技术栈，再判断风险，然后通过接口级代码块、精确验证命令、风险任务的回滚步骤、检查脚本、审阅回路和偏差处理协议，把计划变成一份可执行、可修订、可审查的工程文档。

从设计上看，这个 skill 很清楚地体现了一条原则：**高质量实施计划的关键，不是任务拆得越细越好，而是让计划先建立在清晰需求和可信路径上，让执行者知道每一步怎么验证、知道哪里可以并行、知道高风险步骤如何回滚，也知道现实偏离计划时应当如何更新这份计划。** 这也是它特别适合 feature planning、migration planning 和复杂 bugfix planning 场景的原因。

## 9. 文档维护

当以下内容发生变化时，这份文档应该同步更新：

- `skills/writing-plans/SKILL.md` 中的 4 个门禁、执行模式、输出契约、计划保存位置、评分卡、审阅回路、Degraded 模式或计划更新协议发生变化。
- `skills/writing-plans/references/requirements-clarity-gate.md`、`applicability-gate.md`、`repo-discovery-protocol.md`、`reviewer-checklist.md`、`plan-update-protocol.md`、`anti-examples.md` 或计划模板中的关键规则发生变化。
- `skills/writing-plans/scripts/lint_plan.py` 的检查项，或 `skills/writing-plans/plan-document-reviewer-prompt.md` 的审阅说明发生变化。
- `evaluate/writing-plans-skill-eval-report.md` 或 `evaluate/writing-plans-skill-eval-report.zh-CN.md` 中支撑本文判断的核心结果发生变化，例如用 `skills/writing-plans/scripts/model_eval.py` 重新做了一次评测。

建议按季度复查一次；如果 `writing-plans` 的门禁结构、模式选择、路径标注体系或审阅回路有明显重构，则应立即复查。

## 10. 相关阅读

- `skills/writing-plans/SKILL.md`
- `skills/writing-plans/references/requirements-clarity-gate.md`
- `skills/writing-plans/references/applicability-gate.md`
- `skills/writing-plans/references/repo-discovery-protocol.md`
- `skills/writing-plans/references/reviewer-checklist.md`
- `skills/writing-plans/references/plan-update-protocol.md`
- `skills/writing-plans/references/anti-examples.md`
- `skills/writing-plans/references/golden-scenarios.md`
- `skills/writing-plans/references/plan-templates/migration.md`
- `skills/writing-plans/plan-document-reviewer-prompt.md`
- `skills/writing-plans/scripts/lint_plan.py`
- `skills/writing-plans/scripts/model_eval.py`
- `evaluate/writing-plans-skill-eval-report.md`
- `evaluate/writing-plans-skill-eval-report.zh-CN.md`
