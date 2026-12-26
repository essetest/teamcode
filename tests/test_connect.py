"""AI 연결 시험: 등록·키 보관·주소 통제·모델 목록·시험·지정, 명령줄. 실행: scripts/dev.sh test tests/test_connect.py"""
import hashlib
import io
import os
import socket
import stat
import sys
import uuid

import pytest

if os.environ.get("TEAMCODE_TEST") != "1":
    pytest.skip("TEAMCODE_TEST=1 필요", allow_module_level=True)

from fastapi.testclient import TestClient

from teamcode import admin, cli, connect, db, gate, llm, members, providers, vault
from teamcode.config import load
from teamcode.gateway import app

MOCK = "http://127.0.0.1:8080/mock"
http = TestClient(app, client=("127.0.0.1", 50000))
KEY = "sk-test-0123456789abcd"


@pytest.fixture
def env(monkeypatch):
    """관리자 adm, 일반 dev, AI 팀원 bot(서버)·ext(MCP), 프로젝트 저장소 1개. 외부 전송 허용 상태. 끝나면 메인 AI 와 연결 원상 복구."""
    tag, h, ids = uuid.uuid4().hex[:6], {}, {}
    for name, role in (("adm", "admin"), ("dev", "user"), ("aud", "auditor")):
        ids[name] = db.row("INSERT INTO users(name,role,key_hash) VALUES (%s,%s,%s) RETURNING id", f"{name}-{tag}", role, hashlib.sha256(f"k-{tag}-{name}".encode()).hexdigest())["id"]
        h[name] = {"Authorization": f"Bearer k-{tag}-{name}"}
    pid = db.row("INSERT INTO projects(name) VALUES (%s) RETURNING id", f"p-{tag}")["id"]
    rid = db.row("INSERT INTO repos(name,git_url,project_id) VALUES (%s,'/none',%s) RETURNING id", f"r-{tag}", pid)["id"]
    for u in ids.values():
        db.run("INSERT INTO repo_members VALUES (%s,%s)", rid, u)
    before = db.row("SELECT name FROM model_versions WHERE status='active'")["name"]
    names = {r["name"] for r in db.rows("SELECT name FROM ai_connections")}
    monkeypatch.setitem(load(), "external", {"enabled": True, "default_allow": [], "daily_tokens_per_user": 5_000_000, "deny_patterns": []})
    monkeypatch.setitem(load(), "providers", {
        "openrouter": {"kind": "openai_compatible", "base_url": f"{MOCK}/openrouter", "api_key": "", "effort_style": "openrouter"},
        "openai": {"kind": "openai", "base_url": f"{MOCK}/openai", "api_key": ""}, "anthropic": {"kind": "anthropic", "base_url": f"{MOCK}/anthropic", "api_key": ""},
        "gemini": {"kind": "openai_compatible", "base_url": f"{MOCK}/broken", "api_key": ""}})
    e = {"tag": tag, "h": h, "rid": rid, "repo": f"r-{tag}", "project": f"p-{tag}", "bot": f"bot-{tag}", "ext": f"ext-{tag}", "main": before}
    for name, runner in ((e["bot"], "server"), (e["ext"], "mcp")):
        r = http.post("/api/members", headers=h["adm"], json={"name": name, "runner": runner, "sponsor": f"adm-{tag}", "provider": "local" if runner == "mcp" else None, "repos": [e["repo"]]})
        assert r.status_code < 300, r.text
        e[f"{runner}_key"] = r.json().get("key")
    yield e
    db.run("UPDATE model_versions SET status='registered' WHERE status='active'")
    db.run("UPDATE model_versions SET status='active' WHERE name=%s", before)
    db.run("UPDATE users SET active=false, model=NULL WHERE name = ANY(%s)", [e["bot"], e["ext"]])
    for r in db.rows("SELECT name FROM ai_connections"):
        if r["name"] not in names:
            db.run("UPDATE model_versions SET status='retired', offered=false WHERE provider=%s", r["name"])
            db.run("DELETE FROM ai_connections WHERE name=%s", r["name"])
    db.run("UPDATE projects SET allow_external='{}' WHERE id=%s", pid)


def call(env, method, path="", body=None, who="adm", code=200):
    r = http.request(method, f"/api/ai{path}", headers=env["h"][who], json=body)
    assert r.status_code == code, r.text
    return r.json()


def add(env, service="openrouter", code=201, **kw):
    return call(env, "POST", "/connections", {"service": service, **kw}, code=code)


def seen(key):
    return http_mock(f"/last/{key}")


def http_mock(path):
    import httpx
    return httpx.get(MOCK + path).json()


def conn(env, name, who="adm"):
    return next(c for c in call(env, "GET", who=who)["connections"] if c["name"] == name)


# ── 권한과 키 보관 ─────────────────────────────────────
def test_only_admin_changes_and_address_hidden(env):
    add(env, api_key=KEY)
    for m, p, b in (("POST", "/connections", {"service": "openai", "api_key": KEY}), ("POST", "/connections/openrouter", {"api_key": "x"}), ("DELETE", "/connections/openrouter", None),
                    ("GET", "/connections/openrouter/models", None), ("POST", "/connections/openrouter/test", {"model": "x"}), ("POST", "/assign", {"target": "main", "connection": "local"})):
        for who in ("dev", "aud"):
            call(env, m, p, b, who, 403)
    c = conn(env, "openrouter", "dev")
    assert "base_url" not in c and "key_hint" not in c and c["title"] == "OpenRouter"
    assert conn(env, "openrouter", "aud")["key_hint"] == "abcd"
    assert KEY not in http.get("/api/ai", headers=env["h"]["adm"]).text


def test_ai_member_cannot_use_connection_api(env):
    for m, p, b in (("GET", "", None), ("POST", "/connections", {"service": "openai", "api_key": KEY}), ("POST", "/assign", {"target": "main", "connection": "local"})):
        assert http.request(m, f"/api/ai{p}", headers={"Authorization": f"Bearer {env['mcp_key']}"}, json=b).status_code == 403


def test_key_encrypted_and_bound_to_connection(env, monkeypatch):
    add(env, api_key=KEY)
    raw = bytes(providers.row("openrouter")["secret"])
    assert KEY.encode() not in raw and vault.unseal(raw, "openrouter") == KEY and vault.unseal(raw, "openai") is None
    assert KEY not in str(db.rows("SELECT * FROM audit_logs WHERE action LIKE 'ai.%%' ORDER BY id DESC LIMIT 20"))
    monkeypatch.setenv(vault.ENV, "y" * 64)                 # 다른 서버의 백업을 복구한 상황
    c = conn(env, "openrouter")
    assert c["key_error"] and not c["ready"]
    call(env, "GET", "/connections/openrouter/models", code=502)
    monkeypatch.setenv(vault.ENV, "")
    assert "teamcode.sh up" in add(env, "openai", 409, api_key=KEY)["detail"]


@pytest.mark.parametrize("key", ["two words", "한글키", "a\nb"])
def test_bad_key(env, key):
    add(env, code=409, api_key=key)


# ── 주소 통제 ──────────────────────────────────────────
@pytest.mark.parametrize("url", ["ftp://127.0.0.1/v1", "http://user:pw@127.0.0.1/v1", "http://127.0.0.1/v1?x=1", "file:///etc/passwd", "http://", "abc"])
def test_bad_url(env, url):
    add(env, "inhouse", 409, name=f"i-{env['tag']}", base_url=url)


def test_url_rules(monkeypatch):
    assert connect.normal_url("http://10.0.0.5:8000", False) == "http://10.0.0.5:8000/v1"
    assert connect.normal_url(" https://a.example/api/v1/chat/completions ", True) == "https://a.example/api/v1"
    with pytest.raises(ValueError, match="https"):
        connect.normal_url("http://a.example/v1", True)
    monkeypatch.setattr(connect.Path, "exists", lambda p: str(p) == "/.dockerenv")
    assert connect.normal_url("http://localhost:11434/v1", False) == "http://host.docker.internal:11434/v1"


def test_public_address_is_not_internal(env, monkeypatch):
    """외부 서비스를 사내로 등록해 전송 통제를 피하는 상황. 등록 뒤 DNS 가 바뀐 경우도 호출 시점에 차단."""
    name, where = f"i-{env['tag']}", ["8.8.8.8"]
    real = socket.getaddrinfo
    monkeypatch.setattr(socket, "getaddrinfo", lambda h, *a, **k: [(2, 1, 6, "", (ip, 0)) for ip in where] if h == "ai.example" else real(h, *a, **k))
    assert "사내 주소가 아님" in add(env, "inhouse", 400, name=name, base_url="http://ai.example/v1")["detail"]
    for bad in (["169.254.169.254"], ["10.0.0.5", "8.8.8.8"], ["::ffff:8.8.8.8"]):
        where[:] = bad
        add(env, "inhouse", 400, name=name, base_url="http://ai.example/v1")
    where[:] = ["10.0.0.5"]
    add(env, "inhouse", name=name, base_url="http://ai.example/v1")
    where[:] = ["8.8.8.8"]
    call(env, "GET", f"/connections/{name}/models", code=400)
    load()["external"]["internal_networks"] = ["8.8.8.0/24"]
    providers.check_internal("http://ai.example/v1")


def test_redirect_not_followed(env):
    name = f"m-{env['tag']}"
    add(env, "inhouse", name=name, base_url=f"{MOCK}/moved", api_key=KEY)
    assert http.get(f"/api/ai/connections/{name}/models", headers=env["h"]["adm"]).status_code >= 400
    assert seen("stolen-models") is None


def test_changing_host_needs_key_again(env):
    name = f"i-{env['tag']}"
    add(env, "inhouse", name=name, base_url=f"{MOCK}/inhouse", api_key=KEY)
    p = f"/connections/{name}"
    call(env, "POST", p, {"base_url": "http://127.0.0.1:9/v1"}, code=409)
    call(env, "POST", p, {"base_url": f"{MOCK}/inhouse2"})                      # 같은 서버의 다른 경로
    call(env, "POST", p, {"base_url": "http://127.0.0.1:9/v1", "api_key": "new"})
    assert providers.cfg(name)["api_key"] == "new"
    call(env, "GET", f"{p}/models", code=502)
    call(env, "POST", "/connections/local", {"base_url": f"{MOCK}/x"}, code=409)
    add(env, api_key=KEY)
    call(env, "POST", "/connections/openrouter", {"base_url": "https://evil.example/v1"}, code=409)


def test_external_host_change_clears_permission(env):
    name = f"c-{env['tag']}"
    add(env, "compatible", name=name, base_url="https://a.example/v1", api_key=KEY)
    p = f"/connections/{name}"
    call(env, "POST", p, {"projects": [env["project"]], "allow_default": True})
    assert name in providers.allowed([env["rid"]]) and conn(env, name)["projects"] == [env["project"]]
    call(env, "POST", p, {"base_url": "https://b.example/v1", "api_key": KEY})
    assert name not in providers.allowed([env["rid"]]) and not conn(env, name)["allow_default"]
    call(env, "POST", p, {"projects": ["없는 프로젝트"]}, code=409)


# ── 등록 ───────────────────────────────────────────────
def test_registration_rules(env):
    add(env, code=409)                                                          # 외부 서비스는 키 필수
    add(env, "없음", 409, api_key=KEY)
    for bad in ("local", "Upper", "../x", "a b", "openai"):
        add(env, code=409, name=bad, api_key=KEY)
    add(env, "compatible", 409, api_key=KEY)                                    # 주소 필수
    add(env, api_key=KEY)
    add(env, code=409, api_key=KEY)                                             # 중복
    add(env, name="openrouter-2", api_key=KEY)
    assert providers.cfg("openrouter-2")["base_url"] == f"{MOCK}/openrouter"


def test_external_off(env):
    add(env, api_key=KEY)
    load()["external"]["enabled"] = False
    s = call(env, "GET")
    assert not s["external_enabled"] and not conn(env, "openrouter")["ready"]
    call(env, "GET", "/connections/openrouter/models", code=502)
    call(env, "POST", "/connections/openrouter/test", {"model": "vendor/big"}, code=502)
    call(env, "POST", "/assign", {"target": "main", "connection": "openrouter", "model": "vendor/big"}, code=409)
    add(env, "inhouse", name=f"i-{env['tag']}", base_url=f"{MOCK}/inhouse")     # 사내 서버는 영향 없음
    assert len(call(env, "GET", f"/connections/i-{env['tag']}/models")) == 3


def test_models_and_ping(env):
    add(env, api_key=KEY)
    found = {m["id"]: m for m in call(env, "GET", "/connections/openrouter/models")}
    assert found["vendor/big"] == {"id": "vendor/big", "context": 200000, "tools": True, "price_in": 1.0, "price_out": 2.0}
    assert found["plain"] == {"id": "plain"}
    assert found["vendor/notools"]["tools"] is False and seen("openrouter-models")["auth"] == f"Bearer {KEY}"
    assert call(env, "POST", "/connections/openrouter/test", {"model": "vendor/big"})["tools"]
    assert not call(env, "POST", "/connections/openrouter/test", {"model": "vendor/notools"})["tools"]
    add(env, "anthropic", api_key="sk-ant-x")
    assert call(env, "GET", "/connections/anthropic/models")[0]["context"] == 200000 and seen("anthropic-models")["auth"] == "Bearer sk-ant-x"
    assert call(env, "POST", "/connections/anthropic/test", {"model": "claude-mock"})["tools"]
    add(env, "openai", api_key=KEY)
    assert call(env, "POST", "/connections/openai/test", {"model": "gpt-mock"})["tools"]
    add(env, "gemini", api_key="wrong")
    r = http.get("/api/ai/connections/gemini/models", headers=env["h"]["adm"])
    assert r.status_code != 401 and "No auth credentials" in r.text              # 401 이면 화면이 TeamCode 로그인 오류로 오인
    assert call(env, "POST", "/connections/local/test", {"model": ""})["tools"]


def test_no_auth_header_without_key(env):
    name = f"i-{env['tag']}"
    add(env, "inhouse", name=name, base_url=f"{MOCK}/nokey")
    call(env, "GET", f"/connections/{name}/models")
    call(env, "POST", f"/connections/{name}/test", {"model": "plain"})
    assert seen("nokey-models")["auth"] is None and seen("nokey")["auth"] is None


# ── 지정 ───────────────────────────────────────────────
def test_main_ai_switch_and_back(env):
    name = f"i-{env['tag']}"
    add(env, "inhouse", name=name, base_url=f"{MOCK}/inhouse")
    call(env, "POST", "/assign", {"target": "main", "connection": name, "model": "vendor/big", "context": 100000})
    s = call(env, "GET")
    assert (s["main"]["connection"], s["main"]["model"], s["main"]["ready"]) == (name, "vendor/big", True)
    r = http.post("/v1/chat/completions", headers=env["h"]["dev"], json={"messages": [{"role": "user", "content": "안녕"}]})
    assert r.status_code == 200 and "외부 요약" in r.text and seen("inhouse")["body"]["model"] == "vendor/big"
    assert http.get("/healthz").json()["model"] is True
    n = db.row("SELECT count(*) AS n FROM model_versions WHERE provider=%s", name)["n"]
    call(env, "POST", "/assign", {"target": "main", "connection": "local", "model": env["main"]})
    call(env, "POST", "/assign", {"target": "main", "connection": name, "model": "vendor/big", "context": 50000})     # 같은 모델은 버전을 늘리지 않음
    v = db.rows("SELECT * FROM model_versions WHERE provider=%s", name)
    assert len(v) == n == 1 and v[0]["params"]["max_context"] == 50000
    call(env, "DELETE", f"/connections/{name}", code=409)
    call(env, "POST", "/assign", {"target": "main", "connection": "local"})
    assert call(env, "GET")["main"]["version"] == env["main"]
    call(env, "DELETE", f"/connections/{name}")
    assert db.row("SELECT status FROM model_versions WHERE provider=%s", name)["status"] == "retired"


def test_member_uses_other_ai(env):
    a, b = f"i-{env['tag']}", f"j-{env['tag']}"
    for n in (a, b):
        add(env, "inhouse", name=n, base_url=f"{MOCK}/{n}")
    member = lambda: next(m for m in call(env, "GET")["members"] if m["name"] == env["bot"])        # noqa: E731
    assert member()["inherits"] and member()["ai"]["connection"] == "local"
    call(env, "POST", "/assign", {"target": "main", "connection": a, "model": "vendor/big"})
    call(env, "POST", "/assign", {"target": env["bot"], "connection": a, "model": "vendor/big"})
    call(env, "POST", "/assign", {"target": "main", "connection": b, "model": "plain"})
    assert member()["ai"]["connection"] == a and not member()["inherits"]       # 메인 AI 를 바꿔도 팀원의 AI 유지
    m = db.row("SELECT * FROM users WHERE name=%s", env["bot"])
    assert llm.chat([{"role": "user", "content": "x"}], members.model_of(m))["content"] and seen(a)["body"]["model"] == "vendor/big"
    call(env, "DELETE", f"/connections/{a}", code=409)
    call(env, "POST", "/assign", {"target": env["bot"]})
    assert member()["inherits"] and member()["ai"]["connection"] == b
    call(env, "DELETE", f"/connections/{a}")
    call(env, "POST", "/assign", {"target": env["ext"], "connection": b, "model": "plain"}, code=409)
    call(env, "POST", "/assign", {"target": "없는 팀원", "connection": b, "model": "plain"}, code=404)
    call(env, "POST", "/assign", {"target": "main", "connection": b}, code=409)
    call(env, "POST", "/assign", {"target": "main", "connection": "nothing", "model": "x"}, code=404)


def test_external_needs_project_permission(env):
    add(env, api_key=KEY)
    call(env, "POST", "/assign", {"target": env["bot"], "connection": "openrouter", "model": "vendor/big", "price_in": 1, "price_out": 2})
    m = next(m for m in call(env, "GET")["members"] if m["name"] == env["bot"])
    assert m["blocked"] == [env["repo"]] and m["ai"]["external"]
    call(env, "POST", "/connections/openrouter", {"projects": [env["project"]]})
    m = next(m for m in call(env, "GET")["members"] if m["name"] == env["bot"])
    assert m["blocked"] == []
    call(env, "POST", "/connections/openrouter", {"projects": []})
    assert "openrouter" not in providers.allowed([env["rid"]])


def test_offer_to_developers(env):
    name = f"i-{env['tag']}"
    add(env, "inhouse", name=name, base_url=f"{MOCK}/inhouse")
    v = call(env, "POST", "/assign", {"target": "offer", "connection": name, "model": "plain"})["version"]
    assert v in http.get("/v1/models", headers=env["h"]["dev"]).text
    gate.set_stage(v, "active", "시험")
    gate.set_stage(env["main"], "active", "시험")
    assert db.row("SELECT status FROM model_versions WHERE name=%s", v)["status"] == "registered"
    assert db.row("SELECT count(*) AS n FROM model_versions WHERE status='active'")["n"] == 1


def test_status_when_nothing_connected(env, monkeypatch):
    monkeypatch.setitem(load(), "model", load().model | {"base_url": "http://127.0.0.1:9"})
    monkeypatch.setattr(connect, "_health", (0.0, False))
    s = call(env, "GET")
    assert not s["main"]["ready"] and http.get("/healthz").status_code == 503
    assert "http://127.0.0.1:9" in call(env, "POST", "/connections/local/test", {"model": ""}, code=502)["detail"]


# ── 명령줄 ─────────────────────────────────────────────
@pytest.fixture
def shell(env, monkeypatch, tmp_path, capsys):
    """명령줄 도구를 시험용 서버에 연결. 반환: run(명령, 입력) → 출력."""
    monkeypatch.setattr(cli.httpx, "request", lambda m, url, headers=None, timeout=None, **kw: http.request(m, url.removeprefix("http://127.0.0.1:18000"), headers=headers, **{k: v for k, v in kw.items() if k != "verify"}))
    monkeypatch.setattr(cli, "SAVED", tmp_path / ".teamcode" / "connection.json")
    monkeypatch.delenv("TEAMCODE_URL", raising=False)
    monkeypatch.delenv("TEAMCODE_KEY", raising=False)

    def run(*args, stdin="", ok=True):
        monkeypatch.setattr(sys, "argv", ["teamcode", *args])
        monkeypatch.setattr(sys, "stdin", io.StringIO(stdin))
        try:
            cli.main()
        except SystemExit as e:
            assert not ok or not e.code, e.code
            return capsys.readouterr().out + str(e.code or "")
        assert ok
        return capsys.readouterr().out
    return run


def test_cli_login(env, shell, monkeypatch):
    assert "teamcode login" in shell("ai", "status", ok=False)
    key = env["h"]["adm"]["Authorization"][7:]
    shell("login", "http://127.0.0.1:18000", "--key-stdin", stdin="wrong\n", ok=False)
    assert not cli.SAVED.exists()
    for k in ("TEAMCODE_URL", "TEAMCODE_KEY"):
        monkeypatch.delenv(k, raising=False)
    assert "연결 완료" in shell("login", "http://127.0.0.1:18000", "--key-stdin", stdin=key + "\n")
    for k in ("TEAMCODE_URL", "TEAMCODE_KEY"):
        monkeypatch.delenv(k, raising=False)
    assert stat.S_IMODE(cli.SAVED.stat().st_mode) == 0o600 and cli.server() == ("http://127.0.0.1:18000", key)
    assert "메인 AI" in shell("ai", "status")
    monkeypatch.setenv("TEAMCODE_URL", "http://other.example")                  # 저장한 키를 다른 서버로 보내지 않음
    assert "서버 연결 필요" in shell("ai", "status", ok=False)
    monkeypatch.delenv("TEAMCODE_URL")
    shell("logout")
    assert not cli.SAVED.exists()


def test_cli_flow(env, shell, monkeypatch):
    monkeypatch.setenv("TEAMCODE_URL", "http://127.0.0.1:18000")
    monkeypatch.setenv("TEAMCODE_KEY", env["h"]["adm"]["Authorization"][7:])
    name = f"i-{env['tag']}"
    assert "Ollama" in shell("ai", "services")
    out = shell("ai", "add", "openrouter", "--key-stdin", stdin=KEY + "\n")
    assert "등록 완료" in out and KEY not in out
    shell("ai", "add", "inhouse", "--name", name, "--url", f"{MOCK}/inhouse", "--no-key")
    assert "vendor/big" in shell("ai", "models", "openrouter", "big") and "도구 호출 안 됨" in shell("ai", "models", "openrouter")
    assert "정상" in shell("ai", "test", name, "vendor/big")
    shell("ai", "test", name, "vendor/notools", ok=False)
    out = shell("ai", "use", env["bot"], "openrouter", "vendor/big")
    assert env["repo"] in out                                                   # 전송 허용이 없으면 바로 안내
    v = db.row("SELECT params FROM model_versions WHERE provider='openrouter' AND status<>'retired' ORDER BY id DESC LIMIT 1")["params"]
    assert (v["max_context"], v["price_in"]) == (200000, 1.0)
    assert env["project"] in shell("ai", "allow", "openrouter", "--projects", env["project"])
    shell("ai", "use", "main", name, "vendor/big")
    assert f"메인 AI: {name} / vendor/big" in shell("ai", "status")
    shell("ai", "use", env["bot"], "main")
    shell("ai", "use", "main", "local")
    shell("ai", "edit", "openrouter", "--key-stdin", stdin="sk-other-key-987654321\n")
    assert providers.cfg("openrouter")["api_key"] == "sk-other-key-987654321"
    shell("ai", "remove", name)
    assert "오류 404" in shell("ai", "remove", name, ok=False)


def test_cli_menu(env, shell, monkeypatch):
    """화면 메뉴: 서비스 선택 → 주소 → 모델 → 시험 → 지정 → 전송 허용."""
    monkeypatch.setenv("TEAMCODE_URL", "http://127.0.0.1:18000")
    monkeypatch.setenv("TEAMCODE_KEY", env["h"]["adm"]["Authorization"][7:])
    db.run("DELETE FROM ai_connections WHERE name IN ('ollama','openrouter')")

    def menu(*args, answers, key=""):
        left = iter(answers)

        def answer(prompt=""):
            print(prompt)
            return next(left)
        monkeypatch.setattr("builtins.input", answer)
        monkeypatch.setattr(cli, "secret", lambda *a, **k: key)
        out = shell("ai", "setup", *args)
        assert next(left, None) is None, out
        return out
    who = [m["name"] for m in call(env, "GET")["members"] if m["runner"] != "mcp"]
    bot = str(who.index(env["bot"]) + 3)                                        # 1: 메인 AI, 2: 노하우 AI
    out = menu("onprem", answers=["1", f"{MOCK}/ollama", "", ])                        # 모델을 고르지 않으면 연결만 저장
    assert "연결만 저장" in out and conn(env, "ollama")["title"] == "Ollama"
    out = menu("ollama", answers=["n", "없는모델", "big", "1", "1"])
    assert "찾을 수 없음" in out and "지정 완료: 메인 AI → ollama / vendor/big" in out
    out = menu("ollama", answers=["n", "vendor/notools", "y", bot])                    # 도구 호출이 안 되는 모델은 확인 후 지정
    assert "안 됨" in out and f"{env['bot']} → ollama / vendor/notools" in out
    names = [p["name"] for p in call(env, "GET")["projects"]]
    out = menu("cloud", key=KEY, answers=["1", "claude-mock", bot, "n", *("y" if p == env["project"] else "n" for p in names)])
    assert conn(env, "anthropic")["projects"] == [env["project"]] and not conn(env, "anthropic")["allow_default"] and KEY not in out
    load()["external"]["enabled"] = False
    assert "external on" in shell("ai", "setup", "openrouter", ok=False)


def test_local_needed(env, capsys):
    ask = lambda: (admin.local_needed(None), capsys.readouterr().out.strip())[1]                    # noqa: E731
    db.run("UPDATE users SET model=NULL WHERE kind='ai' AND model IN (SELECT name FROM model_versions WHERE provider='local')")
    offered = db.rows("UPDATE model_versions SET offered=false WHERE provider='local' AND offered RETURNING id")
    assert ask() == "yes"
    name = f"i-{env['tag']}"
    add(env, "inhouse", name=name, base_url=f"{MOCK}/inhouse")
    call(env, "POST", "/assign", {"target": "main", "connection": name, "model": "plain"})
    assert ask() == "no"
    db.run("UPDATE model_versions SET offered=true WHERE id = ANY(%s)", [r["id"] for r in offered])
