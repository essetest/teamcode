"""노하우 대화와 자동 정리 시험. 실행: scripts/dev.sh test tests/test_knowhow.py"""
import json
import os
import time

import pytest

if os.environ.get("TEAMCODE_TEST") != "1":
    pytest.skip("TEAMCODE_TEST=1 필요", allow_module_level=True)

from test_members import env, get, http, key, member, post  # noqa: F401
from test_talk import box, say, wait

from teamcode import db, gate, harvest, knowhow, llm, providers, sessions


@pytest.fixture
def model(monkeypatch):
    """reply: 정해 둔 답. 예외이면 그대로 발생."""
    class M:
        seen, reply = [], "답"

        def chat(self, messages, version, tools=None, ctx=None, **kw):
            self.seen.append({"system": messages[0]["content"], "text": messages[-1]["content"], "model": version["name"], "ctx": ctx})
            if isinstance(self.reply, Exception):
                raise self.reply
            return {"role": "assistant", "content": self.reply}
    m = M()
    m.seen = []
    monkeypatch.setattr(llm, "chat", m.chat)
    return m


def ask(who, env, text, store=None, **kw):
    qid = post(who, "/api/talk/ask", {"store_id": store or env["demo"]["id"], "text": text, **kw}, 201)["id"]
    if store is None:
        return wait_bot(who, env["demo"]["id"], qid)
    return wait_bot(who, store, qid)


def wait_bot(who, store, qid):
    for _ in range(100):
        r = [m for m in get(who, "/api/talk", store_id=store, bots=1)["messages"] if m["reply_to"] == qid]
        if r and r[0]["state"] != "writing":
            return r[0]
        time.sleep(0.05)
    raise AssertionError("답 없음")


def note(who, store, title, text, outcome="success"):
    return post(who, "/api/memories", {"store_id": store, "title": title, "text": text, "outcome": outcome}, 201)["id"]


def test_ask(env, model):                                                                    # noqa: F811
    dev, rev, r, tag = env["h"]["dev"], env["h"]["rev"], env["demo"]["id"], env["tag"]
    mid = note(dev, r, "정산 배치 잠금 오류", "정산 배치는 새벽 두시 이후 실행해야 잠금 오류가 없음", "failure")
    model.reply = f"새벽 두시 이후에 실행합니다. #{mid} 그리고 #987654321 password=abcd1234"
    a = ask(dev, env, "정산 배치 잠금 오류 왜 났어?")
    assert a["bot"] == "knowhow" and a["state"] == "ok" and f"#{mid}" in a["text"] and "987654321" not in a["text"] and "abcd1234" not in a["text"]
    assert mid in [c["id"] for c in a["cases"]] and a["cases"][0].keys() >= {"title", "outcome", "lesson"}
    assert "새벽 두시" in model.seen[0]["text"] and model.seen[0]["ctx"]["purpose"] == "노하우 대화"
    # 본인만 조회. 0.1.7 확장에는 전달하지 않음
    assert a["id"] not in [m["id"] for m in get(rev, "/api/talk", store_id=r, bots=1)["messages"]]
    assert a["id"] not in [m["id"] for m in box(dev, env)["messages"]] and "#knowhow" not in box(dev, env)["reads"]
    post(dev, "/api/talk/read", {"store_id": r, "room": "#knowhow", "last_id": a["id"]})
    assert get(dev, "/api/talk", store_id=r, bots=1)["reads"]["#knowhow"] == a["id"]
    # 이어지는 질문에는 앞의 질문과 답을 함께 전달
    b = ask(dev, env, "그 이유는?")
    assert "정산 배치 잠금 오류 왜 났어?" in model.seen[-1]["text"] and mid in [c["id"] for c in b["cases"]]
    # 관련이 적은 사례만 있으면 AI 에게 그렇다고 알림
    n = len(model.seen)
    model.reply = "관련 노하우 없음"
    c = ask(dev, env, "정산 화면 글꼴 크기 색상 배경 여백 버튼 위치 아이콘 모양 그림자 변경 요청 접수 담당자")
    assert c["text"] == "관련 노하우 없음" and len(model.seen) == n + 1 and "점수가 낮음" in model.seen[-1]["text"], c["text"]
    # 다른 저장소의 노하우는 나오지 않음, 권한 없는 저장소
    post(env["h"]["out"], "/api/talk/ask", {"store_id": r, "text": "정산"}, 404)
    # 질문을 지우면 답도 삭제
    assert http.delete(f"/api/talk/{a['reply_to']}", headers=dev).status_code == 200
    assert next(m for m in get(dev, "/api/talk", store_id=r, bots=1)["messages"] if m["id"] == a["id"])["state"] == "deleted"


def test_ask_without_ai(env, model, monkeypatch):                                            # noqa: F811
    dev, tag = env["h"]["dev"], env["tag"]
    own = post(dev, "/api/workspace/resolve", {"folder_key": f"{tag}0123456789abc0de", "label": "개인", "remotes": []})["store_id"]
    a = ask(dev, env, "휴가 신청 방법", own)                                                    # 개인 폴더에서도 사용 가능. 노하우가 없으면 AI 를 부르지 않음
    assert "아직 저장된 노하우가 없습니다" in a["text"] and not model.seen
    mid = note(dev, own, "인증서 갱신 순서", "인증서 갱신은 프록시를 먼저 재시작")
    a = ask(dev, env, "점심 메뉴 추천", own)
    assert "찾지 못했습니다" in a["text"] and [c["id"] for c in a["cases"]] == [mid] and not model.seen
    model.reply = RuntimeError("모델 서버 오류 500 token=abcd1234efgh")
    a = ask(dev, env, "인증서 갱신 순서 알려줘", own)
    assert a["state"] == "ok" and "인증서 갱신 순서" in a["text"] and "그대로 표시" in a["text"] and "abcd1234efgh" not in a["text"] and a["cases"]
    n = len(model.seen)
    monkeypatch.setattr(llm, "choices", lambda *_: [])                                       # 허용된 AI 없음
    a = ask(dev, env, "인증서 갱신 순서 알려줘", own)
    assert "허용된 모델 없음" in a["text"] and a["cases"] and len(model.seen) == n


def test_external_sharing(env, model, monkeypatch):                                          # noqa: F811
    """외부 AI 에는 전송을 허용한 저장소의 노하우만 전달."""
    dev, r = env["h"]["dev"], env["demo"]["id"]
    note(dev, r, "야간 백업 경로", "야간 백업 경로는 비밀저장소")
    v = {**llm.pick_version("x"), "provider": "openai"}
    monkeypatch.setattr(llm, "choose", lambda *_: v)
    monkeypatch.setattr(providers, "shareable", lambda ids, p: [])
    a = ask(dev, env, "야간 백업 경로 어디야")
    assert a["cases"] and all("비밀저장소" not in s["text"] for s in model.seen)


def test_harvest_room(env, model):                                                           # noqa: F811
    dev, rev, r, tag = env["h"]["dev"], env["h"]["rev"], env["demo"]["id"], env["tag"]
    db.run("INSERT INTO talk_notes(repo_id,last_id) SELECT %s, coalesce(max(id),0) FROM talks ON CONFLICT (repo_id) DO UPDATE SET last_id=excluded.last_id", r)
    a = say(dev, env, "주문 번호는 앞으로 날짜와 일련번호로 정하자. 중복 조회가 느려서 그래 token=abcd1234efgh")["id"]
    b = say(rev, env, "좋아요 그렇게 합시다")["id"]
    secret = say(dev, env, "1:1 로만 하는 이야기 정하자", to=f"rev-{tag}")["id"]
    good = {"kind": "결정", "title": "주문 번호는 날짜와 일련번호", "text": "주문 번호는 날짜와 일련번호로 정함. 중복 조회가 느린 문제 때문", "from": [a, b]}
    model.reply = "정리 결과입니다.\n```json\n" + json.dumps([
        good, {**good, "title": "쿠버네티스 자동 확장 설정", "text": "클러스터 노드를 자동으로 늘리도록 구성함"},      # 대화에 없는 내용
        {**good, "title": "없는 글을 근거로 씀", "from": [1, secret]}, {**good, "kind": "etc"}, {"title": 3}], ensure_ascii=False) + "\n```"
    assert harvest.room(r) == [] and not model.seen      # 대화가 진행 중이면 기다림
    db.run("UPDATE talks SET updated_at=now() - interval '11 minutes' WHERE repo_id=%s AND id >= %s", r, a)
    harvest.room(r)
    assert len(model.seen) == 1 and "1:1 로만" not in model.seen[0]["text"] and "abcd1234efgh" not in model.seen[0]["text"]
    ms = {m["title"]: m for m in get(rev, "/api/memories", store_id=r)}
    m = ms["주문 번호는 날짜와 일련번호"]
    assert m["flag_names"] == ["대화에서 자동 정리"] and m["author"] == f"dev-{tag}" and m["outcome"] == "success" and "쿠버네티스 자동 확장 설정" not in ms and "없는 글을 근거로 씀" not in ms
    assert m["id"] in [x["id"] for x in get(rev, "/api/memories", store_id=r, flagged=True)]
    [n] = [x for x in box(rev, env)["messages"] if x["bot"] == "note"]
    assert n["cases"][0]["id"] == m["id"] and "노하우 1건" in n["text"]
    assert m["id"] in [x["id"] for x in sessions.find_knowledge("주문 번호 형식 날짜", r, [r])]            # 바로 참고
    # 안내 글은 다시 정리하지 않음
    db.run("UPDATE talks SET updated_at=now() - interval '1 hour' WHERE repo_id=%s", r)
    assert harvest.room(r) == [] and len(model.seen) == 1
    # 확인 전에 원문을 지우면 노하우도 삭제, 확인 완료한 노하우는 유지
    http.delete(f"/api/talk/{a}", headers=dev)
    assert m["id"] not in [x["id"] for x in get(rev, "/api/memories", store_id=r)]
    c = say(dev, env, "배포 전에 캐시 비우기 금지. 접속이 몰려 장애가 났음")["id"]
    model.reply = json.dumps([{"kind": "주의", "title": "배포 전 캐시 비우기 금지", "text": "접속이 몰려 장애가 났음", "from": [str(c)]}], ensure_ascii=False)
    [s] = post(rev, "/api/talk/harvest", {"store_id": r})["saved"]                            # 직접 실행은 기다리지 않음
    post(dev, f"/api/memories/{s['id']}", {"action": "keep"})
    http.delete(f"/api/talk/{c}", headers=dev)
    [m] = [x for x in get(rev, "/api/memories", store_id=r) if x["id"] == s["id"]]
    assert m["flags"] == [] and m["outcome"] == "failure"


def test_harvest_failure(env, model):                                                        # noqa: F811
    dev, r = env["h"]["dev"], env["demo"]["id"]
    harvest.room(r, True)
    x = say(dev, env, "로그 보관 기간은 구십일로 정하자. 감사 기준이 그렇습니다")["id"]
    last = lambda: db.row("SELECT * FROM talk_notes WHERE repo_id=%s", r)                    # noqa: E731
    model.reply = RuntimeError("중단")
    assert post(dev, "/api/talk/harvest", {"store_id": r}, 502)["detail"]
    assert last()["last_id"] < x and last()["busy_until"] is None                             # 모델이 멈췄으면 다음에 다시 시도
    model.reply = "JSON 이 아닌 답"
    n = len(model.seen)
    assert harvest.room(r, True) == [] and len(model.seen) == n + 2 and last()["last_id"] >= x  # 형식 오류는 한 번 더 요청한 뒤 건너뜀
    db.run("UPDATE talk_notes SET busy_until=now() + interval '1 minute' WHERE repo_id=%s", r)
    assert "정리하는 중" in post(dev, "/api/talk/harvest", {"store_id": r}, 403)["detail"]
    db.run("UPDATE talk_notes SET busy_until=NULL WHERE repo_id=%s", r)


def test_harvest_chats(env, model):                                                          # noqa: F811
    dev, r, tag = env["h"]["dev"], env["demo"]["id"], env["tag"]
    db.run("UPDATE sessions SET noted_at=now() WHERE noted_at IS NULL")
    uid = db.row("SELECT id FROM users WHERE name=%s", f"dev-{tag}")["id"]
    sid = f"h{tag}abcdef0123456789"
    db.run("""INSERT INTO sessions(id,user_id,repo_id,instruction,answer,status,outcome,created_at,closed_at) VALUES
        (%s,%s,%s,'우리 팀은 금액 계산에 실수형을 쓰지 않아. 반올림 오차로 정산이 틀렸어. 기억해','네, 알겠습니다. 비관적 잠금을 권합니다','closed','unrated',now() - interval '1 hour',now() - interval '1 hour')""", sid, uid, r)
    model.reply = json.dumps([{"kind": "주의", "title": "금액 계산에 실수형 금지", "text": "반올림 오차로 정산이 틀렸음", "from": [1]},
                              {"kind": "결정", "title": "비관적 잠금 권장", "text": "비관적 잠금을 권합니다", "from": [2]}], ensure_ascii=False)       # AI 만 말한 내용
    assert harvest.chats() == 1 and harvest.chats() == 0 and len(model.seen) == 1
    assert db.row("SELECT title FROM memories WHERE ref=%s", f"chat:{sid}#0")["title"] == "금액 계산에 실수형 금지"
    db.run("INSERT INTO session_events(session_id,seq,type,data) VALUES (%s,1,'feedback','{\"good\": true}')", sid)
    sessions.close(sid)                                                                      # 나중에 평가하면 평가 결과로 대체
    assert not db.row("SELECT 1 FROM memories WHERE ref=%s", f"chat:{sid}#0") and db.row("SELECT 1 FROM memories WHERE session_id=%s", sid)


def test_parse_and_pick():
    assert harvest.parse("[1] 을 보면\n[{\"a\": 1}] 끝") == [{"a": 1}] and harvest.parse("<think>[{}]</think>[]") == [] and harvest.parse("없음") is None
    lines = {1: {"who": "가", "human": True, "text": "배치 시각은 두시로 정함"}, 2: {"who": "AI", "human": False, "text": "배치 시각은 두시로 정함"}}
    item = {"kind": "결정", "title": "배치 시각은 두시", "text": "배치 시각은 두시로 정함", "from": ["1"]}
    assert harvest.pick([item, item], lines)[0]["from"] == [1] and len(harvest.pick([item, item], lines)) == 1
    assert harvest.pick([{**item, "from": [2]}], lines) == [] == harvest.pick([{**item, "from": "1"}], lines)
    assert knowhow.plain([], [], "found", "알림") == "알림"


@pytest.fixture
def curator(env):                                                                            # noqa: F811
    """따로 지정한 노하우 AI. 시험 뒤 원래대로 복원."""
    name = f"know-{env['tag']}"
    gate.register(name, "know-model", None, None)
    before = db.row("SELECT id FROM model_versions WHERE knowhow")
    with db.pool().connection() as c:
        c.execute("UPDATE model_versions SET knowhow=false WHERE knowhow")
        c.execute("UPDATE model_versions SET knowhow=true WHERE name=%s", (name,))
    yield name
    db.run("UPDATE model_versions SET knowhow=false, status='retired' WHERE name=%s", name)
    if before:
        db.run("UPDATE model_versions SET knowhow=true WHERE id=%s", before["id"])


def test_knowhow_ai(env, model, curator, monkeypatch):                                       # noqa: F811
    """노하우 AI 는 추출·요약·답변만, 메인 AI 는 대화와 팀 대화."""
    dev, r, main = env["h"]["dev"], env["demo"]["id"], llm.pick_version("nightly")["name"]
    mid = note(dev, r, "캐시 만료 오류", "캐시 만료 시간은 십분 이하로 설정", "failure")
    ask(dev, env, "캐시 만료 오류 해결 방법", model=main)                                       # 이전 확장이 모델 이름을 보내도 노하우 AI 가 답함
    assert model.seen[-1]["model"] == curator
    db.run("UPDATE memories SET lesson=NULL WHERE id=%s", mid)
    model.reply = "상황: 캐시\n시도: 설정\n결과: 실패\n교훈: 십분 이하"
    assert sessions.distill(mid) and model.seen[-1]["model"] == curator
    model.reply = "[]"
    harvest.extract(r, {1: {"who": "a", "human": True, "text": "캐시 만료는 십분으로 결정"}})
    assert model.seen[-1]["model"] == curator
    say(dev, env, "@AI 안녕")
    for _ in range(100):
        if model.seen[-1]["ctx"]["purpose"] == "팀 대화":
            break
        time.sleep(0.05)
    assert model.seen[-1]["ctx"]["purpose"] == "팀 대화" and model.seen[-1]["model"] != curator
    assert get(dev, "/api/talk", store_id=r, bots=1)["knowhow_ai"]["name"] == curator and curator not in [v["name"] for v in llm.choices("dev", [r])]
    gate.set_stage(main, "active", "test")                                                    # 메인 AI 를 바꿔도 노하우 AI 는 유지
    assert llm.knowhow_ai()["name"] == curator
    # 외부 서비스인데 전송이 허용되지 않은 저장소: 메인 AI 로 몰래 바꾸지 않고 찾은 사례만 표시
    monkeypatch.setattr(providers, "is_external", lambda p: True)
    monkeypatch.setattr(providers, "allowed", lambda ids: set())
    n = len(model.seen)
    with pytest.raises(PermissionError):
        llm.for_knowhow([r])
    assert "노하우 AI" in ask(dev, env, "캐시 만료 오류 해결 방법")["text"] and len(model.seen) == n


def test_assign_knowhow_ai(env):                                                             # noqa: F811
    adm = env["h"]["adm"]
    before = db.row("SELECT provider, name FROM model_versions WHERE knowhow")
    try:
        post(adm, "/api/ai/assign", {"target": "knowhow"})
        assert get(adm, "/api/ai")["knowhow"]["inherits"] and llm.for_knowhow([env["demo"]["id"]])["name"] == llm.pick_version("nightly")["name"]
        post(adm, "/api/ai/assign", {"target": "knowhow", "connection": "local"})
        s = get(adm, "/api/ai")
        assert not s["knowhow"]["inherits"] and s["knowhow"]["connection"] == "local" and "노하우 AI" in next(c for c in s["connections"] if c["name"] == "local")["used_by"]
        post(env["h"]["dev"], "/api/ai/assign", {"target": "knowhow"}, 403)
        post(adm, "/api/members", {"name": "knowhow", "runner": "server", "sponsor": f"adm-{env['tag']}"}, 409)
    finally:
        with db.pool().connection() as c:
            c.execute("UPDATE model_versions SET knowhow=false WHERE knowhow")
            if before:
                c.execute("UPDATE model_versions SET knowhow=true WHERE name=%s", (before["name"],))
