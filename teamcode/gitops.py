"""Git 저장소 사본과 작업 폴더.

보안 설계: 샌드박스에 연결하는 작업 폴더에는 .git 을 두지 않음.
샌드박스 안 코드가 .git/config 를 바꿔 호스트에서 명령을 실행하는 경로를 차단하기 위함.
"""
import os
import shutil
import subprocess
from pathlib import Path

from .config import data_path

EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
_IGNORE = "target/\nbuild/\n.gradle/\n.teamcode/\n*.class\n.idea/\n.vscode/\n"


def _git(args: list[str], env: dict | None = None, data: str | None = None, cwd: str | None = None) -> str:
    base = {"PATH": os.environ["PATH"], "HOME": os.environ.get("HOME", "/tmp"), "GIT_TERMINAL_PROMPT": "0",
            "LC_ALL": "C.UTF-8", **{k: v for k, v in os.environ.items() if k in ("GIT_SSH_COMMAND", "GIT_SSL_CAINFO")}}
    cred = os.environ.get("TEAMCODE_GIT_CREDENTIALS")          # 내부 Git 서버 읽기 계정. 주소에 암호를 넣지 않기 위함
    helper = ["-c", f"credential.helper=!f() {{ test \"$1\" != get || git credential-store --file={cred} get; }}; f"] if cred else []
    p = subprocess.run(["git", "-c", "core.quotePath=false", *helper, *args], env={**base, **(env or {})}, cwd=cwd,
                       input=data.encode() if data is not None else None, capture_output=True, timeout=600)
    if p.returncode:
        raise RuntimeError(f"git {args[0]} 실패: {p.stderr.decode(errors='replace')[:800]}")
    return p.stdout.decode(errors="replace")


def mirror_path(repo: dict) -> Path:
    return data_path("repos") / f"{repo['name']}.git"


def fetch(repo: dict) -> str:
    """사본 생성·갱신 후 기준 브랜치의 최신 커밋 반환."""
    path = mirror_path(repo)
    if not path.exists():
        _git(["clone", "--mirror", "--", repo["git_url"], str(path)])
    else:
        _git(["--git-dir", str(path), "remote", "set-url", "origin", repo["git_url"]])     # 등록 주소 변경 반영
        _git(["--git-dir", str(path), "fetch", "--prune", "--quiet", "origin"])
    return rev(repo, repo["branch"])


def rev(repo: dict, ref: str) -> str:
    return git(repo, "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}").strip()


def git(repo: dict, *args: str) -> str:
    return _git(["--git-dir", str(mirror_path(repo)), *args])


class Workspace:
    """특정 커밋의 파일만 풀어 놓은 폴더. 변경분은 별도 index 로 계산."""

    def __init__(self, repo: dict, commit: str, name: str):
        self.repo, self.commit = repo, commit
        self.root = data_path("work") / name
        self.discard()
        self.dir = self.root / "ws"
        self.dir.mkdir(parents=True)
        (self.root / "objects").mkdir()
        (self.root / "exclude").write_text(_IGNORE)
        mirror = mirror_path(repo)
        self.env = {"GIT_DIR": str(mirror), "GIT_WORK_TREE": str(self.dir), "GIT_INDEX_FILE": str(self.root / "index"),
                    "GIT_OBJECT_DIRECTORY": str(self.root / "objects"),
                    "GIT_ALTERNATE_OBJECT_DIRECTORIES": str(mirror / "objects")}
        self._g("read-tree", commit)
        self._g("checkout-index", "-a", "-u")

    def _g(self, *args: str, data: str | None = None) -> str:
        return _git(["-c", "core.bare=false", "-c", f"core.excludesFile={self.root / 'exclude'}",
                     "-c", "core.hooksPath=/dev/null", *args], env=self.env, data=data, cwd=str(self.dir))

    def diff(self) -> str:
        self._g("add", "-A")
        return self._g("diff", "--cached", "--binary", "--no-ext-diff", "--no-textconv", "--ignore-submodules",
                       self.commit)

    def apply(self, diff: str) -> None:
        if diff.strip():
            self._g("apply", "--index", "--whitespace=nowarn", "-", data=diff if diff.endswith("\n") else diff + "\n")

    def path(self, rel: str) -> Path:
        """작업 폴더 밖 접근 차단 (.. 및 심볼릭 링크 포함)."""
        p = (self.dir / rel.lstrip("/")).resolve()
        if not p.is_relative_to(self.dir.resolve()):
            raise ValueError(f"작업 폴더 밖 경로: {rel}")
        return p

    def files(self) -> list[str]:
        out = []
        for base, dirs, names in os.walk(self.dir):
            dirs[:] = sorted(d for d in dirs if d not in ("target", "build", ".git", ".teamcode", ".gradle", "node_modules"))
            out += [os.path.relpath(os.path.join(base, n), self.dir) for n in sorted(names)]
        return out

    def discard(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)
