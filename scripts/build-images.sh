#!/usr/bin/env bash
# 컨테이너 이미지 생성 (인터넷 필요). 사용: build-images.sh [server|proxy|sandbox|ide ...]   생략 시 전체
# 사내 TLS 검사 장비 사용 시: EXTRA_CA=<인증서 파일>  추가 docker build 옵션: BUILD_OPTS
set -euo pipefail
L=${TEAMCODE_SHOW_LANG:-ko}; say() { case $L in en) echo "${2:-$1}" ;; ja) echo "${3:-$1}" ;; *) echo "$1" ;; esac; }      # 한국어, 영어, 일본어 순서. 화면 언어 1개만 출력
root=$(cd "$(dirname "$0")/.." && pwd); source "$root/deploy/versions.env"; v=$(cat "$root/VERSION")
read -ra opt <<< "${BUILD_OPTS:-}"; ca=(); [[ -z ${EXTRA_CA:-} ]] || ca=(--secret "id=extra_ca,src=$EXTRA_CA"); cd "$root/deploy/images"
targets=("$@"); ((${#targets[@]})) || targets=(server proxy sandbox ide)
arch=$(docker version -f '{{.Server.Arch}}'); case $arch in amd64) ocarch=x64;; arm64) ocarch=arm64;; *) say "지원하지 않는 CPU: $arch" "Unsupported CPU: $arch" "対応していないCPU: $arch"; exit 1;; esac   # Apple Silicon Mac = arm64
vsix=$root/vscode-extension/team-code-$(sed -n 's/^  "version": "\(.*\)",$/\1/p' "$root/vscode-extension/package.json").vsix      # 확장은 3자리 번호만 가능하므로 서버(VERSION)와 다를 수 있음
make_vsix() {   # VS Code 확장 묶음. 없거나 소스가 더 새로우면 Node 컨테이너에서 생성 (Node.js 설치 불필요). 사내 npm 저장소 등 추가 옵션: NPM_OPTS
  [[ ! -f $vsix || -n $(cd "$root/vscode-extension" && find src media i18n opencode-plugin manifest.mjs package.nls*.json package.json package-lock.json README.md THIRD-PARTY-NOTICES.md -newer "$vsix" | head -1) ]] || return 0
  say "== VS Code 확장" "== VS Code extension" "== VS Code拡張機能"; docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -v "$root/vscode-extension:/w" -w /w ${NPM_OPTS:-} node:22 sh -c 'npm ci --no-audit --no-fund && npm run package'
}
for t in "${targets[@]}"; do
  echo "== $t"
  case $t in
    server) docker build -q ${opt[@]+"${opt[@]}"} ${ca[@]+"${ca[@]}"} -f server.Dockerfile -t "teamcode-server:$v" "$root" ;;
    proxy) make_vsix; "$root/scripts/fetch-opencode.sh"; mkdir -p downloads; rm -f downloads/team-code-*.vsix; cp "$vsix" downloads/
      docker build -q ${opt[@]+"${opt[@]}"} -f proxy.Dockerfile -t "teamcode-proxy:$v" . ;;
    sandbox) cd "$root/deploy/sandbox"; mvn=(docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -e MAVEN_CONFIG=/tmp/.m2 -v "$PWD:/w" -w /w ${MVN_OPTS:-} maven:3.9-eclipse-temurin-21 mvn -Dmaven.repo.local=/tmp/m2)
      for p in jacoco pitest spotbugs findsecbugs; do
        [[ -d tools/$p ]] || "${mvn[@]}" -q -B -f tools-pom.xml -P "$p" org.apache.maven.plugins:maven-dependency-plugin:3.11.0:copy-dependencies -DoutputDirectory="tools/$p"
      done
      [[ -f tools/jacoco/jacocoagent.jar ]] || { mv tools/jacoco/org.jacoco.agent-*-runtime.jar tools/jacoco/jacocoagent.jar; mv tools/jacoco/org.jacoco.cli-*-nodeps.jar tools/jacoco/jacococli.jar; }
      if [[ ! -f tools/m2.ok || "$root/teamcode/starter-pom.xml" -nt tools/m2.ok || starter.sh -nt tools/m2.ok ]]; then       # 빈 저장소용 기본 Maven 부품
        mkdir -p tools; rm -rf tools/m2 tools/m2.ok; cp "$root/teamcode/starter-pom.xml" tools/
        docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -e MAVEN_CONFIG=/tmp/.m2 -v "$PWD:/w" ${MVN_OPTS:-} maven:3.9-eclipse-temurin-21 bash /w/starter.sh /w/tools/starter-pom.xml /w/tools/m2; touch tools/m2.ok
      fi
      for j in $JDKS; do docker build -q ${opt[@]+"${opt[@]}"} --build-arg "JDK=$j" -t "teamcode-sandbox-java:$j" .; done
      cd "$root/deploy/images" ;;
    ide) # 확장: Team Code + extensions 폴더에 넣은 VSIX (예: Java 언어 확장)
      make_vsix; mkdir -p extensions; rm -f extensions/team-code-*.vsix; cp "$vsix" extensions/
      [[ -f code-server.tar.gz && $(cat code-server.version 2>/dev/null) == "$CODE_SERVER-$arch" ]] || { curl -fL --retry 3 -o code-server.tar.gz \
        "https://github.com/coder/code-server/releases/download/v$CODE_SERVER/code-server-$CODE_SERVER-linux-$arch.tar.gz"; echo "$CODE_SERVER-$arch" > code-server.version; }
      "$root/scripts/fetch-opencode.sh"; gunzip -c "downloads/opencode/opencode-$OPENCODE-linux-$ocarch.gz" > opencode.bin
      docker build -q ${opt[@]+"${opt[@]}"} -f ide.Dockerfile -t "teamcode-ide:$v" . ;;
    *) say "대상 오류: $t" "Unknown target: $t" "対象エラー: $t"; exit 1 ;;
  esac
done
