"""Secure Coding 조언. 사람이 VS Code 에서 쓰는 코드와 AI 가 만드는 코드를 같은 규칙으로 확인. 인터넷과 모델 없이 동작.

- 규칙: config/secure.yaml. 여러 언어의 정규식 + Java 의 메서드 안 데이터 흐름(이 파일의 _Java)
- 시점: 작업 시작(brief) → 수정 직후(check, advice) → 제출 검증(verifier)
- 한계: 한 메서드 안에서만 값을 추적. 여러 파일에 걸친 흐름은 제출 검증의 find-sec-bugs 와 사람의 검토로 보완
명령: python -m teamcode.secure <파일·폴더 ...>      종료 코드 1 = 높음 수준 약점 있음
"""
import hashlib
import os
import re
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path, PurePosixPath

import yaml

from . import db
from .config import load
from .mask import mask

MAX_CHARS, MAX_LINE = 600_000, 3000
LEVEL = {"high": "높음", "medium": "보통", "low": "참고"}
_ORDER = {"high": 0, "medium": 1, "low": 2}
_EXT = {".java": ("java",), ".py": ("python",), ".js": ("js",), ".jsx": ("js",), ".ts": ("js",), ".tsx": ("js",), ".mjs": ("js",), ".cjs": ("js",),
        ".vue": ("html", "js"), ".html": ("html",), ".htm": ("html",), ".jsp": ("jsp",), ".jspf": ("jsp",), ".tag": ("jsp",),
        ".c": ("c",), ".h": ("c",), ".cc": ("c",), ".cpp": ("c",), ".cxx": ("c",), ".hpp": ("c",), ".cs": ("cs",),
        ".xml": ("xml",), ".properties": ("props",), ".yml": ("props",), ".yaml": ("props",), ".sh": ("sh",), ".bash": ("sh",)}
_TEST = re.compile(r"(^|/)(tests?|__tests__|spec|testdata|fixtures)/|(Test|Tests|IT|TestCase)\.java$|\.(test|spec)\.[jt]sx?$|(^|/)(test_[^/]*|[^/]*_test|conftest)\.py$", re.I)
_VENDOR = re.compile(r"(?i)(^|/)(node_modules|vendor|third[_-]?party|bower_components|ckeditor\w*|smarteditor\w*)/|[.-]min\.js$|(^|/)jquery[\w.-]*\.js$")
_STR = r'"""[\s\S]*?"""|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\''
_LEX = {"c": re.compile(rf"(?P<s>{_STR}|`(?:\\.|[^`\\])*`)|(?P<c>//[^\n]*|/\*[\s\S]*?(?:\*/|\Z))"),
        "python": re.compile(rf"(?P<s>'''[\s\S]*?'''|{_STR})|(?P<c>#[^\n]*)"),
        "props": re.compile(r"(?P<s>\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*')|(?P<c>(?<!\S)#[^\n]*)"),
        "jsp": re.compile(r"(?P<s>(?!))|(?P<c><!--[\s\S]*?(?:-->|\Z)|<%--[\s\S]*?(?:--%>|\Z)|(?<![:\"'\w])//[^\n]*|/\*[\s\S]*?(?:\*/|\Z))"),
        "xml": re.compile(r"(?P<s>(?!))|(?P<c><!--[\s\S]*?(?:-->|\Z)|<%--[\s\S]*?(?:--%>|\Z))")}
_LEXER = {"java": "c", "js": "c", "c": "c", "cs": "c", "python": "python", "props": "props", "sh": "props", "xml": "xml", "html": "jsp", "jsp": "jsp"}
_IGNORE = re.compile(r"teamcode:ignore[ \t]+([a-z][a-z-]+)[ \t]*[:,-]?[ \t]*([^\n]*)")


# ── 규칙 ───────────────────────────────────────────────
def cfg(key: str, default=None):
    return (load().get("secure") or {}).get(key, default)


def enabled() -> bool:
    return bool(cfg("enabled", True))


@lru_cache
def rules() -> dict[str, dict]:
    """기본 규칙 + 현장 규칙(secure.custom) - 제외 규칙(secure.disabled)."""
    path = Path(os.environ.get("TEAMCODE_DEFAULTS", "config/teamcode.yaml")).with_name("secure.yaml")
    out = {}
    for r in [*yaml.safe_load(path.read_text(encoding="utf-8")), *(cfg("custom") or [])]:
        if r["id"] in (cfg("disabled") or []):
            continue
        if not re.fullmatch(r"[a-z][a-z-]+", r["id"]) or r.get("level", "medium") not in LEVEL:
            raise SystemExit(f"secure 규칙 형식 오류: {r['id']}")
        out[r["id"]] = {"cwe": None, "why": "", "fix": "", "good": {}, "topics": [], "level": "medium", **r, "item": r.get("item") or r.get("name") or r["id"],
                        "patterns": {k: [re.compile(p) for p in v] for k, v in (r.get("patterns") or {}).items()}}
    return out


def langs(path: str) -> tuple[str, ...]:
    p = PurePosixPath(path.replace("\\", "/"))
    if p.name.lower() in ("dockerfile", "jenkinsfile") or p.name.lower().endswith(".dockerfile"):
        return ("sh",)
    return _EXT.get(p.suffix.lower(), ())


def suffixes() -> list[str]:
    """확장이 서버에 보낼 파일 종류."""
    return sorted([*_EXT, "dockerfile", "jenkinsfile"])


# ── 검사 ───────────────────────────────────────────────
def _split(text: str, lang: str) -> tuple[str, list[tuple[int, str]]]:
    """(주석을 공백으로 바꾼 코드, 주석 목록). 위치와 줄 수는 그대로 유지."""
    notes = []

    def sub(m: re.Match) -> str:
        if m["c"] is None:
            return m[0]
        notes.append((m.start(), m[0]))
        return re.sub(r"[^\n]", " ", m[0])
    return _LEX[_LEXER[lang]].sub(sub, text), notes


def check(path: str, text: str) -> dict:
    """파일 1개 검사. {"findings": [...], "ignored": [...]}. 지원하지 않는 형식이면 빈 결과."""
    kinds = langs(path)
    if not kinds or not enabled() or len(text) > MAX_CHARS or _VENDOR.search(path.replace("\\", "/")):
        return {"findings": [], "ignored": []}
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines, hits, active = text.split("\n"), [], rules()
    if any(len(s) > MAX_LINE for s in lines):    # 압축된 묶음 파일(min.js 등)
        text = "\n".join("" if len(s) > MAX_LINE else s for s in lines)
        lines = text.split("\n")
    starts = [0]
    for s in lines:
        starts.append(starts[-1] + len(s) + 1)
    from bisect import bisect_right
    line_of = lambda pos: bisect_right(starts, pos)      # noqa: E731

    def hit(rule: str, line: int, note: str = "") -> None:
        if rule in active and 0 < line <= len(lines):
            hits.append((rule, line, note))
    code, notes = _split(text, kinds[0])
    test = bool(_TEST.search(path.replace("\\", "/")))
    _secrets(code, notes, kinds[0], line_of, hit, test)
    if not test:                                # 시험 코드는 실제 키 형식만 확인
        more = ("mapper",) if "xml" in kinds and re.search(r"<!DOCTYPE\s+(?:mapper|sqlMap)|<(?:mapper|sqlMap)\s", text) else ()
        for r in active.values():
            for lang in (*kinds, *more):
                for p in r["patterns"].get(lang, ()):
                    for m in p.finditer(code):
                        if r["id"] == "empty-catch" and any(m.start() < at < m.end() + 120 and not code[m.end():at].strip(" ") for at, _ in notes):
                            continue            # 무시하는 이유를 주석으로 남김
                        hit(r["id"], line_of(m.start() + len(m[0]) - len(m[0].lstrip())))
        if "java" in kinds:
            _Java(code, hit, {line_of(at + i) for at, note in notes for i in (0, len(note) - 1)}).run()
    return _collect(lines, hits, notes, line_of)


def _collect(lines: list[str], hits: list, notes: list, line_of) -> dict:
    skip = {}                                   # 줄 번호 → {규칙: 이유}. 주석이 있는 줄과 바로 다음 줄에 적용
    for pos, note in notes:
        for m in _IGNORE.finditer(note):
            at, why = line_of(pos + m.start()), re.sub(r"\s*(\*/|--%?>)\s*$", "", m[2]).strip()
            if why:                             # 이유 없는 예외 표시는 인정하지 않음
                skip.setdefault(at, {})[m[1]] = why
    found, ignored, seen, active = [], [], set(), rules()
    for rule, line, note in sorted(set(hits), key=lambda h: (h[1], _ORDER[active[h[0]]["level"]], h[0], not h[2])):
        if (rule, line) in seen:
            continue
        seen.add((rule, line))
        r, s = active[rule], lines[line - 1]
        body = s.strip()
        f = {"rule": rule, "item": r["item"], "level": r["level"], "cwe": r["cwe"], "line": line, "start": len(s) - len(s.lstrip()), "end": len(s.rstrip()),
             "note": note, "why": r["why"], "fix": r["fix"],
             "fp": hashlib.sha256(f"{rule}\0{re.sub(r'\\s+', '', body)}".encode()).hexdigest()[:16]}
        why = skip.get(line, {}).get(rule) or skip.get(line - 1, {}).get(rule)
        if why:
            ignored.append({**f, "reason": why[:200]})
        else:
            found.append(f)
    return {"findings": found, "ignored": ignored}


# ── 비밀값 ─────────────────────────────────────────────
_NAMED = re.compile(r"""(?ix)(?<![\w$])(?P<name>[\w.$-]{0,60}(?:password|passwd|passphrase|pwd|secret|api[_-]?key|access[_-]?key|private[_-]?key|token|credential)s?[\w-]{0,20})
    ["']?\s*(?::\s*[\w<>\[\]|. ]{1,40})?\s*(?:=(?!=)|:|=>)\s*(?:new\s+String\()?[rbu]?(?P<q>["'`])(?P<value>[^"'`\n]{4,300})(?P=q)""")
_CALL = re.compile(r"""(?i)\b(?:set(?:Password|Passwd|Pwd|SecretKey|ApiKey)\(\s*|DriverManager\.getConnection\([^()\n]{1,300},\s*)"(?P<value>[^"\n]{4,200})"\s*\)""")
_PROP = re.compile(r"(?i)^[ \t]*(?:-[ \t]+)?(?P<name>[\w.-]*(?:password|passwd|passphrase|pwd|secret|api[_-]?key|access[_-]?key|private[_-]?key|token))[ \t]*[=:][ \t]*(?P<q>[\"']?)(?P<value>[^\s\"'#][^\"'\n]{3,300}?)(?P=q)[ \t]*$", re.M)
_XMLV = re.compile(r"(?i)<(?P<name>[\w.-]*(?:password|passwd|secret))>\s*(?P<value>[^<\s]{4,200})\s*</|\bname=\"(?P<name2>[\w.]*(?:password|passwd|secret))\"\s+value=\"(?P<value2>[^\"\n]{4,200})\"")
_LABEL = re.compile(r"(?i)(type|url|uri|endpoint|field|name|label|title|header|path|file|param|parameter|prefix|suffix|msg|message|error|regex|pattern|policy|rule|length|len|size|min|max|expir\w*|ttl|hint|placeholder|column|query|sql|format|encoder|algorithm|alg|scheme|class|style|role|scope|audience|issuer|provider|key_?id|status|state|mode|text|desc\w*)s?$")
_FAKE = re.compile(r"(?i)^(?:x{3,}|\*{3,}|\.{3,}|-+|<.*>|\[.*\]|(?:your|example|sample|dummy|placeholder|insert|enter)\b.*|(?:your|my)[-_ ].*|.*\bexample\b.*|changeit|none|null|true|false|undefined|optional|required)$")


def _is_secret(name: str, value: str) -> bool:
    v = value.strip()
    if _LABEL.search(name) or _FAKE.match(v) or re.search(r"^\$\w+$|\$\{|\$\(|\{\{|#\{|\{\w*\}|%[sd(]|<%|\bENC\(|\{cipher\}|[가-힣ぁ-ヴ一-龥]|\s", v) or re.match(r"https?:|/|\./|classpath:|file:|env:|vault:", v):
        return False
    if re.search(r"(?i)passw|passwd|pwd|passphrase", name):
        # 화면 항목 이름, 설정 이름 등: "password", "user.password", "newPwd"
        return not re.fullmatch(r"(?i)[\w.\[\]-]*(?:password|passwd|passphrase|pwd|pw)(?:[_-]?(?:confirm\w*|check|new|old|again|input|hash))?", v)
    return len(v) >= 8 and bool(re.search(r"\d", v)) and not re.fullmatch(r"[a-z]+(?:[._-][a-z]+)+\d{0,2}|\w+\(.*\)", v)


def _secrets(code: str, notes: list, lang: str, line_of, hit, test: bool) -> None:
    tags = re.compile(r"\[가림:(?!주민번호)")
    shaped = lambda s: len(tags.findall(mask(s))) > len(tags.findall(s))      # noqa: E731
    for i, s in enumerate(code.split("\n"), 1):
        if len(s) >= 16 and shaped(s):
            hit("hardcoded-secret", i, "실제 키 형식의 값")
    if not test and not re.search(r"\\u[0-9a-fA-F]{4}", code):          # 화면 문구 파일 제외
        for p in ({"props": (_PROP,), "sh": (_NAMED, _PROP), "xml": (_XMLV,)}.get(lang) or (_NAMED, _CALL)):
            for m in p.finditer(code):
                g = m.groupdict()
                name, value = g.get("name") or g.get("name2") or "password", g.get("value") or g.get("value2") or ""
                if _is_secret(name, value):
                    hit("hardcoded-secret", line_of(m.start("value2" if g.get("value2") else "value")), f"{name.strip('. ')[-60:]} 의 값")
    for pos, note in notes:
        for m in re.finditer(r"(?i)(?:password|passwd|pwd|비밀번호|비번|패스워드|암호)[ \t]*(?:는|은)?[ \t]*[:=][ \t]*[\"'`]?(?=\S{0,60}[\d!@#$%^&*])([^\s\"'`<>${}()]{6,60})", note):
            if not re.search(r"[가-힣ぁ-ヴ一-龥]", m[1]):
                hit("comment-secret", line_of(pos + m.start()))
        if len(note) >= 16 and shaped(note):
            hit("comment-secret", line_of(pos), "실제 키 형식의 값")


# ── Java: 메서드 안 데이터 흐름 ────────────────────────
_SAFE_CALL = re.compile(r"(?i)^(?:parse\w*|valueOf|to(?:Int|Long|Number|Integer)\w*|size|length|count|indexOf|hashCode|ordinal|getOrDefault|"
                        r"(?:is|to)?(?:validate|sanitize|escape|encode(?!Base64|ToString|Hex)|clean|clear|filter|normalize|check|verify|allow|whitelist|quote|strip|enquote|remove(?=CRLF|Tag|Xss))\w*|\w*(?:Black|White)List|htmlEscape|forHtml\w*|randomUUID|currentTimeMillis|nanoTime)$")
_GUARD = re.compile(r"(?i)(?:valid|sanit|check|verif|allow|whitelist|permit|assert|require)")
_SOURCE = {"getParameter", "getParameterValues", "getHeader", "getQueryString", "getOriginalFilename", "getSubmittedFileName", "getPathInfo", "getRequestURI", "getCookies",
           "getHeaders", "getParameterMap", "getParameterNames", "getReader", "getInputStream"}
_WEB_ARG = re.compile(r"@(?:RequestParam|PathVariable|RequestHeader|CookieValue|RequestBody|ModelAttribute|QueryParam|PathParam|FormParam|HeaderParam)\b")
_PLAIN = re.compile(r"^(?:int|long|short|byte|double|float|boolean|char|Integer|Long|Short|Byte|Double|Float|Boolean|Character|BigDecimal|BigInteger|LocalDate|LocalDateTime|Instant|Date|UUID|Timestamp)(?:\[\]|\.\.\.)?$")
_SQL = re.compile(r"(?i)\b(?:select\b[\s\S]*\bfrom|insert\s+into|update\b[\s\S]*\bset|delete\s+from|merge\s+into|where|order\s+by|drop\s+table|alter\s+table|call\s+\w)\b")
_SQL_SINK = {"executeQuery", "executeUpdate", "executeLargeUpdate", "execute", "addBatch", "prepareStatement", "prepareCall", "createQuery", "createNativeQuery", "createSQLQuery",
             "query", "queryForObject", "queryForList", "queryForMap", "queryForRowSet", "queryForStream", "update", "batchUpdate", "nativeQuery", "sql"}
_FILE_NEW = {"File", "FileInputStream", "FileOutputStream", "FileReader", "FileWriter", "RandomAccessFile", "FileSystemResource", "PrintWriter"}
_CLOSE = {"FileInputStream", "FileOutputStream", "FileReader", "FileWriter", "RandomAccessFile", "ZipFile", "Socket", "ServerSocket", "ZipInputStream", "ZipOutputStream", "Scanner"}
_XML_NEW = {"DocumentBuilderFactory", "SAXParserFactory", "XMLInputFactory", "TransformerFactory", "SchemaFactory", "SAXTransformerFactory"}
_SECRET_NAME = re.compile(r"(?i)(?:token|passw|passwd|pwd|secret|otp|session_?(?:id|key)|salt|nonce|auth_?(?:code|num|key)|cert_?num|temp_?pw|api_?key|encrypt\w*key)")
_LEAK_ARG = re.compile(r"(?i)^(?!\w*(?:passed|change|day|cnt|count|valid|check|result|expire|has|is_?)(?:\w*)(?:pwd|passw))(?:\w+\.)*(?:get)?(?:\w*(?:password|passwd|pwd|secret|accessToken|apiKey|ssn|jumin\w*|residentNo|rrn))(?:\(\))?$")


class _Val:
    """식 1개의 해석 결과. lit: 알 수 있는 글자, dyn: 알 수 없는 값 포함, mix: 글자와 알 수 없는 값을 이어 붙임, taint: 요청에서 온 값."""
    __slots__ = ("lit", "dyn", "mix", "taint", "who")

    def __init__(self, lit="", dyn=False, mix=False, taint=False, who=""):
        self.lit, self.dyn, self.mix, self.taint, self.who = lit, dyn, mix, taint, who

    def __add__(self, o: "_Val") -> "_Val":
        return _Val((self.lit + " " + o.lit)[:20_000], self.dyn or o.dyn, self.mix or o.mix or bool(self.dyn and o.lit.strip() or o.dyn and self.lit.strip()), self.taint or o.taint,
                    self.who if self.taint or not o.taint and self.who else o.who)

    def either(self, o: "_Val") -> "_Val":
        """둘 중 하나의 값. 이어 붙인 것이 아니므로 mix 는 각자의 것만 유지."""
        return _Val((self.lit + " " + o.lit)[:20_000], self.dyn or o.dyn, self.mix or o.mix, self.taint or o.taint, self.who if self.taint or not o.taint and self.who else o.who)


class _Java:
    def __init__(self, code: str, hit, noted: set[int]):
        from .index import _JAVA
        self.noted = noted                          # 주석이 있는 줄
        self.raw = code.encode()
        self.root, self.hit = _JAVA.parse(self.raw).root_node, hit
        self.fields: dict[str, tuple[str, object, bool]] = {}      # 이름 → (자료형, 값, 상수 여부)

    def t(self, n) -> str:
        return self.raw[n.start_byte:n.end_byte].decode(errors="replace") if n else ""

    def walk(self, n):
        stack = [n]
        while stack:
            x = stack.pop()
            yield x
            stack += reversed(x.children)

    def run(self) -> None:
        methods = []
        for n in self.walk(self.root):
            if n.type == "field_declaration":
                mods = self.t(n.children[0]) if n.children and n.children[0].type == "modifiers" else ""
                for d in n.children_by_field_name("declarator"):
                    self.fields[self.t(d.child_by_field_name("name"))] = (self.t(n.child_by_field_name("type")), d.child_by_field_name("value"), "final" in mods)
            elif n.type in ("method_declaration", "constructor_declaration", "static_initializer"):
                methods.append(n)
        for m in methods:
            _Method(self, m).run()


class _Method:
    def __init__(self, j: _Java, node):
        self.j, self.node, self.t, self.hit = j, node, j.t, j.hit
        self.body = node.child_by_field_name("body") or next((c for c in node.children if c.type == "block"), None)
        self.types: dict[str, str] = {}
        self.values: dict[str, list] = {}       # 변수 → 대입한 식. "+" 표시는 이어 붙이기
        self.params: dict[str, bool] = {}       # 매개변수 → 요청에서 온 값인지
        self.calls, self.news, self.guarded = [], [], set()
        self.text = self.t(self.body)
        self.memo: dict[str, _Val] = {}

    def nodes(self):
        """안쪽 클래스의 메서드는 따로 검사하므로 제외."""
        stack = [self.body] if self.body else []
        while stack:
            x = stack.pop()
            yield x
            stack += [c for c in reversed(x.children) if c.type not in ("method_declaration", "constructor_declaration")]

    def name(self, call) -> str:
        return self.t(call.child_by_field_name("name"))

    def args(self, call) -> list:
        a = call.child_by_field_name("arguments")
        return [c for c in a.named_children if c.type not in ("line_comment", "block_comment")] if a else []

    def at(self, n) -> int:
        return n.start_point[0] + 1

    def run(self) -> None:
        for p in (self.node.child_by_field_name("parameters") or self.node).named_children if self.node.type != "static_initializer" else []:
            if p.type in ("formal_parameter", "spread_parameter") and (nm := p.child_by_field_name("name")):
                self.types[self.t(nm)] = self.t(p.child_by_field_name("type"))
                self.params[self.t(nm)] = bool(_WEB_ARG.search(self.t(p)))
        for n in self.nodes():
            if n.type in ("local_variable_declaration", "resource", "enhanced_for_statement"):
                ty = self.t(n.child_by_field_name("type"))
                for d in n.children_by_field_name("declarator") or [n]:
                    nm, v = self.t(d.child_by_field_name("name")), d.child_by_field_name("value")
                    self.types[nm] = ty
                    if v:
                        self.values.setdefault(nm, []).append((v, False))
            elif n.type == "assignment_expression":
                nm = self.t(n.child_by_field_name("left")).removeprefix("this.")
                self.values.setdefault(nm, []).append((n.child_by_field_name("right"), "+=" in self.t(n.child_by_field_name("operator"))))
            elif n.type == "method_invocation":
                self.calls.append(n)
                nm, obj, args = self.name(n), self.t(n.child_by_field_name("object")), self.args(n)
                if nm in ("append", "insert") and re.fullmatch(r"\w+", root := re.split(r"\.(?:append|insert)\(", obj)[0]):
                    self.values.setdefault(root, []).extend((a, True) for a in args)
                elif nm in ("put", "add", "addAll", "offer", "push", "setProperty") and args and re.fullmatch(r"\w+", obj):
                    self.values.setdefault(obj, []).append((args[-1], False))        # 묶음에 넣은 값
                elif nm in ("matches", "startsWith") and re.fullmatch(r"\w+", obj):
                    self.guarded.add(obj)
                elif _GUARD.search(nm) and not re.search(r"(?i)null|empty|blank", nm) or nm in ("contains", "containsKey", "matches", "matcher"):
                    self.guarded |= {self.t(a) for a in args if a.type == "identifier"}
            elif n.type == "object_creation_expression":
                self.news.append(n)
            elif n.type == "catch_clause":
                self.catch(n)
        for c in self.calls:
            self.call(c)
        for n in self.news:
            self.new(n)
        self.declared()

    # ── 식 해석 ────────────────────────────────────────
    def ev(self, n, depth: int = 0) -> _Val:
        if n is None or depth > 25:
            return _Val(dyn=n is not None)
        k = n.type
        if k in ("string_literal", "character_literal", "text_block"):
            return _Val(self.t(n).strip("\"'"))
        if k.endswith("_literal") or k in ("true", "false", "class_literal"):
            return _Val("1" if "integer" in k else "")
        if k == "identifier" or k == "field_access" and self.t(n).startswith("this."):
            return self.var(self.t(n).removeprefix("this."), depth)
        if k == "field_access":
            return _Val() if re.fullmatch(r"[A-Z][A-Z0-9_]*", self.t(n.child_by_field_name("field"))) else _Val(dyn=True, who=self.t(n))
        if k == "binary_expression":
            if self.t(n.child_by_field_name("operator")) != "+":
                return _Val()
            return self.ev(n.child_by_field_name("left"), depth + 1) + self.ev(n.child_by_field_name("right"), depth + 1)
        if k == "ternary_expression":
            return self.ev(n.child_by_field_name("consequence"), depth + 1).either(self.ev(n.child_by_field_name("alternative"), depth + 1))
        if k in ("parenthesized_expression", "cast_expression"):
            if k == "cast_expression" and _PLAIN.match(self.t(n.child_by_field_name("type"))):
                return _Val()
            return self.ev(n.child_by_field_name("value") or n.named_children[-1], depth + 1)
        if k in ("array_access",):
            return self.ev(n.child_by_field_name("array"), depth + 1)
        if k in ("array_initializer", "array_creation_expression"):
            return self.any(n.named_children if k == "array_initializer" else [c for c in n.children if c.type == "array_initializer"], depth)
        if k == "object_creation_expression":
            return self.join(self.args(n), depth) if re.match(r"(?:String|StringBuilder|StringBuffer|InputStreamReader|BufferedReader|URI|URL)$", self.t(n.child_by_field_name("type"))) else self.any(self.args(n), depth)
        if k == "method_invocation":
            return self.ev_call(n, depth)
        if k in ("unary_expression", "instanceof_expression", "update_expression", "null_literal", "method_reference", "lambda_expression", "scoped_type_identifier", "type_identifier"):
            return _Val()
        return _Val(dyn=True, who=self.t(n)[:60])

    def join(self, nodes, depth) -> _Val:
        out = _Val()
        for a in nodes:
            out = out + self.ev(a, depth + 1)
        return out

    def any(self, nodes, depth) -> _Val:
        out = _Val()
        for a in nodes:
            out = out.either(self.ev(a, depth + 1))
        return out

    def ev_call(self, n, depth) -> _Val:
        nm, obj, args = self.name(n), n.child_by_field_name("object"), self.args(n)
        if nm in _SOURCE:
            return _Val(dyn=True, taint=True, who=self.t(n)[:80])
        if nm in ("format", "formatted", "join", "concat"):
            parts = [*([obj] if nm != "format" and nm != "join" and obj else []), *args]
            vals = [self.ev(a, depth + 1) for a in parts]
            if nm in ("format", "formatted") and vals and not re.search(r"%(?:\d+\$)?[-#+ 0,(]*\d*(?:\.\d+)?s", vals[0].lit) and vals[0].lit and not vals[0].dyn:
                return _Val(vals[0].lit)            # %d 처럼 숫자만 넣는 형식
            out = _Val()
            for v in vals:
                out = out + v
            return out
        if nm == "nCopies":
            return self.ev(args[-1], depth + 1) if args else _Val()
        if nm == "getProperty" and len(args) > 1:
            return _Val(self.ev(args[1], depth + 1).lit, dyn=True, who=self.t(n)[:80])
        if _SAFE_CALL.match(nm):
            return _Val()
        base = self.ev(obj, depth + 1) if obj else _Val()
        if nm in ("append", "insert"):
            return base + self.join(args, depth)
        if nm in ("toString", "trim", "strip", "toUpperCase", "toLowerCase", "substring", "replace", "replaceAll", "intern", "get", "orElse", "getBytes", "build", "create", "of", "getValue", "split", "toURL"):
            return base + self.join(args, depth) if nm in ("create", "of") else base
        return _Val(dyn=True, taint=base.taint or any(self.ev(a, depth + 1).taint for a in args), who=base.who if base.taint else self.t(n)[:80])

    def var(self, nm: str, depth: int) -> _Val:
        if nm in self.memo:
            return self.memo[nm]
        self.memo[nm] = _Val()                      # 자기 자신을 참조하는 식(sql = sql + x)의 반복 방지
        ty = self.types.get(nm)
        if ty is None and nm in self.j.fields:
            ty, v, const = self.j.fields[nm]
            out = self.ev(v, depth + 1) if const and v is not None else _Val() if _PLAIN.match(ty) else _Val(dyn=True, who=nm)
        elif ty and _PLAIN.match(ty):
            out = _Val()
        elif nm not in self.values:
            out = _Val(dyn=nm in self.params or ty is None and not nm.isupper() or ty is not None, taint=self.params.get(nm, False), who=nm)
        else:
            out = _Val(dyn=True, taint=self.params[nm], who=nm) if nm in self.params else _Val()
            for v, add in self.values[nm]:
                x = self.ev(v, depth + 1)
                out = out + x if add or re.search(rf"\b{re.escape(nm)}\b", self.t(v)) else out.either(x)
            if out.taint and not out.who:
                out.who = nm
        if nm in self.guarded:
            out = _Val(out.lit, False, False, False)  # 허용 목록·형식 확인을 거친 값
        self.memo[nm] = out
        return out

    # ── 호출 확인 ──────────────────────────────────────
    def call(self, n) -> None:
        nm, obj, args, at = self.name(n), self.t(n.child_by_field_name("object")), self.args(n), self.at(n)
        obj = re.sub(r"^(?:[a-z]\w*\.)+(?=[A-Z])", "", obj)              # java.nio.file.Paths → Paths
        first = self.ev(args[0]) if args else _Val()
        mention = lambda v: f"섞인 값: {v.who}" if v.who else ""       # noqa: E731
        if nm in _SQL_SINK and args:
            if first.mix and _SQL.search(first.lit):
                self.hit("sql-injection", at, mention(first))
            elif first.taint and nm.startswith(("execute", "prepare", "create")):
                self.hit("sql-injection", at, mention(first))
        elif nm == "getInstance" and args and obj in ("Cipher", "KeyGenerator", "MessageDigest"):
            if re.match(r"(?i)\s*(?:(?:DES|DESede|TripleDES|RC2|RC4|ARCFOUR|Blowfish)\b|AES/ECB|AES$|MD[245]$|SHA-?1?$)" if obj != "KeyGenerator" else r"(?i)\s*(?:DES|DESede|RC2|RC4|ARCFOUR|Blowfish)$", first.lit.rstrip()):
                self.hit("weak-crypto", at)
        elif nm == "exec" and re.search(r"(?i)runtime", obj + self.types.get(obj, "")):
            if self.any(args[:1], 0).dyn:
                self.hit("command-injection", at, mention(first))
        elif nm == "command" and self.shell(args):
            self.hit("command-injection", at)
        elif nm in ("sendRedirect",) and first.taint:
            self.hit("open-redirect", at, mention(first))
        elif nm in ("setHeader", "addHeader") and len(args) > 1 and re.search(r"(?i)res", obj) and self.ev(args[1]).taint:
            self.hit("response-splitting", at, mention(self.ev(args[1])))
        elif nm in ("print", "println", "write", "append", "printf", "format") and args and re.search(r"(?i)getWriter\(\)|getOutputStream\(\)", obj + self.source(obj)):
            v = self.any(args, 0)
            if v.taint:
                self.hit("xss", at, mention(v))
            elif re.search(r"\b(?:e|ex|exception|t)\.(?:getMessage|toString|getStackTrace)\(", self.t(n)):
                self.hit("error-exposure", at)
        elif nm in ("getForObject", "getForEntity", "postForObject", "postForEntity", "exchange") and first.taint:
            self.ssrf(at, args[0], first)
        elif nm in ("search", "searchForObject", "authenticate") and re.search(r"(?i)ldap|ctx|context|dir", obj + self.types.get(obj, "")) and len(args) > 1:
            v = self.ev(args[1])
            if v.mix and re.search(r"\(\s*\w+\s*=|=", v.lit):
                self.hit("ldap-injection", at, mention(v))
        elif nm in ("evaluate", "compile", "selectNodes", "selectSingleNode") and first.mix and re.search(r"(?i)xpath|node|doc", obj + self.types.get(obj, "")):
            self.hit("xpath-injection", at, mention(first))
        elif nm in ("eval", "parseExpression") and first.dyn and re.search(r"(?i)engine|script|parser|spel|expression", obj + self.types.get(obj, "")):
            self.hit("code-injection", at, mention(first))
        elif nm == "forName" and obj == "Class" and first.taint:
            self.hit("code-injection", at, mention(first))
        elif nm in ("get", "of") and obj in ("Paths", "Path") or nm == "resolve" and args:
            v = self.any(args, 0)
            if v.taint and not self.contained():
                self.hit("path-traversal", at, mention(v))
        elif nm == "transferTo" and "getOriginalFilename" in self.text and not re.search(r"(?i)extension|\bext\b|contentType|endsWith|allowed", self.text):
            self.hit("unsafe-upload", at)
        elif nm == "initialize" and args and self.t(args[0]) in ("512", "768", "1024") and "KeyPairGenerator" in self.source(obj) and not re.search(r'"EC', self.source(obj)):
            self.hit("short-key", at)
        elif nm == "init" and args and self.t(args[0]) in ("40", "56", "64") and "KeyGenerator" in self.source(obj):
            self.hit("short-key", at)
        elif nm in ("random", "nextInt", "nextLong", "nextDouble", "nextBytes") and (obj == "Math" if nm == "random" else "new Random" in obj + self.source(obj)):
            if _SECRET_NAME.search(self.target(n)) or _SECRET_NAME.search(self.t(self.node.child_by_field_name("name"))):
                self.hit("weak-random", at)
        elif nm in ("digest", "update") and args and re.search(r"(?i)passw|passwd|pwd", self.t(args[0])) and "MessageDigest" in obj + self.source(obj) and not re.search(r"(?i)salt", self.text):
            self.hit("unsalted-hash", at)
        elif nm == "readObject" and not args and not re.search(r"setObjectInputFilter|ObjectInputFilter|resolveClass", self.text) and re.search(r"(?i)ObjectInput", obj + self.source(obj) + self.types.get(obj, "")):
            self.hit("deserialization", at)
        elif nm == "printStackTrace" and not args:
            self.hit("error-exposure", at, "로그 도구 대신 화면 출력으로 상세 오류 표시")
        elif nm in ("trace", "debug", "info", "warn", "error", "println", "printf") and re.search(r"(?i)^(?:\w*\.)?(?:log|logger|_log|LOG\w*)$|^System\.(?:out|err)$", obj):
            for a in args:
                parts = [x for x in self.walk_plus(a)]
                if any(_LEAK_ARG.match(self.t(x)) for x in parts):
                    self.hit("sensitive-log", at)
        elif nm == "newInstance" and obj in _XML_NEW | {"SAXReader"} and not self.xml_safe():
            if re.search(r"\.\s*(?:parse|newDocumentBuilder|newSAXParser|createXML\w+|newTransformer|transform|newSchema)\(", self.text) or self.node.type != "method_declaration":
                if obj not in ("TransformerFactory", "SAXTransformerFactory", "SchemaFactory") or re.search(r"StreamSource\((?!\s*\))", self.text):
                    self.hit("xxe", at)
        if nm in ("openConnection", "openStream", "openChannel", "send", "sendAsync"):
            pass                                    # 주소 생성 위치(new URL, URI.create)에서 확인
        elif nm == "create" and obj == "URI" and first.taint:
            self.ssrf(at, args[0], first)

    def ssrf(self, at: int, arg, v: _Val) -> None:
        # 앞부분이 고정된 주소면 접속 서버를 바꿀 수 없음
        if not re.match(r"\s*https?://[^/\s]+/", v.lit):
            self.hit("ssrf", at, f"섞인 값: {v.who}" if v.who else "")

    def walk_plus(self, n):
        if n.type == "binary_expression":
            for c in (n.child_by_field_name("left"), n.child_by_field_name("right")):
                yield from self.walk_plus(c)
        else:
            yield n

    def source(self, var: str) -> str:
        """변수에 대입한 식의 글자. 자료형 추정용."""
        if not re.fullmatch(r"\w+", var or ""):
            return ""
        f = self.j.fields.get(var)
        return " ".join([*(self.t(v) for v, _ in self.values.get(var, [])), self.t(f[1]) if f and f[1] else ""])

    def target(self, n) -> str:
        """이 식의 결과를 받는 변수 이름."""
        while n and n.type not in ("block", "method_declaration", "lambda_expression"):
            if n.type == "variable_declarator":
                return self.t(n.child_by_field_name("name"))
            if n.type == "assignment_expression":
                return self.t(n.child_by_field_name("left"))
            n = n.parent
        return ""

    def contained(self) -> bool:
        return bool(re.search(r"\.\s*startsWith\(|FilenameUtils\s*\.\s*getName\(|\.\s*getFileName\(\)", self.text)) and bool(re.search(r"normalize\(|getCanonicalPath\(|toRealPath\(|getName\(|getFileName\(", self.text))

    def xml_safe(self) -> bool:
        return bool(re.search(r"disallow-doctype-decl|FEATURE_SECURE_PROCESSING|ACCESS_EXTERNAL_(?:DTD|STYLESHEET)|SUPPORT_DTD|IS_SUPPORTING_EXTERNAL_ENTITIES|external-general-entities", self.text))

    def shell(self, args) -> bool:
        items = args
        if len(args) == 1 and args[0].type == "method_invocation":
            items = self.args(args[0])
        elif len(args) == 1 and args[0].type == "array_creation_expression":
            items = [c for x in args[0].children if x.type == "array_initializer" for c in x.named_children]
        head = [self.ev(a) for a in items]
        return len(head) > 2 and bool(re.search(r"(?i)(?:^|/)(?:ba|z|k)?sh$|cmd(?:\.exe)?$|powershell", head[0].lit.strip())) and any(v.dyn for v in head[2:])

    def new(self, n) -> None:
        ty, args, at = self.t(n.child_by_field_name("type")).split(".")[-1], self.args(n), self.at(n)
        if ty in _FILE_NEW and args:
            v = self.any(args, 0)
            if v.taint and not self.contained():
                self.hit("path-traversal", at, f"섞인 값: {v.who}" if v.who else "")
        elif ty == "ProcessBuilder" and self.shell(args):
            self.hit("command-injection", at)
        elif ty in ("URL", "URI") and args:
            v = self.ev(args[0])
            if v.taint:
                self.ssrf(at, args[0], v)
        elif ty == "SAXReader" and not self.xml_safe():
            self.hit("xxe", at)
        elif ty == "Cookie":
            if not re.search(r"setHttpOnly\(\s*true", self.text) or not re.search(r"setSecure\(\s*true", self.text):
                self.hit("cookie-exposure", at)
        elif ty == "ModelAndView" and args and self.ev(args[0]).taint:
            self.hit("open-redirect", at)

    def catch(self, n) -> None:
        inner = self.t(n.child_by_field_name("body"))[1:-1]
        nm = self.t(next((c for c in n.named_children if c.type == "catch_formal_parameter"), None))
        # 이유를 주석으로 남겼거나 이름으로 무시를 표시한 경우 제외
        if not inner.strip() and not re.search(r"\b(?:ignored?|expected|unused|_)$", nm) and not self.j.noted & set(range(self.at(n), n.end_point[0] + 2)):
            self.hit("empty-catch", self.at(n))

    # ── 선언 확인 ──────────────────────────────────────
    def declared(self) -> None:
        name = self.t(self.node.child_by_field_name("name"))
        inner = re.sub(r"\s", "", self.text)
        if name == "checkServerTrusted" and inner == "{}":
            self.hit("cert-validation", self.at(self.node), "서버 인증서를 확인하지 않음")
        elif name == "verify" and inner == "{returntrue;}" and "SSLSession" in self.t(self.node.child_by_field_name("parameters")):
            self.hit("cert-validation", self.at(self.node), "서버 이름을 확인하지 않음")
        for r in self.nodes():
            if r.type == "return_statement" and r.named_children:
                v = self.ev(r.named_children[0])
                if v.taint and v.lit.strip().startswith("redirect:") and not re.match(r"redirect:\s*/\w", v.lit.strip()):
                    self.hit("open-redirect", self.at(r), f"섞인 값: {v.who}" if v.who else "")
        for n in self.nodes():                      # 닫지 않는 연결·파일
            if n.type != "local_variable_declaration":
                continue
            for d in n.children_by_field_name("declarator"):
                v, nm = d.child_by_field_name("value"), self.t(d.child_by_field_name("name"))
                if v is None:
                    continue
                opened = v.type == "object_creation_expression" and self.t(v.child_by_field_name("type")).split(".")[-1] in _CLOSE and "System.in" not in self.t(v) \
                    or v.type == "method_invocation" and (self.name(v) == "getConnection" and re.search(r"(?i)\bconnection$", self.types.get(nm, "")) or self.name(v) in ("newInputStream", "newOutputStream") and self.t(v.child_by_field_name("object")) == "Files")
                if opened and not self.handed(nm, d):
                    self.hit("resource-leak", self.at(n), f"닫지 않는 변수: {nm}")

    def handed(self, nm: str, decl) -> bool:
        """닫거나, 반환하거나, 다른 객체에 넘긴 변수는 제외. 스트림을 감싼 객체를 닫는 경우 포함."""
        rest = self.text.replace(self.t(decl), "", 1)
        e = re.escape(nm)
        return bool(re.search(rf"\b{e}\s*\.\s*close\(|\breturn\s+{e}\b|\btry\s*\([^{{]*\b{e}\b|=\s*{e}\s*;|\bnew\s+\w+(?:<[^>]*>)?\([^;]*\b{e}\b|\b(?:close\w*|release\w*)\([^;)]*\b{e}\b", rest))


# ── 비교와 조언 ────────────────────────────────────────
def fresh(before: list[dict], after: list[dict]) -> list[dict]:
    """이번 변경으로 새로 생긴 약점. 줄이 밀리거나 들여쓰기만 바뀐 기존 약점은 제외."""
    old, out = Counter(f["fp"] for f in before), []
    for f in after:
        if old[f["fp"]]:
            old[f["fp"]] -= 1
        else:
            out.append(f)
    return out


def example(rule: str, path: str) -> str:
    g, kinds = rules()[rule]["good"], langs(path)
    alias = {"mapper": "xml", "cs": "cs", "html": "html"}
    return next((g[alias.get(k, k)] for k in kinds if alias.get(k, k) in g), "") or ("" if not g or len(g) > 1 else next(iter(g.values())))


def line_text(f: dict) -> str:
    return f"{f['line']}번째 줄 [{LEVEL[f['level']]}] {f['item']}" + (f" (CWE-{f['cwe']})" if f["cwe"] else "") + (f" - {f['note']}" if f["note"] else "")


def advice(path: str, items: list[dict], limit: int = 5) -> str:
    """AI 에게 전달하는 문장. 같은 약점의 설명과 예는 한 번만."""
    items = [f for f in items if f["level"] != "low"]
    if not items:
        return ""
    out, told = [f"<보안조언>\n{path} 의 방금 수정에 보안약점 {len(items)}건:"], set()
    for f in sorted(items, key=lambda f: (_ORDER[f["level"]], f["line"]))[:limit]:
        out.append("- " + line_text(f))
        if f["rule"] not in told:
            told.add(f["rule"])
            out.append(f"  위험: {f['why']}\n  해결: {f['fix']}" + (f"\n  예: {x}" if (x := example(f["rule"], path)) else ""))
    if len(items) > limit:
        out.append(f"- 그 밖에 {len(items) - limit}건")
    out.append("</보안조언>\n지금 고친 뒤 계속 진행. 확인 결과 문제가 아니면 그대로 두고, 이유를 마지막 답변에 기재")
    return "\n".join(out)


def brief(repo_id: int | None, instruction: str, limit: int = 4) -> str:
    """작업 시작 전 안내: 지시 내용과 관련된 약점 + 이 저장소에서 반복된 약점."""
    if not enabled():
        return ""
    low, active = instruction.lower(), rules()
    word = lambda t: re.search(rf"(?<![a-z]){re.escape(t)}(?![a-z])", low) if t.isascii() else t in low       # noqa: E731
    score = {r["id"]: sum(bool(word(t)) for t in r["topics"]) for r in active.values()}
    often = frequent(repo_id) if repo_id else {}
    pick = sorted((i for i in active if score[i] or i in often), key=lambda i: (-(i in often), -score[i], _ORDER[active[i]["level"]]))[:limit]
    return "\n".join(f"- {active[i]['item']}: {active[i]['fix']}" + (f" (이 저장소에서 최근 {often[i]}건 발견)" if i in often else "") for i in pick)


# ── 기록 ───────────────────────────────────────────────
def frequent(repo_id: int, least: int = 3) -> dict[str, int]:
    return {r["rule"]: r["n"] for r in db.rows("""SELECT rule, count(DISTINCT (path, fp)) AS n FROM secure_findings WHERE repo_id=%s AND found_at > now() - interval '180 days'
        GROUP BY rule HAVING count(DISTINCT (path, fp)) >= %s ORDER BY n DESC LIMIT 3""", repo_id, least)}


def record(repo_id: int, source: str, ref: str, path: str, new: list[dict], now: list[dict]) -> None:
    """발견과 해결 기록. 개인 평가에 쓰지 않도록 사람 이름은 저장하지 않음."""
    keep = [f["fp"] for f in now]
    db.run("UPDATE secure_findings SET fixed_at=now() WHERE repo_id=%s AND source=%s AND ref=%s AND path=%s AND fixed_at IS NULL AND fp <> ALL(%s)", repo_id, source, ref, path[:1000], keep)
    for f in new:
        db.run("""INSERT INTO secure_findings(repo_id,source,ref,path,rule,level,fp) VALUES (%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT (repo_id,source,ref,path,rule,fp) DO UPDATE SET fixed_at=NULL WHERE secure_findings.fixed_at IS NOT NULL""", repo_id, source, ref, path[:1000], f["rule"], f["level"], f["fp"])


def review(path: str, before: str | None, after: str | None, repo_id: int | None = None, ref: str = "", told: list[str] = ()) -> dict:
    """AI 의 수정 1건: 새로 생긴 약점과 전달할 조언. told: 이미 전달한 약점."""
    if after is None or not langs(path) or not enabled():
        return {"findings": [], "text": ""}
    now = check(path, after)["findings"]
    new = fresh(check(path, before)["findings"], now) if before else now
    if repo_id and ref:
        record(repo_id, "ai", ref, path, new, now)
    return {"findings": new, "text": advice(path, [f for f in new if f["fp"] not in told])}


def stats(repo_ids: list[int], days: int = 90) -> list[dict]:
    active = rules()
    rows = db.rows("""SELECT rule, count(*) FILTER (WHERE source='ai') AS ai, count(*) FILTER (WHERE source='ai' AND fixed_at IS NOT NULL) AS ai_fixed,
        count(*) FILTER (WHERE source='editor') AS editor, count(*) FILTER (WHERE source='editor' AND fixed_at IS NOT NULL) AS editor_fixed
        FROM secure_findings WHERE repo_id = ANY(%s) AND found_at > now() - make_interval(days => %s) GROUP BY rule ORDER BY count(*) DESC""", repo_ids, days)
    return [{**r, "item": active[r["rule"]]["item"] if r["rule"] in active else r["rule"], "level": active[r["rule"]]["level"] if r["rule"] in active else "low"} for r in rows]


def verify_files(files: dict[str, tuple[str | None, str]]) -> dict:
    """제출 검증. files: {경로: (변경 전, 변경 후)}. {"high": [...], "other": [...], "ignored": [...]}"""
    out = {"high": [], "other": [], "ignored": []}
    for path, (old, new) in files.items():
        a, b = check(path, new), check(path, old) if old is not None else {"findings": [], "ignored": []}
        for f in fresh(b["findings"], a["findings"]):
            if f["level"] != "low":
                out["high" if f["level"] == "high" else "other"].append(f"{path}:{line_text(f)}\n  해결: {f['fix']}")
        out["ignored"] += [f"예외 표시 추가 {path}:{f['line']} {f['item']} - {f['reason']}" for f in fresh(b["ignored"], a["ignored"])]
    return out


def main(args: list[str]) -> int:
    skip, files, high = {".git", "node_modules", "target", "build", "dist", "out", ".venv", "__pycache__"}, [], 0
    for a in map(Path, args):
        files += [a] if a.is_file() else sorted(p for p in a.rglob("*") if p.is_file() and not skip & set(p.parts))
    for p in files:
        if not langs(str(p)) or p.stat().st_size > MAX_CHARS:
            continue
        for f in check(p.as_posix(), p.read_text(encoding="utf-8", errors="replace"))["findings"]:
            high += f["level"] == "high"
            print(f"{p}:{line_text(f)}")
    return 1 if high else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    os.environ.setdefault("TEAMCODE_DB_URL", "postgresql://-")           # DB 와 서버 없이도 실행 가능
    os.environ.setdefault("TEAMCODE_DATA_DIR", "/tmp")
    raise SystemExit(main(sys.argv[1:]))
