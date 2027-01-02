"""화면 언어: 한국어 원문을 영어·일본어로 바꾸는 도구.

원문은 소스에 한국어로 한 번만 적고, 사람에게 보내기 직전에 translations/<언어>.json 에서 같은 문구를 찾아 바꿈.
'작업 {0}건' 처럼 값이 들어가는 문구는 값을 떼어 내고 비교. 모르는 문구(사용자가 쓴 글 등)는 그대로 둠.
"""
import builtins
import contextlib
import json
import locale
import os
import re
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path

LANGS = {"ko": "한국어", "en": "English", "ja": "日本語"}
HANGUL = re.compile("[가-힣]")
_now: ContextVar[str | None] = ContextVar("teamcode_lang", default=None)
_SPLIT = re.compile(r"(\n| · | / |, )")


def pick(*wants: str | None) -> str | None:
    """앞에서부터 지원하는 언어 1개. 'ja-JP,en;q=0.8' 과 'ko_KR.UTF-8' 형식 모두 처리."""
    for want in wants:
        for w in (want or "").split(","):
            if (code := re.split(r"[-_.;]", w.strip().lower())[0]) in LANGS:
                return code
    return None


def default() -> str:
    """서버의 기본 언어: 여러 사람이 함께 보는 글(알림, 자동 정리, 교훈)과 언어를 정하지 않은 접속에 사용."""
    return pick(os.environ.get("TEAMCODE_LANG")) or "ko"


def current() -> str:
    return _now.get() or default()


def use(lang: str | None):
    return _now.set(pick(lang))


@contextlib.contextmanager
def using(lang: str | None):
    token = use(lang)
    try:
        yield
    finally:
        _now.reset(token)


def cli_lang(saved: str | None = None) -> str:
    """명령줄 도구의 언어: 환경변수 → 저장한 설정 → 이 PC 의 언어 → 한국어."""
    return pick(os.environ.get("TEAMCODE_LANG"), saved, os.environ.get("LC_ALL"), os.environ.get("LC_MESSAGES"), os.environ.get("LANG"), locale.getlocale()[0]) or "ko"


def answer(lang: str | None = None) -> str:
    """AI 에게 전달하는 답변 언어. 지시문의 '한국어로' 자리에 사용."""
    return {"ko": "한국어로", "en": "영어(English)로", "ja": "일본어(日本語)로"}[lang or current()]


def answer_rule(lang: str | None = None) -> str:
    """지시문 끝에 붙이는 답변 언어 규칙. 질문이나 자료의 언어를 따라가지 않도록 답할 언어로 작성."""
    return {"ko": "- 답변 언어: 한국어. 질문, 코드, 자료가 다른 언어여도 도구를 쓰기 전의 첫 문장부터 진행 설명과 답변을 모두 한국어로 씁니다. 다른 언어로 답해 달라는 요청이 있을 때만 그 언어를 씁니다. 코드, 경로, 인용문은 원문 그대로 둡니다.",
            "en": "- Answer language: English. Write everything in English from the very first sentence, including short notes before using a tool, even when the question, code or reference material is in Korean or another language. Use another language only when asked to answer in it. Keep code, paths and quotations as they are.",
            "ja": "- 回答の言語: 日本語。質問、コード、資料が韓国語など別の言語でも、ツールを使う前の最初の一文から途中の説明と回答まですべて日本語で書きます。別の言語で答えるよう頼まれたときだけその言語を使います。コード、パス、引用は原文のままにします。"}[lang or current()]


@lru_cache
def table(lang: str) -> dict[str, str]:
    if lang == "ko":
        return {}
    return json.loads((Path(__file__).parent / "translations" / f"{lang}.json").read_text(encoding="utf-8"))


@lru_cache
def _patterns(lang: str) -> list[tuple[re.Pattern, str]]:
    """값이 들어가는 문구. 고정된 글자가 많은 것부터 비교."""
    out = []
    for ko, text in table(lang).items():
        parts = re.split(r"\{\d+\}", ko)
        if len(parts) > 1:
            out.append((sum(map(len, parts)), re.compile("(.*?)".join(map(re.escape, parts)), re.S), text))
    return [(p, t) for _, p, t in sorted(out, key=lambda x: -x[0])]


@lru_cache
def _starts(lang: str) -> list[str]:
    return sorted((k for k in table(lang) if "{" not in k), key=len, reverse=True)


def _try(text: str, lang: str, depth: int) -> str | None:
    """전체를 바꿀 수 있을 때만 결과. 일부만 아는 문구는 None."""
    if not HANGUL.search(text):
        return text
    if (hit := table(lang).get(text)) is not None:
        return hit
    if depth > 6:
        return None
    for p, out in _patterns(lang):
        if m := p.fullmatch(text):
            values = [_lines(v, lang, depth + 1) for v in m.groups()]
            return re.sub(r"\{(\d+)\}", lambda x: values[int(x[1])], out)
    # 이어 붙인 문구: 아는 문구로 시작하면 나머지를 이어서 확인
    for k in _starts(lang):
        if text.startswith(k) and (rest := _try(text[len(k):], lang, depth + 1)) is not None:
            return table(lang)[k] + rest
    return None


def _lines(text: str, lang: str, depth: int) -> str:
    """문구 안의 값. 전체를 모르면 줄마다 확인."""
    if (whole := _try(text, lang, depth)) is not None:
        return whole
    return "\n".join(x if (r := _try(x, lang, depth + 1)) is None else r for x in text.split("\n")) if "\n" in text else text


def tr(text, lang: str | None = None):
    """사람에게 보여 줄 문구를 지금 언어로. 글자가 아닌 값은 그대로."""
    lang = lang or current()
    if lang == "ko" or not isinstance(text, str) or not HANGUL.search(text):
        return text
    if (whole := _try(text, lang, 0)) is not None:
        return whole
    parts = _SPLIT.split(text)
    if len(parts) == 1:
        return text
    return "".join(x if (r := _try(x, lang, 1)) is None else r for x in parts)


def tr_keys(value, *keys: str):
    """응답 자료에서 지정한 항목만 번역. 사용자가 쓴 글이 든 항목은 지정하지 않음."""
    if current() == "ko":
        return value
    if isinstance(value, list):
        return [tr_keys(v, *keys) for v in value]
    if isinstance(value, dict):
        return {k: ([tr(x) for x in v] if isinstance(v, list) and all(isinstance(x, str) for x in v) else tr(v)) if k in keys and not isinstance(v, dict) and not (isinstance(v, list) and v and isinstance(v[0], dict))
                else tr_keys(v, *keys) for k, v in value.items()}
    return value


_LABELS = ("결과", "지시", "직전 지시", "추가 지시", "조치", "변경 파일", "대상 파일", "AI 설명", "명령", "상황", "시도", "교훈", "원인", "증상", "결정", "해결", "주의",
           "통한 방법", "통하지 않은 방법", "실행했지만 이것만으로는 부족했던 방법", "실행하며 알게 된 내용", "작성한 글",
           "결함·장애 번호", "커밋 설명", "되돌린 커밋 설명", "반영한 변경", "실패한 변경", "거절된 변경", "근거 대화")


@lru_cache
def _label_map(lang: str) -> tuple[re.Pattern, dict[str, str]]:
    names = {w: table(lang).get(k, k) for k in _LABELS for w in (k, *(table(x).get(k, k) for x in LANGS))}
    return re.compile(rf"^({'|'.join(map(re.escape, sorted(names, key=len, reverse=True)))})(?=[:：])", re.M), names


def record(text: str | None) -> str | None:
    """노하우 기록과 교훈: 줄 앞의 항목 이름과 서버가 쓴 '결과' 줄만 번역. 내용은 쓴 사람의 글이므로 그대로."""
    if not text:
        return text
    lang = current()
    pat, names = _label_map(lang)
    if lang != "ko":
        text = re.sub(r"^결과: .*$", lambda m: tr(m[0]), text, flags=re.M)
    return pat.sub(lambda m: names[m[1]], text)


def deep(value):
    """관리 명령이 출력하는 자료의 항목 이름과 값. 전체가 같은 문구만 번역."""
    if isinstance(value, dict):
        return {deep(k): deep(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [deep(v) for v in value]
    return value if not isinstance(value, str) or (r := _try(value, current(), 0)) is None else r


# ── 명령줄 ─────────────────────────────────────────────
def say(*args, **kw) -> None:
    """print 대신 사용. 안내 문구만 번역하고 값은 그대로 출력."""
    builtins.print(*(tr(a) if isinstance(a, str) else deep(a) for a in args), **kw)


def ask(prompt: str = "") -> str:
    return builtins.input(tr(prompt))


@contextlib.contextmanager
def messages(lang: str):
    """명령 1회의 언어 지정과 종료 안내 번역."""
    with using(lang):
        try:
            yield
        except SystemExit as e:
            raise SystemExit(tr(e.code)) from e.__cause__


def localize(parser) -> None:
    """argparse 의 도움말 문구 번역. 하위 명령 포함."""
    parser.description, parser.epilog = tr(parser.description), tr(parser.epilog)
    for a in parser._actions:
        if isinstance(a.help, str):
            a.help = tr(a.help)
        a.metavar = tuple(map(tr, a.metavar)) if isinstance(a.metavar, tuple) else tr(a.metavar)
        for c in getattr(a, "_choices_actions", []):
            c.help = tr(c.help)
        if isinstance(a.choices, dict):
            for sub in a.choices.values():
                localize(sub)
