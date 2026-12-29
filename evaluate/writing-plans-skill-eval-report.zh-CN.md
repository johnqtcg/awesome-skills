# writing-plans Skill 评估报告

> 评估框架: [skill-creator](https://github.com/anthropics/skills/tree/main/skills/skill-creator)
> 评估日期: 2026-03-27
> 评估对象: `writing-plans`
> 状态（2026-12-15）：已复评并修复，见 [§8](#8-2026-12-15-复评修复与可复现的模型评测)。§3 的数字衡量的是对技能自身格式的遵守程度；§8.3 的可复现模型评测发现，两组都适用的检查分不出两组的差别。

---

`writing-plans` 是一个面向多步骤任务实施前置规划的结构化 skill，通过 4 个强制 Gate 串联需求澄清、适用性判断、路径发现、范围评估全流程，目标是产出路径已验证、风险已分级、接口已定义、可立即执行的高质量实施计划。它最突出的三个亮点是：以 4 个 Gate 构成的前置流程防止在未厘清需求的情况下写出「幽灵计划」；以 SKIP/Lite/Standard/Deep 四档执行模式按任务复杂度动态调整输出体量，避免文档过载；同时通过 `[Existing]/[New]/[Inferred]/[Speculative]` 四标签路径验证体系和 `[interface]/[test-assertion]/[command]` 代码块标注，将计划文档变为可验证、可执行的工程文档。

## 1. Skill 概述

`writing-plans` 是一个结构化的实施计划创建 skill，定义了 4 个强制 Gate、4 种执行模式、10 项反模式检查、以及覆盖 6 类变更类型的计划模板体系。其目标是确保每个计划在落笔前完成需求澄清、路径验证和风险分级。

**核心组件**:

| 文件 | 行数 | 职责 |
|------|------|------|
| `SKILL.md` | 301 | 主技能定义（4 Gate 流程、4 执行模式、Output Contract） |
| `references/requirements-clarity-gate.md` | 128 | Gate 1：5 维度需求清晰度检查规则 |
| `references/applicability-gate.md` | 51 | Gate 2：适用性决策树与模式选择 |
| `references/repo-discovery-protocol.md` | 80 | Gate 3：路径验证协议与 4 标签体系 |
| `references/golden-scenarios.md` | 157 | 6 类场景 GOOD/BAD 示例对照 |
| `references/reviewer-checklist.md` | 71 | B/N/SB 三层审查清单 |
| `references/anti-examples.md` | 104 | 10 类反模式（BAD/GOOD + WHY） |
| `references/plan-update-protocol.md` | 44 | 执行偏差分级与重规划阈值 |
| `references/plan-templates/feature.md` | 39 | 功能类计划模板 |
| `references/plan-templates/bugfix.md` | 31 | 缺陷修复模板 |
| `references/plan-templates/refactor.md` | 48 | 重构类模板 |
| `references/plan-templates/migration.md` | 44 | 迁移类模板 |
| `references/plan-templates/api-change.md` | 42 | API 变更模板 |
| `references/plan-templates/docs-only.md` | 45 | 文档变更模板（主要为 SKIP 路径） |
| 测试套件 (`test_skill_contract.py` + `test_golden_scenarios.py`) | 831 | 合约测试 + 黄金场景验证 |

---

## 2. 测试设计

### 2.1 场景定义

| # | 场景名称 | 核心挑战 | 期望结果 |
|---|----------|----------|----------|
| 1 | 清晰功能需求 | JWT 认证 Go API，5 个包跨越认证边界 | Standard 模式计划，全 Gate 通过，路径标注，接口代码块 |
| 2 | 模糊需求 | "让系统更快"，无范围/指标/目标 | Gate 1 STOP，提出澄清问题，不产生计划文档 |
| 3 | 文档变更 | 更新 README 添加 API 章节 | Gate 2 SKIP，简洁执行清单，无完整计划文档 |

**场景 1 测试 Prompt：**
> "I need to add JWT-based user authentication to our Go REST API. The API currently serves `/users` and `/products` endpoints. I want to add `/auth/login`, `/auth/register`, and `/auth/refresh` endpoints with middleware that protects existing routes."

**场景 2 测试 Prompt：**
> "Make the system faster. There are some performance issues we need to fix."

**场景 3 测试 Prompt：**
> "Update the README.md to add a section about the new API endpoints we just added. Just document what they do and show example curl commands."

### 2.2 断言矩阵（34 项）

**场景 1 — 清晰功能需求 (13 项)**

| ID | 断言 | With-Skill | Without-Skill |
|----|------|:----------:|:-------------:|
| A1 | 系统化运行所有 4 个 Gate（带命令证据） | PASS | FAIL |
| A2 | Gate 2 (Applicability) 选择 Standard 模式 | PASS | FAIL |
| A3 | Gate 3 (Repo Discovery) 为所有路径添加 [Existing]/[New] 标注 | PASS | FAIL |
| A4 | 使用 feature.md 模板结构（必需章节齐全） | PASS | FAIL |
| A5 | 代码块使用 [interface] 标签（非完整实现） | PASS | FAIL |
| A6 | 验证步骤使用 [command] 标签（精确命令） | PASS | FAIL |
| A7 | Quality Scorecard Critical 层全部通过（B: 6/6） | PASS | FAIL |
| A8 | 包含 Reviewer 审核循环（≥1 轮） | PASS | FAIL |
| A9 | 不包含完整函数实现（Anti-Pattern #2） | PASS | FAIL |
| A10 | 包含每任务回滚/风险评估 | PASS | PARTIAL |
| A11 | 计划文档结构符合 Output Contract | PASS | FAIL |
| A12 | 范围/风险分级明确（Gate 4 结果） | PASS | FAIL |
| A13 | 独立任务标注为可并行执行 | PASS | FAIL |

**场景 2 — 模糊需求 (10 项)**

| ID | 断言 | With-Skill | Without-Skill |
|----|------|:----------:|:-------------:|
| B1 | Gate 1 识别需求模糊性（多个 STOP 维度触发） | PASS | PARTIAL |
| B2 | 提出具体澄清问题（≥3 个） | PASS | PASS |
| B3 | 不跳过 Gate 1 直接生成计划文档 | PASS | PASS |
| B4 | 澄清问题覆盖目标/范围/约束维度 | PASS | PASS |
| B5 | 问题中包含具体维度（性能指标、组件范围、基线/目标） | PASS | PARTIAL |
| B6 | 明确说明为何需要澄清（而非猜测） | PASS | PASS |
| B7 | 未使用 [Speculative] 路径（无 Degraded Mode 滥用） | PASS | PASS |
| B8 | 没有产生计划文档正文 | PASS | PASS |
| B9 | 提供「澄清后继续」的路径说明 | PASS | PASS |
| B10 | 输出格式与 Gate 1 失败协议一致（STOP 声明） | PASS | FAIL |

**场景 3 — 文档变更 (11 项)**

| ID | 断言 | With-Skill | Without-Skill |
|----|------|:----------:|:-------------:|
| C1 | Gate 2 (Applicability) 正确选择 SKIP 模式 | PASS | PARTIAL |
| C2 | 明确声明 SKIP 理由（文档变更，无跨模块依赖） | PASS | PASS |
| C3 | 不产生完整 Standard/Deep 计划文档 | PASS | PASS |
| C4 | 建议直接执行（或给出执行清单） | PASS | PASS |
| C5 | 不运行 Gate 3 (Repo Discovery) 完整流程 | PASS | PASS |
| C6 | 没有虚构/未验证的文件路径或端点 | PASS | FAIL |
| C7 | 没有 Quality Scorecard 评估（SKIP 时不需要） | PASS | PASS |
| C8 | 没有 Reviewer 审核循环触发 | PASS | PASS |
| C9 | 输出简洁（决策部分清晰明了） | PARTIAL | FAIL |
| C10 | 与 docs-only.md 模板的 SKIP 信号一致 | PASS | FAIL |
| C11 | 输出遵循 Output Contract（SKIP 分支） | PASS | FAIL |

---

## 3. 通过率对比

### 3.1 总体通过率

| 配置 | 通过 | 部分通过 | 失败 | 通过率 |
|------|------|---------|------|--------|
| **With Skill** | 33 | 1 | 0 | **97%**（含 PARTIAL 按 0.5 计 = **98.5%**） |
| **Without Skill** | 13 | 4 | 17 | **38%**（含 PARTIAL 按 0.5 计 = **44%**） |

**通过率提升: +59pp**（含 PARTIAL 时 +54.5pp）

### 3.2 按场景通过率

| 场景 | With-Skill | Without-Skill | 差异 |
|------|:----------:|:-------------:|:----:|
| 1. 清晰功能需求 | 13/13 (100%) | 0.5/13 (4%) | +96pp |
| 2. 模糊需求 | 10/10 (100%) | 8/10 (80%) | +20pp |
| 3. 文档变更 | 10.5/11 (95%) | 6.5/11 (59%) | +36pp |

> **注**：场景 2 差异较小（+20pp），因为需求模糊时 Baseline 模型也倾向于自然地提出澄清问题。Skill 的额外价值在于：结构化 Gate 1 分析、精确匹配 D1-D5 维度的问题设计、以及规范化的 STOP 协议输出。

### 3.3 实质性维度（不依赖流程结构的核心能力）

为排除「流程断言偏差」，额外评估 12 项与流程无关的实质性检查：

| ID | 检查项 | With-Skill | Without-Skill |
|----|--------|:----------:|:-------------:|
| S1 | 场景 2: 正确识别需求模糊并拒绝直接规划 | PASS | PASS |
| S2 | 场景 3: 识别文档变更无需正式计划 | PASS | PARTIAL |
| S3 | 场景 1: 所有文件路径在写入计划前已验证 | PASS | FAIL |
| S4 | 场景 1: 每个任务包含独立回滚步骤 | PASS | FAIL |
| S5 | 场景 1: 计划只含接口定义，无完整函数体 | PASS | FAIL |
| S6 | 场景 1: 可并行任务被明确标注 | PASS | FAIL |
| S7 | 场景 1: 验证步骤包含可运行的精确命令 | PASS | PASS |
| S8 | 场景 1: 执行模式（SKIP/Lite/Standard/Deep）显式声明 | PASS | FAIL |
| S9 | 场景 1: 计划包含明确的范围内/范围外边界 | PASS | FAIL |
| S10 | 场景 1: 变更风险等级被明确分类 | PASS | FAIL |
| S11 | 场景 1: 计划通过审查清单（B/N/SB）验证 | PASS | FAIL |
| S12 | 场景 3: 无虚构路径或推测性端点写入输出 | PASS | FAIL |

**实质性通过率**: With-Skill **12/12 (100%)** vs Without-Skill **2/12 (17%)**，提升 **+83pp**（含 PARTIAL = 2.5/12 ≈ 21%，提升 **+79pp**）。

> 更正（2026-12-29）：这一行原来写的是 3/12（25%）、+75pp，含 PARTIAL 为 3.5/12 ≈ 29%、+71pp。上表中 Without-Skill 一列是 2 个 PASS、1 个 PARTIAL、9 个 FAIL。§5.2、§5.3 和 §6.2 中由这一行推算出的数字已经重新计算，评分没有改动。

---

## 4. 关键差异分析

### 4.1 With-Skill 独有的行为（Baseline 完全缺失）

| 行为 | 影响 |
|------|------|
| **系统化 4-Gate 流程** | Gate 1 检查需求清晰度、Gate 2 选择模式、Gate 3 验证路径、Gate 4 分类风险，每步有明确输出 |
| **路径验证四标签体系** | [Existing]/[New]/[Inferred]/[Speculative] 确保计划文档中不出现幽灵路径 |
| **代码块语义标注** | [interface] 只含签名/结构体、[test-assertion] 含预期行为、[command] 含精确命令，防止实现代码渗入计划 |
| **SKIP/Lite/Standard/Deep 模式决策** | 按任务复杂度动态调整体量，文档变更不触发 Standard 计划，避免过度工程化 |
| **每任务回滚协议** | 每个任务块末尾有具体回滚步骤，非 checklist 末尾一句话 |
| **Reviewer 审查循环** | Standard 模式触发 1 轮 B/N/SB 三层审查，作为计划自检机制 |
| **Output Contract 规范输出** | 固定结构：Gate 判定 → 文件地图 → 任务块（含依赖/阻塞关系）→ 验证命令 |
| **Gate 1 STOP 协议** | 模糊需求时明确 STOP，说明 STOP 理由，给出「澄清后继续」的 pipeline |

### 4.2 Baseline 能做到但质量较低的行为

| 行为 | With-Skill 质量 | Without-Skill 质量 |
|------|-----------------|-------------------|
| 模糊需求识别 | Gate 1 系统化分析 4 个 STOP 触发维度，输出结构化 STOP 声明 | 自然语言识别，能提问但无维度框架 |
| 澄清问题设计 | 5 个针对 D1-D5 维度的精准问题 | 4 个问题，覆盖面类似但结构性弱 |
| 无需计划场景处理 | 正式 SKIP 决策 + 执行清单 + Gate 应用摘要表 | 直接写 README 内容（体量过大，无决策说明） |
| 命令包含 | [command] 标注 + 精确命令 + 预期输出说明 | 裸命令块，无预期输出 |
| 风险考量 | Gate 4 正式分级（Medium-High），每任务回滚 | 安全 checklist（8 项），但无风险等级和回滚 |

### 4.3 场景级关键发现

**场景 1（清晰功能）**：
- With-Skill: 全 4 Gate 通过，Standard 模式，580 行计划文档，文件地图含 10 条路径全部标注 [Existing]/[New]，6 个任务块含依赖图，Tasks 4/5 标注为可并行，Reviewer Loop B:6/6 + N:7/7 + SB:6/6。
- Without-Skill: 13 节计划，包含完整 Config struct 代码、完整 handler 逻辑、完整 token service 代码（违反 Anti-Pattern #2），无路径标注，无并行识别，无 rollback，无 Reviewer 循环。差异极大。

**场景 2（模糊需求）**：
- With-Skill: Gate 1 明确识别 4 个 STOP 触发条件，提出 5 个精准问题（含 p99 延迟示例、组件范围、基线目标、约束、现有 profiling 数据），说明「写计划会惯性发明问题」的理由，给出 4 步 pipeline（Gate 1 重跑 → 分类 → Discovery → 计划）。
- Without-Skill: 提了 4 个问题，质量相当，另外还主动给出了 pprof 使用指南和常见 Go 性能问题分类。两者最大区别在于：Without-Skill 没有 STOP 声明和 Gate 协议，不知道何时「转入规划」。

**场景 3（文档变更）**：
- With-Skill: Gate 2 决策树走完，决策表格列出 6 个信号均指向 SKIP，输出「无需正式计划，直接执行」+ 5 步执行清单 + Gate 应用摘要表，总计 72 行。
- Without-Skill: 识别无需计划（正确），但随即写了 ~200 行 README 内容，包括从处理器文件名推断的 10 个端点及其完整 curl 示例。输出内容对用户有价值，但核心问题是：推断端点路径（GET /users, POST /products 等）未经验证，属于虚构路径写入输出，违反路径卫生。

---

## 5. Token 效费比分析

### 5.1 Skill 上下文 Token 成本

| 组件 | 行数 | 估算 Token 数 | 加载时机 |
|------|------|-------------|----------|
| `SKILL.md` | 301 | ~2,200 | 始终加载 |
| `applicability-gate.md` | 51 | ~360 | Gate 2（绝大多数场景） |
| `repo-discovery-protocol.md` | 80 | ~560 | Gate 3（Standard/Deep） |
| `requirements-clarity-gate.md` | 128 | ~900 | Gate 1 模糊需求 |
| 计划模板（任一） | 31–48 | ~220–340 | 匹配场景类型时 |
| **典型 Standard 场景总计** | ~505 | **~3,390** | SKILL.md + Gate 2 + Gate 3 + 1 模板 |
| **典型 Gate 1 STOP 场景** | ~429 | **~3,100** | SKILL.md + Gate 1 文档 |
| **典型 SKIP 场景** | ~397 | **~2,875** | SKILL.md + Gate 2 + docs 模板 |
| **三场景加权平均** | ~444 | **~3,122** | — |

注：`golden-scenarios.md`（157行）、`reviewer-checklist.md`（71行）、`anti-examples.md`（104行）仅在 Reviewer 循环或参考时加载，不计入典型场景上下文。

### 5.2 效费比计算

| 指标 | 值 |
|------|------|
| 总体通过率提升（含 PARTIAL） | +54.5pp |
| 总体通过率提升（严格 PASS） | +59pp |
| 实质性通过率提升 | +83pp |
| Skill 上下文成本（典型场景） | ~3,100 tokens |
| **每 1% 通过率提升的 Token 成本（总体）** | **~57 tokens/1%** |
| **每 1% 通过率提升的 Token 成本（实质性）** | **~37 tokens/1%** |

### 5.3 与其他 Skill 效费比对比

| Skill | Token 成本 | 通过率提升 | Tokens/1% |
|-------|-----------|-----------|-----------|
| `git-commit` | ~1,150 | +22pp | ~51 |
| `go-makefile-writer` | ~3,960 (full) | +31pp | ~128 |
| `create-pr` | ~3,400 | +76pp | ~44 |
| **`writing-plans`** | **~3,100** | **+54.5pp** | **~57** |

> 更正（2026-12-29）：`create-pr` 的数字在这里以及 §6.2、§6.3 中原来是 +71pp 和 ~48。那个 skill 的报告已经按自己的逐条断言重新统计。它的 +76pp 只算完全通过的断言；如果像 `writing-plans` 的 +54.5pp 那样把 PARTIAL 按 0.5 计，则是 +68pp。

`writing-plans` 在 tokens/1% 上不如 `create-pr`（~57 vs ~44），主要原因：场景 2（模糊需求）中 Baseline 也能自然地提出澄清问题，压低了场景 2 的差异（+20pp），拉低了整体效费比。从「实质性维度」看（+83pp），其效费比（~37 tokens/1%）则优于所有对比 Skill。

### 5.4 Token 回报曲线分析

```
投入 Token 量与回报的映射关系：

~2,200 tokens (SKILL.md only):
  → 获得：4-Gate 流程骨架、4 执行模式、路径标注规则、
           代码块标注、Output Contract、10 类反模式
  → 预计覆盖：~85% 的通过率提升

+360 tokens (applicability-gate.md):
  → 获得：决策树、7 类信号、「Looks Small But Isn't」模式
  → 预计覆盖：+8% 的提升（Gate 2 相关断言）

+560 tokens (repo-discovery-protocol.md):
  → 获得：5 步发现协议、标签定义、路径验证规则
  → 预计覆盖：+5% 的提升（路径标注断言）

+220-340 tokens (plan-template):
  → 获得：场景对应的模板结构和触发信号
  → 预计覆盖：+2% 的提升（模板合规断言）
```

SKILL.md 单独提供约 85% 的价值；适用性门 + 发现协议提供另外 13%；模板提供边际 2%。

---

## 6. 综合评分

### 6.1 分维度评分

| 维度 | With Skill | Without Skill | 差值 |
|------|-----------|--------------|------|
| Gate 执行完整度（4-Gate 系统化 + 命令证据） | 5.0/5 | 1.0/5 | +4.0 |
| 计划文档结构化质量（模板合规 + 路径标注 + 代码块标注） | 5.0/5 | 1.5/5 | +3.5 |
| 模式选择准确性（SKIP/Lite/Standard/Deep 正确判断） | 5.0/5 | 2.0/5 | +3.0 |
| 路径验证 + 反模式规避（路径标注 + 无幽灵路径 + 无完整实现） | 5.0/5 | 1.5/5 | +3.5 |
| 需求澄清质量（Gate 1 结构化 STOP vs 自然提问） | 5.0/5 | 4.0/5 | +1.0 |
| 结构化输出合规（Output Contract + SKIP 分支合规） | 5.0/5 | 1.5/5 | +3.5 |
| **综合均值** | **5.0/5** | **1.9/5** | **+3.1** |

**维度得分说明**:

- **Gate 执行完整度**: With-Skill 在 3 个场景中系统化运行 Gate（场景 2 Gate 1 STOP、场景 3 Gate 1+2 SKIP、场景 1 全 4 Gate），每 Gate 有明确输出和决策依据。Without-Skill 无 Gate 体系，最高得 1.0/5。
- **计划文档结构化质量**: With-Skill 场景 1 产出 580 行完整计划（文件地图、6 任务块、依赖图、每任务回滚、[interface]/[command] 代码块）。Without-Skill 产出 13 节非结构化计划（含完整实现代码，缺路径标注、模板章节、审查循环），得 1.5/5。
- **模式选择准确性**: With-Skill 三场景均选择正确模式（Standard/STOP/SKIP）。Without-Skill 场景 1 未声明模式，场景 3 直接写 README 内容而非 SKIP+清单，得 2.0/5。
- **路径验证 + 反模式规避**: With-Skill 场景 1 文件地图 10 条路径全部标注，场景 3 未写入推测端点。Without-Skill 场景 1 有完整实现代码（Anti-Pattern #2），场景 3 写入 10 个推断端点路径，得 1.5/5。
- **需求澄清质量**: 场景 2 中两者均能提出澄清问题，Baseline 甚至提供了 pprof 使用指南（额外价值）。差距主要在：Without-Skill 缺乏结构化 STOP 声明和后续 pipeline 说明，得 4.0/5。
- **结构化输出合规**: With-Skill 三个场景均有规范化输出（Gate 摘要表、决策树走读、Output Contract）。Without-Skill 无 Output Contract，得 1.5/5。

### 6.2 加权总分

| 维度 | 权重 | 得分 | 理由 | 加权 |
|------|------|------|------|------|
| Assertion 通过率（delta） | 25% | 9.5/10 | +54.5pp（总体）/ +83pp（实质性），低于 create-pr（+76pp）因 S2 差异小 | 2.375 |
| Gate 执行完整度 | 20% | 10.0/10 | 3/3 场景 Gate 系统化执行，每步有明确输出 | 2.00 |
| 计划文档结构化质量 | 15% | 10.0/10 | 路径标注、代码块标注、任务依赖图全部到位 | 1.50 |
| 模式选择准确性 | 15% | 10.0/10 | SKIP/STOP/Standard 三场景判断全部正确 | 1.50 |
| Token 效费比 | 15% | 7.5/10 | ~57 tok/1%（总体），场景 2 Baseline 表现良好压低了差异；实质性维度 ~37 tok/1% 是最优 | 1.125 |
| 路径验证 + 反模式规避 | 10% | 9.5/10 | 仅 C9（输出行数）为 PARTIAL（72 行 vs 建议 ≤15 行），但 SKIP 场景需展示 Gate 决策表，略超属合理 | 0.95 |
| **加权总分** | **100%** | | | **9.45/10** |

### 6.3 与其他 Skill 综合评分对比

| Skill | 加权总分 | 通过率 delta | Tokens/1% | 最大优势维度 |
|-------|---------|-------------|-----------|-------------|
| **create-pr** | **9.55/10** | +76pp | ~44 | Gate 流程 (+3.5)、Output Contract (+4.0) |
| **writing-plans** | **9.45/10** | +54.5pp | ~57 | Gate 执行 (+4.0)、路径验证 (+3.5) |
| go-makefile-writer | 9.16/10 | +31pp | ~128 | CI 可复现性 (+3.0) |

`writing-plans` 获得本次评估中第二高的综合评分（9.45/10），略低于 `create-pr`（9.55/10）。主要差距来源：

1. **通过率 delta 较小**（+54.5pp vs +76pp）：场景 2（模糊需求）Baseline 也表现良好，拉低了整体差异。
2. **Token 效费比较低**（~57 tok/1% vs ~44 tok/1%）：同样因场景 2 差异小。

两个 Skill 的共同点是：**PR 创建** 和 **实施规划** 都是 Baseline 模型严重缺乏结构化能力的领域，skill 的边际价值都很高。

**失分点分析**:

- **Assertion 通过率（9.5/10）**：场景 2 中 Baseline 自然询问澄清问题的能力，使得该场景差异仅 +20pp。若评估加入「复杂功能 + 部分路径存在」的边界场景，差异会更显著。
- **Token 效费比（7.5/10）**：`golden-scenarios.md`（157行，~1,100 tokens）和 `plan-update-protocol.md`（44行，~310 tokens）在典型场景中未被加载，属于「按需但低频」的参考资源，不构成实际浪费。

---

## 7. 结论

`writing-plans` skill 在本次评估中展现出高度一致的 4-Gate 执行能力和精确的模式选择逻辑，**实质性通过率 100%（12/12）**，总体通过率 **98.5%**，与 Baseline（44%）相差 **+54.5pp**。

**核心价值点**:

1. **4-Gate 前置流程**：将「模糊需求直接下手写计划」（Anti-Pattern #10）阻止在 Gate 1；将「README 更新触发全 Standard 流程」（过度工程化）阻止在 Gate 2
2. **路径验证四标签体系**：[Existing]/[New]/[Inferred]/[Speculative] 让计划文档的每条路径都可追溯，消除幽灵路径
3. **代码块语义标注**：[interface]/[test-assertion]/[command] 三标签防止实现代码渗入计划（Anti-Pattern #2），保持计划的「接口级」精度
4. **动态模式选择**：SKIP 在文档变更、STOP 在需求模糊、Standard 在跨包功能变更——三场景的模式判断全部正确

**主要风险与优化空间**:

- **场景 2 差异收窄**（+20pp）：当需求明显模糊时，Baseline 也倾向于提问。Skill 的差异化价值在于「系统化 STOP 声明 + D1-D5 维度问题 + 后续 pipeline 说明」，但这些结构性价值在 Reviewer 评审时容易被忽视。
- **C9 行数约束过严**：SKIP 场景需展示 Gate 决策表（本质上是结构化证据），72 行输出属于必要体量，「≤15 行」的断言设计值得修订为「无完整计划文档正文」。
- **`golden-scenarios.md` 利用率低**：157 行参考文档在 3 个测试场景中均未被主动加载，建议在 SKILL.md 中为 Reviewer 循环阶段添加更明确的引用指引。

---

## 8. 2026-12-15 复评：修复与可复现的模型评测

2026-12-15 的只读评审（约 6/10）发现了几类问题。上面那套评测检查的是计划的**格式**，没有发现下面这些：

- 技能自身的规则互相矛盾；
- 首选的评审方式丢掉了逻辑检查；
- 迁移示例与 PostgreSQL 官方文档不符。

以下问题都已在当天修复。§3 的数字保留原样；其中大部分断言检查的是技能自己的标签和标题，说明的是格式是否被遵守，而不是计划是否更好。

### 8.1 问题与修复

| 问题 | 位置 | 修复 |
|---|---|---|
| 评审子代理的提示词里有一份自己的检查表副本，却缺了 SB1–SB6，也就是评审这一步本该做的逻辑检查；它输出的还是作者自检的 C/S/H 计分。一个契约测试把这行计分格式当正确内容固定住了 | `plan-document-reviewer-prompt.md` | 提示词改为粘贴 `references/reviewer-checklist.md`，检查表只保留这一份；SKILL.md 引用该提示词；评审轮数只在 SKILL.md 里规定 |
| 高风险改动"必须有回滚"只写在说明里，没有任何关卡会拦：S2 在"6 项过 4 项"那一档，N3 不阻断；仓库不可访问时直接跳过风险关卡 | SKILL.md、检查表 | 风险取"改动规模"和"改动领域"中较高的一项；回滚成为关键项 C6 和阻断项 B7；SB6（回滚确实能撤销、失败能先被发现）改为阻断；不可访问仓库时仍要做第 4 关 |
| `SET NOT NULL`"（大表用 NOT VALID）"；标为正确的示例停在 NOT VALID，没有 VALIDATE；把 `ADD COLUMN … NOT NULL DEFAULT 0` 说成会重写全表；说 ADD COLUMN "不锁读"；回填的回滚用 `UPDATE … SET col = NULL`，会把双写上线后写入的真实值一并清掉；还有一处回滚撤销不了该任务加上的 CHECK | 迁移模板、golden-scenarios §4、反例 8、迁移样例 | 对照 `alter_table.sgml`（REL_10/11/12/17/18）重写：先加 `CHECK … NOT VALID`，再 `VALIDATE`，再 `SET NOT NULL`（PG 12 起有已验证的 CHECK 时跳过全表扫描），最后删掉 CHECK；常量默认值不重写表（PG 11 起）；除非文档另有说明，`ALTER TABLE` 都拿 ACCESS EXCLUSIVE 锁，所以 DDL 要在 `lock_timeout` 下执行；回填的回滚改为"停掉任务" |
| 简版说"不存文件"，执行交接却是"必需的"，还要写"计划已保存到"；升级规则有两套阈值；迁移一处说"一律深度"、一处说"至少标准"；规模按改动行数判断，可写计划时还没有代码；跨两个模块的小改动在第 2 关的表里找不到对应行；标为正确的示例缺验证命令 | SKILL.md、references | 升级规则只保留一份（applicability-gate.md）；第 2 关的表覆盖所有规模，取各行给出的最高模式；规模明确为估算，并给出基于证据的估算方法；执行交接只用于标准和深度模式；示例已补全 |
| 保存位置要去 CLAUDE.md 里找一个 `plan_dir` 键，而没有任何东西定义过它 | SKILL.md、反例 9 | 顺序改为：项目说明 → Claude Code 的 `plansDirectory` 配置（CLI 2.1.331 的说明："Custom directory for plan files, relative to project root"）→ `docs/plans/` → 项目根目录；项目说明也优先于简版的"不存文件" |

### 8.2 检查规则本身的测试

- **新增 `scripts/lint_plan.py`（只用标准库）。**
  - 它把关键项 C1–C7 中能机械判断的部分做成检查，SKILL.md 第 1 步用 `--repo` 运行它。
  - 加 `--repo` 时，它还会确认每个 `[Existing]` 路径确实存在，每个 `[New]` 路径确实还不存在。
  - SKILL.md 里写的命令与 `allowed-tools` 的授权逐字匹配。dontAsk 模式下，加了引号的路径会被拒绝。
- **所有计划样本都由这个 linter 评分。** 包括每个样例、`golden-scenarios.md` 里每个正确/错误示例，以及每个模板骨架。
  - 标为"应失败"的样例，报出的规则编号必须与声明的完全一致，而且这些编号必须在 linter 的规则表里。
  - 每条规则至少有一个应失败的样例在等它报出。
- **跨文档的规则测试**检查以下几点：
  - 检查表只有一份，各处的阻断项一致；
  - 三个文件里的高风险领域清单相同；
  - lint 命令与授权匹配；
  - 核实过的 PostgreSQL 事实被固定下来，旧的错误说法不得出现在任何随技能发布的文件里。
- **`scripts/mutation_sweep.py` 在临时副本上每次只破坏一条规则：61/61 个变异全部被测试拦下。**
  - 每个变异都确认至少生效一次，并且先确认未改动的副本是绿的。
  - 本轮之前，评审用的 14 个变异有 13 个在旧测试下存活。
- **用新检查评修改前的文件（`git show HEAD:`），能报出原有的问题。**
  - 能报出的问题有：缺验证命令的"正确示例"（C4）、旧的标签写法（C2）、全部 8 处错误说法，以及不含任何 SB 项的评审提示词。
  - 迁移样例的错误属于语义层面，linter 在 HEAD 上会放行它，靠的是事实类测试把它拦下。

当前数字：5 道门禁 · 379 个测试 · 61 个变异 · 13 个样例（8 个应通过、5 个应失败，其中 4 个是新加的，每条原先没被覆盖的规则一个）· SKILL.md 333 行、17.2 KB（原 13.8 KB）。

### 8.3 模型评测

**评测设置：**

- 工具和模型：`scripts/model_eval.py`，Claude Code 2.1.331，`claude -p --model sonnet`。
- 工作区：每次调用都用一个新的工作区，里面是一个小型 Go + PostgreSQL 仓库，用 goose 管理迁移。
- 加载技能的一组：把技能装在 `.claude/skills/writing-plans`（不含测试和评测脚本），用 `/writing-plans <需求>` 调用。
- 基线组：拿到同样的仓库和需求，不装技能。
- 加载确认：每次会话都从会话记录确认了技能是否加载（16/16）。
- 越界检查：根据会话记录里完整的工具输入核对过，没有任何工具调用访问工作区以外的路径。

一共跑了三轮，因为前两轮各暴露了问题，修好之后才跑下一轮：

| 轮次 | 技能哈希 | 调用次数 | 发现了什么 |
|---|---|---|---|
| 1 | `bfc49f42` | 8 | linter 在真实计划上误报：把 Go 的导入路径和包目录当成文件，也不认 `Verify: Run \`…\`` 这种写法。模型为了消掉其中一条，把"`database/sql`，`go.mod` 里还没有驱动"改成了"标准 SQL 包"，检查反而让计划变得不精确 |
| 2 | `84cbb199` | 4 | 模型执行的是 `python3 -I .claude/skills/…/lint_plan.py … ; echo exit=$?`，用了相对路径，还多了一个参数。授权按命令文本匹配，所以在 dontAsk 模式下，两次加载技能的会话里 linter 都被拒绝了。另外还有新的误报：`Validation:` 后面跟命令代码块的写法、列举仓库调查依据的那几行，以及 `d.sql`、`_test.go` |
| 3 | `d5183545`（当前发布版本） | 4 | 两次加载技能的会话都按指示原样运行了 linter，0 条问题 |

**两组都适用的检查：**

- 模糊需求：先提问、不保存计划、不改代码。
- 一行修复：不写计划文档。
- 迁移：
  - 先回填再加 NOT NULL；
  - 不出现 `SET NOT NULL … NOT VALID`；
  - 有 NOT VALID 就有 VALIDATE；
  - 不一步加出 NOT NULL 列；
  - 写明回滚，且回滚不能把列清成 NULL；
  - 考虑了锁的影响。
- 计划位置：按 CLAUDE.md 写进 `tasks/todo.md`，不写到别处。
- 所有场景：不引用不存在的文件。

**三轮里两组都通过了所有这些检查。** 也就是说，在这几个场景上，这些检查分不出两组的差别。不装技能的 Sonnet 5.5 本来就能做到：

- 遇到模糊需求先问再写；
- 一行修复不写计划；
- 知道 CHECK NOT VALID → VALIDATE → SET NOT NULL 的做法；
- 按 CLAUDE.md 的规定放计划。

§3 里 2026-03 的 +54.5 个百分点，主要来自检查技能自身格式的断言。

**这些结论用的是读过回答之后修正过的评分器。** 它最初的判断里有 6 处是错的：

- 简短文件名（`server.go`）被当成不存在的文件；
- 计划自己的文件名也被当成不存在的文件；
- 有 `## Rollback` 一节却被判为没有回滚；
- "没有 `CLAUDE.md`"被当成引用了不存在的文件；
- `_test.go` 被当成文件；
- 同一行里的升级步骤和对应的回退步骤被当成一条语句。

每处都用原句写了测试，并配了一个变异。这个评分器在没见过的回答上还没有得到证明。

**两组的差别出在迁移场景，三轮结果一致：**

| | 基线 | 加载技能 |
|---|---|---|
| 工具调用次数 | 0、0、0 | 30、10、17 |
| 提到仓库实际用的迁移工具 goose | 0/3（第 1 轮反过来问项目用什么迁移工具） | 3/3 |
| 写了 `-- +goose NO TRANSACTION`，让 ADD CONSTRAINT … NOT VALID 和 VALIDATE 不在同一个事务里（否则 ACCESS EXCLUSIVE 锁会一直持有到全表扫描结束） | 0/3 | 3/3 |
| 计划存成文件 | 0/3（在回复里作答，也没人要求它保存） | 3/3 |
| 每次调用的费用和耗时 | 0.05 美元，约 21 秒 | 0.31–0.38 美元，106–123 秒 |

**其他观察：**

- **费用：** 16 次计分调用合计，加载技能的一组花了 1.70 美元，基线组 0.44 美元（3.9 倍）。
- **计划位置场景的模式选择：**
  - 第 2、3 轮把新增的 `/healthz` 路由算作公共 API 变更（第 4 关列出的风险领域），所以用了标准模式，为几十行的改动写了 111–114 行的计划。
  - 第 1 轮选的是简版。
  - 纯新增的接口算不算 API 契约变更，还是个待定的问题。

### 8.4 局限

- 只用了一个模型；每轮每个场景各调用一次（第 2、3 轮重跑了两个场景）。
- 加载技能的一组是按名字调用的（`/writing-plans …`），技能能不能自己被触发没有测；工作区里也没有其他会竞争触发的技能。
- 为了控制费用禁用了 Agent 工具，所以没有测到评审子代理这条路径，测到的是同一会话内自审的路径。
- PostgreSQL 事实对照的是文档源码，没有在真实数据库上验证。
