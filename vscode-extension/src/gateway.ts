// 내부 서버(게이트웨이) 호출과 작업 기록 전송
import { randomUUID } from "node:crypto";
import * as vscode from "vscode";
import { lang, T } from "./i18n";
import { Collector, Msg } from "./text";

/** 접속한 구성원. 0.0.5 이하 서버에는 없는 기능이므로 사람으로 처리. */
export interface Me { name: string; role: string; kind: "human" | "ai"; runner?: string; about?: string; sponsor?: string }
export interface Member {
  id: number; name: string; role: string; kind: "human" | "ai"; active: boolean; repos: string[]; about: string; model: string | null; provider: string | null; external?: boolean;
  runner_name?: string; sponsor: string | null; seen_at: string | null; made?: number; tasks?: { waiting: number; working: number; review: number; approved: number; failed: number };
}
export interface Task { id: string; repo: string; user: string; status: string; instruction: string; assignee: string | null }
export interface TaskDetail extends Task {
  base_commit: string | null; rounds: number; summary: string | null; error: string | null; patch: { ai_diff: string; final_diff: string | null } | null;
  verification: { passed: boolean; checks: { name: string; status: string; detail: string }[] } | null;
  reviews: { user: string; decision: string; reason: string }[]; used: { id: number; title: string; outcome: string; author_kind: string }[];
}
export interface ClientConfig {
  min_extension: string; system: string; tools: unknown[]; max_context: number; max_steps: number; compact_ratio: number; blocked: string[]; max_tokens: number;
  /** Secure Coding 조언 대상 파일 이름의 끝부분. 0.1.2 이하 서버에는 없음. */
  secure?: string[];
}
export interface Model { name: string; model: string; provider: string; external: boolean; max_context: number }
export interface Store {
  store_id: number; repo: string | null; label: string; memories: number; failures: number; project_id: number | null;
  models: Model[]; modules: { id: number; name: string; owners: string[] }[];
}
export type Kind = "work" | "incident" | "history";
export interface Ref { id: number; title: string; outcome: "success" | "failure"; lesson: string | null; kind: Kind; by: string | null; ai?: boolean }
export interface Started { model: Model; knowledge: string; refs: Ref[]; rules: string; rule_count: number; rules_omitted: number; secure?: string }
/** 보안약점 1건. fp: 줄이 밀려도 같은 약점을 알아보는 값. */
export interface Finding { rule: string; item: string; level: "high" | "medium" | "low"; cwe: number | null; line: number; start: number; end: number; note: string; why: string; fix: string; fp: string; example?: string }
/** 수정안을 만든 파일의 과거 실패·결함과 모듈 규칙. text 는 AI 전달용. */
export interface Caution { text: string; rules: number; refs: Omit<Ref, "by" | "ai">[] }
export interface Memory extends Omit<Ref, "by" | "ai"> {
  author?: string | null; author_kind?: "human" | "ai";
  content: string; source_model: string | null; used: number; helped: number; judged: number; created_at: string; mine: boolean;
  paths: string[]; flags: string[]; flag_names: string[]; lesson_by: string | null;
}
export interface Rule {
  id: number; scope: "repo" | "module" | "project" | "org"; scope_name: string; module: string; text: string; status: "draft" | "active" | "retired";
  created_by: string; approved_by: string | null; can_approve: boolean;
}
export interface Impact {
  symbols: string[]; files: string[]; past: { id: number; title: string; lesson: string | null; kind: Kind }[];
  groups: { repo: string; module: string | null; owners: string[]; callers: { path: string; line: number; symbol: string; calls: string }[] }[];
}
/** 팀 대화의 글 1건. from: 보낸 구성원, to: 1:1 상대(null 이면 전체 대화방), called: 나를 부른 글. */
export interface TalkMsg {
  id: number; rev: number; from: string; kind: "human" | "ai"; to: string | null; text: string; refs: CodeRef[]; reply_to: number | null; via_ai: boolean;
  state: "ok" | "writing" | "failed" | "deleted"; mine: boolean; called: boolean; created_at: string;
  /** knowhow: 노하우에 물은 글과 답, note: 자동 정리 안내. 0.1.7 이하 서버는 보내지 않음. */
  bot?: "knowhow" | "note" | "task" | null; cases?: Case[];
  /** 맡긴 작업 번호. 진행 상태는 글에 표시. 서버 0.2.1.3 이상. */
  task?: string | null; task_state?: string | null;
}
/** 답의 근거로 쓴 노하우. */
export interface Case { id: number; title: string; outcome: "success" | "failure"; kind: string; lesson: string }
export interface CodeRef { path: string; start: number; end: number; code: string }
export interface Person { name: string; kind: "human" | "ai"; runner: string | null; about: string; role: string; me: boolean; external: boolean }
export interface Closed { outcome: "success" | "failure" | "unrated"; reason: string; memory: number | null }

export class HttpError extends Error {
  constructor(readonly status: number, message: string) { super(message); }
}

export class Gateway {
  private conn?: { url: string; key: string };
  constructor(private readonly secrets: vscode.SecretStorage) {}

  async load(): Promise<boolean> {
    const raw = await this.secrets.get("teamcode.connection");
    this.conn = raw ? JSON.parse(raw) : undefined;
    return !!this.conn;
  }
  get url(): string { return this.conn?.url ?? ""; }

  async connect(url: string, key: string): Promise<void> {
    const u = new URL(url.trim());
    if (u.protocol !== "http:" && u.protocol !== "https:") throw new Error(T("http 또는 https 주소 필요"));
    const next = { url: u.origin + u.pathname.replace(/\/+$/, ""), key: key.trim() };
    const old = this.conn;
    this.conn = next;
    try { await this.call("GET", "/v1/models"); } catch (e) { this.conn = old; throw e; }
    await this.secrets.store("teamcode.connection", JSON.stringify(next));
  }

  private async send(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<Response> {
    if (!this.conn) throw new Error(T("서버 연결 필요. 명령 팔레트에서 'Team Code: 서버 연결' 실행"));
    let r: Response;
    try {
      r = await fetch(this.conn.url + path, { method, signal, redirect: "error",
        headers: { Authorization: `Bearer ${this.conn.key}`, "X-TeamCode-Lang": lang, ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
        body: body === undefined ? undefined : JSON.stringify(body) });
    } catch (e) {
      if (signal?.aborted) throw e;
      throw new Error(T`서버 접속 실패 (${this.conn.url}): ${(e as { cause?: Error }).cause?.message ?? (e as Error).message}`);
    }
    if (!r.ok) {
      const text = await r.text();
      let detail = text;
      try { const d = JSON.parse(text).detail; detail = Array.isArray(d) ? d.map((x: { loc?: unknown[]; msg: string }) => `${(x.loc ?? []).slice(1).join(".")}: ${x.msg}`).join(", ") : String(d); } catch { /* JSON 이 아닌 오류 본문 */ }
      throw new HttpError(r.status, T`서버 응답 ${r.status}: ${(detail || r.statusText).slice(0, 600)}`);
    }
    return r;
  }

  async call<T>(method: string, path: string, body?: unknown, timeout = 60_000): Promise<T> {
    return await (await this.send(method, path, body, AbortSignal.timeout(timeout))).json() as T;
  }

  /** 스트리밍 요청. 오류 응답은 예외. */
  open(path: string, body: unknown, signal: AbortSignal): Promise<Response> { return this.send("POST", path, body, signal); }

  /** 서버가 배포하는 파일. 없으면 undefined. */
  async file(path: string): Promise<Response | undefined> {
    try { return await this.send("GET", path); } catch (e) {
      if (e instanceof HttpError && e.status === 404) return undefined;
      throw e;
    }
  }

  async chat(sid: string, all: Msg[], tools: unknown[], maxTokens: number, signal: AbortSignal, onText: (t: string, thinking: number) => void): Promise<Collector> {
    const messages = all.map(({ turn: _, ...m }) => m);
    const r = await this.send("POST", "/v1/chat/completions",
      { model: "teamcode-code", session_id: sid, messages, tools, max_tokens: maxTokens, stream: true, stream_options: { include_usage: true } }, signal);
    const out = new Collector(), dec = new TextDecoder();
    let buf = "";
    for await (const part of r.body as unknown as AsyncIterable<Uint8Array>) {
      buf += dec.decode(part, { stream: true });
      const lines = buf.split("\n");
      buf = lines.pop()!;
      for (const l of lines) onText(out.push(l.trimEnd()), out.reasoning);
    }
    if (buf.trim()) onText(out.push(buf.trim()), out.reasoning);
    return out;
  }
}

interface Job { id: string; path: string; body?: unknown }

/** 기록 전송 대기열. 서버가 잠시 꺼져도 유실되지 않도록 폴더별로 보관 후 순서대로 재전송. */
export class Recorder {
  private busy?: Promise<void>;
  private waiting = new Map<string, (r: unknown) => void>();
  constructor(private readonly gw: Gateway, private readonly state: vscode.Memento, private readonly log: vscode.LogOutputChannel) {}

  get pending(): number { return this.jobs.length; }
  private get jobs(): Job[] { return this.state.get<Job[]>("teamcode.outbox", []); }

  event(sid: string, seq: number, type: string, data: unknown): void {
    this.push({ id: randomUUID(), path: `/api/sessions/${sid}/events`, body: { events: [{ seq, type, data }] } });
  }
  /** 마감 결과. 서버에 닿지 않으면 undefined, 기록은 대기열에 유지. */
  async close(sid: string): Promise<Closed | undefined> {
    const job: Job = { id: randomUUID(), path: `/api/sessions/${sid}/close` };
    let result: unknown;
    this.waiting.set(job.id, r => { result = r; });
    this.push(job);
    await this.flush();
    this.waiting.delete(job.id);
    return result as Closed | undefined;
  }
  private push(j: Job): void {
    void this.state.update("teamcode.outbox", [...this.jobs, j]);
    void this.flush();
  }
  async flush(): Promise<void> {
    while (this.busy) await this.busy;
    if (!this.jobs.length) return;
    this.busy = this.run().finally(() => { this.busy = undefined; });
    await this.busy;
  }
  private async run(): Promise<void> {
    for (let j = this.jobs[0]; j; j = this.jobs[0]) {
      try {
        const r = await this.gw.call("POST", j.path, j.body);
        this.waiting.get(j.id)?.(r);
      } catch (e) {
        const st = e instanceof HttpError ? e.status : 0;
        if (![400, 404, 409, 413, 422].includes(st)) { this.log.warn(T`기록 전송 보류 ${this.jobs.length}건: ${(e as Error).message}`); return; }
        this.log.error(T`기록 폐기 ${j.path}: ${(e as Error).message}`);           // 재전송해도 같은 결과인 오류
      }
      await this.state.update("teamcode.outbox", this.jobs.slice(1));
    }
  }
}
