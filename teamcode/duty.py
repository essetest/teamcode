"""AI 팀원의 작업 처리: 배정 → 확보 → 제출 → 격리 검증 → (실패 시) 재수정 → 사람의 검토 → 노하우.

server 팀원은 worker 가 처음부터 끝까지 실행. vscode·mcp 팀원은 자기 자리에서 작업하고 변경분만 제출.
어느 방식이든 같은 검증과 같은 검토를 거치며, 저장소에 직접 쓰는 권한은 없음.
"""
import hashlib
import logging
import re
import uuid

from . import db, gitops, index, members, nightly, providers, secure, sessions, team, verifier
from .mask import mask

log = logging.getLogger("teamcode.duty")
MAX_DIFF = 5_000_000


# ── 배정 ───────────────────────────────────────────────
def assignee(name: str, repo_id: int) -> dict:
    """작업을 맡길 AI 팀원. 이 저장소에서 일할 수 없는 상태면 맡기는 시점에 이유 안내."""
    r = db.row("SELECT id FROM users WHERE name=%s AND kind='ai'", name)
    u = r and members.get(r["id"])
    if not u:
        raise LookupError(f"AI 팀원 없음: {name}")
    if not u["active"]:
        raise PermissionError(f"중지된 AI 팀원: {name}")
    if repo_id not in members.repo_ids(u):
        raise PermissionError(f"{name} 은(는) 이 저장소의 작업 불가. AI 팀원과 책임자({u['sponsor']})의 저장소 권한, 외부 전송 허용 확인")
    if u["runner"] != "mcp":
        members.choose(u, repo_id)
    return u


def mine(u: dict, tid: str, *status: str) -> dict:
    t = db.row("SELECT * FROM tasks WHERE id=%s AND assignee_id=%s", tid, u["id"])
    if not t or t["repo_id"] not in members.repo_ids(u):
        raise LookupError("맡은 작업 아님")
    if status and t["status"] not in status:
        raise ValueError(f"작업 상태가 {t['status']} 이므로 처리 불가" + (". 검증 결과를 기다린 뒤 진행" if t["submitted"] and t["status"] in ("queued", "verifying") else ""))
    return t


def claim(u: dict, tid: str | None = None, repo_id: int | None = None) -> dict | None:
    """대기 작업 1건 확보. tid 를 지정하면 그 작업만, 이미 하던 작업이면 이어서 진행."""
    expire()
    ids = [i for i in members.repo_ids(u) if repo_id in (None, i)]
    old = db.row("""SELECT id, status FROM tasks WHERE assignee_id=%s AND repo_id = ANY(%s) AND NOT submitted
        AND (%s::text IS NULL AND status='queued' OR id=%s AND status IN ('queued','running')) ORDER BY created_at LIMIT 1""", u["id"], ids, tid, tid)
    t = old and db.row("""UPDATE tasks SET status='running', started_at=coalesce(started_at, now()), lease_until=now() + make_interval(mins => %s),
        draft=CASE WHEN status='queued' THEN '{}' ELSE draft END WHERE id=%s AND status=%s RETURNING *""", members.cfg("lease_minutes", 60), old["id"], old["status"])
    if not t:                                   # 대기 작업이 없거나 그 사이 다른 창이 먼저 확보
        return None
    repo = db.row("SELECT * FROM repos WHERE id=%s", t["repo_id"])
    try:
        head = gitops.fetch(repo)
    except Exception:                           # Git 서버 중단: 다음 확인 때 다시 시도
        db.run("UPDATE tasks SET status='queued', lease_until=NULL WHERE id=%s", t["id"])
        raise
    try:
        base = gitops.rev(repo, t["base_commit"]) if t["base_commit"] else head
    except RuntimeError as e:
        db.run("UPDATE tasks SET status='failed', learn=false, lease_until=NULL, error=%s, finished_at=now() WHERE id=%s", f"기준 브랜치·커밋 없음: {e}"[:500], t["id"])
        return None
    v = u["model"] or "외부 AI" if u["runner"] == "mcp" else members.choose(u, t["repo_id"])["name"]
    db.run("UPDATE tasks SET base_commit=%s, model_version=%s WHERE id=%s", base, v, t["id"])
    return {**t, "base_commit": base, "model_version": v, "repo": repo["name"], "branch": repo["branch"]}


def renew(u: dict, tid: str) -> dict:
    t = mine(u, tid)
    db.run("UPDATE tasks SET lease_until=now() + make_interval(mins => %s) WHERE id=%s AND status='running'", members.cfg("lease_minutes", 60), tid)
    return t


def release(u: dict, tid: str, reason: str, retry: bool) -> str:
    """작업 중단. retry: 프로그램·서버 문제이므로 다시 대기. 아니면 AI 가 해결하지 못한 작업이므로 실패 사례로 저장."""
    mine(u, tid, "running")
    why = mask(reason.strip())[:2000] or "이유 없음"
    if retry:
        return db.row(f"UPDATE tasks SET {_LOST}, error=%s WHERE id=%s RETURNING status", *_lost(), f"작업 중단: {why}", tid)["status"]
    db.run("UPDATE tasks SET status='failed', grade='C', lease_until=NULL, error=%s, finished_at=now() WHERE id=%s", f"작업 중단: {why}", tid)
    learn(tid)
    return "failed"


# 다시 대기. 여러 번 반복되면 실패로 정리하되 개발 노하우는 아니므로 기억에서 제외
_LOST = """lost=lost+1, lease_until=NULL, status=CASE WHEN lost+1 >= %s THEN 'failed' ELSE 'queued' END, learn=lost+1 < %s,
    finished_at=CASE WHEN lost+1 >= %s THEN now() END"""


def _lost() -> list[int]:
    return [members.cfg("max_lost", 3)] * 3


def expire() -> int:
    """기한 안에 소식이 없는 작업 정리."""
    return db.run(f"UPDATE tasks SET {_LOST}, error='담당 AI 팀원의 응답 없음' WHERE status='running' AND lease_until < now()", *_lost())


# ── 노하우 제공 ────────────────────────────────────────
def use(tid: str, memory_ids: list[int], rule_ids: list[int] = ()) -> None:
    """작업에 제공한 노하우 기록. 결과가 나오면 사례별 효과로 집계."""
    have = db.row("SELECT memory_ids FROM tasks WHERE id=%s", tid)["memory_ids"]
    db.run("UPDATE memories SET used=used+1, last_used=now() WHERE id = ANY(%s)", [i for i in memory_ids if i not in have])
    db.run("""UPDATE tasks SET memory_ids = memory_ids || array(SELECT unnest(%s::bigint[]) EXCEPT SELECT unnest(memory_ids)),
        rule_ids = rule_ids || array(SELECT unnest(%s::int[]) EXCEPT SELECT unnest(rule_ids)) WHERE id=%s""", list(memory_ids), list(rule_ids), tid)


def brief(u: dict, t: dict) -> dict:
    """작업 시작 자료: 승인 규칙과 관련 노하우."""
    found = sessions.find_knowledge(t["instruction"], t["repo_id"], members.repo_ids(u))
    rules, _ = team.applicable(t["repo_id"], t["instruction"])
    use(t["id"], [m["id"] for m in found], [r["id"] for r in rules])
    return {"rules": team.rules_text(rules), "knowledge": sessions.knowledge_text(found), "secure": secure.brief(t["repo_id"], t["instruction"]), "refs": [m["id"] for m in found]}


def before_edit(t: dict, path: str, change: str = "") -> str:
    """이 파일의 과거 실패와 아직 전달하지 않은 모듈 규칙."""
    now = db.row("SELECT memory_ids, rule_ids FROM tasks WHERE id=%s", t["id"])
    items = sessions.past_failures(t["repo_id"], [path], f"{t['instruction']}\n{change}", now["memory_ids"])
    rules = team.module_rules(t["repo_id"], path, now["rule_ids"])
    use(t["id"], [m["id"] for m in items], [r["id"] for r in rules])
    return sessions.caution_text(path, items, rules)


# ── 제출·검증 ──────────────────────────────────────────
def submit(u: dict, tid: str, diff: str, summary: str) -> dict:
    """변경분 제출. 기준 커밋에 적용할 수 없는 변경분은 검증 횟수를 쓰지 않고 바로 거절."""
    t = mine(u, tid, "running")
    diff = diff.replace("\0", "")
    if re.search(r"^diff --git .*\r$", diff, re.M):       # 전송 과정에서 바뀐 줄 끝만 복원. 파일 자체의 Windows 줄 끝은 유지
        diff = diff.replace("\r\n", "\n")
    if not diff.strip() or not verifier.parse_diff(diff):
        raise ValueError("변경분 없음. git diff 형식(diff --git …)으로 제출")
    if len(diff) > MAX_DIFF:
        raise ValueError("변경분 크기 초과")
    repo, ws = db.row("SELECT * FROM repos WHERE id=%s", t["repo_id"]), None
    try:
        ws = gitops.Workspace(repo, t["base_commit"], f"submit-{uuid.uuid4().hex[:8]}")
        ws.apply(diff)
        diff = ws.diff()                                    # 프로그램마다 다른 표기(이름 변경, 한글 경로)를 같은 형식으로 통일
    except RuntimeError as e:
        raise ValueError(f"기준 커밋 {t['base_commit'][:12]} 에 적용할 수 없는 변경분: {str(e)[:500]}") from e
    finally:
        if ws:
            ws.discard()
    if not diff.strip():
        raise ValueError("기준 커밋과 달라진 내용 없음")
    if t["kind"] == "testgen" and (bad := [p for p in verifier.parse_diff(diff) if not verifier.is_test(p)]):
        raise ValueError(f"테스트 생성 작업은 src/test 아래 파일만 수정 가능: {', '.join(bad[:5])}")
    db.run("""UPDATE tasks t SET memory_ids = t.memory_ids || array(SELECT unnest(s.memory_ids) FROM sessions s WHERE s.task_id=t.id EXCEPT SELECT unnest(t.memory_ids)),
        rule_ids = t.rule_ids || array(SELECT unnest(s.rule_ids) FROM sessions s WHERE s.task_id=t.id EXCEPT SELECT unnest(t.rule_ids)) WHERE t.id=%s""", tid)
    db.run("INSERT INTO patches(task_id, ai_diff) VALUES (%s,%s) ON CONFLICT (task_id) DO UPDATE SET ai_diff=excluded.ai_diff", tid, diff)
    db.run("UPDATE tasks SET status='queued', submitted=true, rounds=rounds+1, lease_until=NULL, summary=%s, error=NULL WHERE id=%s", mask(summary)[:8000], tid)
    db.audit(u["name"], "task.submit", tid, round=t["rounds"] + 1)
    return {"id": tid, "status": "queued", "round": t["rounds"] + 1, "rounds": members.cfg("rounds", 3)}


def draft_diff(t: dict) -> str:
    """서버에 저장해 둔 수정 파일 → 변경분."""
    if not t["draft"]:
        raise ValueError("수정한 파일 없음. edit_file 또는 write_file 로 수정하거나 diff 로 제출")
    ws = gitops.Workspace(db.row("SELECT * FROM repos WHERE id=%s", t["repo_id"]), t["base_commit"], f"draft-{uuid.uuid4().hex[:8]}")
    try:
        for path, text in t["draft"].items():
            p = ws.path(path)
            if text is None:
                p.unlink(missing_ok=True)
                continue
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(text.encode())
        return ws.diff()
    finally:
        ws.discard()


def failed_text(result: dict) -> str:
    return "\n".join(f"[{c['name']}] {c['detail'][:3000]}" for c in result["checks"] if c["status"] == "fail")


def verify(task: dict) -> None:
    """제출한 변경분의 격리 검증. worker 가 호출. 기회가 남아 있으면 실패 내용과 함께 담당 팀원에게 반환."""
    from . import agent
    repo = db.row("SELECT * FROM repos WHERE id=%s", task["repo_id"])
    diff = db.row("SELECT ai_diff FROM patches WHERE task_id=%s", task["id"])["ai_diff"]
    result = verifier.verify(repo, task["base_commit"], diff, task["kind"], task["target"])
    if result["passed"] or task["rounds"] >= members.cfg("rounds", 3):
        agent.record_result(task["id"], diff, result, task["summary"] or "")
        db.run("UPDATE tasks SET feedback=NULL WHERE id=%s", task["id"])
        return
    db.run("INSERT INTO verifications(task_id, passed, checks) VALUES (%s,false,%s)", task["id"], db.j(result["checks"]))
    db.run("""UPDATE tasks SET status='running', submitted=false, feedback=%s, lease_until=now() + make_interval(mins => %s) WHERE id=%s""",
           failed_text(result).replace("\0", ""), members.cfg("lease_minutes", 60), task["id"])


# ── 노하우 저장 ────────────────────────────────────────
def learn(tid: str) -> int | None:
    """검토·실패 직후 노하우로 저장하고 교훈 요약. 다음 작업부터 사람과 AI 모두에게 제공."""
    try:
        mid = nightly.remember(tid)
        if mid:
            sessions.distill(mid)
        return mid
    except Exception as e:                      # 야간 작업에서 다시 처리
        log.warning("노하우 저장 보류 %s: %s", tid, e)
        return None


def note(u: dict, repo_id: int, title: str, text: str, outcome: str, paths: list[str]) -> dict:
    """직접 쓴 노하우. AI 가 쓴 것은 사람이 확인하기 전까지 아무에게도 제공하지 않음."""
    title, text, ai = title.strip()[:200], text.strip()[:6000], members.is_ai(u)
    ref = "note:" + hashlib.sha256(f"{title}\n{text}".encode()).hexdigest()[:24]
    if old := db.row("SELECT id, retired FROM memories WHERE repo_id=%s AND kind='work' AND ref=%s", repo_id, ref):
        return {"id": old["id"], "status": "이미 저장된 내용"}
    if ai and db.row("SELECT count(*) AS n FROM memories WHERE author=%s AND 'ai_note' = ANY(flags)", u["name"])["n"] >= members.cfg("max_notes", 20):
        raise PermissionError("확인을 기다리는 제안이 많아 추가 불가. 사람이 확인한 뒤 다시 제안")
    head = "결과: 성공 (직접 작성)" if outcome == "success" else "결과: 실패 (직접 작성)"
    paths = [p.strip().replace("\\", "/") for p in paths if p.strip()][:50]
    mid = index.add_memory(repo_id, title, f"{head}\n{text}" + (f"\n대상 파일: {', '.join(paths)}" if paths else ""), None, outcome, text[:1200], u["model"], paths,
                           u["name"], u["kind"], u["name"], ref, ai)
    db.audit(u["name"], "memory.note", str(mid), outcome=outcome)
    return {"id": mid, "status": "사람 확인 대기" if ai else "저장"}


def rule(u: dict, scope: str, target: int | None, text: str, memory_id: int | None = None) -> dict:
    """AI 의 규칙 제안. 항상 승인 대기 상태로 저장."""
    text = text.strip()
    if not 5 <= len(text) <= 500:
        raise ValueError("규칙은 5자 이상 500자 이하")
    if db.row("SELECT count(*) AS n FROM rules WHERE created_by=%s AND status='draft'", u["name"])["n"] >= members.cfg("max_notes", 20):
        raise PermissionError("승인을 기다리는 규칙이 많아 추가 불가")
    return team.propose(u, members.repo_ids(u), scope, target, text, memory_id)


def record_external(u: dict, repo_id: int | None, tool: str, args: dict, text: str, ref: str | None) -> str:
    """외부 AI 프로그램에 돌려주는 글: 가림 → 금지 문구·하루 한도 확인 → 기록. 사내 모델이면 그대로 전달."""
    if not providers.is_external(u["provider"]):
        return text
    return providers.hand_over(u, repo_id, tool, args, text, ref)
