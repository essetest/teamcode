# 유일한 외부 입구. 허용 대역 밖 연결 거부, TLS, 웹·API·Git·개발서버 VS Code 주소 분배
FROM nginx:1.30.9-alpine
COPY nginx.conf.template /etc/nginx/templates/default.conf.template
COPY allow.sh /docker-entrypoint.d/05-allow.sh
RUN chmod +x /docker-entrypoint.d/05-allow.sh && mkdir -p /srv/downloads
COPY downloads /srv/downloads
# 버전이 바뀌어도 같은 주소로 내려받기
RUN cd /srv/downloads && ln -s team-code-*.vsix team-code.vsix
COPY opencode-LICENSE.txt /srv/downloads/opencode/LICENSE.txt
