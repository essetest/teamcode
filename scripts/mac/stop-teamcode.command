#!/bin/bash
# TeamCode 끄기: 이 도구로 켠 프로그램만 종료. oMLX 앱에서 따로 실행한 서버는 유지
set -euo pipefail
cd "$(dirname "$0")"; . ./settings.sh
f=$STATE_DIR/omlx.pid; pid=$(cat "$f" 2>/dev/null || true)
# 실행 번호가 다른 프로그램에 재사용될 수 있어, 이 도구의 로그 파일을 열고 있는 프로그램인지 확인 (oMLX 는 실행 후 명령 이름을 바꿈)
if [[ -n $pid ]] && lsof -a -p "$pid" "$STATE_DIR/omlx.log" >/dev/null 2>&1; then
  kill "$pid"; for _ in $(seq 30); do kill -0 "$pid" 2>/dev/null || break; sleep 1; done
  if kill -0 "$pid" 2>/dev/null; then echo "모델 서버가 아직 종료되지 않음 (프로세스 $pid)"; else echo "종료: 모델 서버"; : > "$f"; fi
fi
docker info >/dev/null 2>&1 || { echo "Docker Desktop 이 꺼져 있음. 컨테이너는 이미 중지된 상태"; exit 0; }
"$TEAMCODE_DIR/teamcode.sh" down
echo "종료 완료"
