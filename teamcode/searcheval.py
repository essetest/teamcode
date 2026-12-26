"""노하우 검색 품질 시험: 질문마다 맞는 사례를 찾는지, 정답이 없는 질문에 무관한 사례를 내놓는지 측정.

모델 답변이 아니라 검색만 시험하므로 대화 모델이 필요 없음. 임베딩 모델·기준값·검색 코드를 바꾸기 전후에 같은 묶음으로 비교.
"""
import json
import uuid
from contextlib import contextmanager
from pathlib import Path

import yaml

from . import db, index, llm, sessions
from .config import load
from .i18n import deep, say

ROUTES = {"작업 시작 제공": lambda q, rid: sessions.find_knowledge(q["q"], rid, [rid], q.get("files") or []),
          "AI 검색 도구": lambda q, rid: index.search_memories(q["q"], [rid])}
DROP = 5.0                                      # 이보다 크게(%p) 나빠지면 하락 판정


def _read(file: str) -> dict:
    d = yaml.safe_load(Path(file).read_text(encoding="utf-8"))
    if not d.get("queries") or not (d.get("memories") or d.get("repo")):
        raise ValueError("시험 묶음 형식 오류: queries 와 memories(또는 repo) 필요")
    keys = {m["key"] for m in d.get("memories") or []}
    for q in d["queries"]:
        if not isinstance(q.get("expect"), list) or keys and set(q["expect"]) - keys:
            raise ValueError(f"정답 사례 확인 필요: {q.get('q')}")
    return d


@contextmanager
def _store(d: dict):
    """(저장 공간 번호, 정답 이름 → 사례 번호). 묶음 안의 사례는 임시 공간에 넣고 시험 후 삭제. 실제 저장소는 조회만."""
    if d.get("repo"):
        r = db.row("SELECT id FROM repos WHERE name=%s", d["repo"])
        if not r:
            raise ValueError(f"저장소 없음: {d['repo']}")
        want = {i for q in d["queries"] for i in q["expect"]}
        have = {m["id"] for m in db.rows("SELECT id FROM memories WHERE repo_id=%s AND NOT retired AND id = ANY(%s)", r["id"], list(want))}
        if want - have:
            raise ValueError(f"이 저장소에 없거나 제외된 사례 번호: {sorted(want - have)}")
        yield r["id"], {i: i for i in want}
        return
    name = f"search-eval-{uuid.uuid4().hex[:8]}"
    rid = db.row("INSERT INTO repos(name, git_url, folder_key, label) VALUES (%s,'',%s,'검색 시험용 임시 공간') RETURNING id", name, name)["id"]
    try:
        ids = {}
        for m in d["memories"]:
            title, lesson = m["title"], m.get("lesson")
            ids[m["key"]] = db.row("""INSERT INTO memories(repo_id,title,content,outcome,kind,lesson,paths,tsv,embedding)
                VALUES (%s,%s,%s,%s,%s,%s,%s,to_tsvector('simple',%s),%s::vector) RETURNING id""", rid, title, m["content"], m.get("outcome", "success"),
                m.get("kind", "work"), lesson, [m["path"]] if m.get("path") else [],
                " ".join(index.tokens(f"{title} {m['content']} {lesson or ''}")), db.vec(llm.embed([title + "\n" + m["content"]])[0]))["id"]
        yield rid, ids
    finally:
        db.run("DELETE FROM repos WHERE id=%s", rid)


@contextmanager
def _settings(**kw):
    """시험하는 동안만 설정 변경. 관리 명령은 별도 프로세스이므로 운영 중인 서버에는 영향 없음."""
    c = load()
    old = {k: dict(c[k]) for k in kw}
    try:
        for k, v in kw.items():
            c[k].update(v)
        yield
    finally:
        for k, v in old.items():
            c[k].update(v)


@contextmanager
def _cached_embed():
    """같은 질문을 조건만 바꿔 여러 번 시험하므로 벡터 재사용."""
    real, seen = llm.embed, {}

    def embed(texts):
        if not load().embed.enabled:
            return [None] * len(texts)
        new = [t for t in dict.fromkeys(texts) if t not in seen]
        seen.update(zip(new, real(new)))
        return [seen[t] for t in texts]
    llm.embed = embed
    try:
        yield
    finally:
        llm.embed = real


def _score(queries: list[dict], ids: dict, rid: int, route) -> tuple[dict, list[dict]]:
    found, rank, noise, shown, wrong, kinds = [], [], 0, 0, [], {}
    for q in queries:
        got, want = [m["id"] for m in route(q, rid)], {ids[k] for k in q["expect"]}
        shown += len(got)
        if not want:
            got = [m for m in route(q, rid) if not m.get("weak")]        # '관련도 낮음' 표시가 붙은 사례는 제외
            noise += bool(got)
            if got:
                wrong.append({"질문": q["q"], "문제": f"정답 없는 질문에 {len(got)}건 제공"})
            continue
        hit = len(want & set(got)) / len(want)
        found.append(hit)
        kinds.setdefault(q.get("type", "기타"), []).append(hit)
        rank.append(next((1 / i for i, x in enumerate(got, 1) if x in want), 0.0))
        if hit < 1:
            wrong.append({"질문": q["q"], "문제": "정답 사례 누락"})
    none, pct = len(queries) - len(found), lambda v: round(100 * sum(v) / len(v), 1) if v else None       # noqa: E731
    return {"정답 포함률 %": pct(found), **{f"정답 포함률 % ({k})": pct(v) for k, v in kinds.items()},
            "정답 순위 점수": round(sum(rank) / len(rank), 3) if rank else None,
            "무관 사례 제공률 %": round(100 * noise / none, 1) if none else None, "평균 제공 건수": round(shown / len(queries), 2)}, wrong


def run(file: str) -> dict:
    d = _read(file)
    qs, out = d["queries"], {"묶음": Path(file).name, "질문 수": len(d["queries"]), "정답 없는 질문 수": sum(not q["expect"] for q in d["queries"])}
    with _cached_embed(), _store(d) as (rid, ids):
        semantic = llm.embed(["확인"])[0] is not None
        out["의미 검색"] = f"사용 (기준 {load().search.min_similarity})" if semantic else "미사용 (키워드만)"
        res, wrong = {}, {}
        for name, route in ROUTES.items():
            res[name], wrong[name] = _score(qs, ids, rid, route)
        out["결과"] = res
        if semantic:
            with _settings(embed={"enabled": False}):
                out["비교: 키워드만"] = {n: _score(qs, ids, rid, r)[0] for n, r in ROUTES.items()}
            table = {}
            for x in (0.4, 0.45, 0.5, 0.55, 0.6, 0.65, 0.7, 0.75):
                with _settings(search={"min_similarity": x}):
                    s = _score(qs, ids, rid, ROUTES["작업 시작 제공"])[0]
                table[str(x)] = {k: s[k] for k in ("정답 포함률 %", "정답 순위 점수", "무관 사례 제공률 %")}
            out["min_similarity 기준별"] = table
        out["확인할 질문"] = wrong
    return out


def compare(old: dict, new: dict) -> tuple[bool, list[str]]:
    """같은 묶음의 이전 결과와 비교. (유지 여부, 항목별 변화)"""
    if any(old.get(k) != new[k] for k in ("묶음", "질문 수", "정답 없는 질문 수")):
        raise ValueError("서로 다른 시험 묶음의 결과")
    ok, lines = True, []
    for route, b in new["결과"].items():
        a = old["결과"][route]
        for key, sign in (("정답 포함률 %", 1), ("무관 사례 제공률 %", -1)):
            if a[key] is None or b[key] is None:
                continue
            diff = round(b[key] - a[key], 1)
            bad = diff * sign < -DROP
            ok = ok and not bad
            lines.append(f"{'하락' if bad else '유지'}  {route} · {key}: {a[key]} → {b[key]} ({diff:+.1f}%p)")
    return ok, lines


def main(file: str, save: str | None, before: str | None) -> bool:
    out = run(file)
    print(json.dumps(deep(out), ensure_ascii=False, indent=1))
    if save:
        Path(save).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
        say("저장:", save)
    if not before:
        return True
    ok, lines = compare(json.loads(Path(before).read_text(encoding="utf-8")), out)
    say("\n".join(lines))
    say("판정:", "검색 품질 유지" if ok else f"검색 품질 하락 ({DROP:.0f}%p 초과). min_similarity 기준별 결과를 보고 조정하거나 이전 임베딩 모델 유지")
    return ok
