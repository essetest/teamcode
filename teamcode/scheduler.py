"""주기 작업: 10분마다 색인, 매일 01시 야간 작업. 실행: python -m teamcode.scheduler"""
import logging
import signal
import threading
from datetime import datetime, timedelta

from . import db, duty, harvest, index, nightly
from .config import data_path, load

log = logging.getLogger("teamcode.scheduler")
_stop = threading.Event()


def due(last: datetime | None, now: datetime, hour: int) -> bool:
    """꺼져 있어 놓친 야간 작업은 다음 시작 직후 실행."""
    at = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    at = at if now >= at else at - timedelta(days=1)
    return last is None or last < at


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: _stop.set())
    c, mark = load().get("schedule") or {}, data_path("run") / "nightly.last"
    if not mark.exists():                       # 설치 직후에는 다음 01시부터
        mark.write_text(datetime.now().isoformat())
    while not _stop.is_set():
        try:
            duty.expire()                       # 응답이 끊긴 AI 팀원의 작업을 다시 대기로
            if due(datetime.fromisoformat(mark.read_text()), datetime.now(), c.get("nightly_hour", 1)):
                mark.write_text(datetime.now().isoformat())
                nightly.main()
            else:
                for r in db.rows("SELECT * FROM repos WHERE folder_key IS NULL ORDER BY id"):
                    try:
                        index.index_repo(r)
                    except Exception as e:      # 저장소 1개의 오류가 나머지 색인을 막지 않도록 처리
                        log.warning("색인 실패 %s: %s", r["name"], e)
                index.fill_embeddings()
            harvest.run()                       # 대화의 중요한 내용을 노하우로
        except Exception:
            log.exception("주기 작업 실패")
        _stop.wait(c.get("index_minutes", 10) * 60)


if __name__ == "__main__":
    main()
