"""메신저 연동 시험. 실제 서비스 대신 같은 형식의 모의 서버 사용. 실행: scripts/dev.sh test tests/test_messenger.py"""
import json
import os
import re
import threading
import time
import uuid

import pytest

if os.environ.get("TEAMCODE_TEST") != "1":
    pytest.skip("TEAMCODE_TEST=1 필요", allow_module_level=True)

import uvicorn
from fastapi import FastAPI, Request, WebSocket

from teamcode import db, messenger, team
from teamcode.config import Cfg, load

BOX: dict[str, list] = {"telegram": [], "slack": [], "mattermost": []}      # 사용자 → 봇
SENT: list = []                                                            # 봇 → 사용자
ACK: list = []
mock = FastAPI()


@mock.post("/botTOK/{method}")
async def telegram(method: str, req: Request):
    b = await req.json()
    if method == "sendMessage":
        SENT.append(("telegram", b["chat_id"], b["text"]))
        return {"ok": True, "result": {}}
    out = [m for m in BOX["telegram"] if m["update_id"] >= b["offset"]]
    if not out:
        import asyncio
        await asyncio.sleep(0.1)
    return {"ok": True, "result": out}


@mock.post("/slack/{method}")
async def slack(method: str, req: Request):
    auth, b = req.headers["authorization"], await req.json()
    if method == "apps.connections.open":
        return {"ok": auth == "Bearer xapp", "url": f"ws://127.0.0.1:{PORT}/slack-ws", "error": "invalid_auth"}
    SENT.append(("slack", b["channel"], b["text"]))
    return {"ok": auth == "Bearer xoxb"}


async def _ws(ws: WebSocket, key: str):
    import asyncio
    await ws.accept()
    n = 0
    while True:
        while n < len(BOX[key]):
            await ws.send_text(json.dumps(BOX[key][n]))
            n += 1
            if key == "slack":
                ACK.append(json.loads(await ws.receive_text()))
        await asyncio.sleep(0.05)


@mock.websocket("/slack-ws")
async def slack_ws(ws: WebSocket):
    await _ws(ws, "slack")


@mock.websocket("/mm/api/v4/websocket")
async def mm_ws(ws: WebSocket):
    assert ws.headers["authorization"] == "Bearer mmtok"
    await _ws(ws, "mattermost")


@mock.get("/mm/api/v4/users/me")
def mm_me():
    return {"id": "bot"}


@mock.post("/mm/api/v4/posts")
async def mm_post(req: Request):
    b = await req.json()
    SENT.append(("mattermost", b["channel_id"], b["message"]))
    return {"id": "p"}


PORT = 0


@pytest.fixture(scope="module")
def server():
    global PORT
    s = uvicorn.Server(uvicorn.Config(mock, port=0, log_level="error"))
    threading.Thread(target=s.run, daemon=True).start()
    while not s.started:
        time.sleep(0.05)
    PORT = s.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{PORT}"
    messenger._stop.set()
    s.should_exit = True


@pytest.fixture
def people():
    tag, out = uuid.uuid4().hex[:6], {}
    repo = db.row("INSERT INTO repos(name,git_url) VALUES (%s,'x') RETURNING id", f"ms-{tag}")["id"]
    for n, role in (("dev", "user"), ("rev", "reviewer")):
        out[n] = db.row("INSERT INTO users(name,role,key_hash) VALUES (%s,%s,%s) RETURNING id,name,role", f"{n}-{tag}", role, uuid.uuid4().hex)
        db.run("INSERT INTO repo_members VALUES (%s,%s)", repo, out[n]["id"])
    return {**out, "repo": repo, "name": f"ms-{tag}", "tag": tag}


def test_commands(people):
    dev, rev, t = people["dev"], people["rev"], people["tag"]
    say = lambda who, text, detail=True: messenger.handle("mattermost", f"{who}{t}", f"c-{who}{t}", text, detail)        # noqa: E731
    assert "연결되지 않은" in say("d", "상태") and "연결되지 않은" in say("d", "노하우 환율")
    code = messenger.new_code(dev["id"])
    assert "오류" in say("d", "연결 WRONG")
    assert "연결 완료" in say("d", f"연결 {code.lower()}") and "오류" in say("x", f"연결 {code}")                           # 1회용
    say("r", f"연결 {messenger.new_code(rev['id'])}")
    # 작업 지시·상태
    out = say("d", f"맡기기 {people['name']} 할인 기준 오류 수정 password=abcd1234")
    tid = out.split()[1].rstrip(".")
    assert db.row("SELECT status, instruction FROM tasks WHERE id=%s", tid)["status"] == "queued"
    assert tid in say("d", "상태") and "abcd1234" not in say("d", "상태") and "할인" not in say("d", "상태", False)
    assert "대기" in say("r", f"작업 {tid}") and "저장소 없음" in say("d", "맡기기 없는저장소 무언가 수정")
    # 알림: 끝난 작업 1회, 내 제안을 뺀 승인 요청
    db.run("UPDATE tasks SET status='review' WHERE id=%s", tid)
    r = team.propose(dev, [people["repo"]], "repo", people["repo"], f"금액은 long 사용 {t}\n```java\nlong secretCode;\n```", None)
    ns = [n for n in messenger.notices("mattermost", True) if n[1].endswith(t)]
    assert {n[2] for n in ns} == {f"task:{tid}:review", f"rule:{r['id']}"}
    rule = next(n[3] for n in ns if n[2].startswith("rule"))
    assert "long 사용" in rule and "secretCode" not in rule
    assert not any("long 사용" in n[3] or "할인" in n[3] for n in messenger.notices("mattermost", False))                 # 내용 없이 번호만
    for n in ns:
        db.run("INSERT INTO messenger_sent(link_id,key) VALUES (%s,%s)", n[0], n[2])
    assert not [n for n in messenger.notices("mattermost", True) if n[1].endswith(t)]
    # 승인: 권한 있는 사람만. 내용을 보내지 않는 메신저에서는 승인 불가
    assert "아님" in say("d", f"승인 {r['id']}") and "웹 화면" in say("r", f"승인 {r['id']}", False)
    assert str(r["id"]) in say("r", "승인 대기") and "승인" in say("r", f"승인 #{r['id']}")
    assert db.row("SELECT status, approved_by FROM rules WHERE id=%s", r["id"]) == {"status": "active", "approved_by": rev["name"]}
    # 노하우: 코드 제외
    from teamcode import index
    db.run("INSERT INTO memories(repo_id,title,content,lesson,outcome,tsv) VALUES (%s,%s,'x',%s,'failure',to_tsvector('simple',%s))", people["repo"], f"환율 소수점 {t}",
           "교훈: 반올림 금지\nreturn Math.round(x);\n`BigDecimal.ONE`", " ".join(index.tokens(f"환율 소수점 {t}")))
    got = say("d", "노하우 환율 소수점")
    assert "반올림 금지" in got and "Math.round" not in got and "BigDecimal" not in got
    assert "웹 화면" in say("d", "노하우 환율", False)
    assert "사용할 수 있는 말" in say("d", "안녕") and "해제 완료" in say("d", "해제") and "연결되지 않은" in say("d", "상태")
    db.run("UPDATE users SET active=false WHERE id=%s", rev["id"])
    assert "연결되지 않은" in say("r", "상태")                                                                           # 중지한 사용자 즉시 차단


def test_languages(people, monkeypatch):
    """영어·일본어 명령은 서버 언어와 관계없이 사용 가능, 답은 서버의 기본 언어."""
    t = people["tag"] if isinstance(people, dict) else people
    say = lambda text: messenger.handle("mattermost", f"none{t}", "c-none", text, True)        # noqa: E731
    ko = say("상태")
    assert say("status") == say("状態") == ko
    monkeypatch.setenv("TEAMCODE_LANG", "en")
    en = say("status")
    monkeypatch.setenv("TEAMCODE_LANG", "ja")
    ja = say("status")
    assert len({ko, en, ja}) == 3 and not re.search("[가-힣]", en + ja)


def test_code_guess_limit(people):
    s = uuid.uuid4().hex
    assert ["초과" in messenger.handle("slack", s, "c", "연결 AAAA", True) for _ in range(7)] == [False] * 5 + [True] * 2
    code = messenger.new_code(people["dev"]["id"])
    db.run("UPDATE messenger_codes SET expires_at = now() - interval '1 second' WHERE user_id=%s", people["dev"]["id"])
    assert "만료" in messenger.handle("slack", s + "b", "c", f"연결 {code}", True)


def test_transports(server, people, monkeypatch):
    monkeypatch.setitem(load(), "messenger", Cfg({"enabled": True, "poll_seconds": 1, "platforms": {}}))
    t = people["tag"]
    code = {p: messenger.new_code(u["id"]) for p, u in (("telegram", people["dev"]), ("slack", people["rev"]))}
    BOX["telegram"] += [{"update_id": 1, "message": {"from": {"id": 7}, "chat": {"id": -5, "type": "group"}, "text": "도움말"}},        # 단체방: 무시
                        {"update_id": 2, "message": {"from": {"id": f"7{t}"}, "chat": {"id": f"70{t}", "type": "private"}, "text": f"/연결 {code['telegram']}"}}]
    ev = lambda **k: {"envelope_id": uuid.uuid4().hex, "type": "events_api", "payload": {"event": {"type": "message", "channel_type": "im", "channel": f"D{t}", **k}}}      # noqa: E731
    BOX["slack"] += [ev(bot_id="B1", text="봇"), ev(user="U0", channel_type="channel", text="공개 채널"), ev(user=f"U{t}", text=f"연결 {code['slack']}")]
    post = lambda **k: {"event": "posted", "data": {"channel_type": "D", "post": json.dumps({"channel_id": f"M{t}", "message": "상태", **k})}}                      # noqa: E731
    BOX["mattermost"] += [{"event": "hello", "data": {}}, post(user_id="bot"), post(user_id="U9")]
    messenger.start("telegram", {"url": server, "token": "TOK"})
    messenger.start("slack", {"url": f"{server}/slack", "bot_token": "xoxb", "app_token": "xapp"})
    messenger.start("mattermost", {"url": f"{server}/mm", "token": "mmtok", "detail": True})
    end = time.time() + 15
    while time.time() < end and len({s[0] for s in SENT}) < 3:
        time.sleep(0.1)
    mine = lambda: [s for s in SENT if str(s[1]).endswith(t)]                                                          # noqa: E731
    got = {(p, str(c)): m for p, c, m in mine()}
    assert "연결 완료" in got["telegram", f"70{t}"] and "연결 완료" in got["slack", f"D{t}"] and "연결되지 않은" in got["mattermost", f"M{t}"]
    assert len(mine()) == 3 and len(ACK) == 3
    tid = f"T-{t}"
    db.run("INSERT INTO tasks(id,user_id,repo_id,kind,source,instruction,status) VALUES (%s,%s,%s,'fix','agent','비밀 지시','failed')", tid, people["dev"]["id"], people["repo"])
    while time.time() < end and len(mine()) < 4:
        time.sleep(0.1)
    assert mine()[3][0] == "telegram" and mine()[3][2] == f"{tid} 실패"                                                       # detail 미설정: 번호와 상태만
    time.sleep(1.5)
    assert len(mine()) == 4                                                                                               # 중복 발송 없음
