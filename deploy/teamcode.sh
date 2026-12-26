#!/usr/bin/env bash
# TeamCode 서버 관리 도구. 모든 서버 프로세스는 Docker 컨테이너로 실행.
#   setup --vpn <대역> --bind <VPN 주소> --name <도메인> [--profiles 목록]          최초 설정: VPN 전용 접속 (기본값, 인터넷 불필요)
#   setup --access direct --name <도메인 또는 IP> [--allow 대역] [--bind 주소]      최초 설정: 일반 접속 (VPN 없이 HTTPS)
#   setup --pc                                                                   최초 설정: 이 PC 안에서만 접속
#   access [vpn|direct|local] [옵션은 setup 과 동일]                               접속 방식 확인·변경
#   up | down | status | logs [서비스] | key                                      시작·중지·상태·기록·관리자 키
#   url                                                                          접속 주소
#   ai [명령...]                                                                 AI 연결: 로컬·클라우드·OpenRouter·OpenAI 호환 API 중 선택하는 메뉴. 명령 목록: ai --help
#   external [on|off]                                                            외부 AI 서비스로의 전송 허용 여부 (기본값 off)
#   admin <명령...>                                                              관리 명령 (user-add, repo-add 등). 목록: admin --help
#   add-repo <이름> <Git 주소 또는 이 서버의 폴더> [JDK] [브랜치]                  저장소 등록·갱신 + 색인 + 의존성 수집
#   git-user <이름>                                                              내부 Git 계정 생성 (프로필 git)
#   ide-add <사용자> [SSH 공개키 파일] | ide-off <사용자>                           개발서버 VS Code 추가·중지 (홈 폴더 유지)
#   backup [폴더] | restore <백업 폴더>                                           백업·복구
#   import-old [이전 DB 컨테이너] [이전 데이터 폴더]                               0.0.2 이하(aidev)의 노하우 가져오기. 이전 자료는 그대로 유지
#   upgrade <새 묶음 폴더> | rollback [--restore-db]                              업그레이드·직전 버전 복구
# 설치 폴더: TEAMCODE_HOME (기본값 서버 /srv/teamcode, --pc 는 ~/teamcode)
set -euo pipefail
here=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
# releases/<버전>/ 안에서 실행하면 그 상위가 설치 폴더
if [[ -z ${TEAMCODE_HOME:-} && $here == */releases/* ]]; then TEAMCODE_HOME=${here%/releases/*}; fi
[[ -n ${TEAMCODE_HOME:-} ]] || { [[ " $* " == *" --pc "* ]] && TEAMCODE_HOME=$HOME/teamcode || TEAMCODE_HOME=/srv/teamcode; }
export TEAMCODE_HOME COMPOSE_PROGRESS=${COMPOSE_PROGRESS:-quiet}; H=$TEAMCODE_HOME
die() { echo "오류: $*" >&2; exit 1; }
# macOS 기본 도구(bash 3.2, BSD sed·cp)와 Linux 에서 모두 동작하는 명령만 사용
command -v sha256sum >/dev/null || sha256sum() { shasum -a 256 "$@"; }
edit() { (umask 077; sed "$1" "$2" > "$2.new") && cat "$2.new" > "$2" && rm -f "$2.new"; }      # 권한을 유지한 채 파일 수정
[[ ${1:-} == setup || -z ${1:-} || -f $H/.env ]] || die "설정 없음: $H/.env. 먼저 setup 실행"

rel() { readlink -f "$H/current"; }
env_of() { sed -n "s/^$1=//p" "$H/.env" | tail -1; }
compose() {   # 현재 버전의 구성 + 개발자별 컨테이너
  local r=${R:-$(rel)} f=(); f=(-f "$r/compose.yaml"); [[ -f $H/ide.yaml ]] && f+=(-f "$H/ide.yaml")
  TEAMCODE_VERSION=$(cat "$r/VERSION") docker compose --env-file "$r/versions.env" --env-file "$H/.env" "${f[@]}" "$@"
}
admin() { compose exec -T gateway teamcode-admin "$@"; }
user() { local u=${TEAMCODE_USER:-$(env_of TEAMCODE_USER)}; echo "${u:-admin}"; }   # 관리자 키의 주인
url() { env_of TEAMCODE_PUBLIC_URL; }
place() {     # 이 폴더의 실행 파일을 releases/<버전> 으로 복사하고 현재 버전으로 지정
  local v; v=$(cat "$here/VERSION" 2>/dev/null || cat "$here/../VERSION")
  mkdir -p "$H/releases/$v"; [[ $here -ef $H/releases/$v ]] || cp "$here"/{compose.yaml,teamcode.sh,versions.env} "$H/releases/$v/"
  echo "$v" > "$H/releases/$v/VERSION"; ln -sfn "releases/$v" "$H/current"; ln -sfn current/teamcode.sh "$H/teamcode.sh"
}
load_images() { local f; [[ -d $1/manifest ]] || return 0; for f in "$1"/images/*.tar.gz; do [[ -f $f ]] || continue; echo "이미지 등록: $(basename "$f")"; gunzip -c "$f" | docker load -q; done; }
have_image() {
  local a b; a=$(docker image inspect -f '{{.Architecture}}' "teamcode-server:$1" 2>/dev/null) || die "이미지 없음: teamcode-server:$1. 묶음 폴더에서 실행하거나 scripts/build-images.sh 실행"
  b=$(docker version -f '{{.Server.Arch}}'); [[ $a == "$b" ]] || die "CPU 종류 불일치: 이미지 $a, 이 장비 $b. 같은 종류의 장비에서 이미지를 만들어야 함 (Apple Silicon Mac = arm64, 일반 서버·PC = amd64)"
}

ANY=0.0.0.0/0      # 일반 접속에서 --allow 를 생략한 경우: 모든 주소 허용. 컨테이너 접속은 IPv4 만 사용
# 접속 방식별 값 확인과 기본값 계산. 호출한 함수의 변수 mode nets bind name port 를 읽고 nets bind name tls pub 를 채움
#   vpn    VPN 주소로만 받고 VPN 대역만 허용 (기본값)
#   direct VPN 없이 접속. HTTPS 필수, 필요 시 --allow 로 대역 제한
#   local  이 PC 안에서만 접속. Docker 가 내부 접속을 브리지 주소로 바꾸므로 그 주소만 허용
access_values() {
  local n sub=$1
  case $mode in
    local) bind=${bind:-127.0.0.1} name=${name:-127.0.0.1} tls=off nets=${nets:-$sub.1/32,192.168.65.0/24} ;;
    vpn) tls=on
      [[ -n $nets && -n $bind && -n $name ]] || die "VPN 전용 접속 필수값: --vpn <VPN 대역> --bind <이 서버의 VPN 주소> --name <내부 도메인>. VPN 없이 접속하려면 --access direct"
      [[ $bind != 0.0.0.0 && $bind != :: ]] || die "VPN 전용 접속에서는 --bind 0.0.0.0 금지. VPN 으로 접속하는 주소만 지정. VPN 없이 접속하려면 --access direct"
      [[ ,$nets, != */0,* ]] || die "VPN 전용 접속에서는 전체 주소(/0) 허용 금지. VPN 없이 접속하려면 --access direct" ;;
    direct) tls=on bind=${bind:-0.0.0.0} nets=${nets:-$ANY}
      [[ -n $name ]] || die "일반 접속 필수값: --name <접속할 도메인 또는 IP>" ;;
    *) die "접속 방식 오류: $mode (vpn, direct, local 중 선택)" ;;
  esac
  [[ $name =~ ^[A-Za-z0-9.-]+$ ]] || die "--name 형식 오류: $name"
  [[ $bind =~ ^[0-9a-fA-F:.]+$ ]] || die "--bind 형식 오류: $bind"
  for n in ${nets//,/ }; do [[ $n =~ ^[0-9a-fA-F:.]+(/[0-9]{1,3})?$ ]] || die "대역 형식 오류: $n"; done
  if [[ $tls == on ]]; then pub=https://$name; [[ $port == 443 ]] || pub+=:$port; else pub=http://$name:$port; fi
}
is_ip() { [[ $1 =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]]; }
make_cert() {   # 임시 인증서. 조직·공인 인증서로 교체 전제. 사용: make_cert <이름> <주소>
  local san="DNS:$1"; ! is_ip "$1" || san="IP:$1"
  if is_ip "$2" && [[ $2 != 0.0.0.0 && $2 != "$1" ]]; then san+=",IP:$2"; fi
  openssl req -x509 -newkey rsa:2048 -nodes -days 825 -subj "/CN=$1" -addext "subjectAltName=$san" -keyout "$H/tls/server.key" -out "$H/tls/server.crt" 2>/dev/null
  echo "임시 인증서 생성: $H/tls. 조직 또는 공인 인증서로 교체 필요"
}
access_note() {
  [[ $1 == direct ]] || return 0
  echo "일반 접속: VPN 없이 접속 가능. 허용 대역 $2"
  if [[ $2 == "$ANY" ]]; then echo "주의: 이 서버에 도달할 수 있는 모든 곳에서 로그인 화면 접속 가능. 사내망 전용이면 --allow <대역> 지정, 인터넷 공개 시 신뢰할 수 있는 인증서 필수"; fi
}
access() {
  local mode=${1:-} nets="" bind="" name="" tls pub port old was; old=$(env_of TEAMCODE_ACCESS)
  [[ -n $old ]] || { [[ $(env_of TEAMCODE_TLS) == on ]] && old=vpn || old=local; }          # 0.1.0 이하에서 만든 설정
  if [[ -z $mode ]]; then echo "접속 방식: $old   받는 주소: $(env_of TEAMCODE_BIND)   허용 대역: $(env_of TEAMCODE_VPN_NETWORKS)   주소: $(url)"; return; fi
  shift
  while (($#)); do [[ $# -ge 2 ]] || die "값 없음: $1"
    case $1 in --vpn) [[ $mode == vpn ]] || die "--vpn 은 접속 방식 vpn 에서만 사용"; nets=$2;; --allow) [[ $mode == direct ]] || die "--allow 는 접속 방식 direct 에서만 사용"; nets=$2;;
      --bind) bind=$2;; --name) name=$2;; *) die "옵션 오류: $1";; esac; shift 2; done
  port=$(env_of TEAMCODE_PORT)
  if [[ -z $name && $mode != local && $old != local ]]; then name=$(url | sed -E 's#^https?://([^:/]+).*#\1#'); fi      # 생략 시 지금 쓰는 이름 유지
  access_values "$(env_of TEAMCODE_SUBNET)"
  if [[ $tls == on ]]; then
    if [[ ! -f $H/tls/server.crt ]]; then make_cert "$name" "$bind"
    elif ! openssl x509 -in "$H/tls/server.crt" -noout -text | grep -A1 'Subject Alternative Name' | grep -qE "(DNS|IP Address):${name//./\\.}(,|\$)"; then
      if [[ $(openssl x509 -in "$H/tls/server.crt" -noout -subject | sed 's/^subject= *//') == "$(openssl x509 -in "$H/tls/server.crt" -noout -issuer | sed 's/^issuer= *//')" ]]; then
        cp "$H/tls/server.crt" "$H/tls/server.crt.old"; cp "$H/tls/server.key" "$H/tls/server.key.old"; make_cert "$name" "$bind"
      else echo "주의: 지금 인증서에 $name 이름이 없을 수 있음. 확인: openssl x509 -in $H/tls/server.crt -noout -text"; fi
    fi
  fi
  was=$(url); set_env TEAMCODE_ACCESS "$mode"; set_env TEAMCODE_BIND "$bind"; set_env TEAMCODE_VPN_NETWORKS "$nets"; set_env TEAMCODE_TLS "$tls"; set_env TEAMCODE_PUBLIC_URL "$pub"
  access_note "$mode" "$nets"
  up; compose up -d --wait --no-deps --force-recreate proxy
  echo "접속 방식: $old → $mode. 주소: $pub"
  if [[ $was != "$pub" && -n $(compose ps -q git 2>/dev/null) ]]; then echo "내부 Git 주소도 변경됨. 개발자 PC의 git remote 주소 수정, 저장소마다 add-repo 재실행 필요"; fi
}
set_env() { if grep -q "^$1=" "$H/.env"; then edit "s|^$1=.*|$1=$2|" "$H/.env"; else echo "$1=$2" >> "$H/.env"; fi; }

setup() {
  local mode="" pc=0 nets="" bind="" name="" prof="" netopt="" tls pub
  while (($#)); do case $1 in --pc) pc=1; shift; continue;; esac
    [[ $# -ge 2 ]] || die "값 없음: $1"
    case $1 in --access) mode=$2;; --vpn|--allow) [[ -z $netopt ]] || die "--vpn 과 --allow 는 하나만 사용"; netopt=$1 nets=$2;; --bind) bind=$2;; --name) name=$2;; --profiles) prof=$2;; *) die "옵션 오류: $1";; esac; shift 2; done
  [[ $netopt != --vpn || $mode != direct ]] || die "--vpn 은 --access direct 와 함께 사용 불가. 대역 제한은 --allow"
  [[ $netopt != --allow || $mode == direct ]] || die "--allow 는 --access direct 와 함께 사용"
  if ((pc)); then [[ $mode != direct ]] || die "--pc 는 이 PC 전용. 설치 후 teamcode.sh access direct --name <이름> 으로 변경"; mode=local; else mode=${mode:-vpn}; [[ $mode != local ]] || die "이 PC 전용 설치는 --pc 사용"; fi
  docker compose version >/dev/null || die "Docker 와 Compose 플러그인 필요"
  local uid=${SUDO_UID:-$(id -u)} gid=${SUDO_GID:-$(id -g)}; [[ $uid != 0 ]] || die "일반 계정에서 sudo 로 실행 (root 직접 로그인 금지)"
  mkdir -p "$H"/{data,config,models/lora,tls,downloads,backups}
  if [[ ! -f $H/.env ]]; then
    local port=443 ide=8443
    if ((pc)); then port=${TEAMCODE_PORT:-18000} ide=${TEAMCODE_IDE_PORT:-18443}; else port=${TEAMCODE_PORT:-443} ide=${TEAMCODE_IDE_PORT:-8443}; fi
    access_values "${TEAMCODE_SUBNET:-172.31.240}"
    (umask 077; cat > "$H/.env" <<EOF
# TeamCode 설치 설정. 변경 후 teamcode.sh up 으로 적용
TEAMCODE_PROJECT=${TEAMCODE_PROJECT:-teamcode}
TEAMCODE_UID=$uid
TEAMCODE_GID=$gid
TEAMCODE_PUBLIC_URL=$pub
# 접속 방식: vpn(VPN 전용), direct(일반 접속), local(이 PC 전용). 변경은 teamcode.sh access 사용
TEAMCODE_ACCESS=$mode
# 클라이언트 접속 규칙: 이 주소로만 받고(BIND), 이 대역만 허용(VPN_NETWORKS, 일반 접속에서도 사용). 여러 대역은 쉼표로 구분
TEAMCODE_BIND=$bind
TEAMCODE_VPN_NETWORKS=$nets
TEAMCODE_TLS=$tls
TEAMCODE_PORT=$port
TEAMCODE_IDE_PORT=$ide
TEAMCODE_SSH_BASE=2200
# 기록과 야간 작업의 시간대
TEAMCODE_TZ=${TEAMCODE_TZ:-Asia/Seoul}
# 컨테이너 내부망. 사내 주소와 겹치면 변경
TEAMCODE_SUBNET=${TEAMCODE_SUBNET:-172.31.240}
TEAMCODE_DB_PASSWORD=$(openssl rand -hex 24)
# 모델: 이 서버의 컨테이너는 프로필 gpu. 다른 서버의 llama-server 는 주소와 키 입력
COMPOSE_PROFILES=$prof
TEAMCODE_LLM_URL=${TEAMCODE_LLM_URL:-http://llm:8080}
TEAMCODE_LLM_KEY=${TEAMCODE_LLM_KEY:-$(openssl rand -hex 24)}
TEAMCODE_EMBED_URL=${TEAMCODE_EMBED_URL:-http://embed:8080}
# 외부 AI 서비스로의 전송 허용: on | off. 변경은 teamcode.sh external 사용
TEAMCODE_EXTERNAL=off
CODE_MODEL=Qwen3.8-27B-UD-Q4_K_M.gguf
EMBED_MODEL=bge-m3-Q8_0.gguf
RERANK_MODEL=bge-reranker-v2-m3-Q8_0.gguf
CODE_GPU=0
SLOTS=5
CTX=327680
LORA_ARGS=
EOF
    printf '# 외부 AI 키. 비워 두고 teamcode.sh ai 로 등록하는 방식 권장. teamcode.sh external on 일 때만 사용\nOPENROUTER_API_KEY=\nOPENAI_API_KEY=\nANTHROPIC_API_KEY=\nGEMINI_API_KEY=\n# 메신저 토큰. site.yaml 의 messenger 설정과 함께 사용\nTELEGRAM_BOT_TOKEN=\nSLACK_BOT_TOKEN=\nSLACK_APP_TOKEN=\nMATTERMOST_URL=\nMATTERMOST_TOKEN=\n' > "$H/secrets.env"
    [[ -f $H/config/git-credentials ]] || : > "$H/config/git-credentials")
    if [[ ! -f $H/config/site.yaml ]]; then
      printf '# 이 설치의 설정. 기본값과 다르게 할 항목만 기록 → 업그레이드 후에도 유지\n# 전체 항목과 설명: teamcode.sh admin config-show\nembed:\n  enabled: %s\n' "$([[ ,$prof, == *,embed,* ]] && echo true || echo false)" > "$H/config/site.yaml"
    fi
    if [[ $tls == on && ! -f $H/tls/server.crt ]]; then make_cert "$name" "$bind"; fi
    access_note "$mode" "$nets"
    if [[ $(id -u) == 0 ]]; then chown -R "$uid:$gid" "$H"; fi
  else echo "기존 설정 유지: $H/.env. 접속 방식 변경은 teamcode.sh access 사용"; fi
  load_images "$here"
  local f; for f in "$here"/models/*.gguf; do [[ ! -f $f || -e $H/models/${f##*/} ]] || cp "$f" "$H/models/"; done
  place; have_image "$(cat "$(rel)/VERSION")"
  echo "설정 완료: $H (버전 $(cat "$(rel)/VERSION")). 다음: $H/teamcode.sh up"
}
secret_key() {    # 화면에서 등록한 AI 서비스 키를 암호화하는 값. 바꾸면 등록한 키를 모두 다시 입력해야 함
  grep -q '^TEAMCODE_SECRET_KEY=.' "$H/secrets.env" 2>/dev/null || printf '# AI 서비스 키 보관용 암호화 키. 변경·삭제 금지\nTEAMCODE_SECRET_KEY=%s\n' "$(openssl rand -hex 32)" >> "$H/secrets.env"
}
up() {
  secret_key
  compose up -d --wait --remove-orphans || { status; return 1; }
  if [[ ! -s $H/key ]]; then (umask 077; admin user-add "$(user)" --role admin | sed 's/.*: //' > "$H/key"); fi
  if [[ -n $(compose ps -q git 2>/dev/null) && ! -s $H/config/git-credentials ]]; then git_account teamcode --admin >/dev/null; fi
  status
}
git_account() {  # 내부 Git 계정 생성. teamcode 는 서버가 저장소를 읽는 계정
  local pw i; pw=$(openssl rand -hex 16)
  for i in $(seq 1 30); do compose exec -T git gitea admin user list >/dev/null 2>&1 && break; sleep 1; done
  compose exec -T git gitea admin user create --username "$1" --email "$1@teamcode.invalid" --password "$pw" --must-change-password="$([[ $1 == teamcode ]] && echo false || echo true)" "${@:2}" >/dev/null
  if [[ $1 == teamcode ]]; then (umask 077; echo "http://teamcode:$pw@git:3000" > "$H/config/git-credentials"); else echo "Git 계정: $1   임시 비밀번호: $pw   주소: $(url)/git/ (첫 로그인 때 변경)"; fi
}
status() {
  echo "버전: $(cat "$(rel)/VERSION")"; compose ps --format 'table {{.Service}}\t{{.Status}}'
  local h; h=$(compose exec -T gateway python -c 'import urllib.request as u,urllib.error as e
try: print(u.urlopen("http://127.0.0.1:8000/healthz").read().decode())
except e.HTTPError as x: print(x.read().decode())' 2>/dev/null || true)
  [[ $h == *'"db":true'* ]] && echo "DB: 정상" || echo "DB: 연결 안 됨"
  [[ $h == *'"model":true'* ]] && echo "메인 AI: 연결됨" || echo "메인 AI: 연결 안 됨. 사용할 AI 선택: $H/teamcode.sh ai"
  echo "주소: $(url)   관리자 키: $H/key 파일"
}
ai() {   # 서버에 설치된 명령줄 도구를 최초 관리자 키로 실행
  local tty=(); [[ -t 0 && -t 1 ]] || tty=(-T)
  [[ -s $H/key ]] || die "관리자 키 없음: $H/key. teamcode.sh up 먼저 실행"
  if (($# == 0)) && [[ -t 0 && -t 1 ]]; then ai_menu; return; fi
  TEAMCODE_KEY=$(cat "$H/key") compose exec ${tty[@]+"${tty[@]}"} -e TEAMCODE_URL=http://127.0.0.1:8000 -e TEAMCODE_KEY gateway teamcode ai "$@"
}
ai_menu() {
  local n
  ai status
  cat <<'EOF'

어떤 AI 에 연결할까요?
  1) 이 서버에 설치된 로컬 AI (기본 모델 서버)
  2) 다른 로컬 AI (Ollama, LM Studio, vLLM, llama.cpp, 사내 AI 서버)
  3) 클라우드 AI (Claude, OpenAI, Gemini)
  4) OpenRouter
  5) 그 밖의 OpenAI 호환 API (Open API)
  Enter) 그만두기 (나중에 teamcode.sh ai 또는 웹 화면의 AI 연결에서 선택)
EOF
  read -rp "번호: " n
  case $n in
    1) ai setup local ;;
    2) ai setup onprem ;;
    3|4|5) if [[ $(env_of TEAMCODE_EXTERNAL) != on ]]; then external on; fi
      case $n in 3) ai setup cloud ;; 4) ai setup openrouter ;; 5) ai setup compatible ;; esac ;;
    "") ;;
    *) die "목록의 번호 입력" ;;
  esac
}
external() {
  case ${1:-} in
    "") ;;
    on) confirm "외부 AI 서비스 사용 허용. 허용한 저장소의 지시, 코드, 노하우가 외부로 전송될 수 있음 (비밀번호·키는 가림 처리, 전송 내용은 기록)"; set_env TEAMCODE_EXTERNAL on; up ;;
    off) set_env TEAMCODE_EXTERNAL off; up ;;
    *) die "사용: teamcode.sh external [on|off]" ;;
  esac
  admin external-show
}
add_repo() {
  local name=${1:?저장소 이름} src=${2:?Git 주소} jdk=${3:-21} branch=${4:-} alias=() remote
  [[ $name =~ ^[A-Za-z0-9_][A-Za-z0-9._-]{0,99}$ ]] || die "저장소 이름: 영문·숫자·._- 만 사용, 100자 이내"
  [[ $src != -* ]] || die "Git 주소 형식 오류: $src"
  if [[ -d $src ]]; then       # 이 서버의 폴더: 컨테이너가 읽을 수 있는 곳에 사본 생성. 다시 실행하면 새 커밋 반영
    local dir copy; dir=$(git -C "$src" rev-parse --show-toplevel 2>/dev/null || realpath "$src"); copy=$H/data/local/$name.git
    if [[ -d $copy ]]; then git -C "$copy" fetch -q --prune origin; else mkdir -p "$H/data/local"; git clone -q --mirror "$dir" "$copy"; fi
    alias+=("$dir"); if remote=$(git -C "$dir" remote get-url origin 2>/dev/null); then alias+=("$remote"); fi
    src=/data/local/$name.git
  fi
  if [[ -z $branch ]]; then branch=$(compose exec -T gateway python -c 'import sys; from teamcode import gitops; print(gitops._git(["ls-remote", "--symref", "--", sys.argv[1], "HEAD"]))' "$src" | sed -n 's#^ref: refs/heads/\(.*\)\tHEAD#\1#p'); fi
  admin repo-add "$name" "$src" --branch "${branch:-main}" --jdk "$jdk" --users "$(user)"
  # 내부 이름(http://git:3000)으로 등록하면 개발자가 쓰는 공개 주소도 같은 저장소로 연결
  if [[ $src == http://git:3000/* ]]; then alias+=("$(url)/git/${src#http://git:3000/}"); fi
  ((${#alias[@]} == 0)) || admin repo-alias "$name" "${alias[@]}"
  admin index --repo "$name"; admin repo-warm "$name"
}
ide_add() {
  local u=${1:?사용자 이름} key=${2:-} n ip pw; [[ $u =~ ^[a-z][a-z0-9-]{0,30}$ ]] || die "사용자 이름: 영문 소문자, 숫자, - 만 가능"
  mkdir -p "$H/ide"; (umask 077; [[ -f $H/ide/$u.env ]] || echo "PASSWORD=$(openssl rand -hex 12)" > "$H/ide/$u.env"
    [[ -f $H/ide/$u.no ]] || { n=$(( $(cat "$H"/ide/*.no /dev/null 2>/dev/null | sort -n | tail -1 || true) + 1 )); ((n <= 62)) || die "개발서버 VS Code 최대 62명"; echo $n > "$H/ide/$u.no"; })
  touch "$H/ide/$u.on"; ide_file; compose up -d --wait "ide-$u"
  if [[ -n $key ]]; then compose exec -T "ide-$u" sh -c 'cat >> ~/.ssh/authorized_keys' < "$key"; fi
  n=$(cat "$H/ide/$u.no")
  echo "브라우저: $(ide_url)/$u/   비밀번호: $(sed 's/PASSWORD=//' "$H/ide/$u.env")"
  echo "설치된 VS Code(Remote-SSH): ssh -p $(($(env_of TEAMCODE_SSH_BASE) + n)) dev@$(url | sed -E 's#^https?://([^:/]+).*#\1#')   (공개키 등록 필요)"
}
ide_url() { url | sed -E "s#:[0-9]+\$##; s#\$#:$(env_of TEAMCODE_IDE_PORT)#"; }
ide_off() { local u=${1:?사용자 이름}; [[ -f $H/ide/$u.on ]] || die "실행 중인 개발자 환경 없음: $u"; compose rm -sf "ide-$u"; mv "$H/ide/$u.on" "$H/ide/$u.off"; ide_file; echo "중지 완료. 홈 폴더 볼륨 유지: 다시 켜기 ide-add $u"; }
ide_file() {  # 개발자별 컨테이너 구성 생성
  local f u n any=0 vols=""
  { echo "# teamcode.sh ide-add / ide-off 가 생성. 직접 수정 금지"; echo "services:"
    for f in "$H"/ide/*.on; do [[ -f $f ]] || continue; any=1; u=$(basename "$f" .on) n=$(cat "$H/ide/$(basename "$f" .on).no")
      vols+="  ide-$u: {}"$'\n'
      cat <<EOF
  ide-$u:
    image: teamcode-ide:\${TEAMCODE_VERSION}
    restart: unless-stopped
    init: true
    user: "1500:1500"
    env_file: ["\${TEAMCODE_HOME}/ide/$u.env"]
    environment: {HOME: /home/dev, TZ: "\${TEAMCODE_TZ:-Asia/Seoul}", TEAMCODE_URL: "http://gateway:8000", TEAMCODE_VPN_NETWORKS: "\${TEAMCODE_VPN_NETWORKS}"}
    volumes: ["ide-$u:/home/dev"]
    ports: ["\${TEAMCODE_BIND}:$(($(env_of TEAMCODE_SSH_BASE) + n)):2222"]
    networks: {front: {ipv4_address: "\${TEAMCODE_SUBNET}.$((128 + n))"}}
    cap_drop: [ALL]
    security_opt: ["no-new-privileges:true"]
    cpus: \${IDE_CPUS:-4}
    mem_limit: \${IDE_MEMORY:-8g}
    pids_limit: 2048
    healthcheck: {test: ["CMD", "curl", "-fs", "http://127.0.0.1:8080/healthz"], interval: 3s, retries: 40}
EOF
    done; echo "volumes:"; printf '%s' "$vols"; } > "$H/ide.yaml.new"
  if ((any)); then mv "$H/ide.yaml.new" "$H/ide.yaml"; else : > "$H/ide.yaml.new"; [[ ! -f $H/ide.yaml ]] || mv "$H/ide.yaml" "$H/ide.yaml.off"; fi
}
backup() {
  local d; d=${1:-$H/backups}; (umask 077; mkdir -p "$d"); d=$(cd "$d" && pwd)/$(date +%Y%m%d-%H%M%S); (umask 077; mkdir -p "$d")
  compose exec -T db pg_dump -U teamcode -Fc teamcode > "$d/db.dump"
  compose exec -T db pg_restore -l < "$d/db.dump" > /dev/null || die "DB 백업 확인 실패: $d"
  cp -r "$H/config" "$H/.env" "$H/secrets.env" "$H/tls" "$(rel)/VERSION" "$d/"; [[ ! -f $H/key ]] || cp "$H/key" "$d/"; cp -r "$H/models/lora" "$d/lora"
  [[ ! -d $H/ide ]] || cp -r "$H/ide" "$d/ide"
  if compose ps -q git 2>/dev/null | grep -q .; then     # 복사 중 변경 방지: Git 서버를 잠시 중지
    compose stop -t 20 git >/dev/null 2>&1
    compose run --rm -T --no-deps --entrypoint tar git -C / -czf - var/lib/gitea etc/gitea > "$d/git.tar.gz"; compose start git >/dev/null 2>&1
  fi
  echo "$d"
}
restore_db() {
  compose stop gateway worker scheduler messenger >/dev/null 2>&1 || true
  compose up -d --wait db >/dev/null 2>&1
  compose exec -T db psql -qU teamcode -d postgres -c "DROP DATABASE IF EXISTS teamcode WITH (FORCE)" -c "CREATE DATABASE teamcode"
  compose exec -T db pg_restore -U teamcode -d teamcode --no-owner --no-acl --exit-on-error < "$1"
}
import_old() {   # 이전 이름(aidev)의 DB 를 새 DB 로 복사한 뒤 구조 갱신
  local c=${1:-aidev-db-1} old=${2:-} u dump started=0 n
  docker container inspect "$c" >/dev/null 2>&1 || die "이전 DB 컨테이너 없음: $c. 확인: docker ps -a"
  [[ -n $old ]] || old=$(dirname "$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/var/lib/postgresql/data"}}{{.Source}}{{end}}{{end}}' "$c")")
  [[ -s $old/key ]] || die "이전 데이터 폴더의 key 파일 없음: $old. 사용: import-old $c <이전 데이터 폴더>"
  R=$(rel) compose up -d --wait db
  n=$(compose exec -T db psql -qAtU teamcode -d teamcode -c "SELECT to_regclass('memories') IS NOT NULL")
  if [[ $n == t ]]; then
    n=$(compose exec -T db psql -qAtU teamcode -d teamcode -c "SELECT (SELECT count(*) FROM memories) + (SELECT count(*) FROM sessions)" 2>/dev/null || echo 0)
    if ((n)); then confirm "새 DB에 이미 기록 ${n}건 있음. 백업 후 이전 DB 내용으로 교체"; echo "교체 전 상태 백업: $(backup)"; fi
  fi
  if [[ $(docker inspect -f '{{.State.Running}}' "$c") != true ]]; then docker start "$c" >/dev/null; started=1; fi
  u=$(docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$c" | sed -n 's/^POSTGRES_USER=//p')
  for _ in $(seq 30); do docker exec "$c" pg_isready -qh 127.0.0.1 -U "$u" && break; sleep 1; done
  mkdir -p "$H/backups"; dump=$H/backups/from-old-$(date +%Y%m%d-%H%M%S).dump
  (umask 077; docker exec "$c" pg_dump -U "$u" -Fc "$u" > "$dump") || die "이전 DB 읽기 실패"
  if ((started)); then docker stop "$c" >/dev/null; fi
  restore_db "$dump" || die "이전 DB 등록 실패. 이전 자료는 변경 없음"
  (umask 077; cat "$old/key" > "$H/key")                 # 이전 API 키 그대로 사용
  if [[ -d $old/repos ]]; then mkdir -p "$H/data/repos"; cp -rn "$old/repos/." "$H/data/repos/" 2>/dev/null || echo "경고: 저장소 사본 일부 복사 실패. add-repo 로 다시 생성"; fi
  up
  u=$(compose exec -T db psql -qAtU teamcode -d teamcode -c "SELECT name FROM users WHERE key_hash='$(tr -d '\n' < "$old/key" | sha256sum | cut -d' ' -f1)'")
  [[ -z $u ]] || { edit '/^TEAMCODE_USER=/d' "$H/.env"; echo "TEAMCODE_USER=$u" >> "$H/.env"; }
  echo "가져오기 완료: 노하우 $(compose exec -T db psql -qAtU teamcode -d teamcode -c "SELECT count(*) FROM memories")건, 이전 DB 사본 $dump"
  compose exec -T db psql -qAtF ' ' -U teamcode -d teamcode -c "SELECT '  새 커밋 반영 시: teamcode.sh add-repo', name, git_url, jdk FROM repos WHERE git_url LIKE '/%' AND git_url NOT LIKE '/data/%' AND folder_key IS NULL"
}
restore() {
  local d=${1:?백업 폴더}; [[ -f $d/db.dump ]] || die "DB 백업 없음: $d"
  confirm "현재 DB$([[ -f $d/git.tar.gz ]] && echo '와 Git 저장소')를 $d 내용으로 교체. 이후 기록은 사라짐"
  echo "교체 전 상태 백업: $(backup)"
  restore_db "$d/db.dump"
  if [[ -f $d/git.tar.gz ]]; then compose stop git >/dev/null 2>&1 || true; compose run --rm -T --no-deps --entrypoint tar git -C / -xzf - < "$d/git.tar.gz"; fi
  up; echo "복구 완료. 설정 파일은 바꾸지 않음. 필요 시 $d 에서 직접 복사"
}
confirm() { [[ ${TEAMCODE_YES:-} == 1 ]] && return; local a; read -rp "$1. 계속하려면 yes 입력: " a; [[ $a == yes ]] || die "취소"; }
upgrade() {
  local b new old saved prev=""; b=$(realpath "${1:?새 묶음 폴더}"); new=$(cat "$b/VERSION"); old=$(cat "$(rel)/VERSION")
  [[ $new != "$old" ]] || die "이미 같은 버전: $new"
  if [[ -f $b/verify.sh ]]; then "$b/verify.sh" ${TEAMCODE_PUBKEY:+"$TEAMCODE_PUBKEY"}; fi
  echo "[1/4] 이미지 등록"; load_images "$b"; have_image "$new"
  echo "[2/4] 백업"; saved=$(backup | tail -1); echo "  $saved"
  echo "[3/4] 전환: $old → $new"
  compose stop gateway worker scheduler messenger >/dev/null 2>&1
  mkdir -p "$H/releases/$new"; cp "$b"/{compose.yaml,teamcode.sh,versions.env,VERSION} "$H/releases/$new/"
  [[ ! -L $H/previous ]] || prev=$(readlink "$H/previous")
  ln -sfn "releases/$old" "$H/previous"; ln -sfn "releases/$new" "$H/current"
  echo "[4/4] 시작·확인"
  if ! up; then
    echo "새 버전 시작 실패. 이전 버전과 DB로 자동 복구" >&2
    compose logs --tail 30 migrate gateway worker >&2 || true
    ln -sfn "releases/$old" "$H/current"; rm -f "$H/previous"; [[ -z $prev ]] || ln -sfn "$prev" "$H/previous"
    restore_db "$saved/db.dump"; up || die "이전 버전 시작도 실패. DB 백업: $saved"; die "업그레이드 취소. $old 로 복구 완료"
  fi
  echo "$saved" > "$H/previous-backup"
  echo "업그레이드 완료: $old → $new. 문제 발견 시 teamcode.sh rollback"
}
older() { [[ $1 != "$2" && $(printf '%s\n' "$1" "$2" | sort -t. -k1,1n -k2,2n -k3,3n | head -1) == "$1" ]]; }
rollback() {
  [[ -L $H/previous ]] || die "직전 버전 없음"; local old; old=$(cat "$H/previous/VERSION"); have_image "$old"
  if [[ ${1:-} == --restore-db ]]; then
    confirm "$old 로 복구하고 DB도 업그레이드 직전으로 교체. 업그레이드 이후의 작업·노하우는 사라짐"
    echo "현재 상태 백업: $(backup)"
  else
    confirm "$old 로 복구. DB와 노하우는 현재 내용 유지"
    if older "$old" 0.1.0; then        # 0.0.5 이하는 AI 팀원을 구분하지 못해 AI 의 접속 키가 사람과 같은 권한을 갖게 됨
      admin ai-off-all || die "AI 팀원의 접속 키를 중지하지 못해 복구 중단. teamcode.sh up 으로 켠 뒤 다시 실행"
    fi
  fi
  compose stop gateway worker scheduler messenger >/dev/null 2>&1
  ln -sfn "releases/$old" "$H/current"; mv "$H/previous" "$H/rolled-back"
  if [[ ${1:-} == --restore-db ]]; then restore_db "$(cat "$H/previous-backup")/db.dump"; fi
  up; echo "복구 완료: $old"
}
c=${1:-}; [[ $# -gt 0 ]] && shift
case $c in
  setup|access|up|status|backup|restore|upgrade|rollback|admin|url|ai|external) "$c" "$@" ;;
  down) compose stop ;;                                 # 컨테이너만 중지. 데이터 유지
  logs) compose logs -f --tail 100 "$@" ;;
  key) cat "$H/key" ;;
  add-repo) add_repo "$@" ;;
  import-old) import_old "$@" ;;
  ide-add) ide_add "$@" ;;
  ide-off) ide_off "$@" ;;
  git-user) git_account "${1:?사용자 이름}" ;;
  *) sed -n '3,18p' "$0" | cut -c3-; exit 1 ;;
esac
