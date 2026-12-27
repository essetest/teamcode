"""모델 호출: 버전 선택, 로컬 모델 서버(llama-server) 대화·임베딩·순위 조정. 외부 서비스는 providers 로 전달."""
import asyncio
import hashlib
import logging
import time
from pathlib import Path

import httpx

from . import db, providers
from .config import load

log = logging.getLogger("teamcode.llm")


def _headers() -> dict:
    return {"Authorization": f"Bearer {load().model.api_key}"}


def pick_version(user_key: str) -> dict:
    """시범 배포 버전이 있으면 사용자 일부(canary_percent)에게만 적용. 같은 사용자는 항상 같은 버전."""
    versions = {v["status"]: v for v in db.rows(
        "SELECT * FROM model_versions WHERE status IN ('active','canary')")}
    bucket = int(hashlib.sha256(user_key.encode()).hexdigest(), 16) % 100
    if "canary" in versions and bucket < load().gate.canary_percent:
        return versions["canary"]
    return versions["active"]


def choices(user_key: str, repo_ids: list[int]) -> list[dict]:
    """해당 저장소에서 쓸 수 있는 모델. 첫 항목이 기본값. 허용하지 않은 외부 모델은 제외."""
    first = pick_version(user_key)
    ok = providers.allowed(repo_ids)
    vs = [first, *(v for v in db.rows("SELECT * FROM model_versions WHERE status<>'retired' AND (offered OR status='active') ORDER BY id") if v["id"] != first["id"])]
    return [v for v in vs if not providers.is_external(v["provider"]) or v["provider"] in ok]


def choose(user_key: str, repo_ids: list[int], want: str | None = None) -> dict:
    """작업에 쓸 모델 1개. 허용 모델이 없거나 선택한 모델이 허용되지 않으면 오류. 몰래 다른 모델로 바꾸지 않음."""
    vs = choices(user_key, repo_ids)
    v = next((v for v in vs if v["name"] == want), None) if want else vs[0] if vs else None
    if not v:
        raise PermissionError(f"이 프로젝트에서 사용할 수 없는 모델: {want}" if want else "이 프로젝트에 허용된 모델 없음. 관리자 확인 필요")
    return v


def knowhow_ai() -> dict | None:
    """따로 지정한 노하우 AI. 없으면 메인 AI 가 겸함."""
    return db.row("SELECT * FROM model_versions WHERE knowhow AND status<>'retired'")


def for_knowhow(repo_ids: list[int], user_key: str = "nightly", want: str | None = None) -> dict:
    """노하우 추출·요약·답변에 쓸 모델. want 는 메인 AI 가 겸할 때만 적용. 전송이 허용되지 않아도 메인 AI 로 바꾸지 않음."""
    v = knowhow_ai()
    if not v:
        return choose(user_key, repo_ids, want)
    if providers.is_external(v["provider"]) and v["provider"] not in providers.allowed(repo_ids):
        raise PermissionError("이 프로젝트에서는 노하우 AI 로 전송할 수 없음. 관리자 확인 필요")
    return v


def limits(v: dict) -> dict:
    """확장이 대화 길이를 맞출 때 쓰는 값."""
    m, p = load().model, v.get("params") or {}
    return {"name": v["name"], "model": m.get("label") or v["base_model"] if v["provider"] == "local" else v["base_model"], "provider": v["provider"],
            "external": providers.is_external(v["provider"]), "max_context": p.get("max_context", m.max_context)}


_loras: tuple[float, dict[str, int]] = (0.0, {})


def loaded_loras(fresh: bool = False) -> dict[str, int]:
    """모델 서버에 적재된 LoRA {파일명: id}. 재시작으로 순서가 바뀔 수 있어 30초마다 재조회. LoRA 기능이 없는 서버(Mac 의 oMLX 등)는 빈 값."""
    global _loras
    if fresh or time.monotonic() - _loras[0] > 30:
        r = httpx.get(f"{load().model.base_url}/lora-adapters", headers=_headers(), timeout=10)
        if r.status_code != 404:
            r.raise_for_status()
        _loras = (time.monotonic(), {} if r.status_code == 404 else {Path(x["path"]).name: x["id"] for x in r.json()})
    return _loras[1]


def lora_of(version: dict) -> list[dict]:
    """적재된 LoRA 전체의 배율 명시. 빈 목록·생략은 서버 기본값(적용됨)으로 처리되므로 미사용분도 0 으로 전달."""
    want, loaded = Path(version["lora_path"] or "").name, loaded_loras()
    if want and want not in loaded:
        raise RuntimeError(f"모델 서버에 LoRA 미적재: {want}. /etc/teamcode/llama.env 확인 후 재시작 필요")
    return [{"id": i, "scale": 1.0 if name == want else 0.0} for name, i in loaded.items()]


def upstream_body(body: dict, version: dict) -> dict:
    """모델명·LoRA·기본 생성 옵션 적용. 사용자가 보낸 lora 값은 무시."""
    m = load().model
    out = {"temperature": m.temperature, "top_p": m.top_p, "top_k": m.get("top_k", 20), **body, "model": m.name}
    out.pop("lora", None)
    if loras := lora_of(version):
        out["lora"] = loras
    effort = m.get("reasoning_effort")          # 추론 강도 방식 모델(Muse Glimmer 등)은 enable_thinking 미사용
    out.setdefault("chat_template_kwargs",
                   {"reasoning_effort": effort} if effort else {"enable_thinking": bool(m.thinking)})
    return out


async def _watched(job, watch) -> dict:
    """답변을 기다리는 동안 5초마다 watch 확인. 예외가 나면 모델 서버의 연결을 끊어 생성도 멈추게 함."""
    job = asyncio.ensure_future(job)
    while not (await asyncio.wait({job}, timeout=5))[0]:
        try:
            await asyncio.to_thread(watch)
        except BaseException:
            job.cancel()
            await asyncio.gather(job, return_exceptions=True)
            raise
    return job.result()


def chat(messages: list[dict], version: dict, tools: list | None = None, ctx: dict | None = None, watch=None, **options) -> dict:
    """응답 message(dict) 반환. ctx: 외부 전송 기록용 사용자·작업 정보. watch: 기다릴 필요가 없어지면 예외를 내는 함수(연결로 등록한 AI 에만 적용)."""
    body = {"messages": messages, **options}
    if tools:
        body["tools"] = tools
    if version.get("provider", "local") != "local":
        if "max_tokens" in body:
            body["max_tokens"] += 8192          # 추론 과정이 답변 몫을 소진하는 상황 방지
        job = providers.collect(version, body, ctx or {})
        data = asyncio.run(_watched(job, watch) if watch else job)
        return {**data["choices"][0]["message"], "_tokens": data["usage"].get("total_tokens", 0)}
    body["messages"] = providers.clean(messages)
    m = load().model
    if "max_tokens" in body and (m.get("reasoning_effort") or m.thinking):
        body["max_tokens"] += 8192              # 추론 과정이 답변 몫을 소진하는 상황 방지
    r = httpx.post(f"{m.base_url}/v1/chat/completions", json=upstream_body(body, version),
                   headers=_headers(), timeout=m.timeout_s)
    if r.status_code != 200:
        raise RuntimeError(f"모델 서버 오류 {r.status_code}: {r.text[:500]}")
    data = r.json()
    msg = data["choices"][0]["message"]
    msg["_tokens"] = data.get("usage", {}).get("total_tokens", 0)
    return msg


def embed(texts: list[str]) -> list[list[float] | None]:
    """실패 시 None 목록 반환 → 키워드 검색만으로 동작."""
    cfg = load().embed
    if not cfg.enabled or not texts:
        return [None] * len(texts)
    out: list = []
    try:
        for i in range(0, len(texts), 16):
            batch = [t[:6000] or " " for t in texts[i:i + 16]]
            r = httpx.post(f"{cfg.base_url}/v1/embeddings", json={"input": batch, "model": "embed"},
                           headers=_headers(), timeout=120)
            r.raise_for_status()
            data = sorted(r.json()["data"], key=lambda d: d["index"])
            out += [d["embedding"] for d in data]
        if len(out[0]) != cfg.dim:
            raise ValueError(f"임베딩 차원 불일치: 설정 {cfg.dim}, 실제 {len(out[0])}")
        return out
    except (httpx.HTTPError, KeyError) as e:
        log.warning("임베딩 실패, 키워드 검색으로 대체: %s", e)
        return [None] * len(texts)


def rerank(query: str, docs: list[str]) -> list[float] | None:
    cfg = load().rerank
    if not cfg.enabled or not docs:
        return None
    try:
        r = httpx.post(f"{cfg.base_url}/v1/rerank", headers=_headers(), timeout=30,
                       json={"model": "rerank", "query": query, "documents": [d[:2000] for d in docs]})
        r.raise_for_status()
        scores = [0.0] * len(docs)
        for x in r.json()["results"]:
            scores[x["index"]] = x["relevance_score"]
        return scores
    except (httpx.HTTPError, KeyError) as e:
        log.warning("순위 조정 실패, 기본 순위 사용: %s", e)
        return None
