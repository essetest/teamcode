// AI 팀원의 VS Code 근무: 작업 확보 → 작업용 브랜치 → 수정 → 제출 → 검증 실패 시 재수정
// 원격 저장소에 올리지 않음. 결과는 변경분으로만 제출하고 서버의 검증과 사람의 검토를 거침
import * as fs from "node:fs";
import * as path from "node:path";
import * as vscode from "vscode";
import { Agent, Outcome } from "./agent";
import { Gateway, HttpError, Recorder } from "./gateway";
import { git, gitRun } from "./git";
import { T } from "./i18n";
import { allowedCommand, lf } from "./text";

interface Task { id: string; repo: string; branch: string; base_commit: string; kind: string; target: string | null; instruction: string; feedback: string | null; rounds: number }
interface State { status: string; submitted: boolean; feedback: string | null; rounds: number; error: string | null }

/** 이 PC·서버 문제로 멈춘 작업. 다시 대기시켜 다음에 이어서 진행. */
class Retry extends Error {}

export class Duty implements vscode.Disposable {
  private abort?: AbortController;
  private done?: Promise<void>;
  private root = "";
  private commits = 0;
  task?: string;
  text = "";
  private readonly changed = new vscode.EventEmitter<void>();
  readonly onChange = this.changed.event;
  /** 확인 간격(밀리초). 시험에서 단축. */
  pace = { task: 15_000, result: 4000, alive: 30_000 };

  constructor(private readonly agent: Agent, private readonly gw: Gateway, private readonly rec: Recorder, private readonly log: vscode.LogOutputChannel) {}
  dispose(): void { this.abort?.abort(); this.changed.dispose(); }
  get on(): boolean { return !!this.abort; }

  private say(text: string, task = this.task): void {
    this.text = text;
    this.task = task;
    this.log.info(T`AI 근무: ${task ? `${task} ` : ""}${text}`);
    this.agent.notify({ type: "duty", text: text && T`AI 근무 중 · ${task ? `${task} ` : ""}${text}` });
    this.changed.fire();
  }

  async start(): Promise<void> {
    if (this.on) throw new Error(T("이미 근무 중"));
    if (this.agent.busy) throw new Error(T("진행 중인 대화가 끝난 뒤 시작"));
    await this.agent.refresh();
    const me = this.agent.me, fs = vscode.workspace.workspaceFolders ?? [];
    if (me?.kind !== "ai") throw new Error(T("AI 팀원의 접속 키로 연결한 창에서만 사용 가능. 사람은 'AI 팀원에게 맡기기' 사용"));
    if (!vscode.workspace.isTrusted) throw new Error(T("신뢰하지 않은 폴더: 근무 불가"));
    if (!this.agent.store?.repo || fs.length !== 1) throw new Error(T("등록 저장소를 복제한 폴더 1개만 열고 시작"));
    this.root = fs[0].uri.fsPath;
    if (await gitRun(this.root, ["rev-parse", "--show-prefix"]).then(s => s.trim())) throw new Error(T("저장소의 최상위 폴더를 열고 시작"));
    if ((await gitRun(this.root, ["status", "--porcelain"])).trim() || vscode.workspace.textDocuments.some(d => d.isDirty && d.uri.scheme === "file"))
      throw new Error(T("저장·커밋하지 않은 변경 있음. AI 전용으로 복제한 폴더 사용 권장"));
    const abort = this.abort = new AbortController();
    this.say(T("작업 대기"), undefined);
    this.done = this.loop(abort.signal).catch(e => {
      this.log.error(T`AI 근무 중단: ${(e as Error).message}`);
      void vscode.window.showErrorMessage(T`Team Code: AI 근무 중단. ${(e as Error).message}`);
    }).finally(() => { this.abort = undefined; this.agent.duty = undefined; this.say("", undefined); });
  }
  /** 하던 작업은 다시 대기시키고 원래 브랜치로 복귀. */
  async stop(): Promise<void> {
    this.abort?.abort();
    await this.done;
  }

  private async loop(signal: AbortSignal): Promise<void> {
    while (!signal.aborted) {
      let t: Task | null = null;
      if ((await gitRun(this.root, ["status", "--porcelain", "--untracked-files=no"])).trim()) throw new Error(T("작업 폴더에 다른 변경 있음. 정리 후 다시 시작"));
      try {
        t = await this.gw.call<Task | null>("POST", `/api/duty/claim?store_id=${this.agent.store!.store_id}`);
        if (!t && this.text !== T("작업 대기")) this.say(T("작업 대기"), undefined);
      } catch (e) {
        if (e instanceof HttpError && [401, 403].includes(e.status)) throw e;              // 중지되었거나 권한이 없어짐
        this.say(T`서버 연결 대기 (${(e as Error).message.slice(0, 120)})`, undefined);
      }
      if (t) await this.work(t, signal);
      await sleep(t ? 0 : this.pace.task, signal);
    }
  }

  private async work(t: Task, signal: AbortSignal): Promise<void> {
    const back = await git(this.root, "symbolic-ref", "--short", "-q", "HEAD") || await git(this.root, "rev-parse", "HEAD");
    this.say(T("준비"), t.id);
    let owned = true, note = "";                                                           // owned: 아직 내가 처리 중인 작업
    try {
      await this.checkout(t);
      this.agent.newChat();
      let text = first(t), empty = false, refused = 0;
      for (;;) {
        const r = await this.turn(t, text, signal);
        if (signal.aborted) throw new Retry(T("근무 종료"));
        if (r.gone) { owned = false; note = r.gone; return; }
        if (r.error) throw new Retry(r.error);
        let diff: string;
        try { diff = await this.collect(t); } catch (e) { note = (e as Error).message; await this.release(t, note, false); owned = false; return; }
        if (!diff.trim()) {
          if (!empty) { empty = true; text = "아직 수정한 파일이 없음. 할 수 있는 작업이면 지금 파일을 수정하고, 할 수 없으면 막힌 이유만 답변"; continue; }
          await this.release(t, r.answer || T("수정한 내용 없음"), false);
          owned = false; note = T("해결하지 못함");
          return;
        }
        if (!await this.flushed()) throw new Retry(T("기록 전송 실패"));
        try {
          await this.gw.call("POST", `/api/duty/${t.id}/submit`, { diff, summary: r.answer }, 120_000);
        } catch (e) {
          if (!(e instanceof HttpError) || e.status !== 409) throw new Retry((e as Error).message);
          if (++refused > 2) { await this.release(t, T`제출할 수 없는 변경분: ${e.message}`, false); owned = false; note = T("제출 거절"); return; }
          text = `제출이 거절됨: ${e.message}\n원인을 고친 뒤 마무리`;
          continue;
        }
        owned = false;
        const s = await this.verdict(t, signal);
        if (!s) { note = T("근무 종료. 검증은 서버에서 계속"); return; }
        if (s.status !== "running") { note = s.status === "review" ? T("검증 통과, 사람의 검토 대기") : T`검증 실패로 종료${s.error ? `: ${s.error}` : ""}`; return; }
        owned = true;
        text = `제출한 변경분이 서버 검증을 통과하지 못함 (${s.rounds}회째). 원인을 고친 뒤 마무리\n\n<검증결과>\n${s.feedback ?? ""}\n</검증결과>`;
      }
    } catch (e) {
      note = (e as Error).message;
      if (owned) await this.release(t, note, true).catch(x => this.log.warn(T`작업 반납 실패 ${t.id}: ${(x as Error).message}`));     // 반납하지 못하면 기한 뒤 서버가 회수
      if (!(e instanceof Retry)) throw e;
    } finally {
      try { await this.leave(t, back); } finally { this.agent.duty = undefined; }
      this.say(note || T("완료"), t.id);
      this.say(T("작업 대기"), undefined);
    }
  }

  /** 대화 1회. 진행 중에는 기한을 연장하고, 사람이 작업을 취소하면 바로 중단. */
  private async turn(t: Task, text: string, signal: AbortSignal): Promise<Outcome & { gone?: string }> {
    let gone = "";
    const allow = vscode.workspace.getConfiguration("teamcode").get<string[]>("member.commands", []);
    this.agent.duty = { task: t.id, allow: c => allowedCommand(c, allow) };
    this.say(T("작업 중"), t.id);
    const alive = setInterval(() => void this.state(t).then(s => { if (s.status !== "running") throw new HttpError(404, s.error ?? T("작업 종료")); }).catch(e => {
      if (e instanceof HttpError && [401, 403, 404].includes(e.status)) { gone = e.message; this.agent.stop(); }
    }), this.pace.alive), stop = () => this.agent.stop();
    signal.addEventListener("abort", stop);
    try { return { ...await this.agent.run(text, "", t.id), gone }; } finally { clearInterval(alive); signal.removeEventListener("abort", stop); }
  }

  private state(t: Task): Promise<State> { return this.gw.call<State>("POST", `/api/duty/${t.id}/renew`); }
  private async release(t: Task, reason: string, retry: boolean): Promise<void> { await this.gw.call("POST", `/api/duty/${t.id}/release`, { reason: reason.slice(0, 5000), retry }); }

  /** 검증이 끝날 때까지 대기. 근무를 종료하면 undefined. */
  private async verdict(t: Task, signal: AbortSignal): Promise<State | undefined> {
    this.say(T("서버 검증 대기"), t.id);
    while (!signal.aborted) {
      await sleep(this.pace.result, signal);
      try {
        const s = await this.state(t);
        if (!["queued", "verifying"].includes(s.status)) return s;
      } catch (e) { if (e instanceof HttpError && [401, 403, 404].includes(e.status)) return { status: "failed", submitted: true, feedback: null, rounds: 0, error: e.message }; }
    }
    return undefined;
  }
  /** 대화 기록이 모두 서버에 저장된 뒤 제출. 노하우 요약에 사용하는 자료이므로 유실 방지. */
  private async flushed(): Promise<boolean> {
    for (let i = 0; i < 5 && this.rec.pending; i++) { await this.rec.flush(); if (this.rec.pending) await new Promise(r => setTimeout(r, 1000)); }
    return !this.rec.pending;
  }

  // ── 브랜치 ────────────────────────────────────────────
  private async checkout(t: Task): Promise<void> {
    const has = async () => !!await git(this.root, "rev-parse", "--verify", "-q", `${t.base_commit}^{commit}`);
    let why = "";
    for (const r of (await git(this.root, "remote")).split("\n").filter(Boolean)) {
      if (await has()) break;
      await gitRun(this.root, ["fetch", "--quiet", "--no-tags", r]).catch(e => { why = (e as Error).message; });
    }
    if (!await has()) throw new Retry(T`기준 커밋 ${t.base_commit.slice(0, 12)} 을 내려받지 못함. 이 PC 의 Git 접속 확인. ${why}`);
    let name = `ai/${t.id}`;
    const exists = (n: string) => git(this.root, "rev-parse", "--verify", "-q", `refs/heads/${n}`);
    if (await exists(name)) {
      // 근무를 종료한 사이 검증에 실패한 작업: 제출했던 내용에서 이어서 수정
      if (t.rounds) { await gitRun(this.root, ["checkout", "--quiet", name]); return await this.settled(); }
      for (let n = 2; await exists(name); n++) name = `ai/${t.id}-${n}`;                    // 이전 시도의 브랜치는 보존
    }
    await gitRun(this.root, ["checkout", "--quiet", "-b", name, t.base_commit]).catch(e => { throw new Retry((e as Error).message); });
    await this.settled();
  }

  /** 도구로 고친 파일과 명령이 바꾼 기존 파일만 커밋. 빌드 결과물 등 새로 생긴 다른 파일은 제외. 반환: 기준 커밋 대비 변경분. */
  private async collect(t: Task): Promise<string> {
    await this.commit(t);
    return await gitRun(this.root, ["diff", "--binary", "--no-color", "--no-ext-diff", "--no-textconv", "--ignore-submodules", "--src-prefix=a/", "--dst-prefix=b/", t.base_commit, "HEAD"]);
  }
  private async commit(t: Task): Promise<void> {
    await gitRun(this.root, ["add", "-u"]);
    for (const f of this.agent.touched()) if (fs.existsSync(path.join(this.root, f)))
      await gitRun(this.root, ["add", "--", f]).catch(e => this.log.warn(T`제출 제외 ${f}: ${(e as Error).message}`));          // .gitignore 대상 등
    if (!(await gitRun(this.root, ["diff", "--cached", "--name-only"])).trim()) return;
    await gitRun(this.root, ["-c", `user.name=${this.agent.me!.name}`, "-c", "user.email=ai@teamcode.invalid", "-c", "commit.gpgSign=false", "commit", "--quiet", "--no-verify", "-m",
      `${t.id} ${t.instruction.split("\n")[0].slice(0, 60)} (${++this.commits})`]);
  }
  /** 작업 내용은 이 PC 의 작업용 브랜치에 남기고 원래 위치로 복귀. */
  private async leave(t: Task, back: string): Promise<void> {
    if (!(await git(this.root, "symbolic-ref", "--short", "-q", "HEAD")).startsWith(`ai/${t.id}`)) return;
    await this.commit(t);
    await gitRun(this.root, ["checkout", "--quiet", back]);
    await this.settled();
  }
  /** 브랜치를 바꾼 뒤 VS Code 가 열린 문서를 새 내용으로 다시 읽을 때까지 대기. 이전 내용을 저장하는 상황 방지. */
  private async settled(): Promise<void> {
    for (let i = 0; i < 50; i++) {
      const old = vscode.workspace.textDocuments.filter(d => d.uri.scheme === "file" && !d.isDirty && !d.isClosed && inside(this.root, d.uri.fsPath)).filter(d => {
        try { return d.encoding === "utf8" && lf(fs.readFileSync(d.uri.fsPath, "utf8")).replace(/^\uFEFF/, "") !== lf(d.getText()); } catch { return false; }
      });
      if (!old.length) return;
      await new Promise(r => setTimeout(r, 200));
    }
    throw new Retry(T("VS Code 가 바뀐 파일을 다시 읽지 못함"));
  }
}

const inside = (dir: string, f: string) => { const r = path.relative(dir, f); return !!r && !r.startsWith("..") && !path.isAbsolute(r); };
const first = (t: Task) => [t.instruction, t.kind === "testgen" ? `(단위 테스트 생성 작업: 대상 ${t.target ?? "지시 참고"}. src/test 아래 파일만 수정)` : "",
  t.feedback ? `이전 제출의 검증 실패 내용:\n${t.feedback}` : ""].filter(Boolean).join("\n\n");
function sleep(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise(ok => {
    if (signal.aborted) return ok();
    const end = () => { clearTimeout(t); signal.removeEventListener("abort", end); ok(); }, t = setTimeout(end, ms);
    signal.addEventListener("abort", end);
  });
}
