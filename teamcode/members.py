"""팀원의 등록과 권한. 작업 배정·제출은 duty, 외부 AI 연결은 mcp.

AI 팀원은 사람과 같은 users 표의 구성원. 저장소 권한·기록·감사는 사람과 동일하게 적용하고 아래 제한을 추가.
- 책임자(사람) 필수. 책임자가 볼 수 없는 저장소는 AI 도 사용 불가. 책임자가 중지되면 AI 도 중지
- 허용 목록에 있는 기능만 사용. 코드 승인·규칙 승인·노하우 확정과 삭제는 사람만 가능
- 모델이 외부 서비스면 그 서비스로 보내도 되는 저장소만 사용
"""
import hashlib
import re
import secrets

from . import db, llm, providers
from .config import load
from .i18n import LANGS, tr
from .mask import mask

RUNNER = {"server": "서버 실행", "vscode": "VS Code 근무", "mcp": "외부 AI 프로그램 (MCP)"}
SERVER_AI = "서버 AI"                            # 담당을 지정하지 않은 작업의 수행자 표시
NAME = re.compile(r"[^\W_][\w.-]{0,39}")     # 한글, 일본어 등 모든 나라의 글자 사용 가능
FIELDS = "u.id, u.name, u.role, u.kind, u.runner, u.model, u.provider, u.about, u.sponsor_id"

# AI 팀원이 호출할 수 있는 기능 전체. 새로 만든 기능은 여기에 추가하기 전까지 자동 차단
ALLOWED = {
    "server": set(),                            # 서버가 직접 실행하므로 접속 키 없음
    "mcp": {"GET /api/me", "POST /mcp"},
    "vscode": {"GET /api/me", "GET /v1/models", "POST /v1/chat/completions", "GET /api/client/config", "POST /api/workspace/resolve",
               "POST /api/sessions", "POST /api/sessions/{sid}/events", "POST /api/sessions/{sid}/before-edit", "POST /api/secure/check", "POST /api/sessions/{sid}/close",
               "POST /api/search", "POST /api/impact", "GET /api/repos", "GET /api/memories", "GET /api/memories/count", "POST /api/memories",
               "GET /api/rules", "POST /api/rules", "GET /api/tasks/{tid}",
               "POST /api/duty/claim", "POST /api/duty/{tid}/renew", "POST /api/duty/{tid}/submit", "POST /api/duty/{tid}/release"}}


def cfg(key: str, default):
    return (load().get("members") or {}).get(key, default)


def is_ai(u: dict) -> bool:
    return u.get("kind") == "ai"


# ── 권한 ───────────────────────────────────────────────
def by_key(key: str) -> dict | None:
    """접속 키 → 구성원. AI 는 책임자가 사용 중일 때만 유효."""
    u = db.row(f"""SELECT {FIELDS} FROM users u LEFT JOIN users s ON s.id=u.sponsor_id
        WHERE u.key_hash=%s AND u.active AND (u.kind='human' OR s.active)""", hashlib.sha256(key.encode()).hexdigest())
    if u and is_ai(u):                          # 사람의 접속 시각은 기록하지 않음
        db.run("UPDATE users SET seen_at=now() WHERE id=%s AND (seen_at IS NULL OR seen_at < now() - interval '1 minute')", u["id"])
    return u


def get(user_id: int) -> dict | None:
    return db.row(f"""SELECT {FIELDS}, s.name AS sponsor, u.active AND (u.kind='human' OR coalesce(s.active, false)) AS active
        FROM users u LEFT JOIN users s ON s.id=u.sponsor_id WHERE u.id=%s AND u.deleted_at IS NULL""", user_id)


def model_of(u: dict) -> dict | None:
    """서버·VS Code 팀원의 모델. 지정하지 않으면 서버 기본 모델. 폐기한 모델이면 None."""
    return db.row("SELECT * FROM model_versions WHERE name=%s AND status<>'retired'", u["model"]) if u["model"] else llm.pick_version(u["name"])


def provider_of(u: dict) -> str:
    """이 팀원에게 준 내용이 전달되는 서비스."""
    if u["runner"] == "mcp":
        return u["provider"]
    v = model_of(u)
    return v["provider"] if v else "local"


def choose(u: dict, repo_id: int) -> dict:
    """AI 팀원은 관리자가 지정한 모델만 사용. 다른 모델로 몰래 바꾸지 않음."""
    v = model_of(u)
    if not v:
        raise PermissionError(f"AI 팀원 {u['name']} 에 지정한 모델이 폐기됨: {u['model']}")
    if providers.is_external(v["provider"]) and v["provider"] not in providers.allowed([repo_id]):
        raise PermissionError(f"AI 팀원 {u['name']} 의 외부 모델({v['provider']})은 이 프로젝트에서 허용되지 않음")
    return v


def repo_ids(u: dict) -> list[int]:
    """접근할 수 있는 저장소. AI: 본인 권한 ∩ 책임자 권한 ∩ 외부 전송 허용."""
    if not is_ai(u):
        return [r["repo_id"] for r in db.rows("SELECT repo_id FROM repo_members WHERE user_id=%s", u["id"])]
    ids = [r["repo_id"] for r in db.rows("""SELECT m.repo_id FROM repo_members m JOIN repo_members s ON s.repo_id=m.repo_id AND s.user_id=%s
        JOIN repos r ON r.id=m.repo_id WHERE m.user_id=%s AND (r.folder_key IS NULL OR r.folder_key='desk') ORDER BY m.repo_id""", u["sponsor_id"], u["id"])]
    return providers.shareable(ids, provider_of(u))


# ── 등록·변경 ──────────────────────────────────────────
def add(actor: str, name: str, runner: str, sponsor: str, model: str | None = None, provider: str | None = None, about: str = "", repos: list[str] = ()) -> dict:
    """AI 팀원 등록. 반환: 번호와 접속 키(서버 실행은 키 없음)."""
    if not NAME.fullmatch(name) or name in (SERVER_AI, *(tr(SERVER_AI, x) for x in LANGS), "main", "offer", "knowhow"):
        raise ValueError("이름: 글자, 숫자, . _ - 만 사용. 40자 이하, 띄어쓰기 불가")
    if runner not in RUNNER:
        raise ValueError(f"실행 방식: {', '.join(RUNNER)} 중 선택")
    s = db.row("SELECT id FROM users WHERE name=%s AND active AND kind='human' AND role IN ('user','reviewer','admin')", sponsor)
    if not s:
        raise ValueError(f"책임자는 사용 중인 사람 계정이어야 함: {sponsor}")
    if db.row("SELECT 1 FROM users WHERE name=%s", name):
        raise ValueError(f"이미 있는 이름: {name}")
    provider = (provider or "").strip() if runner == "mcp" else "local"
    if not provider:                            # 잘못 등록하면 가림·기록 없이 밖으로 나가므로 기본값을 두지 않음
        raise ValueError("외부 AI 프로그램은 내용이 전달되는 서비스 지정 필요. 사내에서 실행하는 모델이면 local, 외부 서비스면 이름(예: Claude Code 는 anthropic, Codex 는 openai)")
    _check_model(runner, model, provider)
    want = _repos(s["id"], repos)
    key = None if runner == "server" else "ak-" + secrets.token_urlsafe(32)
    u = db.row("""INSERT INTO users(name,role,key_hash,kind,runner,model,provider,about,sponsor_id) VALUES (%s,'user',%s,'ai',%s,%s,%s,%s,%s) RETURNING id""",
               name, _hash(key or secrets.token_hex(32)), runner, model or None, provider, mask(about.strip())[:2000], s["id"])
    for r in want:
        db.run("INSERT INTO repo_members VALUES (%s,%s)", r, u["id"])
    db.audit(actor, "member.add", name, runner=runner, sponsor=sponsor, model=model, provider=provider, repos=list(repos))
    return {"id": u["id"], "name": name, "key": key}


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def _check_model(runner: str, model: str | None, provider: str) -> None:
    if runner == "mcp":
        if provider != "local":
            try:
                providers.cfg(provider)
            except providers.ProviderError as e:
                raise ValueError(f"{e}. 사내에서 실행하는 모델이면 local") from e
    elif model and not db.row("SELECT 1 FROM model_versions WHERE name=%s AND status<>'retired'", model):
        raise ValueError(f"등록되지 않은 모델: {model}")


def _repos(sponsor_id: int, names: list[str]) -> list[int]:
    out = []
    for name in dict.fromkeys(names):
        r = db.row("SELECT r.id FROM repos r JOIN repo_members m ON m.repo_id=r.id AND m.user_id=%s WHERE r.name=%s AND r.folder_key IS NULL", sponsor_id, name)
        if not r:
            raise ValueError(f"저장소가 없거나 책임자에게 권한이 없음: {name}")
        out.append(r["id"])
    return out


def change(actor: str, user_id: int, action: str, model: str | None = None, about: str | None = None, repos: list[str] | None = None) -> dict:
    """on·off: 사용·중지, key: 접속 키 재발급, edit: 모델·역할·저장소 변경(지정한 항목만), delete: 삭제(복구 불가)."""
    u = get(user_id)
    if not u or not is_ai(u):
        raise LookupError("AI 팀원 없음")
    out = {"id": user_id, "name": u["name"]}
    if action == "off":
        db.run("UPDATE users SET active=false WHERE id=%s", user_id)
        # 끝나지 않은 작업은 요청자가 알 수 있도록 실패로 정리. 개발 노하우는 아니므로 기억에서 제외
        db.run(_CLOSE, "담당 AI 팀원이 중지됨. 다른 팀원에게 다시 맡기기", user_id)
    elif action == "delete":
        with db.pool().connection() as c:
            out["kept"] = _erase(c, u)
    elif action == "on":
        db.run("UPDATE users SET active=true WHERE id=%s", user_id)
    elif action == "key":
        if u["runner"] == "server":
            raise ValueError("서버 실행 팀원은 접속 키를 사용하지 않음")
        out["key"] = "ak-" + secrets.token_urlsafe(32)
        db.run("UPDATE users SET key_hash=%s WHERE id=%s", _hash(out["key"]), user_id)
    elif action == "edit":
        want = None if repos is None else _repos(u["sponsor_id"], repos)
        if model is not None:
            _check_model(u["runner"], model or None, "local")
            db.run("UPDATE users SET model=%s WHERE id=%s", model or None, user_id)
        if about is not None:
            db.run("UPDATE users SET about=%s WHERE id=%s", mask(about.strip())[:2000], user_id)
        if want is not None:
            db.run("""DELETE FROM repo_members m USING repos r WHERE r.id=m.repo_id AND m.user_id=%s AND r.folder_key IS NULL AND r.id <> ALL(%s)""", user_id, want)      # 업무 공간의 권한은 그 화면에서 변경
            for r in want:
                db.run("INSERT INTO repo_members VALUES (%s,%s) ON CONFLICT DO NOTHING", r, user_id)
    else:
        raise ValueError(f"알 수 없는 동작: {action}")
    db.audit(actor, f"member.{action}", u["name"], **{k: v for k, v in {"model": model, "about": about, "repos": repos}.items() if v is not None})
    return out


_CLOSE = """UPDATE tasks SET status='failed', learn=false, lease_until=NULL, error=%s, finished_at=now()
            WHERE assignee_id=%s AND status IN ('queued','running') AND NOT submitted"""


def _erase(c, u: dict) -> str:
    """목록·권한·접속에서 제거. 작업, 대화, 노하우는 유지하고 만든 사람을 `이름 #번호` 로 표시. 반환: 바뀐 이름.
    이름을 바꾸는 이유: 같은 이름으로 다시 등록할 수 있고, 이전 사람의 기록이 새 사람의 것으로 보이지 않음. 감사 기록은 원래 이름 유지."""
    name = f"{u['name']} #{u['id']}"
    if not c.execute("UPDATE users SET active=false, deleted_at=now(), name=%s, key_hash=%s WHERE id=%s AND deleted_at IS NULL", (name, _hash(secrets.token_hex(32)), u["id"])).rowcount:
        raise LookupError("팀원 없음")
    c.execute(_CLOSE, ("담당 AI 팀원이 삭제됨. 다른 팀원에게 다시 맡기기", u["id"]))
    for table in ("repo_members", "module_owners", "messenger_links", "messenger_codes"):
        c.execute(f"DELETE FROM {table} WHERE user_id=%s", (u["id"],))
    for table, col in (("memories", "author"), ("memories", "lesson_by"), ("memories", "reviewed_by"), ("rules", "created_by"), ("rules", "approved_by")):
        c.execute(f"UPDATE {table} SET {col}=%s WHERE {col}=%s", (name, u["name"]))
    return name


# ── 사람 ───────────────────────────────────────────────
ROLES = ("user", "reviewer", "admin", "auditor")


def _human_repos(names: list[str]) -> list[int]:
    have = {r["name"]: r["id"] for r in db.rows("SELECT id, name FROM repos WHERE folder_key IS NULL AND NOT archived AND name = ANY(%s)", names)}
    if bad := [n for n in names if n not in have]:
        raise ValueError(f"등록되지 않은 저장소: {', '.join(bad)}")
    return list(have.values())


def add_person(actor: str, name: str, role: str = "user", repos: list[str] = ()) -> dict:
    """사람 팀원 등록. 접속 키는 이때 한 번만 반환."""
    if not NAME.fullmatch(name) or name in (SERVER_AI, *(tr(SERVER_AI, x) for x in LANGS), "main", "offer", "knowhow"):
        raise ValueError("이름: 글자, 숫자, . _ - 만 사용. 40자 이하, 띄어쓰기 불가")
    if role not in ROLES:
        raise ValueError(f"권한: {', '.join(ROLES)} 중 선택")
    want, key = _human_repos(list(dict.fromkeys(repos))), "ak-" + secrets.token_urlsafe(32)
    u = db.row("INSERT INTO users(name,role,key_hash) VALUES (%s,%s,%s) ON CONFLICT (name) DO NOTHING RETURNING id", name, role, _hash(key))
    if not u:
        raise ValueError(f"이미 있는 이름: {name}")
    for r in want:
        db.run("INSERT INTO repo_members VALUES (%s,%s)", r, u["id"])
    db.audit(actor, "user.add", name, role=role, repos=list(repos))
    return {"id": u["id"], "name": name, "key": key}


def _delete_person(u: dict, sponsor: str | None, with_ai: bool) -> dict:
    """책임자가 없는 AI 팀원이 생기지 않도록, 맡은 AI 팀원은 새 책임자에게 넘기거나 함께 삭제."""
    out: dict = {"ai": [], "moved": []}
    with db.pool().connection() as c:
        # 관리자 두 명을 동시에 삭제해도 한 명은 남도록 관리자 행을 함께 잠금
        admins = c.execute("SELECT id FROM users WHERE kind='human' AND active AND role='admin' ORDER BY id FOR UPDATE").fetchall()
        if [a["id"] for a in admins] == [u["id"]]:
            raise ValueError("마지막 관리자는 삭제 불가. 다른 관리자를 먼저 등록")
        own = c.execute("SELECT id, name FROM users WHERE kind='ai' AND sponsor_id=%s AND deleted_at IS NULL ORDER BY name FOR UPDATE", (u["id"],)).fetchall()
        if own and sponsor:
            s = c.execute("SELECT id FROM users WHERE name=%s AND id<>%s AND active AND kind='human' AND role IN ('user','reviewer','admin') FOR SHARE", (sponsor, u["id"])).fetchone()
            if not s:
                raise ValueError(f"책임자는 사용 중인 사람 계정이어야 함: {sponsor}")
            c.execute("UPDATE users SET sponsor_id=%s WHERE id = ANY(%s)", (s["id"], [a["id"] for a in own]))
            out["moved"] = [a["name"] for a in own]
        elif own and with_ai:
            for a in own:
                _erase(c, a)
            out["ai"] = [a["name"] for a in own]
        elif own:
            raise ValueError(f"이 사람이 책임자인 AI 팀원이 있음: {', '.join(a['name'] for a in own)}. 새 책임자를 정하거나 함께 삭제 선택")
        out["kept"] = _erase(c, u)
    return out


def change_person(actor: str, user_id: int, action: str, role: str | None = None, repos: list[str] | None = None, sponsor: str | None = None, with_ai: bool = False) -> dict:
    """on·off: 사용·중지, key: 접속 키 재발급, edit: 권한·저장소 변경, delete: 삭제(복구 불가). 본인의 중지·삭제·권한·키는 변경 불가(관리자가 없어지는 상황 방지).
    sponsor, with_ai: 삭제할 때 맡은 AI 팀원의 새 책임자, 또는 함께 삭제."""
    u = db.row("SELECT id, name, role FROM users WHERE id=%s AND kind='human' AND deleted_at IS NULL", user_id)
    if not u:
        raise LookupError("팀원 없음")
    if u["name"] == actor and (action != "edit" or role not in (None, u["role"])):
        raise ValueError("본인 계정의 중지, 삭제, 권한 변경, 접속 키 재발급은 불가. 다른 관리자에게 요청")
    out = {"id": user_id, "name": u["name"]}
    if action == "off":
        db.run("UPDATE users SET active=false WHERE id=%s", user_id)
        out["ai"] = [a["name"] for a in db.rows("SELECT id, name FROM users WHERE active AND kind='ai' AND sponsor_id=%s", user_id) if change(actor, a["id"], "off")]
    elif action == "delete":
        out |= _delete_person(u, sponsor, with_ai)
        for name in out["ai"]:
            db.audit(actor, "member.delete", name, sponsor=u["name"])
        db.audit(actor, "user.delete", u["name"], kept=out["kept"], sponsor=sponsor if out["moved"] else None, moved=out["moved"], ai=out["ai"])
        return out
    elif action == "on":
        db.run("UPDATE users SET active=true WHERE id=%s", user_id)
    elif action == "key":
        out["key"] = "ak-" + secrets.token_urlsafe(32)
        db.run("UPDATE users SET key_hash=%s WHERE id=%s", _hash(out["key"]), user_id)
    elif action == "edit":
        if role is not None and role not in ROLES:
            raise ValueError(f"권한: {', '.join(ROLES)} 중 선택")
        want = None if repos is None else _human_repos(list(dict.fromkeys(repos)))
        if role is not None:
            db.run("UPDATE users SET role=%s WHERE id=%s", role, user_id)
        if want is not None:                    # 등록 해제한 저장소와 개인 폴더의 권한은 유지
            db.run("""DELETE FROM repo_members m USING repos r WHERE r.id=m.repo_id AND m.user_id=%s AND r.folder_key IS NULL AND NOT r.archived AND r.id <> ALL(%s)""", user_id, want)
            for r in want:
                db.run("INSERT INTO repo_members VALUES (%s,%s) ON CONFLICT DO NOTHING", r, user_id)
    else:
        raise ValueError(f"알 수 없는 동작: {action}")
    db.audit(actor, f"user.{action}", u["name"], **{k: v for k, v in {"role": role, "repos": repos}.items() if v is not None})
    return out


def listing(ids: list[int], everyone: bool = False) -> list[dict]:
    """같은 저장소를 쓰는 구성원. everyone: 관리자용 전체 목록.
    작업·노하우 건수는 AI 만 표시. 사람은 실패 기록을 꺼리지 않도록 개인별 건수를 집계하지 않음."""
    shared = "r.folder_key IS NULL AND (%(all)s OR r.id = ANY(%(ids)s))"
    out = db.named(f"""SELECT {FIELDS}, u.seen_at, s.name AS sponsor, u.active AND (u.kind='human' OR s.active) AS active,
        array(SELECT r.name FROM repo_members m JOIN repos r ON r.id=m.repo_id WHERE m.user_id=u.id AND {shared} ORDER BY r.name) AS repos
        FROM users u LEFT JOIN users s ON s.id=u.sponsor_id
        WHERE u.deleted_at IS NULL AND (%(all)s OR u.active AND EXISTS (SELECT 1 FROM repo_members m JOIN repos r ON r.id=m.repo_id WHERE m.user_id=u.id AND {shared}))
        ORDER BY u.kind DESC, u.active DESC, u.name""", all=everyone, ids=ids)
    ai = [u["id"] for u in out if is_ai(u)]
    stat = {r["assignee_id"]: r for r in db.named("""SELECT assignee_id, count(*) FILTER (WHERE status='queued' AND NOT submitted) AS waiting,
        count(*) FILTER (WHERE status IN ('running','verifying') OR status='queued' AND submitted) AS working, count(*) FILTER (WHERE status='review' AND collab_id IS NULL) AS review,
        count(*) FILTER (WHERE status='approved' AND collab_id IS NULL) AS approved, count(*) FILTER (WHERE status IN ('rejected','failed') AND collab_id IS NULL) AS failed
        FROM tasks WHERE assignee_id = ANY(%(ai)s) AND (%(all)s OR repo_id = ANY(%(ids)s)) GROUP BY 1""", ai=ai, all=everyone, ids=ids)}
    made = {r["author"]: r["n"] for r in db.named("""SELECT author, count(*) AS n FROM memories WHERE author_kind='ai' AND NOT retired
        AND (%(all)s OR repo_id = ANY(%(ids)s)) GROUP BY 1""", all=everyone, ids=ids)}
    zero = {"waiting": 0, "working": 0, "review": 0, "approved": 0, "failed": 0}
    for u in out:
        if is_ai(u):
            p = provider_of(u)
            u.update(runner_name=tr(RUNNER[u["runner"]]), provider=p, external=providers.is_external(p), made=made.get(u["name"], 0),
                     tasks={k: stat.get(u["id"], zero)[k] for k in zero})
    return [{k: v for k, v in u.items() if k != "sponsor_id"} for u in out]
