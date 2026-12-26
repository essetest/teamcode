// 지난 대화 보관. 이 PC 의 작업 폴더별 저장 위치에만 저장하고 서버로 보내지 않음(서버에는 작업 기록이 별도로 있음)
import { randomUUID } from "node:crypto";
import * as fs from "node:fs/promises";
import * as path from "node:path";
import type { UiEvent } from "./agent";
import { T } from "./i18n";
import type { Msg } from "./text";

export interface Talk0 { id: string; title: string; at: number; provider: string; model: string; last?: string }
export interface Conversation extends Talk0 { events: UiEvent[]; messages: Msg[] }

const KEEP = 60, MAX = 8_000_000;

export class History {
  private chain: Promise<unknown> = Promise.resolve();
  /** dir 없음: 폴더를 열지 않은 창. 보관하지 않음. */
  constructor(private readonly dir: string | undefined) {}
  static id(): string { return randomUUID(); }

  private file(id: string): string {
    if (!/^[0-9a-f-]{36}$/.test(id)) throw new Error(T("대화 번호 오류"));
    return path.join(this.dir!, `${id}.json`);
  }
  /** 저장은 요청한 순서대로 1건씩. 저장 도중 창을 닫아도 이전 내용이 깨지지 않도록 임시 파일에 쓴 뒤 교체. */
  save(c: Conversation): Promise<void> {
    if (!this.dir) return Promise.resolve();
    let body = JSON.stringify(c);
    if (body.length > MAX) body = JSON.stringify({ ...c, messages: c.messages.map(m => (m.role === "tool" ? { ...m, content: m.content.slice(0, 500) } : m)), events: c.events.map(e => (e.type === "step" ? { ...e, detail: undefined } : e)) });
    const run = async () => {
      await fs.mkdir(this.dir!, { recursive: true });
      const f = this.file(c.id), tmp = `${f}.tmp`;
      await fs.writeFile(tmp, body, { mode: 0o600 });
      await fs.rename(tmp, f);
      for (const old of (await this.scan()).slice(KEEP)) await this.drop(old.id);
    };
    const p = this.chain.then(run, run);
    this.chain = p.catch(() => undefined);
    return p;
  }
  private async scan(): Promise<{ id: string; at: number }[]> {
    const names = (await fs.readdir(this.dir!).catch(() => [])).filter(n => /^[0-9a-f-]{36}\.json$/.test(n));
    const all = await Promise.all(names.map(async n => ({ id: n.slice(0, -5), at: (await fs.stat(path.join(this.dir!, n)).catch(() => undefined))?.mtimeMs ?? 0 })));
    return all.sort((a, b) => b.at - a.at);
  }
  async list(): Promise<Talk0[]> {
    if (!this.dir) return [];
    await this.chain;
    const out: Talk0[] = [];
    for (const { id } of await this.scan()) {
      const c = await this.open(id).catch(() => undefined);              // 깨진 파일은 목록에서 제외
      if (c) out.push({ id: c.id, title: c.title, at: c.at, provider: c.provider, model: c.model, last: c.last });
    }
    return out;
  }
  async open(id: string): Promise<Conversation> {
    const c = JSON.parse(await fs.readFile(this.file(id), "utf8")) as Conversation;
    if (c.id !== id || !Array.isArray(c.events) || !Array.isArray(c.messages)) throw new Error(T("대화 파일 형식 오류"));
    return c;
  }
  async drop(id: string): Promise<void> { await fs.rm(this.file(id), { force: true }); }
}
