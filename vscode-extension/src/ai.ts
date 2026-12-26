// AI 연결: 메인 AI 와 AI 팀원이 쓸 AI 서비스 등록·시험·지정. 연결 정보와 키는 서버에만 저장
import * as vscode from "vscode";
import { Agent } from "./agent";
import { Gateway, HttpError } from "./gateway";
import { T } from "./i18n";

interface Used { version: string | null; connection: string; model: string; external: boolean; ready: boolean }
interface Connection {
  name: string; title: string; external: boolean; ready: boolean; source: "server" | "screen" | "config"; base_url?: string; key_hint?: string | null; key_error?: boolean;
  used_by?: string[]; allow_default?: boolean; projects?: string[];
}
interface Service { id: string; title: string; group: string; preset?: string; url?: string; external?: boolean; note: string }
export interface AiStatus {
  external_enabled: boolean; can_edit: boolean; main: Used & { blocked?: string[] }; knowhow?: Used & { inherits: boolean; blocked?: string[] }; connections: Connection[]; services: Service[]; projects: { name: string; repos: string[] }[];
  members: { id: number; name: string; runner: string; runner_name: string; active: boolean; inherits: boolean; ai: Used | null; blocked?: string[] }[];
}
interface AiModel { id: string; title?: string; context?: number; tools?: boolean; price_in?: number; price_out?: number }
type Item<T> = vscode.QuickPickItem & { v?: T };

const at = (name: string) => `/api/ai/connections/${encodeURIComponent(name)}`;
const who = (x: Used | null) => x ? `${x.model} · ${x.connection}${x.external ? T(" · 외부 전송") : ""}${x.ready ? "" : T(" · 연결 안 됨")}` : T("지정한 모델이 폐기됨");
const OFF = T("외부 AI 전송이 꺼져 있음. ① 서버에서 ~/teamcode/teamcode.sh external on 실행 ② 여기서 다시 연결 ③ 코드를 보내도 되는 프로젝트 허용");
const pick = async <T>(title: string, items: Item<T>[], placeHolder = ""): Promise<T | undefined> =>
  (await vscode.window.showQuickPick(items, { title, placeHolder, ignoreFocusOut: true, matchOnDescription: true, matchOnDetail: true }))?.v;
const line = (label: string) => ({ label, kind: vscode.QuickPickItemKind.Separator });
const input = (title: string, o: vscode.InputBoxOptions = {}) => vscode.window.showInputBox({ title, ignoreFocusOut: true, ...o });

export class Ai {
  constructor(private readonly gw: Gateway, private readonly agent: Agent) {}

  status(): Promise<AiStatus> { return this.gw.call<AiStatus>("GET", "/api/ai"); }

  /** 메인 AI 가 연결되지 않았으면 대화창 위에 안내. */
  async check(): Promise<void> {
    let text = "";
    if (this.agent.me?.kind === "human") {
      const s = await this.status().catch(() => undefined);               // 0.1.5 이하 서버에는 없는 기능
      if (s && !s.main.ready) text = T`메인 AI 연결 안 됨: ${s.main.model}${s.can_edit ? "" : T(". 관리자에게 AI 연결 요청")}`;
      else if (s && this.agent.store && !this.agent.store.models.length) text = T`이 저장소에서 사용할 수 있는 AI 없음. ${s.main.connection} 로의 전송 허용 필요`;
    }
    this.agent.notify({ type: "ai", text });
  }

  async open(): Promise<void> {
    let s: AiStatus;
    try { s = await this.status(); } catch (e) {
      if (!(e instanceof HttpError && e.status === 404)) throw e;
      throw new Error(T("이 서버는 AI 연결 화면을 지원하지 않음. 서버를 0.1.6 이상으로 업그레이드"));
    }
    if (!s.can_edit) void vscode.window.showInformationMessage(T("Team Code: AI 연결 변경은 관리자만 가능. 현재 상태만 표시"));
    const items: Item<() => Promise<void>>[] = [line(T("누가 어떤 AI 를 쓰는지 (선택하면 변경)")),
      { label: T("$(server-process) 메인 AI"), description: who(s.main), detail: s.main.blocked?.length ? T`외부 전송이 허용되지 않은 저장소: ${s.main.blocked.slice(0, 5).join(", ")}` : undefined, v: () => this.assign(s, "main", T("메인 AI")) },
      ...(s.knowhow ? [{ label: T("$(book) 노하우 AI"), description: `${s.knowhow.inherits ? T("메인 AI 와 동일 · ") : ""}${who(s.knowhow)}`,
        detail: !s.knowhow.inherits && s.knowhow.blocked?.length ? T`외부 전송이 허용되지 않은 저장소: ${s.knowhow.blocked.slice(0, 5).join(", ")}` : T("노하우 추출, 요약, 노하우 질문에 답변"), v: () => this.assign(s, "knowhow", T("노하우 AI")) }] : []),
      ...s.members.map(m => ({ label: `$(hubot) ${m.name}`, description: `${m.runner_name}${m.active ? "" : T(" · 중지")} · ${m.inherits ? T("메인 AI 와 동일 · ") : ""}${who(m.ai)}`,
        detail: m.blocked?.length ? T`외부 전송이 허용되지 않은 저장소: ${m.blocked.slice(0, 5).join(", ")}` : undefined,
        v: m.runner === "mcp" ? () => Promise.reject(new Error(T("외부 AI 프로그램 팀원은 그 프로그램(Claude Code, Codex 등)에서 AI 를 선택"))) : () => this.assign(s, m.name, m.name) })),
      line(T("연결된 AI 서비스 (선택하면 시험·변경·삭제)")),
      ...s.connections.map(c => ({ label: `$(${c.external ? "cloud" : "server"}) ${c.title}`, description: `${c.name} · ${c.external ? T("외부") : T("사내")} · ${c.ready ? T("연결 정보 있음") : c.key_error ? T("키 다시 입력 필요") : c.external && !s.external_enabled ? T("외부 전송 꺼짐") : T("연결 안 됨")}`,
        detail: c.base_url, v: () => this.manage(s, c) })),
      ...(s.can_edit ? [{ label: T("$(add) 새 AI 서비스 연결"), description: T("로컬 AI, Claude, OpenAI, Gemini, OpenRouter, OpenAI 호환 API"), v: () => this.connect(s) }] : [])];
    const run = await pick(T("AI 연결"), items, s.external_enabled ? T("외부 AI 전송: 허용") : T("외부 AI 전송: 꺼짐 (사내 AI 만 사용 가능)"));
    if (!run || !s.can_edit) return;
    await run();
  }

  /** 새 AI 서비스 연결(/connect). */
  async start(): Promise<void> {
    if (!this.agent.store) await this.agent.refresh();
    const s = await this.status().catch(e => { throw e instanceof HttpError && e.status === 404 ? new Error(T("이 서버는 AI 연결 화면을 지원하지 않음. 서버를 0.1.6 이상으로 업그레이드")) : e; });
    if (!s.can_edit) throw new Error(T("AI 연결은 관리자만 가능. 지금 쓸 수 있는 AI 는 /models 에서 선택"));
    await this.connect(s);
  }

  /** 이미 연결한 서비스의 다른 모델을 모델 목록에 추가하고 선택(/models). */
  async add(): Promise<void> {
    const s = await this.status(), c = await pick(T("모델을 추가할 AI 서비스"), [...s.connections.map(c => ({ label: `$(${c.external ? "cloud" : "server"}) ${c.title}`, description: `${c.name}${c.external && !s.external_enabled ? T(" · 외부 전송 꺼짐") : c.ready ? "" : T(" · 연결 안 됨")}`, detail: c.base_url, v: c }))]);
    if (!c) return;
    if (c.external && !s.external_enabled) throw new Error(OFF);
    const m = await this.model(c.name);
    if (m && await this.test(c.name, m.id, true)) await this.offer(c.name, m, c.external && !c.allow_default && !c.projects?.length);
  }

  /** 모델 목록에 추가 → 필요하면 전송 허용 → 이 대화에서 선택. */
  private async offer(connection: string, m: AiModel, allow: boolean): Promise<void> {
    const name = await this.use("offer", connection, m);
    if (allow) await this.allow(connection);
    await this.choose(name, m);
  }
  private async choose(name: string, m: AiModel): Promise<void> {
    await this.agent.refresh();
    const x = this.agent.store?.models.find(x => x.name === name);
    if (x) await vscode.commands.executeCommand("teamcode.model", x);
    else void vscode.window.showWarningMessage(T`Team Code: ${m.title ?? m.id} 연결 완료. 이 저장소에서 외부로 전송하는 것이 허용되지 않아 목록에 표시하지 않음. /ai 에서 연결을 골라 '외부 전송 허용 범위' 변경`);
  }

  /** 서비스 선택 → 주소·키 → 모델 → 시험 → 메인 AI 또는 AI 팀원에 지정. */
  async connect(s: AiStatus): Promise<void> {
    const groups = [...new Set(s.services.map(x => x.group))];
    const x = await pick(T("연결할 AI 서비스"), groups.flatMap(g => [line(g), ...s.services.filter(y => y.group === g).map(y => ({ label: y.title, detail: y.note, v: y }))]) as Item<Service>[]);
    if (!x) return;
    const external = !!x.preset || !!x.external, used = new Set(s.connections.map(c => c.name));
    if (external && !s.external_enabled) throw new Error(OFF);
    let free = x.id;
    for (let n = 2; used.has(free); n++) free = `${x.id}-${n}`;
    const name = await input(T("연결 이름"), { value: free, prompt: T("영문 소문자, 숫자, - 사용") });
    if (!name) return;
    let base_url: string | undefined;
    if (!x.preset) {
      base_url = await input(T("AI 서버 주소"), { value: x.url || (external ? "https://" : "http://"), prompt: T("이 PC 가 아니라 TeamCode 서버에서 접속할 수 있는 주소. localhost 는 TeamCode 서버를 설치한 장비") });
      if (!base_url) return;
    }
    const api_key = await this.key(external);
    if (api_key === undefined) return;
    const r = await this.gw.call<{ name: string }>("POST", "/api/ai/connections", { service: x.id, name, base_url, api_key });
    const m = await this.model(r.name);
    if (!m) { void vscode.window.showInformationMessage(T("Team Code: 연결 저장 완료. 사용할 모델은 'AI 연결 설정'에서 지정")); return; }
    if (!await this.test(r.name, m.id, true)) return;
    const list = { label: T("모델 목록에 추가"), description: T("대화할 때 /models 에서 골라 사용. 메인 AI 는 그대로 유지"), v: "offer" }, main = { label: T("메인 AI"), description: T("팀 전체의 기본 AI. 질문, 코드 수정, 담당을 정하지 않은 작업"), v: "main" };
    const target = await pick(T("이 AI 를 어디에 사용할까요?"), [...(s.main.ready ? [list, main] : [main, list]),
      ...(s.knowhow ? [{ label: T("노하우 AI"), description: T("노하우 추출, 요약, 노하우 질문에 답변"), v: "knowhow" }] : []),
      ...s.members.filter(t => t.runner !== "mcp").map(t => ({ label: t.name, description: T`AI 팀원 · ${t.runner_name}`, v: t.name }))]);
    if (!target) return;
    if (target === "offer") return this.offer(r.name, m, external);
    const version = await this.use(target, r.name, m);
    if (external) await this.allow(r.name);
    if (target === "main") await this.choose(version, m);
  }

  private key(required: boolean): Thenable<string | undefined> {
    return input(required ? T("API 키") : T("API 키 (없으면 빈 값으로 Enter)"), { password: true, prompt: T("서버에 암호화해 저장. 이 PC 에는 저장하지 않음"), validateInput: v => required && !v.trim() ? T("API 키 필요") : undefined });
  }

  private async model(name: string): Promise<AiModel | undefined> {
    let found: AiModel[] = [], why = "";
    try {
      found = await vscode.window.withProgress({ location: vscode.ProgressLocation.Notification, title: T("Team Code: 모델 목록 확인 중") }, () => this.gw.call<AiModel[]>("GET", `${at(name)}/models`));
    } catch (e) { why = (e as Error).message; }
    const direct = { id: "\0" }, note = (m: AiModel) => [m.context ? T`입력 ${m.context.toLocaleString()} 토큰` : "", m.tools === false ? T("도구 호출 안 됨") : ""].filter(Boolean).join(" · ");
    const m = await pick<AiModel>(T("모델 선택"), [...found.map(x => ({ label: x.title ?? x.id, description: note(x), v: x })), ...(name === "local" ? [] : [{ label: T("$(edit) 모델 이름 직접 입력"), v: direct }])], why || T`${found.length}개`);
    if (m !== direct) return m;
    const id = await input(T("모델 이름"), { prompt: T("서비스에 등록된 이름 그대로 입력") });
    return id?.trim() ? { id: id.trim() } : undefined;
  }

  /** 답변과 도구 호출 확인. ask: 실패해도 사용할지 확인. 반환: 계속 진행 여부. */
  private async test(name: string, model: string, ask = false): Promise<boolean> {
    let text = "", good = false;
    try {
      const r = await vscode.window.withProgress({ location: vscode.ProgressLocation.Notification, title: T`Team Code: ${model || name} 시험 중` },
        () => this.gw.call<{ seconds: number; tools: boolean }>("POST", `${at(name)}/test`, { model }, 200_000));
      good = r.tools;
      text = good ? T`연결 정상: ${r.seconds}초, 도구 호출 가능` : T`답변은 정상(${r.seconds}초), 도구 호출 안 됨. 코드 수정과 작업 처리가 실패할 수 있음`;
    } catch (e) { text = T`시험 실패: ${(e as Error).message}`; }
    if (good || !ask) { void vscode.window[good ? "showInformationMessage" : "showWarningMessage"](`Team Code: ${text}`); return good; }
    return await vscode.window.showWarningMessage(text, { modal: true }, T("그래도 사용")) === T("그래도 사용");
  }

  private async use(target: string, connection: string, m: AiModel): Promise<string> {
    const r = await this.gw.call<{ version: string }>("POST", "/api/ai/assign", { target, connection, model: m.id, context: m.context, price_in: m.price_in, price_out: m.price_out });
    void vscode.window.showInformationMessage(`Team Code: ${target === "main" ? T("메인 AI") : target === "knowhow" ? T("노하우 AI") : target === "offer" ? T("모델 목록에 추가") : target} → ${m.title ?? m.id} (${connection})`);
    await this.agent.refresh().catch(() => undefined);
    return r.version;
  }

  private async assign(s: AiStatus, target: string, title: string): Promise<void> {
    const same = "\0same", add = "\0add";
    const c = await pick(T`${title} 가 사용할 AI`, [...(target === "main" ? [] : [{ label: T("$(server-process) 메인 AI 와 동일"), description: who(s.main), v: same }]),
      ...s.connections.map(c => ({ label: `$(${c.external ? "cloud" : "server"}) ${c.title}`, description: `${c.name}${c.external && !s.external_enabled ? T(" · 외부 전송 꺼짐") : ""}`, detail: c.base_url, v: c.name })),
      { label: T("$(add) 새 AI 서비스 연결"), v: add }]);
    if (!c) return;
    if (c === add) return this.connect(s);
    if (c === same) {
      await this.gw.call("POST", "/api/ai/assign", { target });
      void vscode.window.showInformationMessage(T`Team Code: ${title} → 메인 AI 와 동일`);
      return;
    }
    const external = s.connections.find(x => x.name === c)!.external;
    if (external && !s.external_enabled) throw new Error(OFF);
    const m = await this.model(c);
    if (!m || !await this.test(c, m.id, true)) return;
    await this.use(target, c, m);
    const now = await this.status(), left = target === "main" ? now.main.blocked : target === "knowhow" ? now.knowhow?.blocked : now.members.find(x => x.name === target)?.blocked;
    const got = now.connections.find(x => x.name === c)!;
    if (external && (left?.length || !got.allow_default && !got.projects?.length)) await this.allow(c);
  }

  private async manage(s: AiStatus, c: Connection): Promise<void> {
    if (c.name === "local") {
      const run = await pick(c.title, [{ label: T("$(beaker) 연결 시험"), v: true }, { label: T("$(info) 주소 변경 방법"), detail: T("서버의 .env 에서 TEAMCODE_LLM_URL 변경 → teamcode.sh up"), v: false }]);
      if (run) await this.test("local", "");
      return;
    }
    const run = await pick(`${c.title} (${c.name})`, [
      { label: T("$(beaker) 연결 시험"), v: async () => { const m = await this.model(c.name); if (m) await this.test(c.name, m.id); } },
      { label: T("$(key) API 키 변경"), description: c.key_hint ? T`현재 …${c.key_hint}` : "", v: async () => { const api_key = await this.key(c.external); if (api_key !== undefined) await this.save(c.name, { api_key }); } },
      ...(c.source === "screen" && !s.services.some(x => x.preset === c.name) && c.base_url ? [{ label: T("$(link) 주소 변경"), description: c.base_url, v: async () => {
        const base_url = await input(T("AI 서버 주소"), { value: c.base_url });
        if (!base_url || base_url === c.base_url) return;
        const api_key = await this.key(!!c.key_hint);
        if (api_key !== undefined) await this.save(c.name, { base_url, api_key: api_key || undefined });
      } }] : []),
      ...(c.external ? [{ label: T("$(shield) 외부 전송 허용 범위"), description: [...(c.projects ?? []), c.allow_default ? T("그 밖의 저장소") : ""].filter(Boolean).join(", ") || T("허용한 곳 없음"), v: () => this.allow(c.name) }] : []),
      ...(c.source === "screen" ? [{ label: T("$(trash) 연결 삭제"), description: c.used_by?.length ? T`사용 중: ${c.used_by.join(", ")}` : "", v: async () => {
        if (await vscode.window.showWarningMessage(T`AI 연결 삭제: ${c.name}`, { modal: true, detail: T("저장된 키와 전송 허용도 함께 삭제") }, T("삭제")) !== T("삭제")) return;
        await this.gw.call("DELETE", at(c.name));
        await this.agent.refresh().catch(() => undefined);
      } }] : [])] as Item<() => Promise<void>>[]);
    await run?.();
  }

  private async save(name: string, body: object): Promise<void> {
    await this.gw.call("POST", at(name), body);
    void vscode.window.showInformationMessage(T`Team Code: ${name} 변경 완료`);
    await this.agent.refresh().catch(() => undefined);
  }

  /** 프로젝트별 외부 전송 허용. 취소하면 변경 없음. */
  private async allow(name: string): Promise<void> {
    const s = await this.status(), c = s.connections.find(x => x.name === name)!;
    const got = await vscode.window.showQuickPick([{ label: T("프로젝트에 속하지 않은 저장소와 개인 폴더"), picked: !!c.allow_default, project: "" },
      ...s.projects.map(p => ({ label: T`프로젝트 ${p.name}`, description: p.repos.join(", "), picked: !!c.projects?.includes(p.name), project: p.name }))],
      { title: T`${c.title} 로 보내도 되는 범위`, placeHolder: T("선택한 저장소의 지시, 코드, 노하우가 외부 서비스로 전송됨"), canPickMany: true, ignoreFocusOut: true });
    if (got) await this.save(name, { projects: got.map(g => g.project).filter(Boolean), allow_default: got.some(g => !g.project) });
  }
}
