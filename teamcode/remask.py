"""이미 저장된 기록에 현재 가림 규칙을 다시 적용. 가림 규칙을 보강한 판으로 올린 뒤 1회 실행. 실행: teamcode-admin remask [--apply]"""
from . import db, index
from .mask import mask, mask_obj

# 표, 기본키, 글 열, JSON 열
TABLES = [("memories", ("id",), ("title", "content", "lesson"), ()), ("rules", ("id",), ("text",), ()), ("skills", ("id",), ("content",), ()),
          ("sessions", ("id",), ("instruction", "answer", "outcome_reason"), ()), ("session_events", ("session_id", "seq"), (), ("data",)),
          ("tasks", ("id",), ("instruction", "summary", "error", "feedback"), ()), ("steps", ("id",), (), ("message",)),
          ("reviews", ("id",), ("reason",), ()), ("chat_logs", ("id",), ("response",), ("request",)), ("external_calls", ("id",), ("response",), ("new_messages",))]


def main(apply: bool) -> dict:
    """표별로 가릴 내용이 있는 행 수. apply 가 아니면 세기만 함."""
    out = {}
    for table, keys, texts, jsons in TABLES:
        cols, n, last = [*keys, *texts, *jsons], 0, None
        order = ", ".join(keys)
        while True:                             # 기록이 많아도 메모리를 적게 쓰도록 나눠 처리
            where, args = (f"WHERE ({order}) > ({', '.join(['%s'] * len(keys))})", list(last)) if last else ("", [])
            batch = db.rows(f"SELECT {', '.join(cols)} FROM {table} {where} ORDER BY {order} LIMIT 500", *args)
            if not batch:
                break
            last = [batch[-1][k] for k in keys]
            for r in batch:
                new = {**{c: mask(r[c]) for c in texts if r[c]}, **{c: mask_obj(r[c]) for c in jsons if r[c] is not None}}
                new = {c: v for c, v in new.items() if v != r[c]}
                if not new:
                    continue
                n += 1
                if apply:
                    db.run(f"UPDATE {table} SET {', '.join(f'{c}=%s' for c in new)} WHERE {' AND '.join(f'{k}=%s' for k in keys)}",
                           *[db.j(v) if c in jsons else v for c, v in new.items()], *[r[k] for k in keys])
                    if table == "memories":     # 검색용 낱말에서도 제거. 벡터는 다시 계산
                        m = {**r, **new}
                        db.run("UPDATE memories SET tsv=to_tsvector('simple',%s), embedding=NULL WHERE id=%s",
                               " ".join(index.tokens(f"{m['title']} {m['content']} {m['lesson'] or ''}")), r["id"])
        out[table] = n
    # 감사 기록은 수정·삭제 불가. 남아 있으면 해당 비밀번호·키 자체를 교체해야 함
    out["audit_logs(수정 불가)"] = sum(mask_obj(r["detail"]) != r["detail"] for r in db.rows("SELECT detail FROM audit_logs WHERE action = ANY(%s)", ["memory.lesson", "rule.approve", "rule.retire", "task.reject", "task.approve"]))
    if apply:
        index.fill_embeddings()
    return out
