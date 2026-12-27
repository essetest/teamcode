"""화면 언어: 번역표의 빠짐없음, 값이 든 문구, 사용자가 쓴 글 보존. DB 없이 실행."""
import ast
import json
import re
from pathlib import Path

import pytest

from teamcode import cli, gateway, i18n, index, secure

ROOT = Path(__file__).parents[1]
HANGUL = re.compile("[가-힣]")
SLOT = re.compile(r"\{\d+\}")
# AI 에게 전달하는 지시문·도구 설명만 있는 파일과 함수. 화면에 나오지 않으므로 번역하지 않음
FOR_AI = {"agent.py", "client.py", "mcp.py", "mask.py", "dataset.py", "index.py", "search.py", "i18n.py"}


@pytest.mark.parametrize("lang", ["en", "ja"])
def test_table(lang):
    """한국어가 남지 않고, 값의 자리가 원문과 같아야 함."""
    for name in (f"{lang}.json", f"web.{lang}.json"):
        for ko, text in json.loads((ROOT / "teamcode/translations" / name).read_text(encoding="utf-8")).items():
            assert not HANGUL.search(text), (name, ko)
            assert sorted(SLOT.findall(ko)) == sorted(SLOT.findall(text)), (name, ko)


def _web_keys() -> set[str]:
    """웹 화면의 T("문구"), T`문구 ${값}`, 메뉴 이름."""
    page = (ROOT / "teamcode/web.html").read_text(encoding="utf-8")
    body, js = page.split("<script>\n")
    out = {json.loads(f'"{x}"') for x in re.findall(r'\bT\("((?:[^"\\]|\\.)*)"\)', js)} | set(re.findall(r'data-l="([^"]+)"', body)) | set(re.findall(r"<(?:span|h6)>([^<]+)</", body))
    for m in re.finditer(r"\bT`((?:[^`$\\]|\\.|\$\{(?:[^{}]|\{[^{}]*\})*\})*)`", js):
        n = iter(range(99))
        out.add(re.sub(r"(?<!\\)\$\{(?:[^{}]|\{[^{}]*\})*\}", lambda _: f"{{{next(n)}}}", m[1]).replace("\\n", "\n").replace("\\$", "$"))
    return {k for k in out if HANGUL.search(k) and not k.startswith("문구")}


@pytest.mark.parametrize("lang", ["en", "ja"])
def test_web_table(lang):
    keys = _web_keys()
    assert len(keys) > 200
    missing = keys - set(json.loads((ROOT / f"teamcode/translations/web.{lang}.json").read_text(encoding="utf-8")))
    assert not missing


def test_model_pages(capsys, monkeypatch):
    """모델이 많으면 20개씩 표시하고, 다른 쪽의 모델도 번호로 선택 가능."""
    found = [{"id": f"gemini-{i}"} for i in range(1, 64)]
    monkeypatch.setattr(cli, "api", lambda *a: found)

    def pick(*typed):
        x = iter(typed)
        monkeypatch.setattr("builtins.input", lambda _="": next(x))
        got = cli._pick_model("gemini")
        return got and got["id"], capsys.readouterr().out
    got, out = pick("n", "n", "n", "63")
    assert got == "gemini-63" and "  63) gemini-63\n" in out and "61~63 / 63개 · 4/4쪽" in out
    got, out = pick("45")                                       # 첫 쪽에서 바로 입력
    assert got == "gemini-45" and "20) gemini-20" in out and "21) " not in out
    assert pick("n", "p", "n", "n", "n", "n", "p", "41")[0] == "gemini-41"
    got, out = pick("i-6", "a", "n", "")                        # 찾은 뒤 전체 목록으로 복귀
    assert got is None and "모델 선택 (5개)" in out and "40) gemini-40" in out
    for lang in ("en", "ja"):
        with i18n.using(lang):
            asked = []
            x = iter(("n", "i-1", ""))
            monkeypatch.setattr("builtins.input", lambda p="": (asked.append(p), next(x))[1])
            cli._pick_model("gemini")
        assert not HANGUL.search(capsys.readouterr().out + "".join(asked))


def test_install_dir(monkeypatch):
    for path, shown in (("/home/kim/teamcode", "~/teamcode"), ("/Users/kim/teamcode", "~/teamcode"), ("/root/teamcode", "~/teamcode"), ("/srv/teamcode", "/srv/teamcode"), ("", "~/teamcode")):
        monkeypatch.setenv("TEAMCODE_INSTALL_DIR", path)
        assert gateway.install_dir() == shown
    for lang in ("ko", "en", "ja"):
        assert "{home}" not in gateway.web_page(lang)


def _texts(tree: ast.AST) -> list[str]:
    """사람에게 전달하는 문구: say·tr·ask·die·예외·help 의 인자."""
    out = []

    def text(x) -> str | None:
        if isinstance(x, ast.Constant):
            return x.value if isinstance(x.value, str) else None
        if isinstance(x, ast.JoinedStr):
            n = iter(range(99))
            return "".join(v.value if isinstance(v, ast.Constant) else f"{{{next(n)}}}" for v in x.values)
        return None
    names = {"say", "tr", "ask", "post", "Ask", "SystemExit", "HTTPException", "RuntimeError", "ValueError", "LookupError", "PermissionError", "ProviderError"}
    for x in ast.walk(tree):
        if isinstance(x, ast.Call) and (getattr(x.func, "id", None) or getattr(x.func, "attr", None)) in names:
            out += [t for a in x.args if (t := text(a))]
        if isinstance(x, ast.keyword) and x.arg in ("help", "description", "metavar") and (t := text(x.value)):
            out.append(t)
    return [t for t in out if HANGUL.search(t)]


@pytest.mark.parametrize("lang", ["en", "ja"])
def test_every_message(lang):
    missing = []
    for f in sorted((ROOT / "teamcode").glob("*.py")):
        if f.name not in FOR_AI:
            for t in _texts(ast.parse(f.read_text(encoding="utf-8"))):
                shown = SLOT.sub("X1", t)
                if HANGUL.search(i18n.tr(shown, lang)):
                    missing.append((f.name, t))
    assert not missing


@pytest.mark.parametrize("lang", ["en", "ja"])
def test_secure_rules(lang):
    for r in secure.rules().values():
        for k in ("item", "why", "fix"):
            assert not HANGUL.search(i18n.tr(r[k], lang)), r[k]


def test_tr():
    assert i18n.tr("작업 없음 또는 접근 권한 없음", "ko") == "작업 없음 또는 접근 권한 없음"
    assert i18n.tr("저장소 없음: 결제", "en") == "No such repository: 결제"           # 값은 그대로
    assert i18n.tr("모르는 문장입니다", "en") == "모르는 문장입니다"
    assert i18n.tr(None, "en") is None and i18n.tr(3, "en") == 3
    assert "3 suggested edits accepted" in i18n.tr("수정안 3개 수락, 1개 거절", "en")


def test_pick():
    assert i18n.pick("ja-JP,en;q=0.8") == "ja" and i18n.pick("ko_KR.UTF-8") == "ko" and i18n.pick("fr", "en-US") == "en" and i18n.pick("fr", None, "") is None


def test_default(monkeypatch):
    monkeypatch.delenv("TEAMCODE_LANG", raising=False)
    assert i18n.default() == "ko" and i18n.current() == "ko"
    monkeypatch.setenv("TEAMCODE_LANG", "ja")
    assert i18n.current() == "ja"
    with i18n.using("en"):
        assert i18n.current() == "en" and i18n.answer() == "영어(English)로"
    assert i18n.current() == "ja"


def test_record():
    text = "결과: 실패 (수정안 전부 거절)\n지시: 결과: 화면에 표시\n명령: mvn test → 성공"
    with i18n.using("en"):
        assert i18n.record(text) == "Result: failed (All suggested edits rejected)\nInstruction: 결과: 화면에 표시\nCommand: mvn test → 성공"
        assert i18n.record("教訓: 先に確認") == "Lesson: 先に確認"
    assert i18n.record("Lesson: check first") == "교훈: check first" and i18n.record(None) is None


def test_japanese_words():
    """일본어 노하우도 겹치는 말로 검색 가능해야 함."""
    want = index.words("決済サーバーの接続が切れる")
    assert len(want & index.words("決済サーバーへの接続エラーの対処")) >= 3
    assert not index.words("ファイルを修正")                        # 거의 모든 기록에 나오는 말
    assert index.words("how do we fix the payment timeout") == {"fix", "payment", "timeout"}


def test_cli_help(capsys, monkeypatch):
    monkeypatch.setenv("TEAMCODE_LANG", "en")
    monkeypatch.setattr("sys.argv", ["teamcode", "--help"])
    with pytest.raises(SystemExit):
        cli.main()
    out = capsys.readouterr().out
    assert "delegate a task to AI" in out and not HANGUL.search(out)


@pytest.mark.parametrize("lang", ["en", "ja"])
def test_ai_status(capsys, monkeypatch, lang):
    """한 줄에 이어 붙인 상태 표시도 모두 번역."""
    who = {"connection": "c", "model": "m", "external": True, "ready": False}
    conn = [{"name": "c", "title": "t", "external": x, "ready": False, **more} for x, more in ((False, {}), (True, {}), (True, {"key_error": True}))]
    monkeypatch.setattr(cli, "api", lambda *a: {"external_enabled": False, "main": who, "knowhow": {**who, "inherits": True}, "connections": conn, "members": [
        {"name": "a", "runner_name": "r", "active": False, "inherits": True, "ai": who}, {"name": "b", "runner_name": "r", "active": True, "inherits": False, "ai": None}]})
    with i18n.using(lang):
        cli.ai_status()
    assert not HANGUL.search(capsys.readouterr().out)
