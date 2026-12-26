# TeamCode 서버 이미지: gateway, worker, scheduler, runner, 관리 명령 공용. 생성: scripts/build-images.sh
FROM docker:29-cli AS docker
FROM ubuntu:24.04
RUN apt-get update -q && apt-get install -y -q --no-install-recommends python3-venv git openssh-client libnss-wrapper ca-certificates tzdata && rm -rf /var/lib/apt/lists/*
ENV TZ=Asia/Seoul LC_ALL=C.UTF-8 HOME=/tmp PYTHONUNBUFFERED=1 PATH=/opt/venv/bin:$PATH \
    TEAMCODE_DEFAULTS=/app/config/teamcode.yaml TEAMCODE_DB_DIR=/app/db
COPY --from=docker /usr/local/bin/docker /usr/local/bin/docker
COPY requirements.lock requirements-cloud.lock requirements-build.lock /app/
# extra_ca: 사내 TLS 검사 장비가 있는 환경에서만 지정
RUN --mount=type=secret,id=extra_ca,required=false,target=/run/extra_ca if [ -s /run/extra_ca ]; then export PIP_CERT=/run/extra_ca; fi; \
    python3 -m venv /opt/venv && /opt/venv/bin/pip install -q --no-cache-dir --require-hashes -r /app/requirements.lock -r /app/requirements-cloud.lock -r /app/requirements-build.lock
COPY pyproject.toml /app/
COPY teamcode /app/teamcode
COPY config /app/config
COPY db /app/db
COPY evals /app/evals
COPY LICENSE NOTICE THIRD-PARTY-NOTICES.md /app/
RUN /opt/venv/bin/pip install -q --no-cache-dir --no-index --no-build-isolation --no-deps /app
WORKDIR /app
