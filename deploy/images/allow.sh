#!/bin/sh
# TEAMCODE_VPN_NETWORKS(쉼표 구분)를 nginx 허용 목록으로 변환. 비어 있으면 전체 거부, 일반 접속(전체 허용)은 0.0.0.0/0
set -eu
for n in $(echo "${TEAMCODE_VPN_NETWORKS:-}" | tr ',' ' '); do
  case $n in *[!0-9a-fA-F:./]*) echo "허용 대역 형식 오류: $n" >&2; exit 1 ;; esac      # nginx 설정에 다른 내용이 섞이는 상황 방지
done
{ for n in $(echo "${TEAMCODE_VPN_NETWORKS:-}" | tr ',' ' '); do echo "allow $n;"; done; echo "allow 127.0.0.1;"; echo "deny all;"; } > /etc/nginx/allow.conf
if [ "${TEAMCODE_TLS:-on}" = on ]; then
  { echo "ssl_certificate /etc/nginx/tls/server.crt;"; echo "ssl_certificate_key /etc/nginx/tls/server.key;"; echo "ssl_protocols TLSv1.2 TLSv1.3;"; } > /etc/nginx/tls.conf
  export_ssl="ssl"
else : > /etc/nginx/tls.conf; export_ssl=""; fi
sed -i "s/@SSL@/$export_ssl/" /etc/nginx/templates/default.conf.template
