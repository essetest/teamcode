#!/usr/bin/env bash
# 소스 개발·시험용. 서버 운영은 deploy/teamcode.sh 사용
# 사용: dev.sh setup | test [pytest 옵션] | gateway | stop      준비: python3.12+, Docker, scripts/build-images.sh sandbox
set -euo pipefail
cd "$(dirname "$0")/.."; set -a; . config/dev.env; set +a
name=teamcode-dev-db run=$TEAMCODE_DATA_DIR/run; mkdir -p "$run"
db() {
  docker start $name >/dev/null 2>&1 || docker run -d --name $name -e POSTGRES_USER=teamcode -e POSTGRES_DB=teamcode -e POSTGRES_PASSWORD="$TEAMCODE_DB_PASSWORD" \
    -p "127.0.0.1:${TEAMCODE_DB_PORT:-5433}:5432" --shm-size 256m pgvector/pgvector:pg17 >/dev/null
  until docker exec $name pg_isready -qh 127.0.0.1 -U teamcode; do sleep 1; done
  .venv/bin/teamcode-admin init-db
}
mock() {   # 가짜 모델 서버: 실제 모델 없이 전체 흐름 시험
  curl -fs -o /dev/null "$TEAMCODE_LLM_URL/health" && return
  $(command -v setsid || true) nohup .venv/bin/uvicorn --app-dir tools mock_llm:app --port "${TEAMCODE_LLM_URL##*:}" >> "$run/mock.log" 2>&1 < /dev/null & echo $! > "$run/mock.pid"
  until curl -fs -o /dev/null "$TEAMCODE_LLM_URL/health"; do sleep 0.5; done
}
case ${1:-} in
  setup) for py in python3 python3.14 python3.13 python3.12 none; do "$py" -c 'import sys; sys.exit(sys.version_info < (3, 12))' 2>/dev/null && break; done   # macOS 기본 python3 은 3.9
    [[ $py != none ]] || { echo "Python 3.12 이상 필요. Mac: brew install python@3.13"; exit 1; }
    [[ -x .venv/bin/python ]] || "$py" -m venv .venv; .venv/bin/pip install -q --require-hashes -r requirements.lock -r requirements-cloud.lock; .venv/bin/pip install -q pytest; .venv/bin/pip install -q --no-deps -e .; db
    if [[ ! -d $TEAMCODE_DATA_DIR/java-demo.git ]]; then       # 예제 저장소와 Maven 의존성 (인터넷 또는 내부 Nexus 필요)
      samples/make-demo-repo.sh "$TEAMCODE_DATA_DIR/java-demo.git"; .venv/bin/teamcode-admin repo-add java-demo "$TEAMCODE_DATA_DIR/java-demo.git"
    fi
    .venv/bin/teamcode-admin repo-warm java-demo ;;
  test) shift; db; mock; TEAMCODE_TEST=1 .venv/bin/python -m pytest -q "$@" ;;
  gateway) db; mock; exec .venv/bin/python -m teamcode.gateway ;;
  stop) [[ ! -s $run/mock.pid ]] || { kill "$(cat "$run/mock.pid")" 2>/dev/null || true; : > "$run/mock.pid"; }; docker stop $name >/dev/null ;;
  *) sed -n '3p' "$0"; exit 1 ;;
esac
