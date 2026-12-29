---
title: thirdparty-api-integration-test skill 设计解析
owner: awesome-skills maintainers
status: active
last_updated: 2026-12-29
applicable_versions: current repository version
---

# thirdparty-api-integration-test skill 解析

`thirdparty-api-integration-test` 是一套面向 Go 第三方 API 客户端的安全执行框架。它的核心设计思想是：**第三方 API 集成测试的关键在于怎样在真实配置、真实供应商、真实费用与配额约束下，把测试限定在正确范围、默认保持安全、保留可复现证据，并在失败时把问题更清楚地归类到配置、认证、网络、超时、契约或其他可操作原因上。** 因此它把作用域校验、必需模式、Skip vs Fail、配置门禁、供应商特定安全补充、安全规则、输出契约和选择性参考资料串成了一条高约束流程。

其中最重要的几条规则不只是写给模型的说明，还由测试作者不用自己写的代码来执行：从 `references/go-baseline.md` 原样复制的 Go 安全辅助函数、对经过它的每个 HTTP 请求做检查的 transport（`vendorTransport`），以及固定 `go test` 参数、并限制命令行和 env 文件能加什么的运行脚本（`scripts/run_vendor_integration.sh`）。4.13–4.22 节解释这些部分。

## 1. 定义

`thirdparty-api-integration-test` 用于：

- 为 Go 第三方 API 客户端编写和运行真实集成测试
- 在真实配置下验证 vendor 契约与业务语义
- 通过显式门禁、构建标签和生产保护把测试限制为按需执行
- 在外部调用失败时做结构化排障分诊
- 把高成本、高风险的第三方调用测试沉淀成可审计交付物

它输出的不只是测试代码，还包括：

- integration target
- 门禁变量与必需环境变量
- exact run commands
- timeout 与 retry policy
- 降级级别（`Full` / `Scaffold` / `Blocked`）
- result summary，含 passed / failed / skipped 数量
- 失败分类
- missing prerequisites
- 写了或审查了测试代码时，质量评分表的结论

它还附带用户测试运行时要用的代码：`references/go-baseline.md` 里的安全辅助函数（复制到测试包里使用），以及 `scripts/run_vendor_integration.sh`——这个 skill 运行测试时唯一自动批准的命令。

从设计上看，它更像一个“第三方 API 测试治理框架”，而不是一个单纯帮你补几段 Go integration test 的提示词。

## 2. 背景与问题

这个 skill 要解决的，不是“模型不会写 Go API 测试”，而是第三方 API 集成测试天然比内部接口测试更容易出事故：

- 真实调用会消耗供应商额度、费用或限流预算
- 凭证、租户 ID、资源 ID 往往依赖运行时环境
- 失败可能来自配置、认证、网络、vendor 契约变化或业务语义，不一定是本地代码的问题

如果没有明确流程，常见问题通常集中在 8 类：

| 问题 | 典型后果 |
|------|----------|
| 作用域判断错误 | 把内部 API 测试、第三方 API 测试和单元测试混在一起，方法完全错位 |
| 没有独立 run gate | 开发机或 CI 中凭证一存在，测试就被误触发 |
| 缺少生产保护 | `ENV=prod` 时直接打到真实 vendor |
| 没有构建标签隔离 | `go test ./...` 或 CI 默认路径误触发付费 API |
| env var 解析与校验粗糙 | 空格、格式错误、ID 解析失败导致测试行为不可预测 |
| 只断言 `err == nil` 或 `HTTP 200` | 真正的契约回归与语义漂移被掩盖 |
| 缺少 test data lifecycle 说明 | 共享 tenant / ID 被污染，测试不可重复 |
| 输出不结构化 | 团队不知道该用什么命令跑、缺什么变量、失败属于哪一类 |

`thirdparty-api-integration-test` 的设计逻辑，就是先把“这是不是第三方 vendor API、运行前提是否齐全、当前环境是否允许、数据生命周期是否安全、失败如何分类”说清楚，再决定生成什么测试代码。

2026-07-24、2026-09-18 和 2026-12-11 这几轮审查又发现了另一类问题。这些问题不在测试代码里，而在运行测试的环节：测试是怎么启动的、环境把什么传给了 `go test`、配置坏掉的 CI 任务会不会变绿、某个测试忘了调用门禁函数时安全规则还成不成立。4.13–4.22 节讲这些。

## 3. 与常见替代方案的对比

先看它与几种常见做法的区别：

| 维度 | `thirdparty-api-integration-test` skill | 直接让模型“写第三方 API 集成测试” | 把第三方调用当普通单元测试处理 |
|------|----------------------------------------|------------------------------------|----------------------------------|
| 作用域路由 | 强 | 弱 | 弱 |
| 显式 gate 设计 | 强 | 弱 | 弱 |
| 生产安全保护 | 强 | 弱 | 弱 |
| 构建标签隔离 | 强 | 中 | 弱 |
| env var 解析与校验 | 强 | 中 | 弱 |
| 断言质量（协议级、业务级、错误类型） | 强 | 中 | 弱 |
| 失败分类与结构化报告 | 强 | 弱 | 弱 |
| 对付费 / 限流 vendor 的安全意识 | 强 | 弱 | 弱 |

它的价值，不只是让测试“能调用第三方 API”，而是把第三方 API 测试从高风险即兴操作提升成可控、可复现、可审计的执行流程。

## 4. 核心设计逻辑

### 4.1 先做作用域校验，再写测试

`thirdparty-api-integration-test` 的第一道门禁就是作用域校验门禁。它要求先判断目标是否真的是第三方 vendor API：

- 第三方 HTTP / gRPC API client：继续
- 内部 service / handler：转到 `api-integration-test`
- 纯单元测试：转到 `unit-test`
- 浏览器端到端流程：直接判定超出范围

这一步非常关键，因为“写 API 集成测试”在表面上听起来很像，但第三方 API 与内部 API 的风险模型完全不同。内部 API 通常受你自己控制，第三方 API 则牵涉：

- 额度与费用
- 认证与租户隔离
- vendor 版本与限流策略
- 不可控的外部失败模式

2026 年 3 月的评估有三个场景：GitHub REST client、OpenAI client 和一个内部 webapp。每个场景用 skill 和不用 skill 各跑一次，一共 36 个检查点，所以这些结果都来自单次运行。最突出的差异正来自这里：with-skill 在内部 webapp 场景里能明确识别“这不是第三方 API”，并推荐正确 skill；without-skill 没有做任何 scope analysis。不过两边都照样写出了内部测试。

按报告的说法，当时评估的版本没有显式的作用域门禁，模型是根据 skill 的 scope 定义推断出边界的。现在的 `SKILL.md` 有一道 `Scope Validation Gate`，而且是硬性停止：目标不是第三方 API 时，只输出作用域结论、推荐的 skill 和理由，不生成测试代码。对这两个版本来说，这一层的设计价值都一样：重点不在生成能力，而在避免测试策略错配。skill 产出评估也覆盖这条路径：它的 `internal_handler_redirect` fixture 要求转到 `$api-integration-test`，并且不输出任何测试代码（见 4.22）。不过目前评分器只用手写的示例验证过，真实模型会不会照着停下来，还没有测过。

### 4.2 必需模式要把 gate、构建标签和生产保护写死

这个 skill 的必需模式非常刚性。其中大部分规则在 4.5–4.10 里说明，规定测试结构的是下面几条：

1. 文件名必须是 `<client>_integration_test.go`，每个集成测试函数名里都要带 `Integration` 标记
2. 顶部必须带双构建标签
3. 必须有独立 run gate env var
4. 必须先验证运行时 env vars；gate 打开后缺了某个变量就是 `t.Fatalf`
5. 按 `ENV`、**并且**按解析出的 host 和账号拒绝生产环境，绝不只看 `ENV`
6. vendor client 的 `http.Client` 的 transport 必须是 `newVendorTransport(t, base)`

这几条看起来像样板代码，但其实是整个 skill 的结构骨架。它解决的问题不是“格式统一”，而是：

- 避免误触发
- 避免 CI 默认路径运行高成本测试
- 避免把 credential var 当成唯一 gate
- 避免生产环境误打真实供应商

`Integration` 标记是给运行脚本用的：除非至少有一个名字带这个标记的测试真正通过，否则运行脚本不报告成功。这样一个通过了的普通单元测试，就不能冒充一次集成测试运行（见 4.20）。

2026 年 3 月的评估里，without-skill 在两个 API 场景中都没有生产环境门禁；独立的 gate 变量在其中一个场景里缺失，构建标签在另一个场景里缺失。它没有通过的 12 个评估检查点里，只有 1 个涉及测试断言写得是否精确（见 4.8）。这说明 skill 真正的价值首先来自对执行边界、作用域和报告的约束，而不是断言细节。这些差异是在 3 月版本的 skill 上测出来的。

### 4.3 显式 gate env var 是最高杠杆设计之一

`thirdparty-api-integration-test` 明确要求：

- 使用独立的 gate env var `THIRDPARTY_INTEGRATION=1`
- 凭证变量只负责认证，不负责决定是否运行

这层设计非常关键，因为如果只靠 `GITHUB_TOKEN`、`OPENAI_API_KEY` 这类 credential 变量做隐式 gate，那么开发者 shell、CI secret、共享 runner 环境里只要这些变量存在，测试就可能被意外触发。

评估里的 GitHub 场景就清楚说明了这一点：with-skill 使用 `GITHUB_INTEGRATION=1` + `GITHUB_TOKEN` 二级 gate；without-skill 则只靠 `GITHUB_TOKEN`。这类区别在平时不显眼，但一旦进入自动化环境，就是典型的“默认危险，显式安全”差异。在 OpenAI 场景里，without-skill 也写了独立的 gate，可见没有这个 skill 时，模型有时也会这样做，但不是每次都会。

这个变量的名字是固定的，因为 skill 附带的辅助函数和运行脚本检查的就是 `THIRDPARTY_INTEGRATION`：env 文件里如果只设置了 vendor 专用的变量，运行脚本会拒绝运行（退出码 3）。vendor 专用的变量可以作为附加条件，但不能代替它。3 月评估时的版本两种写法都允许，所以那次 GitHub 场景里的测试用的是 `GITHUB_INTEGRATION`。

### 4.4 生产环境安全门禁必须是硬门禁

skill 明确规定：

- `ENV=prod` / `production`，或者 base URL 的 host 不在 `VENDOR_SANDBOX_HOSTS` 里，都按生产环境处理
- gate 打开后，目标是生产环境时测试直接失败（`t.Fatalf`），除非设置了 `INTEGRATION_ALLOW_PROD=1`，而这个开关只放行只读调用
- 无论开关怎么组合，写操作都不能发到生产环境

这层设计是整个 skill 最有安全价值的部分之一。对第三方 API 而言，生产环境不是抽象风险，而是非常具体的成本和影响：

- 调用付费 API 产生费用
- 消耗 quota
- 触发 vendor rate-limit
- 对真实租户 / 账户产生副作用

2026 年 3 月的评估也把这层列为 skill-only 能力：without-skill 在两个 API 场景里都没有生产环境门禁。这说明在第三方 API 场景里，生产保护不是“锦上添花”，而是最基础的执行门槛。

那次评估测的是一个更简单的门禁：`ENV=prod` 时 `t.Skip`，除非设置了 `INTEGRATION_ALLOW_PROD=1`。现在的门禁用 `t.Fatalf` 让测试失败，原因见 4.13；判断依据除了 `ENV`，还有 4.14 讲的 host 白名单和账号白名单。对于 HTTP，`vendorTransport` 还会对每个请求检查 `ENV` 和 host（见 4.16）；账号只由门禁函数检查。这些都不在那次评估的范围内。

### 4.5 把 env var 解析与校验写得这么细

这个 skill 不只要求读取 env var，还要求：

- `strings.TrimSpace`
- `strconv.ParseInt`
- 逗号分隔列表逐项校验
- `t.Logf` 只输出解析后的非敏感值：标识符用 `maskID` 打码，secret 和 token 一律不输出

这层设计很务实，因为第三方 API 测试常常依赖：

- tenant ID
- label ID
- target resource ID
- region
- config path

这些值一旦格式不规范，测试就会以非常模糊的方式失败。skill 通过前置校验，把“运行时莫名其妙失败”变成“启动前就知道缺什么或格式不对”。2026 年 3 月的评估里，这个问题出现过一次：在 GitHub 场景中，without-skill 读取变量时没有去掉首尾空格，报告把它的风险评为低。

原始的 account、customer、tenant、target ID 都算敏感信息。`maskID` 只在 ID 有 9 个或更多字符时保留前 2 个和后 2 个字符——按函数注释的说法，9 个字符里最多露出 4 个——8 个字符及以下的 ID 整个替换成 `***`。2026-12-11 之前，这个函数只对 4 个字符及以下的 ID 整个打码；而且 SKILL.md 里给的例子（`acct_1234` → `acct_…34`）并不是这个函数的实际输出：探测时它返回的是 `ac***34`。现在 SKILL.md 用的是函数的真实输出（`acct_live_12345` → `ac***45`），两种情况都有行为测试检查，改了就会失败。

### 4.6 强调真实 client 与真实运行路径

这个 skill 明确要求：

- 通过项目配置加载器构建 client
- 走 production code path
- 执行真实外部调用

它要解决的问题是：很多所谓“第三方 API integration test”其实只是把 transport mock 掉，最后只验证本地参数组装逻辑。这种测试当然也有价值，但它已经不是这个 skill 的目标。

`thirdparty-api-integration-test` 要保住的是外部契约验证这层价值：

- 配置是否真能构建 client
- 请求是否真能打到 vendor
- 响应结构是否符合协议
- 业务语义是否仍然成立

这让它和普通 unit-test 或 fake-based test 的边界非常清楚。

真实调用不等于不加防护的 client。client 仍然按 production code path 构建，但它的 `http.Client` 的 transport 是 `newVendorTransport`（见 4.16）。如果 vendor client 接收的是一个做认证的 `RoundTripper` 而不是 `*http.Client`，就把这个 `RoundTripper` 作为 `newVendorTransport` 的 `base`，让检查处在最外层。skill 还要求沿用宿主仓库自己的断言库、配置加载方式和测试包约定；它认定不可商量的是安全门禁，而不是这些选择。

如果还没有 client，或者测试需要自己控制限流，可以按 `vendor-examples.md` 里的写法，通过 `getHonoringRateLimit` 直接调用 endpoint。

### 4.7 要求协议级与业务级双重断言

这个 skill 不满足于只检查：

- 状态码
- 非空字段
- `require.NoError`

而是要求同时断言：

- protocol-level contract
- business-level invariant

这层设计很重要，因为第三方 API 测试最容易出现的一种假通过是：

- 请求发通了
- 返回了对象
- 测试就结束了

但一个 vendor API 即使保持 `200 OK`，也可能在语义层发生回归，比如：

- 标识符不一致
- 响应字段含义变化
- 状态语义漂移

2026 年 3 月的评估在这一点上没有测出差异：在 GitHub 场景与 OpenAI 场景里，without-skill 也写了这两类断言。skill 增加的是把这项要求写明，并且加以检查：检查清单的 S4 项要求两层断言都有（见 4.22）。

### 4.8 expected failure path 必须检查 error type/code

skill 明确要求：对于预期失败路径，不能只写 `require.Error`，而要断言明确 error type / code。

这层设计非常关键，因为第三方 API 的失败模式往往本身就是契约的一部分。例如：

- 404 变成 403
- auth failure 变成 generic 500
- vendor SDK 包装 error type 变化

如果测试只写 `err != nil`，这些真正重要的回归很可能被掩盖。评估里的 GitHub 404 场景就是这个问题的标准例子：with-skill 能检查 `*statusError` 与 404，without-skill 则只能证明“有错”。对 gRPC vendor，这条规则的意思是断言 `status.Code(err)`，而不是匹配错误字符串。

### 4.9 test data lifecycle 必须显式声明

`thirdparty-api-integration-test` 要求把测试数据生命周期写清楚：

- setup 来源
- idempotency key 策略
- cleanup 或 safe reuse policy

这层设计很成熟，因为第三方 API 测试不像本地单测那样天然可重复。很多风险都来自数据层：

- 共享 tenant 被污染
- 同一个 ID 被重复消费
- mutation endpoint 造成脏状态

skill 通过 lifecycle 声明，把“这个测试用什么数据、是否可重跑、是否需要清理”纳入设计，而不是让这些信息散落在实现细节里。

`vendor-examples.md` 里的写操作示例在 `t.Cleanup` 中删除自己创建的资源，所以后面的断言失败时清理也会执行。它的 idempotency key 由测试名和时间戳组成：同一次运行里的重试复用这个 key（不会重复扣费），下一次运行会创建新的资源；key 里不放原始账号 ID，因为 key 会出现在请求头和日志里。检查清单的 H3 项检查这两点。

### 4.10 默认只做低风险调用，写操作需要单独授权

这个 skill 明确偏好：

- 默认使用 idempotent endpoint
- 写操作要求 `INTEGRATION_ALLOW_DESTRUCTIVE=1`、sandbox host、测试账号和非空的 idempotency key，由 `assertVendorDestructiveSafe`（gRPC 用 `assertVendorGRPCDestructiveSafe`）检查；即使同时设置了 `INTEGRATION_ALLOW_PROD=1` 和 `INTEGRATION_ALLOW_DESTRUCTIVE=1`，对生产目标的写操作也会失败
- 对 rate-limit 行为进行分类而不是误判成 contract failure

这层设计很有针对性，因为第三方 API 与内部 API 最大的不同之一，就是你无法完全控制其副作用成本。skill 因此优先把默认执行路径收敛到低风险调用，再把高风险 mutation 调用变成额外授权动作。

这也是为什么它对 paid API、rate-limit header、`Retry-After`、secret logging 都有单独补充规则。它不是在追求“更全面”，而是在追求“默认更安全”。

SKILL.md 的供应商特定安全补充一节把这些要求写成 9 条规则：sandbox host 白名单、测试账号白名单、任何开关下都不向生产环境写数据、写操作必须带 idempotency key、调用预算、处理 `Retry-After`、打码、gRPC 专用要求，以及有上限的重试。SKILL.md 把它们称为 “executable”：回归测试会在编译好的 Go fixture 里运行这些规则提到的辅助函数。至于测试代码怎么使用这些函数，只有按检查清单给测试打分时才会检查；对 gRPC 来说，这包括检查状态码、每个 RPC 的 deadline 和关闭连接。`COVERAGE.md` 把缺少真实的 gRPC server 列为已知缺口。

默认情况下测试不重试。确实需要重试时，最多重试 2 次（共 3 次尝试），等待时间也有上限。每次调用都用 `context.WithTimeout` 设置超时，例如 10–30 秒，避免请求一直挂着。限流方面，`getHonoringRateLimit` 按 `Retry-After` 的要求等待，最多重试 `maxRetries` 次；skill 调用它时传 2，限流引起的重试也算在上面的次数里。持续返回 `429` 时按 `rate-limit` 失败，绝不 skip。`Retry-After` 比函数的上限还长时，也立即按 `rate-limit` 失败：按上限等待后重试，等于在 vendor 允许之前就再发请求。2026-12-11 之前，这个函数会把这种等待缩短到上限然后重试；用 `Retry-After: 60` 和 200ms 上限探测时，它每隔 200ms 发了一次请求，共 3 次。`parseRetryAfter` 会把超过 24 小时的值截断，按它的注释，非常大的值乘以 `time.Second` 会溢出成负数，导致几乎立即重试。

### 4.11 输出契约

这个 skill 要求每次执行都输出报告，至少包括：

- integration target
- gate vars
- exact commands
- timeout / retry
- 降级级别（`Full` / `Scaffold` / `Blocked`）
- result summary，含 `N passed, N failed, N skipped`
- 失败分类
- missing prerequisites
- 写了或审查了测试代码时，质量评分表的结论（见 4.22）

这层设计解决的是一个现实问题：团队往往拿到测试代码后，依然不知道：

- 该设置哪些变量
- 该跑什么命令
- 为什么当前是 skip
- 失败是配置问题还是契约问题

结构化输出把“测试文件”升级成“测试交付物”。2026 年 3 月的评估里，这也是 skill-only 差异之一：with-skill 的报告可以直接支持复现与 triage，without-skill 只有简短摘要。当时的输出契约还没有降级级别、测试数量和质量评分表结论这几项。

输出契约里还有几条 CI 完整性规则：测试实际被 skip 时绝不报告 PASS；`(cached)` 结果不能当作真实调用过 vendor 的证据——`go test` 复用之前的结果、没有运行测试二进制时会打印 `ok … (cached)`——所以每次真实运行都要带 `-count=1`。`common-output-contract.md` 和 `api-integration-test` 里同用途的文件是平行的两份，但它是单独的文件：改动不会在两个 skill 之间同步。

### 4.12 references 要按任务形态加载

`thirdparty-api-integration-test` 的 references 不是一次全读，而是分层使用：

- `common-integration-gate.md` 总是要读
- `common-output-contract.md` 总是要读
- 写测试代码时总是要读 `go-baseline.md`
- `checklists.md` 在 authoring / triage 时读；写完或审查完测试代码后，必须按其中的 Test Quality Checklist 打分并报告结论
- `vendor-examples.md` 在仓库内没有现成 vendor 模式时读

这种设计很合理，因为第三方 API 测试有一部分是共性问题：

- gate
- prod safety
- 输出契约

另一部分则是针对具体 vendor 的模板与运行命令。配置门禁和输出契约这两份共性文件每次都读；vendor 模板只在仓库里没有现成写法时才读。

2026-03-11 评估里的 token 数据是在 80 行的 `SKILL.md` 加 4 个参考文件上测的。现在的 `SKILL.md` 约 230 行，2026-07-24 那一轮又新增了 `go-baseline.md`（约 400 行），所以那些数据已经不能描述现在的文件。这些辅助函数单独放在一个参考文件里、而不写进 `SKILL.md`，是因为它们要原样复制，并且要和回归测试的 fixture 逐个 token 比对，不能被改写（见 4.15）。

### 4.13 Skip vs Fail：配置错误的运行必须失败

所有测试都 skip 时，`go test` 的退出码是 0。所以在配置错误的运行里调用 `t.Skip` 会造成假绿：一个丢了配置、或者指向真实 vendor 的 CI 任务会悄悄通过。skill 因此把情况分开：

| 情况 | 行为 |
|------|------|
| 没有打开 run gate（`THIRDPARTY_INTEGRATION != 1`） | `t.Skip`（没有要求运行） |
| gate 已打开，某个必需变量缺失或为空 | `t.Fatalf` |
| gate 已打开，按 `ENV` 或 host 判断目标是生产环境，且没有 `INTEGRATION_ALLOW_PROD=1` | `t.Fatalf` |
| gate 已打开，账号不在 `VENDOR_TEST_ACCOUNTS` 里（任何开关都不能放行） | `t.Fatalf` |
| gate 已打开，写操作没有 `INTEGRATION_ALLOW_DESTRUCTIVE=1` | `t.Skip`（按需开启的一层，放在单独的 CI 任务里） |

gate 打开之后，唯一可以接受的 `t.Skip` 是写操作层或脚手架层这种按需开启、且基础 gate 不依赖它的测试。处于 `Scaffold` 降级级别的测试（一个 `t.Skip`，加上每个缺失值的待补标记）也因为同样的原因，必须排除在正式的 CI 门禁之外。

单个测试 skip 没有问题，但一次运行里所有测试都 skip，就什么都没有验证。运行脚本把这种运行、以及 `-run` 模式一个测试都没匹配到的运行，都当作失败（见 4.20）。

上表说的是测试代码自身的行为。运行脚本会更早拒绝：只要 `THIRDPARTY_INTEGRATION` 不是 `1`，它就以状态码 3 退出，不会启动 `go test`（见 4.18）。

仓库里最早的版本（2026-03-13，评估之后两天）写的恰好相反（“缺少必需变量时 skip，而不是让本地流水线失败”）；2026-07-24 那一轮把它反过来了。

### 4.14 生产环境由 host 白名单和账号白名单判断，判断不了就按生产处理

SKILL.md 要求按 `ENV`、并且按解析出的 host 和账号判断是否为生产环境，绝不只看 `ENV`：`ENV` 只是一个环境标签，请求实际发往的是 base URL 里的 host。所以只有 host 列在 `VENDOR_SANDBOX_HOSTS` 里时，目标才算非生产环境。没有这个列表，或者 host 不在列表里，都按生产环境处理。

`isProdVendorTarget` 要求一个带非空 host 的绝对 `http(s)` URL，因为 `url.Parse` 遇到 `api.vendor.com` 这样的相对引用不会报错，而是返回空的 scheme 和 host。凡是不能读成绝对 sandbox URL 的，一律按生产环境处理。

`VENDOR_TEST_ACCOUNTS` 是必需的，account、project 或 tenant 必须在这个列表里。任何开关都不能跳过这项检查：`INTEGRATION_ALLOW_PROD=1` 只放宽按 `ENV`/host 的拒绝，而且只对读操作生效。2026-12-11 之前，SKILL.md 的措辞把账号检查也放在同一个开关之下，而辅助函数其实在任何情况下都检查账号；现在措辞和函数一致了。空账号会先被拒绝：2026-12-11 的一次探测发现，`VENDOR_TEST_ACCOUNTS` 末尾多一个逗号（`acct_test_1,`）时，拆分后的列表里有一个空条目，`assertTestAccount` 就接受了空账号。

gRPC 目标是 `host:port` 或 `dns:///host:port`，不是 URL，所以有单独的辅助函数（`grpcTargetHost`、`isProdGRPCTarget`、`requireVendorGRPCIntegration`）。它们只接受 `dns`、`passthrough` 两种 resolver scheme 或不带 scheme；遇到 `xds:///…` 这类未知 resolver 直接按生产环境处理，因为目标里写的 host 不一定是实际连接的地址。

### 4.15 安全辅助函数原样复制，并带一行版本信息

`references/go-baseline.md` 里放着标准的辅助函数：门禁函数、写操作门禁、打码和脱敏、`parseRetryAfter`、`getHonoringRateLimit`、对应的 gRPC 版本、调用预算，以及 `vendorTransport`。SKILL.md 要求模型原样复制，不要改写其中的安全逻辑：它们是安全约定，不是风格偏好。

- **每个包一个文件。** 同一个包里放两份无法编译，而且运行预算（`vendorCallsUsed`）是每个包的测试二进制一个计数器。
- **与被测代码保持一致。** 回归测试的 fixture 里有同样的函数；契约测试比较它们规范化后的完整函数体，所以文档和实际被测试的代码不会出现差异。
- **一行版本信息。** 每份复制都保留形如 `// thirdparty-api-integration-test go-baseline 2026-12-11 (helpers sha256:…)` 的一行，以后可以拿仓库里的这份和 skill 当前的版本比较。测试会对规范化后的函数体重新计算哈希，所以改了函数却没更新这一行，测试就会失败。
- **只用标准库**，复制过去不会增加依赖。

### 4.16 检查放在 HTTP transport 里，每个请求、每次重定向都检查

2026-12-11 之前，“不向生产环境写数据”能不能成立，取决于每个测试有没有调用正确的门禁函数。当时的 `requireVendorIntegration` 已经会拒绝生产环境的 host，但设置了 `INTEGRATION_ALLOW_PROD=1` 时不会；这时如果测试漏掉 `assertVendorDestructiveSafe`，写请求就可能发到生产环境。两个函数都没调用的测试，可以把写请求发到任何 host。

现在的规则是，每个真实的 HTTP 调用都要经过 `vendorTransport`：测试用 `newVendorTransport` 构建 vendor client，由它的 `RoundTrip` 对每个请求单独判断：

- host 不在 `VENDOR_SANDBOX_HOSTS` 里，或者 `ENV=prod` 时的任何 host，都算生产环境
- 发往生产环境的请求会被拒绝，除非设置了 `INTEGRATION_ALLOW_PROD=1`；即使设置了，也只放行 `GET` / `HEAD` / `OPTIONS`——不管测试有没有调用写操作门禁，写请求都不会发到生产环境
- 它发出的每个请求都计入运行预算（见 4.17），包括 client 内部的重试

它只检查 `ENV`、host 和请求方法；账号白名单、`INTEGRATION_ALLOW_DESTRUCTIVE` 和 idempotency key 仍然只由测试调用的门禁函数检查。

因为每个请求单独判断，每次重定向也会被判断：有一个行为测试让 sandbox host 返回 `302 → production`，底层 transport 只收到了 1 个请求。所以即使测试忘了调用门禁函数，这项检查依然成立。但它管不到用别的方式构建的 client：测试如果用 `http.DefaultClient`，或者用 `http.Get` 这类简便函数去调用 vendor，这项检查和调用预算都会被绕过。SKILL.md 禁止这样写，但运行脚本不会拒绝，因为同样一行代码用在测试自己的 `httptest` server 上是正确的，按源码拒绝会把正确的测试也拒绝掉。能发现它的只有下面说的检查清单 C3 项。`RoundTrip` 返回 error 而不是调用 `t.Fatalf`，因为它可能不在测试 goroutine 上运行；client 会把 error 交回调用方。`getHonoringRateLimit` 会自己用 `vendorTransport` 包一个 client，所以传给它的 `base` 必须是原始 transport——如果传进去的已经是 `vendorTransport`，每次尝试都会被计两次。

检查清单 C3 项要求每个发往本机之外的 HTTP 调用都经过 `vendorTransport`（不能用 `http.DefaultClient`，也不能用 `http.Get` / `Post` / `PostForm` / `Head`）。如果 vendor client 没有可以替换 transport 或 `*http.Client` 的地方，报告里必须写明这一点，并且每次调用都用 `spendVendorCall` 计入预算。

这项检查只对 HTTP 有效。gRPC 调用不经过 `vendorTransport`，所以对 gRPC 来说，测试调用的门禁函数是唯一的 host 检查。按每个 RPC 做检查的办法（比如 unary client interceptor）没有提供，因为它要引入 `google.golang.org/grpc` 和 protoc 工具链，而离线的测试环境拿不到；`scripts/tests/COVERAGE.md` 把这一点列为已知缺口。

### 4.17 调用预算按每个包的一次运行计算，不按每个测试计算

`VENDOR_MAX_CALLS`（默认 20）限制每个包一次运行——也就是一个测试二进制里的全部测试加起来——的真实 vendor 调用次数。2026-12-11 之前，预算对象（`callBudget`、`budgetTransport`）是每个测试各建一个，上限对每个测试分别生效，N 个测试最多可以发出 N 倍于上限的调用。`go-baseline.md` 的注释是这样说的：按测试计数时，50 个测试 × 20 次调用，可能在一个看上去是 20 的上限下花掉 1000 次付费调用。

现在计数器是一个包级变量（`vendorCallsUsed`），由 `vendorTransport` 和 `spendVendorCall` 共用。`spendVendorCall(t)` 用于不能经过 transport 的调用——gRPC RPC，或者自己管理 transport 的 SDK——超过上限时让测试失败。

运行脚本固定 `-p` 和 `-parallel`（默认串行，通过 `VENDOR_TEST_PARALLELISM` 最多调到 4），原因写在它的注释里，与此相关：上限是按测试二进制算的，`-p` 太大会同时跑好几份预算，`-parallel` 太大会冲击 vendor 的限流。

### 4.18 用受控的运行脚本，而不是直接 `go test`

测试只能通过 `scripts/run_vendor_integration.sh` 运行，并且要在目标仓库的根目录下运行：

```bash
bash ${CLAUDE_SKILL_DIR}/scripts/run_vendor_integration.sh --env-prefix <VENDOR>_ .env.integration ./internal/pkg/thirdparty/<vendor> -run Integration
```

- **为什么要运行脚本。** 不同的 Bash 调用之间不会传递环境变量，所以“先 `export` 再 `go test`”在严格的工具运行环境下不可靠；运行脚本在一次调用里完成这些事。
- **env 文件只解析，不 `source`。** `source` 会执行藏在文件里的 shell 代码。遇到格式不对的行时只报告行号，因为那一行可能含有 secret。
- **固定的参数。** `-json=false -tags=integration -count=1 -timeout=<bounded> -p=<n> -parallel=<n> -v`。加上 `-json=false`，是因为外部环境里的 `GOFLAGS=-json` 会把输出变成 JSON，4.20 里的检查就找不到任何测试结果。额外参数只允许白名单里的几个（带值的 `-run` / `-skip` / `-shuffle`，以及 `-v` / `-race` / `-short` / `-failfast`），因为 Go 还接受 `-test.count` / `-test.timeout`、`-args`、`-exec`、`-o` 等参数，黑名单很难跟得上。以 `-` 开头的包参数会被拒绝，因为它会排在 `-count=1` 后面并覆盖它。
- **上下限。** `VENDOR_TEST_TIMEOUT`（默认 `300s`）必须在 `[1s, 3600s]` 之内，超出范围的值会被运行脚本拒绝：`0` 等于关掉超时，`999999h` 这样的值等于没有保护。
- **提前拒绝。** 有两类问题会让运行在编译之前就停止。输入（参数、包路径、env 文件的 key、前缀、超时值）格式不对或者不被允许时，以状态码 2 退出。`THIRDPARTY_INTEGRATION` 不是 `1`、缺少 `VENDOR_SANDBOX_HOSTS` 或 `VENDOR_TEST_ACCOUNTS`，或者 `ENV=prod` 却没有 `INTEGRATION_ALLOW_PROD=1` 时，以状态码 3 退出。host 和账号的具体值在测试内部校验。

### 4.19 env 文件采用白名单

只解析不 `source`，能挡住文件里的 shell 代码；但如果任意 key 都导出到环境里，又会回到同一个问题：

- **2026-09-18，实测。** env 文件里一行 `GOFLAGS=-exec=<script>` 就让 `go test` 运行了那个脚本，而测试套件照样打印 PASS，运行脚本退出码为 0。参数白名单没起作用，因为这些参数是通过环境变量传进来的。当时的修复是一个约 30 个 key 的拒绝列表。
- **2026-12-11，探测。** 拒绝列表仍然把 `GOCACHEPROG` 和 `GOENV` 传给了 `go`：一个替身 `go` 收到了它们。至于真正的 `go` 会不会因此执行它们指定的程序，依据的是 `go help environment`，没有做过实际运行。

能改变 `go test`、cgo、git 或测试二进制行为的环境变量没有一个确定的范围，所以“禁止哪些 key”的列表做不完整，而“这个 skill 需要哪些 key”的列表可以列全。现在 env 文件只能设置：

- 门禁相关的 key 和运行脚本自己的设置（`THIRDPARTY_INTEGRATION`、`INTEGRATION_ALLOW_PROD`、`INTEGRATION_ALLOW_DESTRUCTIVE`、`VENDOR_SANDBOX_HOSTS`、`VENDOR_TEST_ACCOUNTS`、`VENDOR_MAX_CALLS`、`VENDOR_TEST_TIMEOUT`、`VENDOR_TEST_PARALLELISM`）
- `ENV` 和 `CONFIG_DIR`
- 以 `--env-prefix` 声明的前缀开头的 key（例如用 `--env-prefix STRIPE_` 放行 `STRIPE_BASE_URL` 和 `STRIPE_TOKEN`）

其他的——`GOFLAGS`、`GOCACHEPROG`、`GOENV`、`PATH`、`HOME`、代理变量、`LD_*`——都会被拒绝，应该放在 shell 或 CI 任务里设置。

前缀特意做成命令行参数。运行脚本的注释给出了原因：这个声明必须来自运行任务的人——在权限确认提示和 CI 配置里都看得到——而不能来自它所约束的那个文件。为了防止有人把 env 文件里的前缀照抄过来，表示工具类变量的前缀（`GIT_`、`SSH_`、`SSL_`、`LD_`、`DYLD_`、`CGO_`、`HTTP_`、`HTTPS_`、`GO_` 等）也会被拒绝。

`VENDOR_TEST_NAME_MATCH` 是最后那道 PASS 检查要找的标记（见 4.20），它在解析文件之前从外部环境读取，文件里不能设置它，即使声明了 `VENDOR_` 前缀也不行。运行脚本的注释记录了原因：env 文件里写上 `VENDOR_TEST_NAME_MATCH=Test` 后，一次只有普通单元测试通过的运行，退出码从 4 变成了 0。

### 4.20 运行脚本检查输出：没有集成测试通过就不算成功，日志里不能出现凭证

- **退出码 4：go test 成功，但没有集成测试通过。** 所有测试都 skip，或者 `-run` / `-skip` 模式什么都没匹配到时，`go test` 的退出码也是 0，但这两种情况都没有验证 vendor。运行脚本读取 `-v` 输出，只有至少一个名字带标记（默认 `Integration`）的测试或者它的子测试通过时才报告成功。只有下面没有子测试的结果才算数：一个父测试的子测试全部 skip 时，Go 仍然会为父测试打印 `--- PASS`。`api-integration-test` 的运行脚本用的是同样的规则。
- **退出码 5：go test 成功，但输出里出现了凭证。** env 文件中名字像凭证的 key（`*TOKEN*`、`*SECRET*`、`*PASSWORD*`、`*_KEY`、`*AUTH*` 等），其长度不少于 8 个字符的值，会在实时输出中被替换成 `[REDACTED]`。成功的运行里出现过这种值时退出码为 5；失败的运行保留 `go test` 自己的退出码。运行脚本的注释说明了为什么不只是替换、还要判失败：日志已经进了终端、CI 日志或模型的上下文。更短的值不跟踪，因为到处替换 `1` 或 `dev` 只会把输出弄乱，起不到保护作用。

替换只按 key 的名字匹配。名字看不出是 secret 的值，或者从外部 shell 导出的 secret，不会被替换，所以测试里的 `maskID`、`redactURL` 和 `unwrapURLErr` 仍然是主要的防护手段。检查清单 C4 项把退出码 5 算作 FAIL。

退出码 2、3、4 的编号与 `api-integration-test` 的运行脚本相同；在这里，3 还包括缺少白名单和目标是生产环境。退出码 5 只有这里才有。

### 4.21 `allowed-tools` 只自动批准运行脚本

现在的 frontmatter 是：

```yaml
allowed-tools: Read, Write, Grep, Glob, Bash(bash ${CLAUDE_SKILL_DIR}/scripts/run_vendor_integration.sh *)
```

2026-12-11 之前，它自动批准的是 `Bash(go test*)`、`Bash(go build*)`、`Bash(go vet*)` 和 `Bash(bash scripts/run_vendor_integration.sh*)`。对这几个 `go` 命令用末尾 `*` 的规则，也会一并批准 `-exec`、`-toolexec` 或 `-vettool`，它们会运行任意程序，跳过 4.18–4.20 里的所有检查。运行脚本那条规则写的是相对路径，所以永远匹配不上文档里按绝对路径调用的写法：做了检查的那条路径没有被自动批准，而直接 `go test` 却被批准了。

现在 SKILL.md 用 `${CLAUDE_SKILL_DIR}` 写运行脚本的路径，Claude Code 在正文和 `allowed-tools` 里都会展开它，所以文档里的命令和规则是匹配的。像 `go vet -tags=integration <pkg>` 这样的编译检查现在会请求权限。契约测试按文本检查规则和文档命令是否匹配；Claude Code 在两处都展开这个变量，依据的是它的 skills 文档，这个 skill 还没有记录过一次实际的权限确认运行。

frontmatter 里还设置了 `disable-model-invocation: true`，所以模型不会自己选用这个 skill，只有用户点名要求时才会运行。契约测试里写明了原因：这个 skill 会对外部 vendor 发起真实的、会产生费用的调用。

### 4.22 分层的质量评分表，以及几层测试

**评分表。** 从 2026-09-18 起，`checklists.md` 里的 Test Quality Checklist 分为三层。Critical（C1 默认按需运行，C2 skip 还是 fail，C3 生产 / host / 账号判断不了就拒绝、写操作门禁和 transport，C4 不泄露 secret、成本有上限）：任何一项 FAIL，总结论就是 FAIL，因为按清单的说法，这几项会花真钱或碰到真实 vendor。Standard 至少 5 项中 4 项通过，Hygiene 至少 4 项中 3 项通过。输出契约第 9 项要求报告各层的计数、总结论，以及按编号列出每个 FAIL；清单给出的理由是：没人报告的评分表，就是没人用的评分表。

**回归测试。** `scripts/tests/` 下有三个测试文件；`COVERAGE.md` 说明每个文件覆盖什么，以及已知缺口。

- `test_skill_contract.py` 读取 SKILL.md 和参考文件。除了 frontmatter、安全规则、命令和引用完整性检查之外，它还逐个函数比较 `go-baseline.md` 和 fixture 里的辅助函数，并检查版本行的哈希；检查示例里每个 `&http.Client{…}` 都用了 `newVendorTransport`、gRPC 示例里每次 RPC 调用之前都有它自己的一次 `spendVendorCall(t)`；并从源码推出 `COVERAGE.md` 里写的测试方法数和辅助函数数，这两个数过时就失败。其中的 `NormativeRuleGuards` 是 2026-09-18 一次审查发现有些文档改动测试抓不到之后加上的。它检查 SKILL.md 和每份参考文件里决定规则含义的词（allowlist 不能变成 denylist，require 不能变成 may，forbidden 不能变成 permitted）。每个句子必须在它自己的小节里正好出现一次，这样，一条规则被改成相反的意思时，不会因为别处还有同样的字而漏过。Skip vs Fail 表、重试次数上限、超时范围、构建标签、`disable-model-invocation` 和评分表的分层另有各自的测试。这些测试只比较文字：如果规则原文没动，旁边新加了一句与它矛盾的话，测试仍然会通过。
- `test_behavioral_integration.py` 编译一个包含同样辅助函数的 Go fixture，并在多种环境设置下运行：门禁矩阵、写操作门禁、7 种情况的 transport 检查矩阵（请求被拒绝时底层 transport 收到 0 个请求）、重定向、跨测试的预算、`Retry-After`、打码和脱敏、gRPC 门禁，以及 `-count=1` 的缓存检查。它还在 `PATH` 上放一个替身 `go` 来执行运行脚本（env 文件白名单和参数白名单、实际执行的 `go test` 参数、全部 skip 和只有非标记测试通过时判失败、按最内层的结果判断事先录下的 `go test -v` 输出、替换凭证和退出码 5），另外还有一个测试在真实的 Go module 上运行它，其中的子测试全部 skip。使用替身 `go` 的测试用的是 `PATH` 上的 `bash`，2026-12-29 在 macOS `/bin/bash` 3.2 和 bash 5.3 下都通过了。需要编译 Go 代码的测试在没有 Go 时会跳过。从 2026-12-11 起，vendor 用一个返回固定响应的 `http.RoundTripper` 代替，所以没有测试会打开 socket；以前有 6 个测试用了 `httptest` 或去连接端口，在禁止 socket 的沙箱里会被跳过。
- `test_llm_skill_eval.py` 是 2026-09-18 加的，评估 skill 的产出。另外两个文件检查的是规则文字是否存在，或者本仓库自己写的 fixture 行为是否正确，都不看模型的回答。这个评分器会在一组环境设置下运行回答里给出的测试，其中 `refused` 的意思是“没有尝试调用就失败了”——如果只看 `fail`，一个无视 sandbox 白名单、去连 vendor、在连接时失败的回答也会被算作正确拒绝。矩阵里的每个 host 都是 loopback 或连不上的名字，所以即使回答是错的，也碰不到任何真实服务。共有两个 fixture：`vendor_charge_http`（9 种情况的矩阵）和 `internal_handler_redirect`（作用域拒绝）。用真实模型跑时，提示里包含 SKILL.md 和全部参考文件，因为要复制的辅助函数在 `go-baseline.md` 里。没有设置 `THIRDPARTY_SKILL_EVAL_CMD` 时，评分器只用每个 fixture 手写的一份合格示例和一份不合格示例验证过，没有用真实模型跑过。

### 4.23 配置门禁决定可以生成到什么程度

生成或更新测试代码之前，skill 会先执行 `references/common-integration-gate.md` 里的门禁：扫描仓库，找出测试需要哪些运行时变量，逐个列出用途、格式和是否必需，然后确定降级级别：

| 级别 | 条件 | 产出 |
|------|------|------|
| `Full` | 变量都已写明，sandbox host 和测试账号已知，gate 变量已定义 | 完整、可以运行的测试 |
| `Scaffold` | 有些变量已知，有些缺失，例如缺少目标 ID | 带 `t.Skip(...)` 的测试，每个缺失的值都有 `// TODO:` 标记，并说明缺了什么 |
| `Blocked` | 不知道 gate 变量，base URL 或 sandbox host 无法确定，或者作用域不清楚 | 不生成可以运行的代码，只给出必需变量清单、示例命令、配置步骤和原因 |

这道门禁还禁止为了让测试看起来能运行而猜测 endpoint、凭证或标识符。缺少的值要如实写明，报告里也要写出采用了哪个级别（见 4.11）。

## 5. 这个设计解决了哪些具体问题

结合当前 `SKILL.md`、关键 references、脚本和评估报告，可以把它解决的问题归纳为：

| 问题类型 | skill 中的对应设计 | 实际效果 |
|----------|-------------------|----------|
| 第三方 / 内部 API 测试混用 | 作用域校验门禁 | 测试策略更准确 |
| 凭证存在就误触发测试 | 显式 gate env var | 运行边界更清晰 |
| 误打生产 vendor | 按 `ENV`、host 白名单和账号白名单拒绝生产环境，判断不了就拒绝 | 成本与副作用更可控 |
| 付费 / 高成本测试进入默认路径 | Build tag isolation | CI 与本地默认路径更安全 |
| env var 格式脆弱 | TrimSpace + ParseInt + validation | 启动前就能暴露问题 |
| 缺少配置时用猜测的值代替 | 配置门禁的 `Full` / `Scaffold` / `Blocked` 三个级别 | 缺什么会写在报告里 |
| 只证明“有响应” | protocol + business 双断言 | 契约验证更完整 |
| 失败难以 triage | 失败分类 + 输出契约 | 排障更直接 |
| test data 污染或不可重复 | lifecycle policy、idempotency key、`t.Cleanup` | 测试更可复用 |
| 配置坏掉的 CI 任务因为全部 skip 而通过 | Skip vs Fail；运行脚本退出码 4 | 配置问题会表现为失败 |
| 忘了调用门禁函数的测试向生产环境写数据 | `vendorTransport` 检查每个请求和每次重定向 | 只要测试用 `newVendorTransport` 构建 client，忘了调用门禁函数时规则也成立 |
| 每个测试各自花满调用上限 | 一个包级预算；固定 `-p` / `-parallel` | 上限覆盖一个包一次运行里的全部测试；一次运行多个包时，每个包各有一份预算 |
| 重试无视 vendor 的 `Retry-After` | 等待时间超过上限时按 `rate-limit` 失败 | `getHonoringRateLimit` 不会在 vendor 允许之前再发请求；vendor client 自己的重试不受这项检查 |
| env 文件改变了 `go test` 实际运行的内容 | env 文件 key 白名单加 `--env-prefix` | 工具链设置留在 shell 或 CI 任务里 |
| 测试打印的 token 进了日志 | `maskID` / `redactURL` / `unwrapURLErr`；运行脚本替换凭证并以退出码 5 失败 | 泄露会被遮住，并让运行失败 |
| 自动批准 `go test` 也就批准了 `-exec` | `allowed-tools` 只批准运行脚本 | 运行测试必须经过运行脚本的检查 |
| 模型自行发起会产生费用的调用 | `disable-model-invocation: true` | 只有用户点名要求时才会运行这个 skill |
| 复制过去的辅助函数和 skill 里的悄悄不一致 | 原样复制、带 sha256 的版本行、完整函数体比较 | 可以拿仓库里的副本和当前版本对照 |

## 6. 主要亮点

### 6.1 它把第三方 API 测试先定义为安全问题，再定义为测试问题

先控制运行边界，再谈断言细节，这是这个 skill 最重要的设计取向。

### 6.2 显式 gate + prod safety + 构建标签形成了清晰的安全闭环

这三层组合在一起，让第三方 API 集成测试默认 opt-in、默认隔离、默认拒绝生产。

### 6.3 能判断任务是否超出自己的范围

它不只是会写测试，还会判断什么时候不该用自己，并把任务转给更合适的 skill。

### 6.4 它把“失败可诊断”纳入设计目标

失败分类、缺失前置条件、精确命令，使测试结果可以直接进入排障分诊，而不是只留下一个红灯。

### 6.5 它对高成本 vendor 场景非常敏感

paid API、rate-limit、mutation endpoint、tenant 污染、secret logging，这些都被纳入了默认规则。

### 6.6 它的真正增量，在执行治理而不在基本测试代码能力

2026-03-11 的评估已经说明：基础模型本来就会写 `context.WithTimeout`、基本断言、真实 client 路径、文件命名；真正的差距在 gate env vars、prod safety、构建标签、error precision、scope analysis 和 structured output。这说明 `thirdparty-api-integration-test` 的核心价值是第三方测试治理，而不是单纯“更会写 Go integration test”。那次评估测的是 3 月的版本，之后的版本没有重新测过。

### 6.7 主要的安全规则由 transport 和运行脚本执行，不靠测试代码

不向生产写数据、调用预算、`go test` 的参数、env 文件能设置什么，这些都由 transport 和运行脚本来执行，而不只是写在说明里。测试忘了调用门禁函数、env 文件里写了工具链变量、一次运行什么都没通过，这些情况都会被测试作者没写的代码拦下来。对 gRPC 来说只做到了一部分：向生产环境的写操作靠测试调用的门禁函数拦截，每次调用也要由测试用 `spendVendorCall` 计入预算（见 4.16、4.17）。

### 6.8 辅助函数和规则的措辞都有测试检查

文档里的辅助函数和实际执行的代码逐一比较，SKILL.md 和参考文件里决定规则含义的词有测试检查，运行脚本用替身 `go` 和真实的 Go module 来跑，评分器会运行回答里给出的测试。

## 7. 什么时候适合用，什么时候不该硬用

| 场景 | 是否适合 | 原因 |
|------|----------|------|
| 第三方 vendor HTTP / gRPC API 客户端测试 | 非常适合 | 这是核心场景 |
| 真实外部调用失败的排障分诊 | 非常适合 | 失败分类和输出契约很有帮助 |
| 付费或限流 API 的 gated regression | 非常适合 | 默认安全边界足够强 |
| gRPC vendor client | 适合，有已知缺口 | 门禁函数和 `spendVendorCall` 覆盖了 gRPC，但按请求检查 host 和方法只对 HTTP 有效 |
| 自己管理 HTTP transport 的 vendor SDK | 适合，需在报告里说明缺口 | 每次调用用 `spendVendorCall` 计入预算，报告里必须写明没有可替换 transport 的地方（检查清单 C3） |
| 内部 HTTP / gRPC API 测试 | 不适合 | 应转到 `api-integration-test` |
| 纯单元测试 | 不适合 | 应转到 `unit-test` |
| 浏览器 E2E 流程 | 不适合 | 完全超出范围 |

## 8. 结论

`thirdparty-api-integration-test` 的真正亮点，不是它能写出一条第三方 API 调用，而是它把第三方集成测试里最容易失控的因素系统化了：先判断 scope，再建立显式 gate、生产保护和构建标签隔离，再对 env vars、真实 client 路径、协议级与业务级断言、失败分类和测试数据生命周期做严格约束，最后把执行结果结构化交付出来。后来几轮审查之后，那些一旦出错就会花钱或碰到生产环境的规则——向生产写数据、调用预算、env 文件、最后的 PASS 判断——也由 transport 和运行脚本来执行；对用 `newVendorTransport` 构建的 HTTP client 来说，这些规则不再依赖每个生成的测试都把每次门禁调用写对。

从设计上看，这个 skill 很清楚地体现了一条原则：**高质量第三方 API 集成测试的关键，不是尽快打通一次请求，而是让每次真实外部调用都默认安全、默认可控、默认可诊断，并且让团队知道什么时候该跑、为什么没跑、失败属于哪一类、下一步该怎么复现。** 这也是它特别适合 vendor contract verification、外部调用故障排查和高成本 API gated regression 场景的原因。

## 9. 文档维护

当以下内容发生变化时，这份文档应该同步更新：

- `skills/thirdparty-api-integration-test/SKILL.md` 中的作用域校验门禁、必需模式、Skip vs Fail 表、配置门禁、供应商特定安全补充、安全规则、Execution 一节、`allowed-tools`、`disable-model-invocation` 或输出契约发生变化。
- `skills/thirdparty-api-integration-test/references/common-integration-gate.md`、`common-output-contract.md`、`checklists.md`、`go-baseline.md` 或 `vendor-examples.md` 中的关键 gate、报告格式、checklist、辅助函数或 vendor 模板发生变化。
- `skills/thirdparty-api-integration-test/scripts/run_vendor_integration.sh` 的 env 文件规则、固定参数或退出码发生变化。
- `skills/api-integration-test/scripts/run_integration.sh` 的退出码或子测试检查发生变化，因为 4.20 比较了两个运行脚本。
- `skills/thirdparty-api-integration-test/scripts/tests/COVERAGE.md` 中的测试分层或已知缺口发生变化。
- `evaluate/thirdparty-api-integration-test-skill-eval-report.md` 或 `evaluate/thirdparty-api-integration-test-skill-eval-report.zh-CN.md` 中支撑本文判断的核心结果发生变化。

建议按季度复查一次；如果 `thirdparty-api-integration-test` 的 scope 路由、显式 gate 规则、prod safety、构建标签规则、transport 检查、运行脚本或输出契约有明显重构，则应立即复查。

## 10. 相关阅读

- `skills/thirdparty-api-integration-test/SKILL.md`
- `skills/thirdparty-api-integration-test/references/common-integration-gate.md`
- `skills/thirdparty-api-integration-test/references/common-output-contract.md`
- `skills/thirdparty-api-integration-test/references/checklists.md`
- `skills/thirdparty-api-integration-test/references/go-baseline.md`
- `skills/thirdparty-api-integration-test/references/vendor-examples.md`
- `skills/thirdparty-api-integration-test/scripts/run_vendor_integration.sh`
- `skills/thirdparty-api-integration-test/scripts/tests/COVERAGE.md`
- `evaluate/thirdparty-api-integration-test-skill-eval-report.md`
- `evaluate/thirdparty-api-integration-test-skill-eval-report.zh-CN.md`
