#!/bin/bash
# TeamCode 켜기: 서버 컨테이너(Docker) → 모델 서버(Mac 에서 직접 실행. 다른 AI 만 쓰면 생략) → 웹 화면. 터미널에서 실행. Finder 더블클릭은 macOS 보안 설정에서 최초 1회 허용 필요
# 모델 서버만 Docker 밖에서 실행하는 이유: Docker Desktop 의 컨테이너는 Mac 의 GPU(Metal)를 사용할 수 없음
set -euo pipefail
cd "$(dirname "$0")"; . ./settings.sh
stop() { echo "오류: $*" >&2; exit 1; }
other="다른 AI(Ollama, LM Studio, 클라우드 AI, OpenRouter 등) 사용: $TEAMCODE_DIR/teamcode.sh ai"
[[ -f $TEAMCODE_DIR/.env ]] || stop "설치 폴더 없음: $TEAMCODE_DIR. 소스 폴더에서 scripts/pc-setup.sh 먼저 실행"
docker info >/dev/null 2>&1 || stop "Docker Desktop 실행 후 다시 시도"
key=$(sed -n 's/^TEAMCODE_LLM_KEY=//p' "$TEAMCODE_DIR/.env" | tail -1)
url=$(sed -n 's/^TEAMCODE_PUBLIC_URL=//p' "$TEAMCODE_DIR/.env" | tail -1)
model=$(basename "$MODEL_PATH"); llm=http://127.0.0.1:$LLM_PORT
call() { curl -s --noproxy '*' -K - "$@" <<< "header = \"Authorization: Bearer $key\""; }      # 키를 명령 목록(ps)에 노출하지 않음
alive() { curl -fs -m 2 -o /dev/null --noproxy '*' "$llm/health"; }

"$TEAMCODE_DIR/teamcode.sh" up
if [[ $("$TEAMCODE_DIR/teamcode.sh" admin local-needed) == no* ]]; then
  echo "모델 서버: 사용하지 않음 (다른 AI 연결 사용)"
elif alive; then
  call -m 5 "$llm/v1/models" | grep -q "\"$model\"" || stop "$LLM_PORT 포트를 다른 프로그램이 사용 중이거나 모델이 다름. 종료하거나 settings.sh 의 LLM_PORT 와 $TEAMCODE_DIR/.env 의 TEAMCODE_LLM_URL 변경"
  echo "모델 서버: 이미 실행 중"
else
  [[ -x $OMLX ]] || stop "oMLX 없음. https://omlx.ai 에서 설치하거나 settings.sh 의 OMLX 수정. $other"
  [[ -f $MODEL_PATH/config.json ]] || stop "모델 폴더 없음: $MODEL_PATH (settings.sh 확인). $other"
  free=$(vm_stat | awk '/page size of/ {p=$8} /^Pages (free|inactive|speculative|purgeable)/ {gsub(/\./,"",$NF); n+=$NF} END {printf "%d", n*p/1073741824}')
  ((free >= NEED_GB)) || stop "메모리 부족: 여유 ${free}GB, 필요 ${NEED_GB}GB. 다른 모델 프로그램(oMLX 앱, LM Studio, Ollama 등)의 모델을 내린 뒤 다시 시도"
  mkdir -p "$STATE_DIR/omlx" "$STATE_DIR/models"; chmod 700 "$STATE_DIR"
  find "$STATE_DIR/models" -type l -delete; ln -s "$MODEL_PATH" "$STATE_DIR/models/$model"        # 지정한 모델만 노출
  # 평소 쓰는 oMLX 앱의 설정(~/.omlx)과 분리해 실행. 이 Mac 안에서만 접속 가능
  OMLX_API_KEY=$key nohup "$OMLX" serve --base-path "$STATE_DIR/omlx" --model-dir "$STATE_DIR/models" --no-hf-cache --headless \
    --host 127.0.0.1 --port "$LLM_PORT" --paged-ssd-cache-max-size "$CACHE_SIZE" > "$STATE_DIR/omlx.log" 2>&1 < /dev/null &
  pid=$!; echo $pid > "$STATE_DIR/omlx.pid"; disown
  printf '모델 서버 시작 중'
  for ((i = 0; ; i++)); do
    alive && break
    if ! kill -0 $pid 2>/dev/null || ((i > 60)); then echo; stop "모델 서버 시작 실패. 로그: $STATE_DIR/omlx.log"; fi
    printf .; sleep 1
  done
  printf ' 완료\n모델 적재 중 (약 20~60초)'
  # 첫 질문이 느리지 않도록 미리 적재
  code=$(call -m 300 -o /dev/null -w '%{http_code}' "$llm/v1/chat/completions" -H 'Content-Type: application/json' -d "{\"model\":\"$model\",\"max_tokens\":1,\"messages\":[{\"role\":\"user\",\"content\":\"1\"}]}") || true
  [[ $code == 200 ]] || { echo; stop "모델 적재 실패 (응답 $code). 로그: $STATE_DIR/omlx.log"; }
  echo " 완료"
fi
"$TEAMCODE_DIR/teamcode.sh" status | grep "^메인 AI" || true
"$TEAMCODE_DIR/teamcode.sh" key | tr -d '\n' | pbcopy
echo "API 키를 클립보드에 복사함. 웹 화면의 입력창에 Cmd+V"
[[ ${NO_OPEN:-} == 1 ]] || open "$url"
