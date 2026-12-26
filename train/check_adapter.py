"""변환 확인: 같은 입력에 대한 PyTorch(LoRA)와 llama-server(GGUF LoRA)의 다음 토큰 확률 비교.
사용: python train/check_adapter.py --model <safetensors> --adapter <LoRA> --url http://127.0.0.1:8080 --key <키> --lora-id 0
주의: 서버 모델이 4비트이면 양자화 오차 포함. 변환 자체의 확인은 f16/bf16 GGUF 로 실행"""
import argparse
import math
import os

os.environ.setdefault("HF_HUB_OFFLINE", "1")

import httpx
import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer

TEXTS = ["public class OrderService {\n    public long total(", "SELECT id, name FROM users WHERE ", "장애 원인: 연결 풀"]

p = argparse.ArgumentParser()
for x in ("model", "adapter", "url", "key"):
    p.add_argument("--" + x, required=True)
p.add_argument("--lora-id", type=int, default=0)
p.add_argument("--limit", type=float, default=0.05, help="허용 확률 차이")
a = p.parse_args()
tok = AutoTokenizer.from_pretrained(a.model)
model = AutoModelForCausalLM.from_pretrained(a.model, dtype="auto", device_map="auto" if torch.cuda.is_available() else None)
model = PeftModel.from_pretrained(model, a.adapter).eval()
worst = effect = 0.0
for text in TEXTS:
    ids = tok(text)["input_ids"]
    x = torch.tensor([ids], device=model.device)
    with torch.no_grad():
        ref = torch.softmax(model(x).logits[0, -1].float(), -1)
        with model.disable_adapter():
            base = torch.softmax(model(x).logits[0, -1].float(), -1)
    r = httpx.post(f"{a.url}/completion", headers={"Authorization": f"Bearer {a.key}"}, timeout=120, json={
        "prompt": ids, "n_predict": 1, "n_probs": 5, "temperature": 0, "cache_prompt": False, "lora": [{"id": a.lora_id, "scale": 1.0}]})
    r.raise_for_status()
    for c in r.json()["completion_probabilities"][0]["top_logprobs"]:
        worst = max(worst, abs(math.exp(c["logprob"]) - ref[c["id"]].item()))
        effect = max(effect, abs(base[c["id"]].item() - ref[c["id"]].item()))
print(f"최대 확률 차이 {worst:.4f} (허용 {a.limit}), LoRA 적용 효과 {effect:.4f}")
if effect < 1e-4:
    raise SystemExit("LoRA 효과 없음: 학습 결과 확인 필요")
raise SystemExit(0 if worst <= a.limit else "변환 결과 불일치: 배포 금지")
