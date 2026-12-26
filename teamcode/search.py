"""AI 가 보낸 정규식으로 파일 내용 검색. 별도 프로세스에서 실행하고 시간이 넘으면 강제 종료.

이유: 되추적이 많은 정규식은 끝나지 않을 수 있고, Python 의 정규식은 실행 중 다른 스레드까지 멈춤 → 같은 프로세스에서 실행하면 worker 전체가 정지.
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

LIMIT, SECONDS = 80, 20


def run(root: Path, files: list[str], pattern: str) -> str:
    try:
        p = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve())], input=json.dumps([str(root), files, pattern]).encode(),
                           capture_output=True, timeout=SECONDS, env={"PATH": os.environ.get("PATH", ""), "LC_ALL": "C.UTF-8"})
    except subprocess.TimeoutExpired as e:
        raise ValueError(f"검색 시간 {SECONDS}초 초과. 더 단순한 검색어 사용") from e
    if p.returncode:
        raise ValueError(f"검색 실패: {p.stderr.decode(errors='replace')[-300:]}")
    return p.stdout.decode()


def find(root: str, files: list[str], pattern: str) -> str:
    rx, out, top = re.compile(pattern), [], Path(root).resolve()
    for f in files:
        p = (top / f).resolve()                 # 작업 폴더 밖을 가리키는 링크와 일반 파일이 아닌 항목 제외
        if not p.is_relative_to(top) or not p.is_file() or p.stat().st_size > 1_000_000:
            continue
        for i, s in enumerate(p.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            if len(s) < 2000 and rx.search(s):
                out.append(f"{f}:{i}: {s.strip()[:200]}")
                if len(out) >= LIMIT:
                    return "\n".join(out) + "\n... 이하 생략"
    return "\n".join(out) or "일치 항목 없음"


if __name__ == "__main__":
    sys.stdout.buffer.write(find(*json.load(sys.stdin.buffer)).encode())
