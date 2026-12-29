#!/usr/bin/env bash
# TeamCode 서버 관리 도구. 모든 서버 프로세스는 Docker 컨테이너로 실행.
#   setup --vpn <대역> --bind <VPN 주소> --name <도메인> [--profiles 목록]          최초 설정: VPN 전용 접속 (기본값, 인터넷 불필요)
#   setup --access direct --name <도메인 또는 IP> [--allow 대역] [--bind 주소]      최초 설정: 일반 접속 (VPN 없이 HTTPS)
#   setup --pc                                                                   최초 설정: 이 PC 안에서만 접속
#   access [vpn|direct|local] [옵션은 setup 과 동일]                               접속 방식 확인·변경
#   setup 의 추가 옵션 --git builtin | external | local:<폴더> | later                소스 저장소를 묻지 않고 지정
#   setup 의 추가 옵션 --install-git                                              이 장비에 git 이 없으면 묻지 않고 설치
#   up | down | status | logs [서비스] | key                                      시작·중지·상태·기록·관리자 키
#   url | web                                                                    접속 주소 | 웹 화면 주소·포트와 관리자 키 확인 방법
#   ai [명령...]                                                                 AI 연결: 로컬·클라우드·OpenRouter·OpenAI 호환 API 중 선택하는 메뉴. 명령 목록: ai --help
#   lang [ko|en|ja]                                                             기본 언어 확인·변경 (명령 출력, 알림, 자동 교훈). 설치 때 지정: setup --lang
#   git [install | builtin | external | local <폴더>]                             install: 이 장비에 git 프로그램 설치. 나머지는 소스 저장소: 내장 Git 서버 설치, 외부 Git 연결, 이 장비의 폴더 연결. 옵션이 없으면 현재 상태
#   repo                                                                         저장소 만들기·등록 메뉴 (웹 화면의 저장소 관리와 같은 기능)
#   external [on|off]                                                            외부 AI 서비스로의 전송 허용 여부 (기본값 off)
#   admin <명령...>                                                              관리 명령 (user-add, repo-add 등). 목록: admin --help
#   add-repo <이름> <Git 주소 또는 이 서버의 폴더> [JDK] [브랜치]                  저장소 등록·갱신 + 색인 + 의존성 수집 (자동화용)
#   git-user <이름>                                                              내부 Git 계정 생성 (프로필 git)
#   ide-add <사용자> [SSH 공개키 파일] | ide-off <사용자>                           개발서버 VS Code 추가·중지 (홈 폴더 유지)
#   backup [폴더] | restore <백업 폴더>                                           백업·복구
#   import-old [이전 DB 컨테이너] [이전 데이터 폴더]                               0.0.2 이하(aidev)의 노하우 가져오기. 이전 자료는 그대로 유지
#   update [--check] [--yes]                                                     PC 업데이트 (인터넷 필요): 새 버전 확인 → 내려받기 → 백업 → 교체, 실패 시 자동 복구. --check 는 확인만
#   upgrade <새 묶음 폴더> | rollback [--restore-db]                              업그레이드·직전 버전 복구
#   uninstall [--all] [--backup <폴더>]                                          삭제: 프로그램만 (노하우와 설정 유지). --all 은 노하우와 설정까지 모두
# 설치 폴더: TEAMCODE_HOME (기본값 서버 /srv/teamcode, --pc 는 ~/teamcode)
set -euo pipefail
here=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
# releases/<버전>/ 안에서 실행하면 그 상위가 설치 폴더
if [[ -z ${TEAMCODE_HOME:-} && $here == */releases/* ]]; then TEAMCODE_HOME=${here%/releases/*}; fi
[[ -n ${TEAMCODE_HOME:-} ]] || { [[ " $* " == *" --pc "* ]] && TEAMCODE_HOME=$HOME/teamcode || TEAMCODE_HOME=/srv/teamcode; }
export TEAMCODE_HOME COMPOSE_PROGRESS=${COMPOSE_PROGRESS:-quiet}; H=$TEAMCODE_HOME
# 화면 언어: --lang 옵션, 없으면 설정 파일의 TEAMCODE_LANG, 둘 다 없으면 한국어
L=$(sed -n 's/^TEAMCODE_LANG=//p' "$H/.env" 2>/dev/null | tail -1 || true); L=${TEAMCODE_SHOW_LANG:-$L}
[[ ${1:-} != setup ]] || for a in "$@"; do [[ ${was_lang:-} != 1 ]] || L=$a; [[ $a == --lang ]] && was_lang=1 || was_lang=0; done
say() { case $L in en) echo "${2:-$1}" ;; ja) echo "${3:-$1}" ;; *) echo "$1" ;; esac; }      # 한국어, 영어, 일본어 순서. 화면 언어 1개만 출력
die() { say "오류: $1" "Error: ${2:-$1}" "エラー: ${3:-$1}" >&2; exit 1; }
# macOS 기본 도구(bash 3.2, BSD sed·cp)와 Linux 에서 모두 동작하는 명령만 사용
command -v sha256sum >/dev/null || sha256sum() { shasum -a 256 "$@"; }
edit() { (umask 077; sed "$1" "$2" > "$2.new") && cat "$2.new" > "$2" && rm -f "$2.new"; }      # 권한을 유지한 채 파일 수정
[[ ${1:-} == setup || -z ${1:-} || -f $H/.env ]] || die "설정 없음: $H/.env. 먼저 setup 실행" "No settings: $H/.env. Run setup first" "設定なし: $H/.env。先に setup を実行してください"

rel() { readlink -f "$H/current"; }
env_of() { sed -n "s/^$1=//p" "$H/.env" | tail -1; }
compose() {   # 현재 버전의 구성 + 개발자별 컨테이너
  local r=${R:-$(rel)} f=(); f=(-f "$r/compose.yaml"); [[ -f $H/ide.yaml ]] && f+=(-f "$H/ide.yaml")
  TEAMCODE_LANG=$(env_of TEAMCODE_LANG) TEAMCODE_VERSION=$(cat "$r/VERSION") docker compose --env-file "$r/versions.env" --env-file "$H/.env" "${f[@]}" "$@"
}
admin() { compose exec -T -e TEAMCODE_LANG="${L:-ko}" gateway teamcode-admin "$@"; }
user() { local u=${TEAMCODE_USER:-$(env_of TEAMCODE_USER)}; echo "${u:-admin}"; }   # 관리자 키의 주인
url() { env_of TEAMCODE_PUBLIC_URL; }
place() {     # 이 폴더의 실행 파일을 releases/<버전> 으로 복사하고 현재 버전으로 지정
  local v; v=$(cat "$here/VERSION" 2>/dev/null || cat "$here/../VERSION")
  mkdir -p "$H/releases/$v"; [[ $here -ef $H/releases/$v ]] || cp "$here"/{compose.yaml,teamcode.sh,versions.env} "$H/releases/$v/"
  echo "$v" > "$H/releases/$v/VERSION"; ln -sfn "releases/$v" "$H/current"; ln -sfn current/teamcode.sh "$H/teamcode.sh"
}
load_images() { local f; [[ -d $1/manifest ]] || return 0; for f in "$1"/images/*.tar.gz; do [[ -f $f ]] || continue; say "이미지 등록: $(basename "$f")" "Loading image: $(basename "$f")" "イメージの登録: $(basename "$f")"; gunzip -c "$f" | docker load -q; done; }
have_image() {
  local a b; a=$(docker image inspect -f '{{.Architecture}}' "teamcode-server:$1" 2>/dev/null) || die "이미지 없음: teamcode-server:$1. 묶음 폴더에서 실행하거나 scripts/build-images.sh 실행" "Image missing: teamcode-server:$1. Run this from the bundle folder, or run scripts/build-images.sh" "イメージなし: teamcode-server:${1}。バンドルのフォルダーで実行するか scripts/build-images.sh を実行してください"
  b=$(docker version -f '{{.Server.Arch}}'); [[ $a == "$b" ]] || die "CPU 종류 불일치: 이미지 $a, 이 장비 $b. 같은 종류의 장비에서 이미지를 만들어야 함 (Apple Silicon Mac = arm64, 일반 서버·PC = amd64)" "CPU type mismatch: image $a, this machine $b. Build the images on the same type of machine (Apple Silicon Mac = arm64, ordinary servers and PCs = amd64)" "CPUの種類が不一致: イメージ $a, このマシン ${b}。同じ種類のマシンでイメージを作成してください (Apple Silicon Mac = arm64, 一般のサーバー・PC = amd64)"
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
      [[ -n $nets && -n $bind && -n $name ]] || die "VPN 전용 접속 필수값: --vpn <VPN 대역> --bind <이 서버의 VPN 주소> --name <내부 도메인>. VPN 없이 접속하려면 --access direct" "VPN-only access needs --vpn <VPN range> --bind <VPN address of this server> --name <internal domain>. To connect without a VPN: --access direct" "VPN専用接続の必須値: --vpn <VPNアドレス帯> --bind <このサーバーのVPNアドレス> --name <内部ドメイン>。VPNなしで接続する場合は --access direct"
      [[ $bind != 0.0.0.0 && $bind != :: ]] || die "VPN 전용 접속에서는 --bind 0.0.0.0 금지. VPN 으로 접속하는 주소만 지정. VPN 없이 접속하려면 --access direct" "--bind 0.0.0.0 is not allowed with VPN-only access. Give only the address reached through the VPN. To connect without a VPN: --access direct" "VPN専用接続では --bind 0.0.0.0 は禁止です。VPNで接続するアドレスだけを指定してください。VPNなしで接続する場合は --access direct"
      [[ ,$nets, != */0,* ]] || die "VPN 전용 접속에서는 전체 주소(/0) 허용 금지. VPN 없이 접속하려면 --access direct" "VPN-only access cannot allow every address (/0). To connect without a VPN: --access direct" "VPN専用接続では全アドレス (/0) の許可は禁止です。VPNなしで接続する場合は --access direct" ;;
    direct) tls=on bind=${bind:-0.0.0.0} nets=${nets:-$ANY}
      [[ -n $name ]] || die "일반 접속 필수값: --name <접속할 도메인 또는 IP>" "Normal access needs --name <domain or IP people connect to>" "一般接続の必須値: --name <接続先のドメインまたはIP>" ;;
    *) die "접속 방식 오류: $mode (vpn, direct, local 중 선택)" "Unknown access mode: $mode (choose vpn, direct or local)" "接続方式のエラー: $mode (vpn, direct, local から選択)" ;;
  esac
  [[ $name =~ ^[A-Za-z0-9.-]+$ ]] || die "--name 형식 오류: $name" "Invalid --name: $name" "--name の形式エラー: $name"
  [[ $bind =~ ^[0-9a-fA-F:.]+$ ]] || die "--bind 형식 오류: $bind" "Invalid --bind: $bind" "--bind の形式エラー: $bind"
  for n in ${nets//,/ }; do [[ $n =~ ^[0-9a-fA-F:.]+(/[0-9]{1,3})?$ ]] || die "대역 형식 오류: $n" "Invalid address range: $n" "アドレス帯の形式エラー: $n"; done
  if [[ $tls == on ]]; then pub=https://$name; [[ $port == 443 ]] || pub+=:$port; else pub=http://$name:$port; fi
}
is_ip() { [[ $1 =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]]; }
make_cert() {   # 임시 인증서. 조직·공인 인증서로 교체 전제. 사용: make_cert <이름> <주소>
  local san="DNS:$1"; ! is_ip "$1" || san="IP:$1"
  if is_ip "$2" && [[ $2 != 0.0.0.0 && $2 != "$1" ]]; then san+=",IP:$2"; fi
  openssl req -x509 -newkey rsa:2048 -nodes -days 825 -subj "/CN=$1" -addext "subjectAltName=$san" -keyout "$H/tls/server.key" -out "$H/tls/server.crt" 2>/dev/null
  say "임시 인증서 생성: $H/tls. 조직 또는 공인 인증서로 교체 필요" "Temporary certificate created: $H/tls. Replace it with one from your organization or a public authority" "仮の証明書を作成: $H/tls。組織または公的な認証局の証明書に交換してください"
}
access_note() {
  [[ $1 == direct ]] || return 0
  say "일반 접속: VPN 없이 접속 가능. 허용 대역 $2" "Normal access: clients connect without a VPN. Allowed range $2" "一般接続: VPNなしで接続できます。許可するアドレス帯 $2"
  if [[ $2 == "$ANY" ]]; then say "주의: 이 서버에 도달할 수 있는 모든 곳에서 로그인 화면 접속 가능. 사내망 전용이면 --allow <대역> 지정, 인터넷 공개 시 신뢰할 수 있는 인증서 필수" "Warning: anyone who can reach this server can open the sign-in page. For an internal network, set --allow <range>. If it is open to the internet, a trusted certificate is required" "注意: このサーバーに到達できるすべての場所からログイン画面に接続できます。社内ネットワーク専用なら --allow <アドレス帯> を指定し、インターネットに公開する場合は信頼できる証明書が必須です"; fi
}
access() {
  local mode=${1:-} nets="" bind="" name="" tls pub port old was; old=$(env_of TEAMCODE_ACCESS)
  [[ -n $old ]] || { [[ $(env_of TEAMCODE_TLS) == on ]] && old=vpn || old=local; }          # 0.1.0 이하에서 만든 설정
  if [[ -z $mode ]]; then say "접속 방식: $old   받는 주소: $(env_of TEAMCODE_BIND)   허용 대역: $(env_of TEAMCODE_VPN_NETWORKS)   주소: $(url)" "Access: $old   listening on: $(env_of TEAMCODE_BIND)   allowed range: $(env_of TEAMCODE_VPN_NETWORKS)   address: $(url)" "接続方式: $old   受付アドレス: $(env_of TEAMCODE_BIND)   許可するアドレス帯: $(env_of TEAMCODE_VPN_NETWORKS)   アドレス: $(url)"; return; fi
  shift
  while (($#)); do [[ $# -ge 2 ]] || die "값 없음: $1" "Missing value: $1" "値なし: $1"
    case $1 in --vpn) [[ $mode == vpn ]] || die "--vpn 은 접속 방식 vpn 에서만 사용" "--vpn works only with access mode vpn" "--vpn は接続方式 vpn でのみ使用できます"; nets=$2;; --allow) [[ $mode == direct ]] || die "--allow 는 접속 방식 direct 에서만 사용" "--allow works only with access mode direct" "--allow は接続方式 direct でのみ使用できます"; nets=$2;;
      --bind) bind=$2;; --name) name=$2;; *) die "옵션 오류: $1" "Unknown option: $1" "オプションのエラー: $1";; esac; shift 2; done
  port=$(env_of TEAMCODE_PORT)
  if [[ -z $name && $mode != local && $old != local ]]; then name=$(url | sed -E 's#^https?://([^:/]+).*#\1#'); fi      # 생략 시 지금 쓰는 이름 유지
  access_values "$(env_of TEAMCODE_SUBNET)"
  if [[ $tls == on ]]; then
    if [[ ! -f $H/tls/server.crt ]]; then make_cert "$name" "$bind"
    elif ! openssl x509 -in "$H/tls/server.crt" -noout -text | grep -A1 'Subject Alternative Name' | grep -qE "(DNS|IP Address):${name//./\\.}(,|\$)"; then
      if [[ $(openssl x509 -in "$H/tls/server.crt" -noout -subject | sed 's/^subject= *//') == "$(openssl x509 -in "$H/tls/server.crt" -noout -issuer | sed 's/^issuer= *//')" ]]; then
        cp "$H/tls/server.crt" "$H/tls/server.crt.old"; cp "$H/tls/server.key" "$H/tls/server.key.old"; make_cert "$name" "$bind"
      else say "주의: 지금 인증서에 $name 이름이 없을 수 있음. 확인: openssl x509 -in $H/tls/server.crt -noout -text" "Warning: the current certificate may not include the name $name. Check: openssl x509 -in $H/tls/server.crt -noout -text" "注意: 現在の証明書に $name の名前がない可能性があります。確認: openssl x509 -in $H/tls/server.crt -noout -text"; fi
    fi
  fi
  was=$(url); set_env TEAMCODE_ACCESS "$mode"; set_env TEAMCODE_BIND "$bind"; set_env TEAMCODE_VPN_NETWORKS "$nets"; set_env TEAMCODE_TLS "$tls"; set_env TEAMCODE_PUBLIC_URL "$pub"
  access_note "$mode" "$nets"
  up; compose up -d --wait --no-deps --force-recreate proxy
  say "접속 방식: $old → $mode. 주소: $pub" "Access: $old → $mode. Address: $pub" "接続方式: $old → ${mode}。アドレス: $pub"
  if [[ $was != "$pub" && -n $(compose ps -q git 2>/dev/null) ]]; then say "내부 Git 주소도 변경됨. 개발자 PC의 git remote 주소 수정, 저장소마다 add-repo 재실행 필요" "The built-in Git address changed too. Update the git remote on developers' PCs and run add-repo again for each repository" "内蔵Gitのアドレスも変わりました。開発者PCの git remote を修正し、リポジトリごとに add-repo を再実行してください"; fi
}
set_env() { if grep -q "^$1=" "$H/.env"; then edit "s|^$1=.*|$1=$2|" "$H/.env"; else echo "$1=$2" >> "$H/.env"; fi; }

# ── 이 장비의 git 프로그램 확인과 설치. 서버는 컨테이너 안의 git 을 쓰므로 없어도 동작. 저장소를 내려받고 커밋·push 하는 데 필요 ──
yes_no() { local a; [[ ${INSTALL_GIT:-} != 1 ]] || return 0; [[ -t 0 && -t 1 ]] || return 1; read -rp "$(say "$1 (y/n)" "$2 (y/n)" "$3 (y/n)"): " a || a=""; [[ $a == [yY]* ]]; }
root_run() { if [[ $(id -u) == 0 ]]; then "$@"; else sudo "$@"; fi; }
mac_git() { [[ -x $(command -v brew 2>/dev/null || true) && -x $(brew --prefix 2>/dev/null)/bin/git ]] || xcode-select -p >/dev/null 2>&1; }      # /usr/bin/git 은 개발자 도구가 없으면 설치 창만 띄우는 껍데기
here_git() { command -v git >/dev/null 2>&1 && { [[ $(uname) != Darwin ]] || mac_git; }; }
win_run() { (cd /mnt/c 2>/dev/null && timeout "${WIN_WAIT:-20}" cmd.exe /d /c "$@" 2>/dev/null </dev/null | tr -d '\r'); }      # WSL 에서 Windows 명령 실행
win_git() { local p; win_run git --version | grep '^git version' && return; for p in "/mnt/c/Program Files/Git/cmd/git.exe" /mnt/c/Users/*/AppData/Local/Programs/Git/cmd/git.exe; do [[ ! -f $p ]] || { "$p" --version | tr -d '\r'; return; }; done; return 1; }      # 방금 설치하면 PATH 에는 아직 없음
get_git() {      # 운영체제의 공식 설치 방법 사용
  if [[ $(uname) == Darwin ]]; then
    if command -v brew >/dev/null 2>&1; then brew install git
    else xcode-select --install 2>/dev/null || true
      say "  화면에 뜬 Apple 개발자 도구 설치 창에서 '설치' 선택. 몇 분 걸림" "  Choose Install in the Apple developer tools window on your screen. It takes a few minutes" "  画面に表示された Apple デベロッパツールのウィンドウで「インストール」を選択してください。数分かかります"
      [[ ! -t 0 ]] || read -rp "$(say "  설치가 끝나면 Enter" "  Press Enter when it has finished" "  完了したら Enter"): " _ || true; fi
  elif command -v apt-get >/dev/null 2>&1; then root_run apt-get update -q || true; root_run env DEBIAN_FRONTEND=noninteractive apt-get install -y -q git
  elif command -v dnf >/dev/null 2>&1; then root_run dnf install -y -q git
  else return 1; fi
}
host_git() {      # 1번째 값 force: 이전에 설치하지 않기로 했어도 다시 질문
  local v skip; skip=$(env_of TEAMCODE_HOST_GIT); [[ ${1:-} != force ]] || skip=""
  if here_git; then say "이 장비의 git: $(git --version) ($(command -v git))" "Git on this machine: $(git --version) ($(command -v git))" "このマシンの git: $(git --version) ($(command -v git))"
  elif [[ $skip != skip ]]; then
    say "이 장비에 git 없음. 저장소를 내려받고 커밋·push 하는 데 필요" "Git is not installed on this machine. You need it to clone, commit and push" "このマシンに git がありません。clone、commit、push に必要です"
    if yes_no "git 을 지금 설치할까요?" "Install Git now?" "git を今インストールしますか?"; then
      if get_git && here_git; then say "git 설치 완료: $(git --version)" "Git installed: $(git --version)" "git をインストールしました: $(git --version)"
      else say "git 을 설치하지 못함. 인터넷 연결과 관리자 권한 확인 후 다시 실행: $H/teamcode.sh git install. 나머지 설치는 계속 진행" "Git could not be installed. Check the internet connection and administrator rights, then run $H/teamcode.sh git install. The rest of the installation continues" "git をインストールできませんでした。インターネット接続と管理者権限を確認し、$H/teamcode.sh git install を実行してください。残りのインストールは続行します"; fi
    elif [[ -t 0 && -t 1 ]]; then skip=skip; fi
    [[ $skip == skip ]] || skip=""; fi
  # Windows 의 VS Code 는 WSL 이 아니라 Windows 에 설치된 git 을 사용
  if command -v cmd.exe >/dev/null 2>&1 && [[ -d /mnt/c ]]; then
    if v=$(win_git); then say "Windows 의 git: $v" "Git on Windows: $v" "Windows の git: $v"
    elif [[ $skip != skip ]]; then
      say "Windows 에 git 없음. Windows 에서 연 VS Code 로 커밋·push 하는 데 필요 (WSL 의 git 과 별개)" "Git is not installed on Windows. VS Code opened on Windows needs it to commit and push (it does not use the Git in WSL)" "Windows に git がありません。Windows で開いた VS Code で commit、push するのに必要です (WSL の git とは別です)"
      if yes_no "Windows 용 git 을 지금 설치할까요? 권한 확인 창이 뜨면 '예' 선택" "Install Git for Windows now? Choose Yes if a permission window appears" "Windows 用の git を今インストールしますか? 許可の確認が表示されたら「はい」を選択してください"; then
        WIN_WAIT=900 win_run winget install --id Git.Git -e --source winget --accept-package-agreements --accept-source-agreements | tail -3 || true
        if v=$(win_git); then say "Windows 용 git 설치 완료: $v. 열려 있는 VS Code 는 다시 시작" "Git for Windows installed: $v. Restart VS Code if it is open" "Windows 用の git をインストールしました: $v。開いている VS Code は再起動してください"
        else say "Windows 용 git 을 설치하지 못함. 직접 설치: https://git-scm.com/download/win" "Git for Windows could not be installed. Install it yourself: https://git-scm.com/download/win" "Windows 用の git をインストールできませんでした。手動でインストールしてください: https://git-scm.com/download/win"; fi
      elif [[ -t 0 && -t 1 ]]; then skip=skip; fi
    fi
  fi
  if [[ $skip == skip ]]; then set_env TEAMCODE_HOST_GIT skip; say "git 설치 생략. 나중에 설치: $H/teamcode.sh git install" "Git installation skipped. To install later: $H/teamcode.sh git install" "git のインストールを省略しました。後でインストール: $H/teamcode.sh git install"; fi
}

# ── 소스 저장소: 내장 Git 설치 / 외부 Git 연결 / 이 장비의 폴더 ──
GITWAY="" GITDIR=""      # ask_git, git_way 의 결과
git_folder() {   # 등록할 수 있는 폴더인지 확인. 결과: GITDIR
  local d=$1 home=$HOME; [[ -z ${SUDO_USER:-} ]] || home=$(eval echo "~$(printf %q "$SUDO_USER")")
  [[ $d != "~" && $d != "~/"* ]] || d=$home${d#"~"}
  [[ -d $d ]] || return 1
  d=$(cd "$d" && pwd -P); [[ $d != / && ! $d =~ [\"\'\$:\`\|\&#\\] ]] || return 1; GITDIR=$d      # 설정 파일과 Docker 연결에 쓸 수 없는 글자 제외
}
ask_git() {
  local a d
  case $L in en) cat <<'EOF' ;;

Which Git will hold your source code?
  1) Install a Git server together with TeamCode (built-in Git)
  2) Connect to a Git you already use (GitHub, GitLab, Bitbucket, in-house Git)
  3) Use Git repositories in a folder on this machine
  Enter) Decide later (Repositories in the web UI, or teamcode.sh git)
EOF
    ja) cat <<'EOF' ;;

ソースコードを置くGitはどれにしますか?
  1) TeamCodeと一緒にGitサーバーをインストール (内蔵Git)
  2) 既に使っているGitに接続 (GitHub, GitLab, Bitbucket, 社内Git)
  3) このマシンのフォルダーにあるGitリポジトリを使用
  Enter) 後で決める (Web画面の「リポジトリ管理」または teamcode.sh git)
EOF
    *) cat <<'EOF' ;;

소스 코드를 둘 Git 은 어떻게 할까요?
  1) TeamCode 와 함께 Git 서버 설치 (내장 Git)
  2) 이미 사용 중인 Git 에 연결 (GitHub, GitLab, Bitbucket, 사내 Git)
  3) 이 장비의 폴더에 있는 Git 저장소 사용
  Enter) 나중에 결정 (웹 화면의 저장소 관리 또는 teamcode.sh git)
EOF
  esac
  while :; do
    read -rp "$(say "번호" "Number" "番号"): " a || a=""
    case $a in 1) GITWAY=builtin ;; 2) GITWAY=external ;; "") GITWAY=later ;;
      3) read -rp "$(say "저장소가 들어 있는 폴더 (예: ~/projects)" "Folder that contains the repositories (e.g. ~/projects)" "リポジトリが入っているフォルダー (例: ~/projects)"): " d || d=""
        git_folder "$d" || { say "폴더 없음 또는 사용할 수 없는 이름: $d" "No such folder, or the name cannot be used: $d" "フォルダーがないか、使用できない名前です: $d"; continue; }; GITWAY=local ;;
      *) say "목록의 번호 입력" "Enter a number from the list" "一覧の番号を入力してください"; continue ;; esac
    return 0
  done
}
git_save() {   # 선택 내용을 .env 에 기록
  set_env TEAMCODE_GIT "$GITWAY"
  [[ $GITWAY != local ]] || set_env TEAMCODE_LOCAL_GIT "$GITDIR"
  [[ $GITWAY != builtin ]] || git_on
}
has_git() { [[ ,$(env_of COMPOSE_PROFILES), == *,git,* ]]; }
git_on() { local p; p=$(env_of COMPOSE_PROFILES); has_git || set_env COMPOSE_PROFILES "${p:+$p,}git"; }      # 내장 Git 서버도 함께 실행
git_next() {   # 서버를 켠 뒤: 고른 방식에 맞춰 저장소 만들기·등록까지 진행. 화면이 없으면 안내만 출력
  local way n; way=$(env_of TEAMCODE_GIT)
  if [[ $way == builtin ]]; then
    say "내장 Git 주소: $(url)/git/" "Built-in Git address: $(url)/git/" "内蔵Gitのアドレス: $(url)/git/"
    if [[ -t 0 && -t 1 ]]; then
      read -rp "$(say "관리자($(user))가 clone·push 에 쓸 Git 계정 이름 (영문, 예: $(user). 다른 팀원의 계정은 나중에 웹에서. Enter: 나중에)" "Git account name for the administrator ($(user)) to clone and push (letters, e.g. $(user). Create accounts for others later in the web UI. Enter: later)" "管理者($(user))が clone・push に使うGitアカウント名 (英字、例: $(user)。ほかのメンバーのアカウントは後でWeb画面で作成。Enter: 後で)"): " n || n=""
      [[ -z $n ]] || admin git-link "$(user)" "$n" || true
      repo || true
    fi
  elif [[ $way == external ]]; then
    if [[ -t 0 && -t 1 ]]; then repo connect || true; fi
  elif [[ $way == local ]]; then
    if [[ -t 0 && -t 1 ]]; then repo || true; fi
  else return 0; fi
  say "저장소 추가: 웹 화면 → 저장소 관리, 또는 $H/teamcode.sh repo" "To add repositories: Repositories in the web UI, or $H/teamcode.sh repo" "リポジトリの追加: Web画面の「リポジトリ管理」、または $H/teamcode.sh repo"
}
git_way() {
  case ${1:-} in
    "") say "소스 저장소: 내장 Git $([[ ,$(env_of COMPOSE_PROFILES), == *,git,* ]] && echo "설치됨 $(url)/git/" || echo "없음"), 연결한 폴더 $(local_dir)" "Source repositories: built-in Git $([[ ,$(env_of COMPOSE_PROFILES), == *,git,* ]] && echo "installed $(url)/git/" || echo "not installed"), connected folder $(local_dir)" "ソースのリポジトリ: 内蔵Git $([[ ,$(env_of COMPOSE_PROFILES), == *,git,* ]] && echo "インストール済み $(url)/git/" || echo "なし")、接続したフォルダー $(local_dir)"
      say "변경: teamcode.sh git install | builtin | external | local <폴더>" "To change: teamcode.sh git install | builtin | external | local <folder>" "変更: teamcode.sh git install | builtin | external | local <フォルダー>"; return ;;
    install) INSTALL_GIT=1 host_git force; return ;;
    builtin|external) GITWAY=$1 ;;
    local) git_folder "${2:-}" || die "폴더 없음 또는 사용할 수 없는 이름: ${2:-}. 사용: teamcode.sh git local <폴더>" "No such folder, or the name cannot be used: ${2:-}. Usage: teamcode.sh git local <folder>" "フォルダーがないか、使用できない名前です: ${2:-}。使い方: teamcode.sh git local <フォルダー>"; GITWAY=local ;;
    *) die "사용: teamcode.sh git [install | builtin | external | local <폴더>]" "Usage: teamcode.sh git [install | builtin | external | local <folder>]" "使い方: teamcode.sh git [install | builtin | external | local <フォルダー>]" ;;
  esac
  git_save; up; git_next
}
local_dir() { local d; d=$(env_of TEAMCODE_LOCAL_GIT); echo "${d:-$H/repos}"; }
repo() {   # 저장소 만들기·등록 메뉴. 1번째 값 connect: 이미 있는 저장소만 연결
  local a; [[ -t 0 && -t 1 ]] || die "터미널에서 직접 실행 필요" "Run this in a terminal" "ターミナルで直接実行してください"
  if ! has_git && [[ ${1:-} != connect ]]; then
    case $L in en) printf '\nWhat do you want to do?\n  1) Connect a Git repository that already exists\n  2) Create a new repository, or upload a folder that only has source code (also installs the built-in Git server)\n' ;;
      ja) printf '\n何をしますか?\n  1) 既にあるGitリポジトリに接続\n  2) 新しいリポジトリを作成、またはソースだけのフォルダーをアップロード (内蔵Gitサーバーもインストール)\n' ;;
      *) printf '\n무엇을 할까요?\n  1) 이미 있는 Git 저장소 연결\n  2) 새 저장소 만들기, 또는 소스만 있는 폴더 올리기 (내장 Git 서버도 함께 설치)\n' ;; esac
    read -rp "$(say "번호 (Enter: 그만두기)" "Number (Enter: cancel)" "番号 (Enter: やめる)"): " a || a=""
    case $a in 1) ;; 2) say "내장 Git 서버 설치 중" "Installing the built-in Git server" "内蔵Gitサーバーをインストール中"; git_on; up ;; *) return 0 ;; esac
  fi
  compose exec -e TEAMCODE_LANG="${L:-ko}" gateway teamcode-admin repo-menu --user "$(user)"
}

setup() {
  local mode="" lang="" pc=0 nets="" bind="" name="" prof="" netopt="" gitopt="" tls pub
  while (($#)); do case $1 in --pc) pc=1; shift; continue;; --install-git) INSTALL_GIT=1; shift; continue;; esac
    [[ $# -ge 2 ]] || die "값 없음: $1" "Missing value: $1" "値なし: $1"
    case $1 in --access) mode=$2;; --vpn|--allow) [[ -z $netopt ]] || die "--vpn 과 --allow 는 하나만 사용" "Use only one of --vpn and --allow" "--vpn と --allow はどちらか1つだけ使用してください"; netopt=$1 nets=$2;; --bind) bind=$2;; --name) name=$2;; --profiles) prof=$2;; --lang) lang=$2;; --git) gitopt=$2;; *) die "옵션 오류: $1" "Unknown option: $1" "オプションのエラー: $1";; esac; shift 2; done
  case $gitopt in ""|builtin|external|later) GITWAY=$gitopt ;; local:*) git_folder "${gitopt#local:}" || die "폴더 없음 또는 사용할 수 없는 이름: ${gitopt#local:}" "No such folder, or the name cannot be used: ${gitopt#local:}" "フォルダーがないか、使用できない名前です: ${gitopt#local:}"; GITWAY=local ;;
    *) die "--git 값: builtin, external, local:<폴더>, later 중 선택" "--git must be builtin, external, local:<folder> or later" "--git の値: builtin, external, local:<フォルダー>, later から選択" ;; esac
  [[ $netopt != --vpn || $mode != direct ]] || die "--vpn 은 --access direct 와 함께 사용 불가. 대역 제한은 --allow" "--vpn cannot be used with --access direct. To limit the range, use --allow" "--vpn は --access direct と一緒に使えません。アドレス帯の制限は --allow"
  [[ $netopt != --allow || $mode == direct ]] || die "--allow 는 --access direct 와 함께 사용" "Use --allow together with --access direct" "--allow は --access direct と一緒に使用してください"
  if ((pc)); then [[ $mode != direct ]] || die "--pc 는 이 PC 전용. 설치 후 teamcode.sh access direct --name <이름> 으로 변경" "--pc is for this PC only. After installing, change it with teamcode.sh access direct --name <name>" "--pc はこのPC専用です。インストール後に teamcode.sh access direct --name <名前> で変更してください"; mode=local; else mode=${mode:-vpn}; [[ $mode != local ]] || die "이 PC 전용 설치는 --pc 사용" "To install for this PC only, use --pc" "このPC専用のインストールには --pc を使用してください"; fi
  if [[ -n $lang ]]; then known_lang "$lang"; elif [[ ! -f $H/.env && -t 0 && -t 1 ]]; then lang=$(ask_lang); L=$lang; fi
  docker compose version >/dev/null || die "Docker 와 Compose 플러그인 필요" "Docker and the Compose plugin are required" "Docker と Compose プラグインが必要です"
  local uid=${SUDO_UID:-$(id -u)} gid=${SUDO_GID:-$(id -g)}; [[ $uid != 0 ]] || die "일반 계정에서 sudo 로 실행 (root 직접 로그인 금지)" "Run with sudo from a normal account (do not log in as root)" "一般アカウントから sudo で実行してください (root での直接ログインは禁止)"
  mkdir -p "$H"/{data,config,models/lora,tls,downloads,backups}
  if [[ ! -f $H/.env ]]; then
    local port=443 ide=8443
    if ((pc)); then port=${TEAMCODE_PORT:-18000} ide=${TEAMCODE_IDE_PORT:-18443}; else port=${TEAMCODE_PORT:-443} ide=${TEAMCODE_IDE_PORT:-8443}; fi
    access_values "${TEAMCODE_SUBNET:-172.31.240}"
    (umask 077; cat > "$H/.env" <<EOF
# $(say "TeamCode 설치 설정. 변경 후 teamcode.sh up 으로 적용" "TeamCode settings for this installation. Apply changes with teamcode.sh up" "TeamCodeのインストール設定。変更後は teamcode.sh up で適用")
TEAMCODE_PROJECT=${TEAMCODE_PROJECT:-teamcode}
TEAMCODE_UID=$uid
TEAMCODE_GID=$gid
TEAMCODE_PUBLIC_URL=$pub
# $(say "접속 방식: vpn(VPN 전용), direct(일반 접속), local(이 PC 전용). 변경은 teamcode.sh access 사용" "Access: vpn (VPN only), direct (normal), local (this PC only). Change with teamcode.sh access" "接続方式: vpn (VPN専用), direct (一般接続), local (このPC専用)。変更は teamcode.sh access")
TEAMCODE_ACCESS=$mode
# $(say "클라이언트 접속 규칙: 이 주소로만 받고(BIND), 이 대역만 허용(VPN_NETWORKS, 일반 접속에서도 사용). 여러 대역은 쉼표로 구분" "Clients: listen only on BIND and allow only VPN_NETWORKS (also used for normal access). Separate ranges with commas" "クライアント接続の規則: BIND のアドレスでのみ受け付け、VPN_NETWORKS の帯域のみ許可 (一般接続でも使用)。複数の帯域はカンマ区切り")
TEAMCODE_BIND=$bind
TEAMCODE_VPN_NETWORKS=$nets
TEAMCODE_TLS=$tls
TEAMCODE_PORT=$port
TEAMCODE_IDE_PORT=$ide
TEAMCODE_SSH_BASE=2200
# $(say "기본 언어: ko, en, ja. 명령 출력, 알림, 자동으로 만드는 교훈에 사용. 변경은 teamcode.sh lang" "Default language: ko, en, ja. Used for command output, notifications and lessons. Change with teamcode.sh lang" "既定の言語: ko, en, ja。コマンド出力、通知、自動作成の教訓に使用。変更は teamcode.sh lang")
TEAMCODE_LANG=${lang:-ko}
# $(say "기록과 야간 작업의 시간대" "Time zone for records and nightly jobs" "記録と夜間処理のタイムゾーン")
TEAMCODE_TZ=${TEAMCODE_TZ:-Asia/Seoul}
# $(say "컨테이너 내부망. 사내 주소와 겹치면 변경" "Internal container network. Change it if it overlaps with your network" "コンテナー内部ネットワーク。社内アドレスと重なる場合は変更")
TEAMCODE_SUBNET=${TEAMCODE_SUBNET:-172.31.240}
TEAMCODE_DB_PASSWORD=$(openssl rand -hex 24)
# $(say "모델: 이 서버의 컨테이너는 프로필 gpu. 다른 서버의 llama-server 는 주소와 키 입력" "Model: profile gpu runs it in a container here. For llama-server on another machine, enter its address and key" "モデル: このサーバーのコンテナーはプロファイル gpu。別サーバーの llama-server はアドレスとキーを入力")
COMPOSE_PROFILES=$prof
TEAMCODE_LLM_URL=${TEAMCODE_LLM_URL:-http://llm:8080}
TEAMCODE_LLM_KEY=${TEAMCODE_LLM_KEY:-$(openssl rand -hex 24)}
TEAMCODE_EMBED_URL=${TEAMCODE_EMBED_URL:-http://embed:8080}
# $(say "외부 AI 서비스로의 전송 허용: on | off. 변경은 teamcode.sh external 사용" "Whether sending to external AI is allowed: on | off. Change with teamcode.sh external" "外部AIサービスへの送信許可: on | off。変更は teamcode.sh external")
TEAMCODE_EXTERNAL=off
CODE_MODEL=Qwen3.8-27B-UD-Q4_K_M.gguf
EMBED_MODEL=bge-m3-Q8_0.gguf
RERANK_MODEL=bge-reranker-v2-m3-Q8_0.gguf
CODE_GPU=0
SLOTS=5
CTX=327680
LORA_ARGS=
EOF
    printf '# %s\nOPENROUTER_API_KEY=\nOPENAI_API_KEY=\nANTHROPIC_API_KEY=\nGEMINI_API_KEY=\n# %s\nTELEGRAM_BOT_TOKEN=\nSLACK_BOT_TOKEN=\nSLACK_APP_TOKEN=\nMATTERMOST_URL=\nMATTERMOST_TOKEN=\n' \
      "$(say "외부 AI 키. 비워 두고 teamcode.sh ai 로 등록하는 방식 권장. teamcode.sh external on 일 때만 사용" "External AI keys. Better left empty and registered with teamcode.sh ai. Used only with teamcode.sh external on" "外部AIのキー。空欄のまま teamcode.sh ai で登録する方法を推奨。teamcode.sh external on の場合のみ使用")" \
      "$(say "메신저 토큰. site.yaml 의 messenger 설정과 함께 사용" "Messenger tokens. Used together with messenger in site.yaml" "メッセンジャーのトークン。site.yaml の messenger 設定と一緒に使用")" > "$H/secrets.env"
    [[ -f $H/config/git-credentials ]] || : > "$H/config/git-credentials")
    if [[ ! -f $H/config/site.yaml ]]; then
      printf '# %s\n# %s: teamcode.sh admin config-show\nembed:\n  enabled: %s\n' \
        "$(say "이 설치의 설정. 기본값과 다르게 할 항목만 기록 → 업그레이드 후에도 유지" "Settings of this installation. Write only what differs from the defaults. Kept after upgrades" "このインストールの設定。既定値と変える項目だけを記載。アップグレード後も維持")" \
        "$(say "전체 항목과 설명" "All settings" "全項目と説明")" "$([[ ,$prof, == *,embed,* ]] && echo true || echo false)" > "$H/config/site.yaml"
    fi
    if [[ $tls == on && ! -f $H/tls/server.crt ]]; then make_cert "$name" "$bind"; fi
    access_note "$mode" "$nets"
    if [[ $(id -u) == 0 ]]; then chown -R "$uid:$gid" "$H"; fi
  else say "기존 설정 유지: $H/.env. 접속 방식 변경은 teamcode.sh access 사용" "Existing settings kept: $H/.env. To change how clients connect, use teamcode.sh access" "既存の設定を維持: $H/.env。接続方式の変更は teamcode.sh access を使用してください"
    [[ -z $lang ]] || set_env TEAMCODE_LANG "$lang"; fi
  host_git
  # 소스 저장소 선택: 처음 한 번만 질문. 이전 판에서 설치한 경우에도 질문
  if [[ -z $GITWAY && -z $(env_of TEAMCODE_GIT) ]]; then
    if [[ ,$(env_of COMPOSE_PROFILES), == *,git,* ]]; then GITWAY=builtin; elif [[ -t 0 && -t 1 ]]; then ask_git; fi
    if [[ $GITWAY == external || $GITWAY == builtin || $GITWAY == local ]]; then touch "$H/.git-next"; fi
  elif [[ -n $gitopt && $gitopt != later ]]; then touch "$H/.git-next"; fi
  [[ -z $GITWAY ]] || git_save
  load_images "$here"
  local f; for f in "$here"/models/*.gguf; do [[ ! -f $f || -e $H/models/${f##*/} ]] || cp "$f" "$H/models/"; done
  place; have_image "$(cat "$(rel)/VERSION")"
  say "설정 완료: $H (버전 $(cat "$(rel)/VERSION")). 다음: $H/teamcode.sh up" "Setup finished: $H (version $(cat "$(rel)/VERSION")). Next: $H/teamcode.sh up" "設定完了: $H (バージョン $(cat "$(rel)/VERSION"))。次: $H/teamcode.sh up"
}
known_lang() { case $1 in ko|en|ja) ;; *) die "언어 오류: $1 (ko, en, ja 중 선택)" "Unknown language: $1 (choose ko, en or ja)" "言語エラー: $1 (ko, en, ja から選択)" ;; esac; }
ask_lang() { local a; read -rp "Language / 언어 / 言語   1) 한국어  2) English  3) 日本語 [1]: " a; case $a in 2|en) echo en ;; 3|ja) echo ja ;; *) echo ko ;; esac; }
lang() {   # 서버의 기본 언어. VS Code 와 웹 화면은 사용자마다 따로 선택 가능
  if [[ -n ${1:-} ]]; then known_lang "$1"; set_env TEAMCODE_LANG "$1"; L=$1; up; fi
  say "기본 언어: ${L:-ko}. 변경: teamcode.sh lang ko|en|ja" "Default language: ${L:-ko}. To change it: teamcode.sh lang ko|en|ja" "既定の言語: ${L:-ko}。変更: teamcode.sh lang ko|en|ja"
}
secret_key() {    # 화면에서 등록한 AI 서비스 키를 암호화하는 값. 바꾸면 등록한 키를 모두 다시 입력해야 함
  grep -q '^TEAMCODE_SECRET_KEY=.' "$H/secrets.env" 2>/dev/null || printf '# %s\nTEAMCODE_SECRET_KEY=%s\n' "$(say "AI 서비스 키 보관용 암호화 키. 변경·삭제 금지" "Encryption key for stored AI service keys. Do not change or delete" "AIサービスのキーを保管するための暗号化キー。変更・削除禁止")" "$(openssl rand -hex 32)" >> "$H/secrets.env"
}
up() {
  secret_key; mkdir -p "$H/repos"
  compose up -d --wait --remove-orphans || { status; return 1; }
  if [[ ! -s $H/key ]]; then (umask 077; admin user-add "$(user)" --role admin | sed 's/.*: //' > "$H/key"); fi
  if [[ -n $(compose ps -q git 2>/dev/null) && ! -s $H/config/git-credentials ]]; then git_account teamcode --admin >/dev/null; fi
  status
  if [[ -f $H/.git-next && ${TEAMCODE_IN_SETUP:-} != 1 ]]; then rm -f "$H/.git-next"; git_next; fi      # 설치 후 처음 켤 때 1회
}
git_account() {  # 내부 Git 계정 생성. teamcode 는 서버가 저장소를 읽는 계정
  local pw i; pw=$(openssl rand -hex 16)
  for i in $(seq 1 30); do compose exec -T git gitea admin user list >/dev/null 2>&1 && break; sleep 1; done
  compose exec -T git gitea admin user create --username "$1" --email "$1@teamcode.invalid" --password "$pw" --must-change-password="$([[ $1 == teamcode ]] && echo false || echo true)" "${@:2}" >/dev/null
  if [[ $1 == teamcode ]]; then (umask 077; echo "http://teamcode:$pw@git:3000" > "$H/config/git-credentials"); else say "Git 계정: $1   임시 비밀번호: $pw   주소: $(url)/git/ (첫 로그인 때 변경)" "Git account: $1   temporary password: $pw   address: $(url)/git/ (change it at first sign-in)" "Gitアカウント: $1   仮パスワード: $pw   アドレス: $(url)/git/ (初回ログイン時に変更)"; fi
}
status() {
  say "버전: $(cat "$(rel)/VERSION")" "Version: $(cat "$(rel)/VERSION")" "バージョン: $(cat "$(rel)/VERSION")"; compose ps --format 'table {{.Service}}\t{{.Status}}'
  local h; h=$(compose exec -T gateway python -c 'import urllib.request as u,urllib.error as e
try: print(u.urlopen("http://127.0.0.1:8000/healthz").read().decode())
except e.HTTPError as x: print(x.read().decode())' 2>/dev/null || true)
  [[ $h == *'"db":true'* ]] && say "DB: 정상" "DB: OK" "DB: 正常" || say "DB: 연결 안 됨" "DB: not connected" "DB: 未接続"
  [[ $h == *'"model":true'* ]] && say "메인 AI: 연결됨" "Main AI: connected" "メインAI: 接続済み" || say "메인 AI: 연결 안 됨. 사용할 AI 선택: $H/teamcode.sh ai" "Main AI: not connected. Choose an AI: $H/teamcode.sh ai" "メインAI: 未接続。使用するAIの選択: $H/teamcode.sh ai"
  say "주소: $(url)   관리자 키: $H/key 파일" "Address: $(url)   administrator key: file $H/key" "アドレス: $(url)   管理者キー: $H/key ファイル"
}
web() {   # 설치와 AI 선택을 마친 뒤 표시: 브라우저로 열 주소와 포트
  local mode port; mode=$(env_of TEAMCODE_ACCESS) port=$(env_of TEAMCODE_PORT); echo
  echo "------------------------------------------------------------"
  say "  웹 화면 주소: $(url)" "  Web UI address: $(url)" "  Web画面のアドレス: $(url)"
  say "  포트: $port" "  Port: $port" "  ポート: $port"
  say "  관리자 키: $H/teamcode.sh key 실행 후 나온 값을 로그인 화면에 입력" "  Admin key: run $H/teamcode.sh key and enter the result on the sign-in page" "  管理者キー: $H/teamcode.sh key の結果をログイン画面に入力"
  if [[ $mode == local ]]; then say "  접속 범위: 이 PC 의 브라우저만 가능. 다른 PC 에서도 접속하려면 $H/teamcode.sh access direct --name <이 PC 의 이름 또는 IP>" "  Who can open it: only browsers on this PC. For other PCs: $H/teamcode.sh access direct --name <name or IP of this PC>" "  接続できる範囲: このPCのブラウザーのみ。他のPCからも接続する場合は $H/teamcode.sh access direct --name <このPCの名前またはIP>"
  else say "  접속 범위: $(env_of TEAMCODE_VPN_NETWORKS)" "  Who can open it: $(env_of TEAMCODE_VPN_NETWORKS)" "  接続できる範囲: $(env_of TEAMCODE_VPN_NETWORKS)"; fi
  echo "------------------------------------------------------------"
}
ai() {   # 서버에 설치된 명령줄 도구를 최초 관리자 키로 실행
  local tty=(); [[ -t 0 && -t 1 ]] || tty=(-T)
  [[ -s $H/key ]] || die "관리자 키 없음: $H/key. teamcode.sh up 먼저 실행" "No administrator key: $H/key. Run teamcode.sh up first" "管理者キーなし: $H/key。先に teamcode.sh up を実行してください"
  if (($# == 0)) && [[ -t 0 && -t 1 ]]; then ai_menu; [[ ${TEAMCODE_IN_SETUP:-} == 1 ]] || web; return; fi
  TEAMCODE_KEY=$(cat "$H/key") compose exec ${tty[@]+"${tty[@]}"} -e TEAMCODE_LANG="${L:-ko}" -e TEAMCODE_URL=http://127.0.0.1:8000 -e TEAMCODE_KEY gateway teamcode ai "$@"
}
ai_menu() {
  local n
  ai status
  case $L in en) cat <<'EOF' ;;

Which AI do you want to connect to?
  1) The local AI installed on this server (default model server)
  2) Another local AI (Ollama, LM Studio, vLLM, llama.cpp, in-house AI server)
  3) Cloud AI (Claude, OpenAI, Gemini)
  4) OpenRouter
  5) Other OpenAI-compatible API (Open API)
  Enter) Cancel (choose later with teamcode.sh ai or AI connections in the web UI)
EOF
    ja) cat <<'EOF' ;;

どのAIに接続しますか?
  1) このサーバーのローカルAI (標準モデルサーバー)
  2) 他のローカルAI (Ollama, LM Studio, vLLM, llama.cpp, 社内AIサーバー)
  3) クラウドAI (Claude, OpenAI, Gemini)
  4) OpenRouter
  5) その他のOpenAI互換API (Open API)
  Enter) やめる (後で teamcode.sh ai またはWeb画面の「AI接続」で選択)
EOF
    *) cat <<'EOF' ;;

어떤 AI 에 연결할까요?
  1) 이 서버에 설치된 로컬 AI (기본 모델 서버)
  2) 다른 로컬 AI (Ollama, LM Studio, vLLM, llama.cpp, 사내 AI 서버)
  3) 클라우드 AI (Claude, OpenAI, Gemini)
  4) OpenRouter
  5) 그 밖의 OpenAI 호환 API (Open API)
  Enter) 그만두기 (나중에 teamcode.sh ai 또는 웹 화면의 AI 연결에서 선택)
EOF
  esac
  read -rp "$(say "번호" "Number" "番号"): " n
  case $n in
    1) ai setup local ;;
    2) ai setup onprem ;;
    3|4|5) if [[ $(env_of TEAMCODE_EXTERNAL) != on ]]; then external on; fi
      case $n in 3) ai setup cloud ;; 4) ai setup openrouter ;; 5) ai setup compatible ;; esac ;;
    "") ;;
    *) die "목록의 번호 입력" "Enter a number from the list" "一覧の番号を入力してください" ;;
  esac
}
external() {
  case ${1:-} in
    "") ;;
    on) confirm "외부 AI 서비스 사용 허용. 허용한 저장소의 지시, 코드, 노하우가 외부로 전송될 수 있음 (비밀번호·키는 가림 처리, 전송 내용은 기록)" "This allows external AI services. Instructions, code and know-how of allowed repositories may be sent outside (passwords and keys are masked, and what was sent is recorded)" "外部AIサービスの使用を許可します。許可したリポジトリの指示、コード、ノウハウが外部へ送信されることがあります (パスワード・キーは伏せられ、送信内容は記録されます)"; set_env TEAMCODE_EXTERNAL on; up ;;
    off) set_env TEAMCODE_EXTERNAL off; up ;;
    *) die "사용: teamcode.sh external [on|off]" "Usage: teamcode.sh external [on|off]" "使い方: teamcode.sh external [on|off]" ;;
  esac
  admin external-show
}
add_repo() {
  local name=${1:?$(say "저장소 이름" "repository name" "リポジトリ名")} src=${2:?$(say "Git 주소" "Git address" "Gitアドレス")} jdk=${3:-21} branch=${4:-} alias=() remote
  [[ $name =~ ^[A-Za-z0-9_][A-Za-z0-9._-]{0,99}$ ]] || die "저장소 이름: 영문·숫자·._- 만 사용, 100자 이내" "Repository name: only letters, digits and ._-, up to 100 characters" "リポジトリ名: 英数字と ._- のみ、100字以内"
  [[ $src != -* ]] || die "Git 주소 형식 오류: $src" "Invalid Git address: $src" "Gitアドレスの形式エラー: $src"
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
  local u=${1:?$(say "사용자 이름" "user name" "ユーザー名")} key=${2:-} n ip pw; [[ $u =~ ^[a-z][a-z0-9-]{0,30}$ ]] || die "사용자 이름: 영문 소문자, 숫자, - 만 가능" "User name: only lowercase letters, digits and -" "ユーザー名: 英小文字、数字、- のみ"
  mkdir -p "$H/ide"; (umask 077; [[ -f $H/ide/$u.env ]] || echo "PASSWORD=$(openssl rand -hex 12)" > "$H/ide/$u.env"
    [[ -f $H/ide/$u.no ]] || { n=$(( $(cat "$H"/ide/*.no /dev/null 2>/dev/null | sort -n | tail -1 || true) + 1 )); ((n <= 62)) || die "개발서버 VS Code 최대 62명" "At most 62 people can use VS Code on the server" "サーバー上のVS Codeは最大62名です"; echo $n > "$H/ide/$u.no"; })
  touch "$H/ide/$u.on"; ide_file; compose up -d --wait "ide-$u"
  if [[ -n $key ]]; then compose exec -T "ide-$u" sh -c 'cat >> ~/.ssh/authorized_keys' < "$key"; fi
  n=$(cat "$H/ide/$u.no")
  pw=$(sed 's/PASSWORD=//' "$H/ide/$u.env") ip="ssh -p $(($(env_of TEAMCODE_SSH_BASE) + n)) dev@$(url | sed -E 's#^https?://([^:/]+).*#\1#')"
  say "브라우저: $(ide_url)/$u/   비밀번호: $pw" "Browser: $(ide_url)/$u/   password: $pw" "ブラウザー: $(ide_url)/$u/   パスワード: $pw"
  say "설치된 VS Code(Remote-SSH): $ip   (공개키 등록 필요)" "Installed VS Code (Remote-SSH): $ip   (a public key must be registered)" "インストール済みのVS Code (Remote-SSH): $ip   (公開鍵の登録が必要)"
}
ide_url() { url | sed -E "s#:[0-9]+\$##; s#\$#:$(env_of TEAMCODE_IDE_PORT)#"; }
ide_off() { local u=${1:?$(say "사용자 이름" "user name" "ユーザー名")}; [[ -f $H/ide/$u.on ]] || die "실행 중인 개발자 환경 없음: $u" "No running environment for: $u" "実行中の開発者環境なし: $u"; compose rm -sf "ide-$u"; mv "$H/ide/$u.on" "$H/ide/$u.off"; ide_file; say "중지 완료. 홈 폴더 볼륨 유지: 다시 켜기 ide-add $u" "Stopped. The home folder volume is kept. To start again: ide-add $u" "停止しました。ホームフォルダーのボリュームは維持されます。再開: ide-add $u"; }
ide_file() {  # 개발자별 컨테이너 구성 생성
  local f u n any=0 vols=""
  { echo "# teamcode.sh ide-add / ide-off"; echo "services:"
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
  compose exec -T db pg_restore -l < "$d/db.dump" > /dev/null || die "DB 백업 확인 실패: $d" "The DB backup could not be verified: $d" "DBバックアップの確認に失敗: $d"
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
  docker container inspect "$c" >/dev/null 2>&1 || die "이전 DB 컨테이너 없음: $c. 확인: docker ps -a" "No old DB container: $c. Check: docker ps -a" "以前のDBコンテナーなし: ${c}。確認: docker ps -a"
  [[ -n $old ]] || old=$(dirname "$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/var/lib/postgresql/data"}}{{.Source}}{{end}}{{end}}' "$c")")
  [[ -s $old/key ]] || die "이전 데이터 폴더의 key 파일 없음: $old. 사용: import-old $c <이전 데이터 폴더>" "No key file in the old data folder: $old. Usage: import-old $c <old data folder>" "以前のデータフォルダーに key ファイルがありません: ${old}。使い方: import-old $c <以前のデータフォルダー>"
  R=$(rel) compose up -d --wait db
  n=$(compose exec -T db psql -qAtU teamcode -d teamcode -c "SELECT to_regclass('memories') IS NOT NULL")
  if [[ $n == t ]]; then
    n=$(compose exec -T db psql -qAtU teamcode -d teamcode -c "SELECT (SELECT count(*) FROM memories) + (SELECT count(*) FROM sessions)" 2>/dev/null || echo 0)
    if ((n)); then confirm "새 DB에 이미 기록 ${n}건 있음. 백업 후 이전 DB 내용으로 교체" "The new DB already has ${n} records. They will be backed up and replaced with the old DB" "新しいDBに既に記録が ${n}件あります。バックアップ後に以前のDBの内容に置き換えます"; n=$(backup); say "교체 전 상태 백업: $n" "Backup of the state before replacing: $n" "置き換え前の状態のバックアップ: $n"; fi
  fi
  if [[ $(docker inspect -f '{{.State.Running}}' "$c") != true ]]; then docker start "$c" >/dev/null; started=1; fi
  u=$(docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$c" | sed -n 's/^POSTGRES_USER=//p')
  for _ in $(seq 30); do docker exec "$c" pg_isready -qh 127.0.0.1 -U "$u" && break; sleep 1; done
  mkdir -p "$H/backups"; dump=$H/backups/from-old-$(date +%Y%m%d-%H%M%S).dump
  (umask 077; docker exec "$c" pg_dump -U "$u" -Fc "$u" > "$dump") || die "이전 DB 읽기 실패" "Could not read the old DB" "以前のDBの読み取りに失敗"
  if ((started)); then docker stop "$c" >/dev/null; fi
  restore_db "$dump" || die "이전 DB 등록 실패. 이전 자료는 변경 없음" "Could not load the old DB. The old data was not changed" "以前のDBの登録に失敗。以前の資料は変更されていません"
  (umask 077; cat "$old/key" > "$H/key")                 # 이전 API 키 그대로 사용
  if [[ -d $old/repos ]]; then mkdir -p "$H/data/repos"; cp -rn "$old/repos/." "$H/data/repos/" 2>/dev/null || say "경고: 저장소 사본 일부 복사 실패. add-repo 로 다시 생성" "Warning: some repository copies failed. Create them again with add-repo" "警告: リポジトリのコピーの一部に失敗。add-repo で作成し直してください"; fi
  up
  u=$(compose exec -T db psql -qAtU teamcode -d teamcode -c "SELECT name FROM users WHERE key_hash='$(tr -d '\n' < "$old/key" | sha256sum | cut -d' ' -f1)'")
  [[ -z $u ]] || { edit '/^TEAMCODE_USER=/d' "$H/.env"; echo "TEAMCODE_USER=$u" >> "$H/.env"; }
  n=$(compose exec -T db psql -qAtU teamcode -d teamcode -c "SELECT count(*) FROM memories")
  say "가져오기 완료: 노하우 ${n}건, 이전 DB 사본 $dump" "Imported: ${n} know-how records, copy of the old DB $dump" "取り込み完了: ノウハウ ${n}件, 以前のDBのコピー $dump"
  compose exec -T db psql -qAtF ' ' -U teamcode -d teamcode -c "SELECT '  $(say "새 커밋 반영 시" "To pick up new commits" "新しいコミットの反映"): teamcode.sh add-repo', name, git_url, jdk FROM repos WHERE git_url LIKE '/%' AND git_url NOT LIKE '/data/%' AND folder_key IS NULL"
}
restore() {
  local d=${1:?$(say "백업 폴더" "backup folder" "バックアップフォルダー")}; [[ -f $d/db.dump ]] || die "DB 백업 없음: $d" "No DB backup: $d" "DBバックアップなし: $d"
  if [[ -f $d/git.tar.gz ]]; then confirm "현재 DB와 Git 저장소를 $d 내용으로 교체. 이후 기록은 사라짐" "This replaces the current DB and Git repositories with $d. Later records are lost" "現在のDBとGitリポジトリを $d の内容に置き換えます。以降の記録は失われます"; else confirm "현재 DB를 $d 내용으로 교체. 이후 기록은 사라짐" "This replaces the current DB with $d. Later records are lost" "現在のDBを $d の内容に置き換えます。以降の記録は失われます"; fi
  local b; b=$(backup); say "교체 전 상태 백업: $b" "Backup of the state before replacing: $b" "置き換え前の状態のバックアップ: $b"
  restore_db "$d/db.dump"
  if [[ -f $d/git.tar.gz ]]; then compose stop git >/dev/null 2>&1 || true; compose run --rm -T --no-deps --entrypoint tar git -C / -xzf - < "$d/git.tar.gz"; fi
  up; say "복구 완료. 설정 파일은 바꾸지 않음. 필요 시 $d 에서 직접 복사" "Restored. Settings files were not changed. Copy them from $d if needed" "復元完了。設定ファイルは変更していません。必要なら $d から直接コピーしてください"
}
confirm() { [[ ${TEAMCODE_YES:-} == 1 ]] && return; local a; read -rp "$(say "$1. 계속하려면 yes 입력" "$2. Type yes to continue" "${3}。続けるには yes と入力"): " a || a=""; [[ $a == yes ]] || die "취소" "Canceled" "取り消しました"; }
update() {   # PC: GitHub 의 최신 릴리스를 내려받아 이미지를 만든 뒤 upgrade 와 같은 순서로 교체. 교체 전 단계에서 실패하면 바뀌는 것 없음
  local base=${TEAMCODE_RELEASES:-https://github.com/essetest/teamcode/releases/latest/download} check=0 sums new old hash dir src x d
  while (($#)); do case $1 in --check) check=1 ;; --yes) TEAMCODE_YES=1 ;; *) die "옵션 오류: $1" "Unknown option: $1" "オプションのエラー: $1" ;; esac; shift; done
  old=$(cat "$(rel)/VERSION")
  sums=$(curl -fsSL --retry 2 --connect-timeout 15 "$base/SHA256SUMS") || die "새 버전을 확인할 수 없음. 인터넷 연결 확인. 폐쇄망에서는 반입 묶음으로 upgrade 사용. 바뀐 것 없음" "Could not check for a new version. Check the internet connection. On an offline network, use upgrade with a bundle. Nothing was changed" "新バージョンを確認できません。インターネット接続を確認してください。閉域網ではバンドルで upgrade を使用してください。変更はありません"
  read -r hash new <<< "$(sed -nE 's/^([0-9a-f]{64}) [ *]teamcode-([0-9]+(\.[0-9]+){2,3})\.tar\.gz$/\1 \2/p' <<< "$sums" | head -1)" || true
  [[ -n $new ]] || die "릴리스에 TeamCode 소스 파일 정보가 없음: $base. 바뀐 것 없음" "The release does not list a TeamCode source file: $base. Nothing was changed" "リリースに TeamCode のソースファイル情報がありません: ${base}。変更はありません"
  if ! older "$old" "$new"; then say "이미 최신 버전: $old (공개된 최신 릴리스 $new)" "Already up to date: $old (latest release $new)" "既に最新です: $old (公開中の最新リリース $new)"; return; fi
  say "새 버전 있음: $old → $new" "New version available: $old → $new" "新バージョンがあります: $old → $new"
  if [[ $base == https://github.com/*/latest/download ]]; then say "  바뀐 내용: ${base%/latest/download}/tag/v$new" "  What changed: ${base%/latest/download}/tag/v$new" "  変更内容: ${base%/latest/download}/tag/v$new"; fi
  if ((check)); then say "  업데이트: $H/teamcode.sh update" "  To update: $H/teamcode.sh update" "  更新: $H/teamcode.sh update"; return; fi
  docker info >/dev/null 2>&1 || die "Docker 에 연결할 수 없음. Docker 를 켠 뒤 다시 실행" "Cannot reach Docker. Start Docker and run this again" "Docker に接続できません。Docker を起動してから再実行してください"
  confirm "준비가 끝나면 자동 백업 후 교체. 교체하는 동안 서버가 잠시 멈추고, 실패하면 $old 로 자동 복구" "When the new version is ready, it is switched in after an automatic backup. The server stops for a short time, and goes back to $old if anything fails" "準備ができたら自動バックアップ後に切り替えます。その間サーバーは一時停止し、失敗した場合は $old に自動復旧します"
  dir=$H/source src=$dir/teamcode-$new; mkdir -p "$dir"; rm -rf "$src" "$dir/new.tar.gz"
  say "소스 내려받기" "Downloading the source" "ソースのダウンロード"
  curl -fL --retry 3 --connect-timeout 15 --progress-bar -o "$dir/new.tar.gz" "$base/teamcode-$new.tar.gz" || die "내려받기 실패. 바뀐 것 없음. 다시 실행" "Download failed. Nothing was changed. Run this again" "ダウンロードに失敗しました。変更はありません。再実行してください"
  [[ $(sha256sum "$dir/new.tar.gz" | cut -d' ' -f1) == "$hash" ]] || { rm -f "$dir/new.tar.gz"; die "해시 불일치: 내려받은 파일이 릴리스와 다름. 바뀐 것 없음. 다시 실행" "Hash mismatch: the downloaded file differs from the release. Nothing was changed. Run this again" "ハッシュ不一致: ダウンロードしたファイルがリリースと異なります。変更はありません。再実行してください"; }
  tar -xzf "$dir/new.tar.gz" -C "$dir" --no-same-owner && rm -f "$dir/new.tar.gz" && [[ $(cat "$src/VERSION") == "$new" ]] || die "압축 풀기 실패: $src. 바뀐 것 없음" "Could not unpack: $src. Nothing was changed" "展開に失敗: $src。変更はありません"
  say "새 버전 이미지 생성 (몇 분 걸림, 지금 버전은 계속 사용 가능)" "Building the new images (takes several minutes; you can keep using the current version)" "新バージョンのイメージを作成 (数分かかります。現在のバージョンは引き続き使用できます)"
  TEAMCODE_SHOW_LANG=${L:-ko} bash "$src/scripts/build-images.sh" || die "이미지 생성 실패. $old 를 그대로 사용 가능. 위 오류 확인 후 다시 실행" "Could not build the images. $old keeps working. Check the error above and run this again" "イメージの作成に失敗しました。$old はそのまま使用できます。上のエラーを確認して再実行してください"
  TEAMCODE_SHOW_LANG=${L:-ko} bash "$src/deploy/teamcode.sh" upgrade "$src" || exit 1
  for d in "$dir"/teamcode-*/; do [[ ${d%/} == "$src" ]] || rm -rf "$d"; done      # 이전에 이 명령이 받은 소스
  rm -rf "$src"/deploy/sandbox/tools "$src"/deploy/images/{downloads/opencode,code-server.tar.gz,code-server.version,opencode.bin}      # 이미지에 이미 들어간 내려받은 파일
  x=$(ls "$src"/vscode-extension/team-code-*.vsix 2>/dev/null | tail -1)
  say "VS Code 확장: 설치된 확장의 버전이 다르면 새 파일로 다시 설치: $x" "VS Code extension: if your installed version differs, install this file: $x" "VS Code拡張機能: インストール済みのバージョンと異なる場合は、このファイルで再インストール: $x"
  if grep -qi microsoft /proc/version 2>/dev/null; then say "Windows 켜기·끄기 도구: $src/scripts/windows 의 파일을 전에 복사한 Windows 폴더에 다시 복사 (settings.local.ps1 은 유지됨)" "Windows start and stop tools: copy the files in $src/scripts/windows over the Windows folder you copied before (settings.local.ps1 is kept)" "Windows の起動・停止ツール: $src/scripts/windows のファイルを、以前コピーした Windows フォルダーに上書きコピー (settings.local.ps1 は維持されます)"; fi
}
upgrade() {   # 새 묶음 폴더 또는 소스 폴더(이미지를 이미 만든 경우)
  local b f new old saved prev="" stop=0; b=$(realpath "${1:?$(say "새 묶음 폴더" "new bundle folder" "新しいバンドルのフォルダー")}"); new=$(cat "$b/VERSION"); old=$(cat "$(rel)/VERSION")
  f=$b; [[ -f $b/compose.yaml ]] || f=$b/deploy
  [[ $new != "$old" ]] || die "이미 같은 버전: $new" "Already this version: $new" "既に同じバージョンです: $new"
  if [[ -f $b/verify.sh ]]; then TEAMCODE_SHOW_LANG=${L:-ko} "$b/verify.sh" ${TEAMCODE_PUBKEY:+"$TEAMCODE_PUBKEY"}; fi
  say "[1/4] 이미지 등록" "[1/4] Loading images" "[1/4] イメージの登録"; load_images "$b"; have_image "$new"
  say "[2/4] 백업" "[2/4] Backup" "[2/4] バックアップ"
  compose up -d --wait db $(has_git && echo git) >/dev/null 2>&1 || die "백업을 위해 DB 를 켤 수 없음. 바뀐 것 없음" "Could not start the DB for the backup. Nothing was changed" "バックアップのためのDB起動に失敗しました。変更はありません"      # 꺼 둔 PC 에서도 백업
  saved=$(bash "$here/teamcode.sh" backup | tail -1) && [[ -s $saved/db.dump && -s $saved/secrets.env ]] || die "백업 실패. 버전은 바뀌지 않음" "The backup failed. The version was not changed" "バックアップに失敗しました。バージョンは変更していません"
  echo "  $saved"
  say "[3/4] 전환: $old → $new" "[3/4] Switching: $old → $new" "[3/4] 切り替え: $old → $new"
  [[ ! -L $H/previous ]] || prev=$(readlink "$H/previous")
  trap 'stop=1' INT TERM HUP      # 여기부터는 중간에 끊어도 이전 버전으로 복구한 뒤 종료
  if ! { compose stop gateway worker scheduler messenger >/dev/null 2>&1; mkdir -p "$H/releases/$new" && cp "$f"/{compose.yaml,teamcode.sh,versions.env} "$b/VERSION" "$H/releases/$new/" \
      && ln -sfn "releases/$old" "$H/previous" && ln -sfn "releases/$new" "$H/current" && ((!stop)) \
      && say "[4/4] 시작·확인" "[4/4] Starting and checking" "[4/4] 起動・確認" && up && ((!stop)); }; then
    trap '' INT TERM HUP
    say "새 버전 시작 실패 또는 중단. 이전 버전과 DB로 자동 복구" "The new version failed to start or was interrupted. Going back to the previous version and DB" "新バージョンの起動に失敗、または中断されました。以前のバージョンとDBに自動復旧します" >&2
    compose logs --tail 30 migrate gateway worker >&2 || true
    ln -sfn "releases/$old" "$H/current"; rm -f "$H/previous"; [[ -z $prev ]] || ln -sfn "$prev" "$H/previous"
    restore_db "$saved/db.dump" && up || die "이전 버전 시작도 실패. DB 백업: $saved" "The previous version failed to start too. DB backup: $saved" "以前のバージョンの起動にも失敗。DBバックアップ: $saved"; die "업그레이드 취소. $old 로 복구 완료" "Upgrade canceled. Back on $old" "アップグレードを中止。$old に復旧しました"
  fi
  trap - INT TERM HUP
  echo "$saved" > "$H/previous-backup"
  if [[ -d $H/mac && -d $b/scripts/mac ]]; then cp "$b"/scripts/mac/*.command "$H/mac/"; fi
  say "업그레이드 완료: $old → $new. 문제 발견 시 $H/teamcode.sh rollback" "Upgraded: $old → $new. If you find a problem: $H/teamcode.sh rollback" "アップグレード完了: $old → ${new}。問題があれば $H/teamcode.sh rollback"
}
older() { [[ $1 != "$2" && $(printf '%s\n' "$1" "$2" | sort -t. -k1,1n -k2,2n -k3,3n -k4,4n | head -1) == "$1" ]]; }
rollback() {
  [[ -L $H/previous ]] || die "직전 버전 없음" "No previous version" "直前のバージョンなし"; local old; old=$(cat "$H/previous/VERSION"); have_image "$old"
  if [[ ${1:-} == --restore-db ]]; then
    confirm "$old 로 복구하고 DB도 업그레이드 직전으로 교체. 업그레이드 이후의 작업·노하우는 사라짐" "This goes back to $old and replaces the DB with the one from just before the upgrade. Tasks and know-how since then are lost" "$old に復旧し、DBもアップグレード直前に置き換えます。アップグレード以降のタスク・ノウハウは失われます"
    local b; b=$(backup); say "현재 상태 백업: $b" "Backup of the current state: $b" "現在の状態のバックアップ: $b"
  else
    confirm "$old 로 복구. DB와 노하우는 현재 내용 유지" "This goes back to $old. The DB and know-how stay as they are now" "$old に復旧します。DBとノウハウは現在の内容を維持します"
    if older "$old" 0.1.0; then        # 0.0.5 이하는 AI 팀원을 구분하지 못해 AI 의 접속 키가 사람과 같은 권한을 갖게 됨
      admin ai-off-all || die "AI 팀원의 접속 키를 중지하지 못해 복구 중단. teamcode.sh up 으로 켠 뒤 다시 실행" "Stopped because the access keys of AI teammates could not be disabled. Start with teamcode.sh up and run this again" "AIメンバーのアクセスキーを停止できなかったため中断しました。teamcode.sh up で起動してから再実行してください"
    fi
  fi
  compose stop gateway worker scheduler messenger >/dev/null 2>&1
  ln -sfn "releases/$old" "$H/current"; mv "$H/previous" "$H/rolled-back"
  if [[ ${1:-} == --restore-db ]]; then restore_db "$(cat "$H/previous-backup")/db.dump"; fi
  up; say "복구 완료: $old" "Back on: $old" "復旧完了: $old"
}
uninstall() {   # 이 설치의 Docker 자원만 이름표(프로젝트 이름)로 찾아 삭제. 다른 프로그램의 컨테이너·볼륨·이미지는 유지
  local all=0 to="" p real c i n v a left="" vols boxes imgs=()
  while (($#)); do case $1 in --all) all=1; shift ;;
    --backup) [[ -n ${2:-} ]] || die "백업 폴더 지정 필요: --backup <폴더>" "Give a folder: --backup <folder>" "フォルダーを指定してください: --backup <フォルダー>"; to=$2; shift 2 ;;
    *) die "옵션 오류: $1" "Unknown option: $1" "オプションのエラー: $1" ;; esac; done
  docker info >/dev/null 2>&1 || die "Docker 에 연결할 수 없음. Docker 를 켠 뒤 다시 실행" "Cannot reach Docker. Start Docker and run this again" "Docker に接続できません。Docker を起動してから再実行してください"
  real=$(cd "$H" && pwd -P); p=$(env_of TEAMCODE_PROJECT); p=${p:-teamcode}
  [[ -d $real/releases && $real != "$(cd ~ && pwd -P)" && $real != / ]] || die "TeamCode 설치 폴더가 아님: $real" "Not a TeamCode install folder: $real" "TeamCode のインストール先ではありません: $real"
  for c in $(docker ps -aq --filter "label=com.docker.compose.project=$p"); do      # 같은 프로젝트 이름을 쓰는 다른 설치 보호
    i=$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project.config_files"}}' "$c")
    [[ $i == "$real"/* || $i == "$H"/* ]] || die "같은 프로젝트 이름($p)을 다른 설치가 사용 중: $i. 삭제 중단" "Another installation uses the same project name ($p): $i. Nothing was removed" "同じプロジェクト名 ($p) を別のインストールが使用中: ${i}。削除を中止しました"
  done
  if [[ -n $to ]]; then mkdir -p "$to"; to=$(cd "$to" && pwd -P); [[ $to/ != "$real"/* ]] || die "백업 폴더는 설치 폴더 밖으로 지정: $to" "The backup folder must be outside the install folder: $to" "バックアップ先はインストール先の外を指定してください: $to"; fi
  if ((all)); then
    say "모두 삭제: $H" "Remove everything: $H" "すべて削除: $H"
    say "  노하우 DB, 작업 기록, 설정, API 키, 인증서, $H/backups 의 백업, $H/models 의 모델, 내부 Git 저장소, 개발서버 VS Code 의 홈 폴더" "  Know-how DB, task history, settings, API keys, certificates, backups in $H/backups, models in $H/models, repositories on the built-in Git server, home folders of VS Code on the server" "  ノウハウDB、タスクの記録、設定、APIキー、証明書、$H/backups のバックアップ、$H/models のモデル、内蔵Gitのリポジトリ、サーバー上のVS Codeのホームフォルダー"
    if [[ -n $to ]]; then say "  삭제 전에 백업: $to (모델과 VS Code 홈 폴더 제외)" "  Backed up first to: $to (without models and VS Code home folders)" "  削除前のバックアップ先: $to (モデルとVS Codeのホームフォルダーを除く)"
    else say "  백업 없이 삭제하면 되돌릴 수 없음. 백업을 남기려면 --backup <폴더> 추가" "  Without a backup this cannot be undone. To keep one, add --backup <folder>" "  バックアップなしで削除すると元に戻せません。残す場合は --backup <フォルダー> を追加"; fi
    read -rp "$(say "모두 삭제하려면 delete 입력" "Type delete to remove everything" "すべて削除するには delete と入力"): " a || a=""      # TEAMCODE_YES 로 생략 불가
    [[ $a == delete ]] || die "취소. 삭제한 것 없음" "Canceled. Nothing was removed" "取り消しました。何も削除していません"
  else
    confirm "TeamCode 의 컨테이너와 이미지 삭제. 노하우와 설정은 유지되며 다시 설치하면 이어서 사용" "This removes the TeamCode containers and images. Know-how and settings are kept, and you can continue after installing again" "TeamCode のコンテナーとイメージを削除します。ノウハウと設定は維持され、再インストールすると続けて使えます"
  fi
  if [[ -n $to ]]; then      # 백업이 끝나지 않으면 아무것도 삭제하지 않음
    { [[ -e $H/current/compose.yaml ]] && up >/dev/null; } || die "백업을 위해 서버를 켤 수 없음. 삭제한 것 없음. 이미지를 이미 삭제했다면 다시 설치한 뒤 실행" "The server could not start for the backup. Nothing was removed. If the images are already gone, install again first" "バックアップのためのサーバー起動に失敗しました。何も削除していません。イメージを削除済みの場合は、再インストールしてから実行してください"
    n=$(bash "$here/teamcode.sh" backup "$to" | tail -1) && [[ -s $n/db.dump && -s $n/secrets.env ]] || die "백업 실패. 삭제한 것 없음" "The backup failed. Nothing was removed" "バックアップに失敗しました。何も削除していません"
    say "백업 완료: $n (비밀번호와 키 포함)" "Backup saved: $n (contains passwords and keys)" "バックアップ完了: $n (パスワードとキーを含む)"
  fi
  if [[ $(uname) == Darwin && -f $H/mac/stop-teamcode.command ]]; then bash "$H/mac/stop-teamcode.command" || true; fi      # 함께 켠 모델 서버 종료
  boxes=$(docker ps -aq --filter "label=com.docker.compose.project=$p")
  if [[ -n $boxes ]]; then docker stop -t 30 $boxes >/dev/null; docker rm -f $boxes >/dev/null; fi
  for c in $(docker ps -aq --filter name=teamcode-sb-); do      # 이 설치의 폴더를 쓰는 검증 컨테이너만
    ! docker inspect -f '{{range .Mounts}}{{println .Source}}{{end}}' "$c" 2>/dev/null | grep -qF "$real/data/" || docker rm -f "$c" >/dev/null 2>&1 || true; done
  for n in $(docker network ls -q --filter "label=com.docker.compose.project=$p"); do docker network rm "$n" >/dev/null || left+=" network:$n"; done
  say "컨테이너 삭제 완료" "Containers removed" "コンテナーを削除しました"
  # 다른 TeamCode 설치가 남아 있으면 이미지는 함께 쓰므로 유지. 멈춘 설치도 포함
  if docker ps -a --format '{{.Image}}' | grep -q '^teamcode-\(server\|proxy\|ide\):'; then say "이미지 유지: 이 장비의 다른 TeamCode 설치가 사용 중" "Images kept: another TeamCode installation on this machine uses them" "イメージを維持: このマシンの別の TeamCode が使用中"
  else
    for v in "$real"/releases/*/; do v=$(basename "$v"); imgs+=("teamcode-server:$v" "teamcode-proxy:$v" "teamcode-ide:$v"); done
    for v in $(sed -n 's/^JDKS="\(.*\)"/\1/p' "$real"/releases/*/versions.env | tr ' ' '\n' | sort -u); do imgs+=("teamcode-sandbox-java:$v"); done
    for i in ${imgs[@]+"${imgs[@]}"}; do ! docker image inspect "$i" >/dev/null 2>&1 || docker image rm "$i" >/dev/null || left+=" $i"; done
    say "이미지 삭제 완료" "Images removed" "イメージを削除しました"
  fi
  if ((all)); then
    vols=$(docker volume ls -q --filter "label=com.docker.compose.project=$p")
    for v in $vols; do docker volume rm "$v" >/dev/null || left+=" volume:$v"; done
    cd /      # TeamCode 가 만든 항목만 삭제. 사용자가 넣은 다른 파일은 유지
    for n in data config models tls downloads backups releases ide mac source .git-next .env .env.new secrets.env key ide.yaml ide.yaml.new ide.yaml.off previous previous-backup rolled-back current teamcode.sh; do
      [[ ! -e $real/$n && ! -L $real/$n ]] || rm -rf "${real:?}/$n" || left+=" $real/$n"; done
    rmdir "$real/repos" 2>/dev/null || true      # 사용자가 넣은 저장소가 있으면 유지
    if rmdir "$real" 2>/dev/null; then say "노하우와 설정 삭제 완료: $H" "Know-how and settings removed: $H" "ノウハウと設定を削除しました: $H"
    else say "설치 폴더에 남은 항목. 확인 후 직접 삭제: $real" "Items left in the install folder. Check them and delete them yourself: $real" "インストール先に残った項目。確認して直接削除してください: $real"; ls -A "$real" | sed 's/^/  /' || true; fi
  else
    say "유지: 노하우 DB(Docker 볼륨)와 $H" "Kept: know-how DB (Docker volumes) and $H" "維持: ノウハウDB (Docker ボリューム) と $H"
    say "  다시 사용: 설치 명령 재실행 (PC 는 scripts/pc-setup.sh)" "  To use it again: run the installation command again (scripts/pc-setup.sh on a PC)" "  再び使用: インストールコマンドを再実行 (PC は scripts/pc-setup.sh)"
    a="$H/teamcode.sh uninstall --all"; grep -q '^uninstall()' "$H/teamcode.sh" 2>/dev/null || a="scripts/pc-setup.sh --uninstall --all"      # 0.2.1 이하로 설치한 경우
    say "  남은 것까지 모두 삭제: $a" "  To remove the rest too: $a" "  残りもすべて削除: $a"
  fi
  if [[ -n $left ]]; then say "삭제하지 못한 항목:$left" "Could not remove:$left" "削除できなかった項目:$left" >&2; fi
  say "직접 삭제할 것: VS Code 확장(code --uninstall-extension teamcode.team-code), 내려받은 소스 폴더" "Remove yourself: the VS Code extension (code --uninstall-extension teamcode.team-code) and the downloaded source folder" "ご自身で削除するもの: VS Code拡張機能 (code --uninstall-extension teamcode.team-code)、ダウンロードしたソースフォルダー"
  [[ -z $left ]]
}
usage() {
  case $L in
    en) cat <<'EOF' ;;
  setup --vpn <range> --bind <VPN address> --name <domain> [--profiles list]      First setup: VPN only (default, no internet needed)
  setup --access direct --name <domain or IP> [--allow range] [--bind address]    First setup: normal access (HTTPS without VPN)
  setup --pc                                                                    First setup: this PC only
  access [vpn|direct|local] [same options as setup]                             Show or change how clients connect
  setup also takes --git builtin | external | local:<folder> | later            Choose where the source code is, without being asked
  setup also takes --install-git                                               Install Git on this machine without asking, if it is missing
  up | down | status | logs [service] | key                                     Start, stop, status, logs, administrator key
  url | web                                                                     Address | web UI address, port and how to see the administrator key
  ai [command...]                                                               AI connections: menu for local, cloud, OpenRouter and OpenAI-compatible APIs. Commands: ai --help
  lang [ko|en|ja]                                                               Show or change the default language (command output, notifications, lessons). During setup: setup --lang
  git [install | builtin | external | local <folder>]                           install: install the Git program on this machine. Others: Source repositories: install the built-in Git, connect to your Git, or use a folder here. No option: show
  repo                                                                          Menu to create or register a repository (same as Repositories in the web UI)
  external [on|off]                                                             Whether sending to external AI services is allowed (default off)
  admin <command...>                                                            Administration (user-add, repo-add and so on). List: admin --help
  add-repo <name> <Git address or folder on this server> [JDK] [branch]         Register or update a repository, index it, collect dependencies
  git-user <name>                                                               Create an account on the built-in Git server (profile git)
  ide-add <user> [SSH public key file] | ide-off <user>                         Add or stop VS Code on the server (the home folder is kept)
  backup [folder] | restore <backup folder>                                     Back up, restore
  import-old [old DB container] [old data folder]                               Bring know-how from 0.0.2 or earlier (aidev). The old data stays as it is
  update [--check] [--yes]                                                      Update a PC (internet needed): check, download, back up, switch, and go back if it fails. --check only checks
  upgrade <new bundle folder> | rollback [--restore-db]                         Upgrade, go back to the previous version
  uninstall [--all] [--backup <folder>]                                         Remove the programs (know-how and settings are kept). --all removes everything
EOF
    ja) cat <<'EOF' ;;
  setup --vpn <アドレス帯> --bind <VPNアドレス> --name <ドメイン> [--profiles 一覧]   初期設定: VPN専用 (既定、インターネット不要)
  setup --access direct --name <ドメインまたはIP> [--allow 帯域] [--bind アドレス]    初期設定: 一般接続 (VPNなしのHTTPS)
  setup --pc                                                                    初期設定: このPC内からのみ接続
  access [vpn|direct|local] [オプションは setup と同じ]                            接続方式の確認・変更
  setup の追加オプション --git builtin | external | local:<フォルダー> | later      ソースのGitを質問なしで指定
  setup の追加オプション --install-git                                          このマシンに git がない場合、質問せずにインストール
  up | down | status | logs [サービス] | key                                      起動・停止・状態・ログ・管理者キー
  url | web                                                                     接続アドレス | Web画面のアドレス・ポートと管理者キーの確認方法
  ai [コマンド...]                                                               AI接続: ローカル・クラウド・OpenRouter・OpenAI互換APIのメニュー。一覧: ai --help
  lang [ko|en|ja]                                                               既定の言語の確認・変更 (コマンド出力、通知、教訓)。初期設定時: setup --lang
  git [install | builtin | external | local <フォルダー>]                        install: このマシンに git プログラムをインストール。その他: ソースのリポジトリ: 内蔵Gitのインストール、外部Gitへの接続、このマシンのフォルダー。省略時は現在の状態
  repo                                                                          リポジトリの作成・登録メニュー (Web画面の「リポジトリ管理」と同じ機能)
  external [on|off]                                                             外部AIサービスへの送信を許可するか (既定 off)
  admin <コマンド...>                                                            管理コマンド (user-add, repo-add など)。一覧: admin --help
  add-repo <名前> <Gitアドレスまたはこのサーバーのフォルダー> [JDK] [ブランチ]        リポジトリの登録・更新 + 索引 + 依存関係の収集
  git-user <名前>                                                               内蔵Gitのアカウント作成 (プロファイル git)
  ide-add <ユーザー> [SSH公開鍵ファイル] | ide-off <ユーザー>                       サーバー上のVS Codeの追加・停止 (ホームフォルダーは維持)
  backup [フォルダー] | restore <バックアップフォルダー>                             バックアップ・復元
  import-old [以前のDBコンテナー] [以前のデータフォルダー]                           0.0.2以前 (aidev) のノウハウの取り込み。以前の資料はそのまま維持
  update [--check] [--yes]                                                      PCの更新 (インターネットが必要): 新バージョンの確認 → ダウンロード → バックアップ → 切り替え、失敗時は自動復旧。--check は確認のみ
  upgrade <新しいバンドルのフォルダー> | rollback [--restore-db]                   アップグレード・直前バージョンへの復旧
  uninstall [--all] [--backup <フォルダー>]                                      削除: プログラムのみ (ノウハウと設定は維持)。--all はノウハウと設定もすべて
EOF
    *) sed -n '/^#   setup --vpn/,/^#   uninstall/p' "$0" | cut -c3- ;;
  esac
}
c=${1:-}; [[ $# -gt 0 ]] && shift
case $c in
  setup|access|up|status|backup|restore|update|upgrade|rollback|admin|url|web|ai|external|lang|uninstall|repo) "$c" "$@" ;;
  git) git_way "$@" ;;
  down) compose stop ;;                                 # 컨테이너만 중지. 데이터 유지
  logs) compose logs -f --tail 100 "$@" ;;
  key) cat "$H/key" ;;
  add-repo) add_repo "$@" ;;
  import-old) import_old "$@" ;;
  ide-add) ide_add "$@" ;;
  ide-off) ide_off "$@" ;;
  git-user) git_account "${1:?$(say "사용자 이름" "user name" "ユーザー名")}" ;;
  *) usage; exit 1 ;;
esac
