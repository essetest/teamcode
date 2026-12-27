// 팀원 목록과 AI 팀원에게 맡긴 작업: 맡기기, 결과 확인, 승인·반려, 변경분 적용
import * as vscode from "vscode";
import { Agent } from "./agent";
import { Gateway, Member, Task, TaskDetail } from "./gateway";
import { gitRun } from "./git";
import { lang, T } from "./i18n";
import { here, why } from "./panel";
import { commitMessage } from "./text";

export const TASK = "teamcode-task";
const STATUS: Record<string, [string, string]> = { queued: [T("대기"), "clock"], running: [T("진행 중"), "sync"], verifying: [T("검증 중"), "beaker"], review: [T("검토 필요"), "eye"], approved: [T("승인"), "pass"], rejected: [T("반려"), "circle-slash"], failed: [T("실패"), "error"], open: [T("직접 작업 중"), "edit"] };
const ACTIVE = ["queued", "running", "verifying"];
type Node = { group: string; icon: string; items: Node[]; open?: boolean } | { member: Member } | { task: Task };

export class Team implements vscode.TreeDataProvider<Node>, vscode.TextDocumentContentProvider, vscode.Disposable {
  private readonly changed = new vscode.EventEmitter<void>();
  readonly onDidChangeTreeData = this.changed.event;
  private readonly doc = new vscode.EventEmitter<vscode.Uri>();
  readonly onDidChange = this.doc.event;
  private readonly view: vscode.TreeView<Node>;
  private readonly timer: NodeJS.Timeout;
  /** 내가 맡긴 작업 중 끝나지 않은 것. 상태가 바뀌면 알림. */
  private waiting = new Map<string, string>();

  constructor(private readonly agent: Agent, private readonly gw: Gateway) {
    this.view = vscode.window.createTreeView("teamcode.team", { treeDataProvider: this });
    this.view.title = T("팀원");
    this.timer = setInterval(() => { if (this.view.visible) this.changed.fire(); else if (this.waiting.size) void this.tasks().catch(() => undefined); }, 30_000);
  }
  dispose(): void { clearInterval(this.timer); this.view.dispose(); }
  refresh(): void { this.changed.fire(); }

  // ── 목록 ──────────────────────────────────────────────
  private async tasks(): Promise<Task[]> {
    const all = (await this.gw.call<Task[]>("GET", "/api/tasks")).filter(t => t.assignee && t.repo === this.agent.store?.repo), mine = this.agent.me?.name;
    for (const t of all.filter(t => t.user === mine)) {
      const old = this.waiting.get(t.id);
      if (ACTIVE.includes(t.status)) this.waiting.set(t.id, t.status);
      else if (old) {
        this.waiting.delete(t.id);
        if (t.status === "review" || t.status === "failed") void vscode.window.showInformationMessage(T`Team Code: ${t.assignee} 의 작업 ${STATUS[t.status][0]} · ${t.instruction.slice(0, 60)}`, T("결과 보기"))
          .then(x => x && vscode.commands.executeCommand("teamcode.task.open", { task: t }));
      }
    }
    return all;
  }
  async getChildren(n?: Node): Promise<Node[]> {
    if (n) return "items" in n ? n.items : [];
    if (!this.agent.store?.repo || this.agent.me?.kind !== "human") return [];
    const [ms, ts] = await Promise.all([this.gw.call<Member[]>("GET", "/api/members"), this.tasks()]);
    const here = ms.filter(m => m.active && m.repos.includes(this.agent.store!.repo!)), of = (k: string) => here.filter(m => m.kind === k).map(member => ({ member }));
    const pick = (f: (t: Task) => boolean) => ts.filter(f).slice(0, 30).map(task => ({ task }));
    return [{ group: T("AI 팀원"), icon: "hubot", items: of("ai"), open: true }, { group: T("검토 필요"), icon: "eye", items: pick(t => t.status === "review"), open: true },
      { group: T("진행 중인 작업"), icon: "sync", items: pick(t => ACTIVE.includes(t.status)), open: true }, { group: T("끝난 작업"), icon: "history", items: pick(t => ["approved", "rejected", "failed"].includes(t.status)) },
      { group: T("사람"), icon: "organization", items: of("human") }].filter(g => g.items.length || g.group === T("AI 팀원"));
  }
  getTreeItem(n: Node): vscode.TreeItem {
    if ("group" in n) {
      const t = new vscode.TreeItem(`${n.group} ${n.items.length}`, n.open ? vscode.TreeItemCollapsibleState.Expanded : vscode.TreeItemCollapsibleState.Collapsed);
      t.iconPath = new vscode.ThemeIcon(n.icon);
      return t;
    }
    if ("member" in n) {
      const m = n.member, t = new vscode.TreeItem(m.name), k = m.tasks;
      t.iconPath = new vscode.ThemeIcon(m.kind === "ai" ? "hubot" : "person");
      if (m.kind === "ai") {
        t.description = [m.runner_name, m.external ? T`외부 전송 ${m.provider}` : "", k?.working ? T("작업 중") : "", k?.waiting ? T`대기 ${k.waiting}` : ""].filter(Boolean).join(" · ");
        t.tooltip = [m.about, T`모델 ${m.model ?? T("저장소 기본")}`, T`책임자 ${m.sponsor}`, k && T`승인 ${k.approved}, 반려·실패 ${k.failed}, 만든 노하우 ${m.made}건`, T`마지막 접속 ${m.seen_at ? new Date(m.seen_at).toLocaleString(lang) : T("없음")}`].filter(Boolean).join("\n");
        t.contextValue = "member-ai";
      } else t.description = { reviewer: T("검토자"), admin: T("관리자"), auditor: T("감사") }[m.role] ?? "";
      return t;
    }
    const x = n.task, t = new vscode.TreeItem(x.instruction.split("\n")[0].slice(0, 100)), [name, icon] = STATUS[x.status] ?? [x.status, "question"];
    t.iconPath = new vscode.ThemeIcon(icon);
    t.description = `${x.assignee} · ${name}`;
    t.tooltip = T`${x.id}\n${x.instruction}\n요청 ${x.user}`;
    t.contextValue = `task-${ACTIVE.includes(x.status) ? "active" : x.status}`;
    t.command = { command: "teamcode.task.open", title: T("결과 보기"), arguments: [n] };
    return t;
  }

  // ── 맡기기 ────────────────────────────────────────────
  async assign(draft = "", talk?: number): Promise<string | undefined> {
    const st = this.agent.store;
    if (!st?.repo) throw new Error(T("등록 저장소에서만 사용 가능. 관리자에게 저장소 등록 요청"));
    const ms = (await this.gw.call<Member[]>("GET", "/api/members")).filter(m => m.kind === "ai" && m.active && m.repos.includes(st.repo!));
    const at = here();
    const who = await vscode.window.showQuickPick([...ms.map(m => ({ label: `$(hubot) ${m.name}`, description: [m.runner_name, m.external ? T`외부 전송: ${m.provider}` : T("사내"), T`대기 ${m.tasks!.waiting}`].join(" · "), detail: m.about || undefined, name: m.name })),
      { label: T("$(server) 서버 AI"), description: T("담당 지정 없음"), detail: undefined, name: "" }], { title: T("작업을 맡길 AI 팀원"), matchOnDescription: true });
    if (!who) return;
    const kind = await vscode.window.showQuickPick([{ label: T("결함 수정"), v: "fix" }, { label: T("기능 추가·변경"), v: "feature" }], { title: T("작업 종류") });
    if (!kind) return;
    const text = await vscode.window.showInputBox({ title: T`${who.name || T("서버 AI")} 에게 맡길 작업`, value: draft, prompt: T`기준: 서버에 올라간 ${st.repo} 기본 브랜치. 이 PC 에서 아직 올리지 않은 수정은 미포함${at.label ? T` · 함께 전달: ${at.label}` : ""}`,
      placeHolder: T("예: 주문 금액이 정확히 10만원일 때 할인이 적용되지 않는 오류 수정"), ignoreFocusOut: true, validateInput: v => (v.trim().length < 5 ? T("5자 이상 입력") : undefined) });
    if (!text) return;
    return await this.create(who.name, kind.v, text.trim() + (at.label ? T`\n(요청할 때 열어 둔 위치: ${at.label})` : ""), talk);
  }
  async create(assignee: string, kind: string, instruction: string, talk?: number): Promise<string> {
    const { id } = await this.gw.call<{ id: string }>("POST", "/api/tasks", { repo: this.agent.store!.repo, instruction, kind, assignee: assignee || null, talk_id: talk ?? null });
    this.waiting.set(id, "queued");
    this.refresh();
    void vscode.window.showInformationMessage(T`Team Code: ${assignee || T("서버 AI")} 에게 맡김 (${id}). 진행과 결과는 팀 대화와 팀원 목록에 표시`);
    return id;
  }

  // ── 결과 ──────────────────────────────────────────────
  private uri(id: string): vscode.Uri { return vscode.Uri.from({ scheme: TASK, path: `/${id}.md` }); }
  private detail(id: string): Promise<TaskDetail> { return this.gw.call<TaskDetail>("GET", `/api/tasks/${encodeURIComponent(id)}`); }
  async provideTextDocumentContent(uri: vscode.Uri): Promise<string> { return report(await this.detail(uri.path.slice(1, -3))); }
  async open(id: string): Promise<void> {
    this.doc.fire(this.uri(id));
    await vscode.window.showTextDocument(await vscode.workspace.openTextDocument(this.uri(id)), { preview: true });
  }
  async review(id: string, ok: boolean, given?: string): Promise<void> {
    const reason = given ?? (ok ? "" : await why(T("반려 이유")));
    if (reason === undefined) return;
    await this.gw.call("POST", `/api/tasks/${id}/review`, { decision: ok ? "approve" : "reject", reason });
    this.doc.fire(this.uri(id));
    this.refresh();
  }
  async cancel(id: string): Promise<void> { await this.gw.call("POST", `/api/tasks/${id}/cancel`, {}); this.refresh(); }

  /** 변경분을 이 폴더의 파일에 적용. 커밋은 하지 않으며, 로컬 코드와 맞지 않으면 아무 파일도 바꾸지 않음. */
  async apply(id: string, ask = true): Promise<string[]> {
    const t = await this.detail(id), diff = t.patch?.final_diff ?? t.patch?.ai_diff, root = vscode.workspace.workspaceFolders![0].uri.fsPath;
    if (!diff) throw new Error(T("적용할 변경분 없음"));
    if (/^new (?:file )?mode (?!100644|100755)/m.test(diff)) throw new Error(T("바로가기(링크) 또는 다른 저장소 연결이 포함된 변경분. Git 서버에서 직접 확인 후 반영"));
    const files = await changedFiles(root, diff);
    for (const f of files) this.agent.guard().resolve(f);                                   // 비밀 파일·폴더 밖 차단
    const open = vscode.workspace.textDocuments.filter(d => d.isDirty && files.some(f => d.uri.fsPath.replace(/\\/g, "/").endsWith(`/${f}`)));
    if (open.length) throw new Error(T("적용 대상 파일에 저장하지 않은 내용 있음. 저장 후 다시 시도"));
    if (ask && await vscode.window.showWarningMessage(T`변경분을 이 폴더에 적용 (파일 ${files.length}개)`, { modal: true, detail: files.join("\n") }, T("적용")) !== T("적용")) return [];
    try { await gitRun(root, ["apply", "--check", "--whitespace=nowarn", "-"], diff); } catch (e) { throw new Error(T`이 PC 의 코드와 달라 적용 불가. 최신 코드를 받은 뒤 다시 시도\n${(e as Error).message}`); }
    await gitRun(root, ["apply", "--whitespace=nowarn", "-"], diff);
    if (ask) await commitDraft(t);
    return files;
  }
}

/** 소스 제어의 커밋 메시지 칸이 비어 있으면 제목과 작업 번호를 미리 입력. 작업 번호는 커밋과 노하우를 연결하는 표시. */
async function commitDraft(t: TaskDetail): Promise<void> {
  try {
    const git = (await vscode.extensions.getExtension("vscode.git")?.activate())?.getAPI(1);
    const box = git?.getRepository(vscode.workspace.workspaceFolders![0].uri)?.inputBox;
    if (box && !box.value.trim()) box.value = commitMessage(t.instruction, t.id);
  } catch { /* Git 확장을 끈 경우 직접 입력 */ }
}

/** 실제로 바뀌는 파일 목록. 변경분의 글자가 아니라 Git 이 해석한 결과를 사용해 표시와 적용이 달라지는 경우 방지. */
async function changedFiles(root: string, diff: string): Promise<string[]> {
  const out = (await gitRun(root, ["apply", "--numstat", "-z", "-"], diff)).split("\0").filter(Boolean).map(l => l.split("\t").slice(2).join("\t")).filter(Boolean);
  const moved = [...diff.matchAll(/^(?:rename|copy) (?:from|to) (.+)$/gm)].map(m => m[1].replace(/^"(.*)"$/, "$1"));      // 이름을 바꾸기 전 파일도 포함
  return [...new Set([...out, ...moved])];
}

function report(t: TaskDetail): string {
  const v = t.verification, out = [`# ${t.instruction.split("\n")[0]}`, "", T`- 작업: ${t.id}`, T`- 담당: ${t.assignee}`, T`- 상태: ${STATUS[t.status]?.[0] ?? t.status}${t.rounds > 1 ? T` (제출 ${t.rounds}회)` : ""}`, T`- 기준 커밋: ${t.base_commit ?? "-"}`];
  if (t.error) out.push(T`- 오류: ${t.error}`);
  if (t.instruction.includes("\n")) out.push("", T("## 지시"), t.instruction);
  if (t.summary) out.push("", T("## 담당의 설명"), t.summary);
  if (v) out.push("", T`## 서버 검증: ${v.passed ? T("통과") : T("실패")}`, ...v.checks.map(c => `- ${{ pass: T("통과"), fail: T("실패"), skip: T("생략"), warn: T("확인") }[c.status] ?? c.status} ${c.name}${c.detail ? `: ${c.detail.split("\n")[0].slice(0, 200)}` : ""}`));
  if (t.used.length) out.push("", T("## 참고한 노하우"), ...t.used.map(m => T`- ${m.outcome === "success" ? T("성공") : T("실패")} · ${m.title} (${m.author_kind === "ai" ? "AI" : T("사람")} 작성)`));
  if (t.reviews.length) out.push("", T("## 검토"), ...t.reviews.map(r => `- ${r.user}: ${r.decision === "approve" ? T("승인") : T("반려")}${r.reason ? `, ${r.reason}` : ""}`));
  const diff = t.patch?.final_diff ?? t.patch?.ai_diff;
  if (diff) out.push("", T("## 변경분"), "~~~~diff", diff.trimEnd(), "~~~~");
  return out.join("\n") + "\n";
}
