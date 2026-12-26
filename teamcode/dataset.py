"""학습 데이터 생성: A등급 작업 → SFT, 사람 수정 이력 → DPO."""
import hashlib
import json
import random
from collections import defaultdict
from pathlib import Path

import yaml

from . import client, db, providers, sessions
from .agent import TOOLS
from .config import load
from .mask import mask, mask_obj

PATCH_SYSTEM = "당신은 Java 저장소를 수정하는 개발 에이전트입니다. 지시에 맞는 변경분을 unified diff 로 출력합니다."


def _excluded(evals: str) -> tuple[set, set]:
    """평가 과제 관련 커밋·파일. evals/exclude.yaml"""
    f = Path(evals) / "exclude.yaml"
    x = (yaml.safe_load(f.read_text(encoding="utf-8")) if f.exists() else None) or {}
    return set(x.get("commits") or []), set(x.get("files") or [])


def _body(diff: str) -> str:
    return "\n".join(s for s in diff.splitlines() if not s.startswith(("index ", "diff --git "))).strip()


def _cap(items: list[dict], key: str, share: float) -> list[dict]:
    """그룹별 비중 상한. 그룹 4개 미만이면 상한 충족이 불가능하므로 미적용."""
    groups = defaultdict(list)
    for x in items:
        groups[x[key]].append(x)
    if len(groups) < 4:
        return items
    while True:
        limit = max(1, int(share * sum(map(len, groups.values()))))
        big = [k for k, v in groups.items() if len(v) > limit]
        if not big:
            return [x for v in groups.values() for x in v]
        for k in big:
            groups[k] = groups[k][:limit]


def _sessions(commits: set, files: set, seen: set) -> list[dict]:
    """VS Code 작업 중 A등급(기준 브랜치에 유지된 수락분)만 사용."""
    out = []
    for s in db.rows("""SELECT s.id, s.repo_id, s.user_id, s.instruction, s.parent_id, s.base_commit FROM sessions s
            JOIN repos r ON r.id=s.repo_id WHERE s.grade='A' AND r.train_allowed AND NOT coalesce(s.model_version, '') = ANY(%s) ORDER BY s.id""", _outside()):
        ev = db.rows("SELECT type, data FROM session_events WHERE session_id=%s ORDER BY seq", s["id"])
        diff = sessions.diffs(ev, True)
        key = hashlib.sha256(_body(diff).encode()).hexdigest()
        if not diff.strip() or key in seen or s["base_commit"] in commits or any(f"+++ b/{f}" in diff for f in files):
            continue
        seen.add(key)
        out.append({**s, "events": ev, "diff": diff})
    return out


def _outside() -> list[str]:
    """외부 모델 버전 이름. 외부 모델이 만든 결과는 서비스 약관 확인 전까지 학습에서 제외."""
    if load().dataset.get("external_outputs"):
        return []
    return [v["name"] for v in db.rows("SELECT name, provider FROM model_versions") if providers.is_external(v["provider"])]


def _outside_members() -> list[int]:
    """외부 서비스 모델을 쓰는 외부 AI 팀원."""
    if load().dataset.get("external_outputs"):
        return []
    return [u["id"] for u in db.rows("SELECT id, provider FROM users WHERE runner='mcp'") if providers.is_external(u["provider"])]


def _session_rows(s: dict) -> tuple[dict, list[dict]]:
    """수정안을 모두 수락한 작업은 도구 사용 과정 전체, 일부만 수락한 작업은 수락분만 정답으로 사용."""
    ask = lambda text: [{"role": "system", "content": PATCH_SYSTEM.replace("Java ", "")}, {"role": "user", "content": mask(text)}]   # noqa: E731
    says = lambda text: [{"role": "assistant", "content": mask(text)}]                                                       # noqa: E731
    steps = [_plain(e["data"]) for e in s["events"] if e["type"] == "message"]
    rejected = sessions.diffs(s["events"], False)
    if steps and not rejected:
        sft = {"id": s["id"], "messages": steps, "tools": client.TOOLS}
    else:
        sft = {"id": s["id"], "messages": ask(s["instruction"]) + says(s["diff"]), "tools": []}
    dpo, p = [], s["parent_id"] and db.row("SELECT instruction FROM sessions WHERE id=%s AND outcome='failure'", s["parent_id"])
    if p:                                       # 직전 실패 → 이번 성공: 성공한 쪽을 선호하도록 학습
        bad = sessions.diffs(db.rows("SELECT type, data FROM session_events WHERE session_id=%s ORDER BY seq", s["parent_id"]))
        if bad.strip():
            dpo.append({"id": s["id"], "prompt": ask(f"{p['instruction']}\n추가 지시: {s['instruction']}"), "chosen": says(s["diff"]), "rejected": says(bad)})
    return sft, dpo


def export(out_dir: str, evals: str) -> dict:
    commits, files = _excluded(evals)
    tasks = db.rows("""SELECT t.id, t.repo_id, t.user_id, t.source, t.instruction, t.final_commit, p.ai_diff, p.final_diff
        FROM tasks t JOIN patches p ON p.task_id=t.id JOIN repos r ON r.id=t.repo_id
        WHERE t.grade='A' AND t.source<>'eval' AND r.train_allowed AND p.final_diff IS NOT NULL
          AND (t.source='manual' OR NOT coalesce(t.model_version, '') = ANY(%s) AND NOT coalesce(t.assignee_id = ANY(%s), false)) ORDER BY t.id""", _outside(), _outside_members())
    keep, seen = [], set()
    for t in tasks:
        key = hashlib.sha256(_body(t["final_diff"]).encode()).hexdigest()
        if key in seen or t["final_commit"] in commits or any(f" b/{f}\n" in t["final_diff"] for f in files):
            continue
        seen.add(key)
        keep.append(t)
    n_tasks = len(tasks)
    found = _sessions(commits, files, seen)
    keep += found
    share = load().dataset.max_share
    random.Random(0).shuffle(keep)
    keep = _cap(_cap(keep, "repo_id", share), "user_id", share)

    sft, dpo = [], []
    for t in keep:
        if "events" in t:
            a, b = _session_rows(t)
            sft.append(a)
            dpo += b
            continue
        prompt = [{"role": "system", "content": PATCH_SYSTEM}, {"role": "user", "content": mask(t["instruction"])}]
        final = [{"role": "assistant", "content": mask(t["final_diff"])}]
        same = _body(t["ai_diff"]) == _body(t["final_diff"])
        steps = db.rows("SELECT message FROM steps WHERE task_id=%s ORDER BY seq", t["id"])
        if same and steps and t["source"] == "agent":       # 무수정 채택: 도구 사용 과정 전체 학습
            sft.append({"id": t["id"], "messages": [_plain(s["message"]) for s in steps], "tools": TOOLS})
        else:
            sft.append({"id": t["id"], "messages": prompt + final, "tools": []})
        if not same:                                        # 사람 수정: AI 초안보다 최종본 선호 학습
            dpo.append({"id": t["id"], "prompt": prompt, "chosen": final,
                        "rejected": [{"role": "assistant", "content": mask(t["ai_diff"])}]})
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    for name, data in (("sft", sft), ("dpo", dpo)):
        text = "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in data)
        (out / f"{name}.jsonl").write_text(text, encoding="utf-8")
        digest.update(text.encode())
    info = {"후보": n_tasks + len(found), "sft": len(sft), "dpo": len(dpo), "hash": digest.hexdigest()[:16], "tasks": sorted(t["id"] for t in keep)}
    (out / "manifest.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    return info


def _plain(m: dict) -> dict:
    m = mask_obj(m)
    out = {"role": m["role"], "content": m.get("content") or ""}
    if m.get("tool_calls"):
        out["tool_calls"] = [{"type": "function", "function": {"name": c["function"]["name"],
                              "arguments": json.loads(c["function"]["arguments"] or "{}")}} for c in m["tool_calls"]]
    return out
