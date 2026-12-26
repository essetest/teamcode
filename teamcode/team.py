"""팀 단위 대형 프로젝트: 모듈·담당자, 단계별 규칙, 변경 영향, 신규 인력 안내서.

공유 단계: 개인(폴더) → 팀(모듈·저장소) → 프로젝트 → 조직 공통. 넓은 범위일수록 승인 권한이 높음.
"""
import re

from . import db, index
from .config import load
from .i18n import tr
from .mask import mask

LESSON_LINE = r"(?:교훈|Lesson|教訓)[ \t]*[:：][ \t]*"        # 모델이 항목 이름까지 번역한 경우도 허용
SCOPE = {"module": "팀", "repo": "저장소", "project": "프로젝트", "org": "조직 공통"}


# ── 모듈·담당자 ────────────────────────────────────────
def modules(repo_ids: list[int]) -> list[dict]:
    return db.rows("""SELECT m.id, m.repo_id, m.name, m.paths, r.name AS repo, r.project_id,
        array(SELECT u.name FROM module_owners o JOIN users u ON u.id=o.user_id WHERE o.module_id=m.id AND u.active ORDER BY u.name) AS owners
        FROM modules m JOIN repos r ON r.id=m.repo_id WHERE m.repo_id = ANY(%s) ORDER BY r.name, m.name""", repo_ids)


def module_of(mods: list[dict], repo_id: int, path: str) -> dict | None:
    """가장 구체적인(긴) 경로의 모듈 선택."""
    hits = [(len(p), m) for m in mods if m["repo_id"] == repo_id for p in m["paths"] if path.startswith(p)]
    return max(hits, key=lambda x: x[0])[1] if hits else None


# ── 규칙 ───────────────────────────────────────────────
_RULES = """SELECT x.*, r.name AS repo, coalesce(m.name, '') AS module, m.repo_id AS module_repo, p.name AS project,
    coalesce(r.label, r.name) AS label FROM rules x LEFT JOIN modules m ON m.id=x.module_id
    LEFT JOIN repos r ON r.id=coalesce(x.repo_id, m.repo_id) LEFT JOIN projects p ON p.id=x.project_id"""
# 사용자가 볼 수 있는 규칙: 조직 공통 + 접근 가능한 저장소·모듈 + 그 저장소들의 프로젝트
_VISIBLE = """(x.scope='org' OR x.repo_id = ANY(%(ids)s) OR m.repo_id = ANY(%(ids)s)
    OR x.project_id IN (SELECT project_id FROM repos WHERE id = ANY(%(ids)s)))"""


def rules(repo_ids: list[int]) -> list[dict]:
    return db.named(f"{_RULES} WHERE {_VISIBLE} ORDER BY x.status='draft' DESC, x.status, x.id DESC", ids=repo_ids)


def can_approve(u: dict, r: dict) -> bool:
    """팀 규칙: 모듈 담당자. 저장소·프로젝트 규칙: 검토자. 조직 공통: 관리자. 개인 폴더: 본인. AI 팀원은 제안만 가능."""
    if u.get("kind") == "ai":
        return False
    if u["role"] == "admin":
        return True
    if r["scope"] == "org":
        return False
    if r["scope"] == "repo" and db.row("SELECT 1 FROM repos WHERE id=%s AND owner_id=%s", r["repo_id"], u["id"]):
        return True
    if r["scope"] == "module" and db.row("SELECT 1 FROM module_owners WHERE module_id=%s AND user_id=%s", r["module_id"], u["id"]):
        return True
    return u["role"] == "reviewer"


def propose(u: dict, repo_ids: list[int], scope: str, target: int | None, text: str, memory_id: int | None) -> dict:
    """규칙 제안. 승인 권한 보유자의 제안은 바로 적용."""
    ref = {"repo": None, "module": None, "project": None}
    if scope != "org":
        found = {"repo": "SELECT id AS r FROM repos WHERE id=%s", "module": "SELECT repo_id AS r FROM modules WHERE id=%s",
                 "project": "SELECT id AS r FROM repos WHERE project_id=%s"}[scope]
        if not {x["r"] for x in db.rows(found, target)} & set(repo_ids):
            raise LookupError("규칙 적용 대상 없음 또는 접근 권한 없음")
        ref[scope] = target
    if memory_id and not db.row("SELECT 1 FROM memories WHERE id=%s AND repo_id = ANY(%s)", memory_id, repo_ids):
        raise LookupError("근거 사례 없음 또는 접근 권한 없음")
    ok = can_approve(u, {"scope": scope, "repo_id": ref["repo"], "module_id": ref["module"]})
    r = db.row("""INSERT INTO rules(scope,repo_id,module_id,project_id,text,memory_id,created_by,status,approved_by)
                  VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id, status""", scope, ref["repo"], ref["module"], ref["project"],
               mask(text.strip()), memory_id, u["name"], "active" if ok else "draft", u["name"] if ok else None)
    db.audit(u["name"], "rule.propose", str(r["id"]), scope=scope, status=r["status"])
    return r


def decide(u: dict, repo_ids: list[int], rule_id: int, action: str, text: str | None) -> dict:
    r = next((x for x in rules(repo_ids) if x["id"] == rule_id), None)
    if not r:
        raise LookupError("규칙 없음 또는 접근 권한 없음")
    if not can_approve(u, r):
        raise PermissionError(f"{SCOPE[r['scope']]} 규칙의 승인 권한 없음")
    db.run("UPDATE rules SET status=%s, text=coalesce(%s, text), approved_by=%s, updated_at=now() WHERE id=%s",
           "active" if action == "approve" else "retired", mask(text.strip()) if text and text.strip() else None, u["name"], rule_id)
    db.audit(u["name"], f"rule.{action}", str(rule_id), text=text or r["text"])
    return {"id": rule_id, "status": "active" if action == "approve" else "retired"}


def applicable(repo_id: int, query: str, files: list[str] = ()) -> tuple[list[dict], int]:
    """작업 1건에 제공할 규칙과 분량 초과로 빠진 개수. 현재 파일의 모듈 → 지시와 관련 → 나머지 순."""
    mods = modules([repo_id])
    here = {m["id"] for f in files if f and (m := module_of(mods, repo_id, f))}
    words = set(index.tokens(query))
    found = []
    for r in db.named(f"{_RULES} WHERE x.status='active' AND {_VISIBLE}", ids=[repo_id]):
        near = 2 * (r["module_id"] in here) + len(words & set(index.tokens(f"{r['module']} {r['text']}"))) / max(1, len(words))
        found.append((-near, r["id"], r))
    found.sort(key=lambda x: x[:2])
    left, out = (load().get("knowledge") or {}).get("rule_chars", 4000), []
    for _, _, r in found:
        if len(r["text"]) + 20 > left:
            break
        left -= len(r["text"]) + 20
        out.append(r)
    return out, len(found) - len(out)


def module_rules(repo_id: int, path: str, exclude: list[int] = ()) -> list[dict]:
    """파일이 속한 모듈의 승인 규칙 중 이 작업에 아직 전달하지 않은 것."""
    m = module_of(modules([repo_id]), repo_id, path)
    return [r for r in db.named(f"{_RULES} WHERE x.status='active' AND x.module_id=%(m)s ORDER BY x.id", m=m["id"]) if r["id"] not in exclude][:10] if m else []


def rules_text(items: list[dict]) -> str:
    if not items:
        return ""
    name = lambda r: f"팀 {r['module']}" if r["scope"] == "module" else SCOPE[r["scope"]]        # noqa: E731
    return "[승인 규칙 - 항상 준수]\n" + "\n".join(f"- ({name(r)}) {r['text']}" for r in items)


# ── 변경 영향 ──────────────────────────────────────────
def declared(repo_id: int, symbols: list[str]) -> list[str]:
    """메서드가 선언된 파일. '클래스.메서드'는 그 클래스만, 이름만 있으면 같은 이름 전체. 너무 흔한 이름(10개 초과)은 제외."""
    out = {}
    for s in symbols:
        name = re.sub(r"\(.*", "", s).replace("#", ".").strip(". ")
        if not name:
            continue
        hits = db.rows("""SELECT DISTINCT path FROM chunks WHERE repo_id=%s AND kind='method' AND (symbol=%s OR right(symbol, %s)=%s) ORDER BY path LIMIT 11""",
                       repo_id, name, len(name) + 1, "." + name)
        if len(hits) <= 10:
            out.update(dict.fromkeys(h["path"] for h in hits))
    return list(out)


def impact(repo: dict, repo_ids: list[int], diff: str = "", symbols: list[str] = ()) -> dict:
    """바뀐 메서드를 호출하는 다른 위치를 모듈별로 정리. 범위: 접근 가능한 같은 프로젝트의 저장소.
    한계: Java, 이름 기준. 같은 이름의 다른 메서드가 섞일 수 있고 리플렉션·설정·DB 를 통한 연결은 찾지 못함."""
    from . import sessions                      # sessions 가 team 을 사용하므로 실행 시점에 연결
    same = [r["id"] for r in db.rows("""SELECT id FROM repos WHERE id = ANY(%s) AND (id=%s OR project_id=%s)""",
                                     repo_ids, repo["id"], repo["project_id"])]
    mods, files, names = modules(same), changed_lines(diff), dict.fromkeys(s.split(".")[-1] for s in symbols if s)
    for path, spans in files.items():
        for c in db.rows("SELECT symbol, line_start, line_end FROM chunks WHERE repo_id=%s AND path=%s AND kind='method'", repo["id"], path):
            if any(a <= c["line_end"] and b >= c["line_start"] for a, b in spans):
                names[c["symbol"].split(".")[-1]] = None
    found, seen = {}, set()
    repos = {r["id"]: r["name"] for r in db.rows("SELECT id, name FROM repos WHERE id = ANY(%s)", same)}
    for n in list(names)[:30]:
        for c in index.callers(n, same):
            key = (c["repo_id"], c["path"], c["symbol"])
            if key in seen or (c["repo_id"] == repo["id"] and c["path"] in files):
                continue
            seen.add(key)
            m = module_of(mods, c["repo_id"], c["path"])
            g = found.setdefault((c["repo_id"], m and m["id"]), {"repo": repos[c["repo_id"]], "module": m and m["name"],
                                                               "owners": m["owners"] if m else [], "callers": []})
            g["callers"].append({"path": c["path"], "line": c["line_start"], "symbol": c["symbol"], "calls": n})
    # AI 는 변경 전에 메서드 이름만 전달하므로 선언된 파일까지 찾아서 과거 실패를 조회
    own = list(dict.fromkeys([*files, *declared(repo["id"], symbols)])) if repo["id"] in same else []
    past = sessions.past_failures(repo["id"], own, " ".join(names) + "\n" + diff[:20_000], limit=5)
    return {"symbols": list(names), "files": own, "groups": sorted(found.values(), key=lambda g: -len(g["callers"])),
            "past": [{k: m[k] for k in ("id", "title", "lesson", "kind", "ref")} for m in past]}


def changed_lines(diff: str) -> dict[str, list[tuple[int, int]]]:
    """변경 전 기준 줄 범위. 추가만 있는 구간은 바로 앞 줄로 계산. 새 파일 제외."""
    out, path, old = {}, None, 0
    left = [0, 0]                               # 현재 구간에서 남은 이전·이후 줄 수
    for line in diff.splitlines():
        if any(left):
            t = line[:1]
            if t == "-":
                out[path].append((old, old))
                old, left[0] = old + 1, left[0] - 1
            elif t == "+":
                out[path].append((max(1, old - 1), max(1, old - 1)))
                left[1] -= 1
            elif t != "\\":
                old, left = old + 1, [left[0] - 1, left[1] - 1]
        elif line.startswith("--- "):
            name = line[4:].split("\t")[0]
            path = None if name == "/dev/null" else name.removeprefix("a/")
            if path:
                out[path] = []
        elif path and (m := re.match(r"@@ -(\d+)(?:,(\d+))? \+\d+(?:,(\d+))? @@", line)):
            old, left = int(m[1]), [int(m[2] or 1), int(m[3] or 1)]
    return {p: sorted(set(v)) for p, v in out.items() if v}


# ── 현황·신규 인력 안내서 ──────────────────────────────
def overview(repo_ids: list[int]) -> list[dict]:
    """모듈별 담당자, 규칙·사례 수, 반복 실패. 어디에도 속하지 않는 파일의 사례는 '모듈 미지정'으로 집계."""
    mods, out = modules(repo_ids), {}
    repos = db.rows("""SELECT r.id, r.name, p.name AS project FROM repos r LEFT JOIN projects p ON p.id=r.project_id
                       WHERE r.id = ANY(%s) AND r.folder_key IS NULL ORDER BY p.name, r.name""", repo_ids)
    for r in repos:
        for m in [m for m in mods if m["repo_id"] == r["id"]] + [None]:
            out[r["id"], m and m["id"]] = {"project": r["project"], "repo": r["name"], "repo_id": r["id"], "module": m and m["name"],
                                           "module_id": m and m["id"], "owners": m["owners"] if m else [], "success": 0, "failure": 0, "rules": 0}
    for x in db.rows("SELECT repo_id, outcome, paths FROM memories WHERE repo_id = ANY(%s) AND NOT retired", [r["id"] for r in repos]):
        for key in {(m := module_of(mods, x["repo_id"], p)) and m["id"] for p in x["paths"]} or {None}:
            out[x["repo_id"], key][x["outcome"]] += 1
    for x in db.rows("SELECT module_id, count(*) AS n FROM rules WHERE status='active' AND scope='module' GROUP BY 1"):
        for v in out.values():
            if v["module_id"] == x["module_id"]:
                v["rules"] = x["n"]
    return [v for v in out.values() if v["module"] or v["success"] or v["failure"] or not any(m["repo_id"] == v["repo_id"] for m in mods)]


def guide(repo: dict, module_id: int | None) -> str:
    """신규 인력 안내서(마크다운). 모델 없이 저장된 사실만으로 작성."""
    mods = modules([repo["id"]])
    mod = next((m for m in mods if m["id"] == module_id), None)
    if module_id and not mod:
        raise LookupError("모듈 없음")
    out = [tr(f"# {repo['name']}{' / ' + mod['name'] if mod else ''} 안내서"), tr("## 담당")]
    for m in [mod] if mod else mods:
        out.append(f"- {m['name']}: {', '.join(m['owners']) or tr('담당자 미지정')} · `{'`, `'.join(m['paths'])}`")
    if not mods:
        out.append(tr("- 등록된 모듈 없음"))
    active = [r for r in rules([repo["id"]]) if r["status"] == "active" and (r["scope"] != "module" or not mod or r["module_id"] == mod["id"])]
    out += [tr("## 지켜야 할 규칙"), *(f"- ({tr(SCOPE[r['scope']])}{' ' + r['module'] if r['module'] else ''}) {r['text']}" for r in active)] if active \
        else [tr("## 지켜야 할 규칙"), tr("- 승인된 규칙 없음")]
    ms = [m for m in db.rows("""SELECT id, title, outcome, lesson, kind, ref, paths, used FROM memories WHERE repo_id=%s AND NOT retired
              ORDER BY used DESC, id DESC""", repo["id"]) if not mod or any(module_of(mods, repo["id"], p) == mod for p in m["paths"])]

    def section(title: str, items: list[dict]) -> None:
        out.append(f"## {tr(title)}")
        for m in items[:10]:
            tail = next((x[k.end():].strip() for x in (m["lesson"] or "").splitlines() if (k := re.match(LESSON_LINE, x))), "")
            out.append(f"- {m['title'].splitlines()[0][:120]}" + (f" ({m['ref'][:12]})" if m["ref"] else "") + (f" → {tail}" if tail else ""))
        if not items:
            out.append(tr("- 기록 없음"))
    section("반복하면 안 되는 실패", [m for m in ms if m["outcome"] == "failure"])
    section("과거 결함·장애와 조치", [m for m in ms if m["kind"] == "incident"])
    section("자주 참고한 성공 사례", [m for m in ms if m["outcome"] == "success" and m["kind"] != "incident"])
    hot = {}
    for m in ms:
        for p in m["paths"]:
            if not mod or module_of(mods, repo["id"], p) == mod:
                hot[p] = hot.get(p, 0) + 1
    out += [tr("## 기록이 많은 파일"), *(tr(f"- `{p}` {n}건") for p, n in sorted(hot.items(), key=lambda x: (-x[1], x[0]))[:10])]
    if not hot:
        out.append(tr("- 기록 없음"))
    return "\n".join(out) + "\n"
