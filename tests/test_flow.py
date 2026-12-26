"""전체 흐름 시험. 실행: scripts/dev.sh test tests/test_flow.py
주의: 시험용 DB·데이터 폴더 전용. 운영 환경 실행 금지(TEAMCODE_TEST=1 필요)."""
import hashlib
import os
import subprocess
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

if os.environ.get("TEAMCODE_TEST") != "1":
    pytest.skip("TEAMCODE_TEST=1 필요", allow_module_level=True)

from fastapi.testclient import TestClient

from teamcode import agent, db, dataset, gate, gitops, index, nightly, sandbox, verifier, worker
from teamcode.config import data_path, load
from teamcode.gateway import app

ROOT = Path(__file__).parent.parent
FIX = "주문 금액이 정확히 100,000원일 때 10% 할인이 적용되지 않음. README 규칙에 맞게 수정"
SRC = "src/main/java/com/example/order/OrderService.java"
TST = "src/test/java/com/example/order/OrderServiceTest.java"
http = TestClient(app, client=("127.0.0.1", 50000))


def sh(*cmd, cwd=None):
    return subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True).stdout


@pytest.fixture(scope="session")
def env(tmp_path_factory):
    tag, tmp = uuid.uuid4().hex[:6], tmp_path_factory.mktemp("git")
    bare = tmp / "demo.git"
    sh(str(ROOT / "samples/make-demo-repo.sh"), str(bare))
    keys = {}
    for name, role in (("dev", "user"), ("other", "user"), ("adm", "admin")):
        keys[name] = f"k-{tag}-{name}"
        db.run("INSERT INTO users(name,role,key_hash) VALUES (%s,%s,%s)", f"{name}-{tag}", role, hashlib.sha256(keys[name].encode()).hexdigest())
    name = f"demo-{tag}"
    db.run("UPDATE repos SET train_allowed=false WHERE starts_with(name, 'demo-')")   # 이전 시험의 같은 변경분과 중복 제거되는 상황 방지
    db.run("INSERT INTO repos(name,git_url,train_allowed) VALUES (%s,%s,true)", name, str(bare))
    db.run("INSERT INTO repo_members SELECT r.id,u.id FROM repos r, users u WHERE r.name=%s AND u.name IN (%s,%s)", name, f"dev-{tag}", f"adm-{tag}")
    os.symlink(data_path("m2", "java-demo"), Path(load().data_dir, "m2", name))   # 의존성: dev.sh setup 이 수집한 폴더 공유
    repo = db.row("SELECT * FROM repos WHERE name=%s", name)
    index.index_repo(repo)
    return {"repo": repo, "h": {k: {"Authorization": f"Bearer {v}"} for k, v in keys.items()}, "bare": bare, "tmp": tmp, "tag": tag}


def make_diff(env, *edits):
    repo = env["repo"]
    ws = gitops.Workspace(repo, "main", f"t-{uuid.uuid4().hex[:6]}")
    for path, old, new in edits:
        p = ws.dir / path
        if old is None:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(new)
        else:
            assert old in p.read_text()
            p.write_text(p.read_text().replace(old, new))
    d, c = ws.diff(), gitops.rev(repo, "main")
    ws.discard()
    return c, d


def failed(result):
    return [c["name"] for c in result["checks"] if c["status"] == "fail"]


def submit(env, instruction=FIX, **kw):
    r = http.post("/api/tasks", headers=env["h"]["dev"], json={"repo": env["repo"]["name"], "instruction": instruction, **kw})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def work(tid):
    t = worker.claim()
    assert t["id"] == tid
    (worker.verify_manual if t["source"] == "manual" else agent.run_task)(t)


def test_auth_and_permission(env):
    assert http.get("/v1/models").status_code == 401
    assert http.post("/api/tasks", headers=env["h"]["other"], json={"repo": env["repo"]["name"], "instruction": "권한 없는 요청"}).status_code == 404
    r = http.post("/api/search", headers=env["h"]["other"], json={"query": "할인"}).json()
    assert r == {"code": [], "memories": []}
    assert http.get("/api/admin/deployments", headers=env["h"]["dev"]).status_code == 403


def test_search(env):
    r = http.post("/api/search", headers=env["h"]["dev"], json={"query": "할인 적용 금액 discounted"}).json()["code"]
    assert any(c["symbol"] == "OrderService.discounted" for c in r[:3])
    c = http.get("/api/callers", params={"symbol": "discounted"}, headers=env["h"]["dev"]).json()
    assert {"OrderService.total", "OrderServiceTest.discountsLargeOrder"} <= {x["symbol"] for x in c}


def test_chat(env):
    h = env["h"]["dev"]
    body = {"model": "teamcode-rag", "messages": [{"role": "user", "content": "할인 규칙은?"}]}
    assert "가짜 모델" in http.post("/v1/chat/completions", headers=h, json=body).json()["choices"][0]["message"]["content"]
    r = http.post("/v1/chat/completions", headers=h, json={**body, "stream": True})
    assert r.text.rstrip().endswith("[DONE]")
    for _ in range(3):                                            # 슬롯 반환 확인 (사용자당 2건)
        assert http.post("/v1/chat/completions", headers=h, json={**body, "stream": True}).status_code == 200


def test_chat_input(env):
    """잘못된 형식은 400, 모델 서버 전용 항목과 외부 주소 첨부는 전달하지 않음."""
    from teamcode import gateway
    h, ask = env["h"]["dev"], [{"role": "user", "content": "안녕"}]
    url = {"type": "image_url", "image_url": {"url": "http://169.254.169.254/latest"}}
    for bad in ([], "x", {"messages": []}, {"messages": ["x"]}, {"messages": ask, "tools": "x"}, {"messages": ask, "session_id": 1},
                {"messages": [{"role": "user", "content": [url]}]}, {"messages": [{"role": "user", "content": [{**url, "image_url": "file:///etc/passwd"}]}]}):
        assert http.post("/v1/chat/completions", headers=h, json=bad).status_code == 400, bad
    assert http.post("/v1/chat/completions", headers=h, content=b"{").status_code == 400
    assert not {"lora", "id_slot", "grammar", "session_id"} & gateway.OPTIONS
    assert http.post("/v1/chat/completions", headers=h, json={"messages": ask, "id_slot": 1, "lora": [{"id": 0, "scale": 1}]}).status_code == 200


def test_web_headers(env, caplog):
    """화면에 들어 있는 script 만 실행 허용, API 문서 미공개, 인증 실패 기록."""
    import base64
    r = http.get("/")
    csp, body = r.headers["content-security-policy"], r.text
    code = body.split("<script>")[1].split("</script>")[0]
    assert "unsafe-inline" not in csp and base64.b64encode(hashlib.sha256(code.encode()).digest()).decode() in csp
    assert body.count("<script") == 2 and body.count('<script type="application/json" id="l10n">') == 1       # 번역표는 실행하지 않는 자료
    assert body.count("<style") == 1 and " style=" not in body and " onclick=" not in body
    assert (r.headers["cache-control"], r.headers["x-content-type-options"]) == ("no-store", "nosniff")
    assert http.get("/openapi.json").status_code == 404
    with caplog.at_level("WARNING"):
        assert http.get("/v1/models", headers={"Authorization": "Bearer wrong-key"}).status_code == 401
    assert "인증 실패" in caplog.text and "wrong-key" not in caplog.text


def test_review_only_once(env):
    from concurrent.futures import ThreadPoolExecutor
    tid = submit(env, instruction="동시에 검토하는 상황 확인")
    db.run("UPDATE tasks SET status='review', learn=false WHERE id=%s", tid)
    with ThreadPoolExecutor(4) as pool:
        codes = list(pool.map(lambda i: http.post(f"/api/tasks/{tid}/review", headers=env["h"]["dev"], json={"decision": ("approve", "reject")[i % 2]}).status_code, range(4)))
    assert sorted(codes) == [200, 409, 409, 409] and db.row("SELECT count(*) AS n FROM reviews WHERE task_id=%s", tid)["n"] == 1


def test_sandbox_isolation(env, tmp_path):
    d = data_path("work", f"t-box-{uuid.uuid4().hex[:6]}", "ws")
    r = env["repo"]
    assert sandbox.run(d, r, "id -u")[1].strip() == str(os.getuid())
    assert sandbox.run(d, r, "timeout 5 bash -c '</dev/tcp/1.1.1.1/443'")[0] != 0
    assert sandbox.run(d, r, "touch /etc/x || touch /m2/x")[0] != 0
    assert sandbox.run(d, r, "grep CapEff /proc/self/status")[1].split()[1].strip("0") == ""
    assert sandbox.run(d, r, "sleep 60", timeout=3)[0] == 124
    ws = gitops.Workspace(r, "main", "t-link")
    os.symlink("/etc", ws.dir / "evil")
    with pytest.raises(ValueError):
        ws.path("evil/passwd")
    with pytest.raises(ValueError):
        ws.path("../../x")
    ws.discard()


GOOD = (SRC, "amount > DISCOUNT_LIMIT", "amount >= DISCOUNT_LIMIT")
NEWTEST = (TST, "    @Test\n    void adds", "    @Test\n    void edge() {\n        assertEquals(90_000, service.discounted(100_000));\n    }\n\n    @Test\n    void adds")


@pytest.mark.parametrize("edits,expect", [
    ([GOOD, NEWTEST], []),
    ([(SRC, "amount * 90 / 100", "amount * 80 / 100")], ["기존 테스트"]),
    ([(SRC, "return amount;", "return amount")], ["빌드"]),
    ([(TST, "    @Test\n    void adds", "    void adds")], ["무결성"]),
    ([(SRC, "public class OrderService {", "public class OrderService {\n    public int unused(int a) {\n        return a + 1;\n    }\n")], ["신규 테스트"]),
    ([(SRC, "public class OrderService {", "public class OrderService {\n    String last;\n"),
      (SRC, "long price = discounted(amount);", "long price = discounted(amount);\n        String s = null;\n        if (amount == 10_000) {\n            last = s;\n        }\n        if (amount == 77) {\n            s.length();\n        }")], ["정적 분석"]),
], ids=["정상", "기존 테스트 깨짐", "컴파일 오류", "테스트 무력화", "미실행 코드", "널 참조"])
def test_verifier(env, edits, expect):
    c, d = make_diff(env, *edits)
    r = verifier.verify(env["repo"], c, d)
    assert failed(r) == expect, r


def test_mutation_rejects_weak_test(env):
    weak = """package com.example.order;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import java.time.LocalDate;
import org.junit.jupiter.api.Test;
class WeakTest { @Test void t() { var p = new OrderPeriod(LocalDate.MIN, LocalDate.MIN); p.days(); p.contains(LocalDate.MIN); assertNotNull(p); } }
"""
    c, d = make_diff(env, ("src/test/java/com/example/order/WeakTest.java", None, weak))
    assert failed(verifier.verify(env["repo"], c, d, "testgen", "com.example.order.OrderPeriod")) == ["테스트 품질"]


def test_mutation_accepts_nested_test(env):
    """@Nested 안쪽 클래스의 테스트만 있어도 삽입 결함 검출."""
    nested = """package com.example.order;
import static org.junit.jupiter.api.Assertions.*;
import java.time.LocalDate;
import org.junit.jupiter.api.*;
class NestedPeriodTest {
    static final LocalDate A = LocalDate.of(2026, 1, 1), B = LocalDate.of(2026, 1, 3);
    @Nested class Days {
        @Test void both() { assertEquals(3, new OrderPeriod(A, B).days()); }
        @Test void same() { assertEquals(1, new OrderPeriod(A, A).days()); }
        @Test void wrong() { assertThrows(IllegalArgumentException.class, () -> new OrderPeriod(B, A)); }
    }
    @Nested class Contains {
        @Test void edges() {
            var p = new OrderPeriod(A, B);
            assertTrue(p.contains(A) && p.contains(B));
            assertFalse(p.contains(A.minusDays(1)) || p.contains(B.plusDays(1)));
        }
    }
}
"""
    c, d = make_diff(env, ("src/test/java/com/example/order/NestedPeriodTest.java", None, nested))
    r = verifier.verify(env["repo"], c, d, "testgen", "com.example.order.OrderPeriod")
    assert failed(r) == [], r


def test_agent_to_grade_a(env):
    h, repo = env["h"]["dev"], env["repo"]
    tid = submit(env)
    work(tid)
    t = http.get(f"/api/tasks/{tid}", headers=h).json()
    assert (t["status"], t["grade"]) == ("review", "B"), t["error"] or t["verification"]
    assert http.get(f"/api/tasks/{tid}", headers=env["h"]["other"]).status_code == 404
    assert http.post(f"/api/tasks/{tid}/review", headers=h, json={"decision": "approve"}).status_code == 200
    # 개발자 병합: 변경분 적용 + 작업 번호 표시, 10일 전 날짜
    clone = env["tmp"] / "clone"
    sh("git", "clone", "-q", str(env["bare"]), str(clone))
    subprocess.run(["git", "apply", "--index", "-"], cwd=clone, input=t["patch"]["ai_diff"], text=True, check=True)
    e = {**os.environ, "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z"}
    subprocess.run(["git", "-c", "user.name=d", "-c", "user.email=d@example.invalid", "commit", "-qm", "할인 수정", "--trailer", f"AI-Task: {tid}"], cwd=clone, env=e, check=True)
    sh("git", "push", "-q", cwd=clone)
    index.index_repo(repo)
    assert nightly.collect_final(repo) == 1
    assert nightly.confirm_grades(repo) == 1
    assert nightly.make_memories(repo) == 0             # 승인 직후 이미 저장
    m = db.row("SELECT outcome, author, author_kind, lesson FROM memories WHERE task_id=%s", tid)
    assert (m["outcome"], m["author"], m["author_kind"]) == ("success", "서버 AI", "ai") and m["lesson"]
    assert db.row("SELECT grade, retained FROM tasks WHERE id=%s", tid) == {"grade": "A", "retained": 1.0}
    r = http.post("/api/search", headers=h, json={"query": "100,000원 할인 미적용"}).json()
    assert r["memories"][0]["task_id"] == tid
    out = dataset.export(str(env["tmp"] / "ds"), str(ROOT / "evals"))
    assert tid in out["tasks"] and out["sft"] >= 1


def test_revert_becomes_c(env):
    repo, clone = env["repo"], env["tmp"] / "clone"
    sha = sh("git", "rev-parse", "HEAD", cwd=clone).strip()
    sh("git", "-c", "user.name=d", "-c", "user.email=d@example.invalid", "revert", "--no-edit", sha, cwd=clone)
    sh("git", "push", "-q", cwd=clone)
    gitops.fetch(repo)
    assert nightly.retained_ratio(repo, sha) == 0.0


def test_testgen_agent(env):
    tid = submit(env, "OrderPeriod 단위 테스트 작성", kind="testgen", target="com.example.order.OrderPeriod")
    work(tid)
    t = http.get(f"/api/tasks/{tid}", headers=env["h"]["dev"]).json()
    assert t["status"] == "review", t["error"] or t["verification"]
    assert "삽입 결함 검출" in str(t["verification"])


def test_manual_verify(env):
    tid = submit(env, "직접 수정 작업", source="manual")
    c, d = make_diff(env, GOOD, NEWTEST)
    h = env["h"]
    assert http.post(f"/api/tasks/{tid}/review", headers=h["dev"], json={"decision": "approve"}).status_code == 409
    assert http.post(f"/api/tasks/{tid}/verify", headers=h["adm"], json={"diff": d, "base_commit": c}).status_code == 409
    assert http.post(f"/api/tasks/{tid}/verify", headers=h["dev"], json={"diff": d, "base_commit": c}).status_code == 202
    work(tid)
    assert db.row("SELECT status FROM tasks WHERE id=%s", tid)["status"] == "review"


def test_skill_draft(env):
    repo = env["repo"]
    uid = db.row("SELECT id FROM users WHERE name=%s", f"dev-{env['tag']}")["id"]
    for i in range(3):
        tid = f"S{env['tag']}{i}"
        db.run("""INSERT INTO tasks(id,user_id,repo_id,kind,instruction,status,grade) VALUES (%s,%s,%s,'feature',%s,'approved','A')""",
               tid, uid, repo["id"], f"조회 화면 항목 {env['tag']} 추가 {i}")
        db.run("INSERT INTO patches(task_id, ai_diff) VALUES (%s,'diff --git a/a b/a\n')", tid)
    nightly.make_memories(repo)
    assert nightly.draft_skills() >= 1                            # 이전 시험에서 쌓인 작업으로 추가 생성 가능
    s = db.row("SELECT id, status FROM skills WHERE %s = ANY(source_tasks)", f"S{env['tag']}0")
    assert s["status"] == "draft"
    assert http.post(f"/api/skills/{s['id']}/approve", headers=env["h"]["dev"]).status_code == 403
    assert http.post(f"/api/skills/{s['id']}/approve", headers=env["h"]["adm"]).status_code == 200


def test_eval_and_gate(env):
    if not db.row("SELECT 1 FROM repos WHERE name='java-demo'"):
        pytest.skip("java-demo 저장소 등록 필요 (scripts/dev.sh setup)")
    a, b = f"a-{env['tag']}", f"b-{env['tag']}"
    s = gate.run_eval(a, "base", str(ROOT / "evals"), 1, False, workers=2)
    assert s["field"]["통과율"] == s["public"]["통과율"] == 100.0
    run = db.row("INSERT INTO eval_runs(name,config) VALUES (%s,'{}') RETURNING id", b)["id"]
    db.run("INSERT INTO eval_results SELECT %s, eval_task, suite, trial, passed, seconds, '' FROM eval_results r JOIN eval_runs e ON e.id=r.run_id WHERE e.name=%s", run, a)
    assert gate.compare(a, b)["deploy"] is False                  # 향상 없음 → 보류


def test_audit_is_readonly(env):
    with pytest.raises(Exception, match="수정·삭제 금지"):
        db.run("DELETE FROM audit_logs")


def test_stop_on_repeated_error(env):
    a = agent.Agent(env["repo"], "main", "t-stop", "fix", "반복 오류 시험", None, {"lora_path": None})
    a._failed("오류 1")
    a._failed("오류 2")
    with pytest.raises(agent.Stop):
        a._failed("오류 3")
    a.ws.discard()


def test_fetch_at_the_same_time(env, monkeypatch):
    """같은 저장소의 작업이 동시에 시작해도 사본 갱신은 하나씩. Git 은 설정 파일이 잠겨 있으면 기다리지 않고 실패."""
    repo, real, running, most = env["repo"], gitops._git, [], []

    def slow(args, *a, **k):
        if "set-url" not in args:
            return real(args, *a, **k)
        running.append(1)
        most.append(len(running))
        time.sleep(0.05)
        try:
            return real(args, *a, **k)
        finally:
            running.pop()
    monkeypatch.setattr(gitops, "_git", slow)
    with ThreadPoolExecutor(4) as pool:
        assert len({f.result() for f in [pool.submit(gitops.fetch, repo) for _ in range(8)]}) == 1
    assert len(most) == 8 and max(most) == 1
