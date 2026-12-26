// 글 처리 공용 함수. VS Code API 미사용(단위 시험 대상)
import { createTwoFilesPatch } from "diff";

export const lf = (s: string) => s.replace(/\r\n?/g, "\n");

export function unified(rel: string, before: string | null, after: string | null): string {
  const text = createTwoFilesPatch(before === null ? "/dev/null" : `a/${rel}`, after === null ? "/dev/null" : `b/${rel}`, before ?? "", after ?? "", undefined, undefined, { context: 3 });
  return text.replace(/^=+\n/, "").replace(/\t(?=\n)/g, "");
}

export function countLines(diff: string): { add: number; del: number } {
  let add = 0, del = 0;
  for (const l of diff.split("\n")) {
    if (l.startsWith("+") && !l.startsWith("+++ ")) add++;
    else if (l.startsWith("-") && !l.startsWith("--- ")) del++;
  }
  return { add, del };
}

export function replaceOnce(text: string, old: string, now: string): string {
  const o = lf(old ?? "");
  const n = o ? text.split(o).length - 1 : 0;
  if (n !== 1) throw new Error(`old 일치 ${n}건. 파일을 다시 읽고 정확히 1건이 되도록 앞뒤 줄 포함 필요`);
  const at = text.indexOf(o);
  return text.slice(0, at) + lf(now ?? "") + text.slice(at + o.length);
}

export function numbered(text: string, start = 1, max = 400): string {
  const lines = text.split("\n");
  const s = Math.max(1, Math.floor(Number(start) || 1));
  const body = lines.slice(s - 1, s - 1 + max).map((l, i) => `${s + i}: ${l.slice(0, 500)}`).join("\n");
  if (s > lines.length) return `파일 끝 초과. 총 ${lines.length}줄`;
  return body + (s - 1 + max < lines.length ? `\n... 총 ${lines.length}줄. 이어 읽기: start=${s + max}` : "");
}

/** 승인 화면에서 보이지 않거나 글자 순서를 바꿔 보이게 하는 문자(제어 문자, 방향 전환, 폭 없는 문자). */
export const hidden = (s: string): boolean => /[\u0000-\u0008\u000B\u000C\u000D\u000E-\u001F\u007F-\u009F\u200B-\u200F\u2028-\u202E\u2060-\u2069\uFEFF]/.test(s.replace(/\r\n/g, "\n"));

/** 화면에 표시된 경고 없이 키를 보내도 되는 주소인지. https 이거나 이 PC 안의 주소. */
export function safeUrl(url: string): boolean {
  let u: URL;
  try { u = new URL(url.trim()); } catch { return true; }                 // 형식 오류는 연결할 때 안내
  return u.protocol !== "http:" || /^(localhost|127(\.\d{1,3}){3}|\[::1\])$/.test(u.hostname);
}

/** AI 근무 중 실행할 수 있는 명령. 목록과 같은 명령이거나, 끝이 * 인 항목은 앞부분이 같고 나머지에 다른 명령을 이어 붙일 수 있는 문자가 없는 경우. */
export function allowedCommand(command: string, list: string[]): boolean {
  const c = command.trim();
  return list.map(x => x.trim()).some(x => {
    if (!x.endsWith("*")) return !!x && c === x;
    const head = x.slice(0, -1), rest = c.slice(head.length);
    return head.trim() !== "" && c.startsWith(head) && /^[\p{L}\p{N} ._/:=,@+#-]*$/u.test(rest) && !rest.includes("..");
  });
}

/** 파일이 많을 때 폴더별 개수로 요약. */
export function summarizeFiles(files: string[], max = 400): string {
  if (!files.length) return "일치하는 파일 없음";
  if (files.length <= max) return files.join("\n");
  const dirs = new Map<string, number>();
  for (const f of files) {
    const d = f.split("/").slice(0, -1).slice(0, 4).join("/") || ".";
    dirs.set(d, (dirs.get(d) ?? 0) + 1);
  }
  const top = [...dirs].sort((a, b) => b[1] - a[1]).slice(0, 150).map(([d, n]) => `${d}/ (${n}개)`);
  return `파일 ${files.length}개. 폴더별 개수 (자세한 목록은 filter 사용)\n${top.join("\n")}`;
}

export interface Msg {
  role: "system" | "user" | "assistant" | "tool";
  content: string;
  tool_calls?: { id: string; type: "function"; function: { name: string; arguments: string } }[];
  tool_call_id?: string;
  /** 외부 모델의 추론 기록 등 서비스 전용 값. 내용 해석 없이 그대로 되돌려 보냄. 기록·노하우에는 미포함. */
  provider_state?: unknown;
}

/** 스트리밍 응답 조각 합치기. */
/** 여러 조각으로 나뉜 메시지 내용을 글 하나로 변환. */
export function plainText(c: unknown): string {
  return typeof c === "string" ? c : Array.isArray(c) ? c.map(p => (typeof p === "string" ? p : p?.text ?? "")).join("") : "";
}

export class Collector {
  text = ""; reasoning = 0; tokens = 0; finish = ""; state?: unknown;
  private calls = new Map<number, { id: string; name: string; args: string }>();
  /** data: 줄 1개 처리. 새로 도착한 답변 글 반환. */
  push(line: string): string {
    if (!line.startsWith("data:")) return "";
    const raw = line.slice(5).trim();
    if (!raw || raw === "[DONE]") return "";
    const d = JSON.parse(raw);
    if (d.error) throw new Error(`모델 서버 오류: ${d.error.message ?? JSON.stringify(d.error)}`);
    if (d.provider_state) this.state = d.provider_state;
    if (d.usage?.total_tokens) this.tokens = d.usage.total_tokens;
    const c = d.choices?.[0];
    if (!c) return "";
    if (c.finish_reason) this.finish = c.finish_reason;
    const delta = c.delta ?? {};
    if (delta.reasoning_content) this.reasoning += delta.reasoning_content.length;
    for (const t of delta.tool_calls ?? []) {
      const cur = this.calls.get(t.index ?? 0) ?? { id: "", name: "", args: "" };
      if (t.id) cur.id = t.id;
      if (t.function?.name) cur.name += t.function.name;
      if (t.function?.arguments) cur.args += t.function.arguments;
      this.calls.set(t.index ?? 0, cur);
    }
    this.text += delta.content ?? "";
    return delta.content ?? "";
  }
  message(): Msg {
    const calls = [...this.calls.entries()].sort((a, b) => a[0] - b[0]).map(([i, c]) => ({ id: c.id || `call_${i}`, type: "function" as const, function: { name: c.name, arguments: c.args || "{}" } }));
    return { role: "assistant", content: this.text, ...(calls.length ? { tool_calls: calls } : {}), ...(this.state ? { provider_state: this.state } : {}) };
  }
}

const size = (m: Msg) => m.content.length + JSON.stringify(m.tool_calls ?? "").length;
export const estimate = (ms: Msg[]) => Math.ceil(ms.reduce((n, m) => n + size(m), 0) / 3);

/** 입력 한도 근접 시 오래된 도구 결과부터 줄이고, 부족하면 오래된 대화 제거. 최근 지시는 항상 유지. */
export function compact(ms: Msg[], limit: number): Msg[] {
  if (estimate(ms) <= limit) return ms;
  const out = ms.map(m => ({ ...m }));
  const old = out.filter(m => m.role === "tool").slice(0, -6);
  for (const m of old) {
    if (m.content.length > 300) m.content = m.content.slice(0, 200) + "\n[이전 결과 생략. 필요 시 다시 조회]";
    if (estimate(out) <= limit) return out;
  }
  for (;;) {
    const users = out.map((m, i) => (m.role === "user" ? i : -1)).filter(i => i > 0);
    if (users.length < 2 || estimate(out) <= limit) break;
    out.splice(users[0], users[1] - users[0]);
  }
  for (const m of out) {
    if (estimate(out) <= limit) break;
    if (m.role === "tool" && m.content.length > 2000) m.content = m.content.slice(0, 1500) + "\n[결과 일부 생략]";
  }
  return out;
}

/** 예외 표시 주석. 파일 종류와 위치(html·jsp·vue 의 script 안)에 맞는 형식. before: 넣을 위치 앞의 내용. */
export function ignoreComment(file: string, before: string, text: string): string {
  if (/\.(html?|vue|jspf?|tag|xml)$/i.test(file)) {
    const low = before.toLowerCase();
    if (!/\.xml$/i.test(file) && low.lastIndexOf("<script") > low.lastIndexOf("</script")) return `// ${text}`;
    return /\.(jspf?|tag)$/i.test(file) ? `<%-- ${text} --%>` : `<!-- ${text} -->`;
  }
  return /\.(java|[jt]sx?|[mc]js|c|h|cc|cpp|cxx|hpp|cs)$/i.test(file) ? `// ${text}` : `# ${text}`;
}
