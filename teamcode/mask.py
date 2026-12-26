"""비밀번호·접속 키·주민등록번호 가림. 저장·색인·외부 전송·학습 데이터 생성 직전에 적용.

접속 키 형식은 projectmem(MIT)과 team-memory(Apache-2.0)의 검사 규칙을 옮긴 것. 정규식을 Python 에 맞게 수정함. 문구는 THIRD-PARTY-NOTICES.md 와 NOTICE 참고.
형식이 정해진 값과 '이름=값' 형태만 찾음. 문장 속에 흩어 쓴 비밀번호처럼 형식이 없는 값은 찾지 못함.
"""
import re

HIDE = "[가림]"
_NAME = r"(?:password|passwd|passphrase|pwd|secret[_-]?key|private[_-]?key|secret|api[_-]?key|access[_-]?key|token|비밀번호|패스워드|비번)"

# 값의 모양만으로 확실한 것. 앞에서부터 차례로 적용
_RULES = [
    # 끝 표시가 잘려 나간 개인키도 본문 줄까지 가림. \n 이 글자로 들어온 JSON 문자열 포함
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----(?:(?:(?!-----BEGIN )[\s\S]){0,20000}?-----END [A-Z ]*PRIVATE KEY(?: BLOCK)?-----"
                r"|(?:(?:\s|\\[rn])+(?:[-+>|#][ \t]*)?(?:(?:Proc-Type|DEK-Info|Version|Comment): [^\r\n\\]*|[A-Za-z0-9+/=]{20,}))*)"), "[가림:개인키]"),
    (re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._~+/=-]{12,}"), rf"\1 {HIDE}"),
    (re.compile(r"(?i)(authorization[\"']?\s*[:=]\s*[\"']?basic)\s+[A-Za-z0-9+/=]{8,}"), rf"\1 {HIDE}"),
    (re.compile(r"\b(?:AKIA|ASIA|ABIA|ACCA)[0-9A-Z]{16}\b"), "[가림:AWS 키]"),
    (re.compile(r"(?i)(aws.{0,20}secret.{0,20}[:=]\s*\\?[\"']?)[A-Za-z0-9/+=]{40}(?![A-Za-z0-9/+=])"), rf"\1{HIDE}"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b|\bgithub_pat_[A-Za-z0-9_]{60,}\b"), "[가림:GitHub 키]"),
    (re.compile(r"\bgl(?:pat|dt|rt|cbt|ptt)-[A-Za-z0-9_-]{20,}"), "[가림:GitLab 키]"),
    (re.compile(r"\bxox[abeoprs]-[A-Za-z0-9-]{10,}|\bxapp-[A-Za-z0-9-]{20,}"), "[가림:Slack 키]"),
    (re.compile(r"(https://hooks\.slack\.com/services/)T[A-Za-z0-9_]+/B[A-Za-z0-9_]+/[A-Za-z0-9_]+"), rf"\1{HIDE}"),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{35}"), "[가림:Google 키]"),
    (re.compile(r"\b(?:sk|pk|rk)_(?:live|test)_[A-Za-z0-9]{20,}\b"), "[가림:Stripe 키]"),
    # OpenAI·Anthropic·OpenRouter. 숫자가 하나도 없으면 화면 스타일 이름 등으로 보고 제외
    (re.compile(r"\bsk-(?=[A-Za-z_-]*\d)[A-Za-z0-9_-]{32,}"), "[가림:AI 서비스 키]"),
    (re.compile(r"\bak-(?=[A-Za-z_-]*\d)[A-Za-z0-9_-]{40,}"), "[가림:TeamCode 키]"),
    (re.compile(r"\b(?:npm_[A-Za-z0-9]{36}|hf_[A-Za-z0-9]{30,})\b"), "[가림:배포 키]"),
    (re.compile(r"\b\d{8,10}:AA[A-Za-z0-9_-]{33}\b"), "[가림:Telegram 키]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{10,}"), "[가림:JWT]"),
    # 주소 속 비밀번호: postgres://app:비밀번호@호스트. ${DB_PW} 같은 자리 표시는 유지
    (re.compile(r"(\b[A-Za-z][A-Za-z0-9+.-]{1,20}://[^\s/:@\"'<>]{0,64}:)(?![${<%\[*])[^\s/\"'<>]+(@[^\s/\"'<>@])"), rf"\1{HIDE}\2"),
    # Oracle: jdbc:oracle:thin:계정/비밀번호@주소, sqlplus 계정/비밀번호@주소
    (re.compile(r"(?i)(jdbc:oracle:\w+:[^\s/:@\"']+/)(?![${<%\[*])(?:\\?\"[^\"\s]+\"|[^\s\"'@]+)(@)"), rf"\1{HIDE}\2"),
    (re.compile(r"(?i)(\b(?:sqlplus|sqlldr|expdp|impdp|rman|(?<![\w/])(?:exp|imp)(?= +[\w$#]+/))\b[^\n|;&]{0,80}?[\s=\"'][\w$#]+/)(?![${<%\[*])[^\s\"'@/]{3,}(@|(?=[\s\"']|$))"), rf"\1{HIDE}\2"),
    (re.compile(r"(?i)(jdbc:\S{1,300}?:)[^/\s:@]{1,200}(@)"), rf"\1{HIDE}\2"),
    # setPassword("값"), 명령 옵션 --password 값
    (re.compile(rf"(?i)({_NAME}\(\s*\\?[\"'])(?![${{<%\[*])[^\"'\\\s]{{4,}}(?=\\?[\"']\s*\))"), rf"\1{HIDE}"),
    (re.compile(rf"(?i)(\s--?[\w-]*{_NAME}[ \t]+[\"']?)(?![\s\"'$<\[{{(%*-])[^\s\"']{{4,}}"), rf"\1{HIDE}"),
    (re.compile(r"\b\d{6}-[1-8]\d{6}\b"), "[가림:주민번호]"),
]

# <password>값</password>
_TAG = re.compile(rf"(?i)(<[\w:.-]{{0,40}}{_NAME}>\s*)(?![\s\"'<$\[{{(]|#\{{)[^\s<]{{4,}}")
# password=값, "secret": "값", \"token\": \"값\"
_ASSIGN = re.compile(rf"""(?ix)(?P<head> {_NAME} (?:\\?["'])? [ \t]{{0,40}} (?: ={{1,3}} | != | := | => | (?<!\s): | :(?=[ \t]) ) [ \t]{{0,40}} )
    (?: (?P<q>\\?["']) (?![<$\[{{(] | \#\{{ | %[sd({{] | :[A-Za-z_]\w*\b | \?) (?P<quoted> (?: (?!(?P=q)) [^\n] ){{4,4000}} ) (?=(?P=q))
      | (?![\s"'<$\[{{(\\] | \#\{{ | %[sd({{] | :[A-Za-z_]\w*\b | \?) (?P<value> (?: \\(?!["'nrt\\]) | [^\s"'<>,;&)\\] ){{4,}} ) )""")
_KOREAN = re.compile(r"((?:비밀번호|패스워드|비번|암호)(?:는|은|가|이|를|을)?\s*[:=]?\s*[\"'`]?)(?!(?:AES|SHA|MD5|RSA|DES|SEED|ARIA|HMAC|PBKDF|BCrypt|ORA-|UTF|RFC|HTTP|SSO)"
                     r"|[A-Za-z_]+\d?\()(?=[^\s\"'`]{0,60}\d)([A-Za-z0-9!@#$%^&*_+=.~-]{4,})", re.I)
_TYPE = re.compile(r"(?i)(string|str|number|boolean|bool|int|long|bytes|char|any|unknown|object|void|null|none|nil|undefined|true|false|required|optional|varchar2?|text)\??!?$")
_CODE = re.compile(r"(?i)\b(password|passwd|pwd|pw|secret|token|key|apikey|env|environ|config|cfg|conf|props|properties|settings|request|req|res|this|self|user|dto|vo|param|params)\b")


def _assign(m: re.Match) -> str:
    """코드 표현(함수 호출, 다른 변수, 자료형)과 화면 안내 문장은 비밀이 아니므로 유지. 숫자가 섞인 한 단어는 가림."""
    if q := m["q"]:
        v = m["quoted"]
        if re.fullmatch(rf"[A-Z_]*{_NAME}[A-Z_]*", v, re.I) and v.isupper():
            return m[0]                         # KEY_TOKEN = "SERVER_TOKEN" 같은 항목 이름
        message = " " in v and (re.search(r"[가-힣ぁ-ヴ一-龥]", v) or re.search(_NAME, v, re.I))
        return m[0] if message else m["head"] + q + HIDE
    v, after = m["value"], m.string[m.end():m.end() + 1]
    name = v.rstrip("?!")
    if _TYPE.match(v) or re.fullmatch(r"[a-z]{1,3}[})]+", v) or (after == " " and re.fullmatch(r"match|await|async|func|struct|lambda|load|read|this|self|with|when", v)) or re.match(r"[A-Za-z_][\w.:]*[(\[]", v) or (after in ("(", "[", "<") and re.fullmatch(r"[A-Za-z_][\w.:]*", v)):
        return m[0]
    if re.fullmatch(r"[A-Za-z_]\w*(\??\.[A-Za-z_]\w*)+", name) and (_CODE.search(re.sub(r"[_.]", " ", name)) or re.search(_NAME, name, re.I)):
        return m[0]                             # cfg.db.password, process.env.DB_PW
    if re.fullmatch(r"[A-Za-z_]+", name) and re.search(rf"{_NAME}$", name, re.I):
        return m[0]                             # this.password = newPassword
    return m["head"] + HIDE


def mask(text: str) -> str:
    for pattern, repl in _RULES:
        text = pattern.sub(repl, text)
    return _KOREAN.sub(rf"\1{HIDE}", _ASSIGN.sub(_assign, _TAG.sub(rf"\1{HIDE}", text)))


_KEY = re.compile(rf"(?i)[\w-]*{_NAME}")


def mask_obj(value):
    """JSON 자료 전체. 이름이 비밀번호·키인 항목은 값의 모양과 관계없이 가림."""
    if isinstance(value, str):
        return mask(value)
    if isinstance(value, list):
        return [mask_obj(v) for v in value]
    if isinstance(value, dict):
        return {k: HIDE if isinstance(v, str) and len(v) >= 4 and v[0] not in "$[<{" and isinstance(k, str) and _KEY.fullmatch(k) else mask_obj(v)
                for k, v in value.items()}
    return value
