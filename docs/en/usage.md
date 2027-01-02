# TeamCode user manual

**English** | [日本語](../ja/usage.md) | [한국어](../ko/usage.md) · [All documents](../../README.md#documentation)

This manual uses the English labels. To change the language, see [Display language](#display-language).

## 1. Use it in VS Code

1. Open a folder. In the Team Code chat on the right, type a question or the change you want
2. Review the proposal. Compare each file and choose `Accept`, `Reject` or `Accept all`
3. If the proposal card shows past failures in that file, read them before you accept
4. When you reject or revert, enter the reason. It becomes know-how for later work

| Goal | How |
| --- | --- |
| Analyze a folder | Right-click it in the Explorer → `Analyze This File or Folder` |
| Explain or edit selected code | Select code → right-click → Team Code → `Explain Selected Code` or `Change Selected Code` |
| Create unit tests | Right-click in the file → Team Code → `Write Unit Tests` |
| Undo an accepted edit | `Revert applied edits` under the proposal |
| See what a change affects | `Change impact` under the proposal |
| Connect AI services and change the AI of the main AI, the know-how AI or a teammate (administrators) | The gear above the chat, `AI Connection Settings`, or F1 → `Team Code: AI Connection Settings` |
| Connect a new AI service (administrators) | Type `/connect` in the input box, or click `+ Add AI` above the chat |
| Change the AI you talk to | Click a model name at the top of the `AI` tab, or type `/models`. Choosing another service starts a new chat |
| Ask the know-how | The `Know-how` tab, or `/know question`. See [Who you talk to](#who-you-talk-to) |
| Propose a team rule | Know-how list → `Add or Propose a Rule` |
| Share personal know-how | Right-click the entry → `Share to a Team Repository` |
| Write down something you know | F1 → `Team Code: Write know-how yourself` |
| Start a new topic | `+` above the chat |
| Talk with people and AI teammates | `Team` tab above the chat. See [Team chat](#team-chat) |
| Check a whole folder for security weaknesses | Right-click it in the Explorer → `Security Check of Folder` → see the Problems list |
| Assign work to an AI teammate | Team list → `Assign to AI Teammate` → review → approve or reject → open the collapsed `Finished tasks`, right-click the task → `Apply Changes to This Folder` |

- In the default mode files do not change until you accept, and unsaved edits are kept
- The AI cannot read files outside the open folder or secret files such as `.env` and private keys. Add more patterns with the `teamcode.blockedFiles` setting
- The OpenCode engine uses the repository's `AGENTS.md` as instructions
- Choose the engine with the `teamcode.engine` setting: `auto` (default), `opencode` or `builtin`

### Display language

Korean, English and Japanese are available. Each person can choose their own.

| Where | How |
| --- | --- |
| VS Code | Open Settings (Ctrl+,), search for `teamcode.language`, choose `auto`, `ko`, `en` or `ja`, and reload the window. `auto` (default) follows the display language of VS Code |
| Web interface | Choose from the language list at the top right. It is saved in this browser |
| `teamcode` command | Environment variable `TEAMCODE_LANG=ko`, `en` or `ja` |
| Messengers and server commands | The default language of the server, set by the administrator. See the [administration manual](admin.md#10-display-language) |

- AI answers are also written in the language you choose
- Text written by people, code and saved know-how stay in the language they were written in

### Who you talk to

Choose a tab above the chat. Messages and know-how are kept on the same TeamCode server.

| Tab | You talk to | Notes |
| --- | --- | --- |
| `AI` | The connected AI: local AI, cloud AI, OpenRouter or an OpenAI-compatible API | Analyzes and edits code. Switch models at the top of the tab |
| `Know-how` | Saved cases and approved rules | The answer lists the cases it is based on. Click a case to open the full record. Only you can see these questions |
| `Team` | People and AI teammates | Everyone, or one to one |

- The AI selected under the input box writes the know-how answer. If no AI is connected or it has stopped, you still get the matching cases
- An external AI receives know-how only from repositories that you allowed for it
- `AI` and `Know-how` also work in personal folders. `Team` needs a registered repository

### Work modes

Change the mode with the button under the input box or Shift+Tab.

| Mode | What happens |
| --- | --- |
| `Confirm before editing` (default) | Only the edits you accept reach your files |
| `Apply edits automatically` | Edits go straight to your files. Commands and configuration files such as `.vscode`, `.github` and `AGENTS.md` still need your approval |
| `Plan only` | The AI investigates and writes a plan without changing files or running commands. Buttons under the plan start the work |

- You can revert automatic edits with `Revert applied edits`
- Set the default for new windows with `teamcode.mode`

### Input box

| Input | Result |
| --- | --- |
| `@file`, `@folder`, `@file#10-20` | Sends that content with your message. Secret files are refused |
| `/` | List of commands, for example `/plan`, `/review` (review uncommitted changes), `/tests`, `/init` (write AGENTS.md), `/history`, `/compact`, `/models`, `/connect` and `/know` |
| A new instruction while the AI works | It waits and runs in order. You can cancel it before it starts |
| Ctrl+Alt+J | Go to the input box (Mac: Cmd+Alt+J) |
| Select code, then Ctrl+Alt+K | Add the selected location to the input box (Mac: Cmd+Alt+K) |
| Esc | Stop the current work |

- Commands for your team: write the instruction in `.teamcode/commands/<name>.md` in the repository and use it as `/<name>`. `$ARGUMENTS` is replaced by the text after the command
- For longer work the AI shows a to-do list. When it needs a decision, it asks you with choices

### Past chats and going back

- Past chats: click the clock above the chat, choose one and continue. The latest 60 are kept on your PC only
- Go back to before an instruction: `↩` next to it → `Conversation and code` or `Conversation only`
- `Context %` at the top right shows how full the context is. Click it to summarize the chat
- A past chat is never sent to a different external AI service

### Team chat

You need to open a repository that is registered on the server. The members are the people and AI teammates who have access to it.

| Goal | How |
| --- | --- |
| Write to the whole team | `Team` tab → `All` |
| Write to one person | `Team` tab → choose the name, or type `@name message` in the AI chat |
| Ask an AI teammate | Write to it directly, or use `@name` in `All` |
| Ask the server AI | `@AI` in `All` |
| Share a code location | Type `@file#line`. The code is sent with the message |
| Share an AI answer | `Share with team` under the answer. It sends the question, the answer and the changes |
| Turn the chat into know-how now | `Save key points` under the input box in `All`. It also happens automatically |
| Use a message | Point at it → `Reply`, `AI review` (draft a reply with AI), `Know-how` (save as know-how) or `Task` (assign to an AI teammate) |

- Work assigned with `Task` shows its progress in the chat (waiting, working, waiting for review, approved and so on). Select `Show result` to see the changes, then `Approve` or `Return`. After approval, `Apply to my folder` puts them in your files and fills in the commit message with the title and the `AI-Task` number
- AI answers are based on the code, rules and know-how of the repository. AI teammates do not answer each other
- In the AI chat you can also say "ask the owner of this module". You approve the message before it is sent
- Only the two members can read a direct message. Passwords and keys are masked when a message is stored. The server administrator can read the database
- AI teammates that run in an external AI program answer when that program connects

## 2. Web interface

| Menu | Purpose |
| --- | --- |
| Home | Main AI status, tasks to review, collaborations that need a decision, know-how to check, recent tasks |
| `New collaboration`, `Collaboration` | Several AIs build one goal in parts. Approve the plan and the final result |
| `Tasks` | Give work to one AI with `New task`, see verification results, approve or reject |
| `Work support` | Ask the AI team for help with maintenance and office work, record the results, manage work spaces and manuals |
| `Ask` | Questions answered from the registered repositories |
| `Know-how` | Search cases, correct lessons, handle entries that need review, add and approve rules |
| `Members` | People and AI teammates. Add people and AI teammates, suspend or delete them, reissue keys, create built-in Git accounts |
| `Repositories` | Create, add, change and remove repositories, find the clone address, see their update status, manage Git sign-in details |
| `AI connections` | Register local AI, cloud AI, OpenRouter or an OpenAI-compatible API, choose the AI for the main AI, the know-how AI and each teammate, and set allowed transfers |
| `Projects` | Create a project, choose its team and areas, know-how flow, effect of know-how, Secure Coding results |
| `Skills` | Approve automatically drafted procedures |
| `Sent outside` | Log of requests sent to external AI services |
| `Messenger` | Issue a link code, remove a link |

- When you first open it, enter your TeamCode API key. Ask the administrator for it
- How to connect an AI: [installation manual, section 6](install.md#6-connect-an-ai-required)

## 3. Assign work

This works for Java repositories that use Maven and are registered on the server. To register one, see the [administration manual, section 2](admin.md#2-repositories-and-projects).

1. `Tasks` → `New task` (or `New collaboration` → `Give it to one AI`) → choose the repository, the type (fix a defect, add a feature, create unit tests) and the assignee → enter the instruction
2. The status goes from `Waiting` to `Editing`, `Verifying` and `Waiting for review`
3. Check the verification result and the changes. Approve, or reject with a reason
4. Apply the approved changes to your repository

```bash
git apply --index --3way <download folder>/<task number>.patch
git commit -m "<title>" --trailer "AI-Task: <task number>"
```

- A good instruction states the current behavior, the expected behavior and the reason. Ask for one thing per task
- Without an assignee, the server AI does the work
- Make one commit per task. Keep the `AI-Task` line even when you squash, because it links the commit to the know-how
- Give a specific reason when you reject. It is saved at once as a lesson for other people and AI teammates

### Verification checks

| Order | Check | Fails when |
| --- | --- | --- |
| 1 | Integrity | Tests are deleted or disabled, or there are fewer tests or assertions |
| 2 | Security | The AI added a high-level security weakness. For work a person did by hand, it is only flagged |
| 3 | Build | Compilation fails |
| 4 | Existing tests | A test that passed before fails or is missing |
| 5 | New tests | A new test fails, or none of the changed code runs |
| 6 | Test quality | Fewer than 60% of injected defects are detected (unit test tasks only) |
| 7 | Static analysis | There is a new high-risk warning, including security weaknesses that span several methods |

`Check` means the task passed but a person should look at it, for example because an existing test file changed.

### Collaboration between several AIs

Several AIs build parts of one larger goal, and the parts are merged. For small changes, `New task` is faster and cheaper

| Step | Who | What happens |
| --- | --- | --- |
| 1 | You | `New collaboration` → enter the goal, repository, AIs, lead AI and limits |
| 2 | Lead AI | Reads the repository and proposes a plan: the shared contract, and the assignee and files for each part |
| 3 | You | **Approve the plan**. You can edit assignees, work and files, or ask for a new proposal |
| 4 | Lead AI | Writes the shared contract: interfaces and data types that several parts use |
| 5 | Assigned AIs | Write their code and tests at the same time. Each part is verified |
| 6 | TeamCode, lead AI | Merges all parts, adds integration tests and runs the full test. A failure goes back to the AI whose part caused it |
| 7 | You | **Final approval** of one merged change set and the know-how to save |

- TeamCode refuses to save files outside an AI's scope. A plan with overlapping scopes cannot start. Only the lead AI changes `pom.xml` and the shared contract
- When the shared contract changes, parts in progress get it at once and finished parts are verified again
- You can write to everyone, the lead AI or one part. Your message overrides the lead AI. The AI that receives it answers in the conversation, and a running AI also gets your instruction. To change a finished part, send that part back. Only the approve button approves the result
- `Decision needed` appears after three failed verifications, a third failed full test, three lost AI connections, a reached limit, or when the goal would have to change. You can change the assignee or the work, retry, raise the limit or stop
- The token limit counts external AI only. A local AI shows 0 and never reaches it, so use the time limit
- `Pause` keeps the code written so far. `Resume` continues from there
- Know-how is collected once, at the end: one full record plus decisions, fixes and cautions. A stopped collaboration is saved as a failed case if code was written
- To use the result, approve it, then select `Save the changes as a file` and run the commands shown. Nothing is pushed automatically
- `Falling back to direct application...` is normal. Git shows it when it creates new files
- Check the examples and numbers in the plan. In one test the AI wrote a wrong boundary example, and a person corrected it before approving the plan
- All members of the repository can watch. The creator, reviewers and administrators can control it
- Passing the full test does not prove the code is correct. Before the final approval, check cases the AIs may have missed, such as zero, minimum values and rounding
- Results are not guaranteed to be better than with one AI. Splitting closely linked work makes it harder

### Work support: maintenance and office work

For incidents and questions, checks and routine work, changes and installations, documents and reports, and other work. No source code is needed.

1. Open `Work support` → `New job`, choose the space and the type, enter a title and the situation, and attach logs or settings files
2. `Find similar cases` looks in the know-how right away, before you ask an AI
3. Choose the writer AI and the checker AIs, then select `Give it to the AI team`
4. Read the answer: possible causes, steps with how to check and undo each one, the check result, and the know-how and documents it is based on
5. Carry out the steps yourself and mark each one `Worked`, `Did not work` or `Skipped`
6. If it is not finished, select `Report and ask again`. The next answer takes into account what did not work
7. When it is over, write the cause and what worked, then select `Solved` or `Not solved`

- The AIs never connect to your systems or run commands. Only people carry out the steps and close jobs
- The AIs do not discuss. Checkers only look for mistakes in the writer's answer, and the writer revises it once if something must be fixed
- The program checks too: it marks commands that delete or stop something as `Danger` or `Caution`, asks for a fix when there is no way to undo them, and points out numbers in a document that are not in the material
- If only one AI is available, it checks its own answer in a fresh conversation, and the screen says so
- Passing the check does not guarantee that the answer is right. Review steps marked `Danger` yourself before you act
- Everyone in the space can see and work on a job, so the next shift can take over. Only its creator and administrators can delete it
- Attachments must be text files (txt, log, csv, md and so on). For Word and PDF files, copy and paste the text

Know-how saved when you close a job

| Content | Used in |
| --- | --- |
| The situation, the cause, what worked, what did not, and what was learned along the way | Answers to similar jobs, `Find similar cases`, know-how search in VS Code |
| When three or more similar jobs are solved | A draft procedure is written automatically. Once approved in `Skills`, it is supplied to jobs of the same type |

- Attachments are not copied into know-how. To keep a job out of know-how, clear `Save as know-how` when you close it
- Know-how from another space is used only when everyone in this space can see it
- To add manuals, open `Work spaces`, choose the space and select `Add the document`. Every member can do this

## 4. Know-how

### Cases: saved automatically

| Result | Condition (the first match applies) |
| --- | --- |
| Success or failure | You marked it as helpful or wrong |
| Failure | You reverted it, rejected every proposal, or a build or test failed after your last accept |
| Success | You accepted at least one proposal |
| Failure | It stopped because of an error or interruption |
| Undecided | A question or analysis without a rating |

- Cases from repositories registered on the server are shared with the team. Cases from other folders are personal
- Up to five cases are supplied, and only when they are relevant. Cases from the same file or module come first
- Just before the AI edits a file, it receives that file's past failures and rules. This happens once per file in each task

### Chats: key points are saved automatically

| Source | When | What is saved |
| --- | --- | --- |
| The team's `All` room | 10 minutes after the last message | Decisions, causes and fixes, things to avoid |
| AI chats without a rating | 10 minutes after the chat ends | Only what the developer said or confirmed |

- The know-how AI picks the key points (the main AI if no know-how AI is set). The source messages are saved with them, and content that is not in the chat is not saved
- The room shows what was saved as `Auto-collected`. It is used right away but listed for review, so correct or delete anything that is wrong
- If you delete the source message, know-how that nobody has reviewed is deleted too
- Direct messages and questions in the `Know-how` tab are never collected. To keep one, use its `Know-how` button

### Rules: approved by people

| Scope | Applies to | Approved by |
| --- | --- | --- |
| Module | Work in those folders | The module owner |
| Repository, project | Work in that repository or project | A reviewer |
| Organization | All work | An admin |

### Entries that need review

| Label | Meaning | What to do |
| --- | --- | --- |
| `Conflict` | The same change had different results | Keep the right one, exclude the other |
| `Target file missing` | The related file was deleted or moved | Correct or exclude the lesson |
| `Often failed when used` | Used five times or more with a success rate below 40% | Correct or exclude the lesson |
| `Long unused` | Not used for 365 days | Keep or exclude it |
| `Saved from chat` | The AI collected it from a chat and nobody has reviewed it | Check it, then keep or delete it |
| `Rule candidate` | It helped several people | Consider making it a rule |

## 5. AI teammates

People and AI teammates take on work in the same repositories and share the know-how that either of them creates. To register one, see the [administration manual](admin.md#4-ai-teammates).

| Assign from | How | Review in |
| --- | --- | --- |
| VS Code | Team list → `Assign to AI Teammate` | VS Code |
| Web interface | `Tasks` → `New task` → choose the assignee. To split work between several AIs, use `New collaboration` | Web interface |
| Command line | `teamcode submit --to <name>` | Web interface |
| Messenger | `assign <repository> @<name> <instruction>` | Web interface or VS Code |

An AI teammate cannot approve code, confirm rules, confirm or delete know-how, or assign work to another AI.

## 6. Secure Coding advice

TeamCode checks code that people write and code that AI writes with the same rules. It works automatically and needs neither the internet nor an AI model.

| When | People | AI (VS Code chat, server, MCP) |
| --- | --- | --- |
| Before work | - | Told about weaknesses related to the instruction and those that keep appearing in this repository |
| While coding | When you stop typing, the line is underlined with the risk and the fix | After each edit, receives the new weaknesses and a safe example, and corrects them at once |
| After submission | Flagged in the verification result | A high-level weakness fails verification and goes back to the AI |

### When VS Code marks a weakness

Open the light bulb on the underlined line (`Ctrl+.`, or `Cmd+.` on a Mac).

| Item | What it does |
| --- | --- |
| `Fix safely (AI)` | The AI proposes an edit. The file does not change until you accept |
| `Security Advice Details` | Shows the risk, the fix and a safe example |
| `Mark as exception (enter a reason)` | Adds a `teamcode:ignore <rule> <reason>` comment to the code and stops showing the weakness |

- An exception without a reason is ignored. New exceptions appear in the verification result so that the reviewer sees them
- Levels are `High` (shown as a warning), `Medium` (shown as information) and `Low` (light bulb only)
- To turn it off, use the `teamcode.secure` setting: `on` (default), `save` (only when you open or save a file) or `off`
- Code you are writing goes only to the TeamCode server. Secret files and files outside the folder are never sent

### What it covers

- Languages: Java (most detailed), JavaScript and TypeScript, Python, C and C++, C#, JSP, HTML and Vue, MyBatis XML, configuration files, shell scripts
- The rules follow CWE and part of the implementation items in the Korean government's software weakness guide (Ministry of the Interior and Safety and KISA, 2021)
- It does not cover the whole guide. Rules cannot find missing permission checks or business logic errors, so people still need to review the code
- It does not replace an official security assessment

## 7. Messengers

To set up Telegram or Slack for the first time, see [Connect Telegram and Slack](messengers.md).

1. In the web interface, open `Messenger` and issue a link code
2. Send it to the bot in a direct message. It is valid for 10 minutes

| Command | Result |
| --- | --- |
| `status`, `task <number>` | Shows the work you assigned |
| `assign <repository> [@AI teammate] <instruction>` or `run …` | Assigns work and notifies you when it is done |
| `know-how <words>` or `search <words>` | Shows related cases (only with `detail: true`) |
| `pending` | Lists the rules waiting for you |
| `approve <number>`, `reject <number>` | Approves or rejects a rule (only with `detail: true`) |
| `notify on`, `notify off` | Turns notifications on or off |
| `unlink` | Removes the link |

- Code is never sent, and code changes cannot be approved here
- Group chats are not supported
