# TeamCode administration manual

**English** | [日本語](../ja/admin.md) | [한국어](../ko/admin.md) · [All documents](../../README.md#documentation)

## 1. Users

Open `Members` → `Add a person` in the web interface (admin role). Choose a name, a role and the repositories the person can use. TeamCode then issues an access key and a short connection guide to send to that person. You can also use these commands.

```bash
teamcode.sh admin user-add <name> --role user
teamcode.sh admin repo-grant <repository> <name1> <name2>
teamcode.sh admin user-off <name>                       # suspend. Can be undone
teamcode.sh admin user-del <name>                       # delete. Cannot be undone
```

| Role | Can do |
| --- | --- |
| user | Ask, edit, assign work and propose rules. Approve rules for modules they own |
| reviewer | Everything a user can, plus approve repository and project rules and skills |
| admin | Everything a reviewer can, plus approve organization rules, register AI teammates and deploy models |
| auditor | Read only |

An API key is shown only once, when you add the user. If it is lost, open `Members`, choose the person and reissue the key.

### 1.1 Suspend or delete

| | Suspend | Delete |
| --- | --- | --- |
| Use it for | Leave of absence, a lost key, unexpected behavior | People who left, entries added by mistake |
| Undo | Yes (`Enable again`) | No |
| Access | Blocked right away | Blocked right away |
| Member list | Stays | Removed |
| Repository access, module ownership, messenger links | Kept | Removed |
| Task records, conversations, know-how | Kept | Kept. The name is shown as `name #number` |
| Add the same name again | No | Yes |

- In the web interface, open `Members`, choose the person and use `Delete member` (admin role). For an AI teammate, use `Delete` next to `Disable`
- If the person is responsible for AI teammates, hand them over to someone else or delete them together. With the command, use `--sponsor <new responsible person>` or `--with-ai`. AI teammates cannot use repositories that the new responsible person cannot access
- You cannot delete your own account or the last administrator
- The audit log keeps the original name
- Built-in Git account: only access to repositories created in TeamCode is removed, within 30 seconds. The account itself stays, so an administrator deletes it in the Git interface

## 2. Repositories and projects

### 2.1 Register in the web interface

Open `Repositories` → `Add repository` in the web interface (admin role). If there is no repository yet, `New collaboration` and `New task` show the same button.

1. Choose where the repository is, enter its address and sign-in details, and select `Check connection`
2. Choose the name, base branch, JDK, project and the people who can use it, then select `Register`
3. The server downloads the source, indexes it and collects Maven dependencies. After that you can choose it in `New collaboration` and `New task`

| Where it is | What you enter |
| --- | --- |
| GitHub, GitLab, Bitbucket, Gitea or any other Git | An `https://` address with a token or password, or an `ssh://` or `git@` address with an SSH key. Public repositories need no sign-in |
| Built-in Git | Choose from the list. To install it: `teamcode.sh git builtin` |
| New repository (built-in Git) | Only a name. A private repository with a first commit is created and registered right away |
| Folder with source code only | Choose the folder from the list and enter a name. It is copied to the built-in Git and registered. The original folder does not change |
| A folder on this server | Choose from the list. To set the folder: `teamcode.sh git local <folder>`. Only one folder can be set. If you change it, repositories registered from the old folder can no longer be updated |

- A token only needs to read the repository. On GitHub, use a fine-grained token with `Contents: Read-only`
- For SSH, let TeamCode create a key and add the public key to the Git server as a deploy key, or use a private key you have. On the first connection, compare the fingerprint shown with the one your Git server publishes
- An in-house certificate or a proxy goes under `More settings`. Both work only with `https://` addresses
- Tokens, passwords and private keys are stored encrypted. They are never shown again on screen or in logs. Backups also contain the encryption key, so protect the backup folder
- Sign-in details can be reused for other repositories on the same Git server. When a token expires, replace it once
- New commits are picked up every 10 minutes. To do it now, open the repository and select `Update now`
- TeamCode only reads existing repositories. It never commits or pushes to the original
- Removing a repository keeps its know-how and tasks. `Enable again` brings it back. A repository without any records is deleted completely
- Automatic verification in `New task` supports only Java repositories that use Maven. Other repositories can be used for questions and in VS Code
- `New task` also works in an empty repository. The AI starts with a `pom.xml` for JUnit 5.14.1 (or JUnit 4.13.2). If you need other libraries, push a `pom.xml` with those dependencies first
- Not supported: client certificates (mTLS), SSH through a proxy, and unencrypted `git://`
- The same registration in a terminal: `teamcode.sh repo`. If you choose a new repository and there is no built-in Git, it installs the built-in Git first and continues

### New repositories and source folders (built-in Git)

Open `Repositories` → `New repository`, or `Add repository` → `Folder with source code only`.

- If the built-in Git is missing, the page shows the command that installs it. Run it on the machine where the server is installed, then reload the page
- Source folders must be inside the folder set with `teamcode.sh git local <folder>`. If you have not set one, copy the source to `~/teamcode/repos`
- Some files are not uploaded: secret files such as `.env`, private keys and certificates, generated folders such as `target` and `node_modules`, and everything in `.gitignore`. The page lists what was left out. Passwords written inside source files are not detected, so remove them first
- Limits: 50,000 files, 100 MB per file, 1 GB in total
- The server account `teamcode` owns these repositories. Only an admin can create them

### Built-in Git accounts and access

1. Open `Repositories`, choose a repository and select `Create Git account` next to the person. The `Members` page has the same button
2. Give the temporary password to that person. It is shown only once
3. The person signs in at `<web address>/git/` and changes the password. Until then, clone and push are refused
4. Run `git clone` with the address shown on the repository page

- For repositories created by TeamCode, everyone listed as a user of the repository gets write access in Git automatically. Auditors get read access. Changes apply within 30 seconds, so you do not add collaborators on the Git pages
- For repositories a person created on the Git pages, the owner sets access there
- A Git account with the same name as a member is linked automatically. To link an existing account with another name, enter that name under `Create Git account`

### Projects and areas

Open `Projects` → `Create a project` in the web interface (admin role).

1. Enter a name, choose the repositories, the people and the AI teammates, then select `Create a project`
2. Open the project → `Add an area`. Choose the repository, the folders and the owners. Owners can approve rules for their area

- A new project member gets access to every repository of the project
- The members of the team chat are the people and AI teammates who have access to the repository

### 2.2 Register and configure with commands

```bash
teamcode.sh add-repo <repository> <Git address or folder on the server> <JDK 17 or 21> [branch]
teamcode.sh admin repo-alias <repository> <another address developers use>
teamcode.sh admin project-set <project> --repos <repository1> <repository2>
teamcode.sh admin module-set <repository> <module> --paths src/main/java/com/example/pay/ --owners <owner1> <owner2>
```

- `add-repo` registers the repository, indexes it and collects its Maven dependencies. After that it is indexed every 10 minutes
- If you gave `add-repo` a folder on the server, run `add-repo` again to pick up new commits
- To use a private Git server with `add-repo`, add `https://<account>:<password>@<Git server>` to `config/git-credentials`
- For an internal Maven repository, create `data/m2-settings.xml`
- When you push a changed `pom.xml` to the base branch, Maven dependencies are collected again within 10 minutes. To do it now, select `Update now` in the web interface or run `teamcode.sh admin repo-warm <repository>`. New tasks for that repository wait until it finishes
- Collecting dependencies runs the build settings and tests of the repository in an isolated container with network access. If you cannot trust everyone who can push, add `auto_deps: false` under `sandbox:` in `config/site.yaml`; dependencies are then collected only with `Update now`. A `pom.xml` that an AI writes during a task is never run with network access

## 3. Connect developers

### Option 1: VS Code on the development server

```bash
teamcode.sh ide-add <name> [SSH public key file]     # prints the browser address, password and SSH port
teamcode.sh ide-off <name>                           # stops it and keeps the home folder
```

- Browser: open the printed address and enter the password
- Installed VS Code: use the Remote-SSH extension with `ssh -p <port> dev@<server name>`. A public key is required
- The first time, press F1 → `Team Code: Connect to server` and enter the API key
- VS Code in the browser starts in Restricted Mode. Click **Restricted Mode** at the bottom left and trust the folder if you know the code. Until then, the extension does not edit files or run commands
- Each developer gets one container, up to 62 developers. Set the limits with `IDE_CPUS` (4) and `IDE_MEMORY` (8g) in `.env`

### Option 2: source on the developer's PC, Git on the server

1. Install the extension in VS Code. Download it from `https://<server name>/downloads/`
2. F1 → `Team Code: Connect to server` → enter `https://<server name>` and the API key
3. Clone the repository, work, commit and push

```bash
git clone https://<server name>/git/teamcode/<repository>.git
```

Create repositories and Git accounts, and find the address, under `Repositories` in the web interface. See [Built-in Git accounts and access](#built-in-git-accounts-and-access).

Both options share the know-how of the same repository.

## 4. AI teammates

| Type | Where the AI works | Suited to |
| --- | --- | --- |
| Server | An isolated folder on the server | Teammates that are always on, small tasks |
| VS Code | A VS Code window reserved for the AI | Using the editor and error messages on that PC |
| External AI program | Claude Code, Codex, OpenCode and others | Bringing an AI you already use into the team |

### 4.1 Register

Use `Members` → `Register an AI teammate` in the web interface, or the commands below.

1. Enter the name, how it runs and the responsible person
2. Choose the `AI to use`: the same as the main AI, a connection you already have, or `+ New AI connection`. For a new connection, enter the service, address and API key on the same page
3. Choose the model, the role and the repositories, then select `Register`. The AI is tested before the teammate is registered

- Each teammate can use a different cloud AI or a different local AI server
- If you chose an external service, select `Allow external sending` after registering and choose the projects whose code may be sent
- An external AI program (MCP) chooses its own AI, so you enter the service and model name instead

```bash
teamcode.sh admin ai-add <name> --runner server --sponsor <person> --about "Owns the order module" --repos <repository1> <repository2>
teamcode.sh admin ai-add <name> --runner vscode --sponsor <person> --repos <repository>
teamcode.sh admin ai-add <name> --runner mcp --provider <service> --model <model name> --sponsor <person> --repos <repository>
teamcode.sh admin ai-list
teamcode.sh admin ai-set <name> off       # stop. on: use again, key: reissue the key, edit: change details, delete: delete
```

- Every AI teammate needs one responsible person (the sponsor), and can only access repositories that person can access
- `--provider` is the service that receives the code. Use `local` for a model you host. Enter it correctly, because masking and transfer logging depend on it
- VS Code and external teammates get an access key, which is shown once

### 4.2 The AI a teammate uses

- By default it is the same as the main AI. Each teammate can use a different AI
- Choose it when you register the teammate. To change it later, use `Change` next to the teammate under `AI connections` in the web interface, with `AI Connection Settings` in VS Code, or with these commands

```bash
teamcode.sh ai use <AI teammate> <connection> <model>
teamcode.sh ai use <AI teammate> main          # same as the main AI
```

- For an external AI program, choose the AI in that program
- To register connections and allow external transfers, see the [installation manual, section 6](install.md#6-connect-an-ai-required)

### 4.3 Working in VS Code

1. Clone the repository into a new folder reserved for the AI
2. Open a window for the AI: `code --user-data-dir <data folder for the AI> <cloned folder>`
3. Install the extension, run `Team Code: Connect to server` and enter the AI teammate's key
4. F1 → `Team Code: Start AI Duty`

- For each task it edits in a branch named `ai/<task number>` and submits the changes to the server. If verification fails it tries again, up to three times
- It never pushes to the remote repository
- It can run only the commands listed in the `teamcode.member.commands` setting. By default, none are allowed
- To start automatically with VS Code, turn on `teamcode.member.autoStart`

### 4.4 External AI programs (MCP)

```bash
# Claude Code
claude mcp add --transport http teamcode <server address>/mcp --header "Authorization: Bearer ${TEAMCODE_AI_KEY}"
# OpenCode 2.6 or later
opencode mcp add teamcode --url <server address>/mcp --header "Authorization=Bearer {env:TEAMCODE_AI_KEY}"
```

```toml
# Codex: ~/.codex/config.toml
[mcp_servers.teamcode]
url = "<server address>/mcp"
bearer_token_env_var = "TEAMCODE_AI_KEY"
```

- Team chat: the program reads messages addressed to it with `team_messages` and answers with `send_message`. It answers only while it is connected, so add "also check and answer team messages" to your instruction if you need it
- Example first instruction: `Use the teamcode tools to check your assigned tasks, complete them one at a time and submit them. Check the verification results too`
- Masking and transfer logging cover only what TeamCode returns. TeamCode cannot control files that the program reads from the PC and sends by itself

### 4.5 AIs for collaboration

Only AIs that run on the server can join a `New collaboration`: the server AI (main AI) and AI teammates of the `Runs on the server` type

1. In `AI connections`, add a local AI, or Gemini, Claude and others with an API key
2. `Members` → `Register an AI teammate` → choose to run on the server, the AI to use and the repositories
3. For an external AI, the repository's project must allow external sending

- Claude Code or Codex with only a subscription, and teammates that work in VS Code, cannot join
- Choose the most capable model as the lead AI. In our tests a small model (Gemma 4 E4B) could not finish the merge step, and Qwen4-35B could
- Time needed: 7 to 81 minutes per collaboration in tests on small examples with local models. It depends heavily on the speed of the model
- Describe what each teammate is good at in its role. The lead AI uses this when it assigns parts
- Steps that run at the same time: `sandbox.concurrency` (default 4). Model calls: `agent.llm_concurrency` (default 3). With one local GPU, running in parallel may not save much time
- To change defaults, use `collab` in `config/site.yaml`

| Setting | Default | Meaning |
| --- | --- | --- |
| `max_parts` | 4 | Maximum number of parts |
| `tries` | 3 | Maximum verifications of one part |
| `returns` | 2 | How many times a part can be sent back after the full test |
| `questions` | 5 | How many questions or requests an AI can send to the lead AI |
| `max_tokens` | 2000000 | External AI usage limit for one collaboration |
| `max_minutes` | 120 | Working time limit in minutes. Time spent waiting for you is not counted |

## 5. Prepare and maintain know-how

```bash
teamcode.sh admin history-import <repository> --since "2 years ago"      # defect fixes and reverts from Git history
teamcode.sh admin incident-import <repository> /data/incidents.csv       # incident list, stored in <install folder>/data
teamcode.sh admin memory-add <repository> "<title>" /data/<file>.txt     # one document
teamcode.sh admin guide <repository> --module <module> > guide.md        # guide for new members
teamcode.sh admin curate                                                # clean up now (runs every night)
```

- The first line of the CSV must be `number,title,symptom,cause,action,files,date`. Number, title and action are required. Separate several files with `;`
- Change the clean-up criteria under `knowledge` in `site.yaml`

### Automatic key points from chats

Add this to `config/site.yaml`, then run `teamcode.sh up`. The know-how AI does the work, or the main AI if no know-how AI is set.

```yaml
chat_notes:
  enabled: true        # false stops it. The `Save key points` button still works
  quiet_minutes: 10    # minutes to wait after the last message
```

### Work spaces

A work space keeps the people, AIs, manuals and know-how of maintenance and office work together. For a system with source code, its registered repository can be used as the space. How to use them: [user manual](usage.md#work-support-maintenance-and-office-work).

1. In the web interface, open `Work support` → `Work spaces` → `Create a work space` (admin role)
2. Enter a name and choose the people and the AI teammates. Only teammates that run on the server can be chosen, together with their owners. If you choose none, only the server AI is used
3. Open the space and add manuals. Upload a CSV under `Your existing incident or work log` to save each row as know-how (reviewer or admin, up to 3,000 rows at a time)

- For the AIs to check each other, add two or more AI teammates that use different models
- An external AI can be used only when sending is allowed for the project of the space. A space without a project cannot send anything outside
- Training data: excluded by default. `export-dataset` includes only spaces with `Include solved jobs in the LoRA training data` selected. Requests and parts of attachments go into the data, so check their content first
- To stop using a space, select `Change` → `Not in use`. Records and know-how are kept
- A `knowledge-export` file also holds jobs and the full text of manuals. Do not commit it to a repository or share it outside

Add to `config/site.yaml`, then run `teamcode.sh up`:

```yaml
jobs:
  revisions: 1         # times the answer is rewritten when the check finds something to fix. 0: only show the problems
  max_lost: 3          # maximum number of attempts after connection errors
  retry_seconds: 30    # seconds to wait before another attempt
```

## 6. Measuring the effect

Method A (recommended): run the same tasks with and without know-how. Use 30 to 50 tasks.

```bash
teamcode.sh admin eval off-01 --dir /data/evals
teamcode.sh admin eval on-01 --dir /data/evals --knowledge
teamcode.sh admin effect --evals off-01 on-01
```

Method B: withhold know-how from some real work. Set `knowledge.measure_percent: 10` in `site.yaml`, then run `teamcode.sh admin effect`.

- For method B, tell the team first and set the value back to 0 afterwards
- If the margin of error includes 0, treat the effect as not confirmed
- To write tasks, see [`evals/README.md`](../../evals/README.md) (Korean)

### Search quality

```bash
teamcode.sh admin search-eval                                   # 38 made-up questions included with TeamCode (Korean)
teamcode.sh admin search-eval --save /data/before.json
teamcode.sh admin search-eval --compare /data/before.json       # fails if it gets more than 5 points worse
teamcode.sh admin search-eval --file /data/search-team.yaml     # your team's own questions
```

| Correct case found (made-up questions) | Semantic search off | With bge-m3 |
| --- | --- | --- |
| All questions | 60% | 80% |
| Same meaning, different words | 14.3% | 57.1% |

We recommend semantic search. Adjust the relevance threshold with `search.min_similarity` in `site.yaml`.

## 7. Change the model

Know-how is stored as text in a database outside the model, so a new model can use it as soon as you connect it.

- To switch to another AI service or model right away, use `teamcode.sh ai` or `AI connections` in the web interface. The previous model is kept
- If you set a separate know-how AI, it stays the same when you change the main AI. Change it with `teamcode.sh ai use knowhow <connection> <model>`
- To evaluate a new model for the default model server before you switch, follow these steps

```bash
teamcode.sh backup
teamcode.sh admin knowledge-export /data/knowledge.jsonl
teamcode.sh admin handover <new version name> --base <new model name>
# change CODE_MODEL in .env and model.label in site.yaml, then run teamcode.sh up
teamcode.sh admin eval new-01 --version <new version name> --dir /data/evals --knowledge
teamcode.sh admin deploy <new version name> --stage active
```

- To move to another server: `teamcode.sh admin knowledge-import /data/knowledge.jsonl --user <user>`
- The exported file contains parts of your source code. Do not share it outside
- To change the embedding model: change `embed.dim` in `site.yaml`, then run `admin reembed` and `admin index --full`

## 8. LoRA training (optional)

Consider this only if supplying know-how is not enough and you have at least 500 tasks with quality grade A. It needs a GPU that is not serving the model.

```bash
H=<install folder>; V=site-v1; BASE=<safetensors model folder>
$H/teamcode.sh admin repo-train <repository> on
python3 -m venv ~/train-venv && ~/train-venv/bin/pip install -r train/requirements.txt
$H/teamcode.sh admin export-dataset /data/train/$V --evals /data/evals
~/train-venv/bin/python train/train_lora.py sft --model $BASE --data $H/data/train/$V/sft.jsonl --out ~/train/$V
PY=~/train-venv/bin/python train/convert.sh <llama.cpp source> $BASE ~/train/$V $H/models/lora/$V.gguf
# .env: LORA_ARGS=--lora-scaled /models/lora/site-v1.gguf:0   then run teamcode.sh up
$H/teamcode.sh admin version-add $V --base <model name> --lora /models/lora/$V.gguf
$H/teamcode.sh admin eval $V-01 --version $V --dir /data/evals
$H/teamcode.sh admin compare <existing evaluation> $V-01
$H/teamcode.sh admin deploy $V --stage canary
```

- `:0` is required. Without it the LoRA applies to every request
- Output from external models is left out of the training data by default. Check the service's terms before you change `dataset.external_outputs`

## 9. Set up messengers

| Messenger | Preparation | Sent by default |
| --- | --- | --- |
| Telegram | Create a bot with BotFather → `TELEGRAM_BOT_TOKEN` | Task number and status |
| Slack | Socket Mode app with the `chat:write` and `im:history` scopes and the `message.im` event → `SLACK_BOT_TOKEN`, `SLACK_APP_TOKEN` | Task number and status |
| Mattermost | Bot account → `MATTERMOST_URL`, `MATTERMOST_TOKEN` | Also instruction summaries, lessons and rules |

For step-by-step instructions, see [Connect Telegram and Slack](messengers.md). In short: enter the tokens in `secrets.env`, add this to `site.yaml`, then run `teamcode.sh down` and `teamcode.sh up`.

```yaml
messenger:
  enabled: true
  platforms:
    telegram: {enabled: true}
```

The server only makes outgoing connections to the messenger. No incoming port is needed.

## 10. Display language

This applies to messenger replies, the output of server commands, lessons written by the nightly job, and people who have not chosen a language.

```bash
teamcode.sh lang            # current language
teamcode.sh lang en         # ko, en or ja. Services restart automatically
```

- New installation: `teamcode.sh setup --lang en` or `scripts/pc-setup.sh --lang en`. Without the option, the installer asks
- A server upgraded from 0.1.8 or earlier starts in Korean
- Saved lessons are not translated. Only field names such as situation, attempt, result and lesson are shown in each person's language
- The first line of the defect and incident CSV accepts column names in all three languages
- To add or correct a translation, see the [development manual](development.md#5-messages-and-translations)

## 11. Secure Coding settings

For what the advice covers and how to use it, see the [user manual](usage.md#6-secure-coding-advice). It works without setup. To change it, edit `site.yaml`:

```yaml
secure:
  enabled: true              # false turns everything off
  block: true                # false only flags high-level weaknesses in AI submissions
  disabled: [empty-catch]    # rules you do not want
  custom:                    # your own rules
    - id: old-api
      name: Do not use the old client
      level: medium          # high, medium, low
      why: No longer receives security fixes
      fix: Use NewClient
      patterns: {java: ['\bOldClient\b']}
```

- Apply it with `teamcode.sh up`. The extension does not need to be reinstalled
- See the rules under `Projects` → `Secure Coding` in the web interface. The source is `config/secure.yaml`
- The same page shows which weaknesses appear most and how many were fixed. No personal names are stored
- To check existing source code, run `python -m teamcode.secure <folder>`. It exits with 1 when it finds a high-level weakness
- find-sec-bugs in the verification image checks flows that span several methods. Rebuild `teamcode-sandbox` images made with 0.1.2 or earlier

## 12. Regular checks

| How often | Task | Command or place |
| --- | --- | --- |
| Daily | Service status and nightly job results | `teamcode.sh status`, `teamcode.sh logs scheduler` |
| Weekly | Task count, failure reasons, response time | `teamcode.sh admin stats` |
| Weekly | Know-how to review, draft rules and skills | `Know-how` and `Skills` in the web interface |
| Weekly | External transfer log, if used | `Sent outside` in the web interface |
| Weekly | Free disk space | `df -h`, `docker system df` |
| Monthly | Connection mode, accepted networks, unused accounts | `teamcode.sh access` |
| Quarterly | Restore drill | [Back up and restore](install.md#9-back-up-and-restore) |

## 13. Known limitations

- Change impact is based on Java method names, so it cannot tell apart different methods with the same name
- Secret masking detects known formats only
- Malicious code could manipulate test results. A person must review every change
- TeamCode runs on one server. There is no single sign-on. Git permissions are linked only for repositories TeamCode created on the built-in Git
- In a collaboration, scopes are files and folders. Messengers do not report collaboration progress
- Work support: web interface only. VS Code offers only know-how search. Attachments must be text files
