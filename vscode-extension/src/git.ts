// Git 실행. 저장소에 심어 둔 후처리 명령(hook)은 실행하지 않음
import { execFile } from "node:child_process";
import * as path from "node:path";
import * as vscode from "vscode";
import { T } from "./i18n";
import { program } from "./program";

/** 실패는 예외. input: 표준 입력으로 전달할 내용. */
export function gitRun(cwd: string, args: string[], input?: string): Promise<string> {
  if (!vscode.workspace.isTrusted) return Promise.reject(new Error(T("신뢰하지 않은 폴더: Git 실행 차단")));
  return new Promise((ok, fail) => {
    const p = execFile(program("git"), ["-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", "-c", "core.quotePath=false", ...args],
      { cwd: path.resolve(cwd), encoding: "buffer", maxBuffer: 64e6, timeout: 300_000, windowsHide: true, env: { ...process.env, GIT_TERMINAL_PROMPT: "0", GCM_INTERACTIVE: "never" } }, (e, out, err) => {
        if (e) { fail(new Error(T`git ${args[0]} 실패: ${err.toString().trim().slice(0, 600) || e.message}`)); return; }
        try { ok(new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(out)); } catch { fail(new Error(T("UTF-8 이 아닌 파일이 변경분에 포함됨. 이 파일은 AI 근무로 수정 불가"))); }
      });
    p.stdin!.on("error", () => undefined);
    p.stdin!.end(input ?? "");
  });
}

/** 참고용 조회. Git 미설치·저장소 아님은 빈 값. */
export const git = (cwd: string, ...args: string[]): Promise<string> => gitRun(cwd, args).then(s => s.trim(), () => "");
