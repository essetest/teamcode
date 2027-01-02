# TeamCode 관리 매뉴얼

[English](../en/admin.md) | [日本語](../ja/admin.md) | **한국어** · [문서 목록](../../README.ko.md#문서)

## 1. 사용자

웹 화면 `팀원` → `사람 팀원 등록` (admin 권한). 이름, 권한, 사용할 저장소 선택 → 접속 키와 접속 안내문 발급. 명령으로도 가능

```bash
teamcode.sh admin user-add <이름> --role user
teamcode.sh admin repo-grant <저장소> <이름1> <이름2>
teamcode.sh admin user-off <이름>                       # 사용 중지. 되돌릴 수 있음
teamcode.sh admin user-del <이름>                       # 삭제. 되돌릴 수 없음
```

| 권한 | 가능 작업 |
| --- | --- |
| user | 질문, 수정, 작업 위임, 규칙 제안. 담당 모듈의 규칙 승인 |
| reviewer | user + 저장소·프로젝트 규칙 승인, 스킬 승인 |
| admin | reviewer + 조직 공통 규칙 승인, AI 팀원 등록, 모델 배포 |
| auditor | 조회 전용 |

- API 키: 등록 시 1회만 표시. 분실 시 웹 화면 `팀원` → 이름 선택 → `접속 키 다시 발급`

### 1.1 사용 중지와 삭제

| 구분 | 사용 중지 | 삭제 |
| --- | --- | --- |
| 용도 | 휴직, 키 분실, 이상 동작 | 퇴사, 잘못 등록 |
| 되돌리기 | 가능 (`다시 사용`) | 불가 |
| 접속 | 바로 차단 | 바로 차단 |
| 팀원 목록 | 남음 | 사라짐 |
| 저장소 권한, 담당 구역, 메신저 연결 | 유지 | 제거 |
| 작업 기록, 대화, 노하우 | 유지 | 유지. 이름을 `이름 #번호`로 표시 |
| 같은 이름으로 다시 등록 | 불가 | 가능 |

- 웹 화면 `팀원` → 이름 선택 → `팀원 삭제` (admin 권한). AI 팀원은 `중지` 옆의 `삭제`
- 책임지는 AI 팀원이 있는 사람: 새 책임자에게 넘기거나 함께 삭제. 명령은 `--sponsor <새 책임자>` 또는 `--with-ai`. 새 책임자에게 권한이 없는 저장소는 AI 팀원도 사용 불가
- 본인 계정과 마지막 관리자는 삭제 불가
- 감사 기록에는 원래 이름 유지
- 내장 Git 계정: TeamCode에서 만든 저장소의 권한만 30초 안에 제거. 계정 자체는 남으므로 Git 화면에서 관리자가 삭제

## 2. 저장소와 프로젝트

### 2.1 웹에서 등록

웹 화면 → `저장소 관리` → `저장소 등록` (admin 권한). 저장소가 하나도 없으면 `새 협업`과 `새 작업`에도 `저장소 등록` 버튼 표시

1. 위치 선택 → 주소와 인증 입력 → `연결 확인`
2. 이름, 기준 브랜치, JDK, 프로젝트, 사용할 팀원 선택 → `등록`
3. 서버가 소스 받기, 색인, Maven 의존성 수집을 차례로 진행. 완료 후 `새 협업`, `새 작업`에서 선택 가능

| 위치 | 필요한 입력 |
| --- | --- |
| GitHub, GitLab, Bitbucket, Gitea, 그 밖의 Git | `https://` 주소 + 토큰 또는 비밀번호, 또는 `ssh://`·`git@` 주소 + SSH 키. 공개 저장소는 인증 없음 |
| 내장 Git | 목록에서 선택. 설치: `teamcode.sh git builtin` |
| 새 저장소 (내장 Git) | 이름만 입력. 첫 커밋이 있는 비공개 저장소 생성 후 바로 등록 |
| 소스만 있는 폴더 | 목록에서 폴더 선택 → 이름 입력. 내장 Git에 복사해 등록. 원본 폴더는 그대로 유지 |
| 이 서버의 폴더 | 목록에서 선택. 폴더 지정: `teamcode.sh git local <폴더>`. 폴더는 한 곳만 지정 가능하며, 바꾸면 이전 폴더에서 등록한 저장소는 갱신 불가 |

- 토큰 권한: 저장소 읽기만 필요. GitHub는 fine-grained token의 `Contents: Read-only`
- SSH 키: `SSH 키 새로 만들기` → 표시된 공개키를 Git 서버의 Deploy key로 등록. 가지고 있는 개인키도 사용 가능. 첫 접속 때 표시되는 서버 키 지문을 Git 서버의 공식 안내와 비교
- 사내 인증서, 프록시: `추가 설정`에 입력. `https://` 주소에서만 사용 가능
- 토큰, 비밀번호, 개인키는 암호화해 보관하고 화면과 기록에 다시 표시하지 않음. 백업에는 암호화 키도 포함되므로 백업 폴더 보호 필요
- 접속 정보는 같은 Git 서버의 여러 저장소에서 재사용. 토큰 만료 시 `접속 정보`에서 한 번만 교체
- 새 커밋은 10분마다 자동 반영. 바로 반영하려면 `지금 갱신`
- 이미 있는 저장소는 읽기만 함. 원본에 커밋하거나 push하지 않음
- 등록 해제: 노하우와 작업 기록은 유지, `다시 사용`으로 복구. 기록이 없는 저장소는 완전히 삭제
- 새 작업의 자동 검증은 Maven 기반 Java 저장소만 지원. 그 밖의 저장소는 질문과 VS Code 작업에 사용
- 비어 있는 저장소에서도 새 작업 가능: AI가 JUnit 5.14.1(또는 JUnit 4.13.2) 기본 구성으로 `pom.xml`부터 작성. 다른 라이브러리가 필요하면 그 의존성을 넣은 `pom.xml`을 먼저 push
- 지원하지 않는 접속: 클라이언트 인증서(mTLS), 프록시를 거치는 SSH, 암호화하지 않은 `git://`
- 터미널에서 같은 등록: `teamcode.sh repo`. 내장 Git이 없을 때 새 저장소를 고르면 내장 Git부터 설치하고 계속 진행

### 새 저장소와 소스 폴더 (내장 Git)

`저장소 관리` → `새 저장소 만들기`, 또는 `저장소 등록` → `소스만 있는 폴더`

- 내장 Git이 없으면 설치 명령 표시. 서버를 설치한 장비에서 실행한 뒤 새로고침
- 소스 폴더의 위치: `teamcode.sh git local <폴더>`로 지정한 폴더 안. 지정하지 않았으면 `~/teamcode/repos`에 복사
- 올리지 않는 파일: `.env`, 개인키, 인증서 같은 비밀 파일, `target`·`node_modules` 같은 생성 폴더, `.gitignore`에 적힌 파일. 제외한 항목은 등록 후 표시. 소스 안에 적힌 비밀번호는 찾지 못하므로 미리 제거
- 한도: 파일 50,000개, 파일당 100MB, 전체 1GB
- 저장소의 소유자는 서버 계정 `teamcode`. 만들기는 admin만 가능

### 내장 Git 계정과 권한

1. `저장소 관리` → 저장소 선택 → 팀원 옆의 `Git 계정 만들기`. `팀원` 화면에서도 가능
2. 한 번만 표시되는 임시 비밀번호를 본인에게 전달
3. 본인이 `<웹 주소>/git/`에 로그인해 비밀번호 변경. 그 전에는 clone, push 불가
4. 저장소 화면에 표시된 주소로 `git clone`

- TeamCode에서 만든 저장소: `사용할 팀원`에 있는 사람에게 Git 쓰기 권한 자동 적용. 감사자는 읽기만 가능. 팀원 변경은 30초 안에 반영되므로 Git 화면에서 공동작업자를 따로 추가할 필요 없음
- Git 화면에서 사람이 직접 만든 저장소: 그 저장소의 소유자가 Git 화면에서 권한 지정
- 팀원과 같은 이름의 Git 계정은 자동 연결. 다른 이름의 기존 계정은 `Git 계정 만들기`에 그 이름을 입력해 연결

### 프로젝트와 담당 구역

웹 화면 `프로젝트` → `프로젝트 만들기` (admin 권한)

1. 이름, 저장소, 함께 일할 사람과 AI 팀원 선택 → `프로젝트 만들기`
2. 프로젝트 선택 → `담당 구역 추가` → 저장소, 폴더, 담당자 지정. 담당자는 그 구역의 규칙 승인 가능

- 팀원을 추가하면 프로젝트의 모든 저장소 사용 권한 부여
- 팀 대화의 참여자: 저장소 권한이 있는 사람과 AI 팀원

### 2.2 명령으로 등록과 설정

```bash
teamcode.sh add-repo <저장소> <Git 주소 또는 서버의 폴더> <JDK 17 또는 21> [브랜치]
teamcode.sh admin repo-alias <저장소> <개발자가 쓰는 다른 주소>
teamcode.sh admin project-set <프로젝트> --repos <저장소1> <저장소2>
teamcode.sh admin module-set <저장소> <모듈> --paths src/main/java/com/example/pay/ --owners <담당자1> <담당자2>
```

- 등록 → 색인 → Maven 의존성 수집. 이후 10분마다 자동 색인
- `add-repo`에 서버의 폴더를 지정한 경우: 새 커밋 반영 시 `add-repo` 재실행
- `add-repo`로 비공개 Git 서버를 쓰는 경우: `config/git-credentials`에 `https://<계정>:<암호>@<Git 서버>` 추가
- 사내 Maven 저장소: `data/m2-settings.xml` 작성
- `pom.xml` 변경: 기준 브랜치에 push하면 10분 안에 Maven 의존성을 자동으로 다시 수집. 바로 하려면 웹 화면의 `지금 갱신` 또는 `teamcode.sh admin repo-warm <저장소>`. 수집하는 동안 그 저장소의 새 작업은 대기
- 의존성 수집은 저장소의 빌드 설정과 테스트를 네트워크가 있는 격리 컨테이너에서 실행. push할 수 있는 사람을 모두 신뢰할 수 없으면 `config/site.yaml`의 `sandbox:` 아래에 `auto_deps: false`를 넣고 `지금 갱신`으로만 수집. AI가 작업 중에 쓴 `pom.xml`은 네트워크에 연결해 실행하지 않음

## 3. 개발자 연결

### 방식 1: 개발서버의 VS Code

```bash
teamcode.sh ide-add <이름> [SSH 공개키 파일]     # 브라우저 주소, 비밀번호, SSH 포트 출력
teamcode.sh ide-off <이름>                       # 중지. 홈 폴더 유지
```

- 브라우저: 출력된 주소와 비밀번호로 접속
- 설치된 VS Code: Remote-SSH 확장 → `ssh -p <포트> dev@<서버 이름>`. 공개키 등록 필요
- 최초 1회 F1 → `Team Code: 서버 연결` → API 키 입력
- 브라우저 VS Code는 제한 모드로 시작. 확인한 코드라면 왼쪽 아래 **Restricted Mode**를 눌러 폴더 신뢰. 그 전까지 확장은 파일 수정과 명령 실행 불가
- 개발자마다 컨테이너 1개, 최대 62명. 자원 한도는 `.env`의 `IDE_CPUS`(4), `IDE_MEMORY`(8g)

### 방식 2: 내 PC의 소스와 서버의 Git

1. VS Code에 확장 설치. 내려받기: `https://<서버 이름>/downloads/`
2. F1 → `Team Code: 서버 연결` → `https://<서버 이름>`, API 키 입력
3. 저장소 clone → 작업 → 커밋 → push

```bash
git clone https://<서버 이름>/git/teamcode/<저장소>.git
```

- 저장소 만들기, Git 계정, 주소 확인은 웹 화면의 `저장소 관리`. 상세는 [내장 Git 계정과 권한](#내장-git-계정과-권한)

- 어느 방식이든 같은 저장소의 노하우 공유

## 4. AI 팀원

| 방식 | AI가 일하는 곳 | 알맞은 경우 |
| --- | --- | --- |
| 서버 실행 | 서버의 격리된 폴더 | 항상 켜 둘 팀원, 간단한 작업 |
| VS Code 근무 | AI 전용 VS Code 창 | PC의 편집 환경과 오류 표시 사용 |
| 외부 AI 프로그램 | Claude Code, Codex, OpenCode 등 | 이미 쓰는 AI를 팀에 참여 |

### 4.1 등록

웹 화면 `팀원` → `AI 팀원 등록` 또는 명령 사용

1. 이름, 실행 방식, 책임자 입력
2. `사용할 AI` 선택: 메인 AI와 동일, 등록된 연결, 또는 `+ 새 AI 연결`. 새 연결은 서비스, 주소, API 키를 그 자리에서 입력
3. 모델 선택 → 역할과 저장소 선택 → `등록`. 등록 전에 AI 응답을 자동으로 시험

- 팀원마다 다른 클라우드 AI나 다른 로컬 AI 서버 지정 가능
- 외부 서비스를 고른 경우: 등록 후 표시되는 `외부 전송 허용 설정`에서 전송을 허용할 프로젝트 선택
- 외부 AI 프로그램(MCP)은 그 프로그램에서 AI를 선택하므로 `사용할 AI` 대신 서비스와 모델 이름 입력

```bash
teamcode.sh admin ai-add <이름> --runner server --sponsor <책임자> --about "주문 모듈 담당" --repos <저장소1> <저장소2>
teamcode.sh admin ai-add <이름> --runner vscode --sponsor <책임자> --repos <저장소>
teamcode.sh admin ai-add <이름> --runner mcp --provider <서비스> --model <모델 이름> --sponsor <책임자> --repos <저장소>
teamcode.sh admin ai-list
teamcode.sh admin ai-set <이름> off       # 중지. on 다시 사용, key 접속 키 재발급, edit 내용 변경, delete 삭제
```

- 책임자(사람) 1명 필수. 책임자가 권한을 가진 저장소만 지정 가능
- `--provider`: 코드가 전달되는 서비스. 사내 모델은 `local`. 실제와 다르면 가림과 전송 기록이 적용되지 않으므로 정확히 입력
- 접속 키: VS Code 근무와 외부 AI 프로그램만 발급. 1회만 표시

### 4.2 AI 팀원이 사용할 AI

- 지정하지 않으면 메인 AI와 동일. 팀원마다 다른 AI 지정 가능
- 등록할 때 선택. 나중에 변경: 웹 `AI 연결` → 팀원 옆의 `변경`, VS Code `AI 연결 설정`, 또는 아래 명령

```bash
teamcode.sh ai use <AI 팀원> <연결> <모델>
teamcode.sh ai use <AI 팀원> main          # 메인 AI와 동일
```

- 외부 AI 프로그램 팀원은 그 프로그램에서 선택
- 연결 등록과 외부 전송 허용: [설치 매뉴얼 6장](install.md#6-ai-연결-필수)

### 4.3 VS Code 근무

1. 저장소를 AI 전용 폴더에 새로 복제
2. AI 전용 창 열기: `code --user-data-dir <AI 전용 자료 폴더> <복제한 폴더>`
3. 확장 설치 → `Team Code: 서버 연결` → AI 팀원의 접속 키 입력
4. F1 → `Team Code: AI 근무 시작`

- 작업마다 `ai/<작업 번호>` 브랜치에서 수정 → 서버에 제출 → 검증 실패 시 다시 수정(최대 3회)
- 원격 저장소에 직접 올리지 않음
- 실행 가능한 명령: 설정 `teamcode.member.commands`에 적은 것만. 기본은 모두 거부
- VS Code를 켤 때 자동 시작: 설정 `teamcode.member.autoStart`

### 4.4 외부 AI 프로그램 (MCP)

```bash
# Claude Code
claude mcp add --transport http teamcode <서버 주소>/mcp --header "Authorization: Bearer ${TEAMCODE_AI_KEY}"
# OpenCode 2.6 이상
opencode mcp add teamcode --url <서버 주소>/mcp --header "Authorization=Bearer {env:TEAMCODE_AI_KEY}"
```

```toml
# Codex: ~/.codex/config.toml
[mcp_servers.teamcode]
url = "<서버 주소>/mcp"
bearer_token_env_var = "TEAMCODE_AI_KEY"
```

- 팀 대화: `team_messages` 도구로 나를 부른 글을 읽고 `send_message`로 답변. 프로그램이 접속했을 때만 답하므로 필요하면 `팀 대화도 확인해 답변` 지시 추가
- 첫 지시 예: `teamcode 도구로 맡은 작업을 확인하고 하나씩 처리해 제출. 검증 결과까지 확인`
- 가림과 전송 기록은 TeamCode가 돌려주는 내용에만 적용. 그 프로그램이 PC의 파일을 직접 읽어 보내는 내용은 통제 불가

### 4.5 협업에 참여할 AI

`새 협업`에는 서버가 실행하는 AI만 참여 가능: 서버 AI(메인 AI), `서버 실행` 방식의 AI 팀원

1. `AI 연결`에서 로컬 AI 또는 API 키로 Gemini, Claude 등을 등록
2. `팀원` → `AI 팀원 등록` → 실행 방식 `서버 실행`, 사용할 AI 선택, 저장소 지정
3. 외부 AI는 그 저장소의 프로젝트에 외부 전송 허용 필요

- 구독만 있는 Claude Code, Codex와 VS Code 근무 팀원은 참여 불가
- 진행 AI: 참여 AI 중 성능이 가장 좋은 모델 선택. 시험에서 작은 모델(Gemma 4 E4B)은 합치기 단계를 끝내지 못했고, Qwen4-35B는 완료
- 소요 시간: 작은 예제를 로컬 모델로 시험한 협업 1건에 7~81분. 모델 속도에 따라 큰 차이
- 맡은 역할에 잘하는 일을 적어 두면 진행 AI가 담당을 나눌 때 참고
- 동시에 실행하는 단계: `sandbox.concurrency`(기본 4), 모델 호출: `agent.llm_concurrency`(기본 3). 로컬 GPU 1대에서는 동시에 실행해도 전체 시간이 크게 줄지 않을 수 있음
- 기본값 변경: `config/site.yaml`의 `collab`

| 항목 | 기본값 | 내용 |
| --- | --- | --- |
| `max_parts` | 4 | 나누는 부분의 최대 개수 |
| `tries` | 3 | 부분 1개의 최대 검증 횟수 |
| `returns` | 2 | 전체 시험 실패 후 되돌리는 최대 횟수 |
| `questions` | 5 | 담당 AI가 진행 AI에게 묻거나 요청할 수 있는 횟수 |
| `max_tokens` | 2000000 | 협업 1건의 외부 AI 사용 한도 |
| `max_minutes` | 120 | 협업 1건의 작업 시간 한도(분). 사람을 기다린 시간 제외 |

## 5. 노하우 준비와 정리

```bash
teamcode.sh admin history-import <저장소> --since "2 years ago"        # Git 이력의 결함 수정·되돌림
teamcode.sh admin incident-import <저장소> /data/incidents.csv         # 장애 대장 (<설치 폴더>/data 에 저장)
teamcode.sh admin memory-add <저장소> "<제목>" /data/<파일>.txt         # 문서 1건
teamcode.sh admin guide <저장소> --module <모듈> > guide.md            # 신규 인력 안내서
teamcode.sh admin curate                                              # 정리 즉시 실행 (매일 밤 자동)
```

- CSV 첫 줄: `번호,제목,증상,원인,조치,파일,일자`. 번호·제목·조치 필수, 파일은 `;`로 구분
- 정리 기준: `site.yaml`의 `knowledge`

### 대화 자동 정리 설정

`config/site.yaml`에 추가 → `teamcode.sh up`. 정리에는 노하우 AI 사용. 지정하지 않으면 메인 AI

```yaml
chat_notes:
  enabled: true        # false: 자동 정리 중지. `중요 내용 정리` 단추는 계속 사용 가능
  quiet_minutes: 10    # 마지막 글 이후 기다리는 시간(분)
```

### 업무 공간

유지보수와 일반업무의 사람, AI, 매뉴얼, 노하우를 모아 두는 곳. 소스 코드가 있는 시스템은 등록 저장소를 그대로 공간으로 사용 가능. 사용법: [사용 매뉴얼](usage.md#업무-지원-유지보수와-일반업무)

1. 웹 화면 `업무 지원` → `업무 공간` → `업무 공간 만들기` (admin 권한)
2. 이름, 사람, AI 팀원 선택. AI 팀원은 `서버 실행` 방식만 가능하고 책임자도 함께 선택. 선택하지 않으면 서버 AI만 사용
3. 공간을 열어 매뉴얼 등록. `기존 장애·업무 대장`에 CSV를 올리면 줄마다 노하우 1건으로 등록 (reviewer, admin. 한 번에 3,000건)

- AI가 서로 점검하려면 다른 모델을 쓰는 AI 팀원을 2명 이상 추가하는 것을 권장
- 외부 AI는 공간이 속한 프로젝트에 전송을 허용한 경우에만 사용 가능. 프로젝트가 없는 공간은 외부 전송 불가
- 학습 데이터: 기본은 제외. `해결한 업무를 LoRA 학습 데이터에 포함`을 선택한 공간만 `export-dataset`에 포함. 요청과 첨부 일부가 들어가므로 내용 확인 후 선택
- 쓰지 않는 공간: `변경` → `사용 안 함`. 기록과 노하우는 보관
- `knowledge-export` 파일에는 업무, 매뉴얼 원문도 포함. 저장소에 커밋하거나 외부에 공유 금지

`config/site.yaml`에 추가 → `teamcode.sh up`

```yaml
jobs:
  revisions: 1         # 점검에서 고칠 점이 나왔을 때 다시 쓰는 횟수. 0: 지적만 표시
  max_lost: 3          # 연결 오류로 다시 시도하는 최대 횟수
  retry_seconds: 30    # 다시 시도하기 전 기다리는 시간(초)
```

## 6. 효과 측정

방법 A (권장): 같은 과제를 노하우 유무로 각각 실행해 비교. 30~50개 권장

```bash
teamcode.sh admin eval off-01 --dir /data/evals
teamcode.sh admin eval on-01 --dir /data/evals --knowledge
teamcode.sh admin effect --evals off-01 on-01
```

방법 B: 실제 작업 일부에 노하우를 제공하지 않고 비교. `site.yaml`의 `knowledge.measure_percent: 10` → `teamcode.sh admin effect`

- 방법 B는 팀원에게 미리 알리고, 측정 후 0으로 복구
- 오차 범위가 0을 포함하면 효과 미확인으로 처리
- 과제 작성법: [`evals/README.md`](../../evals/README.md)

### 검색 품질

```bash
teamcode.sh admin search-eval                                   # 함께 제공하는 가상 질문 38개
teamcode.sh admin search-eval --save /data/before.json
teamcode.sh admin search-eval --compare /data/before.json       # 5%p 넘게 나빠지면 실패
teamcode.sh admin search-eval --file /data/search-team.yaml     # 팀의 실제 질문
```

| 가상 질문의 정답 포함률 | 의미 검색 끔 | bge-m3 사용 |
| --- | --- | --- |
| 전체 | 60% | 80% |
| 같은 뜻, 다른 단어 | 14.3% | 57.1% |

- 의미 검색 사용 권장. 관련도 하한은 `site.yaml`의 `search.min_similarity`

## 7. 모델 교체

노하우는 모델 밖의 DB에 글로 저장. 새 모델을 연결하면 바로 사용

- 다른 AI 서비스나 모델로 바로 변경: `teamcode.sh ai` 또는 웹 `AI 연결`. 이전 모델은 삭제하지 않고 보관
- 노하우 AI를 따로 지정한 경우 메인 AI를 바꿔도 노하우 AI는 그대로. 변경은 `teamcode.sh ai use knowhow <연결> <모델>`
- 기본 모델 서버의 모델을 평가 후 교체하는 경우: 아래 순서

```bash
teamcode.sh backup
teamcode.sh admin knowledge-export /data/knowledge.jsonl
teamcode.sh admin handover <새 버전 이름> --base <새 모델 이름>
# .env 의 CODE_MODEL, site.yaml 의 model.label 변경 → teamcode.sh up
teamcode.sh admin eval new-01 --version <새 버전 이름> --dir /data/evals --knowledge
teamcode.sh admin deploy <새 버전 이름> --stage active
```

- 다른 서버로 이동: `teamcode.sh admin knowledge-import /data/knowledge.jsonl --user <사용자>`
- 내보낸 파일에는 소스 일부 포함. 외부 공유 금지
- 임베딩 모델 교체: `site.yaml`의 `embed.dim` 변경 → `admin reembed` → `admin index --full`

## 8. LoRA 학습 (선택)

노하우 제공만으로 부족하고, 품질 A등급 작업이 500건 이상 쌓인 경우에만 검토. 추론에 쓰지 않는 GPU 필요

```bash
H=<설치 폴더>; V=site-v1; BASE=<safetensors 모델 폴더>
$H/teamcode.sh admin repo-train <저장소> on
python3 -m venv ~/train-venv && ~/train-venv/bin/pip install -r train/requirements.txt
$H/teamcode.sh admin export-dataset /data/train/$V --evals /data/evals
~/train-venv/bin/python train/train_lora.py sft --model $BASE --data $H/data/train/$V/sft.jsonl --out ~/train/$V
PY=~/train-venv/bin/python train/convert.sh <llama.cpp 소스> $BASE ~/train/$V $H/models/lora/$V.gguf
# .env: LORA_ARGS=--lora-scaled /models/lora/site-v1.gguf:0   → teamcode.sh up
$H/teamcode.sh admin version-add $V --base <모델 이름> --lora /models/lora/$V.gguf
$H/teamcode.sh admin eval $V-01 --version $V --dir /data/evals
$H/teamcode.sh admin compare <기존 평가> $V-01
$H/teamcode.sh admin deploy $V --stage canary
```

- `:0` 필수. 생략 시 LoRA가 모든 요청에 적용
- 외부 모델이 만든 결과는 기본적으로 학습에서 제외. 서비스 약관 확인 후 `dataset.external_outputs` 변경

## 9. 메신저 설정

| 메신저 | 준비 | 기본 전송 범위 |
| --- | --- | --- |
| Telegram | BotFather에서 봇 생성 → `TELEGRAM_BOT_TOKEN` | 작업 번호와 상태 |
| Slack | Socket Mode 앱, 권한 `chat:write`, `im:history`, 이벤트 `message.im` → `SLACK_BOT_TOKEN`, `SLACK_APP_TOKEN` | 작업 번호와 상태 |
| Mattermost | 봇 계정 → `MATTERMOST_URL`, `MATTERMOST_TOKEN` | 지시 요약·교훈·규칙 포함 |

단계별 방법은 [Telegram·Slack 연결](messengers.md) 참고. 요약: `secrets.env`에 토큰 입력, `site.yaml`에 아래 내용 추가 → `teamcode.sh down` → `teamcode.sh up`

```yaml
messenger:
  enabled: true
  platforms:
    telegram: {enabled: true}
```

- 서버가 메신저로 나가는 연결만 사용. 들어오는 포트 없음

## 10. 화면 언어

메신저의 답, 서버 명령의 출력, 야간 작업이 쓰는 교훈, 언어를 고르지 않은 사용자의 화면에 적용

```bash
teamcode.sh lang            # 현재 언어
teamcode.sh lang en         # ko, en, ja. 변경 후 자동으로 다시 시작
```

- 새 설치: `teamcode.sh setup --lang en`, `scripts/pc-setup.sh --lang en`. 생략 시 설치 화면에서 선택
- 0.1.8 이하에서 업그레이드한 서버는 한국어로 시작
- 이미 저장된 교훈은 번역하지 않음. 상황·시도·결과·교훈 같은 항목 이름만 각자의 언어로 표시
- 결함·장애 대장 CSV의 첫 줄은 세 언어의 열 이름 모두 사용 가능
- 번역 추가·수정 방법: [개발 매뉴얼](development.md#5-화면-문구와-번역)

## 11. Secure Coding 설정

조언 내용과 사용법: [사용 매뉴얼](usage.md#6-secure-coding-조언). 설치 후 추가 설정 없이 동작. 변경은 `site.yaml`

```yaml
secure:
  enabled: true              # false: 전체 끄기
  block: true                # false: AI 제출물의 높음 약점도 확인 표시만
  disabled: [empty-catch]    # 사용하지 않을 규칙
  custom:                    # 현장 규칙
    - id: old-api
      name: 구형 연계 모듈 사용 금지
      level: medium          # high, medium, low
      why: 지원 종료로 보안 수정 없음
      fix: NewClient 사용
      patterns: {java: ['\bOldClient\b']}
```

- 적용: `teamcode.sh up`. 확장을 다시 설치할 필요 없음
- 기본 규칙 목록: 웹 화면 `프로젝트` → `Secure Coding`, 원본은 `config/secure.yaml`
- 현황: 같은 화면에서 자주 나온 약점과 해결 건수 확인. 사람 이름은 기록하지 않음
- 기존 소스 전체 점검: `python -m teamcode.secure <폴더>`. 높음 약점이 있으면 종료 코드 1
- 여러 메서드에 걸친 흐름은 검증 이미지의 find-sec-bugs가 확인. 0.1.2 이하에서 만든 `teamcode-sandbox` 이미지는 다시 생성 필요

## 12. 정기 점검

| 주기 | 작업 | 명령·위치 |
| --- | --- | --- |
| 매일 | 서비스 상태, 야간 작업 결과 | `teamcode.sh status`, `teamcode.sh logs scheduler` |
| 매주 | 작업 수, 실패 사유, 응답 시간 | `teamcode.sh admin stats` |
| 매주 | 확인 필요 노하우, 규칙·스킬 초안 | 웹 화면 노하우, 스킬 |
| 매주 | 외부 전송 기록 (사용 시) | 웹 화면 외부 전송 |
| 매주 | 디스크 여유 | `df -h`, `docker system df` |
| 매월 | 접속 방식과 허용 대역, 쓰지 않는 계정 | `teamcode.sh access` |
| 분기 | 복구 훈련 | [백업과 복구](install.md#9-백업과-복구) |

## 13. 알려진 제한

- 변경 영향: Java 메서드 이름 기준. 같은 이름의 다른 메서드 구분 불가
- 비밀 정보 가림: 알려진 형식만 탐지
- 테스트 결과: 악의적 코드가 조작할 가능성 존재. 사람의 검토 필수
- 서버 1대 구성만 지원. 조직 계정(SSO) 없음. 권한 연동은 TeamCode에서 만든 내장 Git 저장소만 지원
- 협업: 부분의 담당 범위는 파일과 폴더 단위. 협업 상태의 메신저 알림 없음
- 업무 지원: 웹 화면 전용. VS Code에는 노하우 검색만 제공. 첨부는 글로 된 파일만 가능
