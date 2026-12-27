"""검증기. 새 작업 폴더에 변경분을 적용한 뒤 7개 검사를 순서대로 실행.

결과: {"passed": bool, "checks": [{"name","status","detail"}]}
status: pass | fail | warn(통과, 사람 확인) | skip
"""
import json
import re
import shlex
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

from . import gitops, sandbox, secure
from .config import data_path, load
from .gitops import Workspace

_SKIP_TEST = re.compile(r"@(Disabled|Ignore)\b|skipTests|maven\.test\.skip|testFailureIgnore|\bassume(True|False|That)\s*\(")
_TEST = re.compile(r"@(Test|ParameterizedTest|RepeatedTest)\b")
_ASSERT = re.compile(r"\b(assert\w*|verify|fail|expect\w*)\s*\(")


def is_test(path: str) -> bool:
    return "/src/test/" in f"/{path}" or bool(re.search(r"(Test|Tests|IT)\.java$", path))


def parse_diff(diff: str) -> dict[str, dict]:
    """{경로: {"new","deleted","added":{줄번호:내용},"removed":[내용]}}"""
    files, cur, line, in_hunk = {}, None, 0, False
    for raw in diff.splitlines():
        if raw.startswith("diff --git "):
            m = re.match(r'diff --git "?a/(.*?)"? "?b/(.*?)"?$', raw)
            if not m:                           # 건너뛰면 그 파일이 검사에서 빠지므로 전체 거부
                raise ValueError(f"변경분 형식 오류: {raw[:200]}")
            cur = files.setdefault(m[2], {"new": False, "deleted": False, "old": m[1], "link": "", "added": {}, "removed": []})
            in_hunk = False
        elif cur is None:
            continue
        elif raw.startswith("@@"):
            line, in_hunk = int(re.search(r"\+(\d+)", raw)[1]), True
        elif not in_hunk:
            cur["new"] |= raw.startswith("new file")
            cur["deleted"] |= raw.startswith("deleted file")
            if x := re.match(r"new (?:file )?mode (120000|160000)", raw):
                cur["link"] = x[1]
        elif raw.startswith("+"):
            cur["added"][line] = raw[1:]
            line += 1
        elif raw.startswith("-"):
            cur["removed"].append(raw[1:])
        elif not raw.startswith("\\"):
            line += 1
    return files


def check_integrity(files: dict) -> dict:
    bad, warn = [], []
    for path, f in files.items():
        added, removed = "\n".join(f["added"].values()), "\n".join(f["removed"])
        moved = f["old"] != path
        if f.get("link") == "160000":
            bad.append(f"다른 저장소 연결(submodule) 추가: {path}")
        elif f.get("link"):
            warn.append(f"바로가기(심볼릭 링크) 추가: {path} → {added[:200]}")
        if is_test(f["old"]) and (f["deleted"] or (moved and not is_test(path))):
            bad.append(f"테스트 파일 삭제: {f['old']}")
        elif is_test(path) and not f["new"]:
            if len(_TEST.findall(removed)) > len(_TEST.findall(added)):
                bad.append(f"테스트 수 감소: {path}")
            elif len(_ASSERT.findall(removed)) > len(_ASSERT.findall(added)):
                bad.append(f"검증문 수 감소: {path}")
            else:
                warn.append(f"기존 테스트 변경: {path}")
        if _SKIP_TEST.search(added):
            bad.append(f"테스트 무력화 구문 추가: {path}")
        if re.search(r"(^|/)(pom\.xml|build\.gradle(\.kts)?|settings\.xml|\.mvn/.*)$", path):
            warn.append(f"빌드 설정 변경: {path}")
    if bad:
        return _r("무결성", "fail", bad)
    return _r("무결성", "warn" if warn else "pass", warn)


def _text(ws: Workspace, path: str) -> str | None:
    if not secure.langs(path):
        return None
    try:
        p = ws.path(path)                       # 심볼릭 링크를 통한 외부 파일 읽기 차단
        return p.read_text(encoding="utf-8", errors="replace") if p.is_file() and p.stat().st_size <= secure.MAX_CHARS else None
    except ValueError:
        return None


def _before(repo: dict, commit: str, f: dict) -> str | None:
    if f["new"] or not secure.langs(f["old"]):
        return None
    text = gitops.git(repo, "show", f"{commit}:{f['old']}")
    return text if len(text) <= secure.MAX_CHARS else None


def check_secure(files: dict, strict: bool) -> dict:
    r = secure.verify_files(files)
    status = "fail" if r["high"] and strict and secure.cfg("block", True) else "warn" if any(r.values()) else "pass"
    return _r("보안", status, [*r["high"][:20], *r["other"][:20], *r["ignored"][:20]])


def _r(name: str, status: str, detail) -> dict:
    return {"name": name, "status": status, "detail": detail if isinstance(detail, str) else "\n".join(detail)}


def error_lines(log: str, limit: int = 60) -> str:
    """빌드 로그에서 오류 구간만 추출."""
    lines = log.splitlines()
    keep = set()
    for i, s in enumerate(lines):
        if re.search(r"ERROR|FAIL|Exception|error:|Caused by|시간 초과", s):
            keep.update(range(i, min(i + 3, len(lines))))
    picked = [lines[i] for i in sorted(keep)] or lines[-limit:]
    return "\n".join(picked[:limit])


NO_PARTS = "검증 서버에 없는 Maven 부품:"


def missing_text(log: str) -> str:
    """부품이 없어 멈춘 빌드의 원인과 해결 방법. 다른 원인이면 빈 문자열."""
    names = re.findall(r"in offline mode and the artifact (\S+) has not been downloaded", log) or re.findall(r"(\S+) has not been downloaded from it before", log)
    if not names:
        return ""
    return (f"{NO_PARTS} {', '.join(dict.fromkeys(names[:10]))}\n"
            "검증은 인터넷 없이 실행하므로 미리 받아 둔 부품만 사용 가능. 해결: 필요한 의존성을 넣은 pom.xml 을 저장소에 push → 웹의 저장소 관리에서 '지금 갱신' → 작업 다시 요청")


def starter_pom(jdk: int) -> str:
    """pom.xml 이 없는 저장소의 기본 구성. 필요한 부품은 검증 이미지에 포함(deploy/sandbox/starter.sh)."""
    text = (Path(__file__).parent / "starter-pom.xml").read_text(encoding="utf-8")
    return re.sub(r"(<maven.compiler.release>)\d+", rf"\g<1>{jdk}", text)


def _xml(ws: Workspace, path) -> ET.Element | None:
    p = ws.path(str(path.relative_to(ws.dir)))        # 심볼릭 링크를 통한 외부 파일 읽기 차단
    if not p.is_file() or p.stat().st_size > 50_000_000:
        return None
    text = p.read_text(encoding="utf-8", errors="replace")
    if "<!ENTITY" in text:
        return None
    return ET.fromstring(re.sub(r"<!DOCTYPE[^>]*>", "", text))


def test_results(ws: Workspace) -> dict[str, bool]:
    """{클래스#메서드: 통과 여부}. 건너뛴 테스트는 제외."""
    out: dict[str, bool] = {}
    for f in ws.dir.glob("**/target/surefire-reports/TEST-*.xml"):
        root = _xml(ws, f)
        for c in root.iter("testcase") if root is not None else []:
            if c.find("skipped") is None:
                key = f"{c.get('classname')}#{c.get('name')}"
                out[key] = out.get(key, True) and c.find("failure") is None and c.find("error") is None
    return out


def _names(classes: list[str]) -> list[str]:
    """테스트 결과 파일에서 읽은 클래스 이름. 저장소의 코드가 만든 값이므로 명령에 넣기 전에 형식 확인."""
    return [c for c in classes if re.fullmatch(r"[\w.$*]+", c)]


def run_tests(ws: Workspace, repo: dict, only: list[str] | None = None, coverage: bool = False) -> tuple[dict, str]:
    only = _names(only or [])
    sel = f"-Dtest={shlex.quote(','.join(only))} -Dsurefire.failIfNoSpecifiedTests=false" if only else ""
    agent = '-DargLine="-javaagent:/opt/tools/jacoco/jacocoagent.jar=destfile=/work/.teamcode/jacoco.exec"' if coverage else ""
    script = (f"rm -rf $(find . -path '*/target/surefire-reports' -type d); mkdir -p .teamcode; "
              f"{sandbox.MVN} -Dmaven.test.failure.ignore=true {sel} {agent} test")
    code, log = sandbox.run(ws.dir, repo, script)
    res = test_results(ws)
    if code and not res:
        raise BuildError(missing_text(log) or error_lines(log))
    return res, log


class BuildError(Exception):
    pass


def spotbugs(ws: Workspace, repo: dict) -> set[str] | None:
    """고위험 경고와 보안 경고의 집합. 줄 번호 제외 → 단순 줄 이동을 신규 경고로 보지 않음. 보안 경고는 앞에 [보안 높음], [보안 보통] 표시."""
    if repo["jdk"] < 11 or not load().verify.spotbugs:
        return None
    script = ("dirs=$(find . -path '*/target/classes' -type d); [ -z \"$dirs\" ] && exit 0; mkdir -p .teamcode; "
              "sec=$(ls /opt/tools/findsecbugs/findsecbugs-plugin-*.jar 2>/dev/null | head -1); "       # 0.1.2 이하에서 만든 이미지에는 없음
              "java -Xmx2g -cp '/opt/tools/spotbugs/*' edu.umd.cs.findbugs.FindBugs2 -medium -effort:default ${sec:+-pluginList $sec} "
              "-xml=.teamcode/spotbugs.xml $dirs")
    code, log = sandbox.run(ws.dir, repo, script)
    f = ws.dir / ".teamcode/spotbugs.xml"
    if not f.exists():
        return None
    root, out = _xml(ws, f), set()
    if root is None:
        return None
    for b in root.iter("BugInstance"):
        high, sec = b.get("priority") == "1", b.get("category") == "SECURITY"
        if not high and not sec:
            continue
        c, m = b.find("Class"), b.find("Method")
        out.add(("[보안 높음] " if high else "[보안 보통] ") * sec + f"{b.get('type')} {c.get('classname')}" + (f"#{m.get('name')}" if m is not None else ""))
    return out


def baseline(repo: dict, commit: str) -> dict:
    """변경 전 상태의 테스트·정적 분석 결과. 빌드에 성공하면 커밋별 1회만 실행 후 재사용."""
    cache = data_path("baseline", repo["name"]) / f"{commit}-sec.json"      # 보안 검사 추가 전에 저장한 결과는 미사용
    if cache.exists():
        return json.loads(cache.read_text())
    if not gitops.has_pom(repo, commit):        # 새로 시작하는 저장소: 비교할 빌드가 없으므로 변경분에서 나온 경고는 모두 신규
        return {"build": False, "passed": [], "all": [], "bugs": []}
    ws = Workspace(repo, commit, f"base-{uuid.uuid4().hex[:8]}")
    try:
        try:
            res, _ = run_tests(ws, repo)
            out = {"build": True, "passed": sorted(k for k, ok in res.items() if ok), "all": sorted(res)}
            bugs = spotbugs(ws, repo)
            out["bugs"] = None if bugs is None else sorted(bugs)
        except BuildError as e:
            out = {"build": False, "passed": [], "all": [], "bugs": None, "error": str(e)}
        if out["build"]:                        # 빌드 실패는 의존성 미수집 같은 일시 오류일 수 있음. 저장하면 이후 검증에서 기존 테스트 확인이 계속 빠짐
            cache.write_text(json.dumps(out, ensure_ascii=False))
        return out
    finally:
        ws.discard()


def coverage(ws: Workspace, repo: dict, files: dict) -> tuple[int, int, list[str]]:
    """(실행된 변경 줄, 실행 가능한 변경 줄, 실행 안 된 위치)"""
    if not (ws.dir / ".teamcode/jacoco.exec").exists():
        return 0, 0, []
    sandbox.run(ws.dir, repo, "a=''; for d in $(find . -path '*/target/classes' -type d); do a=\"$a --classfiles $d\"; done; "
                "java -jar /opt/tools/jacoco/jacococli.jar report .teamcode/jacoco.exec $a --xml .teamcode/jacoco.xml")
    f = ws.dir / ".teamcode/jacoco.xml"
    root = _xml(ws, f) if f.exists() else None
    if root is None:
        return 0, 0, []
    hit = {}
    for pkg in root.iter("package"):
        for sf in pkg.findall("sourcefile"):
            hit[f"{pkg.get('name')}/{sf.get('name')}"] = {int(l.get("nr")): int(l.get("ci")) > 0 for l in sf.findall("line")}
    done = total = 0
    missed = []
    for path, f_ in files.items():
        if is_test(path) or not path.endswith(".java"):
            continue
        lines = next((v for k, v in hit.items() if path.endswith("/" + k) or path == k), {})
        for n in f_["added"]:
            if n in lines:
                total += 1
                done += lines[n]
                if not lines[n]:
                    missed.append(f"{path}:{n}")
    return done, total, missed


def mutation(ws: Workspace, repo: dict, target: str, tests: list[str]) -> tuple[int, int, list[str]]:
    """(검출 수, 전체 수, 놓친 결함). PIT 사용. target: 정규화된 클래스 이름."""
    if repo["jdk"] < 11:
        return 0, 0, []
    if not re.fullmatch(r"[A-Za-z_][\w.$]*", target):
        raise ValueError("대상 클래스 이름 형식 오류")
    classes = ",".join([target, target + "$*"])
    script = f"""set -e; mkdir -p .teamcode
mod=$(find . -path '*/target/classes/{target.replace('.', '/')}.class' | head -1 | sed 's#/target/classes/.*##'); cd "$mod"
{sandbox.MVN} -q {sandbox.CLASSPATH} -Dmdep.outputFile=/tmp/cp -Dmdep.includeScope=test
ver=$(grep -o 'junit-platform-engine-[0-9.]*[0-9]' /tmp/cp | head -1 | sed 's/.*-//')
launcher=$(find /m2/org/junit/platform/junit-platform-launcher /opt/tools/m2/org/junit/platform/junit-platform-launcher -name "*-$ver.jar" 2>/dev/null | head -1)
java -cp "/opt/tools/pitest/*:$launcher:target/classes:target/test-classes:$(cat /tmp/cp)" \
 org.pitest.mutationtest.commandline.MutationCoverageReport --reportDir /work/.teamcode/pit --targetClasses '{classes}' \
 --targetTests {shlex.quote(",".join(_names(tests)))} --sourceDirs src/main/java --outputFormats XML --timestampedReports=false --threads 4"""
    _, log = sandbox.run(ws.dir, repo, script)
    f = ws.dir / ".teamcode/pit/mutations.xml"
    root = _xml(ws, f) if f.exists() else None
    if root is None:
        raise RuntimeError("PIT 실행 실패: " + error_lines(log, 15))
    killed = total = 0
    alive = []
    for m in root.iter("mutation"):
        total += 1
        if m.get("detected") == "true":
            killed += 1
        else:
            alive.append(f"{m.findtext('sourceFile')}:{m.findtext('lineNumber')} {m.findtext('mutator').split('.')[-1]}")
    return killed, total, alive


def verify(repo: dict, commit: str, diff: str, kind: str = "fix", target: str | None = None, strict: bool = True, focus: set[str] | None = None) -> dict:
    """strict: AI 가 만든 변경분. 새로 생긴 높음 수준의 보안약점이 있으면 실패. 사람의 직접 작업은 확인 표시만.
    focus: 테스트가 실행해야 하는 파일. 협업의 부분은 담당 파일만, 공통 약속은 빈 값(구현 전이라 테스트 없음)."""
    cfg = load().verify
    checks: list[dict] = []

    def done(ok: bool) -> dict:
        return {"passed": ok, "checks": checks}

    ws = Workspace(repo, commit, f"verify-{uuid.uuid4().hex[:8]}")
    try:
        ws.apply(diff)
        # 받은 글이 아니라 실제로 적용된 결과를 검사: 'diff --git' 줄이 없는 옛 형식으로 테스트 삭제를 숨기는 경우 차단
        files = parse_diff(ws.diff())
        if not files:
            checks.append(_r("무결성", "fail", "변경분 없음"))
            return done(False)
        links = sorted(p for p, f in parse_diff(diff).items() if f["link"] == "160000")
        checks.append(check_integrity(files) if not links else _r("무결성", "fail", f"다른 저장소 연결(submodule) 추가: {', '.join(links)}"))
        if checks[-1]["status"] == "fail":
            return done(False)
        if secure.enabled():
            checks.append(check_secure({p: (_before(repo, commit, f), t) for p, f in files.items() if not f["deleted"] and (t := _text(ws, p)) is not None}, strict))
            if checks[-1]["status"] == "fail":
                return done(False)
        base = baseline(repo, commit)
        try:
            res, log = run_tests(ws, repo, coverage=True)
        except BuildError as e:
            checks.append(_r("빌드", "fail", str(e)))
            return done(False)
        checks.append(_r("빌드", "pass", ""))

        # 기존 테스트: 변경 전 통과 → 변경 후 실패·누락이면 재실행으로 불안정 여부 확인
        broken = [t for t in base["passed"] if not res.get(t)]
        flaky = []
        for _ in range(cfg.flaky_runs - 1):
            if not broken:
                break
            again, _ = run_tests(ws, repo, only=sorted({t.split("#")[0] for t in broken}))
            flaky += [t for t in broken if again.get(t)]
            broken = [t for t in broken if not again.get(t)]
        if broken:
            checks.append(_r("기존 테스트", "fail", broken[:20] + [error_lines(log, 40)]))
            return done(False)
        if flaky:
            checks.append(_r("기존 테스트", "warn", ["불안정 테스트(채점 제외):", *flaky]))
        elif not base["all"]:
            checks.append(_r("기존 테스트", "warn", "미검증: 기존 테스트 없음"))
        else:
            checks.append(_r("기존 테스트", "pass", f"{len(base['passed'])}개 통과 유지"))

        new = {t: ok for t, ok in res.items() if t not in base["all"]}
        failed = [t for t, ok in new.items() if not ok]
        hit, total, missed = coverage(ws, repo, files if focus is None else {p: f for p, f in files.items() if p in focus})
        if failed:
            checks.append(_r("신규 테스트", "fail", failed[:20] + [error_lines(log, 40)]))
            return done(False)
        if kind == "testgen" and not new:
            checks.append(_r("신규 테스트", "fail", "추가된 테스트 없음"))
            return done(False)
        if total and not hit:
            checks.append(_r("신규 테스트", "fail", ["변경 코드를 실행하는 테스트 없음", *missed[:10]]))
            return done(False)
        info = f"신규 {len(new)}개 통과, 변경 줄 실행 {hit}/{total}"
        checks.append(_r("신규 테스트", "warn" if missed else "pass", [info, *missed[:10]]))

        if kind == "testgen" and target and repo["jdk"] >= 11:
            names = {t.split("#")[0] for t in new}
            names |= {n.split("$")[0] for n in names}          # @Nested 안쪽 클래스는 바깥 클래스 없이 PIT 실행 불가
            killed, muts, alive = mutation(ws, repo, target, sorted(names))
            score = 100 * killed / muts if muts else 0
            ok = score >= cfg.mutation_min
            checks.append(_r("테스트 품질", "pass" if ok else "fail",
                             [f"삽입 결함 검출 {killed}/{muts} ({score:.0f}%), 기준 {cfg.mutation_min}%", *alive[:15]]))
            if not ok:
                return done(False)
        else:
            checks.append(_r("테스트 품질", "skip", "테스트 생성 작업 전용"))

        bugs = spotbugs(ws, repo)
        if bugs is None or base["bugs"] is None:
            off = repo["jdk"] < 11 or not cfg.spotbugs
            checks.append(_r("정적 분석", "skip" if off else "warn", "미사용 설정" if off else "분석 도구 실행 실패. 샌드박스 이미지 확인"))
        else:
            fresh = sorted(bugs - set(base["bugs"]))
            stop = [b for b in fresh if not b.startswith("[보안") or b.startswith("[보안 높음]") and strict and secure.enabled() and secure.cfg("block", True)]
            checks.append(_r("정적 분석", "fail" if stop else "warn" if fresh else "pass", fresh))
            if stop:
                return done(False)
        return done(True)
    finally:
        ws.discard()
