"""업무 공간: 소스 코드가 없는 팀 공용 저장 공간. 전산시스템 유지보수, 일반업무의 노하우와 매뉴얼을 보관.

저장소와 같은 표(repos)를 쓰므로 구성원 권한, 노하우, 규칙, 프로젝트별 외부 전송 허용이 그대로 적용됨. Git 이 없으므로 코드 작업은 불가.
"""
import csv
import secrets

import psycopg

from . import db, history, index, llm
from .mask import mask

KEY = "desk"                                     # repos.folder_key. 개인 폴더의 열쇠는 16진수라 겹치지 않음
MAX_DOC, MAX_ROWS = 400_000, 3000                # 문서 1건의 글자 수, 대장 1건의 줄 수
EMBED_NOW = 40                                   # 이보다 조각이 많으면 의미 검색용 벡터는 주기 작업에서 계산


def listing(ids: list[int], everyone: bool = False) -> list[dict]:
    return db.named("""SELECT r.id, r.label AS name, r.archived, r.train_allowed AS train, p.name AS project,
        array(SELECT u.name FROM repo_members m JOIN users u ON u.id=m.user_id WHERE m.repo_id=r.id AND u.kind='human' AND u.active ORDER BY u.name) AS people,
        array(SELECT u.name FROM repo_members m JOIN users u ON u.id=m.user_id WHERE m.repo_id=r.id AND u.kind='ai' AND u.active ORDER BY u.name) AS ais,
        (SELECT count(*) FROM memories m WHERE m.repo_id=r.id AND NOT m.retired) AS memories, (SELECT count(*) FROM jobs j WHERE j.repo_id=r.id) AS jobs,
        (SELECT coalesce(jsonb_agg(jsonb_build_object('id', d.id, 'name', d.name, 'by', d.added_by, 'size', length(d.text)) ORDER BY d.name), '[]') FROM desk_docs d WHERE d.repo_id=r.id) AS docs
        FROM repos r LEFT JOIN projects p ON p.id=r.project_id WHERE r.folder_key='desk' AND (%(all)s OR r.id = ANY(%(ids)s) AND NOT r.archived) ORDER BY r.archived, r.label""",
                    all=everyone, ids=ids)


def get(desk_id: int) -> dict:
    r = db.row("SELECT * FROM repos WHERE id=%s AND folder_key=%s", desk_id, KEY)
    if not r:
        raise LookupError("업무 공간 없음 또는 접근 권한 없음")
    return r


def save(actor: str, desk_id: int | None, name: str, people: list[str], ais: list[str], project: str | None = None, train: bool = False, archived: bool = False) -> dict:
    """새로 만들기(desk_id 없음) 또는 변경. people, ais 는 전체 목록."""
    name = " ".join(name.split())
    if not 2 <= len(name) <= 60:
        raise ValueError("업무 공간 이름은 2자 이상 60자 이하")
    if desk_id is not None:
        get(desk_id)
    if db.row("SELECT 1 FROM repos WHERE folder_key=%s AND label=%s AND id IS DISTINCT FROM %s", KEY, name, desk_id):
        raise ValueError(f"이미 있는 업무 공간: {name}")
    pid = None
    if project:
        p = db.row("SELECT id FROM projects WHERE name=%s", project)
        if not p:
            raise ValueError(f"등록되지 않은 프로젝트: {project}")
        pid = p["id"]
    want = list(dict.fromkeys([*people, *ais]))
    found = {r["name"]: r for r in db.rows("SELECT id, name, kind, runner, sponsor_id FROM users WHERE active AND name = ANY(%s)", want)}
    if bad := [n for n in want if n not in found]:
        raise ValueError(f"사용 중인 팀원이 아님: {', '.join(bad)}")
    humans = {r["id"] for r in found.values() if r["kind"] == "human"}
    if not humans:
        raise ValueError("업무 공간을 쓸 사람을 1명 이상 선택")
    for r in found.values():                     # 저장소와 같은 기준: 책임자가 볼 수 없는 곳은 AI 도 사용 불가
        if r["kind"] == "ai" and r["runner"] != "server":
            raise ValueError(f"서버가 실행하는 AI 만 참여 가능: {r['name']}")
        if r["kind"] == "ai" and r["sponsor_id"] not in humans:
            raise ValueError(f"AI 팀원 {r['name']} 의 책임자도 함께 선택 필요")
    with db.pool().connection() as c:
        if desk_id is None:
            desk_id = c.execute("INSERT INTO repos(name,git_url,folder_key,label) VALUES (%s,'',%s,%s) RETURNING id", (f"desk-{secrets.token_hex(5)}", KEY, name)).fetchone()["id"]
        c.execute("UPDATE repos SET label=%s, project_id=%s, train_allowed=%s, archived=%s WHERE id=%s", (name, pid, train, archived, desk_id))
        c.execute("DELETE FROM repo_members WHERE repo_id=%s", (desk_id,))
        for r in found.values():
            c.execute("INSERT INTO repo_members VALUES (%s,%s)", (desk_id, r["id"]))
    db.audit(actor, "desk.save", name, people=people, ais=ais, project=project, train=train, archived=archived)
    return {"id": desk_id, "name": name}


# ── 매뉴얼과 기존 대장 ─────────────────────────────────
def add_doc(actor: str, desk_id: int, name: str, text: str) -> dict:
    """글로 된 문서 등록. 같은 이름이면 새 내용으로 교체. 반환: 검색용 조각 수."""
    get(desk_id)
    name, text = " ".join(name.split())[:200], db.clean(mask(text)).strip()
    if not name or len(text) < 10:
        raise ValueError("문서 이름과 10자 이상의 내용 필요")
    if len(text) > MAX_DOC:
        raise ValueError(f"문서가 너무 김: {len(text):,}자. {MAX_DOC:,}자 이하로 나눠서 등록")
    parts = index.text_chunks(text, True)
    vectors = llm.embed([f"{name}\n{c['content']}" for c in parts]) if len(parts) <= EMBED_NOW else [None] * len(parts)
    with db.pool().connection() as c:
        c.execute("""INSERT INTO desk_docs(repo_id,name,text,added_by) VALUES (%s,%s,%s,%s)
                     ON CONFLICT (repo_id, name) DO UPDATE SET text=excluded.text, added_by=excluded.added_by, created_at=now()""", (desk_id, name, text, actor))
        c.execute("DELETE FROM chunks WHERE repo_id=%s AND path=%s", (desk_id, name))
        for x, v in zip(parts, vectors):
            c.execute("""INSERT INTO chunks(repo_id,path,kind,line_start,line_end,content,tsv,embedding) VALUES (%s,%s,'doc',%s,%s,%s,to_tsvector('simple',%s),%s::vector)""",
                      (desk_id, name, x["start"], x["end"], x["content"], " ".join(index.tokens(f"{name} {x['content']}")), db.vec(v)))
    db.audit(actor, "desk.doc", name, desk=desk_id, chars=len(text))
    return {"name": name, "parts": len(parts)}


def remove_doc(u: dict, desk_id: int, doc_id: int) -> dict:
    d = db.row("SELECT * FROM desk_docs WHERE id=%s AND repo_id=%s", doc_id, desk_id)
    if not d:
        raise LookupError("문서 없음")
    if u["name"] != d["added_by"] and u["role"] not in ("reviewer", "admin"):
        raise PermissionError("문서 삭제는 등록한 사람, 검토자, 관리자만 가능")
    with db.pool().connection() as c:
        c.execute("DELETE FROM chunks WHERE repo_id=%s AND path=%s", (desk_id, d["name"]))
        c.execute("DELETE FROM desk_docs WHERE id=%s", (doc_id,))
    db.audit(u["name"], "desk.doc.delete", d["name"], desk=desk_id)
    return {"id": doc_id}


def ledger(actor: str, repo_id: int, raw: bytes) -> dict:
    """장애·업무 대장 CSV 를 노하우로 등록. 이미 등록한 번호는 건너뜀."""
    if raw.count(b"\n") > MAX_ROWS * 5:          # 칸 안의 줄바꿈을 감안해 넉넉하게 확인
        raise ValueError(f"한 번에 {MAX_ROWS}건까지 등록 가능. 나눠서 등록")
    try:
        n = history.ledger(repo_id, raw, MAX_ROWS)
    except csv.Error as e:
        raise ValueError("CSV 형식 오류") from e
    except psycopg.DataError as e:               # 앞줄까지는 저장됨. 고친 뒤 다시 등록하면 저장된 번호는 건너뜀
        raise ValueError("일자 칸을 읽을 수 없음. 2026-01-31 형식으로 고친 뒤 다시 등록") from e
    db.audit(actor, "ledger.import", str(repo_id), rows=n)
    return {"added": n}
