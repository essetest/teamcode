"""PC 업데이트 명령: 새 버전 판단과, 교체 전 단계에서 실패하면 바뀌는 것이 없는지 확인 (Docker 불필요)"""
import os
import subprocess
from pathlib import Path

import pytest

TOOL = Path(__file__).parents[1] / "deploy" / "teamcode.sh"


def run(tmp_path, have, sums, *args):
    home, rel = tmp_path / "home", tmp_path / "rel"
    (home / "releases" / have).mkdir(parents=True)
    (home / "releases" / have / "VERSION").write_text(have + "\n")
    (home / "current").symlink_to(f"releases/{have}")
    (home / ".env").write_text("TEAMCODE_LANG=en\n")
    rel.mkdir()
    if sums is not None:
        (rel / "SHA256SUMS").write_text(sums)
    env = os.environ | {"TEAMCODE_HOME": str(home), "TEAMCODE_RELEASES": rel.as_uri()}
    r = subprocess.run(["bash", str(TOOL), "update", *args], env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    assert os.readlink(home / "current") == f"releases/{have}"
    return r.returncode, r.stdout + r.stderr


@pytest.mark.parametrize("have,new,newer", [
    ("0.3.0.8", "0.3.0.9", True), ("0.3.0.9", "0.3.0.10", True), ("0.3.0.9", "0.3.1", True), ("0.3.9", "0.3.10", True),
    ("0.3.0.9", "0.3.0.9", False), ("0.3.0.10", "0.3.0.9", False), ("0.3.1", "0.3.0.9", False)])
def test_check(tmp_path, have, new, newer):
    sums = f"{'a' * 64}  team-code-0.2.3.vsix\n{'b' * 64}  teamcode-{new}.tar.gz\n"
    code, out = run(tmp_path, have, sums, "--check")
    assert code == 0 and (f"{have} → {new}" in out) == newer and ("Already up to date" in out) != newer


@pytest.mark.parametrize("sums", [None, "", f"{'a' * 64}  teamcode-../x.tar.gz\n"])
def test_no_release(tmp_path, sums):
    code, out = run(tmp_path, "0.3.0.8", sums, "--yes")
    assert code == 1 and "Nothing was changed" in out
