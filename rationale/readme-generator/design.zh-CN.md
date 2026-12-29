---
title: readme-generator skill 设计解析
owner: awesome-skills maintainers
status: active
last_updated: 2026-12-29
applicable_versions: current repository version
---

# readme-generator skill 解析

`readme-generator` 是一套基于仓库证据生成或重构 README 的文档路由与质量约束框架。它的核心设计思想是：**写 README 时，应先判断项目是什么类型、面对什么读者、有哪些真实命令和配置、哪些徽章与章节真正有证据支撑，再把这些内容组织成可维护、可复查、对读者友好的 README，同时把证据映射、评分与降级状态留在助手响应里，不污染 README 正文。** 因此它把受众与语言、项目类型路由、证据完整性、徽章检测、命令可验证性、导航、端到端示例和输出契约串成了一条明确流程。交付 README 之前，它还会用 linter 把草稿与从仓库收集到的事实核对一遍。

## 1. 定义

`readme-generator` 用于：

- 为 service、library、CLI、monorepo 项目生成 README；仓库很小、README 只写给内部贡献者看时，可以使用轻量模式
- 按真实仓库形态选择合适模板，而不是套用统一骨架
- 从仓库证据提取命令、配置、结构说明、badge 与社区文件链接
- 重构已有 README，修复伪造 badge、错误配置、过时命令和内部流程标签
- 产出可维护的 README，并同时给出结构化证据映射与维护说明

它输出的不只是 README 内容，还包括：

- project type
- language
- template used
- evidence mapping
- 评分卡
- 降级状态
- badges added
- sections omitted
- 证据不足时的缺失项清单

从设计上看，它更像一个“README 生成治理框架”，而不是一个会写 Markdown 的提示词。

## 2. 背景与问题

这个 skill 要解决的，不是“模型不会写 README”，而是 README 任务天然有两个很容易失控的方向：

- 为了补全结构而凭空猜内容
- 为了交代过程而把内部工作流语言泄漏进 README 正文

如果没有明确约束，常见问题通常集中在 9 类：

| 问题 | 典型后果 |
|------|----------|
| 不先判断项目类型 | service、CLI、library、monorepo 用同一模板，结构失真 |
| 不先做证据收集 | README 写得完整，但命令、配置、badge 其实无证据 |
| README 正文混入过程语言 | 出现 `Verified`、`Not verified`、`PASS/FAIL` 之类内部标签 |
| 不区分用户首页与维护者说明 | README 一上来就是开发流程和 lint 规则，看不到项目价值 |
| badge 生成无约束 | 伪造 Codecov、Downloads 或错误 CI badge |
| 不处理长 README 导航 | CLI 或复杂项目的 README 难以浏览 |
| 不提供端到端示例 | 用户知道命令长什么样，却不知道输入后会发生什么 |
| README 写完后不与仓库核对 | 未定义的命令、不存在的路径没有人发现 |
| 不给维护触发条件 | README 容易和代码逐步脱节 |

`readme-generator` 的设计逻辑，就是先把“这是什么项目、该给谁看、哪些内容是真实可写的”说清楚，再把模板选择、证据使用、反模式约束和交付格式系统化。

## 3. 与常见替代方案的对比

先看它与几种常见做法的区别：

| 维度 | `readme-generator` skill | 直接让模型“写个 README” | 手工凭经验整理 README |
|------|--------------------------|--------------------------|------------------------|
| 项目类型路由 | 强 | 中 | 中 |
| 证据完整性约束 | 强 | 弱 | 弱 |
| 防伪造能力 | 强 | 不一定（见 4.4） | 弱 |
| badge 检测纪律 | 强 | 弱 | 弱 |
| README 正文与过程报告分离 | 强 | 中 | 弱 |
| 端到端示例与导航规则 | 强 | 弱 | 中 |
| 用脚本核对成稿与仓库 | 有 | 无 | 无 |
| 维护触发条件 | 强 | 弱 | 弱 |
| 结果可审计性 | 强 | 弱 | 弱 |

它的价值，不只是把 README 写得更像文档，而是把 README 生成从一次性的文案输出提升成基于仓库证据的文档工程流程。

## 4. 核心设计逻辑

### 4.1 先做受众与语言门禁

`readme-generator` 的第一道门不是模板，而是先判断：

- 目标读者是 contributors、operators、API consumers 还是 end users
- 输出语言是 Chinese、English 还是 bilingual

这一步很关键，因为 README 的顺序、口吻和 section 取舍，本质上都受读者影响。一个公开项目的 README 应该先说明价值和快速开始；一个内部维护型 README 则可以更强调命令与结构。skill 因此把顶层 `README.md` 视为“用户首页优先、维护者参考其次”。

用户没有说明读者和语言时，skill 会沿用仓库现有文档的做法，并把对读者的假设记在工作笔记里，不写进 README。是否使用轻量模式，也由这道门禁决定（见 4.12）。

### 4.2 项目类型路由是整个 skill 的结构中轴

这个 skill 会先把仓库主形态分类为：

- service/backend app
- library/SDK
- CLI tool
- monorepo

再决定应该走哪套模板与 section 排布。`lightweight` 在这里不是和前四类并列的主类型，而是一种附加模式：探测脚本从不自行选用它，仓库符合条件时，由受众门禁决定是否使用（见 4.12）。

这是一个核心设计决策，因为 README 结构不是抽象审美问题，而是和仓库形态直接绑定。service 需要 Quick Start、Configuration、Testing、Project Structure；library 需要 Installation、Quick Usage、API Overview；CLI 更依赖 Commands and Flags、End-to-End Example；monorepo 则要控制结构视图的粒度，避免把整棵树倾倒进 README。

每种类型都有自己的必备 section 清单，而不是共用一份，因为 library 的 README 里出现 Configuration，或 CLI 的 README 里出现 Deployment，都只是噪声。缺了哪个必备 section，linter 会指出来。

分类只依据少数几个结构信号，`SKILL.md` 用一张规则表把它们列全。其中三条规则需要说明理由。`cmd/` 下有几个程序，不代表仓库是 monorepo，因为一个 Go module 里常常不止一个程序。有几个 `go.mod` 则代表是 monorepo，但前提是根目录没有自己的 manifest，而且这些 module 不在 `tools/` 和 `examples/` 里；否则它们只是同一个项目的辅助 module。`package.json` 带 `main` 字段，也不代表它是 library，因为 `npm init` 生成的每个 `package.json` 都带这个字段；如果没有声明别的入口字段，只要有启动脚本，或依赖里有服务端框架，就判为 service。

仍有一些布局会被归错类型，而 verdict 还是 `READY`。带 `internal/` 目录的 Go CLI 会被判为 service，带 `examples/*/main.go` 的 Go library 会被判为 CLI。没有 `manage.py`、`wsgi.py` 或 `asgi.py` 的 FastAPI 服务会被判为 library，因为给 FastAPI 写扩展的包同样依赖它，只看依赖分不出两者。所以类型是否判断正确，评分卡留给人来确认（C4，见 4.17）；linter 则可以用 `--type=` 指定正确的类型。

项目类型决定有哪些 section，不决定写哪些命令。命令优先取自 `Makefile` target；没有时，由仓库里的 manifest（`go.mod`、`package.json`、`pyproject.toml`、`Cargo.toml`）决定选用 `references/language-snippets.md` 里的哪组命令。这两个问题分开处理，是因为 Go 写的 CLI 和 Node 写的 CLI 类型相同，命令却完全不同。当初 CLI 模板里直接写了 `go install`，结果每个 Node、Python、Rust 的 CLI 都得重写模板，而不是直接填空。

2026 年 3 月的评估针对的是较早版本的 skill，它也说明了这一步的重要边界：项目类型路由本身并不是 skill 最大的独有增量，因为基础模型在测试里也能大致判断 service 和 CLI；但它仍然是后续 badge、section、示例与维护规则成立的前提。

### 4.3 “证据完整性门禁”必须放在写作前

`readme-generator` 要求在起草前至少确认：

- 至少一个 entrypoint
- 已判断项目类型
- 已找到命令来源

skill 会先运行 `scripts/discover_readme_needs.sh`，直接读取脚本给出的 verdict，而不是自己逐项推断。

这层设计的价值，在于 README 的最大风险从来不是“写少了”，而是“写多了，但多出来的是猜的”。discovery script 会确定性扫描：

- `cmd/`、`pkg/`、`internal/`、`apps/`、`packages/`
- `go.mod`、`package.json`、`pyproject.toml`、`Cargo.toml`
- `Makefile`、`makefile` 或 `GNUmakefile`，以及它 include 的文件
- `.github/workflows/*`
- `.env.example` 和其他环境变量模板，但从不读取真正的 `.env`
- 社区文件
- 现有 `README.md`

除此之外，它还会补充：

- 找到的 entrypoint，以及 `go.work`、Docker 相关信号、config 目录等仓库形态信息
- license type、quality tools、repo visibility / private 状态
- 包是否被标记为不可发布，以及有没有 workflow 会发布它或创建 GitHub Releases（见 4.14）
- `READY` / `DEGRADED` verdict
- `lightweight_eligible`，以及仓库不符合条件时的具体原因（见 4.12）

也就是说，它先把“仓库里客观存在什么”拉成事实表，再决定 README 该写什么。

这张表能用作门禁，靠的是两点。第一，脚本总会执行到底并给出 verdict，哪怕大部分探测都没有结果；所以只要输出里没有 verdict，就知道扫描不完整。早期版本在内容很少的仓库里可能中途退出，残缺的输出曾被当成完整的扫描结果。第二，`DEGRADED` 会写明缺什么。这时 skill 只写项目概述和标注 `Not found in repo` 的 section，在响应里设置 `degraded: true`，并为每个缺失项给出解决建议。

### 4.4 缺少证据时只标注或省略，不补全常见答案

缺少证据时，skill 从不猜。具体怎么处理，取决于 section 的类别：

- 项目类型要求必备的 section：保留标题，写 `Not found in repo`
- 可选的 section：整节省略，并列入 `sections_omitted`

唯一的例外是 license（见 4.9）。

这是整个 skill 最重要的设计纪律之一。在 2026 年 3 月的评估里，without-skill 在重构场景中引入了新的伪造内容：

```markdown
docker pull acme/notification-svc:latest
```

仓库里并没有 Docker 相关证据，但基础模型仍然倾向于用“Go 服务通常会这样部署”的通用知识补洞。`readme-generator` 正是针对这种风险设计的。它要求每个非平凡 section 都能追溯到具体文件，因此缺证据时宁可承认未知，也不追求“看起来完整”。

skill 还限定了每种证据能证明什么：manifest 只能证明工具链，提交到仓库里的产物才能证明结果。有 `go.mod` 就可以写 `go test ./...`；但要写覆盖率、测试数量、benchmark 数字或响应体，仓库里必须提交过包含这些内容的文件。配置文件证明的是目标，不是实测值：`.codecov.yml` 里的 `target: 80%` 只能支持“覆盖率目标是 80%”，不能支持“覆盖率是 80%”。对部分指标，linter 比这条规则更严（见 4.16）。

不过，关于这些规则的实际效果，现有证据并不一致。在 2026 年 12 月的 A/B 评测里（见 4.15），基础模型在 6 个小型 fixture 上同样没有编造内容，所以那次评测没有体现出收益。

### 4.5 徽章检测是强制步骤

这个 skill 把 badge 检测列成强制步骤。在强制门禁里，它必须先检查：

1. CI
2. Coverage
3. 语言版本
4. License

在更完整的 Badge Strategy 里，skill 还会在有证据时继续考虑 Release/tag badge。

这种设计很有针对性，因为 README badge 是最容易“看起来合理、实际上乱写”的区域。很多 README 会顺手加 Codecov、Downloads、Release badge，但仓库根本没有对应配置或可推导 URL。skill 通过分层 badge 证据检测，把 badge 从装饰元素变成了可验证元数据。

证据必须是 badge 服务自己会读取的内容，而不只是仓库里某个相关的文件（覆盖率和 release 两种 badge 见 4.14）。空的 `.github/workflows/` 目录不能作为 CI badge 的依据。私有仓库的 badge 图片，外部访问者可能加载不出来，所以 skill 会省略这些 badge，改为加一句简短的说明。

在 2026 年 3 月的评估里，这条规则的效果非常明显：with-skill 在 3 个场景里都稳定产出了 CI + Go version + License badge，而 without-skill 每次都只加了 CI badge。

### 4.6 强制把 README 正文和过程报告分开

`readme-generator` 明确禁止在 README 正文中出现：

- `Verified` 和 `Not verified`
- `PASS/FAIL`
- `not executed in this environment`
- 评分卡内容，或 `degraded: true` 这类输出契约字段

这些信息只能进入助手响应中的输出契约、证据映射和评分卡。这条规则没有例外：即使用户要求提供验证表，skill 也会把它放在响应里，并说明为什么不写进文件，因为这类标签一提交就过时了。

这是个非常清楚的设计决策，因为 README 是给读者用的，不是给文档生成流程自证用的。把过程状态写进 README，会同时伤害：

- 用户体验
- 文档寿命
- 正文可读性

因此 skill 把“README 本体”和“生成过程的可审计信息”显式拆层。在 2026 年 3 月的评估里，基础模型重构 README 时同样删掉了原有的标签，所以这条规则主要是防止新的标签混进来。

### 4.7 导航规则和 ToC 规则写得很细

这个 skill 对长 README 的导航要求非常明确：

- README 足够长时需要 ToC
- ToC 不能膨胀
- ToC label 必须和 `##` heading 完全一致
- contributor-only sections 默认不进 ToC

很多 README 不是内容不够，而是结构不可浏览。这个 skill 把导航单独规则化，就是在解决“长文档的可用性问题”，而不只是“内容是否齐全”。2026 年 3 月评估里的 CLI 场景也验证了这一点：with-skill 给出了 10 项的 ToC，没有超出 7-10 项的上限，标签与 heading 完全一致；without-skill 则完全没有导航。

### 4.8 端到端示例规则对 CLI 特别重要

skill 明确要求：对于 CLI、generator、converter 这类项目，README 应给出一个完整的端到端示例，说明：

1. 输入命令
2. 结果文件名或响应形态
3. 如果仓库里有证据，再给输出片段

这一步非常有价值，因为很多 README 只会列命令，不会告诉读者“执行后会得到什么”。而对 CLI 来说，输入和输出之间的桥接本来就是理解成本最高的部分。

更重要的是，这条规则又被 no-fabrication 约束住了：如果仓库里没有 sample output，就只能写“写到哪个路径”“会打印什么类型结果”，不能凭空造一个 JSON body、行数或状态行。这也是为什么在 2026 年 3 月的评估里，with-skill 在 CLI 场景能补上端到端示例，同时不引入伪造输出。

### 4.9 社区与治理文件要单列规则

`readme-generator` 会专门检测：

- `LICENSE`
- `CONTRIBUTING.md`
- `CODE_OF_CONDUCT.md`
- `SECURITY.md`
- `CHANGELOG.md`

存在的文件会在对应的 section 里给出链接，不存在的按 4.4 的规则省略。license 是例外：没有许可证，这本身就是一条信息，所以这一节不会消失，而是写 `License: Not found in repo — consider adding a LICENSE file.`。只有内部仓库的轻量 README 才会省略它。

这层设计看起来简单，但它解决的是 README 很常见的“只讲怎么跑，不讲怎么参与和怎么治理”的问题。2026 年 3 月的评估也说明，这一项不一定总是 skill-only 差异：在重构场景里，基础模型也链接了 `CONTRIBUTING.md` 和 `SECURITY.md`，只是没有提到 MIT 许可证。skill 把它规则化之后，能让这类 section 更稳定地出现或被正确省略，而不是完全靠临场发挥。

### 4.10 输出契约、证据映射与维护说明

这个 skill 最有辨识度的地方之一，是它要求在常规的 README 内容之外，再交付三层结构化信息：

- 输出契约
- 证据映射
- Documentation Maintenance

前两层写在助手响应里。Documentation Maintenance 是 README 自身的一节，每种项目类型都必须有，这样贡献者修改代码时，能看到 README 的哪些部分需要同步更新。

这三层分别解决不同问题：

- 输出契约说明本次 README 走了什么模板、是否发生降级、加了哪些 badge，以及省略了哪些可选 section、为什么省略
- 证据映射说明每个关键 section 对应哪些仓库证据
- 维护说明写明仓库哪些变化会让 README 过期

在 2026 年 3 月的评估里，这也是最明显的 skill-only 差异之一：3 个场景里 with-skill 全部产出，without-skill 全部缺失。也就是说，skill 的真正增量不仅是“写 README”，更是“让 README 的生成结果可审计、可维护、可复查”。

### 4.11 references 采用强条件加载

`readme-generator` 的 references 分层非常清楚：

- `templates.md` 用于新生成 README，或更换模板
- `language-snippets.md` 提供 Go、Node、Python、Rust 的安装、构建、测试和 lint 命令
- `golden-*.md` 只按项目类型加载对应文件
- `anti-examples.md` 与 `checklist.md` 主要用于重构
- `command-priority.md` 只在命令来源冲突时加载
- `badges-and-governance.md` 在需要 badge URL、或需要确定社区文件如何链接时加载
- `bilingual-guidelines.md` 只在中文或双语场景加载
- `monorepo-rules.md` 只在 monorepo 场景加载

这说明它虽然是一个大 skill，但不是每次都把全部规则塞进上下文，而是把高频通用规则常驻，把高成本专项规则按场景启用。这种结构既解释了它为什么覆盖面广，也解释了它为什么在典型场景中仍能控制 token 成本。

### 4.12 Lightweight 模式是必要设计 vs 简化版模板

这个 skill 不是对所有仓库都强行使用完整 README 模板。轻量模式有五个触发条件：顶层功能目录少、没有 CI、没有部署文件、没有公开 API/SDK、读者只有内部贡献者。

探测脚本检查前四条，另外还会排除 monorepo 和无法归类的仓库，然后输出 `lightweight_eligible` 和具体的阻碍项，但从不自己切换模式。最后一条是对读者的判断，任何探测都做不了，所以由受众门禁决定。早期版本靠机械推断切换模式，结果一个很小的公开 Go SDK（`go.mod` + `pkg/`，没有 CI、目录很少）被悄悄降级，丢掉了 Installation 和 API 两节。没有 CI 不代表没有用户。

门禁选定轻量模式后，linter 会带上 `--type=lightweight` 运行，按轻量模式的 section 清单检查 README，而不是按它原本类型的清单。

这层设计很重要，因为 README 也会“过度设计”。如果一个小项目硬塞进 Architecture、Deployment、API、Security、Release 一整套 section，读者读到的不是信息丰富，而是噪声。在确认读者只有内部人员时，轻量模式让 skill 能有章法地选择克制。

### 4.13 预先放行的只有 skill 自己的脚本，不包括仓库的代码

`allowed-tools` 的作用是免确认放行，不是禁止。2026-12-15 之前，它预先放行了 `make*`、`gh api*` 和四个测试运行器。Makefile target、测试套件、npm script 都是目标仓库自己的代码，所以一个写 README 的 skill 可以不经确认就执行 `make deploy` 或 `gh api -X DELETE …`。另有两条授权在中间带 `*`。在 CLI 2.1.331 上实测：`Bash(bash*discover_readme_needs.sh*)` 不经询问就执行了 `bash -c 'touch OWNED' discover_readme_needs.sh`。

现在的授权用 `${CLAUDE_SKILL_DIR}` 完整路径点名 skill 自己的两个脚本。同一次实测表明，在它们后面用 `;` 或 `&&` 接上的命令会被拒绝。授权按命令文本匹配，所以 skill 要求模型按原样运行每个脚本，并且每次单独调用。如果 linter 的调用还是被拒绝，模型就对照探测脚本的输出手工检查 README，并在响应里说明 linter 没有运行。

执行仓库命令改为按需：用户要求才执行，每条命令都走正常的确认流程，并且不论名字是什么，部署、发布、推送、迁移、删除类的 target 一律不执行。README 写的是仓库定义了什么，而不是助手执行过什么，所以命令标为“未验证”是常态，不算缺口。

### 4.14 包名不等于注册表里有这个包

原来的命令证据规则只检查命令所需的工具链是否存在，从不问命令能不能成功。对一个标了 `"private": true` 的包（npm 拒绝发布这类包）写 `npm install -g <name>`，linter 给出 Critical 3/3；language-snippets 表格还把“package.json 里有 `bin`”列为这条命令的依据。Cargo 的 `publish = false` 和 PyPI 的 `Private :: Do Not Upload` 分类也有同样的漏洞。

现在分三种情况。标记为不可发布的包，绝不按名字安装，linter 会拦下（R014）。有发布信号的包（发布 workflow、`publishConfig`、注册表链接），可以按名字安装。其他情况写从源码安装，并向用户确认，因为“注册表里有没有”是仓库本身不记录的事实。Go 是例外：模块直接从仓库拉取，所以除非仓库是私有的，`go install …@latest` 都成立。同样的道理也修正了两条徽章规则：shields 的 `github/v/release` 读的是 GitHub Releases 而不是 tag（R015）；本地的 `cover` target 不会上传任何东西，所以不能作为覆盖率徽章的依据。

### 4.15 真实评测要有基线组，而且看不到答案

第一版真实评测只让加载 skill 的一组按 skill 执行，再用 linter 检查。它从没运行过，而且就算运行了也证明不了收益：没有基线组，并且把模型指向 skill 包内的 `SKILL.md`，离每道题的标准答案 README 只差一次搜索。`scripts/model_eval.py` 只把 `SKILL.md`、`references/` 和两个脚本装进全新的工作区，并跑一组基线；两组的读取、搜索和编辑工具相同，只有加载 skill 的一组还能运行 skill 的两个脚本。它根据会话记录确认每一组是否真的加载了 skill，并把问题分成两类：虚构类在两组之间比较；本 skill 自己的结构规则只统计遵守情况，因为只有一组被告知了这些规则。另有一个触发探测：用中英文发送普通请求，其中一部分应当加载 skill，另一部分不应当。

这个脚本第一次运行是在 2026-12-15，两组都用 Sonnet：6 个 fixture，各重复 3 次，共 36 次调用。按最初的评分，18 份基线 README 中有 2 份出现虚构类问题，18 份加载 skill 的 README 中一份也没有。这些问题全部是评分器的错误，修正评分器之后，两组都是 0/18。加载 skill 的一组每次都运行了探测脚本和 linter，也遵循了 skill 的 section 布局，成本约为基线组的 2.5 倍。触发探测里，应当加载 skill 和不应当加载 skill 的请求各有 4 条，每条发送 2 次：前一组的 8 次运行全部加载了 skill，后一组的 8 次都没有加载。

所以这次运行说明，skill 能正确触发，也确实改变了过程和布局；但它没有说明，skill 能避免基础模型本来会出现的编造。要测出这一点，需要让基础模型确实会编造的 fixture，例如文档陈旧或命令来源互相冲突的仓库。

### 4.16 用 linter 把草稿与仓库核对一遍

`SKILL.md` 里写了规则，只能说明规则存在，不能说明模型写出的 README 有仓库依据。所以在交付 README 之前，`scripts/lint_readme.py` 会同时读取草稿和仓库，检查：

- shell 代码块里没有定义的 `make` target 和 npm script，包括写在 `sudo`、`VAR=x` 或选项后面的，以及 `&&` 两侧的。`make -C web`、`make -f ci.mk`、`npm --prefix web` 到它们指定的位置去查；`cd web` 之后，`web/` 或根目录里有定义都算通过，因为 README 很少写出每一次切换目录；用 `-w`、`--filter`、`-r` 时，仓库里任何一个包有定义都算通过
- 行内代码里不存在的路径、Configuration 表格里列出、但环境变量模板都没有定义的变量（模板里被注释掉的变量也算有定义）、没有证据的 badge，以及按名字安装不可发布的包
- 没有依据的指标：覆盖率目标要与提交的配置一致，benchmark 数字要求仓库提交过 benchmark 输出；吞吐量、p95/p99 延迟、具体测试数量和实测覆盖率一律判为问题，即使仓库提交了报告也一样
- 缺失的必备 section、与标题对不上的 ToC 条目、残留的占位符和过程标签

命令未定义、路径或变量不存在、指标或 badge 没有依据、按名字安装不可发布的包、残留占位符，或缺少 Quick Start、Installation 这类入门 section，都属于 Critical；所有 Critical 问题都要在交付 README 之前修好。过程标签只算 Standard：README 里还留着 `Verified` 时，`machine_result` 仍可能是 `PASS`，所以这条规则要靠模型自己遵守和人工检查。

linter 不自己判断项目类型。除非调用时用 `--type` 指定（见 4.12），它会运行探测脚本并采用脚本的输出，所以两者的判断一致。如果探测脚本判断不出类型，section 检查就无法执行，结果是 `INCOMPLETE`，不算通过。

Critical 问题会阻止交付，所以误报会把正确的 README 退回去重写。2026-12-29 之前，linter 把 `make` 或 `npm` 后面的第一个词当作名字，而且只查根目录的 `Makefile` 和 `package.json`，于是 `make -j4 test`、`npm --prefix web run build` 这类正确的命令都成了 Critical 问题，要通过检查就只能删掉它们。现在，仓库里找不到任何依据的命令才会被报告；如果有具体理由说明它仍可能正确，就先不下结论。这样的理由有：makefile include 了一个仓库里没有的文件；目录写的是占位符；`yarn tsc` 可能是某个已安装依赖自带的程序；README 自己写出了某个目录，而那个目录的 `package.json` 定义了这个脚本。对这类命令，linter 不报告为问题，也不悄悄放过：它用 `# not checked` 列出命令和原因，写进 JSON，并把 C2 和 S1 留作未检查（见 4.17），所以模型必须自己去查。报告出来的问题仍可能是误报，例如 makefile 由 `configure` 生成、仓库里没有时，`make install` 会被报告。

探测脚本和 linter 共用一个 makefile 解析器，放在 linter 里。linter 还要读取 `make -C web` 对应的那个 makefile；如果各有一个解析器，同一个 target 就可能一边列为存在，另一边却报告为未定义。

它只是底线，不是完整的审查。写在表格或行内代码里的命令它不读，代码块没有标注语言时只检查 `make` 后面的第一个 target，badge 也只能识别 GitHub Actions、Codecov、Coveralls、license、npm 和 GitHub release 这几种，所以假的 Travis CI badge 查不出来。命令可能存在，做的事却不对；描述可能已经过时，但并非编造。后面这两种情况 linter 也发现不了。检查结果干净，只说明没有发现可检测的编造。另外，section 检查比对的是标题名称，不是内容：在 2026 年 12 月的运行里，18 份基线 README 中有 11 份被报告缺少入门 section，但它们在别的标题下已经写出了可用的上手步骤。

skill 自己的示例也必须通过同样的检查。对每一份 golden README，测试都会用一份手写的 fixture 建出小仓库，再用 linter 和评分卡检查这份 README。另有一个测试核对 fixture 里的文件、`make` target 和变量，要求它们与示例声明的仓库信号完全一致。没有这一步，示例里就可能出现它自己的信号从未提到的命令，而 linter 发现不了。如果 linter 判某份示例不合格，就等于 skill 在教一种随后又会被它自己扣分的写法。

### 4.17 评分卡不计不适用的项，并列出脚本判断不了的项

评分卡分三层：Critical、Standard 和 Hygiene。Critical 只要有一项失败，整份 README 就不通过；另外两层，通过的项要达到适用项的三分之二（向上取整）。评分由 linter 计算，有两条规则让评分如实反映情况：

- **不适用的项不计入分母。** library 没有项目结构 section，不能编造配置 section，仓库没有 linter 时也写不出 lint 命令。早期的固定清单把这三项都算作失败，结果一份按 skill 自己的模板写出的正确 library README 只得了 3/6，达不到 4/6 的门槛。
- **脚本判断不了的项单独列出，不算通过。** 这些项是项目类型路由（C4）、受众与语言（S6）、可选 section 是否有依据（H4），需要由人判断。linter 无法判断某条命令时，与命令有关的两项（C2 和 S1）也归入此类（见 4.16）。因此，一次没有问题的运行会同时报告 `machine_result: PASS` 和 `final_result: PENDING_HUMAN_REVIEW`；机器判定为失败的，结果仍是失败。

## 5. 这个设计解决了哪些具体问题

结合当前 `SKILL.md`、discovery script、linter、关键 references 和评估报告，可以把它解决的问题归纳为：

| 问题类型 | skill 中的对应设计 | 实际效果 |
|----------|-------------------|----------|
| README 结构不贴合项目形态 | 项目类型路由 | section 与仓库类型更匹配 |
| 命令、配置、badge 容易凭空补全 | 证据完整性 + no-fabrication | README 更可信 |
| README 正文混入内部流程语言 | 命令可验证性门禁 + hard rule | 用户看到的是文档，不是生成日志 |
| badge 经常伪造或缺失 | 徽章检测 Gate | badge 更稳定且可追溯 |
| 长 README 缺乏导航 | README 导航规则 | 提升浏览与定位效率 |
| CLI README 缺输入输出桥接 | 端到端示例规则 | 使用路径更清楚 |
| 安装命令里的包从未发布过 | 发布信号 + linter 规则 R014 | README 里的安装命令能用 |
| 用户没有要求就执行仓库代码 | 授权只覆盖 skill 自己的两个脚本 | 只有用户要求时才执行仓库命令 |
| README 写完后不与仓库核对 | `lint_readme.py` + 3 层评分卡 | 交付前就能发现 shell 代码块里未定义的命令，以及行内代码里不存在的路径 |
| 文档改后难以审计 | 证据映射 + 输出契约 | reviewer 更容易核查 |
| README 容易陈旧 | 维护说明 + Update Triggers | 降低文档漂移 |

## 6. 主要亮点

### 6.1 它把 README 写作变成证据路由，而不是模板填空

这是整个 skill 最根本的升级之一。先看仓库事实，再决定写什么。

### 6.2 防伪造规则写得明确，并由脚本检查

很多 README 任务真正的风险不是漏写，而是为了“完整”而猜。`readme-generator` 通过 `Not found in repo`、evidence mapping，以及用 linter 把草稿与仓库核对，明确地约束了这个风险。与能力较强的基础模型相比，它能带来多大改进，目前还没有定论：2026 年 3 月的评估发现了一条编造的 `docker pull`，而在 2026 年 12 月的 A/B 评测里，两组都没有编造内容。

### 6.3 README 正文与过程报告的分层很关键

它既保留了可审计性，又避免把 `Verified`、`PASS/FAIL` 之类内部语言写进最终文档。

### 6.4 badge、ToC 和端到端示例都被规则化了

这让 skill 的提升不只体现在“内容对不对”，也体现在“读起来是不是好用”。

### 6.5 维护说明让 README 真正进入可维护状态

这不是一次性交付，而是给后续贡献者留下一套“代码变了，README 哪些地方要跟着变”的更新线索。

### 6.6 真正的增量在 README 治理，而不在 Markdown 能力

基础模型在项目类型判断、修正明显过时的内容方面并不差。skill 增加的主要是治理能力，两次评估从不同角度说明了这一点：

- 2026 年 3 月，3 个生成与重构场景，针对较早版本的 skill：with-skill 的 42 项断言全部通过，without-skill 通过了 26 项。16 项失败中，有 9 项是缺少输出契约、证据映射或维护说明，其余包括缺少 ToC、缺少 badge，以及一条编造的命令。
- 2026 年 12 月，6 个小型 fixture，设有基线组：两组都没有编造内容。加载 skill 的一组每次都运行了探测脚本和 linter，也遵循了 skill 的 section 布局，成本约为基线组的 2.5 倍。

也就是说，目前已经得到验证的价值在文档治理上。skill 能不能避免基础模型本来会出现的编造，还没有得到验证。

## 7. 什么时候适合用，什么时候不该硬用

| 场景 | 是否适合 | 原因 |
|------|----------|------|
| 从零生成 service / library / CLI README | 非常适合 | 模板路由与证据收集很有价值 |
| 重构已有 README | 非常适合 | 反模式修复和证据校准能力强 |
| 公开开源项目首页 | 非常适合 | 用户首页优先原则很合适 |
| 需要 badge、ToC、结构化维护说明 | 适合 | 这些是它的强项 |
| 中文或双语 README | 适合 | 可按需加载双语规则 |
| monorepo README | 适合 | 但要走 monorepo 专项规则 |
| 只想快速写个非常短的内部 note | 不一定需要 | 可能轻量模式甚至手写更省 |
| 仓库小而干净，只需要 README 文本 | 不一定需要 | 在 2026 年 12 月的 A/B 评测里，基础模型在这类仓库上没有编造内容，而使用 skill 的成本约为 2.5 倍 |
| Java、Ruby 或 .NET 仓库 | 作用有限 | 探测脚本无法归类这些仓库，也没有对应的命令片段，所以 verdict 通常是 `DEGRADED` |

## 8. 结论

`readme-generator` 的真正亮点，不是它能写出一份语气顺滑的 README，而是它把 README 任务里最容易被忽略的工程判断系统化了：先识别读者和项目类型，再做仓库事实收集，再决定哪些 section、badge、命令和示例有资格进入 README，然后把草稿与仓库核对一遍，最后把证据映射和评分以结构化方式留在 README 外部，维护触发条件则写在 README 里。

从设计上看，这个 skill 很清楚地体现了一条原则：**高质量 README 的关键，不是把每个常见 section 都写出来，而是让每个写进去的 section 都有证据、有读者价值、并且在未来知道什么时候该更新。** 这也是它特别适合 README 生成、重构和标准化任务的原因。

## 9. 文档维护

当以下内容发生变化时，这份文档应该同步更新：

- `skills/readme-generator/SKILL.md` 中的 Evidence Precedence 与 Facts vs Results 规则、生成前门禁、徽章检测、命令可验证性、结构策略、导航规则、端到端示例规则、输出契约、质量评分卡或 `allowed-tools` 发生变化。
- `skills/readme-generator/scripts/discover_readme_needs.sh` 中的项目类型检测、轻量模式的适用条件、badge 证据发现、发布信号、社区文件扫描或 degraded 判定逻辑发生变化。
- `skills/readme-generator/scripts/lint_readme.py` 中的检查项、严重级别或评分规则发生变化。
- `skills/readme-generator/references/templates.md`、`language-snippets.md`、`golden-*.md`、`anti-examples.md`、`checklist.md`、`command-priority.md`、`badges-and-governance.md`、`bilingual-guidelines.md` 或 `monorepo-rules.md` 中的关键规则发生变化。
- `evaluate/readme-generator-skill-eval-report.md` 或 `evaluate/readme-generator-skill-eval-report.zh-CN.md` 中支撑本文判断的核心结果发生变化，例如重新运行 `skills/readme-generator/scripts/model_eval.py` 之后。

建议按季度复查一次；如果 `readme-generator` 的项目类型路由、证据映射 / 输出契约、或防伪造规则有明显重构，则应立即复查。

## 10. 相关阅读

- `skills/readme-generator/SKILL.md`
- `skills/readme-generator/scripts/discover_readme_needs.sh`
- `skills/readme-generator/scripts/lint_readme.py`
- `skills/readme-generator/scripts/model_eval.py`
- `skills/readme-generator/scripts/tests/COVERAGE.md`
- `skills/readme-generator/references/templates.md`
- `skills/readme-generator/references/language-snippets.md`
- `skills/readme-generator/references/badges-and-governance.md`
- `skills/readme-generator/references/anti-examples.md`
- `skills/readme-generator/references/golden-examples.md`
- `evaluate/readme-generator-skill-eval-report.md`
- `evaluate/readme-generator-skill-eval-report.zh-CN.md`
