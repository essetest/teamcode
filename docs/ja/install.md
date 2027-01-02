# TeamCode インストールマニュアル

[English](../en/install.md) | **日本語** | [한국어](../ko/install.md) · [ドキュメント一覧](../../README.ja.md#ドキュメント)

- `<山かっこ>` の部分は実際の値に置き換えてください
- `teamcode.sh` は `<インストール先>/teamcode.sh` を指します。既定のインストール先は PC が `~/teamcode`、サーバーが `/srv/teamcode` です
- コマンドの出力は、インストール時に選んだ言語で表示されます。このマニュアルでは日本語の表示を載せています

## 1. インストール方法を選ぶ

| 用途 | 方法 | 接続できる範囲 |
| --- | --- | --- |
| 個人利用、評価 | [PC へのインストール](#2-pc-へのインストールwindowsmac) | その PC のみ |
| VPN があるチーム | [サーバーへのインストール](#3-サーバーへのインストール)、VPN 専用 | VPN のネットワーク |
| VPN がないチーム | [サーバーへのインストール](#3-サーバーへのインストール)、直接接続 | すべて、または許可したネットワーク |
| インターネットに接続できない閉域網 | [オフラインバンドル](#7-オフラインバンドル)を作成してサーバーにインストール | 上の 2 つの方式から選択 |

### 最小環境

外部の AI、または別のマシンのモデルサーバーに接続する場合です。GPU は不要です。

| 項目 | Linux サーバー | Windows PC | Mac |
| --- | --- | --- | --- |
| OS | Ubuntu 24.04 LTS（64 ビット x86） | Windows 11 23H2 以降の Pro・Enterprise・Education、WSL 2.1.5 以降と Ubuntu 24.04 | Apple Silicon（M1 以降）。最新の macOS と直前の 2 バージョン |
| Docker | Docker Engine と Compose プラグイン | Docker Desktop（WSL 連携を有効にする） | Docker Desktop |
| CPU | 4 コア | 4 コア、仮想化を有効にする | 標準構成。Docker Desktop に 4 CPU 以上を割り当てる |
| メモリ | 8 GB | 16 GB | 16 GB。Docker Desktop に 8 GB を割り当てる |
| 空きディスク | 40 GB SSD | 40 GB SSD | 40 GB |

- 共通: Git（ない場合はインストーラーがインストールします）、VS Code 1.106 以降、初回インストール時のインターネット接続（[オフラインバンドル](#7-オフラインバンドル)を使う場合は不要）
- この最小環境は 1〜3 名での利用を想定しています。10 名程度のチームには 8 コア、メモリ 32 GB、SSD 200 GB を推奨します
- CPU が 4 個未満の場合、コード検証用のコンテナーが起動しません。`config/site.yaml` の `sandbox.cpus` を CPU 数以下に変更してください
- メモリが 8 GB の Linux マシンや 16 GB の PC（WSL は既定で半分の 8 GB を使用）では、コード検証がメモリを使い切らないように、`config/site.yaml` に次の内容を追加して `teamcode.sh up` を実行してください。Mac の新規インストールでは自動で制限されます。`sandbox` の項目が既にある場合は、その中を変更してください

```yaml
sandbox:
  concurrency: 1
  memory: 4g
```

モデルを同じマシンで動かす場合（27B〜30B の 4 ビットモデルの場合。上の表に追加）

| 項目 | Linux サーバー | Windows PC | Mac |
| --- | --- | --- | --- |
| GPU | 24 GB 以上の NVIDIA GPU と NVIDIA Container Toolkit | 24 GB 以上の NVIDIA GPU | 内蔵 GPU を使用。oMLX をインストール |
| メモリ | 32 GB | 32 GB | 48 GB（ユニファイドメモリ） |
| 空きディスク | 80 GB SSD | 80 GB SSD | 80 GB |

- GPU 24 GB は、同時に 1 件、コンテキスト 65536 の場合です。Linux サーバーでは `.env` に `SLOTS=1` と `CTX=65536` を指定してください。既定値（同時 5 件、合計コンテキスト 327680）にはより大きな GPU が必要です
- 意味検索モデル（`--embed`）は CPU で動きます。メモリを 2 GB 追加することを推奨します
- 非対応: Intel Mac、複数人が接続する Mac サーバー、Windows Server 上の Docker Desktop

数値の根拠

| 区分 | 内容 |
| --- | --- |
| 測定（Linux、0.2.1） | 待機中のサーバーコンテナー全体のメモリは約 250 MB。インストール直後のディスク使用量は約 15 GB（イメージ、ビルドキャッシュ、ソース） |
| 実際にテストしたマシン | Linux: 4 コア・16 GB（GPU なし）。Windows: RTX 5090 32 GB・メモリ 128 GB。Mac: M5 Pro 48 GB、Docker への割り当て 8 GB |
| 推定 | 上のマシンより低い構成はすべて推定です。コード検証 1 件の既定の上限（4 CPU、メモリ 8 GB）とモデルのサイズから計算しました。その構成のマシンではテストしていません |
| 外部の基準 | Windows と macOS のバージョンは Docker Desktop の要件に従います（[Windows](https://docs.docker.com/desktop/setup/install/windows-install/)、[Mac](https://docs.docker.com/desktop/setup/install/mac-install/)） |

サーバー側のプログラムはすべて Docker コンテナーで動きます。例外は Mac のモデルサーバーです。コンテナーから Mac の GPU を使えないため、macOS 上で直接実行します。

## 2. PC へのインストール（Windows、Mac）

### 2.1 インストール

```bash
git clone https://github.com/essetest/teamcode.git teamcode-src
cd teamcode-src
scripts/pc-setup.sh --embed
```

- Windows では WSL の Ubuntu ターミナル、Mac ではターミナルで実行します
- リポジトリが非公開の間は、アクセス権のある GitHub アカウントが必要です。権限がないと `Repository not found` または 404 になります。SSH キーを登録している場合: `git clone git@github.com:essetest/teamcode.git teamcode-src`
- `--embed` を付けると、意味検索用のモデル（635 MB）をダウンロードして有効にします。後から同じコマンドで追加することもできます
- イメージの作成、設定、起動、接続確認まで自動で行います。繰り返し実行しても、設定とノウハウは保持されます
- 最初に言語（韓国語、英語、日本語）を選びます。直接指定する場合は `scripts/pc-setup.sh --lang ja` を使います。後で変更するには `~/teamcode/teamcode.sh lang ja` を実行します
- 次に、この PC に git があるか確認します。ない場合は `git を今インストールしますか?` と表示されるので、`y` を入力します。詳細は [2.1.2](#212-git-の確認とインストール)を参照してください
- 続いて `ソースコードを置くGitはどれにしますか?` と表示されます。Git サーバーを一緒にインストールする、既に使っている Git に接続する、この PC のフォルダーを使う、のいずれかを選びます。詳細は [2.1.1](#211-ソースコードの場所を選ぶ)を参照してください
- 最後に `どのAIに接続しますか?`と表示されます。使用する AI を選んでください。詳細は[6 章](#6-ai-の接続必須)を参照してください
- 完了すると、Web 画面のアドレスとポート、管理者キーの確認方法が表示されます。もう一度表示するには `~/teamcode/teamcode.sh web` を実行します
- 2.2 または 2.3 のモデルサーバーを使う場合は、Enter でメニューを終えてからモデルサーバーを起動します。それまでは `メインAI: 未接続`と表示されますが正常です
- Ollama、LM Studio、クラウド AI、OpenRouter だけを使う場合、2.2 から 2.4 は不要です
- ソースの変更を反映する場合: `scripts/pc-setup.sh --rebuild`
- ポート 18000 が使用中の場合: `TEAMCODE_PORT=<別のポート> scripts/pc-setup.sh`
- 質問の順序: 言語 → git のインストール（ない場合）→ 使う Git → 管理者の Git アカウント名（1 を選んだ場合）→ リポジトリのメニュー → AI
- 1 台の PC に 2 つ目をインストールする場合は、`TEAMCODE_HOME`、`TEAMCODE_PROJECT`、`TEAMCODE_SUBNET`、`TEAMCODE_PORT` をすべて別の値にします。検証用イメージ `teamcode-sandbox-java` は共用のため、後からインストールした版に置き換わります

### 2.1.1 ソースコードの場所を選ぶ

| 選択 | 内容 | 事前に指定するオプション |
| --- | --- | --- |
| 1 | 内蔵 Git サーバーを TeamCode と一緒にインストールします。アドレスは `<Web のアドレス>/git/` です | `--git builtin` |
| 2 | 既に使っている Git に接続します: GitHub、GitLab、Bitbucket、社内 Git | `--git external` |
| 3 | このマシンのフォルダーにある Git リポジトリを使います | `--git local:<フォルダー>` |
| Enter | 後で決めます。次から質問しないようにするにはオプションを使います | `--git later` |

- 質問は一度だけ表示されます。0.2.1.1 以前から更新した場合も一度表示されます
- 1 を選ぶと、サーバーの起動後に管理者の Git アカウント名を質問し、続いてリポジトリのメニューを表示します。新しいリポジトリの作成、ソースだけのフォルダーのアップロード、外部 Git への接続ができます
- アカウント名を入力すると仮パスワードが表示されます。`<Web のアドレス>/git/` にログインして変更すると、clone と push ができるようになります
- 2 または 3 を選ぶと、サーバーの起動後にリポジトリの登録メニューが表示されます。どの場合も Enter で終えて、後で Web 画面の `リポジトリ管理` から行えます
- 後で変更する場合: `~/teamcode/teamcode.sh git builtin`、`git external`、`git local <フォルダー>`。現在の状態は `teamcode.sh git` で確認できます
- 3 つを併用できます。登録方法は[管理マニュアル 2 章](admin.md#2-リポジトリとプロジェクト)を参照してください
- サーバーの `teamcode.sh setup` でも、同じ質問とオプションを使います

### 2.1.2 git の確認とインストール

内蔵 Git サーバーとは別のものです。開発者がリポジトリを clone、commit、push するときに使うプログラムです。

| マシン | インストール方法 |
| --- | --- |
| Linux、WSL | `apt` または `dnf`。管理者パスワードが必要です |
| Windows | Windows で開いた VS Code に必要なため、WSL の git とは別に確認します。`winget` で Git for Windows をインストールします。許可の確認では `はい` を選んでください |
| Mac | Homebrew がある場合は `brew install git`、ない場合は Apple デベロッパツールのウィンドウが表示されるので `インストール` を選びます |

- `n` を入力すると、次から質問しません。後でインストールする場合: `~/teamcode/teamcode.sh git install`
- 質問せずにインストールする場合: `scripts/pc-setup.sh --install-git`
- 初めてコミットする前に一度設定します: `git config --global user.name "名前"`、 `git config --global user.email "name@example.com"`
- インストールできなくても、TeamCode のインストールは続行します。インターネットに接続できないマシンには、事前に git をインストールしてください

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

- 設定できる項目は `settings.ps1` で確認できます
- メイン AI とすべての AI メンバーが別の AI を使う場合は、モデルサーバーを起動せず TeamCode だけを起動します

### 2.3 モデルサーバーと一緒に起動する: Mac

```bash
~/teamcode/mac/start-teamcode.command
~/teamcode/mac/stop-teamcode.command
```

- 事前に [oMLX](https://omlx.ai) をインストールし、MLX 形式のモデルをダウンロードします
- 空きメモリが 24 GB 必要です（`settings.sh` の `NEED_GB`）。足りない場合は `メモリ不足` と表示して止まります。oMLX アプリなどで読み込んだモデルを解放してからやり直してください
- `モデルフォルダーなし` と表示されたら、モデルをダウンロードするか `MODEL_PATH` を実際のフォルダーに変更します。使わない場合は `~/teamcode/teamcode.sh ai` で別の AI に接続します
- メイン AI と AI メンバーがすべて別の AI を使う場合は、モデルサーバーを起動せず TeamCode だけを起動します。oMLX アプリに読み込み済みのモデルを使う方法は [6.2](#62-ローカル-ai-の準備) を参照してください
- 起動が終わると API キーがクリップボードにコピーされます。Web 画面で `Cmd+V` を押してください
- モデルのフォルダーとポートは `~/teamcode/mac/settings.sh` で設定します。`MODEL_PATH` のフォルダー名は、`~/teamcode/config/site.yaml` の `model.name` と一致させてください
- ターミナルで実行してください。Finder からダブルクリックで起動するには、macOS のセキュリティ設定で許可が必要です
- Mac では LoRA を使えません

### 2.4 すでに動いているモデルサーバーを既定として使う

llama-server のように `/health` を提供するサーバーだけが対象です。Ollama、LM Studio、vLLM は [6.1](#61-接続するサービスを選ぶ) の 2 番を使ってください。最初のインストール時に指定します。

```bash
TEAMCODE_LLM_URL=http://<アドレス>:<ポート> TEAMCODE_LLM_KEY=<キー> scripts/pc-setup.sh
```

- 後から変更する場合は、`~/teamcode/.env` の `TEAMCODE_LLM_URL` と `TEAMCODE_LLM_KEY` を編集し、`teamcode.sh up` を実行します
- アドレスに `/v1` は含めません。同じ PC のサーバーを使う場合は、`127.0.0.1` ではなく `host.docker.internal` を指定します

### 2.5 VS Code を接続する

1. 拡張機能ビュー → `...` → VSIX からのインストール → `vscode-extension/team-code-0.2.4.vsix`
2. F1 → `Team Code: サーバー接続` → `http://127.0.0.1:18000` → API キーを入力
3. API キーは `~/teamcode/teamcode.sh key` で確認できます。AI サービスのキーではなく、TeamCode に接続するためのキーです
4. メイン AI が接続されていないと表示されたら、`AI接続設定`を選びます

- WSL のフォルダーを開く場合は、WSL のウィンドウでも手順 1 を行ってください
- 最初の質問のときに、OpenCode の実行ファイルをこのサーバーから自動でダウンロードします

## 3. サーバーへのインストール

### 3.1 イメージの準備

```bash
git clone https://github.com/essetest/teamcode.git teamcode-src
cd teamcode-src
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
/srv/teamcode/teamcode.sh ai          # 使用する AI を選択（必須）。6 章を参照
/srv/teamcode/teamcode.sh status      # メインAI: 接続済み を確認
/srv/teamcode/teamcode.sh web         # Web 画面のアドレスとポート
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
| `--git` | ソースコードの場所を質問せずに指定します。[2.1.1](#211-ソースコードの場所を選ぶ) |
| `--install-git` | このマシンに git がない場合、質問せずにインストールします。[2.1.2](#212-git-の確認とインストール) |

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
| `.env`、`secrets.env` | 接続方式、DB のパスワード、AI サービスのキーを暗号化するキー、メッセンジャーのトークン | 必須 |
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
- アドレスが変わり、内蔵 Git を使っている場合は、開発者の PC でリモートのアドレスを変更し、`add-repo` で登録したリポジトリごとに `add-repo` を再実行してください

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

## 6. AI の接続（必須）

- AI が接続されていないと、質問、コードの修正、AI メンバーの作業はすべて失敗します
- 接続はサーバーに一度だけ登録します。Web 画面、VS Code、コマンドライン、AI メンバーのすべてで使われます
- 確認するには `teamcode.sh status` を実行し、`メインAI: 接続済み`と表示されることを確かめます

> **クラウド AI（Claude、OpenAI、Gemini）、OpenRouter、外部の OpenAI 互換 API を使う場合は、次の順に進めてください**
>
> 1. サーバーをインストールしたマシンで、外部への送信を許可します。既定ではすべて遮断されています
>    - PC にインストールした場合: `~/teamcode/teamcode.sh external on`
>    - サーバーにインストールした場合: `/srv/teamcode/teamcode.sh external on`
> 2. AI を接続します。`teamcode.sh ai`、Web 画面の `AI接続`、VS Code の入力欄の `/connect` のどれでもかまいません
> 3. 接続するときに、**コードを送信してもよいプロジェクトを許可**します。許可していないプロジェクトでは、その AI は一覧に表示されません
>
> ローカル AI だけを使う場合、1 と 3 は不要です。詳しくは [6.3](#63-クラウド-aiopenrouteropenai-互換-api) を参照してください

### 6.1 接続するサービスを選ぶ

サーバーをインストールしたマシンで実行します。PC へのインストールでは、最後に同じメニューが自動で表示されます。

```bash
teamcode.sh ai
```

| 番号 | サービス | 必要なもの | 外部への送信 |
| --- | --- | --- | --- |
| 1 | このサーバーのローカル AI（既定のモデルサーバー） | [6.6](#66-既定のモデルサーバー) のモデルサーバーの起動 | なし |
| 2 | 別のローカル AI: Ollama、LM Studio、vLLM、llama.cpp、社内の AI サーバー | サーバーのアドレス。[6.2](#62-ローカル-ai-の準備) を参照 | なし |
| 3 | クラウド AI: Claude、OpenAI、Gemini | API キー。[6.3](#63-クラウド-aiopenrouteropenai-互換-api) を参照 | あり |
| 4 | OpenRouter | API キー | あり |
| 5 | その他の OpenAI 互換 API | `https` のアドレスと API キー | あり |

番号を選んだ後の流れは次のとおりです。

1. サービスを選び、アドレスと API キーを入力します。キーは入力中も画面に表示されません
2. サービスが返す一覧からモデルを選びます。20 件ずつ表示され、`n` で次のページ、`p` で前のページに移動します。別のページの番号も入力できます。語を入力すると検索し、`a` で全一覧に戻ります
3. 応答とツール呼び出しを自動でテストします。ツールを呼び出せないモデルでは、質問はできますがコードの修正は失敗することがあります
4. 使う対象を選びます: メイン AI、ノウハウ AI、AI メンバーのいずれか
5. 外部のサービスの場合は、送信を許可するリポジトリを選びます

- モデルを選ばずに Enter を押すと、接続だけが保存されます。モデルは後から Web 画面、VS Code、`teamcode.sh ai` で指定できます
- メイン AI が接続されていない場合、Web 画面はログイン直後に `AI接続`画面を表示します

### 6.2 ローカル AI の準備

| プログラム | アドレス | 起動方法 |
| --- | --- | --- |
| Ollama | `http://localhost:11434/v1` | コンテキスト長を 64000 以上にします: `OLLAMA_CONTEXT_LENGTH=64000 ollama serve`。既定値は GPU メモリによって 4096 まで小さくなり、コーディングには足りません |
| LM Studio | `http://localhost:1234/v1` | Developer 画面でサーバーを起動します。モデルを読み込むときにコンテキスト長を指定します |
| oMLX アプリ（Mac） | `http://localhost:<ポート>/v1` | アプリでモデルを読み込んでサーバーを起動し、一覧で社内の AI サーバーを選びます。ポートはアプリの設定で確認します（テストした Mac では 1234。LM Studio と重なることがあります）。キーがなければ Enter |
| vLLM | `http://localhost:8000/v1` | `--enable-auto-tool-choice --tool-call-parser <モデルに合う値>` |
| llama.cpp | `http://localhost:8080/v1` | `llama-server --jinja -c <コンテキスト長>` |
| 社内の AI サーバー | `http://<アドレス>:<ポート>/v1` | OpenAI 互換 API とツール呼び出しに対応していること |

- `localhost` は TeamCode サーバーをインストールしたマシンを指します。開発者の PC ではありません
- Linux サーバーではコンテナーから接続するため、モデルのプログラムを `127.0.0.1` 以外でも受け付けるように起動します。例: `OLLAMA_HOST=0.0.0.0`、`--host 0.0.0.0`。外部からの接続はファイアウォールで遮断してください
- Windows と Mac の Docker Desktop では、`127.0.0.1` で起動したプログラムにも接続できます
- 別のマシンのモデルサーバーを使う場合は、内部ネットワークのアドレスを入力します
- ローカル AI として公開 IP アドレスを登録することはできません。組織の内部で使っている公開アドレス帯は `config/site.yaml` に追加し、`teamcode.sh up` を実行します

```yaml
external:
  internal_networks: [203.0.113.0/24]
```

### 6.3 クラウド AI、OpenRouter、OpenAI 互換 API

既定では外部に何も送信しません。`teamcode.sh ai` で 3 から 5 を選ぶと、最初に外部サービスを許可するか確認します。

```bash
teamcode.sh external          # 現在の状態
teamcode.sh external on       # 許可。サーバー管理者だけが実行できます
teamcode.sh external off      # 再び遮断。登録した接続は残りますが、使えなくなります
```

| サービス | API キーの発行 |
| --- | --- |
| Claude | platform.claude.com |
| OpenAI | platform.openai.com |
| Gemini | aistudio.google.com |
| OpenRouter | openrouter.ai |

送信できる範囲は接続ごとに指定します。許可していないリポジトリでは、その AI を使えません。

| 対象 | Web の `AI接続` → 接続を選択 → `外部送信の許可範囲` | コマンド |
| --- | --- | --- |
| プロジェクトに属するリポジトリ | プロジェクトを選択 | `teamcode.sh ai allow <接続> --projects <プロジェクト>` |
| その他のリポジトリ、個人フォルダー | `プロジェクトに属さないリポジトリと個人フォルダー` | `teamcode.sh ai allow <接続> --others on` |

- 許可したリポジトリの指示、コード、ノウハウ、ルールがサービスに送信されます
- 制御: パスワードとキーのマスキング、指定した語句を含むリクエストの遮断、ユーザーごとの 1 日の上限、送信記録（Web の `外部送信`）
- サーバーからインターネットに接続できる必要があります。閉域網では 1 と 2 だけを使ってください

### 6.4 メイン AI、ノウハウ AI、AI メンバーの AI

役割は 2 つあります。

- ノウハウ AI: チームのノウハウを作り、探す役割です。TeamCode サーバー内の小さなモデルでも対応できます
- 開発 AI: コードの作成と分析、AI メンバーの作業を行います。別の GPU サーバー、クラウド AI、API を使えます。メイン AI は既定で使う開発 AI です

小規模なネットワークでは、ノウハウ AI を指定せず、メイン AI 1 つで両方の役割を兼ねます。

| 対象 | 使われる作業 | 指定しない場合 |
| --- | --- | --- |
| メイン AI | 質問、VS Code のチャット、担当を決めていない作業 | 既定のモデルサーバー |
| ノウハウ AI | ノウハウの抽出、要約、ノウハウへの質問の回答 | メイン AI と同じ |
| AI メンバー（サーバー実行、VS Code 勤務） | そのメンバーが担当する作業 | メイン AI と同じ |
| AI メンバー（外部の AI プログラム） | Claude Code、Codex などが自分で作業 | そのプログラムで選択 |

| 画面 | 場所 |
| --- | --- |
| Web | `AI接続` → メイン AI、ノウハウ AI、メンバーの横の `変更` |
| VS Code | 入力欄で `/ai`（状態と変更）、`/connect`（新しい接続）、`/models`（チャットのモデルの選択）。F1 → `Team Code: AI接続設定` も使えます |
| コマンドライン | 次のコマンド |

```bash
teamcode.sh ai status                                     # 誰がどの AI を使うか
teamcode.sh ai add ollama --no-key                        # 接続の登録。名前は teamcode.sh ai services で確認
teamcode.sh ai add openrouter                             # キーは実行後に入力
teamcode.sh ai models openrouter <検索する語>
teamcode.sh ai test openrouter <モデル>
teamcode.sh ai use main ollama <モデル> --context 64000
teamcode.sh ai use <AI メンバー> openrouter <モデル>
teamcode.sh ai use <AI メンバー> main                     # メイン AI と同じに戻す
teamcode.sh ai use main local                             # 既定のモデルサーバーに戻す
teamcode.sh ai use knowhow ollama <モデル>                # ノウハウ AI を別に指定
teamcode.sh ai use knowhow main                           # メイン AI が兼任
teamcode.sh ai remove openrouter
```

- 変更できるのは管理者だけです。ほかのユーザーは状態だけを確認できます
- `--context` は最大入力トークン数です。モデルサーバーの実際のコンテキスト長より大きいと、長い作業でエラーになります。サービスが長さを返す場合は自動で入力されます
- モデルが返す最大長が PC のメモリに対して大きすぎることがあります。48 GB の Mac では Qwen4-35B が 1,048,576 と自動入力されたため、`--context 65536` に下げてテストしました
- ノウハウ AI が外部サービスで、送信を許可していないリポジトリの場合、メイン AI には切り替えず、見つかった事例だけを表示します。自動整理と要約は行いません
- ノウハウ AI に接続できない場合も同じです。ノウハウの保存と検索は AI がなくても動作します
- 閉域網でノウハウを外部に送らないようにするには、ノウハウ AI にローカル AI を指定します
- 開発者が VS Code で選べるモデルを追加する場合: `teamcode.sh ai use offer <接続> <モデル>`
- 開発者の PC のコマンドラインでは、`teamcode login <サーバーのアドレス>` の後に `teamcode ai` を実行します

### 6.5 キーの保管

- API キーは暗号化してサーバーの DB に保存します。開発者の PC や VS Code には保存しません
- 暗号化キーは `secrets.env` の `TEAMCODE_SECRET_KEY` で、`teamcode.sh up` が自動で作成します。変更または削除した場合は、登録した API キーをすべて入力し直す必要があります
- キーを変更するには、Web の `AI接続` で接続を選ぶか、`teamcode.sh ai edit <接続> --key` を実行します
- `secrets.env` に `OPENROUTER_API_KEY` などを直接書く従来の方法も引き続き使えます

### 6.6 既定のモデルサーバー

メニューの 1 番が使うモデルサーバーです。アドレスはインストール時に決まり、`.env` で変更できます。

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

### 6.7 接続の問題

| 表示 | 対処 |
| --- | --- |
| `メインAI: 未接続` | `teamcode.sh ai` でサービスを選びます。既定のモデルサーバーを使う場合は `teamcode.sh logs llm`、Windows は `state\llama.err.log`、Mac は `~/teamcode/mac/state/omlx.log` を確認します。メモリ不足の場合は `SLOTS` または `CTX` を減らします |
| `接続失敗` | モデルのプログラムが動いているか、ポートと `/v1` が正しいか、Linux では `0.0.0.0` で起動しているかを確認します |
| `ツール呼び出し不可` | 6.2 の起動方法を確認するか、ツール呼び出しに対応したモデルに変更します |
| 応答 401、403 | API キー、サービスの支払い状況、モデルの利用権限を確認します |
| `外部AI接続がオフです` | `teamcode.sh external on` |
| `使えないリポジトリ` | その接続の外部送信の許可範囲にプロジェクトを追加します |
| 長い作業でコンテキスト長のエラー | モデルサーバーのコンテキスト長を増やすか、`--context` に実際の値を指定します |
| `キーの再入力が必要` | `TEAMCODE_SECRET_KEY` が変わっています。各接続のキーを入力し直してください |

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

- 正常な場合は `Good signature` と `確認完了: 全ファイル一致`が表示されます
- `FAILED`、一覧にないファイル、署名エラーのいずれかが出た場合は、インストールを中止してください

## 8. アップグレードと元に戻す方法

PC（インターネットが必要、0.3.0.8 以降）

```bash
~/teamcode/teamcode.sh update --check   # 新しいバージョンがあるか確認するだけ
~/teamcode/teamcode.sh update           # 確認、ダウンロード、イメージ作成、バックアップ、切り替え、状態確認
```

- ソースを `git clone` で取得した場合も、圧縮ファイルで取得した場合も同じです。ソースフォルダーは不要です
- `yes` と入力すると始まります。質問を省略するには `--yes` を付けます
- イメージの作成には数分かかりますが、その間も現在のバージョンを使えます。サーバーが止まるのは、バックアップ後に切り替える間だけです
- 切り替え前に失敗した場合、変更はありません。切り替え中に失敗したり `Ctrl+C` で中断したりすると、以前のバージョンと DB に自動で戻ります
- バックアップの場所は `~/teamcode/backups/<日付>` です。パスワードとキーを含みます
- 直前のバージョンに戻す場合: `~/teamcode/teamcode.sh rollback`
- 停止中でも実行できます。終了後、サーバーは起動した状態になります
- ダウンロードしたファイルはリリースの `SHA256SUMS` と比較します。破損は検出できますが、署名の確認ではありません
- 新しいバージョンを確認するのは、このコマンドを実行したときだけです。自動で外部に接続することはありません
- 新しいソースは `~/teamcode/source` にあり、以前にダウンロードしたソースは自動で削除されます。以前のバージョンのイメージは元に戻すために残ります。不要な場合は `docker image rm teamcode-server:<バージョン> teamcode-proxy:<バージョン> teamcode-ide:<バージョン>`

0.3.0.7 以前から初めて更新する場合: `update` コマンドがまだないため、新しいソースで一度だけ次を実行します。同じようにバックアップと自動復旧を行います

```bash
git pull                 # 圧縮ファイルの場合: 新しいリリースを新しいフォルダーに展開し、そこへ移動
scripts/pc-setup.sh
```

- インストール済みのバージョンより古いソースで実行すると、何も変更せずに中止します

サーバー

```bash
teamcode.sh upgrade <新しいバンドルのフォルダー>   # 7.1 で作成。検証、イメージ登録、バックアップ、切り替え、確認
teamcode.sh rollback                                # 直前のバージョンに戻す。ノウハウは現在の内容を保持
teamcode.sh rollback --restore-db                   # DB もアップグレード直前に戻す
```

- 新しいバージョンの起動に失敗すると、以前のバージョンと DB に自動で戻ります
- `.env` と `config/site.yaml` は保持されます。0.1.0 からアップグレードしたサーバーは VPN 専用のままです
- VS Code 拡張機能のバージョンが変わった場合は、新しい VSIX をインストールしてください。`update` の終了時にファイルの場所を表示します
- Windows では `scripts/windows` を Windows 側へもう一度コピーします。`settings.local.ps1` はそのまま使えます
- 0.1.5 以前からアップグレードした直後に、`teamcode.sh up` を 1 回実行します。AI サービスのキーを暗号化するキーが作成されます
- 0.1.5 以前に戻す前に、`teamcode.sh ai use main local` を実行します。画面で登録した AI の接続は以前のバージョンでは使えません
- 0.2.1.6 以前からアップグレードした場合: 協業用のデータベーステーブル 3 つが自動で追加されます。ほかの設定は不要です
- 0.2.1.5 以前からアップグレードした場合: 検証用イメージの再作成が必要です。`scripts/pc-setup.sh` と、`--build` で作成したバンドルには含まれます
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
| メイン AI が未接続、モデルの応答がない | [6.7](#67-接続の問題) |
| Windows: ポート 18080 が使用中 | `settings.local.ps1` の `$LlmPort` を別の番号にします。`~/teamcode/.env` の `TEAMCODE_LLM_URL` も同じ番号に変え、`teamcode.sh up` を実行します |
| Windows: API キーがコピーされない | 画面ロックを解除してやり直すか、WSL で `~/teamcode/teamcode.sh key` を実行します |
| Mac: モデルが 404 | `site.yaml` の `model.name` とモデルのフォルダー名を比べます |
| Mac: イメージのダウンロードが進まない | Docker がログイン情報の取得を待っている可能性があります。`Ctrl+C` のあと `DOCKER_CONFIG=$(mktemp -d) docker pull <止まったイメージ>` でログインなしに取得し、もう一度実行します |
| 作業が待機のまま進まない | `teamcode.sh logs worker runner` |
| タスクが `検証サーバーにないMavenのファイル` で止まる | 必要な依存関係を書いた `pom.xml` を push し、Web 画面の `リポジトリ管理` で `今すぐ更新` を押してから、タスクをもう一度依頼します |
| 依存ライブラリを取得できない | ネットワークまたは社内の Maven リポジトリを確認し、`teamcode.sh admin repo-warm <リポジトリ>` を実行します |
| OpenCode が起動しない | 内蔵エンジンに自動で切り替わります。原因は VS Code の出力パネルの Team Code で確認できます |

## 11. アンインストール

| 方法 | 削除するもの | 残るもの |
| --- | --- | --- |
| プログラムのみ（既定） | コンテナー、イメージ | ノウハウ DB、設定、API キー、バックアップ、モデル。再インストールすると続けて使えます |
| `--all` | 上記に加えて、ノウハウ DB、設定、キー、内蔵 Git、サーバー上の VS Code のホームフォルダー、インストール先のバックアップとモデル | なし |

PC ではソースフォルダーで実行します。0.2.1 以前のインストールにも使えます。

```bash
scripts/pc-setup.sh --uninstall
scripts/pc-setup.sh --uninstall --all --backup ~/teamcode-backup      # バックアップを残してすべて削除
```

サーバーの場合

```bash
/srv/teamcode/teamcode.sh uninstall
sudo /srv/teamcode/teamcode.sh uninstall --all --backup /backup/teamcode
```

- 削除の前に確認があります。既定では `yes`、`--all` では `delete` と入力します。`--backup` なしの `--all` は元に戻せません
- バックアップに失敗した場合は何も削除しません。バックアップにはパスワードとキーが含まれます。モデルと VS Code のホームフォルダーは含まれません
- 他のプログラムのコンテナー、ボリューム、イメージは削除しません。同じマシンに別の TeamCode がある場合、イメージは残ります
- 次の共用イメージは残ります: `pgvector/pgvector`、`node:22`、`maven`、`ghcr.io/ggml-org/llama.cpp`、`gitea/gitea`。他のプログラムが使っていなければ `docker image rm <イメージ>` で削除できます。`docker builder prune` はすべてのプログラムのビルドキャッシュを削除します
- Windows: 先に `stop-teamcode.cmd` を実行してください。コピーした `scripts/windows` フォルダーとモデルファイルはご自身で削除してください
- Mac: モデルサーバーも自動で終了します。oMLX とモデルファイルはご自身で削除してください
- VS Code 拡張機能: `code --uninstall-extension teamcode.team-code`。WSL ウィンドウにインストールした場合は WSL ターミナルでも実行してください
- ソースフォルダーはご自身で削除してください
