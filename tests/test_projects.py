"""웹의 팀 구성 시험: 사람 팀원, 프로젝트, 담당 구역, 팀 대화의 작업 카드. 실행: scripts/dev.sh test tests/test_projects.py"""
import os

import pytest

if os.environ.get("TEAMCODE_TEST") != "1":
    pytest.skip("TEAMCODE_TEST=1 필요", allow_module_level=True)

from test_members import FIX, env, get, http, key, member, post  # noqa: F401
from test_talk import box, say

from teamcode import db, members


def uid(name):
    return db.row("SELECT id FROM users WHERE name=%s", name)["id"]


def drop(who, path, code=200):
    r = http.delete(path, headers=who)
    assert r.status_code == code, r.text
    return r.json()


def test_person(env):                                                                       # noqa: F811
    h, tag, demo, side = env["h"], env["tag"], env["demo"]["name"], env["side"]["name"]
    for who in ("dev", "rev"):                                                              # 관리자만 가능
        post(h[who], "/api/people", {"name": f"x-{tag}"}, 403)
        post(h[who], f"/api/people/{uid(f'dev-{tag}')}", {"action": "off"}, 403)
        post(h[who], "/api/projects", {"name": f"x-{tag}", "repos": [], "people": []}, 403)
        post(h[who], "/api/modules", {"repo": demo, "name": "x", "paths": ["src/"], "owners": []}, 403)
    adm = h["adm"]
    p = post(adm, "/api/people", {"name": f"new-{tag}", "role": "user", "repos": [demo]}, 201)
    new = key(p["key"])
    assert get(new, "/api/me")["name"] == f"new-{tag}" and [r["name"] for r in get(new, "/api/repos")] == [demo]
    assert p["key"] not in str(db.rows("SELECT * FROM users WHERE id=%s", p["id"])) + str(db.rows("SELECT * FROM audit_logs ORDER BY id DESC LIMIT 3"))      # 접속 키 원문 미보관
    post(adm, "/api/people", {"name": f"new-{tag}"}, 409)
    post(adm, "/api/people", {"name": "띄어 쓰기"}, 409)
    post(adm, "/api/people", {"name": f"y-{tag}", "repos": ["없는-저장소"]}, 409)
    # 저장소와 권한 변경, 키 재발급
    post(adm, f"/api/people/{p['id']}", {"action": "edit", "role": "reviewer", "repos": [side]})
    assert get(new, "/api/me")["role"] == "reviewer" and [r["name"] for r in get(new, "/api/repos")] == [side]
    again = key(post(adm, f"/api/people/{p['id']}", {"action": "key"})["key"])
    get(new, "/api/me", 401)
    # 중지하면 책임자로 있는 AI 팀원도 중지
    post(adm, f"/api/people/{p['id']}", {"action": "edit", "repos": [demo]})
    ai = member(env, "server", sponsor="new")
    assert post(adm, f"/api/people/{p['id']}", {"action": "off"})["ai"] == [ai["name"]]
    get(again, "/api/me", 401)
    assert not members.get(ai["id"])["active"]
    post(adm, f"/api/people/{p['id']}", {"action": "on"})
    get(again, "/api/me")
    # 본인 계정은 권한·중지·키 변경 불가
    me = uid(f"adm-{tag}")
    for body in ({"action": "off"}, {"action": "key"}, {"action": "edit", "role": "user"}):
        post(adm, f"/api/people/{me}", body, 409)
    post(adm, "/api/people/999999999", {"action": "off"}, 404)


def test_project(env):                                                                      # noqa: F811
    h, tag, demo, side = env["h"], env["tag"], env["demo"]["name"], env["side"]["name"]
    adm, n = h["adm"], [f"{x}-{tag}" for x in ("dev", "rev", "out")]
    ai = member(env, "server")
    r = post(adm, "/api/projects", {"name": f"재고 관리 {tag}", "repos": [demo, side], "people": n}, 201)
    mine = next(p for p in get(adm, "/api/projects") if p["id"] == r["id"])
    team = {t["name"]: t["all"] for t in mine["team"]}
    assert mine["repos"] == sorted([demo, side]) and all(team[x] for x in (f"adm-{tag}", *n)) and team[ai["name"]] is False
    assert {x["name"] for x in get(h["out"], "/api/repos")} >= {demo, side}                 # 팀원은 모든 저장소 사용
    post(adm, "/api/projects", {"name": f"재고 관리 {tag}", "repos": [], "people": []}, 409)
    post(adm, "/api/projects", {"name": "a/b", "repos": [], "people": []}, 409)
    post(adm, "/api/projects", {"name": f"z {tag}", "repos": ["없음"], "people": []}, 409)
    # 저장소 1개 빼기, 사람 빼기. 언급하지 않은 사람은 유지
    post(adm, f"/api/projects/{r['id']}", {"name": f"재고 {tag}", "repos": [demo], "people": [n[0]], "drop": [n[2]]})
    mine = next(p for p in get(adm, "/api/projects") if p["id"] == r["id"])
    team = {t["name"] for t in mine["team"]}
    assert mine["name"] == f"재고 {tag}" and mine["repos"] == [demo] and {n[0], n[1]} <= team and n[2] not in team
    assert db.row("SELECT project_id FROM repos WHERE name=%s", side)["project_id"] is None
    # 책임자 없이 AI 만 넣을 수 없음
    lone = member(env, "server")
    post(adm, f"/api/projects/{r['id']}", {"name": f"재고 {tag}", "repos": [demo, side], "people": [lone["name"]], "drop": [n[0]]}, 409)
    # 담당 구역
    m = post(adm, "/api/modules", {"repo": demo, "name": "주문", "paths": ["/src/main/", ""], "owners": [n[0]]}, 201)
    mine = next(p for p in get(h["dev"], "/api/projects") if p["id"] == r["id"])
    assert [(x["name"], x["paths"], x["owners"]) for x in mine["modules"]] == [("주문", ["src/main/"], [n[0]])]
    for bad in ({"paths": [" "]}, {"paths": ["../x"]}, {"owners": [n[2]]}):
        post(adm, "/api/modules", {"repo": demo, "name": "주문", "paths": ["src/"], "owners": [], **bad}, 409)
    # 규칙이 있으면 삭제 불가
    rid = db.row("INSERT INTO rules(scope,project_id,text,status,created_by) VALUES ('project',%s,'규칙','active',%s) RETURNING id", r["id"], n[0])["id"]
    drop(adm, f"/api/projects/{r['id']}", 409)
    db.run("UPDATE rules SET status='retired' WHERE id=%s", rid)
    drop(h["rev"], f"/api/projects/{r['id']}", 403)
    drop(adm, f"/api/projects/{r['id']}")
    drop(adm, f"/api/modules/{m['id']}")
    assert all(p["id"] != r["id"] for p in get(adm, "/api/projects")) and db.row("SELECT 1 FROM repos WHERE name=%s", demo)


def test_talk_card(env):                                                                    # noqa: F811
    """대화에서 맡긴 작업: 같은 글이 진행 상태를 보여 주고, 상태가 바뀌면 새 소식으로 전달."""
    h, demo = env["h"], env["demo"]["name"]
    ai, mid = member(env, "server"), say(h["dev"], env, "할인 기준을 고칩시다")["id"]
    t = post(h["dev"], "/api/tasks", {"repo": demo, "instruction": FIX, "assignee": ai["name"], "talk_id": mid}, 201)["id"]
    first = box(h["rev"], env)
    c = next(m for m in first["messages"] if m["task"] == t)
    assert c["from"] == ai["name"] and c["bot"] == "task" and c["reply_to"] == mid and c["to"] is None and "작업 대기" in c["text"] and FIX[:20] in c["text"] and c["task_state"] == "queued"
    assert not {"task_text", "task_error", "task_by"} & set(c)
    db.run("UPDATE talks SET updated_at=now()-interval '1 minute' WHERE id=%s", c["id"])
    db.run("UPDATE tasks SET status='failed', error='빌드 실패' WHERE id=%s", t)
    now = [m for m in box(h["rev"], env, after=first["rev"])["messages"] if m["id"] == c["id"]]
    assert len(now) == 1 and now[0]["rev"] > c["rev"] and "작업 실패" in now[0]["text"] and "빌드 실패" in now[0]["text"]
    # 1:1 에서 맡긴 작업은 그 대화에만, 담당 없는 작업은 표시하지 않음
    one = say(h["dev"], env, "이것도 부탁", to=f"rev-{env['tag']}")["id"]
    x = post(h["dev"], "/api/tasks", {"repo": demo, "instruction": FIX, "assignee": ai["name"], "talk_id": one}, 201)["id"]
    assert any(m["task"] == x for m in box(h["rev"], env)["messages"]) and not any(m["task"] == x for m in box(h["adm"], env)["messages"])
    y = post(h["dev"], "/api/tasks", {"repo": demo, "instruction": FIX}, 201)["id"]
    assert not any(m["task"] == y for m in box(h["dev"], env)["messages"])
    db.run("UPDATE tasks SET status='failed', learn=false WHERE id = ANY(%s)", [x, y])
