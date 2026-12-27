"""0.0.4 시험: 수정 직전 과거 실패, 기록 다시 가림, 검색 품질. 실행: scripts/dev.sh test tests/test_caution.py"""
import json
import os
import uuid

import pytest

if os.environ.get("TEAMCODE_TEST") != "1":
    pytest.skip("TEAMCODE_TEST=1 필요", allow_module_level=True)

from test_team import cloud, env, finish, http, start  # noqa: F401  (env, cloud: 공용 준비 단계)

from teamcode import curate, db, sessions, team
from teamcode.config import load


# ── 0.0.4: 수정 직전 과거 실패 ──────────────────────────
def before(env, who, sid, path, change=""):
    return http.post(f"/api/sessions/{sid}/before-edit", headers=env["h"][who], json={"path": path, "change": change})


@pytest.fixture
def failed(env):
    """지시에는 나오지 않는 파일의 실패 사례 1건."""
    sid, _ = start(env, "a", "order", f"정산 마감 순서 조정 {uuid.uuid4().hex[:6]}")
    finish(env, "a", sid, "batch/Job.java", "void run() { closeFirst(); }", False)
    mid = db.row("SELECT id FROM memories WHERE session_id=%s", sid)["id"]
    yield mid
    db.run("DELETE FROM memories WHERE id=%s", mid)


def test_before_edit(env, failed):
    sid, got = start(env, "b", "order", "로그 문구 다듬기")
    assert not got["refs"]                                                                       # 지시문만으로는 찾지 못함
    r = before(env, "b", sid, "batch/Job.java").json()
    assert [x["id"] for x in r["refs"]] == [failed] and "반복 금지" in r["text"] and "closeFirst" in r["text"]
    s = db.row("SELECT memory_ids, edit_memory_ids FROM sessions WHERE id=%s", sid)
    assert s["memory_ids"] == [failed] == s["edit_memory_ids"]
    assert not before(env, "b", sid, "batch/Job.java").json()["refs"]                            # 같은 사례는 작업당 1회
    assert before(env, "b", sid, "batch/Other.java").json() == {"text": "", "refs": [], "rules": 0}
    assert before(env, "x", sid, "batch/Job.java").status_code == 404                            # 남의 작업
    assert curate.effect(90, [env["order"]])["수정 직전 제공"]["작업"] >= 1


def test_before_edit_rules_and_incident(env, failed):
    rid = db.row("INSERT INTO rules(scope,module_id,text,status,created_by) VALUES ('module',%s,'배치 작업은 실행 잠금 필수','active','t') RETURNING id", env["batch"])["id"]
    db.run("INSERT INTO memories(repo_id,kind,ref,title,content,outcome,lesson,paths,tsv) VALUES (%s,'incident',%s,'중복 실행 장애','증상: 두 번 실행','success','교훈: 잠금 확인','{Job.java}',to_tsvector('simple','x'))",
           env["order"], uuid.uuid4().hex)
    sid, _ = start(env, "b", "order", "로그 문구 다듬기")
    db.run("UPDATE sessions SET rule_ids='{}' WHERE id=%s", sid)                                   # 분량 초과로 시작 때 빠진 상황
    r = before(env, "b", sid, "batch/Job.java").json()
    assert r["rules"] == 1 and "실행 잠금 필수" in r["text"] and any(x["kind"] == "incident" for x in r["refs"])   # 대장에 파일 이름만 적힌 결함
    assert db.row("SELECT rule_ids FROM sessions WHERE id=%s", sid)["rule_ids"] == [rid]
    db.run("DELETE FROM rules WHERE id=%s", rid)


def test_before_edit_withheld(env, failed, monkeypatch):
    monkeypatch.setitem(load(), "knowledge", {**load()["knowledge"], "measure_percent": 100})
    sid, _ = start(env, "b", "order", "로그 문구 다듬기")
    assert not before(env, "b", sid, "batch/Job.java").json()["refs"]
    s = db.row("SELECT memory_ids, withheld_ids FROM sessions WHERE id=%s", sid)
    assert not s["memory_ids"] and failed in s["withheld_ids"]
    monkeypatch.setitem(load(), "knowledge", {**load()["knowledge"], "measure_percent": 0})        # 한 번 정한 묶음은 유지
    assert not before(env, "b", sid, "batch/Job.java").json()["refs"]
    r = http.post("/api/impact", headers=env["h"]["b"], json={"store_id": env["order"], "symbols": ["Job.run"], "session_id": sid}).json()
    assert r["past"] == []


def test_before_edit_external(env, failed, cloud):
    sid, _ = start(env, "b", "order", "로그 문구 다듬기", model=cloud["openai"])
    db.run("UPDATE projects SET allow_external='{}' WHERE id=%s", env["pid"])                      # 작업 도중 허용 취소
    assert before(env, "b", sid, "batch/Job.java").json()["text"] == ""


def test_impact_past_by_symbol(env, failed):
    """0.0.3 결함: AI 가 메서드 이름만 전달하면 과거 실패가 항상 빈 값."""
    ask = lambda s: http.post("/api/impact", headers=env["h"]["b"], json={"store_id": env["order"], "symbols": [s]}).json()      # noqa: E731
    for s in ("Job.run", "run", "Job#run()"):
        assert failed in [m["id"] for m in ask(s)["past"]], s
    assert ask("Job.none")["past"] == [] and ask("Other.run")["past"] == []


def test_agent_gets_past_failures(env, failed):
    """맡긴 작업(서버 에이전트)도 처음 고치는 파일에서 1회 전달."""
    from types import SimpleNamespace

    from teamcode.agent import Agent
    from teamcode.gitops import Workspace, fetch
    repo = db.row("SELECT * FROM repos WHERE id=%s", env["order"])
    ws = Workspace(repo, fetch(repo), f"t-{uuid.uuid4().hex[:8]}")
    a = SimpleNamespace(ws=ws, kind="fix", checked=set(), refused=set(), ctx={"ref": "t"}, repo=repo, allow=lambda *x: None, before_edit=lambda p, c: sessions.caution_text(p, sessions.past_failures(repo["id"], [p], c)))
    a._write, a._caution = (lambda *x: Agent._write(a, *x)), (lambda *x: Agent._caution(a, *x))
    a._secure, a._syntax = (lambda *x: Agent._secure(a, *x)), (lambda *x: Agent._syntax(a, *x))
    try:
        assert "closeFirst" in Agent.t_edit_file(a, "batch/Job.java", "run() { }", "run() { a(); }")
        assert Agent.t_edit_file(a, "/batch/../batch/Job.java", "a();", "b();") == "수정 완료"
        assert Agent.t_write_file(a, "batch/New.java", "class New {}") == "저장 완료"
    finally:
        ws.discard()


# ── 0.0.4: 가림과 검색 품질 ─────────────────────────────
def test_audit_masked(env, failed):
    key = "gh" "p_" + "aB3dE5gH7jK9mN1pQ3sT5vW7yZ9bC1dF3hJ5"
    assert http.post(f"/api/memories/{failed}", headers=env["h"]["adm"], json={"action": "lesson", "lesson": f"교훈: {key} 사용"}).status_code == 200
    r = team.propose({"id": 0, "name": "t", "role": "admin"}, [env["order"]], "repo", env["order"], "접속 규칙 확인", None)
    team.decide({"id": 0, "name": "t", "role": "admin"}, [env["order"]], r["id"], "approve", f"접속은 password={key[4:]} 로")
    logs = json.dumps(db.rows("SELECT target, detail FROM audit_logs ORDER BY id DESC LIMIT 10"), ensure_ascii=False)
    assert "[가림" in logs and key[4:] not in logs
    db.run("DELETE FROM rules WHERE id=%s", r["id"])


def test_remask(env):
    from teamcode import remask
    key = "aB3dE5gH7jK9mN1pQ3sT5vW7yZ9bC1dF3hJ5"
    mid = db.row("INSERT INTO memories(repo_id,title,content,tsv) VALUES (%s,'옛 기록',%s,to_tsvector('simple',%s)) RETURNING id", env["order"], "gh" "p_" + key, key.lower())["id"]
    assert remask.main(False)["memories"] >= 1 and key in db.row("SELECT content FROM memories WHERE id=%s", mid)["content"]
    remask.main(True)
    m = db.row("SELECT content, tsv::text AS tsv, embedding IS NOT NULL AS v FROM memories WHERE id=%s", mid)
    assert key not in m["content"] and key.lower() not in m["tsv"] and m["v"] and remask.main(False)["memories"] == 0
    db.run("DELETE FROM memories WHERE id=%s", mid)


def test_search_eval(env, tmp_path):
    from teamcode import searcheval
    n = db.row("SELECT count(*) AS n FROM repos")["n"]
    r = searcheval.run("evals/search.yaml")
    for v in (*r["결과"].values(), *r["비교: 키워드만"].values()):                                   # 이보다 나빠지면 검색 코드 변경 재검토
        assert v["정답 포함률 % (같은말)"] == 100 and v["정답 포함률 %"] >= 60 and v["무관 사례 제공률 %"] <= 25
    assert db.row("SELECT count(*) AS n FROM repos")["n"] == n                                    # 임시 공간 삭제
    assert searcheval.compare(r, r)[0]
    worse = json.loads(json.dumps(r))
    worse["결과"]["AI 검색 도구"]["정답 포함률 %"] -= 10
    assert not searcheval.compare(r, worse)[0]
    f = tmp_path / "team.yaml"
    mid = db.row("SELECT id FROM memories WHERE repo_id=%s AND NOT retired LIMIT 1", env["order"])["id"]
    f.write_text(f"repo: order-{env['tag']}\nqueries:\n  - {{q: 쿠폰 유효기간, expect: [{mid}]}}\n")
    assert searcheval.run(str(f))["질문 수"] == 1 and db.row("SELECT 1 FROM memories WHERE id=%s", mid)
    f.write_text(f"repo: order-{env['tag']}\nqueries:\n  - {{q: 쿠폰, expect: [999999999]}}\n")
    with pytest.raises(ValueError, match="사례 번호"):
        searcheval.run(str(f))
