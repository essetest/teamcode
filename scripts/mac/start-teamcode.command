#!/bin/bash
# TeamCode 켜기: 서버 컨테이너(Docker) → 모델 서버(Mac 에서 직접 실행. 다른 AI 만 쓰면 생략) → 웹 화면. 터미널에서 실행. Finder 더블클릭은 macOS 보안 설정에서 최초 1회 허용 필요
# 모델 서버만 Docker 밖에서 실행하는 이유: Docker Desktop 의 컨테이너는 Mac 의 GPU(Metal)를 사용할 수 없음
set -euo pipefail
cd "$(dirname "$0")"; . ./settings.sh
L=$(sed -n 's/^TEAMCODE_LANG=//p' "$TEAMCODE_DIR/.env" 2>/dev/null | tail -1 || true)
say() { case $L in en) echo "${2:-$1}" ;; ja) echo "${3:-$1}" ;; *) echo "$1" ;; esac; }      # 한국어, 영어, 일본어 순서. 화면 언어 1개만 출력
stop() { say "오류: $1" "Error: ${2:-$1}" "エラー: ${3:-$1}" >&2; exit 1; }
other=$(say "다른 AI(Ollama, LM Studio, 클라우드 AI, OpenRouter 등) 사용: $TEAMCODE_DIR/teamcode.sh ai" "To use another AI (Ollama, LM Studio, cloud AI, OpenRouter and so on): $TEAMCODE_DIR/teamcode.sh ai" "別のAI (Ollama, LM Studio, クラウドAI, OpenRouter など) を使用: $TEAMCODE_DIR/teamcode.sh ai")
[[ -f $TEAMCODE_DIR/.env ]] || stop "설치 폴더 없음: $TEAMCODE_DIR. 소스 폴더에서 scripts/pc-setup.sh 먼저 실행" "No install folder: $TEAMCODE_DIR. Run scripts/pc-setup.sh in the source folder first" "インストール先なし: ${TEAMCODE_DIR}。先にソースフォルダーで scripts/pc-setup.sh を実行してください"
docker info >/dev/null 2>&1 || stop "Docker Desktop 실행 후 다시 시도" "Start Docker Desktop and try again" "Docker Desktop を起動してからやり直してください"
key=$(sed -n 's/^TEAMCODE_LLM_KEY=//p' "$TEAMCODE_DIR/.env" | tail -1)
url=$(sed -n 's/^TEAMCODE_PUBLIC_URL=//p' "$TEAMCODE_DIR/.env" | tail -1)
model=$(basename "$MODEL_PATH"); llm=http://127.0.0.1:$LLM_PORT
call() { curl -s --noproxy '*' -K - "$@" <<< "header = \"Authorization: Bearer $key\""; }      # 키를 명령 목록(ps)에 노출하지 않음
alive() { curl -fs -m 2 -o /dev/null --noproxy '*' "$llm/health"; }

"$TEAMCODE_DIR/teamcode.sh" up
if [[ $("$TEAMCODE_DIR/teamcode.sh" admin local-needed) == no* ]]; then
  say "모델 서버: 사용하지 않음 (다른 AI 연결 사용)" "Model server: not needed (another AI connection is used)" "モデルサーバー: 使用しない (別のAI接続を使用)"
elif alive; then
  call -m 5 "$llm/v1/models" | grep -q "\"$model\"" || stop "$LLM_PORT 포트를 다른 프로그램이 사용 중이거나 모델이 다름. 종료하거나 settings.sh 의 LLM_PORT 와 $TEAMCODE_DIR/.env 의 TEAMCODE_LLM_URL 변경" "Port $LLM_PORT is used by another program or has a different model. Stop it, or change LLM_PORT in settings.sh and TEAMCODE_LLM_URL in $TEAMCODE_DIR/.env" "ポート $LLM_PORT を別のプログラムが使用中か、モデルが異なります。終了するか、settings.sh の LLM_PORT と $TEAMCODE_DIR/.env の TEAMCODE_LLM_URL を変更してください"
  say "모델 서버: 이미 실행 중" "Model server: already running" "モデルサーバー: 既に実行中"
else
  [[ -x $OMLX ]] || stop "oMLX 없음. https://omlx.ai 에서 설치하거나 settings.sh 의 OMLX 수정. $other" "oMLX not found. Install it from https://omlx.ai or change OMLX in settings.sh. $other" "oMLX がありません。https://omlx.ai からインストールするか settings.sh の OMLX を修正してください。$other"
  [[ -f $MODEL_PATH/config.json ]] || stop "모델 폴더 없음: $MODEL_PATH (settings.sh 확인). $other" "Model folder not found: $MODEL_PATH (check settings.sh). $other" "モデルフォルダーなし: $MODEL_PATH (settings.sh を確認)。$other"
  free=$(vm_stat | awk '/page size of/ {p=$8} /^Pages (free|inactive|speculative|purgeable)/ {gsub(/\./,"",$NF); n+=$NF} END {printf "%d", n*p/1073741824}')
  ((free >= NEED_GB)) || stop "메모리 부족: 여유 ${free}GB, 필요 ${NEED_GB}GB. 다른 모델 프로그램(oMLX 앱, LM Studio, Ollama 등)의 모델을 내린 뒤 다시 시도" "Not enough memory: ${free} GB free, ${NEED_GB} GB needed. Unload models in other programs (oMLX app, LM Studio, Ollama and so on) and try again" "メモリ不足: 空き ${free}GB, 必要 ${NEED_GB}GB。別のモデルプログラム (oMLXアプリ, LM Studio, Ollama など) のモデルを解放してからやり直してください"
  mkdir -p "$STATE_DIR/omlx" "$STATE_DIR/models"; chmod 700 "$STATE_DIR"
  find "$STATE_DIR/models" -type l -delete; ln -s "$MODEL_PATH" "$STATE_DIR/models/$model"        # 지정한 모델만 노출
  # 평소 쓰는 oMLX 앱의 설정(~/.omlx)과 분리해 실행. 이 Mac 안에서만 접속 가능
  OMLX_API_KEY=$key nohup "$OMLX" serve --base-path "$STATE_DIR/omlx" --model-dir "$STATE_DIR/models" --no-hf-cache --headless \
    --host 127.0.0.1 --port "$LLM_PORT" --paged-ssd-cache-max-size "$CACHE_SIZE" > "$STATE_DIR/omlx.log" 2>&1 < /dev/null &
  pid=$!; echo $pid > "$STATE_DIR/omlx.pid"; disown
  printf %s "$(say "모델 서버 시작 중" "Starting the model server" "モデルサーバーを起動中")"
  for ((i = 0; ; i++)); do
    alive && break
    if ! kill -0 $pid 2>/dev/null || ((i > 60)); then echo; stop "모델 서버 시작 실패. 로그: $STATE_DIR/omlx.log" "The model server failed to start. Log: $STATE_DIR/omlx.log" "モデルサーバーの起動に失敗。ログ: $STATE_DIR/omlx.log"; fi
    printf .; sleep 1
  done
  printf ' OK\n%s' "$(say "모델 적재 중 (약 20~60초)" "Loading the model (about 20 to 60 seconds)" "モデルを読み込み中 (約20~60秒)")"
  # 첫 질문이 느리지 않도록 미리 적재
  code=$(call -m 300 -o /dev/null -w '%{http_code}' "$llm/v1/chat/completions" -H 'Content-Type: application/json' -d "{\"model\":\"$model\",\"max_tokens\":1,\"messages\":[{\"role\":\"user\",\"content\":\"1\"}]}") || true
  [[ $code == 200 ]] || { echo; stop "모델 적재 실패 (응답 $code). 로그: $STATE_DIR/omlx.log" "The model failed to load (response $code). Log: $STATE_DIR/omlx.log" "モデルの読み込みに失敗 (応答 $code)。ログ: $STATE_DIR/omlx.log"; }
  echo " OK"
fi
"$TEAMCODE_DIR/teamcode.sh" status | grep -E '^(메인 AI|Main AI|メインAI)' || true
"$TEAMCODE_DIR/teamcode.sh" key | tr -d '\n' | pbcopy
say "API 키를 클립보드에 복사함. 웹 화면의 입력창에 Cmd+V" "The API key is on the clipboard. Press Cmd+V in the web UI" "APIキーをクリップボードにコピーしました。Web画面の入力欄で Cmd+V"
[[ ${NO_OPEN:-} == 1 ]] || open "$url"
