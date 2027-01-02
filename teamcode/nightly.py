"""매일 야간 작업: 색인 → 최종 커밋 수집 → 등급 확정 → 기억 → 스킬. 실행: teamcode-admin nightly"""
import json
import logging
import re

from . import curate, db, gitops, index, llm, sessions
from .config import data_path, load
from .i18n import answer, default
from .mask import mask

log = logging.getLogger("teamcode.nightly")
TRAILER = "AI-Task"


def flush_spool() -> int:
    """DB 중단 중 파일로 보관한 대화 기록 재등록."""
    n = 0
    for f in data_path("spool").glob("chat-*.jsonl"):
        for line in f.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            db.run("""INSERT INTO chat_logs(user_id,model,request,response,status,first_token_ms,total_ms)
                      VALUES (%s,%s,%s,%s,%s,%s,%s)""", r[0], r[1], db.j(r[2]), r[3].replace("\0", ""), *r[4:])
            n += 1
        f.unlink()
    return n


def collect_final(repo: dict) -> int:
    """기준 브랜치에서 'AI-Task: 작업번호' 표시 커밋을 찾아 최종 코드 저장. 작업 1건 = 커밋 1건 기준."""
    n = 0
    out = gitops.git(repo, "log", repo["branch"], "--no-merges", f"--grep=^{TRAILER}: ", "--format=%H%x00%cI%x00%B%x01")
    for rec in filter(str.strip, out.split("\x01")):
        sha, when, body = rec.strip().split("\0", 2)
        for tid in re.findall(rf"^{TRAILER}: (\S+)", body, re.M):
            t = db.row("SELECT id, final_commit FROM tasks WHERE id=%s AND repo_id=%s", tid, repo["id"])
            if not t or t["final_commit"]:
                continue
            diff = gitops.git(repo, "show", "--format=", "--no-ext-diff", "--no-textconv", sha)
            db.run("UPDATE tasks SET final_commit=%s, final_at=%s WHERE id=%s", sha, when, tid)
            db.run("UPDATE patches SET final_diff=%s WHERE task_id=%s", diff.replace("\0", ""), tid)
            remember(tid)                       # 사람이 고쳐서 병합했으면 노하우의 코드도 최종본으로 교체
            n += 1
    return n


def retained_ratio(repo: dict, sha: str) -> float:
    """병합된 줄 중 현재 기준 브랜치에 남아 있는 비율. 되돌림(revert) 시 0."""
    if gitops.git(repo, "log", repo["branch"], f"--grep=This reverts commit {sha}", "--format=%H").strip():
        return 0.0
    added = kept = 0
    for line in gitops.git(repo, "show", "--format=", "--numstat", "--no-renames", sha).splitlines():
        a, _, path = line.split("\t", 2)
        if a in ("-", "0"):
            continue
        added += int(a)
        try:
            blame = gitops.git(repo, "blame", "-s", "-l", repo["branch"], "--", path)
        except RuntimeError:                    # 파일 삭제됨
            continue
        kept += sum(1 for s in blame.splitlines() if s.lstrip("^").startswith(sha[:39]))
    return kept / added if added else 1.0


def confirm_grades(repo: dict) -> int:
    """승인 + 병합 후 retain_days 경과 + 유지 비율 충족 → A등급."""
    g, n = load().grading, 0
    for t in db.rows("""SELECT id, final_commit FROM tasks WHERE repo_id=%s AND status='approved' AND grade='B'
            AND final_commit IS NOT NULL AND retained IS NULL AND final_at < now() - make_interval(days => %s)""",
                     repo["id"], g.retain_days):
        ratio = retained_ratio(repo, t["final_commit"])
        grade = "A" if ratio >= g.retain_ratio else "C" if ratio == 0 else "B"
        db.run("UPDATE tasks SET retained=%s, grade=%s WHERE id=%s", ratio, grade, t["id"])
        if grade == "C":
            db.run("""UPDATE memories SET outcome='failure', lesson=NULL, lesson_by=NULL, curated_at=NULL,
                content='결과: 실패 (병합 후 되돌려짐)\n' || content WHERE task_id=%s""", t["id"])
        n += grade == "A"
    return n


def make_memories(repo: dict) -> int:
    """검토·실패 직후 저장하지 못한 작업 보충."""
    new = db.rows("""SELECT t.id FROM tasks t LEFT JOIN memories m ON m.task_id=t.id WHERE t.repo_id=%s AND m.id IS NULL AND t.source<>'eval' AND t.learn
        AND ((t.status='approved' AND t.grade IN ('A','B')) OR t.status IN ('rejected','failed'))""", repo["id"])
    return sum(remember(t["id"]) is not None for t in new)


def remember(tid: str) -> int | None:
    """작업 1건을 노하우로 저장. 승인은 성공 사례, 반려·검증 실패는 실패 사례. 다시 호출하면 최신 결과로 갱신."""
    t = db.row("""SELECT t.id, t.repo_id, t.instruction, t.summary, t.status, t.grade, t.error, t.model_version, v.checks, coalesce(p.final_diff, p.ai_diff, '') AS diff,
        (SELECT reason FROM reviews WHERE task_id=t.id ORDER BY id DESC LIMIT 1) AS reason, t.source='manual' AS by_human,
        CASE WHEN t.source='manual' THEN u.name ELSE coalesce(a.name, '서버 AI') END AS author
        FROM tasks t JOIN users u ON u.id=t.user_id LEFT JOIN users a ON a.id=t.assignee_id LEFT JOIN patches p ON p.task_id=t.id
        LEFT JOIN LATERAL (SELECT checks FROM verifications WHERE task_id=t.id ORDER BY id DESC LIMIT 1) v ON true
        WHERE t.id=%s AND t.source<>'eval' AND t.learn AND t.status IN ('approved','rejected','failed')""", tid)
    if not t:
        return None
    paths, ok = re.findall(r"^diff --git a/.*? b/(.*)$", t["diff"], re.M), t["status"] == "approved" and t["grade"] != "C"
    bad = "; ".join(f"{c['name']}: {c['detail'][:300]}" for c in t["checks"] or [] if c["status"] == "fail")
    why = "" if ok else "결과: 실패 (병합 후 되돌려짐)\n" if t["status"] == "approved" else f"결과: 실패 ({'반려: ' + (t['reason'] or '사유 없음') if t['status'] == 'rejected' else bad or (t['error'] or '')[:600]})\n"
    return index.add_memory(t["repo_id"], t["instruction"][:200],
                            f"{why}지시: {t['instruction']}\n조치: {t['summary'] or '기록 없음'}\n변경 파일: {', '.join(paths)}\n{t['diff'][:3000]}",
                            tid, "success" if ok else "failure", None, t["model_version"], paths, t["author"], "human" if t["by_human"] else "ai")


def draft_skills() -> int:
    """같은 유형의 유사 A등급 작업, 또는 같은 공간에서 해결한 비슷한 업무가 min_tasks 건 이상이면 절차 문서 초안 작성. 적용은 담당자 승인 후."""
    cfg, n = load().skills, 0
    left = db.rows("""SELECT t.id, t.kind, t.repo_id, m.id AS memory_id, m.content, m.embedding FROM tasks t JOIN memories m ON m.task_id=t.id
        WHERE t.grade='A' AND m.embedding IS NOT NULL AND NOT EXISTS (SELECT 1 FROM skills s WHERE t.id = ANY(s.source_tasks))
        ORDER BY t.created_at""")
    left += db.rows("""SELECT j.id, 'job:' || j.kind AS kind, j.repo_id, m.id AS memory_id, m.content, m.embedding FROM jobs j JOIN memories m ON m.repo_id=j.repo_id AND m.ref='job:' || j.id AND NOT m.retired
        WHERE j.outcome='solved' AND m.embedding IS NOT NULL AND NOT EXISTS (SELECT 1 FROM skills s WHERE j.id = ANY(s.source_tasks)) ORDER BY j.created_at""")
    while left:
        seed = left.pop(0)
        near = {r["id"] for r in db.rows("""SELECT id FROM memories WHERE id = ANY(%s)
            AND 1 - (embedding <=> %s::vector) >= %s""", [t["memory_id"] for t in left if t["kind"] == seed["kind"] and (t["repo_id"] == seed["repo_id"] or not seed["kind"].startswith("job:"))],
            seed["embedding"], cfg.similarity)}
        group = [seed] + [t for t in left if t["memory_id"] in near]
        if len(group) < cfg.min_tasks:
            continue
        left = [t for t in left if t["memory_id"] not in near]
        cases = "\n\n".join(f"[작업 {t['id']}]\n{t['content'][:3000]}" for t in group[:6])
        try:
            version = llm.for_knowhow(list({t["repo_id"] for t in group}))
        except PermissionError as e:
            log.warning("스킬 초안 보류: %s", e)
            continue
        msg = llm.chat([{"role": "system", "content": ("해결한 업무 기록에서 다음에도 쓸 절차서를 만드는 담당. 통하지 않은 방법은 주의점에 씀. " if seed["kind"].startswith("job:") else "검증 완료 작업에서 재사용 절차를 추출하는 담당. ") + "첫 줄은 '# 짧은 제목'. "
                         "이후 ## 적용 조건, ## 절차, ## 주의점, ## 확인 방법 순서. 사례에 없는 내용은 쓰지 않음. " + ("한국어 명사형 종결." if default() == "ko" else f"{answer(default())} 작성.")},
                        {"role": "user", "content": cases}], version, max_tokens=1500, ctx={"purpose": "스킬 초안"})
        text = mask(msg["content"].strip())
        title = re.sub(r"^#+\s*", "", text.splitlines()[0])[:60] if text else "제목 없음"
        ids = [t["id"] for t in group]
        text += f"\n\n## 근거 작업\n{', '.join(ids)}"
        s = db.row("""INSERT INTO skills(name,kind,content,source_tasks,embedding) VALUES (%s,%s,%s,%s,%s::vector) RETURNING id""",
                   f"{title} ({seed['id']})", seed["kind"], text, ids, db.vec(llm.embed([text])[0]))
        for r in {t["repo_id"] for t in group}:
            db.run("INSERT INTO skill_repos VALUES (%s,%s) ON CONFLICT DO NOTHING", s["id"], r)
        n += 1
    return n


def retire_skills() -> int:
    """장기 미사용 스킬과, 미적용 작업보다 검증 통과율이 낮은 스킬(10회 이상 사용) 폐기."""
    return db.run("""UPDATE skills s SET status='retired' WHERE status='active' AND (
        coalesce(last_used, created_at) < now() - make_interval(days => %s)
        OR (used >= 10 AND passed::real / used < (SELECT avg((v.passed)::int) FROM tasks t
            JOIN LATERAL (SELECT passed FROM verifications WHERE task_id=t.id ORDER BY id DESC LIMIT 1) v ON true
            WHERE t.kind=s.kind AND t.source='agent' AND NOT s.id = ANY(t.skill_ids))))""", load().skills.unused_days)


def main() -> None:
    log.info("대화 기록 재등록 %d건", flush_spool())
    log.info("미마감 대화형 작업 정리 %d건", sessions.close_stale())
    for repo in db.rows("SELECT * FROM repos WHERE folder_key IS NULL AND NOT archived ORDER BY id"):
        try:
            log.info("[%s] 색인 %d조각, 최종 코드 %d건, A등급 %d건, 기억 %d건, 대화형 A등급 %d건", repo["name"], index.index_repo(repo),
                     collect_final(repo), confirm_grades(repo), make_memories(repo), sessions.confirm(repo))
        except Exception:                       # 저장소 하나의 오류가 전체를 멈추지 않게 함
            log.exception("[%s] 실패", repo["name"])
    log.info("노하우 정리: 병합 %(merged)d건, 충돌 %(conflict)d건, 대상 파일 없음 %(stale)d건, 효과 낮음 %(weak)d건, "
             "장기 미사용 %(unused)d건, 규칙 후보 %(candidate)d건", curate.main(db.rows("SELECT * FROM repos ORDER BY id")))
    log.info("교훈 요약 %d건, 정정 %d건", sessions.distill_pending(), sessions.repair_lessons())
    log.info("스킬 초안 %d건, 폐기 %d건", draft_skills(), retire_skills())
