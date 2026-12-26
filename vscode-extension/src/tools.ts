// AI가 호출하는 도구. 파일은 개발자 PC에서 직접 읽고 필요한 부분만 서버로 전송
import { execFile, spawn } from "node:child_process";
import * as fs from "node:fs";
import * as path from "node:path";
import * as vscode from "vscode";
import type { Todo } from "./agent";
import { Edit, Edits, readText } from "./edits";
import { Gateway, Impact, Person, Store, TalkMsg } from "./gateway";
import { Guard, unify } from "./guard";
import { T } from "./i18n";
import { program } from "./program";
import { hidden, numbered, replaceOnce, summarizeFiles } from "./text";

export interface Host {
  sid: string;
  store: Store;
  guard: Guard;
  signal: AbortSignal;
  /** 명령 실행 승인. 승인 시 대기 중 수정안을 먼저 반영. */
  approve(command: string, reason: string): Promise<boolean | string>;
  onCommand(r: { command: string; exit_code?: number | null; output?: string; denied?: boolean }): void;
  onReplaced(id: string): void;
  /** 처음 고치는 파일이면 과거 실패·결함과 모듈 규칙. 없으면 빈 값. */
  caution(e: Edit): Promise<string>;
  /** AI 팀원 근무 또는 자동 반영: 수정안을 바로 반영. false: 사람의 확인이 필요한 파일이라 반영하지 않음. */
  apply?(e: Edit): Promise<boolean>;
  todo(items: Todo[]): void;
  /** 개발자에게 질문. 화면 앞에 사람이 없으면 없음. undefined 반환: 답하지 않음. */
  ask?(question: string, options: string[]): Promise<string | undefined>;
  /** 팀원에게 보내기·작업 맡기기 확인. */
  confirm?(kind: "message" | "task", body: string, reason: string): Promise<boolean>;
}

const EXCLUDE = "**/{node_modules,.git,target,build,dist,out,.gradle,.venv,__pycache__,bin,obj}/**";
let rgPath: string | null | undefined;

/** VS Code 에 내장된 ripgrep 사용. 없으면 느린 대체 검색. */
function rg(): string | null {
  if (rgPath !== undefined) return rgPath;
  const exe = process.platform === "win32" ? "rg.exe" : "rg", plat = `${process.platform}-${process.arch}`;
  for (const base of ["node_modules.asar.unpacked", "node_modules"])
    for (const p of [["@vscode", "ripgrep-universal", "bin", plat], ["@vscode", "ripgrep", "bin"]]) {
      const f = path.join(vscode.env.appRoot, base, ...p, exe);
      if (fs.existsSync(f)) return rgPath = f;
    }
  return rgPath = null;
}

function run(cmd: string, args: string[], cwd: string, signal: AbortSignal): Promise<string> {
  return new Promise((ok, fail) => execFile(cmd, args, { cwd, signal, maxBuffer: 20e6, timeout: 60_000, windowsHide: true }, (e, out, err) => {
    if (e && (e as { code?: unknown }).code !== 1 && !out) fail(new Error(err.trim().slice(0, 500) || e.message));    // 종료 코드 1: 일치 없음
    else ok(out);
  }));
}

function encodingArgs(): string[] {
  const e = vscode.workspace.getConfiguration("files").get<string>("encoding", "utf8");
  const name = ({ euckr: "euc-kr", cp949: "euc-kr", shiftjis: "shift_jis", eucjp: "euc-jp", gbk: "gbk", big5hkscs: "big5" } as Record<string, string>)[e];
  return name ? ["--encoding", name] : [];
}

export class Tools {
  constructor(private readonly gw: Gateway, private readonly edits: Edits) {}

  async call(name: string, a: Record<string, unknown>, h: Host): Promise<string> {
    const s = (k: string) => (a[k] === undefined || a[k] === null ? "" : String(a[k]));
    switch (name) {
      case "list_files": return summarizeFiles(await this.files(h, s("filter")));
      case "read_file": {
        const c = await this.edits.current(s("path"));
        if (c.text === null) throw new Error(`파일 없음: ${c.rel}`);
        return numbered(c.text, Number(a.start ?? 1));
      }
      case "search_text": return await this.search(s("pattern"), s("filter"), h);
      case "find_references": return await this.references(s("symbol"), h);
      case "get_problems": return this.problems(s("path"), h);
      case "search_knowledge": {
        const r = await this.gw.call<{ memories: { id: number; title: string; outcome: string; lesson: string | null; content: string; weak?: boolean }[] }>("POST", "/api/search", { query: s("query").slice(0, 4000), session_id: h.sid });
        return r.memories.map(m => `[${m.outcome === "success" ? "성공 사례" : "실패 사례 (반복 금지)"} #${m.id}${m.weak ? ", 관련도 낮음" : ""}] ${m.title}\n${m.lesson ?? ""}\n${m.content.slice(0, 1500)}`).join("\n\n") || "관련 노하우 없음";
      }
      case "check_impact": {
        if (!h.store.repo) return "미등록 폴더: 다른 모듈 영향 조회 불가. find_references 로 열린 폴더 안의 사용 위치 확인";
        const symbols = (Array.isArray(a.symbols) ? a.symbols : [a.symbols]).map(String).filter(Boolean).slice(0, 50);
        if (!symbols.length) throw new Error("symbols 필요");
        return impactText(await this.gw.call<Impact>("POST", "/api/impact", { store_id: h.store.store_id, symbols, session_id: h.sid }));
      }
      case "edit_file": return await this.propose(h, s("path"), old => {
        if (old === null) throw new Error("파일 없음. 새 파일은 write_file 사용");
        return replaceOnce(old, s("old"), s("new"));
      });
      case "write_file": return await this.propose(h, s("path"), () => s("content").replace(/\r\n?/g, "\n"));
      case "delete_file": return await this.propose(h, s("path"), old => {
        if (old === null) throw new Error("파일 없음");
        return null;
      });
      case "run_command": return await this.command(s("command"), s("reason"), h);
      case "update_todo": {
        const items = (Array.isArray(a.items) ? a.items : []).slice(0, 30).map((x: { text?: unknown; status?: unknown }) => ({ text: String(x?.text ?? "").trim().slice(0, 200), status: (["doing", "done"].includes(String(x?.status)) ? x.status : "todo") as Todo["status"] })).filter(x => x.text);
        if (!items.length) throw new Error("items 필요");
        h.todo(items);
        return `할 일 ${items.length}개 표시. 완료 ${items.filter(x => x.status === "done").length}개`;
      }
      case "ask_user": {
        if (!h.ask) throw new Error("화면 앞에 사람이 없음. 확인할 수 있는 근거로 판단");
        const q = s("question").trim(), options = (Array.isArray(a.options) ? a.options : []).map(x => String(x).trim().slice(0, 300)).filter(Boolean).slice(0, 4);
        if (!q) throw new Error("question 필요");
        const v = await h.ask(q.slice(0, 1000), options);
        h.signal.throwIfAborted();
        return v === undefined ? "개발자가 답하지 않음. 가장 안전한 방법으로 진행하고 그 이유를 답변에 기재" : `개발자의 답: ${v}`;
      }
      case "list_team": {
        const ps = await this.people(h);
        return [...ps.map(p => `- ${p.name} (${p.kind === "ai" ? "AI 팀원" : "사람"}${p.me ? ", 지금 대화 중인 개발자" : ""})${p.about ? `: ${p.about.slice(0, 300)}` : ""}`), ...h.store.modules.map(m => `모듈 ${m.name}: 담당 ${m.owners.join(", ") || "미지정"}`)].join("\n");
      }
      case "read_team_messages": {
        this.team(h);
        const r = await this.gw.call<{ messages: TalkMsg[] }>("GET", `/api/talk?store_id=${h.store.store_id}`);
        const ms = r.messages.filter(m => !m.to && m.state === "ok").slice(-Math.min(50, Math.max(1, Number(a.count) || 20)));    // 1:1 대화는 AI 에게 전달하지 않음
        return ms.map(m => `[${new Date(m.created_at).toLocaleString()}] ${m.from}: ${m.text.slice(0, 1500)}`).join("\n\n") || "글 없음";
      }
      case "send_team_message": return await this.message(s("to").replace(/^@/, "").trim(), s("text").trim(), h);
      case "assign_task": {
        this.team(h);
        const who = s("assignee").replace(/^@/, "").trim(), text = s("instruction").trim();
        if (text.length < 5) throw new Error("instruction 필요");
        if (who && !(await this.people(h)).some(p => p.name === who && p.kind === "ai")) throw new Error(`AI 팀원 없음: ${who}. list_team 으로 확인`);
        if (!await h.confirm?.("task", text, T`${who || T("서버 AI")} 에게 작업 맡기기`)) return T("개발자가 거부함. 다시 요청하지 말고 진행");
        const { id } = await this.gw.call<{ id: string }>("POST", "/api/tasks", { repo: h.store.repo, instruction: text, kind: "fix", assignee: who || null });
        return `작업 ${id} 등록. 결과는 검증 후 팀원 목록에 표시되며 지금 기다리지 않음`;
      }
      default: throw new Error(`없는 도구: ${name}`);
    }
  }

  private team(h: Host): void { if (!h.store.repo) throw new Error("서버에 등록한 저장소에서만 팀 기능 사용 가능"); }
  private people(h: Host): Promise<Person[]> { this.team(h); return this.gw.call<Person[]>("GET", `/api/talk/people?store_id=${h.store.store_id}`); }

  /** 팀원에게 보내기. AI 팀원이 답하는 글이면 답이 올 때까지 최대 2분 대기. */
  private async message(to: string, text: string, h: Host): Promise<string> {
    if (!text) throw new Error("text 필요");
    if (to && !(await this.people(h)).some(p => p.name === to && !p.me)) throw new Error(`구성원 없음: ${to}. list_team 으로 확인`);
    this.team(h);
    if (!await h.confirm?.("message", text, to ? T`${to} 에게 1:1 보내기` : T("팀 전체 대화방에 보내기"))) return T("개발자가 전송을 거부함. 다시 요청하지 말고 진행");
    const r = await this.gw.call<{ id: number; answering: string[] }>("POST", "/api/talk", { store_id: h.store.store_id, text: text.slice(0, 12_000), to: to || null, via_ai: true });
    if (!r.answering.length) return "전송 완료. 답은 팀 대화 화면에 표시되며 지금 기다리지 않음";
    for (const end = Date.now() + 120_000; Date.now() < end;) {
      await new Promise<void>(ok => { const t = setTimeout(ok, 1500); h.signal.addEventListener("abort", () => { clearTimeout(t); ok(); }, { once: true }); });
      h.signal.throwIfAborted();
      const ms = (await this.gw.call<{ messages: TalkMsg[] }>("GET", `/api/talk?store_id=${h.store.store_id}`)).messages.filter(m => m.reply_to === r.id && m.kind === "ai");
      if (ms.length >= r.answering.length && ms.every(m => m.state !== "writing")) return ms.map(m => `${m.from} 의 답:\n${m.text}`).join("\n\n");
    }
    return "전송 완료. 답이 늦어지고 있어 팀 대화 화면에서 확인 필요";
  }

  private async propose(h: Host, p: string, make: (old: string | null) => string | null): Promise<string> {
    const r = await this.edits.propose(h.sid, p, make);
    if (r.replaced) h.onReplaced(r.replaced.id);
    const past = await h.caution(r.edit);
    const done = await h.apply?.(r.edit);
    return (done ? "파일에 반영함" : h.apply ? "수정안 등록. 설정 파일은 자동 반영 대상이 아니므로 개발자 수락 후 반영" : "수정안 등록. 개발자 수락 후 파일에 반영") + (past ? `\n\n${past}` : "");
  }

  private rel(h: Pick<Host, "guard">, root: { name: string }, f: string): string {
    const r = unify(f.split(path.sep).join("/").replace(/^\.\//, ""));
    return h.guard.roots.length > 1 ? `${unify(root.name)}/${r}` : r;
  }

  async files(h: Pick<Host, "guard" | "signal">, filter: string): Promise<string[]> {
    const out: string[] = [];
    for (const root of h.guard.roots) {
      const bin = rg();
      const list = bin ? (await run(bin, ["--no-config", "--files", "--hidden", "-g", "!.git", "-g", "!node_modules", "."], root.dir, h.signal)).split("\n").filter(Boolean)
        : (await vscode.workspace.findFiles(new vscode.RelativePattern(root.dir, "**/*"), EXCLUDE, 20_000)).map(u => path.relative(root.dir, u.fsPath));
      for (const f of list) if (!h.guard.isSecret(f)) out.push(this.rel(h, root, f));
    }
    for (const e of this.edits.pending()) if (e.before === null) out.push(e.rel);
    const q = unify(filter).toLowerCase();
    return [...new Set(out)].filter(f => f.toLowerCase().includes(q)).sort();
  }

  private async search(pattern: string, filter: string, h: Host): Promise<string> {
    if (!pattern) throw new Error("pattern 필요");
    const out: string[] = [], bin = rg(), q = unify(filter).toLowerCase(), max = 100;
    if (bin) {
      for (const root of h.guard.roots) {
        const text = await run(bin, ["--no-config", "-n", "--no-heading", "--with-filename", "--color", "never", "--smart-case", "--hidden", "--max-count", "30", "--max-columns", "400", "--max-columns-preview",
          "--null", ...encodingArgs(), "-g", "!.git", "-g", "!node_modules", "-e", pattern, "--", "."], root.dir, h.signal);
        for (const l of text.split("\n")) {
          const i = l.indexOf("\0");
          if (i < 0) continue;
          const f = l.slice(0, i), rel = this.rel(h, root, f);
          if (!h.guard.isSecret(f) && rel.toLowerCase().includes(q)) out.push(`${rel}:${l.slice(i + 1).trim().slice(0, 300)}`);
        }
      }
    } else {
      // 이 과정은 VS Code 와 같은 프로세스에서 실행: 끝나지 않는 정규식을 피하기 위해 글자 그대로 비교
      const same = /[A-Z]/.test(pattern), want = same ? pattern : pattern.toLowerCase();
      for (const f of await this.files(h, filter)) {
        if (out.length > max) break;
        const text = await readText(h.guard.resolve(f).file).catch(() => null);       // 이진 파일 등 읽을 수 없는 파일 제외
        text?.split("\n").forEach((l, i) => { if ((same ? l : l.toLowerCase()).includes(want)) out.push(`${f}:${i + 1}:${l.trim().slice(0, 300)}`); });
      }
    }
    const note = this.edits.pending().length ? "\n(수락 전 수정안은 검색에 미포함)" : "";
    return (out.slice(0, max).join("\n") + (out.length > max ? `\n... 외 ${out.length - max}건. 검색어를 좁혀 다시 검색` : "") || "일치 항목 없음") + note;
  }

  private async references(symbol: string, h: Host): Promise<string> {
    const name = symbol.split(/[.#:]/).filter(Boolean).at(-1) ?? "";
    if (!/^[\p{L}\p{N}_$]+$/u.test(name)) throw new Error("이름 1개만 입력");
    const show = (u: vscode.Uri, line: number) => {
      try { return `${h.guard.resolve(u.fsPath).rel}:${line + 1}`; } catch { return null; }      // 폴더 밖 라이브러리 제외
    };
    const syms = (await vscode.commands.executeCommand<vscode.SymbolInformation[]>("vscode.executeWorkspaceSymbolProvider", name) ?? [])
      .filter(x => x.name.replace(/\(.*$/, "") === name).slice(0, 5);
    const lines: string[] = [];
    for (const x of syms) {
      const at = show(x.location.uri, x.location.range.start.line);
      if (!at) continue;
      lines.push(`선언 ${at} ${x.containerName ? x.containerName + "." : ""}${x.name}`);
      const refs = await vscode.commands.executeCommand<vscode.Location[]>("vscode.executeReferenceProvider", x.location.uri, x.location.range.start) ?? [];
      for (const r of refs.slice(0, 80)) { const p = show(r.uri, r.range.start.line); if (p) lines.push(`사용 ${p}`); }
    }
    return lines.length ? [...new Set(lines)].join("\n") : "언어 확장 정보 없음. 이름 검색 결과:\n" + await this.search(`\\b${name.replace(/\$/g, "\\$")}\\b`, "", h);
  }

  private problems(p: string, h: Host): string {
    const only = p ? h.guard.resolve(p).file : "", out: string[] = [];
    for (const [uri, ds] of vscode.languages.getDiagnostics()) {
      if (uri.scheme !== "file" || (only && unify(uri.fsPath) !== only)) continue;
      let rel: string;
      try { rel = h.guard.resolve(uri.fsPath).rel; } catch { continue; }
      for (const d of ds) if (d.severity <= vscode.DiagnosticSeverity.Warning)
        out.push(`${d.severity === 0 ? "오류" : "경고"} ${rel}:${d.range.start.line + 1} ${d.message.slice(0, 300)}`);
    }
    return out.sort().slice(0, 100).join("\n") || "문제 없음 (열지 않은 파일은 언어 확장에 따라 미포함)";
  }

  private async command(cmd: string, reason: string, h: Host): Promise<string> {
    if (!cmd.trim()) throw new Error("명령 필요");
    if (hidden(cmd)) throw new Error("화면에 보이지 않는 문자가 포함된 명령. 제거 후 다시 요청");      // 승인 화면에 보이는 내용과 실제 실행 내용이 달라지는 경우 차단
    if (!vscode.workspace.isTrusted) throw new Error("신뢰하지 않은 폴더: 명령 실행 차단");
    const ok = await h.approve(cmd, reason);
    if (ok !== true) {
      h.onCommand({ command: cmd, denied: true });
      return ok || "개발자가 실행을 거부함. 같은 명령을 다시 요청하지 말고 다른 방법으로 진행하거나 마무리";
    }
    const limit = vscode.workspace.getConfiguration("teamcode").get<number>("commandTimeoutSeconds", 600);
    const r = await shell(cmd, h.guard.roots[0].dir, limit * 1000, h.signal);
    h.onCommand({ command: cmd, exit_code: r.code, output: r.out });
    return `종료 코드 ${r.code ?? `없음(${r.why})`}\n${r.out || "(출력 없음)"}`;
  }
}

export function impactText(r: Impact): string {
  const out = [`대상: ${r.symbols.join(", ") || "변경된 메서드 없음"}`];
  for (const g of r.groups) {
    out.push(`[${g.repo}${g.module ? ` / ${g.module}` : ""}] 담당 ${g.owners.join(", ") || "미지정"} · 호출 ${g.callers.length}곳`);
    for (const c of g.callers.slice(0, 15)) out.push(`- ${c.path}:${c.line} ${c.symbol} → ${c.calls}`);
    if (g.callers.length > 15) out.push(`- 외 ${g.callers.length - 15}곳`);
  }
  if (!r.groups.length) out.push("다른 파일의 호출 위치 없음");
  if (r.past.length) out.push("같은 파일의 과거 실패·결함", ...r.past.map(p => `- ${p.kind === "incident" ? "결함" : "실패"} #${p.id} ${p.title}${p.lesson ? `\n  ${p.lesson.split("\n").at(-1)!.slice(0, 200)}` : ""}`));
  return out.join("\n") + "\n(마지막 색인 기준, Java 이름 비교. 리플렉션·설정·DB 연결은 미포함)";
}

export function shell(cmd: string, cwd: string, timeout: number, signal: AbortSignal): Promise<{ code: number | null; out: string; why: string }> {
  const win = process.platform === "win32", env = { ...process.env };
  delete env.ELECTRON_RUN_AS_NODE;
  return new Promise(ok => {
    const p = win
      ? spawn(program("powershell"), ["-NoProfile", "-NonInteractive", "-Command", `[Console]::OutputEncoding=[Text.Encoding]::UTF8; ${cmd}\nif ($null -ne $LASTEXITCODE) { exit $LASTEXITCODE }`], { cwd, env, windowsHide: true })
      : spawn("/bin/bash", ["-c", cmd], { cwd, env, detached: true });
    let out = "", why = "";
    const keep = (d: string) => { out = (out + d).slice(-200_000); };
    p.stdout.setEncoding("utf8").on("data", keep);
    p.stderr.setEncoding("utf8").on("data", keep);
    p.stdin.end();
    const kill = (w: string) => {                                         // 하위 프로세스까지 종료
      why = w;
      if (!p.pid) return;
      if (win) spawn(program("taskkill"), ["/PID", String(p.pid), "/T", "/F"], { windowsHide: true });
      else try { process.kill(-p.pid, "SIGKILL"); } catch { /* 이미 종료됨 */ }
    };
    const t = setTimeout(() => kill("시간 초과"), timeout), stop = () => kill("사용자 중단");
    signal.addEventListener("abort", stop, { once: true });
    const end = (code: number | null) => {
      clearTimeout(t);
      signal.removeEventListener("abort", stop);
      const text = out.replace(/\x1b\[[0-9;?]*[A-Za-z]/g, "");
      ok({ code: why ? null : code, out: text.length > 12_000 ? text.slice(0, 3000) + "\n... 중간 생략 ...\n" + text.slice(-9000) : text, why });
    };
    p.on("error", e => { out += e.message; end(null); });
    p.on("close", c => end(c));
  });
}
