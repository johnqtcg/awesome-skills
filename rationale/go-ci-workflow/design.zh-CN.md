---
title: go-ci-workflow skill 设计解析
owner: awesome-skills maintainers
status: active
last_updated: 2026-12-29
applicable_versions: current repository version
---

# go-ci-workflow skill 解析

`go-ci-workflow` 是一套面向 Go 仓库 GitHub Actions CI 的设计与重构框架。它的核心设计思想是：**CI 设计应先判断仓库是什么形状、本地怎么跑、哪些任务值得进 PR gate、哪些任务必须降级或延后，然后再把这些事实翻译成诚实、可维护、可复现的 CI 结构。** 因此它把仓库形态、本地一致性、安全与权限、执行真实性、降级输出和结构化报告串成一条明确流程。它还专门防范一种情况：某项检查其实没有执行，CI 却显示通过。

## 1. 定义

`go-ci-workflow` 用于：

- 创建或重构 `.github/workflows/*.yml`
- 将仓库结构映射到 CI job 设计
- 让 GitHub Actions 尽量复用 Makefile 或其他已提交的本地任务入口
- 设计 core gate、integration、e2e、docker-build、vuln scan 等 job 的拆分策略
- 在仓库缺少 Makefile / task runner 时输出诚实的 fallback workflow
- 审查已有 CI 工作流的触发、权限、安全与本地等价性

它输出的不只是 YAML，还包括：

- 仓库形状分类
- 每个 job 的 execution path
- trigger 配置
- permissions 与 secret 假设
- 使用的工具版本
- 缺失的本地入口或任务 target
- 实际验证情况
- 在 parity 不完整时的后续建议

从设计上看，它更像一个“Go 仓库 CI 架构决策器”，而不是一个单纯的 GitHub Actions 模板生成器。

## 2. 背景与问题

这个 skill 要解决的，不是“大家不会写 GitHub Actions YAML”，而是 Go 仓库里的 CI 经常存在三类更本质的问题：

- CI 和本地运行方式脱节
- 仓库结构判断错误，workflow 架构跟仓库真实形态不匹配
- 缺少显式降级，仓库明明没有稳定入口，却仍被写成“完整本地等价”

如果没有清晰框架，常见失真通常集中在 10 类：

| 问题 | 典型后果 |
|------|----------|
| 不先判断仓库形状 | monorepo、多模块、service、library 被一套模板硬套 |
| 不优先复用 Makefile / 本地入口 | 本地和 CI 跑法分叉，排障成本上升 |
| 任务拆分不合理 | 所有步骤塞进单个 job，或者把高成本 job 强行放进 PR |
| Go 版本写死，或者同一个工具在两处分别锁定版本 | `go.mod`、Makefile 和 CI 不一致，工具升级不可控 |
| 缺少 concurrency、timeout、cache 等工程细节 | 构建成本高，重复运行浪费资源 |
| 权限和 secret 边界不清 | fork PR 安全性被忽略，workflow 信任模型模糊 |
| 带 build tag 的测试没有 job 负责 | 没有任何步骤编译它们，重构改坏了也照样合并 |
| 检查没有执行，job 却通过了 | 代码有问题，required check 仍然是绿的 |
| 仓库没有稳定入口却假装有 local parity | CI 看似完整，实际上没有本地复现路径 |
| 输出不结构化 | 团队不知道为什么这么设计，也不知道缺什么才能补齐 |

`go-ci-workflow` 的设计逻辑，就是先把“仓库怎么跑”查清楚，再把“CI 应该怎么对应”系统化。

## 3. 与常见替代方案的对比

先看它与几种常见做法的区别：

| 维度 | `go-ci-workflow` skill | 直接让模型“写个 Go CI” | 手工复制通用 GitHub Actions 模板 |
|------|------------------------|--------------------------|-----------------------------------|
| 仓库形状识别 | 强 | 弱 | 弱 |
| Make / 本地入口复用 | 强 | 中 | 弱 |
| 本地一致性意识 | 强 | 弱 | 弱 |
| 降级处理 | 强 | 弱 | 弱 |
| Job 架构拆分 | 强 | 中 | 中 |
| Trigger 成本控制 | 强 | 中 | 弱 |
| 权限与 secret 边界 | 强 | 中 | 弱 |
| 输出可审计性 | 强 | 弱 | 弱 |

它的价值，不只是能写 workflow，而是把 CI 设计从模板复制，提升成仓库驱动的工程决策过程。

## 4. 核心设计逻辑

### 4.1 仓库形态门禁必须先于 workflow 设计

`go-ci-workflow` 的第一道强制门禁是仓库形态门禁。它要求先判断仓库到底是：

- single-module application
- single-module library
- multi-module repository
- monorepo with multiple apps/packages
- Docker-heavy repository
- reusable-workflow candidate

这一步特别关键，因为 CI 架构不是脱离仓库形状存在的。service 和 library 在 matrix、Docker、integration 上的需求不同：例如，只有需要支持多个 Go 版本的 library 才用得上版本 matrix；library 除非真的要发布镜像，否则不加 Docker job。单模块和多模块仓库在 `go.mod`、cache、路径、job ownership 上也完全不同。

如果这一步做错，后面的 job 拆分、触发策略和路径过滤都会建立在错误前提上。

有两种情况，skill 专门做了规定。仓库根目录有 `go.work` 时，里面的模块作为一个 workspace 一起构建，不能当成互相独立的模块。缺少 Makefile 则根本不是一种仓库形态：它可能和六种形态中的任何一种同时出现，所以判断完形态之后，还要由本地一致性门禁（见 4.3）另行处理。

### 4.2 先用 discovery 脚本拿仓库事实

skill 明确要求先运行 `scripts/discover_ci_needs.sh`，用它收集：

- Makefile 里所有显式声明的 target，而不只是常见的 CI 名称
- 其他 repo task 入口
- Dockerfile
- `integration` / `e2e` 目录形态，以及测试文件里的自定义 build tag
- Go module 结构，包括 `go.work` 和 `toolchain` 指令
- 仓库是应用还是库的参考线索
- workflow 现状
- 被 Makefile 和 `scripts/` 下 shell 脚本显式引用的工具线索
- Makefile 里从 `HEAD` 这类会变动的位置下载的安装脚本（见 4.8）

这层设计的价值在于，它把“仓库现状”从模型猜测变成可复现证据。这样做能避免两个典型问题：

- 模型以为某个 `make ci` 存在，实际上并不存在
- 模型以为仓库是单模块，实际上有 nested `go.mod`

这也是为什么 `go-ci-workflow` 比“熟悉 GitHub Actions 语法”的普通提示词更可靠。它先查仓库事实，再做架构决策。

脚本只提供线索，不做最终判断。它的局限写在文件开头，skill 也要求再人工核对一遍结果。脚本能保证的是，扫描中途中断或者有路径读不了时，一定看得出来：

- 正常跑完的输出总是以 `probe-complete` 结尾，所以中途截断的输出不会被误读成“什么都没找到”
- 有路径读不了时会输出 `partial-scan`；如果在其余路径里也没有找到 `package main`，脚本就报告 `undetermined`，而不是把仓库判断成库

第二条来自一个真实的缺陷：早期版本会丢弃读取错误，结果只因为 `cmd/` 目录不可读，应用就被判断成了库，而且没有任何提示。

### 4.3 本地一致性门禁是这个 skill 的核心

`go-ci-workflow` 最重要的设计之一，是本地一致性门禁。它要求每个 job 都明确标记执行路径属于：

- `make target`
- `repo task`
- `inline fallback`

这个设计的价值非常大，因为很多 CI 方案在表面上能跑，但它们并不具备“本地怎么跑，CI 就怎么跑”的可维护性。本地一致性门禁实际上解决的是：

- 排障时开发者能否直接复现
- CI 行为是否能被本地入口约束
- 仓库演进时 CI 是否会和本地脚本逐渐分叉

2026 年 3 月的评估里，最明显的差异之一也来自这一层：使用 skill 的三次运行都标明了 CI 与本地执行是否等价，不使用 skill 的三次都没有标明。

### 4.4 优先 Make-driven delegation vs 优先 inline commands

执行优先级明确规定：

1. 优先 Makefile target
2. 其次 committed task runner / scripts
3. 最后才是 controlled inline fallback

这是一种非常成熟的工程选择。inline command 的问题不是不能用，而是：

- 本地和 CI 行为容易漂移
- 参数、版本、环境变量更容易分散
- 仓库维护者很难知道“正确入口”到底在哪

因此，skill 的默认目标不是“把命令写进 workflow”，而是“让 workflow 复用仓库已经承诺的入口”。只有当仓库本身缺少稳定入口时，才允许降级到 inline fallback，并要求显式记录这种不完整性。

Make 是默认选择，不是硬性要求。如果仓库已经在用 `Taskfile.yml`、`mage` 或提交在仓库里的脚本，skill 就直接调用它们，并视为完整的本地一致，因为沿用仓库现有的做法，好过给它引入一个原本没有的 Makefile。

各个 job 调用的 target，名称也和相关的 skill 保持一致。`make ci`、`make vuln`、`make fuzz` 都由 `go-makefile-writer` 生成；`make test-api-integration` 则是 `go-makefile-writer` 和 `api-integration-test` 共同使用的名称。集成测试的 job 曾经调用过一个这两个 skill 都没有提供的 target，所以现在由回归测试检查这些名称。

### 4.5 降级输出门禁

当仓库没有 Makefile、repo task、稳定脚本或完整本地入口时，`go-ci-workflow` 明确要求：

- 不要假装 full parity 存在
- 输出 scaffold 或 inline fallback
- 明确写出缺失 targets / scripts / recommended follow-ups

本地一致性分为三级。完整一致：每个 job 都对应仓库已有的入口。部分一致：有些 job 需要 inline 步骤。仅有 scaffold：仓库没有稳定入口，在后续工作完成之前，这份 workflow 只能部分信任。

这层设计非常关键，因为很多 CI 生成类方案最大的问题，不是功能不全，而是**把“临时能跑”包装成“结构完整”**。评估中的场景 3 就是最好的例子：with-skill 明确标注 `inline fallback` 和 `Local parity: PARTIAL`，而 without-skill 则直接写出一份看起来正常的 workflow，却没有告诉读者它缺少 repo-native entrypoint。

这个场景也是评估里差距最大的一个：使用 skill 时 8 项断言全部通过，不使用时 8 项只得 0.5 分。其中 3 项直接考察降级处理，其余几项考察形态识别、报告，以及锁定版本这类通用做法。

### 4.6 触发规则会强调“按成本和信任边界分层”

`go-ci-workflow` 并不主张“所有 job 在每个 PR 上都跑一遍”。它明确区分：

- `pull_request`：核心 gate、低风险验证，来自 fork 的 PR 不运行依赖 secret 的 job
- `push` 到受保护分支：更广泛的验证
- `schedule`：昂贵或全面 sweep
- `workflow_call`：真正存在复用价值时才抽 reusable workflow

这个设计体现了一个很成熟的原则：**触发策略是成本模型和信任模型的交汇点。**

PR gate 太重，会拖慢反馈。依赖 secret 的 job 如果在 fork PR 上运行，通常会因为 secret 为空而失败；而在允许向 fork 发送 secret 的私有仓库里，secret 就真的会泄露（见 4.7）。trigger 设计因此不是语法问题，而是运行成本与信任边界的设计问题。

有两个 job 能说明这条原则怎么用。`govulncheck` 在 push 和定时任务里运行，但不在 PR 上运行，因为它要下载漏洞数据库，而且新公布的漏洞会让无关的 PR 变红。fuzzing 只放在定时任务里：每个 PR 上的 `make ci` 已经会重放种子语料，而搜索新的输入，需要给每个 target 单独留出时间。

### 4.7 安全与权限门禁不只是“加一个 `contents: read`”

这个 skill 不把安全理解成“默认写一行 permissions 就行了”，而是要求先判断：

- 触发事件是什么
- fork PR 能不能碰到 secrets
- 最小权限是什么
- reusable workflow / self-hosted runner 有没有改变 trust boundary

这层设计很重要，因为 GitHub Actions 的风险不只在 job 里运行了什么，还在于**谁触发、在哪个边界内触发、是否拿到 secrets 或 write 权限**。

它也解释了为什么 skill 在简单场景下仍会强调 `permissions: contents: read`，而在更复杂场景下要求按需加载 advanced patterns：核心不是“写得更安全一点”，而是让安全边界在 workflow 设计阶段就被显式处理。

依赖 secret 的 job 应该加什么条件，就是一个很好的例子。GitHub 默认不会把 Actions secrets 交给来自 fork 的 `pull_request` 运行，也不会交给 Dependabot 触发的运行。需要 secret 的 job 会在这些运行里失败，而且报错让人看不出原因，例如 API 返回 401。因此 skill 给出的条件包含三部分：

- 跳过 Dependabot 触发的运行
- 保留 `pull_request` 以外的所有事件
- 对于 PR，要求分支来自同一个仓库

三部分缺一不可。例如，如果只检查分支是不是来自同一个仓库，这个条件在 `push` 和 `schedule` 上就是 false，job 会悄悄地不再在 `main` 上运行；而被跳过的 job 不会让 required check 失败，所以没有任何地方会变红。如果私有仓库主动允许把 secret 发给 fork PR，这个条件就是真正的访问控制。真正危险的是 `pull_request_target`：它运行时能拿到全部 secret 和可写的 token，所以绝不能在里面检出 PR 的代码。

还有两条规则保护的是同一条边界。除非 job 需要 push，否则每次 checkout 都要设置 `persist-credentials: false`，因为 `actions/checkout` 默认会把 job 的 token 留在 runner 的磁盘上，第三方工具或下载来的安装脚本都能读到。另外，几乎任何情况下都不要让 self-hosted runner 服务公开仓库，因为任何人都可以提交一个 PR，在那台机器上运行代码。

### 4.8 Go Setup 和 Tool Pinning 要成为统一规则

`go-ci-workflow` 对 Go 与工具版本的默认规则是：

- 默认使用 `go-version-file: go.mod`
- 不要硬编码 Go 版本；只有需要覆盖多版本兼容性的 library，才使用显式 matrix
- `go install` 的工具版本必须精确锁定；golangci-lint 的上游不支持从源码构建，所以要用它的二进制安装脚本来安装，而且脚本和二进制取自同一个 tag
- 仓库有 `make install-tools` 时，由 CI 直接调用，因为在 workflow 里再写一份版本号，两份迟早会不一致；每个要用到这些工具的 job 都要先调用它，因为不同的 job 不在同一台 runner 上运行
- 第三方 action 锁定到 major tag；安全要求高的仓库锁定到完整的 commit SHA
- `go.mod` 不在仓库根目录时，要设置 `cache-dependency-path`，因为 `setup-go` 只在根目录查找 `go.mod`，找不到就会让这一步失败

这层设计解决的是两个非常真实的问题：

- 仓库升级 Go 版本后，CI 还停留在旧版本或私自先跑新版本
- CI 和本地工具版本不一致，导致 lint / vulncheck / codegen 结果漂移

从维护角度看，Go 版本和工具版本都应该尽量有明确可信的来源；仓库已经规定了版本时，CI 不应该再随意另立一套。

这条规则同样适用于 Makefile。CI 调用 `make install-tools` 时，实际运行的就是 Makefile 里的那段命令；如果它从 `HEAD` 下载安装脚本，或者用 `@latest` 安装工具，workflow 里锁定的版本就都失去了意义。`go-makefile-writer` 的 golden Makefile 就出现过这个问题。因此 discovery 脚本会把这类安装命令报告为 `install-risk`，skill 则要求在 Makefile 里修正并写进报告，而不是在 workflow 里再加一个锁定了版本的安装步骤。

skill 自己的示例里写的版本号只是起点。`workflow-quality-guide.md` 用表格记录 Go、工具和 action 的版本，以及每一项最近一次核对的日期，测试会保证示例与表格一致。不过测试发现不了上游发布了新版本，所以 skill 在写 workflow 之前必须重新查询当前版本。

### 4.9 作业架构规则要把 core gate 和慢任务拆开

skill 明确要求：

- core gate 保持快
- 慢任务、环境敏感任务、昂贵任务拆出去
- `needs:` 只在真正有顺序依赖时才使用
- 每个 job 都有 timeout
- 用 concurrency 取消 PR 上的冗余运行，但不取消受保护分支上的运行，保证每个已合并的提交都有一次跑完的 CI

这层设计非常工程化。很多 CI 反模式的问题，不在于缺某个工具，而在于 job 颗粒度错误：

- 单 job 过大，失败定位慢
- 慢任务阻塞核心反馈
- 高成本任务在每次 PR 上都运行

把 job architecture 规则显式化，就是在把“反馈速度”“成本控制”“可定位性”同时纳入 workflow 设计。

core gate 本身就是 `make ci`。按照 `go-makefile-writer` 的定义，它包含 `fmt-check`、`vet`、`lint` 和 `cover-check`，仓库有代码生成时再加上 `generate-check`；全部测试只在 `cover-check` 里跑一次。`make ci` 不构建发布用的二进制文件，这类构建和镜像构建、集成测试、e2e、漏洞扫描、fuzzing 一样，都是单独的 job。

带 build tag 的测试需要单独的规则。很多 Go 仓库把集成测试和 e2e 测试放在 package 旁边，文件开头写上 `//go:build integration` 这样的约束；如果不传这个 tag，`go test`、`go vet` 和 golangci-lint 都会跳过这些文件。因此 skill 要求有一个 job 负责运行它们，同时 core gate 至少要编译它们。少了后一个要求，重构改坏了这些测试也能顺利合并，要等到负责运行它们的 job 启动才会暴露，而那往往是在夜里。只以否定形式出现的 tag（例如 `!integration`）不需要这样处理，因为这些文件不传 tag 时本来就会运行。

在使用 Make 的仓库里，tag 由 `vet` 和 `lint` 这两个 target 传入。仓库里有带 tag 的测试文件时，`go-makefile-writer` 就会这样写，并把 tag 统一列在 `TEST_TAGS` 里。如果现有 Makefile 的这两个 target 没有传 tag，skill 会把它报告为缺失的本地入口，而不是在 workflow 里再写一份 inline 命令。

### 4.10 references 要按场景选择性加载

`go-ci-workflow` 的 references 分层很清晰。按当前 `SKILL.md` 约定：

- `workflow-quality-guide.md` 和 `golden-examples.md` 是基础参考资料
- `repository-shapes.md` 只在 monorepo / 多模块时加载
- `github-actions-advanced-patterns.md` 只在复杂信任边界或高级行为时加载
- `fallback-and-scaffolding.md` 只在缺少本地入口时加载
- monorepo / service containers / PR review 也各有单独资料

这说明 skill 的设计非常重视上下文成本控制。标准仓库不需要一上来就加载 monorepo、service containers、self-hosted runner 的全部细则；只有场景触发时才展开。这种“基础规则常驻 + 重场景按需加载”的结构，是生产级 skill 可扩展性的关键。

不过这种结构的作用有限，因为每次必读的几份文件本身就很大。2026 年 3 月的评估已经把参考资料的体量列为主要风险，之后这几份文件又变长了。`scripts/tests/COVERAGE.md` 记录了一个可行的改进：把可选 job 的模板拆到按需加载的文件里。这项改进还没有做；拆分之后，依赖当前章节编号的交叉引用和测试都要重新调整。

### 4.11 诚实报告输出契约

`go-ci-workflow` 的输出契约要求返回：

- changed files
- repository shape classification
- 每个 job 的 execution path，包括带 build tag 的测试由哪个 job 编译、由哪个 job 运行
- trigger configuration
- permissions and secret assumptions
- tool versions used
- missing targets or entrypoints
- validation performed
- parity 不完整时的 follow-up work

这层设计的价值在于，它把 workflow 变更从“只看 YAML diff”升级成“看清设计前提、运行入口和已知缺口”。这对于：

- 团队 review
- 后续维护
- 诊断“为什么 CI 跑法和本地不一致”

都非常重要。评估也说明了这一点：在有 Makefile 的两个场景里，基础模型分别通过了 80% 和 92% 的断言，但三个场景里都没有给出结构化报告。

“validation performed”这一项由专门的执行真实性门禁负责：没有真正运行过的验证，绝不能说成已经做过。没有运行时，报告要写明 `Not run in this environment`、原因，以及接下来应该运行的具体命令。有些验证命令可能要先得到用户批准才能运行：skill 只预先批准了自己的 discovery 脚本和 `go version`；`actionlint`、`yq`、`make` 和 `go test` 都按用户的权限设置执行，因为它们都有能写文件或运行其他程序的选项。

### 4.12 检查没有执行时，job 不能通过

参考资料里有好几条规则出于同一个原因：在 GitHub Actions 里，即使什么都没检查，运行结果也可能是绿的。每条规则针对一种具体的情况：

- **命令掩盖了失败。** 遇到有语法错误、无法解析的文件，`gofmt -l` 的标准输出为空，退出码是 2，所以常见的 `test -z "$(gofmt -l .)"` 会放过有问题的代码。`curl … | sh` 在下载失败时也以 0 退出，因为管道只返回 `sh` 的退出码。因此 fallback 示例会根据 `gofmt` 的退出码来判断，并且先把安装脚本下载成文件再运行。
- **job 被跳过。** 被跳过的 job 不会让 required check 变红。如果 secret 的条件在 `push` 和 `schedule` 上为 false，job 就不会再在 `main` 上运行，而且没有人会注意到（见 4.7）。
- **monorepo 的路径过滤跳过了太多 job。** 如果负责检测改动的 job 出错，后面的 job 会全部被跳过，没有任何一个报告失败。因此 skill 只把一个始终运行的 job 设为 required check：它的 `needs:` 里包含检测改动的 job，并且只接受 `success` 和 `skipped` 两种结果。
- **一个测试都没有运行。** 没有任何集成测试通过时，`make test-api-integration` 会失败；找不到任何 target 时，`make fuzz` 会失败。所以，如果测试全部被跳过，job 就是红的。

### 4.13 YAML 示例按实际效果来测试

参考资料里的 workflow YAML 本来就是给人复制的，示例里有一处错误，就会被带进真实的仓库。因此回归测试会解析 `references/` 下的每一段 YAML，并按 `SKILL.md` 里的规则检查，例如每个 job 都要有 timeout、权限要保持最小。

只检查形式还不够。有几个示例通过了上面的全部检查，却仍然是错的，因为问题出在复制之后的实际效果上。所以测试现在还会检查行为：针对每种事件和 Dependabot，计算每个 secret 条件的结果；分别用正常的和有问题的文件运行格式检查步骤；并确认所有要读取仓库内容的步骤都排在 checkout 之后。

测试的局限记录在 `scripts/tests/COVERAGE.md` 里。测试检查的是 skill 自己的文件，而不是模型读完之后写出来的内容。它们对文字规则的检查也很弱：2026 年 9 月的一次审计发现，把一条文字规则改成相反的意思，大约 91% 的改动不会被测试发现；而对 YAML 结构和锁定版本的改动，几乎都能发现。所以，规则的措辞仍然要靠人工审查。

## 5. 这个设计解决了哪些具体问题

结合当前 `SKILL.md`、references、脚本和评估报告，可以把它解决的问题归纳为：

| 问题类型 | skill 中的对应设计 | 实际效果 |
|----------|-------------------|----------|
| 仓库形状判断错误 | 仓库形态门禁 + discovery 脚本 | 先识别 repo 类型，再决定 workflow 架构 |
| 扫描中途中断或有路径读不了，结果却看起来完整 | `probe-complete` 和 `partial-scan` 两种输出行 | 证据不完整时看得出来 |
| CI 与本地运行脱节 | 执行优先级 + 本地一致性门禁 | 优先复用 Makefile / repo-native 入口 |
| 没有本地入口却假装完整 | 降级输出门禁 | 显式标记 fallback 和 parity 缺口 |
| PR 上跑了太多高成本 job | 触发规则 + 作业架构规则 | 按成本与风险拆分 job |
| 权限和 secret 假设不清 | 安全与权限门禁 | 把 trust boundary 明确写出来 |
| Go / 工具版本不一致 | Go Setup and Tooling Rules + `install-risk` 输出行 | 保持 `go.mod`、Makefile、CI 的版本一致性 |
| 冗余运行浪费资源 | concurrency + timeout + intentional `needs:` | 控制成本并提升反馈效率 |
| 带 build tag 的测试从未被编译 | `build-tag` 输出行 + core gate 必须编译它们的规则 | 只要 core gate 传入了 tag，改坏这些测试的改动在 PR 上就会失败 |
| 检查没有执行，job 却通过了 | 检查退出码 + 完整的 secret 条件 + 一个始终运行、作为 required check 的 job | 检查失败或没有执行时，不会显示为通过 |
| 声称做过验证，其实没有运行 | 执行真实性门禁 | 报告写明原因和应该运行的命令 |
| workflow 改动难以审计 | 输出契约 | 团队能看到 shape、path、trigger、缺口和验证状态 |

## 6. 主要亮点

### 6.1 它把“仓库怎么跑”放在“CI 怎么写”前面

这是整个 skill 最重要的设计点。CI 不是独立模板，而是仓库运行模型的映射。

### 6.2 Make-driven delegation 做得非常坚决

评估里有 Makefile 的场景有两个，提示词都已经写明了有哪些 target，或者有哪些问题要修，所以基础模型也用上了大部分已有的 Make target。但在从零创建 CI 的场景里，明明有 `make docker-build`，它仍然用 inline 的 `docker build` 构建镜像。`go-ci-workflow` 只在仓库没有稳定入口时才允许使用 inline 命令。

### 6.3 对降级处理非常诚实

这也是它在评估里差距最大的一项。它不会因为能拼出 inline command，就假装仓库已经具备完整 local parity。

### 6.4 对 GitHub Actions 的安全边界有真实工程意识

permissions、fork 和 Dependabot 的 PR、secret 的访问、checkout 留下的 token、workflow trigger、reusable workflow 和 self-hosted runner，这些都被当成 workflow 设计的一部分，而不是附加备注。

### 6.5 输出契约很适合长期维护

workflow 改动在团队里最怕“改完只剩 YAML，为什么这么改没人记得”。结构化输出正好补了这一层。

### 6.6 当前版本更像一套 CI 设计方法论，而不只是写 YAML 的工具

评估只能支持这个判断的一部分。它是 2026 年 3 月做的，测的是当时的版本，共三个场景：35 项断言，使用 skill 时全部通过，不使用时得 23.5 分。差距最大的是降级处理、本地等价标记和输出契约。Make-driven delegation 的差距小得多，因为有 Makefile 的两个场景里，提示词本来就给出了大部分需要的信息。monorepo 和安全场景没有测试。此后加入的内容，例如 build tag 的处理、现在的 secret 条件和 `install-risk` 检查，对模型输出有多大影响，还没有测量过。

现在已经有了测量用的脚本：`scripts/run_live_eval.sh` 用同一组 golden 场景，分别在使用和不使用 skill 的情况下运行，并对仓库形态、执行路径、输出契约和验证措辞分别评分。评分程序已经离线验证过，但还没有记录过任何一次对比结果。所以，说当前版本不只是“会写更好 YAML”，而是在提供一套更完整的 Go CI 设计方法论，依据的是它的参考资料、discovery 脚本和测试，而不是测量数据。

## 7. 什么时候适合用，什么时候不该硬用

| 场景 | 是否适合 | 原因 |
|------|----------|------|
| 新建 Go 仓库 GitHub Actions CI | 适合 | 这是它的核心场景 |
| 重构已有劣质 CI workflow | 适合 | 能系统识别反模式和本地脱节问题 |
| Makefile 驱动的 Go service | 非常适合 | 它最擅长这种仓库 |
| 用 Taskfile、mage 或已提交的脚本代替 Make 的 Go 仓库 | 适合 | 这些入口同样算完整的本地一致 |
| 没有 Makefile / 任务入口的 Go 仓库 | 适合 | 但会进入诚实降级路径 |
| monorepo / 多模块 Go 仓库 | 适合 | 需要额外加载 repo shape 参考资料 |
| 非 GitHub CI 系统 | 不适合 | skill 范围不覆盖 |
| release / deploy pipeline | 不默认适合 | 除非用户明确要求 |

## 8. 结论

`go-ci-workflow` 的真正亮点，不是它会写 GitHub Actions 语法，而是它把 Go 仓库 CI 设计里最容易被忽略的工程判断系统化了：先识别仓库形状，再确认本地入口和 trust boundary，然后决定 job 架构、trigger 分层、工具版本来源和降级路径，并保证检查没有执行时 job 不会通过，最后用结构化输出把整个设计前提和缺口记录下来。

从设计上看，这个 skill 非常清楚地体现了一条原则：**好的 CI 不是“看起来规范”，而是“与仓库真实运行方式一致，在做不到完全一致时也能诚实地标出来”。** 这也是它特别适合 Go 仓库 workflow 设计与重构的原因。

## 9. 文档维护

当以下内容发生变化时，这份文档应该同步更新：

- `skills/go-ci-workflow/SKILL.md` 中的执行优先级、强制门禁、触发规则、Go Setup and Tooling Rules、输出契约或作业架构规则发生变化。
- `skills/go-ci-workflow/references/workflow-quality-guide.md`、`golden-examples.md`、`repository-shapes.md`、`github-actions-advanced-patterns.md` 或 `fallback-and-scaffolding.md` 中的关键规则发生变化。
- `skills/go-ci-workflow/scripts/discover_ci_needs.sh` 的输出字段、表示运行是否完整的输出行、分类逻辑或工具检测方式发生变化。
- `evaluate/go-ci-workflow-skill-eval-report.zh-CN.md` 中支撑本文判断的核心结果发生变化，或者第一次用 `skills/go-ci-workflow/scripts/run_live_eval.sh` 记录了对比结果。
- skill 在 local parity、fallback 或 advanced GitHub Actions 安全策略上有明显重构。

建议按季度复查一次；如果 `go-ci-workflow` 的 gate、fallback 机制或 discovery 脚本有明显重构，则应立即复查。

## 10. 相关阅读

- `skills/go-ci-workflow/SKILL.md`
- `skills/go-ci-workflow/references/workflow-quality-guide.md`
- `skills/go-ci-workflow/references/golden-examples.md`
- `skills/go-ci-workflow/references/golden-example-monorepo.md`
- `skills/go-ci-workflow/references/golden-example-service-containers.md`
- `skills/go-ci-workflow/references/repository-shapes.md`
- `skills/go-ci-workflow/references/github-actions-advanced-patterns.md`
- `skills/go-ci-workflow/references/fallback-and-scaffolding.md`
- `skills/go-ci-workflow/references/pr-checklist.md`
- `skills/go-ci-workflow/scripts/discover_ci_needs.sh`
- `skills/go-ci-workflow/scripts/run_live_eval.sh`
- `skills/go-ci-workflow/scripts/tests/COVERAGE.md`
- `evaluate/go-ci-workflow-skill-eval-report.zh-CN.md`
