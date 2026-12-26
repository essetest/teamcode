// OpenCode 엔진 실행과 연결. 대화 진행·압축·하위 작업은 OpenCode, 모델 호출·도구 실행·기록은 이 확장이 담당
// OpenCode 에는 서버 주소와 API 키를 주지 않음: 이 PC 안의 중계 주소로만 요청하고 확장이 TeamCode 서버에 대신 전송
import { ChildProcess, spawn } from "node:child_process";
import { createHash, randomBytes } from "node:crypto";
import * as fs from "node:fs";
import * as http from "node:http";
import { AddressInfo } from "node:net";
import * as path from "node:path";
import { Readable, Transform } from "node:stream";
import { pipeline } from "node:stream/promises";
import { createGunzip } from "node:zlib";
import { ClientConfig, Gateway, HttpError, Model } from "./gateway";
import { ANSWER, T } from "./i18n";
import { Collector, Msg, plainText } from "./text";

export interface EngineHost {
  /** 도구 실행. 실패는 예외. */
  tool(name: string, args: Record<string, unknown>, callId: string, child: boolean): Promise<string>;
  /** 모델 응답 1개 완성. child: 하위 작업의 응답. */
  message(m: Msg, child: boolean, tokens: number): void;
  text(t: string, thinking: number): void;
  compacting(): void;
}
interface Run { sid: string; host: EngineHost; signal: AbortSignal; steps: number; max: number }
interface Ev { type: string; data?: { sessionID?: string; parentID?: string; error?: { message?: string }; [k: string]: unknown } }

export const PLATFORM = `${process.platform}-${process.arch}`;
const EXE = process.platform === "win32" ? "opencode.exe" : "opencode";

/** 실행 파일 준비: 미리 설치된 파일 → 내려받은 파일 → TeamCode 서버에서 내려받기(해시 확인). 서버에 없으면 undefined. */
export async function findBinary(gw: Gateway, dir: string, onStart: (mb: number) => void): Promise<string | undefined> {
  const fixed = process.env.TEAMCODE_OPENCODE;
  if (fixed && fs.existsSync(fixed)) return fixed;
  const r = await gw.file("/downloads/opencode/manifest.json");
  if (!r) return undefined;
  const m = await r.json() as { version: string; files: Record<string, { file: string; sha256: string; size: number }> };
  const f = m.files[PLATFORM];
  if (!f || !/^\d[\w.-]*$/.test(m.version) || !/^\w[\w.-]*$/.test(f.file)) return undefined;
  const home = path.join(dir, m.version), exe = path.join(home, EXE);
  if (fs.existsSync(exe)) return exe;
  onStart(Math.round(f.size / 1e6));
  const body = await gw.file(`/downloads/opencode/${f.file}`);
  if (!body?.body) throw new Error(T("OpenCode 실행 파일 내려받기 실패"));
  fs.mkdirSync(home, { recursive: true });
  const part = path.join(home, `${EXE}.${process.pid}.part`), hash = createHash("sha256");
  try {
    await pipeline(Readable.fromWeb(body.body as never), new Transform({ transform(c, _e, cb) { hash.update(c); cb(null, c); } }), createGunzip(), fs.createWriteStream(part, { mode: 0o755 }));
    if (hash.digest("hex") !== f.sha256) throw new Error(T("OpenCode 실행 파일 해시 불일치. 서버 관리자에게 문의"));
    fs.renameSync(part, exe);
  } finally { fs.rmSync(part, { force: true }); }
  return exe;
}

export class Engine {
  private relay?: http.Server;
  private proc?: ChildProcess;
  private url = "";
  private started = "";                          // 실행 중인 설정. 모델 목록·지시문이 바뀌면 다시 실행
  private readonly token = randomBytes(24).toString("hex");
  private readonly password = randomBytes(24).toString("hex");
  private session?: { id: string; model: string };
  private run?: Run;
  private states = new Map<string, unknown>();   // 외부 모델의 추론 기록. OpenCode 는 모르는 값이므로 도구 호출 번호로 보관 후 재전송
  private listeners = new Set<(e: Ev) => void>();
  private events?: AbortController;

  constructor(private readonly gw: Gateway, private readonly exe: string, private readonly plugin: string, private readonly data: string, private readonly log: (s: string) => void) {}

  reset(): void { this.session = undefined; this.states.clear(); }
  dispose(): void {
    this.events?.abort();
    this.proc?.kill();
    this.proc = undefined;
    this.relay?.close();
    this.relay?.closeAllConnections();
    this.relay = undefined;
    this.started = "";
  }

  /** 지시 1개 처리. 반환: 마지막 답변. prior: OpenCode 를 새로 시작할 때 함께 전달할 이전 대화. */
  async ask(sid: string, prompt: string, prior: () => string, root: string, cfg: ClientConfig, models: Model[], model: Model, host: EngineHost, signal: AbortSignal): Promise<string> {
    await this.start(root, cfg, models);
    const run: Run = this.run = { sid, host, signal, steps: 0, max: cfg.max_steps };
    const ref = { providerID: "teamcode", id: model.name };
    try {
      if (!this.session) {
        const s = await this.api<{ data: { id: string } }>("POST", "/api/session", { location: { directory: root }, model: ref, title: "Team Code" });
        this.session = { id: s.data.id, model: model.name };
        prompt = prior() + prompt;
      } else if (this.session.model !== model.name) {
        await this.api("POST", `/api/session/${this.session.id}/model`, { model: ref });
        this.session.model = model.name;
      }
      const id = this.session.id;
      const end = this.finished(id, signal, host);
      try { await this.api("POST", `/api/session/${id}/prompt`, { text: prompt }); } catch (e) { end.cancel(); throw e; }
      return await end.done;
    } finally {
      if (this.run === run) this.run = undefined;
    }
  }

  /** 본 작업과 하위 작업이 모두 끝날 때까지 대기. 하위 작업 결과가 도착하면 본 작업이 다시 시작되므로 잠시 확인 후 종료. */
  private finished(id: string, signal: AbortSignal, host: EngineHost): { done: Promise<string>; cancel(): void } {
    const busy = new Set<string>([id]), family = new Set([id]);
    let answer = "", error = "", timer: NodeJS.Timeout | undefined, cancel = () => {};
    const done = new Promise<string>((ok, fail) => {
      const stop = (f: () => void) => { clearTimeout(timer); this.listeners.delete(on); signal.removeEventListener("abort", abort); f(); };
      const abort = () => { for (const s of family) void this.api("POST", `/api/session/${s}/interrupt`, {}).catch(() => undefined); stop(() => fail(new Error(T("사용자 중단")))); };
      const settle = () => {
        clearTimeout(timer);
        if (!busy.size) timer = setTimeout(() => stop(() => (error ? fail(new Error(error)) : ok(answer))), family.size > 1 ? 1500 : 0);
      };
      const on = (e: Ev) => {
        const d = e.data ?? {}, s = d.sessionID;
        if (e.type === "teamcode.stopped") return stop(() => fail(new Error(T("OpenCode 엔진이 종료됨. 다시 시도"))));
        if (e.type === "session.created" && s && typeof d.parentID === "string" && family.has(d.parentID)) { family.add(s); return; }
        if (!s || !family.has(s)) return;
        if (e.type === "session.execution.started") { busy.add(s); clearTimeout(timer); if (s === id) error = ""; }
        else if (/^session\.execution\.(succeeded|failed|interrupted)$/.test(e.type)) {
          if (s === id && !e.type.endsWith("succeeded")) error = d.error?.message ?? T("OpenCode 실행 중단");
          busy.delete(s);
          settle();
        } else if (e.type === "session.text.ended" && s === id) answer = String(d.text ?? "");
        else if (e.type === "session.compaction.started" && s === id) host.compacting();
      };
      cancel = () => stop(() => ok(""));
      this.listeners.add(on);
      signal.addEventListener("abort", abort);
      if (signal.aborted) abort();
    });
    return { done, cancel: () => cancel() };
  }

  // ── OpenCode 실행 ─────────────────────────────────────
  private async start(root: string, cfg: ClientConfig, models: Model[]): Promise<void> {
    const key = JSON.stringify([root, cfg.system, cfg.tools, cfg.max_tokens, models.map(m => [m.name, m.max_context])]);
    if (this.proc && this.started === key) return;
    this.dispose();
    this.reset();
    const relay = await this.listen();
    fs.mkdirSync(this.data, { recursive: true });
    const deny = (action: string) => ({ action, resource: "*", effect: "deny" }), allow = (action: string) => ({ action, resource: "*", effect: "allow" });
    const config = {
      update: "disable", share: "disabled", automations: false, snapshots: false, formatter: false, lsp: false, warming: false,
      model: `teamcode/${models[0].name}`,
      // 허용 목록 방식: OpenCode 기본 제공 외부 서비스까지 모두 차단하고 TeamCode 중계만 사용
      policies: [{ action: "provider.use", resource: "*", effect: "deny" }, { action: "provider.use", resource: "teamcode", effect: "allow" }],
      providers: { teamcode: {
        name: "TeamCode", package: "@opencode/ai/providers/openai-compatible", settings: { baseURL: `${relay}/v1`, apiKey: this.token, timeout: false, headerTimeout: false, chunkTimeout: false },
        models: Object.fromEntries(models.map(m => [m.name, { name: m.model, capabilities: { tools: true, input: ["text"], output: ["text"] }, limit: { context: m.max_context, output: Math.min(cfg.max_tokens, Math.floor(m.max_context / 2)) } }])),
      } },
      // 파일 수정·명령의 승인은 확장 화면에서 처리
      permissions: [deny("*"), allow("teamcode_read"), allow("teamcode_write"), allow("subagent"), allow("skill")],
      agents: {
        explore: { description: "여러 파일을 넓게 찾아 결론만 돌려주는 읽기 전용 조사 담당", system: "코드 조사 담당. 파일을 수정하지 않고 도구로 찾은 사실만 `경로:줄번호` 근거와 함께 짧게 보고. " + ANSWER, permissions: [deny("*"), allow("teamcode_read")] },
        general: { permissions: [deny("*"), allow("teamcode_read"), allow("teamcode_write")] },
      },
      plugins: [{ package: this.plugin, options: { relay, token: this.token, system: cfg.system, tools: cfg.tools } }],
    };
    const dir = (n: string) => path.join(this.data, n);
    const env: NodeJS.ProcessEnv = {};
    for (const [k, v] of Object.entries(process.env)) if (!/^(OPENCODE|XDG|.*(API_KEY|TOKEN|SECRET|PASSWORD))/i.test(k)) env[k] = v;
    Object.assign(env, {
      XDG_DATA_HOME: dir("data"), XDG_CONFIG_HOME: dir("config"), XDG_CACHE_HOME: dir("cache"), XDG_STATE_HOME: dir("state"),   // 개인용 OpenCode 설정과 분리
      OPENCODE_PASSWORD: this.password, OPENCODE_CONFIG_CONTENT: JSON.stringify(config), OPENCODE_CLIENT: "team-code",
      OPENCODE_DISABLE_MODELS_FETCH: "1", OPENCODE_DISABLE_AUTOUPDATE: "1", OPENCODE_DISABLE_FREE_MODELS: "1", OPENCODE_DISABLE_PROJECT_CONFIG: "1",
      OPENCODE_DISABLE_CLAUDE_CODE: "1", OPENCODE_DISABLE_FILEWATCHER: "1", OPENCODE_DISABLE_FFF: "1", NO_PROXY: "127.0.0.1,localhost", no_proxy: "127.0.0.1,localhost",
    });
    const p = this.proc = spawn(this.exe, ["serve", "--hostname", "127.0.0.1", "--port", "0"], { cwd: root, env, windowsHide: true, stdio: ["ignore", "pipe", "pipe"] });
    let out = "";
    const url = await new Promise<string>((ok, fail) => {
      const t = setTimeout(() => fail(new Error(T`OpenCode 시작 시간 초과: ${out.slice(-400)}`)), 60_000);
      const read = (b: Buffer) => {
        out = (out + b.toString()).slice(-4000);
        const m = /listening on (http:\/\/127\.0\.0\.1:\d+)/.exec(out);
        if (m) { clearTimeout(t); ok(m[1]); }
      };
      p.stdout!.on("data", read);
      p.stderr!.on("data", read);
      p.on("error", e => { clearTimeout(t); fail(new Error(T`OpenCode 실행 실패: ${e.message}`)); });
      p.on("exit", c => {
        clearTimeout(t);
        fail(new Error(T`OpenCode 종료 (코드 ${c}): ${out.slice(-400)}`));
        if (this.proc !== p) return;
        this.proc = undefined;
        this.emit({ type: "teamcode.stopped" });
      });
    }).catch(e => { p.kill(); if (this.proc === p) this.proc = undefined; throw e; });
    this.url = url;
    await this.subscribe();
    this.started = key;
    this.log(T`OpenCode 실행: ${this.exe}`);
  }

  private async api<T>(method: string, p: string, body?: unknown): Promise<T> {
    const r = await fetch(this.url + p, { method, headers: { authorization: this.auth, "content-type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body), signal: AbortSignal.timeout(60_000) });
    const text = await r.text();
    if (!r.ok) throw new Error(T`OpenCode 응답 ${r.status}: ${text.slice(0, 400)}`);
    return (text ? JSON.parse(text) : undefined) as T;
  }
  private get auth(): string { return "Basic " + Buffer.from(`opencode:${this.password}`).toString("base64"); }
  private emit(e: Ev): void { for (const f of [...this.listeners]) f(e); }

  private async subscribe(): Promise<void> {
    const abort = this.events = new AbortController();
    const r = await fetch(`${this.url}/api/event`, { headers: { authorization: this.auth }, signal: abort.signal });
    if (!r.ok || !r.body) throw new Error(T`OpenCode 이벤트 연결 실패: ${r.status}`);
    void (async () => {
      const dec = new TextDecoder();
      let buf = "";
      try {
        for await (const c of r.body as unknown as AsyncIterable<Uint8Array>) {
          buf += dec.decode(c, { stream: true });
          for (let i; (i = buf.indexOf("\n\n")) >= 0; buf = buf.slice(i + 2)) {
            const l = buf.slice(0, i).split("\n").find(x => x.startsWith("data:"));
            if (l) this.emit(JSON.parse(l.slice(5)));
          }
        }
      } catch (e) { if (!abort.signal.aborted) this.log(T`OpenCode 이벤트 연결 끊김: ${(e as Error).message}`); }
      if (!abort.signal.aborted) { this.started = ""; this.emit({ type: "teamcode.stopped" }); }
    })();
  }

  // ── 중계: OpenCode → 확장 → TeamCode 서버 ─────────────
  private async listen(): Promise<string> {
    const s = this.relay = http.createServer((q, r) => void this.serve(q, r).catch(e => {
      const st = e instanceof HttpError ? e.status : 500;
      if (r.headersSent) { r.destroy(); return; }
      r.writeHead(st, { "content-type": "application/json" });
      r.end(JSON.stringify(q.url === "/tool" ? { error: (e as Error).message } : { error: { message: (e as Error).message, type: "teamcode", code: st } }));
    }));
    s.requestTimeout = 0;
    await new Promise<void>((ok, fail) => { s.once("error", fail); s.listen(0, "127.0.0.1", ok); });
    return `http://127.0.0.1:${(s.address() as AddressInfo).port}`;
  }

  private async serve(q: http.IncomingMessage, r: http.ServerResponse): Promise<void> {
    if (q.headers.authorization !== `Bearer ${this.token}`) throw new HttpError(401, T("인증 오류"));
    const parts: Buffer[] = [];
    for await (const c of q) parts.push(c as Buffer);
    const body = JSON.parse(Buffer.concat(parts).toString() || "{}"), run = this.run;
    if (!run || run.signal.aborted) throw new HttpError(400, T("진행 중인 작업 없음"));
    if (q.url === "/tool") {
      const text = await run.host.tool(body.name, body.args ?? {}, String(body.call), body.session !== this.session?.id);
      r.writeHead(200, { "content-type": "application/json" });
      r.end(JSON.stringify({ text }));
      return;
    }
    if (q.url !== "/v1/chat/completions") throw new HttpError(404, T("없는 주소"));
    if (++run.steps > run.max * 2) throw new HttpError(400, T`최대 단계 ${run.max * 2}회 초과`);
    const child = q.headers["x-opencode-session"] !== this.session?.id, primary = (q.headers["x-teamcode-kind"] ?? "primary") === "primary";
    const messages = (body.messages as Record<string, unknown>[]).map(m => this.toGateway(m));
    const up = await this.gw.open("/v1/chat/completions", { model: body.model, session_id: run.sid, messages, ...(body.tools?.length ? { tools: body.tools } : {}),
      max_tokens: body.max_completion_tokens ?? body.max_tokens, stream: true, stream_options: { include_usage: true } }, run.signal);
    r.writeHead(200, { "content-type": "text/event-stream" });
    const beat = setInterval(() => r.write(": 대기\n\n"), 15_000);          // 긴 생각 중 연결 유지
    const got = new Collector(), dec = new TextDecoder();
    let buf = "";
    try {
      for await (const c of up.body as unknown as AsyncIterable<Uint8Array>) {
        r.write(c);
        buf += dec.decode(c, { stream: true });
        const lines = buf.split("\n");
        buf = lines.pop()!;
        for (const l of lines) {
          const t = got.push(l.trimEnd());
          if (primary && !child) run.host.text(t, got.reasoning);
        }
      }
      if (buf.trim()) got.push(buf.trim());
    } finally { clearInterval(beat); }
    r.end();
    const m = got.message();
    if (m.provider_state && m.tool_calls) this.states.set(m.tool_calls[0].id, m.provider_state);
    if (primary) run.host.message(m, child, got.tokens);
  }

  private toGateway(m: Record<string, unknown>): Msg {
    const calls = m.tool_calls as Msg["tool_calls"], out: Msg = { role: m.role as Msg["role"], content: plainText(m.content) };
    if (calls?.length) {
      out.tool_calls = calls;
      const state = this.states.get(calls[0].id);
      if (state) out.provider_state = state;
    }
    if (m.tool_call_id) out.tool_call_id = String(m.tool_call_id);
    return out;
  }
}
