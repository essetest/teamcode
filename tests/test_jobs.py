"""업무 지원 시험: 공간 권한, 답 작성과 점검, 실행 결과 기록, 노하우 저장과 재사용, 학습 데이터. 모델은 가짜(tools/mock_llm.py). 실행: scripts/dev.sh test tests/test_jobs.py"""
import base64
import hashlib
import json
import os
import uuid

import httpx
import pytest

if os.environ.get("TEAMCODE_TEST") != "1":
    pytest.skip("TEAMCODE_TEST=1 필요", allow_module_level=True)

from fastapi.testclient import TestClient  # noqa: E402

from teamcode import curate, dataset, db, i18n, index, jobs, knowledge, llm, messenger, nightly, sessions, worker  # noqa: E402
from teamcode.gateway import app  # noqa: E402

http = TestClient(app, client=("127.0.0.1", 50000))
REAL = llm.chat
ASK = {"kind": "incident", "title": "예시 업무 서버의 디스크 사용량 경고", "request": "관제 화면에 디스크 사용량 95% 경고가 나옴. 서비스는 정상. 원인과 조치 방법 필요"}


class Team:
    """사람 4명(dev, mate, 검토자 rev, 관리자 adm)과 외부인 out, 서버 AI 팀원 ai1·ai2, 업무 공간 1개."""

    def __init__(self):
        self.tag, self.ids, self.h = uuid.uuid4().hex[:6], {}, {}
        for name, role in (("dev", "user"), ("mate", "user"), ("rev", "reviewer"), ("adm", "admin"), ("out", "user")):
            self._add(name, role)
        for name, runner in (("ai1", "server"), ("ai2", "server"), ("vs", "vscode")):
            self._add(name, "user", runner)
        self.desk = self.call("POST", "/api/desks", "adm", name=f"예시 운영팀 {self.tag}", people=[self.n(x) for x in ("dev", "mate", "rev", "adm")], ais=[self.n("ai1"), self.n("ai2")])["id"]

    def n(self, name):
        return f"{name}-{self.tag}"

    def _add(self, name, role, runner=None):
        key = f"{name}-{self.tag}-key"
        self.ids[name] = db.row("INSERT INTO users(name,role,key_hash,kind,runner,sponsor_id,about) VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id", self.n(name), role, hashlib.sha256(key.encode()).hexdigest(),
                                "ai" if runner else "human", runner, self.ids["dev"] if runner else None, "점검을 꼼꼼히 함" if runner else "")["id"]
        self.h[name] = {"Authorization": f"Bearer {key}"}

    def call(self, method, path, who="dev", ok=True, **body):
        r = http.request(method, path, headers=self.h[who], json=body or None) if method != "GET" else http.get(path, headers=self.h[who], params=body)
        if ok:
            assert r.status_code < 300, r.text
            return r.json()
        return r

    def new(self, who="dev", **kw):
        ais = {"worker": self.ids["ai1"], "checkers": [self.ids["ai2"]]}
        return self.call("POST", "/api/jobs", who, **{"store_id": self.desk, **ASK, **ais, **kw})["id"]

    def job(self, jid, who="dev"):
        return self.call("GET", f"/api/jobs/{jid}", who)

    def work(self, jid):
        """대기 중인 답을 모두 작성."""
        while j := jobs.claim():
            jobs.process(j)
        return self.job(jid)


@pytest.fixture(autouse=True)
def quiet():
    db.run("UPDATE jobs SET status='stopped' WHERE status IN ('queued','running')")


@pytest.fixture
def t():
    return Team()


@pytest.fixture
def model(monkeypatch):
    """reply(messages) 로 답을 정함. 없으면 가짜 모델 서버 사용."""
    class M:
        seen, reply = [], None

        def chat(self, messages, version, tools=None, ctx=None, **kw):
            self.seen.append({"system": messages[0]["content"], "text": messages[1]["content"], "last": messages[-1]["content"], "model": version["name"], "ctx": ctx, "check": "점검 담당입니다" in messages[0]["content"]})
            got = self.reply(messages) if self.reply else None
            if isinstance(got, Exception):
                raise got
            return REAL(messages, version, tools, ctx, **kw) if got is None else {"role": "assistant", "content": got if isinstance(got, str) else json.dumps(got, ensure_ascii=False)}
    m = M()
    m.seen = []
    monkeypatch.setattr(llm, "chat", m.chat)
    return m


def test_desk(t):
    """만들기와 변경은 관리자만. 구성원만 조회. 책임자 없는 AI 와 서버가 실행하지 않는 AI 는 거부."""
    body = {"name": f"다른 공간 {t.tag}", "people": [t.n("mate")], "ais": []}
    assert t.call("POST", "/api/desks", "rev", False, **body).status_code == 403
    for bad in ({"people": []}, {"ais": [t.n("ai1")]}, {"ais": [t.n("vs")], "people": [t.n("dev")]}, {"people": ["없는사람"]}, {"project": "없는 프로젝트"}, {"name": f"예시 운영팀 {t.tag}"}):
        assert t.call("POST", "/api/desks", "adm", False, **{**body, **bad}).status_code == 409, bad
    other = t.call("POST", "/api/desks", "adm", **body)["id"]
    assert {d["id"] for d in t.call("GET", "/api/desks", "mate")["desks"]} == {t.desk, other} and [d["id"] for d in t.call("GET", "/api/desks")["desks"]] == [t.desk]
    assert other not in [p["id"] for p in t.call("GET", "/api/jobs/places")]
    # 저장소로 취급되지 않음: 새 작업, 저장소 목록, 색인 대상에서 제외
    name = db.row("SELECT name FROM repos WHERE id=%s", t.desk)["name"]
    assert name not in [r["name"] for r in t.call("GET", "/api/repos")] and t.call("POST", "/api/tasks", ok=False, repo=name, instruction="코드 수정 요청").status_code == 404
    assert t.desk not in [r["id"] for r in db.rows("SELECT id FROM repos WHERE folder_key IS NULL")]
    # 팀원 화면에서 저장소를 바꿔도 업무 공간 권한은 유지
    t.call("POST", f"/api/members/{t.ids['ai1']}", "adm", action="edit", repos=[])
    assert t.ids["ai1"] in [a["id"] for a in t.call("GET", "/api/jobs/options", store_id=t.desk)["ais"]]
    # 사용 안 함: 구성원 화면에서 사라지고 업무를 맡길 수 없음
    t.call("POST", f"/api/desks/{other}", "adm", **body, archived=True)
    assert not [d for d in t.call("GET", "/api/desks", "mate")["desks"] if d["id"] == other] and t.call("POST", "/api/jobs", "mate", False, store_id=other, **ASK).status_code == 404


def test_access(t):
    jid = t.new()
    assert t.call("GET", f"/api/jobs/{jid}", "out", False).status_code == 404 and not t.call("GET", "/api/jobs", "out")
    assert t.call("POST", "/api/jobs", "out", False, store_id=t.desk, **ASK).status_code == 404
    assert t.call("GET", f"/api/jobs/{jid}", "vs", False).status_code == 403                    # AI 팀원은 접근 불가
    assert t.call("POST", "/api/jobs", ok=False, store_id=t.desk, **ASK, worker=t.ids["vs"]).status_code == 409
    for act in ("stop", "report", "close"):
        assert t.call("POST", f"/api/jobs/{jid}/{act}", "out", False, solved=True).status_code == 404
    assert t.call("DELETE", f"/api/jobs/{jid}", "mate", False).status_code == 403
    t.call("POST", f"/api/jobs/{jid}/stop", "mate")                                            # 교대 근무자도 중단 가능
    assert jobs.claim() is None and t.job(jid)["status"] == "stopped"
    t.call("DELETE", f"/api/jobs/{jid}")
    assert t.call("GET", f"/api/jobs/{jid}", ok=False).status_code == 404


def test_whole_flow(t, model):
    """답 → 점검에서 걸림 → 고침 → 실행했지만 안 됨 → 다시 부탁 → 해결 → 노하우 → 비슷한 업무에 제공."""
    log = "\n".join(f"{i} INFO 정상" for i in range(30)) + "\n31 ERROR No space left on device password=abcd1234\n"
    jid = t.new(files=[{"name": "app.log", "text": log}])
    j = t.work(jid)
    a = j["answer"]
    assert j["status"] == "review" and len(a["steps"]) == 2 and not a["issues"] and not a["alone"], j["error"]
    assert a["steps"][1]["risk"] == "danger" and "tar czf" in a["steps"][1]["do"] and a["steps"][1]["undo"]            # 모델은 '낮음' 으로 표시했지만 프로그램이 올림
    assert a["checked"] == [{"name": t.n("ai2"), "ok": True}]
    checks = [m for m in j["msgs"] if m["kind"] == "check"]
    assert [m["name"] for m in checks] == [t.n(x) for x in ("ai2", "ai1", "ai2")] and len(checks[1]["data"]["issues"]) == 2        # 프로그램 1건 + 점검 AI 1건
    assert "No space left" in model.seen[0]["text"] and "abcd1234" not in model.seen[0]["text"] and "점검을 꼼꼼히 함" in model.seen[0]["system"]
    assert t.job(jid, "mate")["answer"] and t.call("GET", f"/api/jobs/{jid}/files/0")["text"].endswith("password=[가림]\n")
    # 실행했지만 효과 없음 → 다음 답
    assert t.call("POST", f"/api/jobs/{jid}/report", ok=False, text=" ").status_code == 409
    t.call("POST", f"/api/jobs/{jid}/report", "mate", steps=[{"no": 1, "state": "done"}, {"no": 2, "state": "fail", "note": "지웠지만 사용량 그대로"}, {"no": 9, "state": "done"}], text="로그 폴더는 비었음", again=True)
    assert t.call("POST", f"/api/jobs/{jid}/report", ok=False, text="두 번 누름", again=True).status_code == 409
    n = len(model.seen)
    j = t.work(jid)
    assert "지웠지만 사용량 그대로" in model.seen[n]["text"] and "로그 폴더는 비었음" in model.seen[n]["text"] and j["round"] == 2 and "lsof" in j["answer"]["steps"][0]["do"]
    assert j["answer"]["steps"][1]["risk"] == "caution" and not j["marks"]
    # 마감: 통한 방법과 통하지 않은 방법을 함께 저장
    assert t.call("POST", f"/api/jobs/{jid}/close", ok=False, solved=True).status_code == 409
    mid = t.call("POST", f"/api/jobs/{jid}/close", "mate", solved=True, cause="지운 로그 파일을 프로그램이 계속 열고 있었음", fix="담당자에게 알린 뒤 프로그램 재시작",
                 steps=[{"no": 1, "state": "done"}, {"no": 2, "state": "done", "note": "95% 에서 61% 로 감소"}])["memory"]
    m = db.row("SELECT * FROM memories WHERE id=%s", mid)
    assert m["kind"] == "incident" and m["outcome"] == "success" and m["author"] == t.n("mate") and m["ref"] == f"job:{jid}" and m["lesson"]
    for word in ("원인: 지운 로그", "조치: 담당자에게", "통한 방법:", "95% 에서 61%", "통하지 않은 방법:", "지웠지만 사용량 그대로", "로그 폴더는 비었음"):
        assert word in m["content"], word
    assert "No space left" not in m["content"]                                                   # 첨부 원문은 노하우에 넣지 않음
    assert t.call("POST", f"/api/jobs/{jid}/close", ok=False, solved=True, fix="다시").status_code == 409
    # 비슷한 업무: AI 없이 찾기, 그리고 담당과 점검 AI 모두에게 제공
    near = t.call("POST", "/api/jobs/similar", store_id=t.desk, title="서버 디스크 사용량 경고")
    assert near[0]["id"] == mid and near[0]["by"] == t.n("mate")
    n = len(model.seen)
    j2 = t.work(t.new("mate", title="다른 서버의 디스크 사용량 경고", request="디스크 사용량 경고가 나옴. 로그 폴더는 작음"))
    assert all("프로그램이 계속 열고 있었음" in x["text"] for x in model.seen[n:]) and j2["answer"]["cases"][0]["id"] == mid and j2["answer"]["used"] == [mid]
    assert db.row("SELECT used FROM memories WHERE id=%s", mid)["used"] == 1
    t.call("POST", f"/api/jobs/{j2['id']}/close", solved=True, fix="같은 방법으로 재시작")
    assert db.rows(curate.HELP, [mid]) == [{"id": mid, "ok": 1, "n": 1, "people": 1}]
    # 코드 작업의 노하우 검색에도 나옴
    assert mid in [x["id"] for x in sessions.find_knowledge("디스크 사용량 경고 원인", t.desk, [t.desk])]


def test_alone_and_limits(t, model):
    """점검할 AI 가 없으면 담당 AI 가 새 대화에서 점검. 고친 뒤에도 남은 지적은 사람에게 표시."""
    model.reply = lambda ms: [{"step": 1, "level": "수정", "text": "근거가 부족한 단정", "why": "첨부에 없음"}, {"step": 7, "level": "참고", "text": "절차 번호가 틀린 지적"}, {"text": ""}] if "점검 담당입니다" in ms[0]["content"] else \
        {"summary": "정리", "steps": [{"do": "확인", "check": "확인됨", "risk": "이상한 값"}, "문자열", {"do": ""}], "used": [1, "x"], "ask": "문자열"}
    j = t.work(t.new(checkers=[]))
    a = j["answer"]
    assert a["alone"] and len(a["steps"]) == 1 and a["steps"][0]["risk"] == "low" and not a["used"] and not a["ask"]
    assert [(i["level"], i["step"], i["by"]) for i in a["issues"]] == [("must", 1, t.n("ai1")), ("note", 0, t.n("ai1"))]
    assert [x["check"] for x in model.seen] == [False, True, False, True]                       # 작성 → 점검 → 고침 → 다시 점검
    assert "근거가 부족한 단정" in model.seen[2]["last"]


def test_bad_replies(t, model):
    """형식이 틀린 답은 글로 표시. 읽을 수 없는 점검은 '문제없음' 이 아니라 점검하지 못함."""
    model.reply = lambda ms: "그냥 글로 쓴 답입니다"
    a = t.work(t.new())["answer"]
    assert a["plain"] and a["body"] == "그냥 글로 쓴 답입니다" and a["checked"] == [{"name": t.n("ai2"), "ok": False}]
    # 고치다가 형식이 깨지면 앞의 답 유지
    model.reply = lambda ms: [{"step": 1, "level": "수정", "text": "고칠 점 있음"}] if "점검 담당입니다" in ms[0]["content"] else "깨진 답" if len(ms) > 2 else {"summary": "첫 답", "steps": [{"do": "확인"}]}
    a = t.work(t.new())["answer"]
    assert a["summary"] == "첫 답" and a["issues"][0]["level"] == "must"


def test_retry_when_down(t, model, monkeypatch):
    """연결 오류는 다시 시도하고, 계속 안 되면 이유를 보여 주고 담당 변경 가능."""
    monkeypatch.setattr(jobs, "cfg", lambda k, d: {"retry_seconds": 0}.get(k, d))
    model.reply = lambda ms: httpx.ConnectError("연결 거부")
    jid = t.new()
    j = jobs.claim()
    jobs.process(j)
    assert t.job(jid)["status"] == "queued" and not t.job(jid)["msgs"]
    j = t.work(jid)
    assert j["status"] == "review" and "연결 거부" in j["error"] and not j["answer"] and j["msgs"][-1]["kind"] == "problem" and len(model.seen) == 3
    model.reply = None
    t.call("POST", f"/api/jobs/{jid}/retry", worker=t.ids["ai2"], checkers=[])
    j = t.work(jid)
    assert j["answer"] and not j["error"] and j["worker"] == t.ids["ai2"]
    # 담당 AI 를 중지하면 이유 표시
    t.call("POST", f"/api/members/{t.ids['ai1']}", "adm", action="off")
    db.run("UPDATE jobs SET worker=%s, status='queued' WHERE id=%s", t.ids["ai1"], jid)
    assert t.n("ai1") in t.work(jid)["error"]
    # 점검 AI 만 멈춘 경우에는 답을 막지 않음
    model.reply = lambda ms: httpx.ConnectError("끊김") if "점검 담당입니다" in ms[0]["content"] else None
    a = t.work(t.new(worker=0, checkers=[t.ids["ai2"]]))["answer"]
    assert a["steps"] and a["checked"] == [{"name": t.n("ai2"), "ok": False}]


def test_stop_while_writing(t, model):
    """답을 쓰는 동안 중단하면 결과를 저장하지 않음."""
    jid = t.new()
    model.reply = lambda ms: t.call("POST", f"/api/jobs/{jid}/stop") and None
    j = t.work(jid)
    assert j["status"] == "stopped" and not j["answer"] and len(model.seen) == 1 and j["error"] is None
    # 재시작: 쓰던 답은 처음부터 다시
    model.reply = None
    jid = t.new()
    jobs.claim()
    assert jobs.recover() >= 1 and t.work(jid)["status"] == "review"


def test_unsolved_and_reopen(t, model):
    """해결하지 못한 업무는 실패 사례. 다시 열면 참고에서 빼고, 다시 마감하면 같은 번호로 갱신."""
    jid = t.new()
    t.work(jid)
    assert t.call("POST", f"/api/jobs/{jid}/close", ok=False, solved=False).status_code == 409
    mid = t.call("POST", f"/api/jobs/{jid}/close", solved=False, fix="로그를 지워도 줄지 않음. 저장 장치 증설 요청")["memory"]
    m = db.row("SELECT * FROM memories WHERE id=%s", mid)
    assert m["outcome"] == "failure" and m["kind"] == "work" and index.reason(m) == "결과: 실패 (로그를 지워도 줄지 않음. 저장 장치 증설 요청)"
    near = t.call("POST", "/api/jobs/similar", "rev", store_id=t.desk, title=ASK["title"])
    assert near[0]["id"] == mid and near[0]["by"] is None                                        # 사람의 실패 사례는 이름 미표시
    t.call("POST", f"/api/memories/{mid}", action="lesson", lesson="교훈: 증설 전에 열린 파일부터 확인")
    t.call("POST", f"/api/jobs/{jid}/reopen", "mate")
    assert db.row("SELECT retired FROM memories WHERE id=%s", mid)["retired"] and not t.call("POST", "/api/jobs/similar", store_id=t.desk, title=ASK["title"])
    assert t.call("POST", f"/api/jobs/{jid}/close", solved=True, fix="프로그램 재시작으로 해결")["memory"] == mid
    m = db.row("SELECT * FROM memories WHERE id=%s", mid)
    assert not m["retired"] and m["outcome"] == "success" and m["kind"] == "incident" and "증설 전에" not in (m["lesson"] or "")     # 결과가 바뀌면 옛 교훈은 쓰지 않음
    assert len(db.rows("SELECT 1 FROM memories WHERE repo_id=%s", t.desk)) == 1
    # 저장하지 않기
    jid = t.new()
    t.work(jid)
    assert t.call("POST", f"/api/jobs/{jid}/close", solved=True, fix="개인 정보가 있는 업무", learn=False)["memory"] is None and len(db.rows("SELECT 1 FROM memories WHERE repo_id=%s", t.desk)) == 1


def test_docs_and_ledger(t, model):
    """등록한 매뉴얼과 과거 대장을 근거로 사용. 비밀값은 가림."""
    path = f"/api/desks/{t.desk}"
    text = "# 디스크 사용량 경고 처리\n사용량 90% 이상이면 보관 기간 90일이 지난 로그부터 정리\npassword=abcd1234\n\n# 연락처\n당직 담당자에게 먼저 알림\n"
    assert t.call("POST", f"{path}/docs", "out", False, name="매뉴얼", text=text).status_code == 404
    t.call("POST", f"{path}/docs", name="운영 매뉴얼.md", text=text)
    t.call("POST", f"{path}/docs", name="운영 매뉴얼.md", text=text)                              # 같은 이름은 교체
    docs = next(d for d in t.call("GET", "/api/desks")["desks"] if d["id"] == t.desk)["docs"]
    assert [d["name"] for d in docs] == ["운영 매뉴얼.md"] and len(db.rows("SELECT 1 FROM chunks WHERE repo_id=%s", t.desk)) == 1
    assert "abcd1234" not in db.row("SELECT text FROM desk_docs WHERE repo_id=%s", t.desk)["text"]
    csv = "번호,제목,증상,원인,조치,파일,일자\nA-1,디스크 사용량 경고 반복,경고가 매일 나옴,로그 순환 설정 누락,로그 순환 설정 추가,,2026-03-02\nA-2,출력 안 됨,,,드라이버 다시 설치,,\n,번호 없음,,,x,,\n"
    for code in ("utf-8", "cp949"):
        data = base64.b64encode(csv.encode(code)).decode()
        assert t.call("POST", f"{path}/ledger", ok=False, data=data).status_code == 403
        assert t.call("POST", f"{path}/ledger", "rev", data=data)["added"] == (2 if code == "utf-8" else 0)
    for bad in ("번호,제목\n1,2\n", csv.replace("2026-03-02", "언젠가").replace("A-", "B-")):
        assert t.call("POST", f"{path}/ledger", "rev", False, data=base64.b64encode(bad.encode()).decode()).status_code == 409
    j = t.work(t.new())
    assert "보관 기간 90일" in model.seen[0]["text"] and "로그 순환 설정 누락" in model.seen[0]["text"] and j["answer"]["docs"] == ["운영 매뉴얼.md"]
    assert t.call("DELETE", f"{path}/docs/{docs[0]['id']}", "mate", False).status_code == 403
    t.call("DELETE", f"{path}/docs/{docs[0]['id']}")
    assert not db.rows("SELECT 1 FROM chunks WHERE repo_id=%s", t.desk)


def test_scope(t, model):
    """답은 공간의 구성원 모두가 보므로, 일부만 볼 수 있는 곳의 노하우는 쓰지 않음. 외부 모델이면 허용한 곳만."""
    add = lambda name, people, ais=(): t.call("POST", "/api/desks", "adm", name=f"{name} {t.tag}", people=[t.n(x) for x in people], ais=[t.n(x) for x in ais])["id"]        # noqa: E731
    secret, shared = add("일부만", ["dev", "adm"], ["ai1", "ai2"]), add("모두", ["dev", "mate", "rev", "adm", "out"], ["ai1", "ai2"])
    no_ai = add("AI 권한 없음", ["dev", "mate", "rev", "adm"], ["ai1"])
    for store, word in ((secret, "비공개원인"), (shared, "공유원인"), (no_ai, "권한없는원인")):
        index.add_memory(store, ASK["title"], f"결과: 성공\n원인: {word}", outcome="success", ref=f"x:{word}")
    assert set(jobs.scope(t.desk, t.ids["dev"])) == {t.desk, shared, no_ai}
    t.work(t.new())
    assert "공유원인" in model.seen[0]["text"] and "비공개원인" not in model.seen[0]["text"] and "권한없는원인" not in model.seen[0]["text"]
    assert t.call("POST", "/api/rules", "rev", scope="repo", target=t.desk, text="로그는 90일 보관 후 삭제")["status"] == "active"
    n = len(model.seen)
    j = t.work(t.new())
    assert all("로그는 90일 보관 후 삭제" in x["text"] for x in model.seen[n:]) and j["answer"]["rules"]


def test_document(t, model):
    """문서: 자료에 없는 숫자를 알리고, 사용하기로 하면 본문을 노하우로 저장."""
    jid = t.new(kind="document", title="정기 점검 안내문", request="이번 정기 점검을 사용자에게 알리는 글 작성")
    a = t.work(jid)["answer"]
    assert not a["steps"] and a["body"].startswith("# 정기 점검") and [i["text"] for i in a["issues"]] == ["자료에 없는 숫자: 45"]
    mid = t.call("POST", f"/api/jobs/{jid}/close", solved=True)["memory"]
    assert "작성한 글:\n# 정기 점검 안내" in db.row("SELECT content FROM memories WHERE id=%s", mid)["content"]
    for lang in ("en", "ja"):                                                                    # 프로그램이 쓴 문장에 한국어가 남지 않음
        got = http.get(f"/api/jobs/{jid}", headers=t.h["dev"] | {"X-TeamCode-Lang": lang}).json()
        assert not i18n.HANGUL.search("".join(m["text"] for m in got["msgs"] if m["kind"] in ("check", "info")) + got["answer"]["issues"][0]["text"])


@pytest.mark.parametrize("cmd,risk", [("rm -rf /data/old", "danger"), ("rm -f a.log", "danger"), ("DROP TABLE orders;", "danger"), ("`truncate table t`", "danger"), ("DELETE FROM orders;", "danger"), ("UPDATE t SET a=1;", "danger"),
                                      ("Remove-Item D:\\logs -Recurse", "danger"), ("del /s /q C:\\temp", "danger"), ("dd if=/dev/zero of=/dev/sdb", "danger"), ("find /log -mtime +90 -delete", "danger"), ("docker system prune", "danger"),
                                      ("systemctl restart httpd", "caution"), ("net stop spooler", "caution"), ("sudo reboot", "caution"), ("kill -9 123", "caution"), ("yum update -y", "caution"), ("ALTER TABLE t ADD c int", "caution"),
                                      ("DELETE FROM orders WHERE id=3;", "low"), ("UPDATE t SET a=1 WHERE id=2;", "low"), ("SELECT * FROM t", "low"), ("df -h", "low"), ("systemctl status httpd", "low"), ("ls -l /form", "low"), ("회의록 정리 후 공유", "low"),
                                      ("docker ps", "low"), ("grep -rf patterns /log", "low")])
def test_risky_commands(cmd, risk):
    a = {"steps": [{"do": cmd, "check": "확인", "risk": "low", "undo": ""}], "body": ""}
    issues = jobs.inspect(a, "", "incident")
    assert a["steps"][0]["risk"] == risk and bool(issues) == (risk == "danger")


def test_digest():
    """긴 첨부: 앞, 끝, 문제가 보이는 줄. 정해진 분량을 넘지 않음."""
    text = "\n".join(["시작"] + [f"{i} 정상 처리" for i in range(5000)] + ["ERROR 연결 거부"] + [f"{i} 정상 처리" for i in range(5000)] + ["끝"])
    got = jobs.digest(text, 3000)
    assert len(got) < 3100 and "1: 시작" in got and "5002: ERROR 연결 거부" in got and got.endswith("끝") and "전체 10003줄" in got
    assert jobs.digest("짧은 글", 100) == "짧은 글" and len(jobs.digest("x" * 9999, 500)) < 600


def test_curate(t):
    """제목만 같고 원인이 다른 장애는 합치지 않음. 같은 방법의 결과가 다르면 충돌 표시."""
    add = lambda k, outcome, cause, how: index.add_memory(t.desk, "디스크 사용량 경고", f"결과: {outcome}\n지시: 디스크 사용량 경고\n원인: {cause}\n{how}", outcome="success" if "성공" in outcome else "failure", ref=f"job:{t.tag}{k}")        # noqa: E731
    a = add(1, "성공 (사람이 확인)", "오래된 백업 파일이 쌓여 있었음. 보관 정책이 적용되지 않음", "통한 방법:\n- 보관 정책 적용 후 정리")
    b = add(2, "성공 (사람이 확인)", "특정 사용자의 대용량 내려받기 반복", "통한 방법:\n- 사용자에게 요청")
    c = add(3, "실패 (효과 없음)", "알 수 없음", "통하지 않은 방법:\n- 보관 정책 적용 후 정리 (그대로임)\n작성한 글:\n- 무관한 줄")
    r = db.row("SELECT * FROM repos WHERE id=%s", t.desk)
    assert curate.scan(r) == {"merged": 0, "conflict": 2}
    flags = {m["id"]: m["flags"] for m in db.rows("SELECT id, flags FROM memories WHERE repo_id=%s", t.desk)}
    assert flags == {a: ["conflict"], b: [], c: ["conflict"]}


def test_procedure(t, model):
    """비슷한 업무를 3건 해결하면 절차서 초안 → 검토자 승인 → 다음 업무에 제공."""
    for i in range(3):
        jid = t.new(title="디스크 사용량 경고 처리", request="디스크 사용량 경고가 나와 확인 필요")
        t.work(jid)
        t.call("POST", f"/api/jobs/{jid}/close", solved=True, cause="로그 누적", fix="보관 기간이 지난 로그 정리")
    nightly.draft_skills()
    s = db.row("SELECT s.* FROM skills s JOIN skill_repos r ON r.skill_id=s.id WHERE r.repo_id=%s", t.desk)
    assert s["kind"] == "job:incident" and s["status"] == "draft" and len(s["source_tasks"]) == 3
    db.run("UPDATE skills SET content='절차서 본문: 디스크 사용량 경고 확인 순서', embedding=%s::vector WHERE id=%s", db.vec(llm.embed(["디스크 사용량 경고 처리 확인 필요"])[0]), s["id"])
    t.call("POST", f"/api/skills/{s['id']}/approve", "rev")
    n = len(model.seen)
    j = t.work(t.new(title="디스크 사용량 경고 처리", request="디스크 사용량 경고가 나와 확인 필요"))
    assert "절차서 본문" in model.seen[n]["text"] and j["answer"]["skills"] == [s["name"]]
    t.call("POST", f"/api/jobs/{j['id']}/close", solved=True, fix="절차대로 처리")
    assert db.row("SELECT used, passed FROM skills WHERE id=%s", s["id"]) == {"used": 1, "passed": 1}


def test_dataset_and_move(t, model, tmp_path, monkeypatch):
    """해결한 업무는 학습 데이터로. 안 된 답과 해결된 답은 비교 자료로. 다른 서버로 옮겨도 공간과 기록 유지."""
    jid = t.new(files=[{"name": "a.log", "text": "ERROR disk full"}])
    t.work(jid)
    t.call("POST", f"/api/jobs/{jid}/report", steps=[{"no": 2, "state": "fail", "note": "그대로임"}], again=True)
    t.work(jid)
    t.call("POST", f"/api/jobs/{jid}/close", solved=True, fix="재시작")
    desk = {"name": f"예시 운영팀 {t.tag}", "people": [t.n(x) for x in ("dev", "mate", "rev", "adm")], "ais": [t.n("ai1"), t.n("ai2")]}
    assert jid not in [j["id"] for j in dataset._jobs()]                                         # 학습 허용은 기본으로 꺼짐
    t.call("POST", f"/api/desks/{t.desk}", "adm", **desk, train=True)
    sft, dpo = dataset._job_rows(next(j for j in dataset._jobs() if j["id"] == jid))
    assert "그대로임" in sft["messages"][1]["content"] and "lsof" in sft["messages"][2]["content"] and "ERROR disk full" in sft["messages"][1]["content"]
    assert len(dpo) == 1 and "tar czf" in dpo[0]["rejected"][0]["content"] and "그대로임" not in dpo[0]["prompt"][1]["content"]
    monkeypatch.setattr(dataset, "_outside", lambda: [db.row("SELECT name FROM model_versions WHERE status='active'")["name"]])
    assert jid not in [j["id"] for j in dataset._jobs()]                                         # 외부 모델이 참여한 답 제외
    # 이전
    t.call("POST", f"/api/desks/{t.desk}/docs", name="절차.md", text="점검 전에 담당자에게 알림\n")
    f = tmp_path / "k.jsonl"
    knowledge.export(str(f))
    lines = [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()]
    name = db.row("SELECT name FROM repos WHERE id=%s", t.desk)["name"]
    mine = [x for x in lines if x["kind"] == "header" or x.get("repo") == name or x["kind"] == "repo" and x["name"] == name]
    f.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in mine), encoding="utf-8")
    before = t.job(jid)
    db.run("DELETE FROM repos WHERE id=%s", t.desk)
    n = knowledge.load_file(str(f), t.n("adm"))
    assert (n["repo"], n["memory"], n["doc"], n["job"]) == (1, 1, 1, 1) and knowledge.load_file(str(f), t.n("adm"))["job"] == 0
    after = t.job(jid, "mate")
    assert after["outcome"] == "solved" and after["fix"] == "재시작" and after["memory"] and [m["text"] for m in after["msgs"]] == [m["text"] for m in before["msgs"]]
    assert next(d for d in t.call("GET", "/api/desks", "mate")["desks"] if d["id"] == after["store_id"])["docs"][0]["name"] == "절차.md"


def test_notice(t, model, monkeypatch):
    """답이 준비되면 부탁한 사람에게 알림. 내용을 보내지 않는 메신저에는 번호만."""
    db.run("INSERT INTO messenger_links(platform,sender,chat,user_id,created_at) VALUES ('telegram',%s,'c',%s,now() - interval '1 hour')", t.tag, t.ids["dev"])
    jid = t.new()
    t.work(jid)
    for detail in (False, True):
        got = [x[3] for x in messenger.notices("telegram", detail) if f"job:{jid}" in x[2]]
        assert len(got) == 1 and (ASK["title"] in got[0]) == detail


def test_worker_loop(t, model, monkeypatch):
    """코드 작업이 없을 때 worker 가 업무를 처리."""
    jid, real = t.new(), jobs.process
    monkeypatch.setattr(worker.signal, "signal", lambda *a: None)
    monkeypatch.setattr(worker, "claim", lambda: None)                                            # 다른 시험이 남긴 작업은 건드리지 않음
    monkeypatch.setattr(worker, "recover", lambda: 0)
    monkeypatch.setattr(worker.collab, "sweep", lambda: None)
    monkeypatch.setattr(jobs, "process", lambda j: (real(j), worker._stop.set()))
    try:
        worker.main()
    finally:
        worker._stop.clear()
    assert t.job(jid)["status"] == "review" and t.job(jid)["answer"]


def test_marks_follow_answer(t, model):
    """사람의 표시는 그때 보고 있던 답의 절차로 기록. 다시 부탁한 답이 오류로 끝나도 앞의 답이 유지됨."""
    jid = t.new()
    assert t.work(jid)["round"] == 1
    model.reply = lambda ms: PermissionError("시험용 오류")
    t.call("POST", f"/api/jobs/{jid}/report", steps=[{"no": 1, "state": "done"}], text="결과 기록", again=True)
    j = t.work(jid)
    assert j["round"] == 2 and j["error"] and j["marks"]["1"]["state"] == "done" and len(j["answer"]["steps"]) == 2
    t.call("POST", f"/api/jobs/{jid}/report", steps=[{"no": 2, "state": "done", "note": "여유 공간 확보"}])
    assert t.job(jid)["error"]                    # 결과만 저장하면 오류 표시는 유지
    tried = jobs._tried(jobs.get(jid))
    assert len(tried["done"]) == 2 and "여유 공간 확보" in tried["done"][1] and not tried["before"]
    # 답을 바꿔 다시 받으면 이전 표시는 새 답의 절차에 붙지 않음
    model.reply = None
    t.call("POST", f"/api/jobs/{jid}/retry", worker=t.ids["ai2"], checkers=[])
    j = t.work(jid)
    assert j["round"] == 3 and not j["error"] and not j["marks"] and j["answer"]["alone"]
    t.call("POST", f"/api/jobs/{jid}/retry", worker=t.ids["ai1"], checkers=[])
    j = t.work(jid)
    assert j["round"] == 4 and not j["marks"] and not jobs._tried(jobs.get(jid))["done"]


def test_reopen_without_answer(t):
    jid = t.new()
    t.call("POST", f"/api/jobs/{jid}/stop")
    t.call("POST", f"/api/jobs/{jid}/reopen")
    assert t.job(jid)["status"] == "queued" and t.work(jid)["answer"]
