#!/bin/bash
# 개발자 컨테이너 시작: 일반 계정으로 code-server 와 sshd 실행. 홈 폴더(/home/dev)는 볼륨이므로 업그레이드 후에도 유지
set -euo pipefail
cd ~; mkdir -p .ssh .hostkeys workspace .local/share/code-server/{User,Machine}; chmod 700 .ssh .hostkeys
for f in /opt/extensions/*.vsix; do                     # 이미지에 포함된 확장 설치·갱신
  [[ -f $f ]] || continue
  m=.installed-$(basename "$f"); [[ -f $m && ! $f -nt $m ]] || { code-server --install-extension "$f" --force >/dev/null && touch "$m"; }
done
# 서버 주소는 관리자가 지정. 키는 개발자가 최초 1회 입력
cat > .local/share/code-server/Machine/settings.json <<EOF
{"teamcode.serverUrl": "$TEAMCODE_URL", "telemetry.telemetryLevel": "off", "extensions.autoUpdate": false, "extensions.autoCheckUpdates": false, "update.mode": "none", "chat.disableAIFeatures": true, "workbench.startupEditor": "none"}
EOF
mkdir -p .vscode-server/data/Machine; cp .local/share/code-server/Machine/settings.json .vscode-server/data/Machine/settings.json
[[ -f .hostkeys/ed25519 ]] || ssh-keygen -q -t ed25519 -N '' -f .hostkeys/ed25519
touch .ssh/authorized_keys; chmod 600 .ssh/authorized_keys
allow=(); for n in ${TEAMCODE_VPN_NETWORKS//,/ }; do allow+=(-o "AllowUsers=dev@$n"); done     # 허용 대역 밖 접속 거부
/usr/sbin/sshd -f /dev/null "${allow[@]}" -h ~/.hostkeys/ed25519 -p 2222 -o UsePAM=no -o PasswordAuthentication=no -o KbdInteractiveAuthentication=no \
  -o AllowAgentForwarding=no -o "SetEnv=TEAMCODE_OPENCODE=$TEAMCODE_OPENCODE JAVA_HOME=$JAVA_HOME PATH=$PATH" -o PidFile=none -o "Subsystem=sftp internal-sftp"
export EXTENSIONS_GALLERY='{"serviceUrl":"","itemUrl":""}'      # 확장 장터 접속 차단
exec code-server --bind-addr 0.0.0.0:8080 --auth password --disable-telemetry --disable-update-check --disable-workspace-trust ~/workspace
