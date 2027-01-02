# TeamCode 管理マニュアル

[English](../en/admin.md) | **日本語** | [한국어](../ko/admin.md) · [ドキュメント一覧](../../README.ja.md#ドキュメント)

## 1. ユーザー

Web 画面の `メンバー` → `人のメンバーを登録`（admin 権限）で、名前、権限、使用するリポジトリを選ぶと、アクセスキーと接続案内文が発行されます。次のコマンドも使えます。

```bash
teamcode.sh admin user-add <名前> --role user
teamcode.sh admin repo-grant <リポジトリ> <名前1> <名前2>
teamcode.sh admin user-off <名前>                       # 利用停止。元に戻せます
teamcode.sh admin user-del <名前>                       # 削除。元に戻せません
```

| 権限 | できること |
| --- | --- |
| user | 質問、修正、作業の依頼、ルールの提案。担当モジュールのルールの承認 |
| reviewer | user の権限に加えて、リポジトリとプロジェクトのルール、スキルの承認 |
| admin | reviewer の権限に加えて、組織共通ルールの承認、AI メンバーの登録、モデルの配布 |
| auditor | 閲覧のみ |

API キーは登録時に 1 回だけ表示されます。紛失した場合は、Web 画面の `メンバー` で名前を選び、キーを再発行してください。

### 1.1 利用停止と削除

| 区分 | 利用停止 | 削除 |
| --- | --- | --- |
| 用途 | 休職、キーの紛失、異常な動作 | 退職、誤った登録 |
| 元に戻す | 可能（`再開`） | 不可 |
| 接続 | すぐに遮断 | すぐに遮断 |
| メンバー一覧 | 残る | 消える |
| リポジトリの権限、担当モジュール、メッセンジャー連携 | 維持 | 解除 |
| 作業記録、会話、ノウハウ | 維持 | 維持。名前は `名前 #番号` と表示 |
| 同じ名前での再登録 | 不可 | 可能 |

- Web 画面の `メンバー` で名前を選び、`メンバーの削除` を使います（admin 権限）。AI メンバーは `停止` の横の `削除` です
- AI メンバーの責任者を削除するときは、新しい責任者に引き継ぐか、一緒に削除します。コマンドでは `--sponsor <新しい責任者>` または `--with-ai` を指定します。新しい責任者に権限がないリポジトリは、AI メンバーも使えません
- 自分のアカウントと最後の管理者は削除できません
- 監査記録には元の名前が残ります
- 内蔵 Git アカウント: TeamCode で作成したリポジトリの権限だけを 30 秒以内に解除します。アカウント自体は残るため、管理者が Git 画面で削除してください

## 2. リポジトリとプロジェクト

### 2.1 Web 画面で登録

Web 画面 → `リポジトリ管理` → `リポジトリを登録`（admin 権限）。リポジトリが 1 つもない場合は、`新しい協業` と `新しいタスク` にも同じボタンが表示されます。

1. 場所を選び、アドレスと認証情報を入力して、`接続を確認` を押します
2. 名前、基準ブランチ、JDK、プロジェクト、使用するメンバーを選び、`登録` を押します
3. サーバーがソースの取得、索引の作成、Maven の依存ライブラリの取得を順に行います。完了すると `新しい協業` と `新しいタスク` で選べます

| 場所 | 必要な入力 |
| --- | --- |
| GitHub、GitLab、Bitbucket、Gitea、その他の Git | `https://` のアドレスとトークンまたはパスワード、あるいは `ssh://`・`git@` のアドレスと SSH 鍵。公開リポジトリは認証不要です |
| 内蔵 Git | 一覧から選びます。インストール: `teamcode.sh git builtin` |
| 新しいリポジトリ（内蔵 Git） | 名前だけを入力します。最初のコミットがある非公開リポジトリを作成し、すぐに登録します |
| ソースだけのフォルダー | 一覧からフォルダーを選び、名前を入力します。内蔵 Git にコピーして登録します。元のフォルダーは変わりません |
| このサーバーのフォルダー | 一覧から選びます。フォルダーの指定: `teamcode.sh git local <フォルダー>`。指定できるフォルダーは 1 つだけです。変更すると、以前のフォルダーから登録したリポジトリは更新できなくなります |

- トークンの権限は、リポジトリの読み取りだけで十分です。GitHub では fine-grained token の `Contents: Read-only` を使います
- SSH では、新しい鍵を作成し、表示された公開鍵を Git サーバーの Deploy key に登録します。手元の秘密鍵も使えます。初回接続時に表示されるサーバー鍵のフィンガープリントを、Git サーバーの公式の案内と比べてください
- 社内の証明書とプロキシは `追加設定` に入力します。`https://` のアドレスでのみ使えます
- トークン、パスワード、秘密鍵は暗号化して保管し、画面や記録には再表示しません。バックアップには暗号化キーも含まれるため、バックアップのフォルダーを保護してください
- 接続情報は、同じ Git サーバーの他のリポジトリでも使えます。トークンの期限が切れたときは、一度だけ入れ替えます
- 新しいコミットは 10 分ごとに自動で反映されます。すぐに反映するには `今すぐ更新` を押します
- 既にあるリポジトリは読み取るだけです。元のリポジトリにコミットや push はしません
- 登録を解除してもノウハウとタスクの記録は残り、`再開` でもう一度使えます。記録のないリポジトリは完全に削除されます
- `新しいタスク` の自動検証は、Maven の Java リポジトリだけに対応しています。その他のリポジトリは、質問と VS Code で使えます
- 空のリポジトリでも `新しいタスク` を使えます。AI が JUnit 5.14.1（または JUnit 4.13.2）の基本構成で `pom.xml` から作成します。他のライブラリが必要な場合は、その依存関係を書いた `pom.xml` を先に push します
- 対応していない接続: クライアント証明書（mTLS）、プロキシ経由の SSH、暗号化しない `git://`
- ターミナルで登録する場合: `teamcode.sh repo`。内蔵 Git がない場合に新しいリポジトリを選ぶと、先に内蔵 Git をインストールしてから続行します

### 新しいリポジトリとソースのフォルダー（内蔵 Git）

`リポジトリ管理` → `新しいリポジトリを作成`、または `リポジトリを登録` → `ソースだけのフォルダー` を選びます。

- 内蔵 Git がない場合は、インストール用のコマンドが表示されます。サーバーをインストールしたマシンで実行し、画面を再読み込みしてください
- ソースのフォルダーは、`teamcode.sh git local <フォルダー>` で指定したフォルダーの中に置きます。指定していない場合は `~/teamcode/repos` にコピーしてください
- アップロードしないファイル: `.env`、秘密鍵、証明書などの秘密のファイル、`target`・`node_modules` などの生成フォルダー、`.gitignore` に書かれたファイル。除外した項目は登録後に表示されます。ソースの中に書かれたパスワードは検出できないため、事前に削除してください
- 上限: 50,000 ファイル、1 ファイル 100 MB、合計 1 GB
- リポジトリの所有者はサーバーのアカウント `teamcode` です。作成できるのは admin だけです

### 内蔵 Git のアカウントと権限

1. `リポジトリ管理` でリポジトリを選び、メンバーの横の `Gitアカウントを作成` を押します。`メンバー` の画面でも作成できます
2. 1 回だけ表示される一時パスワードを本人に渡します
3. 本人が `<Web のアドレス>/git/` にログインしてパスワードを変更します。変更するまで clone と push はできません
4. リポジトリの画面に表示されたアドレスで `git clone` を実行します

- TeamCode で作成したリポジトリでは、使用するメンバーに Git の書き込み権限が自動で適用されます。監査者は読み取りだけです。変更は 30 秒以内に反映されるため、Git 画面で共同作業者を追加する必要はありません
- Git 画面で人が直接作成したリポジトリの権限は、その所有者が Git 画面で設定します
- メンバーと同じ名前の Git アカウントは自動で連携されます。別の名前の既存アカウントは、`Gitアカウントを作成` にその名前を入力して連携します

### プロジェクトと担当範囲

Web 画面の `プロジェクト` → `プロジェクトを作成`（admin 権限）を使います。

1. 名前、リポジトリ、一緒に作業する人と AI メンバーを選び、`プロジェクトを作成` を押します
2. プロジェクトを開いて `担当範囲を追加` を押し、リポジトリ、フォルダー、担当者を指定します。担当者はその範囲のルールを承認できます

- 追加したメンバーには、プロジェクトのすべてのリポジトリの使用権限が付きます
- チームチャットの参加者は、リポジトリの権限を持つ人と AI メンバーです

### 2.2 コマンドで登録・設定

```bash
teamcode.sh add-repo <リポジトリ> <Git のアドレスまたはサーバーのフォルダー> <JDK 17 または 21> [ブランチ]
teamcode.sh admin repo-alias <リポジトリ> <開発者が使う別のアドレス>
teamcode.sh admin project-set <プロジェクト> --repos <リポジトリ1> <リポジトリ2>
teamcode.sh admin module-set <リポジトリ> <モジュール> --paths src/main/java/com/example/pay/ --owners <担当者1> <担当者2>
```

- `add-repo` は、登録、索引の作成、Maven の依存ライブラリの取得を行います。その後は 10 分ごとに索引を更新します
- `add-repo` にサーバーのフォルダーを指定した場合は、新しいコミットを反映するために `add-repo` を再実行します
- `add-repo` で非公開の Git サーバーを使う場合は、`config/git-credentials` に `https://<アカウント>:<パスワード>@<Git サーバー>` を追加します
- 社内の Maven リポジトリを使う場合は、`data/m2-settings.xml` を作成します
- 変更した `pom.xml` を基準ブランチに push すると、10 分以内に Maven の依存ライブラリを自動で取得し直します。すぐに行うには、Web 画面の `今すぐ更新` を押すか、`teamcode.sh admin repo-warm <リポジトリ>` を実行します。取得中は、そのリポジトリの新しいタスクは待機します
- 依存ライブラリの取得では、リポジトリのビルド設定とテストを、ネットワークのある隔離コンテナーで実行します。push できる人を全員は信頼できない場合は、`config/site.yaml` の `sandbox:` の下に `auto_deps: false` を追加すると、`今すぐ更新` のときだけ取得します。AI がタスク中に書いた `pom.xml` を、ネットワークに接続して実行することはありません

## 3. 開発者の接続

### 方法 1: 開発サーバーの VS Code

```bash
teamcode.sh ide-add <名前> [SSH 公開鍵ファイル]     # ブラウザーのアドレス、パスワード、SSH ポートを表示
teamcode.sh ide-off <名前>                          # 停止。ホームフォルダーは保持
```

- ブラウザー: 表示されたアドレスを開き、パスワードを入力します
- インストール済みの VS Code: Remote-SSH 拡張機能で `ssh -p <ポート> dev@<サーバー名>` に接続します。公開鍵の登録が必要です
- 最初の 1 回だけ、F1 → `Team Code: サーバー接続`で API キーを入力します
- ブラウザー版 VS Code は制限モードで始まります。内容を確認できるコードなら、左下の **Restricted Mode** を押してフォルダーを信頼してください。それまで拡張機能はファイルの変更とコマンドの実行をしません
- 開発者ごとにコンテナーを 1 つ使い、最大 62 人まで追加できます。上限は `.env` の `IDE_CPUS`（4）と `IDE_MEMORY`（8g）で設定します

### 方法 2: 自分の PC のソースとサーバーの Git

1. VS Code に拡張機能をインストールします。`https://<サーバー名>/downloads/` からダウンロードできます
2. F1 → `Team Code: サーバー接続` → `https://<サーバー名>` と API キーを入力します
3. リポジトリをクローンし、作業、コミット、プッシュを行います

```bash
git clone https://<サーバー名>/git/teamcode/<リポジトリ>.git
```

リポジトリと Git アカウントの作成、アドレスの確認は、Web 画面の `リポジトリ管理` で行います。詳細は[内蔵 Git のアカウントと権限](#内蔵-git-のアカウントと権限)を参照してください。

どちらの方法でも、同じリポジトリのノウハウを共有します。

## 4. AI メンバー

| 方式 | AI が作業する場所 | 適した用途 |
| --- | --- | --- |
| サーバー実行 | サーバー上の隔離されたフォルダー | 常時稼働するメンバー、小さな作業 |
| VS Code 勤務 | AI 専用の VS Code ウィンドウ | PC の編集環境とエラー表示の利用 |
| 外部の AI プログラム | Claude Code、Codex、OpenCode など | すでに使っている AI のチーム参加 |

### 4.1 登録

Web 画面の `メンバー` → `AIメンバーの登録`、または下のコマンドを使います。

1. 名前、実行方式、責任者を入力します
2. `使用するAI` を選びます。メイン AI と同じ、登録済みの接続、`+ 新しいAI接続` から選べます。新しい接続では、サービス、アドレス、API キーを同じ画面で入力します
3. モデル、役割、リポジトリを選び、`登録` を押します。登録の前に AI の応答を自動でテストします

- メンバーごとに別のクラウド AI や別のローカル AI サーバーを指定できます
- 外部サービスを選んだ場合は、登録後に表示される `外部送信の許可設定` で、送信を許可するプロジェクトを選びます
- 外部の AI プログラム（MCP）はそのプログラムで AI を選ぶため、`使用するAI` の代わりにサービスとモデル名を入力します

```bash
teamcode.sh admin ai-add <名前> --runner server --sponsor <責任者> --about "注文モジュールを担当" --repos <リポジトリ1> <リポジトリ2>
teamcode.sh admin ai-add <名前> --runner vscode --sponsor <責任者> --repos <リポジトリ>
teamcode.sh admin ai-add <名前> --runner mcp --provider <サービス> --model <モデル名> --sponsor <責任者> --repos <リポジトリ>
teamcode.sh admin ai-list
teamcode.sh admin ai-set <名前> off       # 停止。on は再開、key はアクセスキーの再発行、edit は内容の変更、delete は削除
```

- 責任者（人）が 1 人必要です。責任者が権限を持つリポジトリだけを指定できます
- `--provider` には、コードが送られるサービスを指定します。自社で動かすモデルは `local` です。マスキングと送信記録はこの値に従うため、正確に入力してください
- アクセスキーは、VS Code 勤務と外部の AI プログラムにだけ発行され、1 回だけ表示されます

### 4.2 AI メンバーが使う AI

- 指定しない場合はメイン AI と同じです。メンバーごとに別の AI を指定できます
- 登録するときに選びます。後で変更する場合は、Web の `AI接続` でメンバーの横の `変更`、VS Code の `AI接続設定`、または次のコマンドで変更します

```bash
teamcode.sh ai use <AI メンバー> <接続> <モデル>
teamcode.sh ai use <AI メンバー> main          # メイン AI と同じ
```

- 外部の AI プログラムのメンバーは、そのプログラムで AI を選びます
- 接続の登録と外部送信の許可: [インストールマニュアル 6 章](install.md#6-ai-の接続必須)

### 4.3 VS Code 勤務

1. リポジトリを AI 専用の新しいフォルダーにクローンします
2. AI 専用のウィンドウを開きます: `code --user-data-dir <AI 専用のデータフォルダー> <クローンしたフォルダー>`
3. 拡張機能をインストールし、`Team Code: サーバー接続` で AI メンバーのアクセスキーを入力します
4. F1 → `Team Code: AI勤務開始`を実行します

- 作業ごとに `ai/<作業番号>` ブランチで修正し、変更をサーバーに提出します。検証に失敗すると、最大 3 回まで修正し直します
- リモートリポジトリに直接プッシュすることはありません
- 実行できるのは、`teamcode.member.commands` に登録したコマンドだけです。既定ではすべて拒否します
- VS Code の起動時に自動で始めるには、`teamcode.member.autoStart` を有効にします

### 4.4 外部の AI プログラム（MCP）

```bash
# Claude Code
claude mcp add --transport http teamcode <サーバーのアドレス>/mcp --header "Authorization: Bearer ${TEAMCODE_AI_KEY}"
# OpenCode 2.6 以降
opencode mcp add teamcode --url <サーバーのアドレス>/mcp --header "Authorization=Bearer {env:TEAMCODE_AI_KEY}"
```

```toml
# Codex: ~/.codex/config.toml
[mcp_servers.teamcode]
url = "<サーバーのアドレス>/mcp"
bearer_token_env_var = "TEAMCODE_AI_KEY"
```

- チームチャット: プログラムは `team_messages` で自分宛てのメッセージを読み、`send_message` で返信します。接続中だけ返信するため、必要なら「チームチャットも確認して返信」と指示に加えてください
- 最初の指示の例: `teamcode ツールで担当の作業を確認し、1 つずつ処理して提出してください。検証結果まで確認してください`
- マスキングと送信記録は、TeamCode が返す内容だけが対象です。そのプログラムが PC のファイルを直接読んで送信する内容は制御できません

### 4.5 協業に参加する AI

`新しい協業` に参加できるのは、サーバーが実行する AI だけです（サーバー AI、`サーバー実行` の AI メンバー）

1. `AI接続` でローカル AI、または API キーで Gemini や Claude などを登録
2. `メンバー` → AI メンバーの登録 → サーバー実行、使用する AI、リポジトリを指定
3. 外部の AI は、そのリポジトリのプロジェクトで外部送信の許可が必要

- サブスクリプションだけの Claude Code や Codex、VS Code 勤務のメンバーは参加できません
- 進行 AI には、参加する AI の中で最も性能の高いモデルを選んでください。テストでは、小さなモデル（Gemma 4 E4B）は統合の段階を完了できず、Qwen4-35B は完了しました
- 所要時間: 小さなサンプルをローカルモデルでテストした協業 1 件で 7～81 分でした。モデルの速度によって大きく変わります
- 役割に得意な作業を書いておくと、進行 AI が担当を決めるときに参考にします
- 同時に実行する段階は `sandbox.concurrency`（既定 4）、モデルの呼び出しは `agent.llm_concurrency`（既定 3）です。ローカル GPU 1 台では、同時に実行しても全体の時間があまり短くならない場合があります
- 既定値の変更: `config/site.yaml` の `collab`

| 項目 | 既定値 | 内容 |
| --- | --- | --- |
| `max_parts` | 4 | パートの最大数 |
| `tries` | 3 | 1 パートの最大検証回数 |
| `returns` | 2 | 全体テストの失敗後に差し戻す最大回数 |
| `questions` | 5 | 担当 AI が進行 AI に質問・依頼できる回数 |
| `max_tokens` | 2000000 | 協業 1 件の外部 AI の使用上限 |
| `max_minutes` | 120 | 協業 1 件の作業時間の上限（分）。人を待つ時間は除く |

## 5. ノウハウの準備と整理

```bash
teamcode.sh admin history-import <リポジトリ> --since "2 years ago"      # Git 履歴の不具合修正と取り消し
teamcode.sh admin incident-import <リポジトリ> /data/incidents.csv       # 障害一覧。<インストール先>/data に保存
teamcode.sh admin memory-add <リポジトリ> "<タイトル>" /data/<ファイル>.txt   # 文書 1 件
teamcode.sh admin guide <リポジトリ> --module <モジュール> > guide.md     # 新メンバー向けの案内
teamcode.sh admin curate                                                # 整理をすぐに実行（毎晩自動で実行）
```

- CSV の 1 行目は `番号,タイトル,症状,原因,対処,ファイル,日付`にします。番号、タイトル、対処は必須です。ファイルが複数ある場合は `;` で区切ります
- 整理の基準は `site.yaml` の `knowledge` で変更できます

### 会話の自動整理の設定

`config/site.yaml` に追加し、`teamcode.sh up` を実行します。整理にはノウハウ AI を使います。指定していない場合はメイン AI を使います。

```yaml
chat_notes:
  enabled: true        # false: 自動整理を停止。`重要内容を整理` ボタンは引き続き使えます
  quiet_minutes: 10    # 最後のメッセージから待つ時間（分）
```

### 業務スペース

保守や一般業務の人、AI、マニュアル、ノウハウをまとめておく場所です。ソースコードのあるシステムは、登録したリポジトリをそのままスペースとして使えます。使い方は[利用マニュアル](usage.md#業務支援-保守と一般業務)を参照してください。

1. Web 画面の `業務支援` → `業務スペース` → `業務スペースを作成` を開きます（admin 権限）
2. 名前を入力し、人と AI メンバーを選びます。AI メンバーは「サーバー実行」だけを選べ、責任者も一緒に選択します。選ばなければサーバー AI だけを使います
3. スペースを開いてマニュアルを登録します。`既存の障害・業務台帳` に CSV をアップロードすると、1 行をノウハウ 1 件として登録します（reviewer、admin。一度に 3,000 件まで）

- AI が互いに点検できるよう、異なるモデルを使う AI メンバーを 2 つ以上追加することをお勧めします
- 外部の AI は、スペースが属するプロジェクトに送信を許可した場合だけ使えます。プロジェクトのないスペースからは外部に送信しません
- 学習データ: 既定では含みません。`解決した業務をLoRAの学習データに含める` を選んだスペースだけが `export-dataset` に含まれます。依頼内容と添付の一部が入るため、内容を確認してから選んでください
- 使わなくなったスペース: `変更` → `使用しない`。記録とノウハウは保管されます
- `knowledge-export` のファイルには、業務とマニュアルの原文も含まれます。リポジトリへのコミットや外部への共有はしないでください

`config/site.yaml` に追加し、`teamcode.sh up` を実行します。

```yaml
jobs:
  revisions: 1         # 点検で直すべき点が見つかったときに書き直す回数。0: 指摘だけを表示
  max_lost: 3          # 接続エラーのときに再試行する最大回数
  retry_seconds: 30    # 再試行までの待ち時間（秒）
```

## 6. 効果の測定

方法 A（推奨）: 同じ課題を、ノウハウありとなしで実行して比べます。30〜50 件の課題を推奨します。

```bash
teamcode.sh admin eval off-01 --dir /data/evals
teamcode.sh admin eval on-01 --dir /data/evals --knowledge
teamcode.sh admin effect --evals off-01 on-01
```

方法 B: 実際の作業の一部でノウハウを提供せずに比べます。`site.yaml` で `knowledge.measure_percent: 10` に設定し、`teamcode.sh admin effect` を実行します。

- 方法 B は事前にチームへ知らせ、測定後に 0 へ戻してください
- 誤差の範囲に 0 が含まれる場合は、効果を確認できなかったものとして扱います
- 課題の作成方法は [`evals/README.md`](../../evals/README.md)（韓国語）を参照してください

### 検索の品質

```bash
teamcode.sh admin search-eval                                   # 付属する架空の質問 38 件（韓国語）
teamcode.sh admin search-eval --save /data/before.json
teamcode.sh admin search-eval --compare /data/before.json       # 5 ポイントを超えて悪化すると失敗
teamcode.sh admin search-eval --file /data/search-team.yaml     # チームの実際の質問
```

| 架空の質問で正しい事例を見つけた割合 | 意味検索なし | bge-m3 を使用 |
| --- | --- | --- |
| 全体 | 60% | 80% |
| 意味は同じで言葉が異なる質問 | 14.3% | 57.1% |

意味検索の使用を推奨します。関連度の下限は `site.yaml` の `search.min_similarity` で調整します。

## 7. モデルの交換

ノウハウはモデルの外のデータベースに文章で保存されているため、新しいモデルを接続するとすぐに使えます。

- 別の AI サービスやモデルにすぐ切り替える場合は、`teamcode.sh ai` または Web の `AI接続` を使います。以前のモデルは削除されません
- ノウハウ AI を別に指定している場合、メイン AI を変えてもノウハウ AI は変わりません。変更は `teamcode.sh ai use knowhow <接続> <モデル>` です
- 既定のモデルサーバーのモデルを評価してから交換する場合は、次の手順で行います

```bash
teamcode.sh backup
teamcode.sh admin knowledge-export /data/knowledge.jsonl
teamcode.sh admin handover <新しいバージョン名> --base <新しいモデル名>
# .env の CODE_MODEL と site.yaml の model.label を変更し、teamcode.sh up を実行
teamcode.sh admin eval new-01 --version <新しいバージョン名> --dir /data/evals --knowledge
teamcode.sh admin deploy <新しいバージョン名> --stage active
```

- 別のサーバーに移す場合: `teamcode.sh admin knowledge-import /data/knowledge.jsonl --user <ユーザー>`
- エクスポートしたファイルにはソースの一部が含まれます。外部に共有しないでください
- 埋め込みモデルを替える場合は、`site.yaml` の `embed.dim` を変更し、`admin reembed`、`admin index --full` の順に実行します

## 8. LoRA 学習（任意）

ノウハウの提供だけでは足りず、品質 A の作業が 500 件以上ある場合にだけ検討してください。推論に使っていない GPU が必要です。

```bash
H=<インストール先>; V=site-v1; BASE=<safetensors モデルのフォルダー>
$H/teamcode.sh admin repo-train <リポジトリ> on
python3 -m venv ~/train-venv && ~/train-venv/bin/pip install -r train/requirements.txt
$H/teamcode.sh admin export-dataset /data/train/$V --evals /data/evals
~/train-venv/bin/python train/train_lora.py sft --model $BASE --data $H/data/train/$V/sft.jsonl --out ~/train/$V
PY=~/train-venv/bin/python train/convert.sh <llama.cpp のソース> $BASE ~/train/$V $H/models/lora/$V.gguf
# .env: LORA_ARGS=--lora-scaled /models/lora/site-v1.gguf:0   その後 teamcode.sh up を実行
$H/teamcode.sh admin version-add $V --base <モデル名> --lora /models/lora/$V.gguf
$H/teamcode.sh admin eval $V-01 --version $V --dir /data/evals
$H/teamcode.sh admin compare <既存の評価> $V-01
$H/teamcode.sh admin deploy $V --stage canary
```

- `:0` は必須です。省略すると、LoRA がすべてのリクエストに適用されます
- 外部のモデルが作った結果は、既定では学習データから除外します。サービスの規約を確認してから `dataset.external_outputs` を変更してください

## 9. メッセンジャーの設定

| メッセンジャー | 準備 | 既定で送信する内容 |
| --- | --- | --- |
| Telegram | BotFather でボットを作成 → `TELEGRAM_BOT_TOKEN` | 作業番号と状態 |
| Slack | Socket Mode のアプリ、権限 `chat:write` と `im:history`、イベント `message.im` → `SLACK_BOT_TOKEN`、`SLACK_APP_TOKEN` | 作業番号と状態 |
| Mattermost | ボットアカウント → `MATTERMOST_URL`、`MATTERMOST_TOKEN` | 指示の要約、教訓、ルールも含む |

詳しい手順は [Telegram・Slack との連携](messengers.md)を参照してください。概要: `secrets.env` にトークンを入力し、`site.yaml` に次の内容を追加してから、`teamcode.sh down` と `teamcode.sh up` を実行します。

```yaml
messenger:
  enabled: true
  platforms:
    telegram: {enabled: true}
```

サーバーからメッセンジャーへの接続だけを使います。外部から受け付けるポートは不要です。

## 10. 表示言語

メッセンジャーの返信、サーバーのコマンドの出力、夜間処理が書く教訓、言語を選んでいない利用者の画面に適用されます。

```bash
teamcode.sh lang            # 現在の言語
teamcode.sh lang ja         # ko、en、ja。変更後は自動で再起動します
```

- 新規インストール: `teamcode.sh setup --lang ja`、`scripts/pc-setup.sh --lang ja`。省略するとインストール中に選べます
- 0.1.8 以前からアップグレードしたサーバーは韓国語で起動します
- 保存済みの教訓は翻訳しません。状況、試行、結果、教訓などの項目名だけを各利用者の言語で表示します
- 不具合・障害台帳の CSV の 1 行目には、3 つの言語の列名を使えます
- 翻訳の追加と修正は[開発マニュアル](development.md#5-画面の文言と翻訳)を参照してください

## 11. セキュアコーディングの設定

助言の内容と使い方は[ユーザーマニュアル](usage.md#6-セキュアコーディングの助言)を参照してください。追加の設定なしで動作します。変更する場合は `site.yaml` を編集します。

```yaml
secure:
  enabled: true              # false: すべて無効
  block: true                # false: AI の提出物の「高」も確認の表示だけにする
  disabled: [empty-catch]    # 使わないルール
  custom:                    # 独自のルール
    - id: old-api
      name: 旧クライアントの使用禁止
      level: medium          # high, medium, low
      why: セキュリティ修正が提供されない
      fix: NewClient を使う
      patterns: {java: ['\bOldClient\b']}
```

- `teamcode.sh up` で反映します。拡張機能を再インストールする必要はありません
- ルールの一覧は Web 画面の `プロジェクト` → `Secure Coding` で確認できます。元のファイルは `config/secure.yaml` です
- 同じ画面で、よく見つかる弱点と修正された件数を確認できます。人の名前は記録しません
- 既存のソースを点検するには `python -m teamcode.secure <フォルダー>` を実行します。「高」レベルの弱点があると終了コードは 1 です
- 複数のメソッドにまたがる流れは、検証用イメージの find-sec-bugs が確認します。0.1.2 以前に作った `teamcode-sandbox` イメージは作り直してください

## 12. 定期点検

| 頻度 | 作業 | コマンドまたは場所 |
| --- | --- | --- |
| 毎日 | サービスの状態、夜間処理の結果 | `teamcode.sh status`、`teamcode.sh logs scheduler` |
| 毎週 | 作業数、失敗の理由、応答時間 | `teamcode.sh admin stats` |
| 毎週 | 確認が必要なノウハウ、ルールとスキルの下書き | Web 画面の `ノウハウ`、`スキル` |
| 毎週 | 外部送信の記録（使用時） | Web 画面の `外部送信` |
| 毎週 | ディスクの空き容量 | `df -h`、`docker system df` |
| 毎月 | 接続方式、許可したネットワーク、使っていないアカウント | `teamcode.sh access` |
| 四半期ごと | 復元の訓練 | [バックアップと復元](install.md#9-バックアップと復元) |

## 13. 既知の制限

- 変更の影響は Java のメソッド名で判断するため、同じ名前の別のメソッドを区別できません
- 秘密情報のマスキングは既知の形式だけを検出します
- 悪意のあるコードがテスト結果を操作する可能性があります。必ず人がレビューしてください
- サーバー 1 台の構成のみに対応しています。シングルサインオンはありません。Git の権限連携は、TeamCode が内蔵 Git に作成したリポジトリだけに対応しています
- 協業の担当範囲はファイルとフォルダー単位です。協業の状況はメッセンジャーに通知されません
- 業務支援: Web 画面のみ。VS Code ではノウハウ検索だけを使えます。添付はテキストファイルのみ
