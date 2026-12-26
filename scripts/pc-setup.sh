#!/usr/bin/env bash
# 개발 PC(Windows WSL, Mac) 설치: 이미지 생성 → 설정 → 이전 버전(aidev) 노하우 가져오기 → 시작 → 접속 확인. 여러 번 실행해도 안전
# 사용: scripts/pc-setup.sh [--rebuild] [--embed]      --embed: 의미 검색용 모델 내려받기(635MB)와 사용 설정
# 설치 폴더: ~/teamcode (TEAMCODE_HOME 으로 변경 가능)
set -euo pipefail
cd "$(dirname "$0")/.."; root=$PWD v=$(cat VERSION); export TEAMCODE_HOME=${TEAMCODE_HOME:-$HOME/teamcode}; H=$TEAMCODE_HOME
mac=0; [[ $(uname) != Darwin ]] || mac=1
rebuild=0 embed=0; for a in "$@"; do case $a in --rebuild) rebuild=1;; --embed) embed=1;; *) echo "옵션 오류: $a"; exit 1;; esac; done
if ! docker info >/dev/null 2>&1; then
  if ((mac)); then echo "Docker Desktop 실행 필요"; else echo "Docker Desktop 실행과 WSL 연동 설정 필요 (Settings > Resources > WSL integration)"; fi; exit 1
fi
port=${TEAMCODE_PORT:-18000} old=${OLD_DB:-aidev-db-1}
mine() { docker ps -q --filter "label=com.docker.compose.project=${TEAMCODE_PROJECT:-teamcode}" --filter label=com.docker.compose.service=proxy | grep -q .; }
if ! mine && curl -s -o /dev/null --noproxy '*' "http://127.0.0.1:$port/"; then
  echo "$port 포트를 다른 프로그램이 사용 중. 이전 버전이면 stop-aidev.cmd 로 먼저 끄기 (삭제하지 않음). 다른 프로그램이면 TEAMCODE_PORT=<다른 번호> 지정 후 재실행"; exit 1
fi
missing=0; for i in teamcode-server:$v teamcode-proxy:$v teamcode-ide:$v teamcode-sandbox-java:21; do docker image inspect "$i" >/dev/null 2>&1 || missing=1; done
if ((missing || rebuild)); then echo "[1/4] 이미지 생성 (최초 1회, 인터넷 필요)"; scripts/build-images.sh; else echo "[1/4] 이미지 있음. 소스 변경 후에는 --rebuild"; fi

echo "[2/4] 설정"
TEAMCODE_LLM_URL=${TEAMCODE_LLM_URL:-http://host.docker.internal:18080} deploy/teamcode.sh setup --pc
if ! grep -q '^model:' "$H/config/site.yaml"; then
  if ((mac)); then . scripts/mac/settings.sh; printf 'model:                               # oMLX 는 모델 폴더 이름으로 구분. scripts/mac/settings.sh 의 MODEL_PATH 와 일치 필요\n  name: %s\n' "$(basename "$MODEL_PATH")" >> "$H/config/site.yaml"
  else echo 'model:' >> "$H/config/site.yaml"; fi
  cat >> "$H/config/site.yaml" <<'Y'
  # 아래는 Muse Glimmer 1.5 권장값. 다른 모델 사용 시 변경 후 teamcode.sh up
  label: muse-glimmer-1.5-30b
  max_context: 65536
  temperature: 1.0
  top_p: 0.95
  top_k: 64
  reasoning_effort: high
Y
  if ((mac)); then cat >> "$H/config/site.yaml" <<'Y'
  timeout_s: 1800                      # Mac 은 생성 속도가 느려 기본값(600초)보다 길게
# Mac 은 한 번에 1건씩 처리해야 화면 응답이 유지됨. Docker Desktop 메모리(기본 약 8GB)에 맞춰 격리 검증도 줄임
agent:
  llm_concurrency: 1
  max_minutes: 90
sandbox:
  concurrency: 2
  memory: 4g
Y
  fi
fi
if ((mac)); then                       # 켜기·끄기 도구. settings.sh 는 사용자가 고친 내용 유지
  mkdir -p "$H/mac"; cp scripts/mac/*.command "$H/mac/"; [[ -f $H/mac/settings.sh ]] || cp scripts/mac/settings.sh "$H/mac/"
fi
embed_new=0
if ((embed)); then
  source deploy/versions.env; f=$H/models/$EMBED_FILE
  command -v sha256sum >/dev/null || sha256sum() { shasum -a 256 "$@"; }
  if [[ ! -f $f ]]; then
    echo "  의미 검색 모델 내려받기: $EMBED_FILE"; curl -fL --retry 3 -C - --progress-bar -o "$f.part" "https://huggingface.co/$EMBED_REPO/resolve/main/$EMBED_FILE"
    [[ $(sha256sum "$f.part" | cut -d' ' -f1) == "$EMBED_SHA256" ]] || { rm -f "$f.part"; echo "해시 불일치: $EMBED_FILE. 다시 실행"; exit 1; }
    mv "$f.part" "$f"
  fi
  docker image inspect "$LLAMA_CPU_IMAGE" >/dev/null 2>&1 || docker pull -q "$LLAMA_CPU_IMAGE"
  put() { (umask 077; sed "$1" "$2" > "$2.new") && cat "$2.new" > "$2" && rm -f "$2.new"; }
  p=$(sed -n 's/^COMPOSE_PROFILES=//p' "$H/.env" | tail -1)
  [[ ,$p, == *,embed,* ]] || put "s/^COMPOSE_PROFILES=.*/COMPOSE_PROFILES=${p:+$p,}embed/" "$H/.env"
  if ! sed -n '/^embed:/,/^[^ ]/p' "$H/config/site.yaml" | grep -q 'enabled: true'; then
    put '/^embed:/,/^[^ ]/s/enabled: false/enabled: true/' "$H/config/site.yaml"; embed_new=1
    sed -n '/^embed:/,/^[^ ]/p' "$H/config/site.yaml" | grep -q 'enabled: true' || { echo "$H/config/site.yaml 의 embed.enabled 를 true 로 직접 변경 필요"; exit 1; }
  fi
fi
echo "[3/4] 이전 버전 노하우"
if [[ -s $H/key ]]; then echo "  이미 설치됨. 건너뜀"
elif docker container inspect "$old" >/dev/null 2>&1; then "$H/teamcode.sh" import-old "$old" ${OLD_DATA:+"$OLD_DATA"}
else echo "  이전 DB 없음. 새로 시작"; fi
echo "[4/4] 시작"; "$H/teamcode.sh" up
# Docker 종류에 따라 접속 주소가 다르게 보임. 이 PC 안에서만 열린 포트이므로 실제 보이는 주소를 허용 목록에 추가
web=http; [[ $(sed -n 's/^TEAMCODE_TLS=//p' "$H/.env" | tail -1) != on ]] || web=https       # 일반 접속으로 바꾼 PC 는 HTTPS
# teamcode:ignore cert-validation 이 PC 안의 주소에 응답 코드만 확인
code() { curl -sk -o /dev/null -w '%{http_code}' --noproxy '*' "$web://127.0.0.1:$port/"; }
if [[ $(code) == 403 ]]; then
  ip=$(docker logs --tail 20 "$(docker ps -q --filter "label=com.docker.compose.project=${TEAMCODE_PROJECT:-teamcode}" --filter label=com.docker.compose.service=proxy)" 2>&1 | grep ' 403 ' | tail -1 | grep -oE '([0-9]{1,3}\.){3}[0-9]{1,3}' | head -1)
  if [[ -n $ip ]] && grep -q '^TEAMCODE_BIND=127.0.0.1$' "$H/.env"; then echo "접속 주소 추가: $ip"; (umask 077; sed "s#^\(TEAMCODE_VPN_NETWORKS=.*\)#\1,$ip/32#" "$H/.env" > "$H/.env.new"); cat "$H/.env.new" > "$H/.env"; rm -f "$H/.env.new"; "$H/teamcode.sh" up; fi
fi
[[ $(code) == 200 ]] || { echo "웹 화면 접속 실패. 확인: $H/teamcode.sh logs proxy"; exit 1; }
if ((embed_new)); then echo "기존 노하우·코드의 의미 검색 자료 생성"; "$H/teamcode.sh" admin reembed; "$H/teamcode.sh" admin index --full || echo "  위 저장소를 제외하고 계속"; fi
if ((mac)); then echo "모델 서버와 함께 켜기: $H/mac/start-teamcode.command (터미널에서 실행)"; fi
# AI 가 연결되지 않으면 질문과 작업이 모두 실패하므로 설치 직후 선택 안내
if ! "$H/teamcode.sh" status | grep -q '^메인 AI: 연결됨'; then
  echo; echo "사용할 AI 연결 필요"
  if [[ -t 0 && -t 1 ]]; then "$H/teamcode.sh" ai || true; else echo "  $H/teamcode.sh ai 실행 → 로컬 AI, 클라우드 AI, OpenRouter, OpenAI 호환 API 중 선택"; fi
fi
echo "설치 완료. 확장 설치 파일: $root/vscode-extension/team-code-$v.vsix"
