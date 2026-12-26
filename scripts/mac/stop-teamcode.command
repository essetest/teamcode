#!/bin/bash
# TeamCode 끄기: 이 도구로 켠 프로그램만 종료. oMLX 앱에서 따로 실행한 서버는 유지
set -euo pipefail
cd "$(dirname "$0")"; . ./settings.sh
L=$(sed -n 's/^TEAMCODE_LANG=//p' "$TEAMCODE_DIR/.env" 2>/dev/null | tail -1 || true)
say() { case $L in en) echo "${2:-$1}" ;; ja) echo "${3:-$1}" ;; *) echo "$1" ;; esac; }      # 한국어, 영어, 일본어 순서. 화면 언어 1개만 출력
f=$STATE_DIR/omlx.pid; pid=$(cat "$f" 2>/dev/null || true)
# 실행 번호가 다른 프로그램에 재사용될 수 있어, 이 도구의 로그 파일을 열고 있는 프로그램인지 확인 (oMLX 는 실행 후 명령 이름을 바꿈)
if [[ -n $pid ]] && lsof -a -p "$pid" "$STATE_DIR/omlx.log" >/dev/null 2>&1; then
  kill "$pid"; for _ in $(seq 30); do kill -0 "$pid" 2>/dev/null || break; sleep 1; done
  if kill -0 "$pid" 2>/dev/null; then say "모델 서버가 아직 종료되지 않음 (프로세스 $pid)" "The model server is still running (process $pid)" "モデルサーバーがまだ終了していません (プロセス $pid)"; else say "종료: 모델 서버" "Stopped: model server" "終了: モデルサーバー"; : > "$f"; fi
fi
docker info >/dev/null 2>&1 || { say "Docker Desktop 이 꺼져 있음. 컨테이너는 이미 중지된 상태" "Docker Desktop is not running, so the containers are already stopped" "Docker Desktop が起動していません。コンテナーは既に停止しています"; exit 0; }
"$TEAMCODE_DIR/teamcode.sh" down
say "종료 완료" "Stopped" "終了しました"
