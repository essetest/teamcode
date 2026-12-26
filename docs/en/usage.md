# TeamCode user manual

**English** | [日本語](../ja/usage.md) | [한국어](../ko/usage.md) · [All documents](../../README.md#documentation)

The interface is in Korean. This manual shows each Korean label with its meaning.

## 1. Use it in VS Code

1. Open a folder. In the Team Code chat on the right, type a question or the change you want
2. Review the proposal. Compare each file and choose `수락` (accept), `거절` (reject) or `모두 수락` (accept all)
3. If the proposal card shows past failures in that file, read them before you accept
4. When you reject or revert, enter the reason. It becomes know-how for later work

| Goal | How |
| --- | --- |
| Analyze a folder | Right-click it in the Explorer → `이 파일·폴더 분석` (Analyze this file or folder) |
| Explain or edit selected code | Select code → right-click → Team Code → `선택 코드 설명` (Explain) or `선택 코드 수정` (Edit) |
| Create unit tests | Right-click in the file → Team Code → `단위 테스트 만들기` (Create unit tests) |
| Undo an accepted edit | `반영한 수정 되돌리기` (Revert applied edits) under the proposal |
| See what a change affects | `변경 영향` (Change impact) under the proposal |
| Connect AI services and change the AI of the main AI or a teammate (administrators) | The gear above the chat, `AI 연결 설정` (AI connection settings), or F1 → `Team Code: AI 연결 설정` |
| Connect a new AI service (administrators) | Type `/connect` in the input box, or click `+ AI 추가` (Add AI) above the chat |
| Change the AI you talk to | Click a model name at the top of the `AI` tab, or type `/models`. Choosing another service starts a new chat |
| Ask the know-how | The `노하우` (Know-how) tab, or `/know question`. See [Who you talk to](#who-you-talk-to) |
| Propose a team rule | Know-how list → `규칙 등록·제안` (Add or propose a rule) |
| Share personal know-how | Right-click the entry → `팀 저장소로 공유` (Share to the team repository) |
| Write down something you know | F1 → `Team Code: 노하우 직접 쓰기` (Write know-how) |
| Start a new topic | `+` above the chat |
| Talk with people and AI teammates | `팀` (Team) tab above the chat. See [Team chat](#team-chat) |
| Check a whole folder for security weaknesses | Right-click it in the Explorer → `폴더 보안 점검` (Security check for this folder) → see the Problems list |
| Assign work to an AI teammate | Team list → `AI 팀원에게 맡기기` (Assign to an AI teammate) → review → approve or reject → `변경분을 이 폴더에 적용` (Apply to this folder) |

- In the default mode files do not change until you accept, and unsaved edits are kept
- The AI cannot read files outside the open folder or secret files such as `.env` and private keys. Add more patterns with the `teamcode.blockedFiles` setting
- The OpenCode engine uses the repository's `AGENTS.md` as instructions
- Choose the engine with the `teamcode.engine` setting: `auto` (default), `opencode` or `builtin`

### Who you talk to

Choose a tab above the chat. Messages and know-how are kept on the same TeamCode server.

| Tab | You talk to | Notes |
| --- | --- | --- |
| `AI` | The connected AI: local AI, cloud AI, OpenRouter or an OpenAI-compatible API | Analyzes and edits code. Switch models at the top of the tab |
| `노하우` (Know-how) | Saved cases and approved rules | The answer lists the cases it is based on. Click a case to open the full record. Only you can see these questions |
| `팀` (Team) | People and AI teammates | Everyone, or one to one |

- The AI selected under the input box writes the know-how answer. If no AI is connected or it has stopped, you still get the matching cases
- An external AI receives know-how only from repositories that you allowed for it
- `AI` and `노하우` also work in personal folders. `팀` needs a registered repository

### Work modes

Change the mode with the button under the input box or Shift+Tab.

| Mode | What happens |
| --- | --- |
| `수정 전 확인` (Ask before edits, default) | Only the edits you accept reach your files |
| `수정 자동 반영` (Apply edits automatically) | Edits go straight to your files. Commands and configuration files such as `.vscode`, `.github` and `AGENTS.md` still need your approval |
| `계획만` (Plan only) | The AI investigates and writes a plan without changing files or running commands. Buttons under the plan start the work |

- You can revert automatic edits with `반영한 수정 되돌리기` (Revert applied edits)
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
- Go back to before an instruction: `↩` next to it → `대화와 코드` (chat and code) or `대화만` (chat only)
- `문맥 %` (Context) at the top right shows how full the context is. Click it to summarize the chat
- A past chat is never sent to a different external AI service

### Team chat

You need to open a repository that is registered on the server. The members are the people and AI teammates who have access to it.

| Goal | How |
| --- | --- |
| Write to the whole team | `팀` (Team) tab → `전체` (Everyone) |
| Write to one person | `팀` tab → choose the name, or type `@name message` in the AI chat |
| Ask an AI teammate | Write to it directly, or use `@name` in `전체` |
| Ask the server AI | `@AI` in `전체` |
| Share a code location | Type `@file#line`. The code is sent with the message |
| Share an AI answer | `팀에 공유` (Share with team) under the answer. It sends the question, the answer and the changes |
| Turn the chat into know-how now | `중요 내용 정리` (Save key points) under the input box in `전체`. It also happens automatically |
| Use a message | Point at it → `답장` (Reply), `AI 검토` (Draft a reply with AI), `노하우` (Save as know-how) or `작업` (Assign to an AI teammate) |

- AI answers are based on the code, rules and know-how of the repository. AI teammates do not answer each other
- In the AI chat you can also say "ask the owner of this module". You approve the message before it is sent
- Only the two members can read a direct message. Passwords and keys are masked when a message is stored. The server administrator can read the database
- AI teammates that run in an external AI program answer when that program connects

## 2. Web interface

| Menu | Purpose |
| --- | --- |
| `새 작업`, `작업` (New task, Tasks) | Assign work to the server, see verification results, approve or reject |
| `질문` (Ask) | Questions answered from the registered repositories |
| `노하우` (Know-how) | Search cases, correct lessons, handle entries that need review, add and approve rules |
| `팀원` (Members) | People and AI teammates. Register or stop an AI teammate, reissue its key |
| `AI 연결` (AI connections) | Register local AI, cloud AI, OpenRouter or an OpenAI-compatible API, choose the AI for the main AI and each teammate, and set allowed transfers |
| `프로젝트` (Projects) | Modules and owners, know-how flow, effect of know-how, Secure Coding results |
| `스킬` (Skills) | Approve automatically drafted procedures |
| `외부 전송` (External transfers) | Log of requests sent to external AI services |
| `메신저` (Messenger) | Issue a link code, remove a link |

- When you first open it, enter your TeamCode API key. Ask the administrator for it
- How to connect an AI: [installation manual, section 6](install.md#6-connect-an-ai-required)

## 3. Assign work

This works for Java repositories that use Maven and are registered on the server.

1. `새 작업` (New task) → choose the repository, the type (fix a defect, add a feature, create unit tests) and the assignee → enter the instruction
2. The status goes from `대기` (queued) to `수정 중` (editing), `검증 중` (verifying) and `검토 대기` (waiting for review)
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

`확인` (check) means the task passed but a person should look at it, for example because an existing test file changed.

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
| The team's `전체` room | 10 minutes after the last message | Decisions, causes and fixes, things to avoid |
| AI chats without a rating | 10 minutes after the chat ends | Only what the developer said or confirmed |

- The main AI picks the key points. The source messages are saved with them, and content that is not in the chat is not saved
- The room shows what was saved as `자동 정리` (Automatic summary). It is used right away but listed for review, so correct or delete anything that is wrong
- If you delete the source message, know-how that nobody has reviewed is deleted too
- Direct messages and questions in the `노하우` tab are never collected. To keep one, use its `노하우` button

### Rules: approved by people

| Scope | Applies to | Approved by |
| --- | --- | --- |
| Module | Work in those folders | The module owner |
| Repository, project | Work in that repository or project | A reviewer |
| Organization | All work | An admin |

### Entries that need review

| Label | Meaning | What to do |
| --- | --- | --- |
| `충돌` (conflict) | The same change had different results | Keep the right one, exclude the other |
| `대상 파일 없음` (file missing) | The related file was deleted or moved | Correct or exclude the lesson |
| `참고 후 실패 많음` (often fails) | Used five times or more with a success rate below 40% | Correct or exclude the lesson |
| `장기 미사용` (unused) | Not used for 365 days | Keep or exclude it |
| `대화에서 자동 정리` (from a chat) | The AI collected it from a chat and nobody has reviewed it | Check it, then keep or delete it |
| `규칙 후보` (rule candidate) | It helped several people | Consider making it a rule |

## 5. AI teammates

People and AI teammates take on work in the same repositories and share the know-how that either of them creates. To register one, see the [administration manual](admin.md#4-ai-teammates).

| Assign from | How | Review in |
| --- | --- | --- |
| VS Code | Team list → `AI 팀원에게 맡기기` | VS Code |
| Web interface | `새 작업` → choose the assignee | Web interface |
| Command line | `teamcode submit --to <name>` | Web interface |
| Messenger | `맡기기 <repository> @<name> <instruction>` | Web interface or VS Code |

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
| `안전하게 고치기 (AI)` (Fix safely with AI) | The AI proposes an edit. The file does not change until you accept |
| `보안 조언 자세히` (Security advice in detail) | Shows the risk, the fix and a safe example |
| `예외로 표시 (이유 입력)` (Mark as an exception) | Adds a `teamcode:ignore <rule> <reason>` comment to the code and stops showing the weakness |

- An exception without a reason is ignored. New exceptions appear in the verification result so that the reviewer sees them
- Levels are `높음` (high, shown as a warning), `보통` (medium, shown as information) and `참고` (low, light bulb only)
- To turn it off, use the `teamcode.secure` setting: `on` (default), `save` (only when you open or save a file) or `off`
- Code you are writing goes only to the TeamCode server. Secret files and files outside the folder are never sent

### What it covers

- Languages: Java (most detailed), JavaScript and TypeScript, Python, C and C++, C#, JSP, HTML and Vue, MyBatis XML, configuration files, shell scripts
- The rules follow CWE and part of the implementation items in the Korean government's software weakness guide (Ministry of the Interior and Safety and KISA, 2021)
- It does not cover the whole guide. Rules cannot find missing permission checks or business logic errors, so people still need to review the code
- It does not replace an official security assessment

## 7. Messengers

1. In the web interface, open `메신저` (Messenger) and issue a link code
2. Send it to the bot in a direct message. It is valid for 10 minutes

| Command | Result |
| --- | --- |
| `상태` or `status`, `작업 <number>` or `task <number>` | Shows the work you assigned |
| `맡기기 …` or `run <repository> [@AI teammate] <instruction>` | Assigns work and notifies you when it is done |
| `노하우 <words>` or `search <words>` | Shows related cases (only with `detail: true`) |
| `승인 대기` or `pending` | Lists the rules waiting for you |
| `승인 <number>` or `approve <number>`, `거절 <number>` or `reject <number>` | Approves or rejects a rule (only with `detail: true`) |
| `알림 켜기`, `알림 끄기` | Turns notifications on or off |
| `해제` or `unlink` | Removes the link |

- Code is never sent, and code changes cannot be approved here
- Group chats are not supported
