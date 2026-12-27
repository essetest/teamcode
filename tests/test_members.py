"""AI 팀원 시험: 등록·권한, 서버 실행, VS Code 근무, 외부 AI(MCP), 노하우 흐름. 실행: scripts/dev.sh test tests/test_members.py"""
import base64
import hashlib
import json
import os
import subprocess
import uuid
from pathlib import Path

import psycopg
import pytest

if os.environ.get("TEAMCODE_TEST") != "1":
    pytest.skip("TEAMCODE_TEST=1 필요", allow_module_level=True)

from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from teamcode import admin, curate, dataset, db, duty, gitops, index, knowledge, members, mcp, sessions, verifier, worker
from teamcode.config import data_path, load
from teamcode.gateway import app

ROOT = Path(__file__).parent.parent
http = TestClient(app, client=("127.0.0.1", 50000))
SRC, TST = "src/main/java/com/example/order/OrderService.java", "src/test/java/com/example/order/OrderServiceTest.java"
FIX = "주문 금액이 정확히 100,000원일 때 10% 할인이 적용되지 않음. README 규칙에 맞게 수정"
GOOD = (SRC, "amount > DISCOUNT_LIMIT", "amount >= DISCOUNT_LIMIT")
NEWTEST = (TST, "    @Test\n    void adds", "    @Test\n    void edge() {\n        assertEquals(90_000, service.discounted(100_000));\n    }\n\n    @Test\n    void adds")
BAD = (SRC, "amount * 90 / 100", "amount * 80 / 100")


def key(k):
    return {"Authorization": f"Bearer {k}"}


def post(who, path, body=None, code=200, **params):
    r = http.post(path, headers=who, json=body or {}, params={k: v for k, v in params.items() if v is not None})
    assert r.status_code == code, r.text
    return r.json()


def get(who, path, code=200, **params):
    r = http.get(path, headers=who, params=params)
    assert r.status_code == code, r.text
    return r.json()


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    """사람: 요청자 dev, 검토자 rev, 관리자 adm, 저장소 권한이 없는 out. 저장소: demo(작업용), side(dev 권한 없음)."""
    tag, tmp, h = uuid.uuid4().hex[:6], tmp_path_factory.mktemp("git"), {}
    for name, role in (("dev", "user"), ("rev", "reviewer"), ("adm", "admin"), ("out", "user")):
        db.run("INSERT INTO users(name,role,key_hash) VALUES (%s,%s,%s)", f"{name}-{tag}", role, hashlib.sha256(f"k-{tag}-{name}".encode()).hexdigest())
        h[name] = key(f"k-{tag}-{name}")
    pid, out = db.row("INSERT INTO projects(name) VALUES (%s) RETURNING id", f"p-{tag}")["id"], {}
    for r in ("demo", "side"):
        subprocess.run([str(ROOT / "samples/make-demo-repo.sh"), str(tmp / f"{r}.git")], check=True, capture_output=True)
        out[r] = db.row("INSERT INTO repos(name,git_url,project_id) VALUES (%s,%s,%s) RETURNING *", f"{r}-{tag}", str(tmp / f"{r}.git"), pid)
        for u in ("rev", "adm", *(("dev",) if r == "demo" else ())):
            db.run("INSERT INTO repo_members SELECT %s, id FROM users WHERE name=%s", out[r]["id"], f"{u}-{tag}")
    os.symlink(data_path("m2", "java-demo"), Path(load().data_dir, "m2", out["demo"]["name"]))
    index.index_repo(out["demo"])
    return {"tag": tag, "h": h, "pid": pid, **out, "n": 0}


def member(env, runner, sponsor="dev", **kw):
    env["n"] += 1
    if runner == "mcp":
        kw = {"provider": "local", **kw}
    r = post(env["h"]["adm"], "/api/members", {"name": f"AI{env['n']}-{env['tag']}", "runner": runner, "sponsor": f"{sponsor}-{env['tag']}", "repos": [env["demo"]["name"]], **kw}, 201)
    return {**r, "h": key(r["key"]) if r["key"] else None}


def assign(env, m, text=FIX, code=201, **kw):
    return post(env["h"]["dev"], "/api/tasks", {"repo": env["demo"]["name"], "instruction": text, "assignee": m and m["name"], **kw}, code).get("id")


def diff_of(env, *edits, commit="main"):
    ws = gitops.Workspace(env["demo"], commit, f"t-{uuid.uuid4().hex[:6]}")
    for path, old, new in edits:
        p = ws.dir / path
        assert old in p.read_text()
        p.write_text(p.read_text().replace(old, new))
    d = ws.diff()
    ws.discard()
    return d


def work(tid):
    t = worker.claim()
    assert t and t["id"] == tid
    worker.process(t)
    return db.row("SELECT * FROM tasks WHERE id=%s", tid)


def fake(monkeypatch, ok, detail="기존 테스트 실패"):
    """검증 자체는 test_flow 에서 확인하므로 흐름 시험에서는 결과만 지정."""
    monkeypatch.setattr(verifier, "verify", lambda *a, **k: {"passed": ok, "checks": [{"name": "기존 테스트", "status": "pass" if ok else "fail", "detail": "" if ok else detail}]})


# ── 등록과 권한 ────────────────────────────────────────
def test_register(env):
    adm, tag = env["h"]["adm"], env["tag"]
    body = {"name": f"새AI-{tag}", "runner": "vscode", "sponsor": f"dev-{tag}", "repos": [env["demo"]["name"]]}
    post(env["h"]["dev"], "/api/members", body, 403)
    assert "책임자" in post(adm, "/api/members", {**body, "sponsor": "없는사람"}, 409)["detail"]
    assert "권한이 없음" in post(adm, "/api/members", {**body, "repos": [env["side"]["name"]]}, 409)["detail"]      # 책임자가 볼 수 없는 저장소
    assert "등록되지 않은 모델" in post(adm, "/api/members", {**body, "model": "없는모델"}, 409)["detail"]
    assert "등록되지 않은 AI 연결" in post(adm, "/api/members", {**body, "runner": "mcp", "provider": "nowhere"}, 409)["detail"]
    assert "서비스 지정 필요" in post(adm, "/api/members", {**body, "runner": "mcp"}, 409)["detail"]       # 전달처를 모르는 상태로는 등록 불가
    post(adm, "/api/members", {**body, "name": "띄어 쓴 이름"}, 409)
    assert not db.row("SELECT 1 FROM users WHERE name=%s", body["name"])                     # 거절된 등록은 흔적이 남지 않음
    m = post(adm, "/api/members", body, 201)
    assert m["key"].startswith("ak-") and post(adm, "/api/members", body, 409)
    ai = key(m["key"])
    assert get(ai, "/api/me") == {"name": body["name"], "role": "user", "kind": "ai", "runner": "vscode", "about": "", "sponsor": f"dev-{tag}"}
    post(adm, "/api/members", {**body, "name": f"또-{tag}", "sponsor": body["name"]}, 409)     # AI 는 책임자가 될 수 없음
    assert member(env, "server")["key"] is None
    with pytest.raises(Exception, match="users_kind"):                                       # DB 에서도 AI 의 역할 상승 차단
        db.run("UPDATE users SET role='admin' WHERE id=%s", m["id"])
    k = post(adm, f"/api/members/{m['id']}", {"action": "key"})["key"]                        # 키를 다시 발급하면 이전 키 무효
    assert http.get("/api/me", headers=ai).status_code == 401 and get(key(k), "/api/me")
    # 책임자는 중지만 가능, 다른 사람은 불가
    post(env["h"]["dev"], f"/api/members/{m['id']}", {"action": "edit", "about": "x"}, 403)
    post(env["h"]["rev"], f"/api/members/{m['id']}", {"action": "off"}, 403)
    post(env["h"]["dev"], f"/api/members/{m['id']}", {"action": "off"})
    assert http.get("/api/me", headers=key(k)).status_code == 401


def test_only_allowed_functions(env):
    """허용 목록에 없는 기능은 새로 생겨도 AI 가 사용할 수 없음. 전체 경로를 하나씩 확인."""
    keys = {r: member(env, r)["h"] for r in ("vscode", "mcp")}
    paths = [(m, r.path) for r in app.routes if isinstance(r, APIRoute) for m in r.methods if r.path not in ("/", "/healthz")]
    assert len(paths) > 40 and all(a in {f"{m} {p}" for m, p in paths} for v in members.ALLOWED.values() for a in v)
    for runner, h in keys.items():
        for method, path in paths:
            r = http.request(method, path.replace("{mid}", "1").replace("{rid}", "1").replace("{sid}", "1").replace("{tid}", "T1").replace("{link}", "1").replace("{action}", "approve"), headers=h, json={})
            if f"{method} {path}" not in members.ALLOWED[runner]:
                assert r.status_code == 403, (runner, method, path, r.status_code)
    for bad in ("POST /api/tasks", "POST /api/tasks/{tid}/review", "POST /api/rules/{rid}/{action}", "POST /api/memories/{mid}", "DELETE /api/memories/{mid}", "POST /api/members"):
        assert bad not in members.ALLOWED["vscode"] | members.ALLOWED["mcp"]


def test_permission_follows_sponsor(env):
    m, demo, dev = member(env, "vscode"), env["demo"], f"dev-{env['tag']}"
    names = lambda: [r["name"] for r in get(m["h"], "/api/repos")]                            # noqa: E731
    assert names() == [demo["name"]]
    db.run("INSERT INTO repo_members VALUES (%s,%s)", env["side"]["id"], m["id"])              # 책임자에게 없는 권한은 직접 넣어도 무효
    assert names() == [demo["name"]]
    db.run("DELETE FROM repo_members WHERE repo_id=%s AND user_id=(SELECT id FROM users WHERE name=%s)", demo["id"], dev)
    assert names() == []
    db.run("INSERT INTO repo_members SELECT %s, id FROM users WHERE name=%s", demo["id"], dev)
    db.run("UPDATE users SET active=false WHERE name=%s", dev)
    assert http.get("/api/me", headers=m["h"]).status_code == 401
    db.run("UPDATE users SET active=true WHERE name=%s", dev)
    # 등록되지 않은 폴더에서는 작업 불가 (개인 보관함을 만들지 않음)
    post(m["h"], "/api/workspace/resolve", {"folder_key": "a" * 32, "label": "x", "remotes": []}, 403)


def test_owner_must_be_human(env, capsys):
    m = member(env, "vscode")
    admin.module_set(type("A", (), {"repo": env["demo"]["name"], "name": "order", "paths": ["src/"], "owners": [m["name"], f"rev-{env['tag']}"]}))
    assert "AI 팀원 제외" in capsys.readouterr().out
    assert [r["name"] for r in db.rows("SELECT u.name FROM module_owners o JOIN users u ON u.id=o.user_id JOIN modules x ON x.id=o.module_id WHERE x.repo_id=%s", env["demo"]["id"])] == [f"rev-{env['tag']}"]


# ── 서버 실행 ──────────────────────────────────────────
def test_server_member(env):
    """서버 팀원: 역할 전달 → 실제 검증 → 검토 → 노하우 → 사람이 참고."""
    m, dev = member(env, "server", about="경계값 확인 담당"), env["h"]["dev"]
    post(dev, "/api/memories", {"store_id": env["demo"]["id"], "title": FIX, "text": "할인 기준은 README 의 '이상' 표현을 확인. 비교식은 >= 사용", "outcome": "success", "paths": [SRC]}, 201)
    tid = assign(env, m)
    t = work(tid)
    assert (t["status"], t["model_version"]) == ("review", "base"), t["error"]
    assert "경계값 확인 담당" in db.row("SELECT message FROM steps WHERE task_id=%s AND seq=1", tid)["message"]["content"]
    d = get(dev, f"/api/tasks/{tid}")
    assert d["assignee"] == m["name"] and d["used"][0]["author_kind"] == "human"             # 사람이 쓴 노하우를 AI 가 참고
    post(dev, f"/api/tasks/{tid}/review", {"decision": "approve"})
    mem = db.row("SELECT id, author, author_kind, outcome, lesson FROM memories WHERE task_id=%s", tid)
    assert (mem["author"], mem["author_kind"], mem["outcome"]) == (m["name"], "ai", "success") and mem["lesson"]       # 승인 직후 저장·요약
    sid = f"S{uuid.uuid4()}"
    s = post(dev, "/api/sessions", {"id": sid, "store_id": env["demo"]["id"], "instruction": FIX}, 201)
    assert {"id": mem["id"], "by": m["name"], "ai": True}.items() <= next(r for r in s["refs"] if r["id"] == mem["id"]).items()    # AI 의 노하우를 사람이 참고
    ev = [{"seq": 0, "type": "feedback", "data": {"good": True}}]
    post(dev, f"/api/sessions/{sid}/events", {"events": ev})
    post(dev, f"/api/sessions/{sid}/close")
    f = get(dev, "/api/flow")
    cell = {(u["만든 쪽"], u["쓴 쪽"]): u for u in f["참고"]}
    assert cell["사람", "AI"]["성공"] >= 1 and cell["AI", "사람"]["성공"] >= 1
    assert f["만든 노하우"]["AI"]["성공"] >= 1 and f["만든 노하우"]["사람"]["성공"] >= 1


def test_unassigned_and_paused(env):
    """담당 없는 작업은 기존과 같이 서버 AI 가 처리. 중지된 팀원의 작업은 실패로 정리하고 노하우로 남기지 않음."""
    m, dev = member(env, "server"), env["h"]["dev"]
    a, b = assign(env, m), assign(env, None)
    db.run("UPDATE users SET active=false WHERE id=%s", m["id"])
    assert worker.claim()["id"] == b and worker.claim() is None
    db.run("UPDATE tasks SET status='rejected', learn=false WHERE id=%s", b)
    assert get(dev, f"/api/tasks/{b}")["assignee"] == "서버 AI"
    post(env["h"]["adm"], f"/api/members/{m['id']}", {"action": "off"})
    t = get(dev, f"/api/tasks/{a}")
    assert t["status"] == "failed" and "중지" in t["error"] and duty.learn(a) is None
    assert "중지된" in post(dev, "/api/tasks", {"repo": env["demo"]["name"], "instruction": FIX, "assignee": m["name"]}, 403)["detail"]
    post(dev, "/api/tasks", {"repo": env["demo"]["name"], "instruction": FIX, "assignee": "없는AI"}, 404)


# ── VS Code 근무 ───────────────────────────────────────
def test_vscode_duty(env, monkeypatch):
    m, dev = member(env, "vscode", about="주문 담당"), env["h"]["dev"]
    ai, demo = m["h"], env["demo"]
    assert post(ai, "/api/duty/claim") is None
    tid = assign(env, m)
    assert worker.claim() is None                                                          # 제출 전에는 서버가 가져가지 않음
    cfg = get(ai, "/api/client/config")
    assert "근무 상태" in cfg["system"] and "주문 담당" in cfg["system"] and "근무 상태" not in get(dev, "/api/client/config")["system"]
    assert "Answer language: English" in get({**dev, "X-TeamCode-Lang": "en"}, "/api/client/config")["system"].splitlines()[-1]
    r = post(ai, "/api/workspace/resolve", {"folder_key": "b" * 32, "label": "demo", "remotes": [demo["git_url"]]})
    assert r["store_id"] == demo["id"] and [x["name"] for x in r["models"]] == ["base"]
    t = post(ai, "/api/duty/claim", store_id=demo["id"])
    assert t["id"] == tid and t["base_commit"] == gitops.rev(demo, "main") and post(ai, "/api/duty/claim") is None
    assert worker.recover() == 0 and db.row("SELECT status FROM tasks WHERE id=%s", tid)["status"] == "running"        # 서버를 다시 켜도 유지
    # 대화: 작업 번호 필수, 결과 판정은 하지 않음
    sid = f"S{uuid.uuid4()}"
    body = {"id": sid, "store_id": demo["id"], "instruction": t["instruction"], "base_commit": t["base_commit"]}
    post(ai, "/api/sessions", body, 403)
    s = post(ai, "/api/sessions", {**body, "task_id": tid}, 201)
    assert s["refs"] and s["model"]["name"] == "base"
    chat = {"model": "teamcode-code", "messages": [{"role": "user", "content": "x"}]}
    assert http.post("/v1/chat/completions", headers=ai, json=chat).status_code == 403
    assert http.post("/v1/chat/completions", headers=ai, json={**chat, "session_id": sid}).status_code == 200
    post(ai, f"/api/sessions/{sid}/before-edit", {"path": SRC, "change": "x"})
    post(ai, f"/api/sessions/{sid}/events", {"events": [{"seq": 0, "type": "error", "data": {"message": "모델 오류"}}]})
    c = post(ai, f"/api/sessions/{sid}/close")
    assert (c["outcome"], c["memory"]) == ("unrated", None)
    # 제출: 적용할 수 없는 변경분은 횟수를 쓰지 않고 거절
    assert "적용할 수 없는" in post(ai, f"/api/duty/{tid}/submit", {"diff": diff_of(env, GOOD).replace("DISCOUNT_LIMIT", "없는이름")}, 409)["detail"]
    assert "변경분 없음" in post(ai, f"/api/duty/{tid}/submit", {"diff": "설명만 있음"}, 409)["detail"]
    fake(monkeypatch, False, "OrderServiceTest 실패")
    assert post(ai, f"/api/duty/{tid}/submit", {"diff": diff_of(env, BAD), "summary": "첫 시도"}, 202)["round"] == 1
    post(ai, f"/api/duty/{tid}/submit", {"diff": diff_of(env, BAD)}, 409)                     # 검증 중 중복 제출 불가
    assert http.post("/v1/chat/completions", headers=ai, json={**chat, "session_id": sid}).status_code == 403         # 제출 후 모델 사용 불가
    t = work(tid)
    assert (t["status"], t["submitted"]) == ("running", False) and t["lease_until"]
    assert "OrderServiceTest 실패" in post(ai, f"/api/duty/{tid}/renew")["feedback"]
    assert not db.row("SELECT 1 FROM memories WHERE task_id=%s", tid)                         # 재수정 중에는 노하우로 남기지 않음
    monkeypatch.undo()                                                                      # 두 번째는 실제 빌드·테스트로 검증
    post(ai, f"/api/duty/{tid}/submit", {"diff": diff_of(env, GOOD, NEWTEST), "summary": "비교식 수정, 경계값 테스트 추가"}, 202)
    t = work(tid)
    assert (t["status"], t["rounds"], t["feedback"]) == ("review", 2, None), t["error"]
    assert set(db.row("SELECT memory_ids FROM sessions WHERE id=%s", sid)["memory_ids"]) <= set(t["memory_ids"])       # 대화에서 받은 노하우도 작업에 기록
    assert get(dev, f"/api/tasks/{tid}")["patch"]["ai_diff"].count("diff --git") == 2
    post(ai, f"/api/tasks/{tid}/review", {"decision": "approve"}, 403)                        # 본인 작업 승인 불가
    post(dev, f"/api/tasks/{tid}/review", {"decision": "reject", "reason": "테스트 이름을 한글로"})
    mem = db.row("SELECT * FROM memories WHERE task_id=%s", tid)
    assert mem["outcome"] == "failure" and "반려: 테스트 이름을 한글로" in mem["content"] and mem["author"] == m["name"]


def test_rounds_and_other_member(env, monkeypatch):
    a, b = member(env, "vscode"), member(env, "vscode")
    tid = assign(env, a, "할인율 계산 위치 정리")
    assert post(b["h"], "/api/duty/claim", task_id=tid) is None                             # 다른 팀원의 작업은 확보 불가
    assert db.row("SELECT status FROM tasks WHERE id=%s", tid)["status"] == "queued"
    get(b["h"], f"/api/tasks/{tid}", 404)
    post(a["h"], "/api/duty/claim")
    post(b["h"], f"/api/duty/{tid}/submit", {"diff": diff_of(env, GOOD)}, 404)
    fake(monkeypatch, False)
    for n in range(3):
        post(a["h"], f"/api/duty/{tid}/submit", {"diff": diff_of(env, BAD), "summary": f"시도 {n}"}, 202)
        t = work(tid)
        assert t["status"] == ("failed" if n == 2 else "running")
    mem = db.row("SELECT outcome, content FROM memories WHERE task_id=%s", tid)
    assert mem["outcome"] == "failure" and "기존 테스트" in mem["content"]                      # 횟수를 다 쓰면 실패 노하우로 저장


def test_lost_and_release(env):
    m = member(env, "vscode")
    tid = assign(env, m, "연결이 끊기는 작업")
    for n in range(3):
        assert post(m["h"], "/api/duty/claim")["id"] == tid
        db.run("UPDATE tasks SET lease_until=now() - interval '1 second' WHERE id=%s", tid)
        duty.expire()
        t = db.row("SELECT status, learn, lost FROM tasks WHERE id=%s", tid)
        assert (t["status"], t["lost"]) == ("failed" if n == 2 else "queued", n + 1)
    assert not t["learn"] and duty.learn(tid) is None                                        # 프로그램 문제는 노하우가 아님
    tid = assign(env, m, "해결할 수 없는 작업")
    post(m["h"], "/api/duty/claim")
    assert post(m["h"], f"/api/duty/{tid}/release", {"reason": "VS Code 종료"})["status"] == "queued"
    post(m["h"], "/api/duty/claim")
    assert post(m["h"], f"/api/duty/{tid}/release", {"reason": "외부 서버 명세가 없어 진행 불가", "retry": False})["status"] == "failed"
    assert "외부 서버 명세가 없어" in db.row("SELECT content FROM memories WHERE task_id=%s", tid)["content"]


def test_cancel(env):
    m, dev = member(env, "vscode", sponsor="rev"), env["h"]["dev"]
    tid = assign(env, m)
    post(m["h"], "/api/duty/claim")
    post(env["h"]["out"], f"/api/tasks/{tid}/cancel", None, 404)
    assert get(dev, f"/api/tasks/{tid}")["can_cancel"]
    post(dev, f"/api/tasks/{tid}/cancel")
    post(m["h"], f"/api/duty/{tid}/submit", {"diff": diff_of(env, GOOD)}, 409)                # 취소된 작업은 제출 불가
    post(dev, f"/api/tasks/{tid}/cancel", None, 409)
    assert not db.row("SELECT 1 FROM memories WHERE task_id=%s", tid)


# ── AI 가 쓴 노하우와 규칙 ─────────────────────────────
def test_ai_note_needs_human(env):
    m, dev, sid = member(env, "vscode"), env["h"]["dev"], env["demo"]["id"]
    note = {"store_id": sid, "title": "배송비 무료 기준 확인", "text": "배송비 무료 기준은 할인 후 금액으로 비교해야 함", "outcome": "failure", "paths": [SRC]}
    n = post(m["h"], "/api/memories", note, 201)
    assert n["status"] == "사람 확인 대기" and post(m["h"], "/api/memories", note, 201)["id"] == n["id"]                 # 같은 내용은 1건만
    q = "배송비 무료 기준 할인 후 금액 비교"
    assert n["id"] not in [x["id"] for x in sessions.find_knowledge(q, sid, [sid])] + [x["id"] for x in sessions.past_failures(sid, [SRC], limit=99)]
    assert n["id"] not in [x["id"] for x in get(dev, "/api/memories")] + [x["id"] for x in get(dev, "/api/memories", retired=True)]
    row = next(x for x in get(dev, "/api/memories", flagged=True) if x["id"] == n["id"])
    assert row["flag_names"] == ["AI가 쓴 노하우"] and row["author"] == m["name"] and get(dev, "/api/flow")["확인 대기"] >= 1
    post(m["h"], f"/api/memories/{n['id']}", {"action": "keep"}, 403)                         # AI 스스로 확정 불가
    post(dev, f"/api/memories/{n['id']}", {"action": "keep"})                                 # 책임자가 확인
    assert n["id"] in [x["id"] for x in sessions.find_knowledge(q, sid, [sid])]
    # 규칙은 항상 승인 대기
    r = post(m["h"], "/api/rules", {"scope": "repo", "target": sid, "text": "금액 비교는 경계값 테스트 필수"}, 201)
    assert r["status"] == "draft"
    assert post(env["h"]["rev"], f"/api/rules/{r['id']}/approve", {"text": None})["status"] == "active"


def test_human_failure_name_hidden(env):
    """사람의 실패 사례는 다른 사람에게 이름을 표시하지 않음. AI 는 항상 표시."""
    post(env["h"]["dev"], "/api/memories", {"store_id": env["demo"]["id"], "title": "숨김 확인용 실패", "text": "실패한 방법 기록", "outcome": "failure"}, 201)
    find = lambda who: next(x for x in get(env["h"][who], "/api/memories") if x["title"] == "숨김 확인용 실패")        # noqa: E731
    assert find("rev")["author"] is None and find("rev")["author_kind"] == "human" and find("dev")["author"] == f"dev-{env['tag']}"


def test_people_count_excludes_ai(env):
    """규칙 후보 판단의 '도움을 받은 사람 수'에 AI 는 포함하지 않음."""
    mid, m = index.add_memory(env["demo"]["id"], "집계 시험", "집계 시험", author="x"), member(env, "server")
    tid = assign(env, m)
    db.run("UPDATE tasks SET status='approved', memory_ids=%s, learn=false WHERE id=%s", [mid], tid)
    assert db.row(curate.HELP, [mid]) == {"id": mid, "ok": 1, "n": 1, "people": 0}


# ── 외부 AI (MCP) ──────────────────────────────────────
def rpc(who, method, params=None, code=200, headers=None, rid=1):
    r = http.post("/mcp", headers={**who, **(headers or {})}, json={"jsonrpc": "2.0", "method": method, "params": params or {}, **({"id": rid} if rid is not None else {})})
    assert r.status_code == code, r.text
    return r.json() if r.content else None


def tool(who, name, code=200, **args):
    r = rpc(who, "tools/call", {"name": name, "arguments": args}, code)["result"]
    return r["content"][0]["text"], r["isError"]


PV, CAP = "io.modelcontextprotocol/protocolVersion", "io.modelcontextprotocol/clientCapabilities"


def test_mcp_protocol(env):
    m, dev = member(env, "mcp", model="시험모델")["h"], env["h"]["dev"]
    assert http.post("/mcp", json={}).status_code == 401 and http.post("/mcp", json={}).headers["www-authenticate"] == "Bearer"
    assert http.post("/mcp", headers=dev, json={}).status_code == 403                         # 사람 키로는 사용 불가
    assert http.get("/mcp", headers=m).status_code == 405
    rpc(m, "ping", code=403, headers={"Origin": "https://evil.example"})
    # 이전 판
    r = rpc(m, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}})["result"]
    assert r["protocolVersion"] == "2025-06-18" and "승인 규칙" in r["instructions"]
    assert rpc(m, "initialize", {"protocolVersion": "1999-01-01"})["result"]["protocolVersion"] == "2025-11-25"
    assert rpc(m, "notifications/initialized", code=202, rid=None) is None
    assert rpc(m, "ping")["result"] == {}
    old = {"MCP-Protocol-Version": "2025-06-18"}
    names = [t["name"] for t in rpc(m, "tools/list", headers=old)["result"]["tools"]]
    assert names == list(mcp.TOOLS) and rpc(m, "resources/list", headers=old)["error"]["code"] == -32601
    # 2026-07-28
    meta = {"_meta": {PV: "2026-07-28", CAP: {}}}
    new = lambda method, name=None, v="2026-07-28": {"MCP-Protocol-Version": v, "Mcp-Method": method, **({"Mcp-Name": name} if name else {})}      # noqa: E731
    d = rpc(m, "server/discover", meta, headers=new("server/discover"))["result"]
    assert d["resultType"] == "complete" and "2026-07-28" in d["supportedVersions"] and d["_meta"]["io.modelcontextprotocol/serverInfo"]["name"] == "teamcode"
    assert rpc(m, "tools/list", meta, headers=new("tools/list"))["result"]["cacheScope"] == "private"
    call = {**meta, "name": "my_tasks", "arguments": {}}
    assert rpc(m, "tools/call", call, headers=new("tools/call", "my_tasks"))["result"]["isError"] is False
    enc = "=?base64?" + base64.b64encode(b"my_tasks").decode() + "?="
    assert rpc(m, "tools/call", call, headers=new("tools/call", enc))["result"]["resultType"] == "complete"
    for method, params, head, code, err in (
            ("tools/call", call, new("tools/call", "read_file"), 400, -32020), ("tools/list", meta, new("ping"), 400, -32020), ("tools/list", meta, {}, 400, -32020),
            ("tools/list", {"_meta": {PV: "2099-01-01", CAP: {}}}, new("tools/list", v="2099-01-01"), 400, -32022),
            ("tools/list", {"_meta": {PV: "2026-07-28"}}, new("tools/list"), 400, -32602), ("tools/list", {}, new("tools/list"), 400, -32602), ("resources/list", meta, new("resources/list"), 404, -32601)):
        assert rpc(m, method, params, code, head)["error"]["code"] == err, (method, params)
    assert rpc(m, "tools/call", {"name": "없는도구"})["error"]["code"] == -32602
    assert http.post("/mcp", headers=m, content=b"{").json()["error"]["code"] == -32700
    assert http.post("/mcp", headers=m, json=[]).json()["error"]["code"] == -32600


def test_mcp_work(env, monkeypatch):
    """외부 AI: 서버의 작업 사본을 고쳐서 제출. 중간 실패 후 재제출, 승인까지."""
    monkeypatch.setattr(mcp, "WAIT", 1)
    m, dev = member(env, "mcp", model="시험모델", about="주문 담당"), env["h"]["dev"]
    ai = m["h"]
    assert tool(ai, "my_tasks") == ("맡은 작업 없음", False) and tool(ai, "start_task") == ("대기 중인 작업 없음", False)
    assert tool(ai, "submit_work", summary="x")[1]
    tid = assign(env, m)
    assert f"{tid} [대기]" in tool(ai, "my_tasks")[0]
    text, bad = tool(ai, "start_task")
    assert not bad and tid in text and "맡은 역할: 주문 담당" in text and "<노하우>" in text and gitops.rev(env["demo"], "main") in text
    assert tid in tool(ai, "start_task")[0]                                                 # 다시 호출하면 이어서 진행
    assert db.row("SELECT memory_ids FROM tasks WHERE id=%s", tid)["memory_ids"]
    assert SRC in tool(ai, "list_files", filter="OrderService")[0]
    assert "6:" in tool(ai, "read_file", path=SRC)[0] and "DISCOUNT_LIMIT" in tool(ai, "search_code", query="discount_limit")[0]
    assert "파일 없음" in tool(ai, "read_file", path="없음.java")[0] and tool(ai, "read_file", path="../../etc/passwd")[1] and tool(ai, "read_file", path=".env")[1]
    assert "필수 값" in tool(ai, "read_file")[0] and "알 수 없는 값" in tool(ai, "read_file", path=SRC, x="1")[0] and "형식" in tool(ai, "read_file", path=SRC, start="1")[0]
    assert "일치 0건" in tool(ai, "edit_file", path=SRC, old="없는 내용", new="x")[0]
    text, bad = tool(ai, "edit_file", path=SRC, old="amount * 90 / 100", new="amount * 80 / 100")
    assert not bad and "과거 실패·결함 기록" in text                                            # 처음 고칠 때 과거 실패 안내
    assert "amount * 80" in tool(ai, "read_file", path=SRC)[0]
    assert "할인" in tool(ai, "search_knowledge", query="할인 기준 비교식")[0]
    fake(monkeypatch, False, "8만원으로 계산됨")
    assert "1/3회" in tool(ai, "submit_work", summary="시도")[0]
    assert "검증 대기" in tool(ai, "task_status", task_id=tid)[0] and tool(ai, "edit_file", path=SRC, old="a", new="b")[1]
    assert work(tid)["status"] == "running"
    assert "8만원으로 계산됨" in tool(ai, "task_status", task_id=tid)[0]
    tool(ai, "edit_file", path=SRC, old="amount * 80 / 100", new="amount * 90 / 100")
    tool(ai, "edit_file", path=SRC, old=GOOD[1], new=GOOD[2])
    assert not tool(ai, "edit_file", path=TST, old=NEWTEST[1], new=NEWTEST[2])[1]
    monkeypatch.undo()
    monkeypatch.setattr(mcp, "WAIT", 1)
    assert "2/3회" in tool(ai, "submit_work", summary="비교식 수정")[0]
    t = work(tid)
    assert (t["status"], t["model_version"]) == ("review", "시험모델"), t["error"]
    post(dev, f"/api/tasks/{tid}/review", {"decision": "approve", "reason": "좋음"})
    assert "승인" in tool(ai, "task_status", task_id=tid)[0] and "좋음" in tool(ai, "task_status", task_id=tid)[0]
    mem = db.row("SELECT author, author_kind, source_model, paths FROM memories WHERE task_id=%s", tid)
    assert (mem["author"], mem["author_kind"], mem["source_model"]) == (m["name"], "ai", "시험모델") and SRC in mem["paths"]
    # 내려받은 폴더에서 만든 변경분, 새 파일·삭제, 노하우와 규칙 제안
    tid = assign(env, m, "README 정리")
    tool(ai, "start_task", task_id=tid)
    assert not tool(ai, "write_file", path="docs/안내.md", content="한글 문서\n")[1] and not tool(ai, "delete_file", path="README.md")[1]
    d = duty.draft_diff(db.row("SELECT * FROM tasks WHERE id=%s", tid))
    assert "deleted file" in d and "docs/안내.md" in d and "docs/안내.md" in tool(ai, "list_files")[0] and "README.md" not in tool(ai, "list_files")[0]
    assert "제출 완료" in tool(ai, "submit_work", summary="변경분", diff=diff_of(env, GOOD))[0]
    fake(monkeypatch, True)
    assert work(tid)["status"] == "review" and db.row("SELECT ai_diff FROM patches WHERE task_id=%s", tid)["ai_diff"].count("diff --git") == 1
    text, bad = tool(ai, "share_knowledge", repo=env["demo"]["name"], title="MCP 제안", text="경계값 테스트를 먼저 작성", outcome="success")
    assert not bad and "사람이 확인" in text and "담당자가 승인" in tool(ai, "propose_rule", repo=env["demo"]["name"], text="경계값 테스트 필수로 작성")[0]
    assert tool(ai, "share_knowledge", repo=env["side"]["name"], title="xx", text="xxxxx", outcome="success")[1]
    # 유형 제한과 포기
    tid = assign(env, m, "테스트 추가 요청", kind="testgen", target="com.example.order.OrderPeriod")
    tool(ai, "start_task")
    assert "src/test" in tool(ai, "write_file", path=SRC, content="x")[0] and "src/test" in tool(ai, "submit_work", summary="x", diff=diff_of(env, GOOD))[0]
    assert not tool(ai, "give_up", reason="대상 클래스가 없음")[1]
    assert db.row("SELECT outcome FROM memories WHERE task_id=%s", tid)["outcome"] == "failure"


def test_mcp_external(env, monkeypatch):
    """외부 서비스 모델: 허용한 프로젝트만, 가림 → 금지 문구·한도 확인 → 기록."""
    dev, demo = env["h"]["dev"], env["demo"]
    monkeypatch.setitem(load(), "external", type(load())({**load()["external"], "enabled": True}))
    m = member(env, "mcp", provider="anthropic", model="외부모델")
    ai = m["h"]
    assert "작업 불가" in post(dev, "/api/tasks", {"repo": demo["name"], "instruction": FIX, "assignee": m["name"]}, 403)["detail"]
    assert "접근 권한 없음" in tool(ai, "list_files", repo=demo["name"])[0]
    db.run("UPDATE projects SET allow_external='{anthropic}' WHERE id=%s", env["pid"])
    tid = assign(env, m, "비밀번호 처리 확인")
    monkeypatch.setattr(mcp, "_read", lambda *a: 'String password = "hunter2-9x";\nint a = 1;\n')
    n = db.row("SELECT count(*) AS n FROM external_calls WHERE user_id=%s", m["id"])["n"]
    tool(ai, "start_task")
    text = tool(ai, "read_file", path=SRC)[0]
    assert "hunter2" not in text and "[가림]" in text
    assert "가림" in tool(ai, "write_file", path=SRC, content='String password = "[가림]";\n')[0]            # 가린 표시가 코드로 들어가는 상황 차단
    assert not tool(ai, "edit_file", path=SRC, old="int a = 1;", new="int a = 2;")[1]
    assert "hunter2-9x" in db.row("SELECT draft FROM tasks WHERE id=%s", tid)["draft"][SRC]                    # 다른 줄의 원래 값은 유지
    calls = [c for c in get(dev, "/api/external/calls") if c["user"] == m["name"]]                             # 책임자가 확인 가능
    assert len(calls) - n >= 4 and "hunter2" not in json.dumps(calls, ensure_ascii=False) and {c["ref"] for c in calls[:3]} == {tid}
    assert not [c for c in get(env["h"]["rev"], "/api/external/calls") if c["user"] == m["name"]]
    monkeypatch.setattr(mcp, "_read", lambda *a: "// 대외비 문서\n")
    assert tool(ai, "read_file", path=SRC) == (tool(ai, "read_file", path=SRC)[0], True) and "대외비 문서" not in tool(ai, "read_file", path=SRC)[0]
    monkeypatch.setitem(load(), "external", type(load())({**load()["external"], "daily_tokens_per_user": 1}))
    assert "한도" in tool(ai, "my_tasks")[0]
    assert m["id"] in dataset._outside_members()                                             # 외부 모델의 결과는 학습에서 제외
    # 허용을 끄면 바로 차단
    db.run("UPDATE projects SET allow_external='{}' WHERE id=%s", env["pid"])
    monkeypatch.setitem(load(), "external", type(load())({**load()["external"], "daily_tokens_per_user": 0}))
    assert tool(ai, "read_file", path=SRC)[1] and tool(ai, "submit_work", summary="x", task_id=tid)[1]
    post(dev, f"/api/tasks/{tid}/cancel")


# ── 관리 ───────────────────────────────────────────────
def test_list_and_privacy(env):
    m = member(env, "vscode")
    rows = {r["name"]: r for r in get(env["h"]["dev"], "/api/members")}
    assert rows[m["name"]]["sponsor"] == f"dev-{env['tag']}" and rows[m["name"]]["tasks"]["waiting"] == 0
    assert "tasks" not in rows[f"rev-{env['tag']}"] and f"out-{env['tag']}" not in rows             # 사람은 개인별 건수를 집계하지 않음
    assert all(r["repos"] == [env["demo"]["name"]] for r in rows.values())                       # 본인이 볼 수 없는 저장소 이름 제외
    assert f"out-{env['tag']}" in {r["name"] for r in get(env["h"]["adm"], "/api/members")}
    assert get(env["h"]["out"], "/api/members") == []


def test_export_keeps_author(env, tmp_path):
    f = tmp_path / "k.jsonl"
    knowledge.export(str(f))
    rows = [json.loads(x) for x in f.read_text().splitlines()]
    mems = [r for r in rows if r["kind"] == "memory" and r["repo"] == env["demo"]["name"]]
    assert {"ai", "human"} <= {r["author_kind"] for r in mems} and all("task_id" not in r for r in rows if r["kind"] == "session")
    one = {**next(r for r in mems if r["author_kind"] == "ai"), "title": "이전 시험", "session_id": None, "task_id": None, "ref": None}
    assert knowledge._memory(one, env["side"]["id"]) == 1
    assert db.row("SELECT author, author_kind FROM memories WHERE repo_id=%s", env["side"]["id"]) == {"author": one["author"], "author_kind": "ai"}
    old = {k: v for k, v in one.items() if k not in ("author", "author_kind")} | {"title": "0.0.5 파일"}                # 이전 판에서 만든 파일도 등록 가능
    assert knowledge._memory(old, env["side"]["id"]) == 1


def test_off_with_sponsor_and_rollback(env, capsys):
    tag = env["tag"]
    db.run("INSERT INTO users(name,role,key_hash) VALUES (%s,'user',%s)", f"tmp-{tag}", uuid.uuid4().hex)
    db.run("INSERT INTO repo_members SELECT %s, id FROM users WHERE name=%s", env["demo"]["id"], f"tmp-{tag}")
    a, b = member(env, "vscode", sponsor="tmp"), member(env, "vscode")
    admin.user_off(type("A", (), {"name": f"tmp-{tag}"}))
    assert a["name"] in capsys.readouterr().out and not db.row("SELECT active FROM users WHERE id=%s", a["id"])["active"]
    tid = assign(env, b)
    admin.ai_off_all(None)
    assert not db.row("SELECT 1 FROM users WHERE kind='ai' AND active") and db.row("SELECT status FROM tasks WHERE id=%s", tid)["status"] == "failed"


def test_delete(env):
    """삭제: 접속·목록·권한에서 제거, 기록과 노하우는 유지, 같은 이름으로 다시 등록 가능."""
    adm, tag, demo = env["h"]["adm"], env["tag"], env["demo"]
    m = member(env, "mcp")
    tid = assign(env, m)
    mid = db.row("INSERT INTO memories(repo_id,title,content,author,author_kind,tsv) VALUES (%s,'t','c',%s,'ai','') RETURNING id", demo["id"], m["name"])["id"]
    post(env["h"]["dev"], f"/api/members/{m['id']}", {"action": "delete"}, 403)                      # 책임자는 중지만 가능
    kept = post(adm, f"/api/members/{m['id']}", {"action": "delete"})["kept"]
    assert kept == f"{m['name']} #{m['id']}"
    get(m["h"], "/api/me", 401)
    assert m["name"] not in str(get(adm, "/api/members")) and kept not in str(get(adm, "/api/members"))
    t = get(env["h"]["dev"], f"/api/tasks/{tid}")
    assert t["status"] == "failed" and t["assignee"] == kept and "삭제" in t["error"]
    assert db.row("SELECT author FROM memories WHERE id=%s", mid)["author"] == kept
    for action in ("delete", "on", "key"):
        post(adm, f"/api/members/{m['id']}", {"action": action}, 404)
    again = post(adm, "/api/members", {"name": m["name"], "runner": "server", "sponsor": f"dev-{tag}", "repos": [demo["name"]]}, 201)
    now = next(x for x in get(adm, "/api/members") if x["name"] == m["name"])
    assert now["id"] == again["id"] and now["made"] == 0 and not any(now["tasks"].values())
    with pytest.raises(psycopg.errors.CheckViolation):                                               # 이전 판으로 되돌려도 다시 켤 수 없음
        db.run("UPDATE users SET active=true WHERE id=%s", m["id"])


def test_delete_person(env):
    adm, tag, demo = env["h"]["adm"], env["tag"], env["demo"]

    def person(name, role="user"):
        r = post(adm, "/api/people", {"name": f"{name}-{tag}", "role": role, "repos": [demo["name"]]}, 201)
        return {**r, "h": key(r["key"])}
    a, b = person("lee"), person("park", "admin")
    me = next(x["id"] for x in get(adm, "/api/members") if x["name"] == f"adm-{tag}")
    post(adm, f"/api/people/{me}", {"action": "delete"}, 409)                                        # 본인
    post(a["h"], f"/api/people/{b['id']}", {"action": "delete"}, 403)
    ai = member(env, "vscode", sponsor="lee")
    r = http.post(f"/api/people/{a['id']}", headers=adm, json={"action": "delete"})                  # 맡은 AI 의 처리 방법 필요
    assert r.status_code == 409 and ai["name"] in r.text
    post(adm, f"/api/people/{a['id']}", {"action": "delete", "sponsor": a["name"]}, 409)             # 삭제할 사람에게 넘길 수 없음
    get(a["h"], "/api/me")                                                                           # 거절되면 아무것도 바뀌지 않음
    get(ai["h"], "/api/me")
    out = post(adm, f"/api/people/{a['id']}", {"action": "delete", "sponsor": b["name"]})
    assert out["moved"] == [ai["name"]] and out["ai"] == []
    get(a["h"], "/api/me", 401)
    assert get(ai["h"], "/api/me")["sponsor"] == b["name"]
    assert not db.row("SELECT 1 FROM repo_members WHERE user_id=%s", a["id"])
    post(adm, f"/api/people/{a['id']}", {"action": "on"}, 404)
    out = post(adm, f"/api/people/{b['id']}", {"action": "delete", "with_ai": True})
    assert out["ai"] == [ai["name"]]
    get(ai["h"], "/api/me", 401)
    get(b["h"], "/api/me", 401)
    assert person("lee")["id"] != a["id"]
    assert db.row("SELECT detail FROM audit_logs WHERE action='user.delete' AND target=%s", b["name"])["detail"]["ai"] == [ai["name"]]


def test_delete_last_admin(env):
    """명령으로도 마지막 관리자는 삭제 불가."""
    admins = [r["id"] for r in db.rows("SELECT id FROM users WHERE kind='human' AND role='admin' AND active")]
    one = next(x for x in get(env["h"]["adm"], "/api/members") if x["name"] == f"adm-{env['tag']}")
    db.run("UPDATE users SET active=false WHERE id = ANY(%s) AND id<>%s", admins, one["id"])
    try:
        with pytest.raises(ValueError, match="마지막 관리자"):
            members.change_person("admin-cli", one["id"], "delete", with_ai=True)
    finally:
        db.run("UPDATE users SET active=true WHERE id = ANY(%s)", admins)
