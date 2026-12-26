// 팀 대화: 새 글 확인, 보내기, 알림. 같은 저장소를 쓰는 사람과 AI 팀원이 대상
import * as vscode from "vscode";
import { Agent } from "./agent";
import { CodeRef, Gateway, HttpError, Person, TalkMsg } from "./gateway";

export type TalkState =
  | { type: "talk"; on: false; why: string }
  | { type: "talk"; on: true; people: Person[]; unread: Record<string, number>; reads: Record<string, number> }
  | { type: "talkMsgs"; messages: TalkMsg[]; reset: boolean };

/** 글이 속한 대화방. 빈 값: 전체 대화방, 그 외: 1:1 상대 이름. */
export const roomOf = (m: Pick<TalkMsg, "to" | "from" | "mine">): string => (m.to === null ? "" : m.mine ? m.to : m.from);

export class Talk implements vscode.Disposable {
  private store = 0;
  private rev = 0;
  private msgs = new Map<number, TalkMsg>();
  private reads: Record<string, number> = {};
  people: Person[] = [];
  private why = "서버 연결 필요";
  private timer?: NodeJS.Timeout;
  private busy?: Promise<void>;
  /** 지금 화면에 보이는 대화방. 보고 있지 않으면 undefined. */
  private seen?: string;
  private readonly changed = new vscode.EventEmitter<TalkState>();
  readonly onChange = this.changed.event;
  /** 확인 간격(밀리초). now: 화면을 보거나 AI 답을 기다릴 때. */
  pace = { now: 2500, idle: 15_000 };

  constructor(private readonly gw: Gateway, private readonly agent: Agent, private readonly log: vscode.LogOutputChannel) {}
  dispose(): void { clearTimeout(this.timer); this.store = 0; this.changed.dispose(); }

  /** 저장소나 계정이 바뀌면 처음부터 다시 조회. */
  async reload(): Promise<void> {
    clearTimeout(this.timer);
    const st = this.agent.store;
    this.store = 0;
    await this.busy;
    this.rev = 0;
    this.msgs.clear();
    this.reads = {};
    this.people = [];
    this.why = !st ? "서버 연결 필요" : this.agent.me?.kind === "ai" ? "AI 팀원 계정에서는 사용하지 않음" : !st.repo ? "서버에 등록한 저장소를 열면 팀원과 대화 가능. 관리자에게 저장소 등록 요청" : "";
    if (!this.why) { this.store = st!.store_id; await this.poll(); }
    else this.changed.fire(this.state());
  }

  state(): TalkState { return this.why ? { type: "talk", on: false, why: this.why } : { type: "talk", on: true, people: this.people, unread: this.unread(), reads: this.reads }; }
  all(): TalkState { return { type: "talkMsgs", messages: [...this.msgs.values()].sort((a, b) => a.id - b.id), reset: true }; }
  get(id: number): TalkMsg | undefined { return this.msgs.get(id); }
  unread(): Record<string, number> {
    const out: Record<string, number> = {};
    for (const m of this.msgs.values()) if (!m.mine && m.state !== "deleted" && m.state !== "writing" && m.id > (this.reads[roomOf(m)] ?? 0)) out[roomOf(m)] = (out[roomOf(m)] ?? 0) + 1;
    return out;
  }
  get count(): number { return Object.values(this.unread()).reduce((a, b) => a + b, 0); }

  poll(): Promise<void> {
    return this.busy ??= this.fetch().finally(() => { this.busy = undefined; });
  }
  private async fetch(): Promise<void> {
    clearTimeout(this.timer);
    const id = this.store, first = !this.rev;
    if (!id) return;
    try {
      if (first || Math.random() < 0.05) this.people = await this.gw.call<Person[]>("GET", `/api/talk/people?store_id=${id}`);
      const r = await this.gw.call<{ messages: TalkMsg[]; rev: number; reads: Record<string, number> }>("GET", `/api/talk?store_id=${id}&after=${this.rev}`, undefined, 20_000);
      if (id !== this.store) return;
      const fresh = r.messages.filter(m => this.msgs.get(m.id)?.rev !== m.rev || this.msgs.get(m.id)?.state !== m.state);
      for (const m of fresh) {
        const before = this.msgs.get(m.id);
        this.msgs.set(m.id, m);
        if (!first && m.state !== "writing" && m.state !== "deleted" && !m.mine && (!before || before.state === "writing")) this.tell(m);
      }
      for (const [k, v] of Object.entries(r.reads)) this.reads[k] = Math.max(v, this.reads[k] ?? 0);
      this.rev = r.rev || 1;                                                 // 글이 없어도 다음부터는 새 글만 조회
      if (fresh.length || first) this.changed.fire({ type: "talkMsgs", messages: fresh, reset: first });
      this.changed.fire(this.state());
      if (this.seen !== undefined) void this.read(this.seen);
    } catch (e) {
      if (e instanceof HttpError && [403, 404, 405, 409].includes(e.status)) {
        this.why = e.status === 404 && /Not Found/.test(e.message) ? "이 서버는 팀 대화를 지원하지 않음. 서버를 0.1.7 이상으로 업그레이드" : e.message;
        this.store = 0;
        this.changed.fire(this.state());
        return;
      }
      this.log.warn(`팀 대화 조회 실패: ${(e as Error).message}`);           // 서버가 복구되면 이어서 조회
    }
    const wait = [...this.msgs.values()].some(m => m.state === "writing");
    if (id === this.store) this.timer = setTimeout(() => void this.poll(), wait || this.seen !== undefined ? this.pace.now : this.pace.idle);
  }

  /** 1:1, 나를 부른 글, 내 질문의 답은 화면을 보고 있지 않을 때 알림. */
  private tell(m: TalkMsg): void {
    if (this.seen === roomOf(m) || !(m.to || m.called || (m.reply_to && this.msgs.get(m.reply_to)?.mine))) return;
    void vscode.window.showInformationMessage(`Team Code: ${m.from} · ${m.text.replace(/\s+/g, " ").slice(0, 100)}`, "열기").then(x => x && vscode.commands.executeCommand("teamcode.talk", roomOf(m)));
  }

  /** 화면에 표시 중인 대화방. undefined: 보고 있지 않음. */
  watch(room: string | undefined): void {
    const now = this.seen === undefined && room !== undefined;
    this.seen = room;
    if (room !== undefined) void this.read(room);
    if (now && this.store) void this.poll();
  }
  private async read(room: string): Promise<void> {
    const last = Math.max(0, ...[...this.msgs.values()].filter(m => roomOf(m) === room && m.state !== "writing").map(m => m.id));
    if (!this.store || last <= (this.reads[room] ?? 0)) return;
    this.reads[room] = last;
    this.changed.fire(this.state());
    await this.gw.call("POST", "/api/talk/read", { store_id: this.store, room, last_id: last }).catch(e => this.log.warn(`읽음 표시 실패: ${(e as Error).message}`));
  }

  async send(room: string, text: string, refs: CodeRef[] = [], replyTo?: number): Promise<{ id: number; answering: string[] }> {
    if (!this.store) throw new Error(this.why || "팀 대화를 사용할 수 없음");
    const r = await this.gw.call<{ id: number; answering: string[] }>("POST", "/api/talk", { store_id: this.store, text, to: room || null, refs: refs.slice(0, 5), reply_to: replyTo ?? null });
    await this.busy;
    await this.poll();
    return r;
  }
  async remove(id: number): Promise<void> { await this.gw.call("DELETE", `/api/talk/${id}`); await this.poll(); }

  /** 글 1건을 노하우 초안으로: 질문이 있으면 함께 정리. */
  note(id: number): { title: string; text: string } {
    const m = this.msgs.get(id), q = m?.reply_to ? this.msgs.get(m.reply_to) : undefined;
    if (!m) throw new Error("글을 찾을 수 없음");
    const plain = (s: string) => s.replace(/@\S+\s*/g, "").trim();
    return { title: plain((q ?? m).text).split("\n")[0].slice(0, 100), text: (q ? `질문: ${plain(q.text)}\n답: ${m.text}` : m.text).slice(0, 5800) };
  }
}
