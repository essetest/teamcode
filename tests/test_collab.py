"""협업방: 계획 확인, 파일 범위 제한, 동시 작성, 합치기, 되돌리기, 사람의 조작. 모델은 가짜(tools/mock_llm.py). 실행: scripts/dev.sh test tests/test_collab.py"""
import hashlib
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

if os.environ.get("TEAMCODE_TEST") != "1":
    pytest.skip("TEAMCODE_TEST=1 필요", allow_module_level=True)

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
import httpx  # noqa: E402
import mock_llm  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from teamcode import collab, db, i18n, llm, worker  # noqa: E402
from teamcode.gateway import app  # noqa: E402

http = TestClient(app, client=("127.0.0.1", 50000))
GOAL = "재고 예약 기능 추가. 남은 수량까지 예약할 수 있어야 함"
MAIN = "src/main/java/com/example/stock"


def git(*args, cwd):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def room(tmp_path, monkeypatch):
    """빈 저장소, 사람 3명(만든 사람, 구경하는 사람, 권한 없는 사람), 서버 AI 팀원 2명."""
    tag = uuid.uuid4().hex[:6]
    work, bare = tmp_path / "work", tmp_path / "r.git"
    work.mkdir()
    (work / "README.md").write_text("# 재고\n")
    git("init", "-q", "-b", "main", cwd=work)
    git("add", "-A", cwd=work)
    git("commit", "-qm", "first", cwd=work)
    git("clone", "-q", "--bare", str(work), str(bare), cwd=tmp_path)
    repo = db.row("INSERT INTO repos(name,git_url,jdk) VALUES (%s,%s,17) RETURNING *", f"co-{tag}", str(bare))
    ids, h = {}, {}
    for name, runner in (("dev", None), ("see", None), ("out", None), ("ai1", "server"), ("ai2", "server"), ("vs", "vscode")):
        ids[name] = db.row("INSERT INTO users(name,role,key_hash,kind,runner,sponsor_id,about) VALUES (%s,'user',%s,%s,%s,%s,%s) RETURNING id", f"{name}-{tag}",
                           hashlib.sha256(f"{name}-{tag}".encode()).hexdigest(), "ai" if runner else "human", runner, ids["dev"] if runner else None, "재고 담당" if name == "ai1" else "")["id"]
        h[name] = {"Authorization": f"Bearer {name}-{tag}"}
        if name != "out":
            db.run("INSERT INTO repo_members(repo_id,user_id) VALUES (%s,%s)", repo["id"], ids[name])
    monkeypatch.setitem(collab.load()["collab"], "retry_seconds", 0)
    r = Room(repo, ids, h, tag)
    monkeypatch.setattr(llm, "chat", r.chat)
    yield r
    db.run("UPDATE collabs SET status='stopped' WHERE repo_id=%s", repo["id"])
    db.run("UPDATE tasks SET status='failed' WHERE repo_id=%s AND status IN ('queued','running','verifying')", repo["id"])
    db.run("UPDATE repos SET archived=true WHERE id=%s", repo["id"])


class Room:
    def __init__(self, repo, ids, h, tag):
        self.repo, self.ids, self.h, self.tag, self.before, self.asked = repo, ids, h, tag, None, []

    def chat(self, messages, version, tools=None, ctx=None, **kw):
        self.asked.append(messages)
        if self.before and (got := self.before(messages, ctx)):
            return got
        return mock_llm.collab_reply(messages) or {"role": "assistant", "content": "[]"}

    def call(self, method, path, who="dev", ok=True, **body):
        r = http.request(method, f"/api/collabs{path}", headers=self.h[who], json=body if method == "POST" else None)
        assert not ok or r.status_code < 300, r.text
        return r.json() if ok else r

    def new(self, goal=GOAL, **kw):
        self.id = self.call("POST", "", repo=self.repo["name"], goal=goal, **{"members": [self.ids["ai1"], self.ids["ai2"]], **kw})["id"]
        return self

    def get(self, who="dev"):
        return self.call("GET", f"/{self.id}", who)

    def work(self, n=99):
        """대기 중인 단계를 n개까지 실행."""
        for _ in range(n):
            t = worker.claim()
            if not t:
                break
            assert t["collab_id"] == self.id
            worker.process(t)
        return self.get()

    def start(self, goal=GOAL, **kw):
        c = self.new(goal, **kw).work()
        assert c["status"] == "plan", c
        self.call("POST", f"/{self.id}/plan", plan=c["plan"])
        return self


def say(*calls):
    return {"role": "assistant", "content": "", "tool_calls": [{"id": str(i), "type": "function", "function": {"name": n, "arguments": json.dumps(a)}} for i, (n, a) in enumerate(calls)]}


def test_plan_check():
    """겹치는 범위, 저장소 밖 경로, pom.xml, 모르는 담당은 계획에서 거부."""
    names = {"a": 1, "b": 2}
    part = lambda *scope, **kw: {"title": "이름", "goal": "할 일 설명", "scope": list(scope), **kw}          # noqa: E731
    ok = collab.check_plan({"parts": [part("./src/a/**", member="b"), part("src/b")], "contract": {"files": ["pom.xml", "src/Api.java"]}}, names, 4)
    assert [(p["scope"], p["member"]) for p in ok["parts"]] == [(["src/a/"], 2), (["src/b/"], 2)] and ok["contract"]["files"] == ["pom.xml", "src/Api.java"]
    for parts, files, word in (([part("src/a/"), part("src/a/x/B.java")], [], "겹침"), ([part("src/a/"), part("src/a/")], [], "겹침"), ([part("src/")], ["src/Api.java"], "공통 약속의"),
                               ([part("../x")], [], "경로"), ([part("a/../b")], [], "경로"), ([part(".git/hooks/")], [], "경로"), ([part("/")], [], "경로"), ([part("src/*/a")], [], "경로"),
                               ([part("app/pom.xml")], [], "pom.xml"), ([part("a/", member="c")], [], "참여하지 않는"), ([part()], [], "필요"), ([part("a/"), part("b/"), part("c/")], [], "이하"), ([], [], "이하")):
        with pytest.raises(ValueError, match=word):
            collab.check_plan({"parts": parts, "contract": {"files": files}}, names, 2)
    # 이름만 앞부분이 같은 폴더는 겹치지 않음
    collab.check_plan({"parts": [part("src/a/"), part("src/ab/")]}, names, 2)


def test_split_and_scope():
    d = "diff --git a/x/A.java b/y/A.java\nsimilarity index 100%\nrename from x/A.java\nrename to y/A.java\ndiff --git a/b.txt b/b.txt\n--- a/b.txt\n+++ b/b.txt\n@@ -1 +1 @@\n-diff --git a/x b/x\n+diff --git a/z b/z\n"
    assert list(collab.split(d)) == ["y/A.java", "b.txt"] and "".join(collab.split(d).values()) == d
    assert collab.only(d, lambda p: p.startswith("y/")) == ""                 # 범위 밖의 파일을 옮겨 오는 변경도 거부


def test_split_without_interface(monkeypatch):
    """함께 쓰는 인터페이스가 없는 계획은 1번 되묻고, 다시 제출하면 독립된 부분으로 인정."""
    a = object.__new__(collab.Planner)
    a.cid = "C"
    monkeypatch.setattr(collab, "get", lambda cid: {"max_parts": 4})
    monkeypatch.setattr(collab, "_names", lambda c: {"ai1": 1, "ai2": 2})
    parts = [{"title": n, "goal": "기능 작성", "scope": [f"src/{n}/"], "member": m} for n, m in (("a", "ai1"), ("b", "ai2"))]
    for files in ([], ["pom.xml"]):
        a.warned = a.ended = False
        with pytest.raises(ValueError, match="contract.files"):
            a.t_submit_plan(parts, contract={"note": "", "files": files})
        assert not a.ended and a.t_submit_plan(parts, contract={"note": "", "files": files}) and a.ended
    a.warned = a.ended = False
    assert a.t_submit_plan(parts, contract={"note": "", "files": ["src/Store.java"]}) and a.ended            # 인터페이스가 있으면 바로 접수
    a.warned = a.ended = False
    assert a.t_submit_plan(parts[:1], contract={"note": "", "files": []}) and a.ended


def test_whole_flow(room):
    """계획 → 승인 → 공통 약속 → 두 부분 → 합치기 → 통합 시험 실패 → 담당에게 되돌림 → 통과 → 승인 → 노하우."""
    r = room.new(GOAL + ". 합친 뒤 실패 시험")
    c = r.work()
    assert c["status"] == "plan" and [p["member"] for p in c["plan"]["parts"]] == [f"ai1-{r.tag}", f"ai2-{r.tag}"]
    assert "재고 담당" in r.asked[0][1]["content"]
    # 권한: 구경만, 외부인은 존재도 모름, AI 는 접근 불가
    assert not r.get("see")["can"] and r.call("POST", f"/{r.id}/plan", "see", False, plan=c["plan"]).status_code == 403
    assert r.call("GET", f"/{r.id}", "out", False).status_code == 404 and r.call("GET", f"/{r.id}", "vs", False).status_code == 403
    # 다시 만들기 요청이 계획 AI 에게 전달
    r.call("POST", f"/{r.id}/plan", note="메서드 이름은 영어로")
    n = len(r.asked)
    assert r.work()["status"] == "plan" and "메서드 이름은 영어로" in r.asked[n][1]["content"]
    # 사람이 고친 계획도 같은 기준으로 확인
    bad = json.loads(json.dumps(c["plan"]))
    bad["parts"][1]["scope"] = bad["parts"][0]["scope"]
    assert r.call("POST", f"/{r.id}/plan", ok=False, plan=bad).status_code == 409
    r.call("POST", f"/{r.id}/plan", plan=c["plan"])
    assert r.call("POST", f"/{r.id}/plan", ok=False, plan=c["plan"]).status_code == 409
    c = r.work(1)
    assert c["status"] == "working" and c["contract_no"] == 1 and set(collab.split(c["contract_diff"])) == {"pom.xml", f"{MAIN}/StockStore.java"}
    # 부분 2개가 동시에 대기열에 있음. 담당 AI 별로 배정
    assert {t["assignee_id"] for t in db.rows("SELECT assignee_id FROM tasks WHERE collab_id=%s AND status='queued'", r.id)} == {r.ids["ai1"], r.ids["ai2"]}
    c = r.work(2)
    assert [p["status"] for p in c["parts"]] == ["done", "done"] and c["status"] == "merging", c["parts"]
    for p, d in zip(c["parts"], ("memory", "reserve"), strict=True):
        assert all(f"/{d}/" in f for f in collab.split(p["diff"]))            # 담당 범위의 파일만
    told = db.rows("SELECT message->>'content' AS m FROM steps s JOIN tasks t ON t.id=s.task_id WHERE t.collab_id=%s AND s.tool='write_file'", r.id)
    assert sum("담당 범위 밖의 파일" in x["m"] for x in told) == 1
    c = r.work(1)                                                             # 통합 시험이 경계값 오류를 발견
    assert c["status"] == "working" and [(p["status"], p["returns"]) for p in c["parts"]] == [("done", 0), ("waiting", 1)], c["msgs"][-1]
    c = r.work()
    assert c["status"] == "review", (c["ask"], c["msgs"][-3:])
    assert set(collab.split(c["diff"])) == {"pom.xml", f"{MAIN}/StockStore.java", f"{MAIN}/memory/MemoryStock.java", f"{MAIN}/reserve/Reservation.java",
                                            "src/test/java/com/example/stock/memory/MemoryStockTest.java", "src/test/java/com/example/stock/reserve/ReservationTest.java",
                                            "src/test/java/com/example/stock/ReserveWithStockTest.java"}
    assert ">= quantity" in c["diff"] and [x["kind"] for x in c["msgs"] if x["kind"] in ("question", "answer")] == ["question", "answer"] * 2      # 되돌아온 뒤 한 번 더
    assert "진행 중 사람의 지시" in c["notes"][0]["text"] and "- 메서드 이름은 영어로" in c["notes"][0]["text"]      # 처음 목표 뒤에 바뀐 기준도 기록
    assert c["notes"][0]["kind"] == "전체" and any(x["kind"] == "해결" for x in c["notes"])
    # 부분은 작업 목록에 나오지 않고, 부분별 노하우도 없음
    assert not [t for t in http.get("/api/tasks", headers=r.h["dev"]).json() if t["repo"] == r.repo["name"]]
    assert not db.rows("SELECT 1 FROM memories WHERE repo_id=%s", r.repo["id"])
    assert r.call("POST", f"/{r.id}/end", action="approve", notes=[0, 1])["notes"] == 2
    ms = db.rows("SELECT title, task_id, outcome, ref FROM memories WHERE repo_id=%s ORDER BY id", r.repo["id"])
    assert len(ms) == 2 and ms[0]["task_id"] == c["result_task"] and ms[1]["ref"].startswith(f"collab:{r.id}#")
    c = r.get()
    assert c["status"] == "approved" and c["diff"] and r.call("POST", f"/{r.id}/end", ok=False, action="approve").status_code == 409
    assert db.row("SELECT status, grade FROM tasks WHERE id=%s", c["result_task"]) == {"status": "approved", "grade": "B"}
    assert c["seconds"] > 0 and db.row("SELECT busy_since FROM collabs WHERE id=%s", r.id)["busy_since"] is None
    for lang in ("en", "ja"):                                                 # 프로그램 안내에 한국어가 남지 않음
        got = http.get(f"/api/collabs/{r.id}", headers=r.h["dev"] | {"X-TeamCode-Lang": lang}).json()
        for m in got["msgs"]:
            if m["system"] and "[" not in m["text"]:
                assert not i18n.HANGUL.search(m["text"].replace(GOAL, "")), m["text"]


def test_contract_change(room):
    """공통 약속이 바뀌면 작성 중인 부분에 반영하고 끝난 부분은 다시 검증."""
    r = room.start()
    r.work(2)                                                                 # 공통 약속, 부분 1
    done = []

    def ask(messages, ctx):
        if "당신의 담당: 부분 2." in messages[1]["content"] and not done:
            done.append(1)
            return say(("request_change", {"what": "enough 추가", "why": "중복 제거"}))
    r.before = ask
    c = r.work(1)
    assert c["contract_no"] == 2 and "enough" in c["contract_diff"] and c["parts"][1]["status"] == "done", c["msgs"][-3:]
    n = len(r.asked)
    c = r.work(1)                                                             # 부분 1: AI 를 부르지 않고 검증만
    assert c["parts"][0]["status"] == "done" and len(r.asked) == n and any("다시 검증해 통과" in m["text"] for m in c["msgs"])
    assert r.work()["status"] == "review"


def test_stuck_part(room):
    """검증 3회 실패 → 다른 부분은 끝내고 사람에게 물음 → 다른 AI 로 바꿔 이어 하기."""
    r = room.start()

    def broken(messages, ctx):
        if "당신의 담당: 부분 1." in messages[1]["content"] and "인터페이스부터 확인" not in messages[1]["content"]:
            k = sum(m["role"] == "tool" for m in messages)
            return say(("finish", {"summary": "x"})) if k % 2 else say(("write_file", {"path": f"{MAIN}/memory/MemoryStock.java", "content": f"broken {k}"}))
    r.before = broken
    c = r.work()
    assert [p["status"] for p in c["parts"]] == ["blocked", "done"] and c["status"] == "working" and "빌드" in c["parts"][0]["feedback"]
    assert [x for x in http.get("/api/collabs", headers=r.h["dev"]).json() if x["id"] == r.id][0]["waiting"]
    assert db.row("SELECT busy_since FROM collabs WHERE id=%s", r.id)["busy_since"] is None          # 사람을 기다리는 시간은 제외
    r.call("POST", f"/{r.id}/parts/1", member=r.ids["ai2"], note="인터페이스부터 확인")
    c = r.work()
    assert c["status"] == "review" and c["parts"][0]["name"] == f"ai2-{r.tag}"
    # 최종 확인에서 한 부분만 되돌리기
    assert r.call("POST", f"/{r.id}/parts/2", ok=False).status_code == 409
    r.call("POST", f"/{r.id}/parts/2", note="이름을 더 분명하게")
    c = r.get()
    assert c["status"] == "working" and c["parts"][0]["status"] == "done" and c["parts"][1]["status"] == "waiting"
    assert r.work()["status"] == "review"


def test_pause_and_talk(room):
    """멈추면 작성분을 보관하고, 이어 하면 그 상태에서 시작. 사람의 말은 실행 중인 AI 에게 전달."""
    r = room.start()
    r.work(1)
    step = []

    def pause(messages, ctx):
        if "당신의 담당: 부분 1." in messages[1]["content"]:
            step.append(messages)
            if len(step) == 2:
                r.call("POST", f"/{r.id}/say", text="경계값 시험을 꼭 넣기", to=1)
            if len(step) == 4:
                r.call("POST", f"/{r.id}/set", action="pause")
    r.before = pause
    r.work(1)
    c = r.get()
    assert c["paused"] and c["parts"][0]["diff"] and any("경계값 시험을 꼭 넣기" in m["content"] and m["role"] == "user" for m in step[-1])
    said = lambda: [(m["kind"], m["part"], m["name"], m["text"]) for m in r.get()["msgs"]]               # noqa: E731
    assert ("answer", 1, f"ai1-{r.tag}", "확인했습니다. 작업에 반영하겠습니다.") in said()                    # 부분에 보낸 글은 담당 AI 가 바로 답함
    r.call("POST", f"/{r.id}/say", text="다들 수고했어요")                       # 모두에게: 부분마다 답함. 인사는 작업에는 전달하고 노하우에서만 제외
    assert {(p, n) for k, p, n, x in said() if k == "answer" and "고맙습니다" in x} == {(1, f"ai1-{r.tag}"), (2, f"ai2-{r.tag}")}
    assert ("question", None, r.get()["user"], "다들 수고했어요") in said() and all(x in collab.brief(collab.get(r.id)) for x in ("수고했어요", "경계값 시험"))
    kept = collab.overview(collab.get(r.id), True)["text"]
    assert "수고했어요" not in kept and "경계값 시험" in kept
    r.work()                                                                  # 멈춘 동안 대기 중이던 부분 2 도 시작하지 않음
    assert all(p["status"] != "done" for p in r.get()["parts"]) and not worker.claim()
    r.call("POST", f"/{r.id}/say", text="약속을 바꿔 주세요", to=0)            # 진행 AI 의 답변
    assert r.get()["msgs"][-1]["kind"] == "decision" and r.get()["msgs"][-1]["name"] == i18n.tr("서버 AI")
    said = next(m[1]["content"] for m in reversed(r.asked) if "약속을 바꿔 주세요" in m[1]["content"])
    assert "협업 단계: 부분별 작성 중 (잠시 멈춤)\n- 부분 1." in said and "통합 시험의 저장된 파일: 아직 없음" in said and "검증 완료" not in said       # 실제 진행 상태를 함께 전달
    r.before = None
    r.call("POST", f"/{r.id}/set", action="resume")
    c = r.work()
    assert c["status"] == "review" and c["contract_no"] == 2


def test_lost_and_limits(room):
    """연결 오류는 다시 시도하고 3회째에 물음. 한도에 닿으면 멈추고, 한도를 올리면 이어 감."""
    r = room.new()

    def down(messages, ctx):
        raise httpx.ConnectError("끊김")
    r.before = down
    c = r.work()
    assert c["status"] == "planning" and c["ask"]["kind"] == "step" and "끊김" in c["ask"]["why"]
    assert db.row("SELECT count(*) AS n FROM tasks WHERE collab_id=%s", r.id)["n"] == 3
    r.before = None
    r.call("POST", f"/{r.id}/set", action="resume")
    c = r.work()
    r.call("POST", f"/{r.id}/plan", plan=c["plan"])
    tid = db.row("SELECT id FROM tasks WHERE collab_id=%s LIMIT 1", r.id)["id"]
    db.run("INSERT INTO external_calls(user_id,repo_id,provider,model,purpose,ref,chars_sent,message_count,new_messages,tokens_in,tokens_out,status) VALUES (%s,%s,'x','x','협업',%s,1,1,'[]',2000000,5,'ok')",
           r.ids["dev"], r.repo["id"], tid)
    c = r.work()
    assert c["ask"]["kind"] == "tokens" and c["tokens"] == 2000005 and c["status"] == "contract"
    assert r.call("POST", f"/{r.id}/set", ok=False, action="resume").status_code == 409
    r.call("POST", f"/{r.id}/set", action="resume", max_tokens=9_000_000)
    r.work(1)
    db.run("UPDATE collabs SET used_seconds=7200 WHERE id=%s", r.id)
    c = r.work()
    assert c["ask"]["kind"] == "minutes"
    r.call("POST", f"/{r.id}/set", action="resume", max_minutes=300)
    # 담당 AI 를 중지하면 그 부분만 물음
    db.run("UPDATE users SET active=false WHERE id=%s", r.ids["ai1"])
    db.run("UPDATE tasks SET status='failed' WHERE assignee_id=%s", r.ids["ai1"])
    collab.sweep()
    c = r.work()
    assert [p["status"] for p in c["parts"]] == ["blocked", "done"] and "중지" in c["parts"][0]["feedback"]
    # 중단: 작성한 코드가 있으므로 실패 노하우로 저장
    r.call("POST", f"/{r.id}/end", action="stop", reason="방향 변경")
    ms = db.rows("SELECT outcome, content, task_id FROM memories WHERE repo_id=%s ORDER BY id", r.repo["id"])
    assert ms[0]["outcome"] == "failure" and "방향 변경" in ms[0]["content"] and ms[0]["task_id"] is None
    assert r.call("POST", f"/{r.id}/say", ok=False, text="x").status_code == 409 and not worker.claim()


def test_restart_and_rejected(room):
    """프로그램이 중간에 꺼져도 이어 감. 참여할 수 없는 AI 와 권한 없는 저장소는 거부."""
    r = room.start()
    t = worker.claim()
    db.run("DELETE FROM tasks WHERE id=%s", t["id"])                          # 기록과 상태 저장 사이에 꺼진 경우
    collab.sweep()
    t = worker.claim()
    assert t["collab_step"] == "contract"
    worker.recover()
    assert r.work()["status"] == "review"
    who = [x["name"] for x in http.get(f"/api/collabs/options?repo={r.repo['name']}", headers=r.h["dev"]).json()["ais"]]
    assert f"ai1-{r.tag}" in who and f"vs-{r.tag}" not in who
    body = {"repo": r.repo["name"], "goal": GOAL, "members": [r.ids["vs"]]}
    assert r.call("POST", "", ok=False, **body).status_code == 409 and r.call("POST", "", "out", False, **body).status_code == 404
    r.call("POST", f"/{r.id}/end", action="stop")


def test_member_off_while_running(room):
    """실행 중에 담당을 바꾸면 이전 AI 의 결과는 버림."""
    r = room.start()
    r.work(1)
    t = worker.claim()
    r.call("POST", f"/{r.id}/parts/{t['collab_part']}", member=r.ids["ai2"], note="직접 교체")
    worker.process(t)
    p = r.get()["parts"][t["collab_part"] - 1]
    assert p["status"] == "waiting" and p["name"] == f"ai2-{r.tag}" and not p["diff"]
    assert r.work()["status"] == "review"


def test_watch_cancels_request(monkeypatch):
    """기다릴 필요가 없어지면 모델 서버의 연결을 끊음."""
    import asyncio
    closed = []

    async def slow(version, body, ctx):
        try:
            await asyncio.sleep(60)
        finally:
            closed.append(1)

    def halt():
        raise collab.Halt()
    monkeypatch.setattr(llm.providers, "collect", slow)
    with pytest.raises(collab.Halt):
        llm.chat([], {"provider": "x"}, watch=halt)
    assert closed == [1]


def test_told():
    """모델이 지시 여부를 빠뜨리거나 잘못된 형식으로 주면 물음표로 판단."""
    assert collab._told({"instruction": True}, "왜?") and not collab._told({"instruction": False}, "수고했어요")
    for got in ({}, {"instruction": None}, {"instruction": "false"}):
        assert not collab._told(got, "잘되고 있는 건가요? ") and collab._told(got, "새 파일에만 작성")
