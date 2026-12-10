# -*- coding: utf-8 -*-
"""
看门狗 v4.3 — Claude Code / Codex 限速自动续跑工具
- 多监控项并行：每项独立 引擎/项目/模式/会话，互不影响，可分别启停
- 托管模式：任务由本程序启动（claude -p / codex exec），429 限速自动退避续跑
- 盯会话模式（仅 Claude）：监测最新或指定会话文件，卡死自动发"继续"接管
- v3.2：界面重构（卡片式布局/可拖拽分栏/列排序/日志过滤/右键菜单/事件气泡）、
        修复重复触发、重复计数、会话锁丢失、列表闪烁与滚动复位等问题
- v3.3：日志可读性改造——运行期实时跟随会话文件输出 [进展]、30 秒心跳、结束汇总
        （用时/会话增长/动作数）、把 429 等术语翻成人话；修复放弃后立刻重复触发
- v3.4：区分"Claude 内部重发"与"看门狗发继续"，日志说明每次续跑会在对话里留 1 条
        「继续」；退避参数（首次等待/等待上限）进界面；锁定会话改用 --resume <id>
        精确续跑；气泡停留延长到 10 秒
- v3.5：停止改按进程树杀（npm .cmd 只是 shim，terminate 杀不掉 node，会话会被孤儿继续写）；
        续跑目标钉死为触发时的那个会话（--resume），不再 --continue 串到目录里更新的会话；
        盯会话新增"接管静默门槛"——报错太新（CLI 可能还在自己重试）时先不插手
- v3.6：错误监测规则化——每个监控项可配自定义错误正则（每行一条），命中即自动续跑，
        不止 429；盯会话停在 401/403 认证错误时跳过无效接管；[重发] 文案不再硬说 429；
        日志落盘改为批量写入；"限速"列改叫"命中"
- v3.7：中英双语——工具栏一键切换语言，界面/按钮/日志/弹窗全部跟随（切换即整树重建 UI）；
        续跑语句可自定义：中文版默认「继续」、英文版默认 "continue"，中英文各存一条，
        运行时按当前语言取用；语言与语句均写入 config.json
- v3.8：会话发现——扫 ~/.claude/projects 下所有项目的会话文件，统计每个会话累计消耗的
        token（assistant 消息 usage 四项相加，单位万，四舍五入保留 1 位小数），列头可排序，
        选中可一键转成盯会话监控项；「续跑语句」按钮从工具栏移入监控项编辑对话框
- v3.9：会话发现细化——token 拆成 输入/输出/缓存命中/缓存未命中 四列（合计=输入+输出；
        命中=读缓存，未命中=新输入+写缓存），新增「简介」列（取会话第一条用户输入），
        底部合计按四项分列；全部按钮/菜单文案去掉结尾省略号
- v4.0：接管判定改读 CLI 自己写下的重试状态（retryAttempt/maxRetries/retryInMs/source），
        取代"文件静默 N 秒"的猜测——还在重试就绝不插手（避免双进程同写一个会话），
        用尽重试并写出放弃消息才立刻接管；首次退避不低于服务端给的 retryInMs。
        同时支持 macOS / Linux：CLI 定位不再写死 .cmd、打开目录改用 open/xdg-open、
        进程树杀改用进程组（start_new_session + killpg）、会话目录编码兼容 Unix 路径
        并带前缀模糊匹配兜底、窗口图标非 Windows 走 PNG
- v4.1：修一批确定 bug——
        ① claude_stuck 不再让"历史错误"覆盖后续正常回复，<synthetic> 必须带
           isApiErrorMessage 才算报错（此前会把已恢复的会话误判成卡住并误发"继续"）；
        ② 重试状态机改成"单一截止时间"：still_retrying 也会随文件静默超时接管，
           retryInMs 只等一次（不再在 loop_watch 和 _continue_loop 里各等一遍），
           字段不完整时回退静默门槛而不是直接接管；
        ③ stop() 与子进程启动的竞态（停止后仍可能起进程）；
        ④ macOS：续跑目标改用"启动前会话快照差集"而不是 ctime（Unix ctime 是元数据时间），
           补 GUI 启动时的 PATH、配置/日志改写用户数据目录、单实例改每用户 Unix socket、
           Tk 跨线程调用改队列、Cmd+Q 接清理、路径显示不再强转反斜杠。
- v4.2：运行参数 / 等待与静默的 6 个数值参数支持自定义默认值——全局设置写入
        config.json，新建监控项自动按自定义值预填；入口在监控项编辑对话框底部，
        与「续跑语句」并列；已有监控项不受影响。
- v4.3：托盘常驻 + 开机自启——关窗默认最小化到系统托盘（监控继续跑），托盘图标
        可唤窗 / 打开日志 / 退出；开机自启开关写入配置并即时生效
        （Windows 注册表 Run 键 / macOS LaunchAgent / Linux XDG autostart）。
        pystray 为可选依赖，缺失时自动禁用托盘开关，主程序照常运行。
"""
import os
import re
import sys
import glob
import json
import time
import uuid
import signal
import socket
import shutil
import queue
import threading
import subprocess
import datetime
import shlex
import plistlib
import unicodedata
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk, filedialog, messagebox

# 托盘是可选依赖：没装 pystray 时程序照常启动，只是托盘开关置灰
try:
    import pystray
    from PIL import Image, ImageDraw
except Exception:                       # pragma: no cover - 取决于运行环境
    pystray = None
    Image = ImageDraw = None

APP_DIR = os.path.dirname(os.path.abspath(__file__))


def _resolve_data_dirs():
    """资源目录（只读）和可写数据目录（配置/日志）必须分开。

    Windows 上保持老行为（就写在程序目录里，升级不丢配置）；
    macOS / Linux 上程序目录可能是只读的 .app bundle 或 PyInstaller 的临时解包目录，
    写进去的东西重启就没了，所以改放用户数据目录。
    返回 (data_dir, log_dir)。
    """
    if os.name == "nt":
        return APP_DIR, os.path.join(APP_DIR, "logs")
    if sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support/Watchdog")
        return base, os.path.expanduser("~/Library/Logs/Watchdog")
    base = os.path.join(os.environ.get("XDG_DATA_HOME")
                        or os.path.expanduser("~/.local/share"), "Watchdog")
    return base, os.path.join(base, "logs")


DATA_DIR, LOG_DIR = _resolve_data_dirs()
CFG_PATH = os.path.join(DATA_DIR, "config.json")
LEGACY_CFG_PATH = os.path.join(APP_DIR, "config.json")
ICON_PATH = os.path.join(APP_DIR, "watchdog.ico")
ICON_PNG = os.path.join(APP_DIR, "watchdog.png")
SINGLE_INSTANCE_PORT = int(os.environ.get("WATCHDOG_PORT", "47812"))
VERSION = "4.3"

# 开机自启：Windows 写 HKCU Run 键，macOS 写 LaunchAgent，Linux 写 XDG autostart。
# 只动当前用户，不需要管理员权限；名称固定，重复开启只会覆盖同一个条目。
AUTOSTART_KEY = "WatchdogAIAssistant"
_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_LAUNCHD_LABEL = "com.watchdog.autostart"

RATE_RE = re.compile(
    r"\b429\b|TooManyRequests|Request rejected|tpm/rpm|rate\s*limit|usage\s*limit|quota",
    re.I,
)
AUTH_RE = re.compile(r"\b401\b|Unauthorized|authentication|invalid.{0,20}key|forbidden", re.I)

# CLI 说"我还要等 retryInMs"时，最多信它这么久。超过这个时间会话仍无任何写入，
# 就当作进程已死并接管——否则 CLI 在写放弃消息前崩溃，看门狗会永远不插手。
RETRY_HOLD_CAP = 900.0

C = {
    "bg": "#eef1f6",
    "card": "#ffffff",
    "border": "#dde2ea",
    "line": "#eef1f5",
    "text": "#1b2330",
    "sub": "#5b6675",
    "muted": "#8b95a4",
    "accent": "#2f6feb",
    "accent_dark": "#2158c4",
    "green": "#12915a",
    "green_dark": "#0d7347",
    "red": "#cf4a41",
    "red_dark": "#ad392f",
    "orange": "#c07a12",
    "chip": "#f1f4f9",
    "chip_hover": "#e5eaf2",
    "sel": "#d9e6ff",
}

# ---------------- 中英双语 ----------------

# 全局偏好：语言与续跑语句。语言由工具栏按钮切换并写进 config.json；
# 续跑语句中英文各存一条，运行时按当前语言取用（worker 线程只读）。
PREFS = {"lang": "zh", "resume_zh": "继续", "resume_en": "continue"}

# v4.2 全局默认参数：新建监控项时这 6 项按这里的值预填，用户可在对话框里改。
# 与 PREFS 分开存，方便单独校验；写进 config.json 的 "defaults" 键。
BUILTIN_DEFAULTS = {
    "interval": 60,       # 巡检间隔(秒)
    "max_retry": 30,      # 最大重试
    "cooldown": 300,      # 重复触发冷却(秒)
    "backoff": 60,        # 首次等待(秒)
    "backoff_max": 300,   # 等待上限(秒)
    "stale": 120,         # 兜底静默(秒)
}
PARAM_BOUNDS = {
    "interval": (10, 3600),
    "max_retry": (1, 200),
    "cooldown": (30, 3600),
    "backoff": (10, 3600),
    "backoff_max": (10, 7200),
    "stale": (0, 3600),
}
DEFAULTS = dict(BUILTIN_DEFAULTS)


def tr(zh, en):
    """按当前语言取文案；worker 线程也会直接调用，只读不写。"""
    return en if PREFS.get("lang") == "en" else zh


def resume_prompt():
    """当前语言下发给 CLI 的续跑语句；留空回退默认值。"""
    p = ((PREFS.get("resume_en") if PREFS.get("lang") == "en"
          else PREFS.get("resume_zh")) or "").strip()
    return p or ("continue" if PREFS.get("lang") == "en" else "继续")


def fmt_phase(p):
    """把 Watchdog 的运行阶段元组转成界面显示文本（跟随当前语言）。"""
    if not p:
        return tr("运行中", "running")
    code = p[0]
    if code == "backoff":
        return tr(f"退避 {p[1]}s #{p[2]}", f"backoff {p[1]}s #{p[2]}")
    if code == "resume":
        return tr(f"续跑 #{p[1]}", f"resume #{p[1]}")
    if code == "poll":
        return tr(f"巡检 {p[1]}s", f"poll {p[1]}s")
    if code == "watching":
        return tr("巡检中", "watching")
    if code == "task":
        return tr("执行任务", "running task")
    return tr("运行中", "running")


# ---------------- 引擎与会话检测 ----------------

def _extra_bin_dirs():
    """GUI 进程（Finder / Dock / LaunchAgent / 打包 .app）不读 .zshrc，
    PATH 往往只剩 /usr/bin:/bin，Homebrew / npm / nvm 装的 CLI 全都看不见。
    这里把常见安装位置补出来。"""
    if os.name == "nt":
        return []
    dirs = [
        "/opt/homebrew/bin", "/opt/homebrew/sbin",     # Apple Silicon Homebrew
        "/usr/local/bin", "/usr/local/sbin",           # Intel Homebrew / 手动安装
        os.path.expanduser("~/.local/bin"),
        os.path.expanduser("~/.npm-global/bin"),
        os.path.expanduser("~/.bun/bin"),
        os.path.expanduser("~/.volta/bin"),
    ]
    nvm = os.path.expanduser("~/.nvm/versions/node")
    try:
        for name in sorted(os.listdir(nvm), reverse=True):
            dirs.append(os.path.join(nvm, name, "bin"))
    except OSError:
        pass
    return dirs


def cli_env():
    """给子进程用的环境：PATH 补齐 GUI 启动时缺失的目录。

    不补的话：找不到 claude/codex；即使找到了，npm shim 里的
    `#!/usr/bin/env node` 也会因为 PATH 里没有 node 而失败。
    """
    env = dict(os.environ)
    if os.name != "nt":
        parts = [p for p in env.get("PATH", "").split(os.pathsep) if p]
        for d in _extra_bin_dirs():
            if d not in parts and os.path.isdir(d):
                parts.append(d)
        env["PATH"] = os.pathsep.join(parts)
    return env


def find_cli(name):
    """定位 claude/codex 可执行文件。

    Windows 上 npm 全局安装的是 claude.cmd / codex.cmd（shim），
    macOS / Linux 上是同名无扩展名可执行文件，两边都要找。
    查找用的 PATH 走 cli_env()，避免 GUI 启动时找不到。
    """
    cands = (name + ".cmd", name + ".CMD", name) if os.name == "nt" else (name, name + ".cmd")
    search = cli_env().get("PATH") if os.name != "nt" else None
    for cand in cands:
        p = shutil.which(cand, path=search)
        if p:
            return p
    return None


def open_path(path):
    """用系统默认程序打开文件/目录（跨平台）。

    os.startfile 只有 Windows 有，macOS 用 open、其余 Unix 用 xdg-open。
    """
    if os.name == "nt":
        os.startfile(path)
        return
    opener = "open" if sys.platform == "darwin" else "xdg-open"
    try:
        subprocess.Popen([opener, path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as e:
        raise OSError(tr(f"无法打开（找不到 {opener}）：{path}",
                         f"can't open (no {opener} found): {path}")) from e


def encode_project(proj_dir):
    """把项目路径编码成 ~/.claude/projects 下的目录名。

    Windows 路径要把 / 换成 \\ 再把非字母数字全替成 -（C:/a/b → C--a-b）。
    macOS / Linux 路径本来就没有反斜杠，直接替换即可；
    注意开头是 / 时编码结果会以 - 开头（/home/u/p → -home-u-p）。
    """
    p = proj_dir.replace("/", "\\") if os.name == "nt" else proj_dir
    return re.sub(r"[^A-Za-z0-9]", "-", p.rstrip("\\/"))


def _norm_path(p):
    """路径规范化：realpath + Unicode 规范化 + 大小写折叠。

    macOS 上 /tmp → /private/tmp、/var → /private/var 是符号链接，APFS 的文件名
    又可能以 NFD 存储，直接字符串比较会漏配。
    """
    if not p:
        return ""
    try:
        q = os.path.realpath(p)
    except OSError:
        q = p
    return os.path.normcase(unicodedata.normalize("NFC", q))


def _claude_projects_root():
    return os.path.join(os.path.expanduser("~"), ".claude", "projects")


_SESS_DIR_CACHE = {}


def claude_session_dir(proj_dir):
    """定位项目对应的 ~/.claude/projects/<编码名> 目录。

    编码规则随 CLI 版本可能变，且下划线/连字符的折叠规则不保证一致，所以：
      1) 先按标准编码精确命中；
      2) 再按 realpath / Unicode 规范化后的多种编码变体精确命中；
      3) 最后读各目录里会话文件头部的 cwd，按规范化路径反查（最可靠）。
    不用 startswith 之类的模糊匹配——相似项目名会串目录。
    """
    root = _claude_projects_root()
    d = os.path.join(root, encode_project(proj_dir))
    if os.path.isdir(d):
        return d

    key = _norm_path(proj_dir)
    cached = _SESS_DIR_CACHE.get(key)
    if cached and os.path.isdir(cached):
        return cached

    stems = {encode_project(proj_dir), encode_project(proj_dir.rstrip("\\/"))}
    try:
        rp = os.path.realpath(proj_dir)
    except OSError:
        rp = proj_dir
    stems.add(encode_project(rp))
    stems.add(encode_project(rp.rstrip("\\/")))
    stems = {s.rstrip("-") for s in stems}
    try:
        names = os.listdir(root)
    except OSError:
        return d
    for name in names:
        if name in stems or name.rstrip("-") in stems:
            hit = os.path.join(root, name)
            _SESS_DIR_CACHE[key] = hit
            return hit

    # 兜底：按会话里的 cwd 反查
    if key:
        for name in names:
            sub = os.path.join(root, name)
            if not os.path.isdir(sub):
                continue
            try:
                files = glob.glob(os.path.join(sub, "*.jsonl"))
            except OSError:
                continue
            for f in files[:3]:
                cwd = session_cwd(f)
                if cwd and _norm_path(cwd) == key:
                    _SESS_DIR_CACHE[key] = sub
                    return sub
    return d


def latest_claude_session(proj_dir):
    files = glob.glob(os.path.join(claude_session_dir(proj_dir), "*.jsonl"))
    return max(files, key=os.path.getmtime) if files else None


def list_claude_sessions(proj_dir, limit=30):
    """列出项目下的会话：[(session_id, 修改时间字符串, 大小KB)]，新的在前"""
    files = glob.glob(os.path.join(claude_session_dir(proj_dir), "*.jsonl"))
    files.sort(key=os.path.getmtime, reverse=True)
    out = []
    for f in files[:limit]:
        sid = os.path.splitext(os.path.basename(f))[0]
        mt = datetime.datetime.fromtimestamp(os.path.getmtime(f)).strftime("%m-%d %H:%M")
        out.append((sid, mt, os.path.getsize(f) // 1024))
    return out


def session_token_usage(path):
    """会话累计 token 用量，拆成 (输入, 输出, 命中, 未命中) 四项返回：
    输入 = 新输入 + 写缓存 + 读缓存；输出 = output_tokens；
    命中 = 读缓存（cache_read），未命中 = 新输入 + 写缓存（本回合没从缓存里白拿到的）。
    合计 = 输入 + 输出。只认 assistant 记录——对话里引用/回显过 usage 文本的行不会被误算。"""
    inp = out = hit = miss = 0
    try:
        with open(path, "rb") as fh:
            for raw in fh:
                if b'"usage"' not in raw:
                    continue
                try:
                    obj = json.loads(raw)
                except ValueError:
                    continue
                if obj.get("type") != "assistant" or obj.get("isApiErrorMessage"):
                    continue
                u = (obj.get("message") or {}).get("usage")
                if isinstance(u, dict):
                    fresh = int(u.get("input_tokens") or 0)
                    wr = int(u.get("cache_creation_input_tokens") or 0)
                    rd = int(u.get("cache_read_input_tokens") or 0)
                    inp += fresh + wr + rd
                    miss += fresh + wr
                    hit += rd
                    out += int(u.get("output_tokens") or 0)
    except OSError:
        pass
    return inp, out, hit, miss


def session_brief(path, limit=80):
    """会话内容简介：取第一条真实用户输入的文本。命令、系统提醒、Caveat 这类
    非人话开头的行跳过找下一条；只看文件头部 512KB，取不到回退空串。"""
    try:
        with open(path, "rb") as fh:
            head = fh.read(524288)
    except OSError:
        return ""
    for raw in head.split(b"\n"):
        if b'"type":"user"' not in raw and b'"type": "user"' not in raw:
            continue
        try:
            obj = json.loads(raw)
        except ValueError:
            continue
        if obj.get("type") != "user" or obj.get("isSidechain") or obj.get("isMeta"):
            continue
        msg = obj.get("message") or {}
        content = msg.get("content")
        texts = []
        if isinstance(content, str):
            texts = [content]
        elif isinstance(content, list):
            texts = [p.get("text") or "" for p in content
                     if isinstance(p, dict) and p.get("type") == "text"]
        for t in texts:
            t = " ".join((t or "").split())
            if not t or t[0] in "<[" or t.startswith("Caveat"):
                continue
            return clip_text(t, limit)
    return ""


def session_cwd(path):
    """从会话文件头部读 cwd 字段，把编码目录名还原成真实项目路径；读不到返回空串。"""
    try:
        with open(path, "rb") as fh:
            head = fh.read(262144)
    except OSError:
        return ""
    for raw in head.split(b"\n"):
        try:
            obj = json.loads(raw)
        except ValueError:
            continue
        cwd = obj.get("cwd")
        if isinstance(cwd, str) and cwd:
            return cwd
    return ""


def fmt_wan(n):
    """token 数换算成万并四舍五入保留 1 位小数：1821253 -> '182.1'"""
    return f"{int(n / 1000 + 0.5) / 10:.1f}"


# 会话文件尾部会追加这些"记账"记录，它们不是对话内容，却常常写在报错之后。
# 只盯最后一行就会被它们挡住，把已经 429 死掉的会话误判成"正常"（v3.6 修复）。
_SESS_META_TYPES = {
    "last-prompt", "cost-state", "atis-latch", "file-history-snapshot",
    "summary", "permission-mode", "queued-command", "system-metadata",
}


def _sess_text_of(msg):
    """从 message.content 里取第一段文本。"""
    content = msg.get("content") if isinstance(msg, dict) else None
    if isinstance(content, list):
        for part in content:
            if isinstance(part, dict) and part.get("text"):
                return str(part["text"])
    if isinstance(content, str):
        return content
    return ""


def _sess_error_of(obj):
    """从一条会话记录里取报错原文；不是报错记录就返回 None。

    v4.1 修正：<synthetic> 不等于报错。真实会话里存在
    isApiErrorMessage=false、model="<synthetic>"、内容为 "No response requested."
    的正常收尾记录，旧实现只看 model 就判错，会把已经正常结束的会话误判成卡住。
    现在必须 isApiErrorMessage=True 才算报错；该字段缺失（老版本 CLI）时，
    只在文本确实像报错时才按报错处理。
    """
    if not isinstance(obj, dict):
        return None
    if obj.get("type") == "system" and obj.get("subtype") == "api_error":
        err = obj.get("error")
        txt = "api_error"
        if isinstance(err, dict):
            txt = err.get("formatted") or err.get("message") or "api_error"
        return clip_text(str(txt), 110)
    msg = obj.get("message")
    if not isinstance(msg, dict):
        return None
    flag = obj.get("isApiErrorMessage")
    if flag is False:
        return None                      # 明确标注"这不是 API 报错"，正常记录
    text = _sess_text_of(msg)
    if flag is True:
        return clip_text(text, 110) if text else tr("错误提示未恢复", "error notice not recovered")
    # 字段缺失：只有 synthetic 且文本像报错才认
    if msg.get("model") == "<synthetic>" and text and (
            RATE_RE.search(text) or AUTH_RE.search(text) or "API Error" in text):
        return clip_text(text, 110)
    return None


def _sess_retry_state(obj):
    """从一条会话记录里取 CLI 自己的重试状态。

    Claude Code 每次内部重发都会写一条 api_error，里面带着服务端让它等多久、
    现在是第几次重试、总共会重试几次：
        {"subtype":"api_error","retryInMs":36705,"retryAttempt":10,
         "maxRetries":10,"source":"request_retry", ...}
    这是"CLI 还在自己重试"还是"CLI 已经放弃"的确定信号，比"文件多久没动"准得多。

    返回 (attempt, max_retries, retry_in_ms, source)；取不到就返回 None。
    """
    if not isinstance(obj, dict):
        return None
    if not (obj.get("type") == "system" and obj.get("subtype") == "api_error"):
        return None

    def _int(key):
        v = obj.get(key)
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return None
        return int(v)

    attempt, total, wait = _int("retryAttempt"), _int("maxRetries"), _int("retryInMs")
    if attempt is None and total is None and wait is None:
        return None
    return (attempt, total, wait, obj.get("source") or "")


def claude_stuck(session_file):
    """会话是否停在报错上。

    判定规则（v4.1 修正）：从文件尾往前找**最后一条真实记录**（跳过
    last-prompt / cost-state 这类记账行），只看这一条：
      · 它不是报错 → 会话正常/已恢复，立刻返回"没卡住"，不再往前翻历史错误；
      · 它是报错   → 卡住，再继续往前找**同一次失败**里最近的 api_error 拿重试状态。

    v4.0 的回归：为了顺路采集重试状态而一直往前扫，导致"历史报错"覆盖了
    后面已经出现的正常回复——会话明明恢复了还被判成卡住，甚至误发「继续」。

    第三个返回值是 CLI 自己的重试状态（见 _sess_retry_state），供调用方
    判断"还在重试别插手"还是"已放弃可以接管"。

    第四个返回值 gave_up：最后一条报错是不是 CLI 用完重试次数后写出的
    放弃消息。是的话说明进程已经退出，可以立刻接管。

    注意：CLI 放弃时会在最后一条 api_error 后面追加一条放弃消息，那条不带
    重试字段。所以最后一条是放弃消息时要继续往前找最近的 api_error，才能拿到
    "它到底重试到第几次"——否则永远拿不到状态，只能退回静默门槛。
    往前找时一旦遇到正常记录就停：那之前的 api_error 属于更早的失败，不能算这次的。
    """
    try:
        size = os.path.getsize(session_file)
        with open(session_file, "rb") as fh:
            fh.seek(max(0, size - 131072))
            lines = fh.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return False, None, None, False

    retry = None
    err = None
    is_final_notice = False
    for raw in reversed(lines):
        raw = raw.strip()
        if not raw:
            continue
        try:
            obj = json.loads(raw)
        except ValueError:
            continue          # 尾部截断的半行，跳过
        if not isinstance(obj, dict):
            continue
        if obj.get("type") in _SESS_META_TYPES:
            continue          # 记账行，不是对话内容

        if err is None:
            # 还没定性：这一条就是"最后一条真实记录"，直接决定卡没卡住
            e = _sess_error_of(obj)
            if not e:
                return False, None, None, False   # 最后一条是正常记录 → 没卡住
            err = e
            is_api_error = (obj.get("type") == "system" and obj.get("subtype") == "api_error")
            is_final_notice = not is_api_error
            if is_api_error:
                retry = _sess_retry_state(obj)   # 自带重试字段，收工
                break
            continue          # 放弃消息：继续往前找同一次失败的 api_error
        else:
            # 正在为"放弃消息"往前找重试状态
            if obj.get("type") == "system" and obj.get("subtype") == "api_error":
                retry = _sess_retry_state(obj)
                break
            if not _sess_error_of(obj):
                break         # 遇到正常记录：再往前就是更早的失败了，不能借用

    if err is None:
        return False, None, None, False
    # 最后一条是放弃消息、且重试次数已用尽 → CLI 已经放弃并退出，可以立刻接管
    gave_up = bool(is_final_notice and retry
                   and retry[0] is not None and retry[1]
                   and retry[0] >= retry[1])
    return True, err, retry, gave_up


def fmt_elapsed(sec):
    sec = max(0, int(sec))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def human_dur(sec):
    """人话版时长：83 -> '1 分 23 秒' / '1m 23s'"""
    sec = max(0, int(round(sec)))
    if sec < 60:
        return tr(f"{sec} 秒", f"{sec}s")
    m, s = divmod(sec, 60)
    if m < 60:
        return tr(f"{m} 分" if s == 0 else f"{m} 分 {s:02d} 秒",
                  f"{m}m" if s == 0 else f"{m}m {s:02d}s")
    h, m2 = divmod(m, 60)
    return tr(f"{h} 小时 {m2:02d} 分", f"{h}h {m2:02d}m")


def human_size(n):
    n = abs(int(n))
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / 1024 / 1024:.2f} MB"


def human_clock(ts=None):
    """把时间戳转成 '14:24:01'"""
    return datetime.datetime.fromtimestamp(ts if ts else time.time()).strftime("%H:%M:%S")


def clip_text(s, limit=110):
    s = " ".join((s or "").split())
    return s if len(s) <= limit else s[:limit] + "…"


def explain_error(text):
    """把 CLI 输出里的技术错误翻译成一句人话；识别不出就返回空串。"""
    t = text or ""
    if RATE_RE.search(t):
        return tr("账号每分钟的 token 用量超了（429 限流），不是程序出错",
                  "per-minute token quota exceeded (429 rate limit), not a program error")
    if AUTH_RE.search(t):
        return tr("API Key 无效或已过期（401/403 认证失败）",
                  "API key invalid or expired (401/403 auth failure)")
    if re.search(r"ENOENT|not found|不是内部或外部命令", t, re.I):
        return tr("找不到 claude/codex 命令，可能没装好或不在 PATH 里",
                  "claude/codex command not found; may not be installed or not in PATH")
    if re.search(r"ECONN|ETIMEDOUT|timeout|network|socket", t, re.I):
        return tr("网络连不上 Anthropic 服务（超时/断连），可能需要检查代理",
                  "can't reach the Anthropic service (timeout/disconnect); check your proxy")
    return ""


def brief_tool(name, inp):
    """把工具调用压成一句话：调用 Read：ad-pos/index.vue"""
    inp = inp or {}
    if name in ("Read", "Write", "Edit", "MultiEdit", "NotebookEdit"):
        p = inp.get("file_path") or inp.get("notebook_path") or ""
        return os.path.basename(p) if p else ""
    if name == "Bash":
        return clip_text(inp.get("command", ""), 70)
    if name in ("Glob", "Grep"):
        return clip_text(inp.get("pattern", ""), 60)
    if name == "WebFetch":
        return clip_text(inp.get("url", ""), 60)
    if name == "Task":
        return clip_text(inp.get("description", ""), 50)
    for v in inp.values():
        if isinstance(v, str) and v.strip():
            return clip_text(v, 50)
    return ""


def short_path(p):
    """把用户主目录缩成 ~，长路径保留尾部，便于在窄列里辨认"""
    if not p:
        return ""
    home = os.path.expanduser("~")
    q = p
    if home and os.path.normcase(q).startswith(os.path.normcase(home)):
        q = "~" + q[len(home):]
    # 只有 Windows 才把 / 显示成 \；macOS / Linux 上强转会把 /Users/u/p 显示成 \Users\u\p
    return q.replace("/", "\\") if os.name == "nt" else q


def default_monitor(**kw):
    cfg = {
        "id": uuid.uuid4().hex[:8],
        "name": "",
        "engine": "claude",
        "mode": "managed",          # managed / watch
        "proj_dir": "",
        "task": "",
        "session_id": "",           # 空 = 最新会话；否则锁定指定会话
        "interval": DEFAULTS["interval"],
        "max_retry": DEFAULTS["max_retry"],
        "cooldown": DEFAULTS["cooldown"],   # 同一卡死状态重复触发的冷却秒数
        # 兜底静默门槛：读不到 CLI 重试状态时，文件这么多秒没动静才接管（0=立即）
        "stale": DEFAULTS["stale"],
        "backoff": DEFAULTS["backoff"],     # 首次续跑前等待秒数，之后逐次翻倍
        "backoff_max": DEFAULTS["backoff_max"],  # 单次等待上限（翻倍封顶）
        "skip_perm": True,
        "err_patterns": [],       # 自定义错误正则（每行一条），命中即自动续跑
    }
    cfg.update(kw)
    return cfg


def read_config():
    """读配置；首次迁移程序目录里的旧 config.json 到用户数据目录。"""
    if not os.path.exists(CFG_PATH) and os.path.exists(LEGACY_CFG_PATH):
        try:
            os.makedirs(DATA_DIR, exist_ok=True)
            shutil.copyfile(LEGACY_CFG_PATH, CFG_PATH)
        except OSError:
            pass
    for path in (CFG_PATH, LEGACY_CFG_PATH):
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            return data
    return {}


def valid_defaults(d):
    """校验自定义默认参数：每项必须是合法整数且在范围内，且首次等待<=等待上限。
    合法返回规范化后的 dict，否则返回 None（调用方回退内置默认值，不让坏配置进内存）。"""
    if not isinstance(d, dict):
        return None
    out = {}
    for k, (lo, hi) in PARAM_BOUNDS.items():
        v = d.get(k, BUILTIN_DEFAULTS[k])
        try:
            v = int(v)
        except (TypeError, ValueError):
            return None
        if not lo <= v <= hi:
            return None
        out[k] = v
    if out["backoff"] > out["backoff_max"]:
        return None
    return out


def load_prefs():
    """把 config.json 里的语言、续跑语句与自定义默认参数读进全局（构建界面前调用，幂等）。"""
    data = read_config()
    if data.get("lang") in ("zh", "en"):
        PREFS["lang"] = data["lang"]
    for k in ("resume_zh", "resume_en"):
        v = data.get(k)
        if isinstance(v, str) and v.strip():
            PREFS[k] = v.strip()
    # 先回退内置值再套用自定义，保证重复调用幂等；坏配置整份忽略
    DEFAULTS.clear()
    DEFAULTS.update(BUILTIN_DEFAULTS)
    v = valid_defaults(data.get("defaults"))
    if v:
        DEFAULTS.update(v)


# ---------------- 托盘常驻 / 开机自启 ----------------

def tray_available():
    """pystray + Pillow 是否齐全；缺失时界面把托盘开关置灰。"""
    return pystray is not None and Image is not None


def _tray_image():
    """优先复用现成图标，缺文件时画一个占位图，保证托盘一定能起来。"""
    for p in (ICON_PNG, ICON_PATH):
        if os.path.exists(p):
            try:
                return Image.open(p)
            except Exception:
                pass
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((6, 6, 58, 58), fill=(47, 111, 235, 255))
    d.line((20, 34, 44, 34), fill="white", width=5)
    return img


class TrayIcon:
    """系统托盘图标。pystray 在独立线程跑消息循环，回调只往 Tk 队列放命令，
    不跨线程直接调 Tkinter（沿用 socket 唤窗那套约定）。"""

    def __init__(self, app):
        self.app = app
        self.icon = None
        self.thread = None

    def is_running(self):
        return self.icon is not None and self.thread is not None and self.thread.is_alive()

    def start(self):
        if not tray_available() or self.is_running():
            return False
        menu = pystray.Menu(
            pystray.MenuItem(lambda *_a: tr("显示窗口", "Show window"),
                             lambda *_a: self.app._act_q.put("activate"), default=True),
            pystray.MenuItem(lambda *_a: tr("打开日志目录", "Open logs"),
                             lambda *_a: self.app._act_q.put("open_logs")),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(lambda *_a: tr("退出", "Quit"),
                             lambda *_a: self.app._act_q.put("quit")),
        )
        self.icon = pystray.Icon("watchdog", _tray_image(), f"看门狗 v{VERSION}", menu)
        self.thread = threading.Thread(target=self.icon.run, daemon=True, name="watchdog-tray")
        self.thread.start()
        return True

    def stop(self):
        if self.icon is not None:
            try:
                self.icon.stop()
            except Exception:
                pass
        self.icon = None
        self.thread = None

    def notify(self, message):
        if self.icon is None:
            return
        try:
            self.icon.notify(message, tr("看门狗", "Watchdog"))
        except Exception:
            pass


def _autostart_argv():
    """开机自启要执行的命令：打包后直接跑 exe，否则用 pythonw 跑源码（不弹黑窗）。"""
    if getattr(sys, "frozen", False):
        return [os.path.abspath(sys.executable)]
    exe = os.path.abspath(sys.executable)
    if os.name == "nt":
        base, name = os.path.split(exe)
        if name.lower() == "python.exe":
            alt = os.path.join(base, "pythonw.exe")
            if os.path.exists(alt):
                exe = alt
    return [exe, os.path.abspath(__file__)]


def _win_quote(s):
    """CreateProcess 参数引号规则：整体包起来，内部双引号转义。"""
    return '"%s"' % s.replace('"', '\\"')


def set_autostart(enabled):
    """开 / 关开机自启，返回 (是否成功, 错误说明)。只动当前用户，无需管理员。"""
    argv = _autostart_argv()
    try:
        if os.name == "nt":
            import winreg
            cmd = " ".join(_win_quote(a) for a in argv)
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
                if enabled:
                    winreg.SetValueEx(key, AUTOSTART_KEY, 0, winreg.REG_SZ, cmd)
                else:
                    try:
                        winreg.DeleteValue(key, AUTOSTART_KEY)
                    except FileNotFoundError:
                        pass
        elif sys.platform == "darwin":
            agent_dir = os.path.expanduser("~/Library/LaunchAgents")
            path = os.path.join(agent_dir, _LAUNCHD_LABEL + ".plist")
            if enabled:
                os.makedirs(agent_dir, exist_ok=True)
                with open(path, "wb") as fh:
                    plistlib.dump({"Label": _LAUNCHD_LABEL, "ProgramArguments": argv,
                                   "RunAtLoad": True, "KeepAlive": False}, fh)
                subprocess.run(["launchctl", "unload", path], capture_output=True, check=False)
                r = subprocess.run(["launchctl", "load", path],
                                   capture_output=True, text=True, check=False)
                if r.returncode != 0:
                    return False, (r.stderr or r.stdout or "launchctl load failed").strip()
            elif os.path.exists(path):
                subprocess.run(["launchctl", "unload", path], capture_output=True, check=False)
                os.remove(path)
        else:
            auto_dir = os.path.expanduser("~/.config/autostart")
            path = os.path.join(auto_dir, "Watchdog.desktop")
            if enabled:
                os.makedirs(auto_dir, exist_ok=True)
                content = ("[Desktop Entry]\nType=Application\nName=Watchdog\n"
                           "Comment=Auto resume Claude Code / Codex on rate limits\n"
                           f"Exec={' '.join(shlex.quote(a) for a in argv)}\n"
                           f"Icon={shlex.quote(ICON_PNG)}\nTerminal=false\n"
                           "X-GNOME-Autostart-enabled=true\n")
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(content)
            elif os.path.exists(path):
                os.remove(path)
        return True, ""
    except Exception as e:
        return False, str(e)


# ---------------- 运行期进度跟随 ----------------

class SessionTail(threading.Thread):
    """运行期间实时跟随 Claude 的会话 JSONL，把它的动作翻译成日志。

    为什么要它：`claude -p` 在结束前不打印过程，只把最终结果给 stdout，
    所以续跑期间日志会空白好几分钟（用户看到的就是"卡住了没反应"）。
    这里换个数据源——直接读它正在写的会话文件，边跑边翻译。
    """

    SKIP_TYPES = {"attachment", "queue-operation", "file-history-snapshot", "summary"}

    def __init__(self, path, log, stop_evt, t0):
        super().__init__(daemon=True)
        self.path = path
        self.log = log
        self.stop_evt = stop_evt
        self.t0 = t0
        self.base = 0          # 启动时的文件大小
        self.actions = 0       # 助手动作条数（说了什么 / 调了什么工具）
        self.errors = 0        # 服务端 429 次数
        self._off = 0
        self._buf = b""
        self._last_log = 0.0
        self._last_beat = 0.0
        self._last_err = 0.0
        self._recent = []

    # --- 外部可读 ---
    def growth(self):
        try:
            return max(0, os.path.getsize(self.path) - self.base)
        except OSError:
            return 0

    # --- 线程主体 ---
    def run(self):
        try:
            self.base = os.path.getsize(self.path)
        except OSError:
            self.base = 0
        self._off = self.base
        now = time.time()
        self._last_beat = now
        while not self.stop_evt.is_set():
            self._pump()
            now = time.time()
            # 30 秒一次心跳，但刚有进展就不重复刷
            if now - self._last_beat >= 30 and now - self._last_log >= 12:
                self._last_beat = now
                self.log(tr(f"[运行中] 已跑 {human_dur(now - self.t0)} · {self.actions} 条动作 · "
                            f"会话增长 {human_size(self.growth())}",
                            f"[Running] {human_dur(now - self.t0)} elapsed · {self.actions} actions · "
                            f"session grew {human_size(self.growth())}"))
                self._last_log = now
            time.sleep(1.0)
        self._pump()

    def _pump(self):
        try:
            size = os.path.getsize(self.path)
        except OSError:
            return
        if size <= self._off:
            return
        try:
            with open(self.path, "rb") as fh:
                fh.seek(self._off)
                chunk = fh.read(size - self._off)
        except OSError:
            return
        self._off += len(chunk)
        parts = (self._buf + chunk).split(b"\n")
        self._buf = parts.pop()
        for raw in parts:
            self._handle(raw)

    def _emit(self, text):
        self._recent = (self._recent + [text])[-12:]
        if self._recent.count(text) > 1:      # 重试会把同一条内容重写，去重
            return
        self._last_log = time.time()
        self.log(text)

    def _handle(self, raw):
        line = raw.strip()
        if not line:
            return
        try:
            obj = json.loads(line.decode("utf-8", "replace"))
        except ValueError:
            return
        typ = obj.get("type")
        if typ in self.SKIP_TYPES:
            return
        if typ == "system" and obj.get("subtype") == "api_error":
            self.errors += 1
            now = time.time()
            if self.errors == 1 or now - self._last_err >= 20:
                self._last_err = now
                why = _sess_error_of(obj) or tr("服务端报错", "server error")
                if self.errors == 1:
                    self.log(tr(f"[重发] 服务端报错，Claude 自己在重发同一请求（第 1 次）：{why}",
                                f"[Retry] server error, Claude is resending the same request itself "
                                f"(1st time): {why}"), "warn")
                    self.log(tr(f"↳ 这是 CLI 内部重试：不发「{resume_prompt()}」，对话里也不会多出消息",
                                f"↳ This is an internal CLI retry: no \"{resume_prompt()}\" is sent, "
                                "nothing extra lands in the conversation"), "info")
                else:
                    self.log(tr(f"[重发] 还在报错，Claude 已内部重发 {self.errors} 次"
                                f"（这些都不进对话）：{why}",
                                f"[Retry] still erroring, Claude has internally resent {self.errors} times "
                                f"(none of these enter the conversation): {why}"), "warn")
            return
        if typ != "assistant" or obj.get("isApiErrorMessage"):
            return
        for block in ((obj.get("message") or {}).get("content") or []):
            if not isinstance(block, dict):
                continue
            kind = block.get("type")
            if kind == "text":
                txt = (block.get("text") or "").strip()
                if len(txt) > 1:
                    self.actions += 1
                    self._emit(tr(f"[进展] 助手：{clip_text(txt)}",
                                  f"[Progress] assistant: {clip_text(txt)}"))
            elif kind == "tool_use":
                self.actions += 1
                name = block.get("name") or tr("工具", "tool")
                brief = brief_tool(block.get("name", ""), block.get("input") or {})
                if brief:
                    self._emit(tr(f"[进展] 调用 {name}：{brief}",
                                  f"[Progress] calling {name}: {brief}"))
                else:
                    self._emit(tr(f"[进展] 调用 {name}",
                                  f"[Progress] calling {name}"))


# ---------------- 核心 Watchdog（每个监控项一个实例） ----------------

class Watchdog:
    def __init__(self, cfg, log_fn):
        self.cfg = cfg
        self.log = log_fn            # log_fn(msg, level)，由外层补项目名前缀
        self.stop_evt = threading.Event()
        self._proc = None
        self._lock = threading.Lock()
        self.stats = {"polls": 0, "resumes": 0, "rate_hits": 0}
        self.phase = ("running",)   # (code, *args)，显示时经 fmt_phase 按当前语言转文本
        self.last_stuck = None       # (指纹, 时间戳)，避免同一卡死状态被反复触发
        self._sess_file = None       # 当前盯着的会话文件（运行期跟随进度用）
        self._last_run = {}          # 上一次 CLI 运行的结果摘要
        self._resume_sid = ""        # 触发时钉死的续跑目标会话 id（防 --continue 串台）
        self._err_res = self._compile_err_patterns()   # 自定义错误规则（编译后的正则）

    def stop(self):
        self.stop_evt.set()
        with self._lock:
            p = self._proc
        if p and p.poll() is None:
            self._kill_tree(p)

    def _compile_err_patterns(self):
        """把配置里的自定义错误规则编成正则；非法的跳过并提示（不拦启动）"""
        raw = self.cfg.get("err_patterns") or []
        if isinstance(raw, str):
            raw = raw.splitlines()
        out = []
        for p in raw:
            p = str(p).strip()
            if not p:
                continue
            try:
                out.append((p, re.compile(p, re.I)))
            except re.error:
                self.log(tr(f"[配置] 错误规则「{clip_text(p, 40)}」不是合法正则，已忽略",
                            f"[Config] error rule '{clip_text(p, 40)}' is not a valid regex, ignored"),
                         "warn")
        return out

    def _match_retryable(self, text):
        """CLI 输出/报错文本是否命中"可续跑"错误：内置 429 限流或任一自定义规则。
        返回 "rate"、命中的规则原文；未命中返回 None。"""
        t = text or ""
        if RATE_RE.search(t):
            return "rate"
        for p, rex in self._err_res:
            if rex.search(t):
                return p
        return None

    @staticmethod
    def _pg_alive(pgid):
        """进程组里是否还有活进程（组长退出不代表整组都没了）。"""
        try:
            os.killpg(pgid, 0)
            return True
        except ProcessLookupError:
            return False
        except (OSError, AttributeError):
            return False

    @classmethod
    def _kill_tree(cls, p):
        """按进程树杀子进程。

        Windows：npm 的 claude.cmd/codex.cmd 只是 shim，真实进程树是 cmd.exe → node.exe；
        terminate 只杀 cmd.exe，node 成孤儿继续写会话（再启动就是同会话双进程），必须 taskkill /T。

        macOS / Linux：子进程用 start_new_session=True 起在自己的进程组里，
        直接 killpg 杀整组；不加进程组的话 kill 只会打到 shim，node 一样变孤儿。
        v4.1：先存好 pgid（组长退出后 getpgid 会失败），SIGTERM 后确认**整组**清空，
        仍有残留再对整组 SIGKILL——不再把"组长退出"当成"整组退出"。
        """
        if os.name == "nt":
            try:
                r = subprocess.run(
                    ["taskkill", "/PID", str(p.pid), "/T", "/F"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=subprocess.CREATE_NO_WINDOW, timeout=5,
                )
                if r.returncode == 0:
                    return
            except (OSError, subprocess.SubprocessError):
                pass
        else:
            pgid = None
            try:
                pgid = os.getpgid(p.pid)
            except (OSError, AttributeError):
                pgid = None
            if pgid is not None:
                try:
                    os.killpg(pgid, signal.SIGTERM)
                except (OSError, ProcessLookupError):
                    pass
                deadline = time.time() + 3.0
                while time.time() < deadline:
                    try:
                        p.wait(timeout=0.2)      # 顺手回收组长
                    except subprocess.TimeoutExpired:
                        pass
                    except OSError:
                        pass
                    if not cls._pg_alive(pgid):
                        return
                # 宽限期满仍有后代活着（常见于 node 忽略 SIGTERM）：整组强杀
                try:
                    os.killpg(pgid, signal.SIGKILL)
                except (OSError, ProcessLookupError):
                    pass
                try:
                    p.wait(timeout=2)
                except (subprocess.TimeoutExpired, OSError):
                    pass
                return
        try:
            p.terminate()
        except OSError:
            pass

    def _sleep_stoppable(self, seconds, countdown=False):
        end = time.time() + seconds
        marks = [m for m in (900, 600, 300, 180, 120, 60, 30, 10) if m < seconds] if countdown else []
        while time.time() < end:
            if self.stop_evt.is_set():
                return False
            left = end - time.time()
            if marks and left <= marks[0]:
                self.log(tr(f"[等待] 还剩 {human_dur(marks[0])}",
                            f"[Wait] {human_dur(marks[0])} remaining"))
                marks.pop(0)
            time.sleep(min(0.5, max(0.05, left)))
        return True

    def _run_cli(self, engine, prompt, resume, attempt=None, total=None, why=""):
        # 续跑目标优先级：配置锁定的会话 > 触发/首轮时钉死的目标 > --continue（目录里最新）。
        # 只写 --continue 会续到"目录里最新"的那个，等待期间用户另开会话就会串台。
        sid = ""
        if resume:
            if self.cfg.get("mode") == "watch":
                sid = (self.cfg.get("session_id") or "").strip()
            if not sid:
                sid = (self._resume_sid or "").strip()
        cmd = self._build_cmd(engine, resume, self.cfg.get("skip_perm", True), sid)
        exe = find_cli(engine)
        if not exe:
            self.log(tr(f"[错误] 未找到 {engine} 命令，请确认已安装并在 PATH 中",
                        f"[Error] {engine} command not found; make sure it's installed and in PATH"),
                     "error")
            return 127, ""
        cmd[0] = exe
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        self._last_run = {}

        # --- 启动说明：让人看懂这行命令到底在干嘛 ---
        head = (tr(f"第 {attempt}/{total} 次", f"attempt {attempt}/{total}") if attempt
                else tr("本次", "this run"))
        goal = (tr("接着卡住的会话继续说", "continuing the stuck session") if resume
                else tr("开一个新会话执行任务", "starting a new session for the task"))
        why_txt = ((f"：{why}" if why else "") if PREFS["lang"] != "en"
                   else (f": {why}" if why else ""))
        self.log(tr(f"[执行] 启动 {engine} 进程（{head}），{goal}",
                    f"[Exec] starting {engine} process ({head}), {goal}") + why_txt)
        self.log(tr(f"↳ 命令：{' '.join(os.path.basename(c) for c in cmd)}",
                    f"↳ Command: {' '.join(os.path.basename(c) for c in cmd)}"))
        self.log(tr(f"↳ 交互方式：无窗口运行（跑完就退），指令「{clip_text(prompt, 20)}」从 stdin 送进去，"
                    "不走命令行参数（免得引号/换行被拆坏）",
                    f"↳ Windowless run (exits when done); the prompt \"{clip_text(prompt, 20)}\" is fed via "
                    "stdin, not as an argument (so quotes/newlines can't get mangled)"))
        if resume:
            self.log(tr(f"↳ 计次：每启动一次续跑，对话里就多 1 条「{resume_prompt()}」；"
                        "Claude 内部重发不会写进对话",
                        f"↳ Counting: each resume adds 1 \"{resume_prompt()}\" message to the conversation; "
                        "Claude's internal retries are not written in"))
        else:
            self.log(tr("↳ 计次：这次会把任务描述作为新会话的第 1 条消息写进对话",
                        "↳ Counting: the task description becomes the 1st message of the new session"))
        if self.cfg.get("skip_perm", True):
            self.log(tr("↳ 权限：已跳过确认，不会弹窗卡住（代价是它改文件/执行命令不再问你）",
                        "↳ Permissions: confirmations skipped, no popup can block it (the tradeoff: it "
                        "edits files/runs commands without asking you)"))

        t0 = time.time()
        # 只有"接着已有会话"时才值得跟随会话文件；新开任务的会话要等它建出来
        sess = self._current_session_file() if resume else None
        base_size = 0
        if sess:
            try:
                base_size = os.path.getsize(sess)
            except OSError:
                base_size = 0
            self.log(tr(f"↳ 会话：{os.path.splitext(os.path.basename(sess))[0][:8]}"
                        f"（已有 {human_size(base_size)}），下面边跑边报它做了什么",
                        f"↳ Session: {os.path.splitext(os.path.basename(sess))[0][:8]} "
                        f"({human_size(base_size)} so far); its actions will be reported as it runs"))

        tail = None
        tail_stop = threading.Event()
        if sess:
            tail = SessionTail(sess, self.log, tail_stop, t0)
            tail.start()
        try:
            with self._lock:
                # v4.1 修竞态：stop() 可能已经跑过并看到 _proc=None 就返回了。
                # 所以在持锁启动前再查一次 stop_evt，否则"点了停止还起进程"，
                # 停止后仍会留下一个继续写会话的 claude/node。
                if self.stop_evt.is_set():
                    self.log(tr("[停止] 已收到停止指令，不再启动进程",
                                "[Stop] stop requested, not starting the process"), "warn")
                    return 127, ""
                # Windows 用 CREATE_NO_WINDOW 藏掉黑框；macOS/Linux 用 start_new_session
                # 把子进程放进独立进程组，_kill_tree 才能整组杀（否则 node 会变孤儿继续写会话）
                popen_kw = {"creationflags": flags} if os.name == "nt" else {"start_new_session": True}
                self._proc = subprocess.Popen(
                    cmd, cwd=self.cfg["proj_dir"], stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, encoding="utf-8", errors="replace",
                    env=cli_env(),          # GUI 启动时 PATH 不全，子进程要补齐
                    **popen_kw,
                )
            proc = self._proc
            try:
                proc.stdin.write(prompt + "\n")
                proc.stdin.close()
            except (OSError, ValueError):
                pass
            lines = []
            try:
                for line in proc.stdout:
                    line = line.rstrip()
                    if line:
                        lines.append(line)
                        self.log(tr("[原始] ", "[Raw] ") + line, "stream")
                rc = proc.wait()
            except (OSError, ValueError) as e:
                lines.append(str(e))
                rc = -1
        except OSError as e:
            self.log(tr(f"[错误] 启动子进程失败: {e}",
                        f"[Error] failed to start subprocess: {e}"), "error")
            return 127, ""
        finally:
            tail_stop.set()
            if tail is not None:
                tail.join(timeout=2.0)
            with self._lock:
                self._proc = None

        out = "\n".join(lines)
        dur = time.time() - t0
        grew = tail.growth() if tail else 0
        acts = tail.actions if tail else 0
        self._last_run = {"rc": rc, "dur": dur, "t0": t0, "growth": grew, "actions": acts,
                          "internal_retries": tail.errors if tail else 0}
        detail = (tr(f" · 会话 +{human_size(grew)} · {acts} 条动作",
                     f" · session +{human_size(grew)} · {acts} actions") if tail else "")
        if tail is not None and tail.errors:
            detail += tr(f" · 内部重发 {tail.errors} 次", f" · {tail.errors} internal retries")
        if self.stop_evt.is_set():
            self.log(tr(f"[停止] 已中止这次运行（跑了 {human_dur(dur)}）",
                        f"[Stop] this run was aborted ({human_dur(dur)} elapsed)"), "warn")
        elif rc == 0:
            self.log(tr(f"[完成] 进程正常退出 · 用时 {human_dur(dur)}{detail}",
                        f"[Done] process exited cleanly · took {human_dur(dur)}{detail}"), "ok")
        else:
            self.log(tr(f"[完成] 进程结束（退出码 {rc}）· 用时 {human_dur(dur)}{detail}",
                        f"[Done] process ended (exit code {rc}) · took {human_dur(dur)}{detail}"),
                     "info" if self._match_retryable(out) else "warn")
        return rc, out

    def _current_session_file(self):
        """当前要跟踪的会话文件：优先盯到的那个，其次钉死的续跑目标，否则按配置解析"""
        f = getattr(self, "_sess_file", None)
        if f and os.path.isfile(f):
            return f
        if self.cfg.get("engine") != "claude":
            return None
        proj = self.cfg.get("proj_dir") or ""
        sid = (self.cfg.get("session_id") or "").strip() or (self._resume_sid or "").strip()
        if sid:
            p = os.path.join(claude_session_dir(proj), sid + ".jsonl")
            return p if os.path.isfile(p) else None
        return latest_claude_session(proj)

    @staticmethod
    def _build_cmd(engine, resume, skip_perm, session_id=""):
        """session_id 非空时精确续该会话；否则续目录下最近的那个"""
        if engine == "claude":
            cmd = ["claude", "-p"]
            if resume:
                if session_id:
                    cmd += ["--resume", session_id]
                else:
                    cmd.append("--continue")
            if skip_perm:
                cmd.append("--dangerously-skip-permissions")
        else:
            if resume:
                cmd = ["codex", "exec", "resume"]
                cmd += [session_id] if session_id else ["--last"]
            else:
                cmd = ["codex", "exec"]
            cmd.append("--skip-git-repo-check")
            if skip_perm:
                cmd.append("--dangerously-bypass-approvals-and-sandbox")
        return cmd

    def _snapshot_sessions(self):
        """启动 CLI 前记下项目目录里已有的会话 id，用于事后识别"这轮新建的那个"。"""
        if self.cfg.get("engine") != "claude":
            return set()
        proj = self.cfg.get("proj_dir") or ""
        try:
            return {os.path.splitext(os.path.basename(f))[0]
                    for f in glob.glob(os.path.join(claude_session_dir(proj), "*.jsonl"))}
        except OSError:
            return set()

    def _lock_resume_target(self, since):
        """托管首轮被限速后，找出这轮任务实际新建的会话并钉死成续跑目标。
        不钉死的话 --continue 会续"目录里最新"，期间用户在同目录另开 claude 就串台。

        v4.1：不再用 os.path.getctime() 判断"新建"——macOS / Linux 的 ctime 是
        inode 元数据变更时间，不是创建时间；同项目的旧会话只要在本轮被写过，
        也会被当成"新建"，从而把「继续」写进别人的会话。
        现在优先取"启动前快照里没有的新增 id"，并校验会话里的 cwd 属于本项目。
        """
        if self.cfg.get("engine") != "claude":
            return
        proj = self.cfg.get("proj_dir") or ""
        before = getattr(self, "_pre_sids", None) or set()
        try:
            files = glob.glob(os.path.join(claude_session_dir(proj), "*.jsonl"))
        except OSError:
            return
        if not files:
            return
        # 1) 新增 id 优先（最可靠）
        new_files = [f for f in files
                     if os.path.splitext(os.path.basename(f))[0] not in before]
        # 2) 校验 cwd 属于本项目，剔掉同目录下别人的会话
        target = _norm_path(proj)
        if target:
            verified = [f for f in new_files if _norm_path(session_cwd(f)) == target]
            if verified:
                new_files = verified
        if new_files:
            try:
                f = max(new_files, key=os.path.getmtime)
            except OSError:
                return
        else:
            # 拿不到新增 id（例如首轮没建新文件）时退回"本轮之后被写过"，
            # 但仍然要过 cwd 校验；st_birthtime 只在 macOS 上作为辅助，不作为唯一依据。
            try:
                cand = [x for x in files if os.path.getmtime(x) >= since]
            except OSError:
                return
            if target:
                cand = [x for x in cand if _norm_path(session_cwd(x)) == target] or cand
            if not cand:
                return
            try:
                f = max(cand, key=os.path.getmtime)
            except OSError:
                return
        self._resume_sid = os.path.splitext(os.path.basename(f))[0]
        self.log(tr(f"↳ 续跑目标已钉死为会话 {self._resume_sid[:8]}（--resume），"
                    "不会续到目录里更新的其他会话",
                    f"↳ Resume target pinned to session {self._resume_sid[:8]} (--resume); "
                    "it won't drift to a newer session in the directory"), "info")

    def _continue_loop(self, first_hit="rate", first_wait=0, immediate=False):
        engine = self.cfg["engine"]
        backoff = self.cfg.get("backoff", 60)
        cap = self.cfg.get("backoff_max", 300)
        # first_wait：服务端在 retryInMs 里说的等待秒数。配置值比它短就抬到它，
        # 否则续跑会正好撞进 CLI 自己的重试窗口（实测第 7 次起要等 36 秒，
        # 而默认 backoff 常配成 30 秒）。只影响第一次，之后照常指数退避。
        # 注意：盯会话模式已经在判定阶段等过 retryInMs 了，不要再传进来重复等。
        if first_wait and first_wait > backoff:
            backoff = int(min(first_wait, max(cap, first_wait)))
            self.log(tr(f"↳ 服务端要求至少等 {human_dur(first_wait)}，首次等待已按它调整",
                        f"↳ Server asked for at least {human_dur(first_wait)}; "
                        "first wait adjusted to match"), "info")
        attempt = 0
        max_retry = self.cfg["max_retry"]
        self.stats["rate_hits"] += 1
        last_hit = first_hit       # 上一轮被打断的原因，决定下一轮续跑的说明文案
        try:
            while attempt < max_retry:
                if self.stop_evt.is_set():
                    self.log(tr("[停止] 你点了停止，本轮续跑中止",
                                "[Stop] stopped by user, this retry round is aborted"), "warn")
                    return False
                attempt += 1
                wait_now = 0 if (immediate and attempt == 1) else backoff
                if wait_now > 0:
                    self.phase = ("backoff", wait_now, attempt)
                    start_at = time.time() + wait_now
                    self.log(tr(f"[等待] 第 {attempt}/{max_retry} 次续跑将在 {human_dur(wait_now)}后开始"
                                f"（约 {human_clock(start_at)}）",
                                f"[Wait] retry {attempt}/{max_retry} starts in {human_dur(wait_now)} "
                                f"(around {human_clock(start_at)})"), "warn")
                    if not self._sleep_stoppable(wait_now, countdown=True):
                        self.log(tr("[停止] 你点了停止，本轮续跑中止",
                                    "[Stop] stopped by user, this retry round is aborted"), "warn")
                        return False
                else:
                    self.log(tr(f"[等待] CLI 已确认放弃，第 {attempt}/{max_retry} 次续跑立即开始",
                                f"[Wait] CLI confirmed it gave up; retry {attempt}/{max_retry} "
                                "starts right away"), "warn")
                backoff = min(backoff * 2, cap)

                self.phase = ("resume", attempt)
                if last_hit == "rate":
                    why = tr("上次被限流打断，接着往下做", "interrupted by rate limit, continuing")
                elif last_hit == "error":
                    why = tr("上次会话停在报错上，接着往下做", "session stopped on an error, continuing")
                else:
                    why = tr(f"上次被错误规则「{clip_text(last_hit, 30)}」打断，接着往下做",
                             f"interrupted by error rule '{clip_text(last_hit, 30)}', continuing")
                rc, out = self._run_cli(engine, resume_prompt(), resume=True,
                                        attempt=attempt, total=max_retry, why=why)
                run = getattr(self, "_last_run", {}) or {}
                grew, acts = run.get("growth", 0), run.get("actions", 0)
                if self.stop_evt.is_set():
                    return False

                hit = self._match_retryable(out)
                if hit:
                    last_hit = hit
                    self.stats["rate_hits"] += 1
                    if hit == "rate":
                        self.log(tr(f"[限速] 第 {attempt} 次续跑被打断：{explain_error(out)}",
                                    f"[Rate limit] retry {attempt} interrupted: {explain_error(out)}"),
                                 "error")
                    else:
                        self.log(tr(f"[自定义错误] 第 {attempt} 次续跑被打断：命中规则「{clip_text(hit, 40)}」",
                                    f"[Custom error] retry {attempt} interrupted: matched rule "
                                    f"'{clip_text(hit, 40)}'"), "error")
                    if acts > 0:
                        self.log(tr(f"↳ 这一轮是有进展的（{acts} 条动作，会话 +{human_size(grew)}），"
                                    "只是没跑完就被掐断",
                                    f"↳ This round made progress ({acts} actions, session +{human_size(grew)}), "
                                    "it just got cut off before finishing"), "info")
                    elif grew >= 2048:
                        self.log(tr(f"↳ 会话涨了 {human_size(grew)} 但没看到有效动作，"
                                    "可能一开局就被拦下来了",
                                    f"↳ Session grew {human_size(grew)} but no real actions were seen; "
                                    "it may have been blocked right at the start"), "info")
                    else:
                        self.log(tr("↳ 这一轮基本没推进：一开局就被拦下来了，再试也很难成功",
                                    "↳ This round made no progress: blocked right at the start; "
                                    "retrying will rarely succeed"), "info")
                    continue
                if AUTH_RE.search(out):
                    self.log(tr(f"[认证错误] {explain_error(out)}",
                                f"[Auth error] {explain_error(out)}"), "error")
                    self.log(tr("↳ 这种情况重试没用，已停下。请检查 ANTHROPIC_API_KEY / 登录状态 / 代理",
                                "↳ Retrying won't help here, stopped. Check ANTHROPIC_API_KEY / login / proxy"),
                             "info")
                    return False
                if rc == 0:
                    self.stats["resumes"] += 1
                    self.log(tr(f"<<< 续跑成功（第 {attempt} 次），这一回合已经结束，回到巡检",
                                f"<<< Resume succeeded (attempt {attempt}), this round is over, "
                                "back to watching"), "ok")
                else:
                    why = explain_error(out) or tr("CLI 自己退出了，原因看下面的原始输出",
                                                   "CLI exited on its own, see the raw output below")
                    self.log(tr(f"<<< 续跑结束，但没正常收尾（退出码 {rc}）：{why}",
                                f"<<< Resume ended but not cleanly (exit code {rc}): {why}"), "warn")
                    self.log(tr("↳ 不是限速问题，看门狗不会自动重试；需要的话点「启动」再跑一次",
                                "↳ Not a rate-limit issue; the watchdog won't auto-retry. "
                                "Click 'Start' to run again if needed"), "info")
                return True
            why_fin = (tr("限流", "rate limit") if last_hit == "rate" else
                       tr("报错", "error") if last_hit == "error" else
                       tr("规则「" + clip_text(last_hit, 30) + "」", "rule '" + clip_text(last_hit, 30) + "'"))
            self.log(tr(f"[放弃] 连续 {max_retry} 次都被错误打断（最后原因：{why_fin}），这轮先停手",
                        f"[Give up] interrupted {max_retry} times in a row (last cause: {why_fin}), "
                        "stopping for now"), "error")
            self.log(tr("↳ 建议：等十几分钟让服务恢复、关掉其他在跑的 Claude 窗口；"
                        "或在监控项里把「首次等待 / 等待上限」调大，少发几次无效的续跑",
                        "↳ Suggestion: wait 10+ minutes for the service to recover, close other running "
                        "Claude windows, or raise 'First wait / Max wait' in this monitor to send fewer "
                        "pointless retries"), "info")
            return False
        finally:
            self.phase = ("watching",) if self.cfg["mode"] == "watch" else ("running",)

    def loop_managed(self):
        engine = self.cfg["engine"]
        self.phase = ("task",)
        self._resume_sid = ""
        self._pre_sids = self._snapshot_sessions()   # 启动前快照，事后靠它识别本轮新建的会话
        self.log(tr(f"[启动] 托管模式：在 {self.cfg['proj_dir']} 下开新会话执行任务",
                    f"[Start] managed mode: starting a new session in {self.cfg['proj_dir']} for the task"))
        self.log(tr(f"↳ 任务内容：{clip_text(self.cfg['task'], 160)}",
                    f"↳ Task: {clip_text(self.cfg['task'], 160)}"))
        rc, out = self._run_cli(engine, self.cfg["task"], resume=False)
        self.phase = ("running",)
        if self.stop_evt.is_set():
            self.log(tr("[停止] 托管任务已中止", "[Stop] managed task aborted"), "warn")
            return
        hit = self._match_retryable(out)
        if hit:
            if hit == "rate":
                self.log(tr(f"[限速] 一开局就被限流：{explain_error(out)}；进入自动续跑",
                            f"[Rate limit] hit right at the start: {explain_error(out)}; "
                            "entering auto-resume"), "warn")
            else:
                self.log(tr(f"[自定义错误] 一开局就命中错误规则「{clip_text(hit, 40)}」；进入自动续跑",
                            f"[Custom error] matched error rule '{clip_text(hit, 40)}' right at the start; "
                            "entering auto-resume"), "warn")
            self._lock_resume_target(self._last_run.get("t0", time.time()) - 1)
            self._continue_loop(first_hit=hit)
        elif AUTH_RE.search(out):
            self.log(tr(f"[认证错误] {explain_error(out)}；托管结束，重试也没用",
                        f"[Auth error] {explain_error(out)}; managed run over, retrying won't help"),
                     "error")
        elif rc == 0:
            self.log(tr("<<< 托管任务正常完成", "<<< Managed task finished cleanly"), "ok")
        else:
            self.log(tr(f"<<< 托管任务没正常收尾（退出码 {rc}）："
                        f"{explain_error(out) or '原因见下面的原始输出'}",
                        f"<<< Managed task didn't finish cleanly (exit code {rc}): "
                        f"{explain_error(out) or 'see the raw output below'}"), "warn")
        self.log(tr("[结束] 托管模式已停止", "[End] managed mode stopped"), "ok")

    def loop_watch(self):
        if self.cfg.get("engine") != "claude":
            self.log(tr("[错误] 盯会话模式只支持 Claude 引擎（codex 会话文件不记录报错事件），"
                        "请编辑该监控项改用托管模式",
                        "[Error] watch mode only supports the Claude engine (codex session files don't "
                        "record error events); edit this monitor to use managed mode"), "error")
            return
        interval = self.cfg["interval"]
        proj = self.cfg["proj_dir"]
        sid = (self.cfg.get("session_id") or "").strip()
        cooldown = max(30, int(self.cfg.get("cooldown", 300)))
        target_desc = (tr(f"指定的会话 {sid[:8]}", f"session {sid[:8]}") if sid
                       else tr("目录里最新的那个会话", "the latest session in the directory"))
        self.log(tr(f"[启动] 开始盯 {proj}", f"[Start] watching {proj}"))
        self.log(tr(f"↳ 盯的对象：{target_desc}；每 {human_dur(interval)}检查一次",
                    f"↳ Watching: {target_desc}; checking every {human_dur(interval)}"))
        self.log(tr(f"↳ 判定卡住：会话最后一条是报错（比如 429 限流）或错误提示没恢复，"
                    f"就等一会儿自动发「{resume_prompt()}」",
                    f"↳ Stuck test: the session's last entry is an error (e.g. 429 rate limit) or an "
                    f"unrecovered error notice — wait a bit, then auto-send \"{resume_prompt()}\""))
        while not self.stop_evt.is_set():
            self.stats["polls"] += 1
            self.phase = ("poll", interval)
            next_sleep = interval          # 默认睡一个巡检间隔；命中静默门槛时会缩短到截止点
            if sid:
                f = os.path.join(claude_session_dir(proj), sid + ".jsonl")
                if not os.path.isfile(f):
                    self.log(tr(f"[巡检] 指定的会话 {sid[:8]} 还没有文件，等它出现",
                                f"[Poll] session {sid[:8]} has no file yet, waiting for it to appear"))
                    f = None
            else:
                f = latest_claude_session(proj)
            self._sess_file = f
            if f:
                stuck, err, retry, gave_up = claude_stuck(f)
                fsid = os.path.basename(f)[:8]
                try:
                    age = time.time() - os.path.getmtime(f)
                except OSError:
                    age = 0
                if stuck:
                    # 接管判定（v4.1 改成"单一截止时间"）：
                    # 所有等待都从"会话最后一次写入"起算，只算一次，不叠加、不重复。
                    #   拿不到完整重试状态      → 退回配置的静默门槛 stale；
                    #   还在重试（attempt<total）→ 它说还要等 retryInMs，就等到 mtime+retryInMs+2；
                    #                              超时仍未写入说明它已经死了，不再无限等；
                    #   重试用尽但没写放弃消息   → 等 mtime+retryInMs+5，确认它退出；
                    #   已写出放弃消息           → 进程已退出，立刻接管。
                    gate = max(0, int(self.cfg.get("stale", 120)))
                    attempt = total = wait_ms = None
                    if retry:
                        attempt, total, wait_ms = retry[0], retry[1], retry[2]
                    # 三个字段齐全才敢信；缺一个就当没读到（v4.0 只看 attempt，缺 maxRetries 会直接接管）
                    complete = (attempt is not None and total is not None and total > 0
                                and wait_ms is not None and wait_ms >= 0)
                    still_retrying = complete and attempt < total
                    exhausted = complete and attempt >= total
                    wait_s = (wait_ms / 1000.0) if complete else 0.0
                    if gave_up:
                        deadline = 0.0
                    elif still_retrying:
                        deadline = min(wait_s + 2.0, RETRY_HOLD_CAP)
                    elif exhausted:
                        deadline = wait_s + 5.0
                    else:
                        deadline = float(gate)
                    hold = deadline - age
                    if hold > 0:
                        if time.time() - getattr(self, "_gate_t", 0.0) >= 60:
                            self._gate_t = time.time()
                            if still_retrying:
                                self.log(tr(f"[巡检] 会话 {fsid} 还在自己重试（第 {attempt}/{total} 次），"
                                            f"先不插手；它说还要等 {human_dur(hold)}，"
                                            "到点还没动静就按已卡死接管",
                                            f"[Poll] session {fsid} is still retrying on its own "
                                            f"(attempt {attempt}/{total}), holding off for "
                                            f"{human_dur(hold)}; if nothing happens by then it will be "
                                            "treated as dead and taken over"), "warn")
                            elif exhausted:
                                self.log(tr(f"[巡检] 会话 {fsid} 重试次数已用尽（第 {attempt}/{total} 次），"
                                            f"但还没确认它退出；再等 {human_dur(hold)} 就接管",
                                            f"[Poll] session {fsid} has used up its retries "
                                            f"(attempt {attempt}/{total}) but hasn't confirmed exit; "
                                            f"taking over in {human_dur(hold)}"), "warn")
                            else:
                                self.log(tr(f"[巡检] 会话 {fsid} 报错了，但 {human_dur(age)}前刚有动静——"
                                            f"CLI 可能还在自己重试，先不插手；静默满 {human_dur(gate)}"
                                            "还没恢复就接管",
                                            f"[Poll] session {fsid} errored, but it was active "
                                            f"{human_dur(age)} ago — the CLI may still be retrying on its own, "
                                            f"holding off; taking over after {human_dur(gate)} of silence "
                                            "without recovery"), "warn")
                        # 静默时间要准：只睡到截止点，别再白等一整个巡检间隔
                        next_sleep = min(interval, max(1.0, hold + 0.5))
                    else:
                        # 同一文件状态（大小+mtime 未变）在冷却期内不重复续跑，避免空转刷日志
                        try:
                            st = os.stat(f)
                            fp = (st.st_size, int(st.st_mtime))
                        except OSError:
                            fp = None
                        now = time.time()
                        if (fp and self.last_stuck and fp == self.last_stuck[0]
                                and now - self.last_stuck[1] < cooldown):
                            wait = int(cooldown - (now - self.last_stuck[1]))
                            next_sleep = min(interval, max(1.0, wait + 0.5))
                            # 冷却期只在"刚进入"和"快结束时"各提示一次，别每轮都刷
                            bucket = 0 if wait <= 30 else 1
                            if getattr(self, "_cooldown_bucket", None) != bucket:
                                self._cooldown_bucket = bucket
                                tail = "马上" if bucket == 0 else human_dur(wait) + "后"
                                self.log(tr(f"[巡检] 还是同一个卡住状态，没变化；{tail}再试",
                                            "[Poll] same stuck state, unchanged; retrying "
                                            + ("right away" if bucket == 0
                                               else f"in {human_dur(wait)}")), "warn")
                        else:
                            self._cooldown_bucket = None
                            self.last_stuck = (fp, now)
                            desc = (tr("刚刚报错，没有继续往下走", "just errored, no progress since") if age < 5
                                    else tr(f"已经 {human_dur(age)}没动了，最后一条还是报错",
                                            f"no activity for {human_dur(age)}, last entry is still an error"))
                            self.log(tr(f"[巡检] 会话 {fsid} 卡住了：{desc}",
                                        f"[Poll] session {fsid} is stuck: {desc}"), "warn")
                            if err and err != "api_error":
                                self.log(tr(f"↳ 报错原文：{clip_text(err, 90)}",
                                            f"↳ Error text: {clip_text(err, 90)}"))
                                why = explain_error(err)
                                if why:
                                    self.log(tr(f"↳ 通俗解释：{why}", f"↳ In plain words: {why}"))
                            if err and AUTH_RE.search(err):
                                # 401/403：发续跑语句也过不了认证，白跑一轮 CLI，跳过接管；
                                # last_stuck 已更新，冷却机制会压制后续巡检的重复提示
                                self.log(tr("↳ 认证类错误：自动续跑救不回来，已跳过接管；"
                                            "请检查 API Key / 登录状态 / 代理后点「启动」再试",
                                            "↳ Auth error: auto-resume can't fix this, takeover skipped; "
                                            "check API key / login / proxy, then click 'Start' again"), "info")
                            else:
                                hit = "rate" if (err and RATE_RE.search(err)) else "error"
                                for p, rex in self._err_res:
                                    if err and rex.search(err):
                                        hit = p
                                        self.log(tr(f"↳ 命中自定义错误规则「{clip_text(p, 40)}」",
                                                    f"↳ Matched custom error rule '{clip_text(p, 40)}'"))
                                        break
                                # 触发时把"卡住的这个会话"钉成续跑目标：--continue 只会续目录里最新，
                                # 退避等待期间用户另开会话就会把「继续」写进别人家的会话
                                self._resume_sid = os.path.splitext(os.path.basename(f))[0]
                                # v4.1：retryInMs 已经在上面的"单一截止时间"里等过了，
                                # 这里不再当首次退避下限传下去，否则同一个等待会被算两遍。
                                # CLI 已明确写出放弃消息（进程已退出）时直接接管，不再额外退避。
                                self._continue_loop(first_hit=hit, immediate=gave_up)
                                # 放弃后刷新指纹：否则下一次巡检会立刻又触发一轮，白跑
                                try:
                                    st = os.stat(f)
                                    self.last_stuck = ((st.st_size, int(st.st_mtime)), time.time())
                                except OSError:
                                    pass
                else:
                    self.last_stuck = None
                    self.log(tr(f"[巡检] 正常 · 会话 {fsid} · 最近一次更新在 {human_dur(age)}前",
                                f"[Poll] OK · session {fsid} · last updated {human_dur(age)} ago"))
            elif not sid:
                self.log(tr("[巡检] 这个目录下找不到 Claude 会话文件，请确认目录填对了",
                            "[Poll] no Claude session files found under this directory; check the path"))
            self._sleep_stoppable(next_sleep)
        self.log(tr("[停止] 盯会话已停止", "[Stop] watching stopped"), "warn")


# ---------------- 监控项编辑对话框 ----------------

class MonitorDialog(tk.Toplevel):
    """新增/编辑监控项；引擎与模式联动：codex 强制托管，claude 盯会话时可选指定会话"""

    def __init__(self, parent, cfg, on_save, is_new=False):
        super().__init__(parent)
        self.title(tr("添加监控项", "Add Monitor") if is_new else tr("编辑监控项", "Edit Monitor"))
        self.configure(bg=C["card"])
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.on_save = on_save
        self.cfg_in = dict(cfg)
        self._session_ids = []
        self._session_key = None
        self.app = parent
        self.s = getattr(parent, "s", 1.0)
        self.font_ui = getattr(parent, "font_ui", ("Segoe UI", 9))

        self.v_name = tk.StringVar(value=cfg.get("name", ""))
        self.v_engine = tk.StringVar(value=cfg.get("engine", "claude"))
        self.v_mode = tk.StringVar(value=cfg.get("mode", "managed"))
        self.v_dir = tk.StringVar(value=cfg.get("proj_dir", ""))
        self.v_session = tk.StringVar()
        self.v_interval = tk.StringVar(value=str(cfg.get("interval", 60)))
        self.v_maxretry = tk.StringVar(value=str(cfg.get("max_retry", 30)))
        self.v_cooldown = tk.StringVar(value=str(cfg.get("cooldown", 300)))
        self.v_backoff = tk.StringVar(value=str(cfg.get("backoff", 60)))
        self.v_backoff_max = tk.StringVar(value=str(cfg.get("backoff_max", 300)))
        self.v_stale = tk.StringVar(value=str(cfg.get("stale", 120)))
        self.v_skip = tk.BooleanVar(value=cfg.get("skip_perm", True))

        pad = self.px(20)
        body = tk.Frame(self, bg=C["card"], padx=pad, pady=pad)
        body.pack(fill="both", expand=True)
        self.body = body
        body.grid_columnconfigure(1, weight=1)

        r = 0
        r = self._row_label(tr("名称", "Name"), r)
        self.ent_name = self._entry(body, self.v_name, width=44)
        self.ent_name.grid(row=r, column=1, columnspan=2, sticky="we", pady=self.px(6))

        r += 1
        r = self._row_label(tr("引擎", "Engine"), r)
        ef = tk.Frame(body, bg=C["card"])
        ef.grid(row=r, column=1, columnspan=2, sticky="w", pady=self.px(6))
        for val, txt in (("claude", "Claude Code"), ("codex", "Codex")):
            ttk.Radiobutton(ef, text=txt, value=val, variable=self.v_engine,
                            style="Card.TRadiobutton", command=self._sync).pack(side="left", padx=(0, self.px(16)))
        self.lbl_cli = tk.Label(ef, text="", bg=C["card"], fg=C["muted"], font=(self.font_ui[0], 8))
        self.lbl_cli.pack(side="left", padx=(self.px(6), 0))

        r += 1
        r = self._row_label(tr("模式", "Mode"), r)
        mf = tk.Frame(body, bg=C["card"])
        mf.grid(row=r, column=1, columnspan=2, sticky="w", pady=self.px(6))
        self.rb_managed = ttk.Radiobutton(mf, text=tr("托管新任务", "Managed task"), value="managed",
                                          variable=self.v_mode, style="Card.TRadiobutton", command=self._sync)
        self.rb_managed.pack(side="left", padx=(0, self.px(16)))
        self.rb_watch = ttk.Radiobutton(mf, text=tr("盯会话", "Watch session"), value="watch",
                                        variable=self.v_mode, style="Card.TRadiobutton", command=self._sync)
        self.rb_watch.pack(side="left")

        r += 1
        r = self._row_label(tr("项目目录", "Project dir"), r)
        df = tk.Frame(body, bg=C["card"])
        df.grid(row=r, column=1, columnspan=2, sticky="we", pady=self.px(6))
        df.grid_columnconfigure(0, weight=1)
        self.ent_dir = self._entry(df, self.v_dir, width=38)
        self.ent_dir.grid(row=0, column=0, sticky="we")
        self.ent_dir.bind("<FocusOut>", lambda _e: self._refresh_sessions())
        self._btn(df, tr("浏览", "Browse"), self._browse, kind="soft").grid(row=0, column=1, padx=(self.px(6), 0))
        self._btn(df, tr("刷新会话", "Refresh"), self._refresh_sessions, kind="ghost").grid(
            row=0, column=2, padx=(self.px(4), 0))

        r += 1
        r = self._row_label(tr("目标会话", "Session"), r)
        # postcommand：每次展开下拉时自动重读最新会话列表（含手动输入目录的场景）
        self.cb_session = ttk.Combobox(body, textvariable=self.v_session, state="readonly",
                                       width=42, style="WD.TCombobox", postcommand=self._refresh_sessions)
        self.cb_session.grid(row=r, column=1, columnspan=2, sticky="we", pady=self.px(6))

        r += 1
        r = self._row_label(tr("任务描述", "Task"), r, top=True)
        self.txt_task = tk.Text(body, height=3, width=44, wrap="word", font=self.font_ui,
                                bg="white", fg=C["text"], relief="flat", bd=0,
                                highlightthickness=1, highlightbackground=C["border"],
                                highlightcolor=C["accent"], padx=self.px(8), pady=self.px(6),
                                insertbackground=C["text"])
        self.txt_task.grid(row=r, column=1, columnspan=2, sticky="we", pady=self.px(6))
        if cfg.get("task"):
            self.txt_task.insert("1.0", cfg["task"])

        r += 1
        r = self._row_label(tr("运行参数", "Run params"), r)
        pf = tk.Frame(body, bg=C["card"])
        pf.grid(row=r, column=1, columnspan=2, sticky="w", pady=self.px(6))
        self._spin(pf, tr("巡检间隔(秒)", "Poll every (s)"), self.v_interval, 10, 3600)
        self._spin(pf, tr("最大重试", "Max retries"), self.v_maxretry, 1, 200)
        self._spin(pf, tr("重复触发冷却(秒)", "Cooldown (s)"), self.v_cooldown, 30, 3600)

        r += 1
        r = self._row_label(tr("等待与静默", "Wait & silence"), r)
        bf = tk.Frame(body, bg=C["card"])
        bf.grid(row=r, column=1, columnspan=2, sticky="w", pady=self.px(6))
        self._spin(bf, tr("首次等待(秒)", "First wait (s)"), self.v_backoff, 10, 3600)
        self._spin(bf, tr("等待上限(秒)", "Max wait (s)"), self.v_backoff_max, 10, 7200)
        # v4.0：能读到 CLI 的重试状态时优先按它等，这个值只在读不到时兜底
        self._spin(bf, tr("兜底静默(秒)", "Fallback silence (s)"), self.v_stale, 0, 3600)

        r += 1
        r = self._row_label(tr("错误规则", "Error rules"), r, top=True)
        self.txt_errs = tk.Text(body, height=3, width=44, wrap="word", font=self.font_ui,
                                bg="white", fg=C["text"], relief="flat", bd=0,
                                highlightthickness=1, highlightbackground=C["border"],
                                highlightcolor=C["accent"], padx=self.px(8), pady=self.px(6),
                                insertbackground=C["text"])
        self.txt_errs.grid(row=r, column=1, columnspan=2, sticky="we", pady=self.px(6))
        if cfg.get("err_patterns"):
            self.txt_errs.insert("1.0", "\n".join(cfg["err_patterns"]))
        r += 1
        tk.Label(body, text=tr("每行一条正则（不分大小写）：CLI 输出或会话报错命中任意一条就自动续跑。"
                               "内置 429 限流无需重复填；例：Overloaded、529、Internal server error",
                               "One regex per line (case-insensitive): any match in CLI output or session "
                               "errors triggers auto-resume. Built-in 429 detection is always on; "
                               "e.g. Overloaded, 529, Internal server error"),
                 bg=C["card"], fg=C["muted"], font=(self.font_ui[0], 8),
                 anchor="w", justify="left").grid(row=r, column=1, columnspan=2,
                                                  sticky="we", pady=(0, self.px(6)))

        r += 1
        r = self._row_label(tr("权限", "Permissions"), r)
        cf = tk.Frame(body, bg=C["card"])
        cf.grid(row=r, column=1, columnspan=2, sticky="w", pady=(self.px(6), 0))
        ttk.Checkbutton(cf, text=tr("跳过权限确认（无人值守必需）",
                                    "Skip permission prompts (required unattended)"), variable=self.v_skip,
                        style="Card.TCheckbutton").pack(anchor="w")
        tk.Label(cf, text=tr("开启后 CLI 会自动执行文件修改与命令，请确认信任该项目",
                             "The CLI will auto-apply file edits and commands; only enable this for "
                             "projects you trust"),
                 bg=C["card"], fg=C["muted"], font=(self.font_ui[0], 8)).pack(anchor="w")

        r += 1
        tk.Frame(body, bg=C["line"], height=1).grid(row=r, column=0, columnspan=3, sticky="we",
                                                   pady=(self.px(14), self.px(10)))

        r += 1
        bf = tk.Frame(body, bg=C["card"])
        bf.grid(row=r, column=0, columnspan=3, sticky="we")
        self._btn(bf, tr("续跑语句", "Resume phrase"), self._edit_phrase, kind="ghost").pack(side="left")
        self._btn(bf, tr("默认值", "Defaults"), self._edit_defaults, kind="ghost").pack(
            side="left", padx=(self.px(8), 0))
        self._btn(bf, tr("保存", "Save"), self._save, kind="primary", width=8).pack(side="right")
        self._btn(bf, tr("取消", "Cancel"), self.destroy, kind="ghost", width=6).pack(
            side="right", padx=(0, self.px(8)))

        r += 1
        self.lbl_session_info = tk.Label(body, text="", bg=C["card"], fg=C["muted"],
                                         font=(self.font_ui[0], 8), anchor="w", justify="left")
        self.lbl_session_info.grid(row=r, column=0, columnspan=3, sticky="we", pady=(self.px(10), 0))

        self._sync()
        self._refresh_sessions()
        self.update_idletasks()
        self._center(parent)
        self.bind("<Escape>", lambda _e: self.destroy())

    # ---- 小工具 ----
    def px(self, n):
        return max(1, int(round(n * self.s)))

    def _row_label(self, text, r, top=False):
        tk.Label(self.body, text=text, bg=C["card"], fg=C["sub"], font=self.font_ui,
                 anchor="w").grid(row=r, column=0, sticky="nw" if top else "w",
                                  padx=(0, self.px(14)),
                                  pady=(self.px(14) if top else self.px(10)))
        return r

    def _entry(self, parent, var, width=40):
        return tk.Entry(parent, textvariable=var, width=width, font=self.font_ui,
                        bg="white", fg=C["text"], relief="flat", bd=0,
                        highlightthickness=1, highlightbackground=C["border"],
                        highlightcolor=C["accent"], insertbackground=C["text"])

    def _spin(self, parent, label, var, lo, hi):
        box = tk.Frame(parent, bg=C["card"])
        box.pack(side="left", padx=(0, self.px(14)))
        tk.Label(box, text=label, bg=C["card"], fg=C["sub"],
                 font=(self.font_ui[0], 8)).pack(side="left", padx=(0, self.px(4)))
        ttk.Spinbox(box, from_=lo, to=hi, textvariable=var, width=6,
                    style="WD.TSpinbox").pack(side="left")

    def _btn(self, parent, text, cmd, kind="soft", width=None):
        style = {
            "primary": (C["accent"], "white", C["accent_dark"]),
            "soft": (C["chip"], C["text"], C["chip_hover"]),
            "ghost": (C["card"], C["sub"], C["chip"]),
        }[kind]
        b = tk.Button(parent, text=text, command=cmd, font=(self.font_ui[0], 9),
                      bg=style[0], fg=style[1], activebackground=style[2], activeforeground=style[1],
                      relief="flat", bd=0, highlightthickness=0, cursor="hand2",
                      padx=self.px(10), pady=self.px(4))
        if width:
            b.config(width=width)
        b.bind("<Enter>", lambda _e, w=b, c=style[2]: w.config(bg=c))
        b.bind("<Leave>", lambda _e, w=b, c=style[0]: w.config(bg=c))
        return b

    def _center(self, parent):
        try:
            w, h = self.winfo_width(), self.winfo_height()
            px, py = parent.winfo_rootx(), parent.winfo_rooty()
            pw, ph = parent.winfo_width(), parent.winfo_height()
            self.geometry(f"+{px + (pw - w) // 2}+{py + max(20, (ph - h) // 3)}")
        except tk.TclError:
            pass

    # ---- 逻辑 ----
    def _browse(self):
        d = filedialog.askdirectory(title=tr("选择项目目录", "Choose project directory"), parent=self)
        if d:
            self.v_dir.set(os.path.normpath(d))
            self._refresh_sessions()

    def _dir_key(self):
        d = self.v_dir.get().strip()
        return os.path.normcase(os.path.abspath(d)) if d else ""

    def _refresh_sessions(self):
        if not hasattr(self, "cb_session"):
            return
        key = self._dir_key()
        self._session_key = key
        # 记住当前选中的会话，刷新后尽量保持原选择
        prev_idx = self.cb_session.current()
        prev_sid = self._session_ids[prev_idx] if 0 <= prev_idx < len(self._session_ids) else ""
        vals = [tr("最新会话（自动）", "Latest session (auto)")]
        self._session_ids = [""]
        info = ""
        proj = self.v_dir.get().strip()
        if not proj:
            info = tr("填写项目目录后自动加载会话列表",
                      "Sessions load automatically once a project dir is filled in")
        elif not os.path.isdir(proj):
            info = tr("项目目录不存在，无法读取会话",
                      "Project dir doesn't exist, can't read sessions")
        else:
            try:
                sessions = list_claude_sessions(proj)
            except OSError as e:
                sessions = []
                info = tr(f"读取会话失败: {e}", f"Failed to read sessions: {e}")
            for sid, mt, kb in sessions:
                vals.append(f"{sid[:8]}…  {mt}  {kb}KB")
                self._session_ids.append(sid)
            if sessions:
                info = tr(f"已加载 {len(sessions)} 个会话（展开下拉框时自动刷新）",
                          f"{len(sessions)} sessions loaded (refreshes on dropdown open)")
            elif not info:
                info = tr("该项目暂无 Claude 会话（.claude/projects 下无记录）",
                          "No Claude sessions for this project (nothing under .claude/projects)")
        # 已保存但不在最近列表里的会话：补一条占位项，避免静默丢失锁定
        want_sid = prev_sid or self.cfg_in.get("session_id", "")
        if want_sid and want_sid not in self._session_ids:
            vals.append(f"{want_sid[:8]}…  {tr('（已保存 · 不在最近 30 条中）', '(saved · not in latest 30)')}")
            self._session_ids.append(want_sid)
        self.cb_session.config(values=vals)
        if want_sid and want_sid in self._session_ids:
            self.v_session.set(vals[self._session_ids.index(want_sid)])
        else:
            self.v_session.set(vals[0])
        self.lbl_session_info.config(text=info)

    def _sync(self):
        """联动逻辑：codex 强制托管；watch 模式禁用任务输入、启用会话选择"""
        engine = self.v_engine.get()
        if engine == "codex":
            self.v_mode.set("managed")          # 选 codex 自动默认托管
            self.rb_watch.config(state="disabled")
        else:
            self.rb_watch.config(state="normal")
        watch = self.v_mode.get() == "watch"
        if watch:
            self.txt_task.config(state="disabled", bg="#f5f7fa")
        else:
            self.txt_task.config(state="normal", bg="white")
        self.cb_session.config(state="readonly" if watch else "disabled")
        # 切到盯会话时，若目录变了则自动重载会话列表
        if watch and engine == "claude" and self._dir_key() != self._session_key:
            self._refresh_sessions()
        self._update_cli_hint()

    def _update_cli_hint(self):
        engine = self.v_engine.get()
        path = find_cli(engine)
        if path:
            self.lbl_cli.config(text=tr("✓ 已找到命令", "✓ command found"), fg=C["green"])
        else:
            self.lbl_cli.config(text=tr("✕ 未找到命令", "✕ command not found"), fg=C["red"])

    def _edit_phrase(self):
        """续跑语句是全局设置（不随单个监控项存），入口放在本对话框里；
        PhraseDialog 关掉后要恢复本框的独占输入（grab）。"""
        dlg = PhraseDialog(self, app=self.app)
        self.wait_window(dlg)
        self.grab_set()
        self.focus_set()

    def _edit_defaults(self):
        """默认参数也是全局设置：只影响以后新建的监控项，不改本框当前值。
        子对话框关掉后同样要恢复本框的独占输入。"""
        dlg = DefaultsDialog(self, app=self.app)
        self.wait_window(dlg)
        self.grab_set()
        self.focus_set()

    def _save(self):
        proj = self.v_dir.get().strip()
        if not proj or not os.path.isdir(proj):
            messagebox.showerror(tr("错误", "Error"),
                                 tr("请填写有效的项目目录", "Please fill in a valid project directory"),
                                 parent=self)
            return
        task = self.txt_task.get("1.0", "end").strip()
        if self.v_mode.get() == "managed" and not task:
            messagebox.showerror(tr("错误", "Error"),
                                 tr("托管模式需要填写任务描述", "Managed mode needs a task description"),
                                 parent=self)
            return
        try:
            interval = int(self.v_interval.get())
            max_retry = int(self.v_maxretry.get())
            cooldown = int(self.v_cooldown.get())
            backoff = int(self.v_backoff.get())
            backoff_max = int(self.v_backoff_max.get())
            stale = int(self.v_stale.get())
            assert 10 <= interval <= 3600 and 1 <= max_retry <= 200 and 30 <= cooldown <= 3600
            assert 10 <= backoff <= 3600 and backoff <= backoff_max <= 7200
            assert 0 <= stale <= 3600
        except (ValueError, AssertionError):
            messagebox.showerror(tr("错误", "Error"),
                                 tr("间隔 10~3600 秒，重试 1~200 次，冷却 30~3600 秒；\n"
                                    "首次等待 10~3600 秒，且不能大于等待上限（10~7200 秒）；\n"
                                    "接管静默 0~3600 秒（0=报错立即接管）",
                                    "Interval 10–3600 s, retries 1–200, cooldown 30–3600 s;\n"
                                    "first wait 10–3600 s and must not exceed max wait (10–7200 s);\n"
                                    "silence gate 0–3600 s (0 = take over immediately on error)"),
                                 parent=self)
            return
        errs = [l.strip() for l in self.txt_errs.get("1.0", "end").splitlines() if l.strip()]
        bad = []
        for p in errs:
            try:
                re.compile(p, re.I)
            except re.error:
                bad.append(p)
        if bad:
            messagebox.showerror(tr("错误", "Error"),
                                 tr("自定义错误规则不是合法正则：\n" + "\n".join(bad[:3]),
                                    "Invalid custom error regex:\n" + "\n".join(bad[:3])), parent=self)
            return
        if not find_cli(self.v_engine.get()):
            if not messagebox.askyesno(tr("提示", "Tip"),
                                       tr(f"未在 PATH 中找到 {self.v_engine.get()} 命令，仍要保存吗？",
                                          f"{self.v_engine.get()} not found in PATH, save anyway?"),
                                       parent=self):
                return
        idx = self.cb_session.current()
        session_id = self._session_ids[idx] if 0 <= idx < len(self._session_ids) else ""
        cfg = default_monitor(
            id=self.cfg_in.get("id") or uuid.uuid4().hex[:8],
            name=self.v_name.get().strip(),
            engine=self.v_engine.get(),
            mode=self.v_mode.get(),
            proj_dir=proj,
            task=task,
            session_id=session_id if self.v_mode.get() == "watch" else "",
            interval=interval,
            max_retry=max_retry,
            cooldown=cooldown,
            backoff=backoff,
            backoff_max=backoff_max,
            stale=stale,
            skip_perm=self.v_skip.get(),
            err_patterns=errs,
        )
        if not cfg["name"]:
            base = os.path.basename(proj.rstrip("\\/")) or proj
            mode_txt = (tr("托管", "managed") if cfg["mode"] == "managed" else tr("盯会话", "watch"))
            cfg["name"] = f"{base}·{cfg['engine']}·{mode_txt}"
        self.on_save(cfg)
        self.destroy()


# ---------------- 续跑语句设置 ----------------

class PhraseDialog(tk.Toplevel):
    """续跑语句设置：中英文各存一条，运行时按当前语言取用；留空恢复默认"""

    def __init__(self, parent, app=None):
        super().__init__(parent)
        self.title(tr("续跑语句", "Resume phrase"))
        self.configure(bg=C["card"])
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.app = app or parent
        self.s = getattr(parent, "s", 1.0)
        self.font_ui = getattr(parent, "font_ui", ("Segoe UI", 9))
        self.v_zh = tk.StringVar(value=PREFS.get("resume_zh", "继续"))
        self.v_en = tk.StringVar(value=PREFS.get("resume_en", "continue"))

        pad = self.px(20)
        body = tk.Frame(self, bg=C["card"], padx=pad, pady=pad)
        body.pack(fill="both", expand=True)
        tk.Label(body, text=tr("每次续跑发给 CLI 的那句话。两个语言各存一条，运行时按当前语言取用；"
                               "留空恢复默认值（中文「继续」/ 英文 \"continue\"）",
                               "The sentence sent to the CLI on each resume. One per language; the current "
                               "language's phrase is used at runtime. Empty restores the default "
                               "(Chinese \"继续\" / English \"continue\")"),
                 bg=C["card"], fg=C["sub"], font=(self.font_ui[0], 8),
                 anchor="w", justify="left", wraplength=self.px(370)).grid(
            row=0, column=0, columnspan=2, sticky="we", pady=(0, self.px(12)))
        rows = (
            (tr("中文语句（中文界面使用，默认「继续」）",
                "Chinese phrase (used in Chinese UI, default \"继续\")"), self.v_zh),
            (tr("英文语句（英文界面使用，默认 \"continue\"）",
                "English phrase (used in English UI, default \"continue\")"), self.v_en),
        )
        for r, (label, var) in enumerate(rows, start=1):
            tk.Label(body, text=label, bg=C["card"], fg=C["sub"], font=self.font_ui).grid(
                row=r, column=0, sticky="w", pady=(0, self.px(6)))
            tk.Entry(body, textvariable=var, width=28, font=self.font_ui, bg="white",
                     fg=C["text"], relief="flat", highlightthickness=1,
                     highlightbackground=C["border"], highlightcolor=C["accent"],
                     insertbackground=C["text"]).grid(row=r, column=1, sticky="we",
                                                      padx=(self.px(10), 0), pady=(0, self.px(8)))
        btns = tk.Frame(body, bg=C["card"])
        btns.grid(row=3, column=0, columnspan=2, sticky="we", pady=(self.px(6), 0))
        self._btn(btns, tr("保存", "Save"), self._save, kind="primary", width=8).pack(side="right")
        self._btn(btns, tr("取消", "Cancel"), self.destroy, kind="ghost", width=6).pack(
            side="right", padx=(0, self.px(8)))
        self.bind("<Escape>", lambda _e: self.destroy())
        self.update_idletasks()
        self._center(parent)

    # ---- 小工具（与 MonitorDialog 同款外观） ----
    def px(self, n):
        return max(1, int(round(n * self.s)))

    def _btn(self, parent, text, cmd, kind="soft", width=None):
        style = {
            "primary": (C["accent"], "white", C["accent_dark"]),
            "soft": (C["chip"], C["text"], C["chip_hover"]),
            "ghost": (C["card"], C["sub"], C["chip"]),
        }[kind]
        b = tk.Button(parent, text=text, command=cmd, font=(self.font_ui[0], 9),
                      bg=style[0], fg=style[1], activebackground=style[2], activeforeground=style[1],
                      relief="flat", bd=0, highlightthickness=0, cursor="hand2",
                      padx=self.px(10), pady=self.px(4))
        if width:
            b.config(width=width)
        b.bind("<Enter>", lambda _e, w=b, c=style[2]: w.config(bg=c))
        b.bind("<Leave>", lambda _e, w=b, c=style[0]: w.config(bg=c))
        return b

    def _center(self, parent):
        try:
            w, h = self.winfo_width(), self.winfo_height()
            px, py = parent.winfo_rootx(), parent.winfo_rooty()
            pw, ph = parent.winfo_width(), parent.winfo_height()
            self.geometry(f"+{px + (pw - w) // 2}+{py + max(20, (ph - h) // 3)}")
        except tk.TclError:
            pass

    def _save(self):
        zh = self.v_zh.get().strip() or "继续"
        en = self.v_en.get().strip() or "continue"
        PREFS["resume_zh"] = zh
        PREFS["resume_en"] = en
        self.app._save_config()
        self.app.log("", tr("界面", "ui"),
                     tr(f"续跑语句已保存：中文「{zh}」· 英文 \"{en}\"",
                        f"Resume phrase saved: Chinese \"{zh}\" · English \"{en}\""), "ok")
        self.destroy()


# ---------------- 全局默认参数 ----------------

class DefaultsDialog(tk.Toplevel):
    """v4.2：自定义新建监控项时「运行参数 / 等待与静默」6 项的预填值。
    只改全局 DEFAULTS 并写回 config.json，不影响已存在的监控项，也不改当前对话框。"""

    LABELS = {
        "interval": ("巡检间隔(秒)", "Poll every (s)"),
        "max_retry": ("最大重试", "Max retries"),
        "cooldown": ("重复触发冷却(秒)", "Cooldown (s)"),
        "backoff": ("首次等待(秒)", "First wait (s)"),
        "backoff_max": ("等待上限(秒)", "Max wait (s)"),
        "stale": ("兜底静默(秒)", "Fallback silence (s)"),
    }

    def __init__(self, parent, app=None):
        super().__init__(parent)
        self.title(tr("默认参数", "Default params"))
        self.configure(bg=C["card"])
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.app = app or parent
        self.s = getattr(parent, "s", 1.0)
        self.font_ui = getattr(parent, "font_ui", ("Segoe UI", 9))
        self.vars = {k: tk.StringVar(value=str(DEFAULTS[k])) for k in self.LABELS}

        pad = self.px(20)
        body = tk.Frame(self, bg=C["card"], padx=pad, pady=pad)
        body.pack(fill="both", expand=True)
        self.body = body
        body.grid_columnconfigure(1, weight=1)

        tk.Label(body, text=tr("新建监控项时这 6 项的预填值。改这里不会影响已有监控项，"
                               "也不会改当前正在编辑的这一项。",
                               "Prefill values for these 6 fields when adding a new monitor. "
                               "Existing monitors and the one currently being edited are unaffected."),
                 bg=C["card"], fg=C["sub"], font=(self.font_ui[0], 8),
                 anchor="w", justify="left", wraplength=self.px(370)).grid(
            row=0, column=0, columnspan=2, sticky="we", pady=(0, self.px(10)))

        r = 1
        self._group(r, "运行参数", "Run params"); r += 1
        for k in ("interval", "max_retry", "cooldown"):
            self._param_row(r, k); r += 1
        self._group(r, "等待与静默", "Wait & silence"); r += 1
        for k in ("backoff", "backoff_max", "stale"):
            self._param_row(r, k); r += 1

        btns = tk.Frame(body, bg=C["card"])
        btns.grid(row=r, column=0, columnspan=2, sticky="we", pady=(self.px(10), 0))
        self._btn(btns, tr("恢复内置", "Built-in"), self._restore, kind="ghost").pack(side="left")
        self._btn(btns, tr("保存", "Save"), self._save, kind="primary", width=8).pack(side="right")
        self._btn(btns, tr("取消", "Cancel"), self.destroy, kind="ghost", width=6).pack(
            side="right", padx=(0, self.px(8)))

        self.bind("<Escape>", lambda _e: self.destroy())
        self.update_idletasks()
        self._center(parent)

    # ---- 小工具（与 PhraseDialog 同款外观） ----
    def px(self, n):
        return max(1, int(round(n * self.s)))

    def _group(self, row, zh, en):
        tk.Label(self.body, text=tr(zh, en), bg=C["card"], fg=C["muted"],
                 font=(self.font_ui[0], 8), anchor="w").grid(
            row=row, column=0, columnspan=2, sticky="w", pady=(self.px(4), self.px(2)))

    def _param_row(self, row, key):
        zh, en = self.LABELS[key]
        lo, hi = PARAM_BOUNDS[key]
        tk.Label(self.body, text=tr(zh, en), bg=C["card"], fg=C["sub"],
                 font=self.font_ui, anchor="w").grid(row=row, column=0, sticky="w",
                                                     pady=(0, self.px(6)))
        ttk.Spinbox(self.body, from_=lo, to=hi, textvariable=self.vars[key], width=8,
                    style="WD.TSpinbox").grid(row=row, column=1, sticky="w",
                                              padx=(self.px(10), 0), pady=(0, self.px(6)))

    def _btn(self, parent, text, cmd, kind="soft", width=None):
        style = {
            "primary": (C["accent"], "white", C["accent_dark"]),
            "soft": (C["chip"], C["text"], C["chip_hover"]),
            "ghost": (C["card"], C["sub"], C["chip"]),
        }[kind]
        b = tk.Button(parent, text=text, command=cmd, font=(self.font_ui[0], 9),
                      bg=style[0], fg=style[1], activebackground=style[2], activeforeground=style[1],
                      relief="flat", bd=0, highlightthickness=0, cursor="hand2",
                      padx=self.px(10), pady=self.px(4))
        if width:
            b.config(width=width)
        b.bind("<Enter>", lambda _e, w=b, c=style[2]: w.config(bg=c))
        b.bind("<Leave>", lambda _e, w=b, c=style[0]: w.config(bg=c))
        return b

    def _center(self, parent):
        try:
            w, h = self.winfo_width(), self.winfo_height()
            px, py = parent.winfo_rootx(), parent.winfo_rooty()
            pw, ph = parent.winfo_width(), parent.winfo_height()
            self.geometry(f"+{px + (pw - w) // 2}+{py + max(20, (ph - h) // 3)}")
        except tk.TclError:
            pass

    def _restore(self):
        for k, v in BUILTIN_DEFAULTS.items():
            self.vars[k].set(str(v))

    def _save(self):
        try:
            raw = {k: self.vars[k].get() for k in self.LABELS}
        except tk.TclError:
            return
        v = valid_defaults(raw)
        if v is None:
            messagebox.showerror(tr("错误", "Error"),
                                 tr("间隔 10~3600 秒，重试 1~200 次，冷却 30~3600 秒；\n"
                                    "首次等待 10~3600 秒，且不能大于等待上限（10~7200 秒）；\n"
                                    "兜底静默 0~3600 秒",
                                    "Interval 10–3600 s, retries 1–200, cooldown 30–3600 s;\n"
                                    "first wait 10–3600 s and must not exceed max wait (10–7200 s);\n"
                                    "fallback silence 0–3600 s"), parent=self)
            return
        DEFAULTS.clear()
        DEFAULTS.update(v)
        self.app._save_config()
        self.app.log("", tr("配置", "config"),
                     tr("默认参数已保存，以后新建的监控项按此预填",
                        "Default parameters saved; new monitors will be prefilled"), "ok")
        self.destroy()


# ---------------- 会话发现 ----------------

class SessionDiscoveryDialog(tk.Toplevel):
    """会话发现：扫 ~/.claude/projects 下所有项目的会话文件，统计每个会话累计
    消耗的 token，拆成 输入/输出/缓存命中/缓存未命中 分列展示（单位万，四舍五入
    保留 1 位小数），「简介」列取会话第一条用户输入；列头可排序；
    选中一个可一键转成「盯会话」监控项。不锁全局输入，可与主窗口并用。"""

    COLS = (
        ("proj", 170, "w"),
        ("brief", 230, "w"),
        ("session", 78, "center"),
        ("mtime", 92, "center"),
        ("tin", 68, "center"),
        ("tout", 66, "center"),
        ("hit", 64, "center"),
        ("miss", 70, "center"),
        ("tot", 68, "center"),
    )
    COL_TEXT = {
        "proj": ("项目", "Project"),
        "brief": ("简介", "Brief"),
        "session": ("会话", "Session"),
        "mtime": ("最后写入", "Last write"),
        "tin": ("输入", "Input"),
        "tout": ("输出", "Output"),
        "hit": ("命中", "Hit"),
        "miss": ("未命中", "Miss"),
        "tot": ("合计", "Total"),
    }
    # usage 四元组 (输入, 输出, 命中, 未命中) 里各列取的下标
    UKEY = {"tin": 0, "tout": 1, "hit": 2, "miss": 3}

    def __init__(self, parent):
        super().__init__(parent)
        self.title(tr("会话发现", "Session discovery"))
        self.configure(bg=C["card"])
        self.resizable(True, True)
        self.transient(parent)
        self.app = parent
        self.s = getattr(parent, "s", 1.0)
        self.font_ui = getattr(parent, "font_ui", ("Segoe UI", 9))
        self._gen = 0             # 扫描代号：关窗/重扫后，旧扫描线程据此自杀
        self._q = []              # 扫描线程 -> UI 的行队列；None 表示扫描结束
        self._q_lock = threading.Lock()
        self._done = False
        self.rows = {}            # sid -> 会话记录
        self._sort = ("mtime", True)   # 默认按最后写入倒序（新的在前）

        w, h = self.px(940), self.px(480)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{w}x{h}+{max(0, (sw - w) // 2)}+{max(0, (sh - h) // 3)}")
        self.minsize(self.px(640), self.px(340))

        body = tk.Frame(self, bg=C["card"], padx=self.px(16), pady=self.px(14))
        body.pack(fill="both", expand=True)
        tk.Label(body, text=tr("扫描 ~/.claude/projects 下所有项目的会话文件，统计每个会话累计消耗的 token："
                               "合计 = 输入 + 输出；输入再拆成 缓存命中（读缓存）与 未命中（新输入 + 写缓存）。"
                               "数字单位万、四舍五入保留 1 位小数；「简介」取该会话第一条用户输入。"
                               "双击一行或点「转为监控项」可接手盯住某个会话。",
                               "Scans session files under ~/.claude/projects across all projects and sums "
                               "the tokens each session consumed: total = input + output; input further splits "
                               "into cache hits (cache reads) and misses (fresh input + cache writes). "
                               "Figures are in units of 10k, 1 decimal; 'Brief' shows the session's first "
                               "user prompt. Double-click a session or use 'To monitor' to start watching it."),
                 bg=C["card"], fg=C["sub"], font=(self.font_ui[0], 8),
                 anchor="w", justify="left", wraplength=self.px(860)).pack(
            fill="x", pady=(0, self.px(10)))

        tw = tk.Frame(body, bg=C["card"])
        tw.pack(fill="both", expand=True)
        cols = [c[0] for c in self.COLS]
        self.tree = ttk.Treeview(tw, columns=cols, show="headings", selectmode="browse",
                                 style="WD.Treeview")
        for key, width, anchor in self.COLS:
            self.tree.heading(key, text=self._col_text(key), command=lambda c=key: self._sort_by(c))
            self.tree.column(key, width=self.px(width), minwidth=self.px(46),
                             anchor=anchor, stretch=key in ("proj", "brief"))
        self.tree.tag_configure("even", background="#ffffff")
        self.tree.tag_configure("odd", background="#fafbfd")
        sb = ttk.Scrollbar(tw, orient="vertical", command=self.tree.yview, style="WD.Vertical.TScrollbar")
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", lambda _e: self._to_monitor())

        foot = tk.Frame(body, bg=C["card"])
        foot.pack(fill="x", pady=(self.px(10), 0))
        self.lbl_status = tk.Label(foot, text=tr("扫描中…", "Scanning…"), bg=C["card"],
                                   fg=C["sub"], font=(self.font_ui[0], 8), anchor="w")
        self.lbl_status.pack(side="left", fill="x", expand=True)
        self._btn(foot, tr("转为监控项", "To monitor"), self._to_monitor, "primary").pack(
            side="right", padx=(self.px(6), 0))
        self._btn(foot, tr("刷新", "Refresh"), self._rescan, "ghost").pack(side="right")
        self._btn(foot, tr("关闭", "Close"), self.destroy, "ghost").pack(side="right")

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._rescan()
        self.after(150, self._drain)

    # ---- 小工具（与 MonitorDialog 同款外观） ----
    def px(self, n):
        return max(1, int(round(n * self.s)))

    def _col_text(self, key):
        return tr(*self.COL_TEXT[key])

    def _btn(self, parent, text, cmd, kind="soft", width=None):
        style = {
            "primary": (C["accent"], "white", C["accent_dark"]),
            "soft": (C["chip"], C["text"], C["chip_hover"]),
            "ghost": (C["card"], C["sub"], C["chip"]),
        }[kind]
        b = tk.Button(parent, text=text, command=cmd, font=(self.font_ui[0], 9),
                      bg=style[0], fg=style[1], activebackground=style[2], activeforeground=style[1],
                      relief="flat", bd=0, highlightthickness=0, cursor="hand2",
                      padx=self.px(10), pady=self.px(4))
        if width:
            b.config(width=width)
        b.bind("<Enter>", lambda _e, w=b, c=style[2]: w.config(bg=c))
        b.bind("<Leave>", lambda _e, w=b, c=style[0]: w.config(bg=c))
        return b

    # ---- 扫描 ----
    def _rescan(self):
        """清空重扫：扫描在后台线程跑，界面只管排队收行，不卡窗口"""
        self._gen += 1
        self._done = False
        with self._q_lock:
            self._q = []
        for iid in self.tree.get_children():
            self.tree.delete(iid)
        self.rows = {}
        self.lbl_status.config(text=tr("扫描中…", "Scanning…"))
        threading.Thread(target=self._scan_worker, args=(self._gen,), daemon=True).start()

    def _scan_worker(self, gen):
        root = os.path.join(os.path.expanduser("~"), ".claude", "projects")
        files = []
        try:
            for enc in os.listdir(root):
                d = os.path.join(root, enc)
                if not os.path.isdir(d):
                    continue
                for f in glob.glob(os.path.join(d, "*.jsonl")):
                    try:
                        files.append((f, os.path.getmtime(f)))
                    except OSError:
                        pass
        except OSError:
            files = []
        files.sort(key=lambda x: x[1], reverse=True)   # 新的先算、先上屏
        total = len(files)
        for done, (f, mt) in enumerate(files, 1):
            if gen != self._gen:
                return
            usage = session_token_usage(f)
            rec = {
                "proj": os.path.basename(os.path.dirname(f)),
                "cwd": session_cwd(f),
                "sid": os.path.splitext(os.path.basename(f))[0],
                "mtime": mt,
                "usage": usage,
                "tokens": usage[0] + usage[1],
                "brief": session_brief(f),
            }
            with self._q_lock:
                self._q.append((done, total, rec))
        with self._q_lock:
            self._q.append(None)      # 扫描结束标记

    def _drain(self):
        if not self.winfo_exists():
            return
        try:
            with self._q_lock:
                items, self._q = self._q[:], []
            for it in items:
                if it is None:
                    self._done = True
                    continue
                done, total, rec = it
                self._apply_row(rec)
                self.lbl_status.config(text=tr(f"扫描中 {done}/{total} …",
                                               f"Scanning {done}/{total} …"))
            if self._done:
                n = len(self.rows)
                tin = sum(r["usage"][0] for r in self.rows.values())
                tout = sum(r["usage"][1] for r in self.rows.values())
                hit = sum(r["usage"][2] for r in self.rows.values())
                miss = sum(r["usage"][3] for r in self.rows.values())
                self.lbl_status.config(text=tr(
                    f"共 {n} 个会话 · 合计 {fmt_wan(tin + tout)} 万"
                    f"（输入 {fmt_wan(tin)} · 输出 {fmt_wan(tout)} · "
                    f"命中 {fmt_wan(hit)} · 未命中 {fmt_wan(miss)}）",
                    f"{n} sessions · total {fmt_wan(tin + tout)} ×10k "
                    f"(input {fmt_wan(tin)} · output {fmt_wan(tout)} · "
                    f"hit {fmt_wan(hit)} · miss {fmt_wan(miss)})"))
        except tk.TclError:
            return
        self.after(150, self._drain)

    def _apply_row(self, rec):
        if rec["sid"] in self.rows:
            return
        self.rows[rec["sid"]] = rec
        if self._sort != ("mtime", True):       # 用户改过排序：整体重排一遍
            self._render_all()
            return
        try:
            self.tree.insert("", "end", iid=rec["sid"], values=self._row_vals(rec),
                             tags=("even" if len(self.rows) % 2 else "odd",))
        except tk.TclError:
            pass

    # ---- 列表 ----
    def _row_vals(self, r):
        proj = short_path(r["cwd"]) if r["cwd"] else r["proj"]
        mt = datetime.datetime.fromtimestamp(r["mtime"]).strftime("%m-%d %H:%M")
        tin, tout, hit, miss = r["usage"]
        return (proj, r["brief"], r["sid"][:8] + "…", mt,
                fmt_wan(tin), fmt_wan(tout), fmt_wan(hit), fmt_wan(miss),
                fmt_wan(r["tokens"]))

    def _row_key(self, r):
        k = self._sort[0]
        if k == "proj":
            return (r["cwd"] or r["proj"]).lower()
        if k == "brief":
            return r["brief"].lower()
        if k == "session":
            return r["sid"]
        if k in self.UKEY:
            return r["usage"][self.UKEY[k]]
        if k == "tot":
            return r["tokens"]
        return r["mtime"]

    def _sort_by(self, col):
        self._sort = (col, not self._sort[1]) if self._sort[0] == col else (col, False)
        for key, _w, _a in self.COLS:
            arrow = ""
            if self._sort[0] == key:
                arrow = " ▲" if not self._sort[1] else " ▼"
            self.tree.heading(key, text=self._col_text(key) + arrow)
        self._render_all()

    def _render_all(self):
        sel = self.tree.selection()
        for iid in self.tree.get_children():
            self.tree.delete(iid)
        rows = sorted(self.rows.values(), key=self._row_key, reverse=self._sort[1])
        for idx, r in enumerate(rows):
            try:
                self.tree.insert("", "end", iid=r["sid"], values=self._row_vals(r),
                                 tags=("odd" if idx % 2 else "even",))
            except tk.TclError:
                pass
        for iid in sel:
            if self.tree.exists(iid):
                self.tree.selection_set(iid)
                break

    # ---- 动作 ----
    def _to_monitor(self):
        sel = self.tree.selection()
        if not sel:
            self.app.log("", tr("界面", "ui"),
                         tr("请先选中一个会话", "Select a session first"), "warn")
            return
        r = self.rows.get(sel[0])
        if not r:
            return
        proj = r["cwd"]
        if not proj or not os.path.isdir(proj):
            self.app.log("", tr("界面", "ui"),
                         tr(f"读不到该会话的真实项目目录（cwd），请手动创建监控项：{r['proj']}",
                            f"Can't resolve this session's real project dir (cwd); create the monitor "
                            f"manually: {r['proj']}"), "warn")
            return
        cfg = default_monitor(proj_dir=proj, mode="watch", session_id=r["sid"])
        MonitorDialog(self.app, cfg, self.app._on_save_monitor, is_new=True)

    def _on_close(self):
        self._gen += 1     # 让后台扫描线程尽快停
        self.destroy()


# ---------------- 事件气泡 ----------------

class Toast(tk.Toplevel):
    """右下角轻量提示，无第三方依赖，点击可聚焦主窗口"""

    def __init__(self, master, title, msg, level="info", index=0):
        super().__init__(master)
        self.withdraw()
        self.overrideredirect(True)
        try:
            self.attributes("-topmost", True)
        except tk.TclError:
            pass
        self.master_app = master
        s = getattr(master, "s", 1.0)
        self.font_ui = getattr(master, "font_ui", ("TkDefaultFont", 9))
        bg, accent = {
            "ok": ("#eaf7ef", C["green"]),
            "warn": ("#fdf4e5", C["orange"]),
            "error": ("#fdecea", C["red"]),
            "info": ("#eef3ff", C["accent"]),
        }.get(level, ("#eef3ff", C["accent"]))
        w = int(380 * s)
        outer = tk.Frame(self, bg=accent)
        outer.pack(fill="both", expand=True)
        inner = tk.Frame(outer, bg=bg)
        inner.pack(fill="both", expand=True, padx=(max(1, int(4 * s)), 0))
        box = tk.Frame(inner, bg=bg)
        box.pack(fill="both", expand=True, padx=int(12 * s), pady=int(9 * s))
        tk.Label(box, text=title, bg=bg, fg=C["text"], font=(self.font_ui[0], 9, "bold"),
                 anchor="w").pack(fill="x")
        tk.Label(box, text=msg, bg=bg, fg=C["sub"], font=(self.font_ui[0], 8), anchor="w",
                 justify="left", wraplength=w - int(46 * s)).pack(fill="x", pady=(int(3 * s), 0))
        self.update_idletasks()
        h = self.winfo_reqheight()
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        x = sw - w - int(18 * s)
        y = sh - int(64 * s) - h - index * (h + int(8 * s))
        self.geometry(f"{w}x{h}+{x}+{max(int(8 * s), y)}")
        for widget in (self, outer, inner, box):
            widget.bind("<Button-1>", self._click)
        self.deiconify()
        self.after(10000, self._fade)      # 停留 10 秒再淡出，留足阅读时间

    def _click(self, _e=None):
        try:
            self.master_app.activate()
        except Exception:
            pass
        self.destroy()

    def _fade(self, alpha=1.0):
        if not self.winfo_exists():
            return
        alpha -= 0.12
        if alpha <= 0:
            self.destroy()
            return
        try:
            self.attributes("-alpha", alpha)
        except tk.TclError:
            self.destroy()
            return
        self.after(28, lambda: self._fade(alpha))


# ---------------- 主界面 ----------------

class App(tk.Tk):
    LOG_MAX = 4000
    COLS = (
        ("status", 124, "center"),
        ("name", 168, "w"),
        ("engine", 72, "center"),
        ("mode", 72, "center"),
        ("proj", 210, "w"),
        ("session", 88, "center"),
        ("polls", 54, "center"),
        ("resumes", 54, "center"),
        ("rate", 54, "center"),
        ("elapsed", 80, "center"),
    )
    COL_TEXT = {
        "status": ("状态", "Status"),
        "name": ("名称", "Name"),
        "engine": ("引擎", "Engine"),
        "mode": ("模式", "Mode"),
        "proj": ("项目目录", "Project dir"),
        "session": ("目标会话", "Session"),
        "polls": ("巡检", "Polls"),
        "resumes": ("续跑", "Resumes"),
        "rate": ("命中", "Hits"),
        "elapsed": ("运行时长", "Elapsed"),
    }

    def __init__(self):
        super().__init__()
        load_prefs()          # 语言/续跑语句要先于界面构建加载
        self.s = 1.0
        try:
            dpi = float(self.winfo_fpixels("1i"))
            # Retina 上 fpixels 反映的是逻辑 DPI，缩放系数仍按 96 基准折算，范围限制在 1~2
            self.s = max(1.0, min(2.0, round(dpi / 96.0 * 4) / 4))
            self.tk.call("tk", "scaling", dpi / 72.0)
        except Exception:
            pass
        fams = set(tkfont.families(self))
        # 字体按平台选：Windows 用 Segoe UI，macOS 用系统自带的 Helvetica Neue / SF，
        # 都没有就退回 Tk 默认字体——硬写 Segoe UI 在 Mac 上只会静默回退成别的字体
        if os.name == "nt":
            ui_cands = ("Segoe UI", "Microsoft YaHei UI", "Tahoma")
        elif sys.platform == "darwin":
            ui_cands = ("SF Pro Text", "Helvetica Neue", "PingFang SC", "Lucida Grande")
        else:
            ui_cands = ("DejaVu Sans", "Noto Sans CJK SC", "Liberation Sans")
        ui_family = next((f for f in ui_cands if f in fams), "")
        self.font_ui = (ui_family, 9) if ui_family else ("TkDefaultFont", 9)
        mono_cands = (("Cascadia Mono", "Consolas", "JetBrains Mono", "Courier New")
                      if os.name == "nt"
                      else ("SF Mono", "Menlo", "Monaco", "JetBrains Mono", "DejaVu Sans Mono"))
        self.mono = next((f for f in mono_cands if f in fams), "TkFixedFont")

        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w = min(self.px(1120), int(sw * 0.94))
        h = min(self.px(800), int(sh * 0.9))
        self.geometry(f"{w}x{h}+{(sw - w)//2}+{max(0, (sh - h)//3)}")
        # 最小尺寸不能超过屏幕，否则小屏/高分屏上窗口会超出可视区域
        self.minsize(min(self.px(980), max(480, int(sw * 0.9))),
                     min(self.px(680), max(360, int(sh * 0.85))))
        self.configure(bg=C["bg"])
        self._apply_window_icon()

        self.monitors = {}     # id -> {"cfg":..., "wd":..., "worker":..., "start_ts":...}
        self.log_q = []
        self.log_lock = threading.Lock()
        self.log_buf = []      # (line, level, mid)
        self.toast_q = []
        self._toasts = []
        self._act_q = queue.Queue()   # 第二实例/托盘图标的请求，由主线程取（不能跨线程调 Tk）
        self.tray = TrayIcon(self)
        self._row_cache = {}
        self._sort = ("name", False)
        self._filter_mid = ""
        self._render_job = None
        self._settings = {"auto_restore": False, "notify": True,
                          "close_to_tray": True, "autostart": False}
        self._last_running = []

        self._init_vars()
        self._setup_style()
        self._build_ui()
        self._load_config()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        if sys.platform == "darwin":
            # macOS 的 Cmd+Q / Dock 退出走的是 tk::mac::Quit，不经过 WM_DELETE_WINDOW，
            # 不接上的话退出时会跳过停监控、杀子进程、存配置和刷日志。
            # 注意这里必须真退出，不能走"最小化到托盘"的 _on_close。
            try:
                self.createcommand("tk::mac::Quit", self._quit)
            except tk.TclError:
                pass
        self.after(200, self._pump_log)
        self.after(300, self._pump_activation)
        self.after(500, self._tick)
        self.after(400, self._maybe_auto_restore)
        self.after(600, self._start_tray_if_enabled)
        self.after(800, self._sync_autostart_on_start)

    def _pump_activation(self):
        """主线程里取出唤窗/托盘请求并执行（socket、托盘线程只往队列里放）。"""
        try:
            while True:
                cmd = self._act_q.get_nowait()
                if cmd == "activate":
                    self.activate()
                elif cmd == "quit":
                    self._quit()
                    return        # 窗口已销毁，不要再排下一次轮询
                elif cmd == "open_logs":
                    self._open_logs()
        except queue.Empty:
            pass
        self.after(300, self._pump_activation)

    # ---- 基础 ----
    def px(self, n):
        return max(1, int(round(n * self.s)))

    def _init_vars(self):
        self.var_autoscroll = tk.BooleanVar(value=True)
        self.var_show_raw = tk.BooleanVar(value=False)
        self.var_err_only = tk.BooleanVar(value=False)
        self.var_notify = tk.BooleanVar(value=True)
        self.var_autorestore = tk.BooleanVar(value=False)
        self.var_close_tray = tk.BooleanVar(value=True)
        self.var_autostart = tk.BooleanVar(value=False)
        self.v_search = tk.StringVar()
        self.v_filter = tk.StringVar(value=tr("全部监控", "All monitors"))
        # trace 只挂一次（语言切换会整树重建 UI，但不能重复挂回调）
        self.v_search.trace_add("write", lambda *_a: self._schedule_render())

    def _setup_style(self):
        st = ttk.Style(self)
        try:
            st.theme_use("clam")
        except tk.TclError:
            pass
        st.configure(".", background=C["bg"], foreground=C["text"], font=self.font_ui)
        st.configure("Card.TFrame", background=C["card"])
        st.configure("Bg.TFrame", background=C["bg"])
        st.configure("Bg.TLabel", background=C["bg"], foreground=C["sub"], font=(self.font_ui[0], 8))
        st.configure("Card.TLabel", background=C["card"], foreground=C["text"], font=self.font_ui)
        st.configure("Card.TCheckbutton", background=C["card"], foreground=C["sub"], font=(self.font_ui[0], 8))
        st.map("Card.TCheckbutton", background=[("active", C["card"])])
        st.configure("Card.TRadiobutton", background=C["card"], foreground=C["text"], font=self.font_ui)
        st.map("Card.TRadiobutton", background=[("active", C["card"])])
        st.configure("Bg.TCheckbutton", background=C["bg"], foreground=C["sub"], font=(self.font_ui[0], 8))
        st.map("Bg.TCheckbutton", background=[("active", C["bg"])])
        st.configure("WD.TEntry", fieldbackground="white", foreground=C["text"],
                     bordercolor=C["border"], lightcolor=C["border"], darkcolor=C["border"],
                     insertcolor=C["text"], padding=self.px(6))
        st.map("WD.TEntry", bordercolor=[("focus", C["accent"])],
               lightcolor=[("focus", C["accent"])], darkcolor=[("focus", C["accent"])])
        st.configure("WD.TCombobox", fieldbackground="white", background=C["chip"],
                     foreground=C["text"], bordercolor=C["border"], lightcolor=C["border"],
                     darkcolor=C["border"], arrowcolor=C["sub"], padding=self.px(4))
        st.map("WD.TCombobox", fieldbackground=[("readonly", "white")],
               bordercolor=[("focus", C["accent"])], lightcolor=[("focus", C["accent"])],
               darkcolor=[("focus", C["accent"])])
        st.configure("WD.TSpinbox", fieldbackground="white", background=C["chip"],
                     foreground=C["text"], bordercolor=C["border"], lightcolor=C["border"],
                     darkcolor=C["border"], arrowcolor=C["sub"], padding=self.px(4))
        st.configure("WD.Treeview", background=C["card"], fieldbackground=C["card"],
                     foreground=C["text"], rowheight=self.px(26), borderwidth=0,
                     font=self.font_ui)
        st.map("WD.Treeview", background=[("selected", C["sel"])],
               foreground=[("selected", C["text"])])
        st.configure("WD.Treeview.Heading", background=C["chip"], foreground=C["sub"],
                     relief="flat", font=(self.font_ui[0], 9, "bold"), padding=(self.px(8), self.px(6)))
        st.map("WD.Treeview.Heading", background=[("active", C["chip_hover"])])
        st.configure("WD.Vertical.TScrollbar", gripcount=0, background=C["chip"],
                     darkcolor=C["chip"], lightcolor=C["chip"], troughcolor=C["card"],
                     bordercolor=C["card"], arrowcolor=C["muted"], width=self.px(10))
        st.map("WD.Vertical.TScrollbar", background=[("active", C["chip_hover"])])
        try:
            self.option_add("*TCombobox*Listbox.font", self.font_ui)
            self.option_add("*TCombobox*Listbox.background", "white")
            self.option_add("*TCombobox*Listbox.foreground", C["text"])
            self.option_add("*TCombobox*Listbox.selectBackground", C["sel"])
            self.option_add("*TCombobox*Listbox.selectForeground", C["text"])
        except tk.TclError:
            pass

    def _card(self, parent):
        return tk.Frame(parent, bg=C["card"], highlightbackground=C["border"],
                        highlightthickness=1, bd=0)

    def _btn(self, parent, text, cmd, kind="ghost", width=None, bold=False):
        style = {
            "primary": (C["accent"], "white", C["accent_dark"], "white"),
            "green": (C["green"], "white", C["green_dark"], "white"),
            "red": (C["red"], "white", C["red_dark"], "white"),
            "soft": (C["chip"], C["text"], C["chip_hover"], C["text"]),
            "ghost": (C["card"], C["sub"], C["chip"], C["text"]),
            "danger": (C["card"], C["red"], "#fdecea", C["red_dark"]),
        }[kind]
        b = tk.Button(parent, text=text, command=cmd,
                      font=(self.font_ui[0], 9, "bold" if bold or kind in ("primary", "green", "red") else "normal"),
                      bg=style[0], fg=style[1], activebackground=style[2], activeforeground=style[3],
                      disabledforeground="#aeb6c2", relief="flat", bd=0, highlightthickness=0,
                      cursor="hand2", padx=self.px(12), pady=self.px(5))
        if width:
            b.config(width=width)
        b._base_bg, b._hover_bg = style[0], style[2]
        b.bind("<Enter>", lambda _e, w=b: w.config(bg=w._hover_bg) if w["state"] != "disabled" else None)
        b.bind("<Leave>", lambda _e, w=b: w.config(bg=w._base_bg) if w["state"] != "disabled" else None)
        return b

    @staticmethod
    def _enable(btn, ok):
        if getattr(btn, "_enabled", None) == ok:
            return
        btn._enabled = ok
        btn.config(state="normal" if ok else "disabled",
                   cursor="hand2" if ok else "arrow",
                   bg=btn._base_bg if ok else "#f4f6f9")

    def _chk(self, parent, text, var, cmd=None, bg=None):
        bg = bg or C["card"]
        return tk.Checkbutton(parent, text=text, variable=var, command=cmd,
                              bg=bg, fg=C["sub"], activebackground=bg, activeforeground=C["text"],
                              selectcolor="white", font=(self.font_ui[0], 8),
                              bd=0, highlightthickness=0, cursor="hand2", padx=0, pady=0)

    # ---- UI ----
    def _apply_window_icon(self):
        """标题栏与任务栏图标：Windows 用多尺寸 .ico，macOS/Linux 用 PNG。

        macOS 的 Tk 不认 .ico（iconbitmap 会抛 TclError），所以非 Windows 直接走 PNG。
        """
        if os.name == "nt" and os.path.exists(ICON_PATH):
            try:
                self.iconbitmap(ICON_PATH)
                return
            except tk.TclError:
                pass
        ph = load_icon_photo(self.px(32))
        if ph is not None:
            self._win_icon = ph
            try:
                self.iconphoto(True, ph)
            except tk.TclError:
                pass

    def _build_ui(self):
        self.title(tr(f"看门狗 v{VERSION}", f"Watchdog v{VERSION}"))
        # 顶栏
        head = self._card(self)
        head.pack(fill="x", padx=self.px(14), pady=(self.px(12), self.px(8)))
        hrow = tk.Frame(head, bg=C["card"])
        hrow.pack(fill="x", padx=self.px(16), pady=self.px(12))
        self._logo_img = load_icon_photo(self.px(46))
        if self._logo_img is not None:
            logo = tk.Label(hrow, image=self._logo_img, bg=C["card"], bd=0, padx=0, pady=0)
        else:
            logo = tk.Label(hrow, text="W", bg=C["accent"], fg="white",
                            font=(self.font_ui[0], 15, "bold"), width=2, pady=self.px(2))
        logo.pack(side="left", padx=(0, self.px(12)))
        tbox = tk.Frame(hrow, bg=C["card"])
        tbox.pack(side="left")
        tk.Label(tbox, text=tr("看门狗", "Watchdog"), bg=C["card"], fg=C["text"],
                 font=(self.font_ui[0], 17, "bold")).pack(anchor="w")
        sub = tk.Frame(tbox, bg=C["card"])
        sub.pack(anchor="w", pady=(self.px(3), 0))
        tk.Label(sub, text=f"v{VERSION}", bg=C["chip"], fg=C["sub"],
                 font=(self.font_ui[0], 7, "bold"), padx=self.px(5)).pack(side="left", padx=(0, self.px(8)))
        tk.Label(sub, text=tr("Claude Code / Codex · 多监控并行 · 限速自动续跑",
                              "Claude Code / Codex · parallel monitors · auto-resume on rate limits"),
                 bg=C["card"], fg=C["muted"], font=(self.font_ui[0], 9)).pack(side="left")
        self.badge = tk.Label(hrow, text=tr("● 空闲", "● idle"), bg="#9aa4b2", fg="white",
                              font=(self.font_ui[0], 9, "bold"), padx=self.px(14), pady=self.px(6))
        self.badge.pack(side="right")

        # 工具栏
        bar = self._card(self)
        bar.pack(fill="x", padx=self.px(14), pady=(0, self.px(8)))
        row = tk.Frame(bar, bg=C["card"])
        row.pack(fill="x", padx=self.px(10), pady=self.px(8))
        self.btn_add = self._btn(row, tr("＋ 添加监控", "＋ Add monitor"), self._add, "primary")
        self.btn_add.pack(side="left", padx=(0, self.px(6)))
        self.btn_edit = self._btn(row, tr("编辑", "Edit"), self._edit, "ghost")
        self.btn_edit.pack(side="left", padx=self.px(2))
        self.btn_dup = self._btn(row, tr("复制", "Duplicate"), self._duplicate, "ghost")
        self.btn_dup.pack(side="left", padx=self.px(2))
        self.btn_del = self._btn(row, tr("删除", "Delete"), self._delete, "danger")
        self.btn_del.pack(side="left", padx=self.px(2))
        self._sep(row)
        self.btn_start = self._btn(row, tr("▶ 启动", "▶ Start"), self._start_sel, "green")
        self.btn_start.pack(side="left", padx=self.px(2))
        self.btn_stop = self._btn(row, tr("■ 停止", "■ Stop"), self._stop_sel, "red")
        self.btn_stop.pack(side="left", padx=self.px(2))
        self._sep(row)
        self._btn(row, tr("全部启动", "Start all"), self._start_all, "soft").pack(side="left", padx=self.px(2))
        self._btn(row, tr("全部停止", "Stop all"), self._stop_all, "soft").pack(side="left", padx=self.px(2))
        # 语言切换：中文界面显示 EN、英文界面显示 中文
        self._btn(row, tr("EN", "中文"), self._switch_lang, "soft").pack(side="left", padx=(self.px(2), 0))
        self._btn(row, tr("会话发现", "Sessions"), self._open_sessions, "ghost").pack(
            side="right", padx=(self.px(4), 0))
        self._btn(row, tr("打开日志目录", "Open logs"), self._open_logs, "ghost").pack(
            side="right", padx=(self.px(4), 0))

        # 主体：上下可拖拽
        body = tk.Frame(self, bg=C["bg"])
        body.pack(fill="both", expand=True, padx=self.px(14))
        self.paned = tk.PanedWindow(body, orient="vertical", bg=C["bg"], bd=0,
                                    sashwidth=self.px(9), sashrelief="flat",
                                    sashpad=0, showhandle=False, opaqueresize=True)
        self.paned.pack(fill="both", expand=True)

        # 监控列表
        lc = self._card(self.paned)
        self.list_card = lc
        self.paned.add(lc, minsize=self.px(150), height=self.px(200), stretch="never")
        lhead = tk.Frame(lc, bg=C["card"])
        lhead.pack(fill="x", padx=self.px(14), pady=(self.px(10), self.px(4)))
        tk.Label(lhead, text=tr("监控列表", "Monitors"), bg=C["card"], fg=C["text"],
                 font=(self.font_ui[0], 11, "bold")).pack(side="left")
        tk.Label(lhead, text=tr("双击编辑 · 右键更多操作 · 点表头排序",
                                "Double-click to edit · right-click for more · click headers to sort"),
                 bg=C["card"], fg=C["muted"], font=(self.font_ui[0], 8)).pack(side="left", padx=self.px(10))
        self.lbl_count = tk.Label(lhead, text="", bg=C["card"], fg=C["sub"],
                                  font=(self.font_ui[0], 8))
        self.lbl_count.pack(side="right")

        tw = tk.Frame(lc, bg=C["card"])
        tw.pack(fill="both", expand=True, padx=self.px(12), pady=(0, self.px(12)))
        cols = [c[0] for c in self.COLS]
        self.tree = ttk.Treeview(tw, columns=cols, show="headings", height=6,
                                 selectmode="extended", style="WD.Treeview")
        for key, width, anchor in self.COLS:
            self.tree.heading(key, text=self._col_text(key), command=lambda c=key: self._sort_by(c))
            self.tree.column(key, width=self.px(width), minwidth=self.px(50),
                             anchor=anchor, stretch=(key == "proj"))
        self.tree.tag_configure("even", background="#ffffff")
        self.tree.tag_configure("odd", background="#fafbfd")
        self.tree.tag_configure("running", foreground=C["green"])
        self.tree.tag_configure("stopped", foreground="#98a1ad")
        self.tree.tag_configure("warn", foreground=C["orange"])
        self.tree.tag_configure("error", foreground=C["red"])
        sb = ttk.Scrollbar(tw, orient="vertical", command=self.tree.yview,
                           style="WD.Vertical.TScrollbar")
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        self.empty_lbl = tk.Label(tw, text=tr("还没有监控项，点击「＋ 添加监控」开始",
                                              "No monitors yet — click '＋ Add monitor' to begin"),
                                  bg=C["card"], fg=C["muted"], font=(self.font_ui[0], 10))

        self.tree.bind("<Double-1>", lambda _e: self._edit())
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._update_actions())
        self.tree.bind("<Button-3>", self._popup_menu)
        if sys.platform == "darwin":
            # macOS 用户习惯 Control+左键呼出右键菜单，部分 Tk/Aqua 版本不会自动转成 Button-3
            self.tree.bind("<Control-Button-1>", self._popup_menu)
        self.tree.bind("<Delete>", lambda _e: self._delete())
        self.tree.bind("<F2>", lambda _e: self._edit())
        self.tree.bind("<Return>", lambda _e: self._start_sel())

        # 日志
        lg = self._card(self.paned)
        self.paned.add(lg, minsize=self.px(150), stretch="always")
        lhead2 = tk.Frame(lg, bg=C["card"])
        lhead2.pack(fill="x", padx=self.px(14), pady=(self.px(10), self.px(2)))
        tk.Label(lhead2, text=tr("运行日志", "Run log"), bg=C["card"], fg=C["text"],
                 font=(self.font_ui[0], 11, "bold")).pack(side="left")
        tk.Label(lhead2, text=tr("原始输出默认折叠", "raw output collapsed by default"),
                 bg=C["card"], fg=C["muted"], font=(self.font_ui[0], 8)).pack(side="left", padx=self.px(8))
        self._btn(lhead2, tr("清空", "Clear"), self._clear_log, "ghost").pack(side="right")
        self._btn(lhead2, tr("复制", "Copy"), self._copy_log, "ghost").pack(side="right", padx=(0, self.px(4)))

        lbar = tk.Frame(lg, bg=C["card"])
        lbar.pack(fill="x", padx=self.px(14), pady=(self.px(4), self.px(6)))
        tk.Label(lbar, text=tr("监控项", "Monitor"), bg=C["card"], fg=C["sub"],
                 font=(self.font_ui[0], 8)).pack(side="left", padx=(0, self.px(5)))
        self.cb_filter = ttk.Combobox(lbar, textvariable=self.v_filter, state="readonly",
                                      width=15, style="WD.TCombobox")
        self.cb_filter.pack(side="left")
        self.cb_filter.bind("<<ComboboxSelected>>", lambda _e: self._on_filter_change())
        tk.Label(lbar, text=tr("搜索", "Search"), bg=C["card"], fg=C["sub"],
                 font=(self.font_ui[0], 8)).pack(side="left", padx=(self.px(12), self.px(5)))
        self.ent_search = tk.Entry(lbar, textvariable=self.v_search, width=16, font=(self.font_ui[0], 9),
                                   bg="white", fg=C["text"], relief="flat", bd=0,
                                   highlightthickness=1, highlightbackground=C["border"],
                                   highlightcolor=C["accent"], insertbackground=C["text"])
        self.ent_search.pack(side="left")
        self._chk(lbar, tr("只看异常", "Errors only"), self.var_err_only, self._render_log).pack(
            side="left", padx=(self.px(12), 0))
        self._chk(lbar, tr("原始输出", "Raw output"), self.var_show_raw, self._render_log).pack(
            side="left", padx=(self.px(8), 0))
        self._chk(lbar, tr("自动滚动", "Auto-scroll"), self.var_autoscroll).pack(
            side="left", padx=(self.px(8), 0))

        tw2 = tk.Frame(lg, bg=C["card"])
        tw2.pack(fill="both", expand=True, padx=self.px(12), pady=(0, self.px(12)))
        self.txt = tk.Text(tw2, font=(self.mono, 9), state="disabled", wrap="word", height=10,
                           bg="#fbfcfe", fg="#3a4353", relief="flat", bd=0,
                           highlightthickness=1, highlightbackground="#e4e9f0",
                           padx=self.px(10), pady=self.px(8), insertbackground=C["text"],
                           selectbackground="#cfe0ff", spacing1=self.px(1), spacing3=self.px(1))
        tsb = ttk.Scrollbar(tw2, orient="vertical", command=self.txt.yview, style="WD.Vertical.TScrollbar")
        self.txt.configure(yscrollcommand=tsb.set)
        self.txt.pack(side="left", fill="both", expand=True)
        tsb.pack(side="right", fill="y")
        self.log_ph = tk.Label(tw2, text=tr("暂无日志 · 启动监控后这里会实时输出",
                                            "No logs yet · output appears here once a monitor starts"),
                               bg="#fbfcfe", fg=C["muted"], font=(self.font_ui[0], 9))
        for tag, color in (("ok", "#0f7b45"), ("warn", "#b45309"), ("error", "#b42318"),
                           ("info", "#3a4353"), ("detail", "#6b7686"),
                           ("stream", "#8a94a3"), ("sys", "#2f6feb")):
            self.txt.tag_configure(tag, foreground=color)
        self.txt.tag_configure("ok", font=(self.mono, 9, "bold"))

        # 状态栏
        foot = tk.Frame(self, bg=C["bg"])
        foot.pack(fill="x", padx=self.px(16), pady=(self.px(6), self.px(10)))
        self.lbl_stats = tk.Label(foot, text="", bg=C["bg"], fg=C["sub"], font=(self.font_ui[0], 8))
        self.lbl_stats.pack(side="left")
        tk.Label(foot, text=tr(f"v{VERSION} · config.json · logs/ · 单实例",
                               f"v{VERSION} · config.json · logs/ · single instance"), bg=C["bg"],
                 fg=C["muted"], font=(self.font_ui[0], 8)).pack(side="right")
        self._chk(foot, tr("启动时恢复上次运行", "Restore last run on startup"), self.var_autorestore,
                  self._save_config, bg=C["bg"]).pack(side="right", padx=(0, self.px(14)))
        self._chk(foot, tr("事件提醒", "Event notifications"), self.var_notify, self._save_config,
                  bg=C["bg"]).pack(side="right", padx=(0, self.px(10)))
        chk_tray = self._chk(foot, tr("关闭时最小化到托盘", "Minimize to tray on close"),
                             self.var_close_tray, self._on_tray_toggle, bg=C["bg"])
        if not tray_available():
            chk_tray.config(state="disabled", cursor="arrow")
        chk_tray.pack(side="right", padx=(0, self.px(10)))
        self._chk(foot, tr("开机自启", "Start at boot"), self.var_autostart,
                  self._on_autostart_toggle, bg=C["bg"]).pack(side="right", padx=(0, self.px(10)))

        self._update_headings()
        self._update_placeholder()

    def _sep(self, parent):
        tk.Frame(parent, bg=C["border"], width=1).pack(side="left", fill="y",
                                                      padx=self.px(8), pady=self.px(3))

    # ---- 配置 ----
    def _load_config(self):
        data = read_config()
        items = data.get("monitors")
        if items is None and data.get("proj_dir"):
            items = [data]  # 兼容 v2 单任务配置
        keys = set(default_monitor())
        for cfg in items or []:
            m = default_monitor(**{k: v for k, v in cfg.items() if k in keys})
            self.monitors[m["id"]] = {"cfg": m, "wd": None, "worker": None, "start_ts": None}
            # 配置可能是从别的机器拷来的：路径在这台机器上不存在就明确提示，别让它默默巡检不到
            d = m.get("proj_dir") or ""
            if d and not os.path.isdir(d):
                self.log(m["id"], m["name"] or tr("未命名", "unnamed"),
                         tr(f"[配置] 项目目录在这台机器上不存在：{d}（请编辑该监控项重新选择目录）",
                            f"[Config] project dir doesn't exist on this machine: {d} "
                            "(edit this monitor and pick the directory again)"), "warn")
        self._settings["auto_restore"] = bool(data.get("auto_restore", False))
        self._settings["notify"] = bool(data.get("notify", True))
        # 托盘默认开；没装 pystray 时强制关，避免"关窗后程序消失却无法唤回"
        self._settings["close_to_tray"] = (tray_available()
                                           and bool(data.get("close_to_tray", True)))
        self._settings["autostart"] = bool(data.get("autostart", False))
        self._last_running = list(data.get("running_ids", []) or [])
        self.var_autorestore.set(self._settings["auto_restore"])
        self.var_notify.set(self._settings["notify"])
        self.var_close_tray.set(self._settings["close_to_tray"])
        self.var_autostart.set(self._settings["autostart"])
        self._refresh_filters()
        self._sync_rows()
        self._update_actions()
        self._update_stats()
        self._auto_pane_height()
        # 默认选中第一项，工具栏按钮即可直接使用
        first = self.tree.get_children()[:1]
        if first:
            self.tree.selection_set(first)
            self._update_actions()

    def _save_config(self):
        running = [mid for mid, it in self.monitors.items()
                   if it["worker"] and it["worker"].is_alive()]
        data = {
            "monitors": [it["cfg"] for it in self.monitors.values()],
            "auto_restore": bool(self.var_autorestore.get()) if hasattr(self, "var_autorestore") else False,
            "notify": bool(self.var_notify.get()) if hasattr(self, "var_notify") else True,
            "close_to_tray": bool(self.var_close_tray.get()) if hasattr(self, "var_close_tray") else False,
            "autostart": bool(self.var_autostart.get()) if hasattr(self, "var_autostart") else False,
            "running_ids": running,
            "lang": PREFS.get("lang", "zh"),
            "resume_zh": PREFS.get("resume_zh", "继续"),
            "resume_en": PREFS.get("resume_en", "continue"),
            "defaults": dict(DEFAULTS),
        }
        try:
            os.makedirs(DATA_DIR, exist_ok=True)
            tmp = CFG_PATH + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False, indent=2)
            os.replace(tmp, CFG_PATH)     # 原子替换，写到一半被杀也不会留半个配置
        except OSError as e:
            # v4.1：不再静默吞掉——写不进去（只读目录 / 权限）必须让用户看见
            try:
                self.log("", tr("配置", "config"),
                         tr(f"[错误] 配置保存失败（{CFG_PATH}）：{e}",
                            f"[Error] failed to save config ({CFG_PATH}): {e}"), "error")
            except Exception:
                pass

    def _maybe_auto_restore(self):
        if not self._settings.get("auto_restore") or not self._last_running:
            return
        started = 0
        for mid in self._last_running:
            if mid in self.monitors:
                self._start_one(mid)
                started += 1
        if started:
            self.log("", tr("系统", "system"),
                     tr(f"已按上次运行状态自动启动 {started} 个监控项",
                        f"Auto-started {started} monitors from the last run state"), "ok")

    # ---- 列表 ----
    def _refresh_filters(self):
        names = [tr("全部监控", "All monitors")] + [it["cfg"]["name"] for it in self.monitors.values()]
        self._filter_ids = [""] + list(self.monitors.keys())
        self.cb_filter.config(values=names)
        if self.v_filter.get() not in names:
            self.v_filter.set(names[0])
            self._filter_mid = ""

    def _on_filter_change(self):
        idx = self.cb_filter.current()
        self._filter_mid = self._filter_ids[idx] if 0 <= idx < len(self._filter_ids) else ""
        self._render_log()

    def _sync_rows(self):
        mids = list(self.monitors.keys())
        current = list(self.tree.get_children())
        for iid in current:
            if iid not in self.monitors:
                self.tree.delete(iid)
                self._row_cache.pop(iid, None)
        for mid in mids:
            if mid not in self.tree.get_children():
                it = self.monitors[mid]
                vals = self._row_values(it)
                tags = self._row_tags(it, 0)
                self.tree.insert("", "end", iid=mid, values=vals, tags=tags)
                self._row_cache[mid] = (vals, tags)
        order = sorted(mids, key=self._sort_key, reverse=self._sort[1])
        if list(self.tree.get_children()) != order:
            for idx, mid in enumerate(order):
                self.tree.move(mid, "", idx)
        for idx, mid in enumerate(order):
            it = self.monitors[mid]
            vals = self._row_values(it)
            tags = self._row_tags(it, idx)
            if self._row_cache.get(mid) != (vals, tags):
                self.tree.item(mid, values=vals, tags=tags)
                self._row_cache[mid] = (vals, tags)
        if mids:
            self.empty_lbl.place_forget()
        else:
            self.empty_lbl.place(relx=0.5, rely=0.5, anchor="center")

    def _auto_pane_height(self):
        """按监控项数量调整列表区高度，把更多空间留给日志"""
        n = len(self.monitors)
        h = self.px(88) + max(1, min(n, 8)) * self.px(26)
        h = max(self.px(150), min(self.px(300), h))
        try:
            self.paned.paneconfigure(self.list_card, height=h)
        except tk.TclError:
            pass

    def _row_tags(self, it, idx):
        running = bool(it["worker"] and it["worker"].is_alive())
        tag = "running"
        if not running:
            tag = "stopped"
        elif it["wd"] and it["wd"].phase and it["wd"].phase[0] in ("backoff", "resume"):
            tag = "warn"
        return (tag, "odd" if idx % 2 else "even")

    def _row_values(self, it):
        cfg = it["cfg"]
        running = bool(it["worker"] and it["worker"].is_alive())
        wd = it["wd"]
        if running:
            status = "● " + fmt_phase(wd.phase if wd else None)
        else:
            status = tr("● 已停止", "● stopped")
        st = wd.stats if wd else {"polls": 0, "resumes": 0, "rate_hits": 0}
        el = fmt_elapsed(time.time() - it["start_ts"]) if running and it["start_ts"] else "—"
        sess = "—"
        if cfg["mode"] == "watch":
            sess = (cfg["session_id"][:8] + "…") if cfg["session_id"] else tr("最新", "latest")
        return (status, cfg["name"], cfg["engine"],
                tr("托管", "managed") if cfg["mode"] == "managed" else tr("盯会话", "watch"),
                short_path(cfg["proj_dir"]), sess, st["polls"], st["resumes"], st["rate_hits"], el)

    def _sort_key(self, mid):
        it = self.monitors[mid]
        cfg = it["cfg"]
        running = bool(it["worker"] and it["worker"].is_alive())
        k = self._sort[0]
        if k == "status":
            return (0 if running else 1, cfg["name"].lower())
        if k == "name":
            return cfg["name"].lower()
        if k == "engine":
            return (cfg["engine"], cfg["name"].lower())
        if k == "mode":
            return (cfg["mode"], cfg["name"].lower())
        if k == "proj":
            return cfg["proj_dir"].lower()
        if k == "session":
            return cfg.get("session_id", "")
        if k in ("polls", "resumes", "rate"):
            st = it["wd"].stats if it["wd"] else {}
            return st.get({"polls": "polls", "resumes": "resumes", "rate": "rate_hits"}[k], 0)
        if k == "elapsed":
            return (time.time() - it["start_ts"]) if running and it["start_ts"] else 0
        return cfg["name"].lower()

    def _sort_by(self, col):
        self._sort = (col, not self._sort[1]) if self._sort[0] == col else (col, False)
        self._update_headings()
        self._sync_rows()

    def _col_text(self, key):
        return tr(*self.COL_TEXT[key])

    def _update_headings(self):
        for key, _w, _a in self.COLS:
            arrow = ""
            if self._sort[0] == key:
                arrow = " ▲" if not self._sort[1] else " ▼"
            self.tree.heading(key, text=self._col_text(key) + arrow)

    # ---- 语言与续跑语句 ----
    def _switch_lang(self):
        """工具栏语言切换：写盘 + 整树重建 UI；旧日志保留，新日志跟随新语言。"""
        to_en = PREFS.get("lang") != "en"
        PREFS["lang"] = "en" if to_en else "zh"
        self._save_config()
        self._rebuild_ui()
        # 托盘菜单文字在图标创建时就固定了，重建图标让它跟随新语言
        if self._settings.get("close_to_tray") and self.tray.is_running():
            self.tray.stop()
            if not self.tray.start():
                self.log("", "ui", "Failed to rebuild tray menu", "warn")
        if to_en:
            self.log("", "ui", "UI language switched to English", "ok")
        else:
            self.log("", "界面", "已切换为中文界面", "ok")

    def _rebuild_ui(self):
        """语言切换后整树重建界面；监控数据与日志缓冲不动，重建后立即回填。"""
        if self._render_job:
            try:
                self.after_cancel(self._render_job)
            except tk.TclError:
                pass
            self._render_job = None
        for w in self.winfo_children():
            w.destroy()
        self._row_cache = {}
        self._build_ui()
        self._refresh_filters()
        self._sync_rows()
        self._update_actions()
        self._update_stats()
        self._auto_pane_height()
        self._render_log()
        # 重建后默认选中第一项，工具栏按钮即可直接使用
        first = self.tree.get_children()[:1]
        if first:
            self.tree.selection_set(first)
            self._update_actions()

    def _open_sessions(self):
        SessionDiscoveryDialog(self)

    def _selected_ids(self):
        return list(self.tree.selection())

    def _update_actions(self):
        sel = self._selected_ids()
        has = bool(sel)
        one = len(sel) == 1
        any_running = any(self.monitors[i]["worker"] and self.monitors[i]["worker"].is_alive()
                          for i in sel if i in self.monitors)
        self._enable(self.btn_edit, one and not any_running)
        self._enable(self.btn_dup, one)
        self._enable(self.btn_del, has)
        any_stopped = any(not (self.monitors[i]["worker"] and self.monitors[i]["worker"].is_alive())
                          for i in sel if i in self.monitors)
        self._enable(self.btn_start, has and any_stopped)
        self._enable(self.btn_stop, has and any_running)

    def _add(self):
        MonitorDialog(self, default_monitor(), self._on_save_monitor, is_new=True)

    def _edit(self):
        ids = self._selected_ids()
        if len(ids) != 1:
            self.log("", tr("界面", "ui"), tr("请先选中一个监控项再编辑", "Select a monitor first"), "warn")
            return
        it = self.monitors[ids[0]]
        if it["worker"] and it["worker"].is_alive():
            self.log("", tr("界面", "ui"),
                     tr("运行中的监控项请先停止再编辑", "Stop a running monitor before editing"), "warn")
            return
        MonitorDialog(self, it["cfg"], self._on_save_monitor, is_new=False)

    def _duplicate(self):
        ids = self._selected_ids()
        if len(ids) != 1:
            self.log("", tr("界面", "ui"), tr("请先选中一个监控项再复制", "Select a monitor first"), "warn")
            return
        cfg = dict(self.monitors[ids[0]]["cfg"])
        cfg["id"] = ""
        cfg["name"] = (cfg["name"] or tr("监控", "monitor")) + tr(" 副本", " copy")
        MonitorDialog(self, cfg, self._on_save_monitor, is_new=True)

    def _on_save_monitor(self, cfg):
        self.monitors[cfg["id"]] = {"cfg": cfg, "wd": None, "worker": None, "start_ts": None}
        self._save_config()
        self._refresh_filters()
        self._sync_rows()
        self._update_actions()
        self._update_stats()
        self._auto_pane_height()
        try:
            self.tree.selection_set(cfg["id"])
            self.tree.see(cfg["id"])
        except tk.TclError:
            pass
        self.log("", tr("界面", "ui"),
                 tr(f"已保存监控项「{cfg['name']}」", f"Saved monitor '{cfg['name']}'"), "ok")

    def _delete(self):
        ids = self._selected_ids()
        if not ids:
            return
        running = [i for i in ids if self.monitors.get(i) and self.monitors[i]["worker"]
                   and self.monitors[i]["worker"].is_alive()]
        if running:
            self.log("", tr("界面", "ui"),
                     tr("请先停止运行中的监控项再删除", "Stop running monitors before deleting"), "warn")
            return
        sep = "、" if PREFS["lang"] != "en" else ", "
        names = sep.join(self.monitors[i]["cfg"]["name"] for i in ids[:3])
        if len(ids) > 3:
            names += tr(f" 等 {len(ids)} 项", f" (+{len(ids)})")
        if not messagebox.askyesno(tr("确认删除", "Confirm delete"),
                                   tr(f"确定删除：{names}？", f"Delete these: {names}?"), parent=self):
            return
        for i in ids:
            self.monitors.pop(i, None)
        self._save_config()
        self._refresh_filters()
        self._sync_rows()
        self._update_actions()
        self._update_stats()
        self._auto_pane_height()

    # ---- 启停 ----
    def _start_one(self, mid):
        it = self.monitors.get(mid)
        if not it or (it["worker"] and it["worker"].is_alive()):
            return
        cfg = it["cfg"]
        name = cfg["name"]
        wd = Watchdog(cfg, lambda msg, level="info", n=name, m=mid: self.log(m, n, msg, level))
        target = wd.loop_watch if cfg["mode"] == "watch" else wd.loop_managed

        def runner():
            try:
                target()
            except Exception as e:
                self.log(mid, name, tr(f"[异常] 监控线程出错: {e}",
                                       f"[Crash] monitor thread error: {e}"), "error")
            finally:
                self.log(mid, name, tr("[系统] 监控已结束", "[System] monitor ended"), "info")

        it["wd"] = wd
        it["worker"] = threading.Thread(target=runner, daemon=True)
        it["start_ts"] = time.time()
        it["worker"].start()
        self.log(mid, name, tr("[系统] 监控已启动", "[System] monitor started"), "ok")
        self._update_actions()

    def _stop_one(self, mid):
        it = self.monitors.get(mid)
        if it and it["wd"]:
            it["wd"].stop()

    def _start_sel(self):
        ids = self._selected_ids()
        if not ids:
            self.log("", tr("界面", "ui"),
                     tr("请先在列表中选中要启动的监控项", "Select a monitor in the list first"), "warn")
            return
        for mid in ids:
            self._start_one(mid)

    def _stop_sel(self):
        for mid in self._selected_ids():
            self._stop_one(mid)

    def _start_all(self):
        for mid in list(self.monitors):
            self._start_one(mid)

    def _stop_all(self):
        for mid in list(self.monitors):
            self._stop_one(mid)

    def _open_proj(self):
        ids = self._selected_ids()
        if len(ids) != 1:
            return
        d = self.monitors[ids[0]]["cfg"]["proj_dir"]
        if os.path.isdir(d):
            try:
                open_path(d)
            except OSError as e:
                self.log("", tr("界面", "ui"), str(e), "error")
        else:
            self.log("", tr("界面", "ui"),
                     tr(f"目录不存在：{d}", f"Directory doesn't exist: {d}"), "error")

    def _popup_menu(self, event):
        iid = self.tree.identify_row(event.y)
        if iid:
            if iid not in self.tree.selection():
                self.tree.selection_set(iid)
            self._update_actions()
        menu = tk.Menu(self, tearoff=0, bg="white", fg=C["text"], activebackground=C["sel"],
                       activeforeground=C["text"], bd=1, relief="solid", font=self.font_ui)
        menu.add_command(label=tr("▶  启动", "▶  Start"), command=self._start_sel)
        menu.add_command(label=tr("■  停止", "■  Stop"), command=self._stop_sel)
        menu.add_separator()
        menu.add_command(label=tr("编辑", "Edit"), command=self._edit)
        menu.add_command(label=tr("复制为新监控", "Duplicate as new"), command=self._duplicate)
        menu.add_command(label=tr("打开项目目录", "Open project dir"), command=self._open_proj)
        menu.add_separator()
        menu.add_command(label=tr("删除", "Delete"), command=self._delete)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def activate(self):
        try:
            self.deiconify()
            self.lift()
            self.focus_force()
            self.attributes("-topmost", True)
            self.after(500, lambda: self.attributes("-topmost", False))
        except tk.TclError:
            pass

    def _destroy_toasts(self):
        for t in list(self._toasts):
            try:
                t.destroy()
            except tk.TclError:
                pass
        self._toasts = []

    def _on_close(self):
        """点 X：按设置决定缩到托盘（监控继续跑）还是真退出。"""
        self._save_config()
        if self._settings.get("close_to_tray") and self.tray.is_running():
            self._destroy_toasts()
            self.withdraw()
            self.tray.notify(tr("已最小化到托盘，监控仍在运行；右键托盘图标可退出。",
                                "Minimized to tray, monitors still running; "
                                "right-click the tray icon to quit."))
            return
        self._quit()

    def _quit(self):
        """真正退出：停监控、刷日志、停托盘、销毁窗口。"""
        self._save_config()
        self._destroy_toasts()
        self._stop_all()
        deadline = time.time() + 3.0
        for it in self.monitors.values():
            w = it["worker"]
            if w and w.is_alive():
                w.join(timeout=max(0.05, deadline - time.time()))
        # 关窗前把残余日志刷进文件：pump 停了，最后 200ms 内的日志别丢
        with self.log_lock:
            items, self.log_q = self.log_q[:], []
        self._file_log_batch(items)
        self.tray.stop()
        self.destroy()

    def _start_tray_if_enabled(self):
        if not self._settings.get("close_to_tray"):
            return
        if not tray_available():
            self.log("", tr("系统", "system"),
                     tr("[警告] 未安装 pystray，托盘常驻不可用；请执行 pip install pystray",
                        "[Warning] pystray not installed; tray mode unavailable. "
                        "Run: pip install pystray"), "warn")
            return
        if not self.tray.start():
            self.log("", tr("系统", "system"),
                     tr("[错误] 托盘图标启动失败，关窗将改为直接退出",
                        "[Error] failed to start tray icon; closing window will quit"), "error")

    def _on_tray_toggle(self):
        enabled = bool(self.var_close_tray.get())
        self._settings["close_to_tray"] = enabled
        if enabled and not self.tray.start():
            self.var_close_tray.set(False)
            self._settings["close_to_tray"] = False
            messagebox.showerror(
                tr("看门狗", "Watchdog"),
                tr("托盘图标启动失败（需要 pystray 和 Pillow）。",
                   "Failed to start the tray icon (pystray and Pillow required)."))
        elif not enabled:
            self.tray.stop()
        self._save_config()

    def _on_autostart_toggle(self):
        enabled = bool(self.var_autostart.get())
        ok, err = set_autostart(enabled)
        if not ok:
            self.var_autostart.set(not enabled)
            messagebox.showerror(
                tr("看门狗", "Watchdog"),
                tr(f"设置开机自启失败：{err}", f"Failed to set autostart: {err}"))
        else:
            self.log("", tr("系统", "system"),
                     tr(f"[设置] 开机自启已{'开启' if enabled else '关闭'}",
                        f"[Settings] autostart {'enabled' if enabled else 'disabled'}"), "ok")
        self._settings["autostart"] = bool(self.var_autostart.get())
        self._save_config()

    def _sync_autostart_on_start(self):
        """配置里开着自启就补齐启动项（用户手动删掉后也能自愈）。"""
        if not self._settings.get("autostart"):
            return
        ok, err = set_autostart(True)
        if not ok:
            self.log("", tr("系统", "system"),
                     tr(f"[警告] 开机自启同步失败：{err}",
                        f"[Warning] failed to sync autostart: {err}"), "warn")

    def _open_logs(self):
        os.makedirs(LOG_DIR, exist_ok=True)
        try:
            open_path(LOG_DIR)
        except OSError as e:
            self.log("", tr("界面", "ui"), str(e), "error")

    def _clear_log(self):
        self.log_buf = []
        self._render_log(scroll=False)

    def _copy_log(self):
        try:
            content = self.txt.get("1.0", "end-1c")
            self.clipboard_clear()
            self.clipboard_append(content)
            n = content.count(chr(10)) + 1 if content else 0
            self.log("", tr("界面", "ui"),
                     tr(f"已复制 {n} 行日志到剪贴板", f"Copied {n} log lines to clipboard"), "ok")
        except tk.TclError:
            pass

    # ---- 定时刷新 ----
    def _tick(self):
        self._sync_rows()
        running = sum(1 for it in self.monitors.values()
                      if it["worker"] and it["worker"].is_alive())
        if running:
            self.badge.config(text=tr(f"● {running} 个运行中", f"● {running} running"), bg=C["green"])
        else:
            self.badge.config(text=tr("● 空闲", "● idle"), bg="#9aa4b2")
        self._update_stats()
        self._update_actions()
        self.after(500, self._tick)

    def _update_stats(self):
        n = len(self.monitors)
        running = sum(1 for it in self.monitors.values()
                      if it["worker"] and it["worker"].is_alive())
        polls = sum(it["wd"].stats["polls"] for it in self.monitors.values() if it["wd"])
        resumes = sum(it["wd"].stats["resumes"] for it in self.monitors.values() if it["wd"])
        rates = sum(it["wd"].stats["rate_hits"] for it in self.monitors.values() if it["wd"])
        self.lbl_count.config(text=tr(f"{n} 个 · {running} 运行中", f"{n} total · {running} running"))
        self.lbl_stats.config(text=tr(f"监控 {n} 个 · 运行 {running} 个 · 本会话巡检 {polls} · "
                                      f"续跑 {resumes} · 错误命中 {rates}",
                                      f"{n} monitors · {running} running · polls {polls} · "
                                      f"resumes {resumes} · error hits {rates}"))

    # ---- 日志 ----
    def log(self, mid, name, msg, level="info"):
        ts = datetime.datetime.now().strftime("%m-%d %H:%M:%S")
        if msg.startswith(("[系统]", "[启动]", "[执行]", "[System]", "[Start]", "[Exec]")):
            level = "sys"
        elif msg.startswith("↳"):
            level = "detail"          # 补充说明，颜色更浅，避免抢主行
        line = f"[{ts}] [{name}] {msg}" if name else f"[{ts}] {msg}"
        with self.log_lock:
            self.log_q.append((line, level, mid))
        if self._should_toast(msg, level):
            ok = msg.startswith("<<<") and ("成功" in msg or "完成" in msg
                                            or "succeeded" in msg or "finished" in msg)
            self.toast_q.append((name or tr("看门狗", "Watchdog"), msg,
                                 "error" if level == "error" else ("ok" if ok else "warn")))

    @staticmethod
    def _should_toast(msg, level):
        if level == "error":
            return True
        if msg.startswith(("[放弃]", "[认证错误]", "[异常]", "[Give up]", "[Auth error]", "[Crash]")):
            return True
        if msg.startswith("<<<") and ("成功" in msg or "完成" in msg
                                      or "succeeded" in msg or "finished" in msg):
            return True
        return False

    def _file_log_batch(self, items):
        """日志落盘：按批一次 open/append，别每行开关一次文件"""
        if not items:
            return
        try:
            os.makedirs(LOG_DIR, exist_ok=True)
            name = datetime.datetime.now().strftime("watchdog-%Y%m%d.log")
            with open(os.path.join(LOG_DIR, name), "a", encoding="utf-8") as fh:
                for line, _level, _mid in items:
                    fh.write(line + "\n")
            self._log_write_failed = False
        except OSError as e:
            # v4.1：日志写不进去要提示一次，否则"日志为空"根本无从排查
            if not getattr(self, "_log_write_failed", False):
                self._log_write_failed = True
                try:
                    self.log("", tr("日志", "log"),
                             tr(f"[错误] 日志写入失败（{LOG_DIR}）：{e}",
                                f"[Error] failed to write log ({LOG_DIR}): {e}"), "error")
                except Exception:
                    pass

    def _log_pass(self, item):
        line, level, mid = item
        if level == "stream" and not self.var_show_raw.get():
            return False
        if self.var_err_only.get() and level not in ("error", "warn"):
            return False
        if self._filter_mid and mid != self._filter_mid:
            return False
        kw = self.v_search.get().strip().lower()
        if kw and kw not in line.lower():
            return False
        return True

    def _schedule_render(self):
        if self._render_job:
            try:
                self.after_cancel(self._render_job)
            except tk.TclError:
                pass
        self._render_job = self.after(260, self._render_log)

    def _update_placeholder(self):
        if not hasattr(self, "log_ph"):
            return
        try:
            empty = self.txt.index("end-1c") == "1.0"
        except tk.TclError:
            return
        if empty:
            self.log_ph.place(x=self.px(14), y=self.px(12))
        else:
            self.log_ph.place_forget()

    def _render_log(self, scroll=True):
        self._render_job = None
        try:
            lines = [ln for ln in self.log_buf if self._log_pass(ln)]
            self.txt.config(state="normal")
            self.txt.delete("1.0", "end")
            for line, level, _mid in lines[-self.LOG_MAX:]:
                self.txt.insert("end", line + "\n", level)
            self.txt.config(state="disabled")
            if scroll and self.var_autoscroll.get():
                self.txt.see("end")
            self._update_placeholder()
        except tk.TclError:
            pass

    def _pump_log(self):
        with self.log_lock:
            items, self.log_q = self.log_q[:], []
        if items:
            self._file_log_batch(items)
            self.log_buf.extend(items)
            if len(self.log_buf) > self.LOG_MAX:
                self.log_buf = self.log_buf[-self.LOG_MAX:]
            shown = [it for it in items if self._log_pass(it)]
            if shown:
                try:
                    self.txt.config(state="normal")
                    for line, level, _mid in shown:
                        self.txt.insert("end", line + "\n", level)
                    total = int(self.txt.index("end-1c").split(".")[0])
                    if total > self.LOG_MAX + 1200:
                        self.txt.config(state="disabled")
                        self._render_log()
                    else:
                        self.txt.config(state="disabled")
                        if self.var_autoscroll.get():
                            self.txt.see("end")
                    self._update_placeholder()
                except tk.TclError:
                    pass
        while self.toast_q:
            name, msg, lvl = self.toast_q.pop(0)
            if self.var_notify.get():
                self._toast(name, msg, lvl)
        self.after(200, self._pump_log)

    def _toast(self, title, msg, level="info"):
        try:
            self._toasts = [t for t in self._toasts if t.winfo_exists()]
            while len(self._toasts) >= 3:
                self._toasts.pop(0).destroy()
            t = Toast(self, title, msg[:120], level, index=len(self._toasts))
            self._toasts.append(t)
        except tk.TclError:
            pass


# ---------------- 启动 ----------------

def enable_dpi_awareness():
    if os.name != "nt":
        return
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass
        # 独立 AppUserModelID：任务栏用本程序图标，而不是 pythonw 的图标
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Watchdog.AI.Assistant")
        except Exception:
            pass
    except Exception:
        pass


def load_icon_photo(target):
    """把应用图标渲染成指定像素的 PhotoImage（有 Pillow 用高质量缩放，否则整数抽样）。"""
    target = max(12, int(target))
    if not os.path.exists(ICON_PNG):
        return None
    try:
        import io
        import base64
        from PIL import Image
        im = Image.open(ICON_PNG).convert("RGBA")
        im = im.resize((target, target), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "PNG")
        return tk.PhotoImage(data=base64.b64encode(buf.getvalue()).decode("ascii"))
    except Exception:
        pass
    try:
        ph = tk.PhotoImage(file=ICON_PNG)
        factor = max(1, int(round(ph.width() / float(target))))
        if factor > 1:
            ph = ph.subsample(factor, factor)
        return ph
    except Exception:
        return None


def _instance_endpoint():
    """单实例端点。

    Windows 沿用固定的 loopback 端口。
    macOS / Linux 改用每用户数据目录下的 Unix domain socket——固定 TCP 端口是整机
    命名空间，别的用户跑着本程序、或别的服务占了 47812，都会误判成"已有实例"而拒绝启动。
    """
    if os.name == "nt":
        return ("tcp", ("127.0.0.1", SINGLE_INSTANCE_PORT))
    return ("unix", os.path.join(DATA_DIR, "instance.sock"))


def acquire_single_instance():
    kind, addr = _instance_endpoint()
    if kind == "unix":
        try:
            os.makedirs(DATA_DIR, exist_ok=True)
        except OSError:
            return None
        # 上次异常退出可能留下死 socket：连不上就当它不存在，删掉重绑
        if os.path.exists(addr):
            try:
                probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                probe.settimeout(0.5)
                probe.connect(addr)
                probe.close()
                return None            # 真的有人在监听
            except OSError:
                try:
                    os.unlink(addr)
                except OSError:
                    return None
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            s.bind(addr)
            s.listen(2)
            return s
        except OSError:
            s.close()
            return None
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(addr)
        s.listen(2)
        return s
    except OSError:
        s.close()
        return None


def serve_activation(lock, app):
    """第二实例连上来时，把已有窗口唤到前台。

    v4.1：socket 线程不再直接调 Tk（macOS 上非主线程动 Tk 可能卡死/崩溃），
    只往队列里放一个事件，由主线程的 after 泵取出来再 activate()。
    """
    while True:
        try:
            conn, _ = lock.accept()
        except OSError:
            return
        try:
            data = conn.recv(32)
        except OSError:
            data = b""
        finally:
            try:
                conn.close()
            except OSError:
                pass
        if not data.startswith(b"watchdog-activate"):
            continue        # 不是本程序的握手（端口被别的服务占用时），忽略
        try:
            app._act_q.put("activate")
        except Exception:
            return


def notify_running_instance():
    kind, addr = _instance_endpoint()
    try:
        if kind == "unix":
            c = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            c.settimeout(1.0)
            c.connect(addr)
        else:
            c = socket.create_connection(addr, timeout=1.0)
        c.sendall(b"watchdog-activate")
        c.close()
        return True
    except OSError:
        return False


def selftest():
    # v4.3 静态自检：托盘依赖齐全、自启命令指向本程序（不写系统启动项）
    assert tray_available(), "pystray / Pillow missing"
    argv = _autostart_argv()
    assert argv and os.path.basename(argv[-1]) == "watchdog_app.pyw", argv
    app = App()
    app.log("", tr("自检", "selftest"), tr("UI 构建成功（中文）", "UI built OK (Chinese)"), "ok")
    dlg = MonitorDialog(app, default_monitor(proj_dir=APP_DIR), lambda _c: None, is_new=True)
    phr = PhraseDialog(app)
    disc = SessionDiscoveryDialog(app)
    app.after(500, dlg.destroy)
    app.after(500, phr.destroy)
    app.after(500, disc._on_close)
    # 双语重建链路：切英文 → 记英文日志 → 切回中文
    app.after(700, app._switch_lang)
    app.after(900, lambda: app.log("", "selftest", "UI rebuilt in English", "ok"))
    app.after(1100, app._switch_lang)
    app.after(1300, lambda: app.log("", "自检", "已切回中文界面", "ok"))
    app.after(1600, lambda: (app.tray.stop(), app.destroy()))
    app.mainloop()
    print("SELFTEST OK")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        enable_dpi_awareness()
        selftest()
        sys.exit(0)
    enable_dpi_awareness()
    load_prefs()          # 单实例提示框也要按已存语言显示
    lock = acquire_single_instance()
    if lock is None:
        notify_running_instance()
        root = tk.Tk()
        root.withdraw()
        messagebox.showinfo(tr("看门狗", "Watchdog"),
                            tr("程序已在运行中（单实例模式）。已尝试唤出已有窗口；"
                               "若未出现，请在任务栏查找，或结束旧的看门狗进程后再启动。",
                               "Already running (single instance). The existing window was raised; "
                               "if it didn't appear, find it in the taskbar, or kill the old "
                               "watchdog process and start again."))
        sys.exit(1)
    app = App()
    threading.Thread(target=serve_activation, args=(lock, app), daemon=True).start()
    app.mainloop()
