<p align="center">
  <img src="docs/figures/hero.svg" alt="Mosaic logo rectangles gliding into a 6-pane terminal grid, an orchestrator layout, and a superMosaic planner with three teams" width="840">
</p>

<h1 align="center">mosaic-term</h1>

<p align="center">
  A tiled terminal grid for Linux that organizes AI coding agents into structured teams with task files, automated checks, and shared notes.
</p>

<p align="center">
  Linux · GTK 3 + VTE · Python 3 · Works with Claude Code, Codex, and Antigravity
</p>

---

## What it is and why

Running several AI coding agents in separate terminal tabs turns into manual copy-pasting, overlapping file edits, and polling to see which tab finished.

`mosaic-term` puts real VTE terminals in a single GTK 3 window and gives every pane a local control CLI (`mosaic`). You can open a plain grid of shells, or launch a structured team layout where agents hand out self-contained Markdown task files, run verification commands before reporting done, share a compact project memory, and optionally work in isolated copies of your repository.

## Quick start

```bash
git clone https://github.com/GianniCassoni/mosaic-term.git
cd mosaic-term
./install.sh
```

The installer places `mosaic-term`, the `mosaic` symlink, and helper scripts in `~/.local/bin/`, and copies default layouts and role prompts into `~/.config/mosaic-term/`.

Launch examples:

```bash
mosaic-term                                 # 2x2 terminal grid in the current folder
mosaic-term 6 ~/project                     # 6 panes (3x2) starting in ~/project
mosaic-term super ~/project                 # planner + 3 teams (superMosaic)
mosaic-term orchestrator claude ~/project   # one orchestrator + 3 executors running Claude Code
```

You can also invoke `mosaic` in place of `mosaic-term`. For team layouts (`orchestrator`, `super`, `blackboard`), add a tool name (`claude`, `codex`, `agy`, or `empty`) before the folder, or pass `--gnome-colors` to start with your GNOME Terminal profile palette.

## The idea (planner → team leads → workers)

<p align="center">
  <img src="docs/figures/teams.svg" alt="Work flows from the user to the planner (hyper), down to three team leads, and from each lead to three workers (EX panes); reports return up the same chain" width="840">
</p>

Each pane runs an independent terminal session; agents do not share hidden chat history. Instead, work flows through three layers:

1. **Planner (`hyper`)**: talks to you, breaks a goal into separate team missions, and coordinates only with the team leads.
2. **Team leads (`lead 1`, `lead 2`, `lead 3`)**: split their mission into independent tasks with clear file boundaries, send them to their executors, answer questions from below, and report back a short summary.
3. **Workers (`ex 1.1`, `ex 1.2`, …)**: small executor panes that carry out one task file at a time in parallel and write a concise `.done.md` report when finished.

Teams can mix Claude Code, Codex, and Antigravity (`agy`) freely from the bottom bar, and you can add or remove executors (up to 12 per team) or teams (up to 4) while the window is running.

When you turn on **OWN COPY** in the bottom bar, each worker runs in its own detached git worktree under `.mosaic/copies/`. Nothing touches your working tree until a lead or you run **ACCEPT** (`mosaic accept`), which applies the work uncommitted and never commits to your branch. Discarded or replaced work is kept under `refs/mosaic/` in git.

## How a task is checked

<p align="center">
  <img src="docs/figures/task.svg" alt="Lifecycle of a task: task file sent to a worker, worker writes a report, check command runs, passing reports go to the lead while failures bounce back to the worker up to two retries" width="840">
</p>

Tasks are plain Markdown files (typically under `.tasks/`), handed out with `mosaic task send` and tracked outside the agents in `.mosaic/tasks/`. Optional header lines in a task file control coordination and verification:

- `Files:` — declares which files or globs the task may modify. Mosaic refuses to send a second active task whose `Files:` overlap, unless chained with `After:` or forced with `--force`.
- `Freeze:` — records SHA-256 hashes of protected files (such as existing tests) before the task starts. If any frozen file changes, Mosaic rejects the task immediately.
- `After:` — holds a task until the named parent task completes, then delivers the parent's `.done.md` report along with the task (and carries over unaccepted work when own copies are enabled).
- `Check:` — a shell command that must exit 0 before the task counts as done (900-second timeout). If the check fails, Mosaic automatically sends the failure output back to the worker up to 2 retries (3 attempts total) without waking the lead or orchestrator.

Because `Check:` runs shell commands proposed by agents, Mosaic requires human approval by default (**strict mode**, shown as `AUTO-ALLOW OFF` in the bottom bar). Each new check opens a prompt with three choices: **Refuse**, **Allow once** (runs once without saving), or **Always allow** (saved per project in `~/.config/mosaic-term/allowed-checks.json`; in this version Mosaic still asks again the next time). The `AUTO-ALLOW` button in the bottom bar shows and removes saved rules. Switching it **ON** runs every check without asking, except those you refused, so use it only in projects you trust.

## Layouts

<p align="center">
  <img src="docs/figures/layouts.svg" alt="Built-in layouts: plain grid, orchestrator with three workers, superMosaic with planner and three teams, Blackboard with a live board and two teams, and Paper with an agent beside a PDF viewer" width="840">
</p>

`mosaic-term` accepts built-in layout names, grid shorthands, or custom layout files:

- **Built-in layouts** (in `~/.config/mosaic-term/layouts/`):
  - `super` — `hyper` on the left, three teams on the right (`lead 1`–`lead 3`, each with three executors `ex N.1`–`ex N.3`).
  - `orchestrator` — one `orchestrator` pane on the left, three executors (`executor 1`–`executor 3`) on the right.
  - `blackboard` — live rendered `board.md` (Markdown and KaTeX math) above `hyper` on the left, two teams on the right, plus a PDF tab.
  - `paper` — a `writing` agent pane on the left and a live `pdf` viewer on the right with a compile bar (`latexmk` and `AUTO` rebuild on save).
- **Grid shorthand**: pass a count `N` (`1` to `36`, e.g., `mosaic-term 6`) or explicit `CxR` (`mosaic-term 3x2`, up to `6x6`). With no arguments, `mosaic-term` opens a `2x2` grid.
- **Custom layouts**: place `.yaml`, `.yml`, or `.json` files in `~/.config/mosaic-term/layouts/` or pass any file path directly (`mosaic-term ./my-layout.yaml`). Layouts describe arbitrary nested `split: columns` / `split: rows` trees with `sizes`, `panes`, `cwd`, `command`, `role`, and `llm`.

## Main `mosaic` commands

Every pane can talk to the running window through `mosaic` (over a per-window Unix socket, or a spool fallback inside sandboxes). A `PANE` can be given by number (`2`) or by name (`"ex 1.1"`, `"executor 1"`).

| Command | Description |
| --- | --- |
| `mosaic status [--json]` | List every pane with its state (`idle`, `WORKING`, `DONE`, or `WAITS FOR THE USER'S APPROVAL`), command, quiet time, and folder. |
| `mosaic send PANE "text" [--no-enter] [--queue]` | Type text into a pane and press Enter. Pass `-` to read from stdin; `--queue` waits until the pane is free. |
| `mosaic read PANE [-n N] [--json]` | Print the last `N` lines of a pane's terminal output (default `40`). |
| `mosaic wait PANE [PANE ...] [--quiet S] [--timeout S]` | Block until the listed panes stay quiet for `S` seconds (defaults: `--quiet 20`, `--timeout 100`). |
| `mosaic task send PANE FILE.md [--force]` | Hand a task file to an agent pane (validating `Files:`, `After:`, and `Freeze:`). |
| `mosaic task wait [FILE.md ...] [--timeout S]` | Wait for open tasks, run approved `Check:` commands, retry failures automatically, and print reports (exits `2` on timeout, default `100`s). |
| `mosaic task list` | Show the current state (`waiting`, `working`, `checking`, `passed`, `reported`, `failed`) of all project tasks. |
| `mosaic ask "question" [--to PANE]` | Ask the agent above you (worker → lead → hyper) and wait for a reply; late answers arrive as messages. |
| `mosaic reply ID "answer"` | Answer an incoming question by its numeric ID. |
| `mosaic changes PANE` | Show changed files and diff for a pane (from its own copy when `OWN COPY` is on, otherwise the git repo). |
| `mosaic accept PANE` | Apply a worker's own-copy changes into the project uncommitted (or recommend them to the user when `ACCEPT: YOU` is set). |
| `mosaic whoami` | Print the current pane's number, name, role, team, and subordinates. |
| `mosaic memory [add "fact" \| patch "old" "new" \| remove "text"]` | Read or update shared project notes in `.mosaic/memory.md` (4000-character cap; `patch` and `remove` are restricted to leads, orchestrators, and the user). |
| `mosaic recall "words"` | Search `.mosaic/memory.md` and past `.tasks/**/*.md` files for lines matching all given words. |
| `mosaic skills` / `mosaic skill NAME` | List or print `SKILL.md` files discovered across `.agents`, `.claude`, `.codex`, `.pi`, and `.hermes` skill directories. |

## Keyboard shortcuts

| Shortcut | Action |
| --- | --- |
| `Ctrl+Shift+D` | Detach current pane into its own window, or reattach it |
| `Ctrl+Shift+Z` | Zoom / unzoom current pane (toggle full window) |
| `Ctrl+Shift+E` | Equalize (reset) pane sizes |
| `Ctrl+Shift+F` | Find in current pane output |
| `Ctrl+Shift+T` | Toggle the task board (in `orchestrator`, `super`, and `blackboard` layouts) |
| `Ctrl+Shift+B` | Compile the paper (when a PDF pane is open, e.g. `paper` layout) |
| `Ctrl+Shift+M` | Open the `⋮` menu |
| `Ctrl+Shift+C` / `Ctrl+Shift+V` | Copy / paste in terminal |
| `Ctrl+Alt+Arrows` | Move focus between panes |
| `Ctrl+=` (or keypad `+`) / `Ctrl+-` / `Ctrl+0` | Increase / decrease / reset terminal font size |
| `F11` | Toggle fullscreen |

Dragging the gaps between panes resizes them; `Ctrl+click` opens URLs and file paths such as `src/main.py:42`.

## Configuration

User configuration lives in `~/.config/mosaic-term/`:

- **Role prompts**: `hyper.md`, `hyper-board.md`, `lead.md`, `orchestrator.md`, and `executor.md`. Team role messages can also be edited directly from `⋮ → Edit role messages`.
- **Layouts**: `layouts/*.yaml` (built-in `super.yaml`, `orchestrator.yaml`, `blackboard.yaml`, `paper.yaml`, plus any custom `.yaml`, `.yml`, or `.json` layouts you add).

## Safety

- **Explicit check approval**: strict mode (`AUTO-ALLOW OFF`) is enabled by default. Every `Check:` command prompts for **Refuse**, **Allow once**, or **Always allow** before running. With `AUTO-ALLOW ON`, every check command written by an agent runs without a prompt.
- **No agent self-approval**: `mosaic send` refuses to type into a Claude Code pane that is waiting for user approval. Codex and Antigravity do not report that state, so for them this rests on the role prompts, which tell agents never to approve prompts.
- **No permission bypasses**: Mosaic never launches agents with broad bypass flags such as `--dangerously-skip-permissions`. Claude panes receive narrowed `--allowedTools` lists per role, and `agy` always starts with `--mode auto`, which approves edits and commands it considers safe. For stricter prompts, use a custom layout with your own `command:`. Role prompts also forbid touching secrets or running destructive operations without explicit user confirmation.
- **Task guardrails**: `Files:` blocks overlapping concurrent tasks on the same paths, `Freeze:` verifies file hashes so protected files cannot be altered to satisfy a check, and `OWN COPY` isolates worker edits in detached git worktrees until accepted.
- **Not a sandbox**: all panes run as your user and share one local control socket. Roles organize cooperating agents; they do not contain a malicious one.
- **Local state stays out of git**: `.gitignore` excludes runtime and machine-specific files (`sessions/`, `allowed-checks.json`, `claude-hooks.json`, `.tasks/`, `.mosaic/`, backups, and `.env`/key files).

## Requirements and known limits

- **Platform**: Linux (Ubuntu/Debian tested), Python 3.
- **Required packages**:
  - GTK 3 and PyGObject (`python3-gi`, `python3-gi-cairo`, `gir1.2-gtk-3.0`)
  - VTE (`gir1.2-vte-2.91`)
  - PyYAML (`python3-yaml`)
  - `git` (for `OWN COPY` worktrees and `mosaic changes` / `mosaic accept`)
- **Optional packages**:
  - `gir1.2-webkit2-4.0` (WebKit2), `pandoc` and `libjs-katex` for rendering `board.md` in the `blackboard` layout
  - `latexmk` and `poppler-utils` (`pdfinfo`, `pdftoppm`) for LaTeX builds and PDF rendering in the `paper` layout
  - `notify-send` (`libnotify-bin`) for desktop notifications when Mosaic is unfocused
  - Any supported AI CLI tools you want to drive (`claude`, `codex`, `agy`)
- **Known limit (`agy` redraw flicker on older VTE)**: VTE versions older than 0.72 / 0.74 (such as VTE 0.68.0 on Ubuntu 22.04) do not support Mode 2026 synchronized output, which can cause redraw flicker or tearing in Antigravity (`agy`). Workarounds: run `agy --hub`, upgrade to a newer VTE release, or run standalone `agy` sessions in a terminal with synchronized output support (such as Kitty, Ghostty, or Alacritty).

## Author & License

Author: Gianni Cassoni — [https://github.com/GianniCassoni](https://github.com/GianniCassoni)

License: [MIT](LICENSE)
