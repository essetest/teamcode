// 대화창 화면. 서버·모델이 보낸 글은 모두 textContent 로만 표시
const api = acquireVsCodeApi(), $ = id => document.getElementById(id), log = $("log"), input = $("input");
// 화면 언어: 한국어 원문 → 선택한 언어의 문구. 한국어이거나 번역이 없으면 원문 그대로
const LOCALE = document.documentElement.lang, L10N = JSON.parse($("l10n").textContent);
function T(s, ...v) {
  if (typeof s === "string") return L10N[s] ?? s;
  const text = L10N[s.reduce((a, x, i) => `${a}{${i - 1}}${x}`)];
  return text === undefined ? s.reduce((a, x, i) => a + String(v[i - 1]) + x) : text.replace(/\{(\d+)\}/g, (m, i) => (+i < v.length ? String(v[+i]) : m));
}
const turns = new Map();
let busy = false, connected = false, registered = false;
let tab = "ai", room = "", mode = "ask", talk = { on: false, why: T("서버 연결 필요") }, replying = null, commands = [];
const KNOW = "#knowhow", msgs = new Map(), drafts = { ai: "", know: "", team: "" }, sent = [];
let sentAt = -1;
const MODES = { ask: [T("수정 전 확인"), T("수정안을 보고 수락한 것만 반영")], auto: [T("수정 자동 반영"), T("수정은 바로 반영, 명령은 확인")], plan: [T("계획만"), T("파일을 바꾸지 않고 조사와 계획만")] };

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
const REF = /([\p{L}\p{N}_@.()\-/\\]+\.[A-Za-z]{1,10}):(\d+)(?:-\d+)?/u;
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
  t.work = el("details"); t.work.hidden = true; t.workHead = el("summary", "", T("진행 과정")); t.list = el("ul", "steps"); t.work.append(t.workHead, t.list);
  t.wait = el("div", "note", T("준비 중…")); t.answer = el("div", "answer"); t.asks = el("div"); t.edits = el("div"); t.foot = el("div"); t.next = el("div");
  const back = btn("↩", () => send({ type: "rewind", sid }), "icon back");
  back.title = T("이 지시 이전으로 되돌리기");
  t.todo = el("div");
  t.root.append(el("div", "ask", null, el("span", "", text), back), t.refs, t.work, t.todo, t.answer, t.wait, t.asks, t.edits, t.foot, t.next);
  log.querySelector(".empty")?.remove();
  log.append(t.root);
  turns.set(sid, t);
}
const STATE = { accepted: T("반영함"), rejected: T("거절함"), undone: T("되돌림") };
function showEdits(t, edits, old) {
  t.data = edits;
  t.edits.replaceChildren();
  const wait = old ? [] : edits.filter(e => e.state === "pending"), card = el("div", "card", null, el("strong", "", wait.length ? T`수정안 ${wait.length}개 확인 필요` : T("수정안")));
  for (const e of edits) {
    const a = el("a", "", e.path), go = () => send(old ? { type: "open", path: e.path, line: 1 } : { type: "diff", id: e.id });
    a.tabIndex = 0;
    a.addEventListener("click", go);
    a.addEventListener("keydown", k => { if (k.key === "Enter") go(); });
    const row = el("div", "file", null, a, ` ${e.kind} `, el("span", "add", `+${e.add} `), el("span", "del", `-${e.del}`));
    if (old) row.append(` · ${STATE[e.state] ?? T("반영하지 않음")}`);
    else if (e.state === "pending") row.append(el("div", "row", null, btn(T("비교"), () => send({ type: "diff", id: e.id })), btn(T("수락"), () => send({ type: "accept", id: e.id }), "main"), btn(T("거절"), () => send({ type: "reject", id: e.id }))));
    else row.append(` · ${STATE[e.state]}`);
    if (e.past?.length) row.append(el("details", "past", null, el("summary", "", T`이 파일의 과거 실패 ${e.past.length}건`),
      el("ul", "", null, ...e.past.map(p => el("li", "", `${p.kind === "incident" ? T("과거 결함") : T("실패")} · ${p.title}`, ...(p.lesson ? [el("div", "lesson", p.lesson)] : []))))));
    if (e.weak?.length) row.append(el("details", "weak", null, el("summary", "", T`보안 조언 ${e.weak.length}건`),
      el("ul", "", null, ...e.weak.map(w => el("li", "", T`${{ high: T("높음"), medium: T("보통"), low: T("참고") }[w.level]} · ${w.line}번째 줄 ${w.item}`, el("div", "lesson", w.fix))))));
    if (e.fixed) row.append(el("div", "note", T`보안 조언 ${e.fixed}건은 AI 가 고침`));
    card.append(row);
  }
  if (wait.length > 1) card.append(el("div", "row", null, btn(T("모두 수락"), () => send({ type: "acceptAll", sid: t.sid }), "main"), btn(T("모두 거절"), () => send({ type: "rejectAll", sid: t.sid }))));
  const tail = [];
  if (registered && edits.some(e => e.state !== "rejected")) tail.push(btn(T("변경 영향"), () => send({ type: "impact", sid: t.sid })));
  if (edits.some(e => e.state === "accepted")) tail.push(btn(T("반영한 수정 되돌리기"), () => send({ type: "undo", sid: t.sid })));
  if (tail.length && !old) card.append(el("div", "row", null, ...tail));
  t.edits.append(card);
}
function showResult(t, c, task, old) {
  t.foot.replaceChildren();
  if (task) return t.foot.append(el("div", "note", T`작업 ${task} 의 기록 저장. 성공·실패는 서버 검증과 사람의 검토로 판정`));
  const text = !c ? T("기록 전송 대기. 서버 연결 후 자동 전송") : c.outcome === "success" ? T`성공 노하우로 저장: ${c.reason}` : c.outcome === "failure" ? T`실패 노하우로 저장: ${c.reason}` : T("기록 저장. 평가하면 바로 노하우로 저장, 평가하지 않아도 결정과 해결 방법은 자동 정리");
  t.foot.append(el("div", "note", text));
  if (old) return;
  if (c) t.foot.append(el("div", "row", null, ...(talk.on ? [btn(T("팀에 공유"), () => send({ type: "share", sid: t.sid }))] : []), btn(T("도움됨"), () => send({ type: "feedback", sid: t.sid, good: true })), btn(T("잘못됨"), () => send({ type: "feedback", sid: t.sid, good: false }))));
}

function handle(e) {
  const near = log.scrollHeight - log.scrollTop - log.clientHeight < 80, t = turns.get(e.sid);
  switch (e.type) {
    case "restore": log.replaceChildren(); turns.clear(); empty(); setBusy(false); for (const x of e.events) handle(x); log.scrollTop = log.scrollHeight; return;
    case "mode": mode = e.mode; showMode(); return;
    case "usage": {
      const p = e.max ? Math.min(100, Math.round(e.used / e.max * 100)) : 0, b = $("usage");
      b.hidden = !p; b.textContent = T`문맥 ${p}%`; b.className = p >= 70 ? "bad" : ""; b.title = T`${e.used.toLocaleString()} / ${e.max.toLocaleString()} 토큰. 누르면 대화를 요약해 줄임`;
      return;
    }
    case "queue": $("queue").replaceChildren(...e.items.map((x, i) => { const d = btn("✕", () => send({ type: "unqueue", i }), "icon"); d.title = T("취소"); return el("div", "queued", null, el("span", "", T`다음 지시: ${x}`), d); })); return;
    case "input": if (e.text) { setTab("ai"); input.value = [e.text, input.value].filter(Boolean).join("\n"); grow(); input.focus(); } return;
    case "insert": input.value += (input.value && !/\s$/.test(input.value) && e.text ? " " : "") + e.text; grow(); input.focus(); return;
    case "tab": setTab(e.tab, e.room); return;
    case "talk": talk = e; showRooms(); showAnswerer(); if (!talk.on || !talk.know) showMsgs(); return;
    case "talkMsgs": if (e.reset) msgs.clear(); for (const m of e.messages) msgs.set(m.id, m); showMsgs(); showRooms(); return;
    case "found": if (popup.kind === "@" && e.n === popup.n) showPopup(e.items.map(x => ({ ...x, pick: () => putMark(x.text) }))); return;
    case "commands": commands = e.items; if (popup.kind === "/") suggest(); return;
    case "duty": $("duty").hidden = !e.text; $("duty").textContent = e.text; input.disabled = !!e.text; return;
    case "ai": $("ai").hidden = !e.text; $("ai").replaceChildren(el("span", "bad", e.text), " ", btn(T("AI 연결 설정"), () => send({ type: "ai" }))); return;
    case "context": $("context").textContent = !e.on ? T("열린 파일을 전달하지 않음") : e.text ? T`함께 전달: ${e.text}` : T("함께 전달하는 파일 없음"); $("context").className = e.on ? "" : "off"; return;
    case "reset": log.replaceChildren(); turns.clear(); empty(); setBusy(false); $("usage").hidden = true; return;
    case "store": {
      connected = !!e.store; registered = !!e.store?.repo;
      const s = $("status");
      s.replaceChildren();
      if (e.store) s.append(T`${e.store.label} · 노하우 성공 ${e.store.memories - e.store.failures}건, 실패 ${e.store.failures}건`, e.store.repo ? "" : T(" · 개인 보관"));
      else s.append(el("span", "bad", e.error), " ", btn(T("서버 연결"), () => send({ type: "connect" })));
      return;
    }
    case "model": {
      showModels(e.models ?? [], e.model, e.admin);
      chosen = e;
      showAnswerer();
      return;
    }
    case "turn": for (const x of turns.values()) x.next.replaceChildren(); turn(e.sid, e.text); setBusy(true); break;
    case "refs": {
      if (!t) return;
      const good = e.refs.filter(r => r.outcome === "success").length;
      t.refs.hidden = false;
      t.refs.replaceChildren(el("summary", "", T`참고한 노하우: 승인 규칙 ${e.rules}개, 성공 ${good}건, 실패 ${e.refs.length - good}건 · ${e.model.model}${e.model.external ? T(" (외부)") : ""}`),
        ...(e.omitted ? [el("div", "bad", T`분량 초과로 빠진 규칙 ${e.omitted}개. 관리자에게 규칙 정리 요청`)] : []),
        el("ul", "", null, ...e.refs.map(r => el("li", "", `${r.kind === "incident" ? T("과거 결함") : r.outcome === "success" ? T("성공") : T("실패")} · ${r.title}${r.by || r.ai ? ` · ${r.ai ? "AI " : ""}${r.by ?? ""}` : ""}`, ...(r.lesson ? [el("div", "lesson", r.lesson)] : [])))));
      break;
    }
    case "notice": if (t) { t.wait.hidden = !e.text; t.wait.textContent = `${e.text}…`; } break;
    case "todo": if (t) t.todo.replaceChildren(el("div", "card todo", null, el("strong", "", T`할 일 ${e.items.filter(x => x.status === "done").length}/${e.items.length}`), el("ul", "", null, ...e.items.map(x => el("li", x.status, x.text))))); break;
    case "question": {
      if (!t) return;
      const card = el("div", "card", null, el("strong", "", T("확인 필요")), el("div", "", e.question)), own = el("input"), say = v => send({ type: "reply", id: e.id, text: v });
      own.placeholder = T("직접 입력 후 Enter"); own.setAttribute("aria-label", e.question);
      own.addEventListener("keydown", k => { if (k.key === "Enter" && !k.isComposing && own.value.trim()) say(own.value.trim()); });
      card.append(el("div", "options", null, ...e.options.map(o => btn(o, () => say(o)))), own, el("div", "row", null, btn(T("답하지 않음"), () => say(null))));
      card.dataset.ask = e.id;
      t.asks.append(card);
      t.wait.textContent = T("답변 대기");
      break;
    }
    case "plan": if (t) t.next.append(el("div", "card", null, el("strong", "", T("이 계획대로 진행할까요?")), el("div", "row", null, btn(T("진행 (수정 전 확인)"), () => send({ type: "goPlan", mode: "ask" }), "main"), btn(T("진행 (수정 자동 반영)"), () => send({ type: "goPlan", mode: "auto" })), btn(T("계획 고치기"), () => { input.focus(); })))); break;
    case "thinking": if (t) t.wait.textContent = T`생각하는 중… ${e.chars.toLocaleString()}자`; break;
    case "text": if (!t) return; t.text += e.text; t.wait.textContent = T("작성 중…"); if (!t.timer) t.timer = setTimeout(() => { t.timer = 0; render(t.answer, t.text); }, 60); break;
    case "step": {
      if (!t) return;
      t.work.hidden = false;
      let li = t.steps.get(e.id);
      if (!li) { li = el("li"); t.steps.set(e.id, li); t.list.append(li); }
      li.className = e.state; li.replaceChildren(e.text, ...(e.detail ? [el("details", "", null, el("summary", "", T("출력")), el("pre", "", e.detail))] : []));
      t.workHead.textContent = T`진행 과정 ${t.steps.size}단계`;
      t.wait.textContent = e.state === "run" ? `${e.text}…` : T("생각하는 중…");
      t.list.scrollTop = t.list.scrollHeight;
      break;
    }
    case "approve": {
      if (!t) return;
      const card = el("div", "card", null, el("strong", "", e.kind === "message" ? T("팀원에게 보내기 확인") : e.kind === "task" ? T("작업 맡기기 확인") : T("명령 실행 확인")), el("pre", e.kind ? "wrap" : "", null, el("code", "", e.command)));
      if (e.reason) card.append(el("div", "", e.reason));
      if (e.pending) card.append(el("div", "", T`실행 전에 수정안 ${e.pending}개를 파일에 반영합니다.`));
      const say = answer => () => send({ type: "approve", id: e.id, answer });
      card.append(el("div", "row", null, btn(e.kind === "message" ? T("보내기") : e.kind === "task" ? T("맡기기") : T("실행"), say("yes"), "main"), ...(e.kind ? [] : [btn(T("이 대화에서 계속 허용"), say("always"))]), btn(T("거부"), say("no"))));
      card.dataset.ask = e.id;
      t.asks.append(card);
      t.wait.textContent = T("확인 대기");
      break;
    }
    case "approved": document.querySelector(`[data-ask="${CSS.escape(e.id)}"]`)?.remove(); break;
    case "edits": if (t) showEdits(t, e.edits, e.old); break;
    case "impact": {
      if (!t) return;
      t.impact?.remove();
      t.impact = el("div", "card", null, el("strong", "", T("변경 영향")), el("pre", "", e.text));
      t.edits.after(t.impact);
      break;
    }
    case "done": if (!t) { setBusy(false); return; } if (e.old) t.root.querySelector(".back")?.setAttribute("title", T("이 지시 이전으로 대화 되돌리기")); clearTimeout(t.timer); t.timer = 0; render(t.answer, t.text); t.wait.hidden = true; if (e.error) t.answer.append(el("p", "bad", e.error)); setBusy(false); break;
    case "result": if (t) showResult(t, e.closed, e.task, e.old); break;
  }
  if (near) log.scrollTop = log.scrollHeight;
}
function empty() {
  const eg = [T("이 폴더의 전체 구조와 주요 흐름 분석"), T("현재 파일의 문제점 점검"), T("오류를 찾아 수정하고 테스트까지 추가")];
  log.append(el("div", "empty", null, el("div", "", T("열린 폴더의 코드에 대해 질문하거나 수정을 지시하세요. 파일은 @, 명령은 / 로 찾습니다.")), ...eg.map(x => btn(x, () => { input.value = x; input.focus(); }))));
}
function setBusy(b) { busy = b; showSend(); }
function showSend() {
  const to = tab === "ai" && person(input.value), text = input.value.trim();
  $("send").textContent = to ? T`${to} 에게 보내기` : tab !== "ai" ? T("보내기") : busy ? (text ? T("이어서 지시") : T("중지")) : T("보내기");
  $("send").className = tab === "ai" && busy && !text ? "" : "main";
}
/** 대화할 AI 목록. 누르면 바로 전환. */
function showModels(list, now, admin) {
  const box = $("models");
  box.hidden = !list.length && !admin;
  box.replaceChildren(...list.map(m => {
    const b = btn(m.model, () => m.name !== now?.name && send({ type: "model", name: m.name }), m.external ? "ext" : "");
    b.setAttribute("aria-pressed", m.name === now?.name);
    b.title = `${m.name} · ${m.external ? T`외부 전송: ${m.provider}` : T("내부")}`;
    return b;
  }), ...(admin ? [btn(T("+ AI 추가"), () => send({ type: "aiConnect" }), "plus")] : []));
}
function showMode() { $("mode").textContent = MODES[mode][0]; $("mode").title = T`${MODES[mode][1]}. 변경: Shift+Tab`; $("mode").className = `mode-${mode}`; }

// ── 화면 전환 ─────────────────────────────────────────
function setTab(t, r) {
  if (r !== undefined) { if (r !== room) replying = null; room = r; }
  if (t !== tab) { drafts[tab] = input.value; tab = t; input.value = drafts[t]; }
  $("tabAi").setAttribute("aria-selected", tab === "ai"); $("tabTeam").setAttribute("aria-selected", tab === "team"); $("tabKnow").setAttribute("aria-selected", tab === "know");
  log.hidden = tab !== "ai"; $("team").hidden = tab === "ai"; $("at").hidden = tab === "know";
  for (const id of ["mode", "context", "queue"]) $(id).hidden = tab !== "ai";
  $("usage").classList.toggle("away", tab !== "ai");
  showAnswerer(); $("models").classList.toggle("away", tab !== "ai");
  $("input").placeholder = tab === "ai" ? T("질문 또는 수정할 내용. @ 파일·팀원, / 명령") : tab === "know" ? T("저장된 노하우에 질문. 예: 이 오류를 전에 어떻게 해결했지?") : room ? T`${room} 에게 1:1 보내기` : T("팀 전체에 보내기. @이름 으로 부르기, @AI 는 서버 AI");
  closePopup(); grow(); showReply(); showRooms(); showMsgs(true);
}
let chosen = {};
/** 노하우 화면의 답을 정리할 AI. 관리자가 노하우 AI 를 따로 지정했으면 표시만 하고, 아니면 여기서 선택. */
function showAnswerer() {
  const b = $("model"), fixed = talk.ai, m = fixed || chosen.model;
  b.hidden = !m; b.disabled = !!fixed;
  if (!m) return;
  b.title = fixed ? T("관리자가 지정한 노하우 AI 가 답을 정리") : T`답을 정리할 AI 선택${chosen.engine ? T` · 엔진 ${chosen.engine === "opencode" ? "OpenCode" : T("내장")}` : ""}`;
  const name = m.external ? T`${m.model} · 외부 전송` : m.model;
  b.textContent = fixed ? T`노하우 AI: ${name}` : name;
  b.className = `${m.external ? "ext" : ""}${tab === "know" ? "" : " away"}`;
}
const tell = (t, r) => { setTab(t, r); send({ type: "tab", tab: t, room }); input.focus(); };

// ── 팀 대화 ───────────────────────────────────────────
const roomOf = m => (m.bot === "knowhow" ? KNOW : m.to === null ? "" : m.mine ? m.to : m.from);
function showRooms() {
  const all = talk.unread ?? {}, k = all[KNOW] ?? 0, n = Object.values(all).reduce((a, b) => a + b, 0) - k;
  $("unreadKnow").hidden = !k; $("unreadKnow").textContent = k; $("harvest").hidden = tab !== "team" || !!room || !talk.on || !talk.know;
  $("unread").hidden = !n; $("unread").textContent = n;
  const box = $("rooms");
  box.hidden = !talk.on || tab !== "team";
  if (!talk.on) return;
  const last = {};
  for (const m of msgs.values()) last[roomOf(m)] = m.id;
  const ps = talk.people.filter(p => !p.me).sort((a, b) => (last[b.name] ?? 0) - (last[a.name] ?? 0));
  box.replaceChildren(...[{ name: "", kind: "" }, ...ps].map(p => {
    const b = btn(p.name || T("전체"), () => tell("team", p.name), p.kind), k = talk.unread[p.name];
    b.setAttribute("role", "tab"); b.setAttribute("aria-selected", p.name === room);
    b.title = [p.kind === "ai" ? T("AI 팀원") : "", p.external ? T("외부 전송") : "", p.runner === "mcp" ? T("외부 프로그램: 접속했을 때 답변") : "", p.about].filter(Boolean).join(" · ") || T("이 저장소의 구성원 전체");
    if (k) b.append(el("span", "count", k));
    return b;
  }));
}
function showMsgs(end) {
  if (tab === "ai") return;
  const box = $("msgs"), near = end === true || box.scrollHeight - box.scrollTop - box.clientHeight < 80;
  if (tab === "know") return showKnow(box, near);
  if (!talk.on) return box.replaceChildren(el("div", "empty", talk.why));
  const list = [...msgs.values()].filter(m => roomOf(m) === room).sort((a, b) => a.id - b.id), p = talk.people.find(x => x.name === room);
  box.replaceChildren(...(list.length ? list.map(msgRow) : [el("div", "empty", room ? (p?.kind === "ai" ? T`${room} (AI 팀원)에게 질문하면 저장소의 코드와 노하우를 근거로 답합니다.` : T`${room} 와의 1:1 대화. 두 사람만 볼 수 있습니다.`) : T("이 저장소의 팀 전체 대화방. @이름 으로 사람이나 AI 팀원을, @AI 로 서버 AI 를 부를 수 있습니다."))]));
  if (near) box.scrollTop = box.scrollHeight;
}
/** 노하우 대화: 질문과 근거가 붙은 답. */
function showKnow(box, near) {
  if (!talk.know) return box.replaceChildren(el("div", "empty", connected ? talk.why && !registered ? talk.why : T("이 서버는 노하우 대화를 지원하지 않습니다. 서버를 0.1.8 이상으로 업그레이드하세요.") : T("서버 연결 필요")));
  const list = [...msgs.values()].filter(m => roomOf(m) === KNOW && m.state !== "deleted").sort((a, b) => a.id - b.id), eg = [T("최근에 어떤 노하우가 저장됐어?"), T("이 프로젝트에서 실패했던 방법과 이유"), T("배포할 때 주의할 점")];
  box.replaceChildren(...(list.length ? list.map(msgRow) : [el("div", "empty", null, el("div", "", T("성공하거나 실패한 작업, 팀이 정한 규칙과 결정을 바로 물어보세요. 답에는 근거로 쓴 노하우를 함께 표시합니다. 질문과 답은 본인만 볼 수 있습니다.")), ...eg.map(x => btn(x, () => { input.value = x; grow(); input.focus(); })))]));
  if (near) box.scrollTop = box.scrollHeight;
}
/** 근거로 쓴 노하우. 누르면 전체 기록 열기. */
function caseList(m) {
  const cited = m.cases.filter(c => new RegExp(`#${c.id}(?!\\d)`).test(m.text)), rest = m.cases.filter(c => !cited.includes(c));
  const row = c => { const b = btn("", () => send({ type: "case", id: c.id, title: c.title }), "case"); b.append(el("span", c.outcome === "failure" ? "del" : "add", c.outcome === "failure" ? T("실패") : T("성공")), ` ${c.title} #${c.id}`); b.title = c.lesson || c.title; return b; };
  if (m.bot === "note") return [el("div", "cases", null, ...m.cases.map(row))];
  return [...(cited.length ? [el("div", "cases", null, el("div", "note", T("근거로 쓴 노하우")), ...cited.map(row))] : []),
    ...(rest.length ? [el("details", "", null, el("summary", "", T`${cited.length ? T("함께 찾은") : T("찾은")} 노하우 ${rest.length}건`), el("div", "cases", null, ...rest.map(row)))] : [])];
}
function msgRow(m) {
  const time = new Date(m.created_at), today = time.toDateString() === new Date().toDateString();
  const row = el("article", `msg ${m.mine ? "mine" : ""} ${m.called ? "called" : ""}`), body = el("div", "answer"), q = m.reply_to && msgs.get(m.reply_to);
  row.append(el("div", "by", null, el("b", "", m.bot === "knowhow" && !m.mine ? T("노하우") : m.bot === "note" ? T("자동 정리") : m.from), ...(m.kind === "ai" && (!m.bot || m.bot === "task") ? [el("span", "tag", "AI")] : []), ...(m.via_ai ? [el("span", "tag", T("AI 가 대신 작성"))] : []), el("span", "time", today ? time.toLocaleTimeString(LOCALE, { hour: "2-digit", minute: "2-digit" }) : time.toLocaleString(LOCALE, { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" }))));
  if (q && q.state !== "deleted" && m.bot !== "knowhow") row.append(el("div", "quote", `${q.from}: ${q.text.replace(/\s+/g, " ").slice(0, 80)}`));
  if (m.state === "deleted") { row.append(el("div", "note", T("삭제한 글"))); return row; }
  if (m.state === "writing") { row.append(el("div", "note", T("답변 작성 중…"))); return row; }
  if (m.state === "failed") body.append(el("p", "bad", m.text || T("답하지 못함: 서버가 도중에 중단됨. 다시 질문"))); else render(body, m.bot === "note" ? m.text.split("\n")[0] : m.text);
  row.append(body);
  if (m.cases?.length) row.append(...caseList(m));
  if (m.task) {
    const on = (text, type) => btn(text, () => send({ type, id: m.task })), acts = el("div", "acts on", null, on(T("결과 보기"), "taskOpen"));
    if (m.task_state === "review") acts.append(on(T("승인하기"), "taskApprove"), on(T("반려하기"), "taskReject"));
    if (m.task_state === "approved") acts.append(on(T("내 폴더에 적용"), "taskApply"));
    row.append(acts);
    return row;
  }
  if (m.bot) { row.append(...(m.mine ? [el("div", "acts", null, btn(T("다시 질문"), () => { input.value = m.text; grow(); input.focus(); }), btn(T("삭제"), () => send({ type: "talkRemove", id: m.id })))] : [])); return row; }
  for (const r of m.refs) row.append(el("details", "", null, el("summary", "", r.path.endsWith(".diff") ? T("바꾼 내용") : `${r.path}:${r.start}-${r.end}`), ...(r.path.endsWith(".diff") ? [] : [link(r.path, r.start, T("내 폴더에서 열기"))]), el("pre", "", null, el("code", "", r.code))));
  const go = (text, title, fn) => { const x = btn(text, fn); x.title = title; return x; };
  const act = [go(T("답장"), T("이 글에 답장"), () => { replying = m; showReply(); input.focus(); }), go(T("AI 검토"), T("이 글을 AI 대화로 가져가 답변 초안 만들기"), () => send({ type: "talkAsk", id: m.id })), go(T("노하우"), T("노하우로 저장"), () => send({ type: "talkNote", id: m.id })), go(T("작업"), T("AI 팀원에게 작업으로 맡기기"), () => send({ type: "talkTask", id: m.id }))];
  if (m.mine) act.push(btn(T("삭제"), () => send({ type: "talkRemove", id: m.id })));
  row.append(el("div", "acts", null, ...act));
  return row;
}
function showReply() {
  const b = $("replying");
  b.hidden = tab !== "team" || !replying;
  if (!b.hidden) b.replaceChildren(el("span", "", T`${replying.from} 에게 답장: ${replying.text.replace(/\s+/g, " ").slice(0, 60)}`), btn("✕", () => { replying = null; showReply(); }, "icon"));
}

// ── 입력 도우미: @ 와 / ───────────────────────────────
const popup = { kind: "", n: 0, items: [], at: 0 };
function closePopup() { popup.kind = ""; popup.items = []; $("popup").hidden = true; }
/** 커서 바로 앞에 입력 중인 @글자 또는 맨 앞의 /글자. */
function typing() {
  const before = input.value.slice(0, input.selectionStart), a = before.match(/(?:^|\s)@"?([^\s"@]*)$/), c = before.match(/^\/([\p{L}\p{N}_-]*)$/u);
  return a && tab !== "know" ? { kind: "@", q: a[1], from: before.length - a[0].trimStart().length } : c ? { kind: "/", q: c[1], from: 0 } : null;
}
function suggest() {
  const t = typing();
  if (!t) return closePopup();
  if (popup.kind !== t.kind && t.kind === "/") send({ type: "commands" });
  popup.kind = t.kind;
  if (t.kind === "@") return send({ type: "complete", q: t.q, n: ++popup.n });
  const q = t.q.toLowerCase();
  showPopup(commands.filter(c => c.name.toLowerCase().includes(q) || c.description.toLowerCase().includes(q)).sort((a, b) => b.name.startsWith(q) - a.name.startsWith(q))
    .map(c => ({ label: `/${c.name}`, note: c.description + (c.own ? T(" (저장소 명령)") : ""), icon: "cmd", pick: () => { input.value = `/${c.name}${c.args || c.own ? " " : ""}`; closePopup(); grow(); input.focus(); if (!c.args && !c.own) submit(); } })));
}
function showPopup(items) {
  if (!typing()) return closePopup();
  popup.items = items; popup.at = 0;
  const box = $("popup");
  box.hidden = !items.length;
  box.replaceChildren(...items.map(x => {
    const o = el("div", "option", null, el("span", `ico ${x.icon}`), el("span", "name", x.label), el("span", "about", x.note));
    o.setAttribute("role", "option");
    o.addEventListener("mousedown", e => { e.preventDefault(); x.pick(); });
    return o;
  }));
  mark(0);
}
function mark(i) {
  popup.at = (i + popup.items.length) % Math.max(1, popup.items.length);
  [...$("popup").children].forEach((o, k) => { o.setAttribute("aria-selected", k === popup.at); if (k === popup.at) o.scrollIntoView({ block: "nearest" }); });
}
function putMark(text) {
  const t = typing(), end = input.selectionStart, dir = /\/"?$/.test(text);
  if (!t) return;
  input.value = `${input.value.slice(0, t.from)}${text}${dir ? "" : " "}${input.value.slice(end)}`;
  input.selectionStart = input.selectionEnd = t.from + text.length + (dir ? 0 : 1);
  input.focus(); closePopup(); grow();
  if (dir) suggest();
}
/** AI 대화 입력창에서 맨 앞에 @구성원 을 적으면 그 사람에게 전달. */
function person(text) {
  if (!talk.on || !text.startsWith("@")) return "";
  return talk.people.filter(p => !p.me && text.startsWith(`@${p.name}`) && /^(\s|$)/.test(text.slice(p.name.length + 1))).sort((a, b) => b.name.length - a.name.length)[0]?.name ?? "";
}
function grow() { input.style.height = "auto"; input.style.height = `${Math.min(260, Math.max(56, input.scrollHeight + 2))}px`; showSend(); }

function submit() {
  const text = input.value.trim();
  if (tab === "ai" && !text) return busy ? send({ type: "stop" }) : undefined;
  if (!text) return;
  if (!connected) return send({ type: "connect" });
  const to = tab === "ai" && person(text);
  if (tab !== "ai" && /^\/[\p{L}\p{N}_-]+(\s|$)/u.test(text)) {                       // 명령은 어느 화면에서나 사용
    input.value = ""; closePopup(); grow();
    return send({ type: "ask", text });
  }
  if (tab === "team" && !talk.on || tab === "know" && !talk.know) return;
  if (to && !text.slice(to.length + 1).trim()) return;                      // 이름만 적은 상태
  input.value = ""; sent.push(text); sentAt = -1;
  closePopup();
  if (tab === "know") send({ type: "know", text });
  else if (tab === "team") { send({ type: "talkSend", room, text, replyTo: replying?.id }); replying = null; showReply(); }
  else if (to) send({ type: "talkSend", room: to, text: text.slice(to.length + 1).trim() });
  else send({ type: "ask", text });
  grow();
}
$("send").addEventListener("click", submit);
$("model").addEventListener("click", () => send({ type: "model" }));
$("mode").addEventListener("click", nextMode);
$("usage").addEventListener("click", () => send({ type: "compact" }));
$("context").addEventListener("click", () => send({ type: "here" }));
$("tabAi").addEventListener("click", () => tell("ai"));
$("tabKnow").addEventListener("click", () => tell("know"));
$("harvest").addEventListener("click", () => send({ type: "harvest" }));
$("tabTeam").addEventListener("click", () => tell("team"));
const type = c => { const at = input.selectionStart, v = input.value; if (c === "/" && v) return input.focus(); input.value = v.slice(0, at) + (c === "@" && at && !/\s/.test(v[at - 1]) ? " " : "") + c + v.slice(at); input.selectionStart = input.selectionEnd = input.value.length - (v.length - at); input.focus(); grow(); suggest(); };
$("at").addEventListener("click", () => type("@"));
$("slash").addEventListener("click", () => type("/"));
function nextMode() { const k = Object.keys(MODES); send({ type: "mode", mode: k[(k.indexOf(mode) + 1) % k.length] }); }
input.addEventListener("input", () => { grow(); suggest(); });
input.addEventListener("click", suggest);
input.addEventListener("blur", closePopup);
input.addEventListener("keydown", e => {
  if (e.isComposing) return;                                                // 한글 조합 중
  if (!$("popup").hidden) {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); return mark(popup.at + (e.key === "ArrowDown" ? 1 : -1)); }
    if (e.key === "Tab" && !e.shiftKey || e.key === "Enter" && !e.shiftKey) { e.preventDefault(); return popup.items[popup.at].pick(); }
    if (e.key === "Escape") { e.preventDefault(); return closePopup(); }
  }
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); return submit(); }
  if (e.key === "Tab" && e.shiftKey && tab === "ai") { e.preventDefault(); return nextMode(); }
  if (e.key === "Escape" && busy && tab === "ai") return send({ type: "stop" });
  if (e.key === "ArrowUp" && sent.length && (!input.value || sentAt >= 0) && input.selectionStart === 0 || e.key === "ArrowDown" && sentAt >= 0) {
    e.preventDefault();
    sentAt = e.key === "ArrowUp" ? (sentAt < 0 ? sent.length - 1 : Math.max(0, sentAt - 1)) : sentAt + 1;
    if (sentAt >= sent.length) sentAt = -1;
    input.value = sent[sentAt] ?? ""; grow(); input.selectionStart = input.selectionEnd = 0;
  }
});
window.addEventListener("message", e => handle(e.data));
empty(); showMode(); setTab("ai"); setBusy(false);
send({ type: "ready" });
