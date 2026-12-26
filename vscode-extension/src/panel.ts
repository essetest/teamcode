// 대화창(웹뷰)과 노하우 목록
import { randomBytes } from "node:crypto";
import * as vscode from "vscode";
import { Agent, UiEvent } from "./agent";
import { SCHEME } from "./edits";
import { Gateway, Memory, Rule } from "./gateway";

export class ChatPanel implements vscode.WebviewViewProvider {
  private view?: vscode.WebviewView;
  private ready = false;
  private queue: unknown[] = [];
  /** 화면을 다시 열어도 같은 내용 표시. */
  private history: unknown[] = [];
  constructor(private readonly ext: vscode.Uri, private readonly agent: Agent) {
    agent.onUi(e => {
      if (e.type === "reset") this.history = this.history.filter(x => ["duty", "ai", "store", "model"].includes((x as UiEvent).type));
      if (["duty", "ai", "store", "model"].includes(e.type)) this.history = this.history.filter(x => (x as UiEvent).type !== e.type);
      if (e.type !== "thinking") this.history.push(e);
      this.post(e);
    });
  }

  resolveWebviewView(v: vscode.WebviewView): void {
    this.view = v;
    this.ready = false;
    const media = vscode.Uri.joinPath(this.ext, "media");
    v.webview.options = { enableScripts: true, localResourceRoots: [media] };
    const nonce = randomBytes(16).toString("hex"), at = (f: string) => v.webview.asWebviewUri(vscode.Uri.joinPath(media, f));
    v.webview.html = `<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src ${v.webview.cspSource}; script-src 'nonce-${nonce}'">
<meta name="viewport" content="width=device-width"><link rel="stylesheet" href="${at("chat.css")}"></head><body>
<header><span id="duty" role="status" hidden></span><span id="status" role="status"></span><button id="model" title="모델 선택" hidden></button><span id="ai" role="status" hidden></span></header><main id="log" aria-live="polite"></main>
<footer><div id="context"></div><textarea id="input" rows="3" aria-label="지시 입력" placeholder="질문 또는 수정할 내용 입력"></textarea>
<div class="row"><span class="hint">Enter 보내기 · Shift+Enter 줄바꿈</span><button id="send">보내기</button></div></footer>
<script nonce="${nonce}" src="${at("chat.js")}"></script></body></html>`;
    v.webview.onDidReceiveMessage(m => this.handle(m).catch(e => vscode.window.showErrorMessage(`Team Code: ${(e as Error).message}`)));
    v.onDidDispose(() => { this.view = undefined; this.ready = false; });
  }

  post(m: unknown): void {
    if (this.ready) void this.view?.webview.postMessage(m);
    else this.queue.push(m);
  }
  context(): void { this.post({ type: "context", text: here().label }); }
  async show(): Promise<void> { await vscode.commands.executeCommand("teamcode.chat.focus"); }

  async submit(text: string): Promise<void> {
    await this.show();
    await this.agent.ask(text, here().prompt);
  }

  private async handle(m: { type: string; [k: string]: unknown }): Promise<void> {
    const id = String(m.id ?? ""), sid = String(m.sid ?? "");
    switch (m.type) {
      case "ready":
        this.ready = true;
        this.queue = [];
        await this.view?.webview.postMessage({ type: "restore", events: this.history });
        this.context();
        return;
      case "ask": await this.agent.ask(String(m.text), here().prompt); return;
      case "stop": this.agent.stop(); return;
      case "connect": await vscode.commands.executeCommand("teamcode.connect"); return;
      case "ai": await vscode.commands.executeCommand("teamcode.ai"); return;
      case "model": await vscode.commands.executeCommand("teamcode.model"); return;
      case "impact": await this.agent.impact(sid); return;
      case "diff": await this.agent.edits.open(id); return;
      case "accept": await this.agent.accept(id); return;
      case "reject": {
        const reason = await why("거절 이유");
        if (reason !== undefined) await this.agent.reject(id, reason);
        return;
      }
      case "acceptAll": for (const e of this.agent.edits.of(sid)) if (e.state === "pending") await this.agent.accept(e.id); return;
      case "rejectAll": {
        const reason = await why("전체 거절 이유");
        if (reason !== undefined) for (const e of this.agent.edits.of(sid)) if (e.state === "pending") await this.agent.reject(e.id, reason);
        return;
      }
      case "undo": {
        const reason = await why("되돌리는 이유");
        if (reason === undefined) return;
        const skipped = await this.agent.undo(sid, reason);
        if (skipped.length) void vscode.window.showWarningMessage(`반영 후 직접 고친 파일은 유지: ${skipped.join(", ")}`);
        return;
      }
      case "feedback": {
        const note = m.good ? "" : await why("잘못된 점");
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

const REASONS = ["요구사항과 다름", "팀 규칙·관례와 다름", "동작 오류", "불필요한 변경 포함", "기존 코드 재사용 필요"], NONE = "이유 없이 진행";
/** 목록에서 고르거나 직접 입력. 취소(Esc)는 undefined. */
export function why(title: string): Promise<string | undefined> {
  const q = vscode.window.createQuickPick();
  const set = (v: string) => { q.items = [...(v ? [{ label: v, description: "입력한 이유 사용" }] : []), ...REASONS.map(label => ({ label, alwaysShow: true })), { label: NONE, alwaysShow: true }]; };
  Object.assign(q, { title, placeholder: "이유 선택 또는 직접 입력. 다음 작업의 노하우로 저장", ignoreFocusOut: true });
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
  if (ed?.document.uri.scheme === SCHEME) { const p = ed.document.uri.path.slice(1); return { label: `${p} (비교 화면)`, prompt: `현재 비교 중인 수정안 파일: ${p}` }; }
  if (!ed || ed.document.uri.scheme !== "file") return { label: "", prompt: "" };
  let rel: string;
  try { rel = guardOf().resolve(ed.document.uri.fsPath).rel; } catch { return { label: "", prompt: "" }; }
  const s = ed.selection;
  if (s.isEmpty) return { label: rel, prompt: `현재 파일: ${rel}, 커서 ${s.active.line + 1}번째 줄` };
  const range = `${s.start.line + 1}-${s.end.line + 1}`;
  return { label: `${rel}:${range} 선택`, prompt: `현재 파일: ${rel}\n선택한 코드 (${range}번째 줄):\n${ed.document.getText(s).slice(0, 12_000)}` };
}

const GROUP = { rule: ["승인 규칙", "law"], draft: ["승인 대기 규칙", "watch"], flag: ["확인 필요", "warning"], success: ["성공", "pass"], failure: ["실패", "error"] } as const;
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
      const t = new vscode.TreeItem(`${name} ${n.items.length}건`, vscode.TreeItemCollapsibleState.Expanded);
      t.iconPath = new vscode.ThemeIcon(icon);
      return t;
    }
    if ("rule" in n) {
      const r = n.rule, t = new vscode.TreeItem(r.text);
      t.description = `${r.scope_name}${r.module ? ` ${r.module}` : ""}`;
      t.tooltip = `${r.text}\n제안 ${r.created_by}${r.approved_by ? `, 승인 ${r.approved_by}` : ""}`;
      t.contextValue = `rule-${r.status}${r.can_approve ? "-own" : ""}`;
      return t;
    }
    const m = n.memory, t = new vscode.TreeItem(m.title);
    t.description = [m.author_kind === "ai" ? `AI ${m.author ?? ""}`.trim() : "", m.flag_names.join(", "), m.kind === "incident" ? "결함 대장" : m.kind === "history" ? "Git 이력" : "", m.used ? `${m.used}회 참고${m.judged ? `, 성공 ${m.helped}/${m.judged}` : ""}` : ""].filter(Boolean).join(" · ");
    t.tooltip = m.lesson ?? "교훈 요약 대기";
    t.contextValue = this.agent.store?.repo ? "memory" : "memory-folder";
    t.command = { command: "teamcode.knowledge.open", title: "열기", arguments: [n] };
    return t;
  }
}
