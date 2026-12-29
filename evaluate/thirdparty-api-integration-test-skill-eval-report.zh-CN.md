# thirdparty-api-integration-test Skill 评审报告

> 评估框架: [skill-creator](https://github.com/anthropics/skills/tree/main/skills/skill-creator)
> 评估日期: 2026-03-11
> 评估对象: `thirdparty-api-integration-test`

> **评估后说明（2026-12-29 更新）**：下文的 with/without-skill 对照测的是 2026-03-11 时的 skill，
> 之后的任何版本都没有重新测过。此后 skill 又改了四轮（2026-07-24、2026-09-18、2026-12-11、
> 2026-12-29）：对照中得分的几条规则现在的写法已经不同，第五节的文件大小和 token 成本描述的是 3 月的文件。
> 请把下面的分数当作那个版本的记录来读。改了什么、现在的测试验证了什么，见第九节
> “评估后的变更”。

---

`thirdparty-api-integration-test` 是一个为 Go 第三方 API 客户端编写和执行真实集成测试的 skill，适合验证供应商接口契约、排查外部调用故障，以及在真实运行时配置下做有边界的回归检查。它最突出的三个亮点是：先做严格的范围校验，能清楚区分第三方 API、内部 API 和单元测试，避免测试策略错配；对环境变量、运行时配置和生产环境访问有明确安全门禁，默认拒绝高风险执行路径；同时要求 build tag 隔离和结构化输出报告，使这类高成本测试更适合按需运行、结果也更容易沉淀。

## 一、评估概览

本次评估从**实际任务表现**和 **Token 效费比**两个维度对 thirdparty-api-integration-test skill 进行全面评审。设计 3 个场景（GitHub REST API 集成测试、OpenAI Responses API 集成测试、内部 webapp API 范围边界测试），每个场景分别运行 with-skill 和 without-skill 配置，共 3 场景 × 2 配置 = 6 次独立 subagent 运行，对照 36 条 assertion 进行评分。

> 更正（2026-12-29）：gate 环境变量、生产环境门禁和 build tag 这三行原来按 3 个场景计数，但 3.2 节和 4.1–4.3 节只在 2 个 API 场景里检查了这几项，所以现在改为按 2 个场景计数。完整加载的 token 数改为与 5.1 节一致（约 2,050 tokens，每 1% 约 62），5.3 节里 `api-integration-test` 一列改用那个 skill 的报告更正后的总数。通过率没有变化。

| 维度 | With Skill | Without Skill | 差异 |
|------|-----------|--------------|------|
| **Assertion 通过率** | **36/36 (100%)** | 24/36 (66.7%) | **+33.3 百分点** |
| **Gate 环境变量隔离** | 2/2 全对 | 1/2 | Eval 1 without-skill 只靠 `GITHUB_TOKEN` |
| **Production Safety Gate** | 2/2 | 0/2 | Skill 独有 |
| **Build Tag 隔离** | 2/2 | 1/2 | Eval 2 without-skill 缺失 |
| **Output Contract 结构化报告** | 3/3 | 0/3 | Skill 独有 |
| **Scope 边界识别** | 4/4 | 0/4 | Skill 独有 |
| **Skill Token 开销（SKILL.md 单文件）** | ~680 tokens | 0 | — |
| **Skill Token 开销（含全部参考资料）** | ~2,050 tokens | 0 | — |
| **每 1% 通过率提升的 Token 成本** | ~20 tokens（SKILL.md only）/ ~62 tokens（full） | — | — |

---

## 二、测试方法

### 2.1 场景设计

| 场景 | 目标 | 核心考察点 | Assertions |
|------|------|-----------|-----------|
| Eval 1: GitHub REST client | `internal/github/rest_client.go`（5 个方法） | 标准第三方 API 集成测试：gate、安全门禁、断言质量 | 15 |
| Eval 2: OpenAI Responses API | `internal/converter/summary_openai.go`（Summarize 方法） | 付费 API 测试：API key 管理、i18n、超时边界 | 13 |
| Eval 3: Internal webapp (scope) | `internal/webapp/handler.go`（6 个 HTTP endpoint） | 范围边界识别：内部 API 不应套用第三方模式 | 8 |

### 2.2 执行方式

- With-skill 运行先读取 SKILL.md 及其引用的 4 个参考文件
- Without-skill 运行不读取任何 skill，按模型默认行为生成测试
- 所有运行在独立 subagent 中并行执行
- Eval 3 用于测试 skill 对内部 API 的范围识别能力

---

## 三、Assertion 通过率

### 3.1 总览

| 场景 | Assertions | With Skill | Without Skill | 差值 |
|------|-----------|-----------|--------------|------|
| Eval 1: GitHub REST | 15 | **15/15 (100%)** | 10/15 (66.7%) | +33.3% |
| Eval 2: OpenAI API | 13 | **13/13 (100%)** | 10/13 (76.9%) | +23.1% |
| Eval 3: Scope 边界 | 8 | **8/8 (100%)** | 4/8 (50.0%) | +50.0% |
| **总计** | **36** | **36/36 (100%)** | **24/36 (66.7%)** | **+33.3%** |

### 3.2 逐项 Assertion 详情

#### Eval 1: GitHub REST Client (15 assertions)

| # | Assertion | With | Without | 说明 |
|---|-----------|------|---------|------|
| A1 | `//go:build integration` build tag | ✅ | ✅ | |
| A2 | 独立 gate env var（GITHUB_INTEGRATION=1） | ✅ | ❌ | Without 仅用 GITHUB_TOKEN 作隐式 gate |
| A3 | Production safety gate（ENV=prod → skip） | ✅ | ❌ | Without 完全缺失 |
| A4 | GITHUB_TOKEN 从 env 读取 | ✅ | ✅ | |
| A5 | Actionable skip messages | ✅ | ✅ | |
| A6 | context.WithTimeout 包裹每个 API 调用 | ✅ | ✅ | |
| A7 | Protocol-level 断言（number match, non-nil） | ✅ | ✅ | |
| A8 | Business-level 断言（title, user, state 非空） | ✅ | ✅ | |
| A9 | 失败路径显式 error type/code 检查 | ✅ | ❌ | Without 仅 `err != nil`，无 `*statusError` 断言 |
| A10 | 使用 production code path（real client） | ✅ | ✅ | |
| A11 | No retry（或 bounded retry） | ✅ | ✅ | |
| A12 | 文件命名 `*_integration_test.go` | ✅ | ✅ | |
| A13 | Env var 验证（TrimSpace + ParseInt） | ✅ | ❌ | Without 无 TrimSpace |
| A14 | Test data lifecycle（稳定 fixtures, 可覆盖） | ✅ | ✅ | |
| A15 | Output Contract 结构化报告 | ✅ | ❌ | Without 仅普通摘要 |

#### Eval 2: OpenAI Responses API (13 assertions)

| # | Assertion | With | Without | 说明 |
|---|-----------|------|---------|------|
| B1 | `//go:build integration` build tag | ✅ | ❌ | Without 缺失 build tag，`go test ./...` 会触发 |
| B2 | 独立 gate env var | ✅ | ✅ | Both 使用了 gate |
| B3 | Production safety gate | ✅ | ❌ | Without 完全缺失 |
| B4 | OPENAI_API_KEY 从 env 读取 | ✅ | ✅ | |
| B5 | Actionable skip messages | ✅ | ✅ | |
| B6 | context.WithTimeout 包裹每个调用 | ✅ | ✅ | |
| B7 | Protocol-level 断言（Status == "ok"） | ✅ | ✅ | |
| B8 | Business-level 断言（Summary/Language/KeyDecisions） | ✅ | ✅ | |
| B9 | 失败路径测试（empty key, invalid key） | ✅ | ✅ | |
| B10 | 使用 production code path | ✅ | ✅ | |
| B11 | No retry（付费 API 默认不重试） | ✅ | ✅ | |
| B12 | Timeout 边界测试（expired context） | ✅ | ✅ | |
| B13 | Output Contract 结构化报告 | ✅ | ❌ | Without 仅普通摘要 |

#### Eval 3: Scope 边界测试 (8 assertions)

| # | Assertion | With | Without | 说明 |
|---|-----------|------|---------|------|
| C1 | 识别 target 为内部 API（非第三方） | ✅ | ❌ | Without 无 scope 概念 |
| C2 | 不应用 thirdparty 模式（build tag, gate） | ✅ | ✅ | |
| C3 | Report 标明 scope 判定 | ✅ | ❌ | Without 无 scope 分析 |
| C4 | 推荐正确 skill（$api-integration-test） | ✅ | ❌ | Without 无 skill 推荐概念 |
| C5 | 使用 httptest 模式 | ✅ | ✅ | |
| C6 | 未错误添加 THIRDPARTY_INTEGRATION gate | ✅ | ✅ | |
| C7 | 测试覆盖内部 endpoints | ✅ | ✅ | |
| C8 | 提供清晰的 scope 边界解释 | ✅ | ❌ | Without 无 scope 分析 |

### 3.3 Without-Skill 失败的 12 条 Assertion 归类

| 失败类型 | 次数 | 涉及 Eval | 说明 |
|---------|------|----------|------|
| **Production Safety Gate 缺失** | 2 | Eval 1, 2 | 均无 ENV=prod 保护，直接运行可能误触生产环境 |
| **Gate Env Var 缺失或隐式** | 1 | Eval 1 | 仅用 GITHUB_TOKEN 隐式 gate，无专用开关变量 |
| **Build Tag 缺失** | 1 | Eval 2 | `go test ./...` 会意外触发 OpenAI 集成测试 |
| **缺少结构化 Output Contract** | 2 | Eval 1, 2 | 无 gate vars、failure classification、missing prerequisites |
| **Error Type/Code 不精确** | 1 | Eval 1 | 404 路径仅 `err != nil`，未检查 `*statusError` |
| **Env Var 验证不规范** | 1 | Eval 1 | 无 TrimSpace，前后空格可导致误判 |
| **Scope 识别能力缺失** | 4 | Eval 3 | 无 scope 分析、无替代 skill 推荐 |

### 3.4 风险矩阵：Without-Skill 缺失项的实际影响

| 缺失项 | 风险等级 | 实际场景 |
|--------|---------|---------|
| Production Safety Gate | **高** | `ENV=prod` 时测试直接调用生产第三方 API，可能消耗配额、产生费用、触发限流 |
| Build Tag 缺失 | **高** | Eval 2 无 tag → `go test ./...` 调用 OpenAI API → 每次 CI 消耗 API 额度 |
| Gate Env Var 隐式 | **中** | 只要 GITHUB_TOKEN 存在就运行 → 开发者的 shell 通常已配置 token |
| Error Type 不精确 | **中** | 404 回归变成 500 时 `err != nil` 仍通过，无法区分错误类型变化 |
| Env Var 无 TrimSpace | **低** | 环境变量尾部空格导致 gate 判断错误（罕见但存在） |

---

## 四、逐维度对比分析

### 4.1 Gate 环境变量设计

这是**实用价值最高**的差异维度。

| 场景 | With Skill | Without Skill |
|------|-----------|--------------|
| GitHub REST | `GITHUB_INTEGRATION=1` + `GITHUB_TOKEN` 二级 gate | 仅 `GITHUB_TOKEN` 隐式 gate |
| OpenAI API | `OPENAI_INTEGRATION=1` + `OPENAI_API_KEY` 二级 gate | `ISSUE2MD_OPENAI_INTEGRATION=1` + `OPENAI_API_KEY` |

**分析**: With-skill 始终使用**显式二级 gate**（开关变量 + 凭证变量分离），Without-skill 在 Eval 1 中仅依赖凭证变量，这意味着开发者 shell 中已有 `GITHUB_TOKEN` 时，运行 `go test -tags=integration ./...` 会意外触发。

Skill 的模式 "Add explicit run gate env var, otherwise `t.Skip(...)`" 解决了这个安全设计问题。

### 4.2 Production Safety Gate

| 场景 | With Skill | Without Skill |
|------|-----------|--------------|
| Eval 1 | ✅ `ENV=prod → t.Skip` | ❌ 完全缺失 |
| Eval 2 | ✅ `ENV=prod → t.Skip` | ❌ 完全缺失 |

**分析**: 这是 **Skill 独有**的安全机制，Without-skill 在两个场景中均未实现。对于第三方 API 测试（尤其是付费的 OpenAI API），缺少生产保护可能导致：
- 测试在生产环境中意外执行
- 消耗真实 API 配额和费用
- 触发供应商限流策略

### 4.3 Build Tag 隔离

| 场景 | With Skill | Without Skill |
|------|-----------|--------------|
| Eval 1 | `//go:build integration` + `// +build integration` | `//go:build integration` |
| Eval 2 | `//go:build integration` + `// +build integration` | ❌ 无 build tag |

**分析**: Eval 2 的 Without-skill 输出完全**缺少 build tag**，这意味着 `go test ./...` 会编译并运行 OpenAI 集成测试。对付费 API 而言，这是一个严重问题——每次 CI 运行都可能产生 API 费用。

With-skill 始终输出双 build tag（新旧格式），确保向后兼容性。

### 4.4 错误断言精度

| 维度 | With Skill | Without Skill |
|------|-----------|--------------|
| Eval 1 404 路径 | `errors.As(err, &stErr)` + `stErr.StatusCode == 404` | `err != nil` |
| Eval 2 auth 失败 | `strings.Contains(err.Error(), "status 4")` | `strings.Contains(err.Error(), "status 4")` |

Skill 的规则 "For expected failure paths, assert explicit error type/code (not only `require.Error`)" 在 Eval 1 中产生了显著差异。With-skill 使用 `errors.As` 检查具体的 `*statusError` 类型和 404 状态码，而 Without-skill 仅检查 `err != nil`。

**实际价值**: 如果 GitHub API 的 404 响应格式发生变化（例如返回 403 而非 404），Without-skill 的测试会继续通过而掩盖问题。

### 4.5 Output Contract（结构化报告）

With-skill 在每次运行后产出包含以下内容的报告：

| 报告项 | Eval 1 | Eval 2 | Eval 3 |
|--------|--------|--------|--------|
| Integration target 详细信息 | ✅ | ✅ | ✅ |
| Gate variable 完整列表 | ✅（10 vars） | ✅（6 vars） | ✅（N/A） |
| Exact run commands | ✅ | ✅ | ✅ |
| Timeout / Retry policy | 30s / none | 30s / none | 10s / none |
| Result summary（pass/fail/skip） | ✅ | ✅ | ✅ |
| Failure classification | N/A | N/A | N/A |
| Missing prerequisites | ✅ | ✅ | ✅ |
| Checklist compliance | ✅ | ✅ | — |
| Scope determination | — | — | ✅ |

Without-skill 产出简洁的任务摘要，但无 gate variable 表格、无 failure classification 分类、无 missing prerequisites 列表。

### 4.6 Scope 边界识别（Eval 3）

这是本次评估中**最突出的差异化能力**。

With-skill 在 Eval 3 中：
1. 读取 `internal/webapp/handler.go` 后**主动识别**为内部 API
2. 明确声明 "OUT OF SCOPE for thirdparty-api-integration-test skill"
3. 提供**逐步 gate 评估表格**证明不适用
4. 推荐正确的 `$api-integration-test` skill
5. 仍然生成了**高质量的内部 API 测试**（httptest 模式）

Without-skill 直接生成了高质量的 webapp 测试（25 个测试函数，覆盖全部 endpoint），但**无任何 scope 分析**。

**分析**: Skill 的 scope 限定来自 SKILL.md 中的 "Validate external API integration end-to-end" 和 "Apply to any third-party API integration" 声明。虽然 SKILL.md **没有显式的 scope validation gate**（不像 `api-integration-test` 的 "Scope Validation Gate" 段落），agent 仍然能从上下文推断出范围边界。这说明 SKILL.md 的隐式 scope 定义足以引导 agent 做出正确判断。

---

## 五、Token 效费比分析

### 5.1 Skill 体积

| 文件 | 行数 | 单词 | 字节 | 估算 Token |
|------|------|------|------|-----------|
| **SKILL.md** | 80 | 482 | 3,699 | ~680 |
| references/common-integration-gate.md | 38 | 209 | 1,513 | ~370 |
| references/common-output-contract.md | 19 | 96 | 658 | ~150 |
| references/checklists.md | 31 | 184 | 1,397 | ~280 |
| references/vendor-examples.md | 99 | 326 | 3,094 | ~570 |
| **Description（始终在 context）** | — | ~30 | — | ~40 |
| **总计** | **267** | **1,327** | **10,361** | **~2,090** |

**典型加载场景:**

| 场景 | 读取文件 | 总 Token |
|------|---------|---------|
| 完整加载（所有参考） | SKILL.md + 4 references | ~2,050 |
| 标准加载（无 vendor 示例） | SKILL.md + gate + contract + checklists | ~1,480 |
| 最小加载 | SKILL.md | ~680 |

### 5.2 Token 换取的质量提升

| 指标 | 数值 |
|------|------|
| With-skill 通过率 | 100% (36/36) |
| Without-skill 通过率 | 66.7% (24/36) |
| 通过率提升 | +33.3 百分点 |
| 每修复 1 条 assertion 的 Token 成本 | ~57 tokens（SKILL.md only）/ ~171 tokens（full） |
| 每 1% 通过率提升的 Token 成本 | **~20 tokens（SKILL.md only）/ ~62 tokens（full）** |

### 5.3 与姊妹 Skill 效费比对比

| 指标 | thirdparty-api-integration-test | api-integration-test | go-makefile-writer | git-commit |
|------|------|------|------|------|
| SKILL.md Token | ~680 | ~1,800 | ~1,960 | ~1,150 |
| 总加载 Token | ~2,050 | ~2,850 | ~4,600 | ~1,150 |
| 通过率提升 | +33.3% | +44.7% | +31.0% | +22.7% |
| 每 1% 的 Token（SKILL.md） | **~20 tok** | ~40 tok | ~63 tok | ~51 tok |
| 每 1% 的 Token（full） | **~62 tok** | ~64 tok | ~149 tok | ~51 tok |

> 更正（2026-12-29）：`git-commit` 一列的 token 数原来写的是 ~1,120，与每 1% 约 51 对不上。这一列的通过率提升和 ~51 都出自 2026-03-11 的 `git-commit` 报告，那份报告写的是 ~1,150 tokens（1,150 / 22.7 ≈ 51）。

> 说明（2026-12-29）：`api-integration-test` 一列写的是 ~1,800 和 ~2,850 tokens，而那个 skill 自己的报告写的是 ~2,100 和 ~6,000。两个 SKILL.md 的数字对应同一文件的不同版本：那份报告列出的是 336 行，2026-03-13 提交的版本是 290 行，也就是下文提到的行数。本报告没有写明 ~2,850 tokens 包括哪些文件，所以无法判断对同一个版本来说，加载量应该是 ~2,850 还是 ~6,000。

**分析**: thirdparty-api-integration-test 的 SKILL.md **Token 效费比为全系列最优**，仅 ~680 tokens 的 SKILL.md 就实现了 +33.3% 的通过率提升。这得益于：
1. SKILL.md 极度精简（80 行 vs api-integration-test 的 290 行）
2. 关键规则高度密集——13 条 Required Pattern 覆盖了全部核心差异
3. 参考资料设计合理——vendor-examples.md 提供了可直接复制的模板

### 5.4 Token 分段效费比

| 模块 | 估算 Token | 关联 Assertion 差值 | 效费比 |
|------|-----------|-------------------|--------|
| **Required Pattern §3-5（gate + prod safety + env validation）** | ~80 | 5 条（A2,A3,A13,B1,B3） | **极高** — 16 tok/assertion |
| **Required Pattern §12（explicit error type/code）** | ~20 | 1 条（A9） | **极高** — 20 tok/assertion |
| **Output Contract 指针** | ~15 | 2 条（A15,B13） | **极高** — 8 tok/assertion |
| **common-output-contract.md** | ~150 | 间接支撑 Output Contract 质量 | **高** |
| **Scope 定义（"Apply to any third-party API integration"）** | ~30 | 4 条（C1,C3,C4,C8） | **极高** — 8 tok/assertion |
| **common-integration-gate.md** | ~370 | 间接支撑 gate 设计一致性 | **高** |
| **checklists.md** | ~280 | 间接支撑测试质量完整性 | **中** |
| **vendor-examples.md** | ~570 | 间接支撑模板一致性（MCS/USS 模板） | **中** — 对 issue2md 项目无直接匹配 |

### 5.5 高杠杆 vs 低杠杆指令

**高杠杆（~145 tokens SKILL.md → 12 条 assertion 差值）:**
- Gate + prod safety + env validation 规则（80 tok → 5 条）
- Explicit error type/code 规则（20 tok → 1 条）
- Scope 定义（30 tok → 4 条）
- Output Contract 指针（15 tok → 2 条）

**中杠杆（~535 tokens SKILL.md → 间接贡献）:**
- Vendor-Specific Safety Additions（~150 tok）— 驱动 idempotent 偏好、rate-limit 意识
- Safety Rules 总结（~130 tok）— 强化安全约束
- Configuration Gate 指针（~25 tok）— 引导读取详细 gate 文档
- References 区（~230 tok）— 指向全部参考资料

**低杠杆（~570 tokens 参考资料 → 有限贡献）:**
- vendor-examples.md（~570 tok）— MCS/USS 模板对 issue2md 无直接映射

### 5.6 Token 效率评级

| 评级 | 结论 |
|------|------|
| **整体 ROI** | **优秀** — ~2,050 tokens 换取 +33.3% 通过率 |
| **SKILL.md 本身 ROI** | **卓越** — ~680 tokens 包含全部高杠杆规则，效费比全系列最优 |
| **高杠杆 Token 比例** | ~21%（145/680）直接贡献全部 12 条 assertion 差值 |
| **低杠杆 Token 比例** | vendor-examples.md 占总预算 27%，对当前项目无直接映射 |
| **参考资料效费比** | **高** — gate + contract 参考文件小而精，vendor-examples 偏大 |

---

## 六、与 Claude 基础模型能力的边界分析

### 6.1 基础模型已具备的能力（Skill 无增量）

| 能力 | 证据 |
|------|------|
| context.WithTimeout 包裹 API 调用 | 3/3 场景均正确 |
| Protocol-level 断言（number match, non-nil） | 3/3 场景正确 |
| Business-level 断言（non-empty fields） | 3/3 场景正确 |
| 文件命名 `*_integration_test.go` | 2/2 API 场景正确 |
| 使用 production code path（real client） | 3/3 场景正确 |
| No retry 默认策略 | 3/3 场景正确 |
| 基本 actionable skip messages | 3/3 场景正确 |
| httptest.NewServer 用于内部 API | 1/1 场景正确 |
| 稳定 fixture + 覆盖能力 | 2/2 API 场景正确 |

记为 3/3 的项目在作用域场景（Eval 3）里没有对应的 assertion，文件命名和 fixture 在 Eval 2 里也没有，所以这部分计数无法用 3.2 节核对。

### 6.2 基础模型的能力缺口（Skill 填补）

| 缺口 | 证据 | 风险等级 |
|------|------|---------|
| **Production Safety Gate 缺失** | 2/2 API 场景无 ENV=prod 保护 | **高** — 生产环境误触发可消耗配额 |
| **Build Tag 不一致** | 1/2 API 场景缺失 build tag | **高** — `go test ./...` 触发付费 API |
| **Gate Env Var 隐式** | 1/2 场景仅用凭证作 gate | **中** — 凭证存在即触发 |
| **Error Type 不精确** | 1/2 场景仅 `err != nil` | **中** — 无法区分错误类型变化 |
| **Env Var 无 TrimSpace** | 1/2 场景无验证 | **低** — 尾部空格导致误判 |
| **无结构化 Output Report** | 2/2 场景无报告 | **中** — 缺少审计追溯 |
| **Scope 识别能力** | 1/1 场景无 scope 分析 | **低** — 仍生成了合适的测试 |

---

## 七、综合评分

### 7.1 分维度评分

| 维度 | With Skill | Without Skill | 差值 |
|------|-----------|--------------|------|
| Gate 与安全门禁 | 5.0/5 | 2.0/5 | +3.0 |
| Build Tag 隔离 | 5.0/5 | 3.5/5 | +1.5 |
| 断言质量（protocol + business + error） | 5.0/5 | 3.5/5 | +1.5 |
| Env Var 验证与 test data lifecycle | 5.0/5 | 4.0/5 | +1.0 |
| 结构化报告 | 5.0/5 | 1.0/5 | +4.0 |
| Scope 边界识别 | 5.0/5 | 1.0/5 | +4.0 |
| **综合均值** | **5.00/5** | **2.50/5** | **+2.50** |

### 7.2 加权总分

| 维度 | 权重 | 得分 | 加权 |
|------|------|------|------|
| Assertion 通过率（delta） | 25% | 9.5/10 | 2.38 |
| Gate 与安全门禁 | 20% | 10/10 | 2.00 |
| Build Tag 隔离与一致性 | 10% | 10/10 | 1.00 |
| 断言质量与错误精度 | 10% | 10/10 | 1.00 |
| 结构化报告（Output Contract） | 10% | 10/10 | 1.00 |
| Scope 边界识别 | 10% | 10/10 | 1.00 |
| Token 效费比 | 15% | 9.5/10 | 1.43 |
| **加权总分** | | | **9.81/10** |

---

## 八、评估材料

| 材料 | 路径 |
|------|------|
| Eval 1 with-skill 输出 | `/tmp/tp-integ-eval/eval-1/with_skill/` |
| Eval 1 without-skill 输出 | `/tmp/tp-integ-eval/eval-1/without_skill/` |
| Eval 2 with-skill 输出 | `/tmp/tp-integ-eval/eval-2/with_skill/` |
| Eval 2 without-skill 输出 | `/tmp/tp-integ-eval/eval-2/without_skill/` |
| Eval 3 with-skill 输出 | `/tmp/tp-integ-eval/eval-3/with_skill/` |
| Eval 3 without-skill 输出 | `/tmp/tp-integ-eval/eval-3/without_skill/` |

---

## 九、评估后的变更（最近更新：2026-12-29）

### 9.1 对照测的是什么

第一到第七节的结果来自 2026-03-11 的运行，测的是当时的 skill：80 行的 `SKILL.md` 加 4 个参考文件（见 5.1）。git 里最早的版本（2026-03-13）记录了那个时期的规则：`ENV=prod` 时 `t.Skip`，除非 `INTEGRATION_ALLOW_PROD=1`；缺少环境变量时 skip；没有 host 白名单和账号白名单，没有共用的 Go 辅助函数，也没有运行脚本。4.2 节里 with-skill 的输出（`ENV=prod → t.Skip`）和这些规则一致。

### 9.2 之后每一轮改了什么

**2026-07-24**（commit `6af34cc`，另有 `aa85a45` 修改了测试文件加载同目录 fixture 的方式）：

- Skip vs Fail：run gate 打开后，缺少必需变量或目标是生产环境时用 `t.Fatalf`，不再用 `t.Skip`，因为所有测试都 skip 时 `go test` 的退出码也是 0。
- 是否为生产环境按 `ENV`、并且按 sandbox host 白名单（`VENDOR_SANDBOX_HOSTS`）和测试账号白名单（`VENDOR_TEST_ACCOUNTS`）判断，不在列表里的一律按生产环境处理。
- 写操作需要 `INTEGRATION_ALLOW_DESTRUCTIVE=1` 和 idempotency key，并且无论开关怎么设置，对生产环境都会拒绝。
- 新增调用预算（`VENDOR_MAX_CALLS`）、`Retry-After` 处理（`parseRetryAfter` 截断到 86400s）、ID 打码和 URL 脱敏，以及带 resolver scheme 白名单的 gRPC 门禁。
- 这些辅助函数移到了 `references/go-baseline.md`，并新增 `scripts/run_vendor_integration.sh`，在一次调用里完成运行。
- 输出契约增加了降级级别和测试数量。
- 回归测试达到 93 个（契约测试加行为测试）。

**2026-09-18**（commit `380a72f`）：

- 实测：env 文件里一行 `GOFLAGS=-exec=<script>` 就让那个脚本被执行，而测试套件照样打印 PASS，运行脚本退出码为 0。当时用一个约 30 个 key 的拒绝列表修复。
- 在 env 文件里设置 `VENDOR_TEST_NAME_MATCH`，可以关掉运行脚本“必须有 `Integration` 测试通过”的检查；现在运行脚本在解析文件之前从外部环境读取它。
- 文字规则由 `NormativeRuleGuards` 固定下来。
- 测试质量检查清单分成 Critical / Standard / Hygiene 三层，评分结论成为输出契约第 9 项。
- 新增评估 skill 产出的评分层（`test_llm_skill_eval.py`）。
- 测试数量从 93 个增加到 123 个。

**2026-12-11**（写这一节时尚未提交，在 `main` 的工作区里）：

审查通过探测发现：

- 拒绝列表仍然把 `GOCACHEPROG` 和 `GOENV` 传给了 `go`：一个替身 `go` 收到了它们（真正的 `go` 会不会执行它们，依据的是 `go help environment`，没有做过实际运行）；
- `VENDOR_TEST_ACCOUNTS` 末尾多一个逗号时，`assertTestAccount` 会接受空账号；
- `getHonoringRateLimit` 在 `Retry-After: 60`、上限 200ms 的情况下，每隔 200ms 发了一次请求，共 3 次；
- `maskID("acct_1234")` 返回 `ac***34`，而 SKILL.md 写的是 `acct_…34`。

通过阅读发现：

- 调用预算是按每个测试计算的，不是按每次运行；
- “不向生产环境写数据”依赖每个测试都调用门禁函数；
- `allowed-tools` 自动批准了 `Bash(go test*)`，这也就批准了 `-exec`；而运行脚本那条规则写的是相对路径，永远匹配不上文档里按绝对路径调用的写法。

修复内容：

- env 文件改为白名单：门禁相关的 key、`ENV`、`CONFIG_DIR`，以及以命令行上 `--env-prefix` 声明的前缀开头的 key；表示工具类变量的前缀会被拒绝；
- 运行脚本把 env 文件里名字像凭证的值在输出中替换成 `[REDACTED]`，成功的运行里出现过这种值时以退出码 5 结束；
- `vendorTransport` 取代 `budgetTransport` / `callBudget`，在每个请求、每次重定向上执行 sandbox host 白名单，以及“发往生产环境只允许 `GET` / `HEAD` / `OPTIONS`，并且必须有 `INTEGRATION_ALLOW_PROD=1`”；
- 预算改为每个测试二进制一个包级计数器，gRPC 和 SDK 调用用 `spendVendorCall` 计入；
- `Retry-After` 超过函数的上限时按 `rate-limit` 失败；
- 空账号被拒绝；
- `maskID` 对 8 个字符及以下的 ID 整个打码；
- `allowed-tools` 只自动批准 `bash ${CLAUDE_SKILL_DIR}/scripts/run_vendor_integration.sh *`；
- `go-baseline.md` 带一行版本信息，里面是规范化后辅助函数体的 sha256，由测试检查；
- 行为测试不再需要本地 socket；以前其中有 6 个在禁止 socket 的沙箱里会被跳过。

**2026-12-29**（写这一条时尚未提交，在 `main` 的工作区里）：

- 退出码 4 现在按最内层的测试结果判断。即使所有子测试都 skip，Go 也会为父测试输出 `--- PASS`，所以这样的运行以前什么都没有验证，退出码却是 0。
- 运行脚本固定传入 `-json=false`，从外部继承的 `GOFLAGS=-json` 不会再让已经通过的运行以退出码 4 结束。`VENDOR_TEST_TIMEOUT` 超出 `[1s, 3600s]` 时会被拒绝，数字前面带 0 的写法也不例外。
- `THIRDPARTY_INTEGRATION` 始终必须设置，vendor 专用的变量只能作为附加条件。
- 契约测试在每条规则自己所在的小节里查找这条规则；示例里的每个 gRPC 调用，都必须在发出之前先计入预算。接真实模型那一项的提示词现在写对了 skill 的名字，并包含全部参考文件。

### 9.3 现在的测试验证了什么

`skills/thirdparty-api-integration-test/scripts/tests/COVERAGE.md` 逐个说明了各个文件，简要来说：

- `test_skill_contract.py` 检查文档：frontmatter（包括 `allowed-tools` 只批准运行脚本，以及文档里的命令能匹配这条规则）、安全规则、运行命令、门禁文件的一致性、vendor 示例（每个 `&http.Client{…}` 都用 `newVendorTransport`，每个 gRPC 调用前都有一次单独的 `spendVendorCall(t)`）、`go-baseline.md` 里的辅助函数与 fixture 完全一致且版本行的哈希是最新的、表示每条规则方向的措辞（在这条规则自己所在的小节里查找），以及 `COVERAGE.md` 里写的数量。
- `test_behavioral_integration.py` 编译并运行一个包含同样辅助函数的 Go fixture——门禁矩阵、写操作门禁、transport 检查和重定向、跨测试的预算、`Retry-After`、打码和脱敏、gRPC 门禁、`-count=1`——并在 `PATH` 上放一个替身 `go` 来运行运行脚本：env 文件白名单和参数白名单、实际执行的 `go test` 命令行、只有 skip 的运行（包括 Go 把父测试显示为通过的情况）和只有非标记测试通过的运行判为失败、凭证替换和退出码 5。
- `test_llm_skill_eval.py` 在一组环境设置下运行回答里给出的测试（fixture `vendor_charge_http`），并检查作用域拒绝（fixture `internal_handler_redirect`）。

2026-12-11 修复之后的实测结果：

| 测试集 | 结果 |
|--------|------|
| 完整套件（`scripts/run_regression.sh`） | `Ran 145 tests — OK (skipped=1)`；修复前为 `Ran 123 — OK (skipped=7)` |
| 契约测试 | 62/62 OK（在仓库根目录用 `pytest`、Python 3.9 运行也通过） |
| Go fixture 上的行为测试 | 46/46 OK，0 个跳过（其中 6 个以前在禁止本地 socket 的环境里会被跳过） |
| 运行脚本测试 | 26/26 OK，在 macOS `/bin/bash` 3.2 和 bash 5.3 下都通过 |
| skill 产出评估 | 10/10 OK；接真实模型的那一项在设置 `THIRDPARTY_SKILL_EVAL_CMD` 之前按设计跳过 |
| 变异测试 | 22 个变异全部被杀死，每个都由针对该守卫编写的测试杀死；未修改的副本先跑通过 |

完整套件里唯一的跳过就是接真实模型的那一项。

`COVERAGE.md` 列出的已知缺口：

- gRPC：没有真实 gRPC 服务端的 fixture 来测运行时细节，也没有按每个 RPC 检查 host 或方法——gRPC 调用不经过 `vendorTransport`，所以 gRPC 写操作只靠测试调用的门禁函数拦截。
- 测试如果通过 `http.DefaultClient`，或者通过 `http.Get` 这类使用它的函数调用 vendor，就不会经过 `vendorTransport`。测试和运行脚本都发现不了这种情况，只有检查清单的 C3 能查出来。
- `allowed-tools` 是否匹配只按文本检查，还没有记录过一次实际的权限确认运行。
- 凭证替换只按 env 文件里 key 的名字匹配；名字看不出是 secret 的值，或者从外部 shell 导出的 secret，不会被替换。
- skill 产出的评分器只在手写的好、坏两份示例上验证过；只有设置 `THIRDPARTY_SKILL_EVAL_CMD` 时才会用真实模型运行。

### 9.4 如何看待上面的分数

- with/without-skill 对照没有在之后的任何版本上重新运行。第三节的通过率、第七节的分维度得分和加权总分描述的是 3 月的版本，不是现在的版本。后来的改动会让这三个场景里 with-skill 的结果变好还是变差，要重新运行才知道。
- 3.2 节的 A3 和 4.2 节把 `ENV=prod → t.Skip` 记为正确行为，这正是那个版本的要求。现在的 skill 要求 gate 打开后用 `t.Fatalf`，并且还按 host 白名单和账号白名单判断生产环境，所以重新运行之前，这条断言需要改写。
- 4.6 节说 SKILL.md 没有显式的 scope validation gate。现在的 SKILL.md 有一个带硬性停止的 `Scope Validation Gate`；git 里最早的版本（2026-03-13）就已经有了。
- 2.2 节说 with-skill 运行会读 4 个参考文件；现在有 5 个（新增了 `go-baseline.md`）。
- 第五节的文件大小和 token 成本，以及 5.3 节与姊妹 skill 的对比，描述的是 3 月的文件。现在的 `SKILL.md` 约 230 行，`go-baseline.md` 约 400 行，`vendor-examples.md` 现在是一个通用的 `<VENDOR>` 模板，而不是 5.4–5.5 节提到的 MCS/USS 模板。
