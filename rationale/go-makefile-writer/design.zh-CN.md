---
title: go-makefile-writer skill 设计解析
owner: awesome-skills maintainers
status: active
last_updated: 2026-12-29
applicable_versions: current repository version
---

# go-makefile-writer skill 解析

`go-makefile-writer` 是一套面向 Go 仓库根级 `Makefile` 的设计与重构框架。它的核心设计思想是：**Makefile 的作用是把仓库入口、目标命名、版本注入、工具安装、CI 对齐和兼容性约束组织成一组稳定、可读、可演进的工程入口。** 因此它把 `Create/Refactor` 双模式、仓库结构发现、target 规划、Go 版本感知、验证闭环和结构化输出串成了一条明确流程。它还对每个 target 坚持一条正确性要求：工作失败时，不能报告成功。

## 1. 定义

`go-makefile-writer` 用于：

- 为 Go 仓库创建新的根级 `Makefile`
- 在尽量小改动前提下重构已有 `Makefile`
- 统一 build、run、test、lint、cover、ci、version、clean 等入口
- 根据仓库里实际存在的程序，规划可预测的 per-binary targets
- 将工具安装、代码生成、Docker、交叉编译等能力纳入统一约定
- 在 Refactor 模式下保留兼容 alias，避免破坏既有使用方式
- 按同一套规则审查 Makefile 的改动

它输出的不只是 `Makefile` 内容，还包括：

- 当前模式和选择理由
- Go 版本、仓库布局、entrypoints 发现结果
- 新增或修改的 targets
- deprecated / aliased targets
- 假设与缺失工具
- 实际执行过的验证命令及结果

从设计上看，它更像是在为 Go 仓库设计一套统一的命令入口，而不是一个只会生成 Make 语法的模板工具。

## 2. 背景与问题

这个 skill 要解决的，不是“大家不会写 Makefile”，而是 Go 仓库里的 Makefile 经常出现几类更本质的问题：

- target 命名和仓库入口结构脱节
- 本地、CI、工具安装、版本注入各自为政
- 仓库已经有人在用旧 target，但重构时直接破坏兼容性

如果没有清晰框架，常见问题通常集中在 9 类：

| 问题 | 典型后果 |
|------|----------|
| target 命名不随 `cmd/` 结构变化 | 单二进制时叫 `build`，多二进制后必须整体重命名 |
| 缺少统一 core targets | 团队不知道标准入口是什么，CI 也难与本地对齐 |
| `install-tools` 缺失或使用 `@latest` | CI 不可复现，lint / codegen 漂移 |
| build targets 不做版本注入 | 二进制缺少可追踪的 version / commit / build time |
| target 的工作失败了，却仍以 0 退出 | 代码编译不过，CI 却显示通过 |
| test / cover / lint 规则不统一 | 开发者本地通过，但 CI 行为不同 |
| Refactor 时大改文件 | 审阅成本高，也更容易破坏现有脚本调用 |
| target 重命名不保留 alias | shell 脚本、CI 和团队习惯一起断裂 |
| 输出不结构化 | 团队不知道改了哪些入口、为什么这样命名、验证是否真正执行 |

`go-makefile-writer` 的设计逻辑，就是先把“仓库有哪些入口、哪些约束必须保留”查清楚，再把“Makefile 应该如何组织”系统化。

## 3. 与常见替代方案的对比

先看它与几种常见做法的区别：

| 维度 | `go-makefile-writer` skill | 直接让模型“写个 Makefile” | 手工零散维护 Makefile |
|------|----------------------------|----------------------------|------------------------|
| `cmd/` 语义驱动的命名 | 强 | 弱 | 中 |
| `Create/Refactor` 区分 | 强 | 弱 | 弱 |
| 向后兼容性 | 强 | 弱 | 中 |
| 工具安装与版本锁定 | 强 | 弱 | 弱 |
| `ci` target 规范化 | 强 | 中 | 中 |
| 版本注入纪律 | 强 | 中 | 中 |
| 工作失败时 target 也失败 | 强 | 弱 | 取决于维护者 |
| 输出契约 | 强 | 弱 | 弱 |
| anti-pattern 规避 | 强 | 弱 | 弱 |

它的价值，不只是生成一个可运行的 `Makefile`，而是把 `Makefile` 设计从“命令集合”提升成“仓库标准入口层”。

## 4. 核心设计逻辑

### 4.1 先区分 Create 和 Refactor 两种模式

`go-makefile-writer` 的第一步不是直接写内容，而是先选 `Create` 还是 `Refactor`。

这是一个非常关键的设计，因为：

- 新建 `Makefile` 没有兼容性包袱，可以按完整 target 体系生成
- 重构已有 `Makefile` 时，最重要的问题不是“写得更漂亮”，而是“能不能在修问题的同时不破坏已有调用”

skill 因此在 Refactor 模式中明确要求：

- 最小差异修改
- 保留现有有价值 targets
- target 改名时保留 alias
- 对比改动前后的 target list

这说明它不把“生成”与“重构”混为一谈，而是把兼容性成本放进了设计本身。

### 4.2 先做 entrypoint discovery，并以 Go 工具链的回答为准

skill 在规划任何 target 之前，会先运行 `scripts/discover_go_entrypoints.sh`。脚本通过 `go list` 查询哪些包名为 `main`，不管它们放在哪个目录。之所以不看文件名，是因为 `main.go` 里可以声明任意包名，程序的源文件也可以叫任何名字。对每个程序，脚本会输出：

- `kind`
- `name`
- `target_name`（目标名后缀）
- `dir`
- `confidence`

这层设计的价值在于，它把 target 命名从主观发挥，变成仓库结构驱动的结果。特别是当目录是：

- `cmd/api/main.go`
- `cmd/consumer/sync/main.go`
- `cmd/cron/cleanup/main.go`

时，skill 会把它们稳定映射到：

- `build-api`
- `build-consumer-sync`
- `build-cron-cleanup`

这份结果能不能信，取决于两点：

- **`confidence`** 区分两种结果：`confirmed` 是 `go list` 确认过的；`candidate` 是工具链无法查询时，按文件名猜出来的。只有 `confirmed` 可以直接生成构建 target，`candidate` 要先交给用户确认。
- **退出码** 区分“确实没有程序”（0）和“没能查清楚”（4）。如果不区分，一个构建缓存不可读的程序会被当成库，本该有的构建 target 会全部丢失。

另外，`go list` 只针对当前平台作答。脚本因此会按其他平台再查一遍，把本机无法构建的程序用 `# host-excluded` 列出来。这样它的 target 可以设置正确的 `GOOS` 或 `GOARCH`，而不是直接消失。

退出码为 0 时，还要看输出里有没有 `# excluded` 行。这种行列出的是 `package main` 文件，但默认情况下没有任何平台会构建它。带 `//go:build ignore` 的，是给 `go run` 用的脚本，不需要 target；带其他 tag 的，是要传 `-tags` 才能构建的程序，skill 会先问过用户，再生成 target。

如果脚本完全无法运行，就退回到 `find cmd -name main.go -type f`，并把查到的结果都当作 candidate。

### 4.3 命名默认跟随 `cmd/`，仓库已有约定时以仓库为准

`go-makefile-writer` 让 target 名称映射 `cmd/` 语义：

- `cmd/<name>` → `build-<name>` / `run-<name>`
- `cmd/<kind>/<name>` → `build-<kind>-<name>` / `run-<kind>-<name>`

这是一种很实际的可扩展性设计。如果单二进制仓库先用 `build` / `run`，等仓库长成多二进制后就会出现两个问题：

- 原 target 名称失去语义
- CI、脚本、团队习惯都要跟着改

也就是说，这个命名规则解决的不是“更整齐”，而是“仓库从简单演进到复杂时，不必推倒重来”。在 2026 年 3 月的评估里，没有 skill 的模型在多二进制仓库中本来就会按二进制命名，但在单二进制仓库中退回了 `build` / `run`，而日后需要改名的正是这种仓库。

不过，skill 把这条映射归为模板约定，而不是正确性规则。仓库已经有自己的命名方式时，skill 会沿用仓库的。

### 4.4 core target set 要标准化，具体取舍由项目形态决定

skill 在 target 规划阶段会优先建立一组核心目标：

- `help`
- `fmt`
- `tidy`
- `test`
- `cover`
- `vet`
- `lint`
- `clean`

再加上 `ci` 和 `check-fast` 两道检查（见 4.6），以及它们在核心目标之外还要用到的 `fmt-check` 和 `cover-check`。仓库里有程序时，还会加上 `version`、`build-all`，以及每个程序各自的 `build-*` 和 `run-*`。然后按仓库实际需要补充常见增强目标，例如：

- `install-tools`
- `check-tools`
- `generate` / `generate-check`
- `swagger`
- `test-api-integration`
- `fuzz`
- `vuln`
- `bench`
- `docker-build` / `docker-push`
- `build-linux` / `build-all-platforms`

这层设计的价值，是把 Makefile 从“每个仓库一套临时习惯”收敛成“团队可预测入口”。2026 年 3 月的评估里，`ci`、`tidy`、`install-tools` 的稳定通过率优势，本质上都来自这组标准化 target 集合。有些名称还是多个 skill 共用的，例如 `test-api-integration` 就是 `api-integration-test` 和 `go-ci-workflow` 也在使用的名称。

并不是每个仓库都用得上整套 target，所以 skill 会先判断这是什么样的仓库，再套用列表：

- 库没有二进制，所以不生成 `build-*`、`run-*`、`version`，也不做版本注入
- 只能在其他平台构建的程序仍然保留 target，并明确设置 `GOOS` / `GOARCH`
- cgo 项目不使用静态构建的默认设置，保持 `CGO_ENABLED=1`

如果跳过这一步，生成的 Makefile 就会要求项目提供它根本没有的东西。

### 4.5 特别强调 `install-tools` 和版本锁定

在很多 baseline Makefile 里，lint target 会直接：

- 省略工具安装
- 或者在运行时自动 `go install ...@latest`

`go-makefile-writer` 对可复现性很敏感，因此会优先推动以下模式：

- 工具安装入口独立到 `install-tools`，并锁定版本
- 先沿用仓库已经锁定的版本，例如 CI workflow 或 `.tool-versions` 里的，没有时才自己选
- 从二进制对应的同一个 tag 下载 golangci-lint 的安装脚本。如果锁定了版本号，却运行 `HEAD/install.sh` 当天的内容，安装脚本本身仍然会变
- 用 `check-tools` 或等价的清晰失败提示暴露缺失工具

这层设计非常重要，因为它解决的是 CI 可复现性，而不是单次本地可运行性。评估报告在大多数场景里都体现了这一项的明显差距，也说明这个 skill 最强的价值之一不是“Make 语法写得好”，而是它明确知道哪些 target 必须服务于可重复的工程流程。

### 4.6 `ci` target 被当成一等公民

skill 明确规定 `ci` 不是可有可无的别名，而是应该镜像真实 CI pipeline 的核心入口。如果仓库的 pipeline 跑的是另一组检查，`ci` 要跟着 pipeline 走。

默认情况下它包含：

- `fmt-check`
- `vet`
- `lint`
- `cover-check`

仓库有代码生成时还会加入：

- `generate-check`

有两项是特意不放进去的。不列 `test`，是因为 `cover-check` 已经带 `-race` 跑过全部测试，再列一次等于每个测试跑两遍。不列 `vuln`，是因为 govulncheck 要下载漏洞数据库，放进去的话本地 `make ci` 就必须联网；这项检查改由 CI 在 push 时和定时任务里运行。

带 `integration` 这类 build tag 的测试文件，如果不传 tag，`go vet` 和 golangci-lint 都会跳过。所以仓库里有这类文件时，规则要求把它们的 tag 统一写在 `TEST_TAGS` 里，并在 `vet` 和 `lint` 里传入；`complex-project.mk` 就是这样写的，`go-ci-workflow` 也依赖这一点。否则，改坏了这些测试的改动能通过 `ci`，合并时也不会被发现。没有这类文件的仓库，不需要这个变量，也不需要这两个参数。

这个设计很成熟，因为 `make ci` 解决的是“开发者能不能在 push 前本地复现 CI 失败”的问题。它不是给 Makefile 增加一个好看的 target，而是在本地开发和 CI 之间建立稳定桥梁。

第二道检查 `check-fast` 是给编码 agent 用的。agent 宣布工作完成之前，Stop hook 会先运行它，所以它为了速度省去了 lint 和覆盖率。但它同样不把退出码 0 当作证明，因为一个测试都没运行时，`go test` 也会以 0 退出。因此它要求输出里至少有一行顶层的 `--- PASS:`。

### 4.7 版本注入是默认做法，只用于没有自带版本机制的程序

`go-makefile-writer` 在 build targets 中通过 `-ldflags` 注入：

- `version`
- `commit`
- `buildTime`

这层设计解决的是发布和排障时的二进制可追踪性。skill 在这里的重点不是“让 build 命令更复杂”，而是让产物成为可追踪资产。

基础模型自己就会加上这种注入：2026 年 3 月评估的三个场景里都做到了。skill 真正补上的是适用范围和验证：

- 库没有二进制可以注入；程序已经有自己的版本机制时，不应该再加一套与之冲突的
- 变量路径写错时，`-X` 不起作用，也不会报错
- 所以验证时要运行构建出来的二进制，看它自己输出的版本信息，因为 `make version` 只会打印 Make 变量

`buildTime` 记录的不是执行构建的时刻，而是取自 `SOURCE_DATE_EPOCH`，默认是最近一次提交的时间。如果用当前时间，同一份源码每次构建出来的二进制都会不同。模板还加了 `-trimpath`，避免把代码所在的本地路径写进二进制。

### 4.8 Refactor 模式要保留 alias 和前后 target 对比

在已有 Makefile 上重构时，skill 要求：

- 先快照旧 target 列表
- 验证关键旧 target 仍可用，或者有 alias
- 输出 deprecated / aliased targets

这是一种非常强的演进意识。很多 Makefile 重构失败，并不是因为新设计不好，而是因为：

- 团队脚本仍在调用旧 target
- CI job 仍引用旧名称
- 文档和大家的使用习惯没有跟上

因此 `go-makefile-writer` 在 Refactor 模式中真正保护的，不只是文件内容，而是仓库周边生态的稳定性。

### 4.9 Go Version Awareness 被单独纳入规则

这个 skill 要求读取 `go.mod` 的 `go` directive，并根据版本做保守决策。例如：

- `< 1.16` 的工具安装方式不同
- `>= 1.18` 可以使用 workspace（`go.work`）和 fuzzing
- `>= 1.20` 支持 `go build -cover` 和 `GOCOVERDIR`，可以考虑增加 integration coverage 相关 target
- `>= 1.22` 没有直接 Makefile 行为变化，但要在输出里记录
- `>= 1.24` 提供 `tool` directive，不需要 `install-tools` 也能在 `go.mod` 里锁定工具版本

判断时要看运行 `make` 的工具链，而不只是 `go` directive：实测 Go 1.26.1 在声明 `go 1.23` 的模块里，也能运行 `tool` 指定的工具。读不到 `go.mod` 时，skill 会把版本记为未知，并且不使用任何依赖版本的特性。

这层设计很值得保留，即使评估没有测试过版本差异。原因很简单：Makefile 是长期资产，版本相关行为一旦写错，后续迁移成本会很高。skill 在这里体现的是“面向未来维护”的意识，而不是只针对当前场景凑出一个能跑的文件。

### 4.10 monorepo support 和 explicit targets 能同时存在

`go-makefile-writer` 一方面支持 monorepo / 多模块 layout，另一方面又明确反对过度动态的 Make 元编程。

识别仓库布局时，先查询工具链。`go env GOWORK` 有三种结果：一个路径、空字符串，或者字面值 `off`，其中只有路径才表示启用了 workspace；搜索 `go.mod` 文件只是后备办法。`test-all` 这类聚合 target 在模块列表为空时会直接失败，因为一个模块都没有说明识别出了问题，而空循环会被当成成功。

这两点并不冲突。它的设计立场其实很清楚：

- 当仓库结构变复杂时，可以增加聚合 targets 和模块级 targets
- 但如果 explicit targets 更清晰，就不要为了 DRY 而引入难读的 `eval/call/define`

在 2026 年 3 月评估的多二进制场景里，没有 skill 的模型用了 `$(eval $(call ...))` 模板，而使用 skill 时保持了显式的 per-binary targets。它优先优化的是可读性和可调试性，而不是模板技巧。这是默认做法，不是正确性规则：在 2026 年 9 月的验证里，报告认为没有 skill 时写出的一条动态模式规则，对那个 monorepo 来说可能是更好的设计。

### 4.11 验证与输出契约绑定

`go-makefile-writer` 不只要求写文件，还要求报告：

- mode
- Go version / layout / entrypoints
- changed files
- new / updated targets
- deprecated / aliased targets
- assumptions / missing tools
- validation commands executed

同时它还要求实际运行：

- `make help`
- `make test`
- 仓库有程序时，一个代表性的 `build-*`
- 加了版本注入时，运行构建出来的二进制，看它自己输出的版本信息

必要时再跑：

- `run-*`
- `make lint`
- `make ci`

这些命令并不都能直接运行。skill 预先批准了 `make test`、`make vet`、`make check-fast` 这类检查，但没有批准 `make build-*`：在 Refactor 模式下，Makefile 是用户自己的，其中像 `build-and-push` 这样的 target 也会匹配同一个模式。

这层设计的价值，是把“写 Makefile”从文本生成升级成“有验证证据的工程修改”。评估也表明，baseline 模型就算能写出还不错的 `Makefile`，通常也不会补这一层可审计的交付说明。

### 4.12 工作失败时，target 不能报告成功

这是 skill 里最严格的一条规则。内部已经失败、却仍以 0 退出的构建脚本，比没有脚本更糟，因为代码有问题，CI 却显示通过。skill 自己早期提供的几条命令也有这个缺陷。现在的规则会明确列出这些容易漏掉失败的写法，例如：

- `test -z "$(gofmt -l .)"` 会放过语法有错、无法解析的文件，因为这时 `gofmt` 的标准输出为空，退出码是 2
- `curl … | sh` 在下载失败时仍算成功，因为管道只返回最后一条命令的状态，而 `sh` 没有输入时以 0 退出
- `for` 循环只返回最后一次迭代的状态，后一个二进制构建成功，就会掩盖前一个的失败
- `go vet` 继承到 `GOFLAGS=-json` 时，发现了问题也会以 0 退出

每条命令还必须在两种 shell 环境下都正确。`.SHELLFLAGS := -euo pipefail -c` 只在 GNU make 3.82 及以上版本生效，而 macOS 自带的 3.81 会忽略它，并且不给任何提示。因此同一份 Makefile 在 Linux CI 上带着这些选项运行，在 Mac 上则没有。

这个效果有实测数据，不过样本很小，每个仓库只运行了一次。2026 年 9 月的验证用了五个仓库，其中两个还在没有 skill 的情况下各跑了一遍，十项断言里有九项结果相同。唯一不同的是，遇到无法解析的文件时 `fmt-check` 会不会失败：使用 skill 的五次运行都按要求失败了，没有 skill 的两次都以 0 退出。

回归测试也用同样的标准要求 skill 自己：它从 `SKILL.md`、各份指南和 golden 文件里提取出每个 target 的命令。可能掩盖失败的，例如 `fmt-check`、`cover-check`、`install-tools`、`vet`，以及所有遍历列表的循环，会分别用一个应该通过的例子和一个应该失败的例子实际运行。每行只有单条命令的，则只检查它确实没有把几条命令连在一起，因为单条命令一旦失败，`make` 自己就会报错。

### 4.13 每条规则都标明约束力

`SKILL.md` 的 Rules 一节里，每条规则都带有下面三种标记之一：

- `[C]` 正确性：违反它，Makefile 就会谎报成功，或者根本不能用
- `[D]` 推荐默认值：适合大多数 Go 仓库，但项目可能有正当理由不这样做
- `[T]` 模板约定：模板自己的风格，仓库已有约定时以仓库为准

“我们总是加一个 `version` target”和“工作失败时 target 不能以 0 退出”，本来就不是同一类要求。有了标记，审查的人就能分清哪些偏离是缺陷，哪些只是风格不同。项目与 `[D]` 规则不一致时，skill 按项目的做法来，并记录这处偏离；与 `[C]` 规则不一致时，skill 会把它当作缺陷指出来。

## 5. 这个设计解决了哪些具体问题

结合当前 `SKILL.md`、quality guide、golden examples、discovery 脚本和评估报告，可以把它解决的问题归纳为：

| 问题类型 | skill 中的对应设计 | 实际效果 |
|----------|-------------------|----------|
| `cmd/` 与 target 命名脱节 | entrypoint discovery + naming convention | 生成稳定、可扩展的 target 名称 |
| 代码有问题，target 却报告成功 | 错误传播规则 + 在测试中实际运行可能掩盖失败的命令 | 检查没通过，target 就会失败 |
| 仓库得到用不上的 target | 项目形态表 + 发现脚本的退出码 | target 集合与仓库能构建的内容一致 |
| 本地入口不统一 | core target set + `ci` target | 提供团队可预测的标准入口 |
| 工具安装不可复现 | `install-tools` + pinned versions | 保持 CI 和本地工具行为稳定 |
| 二进制缺少构建元信息 | `-ldflags` version injection | 提高发布与排障可追踪性 |
| 重构破坏现有脚本 | Refactor mode + aliases | 降低改名和收敛成本 |
| Makefile 越写越动态难懂 | anti-pattern rules + golden examples | 优先 explicit、可维护结构 |
| 仓库版本差异被忽略 | Go Version Awareness | 避免不适配的 Make 规则 |
| 改动无法审计 | 输出契约 + validation report | 团队能看到入口、假设、兼容性和验证结果 |

## 6. 主要亮点

### 6.1 它把 Makefile 当成“仓库标准入口层”

这是整个 skill 最核心的定位。Makefile 不只是命令容器，而是团队对 build / test / lint / run / ci 入口的统一约定。

### 6.2 `cmd/` 语义驱动命名，避免日后改名

这条规则非常朴素，但对长期扩展特别重要：为第一个二进制起的名字，在第二个二进制出现后仍然适用。

### 6.3 对 Refactor 模式的兼容性约束做得很扎实

最小差异修改、target alias、前后 target 对比，这些都说明它在重构场景下不是“重写”，而是在做可控收敛。

### 6.4 对 CI 可复现性有很强工程意识

`install-tools`、版本锁定、`ci` target 对齐、`check-tools`，这些规则共同保证 Makefile 不只是本地可用，而是长期可复现。

### 6.5 Golden examples 和 anti-pattern 组合得很好

它既给出正面模板，也明确告诉你哪些 Make 技巧不要用。这种“正反两侧都约束”的设计，比单纯给模板更稳。

### 6.6 当前版本的价值，不只在生成，更在于约束

基础模型本来就能写出可以运行的 Makefile，所以 skill 的价值在于它约束了什么。两次评估从不同侧面说明了这一点，测的都是较早版本的 skill：

- 2026 年 3 月，三个生成和重构场景：使用 skill 时 42 项断言全部通过，没有 skill 时通过 29 项。差距主要在命名、tool pinning、`ci` target 和输出契约上。
- 2026 年 9 月，五个小型 Go 仓库，其中两个还在没有 skill 的情况下运行过：十项断言里只有一项结果不同，就是遇到无法解析的文件时 `fmt-check` 会不会失败。这一轮没有覆盖 tool pinning 和输出契约。

现在已经有一个按实际行为评分的脚本，用来对比使用和不使用 skill 的结果，但还没有用它评过真实的对比运行。

## 7. 什么时候适合用，什么时候不该硬用

| 场景 | 是否适合 | 原因 |
|------|----------|------|
| 新建 Go 仓库根级 Makefile | 适合 | 这是它的核心场景 |
| 重构质量一般但已有用户的 Makefile | 非常适合 | Refactor 模式和 alias 机制很有价值 |
| 没有程序的 Go 库 | 适合 | target 集合里不包含 build、run 和 version |
| 多二进制 Go 服务 | 非常适合 | `cmd/` 语义驱动 target 规划特别有用 |
| 带 Docker / codegen / cross-compile 的仓库 | 适合 | skill 已包含相关模式 |
| monorepo / 多模块 Go 仓库 | 适合 | 但要进入额外布局处理 |
| 非 Go 项目 | 不适合 | 超出 skill 范围 |
| 只想临时跑两三个命令、不需要统一入口 | 不一定适合 | Makefile 的结构化收益可能不明显 |

## 8. 结论

`go-makefile-writer` 的真正亮点，不是它能写出一个带 `.PHONY` 的 `Makefile`，而是它把 Go 仓库入口设计里最容易被忽略的工程判断系统化了：先识别 entrypoints 和布局，再决定命名体系、标准 target 集合、版本注入与工具安装策略，并保证每个 target 在工作失败时也会失败；重构时同时兼顾最小差异修改和向后兼容性，最后再用结构化输出和实际验证把整个改动说明白。

从设计上看，这个 skill 很清楚地体现了一条原则：**好的 Makefile 不是命令越多越好，而是入口稳定、语义清楚、CI 可复现、结果可信、仓库演进时不容易被迫整体推翻。** 这也是它特别适合 Go 仓库 Makefile 创建与收敛的原因。

## 9. 文档维护

当以下内容发生变化时，这份文档应该同步更新：

- `skills/go-makefile-writer/SKILL.md` 中的执行模式、工作流程、Rules、Go Version Awareness、Monorepo Support、输出契约或 Anti-Patterns 发生变化。
- `skills/go-makefile-writer/references/makefile-quality-guide.md` 中关于 target 集、tool pinning、`ci` 规则、版本注入或向后兼容性的关键规则发生变化。
- `skills/go-makefile-writer/references/golden/simple-project.mk` 或 `golden/complex-project.mk` 中体现的标准结构发生变化。
- `skills/go-makefile-writer/scripts/discover_go_entrypoints.sh` 的输出字段、退出码、分类规则或 target suffix 生成逻辑发生变化。
- `evaluate/go-makefile-writer-skill-eval-report.md` 或 `evaluate/go-makefile-writer-skill-eval-report.zh-CN.md` 中支撑本文判断的核心结果发生变化。

建议按季度复查一次；如果 `go-makefile-writer` 的命名规则、Refactor 兼容策略或 golden examples 有明显重构，则应立即复查。

## 10. 相关阅读

- `skills/go-makefile-writer/SKILL.md`
- `skills/go-makefile-writer/references/makefile-quality-guide.md`
- `skills/go-makefile-writer/references/pr-checklist.md`
- `skills/go-makefile-writer/references/golden/simple-project.mk`
- `skills/go-makefile-writer/references/golden/complex-project.mk`
- `skills/go-makefile-writer/scripts/discover_go_entrypoints.sh`
- `skills/go-makefile-writer/scripts/eval/grade_makefile.py`
- `skills/go-makefile-writer/scripts/tests/COVERAGE.md`
- `evaluate/go-makefile-writer-skill-eval-report.md`
- `evaluate/go-makefile-writer-skill-eval-report.zh-CN.md`
