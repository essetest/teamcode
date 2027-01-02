"""노하우 이전: 파일 저장·등록, 폴더 → 저장소 이동, 새 모델 인계.

파일 형식: 1줄 1건 JSON. 특정 모델의 대화 형식·벡터를 포함하지 않으므로 새 모델·새 서버에서 그대로 사용.
"""
import json
import re
import secrets
from pathlib import Path

from . import dataset, db, desks, gate, index, llm, team
from .mask import mask_obj

FORMAT = 3                                      # 2: 프로젝트·모듈·규칙·정리 상태 추가, 3: 업무 공간·매뉴얼·업무 추가. 1(0.0.2)과 2도 등록 가능
KINDS = ("project", "repo", "module", "session", "memory", "rule", "skill", "doc", "job")


def export(file: str) -> dict:
    n = dict.fromkeys(KINDS, 0)
    path = Path(file)
    path.touch(mode=0o600)
    with path.open("w", encoding="utf-8") as f:
        def put(kind: str, r: dict) -> None:
            n[kind] += 1
            f.write(json.dumps({**r, "kind": kind}, ensure_ascii=False, default=str) + "\n")
        f.write(json.dumps({"kind": "header", "format": FORMAT}) + "\n")
        for p in db.rows("SELECT name, allow_external FROM projects ORDER BY id"):
            put("project", p)
        for r in db.rows("""SELECT r.name, r.git_url, r.git_aliases, r.branch, r.jdk, r.train_allowed, r.folder_key, r.label, u.name AS owner, p.name AS project,
                array(SELECT x.name FROM repo_members m JOIN users x ON x.id=m.user_id WHERE m.repo_id=r.id) AS members
                FROM repos r LEFT JOIN users u ON u.id=r.owner_id LEFT JOIN projects p ON p.id=r.project_id ORDER BY r.id"""):
            put("repo", r)
        for m in team.modules([r["id"] for r in db.rows("SELECT id FROM repos")]):
            put("module", {k: m[k] for k in ("repo", "name", "paths", "owners")})
        for s in db.rows("""SELECT s.*, r.name AS repo, u.name AS "user" FROM sessions s JOIN repos r ON r.id=s.repo_id
                JOIN users u ON u.id=s.user_id ORDER BY s.created_at"""):
            s["events"] = db.rows("SELECT seq, type, data, created_at FROM session_events WHERE session_id=%s ORDER BY seq", s["id"])
            put("session", {k: v for k, v in s.items() if k not in ("repo_id", "user_id", "memory_ids", "withheld_ids", "rule_ids", "edit_memory_ids", "task_id")})
        for m in db.rows("""SELECT r.name AS repo, m.task_id, m.session_id, m.title, m.content, m.outcome, m.lesson, m.source_model,
                m.used, m.created_at, m.kind AS case_kind, m.ref, m.paths, m.retired, m.flags, m.lesson_by, m.reviewed_by, m.reviewed_at, m.last_used, m.author, m.author_kind
                FROM memories m JOIN repos r ON r.id=m.repo_id ORDER BY m.id"""):
            put("memory", m)
        for x in db.rows("""SELECT x.scope, r.name AS repo, m.name AS module, p.name AS project, x.text, x.status, x.created_by, x.approved_by,
                x.created_at, x.updated_at FROM rules x LEFT JOIN modules m ON m.id=x.module_id LEFT JOIN repos r ON r.id=coalesce(x.repo_id, m.repo_id)
                LEFT JOIN projects p ON p.id=x.project_id ORDER BY x.id"""):
            put("rule", x)
        for s in db.rows("""SELECT s.name, s.kind AS task_kind, s.content, s.status, s.source_tasks, s.used, s.passed, s.approved_by, s.created_at,
                array(SELECT r.name FROM skill_repos x JOIN repos r ON r.id=x.repo_id WHERE x.skill_id=s.id) AS repos FROM skills s ORDER BY s.id"""):
            put("skill", s)
        for x in db.rows("SELECT r.name AS repo, d.name, d.text, d.added_by FROM desk_docs d JOIN repos r ON r.id=d.repo_id ORDER BY d.id"):
            put("doc", x)
        for x in db.rows("""SELECT j.*, j.kind AS job_kind, r.name AS repo, u.name AS "user", c.name AS closer FROM jobs j JOIN repos r ON r.id=j.repo_id
                JOIN users u ON u.id=j.user_id LEFT JOIN users c ON c.id=j.closed_by ORDER BY j.created_at"""):
            x["msgs"] = db.rows("""SELECT m.round, m.kind, m.text, m.data, m.created_at, u.name AS who, coalesce(u.kind='human', false) AS human FROM job_msgs m LEFT JOIN users u ON u.id=m.user_id WHERE m.job_id=%s ORDER BY m.id""", x["id"])
            put("job", {k: v for k, v in x.items() if k not in ("repo_id", "user_id", "closed_by", "worker", "checkers", "memory_ids", "rule_ids", "skill_ids", "stage", "lost", "not_before", "error")})
    return n


def load_file(file: str, fallback_user: str) -> dict:
    """이미 있는 항목은 건너뜀. 벡터는 현재 임베딩 모델로 새로 계산."""
    fb = db.row("SELECT id FROM users WHERE name=%s", fallback_user)
    if not fb:
        raise ValueError(f"사용자 없음: {fallback_user}")
    users = {r["name"]: r["id"] for r in db.rows("SELECT id, name FROM users")}
    uid = lambda name: users.get(name, fb["id"])                                # noqa: E731
    n = dict.fromkeys(KINDS, 0)
    repos: dict[str, int] = {}
    with open(file, encoding="utf-8") as f:
        head = json.loads(f.readline() or "{}")
        if head.get("kind") != "header" or head.get("format") not in (1, 2, FORMAT):
            raise ValueError("노하우 파일 형식 아님")
        for line in f:
            d = mask_obj(json.loads(line))      # 가림 규칙이 적던 이전 판의 파일도 현재 규칙으로 처리
            if d["kind"] == "repo":
                repos[d["name"]], new = _repo(d, uid)
                n["repo"] += new
                continue
            if d["kind"] == "project":
                # 외부 전송 허용은 새 서버에서 다시 지정. 이전 허용 상태를 자동으로 넘기지 않음
                n["project"] += db.run("INSERT INTO projects(name) VALUES (%s) ON CONFLICT DO NOTHING", d["name"])
            elif d["kind"] == "module":
                n["module"] += _module(d, repos[d["repo"]])
            elif d["kind"] == "rule":
                n["rule"] += _rule(d, repos)
            elif d["kind"] == "session":
                n["session"] += _session(d, repos[d["repo"]], uid(d["user"]))
            elif d["kind"] == "memory":
                n["memory"] += _memory(d, repos[d["repo"]])
            elif d["kind"] == "skill":
                n["skill"] += _skill(d, repos)
            elif d["kind"] == "doc":
                if not db.row("SELECT 1 FROM desk_docs WHERE repo_id=%s AND name=%s", repos[d["repo"]], d["name"]):
                    desks.add_doc(d["added_by"], repos[d["repo"]], d["name"], d["text"])
                    n["doc"] += 1
            elif d["kind"] == "job":
                n["job"] += _job(d, repos[d["repo"]], uid)
            else:
                raise ValueError(f"알 수 없는 항목: {d['kind']}")
    index.fill_embeddings()
    return n


def _job(d: dict, repo_id: int, uid) -> int:
    """지난 업무의 기록. 새 서버의 AI 를 지정할 수 없으므로 끝나지 않은 업무는 사람의 차례로 둠."""
    n = db.run("""INSERT INTO jobs(id,user_id,repo_id,kind,title,request,files,status,round,answer,models,outcome,cause,fix,closed_by,created_at,finished_at)
                  VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
               d["id"], uid(d["user"]), repo_id, d["job_kind"], d["title"], d["request"], db.j(d["files"]), d["status"] if d["status"] in ("closed", "stopped") else "review", d["round"],
               d["answer"] and db.j({**d["answer"], "checked": [], "issues": [{**i, "by": i["by"] and 0} for i in d["answer"]["issues"]]}), d["models"], d["outcome"], d["cause"], d["fix"],
               uid(d["closer"]) if d["closer"] else None, d["created_at"], d["finished_at"])
    for m in d["msgs"] if n else []:
        db.run("INSERT INTO job_msgs(job_id,user_id,round,kind,text,data,created_at) VALUES (%s,%s,%s,%s,%s,%s,%s)",
               d["id"], uid(m["who"]) if m["human"] else 0 if m["kind"] in ("check", "answer") else None, m["round"], m["kind"], m["text"], db.j(m["data"]), m["created_at"])
    return n


def _desk(d: dict, uid) -> tuple[int, bool]:
    """업무 공간은 이름이 같으면 같은 곳. 사용할 사람은 새 서버에 있는 사람만."""
    r = db.row("SELECT id FROM repos WHERE folder_key=%s AND label=%s", desks.KEY, d["label"])
    if r:
        return r["id"], False
    rid = db.row("INSERT INTO repos(name,git_url,folder_key,label,train_allowed,project_id) VALUES (%s,'',%s,%s,%s,(SELECT id FROM projects WHERE name=%s)) RETURNING id",
                 f"desk-{secrets.token_hex(5)}", desks.KEY, d["label"], d["train_allowed"], d.get("project"))["id"]
    db.run("INSERT INTO repo_members SELECT %s, id FROM users WHERE kind='human' AND name = ANY(%s)", rid, d["members"])
    return rid, True


def _repo(d: dict, uid) -> tuple[int, bool]:
    if d["folder_key"] == desks.KEY:
        return _desk(d, uid)
    owner = uid(d["owner"]) if d["folder_key"] else None
    r = db.row("SELECT id FROM repos WHERE owner_id=%s AND folder_key=%s", owner, d["folder_key"]) if owner \
        else db.row("SELECT id FROM repos WHERE name=%s AND folder_key IS NULL", d["name"])
    if r:
        return r["id"], False
    name = f"folder-{owner}-{d['folder_key'][:40]}" if owner else d["name"]
    rid = db.row("""INSERT INTO repos(name,git_url,branch,jdk,train_allowed,folder_key,label,owner_id,git_aliases)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""", name, d["git_url"], d["branch"], d["jdk"],
                 d["train_allowed"], d["folder_key"], d["label"], owner, d.get("git_aliases", []))["id"]
    if d.get("project"):
        db.run("UPDATE repos SET project_id=(SELECT id FROM projects WHERE name=%s) WHERE id=%s", d["project"], rid)
    members = {owner} if owner else {x["id"] for x in db.rows("SELECT id FROM users WHERE name = ANY(%s)", d["members"])}
    for m in members:                           # 새 서버에 없는 사용자의 권한은 만들지 않음. repo-grant 로 부여
        db.run("INSERT INTO repo_members VALUES (%s,%s) ON CONFLICT DO NOTHING", rid, m)
    return rid, True


def _module(d: dict, repo_id: int) -> int:
    m = db.row("INSERT INTO modules(repo_id,name,paths) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id", repo_id, d["name"], d["paths"])
    if m:
        db.run("INSERT INTO module_owners SELECT %s, id FROM users WHERE name = ANY(%s)", m["id"], d["owners"])
    return int(bool(m))


def _rule(d: dict, repos: dict[str, int]) -> int:
    rid = repos.get(d["repo"]) if d["repo"] else None
    mod = db.row("SELECT id FROM modules WHERE repo_id=%s AND name=%s", rid, d["module"]) if d["scope"] == "module" else None
    pro = db.row("SELECT id FROM projects WHERE name=%s", d["project"]) if d["scope"] == "project" else None
    key = (d["scope"], rid if d["scope"] == "repo" else None, mod and mod["id"], pro and pro["id"], d["text"])
    if db.row("""SELECT 1 FROM rules WHERE scope=%s AND repo_id IS NOT DISTINCT FROM %s AND module_id IS NOT DISTINCT FROM %s
                 AND project_id IS NOT DISTINCT FROM %s AND text=%s""", *key):
        return 0
    return db.run("""INSERT INTO rules(scope,repo_id,module_id,project_id,text,status,created_by,approved_by,created_at,updated_at)
                     VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", *key, d["status"], d["created_by"], d["approved_by"], d["created_at"], d["updated_at"])


def _session(d: dict, repo_id: int, user_id: int) -> int:
    parent = d["parent_id"] if d["parent_id"] and db.row("SELECT 1 FROM sessions WHERE id=%s", d["parent_id"]) else None
    n = db.run("""INSERT INTO sessions(id,user_id,repo_id,parent_id,instruction,answer,base_commit,files,status,outcome,outcome_reason,
                  grade,retained,model_version,base_model,provider,created_at,closed_at)
                  VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
               d["id"], user_id, repo_id, parent, d["instruction"], d["answer"], d["base_commit"], d["files"], d["status"], d["outcome"],
               d["outcome_reason"], d["grade"], d["retained"], d["model_version"], d["base_model"], d.get("provider", "local"),
               d["created_at"], d["closed_at"])
    for e in d["events"] if n else []:
        db.run("INSERT INTO session_events(session_id,seq,type,data,created_at) VALUES (%s,%s,%s,%s,%s)",
               d["id"], e["seq"], e["type"], db.j(e["data"]), e["created_at"])
    return n


def _paths(content: str) -> list[str]:
    """0.0.2 파일에는 대상 파일 항목이 없으므로 본문에서 추출."""
    m = re.search(r"^(?:대상|변경) 파일: (.+)$", content, re.M)
    return m[1].split(", ") if m else []


def _memory(d: dict, repo_id: int) -> int:
    # 내용이 같아도 병합되어 제외된 사례와 유지된 사례는 별개. 작업 번호 또는 작성 시각까지 같을 때만 중복
    if db.row("""SELECT 1 FROM memories WHERE session_id=%s OR repo_id=%s AND title=%s AND content=%s AND created_at=%s""",
              d["session_id"], repo_id, d["title"], d["content"], d["created_at"]):
        return 0
    task = d["task_id"] if d["task_id"] and db.row("SELECT 1 FROM tasks WHERE id=%s", d["task_id"]) else None
    return db.run("""INSERT INTO memories(repo_id,task_id,session_id,title,content,outcome,lesson,source_model,used,created_at,
                        kind,ref,paths,retired,flags,lesson_by,reviewed_by,reviewed_at,last_used,author,author_kind,tsv)
                     VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,coalesce(%s, (SELECT u.name FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.id=%s)),%s,
                             to_tsvector('simple',%s)) ON CONFLICT DO NOTHING""",
                  repo_id, task, d["session_id"], d["title"], d["content"], d["outcome"], d["lesson"], d["source_model"], d["used"],
                  d["created_at"], d.get("case_kind", "work"), d.get("ref"), d["paths"] if "paths" in d else _paths(d["content"]), d.get("retired", False),
                  d.get("flags", []), d.get("lesson_by"), d.get("reviewed_by"), d.get("reviewed_at"), d.get("last_used"),
                  d.get("author"), d["session_id"], d.get("author_kind", "ai" if d["task_id"] and not d["session_id"] else "human"), " ".join(index.tokens(f"{d['title']} {d['content']} {d['lesson'] or ''}")))


def _skill(d: dict, repos: dict[str, int]) -> int:
    r = db.row("""INSERT INTO skills(name,kind,content,status,source_tasks,used,passed,approved_by,created_at,embedding)
                  VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::vector) ON CONFLICT (name) DO NOTHING RETURNING id""",
               d["name"], d["task_kind"], d["content"], d["status"], d["source_tasks"], d["used"], d["passed"], d["approved_by"],
               d["created_at"], db.vec(llm.embed([d["content"]])[0]))
    for name in d["repos"] if r else []:
        db.run("INSERT INTO skill_repos VALUES (%s,%s) ON CONFLICT DO NOTHING", r["id"], repos[name])
    return int(bool(r))


def link(folder_id: int, repo_name: str) -> int:
    """개인 폴더에 쌓인 기록·노하우를 등록 저장소로 이동. 이후 저장소 권한 보유자 전체에 공유."""
    src = db.row("SELECT id FROM repos WHERE id=%s AND folder_key IS NOT NULL AND folder_key<>%s", folder_id, desks.KEY)
    dst = db.row("SELECT id FROM repos WHERE name=%s AND folder_key IS NULL", repo_name)
    if not src or not dst:
        raise ValueError("폴더 번호 또는 저장소 이름 확인 필요")
    with db.pool().connection() as c:           # 한 묶음으로 처리. 중간 실패 시 전체 취소
        n = c.execute("UPDATE sessions SET repo_id=%s WHERE repo_id=%s", (dst["id"], src["id"])).rowcount
        c.execute("UPDATE memories SET repo_id=%s WHERE repo_id=%s", (dst["id"], src["id"]))
        c.execute("UPDATE rules SET repo_id=%s WHERE repo_id=%s", (dst["id"], src["id"]))
        c.execute("DELETE FROM repos WHERE id=%s", (src["id"],))
    return n


def handover(name: str, base: str, out: str | None, evals: str, provider: str = "local", params: dict | None = None) -> str:
    """새 모델 등록. 노하우·규칙·스킬은 이동 없이 바로 적용. out 지정 시 LoRA 학습 데이터도 생성(선택)."""
    gate.register(name, base, None, None, provider, params, provider != "local")
    m = {r["outcome"]: r["n"] for r in db.rows("SELECT outcome, count(*) AS n FROM memories WHERE NOT retired GROUP BY 1")}
    r = db.row("SELECT count(*) AS n FROM rules WHERE status='active'")["n"]
    s = db.row("SELECT count(*) AS n FROM skills WHERE status='active'")["n"]
    text = (f"새 버전 등록: {name} (제공자 {provider}, 모델 {base})\n"
            f"바로 이어받는 노하우: 승인 규칙 {r}개, 성공 {m.get('success', 0)}건, 실패 {m.get('failure', 0)}건, 스킬 {s}개\n")
    if out:
        d = dataset.export(out, evals)
        text += f"LoRA 학습 데이터(선택): {out} (정답 {d['sft']}건, 비교 {d['dpo']}건)\n"
    return text + ("다음 순서: 모델 서버 교체 → eval 로 기존 버전과 비교 → deploy" if provider == "local"
                   else "다음 순서: project-set 으로 허용 프로젝트 지정 → eval 로 기존 버전과 비교 → 필요 시 deploy")
