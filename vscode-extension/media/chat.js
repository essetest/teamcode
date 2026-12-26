// 대화창 화면. 서버·모델이 보낸 글은 모두 textContent 로만 표시
const api = acquireVsCodeApi(), $ = id => document.getElementById(id), log = $("log"), input = $("input");
const turns = new Map();
let busy = false, connected = false, registered = false;

function el(tag, cls, text, ...kids) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined && text !== null) e.textContent = text;
  e.append(...kids);
  return e;
}
function btn(text, fn, cls = "") {
  const b = el("button", cls, text);
  b.addEventListener("click", fn);
  return b;
}
const send = m => api.postMessage(m);

// ── 글 꾸미기 ─────────────────────────────────────────
const REF = /([\w가-힣@.()\-/\\]+\.[A-Za-z]{1,10}):(\d+)(?:-\d+)?/;
function link(path, line, label) {
  const a = el("a", "", label);
  a.tabIndex = 0;
  const go = () => send({ type: "open", path, line });
  a.addEventListener("click", go);
  a.addEventListener("keydown", e => { if (e.key === "Enter") go(); });
  return a;
}
function inline(parent, text) {
  for (const part of text.split(/(`[^`\n]+`|\*\*[^*\n]+\*\*)/)) {
    if (/^`.+`$/.test(part)) {
      const s = part.slice(1, -1), m = s.match(REF);
      if (m && m[0] === s) parent.append(link(m[1], +m[2], s)); else parent.append(el("code", "", s));
    } else if (/^\*\*.+\*\*$/.test(part)) { const b = el("b"); inline(b, part.slice(2, -2)); parent.append(b); }
    else {
      let rest = part;
      for (let m; (m = rest.match(REF)); rest = rest.slice(m.index + m[0].length)) parent.append(rest.slice(0, m.index), link(m[1], +m[2], m[0]));
      parent.append(rest);
    }
  }
}
function render(box, text) {
  box.replaceChildren();
  const lines = text.split("\n");
  let list = null, table = null;
  for (let i = 0; i < lines.length; i++) {
    const l = lines[i], fence = l.match(/^\s*(```|~~~)/);
    if (fence) {
      const code = [];
      while (++i < lines.length && !lines[i].trim().startsWith(fence[1])) code.push(lines[i]);
      box.append(el("pre", "", null, el("code", "", code.join("\n"))));
      list = table = null;
      continue;
    }
    if (/^\s*\|.*\|\s*$/.test(l)) {
      if (/^[\s|:-]+$/.test(l)) continue;
      const head = !table;
      if (head) { table = el("table"); box.append(table); }
      const tr = el("tr");
      for (const c of l.trim().slice(1, -1).split("|")) { const td = el(head ? "th" : "td"); inline(td, c.trim()); tr.append(td); }
      table.append(tr);
      continue;
    }
    table = null;
    const item = l.match(/^(\s*)([-*•]|\d+[.)])\s+(.*)$/);
    if (item) {
      const tag = /\d/.test(item[2]) ? "OL" : "UL";
      if (!list || list.tagName !== tag) { list = el(tag); if (tag === "OL") list.start = parseInt(item[2]); box.append(list); }
      const li = el("li");
      if (item[1].length > 1) li.style.marginLeft = "14px";
      inline(li, item[3]);
      list.append(li);
      continue;
    }
    if (!l.trim()) { if (!/^\s*([-*•]|\d+[.)])\s/.test(lines[i + 1] ?? "")) list = null; continue; }
    list = null;
    const h = l.match(/^#{1,6}\s+(.*)$/), p = el(h ? "h4" : "p");
    inline(p, h ? h[1] : l);
    box.append(p);
  }
}

// ── 지시 1건 화면 ─────────────────────────────────────
function turn(sid, text) {
  const t = { sid, text: "", steps: new Map(), root: el("section", "turn") };
  t.refs = el("details"); t.refs.hidden = true;
  t.work = el("details"); t.work.hidden = true; t.workHead = el("summary", "", "진행 과정"); t.list = el("ul", "steps"); t.work.append(t.workHead, t.list);
  t.wait = el("div", "note", "준비 중…"); t.answer = el("div", "answer"); t.asks = el("div"); t.edits = el("div"); t.foot = el("div");
  t.root.append(el("div", "ask", text), t.refs, t.work, t.answer, t.wait, t.asks, t.edits, t.foot);
  document.querySelector(".empty")?.remove();
  log.append(t.root);
  turns.set(sid, t);
}
const STATE = { accepted: "반영함", rejected: "거절함", undone: "되돌림" };
function showEdits(t, edits) {
  t.data = edits;
  t.edits.replaceChildren();
  const wait = edits.filter(e => e.state === "pending"), card = el("div", "card", null, el("strong", "", wait.length ? `수정안 ${wait.length}개 확인 필요` : "수정안"));
  for (const e of edits) {
    const a = el("a", "", e.path);
    a.tabIndex = 0;
    a.addEventListener("click", () => send({ type: "diff", id: e.id }));
    a.addEventListener("keydown", k => { if (k.key === "Enter") send({ type: "diff", id: e.id }); });
    const row = el("div", "file", null, a, ` ${e.kind} `, el("span", "add", `+${e.add} `), el("span", "del", `-${e.del}`));
    if (e.state === "pending") row.append(el("div", "row", null, btn("비교", () => send({ type: "diff", id: e.id })), btn("수락", () => send({ type: "accept", id: e.id }), "main"), btn("거절", () => send({ type: "reject", id: e.id }))));
    else row.append(` · ${STATE[e.state]}`);
    if (e.past?.length) row.append(el("details", "past", null, el("summary", "", `이 파일의 과거 실패 ${e.past.length}건`),
      el("ul", "", null, ...e.past.map(p => el("li", "", `${p.kind === "incident" ? "과거 결함" : "실패"} · ${p.title}`, ...(p.lesson ? [el("div", "lesson", p.lesson)] : []))))));
    if (e.weak?.length) row.append(el("details", "weak", null, el("summary", "", `보안 조언 ${e.weak.length}건`),
      el("ul", "", null, ...e.weak.map(w => el("li", "", `${{ high: "높음", medium: "보통", low: "참고" }[w.level]} · ${w.line}번째 줄 ${w.item}`, el("div", "lesson", w.fix))))));
    if (e.fixed) row.append(el("div", "note", `보안 조언 ${e.fixed}건은 AI 가 고침`));
    card.append(row);
  }
  if (wait.length > 1) card.append(el("div", "row", null, btn("모두 수락", () => send({ type: "acceptAll", sid: t.sid }), "main"), btn("모두 거절", () => send({ type: "rejectAll", sid: t.sid }))));
  const tail = [];
  if (registered && edits.some(e => e.state !== "rejected")) tail.push(btn("변경 영향", () => send({ type: "impact", sid: t.sid })));
  if (edits.some(e => e.state === "accepted")) tail.push(btn("반영한 수정 되돌리기", () => send({ type: "undo", sid: t.sid })));
  if (tail.length) card.append(el("div", "row", null, ...tail));
  t.edits.append(card);
}
function showResult(t, c, task) {
  t.foot.replaceChildren();
  if (task) return t.foot.append(el("div", "note", `작업 ${task} 의 기록 저장. 성공·실패는 서버 검증과 사람의 검토로 판정`));
  const text = !c ? "기록 전송 대기. 서버 연결 후 자동 전송" : c.outcome === "success" ? `성공 노하우로 저장: ${c.reason}` : c.outcome === "failure" ? `실패 노하우로 저장: ${c.reason}` : "기록 저장. 평가하면 노하우로 남음";
  t.foot.append(el("div", "note", text));
  if (c) t.foot.append(el("div", "row", null, btn("도움됨", () => send({ type: "feedback", sid: t.sid, good: true })), btn("잘못됨", () => send({ type: "feedback", sid: t.sid, good: false }))));
}

function handle(e) {
  const near = log.scrollHeight - log.scrollTop - log.clientHeight < 80, t = turns.get(e.sid);
  switch (e.type) {
    case "restore": log.replaceChildren(); turns.clear(); empty(); setBusy(false); for (const x of e.events) handle(x); return;
    case "duty": $("duty").hidden = !e.text; $("duty").textContent = e.text; input.disabled = !!e.text; return;
    case "ai": $("ai").hidden = !e.text; $("ai").replaceChildren(el("span", "bad", e.text), " ", btn("AI 연결 설정", () => send({ type: "ai" }))); return;
    case "context": $("context").textContent = e.text ? `함께 전달: ${e.text}` : "함께 전달하는 파일 없음"; return;
    case "reset": log.replaceChildren(); turns.clear(); empty(); setBusy(false); return;
    case "store": {
      connected = !!e.store; registered = !!e.store?.repo;
      const s = $("status");
      s.replaceChildren();
      if (e.store) s.append(`${e.store.label} · 노하우 성공 ${e.store.memories - e.store.failures}건, 실패 ${e.store.failures}건`, e.store.repo ? "" : " · 개인 보관");
      else s.append(el("span", "bad", e.error), " ", btn("서버 연결", () => send({ type: "connect" })));
      return;
    }
    case "model": {
      const b = $("model"), m = e.model;
      b.hidden = !m;
      if (m) { b.title = `모델 선택${e.engine ? ` · 엔진 ${e.engine === "opencode" ? "OpenCode" : "내장"}` : ""}`; b.textContent = m.external ? `${m.model} · 외부 전송` : m.model; b.className = m.external ? "ext" : ""; }
      return;
    }
    case "turn": turn(e.sid, e.text); setBusy(true); break;
    case "refs": {
      const good = e.refs.filter(r => r.outcome === "success").length;
      t.refs.hidden = false;
      t.refs.replaceChildren(el("summary", "", `참고한 노하우: 승인 규칙 ${e.rules}개, 성공 ${good}건, 실패 ${e.refs.length - good}건 · ${e.model.model}${e.model.external ? " (외부)" : ""}`),
        ...(e.omitted ? [el("div", "bad", `분량 초과로 빠진 규칙 ${e.omitted}개. 관리자에게 규칙 정리 요청`)] : []),
        el("ul", "", null, ...e.refs.map(r => el("li", "", `${r.kind === "incident" ? "과거 결함" : r.outcome === "success" ? "성공" : "실패"} · ${r.title}${r.by || r.ai ? ` · ${r.ai ? "AI " : ""}${r.by ?? ""}` : ""}`, ...(r.lesson ? [el("div", "lesson", r.lesson)] : [])))));
      break;
    }
    case "notice": if (t) t.wait.textContent = `${e.text}…`; break;
    case "thinking": if (t) t.wait.textContent = `생각하는 중… ${e.chars.toLocaleString()}자`; break;
    case "text": t.text += e.text; t.wait.textContent = "작성 중…"; if (!t.timer) t.timer = setTimeout(() => { t.timer = 0; render(t.answer, t.text); }, 60); break;
    case "step": {
      t.work.hidden = false;
      let li = t.steps.get(e.id);
      if (!li) { li = el("li"); t.steps.set(e.id, li); t.list.append(li); }
      li.className = e.state; li.textContent = e.text;
      t.workHead.textContent = `진행 과정 ${t.steps.size}단계`;
      t.wait.textContent = e.state === "run" ? `${e.text}…` : "생각하는 중…";
      t.list.scrollTop = t.list.scrollHeight;
      break;
    }
    case "approve": {
      const card = el("div", "card", null, el("strong", "", "명령 실행 확인"), el("pre", "", null, el("code", "", e.command)));
      if (e.reason) card.append(el("div", "", e.reason));
      if (e.pending) card.append(el("div", "", `실행 전에 수정안 ${e.pending}개를 파일에 반영합니다.`));
      const say = answer => () => send({ type: "approve", id: e.id, answer });
      card.append(el("div", "row", null, btn("실행", say("yes"), "main"), btn("이 대화에서 계속 허용", say("always")), btn("거부", say("no"))));
      card.dataset.ask = e.id;
      t.asks.append(card);
      t.wait.textContent = "실행 확인 대기";
      break;
    }
    case "approved": document.querySelector(`[data-ask="${CSS.escape(e.id)}"]`)?.remove(); break;
    case "edits": showEdits(t, e.edits); break;
    case "impact": {
      t.impact?.remove();
      t.impact = el("div", "card", null, el("strong", "", "변경 영향"), el("pre", "", e.text));
      t.edits.after(t.impact);
      break;
    }
    case "done": clearTimeout(t.timer); t.timer = 0; render(t.answer, t.text); t.wait.hidden = true; if (e.error) t.answer.append(el("p", "bad", e.error)); setBusy(false); break;
    case "result": if (t) showResult(t, e.closed, e.task); break;
  }
  if (near) log.scrollTop = log.scrollHeight;
}
function empty() {
  const eg = ["이 폴더의 전체 구조와 주요 흐름 분석", "현재 파일의 문제점 점검", "오류를 찾아 수정하고 테스트까지 추가"];
  log.append(el("div", "empty", null, el("div", "", "열린 폴더의 코드에 대해 질문하거나 수정을 지시하세요."), ...eg.map(x => btn(x, () => { input.value = x; input.focus(); }))));
}
function setBusy(b) { busy = b; $("send").textContent = b ? "중지" : "보내기"; $("send").className = b ? "" : "main"; }
function submit() {
  if (busy) return send({ type: "stop" });
  const text = input.value.trim();
  if (!text) return;
  if (!connected) return send({ type: "connect" });
  input.value = "";
  send({ type: "ask", text });
}
$("send").addEventListener("click", submit);
$("model").addEventListener("click", () => send({ type: "model" }));
input.addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing && !busy) { e.preventDefault(); submit(); } });
window.addEventListener("message", e => handle(e.data));
empty(); setBusy(false);
send({ type: "ready" });
