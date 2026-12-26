"""격리 실행 담당 프로세스. Docker 소켓을 가진 유일한 컨테이너. 실행: python -m teamcode.runner

Docker 소켓은 서버 전체 권한과 같으므로 네트워크가 없는 이 프로세스에만 연결.
worker 는 같은 폴더의 유닉스 소켓으로 정해진 요청 2가지(run, warm)만 전달. 이미지·마운트·권한은 요청으로 바꿀 수 없음.
"""
import json
import logging
import os
import socket
import socketserver
import subprocess
from http.server import BaseHTTPRequestHandler
from pathlib import Path

from . import sandbox

log = logging.getLogger("teamcode.runner")


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        try:
            b = json.loads(self.rfile.read(min(int(self.headers["Content-Length"]), 1_000_000)))
            if b["action"] == "run":
                code, out = sandbox.execute(b["task"], b["repo"], b["jdk"], b["script"], b["timeout"])
            elif b["action"] == "warm":
                code, out = sandbox.warm(b["repo"], b["jdk"], b["timeout"])
            else:
                raise ValueError("알 수 없는 요청")
            self._send(200, {"code": code, "out": out})
        except (ValueError, KeyError, TypeError) as e:
            self._send(400, {"error": str(e)})
        except Exception as e:
            log.exception("실행 실패")
            self._send(500, {"error": str(e)})

    def _send(self, status: int, body: dict) -> None:
        raw = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def address_string(self) -> str:
        return "worker"

    def log_message(self, fmt, *args) -> None:
        log.info(fmt, *args)


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


def host_data() -> str:
    """Docker 가 아는 /data 의 실제 위치. Docker Desktop(WSL)은 설치 폴더 경로와 다르므로 자기 컨테이너 정보에서 확인."""
    p = subprocess.run(["docker", "inspect", "-f", '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Source}}{{end}}{{end}}',
                        socket.gethostname()], capture_output=True, text=True, timeout=30)
    return p.stdout.strip() or os.environ["TEAMCODE_HOST_DATA"]


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    os.environ["TEAMCODE_HOST_DATA"] = host_data()
    log.info("자료 폴더: %s", os.environ["TEAMCODE_HOST_DATA"])
    path = Path(os.environ["TEAMCODE_RUNNER"])
    path.unlink(missing_ok=True)
    with Server(str(path), Handler) as s:
        path.chmod(0o666)                       # 이 폴더는 worker·scheduler·runner 컨테이너에만 연결
        log.info("시작: %s", path)
        s.serve_forever()


if __name__ == "__main__":
    main()
