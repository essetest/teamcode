"""외부 AI 서비스 연결. 내부 공통 형식(OpenAI Chat Completions)과 서비스별 형식을 서로 변환.

종류(kind): anthropic = Claude Messages API, openai = OpenAI Responses API,
openai_compatible = Chat Completions 호환(OpenRouter, Gemini, 사내 vLLM 등).
추론 기록처럼 서비스마다 다른 내용은 provider_state 에 원문 그대로 담아 다음 요청에 되돌려 보냄. 노하우·학습 기록에는 미포함.
"""
import asyncio
import ipaddress
import json
import re
import socket
import time
from collections.abc import AsyncIterator

import httpx

from . import db
from .config import load
from .mask import mask, mask_obj
from .vault import unseal


class ProviderError(RuntimeError):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _file(name: str | None) -> dict | None:
    return (load().get("providers") or {}).get(name) if name else None


def row(name: str) -> dict | None:
    """화면·명령으로 등록한 연결."""
    return db.row("SELECT * FROM ai_connections WHERE name=%s", name)


def cfg(name: str) -> dict:
    """연결 정보. 설정 파일의 제공자는 주소를 바꿀 수 없고 화면에서 키만 등록 가능."""
    r = row(name)
    p = _file(r["preset"] if r and r["preset"] else name)
    if not p and not (r and r["base_url"]):
        raise ProviderError(500, f"등록되지 않은 AI 연결: {name}")
    if not r:
        return p
    out = dict(p) if p else {"kind": "openai_compatible", "base_url": r["base_url"], "external": r["external"], "api_key": "", "check_internal": not r["external"]}
    if r["secret"]:
        key = unseal(r["secret"], name)
        out.update(api_key=key or "", key_error=key is None)
    return out


def is_external(name: str) -> bool:
    """사내로 지정한 서버 외에는 모두 외부로 취급. 등록되지 않은 이름도 외부."""
    if name == "local":
        return False
    if p := _file(name):
        return p.get("external", True)
    r = row(name)
    return (_file(r["preset"]) or {}).get("external", True) if r and r["preset"] else r["external"] if r else True


def enabled() -> bool:
    """서버 전체의 외부 전송 허용 여부. 서버 관리자만 변경 가능: teamcode.sh external on|off"""
    return bool((load().get("external") or {}).get("enabled"))


def ready(name: str) -> bool:
    """접속 정보가 갖춰졌는지 확인. 실제 호출은 하지 않음."""
    try:
        p = cfg(name)
    except ProviderError:
        return False
    return not p.get("key_error") and (not is_external(name) or enabled() and bool(p.get("api_key")))


def allowed(repo_ids: list[int]) -> set[str]:
    """모든 저장소가 공통으로 허용한 외부 제공자. 서버 설정에서 꺼져 있으면 항상 빈 값."""
    if not enabled() or not repo_ids:
        return set()
    base = set(load()["external"].get("default_allow") or []) | {r["name"] for r in db.rows("SELECT name FROM ai_connections WHERE allow_default")}
    out = None
    for r in db.rows("""SELECT r.project_id, p.allow_external FROM repos r LEFT JOIN projects p ON p.id=r.project_id WHERE r.id = ANY(%s)""", repo_ids):
        ok = set(r["allow_external"]) if r["project_id"] else base
        out = ok if out is None else out & ok
    return out or set()


# ── 사내 주소 확인 ─────────────────────────────────────
_INTERNAL = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "127.0.0.0/8", "::1/128", "fc00::/7")


def check_internal(url: str) -> None:
    """사내로 등록한 주소가 실제로 내부망인지 확인. 외부 서비스를 사내로 등록해 전송 통제를 피하는 상황 차단."""
    u = httpx.URL(url)
    nets = [ipaddress.ip_network(n) for n in (*_INTERNAL, *((load().get("external") or {}).get("internal_networks") or []))]
    try:
        found = {ipaddress.ip_address(a[4][0].split("%")[0]) for a in socket.getaddrinfo(u.host, u.port or (443 if u.scheme == "https" else 80), type=socket.SOCK_STREAM)}
    except OSError as e:
        raise ProviderError(502, f"주소를 찾을 수 없음: {u.host}") from e
    for ip in found:
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if not any(ip in n for n in nets):
            raise ProviderError(400, f"사내 주소가 아님: {u.host} ({ip}). 외부 서비스로 등록하거나, 사내에서 쓰는 공인 대역이면 서버의 site.yaml 에 external.internal_networks 로 추가")


def shareable(repo_ids: list[int], provider: str) -> list[int]:
    """해당 제공자로 내용을 보내도 되는 저장소. 다른 프로젝트의 노하우가 섞여 나가는 상황 차단."""
    return [r for r in repo_ids if provider in allowed([r])] if is_external(provider) else list(repo_ids)


def clean(messages: list[dict]) -> list[dict]:
    return [{k: v for k, v in m.items() if k != "provider_state" and not k.startswith("_")} for m in messages]


def _state(m: dict, version: dict) -> dict | None:
    s = m.get("provider_state")
    return s if isinstance(s, dict) and (s.get("provider"), s.get("model")) == (version["provider"], version["base_model"]) else None


def _chunk(delta: dict | None = None, finish: str | None = None, **extra) -> dict:
    return {"object": "chat.completion.chunk", "choices": [{"index": 0, "delta": delta or {}, "finish_reason": finish}], **extra}


def _calls(calls: list[dict]) -> dict:
    return {"tool_calls": [{"index": i, "id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": c["arguments"]}}
                           for i, c in enumerate(calls)]}


def _usage(tokens_in: int, tokens_out: int, cost=None) -> dict:
    return {"prompt_tokens": tokens_in, "completion_tokens": tokens_out, "total_tokens": tokens_in + tokens_out, **({"cost": cost} if cost is not None else {})}


# ── Claude ─────────────────────────────────────────────
_BLOCKS = {"thinking", "redacted_thinking", "text", "tool_use"}


def to_anthropic(messages: list[dict], version: dict) -> tuple[str, list[dict]]:
    system, out = [], []

    def add(role: str, blocks: list[dict]) -> None:
        if blocks and out and out[-1]["role"] == role:      # 도구 결과 여러 건은 한 메시지로 전달
            out[-1]["content"] += blocks
        elif blocks:
            out.append({"role": role, "content": blocks})
    for m in messages:
        text = m.get("content") or ""
        if m["role"] == "system":
            system.append(text)
        elif m["role"] == "tool":
            add("user", [{"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": text or "(내용 없음)"}])
        elif m["role"] == "assistant":
            if s := _state(m, version):
                add("assistant", [b for b in s["items"] if b.get("type") in _BLOCKS])
                continue
            add("assistant", ([{"type": "text", "text": text}] if text.strip() else [])
                + [{"type": "tool_use", "id": c["id"], "name": c["function"]["name"], "input": json.loads(c["function"]["arguments"] or "{}")}
                   for c in m.get("tool_calls") or []])
        else:
            add("user", [{"type": "text", "text": text}] if text.strip() else [])
    return "\n\n".join(system), out


async def _anthropic(p: dict, version: dict, body: dict) -> AsyncIterator[dict]:
    try:
        import anthropic                        # 폐쇄망 전용 설치에서는 생략 가능한 패키지
    except ImportError as e:
        raise ProviderError(500, "anthropic 패키지 없음: pip install 'teamcode[cloud]'") from e
    system, messages = to_anthropic(body["messages"], version)
    opt = version.get("params") or {}
    args = {"model": version["base_model"], "max_tokens": body.get("max_tokens") or 16384, "messages": messages,
            "cache_control": {"type": "ephemeral"},
            # 긴 대화를 줄이면 이전 추론 기록이 무효가 됨. 오류 대신 해당 기록만 제외
            "thinking": {"type": "adaptive", "block_binding": {"prefix_mismatch_behavior": "drop_block"}},
            "betas": ["thinking-binding-controls-2026-08-01"]}
    if system:
        args["system"] = system
    if opt.get("effort"):
        args["output_config"] = {"effort": opt["effort"]}
    if body.get("tools"):
        args["tools"] = [{"name": t["function"]["name"], "description": t["function"].get("description", ""),
                          "input_schema": t["function"]["parameters"]} for t in body["tools"]]
    client = anthropic.AsyncAnthropic(api_key=p.get("api_key") or None, base_url=p.get("base_url") or None, timeout=p.get("timeout_s", 600))
    try:
        async with client, client.beta.messages.stream(**args) as s:
            async for e in s:
                if e.type == "text":
                    yield _chunk({"content": e.text})
                elif e.type == "content_block_start" and e.content_block.type in ("thinking", "tool_use"):
                    yield _chunk({"reasoning_content": " "})         # 화면의 진행 표시용
            r = await s.get_final_message()
    except anthropic.APIStatusError as e:
        raise ProviderError(e.status_code, f"Claude 응답 {e.status_code}: {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise ProviderError(502, f"Claude 접속 실패: {type(e).__name__}") from e
    if r.stop_reason == "refusal":
        raise ProviderError(422, "모델이 답변을 거부함. 지시를 바꾸거나 다른 모델 선택")
    items = [{k: v for k, v in b.to_dict(mode="json").items() if k != "parsed_output"} for b in r.content]
    calls = [{"id": b["id"], "name": b["name"], "arguments": json.dumps(b["input"], ensure_ascii=False)} for b in items if b["type"] == "tool_use"] \
        if r.stop_reason == "tool_use" else []       # 길이 초과로 잘린 호출은 실행하지 않음
    if calls:
        yield _chunk(_calls(calls))
    u = r.usage
    yield _chunk({}, "tool_calls" if calls else "length" if r.stop_reason in ("max_tokens", "model_context_window_exceeded") else "stop",
                 usage=_usage(u.input_tokens + (u.cache_read_input_tokens or 0) + (u.cache_creation_input_tokens or 0), u.output_tokens),
                 provider_state={"items": items} if r.stop_reason in ("tool_use", "end_turn") else None)


# ── HTTP 공통 ──────────────────────────────────────────
async def _sse(p: dict, path: str, body: dict) -> AsyncIterator[dict]:
    """요청 1건의 스트리밍 응답. 답변 시작 전의 일시 오류만 2회 재시도."""
    async with httpx.AsyncClient(timeout=httpx.Timeout(p.get("timeout_s", 600), connect=20)) as client:
        for n in range(3):
            try:
                async with client.stream("POST", p["base_url"].rstrip("/") + path, json=body,
                                         headers=_auth(p)) as r:
                    if r.status_code == 200:
                        async for line in r.aiter_lines():
                            if line.startswith("data:") and (raw := line[5:].strip()) != "[DONE]" and raw:
                                yield json.loads(raw)
                        return
                    text = (await r.aread()).decode(errors="replace")
                    if r.status_code not in (408, 409, 429, 500, 502, 503, 504) or n == 2:
                        raise ProviderError(r.status_code, f"{p['name']} 응답 {r.status_code}: {_detail(text)}")
                    wait = min(float(r.headers.get("retry-after") or 0) if re.fullmatch(r"[\d.]+", r.headers.get("retry-after", "")) else 0, 20)
            except httpx.ConnectError as e:
                if n == 2:
                    raise ProviderError(502, f"{p['name']} 접속 실패: {e}") from e
                wait = 0
            except httpx.HTTPError as e:
                raise ProviderError(502, f"{p['name']} 연결 끊김: {type(e).__name__}") from e
            await asyncio.sleep(wait or 2 ** n)


def _auth(p: dict) -> dict:
    return {**({"Authorization": f"Bearer {p['api_key']}"} if p.get("api_key") else {}), **(p.get("headers") or {})}


def _detail(text: str) -> str:
    try:
        e = json.loads(text)
        e = (e[0] if isinstance(e, list) else e).get("error", e)
        return str(e.get("message", e) if isinstance(e, dict) else e)[:500]
    except (ValueError, AttributeError, IndexError):
        return text[:300]


# ── OpenAI (Responses API) ─────────────────────────────
def to_responses(messages: list[dict], version: dict) -> tuple[str, list[dict]]:
    system, out = [], []
    for m in messages:
        text = m.get("content") or ""
        if m["role"] == "system":
            system.append(text)
        elif m["role"] == "tool":
            out.append({"type": "function_call_output", "call_id": m["tool_call_id"], "output": text})
        elif m["role"] == "assistant" and (s := _state(m, version)):
            out += [i for i in s["items"] if i.get("type") in ("reasoning", "message", "function_call")]
        else:
            if text:
                out.append({"role": m["role"], "content": text})
            out += [{"type": "function_call", "call_id": c["id"], "name": c["function"]["name"], "arguments": c["function"]["arguments"]}
                    for c in m.get("tool_calls") or []]
    return "\n\n".join(system), out


async def _openai(p: dict, version: dict, body: dict) -> AsyncIterator[dict]:
    system, items = to_responses(body["messages"], version)
    opt = version.get("params") or {}
    req = {"model": version["base_model"], "input": items, "stream": True, "store": False, "include": ["reasoning.encrypted_content"],
           "max_output_tokens": body.get("max_tokens") or 16384, **({"instructions": system} if system else {}),
           **({"reasoning": {"effort": opt["effort"]}} if opt.get("effort") else {}), **(p.get("extra") or {})}
    if body.get("tools"):
        req["tools"] = [{"type": "function", "name": t["function"]["name"], "description": t["function"].get("description", ""),
                         "parameters": t["function"]["parameters"], "strict": False} for t in body["tools"]]
    r = None
    async for e in _sse(p, "/responses", req):
        t = e.get("type")
        if t in ("response.output_text.delta", "response.refusal.delta"):
            yield _chunk({"content": e["delta"]})
        elif t == "response.output_item.added" and e["item"]["type"] in ("reasoning", "function_call"):
            yield _chunk({"reasoning_content": " "})
        elif t == "error" or t == "response.failed":
            err = e.get("error") or (e.get("response") or {}).get("error") or e
            raise ProviderError(502, f"{p['name']} 오류: {err.get('message') or err.get('code')}")
        elif t in ("response.completed", "response.incomplete"):
            r = e["response"]
    if not r:
        raise ProviderError(502, f"{p['name']} 응답이 중간에 끊김")
    done = r["status"] == "completed"
    calls = [{"id": i["call_id"], "name": i["name"], "arguments": i["arguments"]} for i in r["output"] if i["type"] == "function_call"] if done else []
    if calls:
        yield _chunk(_calls(calls))
    u = r.get("usage") or {}
    yield _chunk({}, "tool_calls" if calls else "stop" if done else "length", usage=_usage(u.get("input_tokens", 0), u.get("output_tokens", 0)),
                 provider_state={"items": r["output"]} if done else None)


# ── Chat Completions 호환 (OpenRouter, Gemini, 사내 vLLM) ──
def to_compatible(messages: list[dict], version: dict) -> list[dict]:
    out = []
    for m, plain in zip(messages, clean(messages)):
        if m["role"] == "assistant" and (s := _state(m, version)):
            if s.get("reasoning_details"):
                plain["reasoning_details"] = s["reasoning_details"]
            if s.get("extra") and plain.get("tool_calls"):
                plain["tool_calls"] = [{**c, **({"extra_content": s["extra"][c["id"]]} if c["id"] in s["extra"] else {})} for c in plain["tool_calls"]]
        out.append(plain)
    return out


async def _compatible(p: dict, version: dict, body: dict) -> AsyncIterator[dict]:
    opt = version.get("params") or {}
    req = {"model": version["base_model"], "messages": to_compatible(body["messages"], version), "stream": True,
           "stream_options": {"include_usage": True}, "max_tokens": body.get("max_tokens") or 16384,
           **{k: opt[k] for k in ("temperature", "top_p") if k in opt}, **(p.get("extra") or {})}
    if opt.get("effort"):
        req.update({"reasoning": {"effort": opt["effort"]}} if p.get("effort_style") == "openrouter" else {"reasoning_effort": opt["effort"]})
    if body.get("tools"):
        req["tools"] = body["tools"]
    details, calls, finish, usage = [], {}, None, {}
    async for d in _sse(p, "/chat/completions", req):
        c = (d.get("choices") or [{}])[0]
        if err := d.get("error") or c.get("error"):
            raise ProviderError(502, f"{p['name']} 오류: {err.get('message') if isinstance(err, dict) else err}")
        usage, finish = d.get("usage") or usage, c.get("finish_reason") or finish
        delta = c.get("delta") or {}
        details += delta.get("reasoning_details") or []
        if delta.get("reasoning_details") or delta.get("reasoning") or delta.get("reasoning_content"):
            yield _chunk({"reasoning_content": delta.get("reasoning") or delta.get("reasoning_content") or " "})
        if delta.get("content"):
            yield _chunk({"content": delta["content"]})
        for t in delta.get("tool_calls") or []:
            # 순번을 생략하는 서비스 대비: 새 id 는 새 호출, id 없음은 마지막 호출의 뒷부분
            i = t.get("index")
            i = i if i is not None else next((k for k, v in calls.items() if v["id"] == t.get("id")), len(calls)) if t.get("id") else max(calls, default=0)
            cur = calls.setdefault(i, {"id": "", "name": "", "arguments": "", "extra": None})
            f = t.get("function") or {}
            cur.update(id=cur["id"] or t.get("id") or "", name=cur["name"] + (f.get("name") or ""), arguments=cur["arguments"] + (f.get("arguments") or ""),
                       extra=t.get("extra_content") or cur["extra"])
    if finish is None:
        raise ProviderError(502, f"{p['name']} 응답이 중간에 끊김")
    if finish == "content_filter":
        raise ProviderError(422, "모델이 답변을 거부함. 지시를 바꾸거나 다른 모델 선택")
    found = [{**c, "id": c["id"] or f"call_{i}"} for i, c in sorted(calls.items())] if finish != "length" else []
    if found:
        yield _chunk(_calls(found))
    state = {"reasoning_details": _join(details), "extra": {c["id"]: c["extra"] for c in found if c["extra"]}}
    yield _chunk({}, "tool_calls" if found else finish, usage=_usage(usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0), usage.get("cost")),
                 provider_state=state if any(state.values()) else None)


def _join(details: list[dict]) -> list[dict]:
    """나뉘어 도착한 추론 기록을 순서대로 합침. 같은 순번·종류의 글만 이어 붙임."""
    out: list[dict] = []
    for d in details:
        last = out[-1] if out else None
        if last and d.get("index") is not None and (last.get("index"), last["type"]) == (d["index"], d["type"]) and d["type"] != "reasoning.encrypted":
            for k, v in d.items():
                last[k] = (last.get(k) or "") + v if k in ("text", "summary") and v else v if v is not None else last.get(k)
        else:
            out.append(dict(d))
    return out


# ── 공용 입구 ──────────────────────────────────────────
KINDS = {"anthropic": _anthropic, "openai": _openai, "openai_compatible": _compatible}


async def stream(version: dict, body: dict, ctx: dict) -> AsyncIterator[dict]:
    """외부 호출 1건. ctx: user_id, repo_id, purpose, ref. 한도 확인 → 가림 → 전송 → 기록."""
    name = version["provider"]
    p = {"name": name, **cfg(name)}
    if p.get("kind") not in KINDS:
        raise ProviderError(500, f"제공자 종류 오류: {name}")
    ext = is_external(name)
    await asyncio.to_thread(_usable, p, ext)
    # 비밀번호·키는 외부로 보내기 전에 가림. provider_state 는 서비스가 만든 서명 값이므로 원문 유지
    body = {**body, "messages": [{**mask_obj(m), **({"provider_state": s} if s else {})}
                                 for m, s in zip(clean(body["messages"]), (x.get("provider_state") for x in body["messages"]))],
            **({"tools": mask_obj(body["tools"])} if body.get("tools") else {})}
    if ext:
        await asyncio.to_thread(_guard, ctx, body)
    t0, text, end, status = time.monotonic(), [], {}, "중단"
    try:
        async for c in KINDS[p["kind"]](p, version, body):
            d = c["choices"][0]["delta"]
            text.append(d.get("content") or "")
            text += [json.dumps(d["tool_calls"], ensure_ascii=False)] if d.get("tool_calls") else []
            if s := c.pop("provider_state", None):
                c["provider_state"] = {"provider": name, "model": version["base_model"], **s}
            end = c.get("usage") or end
            if c["choices"][0]["finish_reason"]:
                status = "완료"
            yield c
    except ProviderError as e:
        status = f"오류: {e}"[:500]
        raise
    finally:
        if ext:
            await asyncio.shield(asyncio.to_thread(_record, version, body, ctx, "".join(text), end, status, time.monotonic() - t0))


def _usable(p: dict, ext: bool) -> None:
    if ext and not enabled():
        raise ProviderError(403, "외부 AI 연결이 꺼져 있음. 서버에서 teamcode.sh external on 실행 필요")
    if p.get("key_error"):
        raise ProviderError(500, f"{p['name']} 의 저장된 키를 읽을 수 없음. AI 연결 화면에서 키 다시 입력")
    if p.get("check_internal"):
        check_internal(p["base_url"])


_NOT_CHAT = re.compile(r"(?i)embed|whisper|\btts\b|-tts|dall-e|moderation|rerank|transcribe|bge-")


async def models(name: str) -> list[dict]:
    """서비스가 제공하는 모델 목록. id 외의 값은 서비스가 알려 준 경우만 포함: context(최대 입력 토큰), tools, price_in·price_out(100만 토큰당 달러)."""
    p = {"name": name, **cfg(name)}
    await asyncio.to_thread(_usable, p, is_external(name))
    if p["kind"] == "anthropic":
        import anthropic
        try:
            async with anthropic.AsyncAnthropic(api_key=p.get("api_key") or None, base_url=p.get("base_url") or None, timeout=30) as client:
                found = [m.model_dump() async for m in client.models.list(limit=1000)]
        except anthropic.APIStatusError as e:
            raise ProviderError(e.status_code, f"{name} 응답 {e.status_code}: {e.message}") from e
        except anthropic.APIConnectionError as e:
            raise ProviderError(502, f"{name} 접속 실패") from e
    else:
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                r = await client.get(p["base_url"].rstrip("/") + "/models", headers=_auth(p))
        except httpx.HTTPError as e:
            raise ProviderError(502, f"{name} 접속 실패: {type(e).__name__}. 주소와 서버 실행 여부 확인") from e
        if r.status_code != 200:
            raise ProviderError(r.status_code, f"{name} 응답 {r.status_code}: {_detail(r.text)}")
        try:
            data = r.json()
            found = data["data"] if isinstance(data, dict) else data
            assert isinstance(found, list)
        except (ValueError, KeyError, AssertionError) as e:
            raise ProviderError(502, f"{name} 의 모델 목록 형식을 알 수 없음. 주소 끝의 /v1 확인") from e
    out = []
    for m in found:
        mid = str(m.get("id") or "").removeprefix("models/") if isinstance(m, dict) else ""
        if not mid or _NOT_CHAT.search(mid):
            continue
        x = {"id": mid}
        ctx = next((m[k] for k in ("max_input_tokens", "context_length", "max_model_len", "max_context_length") if m.get(k)), None) or (m.get("meta") or {}).get("n_ctx")
        if isinstance(ctx, int):
            x["context"] = ctx
        if isinstance(m.get("supported_parameters"), list):
            x["tools"] = "tools" in m["supported_parameters"]
        try:
            price = [round(float(m["pricing"][k]) * 1e6, 6) for k in ("prompt", "completion")]
            if min(price) >= 0:                 # OpenRouter 는 단가가 정해지지 않은 모델을 -1 로 표시
                x.update(price_in=price[0], price_out=price[1])
        except (KeyError, TypeError, ValueError):
            pass
        out.append(x)
    return sorted(out, key=lambda x: x["id"])


def _guard(ctx: dict, body: dict) -> None:
    e = load().external
    for rx in e.get("deny_patterns") or []:
        if any(re.search(rx, json.dumps(m, ensure_ascii=False)) for m in [*clean(body["messages"]), *(body.get("tools") or [])]):
            raise ProviderError(403, "외부 전송 금지 문구 포함. 내부 모델 선택 필요")
    limit = e.get("daily_tokens_per_user") or 0
    used = db.row("""SELECT coalesce(sum(coalesce(tokens_in,0)+coalesce(tokens_out,0)),0) AS n FROM external_calls
                     WHERE user_id=%s AND created_at >= date_trunc('day', now())""", ctx.get("user_id"))["n"]
    if limit and used >= limit:
        raise ProviderError(429, f"오늘의 외부 AI 사용 한도 도달: {used:,} / {limit:,} 토큰")


def _record(version: dict, body: dict, ctx: dict, text: str, usage: dict, status: str, seconds: float) -> None:
    ms, opt = clean(body["messages"]), version.get("params") or {}
    last = max((i for i, m in enumerate(ms) if m["role"] == "assistant"), default=-1)
    cost = usage.get("cost")
    if cost is None and "price_in" in opt:      # 서비스가 금액을 알려 주지 않으면 등록한 단가로 계산(캐시 할인 미반영)
        cost = (usage.get("prompt_tokens", 0) * opt["price_in"] + usage.get("completion_tokens", 0) * opt.get("price_out", 0)) / 1e6
    db.run("""INSERT INTO external_calls(user_id,repo_id,provider,model,purpose,ref,chars_sent,message_count,new_messages,response,
              tokens_in,tokens_out,cost_usd,status,seconds) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
           ctx.get("user_id"), ctx.get("repo_id"), version["provider"], version["base_model"], ctx.get("purpose", "대화"), ctx.get("ref"),
           len(json.dumps(ms, ensure_ascii=False)), len(ms), db.j(ms[last + 1:]), text.replace("\0", ""),
           usage.get("prompt_tokens"), usage.get("completion_tokens"), cost, status, seconds)


def hand_over(u: dict, repo_id: int | None, tool: str, args: dict, text: str, ref: str | None) -> str:
    """외부 AI 프로그램(MCP 팀원)에 돌려주는 도구 결과 1건. 모델 호출과 같은 가림·금지 문구·하루 한도·기록 적용.
    토큰 수는 이 서버가 알 수 없으므로 글자 수 / 3 으로 추정."""
    text = mask(text).replace("\0", "")
    _guard({"user_id": u["id"]}, {"messages": [{"role": "tool", "content": text}]})
    db.run("""INSERT INTO external_calls(user_id,repo_id,provider,model,purpose,ref,chars_sent,message_count,new_messages,response,tokens_in,tokens_out,status,seconds)
              VALUES (%s,%s,%s,%s,'외부 AI 팀원',%s,%s,1,%s,'',%s,0,'완료',0)""", u["id"], repo_id, u["provider"], u["model"] or "-", ref, len(text),
           db.j([{"role": "tool", "name": tool, "arguments": mask_obj(args), "content": text}]), len(text) // 3)
    return text


async def collect(version: dict, body: dict, ctx: dict) -> dict:
    """스트리밍을 모아 일반 응답 1건으로 반환."""
    msg, out = {"role": "assistant", "content": ""}, {}
    async for c in stream(version, body, ctx):
        d = c["choices"][0]["delta"]
        msg["content"] += d.get("content") or ""
        if d.get("tool_calls"):
            msg["tool_calls"] = [{k: v for k, v in t.items() if k != "index"} for t in d["tool_calls"]]
        if c.get("provider_state"):
            msg["provider_state"] = c["provider_state"]
        out = {"finish_reason": c["choices"][0]["finish_reason"], "usage": c.get("usage") or {}}
    return {"object": "chat.completion", "choices": [{"index": 0, "message": msg, "finish_reason": out.get("finish_reason")}], "usage": out.get("usage", {})}
