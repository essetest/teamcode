# TeamCode

**English** | [日本語](README.ja.md) | [한국어](README.ko.md)

An AI development environment that keeps your team's know-how, even when you change the model.

- Ask about code, edit it, generate tests and analyze folders from VS Code
- Every success and failure, with its reason, is saved as team know-how and supplied to later work automatically
- Know-how lives in your team's database, not in the model, so it survives a model change
- You host the whole server yourself. It also runs on networks without internet access

> The user interface, command output, AI answers and documentation are available in English, Japanese and Korean.

## Features

| Feature | Description |
| --- | --- |
| Team Code extension for VS Code | Analyzes the open folder and proposes edits, and lets you chat with the connected AI, your team's know-how, people and AI teammates in one place. By default files stay untouched until you accept. Uses the OpenCode engine or a built-in engine |
| Know-how | Created automatically from accepts, rejections, reverts, test results and key points in chats. Past failures in a file are supplied just before the AI edits it |
| Team rules | Rules approved by their owner are supplied to all work in that module, repository or project |
| Collaboration | Several AIs each write part of one goal and can change only their own files. TeamCode merges the parts and tests the whole. You approve the plan and the final result |
| Work support | The AI team helps with system maintenance and office work. One AI writes what to do from your team's know-how and manuals, and the others look for mistakes. People carry out the steps, and what worked and what did not is kept as know-how. The AIs never connect to your systems |
| AI teammates | The server, a VS Code window or an external AI program (Claude Code, Codex, OpenCode) can work as a team member. Verification and human approval are required |
| Secure Coding advice | Points out security weaknesses and how to fix them while people and AI write code. Works without the internet or a model. High-level weaknesses from AI are stopped at submission |
| Isolated verification | Build, tests, mutation testing and static analysis in containers without network access (Java with Maven) |
| AI connections | Choose local AI (llama.cpp, Ollama, LM Studio, vLLM), cloud AI (Claude, OpenAI, Gemini), OpenRouter or any OpenAI-compatible API. The main AI, the know-how AI and each AI teammate can use different ones, including several local AI servers. Sending data outside is off by default |
| Repositories | Connect GitHub, GitLab, Bitbucket or any other Git, create a repository on the built-in Git server, or upload a folder of source code, all in the web interface |
| Connection modes | VPN only (default) or direct access over HTTPS |
| Messengers | Assign work and get notifications in Telegram, Slack or Mattermost. Code is never sent |

## Quick start

Minimum requirements when you use an external AI or a model on another machine, for one to three people:

| | Linux server | Windows PC | Mac |
| --- | --- | --- | --- |
| Operating system | Ubuntu 24.04 | Windows 11 23H2 or later, WSL2 with Ubuntu | Apple Silicon, the latest macOS or one of the two versions before it |
| CPU and memory | 4 cores, 8 GB | 4 cores, 16 GB | 16 GB (8 GB given to Docker) |
| Free disk space | 40 GB | 40 GB | 40 GB |
| Model on the same machine | NVIDIA GPU with 24 GB, 32 GB of memory, 80 GB of disk | NVIDIA GPU with 24 GB, 32 GB of memory, 80 GB of disk | 48 GB of memory, 80 GB of disk |

- All: Docker, internet access for the first installation, and at least one AI to connect (a local AI, or an API key for an external service)
- Git is needed to download the source. The installer checks for Git on the PC and offers to install it if it is missing
- Some of these numbers are estimates. For the details and where they come from, see [Minimum requirements](docs/en/install.md#minimum-requirements)

```bash
git clone https://github.com/essetest/teamcode.git teamcode-src
cd teamcode-src
scripts/pc-setup.sh
```

- Run it in a WSL terminal on Windows, or in Terminal on a Mac. It installs to `~/teamcode`
- The installer checks for Git, asks where your source code will be kept, and can create your first repository on the built-in Git server
- The last step asks which AI to use. To change it later: `~/teamcode/teamcode.sh ai`
- Open `http://127.0.0.1:18000`. Show your API key with `~/teamcode/teamcode.sh key`
- Install `vscode-extension/team-code-<version>.vsix` in VS Code, press F1 and run `Team Code: Connect to server`
- To update: `~/teamcode/teamcode.sh update`. It backs up first and goes back to the previous version if anything fails. From 0.3.0.7 or earlier, [the first update is different](docs/en/install.md#8-upgrade-and-roll-back)
- To uninstall: `scripts/pc-setup.sh --uninstall`. Know-how and settings are kept. Add `--all` to remove everything. See [Uninstall](docs/en/install.md#11-uninstall)
- To connect each kind of AI, see [section 6 of the installation manual](docs/en/install.md#6-connect-an-ai-required). For all steps, see the [installation manual](docs/en/install.md)

To try the test suite without a model: `scripts/build-images.sh sandbox`, then `scripts/dev.sh setup`, then `scripts/dev.sh test`.

## Server installation and connection modes

```bash
scripts/build-images.sh

# VPN only (default)
sudo deploy/teamcode.sh setup --vpn 10.8.0.0/24 --bind 10.8.0.1 --name teamcode.internal

# Direct access (HTTPS without a VPN)
sudo deploy/teamcode.sh setup --access direct --name teamcode.example.com --allow 203.0.113.0/24

/srv/teamcode/teamcode.sh up
/srv/teamcode/teamcode.sh ai      # choose an AI
```

- Run only one of the two setup commands. Change the mode later with `teamcode.sh access`
- In direct mode, leaving out `--allow` accepts connections from every address. See [Connection modes](docs/en/install.md#4-connection-modes)

## Documentation

| Document | Contents |
| --- | --- |
| [Installation](docs/en/install.md) | PC, Mac, server and offline installation, connection modes, models, upgrades, backups |
| [Usage](docs/en/usage.md) | VS Code, web interface, assigning work, collaboration between AIs, know-how, messengers |
| [Connect Telegram and Slack](docs/en/messengers.md) | Creating the bot or app, server settings, linking accounts, commands, troubleshooting |
| [Administration](docs/en/admin.md) | Users, repositories, AI teammates, rules, measuring the effect, changing models, troubleshooting |
| [Development](docs/en/development.md) | Source layout, development setup, tests, adding features |
| [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) | |

## Status and limitations

TeamCode is an early version (0.x). Test it yourself before relying on it in production.

- AI prompts are written in Korean. The AI answers in the language you choose
- Automatic verification on the server supports Java with Maven only. Chat work in VS Code has no language restriction
- The connection to Ollama was tested with a small model on a CPU
- Collaboration was tested only on small examples with local models. On a Mac, one two-part example ran to the end with Qwen4-35B. Collaboration with external AIs is untested. Automatic verification has missed a defect, so read the code before you approve the final result
- Work support was tested only with a mock model server and made-up examples. The quality of answers from real models has not been measured. An answer that passed the check can still be wrong, so review it before you act
- LM Studio, vLLM, OpenRouter, OpenAI, Anthropic, Gemini, Telegram, Slack, Mattermost, Claude Code and Codex have been tested against mock servers or the protocol only, not the real services
- The effect of know-how has been confirmed only on a small sample repository. Use the [measurement tools](docs/en/admin.md#6-measuring-the-effect) to check it on your own work
- Secure Coding advice only finds weaknesses that rules can detect. It does not replace an official assessment or human review
- Secret masking detects known formats only. Remove passwords from your repositories first

## License

[Apache License 2.0](LICENSE). Licenses of third-party software and models are listed in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
