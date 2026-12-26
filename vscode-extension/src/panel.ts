// 대화창(웹뷰)과 노하우 목록
import { randomBytes } from "node:crypto";
import * as vscode from "vscode";
import { Agent, Mode, MODES } from "./agent";
import { ALIAS, attach, commandPrompt, COMMANDS, ownCommands } from "./attach";
import { SCHEME } from "./edits";
import { Gateway, Memory, Rule } from "./gateway";
import { lang, T, table } from "./i18n";
import { KNOW, Talk } from "./talk";
import { fuzzy, pathMark } from "./text";

type Tab = "ai" | "know" | "team";
export class ChatPanel implements vscode.WebviewViewProvider {
  private view?: vscode.WebviewView;
  private ready = false;
  /** 연결 상태 등 대화와 무관한 표시. 화면을 다시 열 때 마지막 값 전달. */
  private last = new Map<string, unknown>();
  private room = "";
  private tab: Tab = "ai";
  /** 열어 둔 파일과 선택 영역을 함께 전달할지. */
  private useHere = true;
  constructor(private readonly ext: vscode.Uri, private readonly agent: Agent, private readonly talk: Talk) {
    agent.onUi(e => {
      if (["duty", "ai", "store", "model"].includes(e.type)) this.last.set(e.type, e);
      if (e.type === "input" && e.text) void this.openTab("ai", undefined, false);
      this.post(e);
    });
    talk.onChange(e => { this.post(e); this.badge(); });
  }

  resolveWebviewView(v: vscode.WebviewView): void {
    this.view = v;
    this.ready = false;
    v.title = T("대화");
    const media = vscode.Uri.joinPath(this.ext, "media");
    v.webview.options = { enableScripts: true, localResourceRoots: [media] };
    const nonce = randomBytes(16).toString("hex"), at = (f: string) => v.webview.asWebviewUri(vscode.Uri.joinPath(media, f));
    v.webview.html = `<!DOCTYPE html><html lang="${lang}"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src ${v.webview.cspSource}; script-src 'nonce-${nonce}'">
<meta name="viewport" content="width=device-width"><link rel="stylesheet" href="${at("chat.css")}"></head><body>
<header><nav role="tablist"><button role="tab" id="tabAi">AI</button><button role="tab" id="tabKnow">${T("노하우")}<span id="unreadKnow" class="count" hidden></span></button><button role="tab" id="tabTeam">${T("팀")}<span id="unread" class="count" hidden></span></button><span class="gap"></span><button id="usage" hidden></button></nav>
<span id="duty" role="status" hidden></span><span id="status" role="status"></span><span id="ai" role="status" hidden></span></header>
<div id="models" role="group" aria-label="${T("대화할 AI")}" hidden></div><main id="log" aria-live="polite"></main><section id="team" hidden><div id="rooms" role="tablist"></div><div id="msgs" aria-live="polite"></div></section>
<footer><div id="queue"></div><div id="replying" hidden></div><div id="popup" role="listbox" hidden></div><div class="box"><textarea id="input" rows="3" aria-label="${T("지시 입력")}"></textarea>
<div class="tools"><button id="mode" title="${T("작업 방식 변경 (Shift+Tab)")}"></button><button id="model" title="${T("모델 선택")}" hidden></button><button id="at" title="${T("파일·팀원 넣기 (@)")}">@</button><button id="slash" title="${T("명령 (/)")}">/</button><button id="harvest" title="${T("전체 대화방의 새 글에서 결정, 해결 방법, 주의할 점을 찾아 노하우로 저장. 대화가 잠잠해지면 서버가 자동으로도 정리")}" hidden>${T("중요 내용 정리")}</button><span class="gap"></span><button id="send">${T("보내기")}</button></div></div>
<button id="context" title="${T("누르면 함께 전달 여부 변경")}"></button></footer>
<script type="application/json" id="l10n">${JSON.stringify(table()).replace(/</g, "\\u003c")}</script>
<script nonce="${nonce}" src="${at("chat.js")}"></script></body></html>`;
    v.webview.onDidReceiveMessage(m => this.handle(m).catch(e => vscode.window.showErrorMessage(`Team Code: ${(e as Error).message}`)));
    v.onDidDispose(() => { this.view = undefined; this.ready = false; this.talk.watch(undefined); });
    v.onDidChangeVisibility(() => this.watch());
    this.badge();
  }
  private watch(): void { this.talk.watch(!this.view?.visible || this.tab === "ai" ? undefined : this.tab === "know" ? KNOW : this.room); }
  private badge(): void {
    const n = this.talk.count;
    if (this.view) this.view.badge = n ? { value: n, tooltip: T`읽지 않은 팀 대화 ${n}건` } : undefined;
  }

  post(m: unknown): void {
    if (this.ready) void this.view?.webview.postMessage(m);                  // 화면이 없으면 다시 열 때 전체 내용 전달
  }
  context(): void { this.post({ type: "context", text: here().label, on: this.useHere }); }
  async openTab(tab: Tab, room?: string, show = true): Promise<void> {
    if (show) await this.show();
    if (room === KNOW) { tab = "know"; room = undefined; }
    this.tab = tab;
    if (room !== undefined) this.room = room;
    this.post({ type: "tab", tab, room: this.room });
    this.watch();
  }
  /** 입력창에 글 넣기. 파일 위치(@경로#줄)를 넣을 때 사용. */
  async insert(text: string): Promise<void> { await this.show(); this.post({ type: "insert", text }); }
  async show(): Promise<void> { await vscode.commands.executeCommand("teamcode.chat.focus"); }

  async submit(text: string): Promise<void> {
    await this.openTab("ai");
    await this.agent.input(text, here().prompt);
  }
  /** 화면에서 입력한 지시: @파일 내용 첨부 후 실행. */
  async typed(text: string, extra = "", shown = text): Promise<void> {
    const at = await attach(this.agent, text);
    if (this.tab !== "ai") await this.openTab("ai", undefined, false);
    await this.agent.input(text, [this.useHere ? here().prompt : "", at.prompt, extra].filter(Boolean).join("\n\n"), shown);
  }

  async command(name: string, args = ""): Promise<void> {
    const run = (id: string) => vscode.commands.executeCommand(`teamcode.${id}`);
    switch (ALIAS[name] ?? name) {
      case "new": await run("newChat"); return;
      case "history": case "ai": case "compact": await run(name); return;
      case "models": await run("model"); return;
      case "connect": await run("ai.connect"); return;
      case "language": await run("language"); return;
      case "know": if (args) await this.know(args); else await this.openTab("know"); return;
      case "ask": case "auto": this.agent.setMode(name as Mode); return;
      case "plan": this.agent.setMode("plan"); if (!args) return; break;
      case "team": await this.openTab("team", args.replace(/^@/, "") || undefined); return;
      case "share": await this.share(); return;
      case "task": await run("task.new"); return;
      case "note": await run("knowledge.add"); return;
      case "security": await run("secure.scan"); return;
    }
    const p = await commandPrompt(this.agent, name, args);
    if (!p) throw new Error(T`없는 명령: /${name}. / 를 입력하면 목록 표시`);
    await this.typed(p.text, p.extra, `/${name}${args ? ` ${args}` : ""}`);
  }

  /** 노하우에 질문. 답은 노하우 AI, 따로 지정하지 않은 서버에서는 지금 고른 AI 가 정리. */
  async know(text: string): Promise<void> {
    if (this.tab !== "know") await this.openTab("know");
    await this.talk.ask(text, this.agent.model?.name).catch(e => { this.post({ type: "insert", text }); throw e; });
  }

  /** AI 답변 1건을 팀원에게 전달. */
  async share(sid?: string, to?: string): Promise<void> {
    const id = sid ?? this.agent.lastTurn();
    if (!id) throw new Error(T("공유할 AI 답변 없음"));
    const s = this.agent.summary(id), st = this.talk.state();
    if (st.type !== "talk" || !st.on) throw new Error(st.type === "talk" && !st.on ? st.why : T("팀 대화를 사용할 수 없음"));
    const room = to ?? (await vscode.window.showQuickPick([{ label: T("$(organization) 전체 대화방"), v: "" }, ...st.people.filter(p => !p.me).map(p => ({ label: `$(${p.kind === "ai" ? "hubot" : "person"}) ${p.name}`, description: p.external ? T("외부 전송") : "1:1", v: p.name }))],
      { title: T("AI 답변 공유"), placeHolder: T("질문, 답변, 바꾼 내용을 보낼 곳") }))?.v;
    if (room === undefined) return;
    await this.talk.send(room, s.text.slice(0, 12_000), s.diff ? [{ path: T("변경분") + ".diff", start: 1, end: s.diff.split("\n").length, code: s.diff.slice(0, 20_000) }] : []);
    await this.openTab("team", room);
  }

  /** @ 뒤에 입력한 글자로 구성원과 파일 찾기. */
  private async complete(q: string, n: number): Promise<void> {
    const st = this.talk.state(), solo = this.tab === "team" && !!this.room, people = st.type === "talk" && st.on && !solo ? st.people.filter(p => !p.me && p.name.toLowerCase().includes(q.toLowerCase())).slice(0, 8) : [];
    const files = await this.agent.files().catch(() => [] as string[]), dirs = new Set<string>();
    for (const f of files) for (let i = f.indexOf("/"); i > 0 && dirs.size < 5000; i = f.indexOf("/", i + 1)) dirs.add(f.slice(0, i + 1));
    const ai = st.type === "talk" && st.on && "ai".startsWith(q.toLowerCase()) && this.tab === "team" && !solo ? [{ text: "@AI", label: "AI", note: T("서버 AI 에게 질문"), icon: "ai" }] : [];
    this.post({ type: "found", n, items: [...ai, ...people.map(p => ({ text: `@${p.name}`, label: p.name, note: [p.kind === "ai" ? T("AI 팀원") : T("팀원"), p.external ? T("외부 전송") : "", p.about].filter(Boolean).join(" · ").slice(0, 80), icon: p.kind })),
      ...fuzzy([...files, ...dirs], q, 20).map(f => ({ text: pathMark(f), label: f.replace(/\/$/, "").split("/").at(-1)! + (f.endsWith("/") ? "/" : ""), note: f, icon: "file" }))] });
  }

  private async handle(m: { type: string; [k: string]: unknown }): Promise<void> {
    const id = String(m.id ?? ""), sid = String(m.sid ?? "");
    switch (m.type) {
      case "ready":
        this.ready = true;
        for (const e of [...this.last.values(), { type: "restore", events: this.agent.screen() }, this.talk.state(), this.talk.all(), { type: "tab", tab: this.tab, room: this.room }]) this.post(e);
        this.context();
        return;
      case "ask": {
        const text = String(m.text), c = /^\/([\p{L}\p{N}_-]+)(?:\s+([\s\S]*))?$/u.exec(text);
        // 명령 목록에 없는 /경로 등은 일반 지시로 처리
        if (c && [...COMMANDS, ...await ownCommands(this.agent)].some(x => x.name === (ALIAS[c[1]] ?? c[1]))) await this.command(c[1], (c[2] ?? "").trim());
        else await this.typed(text);
        return;
      }
      case "tab": this.tab = m.tab === "team" || m.tab === "know" ? m.tab : "ai"; this.room = String(m.room ?? ""); this.watch(); return;
      case "complete": await this.complete(String(m.q), Number(m.n)); return;
      case "commands": this.post({ type: "commands", items: [...COMMANDS, ...(await ownCommands(this.agent)).map(({ body: _, ...c }) => c)] }); return;
      case "mode": if (String(m.mode) in MODES) this.agent.setMode(m.mode as Mode); return;
      case "here": this.useHere = !this.useHere; this.context(); return;
      case "unqueue": this.agent.unqueue(Number(m.i)); return;
      case "compact": await vscode.commands.executeCommand("teamcode.compact"); return;
      case "reply": this.agent.reply(id, m.text === null ? undefined : String(m.text)); return;
      case "goPlan": this.agent.setMode(m.mode === "auto" ? "auto" : "ask"); await this.agent.input(T("위 계획대로 진행"), "", T("계획대로 진행")); return;
      case "share": await this.share(sid); return;
      case "rewind": {
        const how = await vscode.window.showQuickPick([{ label: T("대화와 코드"), description: T("이 지시부터 반영한 수정도 되돌림. 이유는 실패 노하우로 저장"), v: true }, { label: T("대화만"), description: T("코드는 그대로 유지. 확인하지 않은 수정안은 거절 처리"), v: false }], { title: T("이 지시 이전으로 되돌리기") });
        if (!how) return;
        const reason = how.v ? await why(T("되돌리는 이유")) : "";
        if (reason === undefined) return;
        const r = await this.agent.rewind(sid, how.v, reason);
        if (r.skipped.length) void vscode.window.showWarningMessage(T`반영 후 직접 고친 파일은 유지: ${r.skipped.join(", ")}`);
        return;
      }
      case "talkSend": {
        const text = String(m.text), room = String(m.room ?? "");
        const { refs } = await attach(this.agent, text);
        await this.talk.send(room, text, refs, m.replyTo ? Number(m.replyTo) : undefined).catch(e => { this.post({ type: "insert", text }); throw e; });
        if (this.tab !== "team" || this.room !== room) await this.openTab("team", room);
        return;
      }
      case "know": await this.know(String(m.text)); return;
      case "case": await vscode.commands.executeCommand("teamcode.knowledge.find", Number(m.id), String(m.title)); return;
      case "harvest": {
        const n = await vscode.window.withProgress({ location: vscode.ProgressLocation.Notification, title: T("Team Code: 대화에서 중요한 내용 찾는 중") }, () => this.talk.harvest());
        void vscode.window.showInformationMessage(n ? T`Team Code: 노하우 ${n}건 저장. 노하우 목록의 '확인 필요'에서 확인` : T("Team Code: 새로 저장할 중요한 내용 없음"));
        if (n) await this.agent.refresh();
        return;
      }
      case "talkRemove":
        if (await vscode.window.showWarningMessage(this.talk.get(Number(m.id))?.bot ? T("질문과 답 삭제") : T("이 글을 모두에게서 삭제"), { modal: true }, T("삭제")) === T("삭제")) await this.talk.remove(Number(m.id));
        return;
      case "talkNote": await vscode.commands.executeCommand("teamcode.knowledge.add", this.talk.note(Number(m.id))); return;
      case "talkTask": await vscode.commands.executeCommand("teamcode.task.new", undefined, this.talk.get(Number(m.id))?.text, Number(m.id)); return;
      case "taskOpen": case "taskApprove": case "taskReject": case "taskApply":
        await vscode.commands.executeCommand(`teamcode.task.${m.type.slice(4).toLowerCase()}`, { task: { id: String(m.id) } }); return;
      case "talkAsk": {
        const x = this.talk.get(Number(m.id));
        if (!x) return;
        await this.openTab("ai");
        this.post({ type: "insert", text: T`팀 대화에서 ${x.from} 의 글을 확인하고 답변 초안 작성:\n> ${x.text.slice(0, 4000).split("\n").join("\n> ")}\n${x.refs.map(r => (r.path.endsWith(".diff") ? "" : pathMark(r.path, r.start, r.end))).join(" ")}\n` });
        return;
      }
      case "stop": this.agent.stop(); return;
      case "connect": await vscode.commands.executeCommand("teamcode.connect"); return;
      case "ai": await vscode.commands.executeCommand("teamcode.ai"); return;
      case "model": await vscode.commands.executeCommand("teamcode.model", m.name === undefined ? undefined : this.agent.store?.models.find(x => x.name === m.name)); return;
      case "aiConnect": await vscode.commands.executeCommand("teamcode.ai.connect"); return;
      case "impact": await this.agent.impact(sid); return;
      case "diff": await this.agent.edits.open(id); return;
      case "accept": await this.agent.accept(id); return;
      case "reject": {
        const reason = await why(T("거절 이유"));
        if (reason !== undefined) await this.agent.reject(id, reason);
        return;
      }
      case "acceptAll": for (const e of this.agent.edits.of(sid)) if (e.state === "pending") await this.agent.accept(e.id); return;
      case "rejectAll": {
        const reason = await why(T("전체 거절 이유"));
        if (reason !== undefined) for (const e of this.agent.edits.of(sid)) if (e.state === "pending") await this.agent.reject(e.id, reason);
        return;
      }
      case "undo": {
        const reason = await why(T("되돌리는 이유"));
        if (reason === undefined) return;
        const skipped = await this.agent.undo(sid, reason);
        if (skipped.length) void vscode.window.showWarningMessage(T`반영 후 직접 고친 파일은 유지: ${skipped.join(", ")}`);
        return;
      }
      case "feedback": {
        const note = m.good ? "" : await why(T("잘못된 점"));
        if (note !== undefined) await this.agent.feedback(sid, !!m.good, note);
        return;
      }
      case "approve": this.agent.answer(id, m.answer as "yes" | "always" | "no"); return;
      case "open": {
        const { file } = this.agent.guard().resolve(String(m.path)), line = Math.max(0, Number(m.line ?? 1) - 1);
        await vscode.window.showTextDocument(vscode.Uri.file(file), { selection: new vscode.Range(line, 0, line, 0), preview: true });
        return;
      }
    }
  }
}

const REASONS = [T("요구사항과 다름"), T("팀 규칙·관례와 다름"), T("동작 오류"), T("불필요한 변경 포함"), T("기존 코드 재사용 필요")], NONE = T("이유 없이 진행");
/** 목록에서 고르거나 직접 입력. 취소(Esc)는 undefined. */
export function why(title: string): Promise<string | undefined> {
  const q = vscode.window.createQuickPick();
  const set = (v: string) => { q.items = [...(v ? [{ label: v, description: T("입력한 이유 사용") }] : []), ...REASONS.map(label => ({ label, alwaysShow: true })), { label: NONE, alwaysShow: true }]; };
  Object.assign(q, { title, placeholder: T("이유 선택 또는 직접 입력. 다음 작업의 노하우로 저장"), ignoreFocusOut: true });
  set("");
  return new Promise(ok => {
    q.onDidChangeValue(v => set(v.trim()));
    q.onDidAccept(() => { const l = q.selectedItems[0]?.label ?? ""; ok(l === NONE ? "" : l); q.hide(); });
    q.onDidHide(() => { ok(undefined); q.dispose(); });
    q.show();
  });
}

/** 현재 파일·선택 영역. 비밀 파일과 폴더 밖 파일은 제외. */
let guardOf: () => ReturnType<Agent["guard"]>;
export const setGuard = (g: typeof guardOf): void => { guardOf = g; };
export function here(): { label: string; prompt: string } {
  const ed = vscode.window.activeTextEditor;
  if (ed?.document.uri.scheme === SCHEME) { const p = ed.document.uri.path.slice(1); return { label: T`${p} (비교 화면)`, prompt: T`현재 비교 중인 수정안 파일: ${p}` }; }
  if (!ed || ed.document.uri.scheme !== "file") return { label: "", prompt: "" };
  let rel: string;
  try { rel = guardOf().resolve(ed.document.uri.fsPath).rel; } catch { return { label: "", prompt: "" }; }
  const s = ed.selection;
  if (s.isEmpty) return { label: rel, prompt: T`현재 파일: ${rel}, 커서 ${s.active.line + 1}번째 줄` };
  const range = `${s.start.line + 1}-${s.end.line + 1}`;
  return { label: T`${rel}:${range} 선택`, prompt: T`현재 파일: ${rel}\n선택한 코드 (${range}번째 줄):\n${ed.document.getText(s).slice(0, 12_000)}` };
}

const GROUP = { rule: [T("승인 규칙"), "law"], draft: [T("승인 대기 규칙"), "watch"], flag: [T("확인 필요"), "warning"], success: [T("성공"), "pass"], failure: [T("실패"), "error"] } as const;
export type Node = { memory: Memory } | { rule: Rule } | { group: keyof typeof GROUP; items: Node[] };
export class KnowledgeTree implements vscode.TreeDataProvider<Node> {
  private readonly changed = new vscode.EventEmitter<void>();
  readonly onDidChangeTreeData = this.changed.event;
  constructor(private readonly agent: Agent, private readonly gw: Gateway) {}
  refresh(): void { this.changed.fire(); }
  async getChildren(n?: Node): Promise<Node[]> {
    if (n) return "items" in n ? n.items : [];
    if (!this.agent.store) return [];
    const at = `store_id=${this.agent.store.store_id}`;
    const [all, rules] = await Promise.all([this.gw.call<Memory[]>("GET", `/api/memories?${at}`), this.gw.call<Rule[]>("GET", `/api/rules?${at}`)]);
    const ms = (f: (m: Memory) => boolean) => all.filter(f).map(memory => ({ memory })), rs = (st: string) => rules.filter(r => r.status === st).map(rule => ({ rule }));
    const out: { group: keyof typeof GROUP; items: Node[] }[] = [{ group: "rule", items: rs("active") }, { group: "draft", items: rs("draft") }, { group: "flag", items: ms(m => m.flags.length > 0) },
      { group: "success", items: ms(m => m.outcome === "success" && !m.flags.length) }, { group: "failure", items: ms(m => m.outcome === "failure" && !m.flags.length) }];
    return out.filter(g => g.items.length || g.group === "success" || g.group === "failure");
  }
  getTreeItem(n: Node): vscode.TreeItem {
    if ("group" in n) {
      const [name, icon] = GROUP[n.group];
      const t = new vscode.TreeItem(T`${name} ${n.items.length}건`, vscode.TreeItemCollapsibleState.Expanded);
      t.iconPath = new vscode.ThemeIcon(icon);
      return t;
    }
    if ("rule" in n) {
      const r = n.rule, t = new vscode.TreeItem(r.text);
      t.description = `${r.scope_name}${r.module ? ` ${r.module}` : ""}`;
      t.tooltip = T`${r.text}\n제안 ${r.created_by}${r.approved_by ? T`, 승인 ${r.approved_by}` : ""}`;
      t.contextValue = `rule-${r.status}${r.can_approve ? "-own" : ""}`;
      return t;
    }
    const m = n.memory, t = new vscode.TreeItem(m.title);
    t.description = [m.author_kind === "ai" ? `AI ${m.author ?? ""}`.trim() : "", m.flag_names.join(", "), m.kind === "incident" ? T("결함 대장") : m.kind === "history" ? T("Git 이력") : "", m.used ? T`${m.used}회 참고${m.judged ? T`, 성공 ${m.helped}/${m.judged}` : ""}` : ""].filter(Boolean).join(" · ");
    t.tooltip = m.lesson ?? T("교훈 요약 대기");
    t.contextValue = this.agent.store?.repo ? "memory" : "memory-folder";
    t.command = { command: "teamcode.knowledge.open", title: T("열기"), arguments: [n] };
    return t;
  }
}
