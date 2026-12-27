"""pom.xml 이 없는 저장소에서 시작하는 작업, 작업 기록에 남는 글자, Maven 부품 자동 갱신. 실행: scripts/dev.sh test tests/test_starter.py"""
import json
import os
import subprocess
import uuid

import pytest

if os.environ.get("TEAMCODE_TEST") != "1":
    pytest.skip("TEAMCODE_TEST=1 필요", allow_module_level=True)

from teamcode import agent, db, gitops, repos, verifier, worker

SRC, TST = "src/main/java/com/example/Text.java", "src/test/java/com/example/TextTest.java"
CODE = r'''package com.example;

public final class Text {
    private Text() {
    }

    public static boolean unsafe(String value) {
        return value.contains("..") || value.contains("\u0000");
    }
}
'''
TEST5 = r'''package com.example;

import static org.junit.jupiter.api.Assertions.*;
import org.junit.jupiter.api.Test;

class TextTest {
    @Test
    void finds() {
        assertTrue(Text.unsafe("a\u0000b"));
        assertTrue(Text.unsafe("../a"));
        assertFalse(Text.unsafe("a"));
    }
}
'''
TEST4 = TEST5.replace("static org.junit.jupiter.api.Assertions.*", "static org.junit.Assert.*").replace("org.junit.jupiter.api.Test", "org.junit.Test") \
    .replace("class TextTest", "public class TextTest").replace("    void finds", "    public void finds")
OTHER = verifier.starter_pom(17).replace("5.14.1", "5.9.2")          # 서버에 없는 버전


def git(*args, cwd):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    tag = uuid.uuid4().hex[:6]
    work, bare = tmp_path / "work", tmp_path / "empty.git"
    work.mkdir()
    (work / "README.md").write_text("# empty\n")
    git("init", "-q", "-b", "main", cwd=work)
    git("add", "-A", cwd=work)
    git("commit", "-qm", "first", cwd=work)
    git("clone", "-q", "--bare", str(work), str(bare), cwd=tmp_path)
    git("remote", "add", "origin", str(bare), cwd=work)
    uid = db.row("INSERT INTO users(name,role,key_hash) VALUES (%s,'user',%s) RETURNING id", f"st-{tag}", tag * 5)["id"]
    r = db.row("INSERT INTO repos(name,git_url,jdk) VALUES (%s,%s,17) RETURNING *", f"empty-{tag}", str(bare))
    db.run("INSERT INTO repo_members(repo_id,user_id) VALUES (%s,%s)", r["id"], uid)
    yield {**r, "uid": uid, "work": work}
    db.run("UPDATE repos SET archived=true, sync='ready' WHERE id=%s", r["id"])


def task(repo) -> str:
    tid = f"st-{uuid.uuid4().hex[:8]}"
    db.run("INSERT INTO tasks(id,user_id,repo_id,kind,instruction,status) VALUES (%s,%s,%s,'feature','문자열 검사 기능 추가','queued')", tid, repo["uid"], repo["id"])
    return tid


def script(monkeypatch, *calls):
    """정해진 순서로 도구를 호출하는 모델. 모델이 받은 대화를 반환."""
    seen, todo = [], iter(calls)

    def chat(messages, *a, **kw):
        seen[:] = messages
        name, args = next(todo)
        return {"role": "assistant", "content": "", "tool_calls": [{"id": "c", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}
    monkeypatch.setattr(agent.llm, "chat", chat)
    return seen


def write(path, content):
    return "write_file", {"path": path, "content": content}


def run(tid) -> dict:
    agent.run_task(db.row("SELECT * FROM tasks WHERE id=%s", tid))
    return db.row("SELECT t.*, p.ai_diff, v.checks FROM tasks t LEFT JOIN patches p ON p.task_id=t.id LEFT JOIN verifications v ON v.task_id=t.id WHERE t.id=%s", tid)


@pytest.mark.parametrize("pom,test", [(verifier.starter_pom(17), TEST5),
                                      (verifier.starter_pom(17).replace("org.junit.jupiter", "junit").replace("junit-jupiter", "junit").replace("5.14.1", "4.13.2"), TEST4)])
def test_empty_repo(monkeypatch, repo, pom, test):
    """빈 저장소: 없는 버전을 쓰면 가능한 구성을 알려 주고, 기본 구성으로 바꾸면 부품을 받은 적이 없어도 검증 통과."""
    tid = task(repo)
    seen = script(monkeypatch, write("pom.xml", OTHER), write(SRC, CODE), write(TST, test), ("run_tests", {}), write("pom.xml", pom), ("run_build", {}), ("run_tests", {}),
                  ("finish", {"summary": "끝\0 " + r'"\u0000"' + " \ud800"}))
    t = run(tid)
    assert "<기본구성>" in seen[1]["content"] and "<maven.compiler.release>17<" in seen[1]["content"]
    told = [m["content"] for m in seen if m["role"] == "tool"]
    assert verifier.NO_PARTS in told[3] and "5.9.2" in told[3] and "5.14.1" in told[3]
    assert told[5] == "빌드 성공" and told[6] == "테스트 1개 모두 통과"
    assert (t["status"], t["error"]) == ("review", None), (t["error"], t["checks"])
    assert t["summary"] == r'끝 "\u0000" ?' and r'"\u0000"' in t["ai_diff"]
    # 코드에 적힌 표기가 기록에도 그대로
    m = db.row("SELECT message FROM steps WHERE task_id=%s AND tool IS NULL AND message::text LIKE '%%Text.java%%' ORDER BY seq LIMIT 1", tid)["message"]
    assert json.loads(m["tool_calls"][0]["function"]["arguments"])["content"] == CODE


def test_stop_with_reason(monkeypatch, repo):
    """버전만 바꿔 되풀이하면 멈추고, 사람이 할 일을 표시. 개발 노하우로는 저장하지 않음."""
    tid = task(repo)
    script(monkeypatch, *[x for v in ("5.9.2", "5.9.3", "5.8.1") for x in (write("pom.xml", OTHER.replace("5.9.2", v)), ("run_tests", {}))])
    t = run(tid)
    assert t["status"] == "failed" and "동일 오류 3회" in t["error"] and "지금 갱신" in t["error"] and "인터넷 연결은" not in t["error"] and not t["learn"]


def test_wait_while_preparing(repo):
    """부품을 받는 중인 저장소의 작업은 시작하지 않음."""
    tid = task(repo)
    db.run("UPDATE repos SET sync='running' WHERE id=%s", repo["id"])
    assert worker.claim() is None
    db.run("UPDATE repos SET sync='ready' WHERE id=%s", repo["id"])
    assert worker.claim()["id"] == tid
    db.run("UPDATE tasks SET status='failed' WHERE id=%s", tid)


def test_auto_deps(monkeypatch, repo):
    """push 한 pom.xml 이 바뀔 때만 다시 받음. 실패해도 같은 내용으로 되풀이하지 않음."""
    got = []
    monkeypatch.setattr(repos, "warm", lambda r: got.append(r["name"]) or (0, ""))
    full = lambda: db.row("SELECT * FROM repos WHERE id=%s", repo["id"])          # noqa: E731

    def push(path, text):
        (repo["work"] / path).write_text(text)
        git("add", "-A", cwd=repo["work"])
        git("commit", "-qm", "x", cwd=repo["work"])
        git("push", "-q", "origin", "main", cwd=repo["work"])

    def tick() -> str:
        repos.tick(full())
        return full()["sync"]
    repos.prepare({**full(), "sync": "running"})
    assert full()["sync_info"]["deps"] == "none" and tick() == "ready"
    push("A.java", "class A {}")
    assert tick() == "ready" and not got
    push("pom.xml", verifier.starter_pom(17))
    monkeypatch.setitem(repos.load()["sandbox"], "auto_deps", False)
    assert tick() == "ready"
    monkeypatch.setitem(repos.load()["sandbox"], "auto_deps", True)
    assert tick() == "queued"
    db.run("UPDATE repos SET sync='running' WHERE id=%s", repo["id"])
    monkeypatch.setattr(repos, "warm", lambda r: got.append(r["name"]) or (1, "실패"))
    repos.prepare(full())
    assert got == [repo["name"]] and full()["sync_info"]["deps"] == "failed" and tick() == "ready"
    # 이전 버전에서 등록해 이미 준비된 저장소는 다시 받지 않음(폐쇄망에서 갱신 직후 실패 표시 방지). 부품이 없던 저장소만 받음
    for deps, state in (("ready", "ready"), ("none", "queued")):
        db.run("UPDATE repos SET sync_info=%s WHERE id=%s", db.j({"deps": deps}), repo["id"])
        assert tick() == state


def test_ordinary_security_warning_passes(monkeypatch, repo):
    """보통 수준의 보안 경고는 사람이 확인할 표시이므로 검증을 막지 않음."""
    commit = gitops.fetch(repo)
    ws = gitops.Workspace(repo, commit, f"st-{uuid.uuid4().hex[:6]}")
    for p, text in (("pom.xml", verifier.starter_pom(17)), (SRC, CODE), (TST, TEST5)):
        (ws.dir / p).parent.mkdir(parents=True, exist_ok=True)
        (ws.dir / p).write_text(text)
    diff = ws.diff()
    ws.discard()
    for bug, ok in (("[보안 보통] X a.B", True), ("[보안 높음] X a.B", False), ("NP a.B", False)):
        monkeypatch.setattr(verifier, "spotbugs", lambda *a, b=bug: {b})
        assert verifier.verify(repo, commit, diff, "feature")["passed"] is ok, bug


def test_clean():
    x = r'c.contains("\u0000")'
    assert db.clean({"a\0": [x, "b\0", 1, None]}) == {"a": [x, "b", 1, None]}
    assert db.row("SELECT %s AS v", db.j({"arguments": json.dumps({"content": x})}))["v"]["arguments"] == json.dumps({"content": x})
