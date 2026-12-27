"""서버 관리 명령. 실행: teamcode-admin <명령>"""
import argparse
import hashlib
import json
import logging
import os
import re
import secrets
import sys
from pathlib import Path

from . import db, gitauth, i18n, members
from .i18n import say, tr


def init_db(a):
    folder = Path(a.dir)
    files = sorted(folder.glob("[0-9]*.sql"))
    if not files:
        raise SystemExit(f"SQL 없음: {folder}")
    with db.pool().connection() as c:
        have = c.execute("SELECT to_regclass('schema_version') AS t").fetchone()["t"]
        done = {r["version"] for r in c.execute("SELECT version FROM schema_version").fetchall()} if have else set()
        for f in files:
            v = f.name.split("_")[0]
            if v not in done:
                c.execute(f.read_text(encoding="utf-8"))
                c.execute("INSERT INTO schema_version(version) VALUES (%s) ON CONFLICT DO NOTHING", (v,))
                say("적용:", f.name)
    say("DB 준비 완료")


def user_add(a):
    key = "ak-" + secrets.token_urlsafe(32)
    db.run("INSERT INTO users(name, role, key_hash) VALUES (%s,%s,%s)", a.name, a.role, hashlib.sha256(key.encode()).hexdigest())
    db.audit("admin-cli", "user.add", a.name, role=a.role)
    say(f"API 키 (재조회 불가, 즉시 보관): {key}")


def user_off(a):
    """책임자를 중지하면 맡은 AI 팀원도 함께 중지."""
    n = db.run("UPDATE users SET active=false WHERE name=%s AND kind='human'", a.name)
    db.audit("admin-cli", "user.off", a.name)
    own = db.rows("SELECT id, name FROM users WHERE active AND kind='ai' AND (name=%s OR sponsor_id=(SELECT id FROM users WHERE name=%s))", a.name, a.name)
    for u in own:
        members.change("admin-cli", u["id"], "off")
    say("변경:", n + len(own), *(f"(AI 팀원 {u['name']} 중지)" for u in own))


def user_del(a):
    u = db.row("SELECT id FROM users WHERE name=%s AND kind='human' AND deleted_at IS NULL", a.name)
    if not u:
        raise LookupError(f"사용자 없음: {a.name}")
    r = members.change_person("admin-cli", u["id"], "delete", sponsor=a.sponsor, with_ai=a.with_ai)
    say(f"삭제: {a.name}. 남은 기록의 표시 이름: {r['kept']}")
    if r["ai"]:
        say(f"함께 삭제한 AI 팀원: {', '.join(r['ai'])}")
    if r["moved"]:
        say(f"책임자를 {a.sponsor} 로 바꾼 AI 팀원: {', '.join(r['moved'])}")


def ai_add(a):
    r = members.add("admin-cli", a.name, a.runner, a.sponsor, a.model, a.provider, a.about, a.repos)
    say(f"AI 팀원 등록: {r['name']}" + (f"\nAPI 키 (재조회 불가, 즉시 보관): {r['key']}" if r["key"] else " (서버 실행, 접속 키 없음)"))


def ai_set(a):
    u = db.row("SELECT id FROM users WHERE name=%s AND kind='ai' AND deleted_at IS NULL", a.name)
    if not u:
        raise LookupError(f"AI 팀원 없음: {a.name}")
    r = members.change("admin-cli", u["id"], a.action, a.model, a.about, a.repos)
    say(f"변경: {r['name']} {a.action}" + (f"\nAPI 키 (재조회 불가, 즉시 보관): {r['key']}" if r.get("key") else ""))


def ai_list(_a):
    for m in members.listing([], True):
        if m["kind"] == "ai":
            t = m["tasks"]
            say(f"{m['name']}  {'사용' if m['active'] else '중지'}  {m['runner_name']}  모델 {m['model'] or '서버 기본'}  {'외부 전송 ' + m['provider'] if m['external'] else '사내'}  "
                  f"책임자 {m['sponsor']}  저장소 {', '.join(m['repos']) or '없음'}\n    대기 {t['waiting']}, 진행 {t['working']}, 검토 {t['review']}, 승인 {t['approved']}, 실패·반려 {t['failed']}, 만든 노하우 {m['made']}")


def ai_off_all(_a):
    """이전 판으로 되돌리기 전 실행. 0.0.5 이하는 AI 팀원 제한을 알지 못하므로 사람 계정과 같은 권한이 됨."""
    own = db.rows("SELECT id FROM users WHERE active AND kind='ai'")
    for u in own:
        members.change("admin-cli", u["id"], "off")
    # 이전 판의 작업자는 담당을 구분하지 않으므로 남은 작업도 정리
    n = db.run("UPDATE tasks SET status='failed', learn=false, lease_until=NULL, error='이전 판으로 되돌리면서 정리', finished_at=now() WHERE assignee_id IS NOT NULL AND status IN ('queued','running','verifying')")
    say(f"AI 팀원 {len(own)}명 중지, 작업 {n}건 정리")


def repo_add(a):
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._-]{0,99}", a.name):      # 폴더 이름으로 사용
        raise SystemExit("저장소 이름: 영문·숫자·._- 만 사용, 100자 이내")
    if a.url.startswith("-") or re.match(r"[A-Za-z0-9+.-]+::", a.url):     # Git 옵션, 명령을 실행하는 주소 형식(ext:: 등) 차단
        raise SystemExit("Git 주소 형식 오류")
    # 이미 있는 이름이면 주소·기준 브랜치만 교체. 노하우는 유지, 이전 주소는 별칭으로 보존
    r = db.row("SELECT git_account_id FROM repos WHERE name=%s", a.name)
    if r and r["git_account_id"]:               # 다른 서버로 옮기면 화면에서 등록한 접속 정보는 사용하지 않음
        try:
            same = gitauth.parse(a.url).origin == gitauth.get(r["git_account_id"])["origin"]
        except ValueError:
            same = False
        if not same:
            db.run("UPDATE repos SET git_account_id=NULL WHERE name=%s", a.name)
    db.run("""INSERT INTO repos(name,git_url,branch,jdk,train_allowed) VALUES (%s,%s,%s,%s,%s) ON CONFLICT (name) DO UPDATE SET
                git_aliases = CASE WHEN repos.git_url = EXCLUDED.git_url THEN repos.git_aliases ELSE array_append(repos.git_aliases, repos.git_url) END,
                git_url = EXCLUDED.git_url, branch = EXCLUDED.branch, jdk = EXCLUDED.jdk, archived = false""", a.name, a.url, a.branch, a.jdk, a.train)
    db.audit("admin-cli", "repo.add", a.name, url=a.url, train=a.train)
    grant(argparse.Namespace(repo=a.name, users=a.users))


def _repo_new(me, user, from_folder):
    from . import forge, repos
    from .cli import _choose
    folder = None
    if from_folder:
        found = forge.folders()
        if not found:
            return say(f"소스 폴더 없음: {repos.local_host()}. 이미 Git 저장소인 폴더는 '이 서버의 폴더에 있는 Git 저장소'에서 선택")
        folder = _choose(f"{repos.local_host()} 안의 폴더", [(x, repos.local_host() if x == "." else x) for x in found])
        if not folder:
            return
    hint = repos._suggest(repos.local_host() if folder == "." else folder) if folder else ""
    while True:
        name = i18n.ask(f"새 저장소의 이름 (Enter: {hint}): " if hint else "새 저장소의 이름 (영문·숫자·._-, Enter: 그만두기): ").strip() or hint
        if not name:
            return
        try:
            repos.ready_to_add(name, 21, [user])
        except ValueError as e:
            say(str(e))
            hint = ""
            continue
        jdk = i18n.ask("JDK 버전 21 또는 17. Java 가 아니면 Enter (Enter: 21): ").strip() or "21"
        try:
            r = forge.create(me, name, folder, int(jdk) if jdk.isdecimal() else 0, users=[user])
            break
        except (ValueError, RuntimeError) as e:
            say(str(e))
            hint = ""
    if r.get("skipped_count"):
        say(f"파일 {r['files']}개 등록. 제외한 항목 {r['skipped_count']}개: {', '.join(r['skipped'][:10])}")
    say(f"저장소를 만들고 등록함: {r['name']}")
    if r["clone"]:
        say(f"개발자 PC 로 내려받기: git clone {r['clone']}")


def git_link(a):
    from . import forge
    r = forge.account("admin-cli", a.user, a.login)
    base = (os.environ.get("TEAMCODE_PUBLIC_URL") or "").rstrip("/")
    if r["password"]:
        say(f"Git 계정: {r['login']}   임시 비밀번호: {r['password']}   {base}/git/ 에 로그인해 비밀번호를 바꿔야 clone, push 가능")
    else:
        say(f"Git 계정 연결: {r['user']} → {r['login']}")


def repo_menu(a):
    """화면 메뉴. 웹의 저장소 등록과 같은 기능. 비밀 값은 화면에 표시하지 않고 명령 이력에도 남기지 않음."""
    from . import repos
    from .cli import _choose, secret
    me = "admin-cli"
    kinds = [("new", "새 저장소 만들기 (내장 Git)"), ("folder", "소스만 있는 폴더 올리기 (내장 Git 에 복사, 원본은 그대로)"), ("remote", "외부 또는 사내 Git (GitHub, GitLab, Bitbucket, Gitea, 그 밖의 Git 서버)"), ("builtin", "내장 Git 서버의 저장소"), ("local", "이 서버의 폴더에 있는 Git 저장소")]
    on, root = gitauth.builtin_on(), repos.local_root()
    can = {"new": on, "folder": on and root, "remote": True, "builtin": on, "local": root}
    src = a.start or _choose("등록할 저장소의 위치", [k for k in kinds if can[k[0]]])
    if not src:
        return
    if src in ("new", "folder"):
        return _repo_new(me, a.user, src == "folder")
    acc, auth, trust = None, None, ""
    if src == "local":
        found = repos.local_list()
        if not found:
            return say(f"Git 저장소 없음: {repos.local_host()}")
        url = _choose(f"{repos.local_host()} 안의 저장소", [(x, x) for x in found])
    elif src == "builtin":
        found = [x for x in repos.builtin_list() if not x["empty"]]
        if not found:
            return say("내장 Git 에 커밋이 있는 저장소 없음. 저장소를 만들고 push 한 뒤 다시 실행")
        url = _choose("내장 Git 의 저장소", [(x["url"], x["name"]) for x in found])
    else:
        url = i18n.ask("Git 주소 (예: https://github.com/<소유자>/<저장소>.git): ").strip()
    if not url:
        return
    if src == "remote":
        at = gitauth.parse(url)
        saved = [(x["id"], f"저장된 접속 정보: {x['name']}") for x in gitauth.listing() if x["origin"] == at.origin]
        new = [("gen", "SSH 키 새로 만들기 (권장)"), ("key", "가지고 있는 SSH 개인키 사용")] if at.scheme == "ssh" else [("none", "인증 없음 (공개 저장소)"), ("password", "토큰 또는 비밀번호")]
        how = _choose("인증 방식", saved + new)
        if not how:
            return
        if isinstance(how, int):
            acc = how
        elif how == "password":
            auth = {"auth": "password", "username": i18n.ask("사용자 이름 (토큰이면 비워도 됨): "), "password": secret("토큰 또는 비밀번호")}
        elif how == "key":
            say("개인키 전체를 붙여 넣고 마지막에 빈 줄 입력:")
            lines = []
            while line := input():
                lines.append(line)
            auth = {"auth": "ssh", "private_key": "\n".join(lines), "passphrase": secret("개인키의 암호. 없으면 Enter")}
        elif how == "gen":
            saved = gitauth.save(me, gitauth.draft(at, "ssh", generate=True))
            acc = saved["id"]
            say("아래 공개키를 Git 서버에 등록한 뒤 계속 (GitHub: 저장소 → Settings → Deploy keys):")
            print(f"\n{saved['public_key']}\n")
            i18n.ask("등록했으면 Enter: ")
    while True:
        say("연결 확인 중…")
        try:
            r = repos.check(me, src, url, acc, auth, trust)
        except RuntimeError as e:
            say(str(e))
            if i18n.ask("다시 확인할까요? (y/n): ").strip().lower() != "y":
                return
            continue
        if "host_key" not in r:
            break
        say(f"SSH 서버 {r['host_key']['host']} 의 키 지문:")
        print("\n".join("  " + x for x in r["host_key"]["fingerprints"]))
        if i18n.ask("Git 서버 관리자가 안내한 지문과 같으면 y (y/n): ").strip().lower() != "y":
            return
        trust = r["host_key"]["known_hosts"]
        if auth:
            auth["known_hosts"] = trust
    if r["registered"]:
        return say(f"이미 등록된 저장소: {r['registered']}. 브랜치와 주소는 그 저장소에서 변경")
    if not r["branches"]:
        return say("아직 커밋이 없는 저장소. 첫 커밋을 push 한 뒤 등록")
    branch = i18n.ask(f"기준 브랜치 (Enter: {r['default']}): ").strip()
    name = i18n.ask(f"TeamCode 에서 쓸 이름 (Enter: {r['name']}): ").strip()
    jdk = i18n.ask("JDK 버전 21 또는 17. Java 가 아니면 Enter (Enter: 21): ").strip() or "21"
    out = repos.add(me, src, url, name or r["name"], branch, int(jdk) if jdk.isdecimal() else 0, users=[a.user], account_id=acc, auth=auth)
    say(f"등록 완료: {out['name']}. 소스 받기와 색인은 서버가 계속 진행. 진행 상태: 웹 화면 → 저장소 관리")


def grant(a):
    for u in a.users:
        n = db.run("""INSERT INTO repo_members SELECT r.id, u.id FROM repos r, users u WHERE r.name=%s AND u.name=%s
                      ON CONFLICT DO NOTHING""", a.repo, u)
        say(f"{a.repo} ← {u}:", "권한 부여" if n else "변경 없음(이름 확인)")
        db.audit("admin-cli", "repo.grant", a.repo, user=u)


def repo_train(a):
    """LoRA 학습 데이터에 이 저장소의 작업을 포함할지 지정. 기본은 제외."""
    say("변경:", db.run("UPDATE repos SET train_allowed=%s WHERE name=%s", a.state == "on", a.repo))
    db.audit("admin-cli", "repo.train", a.repo, state=a.state)


def repo_alias(a):
    """개발서버 안의 경로와 개발자 PC의 ssh 주소처럼, 같은 저장소의 다른 주소를 같은 노하우 저장 공간에 연결."""
    n = db.run("UPDATE repos SET git_aliases = (SELECT array_agg(DISTINCT x) FROM unnest(git_aliases || %s) x) WHERE name=%s AND folder_key IS NULL", a.urls, a.repo)
    say("주소 추가:", f"{a.repo} ← {', '.join(a.urls)}" if n else "저장소 없음")
    db.audit("admin-cli", "repo.alias", a.repo, urls=a.urls)


def repo_warm(a):
    """격리 실행은 네트워크가 없으므로 Maven 의존성을 미리 수집. 최초 1회와 의존성 변경 시 실행."""
    from . import repos
    code, out = repos.warm(_repo(a.repo))
    if code:
        raise SystemExit(f"{out[-3000:]}\n의존성 수집 실패. 원인 해결 후 다시 실행: repo-warm {a.repo}")
    say("의존성 수집 완료:", a.repo)


def index_cmd(a):
    from . import index
    bad = []
    for r in db.rows("SELECT * FROM repos WHERE folder_key IS NULL AND NOT archived AND (%s::text IS NULL OR name=%s)", a.repo, a.repo):
        try:
            say(f"{r['name']}: {index.index_repo(r, a.full)}조각 저장")
        except RuntimeError as e:               # 접속되지 않는 저장소가 있어도 나머지는 계속
            bad.append(r["name"])
            say(f"{r['name']}: 색인 실패. {str(e)[:300]}", file=sys.stderr)
    n = index.fill_embeddings()
    if n:
        say(f"벡터 보충 {n}건")
    if bad:
        raise SystemExit(f"색인하지 못한 저장소: {', '.join(bad)}. 주소를 확인한 뒤 teamcode.sh add-repo 로 다시 등록")


def nightly(_a):
    from . import nightly as n
    n.main()


def memory_add(a):
    from . import index
    r = db.row("SELECT id FROM repos WHERE name=%s", a.repo)
    index.add_memory(r["id"], a.title, Path(a.file).read_text(encoding="utf-8"))
    say("사례 등록 완료")


def _repo(name: str) -> dict:
    r = db.row("SELECT * FROM repos WHERE name=%s AND folder_key IS NULL", name)
    if not r:
        raise ValueError(f"저장소 없음: {name}")
    return r


def _params(a) -> dict:
    return {k: v for k, v in {"effort": a.effort, "max_context": a.context, "price_in": a.price_in, "price_out": a.price_out}.items() if v is not None}


def project_set(a):
    """프로젝트 등록·변경. 지정한 항목만 변경."""
    from . import providers
    p = db.row("INSERT INTO projects(name) VALUES (%s) ON CONFLICT (name) DO UPDATE SET name=excluded.name RETURNING id", a.name)
    for name in a.repos or []:
        db.run("UPDATE repos SET project_id=%s WHERE id=%s", p["id"], _repo(name)["id"])
    if a.allow_external is not None:
        for x in a.allow_external:
            providers.cfg(x)
        db.run("UPDATE projects SET allow_external=%s WHERE id=%s", a.allow_external, p["id"])
    db.audit("admin-cli", "project.set", a.name, repos=a.repos, allow_external=a.allow_external)
    r = db.row("SELECT p.allow_external, array(SELECT name FROM repos WHERE project_id=p.id ORDER BY name) AS repos FROM projects p WHERE id=%s", p["id"])
    say(f"{a.name} (번호 {p['id']}): 저장소 {', '.join(r['repos']) or '없음'} / 외부 전송 허용 {', '.join(r['allow_external']) or '없음'}")


def module_set(a):
    m = db.row("""INSERT INTO modules(repo_id,name,paths) VALUES (%s,%s,%s) ON CONFLICT (repo_id,name) DO UPDATE SET paths=excluded.paths RETURNING id""",
               _repo(a.repo)["id"], a.name, [p.lstrip("/") for p in a.paths])
    if a.owners is not None:
        db.run("DELETE FROM module_owners WHERE module_id=%s", m["id"])
        n = db.run("INSERT INTO module_owners SELECT %s, id FROM users WHERE kind='human' AND name = ANY(%s)", m["id"], a.owners)
        if n < len(set(a.owners)):
            say("주의: 등록되지 않은 사용자와 AI 팀원 제외")
    db.audit("admin-cli", "module.set", f"{a.repo}/{a.name}", paths=a.paths, owners=a.owners)
    say("모듈 등록:", a.repo, a.name)


def history_import(a):
    from . import history
    print(tr("등록:"), json.dumps(i18n.deep(history.git_history(_repo(a.repo), a.since, a.limit, a.pattern or history.FIX)), ensure_ascii=False))
    db.audit("admin-cli", "history.import", a.repo)


def incident_import(a):
    from . import history
    say(f"등록: {history.incidents(_repo(a.repo), a.file)}건")
    db.audit("admin-cli", "incident.import", a.repo, file=a.file)


def curate_cmd(_a):
    from . import curate
    n = curate.main(db.rows("SELECT * FROM repos ORDER BY id"))
    say(f"병합 {n['merged']}건 / 확인 필요: 충돌 {n['conflict']}, 대상 파일 없음 {n['stale']}, 참고 후 실패 많음 {n['weak']}, "
          f"장기 미사용 {n['unused']}, 규칙 후보 {n['candidate']}")


def effect_cmd(a):
    from . import curate, gate
    print(json.dumps(i18n.deep(gate.effect(*a.evals) if a.evals else curate.effect(a.days)), ensure_ascii=False, indent=1))


def guide_cmd(a):
    from . import team
    r = _repo(a.repo)
    m = db.row("SELECT id FROM modules WHERE repo_id=%s AND name=%s", r["id"], a.module) if a.module else None
    if a.module and not m:
        raise ValueError(f"모듈 없음: {a.module}")
    print(team.guide(r, m and m["id"]))


def folder_list(_a):
    for r in db.rows("""SELECT r.id, r.label, u.name, (SELECT count(*) FROM memories WHERE repo_id=r.id) AS n
                        FROM repos r JOIN users u ON u.id=r.owner_id WHERE folder_key IS NOT NULL ORDER BY r.id"""):
        say(f"{r['id']}\t{r['label']}\t{r['name']}\t노하우 {r['n']}건")


def folder_link(a):
    from . import knowledge
    say(f"이동: 작업 {knowledge.link(a.folder, a.repo)}건 → {a.repo}")
    db.audit("admin-cli", "folder.link", a.repo, folder=a.folder)


def knowledge_export(a):
    from . import knowledge
    print(tr("저장:"), json.dumps(i18n.deep(knowledge.export(a.file)), ensure_ascii=False))
    db.audit("admin-cli", "knowledge.export", a.file)


def knowledge_import(a):
    from . import knowledge
    print(tr("등록:"), json.dumps(i18n.deep(knowledge.load_file(a.file, a.user)), ensure_ascii=False))
    db.audit("admin-cli", "knowledge.import", a.file)


def handover(a):
    from . import knowledge
    say(knowledge.handover(a.name, a.base, a.out, a.evals, a.provider, _params(a)))


def reembed(a):
    from . import index
    from .config import load
    n = index.reembed(load().embed.dim)
    say(f"벡터 재계산 {n}건")
    if n:
        say("다음 순서: search-eval --compare <교체 전 결과 파일> 로 검색 품질 확인")


def search_eval(a):
    from . import searcheval
    raise SystemExit(0 if searcheval.main(a.file, a.save, a.compare) else 1)


def remask(a):
    from . import remask as r
    n = r.main(a.apply)
    print(tr("가림 완료:" if a.apply else "가릴 내용이 있는 행 수:"), json.dumps(i18n.deep(n), ensure_ascii=False))
    if a.apply:
        db.audit("admin-cli", "record.remask", "", **{k: v for k, v in n.items() if v})
    elif any(n.values()):
        say("적용: DB 백업 후 remask --apply. 원문은 되돌릴 수 없음")


def evaluate(a):
    from . import gate
    print(json.dumps(i18n.deep(gate.run_eval(a.name, a.version, a.dir, a.trials, not a.no_skills, a.workers, a.knowledge)), ensure_ascii=False, indent=1))


def compare(a):
    from . import gate
    r = gate.compare(a.old, a.new)
    for k, ok in r["checks"].items():
        say("충족  " if ok else "미충족", k)
    say("판정:", "배포 가능" if r["deploy"] else "배포 보류", f"(현장 과제 {r['과제 수']}개)")
    raise SystemExit(0 if r["deploy"] else 1)


def register(a):
    from . import gate
    gate.register(a.name, a.base, a.lora, a.dataset, a.provider, _params(a), a.offer)
    say("등록:", a.name)


def deploy(a):
    from . import gate
    gate.set_stage(a.name, a.stage, "admin-cli")
    say(f"{a.stage}: {a.name}")


def export(a):
    from . import dataset
    print(json.dumps(i18n.deep({k: v for k, v in dataset.export(a.out, a.evals).items() if k != "tasks"}), ensure_ascii=False))


def stats(_a):
    say("[최근 7일 작업]")
    for r in db.rows("""SELECT kind, count(*) AS n, count(*) FILTER (WHERE status='approved') AS ok,
        count(*) FILTER (WHERE status='failed') AS fail, round(avg(extract(epoch FROM finished_at-started_at))) AS sec
        FROM tasks WHERE created_at > now()-interval '7 days' AND source<>'eval' GROUP BY 1"""):
        say(f"  {r['kind']}: {r['n']}건, 승인 {r['ok']}, 실패 {r['fail']}, 평균 {r['sec']}초")
    say("[등급]", {r["grade"] or "미정": r["n"] for r in db.rows("SELECT grade, count(*) AS n FROM tasks GROUP BY 1")})
    say("[VS Code 작업]", {r["outcome"] or "진행 중": r["n"] for r in db.rows(
        "SELECT outcome, count(*) AS n FROM sessions WHERE created_at > now()-interval '7 days' GROUP BY 1")})
    say("[노하우]", {f"{'AI' if r['ai'] else '사람'} {'성공' if r['outcome'] == 'success' else '실패'}": r["n"] for r in db.rows(
        "SELECT author_kind='ai' AS ai, outcome, count(*) AS n FROM memories GROUP BY 1,2 ORDER BY 1,2")})
    r = db.row("""SELECT count(*) AS n, percentile_cont(0.95) WITHIN GROUP (ORDER BY first_token_ms) AS p95
                  FROM chat_logs WHERE created_at > now()-interval '7 days' AND status=200""")
    say(f"[대화] {r['n']}건, 첫 응답 95% {r['p95']}ms")
    say("[실패 사유]")
    for r in db.rows("""SELECT c->>'name' AS name, count(*) AS n FROM verifications v, jsonb_array_elements(v.checks) c
        WHERE c->>'status'='fail' AND v.created_at > now()-interval '7 days' GROUP BY 1 ORDER BY 2 DESC"""):
        say(f"  {r['name']}: {r['n']}건")


def external_show(_a):
    """실제 적용값. site.yaml 에 직접 쓴 값이 teamcode.sh external 보다 우선."""
    from . import providers
    want, now = os.environ.get("TEAMCODE_EXTERNAL") == "on", providers.enabled()
    say(f"외부 AI 전송: {'허용' if now else '꺼짐'}" + ("" if want == now else ". config/site.yaml 의 external.enabled 가 우선 적용됨. 그 줄을 지우면 teamcode.sh external 로 변경 가능"))


def local_needed(_a):
    """기본 모델 서버가 필요한지 확인. 켜기 도구가 사용: 모두 다른 AI 를 쓰면 모델 서버를 켜지 않음."""
    r = db.row("""SELECT 1 FROM model_versions v WHERE provider='local' AND (status IN ('active','canary') OR (offered OR knowhow) AND status<>'retired'
        OR EXISTS (SELECT 1 FROM users u WHERE u.kind='ai' AND u.active AND u.runner<>'mcp' AND u.model=v.name))""")
    print("yes" if r else "no")


def config_show(_a):
    """파일 원문만 표시. 환경변수로 넣는 비밀값은 표시하지 않음."""
    print(Path(os.environ.get("TEAMCODE_DEFAULTS", "config/teamcode.yaml")).read_text(encoding="utf-8"))
    if (site := os.environ.get("TEAMCODE_CONFIG")) and Path(site).is_file():
        print(tr("# ── 이 설치에서 바꾼 값: site.yaml ──") + f"\n{Path(site).read_text(encoding='utf-8')}")


def main():
    with i18n.messages(i18n.default()):                    # 서버의 기본 언어(teamcode.sh lang)
        _main()


def _main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    p = argparse.ArgumentParser(prog="teamcode-admin")
    s = p.add_subparsers(required=True, metavar="명령")

    def cmd(name, fn, help_):
        c = s.add_parser(name, help=help_)
        c.set_defaults(fn=fn)
        return c

    def model_args(c):
        c.add_argument("--provider", default="local", help="AI 연결 이름. 기본 local")
        c.add_argument("--effort", choices=["low", "medium", "high", "xhigh", "max"], help="추론 강도 (외부 모델)")
        c.add_argument("--context", type=int, help="최대 입력 토큰")
        c.add_argument("--price-in", type=float, help="입력 100만 토큰당 달러. 사용 금액 계산용")
        c.add_argument("--price-out", type=float, help="출력 100만 토큰당 달러")

    cmd("config-show", config_show, "설정 항목·기본값·이 설치에서 바꾼 값 표시")
    cmd("external-show", external_show, "외부 AI 전송 허용 여부")
    cmd("local-needed", local_needed, "기본 모델 서버 사용 여부 (켜기 도구용)")
    c = cmd("init-db", init_db, "DB 스키마 적용")
    c.add_argument("--dir", default=os.environ.get("TEAMCODE_DB_DIR", "db"))
    c = cmd("user-add", user_add, "사용자 등록, API 키 발급")
    c.add_argument("name")
    c.add_argument("--role", default="user", choices=["user", "reviewer", "admin", "auditor"])
    c = cmd("user-off", user_off, "사용자 중지. 책임지는 AI 팀원도 함께 중지")
    c.add_argument("name")
    c = cmd("user-del", user_del, "사용자 삭제(복구 불가). 작업 기록과 노하우는 유지")
    c.add_argument("name")
    g = c.add_mutually_exclusive_group()
    g.add_argument("--sponsor", help="책임지던 AI 팀원의 새 책임자(사람)")
    g.add_argument("--with-ai", action="store_true", help="책임지던 AI 팀원도 함께 삭제")
    c = cmd("ai-add", ai_add, "AI 팀원 등록")
    c.add_argument("name")
    c.add_argument("--runner", required=True, choices=list(members.RUNNER), help="server: 서버 실행, vscode: VS Code 근무, mcp: 외부 AI 프로그램")
    c.add_argument("--sponsor", required=True, help="책임자(사람)")
    c.add_argument("--repos", nargs="*", default=[], help="책임자가 권한을 가진 저장소")
    c.add_argument("--model", help="server·vscode: 등록된 모델 이름(생략 시 서버 기본), mcp: 노하우에 남길 모델 이름")
    c.add_argument("--provider", help="mcp 전용, 필수: 내용이 전달되는 서비스. 사내에서 실행하는 모델이면 local, Claude Code 는 anthropic, Codex 는 openai")
    c.add_argument("--about", default="", help="맡은 역할")
    c = cmd("ai-set", ai_set, "AI 팀원 변경: on, off, key(접속 키 재발급), edit, delete(삭제, 복구 불가)")
    c.add_argument("name")
    c.add_argument("action", choices=["on", "off", "key", "edit", "delete"])
    c.add_argument("--repos", nargs="*")
    c.add_argument("--model")
    c.add_argument("--about")
    cmd("ai-list", ai_list, "AI 팀원 목록과 현황")
    cmd("ai-off-all", ai_off_all, "AI 팀원 전체 중지. 0.0.5 이하로 되돌리기 전 자동 실행")
    c = cmd("repo-add", repo_add, "저장소 등록")
    c.add_argument("name")
    c.add_argument("url")
    c.add_argument("--branch", default="main")
    c.add_argument("--jdk", type=int, default=21)
    c.add_argument("--train", action="store_true", help="학습 허용")
    c.add_argument("--users", nargs="*", default=[])
    c = cmd("repo-menu", repo_menu, "저장소 등록 메뉴: 주소, 인증, 브랜치를 차례로 입력")
    c.add_argument("--user", required=True, help="접근 권한을 받을 사용자")
    c.add_argument("--start", choices=["new", "folder", "remote", "builtin", "local"], help="위치 질문 생략")
    c = cmd("git-link", git_link, "사람 팀원의 내장 Git 계정 만들기 또는 연결")
    c.add_argument("user")
    c.add_argument("login")
    c = cmd("repo-grant", grant, "저장소 접근권한 부여")
    c.add_argument("repo")
    c.add_argument("users", nargs="+")
    c = cmd("repo-alias", repo_alias, "같은 저장소의 다른 Git 주소 추가")
    c.add_argument("repo")
    c.add_argument("urls", nargs="+")
    c = cmd("repo-train", repo_train, "LoRA 학습 데이터 포함 여부 지정")
    c.add_argument("repo")
    c.add_argument("state", choices=["on", "off"])
    c = cmd("repo-warm", repo_warm, "Maven 의존성 사전 수집 (내부 Nexus 또는 인터넷)")
    c.add_argument("repo")
    c = cmd("index", index_cmd, "저장소 색인")
    c.add_argument("--repo")
    c.add_argument("--full", action="store_true")
    cmd("nightly", nightly, "야간 작업 즉시 실행")
    c = cmd("memory-add", memory_add, "과거 장애 조치 문서 등록")
    c.add_argument("repo")
    c.add_argument("title")
    c.add_argument("file")
    c = cmd("project-set", project_set, "프로젝트 등록: 소속 저장소, 외부 AI 허용")
    c.add_argument("name")
    c.add_argument("--repos", nargs="*")
    c.add_argument("--allow-external", nargs="*", metavar="제공자", help="코드 전송을 허용할 외부 AI. 값 없이 쓰면 전부 금지")
    c = cmd("module-set", module_set, "모듈 등록: 폴더와 담당자")
    c.add_argument("repo")
    c.add_argument("name")
    c.add_argument("--paths", nargs="+", required=True, help="저장소 기준 폴더. 예: src/main/java/com/corp/pay/")
    c.add_argument("--owners", nargs="*")
    c = cmd("history-import", history_import, "기존 Git 이력의 결함 수정·되돌림을 노하우로 등록")
    c.add_argument("repo")
    c.add_argument("--since", default="2 years ago")
    c.add_argument("--limit", type=int, default=500)
    c.add_argument("--pattern", help="대상 커밋을 고르는 정규식")
    c = cmd("incident-import", incident_import, "결함·장애 대장 CSV 등록")
    c.add_argument("repo")
    c.add_argument("file")
    cmd("curate", curate_cmd, "노하우 정리 즉시 실행: 중복 병합, 충돌·낡은 사례 표시")
    c = cmd("effect", effect_cmd, "노하우 효과: 실제 작업 또는 두 평가 비교")
    c.add_argument("--evals", nargs=2, metavar=("미제공", "제공"))
    c.add_argument("--days", type=int, default=90)
    c = cmd("guide", guide_cmd, "신규 인력 안내서 출력 (마크다운)")
    c.add_argument("repo")
    c.add_argument("--module")
    cmd("folder-list", folder_list, "미등록 폴더의 노하우 저장 공간 목록")
    c = cmd("folder-link", folder_link, "미등록 폴더의 노하우를 등록 저장소로 이동")
    c.add_argument("folder", type=int, help="folder-list 의 번호")
    c.add_argument("repo")
    c = cmd("knowledge-export", knowledge_export, "노하우 전체를 파일로 저장 (모델·서버 교체, 백업)")
    c.add_argument("file")
    c = cmd("knowledge-import", knowledge_import, "노하우 파일 등록")
    c.add_argument("file")
    c.add_argument("--user", required=True, help="원래 사용자가 없을 때 소유자로 지정할 사용자")
    c = cmd("handover", handover, "새 모델 등록과 노하우 인계")
    c.add_argument("name", help="새 버전 이름")
    c.add_argument("--base", required=True, help="새 기반 모델 이름")
    c.add_argument("--out", help="LoRA 학습 데이터도 만들 때 저장 폴더 (선택)")
    model_args(c)
    c.add_argument("--evals", default="evals")
    cmd("reembed", reembed, "임베딩 모델 교체 후 벡터 재계산")
    c = cmd("search-eval", search_eval, "노하우 검색 품질 시험. 임베딩 모델 교체 전후 비교")
    c.add_argument("--file", default="evals/search.yaml", help="시험 묶음. 기본: 함께 배포한 가상 자료")
    c.add_argument("--save", help="결과 저장 파일")
    c.add_argument("--compare", metavar="이전결과", help="--save 로 저장한 결과와 비교. 크게 나빠지면 종료 코드 1")
    c = cmd("remask", remask, "이미 저장된 기록에 현재 가림 규칙 적용. 옵션 없이 실행하면 건수만 확인")
    c.add_argument("--apply", action="store_true")
    c = cmd("eval", evaluate, "평가 과제 실행")
    c.add_argument("name", help="평가 이름 (예: base-1227)")
    c.add_argument("--version", default="base")
    c.add_argument("--dir", default="evals")
    c.add_argument("--trials", type=int, default=3)
    c.add_argument("--workers", type=int, default=1)
    c.add_argument("--no-skills", action="store_true")
    c.add_argument("--knowledge", action="store_true", help="노하우와 승인 규칙 제공. 미제공 평가와 비교용")
    c = cmd("compare", compare, "두 평가 비교, 배포 판정")
    c.add_argument("old")
    c.add_argument("new")
    c = cmd("export-dataset", export, "학습 데이터 생성")
    c.add_argument("out")
    c.add_argument("--evals", default="evals")
    c = cmd("version-add", register, "모델 버전 등록")
    c.add_argument("name")
    c.add_argument("--base", required=True)
    c.add_argument("--lora", help="llama-server 에 적재한 GGUF 경로")
    c.add_argument("--dataset", help="manifest.json 의 hash")
    c.add_argument("--offer", action="store_true", help="사용자가 VS Code 에서 직접 선택 가능")
    model_args(c)
    c = cmd("deploy", deploy, "시범·전체 배포, 복구")
    c.add_argument("name")
    c.add_argument("--stage", required=True, choices=["canary", "active"])
    cmd("stats", stats, "주간 현황")
    i18n.localize(p)
    a = p.parse_args()
    try:
        a.fn(a)
    except (ValueError, LookupError) as e:
        raise SystemExit(f"오류: {e}") from e


if __name__ == "__main__":
    main()
