# TeamCode

[English](README.md) | **日本語** | [한국어](README.ko.md)

モデルを替えても、チームのノウハウを失わずに引き継げる AI 開発環境です。

- VS Code からコードの質問、修正、テスト生成、フォルダー分析ができます
- すべての成功と失敗を、理由とともにチームのノウハウとして保存し、その後の作業に自動で提供します
- ノウハウはモデルではなくチームのデータベースにあるため、モデルを替えても残ります
- サーバー全体を自分たちで運用します。インターネットに接続できない閉域網でも使えます

> 画面、コマンドの出力、AI の回答、ドキュメントは、英語、日本語、韓国語に対応しています。

## 主な機能

| 機能 | 内容 |
| --- | --- |
| VS Code 拡張機能 Team Code | 開いているフォルダーのコードを分析し、修正案を提示します。接続した AI、チームのノウハウ、ほかの人や AI メンバーと 1 つの画面で話せます。既定では、承認するまで元のファイルは変わりません。OpenCode エンジンまたは内蔵エンジンを使います |
| ノウハウ | 承認、却下、取り消し、テスト結果、会話の要点から自動で作成します。AI が編集する直前に、同じファイルの過去の失敗を提供します |
| チームのルール | 担当者が承認したルールを、対象のモジュール、リポジトリ、プロジェクトのすべての作業に提供します |
| 協業 | 1 つの目標を複数の AI がパートごとに分担して作成します。変更できるのは担当のファイルだけです。TeamCode が統合して全体をテストし、計画と最終結果は人が承認します |
| 業務支援 | システムの保守や一般業務を AI チームが支援します。1 つの AI がチームのノウハウとマニュアルを根拠にやることを書き、ほかの AI が誤りを探します。実行するのは人で、効いた方法と効かなかった方法がノウハウとして残ります。AI がシステムに接続することはありません |
| AI メンバー | サーバー、VS Code のウィンドウ、外部の AI プログラム（Claude Code、Codex、OpenCode）がメンバーとして作業します。検証と人の承認が必須です |
| セキュアコーディングの助言 | 人と AI がコードを書いている間に、脆弱な実装と対策を自動で知らせます。インターネットもモデルも不要です。AI が作った「高」レベルの弱点は提出時に止めます |
| 隔離された検証 | ネットワークのないコンテナーでビルド、テスト、ミューテーションテスト、静的解析を行います（Java、Maven） |
| AI の接続 | ローカル AI（llama.cpp、Ollama、LM Studio、vLLM）、クラウド AI（Claude、OpenAI、Gemini）、OpenRouter、OpenAI 互換 API から選べます。メイン AI、ノウハウ AI、AI メンバーごとに別の AI（複数のローカル AI サーバーを含む）を指定できます。外部への送信は既定で無効です |
| リポジトリ | Web 画面で GitHub、GitLab、Bitbucket などの Git への接続、内蔵 Git サーバーでの新規作成、ソースだけのフォルダーのアップロードができます |
| 接続方式 | VPN 専用（既定）または直接接続（HTTPS）を選べます |
| メッセンジャー | Telegram、Slack、Mattermost から作業を依頼し、通知を受け取れます。コードは送信しません |

## クイックスタート

最小環境（外部の AI、または別のマシンのモデルを使う場合、1〜3 名）

| | Linux サーバー | Windows PC | Mac |
| --- | --- | --- | --- |
| OS | Ubuntu 24.04 | Windows 11 23H2 以降、WSL2 の Ubuntu | Apple Silicon、最新または直前 2 バージョンの macOS |
| CPU・メモリ | 4 コア、8 GB | 4 コア、16 GB | 16 GB（Docker に 8 GB を割り当て） |
| 空きディスク | 40 GB | 40 GB | 40 GB |
| モデルも同じマシンで動かす場合 | 24 GB の NVIDIA GPU、メモリ 32 GB、ディスク 80 GB | 24 GB の NVIDIA GPU、メモリ 32 GB、ディスク 80 GB | メモリ 48 GB、ディスク 80 GB |

- 共通: Docker、初回インストール時のインターネット接続、接続する AI 1 つ以上（ローカル AI または外部サービスの API キー）
- ソースのダウンロードには Git が必要です。インストーラーは PC の Git を確認し、ない場合はインストールするか質問します
- 一部は推定値です。根拠と詳しい条件は[最小環境](docs/ja/install.md#最小環境)をご覧ください

```bash
git clone https://github.com/essetest/teamcode.git teamcode-src
cd teamcode-src
scripts/pc-setup.sh
```

- Windows では WSL のターミナル、Mac ではターミナルで実行します。インストール先は `~/teamcode` です
- インストーラーは Git を確認し、ソースコードの置き場所を質問します。内蔵 Git サーバーに最初のリポジトリを作成することもできます
- 最後に使用する AI を選びます。後から変更する場合は `~/teamcode/teamcode.sh ai` を実行します
- ブラウザーで `http://127.0.0.1:18000` を開きます。API キーは `~/teamcode/teamcode.sh key` で確認できます
- VS Code に `vscode-extension/team-code-<バージョン>.vsix` をインストールし、F1 → `Team Code: サーバー接続`を実行します
- 更新: `~/teamcode/teamcode.sh update`。バックアップしてから切り替え、失敗すると以前のバージョンに戻ります。0.3.0.7 以前からは[最初の 1 回だけ方法が異なります](docs/ja/install.md#8-アップグレードと元に戻す方法)
- アンインストール: `scripts/pc-setup.sh --uninstall`。ノウハウと設定は残ります。すべて削除するには `--all` を付けます。詳しくは[アンインストール](docs/ja/install.md#11-アンインストール)
- AI ごとの接続方法は[インストールマニュアル 6 章](docs/ja/install.md#6-ai-の接続必須)、すべての手順は[インストールマニュアル](docs/ja/install.md)を参照してください

モデルなしでテストだけを試す場合: `scripts/build-images.sh sandbox` → `scripts/dev.sh setup` → `scripts/dev.sh test`

## サーバーのインストールと接続方式

```bash
scripts/build-images.sh

# VPN 専用（既定）
sudo deploy/teamcode.sh setup --vpn 10.8.0.0/24 --bind 10.8.0.1 --name teamcode.internal

# 直接接続（VPN なしの HTTPS）
sudo deploy/teamcode.sh setup --access direct --name teamcode.example.com --allow 203.0.113.0/24

/srv/teamcode/teamcode.sh up
/srv/teamcode/teamcode.sh ai      # 使用する AI を選択
```

- 2 つの setup コマンドはどちらか一方だけを実行します。後から変更するには `teamcode.sh access` を使います
- 直接接続で `--allow` を省略すると、すべてのアドレスから接続できます。詳細は[接続方式](docs/ja/install.md#4-接続方式)を参照してください

## ドキュメント

| ドキュメント | 内容 |
| --- | --- |
| [インストール](docs/ja/install.md) | PC、Mac、サーバー、閉域網へのインストール、接続方式、モデル、アップグレード、バックアップ |
| [使い方](docs/ja/usage.md) | VS Code、Web 画面、作業の依頼、複数の AI による協業、ノウハウ、メッセンジャー |
| [Telegram・Slack との連携](docs/ja/messengers.md) | ボットとアプリの作成、サーバーの設定、アカウントの連携、コマンド、トラブルシューティング |
| [管理](docs/ja/admin.md) | ユーザー、リポジトリ、AI メンバー、ルール、効果測定、モデル交換、障害対応 |
| [開発](docs/ja/development.md) | ソース構成、開発環境、テスト、機能追加 |
| [変更履歴](CHANGELOG.md) · [貢献方法](CONTRIBUTING.md) · [セキュリティ](SECURITY.md) | |

## 現在の状態と制限

初期バージョン（0.x）です。本番で使う前に、必ずご自身の環境でテストしてください。

- AI への指示文は韓国語です。回答は選んだ言語で書かれます
- サーバーの自動検証は Maven を使う Java のみに対応しています。VS Code のチャット作業には言語の制限がありません
- Ollama との接続は、CPU 上の小さなモデルでテストしました
- 協業は、小さなサンプルとローカルモデルだけでテストしました。Mac では Qwen4-35B で 2 パートの例を 1 件、最後まで実行しました。外部 AI が参加する協業は未テストです。自動検証が不具合を見逃したことがあるため、最終承認の前にコードを確認してください
- 業務支援は、モックのモデルサーバーと架空の例だけでテストしました。実際のモデルの回答の品質は未確認です。点検を通った回答も誤っていることがあるため、実行する前に確認してください
- LM Studio、vLLM、OpenRouter、OpenAI、Anthropic、Gemini、Telegram、Slack、Mattermost、Claude Code、Codex は、モックサーバーまたは接続仕様でのみテストしています。実際のサービスでは未確認です
- ノウハウの効果は小さなサンプルリポジトリでのみ確認しています。実際の業務での効果は[測定機能](docs/ja/admin.md#6-効果の測定)で確認してください
- セキュアコーディングの助言は、ルールで見つけられる弱点だけを確認します。公式のセキュリティ診断や人のレビューの代わりにはなりません
- 秘密情報のマスキングは既知の形式だけを検出します。リポジトリ内のパスワードは事前に削除してください

## ライセンス

[Apache License 2.0](LICENSE)。使用する外部ソフトウェアとモデルのライセンスは [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md) を参照してください。
