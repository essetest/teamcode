"""PostgreSQL 접근. 모든 SQL은 파라미터 바인딩 사용."""
import atexit
import json
from functools import lru_cache

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from .config import load
from .mask import mask, mask_obj


def _setup(c) -> None:
    # 저장소가 많을 때 권한 조건으로 걸러진 뒤에도 검색 결과 수 유지 (pgvector 0.8 이상)
    if c.execute("SELECT 1 FROM pg_extension WHERE extname='vector'").fetchone():
        c.execute("LOAD 'vector'")
        c.execute("SET hnsw.iterative_scan = strict_order")
    c.commit()


@lru_cache
def pool() -> ConnectionPool:
    p = ConnectionPool(load().db_url, min_size=1, max_size=20, timeout=10,
                       check=ConnectionPool.check_connection,         # DB 재시작 후 끊긴 연결 자동 교체
                       kwargs={"row_factory": dict_row}, configure=_setup, open=True)
    atexit.register(p.close)
    return p


def rows(sql: str, *args) -> list[dict]:
    with pool().connection() as c:
        return c.execute(sql, args).fetchall()


def row(sql: str, *args) -> dict | None:
    with pool().connection() as c:
        return c.execute(sql, args).fetchone()


def named(sql: str, **kw) -> list[dict]:
    """같은 값을 여러 번 쓰는 조회. 자리 표시: %(이름)s"""
    with pool().connection() as c:
        return c.execute(sql, kw).fetchall()


def run(sql: str, *args) -> int:
    with pool().connection() as c:
        return c.execute(sql, args).rowcount


def clean(value):
    """PostgreSQL 이 저장하지 못하는 글자 제거: NUL, 짝이 없는 UTF-16 문자. JSON 으로 바꾸기 전의 값에 적용.
    바꾼 뒤에 지우면 코드에 적힌 "\\u0000" 표기까지 깨짐."""
    if isinstance(value, str):
        return value.replace("\0", "").encode("utf-8", "replace").decode("utf-8")
    if isinstance(value, dict):
        return {clean(k): clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    return value


def j(value) -> Jsonb:
    return Jsonb(clean(value), dumps=lambda v: json.dumps(v, ensure_ascii=False))


def vec(values: list[float] | None) -> str | None:
    return None if values is None else "[" + ",".join(f"{v:.6f}" for v in values) + "]"


def audit(actor: str, action: str, target: str = "", **detail) -> None:
    """감사 기록. 삭제·수정이 불가능한 표이므로 저장 전에 항상 가림."""
    run("INSERT INTO audit_logs(actor, action, target, detail) VALUES (%s,%s,%s,%s)",
        actor, action, mask(target), j(mask_obj(detail)))
