"""부하 시험. 예: python tools/loadtest.py --url http://127.0.0.1:8080 --key $LLAMA_API_KEY -c 5 --prompt-tokens 4000"""
import argparse
import asyncio
import json
import random
import statistics
import time

import httpx


async def one(client, a, i):
    # 요청마다 다른 앞부분 → 캐시 효과 제거
    words = " ".join(random.Random(i).choices(["class", "return", "public", "int", "value", "String", "if", "null"], k=a.prompt_tokens))
    body = {"model": a.model, "stream": True, "max_tokens": a.max_tokens, "stream_options": {"include_usage": True},
            "chat_template_kwargs": {"reasoning_effort": a.effort} if a.effort else {"enable_thinking": False},
            "messages": [{"role": "user", "content": f"{i} {words}\n위 단어와 무관하게 Java 정렬 알고리즘을 길게 설명"}]}
    t0, first, n = time.monotonic(), None, 0
    async with client.stream("POST", f"{a.url}/v1/chat/completions", json=body, headers={"Authorization": f"Bearer {a.key}"}) as r:
        r.raise_for_status()
        async for s in r.aiter_lines():
            if s.startswith("data: {"):
                d = json.loads(s[6:])
                if d.get("choices") and first is None and any(d["choices"][0]["delta"].get(k) for k in ("content", "reasoning_content")):
                    first = time.monotonic()
                n = (d.get("usage") or {}).get("completion_tokens", n)
    end = time.monotonic()
    return (first or end) - t0, (n - 1) / (end - first) if first and end > first else 0, n


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("--url", required=True)
    p.add_argument("--key", required=True)
    p.add_argument("--model", default="base")
    p.add_argument("--effort", default="", help="추론 강도 방식 모델 전용: low | medium | high")
    p.add_argument("-c", type=int, default=5, help="동시 요청 수")
    p.add_argument("--rounds", type=int, default=3)
    p.add_argument("--prompt-tokens", type=int, default=4000)
    p.add_argument("--max-tokens", type=int, default=300)
    a = p.parse_args()
    async with httpx.AsyncClient(timeout=900) as client:
        res = []
        for k in range(a.rounds):
            res += await asyncio.gather(*[one(client, a, k * 100 + i) for i in range(a.c)])
    ttft = sorted(r[0] for r in res)
    print(f"요청 {len(res)}건, 동시 {a.c}건, 입력 약 {a.prompt_tokens}토큰")
    print(f"첫 응답(초): 중앙값 {statistics.median(ttft):.2f}, 95% {ttft[min(len(ttft) - 1, int(len(ttft) * .95))]:.2f}")
    print(f"요청당 생성 속도(토큰/초): 중앙값 {statistics.median(r[1] for r in res):.1f}, 최저 {min(r[1] for r in res):.1f}")


asyncio.run(main())
