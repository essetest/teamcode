"""저장소 관리: 등록, 변경, 해제, 준비(소스 받기 → 색인 → Maven 의존성). 웹 화면과 명령줄(teamcode.sh repo)이 같은 기능 사용.

등록 해제는 저장소만 목록에서 빼고 쌓인 노하우와 작업 기록은 유지. 기록이 하나도 없을 때만 완전히 삭제.
"""
import logging
import os
import re
import shutil
import time
from pathlib import Path

import httpx

from . import db, gitauth, gitops, index
from .config import data_path, load
from .mask import mask

log = logging.getLogger("teamcode.repos")
NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]{0,99}")      # 폴더 이름으로 사용
JDKS = (21, 17)
_SKIP = {"node_modules", "target", "build", "vendor", ".cache", ".m2", ".gradle", ".venv"}


# ── 이 서버의 폴더 ─────────────────────────────────────
def local_root() -> Path | None:
    """컨테이너가 읽기 전용으로 볼 수 있는 폴더. 지정: teamcode.sh git local <폴더>"""
    p = os.environ.get("TEAMCODE_LOCAL_GIT")
    return Path(p) if p and Path(p).is_dir() else None


def local_host() -> str:
    """화면에 표시할 실제 폴더 이름."""
    return (os.environ.get("TEAMCODE_LOCAL_GIT_HOST") or os.environ.get("TEAMCODE_LOCAL_GIT") or "").rstrip("/")


def _is_git(d: Path) -> bool:
    return (d / ".git").is_dir() or (d / "HEAD").is_file() and (d / "objects").is_dir() and (d / "refs").is_dir()


def local_list() -> list[str]:
    """폴더 안의 Git 저장소. 4단계까지, 10초까지만 찾음."""
    root, out, end = local_root(), [], time.monotonic() + 10
    todo = [(root, 0)] if root else []
    while todo and len(out) < 500 and time.monotonic() < end:
        d, depth = todo.pop(0)
        try:
            if _is_git(d):
                out.append(str(d.relative_to(root)))
            elif depth < 4:
                todo += [(Path(e.path), depth + 1) for e in sorted(os.scandir(d), key=lambda e: e.name)
                         if e.is_dir(follow_symlinks=False) and not e.name.startswith(".") and e.name not in _SKIP]
        except OSError:
            continue
    return sorted(out)


def local_url(rel: str) -> str:
    root = local_root()
    if not root:
        raise ValueError("이 서버의 저장소 폴더가 지정되지 않음. 서버에서 teamcode.sh git local <폴더> 실행 필요")
    p = (root / rel.strip().lstrip("/")).resolve()
    if not p.is_relative_to(root.resolve()) or not _is_git(p):
        raise ValueError(f"Git 저장소가 아니거나 지정한 폴더 밖의 경로: {rel}")
    return str(p)


# ── 내장 Git ───────────────────────────────────────────
def builtin_list() -> list[dict]:
    who = gitauth.builtin_login()
    if not gitauth.builtin_on() or not who:
        raise ValueError("내장 Git 서버가 설치되지 않음. 서버에서 teamcode.sh git builtin 실행 필요")
    out, page = [], 1
    try:
        with httpx.Client(auth=who, timeout=10, trust_env=False) as c:
            while page <= 20:
                r = c.get(f"{gitauth.BUILTIN}/api/v1/repos/search", params={"limit": 50, "page": page})
                r.raise_for_status()
                rows = r.json()["data"]
                out += [{"name": x["full_name"], "url": f"{gitauth.BUILTIN}/{x['full_name']}.git", "empty": x["empty"]} for x in rows]
                if len(rows) < 50:
                    break
                page += 1
    except (httpx.HTTPError, KeyError, ValueError) as e:
        raise RuntimeError(f"내장 Git 서버 응답 오류: {type(e).__name__}. 서버에서 teamcode.sh status 로 확인") from e
    return out


# ── 연결 확인 ──────────────────────────────────────────
def _target(source: str, url: str, account_id: int | None, auth: dict | None) -> tuple[str, dict | None, gitauth.Address | None]:
    """등록 화면의 입력 → Git 주소와 접속 정보."""
    if source == "local":
        return local_url(url), None, None
    a = gitauth.parse(url)
    if a.scheme == "ssh" and not account_id and not auth:
        raise ValueError("ssh 주소는 SSH 키 필요. 토큰이나 비밀번호를 쓰려면 https 주소 입력")
    if account_id:
        acc = gitauth.get(account_id)
        if acc["origin"] != a.origin:
            raise ValueError(f"저장소 주소와 접속 정보의 서버가 다름: {a.origin}, {acc['origin']}")
        return a.url, acc, a
    return a.url, gitauth.draft(a, **auth) if auth else None, a


def check(actor: str, source: str, url: str, account_id: int | None = None, auth: dict | None = None, trust: str = "") -> dict:
    """접속 시험. SSH 서버 키를 아직 확인하지 않았으면 접속하지 않고 지문만 반환. trust: 관리자가 확인한 서버 키."""
    url, acc, a = _target(source, url, account_id, auth)
    if a and a.scheme == "ssh":
        if trust:
            acc["known_hosts"] = gitauth.hosts_text(trust, a)
            if acc["id"]:
                gitauth.edit(actor, acc["id"], known_hosts=trust)
        if not acc["known_hosts"]:
            return {"url": url, "host_key": gitauth.scan(a)}
    found = gitauth.branches(url, acc)
    return {"url": url, "name": _suggest(url), "registered": _same(url), **found}


def _suggest(url: str) -> str:
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", re.sub(r"(/\.git|\.git)?/*$", "", url).replace(":", "/").split("/")[-1]).strip("-.")[:90] or "repo"
    new, n = name, 1
    while db.row("SELECT 1 FROM repos WHERE name=%s", new):
        n += 1
        new = f"{name}-{n}"
    return new


def _same(url: str, but: int = 0) -> str | None:
    """같은 저장소가 이미 있으면 그 이름. 노하우가 둘로 나뉘는 상황 방지."""
    from .sessions import norm_url
    want = norm_url(url)
    return next((r["name"] for r in db.rows("SELECT name, git_url, git_aliases FROM repos WHERE folder_key IS NULL AND id<>%s ORDER BY id", but)
                 if want in {norm_url(x) for x in (r["git_url"], *r["git_aliases"])}), None)


def _aliases(source: str, url: str) -> list[str]:
    """개발자 PC 의 같은 저장소를 알아보기 위한 다른 주소."""
    out = []
    if url.startswith(gitauth.BUILTIN + "/"):
        out.append(f"{(os.environ.get('TEAMCODE_PUBLIC_URL') or '').rstrip('/')}/git/{url[len(gitauth.BUILTIN) + 1:]}")
    if source == "local":
        out.append(f"{local_host()}/{Path(url).relative_to(local_root().resolve())}".removesuffix("/."))
        try:
            with gitauth.session(url, None) as env:
                remote = gitops._git(["-C", url, "config", "--get", "remote.origin.url"], env).strip()
            if remote and not re.search(r"://[^/@]*:[^/@]*@", remote):
                out.append(remote)
        except RuntimeError:                     # origin 이 없는 저장소
            pass
    return [x for x in out if not x.startswith("/git/")]


# ── 등록·변경·해제 ─────────────────────────────────────
def _people(users: list[str]) -> list[str]:
    have = {r["name"] for r in db.rows("SELECT name FROM users WHERE kind='human' AND active")}
    if bad := set(users) - have:
        raise ValueError(f"사용 중인 사람 계정이 아님: {', '.join(sorted(bad))}")
    return list(users)


def _access(repo_id: int, users: list[str]) -> None:
    """사람의 접근 권한만 변경. AI 팀원은 팀원 화면에서 관리."""
    with db.pool().connection() as c:
        c.execute("DELETE FROM repo_members m USING users u WHERE u.id=m.user_id AND u.kind='human' AND m.repo_id=%s AND u.name <> ALL(%s)", (repo_id, users))
        c.execute("INSERT INTO repo_members SELECT %s, id FROM users WHERE kind='human' AND name = ANY(%s) ON CONFLICT DO NOTHING", (repo_id, users))


def _project(name: str | None) -> int | None:
    if not name:
        return None
    if len(name) > 100 or not name.isprintable():
        raise ValueError("프로젝트 이름 형식 오류")
    return db.row("INSERT INTO projects(name) VALUES (%s) ON CONFLICT (name) DO UPDATE SET name=excluded.name RETURNING id", name)["id"]


def _branch(url: str, acc: dict | None, want: str) -> str:
    found = gitauth.branches(url, acc)
    if not found["branches"]:
        raise ValueError("아직 커밋이 없는 저장소. 첫 커밋을 push 한 뒤 등록")
    if want and want not in found["branches"]:
        raise ValueError(f"없는 브랜치: {want}")
    return want or found["default"]


def ready_to_add(name: str, jdk: int, users: list[str]) -> list[str]:
    if not NAME.fullmatch(name):
        raise ValueError("저장소 이름: 영문·숫자·._- 만 사용, 100자 이내")
    if jdk not in JDKS:
        raise ValueError("JDK 버전: 21, 17 중 선택")
    users = _people(users)
    if r := db.row("SELECT archived FROM repos WHERE name=%s", name):
        raise ValueError(f"등록 해제한 저장소와 같은 이름: {name}. 저장소 관리에서 다시 사용 선택" if r["archived"] else f"이미 있는 저장소 이름: {name}")
    return users


def add(actor: str, source: str, url: str, name: str = "", branch: str = "", jdk: int = 21, project: str | None = None, users: list[str] = (),
        account_id: int | None = None, auth: dict | None = None, account_name: str = "") -> dict:
    """접속을 확인한 뒤 등록. 소스 받기와 색인은 뒤에서 진행(prepare)."""
    raw, (url, acc, a) = url, _target(source, url, account_id, auth)
    name = name.strip() or _suggest(url)
    users = ready_to_add(name, jdk, users)
    if same := _same(url):
        raise ValueError(f"이미 등록된 저장소: {same}. 브랜치와 주소는 그 저장소에서 변경")
    if a and a.scheme == "ssh" and not acc["known_hosts"]:
        raise ValueError("SSH 서버 키 확인 필요. 연결 확인부터 진행")
    branch = _branch(url, acc, branch.strip())
    if acc and not acc["id"]:
        acc = gitauth.save(actor, acc, account_name)
    pid = _project(project)
    r = db.row("""INSERT INTO repos(name,git_url,git_aliases,branch,jdk,project_id,git_account_id,sync) VALUES (%s,%s,%s,%s,%s,%s,%s,'queued')
                  ON CONFLICT DO NOTHING RETURNING id""", name, url, _aliases(source, url), branch, jdk, pid, acc and acc["id"])
    if not r:
        raise ValueError(f"이미 있는 저장소 이름: {name}")
    _access(r["id"], users)
    db.audit(actor, "repo.add", name, url=raw if source == "local" else url, branch=branch, users=users, project=project)
    return {"name": name}


def find(name: str) -> dict:
    r = db.row("SELECT * FROM repos WHERE name=%s AND folder_key IS NULL", name)
    if not r:
        raise LookupError(f"저장소 없음: {name}")
    return r


def edit(actor: str, name: str, url: str | None = None, account_id: int | None = None, branch: str | None = None, jdk: int | None = None,
         project: str | None = None, users: list[str] | None = None) -> dict:
    """지정한 항목만 변경. account_id 0: 접속 정보 없음, project 빈 글자: 프로젝트 없음."""
    r = find(name)
    if jdk is not None and jdk not in JDKS:
        raise ValueError("JDK 버전: 21, 17 중 선택")
    users = None if users is None else _people(users)
    new_url, acc_id = r["git_url"], r["git_account_id"] if account_id is None else account_id or None
    if url is not None and url.strip() not in (place(r["git_url"]), r["git_url"]):
        if r["git_url"].startswith("/"):
            raise ValueError("서버 폴더로 등록한 저장소의 주소는 변경 불가. 새 저장소로 등록")
        new_url = gitauth.parse(url).url
        if same := _same(new_url, r["id"]):
            raise ValueError(f"이미 등록된 저장소: {same}. 브랜치와 주소는 그 저장소에서 변경")
    if new_url != r["git_url"] or acc_id != r["git_account_id"] or branch and branch != r["branch"]:
        acc = gitauth.get(acc_id) if acc_id else None
        if new_url.startswith("/") and acc:
            raise ValueError("서버의 폴더는 접속 정보를 사용하지 않음")
        if acc and gitauth.parse(new_url).origin != acc["origin"]:
            raise ValueError(f"저장소 주소와 접속 정보의 서버가 다름: {gitauth.parse(new_url).origin}, {acc['origin']}")
        branch = _branch(new_url, acc, (branch or r["branch"]).strip())
        db.run("""UPDATE repos SET git_url=%s, git_account_id=%s, branch=%s, git_aliases=CASE WHEN git_url=%s THEN git_aliases ELSE array_append(git_aliases, git_url) END,
                  sync=CASE WHEN archived THEN sync ELSE 'queued' END WHERE id=%s""", new_url, acc_id, branch, new_url, r["id"])
    if jdk is not None and jdk != r["jdk"]:
        db.run("UPDATE repos SET jdk=%s, sync=CASE WHEN archived THEN sync ELSE 'queued' END WHERE id=%s", jdk, r["id"])
    if project is not None:
        db.run("UPDATE repos SET project_id=%s WHERE id=%s", _project(project.strip()), r["id"])
    if users is not None:
        _access(r["id"], users)
    db.audit(actor, "repo.edit", name, url=gitauth.shown(new_url), branch=branch, jdk=jdk, project=project, users=users)
    return {"name": name}


def refresh(actor: str, name: str) -> dict:
    r = find(name)
    if r["archived"]:
        raise ValueError("등록 해제한 저장소. 다시 사용을 먼저 선택")
    db.run("UPDATE repos SET sync='queued' WHERE id=%s AND sync <> 'running'", r["id"])
    db.audit(actor, "repo.sync", name)
    return {"name": name}


def restore(actor: str, name: str) -> dict:
    r = find(name)
    db.run("UPDATE repos SET archived=false, sync='queued' WHERE id=%s", r["id"])
    db.audit(actor, "repo.restore", name)
    return {"name": name}


_HISTORY = """SELECT EXISTS (SELECT 1 FROM tasks WHERE repo_id=%(id)s) OR EXISTS (SELECT 1 FROM memories WHERE repo_id=%(id)s) OR EXISTS (SELECT 1 FROM sessions WHERE repo_id=%(id)s)
    OR EXISTS (SELECT 1 FROM rules WHERE repo_id=%(id)s) OR EXISTS (SELECT 1 FROM modules WHERE repo_id=%(id)s) OR EXISTS (SELECT 1 FROM talks WHERE repo_id=%(id)s) AS kept"""


def remove(actor: str, name: str) -> dict:
    """원본 저장소는 변경하지 않음. 노하우나 기록이 있으면 숨기기만 하고, 없으면 등록 정보와 사본 삭제."""
    r = find(name)
    if db.row("SELECT 1 FROM tasks WHERE repo_id=%s AND status IN ('queued','running','verifying')", r["id"]):
        raise ValueError("진행 중인 작업이 있어 등록 해제 불가. 작업이 끝나거나 취소한 뒤 다시 시도")
    kept = db.named(_HISTORY, id=r["id"])[0]["kept"]
    if kept:
        db.run("UPDATE repos SET archived=true WHERE id=%s", r["id"])
    else:
        if not db.run("DELETE FROM repos WHERE id=%s AND sync <> 'running'", r["id"]):
            raise ValueError("소스를 받는 중. 끝난 뒤 다시 시도")
        gitops.forget(r)
        shutil.rmtree(data_path("m2") / r["name"], ignore_errors=True)
        (data_path("repos") / f"{r['name']}.index.lock").unlink(missing_ok=True)
    db.audit(actor, "repo.remove", name, kept=kept)
    return {"name": name, "kept": kept}


# ── 현황 ───────────────────────────────────────────────
def listing(ids: list[int], full: bool) -> list[dict]:
    """full: 관리자·감사자용 전체. 그 외는 권한이 있는 저장소의 이름과 상태만."""
    from . import forge
    out = []
    for r in db.named("""SELECT r.*, p.name AS project, a.name AS account, a.auth,
            array(SELECT u.name FROM repo_members m JOIN users u ON u.id=m.user_id WHERE m.repo_id=r.id AND u.kind='human' AND u.active ORDER BY u.name) AS users,
            (SELECT count(*) FROM memories WHERE repo_id=r.id AND NOT retired) AS memories, (SELECT count(*) FROM tasks WHERE repo_id=r.id AND source<>'eval') AS tasks
            FROM repos r LEFT JOIN projects p ON p.id=r.project_id LEFT JOIN git_accounts a ON a.id=r.git_account_id
            WHERE r.folder_key IS NULL AND (%(all)s OR r.id = ANY(%(ids)s) AND NOT r.archived) ORDER BY r.archived, r.name""", all=full, ids=ids):
        x = {k: r[k] for k in ("name", "branch", "jdk", "project", "archived", "sync", "sync_at", "memories", "tasks")}
        info = r["sync_info"]
        x |= {"ready": r["indexed_commit"] is not None, "commit": (r["indexed_commit"] or "")[:10], "step": info.get("step"), "deps": info.get("deps"), "source": kind(r["git_url"]), "clone": forge.clone_url(r["git_url"])}
        if full:
            x |= {"url": place(r["git_url"]), "account_id": r["git_account_id"], "account": r["account"], "users": r["users"], "error": info.get("error"), "deps_error": info.get("deps_error")}
        out.append(x)
    return out


def kind(url: str) -> str:
    root = local_root()
    if url.startswith("/"):
        return "local" if root and Path(url).is_relative_to(root.resolve()) else "copy"       # copy: 명령(add-repo)으로 등록한 폴더의 사본
    return "builtin" if url.startswith(gitauth.BUILTIN + "/") else "remote"


def place(url: str) -> str:
    """이 서버의 폴더는 컨테이너 안 경로 대신 실제 폴더로 표시."""
    if kind(url) == "local":
        return f"{local_host()}/{Path(url).relative_to(local_root().resolve())}".removesuffix("/.")
    return gitauth.shown(url)


# ── 준비 (scheduler 가 실행) ───────────────────────────
def recover() -> int:
    return db.run("UPDATE repos SET sync='queued' WHERE sync='running'")


def next_one() -> bool:
    """등록·갱신을 기다리는 저장소 1개 처리. 없으면 False."""
    r = db.row("""UPDATE repos SET sync='running' WHERE id=(SELECT id FROM repos WHERE sync='queued' AND NOT archived AND folder_key IS NULL
                  ORDER BY indexed_commit IS NOT NULL, id FOR UPDATE SKIP LOCKED LIMIT 1) RETURNING *""")
    if r:
        prepare(r)
    return bool(r)


def _info(repo: dict, state: str | None = None, **values) -> None:
    db.run("UPDATE repos SET sync_info = sync_info || %s, sync = coalesce(%s, sync), sync_at = CASE WHEN %s::text='ready' THEN now() ELSE sync_at END WHERE id=%s",
           db.j(values), state, state, repo["id"])


def prepare(repo: dict) -> None:
    """소스 받기 → 색인 → Maven 의존성. 의존성 수집에 실패해도 질문·코드 수정은 가능하므로 등록은 완료로 처리."""
    try:
        _info(repo, step="소스 받는 중", error=None)
        key = gitops.build_key(repo, gitops.fetch(repo))
        _info(repo, step="코드 색인 중")
        index.index_repo(repo)
        index.fill_embeddings()
        if gitops.has_pom(repo, repo["branch"]):
            _info(repo, step="Maven 의존성 받는 중")
            try:
                code, out = warm(repo)
                deps, error = ("failed", mask(out[-1500:])) if code else ("ready", None)
            except (RuntimeError, OSError, ValueError) as e:
                deps, error = "failed", mask(str(e))[:1500]
        else:
            deps, error = "none", None
        # 처리하는 동안 주소나 브랜치를 바꿔 다시 요청한 경우에는 대기 상태 유지
        db.run("UPDATE repos SET sync='ready' WHERE id=%s AND sync='running'", repo["id"])
        _info(repo, step=None, deps=deps, deps_error=error, deps_key=key)
        db.run("UPDATE repos SET sync_at=now() WHERE id=%s", repo["id"])
    except Exception as e:                       # 화면에 원인 표시. 다른 저장소의 처리는 계속
        log.warning("저장소 준비 실패 %s: %s", repo["name"], mask(str(e))[:500])
        failed(repo, e)


def failed(repo: dict, e: Exception) -> None:
    _info(repo, step=None, error=gitauth.explain(e))
    db.run("UPDATE repos SET sync='failed' WHERE id=%s AND sync <> 'queued'", repo["id"])


def tick(repo: dict) -> None:
    """10분마다 새 커밋 반영. 토큰 만료 등으로 실패하면 화면에 표시하고, 다시 되면 해제."""
    try:
        index.index_repo(repo)
        if _parts_changed(repo):
            db.run("UPDATE repos SET sync='queued' WHERE id=%s AND sync IN ('ready','failed')", repo["id"])
            db.audit("scheduler", "repo.sync", repo["name"], reason="pom.xml")
        elif repo["sync"] == "failed":
            _info(repo, "ready", step=None, error=None)
        else:
            db.run("UPDATE repos SET sync_at=now() WHERE id=%s", repo["id"])
    except Exception as e:
        log.warning("색인 실패 %s: %s", repo["name"], mask(str(e))[:500])
        failed(repo, e)


def _parts_changed(repo: dict) -> bool:
    """pom.xml 이 새로 생기거나 바뀐 저장소는 Maven 부품을 다시 받음. 사람이 push 한 내용만 대상이고, AI 가 작업 중에 쓴 pom.xml 은 해당 없음."""
    if not load().sandbox.get("auto_deps", True):
        return False
    key, info = gitops.build_key(repo, repo["branch"]), repo["sync_info"]
    if "deps_key" not in info:                  # 0.2.1.5 이하에서 등록. 이미 준비된 부품은 유지하고 지금 내용을 기준으로 기록
        if info.get("deps") != "none" or not key:
            _info(repo, deps_key=key)
            return False
    return key != info.get("deps_key", "")


def warm(repo: dict) -> tuple[int, str]:
    """격리 실행은 네트워크가 없으므로 Maven 의존성을 미리 수집."""
    from . import sandbox
    ws = gitops.Workspace(repo, gitops.fetch(repo), f"warm-{repo['name']}")
    try:
        data_path("m2", repo["name"])
        sock, limit = os.environ.get("TEAMCODE_RUNNER"), 3600
        return sandbox.request(sock, {"action": "warm", "repo": repo["name"], "jdk": repo["jdk"], "timeout": limit}) if sock else sandbox.warm(repo["name"], repo["jdk"], limit)
    finally:
        ws.discard()
