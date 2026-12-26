# 이 Mac 의 실행 설정. 경로나 모델이 바뀌면 이 파일만 수정
MODEL_PATH="$HOME/.omlx/models/mlx-community/Muse-Glimmer-1.5-30B-oQ4e"   # MLX 형식 모델 폴더
LLM_PORT=18080
NEED_GB=24                                         # 모델 적재에 필요한 여유 메모리
CACHE_SIZE=20GB                                    # 이전 입력을 다시 계산하지 않기 위한 디스크 저장 공간 한도
OMLX=$(command -v omlx || echo /Applications/oMLX.app/Contents/MacOS/omlx-cli)
[ -x "$OMLX" ] || OMLX="$HOME/.local/bin/omlx"
TEAMCODE_DIR=${TEAMCODE_HOME:-$HOME/teamcode}      # 설치 폴더 (pc-setup.sh 가 생성)
if [ -z "${TEAMCODE_HOME:-}" ] && [ -f ../.env ]; then TEAMCODE_DIR=$(cd .. && pwd); fi     # 다른 위치에 설치한 경우
STATE_DIR="$TEAMCODE_DIR/mac/state"                # 실행 번호·로그·모델 서버 자료 보관
