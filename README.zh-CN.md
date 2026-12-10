# AgentWatchDog（看门狗）

[English](README.md) · **简体中文**

[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.8%2B-blue.svg)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey.svg)](#环境要求)
[![Dependencies](https://img.shields.io/badge/dependencies-optional-blue.svg)](#环境要求)

> **半夜三点 agent 挂了，看门狗替你敲下「继续」。**
>
> Windows 桌面看门狗：盯住你的 **Claude Code / Codex CLI** 会话，遇到 **429 限速**或 **API 报错**时自动退避、
> 自动续跑**同一个会话**——半夜启动的重构，早上起来是真跑完了。中英双语界面，工具栏一键切换。

*一次真实运行：429 被拦下、第 3/30 次续跑、跑出进展、再次限速、第 4/30 次排在 8 分钟后。*

![运行日志](docs/screenshot-run.png)

---

## 它解决什么

用 Claude Code / Codex CLI 跑长任务（大规模重构、批量迁移、通宵改造）时经常这样收场：

```
02:47  claude -p "继续完成 TODO.md 里的任务，全部完成前不要停"
02:47  … 改到第 400 个文件 …
03:12  API Error: 429 {"type":"rate_limit_error"}
03:12  process exited
```

接下来六个小时什么都没发生，你九点才发现。而当时需要的动作只有一个——输入 `continue`，一秒钟的事，
只是你不在。

看门狗就干四件事：**盯住 → 判定 → 等待 → 续跑**。如果报错是认证类（`401`），它直接停下，而不是拿你的
配额去循环一个永远不可能成功的请求。

```mermaid
flowchart LR
    A[启动任务] --> B[CLI 运行]
    B --> C{读输出 /<br/>会话文件尾部}
    C -->|正常| B
    C -->|429 · API 报错 ·<br/>自定义正则| D[退避<br/>60s → 120s → 240s …]
    D --> E["--resume 会话ID<br/>+「继续」"]
    E --> B
    C -->|401 / 认证失败| F[停止——<br/>重试也没用]
```

## 环境要求

- **Windows 10 / 11**、**macOS** 或 **Linux**
  - Windows 用 `taskkill` 按进程树杀，macOS / Linux 用进程组（`killpg`），见[已知限制](#已知限制)
- **Python 3.8+**，需带 tkinter（Windows 官方安装包默认带；
  macOS 用 `brew install python-tk`，Debian/Ubuntu 用 `sudo apt install python3-tk`）
- **Claude Code** 和/或 **Codex CLI**（npm 全局安装）：

```bash
npm install -g @anthropic-ai/claude-code   # 提供 claude
npm install -g @openai/codex               # 提供 codex
```

不用虚拟环境，没有 node_modules。核心是**单文件、纯 Python 标准库**，克隆下来就能跑。
v4.3 起托盘常驻需要两个可选的小依赖：

```bash
pip install -r requirements.txt    # pystray + Pillow；不装也能正常运行，只是托盘开关置灰
```

## 快速开始

```bat
git clone https://github.com/lgtGitHub/AgentWatchDog.git
cd AgentWatchDog
pythonw watchdog_app.pyw
```

1. 点「添加」，选项目目录和引擎
2. 在「任务描述」里写下要跑的活（托管模式），如「继续完成 TODO.md 里的任务，全部完成前不要停」
3. 点「启动」。窗口关掉也没关系——会缩到系统托盘，任务照跑
4. 界面默认中文；点工具栏「EN」切英文（英文界面下按钮显示「中文」）。运行中的监控不受影响，新日志跟随新语言

## 托盘常驻与开机自启（v4.3+）

- **关窗 = 缩到托盘**（默认开）：窗口隐藏、监控继续。左键点托盘图标唤回窗口，右键菜单有
  「显示窗口 / 打开日志目录 / 退出」；从托盘退出才会走完整收尾（停监控、刷日志）。
- **开机自启**（默认关）：状态栏勾选即时生效——Windows 写 HKCU `Run` 键，macOS 写 LaunchAgent plist，
  Linux 写 XDG `.desktop`；只动当前用户，不需要管理员权限。
- 两项都存进 `config.json`（`close_to_tray`、`autostart`）。托盘需要 `pystray` + `Pillow`；
  缺失时开关置灰，其它功能不受影响。

首次启动自动生成 `config.json`（已被 .gitignore 忽略）。Windows 上它就放在 `watchdog_app.pyw` 旁边；
macOS 上写到 `~/Library/Application Support/Watchdog/config.json`、日志写到 `~/Library/Logs/Watchdog/`
（Linux 用 `$XDG_DATA_HOME/Watchdog/`）——因为程序目录可能是只读的 app bundle。脚本旁边已有的
`config.json` 会在首次启动时自动迁移过去。想看异常栈就用 `python watchdog_app.pyw` 代替 `pythonw`。

## 两种模式

### 托管模式——进程归它管

它自己拉起 CLI（`claude -p` / `codex exec`），任务经 stdin 传入，逐行流式读输出，命中可重试错误就用
`--resume` 续跑。

适合：无人值守的批量任务、通宵重构、任何「点了启动就走人」的活。

### 盯会话模式——你开，它候着（仅 Claude）

你自己在终端里跑 Claude Code，看门狗轮询你的会话 JSONL，只有在会话死得够久、CLI 明显已经放弃时才接管。

适合：你可能会离开的交互式工作——它替你兜底，但不会抢走你正在敲的那个会话。

| | 托管模式 | 盯会话模式 |
|---|---|---|
| 谁启动 CLI | 看门狗 | 你自己 |
| 支持引擎 | `claude`、`codex` | `claude` |
| 触发续跑 | 任意可重试错误 | 会话已死（最后一条是 `api_error`） |
| 双写会话风险 | 无 | 由「接管静默」门槛兜住 |

![监控项配置](docs/screenshot-dialog.png)

![主界面：一行一个任务，可分别启停](docs/screenshot-main.png)

工具栏一键切换中英文——窗口标题、按钮、列名、日志、报错解释全部即时跟随：

![英文界面](docs/screenshot-main-en.png)

## 会话发现

工具栏的「会话发现」扫描 `~/.claude/projects` 下所有项目的全部会话文件——不只监控中的。
每行显示真实项目路径（从会话自己的 `cwd` 还原）、简介（该会话第一条用户输入）、会话号、
最后写入时间，以及分列的 token 用量：**输入** / **输出**，其中输入再拆成 **缓存命中**（读
缓存）与 **未命中**（新输入 + 写缓存）；全部 assistant 消息 `usage` 求和，单位万、四舍五入
保留 1 位小数。扫描在后台线程跑，窗口不卡；点列头排序。双击一行（或点「转为监控项」）可把
该会话一键转成锁定会话的盯会话监控项。

![会话发现](docs/screenshot-sessions.png)

## 配置项

界面字段一一对应，示例见 [`config.example.json`](config.example.json)。

| 字段 | 说明 | 默认值 | 取值范围 |
|---|---|---|---|
| `engine` | CLI 引擎 | `claude` | `claude` / `codex` |
| `mode` | 模式 | `managed` | `managed`（托管）/ `watch`（盯会话） |
| `proj_dir` | 项目目录（CLI 的工作目录） | 空 | — |
| `task` | 托管模式的任务描述（stdin 传入） | 空 | — |
| `session_id` | 锁定目标会话；空 = 最新会话 | 空 | — |
| `interval` | 巡检间隔（秒） | 60 | 10–3600 |
| `max_retry` | 单次触发的最大续跑次数 | 30 | 1–200 |
| `cooldown` | 同一卡死状态的冷却（秒） | 300 | 30–3600 |
| `stale` | 兜底静默门槛（秒），仅在读不到 CLI 重试状态时生效，0 = 立即接管 | 120 | 0–3600 |
| `backoff` | 首次续跑前的退避等待（秒） | 60 | 10–3600 |
| `backoff_max` | 单次等待上限（每次 ×2 封顶） | 300 | ≤ 7200 |
| `skip_perm` | 跳过 CLI 的权限确认 | `true` | 见下方安全提示 |
| `err_patterns` | 额外错误正则（不分大小写），命中即续跑 | `[]` | 合法正则 |

全局：`auto_restore`（启动时恢复上次运行，默认关）、`notify`（事件气泡，默认开）、`lang`（界面语言
`zh` / `en`，默认 `zh`）、`resume_zh` / `resume_en`（续跑语句——每次续跑发给 CLI 的那句话，中英文各存一条、
按当前界面语言取用，默认「继续」 / `"continue"`，留空恢复默认；监控项编辑对话框左下的
「续跑语句」可编辑）。上表 6 个数值参数的默认值可在同一对话框的「默认值」里全局自定义，
存到 `config.json` 的 `defaults` 键，只影响之后新建的监控项（已有监控项保持原值）。

> [!WARNING]
> `skip_perm` 对应 `claude --dangerously-skip-permissions` /
> `codex --dangerously-bypass-approvals-and-sandbox`。无人值守时意味着 CLI 可以**不经确认执行任何命令**。
> 只对可信项目使用；关掉它，代价是 CLI 可能卡在权限确认上永远等不到人。

## 工作原理

难点从来不是「遇到 429 就发继续」，而是**别把「继续」写进错的会话**、别让两个进程抢同一个文件。三件事撑住了它：

**1. 会话锁定。** 续跑一律 `--resume <会话ID>`，ID 在触发那一刻解析并钉死，绝不用 `--continue`。
`--continue` 的语义是「这个目录里最新的会话」——而一次退避可能长达 30 分钟，这期间你在另一个标签页随手
开的新会话就成了「最新」。看门狗钉死 ID，续的永远是那个卡住的对话。

**2. 读 CLI 自己写下的重试状态**（v4.0，v4.1 加固）。最后一行是 `api_error` ≠ CLI 已经放弃——它内部还在重试，
文件在这段时间里本来就不增长。接管太早就是两个进程同写一个会话。看门狗不再靠"文件静默了多久"去猜，
而是直接读 CLI 写进会话文件的东西：每条 `api_error` 都带 `retryAttempt` / `maxRetries` / `retryInMs`。
`attempt < maxRetries` 就是还在重试——绝不插手，一直等到它自己给的截止时间（`mtime + retryInMs + 2s`）；
只有重试次数用尽、且放弃消息已经写出，才立刻接管。`stale` 静默门槛保留，作为读不到这些字段
（老版本 CLI）时的兜底。

v4.1 把这套判定改成**单一截止时间**，不再无限期等待：CLI 若在写放弃消息前崩溃，看门狗不会因此永远不接管
（等待有上限，静默超过截止时间即接管）；`retryInMs` 只等一次，不再在巡检和续跑里各等一遍；
字段不完整（比如只有 `retryAttempt`、缺 `maxRetries`）时回退 `stale` 门槛，而不是直接接管。
卡死判定本身也修了：只看**最后一条真实记录**——已恢复的会话不会再被更早的历史报错误判成卡住，
`<synthetic>` 消息必须带 `isApiErrorMessage: true` 才算报错。

**3. 按进程树杀。** Windows 上 npm 的 `claude.cmd` 只是 shim，真正的进程树是 `cmd.exe → node.exe`。只
terminate shim 会留下孤儿 `node` 继续写会话、继续攥着 stdin 句柄。看门狗用
`taskkill /PID <pid> /T /F`。macOS / Linux 上子进程起在独立进程组（`start_new_session`），
用 `killpg` 整组杀，道理一样。

另外两点值得知道：

- **进度来自会话文件，不来自 stdout。** `claude -p` 在结束前不打印任何过程，所以看门狗直接尾随 CLI 正在写的
  JSONL，翻译成 `[进展]` 日志（助手说了什么、调了什么工具）。30 秒心跳 + 结束汇总。
- **`[重发]` ≠ `[执行]`。** CLI 内部重发失败的 HTTP 请求不产生用户消息；看门狗每次续跑都是**新起一个 CLI
  进程**，对话里恰好多一条「继续」。日志用两个标签区分，避免误判。

## 卡死判定细节

读会话文件（`~/.claude/projects/<编码路径>/<uuid>.jsonl`）**末尾 128KB**，最后一条**真实**记录含
`"subtype":"api_error"`，或为带 `isApiErrorMessage: true` 的 `<synthetic>` 合成消息，即判定卡死。
记账行（`last-prompt`、`cost-state`）会被跳过，不会挡住下面的报错——但它们也**不会终止扫描**：
只有最新那条真实记录说了算。如果它是正常回复，会话就是健康的，哪怕文件更上面还堆着一串报错
（v4.1 修复；此前版本会越过已恢复的回复继续往前扫，可能给已经在正常工作的会话误发「继续」）。

错误分类：

| 输出命中 | 动作 |
|---|---|
| `429` / `TooManyRequests` / `tpm` / `rpm` / `rate limit` / `quota` | 退避后续跑 |
| 你配置的任意 `err_patterns` | 退避后续跑 |
| `401` / `Unauthorized` / `invalid key` | 停止——重试修不好凭据 |
| 其他 | 记录退出码，结束本轮 |

退避从 `backoff` 开始每次 ×2，封顶 `backoff_max`（`60 → 120 → 240 → 300 → 300 …`）。

## 和其他方案的区别

| | 监控 agent | 自动续跑 | 支持 Codex | 桌面界面 | 自定义错误规则 |
|---|---|---|---|---|---|
| [abtop](https://github.com/graykode/abtop) | ✅ | ❌ | ✅ | TUI | ❌ |
| [autoclaude](https://github.com/henryaj/autoclaude) | ✅ | ✅ | ❌ | ❌ | ❌ |
| [cux](https://github.com/inulute/cux) | ✅ | ✅（切账号） | ❌ | ❌ | ❌ |
| **AgentWatchDog** | ✅ | ✅ | ✅ | ✅ | ✅ |

看板告诉你它死了，看门狗把它救回来。

## 已知限制

直说，因为你一定会撞上：

- **macOS / Linux 支持是 v4.0 新加的，v4.1 做了一轮加固，但仍然没在真机上验证。**
  v4.1 修掉了审查中发现的平台缺陷：续跑目标不再靠 `getctime`（Unix 上它是 inode 变更时间，
  会钉错会话）、GUI 启动时补齐 Homebrew / npm / nvm 的 PATH 让 `claude` / `codex` / `node` 真的找得到、
  配置与日志改写用户数据目录、单实例改用每用户 Unix socket 而不是整机共享的 TCP 端口、
  `Cmd+Q` 走和关窗口同一套清理。真机仍未测——如果程序找不到会话，先跑 `ls ~/.claude/projects`
  核对目录名与编码后的项目路径是否一致。会话定位另外加了「按会话文件里记录的 `cwd` 反查」兜底。
- **没有打包好的 `.app`、没有签名、没有 Dock 图标。** 直接 `python3 watchdog_app.pyw` 跑；
  窗口图标有，Finder/Dock 图标没有。
- **没有「用户正在敲这个会话」的检测。** 静默门槛是低成本缓解，不是真解——彻底解决需要进程级归属判断。
- **托盘和自启是可选能力。** 托盘依赖 `pystray` + `Pillow`；macOS LaunchAgent 与 Linux XDG 自启
  已实现但未真机验证（Windows 路径已实测）。部分 Linux 桌面不支持托盘气泡通知，会静默降级。
- **统计重启归零。** 没历史，日志也没保留天数策略。
- **只读尾部**（每次 128KB，非增量）——盯几个没问题，盯十几个就有 I/O 浪费。
- **盯会话模式仅 Claude。** Codex 不暴露可读的会话文件。

## 开发

```bat
python -m py_compile watchdog_app.pyw     :: 语法检查
python watchdog_app.pyw --selftest        :: 构建主窗口 + 对话框 + 双语切换重建，约 2 秒自动退出
```

约 3900 行，四层结构：工具函数层 / `Watchdog` 类（每监控项一个实例，daemon 线程）/ `MonitorDialog` /
`App`（主窗口）。worker 线程经日志队列 + `after(200ms)` 泵回 tkinter 主线程，后台线程不直接碰 Tk；
托盘图标的回调同样只往 `_act_q` 队列放命令，由主线程统一执行。
单实例保护在 Windows 上占用 `127.0.0.1:47812`（可用 `WATCHDOG_PORT` 改端口），macOS / Linux 上改用
数据目录下的每用户 Unix socket。所有用户可见文案走 `tr(中文, English)` 在产出点取值，
切语言 = 写盘 + `_rebuild_ui()` 整树重建界面（数据与日志缓冲不动）。

架构分层、v3.1–v4.3 演进记录、踩坑与实测结论见 [开发笔记](docs/IMPLEMENTATION.md)。

## License

MIT
