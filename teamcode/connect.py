"""AI 연결: AI 서비스 등록·시험, 메인 AI 와 AI 팀원이 쓸 모델 지정. 웹, VS Code, 명령줄이 같은 기능 사용.

연결은 서버 한 곳에 저장. 어디서 설정해도 팀 전체에 적용되고, 사용자 PC 에는 AI 서비스 키를 두지 않음.
내부 모델(local) = 설치할 때 지정한 모델 서버(TEAMCODE_LLM_URL). 그 외는 설정 파일의 제공자 또는 ai_connections.
"""
import asyncio
import re
import time
from pathlib import Path

import httpx

from . import db, gate, llm, members, providers
from .config import load
from .i18n import tr
from .mask import mask
from .vault import seal

LOCAL = "local"
NAME = re.compile(r"[a-z][a-z0-9-]{0,30}")
EFFORT = ("low", "medium", "high", "xhigh", "max")
# 등록 화면의 선택 항목. preset 은 설정 파일 providers 의 이름(주소 고정), url 은 직접 고칠 수 있는 예시 주소
SERVICES = [
    {"id": "ollama", "title": "Ollama", "group": "로컬 AI", "url": "http://localhost:11434/v1", "note": "문맥 길이를 64000 이상으로 설정해 실행: OLLAMA_CONTEXT_LENGTH=64000"},
    {"id": "lmstudio", "title": "LM Studio", "group": "로컬 AI", "url": "http://localhost:1234/v1", "note": "Developer 화면에서 서버 시작. 모델을 올릴 때 문맥 길이를 크게 지정"},
    {"id": "vllm", "title": "vLLM", "group": "로컬 AI", "url": "http://localhost:8000/v1", "note": "도구 호출 기능을 켜고 실행: --enable-auto-tool-choice --tool-call-parser <모델에 맞는 값>"},
    {"id": "llamacpp", "title": "llama.cpp (llama-server)", "group": "로컬 AI", "url": "http://localhost:8080/v1", "note": "--jinja 옵션으로 실행해야 도구 호출 가능"},
    {"id": "inhouse", "title": "그 밖의 사내 AI 서버 (OpenAI 호환)", "group": "로컬 AI", "url": "", "note": "주소는 보통 /v1 로 끝남"},
    {"id": "anthropic", "title": "Claude (Anthropic)", "group": "클라우드 AI", "preset": "anthropic", "note": "키 발급: platform.claude.com"},
    {"id": "openai", "title": "OpenAI", "group": "클라우드 AI", "preset": "openai", "note": "키 발급: platform.openai.com"},
    {"id": "gemini", "title": "Gemini (Google)", "group": "클라우드 AI", "preset": "gemini", "note": "키 발급: aistudio.google.com"},
    {"id": "openrouter", "title": "OpenRouter", "group": "OpenRouter", "preset": "openrouter", "note": "키 1개로 여러 회사의 모델 사용. 키 발급: openrouter.ai"},
    {"id": "compatible", "title": "그 밖의 외부 서비스 (OpenAI 호환 Open API)", "group": "OpenAI 호환 API", "url": "", "external": True, "note": "https 주소 필요. 보통 /v1 로 끝남"},
]
_PING = [{"type": "function", "function": {"name": "report", "description": "확인 결과 전달", "parameters": {
    "type": "object", "properties": {"value": {"type": "string"}}, "required": ["value"]}}}]


# ── 주소 ───────────────────────────────────────────────
def normal_url(text: str, external: bool) -> str:
    try:
        u = httpx.URL(text.strip())
    except httpx.InvalidURL as e:
        raise ValueError("주소 형식 오류") from e
    if u.scheme not in ("http", "https") or not u.host or u.userinfo or u.query or u.fragment:
        raise ValueError("주소 형식 오류. 예: http://10.0.0.5:8000/v1")
    if external and u.scheme != "https":
        raise ValueError("외부 서비스는 https 주소만 사용 가능")
    path = re.sub(r"/(chat/completions|models)$", "", u.path.rstrip("/")) or "/v1"
    host = u.host
    if not external and host in ("localhost", "127.0.0.1", "::1") and Path("/.dockerenv").exists():
        host = "host.docker.internal"           # 컨테이너 안의 localhost 는 컨테이너 자신. 서버를 설치한 장비를 가리키도록 변경
    return str(u.copy_with(host=host, path=path))


# ── 현황 ───────────────────────────────────────────────
def _title(name: str, row: dict | None) -> str:
    if name == LOCAL:
        return "이 서버의 기본 로컬 AI"
    kind = (row["preset"] if row else None) or re.sub(r"-\d+$", "", name)         # 등록 화면은 같은 서비스를 openai, openai-2 순으로 이름 지정
    return next((s["title"] for s in SERVICES if s["id"] == kind and (not row or s.get("preset") == row["preset"])), name)


_health = (0.0, False)


def ready(name: str) -> bool:
    """기본 로컬 AI 는 실제로 켜져 있는지 확인(5초간 결과 재사용). 그 외는 접속 정보만 확인. 유료 호출 없음."""
    global _health
    if name != LOCAL:
        return providers.ready(name)
    if time.monotonic() - _health[0] > 5 or not _health[0]:
        try:
            ok = httpx.get(f"{load().model.base_url}/health", timeout=2).status_code == 200
        except (httpx.HTTPError, httpx.InvalidURL):
            ok = False
        _health = (time.monotonic(), ok)
    return _health[1]


def _view(v: dict | None) -> dict | None:
    return v and {"version": v["name"], "connection": v["provider"], "model": llm.limits(v)["model"], "external": providers.is_external(v["provider"]), "ready": ready(v["provider"])}


def _blocked(ids: list[int], provider: str) -> list[str]:
    """외부 전송을 허용하지 않아 이 AI 를 쓸 수 없는 저장소."""
    bad = set(ids) - set(providers.shareable(ids, provider))
    return [r["name"] for r in db.rows("SELECT name FROM repos WHERE id = ANY(%s) ORDER BY name", list(bad))] if bad else []


def _used(name: str) -> list[str]:
    out = ["메인 AI"] if db.row("SELECT 1 FROM model_versions WHERE provider=%s AND status IN ('active','canary')", name) else []
    out += ["노하우 AI"] if db.row("SELECT 1 FROM model_versions WHERE provider=%s AND knowhow AND status<>'retired'", name) else []
    out += [r["name"] for r in db.rows("""SELECT u.name FROM users u JOIN model_versions v ON v.name=u.model
        WHERE u.kind='ai' AND u.deleted_at IS NULL AND u.runner<>'mcp' AND v.provider=%s ORDER BY u.name""", name)]
    return out


def status(u: dict) -> dict:
    """전체 현황. 주소와 키 끝자리는 관리자·감사자에게만 표시."""
    full, main = u["role"] in ("admin", "auditor"), db.row("SELECT * FROM model_versions WHERE status='active'")
    trial = db.row("SELECT * FROM model_versions WHERE status='canary'")
    rows = {r["name"]: r for r in db.rows("SELECT * FROM ai_connections ORDER BY created_at")}
    conf = load().get("providers") or {}
    names = [LOCAL, *(n for n, p in conf.items() if n in rows or p.get("api_key") or not p.get("external", True)), *(n for n in rows if n not in conf)]
    projects = db.rows("SELECT p.id, p.name, p.allow_external, array(SELECT coalesce(label, name) FROM repos WHERE project_id=p.id ORDER BY 1) AS repos FROM projects p ORDER BY p.name") if full else []
    versions = db.rows("SELECT * FROM model_versions WHERE status<>'retired' OR provider='local' ORDER BY id")
    out = []
    for n in names:
        r, c = rows.get(n), {} if n == LOCAL else providers.cfg(n)
        x = {"name": n, "title": _title(n, r), "external": providers.is_external(n), "ready": ready(n),
             "source": "server" if n == LOCAL else "screen" if r else "config"}
        if full:
            x.update(base_url=load().model.base_url if n == LOCAL else c.get("base_url") or "", key_hint=r and r["key_hint"], key_error=bool(c.get("key_error")), used_by=_used(n),
                     allow_default=bool(r and r["allow_default"]) or n in ((load().get("external") or {}).get("default_allow") or []),
                     projects=[p["name"] for p in projects if n in p["allow_external"]],
                     models=[{"version": v["name"], "model": llm.limits(v)["model"], "offered": v["offered"], "context": llm.limits(v)["max_context"]} for v in versions if v["provider"] == n])
        out.append(x)
    team = []
    for m in members.listing(members.repo_ids(u), full):
        if members.is_ai(m):
            x = {"id": m["id"], "name": m["name"], "runner": m["runner"], "runner_name": m["runner_name"], "active": m["active"], "sponsor": m["sponsor"], "inherits": m["runner"] != "mcp" and not m["model"]}
            if m["runner"] == "mcp":
                x["ai"] = {"version": None, "connection": m["provider"], "model": m["model"] or tr("그 프로그램의 설정"), "external": m["external"], "ready": True}
            else:
                x["ai"] = _view(members.model_of(m))
            if full and x["ai"]:
                ids = [r["id"] for r in db.rows("SELECT id FROM repos WHERE name = ANY(%s) AND folder_key IS NULL", m["repos"])]
                x["blocked"] = _blocked(ids, x["ai"]["connection"])
            team.append(x)
    head, know = {**_view(main), "trial": _view(trial)}, llm.knowhow_ai()
    curator = {**_view(know or main), "inherits": not know}
    if full:
        ids = [r["id"] for r in db.rows("SELECT id FROM repos WHERE folder_key IS NULL AND NOT archived")]
        head["blocked"], curator["blocked"] = _blocked(ids, main["provider"]), _blocked(ids, (know or main)["provider"])
    return {"external_enabled": providers.enabled(), "can_edit": u["role"] == "admin", "main": head, "knowhow": curator, "members": team, "connections": out,
            "services": [s for s in SERVICES if "preset" not in s or s["preset"] in conf], "projects": [{"name": p["name"], "repos": p["repos"]} for p in projects]}


# ── 연결 등록·변경·삭제 ────────────────────────────────
def _key(key: str) -> str:
    key = key.strip()
    if not key.isascii() or not key.isprintable() or " " in key or len(key) > 500:
        raise ValueError("API 키 형식 오류. 앞뒤 글자를 빼고 키만 입력")
    return key


def add(actor: str, service: str, name: str | None = None, base_url: str | None = None, api_key: str | None = None) -> dict:
    s = next((s for s in SERVICES if s["id"] == service), None)
    if not s:
        raise ValueError(f"서비스 선택 오류: {service}. 가능한 값: {', '.join(s['id'] for s in SERVICES)}")
    preset, conf, name = s.get("preset"), load().get("providers") or {}, (name or service).strip()
    if not NAME.fullmatch(name) or name == LOCAL:
        raise ValueError("연결 이름: 영문 소문자로 시작, 영문 소문자·숫자·- 만 사용, 31자 이하. local 은 사용 불가")
    if providers.row(name) or name in conf and name != preset:
        raise ValueError(f"이미 있는 연결 이름: {name}. 키 변경은 그 연결에서, 추가 등록은 다른 이름으로")
    if preset and preset not in conf:
        raise ValueError(f"설정 파일에 없는 서비스: {preset}")
    key, external = _key(api_key or ""), conf[preset].get("external", True) if preset else bool(s.get("external"))
    if external and not key and not (preset and name == preset and conf[preset].get("api_key")):
        raise ValueError("외부 서비스는 API 키 필요")
    url = None
    if not preset:
        if not (base_url or s["url"]):
            raise ValueError("주소 필요. 예: http://10.0.0.5:8000/v1")
        url = normal_url(base_url or s["url"], external)
        if not external:
            providers.check_internal(url)
    db.run("INSERT INTO ai_connections(name,preset,base_url,external,secret,key_hint,created_by) VALUES (%s,%s,%s,%s,%s,%s,%s)",
           name, preset, url, external, seal(key, name) if key else None, _hint(key), actor)
    db.audit(actor, "ai.connect", name, service=service, base_url=url, external=external)
    return {"name": name, "base_url": url, "external": external}


def _hint(key: str) -> str | None:
    return key[-4:] if len(key) >= 12 else None


def _own(name: str) -> dict:
    """변경할 연결. 설정 파일로만 등록된 제공자는 화면용 기록을 새로 생성."""
    if r := providers.row(name):
        return r
    p = (load().get("providers") or {}).get(name)
    if not p:
        raise LookupError(f"AI 연결 없음: {name}")
    db.run("INSERT INTO ai_connections(name,preset,external,created_by) VALUES (%s,%s,%s,'설정 파일') ON CONFLICT DO NOTHING", name, name, p.get("external", True))
    return providers.row(name)


def edit(actor: str, name: str, base_url: str | None = None, api_key: str | None = None, projects: list[str] | None = None, allow_default: bool | None = None) -> dict:
    """지정한 항목만 변경."""
    if name == LOCAL:
        raise ValueError("기본 로컬 AI 의 주소와 키는 서버의 .env (TEAMCODE_LLM_URL, TEAMCODE_LLM_KEY)에서 변경")
    r = _own(name)
    if projects is not None:
        have = {p["name"] for p in db.rows("SELECT name FROM projects")}
        if bad := set(projects) - have:
            raise ValueError(f"프로젝트 없음: {', '.join(sorted(bad))}")
    if base_url is not None:
        if r["preset"]:
            raise ValueError("이 서비스의 주소는 고정. 다른 주소는 새 연결로 등록")
        url = normal_url(base_url, r["external"])
        if not r["external"]:
            providers.check_internal(url)
        moved = httpx.URL(url).copy_with(path="/") != httpx.URL(r["base_url"]).copy_with(path="/")
        if moved and r["secret"] and not api_key:       # 저장된 키가 다른 서버로 전송되는 상황 방지
            raise ValueError("서버 주소를 바꾸면 API 키도 다시 입력 필요")
        db.run("UPDATE ai_connections SET base_url=%s, updated_at=now() WHERE name=%s", url, name)
        if moved and r["external"]:                     # 전송 허용은 이전 주소에 대한 것이므로 다시 받음
            _forbid(name)
        db.audit(actor, "ai.address", name, base_url=url)
    if api_key is not None:
        key = _key(api_key)
        if not key and r["external"]:
            raise ValueError("외부 서비스는 API 키 필요")
        db.run("UPDATE ai_connections SET secret=%s, key_hint=%s, updated_at=now() WHERE name=%s", seal(key, name) if key else None, _hint(key), name)
        db.audit(actor, "ai.credential", name)
    if projects is not None:
        db.run("""UPDATE projects SET allow_external=CASE WHEN name = ANY(%s) THEN array_append(array_remove(allow_external,%s),%s) ELSE array_remove(allow_external,%s) END
                  WHERE (name = ANY(%s)) <> (%s = ANY(allow_external))""", projects, name, name, name, projects, name)
    if allow_default is not None:
        db.run("UPDATE ai_connections SET allow_default=%s, updated_at=now() WHERE name=%s", allow_default, name)
    if projects is not None or allow_default is not None:
        db.audit(actor, "ai.allow", name, projects=projects, allow_default=allow_default)
    return {"name": name}


def _forbid(name: str) -> None:
    db.run("UPDATE projects SET allow_external=array_remove(allow_external,%s) WHERE %s = ANY(allow_external)", name, name)
    db.run("UPDATE ai_connections SET allow_default=false WHERE name=%s", name)


def remove(actor: str, name: str) -> dict:
    if not providers.row(name):
        raise LookupError(f"화면에서 등록한 AI 연결 없음: {name}. 설정 파일의 연결은 서버의 secrets.env 에서 키 삭제")
    if used := _used(name):
        raise ValueError(f"사용 중이라 삭제 불가: {', '.join(used)}. 먼저 다른 AI 로 변경")
    _forbid(name)                                       # 같은 이름을 다시 등록해도 이전 허용이 이어지지 않도록 함
    db.run("UPDATE model_versions SET status='retired', offered=false, knowhow=false WHERE provider=%s", name)
    db.run("DELETE FROM ai_connections WHERE name=%s", name)
    db.audit(actor, "ai.disconnect", name)
    return {"name": name}


# ── 모델 목록·시험 ─────────────────────────────────────
def models(name: str) -> list[dict]:
    if name == LOCAL:
        return [{"id": v["name"], "title": llm.limits(v)["model"], "context": llm.limits(v)["max_context"]} for v in db.rows("SELECT * FROM model_versions WHERE provider='local' ORDER BY id")]
    return asyncio.run(providers.models(name))


def test(u: dict, name: str, model: str) -> dict:
    """짧은 요청 1회로 답변과 도구 호출 확인. 코드와 노하우는 보내지 않음."""
    if name == LOCAL:
        v = db.row("SELECT * FROM model_versions WHERE provider='local' AND (name=%s OR %s='') ORDER BY status='active' DESC, id LIMIT 1", model, model)
        if not v:
            raise LookupError(f"모델 없음: {model}")
    else:
        v = db.row("SELECT * FROM model_versions WHERE provider=%s AND base_model=%s ORDER BY id DESC LIMIT 1", name, model) or {"name": "시험", "provider": name, "base_model": model, "params": {}, "lora_path": None}
    ask = [{"role": "user", "content": "연결 확인입니다. report 도구를 value='ok' 로 한 번 호출하세요."}]
    t0 = time.monotonic()
    try:
        if name == LOCAL:
            msg = llm.chat(ask, v, _PING, max_tokens=512)
        else:
            async def call() -> dict:
                return await asyncio.wait_for(providers.collect(v, {"messages": ask, "tools": _PING, "max_tokens": 4096}, {"user_id": u["id"], "purpose": "연결 시험"}), 180)
            msg = asyncio.run(call())["choices"][0]["message"]
    except TimeoutError as e:
        raise RuntimeError("180초 안에 답변 없음. 모델 적재 상태 확인") from e
    except httpx.HTTPError as e:
        raise RuntimeError(f"접속 실패: {type(e).__name__}. 모델 서버 실행 여부와 주소 확인 ({load().model.base_url})") from e
    calls = [c["function"]["name"] for c in msg.get("tool_calls") or []]
    return {"seconds": round(time.monotonic() - t0, 1), "tools": "report" in calls, "reply": mask(msg.get("content") or "")[:300]}


# ── 메인 AI·AI 팀원·선택 가능 모델 지정 ────────────────
def _version(name: str, model: str, context: int | None, effort: str | None, prices: tuple[float | None, float | None]) -> dict:
    """연결과 모델에 해당하는 버전. 없으면 등록, 폐기 상태면 다시 사용."""
    if name == LOCAL:
        v = db.row("SELECT * FROM model_versions WHERE provider='local' AND (name=%s OR %s='') ORDER BY status='active' DESC, id LIMIT 1", model, model)
        if not v:
            raise LookupError(f"기본 로컬 AI 에 없는 모델: {model}")
    else:
        if not model or len(model) > 200 or not model.isprintable():
            raise ValueError("모델 이름 필요")
        try:
            providers.cfg(name)
        except providers.ProviderError as e:
            raise LookupError(str(e)) from e
        v = db.row("SELECT * FROM model_versions WHERE provider=%s AND base_model=%s AND lora_path IS NULL ORDER BY status<>'retired' DESC, id DESC LIMIT 1", name, model)
        params = {k: x for k, x in {"max_context": context, "effort": effort, "price_in": prices[0], "price_out": prices[1]}.items() if x is not None}
        if not v:
            base = re.sub(r"[^A-Za-z0-9_.-]+", "-", f"{name}-{model.split('/')[-1]}").strip("-")[:80]
            new, n = base, 1
            while db.row("SELECT 1 FROM model_versions WHERE name=%s", new):
                n += 1
                new = f"{base}-{n}"
            gate.register(new, model, None, None, name, params)
            v = db.row("SELECT * FROM model_versions WHERE name=%s", new)
        elif params:
            db.run("UPDATE model_versions SET params=coalesce(params,'{}') || %s WHERE id=%s", db.j(params), v["id"])
    if v["status"] == "retired":
        db.run("UPDATE model_versions SET status='registered' WHERE id=%s", v["id"])
    return v


def assign(actor: str, target: str, connection: str | None = None, model: str = "", context: int | None = None, effort: str | None = None,
           offer: bool | None = None, price_in: float | None = None, price_out: float | None = None) -> dict:
    """target: main = 메인 AI, knowhow = 노하우 AI, offer = 사용자가 VS Code 에서 직접 고를 수 있는 모델, 그 외 = AI 팀원 이름. 팀원과 노하우 AI 의 connection 을 비우면 메인 AI 와 동일."""
    m = None
    if target == "knowhow" and not connection:
        db.run("UPDATE model_versions SET knowhow=false WHERE knowhow")
        db.audit(actor, "ai.assign", target)
        return {"target": target, "version": None}
    if target not in ("main", "knowhow", "offer"):
        m = db.row("SELECT id, runner FROM users WHERE name=%s AND kind='ai'", target)
        if not m:
            raise LookupError(f"AI 팀원 없음: {target}")
        if m["runner"] == "mcp":
            raise ValueError("외부 AI 프로그램 팀원은 그 프로그램(Claude Code, Codex 등)에서 AI 를 선택")
        if not connection:
            members.change(actor, m["id"], "edit", model="")
            return {"target": target, "version": None}
    if not connection:
        raise ValueError("AI 연결 선택 필요")
    if connection != LOCAL and providers.is_external(connection) and not providers.enabled():
        raise ValueError("외부 AI 연결이 꺼져 있음. 서버에서 teamcode.sh external on 실행 필요")
    v = _version(connection, model.strip(), context, effort, (price_in, price_out))
    if target == "main":
        gate.set_stage(v["name"], "active", actor, keep=True)
    elif target == "knowhow":
        with db.pool().connection() as c:       # 한 트랜잭션: 지정이 비는 순간 방지
            c.execute("UPDATE model_versions SET knowhow=false WHERE knowhow")
            c.execute("UPDATE model_versions SET knowhow=true WHERE id=%s", (v["id"],))
    elif m:
        members.change(actor, m["id"], "edit", model=v["name"])
    if target == "offer" or offer is not None:
        db.run("UPDATE model_versions SET offered=%s WHERE id=%s", offer is not False, v["id"])
    db.audit(actor, "ai.assign", target, connection=connection, model=v["base_model"], version=v["name"], offer=offer)
    return {"target": target, "version": v["name"]}
