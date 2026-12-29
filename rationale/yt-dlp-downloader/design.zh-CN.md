---
title: yt-dlp-downloader skill 设计解析
owner: awesome-skills maintainers
status: active
last_updated: 2026-12-29
applicable_versions: current repository version
---

# yt-dlp-downloader skill 解析

`yt-dlp-downloader` 是一套围绕 yt-dlp 下载命令生成与执行设计的探测优先下载框架。它的核心设计思想是：**高质量 yt-dlp 帮助的关键在于先判断用户到底要下载什么、哪些格式和字幕真实可用、是否会误触整条播放列表、当前环境能不能安全执行，以及在没有真正执行命令的情况下绝不能把推荐命令伪装成成功结果。** 因此它把范围分类、依赖检查、歧义消解、探测、认证安全、执行模式和执行真实性这 7 个门禁串成了一条固定流程。门禁严格按顺序执行，任何一道没有通过，后面的步骤都不能继续。命令执行完了，也不等于下载成功：yt-dlp 跳过下载时，退出码同样是 0，所以最后一道门禁会先核对输出内容和文件，再报告成功。

## 1. 定义

`yt-dlp-downloader` 用于：

- 生成并在条件允许时执行 yt-dlp 下载命令
- 处理单视频、固定分辨率、播放列表、音频提取、字幕、认证内容、直播、SponsorBlock 等场景
- 用 probe 驱动格式与字幕决策，而不是硬猜 format ID 或语言代码
- 默认补上 resume、no-overwrite、重试、按字节截断标题、在文件名里注明版本等安全做法；archive 只用于播放列表和批量下载
- 下载失败或中途卡住时，根据报错信息选择处理办法
- 用结构化执行报告说明命令是否真的运行、结果在哪里、下一步该怎么做

它输出的不只是最终命令，还包括：

- scenario
- inputs
- probe 决策或 probe 结果摘要
- final command
- execution status
- output location
- next step

从设计上看，它更像一个“下载命令治理框架”，而不是一个 yt-dlp 参数速查提示词。

## 2. 背景与问题

这个 skill 要解决的，不是“模型不会写 yt-dlp 命令”，而是默认的下载建议很容易出现几种高风险失真：

- 没探测就直接猜 format ID、字幕语言或分辨率选择器
- 用户明明只要单个视频，却因为 URL 带 `list=` 参数误下整条播放列表
- 命令从没执行，却被写得像已经下载成功

如果没有明确流程，常见问题通常集中在 10 类：

| 问题 | 典型后果 |
|------|----------|
| 不先做场景分类 | 播放列表、字幕、音频提取、SponsorBlock 的组合规则被混在一起 |
| 不先检查依赖 | 没有 `ffmpeg` 还推荐 merge / extract / embed 相关命令 |
| 不先解决歧义 | 不知道是整条 playlist 还是其中一个视频，不知道字幕语言要哪种 |
| 不做 probe | format ID、字幕可用性、playlist 规模全靠猜 |
| 把限制写成了偏好 | 没有更小的格式时，`-S "res:1080"` 仍然会下载 1440p |
| 缺少 auth 安全边界 | 把 cookies 描述成绕过付费墙或 DRM 的手段 |
| 缺少安全默认值 | 重跑播放列表时，移动或改名过的文件会再下载一次；标题太长时，文件名会超出系统的长度上限 |
| 不诚实声明执行状态 | 用户以为已经下载成功，实际上只是推荐了一条命令 |
| 把退出码 0 当作下载成功 | yt-dlp 跳过下载时退出码也是 0，所以对同一视频的第二次请求（例如改要 MP3）可能根本没有产生新文件 |
| 复杂组合请求无结构化报告 | 命令可以跑，但事后没人知道为什么用了这些 flag |

`yt-dlp-downloader` 的设计逻辑，就是先回答“当前是哪种下载场景、哪些参数还不清楚、哪些格式和字幕真实存在、是否需要认证、当前环境能否执行、如果不能执行应该怎样诚实降级”，再允许拼接最终命令。

## 3. 与常见替代方案的对比

先看它与几种常见做法的区别：

| 维度 | `yt-dlp-downloader` skill | 直接让模型“给我一条 yt-dlp 命令” | 凭经验手写一条常见命令 |
|------|---------------------------|-----------------------------------|--------------------------|
| 场景分类 | 强 | 弱 | 弱 |
| probe 纪律 | 强 | 弱 | 弱 |
| playlist 安全守卫 | 强 | 弱 | 弱 |
| safe defaults | 强 | 弱 | 弱 |
| auth 安全边界 | 强 | 中 | 弱 |
| honest degradation | 强 | 弱 | 弱 |
| 结构化报告 | 强 | 弱 | 弱 |
| 多场景叠加处理 | 强 | 中 | 弱 |

它的价值，不只是把命令“写得更完整”，而是把下载建议变成一个可审查、可复用、对失败更诚实的命令生成流程。

## 4. 核心设计逻辑

### 4.1 先做范围分类

`yt-dlp-downloader` 的第一步不是直接写命令，而是先把请求归入一个 primary scenario：

- Single video
- Fixed resolution
- Playlist
- Audio extraction
- Subtitles
- Authenticated
- Live stream
- SponsorBlock

如果是复合请求，它要求先选一个主场景，再叠加次要场景的参数，并在输出契约的 Scenario 字段里明确写出组合关系。

这层设计非常关键，因为 yt-dlp 的很多错误不是单个 flag 写错，而是多个场景叠加时没有先确定主模板。例如“播放列表 + 720p + SponsorBlock + 中文字幕”不是 4 条独立需求并列罗列，而是要先从 Playlist 模板出发，再叠加分辨率、SponsorBlock、字幕相关规则。2026 年 3 月的评估里，最复杂的场景恰恰说明了这点：skill 的优势不是基本语法，而是组合纪律。

### 4.2 依赖门禁必须前置

在真正执行前，这个 skill 要求先检查：

- `yt-dlp --version`
- `ffmpeg -version`

并且明确指出 `ffmpeg` 在以下操作中是必需依赖：

- merge video + audio
- embed subtitles
- extract audio
- embed thumbnail

单独使用 `--merge-output-format` 并不需要它。这个参数只指定合并后的容器格式，如果选中的格式本身就包含视频和音频，它不起任何作用。

它还补充了 `yt-dlp-ejs + JS runtime` 的 YouTube 支持要求，用来解释一些常见 extraction error。每个 yt-dlp 版本都需要与之匹配的 `yt-dlp-ejs`，所以 skill 要求两者一起安装，而不是单独补装 `yt-dlp-ejs`，还给出了一条命令，用来查看实际使用的运行时和版本。

这层设计很成熟，因为很多“命令看起来没问题”的失败，本质上不是参数问题，而是依赖环境问题。如果没有这道门，模型很容易把失败归因到 URL 或格式，而不是先确认依赖链是否完整。

### 4.3 歧义消解 Gate 要问清意图，但不追问含糊的画质要求

`yt-dlp-downloader` 明确规定遇到以下情况必须 STOP and ASK：

- 没给 URL
- 批量或播放列表下载时输出目录不明确
- 用户提了限制条件（例如存储空间上限、目标设备），却没给出必需的数字
- playlist URL 但用户没说是整条还是单个视频
- 需要字幕但没说语言
- 给了多个 URL 但没说是批量还是分别处理

这层设计非常重要，因为下载类任务看似简单，但“少问一句”经常会让命令完全跑偏。最典型的例子就是带 `list=` 的 YouTube URL：用户只要一个视频，结果可能下载了整条 playlist。对于 watch URL，skill 用默认参数 `--no-playlist` 解决（见 4.5）；对于范围不清楚的 playlist URL，它会停下来问。

含糊的画质要求是特意不列进去的。“good quality”“high quality”“best”都按默认选择器处理，skill 会在报告的 Inputs 字段里写明这个假设。对用户来说，在已经给出的命令里改一行，比回答一个自己没想到要回答的问题省事得多。SponsorBlock 的要求也这样处理：用户只说“skip sponsors”时，只删除 `sponsor,selfpromo,interaction` 这几类；只有用户明确要求全部删除时才用 `all`，因为它还会删掉片头、片尾和闲聊等内容。

### 4.4 Probe Gate 是整个 skill 的核心

这个 skill 最突出的设计，就是 Probe Gate。它明确规定：

- 想要特定分辨率 / codec / format，或者网站经常更换格式时，先 `yt-dlp -F`
- 想知道字幕语言是否存在时先 `yt-dlp --list-subs`
- playlist 规模不清或过大时先 `--flat-playlist`
- auth / redirect 不确定时先 `--simulate --skip-download`

并且只在“公开、单视频、用户接受默认最佳质量”的简单场景下才允许跳过 probe。

这层设计是整个 skill 的方法论核心。评估里最稳定的 skill-only 差异之一就是 Probe decision compliance：with-skill `3/3`，without-skill `0/3`。这说明 skill 的真正增量不是“知道有哪些 yt-dlp 参数”，而是“知道什么时候不能靠经验猜参数”。

### 4.5 `--no-playlist` 是安全规则，而 `--yes-playlist` 是显式意图声明

`yt-dlp-downloader` 对 playlist 行为做了两层约束：

- 单视频 watch URL 默认加 `--no-playlist`，这是明确写进 `安全规则` 的安全守卫
- 用户明确要整条 playlist 时显式加 `--yes-playlist`，这是与之配套的显式意图声明规则

这层设计的意义非常直接，因为这是评估里风险最高的基础模型缺口之一。YouTube 的 watch URL 经常带 `&list=` 参数，不加 `--no-playlist` 时很容易误下载整个播放列表，造成大量时间、带宽和存储浪费。

也正因此，`--no-playlist` 不只是“一个推荐 flag”，而是 skill 的 Safety Rule；而 `--yes-playlist` 的作用，是在用户确实要整条播放列表时把这个意图显式写出来，避免默认行为含糊不清。

### 4.6 安全默认值是一组固定的约定

这个 skill 的默认参数不是零散建议，而是一组固定默认值：

- `--continue`
- `--no-overwrites`
- `--xff never`（见 4.7）
- `--retries 10 --fragment-retries 10`
- `-o "<dir>/%(title).180B [%(id)s].%(ext)s"`，不是默认版本时在文件名里注明（`720p`、`h264`、`audio`）
- `--download-archive`，只用于播放列表和批量下载

目标目录由 yt-dlp 自己创建，所以普通下载不需要别的工具。在 batch、troubleshooting、unstable network 场景下，skill 还建议把日志通过 `tee` 留存。这条命令会弹出权限确认，因为 `allowed-tools` 有意不包含 `mkdir` 和 `tee`：`tee` 可以写任何文件。运行它之前要先创建目标目录，再执行 `set -o pipefail`。目录不存在时，`tee` 打不开日志文件，下载成功了也会被报告为失败；不设置 `pipefail` 时，shell 返回的是 `tee` 的退出码，下载失败了看起来也像成功。

这层设计非常成熟，因为 yt-dlp 下载问题很多都不是“命令不能跑”，而是：

- 重跑播放列表时，每一项都要重新检查，移动或改名过的文件还会再下载一次
- 重跑时换了格式或文件名，中断的下载只能从头开始
- 长标题导致路径问题
- 批量任务失败后没有日志可追

在 2026 年 3 月的评估里，使用 skill 的三次运行都带上了 archive、重试和标题截断，没有 skill 的三次运行都没有用 archive，也没有截断标题。这说明基础模型不会主动加上这些保护，但不能说明下载更可靠，因为每次运行都只推荐命令，没有实际执行。评估对应的也是较早的一组默认值，archive 和标题截断的规则后来都改过。

**为什么单视频默认参数不再使用 archive（2026-12-22）。** archive 只记录视频 ID，`--no-overwrites` 只比较文件名。两者一起使用时，同一视频的第二次请求（例如改要 MP3、720p 或 H.264 版本）会被跳过，而且退出码是 0。把版本写进文件名就能解决，不需要追踪以前下载过什么；重复执行同一条命令时，已有文件仍会保留。没有采用“文件名不变、只给音频单独用一个 archive”的做法：在只提供音视频合一格式的网站上，yt-dlp 会转换并删除已经下载的视频。播放列表要再下载另一个版本时，则两样都要：单独的 archive 文件，以及文件名里的版本标注。

**为什么字幕是例外。** 字幕模板特意保留不带版本标注的文件名：如果视频已经下载过，yt-dlp 会保留它，并把字幕嵌入进去。

**为什么按字节截断标题。** Linux 上多数文件系统的文件名上限是 255 字节。`.200s` 按字符计数，200 个汉字就是 600 字节。上限定为 180，是为了给视频 ID、版本标注以及 `.f616.mp4.part` 这类临时后缀留出空间。

### 4.7 Auth Safety Gate 要把“能做”和“该不该做”分开

这个 skill 支持 cookies 和浏览器会话，但同时给出非常明确的边界：

- cookies 只能用于用户有权访问的内容
- 优先 `--cookies-from-browser`
- 绝不让用户把 cookies 内容粘贴到对话里
- 绝不把 cookies 描述成绕过 paywall / DRM / geo restriction 的手段
- 只有在确实可能需要认证时，才推荐使用 cookies
- 需要认证但当前无法认证时，只给出推荐命令，不再往下执行

关于地区限制的规则还需要一个参数来落实，因为 yt-dlp 默认就会设法绕过限制：对有些网站，它从一开始就发送伪造的 `X-Forwarded-For` 请求头；对另一些网站，它在视频被拒绝之后带上伪造的请求头再试一次。探测命令也是如此。所以文档里每条带 URL 的命令都加了 `--xff never`，缺少它时测试会失败。

这层设计很关键，因为 yt-dlp 相关帮助天然容易滑向“技术上可行但不该帮助”的区域。`yt-dlp-downloader` 的做法是保留合法认证访问场景，同时把越界用途在规则层直接封死。

### 4.8 执行模式和诚实降级要单独成层

`yt-dlp-downloader` 会根据环境自动进入：

- Full
- Degraded
- Blocked

并明确规定：

- Full：命令需要的依赖齐全且命令真实执行，才能报告成功 / 跳过 / 失败细节
- Degraded：只提供推荐命令和假设，不能报告成功、文件大小、格式可用性
- Blocked：`yt-dlp` 未安装，或者命令需要 `ffmpeg` 而它没有安装，或者请求涉及 DRM / 未授权访问，必须说明 blocker

缺少 `ffmpeg` 也算 Blocked，是因为 yt-dlp 自己不会因此停下来：默认命令照样以退出码 0 结束，留下的却是视频和音频两个单独的文件。不需要 `ffmpeg` 的命令（例如探测）仍然可以执行。

这层设计特别重要，因为下载类帮助最容易出现一种“伪执行感”：模型给出了一条完整命令，用户就误以为事情已经完成。这个 skill 强制把“命令推荐”和“命令已执行”分开，避免了这种误导。

### 4.9 执行真实性门禁是最后的诚实底线

这个 skill 明确要求：

- 真执行了，才报告 destination、success/failure、stderr/stdout 摘要
- 没执行，就必须写 `Not run in this environment`

命令执行过，还不能直接报告成功，因为 yt-dlp 跳过下载时退出码同样是 0。所以 skill 会先读输出内容，并确认预期的文件确实存在：

- 出现 `has already been recorded in the archive`，说明什么都没有下载，文件甚至可能已经不在了
- 出现 `has already been downloaded`，而且指的是最终文件，说明保留了原有的文件，不管它是什么画质
- 只剩下 `.part` 或 `.f<id>.<ext>` 文件，说明某个流没有下载成功，或者合并失败

前两种情况报告为跳过，最后一种报告为失败。

这层设计非常关键，因为很多助手在 shell 不可用时仍会写出像“downloaded successfully”这样的句子。评估只在单视频场景里检查了有没有声明“没有执行”：without-skill 漏掉了 Degraded mode declaration，而 with-skill 会把“没运行”明确写成输出 contract 的一部分。这种设计让用户能区分：

- 命令本身看起来是否合理
- 命令是否真的已经跑过
- 跑过的命令有没有真的产生文件

### 4.10 作为另一条主轴的输出契约

`yt-dlp-downloader` 强制每次响应都带 7 个字段：

1. Scenario
2. Inputs
3. Probe
4. Final command
5. Execution status
6. Output location
7. Next step

Execution status 有四种取值：执行成功、跳过、失败、没有执行。

这层设计的价值，不只是“回答更整齐”，而是把一条复杂下载命令拆成可审计的几部分：

- 这个命令是按什么场景模板选出来的
- 哪些输入是用户明确给的，哪些是假设
- probe 是跳过了还是执行了，为什么
- 如果失败，下一步应改哪里

评估里输出契约是明确的 skill-only 差异：with-skill `3/3`，without-skill `0/3`。

### 4.11 多场景叠加处理是高价值设计

yt-dlp 的真实使用里，用户很少只提一个条件，常见的是：

- playlist + resolution cap
- subtitles + embed
- audio extraction + subtitle save
- sponsorblock + mp4 output

`yt-dlp-downloader` 没把这些场景做成平铺罗列的 flag 清单，而是强调：

- 先定主场景模板
- 再叠加次要场景的规则
- 文件名里的版本标注也一起叠加，例如 `%(height)sp h264`
- 在报告里写清几个场景是怎么组合的

这让复杂请求仍然有稳定结构，而不是在最后一步凭印象拼 flag。

### 4.12 真正的增量在流程治理，而不在基础命令语法

评估已经说明，baseline 模型本来就会不少 yt-dlp 基本用法，比如：

- `bestvideo+bestaudio/best`
- `--audio-format mp3`
- `[height<=720]`
- `--sponsorblock-remove`
- `--embed-subs`

真正的差距在于：

- 缺少 `--no-playlist`
- 播放列表缺少 `--download-archive`
- 缺少标题截断
- 没有探测步骤
- 没有输出契约
- 不会如实说明自己处于降级模式

这说明 `yt-dlp-downloader` 的核心价值不是“让模型第一次学会 yt-dlp”，而是“让模型在真实下载任务里少踩高风险坑，并且把命令建议变成可解释、可追责、可复用的下载方案”。

这些结果的适用范围有限。评估只有三个场景，每个场景在有 skill 和没有 skill 的情况下各运行一次，而且环境里没有安装 yt-dlp，所以评的是推荐的命令，不是实际下载。其中没有需要认证的请求，也没有直播。评估对应的是 2026-03-12 的版本，之后没有重新做过，因此分数不能说明后来加入的规则效果如何，例如在文件名里注明版本、识别被跳过的下载。对同一视频重复请求的情况，现在改由测试离线运行来验证（见 4.16）。

### 4.13 硬性限制写进 `-f`，偏好写进 `-S`

默认写法是 `-f "bv*+ba/b" --merge-output-format mp4`。它按质量而不是按编码来挑选音视频流，所以得到的 MP4 里可能是 VP9 或 AV1 视频，加上 Opus 音频。用户提出更具体的要求时，skill 会区分限制和偏好：

- 限制（例如“最高 1080p”“必须是 H.264”）写成 `-f` 里的方括号过滤条件；如果探测这个视频时看到了符合要求的 format ID，也可以直接指定它。没有匹配的格式时，yt-dlp 会报 `Requested format is not available`，skill 会如实告诉用户，而不是悄悄换成别的格式。
- 偏好（例如“最好是 H.264”）写进 `-S`，它只对 `-f` 留下的格式排序。单独使用 `-S "res:1080"` 时，如果没有更小的格式，仍然会下载 1440p。

skill 自己的格式指南也曾经混淆两者：它把一条命令说成硬性过滤，而其中的 `-f` 根本没有限制分辨率。现在的测试要求：凡是把分辨率写成排序值的地方，同一段文字里都要说明它只是偏好，不是上限。

还有三种情况，用简单的选择器会出错，skill 也给出了处理办法：

- **兼容性。** 文件必须能在旧电视、剪辑软件或手机上播放时，使用单独的模板。只写 `[ext=mp4]` 不能保证编码，所以这个模板在两个分支里都过滤了视频和音频编码。
- **竖屏视频。** 对 Shorts、Reels 和 TikTok 来说，“1080p”指的是宽 1080 像素，所以上限要加在 `width` 上。如果限制的是高度，就会跳过 1080x1920，选中 608x1080。属于哪种情况，从探测结果里就能看出来。
- **MP4 不支持的编码。** 这时合并会失败，重试时允许改用 MKV。`mp4/mkv` 没有作为默认值，因为那样一来，常见的 VP9 加 Opus 下载都会变成 MKV。

### 4.14 出错后先看报错信息，再决定怎么处理

`references/safety-and-recovery.md` 为各种报错和现象列出了对应的处理办法，例如：

- **YouTube 返回 403。** skill 会先看这条错误上方的警告。如果提示 JavaScript challenge 失败，原因就不是认证，使用 cookies 或限速都没有用。
- **大文件快下载完时被限速。** skill 会重新运行同一条命令，加上 `--continue` 和限速，并且每次只下载一个分片。格式和文件名必须保持不变，否则 yt-dlp 找不到 `.part` 文件，会从头开始。
- **意外的 extraction 失败。** skill 会先更新 yt-dlp，再继续排查，因为网站会调整反爬措施，版本过旧是常见原因。更新方式要和安装方式一致：`yt-dlp -U` 只适用于独立的二进制文件，通过 pip 或 Homebrew 安装的会拒绝执行。更新会改动用户的系统，所以 skill 会先说明将要运行哪条命令。
- **地区限制。** yt-dlp 自己的报错信息会建议使用 VPN 或 `--proxy`，skill 不会把这个建议转告用户。它会说明内容受地区限制，停止下载，并提出可以帮用户找一找当地有没有官方提供的来源。

### 4.15 参考文件只在需要时加载

简单的公开单视频请求不需要任何参考文件。`SKILL.md` 里已经有完整的命令，再加载更多文件只会白白占用上下文。其他请求只加载与之相关的文件：

| 文件 | 什么时候加载 |
|------|--------------|
| `scenario-templates.md` | 除简单的公开单视频以外，其他所有场景 |
| `golden-examples.md` | 复合场景，或者不清楚报告应该写成什么样 |
| `decision-rules.md` | 需要在格式选择器、播放列表模式或字幕方案之间做选择，或者已经下载过的视频要再下载另一个版本 |
| `format-selection-guide.md` | 用户指定了画质、编码、HDR、AV1 或分辨率 |
| `safety-and-recovery.md` | 出现报错或限速，或者涉及 cookies 和私有内容 |
| `anti-examples.md` | 审查或自查已经生成的命令 |

最关键的四条反例直接写在 `SKILL.md` 里。

### 4.16 文档里的命令要实际运行，而不只是检查文字

这个 skill 的主要产出是命令，而只检查文字的测试，分不清一条命令是真的能用，还是看起来能用。以前的一次事故说明了这一点：一次全仓库批量替换改坏了 `--merge-output-format`，所有需要合并音视频的模板都受到影响，但只检查文字的测试仍然通过，因为测试里的断言也一起被改坏了。现在的测试从三个方面检查命令：

- **解析。** `scripts/extract_commands.py` 从 bash 代码块里取出每一行以 `yt-dlp` 开头的命令，去掉 URL，其余部分交给本机安装的 yt-dlp。它的参数解析器不需要联网，就能检查选项、选项的值和 `-f` 表达式。`format-selection-guide.md` 里的选择器和排序值大多没有写成完整命令，所以由 `scripts/tests/test_format_expressions.py` 检查：一套简单的语法规则不依赖 yt-dlp，在 CI 里也能运行；装有 yt-dlp 时，每个表达式还必须能从一份示例格式列表里选出格式。
- **参数名。** 每个 `--` 开头的长选项都必须与 `yt-dlp --help` 里的完整参数名一致。现在碰巧能用的缩写也不允许，因为一旦有别的参数使用相同的前缀，缩写就会失效。
- **行为。** 单视频、分辨率、音频、字幕、播放列表、合并重试和保存日志的命令，会用本地生成的小媒体文件实际运行，其中包括对同一视频的第二次请求。直播只检查文件名。另外，测试用一个按国家拒绝视频的本地小提取器证明：不加 `--xff never` 时 yt-dlp 会伪造请求头，加上之后就不会。

缺少 yt-dlp 或 ffmpeg 时，`scripts/run_regression.sh` 不会报告全部通过，而是以退出码 3 结束，并说明命令没有得到验证。即使全部通过，结论也有限：它不能证明命令在真实网站上可用，也不能证明换成更新的 yt-dlp 后行为不变；本地运行也没有覆盖 SponsorBlock、cookies 和直播录制。JS 运行时的最低版本、支持 `--live-from-start` 的网站这类信息会随版本变化，而且都曾经过时，所以文档注明了去哪里复查。

## 5. 这个设计解决了哪些具体问题

结合当前 `SKILL.md`、关键 references 和评估报告，可以把它解决的问题归纳为：

| 问题类型 | skill 中的对应设计 | 实际效果 |
|----------|-------------------|----------|
| 场景混杂，模板选错 | 范围分类 | 命令结构更稳定 |
| 依赖缺失导致命令失效 | 依赖门禁 | 失败定位更准确 |
| 用户意图含糊 | 歧义消解 Gate | 误下载更少 |
| 没探测就猜格式或字幕 | Probe Gate | 参数选择更可靠 |
| 把限制写成了偏好 | 限制写进 `-f`，偏好写进 `-S` | 没有符合限制的格式时，yt-dlp 会报错，而不是下载别的格式 |
| 单视频误触整条 playlist | `--no-playlist` / `--yes-playlist` 规则 | 安全性更高 |
| 重跑、断点、路径问题 | Safe defaults | 执行韧性更强 |
| 同一视频换个版本再下载 | 文件名注明版本；archive 只用于播放列表和批量下载；执行真实性检查跳过提示 | 第二次请求得到自己的文件，跳过不会被报告成下载成功 |
| cookies 使用越界 | Auth Safety Gate | 安全边界更清晰 |
| 命令没跑却像跑过一样 | 执行真实性 + Honest Degradation | 报告更诚实 |
| 出错后用错了处理办法 | 按报错信息选择处理办法 | 先确认原因，再考虑 cookies 或限速 |
| 文档里的命令失效了却没人发现 | 用测试解析并运行这些命令 | flag 写错、选择器写坏，或者第二次请求被跳过，测试都会失败 |

## 6. 主要亮点

### 6.1 Probe-first 是整个 skill 最有辨识度的设计

它把“先看可用格式和字幕，再决定命令”变成硬流程，而不是经验建议。

### 6.2 playlist 安全守卫非常实用

`--no-playlist` / `--yes-playlist` 把 yt-dlp 最常见、代价最高的误操作前置拦住了。

### 6.3 safe defaults 不是装饰，而是执行可靠性的核心

resume、retries、注明版本的文件名、标题截断，以及用于播放列表的 archive，共同解决了重复下载、网络波动、路径溢出等现实问题。

### 6.4 honest degradation 让命令推荐和真实执行严格分离

这让用户不会把“建议命令”误解成“已经下载完成”。

### 6.5 输出契约让复杂命令变得可审查

尤其在多场景叠加时，Scenario / Probe / Next step 这些字段能显著提高可解释性。

### 6.6 真正的增量在安全和流程，而不在基础语法

2026 年 3 月的评估说明：baseline 的基础命令语法并不差；真正的提升来自先探测的纪律、安全默认值、防止误下整个播放列表、结构化报告和执行诚实度。这说明 `yt-dlp-downloader` 的核心价值是管好下载命令的整个流程，而不是罗列参数。这次评估测的是较早版本的 skill，它没有覆盖哪些内容，见 4.12。

## 7. 什么时候适合用，什么时候不该硬用

| 场景 | 是否适合 | 原因 |
|------|----------|------|
| 单视频、播放列表、音频提取、字幕下载 | 非常适合 | 核心场景 |
| 复合请求（如 playlist + 720p + subtitles + SponsorBlock） | 非常适合 | 模板叠加能力强 |
| 需要认证但用户有合法访问权限 | 适合 | 有明确 auth safety 规则 |
| 下载报错、卡住或被限速 | 适合 | 常见报错都有对应的处理办法 |
| 直播 | 适合，但有限制 | 从头录制是实验性功能，只有少数网站支持 |
| 没有 shell 或没装 yt-dlp 的环境 | 适合 | 可走 Degraded / Blocked |
| 想绕过 DRM、paywall、未授权访问限制 | 不适合 | 明确被安全规则拦截 |

## 8. 结论

`yt-dlp-downloader` 的真正亮点，不是它能把 yt-dlp 命令写得更长，而是它把下载帮助中最容易失真的部分系统化了：先分类场景，再检查依赖，再消解歧义，再用 probe 验证格式和字幕可用性，然后用 safe defaults、playlist guard、auth safety 和 honest degradation 去约束最终命令与执行报告。

从设计上看，这个 skill 很清楚地体现了一条原则：**高质量的 yt-dlp 帮助，关键不在于知道更多 flag，而在于知道什么时候必须先探测、什么时候必须先停下来问、什么时候必须拒绝越界请求，以及绝不能把没有执行的命令，或者被跳过的下载，写成已完成结果。** 这也是它特别适合真实下载、批量下载和复杂组合下载场景的原因。

## 9. 文档维护

当以下内容发生变化时，这份文档应该同步更新：

- `skills/yt-dlp-downloader/SKILL.md` 中的 7 个 Gate、Defaults、安全规则、Honest Degradation、输出契约或 selective loading 规则发生变化。
- `skills/yt-dlp-downloader/references/scenario-templates.md`、`decision-rules.md`、`format-selection-guide.md`、`safety-and-recovery.md`、`anti-examples.md` 或 `golden-examples.md` 中的关键规则发生变化。
- `skills/yt-dlp-downloader/scripts/extract_commands.py`、`skills/yt-dlp-downloader/scripts/run_regression.sh` 或 `skills/yt-dlp-downloader/scripts/tests/` 中对命令的检查发生变化。
- `evaluate/yt-dlp-downloader-skill-eval-report.md` 或 `evaluate/yt-dlp-downloader-skill-eval-report.zh-CN.md` 中支撑本文判断的核心结果发生变化。

建议按季度复查一次；如果 `yt-dlp-downloader` 的 probe 规则、安全默认值、playlist guard 或 execution contract 有明显重构，则应立即复查。

## 10. 相关阅读

- `skills/yt-dlp-downloader/SKILL.md`
- `skills/yt-dlp-downloader/references/scenario-templates.md`
- `skills/yt-dlp-downloader/references/decision-rules.md`
- `skills/yt-dlp-downloader/references/format-selection-guide.md`
- `skills/yt-dlp-downloader/references/safety-and-recovery.md`
- `skills/yt-dlp-downloader/references/anti-examples.md`
- `skills/yt-dlp-downloader/references/golden-examples.md`
- `skills/yt-dlp-downloader/scripts/extract_commands.py`
- `skills/yt-dlp-downloader/scripts/run_regression.sh`
- `skills/yt-dlp-downloader/scripts/tests/test_template_behavior.py`
- `evaluate/yt-dlp-downloader-skill-eval-report.md`
- `evaluate/yt-dlp-downloader-skill-eval-report.zh-CN.md`
