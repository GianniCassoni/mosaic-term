<p align="center"><img src="docs/figures/hero.svg" alt="Mosaic logo rectangles gliding into a 6-pane terminal grid, an orchestrator layout, and a superMosaic planner with three teams" width="840"></p>

<h1 align="center">mosaic-term</h1>

<p align="center">A tiled terminal grid for Linux that organizes AI coding agents into structured teams with task files, automated checks, and shared notes.</p>

<p align="center">Linux · macOS and Windows (WSL) experimental · GTK 3 + VTE · Python 3 · Works with Claude Code, Codex, and Antigravity</p>

---

## What it is and why

Running several AI coding agents in separate terminal tabs turns into manual copy-pasting, overlapping file edits, and polling to see which tab finished. `mosaic-term` puts real VTE terminals in a single GTK 3 window and gives every pane a local control CLI (`mosaic`). You can open a plain grid of shells, or launch a team layout where agents hand out Markdown task files, run verification checks before reporting done, share compact project notes, and optionally work in isolated git worktrees.

## Two ways to work

### Orchestrator — one planner, a few workers

<p align="center"><img src="docs/figures/orchestrator.svg" alt="Orchestrator layout: one orchestrator pane on the left sending Markdown tasks to executor panes stacked on the right, with + and - controls in the title bar" width="840"></p>

```bash
mosaic-term orchestrator ~/project
```

One `orchestrator` pane talks to you, splits the job into self-contained task files, and dispatches them to executor panes stacked on the right (three by default). Click `+` in the orchestrator's title bar to add a worker while the others keep running, or `−` to remove one (keeping at least 1, up to 12). Each new worker starts with the same tool as the last executor, or the orchestrator's tool if none exist.

### superMosaic — one planner, up to four teams

<p align="center"><img src="docs/figures/super.svg" alt="superMosaic layout: one hyper planner on the left coordinating team leads, each managing its own stack of executor panes on the right" width="840"></p>

```bash
mosaic-term super ~/project
```

One top-level planner (`hyper`) breaks a larger goal into separate team missions and talks only to the team leads, while each lead manages its own workers and reports back a short summary. It starts with three teams of three workers and scales while running up to 4 teams and 12 workers per team.

**Which one?**

| Mode | When to choose it |
| --- | --- |
| **Orchestrator** | Start here for most work — one handoff less and fewer agents to coordinate. |
| **superMosaic** | Use when the work splits into separate parts that do not touch the same files, or when a second team should check the first. |

More agents usually use more tokens, so only add teams or workers when the work genuinely splits into independent tracks.

## Quick start

```bash
git clone https://github.com/GianniCassoni/mosaic-term.git
cd mosaic-term
./install.sh
```

The installer places `mosaic-term`, the `mosaic` symlink, and helper scripts in `~/.local/bin/`, and copies default layouts and role prompts into `~/.config/mosaic-term/`.

Launch examples:

```bash
mosaic-term orchestrator claude ~/project   # Orchestrator: 1 orchestrator + 3 workers running Claude Code
mosaic-term super ~/project                 # superMosaic: planner + 3 teams
mosaic-term                                 # 2x2 terminal grid in the current folder
mosaic-term 6 ~/project                     # 6 panes (3x2) starting in ~/project
```

You can also invoke `mosaic` in place of `mosaic-term`. For team layouts (`orchestrator`, `super`, `blackboard`), add a tool name (`claude`, `codex`, `agy`, or `empty`) before the folder, or pass `--gnome-colors` to start with your GNOME Terminal profile palette.

## How teams coordinate

<p align="center"><img src="docs/figures/teams.svg" alt="Work flows from the user to the planner (hyper), down to three team leads, and from each lead to three workers (EX panes); reports return up the same chain" width="840"></p>

Each pane runs an independent terminal session with no shared hidden chat history. Work moves down as Markdown task files with clear file boundaries, and concise `.done.md` reports return up the chain. Teams can mix Claude Code, Codex, and Antigravity (`agy`) freely from the bottom bar.

When you turn on **OWN COPY** in the bottom bar, each worker runs in its own detached git worktree under `.mosaic/copies/`. Nothing touches your working tree until a lead or you run **ACCEPT** (`mosaic accept`), which applies the work uncommitted and never commits to your branch. Discarded or replaced work is kept under `refs/mosaic/` in git.

## How a task is checked

<p align="center"><img src="docs/figures/task.svg" alt="Lifecycle of a task: task file sent to a worker, worker writes a report, check command runs, passing reports go to the lead while failures bounce back to the worker up to two retries" width="840"></p>

Tasks are plain Markdown files (typically under `.tasks/`), sent with `mosaic task send` and tracked outside the agents in `.mosaic/tasks/`. Optional header lines control coordination and verification:

- `Files:` — declares which files or globs the task may modify. Mosaic refuses to send a second active task whose `Files:` overlap, unless chained with `After:` or forced with `--force`.
- `Freeze:` — records SHA-256 hashes of protected files (such as existing tests) before the task starts. If any frozen file has changed when the worker reports, Mosaic rejects the task without running the check.
- `After:` — holds a task until the named parent task completes, then delivers the parent's `.done.md` report along with the task (carrying over unaccepted work when own copies are enabled).
- `Check:` — a shell command that must exit 0 before the task counts as done (900-second timeout). Failures bounce back to the worker up to 2 retries (3 attempts total) without waking the lead or orchestrator.
- `Budget:` — for example `200k`: a limit on the task's new tokens over all attempts. Mosaic tells you at 80 % and, once it is used up, does not send a failed check back again. It never stops a running agent.

`mosaic task costs` shows, for each tool and model, how many tasks passed, how many at the first try, and the tokens per passed task, failed attempts included. Tokens are new input plus output, without cached re-reads, and not money. Claude Code, Codex and Antigravity are counted; when a session cannot be read, the task is marked as not counted. Work of Antigravity's subagents is not included.

Because `Check:` runs shell commands proposed by agents, Mosaic requires approval by default (**strict mode**, shown as `AUTO-ALLOW OFF` in the bottom bar). Each new check offers **Refuse**, **Allow once** (runs once without saving), or **Always allow**. In strict mode, **Always allow** saves the exact `(project, command)` pair in `~/.config/mosaic-term/allowed-checks.json` so that exact command runs without asking again in that project, while every other command still asks; refusing a check in the current session overrides a saved rule. The `AUTO-ALLOW` button shows and removes saved rules, and switching it **ON** runs every check without asking (except those you refused), so use it only in projects you trust.

## Invariants as checks

A rule such as "energy is conserved" can be a check: write it as a command that exits non-zero when the rule is broken, name it in `Check:`, and protect its files with `Freeze:`. Mosaic then tests the rule after every attempt, whatever the agent says in its report.

A small example: a harmonic oscillator whose energy may drift by at most 0.01 %. The code, `oscillator.py`:

```python
def step(x, v, dt):
    """One step of x'' = -x (velocity Verlet)."""
    v -= 0.5 * dt * x
    x += dt * v
    v -= 0.5 * dt * x
    return x, v
```

The rule, `check_energy.py`:

```python
import math
import sys

from oscillator import step

dt, steps = 0.01, 10_000
x, v = 1.0, 0.0
start = 0.5 * (x * x + v * v)
for n in range(1, steps + 1):
    x, v = step(x, v, dt)
    drift = abs(0.5 * (x * x + v * v) - start) / start
    if not drift < 1e-4:                          # "not <" also catches NaN
        sys.exit(f"energy is not conserved: drift {drift:.1e} at step {n}")
if not abs(x - math.cos(dt * steps)) < 1e-2:      # a step that does nothing conserves energy too
    sys.exit(f"wrong position: {x:.4f}")
print(f"ok: energy drift {drift:.1e} after {steps} steps")
```

The task file:

```markdown
# Task: make the oscillator faster

Speed up `step` in `oscillator.py`. The energy must stay conserved.

Files: oscillator.py
Freeze: check_energy.py
Check: python3 check_energy.py
```

If the worker replaces the scheme with explicit Euler, the check ends with `energy is not conserved: drift 2.0e-04 at step 2`, and the worker gets that message back (up to 2 retries). If it loosens the limit in `check_energy.py` instead, Mosaic rejects the task without running the check.

- Test more than the invariant: a step that does nothing conserves energy perfectly, so the example also compares the position with the exact solution.
- Freeze everything the check relies on: the script, reference data, settings. Not the code the task is about.
- Choose the limit from the known error of the method, not from what the present code happens to give.
- A passed check shows only what it tests. Still read the changes.

## Memory, failures and handoffs

Three kinds of plain Markdown files keep what a new agent needs to know. The `NOTES` row in the task board (`Ctrl+Shift+T`) shows how many there are. A click opens the file in Mosaic's own viewer; with several handoffs you get a list first, newest on top.

- **Memory** (`.mosaic/memory.md`): lasting facts about the project.
- **Failures** (`.mosaic/failures.md`): what was tried and why it did not work, so that the next agent does not repeat it:

  ```bash
  mosaic failures add "tried explicit Euler, dt=0.01 | energy grows without limit | python3 check_energy.py"
  ```

  An entry is a finding with its conditions, not a ban: retry when the conditions have changed. The same finding is not added twice; other numbers or other words make it a new one. After a task has failed its last attempt, Mosaic prints the command with the path of the report, ready to complete. It never writes an entry by itself, because a failed check alone does not say why.
- **Handoffs** (`.tasks/handoff-*.md`): `mosaic handoff PANE "next goal"` drafts a task file for whoever continues the work of a pane: its last three tasks with their results, the changed files, its open questions, and notes that match the goal or the changed files. Whatever is shortened names its source. No model is called, so it costs no tokens. Fill in **Decisions** and **Risks**, which Mosaic cannot know, then send it with `mosaic task send`. Text from reports is quoted and marked as information, so it cannot become a `Check:` or another field of the task. Mosaic does not open files whose names look like secrets (`.env`, `*.key`, `*token*` and similar).

## When an agent repeats itself

If an agent makes the same tool call with the same result 4 times in a row within 10 minutes, or alternates between two such calls for 4 rounds, its pane shows `STUCK?`. The task board and `mosaic status` show it too. With `AUTO-ALLOW OFF` you also get one desktop notification if another window is in front. It is only a hint: Mosaic does not type into the pane, stop it or restart it. Point at the badge to see what repeats; a click hides it until something else happens.

Waiting and polling (`sleep`, `tail -f`, `mosaic task wait` and the like) do not count; when in doubt, Mosaic shows nothing. Claude Code and Codex are watched. **Antigravity is not**: its tool calls are stored together with the conversation text, which Mosaic does not read. An agent that goes round in circles with slightly different calls or results is not noticed either.

## Follow your agents from your phone (Telegram)

**New:** Mosaic can send you a message when a task passes, fails or needs you, and a picture of the panes you choose. If you allow it, you can also write to your agents and exchange files. It is off until you set it up, and you use your own bot: there is no shared bot and no Mosaic server.

<p align="center"><img src="docs/figures/telegram.svg" alt="Four steps to follow your agents from your phone: make a bot with @BotFather, paste its token into Mosaic, send Mosaic's code to your bot, then watch a pane whose paper plane is lit" width="840"></p>

Do step 1 in Telegram on your computer, then you can copy the token. After step 3, Mosaic asks "Is this you?": click **CONNECT**.

- `/status` lists all panes, `/watch` sends a picture of a pane whose paper plane is lit.
- A check that waits for you can be answered with **Allow once** or **Refuse**, and a question from the top agent by replying to it.
- **Write to your agents:** click **CONNECT AND WRITE**. Your text goes to the top agent; `/to` chooses another one. It is typed only when the agent waits at an empty input line. Claude Code and Codex only.
- **Files:** send a photo or a file (up to 20 MB) to an agent; an agent can offer you a file (up to 50 MB), which is sent only when you tap it.
- You can't approve an agent's own permission prompts from the phone.
- After every start of Mosaic, one click connects it again. Writing is off until you choose it.

**Before you use it:** bot chats are not end-to-end encrypted. Programs running under your account, including your agents, can read the saved token. With writing on, whoever holds your unlocked phone or the token may be able to give your agents work. So far it has been tested only against a simulated Telegram server. All details: [docs/telegram.md](docs/telegram.md).

## Layouts

<p align="center"><img src="docs/figures/layouts.svg" alt="Built-in layouts: plain grid, orchestrator with three workers, superMosaic with planner and three teams, Blackboard with a live board and two teams, and Paper with an agent beside a PDF viewer" width="840"></p>

- **Built-in layouts** (`~/.config/mosaic-term/layouts/`): `orchestrator` and `super` (above), `blackboard` (live Markdown + KaTeX `board.md` above `hyper`, two teams, plus a PDF tab), and `paper` (`writing` agent pane beside a live `pdf` viewer with `latexmk` and `AUTO` rebuild on save).
- **Grid shorthand**: pass a count `N` (`1` to `36`, e.g. `mosaic-term 6`) or `CxR` (`mosaic-term 3x2`, up to `6x6`). With no arguments, `mosaic-term` opens a `2x2` grid.
- **Custom layouts**: place `.yaml`, `.yml`, or `.json` files in `~/.config/mosaic-term/layouts/` or pass a file path directly (`mosaic-term ./my-layout.yaml`), using nested `split: columns` / `split: rows` trees with `sizes`, `panes`, `cwd`, `command`, `role`, and `llm`.

## Main `mosaic` commands

Every pane talks to the running window through `mosaic` (over a per-window Unix socket, or a spool fallback inside sandboxes). A `PANE` can be given by number (`2`) or by name (`"ex 1.1"`, `"executor 1"`).

| Command | Description |
| --- | --- |
| `mosaic status [--json]` | List every pane with its state (`idle`, `WORKING`, `DONE`, or `WAITS FOR THE USER'S APPROVAL`), command, quiet time, and folder. A pane that repeats itself is marked `STUCK?`. |
| `mosaic send PANE "text" [--no-enter] [--queue]` | Type text into a pane and press Enter. Pass `-` to read from stdin; `--queue` waits until the pane is free. |
| `mosaic read PANE [-n N] [--json]` | Print the last `N` lines of a pane's terminal output (default `40`). |
| `mosaic wait PANE [PANE ...] [--quiet S] [--timeout S]` | Block until the listed panes stay quiet for `S` seconds (defaults: `--quiet 20`, `--timeout 100`). |
| `mosaic task send PANE FILE.md [--force]` | Hand a task file to an agent pane (validating `Files:`, `After:`, and `Freeze:`). |
| `mosaic task wait [FILE.md ...] [--timeout S]` | Wait for open tasks, run approved `Check:` commands, retry failures automatically, and print reports (exits `2` on timeout, default `100`s). |
| `mosaic task list` | Show the current state (`waiting`, `working`, `checking`, `passed`, `reported`, `failed`), tokens and model of all project tasks. |
| `mosaic task costs` | Compare tokens per finished task for each tool and model. |
| `mosaic ask "question" [--to PANE]` | Ask the agent above you (worker → lead → hyper) and wait for a reply; late answers arrive as messages. |
| `mosaic reply ID "answer"` | Answer an incoming question by its numeric ID. |
| `mosaic changes PANE` | Show changed files and diff for a pane (from its own copy when `OWN COPY` is on, otherwise the git repo). |
| `mosaic accept PANE` | Apply a worker's own-copy changes into the project uncommitted (or recommend them to the user when `ACCEPT: YOU` is set). |
| `mosaic whoami` | Print the current pane's number, name, role, team, and subordinates. |
| `mosaic memory [add "fact" \| patch "old" "new" \| remove "text"]` | Read or update shared project notes in `.mosaic/memory.md` (4000-character cap; `patch` and `remove` are restricted to leads, orchestrators, and the user). |
| `mosaic failures [add "tried X \| why it failed \| evidence" \| patch "old" "new" \| remove "text"]` | List or record approaches that did not work, in `.mosaic/failures.md` (8000-character cap; `patch` and `remove` are restricted to leads, orchestrators, and the user). |
| `mosaic handoff PANE "next goal"` | Draft a task file in `.tasks/` that hands the work of a pane to the next agent. Sends nothing. |
| `mosaic recall "words"` | Search `.mosaic/memory.md`, `.mosaic/failures.md` and past `.tasks/**/*.md` files for lines matching all given words. |
| `mosaic skills` / `mosaic skill NAME` | List or print `SKILL.md` files discovered across `.agents`, `.claude`, `.codex`, `.pi`, and `.hermes` skill directories. |

## Keyboard shortcuts

| Shortcut | Action |
| --- | --- |
| `Ctrl+Shift+D` / `Ctrl+Shift+Z` / `Ctrl+Shift+E` | Detach or reattach pane / zoom or unzoom pane / equalize pane sizes |
| `Ctrl+Shift+F` / `Ctrl+Shift+T` / `Ctrl+Shift+B` | Find in pane / toggle task board / compile paper (with PDF pane open) |
| `Ctrl+Shift+M` / `Ctrl+Shift+C` / `Ctrl+Shift+V` | Open `⋮` menu / copy / paste |
| `Ctrl+Alt+Arrows` / `F11` | Move focus between panes / toggle fullscreen |
| `Ctrl+=` (or keypad `+`) / `Ctrl+-` / `Ctrl+0` | Increase / decrease / reset terminal font size |

Dragging gaps between panes resizes them; `Ctrl+click` opens URLs and file paths such as `src/main.py:42`.

## Configuration

User configuration lives in `~/.config/mosaic-term/`: role prompts (`hyper.md`, `hyper-board.md`, `lead.md`, `orchestrator.md`, `executor.md` — also editable via `⋮ → Edit role messages`) and `layouts/*.yaml` (`super.yaml`, `orchestrator.yaml`, `blackboard.yaml`, `paper.yaml`, plus custom layouts).

## Safety

- **Explicit check approval**: strict mode (`AUTO-ALLOW OFF`) is enabled by default. Every new `Check:` prompts for **Refuse**, **Allow once**, or **Always allow**; **Always allow** saves the exact `(project, command)` pair in `~/.config/mosaic-term/allowed-checks.json` so that exact command runs without asking again in that project, while other commands still ask and refusing a check in the current session overrides a saved rule. With `AUTO-ALLOW ON`, every check command runs without a prompt (except those refused in the current session). It also turns off desktop notifications.
- **No agent self-approval**: `mosaic send` refuses to type into a Claude Code pane waiting for user approval. Codex and Antigravity do not report that state. Before Mosaic types into Claude Code, Codex or Antigravity, it therefore also looks at the screen and waits while a numbered choice is open there. For Antigravity this is known only from its documentation: file approvals and the plan list are recognised, other prompts perhaps not. The role prompts also tell agents never to approve prompts. Messages from your phone are stricter: they are never typed into Antigravity, and into Codex only after it has reported the end of its turn and shows an empty input line.
- **No permission bypasses**: Mosaic never launches agents with broad bypass flags such as `--dangerously-skip-permissions`. Claude panes receive narrowed `--allowedTools` lists per role, and `agy` always starts with `--mode auto`, which approves edits and commands it considers safe (use a custom layout `command:` for stricter prompts). Role prompts also forbid touching secrets or running destructive operations without explicit user confirmation.
- **Task guardrails**: `Files:` blocks overlapping concurrent tasks on the same paths, `Freeze:` checks file hashes so protected files cannot be altered to pass a check, and `OWN COPY` isolates worker edits in detached git worktrees until accepted.
- **Not a sandbox**: all panes run as your user and share one local control socket. Roles organize cooperating agents; they do not contain a malicious one.
- **Local state stays out of git**: `.gitignore` excludes `sessions/`, `allowed-checks.json`, `claude-hooks.json`, `.tasks/`, `.mosaic/`, backups, and `.env`/key files.

## macOS and Windows (experimental)

The tests pass on GitHub's Linux and macOS machines, but nobody has used Mosaic by hand on a Mac or on Windows yet. Reports are welcome.

- **macOS:** `./install-macos.sh` checks for the Homebrew packages (`gtk+3`, `vte3`, `pygobject3`) and PyYAML, tells you what is missing, and installs without overwriting your configuration. `Cmd+C` and `Cmd+V` work in addition to the shortcuts below. The Blackboard's live view is Linux-only.
- **Windows 11:** Mosaic runs inside WSL 2 (Ubuntu). `.\install-windows.ps1` in PowerShell checks WSL, runs the Linux installer inside it and adds a Start menu shortcut. Keep projects in the Linux file system and install your agents inside WSL. The installation inside WSL has not been tested.

## Updating from an older version

- Checks you saved earlier with **Always allow** become active: they run without asking in their project. Look at the list behind the `AUTO-ALLOW` button after the update and remove what you no longer want.
- To go back to an older version in a project without git, close Mosaic and move that project's `.mosaic/tasks` folder aside first.

## Requirements and known limits

- **Platform & required packages**: Linux (tests pass on Ubuntu 22.04 and 24.04), Python 3, GTK 3 / PyGObject (`python3-gi`, `python3-gi-cairo`, `gir1.2-gtk-3.0`), VTE (`gir1.2-vte-2.91`), PyYAML (`python3-yaml`), and `git` (for `OWN COPY` worktrees and `mosaic changes` / `mosaic accept`).
- **Optional packages**: `librsvg2-common` (icons); `gir1.2-webkit2-4.0` (`-4.1` on Ubuntu 24.04), `pandoc`, and `libjs-katex` (`blackboard` layout); `latexmk` and `poppler-utils` (`paper` layout); `notify-send` (`libnotify-bin`) for unfocused desktop notifications; `xdg-open` (`xdg-utils`) for links and folders; and any supported AI CLIs (`claude`, `codex`, `agy`).
- **Known limit (`agy` redraw flicker on older VTE)**: VTE versions older than 0.72 / 0.74 (such as VTE 0.68.0 on Ubuntu 22.04) lack Mode 2026 synchronized output, which can cause redraw flicker or tearing in Antigravity (`agy`). Workarounds: run `agy --hub`, upgrade VTE, or run standalone `agy` in a terminal with synchronized output (such as Kitty, Ghostty, or Alacritty).

## Author & License

Author: Gianni Cassoni — [https://github.com/GianniCassoni](https://github.com/GianniCassoni) · License: [MIT](LICENSE)
