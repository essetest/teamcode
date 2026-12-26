"""Git 접속: 주소 확인, 접속 정보(토큰·비밀번호·SSH 키·인증서·프록시) 보관과 전달, 접속 시험.

- 비밀 정보는 암호화해 DB 에 보관하고 화면·기록·명령 옵션에 표시하지 않음. Git 을 실행하는 동안만 본인만 읽는 임시 파일로 전달
- 접속 정보마다 서버 주소(origin)를 고정. 저장소 주소가 다른 서버면 전달하지 않음
- SSH 는 관리자가 확인한 서버 키와 다르면 접속하지 않음. HTTPS 인증서 확인을 끄는 기능은 없음. 사내 인증서는 등록해서 사용
"""
import base64
import contextlib
import glob
import hashlib
import json
import os
import pwd
import re
import shlex
import subprocess
import tempfile
from pathlib import Path
from typing import NamedTuple
from urllib.parse import quote, unquote, urlsplit

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization as ser
from cryptography.hazmat.primitives.asymmetric import ed25519
from cryptography.x509 import load_pem_x509_certificates

from . import db, gitops
from .mask import mask
from .vault import seal, unseal

BUILTIN = "http://git:3000"                      # 내장 Git 서버의 컨테이너 주소
# 등록 화면의 선택 항목. user: 사용자 이름을 비웠을 때 쓰는 값
SERVICES = [
    {"id": "github", "title": "GitHub", "url": "https://github.com/", "user": "x-access-token", "note": "토큰 발급: GitHub → Settings → Developer settings → Personal access tokens → Fine-grained tokens. Repository access 에서 대상 저장소 선택, Permissions 에서 Contents 를 Read-only 로 지정"},
    {"id": "gitlab", "title": "GitLab", "url": "https://gitlab.com/", "user": "oauth2", "note": "토큰 발급: GitLab → Access tokens. read_repository 권한 필요. 사내 GitLab 은 주소를 사내 서버로 변경"},
    {"id": "bitbucket", "title": "Bitbucket", "url": "https://bitbucket.org/", "user": "x-token-auth", "note": "저장소 Access token 은 사용자 이름을 비워 둠. 계정의 API token 은 사용자 이름에 x-bitbucket-api-token-auth 입력"},
    {"id": "gitea", "title": "Gitea · Forgejo", "url": "https://", "user": "git", "note": "토큰 발급: Gitea → 설정 → 애플리케이션. 저장소 읽기 권한 필요"},
    {"id": "azure", "title": "Azure DevOps", "url": "https://dev.azure.com/", "user": "git", "note": "토큰 발급: Azure DevOps → User settings → Personal access tokens. Code 읽기 권한 필요"},
    {"id": "other", "title": "그 밖의 Git 서버", "url": "", "user": "git", "note": "https, http, ssh 주소 모두 가능. 예: https://git.example.com/team/app.git, git@git.example.com:team/app.git"},
]
_HOST = r"[A-Za-z0-9_](?:[A-Za-z0-9._-]{0,250}[A-Za-z0-9_])?|\[[0-9A-Fa-f:.]{2,45}\]"
_USER = r"[A-Za-z0-9_][A-Za-z0-9._-]{0,99}"
_PORT = {"https": 443, "http": 80, "ssh": 22, "git": 9418}
ACCOUNT = re.compile(r"[^\W_][\w.-]{0,59}")
_KNOWN = re.compile(r"\S{1,300} (?:ssh-ed25519|ecdsa-sha2-nistp(?:256|384|521)|ssh-rsa) [A-Za-z0-9+/=]{40,2000}")
_CA_FILES = ("/etc/ssl/certs/ca-certificates.crt", "/etc/ssl/cert.pem")


class Address(NamedTuple):
    scheme: str         # https, http, ssh, git
    host: str
    port: int
    url: str            # Git 에 전달할 주소. 비밀번호 없음
    path: str

    @property
    def origin(self) -> str:
        return f"{self.scheme}://{self.host}" + ("" if self.port == _PORT[self.scheme] and self.scheme != "ssh" else f":{self.port}")


# ── 주소 ───────────────────────────────────────────────
def parse(text: str) -> Address:
    """원격 저장소 주소 확인. 명령을 실행하는 주소 형식(ext:: 등)과 이 서버의 임의 경로는 거부."""
    u = text.strip()
    if not u or len(u) > 1000 or re.search(r"[\s\x00-\x1f\x7f\\]", u) or u.startswith("-") or "::" in u.split("[")[0]:
        raise ValueError("Git 주소 형식 오류. 예: https://github.com/<소유자>/<저장소>.git")
    if m := re.fullmatch(rf"(?:({_USER})@)?({_HOST}):(?!//)(.+)", u):        # git@host:path 형식. 경로가 홈 폴더 기준이므로 그대로 유지
        host = m[2].lower()
        if m[3][0] == "-":
            raise ValueError("Git 주소 형식 오류. 예: https://github.com/<소유자>/<저장소>.git")
        return Address("ssh", host, 22, f"{m[1] or 'git'}@{host}:{m[3]}", m[3])
    if "://" not in u and re.match(rf"(?:{_HOST})/.", u) and "." in u.split("/")[0]:                # github.com/a/b 처럼 앞부분을 생략한 경우
        u = "https://" + u
    m = re.fullmatch(rf"(https?|ssh|git)://(?:([^@/]*)@)?({_HOST})(?::(\d{{1,5}}))?(/[^?#]+)", u)
    if not m:
        raise ValueError("Git 주소 형식 오류. 예: https://github.com/<소유자>/<저장소>.git")
    scheme, user, host, port, path = m[1], m[2] or "", m[3].lower(), int(m[4] or _PORT[m[1]]), m[5].rstrip("/")
    if ":" in user:
        raise ValueError("주소에 비밀번호나 토큰을 넣지 않음. 인증 항목에 입력")
    if not path or not 0 < port < 65536 or ".." in path.split("/"):
        raise ValueError("Git 주소 형식 오류. 예: https://github.com/<소유자>/<저장소>.git")
    if host in ("localhost", "127.0.0.1", "[::1]") and Path("/.dockerenv").exists():
        host = "host.docker.internal"            # 컨테이너 안의 localhost 는 컨테이너 자신. 서버를 설치한 장비를 가리키도록 변경
    if user and scheme == "ssh" and not re.fullmatch(_USER, user):
        raise ValueError("SSH 사용자 이름 형식 오류")
    where = host if port == _PORT[scheme] else f"{host}:{port}"
    return Address(scheme, host, port, f"{scheme}://{(user or 'git') + '@' if scheme == 'ssh' else ''}{where}{path}", path)


def shown(url: str) -> str:
    """화면에 표시할 주소. 이전 판에서 주소에 넣은 비밀번호 제거."""
    return re.sub(r"(://)[^/@]*:[^/@]*@", r"\1", url)


def service_of(origin: str) -> str:
    host = urlsplit(origin).hostname or ""
    return next((s["id"] for s in SERVICES if s["url"] and urlsplit(s["url"]).hostname and host.endswith(urlsplit(s["url"]).hostname)), "other")


# ── 입력값 확인 ────────────────────────────────────────
def _proxy(text: str) -> str:
    text = text.strip()
    if text and not re.fullmatch(rf"https?://(?:[^@/\s]+@)?(?:{_HOST})(?::\d{{1,5}})?/?", text):
        raise ValueError("프록시 주소 형식 오류. 예: http://proxy.example.com:8080")
    return text.rstrip("/")


def _certs(text: str) -> str:
    text = text.strip()
    if not text:
        return ""
    if "PRIVATE KEY" in text:
        raise ValueError("인증서 칸에 개인키가 들어 있음. 인증서(BEGIN CERTIFICATE)만 입력")
    try:
        found = load_pem_x509_certificates(text.encode())
    except ValueError as e:
        raise ValueError("인증서 형식 오류. -----BEGIN CERTIFICATE----- 로 시작하는 PEM 형식 필요") from e
    return "".join(c.public_bytes(ser.Encoding.PEM).decode() for c in found)


def _private(text: str, phrase: str) -> tuple[str, str]:
    """SSH 개인키 확인. 반환: 암호를 푼 개인키(암호화 보관용)와 공개키."""
    data, pw = text.strip().replace("\r\n", "\n").encode() + b"\n", phrase.encode() or None
    try:
        try:
            key = ser.load_ssh_private_key(data, pw)
        except ValueError:
            if b"OPENSSH" in data:
                raise
            key = ser.load_pem_private_key(data, pw)
        return _pair(key)
    except TypeError as e:
        raise ValueError("이 SSH 키는 암호가 필요하거나, 암호가 없는 키에 암호를 입력함") from e
    except (ValueError, UnsupportedAlgorithm) as e:
        raise ValueError("SSH 개인키를 읽을 수 없음. 키 전체를 붙여 넣었는지, 암호가 맞는지 확인. 공개키(.pub)가 아닌 개인키 필요") from e


def _pair(key) -> tuple[str, str]:
    return (key.private_bytes(ser.Encoding.PEM, ser.PrivateFormat.OpenSSH, ser.NoEncryption()).decode(),
            key.public_key().public_bytes(ser.Encoding.OpenSSH, ser.PublicFormat.OpenSSH).decode() + " teamcode")


def _text(value: str, name: str, limit: int) -> str:
    value = value.strip()
    if len(value) > limit or not value.isprintable():
        raise ValueError(f"{name} 형식 오류")
    return value


def hosts_text(text: str, a: Address) -> str:
    """확인한 서버 키. 접속할 서버의 것만 보관."""
    want, out = _host_name(a), []
    for line in filter(None, map(str.strip, text.splitlines())):
        if not _KNOWN.fullmatch(line) or line.split()[0] != want:
            raise ValueError("SSH 서버 키 형식 오류. 연결 확인부터 다시 진행")
        out.append(line)
    return "\n".join(out[:10])


def draft(a: Address, auth: str, username: str = "", password: str = "", private_key: str = "", passphrase: str = "", generate: bool = False,
          known_hosts: str = "", ca_cert: str = "", proxy: str = "", service: str | None = None) -> dict:
    """저장 전 접속 정보. 비밀 값은 plain 에 보관."""
    service = service if any(s["id"] == service for s in SERVICES) else service_of(a.origin)
    acc = {"id": None, "origin": a.origin, "auth": auth, "service": service, "username": "", "public_key": None, "key_hint": None,
           "known_hosts": hosts_text(known_hosts, a), "ca_cert": _certs(ca_cert), "plain": {}}
    if auth == "ssh":
        if a.scheme != "ssh":
            raise ValueError("SSH 키는 ssh 주소에서만 사용 가능. 예: git@github.com:<소유자>/<저장소>.git")
        if generate:
            acc["plain"]["private_key"], acc["public_key"] = _pair(ed25519.Ed25519PrivateKey.generate())
        else:
            if not private_key.strip():
                raise ValueError("SSH 개인키 필요")
            acc["plain"]["private_key"], acc["public_key"] = _private(private_key, passphrase)
    elif a.scheme == "ssh":
        raise ValueError("ssh 주소는 SSH 키 필요. 토큰이나 비밀번호를 쓰려면 https 주소 입력")
    elif auth == "password":
        if a.scheme == "git":
            raise ValueError("git:// 주소는 인증을 지원하지 않음. https 또는 ssh 주소 사용")
        password = _text(password, "비밀번호·토큰", 5000)
        if not password:
            raise ValueError("비밀번호 또는 토큰 필요")
        acc.update(username=_text(username, "사용자 이름", 200) or next(s["user"] for s in SERVICES if s["id"] == service),
                   key_hint=password[-4:] if len(password) >= 12 else None)
        acc["plain"]["password"] = password
    if p := _proxy(proxy):
        if a.scheme not in ("https", "http"):
            raise ValueError("프록시는 https, http 주소에서만 사용 가능")
        acc["plain"]["proxy"] = p
    acc["proxy"] = re.sub(r"//.*@", "//", p)
    return acc


# ── 보관 ───────────────────────────────────────────────
def save(actor: str, acc: dict, name: str = "") -> dict:
    name = name.strip()
    if name and not ACCOUNT.fullmatch(name):
        raise ValueError("접속 정보 이름: 글자, 숫자, . _ - 만 사용. 60자 이하, 띄어쓰기 불가")
    if name and db.row("SELECT 1 FROM git_accounts WHERE name=%s", name):
        raise ValueError(f"이미 있는 접속 정보 이름: {name}")
    base = name = name or re.sub(r"[^\w.-]", "", urlsplit(acc["origin"]).hostname or "git").strip("._-")[:50] or "git"
    n = 1
    while db.row("SELECT 1 FROM git_accounts WHERE name=%s", name):
        n += 1
        name = f"{base}-{n}"
    row = db.row("""INSERT INTO git_accounts(name,service,origin,auth,username,secret,key_hint,public_key,known_hosts,ca_cert,proxy,created_by)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""", name, acc["service"], acc["origin"], acc["auth"], acc["username"],
                 _seal(acc["plain"], name), acc["key_hint"], acc["public_key"], acc["known_hosts"], acc["ca_cert"], acc["proxy"], actor)
    db.audit(actor, "git.account", name, origin=acc["origin"], auth=acc["auth"])
    return row


def _seal(plain: dict, name: str) -> bytes | None:
    return seal(json.dumps(plain), f"git:{name}") if plain else None


def get(account_id: int) -> dict:
    acc = db.row("SELECT * FROM git_accounts WHERE id=%s", account_id)
    if not acc:
        raise LookupError("Git 접속 정보 없음")
    return acc


def plain(acc: dict) -> dict:
    if "plain" in acc:
        return acc["plain"]
    if not acc["secret"]:
        return {}
    text = unseal(acc["secret"], f"git:{acc['name']}")
    if text is None:
        raise RuntimeError(f"저장된 Git 접속 정보를 읽을 수 없음: {acc['name']}. 저장소 관리 → Git 접속 정보에서 다시 입력")
    return json.loads(text)


def edit(actor: str, account_id: int, username: str | None = None, password: str | None = None, private_key: str | None = None, passphrase: str = "",
         known_hosts: str | None = None, ca_cert: str | None = None, proxy: str | None = None) -> dict:
    """지정한 항목만 변경. 서버 주소는 바꿀 수 없음: 저장된 비밀 정보가 다른 서버로 전송되는 상황 방지."""
    acc = get(account_id)
    if ca_cert is not None:
        acc["ca_cert"] = _certs(ca_cert)
    if known_hosts is not None:
        acc["known_hosts"] = hosts_text(known_hosts, origin_address(acc["origin"]))
    if acc["auth"] == "password" and username is not None:
        acc["username"] = _text(username, "사용자 이름", 200) or next(s["user"] for s in SERVICES if s["id"] == acc["service"])
    if password or private_key or proxy is not None:
        try:
            p = plain(acc)
        except RuntimeError:                     # 해독할 수 없게 된 값은 새로 입력한 값으로 교체
            p = {}
        if password and acc["auth"] == "password":
            p["password"] = _text(password, "비밀번호·토큰", 5000)
            acc["key_hint"] = p["password"][-4:] if len(p["password"]) >= 12 else None
        if private_key and acc["auth"] == "ssh":
            p["private_key"], acc["public_key"] = _private(private_key, passphrase)
        if proxy is not None:
            p["proxy"] = _proxy(proxy)
            acc["proxy"] = re.sub(r"//.*@", "//", p["proxy"])
        acc["secret"] = _seal({k: v for k, v in p.items() if v}, acc["name"])
    db.run("UPDATE git_accounts SET username=%s, secret=%s, key_hint=%s, public_key=%s, known_hosts=%s, ca_cert=%s, proxy=%s, updated_at=now() WHERE id=%s",
           acc["username"], acc["secret"], acc["key_hint"], acc["public_key"], acc["known_hosts"], acc["ca_cert"], acc["proxy"], account_id)
    db.audit(actor, "git.account.edit", acc["name"], fields=[k for k, v in (("username", username), ("password", password), ("private_key", private_key),
             ("known_hosts", known_hosts), ("ca_cert", ca_cert), ("proxy", proxy)) if v is not None])
    return acc


def remove(actor: str, account_id: int) -> dict:
    acc = get(account_id)
    if used := [r["name"] for r in db.rows("SELECT name FROM repos WHERE git_account_id=%s ORDER BY name", account_id)]:
        raise ValueError(f"사용 중이라 삭제 불가: {', '.join(used)}. 먼저 저장소의 접속 정보 변경")
    db.run("DELETE FROM git_accounts WHERE id=%s", account_id)
    db.audit(actor, "git.account.remove", acc["name"])
    return {"name": acc["name"]}


def listing() -> list[dict]:
    """비밀 값은 제외. 등록 여부와 끝 4자리만 표시."""
    out = db.rows("""SELECT a.id, a.name, a.service, a.origin, a.auth, a.username, a.key_hint, a.public_key, a.ca_cert <> '' AS has_ca, a.proxy, a.known_hosts,
        a.created_by, array(SELECT name FROM repos WHERE git_account_id=a.id AND NOT archived ORDER BY name) AS repos FROM git_accounts a ORDER BY a.name""")
    for a in out:
        a["fingerprints"] = [fingerprint(x) for x in a.pop("known_hosts").splitlines()]
    return out


def origin_address(origin: str) -> Address:
    return parse(origin + "/x")


# ── Git 에 전달 ────────────────────────────────────────
def account_of(repo: dict) -> dict | None:
    return get(repo["git_account_id"]) if repo.get("git_account_id") else None


@contextlib.contextmanager
def session(url: str, acc: dict | None):
    """Git 을 1회 실행하는 동안의 환경변수. 끝나면 임시 파일 삭제."""
    if url.startswith("/"):                      # 이 서버의 폴더. 소유자가 다른 폴더도 관리자가 등록한 경로만 허용
        with tempfile.TemporaryDirectory(prefix="teamcode-git-") as d:
            conf = _write(d, "gitconfig", f'[safe]\n\tdirectory = "{_quoted(url)}"\n\tdirectory = "{_quoted(url)}/.git"\n')
            yield {"GIT_CONFIG_GLOBAL": conf}
        return
    if not acc:
        yield {}
        return
    a = parse(url)
    if a.origin != acc["origin"]:
        raise RuntimeError(f"저장소 주소와 접속 정보의 서버가 다름: {a.origin}, {acc['origin']}")
    p = plain(acc)
    with tempfile.TemporaryDirectory(prefix="teamcode-git-") as d:
        env = {"TEAMCODE_GIT_CREDENTIALS": ""}
        if acc["auth"] == "password":
            where = a.origin.split("://")[1]
            env["TEAMCODE_GIT_CREDENTIALS"] = _write(d, "credentials", f"{a.scheme}://{quote(acc['username'], safe='')}:{quote(p.get('password', ''), safe='')}@{where}\n")
        if acc["auth"] == "ssh":
            key, known = _write(d, "key", p.get("private_key", "")), _write(d, "known_hosts", acc["known_hosts"] + "\n")
            env["GIT_SSH_COMMAND"] = shlex.join(["ssh", "-F", "/dev/null", "-i", key, "-o", "IdentitiesOnly=yes", "-o", f"UserKnownHostsFile={known}", "-o", "GlobalKnownHostsFile=/dev/null",
                                                 "-o", "StrictHostKeyChecking=yes", "-o", "UpdateHostKeys=no", "-o", "BatchMode=yes", "-o", "ConnectTimeout=20", "-o", "ServerAliveInterval=30"])
            env |= _named_user(d)
        if acc["ca_cert"]:
            base = next((f for f in (os.environ.get("GIT_SSL_CAINFO"), *_CA_FILES) if f and Path(f).is_file()), None)
            env["GIT_SSL_CAINFO"] = _write(d, "ca.pem", (Path(base).read_text(encoding="utf-8", errors="replace") if base else "") + "\n" + acc["ca_cert"])
        if p.get("proxy"):
            env |= {"https_proxy": p["proxy"], "http_proxy": p["proxy"]}
        yield env


def _quoted(path: str) -> str:
    return path.replace("\\", "\\\\").replace('"', '\\"')


def _write(folder: str, name: str, text: str) -> str:
    path = os.path.join(folder, name)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
        f.write(text)
    return path


def _named_user(folder: str) -> dict:
    """ssh 는 실행 계정의 이름이 없으면 시작하지 않음. 컨테이너는 설치한 사람의 번호로 실행되어 이름이 없을 수 있으므로 임시로 지정."""
    try:
        pwd.getpwuid(os.getuid())
        return {}
    except KeyError:
        lib = next(iter(glob.glob("/usr/lib/*/libnss_wrapper.so") + glob.glob("/usr/lib/libnss_wrapper.so")), None)
        if not lib:
            return {}
        return {"LD_PRELOAD": lib, "NSS_WRAPPER_PASSWD": _write(folder, "passwd", f"teamcode:x:{os.getuid()}:{os.getgid()}::/tmp:/bin/sh\n"),
                "NSS_WRAPPER_GROUP": _write(folder, "group", f"teamcode:x:{os.getgid()}:\n")}


# ── 접속 시험 ──────────────────────────────────────────
def _host_name(a: Address) -> str:
    host = a.host.strip("[]")
    return host if a.port == 22 else f"[{host}]:{a.port}"


def fingerprint(line: str) -> str:
    _, kind, key = line.split()
    return f"{kind.removeprefix('ssh-').split('-')[0].upper()} SHA256:{base64.b64encode(hashlib.sha256(base64.b64decode(key)).digest()).decode().rstrip('=')}"


def scan(a: Address) -> dict:
    """SSH 서버 키 조회. 관리자가 지문을 확인한 뒤에만 저장."""
    p = subprocess.run(["ssh-keyscan", "-T", "15", "-p", str(a.port), "-t", "ed25519,ecdsa,rsa", a.host.strip("[]")], capture_output=True, timeout=60)
    lines = [x.strip() for x in p.stdout.decode(errors="replace").splitlines() if _KNOWN.fullmatch(x.strip())]
    if not lines:
        raise RuntimeError(f"SSH 서버에 연결할 수 없음: {a.host}:{a.port}. 주소, 포트, 방화벽 확인")
    return {"host": f"{a.host}:{a.port}", "known_hosts": "\n".join(lines), "fingerprints": [fingerprint(x) for x in lines]}


# Git 오류 문구 → 해결 방법. 앞에서부터 확인
_HINTS = [
    (r"Host key verification failed|HOST IDENTIFICATION HAS CHANGED", "SSH 서버의 키가 등록한 것과 다름. 서버 교체 여부를 확인한 뒤 Git 접속 정보에서 서버 키 다시 확인"),
    (r"Permission denied \(", "SSH 인증 실패. 공개키를 Git 서버에 등록했는지, 저장소 읽기 권한이 있는지 확인"),
    (r"Authentication failed|could not read (?:Username|Password)|HTTP Basic: Access denied|returned error: 40[13]", "인증 실패. 비공개 저장소면 토큰 또는 비밀번호 필요. 입력했다면 만료 여부와 저장소 읽기 권한 확인"),
    (r"not found|does not exist|does not appear to be a git repository|returned error: 404", "저장소를 찾을 수 없음. 주소를 확인하고, 비공개 저장소면 인증 정보와 권한 확인"),
    (r"Could not resolve (?:host|proxy)|Name or service not known|Temporary failure in name resolution", "서버 이름을 찾을 수 없음. 주소와 DNS 설정 확인"),
    (r"certificate|SSL|TLS", "HTTPS 인증서를 확인할 수 없음. 사내 인증서를 쓰는 서버면 추가 설정에 인증서(PEM) 입력"),
    (r"Proxy|CONNECT tunnel", "프록시 연결 실패. 프록시 주소와 허용 목록 확인"),
    (r"timed out|Connection refused|No route to host|unreachable|Failed to connect|Could(?:n't| not) connect", "서버에 연결할 수 없음. 주소, 포트, 방화벽 확인. 폐쇄망이면 프록시 필요 여부 확인"),
]


def explain(error: Exception) -> str:
    text = mask(shown(str(error)))
    return next((f"{hint}" for pat, hint in _HINTS if re.search(pat, text, re.I)), text[:500])


def branches(url: str, acc: dict | None) -> dict:
    """접속 시험과 브랜치 목록. 소스는 받지 않음."""
    try:
        with session(url, acc) as env:
            out = gitops._git(["ls-remote", "--symref", "--", url, "HEAD", "refs/heads/*"], env, timeout=90)
    except RuntimeError as e:
        raise RuntimeError(explain(e)) from e
    names = sorted(set(re.findall(r"^[0-9a-f]{40,64}\trefs/heads/(.+)$", out, re.M)))
    m = re.search(r"^ref: refs/heads/(.+)\tHEAD$", out, re.M)
    main = m[1] if m and m[1] in names else next((x for x in ("main", "master") if x in names), names[0] if names else None)
    return {"branches": names[:2000], "default": main}


# ── 내장 Git ───────────────────────────────────────────
def builtin_on() -> bool:
    return "git" in (os.environ.get("TEAMCODE_PROFILES") or "").split(",")


def builtin_login() -> tuple[str, str] | None:
    """teamcode.sh 가 만든 내장 Git 읽기 계정."""
    try:
        for line in Path(os.environ.get("TEAMCODE_GIT_CREDENTIALS") or "/nonexistent").read_text(encoding="utf-8").splitlines():
            if (m := re.fullmatch(r"http://([^:@/]+):([^@/]+)@git:3000/?", line.strip())):
                return unquote(m[1]), unquote(m[2])
    except OSError:
        pass
    return None
