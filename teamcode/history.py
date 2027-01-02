"""기존 자산 가져오기: Git 커밋 이력, 결함·장애 대장. 도입 첫날부터 참고할 노하우 확보."""
import csv
import re

from . import db, gitops, index, llm
from .mask import mask

FIX = r"(?i)\b(fix|bug|hotfix|defect|resolve[sd]?)\b|결함|오류|버그|장애|수정|조치"
REVERT = re.compile(r"This reverts commit ([0-9a-f]{7,40})")


def _save(repo_id: int, kind: str, ref: str, title: str, content: str, outcome: str, paths: list[str], lesson: str | None, when, embed: bool = True) -> int:
    """embed=False: 의미 검색용 벡터는 주기 작업(index.fill_embeddings)에서 계산. 화면에서 많은 줄을 등록할 때 기다리지 않도록."""
    title, content = mask(title)[:200], mask(content).replace("\0", "")
    lesson = mask(lesson) if lesson else None
    return db.run("""INSERT INTO memories(repo_id,kind,ref,title,content,outcome,paths,lesson,source_model,created_at,tsv,embedding)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,NULL,coalesce(%s::timestamptz, now()),to_tsvector('simple',%s),%s::vector) ON CONFLICT DO NOTHING""",
                  repo_id, kind, ref, title, content, outcome, paths, lesson, when,
                  " ".join(index.tokens(f"{title} {content} {lesson or ''}")), db.vec(llm.embed([f"{title}\n{content}"])[0]) if embed else None)


def git_history(repo: dict, since: str, limit: int, pattern: str = FIX) -> dict:
    """결함 수정 커밋은 성공 사례, 되돌린 커밋은 실패 사례로 저장. 사람이 한 과거 작업도 노하우로 사용."""
    gitops.fetch(repo)
    n, rx = {"success": 0, "failure": 0}, re.compile(pattern)
    out = gitops.git(repo, "log", repo["branch"], "--no-merges", f"--since={since}", "--format=%H%x00%cI%x00%B%x01")
    commits = [r.strip().split("\0", 2) for r in out.split("\x01") if r.strip()]
    undone = {m[1]: body for _, _, body in commits if (m := REVERT.search(body))}
    for sha, when, body in commits:
        reason = next((b for k, b in undone.items() if sha.startswith(k)), None)
        if n["success"] + n["failure"] >= limit:
            break
        if REVERT.search(body) or "AI-Task: " in body or not (reason or rx.search(body)):
            continue                            # AI 작업분은 작업 기록에서 이미 저장
        paths = [p for p in gitops.git(repo, "show", "--format=", "--name-only", "-z", sha).split("\0") if p]
        if not 0 < len(paths) <= 30:            # 대량 변경은 교훈으로 쓰기 어려움
            continue
        diff = gitops.git(repo, "show", "--format=", "--no-ext-diff", "--no-textconv", sha)
        head = "" if not reason else f"결과: 실패 (반영 후 되돌림)\n되돌린 커밋 설명: {reason[:600]}\n"
        ok = "failure" if reason else "success"
        n[ok] += _save(repo["id"], "history", sha, body.splitlines()[0], f"{head}커밋 설명: {body[:1500]}\n변경 파일: {', '.join(paths)}\n{diff[:3000]}",
                       ok, paths, None, when)
    return n


COLUMNS = {"번호": "ref", "제목": "title", "증상": "symptom", "원인": "cause", "조치": "action", "파일": "files", "일자": "when"}
HEADERS = {"번호": ("number", "番号"), "제목": ("title", "タイトル"), "증상": ("symptom", "症状"), "원인": ("cause", "原因"), "조치": ("action", "対処"),
           "파일": ("files", "ファイル"), "일자": ("date", "日付")}            # 영어·일본어 열 이름


def incidents(repo: dict, file: str) -> int:
    """결함·장애 대장 CSV 등록. 첫 줄: 번호,제목,증상,원인,조치,파일,일자 (번호·제목·조치 필수, 파일은 ; 구분). 영어·일본어 열 이름도 가능(HEADERS)."""
    return ledger(repo["id"], open(file, "rb").read())


def ledger(repo_id: int, raw: bytes, limit: int | None = None) -> int:
    """대장의 내용 등록. limit: 화면에서 등록할 때의 최대 건수. 넘으면 아무것도 저장하지 않음."""
    korean = {name: ko for ko, names in HEADERS.items() for name in (ko, *names)}
    for code in ("utf-8-sig", "cp949", "cp932"):          # 뒤의 2개는 한국어·일본어 Excel 의 기본 저장 형식
        text = raw.decode(code, errors="replace")
        reader = csv.DictReader(text.splitlines(keepends=True))
        reader.fieldnames = [korean.get(x.strip().lower(), x) for x in reader.fieldnames or []]
        if "번호" in reader.fieldnames and "\ufffd" not in text:
            break
    if missing := {"번호", "제목", "조치"} - set(reader.fieldnames or []):
        raise ValueError(f"CSV 열 없음: {', '.join(sorted(missing))}")
    rows, n = list(reader), 0
    if limit and len(rows) > limit:
        raise ValueError(f"한 번에 {limit}건까지 등록 가능. 나눠서 등록")
    for row in rows:
        r = {v: (row.get(k) or "").strip() for k, v in COLUMNS.items()}
        if not r["ref"] or not r["title"] or not r["action"]:
            continue
        paths = [p.strip() for p in re.split(r"[;\n]", r["files"]) if p.strip()]
        lesson = f"상황: {r['symptom'] or r['title']}\n시도: {r['action']}\n결과: 원인 {r['cause'] or '미확인'}\n교훈: {r['action']}"
        n += _save(repo_id, "incident", r["ref"], r["title"], f"결함·장애 번호: {r['ref']}\n증상: {r['symptom']}\n원인: {r['cause']}\n조치: {r['action']}"
                   + (f"\n변경 파일: {', '.join(paths)}" if paths else ""), "success", paths, lesson[:1200], r["when"] or None, limit is None)
    return n
