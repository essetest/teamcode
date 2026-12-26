# TeamCode

[English](README.md) | **日本語** | [한국어](README.ko.md)

チームのノウハウを失わず、モデルを替えても引き継げる AI 開発環境です。

- VS Code からコードの質問、修正、テスト生成、フォルダー分析ができます
- 作業の成功と失敗を理由とともにチームのノウハウとして自動保存し、次の作業に自動で提供します
- ノウハウはモデルではなくチームのデータベースに保存されるため、モデルを替えてもそのまま使えます
- サーバー全体を自分たちで運用します。インターネットに接続できない閉域網でも使えます

> 画面、コマンドの出力、AI への指示文は現在韓国語のみです。ドキュメントは英語、日本語、韓国語で提供し、日本語マニュアルでは韓国語の画面表示に訳を付けています。

## 主な機能

| 機能 | 内容 |
| --- | --- |
| VS Code 拡張機能 Team Code | 開いているフォルダーのコードを分析し、修正案を提示します。接続した AI、チームのノウハウ、ほかの人や AI メンバーと 1 つの画面で話せます。既定では、承認するまで元のファイルは変わりません。OpenCode エンジンまたは内蔵エンジンを使います |
| ノウハウ | 承認、却下、取り消し、テスト結果から自動で作成します。AI が編集する直前に、同じファイルの過去の失敗を提供します |
| チームのルール | 担当者が承認したルールを、対象のモジュール、リポジトリ、プロジェクトのすべての作業に提供します |
| AI メンバー | サーバー、VS Code、外部の AI プログラム（Claude Code、Codex、OpenCode）がメンバーとして作業します。検証と人の承認が必須です |
| セキュアコーディングの助言 | 人と AI がコードを書いている間に、脆弱な実装と対策を自動で知らせます。インターネットもモデルも不要です。AI が作った「高」レベルの弱点は提出時に止めます |
| 隔離された検証 | ネットワークのないコンテナーでビルド、テスト、ミューテーションテスト、静的解析を行います（Java、Maven） |
| AI の接続 | ローカル AI（llama.cpp、Ollama、LM Studio、vLLM）、クラウド AI（Claude、OpenAI、Gemini）、OpenRouter、OpenAI 互換 API から選べます。メイン AI と AI メンバーごとに別の AI を指定できます。外部への送信は既定で無効です |
| 接続方式 | VPN 専用（既定）または直接接続（HTTPS）を選べます |
| メッセンジャー | Telegram、Slack、Mattermost から作業を依頼し、通知を受け取れます。コードは送信しません |

## クイックスタート

必要なもの: Docker、インターネット接続（初回のイメージ作成時）、20 GB の空きディスク、接続する AI 1 つ以上（ローカル AI または外部サービスの API キー）

```bash
git clone https://github.com/essetest/teamcode.git
cd teamcode
scripts/pc-setup.sh
```

- Windows では WSL のターミナル、Mac ではターミナルで実行します。インストール先は `~/teamcode` です
- 最後に使用する AI を選びます。後から変更する場合は `~/teamcode/teamcode.sh ai` を実行します
- ブラウザーで `http://127.0.0.1:18000` を開きます。API キーは `~/teamcode/teamcode.sh key` で確認できます
- VS Code に `vscode-extension/team-code-<バージョン>.vsix` をインストールし、F1 → `Team Code: 서버 연결`（サーバー接続）を実行します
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
| [インストール](docs/ja/install.md) | PC、Mac、サーバー、閉域網へのインストール、接続方式、モデル接続、アップグレード、バックアップ |
| [使い方](docs/ja/usage.md) | VS Code、Web 画面、作業の依頼、ノウハウ、メッセンジャー |
| [管理](docs/ja/admin.md) | ユーザー、リポジトリ、AI メンバー、ルール、効果測定、モデル交換、障害対応 |
| [開発](docs/ja/development.md) | ソース構成、開発環境、テスト、機能追加 |
| [変更履歴](CHANGELOG.md) · [貢献方法](CONTRIBUTING.md) · [セキュリティ](SECURITY.md) | |

## 現在の状態と制限

初期バージョン（0.1.x）です。本番で使う前に、必ずご自身の環境でテストしてください。

- 画面、コマンドの出力、AI への指示文は韓国語のみです
- サーバーの自動検証は Maven を使う Java のみに対応しています。VS Code のチャット作業には言語の制限がありません
- Ollama との接続は、CPU 上の小さなモデルでテストしました
- LM Studio、vLLM、OpenRouter、OpenAI、Anthropic、Gemini、Telegram、Slack、Mattermost、Claude Code、Codex は、モックサーバーまたは接続仕様でのみテストしています。実際のサービスでは未確認です
- ノウハウの効果は小さなサンプルリポジトリでのみ確認しています。実際の業務での効果は[測定機能](docs/ja/admin.md#6-効果の測定)で確認してください
- セキュアコーディングの助言は、ルールで見つけられる弱点だけを確認します。公式のセキュリティ診断や人のレビューの代わりにはなりません
- 秘密情報のマスキングは既知の形式だけを検出します。リポジトリ内のパスワードは事前に削除してください

## ライセンス

[Apache License 2.0](LICENSE)。使用する外部ソフトウェアとモデルのライセンスは [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md) を参照してください。
