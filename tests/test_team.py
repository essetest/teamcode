"""팀 노하우(모듈·규칙·정리·영향), 외부 AI 연결, 접속 제한 시험. 실행: scripts/dev.sh test tests/test_team.py"""
import hashlib
import json
import os
import subprocess
import uuid
from datetime import datetime

import pytest

if os.environ.get("TEAMCODE_TEST") != "1":
    pytest.skip("TEAMCODE_TEST=1 필요", allow_module_level=True)

import httpx
from fastapi.testclient import TestClient

from teamcode import curate, db, gate, history, index, knowledge, llm, scheduler, sessions, team
from teamcode.config import Cfg, _merge, load
from teamcode.gateway import app, client_ip

MOCK = "http://127.0.0.1:8080/mock"
http = TestClient(app, client=("127.0.0.1", 50000))
ORDER = "class OrderService {\n    long discounted(long amount) {\n        return amount;\n    }\n}\n"
PAY = "class PayService {\n    long pay(OrderService o) {\n        return o.discounted(1000);\n    }\n}\n"


def git(d, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], cwd=d, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    """저장소 2개(주문, 결제)가 한 프로젝트. 주문 저장소는 모듈 2개. 사용자: 담당자 a, 일반 b, 검토자 r, 관리자 adm, 외부인 x."""
    tag, h, src = uuid.uuid4().hex[:8], {}, tmp_path_factory.mktemp("src")
    for name, role in (("a", "user"), ("b", "user"), ("r", "reviewer"), ("adm", "admin"), ("x", "user")):
        db.run("INSERT INTO users(name,role,key_hash) VALUES (%s,%s,%s)", f"{name}-{tag}", role, hashlib.sha256(f"k-{tag}-{name}".encode()).hexdigest())
        h[name] = {"Authorization": f"Bearer k-{tag}-{name}"}
    pid, ids = db.row("INSERT INTO projects(name) VALUES (%s) RETURNING id", f"p-{tag}")["id"], {}
    for repo, path, text in (("order", "core/OrderService.java", ORDER), ("pay", "PayService.java", PAY)):
        d = src / repo
        (d / path).parent.mkdir(parents=True)
        git(src, "init", "-qb", "main", str(d))
        (d / path).write_text(text)
        (d / "batch").mkdir()
        (d / "batch/Job.java").write_text("class Job { void run() { } }\n")
        git(d, "add", "."), git(d, "commit", "-qm", "init")
        ids[repo] = db.row("INSERT INTO repos(name,git_url,project_id) VALUES (%s,%s,%s) RETURNING id", f"{repo}-{tag}", str(d), pid)["id"]
        for u in ("a", "b", "r", "adm"):
            db.run("INSERT INTO repo_members SELECT %s, id FROM users WHERE name=%s", ids[repo], f"{u}-{tag}")
    core = db.row("INSERT INTO modules(repo_id,name,paths) VALUES (%s,'core','{core/}') RETURNING id", ids["order"])["id"]
    batch = db.row("INSERT INTO modules(repo_id,name,paths) VALUES (%s,'batch','{batch/}') RETURNING id", ids["order"])["id"]
    db.run("INSERT INTO module_owners SELECT %s, id FROM users WHERE name=%s", core, f"a-{tag}")
    for r in ids.values():
        index.index_repo(db.row("SELECT * FROM repos WHERE id=%s", r))
    return {"tag": tag, "h": h, "src": src, "pid": pid, "core": core, "batch": batch, **ids}


def start(env, who, repo, text, files=(), code=201, **kw):
    sid = f"S{uuid.uuid4()}"
    r = http.post("/api/sessions", headers=env["h"][who], json={"id": sid, "store_id": env[repo], "instruction": text, "files": list(files), **kw})
    assert r.status_code == code, r.text
    return sid, r.json()


def finish(env, who, sid, path, line, ok, reason=""):
    diff = f"--- a/{path}\n+++ b/{path}\n@@ -1 +1 @@\n-        return amount;\n+        {line}\n"
    ev = [{"type": "edit", "data": {"edit_id": "e", "path": path, "diff": diff}}, {"type": "decision", "data": {"edit_id": "e", "path": path, "accepted": ok, "reason": reason}}]
    http.post(f"/api/sessions/{sid}/events", headers=env["h"][who], json={"events": [{"seq": i, **e} for i, e in enumerate(ev)]}).raise_for_status()
    return http.post(f"/api/sessions/{sid}/close", headers=env["h"][who]).json()["memory"]


# ── 접속 위치 ──────────────────────────────────────────
def test_vpn_only(monkeypatch):
    gw = {**load()["gateway"], "vpn_networks": ["10.8.0.0/24"], "trusted_proxies": ["172.31.240.10/32"]}
    monkeypatch.setitem(load(), "gateway", gw)
    code = lambda peer, **h: TestClient(app, client=(peer, 1)).get("/v1/models", headers=h).status_code     # noqa: E731
    assert code("10.8.0.7") == 401 and code("127.0.0.1") == 401                     # 위치 통과 → 키 확인 단계
    assert code("192.168.0.5") == 403 and code("::ffff:192.168.0.5") == 403
    assert code("172.31.240.10", **{"X-Real-IP": "10.8.0.9"}) == 401
    assert code("172.31.240.10", **{"X-Real-IP": "8.8.8.8"}) == 403 and code("172.31.240.10") == 403
    assert code("192.168.0.5", **{"X-Real-IP": "10.8.0.9"}) == 403                  # 프록시가 아닌 곳에서 보낸 주소는 무시
    assert code("192.168.0.5", **{"X-Forwarded-For": "127.0.0.1"}) == 403 and code("이상한주소") == 403
    assert str(client_ip("::ffff:10.8.0.7", None)) == "10.8.0.7"
    monkeypatch.setitem(load(), "gateway", {**gw, "vpn_networks": []})
    assert code("10.8.0.7") == 403                                                  # 미설정: 서버 자신만


def test_direct_access(monkeypatch):
    """일반 접속: 어디서나 연결되지만 키 확인은 그대로. --allow 로 대역을 줄이면 그 밖은 거부."""
    gw = {**load()["gateway"], "access": "direct", "vpn_networks": ["0.0.0.0/0", "::/0", "172.31.240.128/26"], "trusted_proxies": ["172.31.240.10/32"]}
    monkeypatch.setitem(load(), "gateway", gw)
    get = lambda peer, **h: TestClient(app, client=(peer, 1)).get("/v1/models", headers=h)                   # noqa: E731
    assert get("8.8.8.8").status_code == 401 and get("2001:db8::1").status_code == 401 and get("172.31.240.10", **{"X-Real-IP": "8.8.8.8"}).status_code == 401
    assert get("이상한주소").status_code == 403
    monkeypatch.setitem(load(), "gateway", {**gw, "vpn_networks": ["192.168.0.0/16"]})
    r = get("8.8.8.8")
    assert get("192.168.3.4").status_code == 401 and r.status_code == 403 and "VPN" not in r.json()["detail"]
    monkeypatch.setitem(load(), "gateway", {**gw, "vpn_networks": "0.0.0.0/0,::/0, 172.31.240.128/26"})      # 환경변수로 전달되는 형태
    assert get("8.8.8.8").status_code == 401 and get("2001:db8::1").status_code == 401
    monkeypatch.setitem(load(), "gateway", {**gw, "access": None, "vpn_networks": []})
    assert "VPN 연결 필요" in get("8.8.8.8").json()["detail"]                                                 # 접속 방식 미지정: VPN 전용


# ── 규칙·모듈 ──────────────────────────────────────────
def test_rule_stages(env):
    add = lambda who, scope, target, text: http.post("/api/rules", headers=env["h"][who], json={"scope": scope, "target": target, "text": text})     # noqa: E731
    act = lambda who, rid, a, **b: http.post(f"/api/rules/{rid}/{a}", headers=env["h"][who], json=b).status_code                                     # noqa: E731
    t = env["tag"]
    mod = add("b", "module", env["core"], f"금액 계산은 long 사용 {t}").json()
    assert mod["status"] == "draft" and act("b", mod["id"], "approve") == 403 and act("x", mod["id"], "approve") == 404
    assert f"long 사용 {t}" not in start(env, "b", "order", "금액 계산 수정", ["core/OrderService.java"])[1]["rules"]       # 승인 전 미제공
    assert act("a", mod["id"], "approve", text=f"금액 계산은 반드시 long 사용 {t}") == 200                                # 담당자 승인 + 문구 수정
    repo, proj = add("a", "repo", env["order"], f"예외 메시지에 번호 {t}").json(), add("a", "project", env["pid"], f"공통 로그 형식 {t}").json()
    assert {repo["status"], proj["status"]} == {"draft"} and act("a", repo["id"], "approve") == 403
    assert act("r", repo["id"], "approve") == act("r", proj["id"], "approve") == 200
    org = add("r", "org", None, f"조직 규칙 {t}").json()
    assert org["status"] == "draft" and act("r", org["id"], "approve") == 403 and act("adm", org["id"], "approve") == 200
    assert add("x", "repo", env["order"], "몰래 등록").status_code == 404
    got = start(env, "b", "order", "아무 작업", ["core/OrderService.java"])[1]
    for s in ("반드시 long", "번호", "로그 형식", "조직 규칙"):
        assert s in got["rules"]
    other = start(env, "b", "pay", "아무 작업")[1]["rules"]
    assert "로그 형식" in other and "반드시 long" not in other and "예외 메시지에 번호" not in other                          # 다른 저장소: 프로젝트·조직 규칙만
    assert act("adm", org["id"], "retire") == 200 and "조직 규칙" not in start(env, "b", "pay", "아무 작업")[1]["rules"]


def test_team_reuse_and_personal_folder(env):
    """a 의 실패가 b 에게 전달. 이름은 성공 사례에만 표시. 개인 폴더는 공유 전 본인만."""
    sid, _ = start(env, "a", "order", "적립 포인트 계산식 반올림 변경", ["core/OrderService.java"])
    finish(env, "a", sid, "core/OrderService.java", "return Math.round(amount * 0.01);", False, "반올림 금지")
    ref = start(env, "b", "order", "적립 포인트 계산식 반올림 방식 수정", ["core/OrderService.java"])[1]["refs"]
    assert ref and ref[0]["outcome"] == "failure" and ref[0]["by"] is None
    sid, _ = start(env, "a", "order", "쿠폰 유효기간 검사 추가", ["core/OrderService.java"])
    ok = finish(env, "a", sid, "core/OrderService.java", "return couponValid(amount);", True)
    ref = start(env, "b", "order", "쿠폰 유효기간 검사 보완", ["core/OrderService.java"])[1]["refs"]
    assert next(r for r in ref if r["id"] == ok)["by"] == f"a-{env['tag']}"
    mine = http.post("/api/workspace/resolve", headers=env["h"]["a"], json={"folder_key": "ab" * 16, "label": "개인"}).json()["store_id"]
    env["mine"] = mine
    sid, _ = start(env, "a", "mine", "정산 마감 배치 재시도 처리")
    m = finish(env, "a", sid, "batch/Job.java", "retryThreeTimes(job);", True)
    assert not start(env, "b", "order", "정산 마감 배치 재시도 처리 변경")[1]["refs"]
    assert http.post(f"/api/memories/{m}/share?repo=order-{env['tag']}", headers=env["h"]["b"]).status_code == 404
    assert http.post(f"/api/memories/{m}/share?repo=order-{env['tag']}", headers=env["h"]["a"]).status_code == 201
    assert start(env, "b", "order", "정산 마감 배치 재시도 처리 변경")[1]["refs"]


# ── 정리 ───────────────────────────────────────────────
def test_curation(env):
    text, repo, a = "환율 변환 소수점 처리", db.row("SELECT * FROM repos WHERE id=%s", env["order"]), env["h"]["a"]
    one, two, bad = (finish(env, "a", start(env, "a", "order", text)[0], "core/OrderService.java", "return convertCurrency(amount, 2);", ok) for ok in (True, True, False))
    n = curate.main([repo])
    assert n["merged"] >= 1 and n["conflict"] >= 1
    ms = {m["id"]: m for m in http.get(f"/api/memories?store_id={env['order']}", headers=a).json()}
    assert one not in ms and {"conflict"} <= set(ms[two]["flags"]) & set(ms[bad]["flags"])                              # 최신으로 병합, 엇갈린 결과 표시
    assert "엇갈림" in start(env, "b", "order", text)[1]["knowledge"]
    post = lambda who, mid, **b: http.post(f"/api/memories/{mid}", headers=env["h"][who], json=b).status_code             # noqa: E731
    assert post("b", bad, action="retire") == 403 and post("r", bad, action="retire") == 200 and post("a", two, action="keep") == 200
    assert post("a", two, action="lesson", lesson="교훈: 환율은 BigDecimal 사용") == 200
    curate.main([repo])
    m = db.row("SELECT flags, lesson, lesson_by FROM memories WHERE id=%s", two)
    assert m["flags"] == [] and "BigDecimal" in m["lesson"] and m["lesson_by"] == f"a-{env['tag']}"
    # 결과가 바뀌면 병합·교훈보다 최신 판정 우선
    db.run("UPDATE memories SET paths='{없어진/파일.java}' WHERE id=%s", bad)
    db.run("UPDATE memories SET retired=false, reviewed_at=NULL WHERE id=%s", bad)
    assert curate.stale(repo) == 1 and "stale" in db.row("SELECT flags FROM memories WHERE id=%s", bad)["flags"]
    assert "환율" in http.get("/api/memories?q=환율", headers=a).json()[0]["title"]


def test_list_finds_similar_meaning(env, monkeypatch):
    """목록 검색: 낱말이 달라도 의미가 비슷한 사례 표시. 낱말이 모두 있는 사례가 먼저, 기준 미달은 제외."""
    ids = [db.row("INSERT INTO memories(repo_id,title,content,outcome,tsv) VALUES (%s,%s,'-','success',to_tsvector('simple',%s)) RETURNING id",
                  env["order"], t, " ".join(index.tokens(t)))["id"] for t in (f"minus{env['tag']}", "negative", "other")]
    monkeypatch.setattr(index, "memory_candidates", lambda q, repos, limit: [{"id": i, "similarity": x} for i, x in zip(ids, (0.9, 0.7, 0.2))])
    get = lambda q: [m["id"] for m in http.get(f"/api/memories?store_id={env['order']}&q={q}", headers=env["h"]["a"]).json()]
    assert get(f"minus{env['tag']}") == ids[:2]
    monkeypatch.setattr(index, "memory_candidates", lambda q, repos, limit: [{"id": i, "similarity": None} for i in ids])      # 의미 검색을 끈 경우
    assert get(f"minus{env['tag']}") == ids[:1]


def test_effect_measurement(env, monkeypatch):
    monkeypatch.setitem(load(), "knowledge", {**load()["knowledge"], "measure_percent": 100})
    sid, got = start(env, "b", "order", "쿠폰 유효기간 검사 수정")
    assert not got["refs"] and got["rules"]                                                                             # 사례만 제외, 규칙은 유지
    assert db.row("SELECT withheld_ids FROM sessions WHERE id=%s", sid)["withheld_ids"]
    assert not http.post("/api/search", headers=env["h"]["b"], json={"query": "쿠폰 유효기간", "session_id": sid}).json()["memories"]
    finish(env, "b", sid, "core/OrderService.java", "return a;", False)
    e = curate.effect(90, [env["order"]])
    assert e["미제공"]["작업"] >= 1 and "표본 부족" in e["판단"]
    lo, hi = curate.interval(8, 10)
    assert 0.49 < lo < 0.50 and 0.94 < hi < 0.95


# ── 영향·안내서·기존 자산 ──────────────────────────────
def test_impact_and_guide(env):
    r = http.post("/api/impact", headers=env["h"]["b"], json={"store_id": env["order"], "symbols": ["OrderService.discounted"]}).json()
    g = r["groups"][0]
    assert g["repo"] == f"pay-{env['tag']}" and g["callers"][0]["symbol"].endswith("pay") and g["callers"][0]["calls"] == "discounted"
    diff = "--- a/core/OrderService.java\n+++ b/core/OrderService.java\n@@ -2,3 +2,3 @@\n     long discounted(long amount) {\n-        return amount;\n+        return amount * 9 / 10;\n     }\n"
    r = http.post("/api/impact", headers=env["h"]["b"], json={"store_id": env["order"], "diff": diff}).json()
    assert r["symbols"] == ["discounted"] and r["groups"] and r["past"]
    assert http.post("/api/impact", headers=env["h"]["x"], json={"store_id": env["order"], "symbols": ["a"]}).status_code == 404
    text = http.get(f"/api/guide?store_id={env['order']}&module_id={env['core']}", headers=env["h"]["b"]).json()["text"]
    assert f"a-{env['tag']}" in text and "반드시 long" in text and "반복하면 안 되는 실패" in text and "적립 포인트" in text
    row = next(r for r in http.get("/api/overview", headers=env["h"]["b"]).json() if r["module"] == "core" and r["repo_id"] == env["order"])
    assert row["failure"] >= 1 and row["rules"] == 1 and row["owners"] == [f"a-{env['tag']}"]


def test_import_existing_assets(env, tmp_path):
    d, repo = env["src"] / "pay", db.row("SELECT * FROM repos WHERE id=%s", env["pay"])
    for i, msg in enumerate(("결함 수정: 결제 취소 누락", "fix: 할부 개월 계산", "화면 문구 변경")):
        (d / "PayService.java").write_text(PAY + f"// {i}\n")
        git(d, "commit", "-qam", msg)
        if i == 1:
            git(d, "revert", "--no-edit", "HEAD")
    assert history.git_history(repo, "10 years ago", 100) == {"success": 1, "failure": 1}
    assert history.git_history(repo, "10 years ago", 100) == {"success": 0, "failure": 0}                               # 재실행 시 중복 없음
    f = tmp_path / "결함.csv"
    f.write_bytes("번호,제목,증상,원인,조치,파일,일자\nD-1,이중 결제,버튼 두 번 클릭 시 결제 2건,중복 확인 없음,결제 번호로 중복 확인,PayService.java,2025-03-02\n,번호없음,,,x,,\n".encode("cp949"))
    assert history.incidents(repo, str(f)) == 1
    f.write_bytes("番号,タイトル,症状,原因,対処,ファイル,日付\nJ-1,二重決済,ボタンの連打で決済2件,重複確認なし,決済番号で重複確認,PayService.java,2025-03-02\n".encode("cp932"))
    assert history.incidents(repo, str(f)) == 1
    f.write_text("Number,Title,Symptom,Cause,Action,Files,Date\nE-1,Double payment,Two payments,No check,Check the number,PayService.java,2025-03-02\n")
    assert history.incidents(repo, str(f)) == 1
    ref = start(env, "b", "pay", "버튼 두 번 클릭 시 이중 결제 발생")[1]
    assert ref["refs"][0]["kind"] == "incident" and "과거 결함 조치" in ref["knowledge"]


# ── 외부 AI ────────────────────────────────────────────
TOOLS = [{"type": "function", "function": {"name": "read_file", "description": "읽기", "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}}]


@pytest.fixture
def cloud(env, monkeypatch):
    monkeypatch.setitem(load(), "external", {"enabled": True, "default_allow": [], "daily_tokens_per_user": 5_000_000, "deny_patterns": ["대외비"]})
    monkeypatch.setitem(load(), "providers", {
        "openrouter": {"kind": "openai_compatible", "base_url": f"{MOCK}/openrouter", "api_key": "mock-key", "effort_style": "openrouter", "extra": {"provider": {"data_collection": "deny"}}},
        "openai": {"kind": "openai", "base_url": f"{MOCK}/openai", "api_key": "mock-key"}, "anthropic": {"kind": "anthropic", "base_url": f"{MOCK}/anthropic", "api_key": "mock-key"},
        "broken": {"kind": "openai_compatible", "base_url": f"{MOCK}/broken", "api_key": "wrong"},
        "inhouse": {"kind": "openai_compatible", "base_url": f"{MOCK}/inhouse", "api_key": "x", "external": False}})
    names = {}
    for p in ("openrouter", "openai", "anthropic", "broken", "inhouse"):
        names[p] = f"{p}-{uuid.uuid4().hex[:6]}"
        gate.register(names[p], f"vendor/{p}-model", None, None, p, {"effort": "high", "max_context": 200000, "price_in": 2, "price_out": 10}, True)
    db.run("UPDATE projects SET allow_external='{openrouter,openai,anthropic,broken}' WHERE id=%s", env["pid"])
    yield names
    db.run("UPDATE projects SET allow_external='{}' WHERE id=%s", env["pid"])
    db.run("UPDATE model_versions SET status='retired' WHERE name = ANY(%s)", list(names.values()))


def talk(env, sid, messages, who="b", **kw):
    """확장과 같은 방식의 스트리밍 요청. 반환: (상태, 합친 assistant 메시지, 사용량)."""
    r = http.post("/v1/chat/completions", headers=env["h"][who], json={"model": "teamcode-code", "session_id": sid, "messages": messages, "tools": TOOLS, "stream": True, **kw})
    if r.status_code != 200:
        return r.status_code, r.json()["detail"], None
    msg, usage = {"role": "assistant", "content": ""}, None
    for line in r.text.splitlines():
        if line.startswith("data: {"):
            d = json.loads(line[6:])
            assert "error" not in d, d
            delta = d["choices"][0]["delta"]
            msg["content"] += delta.get("content") or ""
            if delta.get("tool_calls"):
                msg["tool_calls"] = [{k: c[k] for k in ("id", "type", "function")} for c in delta["tool_calls"]]
            if d.get("provider_state"):
                msg["provider_state"] = d["provider_state"]
            usage = d.get("usage") or usage
    return 200, msg, usage


@pytest.mark.parametrize("name", ["openrouter", "openai", "anthropic"])
def test_cloud_tool_loop(env, cloud, name):
    sid, got = start(env, "b", "order", f"외부 모델 시험 {name}", model=cloud[name])
    assert got["model"] == {"name": cloud[name], "model": f"vendor/{name}-model", "provider": name, "external": True, "max_context": 200000}
    ask = [{"role": "system", "content": "규칙"}, {"role": "user", "content": "password=abcd1234 파일 확인"}]
    code, msg, usage = talk(env, sid, ask)
    assert code == 200, msg
    call = msg["tool_calls"][0]
    assert call["function"]["name"] == "read_file" and json.loads(call["function"]["arguments"])["path"].endswith("OrderService.java")
    assert msg["provider_state"]["provider"] == name
    code, end, usage = talk(env, sid, [*ask, msg, {"role": "tool", "tool_call_id": call["id"], "content": "1: class A"}])
    assert end["content"] == "추론 기록 유지" and usage["total_tokens"] > 0
    sent = httpx.get(f"{MOCK}/last/{name}").json()
    assert sent["auth"].endswith("mock-key") and "abcd1234" not in json.dumps(sent["body"])                             # 비밀번호는 전송 전에 가림
    b = sent["body"]
    assert {"openrouter": lambda: b["reasoning"] == {"effort": "high"} and b["provider"]["data_collection"] == "deny",
            "openai": lambda: b["store"] is False and b["reasoning"] == {"effort": "high"}, "anthropic": lambda: b["output_config"] == {"effort": "high"}}[name]()
    log = http.get("/api/external/calls", headers=env["h"]["b"]).json()[0]
    assert log["provider"] == name and log["status"] == "완료" and log["cost_usd"] > 0 and log["ref"] == sid
    assert log["id"] not in [c["id"] for c in http.get("/api/external/calls", headers=env["h"]["a"]).json()]            # 다른 사용자 기록 미표시
    assert log["id"] in [c["id"] for c in http.get("/api/external/calls", headers=env["h"]["adm"]).json()]


def test_external_gate(env, cloud, monkeypatch):
    start(env, "a", "mine", "외부 사용", code=403, model=cloud["openrouter"])                                           # 허용하지 않은 개인 폴더
    # 다른 프로젝트의 노하우는 외부 모델 작업에 미포함
    other = db.row("INSERT INTO repos(name,git_url) VALUES (%s,'x') RETURNING id", f"secret-{env['tag']}")["id"]
    db.run("INSERT INTO repo_members SELECT %s, id FROM users WHERE name=%s", other, f"b-{env['tag']}")
    db.run("INSERT INTO memories(repo_id,title,content,outcome,tsv) VALUES (%s,'기밀 암호화 모듈 교체','기밀 암호화 모듈 교체','success',to_tsvector('simple',%s))", other, " ".join(index.tokens("기밀 암호화 모듈 교체")))
    assert [r["title"] for r in start(env, "b", "order", "기밀 암호화 모듈 교체")[1]["refs"]] == ["기밀 암호화 모듈 교체"]
    sid, got = start(env, "b", "order", "기밀 암호화 모듈 교체", model=cloud["openrouter"])
    assert not got["refs"]
    assert "기밀" not in http.post("/api/search", headers=env["h"]["b"], json={"query": "기밀 암호화", "session_id": sid}).text
    # 금지 문구, 인증 오류, 하루 한도
    code, why, _ = talk(env, sid, [{"role": "user", "content": "이 문서는 대외비"}])
    assert code == 403 and "금지 문구" in why
    code, why, _ = talk(env, start(env, "b", "order", "인증 오류", model=cloud["broken"])[0], [{"role": "user", "content": "안녕"}])
    assert code == 502 and "401" in why
    monkeypatch.setitem(load(), "external", {**load()["external"], "daily_tokens_per_user": 1})
    assert talk(env, sid, [{"role": "user", "content": "안녕"}])[0] == 429
    # 내부 대화 → 외부 모델: 새 대화 필요. 작업 도중 허용 취소: 즉시 차단. 서버 설정으로 전체 차단
    local, _ = start(env, "b", "order", "내부 작업")
    start(env, "b", "order", "이어서", code=409, parent_id=local, model=cloud["openai"])
    db.run("UPDATE projects SET allow_external='{}' WHERE id=%s", env["pid"])
    assert talk(env, sid, [{"role": "user", "content": "안녕"}])[0] == 403
    db.run("UPDATE projects SET allow_external='{openai}' WHERE id=%s", env["pid"])
    monkeypatch.setitem(load(), "external", {**load()["external"], "enabled": False})
    names = [m["name"] for m in http.post("/api/workspace/resolve", headers=env["h"]["b"], json={"folder_key": "cd" * 16, "label": "x", "remotes": [str(env["src"] / "order")]}).json()["models"]]
    assert cloud["openai"] not in names and cloud["inhouse"] in names                                                  # 사내 서버는 외부 통제 대상 아님
    start(env, "b", "order", "차단", code=403, model=cloud["openai"])


def test_inhouse_and_know_how_survives_model_change(env, cloud):
    """로컬 모델 작업의 노하우를 다른 모델에 그대로 제공. 외부 모델 결과는 출처 표시."""
    sid, _ = start(env, "a", "order", "배송 추적 번호 검증 추가", ["core/OrderService.java"])
    m = finish(env, "a", sid, "core/OrderService.java", "return trackingNo;", False, "번호 형식은 숫자 12자리")
    for p in ("inhouse", "openrouter", "anthropic"):
        got = start(env, "b", "order", "배송 추적 번호 검증 수정", ["core/OrderService.java"], model=cloud[p])[1]
        assert m in [r["id"] for r in got["refs"]] and "12자리" in got["knowledge"], p
    sid, _ = start(env, "b", "order", "외부 모델 결과 저장", model=cloud["openai"])
    m = finish(env, "b", sid, "core/OrderService.java", "return x;", True)
    assert db.row("SELECT source_model FROM memories WHERE id=%s", m)["source_model"] == "vendor/openai-model"
    assert db.row("SELECT provider FROM sessions WHERE id=%s", sid)["provider"] == "openai"


# ── 이전·설정·주기 작업 ────────────────────────────────
def test_export_import_team_data(env, tmp_path):
    t, f = env["tag"], tmp_path / "k.jsonl"
    db.run("UPDATE repos SET git_aliases='{https://teamcode.internal/git/a/order.git}' WHERE id=%s", env["order"])
    knowledge.export(str(f))
    before = {k: db.row(q, env["order"])["n"] for k, q in {"사례": "SELECT count(*) AS n FROM memories WHERE repo_id=%s", "규칙": "SELECT count(*) AS n FROM rules WHERE repo_id=%s",
                                                           "모듈": "SELECT count(*) AS n FROM modules WHERE repo_id=%s"}.items()}
    assert all(before.values())
    db.run("DELETE FROM repos WHERE id = ANY(%s)", [env["order"], env["pay"]])
    db.run("DELETE FROM projects WHERE id=%s", env["pid"])
    n = knowledge.load_file(str(f), f"adm-{t}")
    r = db.row("SELECT * FROM repos WHERE name=%s", f"order-{t}")
    assert n["repo"] == 2 and n["project"] == 1 and r["git_aliases"]
    after = {k: db.row(f"SELECT count(*) AS n FROM {tb} WHERE repo_id=%s", r["id"])["n"] for k, tb in (("사례", "memories"), ("규칙", "rules"), ("모듈", "modules"))}
    assert after == before
    assert db.row("SELECT count(*) AS n FROM memories WHERE repo_id=%s AND kind='incident'", db.row("SELECT id FROM repos WHERE name=%s", f"pay-{t}")["id"])["n"] == 3
    assert team.modules([r["id"]])[1]["owners"] == [f"a-{t}"]
    # 다른 주소로 연 폴더도 같은 저장 공간
    got = http.post("/api/workspace/resolve", headers=env["h"]["b"], json={"folder_key": "ef" * 16, "label": "x", "remotes": ["https://b:pw@teamcode.internal/git/a/order"]}).json()
    assert got["store_id"] == r["id"] and got["project_id"]


def test_site_config_and_schedule():
    base = {"a": {"x": 1, "y": 2}, "b": [1]}
    assert _merge(base, {"a": {"y": 3}, "b": []}) == {"a": {"x": 1, "y": 3}, "b": []} and Cfg(base).a.x == 1
    at = lambda s: datetime.fromisoformat(f"2026-12-{s}")                                                               # noqa: E731
    assert scheduler.due(at("24T01:00"), at("25T01:05"), 1) and not scheduler.due(at("25T01:00"), at("25T23:00"), 1)
    assert not scheduler.due(at("24T10:00"), at("25T00:30"), 1) and scheduler.due(at("22T10:00"), at("25T00:30"), 1)   # 꺼져 있던 날 보충
    assert llm.pick_version("x")["provider"] == "local" and sessions.norm_url("http://t:tok@git:3000/a/b.git") == "git/a/b"
