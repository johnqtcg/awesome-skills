---
title: update-doc skill 设计解析
owner: awesome-skills maintainers
status: active
last_updated: 2026-12-29
applicable_versions: current repository version
---

# update-doc skill 解析

`update-doc` 是一套围绕仓库文档同步设计的防漂移更新框架。它的核心设计思想是：**文档更新的关键在于基于仓库证据只更新真正受影响的文档、避免超范围重写、让每个修改都能追溯到代码来源，并在交付时说明哪些信息已经确认、哪些内容在仓库里根本找不到，以及后续怎样避免文档再次落后于代码。** 因此它把变更范围门禁、受众与语言门禁、项目类型路由、命令来源门禁、命令可验证性门禁、输出模式路由、Codemap 输出契约、CI 文档漂移护栏和质量评分卡串成了一条固定流程。

## 1. 定义

`update-doc` 用于：

- 在代码变更后同步 README、`docs/`、codemap 等仓库文档
- 在没有指定具体改动时，检查仓库文档是否已经落后于代码
- 生成基于证据的文档补丁，而不是泛化重写
- 根据仓库类型选择不同的文档结构
- 用轻量 / 完整两种输出模式控制更新粒度
- 为后续文档漂移补上 CI 与维护护栏

只有用户输入 `/update-doc` 时，它才会运行。frontmatter 设置了 `disable-model-invocation: true`：本仓库的 skill 编写指南要求，会修改文件的 skill 都要由用户主动触发。

它输出的不只是文档改动，还包括：

- 变更文件
- 证据映射
- 命令验证
- 评分卡（在完整模式下）
- 待补缺口（在完整模式下必需；轻量模式暴露真实缺口时可出现）

从设计上看，它更像一个“文档同步治理框架”，而不是一个泛化的文档润色提示词。

## 2. 背景与问题

这个 skill 要解决的，不是“模型不会写文档”，而是代码发生变化后，文档更新任务天然容易出现几种高风险失真：

- 文档改了，但改过头了
- 文档写得很完整，但很多内容其实不是从仓库证据来的
- 文档这次补齐了，但下次又会漂移

如果没有明确流程，常见问题通常集中在 10 类：

| 问题 | 典型后果 |
|------|----------|
| 不先判断项目类型 | CLI README 被写成后端服务说明，monorepo 被写成目录树 dump |
| 只看到一部分改动 | 暂存、新建或已经提交的文件被漏掉，新增的模块在哪份文档里都没有提到 |
| 不先限制 diff 作用域 | 小改动引发整篇 README 重写，结构和导航被破坏 |
| 不区分轻量更新与全量更新 | 简单 patch 也输出一整套重构，大型改动却没有完整报告 |
| claim 不可追溯 | PR review 无法判断文档改动是否真来自代码证据 |
| 缺少 `Not found in repo` 纪律 | 信息缺口被模型自行脑补 |
| 命令按惯例填写 | 文档里写了项目没有定义、或者根本不用的命令 |
| 命令验证状态不清 | 用户看不出哪些命令跑过、哪些只是从源码推导 |
| codemap 没有固定 contract | 复杂仓库的架构文档结构不稳定、难维护 |
| 不考虑 CI drift | 文档短期同步，后续又再次落后于代码 |

`update-doc` 的设计逻辑，就是先回答“代码实际改了什么、当前仓库是什么类型、这次改动影响哪些文档、每条命令由哪个来源定义、应该做轻量 patch 还是 full update、每个 section 的证据在哪里、哪些信息在仓库中不存在”，再允许真正动手修改文档；交付之前，还要回答“未来怎样避免漂移”。

## 3. 与常见替代方案的对比

先看它与几种常见做法的区别：

| 维度 | `update-doc` skill | 直接让模型“更新 README/docs” | 把文档更新当作一次性写作任务 |
|------|--------------------|------------------------------|------------------------------|
| 项目类型路由 | 强 | 弱 | 弱 |
| diff 作用域控制 | 强 | 弱 | 弱 |
| 证据映射 | 强 | 弱 | 弱 |
| 逐条确定命令来源 | 强 | 中 | 弱 |
| 输出模式区分 | 强 | 弱 | 弱 |
| codemap 契约 | 强 | 弱 | 弱 |
| `Not found in repo` 纪律 | 强 | 中 | 弱 |
| CI 文档漂移护栏 | 强 | 弱 | 弱 |
| 结构化交付 | 强 | 弱 | 弱 |

它的价值，不只是把文档“写得更好看”，而是把代码变更后的文档同步工作变成可追溯、可审查、可维护的更新流程。

## 4. 核心设计逻辑

### 4.1 修改文档之前，先过受众与语言门禁

这是 `update-doc` 的第二道门禁，紧跟在变更范围门禁（见 4.3）之后。它要判断：

- 目标读者是谁
- 输出语言应该是什么

这一步的价值，不在于给文档强行添加“受众标签”，而在于防止更新时把内容写给错误的人。例如：

- README 首屏通常主要服务外部读者或新贡献者
- ops 文档服务维护者
- codemap 服务想理解仓库结构的工程师

skill 也明确要求：如果用户没指定语言，就跟随仓库现有语言，而不是随意切换。这种设计避免了“文档更新后语气和语言层次漂移”的问题。2026 年 3 月的评估里，没有 skill 的模型本来就会沿用仓库的文档语言，所以这道门禁只是一层保险，评估没有测出它带来的提升。

### 4.2 项目类型路由是基础层

在真正改文档之前，`update-doc` 先把仓库路由成：

- Service / Backend
- Library / SDK
- CLI Tool
- Monorepo

发现脚本（`scripts/discover_doc_scope.sh`，见 4.3）会先给出一个初步判断。它根据仓库布局给四种类型打分，用 `LIKELY:` 和 `SCORES:` 输出结果。模型还要对照仓库的实际情况确认，因为只看布局可能判断错：放在 `cmd/` 下的 CLI 会被判成服务，所以要看入口是监听端口，还是完成一项任务后就退出。如果仍然拿不准，模型要写明自己的假设，并使用最接近的模板。模板放在 `references/project-routing.md` 里，它和其他参考文件一样，只在任务需要时才加载。

这层设计是整个 skill 的结构支点，因为文档更新是否合理，很大程度取决于你是不是在按正确的项目类型组织内容。比如：

- Service 文档要优先 runtime modes、config/env、ops commands
- CLI 文档要优先 install、usage examples、flags/options
- Monorepo 要优先 module index table 和子模块链接，而不是整棵目录树

2026 年 3 月的评估里，这是最稳定的 skill-only 差异之一：with-skill `3/3` 全对，without-skill `0/3`。尤其在 monorepo 场景里，without-skill 直接退化成目录树 dump，而 with-skill 走的是 module index + codemap 路径。这说明项目类型路由不是写作偏好，而是后续一切结构决策的前提。

### 4.3 变更范围门禁放在最前面，而且要求严格

`update-doc` 明确要求：

- 先合并四个独立的变更来源推断文档范围——工作区、暂存区、未跟踪文件、以及 `<base>...HEAD`；git 不可用时退回到受影响的代码路径
- 优先做受影响 section 的 patch
- 只有用户要求时才扩大成更大范围重写

这道门禁在 SKILL.md 里叫 Scope Discovery。第一条要求由 `scripts/discover_doc_scope.sh` 完成，skill 在阅读任何文档之前就会运行它。它的报告不只列出改动的文件，还会说明仓库以什么语言为主、每种命令由哪个来源定义、仓库可能属于哪种类型，以及已经有哪些文档和文档检查。项目类型路由、命令来源门禁和输出模式路由都从这份报告出发。

只看 `git diff --name-only` 不足以确定范围。该命令只报告已跟踪文件的未暂存改动，所以暂存过的改动、刚建好还没 add 的新模块，它都看不到——而新模块恰恰是最需要补文档的那类变更。脚本取四个来源的并集，并把无法解析的来源明确标出来，模型也要在回复里说明这一点。这样范围不完整时，用户会看到如实的说明，而不会以为“没有任何改动”。

另外三条规则用来避免低估改动的范围：

- **范围为空，不等于文档已是最新。** 在默认分支上推送之后，默认 base（通常是 `origin/HEAD`）已经包含 HEAD，所以 base 区间必然为空。这时报告会给出 `HEAD_IN_BASE: yes`；如果其他来源也没有改动，还会给出 `SCOPE: EMPTY`。SKILL.md 写明了每种情况的下一步：改动已经提交的，用 `--base` 重跑；只想检查文档是否过时的，审查整个仓库；两者都不是的，询问用户要记录哪次改动。
- **新增和删除的源码文件单独列出。** `--name-only` 的结果不区分新增、删除和修改，删掉一个 worker 看起来就像只改了一行。`NEW_SOURCE:` 和 `DELETED_SOURCE:` 把它们区分开。`DELETED_SOURCE:` 还包括被移动文件的旧路径，因为仍在引用旧路径的文档已经过时了。模型随后要在文档里搜索每个被删除的路径，以及这些文件原来定义的命令、路由和环境变量。
- **报告不完整，这次运行就算失败。** 只有脚本以 0 退出，并且最后一行是 `=== END ===`，结果才有效。

这层设计非常关键，因为很多文档更新任务其实不是“重写 README”，而是“修 1-2 处已经和代码不一致的地方”。如果没有 diff scope 纪律，模型很容易顺手把整篇文档重排一遍，结果：

- 导航被打乱
- 标题顺序改变
- 用户原本满意的结构被无关重写

2026 年 3 月的评估里，最大的质量差距之一正来自这里：轻量 CLI patch 场景下，without-skill 额外添加了 “How It Works” 和 “Error Handling”，而 with-skill 只修补真正过时的 flag 文档。这说明限制 diff 作用域的核心价值，是让文档更新“对症下药”，而不是“借机重写”。那次评估测的版本只用 `git diff --name-only` 判断范围，所以结果只能说明 skill 在修改时更克制，不能说明发现脚本的效果，因为脚本是后来才加的。

### 4.4 Lightweight / Full 输出模式

这个 skill 不把所有更新任务都当成同一种工作，而是分成：

- 轻量模式（lightweight）
- 完整模式（full）

SKILL.md 的输出模式路由（Output Mode Routing）用三条规则决定选哪种模式。规则按顺序检查，第一条满足条件的规则生效：

1. 完整模式，满足以下任意一项即可：要求新建或重构 codemap；README 或文档大幅重组；要记录新的 API、运行模式、部署方式或 config/env 键；影响多个模块；用户要求审计或评分卡。
2. 轻量模式，必须同时满足：最多改 2 个文档文件；没有要求输出 codemap；改动只涉及措辞、更新命令、修复链接或单个小节；发现脚本的报告给出 `LIGHTWEIGHT_ALLOWED: maybe`。
3. 其他情况一律用完整模式。

固定顺序是为了消除歧义。如果每种模式各有一份触发条件，同一个改动可能两边都满足，却没有规则决定选哪个。另外，模式只能从轻量升到完整，不能反过来：修改一旦超出已发现的范围，skill 就切换到完整模式并说明这一点，之后不再回到轻量模式。

规则 2 里能从 git 直接看出来的部分，由脚本判断，不交给模型。改动新增或删除了源码文件，或者没有 git、无法知道改了什么时，脚本会输出 `LIGHTWEIGHT_ALLOWED: no`。一次实际运行说明了为什么需要这样做（见 4.15）：模型明明看到了 `NEW_SOURCE: 1`，却认为只有一个小节要改，仍然选了轻量模式。规则只写成文字时，模型会拿它和自己对改动大小的判断去权衡；报告里直接给出结论，就不会有这个问题。

模式还决定了回复的结构。两种模式都要报告变更文件、证据映射和命令验证。完整模式一定要加上待补缺口和 12 项评分卡，小修补也不例外。12 项检查里至少有 10 项通过，并且没有编造的内容，评分卡的结果才是 `PASS`。标为 `N/A` 的检查必须写明理由，而且不会减小分母，这样读者看到的是真实的检查范围，而不是被抬高的比例。

这层设计很成熟，因为它同时解决了两个问题：

- 小改动不该背上过重报告成本
- 大改动不能只给一个简短 patch 而没有完整审计信息

2026 年 3 月的评估里，without-skill 完全没有这个模式概念，结果在简单场景里改得太多，在复杂场景里又给得太少。with-skill 的差异化优势，正是在“更新粒度”和“报告粒度”同时受控。当时的版本仍是每种模式各有一份触发条件，按顺序检查的规则是后来才加的。

### 4.5 证据映射是核心增量 vs 附属表格

`update-doc` 要求每个改动 section 都能映射到仓库证据，并写明路径和行号。常见的证据有：

- 代码入口
- env/config 读取
- 路由 / handler
- Makefile / CI / runtime script
- 依赖清单

证据的种类还决定了文档能写到什么程度。源码里有 `os.Getenv("X")`，能证明服务会读取 `X`，但不能证明 `X` 是必填的。CI 里有某个步骤，能证明 CI 会运行这条命令，但不能证明开发者应该在本地运行它。已有的文档文字单独拿出来，什么也证明不了。完整的对照表在 `references/update-doc.md` 里。

它真正要解决的是“文档里的说法能不能核查”这个问题。2026 年 3 月的评估也很清楚地说明：

- baseline 模型在事实准确性上已经不差
- 真正的差距在于 with-skill 能把 claim 结构化映射回源码

也就是说，这个 skill 并不是主要提升“对不对”，而是主要提升“能不能证明为什么对”。这对 PR review、后续维护和多人协作都很重要。

### 4.6 `Not found in repo` 纪律必须强制存在

skill 明确要求：

- 仓库里找不到的信息，要写成 `Not found in repo`；写之前必须先搜索过，而且所用的搜索本来能找到它
- 不要编造 API、路由、环境变量、端口、任务（job）或依赖

这层设计非常关键，因为模型为了让文档“更完整”，可能会补上看起来合理但仓库里没有证据的内容。凭推测写出来的小节，比没有这个小节更糟，因为它会让读者以为仓库里真有这些东西。

`update-doc` 的做法是把缺口保留下来，而不是把缺口伪装成答案。这种设计短期看会让文档“没那么满”，但长期看能减少文档误导。2026 年 3 月的评估里，两种配置都没有编造内容，所以测出的差异没有那么大：在 monorepo 场景中，只有 with-skill 明确标出了缺失的信息。

### 4.7 命令可验证性门禁不把内部标记塞进用户文档

这个 skill 对命令验证的态度很细：

- 跑过的命令，在 assistant response 里说明
- 没跑过的命令，也要诚实说明
- 但默认不要把 “Not verified in this environment” 之类标签直接塞进面向用户的文档

命令有没有运行过，不影响文档里写什么。文档中的命令取自定义它的来源（见 4.14），而不是靠运行得来。

这层设计很成熟，因为它区分了两件事：

- 对用户和团队诚实
- 不把内部工作流噪音泄漏到正式文档

也就是说，verification state 属于交付报告，不一定属于文档正文。这个边界如果不划清，很容易把 README 写成带内部审计标签的半成品。

### 4.8 Anti-Patterns 会被单独列出来

`update-doc` 的 Anti-Patterns 不只是一般性写作建议，而是直接针对文档更新中的常见坏行为：

- 把验证状态标签、评分卡或证据表泄漏进用户文档
- 为了“更完整”把 README 首页写成维护者手册
- 为了简化删除有用 ToC
- 添加“这份文档适合……”之类的作者说明
- 只更新输出示例，而不保留 input -> result -> output-shape 的读者路径
- 只按未暂存的改动判断范围，结果新增的模块在哪份文档里都没有提到
- 改动已经提交到默认分支，却把 `SCOPE: EMPTY` 理解成“没有需要更新的内容”

这层设计的意义，在于提前把“看起来也说得通，但实际会伤害文档 UX”的行为做成显式禁止项。2026 年 3 月的评估里，without-skill 把 monorepo README 里的模块表格换成了完整的目录树，说明丢失有用的导航并不只是理论上的风险。它没有泄漏标签，没有添加作者说明，也没有把 quick start 挤到后面。最后两项与变更范围有关，是那次评估之后才加的。

### 4.9 独立的 Codemap 输出契约

当用户要求 codemap 时，`update-doc` 不是泛泛地生成几篇说明，而是要求按仓库形态生成 evidence-backed 的 contract 文件，例如：

- `docs/CODEMAPS/INDEX.md`
- `docs/CODEMAPS/backend.md`
- `docs/CODEMAPS/integrations.md`
- `docs/CODEMAPS/workers.md`（存在 workers / cron / queues 时）
- `docs/CODEMAPS/frontend.md`（存在 frontend 时）
- `docs/CODEMAPS/database.md`（存在 schema evidence 时）

并要求每篇 codemap 至少包含：

- last updated
- entry points
- key modules table
- evidence-backed data flow
- external dependencies
- cross-links

这层设计很关键，因为 codemap 不是普通 README patch，而是仓库结构文档。没有 contract，就很容易变成一篇随手写的架构笔记；有了 contract，codemap 才会形成稳定的可维护结构。2026 年 3 月的评估里，codemap completeness 是 skill-only 差异，也正说明这一点。

### 4.10 CI 文档漂移护栏是这个 skill 的后半程重点

`update-doc` 不把任务停在“这次文档已经同步了”，而是继续要求考虑：

- markdown lint
- link checker
- docs drift check
- ownership / update timing note

这层设计非常有治理价值，因为文档漂移本质上是一个持续问题，而不是一次性问题。如果只修当前 diff，不想后续 guardrail，文档很快还会再次过时。

markdown lint 和链接检查只能发现 Markdown 本身的错误，发现不了过时的内容。所以 `references/ci-drift.md` 里的漂移检查把一段代码路径和描述它的文档绑定在一起：改了代码却没改文档，构建就会失败。这项检查要拿分支和它的基准提交作比较，所以示例会拉取完整的 git 历史：默认只拉取一个提交，里面没有基准提交，检查在每个 PR 上都会报错。绑定的路径要少，只覆盖配置、公开 API 和运行入口，因为每次改源码都会触发的检查，很快就会被关掉。如果仓库的 CI 里没有文档检查，skill 会把它列为缺口，并给出最基本的下一步命令。

2026 年 3 月的评估里，CI 文档漂移护栏是 skill-only 能力之一，说明基础模型默认不会主动想到“这次更新之后，未来怎么防止再漂移”。这正是这个 skill 的长期价值所在。

### 4.11 README UX Rules 被放在结构规则里

对 top-level README，`update-doc` 明确要求：

1. value proposition 在 implementation detail 前
2. install / quick start 在维护者工作流前
3. 长文档保留 compact ToC
4. end-to-end example 在深度参考前

这层设计很有必要，因为 README 更新很容易在“补信息”的名义下变得越来越像内部维护手册。skill 的规则本质上是在保护 README 作为 homepage 的角色：先帮助读者理解项目和快速上手，再展开深层维护信息。2026 年 3 月的评估在这一点上没有测出差异，因为没有 skill 的模型本来也保持了合理的阅读顺序。

### 4.12 真正的增量在方法论，而不在事实提取

2026 年 3 月的评估说明，without-skill 在这些事实性内容上本来就做对了：

- 环境变量
- 端口
- API routes
- Makefile target
- docker-compose 基本说明

真正的差距在于：

- 没有 project-type routing
- 没有 diff 作用域纪律
- 没有输出模式
- 没有证据映射
- 没有质量评分卡
- 没有 CI 文档漂移意识
- 没有 codemap 契约

这说明 `update-doc` 的核心价值不是“让模型更会读代码”，而是“让模型以一种可追溯、可控、可维护的方式更新文档”。

### 4.13 发现脚本的输出是证据，不是定论

SKILL.md 要求按 `RESOLVED:`（见 4.14）记录每条命令，某种命令为 `NOT_FOUND` 时写 `Not found in repo`。这条规定让惯例默认值进不了文档，但也让解析器的 bug 直接变成文档的 bug。2026-12-14 的审查在普通仓库上找到了好几个这样的 bug：package.json 脚本值里的 `}`（如 `prettier "src/**/*.{ts,tsx}"`）让扫描提前结束，`build` 和 `test` 都变成 `NOT_FOUND`；pnpm 工作区的子包被写成 `npm run`，因为只在子包目录里找 lockfile，没去根目录找；`golangci-lint run`、`uv run pytest`、`go test -run` 被当成项目的运行命令；4 空格缩进的 Taskfile 读不出任何任务；`LINT := golangci-lint` 变成了 `make LINT`；Go 项目按惯例得到 `go vet` 作为 lint 命令，排在 CI 实际运行的 golangci-lint 前面。

修复遵循两条原则，而不是逐个 bug 打补丁：

- **按格式解析，不靠扫描标点。** package.json 用能识别字符串的 JSON 遍历读取；Taskfile 的任务按文件实际使用的缩进识别；make 和 just 的赋值（`:=`、`::=`、`:::=`）与规则区分开。评分器（见 4.15）解析同样的清单文件，两者共有的盲点在它们之间的一致性测试里看不出来，所以现在两边都要对上同一份手写的预期结果，每种写法一条。
- **只认那一个承载含义的词。** 之前三轮修复，每轮只多排除一种 CI 命令里出现 `run` 的情况。现在每个 CI 步骤只取一个位置的词：包装工具的目标名、工具链的子命令，或程序本身的名字（先跳过 `uv run`、`npx` 这类只负责启动别的命令的前缀），只拿这个词去匹配。

SKILL.md 还要求在写出命令之前打开 `RESOLVED:` 指向的文件确认一遍，两者不一致时以文件为准。脚本只是缩小查找范围，不能代替阅读清单文件本身。

各语言的证据命令也是同样的道理。这些命令在 `references/evidence-commands.md` 里，运行哪一组由报告中的 `DOMINANT:` 决定；报告写着 `POLYGLOT: yes` 时，源码文件占比超过 10% 的每种语言都要运行各自的那一组。以前只检查它们的正则写法，从没实际运行过，结果对 `async fn main()`、gin 的 `r.GET`、`os.LookupEnv`、`.mjs`/`.tsx` 文件和 `process.env["X"]` 全都返回空。空结果再加上 `Not found in repo` 规则，就会把真实存在的环境变量写成不存在。现在，五个语言小节里的 `rg` 命令会在按上述写法构造的测试文件上运行：先用一个小型模拟器执行，装有 `rg` 的环境里再与真实的 `rg` 对比；而要写“仓库里没有”，必须先做一次本来能找到它的搜索。

### 4.14 每条命令单独确定来源，而不是整个仓库共用一个答案

命令来源门禁在 SKILL.md 里叫 Command Source Resolution，是单独的一道门禁：写进文档的每条命令都必须有来源，有多个来源定义同一种命令时，取优先级最高的那个。发现脚本按以下顺序查找：

1. `Makefile`
2. `Taskfile.yml` 或 `justfile`
3. `package.json` 的 scripts
4. 原生工具链，例如 `go test ./...` 或 `cargo build`
5. CI workflow

Make 这类包装工具排在前面，因为它背后的命令改了之后，`make test` 仍然可用。只有 CI 才定义的命令，写进文档时要附上 workflow 的路径，让读者知道以哪里为准。

来源是逐条命令给出的，而不是给整个仓库一个答案。如果 Makefile 里只有一个 `lint` target，报告仍然会写 `PRIMARY: makefile`，而真正的构建命令只有 `npm run build`。所以模型要看的是 `RESOLVED:`，它分别列出 build、test、lint、run 和 install。每一类只给出一条命令，所以和 `make run` 并存的 `make run-worker` 这类命令，要打开文件本身才能看到。在 workspace 里还要看 `MODULES:`，因为根目录的包装工具往往只覆盖一部分模块。

没有任何来源定义某种命令时，报告写 `NOT_FOUND`，文档里写 `Not found in repo`。脚本自己也不会按惯例补上：目录里有 main 包时才给出 `go run .`，仓库里有使用 pytest 的迹象时才给出 `pytest`，lockfile 指明了包管理器时才给出 Node 的安装命令。

### 4.15 确定性测试和实际运行回答不同的问题

回归测试不需要模型参与。第一步用 skill 自带的 `validate_frontmatter.py` 检查 frontmatter，因为当时 skill-creator 的 `quick_validate.py` 只接受 5 个字段，会拒绝这个 skill 用到的 `disable-model-invocation`。随后它在临时仓库上运行发现脚本，在示例代码上运行证据命令，并检查 SKILL.md 和脚本是否一致。它也测试评分器 `scripts/grade_doc_update.py`，评分器负责按场景检查一次文档更新的结果。每个场景都带有一个证据充分、必须通过的样例，以及几个有缺陷、必须不通过的样例，因为如果评分器什么都判通过，实际运行的结果就没有意义。评分器最重要的一项检查是，文档里它能识别的包装命令（`make`、`npm run`、`pnpm`、`yarn`、`bun run`、`just` 和 `task`）都在仓库里有定义：凭空写出的 `make deploy` 看起来很可信，只有运行时才会发现它不存在。`npm test` 这类简写，以及一条 `make` 命令里第一个之后的 target，都不检查。

但这些测试无法说明，模型用了这个 skill 之后能不能写出有依据的文档更新。`scripts/run_live_eval.sh` 会用同样的场景实际运行模型，来测量这一点。它先安装 skill，再用 `/update-doc` 调用，而不是把 SKILL.md 粘贴进提示词，因为粘贴的内容不会让 `allowed-tools` 生效，也运行不了发现脚本。如果什么都没测到，例如没有配置模型命令，或者回复为空，它会以 2 退出，避免把环境问题当成 skill 的测试结果。

2026-12-14 的第一次实际运行发现了两个问题，确定性测试都没有发现它们：

- SKILL.md 里的发现命令给路径加了引号，而 `allowed-tools` 里的授权规则没有引号。Claude Code 是拿授权规则去匹配命令文本的，所以在 `--permission-mode dontAsk` 下带引号的写法被拒绝（v2.1.331 实测：`bash <path>` 允许，`bash "<path>"` 拒绝），必须执行的第一步根本没跑成。契约测试只比较命令开头的程序名，任何 `bash ...` 都算已授权，所以没发现。现在 SKILL.md 给出的是不带引号的写法，并要求严格照这个写法运行；另有一项测试拿完整的命令文本和授权规则比对。
- 发现脚本能运行之后，模型在看到 `NEW_SOURCE: 1` 的情况下仍然选了轻量模式，在完整模式下也漏掉了评分卡。现在由脚本直接给出结论（见 4.4）；SKILL.md 用一张表列出每种模式必须包含的输出块，评分器检查的标题与这张表一致。

## 5. 这个设计解决了哪些具体问题

结合当前 `SKILL.md`、关键 references 和评估报告，可以把它解决的问题归纳为：

| 问题类型 | skill 中的对应设计 | 实际效果 |
|----------|-------------------|----------|
| 文档结构和仓库类型不匹配 | 项目类型路由 | README / docs 结构更贴合项目形态 |
| 只看到一部分改动 | 变更范围门禁：四个变更来源，并单独列出新增和删除的源码文件 | 新建、暂存、已提交和删除的文件都会考虑到 |
| 小改动引发大重写 | 变更范围门禁 + 轻量模式 | 更新更克制 |
| 大改动缺少完整审计 | 完整模式 + 质量评分卡 | 报告更完整 |
| 文档 claim 不可追溯 | 证据映射 | 更易审查 |
| 信息缺口被脑补 | `Not found in repo` 纪律 | 输出更诚实 |
| 文档里的命令和项目不一致 | 命令来源门禁 | 每条命令都能追溯到定义它的来源 |
| 用户文档混入内部审计标记 | 命令可验证性门禁 + Anti-Patterns | 文档更干净 |
| codemap 结构漂移 | Codemap 输出契约 | 架构文档更稳定 |
| 文档再次落后于代码 | CI 文档漂移护栏 | 维护性更强 |

## 6. 主要亮点

### 6.1 它把文档更新从写作任务改造成同步任务

核心目标不是“写一篇更完整的文档”，而是“让文档重新和代码保持一致”。

### 6.2 项目类型路由是最有辨识度的设计之一

CLI、Service、Library、Monorepo 用不同结构更新，这是 skill 最稳定的差异来源之一。

### 6.3 轻量 / 完整双模式非常实用

它把小 patch 和大改动区分开来，既防止过度重写，也防止复杂更新缺少审计。

### 6.4 证据映射让文档改动真正变得可审查

skill 的关键增量不在内容正确本身，而在“能指回哪段代码支持这个文档 claim”。

### 6.5 Codemap 契约和 CI 文档漂移护栏让它具备长期维护价值

这使它不只是修当前文档，还把后续如何防漂移纳入设计。

### 6.6 真正的增量在方法论与治理，而不是基础写作能力

2026 年 3 月的评估已经说明：baseline 模型本来就能提取很多事实；真正的差距在结构化路由、作用域纪律、输出模式、审计报告和漂移防护。这说明 `update-doc` 的核心价值是文档同步治理，而不是单纯“更会写 README”。

到目前为止有两次测量，测的是不同的版本，支持的结论也不同：

- 2026 年 3 月：三个场景，每种配置各跑一次。with-skill 通过了全部 42 项断言，without-skill 通过了 18 项。当时的版本只用 `git diff --name-only` 判断范围，这些分数之后没有重新测过。
- 2026 年 12 月：两个场景，每个场景 8 项检查，每轮各跑一次。with-skill 前两轮都是 16 项中通过 13 项，经过 4.15 里说的修复后，第三轮 16 项全部通过。without-skill 只跑了第一轮，通过 9 项。这说明修复生效了，但这不是通过率，也说明不了结果的波动和其他模型的情况。

## 7. 什么时候适合用，什么时候不该硬用

| 场景 | 是否适合 | 原因 |
|------|----------|------|
| 代码改动后同步 README / docs | 非常适合 | 这是核心场景 |
| codemap 生成或重构 | 非常适合 | 有固定输出契约 |
| 没有指定具体改动，只想检查文档是否过时 | 适合 | 会以完整模式审查整个仓库，对照一份按出错频率排序的漂移清单 |
| monorepo 根 README 与模块索引更新 | 非常适合 | project routing 很关键 |
| 仅想写一篇全新技术文档 | 不一定最优 | 超出这个 skill 的核心同步场景 |
| 与代码无关的文案润色 | 不适合 | 它强调 repo evidence |
| 想凭常识补齐仓库中不存在的信息 | 不适合 | 它会保留 `Not found in repo` |

## 8. 结论

`update-doc` 的真正亮点，不是它能把 README 写得更像标准答案，而是它把代码变更后的文档同步工作系统化了：先弄清楚代码改了什么，再确定读者、语言和项目类型，为每条命令找到定义它的来源，决定走轻量还是完整模式，然后用证据映射、`Not found in repo`、命令验证、codemap 契约和 CI 文档漂移护栏约束最终交付物。

从设计上看，这个 skill 很清楚地体现了一条原则：**高质量文档更新的关键，不是把文档写得“更丰满”，而是让每一处修改都能回到仓库证据、让小改动只改小范围、让复杂改动带上完整审计信息，并且让团队知道以后怎样防止文档再次漂移。** 这也是它特别适合 README patch、docs drift 修复和 codemap 维护场景的原因。

## 9. 文档维护

当以下内容发生变化时，这份文档应该同步更新：

- `skills/update-doc/SKILL.md` 中的 hard rules、pre-update gates、输出模式路由、Anti-Patterns、Codemap 输出契约、CI 文档漂移护栏、质量评分卡或输出格式发生变化。
- `skills/update-doc/scripts/discover_doc_scope.sh` 的报告字段、命令来源顺序或解析规则，或者 `skills/update-doc/scripts/grade_doc_update.py` 的检查项发生变化。
- `skills/update-doc/references/update-doc.md`、`evidence-commands.md`、`project-routing.md` 或 `ci-drift.md` 中的关键规则发生变化。
- `evaluate/update-doc-skill-eval-report.md` 或 `evaluate/update-doc-skill-eval-report.zh-CN.md` 中支撑本文判断的核心结果发生变化。

建议按季度复查一次；如果 `update-doc` 的变更范围门禁、项目类型路由、命令来源门禁、输出模式、codemap 契约或漂移护栏机制有明显重构，则应立即复查。

## 10. 相关阅读

- `skills/update-doc/SKILL.md`
- `skills/update-doc/scripts/discover_doc_scope.sh`
- `skills/update-doc/scripts/grade_doc_update.py`
- `skills/update-doc/scripts/run_live_eval.sh`
- `skills/update-doc/scripts/validate_frontmatter.py`
- `skills/update-doc/references/update-doc.md`
- `skills/update-doc/references/evidence-commands.md`
- `skills/update-doc/references/project-routing.md`
- `skills/update-doc/references/ci-drift.md`
- `evaluate/update-doc-skill-eval-report.md`
- `evaluate/update-doc-skill-eval-report.zh-CN.md`
