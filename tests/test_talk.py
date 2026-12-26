"""팀 대화 시험: 공개 범위, AI 의 답, 외부 AI 프로그램, 확장용 도구 목록. 실행: scripts/dev.sh test tests/test_talk.py"""
import os
import re
import time

import pytest

if os.environ.get("TEAMCODE_TEST") != "1":
    pytest.skip("TEAMCODE_TEST=1 필요", allow_module_level=True)

from test_members import env, get, http, key, member, post  # noqa: F401

from teamcode import client, db, llm, mcp, talk


def say(who, env, text, code=201, **kw):
    return post(who, "/api/talk", {"store_id": env["demo"]["id"], "text": text, **kw}, code)


def box(who, env, **kw):
    return get(who, "/api/talk", store_id=env["demo"]["id"], **kw)


def wait(who, env, mid):
    """부른 AI 의 답."""
    for _ in range(100):
        r = [m for m in box(who, env)["messages"] if m["reply_to"] == mid]
        if r and all(m["state"] != "writing" for m in r):
            return r
        time.sleep(0.05)
    raise AssertionError("답 없음")


@pytest.fixture
def model(monkeypatch):
    seen = []

    def chat(messages, version, tools=None, ctx=None, **kw):
        seen.append({"text": messages[-1]["content"], "system": messages[0]["content"], "model": version["name"], "ctx": ctx})
        return {"role": "assistant", "content": "답변 password=abcd1234 `OrderService.java:6`"}
    monkeypatch.setattr(llm, "chat", chat)
    return seen


def test_scope(env):                                                                        # noqa: F811
    h, tag, r = env["h"], env["tag"], env["demo"]["id"]
    room = say(h["dev"], env, f"@rev-{tag} 배포 순서 확인 부탁 token=abcd1234efgh")["id"]
    direct = say(h["dev"], env, "1:1 내용", to=f"rev-{tag}", refs=[{"path": "a.java", "start": 1, "end": 2, "code": 'pwd="zzzz9999"'}])["id"]
    mine, other, third = box(h["rev"], env), box(h["dev"], env), box(h["adm"], env)
    assert [m["id"] for m in mine["messages"]] == [room, direct] == [m["id"] for m in other["messages"]] and [m["id"] for m in third["messages"]] == [room]     # 관리자도 남의 1:1 조회 불가
    a, b = mine["messages"]
    assert a["called"] and not a["mine"] and "abcd1234efgh" not in a["text"] and b["to"] == f"rev-{tag}" and "zzzz9999" not in b["refs"][0]["code"]
    # 권한이 없는 사람과 폴더
    get(h["out"], "/api/talk", 404, store_id=r)
    say(h["out"], env, "안녕", 404)
    say(h["dev"], env, "안녕", 404, to=f"out-{tag}")
    say(h["dev"], env, "안녕", 404, to=f"dev-{tag}")
    say(h["dev"], env, "   ", 409)
    own = post(h["dev"], "/api/workspace/resolve", {"folder_key": f"{tag}0123456789abcdef", "label": "개인", "remotes": []})["store_id"]
    get(h["dev"], "/api/talk", 409, store_id=own)
    # 볼 수 없는 글에는 답 표시를 남기지 않음
    x = say(h["adm"], env, "답", reply_to=direct)["id"]
    assert next(m for m in box(h["adm"], env)["messages"] if m["id"] == x)["reply_to"] is None
    # 읽음 위치는 본인만 확인하고 뒤로 가지 않음
    post(h["rev"], "/api/talk/read", {"store_id": r, "room": f"dev-{tag}", "last_id": direct})
    post(h["rev"], "/api/talk/read", {"store_id": r, "room": f"dev-{tag}", "last_id": 1})
    assert box(h["rev"], env)["reads"] == {f"dev-{tag}": direct} and f"dev-{tag}" not in box(h["adm"], env)["reads"]
    # 새 글만 조회, 삭제 전달
    rev = box(h["rev"], env)["rev"]
    db.run("UPDATE talks SET updated_at=now() - interval '1 minute' WHERE repo_id=%s", r)
    assert box(h["rev"], env, after=rev)["messages"] == []
    assert http.delete(f"/api/talk/{direct}", headers=h["rev"]).status_code == 404            # 남의 글 삭제 불가
    assert http.delete(f"/api/talk/{direct}", headers=h["dev"]).status_code == 200
    [gone] = box(h["rev"], env, after=rev)["messages"]
    assert (gone["id"], gone["state"], gone["text"], gone["refs"]) == (direct, "deleted", "", [])


def test_mentions():
    ps = [{"id": 1, "name": "홍길동"}, {"id": 2, "name": "홍길"}, {"id": 3, "name": "coder"}]
    ids = lambda t: ([p["id"] for p in talk.mentioned(t, ps)[0]], talk.mentioned(t, ps)[1])          # noqa: E731
    assert ids("@홍길동님 확인") == ([1], False) and ids("@홍길 과 @coder, @coder") == ([2, 3], False)
    assert ids("a@coder.com 과 @coder2 와 @Override") == ([], False)
    assert ids("@AI 설명해줘") == ([], True) and ids("@ai가 답해줘") == ([], True) and ids("@Airflow") == ([], False)


def test_ai_answers(env, model):                                                             # noqa: F811
    dev, rev, tag, r = env["h"]["dev"], env["h"]["rev"], env["tag"], env["demo"]["id"]
    ai, prog = member(env, "server", about="주문 담당"), member(env, "mcp")
    names = {p["name"]: p for p in get(dev, "/api/talk/people", store_id=r)}
    assert names[ai["name"]]["kind"] == "ai" and names[f"dev-{tag}"]["me"] and f"out-{tag}" not in names
    post(rev, "/api/talk", {"store_id": r, "text": "남의 1:1 비밀 이야기", "to": f"adm-{tag}"}, 201)
    s = say(dev, env, f"@{ai['name']} 할인 기준이 어디 있어?")
    assert s["answering"] == [ai["name"]]
    [a] = wait(rev, env, s["id"])                                                            # 전체 대화방의 답은 모두에게 공개
    assert a["from"] == ai["name"] and a["kind"] == "ai" and a["state"] == "ok" and "abcd1234" not in a["text"]
    assert "주문 담당" in model[0]["system"] and "OrderService" in model[0]["text"] and "남의 1:1" not in model[0]["text"] and model[0]["ctx"]["purpose"] == "팀 대화"
    # 1:1 은 부르지 않아도 답하고, 앞의 대화를 이어서 전달
    one = say(dev, env, "첫 질문", to=ai["name"])["id"]
    [b] = wait(dev, env, one)
    assert b["to"] == f"dev-{tag}" and not [m for m in box(rev, env)["messages"] if m["id"] in (one, b["id"])]
    wait(dev, env, say(dev, env, "이어서 질문", to=ai["name"])["id"])
    assert "첫 질문" in model[-1]["text"] and "답변" in model[-1]["text"]
    # 서버 AI, 부르지 않은 글, AI 가 쓴 글
    s = say(dev, env, "@AI 정리해줘")
    assert s["answering"] == ["서버 AI"] and wait(dev, env, s["id"])[0]["from"] == "서버 AI"
    n = len(model)
    assert say(dev, env, "그냥 이야기")["answering"] == [] and say(dev, env, f"@{prog['name']} 봐줘")["answering"] == []
    talk.send({**db.row("SELECT * FROM users WHERE name=%s", prog["name"])}, r, f"@{ai['name']} @AI 답해줘")
    time.sleep(0.2)
    assert len(model) == n


def test_ai_failure_and_limit(env, monkeypatch):                                             # noqa: F811
    dev, ai = env["h"]["dev"], member(env, "vscode")

    def broken(*a, **k):
        raise RuntimeError("모델 서버 오류 500 token=abcd1234efgh")
    monkeypatch.setattr(llm, "chat", broken)
    [a] = wait(dev, env, say(dev, env, "질문", to=ai["name"])["id"])
    assert a["state"] == "failed" and "답하지 못함" in a["text"] and "abcd1234efgh" not in a["text"]
    monkeypatch.setattr(talk._pool, "submit", lambda *a: None)
    first = [say(dev, env, "질문", to=ai["name"])["id"] for _ in range(talk.PENDING)][0]
    assert "기다리는 질문" in say(dev, env, "질문", 403, to=ai["name"])["detail"]
    db.run("UPDATE talks SET updated_at=now() - interval '20 minutes' WHERE state='writing'")      # 서버가 도중에 꺼진 경우
    assert wait(dev, env, first)[0]["state"] == "failed"
    say(dev, env, "다시 질문", to=ai["name"])
    # AI 접속 키로는 VS Code 의 대화 기능 사용 불가
    assert http.get("/api/talk", params={"store_id": env["demo"]["id"]}, headers=ai["h"]).status_code == 403


def test_external_program(env):                                                              # noqa: F811
    dev, tag, m, ai = env["h"]["dev"], env["tag"], member(env, "mcp"), member(env, "server")

    def tool(name, **a):
        r = post(m["h"], "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": a}})["result"]
        return r["isError"], r["content"][0]["text"]
    say(dev, env, "부르지 않은 이야기")
    q, d = say(dev, env, f"@{m['name']} 배치 구조 설명 부탁")["id"], say(dev, env, "1:1 질문", to=m["name"])["id"]
    bad, text = tool("team_messages")
    assert not bad and f"#{q} " in text and f"#{d} " in text and "부르지 않은" not in text
    assert not tool("send_message", text="설명입니다", reply_to=q)[0] and not tool("send_message", text="1:1 답", reply_to=d)[0]
    ms = {x["reply_to"]: x for x in box(dev, env)["messages"] if x["from"] == m["name"]}
    assert ms[q]["to"] is None and ms[d]["to"] == f"dev-{tag}" and tool("team_messages")[1] == "답할 글 없음"
    other = post(env["h"]["rev"], "/api/talk", {"store_id": env["demo"]["id"], "text": "비공개", "to": f"adm-{tag}"}, 201)["id"]
    assert tool("send_message", text="엿보기", reply_to=other)[0]                              # 나에게 온 글이 아니면 존재 여부도 알리지 않음
    assert "끼리는" in tool("send_message", text="안녕", to=ai["name"], repo=env["demo"]["name"])[1]
    assert {"team_messages", "send_message"} <= set(mcp.TOOLS)


def test_client_tools():
    names = lambda *a: {t["function"]["name"] for t in client.config(*a)["tools"]}             # noqa: E731
    assert names() == names(None, "0.1.6") == names(None, "이상한 값") and "ask_user" not in names()
    assert {"ask_user", "update_todo", "send_team_message", "assign_task"} <= names(None, "0.1.7") == names(None, "0.2.0")
    ai = names({"about": ""}, "0.1.7")
    assert "update_todo" in ai and not {"ask_user", "send_team_message", "assign_task"} & ai   # 근무 중인 AI 는 질문·위임 불가


def test_languages(env, model, monkeypatch):                                                # noqa: F811
    """요청한 사람의 언어로 표시. AI 의 답도 물은 사람의 언어. 쓴 글과 저장 내용은 그대로."""
    h, r, hangul = env["h"], env["demo"]["id"], re.compile("[가-힣]")
    en, ja = ({**h["dev"], "X-TeamCode-Lang": x} for x in ("en", "ja"))
    ko_error, en_error, ja_error = (http.get("/api/talk", headers=x, params={"store_id": 999999}).json()["detail"] for x in (h["dev"], en, ja))
    assert hangul.search(ko_error) and not hangul.search(en_error + ja_error) and en_error != ja_error
    assert not hangul.search(http.get("/v1/models", headers={"Authorization": "Bearer x", "X-TeamCode-Lang": "en"}).text)
    mid = post(en, "/api/talk", {"store_id": r, "text": "@AI 결제는 어디에서 처리?"}, 201)["id"]
    wait(h["dev"], env, mid)
    assert "영어" in model[-1]["system"] + model[-1]["text"]
    assert next(m for m in box(en, env)["messages"] if m["id"] == mid)["text"].endswith("결제는 어디에서 처리?")
    db.run("INSERT INTO memories(repo_id,title,content,outcome,lesson,paths,author,tsv) VALUES (%s,'결제 오류','지시: 결제 오류 수정','success','상황: 결제\n교훈: 순서 확인','{}',%s,'')", r, f"dev-{env['tag']}")
    m = next(x for x in http.get("/api/memories", headers=en).json() if x["title"] == "결제 오류")
    assert m["lesson"] == "Situation: 결제\nLesson: 순서 확인"
    # 웹 화면: 쿠키 → 서버 기본 언어 순서
    pages = {x: http.get("/", headers={"Cookie": f"teamcode_lang={x}"}).text for x in ("ko", "en", "ja")}
    assert all(f'<html lang="{x}"' in p for x, p in pages.items()) and "Know-how" in pages["en"] and "ノウハウ" in pages["ja"]
    monkeypatch.setenv("TEAMCODE_LANG", "ja")
    assert http.get("/").text == pages["ja"] and http.get("/api/talk", headers=h["dev"], params={"store_id": 999999}).json()["detail"] == ja_error
