"""내장 Git 에 저장소 만들기 시험: 새 저장소, 소스 폴더 올리기, 사람의 Git 계정과 권한. Gitea 대신 같은 API 를 흉내 낸 서버와 실제 git 사용. 실행: scripts/dev.sh test tests/test_forge.py"""
import base64
import gzip
import hashlib
import http.server
import json
import os
import re
import subprocess
import threading
import uuid
from urllib.parse import parse_qs, urlsplit

import pytest

if os.environ.get("TEAMCODE_TEST") != "1":
    pytest.skip("TEAMCODE_TEST=1 필요", allow_module_level=True)

from fastapi.testclient import TestClient

from teamcode import admin, db, forge, gitauth, gitops, repos
from teamcode.gateway import app

web = TestClient(app, client=("127.0.0.1", 50000))
NEW, WHO = "/api/manage/new", "/api/manage/git-account"
BASIC = "Basic " + base64.b64encode(b"teamcode:pw12").decode()


@pytest.fixture
def forge_env(tmp_path, monkeypatch):
    tag, h, d = uuid.uuid4().hex[:6], {}, tmp_path / "git"
    g = {"users": {"teamcode": {"login": "teamcode", "is_admin": True}, f"Dev-{tag}": {"login": f"Dev-{tag}", "is_admin": False}}, "team": {}, "calls": [], "fail_push": False}

    class Handler(http.server.BaseHTTPRequestHandler):
        def reply(self, code, body=None, headers=None):
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do(self):
            u, body = urlsplit(self.path), self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if self.headers.get("Authorization") != BASIC:
                return self.reply(401, {}, {"WWW-Authenticate": 'Basic realm="git"'})
            if u.path.startswith("/api/v1"):
                return self.reply(*api(self.command, u.path[7:], json.loads(body) if body else {}, parse_qs(u.query)))
            if g["fail_push"] and "receive-pack" in self.path:
                return self.reply(500, {})
            if self.headers.get("Content-Encoding") == "gzip":
                body = gzip.decompress(body)
            env = {"PATH": os.environ["PATH"], "GIT_PROJECT_ROOT": str(d), "GIT_HTTP_EXPORT_ALL": "1", "REMOTE_USER": "teamcode", "REQUEST_METHOD": self.command, "PATH_INFO": u.path, "QUERY_STRING": u.query,
                   "CONTENT_TYPE": self.headers.get("Content-Type") or "", "CONTENT_LENGTH": str(len(body)), "GIT_PROTOCOL": self.headers.get("Git-Protocol") or ""}
            head, _, data = subprocess.run(["git", "http-backend"], input=body, env=env, capture_output=True).stdout.partition(b"\r\n\r\n")
            hs = dict(x.split(": ", 1) for x in head.decode().split("\r\n") if x)
            self.reply(int(hs.pop("Status", "200").split()[0]), data, hs)
        do_GET = do_POST = do_PUT = do_DELETE = do

        def log_message(self, *a):
            pass

    def api(method, path, b, q):
        g["calls"].append((method, path))
        if path == "/user/repos":
            p = d / f"teamcode/{b['name']}.git"
            if p.exists():
                return 409, {}
            assert b["private"] is True
            subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(p)], check=True)
            if b["auto_init"]:
                tree = subprocess.run(["git", "mktree"], cwd=p, input=b"", capture_output=True).stdout.decode().strip()
                c = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit-tree", tree, "-m", "init"], cwd=p, capture_output=True).stdout.decode().strip()
                subprocess.run(["git", "update-ref", "refs/heads/main", c], cwd=p, check=True)
            g["team"][b["name"]] = {}
            return 201, {"full_name": f"teamcode/{b['name']}"}
        if path == "/admin/users":
            if method == "GET":
                return 200, list(g["users"].values()) if q["page"] == ["1"] else []
            if b["username"] == "admin":
                return 422, {}
            assert b["must_change_password"] is True
            g["users"][b["username"]] = {"login": b["username"], "is_admin": False, "pw": b["password"]}
            return 201, {}
        if m := re.fullmatch(r"/users/(.+)", path):
            x = next((v for k, v in g["users"].items() if k.lower() == m[1].lower()), None)
            return (200, x) if x else (404, {})
        if m := re.fullmatch(r"/repos/teamcode/([^/]+)(?:/collaborators(?:/(.+))?)?", path):
            if m[1] not in g["team"]:
                return 404, {}
            if "/collaborators" not in path:
                subprocess.run(["rm", "-rf", str(d / f"teamcode/{m[1]}.git")], check=True)
                del g["team"][m[1]]
            elif method == "GET":
                return 200, [{"login": x} for x in g["team"][m[1]]]
            elif method == "PUT":
                g["team"][m[1]][m[2]] = b["permission"]
            else:
                g["team"][m[1]].pop(m[2], None)
            return 204, {}
        return 404, {}

    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    cred = tmp_path / "cred"
    cred.write_text(f"http://teamcode:pw12@git:3000\nhttp://teamcode:pw12@127.0.0.1:{s.server_port}\n")
    monkeypatch.setattr(gitauth, "BUILTIN", f"http://127.0.0.1:{s.server_port}")
    monkeypatch.setenv("TEAMCODE_GIT_CREDENTIALS", str(cred))
    monkeypatch.setenv("TEAMCODE_PROFILES", "git")
    monkeypatch.setenv("TEAMCODE_PUBLIC_URL", "https://dev.example.com")
    monkeypatch.setenv("TEAMCODE_LOCAL_GIT", str(tmp_path / "in"))
    monkeypatch.setenv("TEAMCODE_LOCAL_GIT_HOST", "/home/kim/projects")
    monkeypatch.setattr(forge, "_done", {})
    (tmp_path / "in").mkdir()
    for name, role in (("adm", "admin"), ("dev", "user"), ("aud", "auditor")):
        db.run("INSERT INTO users(name,role,key_hash) VALUES (%s,%s,%s)", f"{name}-{tag}", role, hashlib.sha256(f"k-{tag}-{name}".encode()).hexdigest())
        h[name] = {"Authorization": f"Bearer k-{tag}-{name}"}
    yield {"tag": tag, "h": h, "g": g, "in": tmp_path / "in", "dir": d}
    s.shutdown()
    db.run("UPDATE repos SET archived=true, git_url='/gone', git_aliases='{}' WHERE name LIKE %s", f"%{tag}%")
    db.run("UPDATE users SET active=false, git_login=NULL WHERE name LIKE %s", f"%-{tag}")


def call(e, method, path, body=None, who="adm", code=200):
    r = web.request(method, path, headers=e["h"][who], json=body)
    assert r.status_code == code, r.text
    return r.json()


def test_new(forge_env):
    """이름만으로 만들고 바로 등록. 색인까지 진행되고 clone 주소 제공."""
    e, name = forge_env, f"app-{forge_env['tag']}"
    r = call(e, "POST", NEW, {"name": name, "users": [f"dev-{e['tag']}"]}, code=201)
    assert r["name"] == name and r["clone"] == f"https://dev.example.com/git/teamcode/{name}.git"
    while repos.next_one():
        pass
    x = next(x for x in call(e, "GET", "/api/manage/repos", who="dev")["repos"] if x["name"] == name)
    assert x["ready"] and x["source"] == "builtin" and x["clone"] == r["clone"] and x["branch"] == "main"
    assert e["g"]["team"][name] == {f"dev-{e['tag']}": "write"}                    # 이름이 같은 Git 계정은 자동으로 연결
    call(e, "POST", NEW, {"name": name}, code=409)
    for bad in ("", "a/b", ".x", "x.git", "x.wiki", "-", "가나"):
        assert web.post(NEW, headers=e["h"]["adm"], json={"name": bad}).status_code in (409, 422), bad
    for who in ("dev", "aud"):
        call(e, "POST", NEW, {"name": name + "2"}, who=who, code=403)
        call(e, "POST", WHO, {"user": f"dev-{e['tag']}", "login": "x1"}, who=who, code=403)
        call(e, "GET", "/api/manage/found?source=folder", who=who, code=403)


def test_folder(forge_env):
    """소스만 있는 폴더: 원본은 그대로, 비밀 파일과 .gitignore 항목 제외."""
    e, name, src = forge_env, f"src-{forge_env['tag']}", forge_env["in"] / "team/shop"
    (src / "src").mkdir(parents=True)
    (src / "node_modules/x").mkdir(parents=True)
    for f, t in {"src/A.java": "class A {}", "한글 파일.txt": "가", ".env": "PW=1", ".env.example": "PW=", "id_rsa": "k", "server.key": "k", "node_modules/x/i.js": "1", "out.log": "1", ".gitignore": "*.log\n"}.items():
        (src / f).write_text(t)
    before = sorted(str(p.relative_to(src)) for p in src.rglob("*"))
    assert [x["url"] for x in call(e, "GET", "/api/manage/found?source=folder")] == ["team", "team/shop"]
    r = call(e, "POST", NEW, {"name": name, "folder": "team/shop"}, code=201)
    files = gitops._git(["ls-tree", "-r", "-z", "--name-only", "main"], cwd=str(e["dir"] / f"teamcode/{name}.git")).split("\0")[:-1]
    assert sorted(files) == sorted([".env.example", ".gitignore", "src/A.java", "한글 파일.txt"]) and r["files"] == 4
    assert set(r["skipped"]) == {".env", "id_rsa", "server.key", "node_modules/", "out.log"} and r["skipped_count"] == 5
    assert sorted(str(p.relative_to(src)) for p in src.rglob("*")) == before


def test_folder_refused(forge_env, monkeypatch, tmp_path):
    e, root, n = forge_env, forge_env["in"], f"no-{forge_env['tag']}"
    (tmp_path / "secret").mkdir()
    (tmp_path / "secret/a").write_text("1")
    (root / "link").symlink_to(tmp_path / "secret")
    (root / "empty").mkdir()
    (root / "outer/inner").mkdir(parents=True)
    (root / "outer/a.txt").write_text("1")
    (root / "outer/inner/b.txt").write_text("1")
    subprocess.run(["git", "init", "-q", str(root / "outer/inner")], check=True)
    (root / "big").mkdir()
    (root / "big/a.bin").write_bytes(b"0" * 2000)
    ask = lambda f: call(e, "POST", NEW, {"name": n, "folder": f}, code=409)["detail"]
    for f in ("../secret", "link", "nothing", "/etc"):
        assert "밖의 경로" in ask(f)
    assert "올릴 파일이 없는" in ask("empty") and "다른 Git 저장소" in ask("outer") and "이미 Git 저장소" in ask("outer/inner")
    monkeypatch.setattr(forge, "MAX_FILE", 1000)
    assert "a.bin" in ask("big")
    monkeypatch.setattr(forge, "MAX_FILE", 1 << 20)
    e["g"]["fail_push"] = True                                              # 올리다 실패하면 만들던 저장소를 정리
    call(e, "POST", NEW, {"name": n, "folder": "big"}, code=502)
    assert n not in e["g"]["team"] and not db.row("SELECT 1 FROM repos WHERE name=%s", n)
    e["g"]["fail_push"] = False
    call(e, "POST", NEW, {"name": n, "folder": "big"}, code=201)


def test_accounts(forge_env, capsys):
    """계정 생성·연결, 저장소 권한과 같은 Git 권한. TeamCode 와 관계없는 계정은 그대로."""
    e, tag, g = forge_env, forge_env["tag"], forge_env["g"]
    adm, dev, aud, login = f"adm-{tag}", f"dev-{tag}", f"aud-{tag}", f"kim{tag}"
    r = call(e, "POST", WHO, {"user": adm, "login": login}, code=201)
    assert r["login"] == login and g["users"][login]["pw"] == r["password"] and len(r["password"]) >= 16
    assert call(e, "GET", "/api/manage/repos")["logins"][adm] == login
    for user, name, code in ((adm, "other1", 409), (aud, login.upper(), 409), (aud, "teamcode", 409), (aud, "admin", 409), (aud, "../x", 409), ("none", "abc", 404)):
        call(e, "POST", WHO, {"user": user, "login": name}, code=code)
    admin.git_link(type("A", (), {"user": aud, "login": f"lee{tag}"}))
    assert "임시 비밀번호" in capsys.readouterr().out
    name = f"acc-{tag}"
    call(e, "POST", NEW, {"name": name, "users": [adm, dev, aud]}, code=201)
    assert g["team"][name] == {login: "write", dev: "write", f"lee{tag}": "read"}
    g["team"][name]["outsider"] = "write"
    call(e, "POST", f"/api/manage/repos/{name}", {"users": [adm]})
    forge.sync()
    assert g["team"][name] == {login: "write", "outsider": "write"}
    n = len(g["calls"])
    forge.sync()                                                           # 바뀐 것이 없으면 저장소를 다시 확인하지 않음
    assert not [c for c in g["calls"][n:] if "collaborators" in c[1]]
    call(e, "POST", f"/api/manage/repos/{name}", {"users": [adm, dev]})
    uid = db.row("SELECT id FROM users WHERE name=%s", dev)["id"]
    call(e, "POST", f"/api/people/{uid}", {"action": "delete", "with_ai": True})                      # 삭제한 사람의 Git 권한도 제거
    forge.sync()
    assert g["team"][name] == {login: "write", "outsider": "write"}
    call(e, "POST", "/api/people", {"name": dev}, code=201)                 # 같은 이름의 새 사람에게 이전 계정이 연결되지 않음
    forge.sync()
    assert dev not in call(e, "GET", "/api/manage/repos")["logins"]
    assert "삭제한 팀원" in call(e, "POST", WHO, {"user": dev, "login": dev}, code=409)["detail"]
    assert not any(r["password"] in str(x) for x in db.rows("SELECT * FROM audit_logs ORDER BY id DESC LIMIT 50"))


def test_absent(forge_env, monkeypatch):
    monkeypatch.setenv("TEAMCODE_PROFILES", "")
    assert "teamcode.sh git builtin" in call(forge_env, "POST", NEW, {"name": f"z-{forge_env['tag']}"}, code=409)["detail"]
    forge.sync()
    assert not forge_env["g"]["calls"]


def test_menu(forge_env, monkeypatch, capsys):
    """서버의 저장소 메뉴에서 새 저장소와 소스 폴더."""
    e, tag = forge_env, forge_env["tag"]
    (e["in"] / f"My App {tag}").mkdir()
    (e["in"] / f"My App {tag}/a.py").write_text("1")
    a = type("A", (), {"user": f"adm-{tag}", "start": "new"})
    for start, answers, want in (("new", ["bad/name", f"m1-{tag}", ""], f"m1-{tag}"), ("folder", ["1", "", ""], f"My-App-{tag}")):
        a.start, left = start, iter(answers)
        monkeypatch.setattr("builtins.input", lambda p="": next(left))
        admin.repo_menu(a)
        out = capsys.readouterr().out
        assert db.row("SELECT 1 FROM repos WHERE name=%s", want), out
        assert f"git clone https://dev.example.com/git/teamcode/{want}.git" in out
