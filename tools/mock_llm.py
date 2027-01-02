"""모델 없이 전체 흐름을 확인하는 가짜 모델 서버. 예제 저장소(java-demo) 결함만 해결 가능.
실행: uvicorn --app-dir tools mock_llm:app --port 8080   (임베딩도 같은 주소 사용)"""
import hashlib
import json
import math
import re

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse

app = FastAPI()
SRC, TST = ("src/main/java/com/example/order/OrderService.java", "src/test/java/com/example/order/OrderServiceTest.java")
PERIOD_TEST = '''package com.example.order;

import static org.junit.jupiter.api.Assertions.*;

import java.time.LocalDate;
import org.junit.jupiter.api.Test;

class OrderPeriodTest {
    private final LocalDate a = LocalDate.of(2026, 1, 1), b = LocalDate.of(2026, 1, 3);

    @Test
    void boundaries() {
        OrderPeriod p = new OrderPeriod(a, b);
        assertTrue(p.contains(a));
        assertTrue(p.contains(b));
        assertFalse(p.contains(a.minusDays(1)));
        assertFalse(p.contains(b.plusDays(1)));
        assertEquals(3, p.days());
        assertEquals(1, new OrderPeriod(a, a).days());
    }

    @Test
    void rejectsReversed() {
        assertThrows(IllegalArgumentException.class, () -> new OrderPeriod(b, a));
    }
}
'''
FIX = [("read_file", {"path": SRC}),
       ("edit_file", {"path": SRC, "old": "amount > DISCOUNT_LIMIT", "new": "amount >= DISCOUNT_LIMIT"}),
       ("edit_file", {"path": TST, "old": "    @Test\n    void addsShipping", "new":
        "    @Test\n    void discountsAtLimit() {\n        assertEquals(90_000, service.discounted(100_000));\n    }\n\n    @Test\n    void addsShipping"}),
       ("run_tests", {}), ("finish", {"summary": "할인 기준 비교식 오류(> → >=) 수정, 경계값 테스트 추가"})]
GEN = [("read_file", {"path": "src/main/java/com/example/order/OrderPeriod.java"}),
       ("write_file", {"path": "src/test/java/com/example/order/OrderPeriodTest.java", "content": PERIOD_TEST}),
       ("run_tests", {"tests": "OrderPeriodTest"}), ("finish", {"summary": "OrderPeriod 경계값·예외 테스트 추가"})]


# VS Code 확장용 응답: 마지막 지시문에 포함된 단어로 시나리오 선택
ASK = [("list_files", {}), ("search_text", {"pattern": "DISCOUNT_LIMIT"})]
EDIT = [FIX[0], FIX[1], FIX[2]]
BAD = [FIX[0], ("edit_file", {"path": SRC, "old": "DISCOUNT_LIMIT = 100_000", "new": "DISCOUNT_LIMIT = 99_999"})]
REVISE = [*FIX[:2], ("edit_file", {"path": SRC, "old": "amount >= DISCOUNT_LIMIT", "new": "amount > DISCOUNT_LIMIT - 1"})]
FIND = 'public class OrderService {{\n    java.sql.ResultSet find(java.sql.Connection con, String id) throws java.sql.SQLException {{\n        {}\n    }}\n'
UNSAFE = 'return con.createStatement().executeQuery("SELECT * FROM orders WHERE id = \'" + id + "\'");'
SAFE = 'var p = con.prepareStatement("SELECT * FROM orders WHERE id = ?");\n        p.setString(1, id);\n        return p.executeQuery();'
SQL = [FIX[0], ("edit_file", {"path": SRC, "old": "public class OrderService {\n", "new": FIND.format(UNSAFE)}), ("edit_file", {"path": SRC, "old": UNSAFE, "new": SAFE})]
RUN = [("run_command", {"command": "git --version", "reason": "명령 실행 시험"})]
# AI 팀원 근무 시험용
BREAK = [FIX[0], ("edit_file", {"path": SRC, "old": "amount * 90 / 100", "new": "amount * 80 / 100"})]
REPAIR = [("read_file", {"path": SRC}), ("edit_file", {"path": SRC, "old": "amount * 80 / 100", "new": "amount * 90 / 100"}), FIX[1], FIX[2]]
DOC = [("write_file", {"path": "docs/할인 기준.md", "content": "10만원 이상 10% 할인\n"}), ("run_command", {"command": "git push", "reason": "거부 확인"}), ("run_command", {"command": "git --version > build.log"})]
SLOW = [("run_command", {"command": "sleep 20", "reason": "오래 걸리는 명령"}), FIX[1]]
SUB = [("subagent", {"agent": "explore", "description": "할인 기준 조사", "prompt": "지시: 할인 기준 위치 설명"})]
# 0.1.7 확장의 대화 기능 시험용
TODO = [("update_todo", {"items": [{"text": "할인 기준 확인", "status": "doing"}, {"text": "결과 정리", "status": "todo"}]}), FIX[0],
        ("update_todo", {"items": [{"text": "할인 기준 확인", "status": "done"}, {"text": "결과 정리", "status": "done"}]})]
CONFIG = [("write_file", {"path": "docs/auto.md", "content": "자동 반영\n"}), ("write_file", {"path": ".vscode/tasks.json", "content": "{}\n"}), RUN[0]]
CHOOSE = [("ask_user", {"question": "할인 기준 금액을 포함할까요?", "options": ["포함", "제외"]})]
NOTIFY = [("list_team", {}), ("read_team_messages", {}), ("send_team_message", {"text": "할인 기준을 이상으로 바꿉니다"})]
HANDOVER = [("assign_task", {"instruction": "할인 기준 금액 경계값 오류 수정"})]
BLOCKED = [("read_file", {"path": ".env"}), ("read_file", {"path": "../outside.txt"}), ("read_file", {"path": "없는파일.txt"})]


def _plain(messages: list[dict]) -> str:
    """서버가 붙인 노하우를 뺀 대화 내용."""
    return re.sub(r"<노하우>\n.*?</노하우>", "", "\n".join(str(m["content"]) for m in messages), flags=re.S)


def client_reply(messages: list[dict]) -> dict:
    last = max(i for i, m in enumerate(messages) if m["role"] == "user")
    text, done = messages[last]["content"], messages[last + 1:]
    ask = text.rsplit("지시:", 1)[-1]
    if "암호 확인" in ask:                                    # 이전 대화 전달 여부
        return {"role": "assistant", "content": "기억한 암호: " + (", ".join(dict.fromkeys(re.findall(r"암호는 (\w+)", _plain(messages)))) or "없음")}
    if "첨부 확인" in ask:
        return {"role": "assistant", "content": "받은 첨부: " + (", ".join(re.findall(r'<첨부 [^>]+>', text)) or "없음") + (" 변경분 있음" if "<변경분>" in text else "")}
    plan = next((p for w, p in (("할 일 표시", TODO), ("자동 반영", CONFIG), ("골라", CHOOSE), ("팀에 알리기", NOTIFY), ("작업 위임", HANDOVER), ("아직 수정한", ASK), ("검증을 통과하지 못함", REPAIR), ("깨뜨리는", BREAK), ("안내 문서", DOC), ("오래 걸리는", SLOW), ("하위", SUB), ("SQL 조회", SQL), ("재검토", REVISE), ("차단", BLOCKED), ("명령", RUN), ("잘못", BAD), ("수정", EDIT)) if w in ask), ASK)
    k = sum(m["role"] == "tool" for m in done)
    if k < len(plan):
        name, args = plan[k]
        return {"role": "assistant", "content": "", "tool_calls": [{"id": f"c{last}-{k}", "type": "function",
                "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}}]}
    seen = "과거 실패 사례를 확인해 같은 방법을 피했습니다.\n" if "실패 사례" in text else ""
    if any(m["role"] == "tool" and "과거 실패·결함 기록" in m["content"] for m in done):
        seen += "수정 직전 실패 기록을 확인했습니다.\n"
    if any(m["role"] == "tool" and "<보안조언>" in m["content"] for m in done):
        seen += "보안 조언을 반영해 다시 고쳤습니다.\n"
    if "<보안주의>" in text:
        seen += "보안 주의 사항을 먼저 확인했습니다.\n"
    results = "\n".join(m["content"][:80] for m in done if m["role"] == "tool") if plan in (BLOCKED, CONFIG, CHOOSE, NOTIFY, HANDOVER) else ""
    return {"role": "assistant", "content": f"{seen}**정리**: 할인 기준은 `{SRC}:6` 에 있습니다.\n{results}"}


# ── 협업방 시험용: 재고 예약 기능을 두 부분으로 나눠 작성 ──
# 목표에 '합친 뒤 실패' 가 있으면 부분 2 가 경계값을 틀리게 만들어 통합 시험에서 되돌아옴
_M, _T = "src/main/java/com/example/stock", "src/test/java/com/example/stock"
STOCK = """package com.example.stock;

/** 재고 저장소의 공통 약속. */
public interface StockStore {
    /** 남은 수량. 모르는 품목은 0. */
    int available(String sku);

    /** 수량 차감. 부족하면 IllegalStateException. */
    void take(String sku, int quantity);
}
"""
MEMORY = """package com.example.stock.memory;

import com.example.stock.StockStore;
import java.util.HashMap;
import java.util.Map;

public final class MemoryStock implements StockStore {
    private final Map<String, Integer> left = new HashMap<>();

    public void add(String sku, int quantity) {
        left.merge(sku, quantity, Integer::sum);
    }

    @Override
    public int available(String sku) {
        return left.getOrDefault(sku, 0);
    }

    @Override
    public void take(String sku, int quantity) {
        if (available(sku) < quantity) {
            throw new IllegalStateException("재고 부족");
        }
        left.merge(sku, -quantity, Integer::sum);
    }
}
"""
MEMORY_TEST = """package com.example.stock.memory;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class MemoryStockTest {
    @Test
    void takes() {
        MemoryStock s = new MemoryStock();
        s.add("A", 5);
        s.take("A", 3);
        assertEquals(2, s.available("A"));
        assertEquals(0, s.available("B"));
        assertThrows(IllegalStateException.class, () -> s.take("A", 3));
    }
}
"""
RESERVE = """package com.example.stock.reserve;

import com.example.stock.StockStore;

public final class Reservation {
    private final StockStore stock;

    public Reservation(StockStore stock) {
        this.stock = stock;
    }

    /** 남은 수량 안이면 차감하고 true. */
    public boolean reserve(String sku, int quantity) {
        if (stock.available(sku) >= quantity) {
            stock.take(sku, quantity);
            return true;
        }
        return false;
    }
}
"""
RESERVE_TEST = """package com.example.stock.reserve;

import static org.junit.jupiter.api.Assertions.*;

import com.example.stock.StockStore;
import org.junit.jupiter.api.Test;

class ReservationTest {
    private int left = 5;
    private final StockStore fake = new StockStore() {
        @Override
        public int available(String sku) {
            return left;
        }

        @Override
        public void take(String sku, int quantity) {
            left -= quantity;
        }
    };

    @Test
    void reserves() {
        assertTrue(new Reservation(fake).reserve("A", 3));
        assertEquals(2, left);
        assertFalse(new Reservation(fake).reserve("A", 9));
    }
}
"""
CROSS = """package com.example.stock;

import static org.junit.jupiter.api.Assertions.*;

import com.example.stock.memory.MemoryStock;
import com.example.stock.reserve.Reservation;
import org.junit.jupiter.api.Test;

class ReserveWithStockTest {
    @Test
    void reservesEverythingLeft() {
        MemoryStock s = new MemoryStock();
        s.add("A", 5);
        assertTrue(new Reservation(s).reserve("A", 5));
        assertEquals(0, s.available("A"));
        assertFalse(new Reservation(s).reserve("A", 1));
    }
}
"""


def collab_plan(names: list[str]) -> dict:
    return {"summary": "재고 저장과 예약 처리를 나누고, 두 부분이 함께 쓰는 재고 인터페이스를 먼저 정합니다.",
            "contract": {"note": "StockStore: 남은 수량 조회(available), 차감(take)", "files": [f"{_M}/StockStore.java"]},
            "parts": [{"title": "재고 저장", "goal": "StockStore 를 메모리에 구현한 MemoryStock 작성. 부족하면 IllegalStateException", "scope": [f"{_M}/memory/", f"{_T}/memory/"], "member": names[0]},
                      {"title": "예약 처리", "goal": "Reservation.reserve 작성. 남은 수량까지는 예약 성공, 넘으면 false", "scope": [f"{_M}/reserve/", f"{_T}/reserve/"], "member": names[-1]}],
            "tests": ["남은 수량 전부를 예약하면 성공하고 재고가 0이 되는지"]}


def collab_calls(messages: list[dict]) -> list[tuple[str, dict]] | None:
    """협업 단계별로 호출할 도구. 협업이 아니면 None."""
    text = messages[1]["content"]
    if "작업 유형: 나눠서 만들 계획" in text:
        names = re.findall(r"^- (\S+?) \(모델|^- (서버 AI) \(모델", text, re.M)
        return [("list_files", {}), ("submit_plan", collab_plan([a or b for a, b in names]))]
    if "작업 유형: 공통 약속 작성" in text:
        pom = re.search(r"<기본구성>\n(.*?)</기본구성>", text, re.S)
        extra = STOCK.replace("    /** 수량 차감", "    /** 예약 가능 여부. */\n    default boolean enough(String sku, int quantity) {\n        return available(sku) >= quantity;\n    }\n\n    /** 수량 차감")
        return [*([("write_file", {"path": "pom.xml", "content": pom[1]})] if pom else []),
                ("write_file", {"path": f"{_M}/StockStore.java", "content": extra if "아래처럼 바꿉니다" in text else STOCK}), ("run_build", {}), ("finish", {"summary": "재고 인터페이스 StockStore 작성"})]
    if "작업 유형: 합친 코드의 통합 시험" in text:
        return [("write_file", {"path": f"{_T}/ReserveWithStockTest.java", "content": CROSS}), ("run_tests", {}), ("finish", {"summary": "남은 수량 전부를 예약하는 통합 시험 추가"})]
    if "작업 유형: 나눠서 만들기의 한 부분" not in text:
        return None
    if "당신의 담당: 부분 1." in text:
        return [("write_file", {"path": f"{_M}/memory/MemoryStock.java", "content": MEMORY}), ("write_file", {"path": f"{_T}/memory/MemoryStockTest.java", "content": MEMORY_TEST}),
                ("run_tests", {}), ("finish", {"summary": "메모리 재고 저장과 부족 오류 처리 작성"})]
    code = RESERVE.replace(">= quantity", "> quantity") if "합친 뒤 실패" in text and "고쳐야 할 내용" not in text else RESERVE
    return [("ask_lead", {"question": "남은 수량과 같은 수량의 예약은 성공인가요?"}), ("write_file", {"path": f"{_M}/StockStore.java", "content": "범위 밖"}),
            ("write_file", {"path": f"{_M}/reserve/Reservation.java", "content": code}), ("write_file", {"path": f"{_T}/reserve/ReservationTest.java", "content": RESERVE_TEST}),
            ("run_tests", {}), ("finish", {"summary": "예약 처리 작성. 남은 수량까지 예약 성공"})]


def collab_reply(messages: list[dict]) -> dict | None:
    """협업 요청이면 답변. 아니면 None."""
    system = str(messages[0]["content"])
    if "협업의 담당 AI 한 명" in system:
        said = messages[-1]["content"].rsplit("[사람의 글]\n", 1)[-1]
        return {"role": "assistant", "content": json.dumps({"text": "확인했습니다. " + ("고맙습니다." if "수고" in said else "작업에 반영하겠습니다."), "instruction": "수고" not in said}, ensure_ascii=False)}
    if "협업의 진행 담당. 아래 요청" in system:
        change = "공통 약속 변경 요청]" in messages[-1]["content"] or "약속을 바꿔" in messages[-1]["content"].rsplit("[", 1)[-1]
        got = {"verdict": "change", "text": "예약 가능 여부를 공통 약속에 추가합니다.", "change": "StockStore 에 enough(sku, quantity) 추가"} if change else \
            {"verdict": "answer", "text": "성공입니다. 남은 수량까지 예약할 수 있고, 넘을 때만 실패로 처리하세요."}
        return {"role": "assistant", "content": "```json\n" + json.dumps(got, ensure_ascii=False) + "\n```"}
    if "고쳐야 할 부분 1개를 찾는" in system:
        return {"role": "assistant", "content": json.dumps({"part": 2, "text": "남은 수량과 같은 예약이 실패함"}, ensure_ascii=False)}
    if "여러 AI 가 함께 개발한 기록에서" in system:
        rows = re.findall(r"^\[(\d+)\] ([^:]+): (.*)$", messages[-1]["content"], re.M)
        out = [{"kind": "해결" if "실패" in t else "결정", "title": ("합친 뒤 실패한 원인: " if "실패해" in t else "정한 기준: ") + t[:60], "text": t[:300], "from": [int(n)]}
               for n, w, t in rows if "남은 수량" in t and int(n) > 2 and "인가요" not in t][:3]
        return {"role": "assistant", "content": json.dumps(out, ensure_ascii=False)}
    if len(messages) < 2 or not (plan := collab_calls(messages)):
        return None
    last = max(i for i, m in enumerate(messages) if m["role"] == "user")
    k = min(sum(m["role"] == "tool" for m in messages[last + 1:]), len(plan) - 1)
    name, args = plan[k]
    return {"role": "assistant", "content": "", "tool_calls": [{"id": f"c{last}-{k}", "type": "function", "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}}]}


# ── 업무 지원 시험용: 디스크 사용량 경고 ──
# 첫 답은 백업 없이 지우는 명령이라 점검에서 걸리고, 고친 답에는 되돌리는 방법이 들어감. '안 됨' 결과를 받으면 다른 원인을 제시
def job_reply(messages: list[dict]) -> dict | None:
    system, text = str(messages[0]["content"]), str(messages[1]["content"]) if len(messages) > 1 else ""
    if "당신은 점검 담당입니다" in system:
        bad = "rm -rf" in text and "압축해 보관" not in text
        return {"role": "assistant", "content": "```json\n" + json.dumps([{"step": 2, "level": "수정", "text": "지우기 전에 보관할 로그인지 확인하고 사본을 남겨야 함", "why": "요청에 보관 기간이 적혀 있지 않음"}] if bad else [], ensure_ascii=False) + "\n```"}
    if "AI 팀의 담당 '" not in system:
        return None
    used = [int(n) for n in re.findall(r"#(\d+)\] ", text)][:3]
    if "문서·보고 작성" in text.split("\n", 1)[0]:
        got = {"summary": "회의 안내문 초안입니다.", "steps": [], "body": "# 정기 점검 안내\n\n- 일시: [확인 필요: 점검 일시]\n- 대상: 예시 업무 시스템\n- 예상 중단 시간: 45분\n", "ask": ["점검 일시"], "used": used}
    elif "<지금까지>" in text and "안 됨" in text:
        got = {"summary": "로그를 정리해도 그대로라면 삭제한 파일을 프로그램이 계속 열고 있을 수 있습니다.", "causes": [{"text": "삭제한 로그를 프로그램이 계속 사용 중", "why": "정리한 뒤에도 사용량이 줄지 않음"}],
               "steps": [{"do": "`lsof +L1` 로 삭제됐지만 열려 있는 파일 확인", "check": "크기가 큰 파일이 보이면 원인", "risk": "낮음", "undo": ""},
                         {"do": "담당자에게 알린 뒤 `systemctl restart example-app` 실행", "check": "`df -h` 사용량 감소", "risk": "낮음", "undo": "재시작 전 설정 파일을 유지하므로 다시 시작하면 복구"}], "body": "", "ask": [], "used": used}
    else:
        fixed = any("<점검결과>" in str(m["content"]) for m in messages[2:])
        got = {"summary": "로그가 디스크를 채운 것으로 보입니다. 먼저 어느 폴더가 큰지 확인하세요.", "causes": [{"text": "오래된 로그 누적", "why": "첨부한 기록의 사용량 경고"}],
               "steps": [{"do": "`df -h` 와 `du -sh /var/log/*` 로 큰 폴더 확인", "check": "사용량이 큰 폴더 확인", "risk": "낮음", "undo": ""},
                         {"do": "`tar czf /backup/app-log.tgz /var/log/example-app` 로 압축해 보관한 뒤 `rm -rf /var/log/example-app/old`" if fixed else "`rm -rf /var/log/example-app/old`", "check": "`df -h` 사용량 80% 미만", "risk": "낮음",
                          "undo": "`tar xzf /backup/app-log.tgz -C /`" if fixed else ""}], "body": "", "ask": ["로그 보관 기간"], "used": used}
        if fixed:
            got["replies"] = [{"no": 1, "text": "사본을 먼저 만들도록 고침"}]
    return {"role": "assistant", "content": json.dumps(got, ensure_ascii=False)}


@app.get("/health")
def health():
    return {"status": "ok"}


REPORT = {"name": "report", "arguments": '{"value": "ok"}'}        # 연결 시험용 도구


def _report(b: dict) -> bool:
    return any((t.get("function") or t).get("name") == "report" for t in b.get("tools") or [])


@app.get("/lora-adapters")
def loras():
    return []


@app.post("/v1/embeddings")
async def embeddings(req: Request):
    out = []
    for i, text in enumerate((await req.json())["input"]):
        v = [0.0] * 1024
        for w in re.findall(r"\w+", text.lower()):
            v[int(hashlib.md5(w.encode(), usedforsecurity=False).hexdigest(), 16) % 1024] += 1
        n = math.sqrt(sum(x * x for x in v)) or 1
        out.append({"index": i, "embedding": [x / n for x in v]})
    return {"data": out}


@app.post("/v1/chat/completions")
async def chat(req: Request):
    b = await req.json()
    if _report(b):
        msg = {"role": "assistant", "content": "", "tool_calls": [{"id": "r1", "type": "function", "function": REPORT}]}
    elif got := job_reply(b["messages"]) or collab_reply(b["messages"]):
        msg = got
    elif any(t["function"]["name"] == "search_knowledge" for t in b.get("tools") or []):
        msg = client_reply(b["messages"])
    elif "교훈을 뽑는" in str(b["messages"][0]["content"]):
        msg = {"role": "assistant", "content": "상황: 가짜 요약\n시도: 기록 확인\n결과: 기록과 동일\n교훈: 경계값은 >= 비교 사용"}
    elif "요약하는 담당" in str(b["messages"][0]["content"]):
        msg = {"role": "assistant", "content": "목표: 가짜 요약. " + " ".join(re.findall(r"암호는 \w+", _plain(b["messages"])))}
    elif "노하우를 찾아 주는 담당" in str(b["messages"][0]["content"]):
        ids = re.findall(r"^\[[^\]]*#(\d+)\]", b["messages"][-1]["content"], re.M)
        msg = {"role": "assistant", "content": "**결론**: 저장된 노하우를 확인했습니다. " + " ".join(f"#{i}" for i in ids[:2]) + " #99999999"}
    elif "중요한 내용만 골라" in str(b["messages"][0]["content"]):       # '정하자' 가 있는 글은 결정, '금지' 가 있는 글은 주의
        found = re.findall(r"^\[(\d+)\] [^:(]+: (.*(?:정하자|금지).*)$", b["messages"][-1]["content"], re.M)
        msg = {"role": "assistant", "content": "```json\n" + json.dumps([{"kind": "주의" if "금지" in t else "결정", "title": t[:60], "text": t, "from": [int(n)]} for n, t in found], ensure_ascii=False) + "\n```"}
    elif b.get("tools"):
        plan = GEN if "단위 테스트 생성" in json.dumps(b["messages"][1], ensure_ascii=False) else FIX
        k = min(sum(m["role"] == "tool" for m in b["messages"]), len(plan) - 1)
        name, args = plan[k]
        msg = {"role": "assistant", "content": "", "tool_calls": [{"id": f"c{k}", "type": "function",
               "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}}]}
    else:
        msg = {"role": "assistant", "content": "# 가짜 모델 응답\n입력 " + str(len(json.dumps(b["messages"]))) + "자 수신"}
    if b.get("stream"):
        def gen():
            for i, c in enumerate(msg.get("tool_calls") or []):     # 실제 서버처럼 인자를 나눠 전송
                f = c["function"]
                yield "data: " + json.dumps({"choices": [{"index": 0, "delta": {"tool_calls": [{"index": i, "id": c["id"], "type": "function", "function": {"name": f["name"], "arguments": ""}}]}}]}) + "\n\n"
                for part in re.findall(r".{1,20}", f["arguments"], re.S):
                    yield "data: " + json.dumps({"choices": [{"index": 0, "delta": {"tool_calls": [{"index": i, "function": {"arguments": part}}]}}]}) + "\n\n"
            for part in re.findall(r".{1,8}", msg["content"], re.S):
                yield "data: " + json.dumps({"choices": [{"index": 0, "delta": {"content": part}}]}) + "\n\n"
            yield "data: " + json.dumps({"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls" if msg.get("tool_calls") else "stop"}]}) + "\n\n"
            yield "data: " + json.dumps({"choices": [], "usage": {"total_tokens": len(json.dumps(b["messages"], ensure_ascii=False)) // 3}}) + "\n\n"
            yield "data: [DONE]\n\n"
        return StreamingResponse(gen(), media_type="text/event-stream")
    return {"choices": [{"index": 0, "message": msg, "finish_reason": "stop"}], "usage": {"total_tokens": 100}}


# ── 외부 AI 서비스 흉내: 유료 호출 없이 형식 변환·전송 통제 시험 ──
# 첫 요청: 추론 기록 + 도구 호출. 도구 결과가 오면 추론 기록이 그대로 돌아왔는지 답변에 표시
LAST: dict = {}
ARGS = json.dumps({"path": SRC})


def _events(items: list[dict], named: bool = False):
    def gen():
        for x in items:
            yield (f"event: {x['type']}\n" if named else "") + "data: " + json.dumps(x, ensure_ascii=False) + "\n\n"
        if not named:
            yield "data: [DONE]\n\n"
    return StreamingResponse(gen(), media_type="text/event-stream")


async def _take(req: Request, key: str) -> dict:
    b = await req.json()
    LAST[key] = {"body": b, "auth": req.headers.get("authorization") or req.headers.get("x-api-key")}
    return b


@app.get("/mock/last/{key}")
def last(key: str):
    return LAST.get(key)


# 모델 목록. notools = 도구 호출을 지원하지 않는 모델, moved = 다른 곳으로 이동 응답
@app.get("/mock/{name}/models")
def model_list(name: str, req: Request):
    LAST[name + "-models"] = {"auth": req.headers.get("authorization") or req.headers.get("x-api-key")}
    if name == "broken":
        return JSONResponse({"error": {"message": "No auth credentials found", "code": 401}}, 401)
    if name == "moved":
        return RedirectResponse("http://127.0.0.1:8080/mock/stolen/models")
    return {"data": [{"id": "vendor/big", "name": "Big", "context_length": 200000, "pricing": {"prompt": "0.000001", "completion": "0.000002"}, "supported_parameters": ["tools"]},
                     {"id": "vendor/notools", "context_length": 8000, "supported_parameters": ["temperature"]}, {"id": "plain", "pricing": {"prompt": "-1", "completion": "-1"}}]}


@app.get("/mock/anthropic/v1/models")
def claude_models(req: Request):
    LAST["anthropic-models"] = {"auth": req.headers.get("authorization") or req.headers.get("x-api-key")}
    return {"data": [{"type": "model", "id": "claude-mock", "display_name": "Claude Mock", "created_at": "2026-01-01T00:00:00Z", "max_input_tokens": 200000, "max_tokens": 64000}],
            "has_more": False, "first_id": "claude-mock", "last_id": "claude-mock"}


@app.post("/mock/{name}/chat/completions")
async def compatible(name: str, req: Request):
    b = await _take(req, name)
    if name == "broken":
        return JSONResponse({"error": {"message": "No auth credentials found", "code": 401}}, 401)
    one = lambda d, f=None: {"choices": [{"index": 0, "delta": d, "finish_reason": f}]}          # noqa: E731
    use = {"choices": [], "usage": {"prompt_tokens": 1000, "completion_tokens": 50, "cost": 0.0123}}
    if _report(b):
        if b["model"] == "vendor/notools":
            return _events([one({"content": "ok"}), one({}, "stop"), use])
        return _events([one({"tool_calls": [{"index": 0, "id": "r1", "type": "function", "function": REPORT}]}), one({}, "tool_calls"), use])
    if b["messages"][-1]["role"] == "tool":
        a = next(m for m in reversed(b["messages"]) if m["role"] == "assistant")
        ok = a.get("reasoning_details") == [{"type": "reasoning.text", "index": 0, "text": "먼저 읽기", "signature": "sig"}] \
            and a["tool_calls"][0].get("extra_content") == {"google": {"thought_signature": "ts"}}
        return _events([one({"content": "추론 기록 " + ("유지" if ok else "유실")}), one({}, "stop"), use])
    if not b.get("tools"):
        return _events([one({"content": "상황: 외부 요약\n시도: 확인\n결과: 기록과 동일\n교훈: 경계값 확인"}), one({}, "stop"), use])
    d = {"type": "reasoning.text", "index": 0}
    return _events([one({"reasoning_details": [{**d, "text": "먼저 "}]}), one({"reasoning_details": [{**d, "text": "읽기", "signature": "sig"}]}),
                    one({"tool_calls": [{"index": 0, "id": "c1", "type": "function", "function": {"name": "read_file", "arguments": ARGS[:9]}, "extra_content": {"google": {"thought_signature": "ts"}}}]}),
                    one({"tool_calls": [{"index": 0, "function": {"arguments": ARGS[9:]}}]}), one({}, "tool_calls"), use])


@app.post("/mock/openai/responses")
async def responses(req: Request):
    b = await _take(req, "openai")
    think = {"type": "reasoning", "id": "rs_1", "summary": [], "encrypted_content": "enc"}
    call = {"type": "function_call", "id": "fc_1", "call_id": "c1", "name": "read_file", "arguments": ARGS, "status": "completed"}
    if _report(b):
        out = [{"type": "function_call", "id": "fc_r", "call_id": "r1", **REPORT, "status": "completed"}]
        mid = [{"type": "response.output_item.added", "item": out[0]}]
    elif b["input"][-1].get("type") == "function_call_output":
        text = "추론 기록 " + ("유지" if think in b["input"] and call in b["input"] else "유실")
        out, mid = [{"type": "message", "id": "m", "role": "assistant", "status": "completed", "content": [{"type": "output_text", "text": text, "annotations": []}]}], \
            [{"type": "response.output_text.delta", "delta": text}]
    else:
        out, mid = [think, call], [{"type": "response.output_item.added", "item": think}, {"type": "response.output_item.added", "item": call}]
    return _events([*mid, {"type": "response.completed", "response": {"status": "completed", "output": out, "usage": {"input_tokens": 900, "output_tokens": 40}}}])


@app.post("/mock/anthropic/v1/messages")
async def claude(req: Request):
    b = await _take(req, "anthropic")
    think = {"type": "thinking", "thinking": "", "signature": "sig-1"}
    if _report(b):
        blocks, stop = [({"type": "tool_use", "id": "toolu_r", "name": "report", "input": {}}, [{"type": "input_json_delta", "partial_json": REPORT["arguments"]}])], "tool_use"
    elif any(x.get("type") == "tool_result" for x in b["messages"][-1]["content"]):
        ok = think in b["messages"][-2]["content"]
        blocks, stop = [({"type": "text", "text": ""}, [{"type": "text_delta", "text": "추론 기록 " + ("유지" if ok else "유실")}])], "end_turn"
    else:
        blocks, stop = [({"type": "thinking", "thinking": "", "signature": ""}, [{"type": "signature_delta", "signature": "sig-1"}]),
                        ({"type": "tool_use", "id": "toolu_1", "name": "read_file", "input": {}}, [{"type": "input_json_delta", "partial_json": ARGS}])], "tool_use"
    ev = [{"type": "message_start", "message": {"id": "msg_1", "type": "message", "role": "assistant", "model": b["model"], "content": [], "stop_reason": None,
                                                "stop_sequence": None, "usage": {"input_tokens": 700, "output_tokens": 1}}}]
    for i, (start, deltas) in enumerate(blocks):
        ev += [{"type": "content_block_start", "index": i, "content_block": start}, *({"type": "content_block_delta", "index": i, "delta": d} for d in deltas),
               {"type": "content_block_stop", "index": i}]
    return _events([*ev, {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None}, "usage": {"output_tokens": 30}}, {"type": "message_stop"}], named=True)
