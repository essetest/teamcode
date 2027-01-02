// 글 처리 공용 함수. VS Code API 미사용(단위 시험 대상)
import { createTwoFilesPatch, OMIT_HEADERS } from "diff";
import { T } from "./i18n";

export const lf = (s: string) => s.replace(/\r\n?/g, "\n");

/** 머리글은 직접 작성. diff 9 이상은 한글 등이 든 파일 이름을 "\355..." 로 바꾸는데, 서버는 이름 그대로 파일을 찾음(git 의 core.quotePath=false 와 같은 형식). */
export function unified(rel: string, before: string | null, after: string | null): string {
  const from = before === null ? "/dev/null" : `a/${rel}`, to = after === null ? "/dev/null" : `b/${rel}`;
  const body = createTwoFilesPatch(from, to, before ?? "", after ?? "", undefined, undefined, { context: 3, headerOptions: OMIT_HEADERS });
  return `--- ${from}\n+++ ${to}\n${body.startsWith("@@") ? body : ""}`;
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
  /** 이 메시지로 시작한 지시의 번호. 되돌리기 위치를 찾는 용도이며 서버로 보내지 않음. */
  turn?: string;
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
    if (d.error) throw new Error(T`모델 서버 오류: ${d.error.message ?? JSON.stringify(d.error)}`);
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

// ── 입력창: @파일, @구성원, / 명령 ─────────────────────
/** 글에 적은 `@경로`, `@"공백 있는 경로"`, `@경로#10-20`. 실제로 있는 파일인지는 부르는 쪽에서 확인. */
export function pathMarks(text: string): { path: string; start?: number; end?: number }[] {
  const out: { path: string; start?: number; end?: number }[] = [], seen = new Set<string>();
  for (const m of text.matchAll(/(?<![\w@./])@(?:"([^"\n]+)"|([^\s"#@]+))(?:#(\d+)(?:-(\d+))?)?/g)) {
    const path = m[1] ?? m[2].replace(/[.,;:!?)\]}'"]+$/, "");
    if (!path || seen.has(m[0])) continue;
    seen.add(m[0]);
    const a = m[3] ? Math.max(1, Number(m[3])) : undefined, b = m[4] ? Number(m[4]) : a;
    out.push(a === undefined ? { path } : { path, start: Math.min(a, b!), end: Math.max(a, b!) });
  }
  return out;
}
export const pathMark = (rel: string, start?: number, end?: number): string => `@${/[\s#"@]/.test(rel) ? `"${rel}"` : rel}${start ? `#${start}${end && end !== start ? `-${end}` : ""}` : ""}`;

/** 입력한 글자가 순서대로 들어 있는 항목을 가까운 순으로 정렬. 파일 이름에서 맞으면 우선. */
export function fuzzy(items: string[], query: string, max = 30): string[] {
  const q = query.toLowerCase();
  if (!q) return items.slice(0, max);
  const score = (s: string): number => {
    const t = s.toLowerCase(), base = t.slice(t.replace(/\/$/, "").lastIndexOf("/") + 1), i = base.indexOf(q);
    if (i >= 0) return i * 2 + base.length / 100 + (s.endsWith("/") ? 1 : 0);          // 같은 조건이면 폴더보다 파일 우선
    const j = t.indexOf(q);
    if (j >= 0) return 50 + j / 10 + t.length / 100;
    let at = -1, gap = 0;
    for (const c of q) { const n = t.indexOf(c, at + 1); if (n < 0) return Infinity; gap += n - at - 1; at = n; }
    return 200 + gap;
  };
  return items.map(s => ({ s, n: score(s) })).filter(x => x.n < Infinity).sort((a, b) => a.n - b.n || a.s.length - b.s.length).slice(0, max).map(x => x.s);
}

/** 저장소의 사용자 명령 파일(.teamcode/commands/이름.md). 맨 앞의 description 은 목록에 표시, $ARGUMENTS 는 명령 뒤에 적은 글로 교체. */
export function commandFile(text: string): { description: string; body: string } {
  const t = lf(text), m = /^---\n([\s\S]*?)\n---\n?/.exec(t), body = (m ? t.slice(m[0].length) : t).trim();
  return { description: (/^description:\s*(.+)$/m.exec(m?.[1] ?? "")?.[1] ?? body.split("\n")[0]).replace(/^["']|["']$/g, "").slice(0, 100), body };
}
export const fillCommand = (body: string, args: string): string => (body.includes("$ARGUMENTS") ? body.split("$ARGUMENTS").join(args) : args ? `${body}\n\n${args}` : body);

/** 자동 반영 상태에서도 사람이 확인해야 하는 파일. VS Code·빌드·AI 의 동작을 바꾸는 설정이므로 코드 수정과 구분. */
export const needsCheck = (rel: string): boolean =>
  /(^|\/)(\.vscode|\.idea|\.devcontainer|\.github|\.gitlab|\.husky|\.teamcode|\.opencode|\.claude|\.mvn)\//i.test(rel) || /(^|\/)(AGENTS\.md|CLAUDE\.md|\.gitlab-ci\.yml|\.gitattributes|\.gitmodules|Jenkinsfile|[^/]+\.code-workspace)$/i.test(rel);

/** 이전 대화를 글로 정리. 엔진을 다시 시작하거나 지난 대화를 이어갈 때 사용. 최근 내용부터 채움. */
export function transcript(ms: Msg[], limit: number): string {
  const out: string[] = [];
  let left = limit;
  for (const m of ms.filter(x => x.role !== "system").reverse()) {
    const calls = (m.tool_calls ?? []).map(c => `[도구 ${c.function.name} ${c.function.arguments.slice(0, 200)}]`).join("\n");
    const t = m.role === "tool" ? `도구 결과: ${m.content.slice(0, 400)}` : `${m.role === "user" ? "개발자" : "AI"}: ${[m.content.slice(0, 6000), calls].filter(Boolean).join("\n")}`;
    if (t.length > left) break;
    left -= t.length;
    out.push(t);
  }
  return out.reverse().join("\n\n");
}

/** 작업 지시로 만드는 커밋 메시지. 첫 문장이 길면 낱말 사이에서 줄이고, 줄인 경우 지시 전체를 본문에 기록. */
export function commitMessage(instruction: string, id: string, max = 70): string {
  const full = instruction.trim(), first = full.split("\n")[0].split(/(?<=[^\d][.!?])\s/)[0].trim().replace(/\.$/, "");
  let title = first;
  if (title.length > max) {
    const cut = first.slice(0, max), at = cut.lastIndexOf(" ");
    title = `${(at > max / 2 ? cut.slice(0, at) : cut).trimEnd()}…`;
  }
  return [title, ...(full.replace(/\.$/, "") === title ? [] : [full]), `AI-Task: ${id}`].join("\n\n");
}
