"""격리 실행. 명령 1회마다 컨테이너 생성·삭제. 네트워크 없음, 권한 없음.

서버 설치: worker 는 Docker 에 접근하지 않고 runner 컨테이너에 요청(run → runner.py → execute).
개발·시험: TEAMCODE_RUNNER 가 없으면 이 프로세스가 직접 실행.
"""
import os
import re
import subprocess
import threading
import uuid
from pathlib import Path

import httpx

from .config import data_path, load

MAX_OUTPUT = 400_000
# 읽기 전용 저장소별 Maven 부품(/m2) + 이미지에 든 기본 부품(starter-pom.xml 용) + 임시 저장소(/tmp/m2) 연결. Maven 3.9 이상 필요
MVN = "mvn -o -B -ntp -Dstyle.color=never -Dmaven.repo.local=/tmp/m2 -Dmaven.repo.local.tail=/m2,/opt/tools/m2"
CLASSPATH = "org.apache.maven.plugins:maven-dependency-plugin:3.11.0:build-classpath"      # deploy/sandbox/starter.sh 와 같은 버전


def run(workdir: Path, repo: dict, script: str, timeout: int | None = None) -> tuple[int, str]:
    """(종료 코드, 출력). 시간 초과 시 종료 코드 124."""
    timeout = timeout or load().sandbox.timeout_s
    task = workdir.parent.name
    data_path("m2", repo["name"])
    if sock := os.environ.get("TEAMCODE_RUNNER"):
        return request(sock, {"action": "run", "task": task, "repo": repo["name"], "jdk": repo["jdk"], "script": script, "timeout": timeout})
    return execute(task, repo["name"], repo["jdk"], script, timeout)


def request(sock: str, body: dict) -> tuple[int, str]:
    with httpx.Client(transport=httpx.HTTPTransport(uds=sock), timeout=body["timeout"] + 120) as c:
        r = c.post("http://runner/", json=body)
    if r.status_code != 200:
        raise RuntimeError(f"격리 실행 거부: {r.text[:500]}")
    return r.json()["code"], r.json()["out"]


def _host(*parts: str) -> str:
    """Docker 가 보는 실제 경로. 컨테이너 안에서는 데이터 폴더의 호스트 경로가 다름."""
    return str(Path(os.environ.get("TEAMCODE_HOST_DATA") or load().data_dir, *parts))


def _check(repo: str, jdk: int, task: str = "x") -> None:
    # 경로 조작 차단: 이름만 받고 경로는 여기서 조립. 작업 폴더가 링크면 거부
    if not all(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._-]{0,99}", x) for x in (repo, task)) or not isinstance(jdk, int):
        raise ValueError("이름 형식 오류")


def execute(task: str, repo: str, jdk: int, script: str, timeout: int) -> tuple[int, str]:
    s = load().sandbox
    _check(repo, jdk, task)
    if (ws := Path(load().data_dir, "work", task, "ws")).is_symlink() or not ws.is_dir():
        raise ValueError("작업 폴더 없음")
    return _docker(["--network", "none", "--read-only", *_limits(), "--tmpfs", f"/tmp:rw,exec,size={s.tmp_size},mode=1777",
                    "-v", f"{_host('work', task, 'ws')}:/work", "-v", f"{_host('m2', repo)}:/m2:ro"], jdk, script, min(int(timeout), 3600))


def _limits() -> list[str]:
    s = load().sandbox
    return ["--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--cpus", str(s.cpus), "--memory", s.memory, "--memory-swap", s.memory,
            "--pids-limit", str(s.pids), "--ulimit", "fsize=2147483648"]


def warm(repo: str, jdk: int, timeout: int) -> tuple[int, str]:
    """저장소별 Maven 의존성 사전 수집. 유일하게 네트워크 사용(내부 Nexus 또는 인터넷). 저장소 코드의 빌드 설정을 실행."""
    _check(repo, jdk)
    settings = ["-v", f"{_host('m2-settings.xml')}:/settings.xml:ro"] if Path(load().data_dir, "m2-settings.xml").is_file() else []
    extra = os.environ.get("TEAMCODE_WARM_OPTS", "").split()
    return _docker([*_limits(), "-v", f"{_host('work', 'warm-' + repo, 'ws')}:/work", "-v", f"{_host('m2', repo)}:/m2", *settings, *extra], jdk,
                   f"mvn -B -ntp {'-s /settings.xml' if settings else ''} -Dmaven.repo.local=/m2 -Dmaven.test.failure.ignore=true "
                   f"test {CLASSPATH} -Dmdep.outputFile=/tmp/cp", timeout)


def _docker(opts: list[str], jdk: int, script: str, timeout: int) -> tuple[int, str]:
    uid = os.environ.get("TEAMCODE_UID") or os.getuid()
    gid = os.environ.get("TEAMCODE_GID") or os.getgid()
    if int(uid) == 0:
        raise RuntimeError("root 계정 실행 금지. 일반 계정 사용")
    name = f"teamcode-sb-{uuid.uuid4().hex[:12]}"
    p = subprocess.Popen(["docker", "run", "--rm", "--name", name, "--user", f"{uid}:{gid}", "-e", "HOME=/tmp", "-e", "LC_ALL=C.UTF-8", "-e", "TZ=Asia/Seoul",
                          *opts, "-w", "/work", "--entrypoint", "/bin/bash", f"{load().sandbox.image_prefix}:{jdk}", "-c", script],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    late = threading.Event()

    def stop() -> None:
        late.set()
        subprocess.run(["docker", "kill", name], capture_output=True)
    timer, out = threading.Timer(timeout, stop), b""
    timer.start()
    while part := p.stdout.read1(65536):        # 마지막 부분만 보관. 출력이 많아도 메모리·디스크 사용량 고정
        out = (out + part)[-MAX_OUTPUT:]
    code = p.wait()
    timer.cancel()
    text = out.decode(errors="replace")
    if late.is_set():
        return 124, text + "\n[시간 초과]"
    if code == 125:
        raise RuntimeError(f"샌드박스 시작 실패: {text[-500:]}")
    return code, text
