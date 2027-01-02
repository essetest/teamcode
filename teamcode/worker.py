"""위임 작업 처리 프로세스. 실행: python -m teamcode.worker"""
import logging
import signal
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from . import agent, collab, db, duty, jobs, verifier
from .config import load
from .mask import mask

log = logging.getLogger("teamcode.worker")
_stop = threading.Event()


def claim() -> dict | None:
    """대기 작업 1건 확보. SKIP LOCKED 로 중복 처리 방지. VS Code·외부 AI 팀원의 작업은 제출한 뒤의 검증만 담당."""
    # 소스나 Maven 부품을 받는 중인 저장소의 작업은 끝날 때까지 대기
    return db.row("""UPDATE tasks SET status = CASE WHEN source='manual' OR submitted THEN 'verifying' ELSE 'running' END, started_at=coalesce(CASE WHEN submitted THEN started_at END, now())
        WHERE id = (SELECT id FROM tasks t WHERE status='queued' AND (not_before IS NULL OR not_before <= now())
          AND NOT EXISTS (SELECT 1 FROM repos r WHERE r.id=t.repo_id AND r.sync IN ('queued','running') AND r.folder_key IS NULL AND NOT r.archived)
          AND (submitted OR assignee_id IS NULL OR EXISTS
            (SELECT 1 FROM users a JOIN users s ON s.id=a.sponsor_id WHERE a.id=t.assignee_id AND a.runner='server' AND a.active AND s.active))
          ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1) RETURNING *""")


def process(task: dict) -> None:
    """작업 1건 처리. 실패로 끝나면 바로 실패 노하우로 저장(통과한 작업은 사람이 검토한 뒤 저장)."""
    if task["collab_id"]:                       # 노하우는 협업이 끝날 때 한 번만 정리
        collab.process(task)
        return
    if task["submitted"]:
        _verify(task, duty.verify)
    elif task["source"] == "manual":
        verify_manual(task)
    else:
        agent.run_task(task)
    duty.learn(task["id"])


def verify_manual(task: dict) -> None:
    """대화형 작업: 개발자가 보낸 변경분 검증."""
    def check(task: dict) -> None:
        repo = db.row("SELECT * FROM repos WHERE id=%s", task["repo_id"])
        diff = db.row("SELECT ai_diff FROM patches WHERE task_id=%s", task["id"])["ai_diff"]
        result = verifier.verify(repo, task["base_commit"], diff, task["kind"], task["target"], strict=False)
        agent.record_result(task["id"], diff, result, task["summary"] or "")
    _verify(task, check)


def _verify(task: dict, fn) -> None:
    try:
        fn(task)
    except Exception as e:                      # 검증 환경의 오류는 개발 노하우가 아니므로 기억에서 제외
        db.run("UPDATE tasks SET status='failed', grade='C', learn=false, error=%s, finished_at=now() WHERE id=%s",
               db.clean(mask(f"{type(e).__name__}: {e}"))[:4000], task["id"])


def recover() -> int:
    """비정상 종료분 재시도. VS Code·외부 AI 팀원이 진행 중인 작업(기한 있음)은 유지."""
    n = db.run("UPDATE tasks SET status='queued' WHERE status='verifying' OR status='running' AND lease_until IS NULL")
    db.run("DELETE FROM steps WHERE task_id IN (SELECT id FROM tasks WHERE status='queued')")
    return n


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: _stop.set())
    size = load().sandbox.concurrency
    log.info("시작: 동시 작업 %d, 재대기 %d건, 업무 %d건", size, recover(), jobs.recover())
    free = threading.Semaphore(size)
    seen = 0.0
    with ThreadPoolExecutor(size) as pool:
        while not _stop.is_set():
            if not free.acquire(timeout=1):
                continue
            try:
                if time.monotonic() - seen > 10:
                    seen = time.monotonic()
                    collab.sweep()
                task, run = claim(), process
                if not task:
                    task, run = jobs.claim(), jobs.process
            except Exception as e:              # DB 중단 시 재시도
                log.warning("DB 접속 실패, 5초 후 재시도: %s", e)
                free.release()
                time.sleep(5)
                continue
            if not task:
                free.release()
                _stop.wait(2)
                continue
            log.info("처리 시작 %s", task["id"])
            pool.submit(run, task).add_done_callback(lambda _f, t=task["id"]: (free.release(), log.info("처리 종료 %s", t)))
        log.info("종료 요청: 진행 중 작업 완료 대기")


if __name__ == "__main__":
    main()
