"""DB·Docker 없이 실행 가능한 단위 시험: pytest tests/test_unit.py"""
import time

import pytest

from teamcode import dataset, index, llm, mask, verifier
from teamcode.config import Cfg

DIFF = """diff --git a/src/main/java/A.java b/src/main/java/A.java
index 1..2 100644
--- a/src/main/java/A.java
+++ b/src/main/java/A.java
@@ -3,3 +3,4 @@ class A {
   int a;
-  int b;
+  int c;
+--- d;
   int e;
"""


def test_mask():
    s = mask.mask('password=abcd1234 "secret": "zzzzzz" jdbc:oracle:thin:scott/x@h Bearer abcdefghijklmnop 900101-1234567')
    for leaked in ("abcd1234", "zzzzzz", "abcdefghijklmnop", "1234567"):
        assert leaked not in s
    assert mask.mask("password = ${DB_PW}") == "password = ${DB_PW}"
    assert mask.mask("<password>hunter22</password>") == "<password>[가림]</password>"
    code = "String token = request.getHeader(name); if (password == null) return;"
    assert "return;" in mask.mask(code)


def test_parse_diff():
    f = verifier.parse_diff(DIFF)["src/main/java/A.java"]
    assert f["added"] == {4: "  int c;", 5: "--- d;"} and f["removed"] == ["  int b;"]


def test_integrity():
    def t(path, add="", rem="", **kw):
        f = {"new": False, "deleted": False, "old": path, "added": dict(enumerate(add.split("\n"))), "removed": rem.split("\n"), **kw}
        return verifier.check_integrity({path: f})["status"]
    test = "src/test/java/ATest.java"
    assert t(test, deleted=True) == "fail"
    assert t(test, "@Disabled") == "fail"
    assert t(test, "", "assertEquals(1, x);") == "fail"
    assert t(test, "assertEquals(2, x);", "assertEquals(1, x);") == "warn"
    assert t("pom.xml", "<skipTests>true</skipTests>") == "fail"
    assert t("src/main/java/A.java", "int a;") == "pass"


def test_tokens():
    assert {"getusername", "get", "user", "name"} <= set(index.tokens("getUserName"))
    assert "할인" in index.tokens("할인율이")


def test_java_chunks():
    src = "class A {\n int x;\n void f() { g(1); new B(); }\n class In { void h() {} }\n}\n"
    c = {x["symbol"]: x for x in index.chunk_file("A.java", src)}
    assert set(c) == {"A", "A.f", "A.In", "A.In.h"}
    assert c["A.f"]["calls"] == ["B", "g"] and "g(1)" not in c["A"]["content"]


def test_text_chunks_cover_all_lines():
    src = "\n".join(f"{'# 제목' if i % 50 == 0 else '본문 내용'} {i}" for i in range(500))
    got = "\n".join(c["content"] for c in index.text_chunks(src, True))
    assert got == src


def test_share_cap():
    items = [{"r": "a"}] * 50 + [{"r": x} for x in "bbbbccccdddd"]
    out = dataset._cap(items, "r", 0.3)
    assert sum(x["r"] == "a" for x in out) <= 0.3 * len(out) + 1


def test_unused_lora_is_zero(monkeypatch):
    monkeypatch.setattr(llm, "loaded_loras", lambda fresh=False: {"v1.gguf": 0, "v2.gguf": 1})
    assert llm.lora_of({"lora_path": None}) == [{"id": 0, "scale": 0.0}, {"id": 1, "scale": 0.0}]
    assert llm.lora_of({"lora_path": "/x/v2.gguf"}) == [{"id": 0, "scale": 0.0}, {"id": 1, "scale": 1.0}]


def test_reasoning_options(monkeypatch):
    """추론 강도 입력 시 enable_thinking 대신 reasoning_effort 전달."""
    model = {"name": "base", "temperature": 1.0, "top_p": 0.95, "top_k": 64, "thinking": False}
    monkeypatch.setattr(llm, "lora_of", lambda v: [])
    monkeypatch.setattr(llm, "load", lambda: Cfg(model=model))
    assert llm.upstream_body({}, {})["chat_template_kwargs"] == {"enable_thinking": False}
    model["reasoning_effort"] = "high"
    body = llm.upstream_body({}, {})
    assert body["chat_template_kwargs"] == {"reasoning_effort": "high"} and body["top_k"] == 64


# 전부 지어낸 값. 저장소 검사 도구가 실제 키로 오인하지 않도록 나눠서 작성
_R = "aB3dE5gH7jK9mN1pQ3sT5vW7yZ9bC1dF3hJ5"
SECRETS = [
    ("AK" "IA" "ABCDEFGH12345678", "ABCDEFGH12345678"), ("gh" "p_" + _R, _R), ("gl" "pat-" + _R[:20], _R[:20]), ("sk-" "proj-" + _R + "_x-y", _R),
    ("xo" "xb-123456789012-abcdefGH", "abcdefGH"), ("ey" "JhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.abcDEF123_-xyz", "abcDEF123"),
    ("postgres://app:p@ss9@db:5432/x", "ss9"), ("https://bob:hunter2@git.corp/a.git", "hunter2"), ("redis://:s3cr3t@h", "s3cr3t"),
    ("jdbc:oracle:thin:scott/tiger9@//db:1521/x", "tiger9"), ("sqlplus -s scott/tiger9@orcl", "tiger9"), ("jdbc:mysql://h/db?user=a&password=tiger99", "tiger99"),
    ('{"new":"password = \\"hunter22\\";"}', "hunter22"), ('ds.setPassword("tiger99");', "tiger99"), ("mysql --password tiger99 -u x", "tiger99"),
    ("비밀번호는 abcd1234 입니다", "abcd1234"), ("spring.datasource.password=tiger", "=tiger"), ("Server=x;Password=tiger;", "tiger"), ('password="my pass word"', "my pass"),
    ("Authorization: Basic dXNlcjpwYXNz", "dXNl"), ("client_secret: abcd-1234", "abcd-1234"), ("ak-" + _R + "abcdefg", _R),
    ("-----BEGIN RSA PRIVATE KEY-----\nMIIEpAIBAAKCAQEA1234567890\nabcdefghijklmnopqrstuvwxyz", "MIIE"),
]
CODE = ["String token = request.getHeader(name);", "this.password = password;", "this.password = newPassword;", "password: string;", "const pw = process.env.DB_PASSWORD;",
        "WHERE pwd = #{pwd}", "WHERE pwd = :pwd AND x=1", "String password = passwordEncoder.encode(raw);", "max_tokens: 16384", "PASSWORD_MIN_LENGTH = 8",
        "jdbc:oracle:thin:@db:1521:orcl", "npm i @types/node@22.0.0", "git@github.com:team/app.git", "비밀번호는 SHA-256 으로 저장", "비밀번호 8자리 이상",
        '@Value("${db.password}")', "postgres://app:${PW}@db/x", "Map<String, Token> tokens = load();", 'class="sk-button-with-very-long-name-for-style-guide"',
        'KEY = "SERVER_TOKEN"', "pub api_key: Option<String>,", "http://localhost:8080/@scope/x"]


@pytest.mark.parametrize("text,secret", SECRETS)
def test_mask_formats(text, secret):
    once = mask.mask(text)
    assert secret not in once and mask.mask(once) == once


@pytest.mark.parametrize("text", CODE)
def test_mask_keeps_code(text):
    assert mask.mask(text) == text


def test_mask_obj_and_speed():
    assert mask.mask_obj({"password": "tiger", "n": [{"dbToken": "abcd", "x": "gh" "p_" + _R}], "max_tokens": 5, "secret": "${X}"}) == \
        {"password": "[가림]", "n": [{"dbToken": "[가림]", "x": "[가림:GitHub 키]"}], "max_tokens": 5, "secret": "${X}"}
    for s in ("a" * 300_000, "jdbc:" * 40_000, "x://" * 60_000, "password" * 30_000, "sqlplus a/" * 30_000, "비밀번호" * 40_000, " --token" * 30_000,
              "-----BEGIN PRIVATE KEY-----\n" * 3000):     # 긴 입력에서 멈추지 않는지 확인
        t = time.monotonic()
        mask.mask(s)
        assert time.monotonic() - t < 5, s[:20]


def test_symbol_words():
    m = {"title": "쿠폰 유효기간 검사", "lesson": None, "content": "", "similarity": None}
    assert index.relevant(m, index.shared_words(index.words("쿠폰"), m), 1)
    assert not index.relevant(m, 0, 0) and not index.relevant(m, 1, 6)


def test_server_without_lora(monkeypatch):
    """LoRA 기능이 없는 모델 서버(Mac 의 oMLX): 조회 404 는 빈 목록, 요청에 lora 를 넣지 않음. 다른 오류는 그대로 실패."""
    import httpx
    code = [404]
    monkeypatch.setattr(llm, "_loras", (0.0, {}))
    monkeypatch.setattr(llm.httpx, "get", lambda url, **kw: httpx.Response(code[0], request=httpx.Request("GET", url)))
    assert llm.loaded_loras(fresh=True) == {}
    assert "lora" not in llm.upstream_body({"messages": [], "lora": [{"id": 9}]}, {"lora_path": None})
    code[0] = 500
    with pytest.raises(httpx.HTTPStatusError):
        llm.loaded_loras(fresh=True)


def test_lesson_uses_low_effort(monkeypatch):
    """교훈 요약은 낮은 추론 강도로 요청. 추론 강도 방식이 아니거나 외부 모델이면 지정하지 않음."""
    from teamcode import sessions
    seen = []
    monkeypatch.setattr(sessions.db, "row", lambda *a: {"id": 1, "repo_id": 1, "content": "기록", "lesson": None})
    monkeypatch.setattr(sessions.db, "run", lambda *a: 1)
    monkeypatch.setattr(sessions.llm, "chat", lambda m, v, **kw: seen.append(kw.get("chat_template_kwargs")) or {"content": "교훈: 확인"})
    for effort, provider in (("high", "local"), ("", "local"), ("high", "openrouter")):
        monkeypatch.setattr(sessions, "load", lambda e=effort: Cfg({"model": {"reasoning_effort": e}}))
        monkeypatch.setattr(sessions.llm, "choose", lambda *a, p=provider: {"provider": p})
        assert sessions.distill(1)
    assert seen == [{"reasoning_effort": "low"}, None, None]


def test_model_body_with_leading_space():
    from teamcode.gateway import _body
    assert _body(b'   \n {"choices": []}') == {"choices": []}
    assert _body(b"") == {"error": ""} and _body(b" bad gateway ") == {"error": "bad gateway"}


def test_changes_skip_blank_lines():
    """노하우 내용에 빈 줄이 있어도 정리 작업이 중단되지 않음."""
    from teamcode import curate
    assert curate._changes("지시\n\n+++ b/A\n+int a;\n\n-int b;\n") == "+int a;\n-int b;"


def test_index_continues_after_unreachable_repo(monkeypatch, capsys):
    from types import SimpleNamespace as NS

    from teamcode import admin, db, index

    def one(r, _full):
        if r["name"] == "가":
            raise RuntimeError("접속 불가")
        return 3
    monkeypatch.setattr(db, "rows", lambda *_: [{"name": "가"}, {"name": "나"}])
    monkeypatch.setattr(index, "index_repo", one)
    monkeypatch.setattr(index, "fill_embeddings", lambda: 0)
    with pytest.raises(SystemExit, match="색인하지 못한 저장소: 가"):
        admin.index_cmd(NS(repo=None, full=True))
    assert "나: 3조각 저장" in capsys.readouterr().out


def test_lesson_retries_when_model_only_thinks(monkeypatch):
    """추론만 하다 한도에 걸려 답이 비면 한도를 늘려 한 번 더 요청."""
    from teamcode import db, llm, sessions
    asked, saved = [], []
    monkeypatch.setattr(db, "row", lambda *_: {"id": 1, "repo_id": 1, "content": "기록", "lesson": None})
    monkeypatch.setattr(db, "run", lambda *a: saved.append(a) or 1)
    monkeypatch.setattr(llm, "choose", lambda *_: {"provider": "local"})
    monkeypatch.setattr(llm, "chat", lambda *_a, max_tokens, **_k: asked.append(max_tokens) or {"content": "" if max_tokens < 1000 else "교훈: 요약"})
    assert sessions.distill(1) and asked == [600, 4000] and "교훈: 요약" in saved[0]
