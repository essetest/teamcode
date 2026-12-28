"""지식 검색: 분할 → 색인 → 키워드·의미 혼합 검색."""
import fcntl
import re
from pathlib import PurePosixPath

import tree_sitter_java
from tree_sitter import Language, Node, Parser

from . import db, gitops, llm
from .config import data_path, load
from .mask import mask

_JAVA = Parser(Language(tree_sitter_java.language()))
_TEXT = {".xml", ".properties", ".yml", ".yaml", ".sql", ".js", ".ts", ".tsx", ".jsp", ".html", ".py", ".sh", ".kt", ".gradle"}
_DOC = {".md", ".txt", ".adoc"}
_TYPES = {"class_declaration", "interface_declaration", "enum_declaration", "record_declaration"}
_WORD = re.compile(r"[A-Za-z][A-Za-z0-9]*|\d{2,}|[가-힣]+|[一-龥々]+|[ァ-ヴー]{2,}")      # 일본어: 한자와 가타카나. 히라가나는 조사와 어미가 많아 제외
_CAMEL = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")


def tokens(text: str) -> list[str]:
    """영문 식별자: 전체 + camelCase 분해. 한글·한자: 전체 + 2글자 조각(조사 영향 제거)."""
    out = []
    for w in _WORD.findall(text):
        w = w.replace("ー", "")                 # 장음 표시는 DB 검색에서 글자로 취급하지 않음
        if not w:
            continue
        out.append(w.lower())
        if re.match(r"[가-힣一-龥々]", w):
            if len(w) > 2:
                out += [w[i:i + 2] for i in range(len(w) - 1)]
        else:
            parts = [p.lower() for p in _CAMEL.findall(w)]
            if len(parts) > 1:
                out += parts
    return out


def _text(n: Node) -> str:
    return n.text.decode(errors="replace")


def java_error(source: str) -> int | None:
    """처음으로 문법이 깨진 줄 번호. 없으면 None."""
    root = _JAVA.parse(source.encode()).root_node
    if not root.has_error:
        return None
    stack = [root]
    while stack:
        n = stack.pop()
        if n.is_error or n.is_missing:
            return n.start_point[0] + 1
        stack += [c for c in reversed(n.children) if c.has_error or c.is_missing]
    return 1


def java_chunks(source: str) -> list[dict]:
    out = []

    def calls(n: Node) -> list[str]:
        found, stack = set(), [n]
        while stack:
            x = stack.pop()
            if x.type == "method_invocation":
                found.add(_text(x.child_by_field_name("name")))
            elif x.type == "object_creation_expression":
                found.add(_text(x.child_by_field_name("type")))
            stack += x.children
        return sorted(found)

    def walk(n: Node, owner: str) -> None:
        if n.type in _TYPES:
            name = f"{owner}.{_text(n.child_by_field_name('name'))}".lstrip(".")
            body, outline = n.child_by_field_name("body"), _text(n)
            for m in reversed([c for c in body.children if c.type in ("method_declaration", "constructor_declaration")]) if body else []:
                b = m.child_by_field_name("body")
                if b:       # 클래스 개요: 메서드 본문 생략
                    raw = outline.encode()
                    s, e = b.start_byte - n.start_byte, b.end_byte - n.start_byte
                    outline = (raw[:s] + b"{ ... }" + raw[e:]).decode(errors="replace")
            out.append({"symbol": name, "kind": "class", "start": n.start_point[0] + 1, "end": n.end_point[0] + 1,
                        "content": outline[:6000], "calls": []})
            for c in body.children if body else []:
                walk(c, name)
        elif n.type in ("method_declaration", "constructor_declaration"):
            out.append({"symbol": f"{owner}.{_text(n.child_by_field_name('name'))}", "kind": "method",
                        "start": n.start_point[0] + 1, "end": n.end_point[0] + 1, "content": _text(n)[:8000], "calls": calls(n)})
        else:
            for c in n.children:
                walk(c, owner)

    walk(_JAVA.parse(source.encode()).root_node, "")
    return out


def text_chunks(source: str, doc: bool) -> list[dict]:
    lines, out, start = source.splitlines(), [], 0
    for i in range(1, len(lines) + 1):
        size = sum(map(len, lines[start:i]))
        cut = i == len(lines) or size > 2400 or (doc and re.match(r"#{1,4} |=+ ", lines[i]) and size > 200)
        if cut:
            body = "\n".join(lines[start:i])
            if body.strip():
                out.append({"symbol": None, "kind": "doc" if doc else "text", "start": start + 1, "end": i,
                            "content": body[:8000], "calls": []})
            start = i
    return out


def chunk_file(path: str, source: str) -> list[dict]:
    ext = PurePosixPath(path).suffix.lower()
    if ext == ".java":
        return java_chunks(source) or text_chunks(source, False)
    if ext in _DOC or ext in _TEXT:
        return text_chunks(source, ext in _DOC)
    return []


def index_repo(repo: dict, full: bool = False) -> int:
    """마지막 색인 커밋 이후 변경 파일만 갱신. 반환: 저장한 조각 수. 화면의 갱신과 10분 색인이 겹치면 하나씩 처리."""
    with open(data_path("repos") / f"{repo['name']}.index.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        now = db.row("SELECT indexed_commit FROM repos WHERE id=%s", repo["id"])
        return _index(repo, None if full or not now else now["indexed_commit"])


def _index(repo: dict, old: str | None) -> int:
    head = gitops.fetch(repo)
    if old == head:
        return 0
    if old:
        try:
            changed = gitops.git(repo, "diff", "--name-only", "--no-renames", "-z", old, head).split("\0")
        except RuntimeError:         # 이력 재작성으로 이전 커밋 소실
            old = None
    if not old:
        changed = gitops.git(repo, "ls-tree", "-r", "--name-only", "-z", head).split("\0")
        db.run("DELETE FROM chunks WHERE repo_id=%s", repo["id"])
    sizes = {}
    for entry in gitops.git(repo, "ls-tree", "-r", "-l", "-z", head).split("\0"):
        if entry:
            meta, path = entry.split("\t", 1)
            sizes[path] = int(meta.split()[3]) if meta.split()[3] != "-" else 0
    count = 0
    for path in filter(None, changed):
        db.run("DELETE FROM chunks WHERE repo_id=%s AND path=%s", repo["id"], path)
        if not 0 < sizes.get(path, 0) < 300_000:
            continue
        chunks = chunk_file(path, mask(gitops.git(repo, "show", f"{head}:{path}")))
        vectors = llm.embed([f"{path} {c['symbol'] or ''}\n{c['content']}" for c in chunks])
        for c, v in zip(chunks, vectors):
            db.run("""INSERT INTO chunks(repo_id,path,symbol,kind,line_start,line_end,commit,content,calls,tsv,embedding)
                      VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,to_tsvector('simple',%s),%s::vector)""",
                   repo["id"], path, c["symbol"], c["kind"], c["start"], c["end"], head, c["content"], c["calls"],
                   " ".join(tokens(f"{path} {c['symbol'] or ''} {c['content']}")), db.vec(v))
            count += 1
    db.run("UPDATE repos SET indexed_commit=%s WHERE id=%s", head, repo["id"])
    return count


def fill_embeddings() -> int:
    """임베딩 서버 중단 중 저장된 항목의 벡터 보충."""
    n = 0
    for table, title in (("chunks", "path || ' ' || coalesce(symbol,'')"), ("memories", "title"), ("skills", "name")):
        while batch := db.rows(f"SELECT id, {title} || E'\\n' || content AS text FROM {table} WHERE embedding IS NULL LIMIT 64"):
            vectors = llm.embed([r["text"] for r in batch])
            if vectors[0] is None:
                return n
            for r, v in zip(batch, vectors):
                n += db.run(f"UPDATE {table} SET embedding=%s::vector WHERE id=%s", db.vec(v), r["id"])
    return n


def reembed(dim: int) -> int:
    """임베딩 모델 교체: 기존 벡터 전체 폐기 후 저장된 글에서 다시 계산."""
    db.run("DROP INDEX IF EXISTS chunks_vec")
    for t in ("chunks", "memories", "skills"):
        db.run(f"ALTER TABLE {t} ALTER COLUMN embedding TYPE vector({int(dim)}) USING NULL")
    db.run("CREATE INDEX chunks_vec ON chunks USING hnsw(embedding vector_cosine_ops)")
    return fill_embeddings()


def _query(table: str, query: str, repo_ids: list[int], limit: int) -> list[dict]:
    """키워드·의미 각각 limit건 조회 후 순위 역수 합(RRF)으로 병합."""
    assert table in ("chunks", "memories")
    ranked: dict[int, dict] = {}
    words = list(dict.fromkeys(tokens(query)))[:40]
    live = " AND NOT retired" if table == "memories" else ""
    lists = []
    if words:
        tsq = " | ".join(words)
        lists.append(db.rows(f"""SELECT * FROM {table}, to_tsquery('simple', %s) q WHERE repo_id = ANY(%s) AND tsv @@ q{live}
                                 ORDER BY ts_rank_cd(tsv, q, 1) DESC, id DESC LIMIT %s""", tsq, repo_ids, limit))
    v = llm.embed([query])[0]
    if v:
        lists.append(db.rows(f"""SELECT * FROM {table} WHERE repo_id = ANY(%s) AND embedding IS NOT NULL{live}
                                 ORDER BY embedding <=> %s::vector{', id DESC' if table == 'memories' else ''} LIMIT %s""", repo_ids, db.vec(v), limit))
    for hits in lists:
        for rank, r in enumerate(hits):
            ranked.setdefault(r["id"], {**r, "score": 0.0})["score"] += 1 / (60 + rank)
    return sorted(ranked.values(), key=lambda r: (-r["score"], -r["id"]))      # 점수가 같으면 최신 순. 같은 질문은 항상 같은 결과


def search(query: str, repo_ids: list[int], top_k: int | None = None) -> list[dict]:
    cfg = load().search
    hits = _query("chunks", query, repo_ids, cfg.candidates)[:cfg.candidates]
    scores = llm.rerank(query, [h["content"] for h in hits])
    if scores:
        hits = [h for _, h in sorted(zip(scores, hits), key=lambda x: -x[0])]
    keys = ("repo_id", "path", "symbol", "kind", "line_start", "line_end", "commit", "content")
    return [{k: h[k] for k in keys} for h in hits[:top_k or cfg.top_k]]


# 거의 모든 기록에 나오는 말. 관련도 계산에서 제외
_COMMON = set(tokens("수정 변경 확인 오류 추가 작성 삭제 해줘 다시 파일 코드 화면 폴더 함수 클래스 결과 지시 시도 상황 교훈 실패 성공 명령 반영 거절 설명 사용자 "
                     "修正 変更 確認 追加 作成 削除 画面 関数 結果 指示 状況 教訓 失敗 成功 実行 拒否 説明 ファイル コード エラー フォルダー クラス ユーザー "
                     "the a an is are was were be been do does did to of in on at for from with and or not it its this that these those we you they our your i my "
                     "how what why when where which who can could should would will have has had if then there as by about after before"))


def words(text: str) -> set[str]:
    return set(tokens(text)) - _COMMON


def shared_words(want: set[str], m: dict) -> int:
    return len(want & set(tokens(f"{m['title']} {m['lesson'] or ''} {m['content'][:1500]}")))


def relevant(m: dict, shared: int, total: int) -> bool:
    """관련도 하한: 의미 유사도가 기준 이상이거나 겹치는 말이 충분한 사례. 검색어가 한 단어면 1개 일치로 충분."""
    return m["similarity"] is not None and m["similarity"] >= load().search.min_similarity \
        or shared >= max(min(2, total), total * 0.25, 1)


def closeness(m: dict, shared: int, total: int) -> float:
    """사례 순위 점수. 의미 유사도가 우선이고 겹치는 말은 보조: 긴 작업 기록은 지시문과 겹치는 말이 많아 짧은 결함 기록을 밀어내기 쉬움(search-eval 로 확인)."""
    words = shared / max(1, total)
    return words if m["similarity"] is None else m["similarity"] + 0.2 * words


def reason(m: dict) -> str:
    """실패 기록의 맨 앞에 적힌 결과와 이유. 사람이 쓴 반려 사유가 그대로 들어 있으므로 모델이 쓴 요약보다 먼저 제공."""
    if m["outcome"] != "failure" or not m["content"].startswith("결과:"):
        return ""
    return re.split(r"\n(?=지시:)" if "\n지시:" in m["content"] else r"\n", m["content"], maxsplit=1)[0][:600]


def search_memories(query: str, repo_ids: list[int], top_k: int = 3, weak: bool = True) -> list[dict]:
    """AI 의 노하우 검색 도구와 맡긴 작업의 참고 자료. 겹치는 말도 의미도 없는 사례는 자리가 남아도 제외.
    weak: 관련도 하한 미달이지만 단서가 있는 사례도 표시를 붙여 포함. 직접 찾는 검색에서는 놓치는 것보다 나음(search-eval 로 확인)."""
    keys, want, out = ("id", "repo_id", "task_id", "title", "content", "outcome", "lesson", "kind", "ref", "author_kind"), words(query), []
    for h in memory_candidates(query, repo_ids, 20):
        shared = shared_words(want, h)
        ok = relevant(h, shared, len(want))
        if ok or weak and (shared or (h["similarity"] or 0) >= load().search.min_similarity - 0.1):
            out.append(({**{k: h[k] for k in keys}, "weak": not ok}, h["similarity"] is not None, closeness(h, shared, len(want))))
    if any(known for _, known, _ in out):       # 의미 검색을 끈 경우 키워드 검색 순서 유지
        out.sort(key=lambda x: -x[2])
    return [m for m, _, _ in out[:top_k]]


def memory_candidates(query: str, repo_ids: list[int], limit: int = 30) -> list[dict]:
    """관련도 판정용 후보. similarity: 의미 유사도, 임베딩 미사용 시 None."""
    hits = _query("memories", query, repo_ids, limit)
    v = llm.embed([query])[0] if hits else None
    sim = {r["id"]: r["s"] for r in db.rows("""SELECT id, 1 - (embedding <=> %s::vector) AS s FROM memories
        WHERE id = ANY(%s) AND embedding IS NOT NULL""", db.vec(v), [h["id"] for h in hits])} if v else {}
    return [{**h, "similarity": sim.get(h["id"])} for h in hits]


def callers(symbol: str, repo_ids: list[int]) -> list[dict]:
    """영향 분석: 해당 이름의 메서드를 호출하는 위치. 0.0.x 는 이름 기준(타입 구분 없음)."""
    return db.rows("""SELECT repo_id, path, symbol, line_start, line_end FROM chunks
                      WHERE repo_id = ANY(%s) AND calls @> ARRAY[%s] ORDER BY path, line_start LIMIT 100""",
                   repo_ids, symbol.split(".")[-1])


def add_memory(repo_id: int, title: str, content: str, task_id: str | None = None, outcome: str = "success",
               lesson: str | None = None, source_model: str | None = None, paths: list[str] = (),
               author: str | None = None, author_kind: str = "human", lesson_by: str | None = None, ref: str | None = None, hold: bool = False) -> int:
    """hold: 사람이 확인하기 전까지 참고 제외. AI 팀원이 직접 쓴 노하우에 사용."""
    title, content, lesson = (mask(x).replace("\0", "") if x else x for x in (title, content, lesson))
    return db.row("""INSERT INTO memories(repo_id,task_id,title,content,outcome,lesson,source_model,paths,author,author_kind,lesson_by,ref,retired,flags,tsv,embedding)
              VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,to_tsvector('simple',%s),%s::vector) ON CONFLICT (task_id) DO UPDATE
              SET content=excluded.content, outcome=excluded.outcome, paths=excluded.paths, tsv=excluded.tsv, embedding=excluded.embedding,
                source_model=excluded.source_model, author=excluded.author, author_kind=excluded.author_kind,
                -- 내용이 바뀌면 교훈을 다시 요약. 사람이 고친 교훈은 결과가 같으면 유지
                lesson=CASE WHEN memories.content=excluded.content OR memories.lesson_by IS NOT NULL AND memories.outcome=excluded.outcome THEN memories.lesson END,
                lesson_by=CASE WHEN memories.outcome=excluded.outcome THEN memories.lesson_by END,
                curated_at=CASE WHEN memories.content=excluded.content THEN memories.curated_at END RETURNING id""",
           repo_id, task_id, title, content, outcome, lesson, source_model, list(paths), author, author_kind, lesson_by, ref, hold, ["ai_note"] if hold else [],
           " ".join(tokens(f"{title} {content} {lesson or ''}")), db.vec(llm.embed([title + "\n" + content])[0]))["id"]


def context_block(query: str, repo_ids: list[int], budget_tokens: int, used: list | None = None) -> str:
    """모델 입력용 참고 자료. 토큰 수는 글자 수 / 3 으로 추정. used: 제공한 사례 번호를 받을 목록."""
    parts, left, ids = [], budget_tokens * 3, []
    for m in search_memories(query, repo_ids, 2, weak=False):
        ids.append(m["id"])
        kind = "과거 결함 조치" if m["kind"] == "incident" else "과거 성공 사례" if m["outcome"] == "success" else "과거 실패 사례, 반복 금지"
        parts.append(f"[{kind} {m['task_id'] or m['id']}] {m['title']}\n" + (f"{reason(m)}\n{m['lesson']}".strip() if m["lesson"] else "") + f"\n{m['content'][:1500]}")
    for h in search(query, repo_ids):
        parts.append(f"[{h['path']}:{h['line_start']}-{h['line_end']}] {h['symbol'] or ''}\n{h['content'][:3000]}")
    out = []
    for p in parts:
        if len(p) > left:
            break
        out.append(p)
        left -= len(p)
    if used is not None:
        used += ids[:len(out)]                  # 사례가 항상 앞에 있으므로 분량 초과로 빠진 것만 제외
    return "\n\n".join(out)
