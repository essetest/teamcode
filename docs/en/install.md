# TeamCode installation manual

**English** | [日本語](../ja/install.md) | [한국어](../ko/install.md) · [All documents](../../README.md#documentation)

- Replace anything in `<angle brackets>` with your own value
- `teamcode.sh` means `<install folder>/teamcode.sh`. The default install folder is `~/teamcode` on a PC and `/srv/teamcode` on a server
- Commands print their output in the language chosen during installation. This manual quotes the English text

## 1. Choose an installation

| Purpose | Method | Who can connect |
| --- | --- | --- |
| Personal use, evaluation | [PC installation](#2-pc-installation-windows-mac) | That PC only |
| Team with a VPN | [Server installation](#3-server-installation), VPN only | The VPN network |
| Team without a VPN | [Server installation](#3-server-installation), direct access | Everyone, or the networks you allow |
| Network without internet access | [Offline bundle](#7-offline-bundle), then server installation | Either of the two modes above |

### Minimum requirements

When you connect an external AI or a model server on another machine. No GPU is needed.

| Item | Linux server | Windows PC | Mac |
| --- | --- | --- | --- |
| Operating system | Ubuntu 24.04 LTS (64-bit x86) | Windows 11 23H2 or later, Pro, Enterprise or Education, with WSL 2.1.5 or later and Ubuntu 24.04 | Apple Silicon (M1 or later). The latest macOS or one of the two versions before it |
| Docker | Docker Engine with the Compose plugin | Docker Desktop with WSL integration enabled | Docker Desktop |
| CPU | 4 cores | 4 cores, virtualization enabled | Any. Give Docker Desktop at least 4 CPUs |
| Memory | 8 GB | 16 GB | 16 GB. Give Docker Desktop 8 GB |
| Free disk space | 40 GB SSD | 40 GB SSD | 40 GB |

- All: Git (the installer can install it for you), VS Code 1.106 or later, and internet access for the first installation (not needed with the [offline bundle](#7-offline-bundle))
- These minimums are for one to three people. For a team of about ten, we recommend 8 cores, 32 GB of memory and a 200 GB SSD
- With fewer than 4 CPUs, the code verification container does not start. Set `sandbox.cpus` in `config/site.yaml` to the number of CPUs or less
- On a Linux machine with 8 GB of memory, or a PC with 16 GB (WSL uses half of it, 8 GB, by default), add the lines below to `config/site.yaml` and run `teamcode.sh up`, so that code verification does not use up the memory. New Mac installations already limit it. If the file already has a `sandbox` section, edit that section instead

```yaml
sandbox:
  concurrency: 1
  memory: 4g
```

When the model runs on the same machine (for a 27B to 30B model at 4 bits, in addition to the table above):

| Item | Linux server | Windows PC | Mac |
| --- | --- | --- | --- |
| GPU | NVIDIA with 24 GB or more, and the NVIDIA Container Toolkit | NVIDIA with 24 GB or more | Built-in GPU, with oMLX installed |
| Memory | 32 GB | 32 GB | 48 GB (unified memory) |
| Free disk space | 80 GB SSD | 80 GB SSD | 80 GB |

- 24 GB of GPU memory is for one request at a time with a context of 65536. On a Linux server, set `SLOTS=1` and `CTX=65536` in `.env`. The defaults (5 requests at once, a total context of 327680) need a larger GPU
- The semantic search model (`--embed`) runs on the CPU. We recommend 2 GB of extra memory for it
- Not supported: Intel Macs, a Mac as a server for several people, Docker Desktop on Windows Server

Where these numbers come from:

| Source | Details |
| --- | --- |
| Measured (Linux, 0.2.1) | All server containers together use about 250 MB of memory when idle. The disk holds about 15 GB right after installation (images, build cache and source) |
| Machines we tested | Linux with 4 cores and 16 GB, no GPU. Windows with an RTX 5090 32 GB and 128 GB of memory. Mac with an M5 Pro and 48 GB, 8 GB given to Docker |
| Estimated | Everything below those machines. We calculated it from the default limit of one verification (4 CPUs, 8 GB of memory) and the size of the models. We have not tested machines of that size |
| External | The Windows and macOS versions follow the Docker Desktop requirements ([Windows](https://docs.docker.com/desktop/setup/install/windows-install/), [Mac](https://docs.docker.com/desktop/setup/install/mac-install/)) |

All server programs run in Docker containers. The one exception is the model server on a Mac, which runs directly on macOS because containers cannot use the Mac GPU.

## 2. PC installation (Windows, Mac)

### 2.1 Install

```bash
git clone https://github.com/essetest/teamcode.git teamcode-src
cd teamcode-src
scripts/pc-setup.sh --embed
```

- On Windows, run it in a WSL Ubuntu terminal. On a Mac, run it in Terminal
- While the repository is private, you need a GitHub account with access. Without it, GitHub answers `Repository not found` or 404. With an SSH key: `git clone git@github.com:essetest/teamcode.git teamcode-src`
- `--embed` downloads the semantic search model (635 MB) and turns it on. You can add it later with the same command
- The script builds the images, creates the settings, starts TeamCode and checks the connection. Running it again keeps your settings and know-how
- The installer first asks for the language: Korean, English or Japanese. To set it directly, use `scripts/pc-setup.sh --lang en`. To change it later: `~/teamcode/teamcode.sh lang en`
- It then checks whether Git is installed on this PC. If not, it asks `Install Git now?`. Enter `y` to install it. See [2.1.2](#212-git-check-and-installation)
- Next it asks `Which Git will hold your source code?`. You can install a Git server with TeamCode, connect to a Git you already use, or use a folder on this PC. See [2.1.1](#211-choose-where-your-source-code-is)
- At the end it asks `Which AI do you want to connect to?`. Choose one as described in [section 6](#6-connect-an-ai-required)
- When it finishes, it shows the address and port of the web interface and how to see the administrator key. To see them again: `~/teamcode/teamcode.sh web`
- If you use the model server in 2.2 or 2.3, press Enter to skip the menu and then start the model server. Until then, `Main AI: not connected` is normal
- If you only use Ollama, LM Studio, cloud AI or OpenRouter, skip 2.2 to 2.4
- To apply source changes: `scripts/pc-setup.sh --rebuild`
- If port 18000 is in use: `TEAMCODE_PORT=<other port> scripts/pc-setup.sh`
- The questions come in this order: language → Git installation (if Git is missing) → which Git to use → the administrator's Git account name (if you chose 1) → repository menu → AI
- To install a second copy on one PC, set different values for `TEAMCODE_HOME`, `TEAMCODE_PROJECT`, `TEAMCODE_SUBNET` and `TEAMCODE_PORT`. Both copies share the `teamcode-sandbox-java` images, so the last installation replaces them

### 2.1.1 Choose where your source code is

| Choice | What it does | Option to set it in advance |
| --- | --- | --- |
| 1 | Installs the built-in Git server with TeamCode. Its address is `<web address>/git/` | `--git builtin` |
| 2 | Connects to a Git you already use: GitHub, GitLab, Bitbucket or in-house Git | `--git external` |
| 3 | Uses Git repositories in a folder on this machine | `--git local:<folder>` |
| Enter | Decide later. Use the option if you do not want to be asked again | `--git later` |

- The question appears once. It also appears once when you update from 0.2.1.1 or earlier
- If you choose 1, the installer asks for the administrator's Git account name after the server starts. Then a menu appears where you can create a repository, upload a folder of source code, or connect to an external Git
- If you enter an account name, a temporary password appears. Sign in at `<web address>/git/` and change it first. Clone and push work only after that
- If you choose 2 or 3, a menu for registering repositories appears after the server starts. In every case you can press Enter and do it later under `Repositories` in the web interface
- To change it later: `~/teamcode/teamcode.sh git builtin`, `git external` or `git local <folder>`. `teamcode.sh git` shows the current state
- You can use all three together. To register repositories, see the [administration manual, section 2](admin.md#2-repositories-and-projects)
- `teamcode.sh setup` on a server asks the same question and accepts the same option

### 2.1.2 Git check and installation

This is separate from the built-in Git server. It is the program developers use to clone, commit and push.

| Machine | How it is installed |
| --- | --- |
| Linux, WSL | `apt` or `dnf`. You need the administrator password |
| Windows | Checked separately from the Git in WSL, because VS Code opened on Windows needs it. Git for Windows is installed with `winget`. Choose `Yes` in the permission window |
| Mac | `brew install git` if you have Homebrew. Otherwise the Apple developer tools window opens. Choose `Install` |

- If you enter `n`, you are not asked again. To install it later: `~/teamcode/teamcode.sh git install`
- To install without being asked: `scripts/pc-setup.sh --install-git`
- Before your first commit, set these once: `git config --global user.name "Your name"` and `git config --global user.email "name@example.com"`
- If Git cannot be installed, the TeamCode installation still continues. On a machine without internet access, install Git beforehand

### 2.2 Start with the model server: Windows

1. Copy the `scripts/windows` folder to a folder on the Windows side
2. In that folder, create `settings.local.ps1` with the paths on this PC

```powershell
$Server  = "C:\llama.cpp\llama-server.exe"
$CudaDll = "C:\llama.cpp"
$Model   = "D:\models\Muse-Glimmer-1.5-30B-INT4-Q4_K.gguf"
```

3. Double-click `start-teamcode.cmd`. It starts the model server and the containers, copies the API key to the clipboard and opens the web interface
4. To stop, use `stop-teamcode.cmd`

- `settings.ps1` lists everything you can set
- If the main AI and every AI teammate use another AI, only TeamCode starts and the model server stays off

### 2.3 Start with the model server: Mac

```bash
~/teamcode/mac/start-teamcode.command
~/teamcode/mac/stop-teamcode.command
```

- First install [oMLX](https://omlx.ai) and download a model in MLX format
- 24 GB of free memory is needed (`NEED_GB` in `settings.sh`). With less, the tool stops with `Not enough memory`. Unload models in other programs such as the oMLX app and try again
- `Model folder not found`: download the model or set `MODEL_PATH` to the real folder. To work without it, connect another AI with `~/teamcode/teamcode.sh ai`
- If the main AI and all AI teammates use other AIs, only TeamCode starts and the model server stays off. To use a model already loaded in the oMLX app, see [6.2](#62-prepare-a-local-ai)
- When it is ready, the API key is on the clipboard. Press `Cmd+V` in the web interface
- Set the model folder and port in `~/teamcode/mac/settings.sh`. The folder name in `MODEL_PATH` must match `model.name` in `~/teamcode/config/site.yaml`
- Run the commands in Terminal. To double-click them in Finder, you have to allow them in the macOS security settings
- LoRA is not supported on a Mac

### 2.4 Use a model server you already run as the default

This works only for servers with a `/health` address, such as llama-server. For Ollama, LM Studio or vLLM, use number 2 in [6.1](#61-choose-a-service). Set it when you first install.

```bash
TEAMCODE_LLM_URL=http://<address>:<port> TEAMCODE_LLM_KEY=<key> scripts/pc-setup.sh
```

- To change it later, edit `TEAMCODE_LLM_URL` and `TEAMCODE_LLM_KEY` in `~/teamcode/.env`, then run `teamcode.sh up`
- Leave `/v1` out of the address. For a server on the same PC, use `host.docker.internal` instead of `127.0.0.1`

### 2.5 Connect VS Code

1. Extensions view → `...` → Install from VSIX → `vscode-extension/team-code-0.2.3.vsix`
2. F1 → `Team Code: Connect to server` → `http://127.0.0.1:18000` → enter the API key
3. Show the API key with `~/teamcode/teamcode.sh key`. This is the key for TeamCode, not for an AI service
4. If a message says that the main AI is not connected, choose `AI Connection Settings`

- If you open folders in WSL, repeat step 1 in the WSL window
- On your first question, the extension downloads the OpenCode program from this server

## 3. Server installation

### 3.1 Prepare the images

```bash
git clone https://github.com/essetest/teamcode.git teamcode-src
cd teamcode-src
scripts/build-images.sh
```

- On a network without internet access, use an [offline bundle](#7-offline-bundle) instead, and replace `deploy/teamcode.sh` below with `./teamcode.sh` in the bundle folder
- Use a normal account. Add it to the `docker` group and log in again. This account has the same power as the server administrator

### 3.2 Install and start

VPN only (default)

```bash
sudo deploy/teamcode.sh setup --vpn 10.8.0.0/24 --bind 10.8.0.1 --name teamcode.internal --profiles gpu,embed,git
```

Direct access

```bash
sudo deploy/teamcode.sh setup --access direct --name teamcode.example.com --allow 203.0.113.0/24 --profiles gpu,embed,git
```

Start and check

```bash
/srv/teamcode/teamcode.sh up
/srv/teamcode/teamcode.sh ai          # choose an AI (required). See section 6
/srv/teamcode/teamcode.sh status      # check for Main AI: connected
/srv/teamcode/teamcode.sh web         # address and port of the web interface
/srv/teamcode/teamcode.sh key
```

| Option | Meaning |
| --- | --- |
| `--access` | `vpn` (default) or `direct`. See [section 4](#4-connection-modes) |
| `--vpn` | VPN only: the VPN networks to accept. Separate several with commas |
| `--allow` | Direct access: the networks to accept. Without it, every address is accepted |
| `--bind` | The address of this server that accepts connections. Required for VPN only. For direct access the default is all addresses (0.0.0.0) |
| `--name` | The domain developers connect to. Direct access also accepts an IP address |
| `--profiles` | Extra services: `gpu` (model server), `embed` (semantic search), `rerank` (reranking), `git` (built-in Git) |
| `--git` | Where the source code is, without being asked. See [2.1.1](#211-choose-where-your-source-code-is) |
| `--install-git` | Installs Git on this machine without asking, if it is missing. See [2.1.2](#212-git-check-and-installation) |

- With `gpu`, `embed` or `rerank`, put the model files in `/srv/teamcode/models`. Their names must match `CODE_MODEL`, `EMBED_MODEL` and `RERANK_MODEL` in `.env`
- Leave out `git` if you already have a Git server
- If your network overlaps 172.31.240.0/24, put `TEAMCODE_SUBNET=172.31.250` in the setup environment, for example `sudo TEAMCODE_SUBNET=172.31.250 deploy/teamcode.sh setup ...`
- Set the time zone the same way with `TEAMCODE_TZ=<time zone>`. The default is Asia/Seoul

### 3.3 Open ports

| Purpose | Server | PC |
| --- | --- | --- |
| Web interface, API, Git, MCP | 443 | 18000 |
| Development-server VS Code (browser) | 8443 | 18443 |
| Development-server VS Code (SSH, one per developer) | From 2201 | From 2201 |

To change the first two, set `TEAMCODE_PORT` and `TEAMCODE_IDE_PORT` in the setup environment.

### 3.4 Install folder

| Path | Contents | Back up |
| --- | --- | --- |
| `.env`, `secrets.env` | Connection mode, database password, the encryption key for AI service keys, messenger tokens | Required |
| `config/site.yaml` | Settings that differ from the defaults | Required |
| `key` | API key of the first administrator | Required |
| `tls/` | Certificate and private key | Required |
| `data/` | Repository copies, work folders, dependencies | Can be recreated |
| `models/lora/` | LoRA files | Required if used |

- The know-how database and the developers' home folders are Docker volumes. They survive upgrades
- To list every setting: `teamcode.sh admin config-show`

## 4. Connection modes

### 4.1 Comparison

| Item | VPN only `vpn` (default) | Direct access `direct` | This PC only `local` |
| --- | --- | --- | --- |
| For | Teams connected through a VPN | Teams connecting over an office network or the internet without a VPN | The PC it is installed on |
| Listens on | The server's VPN address | All addresses, or `--bind` | 127.0.0.1 |
| Accepts | The VPN networks | Every address, or `--allow` | That PC |
| Encryption | HTTPS | HTTPS | HTTP |

- API keys, repository permissions and human approval work the same in every mode
- The proxy, the gateway and the SSH server of the development-server VS Code each check the address
- Only IPv4 addresses are supported

### 4.2 Show and change the mode

```bash
teamcode.sh access                                                               # show the current mode
teamcode.sh access direct --name teamcode.example.com                            # direct access from every address
teamcode.sh access direct --name teamcode.example.com --allow 192.168.0.0/16     # direct access from these networks only
teamcode.sh access vpn --vpn 10.8.0.0/24 --bind 10.8.0.1 --name teamcode.internal
teamcode.sh access local                                                         # back to this PC only. If you get a 403, run scripts/pc-setup.sh again
```

- The change restarts the services at once and keeps know-how and settings
- Without `--name`, the current name is kept. It is required when you change from `local`
- Changing a PC installation to direct access changes its address to `https://<name>:18000`. Connect again from VS Code
- If the address changed and you use the built-in Git server, update the remote address on each developer's PC and run `add-repo` again for each repository that you registered with `add-repo`

### 4.3 Before you use direct access

- If people connect from known places, limit the networks with `--allow`
- Replace the temporary certificate with a trusted one. VS Code refuses the temporary certificate
- In your firewall, open only the ports from 3.3 that you use. Ports opened by Docker bypass ufw rules, so use `--allow` or a firewall outside the server
- Give each person their own API key. When someone leaves or loses a key, run `teamcode.sh admin user-off <name>`
- Docker Desktop (Windows, Mac) replaces the caller's address with an internal one. Leave out `--allow` there and use the operating system's firewall
- Install new versions that contain security fixes. To report a vulnerability, see [SECURITY.md](../../SECURITY.md)

### 4.4 Before you use VPN only

- TeamCode does not include a VPN server. Use your existing VPN
- If the VPN device rewrites addresses (NAT), pass the rewritten network to `--vpn`
- Check that a PC on the VPN can connect, and that it cannot after you disconnect the VPN

## 5. Certificates

Setup creates a temporary certificate. Replace it with one from your organization or a public authority.

```bash
cp <certificate> /srv/teamcode/tls/server.crt && cp <private key> /srv/teamcode/tls/server.key
docker restart teamcode-proxy-1
```

- Include the intermediate certificates in the certificate file
- With your organization's own CA, add the CA to the trust list on each developer's PC and restart VS Code
- TeamCode does not renew public certificates. Run the two lines above as the post-renewal command of your renewal tool

## 6. Connect an AI (required)

- Without an AI connection, questions, edits and AI teammate tasks all fail
- You register a connection once, on the server. The web interface, VS Code, the command line and AI teammates all use it
- To check, run `teamcode.sh status` and look for `Main AI: connected`

> **To use cloud AI (Claude, OpenAI, Gemini), OpenRouter or another external OpenAI-compatible API, follow these steps in order**
>
> 1. On the machine where the server is installed, allow sending data outside. Everything is blocked by default
>    - PC installation: `~/teamcode/teamcode.sh external on`
>    - Server installation: `/srv/teamcode/teamcode.sh external on`
> 2. Connect the AI with `teamcode.sh ai`, the `AI connections` screen in the web interface, or `/connect` in the VS Code input box
> 3. While connecting, **allow the projects whose code may be sent**. In other projects the AI does not appear in the list
>
> If you use only local AI, skip steps 1 and 3. For details, see [6.3](#63-cloud-ai-openrouter-and-openai-compatible-apis)

### 6.1 Choose a service

Run this on the machine where the server is installed. The PC installer shows the same menu as its last step.

```bash
teamcode.sh ai
```

| No. | Service | What you need | Data sent outside |
| --- | --- | --- | --- |
| 1 | Local AI installed on this server (the default model server) | The model server in [6.6](#66-the-default-model-server) running | No |
| 2 | Another local AI: Ollama, LM Studio, vLLM, llama.cpp or an in-house AI server | Its address. See [6.2](#62-prepare-a-local-ai) | No |
| 3 | Cloud AI: Claude, OpenAI or Gemini | An API key. See [6.3](#63-cloud-ai-openrouter-and-openai-compatible-apis) | Yes |
| 4 | OpenRouter | An API key | Yes |
| 5 | Any other OpenAI-compatible API | An `https` address and an API key | Yes |

After you choose a number:

1. Choose the service, then enter its address and API key. The key is not shown while you type
2. Choose a model from the list the service returns. It shows 20 at a time: `n` for the next page, `p` for the previous page. You can enter a number from any page, or a word to search for. `a` goes back to the full list
3. TeamCode tests the model by asking for a reply and a tool call. A model that cannot call tools can answer questions, but edits may fail
4. Choose who uses it: the main AI, the know-how AI or an AI teammate
5. For an external service, choose the repositories it may receive

- If you press Enter without choosing a model, only the connection is saved. You can choose the model later in the web interface, in VS Code or with `teamcode.sh ai`
- If the main AI is not connected, the web interface opens the `AI connections` screen right after you sign in

### 6.2 Prepare a local AI

| Program | Address | How to run it |
| --- | --- | --- |
| Ollama | `http://localhost:11434/v1` | Set a context length of at least 64000: `OLLAMA_CONTEXT_LENGTH=64000 ollama serve`. The default depends on GPU memory and can be as low as 4096, which is too small for coding |
| LM Studio | `http://localhost:1234/v1` | Start the server on the Developer screen. Set the context length when you load the model |
| oMLX app (Mac) | `http://localhost:<port>/v1` | Load the model and start the server in the app, then choose the in-house AI server entry. Check the port in the app (1234 on our test Mac, which LM Studio also uses). Press Enter if it has no key |
| vLLM | `http://localhost:8000/v1` | `--enable-auto-tool-choice --tool-call-parser <value for your model>` |
| llama.cpp | `http://localhost:8080/v1` | `llama-server --jinja -c <context length>` |
| In-house AI server | `http://<address>:<port>/v1` | Must support the OpenAI-compatible API and tool calls |

- `localhost` means the machine where the TeamCode server is installed, not a developer's PC
- On a Linux server, TeamCode connects from a container, so the model program must listen on more than `127.0.0.1`. For example, use `OLLAMA_HOST=0.0.0.0` or `--host 0.0.0.0`, and block outside access with a firewall
- Docker Desktop on Windows and Mac can also reach programs that listen on `127.0.0.1`
- For a model server on another machine, enter its address on the internal network
- TeamCode refuses a public IP address for a local AI. If your organization uses a public range internally, add it to `config/site.yaml` and run `teamcode.sh up`

```yaml
external:
  internal_networks: [203.0.113.0/24]
```

### 6.3 Cloud AI, OpenRouter and OpenAI-compatible APIs

Nothing is sent outside by default. If you choose 3, 4 or 5 in `teamcode.sh ai`, it first asks whether to allow external services.

```bash
teamcode.sh external          # current state
teamcode.sh external on       # allow. Only the server administrator can do this
teamcode.sh external off      # block again. Connections are kept but cannot be used
```

| Service | Where to get an API key |
| --- | --- |
| Claude | platform.claude.com |
| OpenAI | platform.openai.com |
| Gemini | aistudio.google.com |
| OpenRouter | openrouter.ai |

You choose what each connection may receive. The AI cannot be used in a repository you have not allowed.

| Target | Web: `AI connections` → the connection → `What may be sent outside` | Command |
| --- | --- | --- |
| Repositories in a project | Choose the project | `teamcode.sh ai allow <connection> --projects <project>` |
| Other repositories and personal folders | `Repositories outside any project and personal folders` | `teamcode.sh ai allow <connection> --others on` |

- Instructions, code, know-how and rules from the allowed repositories are sent to the service
- Controls: passwords and keys are masked, requests with the phrases you specify are blocked, each user has a daily limit, and every transfer is logged (`Sent outside` in the web interface)
- The server needs internet access. On a closed network, use only 1 and 2

### 6.4 The main AI, the know-how AI and the AI for each teammate

There are two roles:

- Know-how AI: creates and finds the team's know-how. A small model inside the TeamCode server can do this
- Development AI: writes and analyzes code and does the work of AI teammates. It can run on a separate GPU server, in the cloud or behind an API. The main AI is the development AI used by default

On a small network, leave the know-how AI unset. The main AI then does both jobs.

| Who | Used for | If you do not set it |
| --- | --- | --- |
| Main AI | Questions, VS Code chat and tasks with no assignee | The default model server |
| Know-how AI | Extracting and summarizing know-how, answering know-how questions | Same as the main AI |
| AI teammate (runs on the server or works in VS Code) | Tasks assigned to that teammate | Same as the main AI |
| AI teammate (external AI program) | Claude Code, Codex and similar programs do the work themselves | Choose it in that program |

| Where | How |
| --- | --- |
| Web | `AI connections` → `Change` next to the main AI, the know-how AI or a teammate |
| VS Code | In the input box: `/ai` (status and changes), `/connect` (new connection), `/models` (choose the model for the chat). F1 → `Team Code: AI Connection Settings` also works |
| Command line | The commands below |

```bash
teamcode.sh ai status                                     # who uses which AI
teamcode.sh ai add ollama --no-key                        # register a connection. Names: teamcode.sh ai services
teamcode.sh ai add openrouter                             # asks for the key
teamcode.sh ai models openrouter <word to search for>
teamcode.sh ai test openrouter <model>
teamcode.sh ai use main ollama <model> --context 64000
teamcode.sh ai use <AI teammate> openrouter <model>
teamcode.sh ai use <AI teammate> main                     # same as the main AI again
teamcode.sh ai use main local                             # back to the default model server
teamcode.sh ai use knowhow ollama <model>                 # choose a separate know-how AI
teamcode.sh ai use knowhow main                           # the main AI does this job too
teamcode.sh ai remove openrouter
```

- Only administrators can change connections. Other users can only see the status
- `--context` is the maximum number of input tokens. If it is larger than the real context length of the model server, long tasks fail. It is filled in automatically when the service reports it
- The length a model reports can be more than your memory allows. On a 48 GB Mac, Qwen4-35B was filled in as 1,048,576, so we tested with `--context 65536`
- If the know-how AI is an external service and the repository may not be sent to it, TeamCode does not switch to the main AI. It only lists the cases it found, and does not collect key points or write summaries
- The same applies when the know-how AI cannot be reached. Know-how is still saved and searched without an AI
- To keep know-how inside a closed network, use a local AI as the know-how AI
- To add a model that developers can choose in VS Code: `teamcode.sh ai use offer <connection> <model>`
- From the command line on a developer's PC: `teamcode login <server address>`, then `teamcode ai`

### 6.5 How keys are stored

- API keys are encrypted in the server database. They are never stored on developers' PCs or in VS Code
- The encryption key is `TEAMCODE_SECRET_KEY` in `secrets.env`. `teamcode.sh up` creates it. If you change or delete it, you have to enter every API key again
- To change a key, choose the connection under `AI connections` in the web interface, or run `teamcode.sh ai edit <connection> --key`
- Writing keys such as `OPENROUTER_API_KEY` directly in `secrets.env` still works

### 6.6 The default model server

This is the model server that menu item 1 uses. You set its address during installation and can change it in `.env`.

| Method | Settings |
| --- | --- |
| Model container on this server | `--profiles gpu` in setup. In `.env`: `CODE_MODEL`, `CODE_GPU`, `SLOTS` (parallel requests), `CTX` (total context) |
| llama-server on another server | `TEAMCODE_LLM_URL` and `TEAMCODE_LLM_KEY` in `.env`. Leave out `gpu` |
| Model server on a PC | Sections 2.2 to 2.4 |

- Set `model.max_context` in `config/site.yaml` to `CTX` ÷ `SLOTS`
- Set the values for your model under `model` in `site.yaml` (temperature, top_p, top_k, reasoning_effort, label)
- The connection to a model on another server is plain HTTP. Use a private network or add TLS
- To add semantic search later: add `embed` to `COMPOSE_PROFILES` in `.env`, set `embed.enabled: true` in `site.yaml`, run `teamcode.sh up`, then `teamcode.sh admin index --full`

Tested models

| Purpose | Hugging Face repository | File |
| --- | --- | --- |
| Code (Windows) | meta-models/Muse-Glimmer-1.5-30B-GGUF | Muse-Glimmer-1.5-30B-INT4-Q4_K.gguf |
| Code (Mac) | mlx-community/Muse-Glimmer-1.5-30B-oQ4e | The whole folder |
| Semantic search | gpustack/bge-m3-GGUF | bge-m3-Q8_0.gguf |

The server default is Qwen3.8-27B-UD-Q4_K_M.gguf from unsloth/Qwen3.8-27B-GGUF. It has not been tested on a real GPU yet.

### 6.7 Connection problems

| Message | What to do |
| --- | --- |
| `Main AI: not connected` | Choose a service with `teamcode.sh ai`. If you use the default model server, check `teamcode.sh logs llm`. On Windows, see `state\llama.err.log`. On a Mac, see `~/teamcode/mac/state/omlx.log`. If memory is short, reduce `SLOTS` or `CTX` |
| `Connection failed` | Check that the model program is running and that the port and `/v1` are right. On Linux, check that it listens on `0.0.0.0` |
| `no tool calling` | Check how you run the program (6.2), or choose a model that supports tool calls |
| Response 401 or 403 | Check the API key, the billing status and your access to the model |
| `External AI connections are off` | `teamcode.sh external on` |
| `Repositories that cannot use this` | Add the project to the allowed transfers of that connection |
| Context length errors in long tasks | Raise the context length of the model server, or set `--context` to the real value |
| `key must be entered again` | `TEAMCODE_SECRET_KEY` has changed. Enter the key of each connection again |

## 7. Offline bundle

### 7.1 Create it (on a PC with internet access)

```bash
gpg --quick-gen-key "teamcode-release" ed25519 sign 2y          # once
gpg --armor --export teamcode-release > teamcode-pub.asc       # deliver separately from the bundle
SIGN_KEY=teamcode-release scripts/make-bundle.sh ~/teamcode-bundle --build --models --with git,gpu,embed
scripts/fetch-debs.sh ~/teamcode-debs                          # only if the server has no Docker
```

| Option | Effect |
| --- | --- |
| `--build` | Rebuilds the images. Required after source changes |
| `--models` | Includes the default models (about 18 GB) |
| `--with git,gpu,embed` | Includes the images for the Git server, GPU model server and semantic search |

- Build on the same CPU type as the server. A bundle made on an Apple Silicon Mac cannot be installed on a regular amd64 server
- Prepare these yourself: the NVIDIA driver and Container Toolkit, and the VS Code installer
- To include language extensions in the development-server VS Code, put the VSIX files in `deploy/images/extensions` and use `--build`. Check the license of each extension
- If you pass a bundle to another organization, read section 4 of [THIRD-PARTY-NOTICES.md](../../THIRD-PARTY-NOTICES.md)

### 7.2 Verify and install it

```bash
sudo apt-get install -y ./teamcode-debs/*.deb                  # only if Docker is missing
cd <bundle folder>
./verify.sh <separately delivered folder>/teamcode-pub.asc
sudo ./teamcode.sh setup --vpn 10.8.0.0/24 --bind 10.8.0.1 --name teamcode.internal --profiles gpu,embed,git
/srv/teamcode/teamcode.sh up
```

- Expected output: `Good signature` and `Checked: all files match`
- Stop if you see `FAILED`, an unlisted file or a signature error

## 8. Upgrade and roll back

PC (internet needed, 0.3.0.8 or later)

```bash
~/teamcode/teamcode.sh update --check   # only check for a new version
~/teamcode/teamcode.sh update           # check, download, build images, back up, switch, check the result
```

- It works the same whether you got the source with `git clone` or as an archive. The source folder is not needed
- It starts after you type `yes`. To skip the question, add `--yes`
- Building the images takes several minutes, and you can keep using the current version meanwhile. The server stops only while the version is switched, after the backup
- If something fails before the switch, nothing is changed. If the switch fails or you press `Ctrl+C` during it, the previous version and database are restored automatically
- The backup is in `~/teamcode/backups/<date>`. It contains passwords and keys
- To return to the previous version: `~/teamcode/teamcode.sh rollback`
- It also works while TeamCode is stopped. The server is running when the update ends
- The download is compared with `SHA256SUMS` from the release. This detects damaged files, but it is not a signature check
- TeamCode looks for a new version only when you run this command. It never connects on its own
- The new source is in `~/teamcode/source`, and sources downloaded earlier are removed. Images of older versions are kept for rollback. To remove ones you no longer need: `docker image rm teamcode-server:<version> teamcode-proxy:<version> teamcode-ide:<version>`

Coming from 0.3.0.7 or earlier: the `update` command does not exist there yet, so run this once from the new source. It backs up and restores in the same way

```bash
git pull                 # with an archive: unpack the new release into a new folder and go there
scripts/pc-setup.sh
```

- If the source is older than the installed version, it stops without changing anything

Server

```bash
teamcode.sh upgrade <new bundle folder>   # bundle made as in 7.1. Verifies, loads images, backs up, switches, checks
teamcode.sh rollback                      # return to the previous version, keep the current know-how
teamcode.sh rollback --restore-db         # also restore the database from just before the upgrade
```

- If the new version fails to start, the previous version and database are restored automatically
- `.env` and `config/site.yaml` are kept. A server upgraded from 0.1.0 stays in VPN-only mode
- If the VS Code extension has a new version, install the new VSIX. `update` shows where the file is when it ends
- On Windows, copy `scripts/windows` to the Windows side again. `settings.local.ps1` stays as it is
- Right after upgrading from 0.1.5 or earlier, run `teamcode.sh up` once. It creates the encryption key for AI service keys
- Before going back to 0.1.5 or earlier, run `teamcode.sh ai use main local`. Older versions cannot use connections registered in the menus
- When you upgrade from 0.2.1.6 or earlier, three database tables for collaboration are added automatically. No other setting is needed
- When you upgrade from 0.2.1.5 or earlier, the verification images must be built again. `scripts/pc-setup.sh` and bundles made with `--build` include this
- Rolling back to a version older than 0.1.0 turns off the AI teammates' access keys automatically

## 9. Back up and restore

```bash
teamcode.sh backup /backup/teamcode            # database, settings, keys, certificates, LoRA, built-in Git
teamcode.sh restore /backup/teamcode/<date>    # replaces the database and built-in Git. Backs up the current state first
```

- For a daily backup, run `crontab -e` and add `0 3 * * * /srv/teamcode/teamcode.sh backup /backup/teamcode`
- Backups contain passwords and keys, so encrypt the backup storage
- Old backups are not deleted automatically
- The home folders of the development-server VS Code are not included

## 10. Troubleshooting

| Symptom | What to do |
| --- | --- |
| 403 (VPN only) | Connect to the VPN. Check the accepted networks with `teamcode.sh access` |
| 403 (direct access) | Check the `--allow` networks. `teamcode.sh logs proxy` shows the caller's address |
| 502 | `teamcode.sh logs gateway` |
| Certificate error in VS Code | See [section 5](#5-certificates) |
| Main AI not connected, or no reply from the model | [6.7](#67-connection-problems) |
| Windows: port 18080 is in use | Set another number as `$LlmPort` in `settings.local.ps1`. Use the same number in `TEAMCODE_LLM_URL` in `~/teamcode/.env`, then run `teamcode.sh up` |
| Windows: the API key was not copied | Unlock the screen and try again, or run `~/teamcode/teamcode.sh key` in WSL |
| Mac: model returns 404 | Compare `model.name` in `site.yaml` with the model folder name |
| Mac: an image download hangs with no progress | Docker may be waiting for its login helper. Press `Ctrl+C`, download without a login using `DOCKER_CONFIG=$(mktemp -d) docker pull <the image>`, then run the command again |
| Work stays in the queue | `teamcode.sh logs worker runner` |
| A task stops with `Maven files missing on the check server` | Push a `pom.xml` with the dependencies you need, select `Update now` in `Repositories`, then request the task again |
| Dependencies cannot be collected | Check the network or your Maven repository, then run `teamcode.sh admin repo-warm <repository>` |
| OpenCode does not start | The built-in engine takes over. The Team Code output channel in VS Code shows the cause |

## 11. Uninstall

| Method | Removed | Kept |
| --- | --- | --- |
| Programs only (default) | Containers and images | Know-how DB, settings, API keys, backups and models. Install again to continue where you left off |
| `--all` | All of the above, plus the know-how DB, settings, keys, the built-in Git server, home folders of VS Code on the server, and the backups and models in the install folder | Nothing |

On a PC, run this in the source folder. It also works for 0.2.1 and earlier.

```bash
scripts/pc-setup.sh --uninstall
scripts/pc-setup.sh --uninstall --all --backup ~/teamcode-backup      # keep a backup, then remove everything
```

On a server:

```bash
/srv/teamcode/teamcode.sh uninstall
sudo /srv/teamcode/teamcode.sh uninstall --all --backup /backup/teamcode
```

- It asks before removing anything: type `yes` for the default, or `delete` for `--all`. `--all` without `--backup` cannot be undone
- If the backup fails, nothing is removed. The backup contains passwords and keys, but not models or VS Code home folders
- Containers, volumes and images of other programs are not touched. If another TeamCode installation exists on the same machine, the images are kept
- These shared images stay: `pgvector/pgvector`, `node:22`, `maven`, `ghcr.io/ggml-org/llama.cpp`, `gitea/gitea`. If no other program uses them, remove them with `docker image rm <image>`. `docker builder prune` clears the build cache of every program
- Windows: run `stop-teamcode.cmd` first. Delete your copy of the `scripts/windows` folder and the model files yourself
- Mac: the model server is stopped automatically. Delete oMLX and the model files yourself
- VS Code extension: `code --uninstall-extension teamcode.team-code`. If you installed it in a WSL window, run this in the WSL terminal too
- Delete the source folder yourself
