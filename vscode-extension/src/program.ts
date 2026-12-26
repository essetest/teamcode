// 실행 파일의 실제 위치. VS Code API 미사용(단위 시험 대상)
// Windows 는 이름만 주면 작업 폴더를 먼저 찾으므로, 저장소에 들어 있는 git.exe·powershell.exe 가 대신 실행될 수 있음 → 시스템 폴더와 PATH 에서 찾은 전체 경로만 사용
import * as fs from "node:fs";
import * as path from "node:path";
import { T } from "./i18n";

const found = new Map<string, string>();

export function program(name: string, win = process.platform === "win32", env: NodeJS.ProcessEnv = process.env): string {
  if (!win) return name;
  const old = found.get(name);
  if (old) return old;
  const P = path.win32, sys = P.join(env.SystemRoot ?? env.windir ?? "C:\\Windows", "System32");
  const list = (Object.entries(env).find(([k]) => k.toLowerCase() === "path")?.[1] ?? "").split(";").map(d => d.trim().replace(/^"|"$/g, ""));
  for (const d of [P.join(sys, "WindowsPowerShell", "v1.0"), sys, ...list.filter(d => P.isAbsolute(d) && /^([A-Za-z]:|\\\\)/.test(d))]) {      // 상대 경로는 제외
    const f = P.join(d, `${name}.exe`);
    if (fs.existsSync(f)) { found.set(name, f); return f; }
  }
  throw new Error(T`실행 파일 없음: ${name}.exe. 설치 여부와 PATH 확인`);
}
