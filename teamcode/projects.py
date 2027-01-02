"""프로젝트와 팀 구성: 프로젝트 = 저장소 묶음, 팀 = 그 저장소를 함께 쓰는 사람과 AI 팀원, 담당 구역 = 저장소 안의 폴더와 담당자.

팀을 따로 저장하지 않고 저장소 권한(repo_members)만 사용. 권한이 두 곳에 나뉘어 서로 달라지는 상황 방지.
"""
import re

from . import db, members, team

NAME = re.compile(r"[^\W_][\w .\-]{0,59}")
_FULL = """SELECT p.id, p.name, p.allow_external,
    array(SELECT r.name FROM repos r WHERE r.project_id=p.id AND NOT r.archived AND r.folder_key IS NULL AND (%(all)s OR r.id = ANY(%(ids)s)) ORDER BY r.name) AS repos
    FROM projects p WHERE %(all)s OR EXISTS (SELECT 1 FROM repos r WHERE r.project_id=p.id AND NOT r.archived AND r.id = ANY(%(ids)s)) ORDER BY p.name"""


def listing(ids: list[int], everyone: bool = False) -> list[dict]:
    """프로젝트별 저장소, 팀, 담당 구역. 팀원의 all: 모든 저장소 사용 가능, False: 일부만."""
    out = db.named(_FULL, all=everyone, ids=ids)
    for p in out:
        rows = db.rows("""SELECT u.name, u.kind, u.role, count(*) AS n FROM repo_members m JOIN users u ON u.id=m.user_id JOIN repos r ON r.id=m.repo_id
            LEFT JOIN users s ON s.id=u.sponsor_id WHERE r.project_id=%s AND r.name = ANY(%s) AND NOT r.archived AND u.active AND (u.kind='human' OR s.active)
            GROUP BY u.id ORDER BY u.kind DESC, u.name""", p["id"], p["repos"])
        p["team"] = [{"name": x["name"], "kind": x["kind"], "role": x["role"], "all": x["n"] == len(p["repos"])} for x in rows]
        p["modules"] = [{k: m[k] for k in ("id", "repo", "name", "paths", "owners")}
                        for m in team.modules([r["id"] for r in db.rows("SELECT id FROM repos WHERE project_id=%s AND name = ANY(%s)", p["id"], p["repos"])])]
    return out


def _name(name: str) -> str:
    name = " ".join(name.split())
    if not NAME.fullmatch(name):
        raise ValueError("프로젝트 이름: 글자, 숫자, 띄어쓰기, . _ - 만 사용. 60자 이하")
    return name


def _repo_ids(names: list[str]) -> list[int]:
    have = {r["name"]: r["id"] for r in db.rows("SELECT id, name FROM repos WHERE folder_key IS NULL AND NOT archived AND name = ANY(%s)", names)}
    if bad := [n for n in names if n not in have]:
        raise ValueError(f"등록되지 않은 저장소: {', '.join(bad)}")
    return list(have.values())


def save(actor: str, project_id: int | None, name: str, repos: list[str], people: list[str], drop: list[str] = ()) -> dict:
    """새로 만들기(project_id 없음) 또는 변경. people: 프로젝트의 모든 저장소를 쓰게 할 사람과 AI 팀원, drop: 이 프로젝트에서 뺄 사람과 AI 팀원.
    어느 쪽에도 없는 사람의 권한은 그대로 유지."""
    name, want = _name(name), _repo_ids(list(dict.fromkeys(repos)))
    people = list(dict.fromkeys(people))
    if people and not want:
        raise ValueError("저장소를 1개 이상 선택해야 팀원 지정 가능")
    found = {r["name"]: r for r in db.rows("SELECT id, name, kind, sponsor_id FROM users WHERE active AND name = ANY(%s)", [*people, *drop])}
    if bad := [n for n in people if n not in found]:
        raise ValueError(f"사용 중인 팀원이 아님: {', '.join(bad)}")
    humans = [found[n]["id"] for n in people if found[n]["kind"] == "human"]
    ais = [found[n] for n in people if found[n]["kind"] == "ai"]
    away = [found[n]["id"] for n in drop if n in found and n not in people]
    for a in ais:                                # AI 는 책임자가 쓸 수 있는 저장소만 사용. 이번에 함께 넣는 책임자는 허용
        have = {r["repo_id"] for r in db.rows("SELECT repo_id FROM repo_members WHERE user_id=%s", a["sponsor_id"])} if a["sponsor_id"] not in away else set()
        if a["sponsor_id"] not in humans and not set(want) <= have:
            raise ValueError(f"AI 팀원 {a['name']} 의 책임자({members.get(a['id'])['sponsor']})도 팀원으로 선택 필요")
    if db.row("SELECT 1 FROM projects WHERE name=%s AND id IS DISTINCT FROM %s", name, project_id):
        raise ValueError(f"이미 있는 프로젝트 이름: {name}")
    with db.pool().connection() as c:            # 중간에 실패하면 모두 취소
        if project_id is None:
            project_id = c.execute("INSERT INTO projects(name) VALUES (%s) RETURNING id", (name,)).fetchone()["id"]
        elif not c.execute("UPDATE projects SET name=%s WHERE id=%s RETURNING id", (name, project_id)).fetchone():
            raise LookupError("프로젝트 없음")
        c.execute("UPDATE repos SET project_id=NULL WHERE project_id=%s AND NOT archived AND folder_key IS NULL AND id <> ALL(%s)", (project_id, want))
        c.execute("UPDATE repos SET project_id=%s WHERE id = ANY(%s)", (project_id, want))
        c.execute("INSERT INTO repo_members SELECT r, u FROM unnest(%s::int[]) r, unnest(%s::int[]) u ON CONFLICT DO NOTHING", (want, humans + [a["id"] for a in ais]))
        c.execute("DELETE FROM repo_members WHERE repo_id = ANY(%s) AND user_id = ANY(%s)", (want, away))
    db.audit(actor, "project.save", name, repos=repos, people=people, drop=list(drop))
    return {"id": project_id, "name": name}


def remove(actor: str, project_id: int) -> dict:
    """묶음만 삭제. 저장소, 팀원, 노하우는 유지. 프로젝트 규칙이 있으면 함께 사라지므로 거부."""
    p = db.row("SELECT name FROM projects WHERE id=%s", project_id)
    if not p:
        raise LookupError("프로젝트 없음")
    if db.row("SELECT 1 FROM rules WHERE project_id=%s AND status<>'retired'", project_id):
        raise ValueError("프로젝트 규칙이 있어 삭제 불가. 노하우 → 규칙에서 먼저 폐기")
    db.run("DELETE FROM projects WHERE id=%s", project_id)
    db.audit(actor, "project.remove", p["name"])
    return {"name": p["name"]}


# ── 담당 구역(모듈) ────────────────────────────────────
def save_module(actor: str, repo: str, name: str, paths: list[str], owners: list[str]) -> dict:
    """같은 이름이 있으면 변경. 담당자는 그 저장소를 쓸 수 있는 사람만."""
    r = db.row("SELECT id FROM repos WHERE name=%s AND folder_key IS NULL AND NOT archived", repo)
    if not r:
        raise LookupError(f"저장소 없음: {repo}")
    name, paths = _name(name), list(dict.fromkeys(p for x in paths if (p := x.strip().replace("\\", "/").lstrip("/"))))
    if not paths or any(".." in p.split("/") or len(p) > 500 for p in paths):
        raise ValueError("담당 폴더를 1개 이상 입력. 저장소의 맨 위 폴더부터 적기. 예: src/main/java/com/example/order/")
    ok = {x["name"]: x["id"] for x in db.rows("SELECT u.id, u.name FROM users u JOIN repo_members m ON m.user_id=u.id AND m.repo_id=%s WHERE u.kind='human' AND u.active", r["id"])}
    if bad := [n for n in owners if n not in ok]:
        raise ValueError(f"이 저장소를 쓰는 사람만 담당자로 지정 가능: {', '.join(bad)}")
    with db.pool().connection() as c:
        mid = c.execute("""INSERT INTO modules(repo_id,name,paths) VALUES (%s,%s,%s) ON CONFLICT (repo_id,name) DO UPDATE SET paths=excluded.paths RETURNING id""",
                        (r["id"], name, paths)).fetchone()["id"]
        c.execute("DELETE FROM module_owners WHERE module_id=%s", (mid,))
        c.execute("INSERT INTO module_owners SELECT %s, unnest(%s::int[]) ON CONFLICT DO NOTHING", (mid, [ok[n] for n in owners]))
    db.audit(actor, "module.set", f"{repo}/{name}", paths=paths, owners=owners)
    return {"id": mid, "name": name}


def remove_module(actor: str, module_id: int) -> dict:
    m = db.row("SELECT m.name, r.name AS repo FROM modules m JOIN repos r ON r.id=m.repo_id WHERE m.id=%s", module_id)
    if not m:
        raise LookupError("담당 구역 없음")
    if db.row("SELECT 1 FROM rules WHERE module_id=%s AND status<>'retired'", module_id):
        raise ValueError("이 담당 구역의 규칙이 있어 삭제 불가. 노하우 → 규칙에서 먼저 폐기")
    db.run("DELETE FROM modules WHERE id=%s", module_id)
    db.audit(actor, "module.remove", f"{m['repo']}/{m['name']}")
    return {"name": m["name"]}
