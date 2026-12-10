# 看门狗 — 实现说明

> 当前版本 v4.3（2026-12-10）。应用对外名称已简化为「看门狗」（原「AI 编程助手看门狗」）。
> v3.1 修复"目标会话下拉只有一个选项"；v3.2 重构界面并修复一批逻辑缺陷；
> v3.3 改造日志（运行期实时进度 + 人话措辞）；v3.4 分清"Claude 内部重发"与"看门狗发继续"，
> 退避参数进界面，锁定会话改用 `--resume <id>` 精确续跑，气泡停留延长到 10 秒；
> v3.5 修三个"串台级"bug（node 孤儿/续跑串台/CLI 自重试期被插手），新增接管静默门槛；
> v3.6 错误监测规则化——自定义错误正则（不止 429）、认证错误跳过接管、日志落盘批量化；
> v3.7 中英双语界面（工具栏一键切换 + 整树重建）+ 自定义续跑语句（中文默认「继续」、英文默认 "continue"）。
> v3.8 会话发现——扫全部会话 + 每会话 token 消耗统计（单位万，1 位小数），一键转盯会话监控项。
> v3.9 会话发现细化——token 拆 输入/输出/缓存命中/未命中 分列 + 「简介」列（首条用户输入），按钮去省略号。
> v4.0 接管判定改读 CLI 重试状态（retryAttempt/maxRetries/retryInMs）+ 支持 macOS / Linux。
> v4.1 修复 v4.0 引入的误判与静默时间偏差，并补齐 macOS 的会话锁定 / CLI 环境 / 可写目录。
> v4.2 「运行参数 / 等待与静默」新增可自定义的全局默认值。
> v4.3 托盘常驻（关窗缩到托盘、监控继续跑）+ 开机自启（Windows/macOS/Linux）。
> 优化前请先读本文件末尾的"验证过的关键事实"，避免改坏实测可用的逻辑。

## v4.3 更新摘要（托盘常驻 + 开机自启）

**需求**：程序需要长期挂着盯会话，关掉窗口不应该把监控一起关掉；同时希望开机后自动运行。

| 功能 | 实现 |
|---|---|
| 托盘常驻 | 状态栏新增「关闭时最小化到托盘」（默认开）。点 X 只 `withdraw()` 窗口并保存配置，监控线程继续跑；托盘图标左键/双击唤窗，右键菜单「显示窗口 / 打开日志目录 / 退出」 |
| 托盘依赖 | `pystray` + `Pillow`；做成可选依赖——缺失时开关置灰、启动写一条警告日志，主界面与监控不受影响。图标优先复用 `watchdog.png` / `watchdog.ico`，都没有则画占位图 |
| 真正退出 | 只有托盘菜单「退出」（以及 macOS Cmd+Q）走完整 `_quit()`：保存配置 → 停全部监控并等线程 → 刷日志 → 停托盘 → 销毁窗口。Cmd+Q 不能再走 `_on_close`，否则会变成"缩托盘" |
| 跨线程 | 托盘在独立线程跑消息循环，回调只往 `app._act_q` 放 `activate` / `open_logs` / `quit`，由主线程 `_pump_activation()` 统一执行，和单实例唤窗走同一条通道 |
| 开机自启 | 状态栏新增「开机自启」（默认关），切换即时生效；Windows 写 HKCU `...\CurrentVersion\Run`，macOS 写 `~/Library/LaunchAgents/com.watchdog.autostart.plist` 并 `launchctl load`，Linux 写 `~/.config/autostart/Watchdog.desktop`。只动当前用户，不需管理员 |
| 自启命令 | 源码运行用 `pythonw.exe` 而非 `python.exe`（开机不弹黑窗）；打包运行直接指向 exe。配置里为 true 时启动后补一次启动项，用户手删也能自愈 |
| 持久化 | `config.json` 新增 `"close_to_tray"`、`"autostart"` 两个键，缺省值 true / false；语言切换重建托盘菜单以跟随中英文 |

**验证**：`py_compile` + `--selftest` 通过；模块级验证 `tray_available()` 为真、自启命令指向 pythonw + 本脚本；
Windows 实测注册表开启→写入正确命令、关闭→条目消失（测试前无条目，无需还原）；
托盘实测 `start()` 后线程存活、`_on_close()` 后窗口进入 `withdrawn` 且未被销毁，`_quit()` 正常收尾。

**未覆盖**：macOS LaunchAgent / Linux XDG autostart 仅源码级实现，未真机验证；托盘气泡通知在部分 Linux 桌面环境可能不支持（已静默降级）。

## v4.2 更新摘要（可自定义默认参数）

**需求**：新建监控项时，「运行参数 / 等待与静默」里的 6 个数值总要手工改一遍。希望默认值本身可配置。

| 项 | 说明 |
|---|---|
| 存储 | 全局 `DEFAULTS` dict，持久化到 `config.json` 的 `"defaults"` 键；缺省时回退内置值 60/30/300/60/300/120 |
| 入口 | 监控项编辑对话框底部新增「默认值」按钮（与「续跑语句」并列），打开 `DefaultsDialog` |
| 范围 | 只影响**以后新建**的监控项（`default_monitor()` 预填），已有监控项与当前正在编辑的对话框均不受影响 |
| 校验 | 复用与各字段一致的边界；`backoff <= backoff_max`；任一项非法则整份配置忽略、回退内置值，不让坏配置进内存 |
| 国际化 | 中英双语，跟随工具栏语言切换；「恢复内置」可一键还原出厂值 |

**验证**：模块导入 + 逻辑回归通过——合法配置可加载并预填、非法值/越界/`backoff>backoff_max` 全部拒绝、坏配置回退内置、`default_monitor(显式参数)` 仍优先于默认值；`py_compile` 通过。

## v4.1 更新摘要（修复 v4.0 回归 + macOS 加固）

**背景**：v4.0 为"顺手采集重试状态"改成了从文件尾一路往前扫，导致历史报错覆盖后续正常回复；
同时 `retryInMs` 在判定阶段和首次退避阶段各等一遍，"静默 N 秒"实际偏差很大。

| # | 问题 | 修复 |
|---|---|---|
| 1 | `claude_stuck()` 一直往前扫，`api_error → 正常 assistant` 仍判"卡住"（v3.9 不会） | 只看**最后一条真实记录**：它不是报错就立刻返回"没卡住"，历史错误不再算数；为放弃消息回溯重试状态时，遇到正常记录即停 |
| 2 | `<synthetic>` 一律当报错 | 必须 `isApiErrorMessage=True` 才算；该字段为 `false`（如 "No response requested."）是正常收尾。字段缺失时仅在文本像报错时才认 |
| 3 | `attempt < maxRetries` 永不接管（CLI 崩溃就永久放空） | 改成**单一截止时间**：`deadline = mtime + retryInMs + 2`（上限 `RETRY_HOLD_CAP=900s`），`hold = deadline - age`，超时即接管 |
| 4 | `retryInMs` 被等两次 | 判定阶段已等过，`loop_watch` 不再把它当 `first_wait` 传给 `_continue_loop` |
| 5 | 字段不完整（有 `retryAttempt` 缺 `maxRetries`）直接接管 | 三个字段齐全才信，否则回退 `stale` 静默门槛 |
| 6 | 命中静默门槛后还要白等一整个巡检间隔 | 睡眠缩短到截止点（`next_sleep = min(interval, hold+0.5)`），冷却期同理 |
| 7 | `gave_up=True` 仍走首次退避 | 新增 `immediate=` 参数，CLI 已确认放弃时第一次续跑不等待 |
| 8 | 停止竞态：`stop()` 读到 `_proc=None` 返回，工作线程随后仍启动进程 | 持锁启动前复查 `stop_evt`，已停止则不再 `Popen` |
| 9 | Unix 进程组：组长退出就返回，node 后代可能残留 | 先存 `pgid`，SIGTERM 后确认**整组**清空，宽限期满仍有残留则整组 SIGKILL |
| 10 | macOS 用 `getctime` 判断新会话（Unix 的 ctime 是元数据时间） | 改为"启动前会话 id 快照 → 新增差集"，并校验会话内 `cwd` 属于本项目 |
| 11 | Finder / Dock 启动时找不到 CLI 或 node | `cli_env()` 补 Homebrew / npm / nvm 等目录，`find_cli` 与 `Popen(env=)` 都用它 |
| 12 | 配置/日志写死在程序目录，打包或只读安装即丢，且写失败静默 | macOS 走 `~/Library/Application Support/Watchdog` 与 `~/Library/Logs/Watchdog`（Windows 保持原位），旧配置自动迁移；写失败改为报错提示；配置改原子写 |
| 13 | 会话目录"前缀模糊匹配"实为全等比较 | 改为多编码变体精确匹配 + 按会话内 `cwd`（realpath + Unicode 规范化）反查 |
| 14 | 固定 TCP 端口做单实例，多用户 / 端口被占即误判 | macOS / Linux 改用用户数据目录下的 Unix domain socket，并加握手校验 |
| 15 | socket 线程直接调 `Tk.after` | 改为只写 `queue.Queue`，主线程 `_pump_activation()` 取出后 `activate()` |
| 16 | 其它 macOS 适配 | Cmd+Q / Dock 退出接 `tk::mac::Quit` → `_on_close`；Control+左键呼出右键菜单；路径显示不再强转反斜杠；字体按平台选（不再硬写 Segoe UI）；最小窗口尺寸不再超过屏幕；配置里的项目目录在本机不存在时启动即提示 |

**验证**：`claude_stuck` 8 个回归样例全通过；接管时机 7 个边界（仍在重试 / 重试耗尽 / 已放弃 / 字段不全 / 无状态 × 静默时长）全通过；停止竞态、`immediate`、会话钉死、`cwd` 反查均已用临时样例验证；`--selftest` 通过。

**未覆盖**：macOS 真机仍未实测（本轮全部为源码级修复 + 单元级回归）。

## v4.0 更新摘要（重试状态判定 + 跨平台）

**背景**：v3.5 引入的"接管静默门槛"是**猜测**——靠"文件多久没动"推断 CLI 还在不在重试。
实测发现 CLI 每次内部重发都在会话文件里写明了状态（`retryAttempt` / `maxRetries` /
`retryInMs` / `source`），这是确定信号。旧逻辑有两个方向的错误：
① `stale=120` 时，文件恰好 120 秒没动就接管，可能撞进它的重试窗口（双进程同写）；
② 更糟的是文件如果**早就静止**（比如隔夜会话 age 十几小时），`age > stale` 直接放行，
哪怕它此刻正 attempt=7/10 在重试。

**真实数据（17000+ 条 api_error 记录统计）**：

| retryAttempt | retryInMs 实测 | 说明 |
|---|---|---|
| 1 | 500~625ms | 首轮快速重试 |
| 2 | 1000~1250ms | |
| 3 | 2000~2499ms | |
| 4 | 4000~5000ms | |
| 5 | 8001~9999ms | |
| 6 | 16001~19984ms | |
| 7~10 | **32007~39998ms** | 封顶约 36~40 秒 |

`maxRetries` 恒为 10；`attempt=10` 之后会紧跟一条 `<synthetic>` 放弃消息（进程退出）。

| # | 变更 | 说明 |
|---|---|---|
| 1 | `_sess_retry_state()` | 从 api_error 记录取 `(retryAttempt, maxRetries, retryInMs, source)`；非 api_error 返回 None |
| 2 | `claude_stuck()` 返回四元组 | 第三个值是重试状态，第四个 `gave_up` 表示"已用尽重试并写出放弃消息"。最后一条是 `<synthetic>` 时要继续往前扫才能拿到状态——它自己不带重试字段 |
| 3 | 判定优先级 | `attempt < maxRetries` → **绝不插手**（等 `retryInMs + 2s`）；`attempt >= maxRetries` 且无放弃消息 → 等 `retryInMs + 5s - age`；已写出放弃消息 → **立刻接管**；读不到状态 → 退回 `stale` 静默门槛 |
| 4 | 首次退避抬升 | `_continue_loop(first_wait=)`：配置的 `backoff` 短于服务端 `retryInMs` 时抬到后者，避免续跑撞进重试窗口（实测第 7 次要等 36s，而 backoff 常配 30s）。只影响第一次 |
| 5 | 界面文案 | 「接管静默(秒)」改名「兜底静默(秒)」——它现在只在读不到重试状态时生效 |
| 6 | macOS / Linux 支持 | `find_cli` 不再写死 `.cmd`（Unix 是无扩展名 shim）；新增 `open_path()` 封装 `os.startfile` / `open` / `xdg-open`；进程树杀改 `start_new_session` + `killpg`；`encode_project` 兼容 Unix 路径；`claude_session_dir` 加前缀模糊匹配兜底；窗口图标非 Windows 走 PNG |

**无新增配置项**；存量配置行为兼容：读不到重试状态时仍按 `stale` 走 v3.9 逻辑。

**跨平台注意**：
- 编码规则未在 Unix 上实机验证（`/home/u/p` → `-home-u-p`），所以 `claude_session_dir` 加了
  兜底：精确目录不存在时，按 `rstrip("-")` 相等在 `~/.claude/projects` 下模糊匹配。
- 进程组：Unix 下必须 `start_new_session=True` 才能用 `killpg` 杀整树，否则只杀到 shim。
- `enable_dpi_awareness()` 早退 `os.name != "nt"`，无需改动；`AppUserModelID` 同理。

## v3.9 更新摘要（会话发现细化）

**背景**：v3.8 的会话发现只有一列「Token消耗」四项混加，看不出输入/输出占比，也看不出
缓存命中情况；同时每行没有内容简介，只有一个会话号很难认出是哪次对话；按钮文案结尾的
「…」省略号观感不佳（容易看成文字被截断）。

| # | 变更 | 说明 |
|---|---|---|
| 1 | token 四列拆分 | `session_token_usage()` 取代 `session_token_total()`，返回 `(输入, 输出, 命中, 未命中)`：输入 = 新输入 + 写缓存 + 读缓存；输出 = `output_tokens`；命中 = 读缓存（`cache_read_input_tokens`）；未命中 = 新输入 + 写缓存。合计 = 输入 + 输出，与 v3.8 的四项求和口径完全一致；字节预筛 / 只认 assistant / 跳过 `isApiErrorMessage` 原样保留 |
| 2 | 「简介」列 | `session_brief(path)`：读文件头 512KB，取第一条真实用户输入的 `text`（跳过 `isSidechain` / `isMeta`、`<` 或 `[` 开头的命令与系统提醒、`Caveat` 开头的本地命令提示），空白折叠后 `clip_text` 截 80 字；取不到留空。列宽 230，与「项目」列同 stretch |
| 3 | 表格与合计 | 列扩成 项目 / 简介 / 会话 / 最后写入 / 输入 / 输出 / 命中 / 未命中 / 合计 九列，默认窗口 780→940；排序键新增 brief（小写比较）与四个用量列（按数值），`UKEY` 映射 usage 下标；扫描完成后底部合计行给四项聚合 |
| 4 | 去省略号 | 全部按钮 / 菜单文案去掉结尾「…」：会话发现、续跑语句、转为监控项、浏览、编辑、复制为新监控。会话号截断的 `sid[:8] + "…"` 与 `clip_text` 尾缀属于内容截断语义，保留；「扫描中…」是进行时提示，保留 |

**无新增配置项**；扫描口径与线程模型不变。验证：`python watchdog_app.pyw --selftest` +
九列逐一排序（升降两击）无异常、各列领头会话不同（排序键独立生效）。

## v3.8 更新摘要（会话发现）

**背景**：对标 abtop 差距清单 T1 的方向①——活跃会话自动发现。此前想盯一个已有会话，
只能在监控项对话框里翻"最近 30 条"下拉；跨项目俯瞰（哪个项目有哪些会话、各花了多少
token）完全没有入口。本次先做"发现 + token 统计"底座，一键转监控项顺手带上。

| # | 变更 | 说明 |
|---|---|---|
| 1 | 会话发现对话框 | 工具栏「会话发现…」（原「续跑语句…」的位置）打开 `SessionDiscoveryDialog`：后台线程扫 `~/.claude/projects/*/*.jsonl`（所有项目、全部会话，不只监控中的），按最后写入时间倒序逐个上屏；对话框不 `grab_set`，可与主窗口并用 |
| 2 | 每会话 token 统计 | `session_token_total()`：该会话全部 assistant 消息 `usage` 四项之和（`input_tokens` / `cache_creation_input_tokens` / `cache_read_input_tokens` / `output_tokens`）。先做 `b'"usage"' not in raw` 字节预筛再 `json.loads`——绝大多数行免解析，且对话里引用/回显过 usage 文本的行（比如让 CLI 统计 token 的会话自己）不会被误算；`isApiErrorMessage` 合成报错行不计。显示经 `fmt_wan()`：单位万、四舍五入（half-up）保留 1 位小数，`1821253 → 182.1` |
| 3 | 项目路径还原 | `session_cwd()`：从会话文件头部（前 256KB）第一条含 `cwd` 的记录取真实项目路径，列表里显示 `short_path()` 缩写；读不到（如只有 queue-operation 记账行的空壳会话）回退显示编码目录名，转监控项时日志提示手动创建 |
| 4 | 一键转监控项 | 双击一行或点「转为监控项…」：预填 盯会话模式 + 锁定该会话 id + 真实项目目录，直接弹添加监控项对话框（复用 MonitorDialog 现成的"已保存会话"占位逻辑）；无 cwd 时拒绝并在日志提示 |
| 5 | 线程模型 | 扫描线程只往 `_q`（锁保护）里塞 `(done, total, rec)`，`None` 收尾；UI 侧 `_drain()` 每 150ms 收行上屏——线程不碰任何 Tk 控件。重扫/关窗用 `_gen` 代号让旧线程自杀；对话框销毁后 `_drain` 以 `winfo_exists()` 退出，扫描线程为 daemon 自然终止 |
| 6 | 续跑语句按钮移位 | 工具栏「续跑语句…」移入监控项编辑对话框底行左侧——它是全局设置，与单个监控项无关，归拢到对话框里做成"设置入口"；`PhraseDialog(parent, app=None)` 从 MonitorDialog 打开时显式传 app，`wait_window` 后重新 `grab_set`，避免两层模态互相丢焦点 |

**无新增配置项**：token 统计是打开对话框时实时扫描，不落盘；存量配置行为不变。

**注意**：语言切换的 `_rebuild_ui` 会连带关掉会话发现对话框（Toplevel 是 root 子控件），
与其它对话框一致的既有行为。

## v3.7 更新摘要（中英双语 + 自定义续跑语句）

**背景**：仓库开源后有英文用户，界面/日志需要可切英文；且"续跑时发给 CLI 的那句话"
原先硬编码「继续」，需要支持自定义（如 "go on" / "keep going"）。

| # | 变更 | 说明 |
|---|---|---|
| 1 | 全局双语机制 | 新增模块级 `PREFS = {"lang", "resume_zh", "resume_en"}` 与 `tr(中文, English)`：所有用户可见文案（界面/按钮/列名/日志/弹窗/气泡/tip）在产出点现场 `tr()` 取值；worker 线程只读不写，切语言后新日志即时跟随 |
| 2 | 工具栏语言切换 | 工具栏新增按钮（中文界面显示「EN」、英文界面显示 "中文"），点击 = 写盘 + `_rebuild_ui()` 整树重建（销毁 root 全部子控件 → 重跑 `_build_ui` → 回填列表/过滤器/统计/日志）。监控数据与日志缓冲不动；旧日志保留原语言，切换只影响新日志 |
| 3 | 自定义续跑语句 | `_continue_loop` 发的指令从硬编码「继续」改为 `resume_prompt()`：两个语言各存一条（中文默认「继续」、英文默认 "continue"），按当前语言取用，留空回退默认。工具栏「续跑语句…」打开 `PhraseDialog` 编辑，保存即写盘 |
| 4 | phase 元组化 | `Watchdog.phase` 从展示字符串改为 `(code, *args)` 元组（`("backoff", sec, n)` 等），展示时经 `fmt_phase()` 按当前语言转文本；`_row_tags` 判断改查 `phase[0] in ("backoff", "resume")`——不再依赖中文前缀，语言切换不破坏 warn 高亮 |
| 5 | 日志级别/气泡判定双语 | `log()` 的 sys 前缀与 `_should_toast()` 的成功/失败判定同时认中英两套标记（`[系统]`/`[System]`、`[放弃]`/`[Give up]`、`成功`/`succeeded` 等），切语言后日志着色与气泡提醒不失效 |
| 6 | 语言持久化 | `lang` / `resume_zh` / `resume_en` 写入 config.json（`load_prefs()` 在 App 构建界面前加载，幂等）；单实例提示框也按已存语言显示 |

**配置示例**：
```json
"lang": "en",
"resume_zh": "继续",
"resume_en": "keep going"
```
存量配置无这些键 → 默认中文 + 「继续」，行为与 v3.6 完全一致。

**注意**：`v_search.trace_add` 从 `_build_ui` 挪到 `_init_vars`（重建 UI 不能重复挂回调）；
`_rebuild_ui` 会连带关闭当前打开的对话框（Toplevel 也是 root 子控件），切语言前先保存对话框内容。

## v3.6 更新摘要（错误监测规则化）

**背景**：此前自动续跑只认 429 限流（`RATE_RE`），其他服务端错误（529 过载、500、代理断连等）
一律"没正常收尾"停下，需要人手点启动。实际上这些错误和限流一样是"等一等就能继续"的。

| # | 变更 | 说明 |
|---|---|---|
| 1 | 自定义错误规则（新功能） | 每个监控项新增 `err_patterns`（字符串数组，每行一条正则，不分大小写）。CLI 输出（托管模式）或会话报错原文（盯会话模式）命中任意一条 → 按 429 同款流程退避续跑。内置 429 限流仍然生效，规则是叠加不是替换。对话框「错误规则」多行编辑 + 保存前逐条 `re.compile` 校验；`Watchdog._compile_err_patterns()` 启动时容错（非法规则跳过并记 warn，不拦监控启动）；`_match_retryable()` 统一判定，返回 `"rate"` / 命中的规则原文 / `None` |
| 2 | 认证错误跳过接管（盯会话） | 会话停在 401/403（`AUTH_RE`）时，发「继续」也过不了认证，白跑一轮 CLI；现在直接记日志跳过接管，`last_stuck` 指纹已更新所以冷却机制会压制后续巡检的重复提示，每个冷却期只提醒一次 |
| 3 | `[重发]` 文案不再硬说 429 | `SessionTail` 统计的 `api_error` 可能是 500/529 等任何服务端错误，原先一律显示"429 配额满"；现在取报错原文（`_sess_error_of`）展示真实原因 |
| 4 | 日志落盘批量化 | 原先每条日志 open/append/close 一次文件；现在 `log()` 只入队，`_pump_log()` 每 200ms 批量写一次（`_file_log_batch`），关窗前在 `_on_close` 补一次尾刷，最后 200ms 的日志不丢 |
| 5 | 杂项 | "限速"列/统计改名"命中"（口径=触发自动续跑的错误命中数，含自定义规则）；`loop_watch` 增加 codex 引擎守卫（手改 config 出现 codex+watch 组合时报错退出而不是拿 Claude 会话目录乱盯）；放弃文案显示最后命中的原因（限流/报错/规则「xxx」）；版本号对齐（代码注释已写 v3.6 而 VERSION 停在 3.5 的不一致一并修正） |

**配置示例**：
```json
"err_patterns": ["Overloaded", "529", "Internal server error", "ECONNRESET"]
```
存量配置无此字段 → 默认 `[]`，行为与 v3.5 完全一致。

**匹配语义**：`RATE_RE` 优先；命中多条自定义规则时返回列表中靠前的那条（用于日志展示，不区分优先级）。
盯会话模式的"卡死检测"（`claude_stuck`）本身认所有 `api_error` 记录，规则化后额外多两件事：
认证错误跳过接管；命中自定义规则时日志标注是哪条规则。

## v3.5 更新摘要（防串台三连修）

**共同背景**：三个 bug 都会把"看门狗发的继续"写进不该写的会话，或让同一会话被两个进程同时写。

| # | 问题 | 根源 | 做法 |
|---|---|---|---|
| 1 | 点停止/关窗后 claude 其实还在跑 | npm 的 `claude.cmd` 只是 shim，进程树是 `cmd.exe → node.exe`；`terminate()` 只杀 cmd.exe，node 成孤儿继续写会话，stdin 句柄也还被它握着 | 新增 `Watchdog._kill_tree()`：`taskkill /PID <pid> /T /F` 按树杀（Windows），失败再退回 `terminate()` |
| 2 | 续跑可能写到别的会话 | watch 盯"最新会话"和托管模式续跑都走 `--continue`（= 续目录里最新）；退避等待可达几十分钟，期间用户在同目录另开 claude 就串台 | 触发时把卡住文件的 session id 钉死（`_resume_sid`），续跑一律 `--resume <id>`；托管首轮被限速时用 `_lock_resume_target()` 按 ctime/mtime 找出任务新建的会话钉死；codex 无会话文件仍 `exec resume --last` |
| 3 | CLI 还在自己内部重试时被插手 | 429 内部重试期间会话最后一行一直是 `api_error`、文件分钟级不增长，"最后一条是报错"≠"CLI 已放弃" | 新增「接管静默(秒)」（配置 `stale`，默认 120，0=立即恢复旧行为）：文件静默满 N 秒才接管；等待期最多每 60 秒提示一次 |

**顺带**：
- 「退避等待」行改名「等待与静默」，新增第三个参数「接管静默(秒)」；校验 0~3600。
- `SessionTail` 跟随对象同步修正：托管模式续跑时跟随钉死的目标会话，不再跟"目录里最新"。
- `_last_run` 增加 `t0`（本轮起始时间），供 `_lock_resume_target` 圈定范围。
- 存量配置升级后 `stale` 默认 120：盯会话监控的接管最多多等 2 分钟（换取不双写）；要旧行为就填 0。

## 项目文件
```
C:\Users\Administrator\WatchdogApp\
├── watchdog_app.pyw            # 主程序（单文件，tkinter GUI，约 2100 行）
├── watchdog_app_v31_backup.pyw # v3.1 原版备份（回滚用）
├── watchdog.ico                # 应用图标（多尺寸 16~256，圆角白底）
├── watchdog.png                # 256px 图标，界面顶栏 logo 用
├── icon_source.png             # 图标原始素材（改图标时从这里重新生成）
├── watchdog_ico_backup.ico     # 旧图标备份
├── config.json                 # 配置持久化（monitors 数组 + 全局选项）
├── config_v31_backup.json      # 配置备份
├── screenshot_v34.png          # v3.4 主界面截图
├── screenshot_logs_v34.png     # v3.4 日志样例（[执行]/[重发]/[完成]）
├── screenshot_dialog_v34.png   # v3.4 监控项对话框（含退避等待）
├── logs\watchdog-YYYYMMDD.log  # 每日日志文件
└── 桌面快捷方式: C:\Users\Administrator\Desktop\看门狗.lnk（pylnk3 生成）
```

## v3.4 更新摘要（分清"内部重发"与"发继续"）

**用户困惑**：日志出现 `服务端拒了一次请求（429 配额用满），Claude 正在自己重试（第 19 次）`，
但对话里并没有 19 条「继续」。

**原因**：这是两件不同的事。

- **Claude 内部重发**：同一个 CLI 进程把失败的 API 请求重发 N 次，每次往会话 JSONL 写一条
  `system/api_error`。不产生用户消息，对话里看不出来，也不消耗「最大重试」次数。
- **看门狗发「继续」**：每次都**新起一个 CLI 进程**（`--resume <id>` 或 `--continue`），
  只写入**1 条**用户消息。所以对话里「继续」的条数 = `[执行]` 的条数，上限是「最大重试」。

**改动**：

| 项 | 做法 |
|---|---|
| 日志区分 | 内部重发改用 `[重发]` 标签，首条附一句"这是 CLI 内部重试：不发「继续」，对话里也不会多出消息"；看门狗自己的重试仍是 `[执行]` / `[限速]` |
| 计次说明 | `[执行]` 增加一行「每启动一次续跑，对话里就多 1 条『继续』；Claude 内部重发不会写进对话」 |
| 结束汇总 | `[完成] … · 内部重发 19 次`，把本轮内部重发总数一并列出 |
| 气泡停留 | 4.8 秒 → **10 秒**，长文案有足够时间读完 |
| 退避进界面 | 新增「退避等待」行：首次等待(10~3600s)、等待上限(10~7200s 且 ≥ 首次等待)，落到 `backoff` / `backoff_max` |
| 会话锁修正 | 盯会话且锁定了 `session_id` 时改用 `claude -p --resume <id>`（codex 用 `codex exec resume <id>`）；原先一律 `--continue`，会续到"目录里最新"那个会话，锁的会话较旧时就会串台 |

**顺带修掉**：`[放弃]` 的建议文案此前让用户去调不存在的「首次等待 / 等待上限」，现在这两个参数已经在对话框里，建议是可执行的。

## v3.3 更新摘要（日志可读性）

**原来的问题**：`claude -p` 在结束前不打印过程，续跑时日志会空白 5~10 分钟，看起来像卡死；
措辞是"退出码 1 / tpm/rpm / 任务走 stdin"，不看代码根本不懂。

**改动**：

| 项 | 做法 |
|---|---|
| 运行期实时进度 | 新增 `SessionTail` 线程，跟随 Claude 正在写的**会话 JSONL**，把助手发言和工具调用翻成 `[进展]` 行。数据源是会话文件而非 CLI stdout，所以命令行一个参数都不用改 |
| 30 秒心跳 | 长时间没动作时输出 `[运行中] 已跑 2 分 10 秒 · 6 条动作 · 会话增长 24.1 KB`，证明进程还活着 |
| 启动说明 | 把命令拆成三行大白话：交互方式（无窗口/管道传指令）、权限（跳过确认的代价）、跟踪哪个会话 |
| 结束汇总 | `[完成] 进程结束（退出码 1）· 用时 5 分 11 秒 · 会话 +12.4 KB · 6 条动作`，一眼看出这轮有没有推进 |
| 术语翻译 | `explain_error()`：429 → "账号每分钟 token 用量超了，不是程序出错"；401 → "API Key 无效或过期"；超时 → "网络连不上，可能要检查代理" |
| 等待可预期 | `[等待] 第 2/3 次续跑将在 2 分后开始（约 14:24:01）` + 关键节点倒计时（还剩 30 秒/10 秒） |
| 层次区分 | `↳` 开头的补充说明用浅灰 `#6b7686`，主行不再被细节淹没 |

**顺带修掉的真问题**：

1. `claude_stuck()` 用 `'"subtype":"api_error"'` 精确字符串匹配，JSON 里带空格就漏判 →
   改成 `re.search(r'"subtype"\s*:\s*"api_error"')`。
2. 放弃后下一次巡检会**立刻重新触发**（这轮 CLI 写过文件，指纹变了，冷却形同虚设）→
   放弃后刷新 `last_stuck` 指纹，冷却期只提示一次"还是同一个卡住状态"，临近结束再提一次。
3. 手动停止时进程被 terminate，原来会走"非限速失败"分支误报"没正常收尾"→ 现在输出
   `[停止] 已中止这次运行（跑了 X）`。

## v3.2 更新摘要

### 一、界面重构
- 卡片式布局：顶栏（logo + 标题 + 状态药丸）、工具栏、监控列表、运行日志、状态栏五段式。
- 上下可拖拽分栏（`PanedWindow`），列表区高度按监控项数量自动收缩，把空间留给日志。
- `clam` 主题 + 统一色板，表头加粗、行高 26px、斑马纹、选中高亮。
- 表格列宽按窗口宽度重排，项目路径把主目录缩成 `~`（`short_path`），避免长路径被截断。
- 日志面板改为浅色控制台，按级别着色（系统/成功/警告/错误/原始输出）。
- 事件气泡提醒（右下角，可关闭），限速放弃、认证错误、续跑成功时弹出，点击唤起主窗口。
- DPI 感知 + `tk scaling`，高 DPI 屏不再模糊；所有尺寸经 `px()` 按屏幕缩放。

### 二、修复的 Bug

| # | 问题 | 影响 | 修复 |
|---|------|------|------|
| 1 | 列表每 500ms `delete` 全部行再重建 | 闪烁、选中丢失、**滚动条被弹回顶部**，监控项多时无法查看 | 改为 `_sync_rows()` 原地增量更新（对比缓存后 `item()`） |
| 2 | 限速计数重复自增 | `loop_managed` 与 `_continue_loop` 各 +1，首次限速统计为 2 次 | 只在 `_continue_loop` 内计数 |
| 3 | 同一卡死状态每轮巡检反复触发续跑 | 续跑失败后仍不断发"继续"，空转刷日志、消耗额度 | 记录 `(size, mtime)` 指纹 + 冷却（默认 300s，可配置），状态未变则跳过 |
| 4 | `phase` 未复位 | 续跑成功后状态列长期显示"续跑 #N" | `try/finally` 中复位为"巡检中/运行中" |
| 5 | 会话锁静默丢失 | 锁定会话不在最近 30 条时，保存后被改成"最新会话" | 下拉补"已保存·不在最近列表中"占位项，保留原 `session_id` |
| 6 | 目录比较用 `normpath` 对比空串 | 空目录或大小写差异时频繁重载会话列表 | 统一用 `normcase(abspath())` 比较 |
| 7 | 对话框标题用 `proj_dir` 判断 | 目录为空的监控项编辑时显示"添加监控项" | 改为显式 `is_new` 参数 |
| 8 | 关闭窗口未等待线程结束 | 可能留下未终止的 CLI 子进程 | 先停全部监控，再 `join(3s)` 后销毁 |
| 9 | 第二实例只弹提示 | 不会唤出已有窗口 | 新实例连接 47812 发 `activate`，旧实例 `serve_activation` 线程唤起窗口 |
| 10 | 列表无滚动条 | 超过 8 个监控项无法浏览 | 加竖向滚动条 |
| 11 | 日志无过滤/搜索 | 长时间运行后无法定位问题 | 按监控项、关键字、只看异常、原始输出四维过滤（缓冲区重建） |
| 12 | `selftest` 的 `log()` 少传一个参数 | 自检日志串行错位 | 补齐 `mid` 参数 |

### 三、新增小功能
- 点表头排序（状态/名称/引擎/模式/目录/巡检/续跑/限速/时长，支持升降序）。
- 右键菜单：启动、停止、编辑、复制为新监控、打开项目目录、删除。
- 快捷键：`F2` 编辑、`Delete` 删除、`Enter` 启动选中项。
- 复制监控项（预填配置，改个名字即可建同类监控）。
- 日志"复制/清空"、空状态占位提示。
- 底部状态栏汇总本会话巡检/续跑/限速次数。
- "事件提醒"与"启动时恢复上次运行"开关（默认关闭自动恢复，避免意外拉起 CLI 任务）。
- 监控项对话框：CLI 可用性实时提示（✓/✕）、任务描述改多行、运行参数三项、保存前校验目录/任务/数值。
- 工具栏按钮按选中项状态启用/禁用（运行中的项不能编辑，停止的项不能"停止"）。

## 应用图标（v3.2 替换）
- 素材 `icon_source.png`（335×280、白底）→ 裁到内容 → 加 8.5% 留白 → 15.5% 圆角白底 → 1024 母版。
- `watchdog.ico` 内含 16/20/24/32/40/48/64/128/256 九种尺寸，系统按 DPI 自动挑选，不模糊。
- 三处生效：窗口标题栏（`iconbitmap`）、任务栏（`AppUserModelID=Watchdog.AI.Assistant`，避免显示 pythonw 图标）、
  顶栏 logo（`load_icon_photo()` 按 DPI 由 `watchdog.png` 高质量缩放，无 Pillow 时退回整数抽样）。
- 桌面快捷方式 `看门狗.lnk` 的图标早已指向 `watchdog.ico`，换文件即换图标；
  若桌面仍显示旧图标，是资源管理器缓存，运行 `SHChangeNotify(SHCNE_ASSOCCHANGED)` 或重启 explorer 即可。
- 重新生成图标（需 Pillow）：
```python
from PIL import Image, ImageDraw
art = Image.open("icon_source.png").convert("RGB").crop((25, 20, 318, 262))
aw, ah = art.size
side = int(max(aw, ah) / (1 - 2 * 0.085))
canvas = Image.new("RGB", (side, side), "white")
canvas.paste(art, ((side - aw) // 2, (side - ah) // 2))
mask = Image.new("L", (side * 4, side * 4), 0)
ImageDraw.Draw(mask).rounded_rectangle((0, 0, side*4-1, side*4-1), radius=int(side*0.155*4), fill=255)
mask = mask.resize((side, side), Image.LANCZOS)
plate = Image.new("RGBA", (side, side), (255, 255, 255, 0))
plate.paste(canvas, (0, 0), mask)
big = plate.resize((1024, 1024), Image.LANCZOS)
big.resize((256, 256), Image.LANCZOS).save("watchdog.png")
big.save("watchdog.ico", format="ICO",
         sizes=[(16,16),(20,20),(24,24),(32,32),(40,40),(48,48),(64,64),(128,128),(256,256)])
```

## 运行环境约束
- Windows：必须用 `C:\Python314\pythonw.exe` 运行（3.14 带 tkinter；机器上 WorkBuddy 内置的
  Python 3.13 没有 tkinter，`python` 命令默认解析到那套，注意别改错解释器）。
- macOS / Linux：需系统自带 tkinter（macOS 用 `python3-tk`，Debian 系 `sudo apt install python3-tk`）。
- pylnk3 已 pip 安装到 Python314（生成桌面快捷方式用，程序本身无第三方依赖）。
- 目标 CLI：claude / codex 均为 npm 全局安装。Windows 上是
  `C:\Users\Administrator\AppData\Roaming\npm\*.cmd`，macOS / Linux 上是同目录的无扩展名可执行文件。
- 中文 Windows：`tasklist` 等输出为 GBK，需显式 `decode('gbk')`。
- 环境变量 `WATCHDOG_PORT` 可改单实例端口（仅调试/并行测试用）。
- 配置文件不跨平台共用：`proj_dir` 是绝对路径，各平台各配一份。

## 架构（单文件四层）
1. **工具函数层**：CLI 定位（`find_cli` 优先 `.cmd` shim）、项目路径编码（`encode_project`）、
   会话枚举（`list_claude_sessions`）、卡死判定（`claude_stuck`）、限速/认证正则（RATE_RE / AUTH_RE）。
2. **Watchdog 类**：每个监控项一个实例，后台 daemon 线程运行 `loop_managed` / `loop_watch`，
   持有 `stop_evt`、`_proc`（带锁）、`stats`（polls/resumes/rate_hits）、`phase`（界面状态文案）
   和 `last_stuck`（防重复触发的指纹+时间）。
3. **MonitorDialog(tk.Toplevel)**：新增/编辑监控项的模态对话框，含引擎↔模式联动、会话下拉自动刷新、
   CLI 可用性提示。
4. **App(tk.Tk)**：主窗口，Treeview 监控列表（原地更新）+ 日志面板（缓冲区+过滤）+ 状态栏。
   worker 线程通过日志队列 + `after(200ms)` 泵回主线程更新（避免 tkinter 线程安全问题）。

## 多监控模型
- 配置格式：`{"monitors": [{id, name, engine, mode, proj_dir, task, session_id, interval, max_retry, cooldown, stale, backoff, backoff_max, skip_perm}], "auto_restore": false, "notify": true, "running_ids": []}`
- 每项可独立配置：引擎（claude/codex）、模式（managed/watch）、项目目录、目标会话、巡检间隔、冷却
- 各监控项独立启停（支持多选）、也可全部启停；运行中的项锁定编辑/删除
- 日志每条带监控项名前缀：`[时间] [监控名] 消息`
- 单实例保护：占用 `127.0.0.1:47812` 端口，重复启动会尝试唤出已有窗口

## 核心逻辑

### 两种模式
- **托管模式（claude/codex 都支持）**：任务描述经 **stdin** 传入（规避 Windows cmd 引号转义），
  启动无头子进程 → **逐行流式读取**输出（实时写日志，level="stream"，UI 默认折叠显示）→
  输出匹配限速正则 → 进入续跑循环。
- **盯会话模式（仅 claude）**：按巡检间隔轮询会话 jsonl 文件尾部，判定卡死后自动接管。
  `session_id` 为空盯最新会话；非空锁定指定会话（文件不存在则等待出现）。

### CLI 命令构造（Watchdog._build_cmd）
- claude 新任务: `claude -p [--dangerously-skip-permissions]`，prompt 走 stdin
- claude 续跑:   `claude -p --resume <session_id> ...`（锁定会话，或 v3.5 触发时钉死的目标）或 `claude -p --continue ...`（兜底），prompt="继续" 走 stdin
- codex 新任务: `codex exec --skip-git-repo-check [--dangerously-bypass-approvals-and-sandbox]`
- codex 续跑:   `codex exec resume <session_id> ...` 或 `codex exec resume --last ...`
- codex 会话文件（rollout-*.jsonl）不记录 API 报错事件，所以 codex 无法做"盯会话"，只能托管
- 子进程：`Popen(..., creationflags=CREATE_NO_WINDOW, text=True, encoding='utf-8', errors='replace')`，
  cwd 设为该监控项配置的项目目录

### Claude 会话卡死检测（claude_stuck）
- 会话目录：`~/.claude/projects/<编码路径>/*.jsonl`，编码规则 = `re.sub(r'[^A-Za-z0-9]', '-', 路径)`
  （注意：下划线会变成连字符，如 `dsp_web` → `C--Users-Administrator-IdeaProjects-dsp-web`）
- 读末尾 128KB，取最后一行：
  - 含 `"subtype":"api_error"` → 卡死（同时提取 error.formatted 作为报错摘要）
  - 含 `<synthetic>`（模型名）→ 卡死（Claude Code 显示错误提示的合成消息）
- 429 限速在会话文件中的真实形态：
  `{"type":"system","subtype":"api_error","error":{"status":429,"formatted":"429 inference exceeds tpm/rpm limit",...}}`
- **v3.2 防重复**：同一文件 `(size, mtime)` 未变且距上次触发不足 `cooldown` 秒时，跳过本次续跑并记一条日志。
- **v3.5 接管静默门槛**：`claude_stuck` 判定卡死后，还要看文件多久没动静（mtime age）；
  不足 `stale` 秒（默认 120）先不接管——报错太新说明 CLI 可能还在自己内部重试（重试期间
  最后一行一直是 api_error、文件暂时不增长），插手就是双进程同写。`stale=0` 恢复旧行为。
  门槛等待期最多每 60 秒提示一次"先不插手"，不刷屏。

### 错误分类
```python
RATE_RE = re.compile(r"\b429\b|TooManyRequests|Request rejected|tpm/rpm|rate\s*limit|usage\s*limit|quota", re.I)
AUTH_RE = re.compile(r"\b401\b|Unauthorized|authentication|invalid.{0,20}key|forbidden", re.I)
```
- 三层判定（`Watchdog._match_retryable`）：**限速命中 → 退避重试**；**自定义规则命中（`err_patterns`）→ 同样退避重试**；
  认证命中 → **不重试**（托管模式直接报错停止；盯会话模式跳过接管，冷却期内不重复提示）；
  其他 → 记退出码结束本轮。

### 续跑策略（_continue_loop）
- 检测到限速或自定义错误规则命中 → 退避等待（默认首次 60s，指数 ×2，封顶 300s；对话框「等待与静默」可直接改 `backoff` / `backoff_max`）→ 发"继续"续跑同一会话
- 成功条件：输出既不匹配 RATE_RE 也不命中任何 `err_patterns`；退出码 0 视为该轮完成
- 失败到 max_retry 次放弃本触发，回到巡检循环
- 只有 `[执行]` 会往对话写 1 条「继续」；`[重发]` 是 Claude 进程内部的请求重发，不写消息

### 停止机制
- UI 停止按钮 → stop_evt.set() + terminate 当前子进程（加锁取引用）
- `_sleep_stoppable()` 以 0.5s 步进轮询 stop_evt 实现"可打断的 sleep"

### 目标会话下拉（MonitorDialog）
- 数据源：`list_claude_sessions(proj_dir, 30)`，返回 [(session_id, 修改时间, 大小KB)]
- `Combobox(postcommand=self._refresh_sessions)` — 每次展开下拉自动重读
- 项目目录 Entry 绑定 `<FocusOut>` — 离开输入框自动重载
- `_sync()` 切到盯会话模式且目录变更时自动重载
- 刷新后保持原选中项；编辑已有监控项时自动恢复 `cfg_in["session_id"]` 对应选项
- 会话不在最近 30 条时，补占位项保留锁定，不静默清空
- 对话框底部状态行显示"已加载 N 个会话 / 目录不存在 / 无会话"等诊断信息

## 剩余已知弱点
1. **无交互会话共存检测**（v3.5 已有低成本缓解）：静默门槛挡得住"CLI 还在自己重试"的窗口，
   但识别不了"用户正手动开着这个会话"；彻底解决需进程级检测（查进程命令行归属哪个会话）。
2. **巡检 I/O**：每次读末尾 128KB 并 decode，可记录上次文件 offset 做增量读取。
3. **无托盘最小化/开机自启**（pystray、注册表 Run 项）。目前"启动时恢复上次运行"只是应用内开关。
4. **统计不持久化**：重启后巡检/续跑计数归零；状态栏已标注"本会话"。
5. **单次 CLI 无超时**：子进程若既不输出也不退出，只能靠用户点停止。
6. **打包**：如需单 exe 可用 PyInstaller --windowed，注意 Python 3.14 + tkinter 兼容。
7. **日志不清理**：`logs/` 按天累积，无保留天数策略。
8. **退避倍数写死 ×2**：首次等待与上限可调，倍数仍固定为 2。

## 功能建议（按性价比排序）

**P0 — 直接提升可用性**
1. 托盘常驻 + 最小化到托盘 + 开机自启（关闭窗口不打断托管任务）。
2. 统计持久化：`stats.json` 记录累计巡检/续跑/限速，重启不清零，并可算"节省的等待时间"。
3. 单次执行超时进 UI（退避参数中的首次等待/上限已在 v3.4 进界面）。
4. 日志保留策略：按天数/大小滚动清理，界面上给"打开今日日志"。
5. 一键诊断：检查 CLI 是否安装、会话目录是否存在、配置项是否合法、端口是否占用。

**P1 — 业务价值更高**
6. 任务队列：一个监控项可配多条任务顺序执行，或"完成后自动跑下一条"。
7. 定时启动：cron 表达式（每天 09:00 启动某监控、工作日模式）。
8. 告警外发：限速放弃/认证失败时推企业微信、钉钉、邮件 webhook（可配置模板）。
9. 会话健康面板：token 用量趋势、最近活动时间、会话体积、连续失败次数。
10. 增量读取会话文件（offset + 行缓存），降低长时间盯盘的 CPU/IO。
11. 交互会话共存检测：发现同会话最近有其他写入者时暂停自动接管并提示。
12. 多引擎 watch：解析 codex rollout 的事件流，支持 codex 盯会话。

**P2 — 产品化**
13. 深色主题/主题切换；界面中英文切换。
14. 监控项分组、标签、批量导入导出（JSON 分享给同事）。
15. 运行报表：每日续跑次数、平均恢复时长、限速时段分布。
16. 远程查看：本地 HTTP 只读面板/手机端，出差时看任务是否在跑。
17. 打包为单 exe + 自动更新。

## 验证过的关键事实（不要改错）
- claude 429 卡死时会话文件最后一行是 `<synthetic>` assistant 消息或 api_error system 事件
- codex exec 支持从 stdin 读任务（已实测）且支持 `exec resume --last`（已实测 0.156.1）
- os.startfile 打开合法 .lnk 在本机可用；手写 MS-SHLLINK 两次失败（WinError 1155），pylnk3 生成成功
- tasklist /FI 输出 GBK 编码
- 会话下拉数据层实测：dsp_web 目录返回 31 个选项（自动 + 30 会话），v3.1 三场景
  （编辑恢复指定会话 / 手动输目录自动重载 / 无效目录提示）断言全部通过
- PrintWindow API 可截取被遮挡窗口（SetForegroundWindow + ImageGrab 区域截图在本机会被遮挡）
- v3.2 盯会话回归测试（桩替换 `_run_cli`，不真正调 CLI）：4 次巡检 / 1 次续跑 / 冷却期内
  连续 3 次"仍是同一卡死状态，本轮跳过"，`phase` 复位为"巡检 1s"，停止后线程正常退出
- v3.2 日志过滤实测：默认 4 行（原始输出折叠）、只看异常 2 行、搜索 429 命中 1 行、
  开启原始输出 5 行、清空后 0 行
- v3.3 日志回归（桩 CLI 写真实格式的 jsonl）：
  - `_run_cli` 端到端：启动 4 行说明 → 运行中输出 `[进展] 助手/调用 Read` →
    `[完成] … 用时 5 秒 · 会话 +543 B · 3 条动作`，`_last_run` 数值正确
  - `loop_watch` 全链路：发现卡住 → 通俗解释 → 等待 → 执行 → 进展 → 429 → 放弃 →
    冷却只提示 1 次（改前每 2 秒刷 1 行）
  - 倒计时：`_sleep_stoppable(11, countdown=True)` 输出"还剩 10 秒"，耗时 11.0s
  - 手动停止：输出 `[停止] 已中止这次运行`，不再误报"没正常收尾"
- v3.4 回归：
  - `_build_cmd`：锁定会话 → `--resume <uuid>`；未锁定 → `--continue`；托管首次不带续跑参数；
    codex 对应 `exec resume <id>` / `exec resume --last`
  - 桩 CLI 写 3 条 api_error：首条输出 `[重发] …（本次第 1 次）` + 解释行，
    结束行变为 `[完成] … · 内部重发 3 次`，`_last_run["internal_retries"] == 3`
  - 对话计次口径：`[执行]` 每次仅写 1 条「继续」，与内部重发次数无关
  - 对话框新增「退避等待」两栏（首次 180 / 上限 600 实测渲染正常，无溢出）
  - 气泡停留 10000ms（原 4800ms）
- 会话 JSONL 里 claude 的记录形态（用于 `SessionTail`）：
  `{"type":"assistant","message":{"content":[{"type":"text"...}|{"type":"tool_use","name","input"}]}}`、
  `{"type":"system","subtype":"api_error","error":{"status":429,"formatted":"…"}}`；
  `attachment`/`queue-operation` 无信息量，已跳过
- v3.5 依据与回归：
  - 进程树（taskkill /T 的原因）：`find_cli` 拿到的是 `claude.cmd`，Popen 后进程树为
    `cmd.exe → node.exe`，terminate 只杀 cmd；孤儿 node 会继续写会话
  - 静默门槛的依据："第 19 次内部重发"即证明内部重试可长达数分钟，期间会话最后一条
    一直是 api_error，只有静默时长能区分"还在重试"和"真放弃了"
  - 桩回归（临时脚本，已删；替换 `claude_session_dir` 指向临时目录 + 替换 `_continue_loop`）：
    stale=0 检测到即触发且 `_resume_sid` 钉死为卡住文件名；stale=120 时新写入的报错
    被门槛挡住、静默 300s 后触发；`_lock_resume_target` 在"老会话 mtime 更早、
    新会话刚建"场景只挑新会话；`_build_cmd` 三分支（--resume id / --continue / codex --last）正确
  - `py_compile` + `--selftest` 通过（对话框含新「接管静默」参数渲染正常）
  - 桩测试注意：盯会话回归（桩替换 `_run_cli`）要把「接管静默」设为 0，否则桩刚写的
    文件 mtime 太新会被门槛挡住不触发——这是门槛的本意，不是回归失败
- v4.0 依据与回归：
  - 17000+ 条真实 api_error 统计：`maxRetries` 恒为 10；`retryInMs` 从 attempt 1 的
    500ms 涨到 attempt 7~10 的 32~40 秒封顶（见上表）
  - `attempt=10` 之后紧跟一条 `<synthetic>` + `isApiErrorMessage` 的放弃消息，
    这条**不带**重试字段——所以 `claude_stuck` 必须在遇到它后继续往前扫才能拿到状态
  - `attempt` 会回退（同一会话内 63 次）：每轮新请求都从 1 开始计数，
    所以"下一轮巡检重算 hold"是安全的——它会一路涨到 10 然后被放弃消息收尾
  - 6 项单元测试全过：还在重试(3/10) / 用尽无放弃消息 / 用尽+放弃消息 / 放弃消息但未用尽(5/10)
    / 无重试字段（老 CLI）/ 正常会话；真实会话回归与 v3.9 一致
  - 修正过一次实现错误：最初版本遇到 synthetic 就 return，导致 `retry` 恒为 None、
    `gave_up` 恒为 False；改成"先找报错再继续往前找 api_error"后测试通过
  - `py_compile` + `--selftest` 通过（「兜底静默」参数渲染正常）
  - `_kill_tree` 在 Windows 回归：`taskkill /T /F` 正常终止子进程（returncode=1 即已杀）
  - `_build_cmd` 五分支回归：claude 锁定/未锁/新任务、codex 续跑锁定 均与 v3.9 一致
  - **未在 macOS / Linux 实机验证**：编码规则、进程组杀、图标需真机确认。
    编码已加模糊匹配兜底，但若仍找不到会话目录，先 `ls ~/.claude/projects` 核对目录名
- v4.3 依据与回归：
  - 托盘图标必须在独立线程跑 `icon.run()`，主线程只管 Tk；回调里直接调 `deiconify/destroy`
    会踩跨线程，所以统一走 `_act_q` 队列
  - `_on_close` 与 `_quit` 必须分开：前者只缩窗口（配置已存、监控不停），后者才做完整收尾；
    macOS `tk::mac::Quit` 必须绑 `_quit`，否则 Cmd+Q 会"退出变成缩托盘"
  - pystray 的菜单文字在图标创建时固定，语言切换后要 stop + start 重建图标，
    否则托盘菜单还是旧语言
  - Windows 自启命令实测写入值为
    `"C:\Python314\pythonw.exe" "C:\Users\Administrator\WatchdogApp\watchdog_app.pyw"`；
    用 `python.exe` 会在开机时弹控制台黑窗，不要改回去
  - 没有 pystray 时 `_load_config()` 会强制把 `close_to_tray` 读成 False——
    这是为了防止"关窗后程序消失却唤不回来"，不要图省事去掉

## 自测方法
首次运行（或换机器）先装托盘依赖：
```bat
C:\Python314\python.exe -m pip install pystray Pillow
```
macOS / Linux：`python3 -m pip install pystray Pillow`（不装也能跑，只是托盘开关置灰）

```bat
C:\Python314\python.exe -m py_compile C:\Users\Administrator\WatchdogApp\watchdog_app.pyw
C:\Python314\python.exe C:\Users\Administrator\WatchdogApp\watchdog_app.pyw --selftest
```
macOS / Linux：
```bash
python3 -m py_compile watchdog_app.pyw && python3 watchdog_app.pyw --selftest
```
`--selftest` 会构建主窗口 + 监控项对话框，1.5s 后自动退出并打印 `SELFTEST OK`。
