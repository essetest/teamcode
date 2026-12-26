# 개발서버의 VS Code. 개발자 1명당 컨테이너 1개. 브라우저 접속(code-server) + 설치된 VS Code 의 원격 접속(SSH)
ARG JDK=21
FROM maven:3.9-eclipse-temurin-${JDK}
ARG CODE_SERVER
RUN apt-get update -q && apt-get install -y -q --no-install-recommends git openssh-server ripgrep less nano procps unzip && rm -rf /var/lib/apt/lists/* /etc/ssh/ssh_host_*
ADD code-server.tar.gz /opt/
RUN ln -s /opt/code-server-*/bin/code-server /usr/local/bin/code-server
COPY opencode.bin /opt/opencode/opencode
COPY extensions /opt/extensions
COPY ide-start.sh /usr/local/bin/ide-start
RUN chmod 755 /usr/local/bin/ide-start /opt/opencode/opencode && useradd -m -u 1500 -s /bin/bash dev
ENV TZ=Asia/Seoul LANG=C.UTF-8 TEAMCODE_OPENCODE=/opt/opencode/opencode
ENTRYPOINT ["ide-start"]
