# Changelog

[English](#english) | [日本語](#日本語) | [한국어](#한국어)

## English

### 0.3.1.0 (2027-01-02)

- Added: Work support. The AI team helps with system maintenance and office work such as incidents, routine checks, changes and documents. One AI writes the steps from your know-how and manuals, the program and the other AIs look for mistakes, and people carry out the steps. The AIs never connect to your systems
- When a job is closed, the cause, what worked and what did not are saved as know-how. They are used in similar jobs, in the know-how search of VS Code, in draft procedures and, if you allow it, in training data
- Added: work spaces for teams without source code, with manuals and import of an existing incident or work log (CSV)
- Exported know-how files and training data are now ignored by Git in this repository
- Fixed: in VS Code, changes to files with Korean, Japanese or other non-ASCII names could be counted as not kept, because the diff wrote the names as codes (extension 0.2.4)
- Not yet tested with a real model: the quality of work support answers. Review each answer before you act on it

### 0.3.0.8 (2026-12-30)

- Added: `teamcode.sh update` updates a PC with one command. It checks the latest release, downloads it, backs up, switches, and goes back to the previous version and database if anything fails. `--check` only checks. It connects to the internet only when you run it
- Improved: running `scripts/pc-setup.sh` from a newer source now backs up first and restores automatically in the same way. It refuses a source older than the installed version
- Fixed: `upgrade` could not back up while TeamCode was stopped, continued when part of the backup could not be copied, and left the server stopped when interrupted

### 0.3.0.7 (2026-12-28)

- Fixed: when work passed its tests but was rejected in review, the AI summary could say it succeeded. The result now always follows the record, and summaries written the wrong way round by earlier versions are corrected at night
- Improved: AIs now see the reviewer's own words before the AI summary, including what to do instead

### 0.3.0.6 (2026-12-28)

- Improved: know-how closest in meaning now comes first. Before, long task records that shared many words with the request pushed out short incident records. The order is unchanged when semantic search is off

### 0.3.0.5 (2026-12-28)

- Added: administrators can delete people and AI teammates. Access is blocked right away, while task records, conversations and know-how are kept and shown under `name #number`. The same name can be added again
- When you delete a person who is responsible for AI teammates, hand the AI teammates over to someone else or delete them together. You cannot delete your own account or the last administrator
- Commands: `user-del <name>`, `ai-set <name> delete`

### 0.3.0.4 (2026-12-27)

- Fixed: an instruction to the lead AI could be taken for a question and left out of the work. Every message now reaches the work, and the AI's classification only decides what is recorded in know-how
- Fixed: questions were recorded in know-how when the model left out the classification
- AI answers now use the list of files that are actually saved, so an AI does not claim files it has not written

### 0.3.0.3 (2026-12-27)

- Fixed: messages to everyone or to one part got no visible answer. Each AI that receives a message now answers in the conversation right away, even while it is working or after its part is finished
- Fixed: greetings and questions were passed on as work instructions and recorded in know-how. Only instructions are kept now
- Fixed: the lead AI could say that unfinished work was finished. Answers now use the real progress. The conversation cannot approve, deploy or widen a part's scope
- Fixed: when you paused a collaboration, reassigned a part or reached the time limit, the running model request continued. It is now cancelled
- The default recipient of a message is now the lead AI

### 0.3.0.2 (2026-12-27)

- Fixed: a plan could split work without a shared interface, so a part that needed another part's class could never build. The lead AI is now asked to check this before the plan is accepted

### 0.3.0.1 (2026-12-27)

- Fixed: the full record of a collaboration kept only the original goal. Instructions you gave along the way are now recorded too
- Clearer instructions for the AIs: test doubles must follow the shared contract exactly, and conflicts between the goal and the contract must be reported. Boundary values are checked in the plan and in the integration tests

### 0.3.0 (2026-12-27)

- New: collaboration. Several AIs build one goal in parts and the parts are merged. See `New collaboration` and `Collaboration` in the web interface
- A lead AI proposes the plan and you approve it. You can edit the assignee, work and files of each part
- Each AI can save only its own files. The lead AI first writes the interfaces that parts share
- All parts are merged and tested together. A failure goes back to the AI whose part caused it
- You can give instructions, pause, change assignees, and limit usage and time
- Know-how is collected once at the end. You choose what to save when you approve the result
- The server AI and AI teammates that run on the server can take part. VS Code and external AI program teammates will follow in the next version
- `New task` moved to the top of the `Tasks` list, and to `New collaboration` → `Give it to one AI`
- The database gets three new tables, added automatically. The VS Code extension (0.2.3) is unchanged

### 0.2.1.6 (2026-12-27)

- A task no longer fails with `InvalidTextRepresentation: invalid input syntax for type json` when the AI writes code that contains `\u0000`
- Tasks work in a repository without a `pom.xml`. The files for JUnit 5.14.1 and 4.13.2 are included in the verification image, and the AI starts from that setup
- If the AI uses Maven files that are not on the server, it is told what it can use. If the task still stops, the message says how to fix it
- When a changed `pom.xml` is pushed to the base branch, dependencies are collected again automatically. New tasks for that repository wait until this finishes. To turn it off: `auto_deps: false` under `sandbox:` in `config/site.yaml`
- A medium-level security warning from static analysis is shown for review and no longer fails the verification
- The verification images change, so build them again (`scripts/pc-setup.sh` does this). No database change. The VS Code extension (0.2.3) is unchanged

### 0.2.1.5 (2026-12-27)

- The installer checks for Git on the PC and offers to install it. On Windows it checks the Git in WSL and the Git on Windows separately. Options: `--install-git`, `teamcode.sh git install`
- `Repositories` → `New repository` creates a repository on the built-in Git server with only a name, and registers it
- You can register a folder that only has source code. It is copied to the built-in Git server. The original does not change, and secret files are left out
- If you choose the built-in Git server during installation, the installer continues until your first repository exists. `teamcode.sh repo` installs the server when it is needed
- Repository pages show the `git clone` address. Administrators can create Git accounts for members there, and members get access to repositories created by TeamCode automatically
- You choose the AI, or connect a new one with its address and key, on the page where you register an AI teammate. Each teammate can use a different service or local AI server
- The three README files now have the same content
- The database gets one new column. The VS Code extension (0.2.3) is unchanged

### 0.2.1.4 (2026-12-27)

- The know-how list in the web interface also finds entries with a similar meaning when semantic search is on. Before, it only matched the same words
- Searching from "To check" in the know-how list now searches all entries
- The commit message filled in after applying a task no longer cuts the title in the middle of a word. A long instruction goes into the body
- `pc-setup.sh --embed` shows one progress bar. Before, a second bar at 100% appeared first
- A first installation no longer suggests `search-eval`
- The VS Code extension is 0.2.3. No database change

### 0.2.1.3 (2026-12-27)

- You can add people, create projects, choose their team and set areas with owners in the web interface. Before, this needed commands on the server
- Home shows a short getting-started list for administrators until AI, repository, members and project are ready
- When you assign a team chat message to an AI teammate, its progress and result now appear in the chat, with buttons to see the result, approve it and apply it to your folder
- The sign-in page and the guides use a fixed download address for the VS Code extension: `/downloads/team-code.vsix`
- The extension fills in the server address when TeamCode runs on the same PC, and has an icon
- Server-run AI teammates no longer save an edit that breaks the syntax of a Java file. They see where it breaks and try again
- The GitHub token guide now describes fine-grained tokens and the permission they need
- The installer stops with an explanation if the source folder and the install folder are the same. The guides now clone into `teamcode-src`
- `samples/stock-demo` is a small Java project for practice
- The database gets one new column and a trigger. The VS Code extension is 0.2.2

### 0.2.1.2 (2026-12-26)

- You can register repositories in the web interface: GitHub, GitLab, Bitbucket, any other Git over HTTPS or SSH, the built-in Git server, and folders on the server
- Sign-in with a token or password, a new or existing SSH key, an in-house certificate and a proxy. Secrets are stored encrypted and never shown again
- `New task` shows an `Add repository` button when there is no repository, and lets you choose among the registered ones
- The new `Repositories` menu shows the state of each repository, and lets you change, update and remove it. Know-how is kept after removal
- The installer asks where your source code is: install a Git server, connect to a Git you already use, or use a folder. Options: `--git`, `teamcode.sh git`, `teamcode.sh repo`
- The database gets one new table and new columns. The VS Code extension (0.2.1) is unchanged

### 0.2.1.1 (2026-12-26)

- You can uninstall TeamCode: `scripts/pc-setup.sh --uninstall` on a PC, `teamcode.sh uninstall` on a server. Know-how and settings are kept
- `--all` removes know-how and settings too, after you type `delete`. `--backup <folder>` saves a backup first
- Other programs' Docker containers, volumes and images are not touched
- The database and the VS Code extension (0.2.1) are unchanged

### 0.2.1 (2026-12-26)

- Choosing a model in the terminal now shows the whole list, 20 at a time. Before, only the first 30 were shown
- When installation finishes, it shows the address and port of the web interface and how to see the administrator key. To see them again: `teamcode.sh web`
- The sign-in page and other guidance show the real install folder, for example `~/teamcode/teamcode.sh key`, with a copy button
- The web interface has a new design: a side menu, a home screen, cards, status labels and dark mode. No fonts or icons are loaded from outside
- The manuals and README list the minimum requirements for Linux, Windows and Mac
- The database is unchanged

### 0.2.0 (2026-12-26)

- You can choose a separate know-how AI. It extracts and summarizes know-how and answers know-how questions, while the main AI and AI teammates write and analyze code
- If you do not choose one, the main AI does both jobs, as before
- Choose it in the web interface (`AI connections`), in VS Code (`/ai`) or with `teamcode.sh ai use knowhow <connection> <model>`
- If the know-how AI is an external service that may not receive a project, TeamCode lists the cases it found instead of switching to another AI
- The manuals now describe two roles: the know-how AI and the development AI
- `knowhow` can no longer be used as a member name
- Upgrading adds a database column. Back up first as usual

### 0.1.9 (2026-12-26)

- The VS Code extension, web interface, commands, messenger replies and installers are available in Korean, English and Japanese. AI answers use the same language
- VS Code: setting `teamcode.language`. The default follows the display language of VS Code
- Web interface: language list at the end of the menu
- Server: `teamcode.sh lang ko|en|ja` sets the default language. New installations ask for it, and `--lang` sets it directly
- Messenger commands work in all three languages, for example `status` or `状態`
- Know-how search now recognizes Japanese words, and member names can use Japanese characters
- The defect and incident CSV accepts column names in all three languages
- The Windows and Mac start tools show messages in the server's language
- The Windows start tool now reports a model port already used by Docker or WSL
- English and Japanese manuals now use the labels shown on screen
- Servers upgraded from 0.1.8 or earlier start in Korean. Run `teamcode.sh lang` to change this. The database is unchanged

### 0.1.8 (2026-12-26)

- VS Code: one chat window for the connected AI, the team's know-how, and people and AI teammates. Choose the tab `AI`, `노하우` (Know-how) or `팀` (Team)
- VS Code: you can ask the know-how directly. The answer lists the cases it is based on, and works in personal folders too
- Key points in chats (decisions, causes and fixes, things to avoid) are saved as know-how automatically. Direct messages are not collected. To turn it off, set `chat_notes.enabled` to `false`
- VS Code: `/connect` connects a new AI service and `/models` chooses the model. A newly connected AI can be added to the model list without changing the main AI
- Installation manual: the steps for external AI (`external on`, then allowing projects) are now at the start of the AI section
- These features need both the server and the extension 0.1.8
- Upgrading adds database columns and a table. Back up first as usual

### 0.1.7 (2026-12-26)

- VS Code: added team chat. People and AI teammates of a registered repository can talk in one shared room or one to one, share code locations and AI answers, and turn a message into know-how or a task
- VS Code: added three work modes: ask before edits, apply edits automatically, and plan only. Commands and configuration files always need approval
- VS Code: attach files and folders with `@`, use commands with `/`, and add your own commands in `.teamcode/commands`
- VS Code: added past chats, going back to an earlier instruction, instructions that wait while the AI works, a to-do list, questions with choices, context usage and chat summary
- In the chat, the AI can message a teammate or assign a task after you approve it
- AI teammates in external AI programs can read and answer messages with the MCP tools `team_messages` and `send_message`
- Older extensions keep working, but the new features need extension 0.1.7
- Upgrading adds database tables. Back up first as usual

### 0.1.6 (2026-12-26)

- Added a menu to choose the AI on the server: `teamcode.sh ai`. It offers the default model server, other local AI (Ollama, LM Studio, vLLM, llama.cpp), cloud AI (Claude, OpenAI, Gemini), OpenRouter and any OpenAI-compatible API. The PC installer shows it at the end
- Added AI connection screens to the web interface and VS Code, and `teamcode ai` and `teamcode login` to the command line. You can register a service, choose a model from its list, test it, and assign it to the main AI or an AI teammate
- API keys entered in these screens are encrypted on the server. Nothing is sent outside until the server administrator runs `teamcode.sh external on` and you allow a project
- The web interface, VS Code and `teamcode.sh status` now say when the main AI is not connected and how to connect it
- The Windows and Mac start tools no longer start the default model server when nobody uses it
- Fixed: changing the main model retired the previous model even if an AI teammate still used it
- Fixed: VS Code did not show the "connect to a server" notice when the chat was opened for the first time
- New section on connecting an AI in the installation manual
- After upgrading, run `teamcode.sh up` once

### 0.1.5 (2026-12-26)

- Fixed: when two tasks on the same repository started at the same time, one of them failed
- `teamcode.sh backup` now includes the administrator key file
- Documented what to do when an image download hangs on a Mac

### 0.1.4 (2026-12-26)

- Windows: the web interface now opens even if the API key cannot be copied, for example while the screen is locked
- Windows: starting now stops with a clear message if another program uses the model server port, and the start and stop tools return an error code when they fail

### 0.1.3 (2026-12-26)

- Added Secure Coding advice: the same 35 rules check code written by people in VS Code and code written by AI, without the internet or a model
- AI teammates and the chat receive advice right after each edit. A new high-level weakness from AI fails verification
- VS Code shows weaknesses while you type, with an AI fix, details, exceptions with a reason, and a folder check
- Find Security Bugs now runs in verification. Rebuild the `teamcode-sandbox` image

### 0.1.2 (2026-12-26)

Security release. Upgrade from 0.1.1 is recommended.

- Fixed: code running in the sandbox could make the worker run a command, by leaving a nested Git folder in the working copy
- Fixed: a crafted diff could hide the removal of tests from the integrity check
- Fixed: a search pattern, a special file or very large output from an AI task could stop the worker
- Chat requests are validated. Attachments given as an address and options meant only for the model server are refused or ignored
- Tool definitions sent to external AI services are also masked and checked for blocked phrases
- The web page runs only its own script. API responses are not cached, and the API schema is no longer public
- Failed sign-ins are logged. Login attempts to VS Code in the browser are limited
- Dependency collection runs with the same limits as the sandbox, and more containers run with fewer privileges
- VS Code extension: warns before using an unencrypted connection, refuses commands with invisible characters, never runs `git.exe` or `powershell.exe` from the opened folder, and a folder can no longer clear your list of blocked files
- VS Code in the browser now asks whether you trust a folder
- Python packages are checked against fixed hashes, and GitHub Actions are pinned

### 0.1.1 (2026-12-26)

- Added direct access over HTTPS without a VPN: `setup --access direct`. VPN only remains the default
- Added `teamcode.sh access` to show and change the connection mode, and `teamcode.sh url`
- Limited login attempts on the built-in Git server
- The time zone can be set with `TEAMCODE_TZ`
- The VS Code extension is built automatically when you install from source
- Released under the Apache License 2.0, with documentation in English, Japanese and Korean

### 0.1.0 (2026-12-26)

- AI teammates: on the server, in VS Code, or through MCP

## 日本語

### 0.3.1.0 (2027-01-02)

- 追加: 業務支援。障害、定期点検、変更作業、文書作成など、システムの保守や一般業務を AI チームが支援します。1 つの AI がノウハウとマニュアルを根拠に手順を書き、プログラムとほかの AI が誤りを探し、人が実行します。AI がシステムに接続することはありません
- 業務を完了すると、原因、効いた方法、効かなかった方法をノウハウとして保存します。似た業務、VS Code のノウハウ検索、手順書の下書きに使い、許可した場合は学習データにも使います
- 追加: ソースコードのないチームのための業務スペース。マニュアルの登録と、既存の障害・業務台帳 (CSV) の取り込みができます
- 書き出したノウハウのファイルと学習データを、このリポジトリの Git の対象から外しました
- 修正: VS Code で、日本語や韓国語などの名前のファイルの変更が、差分で名前が記号に変わるため、採用されなかったと数えられることがありました (拡張機能 0.2.4)
- 業務支援の回答の品質は、実際のモデルではまだテストしていません。実行する前に回答を確認してください

### 0.3.0.8 (2026-12-30)

- 追加: `teamcode.sh update` 1 つで PC を更新できます。最新リリースの確認、ダウンロード、バックアップ、切り替えを行い、失敗すると以前のバージョンと DB に戻ります。`--check` は確認だけです。外部に接続するのはこのコマンドを実行したときだけです
- 改善: 新しいソースで `scripts/pc-setup.sh` を実行した場合も、先にバックアップし、失敗すると自動で復旧します。インストール済みより古いソースでは実行を中止します
- 修正: `upgrade` は、停止中はバックアップできず、バックアップの一部をコピーできなくても続行し、中断するとサーバーが停止したままになっていました

### 0.3.0.7 (2026-12-28)

- 修正: テストに合格した後レビューで却下された作業を、AI の要約が「成功」と書くことがありました。要約の結果は必ず記録に合わせ、以前のバージョンで逆に書かれた要約は夜間に訂正します
- 改善: レビュー担当者が書いた却下理由を、代わりに行うことも含めて、AI の要約より先に提供します

### 0.3.0.6 (2026-12-28)

- 改善: 意味が最も近いノウハウを先に表示します。以前は、依頼と同じ単語を多く含む長い作業記録が、短い障害記録を押し出していました。意味検索を使わない場合の順序は変わりません

### 0.3.0.5 (2026-12-28)

- 追加: 管理者が人と AI メンバーを削除できます。接続はすぐに遮断され、作業記録、会話、ノウハウは `名前 #番号` の表示で残ります。同じ名前で再登録できます
- AI メンバーの責任者を削除するときは、AI メンバーを別の人に引き継ぐか、一緒に削除します。自分のアカウントと最後の管理者は削除できません
- コマンド: `user-del <名前>`、`ai-set <名前> delete`

### 0.3.0.4 (2026-12-27)

- 修正: 進行AIへの指示が質問と判定され、作業に渡らないことがありました。すべてのメッセージを作業に渡し、AIの判定はノウハウの記録だけに使います
- 修正: モデルが判定を省略すると、質問がノウハウに記録されていました
- AIは実際に保存されたファイルの一覧をもとに答えます。作成していないファイルを作成したと答えることを防ぎます

### 0.3.0.3 (2026-12-27)

- 修正: 全員または特定のパートに送ったメッセージへの返答が表示されませんでした。受け取ったAIは、作業中でもパートの完了後でも、すぐに会話で返答します
- 修正: 挨拶や質問が作業指示として渡され、ノウハウにも記録されていました。今後は指示だけを残します
- 修正: 進行AIが、終わっていない作業を完了したと答えることがありました。実際の進行状態に基づいて答えます。会話での承認、デプロイ、パートの範囲の拡大はできません
- 修正: 一時停止、担当の変更、時間の上限のあとも、実行中のモデル要求が続いていました。すぐに取り消します
- メッセージの既定の宛先を進行AIに変更

### 0.3.0.2 (2026-12-27)

- 修正: 共通のインターフェースがない計画では、ほかのパートのクラスが必要なパートをビルドできませんでした。計画を受け付ける前に進行 AI に確認させます

### 0.3.0.1 (2026-12-27)

- 修正: 協業の全体の記録に最初の目標だけが残り、途中で変わった人の指示が抜けていました
- AI への指示を補強: テスト用の代役は共通の取り決めの条件と例外を同じように守り、目標と取り決めが合わないときは報告します。計画と統合テストで境界値も確認します

### 0.3.0 (2026-12-27)

- 協業を追加: 1 つの目標を複数の AI が分担して作り、1 つに統合します。Web 画面の `新しい協業` と `協業` から使えます
- 進行 AI が計画を提案し、人が承認します。パートごとの担当、作業内容、変更できる範囲を直接修正できます
- 各 AI は決められたファイルだけを保存できます。共通で使うインターフェースは進行 AI が先に作成します
- 全パートを統合してテストし、失敗すると原因のパートの担当 AI に差し戻します
- 協業中の指示、一時停止、担当の変更、使用量と時間の上限に対応しています
- ノウハウは協業の終了時に 1 回だけ整理し、最終承認の画面で保存する項目を選びます
- 参加できるのはサーバー AI と `サーバー実行` の AI メンバーです。VS Code と外部 AI プログラムのメンバーは次のバージョンで対応予定です
- `新しいタスク` は `タスク` の一覧の上、または `新しい協業` → `1つのAIに任せる` に移動しました
- データベースに表が 3 つ追加されます（自動適用）。VS Code 拡張機能（0.2.3）に変更はありません

### 0.2.1.6 (2026-12-27)

- AI が `\u0000` を含むコードを書くと、タスクが `InvalidTextRepresentation: invalid input syntax for type json` で失敗する問題を修正しました
- `pom.xml` のないリポジトリでもタスクを実行できます。JUnit 5.14.1 と 4.13.2 に必要なファイルを検証用イメージに含め、AI はその構成から始めます
- サーバーにない Maven のファイルを AI が使った場合は、使える構成を AI に知らせます。それでも止まった場合は、解決方法を表示します
- 変更した `pom.xml` が基準ブランチに push されると、依存ライブラリを自動で取得し直します。その間、そのリポジトリの新しいタスクは待機します。無効にするには、`config/site.yaml` の `sandbox:` の下に `auto_deps: false` を追加します
- 静的解析の中程度のセキュリティ警告は確認用の表示とし、検証を失敗にしないようにしました
- 検証用イメージが変わるため、作り直しが必要です（`scripts/pc-setup.sh` が行います）。データベースの変更はありません。VS Code 拡張機能（0.2.3）に変更はありません

### 0.2.1.5 (2026-12-27)

- インストーラーが PC の git を確認し、ない場合はインストールするか質問します。Windows では WSL の git と Windows の git を別々に確認します。オプション: `--install-git`、`teamcode.sh git install`
- `リポジトリ管理` → `新しいリポジトリを作成` で、名前を決めるだけで内蔵 Git サーバーにリポジトリを作成して登録できます
- ソースだけのフォルダーを登録できます。内蔵 Git サーバーにコピーし、元のフォルダーは変わりません。秘密のファイルは除外します
- インストール時に内蔵 Git サーバーを選ぶと、最初のリポジトリの作成まで続けて行います。`teamcode.sh repo` は、必要なときに内蔵 Git サーバーをインストールします
- リポジトリの画面に `git clone` のアドレスを表示します。管理者はそこでメンバーの Git アカウントを作成でき、TeamCode で作成したリポジトリの権限は自動で適用されます
- AI メンバーの登録画面で、使用する AI を選んだり、アドレスとキーを入力して新しい AI に接続したりできます。メンバーごとに別のサービスやローカル AI サーバーを使えます
- 3 つの言語の README の内容をそろえました
- データベースに列が 1 つ追加されます。VS Code 拡張機能（0.2.3）に変更はありません

### 0.2.1.4 (2026-12-27)

- 意味検索が有効な場合、Web 画面のノウハウ一覧でも意味の近い事例を表示します。これまでは同じ単語を含む事例だけでした
- ノウハウ一覧の「要確認」で検索すると、すべての事例から検索します
- 作業の適用後に自動入力されるコミットタイトルが単語の途中で切れないようにしました。長い指示は本文に記録します
- `pc-setup.sh --embed` の進行バーを 1 本にしました。これまでは 100% のバーが先に表示されていました
- 初回インストールで不要な `search-eval` の案内を表示しません
- VS Code 拡張機能は 0.2.3 です。データベースの変更はありません

### 0.2.1.3 (2026-12-27)

- 人のメンバーの登録、プロジェクトの作成、チームと担当範囲の指定が Web 画面でできます。これまではサーバーでのコマンドが必要でした
- AI、リポジトリ、メンバー、プロジェクトの準備が終わるまで、管理者のホームに開始手順を表示します
- チームチャットのメッセージを AI メンバーに依頼すると、進行状況と結果がチャットに表示されます。結果の確認、承認、自分のフォルダーへの適用もチャットからできます
- VS Code 拡張機能のダウンロード先を `/downloads/team-code.vsix` に統一しました
- 同じ PC で TeamCode が動いている場合、拡張機能がサーバーのアドレスを自動で入力します。アイコンも追加しました
- サーバーで動く AI は、Java ファイルの構文を壊す修正を保存しません。壊れる位置を確認してやり直します
- GitHub トークンの案内を、fine-grained トークンと必要な権限の説明に変更しました
- ソースフォルダーとインストール先が同じ場合、インストーラーが理由を表示して停止します。案内のクローン先は `teamcode-src` に変更しました
- 練習用の小さな Java プロジェクト `samples/stock-demo` を追加しました
- データベースに列 1 つとトリガーを追加します。VS Code 拡張機能は 0.2.2 です

### 0.2.1.2 (2026-12-26)

- Web 画面でリポジトリを登録できます。GitHub、GitLab、Bitbucket、その他の Git（HTTPS、SSH）、内蔵 Git サーバー、サーバーのフォルダーに対応します
- トークンまたはパスワード、新規または既存の SSH 鍵、社内の証明書、プロキシを使えます。秘密の値は暗号化して保管し、再表示しません
- リポジトリがない場合、`新しいタスク` に登録ボタンを表示します。複数登録した場合は選択できます
- 新しい `リポジトリ管理` メニューで、状態の確認、変更、更新、登録解除ができます。解除してもノウハウは残ります
- インストール時に、Git サーバーをインストールするか、既存の Git に接続するか、フォルダーを使うかを質問します。オプション: `--git`、`teamcode.sh git`、`teamcode.sh repo`
- データベースにテーブル 1 つと列を追加しました。VS Code 拡張機能（0.2.1）は変更ありません

### 0.2.1.1 (2026-12-26)

- アンインストール機能を追加しました。PC では `scripts/pc-setup.sh --uninstall`、サーバーでは `teamcode.sh uninstall` を実行します。ノウハウと設定は残ります
- `--all` を付けると、`delete` の入力後にノウハウと設定も削除します。`--backup <フォルダー>` で先にバックアップを保存できます
- 他のプログラムの Docker コンテナー、ボリューム、イメージは削除しません
- データベースと VS Code 拡張機能（0.2.1）の変更はありません

### 0.2.1 (2026-12-26)

- ターミナルでのモデル選択で、すべてのモデルを 20 件ずつ表示するようになりました。以前は最初の 30 件だけでした
- インストールの完了時に、Web 画面のアドレスとポート、管理者キーの確認方法を表示します。もう一度表示するには `teamcode.sh web` を実行します
- ログイン画面などの案内に、`~/teamcode/teamcode.sh key` のように実際のインストール先を表示し、コピーボタンを付けました
- Web 画面のデザインを変更しました: サイドメニュー、ホーム画面、カード、状態のラベル、ダークモード。フォントやアイコンを外部から読み込みません
- マニュアルと README に、Linux、Windows、Mac の最小環境を記載しました
- データベースの変更はありません

### 0.2.0 (2026-12-26)

- ノウハウ AI を別に指定できます。ノウハウの抽出、要約、質問への回答を担当し、コードの作成と分析はメイン AI と AI メンバーが担当します
- 指定しない場合は、これまでどおりメイン AI が兼任します
- 指定する場所: Web の `AI接続`、VS Code の `/ai`、`teamcode.sh ai use knowhow <接続> <モデル>`
- ノウハウ AI が外部サービスで、プロジェクトの送信が許可されていない場合は、別の AI に切り替えず、見つかった事例だけを表示します
- マニュアルの説明を、ノウハウ AI と開発 AI の 2 つの役割に分けました
- `knowhow` はメンバー名に使えなくなりました
- アップグレードすると DB に列が追加されます。通常どおり事前にバックアップしてください

### 0.1.9 (2026-12-26)

- VS Code 拡張機能、Web 画面、コマンド、メッセンジャーの返信、インストーラーが韓国語、英語、日本語に対応しました。AI の回答も同じ言語になります
- VS Code: 設定 `teamcode.language` を追加しました。既定では VS Code の表示言語に従います
- Web 画面: メニューの最後に言語の一覧を追加しました
- サーバー: `teamcode.sh lang ko|en|ja` で既定の言語を変更します。新規インストールでは言語を選べます。`--lang` で直接指定することもできます
- メッセンジャーのコマンドを 3 つの言語で使えます（例: `status`、`状態`）
- ノウハウの検索が日本語の単語に対応しました。メンバー名に日本語の文字を使えます
- 不具合・障害台帳の CSV で 3 つの言語の列名を使えます
- Windows と Mac の起動ツールがサーバーの言語で表示されます
- Windows の開始ツールが、Docker や WSL で使用中のモデルのポートを案内します
- 英語と日本語のマニュアルの表示名を、実際の画面に合わせました
- 0.1.8 以前からアップグレードしたサーバーは韓国語で起動します。変更するには `teamcode.sh lang` を実行してください。データベースの変更はありません

### 0.1.8 (2026-12-26)

- VS Code: 接続した AI、チームのノウハウ、人と AI メンバーと、1 つのチャット画面で話せるようにしました。タブ `AI`、`노하우`（ノウハウ）、`팀`（チーム）から選びます
- VS Code: ノウハウに直接質問できます。回答には根拠の事例を表示し、個人のフォルダーでも使えます
- 会話の重要な内容（決定、原因と解決方法、注意点）を自動でノウハウに保存します。1 対 1 のメッセージは対象外です。止めるには `chat_notes.enabled` を `false` にします
- VS Code: `/connect` で新しい AI サービスを接続し、`/models` でモデルを選べます。メイン AI を変えずに、接続した AI をモデルの一覧に追加できます
- インストールマニュアル: 外部 AI の手順（`external on` の実行とプロジェクトの許可）を AI の章の先頭に移しました
- 新しい機能には、サーバーと拡張機能の両方で 0.1.8 が必要です
- アップグレードでデータベースの列と表が増えます。いつもどおり先にバックアップしてください

### 0.1.7 (2026-12-26)

- VS Code: チームチャットを追加しました。登録したリポジトリの人と AI メンバーが、全体または 1 対 1 で話せます。コードの位置や AI の回答を共有し、メッセージをノウハウや作業にできます
- VS Code: 作業モードを 3 つ追加しました（修正前に確認、修正を自動で反映、計画のみ）。コマンドと設定ファイルは常に確認します
- VS Code: `@` でファイルとフォルダーを添付し、`/` でコマンドを使えます。`.teamcode/commands` に独自のコマンドを追加できます
- VS Code: 過去のチャット、以前の指示への巻き戻し、作業中の指示の待機、作業一覧、選択肢付きの質問、コンテキストの使用量、チャットの要約を追加しました
- チャットの AI が、確認を得たうえでメンバーにメッセージを送ったり、作業を依頼したりできます
- 外部の AI プログラムの AI メンバーは、MCP ツール `team_messages` と `send_message` でメッセージを読んで返信できます
- 以前の拡張機能も引き続き使えますが、新しい機能には拡張機能 0.1.7 が必要です
- アップグレードでデータベースの表が増えます。いつもどおり先にバックアップしてください

### 0.1.6（2026-12-26）

- サーバーで使う AI を選ぶメニュー `teamcode.sh ai` を追加しました。既定のモデルサーバー、別のローカル AI（Ollama、LM Studio、vLLM、llama.cpp）、クラウド AI（Claude、OpenAI、Gemini）、OpenRouter、OpenAI 互換 API から選べます。PC へのインストールでは最後に表示されます
- Web 画面と VS Code に AI 接続の画面を、コマンドラインに `teamcode ai` と `teamcode login` を追加しました。サービスの登録、一覧からのモデルの選択、テスト、メイン AI または AI メンバーへの指定ができます
- 画面で入力した API キーは、サーバーで暗号化して保存します。サーバー管理者が `teamcode.sh external on` を実行し、プロジェクトを許可するまで、外部には何も送信しません
- メイン AI が接続されていない場合、Web 画面、VS Code、`teamcode.sh status` に状態と接続方法を表示します
- Windows と Mac の起動ツールは、既定のモデルサーバーを誰も使わない場合は起動しません
- 修正: メインのモデルを変更すると、AI メンバーが使っている以前のモデルまで廃止される問題
- 修正: VS Code でチャットを初めて開いたときに、サーバー接続の案内が表示されない問題
- インストールマニュアルに AI の接続の章を追加しました
- アップグレード後に `teamcode.sh up` を 1 回実行してください

### 0.1.5（2026-12-26）

- 修正: 同じリポジトリの作業が 2 件同時に始まると、1 件が失敗する問題
- `teamcode.sh backup` に管理者キーのファイルが含まれるようになりました
- Mac でイメージのダウンロードが進まない場合の対処を文書に追加しました

### 0.1.4（2026-12-26）

- Windows: 画面ロック中などで API キーをコピーできない場合でも、Web 画面が開くようになりました
- Windows: モデルサーバーのポートを別のプログラムが使っている場合、原因を表示して停止します。起動・終了ツールは失敗時にエラーコードを返します

### 0.1.3（2026-12-26）

- セキュアコーディングの助言を追加しました。人が VS Code で書くコードと AI が書くコードを、同じ 35 個のルールで確認します。インターネットもモデルも不要です
- AI メンバーとチャットには、修正のたびに助言を伝えます。AI が新しく作った「高」レベルの弱点は検証で失敗になります
- VS Code では入力中に弱点を表示し、AI による修正、詳細、理由付きの例外、フォルダーの点検を使えます
- 検証で Find Security Bugs を実行します。`teamcode-sandbox` イメージを作り直してください

### 0.1.2（2026-12-26）

セキュリティ修正版です。0.1.1 からの更新を推奨します。

- 修正: サンドボックス内のコードが作業フォルダーに Git フォルダーを残すことで、worker にコマンドを実行させられる問題
- 修正: 細工した差分により、テストの削除を整合性チェックから隠せる問題
- 修正: AI タスクの検索パターン、特殊ファイル、巨大な出力によって worker が停止する問題
- チャット要求の形式を検証します。アドレスで指定した添付は拒否し、モデルサーバー専用の項目は無視します
- 外部 AI サービスに送るツール定義も、マスキングと禁止語句の確認の対象にしました
- Web 画面は自身のスクリプトだけを実行します。API の応答はキャッシュされず、API 仕様は公開されません
- 認証の失敗を記録します。ブラウザー版 VS Code のログイン試行回数を制限します
- 依存関係の収集にもサンドボックスと同じ制限を適用し、より多くのコンテナーの権限を減らしました
- VS Code 拡張機能: 暗号化されていない接続の前に警告し、見えない文字を含むコマンドを拒否し、開いたフォルダー内の `git.exe` と `powershell.exe` を実行しません。フォルダーの設定でブロック対象ファイルの一覧を消すこともできません
- ブラウザー版 VS Code で、フォルダーを信頼するかどうかを確認するようになりました
- Python パッケージを固定ハッシュで検証し、GitHub Actions のバージョンを固定しました

### 0.1.1（2026-12-26）

- VPN なしの HTTPS による直接接続を追加しました: `setup --access direct`。既定は引き続き VPN 専用です
- 接続方式を確認・変更する `teamcode.sh access` と、`teamcode.sh url` を追加しました
- 内蔵 Git サーバーのログイン試行回数を制限しました
- `TEAMCODE_TZ` でタイムゾーンを設定できるようになりました
- ソースからインストールするときに、VS Code 拡張機能を自動で作成します
- Apache License 2.0 で公開し、ドキュメントを英語、日本語、韓国語で提供します

### 0.1.0（2026-12-26）

- AI メンバー: サーバー、VS Code、MCP 経由

## 한국어

### 0.3.1.0 (2027-01-02)

- 추가: 업무 지원. 장애, 정기 점검, 변경 작업, 문서 작성 같은 전산시스템 유지보수와 일반업무를 AI 팀이 지원. 한 AI가 노하우와 매뉴얼을 근거로 할 일을 쓰고, 프로그램과 다른 AI가 틀린 곳을 찾고, 사람이 실행. AI는 시스템에 접속하지 않음
- 업무를 마감하면 원인, 통한 방법, 통하지 않은 방법을 노하우로 저장. 비슷한 업무, VS Code의 노하우 검색, 절차서 초안에 사용하고, 허용한 경우 학습 데이터에도 사용
- 추가: 소스 코드가 없는 팀을 위한 업무 공간. 매뉴얼 등록, 기존 장애·업무 대장(CSV) 등록 가능
- 내보낸 노하우 파일과 학습 데이터를 이 저장소의 Git 대상에서 제외
- 수정: VS Code에서 한글, 일본어 등의 이름을 가진 파일의 변경이, 변경 내역에서 이름이 기호로 바뀌어 채택되지 않은 것으로 집계될 수 있던 문제 (확장 0.2.4)
- 업무 지원 답의 품질은 실제 모델로 아직 시험하지 않음. 실행하기 전에 답을 직접 확인

### 0.3.0.8 (2026-12-30)

- 추가: `teamcode.sh update` 명령 하나로 PC 업데이트. 최신 릴리스 확인, 내려받기, 백업, 교체를 하고 실패하면 이전 버전과 DB로 복구. `--check`는 확인만. 이 명령을 실행할 때만 외부에 접속
- 개선: 새 소스에서 `scripts/pc-setup.sh`를 실행할 때도 먼저 백업하고, 실패하면 자동 복구. 설치된 버전보다 낮은 소스는 실행 중단
- 수정: `upgrade`가 꺼진 상태에서는 백업하지 못하고, 백업 일부를 복사하지 못해도 계속 진행하고, 중간에 끊으면 서버가 멈춘 채로 남던 문제

### 0.3.0.7 (2026-12-28)

- 수정: 시험은 통과했지만 검토에서 반려된 작업을 AI 요약이 "성공"으로 쓰는 경우가 있었음. 요약의 결과를 항상 기록에 맞추고, 이전 버전에서 거꾸로 쓴 요약은 야간에 정정
- 개선: 검토자가 직접 쓴 반려 이유를 대신 할 일까지 포함해 AI 요약보다 먼저 제공

### 0.3.0.6 (2026-12-28)

- 개선: 뜻이 가장 가까운 노하우를 먼저 제공. 이전에는 요청과 같은 단어가 많은 긴 작업 기록이 짧은 장애 기록을 밀어냄. 의미 검색을 끈 경우 순서는 그대로

### 0.3.0.5 (2026-12-28)

- 추가: 관리자가 사람과 AI 팀원 삭제 가능. 접속은 바로 차단하고 작업 기록, 대화, 노하우는 `이름 #번호`로 유지. 같은 이름으로 다시 등록 가능
- 책임지는 AI 팀원이 있는 사람을 삭제할 때는 AI 팀원을 다른 사람에게 넘기거나 함께 삭제. 본인 계정과 마지막 관리자는 삭제 불가
- 명령: `user-del <이름>`, `ai-set <이름> delete`

### 0.3.0.4 (2026-12-27)

- 수정: 진행 AI에게 보낸 지시가 질문으로 분류되면 작업에서 빠지던 문제. 모든 글을 작업에 전달하고, AI의 분류는 노하우 기록에만 사용
- 수정: 모델이 분류를 빠뜨리면 질문이 노하우에 기록되던 문제
- AI가 실제로 저장된 파일 목록을 보고 답함. 만들지 않은 파일을 만들었다고 답하는 것을 방지

### 0.3.0.3 (2026-12-27)

- 수정: 모두 또는 특정 부분에 보낸 글의 답이 화면에 나오지 않던 문제. 글을 받은 AI가 작업 중이거나 부분을 끝낸 뒤에도 대화에서 바로 답함
- 수정: 인사와 질문이 작업 지시로 전달되고 노하우에도 기록되던 문제. 이제 지시만 남김
- 수정: 진행 AI가 끝나지 않은 일을 끝났다고 답하던 문제. 실제 진행 상태로 답함. 대화로는 승인, 배포, 부분의 범위 확대 불가
- 수정: 일시 중지, 담당 변경, 시간 한도 뒤에도 실행 중이던 모델 요청이 계속되던 문제. 바로 취소함
- 글을 받는 쪽의 기본값을 진행 AI로 변경

### 0.3.0.2 (2026-12-27)

- 수정: 함께 쓰는 인터페이스가 빠진 계획이 그대로 통과되어, 다른 부분의 클래스가 필요한 부분이 빌드되지 못하던 문제. 계획을 받기 전에 진행 AI가 다시 확인

### 0.3.0.1 (2026-12-27)

- 수정: 협업의 전체 기록 노하우에 처음 목표만 남고, 진행 중에 바뀐 사람의 지시가 빠지던 문제
- AI 지시문 보강: 테스트용 대역도 공통 약속의 조건과 예외를 그대로 지키고, 목표와 공통 약속이 어긋나면 알림. 계획과 통합 시험에서 경계값 확인

### 0.3.0 (2026-12-27)

- 협업 추가: 목표 하나를 여러 AI가 나눠 만들고 하나로 합침. 웹 화면의 `새 협업`, `협업`
- 진행 AI가 계획을 제안하고 사람이 승인. 부분별 담당, 할 일, 고칠 수 있는 범위를 직접 수정 가능
- AI마다 정해진 파일만 저장 가능. 함께 쓰는 인터페이스는 진행 AI가 먼저 작성
- 모든 부분을 합쳐 전체 시험하고, 실패하면 원인이 된 부분의 담당 AI에게 되돌림
- 협업 중 지시, 잠시 멈춤, 담당 변경, 사용량과 시간 한도 지원
- 노하우는 협업이 끝날 때 한 번 정리하고, 최종 승인 화면에서 저장할 항목 선택
- 참여 가능한 AI: 서버 AI, `서버 실행` AI 팀원. VS Code와 외부 AI 프로그램 팀원은 다음 버전
- `새 작업` 위치 변경: `작업` 목록 위, 또는 `새 협업` → `AI 하나에게 맡기기`
- DB에 표 3개 추가(자동 적용). VS Code 확장(0.2.3)은 그대로

### 0.2.1.6 (2026-12-27)

- AI가 `\u0000`이 들어간 코드를 쓰면 작업이 `InvalidTextRepresentation: invalid input syntax for type json`으로 실패하던 문제 수정
- `pom.xml`이 없는 저장소에서도 작업 가능. JUnit 5.14.1과 4.13.2에 필요한 부품을 검증 이미지에 포함하고, AI가 그 구성으로 시작
- 서버에 없는 Maven 부품을 AI가 쓰면 사용 가능한 구성을 AI에게 전달. 그래도 중단되면 해결 방법 표시
- 바뀐 `pom.xml`을 기준 브랜치에 push하면 의존성을 자동으로 다시 수집. 그동안 그 저장소의 새 작업은 대기. 끄기: `config/site.yaml`의 `sandbox:` 아래에 `auto_deps: false`
- 정적 분석의 보통 수준 보안 경고는 확인할 내용으로 표시하고, 검증을 실패로 처리하지 않음
- 검증 이미지가 바뀌므로 다시 생성 필요(`scripts/pc-setup.sh`가 처리). DB 변경 없음. VS Code 확장(0.2.3)은 변경 없음

### 0.2.1.5 (2026-12-27)

- 설치 도구가 PC의 git을 확인하고, 없으면 설치할지 질문. Windows에서는 WSL의 git과 Windows의 git을 따로 확인. 옵션: `--install-git`, `teamcode.sh git install`
- `저장소 관리` → `새 저장소 만들기`: 이름만 정하면 내장 Git 서버에 저장소를 만들고 바로 등록
- 소스만 있는 폴더 등록 가능. 내장 Git 서버에 복사하며 원본은 그대로 유지, 비밀 파일은 제외
- 설치할 때 내장 Git 서버를 고르면 첫 저장소를 만드는 단계까지 이어서 진행. `teamcode.sh repo`는 필요할 때 내장 Git 서버를 설치
- 저장소 화면에 `git clone` 주소 표시. 관리자가 그 화면에서 팀원의 Git 계정을 만들 수 있고, TeamCode에서 만든 저장소의 권한은 자동 적용
- AI 팀원 등록 화면에서 사용할 AI를 고르거나, 주소와 키를 입력해 새 AI에 연결 가능. 팀원마다 다른 서비스나 로컬 AI 서버 사용 가능
- 세 언어의 README 내용을 같게 정리
- DB 열 1개 추가. VS Code 확장(0.2.3)은 변경 없음

### 0.2.1.4 (2026-12-27)

- 의미 검색을 켠 경우 웹 노하우 목록에서도 뜻이 비슷한 사례 표시. 이전에는 같은 낱말이 있는 사례만 표시
- 노하우 목록의 "확인 필요"에서 검색하면 사례 전체에서 검색
- 작업 적용 뒤 자동 입력되는 커밋 제목이 낱말 중간에서 잘리지 않음. 긴 지시는 본문에 기록
- `pc-setup.sh --embed`의 진행 막대를 하나만 표시. 이전에는 100% 막대가 먼저 표시
- 첫 설치에 필요 없는 `search-eval` 안내 삭제
- VS Code 확장은 0.2.3. DB 변경 없음

### 0.2.1.3 (2026-12-27)

- 웹 화면에서 사람 팀원 등록, 프로젝트 만들기, 팀 구성, 담당 구역 지정 가능. 이전에는 서버에서 명령 실행 필요
- AI, 저장소, 팀원, 프로젝트가 준비될 때까지 관리자 홈에 시작 순서 표시
- 팀 채팅의 글을 AI 팀원에게 맡기면 진행 상태와 결과가 채팅방에 표시. 채팅방에서 바로 결과 보기, 승인, 내 폴더에 적용 가능
- VS Code 확장의 내려받기 주소 고정: `/downloads/team-code.vsix`
- 같은 PC에서 TeamCode가 실행 중이면 확장이 서버 주소를 자동 입력. 확장 아이콘 추가
- 서버에서 일하는 AI가 Java 문법을 깨는 수정을 저장하지 않고, 깨진 위치를 확인한 뒤 다시 수정
- GitHub 토큰 안내를 fine-grained 토큰과 필요한 권한 기준으로 변경
- 소스 폴더와 설치 폴더가 같으면 설치 프로그램이 이유를 알리고 중단. 안내의 내려받기 폴더를 `teamcode-src`로 변경
- 연습용 Java 프로젝트 `samples/stock-demo` 추가
- DB 열 1개와 트리거 추가. VS Code 확장은 0.2.2

### 0.2.1.2 (2026-12-26)

- 웹 화면에서 저장소 등록: GitHub, GitLab, Bitbucket, 그 밖의 모든 Git(HTTPS, SSH), 내장 Git 서버, 서버의 폴더
- 인증: 토큰 또는 비밀번호, 새로 만들거나 가지고 있는 SSH 키, 사내 인증서, 프록시. 비밀 값은 암호화해 보관하고 다시 표시하지 않음
- 저장소가 없으면 `새 작업`에 `저장소 등록` 버튼 표시. 여러 저장소를 등록하면 선택 가능
- `저장소 관리` 메뉴 추가: 상태 확인, 변경, 갱신, 등록 해제. 해제해도 노하우 유지
- 설치할 때 소스 저장소 질문: Git 서버 설치, 외부 Git 연결, 이 장비의 폴더 사용. 옵션: `--git`, `teamcode.sh git`, `teamcode.sh repo`
- 데이터베이스에 표 1개와 항목 추가. VS Code 확장(0.2.1)은 변경 없음

### 0.2.1.1 (2026-12-26)

- 삭제 기능 추가: PC는 `scripts/pc-setup.sh --uninstall`, 서버는 `teamcode.sh uninstall`. 노하우와 설정은 유지
- `--all`: `delete` 입력 후 노하우와 설정까지 모두 삭제. `--backup <폴더>`로 삭제 전 백업
- 다른 프로그램의 Docker 컨테이너, 볼륨, 이미지는 삭제하지 않음
- DB와 VS Code 확장(0.2.1) 변경 없음

### 0.2.1 (2026-12-26)

- 터미널의 모델 선택: 전체 모델을 20개씩 나눠 표시. 이전에는 처음 30개만 표시
- 설치 완료 후 웹 화면 주소, 포트, 관리자 키 확인 방법 표시. 다시 보기: `teamcode.sh web`
- 로그인 화면 등의 안내에 실제 설치 폴더 표시. 예: `~/teamcode/teamcode.sh key`. 복사 버튼 추가
- 웹 화면 디자인 변경: 왼쪽 메뉴, 홈 화면, 카드, 상태 표시, 어두운 화면. 글꼴과 아이콘은 외부에서 불러오지 않음
- 매뉴얼과 README에 Linux, Windows, Mac의 최소 환경 추가
- DB 변경 없음

### 0.2.0 (2026-12-26)

- 노하우 AI를 따로 지정 가능. 노하우 추출, 요약, 노하우 질문에 답변 담당. 코드 작성과 분석은 메인 AI와 AI 팀원 담당
- 지정하지 않으면 이전과 같이 메인 AI가 겸함
- 지정 위치: 웹 `AI 연결`, VS Code `/ai`, `teamcode.sh ai use knowhow <연결> <모델>`
- 노하우 AI가 외부 서비스이고 전송이 허용되지 않은 프로젝트: 다른 AI로 바꾸지 않고 찾은 사례만 표시
- 매뉴얼의 AI 설명을 노하우 AI와 개발 AI 두 역할로 구분
- `knowhow`는 팀원 이름으로 사용 불가
- 업그레이드 시 DB 열 추가. 평소와 같이 백업 먼저

### 0.1.9 (2026-12-26)

- VS Code 확장, 웹 화면, 명령, 메신저 답, 설치 도구에서 한국어·영어·일본어 선택 가능. AI의 답도 같은 언어로 작성
- VS Code: 설정 `teamcode.language` 추가. 기본값은 VS Code의 표시 언어를 따름
- 웹 화면: 메뉴 끝에 언어 목록 추가
- 서버: `teamcode.sh lang ko|en|ja`로 기본 언어 변경. 새 설치에서는 언어를 물어보며 `--lang`으로 지정 가능
- 메신저 명령을 세 언어로 사용 가능 (예: `status`, `状態`)
- 노하우 검색에서 일본어 단어 인식. 팀원 이름에 일본어 글자 사용 가능
- 결함·장애 대장 CSV에서 세 언어의 열 이름 사용 가능
- Windows·Mac 켜기 도구가 서버의 언어로 표시
- Windows 켜기 도구가 Docker나 WSL이 이미 쓰는 모델 포트를 안내
- 영어·일본어 매뉴얼의 메뉴 이름을 실제 화면에 맞춤
- 0.1.8 이하에서 업그레이드한 서버는 한국어로 시작. 변경은 `teamcode.sh lang`. DB 변경 없음

### 0.1.8 (2026-12-26)

- VS Code: 연결된 AI, 팀의 노하우, 사람·AI 팀원과 한 대화창에서 대화. `AI`, `노하우`, `팀` 탭에서 선택
- VS Code: 노하우에 바로 질문. 답에 근거 사례 표시. 개인 폴더에서도 사용 가능
- 대화의 중요한 내용(결정, 원인과 해결 방법, 주의할 점)을 노하우로 자동 저장. 1:1 대화는 제외. 끄려면 `chat_notes.enabled`를 `false`로 설정
- VS Code: `/connect`로 새 AI 서비스 연결, `/models`로 모델 선택. 메인 AI를 바꾸지 않고 연결한 AI를 모델 목록에 추가 가능
- 설치 매뉴얼: 외부 AI 사용 순서(`external on` 실행, 프로젝트 허용)를 AI 연결 장의 맨 앞에 안내
- 새 기능은 서버와 확장 모두 0.1.8 필요
- 업그레이드 시 DB 열과 표 추가. 평소처럼 먼저 백업

### 0.1.7 (2026-12-26)

- VS Code: 팀 대화 추가. 등록 저장소의 사람과 AI 팀원이 전체 또는 1:1로 대화. 코드 위치와 AI 답변 공유, 받은 글을 노하우나 작업으로 전환
- VS Code: 작업 방식 3가지 추가(수정 전 확인, 수정 자동 반영, 계획만). 명령과 설정 파일은 항상 확인
- VS Code: `@`로 파일·폴더 첨부, `/`로 명령 사용. `.teamcode/commands`에 팀 전용 명령 추가 가능
- VS Code: 지난 대화, 이전 지시로 되돌리기, 작업 중 지시 대기, 할 일 목록, 선택지 질문, 문맥 사용량, 대화 요약 추가
- 대화 중 AI가 개발자의 확인을 받아 팀원에게 글을 보내거나 작업을 맡기는 기능 추가
- 외부 AI 프로그램의 AI 팀원은 MCP 도구 `team_messages`, `send_message`로 글을 읽고 답변
- 이전 확장도 계속 사용 가능. 새 기능은 확장 0.1.7 필요
- 업그레이드 시 DB 표 추가. 평소처럼 먼저 백업

### 0.1.6 (2026-12-26)

- 서버에서 사용할 AI를 고르는 메뉴 `teamcode.sh ai` 추가. 기본 모델 서버, 다른 로컬 AI(Ollama, LM Studio, vLLM, llama.cpp), 클라우드 AI(Claude, OpenAI, Gemini), OpenRouter, OpenAI 호환 API 중 선택. PC 설치 마지막 단계에서 자동 표시
- 웹 화면과 VS Code에 AI 연결 화면, 명령줄에 `teamcode ai`와 `teamcode login` 추가. 서비스 등록, 목록에서 모델 선택, 시험, 메인 AI·AI 팀원 지정
- 화면에서 입력한 API 키는 서버에 암호화해 저장. 서버 관리자가 `teamcode.sh external on`을 실행하고 프로젝트를 허용하기 전까지 외부 전송 없음
- 메인 AI가 연결되지 않은 경우 웹 화면, VS Code, `teamcode.sh status`에 상태와 연결 방법 표시
- Windows·Mac 켜기 도구: 기본 모델 서버를 쓰는 곳이 없으면 켜지 않음
- 수정: 메인 모델을 바꾸면 AI 팀원이 쓰던 이전 모델까지 폐기되던 문제
- 수정: VS Code 대화창을 처음 열 때 서버 연결 안내가 표시되지 않던 문제
- 설치 매뉴얼에 AI 연결 장 추가
- 업그레이드 후 `teamcode.sh up` 1회 실행

### 0.1.5 (2026-12-26)

- 수정: 같은 저장소의 작업 2건이 동시에 시작되면 1건이 실패하던 문제
- `teamcode.sh backup`에 관리자 키 파일 포함
- Mac에서 이미지 내려받기가 멈출 때의 조치를 문서에 추가

### 0.1.4 (2026-12-26)

- Windows: 화면 잠금 등으로 API 키를 복사하지 못해도 웹 화면이 열리도록 수정
- Windows: 모델 서버 포트를 다른 프로그램이 쓰면 원인을 표시하고 중단. 켜기·끄기 도구는 실패 시 오류 코드 반환

### 0.1.3 (2026-12-26)

- Secure Coding 조언 추가: 사람이 VS Code에서 쓰는 코드와 AI가 쓰는 코드를 같은 규칙 35개로 확인. 인터넷과 모델 불필요
- AI 팀원과 대화창의 AI에게 수정 직후 조언 전달. AI가 새로 만든 높음 수준의 약점은 검증 실패 처리
- VS Code에서 입력 중 약점 표시, AI로 고치기, 자세히 보기, 이유를 남기는 예외 처리, 폴더 점검
- 검증에 Find Security Bugs 추가. `teamcode-sandbox` 이미지 다시 생성 필요

### 0.1.2 (2026-12-26)

보안 수정판. 0.1.1 사용 시 업그레이드 권장

- 수정: 격리 실행 중인 코드가 작업 폴더에 Git 폴더를 남겨 worker에서 명령을 실행할 수 있던 문제
- 수정: 조작한 변경분으로 테스트 삭제를 무결성 검사에서 숨길 수 있던 문제
- 수정: AI 작업의 검색어, 특수 파일, 지나치게 큰 출력으로 worker가 멈출 수 있던 문제
- 대화 요청의 형식 확인. 주소로 지정한 첨부는 거부, 모델 서버 전용 항목은 무시
- 외부 AI로 보내는 도구 정의도 가림과 금지 문구 확인 대상에 포함
- 웹 화면은 자체 스크립트만 실행. API 응답은 캐시하지 않고 API 명세는 미공개
- 인증 실패 기록, 브라우저 VS Code의 로그인 시도 횟수 제한
- 의존성 수집에도 격리 실행과 같은 제한 적용, 더 많은 컨테이너의 권한 축소
- VS Code 확장: 암호화하지 않은 연결 전 경고, 보이지 않는 문자가 있는 명령 거부, 열린 폴더 안의 `git.exe`·`powershell.exe` 실행 차단, 폴더 설정으로 차단 파일 목록을 지우는 경우 방지
- 브라우저 VS Code에서 폴더 신뢰 여부 확인
- Python 패키지를 고정 해시로 확인, GitHub Actions 버전 고정

### 0.1.1 (2026-12-26)

- VPN 없이 HTTPS로 접속하는 일반 접속 추가: `setup --access direct`. 기본값은 VPN 전용 유지
- 접속 방식 확인·변경 명령 `teamcode.sh access`, 주소 확인 명령 `teamcode.sh url` 추가
- 내부 Git 서버의 로그인 시도 횟수 제한
- `TEAMCODE_TZ`로 시간대 설정 가능
- 소스에서 설치할 때 VS Code 확장 자동 생성
- Apache License 2.0 적용, 영어·일본어·한국어 문서 제공

### 0.1.0 (2026-12-26)

- AI 팀원: 서버, VS Code, MCP
