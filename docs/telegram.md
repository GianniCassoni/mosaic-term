# Follow Your Agents from Your Phone (Telegram)

Follow your Mosaic agents from your phone using **your own Telegram bot** — there is no shared Mosaic bot and no Mosaic server.
It is **off by default** and takes about 5 minutes to set up.
This feature is **new**. It has been tested only against a simulated Telegram server, not yet with the real one. On a real Mac, only single functions of writing from the phone were tested, not the typing into an agent's window: those 128 window tests need a virtual display and are skipped there. So on a Mac, try it first with something harmless.
It works only while your computer is on, Mosaic is running, and you have an internet connection.

<p align="center"><img src="figures/telegram.svg" alt="Four steps to follow your agents from your phone: make a bot with @BotFather, paste its token into Mosaic, send Mosaic's code to your bot, then watch a pane whose paper plane is lit" width="840"></p>

Do step 1 in Telegram on your computer, then you can copy the token. After step 3, Mosaic asks "Is this you?": click **CONNECT**.

## What to know first

- **Not end-to-end encrypted:** Telegram bots use standard cloud chats, not Secret Chats ([Telegram encryption docs](https://core.telegram.org/api/end-to-end)). Messages and screenshots pass through Telegram's servers.
- **Never expose secrets:** Watched pane screenshots show everything visible in that terminal. Never watch a pane displaying secrets or passwords, and never send passwords to the bot (agents can write the questions you see there).
- **Local token file:** Your token is stored in `~/.config/mosaic-term/telegram.json` (mode `0600`). Other OS users cannot read it, **but any program or agent running under your user account can**. Anyone with the token can read bot traffic and spoof messages; Mosaic checks message integrity on every tap or reply and rejects altered ones. With the token, a program can read what you send to the bot and send messages in its name. Mosaic checks messages before it acts on a tap or a reply, but don't rely on that alone: if you think somebody has the token, click **DISCONNECT** and send `/revoke` to `@BotFather`.
- **If you lose your phone:** Anyone who unlocks it can see recent messages, pictures and files, answer open questions and tap **Allow once**. With writing on, they can also give your agents work and read the end of their answers. Offered files can be taken even with writing off. Immediately open Mosaic (`⋮` → **Telegram…** → **DISCONNECT**), send `/revoke` to `@BotFather` from another device, and terminate that device's Telegram session.
- **Commands only, not file contents:** Check prompts on your phone show the command string, not the scripts or files it runs. If you are unsure, decide at the computer.

## Create your bot with @BotFather

1. Open Telegram (easiest on the same computer so you can copy and paste).
2. In Mosaic, open the `⋮` menu → **Telegram…** and click **OPEN @BotFather** (or **I HAVE A TOKEN** if you already made a bot dedicated to Mosaic).
3. Send `/newbot` to `@BotFather` ([Telegram Bot Tutorial](https://core.telegram.org/bots/tutorial) · [BotFather features](https://core.telegram.org/bots/features#botfather)).
4. Choose a **display name** (anything you like) and a unique **username ending in `bot`** (if taken, try another).
5. `@BotFather` replies with your HTTP API token (a number, a colon, and a long row of letters). Copy it — pasting `@BotFather`'s whole reply also works.

## Pair Mosaic with your bot

1. Paste the token into Mosaic and click **NEXT**.
2. Open your new bot in Telegram (via the link in `@BotFather`'s reply) and press **Start**.
3. Click **COPY** in Mosaic and send the shown `/start CODE` line to your bot. Each code is valid for **10 minutes** (up to 5 wrong tries; click **NEW CODE** if needed).
4. Mosaic shows who sent the code and asks **"Is this you?"** — check the name and account ID, then click **CONNECT** (or **NO**). Only then is the token saved locally.
5. **After every restart of Mosaic**, nothing is sent or received until you click **CONNECT** or **CONNECT AND WRITE** on the banner:
   `"Telegram: not connected. Connect as NAME (account id N)?"`
   Check that the account ID stays the same every time.

## Watch a pane

- Click the **paper plane** icon in a pane's title bar to allow screenshots of that pane.
- Watching is **off by default** for every pane, and turns off again after a restart, on stop/disconnect, or when a new agent starts in that pane.
- Sending `/watch` (or tapping a **Picture of …** button on an alert) sends a screenshot only for watched panes; each picture has a **Refresh** button (at most once every 3 seconds).
- Pictures are **automatically deleted** from the chat after **1 hour**, when you stop watching the pane, on **STOP HERE** / **DISCONNECT**, and when closing Mosaic. After a crash or while offline, delete remaining pictures manually in Telegram.

## Write to your agents

**Switch it on.** At the computer, click **CONNECT AND WRITE** instead of **CONNECT**, or tick **Let me write to agents from the phone** in `⋮` → **Telegram…**. It is off after every start, after **STOP HERE** and after **DISCONNECT**. Switching it off drops all waiting messages.

**Who gets it**
- Normally the top agent.
- `/to` shows a button for each agent. Your choice ends 30 minutes after you last used it. If the chosen pane is closed or runs another agent, nothing is sent: choose again with `/to`. Your text never goes to another pane instead.
- A reply to a message about one pane goes to that pane. It doesn't change your choice.
- A reply to a question answers the question, also with writing off. If the agent has stopped waiting, Mosaic must type the answer: for Claude Code and Codex it first waits until no choice is open and the screen is at rest. If that agent has ended meanwhile, you read "Nobody waits for this answer any more." For Antigravity, other programs and Codex on macOS it refuses: answer at the computer; the question stays open.

**What the agent sees.** One line: `[from the user's phone] your text [end]`. Line breaks become ` / `. The whole line can have 700 characters for Claude Code and 900 for Codex. A longer text is refused, never cut.

**When it waits.** Mosaic types only when the agent has finished its turn, no permission prompt is open, nothing was typed in that pane for 10 seconds, and the input line is empty. Until then your message waits, at most 15 minutes and at most 5 messages. **CANCEL** takes it back. If time runs out, you read "Dropped after 15 minutes".
- *"There is text in its input line, perhaps only a suggestion"*: Claude Code sometimes shows a grey suggestion there, and Mosaic can't tell it from your own text. When Telegram is set up, Mosaic therefore switches these suggestions off in the Claude panes it starts. Your Claude settings are not changed.

**A message waits because of a choice.** While a numbered choice, such as a permission prompt, stands on an agent's screen, Mosaic types nothing there: no task, no answer, no message. After 3 minutes it tells you once: "EX 2: a message waits, because a choice stands on its screen." Answer the choice at the computer; then the message goes on. **Mosaic recognises only choices with numbers:** a question without them, such as `(y/n)` or a list to move through with the arrow keys, can still be answered by a text that Mosaic types for a task or another agent, so answer such questions soon. A draft of yours that looks like a choice, for example one that begins with `2. ` below a list or quotes such a choice, makes messages wait too: send or delete it. `mosaic send` without `--queue` is refused instead. The title bar's tooltip has the full reason. A message from your phone also needs the exact live screen. If you have scrolled up in a pane with a very long history (over 10000 lines), scroll down. If Mosaic says that it can't read the live screen with this version of the terminal library (VTE), which can happen with VTE 0.72 to 0.75, write at the computer; tasks and messages between agents still arrive. An answer from your phone also waits while the agent's screen doesn't come to rest; then the notice says so. The title bar shows **A MESSAGE WAITS**.

**NOT SENT** in the title bar, without "PHONE": a choice came up just after Mosaic had typed a task. Answer the choice; Mosaic then presses Enter once, if its text still stands there unchanged and you typed nothing after the choice.

**When it is refused** ("Not passed on to …", with the reason)
- **A pane that is too small for the text**: make it larger or write less.
- **Antigravity**: it doesn't tell Mosaic whether a permission prompt is open, and Mosaic can recognise only some of its prompts on the screen.
- **An agent started before this version of Mosaic**: restart it once. If you read "update mosaic-signal", install the new `mosaic-signal` first.
- **An agent that stopped with an error or was interrupted**: look at the computer.
- **Codex on macOS**: you can't write to it from the phone, because Mosaic can't be sure which conversation has finished.
- **A shell or another program**, and texts that start with `/`, `!`, `#`, `@` or `\`: slash commands of agents don't work from the phone.

**Did it arrive?**
- **Sent to …**: the text has left the input line; Claude Code has also confirmed it.
- **Typed for …, but it did not confirm** or **Typed but not sent**: look at the computer before you send it again.
- **PHONE: NOT SENT** in the pane's title bar: your text may still stand in the agent's input line. Click into the pane, then press Enter to send it, or delete it. If a permission prompt is open, answer that first. Until the text is gone, Mosaic types nothing else there: tasks and other messages wait. If the text is gone but tasks still wait, make the pane larger, so that Mosaic can see the empty input line.
- When the agent has finished, you get the end of its last answer, at most 1500 characters. If Mosaic can't find it, you read "Its answer could not be read"; if the pane's paper plane is lit, you get a picture instead. Pictures are only ever sent of panes whose plane is lit. The plane goes off by itself a few seconds after the agent has ended.

**A small gap remains.** Mosaic looks at the pane directly before it presses Enter. If a permission prompt opens in the milliseconds between, Enter could answer it. This is unlikely, but not impossible. If that is too much for you, leave writing off.

## Files

**From the phone to an agent.** Writing must be on. Send a photo or a file (up to 20 MB); the caption is your message. An album counts as one message. Mosaic saves it in `.mosaic/inbox/` of the pane's project and gives the agent the path. The inbox holds up to 200 files and 200 MB. Mosaic never empties it: delete old files yourself. Videos, voice messages and stickers are not accepted.

**From an agent to the phone.** An agent runs `mosaic offer FILE "short text"`. You see the name, the size and the real folder (for example `~/projects/x/docs`), and nothing is sent until you tap **Send it to me**. `/files` lists the newest 20 offers; each is valid for 24 hours.
- **Which project?** The folder in which Mosaic started the pane, or the one you chose with **Open all panes in folder…**. It doesn't change when the agent, or you, type `cd` in the pane. With an own copy, files are offered from the copy, and files from the phone go to the real project.
- **No project:** if Mosaic only knows your home folder, or a folder above it, files are refused in both directions. Open the project's folder first: `⋮` → **Open all panes in folder…**. Folders for keys and passwords, such as `~/.ssh`, are never a project.
- Only files inside the project, up to 50 MB. Hidden files, files whose names look like keys or passwords, and files with the bot's token are refused. This is no guarantee: a secret in an ordinary file is not recognised, so read name and folder first.
- If the file has changed since the offer, it is not sent. If somebody else has changed the message or the `/files` list, nothing is sent and Mosaic warns you.
- A file you received stays in the chat, on Telegram's servers and on your phone until you delete it.

## Messages, commands, and buttons

### Outgoing alerts
- Task **passed**, **failed**, **reported (no check)**, or **over budget**.
- **Top agent finished** (after >60 s of work), agent seems **stuck** (**Claude Code & Codex**), or agent **needs your approval** (**Claude Code only**, decided at the computer).
- Short bursts are combined; the same line repeats at most once every **2 minutes**.

### Check prompts (`Allow once` / `Refuse`)
- **Allow once** permits **one exact command in one real folder**, valid for **15 minutes** (even if unused).
- Only plain ASCII commands and folder paths up to **1500 characters** (without long spaces) can be allowed from the phone; others offer **Refuse** only.
- There is **no "Always allow"** on the phone, at most **3 open Allow buttons** at once, and at most **10 checks + questions per hour** (extras ask you to decide at the computer).
- When **AUTO-ALLOW ON** is active, checks run automatically without asking on the phone.

### Questions (`mosaic ask`)
- Questions addressed to the top agent that remain open after **2 minutes** are sent to Telegram. **Reply** to that message in Telegram (up to 3000 characters) to answer.

### Bot commands and Mosaic dialog buttons
- **Bot commands:** `/status`, `/watch`, `/to`, `/files` and `/help`. Other text goes to an agent if writing is on; otherwise Mosaic tells you how to switch it on. You can't approve an agent's own permission prompts.
- **Mosaic dialog (`⋮` → `Telegram…`):** **STOP HERE** pauses this window (and deletes chat pictures) without deleting your saved token, so another Mosaic window can connect. **DISCONNECT** deletes the saved token locally.

## Disconnecting and revoking your token

1. In Mosaic, open `⋮` → **Telegram…** → **DISCONNECT** to stop polling, delete chat pictures, and remove `~/.config/mosaic-term/telegram.json`.
2. In Telegram, send `/revoke` to `@BotFather` and pick your bot so the old token immediately stops working everywhere ([BotFather commands](https://core.telegram.org/bots/features#botfather)).

## Problems and solutions

- **No internet / Telegram unreachable:** Mosaic shows `"No internet. Check your connection. Mosaic keeps trying."` (or `"Telegram can't be reached…"` if blocked) and retries automatically (backing off up to 60 s). Queued alerts older than 1 hour collapse into a count (`and N more. Send /status…`), and pictures older than 60 s are skipped so you can ask again.
- **Laptop asleep or closed:** Polling pauses while asleep. Mosaic tracks both wall-clock and monotonic time, so **15-minute Allow buttons and 1-hour pictures still expire during sleep**. On wake, Mosaic resumes polling automatically and ignores bot commands older than **10 minutes**.
- **Second Mosaic window (`telegram.lock`):** Telegram allows only one `getUpdates` poller per bot ([Bot API `getUpdates`](https://core.telegram.org/bots/api#getupdates)). If Mosaic says `"Another Mosaic window uses this bot"`, click **STOP HERE** in the other window (or close it) and try again.
- **Another program uses this bot:** Mosaic shows `"Another program uses this bot"` and immediately cancels all open Allow buttons. Stop the other program; if you do not recognize it, send `/revoke` to `@BotFather` and set up again.
- **Webhook already set:** `"This bot sends its messages to a web address (a webhook)…"` — webhooks and `getUpdates` cannot be used together ([Bot API](https://core.telegram.org/bots/api#getupdates)). Create a fresh bot via `@BotFather` just for Mosaic.
- **Invalid token:** `"Telegram does not know this token"` — copy the token again from `@BotFather`, or request a new one with `/token` (or `/revoke`).
- **Tampered message warning:** `"This message was changed by somebody else…"` — all buttons on that check are voided. Decide at the computer, click **DISCONNECT**, and send `/revoke` to `@BotFather`.
- **File permissions / external edit:** If Mosaic warns that the saved setup was changed from outside or can be read by other users, click **DISCONNECT** and set it up again.
- **Updating:** the order in which `mosaic-term` and `mosaic-signal` are installed no longer matters. With an old `mosaic-signal` everything works as before, only writing from the phone is refused. Update it, then restart the agents.
