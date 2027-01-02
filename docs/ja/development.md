# TeamCode 開発マニュアル

[English](../en/development.md) | **日本語** | [한국어](../ko/development.md) · [ドキュメント一覧](../../README.ja.md#ドキュメント)

ソースコードのコメントは韓国語です。メッセージは韓国語で書き、翻訳表で翻訳します（[5 章](#5-画面の文言と翻訳)）。

## 1. 構成

| コンテナー | 役割 |
| --- | --- |
| proxy | 唯一の接続窓口。接続元の確認、HTTPS、ファイルのダウンロード |
| gateway | 認証、モデルの中継、ノウハウの提供と記録、Web 画面、MCP |
| worker | 依頼された作業と検証 |
| runner | 隔離コンテナーの起動。Docker を操作する権限を持ち、ネットワークには接続しません |
| scheduler | 10 分ごとの索引更新、毎日 1 時の夜間処理 |
| messenger | Telegram、Slack、Mattermost との接続 |
| db、migrate | ノウハウのデータベース（PostgreSQL、pgvector）とスキーマの更新 |
| llm、embed、rerank、git | 任意: モデル、意味検索、再順位付け、内蔵 Git |
| ide-\<名前> | 開発者ごとの VS Code |

| フォルダー | 内容 |
| --- | --- |
| `teamcode/` | サーバープログラム（Python） |
| `vscode-extension/` | VS Code 拡張機能（TypeScript）と OpenCode との接続 |
| `db/` | データベースの構造。変更時は次の番号のファイルを追加し、既存のファイルは編集しません |
| `config/teamcode.yaml` | すべての設定と既定値 |
| `deploy/` | 管理ツール `teamcode.sh`、`compose.yaml`、イメージ、固定バージョンの一覧 `versions.env` |
| `scripts/` | PC へのインストール、イメージの作成、オフラインバンドル、開発とテスト、起動と終了 |
| `evals/`、`train/` | 評価課題、LoRA 学習 |
| `samples/`、`tools/`、`tests/` | サンプルリポジトリ、モックのモデルサーバー、自動テスト |

## 2. 開発環境

必要なもの: Linux、WSL または Mac、Python 3.12 以降、Docker、Git、インターネット接続

```bash
scripts/build-images.sh sandbox     # 検証用のイメージ
scripts/dev.sh setup                # 仮想環境、テスト用 DB、サンプルリポジトリ
scripts/dev.sh test                 # サーバーのテスト 約 400 件、約 4 分。モデルは不要
scripts/dev.sh test tests/test_team.py
scripts/dev.sh gateway              # テスト用サーバー http://127.0.0.1:8000
scripts/dev.sh stop
```

- root では隔離実行が拒否されます。一般アカウントを使ってください
- テスト用の DB とデータフォルダー（`~/teamcode-dev`）は、運用データとは別です
- 社内の TLS 検査装置を経由する場合は、`EXTRA_CA=<証明書ファイル>` を指定してイメージを作成します

## 3. VS Code 拡張機能

必要なもの: Node.js 22 以降

```bash
cd vscode-extension
npm ci
npm run check
npm run test:unit
npm run package             # team-code-<バージョン>.vsix を作成
```

実際の VS Code を使う自動テストです。`scripts/dev.sh gateway` を実行した状態で行います。

```bash
export TEAMCODE_TEST_URL=http://127.0.0.1:8000 TEAMCODE_TEST_KEY=<API キー>
TEAMCODE_TEST_ENGINE=builtin node test/run.mjs <VS Code の実行ファイル> mock
TEAMCODE_TEST_ENGINE=builtin node test/run.mjs <VS Code の実行ファイル> chat
```

- OpenCode エンジンをテストする場合は、`TEAMCODE_TEST_ENGINE=opencode` と `TEAMCODE_OPENCODE=<実行ファイル>` を指定します
- チームチャットの試験は `talk` です。`TEAMCODE_TEST_PEER=<別のユーザーのキー>`、`TEAMCODE_TEST_REPO`、`TEAMCODE_TEST_CLONE` も設定します
- OpenCode は、変更を加えていない固定バージョンを別プロセスとして実行します。サーバーのアドレスと API キーは OpenCode に渡しません

## 4. 目的別の変更箇所

| 目的 | 変更箇所 | テスト |
| --- | --- | --- |
| VS Code チャットの指示文とツール | `client.py` の `SYSTEM` と `TOOLS`。新しいツールは拡張機能の `tools.ts` にも追加 | `test_sessions.py` |
| 依頼された作業の指示文とツール | `agent.py` | `test_flow.py` |
| 協業: 段階の順序、指示文、範囲の制限 | `collab.py`。各段階は `tasks` の 1 行として実行し、順序は `kick` が決定 | `test_collab.py` |
| 業務支援: 指示文、点検、ノウハウの保存 | `jobs.py`。危険なコマンドの形式は `_DANGER`、`_CAUTION`。業務スペースとマニュアルは `desks.py` | `test_jobs.py` |
| チームチャットと AI の返信 | `talk.py`。画面は拡張機能の `talk.ts`、`media/chat.js` | `test_talk.py`、拡張機能の `talk` |
| ノウハウとの会話、会話の自動整理 | `knowhow.py`、`harvest.py` | `test_knowhow.py`、拡張機能の `chat` と `talk` |
| 拡張機能の作業モード、添付、過去のチャット | `agent.ts`、`attach.ts`、`history.ts` | 拡張機能の `chat` |
| 成功と失敗の判定 | `sessions.py` の `judge` | `test_sessions.py` |
| ルールの承認権限 | `team.py` の `can_approve` | `test_team.py` |
| リポジトリの登録、Git サーバーごとの案内と認証 | `repos.py`、`gitauth.py` の `SERVICES`。ターミナルのメニューは `admin.py` の `repo_menu` | `test_repos.py` |
| 内蔵 Git のリポジトリとアカウントの作成、権限の同期 | `forge.py`。定期実行は `scheduler.py` | `test_forge.py` |
| AI の接続: 選べるサービス | `connect.py` の `SERVICES`。サーバーのメニューは `deploy/teamcode.sh` の `ai_menu` | `test_connect.py` |
| AI サービスごとの通信形式 | `providers.py` | `test_team.py` |
| メッセンジャー | `messenger.py` の `KINDS` | `test_messenger.py` |
| 検証項目 | `verifier.py` の `verify` | `test_flow.py` |
| セキュアコーディングのルール | `config/secure.yaml`。Java のデータの流れは `secure.py` | `test_secure.py` |
| 秘密情報の形式 | `mask.py` の `_RULES` | `test_unit.py` |
| API | `gateway.py`。権限の確認 `need(...)`、`repo_for(...)` は必須 | 該当するテスト |
| AI メンバーの権限 | `members.py` の `ALLOWED`。一覧にない API はすべて拒否 | `test_members.py` |
| 接続方式 | `deploy/teamcode.sh` の `access_values`、`gateway.py` の `check_address` | `test_team.py` |
| 画面の言語 | `web.html`、`vscode-extension/` | 拡張機能のテスト |

## 5. 画面の文言と翻訳

原文は韓国語です。ソースの韓国語の文言が翻訳表のキーになります。

| 対象 | ソースでの書き方 | 翻訳表 |
| --- | --- | --- |
| サーバー、CLI、メッセンジャー | `tr("문구")`、`say(f"문구 {値}")`。`HTTPException` の韓国語の文言は自動で翻訳されます | `teamcode/translations/{en,ja}.json` |
| Web 画面 | `` T("문구") ``、`` T`문구 ${値}` `` | `teamcode/translations/web.{en,ja}.json`。使い方の画面は `help.{ko,en,ja}.html` |
| VS Code 拡張機能 | `` T("문구") ``、`` T`문구 ${値}` `` | `vscode-extension/i18n/{en,ja}.json` |
| VS Code のメニューと設定の説明 | `vscode-extension/manifest.mjs` | 同じファイルと `package.nls*.json` |
| インストールと管理のスクリプト | `say "한국어" "English" "日本語"` | なし |

- 値の位置は翻訳表に `{0}`、`{1}` と書きます。順序は変えられます
- 翻訳がない文言は韓国語で表示され、`tests/test_i18n.py` または拡張機能の単体テストが失敗します
- AI への指示文と、DB に保存する状態や項目の名前は韓国語のままです。表示するときに翻訳します
- 別の言語でのテスト: `TEAMCODE_TEST_LANG=en node test/run.mjs <VS Code> lang`

## 6. バージョンの公開

1. 次のファイルを同じ番号に変更します: `VERSION`、`pyproject.toml`、`teamcode/__init__.py`、`deploy/sandbox/tools-pom.xml`、`vscode-extension/` の `package.json`、`package-lock.json`、`opencode-plugin/package.json`
2. `CHANGELOG.md` と 3 言語のドキュメントを更新します
3. すべてのテストを実行し、`v<バージョン>` タグをプッシュします。GitHub Actions が拡張機能とソースのアーカイブをリリースの下書きに添付します

- 小さな修正版には 0.2.1.1 のような 4 桁の番号も使えます。VS Code 拡張機能は 3 桁のみのため、`vscode-extension/` の番号は拡張機能を変更したときだけ変えてください

外部のコンポーネントを追加または変更した場合は、`THIRD-PARTY-NOTICES.md` も更新してください。
