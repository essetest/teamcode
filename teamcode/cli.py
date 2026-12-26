"""개발자 명령줄 도구. 서버 연결: teamcode login 또는 환경변수 TEAMCODE_URL, TEAMCODE_KEY (사내 인증서: SSL_CERT_FILE)"""
import argparse
import getpass
import json
import os
import ssl
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import quote

import httpx

from . import i18n
from .i18n import ask, say, tr

SAVED = Path.home() / ".teamcode" / "connection.json"
LANG = SAVED.with_name("language")


def server() -> tuple[str, str]:
    """접속할 TeamCode 서버와 키. 환경변수가 저장한 값보다 우선."""
    url, key = os.environ.get("TEAMCODE_URL"), os.environ.get("TEAMCODE_KEY")
    if not (url and key) and SAVED.is_file():
        d = json.loads(SAVED.read_text(encoding="utf-8"))
        if not url or url.rstrip("/") == d["url"]:          # 저장한 키를 다른 서버로 보내지 않음
            url, key = d["url"], key or d["key"]
    if not url or not key:
        raise SystemExit("TeamCode 서버 연결 필요. 실행: teamcode login <서버 주소>\n  예: teamcode login http://127.0.0.1:18000\n  서버를 설치한 장비에서는 로그인 없이 ~/teamcode/teamcode.sh ai 사용 가능 (서버 설치는 /srv/teamcode/teamcode.sh ai)")
    return url, key


def api(method: str, path: str, **kw):
    url, key = server()
    try:
        r = httpx.request(method, url.rstrip("/") + path, headers={"Authorization": f"Bearer {key}", "X-TeamCode-Lang": i18n.current()}, timeout=600,
                          verify=ssl.create_default_context(cafile=os.environ.get("SSL_CERT_FILE")), **kw)
    except httpx.HTTPError as e:
        raise SystemExit(f"게이트웨이 접속 실패: {e}") from e
    if r.status_code >= 400:
        try:
            detail = r.json()["detail"]
            if isinstance(detail, list):        # 형식 오류 응답에는 입력값(키 포함)이 들어 있어 항목과 이유만 표시
                detail = ", ".join(f"{'.'.join(map(str, d['loc'][1:]))}: {d['msg']}" for d in detail)
        except (ValueError, KeyError, TypeError):
            detail = r.text
        raise SystemExit(f"오류 {r.status_code}: {detail}")
    return r.json()


def git(*args: str, data: str | None = None) -> str:
    p = subprocess.run(["git", *args], input=data, capture_output=True, text=True, encoding="utf-8")
    if p.returncode:
        raise SystemExit(p.stderr.strip())
    return p.stdout


def submit(a):
    print(api("POST", "/api/tasks", json={"repo": a.repo, "instruction": a.instruction, "kind": a.kind, "target": a.target, "ref": a.ref, "assignee": a.to})["id"])


def team(_a):
    for m in api("GET", "/api/members"):
        note = f"{m['runner_name']}  진행 {m['tasks']['working']}, 대기 {m['tasks']['waiting']}, 검토 {m['tasks']['review']}" if m["kind"] == "ai" else m["role"]
        print(f"{'AI  ' if m['kind'] == 'ai' else tr('사람')}  {m['name']:<16} {tr(note)}  [{', '.join(m['repos'])}]")


def start(a):
    tid = api("POST", "/api/tasks", json={"repo": a.repo, "instruction": a.instruction, "kind": a.kind, "target": a.target, "source": "manual"})["id"]
    say(f"{tid}\n수정 후: teamcode verify {tid}\n커밋 시: git commit --trailer 'AI-Task: {tid}'")


def verify(a):
    """현재 작업 폴더 변경분(새 파일 포함)을 원격 기준 브랜치와의 분기점 기준으로 검증 요청."""
    git("add", "--intent-to-add", "--all")
    base = git("merge-base", "HEAD", a.base).strip()
    api("POST", f"/api/tasks/{a.id}/verify", json={"diff": git("diff", "--binary", base), "base_commit": base})
    watch(a)


def show(t: dict, full: bool = False):
    say(f"{t['id']}  {t['status']}  등급 {t['grade'] or '-'}  {t['repo']}  {t['kind']}  단계 {t['step_count']}")
    print(tr("지시:"), t["instruction"])
    if t["summary"]:
        print(tr("요약:"), t["summary"])
    if t["error"]:
        say("오류:", t["error"])
    marks = {"pass": "통과", "fail": "실패", "warn": "확인", "skip": "생략"}
    for c in (t["verification"] or {}).get("checks", []):
        print(f"  [{tr(marks[c['status']])}] {c['name']}  " + c["detail"].replace("\n", "\n         ")[:2000 if full else 400])


def status(a):
    if a.id:
        show(api("GET", f"/api/tasks/{a.id}"), True)
    else:
        for t in api("GET", "/api/tasks"):
            print(f"{t['id']}  {t['status']:<9} {t['grade'] or '-'}  {t['repo']:<16} {t['assignee'] or tr('직접'):<10} {t['instruction'][:60]}")


def watch(a):
    last = None
    while True:
        t = api("GET", f"/api/tasks/{a.id}")
        now = (t["status"], t["step_count"])
        if now != last:
            say(f"{time.strftime('%H:%M:%S')} {t['status']} 단계 {t['step_count']}", flush=True)
            last = now
        if t["status"] not in ("queued", "running", "verifying"):
            show(t)
            raise SystemExit(0 if t["status"] in ("review", "approved") else 1)
        time.sleep(3)


def diff(a):
    sys.stdout.write((api("GET", f"/api/tasks/{a.id}")["patch"] or {}).get("ai_diff", ""))


def apply(a):
    d = (api("GET", f"/api/tasks/{a.id}")["patch"] or {}).get("ai_diff")
    if not d:
        raise SystemExit("변경분 없음")
    git("apply", "--index", "--3way", "-", data=d)
    say(f"적용 완료. 확인 후: git commit -m '제목' --trailer 'AI-Task: {a.id}'")


def review(a):
    print(api("POST", f"/api/tasks/{a.id}/review", json={"decision": a.decision, "reason": a.reason})["status"])


def search(a):
    r = api("POST", "/api/search", json={"query": a.query, "repo": a.repo})
    for h in r["code"]:
        say(f"{h['path']}:{h['line_start']}-{h['line_end']}  {h['symbol'] or ''}")
    for m in r["memories"]:
        print(tr(f"[사례 {m['task_id'] or m['id']}]"), m["title"])


def question(a):
    r = api("POST", "/v1/chat/completions", json={"model": "teamcode-rag", "messages": [{"role": "user", "content": a.question}]})
    print(r["choices"][0]["message"]["content"])


def logs(a):
    with open(a.file, encoding="utf-8", errors="replace") as f:
        print(api("POST", "/api/logs/analyze", json={"repo": a.repo, "log": f.read(), "note": a.note})["analysis"])


# ── 서버 연결 ──────────────────────────────────────────
def login(a):
    """TeamCode 서버 주소와 API 키를 확인한 뒤 이 계정만 읽을 수 있는 파일에 저장."""
    url = (a.url or ask("TeamCode 서버 주소 (예: http://127.0.0.1:18000): ")).strip().rstrip("/")
    u = httpx.URL(url)
    if u.scheme not in ("http", "https") or not u.host:
        raise SystemExit("http 또는 https 주소 필요")
    if u.scheme == "http" and u.host not in ("127.0.0.1", "localhost", "::1"):
        say("주의: 암호화하지 않은 연결(http). API 키와 코드가 그대로 전송됨. https 권장", file=sys.stderr)
    os.environ["TEAMCODE_URL"], os.environ["TEAMCODE_KEY"] = url, secret("TeamCode API 키", a.key_stdin)
    me = api("GET", "/api/me")
    SAVED.parent.mkdir(mode=0o700, exist_ok=True)
    SAVED.unlink(missing_ok=True)
    with open(os.open(SAVED, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
        json.dump({"url": url, "key": os.environ["TEAMCODE_KEY"]}, f)
    say(f"연결 완료: {url} ({me['name']}). 다음: teamcode ai")


def logout(_a):
    SAVED.unlink(missing_ok=True)
    say("저장한 서버 주소와 키 삭제 완료")


def language(a):
    """이 계정에서 쓸 화면 언어 저장. auto: 이 PC 의 언어."""
    if a.lang:
        LANG.parent.mkdir(mode=0o700, exist_ok=True)
        LANG.unlink(missing_ok=True) if a.lang == "auto" else LANG.write_text(a.lang + "\n", encoding="utf-8")
        i18n.use(i18n.cli_lang(saved_lang()))
    say(f"화면 언어: {i18n.LANGS[i18n.current()]}")


def saved_lang() -> str | None:
    return LANG.read_text(encoding="utf-8") if LANG.is_file() else None


def secret(title: str, stdin: bool = False) -> str:
    """키 입력. 명령 옵션으로 받으면 명령 이력에 남으므로 화면 입력(표시 안 됨) 또는 표준 입력만 사용."""
    return (sys.stdin.readline() if stdin or not sys.stdin.isatty() else getpass.getpass(tr(f"{title} (입력해도 화면에 표시되지 않음): "))).strip()


# ── AI 연결 ────────────────────────────────────────────
GROUPS = [("local", "이 서버에 설치된 로컬 AI (기본 모델 서버)"), ("onprem", "다른 로컬 AI (Ollama, LM Studio, vLLM, llama.cpp, 사내 AI 서버)"), ("cloud", "클라우드 AI (Claude, OpenAI, Gemini)"),
          ("openrouter", "OpenRouter"), ("compatible", "그 밖의 OpenAI 호환 API (Open API)")]
KIND = {"onprem": "로컬 AI", "cloud": "클라우드 AI"}
EFFORTS = ["low", "medium", "high", "xhigh", "max"]


def _conn(name: str) -> str:
    return f"/api/ai/connections/{quote(name, safe='')}"


def _who(x: dict | None) -> str:
    if not x:
        return tr("지정한 모델이 폐기됨. 다시 지정 필요")
    return f"{x['connection']} / {x['model']}{tr('  [외부 전송]') if x['external'] else ''}{'' if x['ready'] else tr('  [연결 안 됨]')}"


def _blocked(x: dict) -> None:
    if x.get("blocked"):
        say(f"      외부 전송이 허용되지 않아 사용할 수 없는 저장소: {', '.join(x['blocked'][:10])}{' …' if len(x['blocked']) > 10 else ''}")


def ai_status(_a=None):
    s = api("GET", "/api/ai")
    say(f"외부 AI 전송: {'허용' if s['external_enabled'] else '꺼짐 (서버에서 teamcode.sh external on 으로 변경)'}\n\n[누가 어떤 AI 를 쓰는지]\n  메인 AI: {_who(s['main'])}")
    _blocked(s["main"])
    if k := s.get("knowhow"):
        say(f"  노하우 AI: {tr('메인 AI 와 동일 → ') if k['inherits'] else ''}{_who(k)}")
        _blocked(k if not k["inherits"] else {})
    for m in s["members"]:
        say(f"  {m['name']} ({m['runner_name']}{'' if m['active'] else tr(', 중지')}): {tr('메인 AI 와 동일 → ') if m['inherits'] else ''}{_who(m['ai'])}")
        _blocked(m)
    say("\n[연결된 AI 서비스]")
    for c in s["connections"]:
        say(f"  {c['name']}: {c['title']}  {tr('외부' if c['external'] else '사내')}  {c.get('base_url', '')}{'' if c['ready'] else tr('  [사용 불가: ') + tr('키 다시 입력 필요' if c.get('key_error') else '외부 전송 꺼짐' if c['external'] and not s['external_enabled'] else '키 없음' if c['external'] else '모델 서버 응답 없음') + ']'}")
    return s


def ai_menu(a):
    """옵션 없이 실행: 화면이면 안내 메뉴, 아니면 현황."""
    s = ai_status()
    if sys.stdin.isatty() and s["can_edit"]:
        print()
        a.service = None
        ai_setup(a)


PAGE = 20


def _choose(title: str, items: list[tuple], more: str = "") -> object:
    """번호로 선택. 빈 입력은 None. 항목이 많으면 20개씩 나눠 표시하고, 번호는 전체에서 이어지므로 다른 쪽의 번호도 입력 가능."""
    pages, at, shown = max(1, -(-len(items) // PAGE)), 0, None
    while True:
        if at != shown:
            shown, first = at, at * PAGE
            say(f"\n{title}")
            for i, (_, text) in enumerate(items[first:first + PAGE], first + 1):
                say(f"  {i}) {text}")
            if pages > 1:
                say(f"  {first + 1}~{min(first + PAGE, len(items))} / {len(items)}개 · {at + 1}/{pages}쪽")
        move = (", n 다음 쪽" if at + 1 < pages else "") + (", p 이전 쪽" if at else "")
        x = ask(f"번호{more}{move} (Enter: 그만두기): ").strip()
        if not x:
            return None
        if pages > 1 and x.lower() in ("n", "p"):
            at = min(max(at + (1 if x.lower() == "n" else -1), 0), pages - 1)
            continue
        if x.isdigit() and 1 <= int(x) <= len(items):
            return items[int(x) - 1][0]
        if more:
            return x
        say("목록의 번호 입력")


def _yes(q: str) -> bool:
    return ask(f"{q} (y/N): ").strip().lower() in ("y", "yes", "예", "はい")


def _note(m: dict) -> str:
    return (f"  입력 {m['context']:,} 토큰" if m.get("context") else "") + ("  도구 호출 안 됨" if m.get("tools") is False else "")


def _pick_model(name: str) -> dict | None:
    """서비스의 모델 목록에서 선택. 목록을 제공하지 않는 서비스는 직접 입력."""
    try:
        found = api("GET", _conn(name) + "/models")
    except SystemExit as e:
        say(f"모델 목록을 가져오지 못함: {e}")
        if not _yes("모델 이름을 직접 입력해 계속할까요?"):
            return None
        found = []
    word = ""
    while found:
        rows = [m for m in found if word.lower() in m["id"].lower()]
        x = _choose(f"모델 선택 ({len(rows)}개)", [(m, (m.get("title") or m["id"]) + _note(m)) for m in rows], " 또는 찾을 단어" + (", a 전체 목록" if word else ""))
        if x is None or isinstance(x, dict):
            return x
        if word and x.lower() == "a":
            word = ""
            continue
        exact = next((m for m in found if m["id"] == x), None)
        if exact:
            return exact
        word = x
        if not any(word.lower() in m["id"].lower() for m in found):
            say(f"찾을 수 없음: {word}")
            word = ""
    mid = ask("모델 이름 (Enter: 그만두기): ").strip()
    return {"id": mid} if mid else None


def _ping(name: str, model: str) -> bool:
    say(f"시험 중: {name} / {model or '기본 모델'} …", flush=True)
    r = api("POST", _conn(name) + "/test", json={"model": model})
    say(f"답변 정상 ({r['seconds']}초). 도구 호출 {'정상' if r['tools'] else '안 됨: 질문은 가능하지만 코드 수정과 작업 처리는 실패할 수 있음. 다른 모델 또는 모델 서버 설정 확인'}")
    return r["tools"]


def _use(target: str, name: str, m: dict, **kw) -> None:
    api("POST", "/api/ai/assign", json={"target": target, "connection": name, "model": m["id"], "context": m.get("context"), "price_in": m.get("price_in"), "price_out": m.get("price_out"), **kw})
    say(f"지정 완료: {'메인 AI' if target == 'main' else '노하우 AI' if target == 'knowhow' else '선택 가능 모델' if target == 'offer' else target} → {name} / {m['id'] or '기본 모델'}")


def ai_setup(a):
    """안내에 따라 서비스 선택 → 주소·키 입력 → 모델 선택 → 시험 → 메인 AI 지정."""
    s = api("GET", "/api/ai")
    if not s["can_edit"]:
        raise SystemExit("관리자만 AI 연결 변경 가능")
    pick = a.service or _choose("어떤 AI 에 연결할까요?", GROUPS)
    if not pick:
        return
    if pick in KIND:
        pick = _choose("서비스 선택", [(x["id"], x["title"]) for x in s["services"] if x["group"] in (KIND[pick], tr(KIND[pick]))])
        if not pick:
            return
    if pick == "local":
        name = "local"
        say(f"기본 모델 서버: {next(c for c in s['connections'] if c['name'] == 'local')['base_url']}")
    else:
        x = next((x for x in s["services"] if x["id"] == pick), None)
        if not x:
            raise SystemExit(f"서비스 선택 오류: {pick}")
        external = bool(x.get("preset") or x.get("external"))
        if external and not s["external_enabled"]:
            raise SystemExit("외부 AI 전송이 꺼져 있음. 서버에서 teamcode.sh external on 실행 후 다시 시도")
        say(f"\n{x['title']}: {x['note']}")
        have = [c["name"] for c in s["connections"] if c["name"] == pick]
        if have and not _yes(f"이미 있는 연결 '{pick}' 사용. 주소나 키를 새로 입력할까요?"):
            name = pick
        else:
            body = {}
            if not x.get("preset"):
                body["base_url"] = ask(f"서버 주소{' [' + x['url'] + ']' if x.get('url') else ' (예: https://…/v1)'}: ").strip() or x.get("url")
            body["api_key"] = secret("API 키" if external else "API 키. 없으면 Enter")
            if have:
                api("POST", _conn(pick), json={k: v for k, v in body.items() if v})
                name = pick
            else:
                r = api("POST", "/api/ai/connections", json={"service": pick, **body})
                name = r["name"]
                say(f"등록 완료: {name} {r['base_url'] or ''}")
    m = _pick_model(name)
    if not m:
        return say("연결만 저장. 모델은 나중에 teamcode ai 또는 웹 화면 'AI 연결'에서 지정")
    try:
        good = _ping(name, m["id"])
    except SystemExit as e:
        say(f"시험 실패: {e}")
        good = False
    if not good and not _yes("그래도 이 모델을 사용할까요?"):
        return None
    who = _choose("이 AI 를 누가 사용할까요?", [("main", "메인 AI (질문, 코드 수정, 담당을 정하지 않은 작업)"), ("knowhow", "노하우 AI (노하우 추출, 요약, 노하우 질문에 답변)"), *((t["name"], f"AI 팀원 {t['name']}") for t in s["members"] if t["runner"] != "mcp")])
    if not who:
        return say("연결만 저장")
    _use(who, name, m)
    now = api("GET", "/api/ai")
    c = next(c for c in now["connections"] if c["name"] == name)
    if c["external"]:
        say(f"\n{c['title']} 로 보내도 되는 범위 지정. 허용한 저장소의 지시, 코드, 노하우가 그 서비스로 전송됨")
        if not c["allow_default"] and _yes("프로젝트에 속하지 않은 저장소와 개인 폴더의 전송을 허용할까요?"):
            api("POST", _conn(name), json={"allow_default": True})
        ok = list(c["projects"])
        ok += [p["name"] for p in now["projects"] if p["name"] not in ok and _yes(f"프로젝트 '{p['name']}' ({', '.join(p['repos']) or '저장소 없음'}) 의 전송을 허용할까요?")]
        if ok != c["projects"]:
            api("POST", _conn(name), json={"projects": ok})
    say("\n완료. 현재 상태\n")
    ai_status()


def ai_services(_a):
    for x in api("GET", "/api/ai")["services"]:
        say(f"{x['id']:<12} {x['title']}  {x.get('url') or ''}\n             {x['note']}")


def ai_add(a):
    x = next((x for x in api("GET", "/api/ai")["services"] if x["id"] == a.service), {})
    key = "" if a.no_key else secret("API 키" if x.get("preset") or x.get("external") else "API 키. 없으면 Enter", a.key_stdin)
    r = api("POST", "/api/ai/connections", json={"service": a.service, "name": a.name, "base_url": a.url, "api_key": key})
    say(f"등록 완료: {r['name']} {r['base_url'] or ''}\n다음: teamcode ai models {r['name']}")


def ai_edit(a):
    key = secret("새 API 키", a.key_stdin) if a.key or a.key_stdin else None
    if key is None and a.url is None:
        raise SystemExit("--key 또는 --url 필요")
    api("POST", _conn(a.connection), json={k: v for k, v in {"base_url": a.url, "api_key": key}.items() if v is not None})
    say("변경 완료:", a.connection)


def ai_models(a):
    for m in api("GET", _conn(a.connection) + "/models"):
        if a.word.lower() in m["id"].lower():
            print(m["id"] + (f"  {m['title']}" if m.get("title") else "") + _note(m))


def ai_test(a):
    raise SystemExit(0 if _ping(a.connection, a.model) else 1)


def ai_use(a):
    if a.connection == "main":
        api("POST", "/api/ai/assign", json={"target": a.target})
        return say(f"지정 완료: {'노하우 AI' if a.target == 'knowhow' else a.target} → 메인 AI 와 동일")
    m = {"id": a.model}
    if a.connection != "local":
        try:                                    # 문맥 길이와 단가를 서비스가 알려 주면 함께 저장
            m = next((x for x in api("GET", _conn(a.connection) + "/models") if x["id"] == a.model), m)
        except SystemExit:
            pass
    _use(a.target, a.connection, {**m, **({"context": a.context} if a.context else {})}, effort=a.effort, offer=True if a.offer else None)
    for x in ([api("GET", "/api/ai")[a.target]] if a.target in ("main", "knowhow") else [y for y in api("GET", "/api/ai")["members"] if y["name"] == a.target]):
        _blocked(x)


def ai_allow(a):
    body = {k: v for k, v in {"projects": a.projects, "allow_default": None if a.others is None else a.others == "on"}.items() if v is not None}
    if not body:
        raise SystemExit("--projects 또는 --others 필요")
    api("POST", _conn(a.connection), json=body)
    c = next(c for c in api("GET", "/api/ai")["connections"] if c["name"] == a.connection)
    say(f"{a.connection} 전송 허용: 프로젝트 {', '.join(c['projects']) or '없음'} / 프로젝트에 속하지 않은 저장소와 개인 폴더 {'허용' if c['allow_default'] else '금지'}")


def ai_remove(a):
    api("DELETE", _conn(a.connection))
    say("삭제 완료:", a.connection)


def ai_commands(s) -> None:
    c = s.add_parser("ai", help="AI 연결: 로컬·클라우드·OpenAI 호환 API 등록, 메인 AI 와 AI 팀원의 AI 지정")
    c.set_defaults(fn=ai_menu)
    q = c.add_subparsers(metavar="동작 (생략: 현황과 안내 메뉴)")

    def cmd(name, fn, help_, *args):
        x = q.add_parser(name, help=help_)
        x.set_defaults(fn=fn)
        for y in args:
            x.add_argument(y)
        return x

    cmd("status", ai_status, "현황")
    cmd("services", ai_services, "연결할 수 있는 서비스 목록")
    cmd("setup", ai_setup, "안내에 따라 연결").add_argument("service", nargs="?", help="local, onprem, cloud, openrouter, compatible 또는 services 의 이름")
    x = cmd("add", ai_add, "서비스 등록. 키는 실행 후 입력", "service")
    x.add_argument("--name", help="연결 이름. 생략 시 서비스 이름")
    x.add_argument("--url", help="서버 주소. 예: http://10.0.0.5:8000/v1")
    x.add_argument("--key-stdin", action="store_true", help="키를 표준 입력으로 전달")
    x.add_argument("--no-key", action="store_true", help="키가 없는 사내 서버")
    x = cmd("edit", ai_edit, "키 또는 주소 변경", "connection")
    x.add_argument("--key", action="store_true", help="키 변경. 값은 실행 후 입력")
    x.add_argument("--key-stdin", action="store_true")
    x.add_argument("--url")
    cmd("models", ai_models, "서비스가 제공하는 모델 목록", "connection").add_argument("word", nargs="?", default="", help="찾을 단어")
    cmd("test", ai_test, "답변과 도구 호출 시험", "connection").add_argument("model", nargs="?", default="")
    x = cmd("use", ai_use, "사용할 AI 지정")
    x.add_argument("target", help="main(메인 AI), knowhow(노하우 AI), AI 팀원 이름, offer(VS Code 에서 직접 고를 수 있는 모델로 추가)")
    x.add_argument("connection", help="연결 이름. local: 기본 로컬 AI, main: 메인 AI 와 동일(AI 팀원, 노하우 AI)")
    x.add_argument("model", nargs="?", default="")
    x.add_argument("--context", type=int, help="최대 입력 토큰")
    x.add_argument("--effort", choices=EFFORTS, help="추론 강도")
    x.add_argument("--offer", action="store_true", help="VS Code 에서 직접 고를 수 있게 함")
    x = cmd("allow", ai_allow, "외부 전송 허용 범위", "connection")
    x.add_argument("--projects", nargs="*", help="허용할 프로젝트 전체. 값 없이 쓰면 모두 금지")
    x.add_argument("--others", choices=["on", "off"], help="프로젝트에 속하지 않은 저장소와 개인 폴더")
    cmd("remove", ai_remove, "연결 삭제", "connection")


def main():
    with i18n.messages(i18n.cli_lang(saved_lang())):
        _main()


def _main():
    p = argparse.ArgumentParser(prog="teamcode")
    s = p.add_subparsers(required=True, metavar="명령")

    def cmd(name, fn, help_, *args):
        c = s.add_parser(name, help=help_)
        c.set_defaults(fn=fn)
        for x in args:
            c.add_argument(x)
        return c

    for name, fn, h in (("submit", submit, "AI에게 작업 위임"), ("start", start, "대화형 작업 번호 발급")):
        c = cmd(name, fn, h, "repo", "instruction")
        c.add_argument("--kind", default="fix", choices=["fix", "feature", "testgen"])
        c.add_argument("--target", help="대상 클래스 (testgen)")
        if name == "submit":
            c.add_argument("--ref", help="기준 브랜치·커밋. 생략 시 기본 브랜치 최신")
            c.add_argument("--to", metavar="AI팀원", help="담당 AI 팀원. 생략 시 서버 AI")
    c = cmd("login", login, "TeamCode 서버 주소와 API 키 저장")
    c.add_argument("url", nargs="?")
    c.add_argument("--key-stdin", action="store_true", help="키를 표준 입력으로 전달")
    cmd("logout", logout, "저장한 서버 주소와 키 삭제")
    cmd("lang", language, "화면 언어 확인·변경: ko, en, ja, auto").add_argument("lang", nargs="?", choices=[*i18n.LANGS, "auto"])
    ai_commands(s)
    cmd("team", team, "같은 저장소를 쓰는 사람과 AI 팀원 목록")
    c = cmd("verify", verify, "내 변경분 검증 요청", "id")
    c.add_argument("--base", default="origin/main", help="비교 기준 브랜치")
    cmd("status", status, "목록·상세 조회").add_argument("id", nargs="?")
    cmd("watch", watch, "완료까지 상태 표시", "id")
    cmd("diff", diff, "변경분 출력", "id")
    cmd("apply", apply, "변경분을 현재 저장소에 적용", "id")
    c = cmd("review", review, "승인·반려", "id")
    c.add_argument("decision", choices=["approve", "reject"])
    c.add_argument("--reason", default="")
    cmd("search", search, "코드·사례 검색", "query").add_argument("--repo")
    cmd("ask", question, "저장소 근거 질의응답", "question")
    c = cmd("logs", logs, "로그 분석", "repo", "file")
    c.add_argument("--note", default="", help="발생 상황")
    i18n.localize(p)
    a = p.parse_args()
    try:
        a.fn(a)
    except (KeyboardInterrupt, EOFError):
        raise SystemExit("\n중단") from None


if __name__ == "__main__":
    main()
