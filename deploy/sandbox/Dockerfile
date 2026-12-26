# 사용: scripts/build-images.sh sandbox
ARG JDK=21
FROM maven:3.9-eclipse-temurin-${JDK}
COPY tools /opt/tools
# 실행 시 --user, --read-only, --network none 적용. 이미지 안에 계정·비밀 정보 없음
WORKDIR /work
