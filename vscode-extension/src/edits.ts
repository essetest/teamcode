// 수정안 보관, 비교 화면, 수락·거절, 되돌리기. 수락 전에는 원본 미변경
import * as path from "node:path";
import * as vscode from "vscode";
import { git } from "./git";
import { Finding } from "./gateway";
import { Guard, unify } from "./guard";
import { T } from "./i18n";
import { countLines, lf, unified } from "./text";

export type EditState = "pending" | "accepted" | "rejected" | "undone";
export interface Edit { id: string; sid: string; rel: string; file: string; before: string | null; after: string | null; state: EditState; written?: string | null;
  /** 이 파일의 과거 실패·결함. AI 에게도 전달한 내용. */
  past?: Past[];
  /** 과거 실패를 전달한 뒤 AI 가 수정안을 다시 고침. */
  revised?: boolean;
  /** 이 수정으로 새로 생긴 보안약점과, 조언 뒤 AI 가 해결한 건수. */
  weak?: Finding[]; fixed?: number }
export interface Past { id: number; title: string; lesson: string | null; kind: string }
export interface EditView { id: string; path: string; kind: string; add: number; del: number; state: EditState; past?: Past[]; weak?: Pick<Finding, "item" | "level" | "line" | "fix">[]; fixed?: number }

export const SCHEME = "teamcode-edit";
const MAX = 2_000_000;

export async function readText(file: string): Promise<string | null> {
  const uri = vscode.Uri.file(file);
  try {
    const st = await vscode.workspace.fs.stat(uri);
    if (st.type & vscode.FileType.Directory) throw new Error("폴더는 읽을 수 없음. list_files 사용");
    if (st.size > MAX) throw new Error(`파일 크기 초과 (${Math.round(st.size / 1e6)}MB). search_text 사용`);
  } catch (e) {
    if (e instanceof vscode.FileSystemError && e.code === "FileNotFound") return null;
    throw e;
  }
  return lf((await vscode.workspace.openTextDocument(uri)).getText());    // 편집 중 내용과 파일 인코딩 설정 반영
}

export class Edits implements vscode.TextDocumentContentProvider {
  private list: Edit[] = [];
  private n = 0;
  private readonly changed = new vscode.EventEmitter<Edit[]>();
  readonly onChange = this.changed.event;
  constructor(private readonly guard: () => Guard, private readonly newId: () => string) {}

  provideTextDocumentContent(uri: vscode.Uri): string {
    const q = new URLSearchParams(uri.query), e = this.list.find(x => x.id === q.get("id"));
    return (q.get("side") === "before" ? e?.before : e?.after) ?? "";
  }

  pending(): Edit[] { return this.list.filter(e => e.state === "pending"); }
  of(sid: string): Edit[] { return this.list.filter(e => e.sid === sid); }
  get(id: string): Edit | undefined { return this.list.find(e => e.id === id); }
  diff(e: Edit): string { return unified(e.rel, e.before, e.after); }
  view(e: Edit): EditView {
    return { id: e.id, path: e.rel, kind: e.before === null ? T("새 파일") : e.after === null ? T("삭제") : T("수정"), ...countLines(this.diff(e)), state: e.state, past: e.past,
      weak: e.weak?.map(({ item, level, line, fix }) => ({ item, level, line, fix })), fixed: e.fixed };
  }

  weak(e: Edit, now: Finding[]): void {
    const left = new Set(now.map(f => f.fp));
    e.fixed = (e.fixed ?? 0) + (e.weak ?? []).filter(f => !left.has(f.fp)).length;
    e.weak = now;
    this.changed.fire([e]);
  }
  /** 이 내용이 AI 수정안을 그대로 저장한 것인지. */
  wrote(file: string, text: string): boolean { return this.list.some(e => e.file === unify(file) && e.after === lf(text)); }

  attach(e: Edit, past: Past[]): void { e.past = past; this.changed.fire([e]); }

  /** 수정안을 반영했다고 가정한 현재 내용. */
  async current(input: string): Promise<{ file: string; rel: string; text: string | null }> {
    const { file, rel } = this.guard().resolve(input);
    const p = this.pending().find(e => e.file === file);
    return { file, rel, text: p ? p.after : await readText(file) };
  }

  /** 반환: 후속 지시로 대체된 이전 수정안. */
  async propose(sid: string, input: string, make: (old: string | null) => string | null): Promise<{ edit: Edit; replaced?: Edit }> {
    if (!vscode.workspace.isTrusted) throw new Error(T("신뢰하지 않은 폴더: 수정 차단"));
    const cur = await this.current(input), after = make(cur.text);
    if (after === cur.text) throw new Error(T("변경 내용 없음"));
    const old = this.pending().find(e => e.file === cur.file);
    if (old && old.sid === sid) {
      old.after = after;
      if (old.past?.length) old.revised = true;
      if (old.after === old.before) this.list = this.list.filter(e => e !== old);        // 원상 복구된 수정안 제거
      this.changed.fire([old]);
      return { edit: old };
    }
    const edit: Edit = { id: `${this.newId()}-${++this.n}`, sid, rel: cur.rel, file: cur.file, before: old ? old.before : cur.text, after, state: "pending" };
    if (old) old.state = "rejected";
    this.list.push(edit);
    this.changed.fire(old ? [old, edit] : [edit]);
    return { edit, replaced: old };
  }

  async open(id: string): Promise<void> {
    const e = this.get(id);
    if (!e) return;
    const u = (side: string) => vscode.Uri.from({ scheme: SCHEME, path: "/" + e.rel, query: new URLSearchParams({ id, side, v: String(e.after?.length ?? 0) }).toString() });
    await vscode.commands.executeCommand("vscode.diff", u("before"), u("after"), T`${path.basename(e.rel)} (AI 수정안)`, { preview: true });
  }

  /** 수락. 수정안 작성 이후 파일이 바뀌었으면 덮어쓰지 않고 오류. */
  async accept(id: string): Promise<Edit> {
    const e = this.get(id);
    if (!e || e.state !== "pending") throw new Error(T("이미 처리한 수정안"));
    if (!vscode.workspace.isTrusted) throw new Error(T("신뢰하지 않은 폴더: 수정 차단"));
    this.guard().resolve(e.file);                                    // 수정안 작성 후 링크로 바뀐 경우 차단
    if (await readText(e.file) !== e.before) throw new Error(T`${e.rel}: 수정안 작성 후 파일이 변경됨. 다시 요청 필요`);
    e.written = await write(e.file, e.after);
    e.state = "accepted";
    this.changed.fire([e]);
    return e;
  }

  reject(id: string): Edit {
    const e = this.get(id);
    if (!e || e.state !== "pending") throw new Error(T("이미 처리한 수정안"));
    e.state = "rejected";
    this.changed.fire([e]);
    return e;
  }

  /** 지시 단위 되돌리기. 이후 사람이 고친 파일은 건드리지 않고 목록으로 반환. */
  async undo(sid: string): Promise<{ done: Edit[]; skipped: Edit[] }> {
    const done: Edit[] = [], skipped: Edit[] = [];
    for (const e of this.of(sid).filter(x => x.state === "accepted").reverse()) {
      if (await readText(e.file) !== e.written) { skipped.push(e); continue; }
      await write(e.file, e.before);
      e.state = "undone";
      done.push(e);
    }
    this.changed.fire(done);
    return { done, skipped };
  }
}

async function write(file: string, text: string | null): Promise<string | null> {
  const uri = vscode.Uri.file(file), we = new vscode.WorkspaceEdit();
  if (text === null) {
    we.deleteFile(uri);
    if (!await vscode.workspace.applyEdit(we)) throw new Error(T("파일 삭제 실패"));
    return null;
  }
  let exists = true;
  try { await vscode.workspace.fs.stat(uri); } catch { exists = false; }
  if (!exists) {
    we.createFile(uri, { overwrite: false });
    if (!await vscode.workspace.applyEdit(we)) throw new Error(T("파일 생성 실패"));
  }
  const doc = await vscode.workspace.openTextDocument(uri), dirty = doc.isDirty;
  const body = new vscode.WorkspaceEdit();
  // 줄바꿈 형식은 기존 파일이면 그대로 유지. 새 파일은 Windows 라도 Git 이 자동 변환하지 않는 저장소면 LF 사용
  if (!exists && process.platform === "win32" && vscode.workspace.getConfiguration("files", uri).get("eol") === "auto"
      && await git(vscode.workspace.getWorkspaceFolder(uri)?.uri.fsPath ?? path.dirname(file), "config", "core.autocrlf") !== "true") body.set(uri, [vscode.TextEdit.setEndOfLine(vscode.EndOfLine.LF)]);
  body.replace(uri, new vscode.Range(0, 0, doc.lineCount, 0), text);
  if (!await vscode.workspace.applyEdit(body)) throw new Error(T("파일 수정 실패"));
  if (!dirty && !await doc.save()) throw new Error(T("파일 저장 실패"));          // 사용자가 편집 중이던 파일은 저장하지 않음
  return lf(doc.getText());                                                    // 저장 시 자동 정렬 결과까지 포함
}
