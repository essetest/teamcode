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

### 준비물

| 구분 | 필요 사양 |
| --- | --- |
| Windows PC | WSL2 Ubuntu, Docker Desktop(WSL 연동 켜기), 여유 디스크 20GB. 로컬 모델 사용 시 NVIDIA GPU 24GB 이상 |
| Mac | Apple Silicon, Docker Desktop, 여유 디스크 40GB(모델 포함). 30B 모델 기준 메모리 48GB, oMLX. Intel Mac 미지원 |
| 서버 | Ubuntu 24.04, Docker와 Compose 플러그인. 로컬 모델 사용 시 NVIDIA GPU와 Container Toolkit |
| 공통 | VS Code 1.106 이상, Git |

- 서버측 프로그램은 모두 Docker 컨테이너. 예외: Mac은 컨테이너가 GPU를 쓸 수 없어 모델 서버만 Mac에서 직접 실행

## 2. PC 설치 (Windows, Mac)

### 2.1 설치

```bash
git clone https://github.com/essetest/teamcode.git
cd teamcode
scripts/pc-setup.sh --embed
```

- Windows: WSL Ubuntu 터미널에서 실행. Mac: 터미널에서 실행
- `--embed`: 의미 검색 모델(635MB)을 내려받아 사용 설정. 나중에 같은 명령으로 추가 가능
- 자동 처리: 이미지 생성 → 설정 → 시작 → 접속 확인. 여러 번 실행해도 기존 설정과 노하우 유지
- `모델 서버: 연결 안 됨` 표시: 모델 서버를 켜기 전까지 정상
- 소스 변경 후 다시 적용: `scripts/pc-setup.sh --rebuild`
- 18000 포트 사용 중: `TEAMCODE_PORT=<다른 번호> scripts/pc-setup.sh`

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

### 2.3 모델 서버와 함께 켜기: Mac

```bash
~/teamcode/mac/start-teamcode.command
~/teamcode/mac/stop-teamcode.command
```

- 준비: [oMLX](https://omlx.ai) 설치, MLX 형식 모델 내려받기
- 모델 폴더, 포트: `~/teamcode/mac/settings.sh`. `MODEL_PATH`의 폴더 이름과 `~/teamcode/config/site.yaml`의 `model.name`이 같아야 함
- 터미널에서 실행. Finder 더블클릭은 macOS 보안 설정에서 허용 필요
- LoRA 미지원

### 2.4 이미 실행 중인 모델 서버 사용

OpenAI 호환 API와 `/health` 주소를 제공하는 서버면 가능. 최초 설치 때 지정

```bash
TEAMCODE_LLM_URL=http://<주소>:<포트> TEAMCODE_LLM_KEY=<키> scripts/pc-setup.sh
```

- 설치 후 변경: `~/teamcode/.env`의 `TEAMCODE_LLM_URL`, `TEAMCODE_LLM_KEY` → `teamcode.sh up`
- 주소에 `/v1` 미포함. 같은 PC에서 실행 중인 서버는 `127.0.0.1` 대신 `host.docker.internal` 사용

### 2.5 VS Code 연결

1. 확장 화면 → `...` → VSIX에서 설치 → `vscode-extension/team-code-0.1.5.vsix`
2. F1 → `Team Code: 서버 연결` → `http://127.0.0.1:18000` → API 키 입력
3. API 키 확인: `~/teamcode/teamcode.sh key`

- WSL 폴더를 여는 경우: WSL 창에서 1번을 한 번 더 실행
- 첫 질문 때 OpenCode 실행 파일을 이 서버에서 자동으로 내려받음

## 3. 서버 설치

### 3.1 이미지 준비

```bash
git clone https://github.com/essetest/teamcode.git
cd teamcode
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
/srv/teamcode/teamcode.sh status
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
| `.env`, `secrets.env` | 접속 방식, DB 암호, 외부 AI 키, 메신저 토큰 | 필수 |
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
- 주소가 바뀐 경우: 내부 Git은 개발자 PC의 remote 주소 수정, 저장소마다 `add-repo` 재실행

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

## 6. 모델 연결

### 6.1 로컬 모델

| 방식 | 설정 |
| --- | --- |
| 서버의 모델 컨테이너 | setup의 `--profiles gpu`. `.env`의 `CODE_MODEL`, `CODE_GPU`, `SLOTS`(동시 요청), `CTX`(전체 문맥) |
| 다른 서버의 llama-server | `.env`의 `TEAMCODE_LLM_URL`, `TEAMCODE_LLM_KEY`. `gpu` 제외 |
| PC의 모델 서버 | [2.2](#22-모델-서버와-함께-켜기-windows)~2.4 |

- `config/site.yaml`의 `model.max_context` = `CTX` ÷ `SLOTS`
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

### 6.2 외부 AI 서비스 (선택)

기본값은 외부 전송 전체 차단. 아래 3단계를 모두 해야 연결

1. `secrets.env`에 키 입력: `OPENROUTER_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY` 중 사용할 것
2. `config/site.yaml`에 추가 → `teamcode.sh up`

```yaml
external:
  enabled: true
  default_allow: [openrouter]     # 프로젝트 미지정 저장소와 개인 폴더에도 허용할 때만
```

3. 모델 등록, 프로젝트별 허용

```bash
teamcode.sh admin version-add <표시 이름> --base <서비스의 모델 이름> --provider openrouter --context 200000 --offer
teamcode.sh admin project-set <프로젝트> --repos <저장소1> <저장소2> --allow-external openrouter
```

- 해당 요청의 코드, 노하우, 규칙이 함께 전송됨
- 통제: 비밀번호·키 가림, 지정 문구 포함 시 차단, 사용자별 하루 한도, 전송 기록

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

PC

```bash
git pull
scripts/pc-setup.sh
```

서버

```bash
teamcode.sh upgrade <새 묶음 폴더>      # 묶음은 7.1로 제작. 확인 → 이미지 등록 → 백업 → 전환 → 상태 확인
teamcode.sh rollback                    # 직전 버전 복구. 노하우는 현재 내용 유지
teamcode.sh rollback --restore-db       # DB도 업그레이드 직전으로 교체
```

- 새 버전 시작 실패 시 이전 버전과 DB로 자동 복구
- `.env`, `config/site.yaml` 유지. 0.1.0에서 올린 서버는 VPN 전용 접속 그대로 유지
- VS Code 확장은 새 VSIX로 다시 설치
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
| 모델 서버: 연결 안 됨 | `teamcode.sh logs llm`. Windows는 `state\llama.err.log`, Mac은 `~/teamcode/mac/state/omlx.log`. 메모리 부족 시 `SLOTS`, `CTX` 축소 |
| Windows: 18080 포트 사용 중 | `settings.local.ps1`의 `$LlmPort`를 다른 번호로 변경. `~/teamcode/.env`의 `TEAMCODE_LLM_URL`도 같은 번호로 변경 → `teamcode.sh up` |
| Windows: API 키 복사 안 됨 | 화면 잠금 해제 후 다시 실행, 또는 WSL에서 `~/teamcode/teamcode.sh key` |
| Mac: 모델 404 | `site.yaml`의 `model.name`과 모델 폴더 이름 비교 |
| Mac: 이미지 내려받기가 진행 없이 멈춤 | Docker 로그인 정보 조회가 응답하지 않는 상태일 수 있음. `Ctrl+C` → `DOCKER_CONFIG=$(mktemp -d) docker pull <멈춘 이미지>`로 로그인 없이 내려받은 뒤 다시 실행 |
| 작업이 계속 대기 | `teamcode.sh logs worker runner` |
| 의존성 수집 실패 | 네트워크 또는 사내 Maven 저장소 확인 → `teamcode.sh admin repo-warm <저장소>` |
| OpenCode 시작 실패 | 내장 엔진으로 자동 전환. 원인은 VS Code 출력 창의 Team Code |
