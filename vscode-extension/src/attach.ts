// 입력한 글의 @파일·@폴더를 내용으로 바꾸기, / 명령 목록과 실행 내용
import * as path from "node:path";
import * as vscode from "vscode";
import { Agent } from "./agent";
import { CodeRef } from "./gateway";
import { git, gitRun } from "./git";
import { Blocked } from "./guard";
import { T } from "./i18n";
import { commandFile, fillCommand, numbered, pathMarks, summarizeFiles } from "./text";

const MAX_FILES = 10, MAX_LINES = 600;

/** 글에 적은 파일의 내용. 실제로 없는 이름(@구성원, 메일 주소 등)은 그대로 둠. 비밀 파일은 이유와 함께 거절. */
export async function attach(agent: Agent, text: string): Promise<{ prompt: string; refs: CodeRef[] }> {
  const parts: string[] = [], refs: CodeRef[] = [], guard = agent.guard();
  for (const m of pathMarks(text)) {
    if (parts.length >= MAX_FILES) { parts.push(`(파일은 한 번에 ${MAX_FILES}개까지 첨부. 나머지는 read_file 로 확인)`); break; }
    let rel = "", file = "", kind: vscode.FileType;
    try {
      ({ rel, file } = guard.resolve(m.path));
      kind = (await vscode.workspace.fs.stat(vscode.Uri.file(file))).type;
    } catch (e) {
      if (e instanceof Blocked && e.secret) throw e;
      continue;
    }
    if (kind & vscode.FileType.Directory) {
      const all = await agent.files(), in_ = rel ? all.filter(f => f.startsWith(`${rel}/`)) : all;
      parts.push(`<첨부 폴더="${rel || "."}">\n${summarizeFiles(in_, 200)}\n</첨부>`);
      continue;
    }
    const c = await agent.edits.current(rel);
    if (c.text === null) continue;
    const lines = c.text.split("\n").length, start = m.start ?? 1, end = Math.min(m.end ?? lines, start + MAX_LINES - 1, lines);
    if (start > lines) throw new Error(T`${rel}: ${start}번째 줄 없음 (총 ${lines}줄)`);
    parts.push(`<첨부 파일="${rel}" 줄="${start}-${end}">\n${numbered(c.text.split("\n").slice(0, end).join("\n"), start, MAX_LINES)}${!m.end && end < lines ? `\n(총 ${lines}줄. 나머지는 read_file 로 확인)` : ""}\n</첨부>`);
    refs.push({ path: rel, start, end, code: c.text.split("\n").slice(start - 1, end).join("\n").slice(0, 20_000) });
  }
  return { prompt: parts.join("\n\n"), refs };
}

export interface Command { name: string; description: string; args?: string; own?: boolean }
export const COMMANDS: Command[] = [
  { name: "new", description: T("새 대화 시작") },
  { name: "history", description: T("지난 대화 열기") },
  { name: "ask", description: T("작업 방식: 수정 전 확인") },
  { name: "auto", description: T("작업 방식: 수정 자동 반영") },
  { name: "plan", description: T("작업 방식: 계획만. 뒤에 지시를 적으면 바로 계획 작성"), args: T("지시") },
  { name: "review", description: T("아직 커밋하지 않은 변경 검토"), args: T("중점 사항") },
  { name: "tests", description: T("현재 파일의 단위 테스트 만들기"), args: T("조건") },
  { name: "init", description: T("저장소를 조사해 AI 작업 지침(AGENTS.md) 작성") },
  { name: "compact", description: T("대화를 요약해 문맥 길이 줄이기") },
  { name: "models", description: T("대화할 AI 모델 선택") },
  { name: "connect", description: T("새 AI 서비스 연결: 로컬 AI, Claude, OpenAI, Gemini, OpenRouter (관리자)") },
  { name: "ai", description: T("AI 연결 상태와 설정 (관리자)") },
  { name: "know", description: T("노하우에 질문. 뒤에 질문을 적으면 바로 전송"), args: T("질문") },
  { name: "team", description: T("팀 대화 열기") },
  { name: "share", description: T("마지막 AI 답변을 팀에 공유") },
  { name: "task", description: T("AI 팀원에게 별도 작업 맡기기") },
  { name: "note", description: T("노하우 직접 쓰기") },
  { name: "language", description: T("화면과 AI 답변의 언어 선택: 한국어, English, 日本語") },
  { name: "security", description: T("폴더 전체 보안 점검") },
];
/** 목록에는 없지만 받아 주는 이름. */
export const ALIAS: Record<string, string> = { model: "models", knowhow: "know", lang: "language" };
export const TESTS = T("현재 파일의 단위 테스트 작성. 기존 테스트의 도구와 형식을 확인해 같은 방식 사용. 경계값, 예외, 분기 확인");
const INIT = T("이 저장소를 조사해 최상위에 AGENTS.md 작성(이미 있으면 보완). AI 가 작업할 때 필요한 내용만 짧게: 구조와 주요 폴더, 빌드·테스트 명령, 코드 관례, 주의할 점. 코드에서 확인한 사실만 기재");

/** 저장소에 들어 있는 사용자 명령. 저장소의 글이므로 신뢰한 폴더에서만, 개발자가 직접 고른 경우에만 사용. */
export async function ownCommands(agent: Agent): Promise<(Command & { body: string })[]> {
  const root = agent.guard().roots[0];
  if (!root || !vscode.workspace.isTrusted) return [];
  const dir = vscode.Uri.file(path.join(root.dir, ".teamcode/commands")), out: (Command & { body: string })[] = [];
  const names = await vscode.workspace.fs.readDirectory(dir).then(x => x, () => []);
  for (const [name] of names.filter(([n]) => /^[\p{L}\p{N}_-]{1,40}\.md$/u.test(n)).slice(0, 50)) try {
    const { file } = agent.guard().resolve(path.join(dir.fsPath, name)), { description, body } = commandFile(Buffer.from(await vscode.workspace.fs.readFile(vscode.Uri.file(file))).toString("utf8").slice(0, 50_000));
    if (body && !COMMANDS.some(c => c.name === name.slice(0, -3))) out.push({ name: name.slice(0, -3), description, body, own: true });
  } catch { /* 폴더 밖을 가리키는 링크 등은 제외 */ }
  return out;
}

/** 커밋하지 않은 변경. 비밀 파일은 내용과 이름 모두 제외. */
async function changes(agent: Agent): Promise<string> {
  const guard = agent.guard(), root = guard.roots[0].dir, base = await git(root, "rev-parse", "--verify", "-q", "HEAD");
  if (!base) throw new Error(T("Git 저장소가 아니거나 커밋이 없음"));
  const names = async (...a: string[]) => (await gitRun(root, a)).split("\0").filter(f => f && !guard.isSecret(f));
  const files = await names("diff", "--name-only", "--no-renames", "--relative", "-z", "HEAD"), fresh = await names("ls-files", "--others", "--exclude-standard", "-z");
  if (!files.length && !fresh.length) throw new Error(T("커밋하지 않은 변경 없음"));
  const diff = files.length ? await gitRun(root, ["diff", "--no-ext-diff", "--no-textconv", "--no-renames", "--relative", "HEAD", "--", ...files.slice(0, 300).map(f => `:(literal)${f}`)]) : "";
  return `<변경분>\n${diff.slice(0, 80_000)}${diff.length > 80_000 ? "\n(이하 생략. read_file 로 확인)" : ""}\n</변경분>${fresh.length ? `\n새 파일(내용은 read_file 로 확인): ${fresh.slice(0, 100).join(", ")}` : ""}`;
}

/** 지시로 바뀌는 명령. 화면 조작 명령은 undefined. */
export async function commandPrompt(agent: Agent, name: string, args: string): Promise<{ text: string; extra?: string } | undefined> {
  switch (name) {
    case "review": return { text: T`아직 커밋하지 않은 변경 검토. 결함, 누락된 처리, 팀 규칙 위반, 보안약점, 부족한 테스트를 심각한 순서로 위치와 함께 정리. 파일은 수정하지 않음${args ? T`. 중점: ${args}` : ""}`, extra: await changes(agent) };
    case "tests": return { text: TESTS + (args ? `. ${args}` : "") };
    case "init": return { text: INIT };
    case "plan": return args ? { text: args } : undefined;
  }
  const own = (await ownCommands(agent)).find(c => c.name === name);
  return own && { text: fillCommand(own.body, args) };
}
