#!/usr/bin/env bash
# 예제 Git 저장소 생성. 사용: make-demo-repo.sh <생성할 bare 저장소 경로>
set -euo pipefail
src=$(cd "$(dirname "$0")/java-demo" && pwd); mkdir -p "$(dirname "$1")"; dst=$(cd "$(dirname "$1")" && pwd)/$(basename "$1"); tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
[[ ! -e $dst ]] || { echo "이미 존재: $dst"; exit 1; }
cp -r "$src/." "$tmp"; cd "$tmp"; rm -rf target
git init -q -b main; git add -A
git -c user.name=demo -c user.email=demo@example.invalid commit -qm "예제 초기 버전"; git tag demo-base
git clone -q --bare "$tmp" "$dst"; git -C "$dst" remote remove origin
echo "생성: $dst"
