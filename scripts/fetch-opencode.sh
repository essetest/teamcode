#!/usr/bin/env bash
# OpenCode 실행 파일(MIT) 준비 (인터넷 필요). 개발자 PC용은 서버가 배포, 개발서버 VS Code 이미지에는 포함
# npm 공식 배포본을 받아 고정된 해시로 확인. 버전 변경: versions.env 의 OPENCODE, OPENCODE_SHA512
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd); source "$root/deploy/versions.env"; d=$root/deploy/images/downloads/opencode; mkdir -p "$d"
command -v sha256sum >/dev/null || sha256sum() { shasum -a 256 "$@"; }
have=1; grep -q "^{\"version\": \"$OPENCODE\"" "$d/manifest.json" 2>/dev/null || have=0
while read -r key _; do [[ -z $key ]] || grep -q "\"$key\"" "$d/manifest.json" 2>/dev/null || have=0; done <<< "$OPENCODE_SHA512"   # 지원 운영체제가 늘어나면 다시 받기
((have)) && exit 0
rm -f "$d"/opencode-*.gz
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT; files=""
while read -r key pkg exe sum; do [[ -n $key ]] || continue
  echo "OpenCode $OPENCODE $key"
  curl -fsSL --retry 3 -o "$tmp/p.tgz" "https://registry.npmjs.org/@opencode/cli-$pkg/-/cli-$pkg-$OPENCODE.tgz"
  [[ $(openssl dgst -sha512 -binary "$tmp/p.tgz" | base64 | tr -d '\n') == "$sum" ]] || { echo "해시 불일치: $pkg"; exit 1; }
  f=opencode-$OPENCODE-$key.gz; tar -xzOf "$tmp/p.tgz" "package/bin/$exe" | gzip -n -6 > "$d/$f"
  files+="${files:+, }\"$key\": {\"file\": \"$f\", \"sha256\": \"$(sha256sum "$d/$f" | cut -d' ' -f1)\", \"size\": $(wc -c < "$d/$f" | tr -d ' ')}"
done <<< "$OPENCODE_SHA512"
echo "{\"version\": \"$OPENCODE\", \"files\": {$files}}" > "$d/manifest.json"
