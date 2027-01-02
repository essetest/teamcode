"""노하우 정리와 효과 측정. 야간 작업에서 실행. 삭제하지 않고 표시만 하며, 확인은 담당자가 웹 화면에서 처리."""
import re

from . import db, gitops, index
from .config import load

FLAG = {"conflict": "충돌", "stale": "대상 파일 없음", "unused": "장기 미사용", "weak": "참고 후 실패 많음", "candidate": "규칙 후보",
        "ai_note": "AI가 쓴 노하우",       # 확인 완료를 눌러야 참고 시작
        "chat": "대화에서 자동 정리"}      # 저장하지 않고 조회할 때 계산(harvest.AUTO). 이전 버전으로 되돌려도 오류가 없도록


def cfg(key: str, default):
    return (load().get("knowledge") or {}).get(key, default)


def _words(m: dict) -> set:
    # 사람이 쓴 지시와 변경 내용만 비교. 당시 모델의 설명 문구 차이는 무시
    # 업무는 변경 코드가 없으므로 기록 전체를 비교. 제목만 같고 원인이 다른 장애를 하나로 합치지 않도록
    return set(index.tokens(f"{m['title']}\n{m['content'] if _job(m) else _changes(m['content'])}"))


def _job(m: dict) -> bool:
    return (m["ref"] or "").startswith("job:")


def _lines(m: dict) -> set:
    """결과가 엇갈리는지 비교할 내용. 코드: 추가한 줄, 업무: 시도한 방법(통했는지는 제외)."""
    if _job(m):
        out, on = set(), False
        for s in m["content"].splitlines():
            if not s.startswith("- "):
                on = s.startswith(("통한 방법:", "통하지 않은 방법:"))
            elif on:
                out.add(re.sub(r"\s*\([^()]*\)$", "", s[2:]).strip())       # 끝의 괄호는 사람이 적은 메모
        return out
    return {s[1:].strip() for s in _changes(m["content"]).splitlines() if s[0] == "+" and len(s.strip("+ \t{}();")) >= 4}


def _changes(content: str) -> str:
    return "\n".join(s for s in content.splitlines() if s[:1] in ("+", "-") and s[:3] not in ("+++", "---"))


def _same(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def scan(repo: dict) -> dict:
    """새 사례를 기존 사례와 비교. 같은 결과·같은 내용: 최신 1건으로 병합. 같은 변경의 결과가 다르면 충돌 표시."""
    n = {"merged": 0, "conflict": 0}
    ms = db.rows("""SELECT id, title, content, outcome, kind, ref, paths, lesson_by, reviewed_at, curated_at, created_at, used,
        EXISTS (SELECT 1 FROM rules WHERE memory_id=m.id AND status='active') AS ruled
        FROM memories m WHERE repo_id=%s AND NOT retired ORDER BY id""", repo["id"])
    where: dict[str, set] = {}                  # 파일 → 사례. 같은 파일을 다룬 사례끼리만 비교(다른 파일의 비슷한 작업은 별개)
    for m in ms:
        for p in m["paths"] or [""]:
            where.setdefault(p, set()).add(m["id"])
    by_id = {m["id"]: m for m in ms}
    words = {m["id"]: _words(m) for m in ms}
    lines = {m["id"]: _lines(m) for m in ms}
    gone = set()
    for new in [m for m in ms if m["curated_at"] is None]:
        for i in sorted(set().union(*(where[p] for p in new["paths"] or [""]))):
            old = by_id[i]
            if i == new["id"] or gone & {i, new["id"]} or (old["curated_at"] is None and i > new["id"]):
                continue
            if old["outcome"] == new["outcome"]:
                if old["kind"] != new["kind"] or _same(words[old["id"]], words[new["id"]]) < cfg("merge_similarity", 0.9):
                    continue
                # 사람이 다듬은 사례 우선, 없으면 최신
                keep, drop = (old, new) if (old["lesson_by"] or old["ruled"]) and not new["lesson_by"] else (new, old)
                if drop["lesson_by"] or drop["ruled"]:
                    continue
                db.run("UPDATE memories SET retired=true, merged_into=%s, flags='{}' WHERE id=%s", keep["id"], drop["id"])
                db.run("UPDATE memories SET used=used+%s WHERE id=%s", drop["used"], keep["id"])
                gone.add(drop["id"])
                n["merged"] += 1
            elif _same(lines[old["id"]], lines[new["id"]]) >= cfg("conflict_similarity", 0.7):
                n["conflict"] += _flag([old["id"], new["id"]], "conflict")
        db.run("UPDATE memories SET curated_at=now() WHERE id=%s", new["id"])
    return n


def _flag(ids: list[int], flag: str) -> int:
    """담당자가 확인한 사례는 90일 동안 다시 표시하지 않음."""
    return db.run("""UPDATE memories SET flags=array_append(flags, %s) WHERE id = ANY(%s) AND NOT %s = ANY(flags) AND NOT retired
                     AND (reviewed_at IS NULL OR reviewed_at < now() - interval '90 days')""", flag, ids, flag)


def stale(repo: dict) -> int:
    """등록 저장소: 대상 파일이 기준 브랜치에서 모두 사라진 사례."""
    now = set(gitops.git(repo, "ls-tree", "-r", "--name-only", "-z", repo["branch"]).split("\0"))
    return _flag([m["id"] for m in db.rows("SELECT id, paths FROM memories WHERE repo_id=%s AND NOT retired AND paths <> '{}'", repo["id"])
                  if not now & set(m["paths"])], "stale")


# 노하우를 제공한 작업 전체. 사람: VS Code 대화와 업무(사람이 실행하고 마감), AI: 맡은 작업(AI 의 대화는 작업 1건으로 계산)
_USES = """SELECT s.repo_id, s.created_at, s.memory_ids, false AS ai, s.user_id AS person, s.outcome IN ('success','failure') AS done, coalesce(s.outcome='success', false) AS ok
      FROM sessions s WHERE s.task_id IS NULL AND s.memory_ids <> '{}'
    UNION ALL SELECT t.repo_id, t.created_at, t.memory_ids, true, NULL, t.status IN ('approved','rejected') OR t.status='failed' AND t.learn, t.status='approved'
      FROM tasks t WHERE t.source='agent' AND t.collab_id IS NULL AND t.memory_ids <> '{}'
    UNION ALL SELECT j.repo_id, j.created_at, j.memory_ids, false, j.closed_by, j.outcome IS NOT NULL, coalesce(j.outcome='solved', false) FROM jobs j WHERE j.memory_ids <> '{}'"""
# 사례별 참고 결과. 판정 없는 질문은 제외. people: 도움을 받은 사람 수(AI 제외)
HELP = f"""SELECT x.id, count(*) FILTER (WHERE w.ok) AS ok, count(*) AS n, count(DISTINCT w.person) FILTER (WHERE w.ok) AS people
    FROM ({_USES}) w CROSS JOIN LATERAL unnest(w.memory_ids) AS x(id) WHERE w.done AND x.id = ANY(%s) GROUP BY x.id"""


def flow(days: int, repo_ids: list[int]) -> dict:
    """노하우 흐름: 누가(사람·AI) 만든 노하우를 누가 참고했고 결과가 어땠는지."""
    who = lambda ai: "AI" if ai else "사람"                                       # noqa: E731
    made = {w: {"성공": 0, "실패": 0} for w in ("사람", "AI")}
    for r in db.rows("SELECT author_kind='ai' AS ai, outcome, count(*) AS n FROM memories WHERE repo_id = ANY(%s) AND NOT retired GROUP BY 1,2", repo_ids):
        made[who(r["ai"])]["성공" if r["outcome"] == "success" else "실패"] = r["n"]
    used = [{"만든 쪽": a, "쓴 쪽": b, "참고": 0, "판정": 0, "성공": 0} for a in ("사람", "AI") for b in ("사람", "AI")]
    for r in db.rows(f"""SELECT m.author_kind='ai' AS made, w.ai, count(*) AS n, count(*) FILTER (WHERE w.done) AS done, count(*) FILTER (WHERE w.ok) AS ok
            FROM ({_USES}) w CROSS JOIN LATERAL unnest(w.memory_ids) AS x(id) JOIN memories m ON m.id=x.id
            WHERE w.repo_id = ANY(%s) AND w.created_at > now() - make_interval(days => %s) GROUP BY 1,2""", repo_ids, days):
        next(u for u in used if (u["만든 쪽"], u["쓴 쪽"]) == (who(r["made"]), who(r["ai"]))).update({"참고": r["n"], "판정": r["done"], "성공": r["ok"]})
    wait = db.row("SELECT count(*) AS n FROM memories WHERE repo_id = ANY(%s) AND 'ai_note' = ANY(flags)", repo_ids)["n"]
    return {"만든 노하우": made, "참고": used, "확인 대기": wait}


def usage() -> dict:
    """참고 결과가 나쁜 사례, 오래 쓰지 않은 사례, 여러 사람에게 도움이 된 사례(규칙 후보)."""
    ids = [r["id"] for r in db.rows("SELECT id FROM memories WHERE used > 0 AND NOT retired")]
    weak, good = [], []
    for r in db.rows(HELP, ids):
        if r["n"] >= cfg("weak_uses", 5) and r["ok"] / r["n"] < cfg("weak_rate", 0.4):
            weak.append(r["id"])
        elif r["people"] >= cfg("candidate_people", 2) and r["ok"] >= cfg("candidate_uses", 3):
            good.append(r["id"])
    good = [i for i in good if not db.row("SELECT 1 FROM rules WHERE memory_id=%s", i)]
    old = [r["id"] for r in db.rows("""SELECT id FROM memories WHERE NOT retired AND lesson_by IS NULL
        AND coalesce(last_used, created_at) < now() - make_interval(days => %s)""", cfg("unused_days", 365))]
    return {"weak": _flag(weak, "weak"), "candidate": _flag(good, "candidate"), "unused": _flag(old, "unused")}


# ── 효과 측정 ──────────────────────────────────────────
def interval(ok: int, n: int) -> tuple[float, float]:
    """성공률의 95% 구간(Wilson). 표본이 적으면 넓게 표시."""
    if not n:
        return 0.0, 1.0
    z, p = 1.96, ok / n
    mid, half = p + z * z / (2 * n), z * ((p * (1 - p) + z * z / (4 * n)) / n) ** 0.5
    return (mid - half) / (1 + z * z / n), (mid + half) / (1 + z * z / n)


def effect(days: int = 90, repo_ids: list[int] | None = None) -> dict:
    """관련 사례를 찾은 작업만 비교: 제공한 작업 ↔ 일부러 제공하지 않은 작업(무작위). 두 묶음의 조건이 같아 공정한 비교."""
    out, days = {}, max(1, min(days, 3650))
    for name, where in (("제공", "memory_ids <> '{}' AND withheld_ids='{}'"), ("미제공", "withheld_ids <> '{}'")):
        r = db.row(f"""SELECT count(*) AS n, count(*) FILTER (WHERE outcome='success') AS ok FROM sessions
            WHERE outcome IN ('success','failure') AND {where} AND created_at > now() - make_interval(days => %s)
              AND (%s::int[] IS NULL OR repo_id = ANY(%s))""", days, repo_ids, repo_ids)
        lo, hi = interval(r["ok"], r["n"])
        out[name] = {"작업": r["n"], "성공": r["ok"], "성공률": round(100 * r["ok"] / r["n"], 1) if r["n"] else None,
                     "95% 구간": [round(100 * lo, 1), round(100 * hi, 1)]}
    out["수정 직전 제공"] = at_edit(days, repo_ids)
    a, b = out["제공"], out["미제공"]
    if min(a["작업"], b["작업"]) < 30:
        out["판단"] = "표본 부족 (묶음별 30건 이상 필요)"
    else:
        na, nb, pa, pb = a["작업"], b["작업"], a["성공"] / a["작업"], b["성공"] / b["작업"]
        half = 1.96 * (pa * (1 - pa) / na + pb * (1 - pb) / nb) ** 0.5
        d = pa - pb
        out["차이"] = f"{100 * d:+.1f}%p (95% 구간 {100 * (d - half):+.1f} ~ {100 * (d + half):+.1f})"
        out["판단"] = "효과 확인" if d - half > 0 else "역효과. 노하우 점검 필요" if d + half < 0 else "차이 불분명"
    return out


def at_edit(days: int, repo_ids: list[int] | None) -> dict:
    """수정안 작성 시 과거 실패를 받은 작업의 현황. '다시 고침'은 받은 뒤 같은 파일의 수정안을 또 바꾼 경우이며, 원인이 사례 때문인지는 알 수 없음."""
    r = db.row("""SELECT count(*) AS n, count(*) FILTER (WHERE outcome='success') AS ok, count(*) FILTER (WHERE outcome='failure') AS bad,
        count(*) FILTER (WHERE EXISTS (SELECT 1 FROM session_events e WHERE e.session_id=s.id AND e.type='edit' AND e.data->>'revised'='true')) AS again
        FROM sessions s WHERE edit_memory_ids <> '{}' AND task_id IS NULL AND created_at > now() - make_interval(days => %s)
          AND (%s::int[] IS NULL OR repo_id = ANY(%s))""", days, repo_ids, repo_ids)
    return {"작업": r["n"], "성공": r["ok"], "실패": r["bad"], "받은 뒤 다시 고침": r["again"]}


def main(repos: list[dict]) -> dict:
    n = {"merged": 0, "conflict": 0, "stale": 0}
    for r in repos:
        for k, v in scan(r).items():
            n[k] += v
        if not r["folder_key"]:
            n["stale"] += stale(r)
    return {**n, **usage()}
