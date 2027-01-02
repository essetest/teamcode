# TeamCode development manual

**English** | [日本語](../ja/development.md) | [한국어](../ko/development.md) · [All documents](../../README.md#documentation)

Source comments are in Korean. Messages are written in Korean and translated with tables (see [section 5](#5-messages-and-translations)).

## 1. Structure

| Container | Role |
| --- | --- |
| proxy | The only entry point. Checks the caller's network, HTTPS, downloads |
| gateway | Authentication, model relay, know-how, web interface, MCP |
| worker | Assigned tasks and verification |
| runner | Starts isolated containers. It controls Docker and has no network |
| scheduler | Indexing every 10 minutes, nightly jobs at 01:00 |
| messenger | Telegram, Slack and Mattermost |
| db, migrate | Know-how database (PostgreSQL, pgvector) and schema updates |
| llm, embed, rerank, git | Optional: model, semantic search, reranking, built-in Git |
| ide-\<name> | VS Code for each developer |

| Folder | Contents |
| --- | --- |
| `teamcode/` | Server programs (Python) |
| `vscode-extension/` | VS Code extension (TypeScript) and the OpenCode connection |
| `db/` | Database schema. Add a file with the next number, never edit an existing one |
| `config/teamcode.yaml` | All settings and defaults |
| `deploy/` | Management tool `teamcode.sh`, `compose.yaml`, images, pinned versions in `versions.env` |
| `scripts/` | PC setup, image build, offline bundle, development and tests, start and stop tools |
| `evals/`, `train/` | Evaluation tasks, LoRA training |
| `samples/`, `tools/`, `tests/` | Sample repository, mock model server, automated tests |

## 2. Development setup

You need Linux, WSL or a Mac, Python 3.12 or later, Docker, Git and internet access.

```bash
scripts/build-images.sh sandbox     # images for verification
scripts/dev.sh setup                # virtual environment, test database, sample repository
scripts/dev.sh test                 # about 400 server tests, about 4 minutes, no model needed
scripts/dev.sh test tests/test_team.py
scripts/dev.sh gateway              # test server at http://127.0.0.1:8000
scripts/dev.sh stop
```

- Use a normal account. Isolated runs refuse to start as root
- The test database and data folder (`~/teamcode-dev`) are separate from production data
- Behind a TLS inspection proxy, set `EXTRA_CA=<certificate file>` before you build the images

## 3. VS Code extension

You need Node.js 22 or later.

```bash
cd vscode-extension
npm ci
npm run check
npm run test:unit
npm run package             # creates team-code-<version>.vsix
```

Automated test in a real VS Code. `scripts/dev.sh gateway` must be running.

```bash
export TEAMCODE_TEST_URL=http://127.0.0.1:8000 TEAMCODE_TEST_KEY=<API key>
TEAMCODE_TEST_ENGINE=builtin node test/run.mjs <VS Code program> mock
TEAMCODE_TEST_ENGINE=builtin node test/run.mjs <VS Code program> chat
```

- To test the OpenCode engine, set `TEAMCODE_TEST_ENGINE=opencode` and `TEAMCODE_OPENCODE=<program>`
- To test team chat, use `talk` and also set `TEAMCODE_TEST_PEER=<key of another user>`, `TEAMCODE_TEST_REPO` and `TEAMCODE_TEST_CLONE`
- TeamCode runs an unmodified, pinned version of OpenCode as a separate process. OpenCode never receives the server address or API key

## 4. Where to make changes

| Goal | Where | Test |
| --- | --- | --- |
| VS Code chat prompt and tools | `SYSTEM` and `TOOLS` in `client.py`. New tools also need `tools.ts` in the extension | `test_sessions.py` |
| Assigned task prompt and tools | `agent.py` | `test_flow.py` |
| Collaboration: steps, prompts and scope limits | `collab.py`. Each step runs as one row in `tasks`, and `kick` decides what runs next | `test_collab.py` |
| Work support: prompts, checks, saving know-how | `jobs.py`. Patterns of dangerous commands are `_DANGER` and `_CAUTION`. Work spaces and manuals are in `desks.py` | `test_jobs.py` |
| Team chat and AI replies | `talk.py`. The screen is `talk.ts` and `media/chat.js` in the extension | `test_talk.py`, extension `talk` |
| Know-how chat, automatic key points from chats | `knowhow.py`, `harvest.py` | `test_knowhow.py`, extension `chat` and `talk` |
| Work modes, attachments and past chats in the extension | `agent.ts`, `attach.ts`, `history.ts` | Extension `chat` |
| Success and failure rules | `judge` in `sessions.py` | `test_sessions.py` |
| Who can approve rules | `can_approve` in `team.py` | `test_team.py` |
| Repository registration, Git services and sign-in | `repos.py`, `SERVICES` in `gitauth.py`. The terminal menu is `repo_menu` in `admin.py` | `test_repos.py` |
| Repositories, accounts and access on the built-in Git | `forge.py`, run regularly by `scheduler.py` | `test_forge.py` |
| AI connections: the services to choose from | `SERVICES` in `connect.py`. The server menu is `ai_menu` in `deploy/teamcode.sh` | `test_connect.py` |
| Protocol of each AI service | `providers.py` | `test_team.py` |
| Messengers | `KINDS` in `messenger.py` | `test_messenger.py` |
| Verification checks | `verify` in `verifier.py` | `test_flow.py` |
| Secure Coding rules | `config/secure.yaml`. Java data flow is in `secure.py` | `test_secure.py` |
| Secret formats | `_RULES` in `mask.py` | `test_unit.py` |
| API | `gateway.py`. Always check permissions with `need(...)` and `repo_for(...)` | The matching test |
| AI teammate permissions | `ALLOWED` in `members.py`. APIs not listed are refused | `test_members.py` |
| Connection modes | `access_values` in `deploy/teamcode.sh`, `check_address` in `gateway.py` | `test_team.py` |
| Interface language | `web.html`, `vscode-extension/` | Extension tests |

## 5. Messages and translations

Korean is the source language. The Korean text in the source is the key in the translation tables.

| Target | In the source | Translation table |
| --- | --- | --- |
| Server, CLI, messengers | `tr("문구")`, `say(f"문구 {value}")`. The Korean text of an `HTTPException` is translated automatically | `teamcode/translations/{en,ja}.json` |
| Web interface | `` T("문구") ``, `` T`문구 ${value}` `` | `teamcode/translations/web.{en,ja}.json`; the help page is `help.{ko,en,ja}.html` |
| VS Code extension | `` T("문구") ``, `` T`문구 ${value}` `` | `vscode-extension/i18n/{en,ja}.json` |
| VS Code menus and setting descriptions | `vscode-extension/manifest.mjs` | The same file and `package.nls*.json` |
| Setup and administration scripts | `say "한국어" "English" "日本語"` | None |

- Values are written as `{0}` and `{1}` in the tables. The order can change
- A missing translation is shown in Korean, and `tests/test_i18n.py` or the extension unit tests fail
- AI prompts, and the status and field names stored in the database, stay in Korean. They are translated when shown
- To test in another language: `TEAMCODE_TEST_LANG=en node test/run.mjs <VS Code> lang`

## 6. Release a version

1. Use the same number in `VERSION`, `pyproject.toml`, `teamcode/__init__.py`, `deploy/sandbox/tools-pom.xml` and, in `vscode-extension/`, `package.json`, `package-lock.json` and `opencode-plugin/package.json`
2. Update `CHANGELOG.md` and the documents in all three languages
3. Run all tests, then push a `v<version>` tag. GitHub Actions attaches the extension and a source archive to a draft release

- A minor fix can use four numbers, such as 0.2.1.1. VS Code extensions allow only three, so change the numbers in `vscode-extension/` only when the extension changes

If you add or change a third-party component, update `THIRD-PARTY-NOTICES.md`.
