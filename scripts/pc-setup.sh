#!/usr/bin/env bash
# 개발 PC(Windows WSL, Mac) 설치: 이미지 생성 → 설정 → 이전 버전(aidev) 노하우 가져오기 → 시작 → 접속 확인. 여러 번 실행해도 안전
# 더 낮은 버전이 설치되어 있으면 백업 후 교체하고, 실패하면 이전 버전으로 자동 복구. 소스 없이 업데이트: ~/teamcode/teamcode.sh update
# 사용: scripts/pc-setup.sh [--lang ko|en|ja] [--rebuild] [--embed] [--git builtin|external|local:<폴더>|later] [--install-git]
# 삭제: scripts/pc-setup.sh --uninstall [--all] [--backup <폴더>]      기본은 프로그램만 삭제, --all 은 노하우와 설정까지 모두 삭제
# --git: 소스 저장소. builtin 내장 Git 설치, external 외부 Git 연결, local 이 PC 의 폴더, later 나중에. 생략하면 처음 한 번 질문
# --install-git: 이 PC 에 git 이 없으면 묻지 않고 설치. 생략하면 질문
# --embed: 의미 검색용 모델 내려받기(635MB)와 사용 설정
# 설치 폴더: ~/teamcode (TEAMCODE_HOME 으로 변경 가능)
set -euo pipefail
cd "$(dirname "$0")/.."; root=$PWD v=$(cat VERSION); export TEAMCODE_HOME=${TEAMCODE_HOME:-$HOME/teamcode}; H=$TEAMCODE_HOME
mac=0; [[ $(uname) != Darwin ]] || mac=1
L=$(sed -n 's/^TEAMCODE_LANG=//p' "$H/.env" 2>/dev/null | tail -1 || true)
say() { case $L in en) echo "${2:-$1}" ;; ja) echo "${3:-$1}" ;; *) echo "$1" ;; esac; }      # 한국어, 영어, 일본어 순서. 화면 언어 1개만 출력
if [[ ${1:-} == --uninstall ]]; then shift; [[ -f $H/.env ]] || { say "설치되어 있지 않음: $H" "Not installed: $H" "インストールされていません: $H"; exit 1; }; cd "$OLDPWD"; exec "$root/deploy/teamcode.sh" uninstall "$@"; fi      # 0.2.1 이하로 설치한 경우에도 사용 가능
rebuild=0 embed=0 git="" tool=""
while (($#)); do case $1 in --rebuild) rebuild=1;; --embed) embed=1;; --install-git) tool=1;; --git) git=${2:-}; shift; [[ -n $git ]] || { echo "--git builtin | external | local:<folder> | later"; exit 1; };; --lang) L=${2:-}; shift; case $L in ko|en|ja) ;; *) echo "--lang ko | en | ja"; exit 1;; esac;; *) say "옵션 오류: $1" "Unknown option: $1" "オプションのエラー: $1"; exit 1;; esac; shift; done
if [[ -z $L && ! -f $H/.env && -t 0 && -t 1 ]]; then      # 처음 설치: 언어 선택
  read -rp "Language / 언어 / 言語   1) 한국어  2) English  3) 日本語 [1]: " a; case $a in 2|en) L=en ;; 3|ja) L=ja ;; *) L=ko ;; esac
fi
export TEAMCODE_SHOW_LANG=${L:-ko}
# 소스를 홈 폴더에 teamcode 라는 이름으로 받으면 설치 폴더(~/teamcode)와 겹침. 이미 그렇게 설치한 경우는 그대로 사용
if [[ ! -f $H/.env && -e $H && $(cd "$H" && pwd -P) == "$(pwd -P)" ]]; then
  say "소스 폴더와 설치 폴더가 같음: $H. 소스 폴더의 이름을 바꾼 뒤 다시 실행: cd ~ && mv $root ${root}-src && cd ${root}-src && scripts/pc-setup.sh" "The source folder and the install folder are the same: $H. Rename the source folder and run again: cd ~ && mv $root ${root}-src && cd ${root}-src && scripts/pc-setup.sh" "ソースフォルダーとインストール先が同じです: ${H}。ソースフォルダーの名前を変えて再実行してください: cd ~ && mv $root ${root}-src && cd ${root}-src && scripts/pc-setup.sh"; exit 1
fi
if ! docker info >/dev/null 2>&1; then
  if ((mac)); then say "Docker Desktop 실행 필요" "Start Docker Desktop first" "Docker Desktop を起動してください"; else say "Docker Desktop 실행과 WSL 연동 설정 필요 (Settings > Resources > WSL integration)" "Start Docker Desktop and turn on WSL integration (Settings > Resources > WSL integration)" "Docker Desktop の起動とWSL連携の設定が必要です (Settings > Resources > WSL integration)"; fi; exit 1
fi
was=""; [[ ! -f $H/.env || ! -s $H/key ]] || was=$(cat "$H/current/VERSION" 2>/dev/null || true)      # 설치된 버전
if [[ -n $was && $was != "$v" && $(printf '%s\n' "$was" "$v" | sort -t. -k1,1n -k2,2n -k3,3n -k4,4n | tail -1) == "$was" ]]; then
  say "이 소스($v)가 설치된 버전($was)보다 낮음. 바뀐 것 없음. 직전 버전으로 되돌리기: $H/teamcode.sh rollback" "This source ($v) is older than the installed version ($was). Nothing was changed. To go back to the previous version: $H/teamcode.sh rollback" "このソース ($v) はインストール済みのバージョン ($was) より古いです。変更はありません。直前のバージョンに戻す: $H/teamcode.sh rollback"; exit 1
fi
port=${TEAMCODE_PORT:-18000} old=${OLD_DB:-aidev-db-1}
mine() { docker ps -q --filter "label=com.docker.compose.project=${TEAMCODE_PROJECT:-teamcode}" --filter label=com.docker.compose.service=proxy | grep -q .; }
if ! mine && curl -s -o /dev/null --noproxy '*' "http://127.0.0.1:$port/"; then
  say "$port 포트를 다른 프로그램이 사용 중. 이전 버전이면 stop-aidev.cmd 로 먼저 끄기 (삭제하지 않음). 다른 프로그램이면 TEAMCODE_PORT=<다른 번호> 지정 후 재실행" "Port $port is used by another program. If it is an older version, stop it with stop-aidev.cmd (do not delete it). Otherwise set TEAMCODE_PORT=<another number> and run again" "ポート $port を別のプログラムが使用中です。以前のバージョンなら stop-aidev.cmd で先に停止してください (削除はしません)。別のプログラムなら TEAMCODE_PORT=<別の番号> を指定して再実行してください"; exit 1
fi
missing=0; for i in teamcode-server:$v teamcode-proxy:$v teamcode-ide:$v teamcode-sandbox-java:21; do docker image inspect "$i" >/dev/null 2>&1 || missing=1; done
if ((missing || rebuild)); then say "[1/4] 이미지 생성 (최초 1회, 인터넷 필요)" "[1/4] Building images (first time only, internet needed)" "[1/4] イメージの作成 (初回のみ、インターネットが必要)"; scripts/build-images.sh; else say "[1/4] 이미지 있음. 소스 변경 후에는 --rebuild" "[1/4] Images found. After changing the source, use --rebuild" "[1/4] イメージあり。ソース変更後は --rebuild"; fi

if [[ -n $was && $was != "$v" ]]; then say "업데이트: $was → $v" "Update: $was → $v" "更新: $was → $v"; deploy/teamcode.sh upgrade "$root"; fi      # 백업 → 교체 → 실패 시 자동 복구

say "[2/4] 설정" "[2/4] Settings" "[2/4] 設定"
TEAMCODE_LLM_URL=${TEAMCODE_LLM_URL:-http://host.docker.internal:18080} deploy/teamcode.sh setup --pc ${L:+--lang "$L"} ${git:+--git "$git"} ${tool:+--install-git}
if ! grep -q '^model:' "$H/config/site.yaml"; then
  if ((mac)); then . scripts/mac/settings.sh; printf 'model:                               # MODEL_PATH: mac/settings.sh\n  name: %s\n' "$(basename "$MODEL_PATH")" >> "$H/config/site.yaml"
  else echo 'model:' >> "$H/config/site.yaml"; fi
  cat >> "$H/config/site.yaml" <<'Y'
  # Muse Glimmer 1.5. 다른 모델 사용 시 변경 / Change for another model / 別モデルの場合は変更: teamcode.sh up
  label: muse-glimmer-1.5-30b
  max_context: 65536
  temperature: 1.0
  top_p: 0.95
  top_k: 64
  reasoning_effort: high
Y
  if ((mac)); then cat >> "$H/config/site.yaml" <<'Y'
  timeout_s: 1800                      # Mac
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
    say "  의미 검색 모델 내려받기: $EMBED_FILE" "  Downloading the semantic search model: $EMBED_FILE" "  意味検索モデルのダウンロード: $EMBED_FILE"
    # 주소 이동 응답까지 진행 막대로 표시되어 끝난 것처럼 보이므로 실제 주소를 먼저 확인
    src=https://huggingface.co/$EMBED_REPO/resolve/main/$EMBED_FILE; to=$(curl -fsIL --retry 3 -o /dev/null -w '%{url_effective}' "$src") || to=$src
    curl -fL --retry 3 -C - --progress-bar -o "$f.part" "$to"
    [[ $(sha256sum "$f.part" | cut -d' ' -f1) == "$EMBED_SHA256" ]] || { rm -f "$f.part"; say "해시 불일치: $EMBED_FILE. 다시 실행" "Hash mismatch: $EMBED_FILE. Run again" "ハッシュ不一致: ${EMBED_FILE}。再実行してください"; exit 1; }
    mv "$f.part" "$f"
  fi
  docker image inspect "$LLAMA_CPU_IMAGE" >/dev/null 2>&1 || docker pull -q "$LLAMA_CPU_IMAGE"
  put() { (umask 077; sed "$1" "$2" > "$2.new") && cat "$2.new" > "$2" && rm -f "$2.new"; }
  p=$(sed -n 's/^COMPOSE_PROFILES=//p' "$H/.env" | tail -1)
  [[ ,$p, == *,embed,* ]] || put "s/^COMPOSE_PROFILES=.*/COMPOSE_PROFILES=${p:+$p,}embed/" "$H/.env"
  if ! sed -n '/^embed:/,/^[^ ]/p' "$H/config/site.yaml" | grep -q 'enabled: true'; then
    put '/^embed:/,/^[^ ]/s/enabled: false/enabled: true/' "$H/config/site.yaml"; embed_new=1
    sed -n '/^embed:/,/^[^ ]/p' "$H/config/site.yaml" | grep -q 'enabled: true' || { say "$H/config/site.yaml 의 embed.enabled 를 true 로 직접 변경 필요" "Set embed.enabled to true in $H/config/site.yaml yourself" "$H/config/site.yaml の embed.enabled を true に直接変更してください"; exit 1; }
  fi
fi
say "[3/4] 이전 버전 노하우" "[3/4] Know-how from an older version" "[3/4] 以前のバージョンのノウハウ"
if [[ -s $H/key ]]; then say "  이미 설치됨. 건너뜀" "  Already installed. Skipped" "  インストール済み。省略"
elif docker container inspect "$old" >/dev/null 2>&1; then "$H/teamcode.sh" import-old "$old" ${OLD_DATA:+"$OLD_DATA"}
else say "  이전 DB 없음. 새로 시작" "  No older DB. Starting fresh" "  以前のDBなし。新規に開始"; fi
say "[4/4] 시작" "[4/4] Starting" "[4/4] 起動"; "$H/teamcode.sh" up
# Docker 종류에 따라 접속 주소가 다르게 보임. 이 PC 안에서만 열린 포트이므로 실제 보이는 주소를 허용 목록에 추가
web=http; [[ $(sed -n 's/^TEAMCODE_TLS=//p' "$H/.env" | tail -1) != on ]] || web=https       # 일반 접속으로 바꾼 PC 는 HTTPS
# teamcode:ignore cert-validation 이 PC 안의 주소에 응답 코드만 확인
code() { curl -sk -o /dev/null -w '%{http_code}' --noproxy '*' "$web://127.0.0.1:$port/"; }
if [[ $(code) == 403 ]]; then
  ip=$(docker logs --tail 20 "$(docker ps -q --filter "label=com.docker.compose.project=${TEAMCODE_PROJECT:-teamcode}" --filter label=com.docker.compose.service=proxy)" 2>&1 | grep ' 403 ' | tail -1 | grep -oE '([0-9]{1,3}\.){3}[0-9]{1,3}' | head -1)
  if [[ -n $ip ]] && grep -q '^TEAMCODE_BIND=127.0.0.1$' "$H/.env"; then say "접속 주소 추가: $ip" "Address added: $ip" "接続アドレスを追加: $ip"; (umask 077; sed "s#^\(TEAMCODE_VPN_NETWORKS=.*\)#\1,$ip/32#" "$H/.env" > "$H/.env.new"); cat "$H/.env.new" > "$H/.env"; rm -f "$H/.env.new"; "$H/teamcode.sh" up; fi
fi
[[ $(code) == 200 ]] || { say "웹 화면 접속 실패. 확인: $H/teamcode.sh logs proxy" "The web UI did not open. Check: $H/teamcode.sh logs proxy" "Web画面に接続できません。確認: $H/teamcode.sh logs proxy"; exit 1; }
if ((embed_new)); then say "기존 노하우·코드의 의미 검색 자료 생성" "Preparing semantic search for existing know-how and code" "既存のノウハウ・コードの意味検索データを作成"; "$H/teamcode.sh" admin reembed; "$H/teamcode.sh" admin index --full || say "  위 저장소를 제외하고 계속" "  Continuing without the repositories above" "  上のリポジトリを除いて続行"; fi
if ((mac)); then say "모델 서버와 함께 켜기: $H/mac/start-teamcode.command (터미널에서 실행)" "To start together with the model server: $H/mac/start-teamcode.command (run it in Terminal)" "モデルサーバーと一緒に起動: $H/mac/start-teamcode.command (ターミナルで実行)"; fi
# AI 가 연결되지 않으면 질문과 작업이 모두 실패하므로 설치 직후 선택 안내
if ! TEAMCODE_SHOW_LANG=ko "$H/teamcode.sh" status | grep -q '^메인 AI: 연결됨'; then
  echo; say "사용할 AI 연결 필요" "Connect an AI to use TeamCode" "使用するAIの接続が必要です"
  if [[ -t 0 && -t 1 ]]; then TEAMCODE_IN_SETUP=1 "$H/teamcode.sh" ai || true; else say "  $H/teamcode.sh ai 실행 → 로컬 AI, 클라우드 AI, OpenRouter, OpenAI 호환 API 중 선택" "  Run $H/teamcode.sh ai → choose a local AI, cloud AI, OpenRouter or an OpenAI-compatible API" "  $H/teamcode.sh ai を実行 → ローカルAI、クラウドAI、OpenRouter、OpenAI互換APIから選択"; fi
fi
x=$(sed -n 's/^  "version": "\(.*\)",$/\1/p' vscode-extension/package.json)
say "설치 완료. 확장 설치 파일: $root/vscode-extension/team-code-$x.vsix" "Installed. Extension file: $root/vscode-extension/team-code-$x.vsix" "インストール完了。拡張機能のファイル: $root/vscode-extension/team-code-$x.vsix"
"$H/teamcode.sh" web
