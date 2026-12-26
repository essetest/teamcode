// 파일 접근 제한: 열린 폴더 밖, 비밀 파일 차단. VS Code API 미사용(단위 시험 대상)
import * as fs from "node:fs";
import * as path from "node:path";
import { T } from "./i18n";

const SECRET = [".env", ".env.*", "*.pem", "*.key", "*.p12", "*.pfx", "*.jks", "*.keystore", "id_rsa*", "id_ed25519*", "id_ecdsa*",
  ".netrc", ".npmrc", ".pypirc", ".git-credentials", "credentials", "credentials.*"];
const ALLOW = new Set([".env.example", ".env.sample", ".env.template"]);
const SECRET_DIRS = new Set([".git", ".ssh", ".aws", ".gnupg", ".kube"]);

export class Blocked extends Error {
  /** secret: 폴더 안에 있지만 내용을 전달하지 않는 비밀 파일. */
  constructor(message: string, readonly secret = false) { super(message); }
}

/** macOS: 같은 한글 이름이 풀어쓴 형태(NFD)로 저장될 수 있어 모아쓴 형태(NFC)로 통일. 다른 운영체제는 두 형태가 서로 다른 파일이므로 유지. */
export const unify = (p: string) => (process.platform === "darwin" ? p.normalize("NFC") : p);

const glob = (g: string) => new RegExp("^" + g.replace(/[.+^${}()|[\]\\]/g, "\\$&").replace(/\*/g, ".*").replace(/\?/g, ".") + "$", "i");

export class Guard {
  private readonly rules: RegExp[];
  constructor(readonly roots: { name: string; dir: string }[], extra: string[] = []) {
    this.rules = [...SECRET, ...extra].map(glob);
  }

  isSecret(rel: string): boolean {
    const parts = rel.split(/[\\/]/).filter(Boolean);
    const base = parts.at(-1) ?? "";
    if (parts.some(p => SECRET_DIRS.has(p.toLowerCase()))) return true;
    return !ALLOW.has(base.toLowerCase()) && this.rules.some(r => r.test(base));
  }

  /** 표시용 경로 → 실제 경로. 폴더가 여러 개면 첫 칸이 폴더 이름. */
  resolve(input: string): { file: string; rel: string } {
    if (typeof input !== "string" || !input.trim()) throw new Error(T("파일 경로 필요"));
    if (!this.roots.length) throw new Blocked(T("열린 폴더 없음"));
    let p = unify(input.trim().replace(/^["'`]|["'`]$/g, ""));
    if (process.platform !== "win32") p = p.replace(/\\/g, "/");
    let root = this.roots[0];
    if (this.roots.length > 1 && !path.isAbsolute(p)) {
      const [head, ...rest] = p.split(/[\\/]/);
      const hit = this.roots.find(r => unify(r.name) === head);
      if (hit) { root = hit; p = rest.join("/") || "."; }
    } else if (path.isAbsolute(p)) {
      root = this.roots.find(r => inside(unify(r.dir), path.resolve(p))) ?? root;
    }
    const dir = unify(root.dir), file = path.resolve(dir, p);
    if (!inside(dir, file) || !inside(real(root.dir), real(file))) throw new Blocked(T`차단: 열린 폴더 밖 (${input})`);
    // 바로가기(심볼릭 링크)로 비밀 파일을 우회하는 경우까지 확인
    if (this.isSecret(path.relative(dir, file)) || this.isSecret(path.relative(real(root.dir), real(file)))) throw new Blocked(T`차단: 비밀 파일 (${input})`, true);
    const rel = path.relative(dir, file).split(path.sep).join("/");
    return { file, rel: this.roots.length > 1 ? `${unify(root.name)}/${rel}` : rel };
  }
}

function inside(dir: string, file: string): boolean {
  const r = path.relative(dir, file);
  return r === "" || (!r.startsWith(".." + path.sep) && r !== ".." && !path.isAbsolute(r));
}

/** 아직 없는 파일은 가장 가까운 상위 폴더 기준으로 실제 위치 계산. */
function real(p: string): string {
  const rest: string[] = [];
  for (let cur = p; ;) {
    try { return path.join(fs.realpathSync.native(cur), ...rest); } catch { /* 상위 폴더로 이동 */ }
    // 대상이 없는 링크는 실제 위치를 확인할 수 없으므로 차단
    if (fs.lstatSync(cur, { throwIfNoEntry: false })?.isSymbolicLink()) throw new Blocked(T`차단: 대상 없는 링크 (${path.basename(cur)})`);
    const up = path.dirname(cur);
    if (up === cur) return p;
    rest.unshift(path.basename(cur));
    cur = up;
  }
}
