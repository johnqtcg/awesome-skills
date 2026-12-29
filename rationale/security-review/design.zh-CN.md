---
title: security-review skill 设计解析
owner: awesome-skills maintainers
status: active
last_updated: 2026-12-29
applicable_versions: current repository version
---

# security-review skill 解析

`security-review` 是一套以 exploitability-first 为核心的安全审查流程框架。它的核心设计思想是：**安全审查的目标是先判断变更需要多深的审查、哪些安全域真正适用、哪些风险有可利用路径、哪些疑点应被抑制、哪些区域尚未覆盖，然后再把发现以带有置信度、标准映射、基线状态和未覆盖风险声明的方式交付出来。** 因此它把审查深度、证据置信度、误报抑制、适用性优先执行、A-F 门禁、场景检查清单、主动验证授权门禁、自动化证据和输出契约串成了一条固定流程。这套流程对 Go、Node.js/TypeScript、Java 和 Python 代码完全相同，并且默认只做静态审查：向不是审查者自己启动的系统发送请求，或者执行被审查的代码，都要先得到用户许可。唯一的例外是扫描工具查询自己的漏洞库（见 4.14）。

## 1. 定义

`security-review` 用于：

- 对 Go、Node.js/TypeScript、Java 或 Python 的代码变更和服务，执行 exploitability-first 的安全审查
- 覆盖 auth、input、secrets、API、数据流、依赖、第三方集成、资源生命周期、并发与容器等风险
- 先按变更范围与触发信号判定 Lite / Standard / Deep 审查深度
- 用置信度、CWE/OWASP 映射、基线状态和问题来源表达发现
- 抑制误报，并显式记录未覆盖风险
- 通过强制门禁约束审查质量，例如 A 号门禁的资源配对和 D 号门禁的 10 个安全域，对支持的每种语言都一样

它输出的不只是 findings。按审查深度不同，输出还会包含：

- 审查深度及其理由
- 安全域覆盖情况，每种语言都使用同样的 10 个域
- 自动化证据
- 开放问题 / 前提假设
- 风险接受记录
- 修复建议计划
- 机器可读 JSON
- 加固建议
- 未覆盖风险清单

从设计上看，它更像一个“安全审查治理框架”，而不是一个泛化的代码安全点评提示词。

它只负责安全。一般的 Go 代码审查属于 `go-review-lead`，其中的安全部分会交给 `go-security-review`。

## 2. 背景与问题

这个 skill 要解决的，不是“模型看不出安全问题”，而是安全审查任务天然有几个高风险失真点：

- 会发现问题，但不区分可利用漏洞和理论疑点
- 会报安全问题，但不给置信度和标准映射
- 会给出看似完整的报告，但不声明哪些地方根本没覆盖

如果没有明确流程，常见问题通常集中在 10 类：

| 问题 | 典型后果 |
|------|----------|
| 不先选审查深度 | 简单变更被过度审查，复杂变更可能审查不足 |
| 不先做适用性判断 | 每个域都硬审一遍，成本高且 N/A 泛滥 |
| 不区分 `confirmed` / `likely` / `suspected` | 严重性和证据强度混在一起 |
| 不做误报抑制 | path traversal、CSRF、随机数等领域容易被过报 |
| 出现某种写法就直接定级 | 每个没设上限的接口、每条没写理由的 `nolint` 都成了 finding，读者慢慢就不再看报告 |
| 不检查资源生命周期 | 连接、事务、响应体、goroutine 泄漏被漏掉 |
| 不声明未覆盖风险 | 报告看起来完整，实际有巨大盲区 |
| 不做标准映射 | 结果难以进入治理、审计和合规流程 |
| 不和 baseline 对比 | 新问题、回归问题、历史遗留问题混在一起 |
| 没有区分静态审查和实际操作 | 审查可能会访问没有人授权的主机，或者在审查者的机器上运行 PR 自带的代码 |

`security-review` 的设计逻辑，就是先把“这次变更该审到什么程度、哪些域真正相关、哪些风险真能打通利用路径”说清楚，再把审查输出做成可审计、可追责、可落地的结构化结果。

## 3. 与常见替代方案的对比

先看它与几种常见做法的区别：

| 维度 | `security-review` skill | 直接让模型“做安全 review” | 手工经验型安全 review |
|------|-------------------------|----------------------------|------------------------|
| 审查深度路由 | 强 | 弱 | 中 |
| 误报抑制纪律 | 强 | 中 | 中 |
| 适用性优先执行 | 强 | 弱 | 弱 |
| 置信度与标准映射 | 强 | 弱 | 中 |
| 资源生命周期审查 | 强 | 中 | 中 |
| 未覆盖风险声明 | 强 | 弱 | 弱 |
| 机器可消费输出 | 强 | 弱 | 弱 |
| 基线对比能力 | 强 | 弱 | 中 |

它的价值，不只是让安全报告“更像审计产物”，而是把安全审查从一次性的漏洞点评提升成有边界、有门禁、有证据等级的工程化审查流程。但这不表示它能发现更多漏洞：在 2026 年 9 月和 12 月的对比里，同一个模型不使用 skill，也找到了全部被测漏洞（见 6.6）。

## 4. 核心设计逻辑

### 4.1 把审查深度选择放在第一步

`security-review` 的第一步不是直接找漏洞，而是先选择：

- Lite
- Standard
- Deep

并结合文件数量与触发信号来决定。

这一步是整个 skill 的结构中轴，因为安全审查最常见的问题之一不是“完全没看”，而是“所有变更按同一深度去看”。`security-review` 明确规定：

- 文件数少且未触碰安全敏感路径，可以走 Lite
- 触碰 auth、crypto、payment、新 endpoint、依赖变更，或 Dockerfile、K8s 清单、CI 流水线安全配置等基础设施/部署安全改动，则强制 Standard 或 Deep
- 大范围改动、新服务、新外部集成或 auth redesign，进入 Deep

在 2026 年 3 月的评估里，这也是 skill 最显著的独有增量之一：without-skill 能找到很多核心问题，但完全不会声明这次 review 为什么该是 Lite 或 Standard，也不会因此控制成本和解释覆盖边界。

### 4.2 Lite / Standard / Deep 不是简写，而是成本控制机制

`security-review` 不是把三种深度当标签用，而是把它们和 process 绑定：

- Lite 只跑部分步骤
- Standard 走完整 15 步
- Deep 在完整 15 步基础上扩展 call graph tracing

这层设计很重要，因为安全 review 的成本并不均匀。Lite 模式并不是“不审”，而是在真正低风险的改动上按范围策略跳过 B、C、E 三道门禁，并在满足条件时进入 Fast Pass；Deep 则要求超出直接 diff 的更长路径追踪。这让 skill 把“审查强度”从隐性经验判断变成了显式控制面。

有些步骤在任何深度都会执行：A 号门禁、D 号门禁的适用性判断、误报抑制和 F 号门禁。报告内容也随深度增减：九个部分分别按深度标为 MUST、SHOULD 或 MAY。在 Lite 深度，如果所有域和场景都是 `N/A`、secret sweep（见 4.11）没有发现问题，并且 A 号门禁没有找到资源获取调用，Fast Pass 会用一份精简报告代替完整报告。即使这样，报告仍然要写明审查深度及其理由，并附上 JSON 摘要和未覆盖风险清单，所以无害的改动也会留下审计记录。

### 4.3 适用性优先执行是必要设计

这个 skill 强制采用两阶段执行：

- Phase 1：先把 10 个安全域逐个标成 `Applicable` 或 `N/A`
- Phase 2：只对 `Applicable` 域做深查与工具执行

这是一个非常关键的设计，因为安全 review 很容易被“全量 checklist”拖垮。Applicability-first 让 skill 先判断哪些域真的与当前变更有关，再决定哪些域要进入深查、哪些域要触发领域相关工具。需要说明理由的是跳过某个域：每个 `N/A` 都要附一行来自代码的依据，而出现了触发信号的域根本不能标成 `N/A`。例如，代码导入了 `database/sql`，数据访问这个域就必须是 `Applicable`。11 份场景检查清单也用同样的方式筛选。

### 4.4 误报抑制规则必须前置

`security-review` 在正式发布 finding 之前，强制检查 4 类抑制条件：

1. 上游 guard 已经挡住路径
2. 输入并非攻击者可控
3. sink 已由框架安全保证
4. 只是环境层理论风险，没有可达路径

这层设计的价值非常大，因为安全审查最容易伤害团队信任的，不是漏掉一个低级硬化项，而是把本不成漏洞的点强行报成高危。2026 年 3 月的评估里，without-skill 把 `/convert` 的问题报成 CSRF，把 `openAPISpecPath` 报成 path traversal；with-skill 则通过抑制规则把根因重新归到 rate limiting 或配置边界上。

后来的对比没有再出现这个差距。2026 年 9 月和 12 月，同一个模型分别在使用和不使用 skill 的情况下审查了一批很短的单文件示例，其中有四种写法实际无害，但容易被误报。不使用 skill 时，模型一个都没有报。使用 skill 时，有三种同样没有报；第四种虽然抑制了 SSRF 这个疑点，却又用同一个 CWE 报了一条重定向路径，按评分规则算作误报。

skill 在这里增加的是记录。被抑制的疑点会保留在报告里，写明适用的是哪一条规则、路径被什么挡住、还剩什么风险。没有这条记录，读者就分不清是“查过并排除了”，还是“根本没有看过”。

### 4.5 强制要求证据置信度

每个 finding 都必须带：

- `confirmed`
- `likely`
- `suspected`

这不是报告格式上的修饰，而是证据纪律。很多安全 review 的问题不在于结论完全错，而在于把“看起来像漏洞”的东西说成“已经证实的漏洞”。`security-review` 要求：

- 高严重性问题必须有更强证据
- `confirmed` 需要代码或运行路径证明
- `likely` 明确只有一个关键运行时假设未被补齐
- `suspected` 则要老实承认证据还弱

置信度说明的是漏洞路径，不是最坏的后果。最大影响常常取决于审查时没有核实的条件。例如，不安全的 Java 反序列化能不能执行代码，取决于 classpath 上有哪些库。这时，finding 的严重性和 `confirmed` 标签都保持不变，影响标为 `assessed` 而不是 `demonstrated`，并写明哪个条件没有核实、用什么检查可以确认。严重性、路径和影响是有意分开记录的。如果混在一起，审查要么把没有证实的“可以实现 RCE”写成事实，要么因为缺少一个细节就把真正的 `P0` 降级。`P0` 到 `P3` 各级的含义见 4.15。

2026 年 3 月的评估里，without-skill 在 3 个场景中完全没有置信度标签，而 with-skill 3/3 全部具备。这说明 skill 的核心增量之一，是把发现从“意见”变成“证据等级明确的判断”。影响标签还没有这样的结果。在 2026 年 9 月和 12 月的对比里，只有一个示例要求写它（之后又有三个示例加上了这项要求），两次审查都漏掉了。它在 JSON 里对应 `impact_basis` 和 `impact_condition` 两个字段，当时只有 JSON schema 写了这两个字段，而审查者没有拿到这个文件。因此 `SKILL.md` 自己写明了什么时候必须填这两个字段、各填什么内容。这段说明加上以后还没有再做过对比，所以效果没有测量过。

### 4.6 A 号门禁要单独审 constructor-release pairing

A 号门禁要求对 changed code 和紧邻调用路径中的每一个 acquisition / constructor 做配对审计，例如：

- `New*`
- `Open*`
- `Acquire*`
- `Begin*`
- `Dial*`
- `Listen*`
- `Create*`
- `WithCancel/WithTimeout/WithDeadline`

并检查它们是否匹配：

- `Close`
- `Release`
- `Rollback/Commit`
- `Stop`
- `Cancel`
- 或在代码中明确记录 ownership transfer

上面都是 Go 的名称。其他语言也要回答同样的问题，只是对象换成各自的资源获取调用，例如连接池的 `connect()` 或 `getConnection()`。

这层设计很强，因为很多安全风险并不是经典“输入漏洞”，而是资源生命周期缺陷导致的可用性和稳定性问题。`security-review` 把这类问题放进固定 gate，而不是当成“可选质量检查”，这样每次审查（包括 Lite）都会检查资源有没有释放、事务有没有提交或回滚。goroutine 的生命周期由 B 号门禁检查，从 Standard 深度开始执行（见下文）。查到的缺陷算不算安全问题，取决于谁能触发它：攻击者可以反复触发的泄漏是 `P2`；如果路径需要登录或者有限流，就是 `P3`；如果路径只运行一次、次数有限，则属于可靠性问题。

在 Standard 和 Deep 深度，还有两道门禁扩展这项检查：

- B 号门禁针对完整的资源清单提出同样的问题，任何语言都适用。它还会检查只看调用点看不出来的几件事：成功和出错的路径上是否都会释放，循环里有没有延迟释放，后台任务的生命周期是否有界，每个 timeout 是否都有对应的 cancel。A 和 B 是同一个问题的两个范围，所以资源只扫描一次，也只报告一次。
- C 号门禁针对生命周期规则不明显的第三方对象。规则必须来自库的源码或官方文档，并在报告里注明出处。如果无法核实，置信度最高只能是 `suspected`，同时把这处缺口列为未覆盖风险。

会话固定攻击可以说明为什么 C 号门禁要查源码。常见的修复办法是登录后调用 `store.New`，但 gorilla/sessions 的 `FilesystemStore` 会在这次调用里沿用请求 cookie 中的 ID，所以攻击者事先放进去的会话 ID 仍然有效。

### 4.7 D 号门禁的 10-Domain 覆盖是结构核心

不管是哪种语言，skill 都固定覆盖同样的 10 个域：

1. Randomness Safety
2. Injection & Data-Access Safety
3. Sensitive Data Handling
4. Secret / Config Management
5. Transport Security
6. Crypto Primitive Correctness
7. Concurrency & Shared-State Safety
8. Language-Specific Injection Sinks
9. Static Scanner Posture
10. Dependency Vulnerability Posture

编号和名称是固定的，所以“Domain 7”在 Go、Node.js、Java 或 Python 的报告里都是同一个意思，读取结果的程序也不需要为每种语言单独写分支。为了保持这一点，skill 有三条规定：

- 每次审查都报告全部 10 个域；某个域在当前语言里没有专门的写法时，仍然按它的通用问题来判断
- 只在某一种语言里出现的问题，例如 prototype pollution 或 Java 反序列化，归入 Domain 8，不另外增加 Domain 11
- 认证、授权和输入校验不是安全域，它们属于场景检查清单

这是它最像“框架”而不是“提示词”的地方。它并不假设每次 review 都会自然想到这些域，而是把这些域硬编码成必经结构，再允许通过 `Applicable/N/A` 机制来控制成本。2026 年 3 月的评估只测了 Go，但也清楚地说明：without-skill 在核心安全发现上并不弱，但在 D 号门禁这样的系统性覆盖上完全缺失（0/3）；这也是其结构性合规缺口的重要组成部分。

### 4.8 E 号门禁的 second-pass falsification 很关键

这个 skill 明确要求在第一轮 finding 之后，再做一轮“反证式复查”：

- 如果第一轮过度关注某类 exploit，会漏掉什么
- availability、consistency、lifecycle、partial-failure path 有没有被低估
- transaction、rollback、cleanup、idempotency race 是否遗漏

这层设计很成熟，因为安全审查中的偏差，很多时候不是不会看，而是第一轮被某类风险吸走注意力。E 号门禁等于强制审查者主动怀疑自己的第一轮结论，从而降低“只会报自己第一眼看到的问题”的偏差。

### 4.9 `Uncovered Risk List` 作为 F 号门禁的必备输出

`security-review` 明确规定：无论有没有 findings，都必须输出未覆盖风险列表。

每项要写清楚：

- 哪块没覆盖
- 为什么没覆盖
- 如果这块藏着 defect，影响是什么
- 后续建议和 owner 提议

没能执行的门禁也记在这里，不能写成通过。

这是整个 skill 最有治理价值的设计之一。很多安全 review 的真正危险，不是 findings 太少，而是报告让人误以为“已经看全了”。F 号门禁直接对抗这种虚假完整性。2026 年 3 月的评估里，without-skill 在 3 个场景全部缺失 F 号门禁，而 with-skill 全部提供，这也是其结构性增量的重要来源。

这份清单还要和 findings 分开。数量上限只限制有多少条 `P2` 和 `P3` 可以展开写，其余的在 findings 部分的 `Condensed Findings` 里各占一行，不会放到这里。这份清单的意思是“没有检查过的范围”，读者靠它判断审查覆盖了多少。如果把已经确认的缺陷放进来，就等于把已知的问题说成没看过的区域。`P0` 和 `P1` 始终完整报告。

### 4.10 强制把 findings 做成标准映射产物

每个 finding 都必须带标准映射：

- 一个 `CWE-xxx`，任何情况下都要有；没有更具体的编号时，使用范围更大的类别
- 带版本号的 OWASP ASVS 条目，例如 `ASVS 4.0.3 V4.2.1`；无法确定时写 `Mapping: TBD` 并说明原因

这层设计的价值，在于让安全 review 的结果不止服务当前工程师，也能服务后续治理、审计和跨团队沟通。没有标准映射，报告更像一次性意见；有了映射，报告就能进入合规表、整改台账和风险追踪流程。在 2026 年 3 月的评估里，这也是最明显的 skill-only 差异之一：without-skill 3/3 缺失，with-skill 3/3 完整。

必须写版本号，是因为 ASVS 5.0.0 重新编排了 4.x 的章节编号，单写 `V4.2.1` 看不出属于哪一版。同一份报告只使用一个版本。不清楚具体是哪一条时，写 `Mapping: TBD` 比写一个看似合理、其实错误的编号更好，因为审计时不会有人去质疑那个错误的编号。

### 4.11 聚焦自动化门禁是“可跑则跑、不可跑则明说”

这个 skill 对自动化工具的态度不是“必须都跑”，而是：

- baseline secret sweep 必跑
- 各语言的静态扫描器和依赖扫描器按适用域触发，例如 Go 的 `gosec` 和 `govulncheck`
- 会执行被审查代码的命令，例如 `go test -race`，要先得到用户同意（见 4.14）
- 没跑就要写明为什么没跑

这层设计非常务实，因为安全自动化的价值很高，但工具可用性、构建状态、测试条件并不总是满足。skill 因此同时拒绝两种极端：

- 没跑却假装跑了
- 无论什么项目都把所有工具跑一遍

它把工具执行纳入证据纪律，而不是纳入表演性流程。

工具的输出在写进报告之前，也要先判断它能证明什么。`govulncheck` 给出的调用链是有力的证据；`npm audit` 和 `pip-audit` 只能说明依赖里有这个包，在证明有漏洞的函数可达之前，结果最多标为 `likely`。

### 4.12 语言扩展 hooks 很重要

尽管 `security-review` 对 Go 的支持最深入，它并没有把全部方法绑死在 Go 上。skill 明确保留了：

- Node.js / TypeScript
- Java / Spring
- Python / FastAPI / Django

这些语言扩展钩子。

skill 根据 `go.mod`、`package.json`、`pom.xml`、`pyproject.toml` 等清单文件识别语言，并加载对应的参考文件。参考文件只为 10 个域提供检查依据，不会取代这些域，也不会重新编号。按语言分开写，是因为同一种写法在一种语言里可能是漏洞，在另一种语言里却是误报。以 XML 外部实体为例：它对 Go 标准库的解析器无效，对 Java 的解析器默认有效，在 Python 里则取决于所用的库和版本。

这层设计说明它的真正稳定核心不是 Go 语法知识，而是：

- exploitability-first
- review depth routing
- suppression discipline
- uncovered-risk declaration
- 输出契约

Go 只是当前实现最深的一条 reference path。这个设计让 skill 可以把“审查治理框架”与“语言特定检查项”分离，具备更好的扩展性。

如果一个仓库用了多种语言，每种语言各有一份覆盖结果；某个域只要在一种语言里不通过，在整个仓库里就算不通过。没有对应语言的改动，例如只改了基础设施配置或 shell 脚本，在报告里写 `stack: none`。这时 Domain 8 没有语言参考文件可以对照，这处缺口要写进未覆盖风险清单。

### 4.13 Baseline Diff 模式被保留

当历史审查产物存在时，skill 会要求把问题标记为：

- `new`
- `regressed`
- `unchanged`
- `resolved`

没有历史审查时，报告会写明 `Baseline not found`。

2026 年 3 月的评估没有测试这个模式，但它很重要，因为安全 review 很少只做一次。没有 baseline diff，团队就无法区分：

- 上次审查之后新出现了什么
- 历史问题是否恶化
- 哪些问题已经真正修掉

也就是说，Baseline Diff 模式让安全审查具备连续治理能力，而不是每次都从零开始写一份孤立报告。

### 4.14 发送请求或执行被审查的代码，都要先得到许可

审查默认只做静态分析，有工具可用不等于得到了授权。有两类操作必须等用户同意：

- **访问正在运行的系统。** 发送任何请求之前，审查者要先记录是否允许主动验证、目标是什么、由谁授权。用户没有明确说过，就按不允许处理；代码里的主机名、README 或 CI 配置都不能当作授权。读取和静态扫描本地源码始终是允许的，访问 `localhost` 或审查者自己启动的容器也一样。扫描工具查询自己的软件源或漏洞库也不需要询问，例如 `npm audit` 和 `govulncheck`，但报告里要写明工具是联网运行的。如果要求审查完全离线，就让工具使用本地数据，而不是跳过它。
- **执行被审查的代码。** PR 是不可信的输入。运行 `go test`、`npm install` 或 Maven 构建，就是在用审查者的权限执行 PR 作者写的代码。所以第一次运行这类命令之前要先问用户，并且优先放在用完即弃的容器里；对于外部或 fork 来的 PR，在用户另行说明之前只做静态审查。

skill 没有预先批准任何命令：`allowed-tools` 里只有 `Read`、`Grep` 和 `Glob`。早期版本预先批准过 `go test -race*`、`curl*` 这样的命令前缀，后来验证发现，`_test.go` 文件里的 `init()` 会在没有任何提示的情况下运行，`curl -o` 也可以写入文件。前缀规则无法排除特定参数，所以现在由用户在权限提示里决定。

要得出确定的结论，并不需要运行任何东西。在代码里把漏洞路径从头到尾读通，就足以把 `P0` 或 `P1` 标为 `confirmed`，复现步骤则写成说明，并标明 `NOT executed`。没有运行的检查要列为未覆盖风险，不能报告成通过。

### 4.15 严重性由可达性决定，不看是否出现了某种写法

finding 按严重性分为 `P0` 到 `P3` 四级。`P0` 表示系统会被立即攻破，例如远程执行代码或绕过认证；`P1` 有明确的利用路径，例如注入或 IDOR；`P2` 是很可能变得可以利用的防护缺口；`P3` 是加固性的改进。每一级都有默认的修复期限，依次是 24 小时、3 个工作日、14 天和排入后续计划。团队有更严格的规定时，以团队的规定为准。

skill 为一部分写法设了默认严重性，但下面四个问题优先于默认值：

1. 攻击者能触发它吗？
2. 它保护的是安全资产吗，例如凭据、资金或租户隔离？
3. 上游是否已经做了限制？
4. 它是安全缺陷，还是可靠性缺陷？

前两个问题只要有一个的答案是否定的，finding 就不能定为 `P1` 或 `P2`；可靠性缺陷则写进加固建议，不放进 findings。默认值也不是上限：通常定为 `P2` 的写法，如果出现在无需登录的支付路径上，就是 `P1` 或 `P0`。

工具结果和抑制注释也按同样的思路判断。数据竞争总是需要修复的缺陷，但影响权限或余额时是 `P1`，只影响监控计数器时是 `P3`，或者只算可靠性问题。没写理由的 `//nolint:gosec`，要看它屏蔽的那条规则有没有实际风险，而不是看缺不缺理由。

这样做是为了避免过度报告。如果每个缺少 `http.MaxBytesReader` 的接口都成为 finding，读者慢慢就不再看报告了。如果严重性取决于审查者看不到的基础设施，例如网关上的请求体大小限制，skill 会先在仓库里查找这项控制；找不到时，就按较低的严重性报告，并写明假设。

### 4.16 问题来源决定 finding 是否应该阻止合并

每个 finding 都要写明来源：

- `introduced`：缺陷在这次新增或修改的代码里，合并前必须修复
- `pre-existing`：缺陷在没有改动的代码里，是审查沿着调用路径查到的，默认另建 issue 跟进
- `uncertain`：从 diff 看不出缺陷的来源，要再查 `git blame`，仍然无法确定时按 `introduced` 处理

这和基线状态是两个不同的问题：基线状态是和上一次审查比较，来源是和当前的 diff 比较。

`pre-existing` 的 finding 默认不阻止合并，因为一次改动不应该被无关的历史问题拖住。这只是给负责团队的建议，并不表示风险可以接受。遇到以下情况，这条默认规则不再适用：finding 是 `P0`，或者是已经被实际利用的 `P1`；这次改动扩大了暴露面；这次合并会直接把缺陷发布出去；或者缺陷就在正在修改的同一个文件或函数里。

### 4.17 JSON 摘要按规则计算，并且要通过校验

每份报告都包含一段供 CI 使用的 JSON，结构由 `references/report-schema.json` 定义。有三条规则让 CI 可以放心读取它：

- **`summary.pass` 是计算出来的，不靠判断。** 只要有未解决的 `P0` 或 `P1`，或者有安全域不通过，它就是 `false`。签过字的风险接受记录也不会把它变回 `true`，所以没有人能靠登记一条记录让 CI 检查放行。
- **没有定义过的字段会被拒绝。** 早期的示例里有一项 `"score": "10/14"`，但没有任何地方定义过分母，读取方无法使用这个值。
- **数字必须对得上。** 计数要和列出的 findings 一致，`P0` 和 `P1` 绝不能藏在溢出计数里。JSON Schema 无法表达这类规则，所以由 `scripts/report_validator.py` 检查。测试和给审查评分的脚本（见 4.19）调用的是同一个函数，因为两份规则可能会逐渐变得不一致。

### 4.18 按深度和语言加载参考文件，规则尽量不重复写

`SKILL.md` 放流程和驱动流程的规则，细节放在参考文件里。例如，输出契约单独放在一个文件里，这样它可以继续增加内容，又不会挤占审查流程的篇幅。每次审查要读哪些文件，由 `references/reference-index.md` 里的加载指南决定：

- 每次审查都读 `authorization-and-policy.md` 和 `scenario-checklists.md`
- Go 代码在 Standard 或 Deep 深度还要读 `go-secure-coding.md`；Lite 不读，因为需要它的门禁已经跳过
- Node.js、Java 或 Python 代码读各自的 `lang-*.md`
- Go 示例集 `go-patterns.md` 只在场景标为 `Applicable` 时才读

规则也尽量不写第二份。`references/security-review.md` 以前重复写了严重性、误报抑制和 SLA 规则，后来两份内容不再一致：`SKILL.md` 有四条抑制规则，那份副本只列了三条。现在这个文件只保留补充性的辅助材料，并注明自己不是规范。secret sweep 也因为同样的原因做了合并：各语言文件里的命令互相不一致，现在所有语言共用一条经过测试的命令。有少量重复是特意保留的：`SKILL.md` 重写了输出契约里的两条规则：findings 部分的数量上限和 `summary.pass` 的计算方法。其中任何一条用错，整份报告就作废。

### 4.19 代码示例会实际运行，完成的审查也可以评分

在安全类 skill 里，标着 GOOD 的示例如果不安全，或者无法编译，就是最严重的一类缺陷，因为读者会直接照抄。skill 曾经让审查者设置 `xml.Decoder.MaxDepth`，而任何版本的 Go 都没有这个字段。当时的测试没有发现，因为它们只检查文档里有没有预期的文字。因此，参考文件里的大部分代码块现在都是测试源码的原样副本。两者不一致时测试会失败；测试还会运行这些源码，证明示例和标注相符，例如 SSRF 防护确实会拒绝云元数据地址。这些副本都带有 `bind` 标记；没有标记的代码块只用来说明，不应该当作验证过的修复方案照抄。

这些测试只能说明 skill 本身写得正确，不能说明按它做出来的审查是好的。第二个问题由另一层测试 forward eval 来回答：审查的是答案已知的代码，再给完成的审查评分，覆盖全部四种语言。每种语言都既有真实的漏洞，也有看起来像漏洞的无害写法，因为如果只测能否发现漏洞，一个什么都报的审查者也能通过。测试套件默认只测评分脚本本身，用的是事先写好的合格审查和不合格审查。给真实模型评分需要手动开启，没有运行时，测试套件会报告为跳过。

## 5. 这个设计解决了哪些具体问题

结合当前 `SKILL.md`、关键 references 和评估报告，可以把它解决的问题归纳为：

| 问题类型 | skill 中的对应设计 | 实际效果 |
|----------|-------------------|----------|
| 审查深度失控 | 审查深度选择 | 简单变更不被过度审查，复杂变更不漏审 |
| N/A 过多且成本高 | 适用性优先执行 | 先 triage 再深查 |
| 误报过多 | 误报抑制规则 | 疑点按明确的规则排除，理由留在报告里 |
| 无害的写法被定级过高 | 四个定级问题 | 严重性反映攻击者能否触及缺陷 |
| 发现证据等级模糊 | 证据置信度 + 影响标签 | 区分 confirmed / likely / suspected，也区分已证实的影响和推断的影响 |
| 资源生命周期问题被漏掉 | A、B、C 号门禁 | 补足连接、事务、响应体、goroutine 风险 |
| 安全域覆盖不系统 | D 号门禁 10-Domain | 每种语言都报告同样的 10 个域 |
| 报告给人虚假完整感 | F 号门禁 Uncovered Risk List | 明确声明盲区 |
| 审查可能未经许可就采取行动 | 主动验证授权门禁 | 发送请求和执行代码都要等用户同意 |
| 历史缺陷拖住无关的改动 | 问题来源分类 | 历史遗留问题默认另建 issue 跟进 |
| 安全报告难以治理 | CWE/OWASP mapping + JSON summary | 更适合审计、CI 和跟踪 |

## 6. 主要亮点

### 6.1 它把安全 review 变成 exploitability-first 的流程

这不是“多看几个安全 checklist”，而是先问：这条路径真能被打通吗。

### 6.2 审查深度路由是最显著的结构亮点之一

Lite、Standard、Deep 把安全审查成本和变更风险绑定起来，这是基础模型默认行为里最缺的一层。

### 6.3 误报抑制机制非常关键

如果报告连无害的代码也报出来，读者慢慢就不再看了。因此 `security-review` 在发布 finding 之前，会用四条抑制规则检查每个疑点，并把排除掉的疑点连同理由一起留在报告里。

### 6.4 A、D、F 三道门禁形成了清晰的治理闭环

A 号门禁管生命周期，D 号门禁管域覆盖，F 号门禁管未覆盖声明，三者一起显著降低“看起来严谨、实际有盲区”的风险。这三道门禁在任何深度都会执行，只是在 Lite 深度，D 号门禁只做适用性判断。

### 6.5 输出契约非常适合后续治理

confidence、CWE/OWASP、baseline 状态、JSON summary，让结果能直接进入治理流程，而不只是停留在聊天窗口里。

### 6.6 真正的增量在流程纪律，而不在漏洞发现本身

基础模型在核心漏洞发现上并不弱，所以 skill 的价值主要在审查流程上。两次评估都说明了这一点：

- 2026 年 3 月，三个 Go 场景：使用 skill 时 40 项断言通过 40 项，不使用时通过 20 项。没有通过的 20 项里，有 18 项是因为报告缺少某个部分：审查深度、置信度标签、CWE/OWASP 映射、安全域覆盖、JSON 输出或未覆盖风险清单。单看分析质量，两者很接近，13 项里分别通过了 13 项和 12 项。
- 2026 年 12 月，四种语言的 12 个单文件短示例，每个各运行一次：使用 skill 时 11 个得到预期结果，不使用时 12 个全部得到。使用 skill 的审查耗时是不使用时的 4 到 12 倍，12 份报告里有 7 份通过了评分脚本的全部检查，这些检查还包括定级、误报抑制和报告格式。

skill 能测量到的增量，是一份可以审计的报告：误报抑制记录、安全域覆盖、标明未执行的复现步骤，以及带版本号的标准映射。在这些短示例上，它没有发现更多漏洞；示例太短，也看不出它对跨文件的调用路径或需要仓库上下文的问题有没有帮助。所以 `security-review` 的核心价值是审查治理，而不是单纯“更会找漏洞”。

## 7. 什么时候适合用，什么时候不该硬用

| 场景 | 是否适合 | 原因 |
|------|----------|------|
| auth、input、secret、payment、API 等敏感改动 | 非常适合 | 触发信号和多域检查都很强 |
| Go、Node.js/TypeScript、Java 或 Python 服务，或基础设施相关改动 | 非常适合 | 每种语言都使用同样的 10 个安全域，并有各自的参考文件；容器和 CI 有专门的检查清单 |
| 需要审计留痕的安全 review | 非常适合 | confidence、mapping、JSON、F 号门禁都很有价值 |
| benign code 或低风险改动 | 适合 | Lite + Fast Pass 能控制成本 |
| 只想随手看一眼有没有明显漏洞 | 不一定需要全量用 | 完整的结构化输出可能超出需要，但 Lite 模式通常仍有价值 |
| 完全不需要结构化输出的非正式讨论 | 不一定最优 | 可能普通 review 即可 |
| 一般的 Go 代码审查 | 不适合 | 使用 `go-review-lead`；这个 skill 只负责安全 |
| 测试预发布或生产系统 | 只在得到明确授权时适合 | 默认只做静态审查，生产环境还要事先约定变更窗口 |

## 8. 结论

`security-review` 的真正亮点，不是它能替你报出更多“看起来像安全问题”的条目，而是它把安全审查里最容易失真的工程判断系统化了：先按风险和范围选深度，再按适用性选择该查哪些域，再用 suppression discipline 控制误报，用 confidence 和标准映射控制表述强度，在访问运行中的系统或执行被审查的代码之前先等用户许可，最后用 F 号门禁明确告诉读者这份报告没覆盖什么。

从设计上看，这个 skill 很清楚地体现了一条原则：**高质量安全 review 的关键，不是让报告变长，而是让每条 finding 都有可利用路径、让每个未覆盖区域都被点名、让整个审查过程知道自己看了什么、没看什么、为什么。** 这也是它特别适合工程安全审查、审计留痕和结构化治理场景的原因。

## 9. 文档维护

当以下内容发生变化时，这份文档应该同步更新：

- `skills/security-review/SKILL.md` 中的审查深度、证据置信度、Suppression Rules、A-F 门禁、问题来源分类、场景检查清单、主动验证授权门禁、聚焦自动化门禁、标准映射或输出契约发生变化。
- `skills/security-review/references/authorization-and-policy.md`、`output-contract.md`、`report-schema.json`、`go-secure-coding.md`、`scenario-checklists.md`、`severity-calibration.md`、`anti-examples.md`、`security-review.md`、`reference-index.md` 或语言扩展 references 中的关键规则发生变化。
- `evaluate/security-review-skill-eval-report.md` 或 `evaluate/security-review-skill-eval-report.zh-CN.md` 中支撑本文判断的核心结果发生变化。
- `skills/security-review/scripts/tests/forward_eval/LIVE_RESULTS.md` 中新增了真实对比的记录。

建议按季度复查一次；如果 `security-review` 的深度路由、误报抑制规则、授权门禁、D 号门禁 / F 号门禁的输出要求或标准映射规则有明显重构，则应立即复查。

## 10. 相关阅读

- `skills/security-review/SKILL.md`
- `skills/security-review/references/authorization-and-policy.md`
- `skills/security-review/references/output-contract.md`
- `skills/security-review/references/report-schema.json`
- `skills/security-review/references/reference-index.md`
- `skills/security-review/references/go-secure-coding.md`
- `skills/security-review/references/go-patterns.md`
- `skills/security-review/references/lang-nodejs.md`
- `skills/security-review/references/lang-java.md`
- `skills/security-review/references/lang-python.md`
- `skills/security-review/references/scenario-checklists.md`
- `skills/security-review/references/severity-calibration.md`
- `skills/security-review/references/anti-examples.md`
- `skills/security-review/scripts/report_validator.py`
- `skills/security-review/scripts/tests/COVERAGE.md`
- `skills/security-review/scripts/tests/forward_eval/LIVE_RESULTS.md`
- `evaluate/security-review-skill-eval-report.md`
- `evaluate/security-review-skill-eval-report.zh-CN.md`
