"""메신저 연동: Telegram, Slack, Mattermost. 1:1 대화로 알림 수신, 상태 확인, 작업 지시, 규칙 승인. 실행: python -m teamcode.messenger

이 프로세스가 메신저 서버로 나가서 연결(롱 폴링·웹소켓) → 외부에서 들어오는 포트 불필요.
코드·변경분은 어떤 설정에서도 전송하지 않음. detail: false 인 메신저에는 번호와 상태만 전송.
코드 변경의 승인은 변경분 확인이 필요하므로 웹 화면·VS Code 에서만 가능.
"""
import hashlib
import json
import logging
import re
import secrets
import signal
import threading
import time
from collections import defaultdict, deque

import httpx
from fastapi import HTTPException
from pydantic import ValidationError

from . import db, index, team
from .config import load, vpn_first
from .gateway import TaskIn, create_task, repo_ids
from .i18n import record, tr
from .mask import mask

log = logging.getLogger("teamcode.messenger")
_stop = threading.Event()
STATUS = {"open": "작성 중", "queued": "대기", "running": "작업 중", "verifying": "검증 중", "review": "검토 대기", "approved": "승인", "rejected": "반려", "failed": "실패"}
HELP = """사용할 수 있는 말
상태 - 내 최근 작업
작업 <번호> - 작업 1건의 진행 상태
맡기기 <저장소> [@AI 팀원] <지시> - 작업 지시. @ 생략 시 서버 AI
노하우 <검색어> - 과거 교훈 검색
승인 대기 - 내가 승인할 규칙
승인 <번호> / 거절 <번호> - 규칙 처리
알림 켜기 / 알림 끄기
해제 - 연결 해제
코드 확인과 코드 변경 승인은 웹 화면 또는 VS Code 에서 진행"""
# 영어·일본어 명령 → 한국어 명령. 서버의 언어와 관계없이 모두 사용 가능
WORDS = {"status": "상태", "状態": "상태", "task": "작업", "タスク": "작업", "assign": "맡기기", "run": "맡기기", "依頼": "맡기기", "know-how": "노하우", "knowhow": "노하우",
         "search": "노하우", "ノウハウ": "노하우", "approve": "승인", "承認": "승인", "reject": "거절", "却下": "거절", "unlink": "해제", "解除": "해제", "link": "연결", "連携": "연결"}
PHRASES = {"pending": "승인 대기", "승인대기": "승인 대기", "承認待ち": "승인 대기", "notify on": "알림 켜기", "通知オン": "알림 켜기", "notify off": "알림 끄기", "通知オフ": "알림 끄기"}


def hidden(text: str, limit: int = 300) -> str:
    """메신저로 보낼 글 정리: 비밀값 가림, 코드 조각 제거, 길이 제한."""
    text = re.sub(r"```.*?(```|$)|~~~.*?(~~~|$)", tr("[코드 생략]"), mask(text), flags=re.S)
    text = re.sub(r"`[^`\n]*`", tr("[코드]"), text)
    keep = [x for x in text.splitlines() if not re.search(r"[;{}]\s*$|^\s*(@@|\+\+\+|---|[-+]\s*\w.*[;{(])", x)]
    text = "\n".join(keep).strip()
    return text[:limit] + ("…" if len(text) > limit else "")


# ── 계정 연결 ──────────────────────────────────────────
def new_code(user_id: int) -> str:
    """10분 동안 1회 사용 가능한 연결 코드."""
    code = "".join(secrets.choice("ABCDEFGHJKMNPQRSTUVWXYZ23456789") for _ in range(8))
    db.run("DELETE FROM messenger_codes WHERE user_id=%s OR expires_at < now()", user_id)
    db.run("INSERT INTO messenger_codes VALUES (%s,%s, now() + interval '10 minutes')", hashlib.sha256(code.encode()).hexdigest(), user_id)
    return code


def _link(platform: str, sender: str, chat: str, code: str) -> str:
    r = db.row("DELETE FROM messenger_codes WHERE code_hash=%s AND expires_at > now() RETURNING user_id", hashlib.sha256(code.strip().upper().encode()).hexdigest())
    if not r:
        return tr("코드 오류 또는 만료. 웹 화면에서 새 코드 발급")
    db.run("""INSERT INTO messenger_links(platform,sender,chat,user_id) VALUES (%s,%s,%s,%s)
              ON CONFLICT (platform,sender) DO UPDATE SET chat=excluded.chat, user_id=excluded.user_id, notify=true, created_at=now()""", platform, sender, chat, r["user_id"])
    u = db.row("SELECT name FROM users WHERE id=%s", r["user_id"])
    db.audit(u["name"], "messenger.link", platform)
    return tr(f"{u['name']} 계정 연결 완료\n\n{HELP}")


# ── 지시 처리 ──────────────────────────────────────────
_recent: dict[tuple, deque] = defaultdict(deque)


def _too_many(key: tuple, limit: int, seconds: int) -> bool:
    q, now = _recent[key], time.monotonic()
    while q and q[0] < now - seconds:
        q.popleft()
    q.append(now)
    return len(q) > limit


def handle(platform: str, sender: str, chat: str, text: str, detail: bool) -> str:
    """메시지 1개 → 답장. 연결하지 않은 상대에게는 연결 방법 외 아무것도 알리지 않음."""
    text = text.strip().lstrip("/")
    text = PHRASES.get(text.lower(), text)
    head, _, rest = re.sub("^(\\S+)\u3000", r"\1 ", text).partition(" ")          # 일본어 입력기의 전각 공백 허용
    head, rest = WORDS.get(head.lower(), head), rest.strip()
    if head == "연결":
        return tr("시도 횟수 초과. 1시간 뒤 다시 시도") if _too_many((platform, sender, "link"), 5, 3600) else _link(platform, sender, chat, rest)
    link = db.row("""SELECT l.id, l.notify, u.id AS user_id, u.name, u.role FROM messenger_links l JOIN users u ON u.id=l.user_id
                     WHERE l.platform=%s AND l.sender=%s AND u.active""", platform, sender)
    if not link:
        return tr("연결되지 않은 계정. TeamCode 웹 화면의 도움말에서 코드를 발급한 뒤 '연결 <코드>' 입력")
    if _too_many((platform, sender), 20, 60):
        return tr("요청이 너무 많음. 1분 뒤 다시 시도")
    u = {"id": link["user_id"], "name": link["name"], "role": link["role"]}
    try:
        out = _command(u, link, head, rest, text, detail)
    except HTTPException as e:
        out = tr(str(e.detail))
    except (PermissionError, LookupError) as e:
        out = tr(str(e))
    except ValidationError:
        out = tr("입력 형식 오류. 지시는 5자 이상")
    db.audit(u["name"], "messenger.command", platform, command=head[:20])
    return out


def _command(u: dict, link: dict, head: str, rest: str, text: str, detail: bool) -> str:
    ids = repo_ids(u)
    if head == "상태":
        ts = db.rows("""SELECT t.id, t.status, t.instruction, r.name AS repo FROM tasks t JOIN repos r ON r.id=t.repo_id
                        WHERE t.user_id=%s AND t.source='agent' AND t.collab_id IS NULL ORDER BY t.created_at DESC LIMIT 5""", u["id"])
        return "\n".join(_line(t, detail) for t in ts) or tr("맡긴 작업 없음")
    if head == "작업" and rest:
        t = db.row("""SELECT t.id, t.status, t.grade, t.instruction, r.name AS repo FROM tasks t JOIN repos r ON r.id=t.repo_id WHERE t.id=%s AND t.repo_id = ANY(%s)""", rest, ids)
        if not t:
            return tr("작업 없음 또는 접근 권한 없음")
        v = db.row("SELECT passed FROM verifications WHERE task_id=%s ORDER BY id DESC LIMIT 1", rest)
        return _line(t, detail) + (tr(f"\n검증: {'통과' if v['passed'] else '실패'}") if v else "")
    if head == "맡기기":
        if u["role"] not in ("user", "reviewer", "admin"):
            raise PermissionError("작업 지시 권한 없음")
        repo, _, what = rest.partition(" ")
        if not what:
            return tr("형식: 맡기기 <저장소> [@AI 팀원] <지시>")
        who = None
        if what.startswith("@"):
            who, _, what = what[1:].partition(" ")
        tid = create_task(TaskIn(repo=repo, instruction=what.strip(), assignee=who), u)["id"]
        return tr(f"접수: {tid}") + (tr(f" (담당 {who})") if who else "") + tr(". 끝나면 알림")
    if head == "노하우":
        if not detail:
            return tr(f"이 메신저로는 노하우 내용을 보내지 않도록 설정됨. {vpn_first()}웹 화면에서 확인")
        if not rest:
            return tr("형식: 노하우 <검색어>")
        found = index.search_memories(rest, ids, 5)
        return "\n\n".join(f"[{tr('성공' if m['outcome'] == 'success' else '실패')} #{m['id']}] {hidden(m['title'], 120)}\n{hidden(record(m['lesson']) or '', 300)}".strip() for m in found) or tr("관련 노하우 없음")
    if text == "승인 대기":
        rs = _drafts(u, ids)
        return "\n\n".join(tr(f"#{r['id']} ({team.SCOPE[r['scope']]}) 제안 {r['created_by']}") + (f"\n{hidden(r['text'], 500)}" if detail else "") for r in rs[:10]) or tr("승인할 규칙 없음")
    if head in ("승인", "거절") and rest.lstrip("#").isdigit():
        if not detail:
            return tr(f"규칙 내용을 보내지 않도록 설정된 메신저. {vpn_first()}웹 화면에서 처리")
        n = int(rest.lstrip("#"))
        if n not in [r["id"] for r in _drafts(u, ids)]:
            return tr("승인 대기 중인 규칙 아님")
        ok = head == "승인"
        team.decide(u, ids, n, "approve" if ok else "retire", None)
        return f"#{n} {tr('승인. 이후 작업부터 적용' if ok else '거절')}"
    if text in ("알림 켜기", "알림 끄기"):
        db.run("UPDATE messenger_links SET notify=%s WHERE id=%s", text == "알림 켜기", link["id"])
        return tr(f"{text} 완료")
    if head == "해제":
        db.run("DELETE FROM messenger_links WHERE id=%s", link["id"])
        return tr("연결 해제 완료")
    return tr(HELP)


def _line(t: dict, detail: bool) -> str:
    return f"{t['id']} {tr(STATUS[t['status']])}" + (f" · {t['repo']} · {hidden(t['instruction'], 80)}" if detail else "")


def _drafts(u: dict, ids: list[int]) -> list[dict]:
    return [r for r in team.rules(ids) if r["status"] == "draft" and team.can_approve(u, r)]


# ── 알림 ───────────────────────────────────────────────
def notices(platform: str, detail: bool) -> list[tuple[int, str, str, str]]:
    """아직 보내지 않은 알림 (연결 번호, 대화방, 알림 번호, 내용). 연결 이전에 생긴 일은 제외."""
    out = []
    for l in db.rows("""SELECT l.id, l.chat, l.created_at, u.id AS user_id, u.name, u.role FROM messenger_links l JOIN users u ON u.id=l.user_id
                        WHERE l.platform=%s AND l.notify AND u.active""", platform):
        u, items = {"id": l["user_id"], "name": l["name"], "role": l["role"]}, []
        for t in db.rows("""SELECT t.id, t.status, t.instruction, r.name AS repo FROM tasks t JOIN repos r ON r.id=t.repo_id
                            WHERE t.user_id=%s AND t.source='agent' AND t.collab_id IS NULL AND t.status IN ('review','failed') AND t.created_at > %s""", u["id"], l["created_at"]):
            items.append((f"task:{t['id']}:{t['status']}", _line(t, detail) + (tr(f"\n{vpn_first()}변경 내용 확인과 승인") if t["status"] == "review" else "")))
        for j in db.rows("""SELECT j.id, j.title, j.round, j.error, coalesce(r.label, r.name) AS place FROM jobs j JOIN repos r ON r.id=j.repo_id
                            WHERE j.user_id=%s AND j.status='review' AND j.created_at > %s""", u["id"], l["created_at"]):
            items.append((f"job:{j['id']}:{j['round']}:{'x' if j['error'] else 'a'}", f"{j['id']} {tr('AI 가 답하지 못한 업무' if j['error'] else 'AI 의 답이 준비된 업무')}" + (f" · {j['place']} · {hidden(j['title'], 80)}" if detail else "")
                          + tr(f"\n{vpn_first()}웹 화면의 업무 지원에서 확인")))
        for r in _drafts(u, repo_ids(u)):
            if r["created_at"] > l["created_at"] and r["created_by"] != u["name"]:
                items.append((f"rule:{r['id']}", tr(f"규칙 승인 요청 #{r['id']} ({team.SCOPE[r['scope']]}) 제안 {r['created_by']}")
                              + (f"\n{hidden(r['text'], 500)}" + tr(f"\n답장: 승인 {r['id']} 또는 거절 {r['id']}") if detail else tr(f"\n{vpn_first()}웹 화면에서 처리"))))
        done = {x["key"] for x in db.rows("SELECT key FROM messenger_sent WHERE link_id=%s", l["id"])}
        out += [(l["id"], l["chat"], k, text) for k, text in items if k not in done]
    return out


# ── 메신저별 연결 ──────────────────────────────────────
class Telegram:
    def __init__(self, c: dict):
        self.api, self.next = f"{c.get('url') or 'https://api.telegram.org'}/bot{c['token']}", 0
        self.http = httpx.Client(timeout=65)

    def _call(self, method: str, **body):
        r = self.http.post(f"{self.api}/{method}", json=body)
        if r.status_code != 200:                                 # 주소에 토큰이 있으므로 예외 문구에 주소를 남기지 않음
            raise RuntimeError(f"Telegram {method} 응답 {r.status_code}")
        return r.json()["result"]

    def listen(self, on) -> None:
        for x in self._call("getUpdates", offset=self.next, timeout=50, allowed_updates=["message"]):
            self.next = x["update_id"] + 1
            m = x.get("message") or {}
            if (m.get("chat") or {}).get("type") == "private" and m.get("text"):
                on(str(m["from"]["id"]), str(m["chat"]["id"]), m["text"])

    def send(self, chat: str, text: str) -> None:
        self._call("sendMessage", chat_id=chat, text=text[:4000])


class Socket:
    """웹소켓으로 받는 메신저 공통 부분."""
    def frames(self, url: str, headers: dict):
        from websockets.sync.client import connect
        with connect(url, additional_headers=headers, open_timeout=20, max_size=2**20) as ws:
            log.info("%s 연결", type(self).__name__)
            while not _stop.is_set():
                try:
                    yield ws, json.loads(ws.recv(timeout=5))
                except TimeoutError:
                    continue


class Slack(Socket):
    """Socket Mode. 필요 권한: connections:write(앱 토큰), im:history·chat:write(봇 토큰), 이벤트 message.im"""
    def __init__(self, c: dict):
        self.url, self.bot, self.app = c.get("url") or "https://slack.com/api", c["bot_token"], c["app_token"]
        self.http = httpx.Client(timeout=30)

    def _call(self, method: str, token: str, **body) -> dict:
        r = self.http.post(f"{self.url}/{method}", json=body, headers={"Authorization": f"Bearer {token}"}).json()
        if not r.get("ok"):
            raise RuntimeError(f"Slack {method}: {r.get('error')}")
        return r

    def listen(self, on) -> None:
        for ws, m in self.frames(self._call("apps.connections.open", self.app)["url"], {}):
            if m.get("envelope_id"):
                ws.send(json.dumps({"envelope_id": m["envelope_id"]}))
            if m.get("type") == "disconnect":
                return
            e = (m.get("payload") or {}).get("event") or {}
            if e.get("type") == "message" and e.get("channel_type") == "im" and e.get("user") and not e.get("bot_id") and not e.get("subtype"):
                on(e["user"], e["channel"], e.get("text", ""))

    def send(self, chat: str, text: str) -> None:
        self._call("chat.postMessage", self.bot, channel=chat, text=text[:4000])


class Mattermost(Socket):
    """사내 설치형 메신저. 폐쇄망에서도 사용 가능."""
    def __init__(self, c: dict):
        self.url, self.head = c["url"].rstrip("/"), {"Authorization": f"Bearer {c['token']}"}
        self.http = httpx.Client(timeout=30, headers=self.head)

    def _call(self, method: str, path: str, **body) -> dict:
        r = self.http.request(method, f"{self.url}/api/v4{path}", json=body or None)
        if r.status_code >= 400:
            raise RuntimeError(f"Mattermost {path} 응답 {r.status_code}")
        return r.json()

    def listen(self, on) -> None:
        me = self._call("GET", "/users/me")["id"]
        for _, m in self.frames(re.sub("^http", "ws", self.url) + "/api/v4/websocket", self.head):
            if m.get("event") == "posted" and m["data"].get("channel_type") == "D":
                p = json.loads(m["data"]["post"])
                if p["user_id"] != me and not p.get("type"):
                    on(p["user_id"], p["channel_id"], p["message"])

    def send(self, chat: str, text: str) -> None:
        self._call("POST", "/posts", channel_id=chat, message=text[:4000])


KINDS = {"telegram": Telegram, "slack": Slack, "mattermost": Mattermost}


def _forever(name: str, wait: int, fn) -> None:
    """연결이 끊기거나 실패하면 간격을 늘려 재시도."""
    pause = 2
    while not _stop.is_set():
        try:
            fn()
            pause = 2
            _stop.wait(wait)
        except Exception as e:
            log.warning("%s: %s: %s. %d초 뒤 재시도", name, type(e).__name__, re.sub(r"https?://\S+", "", str(e))[:200], pause)
            _stop.wait(pause)
            pause = min(pause * 2, 300)


def start(name: str, c: dict) -> list[threading.Thread]:
    platform, detail = KINDS[name](c), bool(c.get("detail"))

    def on(sender: str, chat: str, text: str) -> None:
        try:
            platform.send(chat, handle(name, sender, chat, text[:4000], detail))
        except Exception as e:
            log.warning("%s 처리 실패: %s", name, type(e).__name__)

    def push() -> None:
        for link, chat, key, text in notices(name, detail):
            platform.send(chat, text)
            db.run("INSERT INTO messenger_sent(link_id,key) VALUES (%s,%s) ON CONFLICT DO NOTHING", link, key)
    ts = [threading.Thread(target=_forever, args=(name, 0, lambda: platform.listen(on)), daemon=True),
          threading.Thread(target=_forever, args=(f"{name} 알림", load().messenger.get("poll_seconds", 20), push), daemon=True)]
    for t in ts:
        t.start()
    return ts


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)         # 요청 주소에 토큰 포함
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: _stop.set())
    on = {n: c for n, c in load().messenger.platforms.items() if c.get("enabled")} if load().messenger.enabled else {}
    if not on:
        log.info("사용하는 메신저 없음. site.yaml 의 messenger 설정 후 다시 시작")
    for name, c in on.items():
        start(name, c)
        log.info("%s 시작", name)
    _stop.wait()


if __name__ == "__main__":
    main()
