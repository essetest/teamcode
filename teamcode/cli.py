"""개발자 명령줄 도구. 환경변수: TEAMCODE_URL, TEAMCODE_KEY (사내 인증서: SSL_CERT_FILE)"""
import argparse
import os
import ssl
import subprocess
import sys
import time

import httpx


def api(method: str, path: str, **kw):
    url, key = os.environ.get("TEAMCODE_URL"), os.environ.get("TEAMCODE_KEY")
    if not url or not key:
        raise SystemExit("TEAMCODE_URL, TEAMCODE_KEY 환경변수 설정 필요")
    try:
        r = httpx.request(method, url.rstrip("/") + path, headers={"Authorization": f"Bearer {key}"}, timeout=600,
                          verify=ssl.create_default_context(cafile=os.environ.get("SSL_CERT_FILE")), **kw)
    except httpx.HTTPError as e:
        raise SystemExit(f"게이트웨이 접속 실패: {e}") from e
    if r.status_code >= 400:
        raise SystemExit(f"오류 {r.status_code}: {r.text}")
    return r.json()


def git(*args: str, data: str | None = None) -> str:
    p = subprocess.run(["git", *args], input=data, capture_output=True, text=True, encoding="utf-8")
    if p.returncode:
        raise SystemExit(p.stderr.strip())
    return p.stdout


def submit(a):
    print(api("POST", "/api/tasks", json={"repo": a.repo, "instruction": a.instruction, "kind": a.kind, "target": a.target, "ref": a.ref, "assignee": a.to})["id"])


def team(_a):
    for m in api("GET", "/api/members"):
        note = f"{m['runner_name']}  진행 {m['tasks']['working']}, 대기 {m['tasks']['waiting']}, 검토 {m['tasks']['review']}" if m["kind"] == "ai" else m["role"]
        print(f"{'AI  ' if m['kind'] == 'ai' else '사람'}  {m['name']:<16} {note}  [{', '.join(m['repos'])}]")


def start(a):
    tid = api("POST", "/api/tasks", json={"repo": a.repo, "instruction": a.instruction, "kind": a.kind, "target": a.target, "source": "manual"})["id"]
    print(f"{tid}\n수정 후: teamcode verify {tid}\n커밋 시: git commit --trailer 'AI-Task: {tid}'")


def verify(a):
    """현재 작업 폴더 변경분(새 파일 포함)을 원격 기준 브랜치와의 분기점 기준으로 검증 요청."""
    git("add", "--intent-to-add", "--all")
    base = git("merge-base", "HEAD", a.base).strip()
    api("POST", f"/api/tasks/{a.id}/verify", json={"diff": git("diff", "--binary", base), "base_commit": base})
    watch(a)


def show(t: dict, full: bool = False):
    print(f"{t['id']}  {t['status']}  등급 {t['grade'] or '-'}  {t['repo']}  {t['kind']}  단계 {t['step_count']}")
    print("지시:", t["instruction"])
    if t["summary"]:
        print("요약:", t["summary"])
    if t["error"]:
        print("오류:", t["error"])
    marks = {"pass": "통과", "fail": "실패", "warn": "확인", "skip": "생략"}
    for c in (t["verification"] or {}).get("checks", []):
        print(f"  [{marks[c['status']]}] {c['name']}  " + c["detail"].replace("\n", "\n         ")[:2000 if full else 400])


def status(a):
    if a.id:
        show(api("GET", f"/api/tasks/{a.id}"), True)
    else:
        for t in api("GET", "/api/tasks"):
            print(f"{t['id']}  {t['status']:<9} {t['grade'] or '-'}  {t['repo']:<16} {t['assignee'] or '직접':<10} {t['instruction'][:60]}")


def watch(a):
    last = None
    while True:
        t = api("GET", f"/api/tasks/{a.id}")
        now = (t["status"], t["step_count"])
        if now != last:
            print(f"{time.strftime('%H:%M:%S')} {t['status']} 단계 {t['step_count']}", flush=True)
            last = now
        if t["status"] not in ("queued", "running", "verifying"):
            show(t)
            raise SystemExit(0 if t["status"] in ("review", "approved") else 1)
        time.sleep(3)


def diff(a):
    sys.stdout.write((api("GET", f"/api/tasks/{a.id}")["patch"] or {}).get("ai_diff", ""))


def apply(a):
    d = (api("GET", f"/api/tasks/{a.id}")["patch"] or {}).get("ai_diff")
    if not d:
        raise SystemExit("변경분 없음")
    git("apply", "--index", "--3way", "-", data=d)
    print(f"적용 완료. 확인 후: git commit -m '제목' --trailer 'AI-Task: {a.id}'")


def review(a):
    print(api("POST", f"/api/tasks/{a.id}/review", json={"decision": a.decision, "reason": a.reason})["status"])


def search(a):
    r = api("POST", "/api/search", json={"query": a.query, "repo": a.repo})
    for h in r["code"]:
        print(f"{h['path']}:{h['line_start']}-{h['line_end']}  {h['symbol'] or ''}")
    for m in r["memories"]:
        print(f"[사례 {m['task_id'] or m['id']}] {m['title']}")


def ask(a):
    r = api("POST", "/v1/chat/completions", json={"model": "teamcode-rag", "messages": [{"role": "user", "content": a.question}]})
    print(r["choices"][0]["message"]["content"])


def logs(a):
    with open(a.file, encoding="utf-8", errors="replace") as f:
        print(api("POST", "/api/logs/analyze", json={"repo": a.repo, "log": f.read(), "note": a.note})["analysis"])


def main():
    p = argparse.ArgumentParser(prog="teamcode")
    s = p.add_subparsers(required=True, metavar="명령")

    def cmd(name, fn, help_, *args):
        c = s.add_parser(name, help=help_)
        c.set_defaults(fn=fn)
        for x in args:
            c.add_argument(x)
        return c

    for name, fn, h in (("submit", submit, "AI에게 작업 위임"), ("start", start, "대화형 작업 번호 발급")):
        c = cmd(name, fn, h, "repo", "instruction")
        c.add_argument("--kind", default="fix", choices=["fix", "feature", "testgen"])
        c.add_argument("--target", help="대상 클래스 (testgen)")
        if name == "submit":
            c.add_argument("--ref", help="기준 브랜치·커밋. 생략 시 기본 브랜치 최신")
            c.add_argument("--to", metavar="AI팀원", help="담당 AI 팀원. 생략 시 서버 AI")
    cmd("team", team, "같은 저장소를 쓰는 사람과 AI 팀원 목록")
    c = cmd("verify", verify, "내 변경분 검증 요청", "id")
    c.add_argument("--base", default="origin/main", help="비교 기준 브랜치")
    cmd("status", status, "목록·상세 조회").add_argument("id", nargs="?")
    cmd("watch", watch, "완료까지 상태 표시", "id")
    cmd("diff", diff, "변경분 출력", "id")
    cmd("apply", apply, "변경분을 현재 저장소에 적용", "id")
    c = cmd("review", review, "승인·반려", "id")
    c.add_argument("decision", choices=["approve", "reject"])
    c.add_argument("--reason", default="")
    cmd("search", search, "코드·사례 검색", "query").add_argument("--repo")
    cmd("ask", ask, "저장소 근거 질의응답", "question")
    c = cmd("logs", logs, "로그 분석", "repo", "file")
    c.add_argument("--note", default="", help="발생 상황")
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
