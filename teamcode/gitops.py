"""Git 저장소 사본과 작업 폴더.

보안 설계: 샌드박스에 연결하는 작업 폴더에는 .git 을 두지 않음.
샌드박스 안 코드가 .git/config 를 바꿔 호스트에서 명령을 실행하는 경로를 차단하기 위함.
샌드박스 안 코드가 하위 폴더에 새로 만든 .git 도 Git 실행 전에 제거(_scrub).
"""
import fcntl
import hashlib
import os
import re
import shutil
import stat
import subprocess
import time
from pathlib import Path

from . import gitauth
from .config import data_path

EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
_IGNORE = "target/\nbuild/\n.gradle/\n.teamcode/\n*.class\n.idea/\n.vscode/\n"
_SKIP_DIRS = {"target", "build", ".git", ".teamcode", ".gradle", "node_modules"}
MAX_NEW = 200_000_000       # 작업 중 새로 생기거나 바뀐 파일의 합계 상한. 샌드박스 안 코드가 worker 의 메모리를 소진하는 상황 방지
CLONE_TIMEOUT = 7200        # 대형 저장소의 최초 내려받기
MAX_READ = 5_000_000        # 도구가 읽는 파일 1개의 상한


def _git(args: list[str], env: dict | None = None, data: str | None = None, cwd: str | None = None, timeout: int = 600) -> str:
    env = env or {}
    base = {"PATH": os.environ["PATH"], "HOME": os.environ.get("HOME", "/tmp"), "GIT_TERMINAL_PROMPT": "0",
            "GIT_ALLOW_PROTOCOL": "file:git:http:https:ssh",             # 명령을 실행하는 주소 형식(ext:: 등) 차단
            "LC_ALL": "C.UTF-8", **{k: v for k, v in os.environ.items() if k in ("GIT_SSH_COMMAND", "GIT_SSL_CAINFO")}}
    cred = env.get("TEAMCODE_GIT_CREDENTIALS", os.environ.get("TEAMCODE_GIT_CREDENTIALS"))     # 접속 계정 파일. 주소에 암호를 넣지 않기 위함. 저장소별 접속 정보(gitauth)가 우선
    helper = ["-c", f"credential.helper=!f() {{ test \"$1\" != get || git credential-store --file={cred} get; }}; f"] if cred else []
    try:
        p = subprocess.run(["git", "-c", "core.quotePath=false", *helper, *args], env={**base, **env}, cwd=cwd,
                           input=data.encode() if data is not None else None, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        raise RuntimeError(f"git {args[0]} 실패: {timeout}초 안에 끝나지 않음 (timed out)") from e
    if p.returncode:
        raise RuntimeError(f"git {args[0]} 실패: {p.stderr.decode(errors='replace')[:800]}")
    return p.stdout.decode(errors="replace")


def mirror_path(repo: dict) -> Path:
    return data_path("repos") / f"{repo['name']}.git"


def fetch(repo: dict) -> str:
    """사본 생성·갱신 후 기준 브랜치의 최신 커밋 반환. 같은 저장소의 작업이 동시에 시작해도 하나씩 갱신."""
    path = mirror_path(repo)
    with open(path.with_name(path.name + ".lock"), "w") as lock:       # Git 은 설정 파일이 잠겨 있으면 기다리지 않고 실패
        fcntl.flock(lock, fcntl.LOCK_EX)
        with gitauth.session(repo["git_url"], gitauth.account_of(repo)) as env:
            if not path.exists():
                part = path.with_name(path.name + ".part")              # 중간에 끊긴 사본이 남아 다음 갱신이 실패하는 상황 방지
                shutil.rmtree(part, ignore_errors=True)
                _git(["clone", "--mirror", "--", repo["git_url"], str(part)], env, timeout=CLONE_TIMEOUT)
                part.rename(path)
            else:
                _git(["--git-dir", str(path), "remote", "set-url", "origin", repo["git_url"]])     # 등록 주소 변경 반영
                _git(["--git-dir", str(path), "fetch", "--prune", "--quiet", "origin"], env, timeout=CLONE_TIMEOUT)
    return rev(repo, repo["branch"])


def forget(repo: dict) -> None:
    """등록을 완전히 삭제한 저장소의 사본 제거."""
    path = mirror_path(repo)
    with open(path.with_name(path.name + ".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        shutil.rmtree(path, ignore_errors=True)
    path.with_name(path.name + ".lock").unlink(missing_ok=True)


def rev(repo: dict, ref: str) -> str:
    return git(repo, "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}").strip()


def git(repo: dict, *args: str) -> str:
    return _git(["--git-dir", str(mirror_path(repo)), *args])


def has_pom(repo: dict, commit: str) -> bool:
    return bool(git(repo, "ls-tree", "--name-only", commit, "--", "pom.xml").strip())


def build_key(repo: dict, commit: str) -> str:
    """Maven 부품을 다시 받아야 하는지 판단하는 값. 모든 pom.xml 과 .mvn 설정의 내용이 같으면 같은 값."""
    lines = [x for x in git(repo, "ls-tree", "-r", "-z", commit).split("\0") if re.search(r"(^|/)(pom\.xml|\.mvn/.*)$", x.partition("\t")[2])]
    return hashlib.sha256("\0".join(lines).encode()).hexdigest()[:16] if lines else ""


def _remove(d: Path) -> None:
    """폴더 삭제. 쓰기 권한을 없앤 하위 폴더까지 처리. 남으면 오류."""
    for base, dirs, _ in os.walk(d):
        for n in dirs:
            if not os.path.islink(p := os.path.join(base, n)):
                os.chmod(p, 0o755)
    shutil.rmtree(d)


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
        self.born = time.time()

    def _g(self, *args: str, data: str | None = None) -> str:
        return _git(["-c", "core.bare=false", "-c", f"core.excludesFile={self.root / 'exclude'}",
                     "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", "-c", "submodule.recurse=false", *args], env=self.env, data=data, cwd=str(self.dir))

    def _scrub(self) -> None:
        """작업 폴더 안의 .git(폴더·파일·링크)을 모두 제거. 남겨 두면 git add 가 그 안의 설정(core.fsmonitor, filter)에 적힌 명령을 worker 권한으로 실행."""
        todo, size = [self.dir], 0
        while todo:
            d = todo.pop()
            if stat.S_IMODE(d.lstat().st_mode) & 0o700 != 0o700:      # 목록을 읽지 못하게 권한을 바꿔 숨긴 폴더
                d.chmod(0o755)
            with os.scandir(d) as entries:
                for e in entries:
                    folder = e.is_dir(follow_symlinks=False)
                    if e.name.lower() == ".git":
                        _remove(Path(e.path)) if folder else os.unlink(e.path)
                    elif folder:
                        todo.append(Path(e.path))
                    elif e.is_file(follow_symlinks=False) and (st := e.stat(follow_symlinks=False)).st_ctime >= self.born \
                            and not _SKIP_DIRS & set(Path(e.path).relative_to(self.dir).parts):
                        size += st.st_size
        if size > MAX_NEW:
            raise ValueError(f"변경 파일 합계 {size // 1_000_000}MB. 상한 {MAX_NEW // 1_000_000}MB 초과")

    def diff(self) -> str:
        self._scrub()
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

    def file(self, rel: str) -> Path:
        """읽을 일반 파일. 샌드박스 안 코드가 만든 이름 있는 파이프·장치는 읽는 순간 worker 가 멈추므로 거부."""
        p = self.path(rel)
        if not p.is_file():
            raise ValueError(f"파일 없음: {rel}")
        if p.stat().st_size > MAX_READ:
            raise ValueError(f"파일 크기 초과: {rel}")
        return p

    def files(self) -> list[str]:
        out = []
        for base, dirs, names in os.walk(self.dir):
            dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS)
            out += [os.path.relpath(os.path.join(base, n), self.dir) for n in sorted(names)]
        return out

    def discard(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)
