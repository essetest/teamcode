"""저장소 관리 시험: 실제 HTTPS·SSH Git 서버로 등록·변경·해제, 접속 정보 보관. 실행: scripts/dev.sh test tests/test_repos.py"""
import base64
import datetime
import getpass
import hashlib
import http.server
import ipaddress
import json
import os
import shutil
import socket
import ssl
import subprocess
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

import pytest

if os.environ.get("TEAMCODE_TEST") != "1":
    pytest.skip("TEAMCODE_TEST=1 필요", allow_module_level=True)

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519
from cryptography.x509.oid import NameOID
from fastapi.testclient import TestClient

from teamcode import admin, cli, db, gitauth, index, repos, scheduler, vault
from teamcode.gateway import app

web = TestClient(app, client=("127.0.0.1", 50000))
TOKEN = "tok-p@ss:w/rd%20-1234567890"
R, G = "/api/manage/repos", "/api/manage/git"


def git(*args, cwd=None):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], cwd=cwd, check=True, capture_output=True)


def make_repo(d: Path, text="class A { int one() { return 1; } }", branch="main") -> Path:
    work = d.with_name(d.name + "-work")
    git("init", "-q", "-b", branch, str(work))
    (work / "A.java").write_text(text)
    git("add", "-A", cwd=work)
    git("commit", "-qm", "first", cwd=work)
    git("branch", "dev/next", cwd=work)
    git("clone", "-q", "--bare", str(work), str(d))
    git("config", "http.receivepack", "false", cwd=d)
    return work


def certificate(folder: Path) -> tuple[Path, Path]:
    key, name = ec.generate_private_key(ec.SECP256R1()), x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "teamcode test ca")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(1).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=2)).add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False)
            .add_extension(x509.BasicConstraints(True, None), True).sign(key, hashes.SHA256()))
    c, k = folder / "ca.pem", folder / "ca.key"
    c.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    k.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return c, k


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    """HTTPS Git 서버: /private 는 kim + TOKEN 필요, /public 은 공개. 서버에 도착한 인증 값 기록."""
    d = tmp_path_factory.mktemp("srv")
    work = make_repo(d / "private.git")
    make_repo(d / "public.git")
    git("init", "-q", "--bare", str(d / "empty.git"))
    ca, key = certificate(d)
    seen, state = [], {"token": TOKEN}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do(self):
            u, auth = urlsplit(self.path), self.headers.get("Authorization") or ""
            seen.append(auth)
            if u.path.startswith("/private") and auth != "Basic " + base64.b64encode(f"kim:{state['token']}".encode()).decode():
                self.send_response(401)
                self.send_header("WWW-Authenticate", 'Basic realm="git"')
                self.send_header("Content-Length", "0")
                return self.end_headers()
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if self.headers.get("Content-Encoding") == "gzip":
                import gzip
                body = gzip.decompress(body)
            env = {"PATH": os.environ["PATH"], "GIT_PROJECT_ROOT": str(d), "GIT_HTTP_EXPORT_ALL": "1", "REQUEST_METHOD": self.command, "PATH_INFO": u.path, "QUERY_STRING": u.query,
                   "CONTENT_TYPE": self.headers.get("Content-Type") or "", "CONTENT_LENGTH": str(len(body)), "GIT_PROTOCOL": self.headers.get("Git-Protocol") or ""}
            out = subprocess.run(["git", "http-backend"], input=body, env=env, capture_output=True).stdout
            head, _, data = out.partition(b"\r\n\r\n")
            hs = dict(x.split(": ", 1) for x in head.decode().split("\r\n") if x)
            self.send_response(int(hs.pop("Status", "200").split()[0]))
            for k, v in hs.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        do_GET = do_POST = do

        def log_message(self, *a):
            pass
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(ca, key)
    s.socket = ctx.wrap_socket(s.socket, server_side=True)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield {"dir": d, "work": work, "url": f"https://127.0.0.1:{s.server_port}", "ca": ca.read_text(), "seen": seen, "state": state}
    s.shutdown()


@pytest.fixture(scope="module")
def sshd(tmp_path_factory):
    exe = shutil.which("sshd") or ("/usr/sbin/sshd" if Path("/usr/sbin/sshd").exists() else None)
    if not exe:
        pytest.skip("sshd 없음")
    d = tmp_path_factory.mktemp("ssh")
    make_repo(d / "app.git")
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(d / "host")], check=True)
    with socket.socket() as x:
        x.bind(("127.0.0.1", 0))
        port = x.getsockname()[1]
    (d / "auth").write_text("")
    (d / "conf").write_text(f"Port {port}\nListenAddress 127.0.0.1\nHostKey {d}/host\nPidFile {d}/pid\nAuthorizedKeysFile {d}/auth\nStrictModes no\nUsePAM no\nPasswordAuthentication no\n")
    p = subprocess.Popen([exe, "-D", "-f", str(d / "conf")], stderr=subprocess.DEVNULL)
    for _ in range(50):
        with socket.socket() as x:
            if x.connect_ex(("127.0.0.1", port)) == 0:
                break
        time.sleep(0.1)
    yield {"dir": d, "url": f"ssh://{getpass.getuser()}@127.0.0.1:{port}{d}/app.git", "port": port}
    p.terminate()


@pytest.fixture
def env():
    tag, h = uuid.uuid4().hex[:6], {}
    for name, role in (("adm", "admin"), ("dev", "user"), ("aud", "auditor")):
        db.run("INSERT INTO users(name,role,key_hash) VALUES (%s,%s,%s)", f"{name}-{tag}", role, hashlib.sha256(f"k-{tag}-{name}".encode()).hexdigest())
        h[name] = {"Authorization": f"Bearer k-{tag}-{name}"}
    yield {"tag": tag, "h": h}
    db.run("UPDATE repos SET archived=true, git_account_id=NULL, git_url='/gone', git_aliases='{}' WHERE name LIKE %s", f"%{tag}%")
    db.run("DELETE FROM git_accounts WHERE created_by=%s", f"adm-{tag}")


def call(env, method, path, body=None, who="adm", code=200):
    r = web.request(method, path, headers=env["h"][who], json=body)
    assert r.status_code == code, r.text
    return r.json()


def get(env, name, who="adm"):
    return next(r for r in call(env, "GET", R, who=who)["repos"] if r["name"] == name)


def finish():
    while repos.next_one():
        pass


def test_address():
    p = gitauth.parse
    assert p("https://GitHub.com/a/b.git/").url == "https://github.com/a/b.git" and p("github.com/a/b").origin == "https://github.com"
    assert p("https://kim@git.example.com:443/a/b").url == "https://git.example.com/a/b"
    assert p("git@github.com:a/b.git") == ("ssh", "github.com", 22, "git@github.com:a/b.git", "a/b.git")
    assert p("ssh://git.example.com:2222/a/b.git").url == "ssh://git@git.example.com:2222/a/b.git"
    assert p("ssh://git@github.com/a/b").origin == p("github.com:a/b").origin == "ssh://github.com:22"
    assert p("https://[::1]:8443/a").origin.endswith(":8443")
    for bad in ("", "ext::sh -c id", "-u/a", "file:///etc", "/etc", "../x", "https://a", "https://a/", "https://a/b?x=1", "https://a/b#c", "https://u:pw@a.com/b", "https://a.com/../b", "https://a b/c",
                "ssh://-oProxyCommand=x/a", "ssh://-x@h/a", "git@-h:a", "git@h:-a", "https://a.com:99999/b", "a\nb", "\\\\srv\\x", "fd::3", "https://a.com/b\x00"):
        with pytest.raises(ValueError):
            p(bad)
    assert gitauth.shown("https://u:pw@h/a") == "https://h/a"


def test_https(env, server):
    """인증서·토큰 등록 → 소스 받기와 색인 → 새 커밋 → 토큰 만료와 교체 → 해제와 재사용."""
    url, name = f"{server['url']}/private.git", f"app-{env['tag']}"
    err = call(env, "POST", "/api/manage/check", {"url": url}, code=502)["detail"]
    assert "인증서" in err
    bad = {"auth": "password", "username": "kim", "password": "wrong-token-000", "ca_cert": server["ca"]}
    assert "인증 실패" in call(env, "POST", "/api/manage/check", {"url": url, "auth": bad}, code=502)["detail"]
    auth = {**bad, "password": TOKEN}
    r = call(env, "POST", "/api/manage/check", {"url": url, "auth": auth})
    assert r["branches"] == ["dev/next", "main"] and r["default"] == "main" and r["name"].startswith("private") and not r["registered"]
    assert not db.row("SELECT 1 FROM git_accounts WHERE created_by=%s", f"adm-{env['tag']}")          # 확인만으로는 저장하지 않음
    body = {"url": url, "auth": auth, "name": name, "users": [f"adm-{env['tag']}", f"dev-{env['tag']}"], "project": f"p-{env['tag']}"}
    assert "없는 브랜치" in call(env, "POST", R, {**body, "branch": "nope"}, code=409)["detail"]
    assert "사람 계정" in call(env, "POST", R, {**body, "users": ["nobody"]}, code=409)["detail"]
    call(env, "POST", R, body, code=201)
    x = get(env, name)
    assert (x["sync"], x["ready"], x["branch"], x["project"]) == ("queued", False, "main", f"p-{env['tag']}") and x["users"] == sorted(body["users"])
    assert not next(r for r in call(env, "GET", "/api/repos", who="dev") if r["name"] == name)["ready"]
    assert "이미 등록된" in call(env, "POST", R, {**body, "name": name + "-2"}, code=409)["detail"]
    finish()
    x = get(env, name)
    assert (x["sync"], x["ready"], x["deps"], x["error"]) == ("ready", True, "none", None) and x["sync_at"]
    assert db.row("SELECT 1 FROM chunks c JOIN repos r ON r.id=c.repo_id WHERE r.name=%s AND content LIKE '%%one()%%'", name)
    # 비밀 값은 어디에도 남지 않음
    acc = next(a for a in call(env, "GET", R)["accounts"] if a["id"] == x["account_id"])
    assert acc["username"] == "kim" and acc["key_hint"] == TOKEN[-4:] and acc["has_ca"] and acc["repos"] == [name]
    row = db.row("SELECT * FROM git_accounts WHERE id=%s", acc["id"])
    stored = json.dumps([row, db.rows("SELECT * FROM audit_logs WHERE actor=%s", f"adm-{env['tag']}"), db.rows("SELECT * FROM repos WHERE name=%s", name), call(env, "GET", R)], default=lambda v: v.hex() if isinstance(v, bytes) else str(v))
    assert TOKEN not in stored and "p@ss" not in stored
    config = (gitauth.gitops.mirror_path({"name": name}) / "config").read_text()
    assert "p@ss" not in config and "kim" not in config and not list(Path("/tmp").glob("teamcode-git-*"))
    # 새 커밋은 10분 색인에서 반영
    (server["work"] / "B.java").write_text("class B { int two() { return 2; } }")
    git("add", "-A", cwd=server["work"])
    git("commit", "-qm", "second", cwd=server["work"])
    git("push", "-q", str(server["dir"] / "private.git"), "main", cwd=server["work"])
    full = lambda: db.row("SELECT * FROM repos WHERE name=%s", name)          # noqa: E731
    repos.tick(full())
    assert get(env, name)["commit"] != x["commit"]
    # 토큰 만료: 화면에 원인 표시, 색인된 내용은 계속 사용. 교체하면 해제
    server["state"]["token"] = "tok-new-token-9876"
    repos.tick(full())
    x = get(env, name)
    assert x["sync"] == "failed" and "인증 실패" in x["error"] and x["ready"]
    call(env, "POST", f"{G}/{acc['id']}", {"password": "tok-new-token-9876"})
    repos.tick(full())
    assert get(env, name)["sync"] == "ready" and get(env, name)["error"] is None
    server["state"]["token"] = TOKEN
    call(env, "POST", f"{G}/{acc['id']}", {"password": TOKEN})
    # 브랜치 변경
    call(env, "POST", f"{R}/{name}", {"branch": "dev/next", "jdk": 17, "project": "", "users": [f"adm-{env['tag']}"]})
    x = get(env, name)
    assert (x["branch"], x["jdk"], x["project"], x["users"], x["sync"]) == ("dev/next", 17, None, [f"adm-{env['tag']}"], "queued")
    finish()
    assert not call(env, "GET", R, who="dev")["repos"]
    # 노하우가 있으면 해제만, 다시 사용 가능
    call(env, "DELETE", f"{G}/{acc['id']}", code=409)
    index.add_memory(full()["id"], "t", "c")
    assert call(env, "DELETE", f"{R}/{name}")["kept"]
    assert get(env, name)["archived"] and name not in [r["name"] for r in call(env, "GET", "/api/repos")]
    call(env, "POST", "/api/tasks", {"repo": name, "instruction": "고쳐 주세요"}, code=404)
    assert "등록 해제한" in call(env, "POST", R, body, code=409)["detail"]
    call(env, "POST", f"{R}/{name}/restore", {})
    finish()
    assert get(env, name)["sync"] == "ready" and get(env, name)["memories"] == 1


def test_token_stays_on_its_server(env, server):
    """저장한 토큰은 등록한 서버로만 전송."""
    a = gitauth.parse(f"{server['url']}/private.git")
    acc = gitauth.save(f"adm-{env['tag']}", gitauth.draft(a, "password", "kim", TOKEN, ca_cert=server["ca"]), f"acc-{env['tag']}")
    other = server["url"].replace("127.0.0.1", "localhost") + "/private.git"
    assert "서버가 다름" in call(env, "POST", "/api/manage/check", {"url": other, "account_id": acc["id"]}, code=409)["detail"]
    with pytest.raises(RuntimeError, match="서버가 다름"), gitauth.session(other, acc):
        pass
    # 공개 저장소에는 토큰이 필요 없으므로 보내지 않음
    server["seen"].clear()
    r = call(env, "POST", "/api/manage/check", {"url": f"{server['url']}/public.git", "auth": {"auth": "none", "ca_cert": server["ca"]}})
    assert r["default"] == "main" and not any(server["seen"])
    assert call(env, "POST", "/api/manage/check", {"url": f"{server['url']}/empty.git", "auth": {"auth": "none", "ca_cert": server["ca"]}})["branches"] == []
    assert "커밋이 없는" in call(env, "POST", R, {"url": f"{server['url']}/empty.git", "auth": {"auth": "none", "ca_cert": server["ca"]}}, code=409)["detail"]
    assert "찾을 수 없음" in call(env, "POST", "/api/manage/check", {"url": f"{server['url']}/no.git", "auth": {"auth": "none", "ca_cert": server["ca"]}}, code=502)["detail"]
    # 다른 서버에서 만든 암호문이면 다시 입력 안내
    db.run("UPDATE git_accounts SET secret=%s WHERE id=%s", vault.seal("{}", "git:other"), acc["id"])
    assert "다시 입력" in call(env, "POST", "/api/manage/check", {"url": a.url, "account_id": acc["id"]}, code=502)["detail"]
    call(env, "DELETE", f"{G}/{acc['id']}")


def test_ssh(env, sshd):
    """키 생성 → 공개키 등록 → 서버 키 확인 → 등록. 서버 키가 바뀌면 접속 중단."""
    name = f"ssh-{env['tag']}"
    assert "SSH 키 필요" in call(env, "POST", "/api/manage/check", {"url": sshd["url"]}, code=409)["detail"]
    k = call(env, "POST", f"{G}/keys", {"url": sshd["url"], "name": f"key-{env['tag']}"}, code=201)
    assert k["public_key"].startswith("ssh-ed25519 ") and set(k) == {"id", "name", "public_key"}
    body = {"url": sshd["url"], "account_id": k["id"]}
    r = call(env, "POST", "/api/manage/check", body)
    want = subprocess.run(["ssh-keygen", "-lf", str(sshd["dir"] / "host.pub")], capture_output=True, text=True).stdout.split()[1]
    assert r["host_key"]["fingerprints"] == [f"ED25519 {want}"] and "branches" not in r
    assert "서버 키 확인" in call(env, "POST", R, {**body, "name": name}, code=409)["detail"]
    call(env, "POST", "/api/manage/check", {**body, "trust": r["host_key"]["known_hosts"].replace("127.0.0.1", "10.0.0.1")}, code=409)
    assert "SSH 인증 실패" in call(env, "POST", "/api/manage/check", {**body, "trust": r["host_key"]["known_hosts"]}, code=502)["detail"]
    (sshd["dir"] / "auth").write_text(k["public_key"] + "\n")
    assert call(env, "POST", "/api/manage/check", body)["default"] == "main"
    call(env, "POST", R, {**body, "name": name, "users": [f"adm-{env['tag']}"]}, code=201)
    finish()
    x = get(env, name)
    assert (x["sync"], x["error"]) == ("ready", None)
    other = ed25519.Ed25519PrivateKey.generate().public_key().public_bytes(serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH).decode()
    call(env, "POST", f"{G}/{k['id']}", {"known_hosts": f"[127.0.0.1]:{sshd['port']} {other}"})
    repos.tick(db.row("SELECT * FROM repos WHERE name=%s", name))
    assert "키가 등록한 것과 다름" in get(env, name)["error"]
    h = call(env, "GET", f"{G}/{k['id']}/host-key")
    call(env, "POST", f"{G}/{k['id']}", {"known_hosts": h["known_hosts"]})
    call(env, "POST", f"{R}/{name}/sync", {})
    finish()
    assert get(env, name)["sync"] == "ready"
    # 기록이 없는 저장소는 완전히 삭제하고 사본도 제거
    assert call(env, "DELETE", f"{R}/{name}")["kept"] is False
    assert not db.row("SELECT 1 FROM repos WHERE name=%s", name) and not gitauth.gitops.mirror_path({"name": name}).exists()


def test_private_key(env, sshd, tmp_path):
    """가지고 있는 키: 암호가 있는 OpenSSH 키, PEM 키. 잘못된 입력은 이유 안내."""
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "pass phrase", "-f", str(tmp_path / "k")], check=True)
    text, a = (tmp_path / "k").read_text(), gitauth.parse(sshd["url"])
    (sshd["dir"] / "auth").write_text((tmp_path / "k.pub").read_text())
    trust = gitauth.scan(a)["known_hosts"]
    auth = {"auth": "ssh", "private_key": text.replace("\n", "\r\n"), "passphrase": "pass phrase"}
    r = call(env, "POST", "/api/manage/check", {"url": sshd["url"], "auth": auth, "trust": trust})
    assert r["default"] == "main"
    for bad, why in (({"passphrase": ""}, "암호"), ({"passphrase": "x"}, "읽을 수 없음"), ({"private_key": (tmp_path / "k.pub").read_text()}, "읽을 수 없음"), ({"private_key": ""}, "개인키 필요")):
        assert why in call(env, "POST", "/api/manage/check", {"url": sshd["url"], "auth": {**auth, **bad}}, code=409)["detail"]
    pem = ec.generate_private_key(ec.SECP256R1()).private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()).decode()
    assert gitauth.draft(a, "ssh", private_key=pem)["public_key"].startswith("ecdsa-sha2-nistp256 ")
    for bad in ({"auth": "password", "password": "x"}, {"auth": "none"}):
        call(env, "POST", "/api/manage/check", {"url": sshd["url"], "auth": bad}, code=409)
    for bad in ({"auth": "password", "password": "a\nb"}, {"auth": "none", "proxy": "ftp://x"}, {"auth": "none", "ca_cert": "hello"}, {"auth": "none", "ca_cert": pem}, {"auth": "ssh", "private_key": text}):
        call(env, "POST", "/api/manage/check", {"url": "https://git.example.com/a/b", "auth": bad}, code=409)


def test_proxy(env, server):
    """프록시 계정은 화면에 표시하지 않고 실제 요청에 사용."""
    got = []
    s = socket.create_server(("127.0.0.1", 0))

    def serve():
        c, _ = s.accept()
        got.append(c.recv(4000).decode())
        c.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
        c.close()
    threading.Thread(target=serve, daemon=True).start()
    auth = {"auth": "none", "proxy": f"http://pu:secretpw@127.0.0.1:{s.getsockname()[1]}"}
    err = call(env, "POST", "/api/manage/check", {"url": "https://git.example.com/a/b.git", "auth": auth}, code=502)["detail"]
    assert "프록시" in err and "secretpw" not in err and got[0].startswith("CONNECT git.example.com:443")
    assert gitauth.draft(gitauth.parse("https://git.example.com/a"), **auth)["proxy"] == f"http://127.0.0.1:{s.getsockname()[1]}"


def test_local(env, tmp_path, monkeypatch):
    """서버의 폴더: 지정한 폴더 안의 Git 저장소만. 개발자 PC 의 원래 주소도 같은 저장소로 인식."""
    monkeypatch.setenv("TEAMCODE_LOCAL_GIT", str(tmp_path / "in"))
    monkeypatch.setenv("TEAMCODE_LOCAL_GIT_HOST", "/home/kim/projects")
    (tmp_path / "in/team").mkdir(parents=True)
    work = make_repo(tmp_path / "in/team/bare.git")
    remote = f"https://git.example.com/{env['tag']}/app.git"
    git("remote", "add", "origin", remote, cwd=work)
    make_repo(tmp_path / "out.git")
    (tmp_path / "in/link").symlink_to(tmp_path / "out.git")
    (tmp_path / "in/plain").mkdir()
    assert [x["url"] for x in call(env, "GET", "/api/manage/found?source=local")] == ["team/bare.git", "team/bare.git-work"]
    for bad in ("../out.git", "link", "plain", "/etc", "team/../../out.git"):
        call(env, "POST", "/api/manage/check", {"source": "local", "url": bad}, code=409)
    call(env, "POST", "/api/manage/check", {"url": str(tmp_path / "out.git")}, code=409)          # 원격 주소 칸으로는 폴더 접근 불가
    name = f"local-{env['tag']}"
    call(env, "POST", R, {"source": "local", "url": "team/bare.git-work", "name": name, "users": [f"adm-{env['tag']}"]}, code=201)
    finish()
    x = get(env, name)
    assert (x["sync"], x["source"], x["url"]) == ("ready", "local", "/home/kim/projects/team/bare.git-work")
    for r in (remote, "/home/kim/projects/team/bare.git-work"):
        assert call(env, "POST", "/api/workspace/resolve", {"folder_key": "0" * 16, "label": "x", "remotes": [r]})["repo"] == name
    call(env, "POST", f"{R}/{name}", {"url": "https://git.example.com/a/b"}, code=409)
    call(env, "POST", f"{R}/{name}", {"url": x["url"], "branch": "main", "jdk": 21})                    # 표시용 주소를 그대로 보내면 변경 없음


def test_roles(env, server):
    """등록·변경은 관리자만. 그 외에는 주소와 접속 정보 미표시."""
    s = call(env, "GET", R, who="dev")
    assert not s["can_edit"] and "accounts" not in s and all("url" not in r for r in s["repos"])
    assert not call(env, "GET", R, who="aud")["can_edit"]
    for who in ("dev", "aud"):
        for m, p, b in (("POST", R, {"url": "https://a.b/c"}), ("POST", "/api/manage/check", {"url": "https://a.b/c"}), ("POST", f"{R}/x", {}), ("POST", f"{R}/x/sync", {}), ("DELETE", f"{R}/x", None),
                        ("GET", "/api/manage/found?source=local", None), ("POST", f"{G}/keys", {"url": "git@a.b:c"}), ("POST", f"{G}/1", {}), ("GET", f"{G}/1/host-key", None), ("DELETE", f"{G}/1", None)):
            call(env, m, p, b, who=who, code=403)
    call(env, "DELETE", f"{R}/none-{env['tag']}", code=404)


def test_busy_repo(env, tmp_path):
    """진행 중인 작업이 있으면 해제하지 않음. 준비 중 중단된 저장소는 다시 시작하면 처음부터 재시도."""
    d = tmp_path / "a.git"
    make_repo(d)
    name = f"busy-{env['tag']}"
    rid = db.row("INSERT INTO repos(name,git_url,sync) VALUES (%s,%s,'running') RETURNING id", name, str(d))["id"]
    call(env, "DELETE", f"{R}/{name}", code=409)
    repos.recover()
    finish()
    assert get(env, name)["sync"] == "ready"
    db.run("INSERT INTO tasks(id,user_id,repo_id,kind,source,instruction,status) SELECT %s,id,%s,'fix','agent','x','queued' FROM users WHERE name=%s", f"T-{env['tag']}", rid, f"adm-{env['tag']}")
    assert "진행 중인 작업" in call(env, "DELETE", f"{R}/{name}", code=409)["detail"]
    db.run("UPDATE tasks SET status='failed' WHERE id=%s", f"T-{env['tag']}")
    assert scheduler.repos is repos


def test_menu(env, server, monkeypatch, capsys):
    """설치 때 쓰는 터미널 메뉴: 토큰은 출력하지 않음."""
    a = gitauth.parse(f"{server['url']}/private.git")
    gitauth.save(f"adm-{env['tag']}", gitauth.draft(a, "password", "kim", TOKEN, ca_cert=server["ca"]), f"menu-{env['tag']}")
    monkeypatch.setattr(gitauth, "service_of", lambda o: "other")
    left = iter(["1", a.url, "1", "", f"menu-{env['tag']}", ""])
    monkeypatch.setattr("builtins.input", lambda p="": (print(p), next(left))[1])
    monkeypatch.setattr(cli, "secret", lambda *a, **k: TOKEN)
    db.run("UPDATE repos SET git_url='/gone', git_aliases='{}' WHERE git_url=%s", a.url)
    import argparse
    admin.repo_menu(argparse.Namespace(user=f"dev-{env['tag']}", start=None))
    out = capsys.readouterr().out
    assert "등록 완료" in out and TOKEN not in out and next(left, None) is None
    finish()
    assert get(env, f"menu-{env['tag']}", who="dev")["ready"]
