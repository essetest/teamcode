# TeamCode installation manual

**English** | [日本語](../ja/install.md) | [한국어](../ko/install.md) · [All documents](../../README.md#documentation)

- Replace anything in `<angle brackets>` with your own value
- `teamcode.sh` means `<install folder>/teamcode.sh`. The default install folder is `~/teamcode` on a PC and `/srv/teamcode` on a server
- Commands print their output in Korean. This manual quotes the Korean text where you need to recognize it

## 1. Choose an installation

| Purpose | Method | Who can connect |
| --- | --- | --- |
| Personal use, evaluation | [PC installation](#2-pc-installation-windows-mac) | That PC only |
| Team with a VPN | [Server installation](#3-server-installation), VPN only | The VPN network |
| Team without a VPN | [Server installation](#3-server-installation), direct access | Everyone, or the networks you allow |
| Network without internet access | [Offline bundle](#7-offline-bundle), then server installation | Either of the two modes above |

### Requirements

| Target | Requirements |
| --- | --- |
| Windows PC | WSL2 with Ubuntu, Docker Desktop with WSL integration enabled, 20 GB of free disk space. For local models, an NVIDIA GPU with 24 GB or more |
| Mac | Apple Silicon, Docker Desktop, 40 GB of free disk space including the model. For a 30B model, 48 GB of memory and oMLX. Intel Macs are not supported |
| Server | Ubuntu 24.04, Docker with the Compose plugin. For local models, an NVIDIA GPU and the NVIDIA Container Toolkit |
| All | VS Code 1.106 or later, Git |

All server programs run in Docker containers. The one exception is the model server on a Mac, which runs directly on macOS because containers cannot use the Mac GPU.

## 2. PC installation (Windows, Mac)

### 2.1 Install

```bash
git clone https://github.com/essetest/teamcode.git
cd teamcode
scripts/pc-setup.sh --embed
```

- On Windows, run it in a WSL Ubuntu terminal. On a Mac, run it in Terminal
- `--embed` downloads the semantic search model (635 MB) and turns it on. You can add it later with the same command
- The script builds the images, creates the settings, starts TeamCode and checks the connection. Running it again keeps your settings and know-how
- `모델 서버: 연결 안 됨` (model server: not connected) is normal until you start the model server
- To apply source changes: `scripts/pc-setup.sh --rebuild`
- If port 18000 is in use: `TEAMCODE_PORT=<other port> scripts/pc-setup.sh`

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

`settings.ps1` lists everything you can set.

### 2.3 Start with the model server: Mac

```bash
~/teamcode/mac/start-teamcode.command
~/teamcode/mac/stop-teamcode.command
```

- First install [oMLX](https://omlx.ai) and download a model in MLX format
- Set the model folder and port in `~/teamcode/mac/settings.sh`. The folder name in `MODEL_PATH` must match `model.name` in `~/teamcode/config/site.yaml`
- Run the commands in Terminal. To double-click them in Finder, you have to allow them in the macOS security settings
- LoRA is not supported on a Mac

### 2.4 Use a model server you already run

Any server with an OpenAI-compatible API and a `/health` address works. Set it when you first install.

```bash
TEAMCODE_LLM_URL=http://<address>:<port> TEAMCODE_LLM_KEY=<key> scripts/pc-setup.sh
```

- To change it later, edit `TEAMCODE_LLM_URL` and `TEAMCODE_LLM_KEY` in `~/teamcode/.env`, then run `teamcode.sh up`
- Leave `/v1` out of the address. For a server on the same PC, use `host.docker.internal` instead of `127.0.0.1`

### 2.5 Connect VS Code

1. Extensions view → `...` → Install from VSIX → `vscode-extension/team-code-0.1.5.vsix`
2. F1 → `Team Code: 서버 연결` (Connect to server) → `http://127.0.0.1:18000` → enter the API key
3. Show the API key with `~/teamcode/teamcode.sh key`

- If you open folders in WSL, repeat step 1 in the WSL window
- On your first question, the extension downloads the OpenCode program from this server

## 3. Server installation

### 3.1 Prepare the images

```bash
git clone https://github.com/essetest/teamcode.git
cd teamcode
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
/srv/teamcode/teamcode.sh status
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
| `.env`, `secrets.env` | Connection mode, database password, external AI keys, messenger tokens | Required |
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
- If the address changed and you use the built-in Git server, update the remote address on each developer's PC and run `add-repo` again for each repository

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

## 6. Connect a model

### 6.1 Local models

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

### 6.2 External AI services (optional)

Nothing is sent outside by default. You have to do all three steps to connect a service.

1. Enter the keys you need in `secrets.env`: `OPENROUTER_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` or `GEMINI_API_KEY`
2. Add this to `config/site.yaml` and run `teamcode.sh up`

```yaml
external:
  enabled: true
  default_allow: [openrouter]     # only to allow it for repositories without a project and for personal folders too
```

3. Register the model and allow it for a project

```bash
teamcode.sh admin version-add <display name> --base <model name at the service> --provider openrouter --context 200000 --offer
teamcode.sh admin project-set <project> --repos <repository1> <repository2> --allow-external openrouter
```

- The code, know-how and rules for each request are sent to the service
- Controls: passwords and keys are masked, requests with the phrases you specify are blocked, each user has a daily limit, and every transfer is logged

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

- Expected output: `Good signature` and `확인 완료: 전체 파일 일치` (verified: all files match)
- Stop if you see `FAILED`, an unlisted file or a signature error

## 8. Upgrade and roll back

PC

```bash
git pull
scripts/pc-setup.sh
```

Server

```bash
teamcode.sh upgrade <new bundle folder>   # bundle made as in 7.1. Verifies, loads images, backs up, switches, checks
teamcode.sh rollback                      # return to the previous version, keep the current know-how
teamcode.sh rollback --restore-db         # also restore the database from just before the upgrade
```

- If the new version fails to start, the previous version and database are restored automatically
- `.env` and `config/site.yaml` are kept. A server upgraded from 0.1.0 stays in VPN-only mode
- Install the new VSIX in VS Code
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
| Model server not connected | `teamcode.sh logs llm`. On Windows, see `state\llama.err.log`. On a Mac, see `~/teamcode/mac/state/omlx.log`. If memory is short, reduce `SLOTS` or `CTX` |
| Windows: port 18080 is in use | Set another number as `$LlmPort` in `settings.local.ps1`. Use the same number in `TEAMCODE_LLM_URL` in `~/teamcode/.env`, then run `teamcode.sh up` |
| Windows: the API key was not copied | Unlock the screen and try again, or run `~/teamcode/teamcode.sh key` in WSL |
| Mac: model returns 404 | Compare `model.name` in `site.yaml` with the model folder name |
| Mac: an image download hangs with no progress | Docker may be waiting for its login helper. Press `Ctrl+C`, download without a login using `DOCKER_CONFIG=$(mktemp -d) docker pull <the image>`, then run the command again |
| Work stays in the queue | `teamcode.sh logs worker runner` |
| Dependencies cannot be collected | Check the network or your Maven repository, then run `teamcode.sh admin repo-warm <repository>` |
| OpenCode does not start | The built-in engine takes over. The Team Code output channel in VS Code shows the cause |
