"""내장 Git 서버(Gitea)에 저장소 만들기: 빈 저장소, 소스만 있는 폴더의 사본. 사람 팀원의 Git 계정과 접근 권한.

여기서 만든 저장소의 소유자는 서버 계정(teamcode). 저장소 관리·프로젝트에서 정한 사람만 clone·push 할 수 있도록 공동작업자를 맞춤.
사람이 Git 화면에서 직접 만든 저장소의 권한은 바꾸지 않음.
"""
import logging
import os
import re
import secrets
import tempfile
from pathlib import Path

import httpx

from . import db, gitauth, gitops, repos

log = logging.getLogger("teamcode.forge")
LOGIN = re.compile(r"[A-Za-z][A-Za-z0-9_-]{1,38}")
MAX_FILES, MAX_FILE, MAX_TOTAL = 50_000, 100 << 20, 1 << 30
# 소스 폴더를 올릴 때 제외. 폴더의 .gitignore 가 우선
EXCLUDE = ("node_modules/", "target/", ".gradle/", ".venv/", "__pycache__/", ".idea/", "*.class", ".DS_Store", "Thumbs.db",
           ".env", ".env.*", "!.env.example", "*.pem", "*.key", "*.p12", "*.pfx", "*.jks", "*.keystore", "id_rsa", "id_ed25519")
_WHO = {f"GIT_{x}_{k}": v for x in ("AUTHOR", "COMMITTER") for k, v in (("NAME", "TeamCode"), ("EMAIL", "teamcode@teamcode.invalid"))}


def _api(method: str, path: str, body: dict | None = None, ok: tuple = (), **params) -> httpx.Response:
    """내장 Git 의 관리 기능 호출. ok: 오류로 보지 않을 응답 코드."""
    who = gitauth.builtin_login()
    if not gitauth.builtin_on() or not who:
        raise ValueError("내장 Git 서버가 설치되지 않음. 서버에서 teamcode.sh git builtin 실행 필요")
    try:
        r = httpx.request(method, f"{gitauth.BUILTIN}/api/v1{path}", json=body, params=params, auth=who, timeout=30, trust_env=False)
        if r.status_code not in ok:
            r.raise_for_status()
        return r
    except httpx.HTTPError as e:
        why = f"HTTP {e.response.status_code}" if isinstance(e, httpx.HTTPStatusError) else type(e).__name__
        raise RuntimeError(f"내장 Git 서버 응답 오류: {why}. 서버에서 teamcode.sh status 로 확인") from e


# ── 소스만 있는 폴더 ───────────────────────────────────
def folders() -> list[str]:
    """지정한 폴더 안에서 Git 저장소가 아닌 폴더. 2단계까지."""
    root, out = repos.local_root(), []
    if not root or repos._is_git(root):
        return []
    todo = [(root, 0)]
    while todo and len(out) < 500:
        d, depth = todo.pop(0)
        try:
            inside = sorted(os.scandir(d), key=lambda e: e.name)
        except OSError:
            continue
        if any(e.is_file(follow_symlinks=False) and not e.name.startswith(".") for e in inside) or depth and any(e.is_dir(follow_symlinks=False) for e in inside):
            out.append(str(d.relative_to(root)))
        if depth < 2:
            todo += [(Path(e.path), depth + 1) for e in inside if e.is_dir(follow_symlinks=False) and not e.name.startswith(".") and e.name not in repos._SKIP and not repos._is_git(Path(e.path))]
    return sorted(out)


def _folder(rel: str) -> Path:
    root = repos.local_root()
    if not root:
        raise ValueError("이 서버의 저장소 폴더가 지정되지 않음. 서버에서 teamcode.sh git local <폴더> 실행 필요")
    root = root.resolve()
    p = (root / rel.strip().lstrip("/")).resolve()
    if not p.is_relative_to(root) or not p.is_dir():
        raise ValueError(f"폴더가 없거나 지정한 폴더 밖의 경로: {rel}")
    if any(repos._is_git(d) for d in (p, *p.parents) if d.is_relative_to(root)):
        raise ValueError(f"이미 Git 저장소인 폴더: {rel}. 저장소 등록에서 '이 서버의 폴더에 있는 Git 저장소' 선택")
    return p


def _commit(src: Path, tmp: str) -> dict:
    """원본 폴더에는 아무것도 쓰지 않고 임시 저장소에 첫 커밋 생성. 반환: 파일 수와 제외한 항목."""
    gitops._git(["init", "-q", "-b", "main", tmp])
    (Path(tmp) / ".git/info").mkdir(exist_ok=True)
    (Path(tmp) / ".git/info/exclude").write_text("\n".join(EXCLUDE) + "\n", encoding="utf-8")
    env = {"GIT_DIR": f"{tmp}/.git", "GIT_WORK_TREE": str(src), **_WHO}

    def ls(*args):
        return [x for x in gitops._git(["ls-files", "-o", "-z", "--exclude-standard", *args], env, cwd=str(src)).split("\0") if x]
    files = ls()
    if inner := [x for x in files if x.endswith("/")]:
        raise ValueError(f"폴더 안에 다른 Git 저장소가 있음: {', '.join(inner[:3])}. 그 저장소를 각각 등록하거나 밖으로 옮긴 뒤 다시 시도")
    if not files:
        raise ValueError("올릴 파일이 없는 폴더")
    if len(files) > MAX_FILES:
        raise ValueError(f"파일이 너무 많음: {len(files)}개 (최대 {MAX_FILES}개). 필요 없는 폴더를 .gitignore 에 추가")
    total = 0
    for x in files:
        size = os.lstat(src / x).st_size
        total += size
        if size > MAX_FILE:
            raise ValueError(f"100MB 보다 큰 파일: {x}. .gitignore 에 추가하거나 옮긴 뒤 다시 시도")
    if total > MAX_TOTAL:
        raise ValueError("폴더의 크기가 1GB 를 넘음. 필요 없는 파일을 .gitignore 에 추가")
    skipped = ls("-i", "--directory")
    gitops._git(["add", "-A"], env, cwd=str(src))
    gitops._git(["commit", "-q", "-m", "첫 커밋: 소스 폴더에서 가져옴"], env, cwd=str(src))
    return {"files": len(files), "skipped": skipped[:50], "skipped_count": len(skipped)}


# ── 저장소 만들기 ──────────────────────────────────────
def create(actor: str, name: str, folder: str | None = None, jdk: int = 21, project: str | None = None, users: list[str] = ()) -> dict:
    """내장 Git 에 비공개 저장소를 만들고 바로 등록. folder: 첫 내용으로 올릴 소스 폴더."""
    name = name.strip()
    repos.ready_to_add(name, jdk, users)
    if name.startswith(".") or re.search(r"\.(git|wiki|rss|atom)$", name, re.I) or name == "-":
        raise ValueError("사용할 수 없는 저장소 이름. .git, .wiki, .rss, .atom 으로 끝나는 이름은 제외")
    out: dict = {"name": name}
    with tempfile.TemporaryDirectory(prefix="teamcode-new-") as tmp:
        if folder is not None:
            out |= _commit(_folder(folder), tmp)
        r = _api("POST", "/user/repos", {"name": name, "private": True, "default_branch": "main", "auto_init": folder is None, **({"readme": "Default"} if folder is None else {})}, ok=(409, 422))
        if r.status_code == 409:
            raise ValueError(f"내장 Git 에 같은 이름의 저장소가 있음: {name}. 다른 이름을 쓰거나 저장소 등록에서 내장 Git 선택")
        if r.status_code == 422:
            raise ValueError("내장 Git 에서 사용할 수 없는 저장소 이름")
        full = r.json()["full_name"]
        url = f"{gitauth.BUILTIN}/{full}.git"
        try:
            if folder is not None:
                gitops._git(["push", "-q", url, "main:main"], {"GIT_DIR": f"{tmp}/.git"}, cwd=tmp)
            repos.add(actor, "builtin", url, name, "main", jdk, project, users)
        except Exception:                        # 방금 만든 저장소만 정리해 같은 이름으로 다시 시도할 수 있게 함
            try:
                _api("DELETE", f"/repos/{full}", ok=(404,))
            except RuntimeError:
                log.warning("만들다 실패한 저장소를 지우지 못함: %s", full)
            raise
    db.audit(actor, "repo.create", name, folder=folder, files=out.get("files"))
    try:
        sync()
    except (RuntimeError, ValueError) as e:      # 접근 권한은 scheduler 가 다시 맞춤
        log.warning("내장 Git 권한 맞추기 실패: %s", e)
    return out | {"clone": clone_url(url)}


def clone_url(url: str) -> str | None:
    """개발자 PC 에서 쓰는 주소."""
    base = (os.environ.get("TEAMCODE_PUBLIC_URL") or "").rstrip("/")
    return f"{base}/git/{url[len(gitauth.BUILTIN) + 1:]}" if base and url.startswith(gitauth.BUILTIN + "/") else None


# ── 사람의 Git 계정 ────────────────────────────────────
def account(actor: str, user: str, login: str) -> dict:
    """내장 Git 계정을 만들어 팀원과 연결. 이미 있는 계정이면 연결만. 임시 비밀번호는 이때 한 번만 반환."""
    login = login.strip()
    u = db.row("SELECT id, git_login FROM users WHERE name=%s AND kind='human' AND active", user)
    if not u:
        raise LookupError(f"사용 중인 사람 계정이 아님: {user}")
    if not LOGIN.fullmatch(login):
        raise ValueError("Git 계정 이름: 영문으로 시작, 영문·숫자·_- 만 사용, 2~39자")
    if u["git_login"]:
        raise ValueError(f"이미 연결된 Git 계정: {u['git_login']}")
    if used := db.row("SELECT deleted_at FROM users WHERE lower(git_login)=lower(%s)", login):
        if used["deleted_at"]:                  # 이전 사람이 비밀번호를 알고 있으므로 새 사람에게 연결하지 않음
            raise ValueError(f"삭제한 팀원이 쓰던 Git 계정: {login}. 다른 이름 사용")
        raise ValueError(f"다른 팀원이 사용 중인 Git 계정: {login}")
    have = _api("GET", f"/users/{login}", ok=(404,))
    password = None
    if have.status_code == 200:
        if have.json().get("is_admin") or login.lower() == gitauth.builtin_login()[0].lower():
            raise ValueError(f"연결할 수 없는 Git 계정: {login}")
        login = have.json()["login"]
    else:
        password = secrets.token_urlsafe(15)
        r = _api("POST", "/admin/users", {"username": login, "email": f"{login}@teamcode.invalid", "password": password, "must_change_password": True}, ok=(400, 422))
        if r.status_code != 201:
            raise ValueError(f"Git 에서 사용할 수 없는 계정 이름: {login}. 다른 이름 사용")
    db.run("UPDATE users SET git_login=%s WHERE id=%s", login, u["id"])
    db.audit(actor, "git.account", user, login=login, created=bool(password))
    sync()
    return {"user": user, "login": login, "password": password}


def _link_same_names() -> None:
    """명령(teamcode.sh git-user)이나 Git 화면에서 만든 계정은 팀원과 이름이 같으면 연결."""
    want = {r["name"].lower(): r["id"] for r in db.rows("SELECT id, name FROM users WHERE kind='human' AND active AND git_login IS NULL")}
    page = 1
    while want and page <= 40:
        rows = _api("GET", "/admin/users", limit=50, page=page).json()
        for x in rows:
            if (uid := want.get(x["login"].lower())) and not x.get("is_admin"):
                db.run("UPDATE users SET git_login=%s WHERE id=%s AND NOT EXISTS (SELECT 1 FROM users WHERE lower(git_login)=lower(%s))", x["login"], uid, x["login"])
        if len(rows) < 50:
            return
        page += 1


_done: dict[str, frozenset] = {}                 # 마지막으로 맞춘 권한. 바뀐 저장소만 다시 확인


def sync() -> None:
    """이 서버가 만든 저장소의 공동작업자를 TeamCode 의 저장소 권한과 같게 유지. TeamCode 와 연결되지 않은 Git 계정은 그대로 둠."""
    who = gitauth.builtin_login()
    if not gitauth.builtin_on() or not who:
        return
    _link_same_names()
    prefix = f"{gitauth.BUILTIN}/{who[0]}/"
    known = {r["login"] for r in db.rows("SELECT lower(git_login) AS login FROM users WHERE git_login IS NOT NULL")}
    for r in db.rows("""SELECT r.git_url, array(SELECT lower(u.git_login) || ':' || CASE WHEN u.role='auditor' THEN 'read' ELSE 'write' END
                               FROM repo_members m JOIN users u ON u.id=m.user_id WHERE m.repo_id=r.id AND u.active AND u.kind='human' AND u.git_login IS NOT NULL) AS team
                        FROM repos r WHERE NOT r.archived AND starts_with(r.git_url, %s) ORDER BY r.id""", prefix):
        want = frozenset(r["team"])
        if _done.get(r["git_url"]) == want:
            continue
        path = "/repos/" + r["git_url"][len(gitauth.BUILTIN) + 1:].removesuffix(".git") + "/collaborators"
        now = _api("GET", path, ok=(404,), limit=1000)
        if now.status_code == 404:               # Git 화면에서 지운 저장소
            continue
        team = dict(x.split(":") for x in want)
        for login, permission in team.items():
            _api("PUT", f"{path}/{login}", {"permission": permission}, ok=(404, 422))
        for x in now.json():
            if (login := x["login"].lower()) in known and login not in team:
                _api("DELETE", f"{path}/{login}", ok=(404,))
        _done[r["git_url"]] = want
