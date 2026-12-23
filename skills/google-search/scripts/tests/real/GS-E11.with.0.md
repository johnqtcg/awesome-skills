两篇都是知乎专栏。知乎拒绝了直接打开页面（403），所以下面的内容说明**依据搜索摘要，我没有读到原文**。

1. [Go：配制高性能sql.DB](https://zhuanlan.zhihu.com/p/414378515)：讲 `MaxOpenConns`、`MaxIdleConns`、`ConnMaxLifetime` 怎么取值及其对性能的影响，建议最大连接数要显式设置，并低于数据库的连接上限。
2. [【Go Web开发】配置数据库连接池](https://zhuanlan.zhihu.com/p/462863099)：结合示例代码演示如何用命令行参数配置连接池（示例中最大连接数 25、空闲超时 15 分钟），并用 `PingContext` 检查数据库能否连上。

文中的数值只是起点，实际要结合 MySQL 的 `max_connections`、`wait_timeout` 和压测结果来定。

---

**检索情况**
- **模式与完成度**：Standard · Partial。两个链接都来自限定 `zhihu.com` 的搜索，但缺少打开原文核对这一步，内容说明的可信度为 Medium。
- **未核实**：作者、发布日期，以及文中说法是否符合当前版本的 Go。建议你点开链接确认一下。

**可以自己在 Google 继续搜**
- `Go MySQL 连接池参数配置 SetMaxOpenConns SetMaxIdleConns SetConnMaxLifetime site:zhihu.com`
- `golang database/sql 连接池 调优 踩坑 site:zhihu.com`
- `"SetConnMaxIdleTime" Go MySQL 连接池 site:zhihu.com`（未执行）