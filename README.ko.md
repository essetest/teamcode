# TeamCode

[English](README.md) | [日本語](README.ja.md) | **한국어**

모델을 바꿔도 팀의 노하우가 사라지지 않고 이어지는 AI 개발환경입니다.

- VS Code에서 코드를 질문하고, 수정하고, 테스트를 만들고, 폴더를 분석합니다
- 모든 성공과 실패를 그 이유와 함께 팀의 노하우로 저장하고, 이후 작업에 자동으로 제공합니다
- 노하우는 모델이 아니라 팀의 데이터베이스에 있으므로 모델을 바꿔도 남습니다
- 서버 전체를 직접 설치해 운영합니다. 인터넷이 없는 망에서도 사용할 수 있습니다

> 화면, 명령 출력, AI의 답변, 문서는 영어, 일본어, 한국어를 지원합니다.

## 주요 기능

| 기능 | 내용 |
| --- | --- |
| VS Code 확장 Team Code | 열린 폴더를 분석해 수정안을 제시합니다. 연결된 AI, 팀의 노하우, 사람과 AI 팀원과 한 화면에서 대화할 수 있습니다. 기본 설정에서는 수락하기 전까지 파일이 바뀌지 않습니다. OpenCode 엔진 또는 내장 엔진을 사용합니다 |
| 노하우 | 수락, 거절, 되돌리기, 테스트 결과, 대화의 핵심 내용에서 자동으로 만듭니다. AI가 파일을 수정하기 직전에 그 파일의 과거 실패를 제공합니다 |
| 팀 규칙 | 담당자가 승인한 규칙을 해당 모듈, 저장소, 프로젝트의 모든 작업에 제공합니다 |
| 협업 | 목표 하나를 여러 AI가 부분별로 나눠 작성합니다. 각 AI는 맡은 파일만 고칠 수 있습니다. TeamCode가 부분을 합쳐 전체를 시험하고, 계획과 최종 결과는 사람이 승인합니다 |
| 업무 지원 | 전산시스템 유지보수와 일반업무를 AI 팀이 돕습니다. 한 AI가 팀의 노하우와 매뉴얼을 근거로 할 일을 쓰고, 다른 AI가 틀린 곳을 찾습니다. 실행은 사람이 하고, 통한 방법과 통하지 않은 방법이 노하우로 남습니다. AI는 시스템에 접속하지 않습니다 |
| AI 팀원 | 서버, VS Code 창, 외부 AI 프로그램(Claude Code, Codex, OpenCode)이 팀원으로 작업합니다. 검증과 사람의 승인이 필요합니다 |
| Secure Coding 조언 | 사람과 AI가 코드를 작성하는 동안 보안약점과 해결 방법을 알려줍니다. 인터넷이나 모델 없이도 동작합니다. AI가 만든 높음 수준의 약점은 제출할 때 막습니다 |
| 격리 검증 | 네트워크가 없는 컨테이너에서 빌드, 테스트, 변이 테스트, 정적 분석을 실행합니다(Maven을 쓰는 Java) |
| AI 연결 | 로컬 AI(llama.cpp, Ollama, LM Studio, vLLM), 클라우드 AI(Claude, OpenAI, Gemini), OpenRouter, OpenAI 호환 API 중에서 선택합니다. 메인 AI, 노하우 AI, AI 팀원마다 다른 AI를 쓸 수 있고, 여러 로컬 AI 서버도 함께 쓸 수 있습니다. 외부 전송은 기본으로 꺼져 있습니다 |
| 저장소 | 웹 화면에서 GitHub, GitLab, Bitbucket 등 어떤 Git에도 연결하고, 내장 Git 서버에 새 저장소를 만들고, 소스만 있는 폴더를 올릴 수 있습니다 |
| 접속 방식 | VPN 전용(기본값) 또는 HTTPS로 직접 접속합니다 |
| 메신저 | Telegram, Slack, Mattermost에서 작업을 맡기고 알림을 받습니다. 코드는 보내지 않습니다 |

## 빠른 시작

외부 AI 또는 다른 장비의 모델을 쓰는 경우의 최소 환경입니다(1~3명).

| | Linux 서버 | Windows PC | Mac |
| --- | --- | --- | --- |
| 운영체제 | Ubuntu 24.04 | Windows 11 23H2 이상, WSL2의 Ubuntu | Apple Silicon, 최신 macOS 또는 직전 2개 버전 |
| CPU와 메모리 | 4코어, 8GB | 4코어, 16GB | 16GB(Docker에 8GB 할당) |
| 여유 디스크 | 40GB | 40GB | 40GB |
| 같은 장비에서 모델을 실행하는 경우 | 24GB NVIDIA GPU, 메모리 32GB, 디스크 80GB | 24GB NVIDIA GPU, 메모리 32GB, 디스크 80GB | 메모리 48GB, 디스크 80GB |

- 공통: Docker, 처음 설치할 때의 인터넷 연결, 연결할 AI 1개 이상(로컬 AI 또는 외부 서비스의 API 키)
- 소스를 내려받으려면 Git이 필요합니다. 설치 도구는 PC의 Git을 확인하고, 없으면 설치할지 묻습니다
- 일부 숫자는 추정값입니다. 상세 조건과 근거는 [최소 환경](docs/ko/install.md#최소-환경)을 참고하세요

```bash
git clone https://github.com/essetest/teamcode.git teamcode-src
cd teamcode-src
scripts/pc-setup.sh
```

- Windows는 WSL 터미널에서, Mac은 터미널에서 실행합니다. `~/teamcode`에 설치됩니다
- 설치 도구가 Git을 확인하고 소스 코드를 둘 곳을 묻습니다. 내장 Git 서버에 첫 저장소까지 만들 수 있습니다
- 마지막 단계에서 사용할 AI를 묻습니다. 나중에 바꾸려면 `~/teamcode/teamcode.sh ai`를 실행합니다
- `http://127.0.0.1:18000`을 엽니다. API 키는 `~/teamcode/teamcode.sh key`로 확인합니다
- VS Code에 `vscode-extension/team-code-<버전>.vsix`를 설치하고, F1을 눌러 `Team Code: 서버 연결`을 실행합니다
- 새 버전으로 업데이트하려면 `~/teamcode/teamcode.sh update`를 실행합니다. 백업한 뒤 교체하고, 실패하면 이전 버전으로 돌아갑니다. 0.3.0.7 이하에서는 [처음 한 번만 다른 방법](docs/ko/install.md#8-업그레이드와-되돌리기)을 씁니다
- 삭제하려면 `scripts/pc-setup.sh --uninstall`을 실행합니다. 노하우와 설정은 남습니다. 모두 지우려면 `--all`을 추가합니다. 상세 내용은 [삭제](docs/ko/install.md#11-삭제)를 참고하세요
- AI별 연결 방법은 [설치 매뉴얼 6장](docs/ko/install.md#6-ai-연결-필수)에, 전체 절차는 [설치 매뉴얼](docs/ko/install.md)에 있습니다

모델 없이 시험만 해 보려면 `scripts/build-images.sh sandbox`, `scripts/dev.sh setup`, `scripts/dev.sh test`를 차례로 실행합니다.

## 서버 설치와 접속 방식

```bash
scripts/build-images.sh

# VPN 전용 (기본값)
sudo deploy/teamcode.sh setup --vpn 10.8.0.0/24 --bind 10.8.0.1 --name teamcode.internal

# 직접 접속 (VPN 없이 HTTPS)
sudo deploy/teamcode.sh setup --access direct --name teamcode.example.com --allow 203.0.113.0/24

/srv/teamcode/teamcode.sh up
/srv/teamcode/teamcode.sh ai      # 사용할 AI 선택
```

- 두 setup 명령 중 하나만 실행합니다. 나중에 방식을 바꾸려면 `teamcode.sh access`를 사용합니다
- 직접 접속에서 `--allow`를 빼면 모든 주소의 접속을 받습니다. 상세 내용은 [접속 방식](docs/ko/install.md#4-접속-방식)을 참고하세요

## 문서

| 문서 | 내용 |
| --- | --- |
| [설치](docs/ko/install.md) | PC, Mac, 서버, 오프라인 설치, 접속 방식, 모델, 업그레이드, 백업 |
| [사용](docs/ko/usage.md) | VS Code, 웹 화면, 작업 맡기기, 여러 AI의 협업, 노하우, 메신저 |
| [Telegram·Slack 연결](docs/ko/messengers.md) | 봇과 앱 만들기, 서버 설정, 계정 연결, 명령, 문제 해결 |
| [관리](docs/ko/admin.md) | 사용자, 저장소, AI 팀원, 규칙, 효과 측정, 모델 교체, 문제 해결 |
| [개발](docs/ko/development.md) | 소스 구조, 개발 환경, 테스트, 기능 추가 |
| [변경 이력](CHANGELOG.md) · [기여 방법](CONTRIBUTING.md) · [보안](SECURITY.md) | |

## 현재 상태와 제한

TeamCode는 초기 버전(0.x)입니다. 실제 업무에 쓰기 전에 직접 시험해 보세요.

- AI에게 주는 지시문은 한국어로 작성되어 있습니다. AI는 선택한 언어로 답합니다
- 서버의 자동 검증은 Maven을 쓰는 Java만 지원합니다. VS Code의 대화 작업에는 언어 제한이 없습니다
- Ollama 연결은 CPU에서 작은 모델로 시험했습니다
- 협업은 작은 예제에서 로컬 모델로만 시험했습니다. Mac에서는 Qwen4-35B로 부분 2개짜리 예제 1건을 끝까지 실행했습니다. 외부 AI가 참여하는 협업은 시험하지 않았습니다. 자동 검증이 결함을 놓친 적이 있으므로 최종 승인 전에 코드를 확인하세요
- 업무 지원은 가짜 모델 서버와 가상의 예시로만 시험했습니다. 실제 모델이 쓰는 답의 품질은 확인하지 않았습니다. 점검을 통과한 답도 틀릴 수 있으므로 실행하기 전에 확인하세요
- LM Studio, vLLM, OpenRouter, OpenAI, Anthropic, Gemini, Telegram, Slack, Mattermost, Claude Code, Codex는 실제 서비스가 아니라 모의 서버 또는 연결 규격으로만 시험했습니다
- 노하우의 효과는 작은 예제 저장소에서만 확인했습니다. 실제 업무에서의 효과는 [측정 기능](docs/ko/admin.md#6-효과-측정)으로 확인하세요
- Secure Coding 조언은 규칙으로 찾을 수 있는 약점만 찾습니다. 공식 진단이나 사람의 검토를 대신하지 않습니다
- 비밀 정보 가림은 알려진 형식만 찾습니다. 저장소에 있는 비밀번호는 먼저 지우세요

## 라이선스

[Apache License 2.0](LICENSE)을 따릅니다. 외부 소프트웨어와 모델의 라이선스는 [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md)에 있습니다.
