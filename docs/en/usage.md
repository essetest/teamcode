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
| Change the model | Click the model name above the chat. Choosing another service starts a new chat |
| Propose a team rule | Know-how list → `규칙 등록·제안` (Add or propose a rule) |
| Share personal know-how | Right-click the entry → `팀 저장소로 공유` (Share to the team repository) |
| Write down something you know | F1 → `Team Code: 노하우 직접 쓰기` (Write know-how) |
| Start a new topic | `+` above the chat |
| Assign work to an AI teammate | Team list → `AI 팀원에게 맡기기` (Assign to an AI teammate) → review → approve or reject → `변경분을 이 폴더에 적용` (Apply to this folder) |

- Files do not change until you accept, and unsaved edits are kept
- The AI cannot read files outside the open folder or secret files such as `.env` and private keys. Add more patterns with the `teamcode.blockedFiles` setting
- The OpenCode engine uses the repository's `AGENTS.md` as instructions
- Choose the engine with the `teamcode.engine` setting: `auto` (default), `opencode` or `builtin`

## 2. Web interface

| Menu | Purpose |
| --- | --- |
| `새 작업`, `작업` (New task, Tasks) | Assign work to the server, see verification results, approve or reject |
| `질문` (Ask) | Questions answered from the registered repositories |
| `노하우` (Know-how) | Search cases, correct lessons, handle entries that need review, add and approve rules |
| `팀원` (Members) | People and AI teammates. Register or stop an AI teammate, reissue its key |
| `프로젝트` (Projects) | Modules and owners, know-how flow, effect of know-how |
| `스킬` (Skills) | Approve automatically drafted procedures |
| `외부 전송` (External transfers) | Log of requests sent to external AI services |
| `메신저` (Messenger) | Issue a link code, remove a link |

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
| 2 | Build | Compilation fails |
| 3 | Existing tests | A test that passed before fails or is missing |
| 4 | New tests | A new test fails, or none of the changed code runs |
| 5 | Test quality | Fewer than 60% of injected defects are detected (unit test tasks only) |
| 6 | Static analysis | There is a new high-risk warning |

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

## 6. Messengers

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
