# Team Code

VS Code extension for [TeamCode](https://github.com/essetest/teamcode), an AI development environment that keeps your team's know-how even when you change the model. It needs your own TeamCode server. The interface is available in English, Japanese and Korean (setting `teamcode.language`).

- Install: `code --install-extension team-code-0.2.3.vsix`
- Connect: F1 → `Team Code: Connect to server` → server address and API key. Connect to the VPN first if the server is VPN only
- AI: an administrator chooses the AI (local, cloud, OpenRouter or OpenAI-compatible) with F1 → `Team Code: AI Connection Settings`, or `/connect` in the chat. Choose the model with `/models`. API keys for AI services are stored only on the server
- Network: the extension contacts only the server you enter. It also downloads the OpenCode program from that server
- Manual: [English](https://github.com/essetest/teamcode/blob/main/docs/en/usage.md) | [日本語](https://github.com/essetest/teamcode/blob/main/docs/ja/usage.md) | [한국어](https://github.com/essetest/teamcode/blob/main/docs/ko/usage.md)

## 日本語

チームのノウハウを保存し、モデルを替えても引き継げる開発環境 [TeamCode](https://github.com/essetest/teamcode) の VS Code 拡張機能です。自分たちの TeamCode サーバーが必要です。画面は日本語、英語、韓国語に対応しています（設定 `teamcode.language`）。F1 → `Team Code: サーバー接続` で、サーバーのアドレスと API キーを入力してください。使用する AI は、管理者が `Team Code: AI接続設定` またはチャットの `/connect` で接続します。モデルは `/models` で選びます。

## 한국어

조직의 노하우가 사라지지 않고 모델을 바꿔도 이어지는 개발환경 [TeamCode](https://github.com/essetest/teamcode)의 VS Code 확장. 직접 운영하는 TeamCode 서버 필요. 화면은 한국어·영어·일본어(설정 `teamcode.language`). F1 → `Team Code: 서버 연결` → 서버 주소와 API 키 입력. 사용할 AI는 관리자가 `Team Code: AI 연결 설정` 또는 대화창의 `/connect`로 연결. 모델은 `/models`에서 선택

## License

Apache License 2.0. Third-party software: THIRD-PARTY-NOTICES.md
