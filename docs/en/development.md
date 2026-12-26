# TeamCode development manual

**English** | [日本語](../ja/development.md) | [한국어](../ko/development.md) · [All documents](../../README.md#documentation)

Source comments and messages are in Korean.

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
scripts/dev.sh test                 # 279 server tests, about 4 minutes, no model needed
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
| Team chat and AI replies | `talk.py`. The screen is `talk.ts` and `media/chat.js` in the extension | `test_talk.py`, extension `talk` |
| Know-how chat, automatic key points from chats | `knowhow.py`, `harvest.py` | `test_knowhow.py`, extension `chat` and `talk` |
| Work modes, attachments and past chats in the extension | `agent.ts`, `attach.ts`, `history.ts` | Extension `chat` |
| Success and failure rules | `judge` in `sessions.py` | `test_sessions.py` |
| Who can approve rules | `can_approve` in `team.py` | `test_team.py` |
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

## 5. Release a version

1. Use the same number in `VERSION`, `pyproject.toml`, `teamcode/__init__.py`, `deploy/sandbox/tools-pom.xml` and, in `vscode-extension/`, `package.json`, `package-lock.json` and `opencode-plugin/package.json`
2. Update `CHANGELOG.md` and the documents in all three languages
3. Run all tests, then push a `v<version>` tag. GitHub Actions attaches the extension and a source archive to a draft release

If you add or change a third-party component, update `THIRD-PARTY-NOTICES.md`.
