// 대화 진행: 지시 → (모델 ↔ 도구) 반복 → 답변. 지시 1개를 작업 1건으로 기록
import { createHash, randomUUID } from "node:crypto";
import * as path from "node:path";
import * as vscode from "vscode";
import { Edit, Edits, EditView } from "./edits";
import { Caution, ClientConfig, Closed, Finding, Gateway, HttpError, Impact, Me, Model, Recorder, Ref, Started, Store } from "./gateway";
import { Engine, EngineHost, findBinary } from "./engine";
import { git } from "./git";
import { Guard } from "./guard";
import { impactText, Tools } from "./tools";
import { compact, estimate, Msg } from "./text";

export type UiEvent =
  | { type: "store"; store?: Store; error?: string }
  | { type: "turn"; sid: string; text: string }
  | { type: "refs"; sid: string; refs: Ref[]; rules: number; omitted: number; model: Model }
  | { type: "model"; model?: Model; engine?: string }
  | { type: "notice"; sid: string; text: string }
  | { type: "impact"; sid: string; text: string }
  | { type: "step"; sid: string; id: string; text: string; state: "run" | "ok" | "fail" }
  | { type: "thinking"; sid: string; chars: number }
  | { type: "text"; sid: string; text: string }
  | { type: "edits"; sid: string; edits: EditView[] }
  | { type: "approve"; sid: string; id: string; command: string; reason: string; pending: number }
  | { type: "approved"; id: string; ok: boolean }
  | { type: "done"; sid: string; error?: string }
  | { type: "result"; sid: string; closed?: Closed; task?: string }
  | { type: "duty"; text: string }
  | { type: "ai"; text: string }
  | { type: "reset" };

interface Turn { sid: string; seq: number; running: boolean; sent: Set<string>; checked: Set<string>; told: Set<string>; task?: string }
export interface Outcome { sid: string; answer: string; error?: string }

const LABEL: Record<string, string> = { list_files: "파일 목록", read_file: "파일 읽기", search_text: "검색", find_references: "사용 위치 조회", get_problems: "문제 목록",
  search_knowledge: "노하우 검색", check_impact: "변경 영향 확인", edit_file: "수정안 작성", write_file: "파일 작성안", delete_file: "삭제안", run_command: "명령 실행" };

export class Agent implements vscode.Disposable {
  readonly edits: Edits;
  store?: Store;
  me?: Me;
  /** AI 팀원 근무 중인 작업. 수정안은 바로 반영하고, 명령은 허용 목록에 있는 것만 실행. */
  duty?: { task: string; allow: (command: string) => boolean };
  private config?: ClientConfig;
  private messages: Msg[] = [];
  private turns = new Map<string, Turn>();
  private last?: string;
  private picked?: string;
  /** 다음 지시 때 모델에 알릴 거절·되돌리기 내용. 이미 보낸 대화는 고치지 않음. */
  private notes: string[] = [];
  private abort?: AbortController;
  private asks = new Map<string, { command: string; done: (ok: boolean) => void }>();
  private always = new Set<string>();
  private readonly ui = new vscode.EventEmitter<UiEvent>();
  readonly onUi = this.ui.event;
  private readonly tools: Tools;

  private engine?: Engine;
  /** 이 대화에서 사용하는 엔진. 새 대화 때 다시 결정. */
  engineName = "";

  constructor(readonly gw: Gateway, readonly rec: Recorder, private readonly log: vscode.LogOutputChannel, private readonly home: { plugin: string; data: string }) {
    this.edits = new Edits(() => this.guard(), () => randomUUID().slice(0, 8));
    this.tools = new Tools(gw, this.edits);
    this.edits.onChange(es => { for (const sid of new Set(es.map(e => e.sid))) this.showEdits(sid); });
  }
  dispose(): void { this.stop(); this.engine?.dispose(); this.ui.dispose(); }

  /** 보안 조언 대상 파일 이름의 끝부분. 빈 목록: 서버에 기능이 없거나 꺼짐. */
  get secure(): string[] { return this.config?.secure ?? []; }

  get busy(): boolean { return !!this.abort; }
  notify(e: UiEvent): void { this.ui.fire(e); }
  /** 이 대화에서 도구로 고친 파일. */
  touched(): string[] { return [...new Set([...this.turns.values()].filter(t => t.task && t.task === this.duty?.task).flatMap(t => this.edits.of(t.sid)).filter(e => e.state === "accepted").map(e => e.rel))]; }

  guard(): Guard {
    // 폴더 설정은 추가만 가능: 저장소에 들어 있는 .vscode/settings.json 이 사용자의 차단 목록을 지우지 못하게 합침
    const set = vscode.workspace.getConfiguration("teamcode").inspect<string[]>("blockedFiles");
    const extra = [set?.globalValue, set?.workspaceValue, set?.workspaceFolderValue].flatMap(v => (Array.isArray(v) ? v.filter(x => typeof x === "string") : []));
    return new Guard((vscode.workspace.workspaceFolders ?? []).filter(f => f.uri.scheme === "file").map(f => ({ name: f.name, dir: f.uri.fsPath })), [...extra, ...(this.config?.blocked ?? [])]);
  }

  /** 서버 설정 수신, 열린 폴더의 노하우 저장 공간 확인. */
  async refresh(): Promise<void> {
    try {
      const f = vscode.workspace.workspaceFolders?.[0];
      if (!f) throw new Error("열린 폴더 없음. 파일 → 폴더 열기");
      this.config = await this.gw.call<ClientConfig>("GET", "/api/client/config");
      const own = vscode.extensions.getExtension("teamcode.team-code")?.packageJSON.version ?? "0";
      if (newer(this.config.min_extension, own)) throw new Error(`확장 갱신 필요: 현재 ${own}, 서버 요구 ${this.config.min_extension} 이상`);
      this.me = await this.gw.call<Me>("GET", "/api/me").catch(e => { if (e instanceof HttpError && e.status === 404) return { name: "", role: "user", kind: "human" as const }; throw e; });
      const remotes = (await git(f.uri.fsPath, "config", "--get-regexp", "^remote\\..*\\.url$")).split("\n").map(l => l.split(" ").slice(1).join(" ")).filter(Boolean);
      // 원격 주소가 있으면 폴더 위치가 달라도 같은 저장 공간 사용
      const key = remotes[0] ? remotes[0].replace(/^(\w+:\/\/)[^@/]*@/, "$1").replace(/(\.git)?\/*$/, "") : `${vscode.env.machineId}:${f.uri.fsPath}`;
      this.store = await this.gw.call<Store>("POST", "/api/workspace/resolve",
        { folder_key: createHash("sha256").update(key).digest("hex").slice(0, 32), label: f.name, remotes: [...remotes.slice(0, 10), f.uri.fsPath] });
      this.ui.fire({ type: "store", store: this.store });
      this.ui.fire({ type: "model", model: this.model, engine: this.engineName });
      void this.rec.flush();
    } catch (e) {
      this.store = undefined;
      this.ui.fire({ type: "store", error: (e as Error).message });
      throw e;
    }
  }

  /** 사용할 모델. 선택하지 않았거나 허용 목록에서 빠지면 서버 기본 모델. */
  get model(): Model | undefined { return this.store?.models.find(m => m.name === this.picked) ?? this.store?.models[0]; }
  /** 다른 서비스로 바꾸면 새 대화 시작: 이전 대화 내용이 다른 회사로 전송되는 상황 방지. */
  pick(m: Model): void {
    const other = m.provider !== this.model?.provider && this.messages.length > 0;
    if (other) this.newChat();
    this.picked = m.name;
    this.ui.fire({ type: "model", model: m, engine: this.engineName });
  }

  newChat(): void {
    this.stop();
    this.messages = [];
    this.engine?.reset();
    this.engineName = "";
    this.notes = [];
    this.last = undefined;
    this.always.clear();
    this.ui.fire({ type: "reset" });
  }
  stop(): void {
    this.abort?.abort();
    for (const id of [...this.asks.keys()]) this.answer(id, "no");
  }

  /** 엔진 결정. auto: OpenCode 실행 파일이 있으면 OpenCode, 없으면 내장 엔진. */
  private async chooseEngine(sid: string): Promise<void> {
    if (this.engineName) return;
    const want = vscode.workspace.getConfiguration("teamcode").get<string>("engine", "auto");
    if (want !== "builtin" && !this.engine) {
      try {
        const exe = await findBinary(this.gw, path.join(this.home.data, "opencode"), mb => this.ui.fire({ type: "notice", sid, text: `OpenCode 엔진 내려받는 중 (${mb}MB, 최초 1회)` }));
        // 창마다 다른 자료 폴더: 두 창이 같은 OpenCode DB 를 동시에 쓰지 않도록 분리
        const win = createHash("sha256").update((vscode.workspace.workspaceFolders ?? []).map(f => f.uri.toString()).join("\n")).digest("hex").slice(0, 12);
        if (exe) this.engine = new Engine(this.gw, exe, this.home.plugin, path.join(this.home.data, "opencode-data", win), m => this.log.info(m));
        else if (want === "opencode") throw new Error("서버에 이 PC용 OpenCode 실행 파일 없음");
      } catch (e) {
        if (want === "opencode") throw e;
        this.log.warn(`내장 엔진 사용: ${(e as Error).message}`);
      }
    }
    this.engineName = want !== "builtin" && this.engine ? "opencode" : "builtin";
    this.ui.fire({ type: "model", model: this.model, engine: this.engineName });
  }

  /** 지시 1개 처리. 반환: 대화 번호. */
  async ask(text: string, here = ""): Promise<string> { return (await this.run(text, here)).sid; }
  /** task: AI 팀원이 맡은 작업 번호. */
  async run(text: string, here = "", task?: string): Promise<Outcome> {
    if (!task && this.me?.kind === "ai") throw new Error("AI 팀원 계정은 맡은 작업만 진행 가능. 'AI 근무 시작' 실행 후 사람이 작업을 맡기면 자동으로 시작");
    if (this.abort) throw new Error("진행 중인 작업 있음. 중지 후 다시 입력");
    const abort = this.abort = new AbortController();
    const sid = `S${randomUUID()}`, turn: Turn = { sid, seq: 0, running: true, sent: new Set(), checked: new Set(), told: new Set(), task };
    let error: string | undefined, answer = "", started = false;
    this.ui.fire({ type: "turn", sid, text });
    try {
      if (!this.store || !this.config) await this.refresh();
      await this.chooseEngine(sid);
      const cfg = this.config!, root = vscode.workspace.workspaceFolders![0].uri.fsPath;
      const commit = await git(root, "rev-parse", "HEAD");
      const file = vscode.window.activeTextEditor?.document.uri.fsPath;
      const files = file ? [safeRel(this.guard(), file)].filter(Boolean) : [];
      const s = await this.gw.call<Started>("POST", "/api/sessions",
        { id: sid, store_id: this.store!.store_id, instruction: text, parent_id: this.last ?? null, base_commit: commit || null, files, model: this.picked && this.model?.name, ...(task ? { task_id: task } : {}) });
      started = true;
      this.turns.set(sid, turn);
      this.last = sid;
      this.ui.fire({ type: "refs", sid, refs: s.refs, rules: s.rule_count, omitted: s.rules_omitted, model: s.model });
      if (!this.messages.length) this.add(turn, { role: "system", content: cfg.system });
      else this.record(turn, "message", this.messages[0]);
      const shell = process.platform === "win32" ? "Windows PowerShell" : process.platform === "darwin" ? "macOS bash 3.2 (BSD 명령)" : `${process.platform} bash`;
      const prompt = [s.rules && `<승인규칙>\n${s.rules}\n</승인규칙>`, s.knowledge && `<노하우>\n${s.knowledge}\n</노하우>`, s.secure && `<보안주의>\n${s.secure}\n</보안주의>`,
        ...this.notes.splice(0).map(n => `(${n})`), `환경: 폴더 ${this.guard().roots.map(r => r.name).join(", ")}, 명령 창 ${shell}`, here, `지시: ${text}`].filter(Boolean).join("\n\n");
      this.add(turn, { role: "user", content: prompt });
      answer = this.engineName === "opencode"
        ? await this.engine!.ask(sid, prompt, root, cfg, this.store!.models, this.model!, this.host(turn, abort.signal), abort.signal)
        : await this.loop(turn, { ...cfg, max_context: s.model.max_context }, abort.signal);
    } catch (e) {
      error = abort.signal.aborted ? "사용자 중단" : (e as Error).message;
      this.log.error(`작업 ${sid}: ${error}`);
      if (started) {
        // 도구 호출 뒤 결과가 없는 상태로 남으면 다음 요청이 거부되므로 짝 맞춤
        const m = this.messages.at(-1);
        for (const c of m?.tool_calls ?? []) this.messages.push({ role: "tool", tool_call_id: c.id, content: "중단됨" });
        this.messages.push({ role: "assistant", content: `(작업 중단: ${error})` });
      }
    } finally {
      this.abort = undefined;
      turn.running = false;
    }
    if (started) {
      if (answer) this.record(turn, "answer", { text: answer });
      if (error) this.record(turn, "error", { message: error });
      for (const e of this.edits.of(sid).filter(x => x.state === "pending")) this.sendEdit(turn, e);
    }
    this.ui.fire({ type: "done", sid, error });
    this.showEdits(sid);
    if (started) await this.settle(sid);
    return { sid, answer, error };
  }

  private async loop(turn: Turn, cfg: ClientConfig, signal: AbortSignal): Promise<string> {
    const limit = Math.floor(cfg.max_context * cfg.compact_ratio) - cfg.max_tokens / 2;
    let scale = 1, empty = 0;                                            // 추정 토큰 수와 실제 값의 비율. 응답마다 보정
    for (let step = 0; step < cfg.max_steps; step++) {
      this.messages = compact(this.messages, Math.max(4000, limit / scale));
      const guess = estimate(this.messages);
      let r;
      const onText = (t: string, thinking: number) => {
        if (t) this.ui.fire({ type: "text", sid: turn.sid, text: t });
        else if (thinking) this.ui.fire({ type: "thinking", sid: turn.sid, chars: thinking });
      };
      try {
        r = await this.gw.chat(turn.sid, this.messages, cfg.tools, cfg.max_tokens, signal, onText);
      } catch (e) {
        if (!(e instanceof HttpError) || e.status !== 400 || !/context|token/i.test(e.message)) throw e;
        this.messages = compact(this.messages, guess / 2);               // 입력 한도 초과: 절반으로 줄여 1회 재시도
        r = await this.gw.chat(turn.sid, this.messages, cfg.tools, cfg.max_tokens, signal, onText);
      }
      if (r.tokens) scale = Math.max(0.3, r.tokens / Math.max(1, guess));
      const msg = r.message();
      if (!msg.tool_calls && !msg.content.trim()) {
        if (r.finish === "length" || ++empty > 2) throw new Error("모델이 답변을 완성하지 못함. 지시를 나눠 다시 시도");
        continue;
      }
      this.add(turn, msg);
      if (!msg.tool_calls) return msg.content;
      if (msg.content) this.ui.fire({ type: "text", sid: turn.sid, text: "\n\n" });
      for (const c of msg.tool_calls) await this.execute(turn, c, signal);
    }
    throw new Error(`최대 단계 ${cfg.max_steps}회 초과`);
  }

  /** OpenCode 엔진이 요청하는 도구 실행·기록·표시. 화면과 승인 절차는 내장 엔진과 동일. */
  private host(turn: Turn, signal: AbortSignal): EngineHost {
    return {
      text: (t, thinking) => {
        if (t) this.ui.fire({ type: "text", sid: turn.sid, text: t });
        else if (thinking) this.ui.fire({ type: "thinking", sid: turn.sid, chars: thinking });
      },
      message: (m, child) => {
        if (child) return;                                                // 하위 작업의 대화는 결과만 본 대화에 포함
        this.add(turn, m);
        if (m.tool_calls && m.content) this.ui.fire({ type: "text", sid: turn.sid, text: "\n\n" });
        for (const c of m.tool_calls ?? []) if (c.function.name === "subagent") {
          let what = "";
          try { what = JSON.parse(c.function.arguments).description ?? ""; } catch { /* 표시용 */ }
          this.ui.fire({ type: "step", sid: turn.sid, id: c.id, text: `하위 작업 시작 ${what}`.trim(), state: "ok" });
        }
      },
      compacting: () => this.ui.fire({ type: "notice", sid: turn.sid, text: "대화가 길어 앞부분 요약 중" }),
      tool: async (name, args, callId, child) => {
        const r = await this.tool(turn, name, args, signal, child ? "[하위] " : "");
        if (!child) this.add(turn, { role: "tool", tool_call_id: callId, content: r.text });
        if (!r.ok) throw new HttpError(400, r.text);
        return r.text;
      },
    };
  }

  private async execute(turn: Turn, c: NonNullable<Msg["tool_calls"]>[number], signal: AbortSignal): Promise<void> {
    let args: Record<string, unknown> | undefined;
    try { args = JSON.parse(c.function.arguments); } catch { c.function.arguments = "{}"; }          // 깨진 인자를 다시 보내면 서버가 거부
    const r = await this.tool(turn, c.function.name, args, signal);
    this.add(turn, { role: "tool", tool_call_id: c.id, content: r.text });
  }

  private async tool(turn: Turn, name: string, input: Record<string, unknown> | undefined, signal: AbortSignal, mark = ""): Promise<{ ok: boolean; text: string }> {
    signal.throwIfAborted();
    const id = randomUUID(), args = input ?? {};
    let result: string, ok = true;
    const label = () => mark + `${LABEL[name] ?? name} ${String(args.path ?? args.pattern ?? args.symbol ?? args.query ?? args.command ?? args.filter ?? "").slice(0, 120)}`.trim();
    try {
      if (!input) throw new Error("도구 인자가 올바른 JSON 이 아님. 다시 호출 필요");
      this.ui.fire({ type: "step", sid: turn.sid, id, text: label(), state: "run" });
      result = await this.tools.call(name, args, {
        sid: turn.sid, store: this.store!, guard: this.guard(), signal,
        approve: (command, reason) => this.approve(turn, command, reason),
        onCommand: r => this.record(turn, "command", r),
        onReplaced: old => this.replaced(old),
        caution: async e => (await Promise.all([this.caution(turn, e), this.weak(turn, e)])).filter(Boolean).join("\n\n"),
        apply: turn.task ? async e => { if (e.state === "pending") await this.accept(e.id); } : undefined,
      });
    } catch (e) {
      signal.throwIfAborted();
      ok = false;
      result = `오류: ${(e as Error).message}`;                          // 모델에 오류를 알려 스스로 고치게 함
    }
    signal.throwIfAborted();
    this.ui.fire({ type: "step", sid: turn.sid, id, text: label() + (ok ? "" : ` - ${result.slice(0, 160)}`), state: ok ? "ok" : "fail" });
    return { ok, text: result };
  }

  /** 파일마다 처음 고칠 때 1회, 그 파일의 과거 실패를 AI 와 화면에 전달. 서버가 느리거나 꺼져도 수정은 계속. */
  private async caution(turn: Turn, e: Edit): Promise<string> {
    if (turn.checked.has(e.rel)) return "";
    turn.checked.add(e.rel);
    try {
      const c = await this.gw.call<Caution>("POST", `/api/sessions/${turn.sid}/before-edit`, { path: e.rel, change: this.edits.diff(e).slice(0, 20_000) }, 5000);
      if (c.refs.length) {
        this.edits.attach(e, c.refs);
        this.ui.fire({ type: "step", sid: turn.sid, id: randomUUID(), text: `과거 실패 확인 ${e.rel} ${c.refs.length}건`, state: "ok" });
      }
      return c.text;
    } catch (err) {
      this.log.warn(`과거 실패 조회 생략 ${e.rel}: ${(err as Error).message}`);
      return "";
    }
  }

  /** 수정안마다 새로 생긴 보안약점을 AI 와 화면에 전달. 서버가 느리거나 꺼져도 수정은 계속. */
  private async weak(turn: Turn, e: Edit): Promise<string> {
    if (e.after === null || !this.secure.some(s => e.rel.toLowerCase().endsWith(s))) return "";
    try {
      const r = await this.gw.call<{ findings: Finding[]; text: string }>("POST", "/api/secure/check",
        { path: e.rel, before: e.before, text: e.after, session_id: turn.sid, told: [...turn.told] }, 10_000);
      if (r.findings.length || e.weak?.length) this.edits.weak(e, r.findings);
      const fresh = r.findings.filter(f => !turn.told.has(f.fp));
      for (const f of fresh) turn.told.add(f.fp);
      if (r.text) this.ui.fire({ type: "step", sid: turn.sid, id: randomUUID(), text: `보안 조언 ${e.rel} ${fresh.length}건`, state: "ok" });
      return r.text;
    } catch (err) {
      this.log.warn(`보안 확인 생략 ${e.rel}: ${(err as Error).message}`);
      return "";
    }
  }

  // ── 명령 승인 ─────────────────────────────────────────
  /** 반환이 글이면 거부 이유. */
  private async approve(turn: Turn, command: string, reason: string): Promise<boolean | string> {
    if (turn.task) return this.duty?.allow(command) || "근무 중에는 허용 목록에 있는 명령만 실행 가능. 다른 명령으로 우회하지 말고 코드로 확인. 빌드와 테스트는 제출 후 서버가 실행";
    const waiting = this.edits.pending();
    if (this.always.has(command) && !waiting.length) return true;
    const id = randomUUID();
    const ok = await new Promise<boolean>(res => {
      this.asks.set(id, { command, done: res });
      this.ui.fire({ type: "approve", sid: turn.sid, id, command, reason, pending: waiting.length });
    });
    if (ok) for (const e of waiting) if (e.state === "pending") await this.accept(e.id);
    return ok;
  }
  answer(id: string, a: "yes" | "always" | "no"): void {
    const ask = this.asks.get(id);
    if (!ask) return;
    this.asks.delete(id);
    if (a === "always") this.always.add(ask.command);
    this.ui.fire({ type: "approved", id, ok: a !== "no" });
    ask.done(a !== "no");
  }

  // ── 수락·거절·되돌리기·평가 ───────────────────────────
  async accept(id: string): Promise<void> {
    const e = await this.edits.accept(id), t = this.turns.get(e.sid)!;
    this.sendEdit(t, e);
    this.record(t, "decision", { edit_id: e.id, path: e.rel, accepted: true });
    await this.settle(e.sid);
  }
  async reject(id: string, reason = ""): Promise<void> {
    const e = this.edits.reject(id), t = this.turns.get(e.sid)!;
    this.sendEdit(t, e);
    this.record(t, "decision", { edit_id: e.id, path: e.rel, accepted: false, reason });
    this.note(`개발자가 ${e.rel} 수정안을 거절함.${reason ? ` 이유: ${reason}` : ""}`);
    await this.settle(e.sid);
  }
  async undo(sid: string, reason = ""): Promise<string[]> {
    const { done, skipped } = await this.edits.undo(sid);
    if (done.length) {
      this.record(this.turns.get(sid)!, "undo", { paths: done.map(e => e.rel), reason });
      this.note(`개발자가 수정을 되돌림: ${done.map(e => e.rel).join(", ")}.${reason ? ` 이유: ${reason}` : ""}`);
      await this.settle(sid);
    }
    return skipped.map(e => e.rel);
  }
  async feedback(sid: string, good: boolean, note = ""): Promise<void> {
    const t = this.turns.get(sid);
    if (!t) return;
    this.record(t, "feedback", { good, note });
    await this.settle(sid);
  }

  private replaced(id: string): void {
    const e = this.edits.get(id)!, t = this.turns.get(e.sid);
    if (!t) return;
    this.sendEdit(t, e);
    this.record(t, "decision", { edit_id: e.id, path: e.rel, accepted: false, reason: "후속 지시로 다시 수정" });
    void this.settle(e.sid);
  }
  private note(text: string): void { if (this.messages.length) this.notes.push(text); }

  /** 이 지시의 수정안이 다른 모듈·저장소에 주는 영향. */
  async impact(sid: string): Promise<void> {
    if (!this.store?.repo) throw new Error("등록 저장소에서만 사용 가능. 관리자에게 저장소 등록 요청");
    const diff = this.edits.of(sid).filter(e => e.state !== "rejected").map(e => this.edits.diff(e)).join("\n");
    const r = await this.gw.call<Impact>("POST", "/api/impact", { store_id: this.store.store_id, diff });
    this.ui.fire({ type: "impact", sid, text: impactText(r) });
  }

  /** 모든 수정안의 선택이 끝나면 성공·실패 판정과 노하우 저장. */
  private async settle(sid: string): Promise<void> {
    const t = this.turns.get(sid);
    if (!t || t.running || this.edits.of(sid).some(e => e.state === "pending")) return;
    const closed = await this.rec.close(sid);
    this.ui.fire({ type: "result", sid, closed, task: t.task });
    if (closed?.memory && this.store) {
      try {
        const r = await this.gw.call<{ n: number; failures: number }>("GET", `/api/memories/count?store_id=${this.store.store_id}`);
        this.store = { ...this.store, memories: r.n, failures: r.failures };
        this.ui.fire({ type: "store", store: this.store });
      } catch (e) { this.log.warn(`노하우 개수 갱신 실패: ${(e as Error).message}`); }
    }
  }
  private sendEdit(t: Turn, e: Edit): void {
    if (t.sent.has(e.id)) return;
    t.sent.add(e.id);
    this.record(t, "edit", { edit_id: e.id, path: e.rel, diff: this.edits.diff(e).slice(0, 400_000),
      ...(e.past?.length ? { past_ids: e.past.map(p => p.id), revised: !!e.revised } : {}) });
  }
  private record(t: Turn, type: string, data: unknown): void { this.rec.event(t.sid, t.seq++, type, data); }
  private add(t: Turn, m: Msg): void {
    this.messages.push(m);
    const { provider_state: _, ...plain } = m;
    this.record(t, "message", plain);
  }
  private showEdits(sid: string): void {
    const list = this.edits.of(sid);
    if (list.length) this.ui.fire({ type: "edits", sid, edits: list.map(e => this.edits.view(e)) });
  }
}

function safeRel(g: Guard, file: string): string {
  try { return g.resolve(file).rel; } catch { return ""; }
}
function newer(a: string, b: string): boolean {
  const [x, y] = [a, b].map(v => v.split(".").map(Number));
  for (let i = 0; i < 3; i++) if ((x[i] ?? 0) !== (y[i] ?? 0)) return (x[i] ?? 0) > (y[i] ?? 0);
  return false;
}
