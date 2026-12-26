#!/usr/bin/env bash
# 반입 묶음 확인. 사용: verify.sh [서명 공개키 파일]   (공개키는 묶음과 다른 경로로 사전 전달)
set -euo pipefail
command -v sha256sum >/dev/null || sha256sum() { shasum -a 256 "$@"; }
cd "$(dirname "$(readlink -f "$0")")"
if [[ -n ${1:-} ]]; then
  home=$(mktemp -d); gpg --homedir "$home" -q --import "$1"
  gpg --homedir "$home" --trust-model always --verify manifest/SHA256SUMS.asc manifest/SHA256SUMS
else echo "경고: 공개키 미지정, 서명 확인 생략"; fi
sha256sum --quiet --strict -c manifest/SHA256SUMS
extra=$(comm -13 <(sed 's/^[0-9a-f]* [ *]//' manifest/SHA256SUMS | sort) <(find . -type f ! -path './manifest/SHA256SUMS*' | sort))
[[ -z $extra ]] || { echo "목록에 없는 파일: $extra"; exit 1; }
echo "확인 완료: 전체 파일 일치"
