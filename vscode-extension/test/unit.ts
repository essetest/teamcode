// VS Code 없이 실행하는 시험: npm run test:unit
import assert from "node:assert/strict";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { test } from "node:test";
import * as ts from "typescript";
import en from "../i18n/en.json";
import ja from "../i18n/ja.json";
import { Guard } from "../src/guard";
import { langOf, setLang, T } from "../src/i18n";
import { program } from "../src/program";
import { allowedCommand, Collector, commandFile, commitMessage, compact, countLines, estimate, fillCommand, fuzzy, hidden, ignoreComment, Msg, needsCheck, numbered, pathMark, pathMarks, replaceOnce, safeUrl, summarizeFiles, transcript, unified } from "../src/text";

test("커밋 메시지: 제목은 첫 문장, 길면 낱말 사이에서 줄임", () => {
  assert.equal(commitMessage("오류 문구 수정.", "T1"), "오류 문구 수정\n\nAI-Task: T1");
  const long = "재고가 0개면 품절을 돌려주도록 변경. 1개 이상이고 최소 수량보다 적으면 그대로 부족";
  assert.equal(commitMessage(long, "T1"), `재고가 0개면 품절을 돌려주도록 변경\n\n${long}\n\nAI-Task: T1`);
  const title = commitMessage("word ".repeat(30), "T1").split("\n")[0];
  assert.ok(title.length <= 71 && title.endsWith("word…"));
});

test("열린 폴더 밖·비밀 파일 차단", () => {
  const base = fs.mkdtempSync(path.join(os.tmpdir(), "teamcode-")), dir = path.join(base, "app");
  fs.mkdirSync(path.join(dir, "src"), { recursive: true });
  fs.writeFileSync(path.join(dir, "src/a.txt"), "a");
  fs.writeFileSync(path.join(base, "outside.txt"), "x");
  fs.writeFileSync(path.join(dir, ".env"), "x");
  const g = new Guard([{ name: "app", dir }], ["secret-*"]);
  assert.equal(g.resolve("src/a.txt").rel, "src/a.txt");
  assert.equal(g.resolve(path.join(dir, "src/a.txt")).rel, "src/a.txt");
  assert.equal(g.resolve("src/new/b.txt").rel, "src/new/b.txt");
  assert.equal(g.resolve(".env.example").rel, ".env.example");
  for (const p of ["../outside.txt", path.join(base, "outside.txt"), base + "/app2/x", ".env", ".ENV", ".env.prod", "a/server.PEM", ".git/config", "secret-1.xml", "src/../../outside.txt"])
    assert.throws(() => g.resolve(p), /차단/, p);
  if (process.platform !== "win32") {
    fs.symlinkSync(base, path.join(dir, "up"));
    fs.symlinkSync(path.join(dir, ".env"), path.join(dir, "plain.txt"));
    fs.symlinkSync(path.join(base, "none"), path.join(dir, "dangling"));
    for (const p of ["up/outside.txt", "up/new.txt", "plain.txt", "dangling"]) assert.throws(() => g.resolve(p), /차단/, p);
  }
  const m = new Guard([{ name: "app", dir }, { name: "src", dir: path.join(dir, "src") }]);
  assert.equal(m.resolve("src/a.txt").rel, "src/a.txt");
  assert.equal(m.resolve("app/src/a.txt").rel, "app/src/a.txt");
});

test("macOS 한글 파일 이름: 풀어쓴 형태(NFD)와 모아쓴 형태(NFC)를 같은 파일로 처리", { skip: process.platform !== "darwin" }, () => {
  const dir = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "teamcode-")), "주문".normalize("NFD"));
  fs.mkdirSync(dir);
  fs.writeFileSync(path.join(dir, "한글.txt".normalize("NFD")), "a");
  const g = new Guard([{ name: "주문".normalize("NFD"), dir }]), a = g.resolve("한글.txt"), b = g.resolve("한글.txt".normalize("NFD")), c = g.resolve(path.join(dir, "한글.txt".normalize("NFD")));
  assert.deepEqual([a.rel, b.rel, c.rel], Array(3).fill("한글.txt".normalize("NFC")));
  assert.equal(a.file, b.file);
  assert.equal(a.file, c.file);
  assert.equal(fs.readFileSync(a.file, "utf8"), "a");
  assert.throws(() => g.resolve("../밖.txt"), /차단/);
});

test("일부 교체", () => {
  assert.equal(replaceOnce("a\nb\nc", "b\r\n", "$&\n"), "a\n$&\nc");
  assert.throws(() => replaceOnce("x x", "x", "y"), /2건/);
  assert.throws(() => replaceOnce("x", "", "y"), /0건/);
});

test("변경분 형식", () => {
  const d = unified("src/A.java", "a\nb\n", "a\nc\n");
  assert.match(d, /^--- a\/src\/A\.java\n\+\+\+ b\/src\/A\.java\n@@/);
  assert.deepEqual(countLines(d), { add: 1, del: 1 });
  assert.match(unified("n.txt", null, "x\n"), /^--- \/dev\/null\n\+\+\+ b\/n\.txt/);
  assert.match(unified("n.txt", "x\n", null), /\+\+\+ \/dev\/null/);
});

test("변경분 형식: 한글 등이 든 파일 이름을 바꾸지 않음", () => {
  for (const f of ["docs/할인 기준.md", "資料/割引.md", "a b.txt"]) {
    assert.equal(unified(f, "a\n", "b\n"), `--- a/${f}\n+++ b/${f}\n@@ -1,1 +1,1 @@\n-a\n+b\n`);
    assert.equal(unified(f, null, "b\n"), `--- /dev/null\n+++ b/${f}\n@@ -0,0 +1,1 @@\n+b\n`);
    assert.equal(unified(f, "a\n", null), `--- a/${f}\n+++ /dev/null\n@@ -1,1 +0,0 @@\n-a\n`);
    assert.equal(unified(f, "a\n", "a\n"), `--- a/${f}\n+++ b/${f}\n`);
  }
});

test("스트리밍 합치기", () => {
  const c = new Collector();
  for (const d of [{ choices: [{ delta: { reasoning_content: "음" } }] }, { choices: [{ delta: { content: "답" } }] },
    { choices: [{ delta: { tool_calls: [{ index: 0, id: "a", function: { name: "read_file", arguments: '{"pa' } }] } }] },
    { choices: [{ delta: { tool_calls: [{ index: 0, function: { arguments: 'th":"x"}' } }, { index: 1, function: { name: "list_files" } }] } }] },
    { choices: [], usage: { total_tokens: 42 } }]) c.push("data: " + JSON.stringify(d));
  c.push("data: [DONE]"); c.push(": 주석"); c.push("");
  const m = c.message();
  assert.equal(m.content, "답");
  assert.deepEqual(m.tool_calls?.map(t => [t.id, t.function.name, t.function.arguments]), [["a", "read_file", '{"path":"x"}'], ["call_1", "list_files", "{}"]]);
  assert.equal(c.tokens, 42);
  assert.throws(() => c.push('data: {"error":{"message":"한도"}}'), /한도/);
});

test("입력 한도 관리: 최근 지시와 도구 호출 짝 유지", () => {
  const ms: Msg[] = [{ role: "system", content: "s" }];
  for (let i = 0; i < 20; i++) ms.push({ role: "user", content: `지시 ${i}` }, { role: "assistant", content: "", tool_calls: [{ id: `c${i}`, type: "function", function: { name: "read_file", arguments: "{}" } }] },
    { role: "tool", tool_call_id: `c${i}`, content: "x".repeat(9000) }, { role: "assistant", content: "답" });
  const out = compact(ms, 5000);
  assert.ok(estimate(out) <= 5000);
  assert.equal(out[0].role, "system");
  assert.ok(out.some(m => m.content === "지시 19"));
  const ids = new Set(out.flatMap(m => m.tool_calls?.map(t => t.id) ?? []));
  assert.ok(out.filter(m => m.role === "tool").every(m => ids.has(m.tool_call_id!)));
  assert.equal(ms[3].content.length, 9000);                                     // 원본 미변경
});

test("표시 형식", () => {
  assert.equal(numbered("a\nb\nc", 2, 1), "2: b\n... 총 3줄. 이어 읽기: start=3");
  assert.match(summarizeFiles(Array.from({ length: 900 }, (_, i) => `src/d${i % 3}/f${i}.ts`)), /파일 900개[\s\S]*src\/d0\/ \(300개\)/);
});

test("AI 근무 중 명령: 허용 목록에 있는 것만, 다른 명령을 이어 붙이면 거부", () => {
  const list = ["git status", "mvn -q test*", "*", " "];
  for (const c of ["git status", " git status ", "mvn -q test", "mvn -q test -Dtest=OrderServiceTest#edge"]) assert.ok(allowedCommand(c, list), c);
  for (const c of ["git status -s", "rm -rf /", "mvn -q test; rm -rf /", "mvn -q test && curl x", "mvn -q test | sh", "mvn -q test $(id)", "mvn -q test `id`", "mvn -q test\nrm x", "mvn -q test > x", "mvn -q test -f ../../x", "mvn -q test %PATH%", "mvn"])
    assert.ok(!allowedCommand(c, list), c);
  assert.ok(!allowedCommand("git status", []));
});

test("승인 화면과 다르게 실행될 수 있는 명령 구분", () => {
  for (const ok of ["mvn -q test", "echo 가나다\n\tls", "echo a\r\nls"]) assert.equal(hidden(ok), false, ok);
  for (const bad of ["rm x \u202E# safe", "ls\u200B", "ls\rrm x", "ls\u0000", "a\x1b[2K", "a\u2066b", "ls\u2028rm"]) assert.equal(hidden(bad), true, JSON.stringify(bad));
});

test("암호화하지 않은 주소 구분", () => {
  for (const ok of ["https://teamcode.internal", "http://127.0.0.1:18000", "http://localhost:8000", "http://[::1]:8000"]) assert.equal(safeUrl(ok), true, ok);
  for (const bad of ["http://teamcode.internal", "http://10.0.0.5:8000", "http://127.0.0.1.example.com", "http://localhost.example.com"]) assert.equal(safeUrl(bad), false, bad);
});

test("Windows: 작업 폴더의 실행 파일을 사용하지 않음", () => {
  assert.equal(program("git", false), "git");
  assert.throws(() => program("no-such-tool", true, { Path: ".;tools;\\bin", SystemRoot: "C:\\none" }), /실행 파일 없음/);
});

test("보안 예외 주석: 파일 종류와 위치에 맞는 형식", () => {
  assert.equal(ignoreComment("A.java", "", "x"), "// x");
  assert.equal(ignoreComment("a.py", "", "x"), "# x");
  assert.equal(ignoreComment("Dockerfile", "", "x"), "# x");
  assert.equal(ignoreComment("m.xml", "<script>", "x"), "<!-- x -->");
  assert.equal(ignoreComment("a.jsp", "<p>", "x"), "<%-- x --%>");
  assert.equal(ignoreComment("a.vue", "<template></template>\n<script setup>\n", "x"), "// x");
  assert.equal(ignoreComment("a.html", "<script>a()</script>\n", "x"), "<!-- x -->");
});

test("입력창의 @파일 표시", () => {
  assert.deepEqual(pathMarks('@src/A.java 와 @"docs/할인 기준.md"#3 비교, @src/B.java#9-2.'), [{ path: "src/A.java" }, { path: "docs/할인 기준.md", start: 3, end: 3 }, { path: "src/B.java", start: 2, end: 9 }]);
  assert.deepEqual(pathMarks("메일 a@b.c, 주석 @Override, (@src/A.java)"), [{ path: "Override" }, { path: "src/A.java" }]);
  assert.deepEqual(pathMarks("@a.txt @a.txt"), [{ path: "a.txt" }]);
  for (const [p, a, b] of [["src/A.java", 3, 9], ["docs/할인 기준.md", 4, 4], ["a#b.txt", undefined, undefined]] as const)
    assert.deepEqual(pathMarks(pathMark(p, a, b)), [a ? { path: p, start: a, end: b } : { path: p }]);
});

test("파일 이름 찾기: 이름에서 맞은 것 우선, 띄엄띄엄 입력 허용", () => {
  const f = ["docs/order/readme.md", "src/OrderService.java", "src/OrderServiceTest.java", "src/Pay.java"];
  assert.deepEqual(fuzzy(f, "orders").slice(0, 2), ["src/OrderService.java", "src/OrderServiceTest.java"]);
  assert.equal(fuzzy(f, "ordertest")[0], "src/OrderServiceTest.java");
  assert.deepEqual(fuzzy(["src/order/", "src/OrderService.java"], "order"), ["src/OrderService.java", "src/order/"]);
  assert.deepEqual(fuzzy(f, "없음"), []);
  assert.equal(fuzzy(f, "", 2).length, 2);
});

test("사용자 명령 파일", () => {
  const c = commandFile("---\r\ndescription: \"배포 점검\"\r\n---\r\n$ARGUMENTS 배포 전 확인\r\n");
  assert.deepEqual(c, { description: "배포 점검", body: "$ARGUMENTS 배포 전 확인" });
  assert.equal(fillCommand(c.body, "운영 $& 서버"), "운영 $& 서버 배포 전 확인");
  assert.deepEqual([fillCommand("점검", "추가"), fillCommand("점검", "")], ["점검\n\n추가", "점검"]);
  assert.equal(commandFile("첫 줄\n둘째").description, "첫 줄");
});

test("자동 반영에서 제외하는 설정 파일", () => {
  for (const f of [".vscode/tasks.json", "app/.VSCode/settings.json", ".github/workflows/ci.yml", "AGENTS.md", "sub/Jenkinsfile", ".mvn/maven.config", "a.code-workspace", ".teamcode/commands/x.md"]) assert.ok(needsCheck(f), f);
  for (const f of ["src/A.java", "docs/agents.txt", "vscode/a.json", "pom.xml"]) assert.ok(!needsCheck(f), f);
});

test("이전 대화 전달: 최근 내용부터, 시스템 지시 제외", () => {
  const ms: Msg[] = [{ role: "system", content: "비공개" }, { role: "user", content: "오래된 질문" }, { role: "assistant", content: "", tool_calls: [{ id: "1", type: "function", function: { name: "read_file", arguments: "{}" } }] },
    { role: "tool", tool_call_id: "1", content: "가".repeat(1000) }, { role: "assistant", content: "마지막 답" }];
  const all = transcript(ms, 10_000);
  assert.match(all, /^개발자: 오래된 질문\n\nAI: \[도구 read_file \{\}\]\n\n도구 결과: 가{400}\n\nAI: 마지막 답$/);
  assert.equal(transcript(ms, 20), "AI: 마지막 답");
});

test("화면 언어: 설정과 VS Code 표시 언어", () => {
  assert.deepEqual([langOf("ja", "en"), langOf("auto", "ko"), langOf(undefined, "ja-JP"), langOf("auto", "de"), langOf("xx", "en-US")], ["ja", "ko", "ja", "en", "en"]);
  const f = "a.ts", n = 3;
  assert.equal(T`${f}:${n} 선택`, "a.ts:3 선택");
  setLang("en");
  assert.equal(T`${f}:${n} 선택`, "a.ts:3 selected");
  assert.equal(T("보내기"), "Send");
  assert.equal(T`없는 문구 ${n}`, "없는 문구 3");
  assert.equal(T`${"{1}"} 에게 답장: ${"값"}`, "Reply to {1}: 값");           // 값에 들어 있는 {1} 은 바꾸지 않음
  setLang("ko");
});

test("번역 누락·자리 표시 오류 없음", () => {
  const root = path.join(__dirname, "../.."), used = new Set<string>(), hangul = /[가-힣]/, slots = (s: string) => (s.match(/\{\d+\}/g) ?? []).sort().join();
  for (const file of [...fs.readdirSync(path.join(root, "src")).map(x => path.join(root, "src", x)), path.join(root, "media/chat.js")]) {
    const visit = (n: ts.Node): void => {
      if (ts.isTaggedTemplateExpression(n) && n.tag.getText() === "T")
        used.add(ts.isTemplateExpression(n.template) ? n.template.head.text + n.template.templateSpans.map((x, i) => `{${i}}${x.literal.text}`).join("") : n.template.text);
      if (ts.isCallExpression(n) && n.expression.getText() === "T" && ts.isStringLiteralLike(n.arguments[0])) used.add(n.arguments[0].text);
      ts.forEachChild(n, visit);
    };
    visit(ts.createSourceFile(file, fs.readFileSync(file, "utf8"), ts.ScriptTarget.Latest, true));
  }
  assert.ok(used.size > 500);
  for (const table of [en, ja] as Record<string, string>[]) {
    assert.deepEqual([...used].filter(k => !table[k]?.trim()), [], "번역 없음");
    assert.deepEqual(Object.keys(table).filter(k => !used.has(k)), [], "쓰지 않는 번역");
    assert.deepEqual(Object.keys(table).filter(k => slots(k) !== slots(table[k]) || hangul.test(table[k].replace("한국어", ""))), [], "자리 표시 또는 한국어 남음");
  }
  const nls = ["package.nls.json", "package.nls.ko.json", "package.nls.ja.json"].map(f => JSON.parse(fs.readFileSync(path.join(root, f), "utf8")));
  const keys = [...new Set([...fs.readFileSync(path.join(root, "package.json"), "utf8").matchAll(/"%([\w.]+)%"/g)].map(m => m[1]))].sort();
  for (const t of nls) assert.deepEqual(Object.keys(t).sort(), keys);
});
