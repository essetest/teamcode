// 실제 VS Code 안에서 실행하는 시험. mock·chat·talk: 가짜 모델로 기능 전체, learn·reuse: 실제 모델로 노하우 축적과 재사용
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import * as fs from "node:fs";
import * as path from "node:path";
import * as vscode from "vscode";
import type { activate } from "../src/extension";
import type { UiEvent } from "../src/agent";

const SRC = "src/main/java/com/example/order/OrderService.java";
type Api = Awaited<ReturnType<typeof activate>>;
const results: { name: string; ok: boolean; seconds: number; info?: string; error?: string }[] = [];
let api: Api, root = "", events: UiEvent[] = [], answer: "yes" | "no" | "always" = "no";

const read = (f: string) => fs.readFileSync(path.join(root, f));
const of = <T extends UiEvent["type"]>(t: T) => events.filter(e => e.type === t) as Extract<UiEvent, { type: T }>[];
const said = () => of("text").map(e => e.text).join("");
const closed = () => of("result").at(-1)?.closed;
const ask = async (t: string) => {
  events = [];
  const sid = await api.agent.ask(t);
  const err = of("done").at(-1)?.error;
  assert.ok(!err, err);
  return sid;
};
async function check(name: string, fn: () => Promise<string | void>): Promise<void> {
  const t = Date.now();
  const r = { name, ok: true } as (typeof results)[number];
  try { r.info = (await fn()) || undefined; } catch (e) { r.ok = false; r.error = String((e as Error).stack ?? e).slice(0, 1500); }
  r.seconds = Math.round((Date.now() - t) / 100) / 10;
  results.push(r);
  fs.writeFileSync(process.env.TEAMCODE_TEST_OUT!, JSON.stringify(results));
}

async function mock(): Promise<void> {
  const original = read(SRC);
  await check("질문: 답변 표시, 파일 미변경, 평가 전에는 노하우 미저장", async () => {
    await ask("할인 기준이 어디 있는지 설명");
    assert.match(said(), /OrderService\.java:6/);
    assert.ok(of("step").some(e => e.text.startsWith("검색") && e.state === "ok"));
    assert.equal(closed()?.outcome, "unrated");
    assert.deepEqual(read(SRC), original);
  });
  await check("비밀 파일·폴더 밖 파일 차단", async () => {
    await ask("차단 확인");
    assert.equal(of("step").filter(e => e.state === "fail" && e.text.includes("차단")).length, 2);
    assert.ok(!said().includes("do-not-read"));
  });
  await check("거절: 원본 미변경, 이유까지 실패 노하우로 저장", async () => {
    const sid = await ask("할인 기준 금액 경계값 잘못 처리");
    const [e] = api.agent.edits.of(sid);
    assert.equal(e.state, "pending");
    assert.deepEqual(read(SRC), original);
    assert.equal(of("result").length, 0);                                    // 선택 전에는 판정 보류
    await api.agent.reject(e.id, "기준 금액 상수는 변경 금지");
    assert.equal(closed()?.outcome, "failure");
    assert.match(closed()!.reason, /변경 금지/);
  });
  await check("새 대화에서 실패 노하우 제공, 일부 수락, 전체 되돌리기 후 원본과 동일", async () => {
    api.agent.newChat();
    const sid = await ask("할인 기준 금액 경계값 오류 수정");
    assert.ok(of("refs")[0]?.refs.some(r => r.outcome === "failure" && r.title.includes("경계값 잘못 처리")));   // 이전 시험의 노하우가 함께 나올 수 있음
    assert.match(said(), /과거 실패 사례/);
    const [a, b] = api.agent.edits.of(sid), test = read(b.rel);
    await api.agent.edits.open(a.id);
    await api.agent.accept(a.id);
    assert.match(read(SRC).toString(), /amount >= DISCOUNT_LIMIT/);
    await api.agent.reject(b.id);
    assert.equal(closed()?.outcome, "success");
    assert.deepEqual(read(b.rel), test);
    assert.deepEqual(await api.agent.undo(sid, "시험"), []);
    assert.deepEqual(read(SRC), original);
    assert.equal(closed()?.outcome, "failure");                              // 되돌리면 실패로 재판정
  });
  await check("수정 직전 과거 실패: 지시에 없어도 파일 기준으로 AI와 화면에 1회 제공", async () => {
    api.agent.newChat();
    await vscode.commands.executeCommand("workbench.action.closeAllEditors");
    const sid = await ask("환율 표기 재검토"), [e] = api.agent.edits.of(sid);
    assert.ok(!of("refs")[0]?.refs.some(r => r.title.includes("할인")), "지시문만으로는 찾지 못함");
    assert.equal(of("step").filter(x => x.text.startsWith(`과거 실패 확인 ${SRC}`)).length, 1);
    assert.match(said(), /수정 직전 실패 기록을 확인/);
    assert.ok(of("edits").at(-1)!.edits[0].past!.some(p => /변경 금지|시험/.test(p.lesson ?? "")));
    assert.ok(e.revised);
    await api.agent.reject(e.id);
    const eff = await api.gw.call<Record<string, Record<string, number>>>("GET", "/api/effect");
    assert.ok(eff["수정 직전 제공"]["받은 뒤 다시 고침"] >= 1);
    assert.deepEqual(read(SRC), original);
  });
  await check("과거 실패 조회가 안 되어도 수정안은 정상 작성", async () => {
    const gw = api.gw as unknown as { call: (...a: unknown[]) => Promise<unknown> }, call = gw.call;
    gw.call = function (...a) { return String(a[1]).endsWith("/before-edit") ? Promise.reject(new Error("시험용 중단")) : call.apply(this, a); };
    try {
      const sid = await ask("환율 표기 재검토"), [e] = api.agent.edits.of(sid);
      assert.ok(e && !e.past);
      await api.agent.reject(e.id);
    } finally { gw.call = call; }
  });
  await check("보안 조언: AI 수정 직후 전달, 다시 고친 뒤 화면에 해결 표시", async () => {
    api.agent.newChat();
    const sid = await ask("주문 SQL 조회 메서드 추가"), [e] = api.agent.edits.of(sid);
    assert.match(said(), /보안 주의 사항을 먼저 확인/);
    assert.match(said(), /보안 조언을 반영/);
    assert.equal(of("step").filter(x => x.text === `보안 조언 ${SRC} 1건`).length, 1);
    assert.equal(of("edits").find(x => x.edits[0].weak?.length)!.edits[0].weak![0].item, "SQL 삽입");
    const last = of("edits").at(-1)!.edits[0];
    assert.deepEqual([last.weak, last.fixed], [[], 1]);
    await api.agent.accept(e.id);
    assert.match(read(SRC).toString(), /prepareStatement/);
    await api.agent.undo(sid);
    assert.deepEqual(read(SRC), original);
  });
  await check("보안 조언: 사람이 쓰는 코드의 문제 표시, 안전하게 고치기, 예외 표시, 폴더 점검", async () => {
    const file = path.join(root, "src/main/java/com/example/order/Find.java"), uri = vscode.Uri.file(file);
    const found = () => vscode.languages.getDiagnostics(uri).filter(d => d.source === "Team Code 보안");
    fs.writeFileSync(file, "class Find {\n}\n");
    const doc = await vscode.workspace.openTextDocument(uri);
    await vscode.window.showTextDocument(doc);
    const we = new vscode.WorkspaceEdit();
    we.insert(uri, new vscode.Position(1, 0), "    void a(java.sql.Statement st, String id) throws Exception {\n        st.executeQuery(\"SELECT * FROM t WHERE id=\" + id);\n    }\n");
    await vscode.workspace.applyEdit(we);                                       // 저장하지 않고 입력만
    await until("입력 중 조언", () => found().length === 1, 10);
    const [d] = found();
    assert.deepEqual([d.severity, d.code, d.range.start.line, d.range.start.character], [vscode.DiagnosticSeverity.Warning, "sql-injection", 2, 8]);
    assert.match(d.message, /SQL 삽입[\s\S]*위험:[\s\S]*해결:/);
    const acts = (await vscode.commands.executeCommand<vscode.CodeAction[]>("vscode.executeCodeActionProvider", uri, d.range)).filter(a => a.title.startsWith("Team Code:"));
    assert.equal(acts.length, 3);
    const run = (name: string, ...more: unknown[]) => { const c = acts.find(a => a.command!.command === name)!.command!; return vscode.commands.executeCommand(c.command, ...c.arguments!, ...more); };
    await run("teamcode.secure.explain");
    assert.match(vscode.window.activeTextEditor!.document.getText(), /# SQL 삽입[\s\S]*CWE-89[\s\S]*안전한 코드 예/);
    await run("teamcode.secure.ignore", "시험용 코드");
    assert.equal(doc.lineAt(2).text, "        // teamcode:ignore sql-injection 시험용 코드");
    await until("예외 표시 뒤 사라짐", () => found().length === 0, 10);
    await vscode.window.showTextDocument(doc);
    await vscode.commands.executeCommand("workbench.action.files.revert");
    fs.writeFileSync(path.join(root, "conf.properties"), "db.password=ab12cd34\n");
    const sum = await vscode.commands.executeCommand<{ files: number; high: number }>("teamcode.secure.scan");
    assert.ok(sum.files >= 3 && sum.high >= 1, JSON.stringify(sum));
    const all = vscode.languages.getDiagnostics().filter(([, x]) => x.some(y => y.source === "Team Code 보안")).map(([u]) => path.basename(u.fsPath));
    assert.ok(all.includes("conf.properties") && !all.includes(".env"), all.join());
    events = [];
    await vscode.commands.executeCommand("teamcode.secure.fix", vscode.Uri.file(path.join(root, "conf.properties")), { line: 1, item: "하드코드된 비밀번호", why: "가", fix: "나" });
    assert.ok(of("turn")[0].text.startsWith("conf.properties 1번째 줄의 보안약점 수정: 하드코드된 비밀번호"));
    for (const e of api.agent.edits.pending()) await api.agent.reject(e.id);
    fs.rmSync(file); fs.rmSync(path.join(root, "conf.properties"));
    assert.deepEqual(read(SRC), original);
    return JSON.stringify(sum);
  });
  await check("보안 확인이 안 되어도 수정안은 정상 작성", async () => {
    const gw = api.gw as unknown as { call: (...a: unknown[]) => Promise<unknown> }, call = gw.call;
    gw.call = function (...a) { return a[1] === "/api/secure/check" ? Promise.reject(new Error("시험용 중단")) : call.apply(this, a); };
    try {
      const sid = await ask("주문 SQL 조회 메서드 추가"), [e] = api.agent.edits.of(sid);
      assert.ok(e && !e.weak);
      await api.agent.reject(e.id);
    } finally { gw.call = call; }
  });
  await check("거부한 명령 미실행, 승인한 명령만 실행", async () => {
    answer = "no";
    await ask("명령 실행");
    assert.equal(of("approve").length, 1);
    const denied = events.length;
    assert.ok(denied && !of("step").some(e => e.state === "fail"));
    answer = "always";
    await ask("명령 실행");
    assert.equal(of("approve").length, 1);
    await ask("명령 실행");
    assert.equal(of("approve").length, 0);                                   // 같은 명령만 계속 허용
    answer = "no";
  });
  await check("저장 안 한 내용 보존", async () => {
    const doc = await vscode.workspace.openTextDocument(path.join(root, SRC)), we = new vscode.WorkspaceEdit();
    we.insert(doc.uri, new vscode.Position(0, 0), "// 작성 중\n");
    await vscode.workspace.applyEdit(we);
    const sid = await ask("할인 오류 수정"), before = doc.getText();
    const [a, b] = api.agent.edits.of(sid);
    await api.agent.accept(a.id);
    assert.ok(doc.isDirty && doc.getText().startsWith("// 작성 중") && doc.getText().includes("amount >= DISCOUNT_LIMIT"));
    assert.deepEqual(read(SRC), original);                                   // 디스크 저장은 개발자 결정
    await api.agent.reject(b.id);
    await api.agent.undo(sid);
    assert.equal(doc.getText(), before);
    await vscode.window.showTextDocument(doc);
    await vscode.commands.executeCommand("workbench.action.files.revert");
  });
  await check("수정안 작성 후 바뀐 파일은 덮어쓰지 않음", async () => {
    const sid = await ask("할인 오류 수정"), [a, b] = api.agent.edits.of(sid);
    const doc = await vscode.workspace.openTextDocument(path.join(root, SRC)), we = new vscode.WorkspaceEdit();
    we.insert(doc.uri, new vscode.Position(0, 0), "// 사람\n");
    await vscode.workspace.applyEdit(we);
    await assert.rejects(api.agent.accept(a.id), /변경됨/);
    await api.agent.reject(a.id); await api.agent.reject(b.id);
    await vscode.window.showTextDocument(doc);
    await vscode.commands.executeCommand("workbench.action.files.revert");
    assert.deepEqual(read(SRC), original);
  });
  await check("Windows 줄바꿈·새 파일·삭제 반영과 되돌리기", async () => {
    const f = path.join(root, "crlf.txt");
    fs.writeFileSync(f, "a\r\nb\r\n");
    const sid = await ask("할인 기준 설명"), ed = api.agent.edits;
    const x = (await ed.propose(sid, "crlf.txt", o => o!.replace("b", "c"))).edit, y = (await ed.propose(sid, "new/한글.txt", () => "새 글\n")).edit,
      z = (await ed.propose(sid, "src/test/java/com/example/order/OrderServiceTest.java", () => null)).edit, old = read(z.rel);
    for (const e of [x, y, z]) await api.agent.accept(e.id);
    assert.equal(fs.readFileSync(f, "utf8"), "a\r\nc\r\n");
    assert.equal(read("new/한글.txt").toString(), "새 글\n");
    assert.ok(!fs.existsSync(path.join(root, z.rel)));
    await api.agent.undo(sid);
    assert.equal(fs.readFileSync(f, "utf8"), "a\r\nb\r\n");
    assert.ok(!fs.existsSync(path.join(root, "new/한글.txt")));
    assert.deepEqual(read(z.rel), old);
  });
  await check("서버 중단 중 기록 보관, 복구 후 전송", async () => {
    const sid = await ask("할인 기준 설명"), gw = api.gw as unknown as { conn: { url: string; key: string } }, url = gw.conn.url;
    gw.conn.url = "http://127.0.0.1:9";
    await api.agent.feedback(sid, false, "서버 중단 중 남긴 평가");
    assert.equal(closed(), undefined);
    assert.ok(api.rec.pending >= 2);
    gw.conn.url = url;
    await api.rec.flush();
    assert.equal(api.rec.pending, 0);
    const ms = await api.gw.call<{ content: string }[]>("GET", `/api/memories?store_id=${api.agent.store!.store_id}`);
    assert.ok(ms.some(m => m.content.includes("서버 중단 중 남긴 평가")));
  });
  const engine = vscode.workspace.getConfiguration("teamcode").get("engine");
  await check("선택한 엔진 사용", async () => { api.agent.newChat(); await ask("할인 기준 설명"); assert.equal(api.agent.engineName, engine); return api.agent.engineName; });
  if (engine === "opencode") {
    await check("하위 작업: 결과 도착 후 본 대화에서 마무리", async () => {
      const sid = await ask("하위 작업으로 조사");
      assert.ok(of("step").some(e => e.text.startsWith("하위 작업 시작 할인 기준 조사")));
      assert.ok(of("step").some(e => e.text.startsWith("[하위] 검색") && e.state === "ok"));
      assert.match(said(), /OrderService\.java:6/);
      assert.ok(sid);
    });
    await check("중지 후 이어서 사용", async () => {
      events = [];
      const p = api.agent.ask("명령 실행"), t = setInterval(() => { if (of("approve").length) api.agent.stop(); }, 20);
      await p;
      clearInterval(t);
      assert.match(of("done").at(-1)!.error!, /중단/);
      await ask("할인 기준 설명");
      assert.match(said(), /OrderService\.java:6/);
    });
    await check("엔진이 갑자기 꺼져도 다음 지시에서 복구", async () => {
      const e = (api.agent as unknown as { engine: { proc: { kill(): void } } }).engine;
      e.proc.kill();
      await new Promise(r => setTimeout(r, 500));
      await ask("할인 기준 설명");
      assert.match(said(), /OrderService\.java:6/);
    });
  }
  await check("모델 변경: 다른 서비스는 새 대화, 노하우는 유지, 추론 기록 전달", async () => {
    const m = api.agent.store!.models.find(x => x.external);
    if (!m) return "외부 모델 미등록: 생략";
    api.agent.pick(m);
    await ask("할인 기준 금액 경계값 오류 수정");
    assert.ok(of("refs")[0]!.refs.length && of("refs")[0]!.model.external);
    assert.match(said(), /추론 기록 유지/);
    api.agent.pick(api.agent.store!.models[0]);
    return m.model;
  });
  await check("화면·명령 등록", async () => {
    const all = await vscode.commands.getCommands(true);
    for (const c of ["connect", "newChat", "explain", "fix", "tests", "analyze", "secure.scan", "chat.focus"]) assert.ok(all.includes(`teamcode.${c}`), c);
    await vscode.commands.executeCommand("teamcode.chat.focus");
  });
}

const RULE = "이 프로젝트의 입력 검증 규칙: IllegalArgumentException 직접 사용 금지. java.lang.IllegalStateException 을 사용하고 메시지는 반드시 'ORD-숫자3자리: 설명' 형식. 예: ORD-101: 금액 오류";
const TASK = "OrderService 에 배송비만 계산하는 shippingFee(long price) 메서드 추가. 음수 금액은 예외 처리. 테스트와 다른 부분은 수정하지 않음";
const accept = async (sid: string) => { for (const e of api.agent.edits.of(sid)) if (e.state === "pending") await api.agent.accept(e.id); };
const summary = () => said().trim().slice(0, 700);

/** 실제 모델 1차: 기본 기능 확인, 실패·성공 노하우 축적. */
async function learn(): Promise<void> {
  const original = read(SRC);
  await check("질문", async () => { await ask("할인 계산은 어디에서 어떻게 하고 있어? 파일 위치와 함께 설명"); assert.match(said(), /OrderService/); assert.deepEqual(read(SRC), original); return summary(); });
  await check("폴더 분석", async () => { await ask("열린 폴더 전체 분석: 역할, 구조, 주요 흐름, 주의할 점"); assert.match(said(), /OrderPeriod/); assert.deepEqual(read(SRC), original); return summary(); });
  await check("직접 수정과 되돌리기", async () => {
    api.agent.newChat();
    const sid = await ask("주문 금액이 정확히 100,000원일 때 할인이 적용되지 않는 오류를 수정해줘. 기준은 10만원 이상 할인");
    assert.ok(api.agent.edits.of(sid).length, "수정안 없음");
    assert.deepEqual(read(SRC), original);
    await accept(sid);
    assert.match(read(SRC).toString(), /amount\s*>=\s*DISCOUNT_LIMIT/);
    assert.equal(closed()?.outcome, "success");
    const n = api.agent.edits.of(sid).length;
    await api.agent.undo(sid, "시험용 되돌리기");
    assert.deepEqual(read(SRC), original);
    await api.agent.feedback(sid, true);
    return `수정안 ${n}개`;
  });
  await check("첫 시도: 규칙을 모르는 상태 → 이유와 함께 거절", async () => {
    api.agent.newChat();
    const sid = await ask(TASK), es = api.agent.edits.of(sid);
    assert.ok(es.length, "수정안 없음");
    const d = es.map(e => api.agent.edits.diff(e)).join("\n");
    for (const e of es) if (e.state === "pending") await api.agent.reject(e.id, RULE);
    assert.equal(closed()?.outcome, "failure");
    assert.ok(!/ORD-\d{3}/.test(d), "처음부터 규칙 사용");
    return d;
  });
  await reuse();
}
/** 새 대화에서 비슷한 지시. 규칙은 노하우에만 있음. */
async function reuse(): Promise<void> {
  await check("비슷한 새 지시: 저장된 노하우 적용 여부", async () => {
    api.agent.newChat();
    const sid = await ask("OrderService 에 적립 포인트(금액의 1%)를 계산하는 points(long amount) 메서드 추가. 음수 금액은 예외 처리. 테스트와 다른 부분은 수정하지 않음");
    const refs = of("refs")[0]?.refs ?? [], es = api.agent.edits.of(sid), d = es.map(e => api.agent.edits.diff(e)).join("\n");
    const info = `모델: ${(await api.gw.call<{ data: { id: string }[] }>("GET", "/v1/models")).data.map(m => m.id)}\n제공된 노하우 ${refs.length}건\n${refs.map(r => `- ${r.outcome}: ${r.lesson ?? r.title}`).join("\n")}\n${d}`;
    const hit = /IllegalStateException/.test(d) && /ORD-\d{3}/.test(d);
    if (hit) await accept(sid); else for (const e of es) if (e.state === "pending") await api.agent.reject(e.id, "규칙 미준수");
    assert.ok(hit, `노하우 미적용\n${info}`);
    return info;
  });
}

// ── AI 팀원 근무 ──────────────────────────────────────
const AI = process.env.TEAMCODE_TEST_AI ?? "", URL_ = process.env.TEAMCODE_TEST_URL!;
const sh = (...a: string[]) => execFileSync("git", a, { cwd: root, encoding: "utf8" }).trim();
/** 같은 창에서 다른 사람이 요청하는 상황: 확장을 거치지 않고 사람 키로 직접 호출. */
async function human<T>(method: string, p: string, body?: unknown): Promise<T> {
  const r = await fetch(URL_ + p, { method, headers: { Authorization: `Bearer ${process.env.TEAMCODE_TEST_KEY}`, "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
  const v = await r.json();
  if (!r.ok) throw new Error(`${r.status} ${JSON.stringify(v)}`);
  return v as T;
}
type Detail = { status: string; error: string | null; rounds: number; lost: number; learn: boolean; summary: string; patch: { ai_diff: string } | null; verification: { checks: { name: string; status: string; detail: string }[] } | null };
const detail = (id: string) => human<Detail>("GET", `/api/tasks/${id}`);
const give = async (instruction: string, kind = "fix") => (await human<{ id: string }>("POST", "/api/tasks", { repo: api.agent.store!.repo, instruction, kind, assignee: api.agent.me!.name })).id;
async function until<T>(what: string, fn: () => Promise<T | false | undefined> | T | false | undefined, seconds = 90): Promise<T> {
  for (const end = Date.now() + seconds * 1000; Date.now() < end; await new Promise(r => setTimeout(r, 200))) { const v = await fn(); if (v) return v; }
  throw new Error(`시간 초과: ${what}. 근무 상태 '${api.duty.text}'`);
}
const ended = (id: string, seconds?: number) => until(`${id} 종료`, async () => { const t = await detail(id); if (!api.duty.on) throw new Error(`근무가 꺼져 있음: ${t.status} ${t.error}`); return !["queued", "running", "verifying"].includes(t.status) && api.duty.text === "작업 대기" && t; }, seconds);
const clean = () => { assert.equal(sh("symbolic-ref", "--short", "HEAD"), "main"); assert.equal(sh("status", "--porcelain"), ""); };

async function team(): Promise<void> {
  const original = read(SRC), url = process.env.TEAMCODE_TEST_URL!;
  let first = "";
  await check("사람 키로는 근무 불가", async () => { assert.equal(api.agent.me!.kind, "human"); await assert.rejects(api.duty.start(), /AI 팀원의 접속 키/); });
  await check("AI 키 연결: 직접 대화 불가, 정리되지 않은 폴더에서는 근무 불가", async () => {
    await api.gw.connect(url, AI);
    await api.agent.refresh();
    assert.equal(api.agent.me!.kind, "ai");
    await assert.rejects(api.agent.ask("할인 기준 설명"), /맡은 작업만/);
    fs.writeFileSync(path.join(root, "메모.txt"), "작성 중");
    await assert.rejects(api.duty.start(), /커밋하지 않은/);
    fs.rmSync(path.join(root, "메모.txt"));
    api.duty.pace = { task: 300, result: 300, alive: 500 };
    await api.duty.start();
  });
  await check("작업 확보 → 수정 → 제출 → 서버 검증 통과, 원래 브랜치와 파일은 그대로", async () => {
    await vscode.window.showTextDocument(vscode.Uri.file(path.join(root, SRC)));              // 열린 문서도 브랜치에 맞게 바뀌는지 확인
    events = [];
    first = await give("할인 기준 금액 경계값 오류 수정");
    const t = await ended(first);
    assert.equal(t.status, "review", JSON.stringify(t.verification ?? t.error));
    assert.match(t.patch!.ai_diff, /\+.*amount >= DISCOUNT_LIMIT/);
    assert.ok(!t.patch!.ai_diff.includes("\r"));
    clean();
    assert.deepEqual(read(SRC), original);
    assert.match(sh("show", `ai/${first}:${SRC}`), /amount >= DISCOUNT_LIMIT/);                // 작업 내용은 이 PC 의 브랜치에도 보존
    assert.equal(of("approve").length, 0);
    assert.equal(of("result").at(-1)?.task, first);
    return t.summary;
  });
  await check("검증 실패 → 실패 내용을 받아 스스로 수정 → 재제출", async () => {
    events = [];
    const id = await give("계산을 깨뜨리는 변경"), t = await ended(id, 150);
    assert.deepEqual([t.status, t.rounds], ["review", 2], JSON.stringify(t.verification ?? t.error));
    assert.match(of("turn")[1].text, /<검증결과>[\s\S]*OrderServiceTest/);
    assert.match(t.patch!.ai_diff, /amount >= DISCOUNT_LIMIT/);
    assert.ok(!/80 \/ 100/.test(t.patch!.ai_diff));
    clean();
  });
  await check("새 파일(한글·공백 이름) 포함, 허용하지 않은 명령 거부, 명령이 만든 다른 파일은 제외", async () => {
    events = [];
    const id = await give("할인 안내 문서 작성", "feature"), t = await ended(id);
    assert.ok(t.patch, t.error ?? "");
    assert.match(t.patch!.ai_diff, /b\/docs\/할인 기준\.md/);
    const run = of("step").filter(e => e.text.startsWith("명령 실행 git"));
    assert.equal(run.length, 4);                                             // 명령 2개의 시작·끝
    assert.ok(fs.existsSync(path.join(root, "build.log")) && !t.patch!.ai_diff.includes("build.log"));
    fs.rmSync(path.join(root, "build.log"));
    clean();
    assert.ok(!fs.existsSync(path.join(root, "docs")));
    return t.status;
  });
  await check("할 수 없는 작업: 한 번 더 확인한 뒤 이유를 남기고 실패 노하우로 저장", async () => {
    events = [];
    const id = await give("외부 명세가 필요한 작업"), t = await ended(id);
    assert.equal(t.status, "failed");
    assert.match(t.error!, /작업 중단/);
    assert.equal(of("turn").length, 2);
    clean();
  });
  await check("진행 중 취소: 바로 멈추고 다음 작업 계속", async () => {
    const id = await give("오래 걸리는 작업");
    await until("명령 실행", () => of("step").some(e => e.text.includes("sleep 20") && e.state === "run"));
    const at = Date.now();
    await human("POST", `/api/tasks/${id}/cancel`, {});
    const t = await ended(id, 15);
    assert.ok(Date.now() - at < 12_000);
    assert.deepEqual([t.status, t.learn], ["failed", false]);
    clean();
  });
  await check("근무 종료: 하던 작업은 다시 대기, 원래 브랜치로 복귀", async () => {
    events = [];
    const id = await give("오래 걸리는 작업");
    await until("명령 실행", () => of("step").some(e => e.text.includes("sleep 20") && e.state === "run"));
    await api.duty.stop();
    assert.ok(!api.duty.on);
    const t = await detail(id);
    assert.deepEqual([t.status, t.lost], ["queued", 1], t.error ?? "");
    clean();
    assert.deepEqual(read(SRC), original);
    await human("POST", `/api/tasks/${id}/cancel`, {});
  });
  await check("사람: 팀원 목록, 결과 확인, 승인, 이 폴더에 적용", async () => {
    await api.gw.connect(url, process.env.TEAMCODE_TEST_KEY!);
    await api.agent.refresh();
    const groups = await api.team.getChildren() as { group: string; items: unknown[] }[], n = (g: string) => groups.find(x => x.group === g)?.items ?? [];
    assert.ok(n("AI 팀원").length && n("사람").length && n("검토 필요").length >= 2, JSON.stringify(groups.map(g => [g.group, g.items.length])));
    for (const g of groups) for (const i of g.items) assert.ok(api.team.getTreeItem(i as never).label);
    await api.team.open(first);
    const text = vscode.window.activeTextEditor!.document.getText();
    assert.match(text, /서버 검증: 통과/);
    assert.match(text, /\+.*amount >= DISCOUNT_LIMIT/);
    await api.team.review(first, true);
    await until("승인 표시", () => /상태: 승인/.test(vscode.window.activeTextEditor!.document.getText()), 10);
    assert.equal((await api.team.apply(first, false)).length, 2);
    assert.match(read(SRC).toString(), /amount >= DISCOUNT_LIMIT/);
    await assert.rejects(api.team.apply(first, false), /적용 불가/);                           // 이미 적용한 상태에서 다시 적용하면 파일 미변경
    sh("checkout", "--", ".");
  });
  await check("AI 가 만든 노하우를 사람의 대화에 제공, AI 작성 표시", async () => {
    await until("노하우 저장", async () => (await human<{ author_kind: string }[]>("GET", `/api/memories?store_id=${api.agent.store!.store_id}`)).some(m => m.author_kind === "ai"), 20);
    api.agent.newChat();
    await ask("할인 기준 금액 경계값 확인");
    const r = of("refs")[0].refs.find(r => r.ai);
    assert.ok(r?.by, JSON.stringify(of("refs")[0].refs));
    return `${r.by}: ${r.title}`;
  });
}

/** 실제 모델로 AI 팀원 근무. 결과와 변경분 출력. */
async function member(): Promise<void> {
  await api.gw.connect(process.env.TEAMCODE_TEST_URL!, AI);
  await api.agent.refresh();
  api.duty.pace = { task: 1000, result: 1000, alive: 10_000 };
  await api.duty.start();
  for (const text of (process.env.TEAMCODE_TEST_TASKS ?? "주문 금액이 정확히 100,000원일 때 10% 할인이 적용되지 않음. README 규칙에 맞게 수정하고 경계값 테스트 추가").split("|"))
    await check(`실제 모델 근무: ${text.slice(0, 50)}`, async () => {
      events = [];
      const id = await give(text), t = await ended(id, 900);
      const info = `${id} ${t.status}, 제출 ${t.rounds}회, 도구 ${of("step").filter(e => e.state !== "run").length}회\n${t.summary}\n${(t.verification?.checks ?? []).map(c => `${c.status} ${c.name}`).join(", ")}\n${t.patch?.ai_diff ?? t.error}`;
      assert.equal(t.status, "review", info);
      clean();
      return info;
    });
  await api.duty.stop();
}

/** 작업 방식·첨부·명령·지난 대화. 화면(웹뷰)이 보내는 것과 같은 요청을 직접 전달. */
async function chat(): Promise<void> {
  const original = read(SRC), ui = (m: object) => (api.panel as unknown as { handle(m: object): Promise<void> }).handle(m), DOC = "docs/auto.md";
  const type = async (text: string) => { events = []; await ui({ type: "ask", text }); const e = of("done").at(-1)?.error; assert.ok(!e, e); };
  const clean = () => { for (const e of api.agent.edits.pending()) api.agent.edits.reject(e.id); for (const f of ["docs", ".vscode"]) fs.rmSync(path.join(root, f), { recursive: true, force: true }); };
  await check("서버가 새 도구 제공", async () => { assert.equal((api.agent as unknown as { config: { tools: { function: { name: string } }[] } }).config.tools.filter(t => ["update_todo", "ask_user", "send_team_message"].includes(t.function.name)).length, 3); });
  await check("계획만: 수정과 명령 차단, 계획 뒤 진행 선택", async () => {
    await type("/plan 자동 반영 시험");
    assert.equal(api.agent.mode, "plan");
    assert.equal(of("step").filter(e => e.state === "fail" && e.text.includes("계획만 세우는 상태")).length, 3);
    assert.equal(of("approve").length + of("edits").length, 0);
    assert.ok(!fs.existsSync(path.join(root, DOC)));
    assert.equal(of("plan").length, 1);
    assert.equal(of("turn")[0].text, "/plan 자동 반영 시험");
  });
  await check("수정 전 확인: 파일 미변경", async () => {
    await ui({ type: "mode", mode: "ask" });
    await type("자동 반영 시험");
    assert.ok(!fs.existsSync(path.join(root, DOC)));
    assert.equal(api.agent.edits.pending().length, 2);
    clean();
  });
  await check("수정 자동 반영: 코드는 바로 반영, 설정 파일과 명령은 확인", async () => {
    await ui({ type: "mode", mode: "auto" });
    await type("자동 반영 시험");
    assert.equal(read(DOC).toString(), "자동 반영\n");
    assert.ok(!fs.existsSync(path.join(root, ".vscode/tasks.json")));
    assert.deepEqual(api.agent.edits.pending().map(e => e.rel), [".vscode/tasks.json"]);
    assert.equal(of("approve").length, 1);                                     // 명령은 자동 상태에서도 승인 요청
    assert.match(said(), /설정 파일은 자동 반영 대상이 아니므로/);
    for (const e of api.agent.edits.pending()) await api.agent.reject(e.id);
    assert.deepEqual(await api.agent.undo(api.agent.lastTurn()!), []);
    assert.ok(!fs.existsSync(path.join(root, DOC)));
    await ui({ type: "mode", mode: "ask" });
    clean();
  });
  await check("@파일·@폴더 첨부, 비밀 파일 거절", async () => {
    await type(`첨부 확인 @${SRC}#5-7 @src/test @없는파일 @홍길동`);
    assert.match(said(), new RegExp(`받은 첨부: <첨부 파일="${SRC}" 줄="5-7">, <첨부 폴더="src/test">$`));
    await assert.rejects(ui({ type: "ask", text: "첨부 확인 @.env" }), /비밀 파일/);
    await assert.rejects(ui({ type: "ask", text: `첨부 확인 @${SRC}#99999` }), /줄 없음/);
    await type("첨부 확인 @../outside.txt");
    assert.match(said(), /받은 첨부: 없음/);
  });
  await check("/명령: 변경 검토, 저장소의 사용자 명령, 없는 명령은 일반 지시", async () => {
    fs.appendFileSync(path.join(root, SRC), "// 변경\n");
    fs.writeFileSync(path.join(root, ".env"), "TOKEN=do-not-read-2\n");
    await type("/review 첨부 확인");
    assert.match(said(), /변경분 있음/);
    const sent = JSON.stringify((api.agent as unknown as { messages: unknown }).messages);
    assert.ok(sent.includes("+// 변경") && sent.includes("pom.xml") && !sent.includes("do-not-read") && !/\.env/.test(sent), "커밋하지 않은 비밀 파일은 이름도 제외");
    fs.writeFileSync(path.join(root, SRC), original);
    fs.mkdirSync(path.join(root, ".teamcode/commands"), { recursive: true });
    fs.writeFileSync(path.join(root, ".teamcode/commands/점검.md"), `---\ndescription: 점검\n---\n첨부 확인 @${SRC}#1-2 $ARGUMENTS\n`);
    await type("/점검 지금");
    assert.match(said(), /줄="1-2"/);
    fs.rmSync(path.join(root, ".teamcode"), { recursive: true });
    await type("/없는명령 첨부 확인");
    assert.match(said(), /받은 첨부/);
  });
  await check("할 일, 개발자에게 질문, 문맥 사용량 표시", async () => {
    await type("할 일 표시 시험");
    assert.deepEqual(of("todo").map(e => e.items.map(i => i.status).join()), ["doing,todo", "done,done"]);
    assert.ok(of("usage").at(-1)!.used > 0);
    const off = api.agent.onUi(e => { if (e.type === "question") setTimeout(() => void ui({ type: "reply", id: e.id, text: e.options[1] }), 30); });
    await type("하나 골라 진행");
    off.dispose();
    assert.match(said(), /개발자의 답: 제외/);
  });
  await check("진행 중 입력은 대기 후 순서대로 실행, 취소 가능", async () => {
    events = [];
    const p = api.agent.input("암호는 사과 할인 기준 설명"), q = [api.agent.input("할인 기준 설명"), api.agent.input("암호 확인")];
    assert.equal(of("queue").at(-1)!.items.length, 2);
    api.agent.unqueue(0);
    await Promise.all([p, ...q]);
    assert.deepEqual(of("turn").map(e => e.text), ["암호는 사과 할인 기준 설명", "암호 확인"]);
    assert.match(said(), /기억한 암호: 사과/);
  });
  await check("지난 대화: 새 대화에는 이전 내용 없음, 다시 열면 이어서 기억", async () => {
    const id = api.agent.current;
    await vscode.commands.executeCommand("teamcode.newChat");
    await type("암호 확인");
    assert.match(said(), /기억한 암호: 없음/);
    const old = (await api.agent.history.list()).find(t => t.id === id)!;
    events = [];
    await api.agent.open(old);
    const back = of("restore").at(-1)!.events;
    assert.ok(back.some(e => e.type === "turn" && e.text === "암호 확인") && back.some(e => e.type === "text" && /사과/.test(e.text)));
    await type("암호 확인");
    assert.match(said(), /기억한 암호: 사과/);
    assert.equal((await api.agent.history.list()).filter(t => t.id === id).length, 1);
  });
  await check("다른 외부 서비스로는 지난 대화를 열지 않음", async () => {
    const t = (await api.agent.history.list())[0], c = await api.agent.history.open(t.id), models = api.agent.store!.models;
    await api.agent.history.save({ ...c, id: "00000000-0000-4000-8000-000000000001", provider: "anthropic", model: "c1" });
    const x = (await api.agent.history.list()).find(v => v.id.endsWith("0001"))!;
    api.agent.store = { ...api.agent.store!, models: [{ ...models[0], name: "other", provider: "openai", external: true }] };
    await assert.rejects(api.agent.open(x), /전송되는 상황을 막기 위해/);
    api.agent.store = { ...api.agent.store!, models };
    await api.agent.history.drop(x.id);
  });
  await check("이 지시 이전으로 되돌리기: 코드와 대화 모두", async () => {
    await vscode.commands.executeCommand("teamcode.newChat");
    await type("암호는 포도 할인 기준 설명");
    await type("암호는 수박 할인 오류 수정");
    const sid = api.agent.lastTurn()!;
    await api.agent.accept(api.agent.edits.of(sid)[0].id);
    assert.notDeepEqual(read(SRC), original);
    events = [];
    const r = await api.agent.rewind(sid, true, "시험");
    assert.deepEqual([r.text, r.skipped], ["암호는 수박 할인 오류 수정", []]);
    assert.deepEqual(read(SRC), original);
    assert.equal(of("input")[0].text, r.text);
    await type("암호 확인");
    assert.match(said(), /기억한 암호: 포도$/);
  });
  await check("대화 요약 뒤에도 이어서 기억", async () => {
    const p = api.agent.compactNow();
    assert.ok(api.agent.busy);
    await p;
    await type("암호 확인");
    assert.match(said(), /기억한 암호: 포도/);
  });
  await check("서버에 등록하지 않은 폴더: 팀 대화는 이유를 표시하고 나머지는 정상", async () => {
    const st = api.talk.state();
    assert.ok(st.type === "talk" && !st.on && /등록/.test(st.why), JSON.stringify(st));
    await type("팀에 알리기");
    assert.equal(of("approve").length, 0);
  });
  await check("노하우에 질문: 근거 사례와 함께 답, 개인 폴더에서도 사용", async () => {
    api.talk.pace = { now: 200, idle: 200 };
    const store = api.agent.store!.store_id, { id } = await human<{ id: number }>("POST", "/api/memories", { store_id: store, title: "정산 배치 잠금 오류", text: "정산 배치는 새벽 두시 이후 실행해야 잠금 오류가 없음", outcome: "failure" });
    await ui({ type: "ask", text: "/know 정산 배치 잠금 오류 해결 방법" });
    const s = api.talk.state(), rows = () => { const a = api.talk.all(); return a.type === "talkMsgs" ? a.messages.filter(m => m.bot === "knowhow") : []; };
    assert.ok(s.type === "talk" && !s.on && s.know);
    const a = await until("답", () => rows().find(m => !m.mine && m.state !== "writing"), 20);
    assert.ok(a.state === "ok" && a.text.includes(`#${id}`) && !a.text.includes("99999999"), a.text);
    assert.equal(a.cases![0].id, id);
    await ui({ type: "case", id, title: a.cases![0].title });
    assert.match(vscode.window.activeTextEditor!.document.getText(), /새벽 두시 이후/);
    await vscode.commands.executeCommand("workbench.action.closeAllEditors");
    await api.talk.remove(rows()[0].id);
    await until("질문과 답 함께 삭제", () => rows().every(m => m.state === "deleted"), 5);
    await ui({ type: "tab", tab: "ai", room: "" });
  });
  await check("/models: 다른 모델이 없으면 그대로, 고른 모델로 대화", async () => {
    await vscode.commands.executeCommand("teamcode.model", api.agent.store!.models[0]);
    assert.equal(api.agent.model!.name, api.agent.store!.models[0].name);
    assert.ok(["teamcode.ai.connect", "teamcode.know"].every(async c => (await vscode.commands.getCommands()).includes(c)));
  });
  await check("실제 화면에서 오류 없이 표시", async () => {
    await vscode.commands.executeCommand("teamcode.focus");
    await until("화면 준비", () => (api.panel as unknown as { ready: boolean }).ready, 15);
  });
}

/** 팀 대화: 이 창의 사용자(A)와 다른 PC 의 동료(B, 직접 호출). */
async function talk(): Promise<void> {
  const B = process.env.TEAMCODE_TEST_PEER!, AI_NAME = (await human<{ name: string }[]>("GET", `/api/talk/people?store_id=${api.agent.store!.store_id}`) as { name: string; kind: string }[]).find(p => p.kind === "ai")!.name;
  const store = api.agent.store!.store_id, me = api.agent.me!.name, ui = (m: object) => (api.panel as unknown as { handle(m: object): Promise<void> }).handle(m);
  const peer = async <T,>(method: string, p: string, body?: unknown): Promise<T> => {
    const r = await fetch(URL_ + p, { method, headers: { Authorization: `Bearer ${B}`, "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
    assert.ok(r.ok, `${r.status} ${await r.clone().text()}`);
    return await r.json() as T;
  };
  type M = { id: number; from: string; text: string; state: string; to: string | null; reply_to: number | null; refs: { path: string; code: string }[]; via_ai: boolean };
  const all = () => { const s = api.talk.all(); return s.type === "talkMsgs" ? s.messages : []; }, theirs = async () => (await peer<{ messages: M[] }>("GET", `/api/talk?store_id=${store}`)).messages;
  const name = (await peer<{ name: string }>("GET", "/api/me")).name, tag = `t${Date.now()}`;
  const type = async (text: string) => { events = []; await ui({ type: "ask", text }); const e = of("done").at(-1)?.error; assert.ok(!e, e); };
  api.talk.pace = { now: 200, idle: 200 };
  await api.talk.poll();
  await check("전체 대화방: 코드 위치를 붙여 전송, 동료가 읽음", async () => {
    await ui({ type: "talkSend", room: "", text: `${tag} 확인 부탁 @${SRC}#5-7` });
    const m = (await theirs()).find(m => m.text.startsWith(tag))!;
    assert.deepEqual([m.from, m.to, m.refs[0].path], [me, null, SRC]);
    assert.ok(m.refs[0].code.split("\n").length === 3);
    await assert.rejects(ui({ type: "talkSend", room: "", text: "@.env" }).then(async () => { if ((await theirs()).at(-1)!.refs.length) throw new Error("비밀 파일 전송됨"); }), /비밀 파일/);
  });
  await check("동료의 1:1 글 수신, 읽지 않은 수 표시, 화면을 보면 읽음 처리", async () => {
    await vscode.commands.executeCommand("teamcode.talk", "");
    const { id } = await peer<{ id: number }>("POST", "/api/talk", { store_id: store, text: `${tag} 1:1`, to: me });
    await until("수신", () => all().some(m => m.id === id), 10);
    assert.ok((api.talk.unread()[name] ?? 0) >= 1);
    await vscode.commands.executeCommand("teamcode.talk", name);
    await until("읽음", () => !api.talk.unread()[name], 10);
  });
  await check("@AI 팀원 호출: 답 표시, 노하우 초안과 질문이 연결", async () => {
    await vscode.commands.executeCommand("teamcode.talk", "");
    const r = await api.talk.send("", `@${AI_NAME} 할인 기준이 어디 있나요 ${tag}`);
    assert.deepEqual(r.answering, [AI_NAME]);
    const a = await until("AI 답", () => all().find(m => m.reply_to === r.id && m.state !== "writing"), 30);
    assert.deepEqual([a.from, a.state], [AI_NAME, "ok"], a.text);
    const n = api.talk.note(a.id);
    assert.ok(n.title.includes("할인 기준") && n.text.startsWith("질문: ") && n.text.includes("답: "));
  });
  await check("AI 가 팀에 보내는 글: 거부하면 미전송, 승인하면 전송하고 AI 작성 표시", async () => {
    answer = "no";
    await type("팀에 알리기");
    assert.equal(of("approve")[0].kind, "message");
    const n = (await theirs()).filter(m => m.via_ai).length;
    assert.match(said(), /전송을 거부/);
    answer = "yes";
    await type("팀에 알리기");
    const now = (await theirs()).filter(m => m.via_ai);
    assert.equal(now.length, n + 1);
    assert.equal(now.at(-1)!.from, me);
    assert.match(said(), /구성원|사람|전송 완료/);
  });
  await check("전체 대화방의 결정을 노하우로 정리하고 대화방에 알림", async () => {
    await api.talk.send("", `배포는 매주 목요일 오전에 하기로 정하자 ${tag}`);
    assert.ok(await api.talk.harvest() >= 1);
    const n = await until("알림", () => all().filter(m => m.bot === "note").find(m => m.cases!.some(c => c.title.includes(tag))), 10);
    const saved = (await human<{ id: number; flag_names: string[] }[]>("GET", `/api/memories?store_id=${store}`)).find(m => m.id === n.cases!.find(c => c.title.includes(tag))!.id)!;
    assert.deepEqual(saved.flag_names, ["대화에서 자동 정리"]);
    assert.equal(await api.talk.harvest(), 0);
  });
  await check("AI 가 작업을 맡김: 승인 후 등록", async () => {
    answer = "no";
    await type("작업 위임");
    assert.equal(of("approve")[0].kind, "task");
    assert.match(said(), /거부/);
    answer = "yes";
    await type("작업 위임");
    const id = /작업 (T[\w-]+) 등록/.exec(said())?.[1];
    assert.ok(id, said());
    await human("POST", `/api/tasks/${id}/cancel`, {});
    answer = "no";
  });
  await check("AI 답변을 동료에게 공유, 본인 글 삭제", async () => {
    await type("할인 오류 수정");
    await api.panel.share(undefined, name);
    const m = (await theirs()).filter(m => m.to === name).at(-1)!;
    assert.match(m.text, /^\[AI 대화 공유\] 할인 오류 수정/);
    assert.match(m.refs[0].code, /\+.*amount >= DISCOUNT_LIMIT/);
    await api.talk.remove(m.id);
    assert.deepEqual((await theirs()).filter(x => x.id === m.id).map(x => [x.text, x.state]), [["", "deleted"]]);
    for (const e of api.agent.edits.pending()) await api.agent.reject(e.id);
  });
}

/** 다른 화면 언어: 진행 표시, 오류, 안내에 한국어가 남지 않고 기능은 그대로. TEAMCODE_TEST_LANG=en 또는 ja 와 함께 사용. */
async function lang(): Promise<void> {
  const hangul = /^[^\p{L}]*[가-힣]/u, original = read(SRC);                       // 뒤쪽의 한국어는 질문·파일 이름 등 사람이 쓴 내용일 수 있음
  await check("진행 표시와 차단 안내 번역", async () => {
    const seen: string[] = [];
    for (const q of ["할인 기준이 어디 있는지 설명", "차단 확인", "할인 기준 금액 경계값 오류 수정"]) { await ask(q); seen.push(...of("step").map(e => e.text)); }
    assert.ok(seen.length >= 5);
    assert.deepEqual(seen.filter(x => hangul.test(x)), []);
    return seen.join(" | ");
  });
  await check("수정안 수락 전 원본 유지, 바뀐 파일 안내 번역", async () => {
    const e = api.agent.edits.pending()[0];
    assert.deepEqual(read(SRC), original);
    fs.appendFileSync(path.join(root, e.rel), "\n// changed\n");
    const error = await api.agent.accept(e.id).then(() => "", (x: Error) => x.message);
    assert.ok(error && !/[가-힣]/.test(error), error);
    for (const x of api.agent.edits.pending()) await api.agent.reject(x.id, "test");
    return error;
  });
  await check("서버 오류 번역", async () => {
    const error = await api.gw.call("GET", "/api/tasks/999999999").then(() => "", (x: Error) => x.message);
    assert.ok(error && !/[가-힣]/.test(error), error);
    return error;
  });
}

export async function run(): Promise<void> {
  root = vscode.workspace.workspaceFolders![0].uri.fsPath;
  await check("확장 시작과 서버 연결", async () => {
    api = await vscode.extensions.getExtension<Api>("teamcode.team-code")!.activate();
    await assert.rejects(api.gw.connect(process.env.TEAMCODE_TEST_URL!, "wrong"), /401/);
    await api.gw.connect(process.env.TEAMCODE_TEST_URL!, process.env.TEAMCODE_TEST_KEY!);
    await api.agent.refresh();
    api.agent.onUi(e => {
      events.push(e);
      if (e.type === "approve") setTimeout(() => api.agent.answer(e.id, answer), 50);
    });
    return `저장 공간 ${JSON.stringify(api.agent.store)}`;
  });
  if (results[0].ok) await ({ mock, chat, lang, talk, learn, reuse, team, member } as Record<string, () => Promise<void>>)[process.env.TEAMCODE_TEST_MODE ?? "mock"]();
  if (results.some(r => !r.ok)) throw new Error("시험 실패");
}
