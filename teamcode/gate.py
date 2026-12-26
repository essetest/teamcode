"""평가 게이트: 평가 과제 실행, 두 버전 비교, 배포 판정, 단계 전환."""
import random
import re
import shutil
import time
import uuid
from pathlib import Path

import yaml

from . import agent, dataset, db, gitops, llm, providers, sessions, team, verifier
from .config import load
from .gitops import Workspace


def load_tasks(folder: Path) -> list[dict]:
    """evals/tasks/*.yaml. 형식은 evals/README.md 참고."""
    out = []
    for f in sorted((folder / "tasks").glob("*.yaml")):
        t = yaml.safe_load(f.read_text(encoding="utf-8"))
        t["id"], t["dir"] = f.stem, folder
        out.append(t)
    return out


def _knowledge(t: dict, repo: dict) -> str:
    """효과 비교용 노하우. 정답 유출 방지: exclude.yaml 의 커밋·파일과 과제의 knowledge_before 이후 사례 제외."""
    commits, files = dataset._excluded(str(t["dir"]))
    bad = {m["id"] for m in db.rows("""SELECT m.id, m.ref, m.paths, m.created_at::date::text AS day, t.final_commit, s.base_commit FROM memories m
            LEFT JOIN tasks t ON t.id=m.task_id LEFT JOIN sessions s ON s.id=m.session_id WHERE m.repo_id=%s""", repo["id"])
           if commits & {m["ref"], m["final_commit"], m["base_commit"]} or files & set(m["paths"])
           or t.get("knowledge_before") and m["day"] >= str(t["knowledge_before"])}
    found = [m for m in sessions.find_knowledge(t["instruction"], repo["id"], [repo["id"]], limit=15) if m["id"] not in bad][:5]
    return sessions.knowledge_text(found)


def _run_one(t: dict, version: dict, use_skills: bool, uid: int, know: bool = False) -> tuple[bool, str]:
    repo = db.row("SELECT * FROM repos WHERE name=%s", t["repo"])
    if not repo:
        raise ValueError(f"저장소 미등록: {t['repo']}")
    if providers.is_external(version["provider"]) and version["provider"] not in providers.allowed([repo["id"]]):
        raise ValueError(f"{t['repo']} 저장소는 {version['provider']} 전송 미허용")
    commit = gitops.rev(repo, t["base_commit"])
    name = f"eval-{uuid.uuid4().hex[:8]}"
    # 정답 유출 방지: 색인 미제공, 작업 폴더 안에서만 탐색. 과거 사례는 노하우 효과 비교(--knowledge)에서만 제공
    skills = agent.pick_skills(t["kind"], t["instruction"], uid) if use_skills else []
    a = agent.Agent(repo, commit, name, t["kind"], t["instruction"], t.get("target"), version, skills=skills, user_id=uid,
                    context=_knowledge(t, repo) if know else "", rules=team.rules_text(team.applicable(repo["id"], t["instruction"])[0]) if know else "")
    ws = None
    try:
        diff, result = agent.solve(a, commit, t.get("target"))
        if not result["passed"]:
            return False, "검증 실패: " + ", ".join(c["name"] for c in result["checks"] if c["status"] == "fail")
        if t["kind"] == "testgen":              # 삽입 결함 검출률은 verify 에서 채점 완료
            return True, ""
        ws = Workspace(repo, commit, name + "-h")
        ws.apply(diff)
        hidden = t["dir"] / "hidden" / t["id"]
        shutil.copytree(hidden, ws.dir, dirs_exist_ok=True)
        classes = [f.stem for f in hidden.rglob("*.java")]
        res, log = verifier.run_tests(ws, repo, only=classes)
        bad = [k for k, ok in res.items() if not ok]
        return bool(res) and not bad, "비공개 테스트 실패: " + ", ".join(bad) if bad else "" if res else "비공개 테스트 미실행"
    except (agent.Stop, verifier.BuildError, RuntimeError) as e:
        return False, f"{type(e).__name__}: {e}"[:1000]
    finally:
        a.ws.discard()
        if ws:
            ws.discard()


def run_eval(name: str, version_name: str, folder: str, trials: int, use_skills: bool, workers: int = 1, know: bool = False) -> dict:
    from concurrent.futures import ThreadPoolExecutor
    version = db.row("SELECT * FROM model_versions WHERE name=%s", version_name)
    if not version:
        raise ValueError(f"버전 없음: {version_name}")
    uid = db.row("SELECT id FROM users WHERE role='admin' ORDER BY id LIMIT 1")["id"]
    tasks = load_tasks(Path(folder))
    if not tasks:
        raise ValueError(f"평가 과제 없음: {folder}/tasks")
    for r in {t["repo"] for t in tasks}:
        repo = db.row("SELECT * FROM repos WHERE name=%s", r)
        if repo:
            gitops.fetch(repo)
    run = db.row("""INSERT INTO eval_runs(name, config) VALUES (%s,%s) ON CONFLICT (name) DO UPDATE SET name=excluded.name RETURNING id, config""",
                 name, db.j({"version": version_name, "skills": use_skills, "knowledge": know, "trials": trials}))
    if (run["config"]["version"], run["config"].get("knowledge", False)) != (version_name, know):
        raise ValueError(f"평가 이름 중복: {name} 은 다른 조건({run['config']['version']})의 기록")

    def job(t, k):
        if db.row("SELECT 1 FROM eval_results WHERE run_id=%s AND eval_task=%s AND trial=%s", run["id"], t["id"], k):
            return                              # 중단 후 재실행 시 완료분 건너뜀
        t0 = time.monotonic()
        ok, detail = _run_one(t, version, use_skills, uid, know)
        db.run("INSERT INTO eval_results(run_id,eval_task,suite,trial,passed,seconds,detail) VALUES (%s,%s,%s,%s,%s,%s,%s)",
               run["id"], t["id"], t.get("suite", "field"), k, ok, time.monotonic() - t0, detail)
        print(f"{t['id']} #{k}: {'통과' if ok else '실패 ' + detail}", flush=True)

    with ThreadPoolExecutor(workers) as pool:
        for f in [pool.submit(job, t, k) for t in tasks for k in range(1, trials + 1)]:
            f.result()
    return summary(name)


def _scores(name: str) -> dict[str, dict[str, dict]]:
    out: dict = {}
    for r in db.rows("""SELECT suite, eval_task, avg(passed::int)::float AS rate, avg(seconds)::float AS sec FROM eval_results r
            JOIN eval_runs e ON e.id=r.run_id WHERE e.name=%s GROUP BY 1,2""", name):
        out.setdefault(r["suite"], {})[r["eval_task"]] = r
    if not out:
        raise ValueError(f"평가 기록 없음: {name}")
    return out


def summary(name: str) -> dict:
    return {s: {"과제": len(v), "통과율": round(100 * sum(x["rate"] for x in v.values()) / len(v), 1),
                "평균 초": round(sum(x["sec"] for x in v.values()) / len(v), 1)} for s, v in _scores(name).items()}


def compare(old: str, new: str) -> dict:
    """과제 단위 짝 비교 + 부트스트랩 하한. 조건 전체 충족 시 deploy=True."""
    g, a, b = load().gate, _scores(old), _scores(new)
    if set(a) != set(b) or any(set(a[s]) != set(b[s]) for s in a):
        raise ValueError("두 평가의 과제 구성 불일치")
    if "field" not in a:
        raise ValueError("현장 과제(suite: field) 필요")
    diffs = [b["field"][k]["rate"] - a["field"][k]["rate"] for k in sorted(a["field"])]
    rng, n = random.Random(0), len(diffs)
    boot = sorted(sum(rng.choices(diffs, k=n)) / n for _ in range(10000))
    low = boot[int((1 - g.confidence) * 10000)] * 100
    gain = 100 * sum(diffs) / n
    sec = lambda x: sum(v["sec"] for v in x["field"].values()) / n        # noqa: E731
    slow = sec(b) / sec(a) - 1
    checks = {f"현장 과제 향상 {gain:+.1f}%p (기준 +{g.min_gain_pp}%p 이상)": gain >= g.min_gain_pp,
              f"향상폭 {g.confidence:.0%} 신뢰 하한 {low:+.1f}%p (기준 0 초과)": low > 0,
              f"작업 시간 변화 {slow:+.0%} (기준 +{g.max_slowdown:.0%} 이내)": slow <= g.max_slowdown}
    if "public" in a:
        d = 100 * sum(b["public"][k]["rate"] - a["public"][k]["rate"] for k in a["public"]) / len(a["public"])
        checks[f"공개 과제 변화 {d:+.1f}%p (기준 -{g.max_public_drop_pp}%p 이내)"] = d >= -g.max_public_drop_pp
    else:
        checks["공개 과제 미실행"] = False
    return {"deploy": all(checks.values()), "checks": checks, "과제 수": n}


def effect(off: str, on: str) -> dict:
    """같은 과제의 노하우 미제공·제공 결과를 짝 비교."""
    a, b = _scores(off).get("field", {}), _scores(on).get("field", {})
    if not a or set(a) != set(b):
        raise ValueError("두 평가의 과제 구성 불일치")
    diffs, n = [b[k]["rate"] - a[k]["rate"] for k in sorted(a)], len(a)
    rng = random.Random(0)
    boot = sorted(sum(rng.choices(diffs, k=n)) / n for _ in range(10000))
    lo, hi = 100 * boot[250], 100 * boot[9749]
    return {"과제 수": n, "미제공 통과율": round(100 * sum(x["rate"] for x in a.values()) / n, 1), "제공 통과율": round(100 * sum(x["rate"] for x in b.values()) / n, 1),
            "차이 %p": round(100 * sum(diffs) / n, 1), "95% 구간 %p": [round(lo, 1), round(hi, 1)],
            "판단": "표본 부족 (30과제 이상 필요)" if n < 30 else "효과 확인" if lo > 0 else "역효과. 노하우 점검 필요" if hi < 0 else "차이 불분명"}


def set_stage(version: str, stage: str, actor: str, keep: bool = False) -> None:
    """시범(canary)·전체(active) 전환. 다음 요청부터 즉시 적용, 서버 재시작 불필요.
    keep: 직전 모델을 폐기하지 않고 보관. 사용자가 고를 수 있거나 AI 팀원·노하우 AI 로 쓰는 모델은 항상 보관."""
    v = db.row("SELECT * FROM model_versions WHERE name=%s", version)
    if not v:
        raise ValueError(f"버전 없음: {version}")
    if providers.is_external(v["provider"]) and not providers.enabled():
        raise ValueError("외부 AI 연결이 꺼져 있음. 서버에서 teamcode.sh external on 실행 필요")
    if v["lora_path"] and Path(v["lora_path"]).name not in llm.loaded_loras(fresh=True):
        raise ValueError(f"모델 서버에 LoRA 미적재: {v['lora_path']}")
    with db.pool().connection() as c:           # 한 트랜잭션: 중간 상태 노출 방지
        c.execute("""UPDATE model_versions v SET status=CASE WHEN %s OR offered OR knowhow OR EXISTS (SELECT 1 FROM users WHERE model=v.name AND kind='ai' AND runner<>'mcp')
                     THEN 'registered' ELSE 'retired' END WHERE status=%s OR (status='canary' AND %s='active')""", (keep, stage, stage))
        c.execute("UPDATE model_versions SET status=%s, approved_by=%s, activated_at=now() WHERE id=%s",
                  (stage, actor, v["id"]))
    db.audit(actor, f"deploy.{stage}", version)


def register(name: str, base_model: str, lora: str | None, dataset_hash: str | None, provider: str = "local",
             params: dict | None = None, offered: bool = False) -> None:
    if not re.fullmatch(r"[\w.-]+", name):
        raise ValueError("버전 이름: 영문·숫자·.-_ 만 사용")
    if provider != "local":
        providers.cfg(provider)                 # 등록된 연결인지 확인
        if lora:
            raise ValueError("LoRA 는 로컬 모델 전용")
    db.run("INSERT INTO model_versions(name,base_model,lora_path,dataset_hash,provider,params,offered) VALUES (%s,%s,%s,%s,%s,%s,%s)",
           name, base_model, lora, dataset_hash, provider, db.j(params or {}), offered)
