// 실제 VS Code 안에서 시험 실행. 별도 임시 폴더와 설정을 사용하므로 평소 쓰는 VS Code 에 영향 없음
// 사용: TEAMCODE_TEST_URL=http://127.0.0.1:8000 TEAMCODE_TEST_KEY=… node test/run.mjs <code 실행 파일> [mock|chat|lang|talk|learn|reuse|team|member] [저장 공간 이름]
// chat: 작업 방식·첨부·지난 대화 등 대화 기능, talk: 팀 대화(추가로 TEAMCODE_TEST_PEER=다른 사람의 키)
// lang: 다른 화면 언어. TEAMCODE_TEST_LANG=en 또는 ja 와 함께 사용
// talk·team·member(AI 팀원 근무): 추가로 TEAMCODE_TEST_AI=AI 접속 키, TEAMCODE_TEST_REPO=서버에 등록한 Git 주소, TEAMCODE_TEST_CLONE=이 PC 에서 복제할 위치(git bundle 가능)
import { execFileSync, spawn } from "node:child_process";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { fileURLToPath } from "node:url";

const [, , code, mode = "mock", tag = `t${Date.now()}`] = process.argv;
if (!code || !process.env.TEAMCODE_TEST_URL || !process.env.TEAMCODE_TEST_KEY) { console.error("VS Code 실행 파일 경로와 TEAMCODE_TEST_URL, TEAMCODE_TEST_KEY 필요"); process.exit(2); }
const ext = path.resolve(path.dirname(fileURLToPath(import.meta.url)), ".."), tmp = fs.mkdtempSync(path.join(os.tmpdir(), "teamcode-vsc-")), dir = path.join(tmp, "java-demo");
const duty = ["talk", "team", "member"].includes(mode);
if (!duty) {
  fs.cpSync(path.join(ext, "../samples/java-demo"), dir, { recursive: true });
  fs.writeFileSync(path.join(dir, ".env"), "TOKEN=do-not-read\n");
}
fs.writeFileSync(path.join(tmp, "outside.txt"), "do-not-read\n");
const git = (...a) => execFileSync("git", ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "core.autocrlf=false", ...a], { cwd: dir, stdio: "ignore" });
if (duty) {                                                         // 평소 사용 방식 그대로 복제: Windows 는 줄바꿈 자동 변환 상태로 시험
  execFileSync("git", ["clone", "-q", "-b", "main", process.env.TEAMCODE_TEST_CLONE, dir], { stdio: "inherit" });
  execFileSync("git", ["remote", "set-url", "origin", process.env.TEAMCODE_TEST_REPO], { cwd: dir });
} else { git("init", "-q"); git("config", "core.autocrlf", "false"); git("add", "src"); git("commit", "-qm", "init"); git("remote", "add", "origin", `https://git.example.invalid/${tag}.git`); }
const user = path.join(tmp, "user");
fs.mkdirSync(path.join(user, "User"), { recursive: true });
fs.writeFileSync(path.join(user, "User/settings.json"), JSON.stringify({ "telemetry.telemetryLevel": "off", "update.mode": "none", "extensions.autoCheckUpdates": false,
  "security.workspace.trust.enabled": false, "workbench.startupEditor": "none", "files.hotExit": "off", "chat.disableAIFeatures": true, "teamcode.engine": process.env.TEAMCODE_TEST_ENGINE ?? "builtin",
  "teamcode.language": process.env.TEAMCODE_TEST_LANG ?? "ko", "teamcode.member.commands": ["git --version > build.log", "sleep*"] }));
const out = path.join(tmp, "result.json"), env = { ...process.env, TEAMCODE_TEST_MODE: mode, TEAMCODE_TEST_OUT: out };
delete env.ELECTRON_RUN_AS_NODE;
const p = spawn(code, [dir, `--extensionDevelopmentPath=${ext}`, `--extensionTestsPath=${path.join(ext, "dist/test/suite.js")}`, `--user-data-dir=${user}`, `--extensions-dir=${path.join(tmp, "ext")}`,
  "--disable-gpu", "--password-store=basic", "--skip-welcome", "--skip-release-notes", "--disable-workspace-trust", ...(process.getuid?.() === 0 ? ["--no-sandbox"] : [])], { env, stdio: ["ignore", "ignore", "ignore"] });
p.on("error", e => { console.error(e.message); process.exit(2); });
p.on("exit", c => {
  const r = fs.existsSync(out) ? JSON.parse(fs.readFileSync(out, "utf8")) : [];
  for (const x of r) console.log(`${x.ok ? "통과" : "실패"} ${x.name} (${x.seconds}초)${x.info ? "\n     " + x.info.replace(/\n/g, "\n     ") : ""}${x.error ? "\n     " + x.error : ""}`);
  console.log(`${r.filter(x => x.ok).length}/${r.length} 통과, 종료 코드 ${c}. 자료: ${tmp}`);
  process.exit(r.length && r.every(x => x.ok) && c === 0 ? 0 : 1);
});
