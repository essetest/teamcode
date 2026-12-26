# TeamCode インストールマニュアル

[English](../en/install.md) | **日本語** | [한국어](../ko/install.md) · [ドキュメント一覧](../../README.ja.md#ドキュメント)

- `<山かっこ>` の部分は実際の値に置き換えてください
- `teamcode.sh` は `<インストール先>/teamcode.sh` を指します。既定のインストール先は PC が `~/teamcode`、サーバーが `/srv/teamcode` です
- コマンドの出力は韓国語です。確認が必要な箇所では、韓国語の表示をそのまま載せています

## 1. インストール方法を選ぶ

| 用途 | 方法 | 接続できる範囲 |
| --- | --- | --- |
| 個人利用、評価 | [PC へのインストール](#2-pc-へのインストールwindowsmac) | その PC のみ |
| VPN があるチーム | [サーバーへのインストール](#3-サーバーへのインストール)、VPN 専用 | VPN のネットワーク |
| VPN がないチーム | [サーバーへのインストール](#3-サーバーへのインストール)、直接接続 | すべて、または許可したネットワーク |
| インターネットに接続できない閉域網 | [オフラインバンドル](#7-オフラインバンドル)を作成してサーバーにインストール | 上の 2 つの方式から選択 |

### 必要なもの

| 対象 | 条件 |
| --- | --- |
| Windows PC | WSL2 の Ubuntu、Docker Desktop（WSL 連携を有効にする）、20 GB の空きディスク。ローカルモデルを使う場合は 24 GB 以上の NVIDIA GPU |
| Mac | Apple Silicon、Docker Desktop、モデルを含めて 40 GB の空きディスク。30B モデルの場合は 48 GB のメモリと oMLX。Intel Mac は非対応 |
| サーバー | Ubuntu 24.04、Docker と Compose プラグイン。ローカルモデルを使う場合は NVIDIA GPU と NVIDIA Container Toolkit |
| 共通 | VS Code 1.106 以降、Git |

サーバー側のプログラムはすべて Docker コンテナーで動きます。例外は Mac のモデルサーバーです。コンテナーから Mac の GPU を使えないため、macOS 上で直接実行します。

## 2. PC へのインストール（Windows、Mac）

### 2.1 インストール

```bash
git clone https://github.com/essetest/teamcode.git
cd teamcode
scripts/pc-setup.sh --embed
```

- Windows では WSL の Ubuntu ターミナル、Mac ではターミナルで実行します
- `--embed` を付けると、意味検索用のモデル（635 MB）をダウンロードして有効にします。後から同じコマンドで追加することもできます
- イメージの作成、設定、起動、接続確認まで自動で行います。繰り返し実行しても、設定とノウハウは保持されます
- モデルサーバーを起動するまでは、`모델 서버: 연결 안 됨`（モデルサーバー: 未接続）と表示されますが正常です
- ソースの変更を反映する場合: `scripts/pc-setup.sh --rebuild`
- ポート 18000 が使用中の場合: `TEAMCODE_PORT=<別のポート> scripts/pc-setup.sh`

### 2.2 モデルサーバーと一緒に起動する: Windows

1. ソースの `scripts/windows` フォルダーを Windows 側のフォルダーにコピーします
2. 同じフォルダーに `settings.local.ps1` を作成し、この PC のパスを書きます

```powershell
$Server  = "C:\llama.cpp\llama-server.exe"
$CudaDll = "C:\llama.cpp"
$Model   = "D:\models\Muse-Glimmer-1.5-30B-INT4-Q4_K.gguf"
```

3. `start-teamcode.cmd` をダブルクリックします。モデルサーバーとコンテナーが起動し、API キーがクリップボードにコピーされ、Web 画面が開きます
4. 終了するときは `stop-teamcode.cmd` を使います

設定できる項目は `settings.ps1` で確認できます。

### 2.3 モデルサーバーと一緒に起動する: Mac

```bash
~/teamcode/mac/start-teamcode.command
~/teamcode/mac/stop-teamcode.command
```

- 事前に [oMLX](https://omlx.ai) をインストールし、MLX 形式のモデルをダウンロードします
- モデルのフォルダーとポートは `~/teamcode/mac/settings.sh` で設定します。`MODEL_PATH` のフォルダー名は、`~/teamcode/config/site.yaml` の `model.name` と一致させてください
- ターミナルで実行してください。Finder からダブルクリックで起動するには、macOS のセキュリティ設定で許可が必要です
- Mac では LoRA を使えません

### 2.4 すでに動いているモデルサーバーを使う

OpenAI 互換の API と `/health` を提供するサーバーであれば使えます。最初のインストール時に指定します。

```bash
TEAMCODE_LLM_URL=http://<アドレス>:<ポート> TEAMCODE_LLM_KEY=<キー> scripts/pc-setup.sh
```

- 後から変更する場合は、`~/teamcode/.env` の `TEAMCODE_LLM_URL` と `TEAMCODE_LLM_KEY` を編集し、`teamcode.sh up` を実行します
- アドレスに `/v1` は含めません。同じ PC のサーバーを使う場合は、`127.0.0.1` ではなく `host.docker.internal` を指定します

### 2.5 VS Code を接続する

1. 拡張機能ビュー → `...` → VSIX からのインストール → `vscode-extension/team-code-0.1.5.vsix`
2. F1 → `Team Code: 서버 연결`（サーバー接続） → `http://127.0.0.1:18000` → API キーを入力
3. API キーは `~/teamcode/teamcode.sh key` で確認できます

- WSL のフォルダーを開く場合は、WSL のウィンドウでも手順 1 を行ってください
- 最初の質問のときに、OpenCode の実行ファイルをこのサーバーから自動でダウンロードします

## 3. サーバーへのインストール

### 3.1 イメージの準備

```bash
git clone https://github.com/essetest/teamcode.git
cd teamcode
scripts/build-images.sh
```

- 閉域網では、この手順の代わりに[オフラインバンドル](#7-オフラインバンドル)を使います。以降の `deploy/teamcode.sh` は、バンドルのフォルダーにある `./teamcode.sh` に読み替えてください
- 一般アカウントを使います。`docker` グループに追加して、ログインし直してください。このアカウントはサーバー管理者と同等の権限を持ちます

### 3.2 インストールと起動

VPN 専用（既定）

```bash
sudo deploy/teamcode.sh setup --vpn 10.8.0.0/24 --bind 10.8.0.1 --name teamcode.internal --profiles gpu,embed,git
```

直接接続

```bash
sudo deploy/teamcode.sh setup --access direct --name teamcode.example.com --allow 203.0.113.0/24 --profiles gpu,embed,git
```

起動と確認

```bash
/srv/teamcode/teamcode.sh up
/srv/teamcode/teamcode.sh status
/srv/teamcode/teamcode.sh key
```

| オプション | 意味 |
| --- | --- |
| `--access` | `vpn`（既定）または `direct`。詳細は[4 章](#4-接続方式) |
| `--vpn` | VPN 専用: 接続を許可する VPN のネットワーク。複数ある場合はカンマで区切ります |
| `--allow` | 直接接続: 接続を許可するネットワーク。省略するとすべてのアドレスを許可します |
| `--bind` | 接続を受け付けるこのサーバーのアドレス。VPN 専用では必須です。直接接続で省略すると、すべてのアドレス（0.0.0.0）で受け付けます |
| `--name` | 開発者が接続するドメイン。直接接続では IP アドレスも使えます |
| `--profiles` | 追加で起動するもの: `gpu`（モデルサーバー）、`embed`（意味検索）、`rerank`（再順位付け）、`git`（内蔵 Git） |

- `gpu`、`embed`、`rerank` を使う場合は、モデルファイルを `/srv/teamcode/models` に置きます。ファイル名は `.env` の `CODE_MODEL`、`EMBED_MODEL`、`RERANK_MODEL` と一致させてください
- 既存の Git サーバーを使う場合は `git` を除きます
- 社内ネットワークが 172.31.240.0/24 と重なる場合は、`sudo TEAMCODE_SUBNET=172.31.250 deploy/teamcode.sh setup ...` のように、setup の環境変数で変更します
- タイムゾーンも同じように `TEAMCODE_TZ=<タイムゾーン>` で指定します。既定は Asia/Seoul です。日本では Asia/Tokyo を指定してください

### 3.3 使用するポート

| 用途 | サーバー | PC |
| --- | --- | --- |
| Web 画面、API、Git、MCP | 443 | 18000 |
| 開発サーバーの VS Code（ブラウザー） | 8443 | 18443 |
| 開発サーバーの VS Code（SSH、開発者ごとに 1 つ） | 2201 から | 2201 から |

上の 2 つを変更する場合は、setup の環境変数に `TEAMCODE_PORT` と `TEAMCODE_IDE_PORT` を指定します。

### 3.4 インストール先のフォルダー

| パス | 内容 | バックアップ |
| --- | --- | --- |
| `.env`、`secrets.env` | 接続方式、DB のパスワード、外部 AI のキー、メッセンジャーのトークン | 必須 |
| `config/site.yaml` | 既定値から変更する設定 | 必須 |
| `key` | 最初の管理者の API キー | 必須 |
| `tls/` | 証明書と秘密鍵 | 必須 |
| `data/` | リポジトリのコピー、作業フォルダー、依存ライブラリ | 再作成可能 |
| `models/lora/` | LoRA | 使用時は必須 |

- ノウハウのデータベースと開発者のホームフォルダーは Docker ボリュームにあり、アップグレード後も残ります
- すべての設定項目は `teamcode.sh admin config-show` で確認できます

## 4. 接続方式

### 4.1 比較

| 項目 | VPN 専用 `vpn`（既定） | 直接接続 `direct` | PC 専用 `local` |
| --- | --- | --- | --- |
| 対象 | VPN で接続するチーム | VPN なしで社内ネットワークやインターネットから接続するチーム | インストールした PC 1 台 |
| 受け付けるアドレス | サーバーの VPN アドレス | すべて、または `--bind` | 127.0.0.1 |
| 許可する接続元 | VPN のネットワーク | すべて、または `--allow` | その PC |
| 暗号化 | HTTPS | HTTPS | HTTP |

- API キー、リポジトリの権限、人による承認は、どの方式でも同じです
- 接続元は、プロキシ、ゲートウェイ、開発サーバーの VS Code の SSH でそれぞれ確認します
- 対応しているのは IPv4 のみです

### 4.2 確認と変更

```bash
teamcode.sh access                                                               # 現在の方式を確認
teamcode.sh access direct --name teamcode.example.com                            # 直接接続、すべてのアドレスを許可
teamcode.sh access direct --name teamcode.example.com --allow 192.168.0.0/16     # 直接接続、指定したネットワークのみ
teamcode.sh access vpn --vpn 10.8.0.0/24 --bind 10.8.0.1 --name teamcode.internal
teamcode.sh access local                                                         # PC 専用に戻す。403 になる場合は scripts/pc-setup.sh を再実行
```

- 変更するとすぐに再起動します。ノウハウと設定は保持されます
- `--name` を省略すると、現在の名前を使います。PC 専用から変更する場合は必須です
- PC にインストールしたものを直接接続に変えると、アドレスは `https://<名前>:18000` になります。VS Code から接続し直してください
- アドレスが変わり、内蔵 Git を使っている場合は、開発者の PC でリモートのアドレスを変更し、リポジトリごとに `add-repo` を再実行してください

### 4.3 直接接続を使う前に

- 接続する場所が決まっている場合は、`--allow` でネットワークを制限します
- 一時証明書を、信頼できる証明書に交換します。一時証明書のままでは VS Code から接続できません
- ファイアウォールでは、3.3 のポートのうち使うものだけを開けます。Docker が開いたポートは ufw のルールを通らないため、`--allow` またはサーバーの外側のファイアウォールを使ってください
- API キーは 1 人ずつ発行します。退職や紛失の際は `teamcode.sh admin user-off <名前>` を実行します
- Docker Desktop（Windows、Mac）では、接続元のアドレスが内部アドレスに置き換わります。`--allow` は使わず、OS のファイアウォールで制限してください
- セキュリティ修正を含む新しいバージョンを適用してください。脆弱性の報告方法は [SECURITY.md](../../SECURITY.md) にあります

### 4.4 VPN 専用を使う前に

- VPN サーバーは含まれていません。既存の VPN を使ってください
- VPN 装置が接続元のアドレスを書き換える場合（NAT）は、書き換え後のネットワークを `--vpn` に指定します
- VPN に接続した PC から接続でき、VPN を切ると接続できないことを確認してください

## 5. 証明書

setup は一時証明書を作成します。組織の証明書または公的な認証局の証明書に交換してください。

```bash
cp <証明書> /srv/teamcode/tls/server.crt && cp <秘密鍵> /srv/teamcode/tls/server.key
docker restart teamcode-proxy-1
```

- 証明書ファイルには中間証明書も含めます
- 組織独自の CA を使う場合は、開発者の PC の信頼リストに CA を登録し、VS Code を再起動します
- 公的な証明書の自動更新機能はありません。更新ツールの更新後コマンドに、上の 2 行を登録してください

## 6. モデルの接続

### 6.1 ローカルモデル

| 方法 | 設定 |
| --- | --- |
| このサーバーのモデルコンテナー | setup の `--profiles gpu`。`.env` の `CODE_MODEL`、`CODE_GPU`、`SLOTS`（同時リクエスト数）、`CTX`（全体のコンテキスト長） |
| 別のサーバーの llama-server | `.env` の `TEAMCODE_LLM_URL` と `TEAMCODE_LLM_KEY`。`gpu` は除きます |
| PC のモデルサーバー | 2.2 から 2.4 |

- `config/site.yaml` の `model.max_context` は `CTX` ÷ `SLOTS` の値にします
- モデルごとの値は `site.yaml` の `model` で設定します（temperature、top_p、top_k、reasoning_effort、label）
- 別のサーバーのモデルとの通信は暗号化されていない HTTP です。専用の内部ネットワークを使うか、TLS を追加してください
- 意味検索を後から追加する場合は、`.env` の `COMPOSE_PROFILES` に `embed` を追加し、`site.yaml` で `embed.enabled: true` にして、`teamcode.sh up`、`teamcode.sh admin index --full` の順に実行します

テスト済みのモデル

| 用途 | Hugging Face リポジトリ | ファイル |
| --- | --- | --- |
| コード生成（Windows） | meta-models/Muse-Glimmer-1.5-30B-GGUF | Muse-Glimmer-1.5-30B-INT4-Q4_K.gguf |
| コード生成（Mac） | mlx-community/Muse-Glimmer-1.5-30B-oQ4e | フォルダー全体 |
| 意味検索 | gpustack/bge-m3-GGUF | bge-m3-Q8_0.gguf |

サーバーの既定のモデルは、unsloth/Qwen3.8-27B-GGUF の Qwen3.8-27B-UD-Q4_K_M.gguf です。実際の GPU ではまだテストしていません。

### 6.2 外部の AI サービス（任意）

既定では外部に何も送信しません。接続するには、次の 3 つの手順がすべて必要です。

1. `secrets.env` に使用するキーを入力します: `OPENROUTER_API_KEY`、`OPENAI_API_KEY`、`ANTHROPIC_API_KEY`、`GEMINI_API_KEY`
2. `config/site.yaml` に次の内容を追加し、`teamcode.sh up` を実行します

```yaml
external:
  enabled: true
  default_allow: [openrouter]     # プロジェクト未指定のリポジトリと個人フォルダーにも許可する場合のみ
```

3. モデルを登録し、プロジェクトごとに許可します

```bash
teamcode.sh admin version-add <表示名> --base <サービスのモデル名> --provider openrouter --context 200000 --offer
teamcode.sh admin project-set <プロジェクト> --repos <リポジトリ1> <リポジトリ2> --allow-external openrouter
```

- リクエストに関係するコード、ノウハウ、ルールがサービスに送信されます
- 制御: パスワードとキーのマスキング、指定した語句を含むリクエストの遮断、ユーザーごとの 1 日の上限、送信記録

## 7. オフラインバンドル

### 7.1 作成（インターネットに接続できる PC）

```bash
gpg --quick-gen-key "teamcode-release" ed25519 sign 2y          # 最初の 1 回だけ
gpg --armor --export teamcode-release > teamcode-pub.asc       # バンドルとは別の経路で渡す
SIGN_KEY=teamcode-release scripts/make-bundle.sh ~/teamcode-bundle --build --models --with git,gpu,embed
scripts/fetch-debs.sh ~/teamcode-debs                          # サーバーに Docker がない場合のみ
```

| オプション | 効果 |
| --- | --- |
| `--build` | イメージを作り直します。ソースの変更後は必須です |
| `--models` | 既定のモデルを含めます（約 18 GB） |
| `--with git,gpu,embed` | Git サーバー、GPU モデルサーバー、意味検索のイメージを含めます |

- サーバーと同じ種類の CPU で作成します。Apple Silicon Mac で作ったバンドルは、一般的なサーバー（amd64）にはインストールできません
- NVIDIA ドライバー、Container Toolkit、VS Code のインストーラーは別に用意します
- 開発サーバーの VS Code に言語拡張機能を含めるには、`deploy/images/extensions` に VSIX を置いて `--build` を付けます。拡張機能のライセンスを確認してください
- 別の組織にバンドルを渡す場合は、[THIRD-PARTY-NOTICES.md](../../THIRD-PARTY-NOTICES.md) の 4 章を確認してください

### 7.2 検証とインストール

```bash
sudo apt-get install -y ./teamcode-debs/*.deb                  # Docker がない場合のみ
cd <バンドルのフォルダー>
./verify.sh <別の経路で受け取ったフォルダー>/teamcode-pub.asc
sudo ./teamcode.sh setup --vpn 10.8.0.0/24 --bind 10.8.0.1 --name teamcode.internal --profiles gpu,embed,git
/srv/teamcode/teamcode.sh up
```

- 正常な場合は `Good signature` と `확인 완료: 전체 파일 일치`（確認完了: すべてのファイルが一致）が表示されます
- `FAILED`、一覧にないファイル、署名エラーのいずれかが出た場合は、インストールを中止してください

## 8. アップグレードと元に戻す方法

PC

```bash
git pull
scripts/pc-setup.sh
```

サーバー

```bash
teamcode.sh upgrade <新しいバンドルのフォルダー>   # 7.1 で作成。検証、イメージ登録、バックアップ、切り替え、確認
teamcode.sh rollback                                # 直前のバージョンに戻す。ノウハウは現在の内容を保持
teamcode.sh rollback --restore-db                   # DB もアップグレード直前に戻す
```

- 新しいバージョンの起動に失敗すると、以前のバージョンと DB に自動で戻ります
- `.env` と `config/site.yaml` は保持されます。0.1.0 からアップグレードしたサーバーは VPN 専用のままです
- VS Code には新しい VSIX をインストールしてください
- 0.1.0 より古いバージョンに戻すと、AI メンバーのアクセスキーは自動で無効になります

## 9. バックアップと復元

```bash
teamcode.sh backup /backup/teamcode            # DB、設定、キー、証明書、LoRA、内蔵 Git
teamcode.sh restore /backup/teamcode/<日付>    # DB と内蔵 Git を置き換え。実行前に現在の状態を自動でバックアップ
```

- 毎日バックアップする場合は、`crontab -e` で `0 3 * * * /srv/teamcode/teamcode.sh backup /backup/teamcode` を追加します
- パスワードとキーを含むため、バックアップの保存先は暗号化してください
- 古いバックアップは自動で削除されません
- 開発サーバーの VS Code のホームフォルダーは含まれません

## 10. トラブルシューティング

| 症状 | 対処 |
| --- | --- |
| 403（VPN 専用） | VPN に接続します。`teamcode.sh access` で許可されたネットワークを確認します |
| 403（直接接続） | `--allow` のネットワークを確認します。接続元のアドレスは `teamcode.sh logs proxy` で確認できます |
| 502 | `teamcode.sh logs gateway` |
| VS Code の証明書エラー | [5 章](#5-証明書) |
| モデルサーバーに接続できない | `teamcode.sh logs llm`。Windows は `state\llama.err.log`、Mac は `~/teamcode/mac/state/omlx.log`。メモリ不足の場合は `SLOTS` または `CTX` を減らします |
| Windows: ポート 18080 が使用中 | `settings.local.ps1` の `$LlmPort` を別の番号にします。`~/teamcode/.env` の `TEAMCODE_LLM_URL` も同じ番号に変え、`teamcode.sh up` を実行します |
| Windows: API キーがコピーされない | 画面ロックを解除してやり直すか、WSL で `~/teamcode/teamcode.sh key` を実行します |
| Mac: モデルが 404 | `site.yaml` の `model.name` とモデルのフォルダー名を比べます |
| Mac: イメージのダウンロードが進まない | Docker がログイン情報の取得を待っている可能性があります。`Ctrl+C` のあと `DOCKER_CONFIG=$(mktemp -d) docker pull <止まったイメージ>` でログインなしに取得し、もう一度実行します |
| 作業が待機のまま進まない | `teamcode.sh logs worker runner` |
| 依存ライブラリを取得できない | ネットワークまたは社内の Maven リポジトリを確認し、`teamcode.sh admin repo-warm <リポジトリ>` を実行します |
| OpenCode が起動しない | 内蔵エンジンに自動で切り替わります。原因は VS Code の出力パネルの Team Code で確認できます |
