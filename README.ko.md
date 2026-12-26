# TeamCode

[English](README.md) | [日本語](README.ja.md) | **한국어**

조직의 노하우가 사라지지 않고, 모델을 바꿔도 이어지는 AI 개발환경

- VS Code에서 코드 질문, 수정, 테스트 생성, 폴더 분석
- 작업의 성공·실패와 그 이유를 팀 노하우로 자동 저장, 다음 작업에 자동 제공
- 노하우는 모델이 아닌 팀의 DB에 저장. 모델을 교체해도 그대로 사용
- 서버 전체를 직접 설치해 운영. 인터넷이 없는 폐쇄망에서도 사용 가능

## 주요 기능

| 기능 | 내용 |
| --- | --- |
| VS Code 확장 Team Code | 열린 폴더의 코드 분석과 수정안 제시. 연결된 AI, 팀의 노하우, 팀원·AI 팀원과 한 화면에서 대화. 기본 설정에서는 수락 전까지 원본 파일 유지. OpenCode 엔진 또는 내장 엔진 |
| 노하우 | 수락·거절·되돌리기·테스트 결과에서 자동 생성. 수정 직전에 같은 파일의 과거 실패 제공 |
| 팀 규칙 | 담당자가 승인한 규칙을 해당 모듈·저장소·프로젝트의 모든 작업에 제공 |
| AI 팀원 | 서버, VS Code, 외부 AI 프로그램(Claude Code, Codex, OpenCode)이 팀원으로 작업. 검증과 사람의 승인 필수 |
| Secure Coding 조언 | 사람과 AI가 코딩하는 동안 보안약점과 해결 방법을 자동 안내. 인터넷과 모델 없이 동작. AI의 높음 수준 약점은 제출 단계에서 차단 |
| 격리 검증 | 네트워크 없는 컨테이너에서 빌드, 테스트, 결함 삽입 시험, 정적 분석 (Java, Maven) |
| AI 연결 | 로컬 AI(llama.cpp, Ollama, LM Studio, vLLM), 클라우드 AI(Claude, OpenAI, Gemini), OpenRouter, OpenAI 호환 API 중 선택. 메인 AI, 노하우 AI, AI 팀원마다 다른 AI 지정 가능. 외부 전송은 기본 차단 |
| 접속 방식 | VPN 전용(기본값) 또는 일반 접속(HTTPS) 선택 |
| 메신저 | Telegram, Slack, Mattermost로 작업 지시와 알림. 코드는 전송하지 않음 |

## 빠른 시작

최소 환경 (외부 AI 또는 다른 장비의 모델을 사용하는 경우, 1~3명)

| | Linux 서버 | Windows PC | Mac |
| --- | --- | --- | --- |
| 운영체제 | Ubuntu 24.04 | Windows 11 23H2 이상, WSL2 Ubuntu | Apple Silicon, 최신 또는 직전 2개 버전의 macOS |
| CPU·메모리 | 4코어, 8GB | 4코어, 16GB | 16GB (Docker에 8GB 할당) |
| 여유 디스크 | 40GB | 40GB | 40GB |
| 모델도 같은 장비에서 실행 | NVIDIA GPU 24GB, 메모리 32GB, 디스크 80GB | NVIDIA GPU 24GB, 메모리 32GB, 디스크 80GB | 메모리 48GB, 디스크 80GB |

- 공통: Docker, Git, 최초 설치 때 인터넷 연결, 연결할 AI 1개 이상(로컬 AI 또는 외부 서비스의 API 키)
- 일부는 추정값. 근거와 상세 조건: [최소 환경](docs/ko/install.md#최소-환경)

```bash
git clone https://github.com/essetest/teamcode.git teamcode-src
cd teamcode-src
scripts/pc-setup.sh
```

- Windows는 WSL 터미널, Mac은 터미널에서 실행. 설치 위치 `~/teamcode`
- 마지막 단계에서 사용할 AI 선택. 나중에 변경: `~/teamcode/teamcode.sh ai`
- 웹 화면 `http://127.0.0.1:18000`, API 키 확인 `~/teamcode/teamcode.sh key`
- VS Code에 `vscode-extension/team-code-<버전>.vsix` 설치 → F1 → `Team Code: 서버 연결`
- 삭제: `scripts/pc-setup.sh --uninstall`. 노하우와 설정은 유지, 모두 삭제는 `--all` 추가. 상세: [삭제](docs/ko/install.md#11-삭제)
- AI별 연결 방법: [설치 매뉴얼 6장](docs/ko/install.md#6-ai-연결-필수). 전체 절차: [설치 매뉴얼](docs/ko/install.md)

모델 없이 시험만 할 때: `scripts/build-images.sh sandbox` → `scripts/dev.sh setup` → `scripts/dev.sh test`

## 서버 설치와 접속 방식

```bash
scripts/build-images.sh

# VPN 전용 접속 (기본값)
sudo deploy/teamcode.sh setup --vpn 10.8.0.0/24 --bind 10.8.0.1 --name teamcode.internal

# 일반 접속 (VPN 없이 HTTPS)
sudo deploy/teamcode.sh setup --access direct --name teamcode.example.com --allow 203.0.113.0/24

/srv/teamcode/teamcode.sh up
/srv/teamcode/teamcode.sh ai      # 사용할 AI 선택
```

- 위 두 setup 명령 중 하나만 실행. 설치 후 변경은 `teamcode.sh access`
- 일반 접속에서 `--allow`를 생략하면 모든 주소에서 접속 가능. 상세: [접속 방식](docs/ko/install.md#4-접속-방식)

## 문서

| 문서 | 내용 |
| --- | --- |
| [설치](docs/ko/install.md) | PC, Mac, 서버, 폐쇄망 설치, 접속 방식, AI 연결, 업그레이드, 백업 |
| [사용](docs/ko/usage.md) | VS Code, 웹 화면, 작업 맡기기, 노하우, 메신저 |
| [관리](docs/ko/admin.md) | 사용자, 저장소, AI 팀원, 규칙, 효과 측정, 모델 교체, 장애 대응 |
| [개발](docs/ko/development.md) | 소스 구조, 개발 환경, 시험, 기능 추가 |
| [변경 이력](CHANGELOG.md) · [기여 방법](CONTRIBUTING.md) · [보안](SECURITY.md) | |

## 현재 상태와 제한

초기 버전(0.x). 운영 적용 전 자체 시험 필요

- AI 지시문은 한국어로 작성. 답은 선택한 언어로 표시
- 서버의 자동 검증은 Maven 기반 Java만 지원. VS Code 대화 작업은 언어 제한 없음
- 실제 Ollama 연결은 CPU에서 작은 모델로 시험
- 실제 LM Studio·vLLM, OpenRouter·OpenAI·Anthropic·Gemini, Telegram·Slack·Mattermost, Claude Code·Codex 연결은 모의 서버 또는 연결 규격으로만 시험
- 노하우의 효과는 작은 예제 저장소에서만 확인. 실제 업무 효과는 [측정 기능](docs/ko/admin.md#6-효과-측정)으로 확인 필요
- Secure Coding 조언은 규칙으로 찾을 수 있는 약점만 확인. 공식 보안약점 진단과 사람의 검토를 대체하지 않음
- 비밀 정보 가림은 알려진 형식만 탐지. 저장소의 비밀번호는 미리 제거 필요

## 라이선스

[Apache License 2.0](LICENSE). 함께 사용하는 외부 소프트웨어와 모델의 라이선스: [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md)
