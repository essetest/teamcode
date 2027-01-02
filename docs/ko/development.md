# TeamCode 개발 매뉴얼

[English](../en/development.md) | [日本語](../ja/development.md) | **한국어** · [문서 목록](../../README.ko.md#문서)

## 1. 구조

| 컨테이너 | 역할 |
| --- | --- |
| proxy | 유일한 접속 창구. 허용 대역 확인, HTTPS, 파일 내려받기 |
| gateway | 인증, 모델 중계, 노하우 제공·기록, 웹 화면, MCP |
| worker | 위임 작업, 검증 |
| runner | 격리 컨테이너 실행. Docker 제어 권한 보유, 네트워크 없음 |
| scheduler | 10분 색인, 매일 01시 야간 작업 |
| messenger | Telegram, Slack, Mattermost 연결 |
| db, migrate | 경험 DB(PostgreSQL, pgvector), DB 구조 갱신 |
| llm, embed, rerank, git | 선택 구성: 모델, 의미 검색, 순위 조정, 내부 Git |
| ide-\<이름> | 개발자별 VS Code |

| 폴더 | 내용 |
| --- | --- |
| `teamcode/` | 서버 프로그램 (Python) |
| `vscode-extension/` | VS Code 확장 (TypeScript), OpenCode 연결 |
| `db/` | DB 구조. 변경 시 다음 번호의 파일 추가, 기존 파일 수정 금지 |
| `config/teamcode.yaml` | 전체 설정과 기본값 |
| `deploy/` | 관리 도구 `teamcode.sh`, `compose.yaml`, 이미지, 버전 고정표 `versions.env` |
| `scripts/` | PC 설치, 이미지 생성, 반입 묶음, 개발·시험, 켜기·끄기 |
| `evals/`, `train/` | 평가 과제, LoRA 학습 |
| `samples/`, `tools/`, `tests/` | 예제 저장소, 가짜 모델 서버, 자동 시험 |

## 2. 개발 환경

준비: Linux, WSL 또는 Mac, Python 3.12 이상, Docker, Git, 인터넷

```bash
scripts/build-images.sh sandbox     # 검증용 이미지
scripts/dev.sh setup                # 가상환경, 시험용 DB, 예제 저장소
scripts/dev.sh test                 # 서버 시험 약 400개, 약 4분. 모델 불필요
scripts/dev.sh test tests/test_team.py
scripts/dev.sh gateway              # 시험용 서버 http://127.0.0.1:8000
scripts/dev.sh stop
```

- root 계정에서는 격리 실행이 거부됨. 일반 계정 사용
- 시험용 DB와 데이터 폴더(`~/teamcode-dev`)는 운영 데이터와 분리
- 사내 TLS 검사 장비 사용 시: `EXTRA_CA=<인증서 파일>` 지정 후 이미지 생성

## 3. VS Code 확장

준비: Node.js 22 이상

```bash
cd vscode-extension
npm ci
npm run check
npm run test:unit
npm run package             # team-code-<버전>.vsix 생성
```

실제 VS Code 자동 시험. `scripts/dev.sh gateway` 실행 상태 필요

```bash
export TEAMCODE_TEST_URL=http://127.0.0.1:8000 TEAMCODE_TEST_KEY=<API 키>
TEAMCODE_TEST_ENGINE=builtin node test/run.mjs <VS Code 실행 파일> mock
TEAMCODE_TEST_ENGINE=builtin node test/run.mjs <VS Code 실행 파일> chat
```

- OpenCode 엔진 시험: `TEAMCODE_TEST_ENGINE=opencode`, `TEAMCODE_OPENCODE=<실행 파일>`
- 팀 대화 시험: `talk`. `TEAMCODE_TEST_PEER=<다른 사용자의 키>`, `TEAMCODE_TEST_REPO`, `TEAMCODE_TEST_CLONE` 추가
- OpenCode는 고치지 않은 고정 버전을 별도 프로세스로 실행. 서버 주소와 API 키는 전달하지 않음

## 4. 목적별 수정 위치

| 목적 | 수정 위치 | 시험 |
| --- | --- | --- |
| VS Code 대화 지시문·도구 | `client.py`의 `SYSTEM`, `TOOLS`. 새 도구는 확장의 `tools.ts`도 추가 | `test_sessions.py` |
| 위임 작업 지시문·도구 | `agent.py` | `test_flow.py` |
| 협업: 단계 순서, 지시문, 범위 제한 | `collab.py`. 단계마다 `tasks` 1건으로 실행하며 순서는 `kick`이 결정 | `test_collab.py` |
| 업무 지원: 지시문, 점검, 노하우 저장 | `jobs.py`. 위험한 명령 형식은 `_DANGER`, `_CAUTION`. 업무 공간과 매뉴얼은 `desks.py` | `test_jobs.py` |
| 팀 대화, AI의 답 | `talk.py`. 화면은 확장의 `talk.ts`, `media/chat.js` | `test_talk.py`, 확장 `talk` |
| 노하우 대화, 대화 자동 정리 | `knowhow.py`, `harvest.py` | `test_knowhow.py`, 확장 `chat`, `talk` |
| 확장의 작업 방식, 첨부, 지난 대화 | `agent.ts`, `attach.ts`, `history.ts` | 확장 `chat` |
| 성공·실패 판정 | `sessions.py`의 `judge` | `test_sessions.py` |
| 규칙 승인 권한 | `team.py`의 `can_approve` | `test_team.py` |
| 저장소 등록, Git 서버별 안내와 인증 | `repos.py`, `gitauth.py`의 `SERVICES`. 서버 메뉴는 `admin.py`의 `repo_menu` | `test_repos.py` |
| 내장 Git에 저장소·계정 만들기, 권한 맞춤 | `forge.py`. 주기 실행은 `scheduler.py` | `test_forge.py` |
| AI 연결: 선택 가능한 서비스 | `connect.py`의 `SERVICES`. 서버 메뉴는 `deploy/teamcode.sh`의 `ai_menu` | `test_connect.py` |
| AI 서비스별 통신 형식 | `providers.py` | `test_team.py` |
| 메신저 | `messenger.py`의 `KINDS` | `test_messenger.py` |
| 검사 항목 | `verifier.py`의 `verify` | `test_flow.py` |
| 보안 조언 규칙 | `config/secure.yaml`, Java 흐름 분석은 `secure.py` | `test_secure.py` |
| 비밀 정보 형식 | `mask.py`의 `_RULES` | `test_unit.py` |
| API | `gateway.py`. 권한 확인 `need(...)`, `repo_for(...)` 필수 | 해당 시험 |
| AI 팀원 권한 | `members.py`의 `ALLOWED`. 목록에 없는 API는 모두 거부 | `test_members.py` |
| 접속 방식 | `deploy/teamcode.sh`의 `access_values`, `gateway.py`의 `check_address` | `test_team.py` |
| 화면 문구와 번역 | [5장](#5-화면-문구와-번역) | `test_i18n.py`, 확장 단위 시험 |

## 5. 화면 문구와 번역

원문은 한국어. 소스의 한국어 문구가 번역표의 열쇠

| 대상 | 소스에 쓰는 방법 | 번역표 |
| --- | --- | --- |
| 서버, CLI, 메신저 | `tr("문구")`, `say(f"문구 {값}")`. 요청 오류는 `HTTPException`의 한국어 문구를 자동 번역 | `teamcode/translations/{en,ja}.json` |
| 웹 화면 | `` T("문구") ``, `` T`문구 ${값}` `` | `teamcode/translations/web.{en,ja}.json`, 사용법은 `help.{ko,en,ja}.html` |
| VS Code 확장 | `` T("문구") ``, `` T`문구 ${값}` `` | `vscode-extension/i18n/{en,ja}.json` |
| VS Code 메뉴와 설정 설명 | `vscode-extension/manifest.mjs` | 같은 파일과 `package.nls*.json` |
| 설치·관리 스크립트 | `say "한국어" "English" "日本語"` | 없음 |

- 값의 자리는 번역표에 `{0}`, `{1}`로 기록. 순서 변경 가능
- 빠진 번역은 한국어로 표시되고 `tests/test_i18n.py`와 확장 단위 시험이 실패
- AI 지시문과 DB에 저장하는 상태·항목 이름은 한국어 유지. 표시할 때 번역
- 다른 언어로 시험: `TEAMCODE_TEST_LANG=en node test/run.mjs <VS Code> lang`

## 6. 버전 올리기

1. 같은 번호로 변경: `VERSION`, `pyproject.toml`, `teamcode/__init__.py`, `deploy/sandbox/tools-pom.xml`, `vscode-extension/package.json`, `package-lock.json`, `opencode-plugin/package.json`
2. `CHANGELOG.md`와 세 언어의 문서 갱신
3. 전체 시험 → `v<버전>` 태그 push. GitHub Actions가 확장과 소스 묶음을 릴리스 초안에 첨부

- 자잘한 수정판은 4자리(예: 0.2.1.1) 가능. VS Code 확장은 3자리만 가능하므로 `vscode-extension/`의 번호는 확장이 바뀔 때만 변경
- 외부 구성요소를 추가·변경한 경우: `THIRD-PARTY-NOTICES.md` 갱신
