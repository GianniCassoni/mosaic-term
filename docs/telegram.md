# Follow Your Agents from Your Phone (Telegram)

Follow your Mosaic agents from your phone using **your own Telegram bot** — there is no shared Mosaic bot and no Mosaic server.
It is **off by default** and takes about 5 minutes to set up.
This feature is **new** and works only while your computer is on, Mosaic is running, and you have an internet connection.

<p align="center"><img src="figures/telegram.svg" alt="Four steps to follow your agents from your phone: make a bot with @BotFather, paste its token into Mosaic, send Mosaic's code to your bot, then watch a pane whose paper plane is lit" width="840"></p>

Do step 1 in Telegram on your computer, then you can copy the token. After step 3, Mosaic asks "Is this you?": click **CONNECT**.

## What to know first

- **Not end-to-end encrypted:** Telegram bots use standard cloud chats, not Secret Chats ([Telegram encryption docs](https://core.telegram.org/api/end-to-end)). Messages and screenshots pass through Telegram's servers.
- **Never expose secrets:** Watched pane screenshots show everything visible in that terminal. Never watch a pane displaying secrets or passwords, and never send passwords to the bot (agents can write the questions you see there).
- **Local token file:** Your token is stored in `~/.config/mosaic-term/telegram.json` (mode `0600`). Other OS users cannot read it, **but any program or agent running under your user account can**. Anyone with the token can read bot traffic and spoof messages; Mosaic checks message integrity on every tap or reply and rejects altered ones.
- **If you lose your phone:** Anyone who unlocks your phone or Telegram can view recent messages/pictures, answer open questions, or tap **Allow once** (valid up to 15 min). Immediately open Mosaic (`⋮` → **Telegram…** → **DISCONNECT**), send `/revoke` to `@BotFather` from another device, and terminate that device's Telegram session.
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
5. **After every restart of Mosaic**, nothing is sent or received until you click **CONNECT** on the banner:
   `"Telegram: not connected. Connect as NAME (account id N)?"`
   Check that the account ID stays the same every time.

## Watch a pane

- Click the **paper plane** icon in a pane's title bar to allow screenshots of that pane.
- Watching is **off by default** for every pane, and turns off again after a restart, on stop/disconnect, or when a new agent starts in that pane.
- Sending `/watch` (or tapping a **Picture of …** button on an alert) sends a screenshot only for watched panes; each picture has a **Refresh** button (at most once every 3 seconds).
- Pictures are **automatically deleted** from the chat after **1 hour**, when you stop watching the pane, on **STOP HERE** / **DISCONNECT**, and when closing Mosaic. After a crash or while offline, delete remaining pictures manually in Telegram.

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
- **Bot commands:** `/status` lists all panes and their states; `/watch` requests a screenshot of a watched pane. Any other message returns a short reminder. You cannot type into an agent, start tasks, or approve an agent's own permission prompts from Telegram.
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
