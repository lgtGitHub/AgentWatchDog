# AgentWatchDog

**English** · [简体中文](README.zh-CN.md)

[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.8%2B-blue.svg)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey.svg)](#requirements)
[![Dependencies](https://img.shields.io/badge/dependencies-optional-blue.svg)](#requirements)
[![Single file](https://img.shields.io/badge/source-single%20file-orange.svg)](watchdog_app.pyw)

> **Your coding agent dies at 3 AM. AgentWatchDog types "continue" for you.**
>
> A desktop watchdog for **Claude Code** and **Codex CLI**: it notices when a long run dies on a
> **429 rate limit** or an **API error**, backs off, then resumes **the same session** — so the
> refactor you started at midnight is actually finished when you wake up.

*A real run: hit 429, resumed 3/30, made progress, got limited again, scheduled retry 4/30 for 8 minutes later.*

![Run log](docs/screenshot-run-en.png)

---

## The problem

You kick off a big refactor at midnight and go to sleep.

```
02:47  claude -p "finish everything in TODO.md"
02:47  … 400 files edited …
03:12  API Error: 429 {"type":"rate_limit_error"}
03:12  process exited
```

Nothing runs for the next six hours. You find out at 9 AM. The fix — typing `continue` — takes
one second, and you weren't there to type it.

AgentWatchDog sits next to the CLI and does four things: **watch**, **detect**, **wait**, **resume**.
If the failure is authentication (`401`), it stops instead of burning your quota on a loop that
can never succeed.

```mermaid
flowchart LR
    A[Start task] --> B[CLI runs]
    B --> C{Read output /<br/>session tail}
    C -->|healthy| B
    C -->|429 · API error ·<br/>your custom regex| D[Back off<br/>60s → 120s → 240s …]
    D --> E["--resume SESSION_ID<br/>+ 'continue'"]
    E --> B
    C -->|401 / auth error| F[Stop —<br/>retrying can't help]
```

## Requirements

- **Windows 10 / 11**, **macOS**, or **Linux**
  - Windows uses `taskkill` for process trees; macOS/Linux use process groups (`killpg`) — see [Limitations](#limitations)
- **Python 3.8+** with tkinter (included in the official Windows installer;
  on macOS `brew install python-tk`, on Debian/Ubuntu `sudo apt install python3-tk`)
- **Claude Code** and/or **Codex CLI**, installed globally:

```bash
npm install -g @anthropic-ai/claude-code   # provides `claude`
npm install -g @openai/codex               # provides `codex`
```

No virtualenv, no `node_modules` for this tool. The core is one `.pyw` file built on the Python
standard library. For the system-tray icon (v4.3+), optionally install two small packages:

```bash
pip install -r requirements.txt    # pystray + Pillow; without them the app still runs, tray option is greyed out
```

## Quick start

```bat
git clone https://github.com/lgtGitHub/AgentWatchDog.git
cd AgentWatchDog
pythonw watchdog_app.pyw
```

1. Click **Add**, pick a project folder and an engine.
2. Paste the task into **Task** (managed mode) — e.g. *"keep working through TODO.md until everything is done, don't stop"*.
3. Click **Start**. Close the window if you like — it minimizes to the system tray and the run continues.
4. The UI starts in Chinese. Click **EN** in the toolbar to switch to English (the button reads **中文** in English mode). Running monitors are unaffected; new log lines follow the new language.

## Tray & autostart (v4.3+)

- **Close = minimize to tray** (on by default): the window hides, monitors keep running. Click the tray
  icon to bring the window back; right-click for **Show window / Open logs / Quit**. Quitting from the
  tray runs the full shutdown (stop monitors, flush logs).
- **Start at boot** (off by default): the status-bar checkbox takes effect immediately — Windows writes
  an HKCU `Run` entry, macOS a `LaunchAgent` plist, Linux an XDG `.desktop` file. No admin rights needed.
- Both settings persist in `config.json` (`close_to_tray`, `autostart`). Tray needs `pystray` + `Pillow`;
  if they are missing the checkbox is disabled and nothing else changes.

`config.json` is generated on first launch (git-ignored). On Windows it lives next to
`watchdog_app.pyw`; on macOS it goes to `~/Library/Application Support/Watchdog/config.json` and logs
to `~/Library/Logs/Watchdog/` (Linux: `$XDG_DATA_HOME/Watchdog/`), because the app directory may be a
read-only bundle — an existing `config.json` next to the script is migrated on first launch.
Use `python watchdog_app.pyw` instead of `pythonw` if you want to see tracebacks.

## Two modes

### Managed — the watchdog owns the process

It spawns the CLI itself (`claude -p` / `codex exec`), pipes the task through stdin, streams output
line by line, and resumes with `--resume` when a retryable error shows up.

Best for: unattended batch jobs, overnight refactors, anything you schedule and walk away from.

### Watch — you drive, it stands by *(Claude only)*

You run Claude Code yourself in a terminal. The watchdog polls your session JSONL and takes over only
if the session has been dead long enough that the CLI has clearly given up.

Best for: interactive work where you *might* step away — it covers for you without hijacking a
session you're actively typing into.

| | Managed | Watch |
|---|---|---|
| Who starts the CLI | Watchdog | You |
| Engines | `claude`, `codex` | `claude` |
| Resumes after | any retryable error | dead session (last record is `api_error`) |
| Risk of double-writing a session | none | guarded by the quiet-period threshold |

![Monitor dialog](docs/screenshot-dialog-en.png)

![Main window: one row per task, start/stop independently](docs/screenshot-main-en.png)

One toolbar click switches the whole UI — window title, buttons, column headers, log lines, error
explanations — between English and Chinese, live:

![Chinese UI — same window, one click away](docs/screenshot-main.png)

## Session discovery

**Sessions** in the toolbar scans every project under `~/.claude/projects` — all session files,
not just the monitored ones. Each row shows the real project path (recovered from the session's
own `cwd`), a **brief** (the session's first user prompt), the session id, its last write time,
and its token usage split four ways: **input** and **output**, with input further split into
**cache hits** (tokens served from the cache) and **misses** (fresh input + cache writes). Figures
sum every assistant message's `usage`, in units of 10k with one decimal. The scan runs in a
background thread, so the window never freezes; click a column header to sort. Double-click a row
(or **To monitor**) to turn that session into a watch-mode monitor with the session pinned.

![Session discovery](docs/screenshot-sessions-en.png)

## Configuration

Every field maps 1:1 to the dialog. See [`config.example.json`](config.example.json).

| Field | Meaning | Default | Range |
|---|---|---|---|
| `engine` | CLI to drive | `claude` | `claude` / `codex` |
| `mode` | Operating mode | `managed` | `managed` / `watch` |
| `proj_dir` | Working directory for the CLI | empty | — |
| `task` | Task text, passed via stdin (managed) | empty | — |
| `session_id` | Pin to one session; empty = newest | empty | — |
| `interval` | Poll interval (seconds) | 60 | 10–3600 |
| `max_retry` | Max resumes per trigger | 30 | 1–200 |
| `cooldown` | Cooldown for the same stuck state (seconds) | 300 | 30–3600 |
| `stale` | Fallback quiet period before takeover (seconds), used only when the CLI's retry state can't be read; 0 = immediate | 120 | 0–3600 |
| `backoff` | First wait before resuming (seconds) | 60 | 10–3600 |
| `backoff_max` | Ceiling for the doubling wait | 300 | ≤ 7200 |
| `skip_perm` | Skip the CLI's permission prompts | `true` | see warning |
| `err_patterns` | Extra case-insensitive regexes that also trigger a resume | `[]` | valid regex |

Global: `auto_restore` (restore last run on launch, default off), `notify` (desktop toasts, default on),
`lang` (UI language, `zh` / `en`, default `zh`), `resume_zh` / `resume_en` (the phrase sent to the CLI
on each resume — one per language, applied by the current UI language, default `继续` / `"continue"`,
empty restores the default). Editable from the **Resume phrase** button inside the add/edit
monitor dialog. The six numeric prefill values above are globally customizable from the **Defaults**
button in the same dialog; they are stored under `defaults` in `config.json` and apply only to
monitors created afterwards (existing monitors keep their own values).

> [!WARNING]
> `skip_perm` maps to `claude --dangerously-skip-permissions` /
> `codex --dangerously-bypass-approvals-and-sandbox`. Unattended, that means the agent can run **any
> command without asking**. Use it only on projects you'd let a stranger with commit access touch.
> Turn it off and the run may stall forever on a permission prompt — that's the trade.

## How it works

The interesting part isn't "send continue on 429". It's not writing your `continue` into the wrong
session while two processes fight over the same file. Three mechanisms do that:

**1. Session pinning.** A resume always targets `--resume <session-id>` resolved at the moment of
failure, never `--continue`. `--continue` means "newest session in this directory" — and during a
backoff that can last 30 minutes, "newest" may well be a session you opened yourself in another tab.
The watchdog pins the id and resumes exactly that conversation.

**2. Reading the CLI's own retry state** (v4.0, hardened in v4.1). A session whose last line is
`api_error` is not necessarily dead — the CLI retries internally, and the file sits unchanged the
whole time. Taking over too early means two processes writing one session. Instead of guessing from
file silence, the watchdog reads what the CLI actually wrote: every `api_error` record carries
`retryAttempt` / `maxRetries` / `retryInMs`. If `attempt < maxRetries` it is still retrying —
hands off until the deadline it asked for (`mtime + retryInMs + 2s`). Only when retries are
exhausted *and* the give-up message appears does it take over immediately. The `stale` quiet period
remains as a fallback for older CLIs that don't write these fields.

v4.1 turned this into a **single deadline** instead of an open-ended hold: a CLI that dies before
writing its give-up message can no longer keep the watchdog from ever taking over (the hold is
capped, and silence past the deadline triggers takeover), `retryInMs` is waited once rather than
twice, and incomplete retry fields (e.g. `retryAttempt` without `maxRetries`) fall back to `stale`
instead of taking over immediately. Stuck detection itself was also fixed: only the **last real
record** decides — a recovered session is no longer misread as stuck because of an older error
further up, and a `<synthetic>` message only counts as an error when it carries
`isApiErrorMessage: true`.

**3. Process-tree kill.** On Windows, npm's `claude.cmd` is a shim: the real tree is
`cmd.exe → node.exe`. Terminating the shim leaves an orphan `node` that keeps writing the session and
keeps the stdin handle open. The watchdog kills with `taskkill /PID <pid> /T /F`.
On macOS/Linux the child is started in its own process group (`start_new_session`) and killed with
`killpg`, for the same reason.

Two more things worth knowing:

- **Progress comes from the session file, not stdout.** `claude -p` prints nothing until it exits, so
  the watchdog tails the JSONL the CLI is writing and translates it into `[progress]` lines (what the
  assistant said, which tool it called). 30-second heartbeat, summary at the end.
- **`[retry]` ≠ `[resume]`.** The CLI retries failed HTTP requests internally — those produce no user
  message. Each watchdog resume is a *new CLI process* and adds exactly one `continue` to the
  transcript. The log labels them differently (`[重发]` = CLI's own retry, `[执行]` = watchdog resumed)
  so you can tell which happened.

> [!NOTE]
> The UI and log output are bilingual — the **EN** / **中文** toolbar button switches everything live
> (title, buttons, columns, log lines, error explanations), and the choice is persisted in
> `config.json`. The phrase the watchdog types on resume is configurable per language (**Resume
> phrase**, default `继续` / `"continue"`). Log tag glossary (Chinese / English): `[执行]`/`[Exec]`
> resume · `[重发]`/`[Retry]` CLI's internal retry · `[进展]`/`[Progress]` progress ·
> `[等待]`/`[Wait]` backoff wait · `[完成]`/`[Done]` run finished · `[限速]`/`[Rate limit]`
> rate-limit hit.

## Stuck detection, precisely

A session counts as stuck when the last *real* record in its tail (last 128 KB of
`~/.claude/projects/<encoded-path>/<uuid>.jsonl`) contains `"subtype":"api_error"` or is a
`<synthetic>` message carrying `isApiErrorMessage: true`. Bookkeeping lines (`last-prompt`,
`cost-state`) are skipped so they can't mask an error underneath — but they also don't *end* the
scan: only the newest real record decides. If that record is a normal reply, the session is healthy
no matter how many errors sit further up the file (fixed in v4.1; earlier versions kept scanning
past a recovered reply and could resume a session that was already working again).

Error classification:

| Output matches | Action |
|---|---|
| `429` / `TooManyRequests` / `tpm` / `rpm` / `rate limit` / `quota` | back off and resume |
| any of your `err_patterns` | back off and resume |
| `401` / `Unauthorized` / `invalid key` | stop — retrying can't fix credentials |
| anything else | log the exit code, end the run |

Backoff doubles from `backoff` up to `backoff_max` (`60 → 120 → 240 → 300 → 300 …`).

## How it differs from the alternatives

| | Monitors agents | Auto-resumes | Codex too | Desktop UI | Custom error rules |
|---|---|---|---|---|---|
| [abtop](https://github.com/graykode/abtop) | ✅ | ❌ | ✅ | TUI | ❌ |
| [autoclaude](https://github.com/henryaj/autoclaude) | ✅ | ✅ | ❌ | ❌ | ❌ |
| [cux](https://github.com/inulute/cux) | ✅ | ✅ (rotates accounts) | ❌ | ❌ | ❌ |
| **AgentWatchDog** | ✅ | ✅ | ✅ | ✅ | ✅ |

Dashboards tell you the run died. This one brings it back.

## Limitations

Stated plainly, because you'll hit them:

- **macOS / Linux support landed in v4.0 and was hardened in v4.1, but is still not verified on
  real hardware.** v4.1 fixed the platform-specific defects found in review: session pinning no
  longer relies on `getctime` (which is inode-change time on Unix and could pin the wrong session),
  GUI launches get a PATH that includes Homebrew / npm / nvm so `claude` / `codex` / `node` are
  actually found, config and logs moved to a writable user-data directory, the single-instance
  guard uses a per-user Unix socket instead of a machine-wide TCP port, and `Cmd+Q` now runs the
  same cleanup as closing the window. Still untested on a Mac — if the app can't find your
  sessions, run `ls ~/.claude/projects` and check the directory name against the encoded project
  path. Session lookup also indexes the `cwd` recorded inside each session file as a fallback.
- **No packaged `.app`, no code signing, no Dock icon.** Run it with `python3 watchdog_app.pyw`;
  the window icon is set, the Finder/Dock one is not.
- **No "user is typing in this session" detection.** The quiet period is a cheap mitigation, not a
  real fix — a proper fix needs process-level ownership.
- **Tray and autostart are optional.** Tray needs `pystray` + `Pillow`; macOS LaunchAgent and Linux
  XDG autostart are implemented but not verified on real hardware (Windows path is tested). Tray
  balloon notifications may be unsupported on some Linux desktops — they fail silently.
- **Stats reset on restart.** No history, no log rotation policy.
- **Tail-only reads** (128 KB per poll, not incremental) — fine for a few monitors, wasteful if you
  watch a dozen.
- **Watch mode is Claude-only** — Codex doesn't expose a readable session file.

## Development

```bat
python -m py_compile watchdog_app.pyw     :: syntax check
python watchdog_app.pyw --selftest        :: build the UI, toggle both languages, auto-exit after ~2s
```

~3,600 lines, four layers: utilities / `Watchdog` (one instance per monitor, daemon thread) /
`MonitorDialog` / `App` (main window). Worker threads hand logs to the tkinter thread through a queue
drained by `after(200ms)` — background threads never touch Tk directly. Single-instance guard binds
`127.0.0.1:47812` on Windows (override with `WATCHDOG_PORT`) and a per-user Unix socket under the
data directory on macOS / Linux. Every user-visible string goes through `tr(中文, English)`;
switching languages writes the choice to disk and rebuilds the UI tree in place (`_rebuild_ui`).

Deeper notes — architecture, the v3.1→v4.3 changelog, and the measured facts that shaped the design —
are in [`docs/IMPLEMENTATION.md`](docs/IMPLEMENTATION.md) (Chinese).

## License

MIT
