#!/usr/bin/env bash
# Ubuntu 24.04 기본 패키지 묶음. 사용: fetch-debs.sh <묶음 폴더>/debs   (서버에 Docker 가 없을 때)
# 대상 서버의 CPU 가 ARM 이면 DEB_ARCH=arm64. Mac 에서 실행해도 기본값은 일반 서버용(amd64)
# 깨끗한 컨테이너 기준 의존성 전체 수집. 설치: sudo apt-get install -y ./debs/*.deb
set -euo pipefail
mkdir -p "$1"; out=$(cd "$1" && pwd)
docker run --rm --platform "linux/${DEB_ARCH:-amd64}" ${DEB_DOCKER_OPTS:-} -v "$out:/out" ubuntu:24.04 bash -c "
  apt-get update -q && apt-get install -y -q --download-only --no-install-recommends \
    docker.io docker-compose-v2 docker-buildx openssl gnupg curl
  cp /var/cache/apt/archives/*.deb /out/ && chown -R $(id -u):$(id -g) /out"
echo "$(ls "$out" | wc -l)개 저장: $out"
