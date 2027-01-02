# TeamCode 설치 매뉴얼

[English](../en/install.md) | [日本語](../ja/install.md) | **한국어** · [문서 목록](../../README.ko.md#문서)

- 명령의 `<꺾쇠>`: 실제 값으로 변경
- `teamcode.sh`: `<설치 폴더>/teamcode.sh`. 설치 폴더 기본값은 PC `~/teamcode`, 서버 `/srv/teamcode`

## 1. 설치 방법 선택

| 용도 | 방법 | 접속 범위 |
| --- | --- | --- |
| 개인 사용, 시험 | [PC 설치](#2-pc-설치-windows-mac) | 그 PC 안에서만 |
| 팀 사용, VPN 있음 | [서버 설치](#3-서버-설치) + VPN 전용 | VPN 대역만 |
| 팀 사용, VPN 없음 | [서버 설치](#3-서버-설치) + 일반 접속 | 전체 또는 지정한 대역 |
| 인터넷이 없는 폐쇄망 | [반입 묶음](#7-폐쇄망용-반입-묶음) → 서버 설치 | 위 두 방식 중 선택 |

### 최소 환경

외부 AI 또는 다른 장비의 모델 서버에 연결하는 경우. GPU 불필요

| 항목 | Linux 서버 | Windows PC | Mac |
| --- | --- | --- | --- |
| 운영체제 | Ubuntu 24.04 LTS (64비트 x86) | Windows 11 23H2 이상 Pro·Enterprise·Education, WSL 2.1.5 이상 + Ubuntu 24.04 | Apple Silicon(M1 이상). macOS 최신 버전과 직전 2개 버전 |
| Docker | Docker Engine, Compose 플러그인 | Docker Desktop, WSL 연동 켜기 | Docker Desktop |
| CPU | 4코어 | 4코어, 가상화 켜기 | 기본 사양. Docker Desktop에 CPU 4개 이상 할당 |
| 메모리 | 8GB | 16GB | 16GB. Docker Desktop에 8GB 할당 |
| 여유 디스크 | 40GB SSD | 40GB SSD | 40GB |

- 공통: Git(없으면 설치 도구가 설치), VS Code 1.106 이상, 최초 설치 때 인터넷 연결 ([반입 묶음](#7-폐쇄망용-반입-묶음)은 불필요)
- 위 최소 사양은 1~3명 기준. 10명 정도의 팀은 8코어, 메모리 32GB, SSD 200GB 권장
- CPU 4개 미만: 코드 검증 컨테이너가 시작되지 않음. `config/site.yaml`의 `sandbox.cpus`를 CPU 수 이하로 변경
- Linux 8GB 장비와 메모리 16GB PC(WSL은 기본으로 절반인 8GB 사용): 코드 검증이 메모리를 모두 쓰지 않도록 `config/site.yaml`에 아래 내용 추가 → `teamcode.sh up`. Mac 새 설치는 자동 적용. 같은 이름의 항목이 이미 있으면 그 안에서 수정

```yaml
sandbox:
  concurrency: 1
  memory: 4g
```

모델을 같은 장비에서 실행하는 경우 (27~30B 4비트 모델 기준, 위 표에 추가)

| 항목 | Linux 서버 | Windows PC | Mac |
| --- | --- | --- | --- |
| GPU | NVIDIA 24GB 이상, Container Toolkit | NVIDIA 24GB 이상 | 내장 GPU 사용. oMLX 설치 |
| 메모리 | 32GB | 32GB | 48GB (통합 메모리) |
| 여유 디스크 | 80GB SSD | 80GB SSD | 80GB |

- GPU 24GB는 1명씩 사용, 문맥 65536 기준. Linux 서버는 `.env`에 `SLOTS=1`, `CTX=65536` 지정. 기본값(동시 5명, 문맥 327680)은 더 큰 GPU 필요
- 의미 검색 모델(`--embed`)은 CPU로 실행. 메모리 2GB 추가 권장
- 미지원: Intel Mac, 여러 명이 접속하는 Mac 서버, Windows Server의 Docker Desktop

위 사양의 근거

| 구분 | 내용 |
| --- | --- |
| 측정 (Linux, 0.2.1) | 작업이 없을 때 서버 컨테이너 전체 메모리 약 250MB. 설치 직후 디스크 약 15GB (이미지, 생성 캐시, 소스) |
| 실제 시험한 장비 | Linux 4코어·16GB (GPU 없음). Windows: RTX 5090 32GB·메모리 128GB. Mac: M5 Pro 48GB, Docker 할당 8GB |
| 추정 | 위 장비보다 낮은 사양 전부. 코드 검증 1건의 기본 한도(CPU 4개, 메모리 8GB)와 모델 크기로 계산. 해당 사양의 장비에서는 미시험 |
| 외부 기준 | Windows와 macOS 버전: Docker Desktop 요구 사양 ([Windows](https://docs.docker.com/desktop/setup/install/windows-install/), [Mac](https://docs.docker.com/desktop/setup/install/mac-install/)) |

- 서버측 프로그램은 모두 Docker 컨테이너. 예외: Mac은 컨테이너가 GPU를 쓸 수 없어 모델 서버만 Mac에서 직접 실행

## 2. PC 설치 (Windows, Mac)

### 2.1 설치

```bash
git clone https://github.com/essetest/teamcode.git teamcode-src
cd teamcode-src
scripts/pc-setup.sh --embed
```

- Windows: WSL Ubuntu 터미널에서 실행. Mac: 터미널에서 실행
- 저장소가 비공개인 동안에는 권한이 있는 GitHub 계정 필요. 권한이 없으면 `Repository not found` 또는 404 표시. SSH 키를 등록한 경우: `git clone git@github.com:essetest/teamcode.git teamcode-src`
- `--embed`: 의미 검색 모델(635MB)을 내려받아 사용 설정. 나중에 같은 명령으로 추가 가능
- 자동 처리: 이미지 생성 → 설정 → 시작 → 접속 확인. 여러 번 실행해도 기존 설정과 노하우 유지
- 처음에 언어 선택: 한국어, 영어, 일본어. 지정하려면 `scripts/pc-setup.sh --lang ko`. 나중에 변경: `~/teamcode/teamcode.sh lang en`
- 이 PC의 git 프로그램 확인. 없으면 `git 을 지금 설치할까요?` 표시 → `y` 입력. 상세는 [2.1.2](#212-git-프로그램-확인과-설치)
- 이어서 `소스 코드를 둘 Git 은 어떻게 할까요?` 표시: Git 서버 함께 설치, 외부 Git 연결, 이 PC의 폴더 중 선택. 상세는 [2.1.1](#211-소스-저장소-선택)
- 마지막에 `어떤 AI 에 연결할까요?` 표시: 사용할 AI 선택. 상세는 [6장 AI 연결](#6-ai-연결-필수)
- 설치가 끝나면 웹 화면 주소, 포트, 관리자 키 확인 명령 표시. 다시 보기: `~/teamcode/teamcode.sh web`
- 2.2, 2.3의 모델 서버를 쓰는 경우: Enter로 넘긴 뒤 모델 서버 켜기. 그 전까지 `메인 AI: 연결 안 됨` 표시는 정상
- 로컬 모델 없이 Ollama, LM Studio, 클라우드 AI, OpenRouter만 쓰는 경우: 2.2~2.4 생략
- 소스 변경 후 다시 적용: `scripts/pc-setup.sh --rebuild`
- 18000 포트 사용 중: `TEAMCODE_PORT=<다른 번호> scripts/pc-setup.sh`
- 질문 순서: 언어 → git 설치(없는 경우) → Git 선택 → 관리자의 Git 계정 이름(1번을 고른 경우) → 저장소 메뉴 → AI 선택
- 한 PC에 두 벌 설치: `TEAMCODE_HOME`, `TEAMCODE_PROJECT`, `TEAMCODE_SUBNET`, `TEAMCODE_PORT`를 모두 다른 값으로 지정. 검증용 이미지 `teamcode-sandbox-java`는 함께 쓰므로 나중에 설치한 버전으로 바뀜

### 2.1.1 소스 저장소 선택

| 선택 | 내용 | 미리 지정하는 옵션 |
| --- | --- | --- |
| 1 | 내장 Git 서버를 TeamCode와 함께 설치. 주소는 `<웹 주소>/git/` | `--git builtin` |
| 2 | 이미 쓰는 Git에 연결: GitHub, GitLab, Bitbucket, 사내 Git | `--git external` |
| 3 | 이 장비의 폴더에 있는 Git 저장소 사용 | `--git local:<폴더>` |
| Enter | 나중에 결정. 다시 묻지 않게 하려면 옵션 사용 | `--git later` |

- 질문은 한 번만 표시. 0.2.1.1 이하에서 업데이트한 경우에도 한 번 표시
- 1을 고르면 서버를 켠 뒤 관리자의 Git 계정 이름을 묻고 이어서 저장소 메뉴 표시: 새 저장소 만들기, 소스만 있는 폴더 올리기, 외부 Git 연결
- Git 계정 이름을 입력하면 임시 비밀번호 표시. `<웹 주소>/git/`에 로그인해 비밀번호를 바꾼 뒤부터 clone과 push 가능
- 2, 3을 고르면 서버를 켠 뒤 저장소 등록 메뉴 표시. 모두 Enter로 넘기고 웹 화면의 `저장소 관리`에서 등록 가능
- 나중에 변경: `~/teamcode/teamcode.sh git builtin`, `git external`, `git local <폴더>`. 현재 상태는 `teamcode.sh git`
- 세 방식을 함께 사용 가능. 등록 방법은 [관리 매뉴얼 2장](admin.md#2-저장소와-프로젝트)
- 서버의 `teamcode.sh setup`도 같은 질문과 옵션 사용

### 2.1.2 git 프로그램 확인과 설치

내장 Git 서버와는 별개. 개발자가 저장소를 내려받고 커밋, push할 때 쓰는 프로그램

| 장비 | 설치 방법 |
| --- | --- |
| Linux, WSL | `apt` 또는 `dnf`. 관리자 비밀번호 입력 필요 |
| Windows | WSL의 git과 따로 확인. Windows에서 연 VS Code에 필요. `winget`으로 Git for Windows 설치, 권한 확인 창에서 `예` 선택 |
| Mac | Homebrew가 있으면 `brew install git`, 없으면 Apple 개발자 도구 설치 창 표시 → `설치` |

- `n`을 입력하면 다시 묻지 않음. 나중에 설치: `~/teamcode/teamcode.sh git install`
- 묻지 않고 설치: `scripts/pc-setup.sh --install-git`
- 처음 커밋하기 전에 한 번 설정: `git config --global user.name "이름"`, `git config --global user.email "name@example.com"`
- 설치하지 못해도 TeamCode 설치는 계속 진행. 인터넷이 없는 장비는 git을 미리 설치

### 2.2 모델 서버와 함께 켜기: Windows

1. 소스의 `scripts/windows` 폴더를 Windows 쪽 폴더로 복사
2. 같은 폴더에 `settings.local.ps1`을 만들어 이 PC의 경로 기록

```powershell
$Server  = "C:\llama.cpp\llama-server.exe"
$CudaDll = "C:\llama.cpp"
$Model   = "D:\models\Muse-Glimmer-1.5-30B-INT4-Q4_K.gguf"
```

3. `start-teamcode.cmd` 더블클릭 → 모델 서버, 컨테이너 시작 → API 키를 클립보드에 복사 → 웹 화면 열기
4. 끄기: `stop-teamcode.cmd`

- 지정 가능한 항목 전체: `settings.ps1`
- 메인 AI와 AI 팀원이 모두 다른 AI를 쓰면 모델 서버를 켜지 않고 TeamCode만 시작

### 2.3 모델 서버와 함께 켜기: Mac

```bash
~/teamcode/mac/start-teamcode.command
~/teamcode/mac/stop-teamcode.command
```

- 준비: [oMLX](https://omlx.ai) 설치, MLX 형식 모델 내려받기
- 필요한 여유 메모리: 24GB(`settings.sh`의 `NEED_GB`). 모자라면 켜지 않고 `메모리 부족` 표시. oMLX 앱 등 다른 프로그램에 올린 모델을 내린 뒤 다시 실행
- `모델 폴더 없음` 표시: 모델을 내려받거나 `MODEL_PATH`를 실제 폴더로 변경. 모델 없이 쓰려면 `~/teamcode/teamcode.sh ai`로 다른 AI 연결
- 메인 AI와 AI 팀원이 모두 다른 AI를 쓰면 모델 서버를 켜지 않고 TeamCode만 시작. oMLX 앱에 이미 올린 모델을 쓰는 방법은 [6.2](#62-로컬-ai-준비)
- 켜기가 끝나면 API 키를 클립보드에 복사. 웹 화면에서 `Cmd+V`
- 모델 폴더, 포트: `~/teamcode/mac/settings.sh`. `MODEL_PATH`의 폴더 이름과 `~/teamcode/config/site.yaml`의 `model.name`이 같아야 함
- 터미널에서 실행. Finder 더블클릭은 macOS 보안 설정에서 허용 필요
- LoRA 미지원

### 2.4 이미 실행 중인 모델 서버를 기본 모델 서버로 사용

llama-server처럼 `/health` 주소를 제공하는 서버만 가능. Ollama, LM Studio, vLLM은 [6.1](#61-연결할-서비스-선택)의 2번 사용. 최초 설치 때 지정

```bash
TEAMCODE_LLM_URL=http://<주소>:<포트> TEAMCODE_LLM_KEY=<키> scripts/pc-setup.sh
```

- 설치 후 변경: `~/teamcode/.env`의 `TEAMCODE_LLM_URL`, `TEAMCODE_LLM_KEY` → `teamcode.sh up`
- 주소에 `/v1` 미포함. 같은 PC에서 실행 중인 서버는 `127.0.0.1` 대신 `host.docker.internal` 사용

### 2.5 VS Code 연결

1. 확장 화면 → `...` → VSIX에서 설치 → `vscode-extension/team-code-0.2.4.vsix`
2. F1 → `Team Code: 서버 연결` → `http://127.0.0.1:18000` → API 키 입력
3. API 키 확인: `~/teamcode/teamcode.sh key`. AI 서비스의 키가 아닌 TeamCode 접속 키
4. 메인 AI가 연결되지 않았다는 안내가 나오면 `AI 연결 설정` 선택

- WSL 폴더를 여는 경우: WSL 창에서 1번을 한 번 더 실행
- 첫 질문 때 OpenCode 실행 파일을 이 서버에서 자동으로 내려받음

## 3. 서버 설치

### 3.1 이미지 준비

```bash
git clone https://github.com/essetest/teamcode.git teamcode-src
cd teamcode-src
scripts/build-images.sh
```

- 폐쇄망: 이 단계 대신 [반입 묶음](#7-폐쇄망용-반입-묶음) 사용. 이후 명령의 `deploy/teamcode.sh`를 묶음의 `./teamcode.sh`로 변경
- 설치 계정: 일반 계정을 docker 그룹에 추가 후 재로그인. 이 계정은 서버 관리자와 동등한 권한

### 3.2 설치와 시작

VPN 전용 접속 (기본값)

```bash
sudo deploy/teamcode.sh setup --vpn 10.8.0.0/24 --bind 10.8.0.1 --name teamcode.internal --profiles gpu,embed,git
```

일반 접속

```bash
sudo deploy/teamcode.sh setup --access direct --name teamcode.example.com --allow 203.0.113.0/24 --profiles gpu,embed,git
```

시작과 확인

```bash
/srv/teamcode/teamcode.sh up
/srv/teamcode/teamcode.sh ai          # 사용할 AI 선택 (필수). 6장
/srv/teamcode/teamcode.sh status      # 메인 AI: 연결됨 확인
/srv/teamcode/teamcode.sh web         # 웹 화면 주소와 포트
/srv/teamcode/teamcode.sh key
```

| 옵션 | 의미 |
| --- | --- |
| `--access` | `vpn`(기본값) 또는 `direct`. 상세는 [4장](#4-접속-방식) |
| `--vpn` | VPN 전용: 접속을 허용할 VPN 대역. 여러 개는 쉼표로 구분 |
| `--allow` | 일반 접속: 접속을 허용할 대역. 생략 시 모든 주소 허용 |
| `--bind` | 접속을 받을 이 서버의 주소. VPN 전용은 필수, 일반 접속은 생략 시 모든 주소(0.0.0.0) |
| `--name` | 개발자가 접속할 도메인. 일반 접속은 IP도 가능 |
| `--profiles` | 추가 실행: `gpu`(모델 서버), `embed`(의미 검색), `rerank`(순위 조정), `git`(내부 Git) |
| `--git` | 소스 저장소를 묻지 않고 지정. [2.1.1](#211-소스-저장소-선택) |
| `--install-git` | 이 장비에 git이 없으면 묻지 않고 설치. [2.1.2](#212-git-프로그램-확인과-설치) |

- `gpu`, `embed`, `rerank` 사용 시 모델 파일을 `/srv/teamcode/models`에 저장. 파일 이름은 `.env`의 `CODE_MODEL`, `EMBED_MODEL`, `RERANK_MODEL`과 일치
- 기존 Git 서버 사용 시 `git` 제외
- 사내 주소가 172.31.240.0/24와 겹치는 경우: setup 앞에 `TEAMCODE_SUBNET=172.31.250` 지정
- 시간대: setup 앞에 `TEAMCODE_TZ=<시간대>` 지정. 기본값 Asia/Seoul

### 3.3 열리는 포트

| 용도 | 서버 | PC |
| --- | --- | --- |
| 웹 화면, API, Git, MCP | 443 | 18000 |
| 개발서버 VS Code (브라우저) | 8443 | 18443 |
| 개발서버 VS Code (SSH, 개발자마다 1개) | 2201부터 | 2201부터 |

- 포트 변경: setup 앞에 `TEAMCODE_PORT`, `TEAMCODE_IDE_PORT` 지정

### 3.4 설치 폴더

| 경로 | 내용 | 백업 |
| --- | --- | --- |
| `.env`, `secrets.env` | 접속 방식, DB 암호, AI 서비스 키의 암호화 키, 메신저 토큰 | 필수 |
| `config/site.yaml` | 기본값과 다르게 할 설정 | 필수 |
| `key` | 최초 관리자 API 키 | 필수 |
| `tls/` | 인증서와 개인키 | 필수 |
| `data/` | 저장소 사본, 작업 폴더, 의존성 | 재생성 가능 |
| `models/lora/` | LoRA | 사용 시 필수 |

- 경험 DB와 개발자 홈 폴더: Docker 볼륨. 업그레이드 후에도 유지
- 전체 설정 항목: `teamcode.sh admin config-show`

## 4. 접속 방식

### 4.1 비교

| 항목 | VPN 전용 `vpn` (기본값) | 일반 접속 `direct` | PC 전용 `local` |
| --- | --- | --- | --- |
| 대상 | VPN으로 연결한 팀 | VPN 없이 사내망이나 인터넷으로 접속하는 팀 | 설치한 PC 1대 |
| 받는 주소 | 서버의 VPN 주소 | 모든 주소 또는 `--bind` | 127.0.0.1 |
| 허용 대역 | VPN 대역 | 모든 주소 또는 `--allow` | 그 PC |
| 암호화 | HTTPS | HTTPS | HTTP |

- 어느 방식이든 API 키, 저장소 권한, 사람의 승인 절차는 동일
- 대역 확인 위치: proxy, 게이트웨이, 개발서버 VS Code의 SSH
- 접속 주소는 IPv4만 지원

### 4.2 확인과 변경

```bash
teamcode.sh access                                                               # 현재 방식 확인
teamcode.sh access direct --name teamcode.example.com                            # 일반 접속, 모든 주소 허용
teamcode.sh access direct --name teamcode.example.com --allow 192.168.0.0/16     # 일반 접속, 지정한 대역만
teamcode.sh access vpn --vpn 10.8.0.0/24 --bind 10.8.0.1 --name teamcode.internal
teamcode.sh access local                                                         # PC 전용으로 복귀. 403이 나오면 scripts/pc-setup.sh 재실행
```

- 변경 즉시 다시 시작. 노하우와 설정 유지
- `--name` 생략 시 지금 이름 유지. PC 전용에서 바꿀 때는 필수
- PC 전용 설치를 일반 접속으로 바꾸면 주소가 `https://<이름>:18000`으로 변경. VS Code에서 `서버 연결` 다시 실행
- 주소가 바뀐 경우: 내부 Git은 개발자 PC의 remote 주소 수정, `add-repo`로 등록한 저장소마다 `add-repo` 재실행

### 4.3 일반 접속 사용 시 확인 사항

- 접속 장소가 정해져 있으면 `--allow`로 대역 제한
- 신뢰할 수 있는 인증서로 교체. 임시 인증서는 VS Code 연결 실패 원인
- 방화벽에서 3.3의 포트 중 사용하는 것만 허용. Docker가 연 포트는 ufw 규칙을 거치지 않으므로 `--allow` 또는 서버 밖의 방화벽 사용
- API 키와 비밀번호는 사용자마다 발급. 퇴사·분실 시 `teamcode.sh admin user-off <이름>`
- Docker Desktop(Windows, Mac)은 접속자 주소를 내부 주소로 바꿈. `--allow` 없이 사용하고 운영체제 방화벽으로 제한
- 보안 수정이 포함된 새 버전 적용. 취약점 신고: [SECURITY.md](../../SECURITY.md)

### 4.4 VPN 전용 사용 시 확인 사항

- VPN 서버는 미포함. 기존 VPN 사용
- VPN 장비가 접속자 주소를 바꾸는 경우(NAT): 바뀐 주소 대역을 `--vpn`에 지정
- 확인: VPN 연결 PC에서 접속 성공, VPN 해제 후 접속 실패

## 5. 인증서

- 설치 시 임시 인증서 자동 생성. 조직 인증서 또는 공인 인증서로 교체

```bash
cp <인증서> /srv/teamcode/tls/server.crt && cp <개인키> /srv/teamcode/tls/server.key
docker restart teamcode-proxy-1
```

- 인증서 파일에 중간 인증서까지 포함
- 조직 자체 CA 사용 시: 개발자 PC의 신뢰 목록에 CA 등록 → VS Code 재시작
- 공인 인증서 자동 갱신 기능 없음. 갱신 도구의 완료 후 명령에 위 두 줄 등록

## 6. AI 연결 (필수)

- AI가 연결되지 않으면 질문, 코드 수정, AI 팀원 작업 모두 실패
- 연결은 서버에 한 번만 등록. 웹, VS Code, 명령줄, AI 팀원에 모두 적용
- 확인: `teamcode.sh status`의 `메인 AI: 연결됨`

> **클라우드 AI(Claude, OpenAI, Gemini), OpenRouter, 외부 OpenAI 호환 API를 쓰는 경우: 아래 순서를 지켜야 연결됨**
>
> 1. 서버를 설치한 장비에서 외부 전송 허용. 기본값은 전체 차단
>    - PC 설치: `~/teamcode/teamcode.sh external on`
>    - 서버 설치: `/srv/teamcode/teamcode.sh external on`
> 2. AI 연결: `teamcode.sh ai`, 웹 `AI 연결`, VS Code 입력창의 `/connect` 중 하나
> 3. 연결하면서 **코드를 보내도 되는 프로젝트 허용**. 허용하지 않은 프로젝트에서는 그 AI가 목록에 나오지 않음
>
> 로컬 AI만 쓰면 1번과 3번은 불필요. 자세한 내용은 [6.3](#63-클라우드-ai-openrouter-openai-호환-api)

### 6.1 연결할 서비스 선택

서버를 설치한 장비에서 실행. PC 설치는 마지막 단계에서 같은 메뉴가 자동으로 표시됨

```bash
teamcode.sh ai
```

| 번호 | 서비스 | 준비할 것 | 외부 전송 |
| --- | --- | --- | --- |
| 1 | 이 서버에 설치된 로컬 AI (기본 모델 서버) | [6.6](#66-기본-모델-서버)의 모델 서버 실행 | 없음 |
| 2 | 다른 로컬 AI: Ollama, LM Studio, vLLM, llama.cpp, 사내 AI 서버 | 서버 주소. [6.2](#62-로컬-ai-준비) | 없음 |
| 3 | 클라우드 AI: Claude, OpenAI, Gemini | API 키. [6.3](#63-클라우드-ai-openrouter-openai-호환-api) | 있음 |
| 4 | OpenRouter | API 키 | 있음 |
| 5 | 그 밖의 OpenAI 호환 API (Open API) | `https` 주소, API 키 | 있음 |

번호를 고른 뒤의 순서

1. 서비스 선택 → 주소와 API 키 입력. 키는 입력해도 화면에 표시되지 않음
2. 모델 선택. 20개씩 표시. `n` 다음 쪽, `p` 이전 쪽. 다른 쪽의 번호도 바로 입력 가능. 단어를 입력하면 찾기, `a`는 전체 목록
3. 자동 시험: 답변과 도구 호출 확인. 도구 호출이 안 되는 모델은 질문만 가능하고 코드 수정은 실패할 수 있음
4. 사용할 곳 선택: 메인 AI, 노하우 AI, AI 팀원 중 선택
5. 외부 서비스는 전송을 허용할 저장소 선택

- 모델을 정하지 않고 Enter: 연결만 저장. 나중에 웹 화면, VS Code, `teamcode.sh ai`에서 지정
- 웹 화면은 메인 AI가 연결되지 않은 경우 접속 직후 `AI 연결` 화면 표시

### 6.2 로컬 AI 준비

| 프로그램 | 주소 | 실행 조건 |
| --- | --- | --- |
| Ollama | `http://localhost:11434/v1` | 문맥 길이 64000 이상: `OLLAMA_CONTEXT_LENGTH=64000 ollama serve`. 기본값은 GPU 메모리에 따라 4096까지 작아져 코드 작업에 부족 |
| LM Studio | `http://localhost:1234/v1` | Developer 화면에서 서버 시작. 모델을 올릴 때 문맥 길이 지정 |
| oMLX 앱 (Mac) | `http://localhost:<포트>/v1` | 앱에서 모델을 올리고 서버 켜기. 목록의 `그 밖의 사내 AI 서버` 선택. 포트는 앱 설정에서 확인(시험한 Mac은 1234, LM Studio와 겹칠 수 있음). 키를 쓰지 않으면 Enter |
| vLLM | `http://localhost:8000/v1` | `--enable-auto-tool-choice --tool-call-parser <모델에 맞는 값>` |
| llama.cpp | `http://localhost:8080/v1` | `llama-server --jinja -c <문맥 길이>` |
| 사내 AI 서버 | `http://<주소>:<포트>/v1` | OpenAI 호환 API와 도구 호출 지원 |

- `localhost`는 TeamCode 서버를 설치한 장비. 개발자 PC가 아님
- Linux 서버: 컨테이너에서 접속하므로 모델 프로그램이 `127.0.0.1`이 아닌 주소에서도 받아야 함. 예: `OLLAMA_HOST=0.0.0.0`, `--host 0.0.0.0`. 방화벽으로 외부 접속 차단
- Windows, Mac의 Docker Desktop: `127.0.0.1`로 실행한 프로그램에도 접속 가능
- 다른 장비의 모델 서버: 그 장비의 내부망 주소 입력
- 사내로 등록한 주소가 공인 IP이면 등록 거부. 조직이 내부에서 쓰는 공인 대역은 `config/site.yaml`에 추가 → `teamcode.sh up`

```yaml
external:
  internal_networks: [203.0.113.0/24]
```

### 6.3 클라우드 AI, OpenRouter, OpenAI 호환 API

기본값은 외부 전송 전체 차단. `teamcode.sh ai`에서 3~5번을 고르면 허용 여부를 먼저 확인

```bash
teamcode.sh external          # 현재 상태
teamcode.sh external on       # 허용. 서버 관리자만 가능
teamcode.sh external off      # 다시 차단. 등록한 연결은 유지, 사용만 중지
```

| 서비스 | API 키 발급 |
| --- | --- |
| Claude | platform.claude.com |
| OpenAI | platform.openai.com |
| Gemini | aistudio.google.com |
| OpenRouter | openrouter.ai |

전송 범위: 연결마다 따로 지정. 허용하지 않은 저장소에서는 그 AI 사용 불가

| 대상 | 웹 `AI 연결` → 연결 선택 → 외부 전송 허용 범위 | 명령 |
| --- | --- | --- |
| 프로젝트에 속한 저장소 | 프로젝트 선택 | `teamcode.sh ai allow <연결> --projects <프로젝트>` |
| 그 밖의 저장소, 개인 폴더 | `프로젝트에 속하지 않은 저장소와 개인 폴더` | `teamcode.sh ai allow <연결> --others on` |

- 허용한 저장소의 지시, 코드, 노하우, 규칙이 그 서비스로 전송됨
- 통제: 비밀번호·키 가림, 지정 문구 포함 시 차단, 사용자별 하루 한도, 전송 기록(웹 `외부 전송`)
- 서버에서 인터넷 접속 필요. 폐쇄망에서는 1, 2번만 사용

### 6.4 메인 AI, 노하우 AI, AI 팀원의 AI

역할은 두 가지

- 노하우 AI: 팀의 노하우를 만들고 찾아 주는 일. TeamCode 서버 안의 작은 모델로도 가능
- 개발 AI: 코드 작성과 분석, AI 팀원의 작업. 별도 GPU 서버, 클라우드 AI, API 사용 가능. 메인 AI는 기본으로 쓰는 개발 AI

작은 망에서는 노하우 AI를 지정하지 않고 메인 AI 하나로 두 역할 모두 사용

| 구분 | 사용하는 일 | 지정하지 않은 경우 |
| --- | --- | --- |
| 메인 AI | 질문, VS Code 대화, 담당을 정하지 않은 작업 | 기본 모델 서버 |
| 노하우 AI | 노하우 추출, 요약, 노하우 질문에 답변 | 메인 AI와 동일 |
| AI 팀원 (서버 실행, VS Code 근무) | 그 팀원이 맡은 작업 | 메인 AI와 동일 |
| AI 팀원 (외부 AI 프로그램) | Claude Code, Codex 등이 직접 수행 | 그 프로그램에서 선택 |

| 화면 | 위치 |
| --- | --- |
| 웹 | `AI 연결` → 메인 AI, 노하우 AI, 팀원 옆의 `변경` |
| VS Code | 입력창에 `/ai`(상태와 변경), `/connect`(새 연결), `/models`(대화할 모델 선택). F1 → `Team Code: AI 연결 설정`도 가능 |
| 명령줄 | 아래 명령 |

```bash
teamcode.sh ai status                                     # 누가 어떤 AI를 쓰는지
teamcode.sh ai add ollama --no-key                        # 연결 등록. 이름은 teamcode.sh ai services
teamcode.sh ai add openrouter                             # 키는 실행 후 입력
teamcode.sh ai models openrouter <찾을 단어>
teamcode.sh ai test openrouter <모델>
teamcode.sh ai use main ollama <모델> --context 64000
teamcode.sh ai use <AI 팀원> openrouter <모델>
teamcode.sh ai use <AI 팀원> main                         # 메인 AI와 동일하게 복귀
teamcode.sh ai use main local                             # 기본 모델 서버로 복귀
teamcode.sh ai use knowhow ollama <모델>                  # 노하우 AI를 따로 지정
teamcode.sh ai use knowhow main                           # 메인 AI가 겸함
teamcode.sh ai remove openrouter
```

- 변경은 관리자만 가능. 다른 사용자는 상태만 확인
- `--context`: 최대 입력 토큰. 모델 서버의 실제 문맥 길이보다 크면 긴 작업에서 오류. 목록에 길이를 알려 주는 서비스는 자동 입력
- 모델이 알려 주는 최대 길이가 PC의 메모리보다 클 수 있음. 48GB Mac에서 Qwen4-35B는 1,048,576으로 자동 입력되어 시험 때 `--context 65536`으로 줄여 사용
- 노하우 AI가 외부 서비스이고 전송이 허용되지 않은 저장소: 메인 AI로 바꾸지 않고, 찾은 사례만 표시. 자동 정리와 요약은 하지 않음
- 노하우 AI를 연결할 수 없는 경우도 동일. 노하우 저장과 검색은 AI 없이 계속 동작
- 폐쇄망에서 노하우를 밖으로 보내지 않으려면 노하우 AI를 로컬 AI로 지정
- 개발자가 VS Code에서 직접 고를 모델 추가: `teamcode.sh ai use offer <연결> <모델>`
- 개발자 PC의 명령줄: `teamcode login <서버 주소>` → `teamcode ai`

### 6.5 키 보관

- API 키는 서버 DB에 암호화해 저장. 개발자 PC와 VS Code에는 저장하지 않음
- 암호화 키: `secrets.env`의 `TEAMCODE_SECRET_KEY`. `teamcode.sh up`이 자동 생성. 변경·삭제 시 등록한 API 키를 모두 다시 입력
- 키 변경: 웹 `AI 연결` → 연결 선택, 또는 `teamcode.sh ai edit <연결> --key`
- `secrets.env`의 `OPENROUTER_API_KEY` 등에 직접 적는 이전 방식도 계속 사용 가능

### 6.6 기본 모델 서버

메뉴 1번이 사용하는 모델 서버. 주소는 설치할 때 정하며 `.env`에서 변경

| 방식 | 설정 |
| --- | --- |
| 서버의 모델 컨테이너 | setup의 `--profiles gpu`. `.env`의 `CODE_MODEL`, `CODE_GPU`, `SLOTS`(동시 요청), `CTX`(전체 문맥) |
| 다른 서버의 llama-server | `.env`의 `TEAMCODE_LLM_URL`, `TEAMCODE_LLM_KEY`. `gpu` 제외 |
| PC의 모델 서버 | [2.2](#22-모델-서버와-함께-켜기-windows)~2.4 |

- 문맥 길이: `config/site.yaml`의 `model.max_context` = `CTX` ÷ `SLOTS`
- 모델별 값: `site.yaml`의 `model` (temperature, top_p, top_k, reasoning_effort, label)
- 다른 서버의 모델과는 암호화되지 않은 HTTP로 통신. 전용 내부망 사용 또는 TLS 추가 필요
- 의미 검색 추가: `.env`의 `COMPOSE_PROFILES`에 `embed`, `site.yaml`의 `embed.enabled: true` → `teamcode.sh up` → `teamcode.sh admin index --full`

시험한 모델

| 용도 | Hugging Face 저장소 | 파일 |
| --- | --- | --- |
| 코드 생성 (Windows) | meta-models/Muse-Glimmer-1.5-30B-GGUF | Muse-Glimmer-1.5-30B-INT4-Q4_K.gguf |
| 코드 생성 (Mac) | mlx-community/Muse-Glimmer-1.5-30B-oQ4e | 폴더 전체 |
| 의미 검색 | gpustack/bge-m3-GGUF | bge-m3-Q8_0.gguf |

- 서버 기본값은 unsloth/Qwen3.8-27B-GGUF의 Qwen3.8-27B-UD-Q4_K_M.gguf. 실제 GPU 시험 전

### 6.7 연결 문제 해결

| 표시 | 조치 |
| --- | --- |
| 메인 AI: 연결 안 됨 | `teamcode.sh ai`에서 서비스 선택. 기본 모델 서버를 쓰는 경우 `teamcode.sh logs llm`, Windows는 `state\llama.err.log`, Mac은 `~/teamcode/mac/state/omlx.log`. 메모리 부족 시 `SLOTS`, `CTX` 축소 |
| 접속 실패 | 모델 프로그램 실행 여부, 주소의 포트와 `/v1`, Linux는 `0.0.0.0`으로 실행했는지 확인 |
| 도구 호출 안 됨 | 6.2의 실행 조건 확인, 또는 도구 호출을 지원하는 모델로 변경 |
| 응답 401, 403 | API 키, 서비스의 결제 상태와 모델 사용 권한 확인 |
| 외부 AI 연결이 꺼져 있음 | `teamcode.sh external on` |
| 사용할 수 없는 저장소 | 그 연결의 외부 전송 허용 범위에 프로젝트 추가 |
| 긴 작업에서 문맥 길이 오류 | 모델 서버의 문맥 길이를 늘리거나 `--context`를 실제 값으로 지정 |
| 키 다시 입력 필요 | `TEAMCODE_SECRET_KEY`가 바뀐 상태. 각 연결의 키 다시 입력 |

## 7. 폐쇄망용 반입 묶음

### 7.1 제작 (인터넷 연결 PC)

```bash
gpg --quick-gen-key "teamcode-release" ed25519 sign 2y          # 최초 1회
gpg --armor --export teamcode-release > teamcode-pub.asc       # 묶음과 다른 경로로 전달
SIGN_KEY=teamcode-release scripts/make-bundle.sh ~/teamcode-bundle --build --models --with git,gpu,embed
scripts/fetch-debs.sh ~/teamcode-debs                          # 서버에 Docker 가 없을 때만
```

| 옵션 | 효과 |
| --- | --- |
| `--build` | 이미지 새로 생성. 소스 변경 후 필수 |
| `--models` | 기본 모델 포함 (약 18GB) |
| `--with git,gpu,embed` | Git 서버, GPU 모델 서버, 의미 검색 이미지 포함 |

- 대상 서버와 같은 종류의 CPU에서 제작. Apple Silicon Mac에서 만든 묶음은 일반 서버(amd64)에 설치 불가
- 별도 준비: NVIDIA 드라이버와 Container Toolkit, VS Code 설치 파일
- 개발서버 VS Code에 언어 확장 포함: `deploy/images/extensions`에 VSIX 저장 후 `--build`. 확장의 라이선스 확인
- 다른 조직에 묶음을 전달하는 경우: [THIRD-PARTY-NOTICES.md](../../THIRD-PARTY-NOTICES.md) 4장의 의무 확인

### 7.2 반입 확인과 설치

```bash
sudo apt-get install -y ./teamcode-debs/*.deb                  # Docker 가 없을 때만
cd <묶음 폴더>
./verify.sh <별도로 전달받은 폴더>/teamcode-pub.asc
sudo ./teamcode.sh setup --vpn 10.8.0.0/24 --bind 10.8.0.1 --name teamcode.internal --profiles gpu,embed,git
/srv/teamcode/teamcode.sh up
```

- 정상: `Good signature`, `확인 완료: 전체 파일 일치`
- `FAILED`, 목록에 없는 파일, 서명 오류 중 1개라도 나오면 설치 중단

## 8. 업그레이드와 되돌리기

PC (인터넷 필요, 0.3.0.8 이상)

```bash
~/teamcode/teamcode.sh update --check   # 새 버전이 있는지만 확인
~/teamcode/teamcode.sh update           # 확인 → 내려받기 → 이미지 생성 → 백업 → 교체 → 상태 확인
```

- 소스를 `git clone`으로 받았든 압축 파일로 받았든 동일. 소스 폴더 불필요
- `yes`를 입력해야 시작. 묻지 않게 하려면 `--yes`
- 이미지를 만드는 몇 분 동안 지금 버전 계속 사용 가능. 서버가 멈추는 시간은 백업 뒤 교체하는 동안뿐
- 교체 전에 실패하면 바뀌는 것 없음. 교체 중에 실패하거나 `Ctrl+C`로 끊으면 이전 버전과 DB로 자동 복구
- 백업 위치: `~/teamcode/backups/<날짜>`. 비밀번호와 키 포함
- 직전 버전으로 되돌리기: `~/teamcode/teamcode.sh rollback`
- 꺼 둔 상태에서도 실행 가능. 끝나면 서버가 켜진 상태
- 내려받은 파일은 릴리스의 `SHA256SUMS`와 비교. 손상은 확인하지만 서명 확인은 아님
- 새 버전 확인은 이 명령을 실행할 때만. 자동으로 외부에 접속하지 않음
- 새 소스 위치: `~/teamcode/source`. 이전에 받은 소스는 자동 삭제. 이전 버전의 이미지는 되돌리기용으로 유지되므로 필요 없으면 `docker image rm teamcode-server:<버전> teamcode-proxy:<버전> teamcode-ide:<버전>`

0.3.0.7 이하에서 처음 올리는 경우: `update` 명령이 아직 없으므로 새 소스에서 한 번 실행. 같은 방식으로 백업과 자동 복구

```bash
git pull                 # 압축 파일로 받은 경우: 새 릴리스를 새 폴더에 풀고 그 폴더로 이동
scripts/pc-setup.sh
```

- 설치된 버전보다 낮은 소스에서 실행하면 바꾸지 않고 중단

서버

```bash
teamcode.sh upgrade <새 묶음 폴더>      # 묶음은 7.1로 제작. 확인 → 이미지 등록 → 백업 → 전환 → 상태 확인
teamcode.sh rollback                    # 직전 버전 복구. 노하우는 현재 내용 유지
teamcode.sh rollback --restore-db       # DB도 업그레이드 직전으로 교체
```

- 새 버전 시작 실패 시 이전 버전과 DB로 자동 복구
- `.env`, `config/site.yaml` 유지. 0.1.0에서 올린 서버는 VPN 전용 접속 그대로 유지
- VS Code 확장은 버전이 바뀐 경우 새 VSIX로 다시 설치. `update`가 끝나면 파일 위치 표시
- Windows: `scripts/windows`를 Windows 쪽 폴더에 다시 복사. `settings.local.ps1`은 그대로 유지
- 0.1.5 이하에서 올린 직후: `teamcode.sh up` 1회 실행. AI 서비스 키 보관용 암호화 키 생성
- 0.1.5 이하로 되돌리기 전: `teamcode.sh ai use main local`. 화면에서 등록한 AI 연결은 이전 버전에서 사용 불가
- 0.2.1.6 이하에서 올린 경우: 협업용 DB 테이블 3개 자동 추가. 별도 설정 불필요
- 0.2.1.5 이하에서 올린 경우: 검증 이미지도 다시 생성. `scripts/pc-setup.sh`와 `--build`로 만든 묶음은 자동 포함
- 0.1.0보다 낮은 버전으로 되돌리면 AI 팀원의 접속 키 자동 중지

## 9. 백업과 복구

```bash
teamcode.sh backup /backup/teamcode          # DB, 설정, 키, 인증서, LoRA, 내부 Git
teamcode.sh restore /backup/teamcode/<날짜>   # DB와 내부 Git 교체. 실행 전 현재 상태 자동 백업
```

- 매일 자동 백업: `crontab -e` → `0 3 * * * /srv/teamcode/teamcode.sh backup /backup/teamcode`
- 비밀번호와 키 포함. 백업 저장소 암호화 필요
- 오래된 백업 자동 삭제 없음
- 제외: 개발서버 VS Code의 홈 폴더

## 10. 문제 해결

| 증상 | 조치 |
| --- | --- |
| 403 (VPN 전용) | VPN 연결, `teamcode.sh access`의 허용 대역 확인 |
| 403 (일반 접속) | `--allow` 대역 확인. 실제 접속 주소는 `teamcode.sh logs proxy` |
| 502 | `teamcode.sh logs gateway` |
| VS Code에서 인증서 오류 | [5장](#5-인증서) |
| 메인 AI: 연결 안 됨, 모델 응답 없음 | [6.7](#67-연결-문제-해결) |
| Windows: 18080 포트 사용 중 | `settings.local.ps1`의 `$LlmPort`를 다른 번호로 변경. `~/teamcode/.env`의 `TEAMCODE_LLM_URL`도 같은 번호로 변경 → `teamcode.sh up` |
| Windows: API 키 복사 안 됨 | 화면 잠금 해제 후 다시 실행, 또는 WSL에서 `~/teamcode/teamcode.sh key` |
| Mac: 모델 404 | `site.yaml`의 `model.name`과 모델 폴더 이름 비교 |
| Mac: 이미지 내려받기가 진행 없이 멈춤 | Docker 로그인 정보 조회가 응답하지 않는 상태일 수 있음. `Ctrl+C` → `DOCKER_CONFIG=$(mktemp -d) docker pull <멈춘 이미지>`로 로그인 없이 내려받은 뒤 다시 실행 |
| 작업이 계속 대기 | `teamcode.sh logs worker runner` |
| 작업이 `검증 서버에 없는 Maven 부품`으로 중단 | 필요한 의존성을 넣은 `pom.xml`을 push → 웹의 `저장소 관리`에서 `지금 갱신` → 작업 다시 요청 |
| 의존성 수집 실패 | 네트워크 또는 사내 Maven 저장소 확인 → `teamcode.sh admin repo-warm <저장소>` |
| OpenCode 시작 실패 | 내장 엔진으로 자동 전환. 원인은 VS Code 출력 창의 Team Code |

## 11. 삭제

| 방법 | 삭제 | 유지 |
| --- | --- | --- |
| 프로그램만 (기본) | 컨테이너, 이미지 | 노하우 DB, 설정, API 키, 백업, 모델. 다시 설치하면 이어서 사용 |
| `--all` | 위 항목 + 노하우 DB, 설정, 키, 내부 Git, 개발서버 VS Code의 홈 폴더, 설치 폴더의 백업과 모델 | 없음 |

PC: 소스 폴더에서 실행. 0.2.1 이하로 설치한 경우에도 사용 가능

```bash
scripts/pc-setup.sh --uninstall
scripts/pc-setup.sh --uninstall --all --backup ~/teamcode-backup      # 백업을 남기고 모두 삭제
```

서버

```bash
/srv/teamcode/teamcode.sh uninstall
sudo /srv/teamcode/teamcode.sh uninstall --all --backup /backup/teamcode
```

- 실행 전 확인: 기본은 `yes`, `--all`은 `delete` 입력. `--backup` 없이 `--all`을 실행하면 복구 불가
- 백업 실패 시 아무것도 삭제하지 않음. 백업에는 비밀번호와 키 포함, 모델과 VS Code 홈 폴더 제외
- 다른 프로그램의 컨테이너, 볼륨, 이미지는 삭제하지 않음. 같은 장비에 다른 TeamCode 설치가 있으면 이미지 유지
- 남는 공용 이미지: `pgvector/pgvector`, `node:22`, `maven`, `ghcr.io/ggml-org/llama.cpp`, `gitea/gitea`. 다른 프로그램이 쓰지 않으면 `docker image rm <이미지>`. 이미지 생성 캐시는 `docker builder prune` (모든 프로그램의 캐시 삭제)
- Windows: 먼저 `stop-teamcode.cmd` 실행. 복사한 `scripts/windows` 폴더와 모델 파일은 직접 삭제
- Mac: 모델 서버도 자동 종료. oMLX와 모델 파일은 직접 삭제
- VS Code 확장: `code --uninstall-extension teamcode.team-code`. WSL 창에 설치한 경우 WSL 터미널에서도 실행
- 소스 폴더: 직접 삭제
