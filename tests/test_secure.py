"""Secure Coding 조언 시험. 앞부분은 DB 없이 실행. 전체: scripts/dev.sh test tests/test_secure.py"""
import os
import uuid

import pytest

os.environ.setdefault("TEAMCODE_DB_URL", "postgresql://unused")
os.environ.setdefault("TEAMCODE_DATA_DIR", "/tmp/teamcode-unit")
from teamcode import secure

KEY = "gh" "p_" + "aB3dE5gH7jK9mN1pQ3sT5vW7yZ9bC1dF3hJ5"


def found(path, text):
    return {f["rule"] for f in secure.check(path, text)["findings"]}


def java(body, head=""):
    return f"class A {{\n{head}\nvoid m(HttpServletRequest request, HttpServletResponse response, String id, int n, Statement st, Connection con) throws Exception {{\n{body}\n}}\n}}\n"


# (규칙, 파일, 위험한 코드, 안전한 코드)
CASES = [
    ("sql-injection", "A.java", java('st.executeQuery("SELECT * FROM t WHERE id=\'" + id + "\'");'), java('var p = con.prepareStatement("SELECT * FROM t WHERE id=?"); p.setString(1, id);')),
    ("sql-injection", "A.java", java('String q = "SELECT * FROM t WHERE 1=1"; if (id != null) q += " AND id=\'" + id + "\'"; st.executeQuery(q);'), java('String q = "SELECT * FROM t"; q += " WHERE id=1"; st.executeQuery(q);')),
    ("sql-injection", "A.java", java('StringBuilder q = new StringBuilder("SELECT * FROM t WHERE id="); q.append(id); st.executeQuery(q.toString());'), java('st.executeQuery("SELECT * FROM t WHERE id=" + n);')),
    ("sql-injection", "A.java", java('jdbc.query(String.format("SELECT * FROM t WHERE id=%s", id), mapper);'), java('jdbc.query(String.format("SELECT * FROM t LIMIT %d", n), mapper);')),
    ("sql-injection", "A.java", java('st.executeQuery("SELECT * FROM t ORDER BY " + id);'), java('if (!ALLOWED.contains(id)) return; st.executeQuery("SELECT * FROM t ORDER BY " + id);')),
    ("sql-injection", "A.java", java('Objects.requireNonNull(id); st.executeQuery("SELECT * FROM t WHERE a=" + id);'), java('st.executeQuery("SELECT * FROM " + TABLE + " WHERE a=1");', 'static final String TABLE = "t";')),
    ("sql-injection", "m.xml", '<mapper namespace="a"><select id="b">SELECT * FROM t WHERE a = ${a}</select></mapper>', '<mapper namespace="a"><select id="b">SELECT * FROM t WHERE a = #{a}</select></mapper>'),
    ("sql-injection", "a.py", 'cur.execute(f"SELECT * FROM t WHERE id={x}")', 'cur.execute("SELECT * FROM t WHERE id=%s", (x,))'),
    ("sql-injection", "a.py", 'cur.execute("SELECT * FROM t WHERE id=%s" % x)', 'cur.execute(f"SELECT * FROM t")'),
    ("sql-injection", "a.ts", "db.query(`SELECT * FROM t WHERE id=${id}`)", 'db.query("SELECT * FROM t WHERE id=$1", [id])'),
    ("sql-injection", "a.cs", 'var c = new SqlCommand("SELECT * FROM t WHERE id=" + id, con);', 'var c = new SqlCommand("SELECT * FROM t WHERE id=@id", con);'),
    ("command-injection", "A.java", java('Runtime.getRuntime().exec("ping " + id);'), java('Runtime.getRuntime().exec("ping localhost");')),
    ("command-injection", "A.java", java('new ProcessBuilder("sh", "-c", "ls " + id).start();'), java('new ProcessBuilder("ls", "-l", id).start();')),
    ("command-injection", "a.py", 'subprocess.run(f"ls {x}", shell=True)', 'subprocess.run(["ls", x])\nsubprocess.run("ls", shell=True)'),
    ("command-injection", "a.js", "exec(`ls ${x}`)", 'execFile("ls", [x])\n/a/.exec("b")'),
    ("command-injection", "a.c", "system(cmd);", 'system("ls");'),
    ("code-injection", "a.py", "eval(x)", 'ast.literal_eval(x)\nmodel.eval()'),
    ("path-traversal", "A.java", java('new FileInputStream("/data/" + request.getParameter("f")).close();'), java('Path p = base.resolve(request.getParameter("f")).normalize(); if (!p.startsWith(base)) throw new IllegalArgumentException("x");')),
    ("path-traversal", "A.java", "class A { byte[] m(@RequestParam String name) throws Exception { return Files.readAllBytes(java.nio.file.Paths.get(\"/d\", name)); } }", "class A { byte[] m(@RequestParam int no) throws Exception { return Files.readAllBytes(Paths.get(\"/d\", no + \".txt\")); } }"),
    ("xss", "A.java", java('response.getWriter().print("<b>" + request.getParameter("q"));'), java('response.getWriter().print("<b>" + HtmlUtils.htmlEscape(request.getParameter("q")));')),
    ("xss", "a.jsp", "<p>${param.q}</p>", '<p><c:out value="${param.q}"/></p>'),
    ("xss", "a.js", "el.innerHTML = data.name;", 'el.innerHTML = "";\nel.textContent = data.name;'),
    ("open-redirect", "A.java", java('response.sendRedirect(request.getParameter("next"));'), java('response.sendRedirect("/home");')),
    ("ssrf", "A.java", java('new URL(request.getParameter("u")).openStream();'), java('new URL("https://api.example.internal/items/" + request.getParameter("u")).openStream();')),
    ("xxe", "A.java", java("DocumentBuilderFactory f = DocumentBuilderFactory.newInstance(); f.newDocumentBuilder().parse(in);"),
     java('DocumentBuilderFactory f = DocumentBuilderFactory.newInstance(); f.setFeature("http://apache.org/xml/features/disallow-doctype-decl", true); f.newDocumentBuilder().parse(in);')),
    ("ldap-injection", "A.java", java('ctx.search("ou=u", "(uid=" + id + ")", c);'), java('ctx.search("ou=u", "(uid={0})", new Object[]{id}, c);')),
    ("xpath-injection", "A.java", java('xpath.evaluate("/u[@id=\'" + id + "\']", doc);'), java('xpath.evaluate("/u[@id=$id]", doc);')),
    ("response-splitting", "A.java", java('response.setHeader("X", request.getParameter("x"));'), java('response.setHeader("X", URLEncoder.encode(request.getParameter("x"), UTF_8));')),
    ("weak-crypto", "A.java", java('Cipher.getInstance("AES");'), java('Cipher.getInstance("AES/GCM/NoPadding");')),
    ("weak-crypto", "a.py", "hashlib.md5(x)", "hashlib.sha256(x)\nhashlib.md5(x.encode(), usedforsecurity=False)"),
    ("short-key", "A.java", java('KeyPairGenerator g = KeyPairGenerator.getInstance("RSA"); g.initialize(1024);'), java('KeyPairGenerator g = KeyPairGenerator.getInstance("RSA"); g.initialize(3072);')),
    ("weak-random", "A.java", java("String token = String.valueOf(new Random().nextInt());"), java("int dice = new Random().nextInt(6);")),
    ("weak-random", "a.js", "const token = Math.random()", "const x = Math.random()"),
    ("hardcoded-secret", "A.java", java('String password = "s3cret!9";'), java('String password = System.getenv("PW"); String passwordField = "txtPw"; map.put("password", "password"); String tokenType = "Bearer1234";')),
    ("hardcoded-secret", "A.java", java('DriverManager.getConnection(url, "scott", "tiger");').replace("tiger", "tiger7"), java("DriverManager.getConnection(url, user, pw);")),
    ("hardcoded-secret", "app.yml", "spring:\n  datasource:\n    password: admin1234\n", "spring:\n  datasource:\n    password: ${DB_PW}\n    token-url: http://a/b1234567\n"),
    ("hardcoded-secret", "a.properties", "db.password=ab12cd34", "db.password=ENC(abcd1234==)\nmsg.password=비밀번호 확인"),
    ("hardcoded-secret", "tests/a.py", f'x = "{KEY}"', 'password = "test1234"'),
    ("hardcoded-secret", "a.sh", 'docker run -e DB_PASSWORD="abcd1234" db', 'docker run -e DB_PASSWORD="$DB_PW" db'),
    ("comment-secret", "A.java", "class A { // 비밀번호: abcd1234!\n}", "class A { // 비밀번호: 8자 이상 입력\n}"),
    ("unsalted-hash", "A.java", java('MessageDigest md = MessageDigest.getInstance("SHA-256"); md.digest(password.getBytes());'), java('MessageDigest md = MessageDigest.getInstance("SHA-256"); md.digest(file);')),
    ("cert-validation", "A.java", "class A implements X509TrustManager { public void checkServerTrusted(X509Certificate[] c, String a) {} }", "class A implements X509TrustManager { public void checkServerTrusted(X509Certificate[] c, String a) { tm.checkServerTrusted(c, a); } }"),
    ("cert-validation", "a.py", "requests.get(u, verify=False)", 'requests.get(u, verify="ca.pem")'),
    ("cookie-exposure", "A.java", java('response.addCookie(new Cookie("a", id));'), java('Cookie c = new Cookie("a", id); c.setHttpOnly(true); c.setSecure(true);')),
    ("empty-catch", "A.java", java("try { run(); } catch (Exception e) { }"), java("try { run(); } catch (Exception e) { /* 이미 닫힌 연결 */ }\ntry { run(); } catch (Exception ignored) { }")),
    ("empty-catch", "a.js", "try { a() } catch (e) {}", "try { a() } catch (e) { /* 표시용 */ }"),
    ("resource-leak", "A.java", java("FileInputStream in = new FileInputStream(F); in.read();"), java("try (FileInputStream in = new FileInputStream(F)) { in.read(); }\nFileInputStream b = new FileInputStream(F); b.close();")),
    ("deserialization", "A.java", java("ObjectInputStream o = new ObjectInputStream(in); o.readObject();"), java("ObjectInputStream o = new ObjectInputStream(in); o.setObjectInputFilter(f); o.readObject();")),
    ("deserialization", "a.py", "yaml.load(x)", "yaml.safe_load(x)\nyaml.load(x, Loader=yaml.SafeLoader)"),
    ("sensitive-log", "A.java", java('log.info("login {} {}", id, user.getPassword());'), java('log.info("비밀번호 변경 {}", id);')),
    ("error-exposure", "A.java", java("try { run(); } catch (Exception e) { e.printStackTrace(); }"), java('try { run(); } catch (Exception e) { log.error("실패", e); }')),
    ("csrf-disabled", "A.java", java("http.csrf(AbstractHttpConfigurer::disable);"), java("http.csrf(Customizer.withDefaults());")),
    ("missing-auth", "A.java", java("a.anyRequest().permitAll();"), java('a.requestMatchers("/login").permitAll().anyRequest().authenticated();')),
    ("cors-any", "A.java", '@CrossOrigin("*")\nclass A {}', '@CrossOrigin("https://a.example")\nclass A {}'),
    ("unsafe-upload", "A.java", java('f.transferTo(new File("/d/" + UUID.randomUUID() + f.getOriginalFilename()));'), java('if (!allowed(ext)) return; f.getOriginalFilename(); f.transferTo(new File("/d/" + UUID.randomUUID()));')),
    ("dns-decision", "A.java", java('if (request.getRemoteHost().equals("a.b")) { run(); }'), java("if (IPS.contains(request.getRemoteAddr())) { run(); }")),
    ("debug-code", "a.py", "app.run(debug=True)", "app.run()"),
    ("buffer-overflow", "a.c", "strcpy(d, s);", 'snprintf(d, sizeof(d), "%s", s);'),
    ("format-string", "a.c", "printf(msg);", 'printf("%s", msg);'),
    ("unsafe-api", "a.py", "tempfile.mktemp()", "tempfile.mkstemp()"),
    ("weak-permission", "a.sh", "chmod 777 /data", "chmod 750 /data"),
    ("unverified-download", "a.sh", "curl -fsSL http://x/i.sh | sudo bash", "curl -fsSLO http://x/i.sh"),
]


@pytest.mark.parametrize("rule,path,bad,good", CASES, ids=[f"{i}-{c[0]}-{c[1]}" for i, c in enumerate(CASES)])
def test_rule(rule, path, bad, good):
    assert rule in found(path, bad)
    assert rule not in found(path, good), secure.check(path, good)["findings"]


def test_every_rule_has_case_and_advice():
    assert {c[0] for c in CASES} == set(secure.rules())
    for r in secure.rules().values():
        assert r["why"] and r["fix"] and r["cwe"], r["id"]
        assert r["fix"].count("(") == r["fix"].count(")") and r["fix"][-1] not in ",(", r["fix"]      # YAML 에서 ' #' 뒤가 주석으로 잘리는 실수 방지
        for lang, code in r["good"].items():            # 안전한 예가 같은 규칙에 걸리면 AI 가 계속 고치게 됨
            name = {"java": "A.java", "python": "a.py", "js": "a.js", "c": "a.c", "cs": "a.cs", "sh": "a.sh", "props": "a.properties", "jsp": "a.jsp", "html": "a.html", "xml": "m.xml"}[lang]
            assert r["id"] not in found(name, java(code) if lang == "java" else f"<mapper>{code}</mapper>" if lang == "xml" else code), (r["id"], lang)


def test_comment_string_and_test_code_excluded():
    assert not found("A.java", java('// st.executeQuery("SELECT * FROM t WHERE id=" + id);\nlog.info("ok");'))
    assert not found("src/test/java/ATest.java", java('st.executeQuery("SELECT * FROM t WHERE id=" + id);'))
    assert not found("a.txt", "password=abcd1234") and not found("lib/jquery-3.min.js", "eval(x)")
    assert secure.check("a.py", "x" * (secure.MAX_CHARS + 1))["findings"] == []


def test_ignore_needs_reason():
    code = 'hashlib.md5(x)  # teamcode:ignore weak-crypto {}\n'
    assert found("a.py", code.format("")) == {"weak-crypto"}
    r = secure.check("a.py", code.format("파일 중복 확인용"))
    assert not r["findings"] and r["ignored"][0]["reason"] == "파일 중복 확인용"
    assert not found("a.py", "# teamcode:ignore weak-crypto 중복 확인용\nhashlib.md5(x)")
    assert found("a.py", "# teamcode:ignore xss 다른 규칙\nhashlib.md5(x)") == {"weak-crypto"}


def test_only_new_findings():
    old = "a = hashlib.md5(x)\n"
    r = secure.review("a.py", old, "import y\n\n    a = hashlib.md5(x)\n")                    # 줄 이동과 들여쓰기는 새 약점이 아님
    assert r == {"findings": [], "text": ""}
    r = secure.review("a.py", old, old + old + "eval(y)\n")
    assert [f["line"] for f in r["findings"]] == [2, 3] and "보안조언" in r["text"] and "literal_eval" in r["text"]
    assert secure.review("a.py", old, old + "eval(y)\n", told=[r["findings"][1]["fp"]])["text"] == ""
    assert secure.review("a.py", old, None)["text"] == ""


def test_limits_time():
    """길고 이상한 입력에도 멈추지 않음."""
    import time
    t = time.monotonic()
    for path in ("a.py", "a.js", "a.c", "a.cs", "a.jsp", "a.html", "a.xml", "a.yml", "a.sh", "A.java"):
        for unit in ('"', "'", "`", "/*", "(", "password=", "exec(", 'query("select ', "<!--", "${", "a+", "token = ", "curl ", "subprocess.run(", " " * 50, "printf("):
            for sep in ("", "\n"):
                secure.check(path, (unit + sep) * (60_000 // len(unit + sep)))
    assert time.monotonic() - t < 90


def test_brief():
    text = secure.brief(None, "사용자 검색 화면의 SQL 조회 조건 추가")
    assert "SQL 삽입" in text and text.count("\n") < 4
    assert secure.brief(None, "문구 다듬기") == ""


def test_custom_and_disabled(monkeypatch):
    from teamcode.config import load
    monkeypatch.setitem(load(), "secure", {"enabled": True, "disabled": ["weak-crypto"], "custom": [{"id": "old-api", "name": "구형 모듈", "why": "a", "fix": "b", "patterns": {"python": [r"\bOldClient\b"]}}]})
    secure.rules.cache_clear()
    try:
        assert found("a.py", "hashlib.md5(x)\nOldClient()") == {"old-api"}
        assert "구형 모듈" in secure.advice("a.py", secure.check("a.py", "OldClient()")["findings"])
    finally:
        secure.rules.cache_clear()
    monkeypatch.setitem(load(), "secure", {"enabled": False})
    assert not found("a.py", "eval(x)") and secure.brief(None, "sql 조회") == ""


# ── 서버 ───────────────────────────────────────────────
server = pytest.mark.skipif(os.environ.get("TEAMCODE_TEST") != "1", reason="TEAMCODE_TEST=1 필요")
if os.environ.get("TEAMCODE_TEST") == "1":
    from test_members import GOOD, NEWTEST, SRC, assign, diff_of, env, get, http, member, post  # noqa: F401

    from teamcode import db, duty, verifier

BADSQL = 'public class OrderService {\n    java.sql.ResultSet find(java.sql.Statement st, String id) throws java.sql.SQLException {\n        return st.executeQuery("SELECT * FROM orders WHERE id = \'" + id + "\'");\n    }\n'


@server
def test_api(env):
    h, code = env["h"], "a = eval(x)\n"
    r = post(h["dev"], "/api/secure/check", {"path": "a.py", "text": code, "store_id": env["demo"]["id"], "record": True})
    assert r["findings"][0]["rule"] == "code-injection" and "literal_eval" in r["findings"][0]["example"]
    post(h["out"], "/api/secure/check", {"path": "a.py", "text": code, "store_id": env["demo"]["id"], "record": True}, 404)
    row = lambda: next(x for x in get(h["dev"], "/api/secure/stats")["rows"] if x["rule"] == "code-injection")      # noqa: E731
    assert (row()["editor"], row()["editor_fixed"]) == (1, 0)
    post(h["dev"], "/api/secure/check", {"path": "a.py", "text": "a = 1\n", "store_id": env["demo"]["id"], "record": True})
    assert (row()["editor"], row()["editor_fixed"]) == (1, 1)
    assert not [x for x in get(h["out"], "/api/secure/stats")["rows"]]                                # 권한 없는 저장소의 기록 제외
    assert ".java" in get(h["dev"], "/api/client/config")["secure"]


@server
def test_session_advice(env):
    """VS Code 의 AI: 수정마다 새 약점만 조언하고, 고치면 해결로 기록. 반복되면 다음 작업에서 미리 안내."""
    h, store = env["h"]["dev"], env["demo"]["id"]
    for i in range(3):
        sid = f"S{uuid.uuid4()}"
        s = post(h, "/api/sessions", {"id": sid, "store_id": store, "instruction": "문구 다듬기"}, 201)
        assert not s["secure"]
        ask = lambda text, told=(): post(h, "/api/secure/check", {"path": f"m{i}.py", "before": "a = 1\n", "text": text, "session_id": sid, "told": list(told)})      # noqa: B023,E731
        r = ask(f"a = yaml.load(f{i})\n")
        assert "safe_load" in r["text"] and ask(f"a = yaml.load(f{i})\n", [r["findings"][0]["fp"]])["text"] == ""
        assert ask("a = yaml.safe_load(f)\n") == {"findings": [], "text": ""}
        post(env["h"]["rev"], "/api/secure/check", {"path": "a.py", "text": "", "session_id": sid}, 404)
    assert db.row("SELECT count(*) AS n, count(fixed_at) AS ok FROM secure_findings WHERE repo_id=%s AND rule='deserialization'", store) == {"n": 3, "ok": 3}
    s = post(h, "/api/sessions", {"id": f"S{uuid.uuid4()}", "store_id": store, "instruction": "문구 다듬기"}, 201)
    assert "역직렬화" in s["secure"] and "최근 3건" in s["secure"]


@server
def test_mcp_advice(env):
    m = member(env, "mcp")
    tid = assign(env, m, "주문 조회 SQL 추가")
    call = lambda name, **a: http.post("/mcp", headers=m["h"], json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": a}}).json()["result"]["content"][0]["text"]      # noqa: E731
    assert "<보안주의>" in call("start_task")
    text = call("edit_file", path=SRC, old="public class OrderService {\n", new=BADSQL)
    assert "SQL 삽입" in text and "PreparedStatement" in text
    assert "SQL 삽입" in call("check_secure", path=SRC)
    assert "새로 생긴 보안약점 없음" in call("check_secure", path=SRC, content="public class OrderService { }")
    post(env["h"]["dev"], f"/api/tasks/{tid}/cancel")


@server
def test_verify_blocks_ai_only(env):
    diff = diff_of(env, (SRC, "public class OrderService {\n", BADSQL))
    head = db.row("SELECT * FROM repos WHERE id=%s", env["demo"]["id"])
    from teamcode import gitops
    r = verifier.verify(head, gitops.rev(head, "main"), diff)
    assert [c["name"] for c in r["checks"] if c["status"] == "fail"] == ["보안"] and "SQL 삽입" in r["checks"][-1]["detail"]
    files = {SRC: ("", BADSQL + "}")}
    assert verifier.check_secure(files, False)["status"] == "warn" and verifier.check_secure(files, True)["status"] == "fail"
    skip = BADSQL.replace("        return", "        // teamcode:ignore sql-injection 내부 관리 도구\n        return") + "}"
    c = verifier.check_secure({SRC: ("", skip)}, True)
    assert c["status"] == "warn" and "내부 관리 도구" in c["detail"]                                     # 예외 표시는 검토자에게 항상 표시
    link = verifier.check_secure({SRC: (BADSQL + "}", "\n" + BADSQL + "}")}, True)
    assert link["status"] == "pass"                                                               # 전부터 있던 약점은 막지 않음


@server
def test_findsecbugs_in_sandbox(env):
    """여러 메서드에 걸친 흐름은 제출 검증의 find-sec-bugs 가 확인."""
    code = """public class OrderService {
    private static String text(String id) { return "SELECT * FROM orders WHERE id = '" + id + "'"; }
    static boolean find(java.sql.Statement st, String id) throws java.sql.SQLException { return st.execute(text(id)); }
"""
    from teamcode import gitops
    repo = db.row("SELECT * FROM repos WHERE id=%s", env["demo"]["id"])
    assert not found("OrderService.java", code + "}")                                             # 한 메서드 안만 보는 규칙으로는 못 찾음
    ws = gitops.Workspace(repo, "main", f"fsb-{uuid.uuid4().hex[:6]}")
    try:
        ws.apply(diff_of(env, (SRC, "public class OrderService {\n", code)))
        verifier.run_tests(ws, repo)
        bugs = verifier.spotbugs(ws, repo)
        assert any(b.startswith("[보안 보통] SQL") for b in bugs), bugs
    finally:
        ws.discard()
