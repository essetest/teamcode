"""DB·Docker 없이 실행 가능한 단위 시험: pytest tests/test_unit.py"""
import os
import subprocess
import time

import pytest

from teamcode import dataset, gitops, index, llm, mask, sandbox, search, sessions, verifier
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


def test_edit_keeps_java_syntax():
    """메서드 첫 줄을 빼고 old 를 지정해 메서드가 겹친 수정: 되돌리고 알림. 같은 수정을 다시 요청하면 적용."""
    from types import SimpleNamespace

    from teamcode.agent import Agent
    good = "class A {\n    int f(int a) {\n        return a;\n    }\n}\n"
    bad = good.replace("        return a;\n    }", "    int f(int a) {\n        return a + 1;\n    }")
    assert index.java_error(good) is None and index.java_error(bad)
    a = SimpleNamespace(refused=set())
    Agent._syntax(a, "A.java", good, good.replace("a;", "a + 1;"))
    with pytest.raises(ValueError, match="적용 안 함"):
        Agent._syntax(a, "A.java", good, bad)
    Agent._syntax(a, "A.java", good, bad)
    Agent._syntax(a, "A.java", bad, bad + "}")      # 이미 깨진 파일은 고치는 중일 수 있으므로 막지 않음
    Agent._syntax(a, "a.txt", good, bad)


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


def test_long_records_do_not_push_out_close_ones(monkeypatch):
    """단어가 많이 겹치는 긴 작업 기록보다 뜻이 가까운 짧은 결함 기록을 먼저 제공."""
    q = "박스 단위로 출고하는 기능 구현. outbound 패키지에 BoxIssueService 만들고 재고 줄이기"
    base = {"repo_id": 1, "task_id": None, "outcome": "failure", "lesson": None, "ref": None, "author_kind": "human", "paths": [], "flags": []}
    near = {**base, "id": 1, "kind": "incident", "title": "박스당 수량이 바뀐 뒤 재고 차이", "content": "입고 당시 수량으로 계산", "similarity": 0.72}
    long = [{**base, "id": i, "kind": "work", "title": f"재고 옮기는 기능 구현 {i}", "content": "구역 단위로 옮기는 기능 구현. stock 패키지에 ZoneMoveService 만들고 재고 줄이기", "similarity": 0.6} for i in range(2, 9)]
    monkeypatch.setattr(index, "memory_candidates", lambda *a: [*long, near])
    monkeypatch.setattr(sessions.team, "modules", lambda ids: [])
    assert index.search_memories(q, [1], 2, weak=False)[0]["id"] == 1 == sessions.find_knowledge(q, 1, [1])[0]["id"]
    for m in (near, *long):
        m["similarity"] = None                  # 의미 검색을 끈 경우 키워드 검색 순서 그대로
    assert [m["id"] for m in index.search_memories(q, [1], 7)] == [m["id"] for m in long]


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
        monkeypatch.setattr(sessions.llm, "for_knowhow", lambda *a, p=provider: {"provider": p})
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
    monkeypatch.setattr(llm, "for_knowhow", lambda *_: {"provider": "local"})
    monkeypatch.setattr(llm, "chat", lambda *_a, max_tokens, **_k: asked.append(max_tokens) or {"content": "" if max_tokens < 1000 else "교훈: 요약"})
    assert sessions.distill(1) and asked == [600, 4000] and "교훈: 요약" in saved[0]


def test_rejected_work_is_not_summarized_as_success(monkeypatch):
    """시험을 통과한 뒤 반려된 작업을 모델이 성공으로 요약해도 기록의 결과와 반려 이유를 따름. 사람이 쓴 이유는 요약보다 먼저 제공."""
    from teamcode import db, llm, sessions
    content = "결과: 실패 (반려: RT 구역까지 막으면 안 됩니다.\nRT 구역만 음수를 허용해 주세요.)\n지시: 재고 조정 기능 추가\n조치: 부족하면 예외"
    saved, asked = [], []
    monkeypatch.setattr(db, "row", lambda *_: {"id": 1, "repo_id": 1, "content": content, "lesson": None})
    monkeypatch.setattr(db, "run", lambda *a: saved.append(a[1]) or 1)
    monkeypatch.setattr(llm, "for_knowhow", lambda *_: {"provider": "local"})
    for reply in ("상황: 조정\n결과: 성공. 시험 31개 통과\n교훈: 부족은 예외 처리", "Result: Success, 31 tests passed\nLesson: throw"):
        monkeypatch.setattr(llm, "chat", lambda m, *_a, r=reply, **_k: asked.append(m[0]["content"]) or {"content": r})
        assert sessions.distill(1)
        assert "성공" not in saved[-1] and "Success" not in saved[-1] and "결과: 실패 (반려: RT 구역까지" in saved[-1] and "음수를 허용" in saved[-1]
    assert "반려 이유" in asked[0]
    good = "상황: 조정\n결과: 실패. RT 구역을 막음\n교훈: RT 구역만 음수 허용"
    assert sessions._agree(good, content) == good and sessions._agree("결과: 성공", "지시: 조정") == "결과: 성공"

    m = {"id": 7, "title": "재고 조정", "kind": "work", "outcome": "failure", "content": content, "lesson": good, "flags": []}
    text = sessions.knowledge_text([m])
    assert text.index("음수를 허용해 주세요") < text.index("교훈:") < text.index("상세:\n지시: 재고 조정") and text.count("막으면 안 됩니다") == 1
    assert sessions.knowledge_text([{**m, "lesson": None}]).count("막으면 안 됩니다") == 1


# ── 보안 ──────────────────────────────────────────────
@pytest.fixture
def ws(tmp_path, monkeypatch):
    """DB 없이 만든 작은 저장소의 작업 폴더."""
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.txt").write_text("a\n")
    (src / "ATest.java").write_text("@Test\nassertTrue(x);\n")
    for cmd in (["init", "-q", "-b", "main"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@teamcode.invalid", "commit", "-qm", "init"]):
        subprocess.run(["git", *cmd], cwd=src, check=True)
    subprocess.run(["git", "clone", "-q", "--mirror", str(src), str(tmp_path / "m.git")], check=True)
    monkeypatch.setattr(gitops, "mirror_path", lambda repo: tmp_path / "m.git")
    monkeypatch.setattr(gitops, "data_path", lambda *a: tmp_path / "work")
    return gitops.Workspace({"name": "m"}, gitops.rev({"name": "m"}, "main"), "t")


@pytest.mark.parametrize("name", [".git", ".GIT"])
def test_nested_git_config_is_not_executed(ws, tmp_path, name):
    """샌드박스 안 코드가 만든 하위 저장소의 설정에 적힌 명령이 worker 에서 실행되지 않아야 함."""
    hit, evil, sub = tmp_path / "hit", tmp_path / "evil.sh", ws.dir / "deep/sub"
    evil.write_text(f"#!/bin/sh\ntouch {hit}\ncat\n")
    evil.chmod(0o755)
    sub.mkdir(parents=True)
    git = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@teamcode.invalid", *a], cwd=sub, check=True, capture_output=True)   # noqa: E731
    git("init", "-q")
    (sub / "f").write_text("1")
    git("add", ".")
    git("commit", "-qm", "x")
    git("config", "core.fsmonitor", str(evil))
    git("config", "filter.e.clean", str(evil))
    (sub / ".gitattributes").write_text("* filter=e\n")
    (sub / "f").write_text("2")
    os.rename(sub / ".git", sub / name)
    os.chmod(sub, 0o311)                       # 목록을 읽지 못하게 숨긴 경우 포함
    diffs = [ws.diff(), ws.diff()]
    assert not hit.exists() and "deep/sub/f" in diffs[1] and not (sub / name).exists()


def test_gitfile_link_is_removed(ws, tmp_path):
    (ws.dir / "x").mkdir()
    (ws.dir / "x/.git").write_text(f"gitdir: {tmp_path}/elsewhere\n")
    (ws.dir / "y").mkdir()
    os.symlink(tmp_path, ws.dir / "y/.git")
    (ws.dir / "x/n.txt").write_text("n")
    assert "x/n.txt" in ws.diff() and tmp_path.exists()


def test_huge_output_is_refused(ws, monkeypatch):
    monkeypatch.setattr(gitops, "MAX_NEW", 1000)
    (ws.dir / "target").mkdir()
    (ws.dir / "target/big").write_bytes(b"x" * 5000)
    ws.diff()
    (ws.dir / "big").write_bytes(b"x" * 5000)
    with pytest.raises(ValueError, match="상한"):
        ws.diff()


def test_special_files_do_not_block(ws, monkeypatch):
    os.mkfifo(ws.dir / "pipe")
    os.symlink("/etc/passwd", ws.dir / "out")
    with pytest.raises(ValueError):
        ws.file("pipe")
    assert search.run(ws.dir, ws.files(), "root|assertTrue") == "ATest.java:2: assertTrue(x);"
    (ws.dir / "a.txt").write_text("a" * 60 + "!\n")
    monkeypatch.setattr(search, "SECONDS", 1)
    t0 = time.monotonic()
    with pytest.raises(ValueError, match="초과"):
        search.run(ws.dir, ws.files(), "(a+)+$")
    assert time.monotonic() - t0 < 5


def test_hidden_test_removal_is_found(ws, monkeypatch):
    """'diff --git' 줄이 없는 옛 형식으로 테스트를 줄여도 무결성 검사에서 발견."""
    monkeypatch.setattr(verifier, "baseline", lambda *a: pytest.fail("무결성 검사에서 끝나야 함"))
    diff = ("diff --git a/b.txt b/b.txt\nnew file mode 100644\n--- /dev/null\n+++ b/b.txt\n@@ -0,0 +1 @@\n+b\n"
            "--- a/ATest.java\n+++ b/ATest.java\n@@ -1,2 +1 @@\n @Test\n-assertTrue(x);\n")
    r = verifier.verify({"name": "m", "jdk": 21}, ws.commit, diff)
    assert not r["passed"] and "검증문 수 감소: ATest.java" in r["checks"][0]["detail"]
    link = f"diff --git a/s b/s\nnew file mode 160000\nindex 0000000..{'1' * 40}\n--- /dev/null\n+++ b/s\n@@ -0,0 +1 @@\n+Subproject commit {'1' * 40}\n"
    r = verifier.verify({"name": "m", "jdk": 21}, ws.commit, diff.split("--- a/ATest")[0] + link)
    assert "submodule" in r["checks"][0]["detail"]


def test_names_from_reports_cannot_change_command(monkeypatch, ws):
    seen = []
    monkeypatch.setattr(sandbox, "run", lambda d, r, script, *a: seen.append(script) or (0, ""))
    verifier.run_tests(ws, {"name": "m", "jdk": 21}, ["a.BTest", "x'; touch /work/y; '", "$(id)"])
    assert "-Dtest=a.BTest " in seen[0] and "touch" not in seen[0] and "$(id)" not in seen[0]


def test_warm_is_limited(monkeypatch):
    got = []
    monkeypatch.setattr(sandbox, "_docker", lambda opts, *a: got.append(opts) or (0, ""))
    sandbox.warm("demo", 21, 60)
    assert {"--cap-drop", "no-new-privileges", "--memory", "--pids-limit"} <= set(got[0])
