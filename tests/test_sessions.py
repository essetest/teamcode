"""VS Code 작업 기록·노하우 시험. 실행: scripts/dev.sh test tests/test_sessions.py"""
import hashlib
import json
import os
import subprocess
import uuid
from pathlib import Path

import pytest

if os.environ.get("TEAMCODE_TEST") != "1":
    pytest.skip("TEAMCODE_TEST=1 필요", allow_module_level=True)

from fastapi.testclient import TestClient

from teamcode import dataset, db, gitops, index, knowledge, llm, nightly, sessions
from teamcode.gateway import app

ROOT = Path(__file__).parent.parent
SRC = "src/main/java/com/example/order/OrderService.java"
DIFF = f"--- a/{SRC}\n+++ b/{SRC}\n@@ -1 +1 @@\n-        return amount > DISCOUNT_LIMIT ? a : b;\n+        return amount >= DISCOUNT_LIMIT ? amount * 90 / 100 : amount;\n"
http = TestClient(app, client=("127.0.0.1", 50000))


@pytest.fixture(scope="module")
def env():
    tag, h = uuid.uuid4().hex[:8], {}
    for name, role in (("a", "user"), ("b", "user"), ("adm", "admin")):
        key = f"k-{tag}-{name}"
        db.run("INSERT INTO users(name,role,key_hash) VALUES (%s,%s,%s)", f"{name}-{tag}", role, hashlib.sha256(key.encode()).hexdigest())
        h[name] = {"Authorization": f"Bearer {key}"}
    return {"tag": tag, "h": h}


def folder(env, who="a", key=None, remotes=()):
    r = http.post("/api/workspace/resolve", headers=env["h"][who],
                  json={"folder_key": key or hashlib.sha256(env["tag"].encode()).hexdigest()[:32], "label": "주문", "remotes": list(remotes)})
    assert r.status_code == 200, r.text
    return r.json()


def work(env, store, text, events, who="a", parent=None):
    sid = f"S{uuid.uuid4()}"
    r = http.post("/api/sessions", headers=env["h"][who], json={"id": sid, "store_id": store, "instruction": text, "parent_id": parent, "files": [SRC]})
    assert r.status_code == 201, r.text
    body = {"events": [{"seq": i, "type": t, "data": d} for i, (t, d) in enumerate(events)]}
    assert http.post(f"/api/sessions/{sid}/events", headers=env["h"][who], json=body).json()["saved"] == len(events)
    assert http.post(f"/api/sessions/{sid}/events", headers=env["h"][who], json=body).json()["saved"] == 0      # 재전송 중복 없음
    return sid, r.json(), http.post(f"/api/sessions/{sid}/close", headers=env["h"][who]).json()


EDIT = ("edit", {"edit_id": "e1", "path": SRC, "diff": DIFF})
YES, NO = ("decision", {"edit_id": "e1", "accepted": True}), ("decision", {"edit_id": "e1", "accepted": False, "reason": "상수를 바꾸면 다른 화면이 깨짐"})


@pytest.mark.parametrize("events,expect", [
    ([EDIT, YES], "success"),
    ([EDIT, NO], "failure"),
    ([EDIT, YES, ("command", {"command": "mvn test", "exit_code": 1, "output": "FAIL"})], "failure"),
    ([EDIT, YES, ("command", {"command": "mvn test", "exit_code": 1}), ("command", {"command": "mvn test", "exit_code": 0})], "success"),
    ([EDIT, YES, ("command", {"command": "mvn test", "exit_code": 1}), ("edit", {"edit_id": "e2"}), ("decision", {"edit_id": "e2", "accepted": True})], "success"),
    ([EDIT, YES, ("command", {"command": "cd app && grep -r test src", "exit_code": 1})], "success"),
    ([EDIT, YES, ("undo", {})], "failure"),
    ([EDIT, NO, ("feedback", {"good": True})], "success"),
    ([("error", {"message": "단계 초과"})], "failure"),
    ([("error", {"message": "서버 응답 502: 모델 서버 확인 필요"})], "unrated"),
    ([("answer", {"text": "설명"})], "unrated"),
    ([("answer", {"text": "설명"}), ("feedback", {"good": False, "note": "틀림"})], "failure"),
    ([("command", {"command": "x", "denied": True}), ("answer", {"text": "설명"})], "unrated"),
])
def test_judge(events, expect):
    assert sessions.judge([{"type": t, "data": d} for t, d in events])[0] == expect


def test_norm_url():
    same = {sessions.norm_url(u) for u in ("https://git.corp/team/app.git", "git@git.corp:team/app.git", "ssh://git@git.corp:2222/team/app", "https://user:pw@GIT.corp/team/app/")}
    assert same == {"git.corp/team/app"}
    assert sessions.norm_url("C:\\src\\app") == "C:/src/app"
    assert sessions.norm_url("file:///srv/git/app.git") == sessions.norm_url("/srv/git/app.git")


def test_failure_then_success_is_reused(env):
    store = folder(env)["store_id"]
    bad, first, out = work(env, store, "할인 기준 금액 경계값 오류 수정", [EDIT, NO])
    assert first["refs"] == [] and out["outcome"] == "failure" and out["memory"]
    _, second, out2 = work(env, store, "할인 기준 금액 오류 다시 수정", [EDIT, YES], parent=bad)
    assert [r["outcome"] for r in second["refs"]] == ["failure"]                       # 실패 경험을 다음 지시에 제공
    assert "반복 금지" in second["knowledge"] and "다른 화면이 깨짐" in second["knowledge"]
    assert out2["outcome"] == "success"
    _, third, _ = work(env, store, "할인 금액 기준 확인", [("answer", {"text": "x"})])
    assert {r["outcome"] for r in third["refs"]} == {"success", "failure"}
    assert all("교훈:" in r["lesson"] for r in third["refs"])                             # 모델 요약까지 저장
    assert work(env, store, "로그인 화면 글꼴 변경", [("answer", {"text": "x"})])[1]["refs"] == []   # 무관한 사례 미제공


def test_late_undo_turns_success_into_failure(env):
    store = folder(env)["store_id"]
    sid, _, out = work(env, store, "배송비 계산식 정리", [EDIT, YES])
    assert out["outcome"] == "success"
    http.post(f"/api/sessions/{sid}/events", headers=env["h"]["a"], json={"events": [{"seq": 50, "type": "undo", "data": {"reason": "금액 틀림"}}]})
    again = http.post(f"/api/sessions/{sid}/close", headers=env["h"]["a"]).json()
    assert again["outcome"] == "failure" and again["memory"] == out["memory"]
    m = db.row("SELECT outcome, content FROM memories WHERE id=%s", out["memory"])
    assert m["outcome"] == "failure" and "금액 틀림" in m["content"]


def test_private_folder_isolation(env):
    a = folder(env)["store_id"]
    b = folder(env, "b")["store_id"]                    # 같은 폴더 열쇠라도 사용자별 분리
    assert a != b
    assert http.get("/api/memories", params={"store_id": a}, headers=env["h"]["b"]).status_code == 404
    sid = f"S{uuid.uuid4()}"
    assert http.post("/api/sessions", headers=env["h"]["b"], json={"id": sid, "store_id": a, "instruction": "x"}).status_code == 404
    assert work(env, b, "할인 기준 금액 경계값 오류 수정", [("answer", {"text": "x"})], "b")[1]["refs"] == []
    mine = http.get("/api/memories", params={"store_id": a}, headers=env["h"]["a"]).json()
    assert http.delete(f"/api/memories/{mine[0]['id']}", headers=env["h"]["b"]).status_code == 404
    assert "folder-" not in str(http.get("/api/repos", headers=env["h"]["a"]).json())


def test_secrets_are_masked(env):
    sid, _, _ = work(env, folder(env)["store_id"], "접속 오류 password=SuperSecret99", [("command", {"command": "x", "exit_code": 1, "output": "api_key=ABCDEF123456"}), ("feedback", {"good": False})])
    saved = str(db.row("SELECT instruction FROM sessions WHERE id=%s", sid)) + str(db.rows("SELECT data FROM session_events WHERE session_id=%s", sid)) \
        + str(db.row("SELECT * FROM memories WHERE session_id=%s", sid))
    assert "SuperSecret99" not in saved and "ABCDEF123456" not in saved


def test_new_model_inherits(env, monkeypatch, tmp_path):
    """모델 이름·임베딩 모델이 바뀌어도 이전 노하우 제공. 새 서버(빈 DB)로도 이전 가능."""
    store, seen = folder(env)["store_id"], {}
    v = db.row("INSERT INTO model_versions(name, base_model) VALUES (%s,'new-model-9b') RETURNING *", f"new-{env['tag']}")
    monkeypatch.setattr(llm, "pick_version", lambda k: v)
    real = llm.chat
    monkeypatch.setattr(llm, "chat", lambda m, ver, **k: (seen.setdefault("v", ver["name"]), real(m, ver, **k))[1])
    sid, got, _ = work(env, store, "할인 기준 금액 오류 재발 확인", [EDIT, YES])
    assert {"success", "failure"} <= {r["outcome"] for r in got["refs"]}
    assert db.row("SELECT base_model FROM sessions WHERE id=%s", sid)["base_model"] == "new-model-9b"
    assert seen["v"] == v["name"]

    file = tmp_path / "노하우.jsonl"
    n = knowledge.export(str(file))
    assert n["memory"] and n["session"] and oct(file.stat().st_mode)[-3:] == "600"
    again = knowledge.load_file(str(file), f"a-{env['tag']}")
    assert again["memory"] == again["session"] == 0                                     # 같은 DB 재등록 시 중복 없음
    before = db.rows("SELECT id, content FROM memories WHERE repo_id=%s ORDER BY content", store)
    db.run("DELETE FROM repos WHERE id=%s", store)                                      # 새 서버 상황 재현
    back = knowledge.load_file(str(file), f"a-{env['tag']}")
    assert back["memory"] == len(before) and back["session"] >= len(before)
    new = folder(env)["store_id"]
    assert [r["content"] for r in db.rows("SELECT content FROM memories WHERE repo_id=%s ORDER BY content", new)] == [r["content"] for r in before]
    assert {"success", "failure"} <= {r["outcome"] for r in work(env, new, "할인 기준 금액 오류", [("answer", {"text": "x"})])[1]["refs"]}


def test_reembed_after_embedding_model_change(env, monkeypatch):
    old = db.row("SELECT count(*) AS n FROM memories")["n"]
    monkeypatch.setattr(llm, "embed", lambda t: [[1.0] + [0.0] * 767 for _ in t])
    assert index.reembed(768) >= old
    assert db.row("SELECT vector_dims(embedding) AS d FROM memories LIMIT 1")["d"] == 768
    monkeypatch.undo()
    index.reembed(1024)
    assert db.row("SELECT count(*) AS n FROM memories WHERE embedding IS NULL")["n"] == 0


def test_registered_repo_learns(env, tmp_path):
    """등록 저장소: 유지된 수락분 → A등급 → 학습 데이터. 직전 실패는 비교 학습에 사용."""
    git = lambda *a, cwd=None: subprocess.run(["git", "-c", "user.name=d", "-c", "user.email=d@example.invalid", *a], cwd=cwd, check=True, capture_output=True)   # noqa: E731
    bare, clone, name = tmp_path / "x.git", tmp_path / "c", f"reg-{env['tag']}"
    subprocess.run([str(ROOT / "samples/make-demo-repo.sh"), str(bare)], check=True, capture_output=True)
    db.run("INSERT INTO repos(name,git_url,train_allowed) VALUES (%s,%s,true)", name, str(bare))
    db.run("INSERT INTO repo_members SELECT r.id,u.id FROM repos r, users u WHERE r.name=%s AND u.name=%s", name, f"a-{env['tag']}")
    f = folder(env, key="ab" * 16, remotes=[f"file://{bare}"])
    assert f["repo"] == name
    uniq = DIFF.replace("90 / 100", f"90 / 100 + {int(env['tag'][:6], 16)}")
    e = ("edit", {"edit_id": "e1", "path": SRC, "diff": uniq})
    bad, _, _ = work(env, f["store_id"], "할인 수정", [EDIT, NO])
    msgs = [("message", {"role": r, "content": c}) for r, c in (("system", "s"), ("user", "할인 다시"), ("assistant", "완료"))]
    ok, _, _ = work(env, f["store_id"], "할인 다시", [*msgs, e, YES], parent=bad)
    git("clone", "-q", str(bare), str(clone))
    p = clone / SRC
    p.write_text(p.read_text() + uniq.split("\n+")[-1])
    git("commit", "-qam", "x", cwd=clone)
    git("push", "-q", cwd=clone)
    repo = db.row("SELECT * FROM repos WHERE name=%s", name)
    gitops.fetch(repo)
    db.run("UPDATE sessions SET closed_at=now()-interval '10 days' WHERE id=%s", ok)
    assert sessions.confirm(repo) == 1
    dataset.export(str(tmp_path / "ds"), str(ROOT / "evals"))
    rows = lambda n: {r["id"]: r for r in map(json.loads, (tmp_path / "ds" / n).read_text().splitlines())}          # noqa: E731
    assert rows("sft.jsonl")[ok]["tools"] and rows("sft.jsonl")[ok]["messages"][-1]["content"] == "완료"
    assert ">= DISCOUNT_LIMIT" in rows("dpo.jsonl")[ok]["rejected"][0]["content"]
    text = knowledge.handover(f"next-{env['tag']}", "next-model", str(tmp_path / "ds2"), str(ROOT / "evals"))
    assert "next-model" in text and db.row("SELECT lora_path FROM model_versions WHERE name=%s", f"next-{env['tag']}")["lora_path"] is None


def test_folder_link_and_failed_task_memory(env, tmp_path):
    uid = db.row("SELECT id FROM users WHERE name=%s", f"a-{env['tag']}")["id"]
    repo = db.row("SELECT * FROM repos WHERE name=%s", f"reg-{env['tag']}")
    f = folder(env, key="cd" * 16)["store_id"]
    work(env, f, "정산 화면 합계 오류", [EDIT, YES])
    assert knowledge.link(f, repo["name"]) == 1
    assert db.row("SELECT 1 FROM memories WHERE repo_id=%s AND title='정산 화면 합계 오류'", repo["id"])
    tid = f"F{env['tag']}"
    db.run("INSERT INTO tasks(id,user_id,repo_id,kind,instruction,status,grade,error) VALUES (%s,%s,%s,'fix','위임 실패 작업','failed','C','동일 오류 3회 반복')", tid, uid, repo["id"])
    assert nightly.make_memories(repo) == 1
    assert db.row("SELECT outcome FROM memories WHERE task_id=%s", tid)["outcome"] == "failure"
