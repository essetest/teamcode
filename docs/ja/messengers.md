# Telegram・Slack との連携

[English](../en/messengers.md) | **日本語** | [한국어](../ko/messengers.md) · [ドキュメント一覧](../../README.ja.md#ドキュメント)

Telegram や Slack から TeamCode に作業を依頼し、通知を受け取る方法を説明します。どちらか一方だけでも、両方でも連携できます。

| 手順 | 担当 | 回数 |
| --- | --- | --- |
| [1. 始める前に](#1-始める前に) | 管理者 | |
| [2. Telegram ボットの作成](#2-telegram-ボットの作成)または [3. Slack アプリの作成](#3-slack-アプリの作成) | 管理者 | サーバーごとに 1 回 |
| [4. TeamCode サーバーの設定](#4-teamcode-サーバーの設定) | 管理者 | サーバーごとに 1 回 |
| [5. 自分のアカウントの連携](#5-自分のアカウントの連携) | 各ユーザー | メッセンジャーごとに 1 回 |
| [6. 使い方](#6-使い方) | 各ユーザー | |

> この連携は、同じ形式のモックサーバーでのみテストしています。実際の Telegram と Slack では未確認です。うまくいかない手順があれば、Issue でお知らせください。Issue にトークンは書かないでください。
>
> Telegram と Slack の画面の名称は 2026 年 12 月に確認したもので、変更されることがあります。

## 1. 始める前に

- 動作中の TeamCode サーバーが必要です。[インストールマニュアル](install.md)を参照してください
- サーバーのインストールフォルダーにあるファイルを編集する権限が必要です。既定の場所は、PC と Mac では `~/teamcode`、サーバーでは `/srv/teamcode` です。Windows では WSL のターミナルで作業します
- サーバーから外部への HTTPS（ポート 443）が必要です。サーバーからメッセンジャーに接続するため、外部から受け付けるポートやグローバルアドレスは不要です

| メッセンジャー | 許可する接続先 |
| --- | --- |
| Telegram | `api.telegram.org` |
| Slack | `slack.com` とそのサブドメイン（`*.slack.com`）。WebSocket を含む |

インターネットに接続できない閉域網では、Telegram と Slack は使えません。代わりに、社内サーバーにインストールした Mattermost を使ってください。[管理マニュアルの 9 章](admin.md#9-メッセンジャーの設定)を参照してください。

### 外部に送信される内容

| | `detail: false`（既定） | `detail: true` |
| --- | --- | --- |
| 作業番号と状態 | 送信する | 送信する |
| リポジトリ名、指示の要約 | 送信しない | 送信する |
| 教訓とルール | 送信しない | 送信する |
| コード | 送信しない | 送信しない |

- **ボットに入力した文章は、設定に関係なく Telegram または Slack のサーバーを通ります。** リポジトリ名と指示の内容も含まれます。パスワードや機密情報は入力しないでください
- ルールの承認依頼では、`detail: false` でもルールの番号、適用範囲、提案者の名前を送信します
- `detail: true` では、既知の形式の秘密情報を伏せ、コードと見なした文を取り除きます。形式で判定するため、見落とすことがあります
- `teamcode.sh external` が制御するのは外部 AI への送信だけです。メッセンジャーのオン、オフは変わりません

## 2. Telegram ボットの作成

1. Telegram で [@BotFather](https://t.me/BotFather) を開きます。名前が正確に `@BotFather` であることを確認してください
2. `/newbot` を送信します
3. 表示名を入力します。例: `TeamCode`
4. ユーザー名を入力します。末尾は必ず `bot` にします。例: `my_team_code_bot`
5. BotFather が表示したトークンをコピーします。`1234567890:AA…` のような形式です

トークンは秘密にしてください。トークンを知っている人は誰でもボットを操作できます。

- TeamCode 専用に新しいボットを使ってください。ほかのプログラムが同じボットのメッセージを受信している場合や、ボットに Webhook が設定されている場合、TeamCode はメッセージを受信できません
- TeamCode サーバー 1 台につき、ボットを 1 つ使います
- 任意: TeamCode はグループのメッセージを無視します。ボットをグループに追加できないようにするには、BotFather に `/setjoingroups` を送信し、`Disable` を選びます

Slack を使わない場合は、[4 章](#4-teamcode-サーバーの設定)に進みます。

## 3. Slack アプリの作成

アプリをインストールできるワークスペースが必要です。ワークスペースによっては、先に管理者がアプリを承認する必要があります。

### 3.1 アプリを作成する

1. [api.slack.com/apps](https://api.slack.com/apps) を開き、`Create New App` を選びます
2. マニフェスト（manifest）から作成する方法を選び、ワークスペースを選択します
3. 次の内容を YAML として貼り付けて進み、概要を確認して `Create` を選びます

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

この設定は、Socket Mode を有効にし、ボットとの 1 対 1 の会話を許可し、TeamCode に必要な 2 つの権限だけを付与します。

<details>
<summary>マニフェストを使わずに設定する方法</summary>

| メニュー | 設定 |
| --- | --- |
| `Socket Mode` | `Enable Socket Mode` をオンにする |
| `OAuth & Permissions` → `Bot Token Scopes` | `chat:write` と `im:history` を追加する |
| `Event Subscriptions` | `Enable Events` をオンにし、`Subscribe to bot events` に `message.im` を追加して保存する |
| `App Home` → `Show Tabs` | `Messages Tab` をオンにし、ユーザーがメッセージを送信できるようにする |

</details>

### 3.2 2 つのトークンを取得する

| トークン | 場所 | 先頭の文字 |
| --- | --- | --- |
| アプリトークン | `Basic Information` → `App-Level Tokens` → `Generate Token and Scopes` → 名前を入力 → 権限 `connections:write` を追加 → `Generate` | `xapp-` |
| ボットトークン | `Install App` → `Install to Workspace` → `Allow` → `Bot User OAuth Token` をコピー | `xoxb-` |

- アプリトークンはマニフェストでは作成されません。必ず自分で作成してください
- 後から権限やイベントを変更した場合は、`Install App` からアプリを再インストールします
- TeamCode サーバー 1 台につき、Slack アプリを 1 つ使います。2 台で 1 つのアプリを共有すると、メッセージはどちらか一方にしか届きません

## 4. TeamCode サーバーの設定

以下は PC のインストールフォルダーの例です。サーバーでは `~/teamcode` を `/srv/teamcode` に読み替えてください。

1. `~/teamcode/secrets.env` をエディターで開き、`=` の後ろにトークンを入力します。使わない項目は空のままにします。引用符や空白は入れません

   ```bash
   nano ~/teamcode/secrets.env
   ```

   ```text
   TELEGRAM_BOT_TOKEN=1234567890:AA...
   SLACK_BOT_TOKEN=xoxb-...
   SLACK_APP_TOKEN=xapp-...
   ```

   同じファイルにある `TEAMCODE_SECRET_KEY` は変更、削除しないでください。この値がないと、保存済みの AI サービスのキーを読み取れません。

2. `~/teamcode/config/site.yaml` を開き、末尾に次の内容を追加します。使わないメッセンジャーの行は除きます。すでに `messenger` の項目がある場合は、追加せずにその項目を編集します

   ```yaml
   messenger:
     enabled: true
     platforms:
       telegram: {enabled: true}
       slack: {enabled: true}
   ```

   字下げにはタブではなく空白を使います。このファイルにトークンは書かないでください。

3. TeamCode を再起動します

   ```bash
   ~/teamcode/teamcode.sh down
   ~/teamcode/teamcode.sh up
   ```

   - 両方のコマンドを実行してください。`site.yaml` だけを変更した場合、`up` だけでは反映されません
   - サーバー全体が一時的に停止します。実行中の作業は最初からやり直しになるため、利用の少ない時間に行ってください

4. ログを確認します。終了するには Ctrl+C を押します

   ```bash
   ~/teamcode/teamcode.sh logs messenger
   ```

   | ログ | 意味 |
   | --- | --- |
   | `telegram 시작`、`slack 시작` | 開始しました。ログはどの言語でも韓国語で表示されます。`시작` は「開始」という意味です |
   | `Slack 연결` | Slack に接続しました |
   | `WARNING` を含む行 | 接続に失敗しました。[トラブルシューティング](#8-トラブルシューティング)を参照してください |

   Telegram は、接続に成功してもログを出しません。1 分間 `WARNING` が出なければ正常です。

### より詳しい内容を受け取る（任意）

通知に指示の要約を表示し、メッセンジャーでノウハウの検索とルールの承認を行うには、`detail: true` を追加します。メッセンジャーごとに設定できます。先に[外部に送信される内容](#外部に送信される内容)と組織の規定を確認してください。

```yaml
messenger:
  enabled: true
  platforms:
    telegram: {enabled: true}
    slack: {enabled: true, detail: true}
```

変更後、`teamcode.sh down` と `teamcode.sh up` をもう一度実行します。

## 5. 自分のアカウントの連携

ユーザーごとに連携します。連携していない人には、ボットは連携方法だけを案内します。

1. TeamCode の Web 画面にログインし、`メッセンジャー` → `連携コードを発行` を選びます。`連携 ABCD2345` のような文が表示されます
2. ボットとの 1 対 1 の会話を開きます
   - Telegram: ボットのユーザー名を検索するか、`https://t.me/<ユーザー名>` を開き、`開始`（Start）を選びます
   - Slack: サイドバーの `App`（Apps）で `TeamCode` を選び、`メッセージ`（Messages）タブを開きます。表示されない場合は、アプリ名で検索します
3. `連携` とコードを送信します。後ろに続くかっこ内の文は含めません

   ```text
   連携 ABCD2345
   ```

4. ボットが `<名前> アカウントと連携しました` という文とコマンドの一覧を返せば完了です

- コードは 10 分間、1 回だけ使えます。コードを送信した人が自分のアカウントに連携されるため、ほかの人に渡さないでください
- 1 時間に 5 回を超えて試すと、1 時間待つ必要があります
- 連携前のボットの案内には「ヘルプ」でコードを発行するとありますが、実際の場所は `メッセンジャー` の画面です
- ボットはサーバーの既定の言語で返信します。管理者は `teamcode.sh lang ja` で変更できます

## 6. 使い方

サーバーの言語に関係なく、日本語、英語、韓国語のコマンドを使えます。

| コマンド | 結果 |
| --- | --- |
| `状態` | 自分が依頼した最近の作業 5 件 |
| `タスク <番号>` | 作業 1 件の状態と検証結果 |
| `依頼 <リポジトリ> <指示>` | サーバー AI に作業を依頼 |
| `依頼 <リポジトリ> @<AI メンバー> <指示>` | 指定した AI メンバーに作業を依頼 |
| `承認待ち` | 自分が承認するルールの一覧 |
| `ノウハウ <検索語>` | 過去の教訓を検索。`detail: true` が必要 |
| `承認 <番号>`、`却下 <番号>` | ルールの承認または却下。`detail: true` と承認権限が必要 |
| `通知オン`、`通知オフ` | 通知のオン、オフ |
| `解除` | 連携の解除 |

それ以外の文を送ると、コマンドの一覧が表示されます。

例（作業番号は毎回変わります）

```text
自分: 依頼 stock-demo 数量が負の場合はエラーを表示する
ボット: 受付: T261229-7ee279。終わったら通知します
ボット: T261229-7ee279 レビュー待ち
        VPN接続後、変更内容の確認と承認
```

- サーバーに登録済みで、自分にアクセス権があるリポジトリだけを使えます。`依頼` の対象は Maven を使う Java のリポジトリです。[作業を依頼する](usage.md#3-作業を依頼する)を参照してください
- 自分が依頼した作業がレビュー待ちになったときと失敗したとき、自分が承認できるルールが提案されたときに通知します。約 20 秒ごとに確認します
- **メッセンジャーでは、コードの確認とコード変更の承認はできません。** Web 画面または VS Code を使ってください
- Slack では、コマンドの前に `/` を付けないでください。Slack 自体のコマンドとして処理されます。Telegram では `/` があってもなくても動作します
- Slack では、`@<AI メンバー>` を直接入力してください。候補に表示される Slack のユーザーは選ばないでください
- 使えるのはボットとの 1 対 1 の会話だけです。グループチャットとチャンネルには対応していません
- 協業の進行状況はメッセンジャーに通知されません
- 送信できるメッセージは 1 分間に 20 件までです

## 7. 変更と停止

| 目的 | 方法 |
| --- | --- |
| 自分の連携を解除する | ボットに `解除` を送信するか、Web 画面の `メッセンジャー` で `解除` を選ぶ |
| トークンを交換する | 新しいトークンを発行し（Telegram は BotFather の `/token`、Slack はアプリの設定画面）、`secrets.env` を書き換えて `teamcode.sh up` を実行する |
| 1 つのメッセンジャーを止める | `site.yaml` でそのメッセンジャーを `enabled: false` にし、`down` と `up` を実行する |
| すべてのメッセンジャーを止める | `messenger` の直下を `enabled: false` にし、`down` と `up` を実行する |

- トークンが漏れた場合はすぐに交換し、以前のトークンが使えなくなったことを確認してください
- TeamCode でユーザーを停止すると、その人のメッセンジャーもすぐに使えなくなります。ユーザーを削除すると、連携も削除されます
- `teamcode.sh backup` で作成したバックアップにはトークンが含まれます。安全な場所に保管してください

## 8. トラブルシューティング

まず `teamcode.sh logs messenger` を確認してください。ログを共有するときは、トークンを含めないでください。

### サーバー

| 症状 | 確認すること |
| --- | --- |
| ログに `사용하는 메신저 없음`（使用中のメッセンジャーなし）、または Web 画面に `設定済みのメッセンジャーはありません` | `enabled: true` は `messenger` の直下と各メッセンジャーの 2 か所に必要です。字下げを確認し、`down` と `up` を実行します |
| `site.yaml` の編集後に `up` が失敗する、またはサービスが再起動を繰り返す | `site.yaml` の書き間違いです。タブの使用や、`:` の後ろの空白の抜けなどを確認します |
| `Telegram getUpdates 응답 401` または `404` | `TELEGRAM_BOT_TOKEN` が間違っているか、空です |
| `Telegram getUpdates 응답 409` | ほかのプログラムや別の TeamCode サーバーが同じボットを使っているか、ボットに Webhook が設定されています。TeamCode 専用のボットを新しく作成します |
| `Slack apps.connections.open: invalid_auth` または `not_allowed_token_type` | `SLACK_APP_TOKEN` が間違っているか、Slack の 2 つのトークンが逆になっています。この値は `xapp-` で始まります |
| `Slack apps.connections.open: missing_scope` | アプリトークンに `connections:write` の権限がありません。新しく作成します |
| `Slack chat.postMessage: …` または `slack 처리 실패`（処理に失敗） | `SLACK_BOT_TOKEN` が間違っているか（`xoxb-` で始まります）、`chat:write` の権限がありません。権限を追加したら、アプリを再インストールします |
| `ConnectError` または `ConnectTimeout` | サーバーからメッセンジャーに接続できません。ファイアウォールと[許可する接続先](#1-始める前に)を確認します |

接続が切れると自動で再試行します。間隔は最大 5 分です。原因を解消した後すぐに接続するには、`down` と `up` を実行します。

### 会話

| 症状 | 確認すること |
| --- | --- |
| Slack で返信がなく、ログに `WARNING` もない | `Event Subscriptions` に `message.im`、権限に `im:history` があり、変更後にアプリを再インストールしたか |
| Slack に、このアプリへのメッセージ送信がオフになっていると表示される | `App Home` の `Messages Tab` がオンで、ユーザーのメッセージ送信が許可されているか。確認後、Slack を再起動します |
| Telegram で返信がない | グループではなく、ボットとの 1 対 1 の会話か |
| `コードの誤りまたは期限切れ` | 新しいコードを発行し、`連携` と 8 文字のコードだけを送信します |
| `連携されていないアカウントです` | [自分のアカウントの連携](#5-自分のアカウントの連携)を行います。以前に連携していた場合は、TeamCode のアカウントが停止されていないか確認します |
| `リポジトリがないか、アクセス権がありません` | Web 画面の `リポジトリ管理` で名前を確認し、管理者にアクセス権を依頼します |
| `… 内容を送らない設定です` | [`detail: true`](#より詳しい内容を受け取る任意) が必要な機能です |
| 通知が届かない | `通知オン` を送信します。連携前に作成した作業と、ほかの人が依頼した作業は通知の対象外です |

## 参考資料

- Telegram: [ボットの機能](https://core.telegram.org/bots/features)、[Bot API](https://core.telegram.org/bots/api)
- Slack: [Socket Mode](https://docs.slack.dev/apis/events-api/using-socket-mode/)、[アプリマニフェスト](https://docs.slack.dev/reference/app-manifest/)、[App Home](https://docs.slack.dev/surfaces/app-home)
