"""주기 작업: 10분마다 색인, 매일 01시 야간 작업, 화면에서 등록한 저장소 준비. 실행: python -m teamcode.scheduler"""
import logging
import signal
import threading
import time
from datetime import datetime, timedelta

from . import db, duty, forge, harvest, index, nightly, repos
from .config import data_path, load

log = logging.getLogger("teamcode.scheduler")
_stop = threading.Event()


def due(last: datetime | None, now: datetime, hour: int) -> bool:
    """꺼져 있어 놓친 야간 작업은 다음 시작 직후 실행."""
    at = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    at = at if now >= at else at - timedelta(days=1)
    return last is None or last < at


def _prepare() -> None:
    """등록·갱신을 요청한 저장소를 바로 처리. 10분 색인이나 야간 작업이 길어져도 기다리지 않음."""
    at = 0.0
    while not _stop.is_set():
        if time.monotonic() >= at:              # 저장소 권한이나 Git 계정이 바뀌면 내장 Git 에도 30초 안에 적용
            try:
                forge.sync()
            except Exception as e:              # Git 서버가 아직 시작 중이거나 꺼진 경우 재시도
                log.warning("내장 Git 권한 맞추기 실패: %s", e)
            at = time.monotonic() + 30
        try:
            busy = repos.next_one()
        except Exception as e:                  # DB 중단 시 재시도
            log.warning("저장소 준비 확인 실패: %s", e)
            busy = False
        if not busy:
            _stop.wait(2)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: _stop.set())
    c, mark = load().get("schedule") or {}, data_path("run") / "nightly.last"
    if not mark.exists():                       # 설치 직후에는 다음 01시부터
        mark.write_text(datetime.now().isoformat())
    repos.recover()                             # 서버를 다시 시작하면서 중단된 준비를 처음부터 다시
    threading.Thread(target=_prepare, name="repos", daemon=True).start()
    while not _stop.is_set():
        try:
            duty.expire()                       # 응답이 끊긴 AI 팀원의 작업을 다시 대기로
            if due(datetime.fromisoformat(mark.read_text()), datetime.now(), c.get("nightly_hour", 1)):
                mark.write_text(datetime.now().isoformat())
                nightly.main()
            else:
                for r in db.rows("SELECT * FROM repos WHERE folder_key IS NULL AND NOT archived AND sync IN ('ready','failed') ORDER BY id"):
                    repos.tick(r)               # 저장소 1개의 오류가 나머지 색인을 막지 않음
                index.fill_embeddings()
            harvest.run()                       # 대화의 중요한 내용을 노하우로
        except Exception:
            log.exception("주기 작업 실패")
        _stop.wait(c.get("index_minutes", 10) * 60)


if __name__ == "__main__":
    main()
