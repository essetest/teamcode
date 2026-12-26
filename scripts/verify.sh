#!/usr/bin/env bash
# 반입 묶음 확인. 사용: verify.sh [서명 공개키 파일]   (공개키는 묶음과 다른 경로로 사전 전달)
set -euo pipefail
L=${TEAMCODE_SHOW_LANG:-ko}; say() { case $L in en) echo "${2:-$1}" ;; ja) echo "${3:-$1}" ;; *) echo "$1" ;; esac; }      # 한국어, 영어, 일본어 순서. 화면 언어 1개만 출력
command -v sha256sum >/dev/null || sha256sum() { shasum -a 256 "$@"; }
cd "$(dirname "$(readlink -f "$0")")"
if [[ -n ${1:-} ]]; then
  home=$(mktemp -d); gpg --homedir "$home" -q --import "$1"
  gpg --homedir "$home" --trust-model always --verify manifest/SHA256SUMS.asc manifest/SHA256SUMS
else say "경고: 공개키 미지정, 서명 확인 생략" "Warning: no public key given, signature not checked" "警告: 公開鍵の指定なし、署名の確認を省略"; fi
sha256sum --quiet --strict -c manifest/SHA256SUMS
extra=$(comm -13 <(sed 's/^[0-9a-f]* [ *]//' manifest/SHA256SUMS | sort) <(find . -type f ! -path './manifest/SHA256SUMS*' | sort))
[[ -z $extra ]] || { say "목록에 없는 파일: $extra" "File not in the list: $extra" "一覧にないファイル: $extra"; exit 1; }
say "확인 완료: 전체 파일 일치" "Checked: all files match" "確認完了: 全ファイル一致"
