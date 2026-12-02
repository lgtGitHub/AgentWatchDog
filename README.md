# AgentWatchDog（看门狗）

![License](https://img.shields.io/badge/license-MIT-green.svg)
![Python](https://img.shields.io/badge/python-3.8%2B-blue.svg)
![Platform](https://img.shields.io/badge/platform-Windows-lightgrey.svg)

> Windows 桌面看门狗：盯住你的 Claude Code / Codex CLI 会话，限速卡死时自动续跑，人不在电脑前任务也不断线。

![主界面](docs/screenshot-main.png)

## 这是什么

用 Claude Code / Codex CLI 跑长任务（大规模重构、批量迁移、通宵跑改造）时经常遇到：

- **429 限速**：账号每分钟 token 用量超了，CLI 报错停下，等你回来手动发一句「继续」；
- **API 报错**：网络抖动、配额用满，会话最后一行是 `api_error`，任务卡死；
- **人不在**：任务半夜停了，第二天早上才发现一整晚白等。

看门狗就是为这个场景写的，提供两种用法：

- **托管模式**：任务由它拉起无头 CLI 进程（`claude -p` / `codex exec`），逐行流式读输出，命中限速自动退避、自动发「继续」；
- **盯会话模式**（仅 Claude）：你自己在终端里跑 Claude Code，它按巡检间隔轮询你的会话文件，识别卡死后自动接管续跑。

纯 Python 标准库实现（GUI 用 tkinter），**单文件、无第三方依赖**，克隆下来就能跑。

## 功能特性

- **双引擎**：支持 Claude Code（`claude`）与 Codex CLI（`codex`），npm 全局安装即可被自动发现
- **两种模式**
  - **托管模式**：任务描述经 stdin 传给 CLI（规避 Windows cmd 引号转义），无头运行、流式读输出、限速自动退避续跑
  - **盯会话模式**（仅 Claude）：轮询 `~/.claude/projects` 下的会话 JSONL 文件，识别卡死并自动接管
- **多监控项并行**：每项独立的引擎 / 项目目录 / 模式 / 目标会话 / 参数，互不影响，可分别启停
- **会话锁定**：续跑一律 `--resume <session_id>` 钉死目标会话，不会串到同目录里更新的会话
- **接管静默门槛**：CLI 还在自己内部重试时先不插手，避免两个进程同时写一个会话
- **进程树级停止**：`taskkill /PID <pid> /T /F` 按树终止，不留孤儿 node 进程
- **实时进度**：直接跟随会话文件，把「助手说了什么 / 调了什么工具」翻译成日志；30 秒心跳 + 结束汇总（用时 / 会话增长 / 动作数）
- **自定义错误规则**：不止 429——每个监控项可配多条正则（如 `Overloaded`、`529`、`ECONNRESET`），CLI 输出或会话报错命中任一条就按同款退避流程自动续跑
- **人话报错**：429 →「账号每分钟的 token 用量超了（429 限流），不是程序出错」；401 → 提示检查 API Key / 登录状态 / 代理
- **桌面级体验**：列排序、右键菜单、日志四维过滤（按监控项 / 关键字 / 只看异常 / 原始输出）、右下角事件气泡、高 DPI 不模糊、单实例保护

![监控项配置](docs/screenshot-dialog.png)

## 环境要求

- Windows 10 / 11
- Python 3.8+（需带 tkinter，官方安装包默认带）
- Claude Code CLI 或 Codex CLI（npm 全局安装）：

```bash
npm install -g @anthropic-ai/claude-code   # claude
npm install -g @openai/codex               # codex
```

## 快速开始

```bat
git clone https://github.com/lgtGitHub/AgentWatchDog.git
cd AgentWatchDog
pythonw watchdog_app.pyw
```

- 用 `pythonw` 无控制台窗口运行；调试时用 `python watchdog_app.pyw` 能看到异常栈
- 首次启动自动生成 `config.json`（已被 .gitignore 忽略，不会提交）；点工具栏「添加」建第一个监控项即可
- 想开机双击运行：新建桌面快捷方式，目标填 `pythonw <仓库路径>\watchdog_app.pyw`，起始目录填仓库路径，图标选 `watchdog.ico`

## 两种模式详解

### 托管模式（claude / codex）

任务由看门狗启动的 CLI 进程执行：

1. 在「任务描述」里写下要跑的活（如「继续完成 TODO.md 里的任务，全部完成前不要停」）
2. 点启动后，看门狗在「项目目录」下拉起无头 CLI：`claude -p`（或 `codex exec`），任务经 stdin 传入
3. 输出逐行流式写进日志；命中限速（429 / rate limit 等）或自定义错误规则 → 退避等待 → 自动发「继续」续跑同一会话
4. 401 等认证错误不会盲目重试，直接报错停止——这种情况重试没有意义

### 盯会话模式（仅 Claude）

你自己在终端里用 Claude Code 干活，看门狗在旁边盯梢：

1. 不填任务描述，引擎选 claude、模式选「盯会话」
2. 每轮巡检查会读项目目录对应会话文件的末尾 128KB，最后一条真实记录是 `api_error` 或 `<synthetic>` 合成消息即判定卡死（记账行如 `last-prompt` / `cost-state` 会被跳过，不会挡住报错）
3. 判定卡死后先过「接管静默」门槛（默认 120 秒）——报错太新说明 CLI 可能还在自己重试，先不插手
4. 静默期满仍卡死 → 用 `--resume <id>` 精确续跑那个会话，发的指令就是一句「继续」

「目标会话」留空 = 盯项目目录里最新的会话；也可以从下拉里锁定指定会话。

![运行日志](docs/screenshot-logs.png)

## 配置项说明

每个监控项的字段（界面上一一对应，示例见 [config.example.json](config.example.json)）：

| 字段 | 说明 | 默认值 | 取值范围 |
|---|---|---|---|
| `engine` | CLI 引擎 | `claude` | `claude` / `codex` |
| `mode` | 模式 | `managed` | `managed`（托管）/ `watch`（盯会话） |
| `proj_dir` | 项目目录（CLI 的工作目录） | 空 | — |
| `task` | 托管模式的任务描述（stdin 传入） | 空 | — |
| `session_id` | 锁定的目标会话；空 = 最新会话 | 空 | — |
| `interval` | 巡检间隔（秒） | 60 | 10–3600 |
| `max_retry` | 单次触发的最大续跑次数 | 30 | 1–200 |
| `cooldown` | 同一卡死状态的冷却（秒），防止反复触发 | 300 | 30–3600 |
| `stale` | 接管静默门槛（秒），0 = 立即接管 | 120 | 0–3600 |
| `backoff` | 首次续跑前的退避等待（秒） | 60 | 10–3600 |
| `backoff_max` | 单次等待的上限（每次 ×2 封顶） | 300 | ≤ 7200 |
| `skip_perm` | 跳过 CLI 的权限确认 | `true` | 见下方安全提示 |
| `err_patterns` | 自定义错误正则（数组，每条不分大小写），命中即自动续跑；与内置 429 叠加生效 | `[]` | 合法正则 |

全局选项：`auto_restore`（启动时恢复上次运行，默认关）、`notify`（事件气泡提醒，默认开）。

**安全提示**：`skip_perm` 对应 `claude --dangerously-skip-permissions` / `codex --dangerously-bypass-approvals-and-sandbox`，意味着无人值守时 CLI 可以**不经确认执行任何命令**。只对可信项目使用；不放心就关掉它，代价是 CLI 可能卡在权限确认上等不到人。

## 工作原理

- **会话文件定位**：Claude Code 的每个会话是 `~/.claude/projects/<编码路径>/<session-uuid>.jsonl`，编码规则 = 把项目绝对路径里所有非字母数字字符替换成 `-`（注意 `_` 会变 `-`）
- **卡死判定**：读会话文件末尾 128KB，最后一条真实记录含 `"subtype":"api_error"`（服务端报错事件）或 `<synthetic>`（CLI 展示错误用的合成消息）
- **错误分类**：`429 / TooManyRequests / tpm/rpm / rate limit / quota` 或自定义 `err_patterns` 任一条 → 退避重试；`401 / Unauthorized / invalid key` → 不重试直接停（盯会话模式跳过接管）；其他 → 记录退出码结束本轮
- **退避策略**：首次等待 `backoff` 秒，之后每次 ×2，封顶 `backoff_max`；续跑成功的条件是输出不再命中限速特征和自定义规则
- **防串台三件套**（详见[开发笔记](docs/IMPLEMENTATION.md)）
  1. 触发续跑时把卡住会话的 session id 钉死，一律 `--resume <id>`，不用 `--continue`（后者会续到"目录里最新"的会话）
  2. 接管静默门槛：报错太新（CLI 还在自己内部重试）时先等，避免双进程同写一个会话
  3. 停止按进程树杀：npm 的 `claude.cmd` 只是 shim，真正的进程树是 `cmd.exe → node.exe`，只 terminate shim 会留下孤儿 node 继续写会话
- **实时进度**：`claude -p` 在结束前不打印过程，所以看门狗直接读它正在写的会话 JSONL，边跑边翻译成 `[进展]` 日志

> 一个容易误解的点：「Claude 内部重发」≠「看门狗发继续」。CLI 进程内部把失败的请求重发 N 次不产生用户消息；看门狗每次续跑都是**新起一个 CLI 进程**，对话里恰好多 **1 条**「继续」。日志里用 `[重发]` / `[执行]` 两个标签区分。

## 已知限制

- 无「用户正手动开着这个会话」的检测——只有静默门槛做低成本缓解，彻底解决需要进程级归属判断
- 巡检每次读末尾 128KB，未做增量读取（长时间盯盘有一定 I/O）
- 无托盘常驻 / 开机自启；统计重启归零；单次 CLI 无超时
- 退避倍数固定 ×2；日志无保留天数策略
- **Windows 专属**：进程管理用了 `taskkill` / `tasklist`，暂不支持 macOS / Linux

更多细节（架构分层、v3.1–v3.6 演进记录、踩坑与实测结论、路线图）见 [docs/IMPLEMENTATION.md](docs/IMPLEMENTATION.md)。

## 开发

```bat
python -m py_compile watchdog_app.pyw          # 语法检查
python watchdog_app.pyw --selftest             # 构建主窗口 + 对话框，1.5 秒自动退出
```

- 主程序约 2100 行，四层结构：工具函数层 / Watchdog 类（每监控项一个实例，daemon 线程）/ MonitorDialog / App（主窗口）
- worker 线程经日志队列 + `after(200ms)` 泵回 tkinter 主线程，规避线程安全问题
- 重新生成图标：`icon_source.png` 出发，Pillow 片段见[开发笔记](docs/IMPLEMENTATION.md)
- 单实例保护占用 `127.0.0.1:47812`，可用环境变量 `WATCHDOG_PORT` 改端口（调试用）

## License

MIT
