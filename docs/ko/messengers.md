# Telegram·Slack 연결

[English](../en/messengers.md) | [日本語](../ja/messengers.md) | **한국어** · [문서 목록](../../README.ko.md#문서)

Telegram이나 Slack에서 TeamCode에 작업을 맡기고 알림을 받는 방법. 하나만 연결해도 되고 둘 다 연결해도 됨

| 단계 | 담당 | 횟수 |
| --- | --- | --- |
| [1. 시작 전 확인](#1-시작-전-확인) | 관리자 | |
| [2. Telegram 봇 만들기](#2-telegram-봇-만들기) 또는 [3. Slack 앱 만들기](#3-slack-앱-만들기) | 관리자 | 서버마다 1회 |
| [4. TeamCode 서버 설정](#4-teamcode-서버-설정) | 관리자 | 서버마다 1회 |
| [5. 내 계정 연결](#5-내-계정-연결) | 사용자 각자 | 메신저마다 1회 |
| [6. 사용](#6-사용) | 사용자 각자 | |

> 이 연결은 형식이 같은 모의 서버로만 시험했고, 실제 Telegram·Slack 서비스에서는 아직 시험하지 않았습니다. 안 되는 단계가 있으면 이슈로 알려 주세요. 이슈에 토큰은 적지 마세요.
>
> Telegram과 Slack의 화면 이름은 2026년 12월에 확인했으며 바뀔 수 있습니다.

## 1. 시작 전 확인

- 실행 중인 TeamCode 서버. [설치 매뉴얼](install.md) 참고
- 서버 설치 폴더의 파일을 수정할 권한. 기본 위치는 PC·Mac `~/teamcode`, 서버 `/srv/teamcode`. Windows는 WSL 터미널에서 진행
- 서버에서 외부로 나가는 HTTPS(443 포트). 서버가 메신저로 접속하는 방식이므로 들어오는 포트와 공인 주소는 불필요

| 메신저 | 허용할 접속 대상 |
| --- | --- |
| Telegram | `api.telegram.org` |
| Slack | `slack.com`과 하위 주소(`*.slack.com`). WebSocket 포함 |

인터넷이 없는 폐쇄망에서는 Telegram과 Slack 사용 불가. 대신 내부 서버에 설치한 Mattermost 사용. [관리 매뉴얼 9장](admin.md#9-메신저-설정) 참고

### 외부로 나가는 내용

| | `detail: false` (기본값) | `detail: true` |
| --- | --- | --- |
| 작업 번호와 상태 | 전송 | 전송 |
| 저장소 이름, 지시 요약 | 전송 안 함 | 전송 |
| 교훈과 규칙 | 전송 안 함 | 전송 |
| 코드 | 전송 안 함 | 전송 안 함 |

- **봇에게 입력한 글은 설정과 관계없이 Telegram 또는 Slack 서버를 거침.** 저장소 이름과 지시 내용도 포함. 비밀번호와 기밀 입력 금지
- 규칙 승인 요청은 `detail: false`에서도 규칙 번호, 적용 범위, 제안한 사람의 이름을 전송
- `detail: true`에서는 알려진 형식의 비밀값을 가리고 코드로 보이는 글을 제거. 형식으로 찾는 방식이라 놓칠 수 있음
- `teamcode.sh external`은 외부 AI 전송만 제어. 메신저는 켜지거나 꺼지지 않음

## 2. Telegram 봇 만들기

1. Telegram에서 [@BotFather](https://t.me/BotFather) 열기. 이름이 정확히 `@BotFather`인지 확인
2. `/newbot` 전송
3. 표시 이름 입력. 예: `TeamCode`
4. 사용자 이름 입력. 반드시 `bot`으로 끝나야 함. 예: `my_team_code_bot`
5. BotFather가 알려 준 토큰 복사. `1234567890:AA…` 형태

토큰은 비밀로 보관. 토큰을 가진 사람은 누구나 봇을 조종할 수 있음

- TeamCode 전용으로 새 봇 사용. 다른 프로그램이 같은 봇의 메시지를 받고 있거나 봇에 웹훅이 설정되어 있으면 TeamCode가 메시지를 받지 못함
- TeamCode 서버 1대에 봇 1개
- 선택: TeamCode는 단체방 메시지를 무시함. 봇을 단체방에 초대하지 못하게 하려면 BotFather에 `/setjoingroups` 전송 → `Disable` 선택

Slack을 쓰지 않으면 [4장](#4-teamcode-서버-설정)으로 이동

## 3. Slack 앱 만들기

앱을 설치할 수 있는 워크스페이스 필요. 워크스페이스에 따라 관리자의 앱 승인이 먼저 필요할 수 있음

### 3.1 앱 만들기

1. [api.slack.com/apps](https://api.slack.com/apps) 접속 → `Create New App`
2. 매니페스트(manifest)로 만들기 선택 → 워크스페이스 선택
3. 아래 내용을 YAML로 붙여 넣고 다음으로 이동 → 요약 확인 → `Create`

```yaml
display_information:
  name: TeamCode
features:
  app_home:
    home_tab_enabled: false
    messages_tab_enabled: true
    messages_tab_read_only_enabled: false
  bot_user:
    display_name: TeamCode
    always_online: false
oauth_config:
  scopes:
    bot:
      - chat:write
      - im:history
settings:
  event_subscriptions:
    bot_events:
      - message.im
  org_deploy_enabled: false
  socket_mode_enabled: true
  token_rotation_enabled: false
```

Socket Mode를 켜고, 봇과의 1:1 대화를 허용하고, TeamCode에 필요한 권한 2개만 부여하는 설정

<details>
<summary>매니페스트 없이 직접 설정하는 방법</summary>

| 메뉴 | 설정 |
| --- | --- |
| `Socket Mode` | `Enable Socket Mode` 켜기 |
| `OAuth & Permissions` → `Bot Token Scopes` | `chat:write`, `im:history` 추가 |
| `Event Subscriptions` | `Enable Events` 켜기 → `Subscribe to bot events`에 `message.im` 추가 → 저장 |
| `App Home` → `Show Tabs` | `Messages Tab` 켜기 → 사용자가 메시지를 보낼 수 있도록 허용 |

</details>

### 3.2 토큰 2개 받기

| 토큰 | 위치 | 시작 글자 |
| --- | --- | --- |
| 앱 토큰 | `Basic Information` → `App-Level Tokens` → `Generate Token and Scopes` → 이름 입력 → 권한 `connections:write` 추가 → `Generate` | `xapp-` |
| 봇 토큰 | `Install App` → `Install to Workspace` → `Allow` → `Bot User OAuth Token` 복사 | `xoxb-` |

- 앱 토큰은 매니페스트로 만들어지지 않으므로 항상 직접 생성
- 나중에 권한이나 이벤트를 바꾸면 `Install App`에서 앱 재설치
- TeamCode 서버 1대에 Slack 앱 1개. 서버 2대가 앱 하나를 같이 쓰면 메시지가 둘 중 한 곳에만 전달됨

## 4. TeamCode 서버 설정

아래 예는 PC 설치 폴더 기준. 서버에서는 `~/teamcode` 대신 `/srv/teamcode` 사용

1. `~/teamcode/secrets.env`를 편집기로 열고 `=` 뒤에 토큰 입력. 쓰지 않는 항목은 비워 둠. 따옴표와 공백 없이 입력

   ```bash
   nano ~/teamcode/secrets.env
   ```

   ```text
   TELEGRAM_BOT_TOKEN=1234567890:AA...
   SLACK_BOT_TOKEN=xoxb-...
   SLACK_APP_TOKEN=xapp-...
   ```

   같은 파일의 `TEAMCODE_SECRET_KEY`는 변경·삭제 금지. 없으면 저장된 AI 서비스 키를 읽을 수 없음

2. `~/teamcode/config/site.yaml`을 열고 맨 아래에 추가. 쓰지 않는 메신저의 줄은 제외. `messenger` 항목이 이미 있으면 새로 추가하지 말고 그 항목을 수정

   ```yaml
   messenger:
     enabled: true
     platforms:
       telegram: {enabled: true}
       slack: {enabled: true}
   ```

   들여쓰기는 탭이 아닌 공백 사용. 이 파일에는 토큰 입력 금지

3. TeamCode 다시 시작

   ```bash
   ~/teamcode/teamcode.sh down
   ~/teamcode/teamcode.sh up
   ```

   - 두 명령 모두 실행. `site.yaml`만 바꾼 경우 `up`만으로는 적용되지 않음
   - 서버 전체가 잠시 중지됨. 진행 중인 작업은 처음부터 다시 시작하므로 한가한 시간에 실행

4. 기록 확인. 나올 때는 Ctrl+C

   ```bash
   ~/teamcode/teamcode.sh logs messenger
   ```

   | 기록 | 의미 |
   | --- | --- |
   | `telegram 시작`, `slack 시작` | 연결 프로그램 시작 |
   | `Slack 연결` | Slack 접속 성공 |
   | `WARNING`이 있는 줄 | 접속 실패. [문제 해결](#8-문제-해결) 참고 |

   Telegram은 접속에 성공해도 별도 기록이 없음. 1분 동안 `WARNING`이 없으면 정상

### 더 자세한 내용 받기 (선택)

알림에 지시 요약 표시, 노하우 검색, 규칙 승인을 메신저에서 하려면 `detail: true` 추가. 메신저마다 따로 지정 가능. [외부로 나가는 내용](#외부로-나가는-내용)과 조직의 보안 규정을 먼저 확인

```yaml
messenger:
  enabled: true
  platforms:
    telegram: {enabled: true}
    slack: {enabled: true, detail: true}
```

수정 후 `teamcode.sh down`, `teamcode.sh up` 다시 실행

## 5. 내 계정 연결

사용자마다 각자 연결. 연결하지 않은 사람에게는 봇이 연결 방법만 안내

1. TeamCode 웹 화면 로그인 → `메신저` → `연결 코드 발급`. `연결 ABCD2345` 형태의 문구 표시
2. 봇과의 1:1 대화 열기
   - Telegram: 봇의 사용자 이름을 검색하거나 `https://t.me/<사용자 이름>` 접속 → `시작`(Start)
   - Slack: 왼쪽 `앱`(Apps)에서 `TeamCode` 선택 → `메시지`(Messages) 탭. 목록에 없으면 앱 이름으로 검색
3. `연결`과 코드를 전송. 뒤에 붙은 괄호 안의 글은 제외

   ```text
   연결 ABCD2345
   ```

4. 봇이 `<이름> 계정 연결 완료`와 명령 목록으로 답하면 완료

- 코드는 10분 동안 1회만 사용 가능. 코드를 보낸 사람이 내 계정에 연결되므로 다른 사람에게 전달 금지
- 1시간에 5번 넘게 시도하면 1시간 대기
- 연결 전 봇의 안내에는 도움말에서 코드를 발급하라고 나오지만, 실제 위치는 `메신저` 화면
- 봇의 답은 서버의 기본 언어로 표시. 관리자가 `teamcode.sh lang ko`로 변경 가능

## 6. 사용

서버 언어와 관계없이 한국어, 영어, 일본어 명령 모두 사용 가능

| 명령 | 결과 |
| --- | --- |
| `상태` | 내가 맡긴 최근 작업 5건 |
| `작업 <번호>` | 작업 1건의 상태와 검증 결과 |
| `맡기기 <저장소> <지시>` | 서버 AI에게 작업 지시 |
| `맡기기 <저장소> @<AI 팀원> <지시>` | 지정한 AI 팀원에게 작업 지시 |
| `승인 대기` | 내가 승인할 규칙 목록 |
| `노하우 <검색어>` | 과거 교훈 검색. `detail: true` 필요 |
| `승인 <번호>`, `거절 <번호>` | 규칙 처리. `detail: true`와 승인 권한 필요 |
| `알림 켜기`, `알림 끄기` | 알림 설정 |
| `해제` | 연결 해제 |

그 밖의 글을 보내면 명령 목록 표시

예 (작업 번호는 매번 다름)

```text
나: 맡기기 stock-demo 수량이 음수이면 오류 표시
봇: 접수: T261229-7ee279. 끝나면 알림
봇: T261229-7ee279 검토 대기
    VPN 연결 후 변경 내용 확인과 승인
```

- 서버에 등록되어 있고 내게 권한이 있는 저장소만 가능. `맡기기`는 Maven을 쓰는 Java 저장소 대상. [작업 맡기기](usage.md#3-작업-맡기기) 참고
- 알림 대상: 내가 맡긴 작업의 검토 대기와 실패, 내가 승인할 수 있는 새 규칙 제안. 약 20초마다 확인
- **메신저에서는 코드 확인과 코드 변경 승인 불가.** 웹 화면 또는 VS Code에서 진행
- Slack에서는 명령 앞에 `/`를 붙이지 않음. Slack 자체 명령으로 처리됨. Telegram에서는 `/`가 있어도 없어도 동작
- Slack에서 `@<AI 팀원>`은 직접 입력. 자동 완성에 나오는 Slack 사용자를 선택하지 않음
- 봇과의 1:1 대화만 가능. 단체방과 채널은 미지원
- 협업의 진행 상태는 메신저로 알리지 않음
- 1분에 메시지 20개까지 가능

## 7. 변경과 중지

| 할 일 | 방법 |
| --- | --- |
| 내 연결 해제 | 봇에게 `해제` 전송 또는 웹 화면 `메신저` → `해제` |
| 토큰 교체 | 새 토큰 발급(Telegram: BotFather의 `/token`, Slack: 앱 설정 화면) → `secrets.env` 수정 → `teamcode.sh up` |
| 메신저 하나만 끄기 | `site.yaml`에서 해당 메신저를 `enabled: false`로 변경 → `down`, `up` |
| 메신저 전체 끄기 | `messenger` 바로 아래를 `enabled: false`로 변경 → `down`, `up` |

- 토큰이 유출되면 즉시 교체하고, 이전 토큰이 더 이상 동작하지 않는지 확인
- TeamCode에서 사용자를 중지하면 그 사람의 메신저도 즉시 차단. 사용자를 삭제하면 연결도 삭제
- `teamcode.sh backup`으로 만든 백업에 토큰 포함. 안전한 곳에 보관

## 8. 문제 해결

먼저 `teamcode.sh logs messenger` 확인. 기록을 공유할 때 토큰이 들어가지 않도록 주의

### 서버

| 증상 | 확인할 것 |
| --- | --- |
| 기록에 `사용하는 메신저 없음` 또는 웹 화면에 `사용 설정된 메신저 없음` | `enabled: true`가 `messenger` 바로 아래와 각 메신저, 두 곳에 모두 필요. 들여쓰기 확인 후 `down`, `up` |
| `site.yaml` 수정 후 `up` 실패 또는 서비스가 계속 다시 시작 | `site.yaml` 작성 오류. 탭 사용, `:` 뒤 공백 누락 등 |
| `Telegram getUpdates 응답 401` 또는 `404` | `TELEGRAM_BOT_TOKEN`이 틀렸거나 비어 있음 |
| `Telegram getUpdates 응답 409` | 다른 프로그램이나 다른 TeamCode 서버가 같은 봇을 사용 중이거나 봇에 웹훅이 설정됨. TeamCode 전용 봇 새로 생성 |
| `Slack apps.connections.open: invalid_auth` 또는 `not_allowed_token_type` | `SLACK_APP_TOKEN`이 틀렸거나 Slack 토큰 2개가 서로 바뀜. 이 값은 `xapp-`로 시작 |
| `Slack apps.connections.open: missing_scope` | 앱 토큰에 `connections:write` 권한 없음. 새로 생성 |
| `Slack chat.postMessage: …` 또는 `slack 처리 실패` | `SLACK_BOT_TOKEN`이 틀렸거나(`xoxb-`로 시작) `chat:write` 권한 없음. 권한 추가 후 앱 재설치 |
| `ConnectError` 또는 `ConnectTimeout` | 서버에서 메신저로 접속 불가. 방화벽과 [허용할 접속 대상](#1-시작-전-확인) 확인 |

연결이 끊기면 자동으로 재시도하며 간격은 최대 5분. 원인을 고친 뒤 바로 연결하려면 `down`, `up` 실행

### 대화

| 증상 | 확인할 것 |
| --- | --- |
| Slack에서 답이 없고 기록에 `WARNING`도 없음 | `Event Subscriptions`에 `message.im`, 권한에 `im:history`가 있는지 확인. 변경 후 앱을 재설치했는지 확인 |
| Slack에 이 앱으로 메시지를 보낼 수 없다는 안내 표시 | `App Home` → `Messages Tab` 켜기와 사용자의 메시지 전송 허용 확인 → Slack 다시 시작 |
| Telegram에서 답이 없음 | 단체방이 아닌 봇과의 1:1 대화인지 확인 |
| `코드 오류 또는 만료` | 새 코드 발급. `연결`과 코드 8자리만 전송 |
| `연결되지 않은 계정` | [내 계정 연결](#5-내-계정-연결) 진행. 이전에 연결했다면 TeamCode 계정이 중지되었는지 확인 |
| `저장소 없음 또는 접근 권한 없음` | 웹 화면 `저장소 관리`에서 이름 확인, 관리자에게 권한 요청 |
| `… 보내지 않도록 설정됨` 또는 `… 보내지 않도록 설정된 메신저` | [`detail: true`](#더-자세한-내용-받기-선택)가 필요한 기능 |
| 알림이 오지 않음 | `알림 켜기` 전송. 연결 전에 만든 작업과 다른 사람이 맡긴 작업은 알림 대상이 아님 |

## 참고 자료

- Telegram: [봇 기능](https://core.telegram.org/bots/features), [Bot API](https://core.telegram.org/bots/api)
- Slack: [Socket Mode](https://docs.slack.dev/apis/events-api/using-socket-mode/), [앱 매니페스트](https://docs.slack.dev/reference/app-manifest/), [App Home](https://docs.slack.dev/surfaces/app-home)
