// Secure Coding 조언: 편집 중인 코드를 서버의 규칙으로 확인해 문제 목록과 전구 메뉴로 표시. 파일은 바꾸지 않음
import * as path from "node:path";
import * as vscode from "vscode";
import { Agent } from "./agent";
import { Finding, HttpError } from "./gateway";
import { T } from "./i18n";
import { ignoreComment } from "./text";

const LEVEL = { high: T("높음"), medium: T("보통"), low: T("참고") }, SEVERITY = { high: vscode.DiagnosticSeverity.Warning, medium: vscode.DiagnosticSeverity.Information, low: vscode.DiagnosticSeverity.Hint };
const SOURCE = T("Team Code 보안"), WAIT = 1200, MAX = 600_000, SCAN = 3000;
type Item = vscode.Diagnostic & { finding?: Finding };

export class Secure implements vscode.CodeActionProvider, vscode.Disposable {
  private readonly list = vscode.languages.createDiagnosticCollection("teamcode-secure");
  private readonly timers = new Map<string, NodeJS.Timeout>();
  private readonly scanned = new Set<string>();
  private readonly subs: vscode.Disposable[];
  private failed = false;

  constructor(private readonly agent: Agent, private readonly log: vscode.LogOutputChannel) {
    this.subs = [this.list,
      vscode.languages.registerCodeActionsProvider({ scheme: "file" }, this, { providedCodeActionKinds: [vscode.CodeActionKind.QuickFix] }),
      vscode.workspace.onDidOpenTextDocument(d => this.later(d, 0)),
      vscode.workspace.onDidChangeTextDocument(e => { if (e.contentChanges.length && this.mode === "on") this.later(e.document, WAIT); }),
      vscode.workspace.onDidSaveTextDocument(d => void this.check(d, true)),
      vscode.workspace.onDidCloseTextDocument(d => { this.cancel(d.uri); if (!this.scanned.has(d.uri.toString())) this.list.delete(d.uri); }),
      vscode.workspace.onDidDeleteFiles(e => e.files.forEach(u => this.list.delete(u))),
      vscode.workspace.onDidChangeConfiguration(e => { if (e.affectsConfiguration("teamcode.secure")) this.refresh(); }),
      agent.onUi(e => { if (e.type === "store" && e.store) this.refresh(); })];
  }
  dispose(): void { this.timers.forEach(clearTimeout); this.subs.forEach(s => s.dispose()); }

  private get mode(): string { return vscode.workspace.getConfiguration("teamcode").get<string>("secure", "on"); }

  private refresh(): void {
    if (this.mode === "off" || !this.agent.secure.length) this.list.clear();
    else for (const d of vscode.workspace.textDocuments) this.later(d, 0);
  }
  private cancel(u: vscode.Uri): void { clearTimeout(this.timers.get(u.toString())); this.timers.delete(u.toString()); }
  private later(d: vscode.TextDocument, ms: number): void {
    if (!this.target(d.uri)) return;
    this.cancel(d.uri);
    this.timers.set(d.uri.toString(), setTimeout(() => { this.timers.delete(d.uri.toString()); void this.check(d); }, ms));
  }

  /** 확인 대상이면 표시용 경로. 폴더 밖·비밀 파일은 서버로 보내지 않음. */
  private target(u: vscode.Uri): string {
    const name = path.basename(u.fsPath).toLowerCase();
    if (u.scheme !== "file" || !this.agent.secure.some(s => name.endsWith(s))) return "";
    try { return this.agent.guard().resolve(u.fsPath).rel; } catch { return ""; }
  }

  private async check(d: vscode.TextDocument, saved = false): Promise<void> {
    const rel = this.target(d.uri), text = d.getText(), version = d.version, store = this.agent.store;
    if (!rel || this.mode === "off" || text.length > MAX) return;
    this.cancel(d.uri);
    try {
      // AI 수정안을 반영한 저장은 AI 기록에 이미 포함
      const record = saved && !!store && !this.agent.edits.wrote(d.uri.fsPath, text);
      const found = await this.ask(rel, text, record);
      if (!d.isClosed && d.version === version) this.show(d.uri, found);
      this.failed = false;
    } catch (e) {
      if (!this.failed) this.log.warn(T`보안 확인 생략 ${rel}: ${(e as Error).message}`);
      this.failed = true;                                                // 서버가 꺼진 동안 같은 기록 반복 방지
    }
  }
  private async ask(rel: string, text: string, record = false): Promise<Finding[]> {
    return (await this.agent.gw.call<{ findings: Finding[] }>("POST", "/api/secure/check", { path: rel, text, ...(record ? { store_id: this.agent.store!.store_id, record } : {}) }, 10_000)).findings;
  }

  private show(u: vscode.Uri, found: Finding[]): void {
    this.list.set(u, found.map(f => {
      const d: Item = new vscode.Diagnostic(new vscode.Range(f.line - 1, f.start, f.line - 1, f.end), T`${f.item}${f.note ? ` (${f.note})` : ""}\n위험: ${f.why}\n해결: ${f.fix}`, SEVERITY[f.level]);
      d.source = SOURCE;
      d.code = f.rule;
      d.finding = f;
      return d;
    }));
  }

  provideCodeActions(doc: vscode.TextDocument, range: vscode.Range): vscode.CodeAction[] {
    const out: vscode.CodeAction[] = [];
    for (const d of (this.list.get(doc.uri) ?? []) as readonly Item[]) {
      const f = d.finding;
      if (!f || !d.range.intersection(range)) continue;
      const add = (title: string, command: string) => {
        const a = new vscode.CodeAction(title, vscode.CodeActionKind.QuickFix);
        a.diagnostics = [d];
        a.command = { title, command, arguments: [doc.uri, f] };
        out.push(a);
      };
      if (this.agent.me?.kind !== "ai") add(T`Team Code: 안전하게 고치기 (AI) - ${f.item}`, "teamcode.secure.fix");
      add(T`Team Code: 보안 조언 자세히 - ${f.item}`, "teamcode.secure.explain");
      add(T`Team Code: 예외로 표시 (이유 입력) - ${f.item}`, "teamcode.secure.ignore");
    }
    return out;
  }

  prompt(u: vscode.Uri, f: Finding): string {
    return T`${this.agent.guard().resolve(u.fsPath).rel} ${f.line}번째 줄의 보안약점 수정: ${f.item}\n위험: ${f.why}\n해결: ${f.fix}\n기존 동작은 유지하고 이 약점만 수정`;
  }

  async explain(f: Finding): Promise<void> {
    const code = f.example ? T`\n## 안전한 코드 예\n\n~~~\n${f.example}\n~~~\n` : "";
    const doc = await vscode.workspace.openTextDocument({ language: "markdown", content: T`# ${f.item}\n\n- 수준: ${LEVEL[f.level]}\n- 분류: ${f.cwe ? `CWE-${f.cwe}` : T("현장 규칙")}\n- 규칙 이름: ${f.rule}\n\n## 위험\n\n${f.why}\n\n## 해결\n\n${f.fix}\n${code}\n## 문제가 아닌 경우\n\n전구 메뉴의 '예외로 표시'로 이유를 남기면 다시 표시하지 않음. 이유는 코드에 주석으로 남아 검토자도 확인\n` });
    await vscode.window.showTextDocument(doc, { preview: true });
  }

  async ignore(u: vscode.Uri, f: Finding, why?: string): Promise<void> {
    const doc = await vscode.workspace.openTextDocument(u), version = doc.version;
    why ??= await vscode.window.showInputBox({ title: T`예외로 표시: ${f.item}`, placeHolder: T("문제가 아닌 이유. 예: 파일 중복 확인용이며 보안 목적 아님"), ignoreFocusOut: true,
      validateInput: v => v.trim().length < 4 ? T("이유 4자 이상 입력") : /\*\/|--/.test(v) ? T("'*/' 와 '--' 사용 불가") : undefined });
    if (!why?.trim()) return;
    if (doc.version !== version) throw new Error(T("그 사이 파일이 변경됨. 다시 실행"));
    const we = new vscode.WorkspaceEdit(), line = doc.lineAt(f.line - 1);
    we.insert(u, new vscode.Position(f.line - 1, 0), line.text.slice(0, line.firstNonWhitespaceCharacterIndex) + ignoreComment(u.fsPath, doc.getText(new vscode.Range(0, 0, f.line - 1, 0)), `teamcode:ignore ${f.rule} ${why.trim()}`) + "\n");
    if (!await vscode.workspace.applyEdit(we)) throw new Error(T("파일 수정 실패"));
  }

  /** 폴더 전체 점검. 결과는 '문제' 목록에 표시. 반환: 확인한 파일 수와 수준별 건수. */
  async scan(at?: vscode.Uri): Promise<{ files: number; high: number; medium: number; low: number }> {
    const names = this.agent.secure, sum = { files: 0, high: 0, medium: 0, low: 0 };
    if (!names.length) throw new Error(T("서버 연결 필요. 서버에서 보안 조언을 끈 경우에도 사용 불가"));
    if (at) this.agent.guard().resolve(at.fsPath);
    const stat = at && await vscode.workspace.fs.stat(at);
    const glob = "**/*";
    const all = stat?.type === vscode.FileType.File ? [at!] : await vscode.workspace.findFiles(at ? new vscode.RelativePattern(at, glob) : glob, "**/{node_modules,.git,target,build,dist,out,.gradle,.venv,__pycache__,bin,obj}/**");
    const files = all.filter(u => this.target(u)).sort((a, b) => a.fsPath < b.fsPath ? -1 : 1), todo = files.slice(0, SCAN);
    await vscode.window.withProgress({ location: vscode.ProgressLocation.Notification, title: T("Team Code: 보안 점검"), cancellable: true }, async (p, stop) => {
      const work = async () => {
        for (let u = todo.shift(); u && !stop.isCancellationRequested; u = todo.shift()) {
          const open = vscode.workspace.textDocuments.find(d => d.uri.toString() === u!.toString());
          if (!open && (await vscode.workspace.fs.stat(u)).size > MAX) continue;
          const text = open ? open.getText() : await vscode.workspace.decode(await vscode.workspace.fs.readFile(u), { uri: u });
          let found: Finding[];
          try { found = await this.ask(this.target(u), text); } catch (e) {
            if (e instanceof HttpError && e.status === 422) continue;       // 너무 큰 파일
            throw e;
          }
          this.scanned.add(u.toString());
          this.show(u, found);
          sum.files++;
          for (const f of found) sum[f.level]++;
          p.report({ message: `${sum.files}/${Math.min(files.length, SCAN)} ${this.target(u)}`, increment: 100 / Math.min(files.length, SCAN) });
        }
      };
      await Promise.all([work(), work(), work(), work()]);
    });
    if (files.length > SCAN) void vscode.window.showWarningMessage(T`Team Code: 파일 ${files.length}개 중 ${SCAN}개만 점검. 하위 폴더를 골라 다시 실행`);
    return sum;
  }
}
