# Connect Telegram and Slack

**English** | [日本語](../ja/messengers.md) | [한국어](../ko/messengers.md) · [All documents](../../README.md#documentation)

Assign work to TeamCode and get notified from Telegram or Slack. You can connect one or both.

| Step | Who | Time |
| --- | --- | --- |
| [1. Before you start](#1-before-you-start) | Administrator | |
| [2. Create a Telegram bot](#2-create-a-telegram-bot) or [3. Create a Slack app](#3-create-a-slack-app) | Administrator | Once per server |
| [4. Set up the TeamCode server](#4-set-up-the-teamcode-server) | Administrator | Once per server |
| [5. Link your account](#5-link-your-account) | Each user | Once per messenger |
| [6. Use it](#6-use-it) | Each user | |

> The connection has been tested against mock servers that use the same format, not against the real Telegram and Slack services. If a step does not work for you, please open an issue. Do not include tokens in it.
>
> Screen names in Telegram and Slack were checked in December 2026 and may change.

## 1. Before you start

- A running TeamCode server. See the [installation manual](install.md)
- Permission to edit files in the installation folder of the server. The default is `~/teamcode` on a PC or Mac and `/srv/teamcode` on a server. On Windows, work in the WSL terminal
- Outgoing HTTPS (port 443) from the server. No incoming port or public address is needed, because the server connects to the messenger

| Messenger | Allow outgoing connections to |
| --- | --- |
| Telegram | `api.telegram.org` |
| Slack | `slack.com` and its subdomains (`*.slack.com`), including WebSocket |

On a network with no internet access, Telegram and Slack cannot be used. Use Mattermost on your own server instead. See the [administration manual, section 9](admin.md#9-set-up-messengers).

### What leaves your network

| | `detail: false` (default) | `detail: true` |
| --- | --- | --- |
| Task number and status | Sent | Sent |
| Repository name, summary of the instruction | Not sent | Sent |
| Lessons and rules | Not sent | Sent |
| Code | Not sent | Not sent |

- **Whatever you type to the bot passes through Telegram or Slack**, whichever setting you use. That includes the repository name and the instruction. Do not type passwords or confidential information
- For rule approval requests, the rule number, its scope and the name of the person who proposed it are sent even with `detail: false`
- With `detail: true`, TeamCode masks known kinds of secrets and removes text that looks like code. This is done by pattern, so it may miss some
- `teamcode.sh external` controls external AI services only. It does not turn messengers on or off

## 2. Create a Telegram bot

1. In Telegram, open [@BotFather](https://t.me/BotFather). Check that the name is exactly `@BotFather`
2. Send `/newbot`
3. Enter a display name, for example `TeamCode`
4. Enter a username. It must end in `bot`, for example `my_team_code_bot`
5. Copy the token BotFather gives you. It looks like `1234567890:AA…`

Keep the token secret. Anyone who has it can control the bot.

- Use a new bot for TeamCode. If another program receives messages for the same bot, or the bot has a webhook, TeamCode cannot receive them
- Use one bot per TeamCode server
- Optional: TeamCode ignores group chats. To stop people from adding the bot to groups, send `/setjoingroups` to BotFather and choose `Disable`

If you do not need Slack, go to [section 4](#4-set-up-the-teamcode-server).

## 3. Create a Slack app

You need a workspace where you may install apps. In some workspaces an administrator has to approve the app first.

### 3.1 Create the app

1. Open [api.slack.com/apps](https://api.slack.com/apps) and select `Create New App`
2. Choose to create it from a manifest, and select your workspace
3. Paste the text below as YAML, continue, check the summary and select `Create`

```yaml
display_information:
  name: TeamCode
features:
  app_home:
    home_tab_enabled: false
    messages_tab_enabled: true
    messages_tab_read_only_enabled: false
  bot_user:
    display_name: TeamCode
    always_online: false
oauth_config:
  scopes:
    bot:
      - chat:write
      - im:history
settings:
  event_subscriptions:
    bot_events:
      - message.im
  org_deploy_enabled: false
  socket_mode_enabled: true
  token_rotation_enabled: false
```

This turns on Socket Mode, allows direct messages to the bot, and grants only the two permissions TeamCode uses.

<details>
<summary>Without a manifest: set each item yourself</summary>

| Menu | Setting |
| --- | --- |
| `Socket Mode` | Turn on `Enable Socket Mode` |
| `OAuth & Permissions` → `Bot Token Scopes` | Add `chat:write` and `im:history` |
| `Event Subscriptions` | Turn on `Enable Events`, add `message.im` under `Subscribe to bot events`, then save |
| `App Home` → `Show Tabs` | Turn on `Messages Tab`, and allow users to send messages from the messages tab |

</details>

### 3.2 Get the two tokens

| Token | Where | Starts with |
| --- | --- | --- |
| App-level token | `Basic Information` → `App-Level Tokens` → `Generate Token and Scopes` → enter a name → add the scope `connections:write` → `Generate` | `xapp-` |
| Bot token | `Install App` → `Install to Workspace` → `Allow` → copy `Bot User OAuth Token` | `xoxb-` |

- The manifest does not create the app-level token. You always have to create it yourself
- If you change permissions or events later, install the app again from `Install App`
- Use one Slack app per TeamCode server. If two servers share an app, Slack delivers each message to only one of them

## 4. Set up the TeamCode server

The examples use the PC installation folder. On a server, replace `~/teamcode` with `/srv/teamcode`.

1. Open `~/teamcode/secrets.env` in an editor and fill in the tokens after `=`. Leave the ones you do not use empty. Do not use quotes or spaces

   ```bash
   nano ~/teamcode/secrets.env
   ```

   ```text
   TELEGRAM_BOT_TOKEN=1234567890:AA...
   SLACK_BOT_TOKEN=xoxb-...
   SLACK_APP_TOKEN=xapp-...
   ```

   Do not change or delete `TEAMCODE_SECRET_KEY` in the same file. Stored AI service keys cannot be read without it.

2. Open `~/teamcode/config/site.yaml` and add this at the end. Leave out the messenger you do not use. If the file already has a `messenger` section, edit that one instead of adding another

   ```yaml
   messenger:
     enabled: true
     platforms:
       telegram: {enabled: true}
       slack: {enabled: true}
   ```

   Indent with spaces, not tabs. Do not write tokens in this file.

3. Restart TeamCode

   ```bash
   ~/teamcode/teamcode.sh down
   ~/teamcode/teamcode.sh up
   ```

   - Run both commands. If you changed only `site.yaml`, `up` alone does not apply it
   - The whole server stops for a moment. Tasks in progress start again from the beginning, so choose a quiet time

4. Check the log. Press Ctrl+C to leave it

   ```bash
   ~/teamcode/teamcode.sh logs messenger
   ```

   | Log | Meaning |
   | --- | --- |
   | `telegram 시작`, `slack 시작` | Started. The log is in Korean in every language. `시작` means "started" |
   | `Slack 연결` | Connected to Slack |
   | A line with `WARNING` | The connection failed. See [Troubleshooting](#8-troubleshooting) |

   Telegram does not log a successful connection. If no `WARNING` appears for a minute, it is working.

### Send more detail (optional)

To get instruction summaries in notifications, search know-how and approve rules in the messenger, add `detail: true`. Check [What leaves your network](#what-leaves-your-network) and your organization's policy first. You can set it for each messenger.

```yaml
messenger:
  enabled: true
  platforms:
    telegram: {enabled: true}
    slack: {enabled: true, detail: true}
```

Then run `teamcode.sh down` and `teamcode.sh up` again.

## 5. Link your account

Each person links their own account. For people who are not linked, the bot only explains how to link.

1. Sign in to the TeamCode web interface → `Messenger` → `Get a link code`. Text like `link ABCD2345` appears
2. Open a direct chat with the bot
   - Telegram: search for the bot's username, or open `https://t.me/<username>`, and select `Start`
   - Slack: find `TeamCode` under `Apps` in the sidebar and open the `Messages` tab. If it is not there, search for the app name
3. Send the word `link` and the code. Leave out the part in parentheses that follows it

   ```text
   link ABCD2345
   ```

4. The bot answers `Linked to account <name>` and shows the list of commands

- The code works once, for 10 minutes. Do not give it to anyone, because whoever sends it is linked to your account
- After five attempts in an hour, you have to wait an hour
- Before you link, the bot says to get the code in Help. It is on the `Messenger` screen
- The bot answers in the default language of the server. An administrator can change it with `teamcode.sh lang en`

## 6. Use it

Commands work in English, Japanese and Korean, whatever the server's language is.

| Command | Result |
| --- | --- |
| `status` | Your last 5 tasks |
| `task <number>` | Status and verification result of one task |
| `assign <repository> <instruction>` | Assigns work to the server AI |
| `assign <repository> @<AI teammate> <instruction>` | Assigns work to that AI teammate |
| `pending` | Rules waiting for your approval |
| `know-how <words>` | Searches past lessons. Needs `detail: true` |
| `approve <number>`, `reject <number>` | Decides on a rule. Needs `detail: true` and permission to approve it |
| `notify on`, `notify off` | Turns notifications on or off |
| `unlink` | Removes the link |

Any other message shows the list of commands.

Example (the task number will differ):

```text
You: assign stock-demo Show an error when the quantity is negative
Bot: Accepted: T261229-7ee279. You will be notified when it finishes
Bot: T261229-7ee279 waiting for review
     After connecting to the VPN, Check and approve the changes
```

- The repository must be registered on the server and you must have access to it. `assign` works for Java repositories that use Maven. See [Assign work](usage.md#3-assign-work)
- The bot notifies you when a task you assigned is waiting for review or has failed, and when someone proposes a rule you can approve. It checks about every 20 seconds
- **You cannot see or approve code here.** Open the web interface or VS Code
- In Slack, do not put `/` before a command. Slack treats it as a Slack command. In Telegram it works with or without `/`
- In Slack, type `@<AI teammate>` yourself. Do not choose a Slack user from the suggestions
- Use a direct chat with the bot. Group chats and channels are not supported
- Messengers do not report the progress of collaborations
- You can send up to 20 messages a minute

## 7. Change or stop

| To do | How |
| --- | --- |
| Remove your own link | Send `unlink` to the bot, or select `Unlink` on the `Messenger` screen |
| Replace a token | Issue a new one (Telegram: `/token` in BotFather, Slack: app settings), put it in `secrets.env`, then run `teamcode.sh up` |
| Turn off one messenger | Set `enabled: false` for it in `site.yaml`, then run `down` and `up` |
| Turn off all messengers | Set `enabled: false` directly under `messenger`, then run `down` and `up` |

- If a token leaks, replace it right away and make sure the old one no longer works
- Suspending a user in TeamCode blocks that person's messenger at once. Deleting the user also removes the link
- Backups made with `teamcode.sh backup` contain the tokens. Store them safely

## 8. Troubleshooting

First look at `teamcode.sh logs messenger`. Do not post tokens when you share a log.

### Server

| Symptom | Check |
| --- | --- |
| `사용하는 메신저 없음` in the log (no messenger in use), or the web interface says `No messenger is set up` | `enabled: true` is needed in two places, under `messenger` and for the messenger itself. Check the indentation, then run `down` and `up` |
| `up` fails, or services keep restarting, after you edited `site.yaml` | A mistake in `site.yaml`, such as a tab or a missing space after `:` |
| `Telegram getUpdates 응답 401` or `404` | `TELEGRAM_BOT_TOKEN` is wrong or empty |
| `Telegram getUpdates 응답 409` | Another program or another TeamCode server uses the same bot, or the bot has a webhook. Create a new bot for TeamCode |
| `Slack apps.connections.open: invalid_auth` or `not_allowed_token_type` | `SLACK_APP_TOKEN` is wrong, or the two Slack tokens are swapped. This one starts with `xapp-` |
| `Slack apps.connections.open: missing_scope` | The app-level token has no `connections:write` scope. Create a new one |
| `Slack chat.postMessage: …`, or `slack 처리 실패` (failed to handle a message) | `SLACK_BOT_TOKEN` is wrong (it starts with `xoxb-`), or the app lacks `chat:write`. After adding a permission, install the app again |
| `ConnectError` or `ConnectTimeout` | The server cannot reach the messenger. Check the firewall and [the addresses to allow](#1-before-you-start) |

TeamCode keeps trying to reconnect, waiting up to 5 minutes between attempts. After you fix the cause, run `down` and `up` to connect right away.

### Chat

| Symptom | Check |
| --- | --- |
| No answer in Slack, and no `WARNING` in the log | `Event Subscriptions` includes `message.im`, `im:history` is granted, and the app was installed again after the change |
| Slack says sending messages to this app is turned off | `App Home` → `Messages Tab` is on and users are allowed to send messages. Then restart Slack |
| No answer in Telegram | You are in a direct chat with the bot, not a group |
| `The code is wrong or expired` | Get a new code. Send only `link` and the 8 characters |
| `This account is not linked` | [Link your account](#5-link-your-account). If you were linked before, your TeamCode account may be suspended |
| `The repository does not exist or you have no access` | Check the repository name on the `Repositories` screen and ask an administrator for access |
| `This messenger is set not to show …` | This feature needs [`detail: true`](#send-more-detail-optional) |
| No notifications | Send `notify on`. Tasks created before you linked, and tasks other people assigned, are not reported |

## References

- Telegram: [Bot features](https://core.telegram.org/bots/features), [Bot API](https://core.telegram.org/bots/api)
- Slack: [Socket Mode](https://docs.slack.dev/apis/events-api/using-socket-mode/), [App manifest](https://docs.slack.dev/reference/app-manifest/), [App Home](https://docs.slack.dev/surfaces/app-home)
