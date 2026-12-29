# awesome-skills

> 面向工程化落地的 **Claude Code Skill** 体系——设计说明 · 量化评估 · 黄金测试 · 完整工作流集成

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Stars](https://img.shields.io/github/stars/johnqtcg/awesome-skills?style=social)](https://github.com/johnqtcg/awesome-skills)
[![English](https://img.shields.io/badge/Docs-English-blue)](README.md)

一个围绕高质量 **Claude Code Skill** 方法论、设计说明、评审、验证与工作流落地构建的开源项目。

- **53** 个可安装 Claude Code Skill：覆盖 Go、测试、安全、CI/CD、数据库、缓存、基础设施、调研、文档、规划，以及多智能体评审 / 分析
- 其中 **16** 个为多智能体组件：9 件套的 Go 评审系统（`go-review-lead` + 8 个纵向评审）和 7 件套的美股分析系统（`stock-analysis-lead` + 6 个纵向评审）
- **24** 个 skill 配有成对的设计说明（中英双语）→ **48** 份文档；**14** 个具备完整五层交付（rationale + skill + evaluation + 真实产出示例）
- **64** 份量化评审报告（中英双语），含可追溯指标
- **519** 个 golden JSON 场景 + **195** 个 Python 测试文件，确定性回归保障
- 测试 skills：`unit-test` · `tdd-workflow` · `api-integration-test` · `e2e-test` · `fuzzing-test`
- 交付管线：`go-makefile-writer` → `git-commit` → `create-pr` → `go-ci-workflow` → `go-code-reviewer` → `security-review`

<a id="cn-quickstart"></a>
## 快速开始

### 方式一 — 通过 skills CLI 安装（推荐）

支持 Claude Code、Cursor、GitHub Copilot 等 15+ 主流 AI 编程助手：

```bash
# 安装单个 skill（全局）
npx skills add johnqtcg/awesome-skills --skill <skill-名称> -g

# 安装多个 skill
npx skills add johnqtcg/awesome-skills --skill go-review-lead systematic-debugging unit-test -g

# 一键安装全部 53 个 skill
npx skills add johnqtcg/awesome-skills --all -g
```

交互式搜索和发现 skill：

```bash
npx skills find
```

安装范围说明：

- 仓库总计提供 **53** 个可安装 skill。
- 其中 **24** 个配有成对的设计说明 + 量化评审报告；这 24 个里有 **14** 个还附带真实产出示例（完整五层交付：rationale + skill + evaluation + output example）。
- 另有 **16** 个为多智能体编排组件——9 件套的 Go 评审系统（`go-review-lead` + 8 个纵向评审）和 7 件套的美股分析系统（`stock-analysis-lead` + 6 个纵向评审）；它们可安装、可回归测试。

### 方式二 — 手动安装

1. 浏览下方 [skill 列表](#cn-skills)，找到适合你工作场景的 skill
2. 将 `skills/<名称>` 目录复制到你的项目中：
   - 项目级（仅当前项目）：`.claude/skills/<名称>`
   - 个人级（所有项目）：`~/.claude/skills/<名称>`
3. 在 Claude Code 中，当任务匹配时 skill 会自动激活

了解 skill 设计方法论：

- 中文：[bestpractice/README.zh-CN.md](bestpractice/README.zh-CN.md)
- English：[bestpractice/README.md](bestpractice/README.md)

了解某个具体 skill 为什么这样设计：

- 中文：[rationale/index.zh-CN.md](rationale/index.zh-CN.md)
- English：[rationale/index.md](rationale/index.md)

<a id="cn-overview"></a>
## 项目概览

文档入口包括：

- 方法论：[`bestpractice/README.zh-CN.md`](bestpractice/README.zh-CN.md)
- skill 级设计说明：[`rationale/index.zh-CN.md`](rationale/index.zh-CN.md)

这个项目的核心目标不是“展示 prompt 怎么写”，而是回答四个更难的问题：

1. 高质量 skill 到底应该如何设计？
2. 这些设计原则落实到某个具体 skill 上时，会怎样体现为它的结构、门禁与取舍？
3. 写出来之后如何证明它真的有效？
4. 如何把它融入日常开发与团队工作流，而不是停留在演示层？

<a id="cn-highlights"></a>
## 项目亮点

### 1. 五层可追溯架构

项目最有辨识度的地方，是把内容组织成了一条完整且可追溯的链路：

`bestpractice/` → `rationale/` → `skills/` → `evaluate/` → `outputexample/`

这五层组成了一条可验证的知识链：

- 方法论定义 skill 应该如何设计
- 设计说明解释这些原则是如何在某个具体 skill 里贯彻的
- skill 示例展示最终可执行产物的样子
- 评审报告验证 skill 到底好不好
- 输出样例证明 skill 在真实任务里能产出什么

### 2. rationale - 理清 skill 设计思路

每个 skill 都配有设计说明文档，例如 [`rationale/google-search/design.md`](rationale/google-search/design.md) 和 [`rationale/google-search/design.zh-CN.md`](rationale/google-search/design.zh-CN.md)。这些文档主要用来说明：

- 这个 skill 具体要解决什么问题
- 为什么它的流程、门禁、结构和输出格式会这样设计
- 常见替代方案为什么不够理想
- 这个设计最值得关注的亮点是什么

这让项目不只是提供一组可直接使用的示例，也提供了一套可以被研究、质疑和复用的设计逻辑。

### 3. 通用方法论驱动 skill 设计

项目最有价值的资产，是 [`bestpractice/`](bestpractice/README.zh-CN.md) 和 [`rationale/`](rationale/index.zh-CN.md)，而不只是 [`skills/`](skills/index.md) 里有多少个 skill。这里总结出的设计模式是可迁移的通用方法论，例如：

- 强制门禁
- 反例教学
- 诚实降级
- 渐进式披露
- 输出契约
- 量化评估

这些模式不依赖某种特定语言或平台。掌握它们的人，可以把同样的方法迁移到别的语言、别的工作流、别的 agent 系统里。也正因为如此，项目是在“教你如何构建专业 skill”，而不是只给一组现成模板。

### 4. 提供可量化的评估框架

[`bestpractice/评估篇.md`](bestpractice/评估篇.md) 把“skill 好不好”拆成三个可量化维度：

- 触发准确率
- 真实任务表现
- Token 成本效益比

这套框架的价值，在 [`evaluate/`](evaluate/index.md) 里的正式评审报告中可以直接看到。例如：

- `go-code-reviewer`：微妙场景信噪比提升 +36 个百分点，开发者时间 ROI 达 347x
- `unit-test`：Assertion 通过率提升 +38.2 个百分点
- `google-search`：Assertion 通过率提升 +74.1 个百分点（按 skill 自身定义的输出契约评分）；2026-12-23 两组使用同一模型重测（72 次调用）：1 胜、0 负、37 组无差异，单次调用成本约为 2.8 倍

这比“这些 skill 看起来很好用”强得多，因为它给出了可追溯的数字、评估过程和迭代依据。

### 5. 适合工程化维护的回归测试体系

这个项目没有把“让一个 LLM 去评价另一个 LLM”当成主要守护手段，而是优先采用确定性验证：

- `519` 个 golden JSON 场景
- `195` 个 Python 测试文件
- 合约测试守护门禁、输出契约和结构规则
- 黄金场景测试守护真实任务覆盖

这些测试快、可版本化、可 diff、可复跑。这个设计决策本身就体现了很强的工程判断力：关键质量约束应该尽量落到确定性脚本里，而不是只停留在自然语言描述中。

### 6. skill 可以编织成完整的工程化质量流水线

项目里的后端相关 skill 不是互相孤立的，它们可以首尾衔接成一条完整质量管线：

`go-makefile-writer` → `git-commit` → `create-pr` → `go-ci-workflow` → `go-code-reviewer` → `security-review`

而且项目里有对应的评审报告、工作流示例和输出产物，证明这不是纸面上的“概念链路”，而是可以在真实工程实践中被复用和验证的工作体系。

### 7. "隐性→显性→可执行" 知识论

这个项目真正有长期价值的地方，还不只是 skill 文件本身，而是它表达了一种更强的知识演化路径：

- 大脑中的隐性经验
- 文档中的显性规则
- skill / script / test 中可执行、可约束的能力

这条路径把原本不稳定、不可传承的个人经验，转化成了团队可共享、可检查、可持续演进的工程资产。

<a id="cn-project-structure"></a>
## 项目结构

```text
.
├── bestpractice/        # Skill 最佳实践文档，中英双语
├── rationale/           # 每个 skill 的设计说明，中英双语
├── skills/              # 按最佳实践编写的高质量 skill 示例
├── evaluate/            # skill 评审报告，中英双语
├── outputexample/       # 真实输出样例
├── README.md            # README文档
├── README.zh-CN.md
└── LICENSE
```

五个核心目录的职责如下：

| 路径 | 作用 |
| --- | --- |
| [bestpractice/](bestpractice/README.zh-CN.md) | 介绍如何写高质量 skill，如何评估 skill，以及如何把 skill 融入工作流 |
| [rationale/](rationale/index.zh-CN.md) | 结合具体 skill 解释其设计过程、设计逻辑、权衡取舍，以及它到底在解决什么问题 |
| [skills/](skills/index.md) | 经过方法论约束后的高质量 skill 示例 |
| [evaluate/](evaluate/index.md) | 对 skill 的正式评审报告，解释优点、缺点与改进点 |
| [outputexample/](outputexample/index.md) | skill 在真实任务中的实际输出，如 PDF、测试代码、Makefile、CI 配置、截图等 |

<a id="cn-reading-path"></a>
## 推荐阅读路径

如果你第一次进入项目，推荐按这个顺序阅读：

1. 从 [`bestpractice/README.zh-CN.md`](bestpractice/README.zh-CN.md) 建立整体认知
2. 阅读某个 skill 的设计说明，例如 [`rationale/google-search/design.zh-CN.md`](rationale/google-search/design.zh-CN.md)
3. 再进入这个 skill 本身，例如 [`skills/google-search/SKILL.md`](skills/google-search/SKILL.md)
4. 对照它的评审报告，例如 [`evaluate/google-search-skill-eval-report.zh-CN.md`](evaluate/google-search-skill-eval-report.zh-CN.md)
5. 再看它的真实输出，例如 [`outputexample/google-search/中国制造2025目标完成度研究.pdf`](outputexample/google-search/中国制造2025目标完成度研究.pdf)

如果你偏向英文阅读，可以从 [`bestpractice/README.md`](bestpractice/README.md) 开始。

<a id="cn-bestpractice"></a>
## 文档体系

[`bestpractice/`](bestpractice/README.zh-CN.md) 是整个项目的方法论入口：

- [`基础篇.md`](bestpractice/基础篇.md)
- [`进阶篇.md`](bestpractice/进阶篇.md)
- [`评估篇.md`](bestpractice/评估篇.md)
- [`迭代篇.md`](bestpractice/迭代篇.md)
- [`集成篇.md`](bestpractice/集成篇.md)
- [`架构篇.md`](bestpractice/架构篇.md)

这些文档主要回答：

- 为什么 skill 会成为 AI 编程助手中的关键抽象
- 高质量 skill 应该遵循什么设计模式
- 如何用量化方法评估 skill 的真实价值
- 当 skill 在实践中暴露问题时，如何系统化迭代改进
- 如何把 skill 融入开发流程，而不是停留在单次对话里
- 当单 Skill 出现注意力稀释时，如何用 Multi-Agent 架构扩展能力边界

<a id="cn-rationale"></a>
## skill 设计说明

[`rationale/`](rationale/index.zh-CN.md) 汇总了每个 skill 的设计说明，把 [`bestpractice/`](bestpractice/README.zh-CN.md) 里的通用原则和 [`skills/`](skills/index.md) 里的具体实现串联了起来。

每份设计说明都会围绕一个 skill，重点讲清楚：

- 这个 skill 具体要解决什么问题
- 为什么它的门禁、结构、参考资料和输出格式会这样设计
- 常见替代方案为什么不够理想
- 这个设计最值得关注的亮点是什么

代表性示例：

- [`rationale/google-search/design.zh-CN.md`](rationale/google-search/design.zh-CN.md)
- [`rationale/update-doc/design.zh-CN.md`](rationale/update-doc/design.zh-CN.md)
- [`rationale/go-code-reviewer/design.zh-CN.md`](rationale/go-code-reviewer/design.zh-CN.md)

<a id="cn-skills"></a>
## skill 示例

当前项目收录的高质量 skill 都位于 [`skills/`](skills/index.md) 下，并以各自目录中的 `SKILL.md` 作为主入口。若想理解某个 skill 为什么这样设计，可以对照阅读 `rationale/<name>/` 下的设计说明。它们不是一组互相孤立的能力，而是可以按工作场景组织成若干类；其中，后端开发相关 skill 可以互相配合，形成一条完整的质量管线。

### 后端开发：完整质量管线

后端相关 skill 的价值，不只是“每个 skill 单独能干活”，而是它们能首尾衔接，构成从编码到合并的工程化闭环：

```text
编码
  ↓
编写 / 修复测试
  （unit-test · tdd-workflow · api-integration-test · e2e-test · fuzzing-test）
  ↓
make fmt / make lint（本地质量检查，go-makefile-writer 生成）
  ↓
git commit（git-commit skill：安全扫描 + 质量门禁 + 规范化 message）
  ↓
git push
  ↓
create PR（create-pr skill：多道门禁 + 结构化 PR body）
  ↓
CI 触发
  ├── make ci（格式 + vet + lint + 测试 + 覆盖率）
  ├── make docker-build（容器镜像验证）
  ├── Claude Code Review（go-code-reviewer skill：自动代码审查）
  └── govulncheck / 安全检查（security-review skill 关注风险模型）
  ↓
人工审查 + 合并
```

这条管线里的关键 skill 如下：

| Skill 名称 | 所处阶段 | 功能用途 | 主要亮点 / 优势 |
| --- | --- | --- | --- |
| `go-makefile-writer` | 本地工程入口 | 为 Go 项目设计或重构根 Makefile | 标准化 `fmt/test/lint/build/run` 入口，让本地命令和 CI 门禁对齐 |
| `git-commit` | 提交前门禁 | 安全创建 Git 提交 | 提交前检查项目状态、潜在敏感信息和冲突，并生成规范化 commit message |
| `create-pr` | 提交后到评审前 | 为 GitHub 主分支创建高质量 PR | 强调预检、质量门禁和结构化 PR 内容，降低 reviewer 理解成本 |
| `go-ci-workflow` | CI 编排 | 创建或重构 Go 项目的 GitHub Actions CI | 强调 Make 驱动、本地与 CI 一致、缓存与 job 设计、门禁分层 |
| `go-code-reviewer` | 自动审查 | 对 Go 代码做缺陷优先评审 | 聚焦真实 bug、回归和风险，不把代码审查退化成风格检查 |
| `security-review` | 安全审查 | 对代码变更做 exploitability-first 安全评审 | 以”是否可利用”为优先级，覆盖认证、输入、依赖、并发和容器风险 |
| `api-design` | API 合约设计 | 设计或审查 REST API 合约：资源建模、状态码、错误模型、分页、幂等键、IDOR 防护、向后兼容性 | Gate 驱动：破坏性变更在上线前被强制拦截，强制 machine-parseable 错误信封和 IDOR-safe 404 模式 |
| `kafka-event-driven-design` | Kafka 事件架构设计 | 设计和审查 Kafka 事件系统：topic 设计、分区策略、消费者组、schema 兼容、DLQ、outbox 模式 | 覆盖 acks=all、幂等消费者、schema 演进、以及生产端和消费端两侧的失效模式防御 |

### 测试与验证

这一类 skill 负责把“代码写出来”推进到“代码被验证过”。它们覆盖单元测试、TDD、集成测试、E2E、模糊测试、复杂故障排查，以及对一次 Go 改动是否已经验证给出最终结论。

| Skill 名称                          | 功能用途                           | 主要亮点 / 优势 |
|-----------------------------------|--------------------------------| --- |
| `unit-test`                       | 为 Go 代码添加或修复单元测试               | 强调表驱动、子测试和 bug 挖掘，关注边界、映射丢失和并发问题 |
| `tdd-workflow`                    | 在 Go 服务中执行务实的 TDD 流程           | 强调 `Red -> Green -> Refactor` 证据链，以及风险路径覆盖 |
| `api-integration-test`            | 为内部 API 和服务间调用编写、维护和运行 Go 集成测试 | 强调真实运行时配置、显式门禁、超时/重试安全，适合接口验证与失败排查 |
| `thirdparty-api-integration-test` | 为第三方 API 编写和运行真实调用的集成测试        | 带显式运行门禁、超时控制和安全约束，适合验证外部依赖契约 |
| `e2e-test`                        | 设计、维护和执行关键用户行为的 E2E 测试         | 兼顾探索、回归、CI 落地和产物留存，强调稳定性与可维护性 |
| `fuzzing-test`                    | 为 Go 代码生成模糊测试                  | 先做适用性门禁，不适合的目标会明确拒绝，避免产出低价值 fuzz case |
| `go-benchmark`                    | 为 Go 代码编写、审查基准测试并分析 pprof profile | Hard Rules 防止静默基准腐化（编译器消除调用、timer 错放）；Evidence Gate 确保无运行时数据时不伪造 ns/op 数字 |
| `systematic-debugging`            | 对 bug、异常行为和失败场景做系统化排查          | 明确要求先找根因再修复，避免拍脑袋试错式修 bug |
| `load-test`                       | 编写 k6/vegeta/wrk 负载测试脚本、定义 SLO、建模压测场景并分析结果 | 强制场景驱动设计（不只看 QPS）、统计正确性（p95/p99 而非均值）和瓶颈归因 |
| `go-dependency-audit`             | 审查 Go 模块依赖的 CVE、许可证合规和供应链风险 | 用 govulncheck 做可达性 CVE 检测、检查许可证兼容性、标记 go.sum 完整性问题 |
| `go-verify-lead`                  | 在宣布完成、提交或开 PR 之前，判定一次 Go 改动是否已经验证 | 按 diff 分派需要的测试 skill；结论由脚本根据每项检查记录下的输出计算，agent 不能自己写“通过”；新测试必须能抓住用 `go test -overlay` 注入的缺陷；评审照常运行，但只作参考 |


完整的示例可参考: https://github.com/johnqtcg/issue2md (.github/workflows/ci.yml)


### 数据库、缓存与基础设施

这一类 skill 覆盖多种数据库的生产安全迁移、OceanBase 表设计、缓存策略设计、监控告警配置，以及基于日志的故障排查。

| Skill 名称 | 功能用途 | 主要亮点 / 优势 |
|---|---|---|
| `pg-migration` | 审查或生成 PostgreSQL 迁移脚本 | 强制锁级别分析（AccessExclusiveLock vs CONCURRENTLY）、NOT VALID 两步约束模式、大表改写用 expand-contract（pg_repack 无法变更 schema），以及事务性 DDL 回滚规划 |
| `mysql-migration` | 审查或生成 MySQL 迁移脚本 | 覆盖 ALGORITHM={INSTANT,INPLACE,COPY} 选择、gh-ost 大表操作、online DDL 版本门控（5.7 vs 8.0+）和 utf8mb4 边界陷阱 |
| `mongo-migration` | 审查或生成 MongoDB 迁移脚本 | 强制 `_id`-range 分批更新、write concern 显式设置、validator `moderate→strict` 渐进，以及字段类型迁移新字段模式 |
| `oracle-migration` | 审查或生成 Oracle DDL 迁移脚本 | 覆盖 DDL_LOCK_TIMEOUT、NOVALIDATE 约束模式、DBMS_REDEFINITION 在线表重定义和分区 DDL 安全规范 |
| `oceanbase-table-design` | 按给定负载设计或审查 OceanBase 表和 schema | 写任何 DDL 之前先确认版本、社区版/企业版和 MySQL/Oracle 兼容模式；依次确定分区键、主键、物理共置、索引、热点和存储格式，并把硬性约束与仍需验证的阈值分开 |
| `redis-cache-strategy` | 设计或审查 Redis 缓存层 | 解决 stampede（singleflight）、穿透（null-value caching）、雪崩（TTL jitter）、热点 key（L1 + sharding），以及金融数据 write-behind 禁用守则 |
| `monitoring-alerting` | 设计 Prometheus 告警规则、Grafana 仪表盘和 SLI/SLO 定义 | 强制告警可操作性、SLO 错误预算燃耗告警、告警抑制规则和 Cardinality 纪律 |
| `log-analyzer` | 基于日志排查故障：错误激增、时间线、按 request_id/trace_id 串联调用链 | 支持纯文本、JSON（slog/zap）、syslog、journald、容器和 Kubernetes 日志；引用日志前先脱敏 token、凭据和个人数据；不把最早出现的报错当成根因；需要写复盘时交给 `incident-postmortem` |

### 搜索、调研与报告

这一类 skill 适合做信息搜集、事实核查、资料对比和正式研究输出。

| Skill 名称 | 功能用途 | 主要亮点 / 优势 |
| --- | --- | --- |
| `google-search` | 用 Google 检索做资料搜集、事实验证和来源核查 | 强调查询分类、证据链、交叉核验和可复用搜索串 |
| `deep-research` | 做带来源支撑的深度研究与分析 | 强制内容抽取、交叉验证和抗幻觉检查，适合研究、比较和趋势分析。**请显式调用**（`/deep-research <问题>`）：在它适用的请求中，只有约一半会自动触发 |

### 技术文档与写作

这一类 skill 关注把工程知识沉淀成团队可以直接复用、持续维护的技术文档。

| Skill 名称 | 功能用途 | 主要亮点 / 优势 |
| --- | --- | --- |
| `writing-plans` | 为多步骤任务生成基于证据的实现计划 | 强调 mode-aware planning、已验证路径标签、依赖图和强制性的计划后审查，让计划真正可执行而不是停留在描述层 |
| `update-doc` | 让项目文档与最新代码保持同步 | 强调按作用域更新文档、docs drift 检查、项目类型路由，以及基于证据同步 README 和相关文档 |
| `readme-generator` | 基于项目证据生成或重构项目 `README.md` | 强调项目形态识别、证据驱动的结构组织、可维护 README 模式，以及对 service、library、CLI、monorepo 等项目的适配 |
| `tech-doc-writer` | 编写、审查和改进技术文档，如 runbook、故障排查文档、API 文档和 RFC/ADR 风格设计文档 | 强调文档类型分类、受众分析、质量门禁和防陈旧机制，产出更清晰、可维护的技术文档 |
| `incident-postmortem` | 编写免责事后复盘，并审查现有复盘文档 | 四道串行强制门控执行免责重写、有来源的时间线、系统性 5-Why 根因分析和有追踪的行动项——Gate 2 归咎语言重写对照表让每一项免责决策对协作者完全透明可审计 |

### 工具执行与任务自动化

这一类 skill 偏向“把任务执行完”。

| Skill 名称 | 功能用途 | 主要亮点 / 优势 |
| --- | --- | --- |
| `yt-dlp-downloader` | 生成并执行 `yt-dlp` 下载命令 | 先探测格式再下载，支持单视频、播放列表、音频、字幕和认证内容等场景 |
| `local-transcript` | 将本地音视频转写为 `txt` / `pdf` / `docx` | 使用加速的本地 ASR 管线结合后处理与可选的校对，输出更干净的中文转写文本，并支持段落化、标点规范化和多格式导出 |

### 结构化思考

这一类 skill 把零散的事实和直觉压缩成受众能快速吸收的结构。

| Skill 名称 | 功能用途 | 主要亮点 / 优势 |
| --- | --- | --- |
| `constructive-thinking` | 在输出前把混乱信息压缩成"领导可读"的结构 | 强制 `框架 → 命题 → 节点 → 倾向 + 理由`（Frame → Crux → Nodes → Tilt + Reasoning）的形态，让汇报、技术方案或 one-pager 能在 3–5 分钟读完，而不是平铺一堆事实 |

### Go 代码评审（多智能体系统）

`go-review-lead` 对一次 Go 改动做分诊，把纵向评审 skill 作为子智能体并行派发，再把结果合并成一份报告；编排器本身从不评审代码。它把单智能体 `go-code-reviewer` 的工作拆给 8 个专项评审并行完成。完整的 PR 评审用 `go-review-lead`；快速评审、在 CI 里评审，或者没有安装这些评审智能体时，用 `go-code-reviewer`。评审深度随改动而定：Lite（改动不超过 3 个文件且没有高风险信号）只运行质量和逻辑两个评审；Standard 通过四阶段分诊（import、改动行、文件路径、改动范围）选出其余评审，并用 grep 检查是否漏派；Strict（涉及安全或鉴权代码、并发、API 契约、schema 或导出签名变更、超过 15 个 Go 文件，或用户要求）执行完整分诊，且不收窄任何评审的范围。多个评审报告的同一问题会合并，并取其中最高的严重级别。

| Skill 名称 | 角色 | 评审内容 |
| --- | --- | --- |
| `go-review-lead` | 编排器 | 选择评审深度、分诊 diff、并行派发评审、去重并按严重级别排序 |
| `go-quality-review` | 始终派发 | 函数长度、嵌套深度、命名、可变全局变量、接口设计和现代 Go 写法；运行 golangci-lint |
| `go-logic-review` | 始终派发 | 边界条件、off-by-one、状态转换、数据流和返回值契约 |
| `go-security-review` | 按需派发 | OWASP Top 10、注入、认证/授权、加密、密钥、SSRF 和输入校验 |
| `go-concurrency-review` | 按需派发 | 数据竞争、死锁、goroutine 泄漏、mutex 误用和 context 传递 |
| `go-error-review` | 按需派发 | 忽略或未包装的错误、panic 误用、nil 安全、SQL/HTTP 资源生命周期和事务 |
| `go-performance-review` | 按需派发 | 预分配、字符串拼接、N+1 查询、连接池、`sync.Pool`、锁范围和 HTTP transport |
| `go-test-review` | 按需派发 | 表驱动测试、`t.Helper`、断言完整性、边界用例、基准测试和模糊测试 |
| `go-observability-review` | 按需派发 | 结构化日志、trace 上下文传递、Prometheus 基数、span 生命周期和日志中的敏感字段 |

### 美股投资分析（多智能体系统）

由 `stock-analysis-lead` 编排器对单只美股做七层基本面"X 光"：按分层策略并行派发垂直股票研究 skill 作为子智能体，子智能体通过带版本的 JSON findings 契约回传结果，再综合给出买入/持有/卖出结论。派发是分层的：四个核心评审始终运行，另两个按显式触发条件运行，第二波仅在出现具名的跨 worker 矛盾时才派发。这些 skill 作为一个系统协同工作，复用了 `go-review-lead` 的多智能体模式。范围仅限单只美股的基本面分析——不涉及交易信号、技术分析、期权、加密货币、ETF 或非美股标的。

| Skill 名称 | 角色 | 功能用途 | 主要亮点 / 优势 |
| --- | --- | --- | --- |
| `stock-analysis-lead` | 编排器 | 判定行业原型、拉取 SEC 文件、按分层派发垂直子智能体、逐条校验回传结果是否符合 findings 契约，再综合结论 | 用行业感知阈值给出买入/持有/卖出判断和 Bull/Base/Bear 目标价区间；将每次结论写入 JSON-Lines 日志，使后续分析参照此前观点 |
| `stock-business-review` | 商业模式 | 审查商业模式与收入结构 | 覆盖产品/服务结构、客户集中度、地域敞口、收入增长拆解，以及"事实 vs 管理层叙事"的信息分层纪律 |
| `stock-earnings-quality-review` | L1–L3 | 审查盈利质量、现金流真实性与经营杠杆 | 跟踪经营现金流与净利润的偏离、自由现金流轨迹、资本开支性质、收入质量信号,以及 SaaS 指标（NRR/GRR/CAC 回收期/Magic Number） |
| `stock-balance-sheet-review` | L4 | 审查资产负债表健康度与抗周期能力 | 净债务/EBITDA 杠杆、流动比率、现金可支撑期、商誉集中度、DSO/库存趋势、表外项目、养老金缺口 |
| `stock-management-review` | L5 | 审查管理层质量与资本配置历史 | 5 年资本配置历史、回购时机、并购投资回报、指引 vs 实际的对照、薪酬激励对齐和内部人交易 |
| `stock-industry-review` | L6 | 审查行业地位与竞争护城河 | 波特五力扫描、市场份额趋势、TAM 轨迹、护城河分类（7 种命名类型）和定价权证据 |
| `stock-peer-comparison-review` | 交叉验证 | 将标的独立对标 2–4 个最接近的同业 | 固定 12 项比率面板（增长、盈利能力、资本密集度、杠杆、资本回报、估值），交叉验证护城河与市场份额论断 |

<a id="cn-evaluate-and-output"></a>
## 评审与输出样例

这个项目和普通“skills 示例项目”最大的区别，是它不仅展示 skill，还展示：

1. 这个 skill 为什么要这样设计
2. 这个 skill 为什么好
3. 它在真实任务中产出了什么

你可以直接对照阅读：

- 设计说明：[`rationale/`](rationale/index.zh-CN.md)
- 评审报告：[`evaluate/`](evaluate/index.md)
- 输出样例：[`outputexample/`](outputexample/index.md)

典型例子：

- `google-search`
  - 设计说明：[`rationale/google-search/design.zh-CN.md`](rationale/google-search/design.zh-CN.md)
  - 评审：[`evaluate/google-search-skill-eval-report.zh-CN.md`](evaluate/google-search-skill-eval-report.zh-CN.md)
  - 输出：[`outputexample/google-search/中国制造2025目标完成度研究.pdf`](outputexample/google-search/中国制造2025目标完成度研究.pdf)
- `unit-test`
  - 设计说明：[`rationale/unit-test/design.zh-CN.md`](rationale/unit-test/design.zh-CN.md)
  - 评审：[`evaluate/unit-test-skill-eval-report.zh-CN.md`](evaluate/unit-test-skill-eval-report.zh-CN.md)
  - 输出：[`outputexample/unit-test/`](outputexample/unit-test/index.md)
- `yt-dlp-downloader`
  - 设计说明：[`rationale/yt-dlp-downloader/design.zh-CN.md`](rationale/yt-dlp-downloader/design.zh-CN.md)
  - 输出截图：[`outputexample/yt-dlp-downloader/`](outputexample/yt-dlp-downloader/index.md)

<a id="cn-governance"></a>
## 治理文档

如果你准备参与贡献，或者需要查看项目治理规则，建议从这里开始：

- 贡献指南：[`CONTRIBUTING.zh-CN.md`](CONTRIBUTING.zh-CN.md)
- 安全策略：[`SECURITY.zh-CN.md`](SECURITY.zh-CN.md)
- 行为准则：[`CODE_OF_CONDUCT.zh-CN.md`](CODE_OF_CONDUCT.zh-CN.md)


<a id="cn-audience"></a>
## 适合谁

- 想系统学习如何写高质量 skill 的人
- 想把 Claude Code / Agent 能力沉淀为可复用资产的人
- 想看“方法论 + 设计说明 + skill + 评审 + 输出样例”完整闭环的人
- 想把 AI 能力接入真实研发流程，而不是停留在 prompt 演示层的人

<a id="cn-license"></a>
## License

本项目使用 MIT License，见 [`LICENSE`](LICENSE)。
