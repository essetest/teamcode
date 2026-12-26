#!/usr/bin/env bash
# 반입 묶음 생성 (인터넷 연결 PC, Docker 필요). 설치·업그레이드 공용
# 사용: make-bundle.sh <출력 폴더> [--build] [--models] [--with git,gpu,embed]     환경변수 SIGN_KEY=<gpg 키 ID> 지정 시 서명
#   --build 이미지 새로 생성, --models 기본 모델 파일 포함, --with 선택 구성의 이미지 포함
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd); source "$root/deploy/versions.env"; v=$(cat "$root/VERSION")
command -v sha256sum >/dev/null || sha256sum() { shasum -a 256 "$@"; }; export COPYFILE_DISABLE=1     # macOS 전용 숨김 파일(._*) 제외
out=${1:?출력 폴더}; shift; models=0 build=0 with=""
while (($#)); do case $1 in --build) build=1;; --models) models=1;; --with) with=$2; shift;; *) echo "옵션 오류: $1"; exit 1;; esac; shift; done
[[ ! -e $out ]] || { echo "이미 있는 폴더: $out"; exit 1; }
mkdir -p "$out"/{images,models,manifest,source}; out=$(cd "$out" && pwd)
echo "대상 CPU: $(docker version -f '{{.Server.Arch}}'). 다른 종류의 서버에는 설치 불가 (Apple Silicon Mac = arm64, 일반 서버 = amd64)"
if ((build)); then "$root/scripts/build-images.sh"; fi
save() { echo "이미지 저장: $1"; docker save "${@:2}" | gzip -1 > "$out/images/$1.tar.gz"; }
docker image inspect "$PG_IMAGE" >/dev/null 2>&1 || docker pull -q "$PG_IMAGE"
save app "teamcode-server:$v" "teamcode-proxy:$v" "teamcode-ide:$v" "$PG_IMAGE"
save sandbox $(for j in $JDKS; do echo "teamcode-sandbox-java:$j"; done)
[[ ,$with, != *,git,* ]] || { docker pull -q "$GIT_IMAGE"; save git "$GIT_IMAGE"; }
[[ ,$with, != *,gpu,* ]] || { docker pull -q "$LLAMA_IMAGE"; save llama-cuda "$LLAMA_IMAGE"; }
[[ ,$with, != *,embed,* ]] || { docker pull -q "$LLAMA_CPU_IMAGE"; save llama-cpu "$LLAMA_CPU_IMAGE"; }
if ((models)); then
  hf() { docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -v "$out/models:/m" ${HF_OPTS:-} python:3.12-slim sh -c 'pip install -q --target /tmp/p huggingface_hub && PYTHONPATH=/tmp/p python -c "import sys;from huggingface_hub import hf_hub_download as d;d(sys.argv[1],sys.argv[2],local_dir=\"/m\")" "$@"' sh "$@"; }
  hf "$CODE_REPO" "$CODE_FILE"; hf "$EMBED_REPO" "$EMBED_FILE"; hf "$RERANK_REPO" "$RERANK_FILE"
fi
cp "$root"/deploy/{compose.yaml,teamcode.sh,versions.env} "$root"/{VERSION,LICENSE,NOTICE,THIRD-PARTY-NOTICES.md} "$root/scripts/verify.sh" "$out/"; chmod +x "$out"/*.sh
tar -C "$root" --owner=0 --group=0 --exclude=.git --exclude=__pycache__ --exclude=.venv --exclude='*.egg-info' --exclude=node_modules --exclude=dist --exclude=.pytest_cache \
  --exclude=deploy/sandbox/tools --exclude='deploy/images/code-server*' --exclude=deploy/images/extensions --exclude=deploy/images/downloads --exclude=deploy/images/opencode.bin -czf "$out/source/teamcode-$v.tar.gz" .
(cd "$out" && find . -type f ! -path './manifest/SHA256SUMS*' ! -path './models/.cache/*' -print0 | sort -z | xargs -0 sha256sum > manifest/SHA256SUMS)
if [[ -n ${SIGN_KEY:-} ]]; then gpg --yes --local-user "$SIGN_KEY" --detach-sign --armor "$out/manifest/SHA256SUMS"; else echo "경고: 서명 없음. 반입용은 SIGN_KEY 지정"; fi
du -sh "$out"
